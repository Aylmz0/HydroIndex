"""Phase 1 schema tests: topic columns, harvest_cursors, migrations."""

import sqlite3

import pytest
from src.storage import (
    get_cursor,
    init_db,
    set_cursor,
    set_topic_score,
    water_journals,
)


@pytest.fixture
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def test_fresh_db_has_topic_columns(conn):
    cols = {r[1] for r in conn.execute("PRAGMA table_info(journals)").fetchall()}
    assert {"topic_score", "is_water_journal"} <= cols


def test_fresh_db_has_harvest_cursors(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='harvest_cursors'"
    ).fetchone()
    assert row is not None


def test_migration_adds_columns_to_old_db(tmp_path):
    path = tmp_path / "old.sqlite"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE journals (id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "short_name TEXT UNIQUE NOT NULL, name TEXT)"
    )
    old.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'Eski Dergi')")
    old.commit()
    old.close()

    conn = init_db(path)
    try:
        row = conn.execute(
            "SELECT short_name, name, topic_score, is_water_journal "
            "FROM journals WHERE short_name = 'j1'"
        ).fetchone()
        assert row[:2] == ("j1", "Eski Dergi")
        assert row[2] is None and row[3] is None
        assert (
            conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='harvest_cursors'"
            ).fetchone()
            is not None
        )
    finally:
        conn.close()


def test_cursor_roundtrip(conn):
    jid = conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'Dergi')").lastrowid
    assert get_cursor(conn, jid) is None
    set_cursor(conn, jid, last_token="tok123", last_datestamp="2026-07-06T00:00:00Z")
    cur = get_cursor(conn, jid)
    assert cur["last_token"] == "tok123"
    assert cur["last_datestamp"] == "2026-07-06T00:00:00Z"
    assert cur["status"] == "ok"
    set_cursor(conn, jid, last_token=None, status="token_expired")
    assert get_cursor(conn, jid)["status"] == "token_expired"


def test_cursor_rejects_unknown_status(conn):
    jid = conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'Dergi')").lastrowid
    with pytest.raises(ValueError):
        set_cursor(conn, jid, last_token="t", status="bogus")


def test_topic_score_and_water_selection(conn):
    j1 = conn.execute(
        "INSERT INTO journals (short_name, name) VALUES ('su', 'Su Dergisi')"
    ).lastrowid
    j2 = conn.execute(
        "INSERT INTO journals (short_name, name) VALUES ('hukuk', 'Hukuk Dergisi')"
    ).lastrowid
    set_topic_score(conn, j1, 12.5, True)
    set_topic_score(conn, j2, 0.5, False)
    selected = water_journals(conn)
    assert [j["short_name"] for j in selected] == ["su"]
    assert selected[0]["topic_score"] == 12.5
