"""Audit the page-level evidence chain of extracted measurements and links.

Every stored measurement must be traceable to paper_id + page_no +
quote_span + extraction_method, and every page-level water-body link must
quote text that actually occurs on that page. This module checks those
claims against the page Parquet files produced by the extractor.

Quote matching follows the approach used in folisift's citation verifier:
fold with the project's canonical Turkish folder, try an exact substring,
then a punctuation-insensitive form, then a token-overlap fallback. A
match is reported with its method so weak matches are visible rather than
silently counted as verified.

Usage (from packages/extract):

    uv run python audit_page_evidence.py --db data/HydroIndex.sqlite \\
        --pages-dir ../miner/data/silver/pages --sample 500
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sqlite3
from pathlib import Path

import polars as pl
from hydroindex_core.tr_fold import tr_fold

from hydroindex_extract.measure import _clean_markdown

TOKEN = re.compile(r"\w+", re.UNICODE)
MIN_TOKEN_LEN = 3
TOKEN_OVERLAP_MIN = 0.8
SAMPLE_SEED = 20261121


def quote_status(quote: str, page_text: str) -> tuple[str, float]:
    """Match a stored quote against one page of extracted text.

    Args:
        quote: Stored quote_span (or a link's mention_text).
        page_text: Markdown text of the cited page.

    Returns:
        (method, confidence): "exact" (1.0), "normalized" (0.95),
        "tokens" (overlap ratio), or "missing" (0.0).
    """
    if not quote or not page_text:
        return "missing", 0.0
    folded_quote = tr_fold(quote)
    folded_page = tr_fold(page_text)
    if folded_quote in folded_page:
        return "exact", 1.0

    compact_quote = "".join(ch for ch in folded_quote if ch.isalnum())
    compact_page = "".join(ch for ch in folded_page if ch.isalnum())
    if compact_quote and compact_quote in compact_page:
        return "normalized", 0.95

    quote_tokens = {t for t in TOKEN.findall(folded_quote) if len(t) >= MIN_TOKEN_LEN}
    page_tokens = {t for t in TOKEN.findall(folded_page) if len(t) >= MIN_TOKEN_LEN}
    if quote_tokens:
        overlap = len(quote_tokens & page_tokens) / len(quote_tokens)
        if overlap >= TOKEN_OVERLAP_MIN:
            return "tokens", round(overlap, 3)
    return "missing", 0.0


def source_snippet(page_text: str, quote: str, width: int = 160) -> str:
    """Return the source sentence window around a quote for manual review.

    Args:
        page_text: Page markdown from Parquet.
        quote: Stored quote to locate.
        width: Characters to include before and after the match.

    Returns:
        Extracted window with newlines collapsed, or an empty string.
    """
    folded_page = tr_fold(page_text)
    folded_quote = tr_fold(quote)
    index = folded_page.find(folded_quote)
    if index < 0:
        compact = "".join(ch for ch in folded_quote if ch.isalnum())
        compact_page = "".join(ch for ch in folded_page if ch.isalnum())
        if not compact or compact not in compact_page:
            return ""
        index = compact_page.find(compact)
        # Approximate the original offset by proportional position; the
        # folded page keeps code-point length, so slicing stays safe.
        index = min(index, max(0, len(page_text) - 1))
    start = max(0, index - width)
    end = min(len(page_text), index + len(quote) + width)
    return " ".join(page_text[start:end].split())


def load_page_texts(
    pages_dir: Path, wanted: set[tuple[str, int]]
) -> dict[tuple[str, int], dict[str, str | None]]:
    """Read requested native/OCR page artifacts from Parquet.

    Args:
        pages_dir: Directory holding batch-*.parquet files.
        wanted: Set of (article_id as stored in Parquet, page_no).

    Returns:
        Mapping to ``text``, ``ocr_text`` and parsed ``ocr_metadata``.
    """
    found: dict[tuple[str, int], dict[str, str | None]] = {}
    for path in sorted(pages_dir.rglob("*.parquet")):
        remaining = wanted - found.keys()
        if not remaining:
            break
        names = set(pl.read_parquet_schema(path).names())
        columns = ["article_id", "page_no", "text"]
        if "ocr_text" in names:
            columns.append("ocr_text")
        if "ocr_metadata" in names:
            columns.append("ocr_metadata")
        frame = pl.read_parquet(path, columns=columns)
        for row in frame.iter_rows(named=True):
            key = (row["article_id"], int(row["page_no"]))
            if key in remaining and row["text"]:
                found[key] = {
                    "text": row["text"],
                    "ocr_text": row.get("ocr_text"),
                    "ocr_metadata": row.get("ocr_metadata"),
                }
    return found


def _reservoir_sample(cursor, size: int, rng: random.Random) -> list[tuple]:
    """Deterministic fixed-size sample with bounded memory."""
    chosen: list[tuple] = []
    seen = 0
    while batch := cursor.fetchmany(1000):
        for row in batch:
            seen += 1
            if len(chosen) < size:
                chosen.append(row)
            else:
                index = rng.randrange(seen)
                if index < size:
                    chosen[index] = row
    return chosen


def sample_rows(
    conn: sqlite3.Connection, sample: int, seed: int
) -> tuple[list[tuple], list[tuple]]:
    """Pick deterministic measurement and page-link samples with OAI ids.

    Args:
        conn: Read-only miner database connection.
        sample: Maximum rows per kind.
        seed: Random seed for reproducibility.

    Returns:
        (measurements, links): measurement tuples carry quote origin and
        artifact id after the quote; link tuples are (id, oai, page, quote).
    """
    rng = random.Random(seed)
    measurement_cursor = conn.execute(
        "SELECT m.id, a.oai_identifier, m.page_no, m.quote_span,"
        " COALESCE(m.quote_origin, 'native_text_layer'), m.text_artifact_id"
        " FROM measurements m JOIN articles a ON a.id=m.paper_id"
        " WHERE m.page_no > 0 AND m.quote_span IS NOT NULL AND m.quote_span != ''"
        " ORDER BY m.id"
    )
    link_cursor = conn.execute(
        "SELECT l.id, a.oai_identifier, l.page_no, l.mention_text"
        " FROM paper_water_body l JOIN articles a ON a.id=l.paper_id"
        " WHERE l.page_no > 0 AND l.mention_text IS NOT NULL AND l.mention_text != ''"
        " ORDER BY l.id"
    )
    return (
        _reservoir_sample(measurement_cursor, sample, rng),
        _reservoir_sample(link_cursor, sample, rng),
    )


def audit(
    conn: sqlite3.Connection, pages_dir: Path, *, sample: int = 500, seed: int = SAMPLE_SEED
) -> dict:
    """Run structural checks plus sampled quote verification.

    Args:
        conn: Read-only database connection.
        pages_dir: Page Parquet directory.
        sample: Rows per kind to verify against page text.
        seed: Sampling seed.

    Returns:
        Dict with counts, sampled verification results and failure details.
    """
    stats: dict[str, object] = {"sample": sample, "seed": seed}
    for label, sql in (
        ("measurements", "SELECT COUNT(*) FROM measurements"),
        ("bad_measurement_page", "SELECT COUNT(*) FROM measurements WHERE page_no <= 0"),
        (
            "bad_measurement_evidence",
            "SELECT COUNT(*) FROM measurements WHERE quote_span IS NULL OR quote_span = ''"
            " OR extraction_method IS NULL OR extraction_method = ''",
        ),
        (
            "bad_regulatory_layout",
            "SELECT COUNT(*) FROM measurements WHERE measurement_kind = 'regulatory_limit'"
            " AND (standard_body IS NULL OR standard_body = '' OR source_x IS NULL"
            " OR column_key IS NULL OR column_key = '' OR lower_bound IS NULL)",
        ),
        (
            "bad_ocr_evidence",
            "SELECT COUNT(*) FROM measurements WHERE quote_origin = 'ocr'"
            " AND (text_artifact_id IS NULL OR text_artifact_id = ''"
            " OR extraction_method NOT LIKE 'ocr-%')",
        ),
        ("page_links", "SELECT COUNT(*) FROM paper_water_body WHERE page_no > 0"),
        ("bad_link_page", "SELECT COUNT(*) FROM paper_water_body WHERE page_no <= 0"),
    ):
        stats[label] = conn.execute(sql).fetchone()[0]

    measurements, links = sample_rows(conn, sample, seed)
    ocr_measurements = conn.execute(
        "SELECT m.id, a.oai_identifier, m.page_no, m.quote_span, m.quote_origin,"
        " m.text_artifact_id FROM measurements m JOIN articles a ON a.id=m.paper_id"
        " WHERE m.quote_origin = 'ocr' ORDER BY m.id LIMIT ?",
        (sample,),
    ).fetchall()
    wanted = {(row[1], row[2]) for row in measurements + links + ocr_measurements if row[1]}
    texts = load_page_texts(pages_dir, wanted)

    for kind, rows in (
        ("measurement", measurements),
        ("link", links),
        ("ocr_measurement", ocr_measurements),
    ):
        methods: dict[str, int] = {}
        failures: list[dict] = []
        for item in rows:
            row_id, oai, page_no, quote = item[:4]
            payload = texts.get((oai, int(page_no)), {})
            artifact_error = ""
            is_measurement = kind != "link"
            if kind == "link":
                text = payload.get("text") or ""
            elif kind == "ocr_measurement" or item[4] == "ocr":
                text = payload.get("ocr_text") or ""
                try:
                    metadata = json.loads(payload.get("ocr_metadata") or "{}")
                except json.JSONDecodeError:
                    metadata = {}
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None
                if not (
                    metadata.get("artifact_id") == item[5]
                    and metadata.get("source_page_no") == page_no
                    and metadata.get("text_sha256") == digest
                ):
                    artifact_error = "OCR artifact identity/hash mismatch"
            else:
                text = payload.get("text") or ""
            source = _clean_markdown(text) if is_measurement else text
            method, confidence = quote_status(quote, source)
            if is_measurement and method != "exact":
                artifact_error = artifact_error or "quote is not exact in page artifact"
                method = "missing"
            if artifact_error:
                method = "missing"
            methods[method] = methods.get(method, 0) + 1
            if method == "missing":
                failures.append(
                    {
                        "kind": kind,
                        "id": row_id,
                        "oai": oai,
                        "page_no": page_no,
                        "quote": quote[:120],
                        "page_found": bool(text),
                        "artifact_error": artifact_error,
                        "source_snippet": source_snippet(text, quote)[:240],
                    }
                )
        stats[f"{kind}_methods"] = methods
        stats[f"{kind}_failures"] = failures[:20]
        stats[f"{kind}_failure_count"] = len(failures)
    return stats


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Miner SQLite path")
    parser.add_argument("--pages-dir", required=True, help="Page Parquet directory")
    parser.add_argument("--sample", type=int, default=500, help="Rows per kind to verify")
    parser.add_argument("--seed", type=int, default=SAMPLE_SEED, help="Sampling seed")
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        stats = audit(conn, Path(args.pages_dir), sample=args.sample, seed=args.seed)
    finally:
        conn.close()
    for key, value in stats.items():
        print(f"{key}: {value}", flush=True)
    if (
        stats["bad_measurement_page"]
        or stats["bad_measurement_evidence"]
        or stats["bad_regulatory_layout"]
        or stats["bad_ocr_evidence"]
    ):
        raise SystemExit("structural evidence failure")
    if (
        stats["measurement_failure_count"]
        or stats["link_failure_count"]
        or stats["ocr_measurement_failure_count"]
    ):
        raise SystemExit("sampled quote verification failure")


if __name__ == "__main__":
    main()
