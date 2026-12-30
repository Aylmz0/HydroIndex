"""Re-score the annotated recall sample with the current extractor.

The gold labels are fixed; only the deterministic extractor changes. This
lets a fix be evaluated on the same 120-page ground truth without asking
annotators to repeat their work. When present, ``recall_blocks.json`` next
to the sample supplies the same pages' native liteparse layout; an optional
``recall_ocr.json`` overrides explicitly queued pages with raw OCR text.
Gold text and labels remain unchanged.

Usage (from packages/extract):

    uv run python src/hydroindex_extract/audit_recall_rerun.py \\
        --sample ../data/annotation/recall_sample.jsonl \\
        --labels-dir ../data/annotation --out data/recall_rerun.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from hydroindex_core.tr_fold import tr_fold
from hydroindex_normalize.units import normalize_unit

from hydroindex_extract.audit_recall_results import (
    cluster_bootstrap,
    pooled_wilson,
    weighted_recall,
)
from hydroindex_extract.measure import OCR_METHOD, extract_measurements

POPULATION_PAGES = {
    "H1_prose": 76349,
    "H2_table": 57050,
    "H3_junk_formula": 1575,
    "H4_low_text": 6025,
}
_UNIT_IN_TEXT = re.compile(
    r"(mg/L|°C|oc|µmhos/cm|µS/cm|mS/cm|m3/s|m³/s|m3/gün|m³/gün|"
    r"mg/kg|km²|km2|m²|m2|m³|m3|pH|NTU|ha|km|promil|m)",
    re.IGNORECASE,
)


def _unit_si(raw: str | None) -> str | None:
    """Canonical unit for a gold label's unit string."""
    if not raw:
        return None
    direct = normalize_unit(raw)
    if direct:
        return direct[1]
    match = _UNIT_IN_TEXT.search(str(raw))
    if not match:
        return None
    found = normalize_unit(match.group(1))
    return found[1] if found else None


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.01, abs(a) * 0.01)


def _quote_span(text: str, quote: str) -> tuple[int, int] | None:
    """Locate a quote in a page artifact, raw first then folded."""
    if not quote:
        return None
    index = text.find(quote)
    if index >= 0:
        return index, index + len(quote)
    folded_quote = tr_fold(quote)
    index = tr_fold(text).find(folded_quote)
    if index >= 0:
        return index, index + len(folded_quote)
    return None


def _quote_score(gold_quote: str, row_quote: str, page_text: str) -> float:
    """Overlap of two quote spans, normalised by the shorter span."""
    gold_span = _quote_span(page_text, gold_quote)
    row_span = _quote_span(page_text, row_quote)
    if gold_span is None or row_span is None:
        return 0.0
    overlap = max(0, min(gold_span[1], row_span[1]) - max(gold_span[0], row_span[0]))
    shorter = min(gold_span[1] - gold_span[0], row_span[1] - row_span[0])
    return overlap / shorter if shorter else 0.0


def _match_gold_rows(
    gold_rows: list[dict], rows: list[dict], page_text: str
) -> tuple[int, set[int]]:
    """Maximum-cardinality gold/row matching, preferring quote evidence.

    A corrupt gold quote cannot consume a clean row whose quote overlaps a
    different gold occurrence. Cardinality stays maximal; quote overlap only
    breaks ties.
    """
    edges: dict[int, list[tuple[int, float]]] = {}
    for gold_index, gold in enumerate(gold_rows):
        unit = _unit_si(gold.get("unit"))
        candidates: list[tuple[int, float]] = []
        for row_index, row in enumerate(rows):
            if not _close(gold["value"], row["value"]):
                continue
            if unit is not None and unit != row["unit_si"]:
                continue
            candidates.append(
                (
                    row_index,
                    _quote_score(gold.get("quote", ""), row.get("quote_span", ""), page_text),
                )
            )
        edges[gold_index] = sorted(candidates, key=lambda item: (-item[1], item[0]))

    owner: dict[int, int] = {}

    def assign(gold_index: int, seen: set[int]) -> bool:
        for row_index, _ in edges[gold_index]:
            if row_index in seen:
                continue
            seen.add(row_index)
            if row_index not in owner or assign(owner[row_index], seen):
                owner[row_index] = gold_index
                return True
        return False

    order = sorted(
        edges,
        key=lambda index: (-(edges[index][0][1] if edges[index] else 0.0), index),
    )
    for gold_index in order:
        assign(gold_index, set())
    return len(owner), set(owner)


def rerun(sample_path: Path, labels_dir: Path) -> dict:
    """Re-score every annotated page and aggregate weighted recall."""
    labels: dict[str, dict] = {}
    for path in labels_dir.glob("labels_*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        labels[payload["stratum"]] = {
            (page["oai"], page["page_no"]): page for page in payload["pages"]
        }

    per_stratum: dict[str, list[dict]] = {name: [] for name in POPULATION_PAGES}
    blocks_path = sample_path.with_name("recall_blocks.json")
    layout_blocks = (
        json.loads(blocks_path.read_text(encoding="utf-8")) if blocks_path.exists() else {}
    )
    ocr_path = sample_path.with_name("recall_ocr.json")
    ocr_texts = json.loads(ocr_path.read_text(encoding="utf-8")) if ocr_path.exists() else {}
    for line in sample_path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        page = json.loads(line)
        gold_page = labels[page["stratum"]][(page["oai"], page["page_no"])]
        key = f"{page['oai']}|{page['page_no']}"
        ocr_text = ocr_texts.get(key)
        if ocr_text:
            source_text = ocr_text
            rows = extract_measurements(ocr_text, page["page_no"], None, source_method=OCR_METHOD)
        else:
            source_text = page["text"]
            rows = extract_measurements(source_text, page["page_no"], layout_blocks.get(key))
        gold_items = [item for item in gold_page["gold"] if not item.get("excluded")]
        hits, used = _match_gold_rows(gold_items, rows, source_text)
        per_stratum[page["stratum"]].append(
            {
                "oai": page["oai"],
                "page_no": page["page_no"],
                "gold_count": len(gold_items),
                "tp": hits,
                "fn": len(gold_items) - hits,
                "fp": len(rows) - len(used),
            }
        )

    labels_for_stats = {name: {"pages": pages} for name, pages in per_stratum.items()}
    weighted = weighted_recall(labels_for_stats, POPULATION_PAGES)
    bootstrap = cluster_bootstrap(labels_for_stats, POPULATION_PAGES, iterations=400)
    tp = sum(sum(p["tp"] for p in pages) for pages in per_stratum.values())
    gold = sum(sum(p["gold_count"] for p in pages) for pages in per_stratum.values())
    return {
        "weighted": weighted,
        "bootstrap": bootstrap,
        "wilson": pooled_wilson(tp, gold),
        "pooled_tp": tp,
        "pooled_gold": gold,
        "pages": per_stratum,
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", required=True, help="recall_sample.jsonl")
    parser.add_argument("--labels-dir", required=True, help="directory with labels_*.json")
    parser.add_argument("--out", required=True, help="output JSON path")
    args = parser.parse_args()
    report = rerun(Path(args.sample), Path(args.labels_dir))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"weighted={report['weighted']['recall']:.4f} bootstrap={report['bootstrap']}")


if __name__ == "__main__":
    main()
