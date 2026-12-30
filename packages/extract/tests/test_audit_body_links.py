"""Tests for evidence-preserving body-link audit artifacts."""

import hashlib
import json
import sqlite3

from hydroindex_extract.audit_body_links import audit_body_links
from src.storage import init_db


def _database(path):
    conn = init_db(path)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute("INSERT INTO articles (journal_id, title) VALUES (1, 't')")
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Eğirdir Gölü', 'lake')")
    conn.executemany(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no, mention_text,"
        " confidence, extraction_method) VALUES (1, ?, ?, ?, 0.9, 'page-v1')",
        [
            (1, 2, "Van Gölü"),
            (2, 3, "Eğirdir Gölü"),
            (1, 3, "Van Gölü"),
        ],
    )
    conn.executemany(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, extraction_method,"
        " measurement_kind) VALUES (1, ?, 'temperature', 5, '°C', 5, '°C', '2005', ?,"
        " 'quote', 'pattern-v1', 'observation')",
        [
            (None, 2),
            (None, 3),
            (None, 4),
            (1, 2),
        ],
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " unit_si, value_si, time_start, page_no, quote_span, extraction_method,"
        " measurement_kind) VALUES (1, NULL, 'temperature', 6, '°C', 6, '°C', '2005', 3,"
        " 'Eğirdir Gölü sıcaklık 6 °C', 'pattern-v1', 'observation')"
    )
    conn.commit()
    conn.close()


def test_body_link_audit_separates_proposals_and_ambiguity(tmp_path):
    db = tmp_path / "links.sqlite"
    _database(db)
    before = db.read_bytes()
    output = tmp_path / "audit"

    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    report = audit_body_links(db, output, snapshot_sha256=source_hash, batch_size=1)

    assert report["unlinked"] == 4
    assert report["proposed"] == 2
    assert report["ambiguous"] == 1
    assert report["no_page_link"] == 1
    assert db.read_bytes() == before
    proposals = [
        json.loads(line) for line in (output / "body-link-proposals.jsonl").read_text().splitlines()
    ]
    ambiguous = [
        json.loads(line) for line in (output / "body-link-ambiguous.jsonl").read_text().splitlines()
    ]
    assert proposals[0]["measurement_id"] == 1
    assert proposals[0]["proposed_water_body_id"] == 1
    assert proposals[0]["mention_text"] == "Van Gölü"
    assert proposals[1]["measurement_id"] == 5
    assert proposals[1]["proposed_water_body_id"] == 2
    assert proposals[1]["mention_text"] == "Eğirdir Gölü"
    assert proposals[1]["match_method"] == "quote-mention-v1"
    assert ambiguous[0]["measurement_id"] == 2
    assert ambiguous[0]["candidate_count"] == 2


def test_body_link_audit_accepts_older_schema(tmp_path):
    db = tmp_path / "old.sqlite"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,"
        " water_body_id INTEGER, property_key TEXT, value REAL, unit_raw TEXT,"
        " unit_si TEXT, value_si REAL, time_start TEXT, page_no INTEGER, quote_span TEXT,"
        " extraction_method TEXT, measurement_kind TEXT)"
    )
    conn.execute(
        "INSERT INTO measurements VALUES (1, 1, NULL, 'temperature', 5, '°C', '°C', 5,"
        " '2005', 2, 'quote', 'pattern-v1', 'observation')"
    )
    conn.execute(
        "CREATE TABLE paper_water_body (id INTEGER PRIMARY KEY, paper_id INTEGER,"
        " water_body_id INTEGER, page_no INTEGER, mention_text TEXT, confidence REAL,"
        " extraction_method TEXT)"
    )
    conn.commit()
    conn.close()

    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    report = audit_body_links(db, tmp_path / "old-audit", snapshot_sha256=source_hash)
    assert report["unlinked"] == 1
    assert report["no_page_link"] == 1
