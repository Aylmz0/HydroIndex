"""Tests for the compact flagship bundle builder (issue #28)."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

import pytest
from hydroindex_extract.bibliography_enrichment import (
    ENRICHMENT_SCHEMA,
    BibliographyEnrichmentError,
    load_bibliography_enrichment,
)
from hydroindex_extract.bundle import (
    DEFAULT_MAX_BYTES,
    FLAGSHIP_IDS,
    BundleGateError,
    build_bundle,
)
from hydroindex_extract.bundle_cli import main as bundle_main

DDL = """
CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, type TEXT);
CREATE TABLE water_body_aliases (id INTEGER PRIMARY KEY, water_body_id INTEGER,
    alias TEXT, alias_type TEXT, lang TEXT, first_seen_year INTEGER);
CREATE TABLE journals (id INTEGER PRIMARY KEY, short_name TEXT, name TEXT,
    article_count INTEGER);
CREATE TABLE articles (id INTEGER PRIMARY KEY, journal_id INTEGER, title TEXT,
    doi TEXT, publication_date TEXT, journal_title TEXT, volume TEXT,
    issue TEXT, oai_identifier TEXT, "references" TEXT);
CREATE TABLE authors (id INTEGER PRIMARY KEY, article_id INTEGER, name TEXT);
CREATE TABLE species (id INTEGER PRIMARY KEY, scientific_name TEXT, taxon_id TEXT,
    source TEXT);
CREATE TABLE paper_species (id INTEGER PRIMARY KEY, paper_id INTEGER,
    species_id INTEGER, water_body_id INTEGER, page_no INTEGER, quote TEXT);
CREATE TABLE paper_water_body (id INTEGER PRIMARY KEY, paper_id INTEGER,
    water_body_id INTEGER, mention_text TEXT, page_no INTEGER,
    extraction_method TEXT);
CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,
    water_body_id INTEGER, property_key TEXT, value REAL, unit_si TEXT,
    value_si REAL, page_no INTEGER, quote_span TEXT, extraction_method TEXT);
CREATE VIRTUAL TABLE articles_fts USING fts5(title);
"""


def _fixture_db(path: Path, *, poisoned: bool = False, missing_volume: bool = False) -> Path:
    conn = sqlite3.connect(path)
    conn.executescript(DDL)
    conn.executemany(
        "INSERT INTO water_bodies VALUES (?, ?, ?)",
        [
            (1, "Van Gölü", "lake"),
            (4, "Eğirdir Gölü", "lake"),
            (17, "Salda Gölü", "lake"),
            (99, "Other Lake", "lake"),
        ],
    )
    conn.execute("INSERT INTO water_body_aliases VALUES (1, 1, 'Van Lake', 'exonym', 'en', 2020)")
    conn.execute(
        "INSERT INTO water_body_aliases VALUES (2, 99, 'Other Alias', 'exonym', 'en', 2020)"
    )
    conn.execute("INSERT INTO journals VALUES (7, 'vanj', 'Van Journal', 3)")
    # Paper 10: flagship-linked, complete bibliography (no DOI, OAI gives URL).
    # Paper 11: non-flagship only. Paper 12: flagship only via gold traits.
    conn.executemany(
        "INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                10,
                7,
                "Van su çalışması",
                None,
                "2020-03-01",
                "Van Journal",
                None if missing_volume else "5",
                "2",
                "oai:dergipark.org.tr:article/10",
                None,
            ),
            (
                11,
                7,
                "Other lake paper",
                "10.1000/other",
                "2021-01-01",
                "Van Journal",
                "6",
                "1",
                "oai:dergipark.org.tr:article/11",
                None,
            ),
            (
                12,
                7,
                "Salda trait paper",
                None,
                "2022-05-01",
                "Van Journal",
                "7",
                "1",
                "oai:dergipark.org.tr:article/12",
                None,
            ),
        ],
    )
    conn.executemany(
        "INSERT INTO authors VALUES (?, ?, ?)",
        [(1, 10, "Ayşe Yılmaz"), (2, 11, "Mehmet Demir"), (3, 12, "Fatma Kaya")],
    )
    quote = "" if poisoned else "gölün alanı 3755 km2 olarak ölçülmüştür"
    conn.executemany(
        "INSERT INTO measurements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 10, 1, "area_km2", 3755.0, "km2", 3755.0, 3, quote, "pattern-v1"),
            (2, 11, 99, "area_km2", 10.0, "km2", 10.0, 2, "other quote", "pattern-v1"),
        ],
    )
    conn.executemany(
        "INSERT INTO paper_water_body VALUES (?, ?, ?, ?, ?, ?)",
        [
            (1, 10, 4, "Eğirdir Gölü", 5, "dict-full"),
            (2, 11, 99, "Other Lake", 1, "dict-full"),
        ],
    )
    conn.execute("INSERT INTO species VALUES (100, 'Alburnus tarichi', 'gbif:123', 'gbif')")
    conn.execute("INSERT INTO species VALUES (101, 'Other species', 'gbif:999', 'gbif')")
    conn.executemany(
        "INSERT INTO paper_species VALUES (?, ?, ?, ?, ?, ?)",
        [(1, 10, 100, 1, 7, "Van Gölü pelajik balık"), (2, 11, 101, 99, 1, "other")],
    )
    conn.execute("INSERT INTO articles_fts (title) VALUES ('su')")
    conn.commit()
    conn.close()
    return path


def _fixture_gold(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    features = [
        {
            "feature_id": "f1",
            "water_body_id": 1,
            "paper_id": 10,
            "page_no": 3,
            "quote_span": "zeta alanı",
            "extraction_method": "pattern-v1",
            "feature_key": "area_km2",
        },
        {
            "feature_id": "f2",
            "water_body_id": 99,
            "paper_id": 11,
            "page_no": 1,
            "quote_span": "other",
            "extraction_method": "pattern-v1",
            "feature_key": "area_km2",
        },
    ]
    traits = [
        {
            "trait_id": "t1",
            "water_body_id": 17,
            "paper_id": 12,
            "page_no": 2,
            "quote_span": "Salda derinliği",
            "extraction_method": "pattern-v1",
        },
    ]
    occurrences = [
        {
            "occurrence_id": "gbif-1",
            "water_body_id": 4,
            "source": "GBIF",
            "scientific_name": "Alburnus tarichi",
        },
        {
            "occurrence_id": "gbif-2",
            "water_body_id": 99,
            "source": "GBIF",
            "scientific_name": "Other",
        },
    ]
    for name, rows in (
        ("features.jsonl", features),
        ("traits.jsonl", traits),
        ("occurrences.jsonl", occurrences),
    ):
        (path / name).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
            encoding="utf-8",
        )
    return path


def _build(
    tmp_path: Path,
    *,
    poisoned: bool = False,
    max_bytes: int = 100 * 1024 * 1024,
    missing_volume: bool = False,
    enrichment_path: Path | None = None,
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    db = _fixture_db(tmp_path / "src.sqlite", poisoned=poisoned, missing_volume=missing_volume)
    gold = _fixture_gold(tmp_path / "gold")
    return build_bundle(
        db_path=db,
        gold_dir=gold,
        output_dir=tmp_path / "bundle",
        max_bytes=max_bytes,
        enrichment_path=enrichment_path,
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_build_bundle_subset_fts_absence_and_manifest(tmp_path: Path) -> None:
    result = _build(tmp_path)
    assert result.gate_status == "PASS"
    out_db = result.output_dir / "compact.sqlite"
    conn = sqlite3.connect(f"file:{out_db.resolve()}?mode=ro", uri=True)
    try:
        assert [r[0] for r in conn.execute("SELECT id FROM water_bodies ORDER BY id")] == [1, 4, 17]
        assert [r[0] for r in conn.execute("SELECT id FROM articles ORDER BY id")] == [10, 12]
        assert conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM paper_species").fetchone()[0] == 1
        assert [r[0] for r in conn.execute("SELECT id FROM species ORDER BY id")] == [100]
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not any("fts" in n.lower() for n in names)
    finally:
        conn.close()

    gold_features = [
        json.loads(line)
        for line in (result.output_dir / "data/gold/features.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    assert [r["feature_id"] for r in gold_features] == ["f1"]
    gold_traits = [
        json.loads(line)
        for line in (result.output_dir / "data/gold/traits.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    assert [r["water_body_id"] for r in gold_traits] == [17]

    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["status"] == "PASS"
    assert manifest["size_cap"]["status"] == "PASS"
    assert manifest["total_bundle_size_bytes"] == result.total_bytes
    assert result.total_bytes <= 100 * 1024 * 1024
    meas_entries = [r for r in manifest["rows"] if r["source_table"] == "measurements"]
    assert len(meas_entries) == 1
    entry = meas_entries[0]
    assert entry["paper_id"] == 10
    assert entry["page_no"] == 3
    assert entry["quote_span"]
    assert entry["extraction_method"] == "pattern-v1"
    bib = entry["bibliography"]
    assert bib["authors"] == ["Ayşe Yılmaz"]
    assert bib["year"] == 2020
    assert bib["title"] == "Van su çalışması"
    assert bib["journal"] == "Van Journal"
    assert bib["volume"] == "5"
    assert bib["issue"] == "2"
    assert bib["dergipark_url"] == "https://dergipark.org.tr/tr/pub/vanj/article/10"
    occ = [r for r in manifest["rows"] if r["source_table"] == "gold/occurrences.jsonl"]
    assert len(occ) == 1
    assert occ[0]["source"] == "GBIF"
    file_hashes = {f["path"]: f["sha256"] for f in manifest["files"]}
    assert file_hashes["compact.sqlite"] == _sha256(out_db)
    assert result.manifest_sha256 == _sha256(result.manifest_path)
    assert (result.output_dir / "README.md").is_file()


def test_manifest_gate_fails_on_poisoned_row(tmp_path: Path) -> None:
    with pytest.raises(BundleGateError) as excinfo:
        _build(tmp_path, poisoned=True)
    result = excinfo.value.result
    assert result.gate_status == "FAIL"
    assert result.violations
    assert "quote_span" in result.violations[0]["missing"]
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["status"] == "FAIL"
    assert manifest["size_cap"]["status"] == "PASS"
    # CLI surfaces the same failure as a non-zero exit (2).
    db = tmp_path / "src.sqlite"
    gold = tmp_path / "gold"
    code = bundle_main(
        [
            "--db",
            str(db),
            "--gold-dir",
            str(gold),
            "--output-dir",
            str(tmp_path / "bundle-cli"),
            "--body-ids",
            "1,4,17",
        ]
    )
    assert code == 2


def test_size_cap_fails(tmp_path: Path) -> None:
    with pytest.raises(BundleGateError):
        _build(tmp_path, max_bytes=1)


def test_bundle_is_deterministic(tmp_path: Path) -> None:
    first = _build(tmp_path / "a")
    second = _build(tmp_path / "b")
    assert _sha256(first.output_dir / "compact.sqlite") == _sha256(
        second.output_dir / "compact.sqlite"
    )
    assert first.manifest_sha256 == second.manifest_sha256


def test_cli_passes_on_clean_fixture(tmp_path: Path) -> None:
    db = _fixture_db(tmp_path / "src.sqlite")
    gold = _fixture_gold(tmp_path / "gold")
    code = bundle_main(
        ["--db", str(db), "--gold-dir", str(gold), "--output-dir", str(tmp_path / "bundle")]
    )
    assert code == 0


def _write_custom_overlay(
    tmp_path: Path,
    payload: dict,
    *,
    tamper: bool = False,
) -> Path:
    path = tmp_path / "custom-overlay.json"
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    path.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    if tamper:
        path.write_text(raw + " ", encoding="utf-8")
    return path


def _field(value: object, *, source: str = "dergipark_oai") -> dict:
    return {
        "value": value,
        "source": source,
        "url": "https://dergipark.org.tr/api/public/oai/?verb=GetRecord",
        "retrieved_at": "2026-12-27T00:00:00Z",
        "raw": f"source literal {value}",
    }


def _paper10_overlay(*, fields: dict | None = None, waiver: dict | None = None) -> dict:
    record = {
        "doi": None,
        "oai_identifier": "oai:dergipark.org.tr:article/10",
        "journal": "Van Journal",
        "fields": fields if fields is not None else {"volume": _field("5")},
    }
    if waiver is not None:
        record["volume_waiver"] = waiver
    return {
        "schema": ENRICHMENT_SCHEMA,
        "generated_at": "2026-12-27T00:00:00Z",
        "volumeless_journals": {},
        "records": {"10": record},
    }


def test_unenriched_missing_volume_still_fails_gate(tmp_path: Path) -> None:
    empty = _write_custom_overlay(
        tmp_path,
        {
            "schema": ENRICHMENT_SCHEMA,
            "generated_at": "2026-12-27T00:00:00Z",
            "volumeless_journals": {},
            "records": {},
        },
    )
    with pytest.raises(BundleGateError) as excinfo:
        _build(tmp_path / "bundle", missing_volume=True, enrichment_path=empty)
    result = excinfo.value.result
    assert result.gate_status == "FAIL"
    assert any("volume" in item["missing"] for item in result.violations)


def test_enrichment_fills_missing_fields_and_compact_articles(tmp_path: Path) -> None:
    overlay = _write_custom_overlay(
        tmp_path,
        _paper10_overlay(
            fields={
                "year": _field(2020, source="dergipark_oai"),
                "volume": _field("5", source="dergipark_oai"),
                "issue": _field("2", source="dergipark_oai"),
            }
        ),
    )
    # Paper 10 already has year/issue in the fixture, so only volume is missing;
    # matching values are allowed and counted as enrichment only when applied.
    result = _build(tmp_path, missing_volume=True, enrichment_path=overlay)
    assert result.gate_status == "PASS"
    assert result.enrichment_sha256
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["violation_count"] == 0
    assert manifest["bibliography_enrichment"]["sha256"] == result.enrichment_sha256
    assert manifest["bibliography_enrichment"]["applied_paper_ids"] == [10]
    entry = next(
        row
        for row in manifest["rows"]
        if row["source_table"] == "measurements" and row["paper_id"] == 10
    )
    assert entry["bibliography"]["volume"] == "5"
    assert entry["bibliography"]["enrichment_fields"] == ["volume"]
    conn = sqlite3.connect(result.output_dir / "compact.sqlite")
    try:
        row = conn.execute(
            "SELECT volume, issue, publication_date FROM articles WHERE id = 10"
        ).fetchone()
        assert row == ("5", "2", "2020-03-01")
        assert conn.execute("SELECT COUNT(*) FROM articles WHERE id = 11").fetchone()[0] == 0
    finally:
        conn.close()


def test_allowlisted_volume_waiver_passes_with_audit_evidence(tmp_path: Path) -> None:
    journal_entry = {
        "journal": "Van Journal",
        "status": "volume_not_applicable",
        "justification": "Live article metadata carries issue but no volume.",
        "evidence_urls": ["https://dergipark.org.tr/tr/pub/vanj/article/10"],
        "verified_at": "2026-12-27",
    }
    waiver = {
        "journal_key": "vanj",
        "status": "volume_not_applicable",
        "evidence_url": "https://dergipark.org.tr/tr/pub/vanj/article/10",
        "justification": "Publisher article metadata omits citation_volume.",
    }
    payload = _paper10_overlay(fields={}, waiver=waiver)
    payload["volumeless_journals"] = {"vanj": journal_entry}
    overlay = _write_custom_overlay(tmp_path, payload)
    result = _build(tmp_path, missing_volume=True, enrichment_path=overlay)
    assert result.gate_status == "PASS"
    assert result.volume_waiver_paper_ids == [10]
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["violation_count"] == 0
    entry = next(
        row
        for row in manifest["rows"]
        if row["source_table"] == "measurements" and row["paper_id"] == 10
    )
    assert entry["bibliography"]["volume"] is None
    assert entry["bibliography"]["volume_waiver"]["status"] == "volume_not_applicable"
    assert entry["bibliography"]["volume_waiver"]["justification"]
    listed = manifest["bibliography_enrichment"]["volumeless_journals"]
    assert listed[0]["key"] == "vanj"
    assert listed[0]["evidence_urls"]


def test_enrichment_identifier_mismatch_fails_closed(tmp_path: Path) -> None:
    payload = _paper10_overlay(fields={"volume": _field("5")})
    payload["records"]["10"]["doi"] = "10.1000/wrong-doi"
    overlay = _write_custom_overlay(tmp_path, payload)
    with pytest.raises(BibliographyEnrichmentError, match="DOI mismatch"):
        _build(tmp_path, missing_volume=True, enrichment_path=overlay)


def test_tampered_overlay_fails_build_and_cli(tmp_path: Path) -> None:
    overlay = _write_custom_overlay(
        tmp_path, _paper10_overlay(fields={"volume": _field("5")}), tamper=True
    )
    with pytest.raises(BibliographyEnrichmentError, match="SHA-256 mismatch"):
        _build(tmp_path, missing_volume=True, enrichment_path=overlay)
    cli_dir = tmp_path / "cli"
    cli_dir.mkdir()
    db = _fixture_db(cli_dir / "src.sqlite", missing_volume=True)
    gold = _fixture_gold(cli_dir / "gold")
    code = bundle_main(
        [
            "--db",
            str(db),
            "--gold-dir",
            str(gold),
            "--output-dir",
            str(cli_dir / "bundle-cli"),
            "--enrichment-overlay",
            str(overlay),
        ]
    )
    assert code == 1


def test_cli_with_custom_enrichment_overlay_exits_zero(tmp_path: Path) -> None:
    overlay = _write_custom_overlay(tmp_path, _paper10_overlay(fields={"volume": _field("5")}))
    db = _fixture_db(tmp_path / "src.sqlite", missing_volume=True)
    gold = _fixture_gold(tmp_path / "gold")
    code = bundle_main(
        [
            "--db",
            str(db),
            "--gold-dir",
            str(gold),
            "--output-dir",
            str(tmp_path / "bundle-cli"),
            "--enrichment-overlay",
            str(overlay),
        ]
    )
    assert code == 0


def test_non_flagship_paper_is_not_affected_by_overlay(tmp_path: Path) -> None:
    payload = _paper10_overlay()
    # Overlay record for non-flagship paper 11 must not be applied or selected.
    payload["records"]["11"] = {
        "doi": "10.1000/other",
        "oai_identifier": "oai:dergipark.org.tr:article/11",
        "journal": "Van Journal",
        "fields": {"volume": _field("6")},
    }
    overlay = _write_custom_overlay(tmp_path, payload)
    result = _build(tmp_path, enrichment_path=overlay)
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["status"] == "PASS"
    assert all(row["paper_id"] != 11 for row in manifest["rows"])
    assert result.enrichment_applied_paper_ids == []


def _primary_db() -> Path | None:
    override = os.environ.get("HYDROINDEX_PRIMARY_DB")
    candidates = [
        Path(override) if override else None,
        Path(__file__).resolve().parents[3] / "data" / "HydroIndex.sqlite",
    ]
    for path in candidates:
        if path is not None and path.is_file():
            return path
    return None


@pytest.mark.skipif(_primary_db() is None, reason="local HydroIndex.sqlite not present")
def test_expanded_flagship_bundle_passes_on_primary_db(tmp_path: Path) -> None:
    db = _primary_db()
    assert db is not None
    gold = Path(__file__).resolve().parents[3] / "data" / "gold" / "habitat"
    result = build_bundle(
        db_path=db,
        gold_dir=gold,
        output_dir=tmp_path / "expanded-bundle",
        flagship_ids=FLAGSHIP_IDS,
        max_bytes=DEFAULT_MAX_BYTES,
    )
    assert len(FLAGSHIP_IDS) == 35
    assert result.gate_status == "PASS"
    manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert manifest["gate"]["status"] == "PASS"
    assert manifest["gate"]["violation_count"] == 0
    assert manifest["size_cap"]["status"] == "PASS"
    assert manifest["size_cap"]["limit_bytes"] == DEFAULT_MAX_BYTES == 384 * 1024 * 1024
    assert "268 MiB" in manifest["size_cap"]["rationale"]
    assert "133.7 MB" in manifest["size_cap"]["rationale"]
    assert manifest["total_bundle_size_bytes"] <= manifest["size_cap"]["limit_bytes"]
    enrichment = load_bibliography_enrichment()
    assert manifest["bibliography_enrichment"]["sha256"] == enrichment.sha256
    assert manifest["bibliography_enrichment"]["applied_paper_ids"]
    assert manifest["bibliography_enrichment"]["volume_waiver_paper_ids"]
    assert manifest["bibliography_enrichment"]["issue_waiver_paper_ids"]
    conn = sqlite3.connect(f"file:{result.output_dir / 'compact.sqlite'}?mode=ro", uri=True)
    try:
        assert conn.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] > 0
        enriched_row = conn.execute(
            "SELECT publication_date, volume, issue FROM articles WHERE id = 107086"
        ).fetchone()
        assert enriched_row is not None
        assert enriched_row == ("2018", "11", "1")
    finally:
        conn.close()
