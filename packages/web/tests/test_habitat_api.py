"""Tests for PH.8 read-only habitat scene, entity evidence, and honest layer APIs."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from src.storage import init_db


@pytest.fixture
def habitat_client(tmp_path: Path, monkeypatch):
    db = tmp_path / "habitat_api.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j1', 'J1'), ('j2', 'J2')")
    conn.executemany(
        "INSERT INTO articles (id, journal_id, title, oai_identifier) VALUES (?, ?, ?, ?)",
        [
            (1, 1, "Makale 1", "oai:x/1"),
            (2, 2, "Makale 2", "oai:x/2"),
        ],
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (?, ?, 'lake', 'Van')",
        [(1, "Van Gölü"), (2, "Boş Göl"), (3, "Tuz Gölü"), (4, "Hazar Gölü")],
    )
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, time_precision, page_no, quote_span,"
        " confidence, extraction_method)"
        " VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            (1, "ph", 9.8, "pH", 9.8, "", "2007", "year", 2, "pH 9.8 ölçüldü"),
            (2, "ph", 9.6, "pH", 9.6, "", "2008", "year", 4, "pH 9.6 bulundu"),
            (1, "temperature", 22.0, "°C", 22.0, "°C", "2016", "year", 5, "Sıcaklık 22 °C"),
        ],
    )
    conn.commit()
    conn.close()

    hdir = tmp_path / "habitat"
    hdir.mkdir()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_HABITAT_DIR", str(hdir))
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "snap-ph8")
    return TestClient(app_module.app), hdir


def test_empty_water_body_and_validation_errors(habitat_client) -> None:
    client, _ = habitat_client
    empty = client.get("/api/v1/water-bodies/2/habitat")
    assert empty.status_code == 200
    payload = empty.json()
    assert payload["is_empty"] is True
    assert payload["entities"] == []
    assert payload["lake_section_url"] == "/sular/2"

    assert client.get("/api/v1/water-bodies/999/habitat").status_code == 404
    assert client.get("/api/v1/water-bodies/1/habitat/layer?property=bad").status_code == 400
    assert (
        client.get("/api/v1/water-bodies/1/habitat/layer?property=ph&season=monsoon").status_code
        == 400
    )


def test_buoy_evidence_conflict_and_honest_layer_periods(habitat_client) -> None:
    client, _ = habitat_client
    hab = client.get("/api/v1/water-bodies/1/habitat").json()
    keys = {e["key"] for e in hab["entities"]}
    assert keys == {"env:ph", "env:temperature"}
    assert all(not e["is_placeholder"] for e in hab["entities"])

    ev = client.get("/api/v1/water-bodies/1/habitat/entities/env:ph/evidence?limit=1")
    assert ev.status_code == 200
    ev_data = ev.json()
    assert ev_data["truncated"] is True
    assert ev_data["next_cursor"] is not None
    assert ev_data["items"][0]["evidence_link"].startswith("/makaleler/")

    # Full conflict in 2005-2009
    layer_ok = client.get("/api/v1/water-bodies/1/habitat/layer?property=ph&period=2005").json()
    assert layer_ok["status"] == "ok"
    assert layer_ok["has_conflict"] is True
    assert layer_ok["source_count"] == 2
    assert layer_ok["not_spatial_note"] == "Uzamsal dağılım değildir"

    # Empty period
    layer_empty = client.get("/api/v1/water-bodies/1/habitat/layer?property=ph&period=2000").json()
    assert layer_empty["status"] == "no_data"

    # Year-only rows counted under unknown_season_count when season requested
    layer_season = client.get(
        "/api/v1/water-bodies/1/habitat/layer?property=ph&season=summer"
    ).json()
    assert layer_season["status"] == "no_data"
    assert layer_season["unknown_season_count"] == 2


def test_honest_layer_never_mixes_canonical_units(habitat_client) -> None:
    client, _ = habitat_client
    conn = sqlite3.connect(Path(os.environ["HYDROINDEX_DB"]))
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, time_precision, page_no, quote_span,"
        " confidence, extraction_method)"
        " VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.9, 'pattern-v1')",
        [
            (
                1,
                "conductivity",
                1.2,
                "mS/cm",
                1.2,
                "mS/cm",
                "2016",
                "year",
                6,
                "İletkenlik 1,2 mS/cm",
            ),
            (
                2,
                "conductivity",
                2.5,
                "mS/cm",
                2.5,
                "mS/cm",
                "2017",
                "year",
                7,
                "İletkenlik 2,5 mS/cm",
            ),
            (1, "salinity", 35.0, "‰", 35.0, "‰", "2016", "year", 8, "Tuzluluk 35 ‰"),
        ],
    )
    conn.commit()
    conn.close()

    layer = client.get("/api/v1/water-bodies/1/habitat/layer?property=conductivity_salinity").json()
    assert layer["status"] == "ok"
    assert layer["unit_si"] == "mS/cm"
    assert (layer["min_value_si"], layer["max_value_si"]) == (1.2, 2.5)
    assert layer["mixed_units"] == ["‰"]
    assert layer["excluded_observation_count"] == 1


def test_habitat_artifacts_gate_mentions_and_human_verified_traits(habitat_client) -> None:
    client, hdir = habitat_client
    schema = pa.schema(
        [
            ("mention_id", pa.string()),
            ("paper_id", pa.string()),
            ("page_no", pa.int64()),
            ("water_body_id", pa.string()),
            ("link_scope", pa.string()),
            ("taxon_id", pa.string()),
            ("matched_name", pa.string()),
            ("taxon_name", pa.string()),
            ("rank", pa.string()),
            ("taxonomic_status", pa.string()),
            ("mention_type", pa.string()),
            ("habitat_zone", pa.string()),
            ("zone_quote", pa.string()),
            ("quote_span", pa.string()),
            ("extraction_method", pa.string()),
        ]
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "mention_id": "m1",
                    "paper_id": "1",
                    "page_no": 2,
                    "water_body_id": "1",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "pelagic",
                    "zone_quote": "pelajik",
                    "quote_span": "Alburnus tarichi pelajik sularda",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m2",
                    "paper_id": "2",
                    "page_no": 3,
                    "water_body_id": "1",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "absence",
                    "habitat_zone": "benthic",
                    "zone_quote": "dip",
                    "quote_span": "dipte bulunmamaktadır",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m3",
                    "paper_id": "2",
                    "page_no": 4,
                    "water_body_id": "1",
                    "link_scope": "same_paper",
                    "taxon_id": "gbif:9999999",
                    "matched_name": "Cyprinus carpio",
                    "taxon_name": "Cyprinus carpio",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "littoral",
                    "zone_quote": "kıyı",
                    "quote_span": "zayıf bağ",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m4",
                    "paper_id": "2",
                    "page_no": 5,
                    "water_body_id": "2",
                    "link_scope": "same_paper",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "pelagic",
                    "zone_quote": "pelajik",
                    "quote_span": "Alburnus tarichi başka makalede",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m5",
                    "paper_id": "2",
                    "page_no": 6,
                    "water_body_id": "3",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:2361843",
                    "matched_name": "Alburnus tarichi",
                    "taxon_name": "Alburnus tarichi",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "absence",
                    "habitat_zone": "benthic",
                    "zone_quote": "dip",
                    "quote_span": "diğer gölde bulunmamaktadır",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m6",
                    "paper_id": "1",
                    "page_no": 7,
                    "water_body_id": "1",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:7777777",
                    "matched_name": "Rutilus rutilus",
                    "taxon_name": "Rutilus rutilus",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "littoral",
                    "zone_quote": "kıyı",
                    "quote_span": "Rutilus rutilus kıyıda",
                    "extraction_method": "taxon-mentions-v1",
                },
                {
                    "mention_id": "m7",
                    "paper_id": "2",
                    "page_no": 8,
                    "water_body_id": "4",
                    "link_scope": "same_page",
                    "taxon_id": "gbif:7777777",
                    "matched_name": "Rutilus rutilus",
                    "taxon_name": "Rutilus rutilus",
                    "rank": "species",
                    "taxonomic_status": "ACCEPTED",
                    "mention_type": "presence",
                    "habitat_zone": "pelagic",
                    "zone_quote": "pelajik",
                    "quote_span": "Rutilus rutilus diğer gölde",
                    "extraction_method": "taxon-mentions-v1",
                },
            ],
            schema=schema,
        ),
        hdir / "taxon-mentions.parquet",
    )

    traits = [
        {
            "trait_id": "t1",
            "trait_key": "no_winter_freeze",
            "scene_effect": "ice_free_winter",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 2,
            "quote_span": "Van Gölü tuzluluk yüzünden donmaz",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        },
        {
            "trait_id": "t2",
            "trait_key": "soda_lake",
            "scene_effect": "alkaline_character",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 2,
            "quote_span": "sodalı göl",
            "extraction_method": "habitat-traits-v1",
            "review_status": "machine_checked",
        },
    ]
    (hdir / "traits.jsonl").write_text(
        "\n".join(json.dumps(t) for t in traits) + "\n", encoding="utf-8"
    )

    hab = client.get("/api/v1/water-bodies/1/habitat").json()
    keys = {e["key"] for e in hab["entities"]}
    assert "taxon:gbif:2361843" in keys
    assert "taxon:gbif:9999999" not in keys  # same_paper stays out of scene
    assert "trait:no_winter_freeze" in keys
    assert "trait:soda_lake" not in keys  # machine_checked stays out of scene

    taxon_ev = client.get(
        "/api/v1/water-bodies/1/habitat/entities/taxon:gbif:2361843/evidence"
    ).json()
    assert len(taxon_ev["presence_rows"]) == 1
    assert len(taxon_ev["other_mention_rows"]) == 1
    assert taxon_ev["other_mention_rows"][0]["mention_type"] == "absence"
    # Weak (same_paper) and absence mentions in other bodies are not occurrences there.
    assert taxon_ev["other_waters"] == []

    weak_ev = client.get(
        "/api/v1/water-bodies/1/habitat/entities/taxon:gbif:9999999/evidence"
    ).json()
    assert len(weak_ev["weak_links"]) == 1

    strong_ev = client.get(
        "/api/v1/water-bodies/1/habitat/entities/taxon:gbif:7777777/evidence"
    ).json()
    assert strong_ev["other_waters"] == ["4"]


def test_snapshot_hash_tracks_habitat_artifacts(habitat_client, monkeypatch) -> None:
    """A changed habitat artifact must move both scene and provenance hashes."""
    client, hdir = habitat_client
    monkeypatch.delenv("HYDROINDEX_SNAPSHOT_SHA256", raising=False)

    before = client.get("/api/v1/water-bodies/1/habitat").json()
    repeats = client.get("/api/v1/water-bodies/1/habitat").json()
    assert repeats["data_snapshot_hash"] == before["data_snapshot_hash"]
    assert repeats["query_hash"] == before["query_hash"]
    assert "feature:reed_bed" not in {e["key"] for e in before["entities"]}

    feature = {
        "feature_id": "f1",
        "feature_key": "reed_bed",
        "water_body_id": "1",
        "paper_id": "1",
        "page_no": 2,
        "quote_span": "Sazlık habitatı gölün kuzey kıyısında",
        "extraction_method": "habitat-traits-v1",
        "review_status": "human_verified",
    }
    (hdir / "features.jsonl").write_text(json.dumps(feature) + "\n", encoding="utf-8")

    after = client.get("/api/v1/water-bodies/1/habitat").json()
    assert after["data_snapshot_hash"] != before["data_snapshot_hash"]
    assert after["query_hash"] != before["query_hash"]
    assert "feature:reed_bed" in {e["key"] for e in after["entities"]}


def test_taxon_evidence_paginates_past_limit_and_reports_remaining(habitat_client) -> None:
    client, hdir = habitat_client
    schema = pa.schema(
        [
            ("mention_id", pa.string()),
            ("paper_id", pa.string()),
            ("page_no", pa.int64()),
            ("water_body_id", pa.string()),
            ("link_scope", pa.string()),
            ("taxon_id", pa.string()),
            ("matched_name", pa.string()),
            ("mention_type", pa.string()),
            ("quote_span", pa.string()),
            ("extraction_method", pa.string()),
        ]
    )
    rows = [
        {
            "mention_id": f"m{idx:03d}",
            "paper_id": "1" if idx < 28 else "2",
            "page_no": idx // 5 + 1,
            "water_body_id": "1",
            "link_scope": "same_page",
            "taxon_id": "gbif:5555555",
            "matched_name": "Testus paginus",
            "mention_type": "presence",
            "quote_span": f"kanıt {idx}",
            "extraction_method": "taxon-mentions-v1",
        }
        for idx in range(55)
    ]
    rows.extend(
        {
            "mention_id": f"other-{idx}",
            "paper_id": "1",
            "page_no": 1,
            "water_body_id": str(100 + idx),
            "link_scope": "same_page",
            "taxon_id": "gbif:5555555",
            "matched_name": "Testus paginus",
            "mention_type": "presence",
            "quote_span": "başka su",
            "extraction_method": "taxon-mentions-v1",
        }
        for idx in range(11)
    )
    pq.write_table(
        pa.Table.from_pylist(rows, schema=schema),
        hdir / "taxon-mentions.parquet",
    )

    url = "/api/v1/water-bodies/1/habitat/entities/taxon:gbif:5555555/evidence"
    first = client.get(url)
    assert first.status_code == 200
    first_data = first.json()
    assert len(first_data["presence_rows"]) == 50
    assert first_data["truncated"] is True
    assert first_data["remaining_count"] == 5
    assert first_data["next_cursor"]
    assert first_data["other_waters"] == [str(100 + idx) for idx in range(10)]
    assert first_data["other_waters_truncated"] is True

    second = client.get(url, params={"after": first_data["next_cursor"]})
    assert second.status_code == 200
    second_data = second.json()
    assert len(second_data["presence_rows"]) == 5
    assert second_data["truncated"] is False
    assert second_data["next_cursor"] is None
    assert second_data["remaining_count"] == 0

    expected = sorted(
        (row for row in rows if row["water_body_id"] == "1"),
        key=lambda row: (row["paper_id"], row["page_no"], row["mention_id"]),
    )
    returned_ids = [
        row["mention_id"] for data in (first_data, second_data) for row in data["presence_rows"]
    ]
    assert returned_ids == [row["mention_id"] for row in expected]

    assert client.get(url, params={"limit": 201}).status_code == 422
    assert (
        client.get(
            "/api/v1/water-bodies/1/habitat/entities/taxon:gbif:0000000/evidence"
        ).status_code
        == 404
    )
    assert client.get(url, params={"after": "not-a-cursor"}).status_code == 400


def test_feature_and_trait_evidence_paginate_to_last_page(habitat_client) -> None:
    client, hdir = habitat_client
    features = [
        {
            "feature_id": f"f{idx:03d}",
            "feature_key": "microbialite",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": idx // 10 + 1,
            "quote_span": f"mikrobiyalit {idx}",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
        for idx in range(55)
    ]
    traits = [
        {
            "trait_id": f"t{idx:03d}",
            "trait_key": "no_winter_freeze",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": idx // 10 + 1,
            "quote_span": f"donmaz {idx}",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
        for idx in range(12)
    ]
    (hdir / "features.jsonl").write_text(
        "\n".join(json.dumps(row) for row in features) + "\n", encoding="utf-8"
    )
    (hdir / "traits.jsonl").write_text(
        "\n".join(json.dumps(row) for row in traits) + "\n", encoding="utf-8"
    )

    feature_url = "/api/v1/water-bodies/1/habitat/entities/feature:microbialite/evidence"
    feature_first = client.get(feature_url).json()
    assert len(feature_first["presence_rows"]) == 50
    assert feature_first["truncated"] is True
    assert feature_first["remaining_count"] == 5
    feature_last = client.get(feature_url, params={"after": feature_first["next_cursor"]}).json()
    assert len(feature_last["presence_rows"]) == 5
    assert feature_last["truncated"] is False
    assert feature_last["next_cursor"] is None
    assert client.get(feature_url, params={"limit": 201}).status_code == 422

    trait_url = "/api/v1/water-bodies/1/habitat/entities/trait:no_winter_freeze/evidence"
    trait_first = client.get(trait_url, params={"limit": 5}).json()
    assert len(trait_first["presence_rows"]) == 5
    assert trait_first["truncated"] is True
    trait_second = client.get(
        trait_url, params={"after": trait_first["next_cursor"], "limit": 5}
    ).json()
    assert len(trait_second["presence_rows"]) == 5
    assert trait_second["truncated"] is True
    trait_last = client.get(
        trait_url, params={"after": trait_second["next_cursor"], "limit": 5}
    ).json()
    assert len(trait_last["presence_rows"]) == 2
    assert trait_last["truncated"] is False

    assert (
        client.get("/api/v1/water-bodies/1/habitat/entities/feature:unknown/evidence").status_code
        == 404
    )
    assert (
        client.get("/api/v1/water-bodies/1/habitat/entities/trait:unknown/evidence").status_code
        == 404
    )
    assert (
        client.get("/api/v1/water-bodies/1/habitat/entities/unknown:thing/evidence").status_code
        == 404
    )


def test_habitat_api_latency_p95_under_200ms(habitat_client) -> None:
    client, _ = habitat_client
    durations_ms: list[float] = []
    for _ in range(20):
        t0 = time.perf_counter()
        res = client.get("/api/v1/water-bodies/1/habitat")
        assert res.status_code == 200
        durations_ms.append((time.perf_counter() - t0) * 1000.0)
    durations_ms.sort()
    p95 = durations_ms[int(0.95 * len(durations_ms)) - 1]
    assert p95 < 200.0


def _occurrence(occurrence_id: str, taxon_id: str, body_id: int) -> dict:
    return {
        "occurrence_id": occurrence_id,
        "taxon_id": taxon_id,
        "scientific_name": f"Tür {taxon_id}",
        "water_body_id": str(body_id),
        "license_id": "CC-BY-4.0",
    }


def _write_occurrences(hdir: Path, rows: list[dict]) -> Path:
    path = hdir / "occurrences.jsonl"
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return path


def test_occurrences_cache_hit_does_not_reparse(habitat_client, monkeypatch) -> None:
    """A repeated scene request must reuse the parsed corpus, not reopen the file."""
    client, hdir = habitat_client
    path = _write_occurrences(hdir, [_occurrence("o1", "gbif:1", 1)])
    real_open = Path.open
    opened: list[Path] = []

    def counting_open(self, *args, **kwargs):
        opened.append(self)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", counting_open)

    first = client.get("/api/v1/water-bodies/1/habitat").json()
    assert "taxon:gbif:1" in {e["key"] for e in first["entities"]}
    assert opened.count(path) == 1

    opened.clear()
    second = client.get("/api/v1/water-bodies/1/habitat").json()
    assert second["entities"] == first["entities"]
    assert opened.count(path) == 0


def test_occurrence_artifact_change_and_disappearance_invalidate(habitat_client) -> None:
    """A changed or deleted occurrences artifact must never serve the old rows."""
    client, hdir = habitat_client
    path = _write_occurrences(hdir, [_occurrence("o1", "gbif:1", 1)])
    before = client.get("/api/v1/water-bodies/1/habitat").json()
    assert "taxon:gbif:1" in {e["key"] for e in before["entities"]}

    stat = path.stat()
    _write_occurrences(hdir, [_occurrence("o2", "gbif:2", 1)])
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    after = client.get("/api/v1/water-bodies/1/habitat").json()
    keys = {e["key"] for e in after["entities"]}
    assert "taxon:gbif:2" in keys
    assert "taxon:gbif:1" not in keys

    path.unlink()
    gone = client.get("/api/v1/water-bodies/1/habitat").json()
    assert not any(e["key"].startswith("taxon:") for e in gone["entities"])


def test_occurrence_index_filters_per_water_body(habitat_client) -> None:
    """Rows are grouped by water body, so a second body sees only its own records."""
    client, hdir = habitat_client
    _write_occurrences(
        hdir,
        [
            _occurrence("o1", "gbif:11", 1),
            _occurrence("o2", "gbif:22", 2),
            _occurrence("o3", "gbif:11", 2),
        ],
    )

    first_keys = {e["key"] for e in client.get("/api/v1/water-bodies/1/habitat").json()["entities"]}
    assert {key for key in first_keys if key.startswith("taxon:")} == {"taxon:gbif:11"}

    second_keys = {
        e["key"] for e in client.get("/api/v1/water-bodies/2/habitat").json()["entities"]
    }
    assert {key for key in second_keys if key.startswith("taxon:")} == {
        "taxon:gbif:11",
        "taxon:gbif:22",
    }

    evidence = client.get("/api/v1/water-bodies/2/habitat/entities/taxon:gbif:11/evidence").json()
    assert [row["occurrence_id"] for row in evidence["occurrence_rows"]] == ["o3"]


def test_habitat_dedupe_cursor_and_additive_contract(habitat_client) -> None:
    """Habitat entities dedupe by key, paginate with after_key, and keep raw stats."""
    client, hdir = habitat_client
    features = [
        {
            "feature_id": f"f{idx}",
            "feature_key": "reed_bed",
            "habitat_zone": "littoral",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": idx + 1,
            "quote_span": f"sazlık {idx}",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
        for idx in range(5)
    ]
    traits = [
        {
            "trait_id": "t1",
            "trait_key": "no_winter_freeze",
            "scene_effect": "ice_free_winter",
            "water_body_id": "1",
            "paper_id": "1",
            "page_no": 9,
            "quote_span": "donmaz",
            "extraction_method": "habitat-traits-v1",
            "review_status": "human_verified",
        }
    ]
    (hdir / "features.jsonl").write_text(
        "\n".join(json.dumps(row) for row in features) + "\n", encoding="utf-8"
    )
    (hdir / "traits.jsonl").write_text(
        "\n".join(json.dumps(row) for row in traits) + "\n", encoding="utf-8"
    )

    payload = client.get("/api/v1/water-bodies/1/habitat").json()
    # Raw rows: 2 env + 5 feature + 1 trait = 8; unique keys: env:ph, env:temperature,
    # feature:reed_bed, trait:no_winter_freeze = 4.
    assert payload["total_entity_count"] == 8
    assert payload["canonical_entity_count"] == 4
    assert payload["returned_count"] == 4
    assert payload["truncated"] is False
    assert payload["next_cursor"] is None
    assert payload["entity_count"] == 8
    assert payload["overflow_count"] == 0
    assert payload["schema_version"] == "1.0"
    assert payload["archetype_version"] == "1"
    keys = [e["key"] for e in payload["entities"]]
    assert len(keys) == len(set(keys)) == 4
    # Existing ordering rule: (-evidence_count, key); reed_bed sums 5 rows.
    assert keys == ["feature:reed_bed", "env:ph", "env:temperature", "trait:no_winter_freeze"]
    assert all(
        e["evidence_link"].startswith("/api/v1/water-bodies/1/habitat/entities/")
        for e in payload["entities"]
    )
    assert all(e["taxon_group"] is None for e in payload["entities"])
    reed = next(e for e in payload["entities"] if e["key"] == "feature:reed_bed")
    assert reed["evidence_count"] == 5
    assert reed["visible_rows"] == 5
    assert reed["evidence_link"].endswith("/feature%3Areed_bed/evidence")
    assert "feature:reed_bed" in {e["key"] for e in payload["zones"]["littoral"]}
    # Legacy layers/zones remain based on the raw visible window.
    layers = {layer["layer"]: layer for layer in payload["layers"]}
    assert set(layers) == {"L1", "L2", "L3"}

    first = client.get("/api/v1/water-bodies/1/habitat?limit=2").json()
    assert first["returned_count"] == 2
    assert first["truncated"] is True
    assert first["next_cursor"]
    second = client.get(
        "/api/v1/water-bodies/1/habitat",
        params={"limit": 2, "after_key": first["next_cursor"]},
    ).json()
    assert second["returned_count"] == 2
    assert second["truncated"] is False
    assert second["next_cursor"] is None
    assert [e["key"] for e in first["entities"]] + [e["key"] for e in second["entities"]] == keys
    # A stable raw key is accepted as after_key too.
    raw_cursor = client.get("/api/v1/water-bodies/1/habitat", params={"after_key": keys[0]}).json()
    assert [e["key"] for e in raw_cursor["entities"]] == keys[1:]

    assert client.get("/api/v1/water-bodies/1/habitat?limit=0").status_code == 422
    assert client.get("/api/v1/water-bodies/1/habitat?limit=151").status_code == 422
    assert client.get("/api/v1/water-bodies/1/habitat?limit=abc").status_code == 422
    assert client.get("/api/v1/water-bodies/1/habitat?after_key=not-a-cursor").status_code == 422
    assert client.get("/api/v1/water-bodies/1/habitat?after_key=-1").status_code == 422
    assert client.get("/api/v1/water-bodies/999/habitat").status_code == 404


def test_habitat_taxon_group_is_explicit_or_null_never_guessed(habitat_client) -> None:
    client, hdir = habitat_client
    rows = [
        {
            "occurrence_id": "o1",
            "taxon_id": "gbif:111",
            "scientific_name": "Alburnus tarichi",
            "water_body_id": "1",
            "license_id": "CC-BY-4.0",
            "taxon_group": "fish",
        },
        {
            "occurrence_id": "o2",
            "taxon_id": "gbif:222",
            "scientific_name": "Larus armenicus",
            "water_body_id": "1",
            "license_id": "CC-BY-4.0",
        },
    ]
    _write_occurrences(hdir, rows)
    entities = client.get("/api/v1/water-bodies/1/habitat").json()["entities"]
    by_key = {e["key"]: e for e in entities}
    assert by_key["taxon:gbif:111"]["taxon_group"] == "fish"
    assert by_key["taxon:gbif:222"]["taxon_group"] is None
