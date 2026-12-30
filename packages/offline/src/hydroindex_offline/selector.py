"""Bounded selection of PDF-backed evidence rows for an offline package.

Rows are consumed as a stream. At most ``max_pdfs`` distinct PDFs and
``max_measurements`` distinct measurements are selected; every rejected row
gets a reason code. Only a bounded sample of exclusions is retained, while
complete counts by reason keep the truncation explicit rather than silent.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from hydroindex_offline.manifest import Exclusion, ExclusionSummary, ManifestInput

_INVALID = "invalid_row"
_LICENSE_BLOCKED = "license_blocked"
_PDF_LIMIT = "pdf_limit"
_MEASUREMENT_LIMIT = "measurement_limit"
_NO_PDF = "missing_pdf"
_DEFAULT_MAX_EXCLUSION_EXAMPLES = 100


@dataclass(frozen=True)
class EvidenceRow:
    """One page-level evidence row backed by a downloadable PDF.

    Attributes:
        paper_id: Identifier of the source paper.
        page_no: Page number carrying the evidence.
        measurement_id: Identifier of the measurement on that page.
        quote_span: Exact source quote; empty spans are rejected.
        extraction_method: Method that produced the measurement.
        pdf_path: Package-relative path of the source PDF artifact.
        license_ok: Whether the row may be bundled under its licence.
    """

    paper_id: int
    page_no: int
    measurement_id: int
    quote_span: str
    extraction_method: str
    pdf_path: str
    license_ok: bool = True


@dataclass(frozen=True)
class SelectionResult:
    """Selected manifest inputs plus the full exclusion accounting.

    Attributes:
        manifest_input: Inputs ready for ``build_manifest``.
        exclusions: Counts by reason and a bounded example sample.
    """

    manifest_input: ManifestInput
    exclusions: ExclusionSummary


def select_evidence(
    rows: Iterable[EvidenceRow],
    *,
    max_pdfs: int,
    max_measurements: int,
    version: str,
    snapshot_hash: str,
    license_ids: Iterable[str] = (),
    display_allowed: bool = False,
    download_allowed: bool = False,
    redistribute_allowed: bool = False,
    generated_at: str | None = None,
    max_exclusion_examples: int = _DEFAULT_MAX_EXCLUSION_EXAMPLES,
) -> SelectionResult:
    """Select bounded, evidence-backed rows and account for every rejection.

    Args:
        rows: Stream of evidence rows; each row is inspected once.
        max_pdfs: Maximum number of distinct PDF artifacts to bundle.
        max_measurements: Maximum number of distinct measurements to include.
        version: Offline package version.
        snapshot_hash: SHA-256 of the source snapshot.
        license_ids: Licence identifiers covering the package.
        display_allowed: Display permission flag.
        download_allowed: Download permission flag.
        redistribute_allowed: Redistribution permission flag.
        generated_at: Optional timestamp kept out of the manifest hash.
        max_exclusion_examples: Maximum number of retained exclusion rows.

    Returns:
        Selection result with deterministic, sorted manifest inputs.

    Raises:
        ValueError: If a limit or the example cap is not a positive integer.
    """
    if not _is_positive_int(max_pdfs) or not _is_positive_int(max_measurements):
        raise ValueError("max_pdfs and max_measurements must be positive integers")
    if not _is_positive_int(max_exclusion_examples):
        raise ValueError("max_exclusion_examples must be a positive integer")

    selected_pdfs: set[str] = set()
    selected_measurements: set[int] = set()
    selected_papers: set[int] = set()
    selected_pages: set[tuple[int, int]] = set()
    collector = _ExclusionCollector(max_exclusion_examples)
    evidence_count = 0

    for row in rows:
        if not _is_valid_row(row):
            collector.add(row, _INVALID)
            continue
        if not row.license_ok:
            collector.add(row, _LICENSE_BLOCKED)
            continue
        if not row.pdf_path.strip():
            collector.add(row, _NO_PDF)
            continue
        new_pdf = row.pdf_path not in selected_pdfs
        new_measurement = row.measurement_id not in selected_measurements
        if new_pdf and len(selected_pdfs) >= max_pdfs:
            collector.add(row, _PDF_LIMIT)
            continue
        if new_measurement and len(selected_measurements) >= max_measurements:
            collector.add(row, _MEASUREMENT_LIMIT)
            continue
        if new_pdf:
            selected_pdfs.add(row.pdf_path)
        if new_measurement:
            selected_measurements.add(row.measurement_id)
        selected_papers.add(row.paper_id)
        selected_pages.add((row.paper_id, row.page_no))
        evidence_count += 1

    exclusions = collector.summary()
    manifest_input = ManifestInput(
        version=version,
        snapshot_hash=snapshot_hash,
        selected_paper_ids=tuple(sorted(selected_papers)),
        selected_pages=tuple(sorted(selected_pages)),
        measurement_count=len(selected_measurements),
        evidence_count=evidence_count,
        license_ids=tuple(sorted({item for item in license_ids if isinstance(item, str) and item})),
        display_allowed=display_allowed,
        download_allowed=download_allowed,
        redistribute_allowed=redistribute_allowed,
        artifact_paths=tuple(sorted(selected_pdfs)),
        excluded_total=exclusions.total,
        excluded_by_reason=exclusions.by_reason,
        excluded_examples=exclusions.examples,
        generated_at=generated_at,
    )
    return SelectionResult(manifest_input=manifest_input, exclusions=exclusions)


class _ExclusionCollector:
    """Bounded collector for rejected rows with exact reason counters."""

    __slots__ = ("_counts", "_examples", "_limit", "_total")

    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._total = 0
        self._counts: dict[str, int] = {}
        self._examples: list[Exclusion] = []

    def add(self, row: EvidenceRow, reason: str) -> None:
        """Record one rejection without retaining an unbounded row list."""
        self._total += 1
        self._counts[reason] = self._counts.get(reason, 0) + 1
        if len(self._examples) < self._limit:
            self._examples.append(
                Exclusion(
                    paper_id=row.paper_id if _is_positive_int(row.paper_id) else 0,
                    page_no=row.page_no if _is_positive_int(row.page_no) else 0,
                    measurement_id=(
                        row.measurement_id if _is_positive_int(row.measurement_id) else 0
                    ),
                    reason=reason,
                )
            )

    def summary(self) -> ExclusionSummary:
        """Return a deterministic summary of all rejections."""
        return ExclusionSummary(
            total=self._total,
            by_reason=tuple(sorted(self._counts.items())),
            examples=tuple(self._examples),
        )


def _is_valid_row(row: object) -> bool:
    """Return whether a row carries the complete evidence chain."""
    if not isinstance(row, EvidenceRow):
        return False
    return (
        _is_positive_int(row.paper_id)
        and _is_positive_int(row.page_no)
        and _is_positive_int(row.measurement_id)
        and isinstance(row.quote_span, str)
        and bool(row.quote_span.strip())
        and isinstance(row.extraction_method, str)
        and bool(row.extraction_method.strip())
        and isinstance(row.pdf_path, str)
        and isinstance(row.license_ok, bool)
    )


def _is_positive_int(value: object) -> bool:
    """Return whether a value is a positive integer and not a boolean."""
    return isinstance(value, int) and not isinstance(value, bool) and value > 0
