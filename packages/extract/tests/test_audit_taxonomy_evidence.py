"""Tests for read-only taxonomy page/body evidence audit."""

import hashlib
import json

import pyarrow as pa
import pyarrow.parquet as pq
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
    path.mkdir()
    table = pa.table(
        {
            "article_id": ["oai:test/1"],
            "page_no": [1],
            "text": ["Capoeta damascina distribution in the Ceyhan River basin."],
            "page_error": [""],
        }
    )
    pq.write_table(table, path / "pages-0001.parquet")


def test_taxonomy_audit_verifies_page_and_body(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    pages = tmp_path / "pages"
    _pages(pages)
    output = tmp_path / "audit"

    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    report = audit_taxonomy_evidence(db, pages, output, snapshot_sha256=source_hash)

    assert report["links"] == 1
    assert report["verified"] == 1
    assert report["unresolved"] == 0
    rows = [
        json.loads(line)
        for line in (output / "taxonomy-evidence-verified.jsonl").read_text().splitlines()
    ]
    assert rows[0]["paper_species_id"] == 1
    assert rows[0]["page_no"] == 1
    assert rows[0]["water_body_id"] == 1
    assert rows[0]["match_method"] == "taxon-page-body-v1"
    assert rows[0]["page_text_sha256"]
    assert rows[0]["parquet_sha256"]


def test_article_only_body_link_requires_explicit_body_evidence(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    conn = init_db(db)
    conn.execute("UPDATE paper_water_body SET page_no = NULL")
    conn.execute("UPDATE paper_species SET quote = 'Capoeta damascina,distribution'")
    conn.commit()
    conn.close()
    pages = tmp_path / "pages"
    _pages(pages)
    conn = init_db(db)
    conn.close()
    import pyarrow.parquet as pq

    table = pq.read_table(pages / "pages-0001.parquet")
    table = table.set_column(
        table.schema.get_field_index("text"),
        "text",
        pa.array(["Capoeta damascina distribution in a river basin."]),
    )
    pq.write_table(table, pages / "pages-0001.parquet")
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    report = audit_taxonomy_evidence(db, pages, tmp_path / "audit", snapshot_sha256=source_hash)

    assert report["verified"] == 0
    assert report["reasons"] == {"body_not_page_linked": 1}


def test_taxonomy_audit_reports_page_ambiguity(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    pages = tmp_path / "pages"
    _pages(pages)
    table = pq.read_table(pages / "pages-0001.parquet")
    table = pa.concat_tables(
        [table, table.set_column(table.schema.get_field_index("page_no"), "page_no", pa.array([2]))]
    )
    pq.write_table(table, pages / "pages-0001.parquet")
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    report = audit_taxonomy_evidence(db, pages, tmp_path / "audit", snapshot_sha256=source_hash)

    assert report["verified"] == 0
    assert report["reasons"] == {"page_ambiguous": 1}


def test_taxonomy_audit_reports_body_ambiguity(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    conn = init_db(db)
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Seyhan Nehri', 'river')")
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, page_no, mention_text,"
        " confidence, extraction_method) VALUES (1, 2, 1, 'Seyhan River', 0.9, 'page-v1')"
    )
    conn.execute("UPDATE paper_species SET quote = 'Capoeta damascina,distribution'")
    conn.commit()
    conn.close()
    pages = tmp_path / "pages"
    _pages(pages)
    table = pq.read_table(pages / "pages-0001.parquet")
    table = table.set_column(
        table.schema.get_field_index("text"),
        "text",
        pa.array(["Capoeta damascina distribution in a river basin."]),
    )
    pq.write_table(table, pages / "pages-0001.parquet")
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    report = audit_taxonomy_evidence(db, pages, tmp_path / "audit", snapshot_sha256=source_hash)

    assert report["verified"] == 0
    assert report["reasons"] == {"body_ambiguous": 1}


def test_taxonomy_audit_rejects_kingdom_rank(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    conn = init_db(db)
    conn.execute("UPDATE species SET scientific_name = 'Animalia', rank = 'kingdom'")
    conn.commit()
    conn.close()
    pages = tmp_path / "pages"
    _pages(pages)
    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()

    report = audit_taxonomy_evidence(db, pages, tmp_path / "audit", snapshot_sha256=source_hash)

    assert report["verified"] == 0
    assert report["reasons"] == {"invalid_rank": 1}


def test_taxonomy_audit_rejects_author_name_without_page_scan(tmp_path):
    db = tmp_path / "taxonomy.sqlite"
    _database(db)
    conn = init_db(db)
    conn.execute("UPDATE species SET scientific_name = 'Do Baehr, 2009'")
    conn.commit()
    conn.close()
    pages = tmp_path / "pages"
    _pages(pages)

    source_hash = hashlib.sha256(db.read_bytes()).hexdigest()
    report = audit_taxonomy_evidence(db, pages, tmp_path / "audit", snapshot_sha256=source_hash)

    assert report["verified"] == 0
    assert report["reasons"] == {"invalid_taxon_name": 1}
