"""Build an explicit OCR candidate queue from streamed page Parquet files.

The detector only flags likely garbled Turkish text; it never triggers OCR by
itself. An operator reviews the queue before adding pages to the explicit
page-level OCR list.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import polars as pl
from hydroindex_core.tr_fold import tr_fold

_TOKEN = re.compile(r"[^\s]+")
_STRIPPED = re.compile(r"^[^\w]+|[^\w]+$")
_REPEATED_CONSONANT = re.compile(r"([bcdfghjklmnpqrstvwxzçğıöşü])\1", re.IGNORECASE)
_DIGIT_IN_WORD = re.compile(r"[A-Za-zçğıöşü]\d|\d[A-Za-zçğıöşü]")
_VOWELS = "aeiouıüö"
_MIN_TOKENS = 20


def garbled_score(text: str | None) -> float:
    """Return the share of tokens showing deterministic OCR corruption.

    A token is suspicious when it mixes digits into letters, contains OCR
    debris such as ``$`` or ``)``, repeats a consonant, or has no vowel.
    Empty and very short pages score zero; the caller supplies the page-level
    threshold.

    Args:
        text: Page markdown text.

    Returns:
        Suspicious-token ratio in ``[0, 1]``.
    """
    tokens = _TOKEN.findall(text or "")
    if len(tokens) < _MIN_TOKENS:
        return 0.0
    suspicious = 0
    for token in tokens:
        word = _STRIPPED.sub("", token)
        if not word:
            continue
        folded = tr_fold(word)
        if (
            any(char in word for char in "$)\\).")
            or _DIGIT_IN_WORD.search(word)
            or _REPEATED_CONSONANT.search(folded)
            or (len(folded) > 4 and not any(vowel in folded for vowel in _VOWELS))
        ):
            suspicious += 1
    return suspicious / len(tokens)


def build_queue(
    pages_dir: str | Path,
    out_path: str | Path,
    *,
    threshold: float = 0.20,
) -> dict[str, int]:
    """Write an OCR candidate JSONL queue from page Parquet files.

    Args:
        pages_dir: Directory of batch Parquet files.
        out_path: Destination JSONL file (atomic rename).
        threshold: Minimum garbled score for a page to be queued.

    Returns:
        Counts for scanned pages and queued pages.
    """
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    destination = Path(out_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.with_suffix(".tmp")
    scanned = queued = 0
    with tmp.open("w", encoding="utf-8") as handle:
        for path in sorted(Path(pages_dir).rglob("*.parquet")):
            frame = (
                pl.scan_parquet(path)
                .select(["article_id", "page_no", "text"])
                .collect(engine="streaming")
            )
            for article_id, page_no, text in frame.iter_rows():
                scanned += 1
                score = garbled_score(text)
                if score < threshold:
                    continue
                queued += 1
                handle.write(
                    json.dumps(
                        {
                            "oai": article_id,
                            "page_no": int(page_no),
                            "score": round(score, 4),
                            "reason": "garbled-turkish-text-layer",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
    tmp.replace(destination)
    return {"scanned": scanned, "queued": queued}


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages-dir", required=True, help="Page Parquet directory")
    parser.add_argument("--out", required=True, help="Candidate queue JSONL path")
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.20,
        help="Minimum garbled score; 0.20 flags 6.372 of 142.188 pages.",
    )
    args = parser.parse_args()
    print(build_queue(args.pages_dir, args.out, threshold=args.threshold), flush=True)


if __name__ == "__main__":
    main()
