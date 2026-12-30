"""Tests for PH.7 habitat feature and characteristic trait extractor + review gates."""

from __future__ import annotations

import json
from pathlib import Path

from hydroindex_extract.habitat_traits import (
    extract_habitat_features,
    extract_lake_traits,
    is_publishable_feature,
    is_scene_active_trait,
    write_review_queue,
)


def test_extracts_van_features_and_is_deterministic() -> None:
    text = (
        "Van Gölü tabanında dev karbonat mikrobiyalit kuleleri görülür. "
        "Kıyı şeridindeki sazlık kuşağı ve Akdamar Adası kuşlar için barınaktır."
    )
    first = extract_habitat_features(
        paper_id="697270", page_no=2, page_text=text, water_body_id="1"
    )
    second = extract_habitat_features(
        paper_id="697270", page_no=2, page_text=text, water_body_id="1"
    )
    assert first == second
    by_key = {row["feature_key"]: row for row in first}
    assert set(by_key) == {"microbialite", "reed_bed", "island"}
    assert by_key["microbialite"]["habitat_zone"] == "benthic"
    assert by_key["reed_bed"]["habitat_zone"] == "littoral"
    assert by_key["island"]["habitat_zone"] == "shore_air"
    assert all(row["review_status"] == "machine_checked" for row in first)


def test_no_winter_freeze_requires_reason_cue() -> None:
    with_reason = "Van Gölü yüksek tuzluluk ve sodalı suyu nedeniyle kış aylarında bile donmaz."
    traits = extract_lake_traits(
        paper_id="16564", page_no=1, page_text=with_reason, water_body_id="1"
    )
    assert [t["trait_key"] for t in traits] == ["no_winter_freeze"]
    assert traits[0]["scene_effect"] == "ice_free_winter"
    assert traits[0]["reason_key"] == "high_salinity_alkalinity"

    without_reason = "Bu sığ havuz soğuk günlerde bazen donmaz."
    assert (
        extract_lake_traits(
            paper_id="16564", page_no=1, page_text=without_reason, water_body_id="1"
        )
        == []
    )


def test_extracts_soda_lake_and_endemic_fish() -> None:
    text = "Dünyanın en büyük sodalı gölü olan Van Gölü, endemik bir tür olan inci kefaline ev sahipliği yapar."
    traits = extract_lake_traits(paper_id="16564", page_no=1, page_text=text, water_body_id="1")
    keys = {t["trait_key"] for t in traits}
    assert keys == {"soda_lake", "endemic_fish"}


def test_review_gates_require_human_verified_and_four_part_evidence() -> None:
    traits = extract_lake_traits(
        paper_id="16564",
        page_no=1,
        page_text="Van Gölü tuzluluk nedeniyle kışın donmaz.",
        water_body_id="1",
    )
    trait = traits[0]
    assert is_scene_active_trait(trait) is False  # machine_checked not enough
    assert is_scene_active_trait({**trait, "review_status": "unverified"}) is False
    assert is_scene_active_trait({**trait, "review_status": "human_verified"}) is True
    assert (
        is_scene_active_trait({**trait, "review_status": "human_verified", "page_no": 0}) is False
    )
    assert (
        is_scene_active_trait({**trait, "review_status": "human_verified", "quote_span": ""})
        is False
    )

    feats = extract_habitat_features(
        paper_id="697270", page_no=2, page_text="Van Gölü mikrobiyalit alanı.", water_body_id="1"
    )
    feat = feats[0]
    assert is_publishable_feature(feat) is False
    assert is_publishable_feature({**feat, "review_status": "human_verified"}) is True


def test_write_review_queue_atomic_roundtrip(tmp_path: Path) -> None:
    traits = extract_lake_traits(
        paper_id="16564",
        page_no=1,
        page_text="Van Gölü sodalı göl olup tuzluluk yüzünden donmaz.",
        water_body_id="1",
    )
    out = tmp_path / "traits.jsonl"
    manifest_path = tmp_path / "traits.manifest.json"
    manifest = write_review_queue(traits, out, manifest_path)
    assert manifest["record_count"] == len(traits)
    assert out.is_file() and manifest_path.is_file()
    loaded = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(loaded) == len(traits)


def test_layer2_riparian_rules_map_to_littoral_and_shore_air() -> None:
    text = (
        "Kıyı bitki örtüsü gölün sığ kesimlerinde yoğunlaşır. "
        "Sazlıkta üreme alanı su kuşları için önemlidir; kuşlar kıyıda beslenmek için "
        "sığ sularda beslenmek üzere sazlığa gelir."
    )
    feats = extract_habitat_features(paper_id="16564", page_no=3, page_text=text, water_body_id="4")
    by_key = {row["feature_key"]: row for row in feats}
    assert by_key["shore_vegetation"]["habitat_zone"] == "littoral"
    assert by_key["reedbed_breeding"]["habitat_zone"] == "shore_air"
    assert by_key["shore_feeding"]["habitat_zone"] == "littoral"
    assert all(row["review_status"] == "machine_checked" for row in feats)
    assert all(row["quote_span"] and row["page_no"] == 3 for row in feats)


def test_layer2_amphibian_breeding_cue() -> None:
    text = "Kıyıdaki sazlık alanda kurbağa yumurta bırakma davranışı gözlendi."
    feats = extract_habitat_features(
        paper_id="16564", page_no=1, page_text=text, water_body_id="17"
    )
    by_key = {row["feature_key"]: row for row in feats}
    assert by_key["amphibian_breeding"]["habitat_zone"] == "littoral"


def test_layer3_basin_rules_emit_basin_zone() -> None:
    text = (
        "Su toplama havzası içindeki havza florası ve karasal fauna çeşitlidir. "
        "Havzanın jeomorfolojisi alüvyal ova ile tanımlanır; havzaya dökülen akarsular "
        "mevsimsel değişim gösterir. İnsan baskısı ve havzada kirlilik baskı yaratır."
    )
    feats = extract_habitat_features(paper_id="16564", page_no=5, page_text=text, water_body_id="1")
    by_key = {row["feature_key"]: row for row in feats}
    basin_keys = {
        "basin_terrestrial_flora",
        "basin_terrestrial_fauna",
        "basin_geomorphology",
        "basin_hydrology",
        "basin_seasonal_shift",
        "basin_pressure",
    }
    assert basin_keys <= set(by_key)
    assert all(by_key[key]["habitat_zone"] == "basin" for key in basin_keys)
    # Basin rows are queue-only until human review, like every feature.
    assert all(by_key[key]["review_status"] == "machine_checked" for key in basin_keys)
    assert is_publishable_feature(by_key["basin_pressure"]) is False


def test_layer3_basin_is_deterministic() -> None:
    text = "Havza florası zengindir ve mevsimsel değişim belirgindir."
    first = extract_habitat_features(
        paper_id="16564", page_no=2, page_text=text, water_body_id="17"
    )
    second = extract_habitat_features(
        paper_id="16564", page_no=2, page_text=text, water_body_id="17"
    )
    assert first == second
