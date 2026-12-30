"""Tests for the bounded deterministic /catalog API (G2-1, issue #53)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


def _canonical_json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


@pytest.fixture
def catalog_client(tmp_path: Path, monkeypatch):
    db = tmp_path / "catalog.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J1')")
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, oai_identifier)"
        " VALUES (1, 1, 'Katalog makalesi', 'oai:x/1')"
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin, lat, lon, area_km2)"
        " VALUES (?, ?, 'lake', 'Test Havzası', 38.0, 30.0, 12.5)",
        [(1, "Denem Gölü"), (2, "Derinliksiz Göl")],
    )
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method) VALUES (1, 1, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            ("ph", 9.1, "pH", 9.1, "", "2001", 4, "pH 9,1"),
            ("ph", 9.2, "pH", 9.2, "", "2002", 5, "pH 9,2"),
            ("depth", 10.0, "m", 10.0, "m", "2001", 2, "en derin 10 m"),
            ("depth", 10.0, "m", 10.0, "m", "2002", 3, "yine 10 m"),
        ],
    )
    conn.commit()
    conn.close()

    hdir = tmp_path / "habitat"
    hdir.mkdir()
    features = [
        {
            "feature_id": f"f{idx}",
            "feature_key": "island",
            "habitat_zone": "shore_air",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": idx + 1,
            "quote_span": "ada",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
        for idx in range(2)
    ]
    features.append(
        {
            "feature_id": "f9",
            "feature_key": "reed_bed",
            "habitat_zone": "littoral",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 8,
            "quote_span": "sazlık",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
    )
    traits = [
        {
            "trait_id": "t1",
            "trait_key": "soda_lake",
            "scene_effect": "alkaline_character",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 6,
            "quote_span": "sodalı",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        },
        {
            "trait_id": "t2",
            "trait_key": "no_winter_freeze",
            "scene_effect": "ice_free_winter",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 7,
            "quote_span": "donmaz",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        },
    ]
    (hdir / "features.jsonl").write_text(
        "\n".join(json.dumps(row) for row in features) + "\n", encoding="utf-8"
    )
    (hdir / "traits.jsonl").write_text(
        "\n".join(json.dumps(row) for row in traits) + "\n", encoding="utf-8"
    )
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_HABITAT_DIR", str(hdir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "catalog-snapshot")
    return TestClient(app_module.app), hdir


def test_catalog_contract_hashes_slots_and_dedupe(catalog_client) -> None:
    client, _ = catalog_client
    response = client.get("/api/v1/water-bodies/1/catalog")
    assert response.status_code == 200
    assert len(response.content) <= 200 * 1024
    data = response.json()

    assert data["schema"] == "hydroindex.catalog"
    assert data["schema_version"] == "0.1.0-draft"
    assert data["scene_archetype"] == "soda_lake"
    assert data["depth_regime"] == "scaled_corroborated"
    assert data["overflow_count"] == 0
    assert data["total_entity_count"] == 6
    assert data["canonical_entity_count"] == 5

    # Canonical subset matches the raw visible window (seed rule §1.2).
    raw_visible = [
        {
            "key": "env:ph",
            "kind": "environment",
            "zone": "surface",
            "name_tr": "pH Şamandırası",
            "scientific_name": "pH (boyutsuz)",
            "evidence_count": 2,
            "sparse": True,
            "scene_effect": None,
        },
        {
            "key": "feature:island",
            "kind": "feature",
            "zone": "shore_air",
            "name_tr": "Ada / Kuş kolonisi",
            "scientific_name": "feature:island",
            "evidence_count": 1,
            "sparse": False,
            "scene_effect": None,
        },
        {
            "key": "feature:island",
            "kind": "feature",
            "zone": "shore_air",
            "name_tr": "Ada / Kuş kolonisi",
            "scientific_name": "feature:island",
            "evidence_count": 1,
            "sparse": False,
            "scene_effect": None,
        },
        {
            "key": "feature:reed_bed",
            "kind": "feature",
            "zone": "littoral",
            "name_tr": "Sazlık habitatı",
            "scientific_name": "feature:reed_bed",
            "evidence_count": 1,
            "sparse": False,
            "scene_effect": None,
        },
        {
            "key": "trait:no_winter_freeze",
            "kind": "trait",
            "zone": "surface",
            "name_tr": "Kışın donmama olgusu",
            "scientific_name": "trait:no_winter_freeze",
            "evidence_count": 1,
            "sparse": False,
            "scene_effect": "ice_free_winter",
        },
        {
            "key": "trait:soda_lake",
            "kind": "trait",
            "zone": "surface",
            "name_tr": "Sodalı / alkali göl",
            "scientific_name": "trait:soda_lake",
            "evidence_count": 1,
            "sparse": False,
            "scene_effect": "alkaline_character",
        },
    ]
    # Raw order puts feature keys before traits; both island rows stay in the
    # signature window because the API window is raw, not deduplicated.
    signature = hashlib.sha256(_canonical_json(raw_visible)).hexdigest()
    subset = data["canonical_subset"]
    assert subset["schema_version"] == "0.1.0-draft"
    assert subset["depth"] == {
        "max_depth_m": 10.0,
        "evidence": {"paper_id": 1, "page_no": 2, "extraction_method": "pattern-v1"},
    }
    assert subset["habitat"] == {
        "scene_archetype": "soda_lake",
        "overflow_count": 0,
        "visible_entity_count": 6,
        "entity_signature_sha256": signature,
    }
    expected_seed = hashlib.sha256(_canonical_json(subset)).hexdigest()
    assert data["seed_hex"] == expected_seed

    slots = data["slots"]
    assert list(slots) == [
        "sky_atmosphere",
        "shoreline_landform",
        "water_surface_fx",
        "photic_flora",
        "fauna_entities",
        "benthic_substrate",
        "depth_optics",
    ]
    assert slots["sky_atmosphere"]["climate_data"] == "absent"
    assert slots["sky_atmosphere"]["modifiers"] == ["trait:no_winter_freeze"]
    assert slots["shoreline_landform"]["variant"] == "soda_lake"
    assert slots["shoreline_landform"]["entities"] == ["feature:island"]
    assert slots["shoreline_landform"]["modifiers"] == ["trait:soda_lake"]
    assert slots["photic_flora"]["entities"] == ["feature:reed_bed"]
    assert slots["photic_flora"]["empty"] is False
    assert slots["fauna_entities"]["entities"] == []
    assert slots["fauna_entities"]["empty"] is True
    assert slots["depth_optics"]["axis_mode"] == "scaled_corroborated"
    assert slots["depth_optics"]["metrical_axis"] is True
    assert slots["depth_optics"]["max_depth_m"] == 10.0
    assert slots["depth_optics"]["bands_m"]["K1"] == "0–2,5 m (0.25×10; gösterim ekseni)"
    assert slots["depth_optics"]["environment_entities"] == ["env:ph"]

    # Entities are canonical: unique keys sorted by (-evidence_count, key).
    keys = [e["key"] for e in data["entities"]]
    assert keys == [
        "env:ph",
        "feature:island",
        "feature:reed_bed",
        "trait:no_winter_freeze",
        "trait:soda_lake",
    ]
    island = data["entities"][1]
    assert island["evidence_count"] == 2
    assert island["visible_rows"] == 2
    assert island["evidence_link"].endswith("/feature%3Aisland/evidence")
    assert all(e["taxon_group"] is None for e in data["entities"])

    descriptor = {
        "route": "catalog",
        "body_id": 1,
        "version": 1,
        "include_entities": True,
        "after_key": None,
        "limit": 150,
        "snapshot": "catalog-snapshot",
    }
    expected_qhash = hashlib.sha256(_canonical_json(descriptor)).hexdigest()
    assert data["query_hash"] == expected_qhash
    assert data["data_snapshot_hash"] == "catalog-snapshot"

    expected_etag = '"catalog-1-catalog-snapshot-v1"'
    assert response.headers["etag"] == expected_etag
    assert response.headers["cache-control"] == "private, max-age=60, stale-while-revalidate=300"
    assert response.headers["vary"] == "Accept-Encoding"
    not_modified = client.get(
        "/api/v1/water-bodies/1/catalog", headers={"If-None-Match": expected_etag}
    )
    assert not_modified.status_code == 304
    assert not_modified.headers["etag"] == expected_etag
    assert (
        client.get(
            "/api/v1/water-bodies/1/catalog", headers={"If-None-Match": '"other"'}
        ).status_code
        == 200
    )


def test_catalog_pagination_include_entities_and_validation(catalog_client) -> None:
    client, _ = catalog_client
    full_keys = [e["key"] for e in client.get("/api/v1/water-bodies/1/catalog").json()["entities"]]
    first = client.get("/api/v1/water-bodies/1/catalog?limit=2").json()
    assert first["returned_count"] == 2
    assert first["truncated"] is True
    assert first["next_cursor"]
    assert [e["key"] for e in first["entities"]] == full_keys[:2]
    second = client.get(
        "/api/v1/water-bodies/1/catalog",
        params={"limit": 2, "after_key": first["next_cursor"]},
    ).json()
    assert second["returned_count"] == 2
    assert second["truncated"] is True
    third = client.get(
        "/api/v1/water-bodies/1/catalog",
        params={"limit": 2, "after_key": second["next_cursor"]},
    ).json()
    assert third["returned_count"] == 1
    assert third["truncated"] is False
    assert third["next_cursor"] is None
    assert [e["key"] for e in first["entities"]] + [e["key"] for e in second["entities"]] + [
        e["key"] for e in third["entities"]
    ] == full_keys

    no_entities = client.get("/api/v1/water-bodies/1/catalog?include_entities=false").json()
    assert no_entities["entities"] == []
    assert no_entities["returned_count"] == 0

    assert client.get("/api/v1/water-bodies/2/catalog").json()["depth_regime"] == "nominal_absent"
    assert client.get("/api/v1/water-bodies/999/catalog").status_code == 404
    assert client.get("/api/v1/water-bodies/1/catalog?version=2").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?version=0").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?limit=0").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?limit=151").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?limit=x").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?after_key=not-a-cursor").status_code == 422
    assert client.get("/api/v1/water-bodies/1/catalog?include_entities=maybe").status_code == 422


def test_catalog_archetype_uses_canonical_entities_not_truncated_raw_window(catalog_client) -> None:
    """Many GBIF occurrence taxa must not hide a verified soda-lake trait past the raw cap."""
    client, hdir = catalog_client
    occurrences = [
        {
            "occurrence_id": f"occ{idx}",
            "taxon_id": f"gbif:{1000000 + idx}",
            "scientific_name": f"Tur {idx}",
            "water_body_id": "1",
            "license_id": "CC-BY-4.0",
        }
        for idx in range(160)
    ]
    (hdir / "occurrences.jsonl").write_text(
        "\n".join(json.dumps(row) for row in occurrences) + "\n", encoding="utf-8"
    )
    habitat = client.get("/api/v1/water-bodies/1/habitat").json()
    catalog = client.get("/api/v1/water-bodies/1/catalog").json()
    assert habitat["scene_archetype"] == "soda_lake"
    assert catalog["scene_archetype"] == "soda_lake"
    assert catalog["canonical_subset"]["habitat"]["scene_archetype"] == "soda_lake"
    assert catalog["overflow_count"] > 0
