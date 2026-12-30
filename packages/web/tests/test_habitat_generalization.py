"""Tests for PH.14 water-body archetype generalization, threshold gate, and real DB checks."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from hydroindex_web.routes_habitat_api import HABITAT_MIN_ENTITIES
from src.storage import init_db

_REAL_DB = Path(__file__).resolve().parents[3] / "data" / "HydroIndex.sqlite"


@pytest.fixture
def gen_client(tmp_path: Path, monkeypatch):
    db = tmp_path / "generalized.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J1')")
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, oai_identifier) VALUES (1, 1, 'Calisma', 'oai:x/1')"
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (?, ?, ?, 'Havza')",
        [
            (1, "Van Gölü", "lake"),
            (2, "Kızılırmak", "river"),
            (3, "Keban Barajı", "reservoir"),
            (4, "Sultan Sazlığı", "wetland"),
            (5, "Marmara Denizi", "sea"),
            (6, "Tek Kanıtlı Gölet", "lake"),
            (7, "Kanıtsız Göl", "lake"),
        ],
    )
    # Give bodies 1..5 two measurement buoys (ready), body 6 one buoy (below threshold), body 7 none
    rows = []
    for wid in (1, 2, 3, 4, 5):
        rows.append((1, wid, "ph", 8.2, "", 8.2, "", "2010", "year", 2, "pH 8.2"))
        rows.append((1, wid, "temperature", 18.0, "°C", 18.0, "°C", "2010", "year", 2, "T 18 C"))
    rows.append((1, 6, "ph", 7.4, "", 7.4, "", "2010", "year", 2, "pH 7.4"))
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, time_precision, page_no, quote_span,"
        " confidence, extraction_method)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        rows,
    )
    conn.commit()
    conn.close()

    hdir = tmp_path / "habitat"
    hdir.mkdir()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_HABITAT_DIR", str(hdir))
    return TestClient(app_module.app), hdir


def test_archetypes_readiness_threshold_and_turkish_labels(gen_client) -> None:
    client, hdir = gen_client

    assert client.get("/api/v1/water-bodies/1/habitat").json()["scene_archetype"] == "lake"
    assert client.get("/api/v1/water-bodies/2/habitat").json()["scene_archetype"] == "river"
    assert client.get("/api/v1/water-bodies/3/habitat").json()["scene_archetype"] == "reservoir"
    assert client.get("/api/v1/water-bodies/4/habitat").json()["scene_archetype"] == "wetland"
    assert client.get("/api/v1/water-bodies/5/habitat").json()["scene_archetype"] == "sea"

    # Readiness threshold gate
    below = client.get("/api/v1/water-bodies/6/habitat").json()
    assert below["entity_count"] == 1
    assert below["scene_threshold"] == HABITAT_MIN_ENTITIES == 2
    assert below["is_empty"] is False
    assert below["scene_ready"] is False

    empty = client.get("/api/v1/water-bodies/7/habitat").json()
    assert empty["is_empty"] is True
    assert empty["scene_ready"] is False

    # machine_checked microbialite/trait must NOT activate soda_lake archetype
    (hdir / "features.jsonl").write_text(
        json.dumps(
            {
                "feature_id": "f1",
                "feature_key": "microbialite",
                "habitat_zone": "benthic",
                "water_body_id": "1",
                "paper_id": "1",
                "page_no": 2,
                "quote_span": "Mikrobiyalit kuleleri",
                "extraction_method": "habitat-traits-v1",
                "review_status": "machine_checked",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    assert client.get("/api/v1/water-bodies/1/habitat").json()["scene_archetype"] == "lake"

    # human_verified microbialite + trait switches archetype to soda_lake with Turkish labels
    (hdir / "features.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "feature_id": "f1",
                        "feature_key": "microbialite",
                        "habitat_zone": "benthic",
                        "water_body_id": "1",
                        "paper_id": "1",
                        "page_no": 2,
                        "quote_span": "Mikrobiyalit kuleleri",
                        "extraction_method": "habitat-traits-v1",
                        "review_status": "human_verified",
                    }
                ),
                json.dumps(
                    {
                        "feature_id": "f2",
                        "feature_key": "reed_bed",
                        "habitat_zone": "littoral",
                        "water_body_id": "1",
                        "paper_id": "1",
                        "page_no": 3,
                        "quote_span": "Kıyı sazlık habitatı",
                        "extraction_method": "habitat-traits-v1",
                        "review_status": "human_verified",
                    }
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (hdir / "traits.jsonl").write_text(
        json.dumps(
            {
                "trait_id": "t1",
                "trait_key": "no_winter_freeze",
                "scene_effect": "ice_free_winter",
                "water_body_id": "1",
                "paper_id": "1",
                "page_no": 4,
                "quote_span": "Van Gölü sodalı yapısı nedeniyle donmaz",
                "extraction_method": "habitat-traits-v1",
                "review_status": "human_verified",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    van = client.get("/api/v1/water-bodies/1/habitat").json()
    assert van["scene_archetype"] == "soda_lake"
    assert van["scene_ready"] is True
    labels = {item["key"]: item["name_tr"] for item in van["entities"]}
    assert labels["feature:microbialite"] == "Mikrobiyalit kuleleri"
    assert labels["feature:reed_bed"] == "Sazlık habitatı"
    assert labels["trait:no_winter_freeze"] == "Kışın donmama olgusu"


@pytest.mark.skipif(not _REAL_DB.is_file(), reason="local HydroIndex.sqlite not present")
def test_real_db_van_egirdir_salda_habitat_p95(tmp_path: Path, monkeypatch) -> None:
    empty_hdir = tmp_path / "empty_habitat"
    empty_hdir.mkdir()
    monkeypatch.setenv("HYDROINDEX_DB", str(_REAL_DB))
    monkeypatch.setenv("HYDROINDEX_HABITAT_DIR", str(empty_hdir))
    client = TestClient(app_module.app)

    for body_id, expected_name in ((1, "Van Gölü"), (4, "Eğirdir Gölü"), (17, "Salda Gölü")):
        durations_ms: list[float] = []
        payload = None
        for _ in range(10):
            t0 = time.perf_counter()
            res = client.get(f"/api/v1/water-bodies/{body_id}/habitat")
            assert res.status_code == 200
            durations_ms.append((time.perf_counter() - t0) * 1000.0)
            payload = res.json()
        assert payload is not None
        assert payload["water_body"]["name_tr"] == expected_name
        assert payload["scene_ready"] is True
        assert payload["entity_count"] >= HABITAT_MIN_ENTITIES
        assert all(not ent["is_placeholder"] for ent in payload["entities"])
        durations_ms.sort()
        p95 = durations_ms[int(0.95 * len(durations_ms)) - 1]
        assert p95 < 200.0, f"{expected_name} habitat p95 exceeded 200ms: {p95:.1f}ms"
