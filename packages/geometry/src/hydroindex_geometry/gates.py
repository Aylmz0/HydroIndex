"""Deterministic validation gates for geometry metadata."""

from __future__ import annotations

import math
import re

from hydroindex_geometry.model import (
    GEOMETRY_TYPES,
    MATCH_METHODS,
    GeometryRecord,
)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _text(value: object) -> bool:
    """Return True for a non-blank string."""
    return isinstance(value, str) and bool(value.strip())


def geometry_issues(record: GeometryRecord) -> tuple[str, ...]:
    """Return reason codes that block a geometry from publication."""
    issues: list[str] = []
    for value, code in (
        (record.water_body_id, "missing_water_body_id"),
        (record.source_id, "missing_source_id"),
        (record.license_id, "missing_license"),
        (record.attribution, "missing_attribution"),
        (record.geometry_wkt, "missing_geometry"),
    ):
        if not _text(value):
            issues.append(code)
    if not _SHA256.fullmatch(record.source_sha256.strip().lower()):
        issues.append("invalid_source_sha256")
    if record.geometry_type not in GEOMETRY_TYPES:
        issues.append("unknown_geometry_type")
    if record.match_method not in MATCH_METHODS:
        issues.append("unknown_match_method")
    if not math.isfinite(record.confidence) or not 0 <= record.confidence <= 1:
        issues.append("invalid_confidence")
    if record.review_status not in {"unreviewed", "machine_checked", "human_verified", "rejected"}:
        issues.append("invalid_review_status")
    west, south, east, north = record.bbox
    if not all(math.isfinite(value) for value in record.bbox) or not (
        -180 <= west <= east <= 180 and -90 <= south <= north <= 90
    ):
        issues.append("invalid_bbox")
    if not record.geometry_wkt.upper().startswith(
        tuple(geometry_type.upper() for geometry_type in GEOMETRY_TYPES)
    ):
        issues.append("geometry_type_mismatch")
    return tuple(dict.fromkeys(issues))


__all__ = ["geometry_issues"]
