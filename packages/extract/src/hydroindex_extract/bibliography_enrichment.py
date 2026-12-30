"""Deterministic DergiPark bibliography enrichment overlay with SHA-256 pinning.

The overlay fills bibliography fields that are genuinely absent from the
read-only HydroIndex database (year, volume, issue) using metadata fetched
from Crossref and DergiPark OAI-PMH. Every value carries its source URL, raw
evidence and retrieval timestamp. Journals that publish continuous issues
without a volume number require an explicit, evidence-backed allowlist entry
before a volume waiver can be applied.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ENRICHMENT_SCHEMA = "hydroindex-bibliography-enrichment-v1"
VOLUME_NOT_APPLICABLE = "volume_not_applicable"
ISSUE_NOT_APPLICABLE = "issue_not_applicable"
ALLOWED_FIELD_NAMES = frozenset({"year", "volume", "issue"})
ALLOWED_SOURCES = frozenset({"crossref", "dergipark_oai", "dergipark_article"})
OVERLAY_FILENAME = "dergipark-bibliography-enrichment.json"
DEFAULT_OVERLAY_PATH = Path(__file__).resolve().parents[2] / "data" / OVERLAY_FILENAME
_RETRIEVED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_VERIFIED_AT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class BibliographyEnrichmentError(ValueError):
    """Raised when the enrichment overlay is missing, tampered, or invalid."""


@dataclass(frozen=True)
class EvidenceField:
    """One enriched field with its literal source evidence."""

    value: int | str
    source: str
    url: str
    retrieved_at: str
    raw: str


@dataclass(frozen=True)
class VolumeWaiver:
    """Explicit evidence-backed permission to omit a volume number."""

    journal_key: str
    status: str
    evidence_url: str
    justification: str


@dataclass(frozen=True)
class IssueWaiver:
    """Explicit evidence-backed permission to omit an issue number."""

    journal_key: str
    status: str
    evidence_url: str
    justification: str


@dataclass(frozen=True)
class EnrichmentRecord:
    """Validated enrichment record for one DergiPark article."""

    paper_id: int
    doi: str | None
    oai_identifier: str
    journal: str
    fields: dict[str, EvidenceField]
    volume_waiver: VolumeWaiver | None = None
    issue_waiver: IssueWaiver | None = None


@dataclass(frozen=True)
class WaiverJournal:
    """Verified journal-level allowlist entry for a not-applicable field."""

    key: str
    journal: str
    status: str
    justification: str
    evidence_urls: tuple[str, ...]
    verified_at: str


@dataclass(frozen=True)
class BibliographyEnrichment:
    """Loaded, SHA-verified bibliography enrichment overlay."""

    path: Path
    sha256: str
    generated_at: str
    records: dict[int, EnrichmentRecord]
    volumeless_journals: dict[str, WaiverJournal] = field(default_factory=dict)
    issue_not_applicable_journals: dict[str, WaiverJournal] = field(default_factory=dict)

    def record_for(self, paper_id: int) -> EnrichmentRecord | None:
        """Return the validated record for a paper, or None when absent."""
        return self.records.get(paper_id)

    def apply(
        self,
        record: EnrichmentRecord,
        bibliography: dict[str, Any],
        *,
        article_doi: str | None,
        oai_identifier: str | None,
        journal: str | None,
        year: int | None,
    ) -> None:
        """Validate identity and mutate a bibliography with missing-only fields.

        Raises:
            BibliographyEnrichmentError: The overlay record no longer matches
                the article identity or conflicts with existing values.
        """
        validate_record_identity(
            record,
            article_doi=article_doi,
            oai_identifier=oai_identifier,
        )
        journal_name = _normalize_text(journal)
        existing = {
            "year": year,
            "volume": _normalize_text(bibliography.get("volume")),
            "issue": _normalize_text(bibliography.get("issue")),
        }
        applied, volume_waiver, issue_waiver = resolve_applied_fields(
            self,
            record,
            existing=existing,
            journal_name=journal_name,
        )
        if not applied and volume_waiver is None and issue_waiver is None:
            return
        for name, value in applied.items():
            bibliography[name] = value
        if applied:
            bibliography["enrichment_fields"] = sorted(applied)
        if volume_waiver is not None:
            bibliography["volume_waiver"] = volume_waiver
        if issue_waiver is not None:
            bibliography["issue_waiver"] = issue_waiver


def _normalize_text(value: object) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())


def _normalize_journal(value: object) -> str:
    return _normalize_text(value).casefold()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_sha256_file(path: Path) -> str:
    try:
        tokens = path.read_text(encoding="utf-8").split()
    except OSError as exc:
        raise BibliographyEnrichmentError(f"enrichment SHA-256 file unreadable: {path}") from exc
    if not tokens or not _SHA256_RE.fullmatch(tokens[0]):
        raise BibliographyEnrichmentError(f"enrichment SHA-256 file malformed: {path}")
    return tokens[0]


def _require_mapping(value: object, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise BibliographyEnrichmentError(f"{label} must be an object")
    return value


def _require_str(mapping: dict[str, Any], key: str, label: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise BibliographyEnrichmentError(f"{label}.{key} must be a non-empty string")
    return value.strip()


def _validate_retrieved_at(value: object, label: str) -> str:
    if not isinstance(value, str) or not _RETRIEVED_AT_RE.fullmatch(value):
        raise BibliographyEnrichmentError(
            f"{label} must be an ISO-8601 UTC timestamp (YYYY-MM-DDTHH:MM:SSZ)"
        )
    return value


def _validate_url(value: object, label: str) -> str:
    text = value.strip() if isinstance(value, str) else ""
    if not text.startswith("https://"):
        raise BibliographyEnrichmentError(f"{label} must be an https URL")
    return text


def _parse_field(name: str, payload: object, label: str) -> EvidenceField:
    if not isinstance(payload, dict):
        raise BibliographyEnrichmentError(f"{label} must be an object")
    raw_value = payload.get("value")
    if name == "year":
        if not isinstance(raw_value, int) or isinstance(raw_value, bool):
            raise BibliographyEnrichmentError(f"{label}.value must be an integer")
        if not 1800 <= raw_value <= 2100:
            raise BibliographyEnrichmentError(f"{label}.value outside plausible year range")
        value: int | str = raw_value
    else:
        if not isinstance(raw_value, str) or not raw_value.strip():
            raise BibliographyEnrichmentError(f"{label}.value must be a non-empty string")
        value = " ".join(raw_value.split())
        if value in {"0", "0.0"}:
            raise BibliographyEnrichmentError(f"{label}.value must not be a placeholder zero")
    source = payload.get("source")
    if source not in ALLOWED_SOURCES:
        raise BibliographyEnrichmentError(
            f"{label}.source must be one of {sorted(ALLOWED_SOURCES)}"
        )
    return EvidenceField(
        value=value,
        source=str(source),
        url=_validate_url(payload.get("url"), f"{label}.url"),
        retrieved_at=_validate_retrieved_at(payload.get("retrieved_at"), f"{label}.retrieved_at"),
        raw=_require_str(payload, "raw", label),
    )


def _parse_waiver_journals(
    payload: object,
    *,
    section: str,
    expected_status: str,
) -> dict[str, WaiverJournal]:
    journals = _require_mapping(payload, section)
    parsed: dict[str, WaiverJournal] = {}
    for key, raw_entry in journals.items():
        label = f"{section}[{key!r}]"
        entry = _require_mapping(raw_entry, label)
        journal = _require_str(entry, "journal", label)
        status = _require_str(entry, "status", label)
        if status != expected_status:
            raise BibliographyEnrichmentError(f"{label}.status must be {expected_status}")
        justification = _require_str(entry, "justification", label)
        verified_at = _require_str(entry, "verified_at", label)
        if not _VERIFIED_AT_RE.fullmatch(verified_at):
            raise BibliographyEnrichmentError(f"{label}.verified_at must be YYYY-MM-DD")
        raw_urls = entry.get("evidence_urls")
        if not isinstance(raw_urls, list) or not raw_urls:
            raise BibliographyEnrichmentError(f"{label}.evidence_urls must be a non-empty list")
        urls = tuple(
            _validate_url(url, f"{label}.evidence_urls[{index}]")
            for index, url in enumerate(raw_urls)
        )
        if not isinstance(key, str) or not key.strip():
            raise BibliographyEnrichmentError(f"{section} key must be a non-empty string")
        parsed[key.strip()] = WaiverJournal(
            key=key.strip(),
            journal=journal,
            status=status,
            justification=justification,
            evidence_urls=urls,
            verified_at=verified_at,
        )
    return parsed


def _parse_waiver(
    payload: object,
    *,
    journal: str,
    journals: dict[str, WaiverJournal],
    label: str,
    expected_status: str,
) -> VolumeWaiver | IssueWaiver:
    waiter = _require_mapping(payload, label)
    journal_key = _require_str(waiter, "journal_key", label)
    journal_entry = journals.get(journal_key)
    if journal_entry is None:
        raise BibliographyEnrichmentError(
            f"{label}.journal_key {journal_key!r} is not in the allowlist"
        )
    if _normalize_journal(journal_entry.journal) != _normalize_journal(journal):
        raise BibliographyEnrichmentError(
            f"{label} journal does not match allowlisted journal {journal_key!r}"
        )
    status = _require_str(waiter, "status", label)
    if status != expected_status:
        raise BibliographyEnrichmentError(f"{label}.status must be {expected_status}")
    evidence_url = _validate_url(waiter.get("evidence_url"), f"{label}.evidence_url")
    justification = _require_str(waiter, "justification", label)
    if expected_status == VOLUME_NOT_APPLICABLE:
        return VolumeWaiver(
            journal_key=journal_key,
            status=status,
            evidence_url=evidence_url,
            justification=justification,
        )
    return IssueWaiver(
        journal_key=journal_key,
        status=status,
        evidence_url=evidence_url,
        justification=justification,
    )


def _parse_record(
    paper_id_raw: object,
    payload: object,
    volume_journals: dict[str, WaiverJournal],
    issue_journals: dict[str, WaiverJournal],
) -> EnrichmentRecord:
    try:
        paper_id = int(str(paper_id_raw))
    except ValueError as exc:
        raise BibliographyEnrichmentError(
            f"records key must be an integer paper id: {paper_id_raw!r}"
        ) from exc
    if paper_id <= 0:
        raise BibliographyEnrichmentError(f"invalid paper id in records: {paper_id}")
    label = f"records[{paper_id}]"
    entry = _require_mapping(payload, label)
    journal = _require_str(entry, "journal", label)
    oai_identifier = _require_str(entry, "oai_identifier", label)
    if not re.match(r"^oai:dergipark\.org\.tr:(?:article|record)/.+", oai_identifier):
        raise BibliographyEnrichmentError(f"{label}.oai_identifier must be a DergiPark OAI id")
    raw_doi = entry.get("doi")
    if raw_doi is not None and (not isinstance(raw_doi, str) or not raw_doi.strip()):
        raise BibliographyEnrichmentError(f"{label}.doi must be a string or null")
    doi = raw_doi.strip() if isinstance(raw_doi, str) else None

    fields_payload = _require_mapping(entry.get("fields", {}), f"{label}.fields")
    unknown_fields = sorted(set(fields_payload) - ALLOWED_FIELD_NAMES)
    if unknown_fields:
        raise BibliographyEnrichmentError(f"{label}.fields has unknown keys: {unknown_fields}")
    fields = {
        name: _parse_field(name, fields_payload[name], f"{label}.fields.{name}")
        for name in sorted(fields_payload)
    }

    volume_waiver: VolumeWaiver | IssueWaiver | None = None
    if entry.get("volume_waiver") is not None:
        if "volume" in fields:
            raise BibliographyEnrichmentError(
                f"{label} cannot carry both a volume value and a volume waiver"
            )
        volume_waiver = _parse_waiver(
            entry["volume_waiver"],
            journal=journal,
            journals=volume_journals,
            label=f"{label}.volume_waiver",
            expected_status=VOLUME_NOT_APPLICABLE,
        )

    issue_waiver: IssueWaiver | None = None
    if entry.get("issue_waiver") is not None:
        if "issue" in fields:
            raise BibliographyEnrichmentError(
                f"{label} cannot carry both an issue value and an issue waiver"
            )
        if volume_waiver is not None:
            raise BibliographyEnrichmentError(f"{label} cannot waive both volume and issue numbers")
        issue_waiver = _parse_waiver(
            entry["issue_waiver"],
            journal=journal,
            journals=issue_journals,
            label=f"{label}.issue_waiver",
            expected_status=ISSUE_NOT_APPLICABLE,
        )

    if not fields and volume_waiver is None and issue_waiver is None:
        raise BibliographyEnrichmentError(f"{label} has neither fields nor a waiver")
    return EnrichmentRecord(
        paper_id=paper_id,
        doi=doi,
        oai_identifier=oai_identifier,
        journal=journal,
        fields=fields,
        volume_waiver=volume_waiver if isinstance(volume_waiver, VolumeWaiver) else None,
        issue_waiver=issue_waiver,
    )


def parse_enrichment_overlay(
    raw: bytes,
    *,
    expected_sha256: str,
    path: Path,
) -> BibliographyEnrichment:
    """Validate overlay bytes against a pinned SHA-256 and schema.

    Args:
        raw: Exact overlay file bytes.
        expected_sha256: Pinned lowercase hex SHA-256 from the sidecar file.
        path: Overlay path recorded for diagnostics.

    Returns:
        Loaded immutable enrichment overlay.

    Raises:
        BibliographyEnrichmentError: Hash or schema validation failed.
    """
    if not _SHA256_RE.fullmatch(expected_sha256):
        raise BibliographyEnrichmentError("expected overlay SHA-256 is malformed")
    actual_sha256 = _sha256_bytes(raw)
    if actual_sha256 != expected_sha256:
        raise BibliographyEnrichmentError(
            f"enrichment overlay SHA-256 mismatch: expected {expected_sha256}, got {actual_sha256}"
        )
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BibliographyEnrichmentError(f"enrichment overlay JSON invalid: {path}") from exc
    top = _require_mapping(payload, "overlay")
    if top.get("schema") != ENRICHMENT_SCHEMA:
        raise BibliographyEnrichmentError(f"unsupported enrichment schema: {top.get('schema')!r}")
    generated_at = _require_str(top, "generated_at", "overlay")
    _validate_retrieved_at(generated_at, "overlay.generated_at")
    volume_journals = _parse_waiver_journals(
        top.get("volumeless_journals", {}),
        section="volumeless_journals",
        expected_status=VOLUME_NOT_APPLICABLE,
    )
    issue_journals = _parse_waiver_journals(
        top.get("issue_not_applicable_journals", {}),
        section="issue_not_applicable_journals",
        expected_status=ISSUE_NOT_APPLICABLE,
    )
    raw_records = _require_mapping(top.get("records"), "records")
    records = {}
    for paper_id_raw, payload_record in sorted(raw_records.items(), key=lambda item: int(item[0])):
        record = _parse_record(paper_id_raw, payload_record, volume_journals, issue_journals)
        records[record.paper_id] = record
    return BibliographyEnrichment(
        path=path,
        sha256=actual_sha256,
        generated_at=generated_at,
        records=records,
        volumeless_journals=volume_journals,
        issue_not_applicable_journals=issue_journals,
    )


def load_bibliography_enrichment(
    overlay_path: Path | None = None,
    sha256_path: Path | None = None,
) -> BibliographyEnrichment:
    """Load and verify the committed enrichment overlay (fail closed).

    Args:
        overlay_path: Overlay JSON path; defaults to the packaged overlay.
        sha256_path: Sidecar SHA-256 path; defaults to ``<overlay>.sha256``.

    Returns:
        Verified enrichment overlay.

    Raises:
        BibliographyEnrichmentError: Any missing file, hash mismatch or
            schema violation.
    """
    path = overlay_path or DEFAULT_OVERLAY_PATH
    sidecar = sha256_path or path.with_name(path.name + ".sha256")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise BibliographyEnrichmentError(f"enrichment overlay unreadable: {path}") from exc
    expected = _parse_sha256_file(sidecar)
    return parse_enrichment_overlay(raw, expected_sha256=expected, path=path)


def validate_record_identity(
    record: EnrichmentRecord,
    *,
    article_doi: str | None,
    oai_identifier: str | None,
) -> None:
    """Verify an overlay record still identifies the article row.

    Args:
        record: Validated enrichment record.
        article_doi: DOI from the article row (may be empty).
        oai_identifier: OAI identifier from the article row.

    Raises:
        BibliographyEnrichmentError: DOI or OAI identifier does not match.
    """
    actual_doi = _normalize_text(article_doi).casefold()
    if record.doi is not None and actual_doi != record.doi.casefold():
        raise BibliographyEnrichmentError(
            f"enrichment record {record.paper_id} DOI mismatch: "
            f"expected {record.doi!r}, article has {article_doi!r}"
        )
    actual_oai = _normalize_text(oai_identifier)
    if actual_oai != record.oai_identifier:
        raise BibliographyEnrichmentError(
            f"enrichment record {record.paper_id} OAI identifier mismatch: "
            f"expected {record.oai_identifier!r}, article has {oai_identifier!r}"
        )


def resolve_applied_fields(
    enrichment: BibliographyEnrichment,
    record: EnrichmentRecord,
    *,
    existing: dict[str, int | str | None],
    journal_name: str,
) -> tuple[dict[str, int | str], dict[str, str] | None, dict[str, str] | None]:
    """Resolve missing-only field updates and optional field waivers.

    Args:
        enrichment: Loaded overlay for allowlist lookup.
        record: Validated paper record.
        existing: Current values keyed by ``year``, ``volume``, ``issue``.
        journal_name: Normalized journal name from the article row.

    Returns:
        Tuple of applied field values, optional volume waiver metadata, and
        optional issue waiver metadata.

    Raises:
        BibliographyEnrichmentError: Overlay values conflict with existing
            values or a waiver journal does not match the article.
    """
    applied: dict[str, int | str] = {}
    for name, field_value in record.fields.items():
        current = existing.get(name)
        if name == "year":
            current_normalized: str | None = str(current) if current is not None else None
            incoming = str(field_value.value)
        else:
            current_normalized = _normalize_text(current) or None
            incoming = _normalize_text(field_value.value)
        if current_normalized is not None and current_normalized != incoming:
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} {name} conflicts with existing value "
                f"{current_normalized!r} != {incoming!r}"
            )
        if current_normalized is None:
            applied[name] = field_value.value

    volume_metadata: dict[str, str] | None = None
    if record.volume_waiver is not None:
        waiver = record.volume_waiver
        allowed = enrichment.volumeless_journals.get(waiver.journal_key)
        if allowed is None:
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} waiver journal not allowlisted"
            )
        current_volume = _normalize_text(existing.get("volume"))
        if current_volume:
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} has volume waiver but article volume "
                f"{current_volume!r} is present"
            )
        if _normalize_journal(allowed.journal) != _normalize_journal(journal_name):
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} waiver journal {allowed.journal!r} "
                f"does not match article journal {journal_name!r}"
            )
        volume_metadata = {
            "journal_key": waiver.journal_key,
            "journal": allowed.journal,
            "status": waiver.status,
            "evidence_url": waiver.evidence_url,
            "justification": waiver.justification,
        }

    issue_metadata: dict[str, str] | None = None
    if record.issue_waiver is not None:
        issue_waiver = record.issue_waiver
        allowed_issue = enrichment.issue_not_applicable_journals.get(issue_waiver.journal_key)
        if allowed_issue is None:
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} issue waiver journal not allowlisted"
            )
        current_issue = _normalize_text(existing.get("issue"))
        if current_issue:
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} has issue waiver but article issue "
                f"{current_issue!r} is present"
            )
        if _normalize_journal(allowed_issue.journal) != _normalize_journal(journal_name):
            raise BibliographyEnrichmentError(
                f"enrichment record {record.paper_id} issue waiver journal "
                f"{allowed_issue.journal!r} does not match article journal {journal_name!r}"
            )
        issue_metadata = {
            "journal_key": issue_waiver.journal_key,
            "journal": allowed_issue.journal,
            "status": issue_waiver.status,
            "evidence_url": issue_waiver.evidence_url,
            "justification": issue_waiver.justification,
        }
    return applied, volume_metadata, issue_metadata


def current_utc_timestamp() -> str:
    """Return the current UTC timestamp in the overlay's fixed format."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
