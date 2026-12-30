"""Separate evidence records for the ecology and value layers.

Each dataclass maps to its own table. Taxon mentions, occurrences, abundance,
threats, designations, service classes, flows, values, relations and pressures
are never collapsed into one row type: a name match is not a counted organism,
a category label is not local abundance, and a class code is not a flow.

Every record carries the same provenance fields and a review status. Values
are plain strings and numbers so importers stay deterministic and stdlib-only.
"""

from __future__ import annotations

from dataclasses import dataclass

REVIEW_STATUSES = frozenset(
    {"unreviewed", "machine_checked", "needs_review", "human_verified", "rejected"}
)

OCCURRENCE_STATUSES = frozenset({"present", "absent"})
BASIS_OF_RECORD = frozenset(
    {
        "OBSERVATION",
        "HUMAN_OBSERVATION",
        "MACHINE_OBSERVATION",
        "SPECIMEN",
        "PRESERVED_SPECIMEN",
        "FOSSIL_SPECIMEN",
        "LITERATURE",
        "UNKNOWN",
    }
)
NON_OCCURRENCE_BASIS = frozenset({"LITERATURE", "UNKNOWN"})

IUCN_CATEGORIES = frozenset({"EX", "EW", "CR", "EN", "VU", "NT", "LC", "DD", "NE"})
THREAT_SCOPES = frozenset({"global", "regional", "national"})
DESIGNATION_SCHEMES = frozenset({"KBA", "WDPCA", "Ramsar", "UNESCO"})
CLASS_LEVELS = frozenset({"section", "division", "group", "class"})

VALUE_TYPES = frozenset({"instrumental", "intrinsic", "relational"})
CONSENT_STATUSES = frozenset({"documented", "not_documented", "not_applicable"})

RELATION_TYPES = frozenset(
    {
        "predation",
        "herbivory",
        "competition",
        "mutualism",
        "habitat_use",
        "co_occurrence_only",
        "same_sample_only",
    }
)
NON_INFERENTIAL_RELATIONS = frozenset({"co_occurrence_only", "same_sample_only"})

PRESSURE_TYPES = frozenset({"pollution", "eutrophication", "invasive_species", "overuse"})
LINK_METHODS = frozenset({"explicit_id", "spatial_join", "manual_review"})
MENTION_TYPES = frozenset({"presence", "absence", "historical", "introduced", "laboratory"})
HABITAT_ZONES = frozenset({"shore_air", "littoral", "surface", "pelagic", "benthic", "unproven"})
LINK_SCOPES = frozenset({"same_page", "same_paper"})


@dataclass(frozen=True, slots=True, kw_only=True)
class EvidenceRecord:
    """Provenance fields shared by every ecology record.

    At least one of ``evidence_quote`` or ``source_record_url`` must identify
    the source row. When a literature paper is the source, the four part chain
    ``paper_id``, ``page_no``, ``quote_span`` and ``extraction_method`` travels
    with the record.
    """

    source_id: str
    method: str
    license_id: str
    attribution_text: str
    review_status: str = "unreviewed"
    evidence_quote: str | None = None
    source_record_url: str | None = None
    derived_from_ids: tuple[str, ...] = ()
    paper_id: str | None = None
    page_no: int | None = None
    quote_span: str | None = None
    extraction_method: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class TaxonMention(EvidenceRecord):
    """A taxon name found in a paper; it does not prove presence."""

    mention_id: str
    taxon_name: str
    match_type: str
    matched_name: str | None = None
    rank: str | None = None
    taxonomic_status: str | None = None
    context_quote: str | None = None
    water_body_id: str | None = None
    mention_type: str = "presence"
    habitat_zone: str = "unproven"
    zone_quote: str | None = None
    link_scope: str | None = None
    taxon_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OccurrenceEvidence(EvidenceRecord):
    """One organism presence or absence at a place and time, with its basis."""

    occurrence_id: str
    taxon_id: str
    basis_of_record: str
    occurrence_status: str
    event_date: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    geometry_wkt: str | None = None
    coordinate_uncertainty_m: float | None = None
    water_body_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OccurrenceWaterBodyLink(EvidenceRecord):
    """Explicit link between an occurrence and a water body."""

    link_id: str
    occurrence_id: str
    water_body_id: str
    match_method: str
    confidence: float | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AbundanceEvidence(EvidenceRecord):
    """Count with effort, denominator, sampling method and unit."""

    abundance_id: str
    taxon_id: str
    quantity: float | None
    unit: str
    effort: str
    denominator: str
    occurrence_id: str | None = None
    water_body_id: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreatAssessment(EvidenceRecord):
    """A versioned assessment category; a category is not local abundance."""

    assessment_id: str
    assessment_version: str
    taxon_id: str
    category: str
    scope: str = "global"
    assessment_year: str | None = None
    population_trend: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DesignationSite(EvidenceRecord):
    """A designated site; a boundary is not ecological condition."""

    site_id: str
    scheme: str
    name: str
    water_body_id: str | None = None
    boundary_geometry_wkt: str | None = None
    designation_year: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class EcosystemServiceClass(EvidenceRecord):
    """A CICES/FEGS class code; a code is not a flow or a value."""

    class_code: str
    label: str
    level: str
    version: str
    definition: str | None = None
    vocabulary: str = "CICES"


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceFlowObservation(EvidenceRecord):
    """A measured service flow with indicator, scope and beneficiary."""

    flow_id: str
    class_code: str
    indicator: str
    quantity: float
    unit: str
    temporal_scope: str
    spatial_scope: str
    beneficiary: str
    uncertainty: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ValueObservation(EvidenceRecord):
    """An IPBES value observation with monetary rules only when priced."""

    value_id: str
    value_type: str
    temporal_scope: str
    spatial_scope: str
    indicator: str | None = None
    beneficiary: str = ""
    consent_status: str = "not_applicable"
    sensitivity_class: str | None = None
    amount: float | None = None
    currency: str | None = None
    price_year: int | None = None
    ppp_basis: str | None = None
    price_source: str | None = None
    distribution_scope: str | None = None
    class_code: str | None = None
    uncertainty: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RelationEvidence(EvidenceRecord):
    """An observed relation; co-occurrence is never promoted automatically."""

    relation_id: str
    source_taxon_id: str
    target_taxon_id: str
    relation_type: str
    observed_at: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PressureRecord(EvidenceRecord):
    """A pressure observation that must carry a source and a quote."""

    pressure_id: str
    pressure_type: str
    water_body_id: str | None = None
    observed_at: str | None = None
    severity: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class EnvironmentalContext(EvidenceRecord):
    """Copernicus-like context with model and uncertainty, no taxon inference."""

    context_id: str
    water_body_id: str
    indicator: str
    value: float
    unit: str
    observed_at: str
    model_name: str
    uncertainty: str
    taxon_inference: str | None = None
