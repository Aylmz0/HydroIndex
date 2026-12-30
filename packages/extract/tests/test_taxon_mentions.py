"""TDD tests for deterministic taxon-mention extraction (Faz H, PH.4)."""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hydroindex_core.gazetteer import WATER_BODIES
from hydroindex_core.match import VariantIndex, build_variants

_FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "van_taxon_mentions.json"


@pytest.fixture
def golden() -> dict:
    return json.loads(_FIXTURE_PATH.read_text(encoding="utf-8"))


@pytest.fixture
def stub_resolver(golden: dict):
    mapping = golden["stub_taxonomy"]

    def resolve(name: str) -> dict | None:
        return mapping.get(name)

    return resolve


def _van_body_index() -> VariantIndex:
    return build_variants(WATER_BODIES)


def test_extract_candidates_handles_nbsp_and_culinary_context() -> None:
    from hydroindex_extract.taxon_mentions import extract_candidates

    cands = extract_candidates(
        "Van Gölü kıyı şeridinde Notonecta\u00a0viridis Delcourt,1909 ve inci kefali yaşar."
    )
    queries = {c["query_name"] for c in cands}
    assert "Notonecta viridis" in queries
    assert "Alburnus tarichi" in queries

    culinary = extract_candidates("Akşam yemekte ızgara kefal lokantada servis edildi.")
    assert culinary == []


def test_disk_taxon_cache_enforces_bound_and_rejects_bad_ranks(
    tmp_path: Path, stub_resolver
) -> None:
    from hydroindex_extract.taxon_mentions import DiskTaxonCache

    calls: list[str] = []
    sleeps: list[float] = []

    def counting_resolver(name: str) -> dict | None:
        calls.append(name)
        return stub_resolver(name)

    cache = DiskTaxonCache(
        tmp_path / "cache.jsonl",
        resolver=counting_resolver,
        max_entries=3,
        sleep=sleeps.append,
    )
    assert cache.resolve("Do Baehr, 2009") is None
    assert cache.resolve("Russia") is None
    assert cache.resolve("Higher Only") is None
    assert "Do Baehr, 2009" not in calls

    first = cache.resolve("Alburnus tarichi")
    assert first is not None and first["taxon_id"] == "gbif:2361843"
    # Second resolve hits disk/memory cache without another resolver call
    assert cache.resolve("Alburnus tarichi") == first
    assert calls.count("Alburnus tarichi") == 1

    # Reload from disk persists cached record
    reloaded = DiskTaxonCache(
        tmp_path / "cache.jsonl",
        resolver=counting_resolver,
        max_entries=3,
        sleep=sleeps.append,
    )
    assert reloaded.resolve("Alburnus tarichi") == first
    assert calls.count("Alburnus tarichi") == 1

    # Third distinct entry fits cap (max_entries=3), fourth raises ValueError
    assert reloaded.resolve("Cyprinus carpio") is not None
    assert len(sleeps) >= 1 and all(s >= 2.0 for s in sleeps)
    with pytest.raises(ValueError, match="cache capacity"):
        reloaded.resolve("Larus armenicus")


def test_golden_van_cases_and_conflicting_presence_absence(
    tmp_path: Path, golden: dict, stub_resolver
) -> None:
    from hydroindex_extract.taxon_mentions import DiskTaxonCache, extract_page_mentions

    cache = DiskTaxonCache(tmp_path / "cache.jsonl", resolver=stub_resolver, sleep=lambda _: None)
    body_index = _van_body_index()

    all_accepted: list[dict] = []
    for case in golden["cases"]:
        accepted, quarantined = extract_page_mentions(
            paper_id=case["paper_id"],
            page_no=case["page_no"],
            page_text=case["text"],
            cache=cache,
            body_index=body_index,
            paper_body_ids=(1,),
        )
        assert quarantined == []
        names = [row["matched_name"] for row in accepted]
        assert sorted(names) == sorted(case["expected_taxa"]), case["id"]
        if case["expected_taxa"]:
            first = accepted[0]
            if "expected_mention_type" in case:
                assert first["mention_type"] == case["expected_mention_type"], case["id"]
            if "expected_zone" in case:
                assert first["habitat_zone"] == case["expected_zone"], case["id"]
            if "expected_link_scope" in case:
                assert first["link_scope"] == case["expected_link_scope"], case["id"]
        all_accepted.extend(accepted)

    # Conflicting presence & absence for Cyprinus carpio remain separate rows
    carp_rows = [r for r in all_accepted if r["matched_name"] == "Cyprinus carpio"]
    assert {r["mention_type"] for r in carp_rows} == {"absence", "introduced"}


def test_extract_is_deterministic(tmp_path: Path, golden: dict, stub_resolver) -> None:
    from hydroindex_extract.taxon_mentions import DiskTaxonCache, extract_page_mentions

    cache = DiskTaxonCache(tmp_path / "cache.jsonl", resolver=stub_resolver, sleep=lambda _: None)
    sample = golden["cases"][3]
    first = extract_page_mentions(
        paper_id=sample["paper_id"],
        page_no=sample["page_no"],
        page_text=sample["text"],
        cache=cache,
        body_index=_van_body_index(),
    )
    second = extract_page_mentions(
        paper_id=sample["paper_id"],
        page_no=sample["page_no"],
        page_text=sample["text"],
        cache=cache,
        body_index=_van_body_index(),
    )
    assert first == second


def test_stream_parquet_mentions_roundtrip(tmp_path: Path, golden: dict, stub_resolver) -> None:
    from hydroindex_extract.taxon_mentions import DiskTaxonCache, stream_parquet_mentions

    in_parquet = tmp_path / "pages.parquet"
    out_parquet = tmp_path / "taxon-mentions.parquet"
    quarantine_jsonl = tmp_path / "quarantine.jsonl"
    manifest_path = tmp_path / "taxon-mentions.manifest.json"

    rows = [
        {"paper_id": 270, "page_no": 1, "text": golden["cases"][0]["text"]},
        {"paper_id": 9003, "page_no": 5, "text": golden["cases"][7]["text"]},
        {"paper_id": 9999, "page_no": 0, "text": golden["cases"][0]["text"]},  # invalid page_no
    ]
    pq.write_table(pa.Table.from_pylist(rows), in_parquet)

    cache = DiskTaxonCache(tmp_path / "cache.jsonl", resolver=stub_resolver, sleep=lambda _: None)
    manifest = stream_parquet_mentions(
        in_parquet,
        out_parquet,
        quarantine_jsonl,
        manifest_path,
        cache=cache,
        body_index=_van_body_index(),
        paper_bodies_by_paper={"270": (1,), "9003": (1,), "9999": (1,)},
        batch_size=2,
    )

    assert manifest["accepted_count"] == 2
    assert manifest["quarantined_count"] == 1
    assert out_parquet.is_file() and manifest_path.is_file()
    out_rows = pq.read_table(out_parquet).to_pylist()
    assert len(out_rows) == 2
    assert {r["mention_type"] for r in out_rows} == {"presence", "absence"}
    q_lines = quarantine_jsonl.read_text(encoding="utf-8").strip().splitlines()
    assert len(q_lines) == 1
    assert "incomplete_paper_evidence" in json.loads(q_lines[0])["issues"]


def test_multi_body_page_disambiguates_using_local_context(tmp_path: Path, stub_resolver) -> None:
    from hydroindex_extract.taxon_mentions import DiskTaxonCache, extract_page_mentions

    cache = DiskTaxonCache(tmp_path / "cache.jsonl", resolver=stub_resolver, sleep=lambda _: None)
    body_index = _van_body_index()
    padding = " Ek analizler ve ölçümler ayrıntılı biçimde raporlanmıştır." * 5
    # Page names both Van Gölü and Eğirdir Gölü; local context around Alburnus tarichi
    # names only Van Gölü, while local context around Cyprinus carpio names both.
    page_text = (
        f"Van Gölü pelajik sularında Alburnus tarichi incelendi.{padding}"
        "Eğirdir Gölü ve Van Gölü kıyı karşılaştırmasında Cyprinus carpio belirtildi."
    )
    accepted, _ = extract_page_mentions(
        paper_id="5001",
        page_no=2,
        page_text=page_text,
        cache=cache,
        body_index=body_index,
        paper_body_ids=(1, 4),
    )
    by_taxon = {row["matched_name"]: row for row in accepted}
    assert by_taxon["Alburnus tarichi"]["water_body_id"] == "van"
    assert by_taxon["Alburnus tarichi"]["link_scope"] == "same_page"
    assert by_taxon["Cyprinus carpio"]["water_body_id"] is None
    assert by_taxon["Cyprinus carpio"]["link_scope"] is None
