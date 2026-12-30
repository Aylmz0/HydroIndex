"""Versioned read-only JSON APIs."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse

from hydroindex_web.deps import (
    API_MAX_LIMIT,
    MARKER_LIMIT,
    MAX_ARTICLE_LINK_IDS,
    WATER_TYPES,
    _article_link_map,
    _attach_article_links,
    _bibliography,
    _check_type,
    _observation_filter,
    _parse_bbox,
    _session,
    _snapshot_hash,
)

router = APIRouter()

# Issue #50: curated trend properties and presentation-only threshold bands.
# Bands are visual references, never measurements; they carry no paper
# evidence and are labelled as presentation constants in every payload.
TREND_PROPERTIES = (
    "temperature",
    "ph",
    "dissolved_oxygen",
    "salinity",
    "conductivity",
    "chlorophyll_a",
    "nitrogen",
    "phosphorus",
    "turbidity",
    "flow",
)
PRESENTATION_BANDS = (
    {
        "property_key": "ph",
        "unit_si": "",
        "lower": 6.5,
        "upper": 8.5,
        "kind": "presentation_constant",
        "note": "sunum bandı; ölçüm değildir, makale kanıtı taşımaz",
    },
    {
        "property_key": "dissolved_oxygen",
        "unit_si": "g/m³",
        "lower": 5.0,
        "upper": None,
        "kind": "presentation_constant",
        "note": "sunum bandı; ölçüm değildir, makale kanıtı taşımaz",
    },
)

_MEAS_COLS = (
    "m.id, m.paper_id, m.water_body_id, m.property_key, m.value, m.unit_raw,"
    " m.value_si, m.unit_si, m.time_start, m.time_end, m.page_no, m.quote_span,"
    " m.extraction_method, m.confidence, m.measurement_kind"
)

_DATED = (
    "length(trim(m.time_start)) = 4"
    " AND trim(m.time_start) GLOB '[0-9][0-9][0-9][0-9]'"
    " AND CAST(trim(m.time_start) AS INTEGER) BETWEEN 1900 AND 2199"
)


def _evidence(item: dict) -> dict:
    item["evidence_link"] = f"/makaleler/{item['paper_id']}#olcum-{item['id']}"
    return item


def _conflict_map(conn, body_id: int, observation_filter: str, params: list) -> dict:
    """Map (property, unit, year) -> distinct-value count for conflict groups."""
    rows = conn.execute(
        "SELECT m.property_key, COALESCE(m.unit_si,'') AS unit_si,"
        " CAST(trim(m.time_start) AS INTEGER) AS yr,"
        " COUNT(DISTINCT m.value_si) AS n_values"
        " FROM measurements m WHERE m.water_body_id=? AND m.value_si IS NOT NULL"
        f" AND {_DATED} AND {observation_filter}"
        " GROUP BY m.property_key, m.unit_si, yr HAVING COUNT(DISTINCT m.value_si) > 1",
        (body_id, *params),
    ).fetchall()
    return {(r["property_key"], r["unit_si"], r["yr"]): r["n_values"] for r in rows}


@router.get("/api/olcumler", response_class=JSONResponse)
def measurements_api(
    water_body_id: int | None = None,
    property_key: str | None = None,
    limit: int = Query(default=100, ge=1, le=API_MAX_LIMIT),
) -> list[dict]:
    """Measurements as JSON with optional filters.

    Args:
        water_body_id: Filter by body (None = all).
        property_key: Filter by property (None = all).
        limit: Max rows (capped).

    Returns:
        List of measurement dicts.
    """
    observation_filter, observation_params = _observation_filter()
    clauses: list[str] = [observation_filter]
    params: list = list(observation_params)
    if water_body_id is not None:
        clauses.append("m.water_body_id = ?")
        params.append(water_body_id)
    if property_key:
        clauses.append("m.property_key = ?")
        params.append(property_key)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _session() as conn:
        rows = conn.execute(
            f"SELECT m.id, m.paper_id, m.water_body_id, m.property_key, m.value,"
            f" m.unit_raw, m.value_si, m.unit_si, m.time_start, m.page_no,"
            f" m.quote_span, m.confidence FROM measurements m {where}"
            f" ORDER BY m.id LIMIT ?",
            (*params, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/sular", response_class=JSONResponse)
def waters_api(water_type: str = "") -> list[dict]:
    """Water bodies with coordinates (map markers).

    Args:
        water_type: Closed-vocabulary type filter.

    Returns:
        List of marker dicts (capped).

    Raises:
        HTTPException: 400 on unknown type.
    """
    _check_type(water_type)
    with _session() as conn:
        rows = conn.execute(
            "SELECT id, name_tr, type, lat, lon FROM water_bodies"
            " WHERE lat IS NOT NULL AND lon IS NOT NULL"
            + (" AND type = ?" if water_type else "")
            + " ORDER BY id LIMIT ?",
            ((water_type, MARKER_LIMIT) if water_type else (MARKER_LIMIT,)),
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/api/v1/observations", response_class=JSONResponse)
def observations_v1(
    water_body_id: int | None = None,
    property_key: str = Query(default="", alias="property"),
    unit: str = Query(default="", alias="unit"),
    from_year: int | None = Query(default=None, ge=1900, le=2199),
    to_year: int | None = Query(default=None, ge=1900, le=2199),
    depth_min: float | None = Query(default=None, alias="depth_min"),
    depth_max: float | None = Query(default=None, alias="depth_max"),
    method: str = "",
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Return quality-filtered observations with evidence links.

    Args:
        water_body_id: Optional water-body filter.
        property_key: Optional property filter.
        unit: Optional canonical-unit filter.
        from_year: Inclusive lower observation year.
        to_year: Inclusive upper observation year.
        depth_min: Inclusive lower sampling depth in metres, matched through
            the measurement's linked depth row.
        depth_max: Inclusive upper sampling depth in metres, matched through
            the measurement's linked depth row.
        method: Optional extraction-method filter.
        after_id: Observation id cursor.
        limit: Maximum number of items.

    Returns:
        Cursor-paginated observation response with snapshot/query metadata.

    Raises:
        HTTPException: 422 when the year or depth range is inverted.
    """
    if from_year is not None and to_year is not None and from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year > to_year")
    if depth_min is not None and depth_max is not None and depth_min > depth_max:
        raise HTTPException(status_code=422, detail="depth_min > depth_max")
    snapshot = _snapshot_hash()
    descriptor = {
        "water_body_id": water_body_id,
        "property": property_key,
        "unit": unit,
        "from_year": from_year,
        "to_year": to_year,
        "depth_min": depth_min,
        "depth_max": depth_max,
        "method": method,
        "after_id": after_id,
        "limit": limit,
        "snapshot": snapshot,
    }
    query_hash = hashlib.sha256(
        json.dumps(descriptor, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    observation_filter, observation_params = _observation_filter("m")
    clauses = [observation_filter, "m.id > ?"]
    params: list = [*observation_params, after_id]
    if water_body_id is not None:
        clauses.append("m.water_body_id = ?")
        params.append(water_body_id)
    if property_key:
        clauses.append("m.property_key = ?")
        params.append(property_key)
    if unit:
        clauses.append("m.unit_si = ?")
        params.append(unit)
    if from_year is not None:
        clauses.append("CAST(m.time_start AS INTEGER) >= ?")
        params.append(from_year)
    if to_year is not None:
        clauses.append("CAST(m.time_start AS INTEGER) <= ?")
        params.append(to_year)
    if depth_min is not None or depth_max is not None:
        # Only the linked depth row decides the range; rows without a link
        # never match and depth_m is never used as a substitute.
        depth_conditions = [
            "d.id = m.depth_measurement_id",
            "d.property_key = 'depth'",
            "d.unit_si = 'm'",
            "d.value_si IS NOT NULL",
        ]
        if depth_min is not None:
            depth_conditions.append("d.value_si >= ?")
            params.append(depth_min)
        if depth_max is not None:
            depth_conditions.append("d.value_si <= ?")
            params.append(depth_max)
        clauses.append(
            "m.depth_measurement_id IS NOT NULL AND EXISTS ("
            "SELECT 1 FROM measurements d WHERE " + " AND ".join(depth_conditions) + ")"
        )
    if method:
        clauses.append("m.extraction_method = ?")
        params.append(method)
    where = " AND ".join(clauses)
    with _session() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {where}",
            params,
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT m.id, m.paper_id, m.water_body_id, m.property_key, m.value,"
            " m.unit_raw, m.value_si, m.unit_si, m.time_start, m.time_end,"
            " m.page_no, m.quote_span, m.extraction_method, m.confidence,"
            " m.measurement_kind, a.title, j.short_name"
            " FROM measurements m"
            " JOIN articles a ON a.id = m.paper_id"
            " JOIN journals j ON j.id = a.journal_id"
            f" WHERE {where} ORDER BY m.id LIMIT ?",
            (*params, limit),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["evidence_link"] = f"/makaleler/{item['paper_id']}#olcum-{item['id']}"
            items.append(item)
        _attach_article_links(conn, items)
    truncated = len(items) < total
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": datetime.now(UTC).isoformat(),
        "total_count": total,
        "returned_count": len(items),
        "truncated": truncated,
        "next_cursor": items[-1]["id"] if truncated and items else None,
        "items": items,
    }


@router.get("/api/v1/water-bodies", response_class=JSONResponse)
def water_bodies_v1(
    bbox: str | None = None,
    water_type: str = Query(default="", alias="type"),
    q: str = "",
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Return a bounded, cursor-paginated water-body atlas response.

    Args:
        bbox: Optional min-lon,min-lat,max-lon,max-lat bounding box.
        water_type: Closed-vocabulary water-type filter.
        q: Turkish-folded name query.
        after_id: Return water bodies with ids greater than this cursor.
        limit: Maximum number of items.

    Returns:
        Atlas metadata and water-body items with quality-filtered counts.

    Raises:
        HTTPException: 400 for an unknown type or 422 for an invalid bbox.
    """
    _check_type(water_type)
    bounds = _parse_bbox(bbox)
    snapshot = _snapshot_hash()
    query_descriptor = {
        "bbox": bounds,
        "type": water_type,
        "q": q,
        "after_id": after_id,
        "limit": limit,
        "snapshot": snapshot,
    }
    query_hash = hashlib.sha256(
        json.dumps(query_descriptor, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
    clauses = ["w.id > ?"]
    params: list = [after_id]
    if q:
        clauses.append("tr_fold(w.name_tr) LIKE '%' || tr_fold(?) || '%'")
        params.append(q)
    if water_type:
        clauses.append("w.type = ?")
        params.append(water_type)
    if bounds is not None:
        min_lon, min_lat, max_lon, max_lat = bounds
        clauses.append("w.lon BETWEEN ? AND ? AND w.lat BETWEEN ? AND ?")
        params.extend((min_lon, max_lon, min_lat, max_lat))
    where = " AND ".join(clauses)
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM water_bodies w WHERE {where}",
            params,
        ).fetchone()[0]
        rows = conn.execute(
            "WITH obs AS ("
            " SELECT m.water_body_id, COUNT(*) AS observation_count,"
            " SUM(CASE WHEN m.time_start IS NOT NULL THEN 1 ELSE 0 END)"
            " AS dated_observation_count,"
            " MAX(CAST(m.time_start AS INTEGER)) AS last_observation_year"
            " FROM measurements m"
            f" WHERE {observation_filter} AND m.water_body_id IS NOT NULL"
            " GROUP BY m.water_body_id"
            ")"
            " SELECT w.id, w.name_tr, w.type, w.basin, w.lat, w.lon, w.area_km2,"
            " COALESCE(obs.observation_count, 0) AS observation_count,"
            " COALESCE(obs.dated_observation_count, 0) AS dated_observation_count,"
            " obs.last_observation_year"
            " FROM water_bodies w LEFT JOIN obs ON obs.water_body_id = w.id"
            f" WHERE {where} ORDER BY w.id LIMIT ?",
            (*observation_params, *params, limit),
        ).fetchall()
    items = [dict(row) for row in rows]
    truncated = len(items) < total
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": datetime.now(UTC).isoformat(),
        "total_count": total,
        "returned_count": len(items),
        "truncated": truncated,
        "next_cursor": items[-1]["id"] if truncated and items else None,
        "items": items,
    }


def _page_meta(descriptor: dict) -> tuple[str, str, str]:
    """Return snapshot hash, query hash and generation time for a listing."""
    snapshot = _snapshot_hash()
    payload = {**descriptor, "snapshot": snapshot}
    query_hash = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()
    return snapshot, query_hash, datetime.now(UTC).isoformat()


def _table_exists(conn, name: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        is not None
    )


def _require_body(conn, body_id: int) -> dict:
    """Return one water body or raise 404."""
    row = conn.execute(
        "SELECT id, name_tr, name_en, type, basin, lat, lon, area_km2"
        " FROM water_bodies WHERE id = ?",
        (body_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="water body not found")
    return dict(row)


@router.get("/api/v1/home/summary", response_class=JSONResponse)
def home_summary_v1() -> dict:
    """Atlas home summary counts (mode=ro, no corpus rows inlined).

    Returns:
        Totals, per-type counts and the most-observed bodies (bounded).
    """
    snapshot, query_hash, generated_at = _page_meta({"endpoint": "home/summary"})
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        bodies = conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0]
        articles = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        observations = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {observation_filter}",
            observation_params,
        ).fetchone()[0]
        regulatory = conn.execute(
            "SELECT COUNT(*) FROM measurements"
            " WHERE measurement_kind='regulatory_limit' AND page_no>0"
        ).fetchone()[0]
        by_type = [
            dict(r)
            for r in conn.execute(
                "SELECT type, COUNT(*) AS count FROM water_bodies"
                " GROUP BY type ORDER BY count DESC, type"
            ).fetchall()
        ]
        featured = [
            dict(r)
            for r in conn.execute(
                "SELECT w.id, w.name_tr, w.type, w.basin, w.lat, w.lon,"
                " COUNT(m.id) AS observation_count FROM water_bodies w"
                f" LEFT JOIN measurements m ON m.water_body_id=w.id AND {observation_filter}"
                " GROUP BY w.id ORDER BY observation_count DESC, w.id LIMIT 12",
                observation_params,
            ).fetchall()
        ]
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "counts": {
            "water_bodies": bodies,
            "articles": articles,
            "observations": observations,
            "regulatory_limits": regulatory,
        },
        "by_type": by_type,
        "featured": featured,
    }


@router.get("/api/v1/home/filters", response_class=JSONResponse)
def home_filters_v1() -> dict:
    """Closed-vocabulary filter metadata for the atlas home search.

    Returns:
        Water types, bounded basin/property lists and observation year range.
    """
    snapshot, query_hash, generated_at = _page_meta({"endpoint": "home/filters"})
    with _session() as conn:
        basins = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT basin FROM water_bodies"
                " WHERE basin IS NOT NULL AND basin<>'' ORDER BY basin LIMIT 500"
            ).fetchall()
        ]
        properties = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT property_key FROM measurements"
                " WHERE property_key IS NOT NULL AND property_key<>''"
                " ORDER BY property_key LIMIT 500"
            ).fetchall()
        ]
        year_row = conn.execute(
            "SELECT MIN(CAST(time_start AS INTEGER)), MAX(CAST(time_start AS INTEGER))"
            " FROM measurements WHERE time_start IS NOT NULL"
        ).fetchone()
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "water_types": list(WATER_TYPES),
        "basins": basins,
        "properties": properties,
        "year_range": {"min": year_row[0], "max": year_row[1]},
    }


@router.get("/api/v1/map/markers", response_class=JSONResponse)
def map_markers_v1(
    bbox: str | None = None,
    water_type: str = Query(default="", alias="type"),
    q: str = "",
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """GeoJSON map markers for bodies that have coordinates (paginated).

    Raises:
        HTTPException: 400 for an unknown type or 422 for an invalid bbox.
    """
    _check_type(water_type)
    bounds = _parse_bbox(bbox)
    snapshot, query_hash, generated_at = _page_meta(
        {
            "endpoint": "map/markers",
            "bbox": bounds,
            "type": water_type,
            "q": q,
            "after_id": after_id,
            "limit": limit,
        }
    )
    clauses = ["w.id > ?", "w.lat IS NOT NULL", "w.lon IS NOT NULL"]
    params: list = [after_id]
    if q:
        clauses.append("tr_fold(w.name_tr) LIKE '%' || tr_fold(?) || '%'")
        params.append(q)
    if water_type:
        clauses.append("w.type = ?")
        params.append(water_type)
    if bounds is not None:
        min_lon, min_lat, max_lon, max_lat = bounds
        clauses.append("w.lon BETWEEN ? AND ? AND w.lat BETWEEN ? AND ?")
        params.extend((min_lon, max_lon, min_lat, max_lat))
    where = " AND ".join(clauses)
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM water_bodies w WHERE {where}", params
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT w.id, w.name_tr, w.type, w.basin, w.lat, w.lon,"
            " (SELECT COUNT(*) FROM measurements m WHERE m.water_body_id=w.id"
            f"  AND {observation_filter}) AS observation_count"
            f" FROM water_bodies w WHERE {where} ORDER BY w.id LIMIT ?",
            (*observation_params, *params, limit),
        ).fetchall()
    features = [
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]},
            "properties": {
                "id": r["id"],
                "name_tr": r["name_tr"],
                "type": r["type"],
                "basin": r["basin"],
                "observation_count": r["observation_count"],
            },
        }
        for r in rows
    ]
    truncated = len(features) < total
    return {
        "type": "FeatureCollection",
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "total_count": total,
        "returned_count": len(features),
        "truncated": truncated,
        "next_cursor": features[-1]["properties"]["id"] if truncated and features else None,
        "features": features,
    }


def _depth_summary(
    conn,
    body_id: int,
    observation_filter: str,
    observation_params: list,
) -> dict:
    """Return the corroborated depth selection and its evidence row.

    The axis is the deepest sane depth/m value (<= 1000 m) stated by at least
    two observation rows; when no value is corroborated it falls back to the
    largest single sane value, never averaged across sources. Issue #53 keeps
    the existing ``max_depth_m`` selection and adds the corroboration flags.

    Args:
        conn: Read-only SQLite connection.
        body_id: Water-body ID.
        observation_filter: Shared evidence-gate predicate.
        observation_params: Bind values for the predicate.

    Returns:
        Dict with ``max_depth_m``, ``max_depth_evidence``,
        ``max_depth_corroborated``, ``max_depth_evidence_count`` and
        ``depth_regime``.
    """
    # Raw maxima are polluted by semantic errors (Van Gölü evidences its
    # 1648 m altitude and 150000 m conversion garbage as depth), so the axis
    # is the largest value <= 1000 m stated by at least two rows (Van Gölü:
    # 460 m, also stating 451 m), falling back to the largest single sane
    # value, else null. One evidence row for the chosen value is returned;
    # nothing is averaged across sources.
    depth_counts = conn.execute(
        "SELECT m.value_si, COUNT(*) AS n FROM measurements m"
        " WHERE m.water_body_id=? AND m.property_key='depth' AND m.unit_si='m'"
        f" AND {observation_filter} AND m.value_si>0 AND m.value_si<=1000"
        " GROUP BY m.value_si",
        (body_id, *observation_params),
    ).fetchall()
    corroborated_values = [r["value_si"] for r in depth_counts if r["n"] >= 2]
    chosen_depth = (
        max(corroborated_values)
        if corroborated_values
        else max((r["value_si"] for r in depth_counts), default=None)
    )
    chosen_count = next(
        (int(r["n"]) for r in depth_counts if r["value_si"] == chosen_depth),
        0,
    )
    depth_row = None
    if chosen_depth is not None:
        depth_row = conn.execute(
            "SELECT m.id, m.paper_id, m.value_si, m.unit_si, m.page_no,"
            " m.quote_span, m.extraction_method, m.confidence"
            " FROM measurements m WHERE m.water_body_id=?"
            " AND m.property_key='depth' AND m.unit_si='m' AND m.value_si=?"
            f" AND {observation_filter}"
            " ORDER BY m.id LIMIT 1",
            (body_id, chosen_depth, *observation_params),
        ).fetchone()
    max_depth_m = float(depth_row["value_si"]) if depth_row is not None else None
    max_depth_evidence = None
    if depth_row is not None:
        max_depth_evidence = dict(depth_row)
        max_depth_evidence["evidence_link"] = (
            f"/makaleler/{depth_row['paper_id']}#olcum-{depth_row['id']}"
        )
        _attach_article_links(conn, [max_depth_evidence])
    corroborated = chosen_depth is not None and chosen_count >= 2
    depth_regime = (
        "scaled_corroborated"
        if corroborated and max_depth_m is not None and max_depth_m > 0
        else "nominal_absent"
    )
    return {
        "max_depth_m": max_depth_m,
        "max_depth_evidence": max_depth_evidence,
        "max_depth_corroborated": bool(corroborated),
        "max_depth_evidence_count": chosen_count,
        "depth_regime": depth_regime,
    }


@router.get("/api/v1/water-bodies/{body_id}", response_class=JSONResponse)
def water_body_detail_v1(body_id: int) -> dict:
    """Lake/body detail with grouped aggregates; conflicting values stay distinct.

    Aggregates are counts/min/max/distinct-value counts only — never means
    across sources. Individual values remain available via observations.

    Raises:
        HTTPException: 404 when the water body is unknown.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {"endpoint": "water-bodies/detail", "body_id": body_id}
    )
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        body = _require_body(conn, body_id)
        aggregates = [
            dict(r)
            for r in conn.execute(
                "SELECT property_key, unit_si, COUNT(*) AS n,"
                " COUNT(DISTINCT value_si) AS n_values,"
                " COUNT(DISTINCT paper_id) AS n_papers,"
                " MIN(value_si) AS min_value, MAX(value_si) AS max_value"
                " FROM measurements m WHERE m.water_body_id=?"
                f" AND {observation_filter}"
                " GROUP BY property_key, unit_si ORDER BY property_key, unit_si",
                (body_id, *observation_params),
            ).fetchall()
        ]
        counts = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE m.water_body_id=? AND {observation_filter}",
            (body_id, *observation_params),
        ).fetchone()[0]
        depth = _depth_summary(conn, body_id, observation_filter, observation_params)
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "water_body": body,
        "max_depth_m": depth["max_depth_m"],
        "max_depth_evidence": depth["max_depth_evidence"],
        "max_depth_corroborated": depth["max_depth_corroborated"],
        "max_depth_evidence_count": depth["max_depth_evidence_count"],
        "depth_regime": depth["depth_regime"],
        "counts": {"observations": counts},
        "aggregates": aggregates,
        "aggregates_note": "grouped count/min/max only; never averaged across sources",
        "links": {
            "observations": f"/api/v1/water-bodies/{body_id}/observations",
            "conflicts": f"/api/v1/water-bodies/{body_id}/conflicts",
            "regulatory_limits": f"/api/v1/water-bodies/{body_id}/regulatory-limits",
            "papers": f"/api/v1/water-bodies/{body_id}/papers",
            "habitat": f"/api/v1/water-bodies/{body_id}/habitat",
            "lake_section": f"/sular/{body_id}",
        },
    }


@router.get("/api/v1/water-bodies/{body_id}/observations", response_class=JSONResponse)
def water_body_observations_v1(
    body_id: int,
    property_key: str = Query(default="", alias="property"),
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Body-scoped observations with full evidence chain (paginated)."""
    with _session() as conn:
        _require_body(conn, body_id)
    return observations_v1(
        water_body_id=body_id,
        property_key=property_key,
        unit="",
        from_year=None,
        to_year=None,
        depth_min=None,
        depth_max=None,
        method="",
        after_id=after_id,
        limit=limit,
    )


@router.get("/api/v1/water-bodies/{body_id}/conflicts", response_class=JSONResponse)
def water_body_conflicts_v1(
    body_id: int,
    limit: int = Query(default=50, ge=1, le=API_MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
) -> dict:
    """Conflicting distinct values grouped; values are never averaged/merged.

    A conflict group shares body+property+unit+time_start and holds more
    than one distinct canonical value. Each evidence row stays separate.

    Raises:
        HTTPException: 404 when the water body is unknown.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {"endpoint": "water-bodies/conflicts", "body_id": body_id, "limit": limit, "offset": offset}
    )
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        _require_body(conn, body_id)
        groups = conn.execute(
            "SELECT property_key, COALESCE(unit_si,'') AS unit_si,"
            " COALESCE(time_start,'') AS time_start,"
            " COUNT(DISTINCT value_si) AS n_values, COUNT(*) AS n_rows"
            " FROM measurements m WHERE m.water_body_id=?"
            f" AND {observation_filter} AND m.value_si IS NOT NULL"
            " GROUP BY property_key, unit_si, time_start"
            " HAVING COUNT(DISTINCT value_si) > 1"
            " ORDER BY property_key, unit_si, time_start LIMIT ? OFFSET ?",
            (body_id, *observation_params, limit, offset),
        ).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) FROM (SELECT 1 FROM measurements m"
            " WHERE m.water_body_id=? AND m.value_si IS NOT NULL"
            f" AND {observation_filter}"
            " GROUP BY property_key, unit_si, time_start"
            " HAVING COUNT(DISTINCT value_si) > 1)",
            (body_id, *observation_params),
        ).fetchone()[0]
        rows_by_key: dict[tuple, list[dict]] = {
            (g["property_key"], g["unit_si"], g["time_start"]): [] for g in groups
        }
        if groups:
            clauses = " OR ".join(
                "(m.property_key=? AND COALESCE(m.unit_si,'')=? AND COALESCE(m.time_start,'')=?)"
                for _ in groups
            )
            params: list = [body_id, *observation_params]
            for g in groups:
                params.extend((g["property_key"], g["unit_si"], g["time_start"]))
            rows = conn.execute(
                "SELECT m.id, m.paper_id, m.property_key, m.value, m.unit_raw,"
                " m.value_si, m.unit_si, m.time_start, m.page_no, m.quote_span,"
                " m.extraction_method, m.confidence"
                f" FROM measurements m WHERE m.water_body_id=? AND {observation_filter}"
                f" AND ({clauses}) ORDER BY m.property_key, m.unit_si, m.time_start, m.id"
                " LIMIT 1000",
                params,
            ).fetchall()
            for r in rows:
                key = (r["property_key"], r["unit_si"] or "", r["time_start"] or "")
                if key in rows_by_key:
                    item = dict(r)
                    item["evidence_link"] = f"/makaleler/{item['paper_id']}#olcum-{item['id']}"
                    rows_by_key[key].append(item)
            _attach_article_links(
                conn,
                [item for items in rows_by_key.values() for item in items],
            )
    conflicts = [
        {
            "property_key": g["property_key"],
            "unit_si": g["unit_si"],
            "time_start": g["time_start"],
            "n_distinct_values": g["n_values"],
            "n_rows": g["n_rows"],
            "values": rows_by_key.get((g["property_key"], g["unit_si"], g["time_start"]), []),
        }
        for g in groups
    ]
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "total_count": total,
        "returned_count": len(conflicts),
        "truncated": len(conflicts) + offset < total,
        "conflicts": conflicts,
    }


@router.get("/api/v1/water-bodies/{body_id}/regulatory-limits", response_class=JSONResponse)
def water_body_regulatory_limits_v1(
    body_id: int,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Regulatory-limit rows with evidence (page_no>0 required, paginated).

    Raises:
        HTTPException: 404 when the water body is unknown.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {
            "endpoint": "water-bodies/regulatory-limits",
            "body_id": body_id,
            "after_id": after_id,
            "limit": limit,
        }
    )
    with _session() as conn:
        _require_body(conn, body_id)
        where = (
            "WHERE m.water_body_id=? AND m.measurement_kind='regulatory_limit'"
            " AND m.page_no>0 AND m.id>?"
        )
        total = conn.execute(
            f"SELECT COUNT(*) FROM measurements m {where}", (body_id, after_id)
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT m.id, m.paper_id, m.property_key, m.value, m.unit_raw,"
            " m.value_si, m.unit_si, m.standard_body, m.lower_bound, m.upper_bound,"
            " m.page_no, m.quote_span, m.extraction_method, m.confidence"
            f" FROM measurements m {where} ORDER BY m.id LIMIT ?",
            (body_id, after_id, limit),
        ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["evidence_link"] = f"/makaleler/{item['paper_id']}#olcum-{item['id']}"
            items.append(item)
        _attach_article_links(conn, items)
    truncated = len(items) < total
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "total_count": total,
        "returned_count": len(items),
        "truncated": truncated,
        "next_cursor": items[-1]["id"] if truncated and items else None,
        "items": items,
    }


@router.get("/api/v1/water-bodies/{body_id}/papers", response_class=JSONResponse)
def water_body_papers_v1(
    body_id: int,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Source papers linked to a body via measurements/paper links (paginated).

    Raises:
        HTTPException: 404 when the water body is unknown.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {
            "endpoint": "water-bodies/papers",
            "body_id": body_id,
            "after_id": after_id,
            "limit": limit,
        }
    )
    with _session() as conn:
        _require_body(conn, body_id)
        union = "SELECT paper_id FROM measurements WHERE water_body_id=?"
        params: list = [body_id]
        if _table_exists(conn, "paper_water_body"):
            union += " UNION SELECT paper_id FROM paper_water_body WHERE water_body_id=?"
            params.append(body_id)
        total = conn.execute(
            f"SELECT COUNT(*) FROM ({union}) WHERE paper_id>?", (*params, after_id)
        ).fetchone()[0]
        ids = [
            r[0]
            for r in conn.execute(
                f"SELECT paper_id FROM ({union}) WHERE paper_id>? ORDER BY paper_id LIMIT ?",
                (*params, after_id, limit),
            ).fetchall()
        ]
        items = [p for pid in ids if (p := _bibliography(conn, pid)) is not None]
    truncated = len(items) < total
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "total_count": total,
        "returned_count": len(items),
        "truncated": truncated,
        "next_cursor": items[-1]["paper_id"] if truncated and items else None,
        "items": items,
    }


@router.get("/api/v1/articles/links", response_class=JSONResponse)
def article_links_v1(ids: str = Query(...)) -> dict:
    """Resolve validated DergiPark PDF/article and DOI links by paper ID.

    Args:
        ids: Comma-separated positive article IDs (at most 100 tokens).

    Returns:
        Mapping ``paper_id -> {pdf_url, dergipark_url, doi_url}``; unknown
        IDs are omitted.

    Raises:
        HTTPException: 422 for empty, malformed or over-cap ID lists.
    """
    tokens = [token.strip() for token in ids.split(",")]
    if not tokens or any(not token for token in tokens):
        raise HTTPException(status_code=422, detail="ids en az bir makale kimliği içermeli")
    if len(tokens) > MAX_ARTICLE_LINK_IDS:
        raise HTTPException(
            status_code=422,
            detail=f"ids en fazla {MAX_ARTICLE_LINK_IDS} makale kimliği içerebilir",
        )
    parsed: list[int] = []
    for token in tokens:
        if not token.isascii() or not token.isdigit() or int(token) <= 0:
            raise HTTPException(status_code=422, detail="geçersiz makale kimliği")
        parsed.append(int(token))
    with _session() as conn:
        links = _article_link_map(conn, parsed)
    return {
        str(paper_id): links[paper_id] for paper_id in dict.fromkeys(parsed) if paper_id in links
    }


@router.get("/api/v1/water-bodies/{body_id}/temporal", response_class=JSONResponse)
def water_body_temporal_v1(
    body_id: int,
    property_key: str = Query(default="", alias="property"),
    from_year: int | None = Query(default=None, ge=1900, le=2199),
    to_year: int | None = Query(default=None, ge=1900, le=2199),
    limit: int = Query(default=300, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Dated trend points; every point is one evidence row, never averaged.

    Same-year distinct values stay separate points and are flagged
    ``is_conflict``. Undated rows are counted, not charted.

    Raises:
        HTTPException: 404 unknown body, 422 inverted year range.
    """
    if from_year is not None and to_year is not None and from_year > to_year:
        raise HTTPException(status_code=422, detail="from_year > to_year")
    snapshot, query_hash, generated_at = _page_meta(
        {
            "endpoint": "water-bodies/temporal",
            "body_id": body_id,
            "property": property_key,
            "from_year": from_year,
            "to_year": to_year,
            "limit": limit,
        }
    )
    observation_filter, observation_params = _observation_filter("m")
    clauses = [observation_filter, "m.water_body_id = ?", "m.value_si IS NOT NULL"]
    params: list = [*observation_params, body_id]
    marks = ",".join("?" for _ in TREND_PROPERTIES)
    if property_key:
        clauses.append("m.property_key = ?")
        params.append(property_key)
    else:
        clauses.append(f"m.property_key IN ({marks})")
        params.extend(TREND_PROPERTIES)
    if from_year is not None:
        clauses.append("CAST(trim(m.time_start) AS INTEGER) >= ?")
        params.append(from_year)
    if to_year is not None:
        clauses.append("CAST(trim(m.time_start) AS INTEGER) <= ?")
        params.append(to_year)
    where_all = " AND ".join(clauses)
    with _session() as conn:
        _require_body(conn, body_id)
        total = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {where_all}", params
        ).fetchone()[0]
        dated_total = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {where_all} AND {_DATED}", params
        ).fetchone()[0]
        conflicts = _conflict_map(conn, body_id, observation_filter, observation_params)
        rows = conn.execute(
            "SELECT m.id, m.paper_id, m.property_key, m.value_si, m.unit_si,"
            " CAST(trim(m.time_start) AS INTEGER) AS year, m.page_no, m.quote_span,"
            " m.extraction_method, m.confidence, a.title"
            " FROM measurements m JOIN articles a ON a.id = m.paper_id"
            f" WHERE {where_all} AND {_DATED}"
            " ORDER BY m.property_key, m.unit_si, year, m.id LIMIT ?",
            (*params, limit),
        ).fetchall()
    facets: dict[tuple, list[dict]] = {}
    for row in rows:
        item = _evidence(dict(row))
        key = (item["property_key"], item["unit_si"] or "")
        n_distinct = conflicts.get((key[0], key[1], item["year"]))
        item["is_conflict"] = n_distinct is not None
        item["group_n_distinct_values"] = n_distinct
        facets.setdefault(key, []).append(item)
    with _session() as conn:
        _attach_article_links(conn, [item for items in facets.values() for item in items])
    groups = [
        {"property_key": k[0], "unit_si": k[1], "points": v, "point_count": len(v)}
        for k, v in sorted(facets.items())
    ]
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "water_body_id": body_id,
        "properties": [property_key] if property_key else list(TREND_PROPERTIES),
        "total_count": dated_total,
        "undated_count": total - dated_total,
        "returned_count": len(rows),
        "truncated": len(rows) < dated_total,
        "groups": groups,
        "threshold_bands": list(PRESENTATION_BANDS),
        "notes": "her nokta tek makale satırıdır; aynı yıl çelişkileri ortalanmaz, ayrı nokta durur",
    }


@router.get("/api/v1/water-bodies/{body_id}/depth-profile", response_class=JSONResponse)
def water_body_depth_profile_v1(
    body_id: int,
    property_key: str = Query(default="temperature", alias="property"),
    limit: int = Query(default=300, ge=1, le=API_MAX_LIMIT),
) -> dict:
    """Depth-linked points only (ADR olcum-derinlik-bagi); depth never inferred.

    A point exists only when the stored ``depth_measurement_id`` link joins a
    depth row in metres. Depth bands are presentation labels derived from
    depth alone; they are not measured stratification evidence.

    Raises:
        HTTPException: 404 unknown body.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {
            "endpoint": "water-bodies/depth-profile",
            "body_id": body_id,
            "property": property_key,
            "limit": limit,
        }
    )
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        _require_body(conn, body_id)
        base = (
            "FROM measurements m JOIN measurements d ON d.id = m.depth_measurement_id"
            " JOIN articles a ON a.id = m.paper_id"
            f" WHERE m.water_body_id=? AND m.property_key=? AND m.value_si IS NOT NULL"
            f" AND {observation_filter}"
            " AND d.property_key='depth' AND d.unit_si='m' AND d.value_si>0"
        )
        total = conn.execute(
            f"SELECT COUNT(*) {base}", (body_id, property_key, *observation_params)
        ).fetchone()[0]
        over = conn.execute(
            f"SELECT COUNT(*) {base} AND d.value_si>1000",
            (body_id, property_key, *observation_params),
        ).fetchone()[0]
        rows = conn.execute(
            "SELECT m.id, m.paper_id, m.property_key, m.value_si, m.unit_si,"
            " m.time_start, m.page_no, m.quote_span, m.extraction_method, m.confidence,"
            " a.title, d.value_si AS depth_m, d.page_no AS depth_page_no,"
            " d.quote_span AS depth_quote_span, d.extraction_method AS depth_extraction_method"
            f" {base} AND d.value_si<=1000 ORDER BY d.value_si, m.id LIMIT ?",
            (body_id, property_key, *observation_params, limit),
        ).fetchall()
    points = []
    for row in rows:
        item = _evidence(dict(row))
        depth_m = float(item.pop("depth_m"))
        item["depth_m"] = depth_m
        if depth_m <= 10:
            item["depth_band"], item["depth_band_label"] = (
                "epilimnion_araligi",
                "Epilimnion aralığı",
            )
        elif depth_m <= 30:
            item["depth_band"], item["depth_band_label"] = "orta_derinlik", "Orta derinlik"
        else:
            item["depth_band"], item["depth_band_label"] = (
                "hipolimnion_araligi",
                "Hipolimnion aralığı",
            )
        points.append(item)
    with _session() as conn:
        _attach_article_links(conn, points)
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "water_body_id": body_id,
        "property_key": property_key,
        "total_count": total - over,
        "excluded_over_1000m_count": over,
        "returned_count": len(points),
        "truncated": len(points) < total - over,
        "points": points,
        "stratum_note": "derinlik bandı etiketi yalnız derinlik değerinden türetilen sunum etiketidir; ölçülen tabakalaşma (termoklin) kanıtı değildir",
        "link_note": "yalnız depth_measurement_id bağı kurulu satırlar; bağsız ölçümlerde derinlik varsayılmaz",
    }


@router.get("/api/v1/measurements/{measurement_id}/provenance", response_class=JSONResponse)
def measurement_provenance_v1(measurement_id: int) -> dict:
    """One measurement's full evidence chain plus conflicting peers side by side.

    Peers share body+property+unit+time_start and stay separate rows; a peer
    with a different value is labelled ``çelişkili``, never merged/averaged.

    Raises:
        HTTPException: 404 when the measurement or its evidence is missing.
    """
    snapshot, query_hash, generated_at = _page_meta(
        {"endpoint": "measurements/provenance", "id": measurement_id}
    )
    with _session() as conn:
        row = conn.execute(
            f"SELECT {_MEAS_COLS} FROM measurements m WHERE m.id=?", (measurement_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="measurement not found")
        item = _evidence(dict(row))
        if not (
            item["paper_id"]
            and item["page_no"]
            and item["page_no"] > 0
            and (item["quote_span"] or "").strip()
            and (item["extraction_method"] or "").strip()
        ):
            raise HTTPException(status_code=404, detail="evidence chain incomplete")
        article = conn.execute(
            "SELECT a.id AS paper_id, a.title, a.publication_date, a.doi,"
            " j.short_name AS journal FROM articles a"
            " LEFT JOIN journals j ON j.id = a.journal_id WHERE a.id=?",
            (item["paper_id"],),
        ).fetchone()
        depth_evidence = None
        if item["water_body_id"] is not None:
            drow = conn.execute(
                "SELECT d.id, d.paper_id, d.value_si, d.unit_si, d.page_no,"
                " d.quote_span, d.extraction_method FROM measurements d"
                " JOIN measurements m ON m.depth_measurement_id = d.id WHERE m.id=?",
                (measurement_id,),
            ).fetchone()
            depth_evidence = dict(drow) if drow is not None else None
        observation_filter, observation_params = _observation_filter("m")
        peers = []
        if item["water_body_id"] is not None:
            peer_rows = conn.execute(
                "SELECT m.id, m.paper_id, m.water_body_id, m.property_key, m.value,"
                " m.unit_raw, m.value_si, m.unit_si, m.time_start, m.page_no,"
                " m.quote_span, m.extraction_method, m.confidence"
                " FROM measurements m"
                f" WHERE m.water_body_id=? AND m.property_key=?"
                " AND COALESCE(m.unit_si,'')=COALESCE(?, '')"
                " AND m.time_start IS ? AND m.id != ?"
                f" AND {observation_filter} ORDER BY m.id LIMIT 21",
                (
                    item["water_body_id"],
                    item["property_key"],
                    item["unit_si"],
                    item["time_start"],
                    measurement_id,
                    *observation_params,
                ),
            ).fetchall()
            for prow in peer_rows[:20]:
                peer = _evidence(dict(prow))
                peer["relation"] = (
                    "aynı değer, ayrı kaynak"
                    if peer["value_si"] == item["value_si"]
                    else "çelişkili değer"
                )
                peers.append(peer)
            peer_truncated = len(peer_rows) > 20
        else:
            peer_truncated = False
        _attach_article_links(
            conn,
            [item, *peers, *([depth_evidence] if depth_evidence is not None else [])],
        )
        article_links = _article_link_map(conn, [int(item["paper_id"])]).get(
            int(item["paper_id"]), {}
        )
    article_dict = dict(article) if article is not None else {"paper_id": item["paper_id"]}
    article_dict["pdf_url"] = article_links.get("pdf_url")
    article_dict["dergipark_url"] = article_links.get("dergipark_url")
    article_dict["doi_url"] = article_links.get("doi_url")
    pub = article_dict.get("publication_date") or ""
    article_dict["year"] = int(pub[:4]) if len(pub) >= 4 and pub[:4].isdigit() else None
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "measurement": item,
        "article": article_dict,
        "depth_evidence": depth_evidence,
        "peers": peers,
        "peer_count": len(peers),
        "peers_truncated": peer_truncated,
        "note": "çelişen değerler ayrı satır durur; ortalanmaz",
    }


def _contradiction_group_count(conn, body_ids: list[int] | None = None) -> int:
    """Count (body, property, unit, time) groups with >1 distinct value."""
    observation_filter, observation_params = _observation_filter("m")
    clause = ""
    params: list = list(observation_params)
    if body_ids:
        marks = ",".join("?" for _ in body_ids)
        clause = f" AND m.water_body_id IN ({marks})"
        params.extend(body_ids)
    row = conn.execute(
        "SELECT COUNT(*) FROM (SELECT 1 FROM measurements m"
        f" WHERE {observation_filter} AND m.water_body_id IS NOT NULL"
        f" AND m.value_si IS NOT NULL{clause}"
        " GROUP BY m.water_body_id, m.property_key, m.unit_si, m.time_start"
        " HAVING COUNT(DISTINCT m.value_si) > 1)",
        params,
    ).fetchone()
    return int(row[0])


@router.get("/api/v1/atlas/overview", response_class=JSONResponse)
def atlas_overview_v1() -> dict:
    """KPI totals, yearly observation counts and top properties (bounded)."""
    snapshot, query_hash, generated_at = _page_meta({"endpoint": "atlas/overview"})
    observation_filter, observation_params = _observation_filter("m")
    with _session() as conn:
        bodies = conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0]
        articles = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        observations = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {observation_filter}",
            observation_params,
        ).fetchone()[0]
        dated = conn.execute(
            f"SELECT COUNT(*) FROM measurements m WHERE {observation_filter} AND {_DATED}",
            observation_params,
        ).fetchone()[0]
        regulatory = conn.execute(
            "SELECT COUNT(*) FROM measurements WHERE measurement_kind='regulatory_limit' AND page_no>0"
        ).fetchone()[0]
        contradictions = _contradiction_group_count(conn)
        yearly = [
            {"year": r[0], "count": r[1]}
            for r in conn.execute(
                "SELECT CAST(trim(m.time_start) AS INTEGER) AS yr, COUNT(*) AS n"
                f" FROM measurements m WHERE {observation_filter} AND {_DATED}"
                " GROUP BY yr ORDER BY yr DESC LIMIT 30",
                observation_params,
            ).fetchall()
        ]
        yearly.reverse()
        by_property = [
            dict(r)
            for r in conn.execute(
                "SELECT m.property_key, COUNT(*) AS n, COUNT(DISTINCT m.paper_id) AS n_papers"
                f" FROM measurements m WHERE {observation_filter}"
                " GROUP BY m.property_key ORDER BY n DESC, m.property_key LIMIT 12",
                observation_params,
            ).fetchall()
        ]
        featured = [
            dict(r)
            for r in conn.execute(
                "SELECT w.id, w.name_tr, w.type, w.basin, w.lat, w.lon, w.area_km2,"
                " COUNT(m.id) AS observation_count, COUNT(DISTINCT m.paper_id) AS paper_count,"
                " MAX(CAST(m.time_start AS INTEGER)) AS last_year"
                " FROM water_bodies w JOIN measurements m ON m.water_body_id=w.id"
                f" AND {observation_filter}"
                " GROUP BY w.id ORDER BY observation_count DESC, w.id LIMIT 12",
                observation_params,
            ).fetchall()
        ]
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "counts": {
            "water_bodies": bodies,
            "articles": articles,
            "observations": observations,
            "dated_observations": dated,
            "regulatory_limits": regulatory,
            "contradiction_groups": contradictions,
        },
        "yearly_observation_counts": yearly,
        "by_property": by_property,
        "featured": featured,
        "notes": "sayımlar kanıt kapısından geçen satırlardandır; çelişki grupları ortalanmış değer değil ayrı satır sayısıdır",
    }


@router.get("/api/v1/atlas/coverage", response_class=JSONResponse)
def atlas_coverage_v1(
    limit: int = Query(default=24, ge=1, le=50),
) -> dict:
    """Coverage matrix: top bodies x curated properties (counts only).

    Cells carry observation/paper counts and contradiction-group counts;
    values themselves are never aggregated across sources here.
    """
    snapshot, query_hash, generated_at = _page_meta({"endpoint": "atlas/coverage", "limit": limit})
    observation_filter, observation_params = _observation_filter("m")
    marks = ",".join("?" for _ in TREND_PROPERTIES)
    with _session() as conn:
        bodies = [
            dict(r)
            for r in conn.execute(
                "SELECT w.id, w.name_tr, w.type, w.basin,"
                " COUNT(m.id) AS observation_count FROM water_bodies w"
                f" JOIN measurements m ON m.water_body_id=w.id AND {observation_filter}"
                " GROUP BY w.id ORDER BY observation_count DESC, w.id LIMIT ?",
                (*observation_params, limit),
            ).fetchall()
        ]
        ids = [b["id"] for b in bodies]
        cells: dict[tuple[int, str], dict] = {}
        if ids:
            id_marks = ",".join("?" for _ in ids)
            for r in conn.execute(
                "SELECT m.water_body_id, m.property_key, COUNT(*) AS n,"
                " COUNT(DISTINCT m.paper_id) AS n_papers,"
                " MIN(CAST(m.time_start AS INTEGER)) AS first_year,"
                " MAX(CAST(m.time_start AS INTEGER)) AS last_year"
                f" FROM measurements m WHERE {observation_filter}"
                f" AND m.water_body_id IN ({id_marks}) AND m.property_key IN ({marks})"
                " GROUP BY m.water_body_id, m.property_key",
                (*observation_params, *ids, *TREND_PROPERTIES),
            ).fetchall():
                cells[(r["water_body_id"], r["property_key"])] = {
                    "water_body_id": r["water_body_id"],
                    "property_key": r["property_key"],
                    "n": r["n"],
                    "n_papers": r["n_papers"],
                    "first_year": r["first_year"],
                    "last_year": r["last_year"],
                    "contradiction_groups": 0,
                }
            for r in conn.execute(
                "SELECT water_body_id, property_key, COUNT(*) AS groups FROM ("
                " SELECT m.water_body_id, m.property_key FROM measurements m"
                f" WHERE {observation_filter} AND m.value_si IS NOT NULL"
                f" AND m.water_body_id IN ({id_marks}) AND m.property_key IN ({marks})"
                " GROUP BY m.water_body_id, m.property_key, m.unit_si, m.time_start"
                " HAVING COUNT(DISTINCT m.value_si) > 1)"
                " GROUP BY water_body_id, property_key",
                (*observation_params, *ids, *TREND_PROPERTIES),
            ).fetchall():
                cell = cells.get((r["water_body_id"], r["property_key"]))
                if cell is not None:
                    cell["contradiction_groups"] = r["groups"]
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "properties": list(TREND_PROPERTIES),
        "bodies": bodies,
        "cells": list(cells.values()),
        "notes": "hücre = gözlem ve kaynak sayısı; değer ortalaması yok",
    }


@router.get("/api/v1/atlas/compare", response_class=JSONResponse)
def atlas_compare_v1(
    bodies: str = Query(..., description="Comma-separated water-body IDs (2-6)"),
    property_key: str = Query(default="temperature", alias="property"),
) -> dict:
    """Multi-lake comparison facets: ranges/counts only, never averaged values.

    Each body keeps its own unit facet with min/max/counts/paper counts,
    contradiction-group counts and yearly observation counts (for sparklines
    of counts, not values).

    Raises:
        HTTPException: 404 unknown body, 422 invalid body set.
    """
    try:
        body_ids = [int(p) for p in bodies.split(",") if p.strip()]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="geçersiz varlık kimliği") from exc
    if not 2 <= len(body_ids) <= 6 or len(set(body_ids)) != len(body_ids):
        raise HTTPException(
            status_code=422, detail="karşılaştırma için 2-6 farklı su varlığı gerekir"
        )
    if not property_key.strip():
        raise HTTPException(status_code=422, detail="property gerekli")
    snapshot, query_hash, generated_at = _page_meta(
        {"endpoint": "atlas/compare", "bodies": body_ids, "property": property_key}
    )
    observation_filter, observation_params = _observation_filter("m")
    id_marks = ",".join("?" for _ in body_ids)
    with _session() as conn:
        names = {
            r[0]: r[1]
            for r in conn.execute(
                f"SELECT id, name_tr FROM water_bodies WHERE id IN ({id_marks})", body_ids
            )
        }
        if set(names) != set(body_ids):
            raise HTTPException(status_code=404, detail="Bilinmeyen su varlığı")
        facets = {}
        for r in conn.execute(
            "SELECT m.water_body_id, m.property_key, COALESCE(m.unit_si,'') AS unit_si,"
            " COUNT(*) AS n, COUNT(DISTINCT m.paper_id) AS n_papers,"
            " COUNT(DISTINCT m.value_si) AS n_distinct_values,"
            " MIN(m.value_si) AS min_value, MAX(m.value_si) AS max_value,"
            " MIN(CAST(m.time_start AS INTEGER)) AS first_year,"
            " MAX(CAST(m.time_start AS INTEGER)) AS last_year"
            f" FROM measurements m WHERE {observation_filter}"
            f" AND m.water_body_id IN ({id_marks}) AND m.property_key=?"
            " GROUP BY m.water_body_id, m.property_key, m.unit_si"
            " ORDER BY m.water_body_id, m.unit_si",
            (*observation_params, *body_ids, property_key),
        ).fetchall():
            facets.setdefault(r["water_body_id"], []).append(
                {
                    "unit_si": r["unit_si"],
                    "n": r["n"],
                    "n_papers": r["n_papers"],
                    "n_distinct_values": r["n_distinct_values"],
                    "min_value": r["min_value"],
                    "max_value": r["max_value"],
                    "first_year": r["first_year"],
                    "last_year": r["last_year"],
                    "contradiction_groups": 0,
                }
            )
        contra = {
            (r["water_body_id"], r["unit_si"] or ""): r["groups"]
            for r in conn.execute(
                "SELECT m.water_body_id, m.unit_si, COUNT(*) AS groups"
                " FROM measurements m"
                f" WHERE {observation_filter} AND m.value_si IS NOT NULL"
                f" AND m.water_body_id IN ({id_marks}) AND m.property_key=?"
                " GROUP BY m.water_body_id, m.unit_si, m.time_start"
                " HAVING COUNT(DISTINCT m.value_si) > 1",
                (*observation_params, *body_ids, property_key),
            ).fetchall()
        }
        yearly_by_body: dict[int, list[dict]] = {bid: [] for bid in body_ids}
        for r in conn.execute(
            "SELECT m.water_body_id, CAST(trim(m.time_start) AS INTEGER) AS yr, COUNT(*) AS n"
            f" FROM measurements m WHERE {observation_filter} AND {_DATED}"
            f" AND m.water_body_id IN ({id_marks}) AND m.property_key=?"
            " GROUP BY m.water_body_id, yr ORDER BY yr",
            (*observation_params, *body_ids, property_key),
        ).fetchall():
            yearly_by_body[r["water_body_id"]].append({"year": r["yr"], "count": r["n"]})
    bodies_out = []
    for bid in body_ids:
        for facet in facets.get(bid, []):
            facet["contradiction_groups"] = contra.get((bid, facet["unit_si"]), 0)
        bodies_out.append(
            {
                "id": bid,
                "name_tr": names[bid],
                "facets": facets.get(bid, []),
                "yearly_counts": yearly_by_body[bid],
            }
        )
    return {
        "data_snapshot_hash": snapshot,
        "query_hash": query_hash,
        "generated_at": generated_at,
        "property_key": property_key,
        "bodies": bodies_out,
        "notes": "min/maks aralığı ve sayımlar; kaynaklar arası ortalama yok. Yıllık seri değer değil gözlem sayısıdır.",
    }
