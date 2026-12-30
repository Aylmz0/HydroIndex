"""Pure offline importers for external ecology exports.

Each importer reads one JSON object per line and yields a validated record or
a quarantine row with reason codes. Rows are streamed: nothing accumulates
across iterations, no request is made and no live API is called. License,
attribution and evidence fields are supplied by the caller so a raw export
cannot silently bypass the registry gate.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass

from hydroindex_ecology.gates import (
    class_gate,
    context_gate,
    occurrence_gate,
    pressure_gate,
    threat_gate,
)
from hydroindex_ecology.model import (
    EcosystemServiceClass,
    EnvironmentalContext,
    OccurrenceEvidence,
    PressureRecord,
    ThreatAssessment,
)
from hydroindex_ecology.provenance import SourceRegistry

_LICENSE_ALIASES = {
    "cc0": "CC0-1.0",
    "cc0 1.0": "CC0-1.0",
    "cc by 4.0": "CC-BY-4.0",
    "cc-by-4.0": "CC-BY-4.0",
    "odbl": "ODbL-1.0",
    "cc by-nc 4.0": "CC-BY-NC-4.0",
    "cc-by-nc-4.0": "CC-BY-NC-4.0",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class QuarantineRow:
    """One rejected input row and the reason codes that rejected it."""

    row_number: int
    reason_codes: tuple[str, ...]
    raw_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportOutcome[T]:
    """Either a validated record or a quarantine row, never both."""

    record: T | None = None
    quarantine: QuarantineRow | None = None


def _decode_rows(
    lines: Iterable[str],
) -> Iterator[tuple[int, Mapping[str, object] | None, tuple[str, ...]]]:
    """Yield decoded JSON objects one at a time, with parse reason codes."""
    for number, line in enumerate(lines, start=1):
        if not isinstance(line, str) or not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            yield number, None, ("invalid_json",)
            continue
        if not isinstance(payload, dict):
            yield number, None, ("invalid_record",)
            continue
        yield number, payload, ()


def _first(payload: Mapping[str, object], *keys: str) -> object | None:
    """Return the first non-empty value for the given keys."""
    for key in keys:
        value = payload.get(key)
        if value is not None and value != "":
            return value
    return None


def _text(payload: Mapping[str, object], *keys: str) -> str:
    """Return a string for a scalar field, or an empty string when absent."""
    value = _first(payload, *keys)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def _float(payload: Mapping[str, object], *keys: str) -> float | None:
    """Return a finite float for a numeric field, or None when absent."""
    value = _first(payload, *keys)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _license(payload: Mapping[str, object], default: str) -> str:
    """Normalise a source license label; unknown labels stay visible."""
    raw = _text(payload, "license", "license_id")
    if not raw:
        return default
    return _LICENSE_ALIASES.get(raw.casefold(), raw)


def _occurrence_status(raw: str) -> str:
    """Map GBIF status labels to the closed present/absent vocabulary."""
    status = raw.strip().lower()
    return {"detected": "present", "observed": "present", "not_detected": "absent"}.get(
        status, status
    )


def _quarantine(
    number: int, codes: tuple[str, ...], payload: Mapping[str, object] | None
) -> ImportOutcome[object]:
    """Build a quarantine outcome with the first available source identifier."""
    raw_id = None
    if payload is not None:
        raw_id = (
            _text(
                payload,
                "key",
                "id",
                "occurrenceID",
                "assessment_id",
                "code",
                "context_id",
                "pressure_id",
            )
            or None
        )
    return ImportOutcome(
        quarantine=QuarantineRow(
            row_number=number,
            reason_codes=tuple(dict.fromkeys(codes)),
            raw_id=raw_id,
        )
    )


def parse_gbif_occurrences(
    lines: Iterable[str],
    *,
    source_id: str,
    attribution_text: str,
    license_id: str = "CC-BY-4.0",
    method: str = "gbif-occurrence-export-v1",
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[OccurrenceEvidence]]:
    """Parse GBIF-like occurrence JSON lines into gated evidence records.

    Args:
        lines: Iterable of JSON lines, consumed lazily.
        source_id: Registered source for the whole export.
        attribution_text: Attribution carried on every record.
        license_id: Fallback license when a row has no license label.
        method: Import method recorded on every record.
        registry: Optional source registry for the license gate.

    Yields:
        One validated occurrence or one quarantine row per non-blank input.
    """
    for number, payload, parse_codes in _decode_rows(lines):
        if payload is None:
            yield _quarantine(number, parse_codes, payload)
            continue
        record = OccurrenceEvidence(
            source_id=source_id,
            method=method,
            license_id=_license(payload, license_id),
            attribution_text=attribution_text,
            review_status="machine_checked",
            evidence_quote=(_text(payload, "occurrenceRemarks", "scientificName") or None),
            source_record_url=_text(payload, "references", "occurrenceID") or None,
            derived_from_ids=(),
            occurrence_id=_text(payload, "key", "occurrenceID", "id"),
            taxon_id=_text(payload, "taxonKey", "speciesKey", "scientificName"),
            basis_of_record=_text(payload, "basisOfRecord"),
            occurrence_status=_occurrence_status(_text(payload, "occurrenceStatus")),
            event_date=_text(payload, "eventDate") or None,
            latitude=_float(payload, "decimalLatitude", "latitude"),
            longitude=_float(payload, "decimalLongitude", "longitude"),
            geometry_wkt=_text(payload, "geometry_wkt") or None,
            coordinate_uncertainty_m=_float(payload, "coordinateUncertaintyInMeters"),
            water_body_id=_text(payload, "water_body_id") or None,
        )
        codes = parse_codes + occurrence_gate(record, registry=registry)
        if codes:
            yield _quarantine(number, codes, payload)
        else:
            yield ImportOutcome(record=record)


def parse_iucn_categories(
    lines: Iterable[str],
    *,
    source_id: str,
    attribution_text: str,
    license_id: str = "IUCN-CATEGORY-LABEL",
    method: str = "iucn-category-export-v1",
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[ThreatAssessment]]:
    """Parse IUCN-like category JSON lines into versioned assessments.

    Full category data is not redistributable under the default license; the
    gate keeps the label displayable and blocks download and redistribution.
    """
    for number, payload, parse_codes in _decode_rows(lines):
        if payload is None:
            yield _quarantine(number, parse_codes, payload)
            continue
        record = ThreatAssessment(
            source_id=source_id,
            method=method,
            license_id=_license(payload, license_id),
            attribution_text=attribution_text,
            review_status="machine_checked",
            evidence_quote=_text(payload, "quote", "rationale") or None,
            source_record_url=_text(payload, "url", "source_url") or None,
            assessment_id=_text(payload, "assessment_id", "id", "assessmentId"),
            assessment_version=_text(
                payload, "assessment_version", "version", "assessmentVersion", "year"
            ),
            taxon_id=_text(payload, "taxon_id", "taxonKey", "scientificName"),
            category=_text(payload, "category", "latest_category", "code").upper(),
            scope=_text(payload, "scope") or "global",
            assessment_year=_text(payload, "assessment_year", "year") or None,
            population_trend=_text(payload, "population_trend") or None,
        )
        codes = parse_codes + threat_gate(record, registry=registry)
        if codes:
            yield _quarantine(number, codes, payload)
        else:
            yield ImportOutcome(record=record)


def parse_cices_classes(
    lines: Iterable[str],
    *,
    source_id: str,
    attribution_text: str,
    license_id: str = "CC-BY-4.0",
    method: str = "cices-class-export-v1",
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[EcosystemServiceClass]]:
    """Parse CICES-like class rows; codes never become flows or values.

    The declared result type is ``EcosystemServiceClass``, so a class-only
    export cannot be mistaken for a measured service flow or a valuation.
    """
    for number, payload, parse_codes in _decode_rows(lines):
        if payload is None:
            yield _quarantine(number, parse_codes, payload)
            continue
        record = EcosystemServiceClass(
            source_id=source_id,
            method=method,
            license_id=_license(payload, license_id),
            attribution_text=attribution_text,
            review_status="machine_checked",
            evidence_quote=_text(payload, "definition") or None,
            source_record_url=_text(payload, "source_url", "url") or None,
            class_code=_text(payload, "code", "class_code"),
            label=_text(payload, "label", "name"),
            level=_text(payload, "level").lower(),
            version=_text(payload, "version"),
            definition=_text(payload, "definition") or None,
            vocabulary=_text(payload, "vocabulary") or "CICES",
        )
        codes = parse_codes + class_gate(record, registry=registry)
        if codes:
            yield _quarantine(number, codes, payload)
        else:
            yield ImportOutcome(record=record)


def parse_copernicus_context(
    lines: Iterable[str],
    *,
    source_id: str,
    attribution_text: str,
    license_id: str = "CC-BY-4.0",
    method: str = "copernicus-context-export-v1",
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[EnvironmentalContext]]:
    """Parse Copernicus-like environmental context rows with model uncertainty.

    A row that carries a taxon inference is quarantined: environmental
    context does not identify species.
    """
    for number, payload, parse_codes in _decode_rows(lines):
        if payload is None:
            yield _quarantine(number, parse_codes, payload)
            continue
        record = EnvironmentalContext(
            source_id=source_id,
            method=method,
            license_id=_license(payload, license_id),
            attribution_text=attribution_text,
            review_status="machine_checked",
            evidence_quote=_text(payload, "quote") or None,
            source_record_url=_text(payload, "source_url", "url") or None,
            context_id=_text(payload, "context_id", "id"),
            water_body_id=_text(payload, "water_body_id"),
            indicator=_text(payload, "indicator", "variable"),
            value=_float(payload, "value"),
            unit=_text(payload, "unit"),
            observed_at=_text(payload, "observed_at", "date", "timestamp"),
            model_name=_text(payload, "model", "model_name"),
            uncertainty=_text(payload, "uncertainty"),
            taxon_inference=_text(payload, "taxon_inference") or None,
        )
        codes = parse_codes + context_gate(record, registry=registry)
        if codes:
            yield _quarantine(number, codes, payload)
        else:
            yield ImportOutcome(record=record)


def parse_pressure_rows(
    lines: Iterable[str],
    *,
    source_id: str,
    attribution_text: str,
    license_id: str = "CC-BY-4.0",
    method: str = "literature-pressure-export-v1",
    registry: SourceRegistry | None = None,
) -> Iterator[ImportOutcome[PressureRecord]]:
    """Parse pressure rows; every record needs a source and a verbatim quote."""
    for number, payload, parse_codes in _decode_rows(lines):
        if payload is None:
            yield _quarantine(number, parse_codes, payload)
            continue
        record = PressureRecord(
            source_id=source_id,
            method=method,
            license_id=_license(payload, license_id),
            attribution_text=attribution_text,
            review_status="machine_checked",
            evidence_quote=_text(payload, "quote", "evidence_quote") or None,
            source_record_url=_text(payload, "source_url", "url") or None,
            pressure_id=_text(payload, "pressure_id", "id"),
            pressure_type=_text(payload, "pressure_type", "type").lower(),
            water_body_id=_text(payload, "water_body_id") or None,
            observed_at=_text(payload, "observed_at", "date") or None,
            severity=_text(payload, "severity") or None,
        )
        codes = parse_codes + pressure_gate(record, registry=registry)
        if codes:
            yield _quarantine(number, codes, payload)
        else:
            yield ImportOutcome(record=record)
