"""Tests for the same-origin, allowlisted PDF evidence route."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_core.filenames import pdf_filename
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def context(tmp_path, monkeypatch):
    db = tmp_path / "pdf.sqlite"
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier, pdf_url) VALUES"
        " (1, 'Göl', 'oai:test/article/1', 'https://example.org/paper.pdf')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 656, 'km²', 656000000, 'm²', 14, 'alan 656', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_PDF_DIR", str(pdf_dir))
    return TestClient(app_module.app), db, pdf_dir


def test_local_pdf_route_serves_allowlisted_file(context):
    client, _, pdf_dir = context
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(b"%PDF-1.4 hydroindex")

    response = client.get("/pdf/1/file")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content == b"%PDF-1.4 hydroindex"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_local_pdf_route_supports_range(context):
    client, _, pdf_dir = context
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(b"%PDF-1.4 hydroindex")

    response = client.get("/pdf/1/file", headers={"Range": "bytes=0-9"})

    assert response.status_code == 206
    assert response.content == b"%PDF-1.4 h"
    assert "bytes 0-9/" in response.headers["content-range"]


def test_local_pdf_route_rejects_unknown_missing_and_traversal(context, tmp_path):
    client, db, pdf_dir = context
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(b"%PDF-1.4 ok")
    assert client.get("/pdf/999").status_code == 404
    assert client.get("/pdf/999/file").status_code == 404

    local_path = pdf_dir / pdf_filename("oai:test/article/1")
    local_path.unlink()
    assert client.get("/pdf/1").status_code == 404
    assert client.get("/pdf/1/file").status_code == 404

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-1.4 outside")
    local_path.symlink_to(outside)
    assert client.get("/pdf/1").status_code == 404
    assert client.get("/pdf/1/file").status_code == 404


def test_article_evidence_links_same_origin_pdf_page(context):
    client, _, pdf_dir = context
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(b"%PDF-1.4 ok")

    text = client.get("/makaleler/1").text

    assert "/pdf/1#page=14" in text
    assert "alan 656" in text
    assert "https://example.org/paper.pdf#page=14" in text


def test_article_without_local_pdf_has_no_broken_link(context):
    client, _, _ = context

    text = client.get("/makaleler/1").text

    assert "/pdf/1" not in text
    assert "https://example.org/paper.pdf#page=14" in text
