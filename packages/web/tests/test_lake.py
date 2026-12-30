"""Tests for the scientific lake section and distilled evidence summary."""

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db

_GOLD_COLUMNS = [
    "water_body_id",
    "property_key",
    "unit_si",
    "measurement_kind",
    "year",
    "n_measurements",
    "n_papers",
    "n_values",
    "min_value_si",
    "max_value_si",
]
_GOLD_SCHEMA = pa.schema(
    [
        ("water_body_id", pa.int64()),
        ("property_key", pa.string()),
        ("unit_si", pa.string()),
        ("measurement_kind", pa.string()),
        ("year", pa.int64()),
        ("n_measurements", pa.int64()),
        ("n_papers", pa.int64()),
        ("n_values", pa.int64()),
        ("min_value_si", pa.float64()),
        ("max_value_si", pa.float64()),
    ]
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "lake.sqlite"
    connection = init_db(path)
    connection.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    connection.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Van çalışması', 'oai:x/1')"
    )
    connection.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, area_km2, lat, lon)"
        " VALUES (?, ?, 'lake', 'Van', 3713, ?, ?)",
        [(1, "Van Gölü", 38.6, 42.9), (2, "Erçek Gölü", 38.7, 43.2)],
    )
    connection.execute(
        "INSERT INTO species (id, scientific_name, rank) VALUES (1, 'Alburnus tarichi', 'species')"
    )
    connection.execute(
        "INSERT INTO paper_species (paper_id, species_id, water_body_id) VALUES (1, 1, 1)"
    )
    connection.execute("INSERT INTO paper_water_body (paper_id, water_body_id) VALUES (1, 1)")
    connection.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, ?, ?, '', ?, ?, ?, 7, 'alıntı', 0.9, 'pattern-v1')",
        [
            ("ph", 8.2, 8.2, "", "2005"),
            ("ph", 9.1, 9.1, "", "2006"),
        ],
    )
    connection.commit()
    connection.close()
    gold = tmp_path / "gold"
    gold.mkdir()
    rows = [
        (1, "ph", "", "observation", 2005, 1, 1, 1, 8.2, 8.2),
        (1, "ph", "", "observation", 2006, 1, 1, 1, 9.1, 9.1),
        (1, "ph", "", "observation", 2007, 2, 2, 2, 8.0, 9.0),
        (1, "depth", "m", "observation", None, 1, 1, 1, 5.0, 5.0),
        (1, "area", "m", "observation", None, 1, 1, 1, 12.0, 12.0),
    ]
    pq.write_table(
        pa.Table.from_pylist(
            [dict(zip(_GOLD_COLUMNS, r, strict=True)) for r in rows], schema=_GOLD_SCHEMA
        ),
        gold / "measurements-aggregate.parquet",
    )
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    monkeypatch.setenv("HYDROINDEX_GOLD_DIR", str(gold))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "lake-snapshot")
    return TestClient(app_module.app)


def test_lake_page_is_a_zoomable_atlas_not_a_data_dump(client):
    response = client.get("/sular/1")
    assert response.status_code == 200
    text = response.text
    assert 'id="lake-map"' in text
    assert "Esri, USGS, NOAA" in text
    assert 'href="/assets/vendor/leaflet.css"' in text
    assert 'src="/assets/lake-map.js?v=esri1"' in text
    assert 'src="/assets/lake-map.js"' not in text
    plain = client.get("/assets/lake-map.js")
    versioned = client.get("/assets/lake-map.js?v=esri1")
    assert versioned.status_code == 200
    assert versioned.text == plain.text
    assert 'href="/assets/favicon.svg"' in text
    assert "Temsilî merkez noktası" in text
    assert "ok tuşlarıyla kaydırın" in text
    assert 'aria-labelledby="lake-map-title"' in text
    assert 'id="ozet"' in text and 'id="olcumler"' in text
    assert "Yakın su varlıkları" in text
    assert "Erçek Gölü" in text
    assert "Alburnus tarichi" in text
    assert "occurrence değildir" in text
    assert "quiz" not in text.lower()


def test_lake_page_uses_distilled_aggregate_with_unit_gate(client):
    text = client.get("/sular/1").text
    assert "Damıtılmış özet" in text
    assert "çok değerli — ayrı satırlar" in text
    assert "area" not in text  # m is not an allowed SI unit for area
    assert "lake-snapshot" in text


def test_lake_page_reports_missing_gold_honestly(client, tmp_path, monkeypatch):
    empty = tmp_path / "empty-gold"
    empty.mkdir()
    monkeypatch.setenv("HYDROINDEX_GOLD_DIR", str(empty))
    text = client.get("/sular/1").text
    assert "bulunamadı" in text or "okunamadı" in text
    assert 'id="lake-map"' in text


def test_lake_page_rejects_unknown_body(client):
    assert client.get("/sular/999").status_code == 404
