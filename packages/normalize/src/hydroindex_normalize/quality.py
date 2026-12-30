"""Deterministic quality gates for extracted measurement rows.

The gates reject incompatible property/unit pairs and classify questionable
years without changing source evidence. Unknown properties remain unvalidated
so new scientific quantities are not silently discarded.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime

CLASSIFIER_VERSION = "measurement-quality-v1"

_PROJECTION_MARKERS = (
    "projeksiyon",
    "projection",
    "senaryo",
    "scenario",
    "rcp",
    "ssp",
    "ongoru",
    "tahmin",
    "forecast",
)


def classify_measurement_time(
    time_start: str | None,
    quote: str | None,
    *,
    time_end: str | None = None,
    measurement_kind: str | None = None,
    current_year: int | None = None,
) -> str:
    """Classify an extracted year as observation, reported projection, or invalid.

    A future year is a reported projection only when the source quote carries
    explicit projection/scenario wording. A future year without that evidence
    is invalid rather than an observation.

    Args:
        time_start: Extracted start year.
        time_end: Optional extracted end year.
        measurement_kind: Persisted source-data kind, when available.
        quote: Verbatim source quote used as projection evidence.
        current_year: Upper observed year; defaults to the current UTC year.

    Returns:
        ``observation``, ``reported_projection`` or ``invalid_time``.
    """
    from hydroindex_core.tr_fold import tr_fold

    if not time_start:
        if time_end or measurement_kind == "reported_projection":
            return "invalid_time"
        return "observation"
    start_match = re.fullmatch(r"\s*(\d{4})\s*", str(time_start))
    end_match = re.fullmatch(r"\s*(\d{4})\s*", str(time_end)) if time_end else None
    if start_match is None or (time_end and end_match is None):
        return "invalid_time"
    start_year = int(start_match.group(1))
    end_year = int(end_match.group(1)) if end_match else start_year
    if start_year < 1900 or end_year < start_year:
        return "invalid_time"
    if measurement_kind == "reported_projection":
        return "reported_projection"
    upper_year = current_year if current_year is not None else datetime.now(UTC).year
    if end_year <= upper_year:
        return "observation"
    folded_quote = tr_fold(quote or "")
    if any(marker in folded_quote for marker in _PROJECTION_MARKERS):
        return "reported_projection"
    return "invalid_time"


PROPERTY_UNITS: dict[str, frozenset[str]] = {
    "area": frozenset({"m²"}),
    "volume": frozenset({"m³"}),
    "temperature": frozenset({"°C"}),
    "conductivity": frozenset({"mS/cm"}),
    "pressure": frozenset({"Pa"}),
    "flow": frozenset({"m³/s"}),
    "density": frozenset({"kg/m³"}),
    "depth": frozenset({"m"}),
    "length": frozenset({"m"}),
    "ph": frozenset({"", "1", "dimensionless"}),
    "turbidity": frozenset({"NTU"}),
    "alkalinity": frozenset({"meq/L"}),
    "salinity": frozenset({"‰", "mS/cm"}),
    "hardness": frozenset({"oF"}),
    "precipitation": frozenset({"mm/yıl"}),
    "dissolved_oxygen": frozenset({"g/m³"}),
    "nitrogen": frozenset({"g/m³"}),
    "phosphorus": frozenset({"g/m³"}),
    "concentration": frozenset({"g/m³", "adet/100mL"}),
    "microbiology": frozenset({"adet/100mL"}),
    "mass_flow": frozenset({"t/y"}),
    "rate": frozenset({"mm/yıl"}),
}


def measurement_evidence_issues(row: Mapping[str, object]) -> tuple[str, ...]:
    """Return missing evidence-chain codes for a stored measurement row."""
    issues: list[str] = []
    if row.get("paper_id") is None:
        issues.append("missing_paper_id")
    try:
        page_no = int(row.get("page_no") or 0)
    except TypeError, ValueError:
        page_no = 0
    if page_no <= 0:
        issues.append("missing_page")
    if not str(row.get("quote_span") or "").strip():
        issues.append("missing_quote")
    if not str(row.get("extraction_method") or "").strip():
        issues.append("missing_method")
    return tuple(issues)


def measurement_quality_issues(
    row: Mapping[str, object], *, current_year: int | None = None
) -> tuple[str, ...]:
    """Return stable issue codes for one extracted measurement row.

    Args:
        row: Measurement fields produced by the extractor or read from SQLite.
        current_year: Upper bound for an observed calendar year. Defaults to the
            current UTC year; tests pass it explicitly for reproducibility.

    Returns:
        Tuple of issue codes. An empty tuple means the row passed the gates.
    """
    from hydroindex_core.tr_fold import tr_fold

    property_key = str(row.get("property_key") or "")
    raw_unit = row.get("unit_si")
    unit_si = "" if raw_unit is None else str(raw_unit)
    unit_raw = str(row.get("unit_raw") or "")
    issues: list[str] = []
    ambiguous_of = (
        unit_si == "oF" and tr_fold(unit_raw).strip() == "of" and unit_raw not in {"oF", "Fo"}
    )
    hardness_evidence = " ".join(
        str(row.get(field) or "") for field in ("quote_span", "unit_evidence_quote", "column_key")
    )
    has_hardness_context = any(
        marker in tr_fold(hardness_evidence) for marker in ("sertlik", "hardness")
    )
    if raw_unit is None:
        issues.append("unknown_unit")
    elif unit_si == "oF" and (
        property_key != "hardness" or (ambiguous_of and not has_hardness_context)
    ):
        issues.append("of_unit_without_hardness")
    elif not unit_si and property_key != "ph":
        issues.append("empty_unit")
    else:
        allowed = PROPERTY_UNITS.get(property_key)
        if allowed is not None and unit_si not in allowed:
            issues.append("property_unit_mismatch")
    time_kind = classify_measurement_time(
        str(row.get("time_start") or "") or None,
        str(row.get("quote_span") or "") or None,
        time_end=str(row.get("time_end") or "") or None,
        measurement_kind=str(row.get("measurement_kind") or "") or None,
        current_year=current_year,
    )
    if time_kind == "invalid_time":
        issues.append("invalid_time")
    return tuple(issues)
