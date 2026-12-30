"""Issue #125: DergiPark/public article link contract and URL allowlist tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from hydroindex_core.filenames import pdf_filename
from hydroindex_web import app as app_module
from hydroindex_web.deps import _article_url, _safe_http_url
from src.storage import init_db


def _measurement(
    conn,
    *,
    paper: int,
    body: int,
    prop: str,
    value: float,
    unit: str,
    page: int,
    quote: str,
    time_start: str = "2005",
    depth_id: int | None = None,
) -> int:
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method, depth_measurement_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?,"
        " 0.9, 'pattern-v1', ?)",
        (paper, body, prop, value, unit, value, unit, time_start, page, quote, depth_id),
    )
    return int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])


@pytest.fixture
def context(tmp_path, monkeypatch):
    db = tmp_path / "links.sqlite"
    pdf_dir = tmp_path / "pdfs"
    pdf_dir.mkdir()
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('limnofish', 'Limnology')")
    conn.executemany(
        "INSERT INTO articles (id, journal_id, title, oai_identifier, doi, pdf_url,"
        " publication_date) VALUES (?, 1, ?, ?, ?, ?, '2020-01-01')",
        [
            (
                1,
                "Van Gölü makalesi",
                "oai:dergipark.org.tr:record/205774",
                "10.1000/van.1",
                "https://dergipark.org.tr/tr/download/article-file/181178",
            ),
            (
                2,
                "DergiPark yazısı (PDF yok)",
                "oai:dergipark.org.tr:article/16260",
                "10.1000/van.2",
                None,
            ),
            (
                3,
                "Bozuk URL'li makale",
                "oai:dergipark.org.tr:article/999",
                None,
                "file:///etc/passwd",
            ),
        ],
    )
    conn.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (1, 'Van Gölü', 'lake', 'Van')"
    )
    depth_1 = _measurement(
        conn, paper=1, body=1, prop="depth", value=20, unit="m", page=4, quote="Derinlik 20 m"
    )
    _measurement(
        conn,
        paper=1,
        body=1,
        prop="temperature",
        value=10,
        unit="°C",
        page=4,
        quote="Sıcaklık 10 °C",
        depth_id=depth_1,
    )
    _measurement(
        conn,
        paper=2,
        body=1,
        prop="temperature",
        value=12,
        unit="°C",
        page=5,
        quote="Sıcaklık 12 °C",
        depth_id=depth_1,
    )
    _measurement(conn, paper=3, body=1, prop="ph", value=8.2, unit="", page=3, quote="pH 8.2")
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_PDF_DIR", str(pdf_dir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "links-snap")
    return TestClient(app_module.app), db, pdf_dir


def test_strict_url_allowlist_and_dergipark_builder() -> None:
    assert _safe_http_url("https://dergipark.org.tr/tr/download/article-file/181178")
    assert _safe_http_url("http://example.org/a.pdf") == "http://example.org/a.pdf"
    for bad in [
        None,
        "",
        "file:///etc/passwd",
        "sqlite://HydroIndex.sqlite#measurements",
        "modeled://model/1",
        "hydroindex-artifact://data/gold/habitat/features.jsonl",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "https://user:pass@example.org/a.pdf",
        "https://example.org/a b.pdf",
        "https://example.org\\evil",
    ]:
        assert _safe_http_url(bad) is None, bad
    assert _article_url("oai:dergipark.org.tr:record/205774", "limnofish") == (
        "https://dergipark.org.tr/tr/pub/limnofish/article/205774"
    )
    assert _article_url("oai:x/42", "bad slug") is None
    assert _article_url("oai:x/..", "journ") is None


def test_articles_links_endpoint_bounded_and_validated(context) -> None:
    client, _db, _pdf = context
    data = client.get("/api/v1/articles/links?ids=1,2,3,999,1").json()
    assert data == {
        "1": {
            "pdf_url": "https://dergipark.org.tr/tr/download/article-file/181178",
            "dergipark_url": "https://dergipark.org.tr/tr/pub/limnofish/article/205774",
            "doi_url": "https://doi.org/10.1000/van.1",
        },
        "2": {
            "pdf_url": None,
            "dergipark_url": "https://dergipark.org.tr/tr/pub/limnofish/article/16260",
            "doi_url": "https://doi.org/10.1000/van.2",
        },
        "3": {
            "pdf_url": None,
            "dergipark_url": "https://dergipark.org.tr/tr/pub/limnofish/article/999",
            "doi_url": None,
        },
    }
    assert client.get("/api/v1/articles/links?ids=").status_code == 422
    assert client.get("/api/v1/articles/links?ids=0").status_code == 422
    assert client.get("/api/v1/articles/links?ids=abc").status_code == 422
    assert client.get("/api/v1/articles/links?ids=1,,2").status_code == 422
    assert client.get("/api/v1/articles/links").status_code == 422
    over_cap = ",".join(str(i) for i in range(1, 102))
    assert client.get(f"/api/v1/articles/links?ids={over_cap}").status_code == 422


def test_evidence_records_carry_public_links_without_local_pdf(context) -> None:
    client, _db, _pdf = context
    # Observations
    observations = client.get("/api/v1/water-bodies/1/observations?property=temperature").json()
    by_paper = {item["paper_id"]: item for item in observations["items"]}
    assert by_paper[1]["pdf_url"] == (
        "https://dergipark.org.tr/tr/download/article-file/181178#page=4"
    )
    assert by_paper[1]["pdf_present"] is True
    assert by_paper[1]["dergipark_url"] == (
        "https://dergipark.org.tr/tr/pub/limnofish/article/205774"
    )
    assert by_paper[2]["pdf_url"] is None
    assert by_paper[2]["pdf_present"] is False
    assert by_paper[2]["dergipark_url"] == (
        "https://dergipark.org.tr/tr/pub/limnofish/article/16260"
    )

    # Conflicts
    conflicts = client.get("/api/v1/water-bodies/1/conflicts").json()
    values = conflicts["conflicts"][0]["values"]
    assert {v["paper_id"]: v["pdf_url"] for v in values}[1] == (
        "https://dergipark.org.tr/tr/download/article-file/181178#page=4"
    )
    assert all("dergipark_url" in v for v in values)

    # Temporal + depth-profile
    temporal = client.get("/api/v1/water-bodies/1/temporal?property=temperature").json()
    points = temporal["groups"][0]["points"]
    assert all("dergipark_url" in p and "pdf_url" in p for p in points)
    depth = client.get("/api/v1/water-bodies/1/depth-profile?property=temperature").json()
    assert all("dergipark_url" in p and "pdf_url" in p for p in depth["points"])

    # Provenance (measurement, article, peers)
    temp_id = by_paper[1]["id"]
    prov = client.get(f"/api/v1/measurements/{temp_id}/provenance").json()
    assert prov["measurement"]["pdf_url"].endswith("181178#page=4")
    assert prov["measurement"]["dergipark_url"].endswith("/article/205774")
    assert prov["article"]["pdf_url"] == (
        "https://dergipark.org.tr/tr/download/article-file/181178"
    )
    assert prov["article"]["dergipark_url"] == (
        "https://dergipark.org.tr/tr/pub/limnofish/article/205774"
    )
    assert all("dergipark_url" in p and "pdf_url" in p for p in prov["peers"])

    # Local-only/legacy pages + biography
    papers = client.get("/api/v1/water-bodies/1/papers").json()["items"]
    paper1 = next(p for p in papers if p["paper_id"] == 1)
    assert paper1["pdf_url"] == "https://dergipark.org.tr/tr/download/article-file/181178"
    assert paper1["dergipark_url"].endswith("/article/205774")

    # Habitat env evidence: unbounded by local PDF; malformed stored URL fails closed
    habitat = client.get("/api/v1/water-bodies/1/habitat/entities/env:ph/evidence").json()
    item = habitat["items"][0]
    assert item["paper_id"] == 3
    assert item["pdf_url"] is None
    assert item["pdf_present"] is False
    assert item["dergipark_url"] == "https://dergipark.org.tr/tr/pub/limnofish/article/999"
    assert item["bibliography"]["pdf_url"] is None


def test_pdf_route_redirects_to_dergipark_when_local_missing(context) -> None:
    client, _db, pdf_dir = context
    response = client.get("/pdf/1", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == (
        "https://dergipark.org.tr/tr/download/article-file/181178"
    )
    article_only = client.get("/pdf/2", follow_redirects=False)
    assert article_only.status_code == 302
    assert article_only.headers["location"] == (
        "https://dergipark.org.tr/tr/pub/limnofish/article/16260"
    )
    assert client.get("/pdf/3", follow_redirects=False).status_code == 302
    assert client.get("/pdf/999", follow_redirects=False).status_code == 404
    assert client.get("/pdf/1/file").status_code == 404
    assert client.get("/pdf/3/file").status_code == 404

    # Local PDF preserved: /pdf/{id} still serves the embedded PDF.js viewer.
    (pdf_dir / pdf_filename("oai:dergipark.org.tr:record/205774")).write_bytes(b"%PDF-1.4 ok")
    local = client.get("/pdf/1", follow_redirects=False)
    assert local.status_code == 200
    assert 'id="pdf-viewer"' in local.text
    raw = client.get("/pdf/1/file")
    assert raw.status_code == 200 and raw.content == b"%PDF-1.4 ok"
