"""Tests for applying verified taxonomy evidence to a database copy."""

import hashlib
import json
import sqlite3

import pytest
from hydroindex_extract.apply_taxonomy_evidence import apply_taxonomy_evidence
from hydroindex_extract.audit_taxonomy_evidence import audit_taxonomy_evidence
from src.storage import init_db


def _database(path):
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES"
        " (1, 'Capoeta in Ceyhan', 'oai:test/1')"
    )
    conn.execute(
        "INSERT INTO species (scientific_name, rank) VALUES ('Capoeta damascina', 'species')"
    )
    conn.execute(
        "INSERT INTO paper_species (paper_id, species_id, quote) VALUES"
        " (1, 1, 'Capoeta damascina,Ceyhan River,distribution')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Ceyhan Nehri', 'river')")
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no, mention_text,"
        " confidence, extraction_method) VALUES (1, 1, 1, 'Ceyhan River', 0.9, 'page-v1')"
    )
    conn.commit()
    conn.close()


def _pages(path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    path.mkdir()
    pq.write_table(
        pa.table(
            {
                "article_id": ["oai:test/1"],
                "page_no": [1],
                "text": ["Capoeta damascina distribution in the Ceyhan River basin."],
                "page_error": [""],
            }
        ),
        path / "pages-0001.parquet",
    )


def _verified(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    pages = tmp_path / "pages"
    _pages(pages)
    output = tmp_path / "audit"
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    audit_taxonomy_evidence(db, pages, output, snapshot_sha256=source_hash)
    return db, output / "taxonomy-evidence-verified.jsonl", source_hash


def test_apply_requires_copy_confirmation(tmp_path):
    db, proposals, source_hash = _verified(tmp_path)
    with pytest.raises(ValueError, match="confirm_copy"):
        apply_taxonomy_evidence(db, proposals, source_hash)


def test_apply_updates_copy_and_writes_provenance(tmp_path):
    db, proposals, source_hash = _verified(tmp_path)

    report = apply_taxonomy_evidence(db, proposals, source_hash, confirm_copy=True)

    assert report["applied"] == 1
    conn = init_db(db)
    row = conn.execute(
        "SELECT page_no, water_body_id, review_status, evidence_method"
        " FROM paper_species WHERE id = 1"
    ).fetchone()
    assert row == (1, 1, "machine_checked", "taxon-page-body-v1")
    evidence = conn.execute(
        "SELECT page_no, water_body_id, page_text_sha256, parquet_sha256, match_score,"
        " classifier_version, snapshot_sha256 FROM paper_species_evidence"
    ).fetchone()
    assert evidence[:2] == (1, 1)
    assert evidence[2] and evidence[3]
    assert evidence[4] == 1.0
    assert evidence[5] == "taxonomy-evidence-v1"
    assert evidence[6] == source_hash
    conn.close()


def test_apply_rejects_stale_evidence_snapshot(tmp_path):
    db, proposals, source_hash = _verified(tmp_path)
    payload = json.loads(proposals.read_text())
    payload["snapshot_sha256"] = "0" * 64
    proposals.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="snapshot hash"):
        apply_taxonomy_evidence(db, proposals, source_hash, confirm_copy=True)

    conn = init_db(db)
    assert conn.execute(
        "SELECT page_no, water_body_id FROM paper_species WHERE id = 1"
    ).fetchone() == (None, None)
    conn.close()


def test_apply_rolls_back_schema_ddl_on_failure(tmp_path):
    db, proposals, source_hash = _verified(tmp_path)
    conn = init_db(db)
    conn.execute("DROP TABLE paper_species_evidence")
    conn.commit()
    conn.close()
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    payload = json.loads(proposals.read_text())
    payload["paper_species_id"] = 999
    payload["snapshot_sha256"] = source_hash
    proposals.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing paper_species"):
        apply_taxonomy_evidence(db, proposals, source_hash, confirm_copy=True)

    conn = sqlite3.connect(db)
    assert not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='paper_species_evidence'"
    ).fetchone()
    conn.close()


def test_apply_rolls_back_on_missing_link(tmp_path):
    db, proposals, source_hash = _verified(tmp_path)
    rows = proposals.read_text().splitlines()
    payload = json.loads(rows[0])
    payload["paper_species_id"] = 999
    proposals.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing paper_species"):
        apply_taxonomy_evidence(db, proposals, source_hash, confirm_copy=True)

    conn = init_db(db)
    assert conn.execute(
        "SELECT page_no, water_body_id FROM paper_species WHERE id = 1"
    ).fetchone() == (None, None)
    assert conn.execute("SELECT COUNT(*) FROM paper_species_evidence").fetchone()[0] == 0
    conn.close()
