"""Evidence-first ecology records and offline importers.

The package keeps taxon mentions, occurrences, abundance, threats,
designations, services, values, relations and pressures in separate records.
All of them share the same provenance and evidence fields; no network call is
made by any module here.
"""

from hydroindex_ecology.audit import audit_ecology_db, write_audit
from hydroindex_ecology.gates import (
    abundance_gate,
    can_infer_relation,
    class_gate,
    context_gate,
    designation_gate,
    evidence_issues,
    link_gate,
    occurrence_gate,
    pressure_gate,
    relation_gate,
    service_flow_gate,
    taxon_mention_gate,
    threat_gate,
    value_gate,
)
from hydroindex_ecology.importers import (
    ImportOutcome,
    QuarantineRow,
    parse_cices_classes,
    parse_copernicus_context,
    parse_gbif_occurrences,
    parse_iucn_categories,
    parse_pressure_rows,
)
from hydroindex_ecology.model import (
    AbundanceEvidence,
    DesignationSite,
    EcosystemServiceClass,
    EnvironmentalContext,
    OccurrenceEvidence,
    OccurrenceWaterBodyLink,
    PressureRecord,
    RelationEvidence,
    ServiceFlowObservation,
    TaxonMention,
    ThreatAssessment,
    ValueObservation,
)
from hydroindex_ecology.provenance import (
    LICENSE_POLICIES,
    SourceRecord,
    SourceRegistry,
    can_match_be_occurrence,
    check_source,
)
from hydroindex_ecology.sql import CREATE_INDEX_STATEMENTS, CREATE_TABLE_STATEMENTS

__all__ = [
    "AbundanceEvidence",
    "CREATE_INDEX_STATEMENTS",
    "audit_ecology_db",
    "CREATE_TABLE_STATEMENTS",
    "DesignationSite",
    "EcosystemServiceClass",
    "EnvironmentalContext",
    "ImportOutcome",
    "LICENSE_POLICIES",
    "OccurrenceEvidence",
    "OccurrenceWaterBodyLink",
    "PressureRecord",
    "QuarantineRow",
    "RelationEvidence",
    "ServiceFlowObservation",
    "SourceRecord",
    "SourceRegistry",
    "TaxonMention",
    "ThreatAssessment",
    "ValueObservation",
    "abundance_gate",
    "can_infer_relation",
    "can_match_be_occurrence",
    "check_source",
    "class_gate",
    "context_gate",
    "designation_gate",
    "evidence_issues",
    "link_gate",
    "occurrence_gate",
    "parse_cices_classes",
    "parse_copernicus_context",
    "parse_gbif_occurrences",
    "parse_iucn_categories",
    "parse_pressure_rows",
    "pressure_gate",
    "relation_gate",
    "service_flow_gate",
    "taxon_mention_gate",
    "threat_gate",
    "value_gate",
    "write_audit",
]
