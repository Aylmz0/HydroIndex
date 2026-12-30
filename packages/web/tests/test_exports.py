"""Tests for bounded, evidence-preserving observation exports."""

import json

import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "export.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            ("area", 656.0, "km²", 656_000_000.0, "m²", "2005", 14, "alan 656"),
            ("temperature", 5.0, "°C", 5.0, "°C", "2005", 15, "=SUM(1+1)"),
            ("temperature", 5.0, "m", 5.0, "m", "2005", 16, "invalid unit"),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "export-snapshot")
    return TestClient(app_module.app)


def test_csv_formula_guard_keeps_negative_numbers_numeric():
    from hydroindex_web.exports import _csv_value

    assert _csv_value(-5.0) == "-5.0"
    assert _csv_value("=SUM(1)") == "'=SUM(1)"


def _manifest(response):
    return json.loads(response.headers["x-export-manifest"])


def test_csv_export_streams_evidence_and_manifest(client):
    response = client.get("/api/v1/exports/observations?format=csv")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["x-data-snapshot-hash"] == "export-snapshot"
    manifest = _manifest(response)
    assert manifest["total_count"] == 2
    assert manifest["truncated"] is False
    assert manifest["attribution"].startswith("HydroIndex")
    assert manifest["source_url"] == "https://dergipark.org.tr/"
    assert manifest["license_id"] == "DergiPark-terms"
    assert manifest["derivation_method"].startswith("hydroindex-")
    assert manifest["retrieved_at"]
    text = response.text
    assert "measurement_id,paper_id,water_body_id,property_key" in text
    assert "alan 656" in text
    assert "'=SUM(1+1)" in text
    assert "invalid unit" not in text


def test_json_export_is_line_delimited(client):
    response = client.get("/api/v1/exports/observations?format=json")
    assert response.status_code == 200
    assert "ndjson" in response.headers["content-type"]
    rows = [json.loads(line) for line in response.text.splitlines()]
    assert len(rows) == 2
    assert rows[0]["evidence_link"] == "/makaleler/1#olcum-1"
    assert rows[0]["source"].startswith("HydroIndex")
    assert rows[0]["source_version"] == "export-snapshot"
    assert rows[0]["retrieved_at"]
    assert rows[0]["license_id"] == "DergiPark-terms"


def test_parquet_export_has_schema_and_manifest(client, tmp_path):
    response = client.get("/api/v1/exports/observations?format=parquet")
    assert response.status_code == 200
    assert "parquet" in response.headers["content-type"]
    assert response.content[:4] == b"PAR1"
    output = tmp_path / "observations.parquet"
    output.write_bytes(response.content)
    table = pq.read_table(output)
    assert table.num_rows == 2
    assert {"paper_id", "page_no", "quote_span", "extraction_method", "evidence_link"} <= set(
        table.column_names
    )


def test_export_filters_and_limits(client):
    response = client.get(
        "/api/v1/exports/observations?format=csv&property=temperature&unit=%C2%B0C"
        "&from_year=2000&to_year=2010&limit=1"
    )
    assert response.status_code == 200
    assert _manifest(response)["total_count"] == 1
    assert response.text.count("\n") == 2
    assert client.get("/api/v1/exports/observations?format=csv&unit=m").text.count("\n") == 1
    assert client.get("/api/v1/exports/observations?format=xml").status_code == 422
    assert client.get("/api/v1/exports/observations?format=csv&limit=100001").status_code == 422


def test_export_byte_cap_is_enforced_before_response(client, monkeypatch):
    import hydroindex_web.exports as exports_module

    monkeypatch.setattr(exports_module, "MAX_EXPORT_BYTES", 1)
    response = client.get("/api/v1/exports/observations?format=csv")
    assert response.status_code == 413
