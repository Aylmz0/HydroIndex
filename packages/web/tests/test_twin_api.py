"""Tests for read-only GET /api/v1/water-bodies/{id}/twin (A2, #82; #97)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db

_ROOT = Path(__file__).resolve().parents[3]
_TWIN_STATIC = _ROOT / "packages" / "web-ui" / "static" / "twin"


def _bundle_bytes(body_id: int) -> bytes:
    return json.dumps({"water_body_id": body_id, "schema_version": "lake-twin-bundle/1"}).encode(
        "utf-8"
    )


def _write_catalog(twin_dir: Path, ids: list[int]) -> None:
    twin_dir.mkdir(parents=True, exist_ok=True)
    (twin_dir / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "hydroindex-twin-static-v1",
                "bundle_schema_version": "lake-twin-bundle/1",
                "lakes": [{"water_body_id": body_id} for body_id in ids],
            }
        ),
        encoding="utf-8",
    )
    for body_id in ids:
        (twin_dir / f"lake-{body_id}.json").write_bytes(_bundle_bytes(body_id))


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "twin.sqlite"
    connection = init_db(db_path)
    connection.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, lat, lon)"
        " VALUES (?, ?, 'lake', 'Test Havzası', ?, ?)",
        [
            (1, "Van Gölü", 38.6, 42.9),
            (4, "Eğirdir Gölü", 38.0, 30.8),
            (17, "Salda Gölü", 37.5, 29.7),
        ],
    )
    connection.commit()
    connection.close()
    monkeypatch.setenv("HYDROINDEX_DB", str(db_path))
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(_TWIN_STATIC))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "twin-snapshot")
    return TestClient(app_module.app)


@pytest.mark.parametrize("body_id", [1, 2, 5, 17, 35, 42, 21, 31])
def test_twin_endpoint_serves_exact_committed_bytes(client: TestClient, body_id: int) -> None:
    expected = (_TWIN_STATIC / f"lake-{body_id}.json").read_bytes()
    response = client.get(f"/api/v1/water-bodies/{body_id}/twin")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert response.content == expected
    payload = response.json()
    assert payload["water_body_id"] == body_id
    assert payload["schema_version"] == "lake-twin-bundle/1"


def test_twin_endpoint_manifest_mismatch_regression_live_vds(tmp_path: Path, monkeypatch) -> None:
    """SQLite has only [1, 4, 17] while static manifest has [1, 2, 5, 17]."""
    db_path = tmp_path / "twin.sqlite"
    connection = init_db(db_path)
    connection.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, lat, lon)"
        " VALUES (?, ?, 'lake', 'Test Havzası', ?, ?)",
        [
            (1, "Van Gölü", 38.6, 42.9),
            (4, "Eğirdir Gölü", 38.0, 30.8),
            (17, "Salda Gölü", 37.5, 29.7),
        ],
    )
    connection.commit()
    connection.close()

    twin_dir = tmp_path / "twin"
    _write_catalog(twin_dir, [1, 2, 5, 17])
    (twin_dir / "lake-999.json").write_bytes(_bundle_bytes(999))
    monkeypatch.setenv("HYDROINDEX_DB", str(db_path))
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(twin_dir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "twin-snapshot")
    test_client = TestClient(app_module.app)

    for body_id in (2, 5):
        response = test_client.get(f"/api/v1/water-bodies/{body_id}/twin")
        assert response.status_code == 200
        assert response.json()["water_body_id"] == body_id

    for body_id in (0, 4525, 99, 9999, 12345, 999):
        assert test_client.get(f"/api/v1/water-bodies/{body_id}/twin").status_code == 404


def test_twin_endpoint_fails_closed_on_missing_or_invalid_manifest(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "twin-snapshot")

    missing = tmp_path / "missing"
    missing.mkdir()
    (missing / "lake-1.json").write_bytes(_bundle_bytes(1))
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(missing))
    assert TestClient(app_module.app).get("/api/v1/water-bodies/1/twin").status_code == 404

    corrupt = tmp_path / "corrupt"
    corrupt.mkdir()
    (corrupt / "manifest.json").write_text("{not json", encoding="utf-8")
    (corrupt / "lake-1.json").write_bytes(_bundle_bytes(1))
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(corrupt))
    assert TestClient(app_module.app).get("/api/v1/water-bodies/1/twin").status_code == 404

    for index, payload in enumerate(
        (
            [],
            {"lakes": "not-a-list"},
            {"lakes": [{"water_body_id": True}, {"water_body_id": "1"}]},
            {"lakes": [{"water_body_id": 2}]},
        )
    ):
        invalid = tmp_path / f"invalid-{index}"
        invalid.mkdir()
        (invalid / "manifest.json").write_text(json.dumps(payload), encoding="utf-8")
        (invalid / "lake-1.json").write_bytes(_bundle_bytes(1))
        monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(invalid))
        assert TestClient(app_module.app).get("/api/v1/water-bodies/1/twin").status_code == 404

    listed_without_bundle = tmp_path / "listed-without-bundle"
    listed_without_bundle.mkdir()
    (listed_without_bundle / "manifest.json").write_text(
        json.dumps({"lakes": [{"water_body_id": 1}]}), encoding="utf-8"
    )
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(listed_without_bundle))
    assert TestClient(app_module.app).get("/api/v1/water-bodies/1/twin").status_code == 404


def test_twin_endpoint_404_for_unlisted_and_orphan_bundle(
    client: TestClient, tmp_path: Path, monkeypatch
) -> None:
    for body_id in (0, 4525, 99, 9999, 12345):
        assert client.get(f"/api/v1/water-bodies/{body_id}/twin").status_code == 404
    twin_dir = tmp_path / "twin"
    _write_catalog(twin_dir, [1])
    (twin_dir / "lake-999.json").write_bytes(_bundle_bytes(999))
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(twin_dir))
    assert client.get("/api/v1/water-bodies/999/twin").status_code == 404
    assert client.get("/api/v1/water-bodies/1/twin").status_code == 200


def test_twin_endpoint_rejects_mismatched_bundle_id(tmp_path: Path, monkeypatch) -> None:
    twin_dir = tmp_path / "twin"
    _write_catalog(twin_dir, [5])
    (twin_dir / "lake-5.json").write_bytes((_TWIN_STATIC / "lake-1.json").read_bytes())
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(twin_dir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "twin-snapshot")
    assert TestClient(app_module.app).get("/api/v1/water-bodies/5/twin").status_code == 500


def test_twin_endpoint_rejects_malformed_bundle_json(tmp_path: Path, monkeypatch) -> None:
    twin_dir = tmp_path / "twin"
    _write_catalog(twin_dir, [5])
    (twin_dir / "lake-5.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("HYDROINDEX_TWIN_DIR", str(twin_dir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "twin-snapshot")
    assert TestClient(app_module.app).get("/api/v1/water-bodies/5/twin").status_code == 500


def test_twin_endpoint_does_not_depend_on_sqlite(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("HYDROINDEX_DB", "/nonexistent/hydroindex.sqlite")
    response = client.get("/api/v1/water-bodies/1/twin")
    assert response.status_code == 200
    assert client.get("/api/v1/water-bodies/12345/twin").status_code == 404


def test_twin_endpoint_serves_new_archetype_bundles_and_archetype_metadata(
    client: TestClient,
) -> None:
    for body_id, archetype in ((35, "reservoir"), (42, "wetland"), (21, "river"), (31, "sea")):
        response = client.get(f"/api/v1/water-bodies/{body_id}/twin")
        assert response.status_code == 200
        payload = response.json()
        assert payload["water_body_id"] == body_id
        assert payload["archetype"] == archetype
        assert payload["representation_mode"]
        assert payload["section_metadata"]["span_km"] > 0
        assert response.content == (_TWIN_STATIC / f"lake-{body_id}.json").read_bytes()
