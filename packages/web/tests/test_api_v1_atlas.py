"""Tests for Stage 1a read-only /api/v1 atlas contracts (issue #40)."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "atlas.sqlite"
    connection = init_db(path)
    connection.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    connection.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier)"
        " VALUES (1, 'Göl çalışması', 'oai:x/1')"
    )
    connection.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin, lat, lon)"
        " VALUES (1, 'Van Gölü', 'lake', 'Van Kapalı Havzası', 38.6, 43.3)"
    )
    connection.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin)"
        " VALUES (2, 'Koordinatsız Göl', 'lake', 'Van Kapalı Havzası')"
    )
    # Two conflicting values for the same property/unit/time, one agreeing row.
    connection.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method) VALUES (1, 1, 'temperature', ?, '°C', ?, '°C', '2005', 7,"
        " 'alıntı metni', 0.9, 'pattern-v1')",
        [(10.0, 10.0), (12.0, 12.0)],
    )
    connection.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method) VALUES (1, 1, 'depth', ?, 'm', ?, 'm', ?, 4,"
        " 'göl derinliği alıntısı', 0.9, 'pattern-v1')",
        [(451.0, 451.0, "2005"), (150000.0, 150000.0, "2006")],
    )
    connection.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method, measurement_kind, standard_body)"
        " VALUES (1, 1, 'temperature', 5, '°C', 5, '°C', '2006', 3, 'sınır alıntısı',"
        " 0.9, 'pattern-v1', 'regulatory_limit', 'Yönetmelik')"
    )
    connection.commit()
    connection.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "atlas-snapshot")
    return TestClient(app_module.app)


def test_home_summary_and_filters(client):
    summary = client.get("/api/v1/home/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["counts"]["water_bodies"] == 2
    assert data["counts"]["articles"] == 1
    assert data["counts"]["regulatory_limits"] == 1
    assert data["by_type"] == [{"type": "lake", "count": 2}]

    filters = client.get("/api/v1/home/filters").json()
    assert "lake" in filters["water_types"]
    assert "Van Kapalı Havzası" in filters["basins"]
    assert filters["year_range"] == {"min": 2005, "max": 2006}


def test_map_markers_geojson_paginated(client):
    data = client.get("/api/v1/map/markers").json()
    assert data["type"] == "FeatureCollection"
    assert data["total_count"] == 1
    feature = data["features"][0]
    assert feature["geometry"]["coordinates"] == [43.3, 38.6]
    assert feature["properties"]["name_tr"] == "Van Gölü"
    page = client.get("/api/v1/map/markers?limit=1").json()
    assert page["returned_count"] == 1 and page["truncated"] is False


def test_water_body_detail_aggregates_never_average(client):
    data = client.get("/api/v1/water-bodies/1").json()
    assert data["water_body"]["name_tr"] == "Van Gölü"
    assert data["counts"]["observations"] >= 2
    groups = [a for a in data["aggregates"] if a["property_key"] == "temperature"]
    assert groups and all("avg" not in a for a in groups)
    # Issue #47: panorama axis = deepest sane evidenced depth/m row (451 m),
    # never the 150000 m conversion-garbage aggregate; evidence chain intact.
    assert data["max_depth_m"] == 451.0
    evidence = data["max_depth_evidence"]
    assert evidence["paper_id"] == 1 and evidence["page_no"] == 4
    assert evidence["quote_span"] and evidence["extraction_method"]
    assert evidence["evidence_link"].startswith("/makaleler/1#olcum-")
    no_depth = client.get("/api/v1/water-bodies/2").json()
    assert no_depth["max_depth_m"] is None and no_depth["max_depth_evidence"] is None
    assert no_depth["max_depth_corroborated"] is False
    assert no_depth["max_depth_evidence_count"] == 0
    assert no_depth["depth_regime"] == "nominal_absent"
    # 451 m is only a single-row fallback, not corroborated.
    assert data["max_depth_corroborated"] is False
    assert data["max_depth_evidence_count"] == 1
    assert data["depth_regime"] == "nominal_absent"
    assert client.get("/api/v1/water-bodies/999").status_code == 404


def test_additive_depth_corroboration_fields(tmp_path, monkeypatch):
    path = tmp_path / "depth.sqlite"
    connection = init_db(path)
    connection.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    connection.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier)"
        " VALUES (1, 'Derinlik çalışması', 'oai:x/1')"
    )
    connection.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, 'lake')",
        [(1, "Çok Kanıtlı Göl"), (2, "Tek Satır Göl"), (3, "Derinliksiz Göl")],
    )
    depth_rows = [
        (1, 10.0, 10.0, "2000"),
        (1, 13.5, 13.5, "2001"),
        (1, 13.5, 13.5, "2002"),
        (1, 451.0, 451.0, "2003"),
        (1, 451.0, 451.0, "2004"),
        (2, 0.3, 0.3, "2005"),
    ]
    connection.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method) VALUES (1, ?, 'depth', ?, 'm', ?, 'm', ?, 2,"
        " 'göl derinliği', 0.9, 'pattern-v1')",
        depth_rows,
    )
    connection.commit()
    connection.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "depth-snapshot")
    client = TestClient(app_module.app)

    corroborated = client.get("/api/v1/water-bodies/1").json()
    assert corroborated["max_depth_m"] == 451.0
    assert corroborated["max_depth_corroborated"] is True
    assert corroborated["max_depth_evidence_count"] == 2
    assert corroborated["depth_regime"] == "scaled_corroborated"
    assert corroborated["max_depth_evidence"]["quote_span"] == "göl derinliği"

    single = client.get("/api/v1/water-bodies/2").json()
    assert single["max_depth_m"] == 0.3
    assert single["max_depth_corroborated"] is False
    assert single["max_depth_evidence_count"] == 1
    assert single["depth_regime"] == "nominal_absent"

    absent = client.get("/api/v1/water-bodies/3").json()
    assert absent["max_depth_m"] is None
    assert absent["max_depth_corroborated"] is False
    assert absent["max_depth_evidence_count"] == 0
    assert absent["depth_regime"] == "nominal_absent"


def test_water_body_scoped_observations_and_papers(client):
    obs = client.get("/api/v1/water-bodies/1/observations").json()
    assert obs["total_count"] >= 2
    assert all(i["paper_id"] == 1 and i["quote_span"] for i in obs["items"])
    papers = client.get("/api/v1/water-bodies/1/papers").json()
    assert papers["total_count"] == 1
    assert papers["items"][0]["paper_id"] == 1
    assert client.get("/api/v1/water-bodies/999/papers").status_code == 404


def test_conflicts_keep_distinct_values(client):
    data = client.get("/api/v1/water-bodies/1/conflicts").json()
    assert data["total_count"] == 1
    group = data["conflicts"][0]
    assert group["n_distinct_values"] == 2
    values = sorted(v["value_si"] for v in group["values"])
    assert values == [10.0, 12.0]
    assert all(v["quote_span"] and v["page_no"] for v in group["values"])


def test_regulatory_limits_require_evidence(client):
    data = client.get("/api/v1/water-bodies/1/regulatory-limits").json()
    assert data["total_count"] == 1
    item = data["items"][0]
    assert item["standard_body"] == "Yönetmelik"
    assert item["page_no"] == 3 and item["quote_span"]
    assert client.get("/api/v1/water-bodies/999/regulatory-limits").status_code == 404
