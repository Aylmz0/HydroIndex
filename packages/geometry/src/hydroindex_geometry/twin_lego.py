"""Deterministic Lego Digital Twin recipe builder.

Pure functions only: no database, filesystem, network, randomness or clock
access. Every water body is composed from shared modular Workshop pieces across
six guilds using metadata and evidenced bundle entities; no bespoke per-lake
art exists. The emitted recipe is compact and strictly parsed at the web-ui
boundary (`twinSchema.ts`), where the pure assembler expands it into bounded
placements for the selected season and temporal state.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from hydroindex_geometry.twin_model import canonical_json_bytes

LEGO_RECIPE_SCHEMA = "hydroindex-lego-recipe/1"
LEGO_GUILDS = (
    "flora_shore",
    "geology_landform",
    "aquatic_benthic",
    "fauna_underwater",
    "fauna_birds_riparian",
    "climate_atmosphere",
)
CLIMATE_TINTS = ("temperate", "arid", "alpine", "maritime", "humid", "riparian", "saline")
CLIMATE_LEVELS = ("low", "moderate", "high")
MAX_TRAITS = 24
MAX_EVIDENCED_IDS = 26

# Closed vocabulary mapping of canonical Workshop entity IDs into the six Lego
# guilds. The Workshop v2 guilds (`flora`, `geology_shore`, `aquatic_benthic`,
# `structure`, `fauna_evidence_gated`) remain untouched; this mapping is the
# presentation composition layer for the Lego diorama.
_ENTITY_TO_LEGO_GUILD: dict[str, str] = {
    "flora_pinus_nigra": "flora_shore",
    "flora_cedrus_libani": "flora_shore",
    "flora_steppe_shrub": "flora_shore",
    "flora_riparian_willow": "flora_shore",
    "flora_reedbed": "flora_shore",
    "flora_halophyte": "flora_shore",
    "flora_riparian_gallery": "flora_shore",
    "geo_volcanic_basalt": "geology_landform",
    "geo_karst_limestone": "geology_landform",
    "geo_hydromagnesite_shelf": "geology_landform",
    "geo_microbialite_tower": "geology_landform",
    "geo_salt_crust": "geology_landform",
    "geo_canyon_wall": "geology_landform",
    "geo_alluvial_bar": "geology_landform",
    "geo_coastal_cliff": "geology_landform",
    "struct_dam_crest": "geology_landform",
    "aqua_macrophyte": "aquatic_benthic",
    "aqua_littoral_cobble": "aquatic_benthic",
    "aqua_pelagic_shimmer": "aquatic_benthic",
    "aqua_seagrass_posidonia": "aquatic_benthic",
    "flora_water_lily": "aquatic_benthic",
    "fauna_pearl_mullet": "fauna_underwater",
    "fauna_freshwater_fish": "fauna_underwater",
    "fauna_waterfowl_flamingo": "fauna_birds_riparian",
    "fauna_wetland_pelican": "fauna_birds_riparian",
    "fauna_marine_seabird": "fauna_birds_riparian",
}

# Closed generic ambient context pieces. These are visual/shared primitives,
# never taxon observations; UI labels them explicitly as un-evidenced context.
AMBIENT_PIECES: dict[str, tuple[str, ...]] = {
    "flora_shore": ("ambient_shrub", "ambient_grass_tussock"),
    "geology_landform": ("ambient_shore_stone", "ambient_terrace_scree"),
    "aquatic_benthic": ("ambient_benthic_patch", "ambient_littoral_pebble"),
    "fauna_underwater": ("ambient_underwater_drift", "ambient_fish_silhouette"),
    "fauna_birds_riparian": ("ambient_bird_glide", "ambient_bird_wade"),
    "climate_atmosphere": ("ambient_sky_tint", "ambient_haze", "ambient_evaporation"),
}
AMBIENT_SNOW_PIECE = "ambient_snow_ice_rim"

_TRAIT_KEYWORDS = (
    "volcanic",
    "karst",
    "saline",
    "soda",
    "alluvial",
    "coastal",
    "montane",
    "alpine",
    "high_altitude",
    "canyon",
    "crater",
    "evaporite",
    "glacial",
    "tectonic",
    "delta",
    "wetland",
    "reservoir",
    "river",
    "marine",
    "shelf",
)


def _setting_traits(bundle: Mapping[str, Any]) -> list[str]:
    meta = bundle.get("meta") if isinstance(bundle.get("meta"), Mapping) else {}
    profile = meta.get("lake_profile") if isinstance(meta.get("lake_profile"), Mapping) else {}
    setting = profile.get("setting") if isinstance(profile.get("setting"), Mapping) else {}
    text = " ".join(
        str(value or "")
        for value in (
            profile.get("geomorphic_setting"),
            profile.get("ecoregion"),
            meta.get("archetype_profile", {}).get("section_metadata", {}).get("name_tr")
            if isinstance(meta.get("archetype_profile"), Mapping)
            and isinstance(meta.get("archetype_profile", {}).get("section_metadata"), Mapping)
            else "",
        )
    ).lower()
    traits: set[str] = set()
    for key, value in setting.items():
        if value is True and isinstance(key, str):
            token = key.strip().lower()
            if token and len(token) <= 32 and token.replace("_", "").isalnum():
                traits.add(token)
    for keyword in _TRAIT_KEYWORDS:
        if keyword in text:
            traits.add(keyword)
    archetype = str(bundle.get("archetype") or "lake")
    if archetype in {"reservoir", "river", "wetland", "sea"}:
        traits.add(archetype)
    return sorted(traits)[:MAX_TRAITS]


def _derive_climate(bundle: Mapping[str, Any], traits: list[str]) -> dict[str, Any]:
    meta = bundle.get("meta") if isinstance(bundle.get("meta"), Mapping) else {}
    chem = (
        meta.get("chemistry_summary") if isinstance(meta.get("chemistry_summary"), Mapping) else {}
    )
    terrain = bundle.get("terrain") if isinstance(bundle.get("terrain"), Mapping) else {}
    worldcover = bundle.get("worldcover") if isinstance(bundle.get("worldcover"), Mapping) else {}
    archetype = str(bundle.get("archetype") or "lake")
    elevation_max = terrain.get("elevation_max_m")
    elevation_max_f = float(elevation_max) if isinstance(elevation_max, int | float) else 0.0
    labels = worldcover.get("labels") if isinstance(worldcover.get("labels"), list) else []
    classes = worldcover.get("classes") if isinstance(worldcover.get("classes"), list) else []
    has_snow_class = 70 in classes or any(str(label) == "snow_ice" for label in labels)
    trait_set = set(traits)
    high_salinity = chem.get("high_salinity") is True
    ph_max = chem.get("ph_max") if isinstance(chem.get("ph_max"), int | float) else None

    saline_traits = bool(trait_set & {"saline", "soda", "evaporite"})
    if archetype == "sea":
        tint = "maritime"
    elif high_salinity or (ph_max is not None and ph_max >= 9.5) or saline_traits:
        tint = "saline" if saline_traits else "arid"
    elif elevation_max_f >= 2000 or trait_set & {"alpine", "high_altitude", "montane", "glacial"}:
        tint = "alpine"
    elif archetype == "wetland" or "wetland" in trait_set:
        tint = "humid"
    elif archetype == "river":
        tint = "riparian"
    else:
        tint = "temperate"
    if tint not in CLIMATE_TINTS:
        tint = "temperate"

    if archetype in {"sea", "wetland"} or tint == "humid":
        haze = "high"
    elif archetype == "river":
        haze = "moderate"
    elif tint in {"alpine", "arid", "saline"}:
        haze = "low"
    else:
        haze = "moderate"

    if high_salinity or tint in {"saline", "arid"}:
        evaporation = "high"
    elif tint in {"alpine", "maritime"}:
        evaporation = "low"
    else:
        evaporation = "moderate"

    snow_ice_rim = bool(
        elevation_max_f >= 2400
        or has_snow_class
        or trait_set & {"alpine", "high_altitude", "glacial"}
    )
    return {
        "tint": tint,
        "haze": haze,
        "evaporation": evaporation,
        "snow_ice_rim": snow_ice_rim,
    }


def _derive_recipe_seed(
    bundle: Mapping[str, Any], traits: list[str], climate: dict[str, Any]
) -> str:
    meta = bundle.get("meta") if isinstance(bundle.get("meta"), Mapping) else {}
    chem = (
        meta.get("chemistry_summary") if isinstance(meta.get("chemistry_summary"), Mapping) else {}
    )
    terrain = bundle.get("terrain") if isinstance(bundle.get("terrain"), Mapping) else {}
    worldcover = bundle.get("worldcover") if isinstance(bundle.get("worldcover"), Mapping) else {}
    items = (
        bundle.get("entities", {}).get("items")
        if isinstance(bundle.get("entities"), Mapping)
        else []
    )
    ids = sorted(
        {
            str(item.get("canonical_id") or "")
            for item in (items or [])
            if isinstance(item, Mapping) and str(item.get("canonical_id") or "")
        }
    )
    payload = {
        "schema": LEGO_RECIPE_SCHEMA,
        "water_body_id": int(bundle.get("water_body_id") or 0),
        "archetype": str(bundle.get("archetype") or "lake"),
        "traits": traits,
        "climate": climate,
        "evidenced": ids,
        "elevation_range": [
            terrain.get("elevation_min_m"),
            terrain.get("elevation_max_m"),
        ],
        "worldcover_classes": sorted(
            int(value) for value in (worldcover.get("classes") or []) if isinstance(value, int)
        ),
        "ph_max": chem.get("ph_max"),
        "high_salinity": bool(chem.get("high_salinity")),
    }
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


def _ambient_pieces(climate: Mapping[str, Any]) -> dict[str, list[str]]:
    ambient: dict[str, list[str]] = {}
    for guild in LEGO_GUILDS:
        pieces = list(AMBIENT_PIECES[guild])
        if guild == "climate_atmosphere" and climate.get("snow_ice_rim") is True:
            pieces.append(AMBIENT_SNOW_PIECE)
        ambient[guild] = pieces
    return ambient


def build_lego_recipe(bundle: Mapping[str, Any]) -> dict[str, Any]:
    """Build the deterministic per-body Lego recipe from one bundle.

    Args:
        bundle: Finalized LakeTwinBundle mapping.

    Returns:
        Compact recipe dictionary (`hydroindex-lego-recipe/1`).
    """
    archetype = str(bundle.get("archetype") or "lake")
    traits = _setting_traits(bundle)
    climate = _derive_climate(bundle, traits)
    evidenced: dict[str, list[str]] = {guild: [] for guild in LEGO_GUILDS}
    entities = bundle.get("entities") if isinstance(bundle.get("entities"), Mapping) else {}
    items = entities.get("items") if isinstance(entities.get("items"), list) else []
    seen: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        canonical = str(item.get("canonical_id") or "")
        guild = _ENTITY_TO_LEGO_GUILD.get(canonical)
        if guild is None:
            continue
        gate = item.get("evidence_gate")
        if isinstance(gate, Mapping) and gate.get("passed") is not True:
            continue
        key = (guild, canonical)
        if key in seen:
            continue
        seen.add(key)
        evidenced[guild].append(canonical)
    for guild in LEGO_GUILDS:
        evidenced[guild] = sorted(evidenced[guild])[:MAX_EVIDENCED_IDS]
    recipe = {
        "schema": LEGO_RECIPE_SCHEMA,
        "seed": _derive_recipe_seed(bundle, traits, climate),
        "archetype": archetype,
        "guilds": list(LEGO_GUILDS),
        "climate": climate,
        "traits": traits,
        "evidenced": evidenced,
        "ambient": _ambient_pieces(climate),
    }
    return recipe


__all__ = [
    "AMBIENT_PIECES",
    "CLIMATE_LEVELS",
    "CLIMATE_TINTS",
    "LEGO_GUILDS",
    "LEGO_RECIPE_SCHEMA",
    "build_lego_recipe",
]
