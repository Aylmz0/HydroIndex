"""The panel must read legacy databases without mutating them."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module


@pytest.fixture
def legacy_client(tmp_path, monkeypatch):
    path = tmp_path / "legacy.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE journals (id INTEGER PRIMARY KEY, short_name TEXT, name TEXT);
        CREATE TABLE articles (
            id INTEGER PRIMARY KEY, journal_id INTEGER, title TEXT, oai_identifier TEXT,
            pdf_url TEXT, short_name TEXT
        );
        CREATE TABLE water_bodies (
            id INTEGER PRIMARY KEY, name_tr TEXT, name_en TEXT, type TEXT, basin TEXT,
            lat REAL, lon REAL, area_km2 REAL, altitude_m REAL, source_id TEXT
        );
        CREATE TABLE paper_water_body (
            id INTEGER PRIMARY KEY, paper_id INTEGER, water_body_id INTEGER, page_no INTEGER,
            mention_text TEXT, confidence REAL, extraction_method TEXT
        );
        CREATE TABLE measurements (
            id INTEGER PRIMARY KEY, paper_id INTEGER, water_body_id INTEGER,
            property_key TEXT, value REAL, unit_raw TEXT, unit_si TEXT, value_si REAL,
            uncertainty REAL, depth_m REAL, time_start TEXT, page_no INTEGER,
            quote_span TEXT, extraction_method TEXT, confidence REAL, extractor_version TEXT
        );
        INSERT INTO journals VALUES (1, 'j', 'Journal');
        INSERT INTO articles VALUES (1, 1, 'Göl', 'oai:x/1', 'https://example.org/a.pdf', 'j');
        INSERT INTO water_bodies VALUES (1, 'Van Gölü', NULL, 'lake', 'Van', 38.6, 42.9, 3713, NULL, 'seed');
        INSERT INTO paper_water_body VALUES (1, 1, 1, 1, 'Van Gölü', 0.9, 'legacy');
        INSERT INTO measurements VALUES (
            1, 1, 1, 'area', 656, 'km²', 'm²', 656000000, NULL, NULL, '2005', 14,
            'alan 656', 'legacy-v1', 0.9, 'legacy'
        );
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    return TestClient(app_module.app), path


def test_legacy_measurements_schema_does_not_break_panel(legacy_client):
    client, path = legacy_client
    before = path.read_bytes()

    assert client.get("/").status_code == 200
    assert client.get("/sular").status_code == 200
    assert client.get("/sular/1").status_code == 200
    assert client.get("/makaleler/1").status_code == 200
    observations = client.get("/api/olcumler").json()
    assert len(observations) == 1
    assert observations[0]["quote_span"] == "alan 656"
    versioned = client.get("/api/v1/observations").json()
    assert versioned["total_count"] == 1
    # A legacy DB has no depth link column; the read-only view supplies NULL
    # so the new filter is a no-op instead of a schema error.
    assert client.get("/api/v1/observations?depth_min=0&depth_max=10").json()["total_count"] == 0
    exported = client.get("/api/v1/exports/observations?format=csv")
    assert exported.status_code == 200
    assert "alan 656" in exported.text

    assert path.read_bytes() == before
