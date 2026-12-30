"""Page-level text extraction: PDF -> article/page rows.

Single engine (liteparse, OCR off). Each PDF yields one row per non-empty
page; page numbers are 1-based liteparse page indices, which is what the
evidence chain (`paper_id + page_no + quote_span`) joins on. Sentence- and
table-cell-level spans are Phase 3; here every row spans its whole page
(`char_start=0`, `char_end=len(text)`).

Corrupt PDFs raise; the pipeline caller logs and continues (record and
continue). Empty pages are dropped: nothing can cite them.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import time
from pathlib import Path

import liteparse
import polars as pl
from liteparse import LiteParse
from loguru import logger

PAGES_SCHEMA = {
    "article_id": pl.String,
    "page_no": pl.Int64,
    "char_start": pl.Int64,
    "char_end": pl.Int64,
    "text": pl.String,
    "page_label": pl.String,
    "low_text": pl.Boolean,
    "page_error": pl.String,
    "block_count": pl.Int64,
    "char_count": pl.Int64,
    "blocks": pl.String,
    "ocr_text": pl.String,
    "ocr_metadata": pl.String,
}

# folisift ADR-0008 / text.rs: a page with fewer than 120 non-whitespace
# characters is evidence that OCR or visual review is needed. It is an
# advisory flag, never a gate on the evidence chain.
LOW_TEXT_THRESHOLD = 120

# Only authority paragraphs need WordBoxes: storing every word on every page
# would inflate the silver dataset without helping ordinary measurement spans.
_LAYOUT_AUTHORITY = re.compile(r"^(?:WHO|TS[- ]?\d{3}|TS EN|EPA|USEPA|ISO)\b", re.IGNORECASE)
_LAYOUT_CONTINUATION = re.compile(r"^[\d\s.,+\-–—]+$")


def _bbox_values(bbox) -> list[float] | None:
    """Copy a liteparse rectangle into a compact JSON-safe list."""
    if bbox is None:
        return None
    return [
        round(float(bbox.x), 3),
        round(float(bbox.y), 3),
        round(float(bbox.width), 3),
        round(float(bbox.height), 3),
    ]


def _cell_layout(cell) -> dict:
    """Copy one native table cell's text and geometry."""
    return {
        "text": getattr(cell, "text", None) or "",
        "bbox": _bbox_values(getattr(cell, "bbox", None)),
    }


def _table_layout(block) -> dict:
    """Compact native table geometry: header and first three rows."""
    return {
        "bbox": _bbox_values(getattr(block, "bbox", None)),
        "header": [_cell_layout(cell) for cell in (getattr(block, "header", None) or [])],
        "rows": [
            [_cell_layout(cell) for cell in row] for row in (getattr(block, "rows", None) or [])[:3]
        ],
    }


def _authority_layout(page, block) -> dict | None:
    """WordBox centres for one bold authority paragraph, if available."""
    bbox = _bbox_values(getattr(block, "bbox", None))
    if bbox is None:
        return None
    words: list[dict] = []
    for item in getattr(page, "text_items", None) or []:
        y = getattr(item, "y", None)
        height = getattr(item, "height", None)
        if y is None or height is None:
            continue
        centre_y = float(y) + float(height) / 2
        if not bbox[1] <= centre_y <= bbox[1] + bbox[3]:
            continue
        for word in getattr(item, "words", None) or []:
            words.append(
                {
                    "text": getattr(word, "text", None) or "",
                    "x": round(float(word.x) + float(word.width) / 2, 3),
                    "y": round(float(word.y) + float(word.height) / 2, 3),
                }
            )
    return {"bbox": bbox, "words": words}


def _block_evidence(
    page, page_no: int, index: int, block, article_id: str, store_words: bool = False
) -> dict:
    """Block id/text plus selective native layout for standard-limit rows."""
    entry = {
        "id": f"{article_id}:p{page_no}:b{index}",
        "kind": block.kind,
        "text": _block_text(block),
        "level": block.level,
    }
    if block.kind == "table":
        entry["layout"] = _table_layout(block)
    elif block.kind == "paragraph" and store_words:
        layout = _authority_layout(page, block)
        if layout is not None:
            entry["layout"] = layout
    return entry


def count_chars(text: str) -> int:
    """Count non-whitespace characters (liteparse low-text metric)."""
    return sum(1 for ch in (text or "") if not ch.isspace())


def _block_text(block) -> str:
    """Return searchable text for a liteparse block (including table cells)."""
    text = getattr(block, "text", None) or ""
    if text:
        return text
    cells: list[str] = []
    for cell in getattr(block, "header", None) or []:
        cells.append(getattr(cell, "text", "") or "")
    for row in getattr(block, "rows", None) or []:
        for cell in row:
            cells.append(getattr(cell, "text", "") or "")
    return " | ".join(cell for cell in cells if cell)


def _rows_from_result(article_id: str, result) -> list[dict]:
    """Map a liteparse ParseResult to page rows (1-based, non-empty).

    Block id scheme follows folisift: ``<source>:p<page>:b<index>``. Page
    errors and low-text flags are carried as advisory fields; pages with
    no text are still dropped because nothing can cite an empty page.
    """
    errors = {e.page_num: e.message for e in (getattr(result, "page_errors", None) or [])}
    rows: list[dict] = []
    for page_no in range(1, (result.total_pages or 0) + 1):
        page = result.get_page(page_no)
        text = (page.markdown if page else "") or ""
        if not text.strip():
            continue
        blocks: list[dict] = []
        previous_authority_bbox: list[float] | None = None
        for index, block in enumerate((getattr(page, "blocks", None) if page else None) or []):
            block_text = _block_text(block)
            bbox = _bbox_values(getattr(block, "bbox", None))
            is_authority = block.kind == "paragraph" and bool(_LAYOUT_AUTHORITY.match(block_text))
            is_continuation = bool(
                block.kind == "paragraph"
                and previous_authority_bbox is not None
                and bbox is not None
                and _LAYOUT_CONTINUATION.fullmatch(block_text.strip())
                and bbox[1] - previous_authority_bbox[1] <= 10.0
            )
            blocks.append(
                _block_evidence(
                    page,
                    page_no,
                    index,
                    block,
                    article_id,
                    store_words=is_authority or is_continuation,
                )
            )
            previous_authority_bbox = bbox if is_authority or is_continuation else None
        char_count = count_chars(text)
        rows.append(
            {
                "article_id": article_id,
                "page_no": page_no,
                "char_start": 0,
                "char_end": len(text),
                "text": text,
                "page_label": (getattr(page, "page_label", "") if page else "") or "",
                "low_text": char_count < LOW_TEXT_THRESHOLD,
                "page_error": errors.get(page_no, ""),
                "block_count": len(blocks),
                "char_count": char_count,
                "blocks": json.dumps(blocks, ensure_ascii=False),
                "ocr_text": None,
                "ocr_metadata": None,
            }
        )
    return rows


class PageExtractor:
    """Reusable liteparse instance for many PDFs (call close())."""

    def __init__(self) -> None:
        """Create the underlying parser (Turkish, OCR off, markdown)."""
        self._parser = LiteParse(
            ocr_enabled=False,
            ocr_language="tur",
            output_format="markdown",
            extract_blocks=True,
            continue_on_page_error=True,
            num_workers=1,
            quiet=True,
            dpi=150,
        )
        self._ocr_parser: LiteParse | None = None

    def _get_ocr_parser(self) -> LiteParse:
        """Create the OCR-enabled instance lazily, one worker at a time."""
        if self._ocr_parser is None:
            self._ocr_parser = LiteParse(
                ocr_enabled=True,
                ocr_language="tur",
                output_format="markdown",
                extract_blocks=False,
                continue_on_page_error=True,
                ocr_failure_fatal=False,
                num_workers=1,
                quiet=True,
                dpi=150,
            )
        return self._ocr_parser

    def _ocr_shot(
        self, image_bytes: bytes, *, source_page_no: int, pdf_sha256: str, article_id: str
    ) -> tuple[str | None, dict]:
        """OCR one rendered page and keep source/artifact page identities apart."""
        started = time.monotonic()
        artifact_id = f"{article_id}:p{source_page_no}:ocr"
        config = {
            "engine": "liteparse",
            "version": getattr(liteparse, "__version__", "unknown"),
            "ocr_language": "tur",
            "dpi": 150,
            "num_workers": 1,
            "extract_blocks": False,
        }
        config_hash = hashlib.sha256(
            json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        metadata = {
            "artifact_id": artifact_id,
            "source_page_no": source_page_no,
            "artifact_page_no": None,
            "pdf_sha256": pdf_sha256,
            "config_hash": config_hash,
            **config,
            "status": "error",
            "error": "",
            "text_sha256": None,
            "char_count": 0,
            "duration_ms": None,
        }
        try:
            result = self._get_ocr_parser().parse(image_bytes)
            page = result.get_page(1)
            text = ((page.markdown if page else "") or "").strip()
            errors = getattr(result, "page_errors", None) or []
            if errors or not text:
                metadata["error"] = errors[0].message if errors else "empty OCR text"
            else:
                metadata.update(
                    {
                        "artifact_page_no": 1,
                        "status": "ok",
                        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                        "char_count": count_chars(text),
                    }
                )
                metadata["duration_ms"] = round((time.monotonic() - started) * 1000, 1)
                return text, metadata
        except Exception as exc:  # production path: record and continue
            metadata["error"] = str(exc)
        metadata["duration_ms"] = round((time.monotonic() - started) * 1000, 1)
        return None, metadata

    def extract(
        self, pdf_path: str | Path, article_id: str, *, ocr_pages: set[int] | None = None
    ) -> list[dict]:
        """Extract non-empty page rows from one PDF.

        Args:
            pdf_path: Path to a born-digital PDF file.
            article_id: OAI identifier joining back to articles.
            ocr_pages: Explicit source page numbers to override with OCR text.
                Native text remains stored; only measurement extraction uses
                the OCR override for these pages.

        Returns:
            Page row dicts in page order.

        Raises:
            FileNotFoundError: When pdf_path does not exist.
            Exception: When the PDF cannot be parsed (caller continues).
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            raise FileNotFoundError(f"no such pdf: {pdf_path}")
        result = self._parser.parse(pdf_path)
        rows = _rows_from_result(article_id, result)
        if ocr_pages:
            existing = {row["page_no"] for row in rows}
            errors = {
                error.page_num: error.message
                for error in (getattr(result, "page_errors", None) or [])
            }
            for page_no in sorted(ocr_pages - existing):
                page = result.get_page(page_no)
                rows.append(
                    {
                        "article_id": article_id,
                        "page_no": page_no,
                        "char_start": 0,
                        "char_end": 0,
                        "text": "",
                        "page_label": (getattr(page, "page_label", "") if page else "") or "",
                        "low_text": True,
                        "page_error": errors.get(page_no, ""),
                        "block_count": 0,
                        "char_count": 0,
                        "blocks": "[]",
                        "ocr_text": None,
                        "ocr_metadata": None,
                    }
                )
            rows.sort(key=lambda row: row["page_no"])
            with pdf_path.open("rb") as handle:
                pdf_sha256 = hashlib.file_digest(handle, "sha256").hexdigest()
            shots = self._parser.screenshot(pdf_path, page_numbers=sorted(ocr_pages))
            by_page = {shot.page_num: shot for shot in shots}
            for row in rows:
                shot = by_page.get(row["page_no"])
                if shot is None:
                    continue
                text, metadata = self._ocr_shot(
                    shot.image_bytes,
                    source_page_no=row["page_no"],
                    pdf_sha256=pdf_sha256,
                    article_id=article_id,
                )
                row["ocr_text"] = text
                row["ocr_metadata"] = json.dumps(metadata, ensure_ascii=False)
        logger.debug("Extracted {} pages from {}", len(rows), pdf_path.name)
        return rows

    def close(self) -> None:
        """Release parser resources."""
        with contextlib.suppress(Exception):
            self._parser.close()
        if self._ocr_parser is not None:
            with contextlib.suppress(Exception):
                self._ocr_parser.close()

    def __enter__(self) -> PageExtractor:
        """Support `with PageExtractor() as extractor`."""
        return self

    def __exit__(self, *exc) -> None:
        """Close on context exit."""
        self.close()


def write_pages_parquet(rows, out_path: str | Path) -> Path:
    """Write page rows to one Parquet file (explicit schema, zstd).

    Args:
        rows: Iterable of page row dicts.
        out_path: Destination file path.

    Returns:
        Path to the written file.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    pl.DataFrame(list(rows), schema=PAGES_SCHEMA).write_parquet(tmp, compression="zstd")
    tmp.rename(out_path)
    return out_path
