"""Phase 2 schema tests: water bodies, aliases, paper links, seeding."""

import pytest
from hydroindex_core.kb import seed_water_bodies
from src.storage import init_db


@pytest.fixture
def conn():
    c = init_db(":memory:")
    yield c
    c.close()


def test_fresh_db_has_kb_tables(conn):
    tables = {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {"water_bodies", "water_body_aliases", "paper_water_body"} <= tables


def test_seed_loads_bodies_and_aliases(conn):
    stats = seed_water_bodies(conn)
    assert stats["bodies"] >= 40
    assert stats["aliases"] >= 10
    van = conn.execute(
        "SELECT name_en, type, area_km2 FROM water_bodies WHERE name_tr = 'Van Gölü'"
    ).fetchone()
    assert van == ("Lake Van", "lake", 3713.0)


def test_seed_is_idempotent(conn):
    first = seed_water_bodies(conn)
    assert seed_water_bodies(conn) == first


def test_seed_alias_lang(conn):
    seed_water_bodies(conn)
    row = conn.execute("SELECT lang FROM water_body_aliases WHERE alias = 'Black Sea'").fetchone()
    assert row[0] == "en"
    row = conn.execute("SELECT lang FROM water_body_aliases WHERE alias = 'Kuş Gölü'").fetchone()
    assert row[0] == "tr"


def test_paper_water_body_link(conn):
    seed_water_bodies(conn)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) "
        "VALUES (1, 'Göl çalışması', 'oai:x/1')"
    )
    body = conn.execute("SELECT id FROM water_bodies WHERE name_tr='Van Gölü'").fetchone()[0]
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text, "
        "page_no, char_start, char_end, confidence, extraction_method) "
        "VALUES (1, ?, 'Van Gölü', 3, 10, 18, 0.95, 'dict-exact')",
        (body,),
    )
    row = conn.execute(
        "SELECT b.name_tr, l.mention_text, l.confidence FROM paper_water_body l "
        "JOIN water_bodies b ON b.id = l.water_body_id"
    ).fetchone()
    assert row == ("Van Gölü", "Van Gölü", 0.95)
