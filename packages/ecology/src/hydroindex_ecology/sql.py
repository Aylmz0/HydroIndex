"""SQLite schema strings for the separate ecology evidence tables.

These statements are inert text. They are never executed against the read-only
production database; callers create their own disposable local database.
"""

from __future__ import annotations

_COMMON_COLUMNS = """
    source_id TEXT NOT NULL,
    method TEXT NOT NULL,
    license_id TEXT NOT NULL,
    attribution_text TEXT NOT NULL,
    review_status TEXT NOT NULL DEFAULT 'unreviewed',
    evidence_quote TEXT,
    source_record_url TEXT,
    paper_id TEXT,
    page_no INTEGER,
    quote_span TEXT,
    extraction_method TEXT,
    derived_from_ids TEXT NOT NULL DEFAULT '[]'
"""

CREATE_TABLE_STATEMENTS: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS taxon_mentions (
    mention_id TEXT PRIMARY KEY,
    taxon_name TEXT NOT NULL,
    match_type TEXT NOT NULL,
    matched_name TEXT,
    rank TEXT,
    taxonomic_status TEXT,
    context_quote TEXT,
    water_body_id TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS occurrence_evidence (
    occurrence_id TEXT PRIMARY KEY,
    taxon_id TEXT NOT NULL,
    basis_of_record TEXT NOT NULL,
    occurrence_status TEXT NOT NULL,
    event_date TEXT,
    latitude REAL,
    longitude REAL,
    geometry_wkt TEXT,
    coordinate_uncertainty_m REAL,
    water_body_id TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS occurrence_water_body_links (
    link_id TEXT PRIMARY KEY,
    occurrence_id TEXT NOT NULL,
    water_body_id TEXT NOT NULL,
    match_method TEXT NOT NULL,
    confidence REAL
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS abundance_evidence (
    abundance_id TEXT PRIMARY KEY,
    taxon_id TEXT NOT NULL,
    quantity REAL,
    unit TEXT NOT NULL,
    effort TEXT NOT NULL,
    denominator TEXT NOT NULL,
    occurrence_id TEXT,
    water_body_id TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS threat_assessments (
    assessment_id TEXT PRIMARY KEY,
    assessment_version TEXT NOT NULL,
    taxon_id TEXT NOT NULL,
    category TEXT NOT NULL,
    scope TEXT NOT NULL,
    assessment_year TEXT,
    population_trend TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS designation_sites (
    site_id TEXT PRIMARY KEY,
    scheme TEXT NOT NULL,
    name TEXT NOT NULL,
    water_body_id TEXT,
    boundary_geometry_wkt TEXT,
    designation_year TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS ecosystem_service_classes (
    class_code TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    level TEXT NOT NULL,
    version TEXT NOT NULL,
    definition TEXT,
    vocabulary TEXT NOT NULL
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS service_flow_observations (
    flow_id TEXT PRIMARY KEY,
    class_code TEXT NOT NULL,
    indicator TEXT NOT NULL,
    quantity REAL NOT NULL,
    unit TEXT NOT NULL,
    temporal_scope TEXT NOT NULL,
    spatial_scope TEXT NOT NULL,
    beneficiary TEXT NOT NULL,
    uncertainty TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS value_observations (
    value_id TEXT PRIMARY KEY,
    value_type TEXT NOT NULL,
    temporal_scope TEXT NOT NULL,
    spatial_scope TEXT NOT NULL,
    indicator TEXT,
    beneficiary TEXT NOT NULL,
    consent_status TEXT NOT NULL,
    sensitivity_class TEXT,
    amount REAL,
    currency TEXT,
    price_year INTEGER,
    ppp_basis TEXT,
    price_source TEXT,
    distribution_scope TEXT,
    class_code TEXT,
    uncertainty TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS relation_evidence (
    relation_id TEXT PRIMARY KEY,
    source_taxon_id TEXT NOT NULL,
    target_taxon_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    observed_at TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS pressure_records (
    pressure_id TEXT PRIMARY KEY,
    pressure_type TEXT NOT NULL,
    water_body_id TEXT,
    observed_at TEXT,
    severity TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
    """CREATE TABLE IF NOT EXISTS environmental_context (
    context_id TEXT PRIMARY KEY,
    water_body_id TEXT NOT NULL,
    indicator TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    model_name TEXT NOT NULL,
    uncertainty TEXT NOT NULL,
    taxon_inference TEXT
    ,"""
    + _COMMON_COLUMNS
    + "\n)",
)

CREATE_INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_taxon_mentions_name ON taxon_mentions (taxon_name)",
    "CREATE INDEX IF NOT EXISTS idx_occurrences_taxon ON occurrence_evidence (taxon_id)",
    "CREATE INDEX IF NOT EXISTS idx_occurrences_body ON occurrence_evidence (water_body_id)",
    "CREATE INDEX IF NOT EXISTS idx_occurrences_status ON occurrence_evidence (occurrence_status)",
    "CREATE INDEX IF NOT EXISTS idx_abundance_taxon ON abundance_evidence (taxon_id)",
    "CREATE INDEX IF NOT EXISTS idx_threats_taxon ON threat_assessments (taxon_id, assessment_version)",
    "CREATE INDEX IF NOT EXISTS idx_designations_body ON designation_sites (water_body_id)",
    "CREATE INDEX IF NOT EXISTS idx_flows_class ON service_flow_observations (class_code)",
    "CREATE INDEX IF NOT EXISTS idx_values_type ON value_observations (value_type)",
    "CREATE INDEX IF NOT EXISTS idx_relations_source ON relation_evidence (source_taxon_id)",
    "CREATE INDEX IF NOT EXISTS idx_pressures_body ON pressure_records (water_body_id)",
    "CREATE INDEX IF NOT EXISTS idx_context_body ON environmental_context (water_body_id, indicator)",
    "CREATE INDEX IF NOT EXISTS idx_common_review ON taxon_mentions (review_status)",
)

__all__ = ["CREATE_INDEX_STATEMENTS", "CREATE_TABLE_STATEMENTS"]
