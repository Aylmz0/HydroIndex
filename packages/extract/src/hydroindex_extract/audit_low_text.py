"""Audit low-text and failed pages flagged during PDF extraction.

liteparse runs with OCR off. A page whose markdown is only an empty code
fence (`````text`````) is a visual/scanned page: no measurement can be
extracted from it deterministically. These pages are advisory evidence
for a human/OCR route, never a gate on selection or measurement rows.

Usage (from packages/extract):

    uv run python src/hydroindex_extract/audit_low_text.py \\
        --db data/HydroIndex.sqlite --out low_text_report.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

VISUAL_MAX_CHARS = 12
LOW_TEXT_THRESHOLD = 120


def classify_page(char_count: int, page_error: str) -> str | None:
    """Classify one page row into an advisory review category.

    Args:
        char_count: Non-whitespace characters from ``parse_quality``.
        page_error: liteparse page error, empty when none.

    Returns:
        ``"error"``, ``"visual"``, ``"sparse"`` or None for a normal page.
    """
    if page_error:
        return "error"
    if char_count <= VISUAL_MAX_CHARS:
        return "visual"
    if char_count < LOW_TEXT_THRESHOLD:
        return "sparse"
    return None


def audit(conn: sqlite3.Connection, *, examples: int = 20) -> dict:
    """Aggregate parse-quality rows into a review report.

    Args:
        conn: Read-only miner database connection.
        examples: Maximum example rows per category.

    Returns:
        Report dict with counts and affected paper ids.
    """
    rows = conn.execute(
        """
        SELECT q.paper_id, a.oai_identifier, q.page_no, q.char_count,
               COALESCE(q.page_error, ''),
               EXISTS (SELECT 1 FROM measurements m WHERE m.paper_id = q.paper_id)
        FROM parse_quality q
        JOIN articles a ON a.id = q.paper_id
        WHERE q.low_text = 1 OR COALESCE(q.page_error, '') != ''
        ORDER BY q.paper_id, q.page_no
        """
    ).fetchall()

    counts: Counter[str] = Counter()
    papers: dict[str, set[int]] = {}
    zero_measurement_papers: dict[str, set[int]] = {}
    sample: dict[str, list[dict]] = {}
    for paper_id, oai, page_no, char_count, page_error, has_measurements in rows:
        category = classify_page(int(char_count or 0), page_error or "")
        if category is None:
            continue
        counts[category] += 1
        papers.setdefault(category, set()).add(paper_id)
        if not has_measurements:
            zero_measurement_papers.setdefault(category, set()).add(paper_id)
        if len(sample.get(category, [])) < examples:
            sample.setdefault(category, []).append(
                {
                    "paper_id": paper_id,
                    "oai": oai,
                    "page_no": page_no,
                    "char_count": char_count,
                    "page_error": page_error,
                }
            )

    return {
        "counts": dict(counts),
        "papers": {key: len(value) for key, value in papers.items()},
        "papers_without_measurements": {
            key: len(value) for key, value in zero_measurement_papers.items()
        },
        "examples": sample,
        "policy": "advisory: OCR/visual review only, never a selection gate",
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Miner SQLite path")
    parser.add_argument("--out", help="Optional JSON output path")
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    try:
        report = audit(conn)
    finally:
        conn.close()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    print(text, flush=True)


if __name__ == "__main__":
    main()
