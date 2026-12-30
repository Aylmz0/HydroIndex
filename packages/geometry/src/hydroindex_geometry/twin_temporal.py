"""Honest multi-year observation export for the Digital Twin temporal scrubber.

Reads only real dated observation rows from the read-only HydroIndex SQLite
database (`mode=ro`). Missing years are never filled or interpolated, and
modeled/simulated rows are never promoted to observations. Conflicting values
for the same property/unit/year remain separate rows and are flagged, never
averaged. Every in-window observation row is returned: hard payload ceilings
fail loudly instead of silently dropping years or conflicting values.
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Mapping
from typing import Any

from hydroindex_geometry.twin_model import canonical_json_bytes

TEMPORAL_SCHEMA = "hydroindex-twin-temporal/1"
TEMPORAL_SOURCE = "HydroIndex SQLite measurements (read-only mode=ro)"
# Deterministic export ceiling: real observations after this year are withheld
# (mirrors the read-only web API's current-year publishable gate). Rebuild when
# the calendar year advances.
MAX_OBSERVATION_YEAR = 2026
MIN_OBSERVATION_YEAR = 1900
MAX_POINTS_PER_GROUP = 2048
MAX_GROUPS = 64
# Same curated trend properties as the read-only /api/v1/water-bodies/{id}/temporal endpoint.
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
_PROPERTY_LABELS_TR = {
    "temperature": "Sıcaklık",
    "ph": "pH",
    "dissolved_oxygen": "Çözünmüş oksijen",
    "salinity": "Tuzluluk",
    "conductivity": "İletkenlik",
    "chlorophyll_a": "Klorofil-a",
    "nitrogen": "Azot",
    "phosphorus": "Fosfor",
    "turbidity": "Bulanıklık",
    "flow": "Akım",
}
_BASE_FILTER = (
    "measurement_kind = 'observation'"
    " AND paper_id IS NOT NULL"
    " AND page_no > 0"
    " AND trim(COALESCE(quote_span, '')) != ''"
    " AND trim(COALESCE(extraction_method, '')) != ''"
    " AND value_si IS NOT NULL"
    " AND unit_si IS NOT NULL"
    " AND (unit_si != '' OR property_key = 'ph')"
)
_VALID_DATED_FILTER = (
    "length(trim(time_start)) = 4 AND trim(time_start) GLOB '[0-9][0-9][0-9][0-9]'"
)
_DATED_FILTER = f"{_VALID_DATED_FILTER} AND CAST(trim(time_start) AS INTEGER) BETWEEN ? AND ?"


def build_temporal_export(
    conn: sqlite3.Connection,
    water_body_id: int,
    *,
    max_year: int = MAX_OBSERVATION_YEAR,
) -> dict[str, Any]:
    """Build one complete, deterministic temporal observation payload.

    Returns every eligible in-window observation row (no sampling). Hard
    ceilings on group/point counts raise ``ValueError`` instead of silently
    dropping years or conflicting values.

    Args:
        conn: Read-only SQLite connection (`mode=ro`).
        water_body_id: Water body primary key.
        max_year: Inclusive upper observation-year ceiling.

    Returns:
        Dict matching `hydroindex-twin-temporal/1`.
    """
    marks = ",".join("?" for _ in TREND_PROPERTIES)
    where = f"water_body_id = ? AND {_BASE_FILTER} AND property_key IN ({marks})"
    params: list[Any] = [int(water_body_id), *TREND_PROPERTIES]
    total_trend_row = conn.execute(
        f"SELECT COUNT(*) FROM measurements WHERE {where}",
        params,
    ).fetchone()
    total_rows = int(total_trend_row[0] or 0) if total_trend_row is not None else 0
    valid_dated_row = conn.execute(
        f"SELECT COUNT(*) FROM measurements WHERE {where} AND {_VALID_DATED_FILTER}",
        params,
    ).fetchone()
    valid_dated_rows = int(valid_dated_row[0] or 0) if valid_dated_row is not None else 0
    rows_raw = conn.execute(
        "SELECT id AS measurement_id, paper_id, property_key, value_si, unit_si,"
        " CAST(trim(time_start) AS INTEGER) AS year, page_no, quote_span, extraction_method"
        f" FROM measurements WHERE {where} AND {_DATED_FILTER}"
        " ORDER BY property_key, unit_si, year, paper_id, page_no, id",
        (*params, MIN_OBSERVATION_YEAR, max_year),
    ).fetchall()
    dated_total = len(rows_raw)
    undated_count = max(0, total_rows - valid_dated_rows)
    outside_window_count = max(0, valid_dated_rows - dated_total)
    if dated_total == 0:
        return {
            "schema": TEMPORAL_SCHEMA,
            "water_body_id": int(water_body_id),
            "source": TEMPORAL_SOURCE,
            "max_year_included": int(max_year),
            "observed_years": [],
            "year_min": None,
            "year_max": None,
            "total_dated_observations": 0,
            "returned_dated_observations": 0,
            "truncated": False,
            "undated_observation_count": undated_count,
            "outside_year_window_observation_count": outside_window_count,
            "groups": [],
            "notes": (
                "Bu su kütlesi için tarihli yayınlanabilir gözlem satırı yok; "
                "eksik yıllar uydurulmaz ve model/simülasyon gözlem sayılmaz."
            ),
        }

    rows: list[dict[str, Any]] = []
    for raw in rows_raw:
        row = dict(raw)
        row["measurement_id"] = int(row["measurement_id"])
        row["paper_id"] = int(row["paper_id"])
        row["page_no"] = int(row["page_no"])
        row["year"] = int(row["year"])
        row["value_si"] = float(row["value_si"])
        row["unit_si"] = str(row.get("unit_si") or "")
        row["quote_span"] = str(row.get("quote_span") or "")
        row["extraction_method"] = str(row.get("extraction_method") or "")
        rows.append(row)

    # Conflict map: (property, unit, year) -> distinct value count.
    distinct: dict[tuple[str, str, int], set[float]] = {}
    for row in rows:
        key = (str(row["property_key"]), str(row["unit_si"]), int(row["year"]))
        distinct.setdefault(key, set()).add(round(float(row["value_si"]), 6))
    years = sorted({int(row["year"]) for row in rows})

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((str(row["property_key"]), str(row["unit_si"])), []).append(row)
    if len(grouped) > MAX_GROUPS:
        raise ValueError(
            f"temporal export for water_body_id={water_body_id} has {len(grouped)} "
            f"property/unit groups, exceeding hard cap {MAX_GROUPS}"
        )

    groups: list[dict[str, Any]] = []
    returned = 0
    for (property_key, unit_si), group_rows in sorted(grouped.items()):
        if len(group_rows) > MAX_POINTS_PER_GROUP:
            raise ValueError(
                f"temporal export for water_body_id={water_body_id} group "
                f"{property_key}/{unit_si} has {len(group_rows)} rows, exceeding "
                f"hard cap {MAX_POINTS_PER_GROUP}"
            )
        type_key = property_key
        points = []
        for row in group_rows:
            key = (property_key, unit_si, int(row["year"]))
            n_distinct = len(distinct.get(key, set()))
            is_conflict = n_distinct > 1
            points.append(
                {
                    "measurement_id": int(row["measurement_id"]),
                    "year": int(row["year"]),
                    "value_si": float(row["value_si"]),
                    "paper_id": int(row["paper_id"]),
                    "page_no": int(row["page_no"]),
                    "quote_span": str(row["quote_span"]),
                    "extraction_method": str(row["extraction_method"]),
                    "evidence_link": (
                        f"/makaleler/{int(row['paper_id'])}#olcum-{int(row['measurement_id'])}"
                    ),
                    "is_conflict": is_conflict,
                    "group_n_distinct_values": n_distinct,
                }
            )
        returned += len(points)
        groups.append(
            {
                "property_key": property_key,
                "label_tr": _PROPERTY_LABELS_TR.get(type_key, type_key),
                "unit_si": unit_si,
                "total_points": len(group_rows),
                "returned_points": len(points),
                "year_min": min(int(row["year"]) for row in group_rows),
                "year_max": max(int(row["year"]) for row in group_rows),
                "points": points,
            }
        )
    payload: dict[str, Any] = {
        "schema": TEMPORAL_SCHEMA,
        "water_body_id": int(water_body_id),
        "source": TEMPORAL_SOURCE,
        "max_year_included": int(max_year),
        "observed_years": years,
        "year_min": years[0],
        "year_max": years[-1],
        "total_dated_observations": dated_total,
        "returned_dated_observations": returned,
        "truncated": False,
        "undated_observation_count": undated_count,
        "outside_year_window_observation_count": outside_window_count,
        "groups": groups,
        "notes": (
            "Yalnız gerçek tarihli gözlem satırları gösterilir; eksik yıllar boş kalır, "
            "çelişen değerler ortalanmaz, model veya simülasyon gözlem sayılmaz."
        ),
    }
    return payload


def temporal_sha256(payload: Mapping[str, Any]) -> str:
    """Stable SHA-256 of a temporal payload."""
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


__all__ = [
    "MAX_OBSERVATION_YEAR",
    "MAX_POINTS_PER_GROUP",
    "TEMPORAL_SCHEMA",
    "TREND_PROPERTIES",
    "build_temporal_export",
]
