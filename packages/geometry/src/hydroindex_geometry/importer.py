"""Streaming offline importer for GeoJSON-like geometry lines."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.model import GeometryRecord

_MAX_SOURCE_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportOutcome:
    """Either a validated geometry or a quarantine reason, never both."""

    record: GeometryRecord | None = None
    reason_codes: tuple[str, ...] = ()
    raw_id: str | None = None


def _bbox(coordinates: object, geometry_type: str) -> tuple[float, float, float, float] | None:
    """Compute a bounded 2D bounding box from nested coordinates."""
    points: list[tuple[float, float]] = []

    def walk(value: object) -> None:
        if isinstance(value, (list, tuple)):
            if len(value) == 2 and all(
                isinstance(item, (int, float)) and not isinstance(item, bool) for item in value
            ):
                points.append((float(value[0]), float(value[1])))
            else:
                for item in value:
                    walk(item)

    if geometry_type == "Point":
        walk([coordinates])
    else:
        walk(coordinates)
    if not points:
        return None
    longitudes = [point[0] for point in points]
    latitudes = [point[1] for point in points]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def _wkt(
    payload: Mapping[str, object],
) -> tuple[str, str, tuple[float, float, float, float] | None]:
    """Build WKT from a GeoJSON geometry or return explicit reason codes."""
    kind = str(payload.get("geometry_type") or payload.get("type") or "")
    coordinates = payload.get("coordinates")
    if coordinates is None:
        return "", kind, None
    if kind == "Point":
        if not isinstance(coordinates, (list, tuple)) or len(coordinates) != 2:
            return "", kind, None
        wkt = f"POINT ({coordinates[0]} {coordinates[1]})"
    elif kind == "LineString":
        if not isinstance(coordinates, (list, tuple)) or len(coordinates) < 2:
            return "", kind, None
        pairs = " ".join(
            f"{point[0]} {point[1]}"
            for point in coordinates
            if isinstance(point, (list, tuple)) and len(point) == 2
        )
        wkt = f"LINESTRING ({pairs})"
    elif kind == "Polygon":
        if not isinstance(coordinates, (list, tuple)) or not coordinates:
            return "", kind, None
        ring = coordinates[0]
        if not isinstance(ring, (list, tuple)) or len(ring) < 4:
            return "", kind, None
        pairs = " ".join(
            f"{point[0]} {point[1]}"
            for point in ring
            if isinstance(point, (list, tuple)) and len(point) == 2
        )
        wkt = f"POLYGON (({pairs}))"
    else:
        return "", kind, None
    return wkt, kind, _bbox(coordinates, kind)


def import_geojson_lines(
    lines: Iterable[str],
    *,
    source_id: str,
    license_id: str,
    attribution: str,
    source_sha256: str,
    retrieved_at: str,
    default_match_method: str = "explicit_id",
) -> Iterator[ImportOutcome]:
    """Yield validated geometries or quarantine rows from JSON lines."""
    for number, line in enumerate(lines, start=1):
        try:
            payload = json.loads(line)
        except ValueError, TypeError:
            yield ImportOutcome(reason_codes=("invalid_json",), raw_id=str(number))
            continue
        if not isinstance(payload, Mapping):
            yield ImportOutcome(reason_codes=("invalid_row",), raw_id=str(number))
            continue
        wkt, kind, bbox = _wkt(payload)
        if not wkt or bbox is None:
            yield ImportOutcome(
                reason_codes=("unsupported_geometry",),
                raw_id=str(payload.get("water_body_id", number)),
            )
            continue
        record = GeometryRecord(
            water_body_id=str(payload.get("water_body_id", "")),
            source_id=source_id,
            license_id=str(payload.get("license_id", license_id)),
            attribution=attribution,
            source_sha256=source_sha256,
            geometry_type=kind,
            geometry_wkt=wkt,
            match_method=str(payload.get("match_method", default_match_method)),
            confidence=float(payload.get("confidence", 0.0)),
            bbox=bbox,
            review_status=str(payload.get("review_status", "unreviewed")),
            retrieved_at=retrieved_at,
        )
        issues = geometry_issues(record)
        if issues:
            yield ImportOutcome(
                reason_codes=issues,
                raw_id=str(payload.get("water_body_id", number)),
            )
        else:
            yield ImportOutcome(record=record)


def source_digest(path: Path) -> str:
    """Hash a local source file with a hard byte cap."""
    size = path.stat().st_size
    if size > _MAX_SOURCE_BYTES:
        raise ValueError("geometry source exceeds byte cap")
    return hashlib.sha256(path.read_bytes()).hexdigest()


__all__ = ["ImportOutcome", "import_geojson_lines", "source_digest"]
