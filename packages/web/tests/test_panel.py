"""Tests for the read-only web panel (temp DB, TestClient)."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    from src.storage import init_db

    path = tmp_path / "web.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, basin, area_km2, lat, lon)"
        " VALUES ('Van Gölü', 'lake', 'Van', 3713.0, 38.6, 42.9)"
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 656.0, 'km²', 656000000.0, 'm²', '2005', 14, 'alan 656', 0.9,"
        " 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    return path


@pytest.fixture
def client(db_path):
    return TestClient(app_module.app)


def test_dashboard_counts(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Su varlığı</dt><dd>1</dd>" in resp.text
    assert "Kanıtlı gözlem</dt><dd>1</dd>" in resp.text


def test_regulatory_limits_are_not_counted_as_observations(client, db_path):
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, page_no, quote_span, confidence, measurement_kind, standard_body,"
        " lower_bound, upper_bound, extraction_method)"
        " VALUES (1, 1, 'concentration', 250, 'mg/L', 250, 'g/m³',"
        " 6, 'WHO (2011) 250', 0.8, 'regulatory_limit', 'WHO', 250, 250,"
        " 'layout-standard-v1')"
    )
    conn.commit()
    conn.close()
    assert "Kanıtlı gözlem</dt><dd>1</dd>" in client.get("/").text
    assert len(client.get("/api/olcumler?water_body_id=1").json()) == 1
    detail = client.get("/sular/1").text
    assert "Düzenleyici sınırlar" in detail
    assert "WHO (2011) 250" in detail


def test_search_folds_turkish(client):
    assert "Van Gölü" in client.get("/sular?q=van").text
    assert "Van Gölü" in client.get("/sular?q=VAN").text


def test_type_filter(client):
    assert "Van Gölü" in client.get("/sular?water_type=lake").text
    assert "Van Gölü" not in client.get("/sular?water_type=river").text


def test_bad_type_rejected(client):
    assert client.get("/sular?water_type=bogus").status_code == 400
    assert client.get("/api/sular?water_type=bogus").status_code == 400


def test_htmx_fragment(client):
    resp = client.get("/sular?q=van", headers={"HX-Request": "true"})
    assert resp.status_code == 200
    assert "sonuclar" in resp.text and "<form" not in resp.text


def test_detail_shows_evidence(client):
    resp = client.get("/sular/1")
    assert resp.status_code == 200
    assert "656.0" in resp.text and "alan 656" in resp.text and "2005" in resp.text
    assert 'href="/makaleler/1#olcum-1"' in resp.text
    article = client.get("/makaleler/1")
    assert article.status_code == 200
    assert "id='olcum-1'" in article.text and "<q>alan 656</q>" in article.text


def test_detail_404(client):
    assert client.get("/sular/9999").status_code == 404


def test_api_rejects_non_positive_limit(client):
    assert client.get("/api/olcumler?limit=0").status_code == 422
    assert client.get("/api/olcumler?limit=-1").status_code == 422


def test_html_escapes_user_content(client, db_path):
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE water_bodies SET name_tr = '<img src=x onerror=alert(1)>'")
    conn.execute("UPDATE articles SET title = '<script>alert(2)</script>'")
    conn.execute("UPDATE measurements SET quote_span = '<svg onload=alert(3)>'")
    conn.execute("UPDATE articles SET pdf_url = 'javascript:alert(4)'")
    conn.commit()
    conn.close()
    detail = client.get("/sular/1").text
    assert "&lt;img src=x onerror=alert(1)&gt;" in detail
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in detail
    assert "&lt;svg onload=alert(3)&gt;" in detail
    assert "<script>alert(2)</script>" not in detail
    assert "javascript:alert(4)" not in client.get("/makaleler/1").text
    search = client.get("/sular?q=%3Cimg").text
    assert "value='&lt;img'" in search


def test_api_filters(client):
    rows = client.get("/api/olcumler?water_body_id=1").json()
    assert len(rows) == 1 and rows[0]["property_key"] == "area"
    assert client.get("/api/olcumler?property_key=ph").json() == []


def test_quality_gate_excludes_invalid_observations(client, db_path):
    conn = sqlite3.connect(db_path)
    rows = [
        (1, 1, "temperature", 5, "°C", "°C", 5, "2005", 2, "valid 5 °C", "observation"),
        (1, 1, "temperature", 2, "°C", "°C", 2, "2050", 3, "citation 2050", "observation"),
        (1, 1, "temperature", 5, "m", "m", 5, "2005", 4, "invalid 5 m", "observation"),
        (
            1,
            1,
            "temperature",
            2,
            "°C",
            "°C",
            2,
            "2050",
            5,
            "RCP 4.5 scenario 2050",
            "reported_projection",
        ),
        (1, 1, "hardness", 5, "of", "oF", 5, "2005", 6, "Fruity number of trees", "observation"),
        (1, 1, "temperature", 5, "°C", "°C", 5, "2005junk", 7, "malformed", "observation"),
        (1, 1, "unknown_property", 5, "", "", 5, "2005", 9, "empty unknown", "observation"),
        (1, 1, "unknown_property", 5, None, None, 5, "2005", 10, "null unknown", "observation"),
        (1, 1, "temperature", 5, "°C", "°C", 5, "2005", None, "", "observation"),
    ]
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " unit_si, value_si, time_start, page_no, quote_span, measurement_kind)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.execute("UPDATE measurements SET extraction_method = 'pattern-v1'")
    conn.execute("UPDATE measurements SET extraction_method = NULL WHERE page_no IS NULL")
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " unit_si, value_si, time_start, time_end, page_no, quote_span, measurement_kind)"
        " VALUES (1, 1, 'temperature', 5, '°C', '°C', 5, '2005', '2050', 8,"
        " 'citation 2050', 'observation')"
    )
    conn.commit()
    conn.close()
    api = client.get("/api/olcumler?water_body_id=1").json()
    assert [(row["property_key"], row["quote_span"]) for row in api] == [
        ("area", "alan 656"),
        ("temperature", "valid 5 °C"),
    ]
    detail = client.get("/sular/1").text
    assert "valid 5 °C" in detail
    assert "citation 2050" not in detail
    assert "invalid 5 m" not in detail
    assert "RCP 4.5 scenario 2050" not in detail
    article = client.get("/makaleler/1").text
    assert "valid 5 °C" in article
    assert "citation 2050" not in article
    assert "invalid 5 m" not in article
    assert "Kanıtlı gözlem</dt><dd>2</dd>" in client.get("/").text
    atlas = client.get("/api/v1/water-bodies?q=van").json()["items"][0]
    assert atlas["observation_count"] == 2
    assert atlas["dated_observation_count"] == 2


def test_map_page_and_markers(client):
    resp = client.get("/harita")
    assert resp.status_code == 200 and "leaflet" in resp.text.lower()
    markers = client.get("/api/sular").json()
    assert len(markers) == 1
    assert set(markers[0]) >= {"id", "name_tr", "type", "lat", "lon"}


def test_map_page_uses_cache_busted_map_asset(client):
    text = client.get("/harita").text
    assert 'src="/assets/map.js?v=esri1"' in text
    assert 'src="/assets/map.js"' not in text
    plain = client.get("/assets/map.js")
    versioned = client.get("/assets/map.js?v=esri1")
    assert versioned.status_code == 200
    assert versioned.text == plain.text


def test_map_uses_canvas_circle_markers_and_versioned_cursor_api(client):
    text = client.get("/assets/map.js").text
    assert "L.circleMarker" in text
    assert "L.canvas" in text
    assert "L.marker(" not in text
    assert "/api/v1/water-bodies" in text
    assert "next_cursor" in text
    assert "textContent" in text


def test_versioned_water_body_api_has_cursor_and_quality_counts(client, db_path, monkeypatch):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, lat, lon) VALUES"
        " ('Eğirdir Gölü', 'lake', 37.9, 30.5), ('Fırat', 'river', 38.0, 31.0)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "snapshot-test")

    first = client.get("/api/v1/water-bodies?limit=2")
    assert first.status_code == 200
    payload = first.json()
    assert set(payload) >= {
        "data_snapshot_hash",
        "query_hash",
        "generated_at",
        "total_count",
        "returned_count",
        "truncated",
        "next_cursor",
        "items",
    }
    assert payload["data_snapshot_hash"] == "snapshot-test"
    assert payload["total_count"] == 3
    assert payload["returned_count"] == 2
    assert payload["truncated"] is True
    assert payload["next_cursor"] == 2
    assert [item["id"] for item in payload["items"]] == [1, 2]
    assert payload["items"][0]["observation_count"] == 1

    second = client.get("/api/v1/water-bodies?limit=2&after_id=2").json()
    assert [item["id"] for item in second["items"]] == [3]
    assert second["truncated"] is False
    assert second["next_cursor"] is None


def test_versioned_water_body_api_filters_bbox_type_and_query(client):
    assert len(client.get("/api/v1/water-bodies?bbox=42.0,38.0,43.0,39.0").json()["items"]) == 1
    assert len(client.get("/api/v1/water-bodies?type=river").json()["items"]) == 0
    assert len(client.get("/api/v1/water-bodies?q=VAN").json()["items"]) == 1
    assert client.get("/api/v1/water-bodies?type=bogus").status_code == 400
    assert client.get("/api/v1/water-bodies?bbox=bad").status_code == 422


def test_versioned_observations_api_filters_and_links_evidence(client, db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'temperature', 5, '°C', 5, '°C', '2005', 15, 'valid 5 °C', 0.9,"
        " 'pattern-v1')"
    )
    conn.commit()
    conn.close()

    response = client.get(
        "/api/v1/observations?water_body_id=1&property=temperature&unit=%C2%B0C"
        "&from_year=2000&to_year=2010&method=pattern-v1&limit=1"
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["total_count"] == 1
    assert payload["returned_count"] == 1
    item = payload["items"][0]
    assert item["property_key"] == "temperature"
    assert item["evidence_link"] == "/makaleler/1#olcum-2"
    assert item["measurement_kind"] == "observation"
    assert client.get("/api/v1/observations?from_year=2010").json()["total_count"] == 0
    assert client.get("/api/v1/observations?unit=m").json()["total_count"] == 0


def test_detail_chart_hook(client):
    resp = client.get("/sular/1")
    assert "echarts" in resp.text.lower()


def test_detail_chart_separates_property_and_units_as_scatter(client, db_path):
    conn = sqlite3.connect(db_path)
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'salinity', ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            (10, "‰", 10, "‰", "2005", 16, "salinity 10"),
            (5, "mS/cm", 5, "mS/cm", "2006", 17, "salinity 5"),
        ],
    )
    conn.commit()
    conn.close()
    text = client.get("/sular/1").text
    assert "scatter" in text
    assert text.count('<div id="lake-chart-') == 3
    assert "‰" in text and "mS/cm" in text


def test_detail_marks_conflicting_values_without_averaging(client, db_path):
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 657.0, 'km²', 657000000.0, 'm²', '2005', 15, 'alan 657',"
        " 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()
    text = client.get("/sular/1").text
    assert "çelişki" in text.lower()
    assert "656.0" in text and "657.0" in text


def test_detail_lists_mentioned_without_measurements(client, db_path):
    import sqlite3

    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 'Adı Geçen')")
    conn.execute("INSERT INTO paper_water_body (paper_id, water_body_id) VALUES (2, 1)")
    conn.execute("INSERT INTO paper_water_body (paper_id, water_body_id, page_no) VALUES (1, 1, 5)")
    conn.commit()
    conn.close()
    text = client.get("/sular/1").text
    assert "Yalnız üstveri eşleşmesi (1)" in text
    assert "ölçüm kanıtı değildir" in text
    assert "Adı Geçen" not in text


def test_panel_never_writes(tmp_path):
    path = tmp_path / "ro.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (x INT)")
    conn.commit()
    conn.close()
    ro = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    with pytest.raises(sqlite3.OperationalError):
        ro.execute("INSERT INTO t VALUES (1)")
    ro.close()
