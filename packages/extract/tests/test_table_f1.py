"""Table-detection F1 lock on the hand-labeled set (38 blocks).

Single rater, non-blind (rater built the rule) — directionally honest,
not publication-grade. A second rater upgrades it. The floor guards
regressions: separator-gated detection must stay above it.
"""

import csv
from pathlib import Path

from hydroindex_extract.measure import _segments

_FLOOR = 0.85


def _verdict(block_text: str) -> int:
    for kind, block, _ref in _segments(block_text):
        if "|" in block:
            return 0 if kind == "junk" else 1
    return 0


def test_table_detection_f1_floor():
    path = Path(__file__).parent / "fixtures" / "table_labels.csv"
    tp = fp = tn = fn = 0
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pred = _verdict(row["table_text"])
            truth = int(row["label"])
            if pred == 1 and truth == 1:
                tp += 1
            elif pred == 1:
                fp += 1
            elif truth == 0:
                tn += 1
            else:
                fn += 1
    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    f1 = 2 * precision * recall / (precision + recall)
    assert (tp, fp, tn, fn) == (28, 7, 3, 0)
    assert f1 >= _FLOOR, f"F1 {f1:.3f} below floor {_FLOOR}"
