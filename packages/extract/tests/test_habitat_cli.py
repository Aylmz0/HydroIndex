"""Tests for PH.5/PH.7 operational habitat extraction, calibration, and review CLI."""

from __future__ import annotations

import gzip
import json
import sqlite3
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hydroindex_core.tr_fold import tr_fold
from hydroindex_extract import habitat_cli


def _seed_db_and_pages(tmp_path: Path) -> tuple[Path, Path]:
    db = tmp_path / "ops.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, type TEXT)")
    conn.execute("CREATE TABLE water_body_aliases (water_body_id INTEGER, alias TEXT)")
    conn.execute("CREATE TABLE paper_water_body (paper_id INTEGER, water_body_id INTEGER)")
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, ?)",
        [(1, "Van Gölü", "lake"), (4, "Eğirdir Gölü", "lake")],
    )
    conn.execute("INSERT INTO water_body_aliases VALUES (1, 'Lake Van')")
    conn.execute("INSERT INTO paper_water_body VALUES (10, 1)")
    conn.commit()
    conn.close()

    pages_parquet = tmp_path / "pages.parquet"
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "paper_id": "10",
                    "page_no": 2,
                    "text": (
                        "Van Gölü pelajik sularında Alburnus tarichi yaşar; tabanda "
                        "mikrobiyalit kuleleri vardır ve yüksek tuzluluk nedeniyle kışın donmaz."
                    ),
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
        pages_parquet,
    )
    return db, pages_parquet


def test_extract_mentions_cli_offline_streaming_and_rss(tmp_path: Path, capsys) -> None:
    db, pages = _seed_db_and_pages(tmp_path)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cache_rows = [
        {
            "key": tr_fold("Alburnus tarichi"),
            "record": {
                "taxon_id": "gbif:2361843",
                "canonical_name": "Alburnus tarichi",
                "scientific_name": "Alburnus tarichi",
                "rank": "species",
                "match_type": "EXACT",
                "taxonomic_status": "ACCEPTED",
            },
        },
        {
            "key": tr_fold("Gammarus lacustris"),
            "record": {
                "taxon_id": "gbif:2218499",
                "canonical_name": "Gammarus lacustris",
                "scientific_name": "Gammarus lacustris",
                "rank": "species",
                "match_type": "EXACT",
                "taxonomic_status": "ACCEPTED",
            },
        },
        {
            "key": tr_fold("Cyprinus carpio"),
            "record": {
                "taxon_id": "gbif:2366596",
                "canonical_name": "Cyprinus carpio",
                "scientific_name": "Cyprinus carpio",
                "rank": "species",
                "match_type": "EXACT",
                "taxonomic_status": "ACCEPTED",
            },
        },
    ]
    (cache_dir / "taxon-cache.jsonl").write_text(
        "\n".join(json.dumps(r) for r in cache_rows) + "\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    rc = habitat_cli.main(
        [
            "extract-mentions",
            "--db",
            str(db),
            "--pages-parquet",
            str(pages),
            "--cache-dir",
            str(cache_dir),
            "--output-dir",
            str(out_dir),
            "--offline",
        ]
    )
    assert rc == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["accepted_count"] == 3
    assert summary["peak_rss_mb"] > 0
    assert (out_dir / "taxon-mentions.parquet").is_file()
    written = pq.read_table(out_dir / "taxon-mentions.parquet").to_pylist()
    assert {r["water_body_id"] for r in written} == {"1", "4"}
    assert all(r["link_scope"] == "same_page" for r in written)

    # Deterministic calibration sampling
    cal_a = tmp_path / "cal_a.jsonl"
    cal_b = tmp_path / "cal_b.jsonl"
    assert (
        habitat_cli.main(
            [
                "sample-calibration",
                "--mentions-parquet",
                str(out_dir / "taxon-mentions.parquet"),
                "--output-jsonl",
                str(cal_a),
                "--count",
                "2",
                "--seed",
                "42",
            ]
        )
        == 0
    )
    assert (
        habitat_cli.main(
            [
                "sample-calibration",
                "--mentions-parquet",
                str(out_dir / "taxon-mentions.parquet"),
                "--output-jsonl",
                str(cal_b),
                "--count",
                "2",
                "--seed",
                "42",
            ]
        )
        == 0
    )
    assert cal_a.read_bytes() == cal_b.read_bytes()
    sampled = [json.loads(line) for line in cal_a.read_text(encoding="utf-8").splitlines()]
    assert len(sampled) == 2
    assert all(r["verdict"] == "" for r in sampled)


def test_score_calibration_gate_pass_and_fail(tmp_path: Path, capsys) -> None:
    pass_file = tmp_path / "pass.jsonl"
    rows_ok = [{"mention_id": f"m{i}", "verdict": "tp"} for i in range(19)] + [
        {
            "mention_id": "m19",
            "verdict": "fp",
            "mention_type": "presence",
            "habitat_zone": "pelagic",
        }
    ]
    pass_file.write_text("\n".join(json.dumps(r) for r in rows_ok) + "\n", encoding="utf-8")
    assert habitat_cli.main(["score-calibration", "--labeled-jsonl", str(pass_file)]) == 0
    ok_out = json.loads(capsys.readouterr().out)
    assert ok_out["passed"] is True
    assert ok_out["precision"] == pytest.approx(0.95)

    fail_file = tmp_path / "fail.jsonl"
    rows_bad = [{"mention_id": "m0", "verdict": "tp"}, {"mention_id": "m1", "verdict": "fp"}]
    fail_file.write_text("\n".join(json.dumps(r) for r in rows_bad) + "\n", encoding="utf-8")
    assert habitat_cli.main(["score-calibration", "--labeled-jsonl", str(fail_file)]) == 2
    bad_out = json.loads(capsys.readouterr().out)
    assert bad_out["passed"] is False

    unlabeled_file = tmp_path / "unlabeled.jsonl"
    unlabeled_file.write_text(
        json.dumps({"mention_id": "m0", "verdict": ""}) + "\n", encoding="utf-8"
    )
    assert habitat_cli.main(["score-calibration", "--labeled-jsonl", str(unlabeled_file)]) == 2


def test_extract_traits_and_strict_human_review_publisher(tmp_path: Path, capsys) -> None:
    db, pages = _seed_db_and_pages(tmp_path)
    qdir = tmp_path / "queues"
    rc = habitat_cli.main(
        [
            "extract-traits",
            "--db",
            str(db),
            "--pages-parquet",
            str(pages),
            "--output-dir",
            str(qdir),
            "--water-body-id",
            "1",
        ]
    )
    assert rc == 0
    q_summary = json.loads(capsys.readouterr().out)
    assert q_summary["features_queued"] >= 1
    assert q_summary["traits_queued"] >= 1

    traits = [
        json.loads(line)
        for line in (qdir / "traits-queue.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    verdicts_path = tmp_path / "verdicts.jsonl"
    verdicts = []
    for row in traits:
        status = "human_verified" if row["trait_key"] == "no_winter_freeze" else "rejected"
        verdicts.append(
            {"id": row["trait_id"], "review_status": status, "reviewer": "curator", "note": "ok"}
        )
    verdicts_path.write_text("\n".join(json.dumps(v) for v in verdicts) + "\n", encoding="utf-8")

    pub_path = tmp_path / "traits.jsonl"
    pub_manifest = tmp_path / "traits.manifest.json"
    assert (
        habitat_cli.main(
            [
                "apply-review",
                "--queue-jsonl",
                str(qdir / "traits-queue.jsonl"),
                "--verdicts-jsonl",
                str(verdicts_path),
                "--kind",
                "trait",
                "--output-jsonl",
                str(pub_path),
                "--manifest",
                str(pub_manifest),
            ]
        )
        == 0
    )
    pub_summary = json.loads(capsys.readouterr().out)
    assert pub_summary["published_count"] == 1
    published = [json.loads(line) for line in pub_path.read_text(encoding="utf-8").splitlines()]
    assert [r["trait_key"] for r in published] == ["no_winter_freeze"]
    assert all(r["review_status"] == "human_verified" for r in published)


def _tsv_row(
    usage_key: int,
    *,
    is_synonym: str,
    status: str,
    rank: str,
    scientific_name: str,
    canonical_name: str,
) -> str:
    cols = ["\\N"] * 30
    cols[0] = str(usage_key)
    cols[1] = "1"
    cols[3] = is_synonym
    cols[4] = status
    cols[5] = rank
    cols[18] = scientific_name
    cols[19] = canonical_name
    return "\t".join(cols)


def test_parquet_dir_oai_mapping_backbone_cache_and_readonly_offline(
    tmp_path: Path, capsys, monkeypatch
) -> None:
    db = tmp_path / "articles.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, type TEXT)")
    conn.execute("CREATE TABLE water_body_aliases (water_body_id INTEGER, alias TEXT)")
    conn.execute("CREATE TABLE paper_water_body (paper_id INTEGER, water_body_id INTEGER)")
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY, oai_identifier TEXT)")
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, ?)",
        [(1, "Van Gölü", "lake"), (17, "Salda Gölü", "lake")],
    )
    conn.execute("INSERT INTO articles VALUES (101, 'oai:dergipark.org.tr:record/101')")
    conn.execute("INSERT INTO articles VALUES (202, 'oai:dergipark.org.tr:record/202')")
    conn.execute("INSERT INTO paper_water_body VALUES (101, 1)")
    conn.commit()
    conn.close()

    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "article_id": "oai:dergipark.org.tr:record/101",
                    "page_no": 3,
                    "text": (
                        "Pelajik kesimde Alburnus tarichi ve NonBiological Pair görüldü; "
                        "ayrıca tuzlu sodalı su kışın donmaz."
                    ),
                }
            ]
        ),
        pages_dir / "batch-00001.parquet",
    )
    pq.write_table(
        pa.Table.from_pylist(
            [
                {
                    "article_id": "oai:dergipark.org.tr:record/202",
                    "page_no": 5,
                    "text": (
                        "Salda Gölü tabanında mikrobiyalit oluşumları ve "
                        "Aphanius splendens tespit edildi."
                    ),
                }
            ]
        ),
        pages_dir / "batch-00002.parquet",
    )

    backbone_gz = tmp_path / "simple.txt.gz"
    tsv_lines = [
        # Synonym appears with lower ID than ACCEPTED -> ACCEPTED must win
        _tsv_row(
            100,
            is_synonym="t",
            status="SYNONYM",
            rank="SPECIES",
            scientific_name="Alburnus tarichi (Old)",
            canonical_name="Alburnus tarichi",
        ),
        _tsv_row(
            2362899,
            is_synonym="f",
            status="ACCEPTED",
            rank="SPECIES",
            scientific_name="Alburnus tarichi (Güldenstädt, 1814)",
            canonical_name="Alburnus tarichi",
        ),
        # GENUS and DOUBTFUL must be rejected
        _tsv_row(
            999,
            is_synonym="f",
            status="ACCEPTED",
            rank="GENUS",
            scientific_name="NonBiological",
            canonical_name="NonBiological",
        ),
        _tsv_row(
            998,
            is_synonym="f",
            status="DOUBTFUL",
            rank="SPECIES",
            scientific_name="NonBiological Pair",
            canonical_name="NonBiological Pair",
        ),
        # SUBSPECIES/SPECIES accepted
        _tsv_row(
            2361800,
            is_synonym="f",
            status="ACCEPTED",
            rank="SPECIES",
            scientific_name="Aphanius splendens (Kosswig & Sözer, 1945)",
            canonical_name="Aphanius splendens",
        ),
    ]
    with gzip.open(backbone_gz, "wt", encoding="utf-8") as gz_f:
        gz_f.write("\n".join(tsv_lines) + "\n")

    cache_dir = tmp_path / "cache"
    cache_path = cache_dir / "taxon-cache.jsonl"
    assert (
        habitat_cli.main(
            [
                "build-cache-backbone",
                "--pages-parquet",
                str(pages_dir),
                "--backbone-gz",
                str(backbone_gz),
                "--cache-path",
                str(cache_path),
                "--batch-size",
                "1",
            ]
        )
        == 0
    )
    bb_summary = json.loads(capsys.readouterr().out)
    assert bb_summary["matched_taxa_count"] == 2
    assert bb_summary["accepted_taxa_count"] == 2
    cache_bytes_before = cache_path.read_bytes()

    # Offline extract-mentions must not sleep or mutate taxon-cache.jsonl on misses
    monkeypatch.setattr("hydroindex_extract.taxon_mentions.time.sleep", lambda _s: 1 / 0)
    out_dir = tmp_path / "mentions"
    assert (
        habitat_cli.main(
            [
                "extract-mentions",
                "--db",
                str(db),
                "--pages-parquet",
                str(pages_dir),
                "--cache-dir",
                str(cache_dir),
                "--output-dir",
                str(out_dir),
                "--offline",
                "--batch-size",
                "1",
            ]
        )
        == 0
    )
    ext_summary = json.loads(capsys.readouterr().out)
    assert ext_summary["accepted_count"] == 2
    assert cache_path.read_bytes() == cache_bytes_before

    rows = pq.read_table(out_dir / "taxon-mentions.parquet").to_pylist()
    by_paper = {r["paper_id"]: r for r in rows}
    assert by_paper["101"]["taxon_id"] == "gbif:2362899"
    assert by_paper["101"]["water_body_id"] == "1"
    assert by_paper["101"]["link_scope"] == "same_paper"
    assert by_paper["202"]["water_body_id"] == "17"
    assert by_paper["202"]["link_scope"] == "same_page"

    # extract-traits also streams directory of shards with OAI mapping
    qdir = tmp_path / "queues"
    assert (
        habitat_cli.main(
            [
                "extract-traits",
                "--db",
                str(db),
                "--pages-parquet",
                str(pages_dir),
                "--output-dir",
                str(qdir),
                "--batch-size",
                "1",
            ]
        )
        == 0
    )
    trt_summary = json.loads(capsys.readouterr().out)
    assert trt_summary["features_queued"] == 1
    assert trt_summary["traits_queued"] == 2
