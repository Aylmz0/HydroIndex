"""Tests for reader pages, trend explanations and the OCR operator queue."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "reader.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (1, 'Van Gölü', 'lake', 'Van')"
    )
    rows = [
        (1, 1, 8.0, 8.0, "2001", "pattern-v1"),
        (1, 1, 9.0, 9.0, "2002", "pattern-v1"),
        (1, 1, 10.0, 10.0, "2003", "pattern-v1"),
        (1, 1, 10.0, 10.0, "2004", "pattern-v1"),
        (1, 1, 12.0, 12.0, "2004", "pattern-v1"),
        (1, 1, 5.0, 5.0, "2005", "ocr-v1"),
    ]
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (?, ?, 'ph', ?, '', ?, '', ?, 3, 'pH alıntı', 0.9, ?)",
        rows,
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "reader-snapshot")
    return TestClient(app_module.app)


def test_reader_pages_render_accessible_content(client):
    cards = client.get("/kartlar")
    assert cards.status_code == 200
    assert "Eğirdir" in cards.text
    assert "inceleme durumu" in cards.text
    glossary = client.get("/sozluk")
    assert glossary.status_code == 200
    assert "gözlem ölçümü" in glossary.text
    assert "düzenleyici sınır" in glossary.text
    lesson = client.get("/egitim")
    assert lesson.status_code == 200
    assert "card-cozunmus-oksijen" in lesson.text


def test_quiz_route_is_removed(client):
    """Gamified quiz content has no place in the scientific atlas."""
    assert client.get("/quiz").status_code == 404


def test_method_and_license_pages_carry_snapshot_and_local_assets(client):
    method = client.get("/yontem")
    assert "reader-snapshot" in method.text
    assert "Çelişen kaynaklar ortalanmaz" in method.text
    licenses = client.get("/lisanslar")
    assert licenses.status_code == 200
    assert "Leaflet" in licenses.text or "HTMX" in licenses.text
    assert '<script src="http' not in method.text
    assert 'href="https://fonts' not in method.text


def test_default_db_path_points_to_hydroindex_production_copy(monkeypatch):
    """The panel default is the canonical DB, not a legacy internship file."""
    from hydroindex_web.deps import _db_path

    monkeypatch.delenv("HYDROINDEX_DB", raising=False)
    path = _db_path()
    assert path.name == "HydroIndex.sqlite"
    assert path.parent.name == "data"
    assert "Sobiad" not in str(path)


def test_security_headers_and_asset_cache(client):
    """Every response gets CSP and nosniff; local assets get cache headers."""
    page = client.get("/")
    assert page.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert "style-src 'self' 'unsafe-inline'" in page.headers["Content-Security-Policy"]
    assert page.headers["Referrer-Policy"] == "no-referrer"
    asset = client.get("/assets/panel.css")
    assert asset.status_code == 200
    assert "max-age=3600" in asset.headers["Cache-Control"]


def test_accessibility_regressions_stay_fixed(client):
    """Selects carry names and every page has a language and a title."""
    waters = client.get("/sular").text
    assert "aria-label='Su türü'" in waters
    assert "aria-label='Su varlığı adı ara'" in waters
    for route in ("/senaryolar", "/sozluk"):
        page = client.get(route).text
        assert '<html lang="tr">' in page
        assert "<title>" in page


def test_robots_and_sitemap_expose_canonical_reader_routes(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Disallow: /tr/search" in robots.text
    sitemap = client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "/sozluk" in sitemap.text
    assert "application/xml" in sitemap.headers["content-type"]


def test_trend_excludes_conflicting_year_and_reports_ci(client):
    response = client.get("/api/v1/trends?body_id=1&property=ph")
    assert response.status_code == 200
    payload = response.json()
    assert payload["data_snapshot_hash"] == "reader-snapshot"
    assert payload["sufficient"] is True
    assert 2004 in payload["conflict_years"]
    assert payload["n_years"] == 4
    assert payload["slope_ci95"][0] <= payload["sens_slope_per_year"] <= payload["slope_ci95"][1]
    assert "p_value" in payload


def test_trend_reports_insufficient_data_without_inventing_values(client):
    payload = client.get("/api/v1/trends?body_id=1&property=missing").json()
    assert payload["sufficient"] is False
    assert payload["n_years"] == 0
    assert "trend" not in payload or payload["trend"] == "insufficient"


def test_ocr_queue_is_bounded_and_read_only(client):
    payload = client.get("/api/v1/ocr-queue").json()
    assert payload["automatic_ocr"] is False
    assert payload["count"] == 1
    assert payload["rows"][0]["extraction_method"] == "ocr-v1"


def test_geometry_api_is_read_only_licensed_and_bbox_bounded(client, tmp_path, monkeypatch):
    """Geometry features carry licence and source hash; centre point is not geometry."""
    from hydroindex_geometry import geometry_issues
    from hydroindex_geometry.model import GeometryRecord
    from hydroindex_geometry.sqlite_meta import CREATE_GEOMETRY_SQL, insert_geometries

    geometry_db = tmp_path / "geo.sqlite"
    connection = sqlite3.connect(geometry_db)
    for statement in CREATE_GEOMETRY_SQL:
        connection.execute(statement)
    record = GeometryRecord(
        water_body_id="1",
        source_id="osm-tr",
        license_id="ODbL-1.0",
        attribution="OSM contributors",
        source_sha256="a" * 64,
        geometry_type="Polygon",
        geometry_wkt="POLYGON ((42 38, 43 38, 43 39, 42 38))",
        match_method="explicit_id",
        confidence=0.9,
        bbox=(42.0, 38.0, 43.0, 39.0),
    )
    assert geometry_issues(record) == ()
    insert_geometries(connection, [record])
    connection.commit()
    connection.close()
    monkeypatch.setenv("HYDROINDEX_GEOMETRY_DB", str(geometry_db))
    payload = client.get("/api/v1/geometries").json()
    assert payload["center_points_are_measurements"] is False
    assert len(payload["features"]) == 1
    feature = payload["features"][0]
    assert feature["properties"]["license_id"] == "ODbL-1.0"
    assert feature["properties"]["source_sha256"] == "a" * 64
    assert feature["geometry"]["type"] == "Polygon"
    inside = client.get("/api/v1/geometries?bbox=40,37,44,40").json()
    outside = client.get("/api/v1/geometries?bbox=30,30,31,31").json()
    assert len(inside["features"]) == 1
    assert len(outside["features"]) == 0


def test_ecology_section_reports_data_gap_when_no_ecology_db(client, monkeypatch):
    monkeypatch.delenv("HYDROINDEX_ECOLOGY_DB", raising=False)
    body = client.get("/ekoloji/1").text
    assert "kanıt yok" in body or "bağlı değil" in body
    assert "kanıtlamaz" in body
