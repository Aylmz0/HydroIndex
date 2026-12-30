"""Tests for OSM staging merge (synthetic rows, no shapefiles)."""

import sqlite3

from hydroindex_core.osm_merge import merge_entities


def _staging(rows):
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE osm_water (osm_id TEXT, layer TEXT, name TEXT, fclass TEXT,"
        " lon REAL, lat REAL, minlon REAL, minlat REAL, maxlon REAL, maxlat REAL)"
    )
    conn.executemany("INSERT INTO osm_water VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    return conn


def _row(name, fclass, layer="waterways", lon=30.0, lat=40.0, box=0.01):
    return ("1", layer, name, fclass, lon, lat, lon - box, lat - box, lon + box, lat + box)


def test_groups_fragments_and_union_bbox():
    conn = _staging(
        [
            _row("Kızılırmak", "river", lon=34.0),
            _row("Kızılırmak", "river", lon=35.0),
        ]
    )
    stats = merge_entities(conn)
    assert stats["entities"] == 1
    row = conn.execute("SELECT fragments, minlon, maxlon, clon FROM osm_entities").fetchone()
    # Largest fragment represents the group (tie: first wins).
    assert row[0] == 2
    assert (round(row[1], 2), round(row[2], 2), round(row[3], 2)) == (33.99, 34.01, 34.0)


def test_generic_and_infra_dropped():
    conn = _staging(
        [
            _row("Dere", "stream"),
            _row("Gölet", "water", layer="water_a"),
            _row("Sulama Kanalı", "canal"),
            _row("yangın söndürme havuzu", "water", layer="water_a"),
            _row("Van Gölü", "water", layer="water_a"),
        ]
    )
    stats = merge_entities(conn)
    assert stats["entities"] == 1
    assert stats["dropped_generic"] == 2
    assert stats["dropped_infra"] == 2
    assert conn.execute("SELECT name, kind FROM osm_entities").fetchone() == (
        "Van Gölü",
        "lake",
    )


def test_short_and_english_generic_dropped():
    conn = _staging(
        [
            _row("Ark", "stream"),
            _row(",", "stream"),
            _row("Pool", "water", layer="water_a"),
            _row("Büyük", "water", layer="water_a"),
            _row("Aras", "stream"),
        ]
    )
    assert merge_entities(conn)["entities"] == 1
    assert conn.execute("SELECT name FROM osm_entities").fetchone()[0] == "Aras"


def test_same_name_different_kind_stays_split():
    conn = _staging(
        [
            _row("Sakarya", "river"),
            _row("Sakarya", "water", layer="water_a"),
        ]
    )
    assert merge_entities(conn)["entities"] == 2


def test_idempotent_rerun():
    conn = _staging([_row("Van Gölü", "water", layer="water_a")])
    assert merge_entities(conn)["entities"] == 1
    assert merge_entities(conn)["entities"] == 1
