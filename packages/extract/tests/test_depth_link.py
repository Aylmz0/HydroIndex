"""Depth-link extraction, backfill, and offline migration."""

import sqlite3

import pytest
from hydroindex_core.depth_link import link_depth_measurements
from hydroindex_core.kb import ensure_measurements_schema
from hydroindex_extract.migrate_depth_link import migrate_depth_links
from src.storage import init_db


def _measurement(
    conn,
    measurement_id,
    property_key,
    value_si,
    unit_si,
    page_no,
    table_ref=None,
    measurement_kind="observation",
):
    conn.execute(
        "INSERT INTO measurements (id, paper_id, property_key, value, unit_raw,"
        " unit_si, value_si, page_no, table_ref, quote_span, extraction_method,"
        " measurement_kind) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, 'pattern-v1', ?)",
        (
            measurement_id,
            property_key,
            value_si,
            unit_si,
            unit_si,
            value_si,
            page_no,
            table_ref,
            f"{property_key} {value_si} {unit_si}",
            measurement_kind,
        ),
    )


def _article_db(tmp_path):
    conn = init_db(tmp_path / "depth.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 't')")
    return conn


def test_extraction_links_only_an_unambiguous_same_page_depth(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _article_db(tmp_path)
    pages = [{"page_no": 2, "text": "Sıcaklık 20 °C. Derinlik 5 m.", "blocks": "[]"}]
    assert _store_measurements(conn, 1, pages) == 2
    rows = dict(
        conn.execute("SELECT property_key, depth_measurement_id FROM measurements").fetchall()
    )
    depth_id = conn.execute("SELECT id FROM measurements WHERE property_key = 'depth'").fetchone()[
        0
    ]
    assert rows["depth"] is None
    assert rows["temperature"] == depth_id
    conn.close()


def test_linker_requires_one_depth_candidate_per_page_and_table(tmp_path):
    conn = _article_db(tmp_path)
    # One candidate on this table: both observations link to it.
    _measurement(conn, 1, "depth", 5, "m", 2, "Tablo 1")
    _measurement(conn, 2, "temperature", 20, "°C", 2, "Tablo 1")
    _measurement(conn, 3, "salinity", 1, "‰", 2, "Tablo 1")
    # Two candidates on the same table: ambiguous, so NULL.
    _measurement(conn, 4, "depth", 10, "m", 3, "Tablo 2")
    _measurement(conn, 5, "depth", 20, "m", 3, "Tablo 2")
    _measurement(conn, 6, "temperature", 18, "°C", 3, "Tablo 2")
    # No candidate at all.
    _measurement(conn, 7, "temperature", 16, "°C", 4, "Tablo 3")
    # A same-named table on another page is a different context.
    _measurement(conn, 8, "depth", 8, "m", 5, "Tablo 1")
    _measurement(conn, 9, "temperature", 19, "°C", 5, "Tablo 1")
    conn.commit()

    assert link_depth_measurements(conn) == 3
    links = dict(conn.execute("SELECT id, depth_measurement_id FROM measurements"))
    assert links[2] == 1
    assert links[3] == 1
    assert links[6] is None
    assert links[7] is None
    assert links[9] == 8
    assert links[1] is None and links[4] is None and links[5] is None and links[8] is None
    # Idempotent: every eligible row already carries a link.
    assert link_depth_measurements(conn) == 0
    conn.close()


def test_depth_link_target_must_be_depth_in_metres(tmp_path):
    conn = _article_db(tmp_path)
    _measurement(conn, 1, "temperature", 20, "°C", 2)
    _measurement(conn, 2, "depth", 5, "°C", 2)
    _measurement(conn, 3, "depth", 5, "m", 2)
    conn.commit()
    with pytest.raises(sqlite3.IntegrityError, match="depth measurement in metres"):
        conn.execute("UPDATE measurements SET depth_measurement_id = 1 WHERE id = 3")
    with pytest.raises(sqlite3.IntegrityError, match="depth measurement in metres"):
        conn.execute("UPDATE measurements SET depth_measurement_id = 2 WHERE id = 3")
    conn.execute("UPDATE measurements SET depth_measurement_id = 3 WHERE id = 1")
    conn.close()


def _legacy_db(path):
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE articles (id INTEGER PRIMARY KEY);
        CREATE TABLE measurements (
            id INTEGER PRIMARY KEY, paper_id INTEGER, water_body_id INTEGER,
            property_key TEXT, value REAL, unit_raw TEXT, unit_si TEXT,
            value_si REAL, uncertainty REAL, depth_m REAL, time_start TEXT,
            time_end TEXT, time_precision TEXT, page_no INTEGER, table_ref TEXT,
            figure_ref TEXT, quote_span TEXT, extraction_method TEXT,
            confidence REAL, extractor_version TEXT
        );
        INSERT INTO articles VALUES (1);
        INSERT INTO measurements
            (id, paper_id, property_key, value, unit_raw, unit_si, value_si,
             page_no, table_ref, quote_span, extraction_method)
        VALUES
            (1, 1, 'depth', 5, 'm', 'm', 5, 2, 'Tablo 1', 'Derinlik 5 m', 'pattern-v1'),
            (2, 1, 'temperature', 20, '°C', '°C', 20, 2, 'Tablo 1',
             'Sıcaklık 20 °C', 'pattern-v1'),
            (3, 1, 'depth', 10, 'm', 'm', 10, 3, 'Tablo 2', 'Derinlik 10 m', 'pattern-v1'),
            (4, 1, 'depth', 20, 'm', 'm', 20, 3, 'Tablo 2', 'Derinlik 20 m', 'pattern-v1'),
            (5, 1, 'temperature', 18, '°C', '°C', 18, 3, 'Tablo 2',
             'Sıcaklık 18 °C', 'pattern-v1');
        """
    )
    conn.commit()
    conn.close()


def test_offline_migration_adds_schema_and_backfills_once(tmp_path):
    path = tmp_path / "legacy.sqlite"
    _legacy_db(path)

    dry = migrate_depth_links(path)
    assert dry["applied"] is False
    assert dry["schema_pending"] is True
    assert dry["linked"] == 0
    assert dry["linkable"] == 1

    applied = migrate_depth_links(path, apply=True)
    assert applied["schema_pending"] is True
    assert applied["linked"] == 1
    assert applied["linkable"] == 0

    conn = sqlite3.connect(path)
    assert "depth_measurement_id" in {
        row[1] for row in conn.execute("PRAGMA table_info(measurements)")
    }
    assert (
        conn.execute("SELECT depth_measurement_id FROM measurements WHERE id = 2").fetchone()[0]
        == 1
    )
    assert (
        conn.execute("SELECT depth_measurement_id FROM measurements WHERE id = 5").fetchone()[0]
        is None
    )
    triggers = {
        row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")
    }
    assert "trg_measurements_depth_link" in triggers
    assert "trg_measurements_depth_link_update" in triggers
    conn.close()

    again = migrate_depth_links(path, apply=True)
    assert again["schema_pending"] is False
    assert again["linked"] == 0
    conn = sqlite3.connect(path)
    assert (
        conn.execute("SELECT depth_measurement_id FROM measurements WHERE id = 2").fetchone()[0]
        == 1
    )
    conn.close()


def test_migrated_schema_still_enforces_depth_target(tmp_path):
    path = tmp_path / "legacy.sqlite"
    _legacy_db(path)
    migrate_depth_links(path, apply=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    ensure_measurements_schema(conn)
    with pytest.raises(sqlite3.IntegrityError, match="depth measurement in metres"):
        conn.execute("UPDATE measurements SET depth_measurement_id = 2 WHERE id = 5")
    conn.close()
