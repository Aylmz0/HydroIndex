"""Recall-review harness for measurement extraction.

The evidence auditor verifies that stored measurements are traceable
(precision of the evidence chain). This harness looks in the other
direction: it scans page text for number+unit occurrences that the
extractor did not turn into a measurement, and reports them for manual
labelling. An unmatched occurrence is a *candidate*, not proof of a miss
— years, catalogue numbers and institution codes also look like numbers
with units — so the tool never claims a recall number by itself.

Usage (from packages/extract):

    uv run python src/hydroindex_extract/audit_measure_recall.py \\
        --pages-dir ../miner/data/silver/pages --sample 100 --out recall_candidates.json
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

import polars as pl
from hydroindex_core.numbers import parse_tr_number
from hydroindex_normalize.units import UNIT_TABLE, normalize_unit

from hydroindex_extract.measure import extract_measurements

SEED = 20261122
_UNITS = sorted(UNIT_TABLE, key=len, reverse=True)
_HIT = (
    r"(?<!\d)(\d{1,3}(?:\.\d{3})+|\d+(?:\.\d+)?(?:,\d+)?|\d+)\s*("
    + "|".join(re.escape(unit) for unit in _UNITS)
    # Do not accept a unit that is only the prefix of a longer word:
    # "225 ml" must not become 225 m, "26 Haziran" not 26 ha.
    + r")(?![a-zA-ZçğıöşüÇĞİÖŞÜ0-9/])"
)


def _matched_values(rows: list[dict]) -> set[float]:
    """Values an extracted row accounts for, including range endpoints."""
    values: set[float] = set()
    for row in rows:
        values.add(round(row["value"], 2))
        uncertainty = row.get("uncertainty")
        if uncertainty:
            values.add(round(abs(uncertainty), 2))
            values.add(round(row["value"] - uncertainty, 2))
            values.add(round(row["value"] + uncertainty, 2))
    return values


def find_unmatched(text: str, page_no: int = 1) -> list[dict]:
    """Return number+unit occurrences not accounted for by the extractor.

    Args:
        text: One page of liteparse markdown.
        page_no: Page number passed to the extractor.

    Returns:
        Dicts with ``token``, ``value``, ``unit`` and ``snippet`` keys.
    """
    pattern = re.compile(_HIT, re.IGNORECASE)
    matched = _matched_values(extract_measurements(text, page_no))
    out: list[dict] = []
    for hit in pattern.finditer(text or ""):
        value = parse_tr_number(hit.group(1))
        if value is None or normalize_unit(hit.group(2)) is None:
            continue
        if round(value, 2) in matched:
            continue
        line_start = text.rfind("\n", 0, hit.start()) + 1
        line_end = text.find("\n", hit.end())
        line = text[line_start : line_end if line_end >= 0 else len(text)]
        # A pipe-table cell naming a unit ("| 10 mg/l |") types the
        # column; it is not a measurement of 10 mg/l.
        token_cell = re.search(r"\|\s*" + re.escape(hit.group(0).strip()) + r"\s*\|", line)
        if token_cell:
            continue
        start = max(0, hit.start() - 70)
        end = min(len(text), hit.end() + 70)
        out.append(
            {
                "token": hit.group(0),
                "value": value,
                "unit": hit.group(2),
                "snippet": " ".join(text[start:end].split()),
            }
        )
    return out


def sample_pages(pages_dir: Path, sample: int, seed: int) -> list[tuple[str, int, str]]:
    """Deterministically sample non-empty pages with bounded memory."""
    rng = random.Random(seed)
    chosen: list[tuple[str, int, str]] = []
    seen = 0
    for path in sorted(pages_dir.rglob("*.parquet")):
        frame = (
            pl.scan_parquet(path)
            .select(["article_id", "page_no", "text"])
            .collect(engine="streaming")
        )
        for article_id, page_no, text in frame.iter_rows():
            if not text or len(text) <= 200:
                continue
            seen += 1
            row = (article_id, int(page_no), text)
            if len(chosen) < sample:
                chosen.append(row)
            else:
                index = rng.randrange(seen)
                if index < sample:
                    chosen[index] = row
    return chosen


def audit(pages_dir: Path, sample: int = 100, seed: int = SEED) -> dict:
    """Run the harness over a deterministic page sample.

    Args:
        pages_dir: Page Parquet directory.
        sample: Page count.
        seed: Sampling seed.

    Returns:
        Report dict with counts and up to 50 candidate examples.
    """
    pages = sample_pages(pages_dir, sample, seed)
    candidates: list[dict] = []
    for article_id, page_no, text in pages:
        for row in find_unmatched(text, page_no):
            row["article_id"] = article_id
            row["page_no"] = page_no
            candidates.append(row)
    return {
        "pages": len(pages),
        "unmatched_candidates": len(candidates),
        "examples": candidates[:50],
        "note": "Candidates need manual labelling; this is not a recall score.",
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages-dir", required=True, help="Page Parquet directory")
    parser.add_argument("--sample", type=int, default=100, help="Pages to sample")
    parser.add_argument("--seed", type=int, default=SEED, help="Sampling seed")
    parser.add_argument("--out", help="Optional JSON output path")
    args = parser.parse_args()

    report = audit(Path(args.pages_dir), args.sample, args.seed)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")
    print(text, flush=True)


if __name__ == "__main__":
    main()
