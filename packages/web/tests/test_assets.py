"""Tests for local, pinned web assets and the panel design system."""

import hashlib
import re

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "assets.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 656, 'km²', 656000000, 'm²', 14, 'alan 656', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    return TestClient(app_module.app)


def test_panel_uses_local_assets(client):
    for path in ("/", "/sular", "/sular/1", "/harita", "/makaleler/1"):
        text = client.get(path).text
        assert "unpkg.com" not in text
        assert "jsdelivr.net" not in text
    home = client.get("/").text
    assert "/assets/panel.css" in home
    assert "/assets/vendor/htmx.min.js" in home


def test_local_assets_are_served_with_expected_types(client):
    expected = {
        "/assets/panel.css": "text/css",
        "/assets/vendor/htmx.min.js": "javascript",
        "/assets/vendor/leaflet.js": "javascript",
        "/assets/vendor/leaflet.css": "text/css",
        "/assets/vendor/echarts.min.js": "javascript",
        "/assets/fonts/SourceSans3VF-Upright.ttf.woff2": "font/woff2",
    }
    for path, mime in expected.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert mime in response.headers["content-type"], path


def test_panel_uses_local_woff2_font(client):
    home = client.get("/").text
    assert 'rel="preload"' in home
    assert "/assets/fonts/SourceSans3VF-Upright.ttf.woff2" in home
    css = client.get("/assets/panel.css").text
    assert "@font-face" in css
    assert 'font-family: "Source Sans 3"' in css
    assert "font-weight: 200 900" in css
    assert "font-display: swap" in css
    assert 'font-family: "Source Sans 3", system-ui' in css


def test_local_vendor_manifest_records_hashes(client):
    response = client.get("/assets/vendor/LICENSES.md")
    assert response.status_code == 200
    text = response.text
    assert "SHA-256" in text
    for name in ("htmx.min.js", "leaflet.js", "leaflet.css", "echarts.min.js"):
        asset = client.get(f"/assets/vendor/{name}")
        assert asset.status_code == 200
        digest = hashlib.sha256(asset.content).hexdigest()
        assert re.search(rf"`{re.escape(name)}`.*?`{digest}`", text) is not None


def test_local_font_manifest_records_hashes(client):
    response = client.get("/assets/fonts/LICENSES.md")
    assert response.status_code == 200
    text = response.text
    assert "SHA-256" in text
    for name in ("SourceSans3VF-Upright.ttf.woff2", "OFL.txt"):
        asset = client.get(f"/assets/fonts/{name}")
        assert asset.status_code == 200
        digest = hashlib.sha256(asset.content).hexdigest()
        assert re.search(rf"`{re.escape(name)}`.*?`{digest}`", text) is not None
