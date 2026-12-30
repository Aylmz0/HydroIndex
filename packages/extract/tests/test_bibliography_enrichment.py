"""Tests for the bibliography enrichment overlay and its validation gates."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest
from hydroindex_extract.bibliography_enrichment import (
    DEFAULT_OVERLAY_PATH,
    ENRICHMENT_SCHEMA,
    BibliographyEnrichmentError,
    load_bibliography_enrichment,
    parse_enrichment_overlay,
)
from hydroindex_extract.bibliography_enrichment_refresh import (
    build_overlay,
    parse_article_issue_link,
    parse_article_meta,
    parse_oai_dc,
    write_overlay,
)

RETRIEVED_AT = "2026-12-27T00:00:00Z"


def _field(value: object, *, source: str = "crossref") -> dict:
    return {
        "value": value,
        "source": source,
        "url": "https://api.crossref.org/works/10.1000/demo",
        "retrieved_at": RETRIEVED_AT,
        "raw": f"demo raw value {value}",
    }


def _overlay_payload(
    *,
    records: dict | None = None,
    journals: dict | None = None,
) -> dict:
    return {
        "schema": ENRICHMENT_SCHEMA,
        "generated_at": RETRIEVED_AT,
        "volumeless_journals": journals or {},
        "records": records or {},
    }


def _write_overlay(
    tmp_path: Path,
    payload: dict,
    *,
    tamper_after_sha: bool = False,
    missing_sidecar: bool = False,
) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "overlay.json"
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    path.write_text(raw, encoding="utf-8")
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    if not missing_sidecar:
        path.with_name(path.name + ".sha256").write_text(
            f"{digest}  {path.name}\n", encoding="utf-8"
        )
    if tamper_after_sha:
        path.write_text(raw.replace("2026", "2025", 1), encoding="utf-8")
    return path


def test_committed_overlay_loads_and_matches_sidecar() -> None:
    enrichment = load_bibliography_enrichment()
    assert enrichment.path == DEFAULT_OVERLAY_PATH
    assert enrichment.records
    raw = DEFAULT_OVERLAY_PATH.read_bytes()
    assert enrichment.sha256 == hashlib.sha256(raw).hexdigest()
    sidecar = DEFAULT_OVERLAY_PATH.with_name(DEFAULT_OVERLAY_PATH.name + ".sha256")
    assert sidecar.is_file()
    # Every committed record carries source URL, timestamp and raw evidence.
    for record in enrichment.records.values():
        assert record.oai_identifier.startswith(
            ("oai:dergipark.org.tr:article/", "oai:dergipark.org.tr:record/")
        )
        for field in record.fields.values():
            assert field.url.startswith("https://")
            assert field.retrieved_at == RETRIEVED_AT or field.retrieved_at.endswith("Z")
            assert field.raw


def test_overlay_sha_mismatch_fails_closed(tmp_path: Path) -> None:
    path = _write_overlay(tmp_path, _overlay_payload(), tamper_after_sha=True)
    with pytest.raises(BibliographyEnrichmentError, match="SHA-256 mismatch"):
        load_bibliography_enrichment(path)


def test_overlay_missing_sidecar_or_file_fails_closed(tmp_path: Path) -> None:
    path = _write_overlay(tmp_path, _overlay_payload(), missing_sidecar=True)
    with pytest.raises(BibliographyEnrichmentError, match="SHA-256 file unreadable"):
        load_bibliography_enrichment(path)
    with pytest.raises(BibliographyEnrichmentError, match="overlay unreadable"):
        load_bibliography_enrichment(tmp_path / "missing.json")


def test_overlay_rejects_fabricated_or_incomplete_fields(tmp_path: Path) -> None:
    base_record = {
        "doi": "10.1000/demo",
        "oai_identifier": "oai:dergipark.org.tr:article/1",
        "journal": "Demo Journal",
        "fields": {"volume": _field("12")},
    }
    bad_payloads = [
        # Placeholder zero volume is never accepted as real metadata.
        _overlay_payload(records={"1": {**base_record, "fields": {"volume": _field("0")}}}),
        # A year must be an integer, not a guessed string.
        _overlay_payload(records={"1": {**base_record, "fields": {"year": _field("2024")}}}),
        # No source URL / timestamp / raw evidence means no enrichment.
        _overlay_payload(
            records={
                "1": {
                    **base_record,
                    "fields": {"volume": {**_field("12"), "url": "http://insecure"}},
                }
            }
        ),
        _overlay_payload(
            records={
                "1": {
                    **base_record,
                    "fields": {"volume": {**_field("12"), "retrieved_at": "2026-12-27"}},
                }
            }
        ),
        _overlay_payload(
            records={"1": {**base_record, "fields": {"volume": {**_field("12"), "raw": ""}}}}
        ),
        _overlay_payload(records={"1": {**base_record, "fields": {}}}),
    ]
    for index, payload in enumerate(bad_payloads):
        path = _write_overlay(tmp_path / str(index), payload)
        with pytest.raises(BibliographyEnrichmentError):
            load_bibliography_enrichment(path)


def test_volume_waiver_requires_allowlist_and_evidence(tmp_path: Path) -> None:
    record = {
        "doi": None,
        "oai_identifier": "oai:dergipark.org.tr:article/1",
        "journal": "Continuous Journal",
        "fields": {"year": _field(2024), "issue": _field("2", source="dergipark_oai")},
    }
    waiver = {
        "journal_key": "continuous",
        "status": "volume_not_applicable",
        "evidence_url": "https://dergipark.org.tr/tr/pub/continuous/article/1",
        "justification": "Publisher article metadata omits citation_volume.",
    }
    # Waiver without allowlist entry fails closed.
    without_allowlist = _write_overlay(
        tmp_path / "a", _overlay_payload(records={"1": {**record, "volume_waiver": waiver}})
    )
    with pytest.raises(BibliographyEnrichmentError, match="allowlist"):
        load_bibliography_enrichment(without_allowlist)

    # Journal mismatch between record and allowlist fails closed.
    mismatched = _write_overlay(
        tmp_path / "b",
        _overlay_payload(
            records={"1": {**record, "volume_waiver": waiver}},
            journals={
                "continuous": {
                    "journal": "Different Journal",
                    "status": "volume_not_applicable",
                    "justification": "Verified live without volume.",
                    "evidence_urls": ["https://dergipark.org.tr/tr/pub/continuous/archive"],
                    "verified_at": "2026-12-27",
                }
            },
        ),
    )
    with pytest.raises(BibliographyEnrichmentError, match="does not match allowlisted"):
        load_bibliography_enrichment(mismatched)

    # Valid evidence-backed waiver loads; no blanket status accepted.
    valid = _write_overlay(
        tmp_path / "c",
        _overlay_payload(
            records={"1": {**record, "volume_waiver": waiver}},
            journals={
                "continuous": {
                    "journal": "Continuous Journal",
                    "status": "volume_not_applicable",
                    "justification": "Verified live without volume.",
                    "evidence_urls": ["https://dergipark.org.tr/tr/pub/continuous/article/1"],
                    "verified_at": "2026-12-27",
                }
            },
        ),
    )
    loaded = load_bibliography_enrichment(valid)
    assert loaded.records[1].volume_waiver is not None
    assert loaded.volumeless_journals["continuous"].status == "volume_not_applicable"

    bad_status = _write_overlay(
        tmp_path / "d",
        _overlay_payload(
            records={"1": {**record, "volume_waiver": {**waiver, "status": "waived"}}},
            journals={
                "continuous": {
                    "journal": "Continuous Journal",
                    "status": "volume_not_applicable",
                    "justification": "Verified live without volume.",
                    "evidence_urls": ["https://dergipark.org.tr/tr/pub/continuous/article/1"],
                    "verified_at": "2026-12-27",
                }
            },
        ),
    )
    with pytest.raises(BibliographyEnrichmentError, match="status"):
        load_bibliography_enrichment(bad_status)


def test_issue_waiver_requires_allowlist_and_is_not_combined(tmp_path: Path) -> None:
    record = {
        "doi": None,
        "oai_identifier": "oai:dergipark.org.tr:article/2",
        "journal": "Volume Only Journal",
        "fields": {"year": _field(2024), "volume": _field("11")},
        "issue_waiver": {
            "journal_key": "volumeonly",
            "status": "issue_not_applicable",
            "evidence_url": "https://dergipark.org.tr/tr/pub/volumeonly/archive",
            "justification": "Archive issue label carries volume but no issue number.",
        },
    }
    volume_only = {
        "volumeonly": {
            "journal": "Volume Only Journal",
            "status": "issue_not_applicable",
            "justification": "Live archive issue labels are volume-only.",
            "evidence_urls": ["https://dergipark.org.tr/tr/pub/volumeonly/archive"],
            "verified_at": "2026-12-27",
        }
    }
    valid_payload = _overlay_payload(records={"2": record})
    valid_payload["issue_not_applicable_journals"] = volume_only
    loaded = load_bibliography_enrichment(_write_overlay(tmp_path / "a", valid_payload))
    assert loaded.records[2].issue_waiver is not None
    assert loaded.issue_not_applicable_journals["volumeonly"].status == "issue_not_applicable"

    no_allowlist = _write_overlay(tmp_path / "b", _overlay_payload(records={"2": record}))
    with pytest.raises(BibliographyEnrichmentError, match="allowlist"):
        load_bibliography_enrichment(no_allowlist)

    both = _overlay_payload(
        records={
            "2": {
                **record,
                "fields": {"year": _field(2024)},
                "volume_waiver": {
                    "journal_key": "volumeonly",
                    "status": "volume_not_applicable",
                    "evidence_url": "https://dergipark.org.tr/tr/pub/volumeonly/archive",
                    "justification": "Not allowed together.",
                },
            }
        }
    )
    both["issue_not_applicable_journals"] = volume_only
    both["volumeless_journals"] = {
        "volumeonly": {
            **volume_only["volumeonly"],
            "status": "volume_not_applicable",
        }
    }
    with pytest.raises(BibliographyEnrichmentError, match="both volume and issue"):
        load_bibliography_enrichment(_write_overlay(tmp_path / "c", both))


def test_parse_requires_exact_pinned_sha() -> None:
    raw = (json.dumps(_overlay_payload(), sort_keys=True) + "\n").encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    enrichment = parse_enrichment_overlay(raw, expected_sha256=digest, path=Path("overlay.json"))
    assert enrichment.sha256 == digest
    with pytest.raises(BibliographyEnrichmentError, match="SHA-256 mismatch"):
        parse_enrichment_overlay(raw, expected_sha256="0" * 64, path=Path("overlay.json"))


def test_copied_overlay_without_sidecar_fails(tmp_path: Path) -> None:
    target = tmp_path / "copied.json"
    shutil.copy(DEFAULT_OVERLAY_PATH, target)
    with pytest.raises(BibliographyEnrichmentError):
        load_bibliography_enrichment(target)


def _refresh_fixture(tmp_path: Path) -> tuple[Path, Path]:
    db = tmp_path / "refresh.sqlite"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE journals (id INTEGER PRIMARY KEY, short_name TEXT, name TEXT,
            article_count INTEGER);
        CREATE TABLE articles (id INTEGER PRIMARY KEY, journal_id INTEGER, title TEXT,
            doi TEXT, publication_date TEXT, journal_title TEXT, volume TEXT,
            issue TEXT, oai_identifier TEXT, "references" TEXT);
        CREATE TABLE authors (id INTEGER PRIMARY KEY, article_id INTEGER, name TEXT);
        CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,
            water_body_id INTEGER, property_key TEXT, value REAL, unit_si TEXT,
            value_si REAL, page_no INTEGER, quote_span TEXT, extraction_method TEXT);
        """
    )
    conn.executemany(
        "INSERT INTO journals VALUES (?, ?, ?, ?)",
        [
            (7, "cont", "Continuous Journal", 2),
            (8, "norm", "Normal Journal", 1),
        ],
    )
    conn.executemany(
        "INSERT INTO articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                10,
                8,
                "Normal paper",
                "10.1000/demo",
                "",
                "Normal Journal",
                None,
                None,
                "oai:dergipark.org.tr:article/10",
                None,
            ),
            (
                11,
                7,
                "Continuous one",
                "",
                "",
                "Continuous Journal",
                None,
                "1",
                "oai:dergipark.org.tr:article/11",
                None,
            ),
            (
                12,
                7,
                "Continuous two",
                "",
                "",
                "Continuous Journal",
                None,
                "2",
                "oai:dergipark.org.tr:article/12",
                None,
            ),
        ],
    )
    conn.executemany(
        "INSERT INTO authors VALUES (?, ?, ?)",
        [(1, 10, "A"), (2, 11, "B"), (3, 12, "C")],
    )
    conn.executemany(
        "INSERT INTO measurements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (1, 10, 1, "area", 1.0, "km2", 1.0, 1, "quote", "pattern-v1"),
            (2, 11, 1, "area", 1.0, "km2", 1.0, 1, "quote", "pattern-v1"),
            (3, 12, 1, "area", 1.0, "km2", 1.0, 1, "quote", "pattern-v1"),
        ],
    )
    conn.commit()
    conn.close()
    gold = tmp_path / "gold"
    gold.mkdir()
    (gold / "features.jsonl").write_text("", encoding="utf-8")
    (gold / "traits.jsonl").write_text("", encoding="utf-8")
    return db, gold


def test_refresh_builds_overlay_with_crossref_and_verified_waiver(tmp_path: Path) -> None:
    db, gold = _refresh_fixture(tmp_path)
    article_meta = {
        10: {"citation_issue": "3", "citation_publication_date": "2021-04-01"},
        11: {"citation_issue": "1", "citation_publication_date": "2024-03-01"},
        12: {"citation_issue": "2", "citation_publication_date": "2025-05-01"},
    }
    issue_links = {
        10: "https://dergipark.org.tr/tr/pub/norm/issue/10",
        11: "https://dergipark.org.tr/tr/pub/cont/issue/1",
        12: "https://dergipark.org.tr/tr/pub/cont/issue/2",
    }

    def fake_crossref(paper_id: int, doi: str) -> dict:
        assert paper_id == 10
        assert doi == "10.1000/demo"
        return {
            "status": 200,
            "url": f"https://api.crossref.org/works/{doi}",
            "fetched_at": "2026-12-27T00:00:00Z",
            "fields": {
                "volume": "12",
                "issue": "3",
                "published-print": {"date-parts": [[2021, 4, 1]]},
            },
        }

    def fake_oai(paper_id: int, oai_identifier: str) -> dict:
        return {
            "status": 200,
            "url": f"https://dergipark.org.tr/api/public/oai/?id={oai_identifier}",
            "fetched_at": "2026-12-27T00:00:00Z",
            "raw_fields": {"source": ["Continuous Journal No. 0"], "date": []},
        }

    def fake_article(paper_id: int, url: str) -> dict:
        return {
            "status": 200,
            "url": url,
            "fetched_at": "2026-12-27T00:00:00Z",
            "meta": article_meta[paper_id],
            "issue_url": issue_links[paper_id],
            "journal_short": "norm" if paper_id == 10 else "cont",
        }

    def fake_archive(journal_short: str) -> dict:
        assert journal_short == "cont"
        return {
            "status": 200,
            "url": f"https://dergipark.org.tr/tr/pub/{journal_short}/archive",
            "journal_short": journal_short,
            "fetched_at": "2026-12-27T00:00:00Z",
            "issue_labels": {"1": "Sayı: 1", "2": "Sayı: 2"},
        }

    overlay = build_overlay(
        db,
        gold,
        (1,),
        fetch_crossref=fake_crossref,
        fetch_oai=fake_oai,
        fetch_article=fake_article,
        fetch_archive=fake_archive,
        verified_at="2026-12-27",
    )
    assert overlay["schema"] == ENRICHMENT_SCHEMA
    assert set(overlay["records"]) == {"10", "11", "12"}
    assert overlay["records"]["10"]["fields"]["volume"]["source"] == "crossref"
    assert overlay["records"]["10"]["fields"]["year"]["value"] == 2021
    assert "volume_waiver" not in overlay["records"]["10"]
    for paper_id in ("11", "12"):
        record = overlay["records"][paper_id]
        assert record["fields"]["year"]["source"] == "dergipark_article"
        assert record["volume_waiver"]["status"] == "volume_not_applicable"
        assert record["volume_waiver"]["journal_key"] == "cont"
    allowlist = overlay["volumeless_journals"]
    assert set(allowlist) == {"cont"}
    assert len(allowlist["cont"]["evidence_urls"]) == 3
    assert "2 distinct issue labels" in allowlist["cont"]["justification"]

    output = tmp_path / "out" / "overlay.json"
    digest = write_overlay(overlay, output)
    loaded = load_bibliography_enrichment(output)
    assert loaded.sha256 == digest
    assert loaded.records[11].volume_waiver is not None
    assert write_overlay(overlay, output) == digest


def test_refresh_rejects_unverified_waiver(tmp_path: Path) -> None:
    db, gold = _refresh_fixture(tmp_path)

    def empty_crossref(paper_id: int, doi: str) -> dict:
        return {
            "status": 200,
            "url": "https://api.crossref.org/works/x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "fields": {
                "volume": "12",
                "issue": "3",
                "published-print": {"date-parts": [[2021, 4, 1]]},
            },
        }

    def empty_oai(paper_id: int, oai_identifier: str) -> dict:
        return {
            "status": 200,
            "url": "https://dergipark.org.tr/api/public/oai/?x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "raw_fields": {"source": [], "date": []},
        }

    def article(paper_id: int, url: str) -> dict:
        return {
            "status": 200,
            "url": url,
            "fetched_at": "2026-12-27T00:00:00Z",
            "meta": {
                "citation_issue": "1" if paper_id == 11 else "2",
                "citation_publication_date": "2024-03-01",
            },
            "issue_url": f"https://dergipark.org.tr/tr/pub/cont/issue/{paper_id}",
            "journal_short": "cont",
        }

    # The live archive labels still carry a volume, so no waiver is allowed.
    def archive_with_volume(journal_short: str) -> dict:
        return {
            "status": 200,
            "url": f"https://dergipark.org.tr/tr/pub/{journal_short}/archive",
            "fetched_at": "2026-12-27T00:00:00Z",
            "issue_labels": {
                "11": "Cilt: 5 Sayı: 1",
                "12": "Cilt: 5 Sayı: 2",
            },
        }

    overlay = build_overlay(
        db,
        gold,
        (1,),
        fetch_crossref=empty_crossref,
        fetch_oai=empty_oai,
        fetch_article=article,
        fetch_archive=archive_with_volume,
    )
    # Papers 11/12 got their real volume from the live archive label; paper 10
    # still has no metadata source and fails closed if it remains unresolved.
    assert overlay["records"]["11"]["fields"]["volume"]["raw"].startswith("archive issue label")
    assert "volume_waiver" not in overlay["records"]["11"]

    def archive_missing_issue(journal_short: str) -> dict:
        return {
            "status": 200,
            "url": f"https://dergipark.org.tr/tr/pub/{journal_short}/archive",
            "fetched_at": "2026-12-27T00:00:00Z",
            "issue_labels": {"other": "Sayı: 9"},
        }

    with pytest.raises(RuntimeError, match="does not verify volume absence"):
        build_overlay(
            db,
            gold,
            (1,),
            fetch_crossref=empty_crossref,
            fetch_oai=empty_oai,
            fetch_article=article,
            fetch_archive=archive_missing_issue,
        )


def test_refresh_issue_waiver_for_volume_only_journal(tmp_path: Path) -> None:
    db, gold = _refresh_fixture(tmp_path)
    conn = sqlite3.connect(db)
    conn.execute("UPDATE articles SET issue = NULL WHERE id IN (11, 12)")
    conn.commit()
    conn.close()

    def crossref(paper_id: int, doi: str) -> dict:
        return {
            "status": 200,
            "url": "https://api.crossref.org/works/x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "fields": {
                "volume": "12",
                "issue": "3",
                "published-print": {"date-parts": [[2021, 4, 1]]},
            },
        }

    def oai(paper_id: int, oai_identifier: str) -> dict:
        return {
            "status": 200,
            "url": "https://dergipark.org.tr/api/public/oai/?x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "raw_fields": {"source": [], "date": []},
        }

    def article(paper_id: int, url: str) -> dict:
        return {
            "status": 200,
            "url": url,
            "fetched_at": "2026-12-27T00:00:00Z",
            "meta": {"citation_publication_date": "2024-03-01"},
            "issue_url": f"https://dergipark.org.tr/tr/pub/cont/issue/{paper_id}",
            "journal_short": "cont",
        }

    def archive(journal_short: str) -> dict:
        return {
            "status": 200,
            "url": f"https://dergipark.org.tr/tr/pub/{journal_short}/archive",
            "fetched_at": "2026-12-27T00:00:00Z",
            "issue_labels": {"11": "Cilt: 5", "12": "Cilt: 5"},
        }

    overlay = build_overlay(
        db,
        gold,
        (1,),
        fetch_crossref=crossref,
        fetch_oai=oai,
        fetch_article=article,
        fetch_archive=archive,
    )
    assert overlay["issue_not_applicable_journals"]["cont"]["status"] == "issue_not_applicable"
    for paper_id in ("11", "12"):
        record = overlay["records"][paper_id]
        assert record["fields"]["volume"]["value"] == "5"
        assert "volume_waiver" not in record
        assert record["issue_waiver"]["status"] == "issue_not_applicable"
        assert record["issue_waiver"]["journal_key"] == "cont"


def test_parse_article_issue_link_selects_own_canonical_issue() -> None:
    html_text = (
        '<meta name="citation_abstract_html_url" '
        'content="https://dergipark.org.tr/tr/pub/tcd/article/1079628" />'
        '<meta name="citation_issue" content="80" />'
        '<meta name="citation_reference" content="Ref. https://dergipark.org.tr/tr/pub/'
        'tcd/issue/21271/228382 and /tr/pub/iucografya/issue/25073/264641" />'
        '<a href="/tr/pub/iucografya/issue/25073">Sayı: 28</a>'
        '<li class="citation-text"><a href="/tr/pub/tcd/issue/21271">Sayı: 28</a></li>'
        '<aside id="sidebar-container">'
        '<a href="/tr/pub/tcd/issue/69891">Sayı: 80, 2022</a>'
        "</aside>"
    )
    assert parse_article_issue_link(html_text, "tcd") == (
        "https://dergipark.org.tr/tr/pub/tcd/issue/69891",
        "tcd",
    )
    # Without an explicit slug the canonical article meta identifies the journal.
    assert parse_article_issue_link(html_text) == (
        "https://dergipark.org.tr/tr/pub/tcd/issue/69891",
        "tcd",
    )


def test_parse_article_issue_link_rejects_same_journal_reference_before_canonical() -> None:
    html_text = (
        '<meta name="citation_issue" content="80" />'
        '<a href="/tr/pub/tcd/issue/21271">Sayı: 28</a>'
        '<a href="/tr/pub/tcd/issue/69891">Sayı: 80</a>'
    )
    assert parse_article_issue_link(html_text, "tcd") == (
        "https://dergipark.org.tr/tr/pub/tcd/issue/69891",
        "tcd",
    )
    # Two conflicting own-journal candidates without label evidence fail closed.
    ambiguous = (
        '<a href="/tr/pub/tcd/issue/21271">Sayı: 28</a>'
        '<a href="/tr/pub/tcd/issue/69891">Sayı: 80</a>'
    )
    assert parse_article_issue_link(ambiguous, "tcd") == (None, None)


def test_refresh_rejects_archive_label_mismatching_citation_issue(tmp_path: Path) -> None:
    db, gold = _refresh_fixture(tmp_path)

    def crossref(paper_id: int, doi: str) -> dict:
        return {
            "status": 200,
            "url": "https://api.crossref.org/works/x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "fields": {
                "volume": "12",
                "issue": "3",
                "published-print": {"date-parts": [[2021, 4, 1]]},
            },
        }

    def oai(paper_id: int, oai_identifier: str) -> dict:
        return {
            "status": 200,
            "url": "https://dergipark.org.tr/api/public/oai/?x",
            "fetched_at": "2026-12-27T00:00:00Z",
            "raw_fields": {"source": [], "date": []},
        }

    def article(paper_id: int, url: str) -> dict:
        return {
            "status": 200,
            "url": url,
            "fetched_at": "2026-12-27T00:00:00Z",
            "meta": {
                "citation_issue": "1" if paper_id == 11 else "2",
                "citation_publication_date": "2024-03-01",
            },
            "issue_url": f"https://dergipark.org.tr/tr/pub/cont/issue/{paper_id}",
            "journal_short": "cont",
        }

    def archive(paper_id: str) -> dict:
        return {
            "status": 200,
            "url": "https://dergipark.org.tr/tr/pub/cont/archive",
            "fetched_at": "2026-12-27T00:00:00Z",
            "issue_labels": {"11": "Sayı: 28", "12": "Sayı: 29"},
        }

    with pytest.raises(RuntimeError, match="does not match citation_issue"):
        build_overlay(
            db,
            gold,
            (1,),
            fetch_crossref=crossref,
            fetch_oai=oai,
            fetch_article=article,
            fetch_archive=archive,
        )


def test_metadata_parsers_are_fail_safe() -> None:
    html_text = (
        '<meta name="citation_journal_title" content="A &amp; B" />'
        '<meta name="citation_issue" content="7">'
        '<meta property="og:title" content="ignored">'
    )
    assert parse_article_meta(html_text) == {
        "citation_journal_title": "A & B",
        "citation_issue": "7",
    }
    xml_text = (
        "<OAI-PMH><record><dc:source>Journal & bad, No. 3</dc:source>"
        "<dc:date>2022-01-01</dc:date></record></OAI-PMH>"
    )
    parsed = parse_oai_dc(xml_text)
    assert parsed["source"] == ["Journal & bad, No. 3"]
    assert parsed["date"] == ["2022-01-01"]
