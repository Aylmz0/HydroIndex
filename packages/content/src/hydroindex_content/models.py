"""Immutable, reviewable content records for the Faz 6 reader layer.

Every record carries source ids and evidence links. A draft may still be
incomplete; the publish gate in :mod:`hydroindex_content.registry` is what
guarantees that no unsourced value reaches a reader.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from enum import StrEnum


class ContentValidationError(ValueError):
    """Raised when a content record breaks a structural invariant."""


class ReviewStatus(StrEnum):
    """Lifecycle states of a content record."""

    DRAFT = "draft"
    REVIEWED = "reviewed"
    PUBLISHED = "published"


@dataclass(frozen=True, slots=True, kw_only=True)
class EvidenceLink:
    """A traceable locator for a claim, answer or glossary entry.

    ``url`` is an HTTP URL or a repository-relative document path. Paper and
    page fields are filled only when the evidence comes from the corpus.
    """

    url: str
    label: str
    paper_id: int | None = None
    page_no: int | None = None
    quote: str | None = None
    extraction_method: str | None = None

    def __post_init__(self) -> None:
        """Reject empty locators and impossible page numbers."""
        if not self.url.strip():
            raise ContentValidationError("empty_evidence_url")
        if not self.label.strip():
            raise ContentValidationError("empty_evidence_label")
        if self.page_no is not None and self.page_no < 1:
            raise ContentValidationError("invalid_evidence_page")


def _require_text(value: str | None, code: str) -> None:
    """Raise a stable error code when a required text field is blank."""
    if not value or not value.strip():
        raise ContentValidationError(code)


@dataclass(frozen=True, slots=True, kw_only=True)
class ContentRecord:
    """Base record: Turkish user text plus provenance and review metadata."""

    id: str
    title: str
    source_ids: tuple[str, ...]
    evidence_links: tuple[EvidenceLink, ...]
    review_status: ReviewStatus = ReviewStatus.DRAFT
    reviewed_by: str | None = None
    reviewed_at: str | None = None

    def __post_init__(self) -> None:
        """Normalize tuple fields and validate provenance and review values."""
        if not self.id.strip():
            raise ContentValidationError("empty_content_id")
        _require_text(self.title, "empty_title")
        try:
            status = ReviewStatus(self.review_status)
        except ValueError as exc:
            raise ContentValidationError("unknown_review_status") from exc
        source_ids = tuple(self.source_ids)
        if any(not str(item).strip() for item in source_ids):
            raise ContentValidationError("empty_source_id")
        evidence_links = tuple(self.evidence_links)
        if any(not isinstance(link, EvidenceLink) for link in evidence_links):
            raise ContentValidationError("invalid_evidence_link")
        if self.reviewed_at is not None:
            try:
                datetime.fromisoformat(self.reviewed_at)
            except ValueError as exc:
                raise ContentValidationError("invalid_reviewed_at") from exc
        object.__setattr__(self, "review_status", status)
        object.__setattr__(self, "source_ids", source_ids)
        object.__setattr__(self, "evidence_links", evidence_links)


@dataclass(frozen=True, slots=True, kw_only=True)
class ClaimCard(ContentRecord):
    """A short sourced claim with a Turkish plain-language explanation."""

    claim: str
    explanation: str
    topic: str

    def __post_init__(self) -> None:
        """Validate claim fields after the base record checks."""
        super().__post_init__()
        _require_text(self.claim, "empty_claim")
        _require_text(self.explanation, "empty_claim_explanation")
        _require_text(self.topic, "empty_topic")


@dataclass(frozen=True, slots=True, kw_only=True)
class GlossaryTerm(ContentRecord):
    """A Turkish water, measurement or ecology term and its evidence rule."""

    term: str
    technical_term: str
    plain_explanation: str
    evidence_requirement: str
    related_measurement: str | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        """Validate the four required glossary fields."""
        super().__post_init__()
        _require_text(self.term, "empty_term")
        _require_text(self.technical_term, "empty_technical_term")
        _require_text(self.plain_explanation, "empty_plain_explanation")
        _require_text(self.evidence_requirement, "empty_evidence_requirement")


@dataclass(frozen=True, slots=True, kw_only=True)
class Lesson(ContentRecord):
    """An ordered, source-backed reading path with a stated learning objective."""

    learning_objective: str
    item_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        """Preserve item order and reject repeated ids."""
        super().__post_init__()
        _require_text(self.learning_objective, "empty_learning_objective")
        item_ids = tuple(self.item_ids)
        if len(set(item_ids)) != len(item_ids):
            raise ContentValidationError("duplicate_lesson_item")
        object.__setattr__(self, "item_ids", item_ids)


@dataclass(frozen=True, slots=True, kw_only=True)
class MediaAsset(ContentRecord):
    """A media asset with an explicit, allowable license and attribution."""

    license: str
    attribution: str
    source_url: str
    sha256: str
    media_type: str = "image"

    def __post_init__(self) -> None:
        """Validate the media-specific fields after the base record checks."""
        super().__post_init__()
        _require_text(self.license, "empty_media_license")
        _require_text(self.attribution, "empty_attribution")
        _require_text(self.source_url, "empty_source_url")
        _require_text(self.sha256, "empty_media_sha256")


def _jsonable(value: object) -> object:
    """Convert dataclass values and enums into JSON-ready primitives."""
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    return value


def record_to_dict(record: ContentRecord) -> dict[str, object]:
    """Return one content record as a JSON-ready dictionary."""
    return {key: _jsonable(value) for key, value in asdict(record).items()}


__all__ = [
    "ClaimCard",
    "ContentRecord",
    "ContentValidationError",
    "EvidenceLink",
    "GlossaryTerm",
    "Lesson",
    "MediaAsset",
    "ReviewStatus",
    "record_to_dict",
]
