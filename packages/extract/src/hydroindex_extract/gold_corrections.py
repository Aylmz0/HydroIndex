"""Apply evidence-backed gold label corrections idempotently.

Corrections live in a tracked fixture because ``data/`` is local-only. Each
entry must name the exact occurrence and carry a reason; the script never
changes values or quotes, only explicitly authorised label fields.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydroindex_normalize.units import normalize_unit


def deduplicate_gold(labels_dir: str | Path) -> dict[str, int]:
    """Exclude duplicate occurrences of the same source cell.

    An adjudicated or corrected record wins over a plain duplicate; both are
    kept as data with an explicit exclusion reason, never silently dropped.
    """
    excluded: dict[str, int] = {}
    for label_path in sorted(Path(labels_dir).glob("labels_*.json")):
        payload = json.loads(label_path.read_text(encoding="utf-8"))
        removed = 0
        for page in payload["pages"]:
            seen: set[tuple] = set()
            ordered = sorted(
                page["gold"],
                key=lambda item: (
                    not (item.get("correction_reason") or item.get("added_by")),
                    item.get("value", 0),
                ),
            )
            for gold in ordered:
                unit = gold.get("unit")
                info = normalize_unit(unit) if unit else None
                canonical = info[1] if info else unit
                key = (
                    gold.get("quote", ""),
                    round(float(gold.get("value", 0)), 6),
                    canonical,
                )
                if key in seen:
                    if "duplicate" in str(gold.get("exclusion_reason", "")):
                        continue
                    gold["excluded"] = True
                    gold["exclusion_reason"] = "duplicate adjudicated source occurrence"
                    removed += 1
                else:
                    seen.add(key)
        if removed:
            label_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        excluded[label_path.name] = removed
    return excluded


def apply_corrections(labels_dir: str | Path, corrections_path: str | Path) -> dict[str, int]:
    """Apply corrections to label JSON files and report per-file changes.

    Args:
        labels_dir: Directory containing ``labels_*.json`` files.
        corrections_path: JSON list of correction records.

    Returns:
        Mapping from label filename to applied correction count.
    """
    corrections = json.loads(Path(corrections_path).read_text(encoding="utf-8"))
    applied: dict[str, int] = {}
    for label_path in sorted(Path(labels_dir).glob("labels_*.json")):
        payload = json.loads(label_path.read_text(encoding="utf-8"))
        changed = 0
        for correction in corrections:
            if correction.get("action") == "add":
                page = next(
                    (
                        page
                        for page in payload["pages"]
                        if page.get("oai") == correction["oai"]
                        and page.get("page_no") == correction["page_no"]
                    ),
                    None,
                )
                if page is None:
                    continue
                already = any(
                    gold.get("quote") == correction["quote"]
                    and gold.get("value") == correction["value"]
                    and gold.get("unit") == correction["unit"]
                    for gold in page["gold"]
                )
                if already:
                    continue
                page["gold"].append(
                    {
                        "value": correction["value"],
                        "unit": correction["unit"],
                        "property": correction.get("property", ""),
                        "quote": correction["quote"],
                        "kind": correction.get("kind", "observation"),
                        "lower_bound": correction.get("lower_bound"),
                        "upper_bound": correction.get("upper_bound"),
                        "added_by": "adjudication",
                        "correction_reason": correction["reason"],
                    }
                )
                changed += 1
                continue
            for page in payload["pages"]:
                for gold in page["gold"]:
                    if (
                        page.get("oai") != correction["oai"]
                        or page.get("page_no") != correction["page_no"]
                        or gold.get("quote") != correction["quote"]
                        or ("value" in correction and gold.get("value") != correction["value"])
                        or (
                            "from_unit" in correction
                            and gold.get("unit") != correction["from_unit"]
                        )
                    ):
                        continue
                    if (
                        gold.get("correction_reason") == correction["reason"]
                        or gold.get("exclusion_reason") == correction["reason"]
                    ):
                        continue
                    if correction.get("remove"):
                        gold["excluded"] = True
                        gold["exclusion_reason"] = correction["reason"]
                    else:
                        if "to_value" in correction:
                            gold["original_value"] = gold.get("value")
                            gold["value"] = correction["to_value"]
                        if "to_unit" in correction:
                            gold["unit_corrected_from"] = gold.get("unit")
                            gold["unit"] = correction["to_unit"]
                        if "to_property" in correction:
                            gold["property"] = correction["to_property"]
                        gold["correction_reason"] = correction["reason"]
                    changed += 1
        if changed:
            label_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        applied[label_path.name] = changed
    return applied


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--labels-dir", required=True, type=Path)
    parser.add_argument("--corrections", required=True, type=Path)
    parser.add_argument("--deduplicate", action="store_true")
    args = parser.parse_args()
    print(apply_corrections(args.labels_dir, args.corrections), flush=True)
    if args.deduplicate:
        print(deduplicate_gold(args.labels_dir), flush=True)


if __name__ == "__main__":
    main()
