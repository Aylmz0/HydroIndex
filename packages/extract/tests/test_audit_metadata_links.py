"""Tests for the read-only metadata-link audit."""

from __future__ import annotations

import json

from hydroindex_extract.audit_metadata_links import (
    audit_metadata_links,
    classify_metadata_link,
)
from src.storage import init_db


def test_classifier_separates_title_from_abstract_only() -> None:
    title_link = classify_metadata_link(
        mention_text="Van Gölü",
        body_name="Van Gölü",
        title="Van Gölü'nde kirlilik",
        keywords="",
        abstract="",
    )
    assert title_link == ()
    weak = classify_metadata_link(
        mention_text="Van Gölü",
        body_name="Van Gölü",
        title="Çıldır Gölü'nün buz tabakası",
        keywords="buz",
        abstract="Van Gölü ile karşılaştırma",
    )
    assert "abstract_only" in weak
    generic = classify_metadata_link(
        mention_text="Gölcük",
        body_name="Gölcük",
        title="Gölcük",
        keywords="",
        abstract="",
    )
    assert "generic_name" in generic
    missing = classify_metadata_link(
        mention_text="Eğirdir",
        body_name="Eğirdir Gölü",
        title="Başka bir başlık",
        keywords="",
        abstract="",
    )
    assert "missing_evidence" in missing


def test_audit_writes_reproducible_summary(tmp_path) -> None:
    db = tmp_path / "audit.sqlite"
    conn = init_db(db)
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('j', 'J')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier)"
        " VALUES (1, 'Van Gölü kirliliği', 'Van Gölü', '', 'oai:x/1')"
    )
    conn.execute(
        "INSERT INTO articles (journal_id, title, keywords, abstract, oai_identifier)"
        " VALUES (1, 'Çıldır Gölü', 'buz', 'Van Gölü ile karşılaştırma', 'oai:x/2')"
    )
    conn.executemany(
        "INSERT INTO water_bodies (id, name_tr, type) VALUES (?, ?, 'lake')",
        [(1, "Van Gölü"), (2, "Gölcük")],
    )
    conn.executemany(
        "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text) VALUES (?, ?, ?)",
        [(1, 1, "Van Gölü"), (1, 1, "Van Gölü"), (2, 1, "Van Gölü"), (2, 2, "Gölcük")],
    )
    conn.commit()
    conn.close()
    first = audit_metadata_links(db, tmp_path / "out")
    second = audit_metadata_links(db, tmp_path / "out")
    assert first == second
    assert first["rows"] == 4
    assert first["unique_links"] == 3
    assert first["duplicate_rows"] == 1
    assert first["counts"]["duplicate_link"] == 1
    assert first["counts"]["abstract_only"] == 1
    assert first["counts"]["generic_name"] == 1
    payload = json.loads((tmp_path / "out" / "metadata-link-summary.json").read_text())
    assert payload["schema"] == "hydroindex-metadata-link-audit-v1"
    lines = (tmp_path / "out" / "metadata-link-audit.jsonl").read_text().splitlines()
    assert len(lines) == 4
    assert json.loads(lines[0])["paper_id"] == 1
