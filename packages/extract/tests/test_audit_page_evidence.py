"""Tests for the page-evidence auditor."""

import hashlib
import json

from hydroindex_extract.audit_page_evidence import audit, quote_status


def test_exact_folded_quote():
    """Turkish folding must not break a byte-exact quote match."""
    method, confidence = quote_status(
        "Van Gölü'nde 3 m3/s debi", "Ölçüm: Van Gölü'nde 3 m3/s debi görüldü."
    )
    assert (method, confidence) == ("exact", 1.0)


def test_normalized_quote_ignores_punctuation():
    """Table quote 'header: cell' is present without the synthetic colon."""
    method, confidence = quote_status("Derinlik: 12,5", "Derinlik 12,5 m ölçüldü")
    assert method == "normalized"
    assert confidence >= 0.9


def test_token_overlap_fallback():
    """A markdown-mangled quote can still verify on strong token overlap."""
    method, confidence = quote_status("yüzey alanı 656 km²", "656 km² yüzey alanı ölçüldü")
    assert method in {"exact", "normalized", "tokens"}
    assert confidence >= 0.8


def test_missing_quote():
    """Unrelated page text must fail rather than pass weakly."""
    method, confidence = quote_status("Van Gölü 656 km²", "Sosyoloji dersi 2024 yılında verildi.")
    assert (method, confidence) == ("missing", 0.0)


def test_empty_inputs():
    assert quote_status("", "metin") == ("missing", 0.0)
    assert quote_status("metin", "") == ("missing", 0.0)


def test_audit_verifies_ocr_quote_against_its_artifact(tmp_path):
    from hydroindex_extract.pages import write_pages_parquet
    from src.storage import init_db

    conn = init_db(tmp_path / "audit.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    quote = "0.68 1000 1"
    ocr_text = f"Tuzluluk {quote} eşittir"
    artifact_id = "oai:x/1:p7:ocr"
    metadata = {
        "artifact_id": artifact_id,
        "source_page_no": 7,
        "text_sha256": hashlib.sha256(ocr_text.encode("utf-8")).hexdigest(),
    }
    conn.execute(
        "INSERT INTO measurements (paper_id, page_no, quote_span, extraction_method,"
        " quote_origin, text_artifact_id) VALUES (1, 7, ?, 'ocr-pattern-v1', 'ocr', ?)",
        (quote, artifact_id),
    )
    conn.commit()
    pages = tmp_path / "pages"
    write_pages_parquet(
        [
            {
                "article_id": "oai:x/1",
                "page_no": 7,
                "char_start": 0,
                "char_end": len("native"),
                "text": "native",
                "page_label": "7",
                "low_text": False,
                "page_error": "",
                "block_count": 0,
                "char_count": 6,
                "blocks": "[]",
                "ocr_text": ocr_text,
                "ocr_metadata": json.dumps(metadata),
            }
        ],
        pages / "batch-00000001.parquet",
    )
    stats = audit(conn, pages, sample=10)
    assert stats["ocr_measurement_methods"] == {"exact": 1}
    assert stats["ocr_measurement_failure_count"] == 0
    assert stats["bad_ocr_evidence"] == 0
    conn.close()


def test_audit_uses_cleaned_page_artifact_for_native_quotes(tmp_path):
    from hydroindex_extract.pages import write_pages_parquet
    from src.storage import init_db

    conn = init_db(tmp_path / "audit.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    quote = "Alan x 656 km²"
    conn.execute(
        "INSERT INTO measurements (paper_id, page_no, quote_span, extraction_method)"
        " VALUES (1, 1, ?, 'pattern-v1')",
        (quote,),
    )
    conn.commit()
    pages = tmp_path / "pages"
    write_pages_parquet(
        [
            {
                "article_id": "oai:x/1",
                "page_no": 1,
                "char_start": 0,
                "char_end": 40,
                "text": "Alan [x](https://example.com) 656 km²",
                "page_label": "1",
                "low_text": False,
                "page_error": "",
                "block_count": 0,
                "char_count": 30,
                "blocks": "[]",
                "ocr_text": None,
                "ocr_metadata": None,
            }
        ],
        pages / "batch-00000001.parquet",
    )
    stats = audit(conn, pages, sample=10)
    assert stats["measurement_methods"] == {"exact": 1}
    assert stats["measurement_failure_count"] == 0
    conn.close()


def test_audit_rejects_non_exact_ocr_quote(tmp_path):
    from hydroindex_extract.pages import write_pages_parquet
    from src.storage import init_db

    conn = init_db(tmp_path / "audit.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, oai_identifier) VALUES (1, 'Göl', 'oai:x/1')"
    )
    ocr_text = "Tuzluluk 0,68 1000 1 eşittir"
    artifact_id = "oai:x/1:p7:ocr"
    metadata = {
        "artifact_id": artifact_id,
        "source_page_no": 7,
        "text_sha256": hashlib.sha256(ocr_text.encode("utf-8")).hexdigest(),
    }
    conn.execute(
        "INSERT INTO measurements (paper_id, page_no, quote_span, extraction_method,"
        " quote_origin, text_artifact_id) VALUES (1, 7, '0.68 1000 1',"
        " 'ocr-pattern-v1', 'ocr', ?)",
        (artifact_id,),
    )
    conn.commit()
    pages = tmp_path / "pages"
    write_pages_parquet(
        [
            {
                "article_id": "oai:x/1",
                "page_no": 7,
                "char_start": 0,
                "char_end": 6,
                "text": "native",
                "page_label": "7",
                "low_text": False,
                "page_error": "",
                "block_count": 0,
                "char_count": 6,
                "blocks": "[]",
                "ocr_text": ocr_text,
                "ocr_metadata": json.dumps(metadata),
            }
        ],
        pages / "batch-00000001.parquet",
    )
    stats = audit(conn, pages, sample=10)
    assert stats["ocr_measurement_failure_count"] == 1
    conn.close()
