"""Sourced, review-gated Turkish reader content for HydroIndex."""

from hydroindex_content.glossary import GLOSSARY_TERMS, build_glossary
from hydroindex_content.lesson import export_lesson
from hydroindex_content.media import (
    MediaSource,
    build_media_manifest,
    media_issues,
    write_media_manifest,
)
from hydroindex_content.models import (
    ClaimCard,
    ContentRecord,
    ContentValidationError,
    EvidenceLink,
    GlossaryTerm,
    Lesson,
    MediaAsset,
    ReviewStatus,
    record_to_dict,
)
from hydroindex_content.registry import (
    ContentRegistry,
    ContentRegistryError,
    DuplicateContentIdError,
    PublishGateError,
    UnsupportedMediaLicenseError,
    canonical_media_license,
    gate_issues,
)

__all__ = [
    "GLOSSARY_TERMS",
    "ClaimCard",
    "ContentRecord",
    "ContentRegistry",
    "ContentRegistryError",
    "ContentValidationError",
    "DuplicateContentIdError",
    "EvidenceLink",
    "GlossaryTerm",
    "Lesson",
    "MediaAsset",
    "MediaSource",
    "PublishGateError",
    "ReviewStatus",
    "UnsupportedMediaLicenseError",
    "build_glossary",
    "build_media_manifest",
    "canonical_media_license",
    "export_lesson",
    "gate_issues",
    "media_issues",
    "record_to_dict",
    "write_media_manifest",
]
