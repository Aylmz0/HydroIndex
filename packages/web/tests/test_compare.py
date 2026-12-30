"""Tests for same-unit, evidence-preserving water-body comparison."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "compare.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES"
        " (1, 'Göl A', 'oai:x/1'), (1, 'Göl B', 'oai:x/2')"
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, 'lake')",
        [(1, "Van Gölü"), (4, "Eğirdir Gölü")],
    )
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (?, ?, 'ph', ?, 'pH', ?, '', ?, ?, ?, 0.9, 'pattern-v1')",
        [
            (1, 1, 8.2, 8.2, "2005", 14, "pH 8,2"),
            (2, 4, 9.1, 9.1, "2005", 12, "pH 9,1"),
            (2, 4, 5, 5, "2005", 13, "yanlış pH"),
        ],
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (2, 4, 'ph', 7, 'm', 7, 'm', '2005', 14, 'yanlış birim', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "compare-snapshot")
    return TestClient(app_module.app)


def test_compare_groups_same_property_and_unit_with_evidence(client):
    response = client.get("/api/v1/compare?bodies=1,4&property=ph&from_year=2000&to_year=2010")
    assert response.status_code == 200
    payload = response.json()
    assert payload["data_snapshot_hash"] == "compare-snapshot"
    assert len(payload["bodies"]) == 2
    # pH/m is a known incompatible pair and must not create a comparison facet.
    assert len(payload["groups"]) == 1
    ph_group = payload["groups"][0]
    assert len(ph_group["points"]) == 3
    assert all("evidence_link" in point for point in ph_group["points"])
    assert "3 kaynak" not in response.text


@pytest.mark.parametrize(
    "query",
    ["/api/v1/compare?bodies=1", "/api/v1/compare?bodies=1,4,5,6", "/api/v1/compare?bodies=abc"],
)
def test_compare_rejects_invalid_body_set(client, query):
    assert client.get(query).status_code == 422


def test_compare_citation_export_is_bibtex(client):
    response = client.get("/api/v1/compare/citations?bodies=1,4&property=ph")
    assert response.status_code == 200
    assert "bibtex" in response.headers["content-type"]
    assert "@article" in response.text
    assert "HydroIndex" in response.text
