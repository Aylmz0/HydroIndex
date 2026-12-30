"""Tests for issue #50 atlas endpoints: temporal, depth, provenance, compare."""

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


def _temp(conn, body, value, year, paper=1, page=7, quote="sıcaklık alıntısı", depth_id=None):
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method, depth_measurement_id) VALUES (?, ?, 'temperature', ?, '°C', ?, '°C',"
        " ?, ?, ?, 0.9, 'pattern-v1', ?)",
        (paper, body, value, value, year, page, quote, depth_id),
    )
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "atlas50.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.executemany(
        "INSERT INTO articles (id, journal_id, title, oai_identifier, publication_date)"
        " VALUES (?, 1, ?, ?, ?)",
        [
            (1, "Van çalışması", "oai:x/1", "2020-05-01"),
            (2, "Tuz çalışması", "oai:x/2", "2019-01-01"),
        ],
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, lat, lon) VALUES (?, ?, 'lake', 'Havza', 38.0, 43.0)",
        [(1, "Van Gölü"), (2, "Tuz Gölü"), (3, "Boş Göl")],
    )
    # Conflicting same-year temperatures stay separate; one later agreeing year.
    _temp(conn, 1, 10.0, "2005", paper=1)
    _temp(conn, 1, 12.0, "2005", paper=2)
    _temp(conn, 1, 11.0, "2007", paper=1)
    _temp(conn, 1, 99.0, None, paper=1)  # undated: counted, not charted
    _temp(conn, 1, 50.0, "2008", paper=1, quote="")  # no evidence: excluded everywhere
    _temp(conn, 2, 20.0, "2010", paper=2)
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method) VALUES (1, 1, 'ph', 8.2, '', 8.2, '', '2005', 3,"
        " 'ph alıntısı', 0.9, 'pattern-v1')"
    )
    # Depth-linked profile points (ADR olcum-derinlik-bagi).
    depth_ids = {}
    for depth_value in (5.0, 40.0):
        conn.execute(
            "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
            " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
            " extraction_method, table_ref) VALUES (1, 1, 'depth', ?, 'm', ?, 'm', '2005', 7,"
            " 'derinlik alıntısı', 0.9, 'pattern-v1', 'T1')",
            (depth_value, depth_value),
        )
        depth_ids[depth_value] = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    _temp(conn, 1, 21.0, "2005", paper=1, depth_id=depth_ids[5.0])
    _temp(conn, 1, 6.0, "2005", paper=1, depth_id=depth_ids[40.0])
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "atlas50-snapshot")
    return TestClient(app_module.app)


def _assert_evidence(point):
    assert point["paper_id"] and point["page_no"] > 0
    assert point["quote_span"] and point["extraction_method"]
    assert point["evidence_link"].startswith("/makaleler/")


def test_temporal_points_separate_conflicts_and_exclusions(client):
    data = client.get("/api/v1/water-bodies/1/temporal?property=temperature").json()
    assert data["undated_count"] >= 1
    facet = data["groups"][0]
    values = sorted(p["value_si"] for p in facet["points"])
    assert values == [6.0, 10.0, 11.0, 12.0, 21.0]  # 99 undated, 50 quoteless excluded
    by_value = {p["value_si"]: p for p in facet["points"]}
    assert by_value[10.0]["is_conflict"] and by_value[12.0]["is_conflict"]
    assert by_value[11.0]["is_conflict"] is False
    assert all(_assert_evidence(p) is None for p in facet["points"])
    assert all(p["year"] == 2005 for p in facet["points"] if p["value_si"] in (10.0, 12.0))
    assert data["threshold_bands"] and all(
        b["kind"] == "presentation_constant" for b in data["threshold_bands"]
    )


def test_temporal_validation(client):
    assert (
        client.get("/api/v1/water-bodies/1/temporal?from_year=2010&to_year=2000").status_code == 422
    )
    assert client.get("/api/v1/water-bodies/999/temporal").status_code == 404
    assert client.get("/api/v1/water-bodies/1/temporal?limit=5000").status_code == 422
    empty = client.get("/api/v1/water-bodies/3/temporal?property=temperature").json()
    assert empty["total_count"] == 0 and empty["groups"] == []


def test_depth_profile_only_linked_rows(client):
    data = client.get("/api/v1/water-bodies/1/depth-profile?property=temperature").json()
    depths = {p["depth_m"]: p for p in data["points"]}
    assert set(depths) == {5.0, 40.0}
    assert depths[5.0]["depth_band_label"] == "Epilimnion aralığı"
    assert depths[40.0]["depth_band_label"] == "Hipolimnion aralığı"
    shallow = depths[5.0]
    assert shallow["depth_quote_span"] and shallow["depth_page_no"] == 7
    _assert_evidence(shallow)
    assert "sunum etiketidir" in data["stratum_note"]
    none_linked = client.get("/api/v1/water-bodies/2/depth-profile?property=temperature").json()
    assert none_linked["points"] == [] and none_linked["total_count"] == 0


def test_provenance_peers_side_by_side_never_merged(client):
    obs = client.get("/api/v1/water-bodies/1/observations?property=temperature").json()["items"]
    target = next(i for i in obs if i["value_si"] == 10.0 and i["paper_id"] == 1)
    data = client.get(f"/api/v1/measurements/{target['id']}/provenance").json()
    assert data["measurement"]["value_si"] == 10.0
    assert data["article"]["year"] == 2020
    _assert_evidence(data["measurement"])
    relations = {p["value_si"]: p["relation"] for p in data["peers"]}
    assert relations.get(12.0) == "çelişkili değer"
    assert all(p["quote_span"] for p in data["peers"])
    assert client.get("/api/v1/measurements/999999/provenance").status_code == 404


def test_overview_and_coverage_counts(client):
    overview = client.get("/api/v1/atlas/overview").json()
    assert overview["counts"]["water_bodies"] == 3
    assert overview["counts"]["contradiction_groups"] >= 1
    assert any(y["year"] == 2005 for y in overview["yearly_observation_counts"])
    assert overview["featured"][0]["name_tr"] == "Van Gölü"
    assert "avg" not in str(overview).lower().replace("never", "")

    coverage = client.get("/api/v1/atlas/coverage?limit=5").json()
    assert [b["id"] for b in coverage["bodies"]] == [1, 2]
    cell = next(
        c
        for c in coverage["cells"]
        if c["water_body_id"] == 1 and c["property_key"] == "temperature"
    )
    assert cell["n"] >= 5 and cell["n_papers"] == 2 and cell["contradiction_groups"] >= 1


def test_atlas_compare_ranges_never_averaged(client):
    data = client.get("/api/v1/atlas/compare?bodies=1,2&property=temperature").json()
    van = next(b for b in data["bodies"] if b["id"] == 1)
    facet = van["facets"][0]
    assert facet["min_value"] == 6.0 and facet["max_value"] == 99.0  # undated row included
    assert facet["n_distinct_values"] == 6
    assert facet["contradiction_groups"] >= 1
    assert {"year": 2005, "count": 4} in van["yearly_counts"]
    assert "avg" not in str(data).lower().replace("never", "") and "mean" not in str(data).lower()
    assert client.get("/api/v1/atlas/compare?bodies=1&property=temperature").status_code == 422
    assert client.get("/api/v1/atlas/compare?bodies=1,999").status_code == 404
