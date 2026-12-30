"""Classify missed gold measurements by their failure pattern.

A taxonomy turns the recall gap into actionable engineering work: each
category maps to one fix in the extractor. Read-only; never edits data.
"""

from __future__ import annotations

import re

from hydroindex_core.tr_fold import tr_fold
from hydroindex_normalize.units import normalize_unit

_APPROX = "⁓∼~≈"


def classify_failure(gold: dict, page_text: str) -> str:
    """Return one of split_cell_unit / range_context / spacing_marker /
    unknown_unit / other.

    Args:
        gold: Annotated occurrence with ``quote`` and ``unit``.
        page_text: Full page markdown containing the occurrence.
    """
    quote = str(gold.get("quote") or "")
    unit = str(gold.get("unit") or "")
    folded_quote = tr_fold(quote)
    folded_unit = tr_fold(unit)
    folded_page = tr_fold(page_text or "")

    # 1. Table value and unit are in different cells/rows.
    lines = page_text.splitlines()
    line_index = next((i for i, line in enumerate(lines) if quote[:25] in line), -1)
    if line_index >= 0 and "|" in lines[line_index]:
        cells = [tr_fold(cell) for cell in lines[line_index].split("|")]
        neighbours = cells
        if line_index + 1 < len(lines) and "|" in lines[line_index + 1]:
            neighbours = neighbours + [tr_fold(c) for c in lines[line_index + 1].split("|")]
        value_cells = [cell for cell in cells if folded_quote and folded_quote in cell]
        value_has_unit = any(folded_unit in cell for cell in value_cells)
        if not value_has_unit and any(folded_unit in cell for cell in neighbours):
            return "split_cell_unit"

    # 2. Approximation marks and missing space before a unit.
    if any(mark in quote for mark in _APPROX) or re.search(r"\d[A-Za-zµ°²³]", quote):
        return "spacing_marker"
    if "  " in quote:
        return "spacing_marker"

    # 3. Range or context-inferred unit.
    if re.search(r"\d\s*[-–]\s*\d", quote):
        return "range_context"
    quote_pos = folded_page.find(folded_quote)
    window = (
        folded_page[max(0, quote_pos - 80) : quote_pos + len(folded_quote) + 80]
        if quote_pos >= 0
        else ""
    )
    if any(word in window for word in ("değerleri", "arasında", "sıcaklıkları", "pH değerleri")):
        return "range_context"

    # 4. Unit outside the deterministic table.
    if normalize_unit(unit) is None:
        return "unknown_unit"

    return "other"


def taxonomy(misses: list[tuple[dict, str]]) -> dict[str, int]:
    """Count failure categories for (gold, page_text) pairs."""
    counts: dict[str, int] = {}
    for gold, text in misses:
        category = classify_failure(gold, text)
        counts[category] = counts.get(category, 0) + 1
    return counts
