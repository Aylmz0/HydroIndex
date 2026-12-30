"""Polygon/shore-buffer spatial linking and CC0/CC-BY GBIF importer (PH.6).

Occurrences are linked to a water body strictly via real shoreline polygons
(point-in-polygon ray casting or bounded shore buffer), never via centroid
proximity. Only CC0-1.0 and CC-BY-4.0 records pass the habitat gate, and
coordinates of threatened taxa are suppressed before publication.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path

from hydroindex_ecology.fetch import gbif_license
from hydroindex_ecology.gates import occurrence_gate
from hydroindex_ecology.importers import ImportOutcome, QuarantineRow
from hydroindex_ecology.model import OccurrenceEvidence
from hydroindex_ecology.provenance import SourceRegistry

# Allowance for littoral shoreline records and consumer GPS drift without
# pulling upland settlements into a lake's living habitat layer.
SHORE_BUFFER_METERS = 500.0
ALLOWED_HABITAT_LICENSES = frozenset({"CC0-1.0", "CC-BY-4.0"})
THREATENED_CATEGORIES = frozenset({"CR", "EN", "VU"})

_EARTH_RADIUS_M = 6_371_000.0


def load_geojson_polygons(
    geojson_path: Path,
) -> list[list[list[tuple[float, float]]]]:
    """Load Polygon/MultiPolygon coordinate rings from a GeoJSON file."""
    data = json.loads(geojson_path.read_text(encoding="utf-8"))
    geometries: list[Mapping[str, object]] = []
    root_type = data.get("type")
    if root_type == "FeatureCollection":
        for feat in data.get("features") or []:
            if isinstance(feat, Mapping) and isinstance(feat.get("geometry"), Mapping):
                geometries.append(feat["geometry"])
    elif root_type == "Feature":
        if isinstance(data.get("geometry"), Mapping):
            geometries.append(data["geometry"])
    elif root_type in {"Polygon", "MultiPolygon"}:
        geometries.append(data)

    polygons: list[list[list[tuple[float, float]]]] = []
    for geom in geometries:
        gtype = geom.get("type")
        coords = geom.get("coordinates")
        if gtype == "Polygon" and isinstance(coords, list):
            polygons.append([[(float(pt[0]), float(pt[1])) for pt in ring] for ring in coords])
        elif gtype == "MultiPolygon" and isinstance(coords, list):
            for poly in coords:
                polygons.append([[(float(pt[0]), float(pt[1])) for pt in ring] for ring in poly])
    return polygons


def point_in_ring(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    """Return True if (lon, lat) lies inside a single closed coordinate ring."""
    if len(ring) < 3:
        return False
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i]
        xj, yj = ring[j]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-18) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def point_in_polygon(
    lon: float,
    lat: float,
    polygon: list[list[tuple[float, float]]],
) -> bool:
    """Return True if (lon, lat) is inside exterior ring and outside hole rings."""
    if not polygon or not point_in_ring(lon, lat, polygon[0]):
        return False
    return not any(point_in_ring(lon, lat, hole) for hole in polygon[1:])


def _point_to_segment_meters(
    lon: float,
    lat: float,
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    """Approximate shortest distance in meters from (lon, lat) to segment a-b."""
    ref_lat = math.radians(lat)
    m_per_deg_lat = (math.pi / 180.0) * _EARTH_RADIUS_M
    m_per_deg_lon = m_per_deg_lat * max(0.01, math.cos(ref_lat))

    ax = (a[0] - lon) * m_per_deg_lon
    ay = (a[1] - lat) * m_per_deg_lat
    bx = (b[0] - lon) * m_per_deg_lon
    by = (b[1] - lat) * m_per_deg_lat

    dx, dy = bx - ax, by - ay
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return math.hypot(ax, ay)
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / denom))
    proj_x = ax + t * dx
    proj_y = ay + t * dy
    return math.hypot(proj_x, proj_y)


def distance_to_ring_meters(
    lon: float,
    lat: float,
    ring: list[tuple[float, float]],
) -> float:
    """Return minimum distance in meters from (lon, lat) to any segment of ring."""
    if len(ring) < 2:
        return float("inf")
    best = float("inf")
    for idx in range(len(ring) - 1):
        dist = _point_to_segment_meters(lon, lat, ring[idx], ring[idx + 1])
        if dist < best:
            best = dist
    return best


def match_point_to_water_body(
    lon: float,
    lat: float,
    uncertainty_m: float | None,
    polygons: list[list[list[tuple[float, float]]]],
    *,
    buffer_m: float = SHORE_BUFFER_METERS,
) -> tuple[bool, str]:
    """Match an occurrence coordinate to water-body geometry with uncertainty gate."""
    if uncertainty_m is None:
        return False, "missing_coordinate_uncertainty"
    if not math.isfinite(uncertainty_m) or uncertainty_m < 0:
        return False, "invalid_coordinate_uncertainty"
    if uncertainty_m > buffer_m:
        return False, "uncertainty_exceeds_buffer"
    if any(point_in_polygon(lon, lat, poly) for poly in polygons):
        return True, "spatial_inside"
    min_dist = min(
        (distance_to_ring_meters(lon, lat, poly[0]) for poly in polygons if poly),
        default=float("inf"),
    )
    if min_dist <= buffer_m:
        return True, "spatial_shore_buffer"
    return False, "outside_polygon_and_buffer"


def _occurrence_status(raw: object) -> str:
    """Normalize GBIF occurrenceStatus to the closed present/absent vocabulary."""
    text = str(raw or "PRESENT").strip().lower()
    return {"detected": "present", "observed": "present", "not_detected": "absent"}.get(text, text)


def _float_or_none(value: object) -> float | None:
    """Return a finite float or None."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    return num if math.isfinite(num) else None


def import_water_body_gbif_occurrences(
    lines: Iterable[str],
    *,
    water_body_id: str,
    geojson_path: Path,
    source_id: str,
    attribution_text: str,
    raw_sha256: str,
    buffer_m: float = SHORE_BUFFER_METERS,
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[dict]]:
    """Stream GBIF occurrence JSONL lines through CC0/CC-BY and spatial gates."""
    polygons = load_geojson_polygons(geojson_path)
    for row_number, line in enumerate(lines, start=1):
        if not isinstance(line, str) or not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            yield ImportOutcome(
                quarantine=QuarantineRow(row_number=row_number, reason_codes=("invalid_json",))
            )
            continue
        if not isinstance(payload, Mapping):
            yield ImportOutcome(
                quarantine=QuarantineRow(row_number=row_number, reason_codes=("invalid_record",))
            )
            continue

        occ_id = str(payload.get("key") or payload.get("occurrenceID") or "").strip()
        raw_id = occ_id or None
        license_id = gbif_license(payload.get("license") or payload.get("license_id"))
        if license_id not in ALLOWED_HABITAT_LICENSES:
            yield ImportOutcome(
                quarantine=QuarantineRow(
                    row_number=row_number,
                    reason_codes=("license_not_cc0_or_ccby",),
                    raw_id=raw_id,
                )
            )
            continue

        lon = _float_or_none(payload.get("decimalLongitude"))
        lat = _float_or_none(payload.get("decimalLatitude"))
        uncertainty_m = _float_or_none(payload.get("coordinateUncertaintyInMeters"))
        basis = str(payload.get("basisOfRecord") or "UNKNOWN").strip().upper()
        status = _occurrence_status(payload.get("occurrenceStatus"))
        taxon_key = payload.get("taxonKey") or payload.get("speciesKey") or payload.get("taxon_id")
        taxon_id = f"gbif:{taxon_key}" if taxon_key else ""
        source_url = str(payload.get("occurrenceURL") or "").strip() or (
            f"https://www.gbif.org/occurrence/{occ_id}" if occ_id else ""
        )

        record = OccurrenceEvidence(
            source_id=source_id,
            method="gbif-spatial-import-v1",
            license_id=license_id,
            attribution_text=attribution_text,
            review_status="machine_checked",
            source_record_url=source_url or None,
            occurrence_id=occ_id,
            taxon_id=taxon_id,
            basis_of_record=basis,
            occurrence_status=status,
            event_date=str(payload.get("eventDate") or "").strip() or None,
            latitude=lat,
            longitude=lon,
            coordinate_uncertainty_m=uncertainty_m,
            water_body_id=water_body_id,
        )
        issues = list(occurrence_gate(record, registry=registry))
        if not taxon_id:
            issues.append("missing_taxon_id")
        if lon is None or lat is None:
            issues.append("missing_coordinates")
        else:
            ok, spatial_reason = match_point_to_water_body(
                lon, lat, uncertainty_m, polygons, buffer_m=buffer_m
            )
            if not ok:
                issues.append(spatial_reason)
        if issues:
            yield ImportOutcome(
                quarantine=QuarantineRow(
                    row_number=row_number,
                    reason_codes=tuple(dict.fromkeys(issues)),
                    raw_id=raw_id,
                )
            )
            continue

        iucn = str(payload.get("iucnRedListCategory") or "").strip().upper()
        withheld = str(payload.get("informationWithheld") or "").strip()
        suppressed = iucn in THREATENED_CATEGORIES or bool(withheld)
        yield ImportOutcome(
            record={
                "occurrence_id": occ_id,
                "taxon_id": taxon_id,
                "scientific_name": str(
                    payload.get("species") or payload.get("scientificName") or ""
                ).strip(),
                "water_body_id": water_body_id,
                "match_method": spatial_reason,
                "basis_of_record": basis,
                "occurrence_status": status,
                "event_date": record.event_date,
                "coordinate_uncertainty_m": uncertainty_m,
                "latitude": None if suppressed else lat,
                "longitude": None if suppressed else lon,
                "coordinates_suppressed": suppressed,
                "source_record_url": source_url,
                "license_id": license_id,
                "attribution_text": attribution_text,
                "raw_sha256": raw_sha256,
                "review_status": "machine_checked",
            }
        )


def _sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def write_gbif_occurrence_export(
    lines: Iterable[str],
    *,
    water_body_id: str,
    geojson_path: Path,
    source_id: str,
    attribution_text: str,
    raw_sha256: str,
    output_jsonl: Path,
    quarantine_jsonl: Path,
    manifest_path: Path,
    buffer_m: float = SHORE_BUFFER_METERS,
) -> dict:
    """Stream GBIF JSONL lines into atomic accepted, quarantine, and manifest files."""
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    quarantine_jsonl.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    tmp_out = output_jsonl.with_name(output_jsonl.name + ".tmp")
    tmp_q = quarantine_jsonl.with_name(quarantine_jsonl.name + ".tmp")
    accepted_count = 0
    quarantined_count = 0

    with (
        tmp_out.open("w", encoding="utf-8") as out_f,
        tmp_q.open("w", encoding="utf-8") as q_f,
    ):
        for outcome in import_water_body_gbif_occurrences(
            lines,
            water_body_id=water_body_id,
            geojson_path=geojson_path,
            source_id=source_id,
            attribution_text=attribution_text,
            raw_sha256=raw_sha256,
            buffer_m=buffer_m,
        ):
            if outcome.record is not None:
                accepted_count += 1
                out_f.write(json.dumps(outcome.record, ensure_ascii=False, sort_keys=True) + "\n")
            elif outcome.quarantine is not None:
                quarantined_count += 1
                q_payload = {
                    "row_number": outcome.quarantine.row_number,
                    "raw_id": outcome.quarantine.raw_id,
                    "reason_codes": list(outcome.quarantine.reason_codes),
                }
                q_f.write(json.dumps(q_payload, ensure_ascii=False, sort_keys=True) + "\n")

    tmp_out.replace(output_jsonl)
    tmp_q.replace(quarantine_jsonl)

    manifest = {
        "schema": "hydroindex-gbif-spatial-v1",
        "water_body_id": water_body_id,
        "buffer_m": buffer_m,
        "raw_sha256": raw_sha256,
        "accepted_count": accepted_count,
        "quarantined_count": quarantined_count,
        "output_jsonl": output_jsonl.name,
        "output_sha256": _sha256_file(output_jsonl),
    }
    tmp_m = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_m.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_m.replace(manifest_path)
    return manifest


__all__ = [
    "ALLOWED_HABITAT_LICENSES",
    "SHORE_BUFFER_METERS",
    "THREATENED_CATEGORIES",
    "distance_to_ring_meters",
    "import_water_body_gbif_occurrences",
    "load_geojson_polygons",
    "match_point_to_water_body",
    "point_in_polygon",
    "point_in_ring",
    "write_gbif_occurrence_export",
]
