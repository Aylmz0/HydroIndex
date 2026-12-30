"""Contract tests for bounded evidence selection."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from hydroindex_offline.selector import EvidenceRow, select_evidence

SNAPSHOT_HASH = "a" * 64


def _row(
    paper_id: int,
    measurement_id: int,
    *,
    page_no: int = 1,
    pdf_path: str | None = None,
    **changes: object,
) -> EvidenceRow:
    """Build a valid evidence row with optional overrides."""
    values = {
        "paper_id": paper_id,
        "page_no": page_no,
        "measurement_id": measurement_id,
        "quote_span": "12 mg/l ölçüldü",
        "extraction_method": "table-cell",
        "pdf_path": pdf_path or f"pdfs/{paper_id}.pdf",
        "license_ok": True,
    }
    values.update(changes)
    return EvidenceRow(**values)  # type: ignore[arg-type]


def test_selection_respects_pdf_and_measurement_limits_with_reasons() -> None:
    """Every row past a limit has an explicit reason and no silent drop."""
    rows = [
        _row(1, 10),
        _row(1, 10, page_no=2),
        _row(2, 11),
        _row(3, 12),
        _row(1, 14),
        _row(4, 15),
    ]
    result = select_evidence(
        iter(rows),
        max_pdfs=2,
        max_measurements=2,
        version="0.1.0",
        snapshot_hash=SNAPSHOT_HASH,
        license_ids=("cc-by",),
        display_allowed=True,
        download_allowed=True,
        redistribute_allowed=False,
    )
    data = result.manifest_input
    assert data.artifact_paths == ("pdfs/1.pdf", "pdfs/2.pdf")
    assert data.selected_paper_ids == (1, 2)
    assert data.selected_pages == ((1, 1), (1, 2), (2, 1))
    assert data.measurement_count == 2
    assert data.evidence_count == 3
    assert result.exclusions.total == 3
    assert result.exclusions.by_reason == (("measurement_limit", 1), ("pdf_limit", 2))
    assert data.excluded_total == 3
    assert data.excluded_by_reason == result.exclusions.by_reason
    assert [example.reason for example in result.exclusions.examples] == [
        "pdf_limit",
        "measurement_limit",
        "pdf_limit",
    ]


def test_invalid_license_and_pdf_rows_are_explicitly_rejected() -> None:
    """Rows without an evidence chain or licence permission never enter."""
    rows = [
        _row(1, 1, quote_span="   "),
        _row(2, 2, extraction_method=""),
        _row(3, 3, pdf_path="   "),
        _row(4, 4, license_ok=False),
        _row(5, 0),
        _row(6, 6),
    ]
    result = select_evidence(
        rows,
        max_pdfs=3,
        max_measurements=3,
        version="0.1.0",
        snapshot_hash=SNAPSHOT_HASH,
    )
    assert result.manifest_input.selected_paper_ids == (6,)
    assert result.exclusions.by_reason == (
        ("invalid_row", 3),
        ("license_blocked", 1),
        ("missing_pdf", 1),
    )
    assert result.exclusions.total == 5


def test_selection_is_deterministic_and_accepts_a_stream() -> None:
    """Repeated runs over the same stream yield identical inputs."""

    def rows() -> Iterator[EvidenceRow]:
        for paper_id in (3, 1, 2, 1):
            yield _row(paper_id, paper_id + 10)

    first = select_evidence(
        rows(), max_pdfs=2, max_measurements=2, version="0.1.0", snapshot_hash=SNAPSHOT_HASH
    )
    second = select_evidence(
        rows(), max_pdfs=2, max_measurements=2, version="0.1.0", snapshot_hash=SNAPSHOT_HASH
    )
    assert first == second
    assert first.manifest_input.selected_pages == ((1, 1), (3, 1))
    assert first.manifest_input.license_ids == ()


def test_exclusion_examples_are_bounded_for_large_streams() -> None:
    """A long stream keeps exact counters but only a capped example sample."""

    def rows() -> Iterator[EvidenceRow]:
        yield _row(1, 1)
        for index in range(2, 20002):
            yield _row(index, index)

    result = select_evidence(
        rows(),
        max_pdfs=1,
        max_measurements=1,
        version="0.1.0",
        snapshot_hash=SNAPSHOT_HASH,
        max_exclusion_examples=3,
    )
    assert result.exclusions.total == 20000
    assert len(result.exclusions.examples) == 3
    assert result.exclusions.by_reason == (("pdf_limit", 20000),)
    assert len(result.manifest_input.artifact_paths) == 1
    assert len(result.manifest_input.selected_pages) == 1


def test_invalid_limits_are_rejected() -> None:
    """Non-positive limits never produce a partially selected package."""
    with pytest.raises(ValueError, match="max_pdfs"):
        select_evidence(
            [], max_pdfs=0, max_measurements=1, version="1", snapshot_hash=SNAPSHOT_HASH
        )
    with pytest.raises(ValueError, match="max_measurements"):
        select_evidence(
            [], max_pdfs=1, max_measurements=-1, version="1", snapshot_hash=SNAPSHOT_HASH
        )
    with pytest.raises(ValueError, match="max_exclusion_examples"):
        select_evidence(
            [],
            max_pdfs=1,
            max_measurements=1,
            version="1",
            snapshot_hash=SNAPSHOT_HASH,
            max_exclusion_examples=0,
        )
