"""One geometry record per water body and source, never a silent overwrite."""

from __future__ import annotations

from dataclasses import dataclass

GEOMETRY_TYPES = frozenset({"Point", "LineString", "MultiLineString", "Polygon", "MultiPolygon"})
MATCH_METHODS = frozenset({"explicit_id", "spatial_join", "manual_review"})


@dataclass(frozen=True, slots=True, kw_only=True)
class GeometryRecord:
    """A sourced geometry candidate for one water body.

    ``match_method`` and ``confidence`` are mandatory evidence: a nearby centre
    point is not a boundary match. The source hash and licence travel with the
    geometry so a published map can attribute every line and polygon.
    """

    water_body_id: str
    source_id: str
    license_id: str
    attribution: str
    source_sha256: str
    geometry_type: str
    geometry_wkt: str
    match_method: str
    confidence: float
    bbox: tuple[float, float, float, float]
    review_status: str = "unreviewed"
    retrieved_at: str = ""
