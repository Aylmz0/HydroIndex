"""Tests for the extraction runner (stub extractor, temp DB)."""

import json
from pathlib import Path

import polars as pl
from hydroindex_core.filenames import pdf_filename as _canonical_name
from hydroindex_extract.cli import _db_entries, run_extraction
from src.storage import init_db
from src.utils import pdf_filename as _miner_name


def _db(tmp_path):
    conn = init_db(tmp_path / "t.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, is_water_candidate) VALUES "
        "(1, 'Göl', 'oai:d/article/1', 1)"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, is_water_candidate) VALUES "
        "(1, 'Hukuk', 'oai:d/article/2', 1)"
    )
    conn.commit()
    return conn


class _StubExtractor:
    def extract(self, pdf, article_id):
        if "article_1" in str(pdf):
            return [
                {
                    "article_id": article_id,
                    "page_no": 2,
                    "char_start": 0,
                    "char_end": 9,
                    "text": "Van Gölü suyu",
                }
            ]
        raise ValueError("unparseable")


def _run(conn, tmp_path):
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir(exist_ok=True)
    (pdf_dir / "oai:d_article_1.pdf").write_bytes(b"%PDF-1.4 x")
    (pdf_dir / "oai:d_article_2.pdf").write_bytes(b"%PDF-1.4 y")
    return run_extraction(conn, pdf_dir, tmp_path / "pages", _StubExtractor())


def test_ocr_queue_loader_groups_pages(tmp_path):
    from hydroindex_extract.cli import _load_ocr_queue

    path = tmp_path / "ocr_queue.jsonl"
    path.write_text(
        '{"oai":"oai:d/article/1","page_no":7,"reason":"garbled"}\n'
        '{"oai":"oai:d/article/1","page_no":8,"reason":"garbled"}\n',
        encoding="utf-8",
    )
    assert _load_ocr_queue(path) == {"oai:d/article/1": {7, 8}}
    assert _load_ocr_queue(None) == {}


def test_pdf_name_rule():
    assert _canonical_name("oai:d/article/1") == "oai:d_article_1.pdf"
    assert _miner_name is _canonical_name


def test_db_entries_read_tables(tmp_path):
    conn = _db(tmp_path)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.commit()
    entries = _db_entries(conn)
    van = [e for e in entries if e["name_tr"] == "Van Gölü"]
    assert len(van) == 1 and van[0]["key"].startswith("wb:")
    conn.close()


def test_run_links_and_parquet(tmp_path):
    conn = _db(tmp_path)
    stats = _run(conn, tmp_path)
    assert stats == {"articles": 1, "pages": 1, "links": 1, "measurements": 0, "failed": 1}
    row = conn.execute(
        "SELECT b.name_tr, l.page_no, l.confidence FROM paper_water_body l "
        "JOIN water_bodies b ON b.id = l.water_body_id"
    ).fetchone()
    assert row == ("Van Gölü", 2, 0.95)
    files = sorted((tmp_path / "pages").glob("batch-*.parquet"))
    assert len(files) == 1
    assert len(pl.read_parquet(files[0])) == 1
    assert list((tmp_path / "pdfs" / "invalid").glob("*.pdf.*"))
    conn.close()


def test_rerun_preserves_metadata_links(tmp_path):
    conn = _db(tmp_path)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no) VALUES (1, 1, NULL)"
    )
    conn.commit()
    _run(conn, tmp_path)
    meta = conn.execute(
        "SELECT COUNT(*) FROM paper_water_body WHERE paper_id=1 AND page_no IS NULL"
    ).fetchone()[0]
    assert meta == 1
    conn.close()


def test_rerun_does_not_duplicate_links(tmp_path):
    conn = _db(tmp_path)
    _run(conn, tmp_path)
    _run(conn, tmp_path)
    total = conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0]
    assert total == 1
    conn.close()


def test_missing_pdf_clears_stale_page_evidence(tmp_path):
    conn = _db(tmp_path)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute("INSERT INTO paper_water_body (paper_id, water_body_id, page_no) VALUES (1, 1, 2)")
    conn.execute("INSERT INTO measurements (paper_id, page_no, quote_span) VALUES (1, 2, 'eski')")
    conn.commit()
    # Only article 2 has a PDF; article 1 is a candidate with none.
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir(exist_ok=True)
    (pdf_dir / "oai:d_article_2.pdf").write_bytes(b"%PDF-1.4 y")
    run_extraction(conn, pdf_dir, tmp_path / "pages", _StubExtractor())
    assert conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 0
    conn.close()


def test_non_candidate_pdf_is_skipped(tmp_path):
    # Scope/conflict gates can unselect a previously downloaded article
    # whose stages were reset; the cursor must not re-process it.
    conn = _db(tmp_path)
    conn.execute(
        "UPDATE articles SET is_water_candidate = 0 WHERE oai_identifier = 'oai:d/article/1'"
    )
    conn.commit()
    stats = _run(conn, tmp_path)
    assert stats == {"articles": 0, "pages": 0, "links": 0, "measurements": 0, "failed": 1}
    row = conn.execute(
        "SELECT extracted_at FROM articles WHERE oai_identifier = 'oai:d/article/1'"
    ).fetchone()
    assert row[0] is None
    conn.close()


def test_regulatory_limits_are_stored_with_their_bounds(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _db(tmp_path)
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    text = (
        "Tablo 1.Sulardaki fiziksel ölçüm sonuçları\n"
        "pH T EC TDS\n"
        "WHO (2011) 600-\n"
        "6.5-8.5\n"
        "1000\n"
        "TS-266 (2005) 650-2500 6.5-9.5\n"
        "Tablo 2.Sulardaki kimyasal ölçüm sonuçları\n"
        "WHO (2011) 200 3000 - - 250 500 -\n"
        "TS-266 (2005) 200 250 250"
    )
    pages = [{"page_no": 6, "text": text, "blocks": json.dumps(blocks)}]
    assert _store_measurements(conn, 1, pages) >= 12
    assert (
        conn.execute(
            "SELECT COUNT(*) FROM measurements WHERE measurement_kind = 'regulatory_limit'"
        ).fetchone()[0]
        == 12
    )
    row = conn.execute(
        "SELECT measurement_kind, standard_body, lower_bound, upper_bound, source_x,"
        " column_key FROM measurements WHERE value = 1575 AND measurement_kind = 'regulatory_limit'"
    ).fetchone()
    assert row == ("regulatory_limit", "TS-266", 650.0, 2500.0, 237.955, "(μS/cm)")
    conn.close()


def test_ocr_override_replaces_native_measurements_for_queued_page(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _db(tmp_path)
    text = (
        "Tuzluluk 0.68 1000 1 ve 0.34 1000 1, tuz miktarı 0.30.1000\n"
        "Her bir hususta yalnız 100 metreye kadar derinlikler\n"
        "100 metre derinliğe kadar\n"
        "Sıcaklık yüzeyde 25 C iken 100 metre"
    )
    metadata = {"artifact_id": "oai:d/article/1:p2:ocr", "status": "ok"}
    pages = [
        {
            "page_no": 2,
            "text": "native text has no usable measurement",
            "blocks": "[]",
            "ocr_text": text,
            "ocr_metadata": json.dumps(metadata),
        }
    ]
    assert _store_measurements(conn, 1, pages) == 5
    rows = conn.execute(
        "SELECT value, unit_si, quote_origin, text_artifact_id, extraction_method,"
        " normalization_rule FROM measurements ORDER BY id"
    ).fetchall()
    assert len(rows) == 5
    assert not conn.execute(
        "SELECT 1 FROM measurements WHERE property_key = 'area' AND unit_si = 'm'"
    ).fetchone()
    assert all(row[2] == "ocr" and row[3] == metadata["artifact_id"] for row in rows)
    assert all(row[4] == "ocr-pattern-v1" for row in rows)
    assert {round(row[0], 2) for row in rows if row[1] == "‰"} == {0.68, 0.34, 0.30}
    assert any(row[5] == "metre-suffix-v1" for row in rows)
    conn.close()


def test_store_rejects_measurement_without_evidence(tmp_path, monkeypatch):
    from hydroindex_extract import measure
    from hydroindex_extract.cli import _store_measurements

    monkeypatch.setattr(
        measure,
        "extract_measurements",
        lambda *args, **kwargs: [
            {
                "property_key": "area",
                "value": 1.0,
                "unit_raw": "m²",
                "unit_si": "m²",
                "value_si": 1.0,
                "uncertainty": None,
                "time_start": None,
                "time_end": None,
                "time_precision": None,
                "page_no": 2,
                "table_ref": None,
                "figure_ref": None,
                "quote_span": "",
                "extraction_method": "",
                "confidence": 0.5,
                "extractor_version": "test",
            }
        ],
    )
    conn = _db(tmp_path)
    pages = [{"page_no": 2, "text": "x", "blocks": "[]"}]
    assert _store_measurements(conn, 1, pages) == 0
    assert conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 0
    row = conn.execute(
        "SELECT quality_issues, classifier_version FROM measurement_quarantine"
    ).fetchone()
    assert json.loads(row[0]) == ["missing_quote", "missing_method"]
    assert row[1] == "measurement-quality-v1"
    conn.close()


def test_store_quarantines_quality_rejections_with_evidence(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _db(tmp_path)
    pages = [{"page_no": 2, "text": "Sıcaklık 5 m olarak verildi.", "blocks": "[]"}]
    assert _store_measurements(conn, 1, pages) == 0
    row = conn.execute(
        "SELECT property_key, unit_raw, unit_si, page_no, quote_span, quality_issues,"
        " classifier_version FROM measurement_quarantine"
    ).fetchone()
    assert row[:5] == ("temperature", "m", "m", 2, "Sıcaklık 5 m olarak verildi.")
    assert json.loads(row[5]) == ["property_unit_mismatch"]
    assert row[6] == "measurement-quality-v1"
    conn.close()


def test_repeated_mentions_of_one_body_keep_attribution(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _db(tmp_path)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.executemany(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no, mention_text)"
        " VALUES (1, 1, 2, ?)",
        [("Van Gölü",), ("Van",)],
    )
    conn.commit()
    pages = [{"page_no": 2, "text": "Van Gölü alanı 656 km².", "blocks": "[]"}]
    assert _store_measurements(conn, 1, pages) == 1
    assert conn.execute("SELECT water_body_id FROM measurements").fetchone()[0] == 1
    conn.close()


def test_measurements_attach_single_page_body(tmp_path):
    from hydroindex_extract.cli import _store_measurements

    conn = _db(tmp_path)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute("INSERT INTO paper_water_body (paper_id, water_body_id, page_no) VALUES (1, 1, 2)")
    conn.commit()
    pages = [
        {"article_id": "oai:d/article/1", "page_no": 2, "text": "Göl alanı 656 km² bulundu."},
        {"article_id": "oai:d/article/1", "page_no": 3, "text": "Derinlik 5 m ölçüldü."},
    ]
    assert _store_measurements(conn, 1, pages) == 2
    rows = conn.execute(
        "SELECT water_body_id, property_key, value_si FROM measurements ORDER BY page_no"
    ).fetchall()
    assert rows[0] == (1, "area", 656_000_000.0)
    assert rows[1][0] is None
    assert rows[1][1:] == ("depth", 5.0)
    conn.close()
