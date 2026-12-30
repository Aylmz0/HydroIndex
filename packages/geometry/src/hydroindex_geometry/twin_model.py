"""Deterministic LakeTwinBundle v1 schema, checksum and validation gates.

The bundle is the compact, offline artifact shared by the CLI exporter, the
read-only FastAPI endpoint and the static web-ui export. Everything here is
pure: no network, database, raster or filesystem access.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import re
import struct
from collections.abc import Mapping
from typing import Any

SCHEMA_VERSION = "lake-twin-bundle/1"
BUNDLE_TYPE = "LakeTwinBundle"
BUILDER_NAME = "hydroindex-twin-build"
BUILDER_VERSION = "1.0"

PROVENANCE_KINDS = frozenset(
    {"observation", "geospatial_measured", "geospatial_modeled", "simulated"}
)
REQUIRED_PROVENANCE_LAYERS = frozenset({"shoreline", "terrain", "worldcover", "bathymetry"})
BATHYMETRY_STATUSES = frozenset(
    {
        "globathy_matched",
        "marine_bathymetry_matched",
        "modeled_fallback",
        "no_bathymetry",
    }
)
ARCHETYPES = frozenset({"lake", "reservoir", "wetland", "river", "sea"})
REPRESENTATION_MODES: dict[str, str] = {
    "lake": "full_basin",
    "reservoir": "full_basin",
    "wetland": "delta_wetland_mosaic",
    "river": "river_corridor_reach",
    "sea": "marine_shelf_section",
}
REPRESENTATION_LABELS_TR: dict[str, str] = {
    "full_basin": "Tam çanak",
    "delta_wetland_mosaic": "Delta mozaiği",
    "river_corridor_reach": "Temsili vadi kesiti",
    "marine_shelf_section": "Temsili kıyı şelfi kesiti",
}
SHORELINE_SOURCES = frozenset({"osm", "hydrolakes", "worldcover"})
DEPTH_DIVERGENCE_THRESHOLD = 2.0
DEPTH_DIVERGENCE_DIRECTIONS = frozenset({"overestimate", "underestimate", "aligned"})
WORLDCOVER_LABELS: dict[int, str] = {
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
MAX_GRID_DIM = 128
CANONICAL_ENTITY_IDS_V1 = (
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
CANONICAL_ENTITY_IDS_V2 = CANONICAL_ENTITY_IDS_V1 + (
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
CANONICAL_ENTITY_IDS = CANONICAL_ENTITY_IDS_V2
EVIDENCE_REQUIRED_ENTITY_IDS = frozenset(
    {
        "fauna_pearl_mullet",
        "fauna_waterfowl_flamingo",
        "fauna_freshwater_fish",
        "aqua_seagrass_posidonia",
        "fauna_wetland_pelican",
        "fauna_marine_seabird",
    }
)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def canonical_json_bytes(payload: Any) -> bytes:
    """Serialize JSON deterministically with stable key order and no NaN."""
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def bundle_checksum(bundle: Mapping[str, Any]) -> str:
    """Return SHA-256 over every bundle field except the top-level checksum."""
    body = {key: value for key, value in bundle.items() if key != "checksum"}
    return hashlib.sha256(canonical_json_bytes(body)).hexdigest()


def finalize_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """Attach the deterministic bundle checksum to a bundle dictionary."""
    finalized = dict(bundle)
    finalized.pop("checksum", None)
    finalized["checksum"] = {
        "algorithm": "sha256",
        "covers": "all-top-level-fields-except-checksum",
        "value": bundle_checksum(finalized),
    }
    return finalized


def encode_bundle(bundle: Mapping[str, Any]) -> bytes:
    """Validate and encode a bundle to canonical minified JSON bytes."""
    issues = validate_twin_bundle(bundle)
    if issues:
        raise ValueError("invalid LakeTwinBundle: " + "; ".join(issues))
    return canonical_json_bytes(bundle)


def decode_bundle(raw: bytes) -> dict[str, Any]:
    """Decode canonical bundle bytes and enforce every validation gate."""
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"LakeTwinBundle is not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("LakeTwinBundle root must be a JSON object")
    issues = validate_twin_bundle(payload)
    if issues:
        raise ValueError("invalid LakeTwinBundle: " + "; ".join(issues))
    return payload


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_nonblank_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_b64_png(
    data_url: object, width: object, height: object, issues: list[str], path: str
) -> None:
    if not isinstance(data_url, str) or not data_url:
        issues.append(f"{path}: missing base64 png data")
        return
    try:
        raw = base64.b64decode(data_url, validate=True)
    except binascii.Error, ValueError:
        issues.append(f"{path}: invalid base64")
        return
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or len(raw) < 33:
        issues.append(f"{path}: not a PNG payload")
        return
    png_width = int.from_bytes(raw[16:20], "big")
    png_height = int.from_bytes(raw[20:24], "big")
    if png_width != width or png_height != height:
        issues.append(f"{path}: PNG dimensions {png_width}x{png_height} do not match grid")


def _check_grid_meta(section: Mapping[str, Any], path: str, issues: list[str]) -> None:
    width, height = section.get("width"), section.get("height")
    if not isinstance(width, int) or not 1 <= width <= MAX_GRID_DIM:
        issues.append(f"{path}: invalid width")
    if not isinstance(height, int) or not 1 <= height <= MAX_GRID_DIM:
        issues.append(f"{path}: invalid height")
    scale = section.get("scale")
    if not isinstance(scale, Mapping):
        issues.append(f"{path}: missing scale")
    else:
        offset = scale.get("min_m")
        step = scale.get("step_m")
        if not _is_number(offset):
            issues.append(f"{path}: invalid scale.min_m")
        if not _is_number(step) or step <= 0:
            issues.append(f"{path}: invalid scale.step_m")
    _check_b64_png(section.get("data_b64"), width, height, issues, path)


def validate_twin_bundle(bundle: Mapping[str, Any]) -> tuple[str, ...]:
    """Return all schema/provenance/checksum issues for a bundle (empty = valid)."""
    issues: list[str] = []
    if not isinstance(bundle, Mapping):
        return ("root must be an object",)
    if bundle.get("schema_version") != SCHEMA_VERSION:
        issues.append(f"schema_version must be {SCHEMA_VERSION}")
    if bundle.get("bundle_type") != BUNDLE_TYPE:
        issues.append("bundle_type must be LakeTwinBundle")
    body_id = bundle.get("water_body_id")
    if not isinstance(body_id, int) or isinstance(body_id, bool) or body_id <= 0:
        issues.append("water_body_id must be a positive integer")
    if not _is_nonblank_text(bundle.get("name")):
        issues.append("name is required")

    archetype = bundle.get("archetype", "lake")
    if archetype not in ARCHETYPES:
        issues.append(f"archetype must be one of {sorted(ARCHETYPES)}")
    representation_mode = bundle.get("representation_mode", "full_basin")
    expected_mode = REPRESENTATION_MODES.get(str(archetype))
    if expected_mode is None or representation_mode != expected_mode:
        issues.append(f"representation_mode must be {expected_mode!r} for archetype {archetype!r}")
    label = bundle.get(
        "representation_label_tr", REPRESENTATION_LABELS_TR.get(str(representation_mode))
    )
    if label != REPRESENTATION_LABELS_TR.get(str(representation_mode)):
        issues.append("representation_label_tr does not match representation_mode")
    if archetype != "lake":
        section = bundle.get("section_metadata")
        if not isinstance(section, Mapping):
            issues.append("section_metadata is required for non-lake archetypes")
        else:
            if not any(
                _is_nonblank_text(section.get(key))
                for key in ("name_tr", "reach_name_tr", "section_name_tr")
            ):
                issues.append("section_metadata requires a non-blank Turkish name")
            sbbox = section.get("bbox")
            if (
                not isinstance(sbbox, list)
                or len(sbbox) != 4
                or not all(_is_number(value) for value in sbbox)
                or not (-180 <= sbbox[0] < sbbox[2] <= 180 and -90 <= sbbox[1] < sbbox[3] <= 90)
            ):
                issues.append("section_metadata.bbox must be four valid bounds")
            if not _is_number(section.get("span_km")) or float(section["span_km"]) <= 0:
                issues.append("section_metadata.span_km must be positive")
            declaration = section.get("declaration_tr")
            if representation_mode == "river_corridor_reach":
                if "Temsili vadi kesiti" not in str(declaration):
                    issues.append(
                        "section_metadata.declaration_tr must declare Temsili vadi kesiti"
                    )
            elif representation_mode == "marine_shelf_section":
                if "Temsili kıyı şelfi kesiti" not in str(declaration):
                    issues.append(
                        "section_metadata.declaration_tr must declare Temsili kıyı şelfi kesiti"
                    )
            elif not _is_nonblank_text(declaration):
                issues.append("section_metadata.declaration_tr is required")

    center = bundle.get("center")
    if not isinstance(center, Mapping):
        issues.append("center object is required")
    else:
        lon, lat = center.get("lon"), center.get("lat")
        if not (_is_number(lon) and -180 <= lon <= 180):
            issues.append("center.lon invalid")
        if not (_is_number(lat) and -90 <= lat <= 90):
            issues.append("center.lat invalid")
    bbox = bundle.get("bbox")
    if not isinstance(bbox, list) or len(bbox) != 4 or not all(_is_number(value) for value in bbox):
        issues.append("bbox must be four finite numbers")
    else:
        west, south, east, north = bbox
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            issues.append("bbox bounds invalid")

    grid = bundle.get("grid")
    grid_width = grid.get("width") if isinstance(grid, Mapping) else None
    grid_height = grid.get("height") if isinstance(grid, Mapping) else None
    if not isinstance(grid_width, int) or not 1 <= grid_width <= MAX_GRID_DIM:
        issues.append(f"grid.width must be 1..{MAX_GRID_DIM}")
    if not isinstance(grid_height, int) or not 1 <= grid_height <= MAX_GRID_DIM:
        issues.append(f"grid.height must be 1..{MAX_GRID_DIM}")

    # Flat source list retained for issue #82/hash provenance and entity refs.
    sources = bundle.get("provenance_sources")
    provenance_ids: set[str] = set()
    source_layers: set[str] = set()
    if not isinstance(sources, list) or not sources:
        issues.append("provenance_sources list is required")
    else:
        for idx, entry in enumerate(sources):
            path = f"provenance_sources[{idx}]"
            if not isinstance(entry, Mapping):
                issues.append(f"{path}: must be an object")
                continue
            pid = entry.get("id")
            if not _is_nonblank_text(pid) or pid in provenance_ids:
                issues.append(f"{path}: missing or duplicate id")
            else:
                provenance_ids.add(pid)
            kind = entry.get("kind")
            layer = entry.get("layer")
            if kind not in PROVENANCE_KINDS:
                issues.append(f"{path}: invalid kind")
            if not _is_nonblank_text(layer):
                issues.append(f"{path}: missing layer")
            else:
                source_layers.add(str(layer))
            for field in ("dataset", "license", "source_url", "retrieved_at"):
                if not _is_nonblank_text(entry.get(field)):
                    issues.append(f"{path}: missing {field}")
            sha = entry.get("sha256")
            if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
                issues.append(f"{path}: invalid sha256")
            resolution = entry.get("resolution_m")
            if resolution is not None and (not _is_number(resolution) or resolution <= 0):
                issues.append(f"{path}: invalid resolution_m")
    for layer in sorted(REQUIRED_PROVENANCE_LAYERS):
        if layer not in source_layers:
            issues.append(f"provenance_sources missing layer: {layer}")

    # ADR-shaped four-category provenance object.
    provenance = bundle.get("provenance")
    if not isinstance(provenance, Mapping):
        issues.append("provenance must be the four-category object")
    else:
        if set(provenance) != set(PROVENANCE_KINDS):
            issues.append(
                "provenance must contain exactly observation/geospatial_measured/"
                "geospatial_modeled/simulated categories"
            )
        for category in PROVENANCE_KINDS:
            if not isinstance(provenance.get(category), list):
                issues.append(f"provenance.{category} must be a list")
        observations = provenance.get("observation")
        if isinstance(observations, list):
            if not observations:
                issues.append("provenance.observation must contain paper evidence rows")
            seen_obs: set[str] = set()
            for idx, record in enumerate(observations):
                path = f"provenance.observation[{idx}]"
                if not isinstance(record, Mapping):
                    issues.append(f"{path}: must be an object")
                    continue
                pid = record.get("provenance_id")
                if not _is_nonblank_text(pid) or pid in seen_obs:
                    issues.append(f"{path}: missing or duplicate provenance_id")
                else:
                    seen_obs.add(str(pid))
                if record.get("category") != "observation":
                    issues.append(f"{path}: category must be observation")
                paper_id = record.get("paper_id")
                if not (
                    (isinstance(paper_id, int) and not isinstance(paper_id, bool) and paper_id > 0)
                    or _is_nonblank_text(paper_id)
                ):
                    issues.append(f"{path}: mandatory paper_id missing")
                page_no = record.get("page_no")
                if not isinstance(page_no, int) or isinstance(page_no, bool) or page_no <= 0:
                    issues.append(f"{path}: mandatory page_no missing/invalid")
                if not _is_nonblank_text(record.get("quote_span")):
                    issues.append(f"{path}: mandatory quote_span missing")
                if not _is_nonblank_text(record.get("extraction_method")):
                    issues.append(f"{path}: mandatory extraction_method missing")
        measured = provenance.get("geospatial_measured")
        if isinstance(measured, list):
            if not measured:
                issues.append("provenance.geospatial_measured must not be empty")
            measured_layers: set[str] = set()
            seen_cat: set[str] = set()
            for idx, entry in enumerate(measured):
                path = f"provenance.geospatial_measured[{idx}]"
                if not isinstance(entry, Mapping):
                    issues.append(f"{path}: must be an object")
                    continue
                pid = entry.get("provenance_id")
                if not _is_nonblank_text(pid) or pid in seen_cat:
                    issues.append(f"{path}: missing or duplicate provenance_id")
                else:
                    seen_cat.add(str(pid))
                if entry.get("category") != "geospatial_measured":
                    issues.append(f"{path}: category mismatch")
                if not _is_nonblank_text(entry.get("layer")):
                    issues.append(f"{path}: missing layer")
                else:
                    measured_layers.add(str(entry["layer"]))
                for field in ("dataset", "license", "source_url", "retrieved_at"):
                    if not _is_nonblank_text(entry.get(field)):
                        issues.append(f"{path}: missing {field}")
                sha = entry.get("source_sha256")
                if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
                    issues.append(f"{path}: invalid source_sha256")
            for layer in ("shoreline", "terrain", "worldcover"):
                if layer not in measured_layers:
                    issues.append(f"provenance.geospatial_measured missing layer: {layer}")
        modeled = provenance.get("geospatial_modeled")
        if isinstance(modeled, list):
            if not modeled:
                issues.append("provenance.geospatial_modeled must not be empty")
            seen_modeled: set[str] = set()
            modeled_layers: set[str] = set()
            for idx, entry in enumerate(modeled):
                path = f"provenance.geospatial_modeled[{idx}]"
                if not isinstance(entry, Mapping):
                    issues.append(f"{path}: must be an object")
                    continue
                pid = entry.get("provenance_id")
                if not _is_nonblank_text(pid) or pid in seen_modeled:
                    issues.append(f"{path}: missing or duplicate provenance_id")
                else:
                    seen_modeled.add(str(pid))
                if entry.get("category") != "geospatial_modeled":
                    issues.append(f"{path}: category mismatch")
                if not _is_nonblank_text(entry.get("layer")):
                    issues.append(f"{path}: missing layer")
                else:
                    modeled_layers.add(str(entry["layer"]))
                for field in ("dataset", "license", "source_url", "retrieved_at"):
                    if not _is_nonblank_text(entry.get(field)):
                        issues.append(f"{path}: missing {field}")
                sha = entry.get("source_sha256")
                if not isinstance(sha, str) or not _SHA256.fullmatch(sha):
                    issues.append(f"{path}: invalid source_sha256")
                if "fallback_flag" in entry and not isinstance(entry["fallback_flag"], bool):
                    issues.append(f"{path}: fallback_flag must be bool")
            if "bathymetry" not in modeled_layers:
                issues.append("provenance.geospatial_modeled missing layer: bathymetry")

    terrain = bundle.get("terrain")
    if not isinstance(terrain, Mapping):
        issues.append("terrain section is required")
    else:
        _check_grid_meta(terrain, "terrain", issues)
        minimum, maximum = terrain.get("elevation_min_m"), terrain.get("elevation_max_m")
        if not (_is_number(minimum) and _is_number(maximum) and minimum <= maximum):
            issues.append("terrain: invalid elevation bounds")
        if terrain.get("kind") != "geospatial_measured":
            issues.append("terrain.kind must be geospatial_measured")

    bathymetry = bundle.get("bathymetry")
    bathy_status = None
    if not isinstance(bathymetry, Mapping):
        issues.append("bathymetry section is required")
    else:
        bathy_status = bathymetry.get("status")
        if bathy_status not in BATHYMETRY_STATUSES:
            issues.append(f"bathymetry.status must be one of {sorted(BATHYMETRY_STATUSES)}")
        if not _is_nonblank_text(bathymetry.get("model")):
            issues.append("bathymetry: model flag required")
        fallback_flag = bathymetry.get("fallback_flag")
        if not isinstance(fallback_flag, bool):
            issues.append("bathymetry.fallback_flag must be bool")
        is_modeled = bathymetry.get("is_modeled")
        if not isinstance(is_modeled, bool):
            issues.append("bathymetry.is_modeled must be bool")
        elif bathy_status == "no_bathymetry" and is_modeled:
            issues.append("bathymetry.no_bathymetry must set is_modeled=false")
        elif bathy_status != "no_bathymetry" and not is_modeled:
            issues.append(f"bathymetry.{bathy_status} must set is_modeled=true")
        if bathy_status == "no_bathymetry":
            if bathymetry.get("data_b64"):
                issues.append("bathymetry.no_bathymetry must not include bathy data_b64")
            if fallback_flag is True:
                issues.append("bathymetry.no_bathymetry must not be flagged modeled fallback")
        else:
            _check_grid_meta(bathymetry, "bathymetry", issues)
            max_depth = bathymetry.get("max_depth_m")
            if not _is_number(max_depth) or max_depth <= 0:
                issues.append("bathymetry: max_depth_m must be positive")
            depth_evidence_status = bathymetry.get("depth_evidence_status")
            no_cited_depth = depth_evidence_status == "no_cited_max_depth_observation"
            evidence = bathymetry.get("max_depth_evidence")
            if no_cited_depth:
                if evidence is not None:
                    issues.append(
                        "bathymetry: no_cited_max_depth_observation must not invent max_depth_evidence"
                    )
            elif not isinstance(evidence, Mapping) or not all(
                evidence.get(key) not in (None, "")
                for key in ("paper_id", "page_no", "quote_span", "extraction_method")
            ):
                issues.append("bathymetry: max_depth_evidence missing paper evidence chain")
            observations = bathymetry.get("depth_observations")
            if observations is None and no_cited_depth:
                observations = []
            if not isinstance(observations, list):
                issues.append("bathymetry: depth_observations must be a list")
            elif not observations and not no_cited_depth:
                issues.append("bathymetry: depth_observations must preserve separate values")
            else:
                for idx, observation in enumerate(observations):
                    if not isinstance(observation, Mapping) or not _is_number(
                        observation.get("value_m")
                    ):
                        issues.append(f"bathymetry.depth_observations[{idx}]: invalid value_m")
                        continue
                    if bathy_status == "modeled_fallback":
                        ev = observation.get("evidence")
                        if not isinstance(ev, Mapping) or not all(
                            ev.get(key) not in (None, "")
                            for key in ("paper_id", "page_no", "quote_span", "extraction_method")
                        ):
                            issues.append(
                                f"bathymetry.depth_observations[{idx}]: missing evidence chain"
                            )
            curves = bathymetry.get("curves")
            if not isinstance(curves, Mapping):
                issues.append("bathymetry: curves missing")
            else:
                for key in ("depth_m", "area_m2", "volume_m3"):
                    values = curves.get(key)
                    if (
                        not isinstance(values, list)
                        or len(values) < 2
                        or not all(_is_number(v) for v in values)
                    ):
                        issues.append(f"bathymetry.curves.{key} invalid")
            if bathy_status == "modeled_fallback":
                if fallback_flag is not True:
                    issues.append("bathymetry.modeled_fallback requires fallback_flag=true")
                if not _is_nonblank_text(bathymetry.get("fallback_reason")):
                    issues.append("bathymetry.modeled_fallback requires fallback_reason")
                hav = bathymetry.get("hav_curve") or bathymetry.get("h_a_v_curve")
                if not isinstance(hav, Mapping) or not all(
                    isinstance(hav.get(key), list) and len(hav[key]) >= 2
                    for key in ("depth_m", "area_frac", "volume_frac")
                ):
                    issues.append("bathymetry.modeled_fallback requires hav_curve/h_a_v_curve")
                modeled_entries = []
                if isinstance(provenance, Mapping) and isinstance(
                    provenance.get("geospatial_modeled"), list
                ):
                    modeled_entries = [
                        entry
                        for entry in provenance["geospatial_modeled"]
                        if isinstance(entry, Mapping) and entry.get("layer") == "bathymetry"
                    ]
                if not any(
                    entry.get("fallback_flag") is True
                    and _is_nonblank_text(entry.get("fallback_reason"))
                    for entry in modeled_entries
                ):
                    issues.append(
                        "provenance.geospatial_modeled bathymetry must carry fallback_flag/reason"
                    )
            if bathy_status in {"globathy_matched", "marine_bathymetry_matched"}:
                if fallback_flag is True:
                    issues.append(f"bathymetry.{bathy_status} must not set fallback_flag=true")
                if not _is_number(max_depth) or max_depth <= 0:
                    issues.append(f"bathymetry.{bathy_status} requires positive max_depth_m")
                if not _is_nonblank_text(bathymetry.get("dataset")):
                    issues.append(f"bathymetry.{bathy_status} requires a dataset name")
            if bathy_status == "globathy_matched":
                if "globathy" not in str(bathymetry.get("dataset")).lower():
                    issues.append("bathymetry.globathy_matched requires GLOBathy dataset")
                if not no_cited_depth:
                    divergence = bathymetry.get("depth_divergence")
                    if not isinstance(divergence, Mapping):
                        issues.append(
                            "bathymetry.globathy_matched requires depth_divergence metadata"
                        )
                    else:
                        flagged = divergence.get("flagged")
                        if not isinstance(flagged, bool):
                            issues.append("bathymetry.depth_divergence.flagged must be bool")
                        threshold = divergence.get("threshold_ratio")
                        if not _is_number(threshold) or threshold != DEPTH_DIVERGENCE_THRESHOLD:
                            issues.append(
                                f"bathymetry.depth_divergence.threshold_ratio must be {DEPTH_DIVERGENCE_THRESHOLD}"
                            )
                        modeled = divergence.get("modeled_max_depth_m")
                        cited = divergence.get("cited_max_depth_m")
                        ratio = divergence.get("ratio")
                        direction = divergence.get("direction")
                        if not _is_number(modeled) or modeled <= 0:
                            issues.append("bathymetry.depth_divergence.modeled_max_depth_m invalid")
                        elif abs(float(modeled) - float(max_depth)) > 0.01:
                            issues.append(
                                "bathymetry.depth_divergence.modeled_max_depth_m must equal max_depth_m"
                            )
                        if not _is_number(cited) or cited <= 0:
                            issues.append("bathymetry.depth_divergence.cited_max_depth_m invalid")
                        else:
                            ev = bathymetry.get("max_depth_evidence")
                            if (
                                isinstance(ev, Mapping)
                                and _is_number(ev.get("value_m"))
                                and abs(float(cited) - float(ev["value_m"])) > 0.01
                            ):
                                issues.append(
                                    "bathymetry.depth_divergence.cited_max_depth_m must equal max_depth_evidence.value_m"
                                )
                        if not _is_number(ratio) or ratio < 1.0:
                            issues.append("bathymetry.depth_divergence.ratio invalid")
                        elif (
                            _is_number(modeled) and _is_number(cited) and modeled > 0 and cited > 0
                        ):
                            expected_ratio = max(
                                float(modeled) / float(cited), float(cited) / float(modeled)
                            )
                            if abs(float(ratio) - expected_ratio) > 0.02:
                                issues.append(
                                    "bathymetry.depth_divergence.ratio does not match modeled/cited depths"
                                )
                            if isinstance(flagged, bool):
                                expected_flag = expected_ratio >= DEPTH_DIVERGENCE_THRESHOLD
                                if flagged is not expected_flag:
                                    issues.append(
                                        "bathymetry.depth_divergence.flagged disagrees with threshold_ratio"
                                    )
                            expected_direction = (
                                "aligned"
                                if abs(float(modeled) - float(cited)) <= 0.01
                                else "overestimate"
                                if float(modeled) > float(cited)
                                else "underestimate"
                            )
                            if direction != expected_direction:
                                issues.append(
                                    f"bathymetry.depth_divergence.direction must be {expected_direction}"
                                )
                        if direction not in DEPTH_DIVERGENCE_DIRECTIONS:
                            issues.append("bathymetry.depth_divergence.direction invalid")
                        cited_obs = divergence.get("cited_observation")
                        if not isinstance(cited_obs, Mapping) or not all(
                            cited_obs.get(key) not in (None, "")
                            for key in ("paper_id", "page_no", "quote_span", "extraction_method")
                        ):
                            issues.append(
                                "bathymetry.depth_divergence.cited_observation requires paper evidence chain"
                            )
                        elif isinstance(bathymetry.get("max_depth_evidence"), Mapping):
                            ev = bathymetry["max_depth_evidence"]
                            for key in ("paper_id", "page_no", "quote_span", "extraction_method"):
                                if cited_obs.get(key) != ev.get(key):
                                    issues.append(
                                        f"bathymetry.depth_divergence.cited_observation.{key} must match max_depth_evidence"
                                    )
                nodata_cells = bathymetry.get("nodata_water_cells")
                valid_cells = bathymetry.get("valid_water_cells")
                if (
                    not isinstance(nodata_cells, int)
                    or isinstance(nodata_cells, bool)
                    or nodata_cells < 0
                ):
                    issues.append(
                        "bathymetry.globathy_matched requires non-negative nodata_water_cells"
                    )
                if (
                    not isinstance(valid_cells, int)
                    or isinstance(valid_cells, bool)
                    or valid_cells <= 0
                ):
                    issues.append("bathymetry.globathy_matched requires positive valid_water_cells")
                if (
                    isinstance(nodata_cells, int)
                    and isinstance(valid_cells, int)
                    and nodata_cells >= valid_cells
                ):
                    issues.append(
                        "bathymetry.nodata_water_cells must be smaller than valid_water_cells"
                    )
                matched_entries = []
                if isinstance(provenance, Mapping) and isinstance(
                    provenance.get("geospatial_modeled"), list
                ):
                    matched_entries = [
                        entry
                        for entry in provenance["geospatial_modeled"]
                        if isinstance(entry, Mapping)
                        and entry.get("layer") == "bathymetry"
                        and "globathy" in str(entry.get("dataset", "")).lower()
                        and entry.get("fallback_flag") is False
                    ]
                if not matched_entries:
                    issues.append(
                        "bathymetry.globathy_matched requires GLOBathy provenance with fallback_flag=false"
                    )
                else:
                    matched_entry = matched_entries[0]
                    if not _is_nonblank_text(matched_entry.get("match_method")):
                        issues.append(
                            "provenance.geospatial_modeled GLOBathy requires match_method"
                        )
                    confidence = matched_entry.get("match_confidence")
                    if not _is_number(confidence) or not 0 <= confidence <= 1:
                        issues.append(
                            "provenance.geospatial_modeled GLOBathy requires match_confidence 0..1"
                        )
                    license_text = str(matched_entry.get("license", ""))
                    if "cc0" not in license_text.lower():
                        issues.append(
                            "provenance.geospatial_modeled GLOBathy requires CC0 raster license"
                        )
            if bathy_status == "marine_bathymetry_matched":
                if not _is_nonblank_text(bathymetry.get("source_license")):
                    issues.append("bathymetry.marine_bathymetry_matched requires source_license")
                if not _is_nonblank_text(bathymetry.get("source_attribution")):
                    issues.append(
                        "bathymetry.marine_bathymetry_matched requires source_attribution"
                    )
                nodata_cells = bathymetry.get("nodata_water_cells")
                valid_cells = bathymetry.get("valid_water_cells")
                if (
                    not isinstance(valid_cells, int)
                    or isinstance(valid_cells, bool)
                    or valid_cells <= 0
                ):
                    issues.append(
                        "bathymetry.marine_bathymetry_matched requires positive valid_water_cells"
                    )
                if (
                    not isinstance(nodata_cells, int)
                    or isinstance(nodata_cells, bool)
                    or nodata_cells < 0
                ):
                    issues.append(
                        "bathymetry.marine_bathymetry_matched requires non-negative nodata_water_cells"
                    )
                elif isinstance(valid_cells, int) and nodata_cells >= valid_cells:
                    issues.append(
                        "bathymetry.nodata_water_cells must be smaller than valid_water_cells"
                    )
                matched_entries = []
                if isinstance(provenance, Mapping) and isinstance(
                    provenance.get("geospatial_modeled"), list
                ):
                    matched_entries = [
                        entry
                        for entry in provenance["geospatial_modeled"]
                        if isinstance(entry, Mapping)
                        and entry.get("layer") == "bathymetry"
                        and entry.get("fallback_flag") is False
                    ]
                if not matched_entries:
                    issues.append(
                        "bathymetry.marine_bathymetry_matched requires non-fallback bathymetry provenance"
                    )
                else:
                    entry = matched_entries[0]
                    dataset_text = str(entry.get("dataset", "")).lower()
                    if not any(token in dataset_text for token in ("emodnet", "etopo", "gebco")):
                        issues.append(
                            "provenance.geospatial_modeled marine bathymetry must name EMODnet/ETOPO/GEBCO"
                        )
                    license_text = str(entry.get("license", "")).lower()
                    if not any(
                        token in license_text for token in ("cc-by", "cc0", "public domain")
                    ):
                        issues.append(
                            "provenance.geospatial_modeled marine bathymetry requires an open license"
                        )
                    if not _is_nonblank_text(entry.get("match_method")):
                        issues.append(
                            "provenance.geospatial_modeled marine bathymetry requires match_method"
                        )
    shoreline = bundle.get("shoreline")
    if not isinstance(shoreline, Mapping):
        issues.append("shoreline section is required")
    else:
        if shoreline.get("kind") != "geospatial_measured":
            issues.append("shoreline.kind must be geospatial_measured")
        if shoreline.get("source") is not None and shoreline.get("source") not in SHORELINE_SOURCES:
            issues.append(f"shoreline.source must be one of {sorted(SHORELINE_SOURCES)}")
        _check_b64_png(
            shoreline.get("mask_b64"),
            grid_width,
            grid_height,
            issues,
            "shoreline.mask",
        )
        geometry = shoreline.get("geometry")
        if not isinstance(geometry, list) or not geometry:
            issues.append("shoreline.geometry is required")
        elif not any(
            isinstance(poly, Mapping)
            and isinstance(poly.get("exterior"), list)
            and len(poly["exterior"]) >= 4
            for poly in geometry
        ):
            issues.append("shoreline.geometry needs a polygon with at least 4 ring points")

    worldcover = bundle.get("worldcover")
    if not isinstance(worldcover, Mapping):
        issues.append("worldcover section is required")
    else:
        if worldcover.get("kind") != "geospatial_measured":
            issues.append("worldcover.kind must be geospatial_measured")
        _check_b64_png(
            worldcover.get("data_b64"),
            grid_width,
            grid_height,
            issues,
            "worldcover.data",
        )
        labels = worldcover.get("labels")
        if not isinstance(labels, Mapping) or not labels:
            issues.append("worldcover.labels required")
    palette = bundle.get("worldcover_palette")
    if not isinstance(palette, list) or len(palette) != 12 or palette[0] != "nodata":
        issues.append("worldcover_palette must be 12 names starting with nodata")
    if not isinstance(bundle.get("contradictions"), list):
        issues.append("contradictions list required")
    if not isinstance(bundle.get("attribution"), list) or not bundle.get("attribution"):
        issues.append("attribution list required")

    members = bundle.get("members")
    if not isinstance(members, Mapping):
        issues.append("members mapping is required")
    else:
        required_members = {"dem.png", "shore_mask.png", "worldcover.png", "entities.bin"}
        if bathy_status != "no_bathymetry":
            required_members.add("bathy.png")
        for member in sorted(required_members):
            if not isinstance(members.get(member), str) or not _SHA256.fullmatch(
                str(members.get(member))
            ):
                issues.append(f"members.{member} invalid sha256")
        if bathy_status == "no_bathymetry" and "bathy.png" in members:
            issues.append("members.bathy.png must be absent for no_bathymetry")
        member_sources = {
            "dem.png": terrain.get("data_b64") if isinstance(terrain, Mapping) else None,
            "shore_mask.png": shoreline.get("mask_b64") if isinstance(shoreline, Mapping) else None,
            "worldcover.png": worldcover.get("data_b64")
            if isinstance(worldcover, Mapping)
            else None,
            "entities.bin": (bundle.get("entities") or {}).get("bin_b64")
            if isinstance(bundle.get("entities"), Mapping)
            else None,
        }
        if bathy_status != "no_bathymetry" and isinstance(bathymetry, Mapping):
            member_sources["bathy.png"] = bathymetry.get("data_b64")
        for member, encoded in member_sources.items():
            if not isinstance(encoded, str) or not encoded:
                continue
            try:
                digest = hashlib.sha256(base64.b64decode(encoded, validate=True)).hexdigest()
            except binascii.Error, ValueError:
                continue
            if members.get(member) != digest:
                issues.append(f"members.{member} does not match decoded payload hash")

    entities = bundle.get("entities")
    if not isinstance(entities, Mapping):
        issues.append("entities section is required")
    else:
        expected_contract = (
            set(CANONICAL_ENTITY_IDS_V1)
            if archetype == "lake"
            else set(CANONICAL_ENTITY_IDS_V2)
            if archetype in ARCHETYPES
            else set()
        )
        expected_label = "17 legacy" if archetype == "lake" else "26 v2"
        contract = entities.get("contract")
        if not isinstance(contract, Mapping) or not contract:
            issues.append("entities.contract is required")
        else:
            for canonical_id, meta in contract.items():
                if not _is_nonblank_text(canonical_id) or not isinstance(meta, Mapping):
                    issues.append(f"entities.contract invalid entry: {canonical_id}")
                    continue
                if not _is_nonblank_text(meta.get("guild")):
                    issues.append(f"entities.contract {canonical_id}: missing guild")
                if not isinstance(meta.get("placed_count"), int):
                    issues.append(f"entities.contract {canonical_id}: placed_count must be int")
            contract_ids = set(contract)
            if expected_contract and contract_ids != expected_contract:
                issues.append(
                    f"entities.contract must contain all {expected_label} canonical entity ids "
                    f"for archetype {archetype!r}"
                )
        registry = entities.get("registry")
        registry_invalid = not isinstance(registry, list) or (
            bool(expected_contract)
            and (set(registry) != expected_contract or len(registry) != len(expected_contract))
        )
        if registry_invalid:
            issues.append(
                f"entities.registry must contain all {expected_label} canonical entity ids "
                f"for archetype {archetype!r}"
            )
        elif isinstance(contract, Mapping) and set(contract) != set(registry):
            issues.append("entities.registry must match entities.contract ids")
        if entities.get("record_bytes") != 12:
            issues.append("entities.record_bytes must be 12")
        items = entities.get("items")
        if not isinstance(items, list):
            issues.append("entities.items must be a list")
        else:
            if isinstance(registry, list):
                for idx, item in enumerate(items):
                    if isinstance(item, Mapping) and item.get("canonical_id") not in registry:
                        issues.append(f"entities.items[{idx}]: canonical_id not in registry")
            if entities.get("count") != len(items):
                issues.append("entities.count must equal items length")
            bin_b64 = entities.get("bin_b64")
            if not isinstance(bin_b64, str) or not bin_b64:
                issues.append("entities.bin_b64 required")
            else:
                try:
                    bin_bytes = base64.b64decode(bin_b64, validate=True)
                except binascii.Error, ValueError:
                    issues.append("entities.bin_b64 invalid base64")
                    bin_bytes = b""
                if bin_bytes:
                    if len(bin_bytes) != 12 * len(items):
                        issues.append("entities.bin_b64 length must be 12*count")
                    digest = hashlib.sha256(bin_bytes).hexdigest()
                    if entities.get("sha256") != digest:
                        issues.append("entities.sha256 must equal sha256(bin_bytes)")
                    if (
                        isinstance(registry, list)
                        and isinstance(grid_width, int)
                        and isinstance(grid_height, int)
                    ):
                        try:
                            expected_bin = encode_entities_bin(
                                items,
                                registry,
                                [
                                    str(entry["id"])
                                    for entry in sources
                                    if isinstance(entry, Mapping) and "id" in entry
                                ],
                                grid_width,
                                grid_height,
                            )
                        except (ValueError, KeyError, TypeError) as exc:
                            issues.append(f"entities.bin_b64 cannot be verified: {exc}")
                        else:
                            if expected_bin != bin_bytes:
                                issues.append(
                                    "entities.bin_b64 contents do not match entities.items"
                                )
            for idx, item in enumerate(items):
                path = f"entities.items[{idx}]"
                if not isinstance(item, Mapping):
                    issues.append(f"{path}: must be object")
                    continue
                canonical_id = item.get("canonical_id")
                if not isinstance(contract, Mapping) or canonical_id not in contract:
                    issues.append(f"{path}: canonical_id not in contract")
                if not _is_nonblank_text(item.get("guild")):
                    issues.append(f"{path}: missing guild")
                for coord in ("x", "y", "lon", "lat"):
                    if not _is_number(item.get(coord)):
                        issues.append(f"{path}: missing numeric {coord}")
                gate = item.get("evidence_gate")
                if not isinstance(gate, Mapping) or not isinstance(gate.get("passed"), bool):
                    issues.append(f"{path}: evidence_gate.passed required")
                elif canonical_id in EVIDENCE_REQUIRED_ENTITY_IDS:
                    if gate.get("passed") is not True:
                        issues.append(f"{path}: evidence-gated entity cannot pass without evidence")
                    if not gate.get("evidence_ids"):
                        issues.append(f"{path}: evidence-gated entity requires evidence_ids")
                pids = item.get("provenance_ids")
                if (
                    not isinstance(pids, list)
                    or not pids
                    or not all(pid in provenance_ids for pid in pids)
                ):
                    issues.append(
                        f"{path}: provenance_ids must reference provenance_sources entries"
                    )
                for field in ("elevation_m", "slope_deg", "aspect", "shore_dist_m", "depth_m"):
                    if not _is_number(item.get(field)):
                        issues.append(f"{path}: missing numeric {field}")
                if not isinstance(item.get("worldcover_class"), int):
                    issues.append(f"{path}: worldcover_class must be int")
                if not _is_nonblank_text(item.get("ecoregion")):
                    issues.append(f"{path}: ecoregion required")
        gaps = entities.get("evidence_gaps")
        if not isinstance(gaps, list):
            issues.append("entities.evidence_gaps must be a list")

    meta = bundle.get("meta")
    if not isinstance(meta, Mapping):
        issues.append("meta section is required")
    else:
        if meta.get("builder") != BUILDER_NAME or meta.get("builder_version") != BUILDER_VERSION:
            issues.append("meta.builder identity mismatch")

    checksum = bundle.get("checksum")
    if not isinstance(checksum, Mapping) or checksum.get("algorithm") != "sha256":
        issues.append("checksum object with sha256 required")
    else:
        expected = bundle_checksum(bundle)
        if checksum.get("value") != expected:
            issues.append("checksum mismatch")
    return tuple(dict.fromkeys(issues))


def encode_entities_bin(
    items: list[Mapping[str, Any]],
    registry: list[str],
    provenance_ids: list[str],
    width: int,
    height: int,
) -> bytes:
    """Encode ADR 7.4 12-byte little-endian entity records sorted by (id,y,x)."""
    if width < 1 or height < 1:
        raise ValueError("grid dimensions must be positive")
    entity_index = {canonical_id: idx for idx, canonical_id in enumerate(registry)}
    prov_index = {pid: idx for idx, pid in enumerate(provenance_ids)}
    records: list[tuple[int, int, int, int, int, int, int]] = []
    for item in items:
        canonical_id = item.get("canonical_id")
        if canonical_id not in entity_index:
            raise ValueError(f"entity canonical_id not in registry: {canonical_id}")
        x = float(item.get("x", 0.0))
        y = float(item.get("y", 0.0))
        x_q = int(round(min(1.0, max(0.0, x / max(1, width - 1))) * 65535))
        y_q = int(round(min(1.0, max(0.0, y / max(1, height - 1))) * 65535))
        rot_q = int(round((float(item.get("aspect", 0.0)) % 360.0) / 360.0 * 255.0)) % 256
        scale_q = 64
        pids = item.get("provenance_ids") or []
        first_pid = pids[0] if pids else ""
        if first_pid not in prov_index:
            raise ValueError(f"entity provenance id not in bundle: {first_pid}")
        flags = 0
        if float(item.get("depth_m", 0.0)) > 0.0:
            flags |= 1
        if abs(float(item.get("shore_dist_m", 1e9))) <= 500.0:
            flags |= 2
        records.append(
            (entity_index[canonical_id], x_q, y_q, rot_q, scale_q, prov_index[first_pid], flags)
        )
    records.sort(key=lambda row: (row[0], row[2], row[1]))
    return b"".join(struct.pack("<HHHBBHH", *row) for row in records)


def decode_entities_bin(data: bytes) -> list[dict[str, int]]:
    """Decode ADR 7.4 entity records for validation/tests."""
    if len(data) % 12 != 0:
        raise ValueError("entities.bin length must be a multiple of 12")
    out: list[dict[str, int]] = []
    for offset in range(0, len(data), 12):
        entity_id, x_q, y_q, rot_q, scale_q, provenance_id, flags = struct.unpack(
            "<HHHBBHH", data[offset : offset + 12]
        )
        out.append(
            {
                "entity_id": entity_id,
                "x_q": x_q,
                "y_q": y_q,
                "rot_q": rot_q,
                "scale_q": scale_q,
                "provenance_id": provenance_id,
                "flags": flags,
            }
        )
    return out


__all__ = [
    "ARCHETYPES",
    "BUILDER_NAME",
    "BATHYMETRY_STATUSES",
    "BUILDER_VERSION",
    "BUNDLE_TYPE",
    "CANONICAL_ENTITY_IDS",
    "CANONICAL_ENTITY_IDS_V1",
    "CANONICAL_ENTITY_IDS_V2",
    "EVIDENCE_REQUIRED_ENTITY_IDS",
    "PROVENANCE_KINDS",
    "REPRESENTATION_LABELS_TR",
    "REPRESENTATION_MODES",
    "SCHEMA_VERSION",
    "SHORELINE_SOURCES",
    "WORLDCOVER_LABELS",
    "bundle_checksum",
    "canonical_json_bytes",
    "decode_bundle",
    "decode_entities_bin",
    "encode_entities_bin",
    "encode_bundle",
    "finalize_bundle",
    "validate_twin_bundle",
]
