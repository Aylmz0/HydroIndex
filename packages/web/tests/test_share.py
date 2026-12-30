"""Tests for shareable, attribution-preserving water-body cards."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "share.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin, area_km2, lat, lon)"
        " VALUES (1, '<Van> Gölü', 'lake', 'Van', 3713, 38.6, 42.9)"
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 656, 'km²', 656000000, 'm²', '2005', 14, 'alan 656', 0.9,"
        " 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "share-snapshot")
    return TestClient(app_module.app)


def test_share_page_has_canonical_and_open_graph_metadata(client):
    text = client.get("/paylas/1").text
    assert '<link rel="canonical" href="/sular/1">' in text
    assert 'property="og:title"' in text
    assert 'property="og:image" content="/og/1.svg"' in text
    assert "share-snapshot" in text
    assert "&lt;Van&gt; Gölü" in text


def test_og_svg_preserves_source_and_escapes_name(client):
    response = client.get("/og/1.svg")
    assert response.status_code == 200
    assert "image/svg+xml" in response.headers["content-type"]
    text = response.text
    assert "&lt;Van&gt; Gölü" in text
    assert "share-snapshot" in text
    assert "Kaynak" in text
    assert "1 ölçüm" in text
