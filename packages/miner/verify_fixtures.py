"""Fixture precision/recall report against the live catalog DB.

Evaluates the hand-labeled article sets (100 metadata, 46 filter, 30
probe) after a scoring run. Kept as an ops tool so the verification gate
is reproducible after every model change.

Usage (from packages/miner):

    uv run python verify_fixtures.py
"""

from __future__ import annotations

import csv
import sqlite3

DB = "data/HydroIndex.sqlite"
FIXTURES = (
    "tests/fixtures/meta_labels.csv",
    "tests/fixtures/article_filter_labels.csv",
    "tests/fixtures/recall_probe_labels.csv",
)


def main() -> None:
    """Print precision/recall and the remaining false negatives per set."""
    conn = sqlite3.connect(DB)
    for path in FIXTURES:
        tp = fp = fn = 0
        misses: list[int] = []
        with open(path, encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                article_id, label = int(row["id"]), int(row["label"])
                result = conn.execute(
                    "SELECT is_water_candidate FROM articles WHERE id = ?",
                    (article_id,),
                ).fetchone()
                predicted = int(result[0]) if result else 0
                tp += predicted and label
                fp += predicted and not label
                fn += (not predicted) and label
                if label and not predicted:
                    misses.append(article_id)
        precision = tp / (tp + fp) if tp + fp else 1.0
        recall = tp / (tp + fn) if tp + fn else 1.0
        print(f"{path.rsplit('/', 1)[-1]}: P={precision:.3f} R={recall:.3f} fn={misses}")
    conn.close()


if __name__ == "__main__":
    main()
