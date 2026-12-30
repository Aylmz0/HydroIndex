"""Tests for the content review gate, glossary and lesson exports."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hydroindex_content.fixtures import (
    reviewed,
    sample_claim_card,
    sample_lesson,
    sample_media_asset,
)
from hydroindex_content.glossary import GLOSSARY_TERMS
from hydroindex_content.lesson import export_lesson
from hydroindex_content.models import ContentValidationError, EvidenceLink
from hydroindex_content.provenance import SNAPSHOT_SHA256
from hydroindex_content.registry import (
    ContentRegistry,
    DuplicateContentIdError,
    PublishGateError,
    UnsupportedMediaLicenseError,
    canonical_media_license,
)


def test_publish_gate_rejects_unreviewed_and_unsourced() -> None:
    """A draft or source-less record never reaches published state."""
    registry = ContentRegistry()
    card = sample_claim_card()
    registry.add(card)
    with pytest.raises(PublishGateError, match="unreviewed"):
        registry.publish(card.id)
    unsourced = replace(sample_claim_card(), id="card-unsourced", source_ids=(), evidence_links=())
    registry.add(unsourced)
    with pytest.raises(PublishGateError) as error:
        registry.review(unsourced.id, "editor", "2026-11-30T00:00:00Z")
    assert "missing_source_ids" in error.value.issues
    assert "missing_evidence_links" in error.value.issues


def test_publish_gate_publishes_reviewed_sourced_content() -> None:
    """A named reviewer can publish a complete record once."""
    registry = ContentRegistry()
    card = sample_claim_card()
    registry.add(card)
    registry.review(card.id, "editor", "2026-11-30T00:00:00Z")
    published = registry.publish(card.id)
    assert published.reviewed_by == "editor"
    assert registry.published_records() == (published,)
    assert registry.publish(card.id) == published


def test_evidence_link_requires_locator_and_valid_page() -> None:
    """Evidence locators cannot be blank or carry impossible page numbers."""
    with pytest.raises(ContentValidationError, match="empty_evidence_url"):
        EvidenceLink(url=" ", label="x")
    with pytest.raises(ContentValidationError, match="invalid_evidence_page"):
        EvidenceLink(url="/x", label="x", page_no=0)


def test_glossary_terms_carry_source_and_evidence_requirement() -> None:
    """Every glossary term states what evidence a reader must follow."""
    assert len(GLOSSARY_TERMS) >= 9
    assert all(term.source_ids and term.evidence_links for term in GLOSSARY_TERMS)
    assert all(term.evidence_requirement.strip() for term in GLOSSARY_TERMS)
    ids = {term.id for term in GLOSSARY_TERMS}
    assert {"term-gozlem-olcumu", "term-projeksiyon", "term-simulasyon"} <= ids


def test_lesson_export_preserves_item_order_and_is_deterministic() -> None:
    """Lesson JSON keeps curated ordering and does not depend on dict order."""
    lesson = sample_lesson()
    first = export_lesson(lesson)
    assert first == export_lesson(lesson)
    assert first.index("card-cozunmus-oksijen") < first.index("term-gozlem-olcumu")
    assert SNAPSHOT_SHA256 in first


def test_media_license_gate_allows_only_free_licenses() -> None:
    """Unsupported or non-free media licenses are rejected at registration."""
    registry = ContentRegistry()
    assert canonical_media_license("CC BY") == "CC BY"
    assert canonical_media_license("CC BY-NC") is None
    registry.add(sample_media_asset("CC0"))
    with pytest.raises(UnsupportedMediaLicenseError):
        registry.add(replace(sample_media_asset("CC BY-NC"), id="media-nonfree"))


def test_media_pipeline_gates_licence_source_and_ai_disclosure(tmp_path) -> None:
    """Media manifest excludes non-free sources, bad hashes and undisclosed AI."""
    from hydroindex_content.media import (
        MediaSource,
        build_media_manifest,
        media_issues,
        write_media_manifest,
    )

    valid = MediaSource(
        asset_id="van-photo",
        source_kind="commons",
        source_url="https://commons.wikimedia.org/wiki/File:Van.jpg",
        license_id="CC BY",
        attribution="Photographer",
        sha256="a" * 64,
        source_format="jpg",
        target_format="webp",
    )
    assert media_issues(valid) == ()
    bad = MediaSource(
        asset_id="ai-art",
        source_kind="spam-source",
        source_url="repo:assets/ai.png",
        license_id="CC BY-NC",
        attribution="",
        sha256="xyz",
        source_format="png",
        target_format="gif",
        ai_generated=True,
    )
    assert set(media_issues(bad)) >= {
        "unknown_source_kind",
        "unsupported_license",
        "missing_attribution",
        "invalid_sha256",
        "unsupported_target_format",
        "missing_ai_disclosure",
    }
    manifest = build_media_manifest((bad, valid))
    assert [item["asset_id"] for item in manifest["publishable"]] == ["van-photo"]
    assert manifest["excluded"][0]["asset_id"] == "ai-art"
    written = write_media_manifest((valid,), tmp_path / "media.json")
    assert written == build_media_manifest((valid,))


def test_duplicate_content_ids_are_rejected() -> None:
    """Registry ids are unique so evidence links never become ambiguous."""
    registry = ContentRegistry()
    registry.add(sample_claim_card())
    with pytest.raises(DuplicateContentIdError):
        registry.add(sample_claim_card())


def test_published_json_contains_snapshot_hash_and_no_drafts() -> None:
    """Deterministic export includes only reviewed, sourced records."""
    registry = ContentRegistry()
    card = reviewed(sample_claim_card())
    registry.add(card)  # type: ignore[arg-type]
    registry.add(replace(sample_claim_card(), id="card-draft"))
    registry.publish(card.id)  # type: ignore[attr-defined]
    payload = registry.published_json()
    assert SNAPSHOT_SHA256 in payload
    assert "card-draft" not in payload
    assert payload == registry.published_json()
