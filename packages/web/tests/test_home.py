"""Tests for the scientific discovery homepage."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "home.sqlite"
    connection = init_db(path)
    connection.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    connection.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl çalışması', 'oai:x/1')"
    )
    connection.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (?, ?, 'lake', 'Havza')",
        [(1, "Van Gölü"), (2, "Eğirdir Gölü")],
    )
    connection.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, ?, 'ph', 8.2, '', 8.2, '', '2005', 7, 'pH 8,2', 0.9, 'pattern-v1')",
        [(1,), (1,), (2,)],
    )
    connection.commit()
    connection.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "home-snapshot")
    return TestClient(app_module.app)


def test_homepage_is_a_scientific_discovery_index(client):
    text = client.get("/").text
    assert "Türkiye suları için kaynağa dönen araştırma atlası" in text
    assert "Kanıtlı gözlem" in text
    assert 'action="/sular"' in text
    assert 'for="water_type"' in text
    assert "Öne çıkan su varlıkları" in text
    assert 'href="/sular/1"' in text
    assert "home-snapshot" in text
    assert "© OpenStreetMap contributors" in text
    assert "quiz" not in text.lower()
    assert "hikâye" not in text.lower()


def test_homepage_orders_featured_by_evidence_count(client):
    text = client.get("/").text
    assert text.index("Van Gölü") < text.index("Eğirdir Gölü")
    assert "2 gözlem" in text
    assert "1 gözlem" in text


def test_homepage_exposes_research_tools(client):
    text = client.get("/").text
    for href in (
        "/harita",
        "/api/v1/water-bodies",
        "/api/v1/exports/observations",
        "/api/v1/compare",
        "/senaryolar",
        "/yontem",
    ):
        assert f'href="{href}"' in text
