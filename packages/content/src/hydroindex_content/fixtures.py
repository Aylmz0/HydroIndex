"""Small source-backed sample content for offline reader tests.

Values here are not invented hydrological numbers: the one corpus quote is the
same audited Eğirdir dissolved-oxygen quote carried by the glossary.
"""

from __future__ import annotations

from hydroindex_content.models import (
    ClaimCard,
    EvidenceLink,
    Lesson,
    MediaAsset,
)
from hydroindex_content.provenance import (
    SAMPLE_REVIEWED_AT,
    SAMPLE_REVIEWER,
    adr_source_id,
    snapshot_source_id,
)

SAMPLE_QUOTE = (
    "oksijen ölçümlerine göre maksimum çözünmüş oksijen miktarı 15,8 mg/l (Ağustos), "
    "minimum çözünmüş oksijen miktarı 8 mg/l (Haziran) olarak tespit edilmiştir."
)

SAMPLE_EVIDENCE = EvidenceLink(
    url="https://dergipark.org.tr/tr/download/article-file/181173#page=3",
    label="Eğirdir Gölü makalesi, sayfa 3",
    paper_id=349,
    page_no=3,
    quote=SAMPLE_QUOTE,
    extraction_method="pattern-v1",
)


def sample_claim_card() -> ClaimCard:
    """Return a sourced but unreviewed claim card."""
    return ClaimCard(
        id="card-cozunmus-oksijen",
        title="Eğirdir Gölü'nde ölçülen çözünmüş oksijen aralığı",
        claim="Kaynakta çözünmüş oksijen için aylık ölçüm değerleri verilir.",
        explanation="Bu satır bir gözlemdir; düzenleyici sınır veya simülasyon değildir.",
        topic="dissolved_oxygen",
        source_ids=(snapshot_source_id(), "paper:349"),
        evidence_links=(SAMPLE_EVIDENCE,),
    )


def sample_lesson() -> Lesson:
    """Return an ordered lesson whose items reference the sample content."""
    return Lesson(
        id="lesson-kanit",
        title="Kanıt zincirini okumak",
        learning_objective="Bir sayının makale, sayfa ve alıntıya götürdüğünü açıklamak.",
        item_ids=("card-cozunmus-oksijen", "term-gozlem-olcumu"),
        source_ids=(adr_source_id(), snapshot_source_id()),
        evidence_links=(SAMPLE_EVIDENCE,),
    )


def sample_media_asset(license_name: str = "CC BY") -> MediaAsset:
    """Return a sample media asset with an explicit license."""
    return MediaAsset(
        id="media-atlas-illustration",
        title="Atlas çizimi",
        license=license_name,
        attribution="HydroIndex çizimi",
        source_url="https://hydroindex.yilmazcs.xyz",
        sha256="a" * 64,
        source_ids=(adr_source_id(),),
        evidence_links=(SAMPLE_EVIDENCE,),
    )


def reviewed(record: object, reviewer: str = SAMPLE_REVIEWER) -> object:
    """Return a copy of a record marked as reviewed by a named human."""
    from dataclasses import replace

    return replace(
        record,  # type: ignore[arg-type]
        review_status="reviewed",
        reviewed_by=reviewer,
        reviewed_at=SAMPLE_REVIEWED_AT,
    )


__all__ = [
    "SAMPLE_EVIDENCE",
    "SAMPLE_QUOTE",
    "reviewed",
    "sample_claim_card",
    "sample_lesson",
    "sample_media_asset",
]
