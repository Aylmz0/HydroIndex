"""Tests for applying reviewed body-link proposals to a database copy."""

import hashlib
import json

import pytest
from hydroindex_extract.apply_body_links import apply_body_link_proposals
from src.storage import init_db


def _database(path):
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 't')")
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO measurements (paper_id, property_key, value, unit_raw, value_si,"
        " unit_si, page_no, quote_span, extraction_method) VALUES (1, 'temperature', 5,"
        " '°C', 5, '°C', 2, 'Van Gölü 5 °C', 'pattern-v1')"
    )
    conn.commit()
    conn.close()


def _proposal(path, measurement_id=1):
    with path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "measurement_id": measurement_id,
                    "proposed_water_body_id": 1,
                    "mention_text": "Van Gölü",
                    "link_method": "page-v1",
                    "link_confidence": 0.9,
                    "match_method": "quote-mention-v1",
                    "classifier_version": "body-link-audit-v1",
                    "snapshot_sha256": "unused",
                },
                ensure_ascii=False,
            )
            + "\n"
        )


def test_apply_requires_explicit_copy_confirmation(tmp_path):
    db = tmp_path / "copy.sqlite"
    _database(db)
    proposals = tmp_path / "proposals.jsonl"
    _proposal(proposals)
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="confirm_copy"):
        apply_body_link_proposals(db, proposals, source_hash)


def test_apply_updates_copy_and_preserves_link_evidence(tmp_path):
    db = tmp_path / "copy.sqlite"
    _database(db)
    proposals = tmp_path / "proposals.jsonl"
    _proposal(proposals)
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    report = apply_body_link_proposals(db, proposals, source_hash, confirm_copy=True)

    assert report["applied"] == 1
    conn = init_db(db)
    assert conn.execute("SELECT water_body_id FROM measurements WHERE id = 1").fetchone()[0] == 1
    row = conn.execute(
        "SELECT water_body_id, mention_text, link_method, confidence, match_method,"
        " classifier_version, snapshot_sha256 FROM measurement_body_links"
    ).fetchone()
    assert row == (
        1,
        "Van Gölü",
        "page-v1",
        0.9,
        "quote-mention-v1",
        "body-link-audit-v1",
        source_hash,
    )
    conn.close()


def test_apply_rolls_back_when_a_proposal_is_invalid(tmp_path):
    db = tmp_path / "copy.sqlite"
    _database(db)
    proposals = tmp_path / "proposals.jsonl"
    _proposal(proposals)
    _proposal(proposals, measurement_id=999)
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="missing measurement"):
        apply_body_link_proposals(db, proposals, source_hash, confirm_copy=True)

    conn = init_db(db)
    assert conn.execute("SELECT water_body_id FROM measurements WHERE id = 1").fetchone()[0] is None
    assert conn.execute("SELECT COUNT(*) FROM measurement_body_links").fetchone()[0] == 0
    conn.close()
