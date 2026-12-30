"""Turkish water, measurement and ecology glossary grounded in sourced evidence.

Every term states the evidence a reader must be able to follow. Technical
equivalents are given for specialists; plain explanations stay in Turkish.
"""

from __future__ import annotations

from dataclasses import dataclass

from hydroindex_content.models import EvidenceLink, GlossaryTerm
from hydroindex_content.provenance import adr_source_id, snapshot_source_id

_ADR_LINK = "https://hydroindex.yilmazcs.xyz"
_PLAN_LINK = "https://hydroindex.yilmazcs.xyz"
_ECOLOGY_LINK = "https://hydroindex.yilmazcs.xyz"

_PAPER_EVIDENCE = EvidenceLink(
    url="https://dergipark.org.tr/tr/download/article-file/181173#page=3",
    label="Eğirdir Gölü makalesi, sayfa 3",
    paper_id=349,
    page_no=3,
    quote=(
        "oksijen ölçümlerine göre maksimum çözünmüş oksijen miktarı 15,8 mg/l (Ağustos), "
        "minimum çözünmüş oksijen miktarı 8 mg/l (Haziran) olarak tespit edilmiştir. "
        "Araştırma süresince göl"
    ),
    extraction_method="pattern-v1",
)


def _doc_link(path: str, label: str) -> EvidenceLink:
    """Return an evidence link into a repository document."""
    return EvidenceLink(url=path, label=label)


@dataclass(frozen=True, slots=True)
class _TermSpec:
    """Internal source-backed definition of one glossary term."""

    id: str
    term: str
    technical_term: str
    plain_explanation: str
    evidence_requirement: str
    source_ids: tuple[str, ...]
    evidence: EvidenceLink
    related_measurement: str | None = None
    unit: str | None = None


_TERM_SPECS: tuple[_TermSpec, ...] = (
    _TermSpec(
        id="term-su-varligi",
        term="su varlığı",
        technical_term="water body",
        plain_explanation=(
            "Adlandırılabilen bir göl, nehir veya baraj gölü gibi su kütlesi. "
            "Haritadaki merkez noktası ölçüm yeri anlamına gelmez."
        ),
        evidence_requirement=(
            "Her su varlığı kaynak kimliği ve konum kanıtı taşır; varlık merkezi ile "
            "ölçüm koordinatı ayrı simgelerle gösterilir."
        ),
        source_ids=(snapshot_source_id(), adr_source_id()),
        evidence=_doc_link(_PLAN_LINK, "Faz 6 uygulama planı"),
    ),
    _TermSpec(
        id="term-gozlem-olcumu",
        term="gözlem ölçümü",
        technical_term="observation",
        plain_explanation=(
            "Kaynakta geçen ve sayfasıyla gösterilebilen ölçüm değeri. Projeksiyon "
            "ve simülasyon sonucuyla karıştırılmaz."
        ),
        evidence_requirement=(
            "paper_id + page_no + quote_span + extraction_method dörtlüsü eksikse "
            "satır sisteme girmez, kuyruğa döner."
        ),
        source_ids=(snapshot_source_id(), "paper:349"),
        evidence=_PAPER_EVIDENCE,
        related_measurement="dissolved_oxygen",
        unit="g/m³",
    ),
    _TermSpec(
        id="term-duzenleyici-sinir",
        term="düzenleyici sınır",
        technical_term="regulatory limit",
        plain_explanation=(
            "Yasal veya idari bir eşiktir; gözlem değildir ve ölçüm tablosuna yazılmaz."
        ),
        evidence_requirement=(
            "Düzenleyici kaynak kimliği, yayın bilgisi ve erişim adresi ayrıca "
            "saklanır; eşik gözlem satırı gibi sunulmaz."
        ),
        source_ids=(adr_source_id(),),
        evidence=_doc_link(_ADR_LINK, "Gözlem, sınır ve simülasyon ayrımı"),
    ),
    _TermSpec(
        id="term-projeksiyon",
        term="projeksiyon",
        technical_term="reported projection",
        plain_explanation=(
            "Kaynakta projeksiyon veya senaryo olarak belirtilen gelecek tarihli "
            "değerdir; ölçülmüş kabul edilmez."
        ),
        evidence_requirement=(
            "Gelecek yalnızca alıntıda projeksiyon ifadesi varsa reported_projection "
            "etiketiyle tutulur; ifade yoksa geçersiz zaman olarak karantinaya gider."
        ),
        source_ids=(snapshot_source_id(), adr_source_id()),
        evidence=_doc_link(_ADR_LINK, "Gözlem, sınır ve simülasyon ayrımı"),
    ),
    _TermSpec(
        id="term-simulasyon",
        term="simülasyon",
        technical_term="exploratory scenario",
        plain_explanation=(
            "Kullanıcı varsayımlarıyla çalışan keşif senaryosudur. Kalibre "
            "edilmediği sürece gerçek ölçüm veya tahmin olarak sunulmaz."
        ),
        evidence_requirement=(
            "Her çalışma model sürümü, parametre hash'i, senaryo kimliği, "
            "varsayımlar ve kalibrasyon durumunu ayrı depoda kaydeder."
        ),
        source_ids=(adr_source_id(),),
        evidence=_doc_link(_ADR_LINK, "Gözlem, sınır ve simülasyon ayrımı"),
    ),
    _TermSpec(
        id="term-kanit-celiskisi",
        term="kanıt zinciri çelişkisi",
        technical_term="evidence-chain conflict",
        plain_explanation=(
            "Aynı varlık ve özellik için farklı kaynaklardan gelen değerlerdir. "
            "Ortalaması alınmaz, fark kullanıcıya gösterilir."
        ),
        evidence_requirement=(
            "Çelişen her satır kendi paper_id, sayfa, alıntı ve yöntemiyle ayrı "
            "durur; en az iki kaynak olmadan çelişki ilan edilmez."
        ),
        source_ids=(snapshot_source_id(), "paper:349"),
        evidence=_PAPER_EVIDENCE,
    ),
    _TermSpec(
        id="term-occurrence",
        term="occurrence",
        technical_term="occurrence",
        plain_explanation=(
            "Bir türün belirli yerde ve zamanda kaydedilmiş varlığı. Takson "
            "eşleşmesi tek başına occurrence değildir."
        ),
        evidence_requirement=(
            "Kaynak occurrence kimliği, örnekleme yeri ve zamanı ile yöntem "
            "birlikte bulunmalı; tür adı eşleşmesi kanıt sayılmaz."
        ),
        source_ids=(_ECOLOGY_LINK,),
        evidence=_doc_link(_ECOLOGY_LINK, "Ekoloji ve sorgu motorları araştırması"),
    ),
    _TermSpec(
        id="term-abundance",
        term="bolluk",
        technical_term="abundance",
        plain_explanation=(
            "Bir türün örneklenen alandaki miktarı. Yalnızca örneklem çabası, "
            "payda ve yöntem birlikte biliniyorsa verilebilir."
        ),
        evidence_requirement=(
            "Örneklem büyüklüğü veya çabası, payda ve birimli yöntem olmadan "
            "bolluk sayısı yayınlanmaz."
        ),
        source_ids=(_ECOLOGY_LINK,),
        evidence=_doc_link(_ECOLOGY_LINK, "Ekoloji ve sorgu motorları araştırması"),
    ),
    _TermSpec(
        id="term-ekosistem-hizmeti",
        term="ekosistem hizmeti",
        technical_term="ecosystem service",
        plain_explanation=(
            "Suyun insanlara sağladığı fayda. CICES/FEGS sınıf kodu tek başına "
            "hizmetin gerçekleştiğini veya parasal değerini göstermez."
        ),
        evidence_requirement=(
            "Hizmet akışı gözlemi, sınıf kodu, kaynak, yöntem ve lisans ayrıca "
            "gerekir; parasal değer için fiyat yılı ve PPP zorunludur."
        ),
        source_ids=(_ECOLOGY_LINK,),
        evidence=_doc_link(_ECOLOGY_LINK, "Ekoloji ve sorgu motorları araştırması"),
    ),
)


def build_glossary() -> tuple[GlossaryTerm, ...]:
    """Build the glossary as draft records with source-backed evidence rules.

    Returns:
        Glossary terms in the fixed order used by the reader index.
    """
    return tuple(
        GlossaryTerm(
            id=spec.id,
            title=spec.term,
            term=spec.term,
            technical_term=spec.technical_term,
            plain_explanation=spec.plain_explanation,
            evidence_requirement=spec.evidence_requirement,
            source_ids=spec.source_ids,
            evidence_links=(spec.evidence,),
            related_measurement=spec.related_measurement,
            unit=spec.unit,
        )
        for spec in _TERM_SPECS
    )


GLOSSARY_TERMS: tuple[GlossaryTerm, ...] = build_glossary()


__all__ = ["GLOSSARY_TERMS", "GlossaryTerm", "build_glossary"]
