"""Deterministic gates for ecology evidence records.

Each gate returns reason codes instead of raising: one bad source row is
quarantined, not a reason to stop a whole import. Gates never add evidence or
convert one kind of record into another. Unknown values are not silently
accepted as a weaker form of the requested evidence.
"""

from __future__ import annotations

import math

from hydroindex_ecology.model import (
    BASIS_OF_RECORD,
    CLASS_LEVELS,
    CONSENT_STATUSES,
    DESIGNATION_SCHEMES,
    HABITAT_ZONES,
    IUCN_CATEGORIES,
    LINK_METHODS,
    LINK_SCOPES,
    MENTION_TYPES,
    NON_INFERENTIAL_RELATIONS,
    OCCURRENCE_STATUSES,
    PRESSURE_TYPES,
    RELATION_TYPES,
    REVIEW_STATUSES,
    THREAT_SCOPES,
    VALUE_TYPES,
    AbundanceEvidence,
    DesignationSite,
    EcosystemServiceClass,
    EnvironmentalContext,
    EvidenceRecord,
    OccurrenceEvidence,
    OccurrenceWaterBodyLink,
    PressureRecord,
    RelationEvidence,
    ServiceFlowObservation,
    TaxonMention,
    ThreatAssessment,
    ValueObservation,
)
from hydroindex_ecology.provenance import TAXON_MATCH_TYPES, SourceRegistry


def _text(value: object) -> bool:
    """Return True for a non-blank string."""
    return isinstance(value, str) and bool(value.strip())


def _number(value: object) -> bool:
    """Return True for a finite real number that is not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _dedupe(issues: list[str]) -> tuple[str, ...]:
    """Drop duplicate reason codes while keeping their first-seen order."""
    return tuple(dict.fromkeys(issues))


def evidence_issues(
    record: EvidenceRecord, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check the provenance fields shared by every ecology record.

    Args:
        record: Any evidence record.
        registry: Optional source registry; when given, display access is
            checked for ``record.source_id``.

    Returns:
        Empty tuple when shared evidence is complete, else reason codes.
    """
    issues: list[str] = []
    if not _text(record.source_id):
        issues.append("missing_source_id")
    if not _text(record.method):
        issues.append("missing_method")
    if not _text(record.license_id):
        issues.append("missing_license")
    if not _text(record.attribution_text):
        issues.append("missing_attribution")
    if record.review_status not in REVIEW_STATUSES:
        issues.append("invalid_review_status")
    if not _text(record.evidence_quote) and not _text(record.source_record_url):
        issues.append("missing_evidence")
    if record.paper_id is not None and (
        record.page_no is None
        or not _text(record.quote_span)
        or not _text(record.extraction_method)
    ):
        issues.append("incomplete_paper_evidence")
    if registry is not None:
        issues.extend(registry.check(record.source_id, "display"))
    return _dedupe(issues)


def taxon_mention_gate(
    record: TaxonMention, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check a literature taxon mention; a mention never becomes occurrence."""
    issues = list(evidence_issues(record, registry=registry))
    if not _text(record.mention_id):
        issues.append("missing_mention_id")
    if not _text(record.taxon_name):
        issues.append("missing_taxon_name")
    if record.match_type not in TAXON_MATCH_TYPES:
        issues.append("unknown_match_type")
    if not _text(record.context_quote):
        issues.append("missing_context_quote")
    if record.mention_type not in MENTION_TYPES:
        issues.append("invalid_mention_type")
    if record.habitat_zone not in HABITAT_ZONES:
        issues.append("invalid_habitat_zone")
    if record.link_scope is not None and record.link_scope not in LINK_SCOPES:
        issues.append("invalid_link_scope")
    return _dedupe(issues)


def occurrence_gate(
    record: OccurrenceEvidence, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check basis, status, geometry, uncertainty and license of occurrence.

    A literature or unknown basis is rejected: a taxon mention without field
    evidence is not an occurrence. Centroid geometry supplied without
    uncertainty is not enough either.
    """
    issues = list(evidence_issues(record, registry=registry))
    if not _text(record.basis_of_record):
        issues.append("missing_basis_of_record")
    elif record.basis_of_record not in BASIS_OF_RECORD:
        issues.append("unknown_basis_of_record")
    elif record.basis_of_record in {"LITERATURE", "UNKNOWN"}:
        issues.append("literature_mention_not_occurrence")

    if record.occurrence_status not in OCCURRENCE_STATUSES:
        issues.append("invalid_occurrence_status")

    has_lat = _number(record.latitude)
    has_lon = _number(record.longitude)
    if has_lat and has_lon:
        if not (-90 <= record.latitude <= 90 and -180 <= record.longitude <= 180):
            issues.append("invalid_coordinates")
    elif not _text(record.geometry_wkt):
        issues.append("missing_geometry")

    if record.coordinate_uncertainty_m is None:
        issues.append("missing_coordinate_uncertainty")
    elif not _number(record.coordinate_uncertainty_m) or record.coordinate_uncertainty_m < 0:
        issues.append("invalid_coordinate_uncertainty")
    return _dedupe(issues)


def link_gate(
    record: OccurrenceWaterBodyLink, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check an explicit occurrence-to-water-body link.

    Centroid proximity alone is not matching evidence and is rejected.
    """
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.link_id, "missing_link_id"),
        (record.occurrence_id, "missing_occurrence_id"),
        (record.water_body_id, "missing_water_body_id"),
    ):
        if not _text(value):
            issues.append(code)
    if record.match_method == "centroid_proximity":
        issues.append("centroid_proximity_not_evidence")
    elif record.match_method not in LINK_METHODS:
        issues.append("unknown_match_method")
    if record.confidence is not None and (
        not _number(record.confidence) or not 0 <= record.confidence <= 1
    ):
        issues.append("invalid_confidence")
    return _dedupe(issues)


def abundance_gate(
    record: AbundanceEvidence, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Require quantity, effort, denominator, method and unit together."""
    issues = list(evidence_issues(record, registry=registry))
    if not _text(record.abundance_id):
        issues.append("missing_abundance_id")
    if not _text(record.taxon_id):
        issues.append("missing_taxon_id")
    if record.quantity is None:
        issues.append("missing_quantity")
    elif not _number(record.quantity) or record.quantity < 0:
        issues.append("invalid_quantity")
    for value, code in (
        (record.unit, "missing_unit"),
        (record.effort, "missing_effort"),
        (record.denominator, "missing_denominator"),
    ):
        if not _text(value):
            issues.append(code)
    return _dedupe(issues)


def threat_gate(
    record: ThreatAssessment, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Require an assessment identifier and version for a category label."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.assessment_id, "missing_assessment_id"),
        (record.assessment_version, "missing_assessment_version"),
        (record.taxon_id, "missing_taxon_id"),
    ):
        if not _text(value):
            issues.append(code)
    if record.category not in IUCN_CATEGORIES:
        issues.append("unknown_category")
    if record.scope not in THREAT_SCOPES:
        issues.append("invalid_scope")
    return _dedupe(issues)


def designation_gate(
    record: DesignationSite, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check a designation site; a boundary is not ecological condition."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.site_id, "missing_site_id"),
        (record.name, "missing_name"),
    ):
        if not _text(value):
            issues.append(code)
    if record.scheme not in DESIGNATION_SCHEMES:
        issues.append("unknown_scheme")
    return _dedupe(issues)


def class_gate(
    record: EcosystemServiceClass, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check a class row; a class code is neither a flow nor a value."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.class_code, "missing_class_code"),
        (record.label, "missing_label"),
        (record.version, "missing_version"),
    ):
        if not _text(value):
            issues.append(code)
    if record.level not in CLASS_LEVELS:
        issues.append("unknown_level")
    return _dedupe(issues)


def service_flow_gate(
    record: ServiceFlowObservation, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Require a measured indicator, not just a CICES/FEGS class code."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.flow_id, "missing_flow_id"),
        (record.unit, "missing_unit"),
        (record.temporal_scope, "missing_temporal_scope"),
        (record.spatial_scope, "missing_spatial_scope"),
        (record.beneficiary, "missing_beneficiary"),
    ):
        if not _text(value):
            issues.append(code)
    if not _text(record.indicator) or record.indicator == record.class_code:
        issues.append("class_code_not_indicator")
    if not _number(record.quantity):
        issues.append("missing_quantity")
    return _dedupe(issues)


def value_gate(
    record: ValueObservation, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check scope, method, cultural consent and full monetary provenance.

    A price needs source, indicator, currency, price year and PPP basis, plus
    spatial, temporal and distribution scope. Intrinsic values are never
    monetary. ``not_applicable`` consent is not documentation.
    """
    issues = list(evidence_issues(record, registry=registry))
    if not _text(record.value_id):
        issues.append("missing_value_id")
    if record.value_type not in VALUE_TYPES:
        issues.append("unknown_value_type")
    for value, code in (
        (record.temporal_scope, "missing_temporal_scope"),
        (record.spatial_scope, "missing_spatial_scope"),
    ):
        if not _text(value):
            issues.append(code)

    if record.value_type == "relational":
        if not _text(record.beneficiary):
            issues.append("missing_beneficiary")
        if record.consent_status != "documented":
            issues.append("missing_consent")
        if not _text(record.sensitivity_class):
            issues.append("missing_sensitivity_class")
    if record.consent_status not in CONSENT_STATUSES:
        issues.append("invalid_consent_status")

    if _text(record.indicator) and record.indicator == record.class_code:
        issues.append("class_code_not_indicator")

    if record.amount is not None:
        if not _number(record.amount) or record.amount < 0:
            issues.append("invalid_amount")
        if not _text(record.price_source):
            issues.append("missing_price_source")
        if not _text(record.indicator):
            issues.append("missing_indicator")
        if not _text(record.currency):
            issues.append("missing_currency")
        if record.price_year is None:
            issues.append("missing_price_year")
        elif not 1900 <= record.price_year <= 2100:
            issues.append("invalid_price_year")
        if not _text(record.ppp_basis):
            issues.append("missing_ppp_basis")
        if not _text(record.distribution_scope):
            issues.append("missing_distribution_scope")
        if record.value_type == "intrinsic":
            issues.append("monetary_intrinsic_value")
    return _dedupe(issues)


def relation_gate(
    record: RelationEvidence, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check a relation row against the closed relation vocabulary."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.relation_id, "missing_relation_id"),
        (record.source_taxon_id, "missing_source_taxon_id"),
        (record.target_taxon_id, "missing_target_taxon_id"),
    ):
        if not _text(value):
            issues.append(code)
    if record.relation_type not in RELATION_TYPES:
        issues.append("unknown_relation_type")
    return _dedupe(issues)


def can_infer_relation(source_type: str, target_type: str) -> bool:
    """Return whether a relation label may be relabelled without new evidence.

    No relation is auto-converted: co-occurrence and same-sample rows can
    never become predation or mutualism. Even other labels keep their type
    unless a new observation supplies a different relation.
    """
    return (
        source_type in RELATION_TYPES
        and source_type == target_type
        and source_type not in NON_INFERENTIAL_RELATIONS
    )


def pressure_gate(
    record: PressureRecord, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Require a source identifier and a verbatim quote for a pressure."""
    issues = list(evidence_issues(record, registry=registry))
    if not _text(record.pressure_id):
        issues.append("missing_pressure_id")
    if record.pressure_type not in PRESSURE_TYPES:
        issues.append("unknown_pressure_type")
    if not _text(record.evidence_quote):
        issues.append("missing_evidence_quote")
    return _dedupe(issues)


def context_gate(
    record: EnvironmentalContext, *, registry: SourceRegistry | None = None
) -> tuple[str, ...]:
    """Check Copernicus-like context: model, uncertainty, no taxon inference."""
    issues = list(evidence_issues(record, registry=registry))
    for value, code in (
        (record.context_id, "missing_context_id"),
        (record.water_body_id, "missing_water_body_id"),
        (record.indicator, "missing_indicator"),
        (record.unit, "missing_unit"),
        (record.observed_at, "missing_observed_at"),
        (record.model_name, "missing_model_name"),
        (record.uncertainty, "missing_uncertainty"),
    ):
        if not _text(value):
            issues.append(code)
    if not _number(record.value):
        issues.append("invalid_value")
    if _text(record.taxon_inference):
        issues.append("taxon_inference_not_allowed")
    return _dedupe(issues)
