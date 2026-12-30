"""In-memory content registry with a strict review and publish gate.

Records are immutable; transitions replace them. A record reaches ``published``
only after a named reviewer has checked it and every source and evidence field
is present. Exports contain published records only and are byte-stable.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime

from hydroindex_content.models import (
    ClaimCard,
    ContentRecord,
    GlossaryTerm,
    Lesson,
    MediaAsset,
    ReviewStatus,
    record_to_dict,
)

_ALLOWED_LICENSES = {"cc0": "CC0", "pd": "PD", "cc by": "CC BY"}


class ContentRegistryError(ValueError):
    """Base error for registry operations."""


class DuplicateContentIdError(ContentRegistryError):
    """Raised when a content id is registered twice."""


class UnsupportedMediaLicenseError(ContentRegistryError):
    """Raised for a media license outside CC0, PD and CC BY."""


class PublishGateError(ContentRegistryError):
    """Raised when a record cannot be reviewed or published.

    Attributes:
        content_id: Id of the rejected record.
        issues: Stable issue codes explaining the rejection.
    """

    def __init__(self, content_id: str, issues: tuple[str, ...]) -> None:
        """Store the rejected id and issue codes."""
        self.content_id = content_id
        self.issues = issues
        super().__init__(f"{content_id}: {', '.join(issues)}")


def canonical_media_license(license_name: str) -> str | None:
    """Return the canonical license id when it is allowed, else None."""
    return _ALLOWED_LICENSES.get(license_name.strip().casefold())


def evidence_issues(record: ContentRecord) -> tuple[str, ...]:
    """Return missing provenance codes for a content record."""
    issues: list[str] = []
    if not record.source_ids:
        issues.append("missing_source_ids")
    if not record.evidence_links:
        issues.append("missing_evidence_links")
    return tuple(issues)


def content_issues(record: ContentRecord) -> tuple[str, ...]:
    """Return record-type-specific issues that block publication."""
    issues: list[str] = []
    if isinstance(record, ClaimCard):
        if not record.claim.strip():
            issues.append("empty_claim")
        if not record.explanation.strip():
            issues.append("empty_claim_explanation")
        if not record.topic.strip():
            issues.append("empty_topic")
    elif isinstance(record, GlossaryTerm):
        if not record.plain_explanation.strip():
            issues.append("empty_plain_explanation")
        if not record.evidence_requirement.strip():
            issues.append("empty_evidence_requirement")
    elif isinstance(record, Lesson):
        if not record.item_ids:
            issues.append("empty_item_ids")
    elif isinstance(record, MediaAsset):
        if canonical_media_license(record.license) is None:
            issues.append("unsupported_media_license")
        if not record.attribution.strip():
            issues.append("empty_attribution")
        if not record.source_url.strip():
            issues.append("empty_source_url")
        if not record.sha256.strip():
            issues.append("empty_media_sha256")
    return tuple(issues)


def gate_issues(record: ContentRecord) -> tuple[str, ...]:
    """Return every issue that blocks publication of a record."""
    issues = list(evidence_issues(record)) + list(content_issues(record))
    if not record.reviewed_by or not record.reviewed_by.strip():
        issues.append("missing_reviewer")
    if not record.reviewed_at or not record.reviewed_at.strip():
        issues.append("missing_reviewed_at")
    return tuple(issues)


class ContentRegistry:
    """Store content by id and enforce the draft -> reviewed -> published flow."""

    def __init__(self) -> None:
        """Create an empty registry."""
        self._records: dict[str, ContentRecord] = {}

    def add(self, record: ContentRecord) -> ContentRecord:
        """Register a record, rejecting duplicate ids and bad media licenses.

        Args:
            record: Content record to register.

        Returns:
            The registered record.

        Raises:
            DuplicateContentIdError: The id is already registered.
            UnsupportedMediaLicenseError: A media license is not allowed.
        """
        if record.id in self._records:
            raise DuplicateContentIdError(f"duplicate content id: {record.id}")
        if isinstance(record, MediaAsset) and canonical_media_license(record.license) is None:
            raise UnsupportedMediaLicenseError(f"unsupported media license: {record.license}")
        self._records[record.id] = record
        return record

    def get(self, content_id: str) -> ContentRecord:
        """Return a registered record by id.

        Raises:
            KeyError: No record has that id.
        """
        return self._records[content_id]

    def review(self, content_id: str, reviewer: str, reviewed_at: str) -> ContentRecord:
        """Move a sourced draft to ``reviewed`` with a named reviewer.

        Args:
            content_id: Id of a registered draft.
            reviewer: Name or id of the human reviewer.
            reviewed_at: ISO-8601 review timestamp.

        Returns:
            The reviewed record.

        Raises:
            PublishGateError: The record is not a draft or lacks sources.
        """
        record = self.get(content_id)
        if record.review_status is not ReviewStatus.DRAFT:
            raise PublishGateError(content_id, ("not_draft",))
        issues = list(evidence_issues(record)) + list(content_issues(record))
        if not reviewer.strip():
            issues.append("missing_reviewer")
        if not reviewed_at.strip():
            issues.append("missing_reviewed_at")
        else:
            try:
                datetime.fromisoformat(reviewed_at)
            except ValueError:
                issues.append("invalid_reviewed_at")
        if issues:
            raise PublishGateError(content_id, tuple(issues))
        reviewed = replace(
            record,
            review_status=ReviewStatus.REVIEWED,
            reviewed_by=reviewer.strip(),
            reviewed_at=reviewed_at,
        )
        self._records[content_id] = reviewed
        return reviewed

    def publish(self, content_id: str) -> ContentRecord:
        """Move a reviewed, fully sourced record to ``published``.

        Re-publishing an already published record is a no-op.

        Args:
            content_id: Id of a registered record.

        Returns:
            The published record.

        Raises:
            PublishGateError: The record is unreviewed or fails the gate.
        """
        record = self.get(content_id)
        if record.review_status is ReviewStatus.PUBLISHED:
            return record
        if record.review_status is not ReviewStatus.REVIEWED:
            raise PublishGateError(content_id, ("unreviewed",))
        issues = gate_issues(record)
        if issues:
            raise PublishGateError(content_id, issues)
        published = replace(record, review_status=ReviewStatus.PUBLISHED)
        self._records[content_id] = published
        return published

    def published_records(self) -> tuple[ContentRecord, ...]:
        """Return published records ordered by id."""
        records = (
            record
            for record in self._records.values()
            if record.review_status is ReviewStatus.PUBLISHED
        )
        return tuple(sorted(records, key=lambda record: record.id))

    def published_json(self) -> str:
        """Export published records as deterministic UTF-8 JSON."""
        payload = [record_to_dict(record) for record in self.published_records()]
        return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


__all__ = [
    "ContentRegistry",
    "ContentRegistryError",
    "DuplicateContentIdError",
    "PublishGateError",
    "UnsupportedMediaLicenseError",
    "canonical_media_license",
    "content_issues",
    "evidence_issues",
    "gate_issues",
]
