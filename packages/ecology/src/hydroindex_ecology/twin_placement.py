"""Deterministic Entity Workshop placement ("Taş Atölyesi") for twin bundles.

The placement contract lists all 17 canonical guild IDs. Flora, geology/shore
and aquatic/benthic markers are density-adaptive Bridson Poisson-disk
suitability markers derived from measured elevation/slope/aspect, ESA
WorldCover, modeled bathymetry and cited chemistry/habitat evidence. Fauna
markers are only emitted at georeferenced GBIF occurrence coordinates that
already passed the HydroIndex evidence/spatial gates; missing evidence emits
zero markers plus explicit evidence-gap metadata, never a fabricated record.
"""

from __future__ import annotations

import hashlib
import math
import random
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

LEGACY_CANONICAL_IDS = (
    "flora_pinus_nigra",
    "flora_cedrus_libani",
    "flora_steppe_shrub",
    "flora_riparian_willow",
    "flora_reedbed",
    "flora_halophyte",
    "geo_volcanic_basalt",
    "geo_karst_limestone",
    "geo_hydromagnesite_shelf",
    "geo_microbialite_tower",
    "geo_salt_crust",
    "aqua_macrophyte",
    "aqua_littoral_cobble",
    "aqua_pelagic_shimmer",
    "fauna_pearl_mullet",
    "fauna_waterfowl_flamingo",
    "fauna_freshwater_fish",
)
NEW_CANONICAL_IDS = (
    "flora_riparian_gallery",
    "flora_water_lily",
    "geo_canyon_wall",
    "geo_alluvial_bar",
    "geo_coastal_cliff",
    "aqua_seagrass_posidonia",
    "struct_dam_crest",
    "fauna_wetland_pelican",
    "fauna_marine_seabird",
)
ALL_CANONICAL_IDS = LEGACY_CANONICAL_IDS + NEW_CANONICAL_IDS
FLORA_IDS = (
    "flora_pinus_nigra",
    "flora_cedrus_libani",
    "flora_steppe_shrub",
    "flora_riparian_willow",
    "flora_reedbed",
    "flora_halophyte",
    "flora_riparian_gallery",
    "flora_water_lily",
)
GEOLOGY_IDS = (
    "geo_volcanic_basalt",
    "geo_karst_limestone",
    "geo_hydromagnesite_shelf",
    "geo_microbialite_tower",
    "geo_salt_crust",
    "geo_canyon_wall",
    "geo_alluvial_bar",
    "geo_coastal_cliff",
)
AQUATIC_IDS = (
    "aqua_macrophyte",
    "aqua_littoral_cobble",
    "aqua_pelagic_shimmer",
    "aqua_seagrass_posidonia",
)
STRUCTURE_IDS = ("struct_dam_crest",)
FAUNA_IDS = (
    "fauna_pearl_mullet",
    "fauna_waterfowl_flamingo",
    "fauna_freshwater_fish",
    "fauna_wetland_pelican",
    "fauna_marine_seabird",
)
EVIDENCE_REQUIRED_IDS = frozenset(
    {
        "fauna_pearl_mullet",
        "fauna_waterfowl_flamingo",
        "fauna_freshwater_fish",
        "aqua_seagrass_posidonia",
        "fauna_wetland_pelican",
        "fauna_marine_seabird",
    }
)
CANONICAL_GUILDS: dict[str, str] = {
    **dict.fromkeys(LEGACY_CANONICAL_IDS, "fauna_evidence_gated"),
    "flora_pinus_nigra": "flora",
    "flora_cedrus_libani": "flora",
    "flora_steppe_shrub": "flora",
    "flora_riparian_willow": "flora",
    "flora_reedbed": "flora",
    "flora_halophyte": "flora",
    "flora_riparian_gallery": "flora",
    "flora_water_lily": "flora",
    "geo_volcanic_basalt": "geology_shore",
    "geo_karst_limestone": "geology_shore",
    "geo_hydromagnesite_shelf": "geology_shore",
    "geo_microbialite_tower": "geology_shore",
    "geo_salt_crust": "geology_shore",
    "geo_canyon_wall": "geology_shore",
    "geo_alluvial_bar": "geology_shore",
    "geo_coastal_cliff": "geology_shore",
    "aqua_macrophyte": "aquatic_benthic",
    "aqua_littoral_cobble": "aquatic_benthic",
    "aqua_pelagic_shimmer": "aquatic_benthic",
    "aqua_seagrass_posidonia": "aquatic_benthic",
    "struct_dam_crest": "structure",
    "fauna_pearl_mullet": "fauna_evidence_gated",
    "fauna_waterfowl_flamingo": "fauna_evidence_gated",
    "fauna_freshwater_fish": "fauna_evidence_gated",
    "fauna_wetland_pelican": "fauna_evidence_gated",
    "fauna_marine_seabird": "fauna_evidence_gated",
}
# Mirrors packages/web-ui/static/entity-workshop/entity-atlas-v2.json archetype_tags.
ENTITY_ARCHETYPE_TAGS: dict[str, frozenset[str]] = {
    "flora_pinus_nigra": frozenset({"lake", "reservoir"}),
    "flora_cedrus_libani": frozenset({"lake", "reservoir"}),
    "flora_steppe_shrub": frozenset({"lake", "reservoir", "river"}),
    "flora_riparian_willow": frozenset({"lake", "wetland", "river"}),
    "flora_reedbed": frozenset({"lake", "wetland", "river"}),
    "flora_halophyte": frozenset({"lake", "wetland", "sea"}),
    "flora_riparian_gallery": frozenset({"river"}),
    "flora_water_lily": frozenset({"wetland"}),
    "geo_volcanic_basalt": frozenset({"lake", "reservoir"}),
    "geo_karst_limestone": frozenset({"lake", "reservoir", "river"}),
    "geo_hydromagnesite_shelf": frozenset({"lake"}),
    "geo_microbialite_tower": frozenset({"lake"}),
    "geo_salt_crust": frozenset({"lake", "wetland"}),
    "geo_canyon_wall": frozenset({"reservoir", "river"}),
    "geo_alluvial_bar": frozenset({"river"}),
    "geo_coastal_cliff": frozenset({"sea"}),
    "aqua_macrophyte": frozenset({"lake", "wetland", "river"}),
    "aqua_littoral_cobble": frozenset({"lake", "reservoir", "river", "sea"}),
    "aqua_pelagic_shimmer": frozenset({"lake", "reservoir", "sea"}),
    "aqua_seagrass_posidonia": frozenset({"sea"}),
    "struct_dam_crest": frozenset({"reservoir"}),
    "fauna_pearl_mullet": frozenset({"lake"}),
    "fauna_waterfowl_flamingo": frozenset({"lake", "wetland"}),
    "fauna_freshwater_fish": frozenset({"lake", "reservoir", "river"}),
    "fauna_wetland_pelican": frozenset({"wetland"}),
    "fauna_marine_seabird": frozenset({"sea"}),
}
ARCHETYPES = frozenset({"lake", "reservoir", "wetland", "river", "sea"})

_WORLDCOVER_LABELS = {
    10: "tree_cover",
    20: "shrubland",
    30: "grassland",
    40: "cropland",
    50: "built_up",
    60: "bare_sparse",
    70: "snow_ice",
    80: "permanent_water",
    90: "herbaceous_wetland",
    95: "mangroves",
    100: "moss_lichen",
}

_SOURCE_PROVENANCE = {
    "osm": "prov:osm",
    "terrain": "prov:dem",
    "worldcover": "prov:worldcover",
    "bathymetry": "prov:bathymetry",
    "chemistry": "prov:measurements:chemistry",
    "features": "prov:habitat:features",
    "traits": "prov:habitat:traits",
    "geology": "prov:measurements:geology",
    "gbif": "prov:gbif",
    "theme": "prov:measurements:theme",
}

PEARL_MULLET_RE = re.compile(r"^Alburnus\s+tarichi$", re.IGNORECASE)
FLAMINGO_RE = re.compile(r"^Phoenicopterus\s+(roseus|ruber)$", re.IGNORECASE)
PELICAN_RE = re.compile(r"^Pelecanus\s+crispus$", re.IGNORECASE)
SEABIRD_RE = re.compile(
    r"^(Larus|Chroicocephalus|Ichthyaetus|Sterna|Thalasseus|Sternula|Phalacrocorax)\b",
    re.IGNORECASE,
)
FRESHWATER_FISH_RE = re.compile(
    r"^(Cyprinus|Carassius|Sander|Tinca|Silurus|Acanthobrama|Capoeta|Barbus|Luciobarbus|"
    r"Oncorhynchus|Salmo|Gambusia|Aphanius|Cobitis|Oxynoemacheilus|Pseudophoxinus|"
    r"Chondrostoma|Scardinius|Rutilus|Leuciscus|Esox|Perca|Squalius|Anguilla|Clarias|"
    r"Coptodon|Oreochromis)\b",
    re.IGNORECASE,
)
_ALLOWED_OCCURRENCE_LICENSES = frozenset({"CC0-1.0", "CC-BY-4.0"})
_ALLOWED_MATCH_METHODS = frozenset({"spatial_inside", "spatial_shore_buffer"})
_BASE_RADIUS_CELLS = 4.0
_BRIDSON_ATTEMPTS = 30
_DEFAULT_MAX_MARKERS = 8


@dataclass(frozen=True, slots=True)
class Suitability:
    """One canonical ID's suitability mask/score and gate explanation."""

    mask: np.ndarray
    score: np.ndarray
    rule: str
    sources: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    requirements: dict[str, Any]
    gap_reason: str | None = None
    gate_type: str = "geo_suitability"


def _norm(value: np.ndarray, low: float, high: float) -> np.ndarray:
    if high <= low:
        return np.zeros_like(value, dtype=np.float64)
    return np.clip((value - low) / (high - low), 0.0, 1.0)


def _band(value: np.ndarray, low: float, high: float) -> np.ndarray:
    return (value >= low) & (value <= high)


def _scale_score(factors: list[np.ndarray], mask: np.ndarray) -> np.ndarray:
    score = np.ones(mask.shape, dtype=np.float64)
    for factor in factors:
        score = score * (0.25 + 0.75 * np.clip(factor, 0.0, 1.0))
    return np.where(mask, np.clip(score, 0.05, 1.0), 0.0)


def _grid_array(grid: Mapping[str, Any], key: str) -> np.ndarray:
    value = grid.get(key)
    if not isinstance(value, np.ndarray):
        raise ValueError(f"grid.{key} must be a numpy array")
    return value


def _setting(grid: Mapping[str, Any]) -> dict[str, Any]:
    setting = grid.get("setting")
    if not isinstance(setting, Mapping):
        raise ValueError("grid.setting mapping is required")
    return dict(setting)


def _features(evidence: Mapping[str, Any]) -> tuple[dict[str, int], dict[str, list[str]]]:
    section = evidence.get("features") or {}
    return dict(section.get("counts") or {}), dict(section.get("evidence_ids") or {})


def _traits(evidence: Mapping[str, Any]) -> tuple[dict[str, int], dict[str, list[str]]]:
    section = evidence.get("traits") or {}
    return dict(section.get("counts") or {}), dict(section.get("evidence_ids") or {})


def _characteristics(evidence: Mapping[str, Any], key: str) -> list[dict[str, Any]]:
    section = evidence.get("characteristics") or {}
    records = section.get(key) if isinstance(section, Mapping) else None
    if not isinstance(records, list):
        return []
    clean = [dict(record) for record in records if isinstance(record, Mapping)]
    return sorted(
        clean,
        key=lambda row: (
            str(row.get("source", "")),
            str(row.get("paper_id", "")),
            int(row.get("page_no") or 0),
            str(row.get("record_id", "")),
        ),
    )


def _characteristic_evidence_ids(records: list[dict[str, Any]]) -> tuple[str, ...]:
    return tuple(
        str(record.get("observation_id"))
        for record in records
        if str(record.get("observation_id") or "").strip()
    )


def _characteristic_sources(records: list[dict[str, Any]]) -> tuple[str, ...]:
    sources: list[str] = []
    for record in records:
        source = str(record.get("source") or "")
        if source and source not in sources:
            sources.append(source)
    return tuple(sources)


def _high_salinity(evidence: Mapping[str, Any]) -> tuple[bool, float | None, list[str]]:
    chemistry = evidence.get("chemistry") or {}
    value = chemistry.get("salinity_quote_ppt_max")
    return (
        bool(chemistry.get("high_salinity")),
        (float(value) if isinstance(value, (int, float)) else None),
        list(chemistry.get("salinity_evidence_ids") or []),
    )


def suitability_for(
    canonical_id: str, grid: Mapping[str, Any], evidence: Mapping[str, Any]
) -> Suitability:
    """Compute one canonical ID's pure suitability gate over the grid."""
    elevation = _grid_array(grid, "elevation_m")
    slope = _grid_array(grid, "slope_deg")
    aspect = _grid_array(grid, "aspect_deg")
    shore = _grid_array(grid, "shore_dist_m")
    depth = _grid_array(grid, "depth_m")
    water = _grid_array(grid, "water_mask").astype(bool)
    cover = _grid_array(grid, "worldcover_class").astype(np.int16)
    land = ~water
    # Signed ADR convention: positive on land, negative on water.
    shore_abs = np.abs(shore)
    feature_counts, feature_ids = _features(evidence)
    trait_counts, trait_ids = _traits(evidence)
    high_salinity, salinity_ppt, salinity_ids = _high_salinity(evidence)
    max_depth = float(grid.get("max_depth_m", float(depth.max()) or 1.0))
    geometry = grid.get("geometry")
    cell_scale = float(max(geometry.dx_m, geometry.dy_m)) if geometry is not None else 1.0
    shore_scale_note = f" (thresholds adapt to grid cell scale {cell_scale:.1f} m)"
    aspect_north = 0.5 + 0.5 * np.cos(np.radians(aspect))

    def land_rule(
        extra_mask: np.ndarray,
        factors: list[np.ndarray],
        rule: str,
        sources: tuple[str, ...],
        requirements: dict[str, Any],
    ) -> Suitability:
        mask = land & extra_mask
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=rule,
                sources=sources,
                evidence_ids=(),
                requirements=requirements,
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(factors, mask),
            rule=rule,
            sources=sources,
            evidence_ids=(),
            requirements=requirements,
        )

    if canonical_id == "flora_pinus_nigra":
        extra = (cover == 10) & _band(elevation, 600, 2300) & _band(slope, 4, 38)
        return land_rule(
            extra,
            [
                _norm(elevation, 600, 1400),
                _norm(slope, 4, 30),
                aspect_north,
            ],
            "land & worldcover=tree_cover & 600<=elev_m<=2300 & 4<=slope_deg<=38",
            ("osm", "terrain", "worldcover"),
            {"worldcover_class": 10, "elevation_m": [600, 2300], "slope_deg": [4, 38]},
        )
    if canonical_id == "flora_cedrus_libani":
        extra = (cover == 10) & _band(elevation, 900, 2300) & _band(slope, 12, 42)
        return land_rule(
            extra,
            [
                _norm(elevation, 900, 1700),
                _norm(slope, 12, 38),
                0.4 + 0.6 * aspect_north,
            ],
            "land & worldcover=tree_cover & 900<=elev_m<=2300 & 12<=slope_deg<=42",
            ("osm", "terrain", "worldcover"),
            {"worldcover_class": 10, "elevation_m": [900, 2300], "slope_deg": [12, 42]},
        )
    if canonical_id == "flora_steppe_shrub":
        extra = np.isin(cover, [20, 30, 60]) & (slope <= 28) & (elevation >= 500)
        return land_rule(
            extra,
            [_norm(elevation, 500, 1800), 1.0 - _norm(slope, 0, 28), _norm(cover == 30, 0, 1)],
            "land & worldcover in [shrubland,grassland,bare_sparse] & 500<=elev_m & slope_deg<=28",
            ("osm", "terrain", "worldcover"),
            {"worldcover_class": [20, 30, 60], "slope_deg_max": 28, "elevation_m_min": 500},
        )
    if canonical_id == "flora_riparian_willow":
        if high_salinity:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="land & 0<shore_dist_m<=250 & slope_deg<=15 & non-saline chemistry",
                sources=("osm", "terrain", "worldcover", "chemistry"),
                evidence_ids=tuple(salinity_ids[:2]),
                requirements={"shore_dist_m": [0, 250], "slope_deg_max": 15},
                gap_reason="high_salinity_evidence_blocks_riparian_willow_gate",
            )
        shore_limit = max(250.0, 1.25 * cell_scale)
        extra = (
            (shore > 0) & (shore <= shore_limit) & (slope <= 15) & np.isin(cover, [10, 30, 40, 90])
        )
        suit = land_rule(
            extra,
            [
                1.0 - _norm(shore, 0, shore_limit),
                1.0 - _norm(slope, 0, 15),
                _norm(np.isin(cover, [10, 90]), 0, 1),
            ],
            f"land & 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=15 & worldcover in [tree,grass,crop,wetland] & non-saline{shore_scale_note}",
            ("osm", "terrain", "worldcover", "chemistry"),
            {"shore_dist_m": [0, 250], "slope_deg_max": 15},
        )
        return suit
    if canonical_id == "flora_reedbed":
        reed_count = int(feature_counts.get("reed_bed", 0))
        reed_records = _characteristics(evidence, "reed_bed") if reed_count <= 0 else []
        if reed_count <= 0 and not reed_records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed habitat feature reed_bed evidence required & shoreline 0<shore_dist_m<=200 & slope_deg<=10",
                sources=("osm", "terrain", "worldcover", "features"),
                evidence_ids=(),
                requirements={"feature": "reed_bed", "shore_dist_m_max": 200, "slope_deg_max": 10},
                gap_reason="missing_reed_bed_feature_evidence",
            )
        shore_limit = max(200.0, 1.5 * cell_scale)
        shallow_or_edge = (
            (
                (water & (shore < 0) & (shore_abs <= shore_limit))
                | (land & (shore > 0) & (shore <= shore_limit))
            )
            & (slope <= 10)
            & (((water) & (depth <= 2.0)) | (land & np.isin(cover, [10, 30, 90])))
        )
        mask = shallow_or_edge
        uses_theme = reed_count <= 0
        source_name = "theme" if uses_theme else "features"
        reed_evidence_ids = (
            _characteristic_evidence_ids(reed_records)
            if uses_theme
            else tuple(feature_ids.get("reed_bed", [])[:3])
        )
        rule_prefix = "cited reed_bed observation" if uses_theme else "reed_bed feature"
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"{rule_prefix} + shoreline distance<=adaptive_limit & slope_deg<=10",
                sources=("osm", "terrain", "worldcover", "bathymetry", source_name),
                evidence_ids=reed_evidence_ids,
                requirements={
                    "feature": "reed_bed",
                    **(
                        {"feature_count": reed_count}
                        if not uses_theme
                        else {"observation_count": len(reed_records)}
                    ),
                },
                gap_reason="no_cells_passed_suitability_gate",
            )
        factors = [
            1.0 - _norm(shore_abs, 0, shore_limit),
            1.0 - _norm(depth, 0, 2.0),
            1.0 - _norm(slope, 0, 10),
        ]
        return Suitability(
            mask=mask,
            score=_scale_score(factors, mask),
            rule=f"{rule_prefix} + shoreline 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=10{shore_scale_note}",
            sources=("osm", "terrain", "worldcover", "bathymetry", source_name),
            evidence_ids=reed_evidence_ids,
            requirements=(
                {
                    "feature": "reed_bed_observation",
                    "observation_count": len(reed_records),
                    "shore_dist_m_max": round(shore_limit, 1),
                    "slope_deg_max": 10,
                }
                if uses_theme
                else {
                    "feature": "reed_bed_count",
                    "shore_dist_m_max": round(shore_limit, 1),
                    "slope_deg_max": 10,
                }
            ),
        )
    if canonical_id == "flora_halophyte":
        if not high_salinity:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="cited salinity quote >=5 ppt required & land 0<shore_dist_m<=350 & slope_deg<=20",
                sources=("osm", "terrain", "worldcover", "chemistry"),
                evidence_ids=(),
                requirements={"salinity_ppt_min": 5, "shore_dist_m": [0, 350], "slope_deg_max": 20},
                gap_reason="missing_high_salinity_evidence",
            )
        shore_limit = max(350.0, 1.25 * cell_scale)
        extra = (
            (shore > 0)
            & (shore <= shore_limit)
            & (slope <= 20)
            & np.isin(cover, [10, 20, 30, 40, 60])
        )
        suit = land_rule(
            extra,
            [
                1.0 - _norm(shore, 0, shore_limit),
                1.0 - _norm(slope, 0, 20),
                np.full(shore.shape, min(1.0, (salinity_ppt or 5.0) / 30.0)),
            ],
            f"cited salinity quote >=5 ppt & land 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=20 & worldcover in [tree,shrub,grass,crop,bare]{shore_scale_note}",
            ("osm", "terrain", "worldcover", "chemistry"),
            {
                "salinity_quote_ppt_max": salinity_ppt,
                "shore_dist_m_max": round(shore_limit, 1),
                "slope_deg_max": 20,
            },
        )
        if suit.gap_reason is None:
            suit = Suitability(
                mask=suit.mask,
                score=suit.score,
                rule=suit.rule,
                sources=suit.sources,
                evidence_ids=tuple(salinity_ids[:2]),
                requirements=suit.requirements,
            )
        return suit
    if canonical_id == "geo_volcanic_basalt":
        records = _characteristics(evidence, "volcanic")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed paper observation of volcanic/basalt geology required & land slope_deg>=8",
                sources=("osm", "terrain", "worldcover", "geology"),
                evidence_ids=(),
                requirements={"characteristic": "volcanic_or_basalt", "slope_deg_min": 8},
                gap_reason="missing_volcanic_basalt_observation_evidence",
                gate_type="paper_observation",
            )
        extra = (slope >= 8) & (shore <= 8000) & (shore > 0)
        suit = land_rule(
            extra,
            [_norm(slope, 8, 30), np.where(np.isin(cover, [60, 30, 20]), 1.0, 0.45)],
            "cited volcanic/basalt paper observation & land slope_deg>=8 & shore_dist_m<=8000",
            ("osm", "terrain", "worldcover", "geology"),
            {
                "characteristic": "volcanic_or_basalt",
                "observation_count": len(records),
                "slope_deg_min": 8,
            },
        )
        return Suitability(
            mask=suit.mask,
            score=suit.score,
            rule=suit.rule,
            sources=suit.sources,
            evidence_ids=_characteristic_evidence_ids(records),
            requirements=suit.requirements,
            gap_reason=suit.gap_reason,
            gate_type="paper_observation",
        )
    if canonical_id == "geo_karst_limestone":
        records = _characteristics(evidence, "karst")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed paper observation of karst/limestone geology required & land slope_deg>=12",
                sources=("osm", "terrain", "worldcover", "geology"),
                evidence_ids=(),
                requirements={"characteristic": "karst_limestone", "slope_deg_min": 12},
                gap_reason="missing_karst_limestone_observation_evidence",
                gate_type="paper_observation",
            )
        extra = (slope >= 12) & (shore <= 8000) & (shore > 0)
        suit = land_rule(
            extra,
            [_norm(slope, 12, 35), np.where(np.isin(cover, [60, 30, 10]), 1.0, 0.4)],
            "cited karst/limestone paper observation & land slope_deg>=12 & shore_dist_m<=8000",
            ("osm", "terrain", "worldcover", "geology"),
            {
                "characteristic": "karst_limestone",
                "observation_count": len(records),
                "slope_deg_min": 12,
            },
        )
        return Suitability(
            mask=suit.mask,
            score=suit.score,
            rule=suit.rule,
            sources=suit.sources,
            evidence_ids=_characteristic_evidence_ids(records),
            requirements=suit.requirements,
            gap_reason=suit.gap_reason,
            gate_type="paper_observation",
        )
    if canonical_id == "geo_hydromagnesite_shelf":
        records = _characteristics(evidence, "hydromagnesite")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed paper observation of hydromagnesite required & shallow shelf depth_m<=4",
                sources=("osm", "terrain", "worldcover", "bathymetry", "features", "traits"),
                evidence_ids=(),
                requirements={"characteristic": "hydromagnesite", "depth_m_max": 4},
                gap_reason="missing_hydromagnesite_observation_evidence",
                gate_type="paper_observation",
            )
        shore_limit = max(300.0, 1.25 * cell_scale)
        land_limit = max(120.0, 0.75 * cell_scale)
        mask = (
            water & (shore <= 0) & (shore_abs <= shore_limit) & (depth >= 0.0) & (depth <= 4.0)
        ) | (
            land & (shore > 0) & (shore <= land_limit) & (slope <= 8) & np.isin(cover, [30, 60, 70])
        )
        evidence_ids = _characteristic_evidence_ids(records)
        sources = (
            "osm",
            "terrain",
            "worldcover",
            "bathymetry",
            *_characteristic_sources(records),
            *(
                ()
                if any(src in {"features", "traits"} for src in _characteristic_sources(records))
                else ("features", "traits")
            ),
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule="hydromagnesite paper observation & shallow shelf depth_m<=4 or low-slope shore",
                sources=sources,
                evidence_ids=evidence_ids,
                requirements={
                    "characteristic": "hydromagnesite",
                    "observation_count": len(records),
                    "depth_m_max": 4,
                },
                gap_reason="no_cells_passed_suitability_gate",
                gate_type="paper_observation",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [1.0 - _norm(depth, 0, 4.0), 1.0 - _norm(shore_abs, 0, shore_limit)], mask
            ),
            rule=(
                "cited hydromagnesite paper observation & ((water & depth_m<=4 & "
                f"-shore_dist_m<={shore_limit:.0f}) | (land shore_dist_m<={land_limit:.0f} slope<=8))"
            ),
            sources=sources,
            evidence_ids=evidence_ids,
            requirements={
                "characteristic": "hydromagnesite",
                "observation_count": len(records),
                "depth_m_max": 4,
                "shore_dist_m_max": round(shore_limit, 1),
            },
            gate_type="paper_observation",
        )
    if canonical_id == "geo_microbialite_tower":
        records = _characteristics(evidence, "microbialite")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed microbialite paper observation required & water shallow_shelf depth & shoreline",
                sources=("osm", "terrain", "worldcover", "bathymetry", "features", "traits"),
                evidence_ids=(),
                requirements={"characteristic": "microbialite"},
                gap_reason="missing_microbialite_observation_evidence",
                gate_type="paper_observation",
            )
        evidence_ids = _characteristic_evidence_ids(records)
        sources = (
            "osm",
            "terrain",
            "worldcover",
            "bathymetry",
            *_characteristic_sources(records),
            *(
                ()
                if any(src in {"features", "traits"} for src in _characteristic_sources(records))
                else ("features", "traits")
            ),
        )
        # Vertical microbialite towers are a soda/volcanic lake morphology
        # (Lake Van). Karst/hydromagnesite-shelf lakes (Lake Salda) express
        # microbialites as horizontal shelves, already owned by
        # geo_hydromagnesite_shelf; do not stack Van-type columns there.
        setting = _setting(grid)
        setting_flags = sorted(
            str(key)
            for key, value in setting.items()
            if key != "geomorphic_setting" and value is True
        )
        tower_rule = (
            "cited microbialite paper observation & soda/volcanic setting without "
            "karst/hydromagnesite shelf setting required for vertical microbialite towers"
        )
        setting_requirements = {
            "characteristic": "microbialite",
            "observation_count": len(records),
            "setting_requires_any": ["soda", "volcanic"],
            "setting_excludes": ["karst", "hydromagnesite"],
            "setting_flags": setting_flags,
        }
        allows_vertical = (bool(setting.get("soda")) or bool(setting.get("volcanic"))) and not (
            bool(setting.get("karst")) or bool(setting.get("hydromagnesite"))
        )
        if not allows_vertical:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule=tower_rule,
                sources=sources,
                evidence_ids=evidence_ids,
                requirements=setting_requirements,
                gap_reason="microbialite_tower_setting_excluded",
                gate_type="paper_observation",
            )
        shore_limit = max(1500.0, 2.5 * cell_scale)
        depth_limit = max(25.0, 0.12 * max_depth)
        mask = water & _band(depth, 1.0, depth_limit) & (shore <= 0) & (shore_abs <= shore_limit)
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=(
                    f"microbialite paper observation + soda/volcanic setting + water "
                    f"1<=depth_m<={depth_limit:.0f} & -shore_dist_m<={shore_limit:.0f}"
                ),
                sources=sources,
                evidence_ids=evidence_ids,
                requirements={
                    **setting_requirements,
                    "depth_m_max": round(depth_limit, 1),
                },
                gap_reason="no_cells_passed_suitability_gate",
                gate_type="paper_observation",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [1.0 - _norm(depth, 1.0, depth_limit), 1.0 - _norm(shore_abs, 0, shore_limit)], mask
            ),
            rule=(
                "cited microbialite paper observation + soda/volcanic setting & water "
                f"1<=depth_m<={depth_limit:.0f} & -shore_dist_m<={shore_limit:.0f}{shore_scale_note}"
            ),
            sources=sources,
            evidence_ids=evidence_ids,
            requirements={
                **setting_requirements,
                "depth_m_max": round(depth_limit, 1),
                "shore_dist_m_max": round(shore_limit, 1),
            },
            gate_type="paper_observation",
        )
    if canonical_id == "geo_salt_crust":
        records = _characteristics(evidence, "salt_crust")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reviewed paper observation of salt crust/evaporite required & cited salinity & shoreline",
                sources=("osm", "terrain", "worldcover", "bathymetry", "chemistry", "geology"),
                evidence_ids=(),
                requirements={"characteristic": "salt_crust", "salinity_ppt_min": 5},
                gap_reason="missing_salt_crust_observation_evidence",
                gate_type="paper_observation",
            )
        if not high_salinity:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="cited salinity quote >=5 ppt required & salt crust paper observation & shoreline",
                sources=("osm", "terrain", "worldcover", "bathymetry", "chemistry", "geology"),
                evidence_ids=_characteristic_evidence_ids(records),
                requirements={"characteristic": "salt_crust", "salinity_ppt_min": 5},
                gap_reason="missing_high_salinity_evidence",
                gate_type="paper_observation",
            )
        shore_limit = max(150.0, 1.25 * cell_scale)
        mask = (
            (water & (shore <= 0) & (depth <= 1.5))
            | (land & (shore > 0) & (shore <= shore_limit) & (slope <= 10))
        ) & (np.isin(cover, [30, 60, 70, 80]) | water)
        evidence_ids = (*_characteristic_evidence_ids(records), *tuple(salinity_ids[:2]))
        sources = (
            "osm",
            "terrain",
            "worldcover",
            "bathymetry",
            "chemistry",
            *_characteristic_sources(records),
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule="salt crust paper observation + high salinity + shoreline depth_m<=1.5 or land shore band",
                sources=sources,
                evidence_ids=evidence_ids,
                requirements={
                    "characteristic": "salt_crust",
                    "salinity_quote_ppt_max": salinity_ppt,
                },
                gap_reason="no_cells_passed_suitability_gate",
                gate_type="paper_observation",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [1.0 - _norm(depth, 0, 1.5), 1.0 - _norm(shore_abs, 0, shore_limit)], mask
            ),
            rule=(
                "cited salt crust paper observation + salinity>=5 ppt & (water depth_m<=1.5 | "
                f"land shore_dist_m<={shore_limit:.0f} slope_deg<=10){shore_scale_note}"
            ),
            sources=sources,
            evidence_ids=evidence_ids,
            requirements={
                "characteristic": "salt_crust",
                "salinity_quote_ppt_max": salinity_ppt,
                "depth_m_max": 1.5,
                "shore_dist_m_max": round(shore_limit, 1),
            },
            gate_type="paper_observation",
        )
    if canonical_id == "aqua_macrophyte":
        shore_limit = max(450.0, 1.25 * cell_scale)
        mask = (
            water
            & (shore <= 0)
            & (shore_abs <= shore_limit)
            & _band(depth, 0.0, 6.0)
            & (slope <= 25)
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"water & -{shore_limit:.0f}<=shore_dist_m<=0 & 0<=depth_m<=6 & slope_deg<=25{shore_scale_note}",
                sources=("osm", "terrain", "bathymetry"),
                evidence_ids=(),
                requirements={
                    "shore_dist_m_max": round(shore_limit, 1),
                    "depth_m_max": 6.0,
                    "slope_deg_max": 25,
                },
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score([1.0 - _norm(depth, 0.0, 6.0), 1.0 - _norm(slope, 0, 25)], mask),
            rule=f"water & -{shore_limit:.0f}<=shore_dist_m<=0 & 0<=depth_m<=6 & slope_deg<=25{shore_scale_note}",
            sources=("osm", "terrain", "bathymetry"),
            evidence_ids=(),
            requirements={
                "shore_dist_m_max": round(shore_limit, 1),
                "depth_m_max": 6.0,
                "slope_deg_max": 25,
            },
        )
    if canonical_id == "aqua_littoral_cobble":
        shore_limit = max(350.0, 1.25 * cell_scale)
        mask = water & (shore <= 0) & (shore_abs <= shore_limit) & (depth <= 8.0)
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"water & depth_m<=8 & -{shore_limit:.0f}<=shore_dist_m<=0{shore_scale_note}",
                sources=("osm", "terrain", "bathymetry"),
                evidence_ids=(),
                requirements={"depth_m_max": 8.0, "shore_dist_m_max": round(shore_limit, 1)},
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [1.0 - _norm(shore_abs, 0, shore_limit), 1.0 - _norm(depth, 0, 8.0)], mask
            ),
            rule=f"water & depth_m<=8 & -{shore_limit:.0f}<=shore_dist_m<=0{shore_scale_note}",
            sources=("osm", "terrain", "bathymetry"),
            evidence_ids=(),
            requirements={"depth_m_max": 8.0, "shore_dist_m_max": round(shore_limit, 1)},
        )
    if canonical_id == "aqua_pelagic_shimmer":
        threshold = max(10.0, 0.25 * max_depth)
        mask = water & (depth >= threshold)
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"water & depth_m>=max(10,0.25*max_depth={threshold:.2f})",
                sources=("osm", "terrain", "bathymetry"),
                evidence_ids=(),
                requirements={"depth_m_min": round(threshold, 3)},
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [_norm(depth, threshold, max_depth), _norm(-shore, 0, max(-shore.min(), 1.0))], mask
            ),
            rule=f"water & depth_m>=max(10,0.25*max_depth={threshold:.2f})",
            sources=("osm", "terrain", "bathymetry"),
            evidence_ids=(),
            requirements={"depth_m_min": round(threshold, 3)},
        )
    if canonical_id == "flora_riparian_gallery":
        shore_limit = max(420.0, 1.25 * cell_scale)
        extra = (
            (shore > 0)
            & (shore <= shore_limit)
            & (slope <= 20)
            & np.isin(cover, [10, 90, 30, 40])
            & _band(elevation, 0, 1650)
        )
        return land_rule(
            extra,
            [
                1.0 - _norm(shore, 0, shore_limit),
                1.0 - _norm(slope, 0, 20),
                _norm(np.isin(cover, [10, 90]), 0, 1),
            ],
            f"river riparian gallery: land & 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=20 & worldcover in [tree,wetland,grass,crop] & elevation<=1650{shore_scale_note}",
            ("osm", "terrain", "worldcover"),
            {
                "worldcover_class": [10, 90, 30, 40],
                "shore_dist_m_max": round(shore_limit, 1),
                "slope_deg_max": 20,
            },
        )
    if canonical_id == "flora_water_lily":
        shore_limit = max(650.0, 1.5 * cell_scale)
        lily_surface = water | (cover == 90)
        extra = (
            (shore_abs <= shore_limit) & (slope <= 5) & _band(elevation, 0, 1600) & (depth <= 3.0)
        )
        mask = lily_surface & extra
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"wetland water/herbaceous_wetland & |shore_dist_m|<={shore_limit:.0f} & slope_deg<=5 & depth_m<=3{shore_scale_note}",
                sources=("osm", "terrain", "worldcover", "bathymetry"),
                evidence_ids=(),
                requirements={
                    "shore_dist_m_abs_max": round(shore_limit, 1),
                    "slope_deg_max": 5,
                    "depth_m_max": 3.0,
                },
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [
                    1.0 - _norm(shore_abs, 0, shore_limit),
                    1.0 - _norm(slope, 0, 5),
                    1.0 - _norm(depth, 0, 3.0),
                ],
                mask,
            ),
            rule=f"wetland water/herbaceous_wetland & |shore_dist_m|<={shore_limit:.0f} & slope_deg<=5 & depth_m<=3{shore_scale_note}",
            sources=("osm", "terrain", "worldcover", "bathymetry"),
            evidence_ids=(),
            requirements={
                "shore_dist_m_abs_max": round(shore_limit, 1),
                "slope_deg_max": 5,
                "depth_m_max": 3.0,
            },
        )
    if canonical_id == "geo_canyon_wall":
        mask = (
            land
            & (slope >= 20)
            & (slope <= 75)
            & (shore > 0)
            & (shore <= 6000)
            & _band(elevation, 50, 2600)
            & np.isin(cover, [60, 20, 30])
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule="land & 20<=slope_deg<=75 & 0<shore_dist_m<=6000 & elevation 50..2600 & worldcover in [bare,shrub,grass]",
                sources=("osm", "terrain", "worldcover"),
                evidence_ids=(),
                requirements={"slope_deg": [20, 75], "elevation_m": [50, 2600]},
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [_norm(slope, 20, 55), 1.0 - _norm(shore, 0, 6000), _norm(elevation, 50, 1400)],
                mask,
            ),
            rule="land & 20<=slope_deg<=75 & 0<shore_dist_m<=6000 & elevation 50..2600 & worldcover in [bare,shrub,grass]",
            sources=("osm", "terrain", "worldcover"),
            evidence_ids=(),
            requirements={"slope_deg": [20, 75], "elevation_m": [50, 2600]},
        )
    if canonical_id == "geo_alluvial_bar":
        shore_limit = max(600.0, 2.0 * cell_scale)
        water_surface = grid.get("water_surface_m")
        if not isinstance(water_surface, (int, float)) or not math.isfinite(float(water_surface)):
            water_surface = (
                float(elevation[water].min()) if bool(water.any()) else float(elevation.min())
            )
        mask = (
            land
            & (shore > 0)
            & (shore <= shore_limit)
            & (slope <= 10)
            & (elevation <= float(water_surface) + 25.0)
            & np.isin(cover, [60, 80, 30, 40])
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"river alluvial bar: land & 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=10 & elevation <= water_surface+25m & worldcover in [bare,water,grass,crop]{shore_scale_note}",
                sources=("osm", "terrain", "worldcover"),
                evidence_ids=(),
                requirements={
                    "shore_dist_m_max": round(shore_limit, 1),
                    "slope_deg_max": 10,
                    "elevation_above_water_m_max": 25.0,
                },
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [
                    1.0 - _norm(shore, 0, shore_limit),
                    1.0 - _norm(slope, 0, 10),
                    1.0 - _norm(elevation - float(water_surface), 0, 25),
                ],
                mask,
            ),
            rule=f"river alluvial bar: land & 0<shore_dist_m<={shore_limit:.0f} & slope_deg<=10 & elevation <= water_surface+25m & worldcover in [bare,water,grass,crop]{shore_scale_note}",
            sources=("osm", "terrain", "worldcover"),
            evidence_ids=(),
            requirements={
                "shore_dist_m_max": round(shore_limit, 1),
                "slope_deg_max": 10,
                "elevation_above_water_m_max": 25.0,
            },
        )
    if canonical_id == "geo_coastal_cliff":
        mask = (
            land
            & (slope >= 12)
            & (shore > 0)
            & (shore <= 4000)
            & _band(elevation, 0, 180)
            & np.isin(cover, [60, 20, 30, 10])
        )
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule="sea coastal cliff: land & slope_deg>=12 & 0<shore_dist_m<=4000 & elevation 0..180 & worldcover in [bare,shrub,grass,tree]",
                sources=("osm", "terrain", "worldcover"),
                evidence_ids=(),
                requirements={"slope_deg_min": 12, "elevation_m": [0, 180]},
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [_norm(slope, 12, 40), 1.0 - _norm(shore, 0, 4000), 1.0 - _norm(elevation, 0, 180)],
                mask,
            ),
            rule="sea coastal cliff: land & slope_deg>=12 & 0<shore_dist_m<=4000 & elevation 0..180 & worldcover in [bare,shrub,grass,tree]",
            sources=("osm", "terrain", "worldcover"),
            evidence_ids=(),
            requirements={"slope_deg_min": 12, "elevation_m": [0, 180]},
        )
    if canonical_id == "aqua_seagrass_posidonia":
        records = _characteristics(evidence, "posidonia")
        if not records:
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="cited Posidonia/Zostera/deniz çayırı observation required & marine water 0.5<=depth_m<=35 & slope_deg<=15",
                sources=("osm", "terrain", "worldcover", "bathymetry", "theme"),
                evidence_ids=(),
                requirements={"characteristic": "posidonia", "depth_m": [0.5, 35]},
                gap_reason="missing_posidonia_observation_evidence",
                gate_type="paper_observation",
            )
        mask = water & _band(depth, 0.5, 35.0) & (slope <= 15) & (shore <= 0) & (cover == 80)
        evidence_ids = _characteristic_evidence_ids(records)
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule="cited Posidonia/Zostera/deniz çayırı observation & marine water 0.5<=depth_m<=35 & slope_deg<=15",
                sources=("osm", "terrain", "worldcover", "bathymetry", "theme"),
                evidence_ids=evidence_ids,
                requirements={"characteristic": "posidonia", "depth_m": [0.5, 35]},
                gap_reason="no_cells_passed_suitability_gate",
                gate_type="paper_observation",
            )
        return Suitability(
            mask=mask,
            score=_scale_score([1.0 - _norm(depth, 0.5, 35.0), 1.0 - _norm(slope, 0, 15)], mask),
            rule="cited Posidonia/Zostera/deniz çayırı observation & marine water 0.5<=depth_m<=35 & slope_deg<=15",
            sources=("osm", "terrain", "worldcover", "bathymetry", "theme"),
            evidence_ids=evidence_ids,
            requirements={
                "characteristic": "posidonia",
                "observation_count": len(records),
                "depth_m": [0.5, 35],
            },
            gate_type="paper_observation",
        )
    if canonical_id == "struct_dam_crest":
        outlet = grid.get("dam_outlet")
        if not isinstance(outlet, Mapping) or not (
            isinstance(outlet.get("lon"), (int, float))
            and isinstance(outlet.get("lat"), (int, float))
        ):
            return Suitability(
                mask=np.zeros(water.shape, dtype=bool),
                score=np.zeros(water.shape),
                rule="reservoir HydroLAKES pour point (dam outlet) metadata required & land shore near crest",
                sources=("osm", "terrain", "worldcover"),
                evidence_ids=(),
                requirements={"dam_outlet": True},
                gap_reason="missing_dam_outlet_metadata",
            )
        outlet_lon, outlet_lat = float(outlet["lon"]), float(outlet["lat"])
        grid_x, grid_y = (
            geometry.grid_at(outlet_lon, outlet_lat) if geometry is not None else (0.0, 0.0)
        )
        yy, xx = np.mgrid[0 : water.shape[0], 0 : water.shape[1]]
        dist_m = (
            np.hypot((xx - grid_x) * geometry.dx_m, (yy - grid_y) * geometry.dy_m)
            if geometry is not None
            else np.zeros(water.shape)
        )
        outlet_limit = max(5000.0, 8.0 * cell_scale)
        shore_limit = max(900.0, 2.0 * cell_scale)
        mask = land & (shore > 0) & (shore <= shore_limit) & (dist_m <= outlet_limit)
        if not bool(mask.any()):
            return Suitability(
                mask=mask,
                score=np.zeros(mask.shape),
                rule=f"dam crest: land shore near HydroLAKES pour point <= {outlet_limit:.0f} m",
                sources=("osm", "terrain", "worldcover"),
                evidence_ids=(),
                requirements={"dam_outlet": [round(outlet_lon, 6), round(outlet_lat, 6)]},
                gap_reason="no_cells_passed_suitability_gate",
            )
        return Suitability(
            mask=mask,
            score=_scale_score(
                [1.0 - _norm(dist_m, 0, outlet_limit), 1.0 - _norm(shore, 0, shore_limit)], mask
            ),
            rule=f"dam crest: land & 0<shore_dist_m<={shore_limit:.0f} & distance to HydroLAKES pour point <={outlet_limit:.0f} m",
            sources=("osm", "terrain", "worldcover"),
            evidence_ids=(),
            requirements={
                "dam_outlet": [round(outlet_lon, 6), round(outlet_lat, 6)],
                "outlet_radius_m": round(outlet_limit, 1),
                "shore_dist_m_max": round(shore_limit, 1),
            },
        )
    raise ValueError(f"unknown canonical_id: {canonical_id}")


def bridson_poisson_points(
    mask: np.ndarray,
    density: np.ndarray,
    *,
    min_radius: float = _BASE_RADIUS_CELLS,
    max_points: int = _DEFAULT_MAX_MARKERS,
    seed: int | str = 0,
    attempts: int = _BRIDSON_ATTEMPTS,
) -> list[tuple[float, float, float]]:
    """Density-adaptive Bridson Poisson-disk sampling in grid coordinates.

    Returns ``(x, y, local_radius)`` tuples. Each point's radius shrinks with
    higher local suitability ``density`` in [0.25, 1], so dense habitat yields
    more markers while every pair still respects max(local radii).
    """
    domain = np.asarray(mask, dtype=bool)
    dens = np.asarray(density, dtype=np.float64)
    if domain.shape != dens.shape or domain.ndim != 2:
        raise ValueError("mask and density must be matching 2-D arrays")
    if not math.isfinite(min_radius) or min_radius <= 0:
        raise ValueError("min_radius must be positive")
    if max_points < 0:
        raise ValueError("max_points must be non-negative")
    height, width = domain.shape
    eligible = domain & (dens > 0)
    if not bool(eligible.any()) or max_points == 0:
        return []
    density_clamped = np.clip(dens, 0.25, 1.0)
    if isinstance(seed, str):
        digest = hashlib.sha256(seed.encode("utf-8")).digest()
        rng = random.Random(int.from_bytes(digest[:8], "big"))
    else:
        rng = random.Random(int(seed))
    max_radius = min_radius / math.sqrt(0.25)
    hash_cell = max(max_radius, 1e-6)
    grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
    points: list[tuple[float, float, float]] = []
    active: list[int] = []

    def radius_at(x: float, y: float) -> float:
        col = min(width - 1, max(0, int(math.floor(x))))
        row = min(height - 1, max(0, int(math.floor(y))))
        return min_radius / math.sqrt(float(density_clamped[row, col]))

    def collides(x: float, y: float, radius: float) -> bool:
        gx, gy = int(math.floor(x / hash_cell)), int(math.floor(y / hash_cell))
        reach = int(math.ceil(max(radius, max_radius) / hash_cell)) + 1
        for nx in range(gx - reach, gx + reach + 1):
            for ny in range(gy - reach, gy + reach + 1):
                for px, py, pr in grid.get((nx, ny), ()):
                    if math.hypot(px - x, py - y) < max(radius, pr):
                        return True
        return False

    def add_point(x: float, y: float) -> None:
        radius = radius_at(x, y)
        points.append((x, y, radius))
        active.append(len(points) - 1)
        grid.setdefault(
            (int(math.floor(x / hash_cell)), int(math.floor(y / hash_cell))), []
        ).append((x, y, radius))

    rows, cols = np.nonzero(eligible)
    seed_idx = rng.randrange(len(rows))
    seed_row = int(rows[seed_idx])
    seed_col = int(cols[seed_idx])
    add_point(seed_col + 0.5, seed_row + 0.5)

    while active and len(points) < max_points:
        active_idx = rng.randrange(len(active))
        base_idx = active[active_idx]
        bx, by, br = points[base_idx]
        accepted = False
        for _ in range(attempts):
            angle = rng.random() * math.tau
            distance = rng.uniform(br, 2.0 * br)
            x = bx + math.cos(angle) * distance
            y = by + math.sin(angle) * distance
            if not (0.0 <= x < width and 0.0 <= y < height):
                continue
            col, row = int(math.floor(x)), int(math.floor(y))
            if not bool(eligible[row, col]):
                continue
            radius = radius_at(x, y)
            if collides(x, y, radius):
                continue
            add_point(x, y)
            accepted = True
            break
        if not accepted:
            active[active_idx] = active[-1]
            active.pop()
    return points


def _seed_for(lake_id: int, canonical_id: str) -> str:
    return f"{lake_id}:{canonical_id}:taş-atölyesi-v1"


def _marker_item(
    canonical_id: str,
    x: float,
    y: float,
    grid: Mapping[str, Any],
    suit: Suitability,
    extra_evidence_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    geometry = grid["geometry"]
    arrays = {
        "elevation_m": _grid_array(grid, "elevation_m"),
        "slope_deg": _grid_array(grid, "slope_deg"),
        "aspect": _grid_array(grid, "aspect_deg"),
        "shore_dist_m": _grid_array(grid, "shore_dist_m"),
        "depth_m": _grid_array(grid, "depth_m"),
    }
    row = min(arrays["elevation_m"].shape[0] - 1, max(0, int(math.floor(y))))
    col = min(arrays["elevation_m"].shape[1] - 1, max(0, int(math.floor(x))))
    lon, lat = geometry.lonlat_at(x, y)
    cover_code = int(_grid_array(grid, "worldcover_class")[row, col])
    provenance_ids = list(dict.fromkeys(_SOURCE_PROVENANCE[source] for source in suit.sources))
    evidence_ids = [*extra_evidence_ids, *suit.evidence_ids]
    requirements = dict(suit.requirements)
    return {
        "canonical_id": canonical_id,
        "guild": CANONICAL_GUILDS[canonical_id],
        "entity_type": "habitat_suitability_marker",
        "x": round(float(x), 3),
        "y": round(float(y), 3),
        "lon": round(float(lon), 6),
        "lat": round(float(lat), 6),
        "elevation_m": round(float(arrays["elevation_m"][row, col]), 2),
        "slope_deg": round(float(arrays["slope_deg"][row, col]), 2),
        "aspect": round(float(arrays["aspect"][row, col]), 2),
        "worldcover_class": cover_code,
        "worldcover_label": _WORLDCOVER_LABELS.get(cover_code, f"class_{cover_code}"),
        "ecoregion": str(grid.get("ecoregion", "unknown")),
        "shore_dist_m": round(float(arrays["shore_dist_m"][row, col]), 2),
        "depth_m": round(float(arrays["depth_m"][row, col]), 2),
        "evidence_gate": {
            "passed": True,
            "status": "suitability_gate_passed",
            "evidence_type": suit.gate_type,
            "rule": suit.rule,
            "requirements": requirements,
            "evidence_ids": evidence_ids,
        },
        "provenance_ids": provenance_ids,
    }


def _select_occurrences(
    occurrences: list[dict[str, Any]],
    predicate: Callable[[str], bool],
    grid: Mapping[str, Any],
    *,
    max_points: int,
    min_spacing_m: float = 400.0,
) -> list[dict[str, Any]]:
    geometry = grid["geometry"]
    west, south, east, north = geometry.west, geometry.south, geometry.east, geometry.north
    selected: list[dict[str, Any]] = []
    coords: list[tuple[float, float]] = []
    ordered = sorted(
        occurrences,
        key=lambda row: (str(row.get("occurrence_id", "")), str(row.get("taxon_id", ""))),
    )
    for row in ordered:
        name = str(row.get("scientific_name") or "").strip()
        if not predicate(name):
            continue
        if str(row.get("occurrence_status") or "").lower() != "present":
            continue
        if row.get("coordinates_suppressed") is True:
            continue
        license_id = str(row.get("license_id") or "")
        if license_id not in _ALLOWED_OCCURRENCE_LICENSES:
            continue
        match_method = str(row.get("match_method") or "")
        if match_method not in _ALLOWED_MATCH_METHODS:
            continue
        latitude, longitude = row.get("latitude"), row.get("longitude")
        if not isinstance(latitude, (int, float)) or not isinstance(longitude, (int, float)):
            continue
        lon, lat = float(longitude), float(latitude)
        if not (math.isfinite(lon) and math.isfinite(lat)):
            continue
        if not (west <= lon <= east and south <= lat <= north):
            continue
        if any(
            math.hypot(
                (lon - prev_lon) * math.cos(math.radians(lat)) * 111_320.0,
                (lat - prev_lat) * 110_540.0,
            )
            < min_spacing_m
            for prev_lon, prev_lat in coords
        ):
            continue
        coords.append((lon, lat))
        selected.append(row)
        if len(selected) >= max_points:
            break
    return selected


def _fauna_items(
    canonical_id: str,
    occurrences: list[dict[str, Any]],
    grid: Mapping[str, Any],
    *,
    max_points: int = 6,
) -> tuple[list[dict[str, Any]], str | None]:
    predicate = {
        "fauna_pearl_mullet": lambda name: bool(PEARL_MULLET_RE.match(name)),
        "fauna_waterfowl_flamingo": lambda name: bool(FLAMINGO_RE.match(name)),
        "fauna_freshwater_fish": lambda name: bool(FRESHWATER_FISH_RE.match(name)),
        "fauna_wetland_pelican": lambda name: bool(PELICAN_RE.match(name)),
        "fauna_marine_seabird": lambda name: bool(SEABIRD_RE.match(name)),
    }[canonical_id]
    geometry = grid["geometry"]
    if not occurrences:
        return [], "no_gbif_occurrences_artifact_for_lake"
    chosen = _select_occurrences(
        occurrences, predicate, grid, max_points=max_points, min_spacing_m=400.0
    )
    if not chosen:
        return [], "no_matching_georeferenced_occurrence"
    items: list[dict[str, Any]] = []
    elevation = _grid_array(grid, "elevation_m")
    slope = _grid_array(grid, "slope_deg")
    aspect = _grid_array(grid, "aspect_deg")
    shore = _grid_array(grid, "shore_dist_m")
    depth = _grid_array(grid, "depth_m")
    cover = _grid_array(grid, "worldcover_class")
    heights, widths = elevation.shape
    water = _grid_array(grid, "water_mask").astype(bool)
    fish_guild = canonical_id in {"fauna_pearl_mullet", "fauna_freshwater_fish"}
    for row in chosen:
        lon = float(row["longitude"])
        lat = float(row["latitude"])
        x, y = geometry.grid_at(lon, lat)
        r = min(heights - 1, max(0, int(round(y))))
        c = min(widths - 1, max(0, int(round(x))))
        if fish_guild and not bool(water[r, c]):
            # Fish evidence whose occurrence falls on a land cell (e.g. coarse-grid
            # shore buffer) is not drawn on land; waterfowl may remain on shore.
            continue
        cover_code = int(cover[r, c])
        occurrence_id = str(row.get("occurrence_id") or "")
        evidence_id = f"gbif:{occurrence_id}"
        items.append(
            {
                "canonical_id": canonical_id,
                "guild": "fauna_evidence_gated",
                "entity_type": "georeferenced_occurrence",
                "x": round(float(x), 3),
                "y": round(float(y), 3),
                "lon": round(lon, 6),
                "lat": round(lat, 6),
                "elevation_m": round(float(elevation[r, c]), 2),
                "slope_deg": round(float(slope[r, c]), 2),
                "aspect": round(float(aspect[r, c]), 2),
                "worldcover_class": cover_code,
                "worldcover_label": _WORLDCOVER_LABELS.get(cover_code, f"class_{cover_code}"),
                "ecoregion": str(grid.get("ecoregion", "unknown")),
                "shore_dist_m": round(float(shore[r, c]), 2),
                "depth_m": round(float(depth[r, c]), 2),
                "evidence_gate": {
                    "passed": True,
                    "status": "evidence_backed_occurrence",
                    "evidence_type": "gbif_occurrence",
                    "rule": "georeferenced CC0/CC-BY GBIF occurrence, present, unsuppressed, spatial gate passed",
                    "scientific_name": str(row.get("scientific_name") or ""),
                    "taxon_id": str(row.get("taxon_id") or ""),
                    "occurrence_id": occurrence_id,
                    "match_method": str(row.get("match_method") or ""),
                    "license_id": str(row.get("license_id") or ""),
                    "source_record_url": str(row.get("source_record_url") or ""),
                    "evidence_ids": [evidence_id],
                },
                "provenance_ids": [
                    "prov:gbif",
                    "prov:osm",
                    "prov:dem",
                    "prov:worldcover",
                    "prov:bathymetry",
                ],
            }
        )
    if not items:
        return [], "no_water_cell_occurrence"
    return items, None


def place_entities(
    grid: Mapping[str, Any],
    evidence: Mapping[str, Any],
    *,
    lake_id: int,
    max_points: int = _DEFAULT_MAX_MARKERS,
    archetype: str = "lake",
) -> dict[str, Any]:
    """Place archetype-applicable canonical entities and report evidence gaps."""
    if not isinstance(lake_id, int) or isinstance(lake_id, bool) or lake_id <= 0:
        raise ValueError("lake_id must be a positive integer")
    if archetype not in ARCHETYPES:
        raise ValueError(f"unsupported archetype: {archetype}")
    # Legacy lake bundles keep the 17-piece contract; new multi-archetype
    # bundles use the full Entity Workshop v2 (26-piece) contract.
    registry = LEGACY_CANONICAL_IDS if archetype == "lake" else ALL_CANONICAL_IDS
    occurrences = list(evidence.get("occurrences") or [])
    items: list[dict[str, Any]] = []
    contract: dict[str, dict[str, Any]] = {}
    gaps: list[dict[str, Any]] = []
    fauna_rules = {
        "fauna_pearl_mullet": "georeferenced occurrence scientific_name=Alburnus tarichi",
        "fauna_waterfowl_flamingo": "georeferenced occurrence scientific_name=Phoenicopterus roseus/ruber",
        "fauna_freshwater_fish": "georeferenced occurrence of a freshwater fish taxon (not pearl mullet)",
        "fauna_wetland_pelican": "georeferenced occurrence scientific_name=Pelecanus crispus",
        "fauna_marine_seabird": "georeferenced occurrence of a seabird taxon (Larus/Chroicocephalus/Sterna/Phalacrocorax)",
    }
    for canonical_id in registry:
        guild = CANONICAL_GUILDS[canonical_id]
        if archetype not in ENTITY_ARCHETYPE_TAGS[canonical_id]:
            contract[canonical_id] = {
                "guild": guild,
                "placed_count": 0,
                "status": "archetype_excluded",
                "evidence_gate": f"archetype_tags excludes {archetype}",
                "evidence_gap": "archetype_not_applicable",
            }
            continue
        if canonical_id in FAUNA_IDS:
            fauna_items, gap_reason = _fauna_items(canonical_id, occurrences, grid, max_points=6)
            items.extend(fauna_items)
            placed = len(fauna_items)
            rule = fauna_rules[canonical_id]
            if placed == 0:
                gaps.append(
                    {
                        "canonical_id": canonical_id,
                        "guild": guild,
                        "status": "zero_markers",
                        "reason": gap_reason or "no_matching_georeferenced_occurrence",
                        "rule": rule,
                        "available_occurrence_rows": len(occurrences),
                    }
                )
            contract[canonical_id] = {
                "guild": guild,
                "placed_count": placed,
                "status": "placed" if placed else "zero_markers",
                "evidence_gate": rule,
                "evidence_gap": gap_reason if placed == 0 else None,
            }
            continue
        suit = suitability_for(canonical_id, grid, evidence)
        if suit.gap_reason is not None:
            gaps.append(
                {
                    "canonical_id": canonical_id,
                    "guild": guild,
                    "status": "zero_markers",
                    "reason": suit.gap_reason,
                    "rule": suit.rule,
                    "requirements": suit.requirements,
                }
            )
            contract[canonical_id] = {
                "guild": guild,
                "placed_count": 0,
                "status": "zero_markers",
                "evidence_gate": suit.rule,
                "evidence_gap": suit.gap_reason,
            }
            continue
        cap = 3 if canonical_id == "struct_dam_crest" else max_points
        points = bridson_poisson_points(
            suit.mask,
            suit.score,
            min_radius=_BASE_RADIUS_CELLS,
            max_points=cap,
            seed=_seed_for(lake_id, canonical_id),
        )
        if not points:
            gaps.append(
                {
                    "canonical_id": canonical_id,
                    "guild": guild,
                    "status": "zero_markers",
                    "reason": "bridson_placement_empty",
                    "rule": suit.rule,
                    "requirements": suit.requirements,
                }
            )
            contract[canonical_id] = {
                "guild": guild,
                "placed_count": 0,
                "status": "zero_markers",
                "evidence_gate": suit.rule,
                "evidence_gap": "bridson_placement_empty",
            }
            continue
        placed_items = [_marker_item(canonical_id, x, y, grid, suit) for x, y, _radius in points]
        placed_items.sort(key=lambda item: (item["y"], item["x"]))
        items.extend(placed_items)
        contract[canonical_id] = {
            "guild": guild,
            "placed_count": len(placed_items),
            "status": "placed",
            "evidence_gate": suit.rule,
            "evidence_gap": None,
        }
    items.sort(key=lambda item: (registry.index(item["canonical_id"]), item["y"], item["x"]))
    guild_counts: dict[str, dict[str, int]] = {}
    for canonical_id, meta in contract.items():
        guild_counts.setdefault(meta["guild"], {})[canonical_id] = int(meta["placed_count"])
    return {
        "placement": "density_adaptive_bridson_poisson_disk_v1",
        "archetype": archetype,
        "registry": list(registry),
        "items": items,
        "contract": contract,
        "guild_counts": guild_counts,
        "evidence_gaps": gaps,
    }


__all__ = [
    "ALL_CANONICAL_IDS",
    "AQUATIC_IDS",
    "ARCHETYPES",
    "CANONICAL_GUILDS",
    "ENTITY_ARCHETYPE_TAGS",
    "EVIDENCE_REQUIRED_IDS",
    "FAUNA_IDS",
    "FLORA_IDS",
    "GEOLOGY_IDS",
    "LEGACY_CANONICAL_IDS",
    "NEW_CANONICAL_IDS",
    "STRUCTURE_IDS",
    "Suitability",
    "bridson_poisson_points",
    "place_entities",
    "suitability_for",
]
