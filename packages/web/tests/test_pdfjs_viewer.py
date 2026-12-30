"""Regression tests for the same-origin PDF.js evidence viewer (issue #2)."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_core.filenames import pdf_filename
from hydroindex_web import app as app_module
from pdf_fixture import build_pdf
from src.storage import init_db

VENDOR = Path(__file__).resolve().parents[1] / "src" / "hydroindex_web" / "static" / "vendor"
PDFJS = VENDOR / "pdfjs"
TARBALL_SHA256 = "7461aefcd27c4ef0dd76f9ca5760f09466eb6b3f934432670c12132e7b3d6faa"


@pytest.fixture
def context(tmp_path, monkeypatch):
    db = tmp_path / "viewer.sqlite"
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
        " VALUES (1, 1, 'area', 656, 'km²', 656000000, 'm²', 2, 'alan 656', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    (pdf_dir / pdf_filename("oai:test/article/1")).write_bytes(
        build_pdf(["Page One Evidence", "Page Two Evidence"])
    )
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_PDF_DIR", str(pdf_dir))
    return TestClient(app_module.app), db, pdf_dir


def test_pdf_viewer_page_is_embedded_and_has_no_inline_script(context):
    client, _, _ = context

    response = client.get("/pdf/1")

    assert response.status_code == 200
    text = response.text
    assert 'id="pdf-viewer"' in text
    assert 'data-pdf-url="/pdf/1/file"' in text
    assert 'id="pdf-canvas"' in text
    assert "metin alternatifi" in text or 'id="pdf-text"' in text
    assert 'type="module" src="/assets/pdfjs/viewer.js"' in text
    assert "PDF dosyasını indir" in text
    assert re.search(r"<script(?![^>]*\bsrc=)", text) is None
    for target in re.findall(r'(?:src|href)="([^"]+)"', text):
        assert target.startswith("/") or target.startswith("#"), target


def test_evidence_links_point_at_embedded_viewer(context):
    client, _, _ = context

    article = client.get("/makaleler/1").text

    assert "href='/pdf/1#page=2'" in article or 'href="/pdf/1#page=2"' in article
    assert "Yerel PDF" in article


def test_raw_pdf_route_keeps_range_nosniff_and_private_cache(context):
    client, _, _ = context

    full = client.get("/pdf/1/file")
    assert full.status_code == 200
    assert full.headers["content-type"] == "application/pdf"
    assert full.headers["cache-control"] == "private, max-age=3600"
    assert full.headers["x-content-type-options"] == "nosniff"

    ranged = client.get("/pdf/1/file", headers={"Range": "bytes=0-9"})
    assert ranged.status_code == 206
    assert ranged.content == b"%PDF-1.4\n%"
    assert "bytes 0-9/" in ranged.headers["content-range"]

    compatibility_range = client.get("/pdf/1", headers={"Range": "bytes=10-19"})
    assert compatibility_range.status_code == 206
    assert "bytes 10-19/" in compatibility_range.headers["content-range"]


def test_pdf_viewer_rejects_missing_local_file(context):
    client, _, pdf_dir = context
    (pdf_dir / pdf_filename("oai:test/article/1")).unlink()

    assert client.get("/pdf/1").status_code == 404
    assert client.get("/pdf/1/file").status_code == 404


def test_csp_allows_only_self_scripts_and_workers(context):
    client, _, _ = context

    for path in ("/", "/pdf/1"):
        csp = client.get(path).headers["content-security-policy"]
        directives = {
            part.strip().split(" ", 1)[0]: part.strip().split(" ", 1)[1]
            for part in csp.split(";")
            if " " in part
        }
        assert directives["script-src"] == "'self'"
        assert directives["worker-src"] == "'self' blob:"
        assert directives["object-src"] == "'none'"
        assert "unsafe-inline" not in directives["script-src"]

    for path in ("/", "/harita", "/sular/1", "/makaleler/1", "/pdf/1"):
        text = client.get(path).text
        assert re.search(r"<script(?![^>]*\bsrc=)", text) is None, path


def test_pdfjs_vendor_manifest_covers_every_file_and_worker_matches():
    manifest = PDFJS / "SHA256SUMS"
    assert manifest.is_file(), "PDF.js SHA256SUMS manifest is missing"

    listed: dict[str, str] = {}
    for line in manifest.read_text(encoding="utf-8").splitlines():
        digest, relative = line.split(maxsplit=1)
        listed[relative.strip()] = digest
    actual_files = {
        str(path.relative_to(PDFJS))
        for path in PDFJS.rglob("*")
        if path.is_file() and path.name != "SHA256SUMS"
    }
    assert set(listed) == actual_files
    for relative, digest in listed.items():
        body = (PDFJS / relative).read_bytes()
        assert hashlib.sha256(body).hexdigest() == digest, relative

    main_version = re.search(
        r"pdfjsVersion = ([0-9]+\.[0-9]+\.[0-9]+)", (PDFJS / "pdf.mjs").read_text()
    )
    worker_version = re.search(
        r"pdfjsVersion = ([0-9]+\.[0-9]+\.[0-9]+)",
        (PDFJS / "pdf.worker.mjs").read_text(),
    )
    assert main_version and worker_version
    assert main_version.group(1) == worker_version.group(1)

    ledger = (VENDOR / "LICENSES.md").read_text(encoding="utf-8")
    assert main_version.group(1) in ledger
    assert TARBALL_SHA256 in ledger
    assert "Apache-2.0" in ledger


def test_pdfjs_assets_are_served_locally_with_expected_types(context):
    client, _, _ = context

    expected = {
        "/assets/pdfjs/viewer.js": "javascript",
        "/assets/pdfjs/viewer.css": "text/css",
        "/assets/vendor/pdfjs/pdf.mjs": "javascript",
        "/assets/vendor/pdfjs/pdf.worker.mjs": "javascript",
        "/assets/vendor/pdfjs/cmaps/Adobe-Japan1-UCS2.bcmap": "octet-stream",
        "/assets/vendor/pdfjs/standard_fonts/FoxitSerif.pfb": "",
        "/assets/vendor/pdfjs/wasm/openjpeg.wasm": "application/wasm",
    }
    for path, mime in expected.items():
        response = client.get(path)
        assert response.status_code == 200, path
        if mime:
            assert mime in response.headers["content-type"], path
