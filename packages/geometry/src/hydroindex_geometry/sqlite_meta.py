"""SQLite schema for geometry metadata; no production database is touched."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from hydroindex_geometry.model import GeometryRecord

CREATE_GEOMETRY_SQL = (
    """CREATE TABLE IF NOT EXISTS geometry_metadata (
    water_body_id TEXT NOT NULL,
    source_id TEXT NOT NULL,
    license_id TEXT NOT NULL,
    attribution TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    geometry_type TEXT NOT NULL,
    geometry_wkt TEXT NOT NULL,
    match_method TEXT NOT NULL,
    confidence REAL NOT NULL,
    bbox_west REAL NOT NULL,
    bbox_south REAL NOT NULL,
    bbox_east REAL NOT NULL,
    bbox_north REAL NOT NULL,
    review_status TEXT NOT NULL,
    retrieved_at TEXT NOT NULL,
    PRIMARY KEY (water_body_id, source_id)
)""",
    "CREATE INDEX IF NOT EXISTS idx_geometry_body ON geometry_metadata (water_body_id)",
    "CREATE INDEX IF NOT EXISTS idx_geometry_review ON geometry_metadata (review_status)",
)


def insert_geometries(connection: sqlite3.Connection, records: Iterable[GeometryRecord]) -> int:
    """Insert validated geometry rows into a disposable local database."""
    count = 0
    for record in records:
        connection.execute(
            "INSERT OR REPLACE INTO geometry_metadata VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record.water_body_id,
                record.source_id,
                record.license_id,
                record.attribution,
                record.source_sha256,
                record.geometry_type,
                record.geometry_wkt,
                record.match_method,
                record.confidence,
                *record.bbox,
                record.review_status,
                record.retrieved_at,
            ),
        )
        count += 1
    return count


__all__ = ["CREATE_GEOMETRY_SQL", "insert_geometries"]
