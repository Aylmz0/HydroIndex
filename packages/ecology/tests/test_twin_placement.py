"""Unit tests for deterministic twin entity placement and evidence gates (A2, #82)."""

from __future__ import annotations

import numpy as np
import pytest
from hydroindex_ecology.twin_placement import (
    ALL_CANONICAL_IDS,
    CANONICAL_GUILDS,
    ENTITY_ARCHETYPE_TAGS,
    EVIDENCE_REQUIRED_IDS,
    LEGACY_CANONICAL_IDS,
    bridson_poisson_points,
    place_entities,
    suitability_for,
)


def _synthetic_grid(setting: str, flags: dict[str, bool], high_salinity: bool = False) -> dict:
    size = 32
    elevation = np.tile(np.linspace(900.0, 2500.0, size), (size, 1))
    elevation[:, :16] -= 700.0
    slope = np.full((size, size), 18.0)
    aspect = np.full((size, size), 45.0)
    water = np.zeros((size, size), dtype=bool)
    water[8:24, 6:26] = True
    shore = np.zeros((size, size))
    shore[water] = -np.linspace(50.0, 500.0, int(water.sum()))
    land = ~water
    shore[land] = 100.0
    depth = np.where(water, np.clip((np.arange(size)[None, :] - 8) * 4.0, 0.0, 90.0), 0.0)
    cover = np.full((size, size), 30, dtype=np.uint8)
    cover[:6, :] = 10
    cover[24:, :] = 60
    geometry = type(
        "GeometryStub",
        (),
        {
            "width": size,
            "height": size,
            "dx_m": 100.0,
            "dy_m": 100.0,
            "west": 29.5,
            "south": 37.4,
            "east": 29.532,
            "north": 37.432,
            "dx_deg": 0.001,
            "dy_deg": 0.001,
            "lonlat_at": lambda self, x, y: (29.5 + (x + 0.5) * 0.001, 37.432 - (y + 0.5) * 0.001),
            "grid_at": lambda self, lon, lat: (
                (lon - 29.5) / 0.001 - 0.5,
                (37.432 - lat) / 0.001 - 0.5,
            ),
        },
    )()
    return {
        "geometry": geometry,
        "elevation_m": elevation,
        "slope_deg": slope,
        "aspect_deg": aspect,
        "shore_dist_m": shore,
        "depth_m": depth,
        "water_mask": water,
        "worldcover_class": cover,
        "setting": {"geomorphic_setting": setting, **flags},
        "ecoregion": "test_ecoregion",
        "max_depth_m": 90.0,
        "cell_area_m2": 10000.0,
    }


def _evidence(*, high_salinity: bool = False, occurrences: list[dict] | None = None) -> dict:
    return {
        "chemistry": {
            "high_salinity": high_salinity,
            "salinity_quote_ppt_max": 18.0 if high_salinity else None,
            "salinity_evidence_ids": ["paper:1:p1"] if high_salinity else [],
            "ph_records": [],
        },
        "features": {
            "counts": {"reed_bed": 2, "microbialite": 3},
            "evidence_ids": {"reed_bed": ["f1", "f2"], "microbialite": ["f3"]},
        },
        "traits": {
            "counts": {"microbialite_field": 4},
            "evidence_ids": {"microbialite_field": ["t1"]},
        },
        "characteristics": {
            "volcanic": [
                {
                    "observation_id": "obs:volcanic:1",
                    "source": "geology",
                    "paper_id": 1,
                    "page_no": 1,
                    "quote_span": "volkanik bazalt",
                    "extraction_method": "pattern-v1",
                    "key": "volcanic",
                }
            ],
            "karst": [
                {
                    "observation_id": "obs:karst:1",
                    "source": "geology",
                    "paper_id": 1,
                    "page_no": 1,
                    "quote_span": "karstik göl",
                    "extraction_method": "pattern-v1",
                    "key": "karst",
                }
            ],
            "hydromagnesite": [
                {
                    "observation_id": "obs:hydromagnesite:1",
                    "source": "features",
                    "paper_id": 1,
                    "page_no": 1,
                    "quote_span": "hidromanyezit stromatolit",
                    "extraction_method": "habitat-traits-v1",
                    "key": "hydromagnesite",
                }
            ],
            "microbialite": [
                {
                    "observation_id": "obs:microbialite:1",
                    "source": "features",
                    "paper_id": 1,
                    "page_no": 1,
                    "quote_span": "mikrobiyalit",
                    "extraction_method": "habitat-traits-v1",
                    "key": "microbialite",
                }
            ],
            "salt_crust": [],
        },
        "occurrences": occurrences or [],
    }


def test_all_26_canonical_ids_and_guilds_are_closed() -> None:
    assert len(LEGACY_CANONICAL_IDS) == 17
    assert len(ALL_CANONICAL_IDS) == 26
    assert sum(1 for g in CANONICAL_GUILDS.values() if g == "flora") == 8
    assert sum(1 for g in CANONICAL_GUILDS.values() if g == "geology_shore") == 8
    assert sum(1 for g in CANONICAL_GUILDS.values() if g == "aquatic_benthic") == 4
    assert sum(1 for g in CANONICAL_GUILDS.values() if g == "structure") == 1
    assert sum(1 for g in CANONICAL_GUILDS.values() if g == "fauna_evidence_gated") == 5
    assert set(CANONICAL_GUILDS.values()) == {
        "flora",
        "geology_shore",
        "aquatic_benthic",
        "structure",
        "fauna_evidence_gated",
    }
    assert {
        "fauna_pearl_mullet",
        "fauna_waterfowl_flamingo",
        "fauna_freshwater_fish",
        "aqua_seagrass_posidonia",
        "fauna_wetland_pelican",
        "fauna_marine_seabird",
    } == EVIDENCE_REQUIRED_IDS
    assert ENTITY_ARCHETYPE_TAGS["struct_dam_crest"] == {"reservoir"}
    assert ENTITY_ARCHETYPE_TAGS["fauna_wetland_pelican"] == {"wetland"}
    assert ENTITY_ARCHETYPE_TAGS["fauna_marine_seabird"] == {"sea"}


def test_bridson_is_deterministic_spaced_and_density_adaptive() -> None:
    mask = np.zeros((40, 40), dtype=bool)
    mask[4:36, 4:36] = True
    low = np.where(mask, 0.3, 0.0)
    high = np.where(mask, 1.0, 0.0)
    first = bridson_poisson_points(mask, high, min_radius=3.0, max_points=12, seed="a")
    second = bridson_poisson_points(mask, high, min_radius=3.0, max_points=12, seed="a")
    assert first == second
    assert 0 < len(first) <= 12
    for x, y, radius in first:
        assert mask[int(y), int(x)]
        assert radius >= 3.0
    for i, (x1, y1, r1) in enumerate(first):
        for x2, y2, r2 in first[i + 1 :]:
            assert np.hypot(x1 - x2, y1 - y2) >= max(r1, r2) - 1e-9
    low_points = bridson_poisson_points(mask, low, min_radius=3.0, max_points=12, seed="a")
    assert len(high) >= len(low_points)


def test_suitability_gates_are_setting_chemistry_and_evidence_aware() -> None:
    karst = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    volcanic = _synthetic_grid("volcanic_soda_caldera_alpine", {"volcanic": True})
    saline = _synthetic_grid("saline_tectonic_steppe_lake", {"saline": True})
    ev_default = _evidence()
    ev_salt = _evidence(high_salinity=True)

    assert suitability_for("geo_karst_limestone", karst, ev_default).gap_reason is None
    assert suitability_for("geo_hydromagnesite_shelf", karst, ev_default).gap_reason is None
    assert suitability_for("geo_volcanic_basalt", volcanic, ev_default).gap_reason is None
    assert suitability_for("geo_microbialite_tower", volcanic, ev_default).gap_reason is None
    assert (
        suitability_for("geo_microbialite_tower", karst, ev_default).gap_reason
        == "microbialite_tower_setting_excluded"
    )
    no_micro = _evidence()
    no_micro["characteristics"]["microbialite"] = []
    assert (
        suitability_for("geo_microbialite_tower", karst, no_micro).gap_reason
        == "missing_microbialite_observation_evidence"
    )
    no_geo = _evidence()
    no_geo["characteristics"] = {
        "volcanic": [],
        "karst": [],
        "hydromagnesite": [],
        "microbialite": [],
        "salt_crust": [],
    }
    assert (
        suitability_for("geo_karst_limestone", karst, no_geo).gap_reason
        == "missing_karst_limestone_observation_evidence"
    )
    assert (
        suitability_for("geo_hydromagnesite_shelf", karst, no_geo).gap_reason
        == "missing_hydromagnesite_observation_evidence"
    )
    assert (
        suitability_for("geo_volcanic_basalt", volcanic, no_geo).gap_reason
        == "missing_volcanic_basalt_observation_evidence"
    )
    assert (
        suitability_for("geo_salt_crust", saline, ev_salt).gap_reason
        == "missing_salt_crust_observation_evidence"
    )
    salt_ev = _evidence()
    salt_ev["characteristics"]["salt_crust"] = [
        {
            "observation_id": "obs:salt:1",
            "source": "geology",
            "paper_id": 1,
            "page_no": 1,
            "quote_span": "tuz kabuğu",
            "extraction_method": "pattern-v1",
            "key": "salt_crust",
        }
    ]
    assert (
        suitability_for("geo_salt_crust", saline, salt_ev).gap_reason
        == "missing_high_salinity_evidence"
    )
    assert (
        suitability_for(
            "geo_salt_crust", saline, {**salt_ev, "chemistry": ev_salt["chemistry"]}
        ).gap_reason
        is None
    )
    assert (
        suitability_for("flora_riparian_willow", saline, ev_salt).gap_reason
        == "high_salinity_evidence_blocks_riparian_willow_gate"
    )


def test_place_entities_emits_zero_fauna_without_georeferenced_evidence() -> None:
    grid = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    result = place_entities(grid, _evidence(), lake_id=17)
    assert set(result["contract"]) == set(LEGACY_CANONICAL_IDS)
    assert all(count == 0 for count in result["guild_counts"]["fauna_evidence_gated"].values())
    gap_ids = {gap["canonical_id"] for gap in result["evidence_gaps"]}
    assert {"fauna_pearl_mullet", "fauna_waterfowl_flamingo", "fauna_freshwater_fish"} <= gap_ids
    assert all(item["evidence_gate"]["passed"] for item in result["items"])
    assert all(item["provenance_ids"] for item in result["items"])


def test_place_entities_uses_real_occurrence_coordinates_for_fauna() -> None:
    grid = _synthetic_grid("volcanic_soda_caldera_alpine", {"volcanic": True})
    occurrences = [
        {
            "water_body_id": "17",
            "occurrence_id": "42",
            "taxon_id": "gbif:1",
            "scientific_name": "Phoenicopterus roseus",
            "occurrence_status": "present",
            "coordinates_suppressed": False,
            "license_id": "CC-BY-4.0",
            "match_method": "spatial_inside",
            "latitude": 37.415,
            "longitude": 29.515,
            "source_record_url": "https://www.gbif.org/occurrence/42",
        },
        {
            "water_body_id": "17",
            "occurrence_id": "43",
            "taxon_id": "gbif:2",
            "scientific_name": "Alburnus tarichi",
            "occurrence_status": "present",
            "coordinates_suppressed": False,
            "license_id": "CC0-1.0",
            "match_method": "spatial_inside",
            "latitude": 37.416,
            "longitude": 29.516,
        },
    ]
    result = place_entities(grid, _evidence(occurrences=occurrences), lake_id=17)
    flamingo = [i for i in result["items"] if i["canonical_id"] == "fauna_waterfowl_flamingo"]
    mullet = [i for i in result["items"] if i["canonical_id"] == "fauna_pearl_mullet"]
    freshwater = [i for i in result["items"] if i["canonical_id"] == "fauna_freshwater_fish"]
    assert len(flamingo) == 1 and flamingo[0]["entity_type"] == "georeferenced_occurrence"
    assert (flamingo[0]["lon"], flamingo[0]["lat"]) == (29.515, 37.415)
    assert flamingo[0]["evidence_gate"]["occurrence_id"] == "42"
    assert len(mullet) == 1 and mullet[0]["evidence_gate"]["occurrence_id"] == "43"
    assert freshwater == []
    assert any(gap["canonical_id"] == "fauna_freshwater_fish" for gap in result["evidence_gaps"])


def test_place_entities_never_places_fish_on_land_tiles() -> None:
    grid = _synthetic_grid("volcanic_soda_caldera_alpine", {"volcanic": True})
    land_mullet = {
        "water_body_id": "17",
        "occurrence_id": "44",
        "taxon_id": "gbif:2",
        "scientific_name": "Alburnus tarichi",
        "occurrence_status": "present",
        "coordinates_suppressed": False,
        "license_id": "CC0-1.0",
        "match_method": "spatial_shore_buffer",
        "latitude": 37.43,
        "longitude": 29.501,
        "source_record_url": "https://www.gbif.org/occurrence/44",
    }
    result = place_entities(grid, _evidence(occurrences=[land_mullet]), lake_id=17)
    mullet = [i for i in result["items"] if i["canonical_id"] == "fauna_pearl_mullet"]
    assert mullet == []
    gap = next(g for g in result["evidence_gaps"] if g["canonical_id"] == "fauna_pearl_mullet")
    assert gap["reason"] == "no_water_cell_occurrence"
    for item in result["items"]:
        if item["canonical_id"] in {"flora_pinus_nigra", "flora_cedrus_libani"}:
            assert item["shore_dist_m"] > 0


def test_place_entities_is_deterministic() -> None:
    grid = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    first = place_entities(grid, _evidence(), lake_id=17)
    second = place_entities(grid, _evidence(), lake_id=17)
    assert first == second


def test_microbialite_towers_require_soda_volcanic_setting_not_hydromagnesite_shelf() -> None:
    salda = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    van = _synthetic_grid("volcanic_soda_caldera_alpine", {"volcanic": True, "soda": True})
    evidence = _evidence()

    salda_suit = suitability_for("geo_microbialite_tower", salda, evidence)
    assert salda_suit.gap_reason == "microbialite_tower_setting_excluded"
    assert salda_suit.evidence_ids
    assert not salda_suit.mask.any()

    salda_result = place_entities(salda, evidence, lake_id=17)
    assert salda_result["guild_counts"]["geology_shore"]["geo_microbialite_tower"] == 0
    assert salda_result["guild_counts"]["geology_shore"]["geo_hydromagnesite_shelf"] > 0
    assert not any(
        item["canonical_id"] == "geo_microbialite_tower" for item in salda_result["items"]
    )
    salda_gap = next(
        gap
        for gap in salda_result["evidence_gaps"]
        if gap["canonical_id"] == "geo_microbialite_tower"
    )
    assert salda_gap["reason"] == "microbialite_tower_setting_excluded"
    assert salda_gap["requirements"]["setting_flags"] == ["hydromagnesite", "karst"]

    van_result = place_entities(van, evidence, lake_id=1)
    assert van_result["guild_counts"]["geology_shore"]["geo_microbialite_tower"] > 0
    assert any(item["canonical_id"] == "geo_microbialite_tower" for item in van_result["items"])


@pytest.mark.parametrize(
    ("canonical_id", "setting"),
    [
        ("flora_pinus_nigra", "taurus_karst_crater_hydromagnesite"),
        ("aqua_pelagic_shimmer", "taurus_karst_crater_hydromagnesite"),
    ],
)
def test_suitability_mask_respects_domain(canonical_id: str, setting: str) -> None:
    grid = _synthetic_grid(setting, {"karst": True, "hydromagnesite": True})
    suit = suitability_for(canonical_id, grid, _evidence())
    assert suit.mask.any()
    assert (suit.score[~suit.mask] == 0).all()


def test_shore_distance_signed_convention_in_placement_items() -> None:
    grid = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    assert (grid["shore_dist_m"][grid["water_mask"]] < 0).all()
    assert (grid["shore_dist_m"][~grid["water_mask"]] > 0).all()
    result = place_entities(grid, _evidence(), lake_id=17)
    water_ids = {
        "aqua_macrophyte",
        "aqua_littoral_cobble",
        "aqua_pelagic_shimmer",
        "geo_microbialite_tower",
    }
    for item in result["items"]:
        assert item["shore_dist_m"] == item["shore_dist_m"]
        if item["canonical_id"] in water_ids:
            assert item["shore_dist_m"] < 0
        elif item["canonical_id"] in {
            "geo_volcanic_basalt",
            "geo_karst_limestone",
        }:
            assert item["shore_dist_m"] > 0


def test_mandatory_geology_guilds_cannot_pass_without_observation_evidence() -> None:
    grid = _synthetic_grid(
        "taurus_karst_crater_hydromagnesite", {"karst": True, "hydromagnesite": True}
    )
    ev = _evidence()
    ev["characteristics"]["hydromagnesite"] = []
    ev["characteristics"]["microbialite"] = []
    ev["characteristics"]["karst"] = []
    result = place_entities(grid, ev, lake_id=17)
    mandatory = {
        "geo_hydromagnesite_shelf",
        "geo_microbialite_tower",
        "geo_salt_crust",
        "geo_karst_limestone",
    }
    for canonical_id in mandatory:
        assert result["guild_counts"]["geology_shore"][canonical_id] == 0
        assert any(gap["canonical_id"] == canonical_id for gap in result["evidence_gaps"])
    assert all(item["canonical_id"] not in mandatory for item in result["items"])
    # When real characteristic records exist, every mandatory marker carries
    # observation provenance IDs and paper_observation evidence_type.
    result_ok = place_entities(grid, _evidence(), lake_id=17)
    mandatory_items = [item for item in result_ok["items"] if item["canonical_id"] in mandatory]
    assert mandatory_items
    for item in mandatory_items:
        gate = item["evidence_gate"]
        assert gate["passed"] is True
        assert gate["evidence_type"] == "paper_observation"
        assert gate["evidence_ids"]
        assert any(
            pid in {"prov:geology", "prov:measurements:geology"}
            or "features" in pid
            or "traits" in pid
            for pid in item["provenance_ids"]
        )


def test_place_entities_filters_by_archetype_and_keeps_v2_contract() -> None:
    grid = _synthetic_grid("aegean_coastal_shelf", {"sea": True, "marine": True})
    grid["worldcover_class"] = grid["worldcover_class"].copy()
    grid["worldcover_class"][grid["water_mask"]] = 80
    grid["slope_deg"] = np.full_like(grid["slope_deg"], 10.0)
    ev = _evidence()
    ev["characteristics"]["posidonia"] = [
        {
            "observation_id": "obs:theme:posidonia:1",
            "source": "theme",
            "paper_id": 1,
            "page_no": 1,
            "quote_span": "Posidonia oceanica deniz çayırı",
            "extraction_method": "pattern-v1",
            "key": "posidonia",
        }
    ]
    result = place_entities(grid, ev, lake_id=31, archetype="sea")
    assert set(result["contract"]) == set(ALL_CANONICAL_IDS)
    assert result["contract"]["struct_dam_crest"]["status"] == "archetype_excluded"
    assert result["contract"]["flora_water_lily"]["status"] == "archetype_excluded"
    assert result["contract"]["geo_coastal_cliff"]["placed_count"] >= 0
    assert result["guild_counts"]["structure"]["struct_dam_crest"] == 0
    placed_posidonia = result["guild_counts"]["aquatic_benthic"]["aqua_seagrass_posidonia"]
    assert placed_posidonia > 0
    for item in result["items"]:
        assert "sea" in ENTITY_ARCHETYPE_TAGS[item["canonical_id"]]


def test_evidence_required_entities_need_cited_evidence() -> None:
    grid = _synthetic_grid("aegean_coastal_shelf", {"sea": True, "marine": True})
    ev = _evidence()
    assert suitability_for("aqua_seagrass_posidonia", grid, ev).gap_reason == (
        "missing_posidonia_observation_evidence"
    )
    result = place_entities(grid, ev, lake_id=31, archetype="sea")
    assert result["guild_counts"]["aquatic_benthic"]["aqua_seagrass_posidonia"] == 0
    assert result["guild_counts"]["fauna_evidence_gated"]["fauna_marine_seabird"] == 0
    gap_ids = {gap["canonical_id"] for gap in result["evidence_gaps"]}
    assert {"aqua_seagrass_posidonia", "fauna_marine_seabird"} <= gap_ids


def test_dam_crest_requires_pour_point_and_stays_near_outlet() -> None:
    grid = _synthetic_grid(
        "euphrates_impounded_canyon_reservoir", {"reservoir": True, "canyon": True}
    )
    ev = _evidence()
    missing = suitability_for("struct_dam_crest", grid, ev)
    assert missing.gap_reason == "missing_dam_outlet_metadata"
    grid = {**grid, "dam_outlet": {"lon": 29.52, "lat": 37.415}}
    suit = suitability_for("struct_dam_crest", grid, ev)
    assert suit.gap_reason is None and suit.mask.any()
    result = place_entities(grid, ev, lake_id=36, archetype="reservoir")
    crest_items = [i for i in result["items"] if i["canonical_id"] == "struct_dam_crest"]
    assert 1 <= len(crest_items) <= 3
    assert all(item["shore_dist_m"] > 0 for item in crest_items)
