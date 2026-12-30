"""Depth-range filtering through explicit measurement-depth links."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    from src.storage import init_db

    path = tmp_path / "depth.sqlite"
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.executemany(
        "INSERT INTO measurements (id, paper_id, water_body_id, property_key, value,"
        " unit_raw, unit_si, value_si, page_no, table_ref, quote_span,"
        " extraction_method) VALUES (?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, 'pattern-v1')",
        [
            (1, "depth", 5, "m", "m", 5, 2, "Tablo 1", "Derinlik 5 m"),
            (2, "temperature", 20, "°C", "°C", 20, 2, "Tablo 1", "Sıcaklık 20 °C"),
            (3, "depth", 50, "m", "m", 50, 3, None, "Derinlik 50 m"),
            (4, "salinity", 1, "‰", "‰", 1, 3, None, "Tuzluluk 1 ‰"),
            (5, "temperature", 18, "°C", "°C", 18, 3, None, "Sıcaklık 18 °C"),
            (6, "depth", 15, "m", "m", 15, 4, "Tablo 2", "Derinlik 15 m"),
            (7, "temperature", 22, "°C", "°C", 22, 4, "Tablo 2", "Sıcaklık 22 °C"),
            (8, "depth", 8, "m", "m", 8, 5, None, "Derinlik 8 m"),
            (9, "temperature", 19, "°C", "°C", 19, 5, None, "Sıcaklık 19 °C"),
        ],
    )
    conn.execute("UPDATE measurements SET depth_measurement_id = 1 WHERE id = 2")
    conn.execute("UPDATE measurements SET depth_measurement_id = 3 WHERE id = 4")
    conn.execute("UPDATE measurements SET depth_measurement_id = 6 WHERE id = 7")
    conn.execute("UPDATE measurements SET depth_measurement_id = 8 WHERE id = 9")
    conn.commit()
    conn.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(path))
    return path


@pytest.fixture
def client(db_path):
    return TestClient(app_module.app)


def test_depth_filter_returns_only_linked_rows_in_range(client):
    shallow = client.get(
        "/api/v1/observations?property=temperature&depth_min=0&depth_max=10"
    ).json()
    assert [item["id"] for item in shallow["items"]] == [2, 9]

    mid = client.get("/api/v1/observations?property=temperature&depth_min=10&depth_max=20").json()
    assert [item["id"] for item in mid["items"]] == [7]

    # The unlinked temperature (id 5) never matches, even with a wide range.
    wide = client.get("/api/v1/observations?property=temperature&depth_min=0&depth_max=100").json()
    assert [item["id"] for item in wide["items"]] == [2, 7, 9]


def test_depth_filter_ignores_unlinked_rows_with_depth_m(client, db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE measurements SET depth_m = 5 WHERE id = 5")
    conn.commit()
    conn.close()
    payload = client.get("/api/v1/observations?depth_min=0&depth_max=10").json()
    assert [item["id"] for item in payload["items"]] == [2, 9]


def test_inverted_depth_range_is_422(client):
    response = client.get("/api/v1/observations?depth_min=10&depth_max=5")
    assert response.status_code == 422


def test_depth_filter_enters_query_hash_and_cursor(client, monkeypatch):
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "snapshot-test")
    url = "/api/v1/observations?property=temperature&depth_min=0&depth_max=10"
    repeats = client.get(url).json()
    assert repeats["query_hash"] == client.get(url).json()["query_hash"]

    no_depth = client.get("/api/v1/observations?property=temperature").json()
    other_depth = client.get(
        "/api/v1/observations?property=temperature&depth_min=0&depth_max=20"
    ).json()
    assert repeats["query_hash"] != no_depth["query_hash"]
    assert repeats["query_hash"] != other_depth["query_hash"]

    first = client.get(url + "&limit=1").json()
    assert first["truncated"] is True
    assert first["next_cursor"] == 2
    second = client.get(url + f"&limit=1&after_id={first['next_cursor']}").json()
    assert [item["id"] for item in second["items"]] == [9]
    assert second["truncated"] is False
    assert second["next_cursor"] is None
