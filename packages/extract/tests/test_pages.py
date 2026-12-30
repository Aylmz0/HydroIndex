"""Tests for page extraction (stubbed parser + local corpus integration)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from hydroindex_extract.pages import PAGES_SCHEMA, PageExtractor, write_pages_parquet


def _stub_result(pages: list[str | None]):
    """Fake liteparse ParseResult: 1-based get_page, None allowed."""

    def get_page(i: int):
        text = pages[i - 1]
        if text is None:
            return None
        return SimpleNamespace(
            markdown=text,
            page_label=str(i),
            blocks=[SimpleNamespace(kind="paragraph", text=text, level=None)],
        )

    return SimpleNamespace(total_pages=len(pages), get_page=get_page, page_errors=[])


def test_rows_are_one_based_and_skip_empty(tmp_path):
    probe = tmp_path / "x.pdf"
    probe.write_bytes(b"%PDF-1.4 probe")
    ext = PageExtractor()
    ext.close()
    ext._parser = SimpleNamespace(parse=lambda p: _stub_result(["  ", "Göl suyu", None, ""]))
    rows = ext.extract(probe, "oai:test/1")
    assert [(r["page_no"], r["text"]) for r in rows] == [(2, "Göl suyu")]
    assert rows[0]["article_id"] == "oai:test/1"
    assert (rows[0]["char_start"], rows[0]["char_end"]) == (0, len("Göl suyu"))
    assert rows[0]["page_label"] == "2" and rows[0]["block_count"] == 1
    assert rows[0]["low_text"] is True and rows[0]["page_error"] == ""
    assert "oai:test/1:p2:b0" in rows[0]["blocks"]


def test_table_block_cells_are_stored_as_block_text(tmp_path):
    probe = tmp_path / "table.pdf"
    probe.write_bytes(b"%PDF-1.4 probe")
    header = [SimpleNamespace(text="pH")]
    rows = [[SimpleNamespace(text="7,2")]]
    block = SimpleNamespace(kind="table", text=None, level=None, header=header, rows=rows)
    result = SimpleNamespace(
        total_pages=1,
        page_errors=[],
        get_page=lambda i: SimpleNamespace(markdown="| pH | 7,2 |", page_label="1", blocks=[block]),
    )
    ext = PageExtractor()
    try:
        ext._parser = SimpleNamespace(parse=lambda p: result)
        row = ext.extract(probe, "oai:test/table")[0]
    finally:
        ext.close()
    blob = json.loads(row["blocks"])[0]
    assert "pH" in blob["text"] and "7,2" in blob["text"]


def test_native_layout_is_retained_for_standard_rows(tmp_path):
    probe = tmp_path / "layout.pdf"
    probe.write_bytes(b"%PDF-1.4 probe")

    def bbox(x, y, width, height):
        return SimpleNamespace(x=x, y=y, width=width, height=height)

    header = [SimpleNamespace(text="EC (µS/cm)", bbox=bbox(10, 10, 20, 5))]
    rows = [[SimpleNamespace(text="500", bbox=bbox(12, 16, 8, 5))]]
    table = SimpleNamespace(
        kind="table",
        text=None,
        level=None,
        bbox=bbox(5, 10, 30, 15),
        header=header,
        rows=rows,
    )
    authority = SimpleNamespace(
        kind="paragraph",
        text="WHO (2011) 500-",
        level=None,
        bbox=bbox(12, 26, 20, 5),
    )
    continuation = SimpleNamespace(
        kind="paragraph",
        text="6.5-8.5",
        level=None,
        bbox=bbox(20, 32, 15, 5),
    )
    word = SimpleNamespace(text="500-", x=20, y=26, width=10, height=5)
    next_word = SimpleNamespace(text="6.5-8.5", x=20, y=32, width=15, height=5)
    result = SimpleNamespace(
        total_pages=1,
        page_errors=[],
        get_page=lambda i: SimpleNamespace(
            markdown="WHO (2011) 500-\n6.5-8.5",
            page_label="1",
            blocks=[table, authority, continuation],
            text_items=[
                SimpleNamespace(y=26, height=5, words=[word]),
                SimpleNamespace(y=32, height=5, words=[next_word]),
            ],
        ),
    )
    ext = PageExtractor()
    try:
        ext._parser = SimpleNamespace(parse=lambda p: result)
        row = ext.extract(probe, "oai:test/layout")[0]
    finally:
        ext.close()
    assert row["text"] == "WHO (2011) 500-\n6.5-8.5"
    blocks = json.loads(row["blocks"])
    assert blocks[0]["layout"]["header"][0]["bbox"] == [10.0, 10.0, 20.0, 5.0]
    assert blocks[1]["layout"]["words"] == [{"text": "500-", "x": 25.0, "y": 28.5}]
    assert blocks[2]["layout"]["words"] == [{"text": "6.5-8.5", "x": 27.5, "y": 34.5}]


def test_queued_page_ocr_override_keeps_source_page(tmp_path):
    probe = tmp_path / "ocr.pdf"
    probe.write_bytes(b"%PDF-1.4 OCR probe")

    class Parser:
        def __init__(self, result=None, shots=None):
            self.result = result
            self.shots = shots or []

        def parse(self, _):
            return self.result

        def screenshot(self, _path, *, page_numbers=None):
            return [shot for shot in self.shots if shot.page_num in (page_numbers or [])]

        def close(self):
            pass

    native = _stub_result(["first", "native page two"])
    shot = SimpleNamespace(page_num=2, width=10, height=10, image_bytes=b"png")
    ocr = SimpleNamespace(
        total_pages=1,
        page_errors=[],
        get_page=lambda i: SimpleNamespace(markdown="OCR page two", page_label="1"),
    )
    ext = PageExtractor()
    try:
        ext._parser = Parser(result=native, shots=[shot])
        ext._ocr_parser = Parser(result=ocr)
        row = ext.extract(probe, "oai:test/ocr", ocr_pages={2})[1]
    finally:
        ext.close()
    assert row["text"] == "native page two"
    assert row["ocr_text"] == "OCR page two"
    metadata = json.loads(row["ocr_metadata"])
    assert metadata["source_page_no"] == 2 and metadata["artifact_page_no"] == 1
    assert metadata["artifact_id"] == "oai:test/ocr:p2:ocr"
    assert metadata["status"] == "ok" and metadata["text_sha256"]


def test_queued_blank_page_still_gets_ocr_artifact(tmp_path):
    probe = tmp_path / "blank.pdf"
    probe.write_bytes(b"%PDF-1.4 blank")

    class Parser:
        def __init__(self, result=None, shots=None):
            self.result = result
            self.shots = shots or []

        def parse(self, _):
            return self.result

        def screenshot(self, _path, *, page_numbers=None):
            return self.shots

        def close(self):
            pass

    native = SimpleNamespace(
        total_pages=1,
        page_errors=[],
        get_page=lambda i: SimpleNamespace(markdown="", page_label="1", blocks=[]),
    )
    shot = SimpleNamespace(page_num=1, width=10, height=10, image_bytes=b"png")
    ocr = SimpleNamespace(
        total_pages=1,
        page_errors=[],
        get_page=lambda i: SimpleNamespace(markdown="OCR blank page", page_label="1"),
    )
    ext = PageExtractor()
    try:
        ext._parser = Parser(result=native, shots=[shot])
        ext._ocr_parser = Parser(result=ocr)
        rows = ext.extract(probe, "oai:test/blank", ocr_pages={1})
    finally:
        ext.close()
    assert len(rows) == 1
    assert rows[0]["text"] == "" and rows[0]["ocr_text"] == "OCR blank page"
    assert rows[0]["page_no"] == 1 and rows[0]["low_text"] is True


def test_page_error_is_flagged_not_silent(tmp_path):
    probe = tmp_path / "err.pdf"
    probe.write_bytes(b"%PDF-1.4 probe")
    result = _stub_result(["Göl suyu 656 km² alan"])
    result.page_errors = [SimpleNamespace(page_num=1, message="page decode failed")]
    ext = PageExtractor()
    try:
        ext._parser = SimpleNamespace(parse=lambda p: result)
        rows = ext.extract(probe, "oai:test/err")
    finally:
        ext.close()
    assert rows[0]["page_error"] == "page decode failed"


def test_extract_missing_file_raises(tmp_path):
    ext = PageExtractor()
    try:
        with pytest.raises(FileNotFoundError):
            ext.extract(tmp_path / "yok.pdf", "oai:test/1")
    finally:
        ext.close()


def test_context_manager_closes():
    with PageExtractor() as ext:
        assert ext._parser is not None


def test_parquet_roundtrip_schema(tmp_path):
    rows = [
        {
            "article_id": "oai:1",
            "page_no": 1,
            "char_start": 0,
            "char_end": 5,
            "text": "Göl X",
            "page_label": "1",
            "low_text": True,
            "page_error": "",
            "block_count": 1,
            "char_count": 4,
            "blocks": "[]",
        },
        {
            "article_id": "oai:1",
            "page_no": 3,
            "char_start": 0,
            "char_end": 4,
            "text": "Su Y",
            "page_label": "3",
            "low_text": True,
            "page_error": "",
            "block_count": 1,
            "char_count": 3,
            "blocks": "[]",
        },
    ]
    out = write_pages_parquet(rows, tmp_path / "pages.parquet")
    df = pl.read_parquet(out)
    assert df.schema == PAGES_SCHEMA
    assert len(df) == 2
    assert df["page_no"].to_list() == [1, 3]


CORPUS = Path(
    os.environ.get(
        "HYDROINDEX_RAW_PDF_DIR",
        str(Path(__file__).resolve().parents[3] / "packages" / "miner" / "data" / "raw_pdfs"),
    )
)


def _smallest_pdf():
    pdfs = list(CORPUS.glob("*.pdf")) if CORPUS.exists() else []
    return min(pdfs, key=lambda p: p.stat().st_size) if pdfs else None


@pytest.mark.skipif(_smallest_pdf() is None, reason="no local corpus pdf")
def test_integration_on_real_pdf():
    pdf = _smallest_pdf()
    assert pdf is not None
    with PageExtractor() as ext:
        rows = ext.extract(pdf, "oai:local/probe")
    assert rows, "real pdf must yield at least one page"
    page_nos = [r["page_no"] for r in rows]
    assert page_nos == sorted(page_nos) and len(set(page_nos)) == len(page_nos)
    assert all(r["char_end"] == len(r["text"]) for r in rows)
    assert any("göl" in r["text"].lower() or "su" in r["text"].lower() for r in rows)
