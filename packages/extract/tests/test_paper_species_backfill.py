"""Tests for the Layer 1 paper-species backfill extractor (issue #27)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from hydroindex_core.tr_fold import tr_fold
from hydroindex_extract import habitat_cli
from hydroindex_extract.paper_species_backfill import (
    is_valid_backfill_row,
    load_species_ids,
    rows_from_mentions,
    write_species_rows,
)


def _mention(**overrides: object) -> dict:
    base: dict = {
        "paper_id": "10",
        "page_no": 2,
        "quote_span": "Van Gölü pelajik sularında Alburnus tarichi yaşar.",
        "extraction_method": "taxon-mentions-v1",
        "taxon_name": "Alburnus tarichi",
        "matched_name": "Alburnus tarichi",
        "taxon_id": "gbif:2361843",
        "mention_type": "presence",
        "habitat_zone": "pelagic",
        "link_scope": "same_page",
        "water_body_id": "1",
    }
    base.update(overrides)
    return base


def test_rows_from_mentions_filters_and_dedupes() -> None:
    mentions = [
        _mention(page_no=5),
        _mention(page_no=2),  # earliest page wins for the same key
        _mention(mention_type="absence"),  # strict presence only
        _mention(link_scope="same_paper"),  # paper-level link out
        _mention(water_body_id="99"),  # not a flagship
        _mention(taxon_id=None),  # unresolved taxon out
        _mention(quote_span=""),  # broken evidence chain out
        _mention(
            paper_id="11",
            taxon_name="Cyprinus carpio",
            matched_name="Cyprinus carpio",
            taxon_id="gbif:2366596",
            water_body_id="4",
            quote_span="Eğirdir Gölü kıyı sazlık habitatında Cyprinus carpio yaygındır.",
        ),
    ]
    rows = rows_from_mentions(
        mentions,
        flagship_body_ids=frozenset({1, 4, 17}),
        species_id_by_key={tr_fold("alburnus tarichi"): 40},
    )
    assert [(r["paper_id"], r["water_body_id"], r["page_no"]) for r in rows] == [
        ("10", 1, 2),
        ("11", 4, 2),
    ]
    assert rows[0]["species_id"] == 40
    assert rows[1]["species_id"] is None
    assert all(is_valid_backfill_row(r) for r in rows)
    assert all(r["source"] == "DergiPark" for r in rows)
    assert all(r["gbif_taxon_id"].startswith("gbif:") for r in rows)
    assert all(r["review_status"] == "machine_checked" for r in rows)


def test_load_species_ids_strips_authority_suffix() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE species (id INTEGER PRIMARY KEY, scientific_name TEXT,"
        " vernacular_tr TEXT, taxon_id TEXT, source TEXT)"
    )
    conn.execute(
        "INSERT INTO species VALUES (40, 'Alburnus tarichi (Güldenstädt, 1814)',"
        " 'inci kefali', 'gbif:2362899', 'gbif')"
    )
    mapping = load_species_ids(conn)
    assert mapping[tr_fold("Alburnus tarichi")] == 40
    assert mapping[tr_fold("inci kefali")] == 40


def test_write_species_rows_inserts_species_and_is_idempotent() -> None:
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE species (id INTEGER PRIMARY KEY, scientific_name TEXT,"
        " vernacular_tr TEXT, taxon_id TEXT, source TEXT)"
    )
    conn.execute(
        "CREATE TABLE paper_species (id INTEGER PRIMARY KEY, paper_id INTEGER,"
        " species_id INTEGER, water_body_id INTEGER, count_value REAL,"
        " count_unit TEXT, life_stage TEXT, habitat TEXT, page_no INTEGER, quote TEXT)"
    )
    rows = rows_from_mentions(
        [_mention()],
        flagship_body_ids=frozenset({1}),
        species_id_by_key={},
    )
    assert rows
    assert write_species_rows(conn, rows) == 1
    assert write_species_rows(conn, rows) == 0  # idempotent re-apply
    assert write_species_rows(conn, [{**rows[0], "quote_span": ""}]) == 0
    stored = conn.execute(
        "SELECT ps.page_no, substr(ps.quote, 1, 20), s.scientific_name, s.source"
        " FROM paper_species ps JOIN species s ON s.id = ps.species_id"
    ).fetchall()
    assert stored == [(2, "Van Gölü pelajik sul", "Alburnus tarichi", "gbif")]


def test_backfill_cli_offline_end_to_end(tmp_path: Path) -> None:
    db = tmp_path / "ops.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, type TEXT)")
    conn.execute("CREATE TABLE water_body_aliases (water_body_id INTEGER, alias TEXT)")
    conn.execute("CREATE TABLE paper_water_body (paper_id INTEGER, water_body_id INTEGER)")
    conn.execute(
        "CREATE TABLE species (id INTEGER PRIMARY KEY, scientific_name TEXT,"
        " vernacular_tr TEXT, taxon_id TEXT, source TEXT)"
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, ?)",
        [(1, "Van Gölü", "lake"), (4, "Eğirdir Gölü", "lake")],
    )
    conn.execute("INSERT INTO paper_water_body VALUES (10, 1)")
    conn.execute(
        "INSERT INTO species VALUES (40, 'Alburnus tarichi (Güldenstädt, 1814)',"
        " NULL, 'gbif:2362899', 'gbif')"
    )
    conn.commit()
    conn.close()

    pages = tmp_path / "pages.parquet"
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "paper_id": "10",
                    "page_no": 2,
                    "text": "Van Gölü pelajik sularında Alburnus tarichi yaşar.",
                },
                {
                    "paper_id": "10",
                    "page_no": 4,
                    "text": "Van Gölü bentik bölgede Gammarus lacustris dipte bulunmamaktadır.",
                },
                {
                    "paper_id": "11",
                    "page_no": 1,
                    "text": "Eğirdir Gölü kıyı sazlık habitatında Cyprinus carpio yaygındır.",
                },
            ]
        ),
        pages,
    )
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cache_rows = []
    for taxon_id, name in [
        ("gbif:2361843", "Alburnus tarichi"),
        ("gbif:2218499", "Gammarus lacustris"),
        ("gbif:2366596", "Cyprinus carpio"),
    ]:
        cache_rows.append(
            {
                "key": tr_fold(name),
                "record": {
                    "taxon_id": taxon_id,
                    "canonical_name": name,
                    "scientific_name": name,
                    "rank": "species",
                    "match_type": "EXACT",
                    "taxonomic_status": "ACCEPTED",
                },
            }
        )
    (cache_dir / "taxon-cache.jsonl").write_text(
        "\n".join(json.dumps(r) for r in cache_rows) + "\n", encoding="utf-8"
    )

    out_jsonl = tmp_path / "paper-species-backfill.jsonl"
    manifest = tmp_path / "paper-species-backfill.manifest.json"
    rc = habitat_cli.main(
        [
            "backfill-paper-species",
            "--db",
            str(db),
            "--pages-parquet",
            str(pages),
            "--cache-dir",
            str(cache_dir),
            "--output-jsonl",
            str(out_jsonl),
            "--manifest",
            str(manifest),
            "--body-ids",
            "1,4,17",
            "--offline",
        ]
    )
    assert rc == 0
    rows = [json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines()]
    assert [(r["scientific_name"], r["water_body_id"]) for r in rows] == [
        ("Alburnus tarichi", 1),
        ("Cyprinus carpio", 4),
    ]
    assert rows[0]["species_id"] == 40
    assert all(is_valid_backfill_row(r) for r in rows)
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    assert manifest_data["record_count"] == 2
    assert manifest_data["flagship_body_ids"] == [1, 4, 17]
