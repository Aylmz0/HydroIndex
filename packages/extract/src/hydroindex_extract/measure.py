"""Deterministic measurement extraction, layer A (Phase 3).

Pattern: number + unit from the unit table, with Turkish number parsing
(dotted thousands), ± uncertainty, property keywords from a lookbehind
window, and table-caption attribution. Classification is structural:
pipe blocks WITH a separator row (|---|---|) are real tables (captioned
or not — 328 of 331 captionless blocks on live data carry separators);
pipe blocks without one are liteparse prose hallucinations and are
excluded (3 blocks on live data).

Sentence/cell-level spans, depth/time inference, and merged-cell tables
are later work; rows carry page-level spans and NULL time/depth.
"""

from __future__ import annotations

import re
from statistics import median

from hydroindex_core.numbers import parse_tr_number
from hydroindex_core.tr_fold import tr_fold

EXTRACTOR_VERSION = "measure-v1"
EXTRACTION_METHOD = "pattern-v1"
OCR_METHOD = "ocr-pattern-v1"
LAYOUT_STANDARD_METHOD = "layout-standard-v1"

# Native-layout fallback for regulatory-limit rows. Same liteparse engine,
# no OCR: a bold authority paragraph below a table inherits the unit of the
# native column whose x centre is closest to each numeric WordBox.
_LAYOUT_AUTHORITY = re.compile(r"^(?:WHO|TS[- ]?\d{3}|TS EN|EPA|USEPA|ISO)\b", re.IGNORECASE)
_LAYOUT_X_TOLERANCE = 3.0
_LAYOUT_Y_GAP = 20.0
_LAYOUT_RANGE = re.compile(r"^([+-]?\d+(?:[.,]\d+)?)\s*[-–—]\s*([+-]?\d+(?:[.,]\d+)?)$")
_LAYOUT_NUMBER = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
_LAYOUT_LOWER = re.compile(r"^([+-]?\d+(?:[.,]\d+)?)\s*[-–—]$")

# OCR can recover the value but not the permil glyph. These patterns require
# salinity wording or the characteristic "value | 1000..." layout; they are
# never used on the ordinary text-layer path.
_OCR_SALINITY_PATTERNS = (
    re.compile(r"(?P<value>\d+(?:[.,]\d+)?)(?:\s*\|\s*|\s+)1000\s*1?\b", re.IGNORECASE),
    re.compile(r"tuz\s+miktarı\s+(?P<value>\d+(?:[.,]\d+)?)[.,]1000\b", re.IGNORECASE),
)

# Lookbehind window (chars) for property keywords.
_KEYWORD_WINDOW = 80

# Caption ("Tablo 3", "Table 2", "Çizelge 1") search radius in blocks.
_CAPTION_RADIUS = 2

# Confidence: property keyword present or not.
_CONF_WITH_PROP = 0.9
_CONF_BARE = 0.7

_CAPTION = re.compile(r"\b(tablo|table|çizelge)\s*(\d+)", re.IGNORECASE)

# A markdown separator row (|---|---|): structural proof of a table.
_SEPARATOR = re.compile(r"^\s*\|?[\s:\-|]+\|?\s*$")


def _has_separator(block: str) -> bool:
    """True when any line is a pipe separator row (not mere dashes)."""
    return any(
        _SEPARATOR.match(line) and "|" in line and len(line.strip()) > 3
        for line in block.splitlines()
    )


def _unit_pattern() -> re.Pattern:
    """Alternation over known units, longest first (km² before m²)."""
    from hydroindex_normalize.units import UNIT_TABLE

    keys = sorted(UNIT_TABLE, key=len, reverse=True)
    return re.compile("|".join(re.escape(k) for k in keys))


_UNIT = _unit_pattern()

# Number: thousands-dotted groups or plain digits, optional decimal comma.
# Thousands-dotted groups first, then dot decimals ("121.2 km2"), then
# plain integers. Without the dot-decimal branch, "121.2 km2" matched only
# the trailing "2" and produced a bogus 2 km measurement.
_NUMBER = (
    r"[+-]?(?:[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?"
    r"|\d{1,3}(?:\.\d{3})+|\d{1,3}(?:\s\d{3})+"
    r"|\d+(?:\.\d+)?|\d+)(?:,\d+)?"
)


def _parse_number(raw: str) -> float | None:
    """Parse a matched number with Turkish thousand/decimal conventions."""
    text = (raw or "").replace(" ", "")
    if re.fullmatch(r"[+-]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?", text):
        text = text.replace(",", "")
    return parse_tr_number(text)


# Unit tokens include ASCII exponent digits (km2, m3) and the geochemistry
# spelling "mg kg-1". The compound alternative must precede the generic one.
_UNIT_TOKEN = (
    r"(?:[lg]\s*/\s*kişi\.gün|adet\s*/\s*100\s*ml|mg\s*(?:kg|lt)\s*[-–]?\s*1"
    r"|meq\s*lt\s*[-–]?\s*1|milyon\s*(?:m[33²]|ha)"
    r"|[a-zA-ZçğıöşüÇĞİÖŞÜµμ°²³][a-zA-ZçğıöşüÇĞİÖŞÜµμ°²³23]*"
    r"(?:\s*/\s*[a-zA-ZçğıöşüÇĞİÖŞÜµμ°²³23]+)*)"
)

# Range: "5-10 mg/L", "5–10 mg/L", "5 ile 10 mg/L", "5 and/to 10 mg/L".
# Stored as midpoint ± half-range (min/max reconstructable, never averaged away).
_RANGE = re.compile(
    rf"(?P<lo>{_NUMBER})\s*(?:[-–—]|(?<!\w)(?:ile|ila|and|to)(?!\w))\s*(?P<hi>{_NUMBER})\s*"
    rf"(?P<unit>{_UNIT_TOKEN})?",
    re.IGNORECASE,
)

# A unitless range after a known property word inherits that property's
# canonical unit ("pH değerleri 7.00-7.80" -> pH).
_CONTEXT_UNITS: dict[str, str] = {
    "ph": "ph",
    "sicaklik": "°c",
    "derinlik": "m",
    "kondaktivite": "µs/cm",
    "alkalinite": "meq/lt",
    "yagis": "mm/yil",
    "tuzluluk": "promil",
}


def _context_unit(folded_before: str) -> str | None:
    """Return a canonical unit implied by a nearby property keyword."""
    for keyword, unit in _CONTEXT_UNITS.items():
        position = folded_before.rfind(keyword)
        if position >= 0 and position >= len(folded_before) - 120:
            return unit
    return None


# Markdown links/images and bare URLs pollute matches (URL-encoded
# fragments like "%20" yield phantom numbers). Scan cleaned text.
_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")


def _clean_markdown(page_markdown: str) -> str:
    """Drop link targets and bare URLs, keep link text."""
    text = _LINK.sub(r"\1", page_markdown or "")
    return _URL.sub("", text)


# Calendar years worth attributing (outside: typos and page numbers).
_YEAR = re.compile(r"\b(19\d{2}|20\d{2}|21\d{2})\b")
_YEAR_WINDOW = 100
_UNC = rf"(?:\s*(?P<unc>[±]|\+/-)\s*(?P<uncval>{_NUMBER}))?"
# A bare number ± uncertainty with no unit of its own. The trailing guard
# stops a partial match such as "3,07 ± 0" when the uncertainty is "0,7".
_BARE_UNC = re.compile(rf"(?P<value>{_NUMBER})\s*±\s*(?P<unc>{_NUMBER})(?![\d,])")
# A range split across two pipe lines: "210-" at a line's end, "580 µS/cm"
# at the next line's start. Endpoints are captured; the quote is the raw
# slice between them, never a synthetic join of the two cells.
_BRIDGE_LO = re.compile(rf"(?P<lo>{_NUMBER})-[ \t]*\|[^\n]*$", re.MULTILINE)
_BRIDGE_HI = re.compile(rf"\|\s*(?P<hi>{_NUMBER})\s*(?P<unit>{_UNIT_TOKEN})", re.IGNORECASE)
_MEASURE = re.compile(
    rf"(?P<value>{_NUMBER}){_UNC}\s*(?P<unit>{_UNIT_TOKEN})"
    rf"(?:\s*(?P<unc2>[±]|\+/-)\s*(?P<uncval2>{_NUMBER}))?",
    re.IGNORECASE,
)


def _segments(page_markdown: str) -> list[tuple[str, str, str | None]]:
    """Split page markdown to (kind, text, table_ref) blocks.

    Kinds: "prose" (scanned), "table" (pipe block with separator row;
    table_ref set when a caption is found in the block or the two
    previous ones), "junk" (captionless pipe block without a separator
    row — prose hallucination, excluded).

    Args:
        page_markdown: One page of liteparse markdown.

    Returns:
        List of (kind, text, table_ref) tuples in page order.
    """
    blocks = [b for b in re.split(r"\n\s*\n", page_markdown or "") if b.strip()]
    out: list[tuple[str, str, str | None]] = []
    captions: list[str | None] = []
    for block in blocks:
        match = _CAPTION.search(block)
        captions.append(f"Tablo {match.group(2)}" if match else None)
        if "|" not in block:
            out.append(("prose", block, None))
            continue
        window = captions[max(0, len(captions) - 1 - _CAPTION_RADIUS) :]
        ref = next((c for c in window if c), None)
        if ref is not None or _has_separator(block):
            out.append(("table", block, ref))
        else:
            out.append(("junk", block, None))
    return out


def _property_key(folded_before: str, group: str) -> tuple[str, float]:
    """Property from the nearest keyword in the window, else unit group."""
    from hydroindex_normalize.units import PROPERTY_KEYWORDS

    tail = folded_before[-_KEYWORD_WINDOW:]
    best: tuple[str, int] | None = None
    for keyword, prop in PROPERTY_KEYWORDS.items():
        matches = list(re.finditer(rf"(?<!\w){re.escape(keyword)}", tail))
        if not matches:
            continue
        pos = matches[-1].start()
        if best is None or pos > best[1]:
            best = (prop, pos)
    if best is not None:
        return best[0], _CONF_WITH_PROP
    return group, _CONF_BARE


def _has_hardness_context(folded_before: str) -> bool:
    """Accept ambiguous oF/Fo tokens only beside an explicit hardness word."""
    tail = folded_before[-_KEYWORD_WINDOW:]
    return "sertlik" in tail or "hardness" in tail


def _cells(row: str) -> list[str]:
    """Split a pipe-table row to stripped cells (outer pipes dropped)."""
    parts = row.strip().strip("|").split("|")
    return [c.strip() for c in parts]


def _header_unit(cell: str) -> tuple[str, str, float] | None:
    """Find a unit inside a header cell such as 'Ç.O. (mg/L O2)'.

    Args:
        cell: Raw table header cell text.

    Returns:
        Tuple from ``normalize_unit`` or None when no known unit appears.
    """
    from hydroindex_normalize.units import normalize_unit

    folded = tr_fold(cell or "")
    for match in _UNIT.finditer(folded):
        # Accept a unit at the start, or inside parentheses: "T (°C)".
        # It must not be merely a letter inside a longer word
        # ("parametre" is not "Pa", "derinlik" is not "l").
        end = match.end()
        if end < len(folded) and re.match(r"[a-zA-Zçğıöşü]", folded[end]):
            continue
        if match.start() != 0 and folded[match.start() - 1] not in "( ":
            continue
        # A unit after space in a cell that already contains a number is a
        # value cell ("0.26 ila 0.53 m"), not a header. "µS20°C" keeps its
        # unit because the symbol is attached to the digit, not spaced.
        if (
            match.start() > 0
            and folded[match.start() - 1] == " "
            and re.search(r"\d", folded[: match.start()])
        ):
            continue
        return normalize_unit(match.group(0))
    return None


def _unit_only_cell(cell: str) -> tuple[str, str, float] | None:
    """Return the unit when a cell contains only a unit (and optional note)."""
    from hydroindex_normalize.units import normalize_unit

    folded = tr_fold(cell or "").strip()
    match = _UNIT.search(folded)
    if not match or match.start() != 0:
        return None
    rest = folded[match.end() :].strip()
    if rest and not (rest.startswith("(") and rest.endswith(")")):
        return None
    return normalize_unit(match.group(0))


def _parse_number_for_unit(raw: str, unit_si: str | None) -> float | None:
    """Parse a number with unit-specific decimal disambiguation.

    Turkish dot is normally a thousands separator, but slope/rate values in
    mm/yıl are written with an English-style dot ("2.271 mm/yıl").
    """
    if unit_si == "mm/yıl" and re.fullmatch(r"\d\.\d{3}", raw or ""):
        return float(raw)
    return _parse_number(raw)


def _number_in_cell(cell: str) -> float | None:
    """Parse the primary number of a label+value table cell.

    Parenthetical notes are excluded: "(Tablo 3)" and "(%59)" are not the
    cell's measurement, and their values are handled separately when they
    do carry a unit.
    """
    primary = re.sub(r"\([^)]*\)", " ", cell or "")
    matches = re.findall(_NUMBER, primary)
    return _parse_number(matches[-1]) if matches else None


def _table_row(
    value: float,
    unit_raw: str,
    unit_info: tuple[str, str, float],
    header_text: str,
    table_ref: str,
    page_no: int,
    quote: str,
) -> dict:
    """Build one measurement row from a typed table cell."""
    group, unit_si, factor = unit_info
    prop, _ = _property_key(header_text, group)
    return {
        "property_key": prop,
        "value": value,
        "unit_raw": unit_raw,
        "unit_si": unit_si,
        "value_si": value * factor,
        "uncertainty": None,
        "page_no": page_no,
        "table_ref": table_ref,
        "figure_ref": None,
        "quote_span": quote,
        "extraction_method": EXTRACTION_METHOD,
        "confidence": 0.75,
        "extractor_version": EXTRACTOR_VERSION,
        "time_start": None,
        "time_end": None,
        "time_precision": None,
    }


def _infer_ph_column(header: list[str], page_context: str) -> int | None:
    """Identify an empty header column typed as pH by its table neighbours.

    A physico-chemical water table can lose its pH glyph in PDF text,
    leaving an empty header cell between conductivity and concentration
    columns. The surrounding prose still names pH. Only that precise
    layout qualifies: an empty column on its own is never typed as pH.

    Args:
        header: Table header cells.
        page_context: Cleaned page markdown containing the table.

    Returns:
        Column index, or None when the layout does not qualify.
    """
    if "ph" not in tr_fold(page_context or ""):
        return None
    units = {(info[1] if info else None) for info in (_header_unit(cell) for cell in header)}
    if not {"mS/cm", "g/m³"}.issubset(units):
        return None
    for index, cell in enumerate(header):
        if cell.strip():
            continue
        if index == 0 or index + 1 >= len(header):
            continue
        if _header_unit(header[index - 1]) and _header_unit(header[index + 1]):
            return index
    return None


def _label_table_unit(block: str) -> str | None:
    """Unit named by the first row label of a two-column label table.

    A label-only table ("| pH |  |") gives the unit for the first bare
    value in the prose block that follows it. Only pH is recognised: the
    broader property map would type every nearby unitless number.

    Args:
        block: Previous pipe-table block.

    Returns:
        Raw unit string, or None when the layout does not qualify.
    """
    lines = [line for line in (block or "").splitlines() if "|" in line]
    if len(lines) < 2:
        return None
    if len(_cells(lines[0])) != 2:
        return None
    for line in lines[1:]:
        row = _cells(line)
        if len(row) != 2 or all(set(cell) <= set("-: ") for cell in row):
            continue
        label = tr_fold(row[0]).strip()
        return "ph" if label == "ph" and not row[1].strip() else None
    return None


def _label_table_bare_unc_rows(
    block: str, previous_block: str, table_ref: str | None, page_no: int
) -> list[dict]:
    """Bare uncertainty value typed by a preceding label table's first row."""
    from hydroindex_normalize.units import normalize_unit

    unit_raw = _label_table_unit(previous_block)
    if unit_raw is None:
        return []
    match = _BARE_UNC.search(block or "")
    if match is None or match.start() > 120:
        return []
    unit = normalize_unit(unit_raw)
    value = _parse_number(match.group("value"))
    unc = _parse_number(match.group("unc"))
    if unit is None or value is None or unc is None:
        return []
    group, unit_si, factor = unit
    start = max(0, match.start() - 60)
    end = min(len(block), match.end() + 60)
    return [
        {
            "property_key": group,
            "value": value,
            "unit_raw": unit_raw,
            "unit_si": unit_si,
            "value_si": value * factor,
            "uncertainty": unc,
            "page_no": page_no,
            "table_ref": table_ref,
            "figure_ref": None,
            "quote_span": block[start:end].strip(),
            "extraction_method": EXTRACTION_METHOD,
            "confidence": 0.75,
            "extractor_version": EXTRACTOR_VERSION,
            "time_start": None,
            "time_end": None,
            "time_precision": None,
        }
    ]


def _bridge_range_rows(block: str, table_ref: str, page_no: int) -> list[dict]:
    """Range split across two pipe lines of the same table block.

    Only the first such pair is taken. The quote spans both endpoints in
    the raw block, so it is verbatim page text even though prose sits in
    between; no unit is inferred from column order.
    """
    from hydroindex_normalize.units import normalize_unit

    lower = _BRIDGE_LO.search(block or "")
    if lower is None:
        return []
    upper = _BRIDGE_HI.search(block, lower.end())
    if upper is None:
        return []
    unit = normalize_unit(upper.group("unit"))
    if unit is None:
        return []
    lo_raw, hi_raw = lower.group("lo"), upper.group("hi")
    if any(_YEAR.fullmatch(token) for token in (lo_raw, hi_raw)):
        return []
    lo = _parse_number(lo_raw)
    hi = _parse_number(hi_raw)
    if lo is None or hi is None or hi <= lo:
        return []
    quote = block[lower.start() : upper.end()].strip()
    group, unit_si, factor = unit
    return [
        {
            "property_key": group,
            "value": (lo + hi) / 2,
            "unit_raw": upper.group("unit"),
            "unit_si": unit_si,
            "value_si": ((lo + hi) / 2) * factor,
            "uncertainty": (hi - lo) / 2,
            "page_no": page_no,
            "table_ref": table_ref,
            "figure_ref": None,
            "quote_span": quote,
            "extraction_method": EXTRACTION_METHOD,
            "confidence": 0.75,
            "extractor_version": EXTRACTOR_VERSION,
            "time_start": None,
            "time_end": None,
            "time_precision": None,
        }
    ]


def _header_range_rows(header: list[str], table_ref: str, page_no: int) -> list[dict]:
    """Ranges printed inside the selected header row of a pipe table.

    Prose glued into a table header can carry a real measurement range
    ("sıcaklıkları 9.40-14.00oC"). Only ranges with an explicit, known
    unit qualify; calendar-year spans are not measurements.

    Args:
        header: Selected header cells.
        table_ref: Caption label.
        page_no: 1-based page number.

    Returns:
        Measurement dicts, each quoting the verbatim range substring.
    """
    from hydroindex_normalize.units import normalize_unit

    rows: list[dict] = []
    for cell in header:
        for match in _RANGE.finditer(cell or ""):
            unit_raw = match.group("unit")
            if not unit_raw or _YEAR.search(match.group(0)):
                continue
            unit = normalize_unit(unit_raw)
            if unit is None:
                continue
            lo = _parse_number(match.group("lo"))
            hi = _parse_number(match.group("hi"))
            if lo is None or hi is None or hi < lo:
                continue
            group, unit_si, factor = unit
            folded = tr_fold(cell[: match.start()])
            prop, conf = _property_key(folded, group)
            rows.append(
                {
                    "property_key": prop,
                    "value": (lo + hi) / 2,
                    "unit_raw": unit_raw,
                    "unit_si": unit_si,
                    "value_si": ((lo + hi) / 2) * factor,
                    "uncertainty": (hi - lo) / 2,
                    "page_no": page_no,
                    "table_ref": table_ref,
                    "figure_ref": None,
                    "quote_span": match.group(0),
                    "extraction_method": EXTRACTION_METHOD,
                    "confidence": conf,
                    "extractor_version": EXTRACTOR_VERSION,
                    "time_start": None,
                    "time_end": None,
                    "time_precision": None,
                }
            )
    return rows


def _parenthetical_rows(cell: str, table_ref: str, page_no: int) -> list[dict]:
    """Secondary measurements carried by a cell's parenthetical note.

    A note such as "mg/L (~7 g/kişi.gün)" reports an independently
    meaningful value. Only parenthesised number-plus-unit pairs qualify;
    "(Tablo 3)" and "(%59)" carry no measurement and are skipped.

    Args:
        cell: Raw table cell text.
        table_ref: Caption label.
        page_no: 1-based page number.

    Returns:
        Measurement dicts for each qualifying parenthetical note.
    """
    from hydroindex_normalize.units import normalize_unit

    rows: list[dict] = []
    for inner in re.findall(r"\(([^)]*)\)", cell or ""):
        secondary = _MEASURE.search(inner)
        if not secondary:
            continue
        extra_value = _parse_number(secondary.group("value"))
        extra_unit = normalize_unit(secondary.group("unit"))
        if extra_value is None or extra_unit is None:
            continue
        rows.append(
            _table_row(
                extra_value,
                secondary.group("unit"),
                extra_unit,
                tr_fold(inner),
                table_ref,
                page_no,
                secondary.group(0),
            )
        )
    return rows


def _table_rows(block: str, table_ref: str, page_no: int, page_context: str = "") -> list[dict]:
    """Measurements from a captioned pipe table via header units.

    Header cells carrying a known unit (or a bare property word like
    "pH") type their column; bare numbers below inherit it. Separator
    rows (---) and non-numeric cells are skipped.

    Args:
        block: Table markdown block.
        table_ref: Caption label (e.g. "Tablo 3").
        page_no: 1-based page number.
        page_context: Cleaned page markdown, used only for the empty-pH
            column fallback.

    Returns:
        Measurement dicts (confidence 0.75: inferred unit).
    """

    from hydroindex_normalize.units import normalize_unit as _normalize_unit

    lines = [ln for ln in block.splitlines() if "|" in ln]
    if len(lines) < 2:
        return []
    # A caption-like pipe row may precede the real header. Pick the first
    # early row whose cells actually carry a unit.
    # Pick the early row with the most unit-bearing cells. A caption row
    # carries none; the real header carries several even when a unit
    # embeds a digit ("µS20°C"). Below two units, keep the first row —
    # that is the case where a later cell only names its neighbour's unit.
    header_index = 0
    best_count = 1
    for index, line in enumerate(lines[:4]):
        count = sum(1 for cell in _cells(line) if _header_unit(cell))
        if count > best_count:
            header_index = index
            best_count = count
    header = _cells(lines[header_index])
    lines = lines[header_index + 1 :]
    rows: list[dict] = _header_range_rows(header, table_ref, page_no)
    rows.extend(_bridge_range_rows(block, table_ref, page_no))
    col_unit: list = [_header_unit(cell) for cell in header]
    ph_column = _infer_ph_column(header, page_context)
    for line in lines:
        cells = _cells(line)
        if not cells or all(set(c) <= set("-: ") for c in cells):
            continue
        if len(cells) != len(header):
            continue  # ragged/rowspan row: column mapping would lie

        # A cell containing only a unit ("mg/L (~7 g/kişi.gün)") types the
        # numeric cell immediately to its left.
        row_units = list(col_unit)
        unit_cells: dict[int, tuple[str, str, float]] = {}
        for i, cell in enumerate(cells):
            if row_units[i] is None:
                found = _unit_only_cell(cell)
                if found:
                    unit_cells[i] = found
                    row_units[i] = found
        consumed: set[int] = set()
        for i, found in unit_cells.items():
            j = i - 1
            if j < 0 or j in consumed:
                continue
            value = _number_in_cell(cells[j])
            if value is None:
                continue
            consumed.add(j)
            rows.append(
                _table_row(value, cells[j], found, tr_fold(cells[j]), table_ref, page_no, cells[j])
            )
            # The note inside a unit-only cell is itself a measurement.
            rows.extend(_parenthetical_rows(cells[i], table_ref, page_no))

        # Header-typed cells are handled normally; unit-only cells and the
        # value cell they typed are skipped to avoid double counting.
        for i, cell in enumerate(cells):
            if i in unit_cells or i in consumed:
                continue
            range_hit = False
            for match in _RANGE.finditer(cell or ""):
                lo = _parse_number(match.group("lo"))
                hi = _parse_number(match.group("hi"))
                range_unit = (
                    _normalize_unit(match.group("unit")) if match.group("unit") else row_units[i]
                )
                if lo is None or hi is None or hi < lo or range_unit is None:
                    continue
                row = _table_row(
                    (lo + hi) / 2,
                    match.group("unit") or header[i],
                    range_unit,
                    tr_fold(header[i]),
                    table_ref,
                    page_no,
                    cell,
                )
                row["uncertainty"] = (hi - lo) / 2
                rows.append(row)
                range_hit = True
            if range_hit:
                continue
            value = _parse_number(cell)
            unit_info = row_units[i]
            if i == ph_column and unit_info is None and value is not None and 0 <= value <= 14:
                unit_info = _normalize_unit("ph")
            if value is None or unit_info is None:
                # A cell may carry both value and unit ("510 mg/L (...)").
                found = _MEASURE.search(cell or "")
                if found:
                    value = _parse_number(found.group("value"))
                    unit_info = _normalize_unit(found.group("unit")) if value is not None else None
            if value is None or unit_info is None:
                continue
            rows.append(
                _table_row(
                    value,
                    header[i] if row_units[i] else (found.group("unit") if found else header[i]),
                    unit_info,
                    tr_fold(header[i]),
                    table_ref,
                    page_no,
                    cell,
                )
            )
            # A parenthetical note may carry a second, independently
            # reportable value ("510 mg/L (100 g/kişi.gün)").
            rows.extend(_parenthetical_rows(cell, table_ref, page_no))
    return rows


def _attribute_time(block: str, start: int, end: int, value: float) -> tuple:
    """Attribute calendar years from the quote window (never guessed).

    Years strictly inside 1900-2160 near the match; the measured value
    itself is excluded. One year → start=end=that year; several →
    min/max span. Empty → all None.

    Args:
        block: Scanned text block.
        start: Match start offset.
        end: Match end offset.
        value: Parsed measurement value.

    Returns:
        (time_start, time_end, time_precision) with year strings or Nones.
    """
    window = block[max(0, start - _YEAR_WINDOW) : end + _YEAR_WINDOW]
    years = sorted(
        {int(y) for y in _YEAR.findall(window) if not (value.is_integer() and int(value) == int(y))}
    )
    if not years:
        return None, None, None
    return str(years[0]), str(years[-1]), "year"


def _range_rows(
    block: str, page_no: int, table_ref: str | None
) -> tuple[list[dict], list[tuple[int, int]]]:
    """Range measurements ("5-10 mg/L") as midpoint ± half-range.

    Args:
        block: Scanned prose text.
        page_no: 1-based page number; range rows must carry the same
            evidence chain (paper_id + page_no + quote_span) as prose rows.
        table_ref: Caption label or None.

    Returns:
        Tuple of (rows, consumed spans) so the prose pass skips them.
    """
    from hydroindex_normalize.units import normalize_unit

    rows: list[dict] = []
    spans: list[tuple[int, int]] = []
    for match in _RANGE.finditer(block):
        folded_before = tr_fold(block[: match.start()])
        unit_raw = match.group("unit")
        if (
            unit_raw
            and tr_fold(unit_raw) in {"of", "fo"}
            and not _has_hardness_context(folded_before)
        ):
            continue
        unit = normalize_unit(unit_raw) if unit_raw else None
        if unit is None:
            inferred = _context_unit(folded_before)
            if inferred:
                unit = normalize_unit(inferred)
                unit_raw = inferred
        if unit is None:
            continue
        lo = _parse_number(match.group("lo"))
        hi = _parse_number(match.group("hi"))
        if lo is None or hi is None or hi < lo:
            continue
        group, unit_si, factor = unit
        value = (lo + hi) / 2
        prop, conf = _property_key(folded_before, group)
        start = max(0, match.start() - 60)
        end = min(len(block), match.end() + 60)
        time_start, time_end, precision = _attribute_time(block, match.start(), match.end(), value)
        rows.append(
            {
                "property_key": prop,
                "value": value,
                "unit_raw": unit_raw or "",
                "unit_si": unit_si,
                "value_si": value * factor,
                "uncertainty": (hi - lo) / 2,
                "page_no": page_no,
                "table_ref": table_ref,
                "figure_ref": None,
                "quote_span": block[start:end].strip(),
                "extraction_method": EXTRACTION_METHOD,
                "confidence": conf,
                "extractor_version": EXTRACTOR_VERSION,
                "time_start": time_start,
                "time_end": time_end,
                "time_precision": precision,
            }
        )
        spans.append((match.start(), match.end()))
    return rows, spans


def _scan_prose(
    block: str,
    page_no: int,
    table_ref: str | None,
    taken: list,
    rows: list,
    normalize_unit,
) -> None:
    """Append prose number-plus-unit matches outside consumed spans."""
    for match in _MEASURE.finditer(block):
        if any(s < match.end() and match.start() < e for s, e in taken):
            continue
        folded_before = tr_fold(block[: match.start()])
        unit_raw = match.group("unit")
        if tr_fold(unit_raw) in {"of", "fo"} and not _has_hardness_context(folded_before):
            continue
        unit = normalize_unit(unit_raw)
        if unit is None:
            continue
        group, unit_si, factor = unit
        value = _parse_number_for_unit(match.group("value"), unit_si)
        if value is None:
            continue
        unc = match.group("uncval") or match.group("uncval2")
        uncertainty = _parse_number(unc) if unc else None
        prop, conf = _property_key(folded_before, group)
        start = max(0, match.start() - 60)
        end = min(len(block), match.end() + 60)
        time_start, time_end, precision = _attribute_time(block, match.start(), match.end(), value)
        rows.append(
            {
                "property_key": prop,
                "value": value,
                "unit_raw": match.group("unit"),
                "unit_si": unit_si,
                "value_si": value * factor,
                "uncertainty": uncertainty,
                "page_no": page_no,
                "table_ref": table_ref,
                "figure_ref": None,
                "quote_span": block[start:end].strip(),
                "extraction_method": EXTRACTION_METHOD,
                "confidence": conf,
                "extractor_version": EXTRACTOR_VERSION,
                "time_start": time_start,
                "time_end": time_end,
                "time_precision": precision,
            }
        )


def _layout_columns(table: dict, page_context: str) -> list[dict]:
    """Unit-bearing native table columns with median x centres."""
    from hydroindex_normalize.units import normalize_unit

    layout = table.get("layout") or {}
    header = layout.get("header") or []
    rows = layout.get("rows") or []
    if not header:
        return []
    header_text = [cell.get("text") or "" for cell in header]
    ph_index = _infer_ph_column(header_text, page_context)
    columns: list[dict] = []
    for index, cell in enumerate(header):
        centres: list[float] = []
        bbox = cell.get("bbox")
        if bbox:
            centres.append(bbox[0] + bbox[2] / 2)
        for row in rows[:3]:
            if index < len(row) and row[index].get("bbox"):
                cell_bbox = row[index]["bbox"]
                centres.append(cell_bbox[0] + cell_bbox[2] / 2)
        if not centres:
            continue
        unit = _header_unit(header_text[index])
        unit_raw = header_text[index]
        if unit is None:
            for row in rows[:3]:
                if index >= len(row):
                    continue
                candidate = row[index].get("text") or ""
                unit = _unit_only_cell(candidate) or _header_unit(candidate)
                if unit is not None:
                    unit_raw = candidate
                    break
        if unit is None and index == ph_index:
            unit = normalize_unit("ph")
            unit_raw = "pH"
        if unit is None:
            continue
        group, unit_si, factor = unit
        prop, _ = _property_key(tr_fold(header_text[index]), group)
        columns.append(
            {
                "index": index,
                "x": median(centres),
                "unit": unit,
                "unit_raw": unit_raw,
                "property_key": prop,
                "column_key": header_text[index] or unit_raw,
            }
        )
    return columns


def _layout_value(token: str) -> tuple[float, float | None, float | None] | None:
    """Parse a standard-limit token into display value and raw bounds."""
    match = _LAYOUT_RANGE.fullmatch(token)
    if match:
        lo = _parse_number(match.group(1))
        hi = _parse_number(match.group(2))
        if lo is None or hi is None or hi < lo:
            return None
        return (lo + hi) / 2, lo, hi
    match = _LAYOUT_LOWER.fullmatch(token)
    if match:
        lo = _parse_number(match.group(1))
        return (lo, lo, None) if lo is not None else None
    if _LAYOUT_NUMBER.fullmatch(token):
        value = _parse_number(token)
        return (value, value, value) if value is not None else None
    return None


def _nearest_layout_column(word_x: float, columns: list[dict]) -> dict | None:
    """Nearest unit column within tolerance, rejecting ambiguous ties."""
    ordered = sorted(columns, key=lambda column: abs(column["x"] - word_x))
    if not ordered or abs(ordered[0]["x"] - word_x) > _LAYOUT_X_TOLERANCE:
        return None
    if (
        len(ordered) > 1
        and abs(abs(ordered[0]["x"] - word_x) - abs(ordered[1]["x"] - word_x)) <= 0.5
    ):
        return None
    return ordered[0]


def _caption_before(page_markdown: str, quote: str) -> str:
    """Nearest table caption before a verbatim standard-row quote."""
    position = page_markdown.find(quote)
    if position < 0:
        return ""
    captions = list(_CAPTION.finditer(page_markdown[:position]))
    return f"Tablo {captions[-1].group(2)}" if captions else ""


def _standard_limit_rows(blocks: list[dict] | None, page_no: int, page_markdown: str) -> list[dict]:
    """Regulatory limits mapped from authority paragraphs to native columns.

    The quote is the complete authority paragraph. Unit and property come
    from the nearest preceding native table column, exactly as ordinary
    table cells inherit their header unit; x/y geometry is retained so the
    association is auditable. Ranges keep raw lower/upper bounds and are
    never labelled as physical uncertainty.
    """
    if not blocks:
        return []
    rows: list[dict] = []
    current_table: dict | None = None
    current_body: str | None = None
    previous_bbox: list | None = None
    for index, block in enumerate(blocks):
        text = block.get("text") or ""
        kind = block.get("kind")
        layout = block.get("layout") or {}
        bbox = layout.get("bbox")
        if kind == "table" and layout:
            current_table = block
            current_body = None
            previous_bbox = None
            continue
        if kind != "paragraph" or not bbox:
            current_body = None
            current_table = None
            previous_bbox = None
            continue
        authority = _LAYOUT_AUTHORITY.match(text)
        if authority is not None:
            current_body = authority.group(0).upper()
            current_table = next(
                (
                    previous
                    for previous in reversed(blocks[:index])
                    if previous.get("kind") == "table" and previous.get("layout")
                ),
                None,
            )
        elif (
            current_body is None
            or _layout_value(text.strip()) is None
            or (previous_bbox is not None and bbox[1] - previous_bbox[1] > 10.0)
        ):
            current_body = None
            current_table = None
            previous_bbox = None
            continue
        if current_table is None or current_body is None:
            previous_bbox = bbox
            continue
        table_bbox = (current_table.get("layout") or {}).get("bbox")
        if not table_bbox:
            current_body = None
            current_table = None
            previous_bbox = bbox
            continue
        gap = bbox[1] - (table_bbox[1] + table_bbox[3])
        if gap < -1.0 or gap > _LAYOUT_Y_GAP:
            current_body = None
            current_table = None
            previous_bbox = bbox
            continue
        columns = _layout_columns(current_table, page_markdown)
        if not columns:
            current_body = None
            current_table = None
            previous_bbox = bbox
            continue
        table_ref = _caption_before(page_markdown, text)
        standard_body = current_body
        for word in layout.get("words") or []:
            token = word.get("text") or ""
            if re.fullmatch(r"\(?(?:19|20)\d{2}\)?", token):
                continue
            parsed = _layout_value(token)
            if parsed is None:
                continue
            column = _nearest_layout_column(float(word["x"]), columns)
            if column is None:
                continue
            value, lower, upper = parsed
            group, unit_si, factor = column["unit"]
            rows.append(
                {
                    "measurement_kind": "regulatory_limit",
                    "standard_body": standard_body,
                    "property_key": column["property_key"],
                    "value": value,
                    "unit_raw": column["unit_raw"],
                    "unit_si": unit_si,
                    "value_si": value * factor,
                    "uncertainty": None,
                    "lower_bound": lower,
                    "upper_bound": upper,
                    "source_x": round(float(word["x"]), 3),
                    "column_key": column["column_key"],
                    "page_no": page_no,
                    "table_ref": table_ref,
                    "figure_ref": None,
                    "quote_span": text,
                    "extraction_method": LAYOUT_STANDARD_METHOD,
                    "confidence": 0.8,
                    "extractor_version": EXTRACTOR_VERSION,
                    "time_start": None,
                    "time_end": None,
                    "time_precision": None,
                }
            )
        previous_bbox = bbox
    return rows


def _ocr_salinity_rows(block: str, page_no: int) -> list[dict]:
    """Salinity values whose permil glyph was lost by OCR.

    The quote remains the exact OCR substring. A unit is inferred only from
    an explicit salinity phrase or the characteristic ``value | 1000``
    layout, never from a bare number.
    """
    from hydroindex_normalize.units import normalize_unit

    unit = normalize_unit("promil")
    if unit is None:
        return []
    group, unit_si, factor = unit
    page_context = tr_fold(block or "")
    if not any(word in page_context for word in ("tuzluluk", "tuz miktari", "salinity", "promil")):
        return []
    rows: list[dict] = []
    for pattern in _OCR_SALINITY_PATTERNS:
        for match in pattern.finditer(block or ""):
            value = _parse_number(match.group("value"))
            if value is None or not 0 < value <= 50:
                continue
            rows.append(
                {
                    "measurement_kind": "observation",
                    "property_key": group,
                    "value": value,
                    "unit_raw": "promil",
                    "unit_si": unit_si,
                    "value_si": value * factor,
                    "uncertainty": None,
                    "page_no": page_no,
                    "table_ref": None,
                    "figure_ref": None,
                    "quote_span": match.group(0),
                    "unit_evidence_quote": match.group(0),
                    "normalization_rule": "ocr-promil-v1",
                    "extraction_method": OCR_METHOD,
                    "confidence": 0.75,
                    "extractor_version": EXTRACTOR_VERSION,
                    "time_start": None,
                    "time_end": None,
                    "time_precision": None,
                }
            )
    return rows


def _block_id(quote: str, blocks: list[dict] | None) -> str | None:
    """Return the stable liteparse block id containing a quote, if known.

    Args:
        quote: Stored quote_span.
        blocks: Optional block dicts with ``id`` and ``text`` keys.

    Returns:
        Block id (``source:pN:bM``) or None when no block contains it.
    """
    if not blocks or not quote:
        return None
    compact_quote = "".join(ch for ch in tr_fold(quote) if ch.isalnum())
    if not compact_quote:
        return None
    for block in blocks:
        text = block.get("text") or ""
        compact_text = "".join(ch for ch in tr_fold(text) if ch.isalnum())
        if compact_quote in compact_text:
            return block.get("id")
    return None


def extract_measurements(
    page_markdown: str,
    page_no: int,
    blocks: list[dict] | None = None,
    *,
    source_method: str = EXTRACTION_METHOD,
    quarantine: list[dict] | None = None,
) -> list[dict]:
    """Extract measurement dicts from one page of markdown.

    Ranges match first (midpoint ± half-range); the prose pass skips
    their spans. Years near a match become time_start/time_end; absent
    years stay NULL.

    Args:
        page_markdown: liteparse markdown for the page.
        page_no: 1-based page number (stored, not parsed).
        blocks: Optional liteparse blocks for block-level evidence ids.
        source_method: Extraction provenance; OCR text uses
            ``ocr-pattern-v1`` and enables the narrow salinity fallback.
        quarantine: Optional list that receives rejected rows with their
            evidence, issue codes and classifier version.

    Returns:
        Measurement dicts with value, unit_raw, unit_si, value_si,
        uncertainty, property_key, table_ref, quote_span, time bounds,
        confidence, extraction_method, extractor_version, block_id.
    """
    from hydroindex_normalize.units import normalize_unit

    rows: list[dict] = []
    cleaned = _clean_markdown(page_markdown)
    previous_table = ""
    for kind, block, table_ref in _segments(cleaned):
        if kind == "junk":
            # Borderless pipe blocks are usually markdown hallucinations,
            # but a real range with an explicit unit is strong evidence.
            # Keep only ranges here; plain number matches stay excluded.
            range_rows, _ = _range_rows(block, page_no, table_ref or None)
            rows.extend(range_rows)
            previous_table = ""
            continue
        if kind == "table":
            rows.extend(_table_rows(block, table_ref or "", page_no, cleaned))
            previous_table = block
            continue
        rows.extend(_label_table_bare_unc_rows(block, previous_table, table_ref, page_no))
        range_rows, taken = _range_rows(block, page_no, table_ref)
        rows.extend(range_rows)
        _scan_prose(block, page_no, table_ref, taken, rows, normalize_unit)
        previous_table = ""
    if source_method == OCR_METHOD:
        # Native block geometry belongs to the text-layer artifact. Reusing
        # it here would relabel native regulatory rows as OCR evidence.
        rows.extend(_ocr_salinity_rows(cleaned, page_no))
    else:
        rows.extend(_standard_limit_rows(blocks, page_no, cleaned))
    from hydroindex_normalize.quality import (
        CLASSIFIER_VERSION,
        classify_measurement_time,
        measurement_quality_issues,
    )

    valid_rows: list[dict] = []
    for row in rows:
        if source_method == OCR_METHOD:
            row["extraction_method"] = OCR_METHOD
        if source_method == OCR_METHOD and "metreye" in tr_fold(row["quote_span"]):
            row["unit_evidence_quote"] = "metreye"
            row["normalization_rule"] = "metre-suffix-v1"
        row["block_id"] = _block_id(row["quote_span"], blocks)
        time_kind = classify_measurement_time(
            row.get("time_start"),
            row.get("quote_span"),
            time_end=row.get("time_end"),
            measurement_kind=row.get("measurement_kind"),
        )
        if time_kind == "reported_projection":
            row["measurement_kind"] = "reported_projection"
        issues = measurement_quality_issues(row)
        if issues:
            if quarantine is not None:
                rejected = dict(row)
                rejected["quality_issues"] = list(issues)
                rejected["classifier_version"] = CLASSIFIER_VERSION
                quarantine.append(rejected)
            continue
        valid_rows.append(row)
    return valid_rows
