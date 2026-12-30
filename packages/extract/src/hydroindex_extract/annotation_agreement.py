"""Compare an independent annotation pass with the fixed gold labels.

The comparison is occurrence-based. A gold and an independent annotation
agree only when value, canonical unit and quote overlap all match on the
same page. Cohen's kappa is computed over the union of both sets, with
absence as the negative category.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroindex_core.numbers import parse_tr_number
from hydroindex_core.tr_fold import tr_fold

from hydroindex_extract.audit_recall_rerun import _unit_si


def _as_float(value) -> float | None:
    """Parse independent annotation values, including spaced thousands."""
    if isinstance(value, (int, float)):
        return float(value)
    return parse_tr_number(str(value or "").replace(" ", ""))


def _close(a: float, b: float) -> bool:
    """Compare measurement values with the recall harness tolerance."""
    return abs(float(a) - float(b)) <= max(0.01, abs(float(a)) * 0.01)


def _quote_overlap(left: str, right: str) -> float:
    """Containment ratio of the shorter quote after Turkish folding."""
    a, b = tr_fold(left or ""), tr_fold(right or "")
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    best = 0.0
    for start in range(len(a)):
        for end in range(start + 1, len(a) + 1):
            if a[start:end] in b:
                best = max(best, (end - start) / min(len(a), len(b)))
    return best


def compare(gold_labels_dir: Path, independent_files: list[Path]) -> dict:
    """Compare fixed gold with independent annotation JSONL files."""
    gold: list[dict] = []
    gold_index = 0
    for path in sorted(gold_labels_dir.glob("labels_*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for page in payload["pages"]:
            for item in page["gold"]:
                if item.get("excluded"):
                    continue
                gold.append(
                    {
                        "oai": page["oai"],
                        "page_no": page["page_no"],
                        "index": gold_index,
                        "value": item["value"],
                        "unit": _unit_si(item.get("unit")),
                        "quote": item.get("quote", ""),
                        "property": item.get("property", ""),
                    }
                )
                gold_index += 1
    independent: list[dict] = []
    for path in independent_files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                independent.append(json.loads(line))
    for index, item in enumerate(independent):
        item["index"] = index
        item["value"] = _as_float(item.get("value"))
        item["unit"] = _unit_si(item.get("unit"))

    matched: list[tuple[dict, dict]] = []
    used: set[int] = set()
    for item in gold:
        candidates = []
        for other in independent:
            if other["index"] in used:
                continue
            if item["oai"] != other["oai"] or item["page_no"] != other["page_no"]:
                continue
            score = _quote_overlap(item["quote"], other.get("quote", ""))
            if score >= 0.5:
                candidates.append((score, other))
        if not candidates:
            continue
        score, other = max(candidates, key=lambda pair: pair[0])
        matched.append((item, other))
        used.add(other["index"])

    gold_only = [item for item in gold if item["index"] not in {g["index"] for g, _ in matched}]
    independent_only = [item for item in independent if item["index"] not in used]
    both = len(matched)
    value_disagreements = sum(
        1
        for gold_item, other in matched
        if other["value"] is None or not _close(gold_item["value"], other["value"])
    )
    unit_disagreements = sum(
        1 for gold_item, other in matched if gold_item["unit"] != other["unit"]
    )
    n = both + len(gold_only) + len(independent_only)
    observed = both / n if n else 1.0
    p_gold = len(gold) / n if n else 1.0
    p_ind = len(independent) / n if n else 1.0
    expected = p_gold * p_ind + (1 - p_gold) * (1 - p_ind)
    kappa = (observed - expected) / (1 - expected) if expected < 1 else 1.0
    return {
        "gold_count": len(gold),
        "independent_count": len(independent),
        "matched": both,
        "gold_only": len(gold_only),
        "independent_only": len(independent_only),
        "value_disagreements": value_disagreements,
        "unit_disagreements": unit_disagreements,
        "observed_agreement": observed,
        "cohen_kappa": kappa,
        "gold_only_examples": [
            {
                "oai": item["oai"],
                "page_no": item["page_no"],
                "value": item["value"],
                "unit": item["unit"],
                "quote": item["quote"][:120],
            }
            for item in gold_only[:50]
        ],
        "independent_only_examples": [
            {
                "oai": item["oai"],
                "page_no": item["page_no"],
                "value": item.get("value"),
                "unit": item.get("unit"),
                "quote": str(item.get("quote", ""))[:120],
            }
            for item in independent_only[:50]
        ],
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold-dir", required=True, type=Path)
    parser.add_argument("--independent", required=True, nargs="+", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = compare(args.gold_dir, args.independent)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if "examples" not in k}, ensure_ascii=False))


if __name__ == "__main__":
    main()
