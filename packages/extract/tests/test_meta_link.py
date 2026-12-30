"""Tests for metadata-level water-body association."""

from hydroindex_extract.meta_link import link_metadata
from src.storage import init_db


def _db(tmp_path):
    conn = init_db(tmp_path / "m.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Beyşehir Gölü', 'lake', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, is_water_candidate)"
        " VALUES (1, 'Beyşehir Gölü kirliliği', '[\"göl\"]', 'Beyşehir Gölü suyu incelendi', 1)"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, is_water_candidate)"
        " VALUES (1, 'Hukuk metni', '[\"ceza\"]', 0)"
    )
    conn.commit()
    return conn


def test_links_selected_articles_only(tmp_path):
    conn = _db(tmp_path)
    stats = link_metadata(conn)
    assert stats["articles"] == 1
    assert stats["links"] >= 2  # title full + abstract full
    rows = conn.execute(
        "SELECT paper_id, page_no, mention_text, extraction_method FROM paper_water_body"
        " ORDER BY id"
    ).fetchall()
    assert all(r[0] == 1 and r[1] is None for r in rows)
    methods = {r[3] for r in rows}
    assert "meta-full" in methods
    assert "meta-full-abs" in methods
    conn.close()


def test_idempotent(tmp_path):
    conn = _db(tmp_path)
    link_metadata(conn)
    first = conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0]
    link_metadata(conn)
    second = conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0]
    assert first == second
    conn.close()


def test_page_rows_preserved(tmp_path):
    conn = _db(tmp_path)
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no, extraction_method)"
        " VALUES (1, 1, 3, 'dict-full')"
    )
    conn.commit()
    link_metadata(conn)
    page_rows = conn.execute(
        "SELECT COUNT(*) FROM paper_water_body WHERE page_no IS NOT NULL"
    ).fetchone()[0]
    assert page_rows == 1
    conn.close()


def test_sea_links_need_sea_context(tmp_path):
    # 18 Oct audit: "Doğu Karadeniz Bölgesi" (region) and "Akdeniz
    # iklimi" (climate) linked seas; only real sea phrasing counts.
    conn = init_db(tmp_path / "m.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Akdeniz', 'sea', 'seed')"
    )
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Ege Denizi', 'sea', 'seed')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, is_water_candidate)"
        " VALUES (1, 'Akdeniz iklimi ve tarım', 1)"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, is_water_candidate)"
        " VALUES (1, 'Meriç Nehri Ege Denizi''ne dökülür', 1)"
    )
    conn.commit()
    link_metadata(conn)
    names = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT w.name_tr FROM paper_water_body p"
            " JOIN water_bodies w ON w.id = p.water_body_id"
        )
    }
    assert names == {"Ege Denizi"}
    conn.close()


def test_generated_type_alias_links_english_title(tmp_path):
    # English titles name Turkish lakes by head + "Lake" ("Creeks in
    # Mogan Lake Basin"); the generated alias must reach the entity.
    conn = init_db(tmp_path / "m.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('su', 'Su')")
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Mogan Gölü', 'lake', 'osm')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, is_water_candidate)"
        " VALUES (1, 'Surface Water Quality of Creeks in Mogan Lake Basin', 1)"
    )
    conn.commit()
    link_metadata(conn)
    assert conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0] == 1
    conn.close()
