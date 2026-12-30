"""Stage 2 #29: env wiring, drawer bibliography fallback, GBIF label, L1/L2/L3."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hydroindex_web import app as app_module
from hydroindex_web.deps import _db_path, _gold_dir, _session
from src.storage import init_db


@pytest.fixture
def atlas_client(tmp_path: Path, monkeypatch):
    db = tmp_path / "atlas29.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('journ', 'Journal of Lakes')")
    conn.execute(
        "INSERT INTO articles (id, journal_id, title, oai_identifier, doi,"
        " publication_date, journal_title, volume, issue)"
        " VALUES (1, 1, 'Van Golu Baliklari', 'oai:x/42', '10.1000/van.42',"
        " '2019-05-01', 'Journal of Lakes', '12', '3')"
    )
    conn.executemany(
        "INSERT INTO authors (article_id, name) VALUES (1, ?)", [("A. Yilmaz",), ("B. Demir",)]
    )
    conn.execute(
        "INSERT INTO water_bodies (id, name_tr, type, basin) VALUES (1, 'Van Golu', 'lake', 'Van')"
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, time_precision, page_no,"
        " quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'ph', 9.8, 'pH', 9.8, '', '2007', 'year', 7,"
        " 'pH 9.8 olculdu', 0.9, 'pattern-v1')"
    )
    conn.commit()
    conn.close()

    gold = tmp_path / "gold"
    (gold / "habitat").mkdir(parents=True)
    (tmp_path / "pdfs").mkdir()
    monkeypatch.setenv("HYDROINDEX_DB", str(db))
    monkeypatch.setenv("HYDROINDEX_GOLD", str(gold))
    monkeypatch.setenv("HYDROINDEX_PDF_DIR", str(tmp_path / "pdfs"))
    monkeypatch.delenv("HYDROINDEX_HABITAT_DIR", raising=False)
    monkeypatch.setenv("HYDROINDEX_SNAPSHOT_SHA256", "snap-29")
    return TestClient(app_module.app), db, gold


def _write_gbif_occurrence(gold: Path) -> None:
    row = {
        "occurrence_id": "o1",
        "taxon_id": "gbif:2361843",
        "scientific_name": "Alburnus tarichi",
        "water_body_id": "1",
        "license_id": "CC-BY-4.0",
    }
    (gold / "habitat" / "occurrences.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def test_env_override_opens_fixture_db_and_gold_habitat(atlas_client) -> None:
    client, db, gold = atlas_client
    assert _db_path() == db
    assert _gold_dir() == gold
    _write_gbif_occurrence(gold)  # lives under HYDROINDEX_GOLD/habitat only
    with _session() as conn, pytest.raises(sqlite3.OperationalError):
        conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('x', 'lake')")
    scene = client.get("/api/v1/water-bodies/1/habitat").json()
    keys = {ent["key"] for ent in scene["entities"]}
    assert "taxon:gbif:2361843" in keys  # proves gold -> habitat wiring


def test_drawer_fallback_bibliography_when_pdf_absent(atlas_client) -> None:
    client, _db, _gold = atlas_client
    ev = client.get("/api/v1/water-bodies/1/habitat/entities/env:ph/evidence").json()
    assert ev["items"], ev
    item = ev["items"][0]
    assert item["quote_span"] == "pH 9.8 olculdu"
    assert item["page_no"] == 7
    assert item["pdf_url"] is None
    assert item["pdf_present"] is False
    assert item["source_label"] == "DergiPark"
    bib = item["bibliography"]
    assert bib["authors"] == ["A. Yilmaz", "B. Demir"]
    assert bib["year"] == 2019
    assert bib["title"] == "Van Golu Baliklari"
    assert bib["journal"] == "Journal of Lakes"
    assert bib["volume"] == "12"
    assert bib["issue"] == "3"
    assert bib["doi"] == "10.1000/van.42"
    assert bib["dergipark_url"] == "https://dergipark.org.tr/tr/pub/journ/article/42"
    assert bib["source_label"] == "DergiPark"


def test_gbif_entities_labelled_gbif_never_dergipark(atlas_client) -> None:
    client, _db, gold = atlas_client
    _write_gbif_occurrence(gold)
    scene = client.get("/api/v1/water-bodies/1/habitat").json()
    gbif = next(e for e in scene["entities"] if e["key"] == "taxon:gbif:2361843")
    assert gbif["source"] == "GBIF"
    assert gbif["source_label"] == "GBIF"
    ev = client.get("/api/v1/water-bodies/1/habitat/entities/taxon:gbif:2361843/evidence").json()
    assert ev["source_labels"] == ["GBIF"]
    assert ev["occurrence_rows"]
    for row in ev["occurrence_rows"]:
        assert row["source_label"] == "GBIF"
        assert row["bibliography"] is None


def test_scene_layers_l1_l2_l3_with_honest_basin_no_data(atlas_client) -> None:
    client, _db, _gold = atlas_client
    scene = client.get("/api/v1/water-bodies/1/habitat").json()
    layers = {layer["layer"]: layer for layer in scene["layers"]}
    assert set(layers) == {"L1", "L2", "L3"}
    assert [z["zone"] for z in layers["L1"]["zones"]] == ["surface", "pelagic", "benthic"]
    assert [z["zone"] for z in layers["L2"]["zones"]] == ["shore_air", "littoral"]
    assert layers["L3"]["zones"] == [{"zone": "basin", "entity_count": 0, "has_data": False}]
    assert layers["L3"]["has_data"] is False
    assert "basin" in scene["zones"]
    assert scene["zones"]["basin"] == []
