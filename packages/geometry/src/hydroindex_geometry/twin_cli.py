"""Offline-cached, deterministic LakeTwinBundle v1 builder CLI.

Usage examples:
    hydroindex-twin-build --all --db data/HydroIndex.sqlite
    hydroindex-twin-build --lake 1 --lake 17 --offline --output-dir packages/web-ui/static/twin

Raw GeoTIFF tiles, polygons and gold habitat artifacts are cached outside git
(default ``~/.cache/hydroindex/twin``) and referenced by SHA-256 in each
bundle's provenance list. Set ``HYDROINDEX_DB`` for a read-only database path.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
import math
import re
import sqlite3
import tarfile
from pathlib import Path
from typing import Any

import numpy as np
from hydroindex_core.tr_fold import tr_fold
from hydroindex_ecology.twin_placement import (
    ALL_CANONICAL_IDS,
    LEGACY_CANONICAL_IDS,
    place_entities,
)

from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.model import GeometryRecord
from hydroindex_geometry.twin_fetch import (
    DEM_BASE_URL,
    GLOBATHY_DATASET_URL,
    GLOBATHY_PAPER_DOI,
    GLOBATHY_PAPER_LICENSE,
    HYDROLAKES_URL,
    WORLDCOVER_BASE_URL,
    HydrolakesIndex,
    TwinCache,
    default_cache_dir,
    dem_tile_key,
    dem_tile_url,
    haversine_m,
    worldcover_tile_key,
    worldcover_tile_url,
)
from hydroindex_geometry.twin_lego import LEGO_RECIPE_SCHEMA, build_lego_recipe
from hydroindex_geometry.twin_model import (
    BUILDER_NAME,
    BUILDER_VERSION,
    REPRESENTATION_LABELS_TR,
    REPRESENTATION_MODES,
    SCHEMA_VERSION,
    WORLDCOVER_LABELS,
    canonical_json_bytes,
    decode_bundle,
    encode_bundle,
    encode_entities_bin,
    finalize_bundle,
)
from hydroindex_geometry.twin_raster import (
    build_grid,
    compact_shoreline_geometry,
    depth_area_volume_curves,
    encode_grid_b64,
    iter_polygon_rings,
    mask_to_polygons,
    model_bathymetry,
    polygon_bounds,
    quantize_grid,
    rasterize_water_mask,
    sample_globathy_depth,
    sample_marine_depth,
    sample_mosaic,
    shore_distance_m,
    terrain_metrics,
    worldcover_presentations,
)
from hydroindex_geometry.twin_temporal import (
    TEMPORAL_SCHEMA,
    build_temporal_export,
)

EXCLUDED_WATER_BODY_IDS: dict[int, str] = {
    4525: (
        "Owner decision 2026-12-26 (issue #90, ADR §6 amendment): water_bodies.id=4525 "
        "'Water Pond - Animals' is inventory noise (829 linked measurements/487 papers, "
        "generic English label) excluded from the twin catalog without editing the database."
    )
}
NOISE_NAME_PATTERN = re.compile(
    r"havuz|çöktürme|çökeltim|çökel[tT]|arıtma|su deposu|water pond|swimming pool|"
    r"su park|su motoru|su birikintisi|balıkçı barınağı|havalandırma|çökeltim tank",
    re.IGNORECASE,
)
CATALOG_MIN_SIZE = 20
CATALOG_MAX_SIZE = 50
MAX_BUNDLE_GZIP_BYTES = 150_000


def _profile(
    *,
    slug: str,
    geometry_source: str,
    geomorphic_setting: str,
    setting: dict[str, bool],
    ecoregion: str,
    setting_basis: str,
    selection_rationale: str,
    selection_status: str,
) -> dict[str, Any]:
    return {
        "slug": slug,
        "geometry_source": geometry_source,
        "geomorphic_setting": geomorphic_setting,
        "setting": setting,
        "ecoregion": ecoregion,
        "setting_basis": setting_basis,
        "selection_rationale": selection_rationale,
        "selection_status": selection_status,
    }


CATALOG_PROFILES: dict[int, dict[str, Any]] = {
    1: _profile(
        slug="van-golu",
        geometry_source="osm",
        geomorphic_setting="volcanic_soda_caldera_alpine",
        setting={"volcanic": True, "soda": True},
        ecoregion="eastern_anatolia_alpine_volcanic",
        setting_basis="Deep alpine volcanic soda caldera; Süphan/Nemrut relief, Akdamar island (issue #82 lake profile).",
        selection_rationale="Required anchor (id=1); cached OSM polygon verified within the 25 km center gate.",
        selection_status="required_anchor",
    ),
    17: _profile(
        slug="salda-golu",
        geometry_source="osm",
        geomorphic_setting="taurus_karst_crater_hydromagnesite",
        setting={"karst": True, "hydromagnesite": True},
        ecoregion="taurus_karst_crater_montane",
        setting_basis="Steep Taurus karst crater, pine slopes, hydromagnesite shoreline (issue #82 lake profile).",
        selection_rationale="Required anchor (id=17); cached OSM polygon verified within the 25 km center gate.",
        selection_status="required_anchor",
    ),
    5: _profile(
        slug="burdur-golu",
        geometry_source="osm",
        geomorphic_setting="saline_tectonic_steppe_lake",
        setting={"saline": True},
        ecoregion="turkish_lakes_saline_steppe",
        setting_basis="Saline tectonic lakes-district basin contrasting with volcanic Van and karst Salda.",
        selection_rationale="Required anchor (id=5); cached OSM polygon verified within the 25 km center gate.",
        selection_status="required_anchor",
    ),
    2: _profile(
        slug="tuz-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="shallow_saline_tectonic_evaporite_basin",
        setting={"saline": True, "evaporite": True, "shallow": True},
        ecoregion="central_anatolia_salt_steppe",
        setting_basis=(
            "Large shallow saline tectonic/evaporite basin in the Konya closed basin; "
            "salt-crust evidence rows in SQLite. Shoreline resolved via HydroLAKES v1.0 "
            "(CC-BY-4.0) because OSM Nominatim returned HTTP 403 on 2026-12-26."
        ),
        selection_rationale="Required anchor (id=2); HydroLAKES name+centroid match supplies a gated shoreline.",
        selection_status="required_anchor",
    ),
    3: _profile(
        slug="beysehir-golu",
        geometry_source="osm",
        geomorphic_setting="freshwater_tectonic_karst_lake",
        setting={"freshwater": True, "karst": True},
        ecoregion="turkish_lakes_karst_freshwater",
        setting_basis="Large freshwater tectonic/karst lake in the Konya closed basin with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    4: _profile(
        slug="egirdir-golu",
        geometry_source="osm",
        geomorphic_setting="freshwater_tectonic_karst_lake",
        setting={"freshwater": True, "karst": True},
        ecoregion="turkish_lakes_karst_freshwater",
        setting_basis="Freshwater tectonic lake on the Isparta angle karst margin with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    8: _profile(
        slug="uluabat-golu",
        geometry_source="osm",
        geomorphic_setting="shallow_alluvial_freshwater_lake",
        setting={"freshwater": True, "alluvial": True, "shallow": True},
        ecoregion="susurluk_alluvial_freshwater",
        setting_basis="Shallow alluvial lake in the Susurluk basin with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    10: _profile(
        slug="hazar-golu",
        geometry_source="osm",
        geomorphic_setting="tectonic_karst_freshwater_lake",
        setting={"freshwater": True, "karst": True},
        ecoregion="euphrates_tectonic_freshwater",
        setting_basis="Freshwater tectonic lake in the Euphrates basin with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    16: _profile(
        slug="bafa-golu",
        geometry_source="osm",
        geomorphic_setting="coastal_alluvial_brackish_lake",
        setting={"brackish": True, "alluvial": True},
        ecoregion="aegean_coastal_alluvial",
        setting_basis="Coastal alluvial brackish lake in the Büyük Menderes delta margin with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    2936: _profile(
        slug="acigol",
        geometry_source="osm",
        geomorphic_setting="tectonic_transition_lake",
        setting={"tectonic": True},
        ecoregion="lakes_district_steppe_transition",
        setting_basis="Tectonic basin at the Lakes District transition with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    3201: _profile(
        slug="seyfe-golu",
        geometry_source="osm",
        geomorphic_setting="shallow_saline_wetland_lake",
        setting={"saline": True, "shallow": True},
        ecoregion="central_anatolia_steppe_wetland",
        setting_basis="Shallow saline steppe wetland lake in Central Anatolia with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    4284: _profile(
        slug="mogan-golu",
        geometry_source="osm",
        geomorphic_setting="shallow_alluvial_freshwater_lake",
        setting={"freshwater": True, "alluvial": True, "shallow": True},
        ecoregion="central_anatolia_steppe_alluvial",
        setting_basis="Shallow alluvial lake in the Ankara plateau with cited depth observations.",
        selection_rationale="Curated contrast candidate; cached OSM polygon and cited depth evidence available.",
        selection_status="curated_contrast",
    ),
    6: _profile(
        slug="manyas-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="shallow_alluvial_freshwater_lake",
        setting={"freshwater": True, "alluvial": True, "shallow": True},
        ecoregion="susurluk_alluvial_freshwater",
        setting_basis="Shallow alluvial lake in the Susurluk basin (HydroLAKES name Kuş Gölü) with cited depth observations.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    9: _profile(
        slug="sapanca-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="tectonic_freshwater_lake",
        setting={"freshwater": True},
        ecoregion="sakarya_tectonic_freshwater",
        setting_basis="Freshwater tectonic lake in the Sakarya basin resolved by HydroLAKES centroid with cited depth.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    15: _profile(
        slug="koycegiz-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="coastal_karst_tectonic_lake",
        setting={"karst": True, "coastal": True},
        ecoregion="western_mediterranean_coastal",
        setting_basis="Coastal Mediterranean lake with karst/tectonic margin resolved by HydroLAKES centroid.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    18: _profile(
        slug="abant-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="landslide_montane_freshwater_lake",
        setting={"freshwater": True, "montane": True},
        ecoregion="western_black_sea_montane",
        setting_basis="Montane landslide-dammed freshwater lake in the Bolu mountains resolved by HydroLAKES centroid.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    2925: _profile(
        slug="golcuk-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="karst_crater_montane_lake",
        setting={"karst": True, "crater": True},
        ecoregion="taurus_karst_crater_montane",
        setting_basis="Small karst/crater lake in the Isparta lakes district resolved by HydroLAKES centroid.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    2953: _profile(
        slug="karagol",
        geometry_source="hydrolakes",
        geomorphic_setting="montane_karst_lake",
        setting={"karst": True, "montane": True},
        ecoregion="western_mediterranean_montane",
        setting_basis="Small montane karst lake in the Isparta/Burdur highlands resolved by HydroLAKES centroid.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    3228: _profile(
        slug="yeniceaga-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="shallow_inland_freshwater_lake",
        setting={"freshwater": True, "shallow": True},
        ecoregion="western_black_sea_inland",
        setting_basis="Shallow inland freshwater lake near Bolu resolved by HydroLAKES centroid match.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    3241: _profile(
        slug="ercek-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="high_altitude_saline_soda_lake",
        setting={"saline": True, "soda": True, "high_altitude": True},
        ecoregion="eastern_anatolia_alpine_volcanic",
        setting_basis="High-altitude saline/soda lake east of Lake Van resolved by HydroLAKES name+centroid match.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES name+centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    3544: _profile(
        slug="marmara-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="shallow_alluvial_steppe_lake",
        setting={"freshwater": True, "alluvial": True, "shallow": True},
        ecoregion="gediz_alluvial_steppe",
        setting_basis="Shallow alluvial lake in the Gediz basin resolved by HydroLAKES centroid match.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
    3825: _profile(
        slug="hafik-golu",
        geometry_source="hydrolakes",
        geomorphic_setting="karstic_steppe_lake",
        setting={"karst": True},
        ecoregion="central_anatolia_karstic_steppe",
        setting_basis="Small karstic steppe lake in the Sivas uplands resolved by HydroLAKES centroid match.",
        selection_rationale="Curated contrast candidate resolved by HydroLAKES centroid match and cited depth evidence.",
        selection_status="curated_contrast",
    ),
}
LAKE_CONFIGS = CATALOG_PROFILES
REQUIRED_ANCHOR_IDS = (1, 17, 5, 2)
TARGET_LAKE_IDS = tuple(CATALOG_PROFILES)
DEFAULT_OUTPUT_DIR = "packages/web-ui/static/twin"
MAX_CENTER_DISTANCE_M = 25_000.0


def _archetype_profile(
    *,
    slug: str,
    archetype: str,
    representation_mode: str,
    geometry_source: str,
    geomorphic_setting: str,
    setting: dict[str, bool],
    ecoregion: str,
    setting_basis: str,
    selection_rationale: str,
    section_name: str,
    declaration_tr: str,
    selection_status: str = "flagship_archetype",
    **extra: Any,
) -> dict[str, Any]:
    profile = _profile(
        slug=slug,
        geometry_source=geometry_source,
        geomorphic_setting=geomorphic_setting,
        setting=setting,
        ecoregion=ecoregion,
        setting_basis=setting_basis,
        selection_rationale=selection_rationale,
        selection_status=selection_status,
    )
    profile.update(
        {
            "archetype": archetype,
            "representation_mode": representation_mode,
            "representation_label_tr": REPRESENTATION_LABELS_TR[representation_mode],
            "section_name": section_name,
            "declaration_tr": declaration_tr,
            **extra,
        }
    )
    return profile


NEW_TWIN_PROFILES: dict[int, dict[str, Any]] = {
    35: _archetype_profile(
        slug="ataturk-baraji",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="euphrates_impounded_canyon_reservoir",
        setting={"reservoir": True, "canyon": True},
        ecoregion="euphrates_arid_impoundment",
        setting_basis="Large Fırat impoundment in a steep canyon basin; real HydroLAKES Hylak_1348 shoreline and cached GLOBathy raster.",
        selection_rationale="Flagship reservoir #35; explicit HydroLAKES Hylak_1348 match plus cached GLOBathy depth raster.",
        section_name="Atatürk Barajı — tam havza",
        declaration_tr="Tam çanak",
        hylak_id=1348,
        max_center_distance_m=60_000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
    ),
    36: _archetype_profile(
        slug="keban-baraji",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="euphrates_impounded_mountain_reservoir",
        setting={"reservoir": True, "canyon": True},
        ecoregion="euphrates_montane_impoundment",
        setting_basis="Keban impoundment in the Fırat gorge; HydroLAKES Hylak_1332 shoreline, cached GLOBathy raster and cached OSM dam polygon osm-36.geojson.",
        selection_rationale="Flagship reservoir #36; explicit HydroLAKES Hylak_1332 match plus cached osm-36 dam geometry evidence.",
        section_name="Keban Barajı — tam havza",
        declaration_tr="Tam çanak",
        hylak_id=1332,
        aux_osm_file="osm-36.geojson",
        max_center_distance_m=60_000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
    ),
    4090: _archetype_profile(
        slug="almus-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="yesilirmak_impounded_valley_reservoir",
        setting={"reservoir": True, "canyon": True},
        ecoregion="pontic_anatolia_impoundment",
        setting_basis="Almus dam lake in the Yeşilırmak valley; HydroLAKES Hylak_14540 shoreline and cached GLOBathy raster.",
        selection_rationale="Flagship reservoir #4090; explicit HydroLAKES Hylak_14540 match plus cached GLOBathy depth raster.",
        section_name="Almus Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        hylak_id=14540,
        max_center_distance_m=25_000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
    ),
    42: _archetype_profile(
        slug="kizilirmak-deltasi",
        archetype="wetland",
        representation_mode="delta_wetland_mosaic",
        geometry_source="osm",
        geomorphic_setting="black_sea_delta_lagoon_wetland_mosaic",
        setting={"wetland": True, "delta": True, "brackish": True},
        ecoregion="central_black_sea_delta",
        setting_basis="Kızılırmak delta lagoons and herbaceous wetlands on the Central Black Sea coast; real OSM water polygons, DEM and WorldCover mosaic.",
        selection_rationale="Flagship wetland #42; bounded Bafra delta section with cached OSM water/wetland polygons.",
        section_name="Kızılırmak Deltası — Bafra lagün ve sulak alan mozaiği",
        declaration_tr="Delta mozaiği",
        bbox=[35.75, 41.50, 36.20, 41.75],
        osm_file="osm-42.geojson",
        osm_query_bbox=[35.75, 41.50, 36.20, 41.75],
    ),
    43: _archetype_profile(
        slug="gediz-deltasi",
        archetype="wetland",
        representation_mode="delta_wetland_mosaic",
        geometry_source="osm",
        geomorphic_setting="aegean_delta_lagoon_saltmarsh_mosaic",
        setting={"wetland": True, "delta": True, "brackish": True},
        ecoregion="aegean_coastal_delta",
        setting_basis="Gediz delta coastal lagoons and saltmarsh mosaic near İzmir; real OSM water polygons, DEM and WorldCover mosaic.",
        selection_rationale="Flagship wetland #43; bounded Gediz delta section with cached OSM water/wetland polygons.",
        section_name="Gediz Deltası — Ragıppaşa lagün ve tuzlu bataklık mozaiği",
        declaration_tr="Delta mozaiği",
        bbox=[26.65, 38.42, 27.15, 38.65],
        osm_file="osm-43.geojson",
        osm_query_bbox=[26.65, 38.42, 27.15, 38.65],
    ),
    41: _archetype_profile(
        slug="goksu-deltasi",
        archetype="wetland",
        representation_mode="delta_wetland_mosaic",
        geometry_source="osm",
        geomorphic_setting="mediterranean_delta_lagoon_wetland_mosaic",
        setting={"wetland": True, "delta": True, "brackish": True},
        ecoregion="cilician_coastal_delta",
        setting_basis="Göksu delta lagoons and coastal wetlands near Silifke; real OSM water polygons, DEM and WorldCover mosaic.",
        selection_rationale="Flagship wetland #41; bounded Göksu delta section with cached OSM water/wetland polygons.",
        section_name="Göksu Deltası — Akgöl lagün ve sazlık mozaiği",
        declaration_tr="Delta mozaiği",
        bbox=[33.75, 36.15, 34.35, 36.42],
        osm_file="osm-41.geojson",
        osm_query_bbox=[33.75, 36.15, 34.35, 36.42],
    ),
    21: _archetype_profile(
        slug="sakarya-nehri",
        archetype="river",
        representation_mode="river_corridor_reach",
        geometry_source="worldcover",
        geomorphic_setting="alluvial_floodplain_river_reach",
        setting={"river": True, "alluvial": True},
        ecoregion="sakarya_alluvial_floodplain",
        setting_basis="Sakarya alluvial floodplain reach near Adapazarı; real DEM valley, WorldCover class-80 channel mask and riparian corridor.",
        selection_rationale="Flagship river #21; declared Adapazarı alluvial reach with real WorldCover class-80 channel mask.",
        section_name="Sakarya Nehri — Adapazarı alüvyal taşkın ovası kesiti",
        declaration_tr="Temsili vadi kesiti",
        bbox=[30.30, 40.68, 30.60, 40.82],
        section_kind="reach",
        water_classes=[80],
    ),
    67: _archetype_profile(
        slug="firat",
        archetype="river",
        representation_mode="river_corridor_reach",
        geometry_source="worldcover",
        geomorphic_setting="canyon_valley_river_reach",
        setting={"river": True, "canyon": True},
        ecoregion="euphrates_canyon_valley",
        setting_basis="Fırat valley reach around the DB point 38.5255,38.6648 including the Keban reservoir inlet; real DEM canyon terrain, WorldCover class-80 channel mask and riparian corridor.",
        selection_rationale="Flagship river #67; declared Keban inlet valley corridor with real WorldCover class-80 channel mask.",
        section_name="Fırat — Keban girişi vadi koridoru kesiti",
        declaration_tr="Temsili vadi kesiti",
        bbox=[38.40, 38.35, 39.00, 38.70],
        section_kind="reach",
        water_classes=[80],
    ),
    23: _archetype_profile(
        slug="gediz-nehri",
        archetype="river",
        representation_mode="river_corridor_reach",
        geometry_source="worldcover",
        geomorphic_setting="graben_alluvial_river_reach",
        setting={"river": True, "alluvial": True},
        ecoregion="gediz_graben_alluvial",
        setting_basis="Gediz graben alluvial reach near Manisa; real DEM valley, WorldCover class-80 channel mask and riparian corridor.",
        selection_rationale="Flagship river #23; declared Manisa alluvial reach with real WorldCover class-80 channel mask.",
        section_name="Gediz Nehri — Manisa ovası alüvyal kesiti",
        declaration_tr="Temsili vadi kesiti",
        bbox=[27.40, 38.48, 27.70, 38.62],
        section_kind="reach",
        water_classes=[80],
    ),
    31: _archetype_profile(
        slug="karadeniz",
        archetype="sea",
        representation_mode="marine_shelf_section",
        geometry_source="worldcover",
        geomorphic_setting="black_sea_shelf_section",
        setting={"sea": True, "marine": True, "shelf": True},
        ecoregion="black_sea_southern_shelf",
        setting_basis="Sinop/Samsun Black Sea shelf section; real coastal DEM, WorldCover class-80 coastline and EMODnet DTM 2022 WCS bbox subset.",
        selection_rationale="Flagship sea #31; declared Sinop/Samsun shelf section with real open-access marine bathymetry.",
        section_name="Karadeniz — Sinop/Samsun kıyı şelfi kesiti",
        declaration_tr="Temsili kıyı şelfi kesiti",
        bbox=[35.0, 42.0, 35.6, 42.3],
        section_kind="section",
        water_classes=[80],
        marine_bathymetry=True,
    ),
    34: _archetype_profile(
        slug="marmara-denizi",
        archetype="sea",
        representation_mode="marine_shelf_section",
        geometry_source="worldcover",
        geomorphic_setting="marmara_shelf_to_trough_section",
        setting={"sea": True, "marine": True, "shelf": True, "trough": True},
        ecoregion="sea_of_marmara_north_anatolian_fault",
        setting_basis="Çınarcık/İzmit shelf-to-trough section of the Sea of Marmara; real coastal DEM, WorldCover class-80 coastline and EMODnet DTM 2022 WCS bbox subset.",
        selection_rationale="Flagship sea #34; declared Çınarcık/İzmit shelf-to-trough section with real open-access marine bathymetry.",
        section_name="Marmara Denizi — Çınarcık/İzmit şelfi-oluk kesiti",
        declaration_tr="Temsili kıyı şelfi kesiti",
        bbox=[28.75, 40.55, 29.35, 40.85],
        section_kind="section",
        water_classes=[80],
        marine_bathymetry=True,
    ),
    33: _archetype_profile(
        slug="ege-denizi",
        archetype="sea",
        representation_mode="marine_shelf_section",
        geometry_source="worldcover",
        geomorphic_setting="aegean_rocky_peninsula_shelf_section",
        setting={"sea": True, "marine": True, "shelf": True},
        ecoregion="aegean_coastal_shelf",
        setting_basis="İzmir/Karaburun-Foça rocky peninsula and shelf section; real coastal DEM, WorldCover class-80 coastline and EMODnet DTM 2022 WCS bbox subset.",
        selection_rationale="Flagship sea #33; declared İzmir/Karaburun-Foça shelf section with real open-access marine bathymetry.",
        section_name="Ege Denizi — İzmir/Karaburun-Foça kayalık yarımada ve şelf kesiti",
        declaration_tr="Temsili kıyı şelfi kesiti",
        bbox=[26.4, 38.1, 27.0, 38.7],
        section_kind="section",
        water_classes=[80],
        marine_bathymetry=True,
    ),
    32: _archetype_profile(
        slug="akdeniz",
        archetype="sea",
        representation_mode="marine_shelf_section",
        geometry_source="worldcover",
        geomorphic_setting="mediterranean_cliff_to_shelf_section",
        setting={"sea": True, "marine": True, "shelf": True, "cliff": True},
        ecoregion="mediterranean_coastal_shelf",
        setting_basis="Antalya/Finike cliff-to-shelf section; real coastal DEM, WorldCover class-80 coastline and EMODnet DTM 2022 WCS bbox subset.",
        selection_rationale="Flagship sea #32; declared Antalya/Finike cliff-to-shelf section with real open-access marine bathymetry.",
        section_name="Akdeniz — Antalya/Finike falez-deniz şelfi kesiti",
        declaration_tr="Temsili kıyı şelfi kesiti",
        bbox=[30.1, 36.15, 30.65, 36.45],
        section_kind="section",
        water_classes=[80],
        marine_bathymetry=True,
    ),
    # --- Epic 3 catalog scaling (issue #115): verified Hydrolake + GLOBathy +
    # cited-depth rows selected deterministically offline. Every profile uses
    # an explicit HydroLAKES Hylak_id and claims no field characteristic that
    # is absent from the bundle metadata.
    2961: _archetype_profile(
        slug="akgol-2961",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_174158 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #2961; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Akgöl — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=174158,
        max_center_distance_m=25000.0,
    ),
    3007: _archetype_profile(
        slug="suluklu-gol",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_1369373 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #3007; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Sülüklü Göl — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1369373,
        max_center_distance_m=25000.0,
    ),
    3046: _archetype_profile(
        slug="balik-golu",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_14583 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #3046; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Balık Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=14583,
        max_center_distance_m=25000.0,
    ),
    3081: _archetype_profile(
        slug="uzungol",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_172353 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #3081; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Uzungöl — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=172353,
        max_center_distance_m=25000.0,
    ),
    4020: _archetype_profile(
        slug="nazik-golu",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_14657 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #4020; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Nazik Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=14657,
        max_center_distance_m=25000.0,
    ),
    4246: _archetype_profile(
        slug="yayla-golu",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_173527 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #4246; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Yayla Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=173527,
        max_center_distance_m=25000.0,
    ),
    4952: _archetype_profile(
        slug="karamik-golu",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_1368523 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #4952; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Karamık Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1368523,
        max_center_distance_m=25000.0,
    ),
    5007: _archetype_profile(
        slug="ladik-golu",
        archetype="lake",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="hydrolake_polygon_lake_basin",
        setting={"lake": True},
        ecoregion="turkey_inland_water_body",
        setting_basis="HydroLAKES Hylak_1365755 shoreline and cached GLOBathy raster match; no field characteristic claimed beyond bundle metadata.",
        selection_rationale="Catalog-scale verified lake #5007; exact HydroLAKES Hylak_id and cached GLOBathy raster plus cited depth evidence.",
        section_name="Ladik Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1365755,
        max_center_distance_m=25000.0,
    ),
    2950: _archetype_profile(
        slug="golbasi-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_172803 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #2950; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Gölbaşı Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=172803,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    3434: _archetype_profile(
        slug="sucullu-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_1368586 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #3434; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Sücüllü Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1368586,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    3479: _archetype_profile(
        slug="demirkopru-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_14674 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #3479; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Demirköprü Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=14674,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    3689: _archetype_profile(
        slug="eymir-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_1366709 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #3689; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Eymir Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1366709,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    4820: _archetype_profile(
        slug="cakil-goleti",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_1366562 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #4820; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Çakıl Göleti — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1366562,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    4822: _archetype_profile(
        slug="tasoluk-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_1366566 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #4822; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Taşoluk Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1366566,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    4872: _archetype_profile(
        slug="derince-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_1369589 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #4872; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Derince Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=1369589,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    4998: _archetype_profile(
        slug="tahtali-baraj-golu",
        archetype="reservoir",
        representation_mode="full_basin",
        geometry_source="hydrolakes",
        geomorphic_setting="impounded_reservoir_basin",
        setting={"reservoir": True},
        ecoregion="turkey_reservoir_body",
        setting_basis="HydroLAKES Hylak_14714 reservoir polygon and cached GLOBathy raster; DB type is reservoir.",
        selection_rationale="Catalog-scale verified reservoir #4998; exact HydroLAKES Hylak_id and cached GLOBathy raster.",
        section_name="Tahtalı Baraj Gölü — tam havza",
        declaration_tr="Tam çanak",
        selection_status="catalog_scale_verified",
        hylak_id=14714,
        max_center_distance_m=25000.0,
        dam_outlet_source="hydrolakes_pour_point",
        depth_evidence_policy="no_cited_max",
        use_cited_depth_evidence=True,
    ),
    4244: _archetype_profile(
        slug="bolluk-golu",
        archetype="wetland",
        representation_mode="delta_wetland_mosaic",
        geometry_source="hydrolakes",
        geomorphic_setting="inland_wetland_lake_basin",
        setting={"wetland": True},
        ecoregion="turkey_inland_wetland",
        setting_basis="HydroLAKES Hylak_173376 wetland lake polygon; DB type is wetland; no depth raster claimed (honest no_bathymetry).",
        selection_rationale="Catalog-scale verified wetland #4244; exact HydroLAKES Hylak_id and cited depth evidence.",
        section_name="Bolluk Gölü — sulak alan mozaiği",
        declaration_tr="Delta mozaiği",
        selection_status="catalog_scale_verified",
        hylak_id=173376,
        max_center_distance_m=25000.0,
        use_cited_depth_evidence=True,
    ),
}
ALL_TWIN_CONFIGS: dict[int, dict[str, Any]] = {**CATALOG_PROFILES, **NEW_TWIN_PROFILES}
FLAGSHIP_ARCHETYPE_IDS = tuple(NEW_TWIN_PROFILES)
_MAX_DEPTH_NOISE = (
    "kuyu",
    "sondaj",
    "yeraltı",
    "yer altı",
    "seki",
    "secchi",
    "odak",
    "deprem",
    # Non-lake voids/cores: Tuz Gölü p.589147 p.10 quotes a 90 m karst obruk
    # (sinkhole), Köyceğiz core-length rows mention sediment cores ("karotun").
    # "karotların" table headers state real lake water depths and are kept.
    "obruk",
    "obruğ",
    "sinkhole",
    "borehole",
    "karotun",
)
_MAX_DEPTH_KEYWORDS = ("maksimum derinli", "en derin", "maximum depth", "max depth", "max. depth")
# Water-level/stage-elevation context quotes are not lake bathymetry (issue #101):
# Manyas p212577:9 quotes ``14,25 m yükseltide`` (a stage elevation), not a depth.
_STAGE_TOKENS_TR = r"(?:yükselti(?:de|ye|den)?|yükseklik(?:te)?|kot(?:u|una|unda)?|rakım)"
_STAGE_TOKENS_EN = (
    r"(?:water\s+level|lake\s+level|water\s+elevation|lake\s+elevation|stage\s+elevation)"
)


def _is_stage_water_level_quote(quote: str, value_si: float) -> bool:
    """True when the quote's own value is a stage/water-level elevation, not depth.

    Only the row's numeric value adjacent to an elevation token counts, so genuine
    depth quotes that mention an unrelated lake-bank elevation stay valid (e.g.
    Beyşehir 4.2 m depth at 1118.6 m kotu, Abant 18 m at 1345 m yükseklik).
    """
    if not math.isfinite(value_si) or value_si <= 0:
        return False
    compact = f"{value_si:.4f}".rstrip("0").rstrip(".")
    candidates = {compact, compact.replace(".", ",")}
    if float(value_si).is_integer():
        candidates.add(str(int(value_si)))
    number = (
        "(?:"
        + "|".join(re.escape(item) for item in sorted(candidates, key=len, reverse=True))
        + ")"
    )
    patterns = (
        re.compile(
            rf"(?<![\d.,]){number}\s*(?:m|cm)?\s*{_STAGE_TOKENS_TR}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b{_STAGE_TOKENS_TR}\s*(?:=|:)?\s*{number}\s*(?:m|cm)?\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"(?<![\d.,]){number}\s*(?:m|ft)?\s*{_STAGE_TOKENS_EN}",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b{_STAGE_TOKENS_EN}\s*(?:=|:)?\s*{number}\s*(?:m|ft)?\b",
            re.IGNORECASE,
        ),
    )
    return any(pattern.search(quote) for pattern in patterns)


DEPTH_DIVERGENCE_THRESHOLD = 2.0
_GEOLOGY_PATTERNS = {
    "volcanic": re.compile(r"volkan|volcanic|bazalt|basalt", re.IGNORECASE),
    "karst": re.compile(
        r"karstik (bir )?göl|karst (lake|crater|basin)|karstic (lake|crater|basin)",
        re.IGNORECASE,
    ),
    "salt_crust": re.compile(
        r"tuz kabuğ|tuz kabuk|salt crust|tuz çökel|halit|evaporit", re.IGNORECASE
    ),
}
_HYDROMAGNESITE_RE = re.compile(
    r"hidromanyezit|hidromagnezit|hydromagnesite|hydro[- ]?magnesite", re.IGNORECASE
)
_PPT_PATTERNS = (
    re.compile(r"‰\s*(\d+(?:[.,]\d+)?)"),
    re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:‰|ppt|g/l)", re.IGNORECASE),
)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    return haversine_m(lon1, lat1, lon2, lat2)


def _resolve_input_dir(explicit: str | None, env_name: str, repo_rel: str, cache_dir: Path) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    import os

    configured = os.environ.get(env_name)
    if configured:
        return Path(configured).expanduser()
    repo_candidate = _repo_root() / repo_rel
    if repo_candidate.is_dir():
        return repo_candidate
    return cache_dir / "gold" / Path(repo_rel).name


def _connect_ro(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _load_water_body(
    conn: sqlite3.Connection,
    lake_id: int,
    *,
    expected_type: str = "lake",
    allow_missing_coords: bool = False,
) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, name_tr, name_en, type, basin, lat, lon, area_km2 FROM water_bodies WHERE id = ?",
        (lake_id,),
    ).fetchone()
    if row is None:
        raise ValueError(f"unknown water_body_id in database: {lake_id}")
    record = dict(row)
    if record.get("type") != expected_type:
        raise ValueError(f"water_body_id {lake_id} is not a {expected_type}: {record.get('type')}")
    if not allow_missing_coords and (record.get("lat") is None or record.get("lon") is None):
        raise ValueError(f"water_body_id {lake_id} has no center coordinates")
    return record


def _cite_snippet(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "measurement_id": int(row["id"]),
        "paper_id": int(row["paper_id"]),
        "page_no": int(row["page_no"]),
        "quote_span": str(row["quote_span"]),
        "extraction_method": str(row["extraction_method"]),
        "confidence": float(row["confidence"]) if row["confidence"] is not None else None,
    }


def load_depth_evidence(conn: sqlite3.Connection, lake_id: int) -> dict[str, Any]:
    """Select cited lake max-depth evidence; keep conflicting values separate."""
    rows = conn.execute(
        """SELECT id, paper_id, page_no, quote_span, extraction_method, confidence, value_si
           FROM measurements
           WHERE water_body_id = ? AND property_key = 'depth' AND unit_si = 'm'
             AND measurement_kind = 'observation' AND paper_id IS NOT NULL AND page_no > 0
             AND trim(coalesce(quote_span, '')) != ''
             AND trim(coalesce(extraction_method, '')) != ''
             AND value_si > 0 AND value_si <= 1000
           ORDER BY value_si DESC, confidence DESC, paper_id, page_no, id""",
        (lake_id,),
    ).fetchall()
    valid: list[sqlite3.Row] = []
    for row in rows:
        quote = str(row["quote_span"])
        lowered = quote.lower()
        if "derin" not in lowered and "depth" not in lowered:
            continue
        if any(noise in lowered for noise in _MAX_DEPTH_NOISE):
            continue
        if _is_stage_water_level_quote(quote, float(row["value_si"])):
            continue
        if not math.isfinite(float(row["value_si"])):
            continue
        valid.append(row)
    if not valid:
        raise ValueError(f"no cited lake depth observation rows for water_body_id={lake_id}")
    max_rows = [
        row
        for row in valid
        if any(keyword in str(row["quote_span"]).lower() for keyword in _MAX_DEPTH_KEYWORDS)
    ]
    pool = max_rows or valid
    grouped: dict[float, list[sqlite3.Row]] = {}
    for row in pool:
        grouped.setdefault(round(float(row["value_si"]), 2), []).append(row)
    corroborated = [(value, items) for value, items in grouped.items() if len(items) >= 2]
    if corroborated:
        chosen_value = max(corroborated, key=lambda item: item[0])[0]
        chosen_rows = grouped[chosen_value]
        selection_rule = "largest_cited_maximum_depth_with_at_least_two_evidence_rows"
    else:
        chosen_value = max(grouped)
        chosen_rows = grouped[chosen_value]
        selection_rule = "largest_single_cited_maximum_depth_when_no_corroborated_value"
    chosen_rows = sorted(
        chosen_rows,
        key=lambda row: (
            -(float(row["confidence"]) if row["confidence"] is not None else 0.0),
            int(row["paper_id"]),
            int(row["page_no"]),
            int(row["id"]),
        ),
    )
    chosen = _cite_snippet(chosen_rows[0])
    chosen["value_m"] = chosen_value
    chosen["evidence_rows_for_value"] = len(chosen_rows)
    all_values: dict[float, list[sqlite3.Row]] = {}
    for row in valid:
        all_values.setdefault(round(float(row["value_si"]), 2), []).append(row)
    observations = []
    for value in sorted(all_values, reverse=True):
        items = sorted(
            all_values[value],
            key=lambda row: (
                -(float(row["confidence"]) if row["confidence"] is not None else 0.0),
                int(row["paper_id"]),
                int(row["page_no"]),
                int(row["id"]),
            ),
        )
        observations.append(
            {
                "value_m": value,
                "evidence_count": len(items),
                "evidence": _cite_snippet(items[0]),
            }
        )
    evidence_payload = {"chosen": chosen, "observations": observations}
    return {
        "max_depth_m": float(chosen_value),
        "max_depth_evidence": chosen,
        "depth_observations": observations,
        "selection_rule": selection_rule,
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(evidence_payload)).hexdigest(),
        "valid_row_count": len(valid),
    }


def load_geology_evidence(conn: sqlite3.Connection, lake_id: int) -> dict[str, Any]:
    """Select cited geology-characteristic observation rows by keyword, deterministic."""
    rows = conn.execute(
        """SELECT id, paper_id, page_no, quote_span, extraction_method, confidence,
                  property_key, value_si, unit_si
           FROM measurements
           WHERE water_body_id = ? AND measurement_kind = 'observation'
             AND paper_id IS NOT NULL AND page_no > 0
             AND trim(coalesce(quote_span, '')) != ''
             AND trim(coalesce(extraction_method, '')) != ''
           ORDER BY confidence DESC, paper_id, page_no, id""",
        (lake_id,),
    ).fetchall()
    records: dict[str, list[dict[str, Any]]] = {}
    counts: dict[str, int] = {}
    for key, pattern in _GEOLOGY_PATTERNS.items():
        matched = [row for row in rows if pattern.search(str(row["quote_span"]))]
        counts[key] = len(matched)
        selected: list[dict[str, Any]] = []
        for row in sorted(
            matched,
            key=lambda r: (
                -(float(r["confidence"]) if r["confidence"] is not None else 0.0),
                int(r["paper_id"]),
                int(r["page_no"]),
                int(r["id"]),
            ),
        )[:3]:
            selected.append(
                {
                    "observation_id": f"obs:measurement:{int(row['id'])}",
                    "source": "geology",
                    "record_id": str(int(row["id"])),
                    "paper_id": int(row["paper_id"]),
                    "page_no": int(row["page_no"]),
                    "quote_span": str(row["quote_span"]),
                    "extraction_method": str(row["extraction_method"]),
                    "confidence": float(row["confidence"])
                    if row["confidence"] is not None
                    else None,
                    "key": key,
                    "field": str(row["property_key"] or key),
                    "value": float(row["value_si"]) if row["value_si"] is not None else None,
                    "unit": str(row["unit_si"] or ""),
                }
            )
        records[key] = selected
    payload = {"records": records, "counts": counts}
    return {
        "records": records,
        "counts": counts,
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
        "valid_row_count": len(rows),
        "matched_total": sum(counts.values()),
    }


def _parse_ppt(value: str) -> float | None:
    try:
        number = float(value.replace(",", "."))
    except ValueError:
        return None
    return number if math.isfinite(number) and 0.0 < number <= 100.0 else None


def load_chemistry_evidence(conn: sqlite3.Connection, lake_id: int) -> dict[str, Any]:
    """Extract cited pH rows and salinity-quote thresholds without averaging."""
    ph_rows = conn.execute(
        """SELECT id, paper_id, page_no, quote_span, extraction_method, confidence, value_si
           FROM measurements
           WHERE water_body_id = ? AND property_key = 'ph' AND measurement_kind = 'observation'
             AND (unit_si = '' OR unit_si IS NULL) AND value_si >= 5 AND value_si <= 11
             AND paper_id IS NOT NULL AND page_no > 0
             AND trim(coalesce(quote_span, '')) != ''
             AND trim(coalesce(extraction_method, '')) != ''
           ORDER BY confidence DESC, paper_id, page_no, id""",
        (lake_id,),
    ).fetchall()
    ph_records = []
    for row in sorted(
        ph_rows,
        key=lambda r: (
            -(float(r["confidence"]) if r["confidence"] is not None else 0.0),
            int(r["paper_id"]),
            int(r["page_no"]),
            int(r["id"]),
        ),
    )[:3]:
        snippet = _cite_snippet(row)
        snippet["value_ph"] = round(float(row["value_si"]), 3)
        ph_records.append(snippet)
    ph_values = [round(float(row["value_si"]), 3) for row in ph_rows]

    sal_rows = conn.execute(
        """SELECT id, paper_id, page_no, quote_span, extraction_method, confidence, value_si
           FROM measurements
           WHERE water_body_id = ? AND property_key = 'salinity'
             AND measurement_kind = 'observation' AND paper_id IS NOT NULL AND page_no > 0
             AND trim(coalesce(quote_span, '')) != ''
             AND trim(coalesce(extraction_method, '')) != ''
           ORDER BY confidence DESC, paper_id, page_no, id""",
        (lake_id,),
    ).fetchall()
    sal_records: list[dict[str, Any]] = []
    seen_paper_pages: set[tuple[int, int]] = set()
    for row in sal_rows:
        quote = str(row["quote_span"])
        extracted = []
        for pattern in _PPT_PATTERNS:
            for match in pattern.finditer(quote):
                value = _parse_ppt(match.group(1))
                if value is not None:
                    extracted.append(value)
        if not extracted:
            continue
        key = (int(row["paper_id"]), int(row["page_no"]))
        if key in seen_paper_pages:
            continue
        seen_paper_pages.add(key)
        snippet = _cite_snippet(row)
        snippet["extracted_ppt_values"] = extracted
        sal_records.append(snippet)
        if len(sal_records) >= 3:
            break
    all_ppt = [value for record in sal_records for value in record["extracted_ppt_values"]]
    max_ppt = max(all_ppt) if all_ppt else None
    high_salinity = bool(max_ppt is not None and max_ppt >= 5.0)
    ph_evidence_ids = [f"paper:{r['paper_id']}:p{r['page_no']}" for r in ph_records]
    sal_evidence_ids = [f"paper:{r['paper_id']}:p{r['page_no']}" for r in sal_records]
    payload = {
        "ph_records": ph_records,
        "salinity_records": sal_records,
        "ph_min": min(ph_values) if ph_values else None,
        "ph_max": max(ph_values) if ph_values else None,
    }
    return {
        "ph_count": len(ph_rows),
        "ph_min": min(ph_values) if ph_values else None,
        "ph_max": max(ph_values) if ph_values else None,
        "ph_records": ph_records,
        "high_salinity": high_salinity,
        "salinity_quote_ppt_max": max_ppt,
        "salinity_records": sal_records,
        "ph_evidence_ids": ph_evidence_ids,
        "salinity_evidence_ids": sal_evidence_ids,
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
        "valid_ph_row_count": len(ph_rows),
        "valid_salinity_quote_row_count": len(sal_records),
    }


_THEME_PATTERNS = {
    "posidonia": re.compile(
        r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:Posidonia|Zostera)(?![A-Za-z])|deniz çayır|deniz cayir|seagrass",
        re.IGNORECASE,
    ),
    "pelican": re.compile(
        r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:Pelecanus|pelikan|pelican)(?![A-Za-zçğıöşüÇĞİÖŞÜ])",
        re.IGNORECASE,
    ),
    "reed_bed": re.compile(
        r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:Phragmites|sazlık|sazlik|reed\s*bed|reedbed|kamış)(?![A-Za-zçğıöşüÇĞİÖŞÜ])",
        re.IGNORECASE,
    ),
    "seabird": re.compile(
        r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:Larus|Chroicocephalus|Ichthyaetus|Sterna|Thalasseus|Sternula|Phalacrocorax|martı|deniz kuşu|seabird)(?![A-Za-zçğıöşüÇĞİÖŞÜ])",
        re.IGNORECASE,
    ),
}
_THEME_KEYS_BY_ARCHETYPE = {
    "lake": (),
    "reservoir": (),
    "wetland": ("pelican", "reed_bed"),
    "river": ("reed_bed",),
    "sea": ("posidonia", "seabird"),
}
_THEME_FALSE_POSITIVE_PATTERNS = {
    "seabird": re.compile(
        r"(?<![a-z])(?:seabird|sea-bird)\s+(?:sbe|ctd|sensor|electronics|\d)|"
        r"seabird\s+sensor",
        re.IGNORECASE,
    ),
}
_THEME_REAL_TAXON_PATTERNS = {
    "seabird": re.compile(
        r"(?<![A-Za-zçğıöşüÇĞİÖŞÜ])(?:Larus|Chroicocephalus|Ichthyaetus|Sterna|"
        r"Thalasseus|Sternula|Phalacrocorax|martı|deniz kuşu)(?![A-Za-zçğıöşüÇĞİÖŞÜ])",
        re.IGNORECASE,
    ),
}

# Canonical project units per property (mirrors normalize units/quality tables).
_PROPERTY_CANONICAL_UNITS: dict[str, frozenset[str]] = {
    "area": frozenset({"m²"}),
    "volume": frozenset({"m³"}),
    "temperature": frozenset({"°C"}),
    "conductivity": frozenset({"mS/cm"}),
    "pressure": frozenset({"Pa"}),
    "flow": frozenset({"m³/s"}),
    "density": frozenset({"kg/m³"}),
    "depth": frozenset({"m"}),
    "length": frozenset({"m"}),
    "ph": frozenset({"", "1", "dimensionless"}),
    "turbidity": frozenset({"NTU"}),
    "alkalinity": frozenset({"meq/L"}),
    "salinity": frozenset({"‰", "mS/cm"}),
    "hardness": frozenset({"oF"}),
    "precipitation": frozenset({"mm/yıl"}),
    "dissolved_oxygen": frozenset({"g/m³"}),
    "nitrogen": frozenset({"g/m³"}),
    "phosphorus": frozenset({"g/m³"}),
    "concentration": frozenset({"g/m³", "adet/100mL"}),
    "microbiology": frozenset({"adet/100mL"}),
    "mass_flow": frozenset({"t/y"}),
    "rate": frozenset({"mm/yıl"}),
}
_WATER_QUALITY_UNITS: dict[str, frozenset[str]] = {
    "temperature": frozenset({"°C"}),
    "dissolved_oxygen": frozenset({"g/m³"}),
    "conductivity": frozenset({"mS/cm"}),
    "salinity": frozenset({"‰"}),
}
_PROPERTY_PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "area": (0.0, 1.0e15),
    "volume": (0.0, 1.0e15),
    "temperature": (-5.0, 50.0),
    "conductivity": (0.0, 1000.0),
    "pressure": (0.0, 1.0e9),
    "flow": (0.0, 1.0e7),
    "density": (0.0, 30_000.0),
    "depth": (0.0, 1000.0),
    "length": (0.0, 10_000.0),
    "ph": (0.0, 14.0),
    "turbidity": (0.0, 10_000.0),
    "alkalinity": (0.0, 1000.0),
    "salinity": (0.0, 100.0),
    "hardness": (0.0, 10_000.0),
    "precipitation": (0.0, 5000.0),
    "dissolved_oxygen": (0.0, 30.0),
    "nitrogen": (0.0, 10_000.0),
    "phosphorus": (0.0, 10_000.0),
    "concentration": (0.0, 1.0e9),
    "microbiology": (0.0, 1.0e9),
    "mass_flow": (0.0, 1.0e9),
    "rate": (0.0, 10_000.0),
}
# Markers/aliases are folded with tr_fold (ASCII lowercase).
_PROPERTY_QUOTE_MARKERS: dict[str, tuple[str, ...]] = {
    "temperature": ("sicakli", "sicaklik", "temperature"),
    "dissolved_oxygen": (
        "cozunmus oksijen",
        "dissolved oxygen",
        "oksijen",
        "oxygen",
    ),
    "conductivity": (
        "elektriksel iletkenli",
        "iletkenli",
        "iletkenlik",
        "conductivity",
        "ec",
    ),
    "salinity": ("tuzlulu", "tuzluluk", "salinity"),
    "depth": ("derinli", "derinlik", "depth"),
    "length": ("uzunlu", "uzunluk", "length", "boy"),
    "area": ("yuzolcum", "surface area", "alan", "area"),
    "volume": ("hacim", "hacmi", "volume"),
    "ph": ("ph",),
    "hardness": ("sertli", "sertlik", "hardness"),
    "concentration": (
        "konsantrasyon",
        "concentration",
        "derisim",
        "seviye",
        "level",
    ),
    "flow": ("debi", "akim", "akimi", "flow"),
    "precipitation": ("yagis", "precipitation", "rainfall"),
}
_PROPERTY_UNIT_ALIASES: dict[str, tuple[str, ...]] = {
    "temperature": ("°c", "ºc", "° c", "santigrat"),
    "dissolved_oxygen": ("mg/l", "mg li", "g/m3", "g/m³", "ppm"),
    "conductivity": (
        "ms/cm",
        "µs/cm",
        "μs/cm",
        "us/cm",
        "ds/m",
        "µmhos",
        "μmhos",
        "micromhos",
    ),
    "salinity": ("‰", "ppt", "psu", "promil", "g/l"),
    "depth": ("m",),
    "length": ("m",),
    "area": ("m²", "m2", "km²", "km2", "ha", "hektar"),
    "volume": ("m³", "m3", "l"),
    "ph": ("ph",),
    "hardness": ("of", "°f"),
    "concentration": ("mg/l", "mg/kg", "mg kg-1", "g/l", "g/m³", "g/m3", "µg/l", "ug/l"),
    "flow": ("m3/s", "m³/s", "m3/sn", "l/s"),
    "precipitation": ("mm/yıl", "mm/yil", "mm"),
}
_UNSUPPORTED_QUOTE_CONTEXT_MARKERS = (
    "serum",
    "oven",
    "firin",
    "otoklav",
    "autoclave",
    "incubat",
    "kultur",
    "thermostat",
    "air temperature",
    "hava sicaklik",
    "hava sicakligi",
    "foreseen",
    "projection",
    "scenario",
    "senaryo",
    "projeksiyon",
    "climate change",
    "iklim degisikligi",
    "biyokimyasal oksijen",
    "kimyasal oksijen",
)
_EVIDENCE_NUMBER_RE = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?)(?![\d])")
_EVIDENCE_WINDOW_CHARS = 70


def _quote_numbers(text: str) -> list[float]:
    """Parse decimal numbers from a folded quote, accepting Turkish commas."""
    values: list[float] = []
    for match in _EVIDENCE_NUMBER_RE.finditer(text):
        try:
            values.append(float(match.group(1).replace(",", ".")))
        except ValueError:
            continue
    return values


def _window_has_unit_alias(window: str, aliases: tuple[str, ...]) -> bool:
    """Return True when a unit alias appears as a bounded token in the window."""
    for alias in aliases:
        if alias in {"m", "l"}:
            pattern = r"(?<![a-z])" + re.escape(alias) + r"(?![a-z0-9²³])"
        else:
            pattern = r"(?<![a-z])" + re.escape(alias) + r"(?![a-z])"
        if re.search(pattern, window):
            return True
    return False


def _value_supported_by_numbers(
    value_si: float,
    raw_value: float | None,
    numbers: list[float],
) -> bool:
    """Check exact value/raw match or a range midpoint in the quote window."""
    for number in numbers:
        if abs(number - value_si) <= max(0.01, abs(value_si) * 0.01):
            return True
        if raw_value is not None and abs(number - raw_value) <= max(0.02, abs(raw_value) * 0.015):
            return True
    for index, first in enumerate(numbers):
        for second in numbers[index + 1 : index + 5]:
            midpoint = (first + second) / 2.0
            if abs(midpoint - value_si) <= max(0.03, abs(value_si) * 0.025):
                return True
    return False


def _quote_supports_row(row: sqlite3.Row, property_key: str) -> bool:
    """Require property keyword, unit and value co-located inside the quote."""
    quote = tr_fold(str(row["quote_span"] or ""))
    if not quote:
        return False
    if any(marker in quote for marker in _UNSUPPORTED_QUOTE_CONTEXT_MARKERS):
        return False
    markers = _PROPERTY_QUOTE_MARKERS.get(property_key, ())
    aliases = _PROPERTY_UNIT_ALIASES.get(property_key, ())
    if not markers or not aliases:
        return False
    value_si = float(row["value_si"])
    raw_value = float(row["value"]) if row["value"] is not None else None
    for marker in markers:
        right = r"(?![a-z0-9])" if marker in {"ec", "ph", "boy"} else ""
        pattern = r"(?<![a-z0-9])" + re.escape(marker) + right
        for match in re.finditer(pattern, quote):
            window = quote[
                max(0, match.start() - _EVIDENCE_WINDOW_CHARS) : min(
                    len(quote), match.end() + _EVIDENCE_WINDOW_CHARS
                )
            ]
            if not _window_has_unit_alias(window, aliases):
                continue
            if _value_supported_by_numbers(value_si, raw_value, _quote_numbers(window)):
                return True
    return False


def _row_passes_evidence_gate(
    row: sqlite3.Row,
    *,
    allowed_units: dict[str, frozenset[str]] | None = None,
) -> bool:
    """Fail-closed unit, plausibility and quote-consistency gate for evidence rows."""
    property_key = str(row["property_key"] or "")
    units = allowed_units or _PROPERTY_CANONICAL_UNITS
    canonical = units.get(property_key)
    if canonical is None or str(row["unit_si"] or "") not in canonical:
        return False
    raw_value = row["value_si"]
    if raw_value is None:
        return False
    try:
        value = float(raw_value)
    except TypeError, ValueError:
        return False
    if not math.isfinite(value):
        return False
    bounds = _PROPERTY_PLAUSIBLE_RANGES.get(property_key)
    if bounds is None:
        return False
    lower, upper = bounds
    if property_key == "salinity" and str(row["unit_si"] or "") == "mS/cm":
        lower, upper = 0.0, 1000.0
    if not (lower <= value <= upper):
        return False
    return _quote_supports_row(row, property_key)


def _theme_quote_matches(key: str, quote: str) -> bool:
    """Match an archetype theme keyword while rejecting instrument false positives."""
    pattern = _THEME_PATTERNS[key]
    if not pattern.search(quote):
        return False
    false_positive = _THEME_FALSE_POSITIVE_PATTERNS.get(key)
    if false_positive is not None and false_positive.search(quote):
        real_taxon = _THEME_REAL_TAXON_PATTERNS.get(key)
        if real_taxon is None or not real_taxon.search(quote):
            return False
    return True


def load_water_quality_evidence(
    conn: sqlite3.Connection,
    lake_id: int,
    properties: tuple[str, ...] = ("temperature", "dissolved_oxygen", "conductivity"),
) -> dict[str, Any]:
    """Load cited water-quality observations (temperature, DO, conductivity).

    Existing lake bundles keep their original chemistry summary; this loader
    feeds the new multi-archetype sections with real SQLite citations.
    """
    records: list[dict[str, Any]] = []
    summary: dict[str, dict[str, Any]] = {}
    placeholders = ",".join("?" for _ in properties)
    rows = conn.execute(
        f"""SELECT id, paper_id, page_no, quote_span, extraction_method, confidence,
                   property_key, value, unit_raw, value_si, unit_si
            FROM measurements
            WHERE water_body_id = ? AND measurement_kind = 'observation'
              AND property_key IN ({placeholders})
              AND paper_id IS NOT NULL AND page_no > 0
              AND trim(coalesce(quote_span, '')) != ''
              AND trim(coalesce(extraction_method, '')) != ''
              AND value_si IS NOT NULL
            ORDER BY confidence DESC, paper_id, page_no, id""",
        (lake_id, *properties),
    ).fetchall()
    valid_rows = [
        row
        for row in rows
        if str(row["property_key"]) in _WATER_QUALITY_UNITS
        and _row_passes_evidence_gate(row, allowed_units=_WATER_QUALITY_UNITS)
    ]
    for prop in properties:
        prop_rows = [row for row in valid_rows if str(row["property_key"]) == prop]
        summary[prop] = {
            "count": len(prop_rows),
            "min": round(min(float(r["value_si"]) for r in prop_rows), 4) if prop_rows else None,
            "max": round(max(float(r["value_si"]) for r in prop_rows), 4) if prop_rows else None,
            "unit": str(prop_rows[0]["unit_si"]) if prop_rows and prop_rows[0]["unit_si"] else None,
            "records": [],
        }
        for row in prop_rows[:2]:
            snippet = _cite_snippet(row)
            snippet.update(
                {
                    "property_key": prop,
                    "value_si": round(float(row["value_si"]), 4),
                    "unit_si": str(row["unit_si"] or ""),
                }
            )
            records.append(snippet)
            summary[prop]["records"].append(snippet)
    payload = {"records": records, "summary": summary}
    return {
        "records": records,
        "summary": summary,
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
        "valid_row_count": len(valid_rows),
    }


def load_theme_evidence(
    conn: sqlite3.Connection,
    lake_id: int,
    archetype: str,
) -> dict[str, Any]:
    """Extract cited literature observation quotes for archetype theme entities."""
    keys = _THEME_KEYS_BY_ARCHETYPE.get(archetype, ())
    rows = conn.execute(
        """SELECT id, paper_id, page_no, property_key, value, unit_raw, value_si, unit_si,
                  quote_span, extraction_method, confidence
           FROM measurements
           WHERE water_body_id = ? AND measurement_kind = 'observation'
             AND paper_id IS NOT NULL AND page_no > 0
             AND trim(coalesce(quote_span, '')) != ''
             AND trim(coalesce(extraction_method, '')) != ''
           ORDER BY confidence DESC, paper_id, page_no, id""",
        (lake_id,),
    ).fetchall()
    valid_rows = [row for row in rows if _row_passes_evidence_gate(row)]
    records: dict[str, list[dict[str, Any]]] = {}
    counts: dict[str, int] = {}
    for key in keys:
        matched = [row for row in valid_rows if _theme_quote_matches(key, str(row["quote_span"]))]
        counts[key] = len(matched)
        selected: list[dict[str, Any]] = []
        for row in matched[:3]:
            selected.append(
                {
                    "observation_id": f"obs:theme:{key}:{int(row['id'])}",
                    "source": "theme",
                    "record_id": str(int(row["id"])),
                    "paper_id": int(row["paper_id"]),
                    "page_no": int(row["page_no"]),
                    "quote_span": str(row["quote_span"]),
                    "extraction_method": str(row["extraction_method"]),
                    "confidence": float(row["confidence"])
                    if row["confidence"] is not None
                    else None,
                    "key": key,
                    "field": str(row["property_key"] or key),
                    "value": float(row["value_si"]) if row["value_si"] is not None else None,
                    "unit": str(row["unit_si"] or ""),
                }
            )
        records[key] = selected
    payload = {"records": records, "counts": counts}
    return {
        "records": records,
        "counts": counts,
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
        "valid_row_count": len(valid_rows),
        "matched_total": sum(counts.values()),
    }


def load_species_evidence(conn: sqlite3.Connection, lake_id: int) -> dict[str, Any]:
    """Load real SQLite paper_species rows joined to species for a water body."""
    rows = conn.execute(
        """SELECT ps.id, ps.paper_id, ps.water_body_id, ps.page_no, ps.quote,
                  ps.count_value, ps.count_unit, ps.life_stage, ps.habitat,
                  s.scientific_name, s.vernacular_tr, s.taxon_id
           FROM paper_species ps
           JOIN species s ON s.id = ps.species_id
           WHERE ps.water_body_id = ?
           ORDER BY ps.paper_id, ps.page_no, ps.id""",
        (lake_id,),
    ).fetchall()
    records = [dict(row) for row in rows]
    payload = {"records": records, "count": len(records)}
    return {
        "records": records,
        "count": len(records),
        "status": "paper_species_rows" if records else "no_paper_species_rows_in_sqlite",
        "evidence_sha256": hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
    }


def _ensure_geometry_input(
    cache: TwinCache,
    geometry_dir: Path,
    lake_id: int,
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    osm_file = str(config.get("osm_file") or f"osm-{lake_id}.geojson")
    source = geometry_dir / osm_file
    key = f"gold/geometry/{osm_file}"
    manifest_path = geometry_dir / f"osm-{lake_id}.manifest.json"
    manifest: dict[str, Any] = {}
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    cached = cache.ledger.get(key) if isinstance(cache.ledger.get(key), dict) else {}
    extra: dict[str, Any] = {}
    for field in (
        "source_url",
        "match_method",
        "confidence",
        "attribution",
        "query_name",
    ):
        if field in cached:
            extra[field] = cached[field]
        if field in manifest:
            extra[field] = manifest[field]
    if not source.is_file() and not (cache.root / key).is_file():
        raise FileNotFoundError(
            f"cached OSM polygon missing for lake {lake_id}: {source} / {cache.root / key}"
        )
    source_url = str(
        manifest.get("source_url")
        or cached.get("source_url")
        or extra.get("source_url")
        or "https://www.openstreetmap.org/"
    )
    manifest_query = manifest.get("query")
    is_overpass = bool(
        config.get("osm_query_bbox") is not None
        or "overpass" in source_url.lower()
        or "overpass" in str(cached.get("source_url") or "").lower()
        or "overpass" in str(cached.get("dataset") or "").lower()
        or isinstance(manifest_query, str)
    )
    dataset_kind = "osm_water" if is_overpass else "osm"
    entry = cache.ensure_local(
        key,
        source,
        dataset_kind,
        source_url=source_url,
        retrieved_at=str(manifest.get("retrieved_at") or cached.get("retrieved_at") or "") or None,
        extra=extra,
    )
    if manifest.get("source_sha256") and manifest["source_sha256"] != entry["sha256"]:
        raise ValueError(
            f"OSM polygon sha256 mismatch for lake {lake_id}: manifest {manifest['source_sha256']} != {entry['sha256']}"
        )
    payload = json.loads(Path(entry["path"]).read_text(encoding="utf-8"))
    geoms: list[dict[str, Any]] = []
    properties: dict[str, Any] = {}
    if isinstance(payload, dict):
        if payload.get("type") == "FeatureCollection":
            for feature in payload.get("features") or []:
                if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict):
                    geoms.append(feature["geometry"])
                    if not properties and isinstance(feature.get("properties"), dict):
                        properties = feature["properties"]
        elif payload.get("type") == "Feature" and isinstance(payload.get("geometry"), dict):
            geoms.append(payload["geometry"])
            if isinstance(payload.get("properties"), dict):
                properties = payload["properties"]
        elif payload.get("type") in {"Polygon", "MultiPolygon"}:
            geoms.append(payload)
    if not geoms:
        raise ValueError(f"no Polygon/MultiPolygon geometry in {osm_file}")
    source_ids: list[str] = []
    if is_overpass and isinstance(payload, dict):
        raw_ids = payload.get("source_osm_ids")
        if isinstance(raw_ids, list):
            for item in raw_ids:
                text = str(item).strip()
                if not text:
                    continue
                if "/" in text:
                    kind, ident = text.split("/", 1)
                    source_ids.append(f"osm-{kind}:{ident}")
                else:
                    source_ids.append(text)
        if not source_ids:
            for feature in payload.get("features") or []:
                if not isinstance(feature, dict):
                    continue
                props = feature.get("properties")
                if (
                    isinstance(props, dict)
                    and props.get("osm_type")
                    and props.get("osm_id") is not None
                ):
                    source_ids.append(f"osm-{props['osm_type']}:{props['osm_id']}")
        source_ids = sorted(set(source_ids))
    derived_source_id = config.get("osm_source_id") or entry.get("source_id")
    if not derived_source_id and properties.get("osm_type") and properties.get("osm_id"):
        derived_source_id = f"osm-{properties['osm_type']}:{properties['osm_id']}"
    if not derived_source_id and source_ids:
        derived_source_id = source_ids[0]
    entry["source_id"] = str(derived_source_id or f"osm:water_body:{lake_id}")
    if source_ids:
        entry["source_ids"] = source_ids
        entry["source_count"] = len(source_ids)
    return geoms, entry


def _geoms_to_wkt(geoms: list[dict[str, Any]]) -> tuple[str, str]:
    polygons: list[list[list[list[float]]]] = []
    for geom in geoms:
        gtype = geom.get("type")
        coords = geom.get("coordinates")
        if gtype == "Polygon" and isinstance(coords, list):
            polygons.append(coords)
        elif gtype == "MultiPolygon" and isinstance(coords, list):
            for poly in coords:
                if isinstance(poly, list):
                    polygons.append(poly)
    if not polygons:
        raise ValueError("cannot build WKT without Polygon/MultiPolygon geometry")

    def ring_wkt(ring: list[Any]) -> str:
        return "(" + ",".join(f"{float(pt[0])} {float(pt[1])}" for pt in ring) + ")"

    def poly_wkt(poly: list[Any]) -> str:
        return "(" + ",".join(ring_wkt(ring) for ring in poly) + ")"

    geometry_type = (
        "Polygon" if len(geoms) == 1 and geoms[0].get("type") == "Polygon" else "MultiPolygon"
    )
    if geometry_type == "Polygon":
        return geometry_type, f"POLYGON{poly_wkt(polygons[0])}"
    return geometry_type, "MULTIPOLYGON(" + ",".join(poly_wkt(poly) for poly in polygons) + ")"


def _validate_geometry_gate(
    *,
    lake_id: int,
    entry: dict[str, Any],
    geoms: list[dict[str, Any]],
    bbox: list[float],
    match_method: str | None = None,
) -> None:
    geometry_type, wkt = _geoms_to_wkt(geoms)
    gate_method = match_method or str(entry.get("gate_match_method") or "spatial_join")
    record = GeometryRecord(
        water_body_id=str(lake_id),
        source_id=str(entry.get("source_id") or ""),
        license_id=str(entry.get("license") or entry.get("license_id") or ""),
        attribution=str(entry.get("attribution") or ""),
        source_sha256=str(entry.get("sha256") or entry.get("source_sha256") or ""),
        geometry_type=geometry_type,
        geometry_wkt=wkt,
        match_method=gate_method,
        confidence=float(entry.get("confidence", 0.8)),
        bbox=(float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])),
        review_status="machine_checked",
        retrieved_at=str(entry.get("retrieved_at") or ""),
    )
    issues = geometry_issues(record)
    if issues:
        raise ValueError(f"geometry gate failed for lake {lake_id}: {', '.join(issues)}")


def _hydrolakes_geometry_input(
    cache: TwinCache,
    lake_id: int,
    config: dict[str, Any],
    body: dict[str, Any],
    *,
    offline: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    index_path, metadata = cache.ensure_hydrolakes_index(offline=offline)
    index = HydrolakesIndex.from_path(index_path, metadata)
    explicit_hylak_id = config.get("hylak_id")
    if explicit_hylak_id is not None:
        feature = index.lookup_by_hylak_id(int(explicit_hylak_id))
        match = {
            "match_method": "hydrolakes_explicit_id",
            "confidence": 1.0,
            "distance_m": None,
        }
    else:
        name = str(body.get("name_tr") or config["slug"])
        feature, match = index.match(name, float(body["lon"]), float(body["lat"]))
    entry = {
        "dataset": "HydroLAKES v1.0 lake polygons",
        "license": "CC-BY-4.0",
        "attribution": metadata["attribution"],
        "source_url": HYDROLAKES_URL,
        "sha256": metadata["source_archive_sha256"],
        "index_sha256": metadata["sha256"],
        "retrieved_at": metadata["retrieved_at"],
        "match_method": match["match_method"],
        "gate_match_method": "explicit_id" if explicit_hylak_id is not None else "spatial_join",
        "confidence": match["confidence"],
        "source_id": f"hydrolakes:Hylak_id:{feature['hylak_id']}",
        "hylak_id": int(feature["hylak_id"]),
        "lake_name": feature.get("lake_name"),
        "match_distance_m": match.get("distance_m"),
        "pour_lon": feature.get("pour_lon"),
        "pour_lat": feature.get("pour_lat"),
        "lake_area_km2": feature.get("lake_area_km2"),
        "depth_avg_m": feature.get("depth_avg_m"),
        "geometry_source": "hydrolakes",
    }
    return [feature["geometry"]], entry


def _resolve_geometry_input(
    cache: TwinCache,
    geometry_dir: Path,
    lake_id: int,
    config: dict[str, Any],
    body: dict[str, Any],
    *,
    offline: bool,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if config.get("geometry_source") == "hydrolakes":
        return _hydrolakes_geometry_input(cache, lake_id, config, body, offline=offline)
    osm_file = str(config.get("osm_file") or f"osm-{lake_id}.geojson")
    configured_bbox = config.get("osm_query_bbox")
    cache_geometry = cache.root / "gold" / "geometry" / osm_file
    repo_geometry = geometry_dir / osm_file
    if configured_bbox is not None and not cache_geometry.is_file() and not repo_geometry.is_file():
        cache.ensure_osm_water_polygons(
            lake_id,
            osm_file,
            [float(v) for v in configured_bbox],
            offline=offline,
        )
    geoms, entry = _ensure_geometry_input(cache, geometry_dir, lake_id, config)
    entry["geometry_source"] = "osm"
    entry["gate_match_method"] = str(entry.get("match_method") or "spatial_join")
    return geoms, entry


def is_excluded_noise_row(row: dict[str, Any]) -> bool:
    """Return True for explicitly excluded or facility-name inventory noise rows."""
    try:
        body_id = int(row.get("id"))
    except TypeError, ValueError:
        return True
    if body_id in EXCLUDED_WATER_BODY_IDS:
        return True
    name = str(row.get("name_tr") or "").strip()
    return not name or bool(NOISE_NAME_PATTERN.search(name))


def select_catalog_ids_from_rows(
    rows: list[dict[str, Any]],
    *,
    geometry_available: Any,
    depth_valid: Any,
) -> list[int]:
    """Deterministically select required anchors plus curated geometry/depth-ready rows."""
    by_id = {int(row["id"]): row for row in rows}
    selected: list[int] = []
    for anchor in REQUIRED_ANCHOR_IDS:
        row = by_id.get(anchor)
        if row is None or row.get("type") != "lake":
            raise ValueError(f"required catalog anchor {anchor} missing or not a lake")
        if is_excluded_noise_row(row):
            raise ValueError(f"required catalog anchor {anchor} is excluded noise")
        if not geometry_available(anchor):
            raise ValueError(f"required catalog anchor {anchor} has no local geometry")
        if not depth_valid(anchor):
            raise ValueError(f"required catalog anchor {anchor} has no valid depth evidence")
        selected.append(anchor)
    for lake_id in sorted(CATALOG_PROFILES):
        if lake_id in selected:
            continue
        row = by_id.get(lake_id)
        if row is None or row.get("type") != "lake" or is_excluded_noise_row(row):
            continue
        if not geometry_available(lake_id) or not depth_valid(lake_id):
            continue
        selected.append(lake_id)
    if not (CATALOG_MIN_SIZE <= len(selected) <= CATALOG_MAX_SIZE):
        raise ValueError(
            f"catalog selection produced {len(selected)} lakes; required "
            f"{CATALOG_MIN_SIZE}..{CATALOG_MAX_SIZE}"
        )
    return sorted(selected)


def select_catalog_lake_ids(
    *,
    db_path: Path,
    geometry_dir: Path,
    cache: TwinCache,
    offline: bool = False,
) -> list[int]:
    """Select deterministic twin catalog lake ids from SQLite and local geometry."""
    conn = _connect_ro(db_path)
    try:
        rows = [
            dict(row)
            for row in conn.execute(
                "SELECT id, name_tr, name_en, type, basin, lat, lon, area_km2 FROM water_bodies"
            ).fetchall()
        ]
        by_id = {int(row["id"]): row for row in rows}
        hydrolakes_index: HydrolakesIndex | None = None
        hydrolakes_loaded = False

        def _hydrolakes() -> HydrolakesIndex | None:
            nonlocal hydrolakes_index, hydrolakes_loaded
            if not hydrolakes_loaded:
                hydrolakes_index = cache.load_hydrolakes_index(offline=offline)
                if hydrolakes_index is None and not offline:
                    index_path, metadata = cache.ensure_hydrolakes_index(offline=False)
                    hydrolakes_index = HydrolakesIndex.from_path(index_path, metadata)
                hydrolakes_loaded = True
            return hydrolakes_index

        def geometry_available(lake_id: int) -> bool:
            config = CATALOG_PROFILES[lake_id]
            if config.get("geometry_source") == "hydrolakes":
                index = _hydrolakes()
                row = by_id.get(lake_id)
                if index is None or row is None:
                    return False
                try:
                    index.match(
                        str(row.get("name_tr") or config["slug"]),
                        float(row["lon"]),
                        float(row["lat"]),
                    )
                except LookupError, TypeError, ValueError:
                    return False
                return True
            osm_file = str(config.get("osm_file") or f"osm-{lake_id}.geojson")
            if (geometry_dir / osm_file).is_file():
                return True
            cache_file = cache.root / "gold" / "geometry" / osm_file
            return cache_file.is_file()

        def depth_valid(lake_id: int) -> bool:
            try:
                load_depth_evidence(conn, lake_id)
            except ValueError:
                return False
            return True

        return select_catalog_ids_from_rows(
            rows,
            geometry_available=geometry_available,
            depth_valid=depth_valid,
        )
    finally:
        conn.close()


def _ensure_habitat_inputs(cache: TwinCache, habitat_dir: Path, lake_id: int) -> dict[str, Any]:
    result: dict[str, Any] = {
        "features": {
            "counts": {},
            "evidence_ids": {},
            "rows": 0,
            "provenance": None,
            "characteristic_records": {},
        },
        "traits": {
            "counts": {},
            "evidence_ids": {},
            "rows": 0,
            "provenance": None,
            "characteristic_records": {},
        },
        "occurrences": [],
        "occurrence_artifact": None,
        "occurrence_rows_for_lake": 0,
    }
    specs = (
        ("features.jsonl", "habitat_features", "features"),
        ("traits.jsonl", "habitat_traits", "traits"),
        ("occurrences.jsonl", "gbif", "occurrences"),
    )
    target_id = str(lake_id)
    for filename, dataset_kind, slot in specs:
        key = f"gold/habitat/{filename}"
        source = habitat_dir / filename
        cache_file = cache.root / key
        if not source.is_file() and not cache_file.is_file():
            continue
        entry = cache.ensure_local(
            key,
            source,
            dataset_kind,
            source_url=f"hydroindex-artifact://data/gold/habitat/{filename}",
        )
        path = Path(entry["path"])
        if slot in {"features", "traits"}:
            counts: dict[str, int] = {}
            ids: dict[str, list[str]] = {}
            characteristic_records: dict[str, list[dict[str, Any]]] = {}
            rows_for_lake = 0
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    if str(row.get("water_body_id")) != target_id:
                        continue
                    if str(row.get("review_status") or "") not in {
                        "human_verified",
                        "machine_checked",
                    }:
                        continue
                    key_name = str(row.get("feature_key") or row.get("trait_key") or "")
                    if not key_name:
                        continue
                    rows_for_lake += 1
                    counts[key_name] = counts.get(key_name, 0) + 1
                    row_id = str(row.get("feature_id") or row.get("trait_id") or "")
                    if row_id:
                        bucket = ids.setdefault(key_name, [])
                        if len(bucket) < 3 and row_id not in bucket:
                            bucket.append(row_id)
                    quote = str(row.get("quote_span") or "")
                    paper_id = str(row.get("paper_id") or "").strip()
                    page_no = row.get("page_no")
                    extraction_method = str(row.get("extraction_method") or "").strip()
                    if not (
                        row_id
                        and paper_id
                        and isinstance(page_no, int)
                        and page_no > 0
                        and quote.strip()
                        and extraction_method
                    ):
                        continue
                    char_keys: list[str] = []
                    if key_name in {"microbialite", "microbialite_field"}:
                        char_keys.append("microbialite")
                    if _HYDROMAGNESITE_RE.search(quote):
                        char_keys.append("hydromagnesite")
                    if _GEOLOGY_PATTERNS["salt_crust"].search(quote):
                        char_keys.append("salt_crust")
                    for char_key in char_keys:
                        record = {
                            "observation_id": f"obs:habitat:{slot}:{row_id}",
                            "source": slot,
                            "record_id": row_id,
                            "paper_id": int(paper_id) if paper_id.isdigit() else paper_id,
                            "page_no": page_no,
                            "quote_span": quote,
                            "extraction_method": extraction_method,
                            "review_status": str(row.get("review_status") or ""),
                            "key": char_key,
                            "field": key_name,
                            "value": 1,
                            "unit": "reviewed_evidence",
                        }
                        characteristic_records.setdefault(char_key, []).append(record)
            for key_name in ids:
                ids[key_name] = sorted(ids[key_name])
            for char_key, records_list in characteristic_records.items():
                records_list.sort(
                    key=lambda rec: (
                        str(rec["source"]),
                        str(rec["paper_id"]),
                        int(rec["page_no"]),
                        str(rec["record_id"]),
                    )
                )
                # keep up to 3 rows per source per characteristic (bounded bundle size)
                trimmed: list[dict[str, Any]] = []
                per_source: dict[str, int] = {}
                for rec in records_list:
                    src = str(rec["source"])
                    if per_source.get(src, 0) >= 3:
                        continue
                    per_source[src] = per_source.get(src, 0) + 1
                    trimmed.append(rec)
                characteristic_records[char_key] = trimmed
            result[slot] = {
                "counts": counts,
                "evidence_ids": ids,
                "rows": rows_for_lake,
                "provenance": entry,
                "relevant_rows": rows_for_lake,
                "characteristic_records": characteristic_records,
            }
        else:
            rows: list[dict[str, Any]] = []
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line:
                        continue
                    row = json.loads(line)
                    if str(row.get("water_body_id")) != target_id:
                        continue
                    rows.append(row)
            result["occurrences"] = rows
            result["occurrence_rows_for_lake"] = len(rows)
            result["occurrence_artifact"] = entry
    return result


def _tile_names(grid) -> tuple[list[str], list[str]]:
    lons = grid.lon_centers
    lats = grid.lat_centers
    lon_min, lon_max = float(lons.min()), float(lons.max())
    lat_min, lat_max = float(lats.min()), float(lats.max())
    if lon_min < 0 or lat_min < 0:
        raise ValueError("tile naming currently expects eastern/northern hemisphere Turkey bounds")
    dem_tiles = []
    for lat in range(math.floor(lat_min), math.floor(lat_max) + 1):
        for lon in range(math.floor(lon_min), math.floor(lon_max) + 1):
            dem_tiles.append(f"N{lat:02d}_00_E{lon:03d}_00")
    wc_tiles = []
    for lat in range(math.floor(lat_min / 3) * 3, math.floor(lat_max / 3) * 3 + 1, 3):
        for lon in range(math.floor(lon_min / 3) * 3, math.floor(lon_max / 3) * 3 + 1, 3):
            wc_tiles.append(f"N{lat:02d}E{lon:03d}")
    return sorted(set(dem_tiles)), sorted(set(wc_tiles))


def build_depth_divergence(
    *,
    modeled_max_depth_m: float,
    depth_evidence: dict[str, Any],
    threshold_ratio: float = DEPTH_DIVERGENCE_THRESHOLD,
) -> dict[str, Any]:
    """Compare GLOBathy modeled max depth with the selected cited observation.

    The flag is raised when the modeled/cited ratio is at least ``threshold_ratio``
    (>=2x divergence, issue #101). Values are never clamped or reconciled; the
    structured metadata keeps the modeled basin profile and the paper observation
    visibly separate for the UI banner and catalog card.
    """
    if not math.isfinite(modeled_max_depth_m) or modeled_max_depth_m <= 0:
        raise ValueError("modeled_max_depth_m must be positive")
    cited = depth_evidence["max_depth_evidence"]
    cited_value = float(cited["value_m"])
    if not math.isfinite(cited_value) or cited_value <= 0:
        raise ValueError("cited max depth must be positive")
    raw_ratio = max(modeled_max_depth_m / cited_value, cited_value / modeled_max_depth_m)
    ratio = round(raw_ratio, 2)
    flagged = raw_ratio >= threshold_ratio
    if abs(modeled_max_depth_m - cited_value) <= 0.01:
        direction = "aligned"
    elif modeled_max_depth_m > cited_value:
        direction = "overestimate"
    else:
        direction = "underestimate"
    return {
        "flagged": flagged,
        "threshold_ratio": threshold_ratio,
        "modeled_max_depth_m": round(float(modeled_max_depth_m), 2),
        "cited_max_depth_m": round(cited_value, 2),
        "ratio": ratio,
        "direction": direction,
        "cited_observation": {
            "measurement_id": cited["measurement_id"],
            "paper_id": cited["paper_id"],
            "page_no": cited["page_no"],
            "quote_span": cited["quote_span"],
            "extraction_method": cited["extraction_method"],
            "confidence": cited.get("confidence"),
        },
        "note": (
            "GLOBathy raster modeled max depth vs selected cited paper observation; "
            "model is not a field measurement and values are never averaged."
        ),
    }


def _bbox_span_km(bbox: list[float], center_lat: float) -> float:
    west, south, east, north = (float(v) for v in bbox)
    width_m = haversine_m(west, center_lat, east, center_lat)
    height_m = haversine_m((west + east) / 2.0, south, (west + east) / 2.0, north)
    return round(max(width_m, height_m) / 1000.0, 2)


def _section_metadata(config: dict[str, Any], grid: Any) -> dict[str, Any]:
    bbox = grid.bbox
    center_lat = 0.5 * (bbox[1] + bbox[3])
    section: dict[str, Any] = {
        "name_tr": str(config["section_name"]),
        "bbox": bbox,
        "span_km": _bbox_span_km(bbox, center_lat),
        "declaration_tr": str(config.get("declaration_tr") or "Tam çanak"),
    }
    if config.get("section_kind") == "reach":
        section["reach_name_tr"] = str(config["section_name"])
    elif config.get("section_kind") == "section":
        section["section_name_tr"] = str(config["section_name"])
    else:
        section["section_name_tr"] = str(config["section_name"])
    return section


def _aux_osm_entry(cache: TwinCache, geometry_dir: Path, filename: str) -> dict[str, Any]:
    key = f"gold/geometry/{filename}"
    candidates = [cache.root / key, geometry_dir / filename]
    path = next((item for item in candidates if item.is_file()), None)
    if path is None:
        raise FileNotFoundError(f"auxiliary OSM geometry missing: {filename}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    ledger_entry = cache.ledger.get(key) if isinstance(cache.ledger.get(key), dict) else {}
    manifest_path = path.with_name(filename.replace(".geojson", ".manifest.json"))
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    )
    return {
        "dataset": "OpenStreetMap Nominatim dam polygon",
        "license": "ODbL-1.0",
        "attribution": str(
            manifest.get("attribution")
            or ledger_entry.get("attribution")
            or "© OpenStreetMap contributors"
        ),
        "source_url": str(
            manifest.get("source_url")
            or ledger_entry.get("source_url")
            or "https://www.openstreetmap.org/"
        ),
        "sha256": digest,
        "retrieved_at": str(
            manifest.get("retrieved_at")
            or ledger_entry.get("retrieved_at")
            or cache.db_retrieved_at()
        ),
        "source_id": f"osm:aux:{filename}",
        "filename": filename,
    }


def build_lake_bundle(
    *,
    lake_id: int,
    db_path: Path,
    geometry_dir: Path,
    habitat_dir: Path,
    cache: TwinCache,
    offline: bool = False,
) -> tuple[dict[str, Any], bytes]:
    """Build one complete validated twin bundle and return (bundle, bytes)."""
    if lake_id not in ALL_TWIN_CONFIGS:
        raise ValueError(f"unsupported twin id: {lake_id}")
    config = ALL_TWIN_CONFIGS[lake_id]
    archetype = str(config.get("archetype") or "lake")
    representation_mode = str(config.get("representation_mode") or REPRESENTATION_MODES[archetype])
    is_legacy_lake = archetype == "lake"
    conn = _connect_ro(db_path)
    try:
        body = _load_water_body(
            conn,
            lake_id,
            expected_type=archetype,
            allow_missing_coords=bool(config.get("bbox")),
        )
        db_lon = float(body["lon"]) if body.get("lon") is not None else None
        db_lat = float(body["lat"]) if body.get("lat") is not None else None
        depth_evidence: dict[str, Any] | None = None
        if is_legacy_lake:
            depth_evidence = load_depth_evidence(conn, lake_id)
        elif config.get("use_cited_depth_evidence"):
            try:
                depth_evidence = load_depth_evidence(conn, lake_id)
            except ValueError:
                depth_evidence = None
        chemistry = load_chemistry_evidence(conn, lake_id)
        geology = load_geology_evidence(conn, lake_id)
        water_quality = (
            None
            if is_legacy_lake
            else load_water_quality_evidence(
                conn,
                lake_id,
                properties=(
                    ("temperature", "dissolved_oxygen", "salinity", "conductivity")
                    if archetype == "sea"
                    else ("temperature", "dissolved_oxygen", "conductivity")
                ),
            )
        )
        species_evidence = None if is_legacy_lake else load_species_evidence(conn, lake_id)
        theme = None if is_legacy_lake else load_theme_evidence(conn, lake_id, archetype)
    finally:
        conn.close()

    geoms: list[dict[str, Any]] | None = None
    osm_entry: dict[str, Any] | None = None
    polygons: list[list[list[tuple[float, float]]]] | None = None
    poly_bbox: list[float] | None = None
    poly_centroid: tuple[float, float] | None = None
    poly_area_deg2 = 0.0
    center_distance_m: float | None = None
    center_gate_mode = "polygon_centroid_db_center"

    if config["geometry_source"] in {"hydrolakes", "osm"}:
        geoms, osm_entry = _resolve_geometry_input(
            cache, geometry_dir, lake_id, config, body, offline=offline
        )
        polygons = iter_polygon_rings(geoms)
        poly_bbox, poly_centroid, poly_area_deg2 = polygon_bounds(polygons)
        _validate_geometry_gate(
            lake_id=lake_id,
            entry=osm_entry,
            geoms=geoms,
            bbox=poly_bbox,
            match_method=str(osm_entry.get("gate_match_method") or "spatial_join"),
        )
        if config.get("bbox") is not None:
            center_gate_mode = "declared_section_bbox"
            grid_bbox = [float(v) for v in config["bbox"]]
            center_lon = 0.5 * (grid_bbox[0] + grid_bbox[2])
            center_lat = 0.5 * (grid_bbox[1] + grid_bbox[3])
            grid = build_grid(grid_bbox, center_lat, max_dim=128)
            if body.get("lon") is not None and body.get("lat") is not None:
                center_distance_m = _haversine_m(
                    center_lon, center_lat, float(body["lon"]), float(body["lat"])
                )
        else:
            center_lon, center_lat = poly_centroid
            if body.get("lon") is None or body.get("lat") is None:
                raise ValueError(f"water_body_id {lake_id} has no center coordinates")
            db_lon, db_lat = float(body["lon"]), float(body["lat"])
            center_distance_m = _haversine_m(center_lon, center_lat, db_lon, db_lat)
            max_center = float(config.get("max_center_distance_m", MAX_CENTER_DISTANCE_M))
            if center_distance_m > max_center:
                raise ValueError(
                    f"polygon center gate failed for {lake_id}: "
                    f"{center_distance_m:.1f} m > {max_center:.0f} m"
                )
            lon_span = poly_bbox[2] - poly_bbox[0]
            lat_span = poly_bbox[3] - poly_bbox[1]
            pad = max(0.02, 0.15 * max(lon_span, lat_span))
            padded_bbox = [
                max(-180.0, poly_bbox[0] - pad),
                max(-90.0, poly_bbox[1] - pad),
                min(180.0, poly_bbox[2] + pad),
                min(90.0, poly_bbox[3] + pad),
            ]
            grid = build_grid(padded_bbox, center_lat, max_dim=128)
    else:
        center_gate_mode = "declared_section_bbox"
        grid_bbox = [float(v) for v in config["bbox"]]
        center_lon = 0.5 * (grid_bbox[0] + grid_bbox[2])
        center_lat = 0.5 * (grid_bbox[1] + grid_bbox[3])
        grid = build_grid(grid_bbox, center_lat, max_dim=128)
        if body.get("lon") is not None and body.get("lat") is not None:
            center_distance_m = _haversine_m(
                center_lon, center_lat, float(body["lon"]), float(body["lat"])
            )

    dem_tiles, wc_tiles = _tile_names(grid)
    dem_entries = []
    for tile in dem_tiles:
        entry = cache.ensure_url(
            dem_tile_key(tile),
            dem_tile_url(tile),
            "dem",
            offline=offline,
        )
        entry["tile"] = tile
        dem_entries.append(entry)
    wc_entries = []
    for tile in wc_tiles:
        entry = cache.ensure_url(
            worldcover_tile_key(tile),
            worldcover_tile_url(tile),
            "worldcover",
            offline=offline,
        )
        entry["tile"] = tile
        wc_entries.append(entry)

    elevation = sample_mosaic(
        [Path(entry["path"]) for entry in dem_entries],
        grid,
        resampling="bilinear",
        fill_value=float("nan"),
    ).astype(np.float64)
    if not bool(np.isfinite(elevation).all()):
        raise ValueError(f"DEM window contains non-finite values for {lake_id}")
    if float(elevation.min()) < -100 or float(elevation.max()) > 6500:
        raise ValueError(
            f"DEM elevation bounds implausible for {lake_id}: {elevation.min()}..{elevation.max()}"
        )
    worldcover = sample_mosaic(
        [Path(entry["path"]) for entry in wc_entries],
        grid,
        resampling="nearest",
        fill_value=0,
    ).astype(np.uint8)
    wc_classes, wc_labels, wc_percentages = worldcover_presentations(worldcover)

    if config["geometry_source"] == "worldcover":
        water_classes = [int(v) for v in config.get("water_classes", [80])]
        water_mask = np.isin(worldcover, water_classes)
        if not bool(water_mask.any()):
            raise ValueError(
                f"WorldCover class {water_classes} mask is empty for {lake_id} {grid.bbox}"
            )
        geoms = mask_to_polygons(
            water_mask,
            grid,
            min_component_cells=int(config.get("min_component_cells", 1)),
            max_components=int(config.get("max_components", 16)),
        )
        polygons = iter_polygon_rings(geoms)
        poly_bbox, poly_centroid, poly_area_deg2 = polygon_bounds(polygons)
        geometry_digest = hashlib.sha256(
            canonical_json_bytes(
                {
                    "water_body_id": lake_id,
                    "archive": "worldcover_class_mask",
                    "water_classes": water_classes,
                    "bbox": grid.bbox,
                    "mask_sha256": hashlib.sha256(
                        water_mask.astype(np.uint8).tobytes()
                    ).hexdigest(),
                    "tiles": sorted(entry["tile"] for entry in wc_entries),
                }
            )
        ).hexdigest()
        osm_entry = {
            "dataset": "ESA WorldCover 10m v200 2021 (permanent water class mask)",
            "license": "CC-BY-4.0",
            "attribution": wc_entries[0]["attribution"],
            "source_url": WORLDCOVER_BASE_URL + "/",
            "sha256": geometry_digest,
            "retrieved_at": max(entry["retrieved_at"] for entry in wc_entries),
            "match_method": "spatial_join",
            "gate_match_method": "spatial_join",
            "confidence": 0.8,
            "source_id": f"worldcover:class80:{lake_id}",
            "geometry_source": "worldcover",
            "geometry_source_sha256": hashlib.sha256(
                canonical_json_bytes(
                    [
                        {"tile": entry["tile"], "sha256": entry["sha256"]}
                        for entry in sorted(wc_entries, key=lambda item: item["tile"])
                    ]
                )
            ).hexdigest(),
        }
        _validate_geometry_gate(
            lake_id=lake_id,
            entry=osm_entry,
            geoms=geoms,
            bbox=poly_bbox,
            match_method="spatial_join",
        )
    else:
        assert geoms is not None
        water_mask = rasterize_water_mask(geoms, grid)

    slope, aspect = terrain_metrics(elevation, grid)
    shore_dist = shore_distance_m(water_mask, grid)
    water_surface_m = (
        round(float(elevation[water_mask].min()), 2) if bool(water_mask.any()) else None
    )
    aux_osm_entry: dict[str, Any] | None = None
    if config.get("aux_osm_file"):
        aux_osm_entry = _aux_osm_entry(cache, geometry_dir, str(config["aux_osm_file"]))

    globathy_hylak_id: int | None = None
    globathy_match_meta: dict[str, Any] | None = None
    if archetype == "lake":
        if osm_entry.get("hylak_id") is not None:
            globathy_hylak_id = int(osm_entry["hylak_id"])
            globathy_match_meta = {
                "match_method": osm_entry.get("match_method", "spatial_join"),
                "confidence": osm_entry.get("confidence", 0.9),
            }
        else:
            optional_index = cache.load_hydrolakes_index(offline=offline)
            if optional_index is not None:
                try:
                    hl_feature, hl_meta = optional_index.match(
                        str(body.get("name_tr") or config["slug"]), center_lon, center_lat
                    )
                except LookupError:
                    hl_feature, hl_meta = None, None
                if hl_feature is not None and hl_meta is not None:
                    globathy_hylak_id = int(hl_feature["hylak_id"])
                    globathy_match_meta = {
                        "match_method": hl_meta["match_method"],
                        "confidence": hl_meta["confidence"],
                        "lake_name": hl_feature.get("lake_name"),
                    }
    elif archetype == "reservoir":
        globathy_hylak_id = (
            int(config.get("hylak_id") or (osm_entry or {}).get("hylak_id") or 0) or None
        )
        if globathy_hylak_id is None:
            raise ValueError(f"reservoir {lake_id} has no explicit Hylak_id for GLOBathy")
        globathy_match_meta = {
            "match_method": (osm_entry or {}).get("match_method", "hydrolakes_explicit_id"),
            "confidence": float((osm_entry or {}).get("confidence", 1.0)),
        }

    marine_entry: dict[str, Any] | None = None
    marine_fallback_reason: str | None = None
    if archetype == "sea" and config.get("marine_bathymetry"):
        try:
            marine_entry = cache.ensure_marine_bathymetry(lake_id, grid.bbox, offline=offline)
        except Exception as exc:  # honest no_bathymetry fallback when WCS unavailable
            marine_entry = None
            marine_fallback_reason = (
                f"EMODnet WCS marine bathymetry unavailable for section {lake_id}: "
                f"{type(exc).__name__}: {exc}"
            )

    globathy_entry = (
        cache.find_globathy_raster(int(globathy_hylak_id)) if globathy_hylak_id else None
    )
    globathy_match = globathy_match_meta if globathy_hylak_id else None
    depth_divergence: dict[str, Any] | None = None
    nodata_water_cells: int | None = None
    valid_water_cells: int | None = None
    marine_source_license: str | None = None
    marine_source_attribution: str | None = None
    depth_evidence_status: str | None = None
    bathy_fallback_reason: str | None = None
    curves: dict[str, Any] | None = None
    model_params: dict[str, Any] = {}
    if archetype == "reservoir":
        if globathy_entry is None:
            raise ValueError(
                f"reservoir {lake_id} requires cached GLOBathy raster for Hylak_id "
                f"{globathy_hylak_id}"
            )
        depth_grid, max_depth, model_params = sample_globathy_depth(
            Path(globathy_entry["path"]),
            grid,
            water_mask,
            depth_sign=str(globathy_entry.get("depth_sign") or "positive"),
        )
        curves = depth_area_volume_curves(depth_grid, water_mask, grid.cell_area_m2, max_depth)
        bathy_status = "globathy_matched"
        bathy_dataset = "GLOBathy Bathymetry Rasters (v1)"
        bathy_model = "globathy_bathymetry_raster_v1"
        bathy_fallback_flag = False
        bathy_fallback_reason = None
        depth_divergence = None
        nodata_water_cells = int(model_params.get("nodata_water_cells", 0))
        valid_water_cells = int(model_params.get("valid_water_cells", 0))
        depth_evidence_status = "no_cited_max_depth_observation"
    elif archetype == "sea" and marine_entry is not None:
        depth_grid, max_depth, model_params = sample_marine_depth(
            Path(marine_entry["path"]), grid, water_mask
        )
        curves = depth_area_volume_curves(depth_grid, water_mask, grid.cell_area_m2, max_depth)
        bathy_status = "marine_bathymetry_matched"
        bathy_dataset = str(marine_entry.get("dataset") or "EMODnet Bathymetry DTM 2022")
        bathy_model = "emodnet_dtm_2022_wcs_subset"
        bathy_fallback_flag = False
        bathy_fallback_reason = None
        depth_divergence = None
        nodata_water_cells = int(model_params.get("nodata_water_cells", 0))
        valid_water_cells = int(model_params.get("valid_water_cells", 0))
        depth_evidence_status = "no_cited_max_depth_observation"
        marine_source_license = str(
            marine_entry.get("source_license") or marine_entry.get("license")
        )
        marine_source_attribution = str(
            marine_entry.get("source_attribution") or marine_entry.get("attribution")
        )
    elif archetype != "lake":
        max_depth = 0.0
        depth_grid = np.zeros((grid.height, grid.width), dtype=np.float64)
        bathy_status = "no_bathymetry"
        if archetype == "sea":
            surface_reason = marine_fallback_reason or "marine bathymetry source not available"
            bathy_dataset = "no_bathymetry: marine shelf surface (no fabricated depths)"
            bathy_model = "no_bathymetry_marine_shelf_surface"
            bathy_fallback_reason = surface_reason
        elif archetype == "river":
            bathy_dataset = "no_bathymetry: river corridor surface (no longitudinal bathymetry)"
            bathy_model = "no_bathymetry_river_corridor_surface"
            bathy_fallback_reason = (
                "No verified longitudinal river bathymetry exists for this reach; "
                "channel depth is intentionally not modeled or fabricated."
            )
        else:
            bathy_dataset = "no_bathymetry: delta wetland mosaic surface (no depth observations)"
            bathy_model = "no_bathymetry_delta_wetland_surface"
            bathy_fallback_reason = (
                "No verified lagoon/wetland bathymetry matched this delta section; "
                "depth is intentionally not modeled or fabricated."
            )
        bathy_fallback_flag = False
        depth_evidence_status = "no_bathymetry_surface"
    elif globathy_entry is not None:
        depth_grid, max_depth, model_params = sample_globathy_depth(
            Path(globathy_entry["path"]),
            grid,
            water_mask,
            depth_sign=str(globathy_entry.get("depth_sign") or "positive"),
        )
        curves = depth_area_volume_curves(depth_grid, water_mask, grid.cell_area_m2, max_depth)
        bathy_status = "globathy_matched"
        bathy_dataset = "GLOBathy Bathymetry Rasters (v1)"
        bathy_model = "globathy_bathymetry_raster_v1"
        bathy_fallback_flag = False
        bathy_fallback_reason = None
        depth_divergence = build_depth_divergence(
            modeled_max_depth_m=max_depth, depth_evidence=depth_evidence
        )
        nodata_water_cells = int(model_params.get("nodata_water_cells", 0))
        valid_water_cells = int(model_params.get("valid_water_cells", 0))
    else:
        max_depth = depth_evidence["max_depth_m"]
        depth_grid, model_params = model_bathymetry(water_mask, shore_dist, max_depth)
        curves = depth_area_volume_curves(depth_grid, water_mask, grid.cell_area_m2, max_depth)
        bathy_status = "modeled_fallback"
        bathy_dataset = "modeled_parabolic_from_cited_max_depth"
        bathy_model = "modeled_parabolic_from_cited_max_depth"
        bathy_fallback_flag = True
        if globathy_hylak_id is not None:
            bathy_fallback_reason = (
                f"no cached GLOBathy depth raster for matched HydroLAKES Hylak_id "
                f"{globathy_hylak_id} in the local Turkey slice; explicit parabolic fallback "
                "from cited max depth"
            )
        else:
            bathy_fallback_reason = (
                "no HydroLAKES feature matched within the center gate and no cached GLOBathy "
                "raster is available; explicit parabolic fallback from cited max depth"
            )

    habitat = _ensure_habitat_inputs(cache, habitat_dir, lake_id)
    characteristics: dict[str, list[dict[str, Any]]] = {}
    for slot_name in ("features", "traits"):
        for char_key, records_list in (
            habitat[slot_name].get("characteristic_records") or {}
        ).items():
            characteristics.setdefault(char_key, []).extend(records_list)
    for char_key, records_list in geology["records"].items():
        characteristics.setdefault(char_key, []).extend(records_list)
    if theme is not None:
        for char_key, records_list in (theme.get("records") or {}).items():
            if records_list:
                characteristics.setdefault(char_key, []).extend(records_list)
    placement_chemistry = {
        **chemistry,
        "ph_evidence_ids": [f"prov:obs:ph:{idx}" for idx in range(len(chemistry["ph_records"]))],
        "salinity_evidence_ids": [
            f"prov:obs:salinity:{idx}:{sub_idx}"
            for idx, record in enumerate(chemistry["salinity_records"])
            for sub_idx in range(len(record["extracted_ppt_values"]))
        ],
    }
    placement_evidence = {
        "chemistry": placement_chemistry,
        "features": {
            "counts": habitat["features"]["counts"],
            "evidence_ids": habitat["features"]["evidence_ids"],
        },
        "traits": {
            "counts": habitat["traits"]["counts"],
            "evidence_ids": habitat["traits"]["evidence_ids"],
        },
        "characteristics": characteristics,
        "occurrences": habitat["occurrences"],
    }
    placement_grid = {
        "geometry": grid,
        "elevation_m": elevation,
        "slope_deg": slope,
        "aspect_deg": aspect,
        "shore_dist_m": shore_dist,
        "depth_m": depth_grid,
        "water_mask": water_mask,
        "worldcover_class": worldcover,
        "setting": {"geomorphic_setting": config["geomorphic_setting"], **config["setting"]},
        "ecoregion": config["ecoregion"],
        "max_depth_m": max_depth,
        "cell_area_m2": grid.cell_area_m2,
        "water_surface_m": water_surface_m,
    }
    if (
        archetype == "reservoir"
        and osm_entry is not None
        and isinstance(osm_entry.get("pour_lon"), (int, float))
        and isinstance(osm_entry.get("pour_lat"), (int, float))
    ):
        placement_grid["dam_outlet"] = {
            "lon": float(osm_entry["pour_lon"]),
            "lat": float(osm_entry["pour_lat"]),
            "source": str(config.get("dam_outlet_source") or "hydrolakes_pour_point"),
        }
    entities_payload = place_entities(
        placement_grid, placement_evidence, lake_id=lake_id, archetype=archetype
    )

    elevation_q, elevation_scale = quantize_grid(
        elevation, minimum=float(elevation.min()), maximum=float(elevation.max())
    )
    depth_q: np.ndarray | None = None
    depth_scale: dict[str, float] | None = None
    if bathy_status != "no_bathymetry":
        depth_q, depth_scale = quantize_grid(depth_grid, minimum=0.0, maximum=max_depth)
    db_retrieved_at = cache.db_retrieved_at()

    def aggregate_digest(entries: list[dict[str, Any]], key: str) -> str:
        payload = [{"tile": entry["tile"], "sha256": entry["sha256"]} for entry in entries]
        return hashlib.sha256(canonical_json_bytes({key: payload})).hexdigest()

    provenance: list[dict[str, Any]] = [
        {
            "id": "prov:osm",
            "layer": "shoreline",
            "kind": "geospatial_measured",
            "dataset": osm_entry["dataset"],
            "license": osm_entry["license"],
            "resolution_m": None,
            "source_url": osm_entry["source_url"],
            "sha256": osm_entry["sha256"],
            "retrieved_at": osm_entry["retrieved_at"],
            "attribution": osm_entry.get("attribution", "© OpenStreetMap contributors"),
            "source_id": osm_entry.get("source_id") or config.get("osm_source_id"),
            **(
                {
                    "source_ids": list(osm_entry["source_ids"]),
                    "source_count": int(
                        osm_entry.get("source_count", len(osm_entry["source_ids"]))
                    ),
                }
                if osm_entry.get("source_ids")
                else {}
            ),
            "source_kind": osm_entry.get("geometry_source", "osm"),
            "match_method": osm_entry.get("match_method", "spatial_join"),
            "confidence": osm_entry.get("confidence", 0.8),
            **(
                {
                    "hylak_id": int(osm_entry["hylak_id"]),
                    "source_index_sha256": osm_entry.get("index_sha256"),
                    "match_distance_m": osm_entry.get("match_distance_m"),
                    "lake_name_source": osm_entry.get("lake_name"),
                }
                if osm_entry.get("hylak_id") is not None
                else {}
            ),
            "center_gate_distance_m": round(center_distance_m, 1)
            if center_distance_m is not None
            else None,
        }
    ]
    if aux_osm_entry is not None:
        provenance.append(
            {
                "id": "prov:osm:dam",
                "layer": "dam_structure",
                "kind": "geospatial_measured",
                "dataset": aux_osm_entry["dataset"],
                "license": aux_osm_entry["license"],
                "resolution_m": None,
                "source_url": aux_osm_entry["source_url"],
                "sha256": aux_osm_entry["sha256"],
                "retrieved_at": aux_osm_entry["retrieved_at"],
                "attribution": aux_osm_entry["attribution"],
                "source_id": aux_osm_entry["source_id"],
            }
        )
    for entry in dem_entries:
        provenance.append(
            {
                "id": f"prov:dem:{entry['tile']}",
                "layer": "terrain",
                "kind": "geospatial_measured",
                "dataset": entry["dataset"],
                "license": entry["license"],
                "resolution_m": entry["resolution_m"],
                "source_url": entry["source_url"],
                "sha256": entry["sha256"],
                "retrieved_at": entry["retrieved_at"],
                "attribution": entry["attribution"],
                "tile": entry["tile"],
            }
        )
    provenance.append(
        {
            "id": "prov:dem",
            "layer": "terrain",
            "kind": "geospatial_measured",
            "dataset": "Copernicus DEM GLO-30 (Cloud Optimized GeoTIFF)",
            "license": "Copernicus DEM license: free use with attribution",
            "resolution_m": 30.0,
            "source_url": DEM_BASE_URL + "/",
            "sha256": aggregate_digest(dem_entries, "dem_tiles"),
            "retrieved_at": max(entry["retrieved_at"] for entry in dem_entries),
            "attribution": dem_entries[0]["attribution"],
            "aggregate": True,
            "tiles": [entry["tile"] for entry in dem_entries],
        }
    )
    for entry in wc_entries:
        provenance.append(
            {
                "id": f"prov:worldcover:{entry['tile']}",
                "layer": "worldcover",
                "kind": "geospatial_measured",
                "dataset": entry["dataset"],
                "license": entry["license"],
                "resolution_m": entry["resolution_m"],
                "source_url": entry["source_url"],
                "sha256": entry["sha256"],
                "retrieved_at": entry["retrieved_at"],
                "attribution": entry["attribution"],
                "tile": entry["tile"],
            }
        )
    provenance.append(
        {
            "id": "prov:worldcover",
            "layer": "worldcover",
            "kind": "geospatial_measured",
            "dataset": "ESA WorldCover 10m v200 2021",
            "license": "CC-BY-4.0",
            "resolution_m": 10.0,
            "source_url": WORLDCOVER_BASE_URL + "/",
            "sha256": aggregate_digest(wc_entries, "worldcover_tiles"),
            "retrieved_at": max(entry["retrieved_at"] for entry in wc_entries),
            "attribution": wc_entries[0]["attribution"],
            "aggregate": True,
            "tiles": [entry["tile"] for entry in wc_entries],
        }
    )
    model_payload = {
        "water_body_id": lake_id,
        "model": bathy_model,
        "max_depth_m": max_depth,
        "model_params": model_params,
        "evidence_sha256": depth_evidence["evidence_sha256"]
        if depth_evidence is not None
        else hashlib.sha256(
            canonical_json_bytes(
                {
                    "depth_evidence_status": depth_evidence_status,
                    "bathymetry_status": bathy_status,
                    "fallback_reason": bathy_fallback_reason,
                }
            )
        ).hexdigest(),
    }
    if globathy_entry is not None:
        bathy_provenance = {
            "id": "prov:bathymetry",
            "layer": "bathymetry",
            "kind": "geospatial_modeled",
            "dataset": bathy_dataset,
            "license": "CC0-1.0 (raster) / CC-BY-4.0 (paper)",
            "resolution_m": 30.0,
            "source_url": GLOBATHY_DATASET_URL,
            "sha256": globathy_entry["sha256"],
            "retrieved_at": globathy_entry["retrieved_at"],
            "attribution": globathy_entry.get(
                "attribution", "Khazaei et al. (2022) GLOBathy, CC-BY-4.0 paper; rasters CC0-1.0"
            ),
            "fallback": False,
            "source_id": f"globathy:hylak:{globathy_hylak_id}",
            "hylak_id": int(globathy_hylak_id),
            "match_method": str(
                (globathy_match or {}).get("match_method", "hydrolakes_name_centroid")
            ),
            "match_confidence": float((globathy_match or {}).get("confidence", 0.9)),
            "paper_doi": GLOBATHY_PAPER_DOI,
            "paper_license": GLOBATHY_PAPER_LICENSE,
            "depth_sign": str(globathy_entry.get("depth_sign") or "positive"),
            "depth_unit": "m",
            "raw_archive_member": globathy_entry.get("raw_archive_member"),
        }
    elif marine_entry is not None:
        bathy_provenance = {
            "id": "prov:bathymetry",
            "layer": "bathymetry",
            "kind": "geospatial_modeled",
            "dataset": bathy_dataset,
            "license": str(marine_source_license or "CC-BY-4.0"),
            "resolution_m": 125.0,
            "source_url": str(marine_entry.get("source_url")),
            "sha256": str(marine_entry["sha256"]),
            "retrieved_at": str(marine_entry["retrieved_at"]),
            "attribution": str(marine_source_attribution or marine_entry.get("attribution")),
            "fallback": False,
            "source_id": f"emodnet:wcs:section:{lake_id}",
            "coverage_id": str(marine_entry.get("coverage_id")),
            "match_method": str(marine_entry.get("match_method") or "emodnet_wcs_bbox_subset"),
            "match_confidence": 1.0,
            "source_license": marine_source_license,
            "source_attribution": marine_source_attribution,
            "request_url": marine_entry.get("request_url"),
            "section_bbox": marine_entry.get("bbox"),
        }
    elif bathy_status == "no_bathymetry":
        bathy_provenance = {
            "id": "prov:bathymetry",
            "layer": "bathymetry",
            "kind": "geospatial_modeled",
            "dataset": bathy_dataset,
            "license": "CC0-1.0 (HydroIndex honest no_bathymetry declaration; no depth data)",
            "resolution_m": round(grid.dx_m, 2),
            "source_url": f"modeled://{bathy_model}/water_body/{lake_id}",
            "sha256": hashlib.sha256(canonical_json_bytes(model_payload)).hexdigest(),
            "retrieved_at": db_retrieved_at,
            "attribution": "HydroIndex no_bathymetry surface; no depth values fabricated",
            "fallback": False,
            "no_bathymetry_reason": bathy_fallback_reason,
            "match_method": "no_bathymetry_surface",
        }
    else:
        bathy_provenance = {
            "id": "prov:bathymetry",
            "layer": "bathymetry",
            "kind": "geospatial_modeled",
            "dataset": bathy_dataset,
            "license": "CC0-1.0 (HydroIndex model; derived from cited observations, not GLOBathy)",
            "resolution_m": round(grid.dx_m, 2),
            "source_url": f"modeled://modeled_parabolic_from_cited_max_depth/water_body/{lake_id}",
            "sha256": hashlib.sha256(canonical_json_bytes(model_payload)).hexdigest(),
            "retrieved_at": db_retrieved_at,
            "attribution": "HydroIndex explicit model; no cached GLOBathy raster matched this lake",
            "fallback": True,
            "fallback_reason": bathy_fallback_reason,
        }
    provenance.append(bathy_provenance)
    if depth_evidence is not None:
        provenance.append(
            {
                "id": "prov:measurements:depth",
                "layer": "bathymetry",
                "kind": "observation",
                "dataset": "HydroIndex SQLite measurements (cited depth rows)",
                "license": "Source-paper citations (see paper_id/page_no/quote_span records)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#measurements?water_body_id={lake_id}&property_key=depth",
                "sha256": depth_evidence["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "Paper citations; conflicting depth values kept as separate rows",
                "valid_row_count": depth_evidence["valid_row_count"],
                "selection_rule": depth_evidence["selection_rule"],
            }
        )
    provenance.extend(
        [
            {
                "id": "prov:measurements:chemistry",
                "layer": "water_chemistry",
                "kind": "observation",
                "dataset": "HydroIndex SQLite measurements (pH/salinity quote rows)",
                "license": "Source-paper citations (see paper_id/page_no/quote_span records)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#measurements?water_body_id={lake_id}&property_key=ph|salinity",
                "sha256": chemistry["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "Paper citations; pH and salinity evidence summaries only, no averaging",
                "valid_ph_row_count": chemistry["valid_ph_row_count"],
                "valid_salinity_quote_row_count": chemistry["valid_salinity_quote_row_count"],
            },
            {
                "id": "prov:measurements:geology",
                "layer": "geology_characteristics",
                "kind": "observation",
                "dataset": "HydroIndex SQLite measurements (cited geology characteristic quotes)",
                "license": "Source-paper citations (see paper_id/page_no/quote_span records)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#measurements?water_body_id={lake_id}&geology_keywords",
                "sha256": geology["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "Paper citations; volcanic/karst/salt-crust keyword evidence, no synthetic setting IDs",
                "valid_row_count": geology["valid_row_count"],
                "matched_total": geology["matched_total"],
                "matched_counts": geology["counts"],
            },
        ]
    )
    if habitat["features"]["provenance"] is not None:
        entry = habitat["features"]["provenance"]
        provenance.append(
            {
                "id": "prov:habitat:features",
                "layer": "habitat_evidence",
                "kind": "observation",
                "dataset": entry["dataset"],
                "license": entry["license"],
                "resolution_m": None,
                "source_url": entry["source_url"],
                "sha256": entry["sha256"],
                "retrieved_at": entry["retrieved_at"],
                "attribution": entry["attribution"],
                "relevant_rows": habitat["features"]["relevant_rows"],
            }
        )
    if habitat["traits"]["provenance"] is not None:
        entry = habitat["traits"]["provenance"]
        provenance.append(
            {
                "id": "prov:habitat:traits",
                "layer": "habitat_evidence",
                "kind": "observation",
                "dataset": entry["dataset"],
                "license": entry["license"],
                "resolution_m": None,
                "source_url": entry["source_url"],
                "sha256": entry["sha256"],
                "retrieved_at": entry["retrieved_at"],
                "attribution": entry["attribution"],
                "relevant_rows": habitat["traits"]["relevant_rows"],
            }
        )
    if habitat["occurrence_artifact"] is not None:
        entry = habitat["occurrence_artifact"]
        provenance.append(
            {
                "id": "prov:gbif",
                "layer": "fauna_occurrences",
                "kind": "observation",
                "dataset": entry["dataset"],
                "license": entry["license"],
                "resolution_m": None,
                "source_url": entry["source_url"],
                "sha256": entry["sha256"],
                "retrieved_at": entry["retrieved_at"],
                "attribution": entry["attribution"],
                "relevant_rows": habitat["occurrence_rows_for_lake"],
            }
        )

    if theme is not None:
        provenance.append(
            {
                "id": "prov:measurements:theme",
                "layer": "theme_evidence",
                "kind": "observation",
                "dataset": "HydroIndex SQLite measurements (cited archetype theme quotes)",
                "license": "Source-paper citations (see paper_id/page_no/quote_span records)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#measurements?water_body_id={lake_id}&theme_keywords",
                "sha256": theme["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "Paper citations; posidonia/pelican/seabird keyword evidence, no synthetic records",
                "valid_row_count": theme["valid_row_count"],
                "matched_total": theme["matched_total"],
                "matched_counts": theme["counts"],
            }
        )
    if water_quality is not None:
        provenance.append(
            {
                "id": "prov:measurements:water_quality",
                "layer": "water_quality",
                "kind": "observation",
                "dataset": "HydroIndex SQLite measurements (temperature/dissolved oxygen/conductivity/salinity rows)",
                "license": "Source-paper citations (see paper_id/page_no/quote_span records)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#measurements?water_body_id={lake_id}&property_key=temperature|dissolved_oxygen|conductivity|salinity",
                "sha256": water_quality["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "Paper citations; water-quality records kept without averaging",
                "valid_row_count": water_quality["valid_row_count"],
            }
        )
    if species_evidence is not None:
        provenance.append(
            {
                "id": "prov:measurements:species",
                "layer": "species_evidence",
                "kind": "observation",
                "dataset": "HydroIndex SQLite paper_species/species rows",
                "license": "Source-paper citations (see paper_species rows)",
                "resolution_m": None,
                "source_url": f"sqlite://HydroIndex.sqlite#paper_species?water_body_id={lake_id}",
                "sha256": species_evidence["evidence_sha256"],
                "retrieved_at": db_retrieved_at,
                "attribution": "HydroIndex SQLite species table; zero rows reported honestly when absent",
                "row_count": species_evidence["count"],
                "status": species_evidence["status"],
            }
        )

    shoreline_geometry = compact_shoreline_geometry(polygons, max_points=700)
    geometry_types = sorted({str(geom.get("type")) for geom in geoms})
    terrain_b64 = encode_grid_b64(elevation_q)
    depth_b64 = encode_grid_b64(depth_q) if depth_q is not None else None
    mask_b64 = encode_grid_b64(water_mask.astype(np.uint8) * 255)
    worldcover_b64 = encode_grid_b64(worldcover)
    registry = list(
        entities_payload.get("registry")
        or (LEGACY_CANONICAL_IDS if is_legacy_lake else ALL_CANONICAL_IDS)
    )
    if list(entities_payload["contract"]) != registry:
        raise ValueError("entity contract order must match canonical registry")
    provenance_ids = [entry["id"] for entry in provenance]
    entities_bin = encode_entities_bin(
        entities_payload["items"],
        registry,
        provenance_ids,
        grid.width,
        grid.height,
    )
    entities_core = {
        key: entities_payload[key]
        for key in ("placement", "items", "contract", "guild_counts", "evidence_gaps")
    }
    if not is_legacy_lake:
        entities_core["archetype"] = archetype
    entities_core.update(
        {
            "registry": registry,
            "record_bytes": 12,
            "count": len(entities_core["items"]),
            "sha256": hashlib.sha256(entities_bin).hexdigest(),
            "placement_model_version": entities_core["placement"],
            "seed": f"{lake_id}:tas-atolyesi-v1",
            "bin_b64": base64.b64encode(entities_bin).decode("ascii"),
        }
    )
    entities_payload = entities_core
    observation_records: list[dict[str, Any]] = []
    seen_observation_ids: set[str] = set()

    def add_observation(record: dict[str, Any]) -> None:
        obs_id = str(record.get("provenance_id") or "")
        if not obs_id or obs_id in seen_observation_ids:
            return
        if not (
            record.get("paper_id") not in (None, "")
            and isinstance(record.get("page_no"), int)
            and int(record["page_no"]) > 0
            and str(record.get("quote_span") or "").strip()
            and str(record.get("extraction_method") or "").strip()
        ):
            return
        record["category"] = "observation"
        seen_observation_ids.add(obs_id)
        observation_records.append(record)

    if depth_evidence is not None:
        for index, obs in enumerate(depth_evidence["depth_observations"]):
            ev = obs["evidence"]
            add_observation(
                {
                    "provenance_id": f"prov:obs:depth:{index}",
                    "paper_id": ev["paper_id"],
                    "page_no": ev["page_no"],
                    "quote_span": ev["quote_span"],
                    "extraction_method": ev["extraction_method"],
                    "water_body_id": lake_id,
                    "field": "depth_m",
                    "value": obs["value_m"],
                    "unit": "m",
                }
            )
    for index, rec in enumerate(chemistry["ph_records"]):
        add_observation(
            {
                "provenance_id": f"prov:obs:ph:{index}",
                "paper_id": rec["paper_id"],
                "page_no": rec["page_no"],
                "quote_span": rec["quote_span"],
                "extraction_method": rec["extraction_method"],
                "water_body_id": lake_id,
                "field": "ph",
                "value": rec["value_ph"],
                "unit": "pH",
            }
        )
    for index, rec in enumerate(chemistry["salinity_records"]):
        for sub_index, value in enumerate(rec["extracted_ppt_values"]):
            add_observation(
                {
                    "provenance_id": f"prov:obs:salinity:{index}:{sub_index}",
                    "paper_id": rec["paper_id"],
                    "page_no": rec["page_no"],
                    "quote_span": rec["quote_span"],
                    "extraction_method": rec["extraction_method"],
                    "water_body_id": lake_id,
                    "field": "salinity_quote_ppt",
                    "value": value,
                    "unit": "g/L",
                }
            )
    for char_key, records_list in sorted(characteristics.items()):
        for record in records_list:
            add_observation(
                {
                    "provenance_id": record["observation_id"],
                    "paper_id": record["paper_id"],
                    "page_no": int(record["page_no"]),
                    "quote_span": record["quote_span"],
                    "extraction_method": record["extraction_method"],
                    "water_body_id": lake_id,
                    "field": record.get("field", char_key),
                    "value": record.get("value", 1),
                    "unit": record.get("unit", "reviewed_evidence"),
                    "source": record.get("source", ""),
                }
            )

    if water_quality is not None:
        for index, rec in enumerate(water_quality["records"]):
            add_observation(
                {
                    "provenance_id": f"prov:obs:water_quality:{index}",
                    "paper_id": rec["paper_id"],
                    "page_no": rec["page_no"],
                    "quote_span": rec["quote_span"],
                    "extraction_method": rec["extraction_method"],
                    "water_body_id": lake_id,
                    "field": rec["property_key"],
                    "value": rec["value_si"],
                    "unit": rec["unit_si"],
                }
            )
    if species_evidence is not None:
        for index, rec in enumerate(species_evidence["records"]):
            quote = str(rec.get("quote") or "").strip()
            page_no = rec.get("page_no")
            if not (quote and isinstance(page_no, int) and page_no > 0):
                continue
            add_observation(
                {
                    "provenance_id": f"prov:obs:species:{index}",
                    "paper_id": rec.get("paper_id") or 0,
                    "page_no": page_no,
                    "quote_span": quote,
                    "extraction_method": "paper-species-table-v1",
                    "water_body_id": lake_id,
                    "field": "species",
                    "value": rec.get("count_value") if rec.get("count_value") is not None else 1,
                    "unit": str(rec.get("count_unit") or "occurrence"),
                }
            )

    def _category_entry(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            **entry,
            "provenance_id": entry["id"],
            "category": entry["kind"],
            "source_sha256": entry["sha256"],
            "version_or_date": entry["retrieved_at"],
        }

    provenance_object = {
        "observation": observation_records,
        "geospatial_measured": [
            _category_entry(entry) for entry in provenance if entry["kind"] == "geospatial_measured"
        ],
        "geospatial_modeled": [
            {
                **_category_entry(entry),
                "fallback_flag": bool(entry.get("fallback", False)),
            }
            for entry in provenance
            if entry["kind"] == "geospatial_modeled"
        ],
        "simulated": [],
    }
    contradictions: list[dict[str, Any]] = []
    if depth_evidence is not None:
        depth_conflict_values = [row["value_m"] for row in depth_evidence["depth_observations"]]
        if len(depth_conflict_values) > 1:
            contradictions.append(
                {
                    "subject": "lake_max_depth_m",
                    "field": "depth_m",
                    "unit": "m",
                    "values": depth_conflict_values,
                    "sources": [
                        f"paper:{row['evidence']['paper_id']}:p{row['evidence']['page_no']}"
                        for row in depth_evidence["depth_observations"]
                    ],
                    "note": "conflicting cited depth values kept separate; never averaged",
                }
            )
    attribution_list = sorted(
        {
            str(entry.get("attribution", "")).strip()
            for entry in provenance
            if str(entry.get("attribution", "")).strip()
        }
    )
    input_digest = hashlib.sha256(
        canonical_json_bytes([(entry["id"], entry["sha256"]) for entry in provenance])
    ).hexdigest()
    worldcover_palette = [
        "nodata",
        *[WORLDCOVER_LABELS[code] for code in (10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100)],
    ]
    hav_curve: dict[str, Any] | None = None
    if curves is not None:
        curve_areas = curves["area_m2"]
        curve_volumes = curves["volume_m3"]
        max_area = curve_areas[0] if curve_areas else 0.0
        max_volume = curve_volumes[-1] if curve_volumes else 0.0
        hav_curve = {
            "depth_m": curves["depth_m"],
            "area_frac": [round(value / max_area, 6) if max_area else 0.0 for value in curve_areas],
            "volume_frac": [
                round(value / max_volume, 6) if max_volume else 0.0 for value in curve_volumes
            ],
        }
    section_metadata = None if is_legacy_lake else _section_metadata(config, grid)
    bathy_section: dict[str, Any] = {
        "kind": "geospatial_modeled",
        "dataset": bathy_dataset,
        "status": bathy_status,
        "fallback_flag": bathy_fallback_flag,
        **(
            {"fallback_reason": bathy_fallback_reason}
            if bathy_status == "modeled_fallback" and bathy_fallback_reason is not None
            else {}
        ),
        "is_modeled": bathy_status != "no_bathymetry",
        "model": bathy_model,
        "source": bathy_model,
    }
    if bathy_status == "no_bathymetry":
        bathy_section.update(
            {
                "depth_evidence_status": depth_evidence_status,
                "depth_observations": [],
                "selection_rule": "no_bathymetry: depth is not modeled or fabricated for this archetype section",
                "model_params": model_params,
                "provenance_ids": ["prov:bathymetry"],
                **(
                    {"no_bathymetry_reason": bathy_fallback_reason}
                    if bathy_fallback_reason is not None
                    else {}
                ),
            }
        )
    else:
        assert depth_scale is not None and depth_b64 is not None and curves is not None
        bathy_section.update(
            {
                "d_scale_m": depth_scale["step_m"],
                "nodata_q": 65535,
                "encoding": "png_u16_base64",
                "width": grid.width,
                "height": grid.height,
                "max_depth_m": round(max_depth, 2),
                "depth_observations": (
                    depth_evidence["depth_observations"]
                    if depth_evidence is not None
                    and depth_evidence_status != "no_cited_max_depth_observation"
                    else []
                ),
                "selection_rule": (
                    depth_evidence["selection_rule"]
                    if depth_evidence is not None
                    else "no_cited_max_depth_observation: bathymetry depth is raster source data only"
                ),
                "model_params": model_params,
                "scale": depth_scale,
                "data_b64": depth_b64,
                "curves": curves,
                "hav_curve": hav_curve,
                "h_a_v_curve": hav_curve,
                "provenance_ids": ["prov:bathymetry"]
                + (["prov:measurements:depth"] if depth_evidence is not None else []),
            }
        )
        if depth_evidence is not None and depth_evidence_status != (
            "no_cited_max_depth_observation"
        ):
            bathy_section["max_depth_evidence"] = depth_evidence["max_depth_evidence"]
        if depth_evidence_status is not None:
            bathy_section["depth_evidence_status"] = depth_evidence_status
        if globathy_entry is not None:
            bathy_section.update(
                {
                    "dataset_license": "CC0-1.0",
                    "paper_doi": GLOBATHY_PAPER_DOI,
                    "paper_license": GLOBATHY_PAPER_LICENSE,
                    "hylak_id": int(globathy_hylak_id),
                    "match_method": str(
                        (globathy_match or {}).get("match_method", "hydrolakes_name_centroid")
                    ),
                    "match_confidence": float((globathy_match or {}).get("confidence", 0.9)),
                    "nodata_water_cells": nodata_water_cells,
                    "valid_water_cells": valid_water_cells,
                    "depth_divergence": depth_divergence,
                }
            )
        if marine_entry is not None:
            bathy_section.update(
                {
                    "source_license": marine_source_license,
                    "source_attribution": marine_source_attribution,
                    "coverage_id": str(marine_entry.get("coverage_id")),
                    "source_bbox": marine_entry.get("bbox"),
                    "match_method": str(
                        marine_entry.get("match_method") or "emodnet_wcs_bbox_subset"
                    ),
                    "resolution_m": 125.0,
                    "nodata_water_cells": nodata_water_cells,
                    "valid_water_cells": valid_water_cells,
                    "retrieved_at": str(marine_entry.get("retrieved_at")),
                    "source_sha256": str(marine_entry.get("sha256")),
                }
            )

    bundle: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "bundle_type": "LakeTwinBundle",
        "bundle_id": f"{lake_id}-{input_digest[:12]}",
        "water_body_id": lake_id,
        "name": str(body.get("name_tr") or config["slug"]),
        "name_tr": str(body.get("name_tr") or config["slug"]),
        "name_en": body.get("name_en"),
        "basin": body.get("basin"),
        "slug": config["slug"],
        **(
            {
                "archetype": archetype,
                "representation_mode": representation_mode,
                "representation_label_tr": REPRESENTATION_LABELS_TR[representation_mode],
                "section_metadata": section_metadata,
            }
            if not is_legacy_lake
            else {}
        ),
        "center": {"lon": round(center_lon, 6), "lat": round(center_lat, 6)},
        "bbox": grid.bbox,
        "bbox_wgs84": grid.bbox,
        "crs": "local-equirectangular",
        "origin_lon": round(grid.west, 6),
        "origin_lat": round(grid.north, 6),
        "dx_m": round(grid.dx_m, 3),
        "dy_m": round(grid.dy_m, 3),
        "vertical_exaggeration": 1.0,
        "contour_interval_m": 50.0,
        "grid": {
            "width": grid.width,
            "height": grid.height,
            "dx_deg": round(grid.dx_deg, 8),
            "dy_deg": round(grid.dy_deg, 8),
            "dx_m": round(grid.dx_m, 2),
            "dy_m": round(grid.dy_m, 2),
            "cell_area_m2": round(grid.cell_area_m2, 1),
            "row_order": "north_to_south",
            "col_order": "west_to_east",
            "crs": "EPSG:4326",
            "bbox": grid.bbox,
        },
        "provenance": provenance_object,
        "provenance_sources": provenance,
        "contradictions": contradictions,
        "attribution": attribution_list,
        "worldcover_palette": worldcover_palette,
        "dem": {
            "encoding": "png_u16",
            "z_min_m": elevation_scale["min_m"],
            "z_max_m": round(elevation_scale["min_m"] + elevation_scale["step_m"] * 65535.0, 4),
            "z_scale_m": elevation_scale["step_m"],
            "nodata_q": 65535,
            "source": "Copernicus DEM GLO-30",
        },
        "terrain": {
            "kind": "geospatial_measured",
            "dataset": "Copernicus DEM GLO-30",
            "encoding": "png_u16_base64",
            "width": grid.width,
            "height": grid.height,
            "elevation_min_m": round(float(elevation.min()), 2),
            "elevation_max_m": round(float(elevation.max()), 2),
            "scale": elevation_scale,
            "data_b64": terrain_b64,
            "nodata_cells": 0,
        },
        "bathymetry": bathy_section,
        "shoreline": {
            "kind": "geospatial_measured",
            "dataset": osm_entry["dataset"],
            "license": osm_entry["license"],
            "attribution": osm_entry.get("attribution", "© OpenStreetMap contributors"),
            "source_id": osm_entry.get("source_id") or config.get("osm_source_id"),
            **(
                {
                    "source_ids": list(osm_entry["source_ids"]),
                    "source_count": int(
                        osm_entry.get("source_count", len(osm_entry["source_ids"]))
                    ),
                }
                if osm_entry.get("source_ids")
                else {}
            ),
            "source_url": osm_entry["source_url"],
            "sha256": osm_entry["sha256"],
            "retrieved_at": osm_entry["retrieved_at"],
            "geometry_type": geometry_types[0] if len(geometry_types) == 1 else "MultiPolygon",
            "bbox": [round(v, 6) for v in poly_bbox],
            "centroid": [round(center_lon, 6), round(center_lat, 6)],
            "mask_area_km2": round(float(water_mask.sum()) * grid.cell_area_m2 / 1_000_000.0, 2),
            "geometry": shoreline_geometry,
            "source": osm_entry.get("geometry_source", "osm"),
            "match_method": osm_entry.get("match_method", "spatial_join"),
            "confidence": osm_entry.get("confidence", 0.8),
            "islands": any(len(poly) > 1 for poly in polygons),
            "geometry_record_sha256": osm_entry["sha256"],
            "mask_encoding": "png_u8_base64",
            "mask_b64": mask_b64,
            "mask_bbox": grid.bbox,
            "provenance_ids": ["prov:osm"],
        },
        "worldcover": {
            "kind": "geospatial_measured",
            "dataset": "ESA WorldCover 10m v200 2021",
            "license": "CC-BY-4.0",
            "attribution": wc_entries[0]["attribution"],
            "encoding": "png_u8_base64",
            "width": grid.width,
            "height": grid.height,
            "classes": wc_classes,
            "labels": wc_labels,
            "class_percentages": wc_percentages,
            "data_b64": worldcover_b64,
            "provenance_ids": ["prov:worldcover"],
        },
        "entities": {
            **entities_payload,
            "coordinate_space": "x=column,y=row continuous grid coordinates; lon/lat EPSG:4326",
            "max_markers_per_canonical_id": 8,
            "fauna_max_markers_per_canonical_id": 6,
        },
        "members": {
            "dem.png": hashlib.sha256(base64.b64decode(terrain_b64)).hexdigest(),
            **(
                {"bathy.png": hashlib.sha256(base64.b64decode(depth_b64)).hexdigest()}
                if depth_b64 is not None
                else {}
            ),
            "shore_mask.png": hashlib.sha256(base64.b64decode(mask_b64)).hexdigest(),
            "worldcover.png": hashlib.sha256(base64.b64decode(worldcover_b64)).hexdigest(),
            "entities.bin": hashlib.sha256(entities_bin).hexdigest(),
        },
    }
    lake_profile = {
        "geomorphic_setting": config["geomorphic_setting"],
        "setting": config["setting"],
        "ecoregion": config["ecoregion"],
        "setting_basis": config["setting_basis"],
        "selection_rationale": config["selection_rationale"],
        "selection_status": config["selection_status"],
        "center_gate": {
            "db_center": [db_lon, db_lat],
            "polygon_centroid": [round(center_lon, 6), round(center_lat, 6)],
            "distance_m": round(center_distance_m, 1) if center_distance_m is not None else None,
            "max_distance_m": float(config.get("max_center_distance_m", MAX_CENTER_DISTANCE_M)),
            **({} if is_legacy_lake else {"mode": center_gate_mode}),
        },
        "osm_polygon_checksum_sha256": osm_entry["sha256"],
        "polygon_planar_area_deg2": round(poly_area_deg2, 6),
    }
    meta_section: dict[str, Any] = {
        "builder": BUILDER_NAME,
        "builder_version": BUILDER_VERSION,
        "coordinate_reference": "EPSG:4326 (WGS84)",
        "layer_kinds": [
            "observation",
            "geospatial_measured",
            "geospatial_modeled",
            "simulated",
        ],
        "contradictions_policy": "conflicting observations stay separate; never averaged",
        "shore_dist_convention": "signed meters: positive on land, negative on water",
        "lake_profile": lake_profile,
        "chemistry_summary": {
            "ph_count": chemistry["ph_count"],
            "ph_min": chemistry["ph_min"],
            "ph_max": chemistry["ph_max"],
            "high_salinity": chemistry["high_salinity"],
            "salinity_quote_ppt_max": chemistry["salinity_quote_ppt_max"],
            "ph_records": chemistry["ph_records"],
            "salinity_records": chemistry["salinity_records"],
        },
        "sources_note": (
            "Raw rasters and cached artifacts are outside git under the twin cache; "
            "every fetched input is recorded in provenance with package license and SHA-256. "
            + (
                "GLOBathy raster matched by Hylak_id; bathymetry is explicit modeled data, not observation."
                if globathy_entry is not None
                else "No cached GLOBathy raster matched this lake, so bathymetry is an explicit modeled fallback."
            )
            if is_legacy_lake
            else "Raw rasters and cached artifacts are outside git under the twin cache; "
            "every fetched input is recorded in provenance with package license and SHA-256. "
            + (
                "GLOBathy raster matched by Hylak_id; bathymetry is explicit modeled data, not observation."
                if globathy_entry is not None
                else "EMODnet DTM 2022 WCS bbox subset sampled as real marine bathymetry."
                if marine_entry is not None
                else "No depth raster matched; bathymetry is an honest no_bathymetry surface."
            )
        ),
        "bathymetry_fallback": {
            "used": bathy_status == "modeled_fallback",
            "status": bathy_status,
            **({"reason": bathy_fallback_reason} if bathy_fallback_reason is not None else {}),
        },
        "geometry_source": osm_entry.get("geometry_source", "osm"),
    }
    if not is_legacy_lake:
        meta_section["archetype_profile"] = {
            "archetype": archetype,
            "representation_mode": representation_mode,
            "representation_label_tr": REPRESENTATION_LABELS_TR[representation_mode],
            "section_metadata": section_metadata,
            "dam_outlet": placement_grid.get("dam_outlet"),
            "marine_bathymetry": (
                {
                    "source": marine_entry.get("dataset"),
                    "license": marine_source_license,
                    "attribution": marine_source_attribution,
                    "coverage_id": marine_entry.get("coverage_id"),
                    "sha256": marine_entry.get("sha256"),
                    "bbox": marine_entry.get("bbox"),
                }
                if marine_entry is not None
                else None
            ),
        }
        meta_section["water_quality_summary"] = (
            water_quality["summary"] if water_quality is not None else {}
        )
        meta_section["species_summary"] = (
            {
                "count": species_evidence["count"],
                "status": species_evidence["status"],
                "rows": species_evidence["records"],
            }
            if species_evidence is not None
            else {"count": 0, "status": "not_loaded", "rows": []}
        )
        meta_section["theme_summary"] = (
            {
                "counts": theme["counts"],
                "matched_total": theme["matched_total"],
                "records": theme["records"],
            }
            if theme is not None
            else {"counts": {}, "matched_total": 0, "records": {}}
        )
    bundle["meta"] = meta_section
    finalized = finalize_bundle(bundle)
    raw = encode_bundle(finalized)
    decode_bundle(raw)
    json_gzip = gzip.compress(raw, compresslevel=9, mtime=0)
    if len(json_gzip) > MAX_BUNDLE_GZIP_BYTES:
        raise ValueError(
            f"bundle {lake_id} JSON gzip exceeds {MAX_BUNDLE_GZIP_BYTES} bytes: {len(json_gzip)}"
        )
    twb = _build_twb(finalized, raw)
    if len(twb) > MAX_BUNDLE_GZIP_BYTES:
        raise ValueError(f"bundle {lake_id} .twb exceeds {MAX_BUNDLE_GZIP_BYTES} bytes: {len(twb)}")
    return finalized, raw


def _write_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(payload)
    tmp.replace(path)


def _strip_embedded_b64(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_embedded_b64(item)
            for key, item in value.items()
            if not str(key).endswith("_b64")
        }
    if isinstance(value, list):
        return [_strip_embedded_b64(item) for item in value]
    return value


def _build_twb(bundle: dict[str, Any], raw_manifest: bytes) -> bytes:
    """Build deterministic ADR-compatible .twb tar+gzip container."""
    manifest_payload = canonical_json_bytes(_strip_embedded_b64(bundle))
    members = {
        "manifest.json": manifest_payload,
        "dem.png": base64.b64decode(bundle["terrain"]["data_b64"]),
        "shore_mask.png": base64.b64decode(bundle["shoreline"]["mask_b64"]),
        "worldcover.png": base64.b64decode(bundle["worldcover"]["data_b64"]),
        "entities.bin": base64.b64decode(bundle["entities"]["bin_b64"]),
    }
    bathy_b64 = bundle["bathymetry"].get("data_b64")
    if bundle["bathymetry"].get("status") != "no_bathymetry" and bathy_b64:
        members["bathy.png"] = base64.b64decode(bathy_b64)
    tar_buffer = io.BytesIO()
    with tarfile.open(fileobj=tar_buffer, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name in sorted(members):
            payload = members[name]
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            info.mtime = 0
            info.mode = 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            archive.addfile(info, io.BytesIO(payload))
    return gzip.compress(tar_buffer.getvalue(), compresslevel=9, mtime=0)


def write_static_exports(
    output_dir: Path,
    bundles: list[tuple[dict[str, Any], bytes]],
    *,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Write compact static bundle files, recipes, temporal exports and manifest.

    When ``db_path`` is supplied, real dated observations are exported read-only
    (`mode=ro`) to ``temporal-<id>.json`` for the multi-year scrubber. No data is
    fabricated and no writes touch the source database.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    temporal_conn = _connect_ro(db_path) if db_path is not None else None
    for bundle, raw in sorted(bundles, key=lambda item: int(item[0]["water_body_id"])):
        body_id = int(bundle["water_body_id"])
        filename = f"lake-{body_id}.json"
        _write_atomic(output_dir / filename, raw)
        compressed = gzip.compress(raw, compresslevel=9, mtime=0)
        twb = _build_twb(bundle, raw)
        if len(twb) > MAX_BUNDLE_GZIP_BYTES or len(compressed) > MAX_BUNDLE_GZIP_BYTES:
            raise ValueError(
                f"bundle {body_id} exceeds {MAX_BUNDLE_GZIP_BYTES}-byte compressed budget: "
                f"json_gzip={len(compressed)} twb={len(twb)}"
            )
        twb_filename = f"lake-{body_id}.twb"
        _write_atomic(output_dir / twb_filename, twb)
        layers = sorted({str(entry["layer"]) for entry in bundle["provenance_sources"]})
        kinds = sorted({str(entry["kind"]) for entry in bundle["provenance_sources"]})
        lego_recipe = build_lego_recipe(bundle)
        temporal_fields: dict[str, Any] = {}
        if temporal_conn is not None:
            temporal_payload = build_temporal_export(temporal_conn, body_id)
            temporal_raw = (
                json.dumps(
                    temporal_payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            ).encode("utf-8")
            temporal_filename = f"temporal-{body_id}.json"
            _write_atomic(output_dir / temporal_filename, temporal_raw)
            temporal_fields = {
                "temporal_file": temporal_filename,
                "temporal_bytes": len(temporal_raw),
                "temporal_sha256": hashlib.sha256(temporal_raw).hexdigest(),
                "temporal_year_min": temporal_payload.get("year_min"),
                "temporal_year_max": temporal_payload.get("year_max"),
                "temporal_year_count": len(temporal_payload.get("observed_years") or []),
                "temporal_dated_observations": temporal_payload.get("total_dated_observations", 0),
            }
        entries.append(
            {
                "water_body_id": body_id,
                "name": bundle["name"],
                "file": filename,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "gzip_bytes": len(compressed),
                "twb_file": twb_filename,
                "twb_bytes": len(twb),
                "twb_sha256": hashlib.sha256(twb).hexdigest(),
                "checksum": bundle["checksum"]["value"],
                "archetype": bundle.get("archetype", "lake"),
                "representation_mode": bundle.get("representation_mode", "full_basin"),
                "representation_label_tr": bundle.get(
                    "representation_label_tr", REPRESENTATION_LABELS_TR["full_basin"]
                ),
                "section_metadata": bundle.get("section_metadata"),
                "max_depth_m": bundle["bathymetry"].get("max_depth_m"),
                "bathymetry_status": bundle["bathymetry"]["status"],
                "bathymetry_model": bundle["bathymetry"]["model"],
                "bathymetry_is_modeled": bundle["bathymetry"]["is_modeled"],
                "bathymetry_fallback_flag": bundle["bathymetry"]["fallback_flag"],
                "bathymetry_evidence_status": bundle["bathymetry"].get("depth_evidence_status"),
                "marine_source_license": bundle["bathymetry"].get("source_license"),
                "marine_source_attribution": bundle["bathymetry"].get("source_attribution"),
                "shoreline_source": bundle["shoreline"]["source"],
                "geometry_record_sha256": bundle["shoreline"]["geometry_record_sha256"],
                "entity_count": len(bundle["entities"]["items"]),
                "provenance_layers": layers,
                "provenance_kinds": kinds,
                "nodata_water_cells": bundle["bathymetry"].get("nodata_water_cells"),
                "depth_divergence_flagged": bool(
                    (bundle["bathymetry"].get("depth_divergence") or {}).get("flagged", False)
                ),
                "depth_divergence": (
                    {
                        key: bundle["bathymetry"]["depth_divergence"][key]
                        for key in (
                            "flagged",
                            "modeled_max_depth_m",
                            "cited_max_depth_m",
                            "ratio",
                            "direction",
                        )
                    }
                    if bundle["bathymetry"].get("depth_divergence")
                    else None
                ),
                "lego_recipe": lego_recipe,
                **temporal_fields,
            }
        )
    if temporal_conn is not None:
        temporal_conn.close()
    manifest = {
        "schema": "hydroindex-twin-static-v1",
        "bundle_schema_version": SCHEMA_VERSION,
        "generated_by": BUILDER_NAME,
        "lego_recipe_schema": LEGO_RECIPE_SCHEMA,
        "temporal_schema": TEMPORAL_SCHEMA,
        "storage_decision": (
            "lake-<id>.json preserves the exact /api/v1/water-bodies/<id>/twin bytes and "
            "static fallback contract for every archetype twin; lake-<id>.twb is the "
            "deterministic tar+gzip container; both are emitted and individually kept "
            "<=150000 gzip bytes. temporal-<id>.json carries real dated observation "
            "rows only for the multi-year scrubber."
        ),
        "lakes": entries,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_atomic(output_dir / "manifest.json", manifest_bytes)
    return manifest


def _parse_lake_args(values: list[str] | None) -> list[int]:
    if not values:
        return list(TARGET_LAKE_IDS)
    parsed: list[int] = []
    for value in values:
        for part in str(value).split(","):
            part = part.strip()
            if not part:
                continue
            lake_id = int(part)
            if lake_id not in ALL_TWIN_CONFIGS:
                raise ValueError(
                    f"unsupported twin id {lake_id}; supported: {sorted(ALL_TWIN_CONFIGS)}"
                )
            if lake_id not in parsed:
                parsed.append(lake_id)
    if not parsed:
        raise ValueError("no lake id supplied")
    return parsed


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for deterministic offline LakeTwinBundle builds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lake",
        action="append",
        help=(
            "twin water_body_id (lakes plus 13 multi-archetype flagship ids; "
            "repeatable or comma-separated)"
        ),
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="build the full 52-twin catalog (30 lakes + 11 reservoirs + 4 wetlands + 3 rivers + 4 seas)",
    )
    parser.add_argument(
        "--db", default=None, help="read-only SQLite database path (or HYDROINDEX_DB)"
    )
    parser.add_argument("--geometry-dir", default=None, help="cached OSM geometry dir")
    parser.add_argument("--habitat-dir", default=None, help="gold habitat artifacts dir")
    parser.add_argument("--cache-dir", default=None, help="raw raster/source cache dir")
    parser.add_argument(
        "--output-dir",
        default=None,
        help=f"static bundle output directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="fail instead of downloading missing cached inputs",
    )
    parser.add_argument(
        "--register-globathy",
        action="store_true",
        help=(
            "verify the cached GLOBathy slice manifest (SHA-256 + GeoTIFF metadata) "
            "and register every raster in sources.json without network access"
        ),
    )
    args = parser.parse_args(argv)
    if args.all and args.lake:
        parser.error("use either --all or --lake, not both")
    if args.register_globathy and (args.all or args.lake):
        parser.error("--register-globathy cannot be combined with --all or --lake")
    import os

    db_configured = args.db or os.environ.get("HYDROINDEX_DB")
    db_path = (
        Path(db_configured).expanduser()
        if db_configured
        else _repo_root() / "data" / "HydroIndex.sqlite"
    )
    cache = TwinCache(Path(args.cache_dir).expanduser() if args.cache_dir else default_cache_dir())
    if args.register_globathy:
        summary = cache.register_globathy_slice()
        print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
        return 0
    geometry_dir = _resolve_input_dir(
        args.geometry_dir, "HYDROINDEX_TWIN_GEOMETRY", "data/gold/geometry", cache.root
    )
    habitat_dir = _resolve_input_dir(
        args.habitat_dir, "HYDROINDEX_TWIN_HABITAT", "data/gold/habitat", cache.root
    )
    if args.lake:
        lake_ids = _parse_lake_args(args.lake)
    else:
        lake_ids = sorted(
            set(
                select_catalog_lake_ids(
                    db_path=db_path,
                    geometry_dir=geometry_dir,
                    cache=cache,
                    offline=args.offline,
                )
            )
            | set(FLAGSHIP_ARCHETYPE_IDS)
        )
    output_dir = (
        Path(args.output_dir).expanduser() if args.output_dir else _repo_root() / DEFAULT_OUTPUT_DIR
    )
    built: list[tuple[dict[str, Any], bytes]] = []
    for lake_id in lake_ids:
        bundle, raw = build_lake_bundle(
            lake_id=lake_id,
            db_path=db_path,
            geometry_dir=geometry_dir,
            habitat_dir=habitat_dir,
            cache=cache,
            offline=args.offline,
        )
        built.append((bundle, raw))
    manifest = write_static_exports(output_dir, built, db_path=db_path)
    summary = {
        "output_dir": str(output_dir),
        "lakes": [
            {
                "water_body_id": entry["water_body_id"],
                "file": entry["file"],
                "bytes": entry["bytes"],
                "gzip_bytes": entry["gzip_bytes"],
                "checksum": entry["checksum"],
                "entity_count": entry["entity_count"],
            }
            for entry in manifest["lakes"]
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
