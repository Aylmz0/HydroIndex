"""Tests for ecology evidence gates, source licences and streaming importers."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import replace
from itertools import islice

import pytest
from hydroindex_ecology.gates import (
    abundance_gate,
    can_infer_relation,
    occurrence_gate,
    pressure_gate,
    value_gate,
)
from hydroindex_ecology.importers import parse_gbif_occurrences, parse_pressure_rows
from hydroindex_ecology.model import (
    AbundanceEvidence,
    OccurrenceEvidence,
    PressureRecord,
    RelationEvidence,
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


def _evidence(**changes: object) -> dict[str, object]:
    """Return shared, complete provenance fields for an evidence record."""
    values: dict[str, object] = {
        "source_id": "gbif-test",
        "method": "gbif-export-v1",
        "license_id": "CC-BY-4.0",
        "attribution_text": "GBIF test export",
        "evidence_quote": "field observation",
    }
    values.update(changes)
    return values


def test_occurrence_gate_accepts_field_evidence_and_rejects_mentions() -> None:
    """A name in literature is not an occurrence; geometry needs uncertainty."""
    valid = OccurrenceEvidence(
        **_evidence(),  # type: ignore[arg-type]
        occurrence_id="occ-1",
        taxon_id="taxon-1",
        basis_of_record="HUMAN_OBSERVATION",
        occurrence_status="present",
        latitude=38.6,
        longitude=42.9,
        coordinate_uncertainty_m=100,
    )
    assert occurrence_gate(valid) == ()
    literature = replace(valid, basis_of_record="LITERATURE")
    assert "literature_mention_not_occurrence" in occurrence_gate(literature)
    no_uncertainty = replace(valid, coordinate_uncertainty_m=None)
    assert "missing_coordinate_uncertainty" in occurrence_gate(no_uncertainty)
    assert not can_match_be_occurrence("exact_name")


def test_abundance_gate_requires_effort_and_denominator() -> None:
    """A bare count is not abundance without method, effort and denominator."""
    valid = AbundanceEvidence(
        **_evidence(),  # type: ignore[arg-type]
        abundance_id="ab-1",
        taxon_id="taxon-1",
        quantity=12.5,
        unit="count",
        effort="1 hour transect",
        denominator="per transect",
    )
    assert abundance_gate(valid) == ()
    assert "missing_denominator" in abundance_gate(replace(valid, denominator=""))
    assert "missing_quantity" in abundance_gate(replace(valid, quantity=None))


def test_value_gate_enforces_cultural_consent_and_monetary_rules() -> None:
    """Relational values need consent; intrinsic values cannot be priced."""
    relational = ValueObservation(
        **_evidence(),  # type: ignore[arg-type]
        value_id="value-1",
        value_type="relational",
        temporal_scope="2026",
        spatial_scope="Van basin",
        beneficiary="local community",
        consent_status="documented",
        sensitivity_class="community-sensitive",
    )
    assert value_gate(relational) == ()
    assert "missing_consent" in value_gate(replace(relational, consent_status="not_applicable"))
    priced = ValueObservation(
        **_evidence(),  # type: ignore[arg-type]
        value_id="value-2",
        value_type="instrumental",
        temporal_scope="2026",
        spatial_scope="Van basin",
        indicator="water purification",
        amount=1000,
        currency="TRY",
        price_year=2026,
        ppp_basis="local prices",
        price_source="source:price",
        distribution_scope="local",
    )
    assert value_gate(priced) == ()
    intrinsic_price = replace(priced, value_id="value-3", value_type="intrinsic")
    assert "monetary_intrinsic_value" in value_gate(intrinsic_price)


def test_relation_gate_never_promotes_co_occurrence() -> None:
    """Co-occurrence and same-sample rows stay non-inferential."""
    relation = RelationEvidence(
        **_evidence(),  # type: ignore[arg-type]
        relation_id="rel-1",
        source_taxon_id="a",
        target_taxon_id="b",
        relation_type="co_occurrence_only",
    )
    assert not can_infer_relation("co_occurrence_only", "predation")
    assert not can_infer_relation("predation", "mutualism")
    assert can_infer_relation("predation", "predation")
    assert relation.relation_type == "co_occurrence_only"


def test_pressure_gate_requires_source_and_quote() -> None:
    """A pressure claim without a verbatim quote is quarantined."""
    pressure = PressureRecord(
        pressure_id="p-1",
        pressure_type="eutrophication",
        source_id="paper:349",
        method="pattern-v1",
        license_id="CC-BY-4.0",
        attribution_text="corpus",
        evidence_quote="ötrofikasyon",
        water_body_id="1",
    )
    assert pressure_gate(pressure) == ()
    assert "missing_evidence" in pressure_gate(replace(pressure, evidence_quote=None))


def test_source_registry_enforces_license_and_attribution() -> None:
    """NC and permit-gated sources cannot be silently downloaded or shown."""
    source = SourceRecord(
        source_id="nc-source",
        url="https://example.org/data",
        version="1",
        license_id="CC-BY-NC-4.0",
        attribution="owner",
        display=True,
        download=True,
        redistribution=True,
        retrieved_at="2026-11-30T00:00:00Z",
        sha256="a" * 64,
    )
    assert "license_not_approved" in check_source(source, "display")
    approved = replace(source, approved_for_use=True)
    assert check_source(approved, "display") == ()
    assert "license_purpose_not_allowed" in check_source(approved, "redistribution")
    assert LICENSE_POLICIES["PERMIT-GATED"].display is False
    registry = SourceRegistry.from_sources([source])
    assert registry.check("missing", "display") == ("unknown_source",)
    with pytest.raises(ValueError, match="duplicate source_id"):
        SourceRegistry.from_sources([source, source])


def test_gbif_importer_streams_valid_and_quarantined_rows() -> None:
    """Bad rows get reason codes; the generator does not build a full list."""
    valid = {
        "key": "1",
        "taxonKey": "10",
        "basisOfRecord": "HUMAN_OBSERVATION",
        "occurrenceStatus": "PRESENT",
        "decimalLatitude": 38.6,
        "decimalLongitude": 42.9,
        "coordinateUncertaintyInMeters": 100,
        "scientificName": "Cyprinus carpio",
    }
    invalid = dict(valid, key="2", basisOfRecord="LITERATURE")
    lines = [json.dumps(valid), "not-json", json.dumps(invalid)]
    outcomes = list(
        parse_gbif_occurrences(
            iter(lines), source_id="gbif-test", attribution_text="GBIF test export"
        )
    )
    assert len(outcomes) == 3
    assert outcomes[0].record is not None
    detected = dict(valid, key="3", occurrenceStatus="DETECTED")
    detected_result = next(
        parse_gbif_occurrences(
            [json.dumps(detected)],
            source_id="gbif-test",
            attribution_text="GBIF test export",
        )
    )
    assert detected_result.record is not None
    assert detected_result.record.occurrence_status == "present"
    assert outcomes[1].quarantine is not None
    assert outcomes[1].quarantine.reason_codes == ("invalid_json",)
    assert outcomes[2].quarantine is not None
    assert "literature_mention_not_occurrence" in outcomes[2].quarantine.reason_codes
    bounded = islice(
        parse_gbif_occurrences(
            iter([json.dumps(valid)] * 100),
            source_id="gbif-test",
            attribution_text="GBIF test export",
        ),
        3,
    )
    assert len(list(bounded)) == 3


def test_pressure_importer_accepts_valid_rows() -> None:
    """Pressure rows carry their source quote into a validated record."""
    line = json.dumps(
        {
            "pressure_id": "p-1",
            "pressure_type": "eutrophication",
            "water_body_id": "1",
            "quote": "göl ötrofikasyon",
        }
    )
    outcomes = list(parse_pressure_rows([line], source_id="paper:349", attribution_text="corpus"))
    assert len(outcomes) == 1
    assert outcomes[0].record is not None
    assert outcomes[0].record.pressure_type == "eutrophication"


def test_gbif_fetch_is_bounded_hashed_and_never_publishes(tmp_path) -> None:
    """Raw fetch writes hashed pages, licence counts and no published rows."""
    from urllib.parse import parse_qs, urlsplit

    from hydroindex_ecology.fetch import FetchConfig, gbif_license, run_fetch

    def fake_fetch(url: str) -> bytes:
        offset = parse_qs(urlsplit(url).query)["offset"][0]
        if offset == "0":
            rows = [
                {"key": "1", "license": "CC BY 4.0"},
                {"key": "2", "license": "CC0"},
            ]
        else:
            rows = [{"key": "3", "license": "NO-DECL"}]
        return json.dumps({"results": rows}).encode("utf-8")

    config = FetchConfig(limit=2, max_pages=2, delay_seconds=2)
    manifest = run_fetch(
        fake_fetch,
        tmp_path / "raw",
        config=config,
        sleep=lambda _: None,
    )
    assert manifest["raw_record_count"] == 3
    assert manifest["published_records"] == 0
    assert manifest["license_counts"] == {"CC-BY-4.0": 1, "CC0-1.0": 1, "UNKNOWN": 1}
    assert len(manifest["artifacts"]) == 2
    for artifact in manifest["artifacts"]:
        target = tmp_path / "raw" / artifact["path"]
        assert hashlib.sha256(target.read_bytes()).hexdigest() == artifact["sha256"]
    assert gbif_license("CC_BY_4.0") == "CC-BY-4.0"
    assert gbif_license("http://creativecommons.org/licenses/by-nc/4.0/legalcode") == "CC-BY-NC-4.0"
    assert gbif_license("http://creativecommons.org/publicdomain/zero/1.0/") == "CC0-1.0"
    assert gbif_license("NC") == "UNKNOWN"
    with pytest.raises(ValueError, match="delay"):
        FetchConfig(delay_seconds=1.0)


def test_gbif_fetch_retries_transient_errors(tmp_path) -> None:
    """A transient fetch failure retries with backoff, never silently drops."""
    from hydroindex_ecology.fetch import FetchConfig, fetch_pages

    attempts = 0

    def flaky(url: str) -> bytes:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise ValueError("transient")
        return b'{"results": []}'

    pages = list(
        fetch_pages(
            flaky,
            config=FetchConfig(limit=5, max_pages=1),
            sleep=lambda _: None,
            retriable=(ValueError,),
        )
    )
    assert attempts == 2
    assert len(pages) == 1
    assert pages[0].results == ()


def test_ecology_audit_flags_missing_evidence_read_only(tmp_path) -> None:
    """A local audit reports missing evidence without changing the database."""
    from hydroindex_ecology.audit import audit_ecology_db, write_audit

    database = tmp_path / "eco.sqlite"
    connection = sqlite3.connect(database)
    try:
        for statement in CREATE_TABLE_STATEMENTS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO pressure_records (pressure_id, pressure_type, source_id, method,"
            " license_id, attribution_text, review_status) VALUES ('p1', 'pollution', 'paper:1',"
            " 'pattern-v1', 'CC-BY-4.0', 'atıf', 'unreviewed')"
        )
        connection.commit()
    finally:
        connection.close()
    before = database.read_bytes()
    report = audit_ecology_db(database)
    assert report["counts"]["pressure_records"] == 1
    assert report["issue_count"] >= 1
    assert any(item["issue"] == "missing_evidence" for item in report["issues"])
    assert database.read_bytes() == before
    assert write_audit(report, tmp_path / "audit.json").is_file()


def test_sql_schema_creates_separate_tables_in_a_disposable_db() -> None:
    """Schema DDL is valid SQLite and never touches the production database."""
    connection = sqlite3.connect(":memory:")
    try:
        for statement in CREATE_TABLE_STATEMENTS:
            connection.execute(statement)
        for statement in CREATE_INDEX_STATEMENTS:
            connection.execute(statement)
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {"taxon_mentions", "occurrence_evidence", "value_observations"} <= tables
        assert "measurements" not in tables
    finally:
        connection.close()
