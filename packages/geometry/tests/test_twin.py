"""Tests for LakeTwinBundle schema, deterministic rebuild, PNG/raster and artifacts (A2, #82)."""

from __future__ import annotations

import base64
import gzip
import hashlib
import io
import json
import sqlite3
import struct
import tarfile
from pathlib import Path

import numpy as np
import pytest
import rasterio
from hydroindex_geometry.twin_cli import (
    _ensure_geometry_input,
    build_lake_bundle,
    load_theme_evidence,
    load_water_quality_evidence,
    write_static_exports,
)
from hydroindex_geometry.twin_fetch import TwinCache
from hydroindex_geometry.twin_model import (
    decode_bundle,
    decode_entities_bin,
    encode_bundle,
    encode_entities_bin,
    finalize_bundle,
    validate_twin_bundle,
)
from hydroindex_geometry.twin_raster import (
    build_grid,
    decode_grid_b64,
    decode_png,
    depth_area_volume_curves,
    dequantize_grid,
    encode_grid_b64,
    encode_png,
    model_bathymetry,
    quantize_grid,
    shore_distance_m,
)
from rasterio.transform import from_origin

_ROOT = Path(__file__).resolve().parents[3]
_TWIN_STATIC = _ROOT / "packages" / "web-ui" / "static" / "twin"


def _committed_bundles() -> list[tuple[int, dict, bytes]]:
    manifest = json.loads((_TWIN_STATIC / "manifest.json").read_text(encoding="utf-8"))
    out = []
    for entry in manifest["lakes"]:
        lake_id = int(entry["water_body_id"])
        path = _TWIN_STATIC / entry["file"]
        assert path.is_file(), f"missing committed static bundle: {path}"
        raw = path.read_bytes()
        out.append((lake_id, json.loads(raw), raw))
    return out


def test_png_and_quantization_roundtrip() -> None:
    grid8 = (np.arange(20, dtype=np.uint8).reshape(4, 5) * 7).astype(np.uint8)
    png8 = encode_png(grid8)
    assert png8[:8] == b"\x89PNG\r\n\x1a\n"
    assert np.array_equal(decode_png(png8), grid8)
    grid16 = (np.arange(12, dtype=np.uint16).reshape(3, 4) * 4096).astype(np.uint16)
    assert np.array_equal(decode_png(encode_png(grid16)), grid16)
    values = np.linspace(1100.0, 1700.0, 12, dtype=np.float64).reshape(3, 4)
    quantized, scale = quantize_grid(values, minimum=1100.0, maximum=1700.0)
    recovered = dequantize_grid(quantized, scale)
    assert np.max(np.abs(recovered - values)) <= scale["step_m"]
    encoded = encode_grid_b64(quantized)
    assert np.array_equal(decode_grid_b64(encoded), quantized)


def test_bathymetry_model_and_curves_are_bounded() -> None:
    water = np.zeros((9, 9), dtype=bool)
    water[2:7, 2:7] = True
    dist = np.zeros((9, 9), dtype=np.float64)
    dist[water] = 1.0
    dist[4, 4] = 5.0
    depth, params = model_bathymetry(water, dist, 100.0)
    assert depth[0, 0] == 0.0
    assert depth.min() >= 0.0 and depth.max() <= 100.0
    assert depth[4, 4] == pytest.approx(100.0)
    curves = depth_area_volume_curves(depth, water, 10_000.0, 100.0, levels=5)
    assert len(curves["depth_m"]) == 5
    assert curves["area_m2"][0] >= curves["area_m2"][-1]
    assert curves["volume_m3"][0] == 0.0
    assert curves["volume_m3"][-1] >= curves["volume_m3"][0]
    assert params["exponent"] == 2.0


def test_shore_distance_is_positive_on_land_and_negative_on_water() -> None:
    grid = build_grid([29.0, 37.0, 29.2, 37.1], 37.05, max_dim=16)
    water = np.zeros((grid.height, grid.width), dtype=bool)
    water[4:12, 4:12] = True
    signed = shore_distance_m(water, grid)
    assert (signed[water] < 0).all()
    assert (signed[~water] > 0).all()
    assert float(np.abs(signed[water]).min()) > 0
    assert float(signed[~water].min()) > 0


def test_entity_bin_coastal_flag_uses_absolute_signed_shore_distance() -> None:
    registry = [
        "aqua_macrophyte",
        "aqua_pelagic_shimmer",
        "flora_pinus_nigra",
        "flora_steppe_shrub",
    ]
    provenance_ids = ["prov:osm"]
    items = [
        {
            "canonical_id": "aqua_macrophyte",
            "x": 5.0,
            "y": 5.0,
            "aspect": 0.0,
            "provenance_ids": ["prov:osm"],
            "depth_m": 2.0,
            "shore_dist_m": -100.0,
        },
        {
            "canonical_id": "aqua_pelagic_shimmer",
            "x": 10.0,
            "y": 10.0,
            "aspect": 90.0,
            "provenance_ids": ["prov:osm"],
            "depth_m": 80.0,
            "shore_dist_m": -2400.0,
        },
        {
            "canonical_id": "flora_pinus_nigra",
            "x": 3.0,
            "y": 8.0,
            "aspect": 180.0,
            "provenance_ids": ["prov:osm"],
            "depth_m": 0.0,
            "shore_dist_m": 200.0,
        },
        {
            "canonical_id": "flora_steppe_shrub",
            "x": 12.0,
            "y": 2.0,
            "aspect": 270.0,
            "provenance_ids": ["prov:osm"],
            "depth_m": 0.0,
            "shore_dist_m": 1800.0,
        },
    ]
    raw = encode_entities_bin(items, registry, provenance_ids, 16, 16)
    records = decode_entities_bin(raw)
    by_id = {registry[record["entity_id"]]: record["flags"] for record in records}
    # bit 0 = underwater, bit 1 = coastal (abs(shore_dist_m) <= 500)
    assert by_id["aqua_macrophyte"] == 0b11
    assert by_id["aqua_pelagic_shimmer"] == 0b01
    assert by_id["flora_pinus_nigra"] == 0b10
    assert by_id["flora_steppe_shrub"] == 0b00


def test_committed_bundles_validate_artifacts_and_size_budget() -> None:
    manifest = json.loads((_TWIN_STATIC / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "hydroindex-twin-static-v1"
    manifest_ids = [entry["water_body_id"] for entry in manifest["lakes"]]
    assert manifest_ids == sorted(manifest_ids)
    assert len(manifest_ids) == 52
    legacy_ids = {
        1,
        2,
        3,
        4,
        5,
        6,
        8,
        9,
        10,
        15,
        16,
        17,
        18,
        2925,
        2936,
        2953,
        3201,
        3228,
        3241,
        3544,
        3825,
        4284,
    }
    new_ids = {35, 36, 4090, 42, 43, 41, 21, 67, 23, 31, 34, 33, 32}
    scale_ids = {
        2950,
        2961,
        3007,
        3046,
        3081,
        3434,
        3479,
        3689,
        4020,
        4244,
        4246,
        4820,
        4822,
        4872,
        4952,
        4998,
        5007,
    }
    assert set(manifest_ids) == legacy_ids | new_ids | scale_ids
    assert manifest.get("lego_recipe_schema") == "hydroindex-lego-recipe/1"
    assert manifest.get("temporal_schema") == "hydroindex-twin-temporal/1"
    for entry in manifest["lakes"]:
        assert entry["lego_recipe"]["schema"] == "hydroindex-lego-recipe/1"
        assert len(entry["lego_recipe"]["guilds"]) == 6
        temporal_path = _TWIN_STATIC / entry["temporal_file"]
        assert temporal_path.is_file()
        temporal_raw = temporal_path.read_bytes()
        assert hashlib.sha256(temporal_raw).hexdigest() == entry["temporal_sha256"]
        temporal = json.loads(temporal_raw)
        assert temporal["schema"] == "hydroindex-twin-temporal/1"
        assert temporal["water_body_id"] == entry["water_body_id"]
        assert temporal["max_year_included"] == 2026
    assert {1, 2, 5, 17} <= set(manifest_ids)
    assert 4525 not in manifest_ids
    legacy_contract_ids = {
        "flora_pinus_nigra",
        "flora_cedrus_libani",
        "flora_steppe_shrub",
        "flora_riparian_willow",
        "flora_reedbed",
        "flora_halophyte",
        "geo_volcanic_basalt",
        "geo_karst_limestone",
        "geo_hydromagnesite_shelf",
        "geo_microbialite_tower",
        "geo_salt_crust",
        "aqua_macrophyte",
        "aqua_littoral_cobble",
        "aqua_pelagic_shimmer",
        "fauna_pearl_mullet",
        "fauna_waterfowl_flamingo",
        "fauna_freshwater_fish",
    }
    v2_contract_ids = legacy_contract_ids | {
        "flora_riparian_gallery",
        "flora_water_lily",
        "geo_canyon_wall",
        "geo_alluvial_bar",
        "geo_coastal_cliff",
        "aqua_seagrass_posidonia",
        "struct_dam_crest",
        "fauna_wetland_pelican",
        "fauna_marine_seabird",
    }
    evidence_required_ids = {
        "fauna_pearl_mullet",
        "fauna_waterfowl_flamingo",
        "fauna_freshwater_fish",
        "aqua_seagrass_posidonia",
        "fauna_wetland_pelican",
        "fauna_marine_seabird",
    }
    archetype_counts = {"lake": 0, "reservoir": 0, "wetland": 0, "river": 0, "sea": 0}
    for lake_id, bundle, raw in _committed_bundles():
        issues = validate_twin_bundle(bundle)
        assert issues == (), (lake_id, issues)
        assert decode_bundle(raw) == bundle
        assert bundle["water_body_id"] == lake_id
        assert bundle["schema_version"] == "lake-twin-bundle/1"
        archetype = bundle.get("archetype", "lake")
        archetype_counts[archetype] += 1
        if lake_id in legacy_ids:
            assert archetype == "lake"
        elif lake_id in new_ids:
            assert archetype != "lake"
            assert bundle["representation_mode"]
            assert bundle["representation_label_tr"]
            section = bundle["section_metadata"]
            assert section["bbox"] == bundle["bbox"]
            assert section["span_km"] > 0
            assert any(section.get(key) for key in ("name_tr", "reach_name_tr", "section_name_tr"))
        else:
            assert lake_id in scale_ids
            if archetype != "lake":
                assert bundle["representation_mode"]
                assert bundle["representation_label_tr"]
                section = bundle["section_metadata"]
                assert section["bbox"] == bundle["bbox"]
                assert section["span_km"] > 0
                assert any(
                    section.get(key) for key in ("name_tr", "reach_name_tr", "section_name_tr")
                )
        assert len(gzip.compress(raw, compresslevel=9, mtime=0)) <= 150_000
        provenance = bundle["provenance"]
        assert set(provenance) == {
            "observation",
            "geospatial_measured",
            "geospatial_modeled",
            "simulated",
        }
        assert provenance["observation"]
        for record in provenance["observation"]:
            assert record.get("paper_id") not in (None, "")
            assert isinstance(record.get("page_no"), int) and record["page_no"] > 0
            assert str(record.get("quote_span") or "").strip()
            assert str(record.get("extraction_method") or "").strip()
            assert record.get("record_type") != "layer_summary"
        assert provenance["geospatial_measured"]
        assert provenance["geospatial_modeled"]
        assert provenance["simulated"] == []
        sources = bundle["provenance_sources"]
        assert len(sources) >= 6
        kinds = {entry["kind"] for entry in sources}
        assert {"observation", "geospatial_measured", "geospatial_modeled"} <= kinds
        assert all(entry["sha256"] and len(entry["sha256"]) == 64 for entry in sources)
        assert "provenance_categories" not in bundle
        assert bundle["terrain"]["kind"] == "geospatial_measured"
        assert bundle["bathymetry"]["kind"] == "geospatial_modeled"
        bathy = bundle["bathymetry"]
        has_bathy = bathy["status"] != "no_bathymetry"
        if archetype == "lake":
            assert bathy["status"] == "globathy_matched"
            assert bathy["model"] == "globathy_bathymetry_raster_v1"
            assert bathy["dataset"] == "GLOBathy Bathymetry Rasters (v1)"
            assert bathy["is_modeled"] is True
            assert bathy["fallback_flag"] is False
            assert "fallback_reason" not in bathy
            assert bathy["max_depth_m"] > 0
            assert bathy["max_depth_evidence"]["paper_id"] > 0
            assert bathy["depth_observations"]
            modeled_provenance = provenance["geospatial_modeled"]
            bathy_provenance = next(
                entry for entry in modeled_provenance if entry["provenance_id"] == "prov:bathymetry"
            )
            assert bathy_provenance["fallback_flag"] is False
            assert "globathy" in str(bathy_provenance["dataset"]).lower()
            assert any("GLOBathy" in str(entry["dataset"]) for entry in sources)
            assert bathy["hav_curve"]["area_frac"][0] == 1.0
            assert bundle["bathymetry"]["h_a_v_curve"] == bundle["bathymetry"]["hav_curve"]
        elif archetype == "reservoir":
            assert bathy["status"] == "globathy_matched"
            assert bathy["model"] == "globathy_bathymetry_raster_v1"
            assert bathy["is_modeled"] is True
            assert bathy["fallback_flag"] is False
            assert bathy["max_depth_m"] > 0
            assert bathy["depth_evidence_status"] == "no_cited_max_depth_observation"
            assert bathy["depth_observations"] == []
            assert "max_depth_evidence" not in bathy
            assert bathy["depth_divergence"] is None
            assert bathy["valid_water_cells"] > bathy["nodata_water_cells"]
            assert bathy["hylak_id"] in {
                1348,
                1332,
                14540,
                172803,
                1368586,
                14674,
                1366709,
                1366562,
                1366566,
                1369589,
                14714,
            }
        elif archetype == "sea":
            assert bathy["status"] == "marine_bathymetry_matched"
            assert bathy["is_modeled"] is True
            assert bathy["fallback_flag"] is False
            assert bathy["max_depth_m"] > 0
            assert bathy["source_license"] == "CC-BY-4.0"
            assert "EMODnet" in bathy["source_attribution"]
            assert bathy["valid_water_cells"] > bathy["nodata_water_cells"]
            bathy_provenance = next(
                entry
                for entry in provenance["geospatial_modeled"]
                if entry["provenance_id"] == "prov:bathymetry"
            )
            assert bathy_provenance["fallback_flag"] is False
            assert "EMODnet" in str(bathy_provenance["dataset"])
            assert "cc-by" in str(bathy_provenance["license"]).lower()
        else:
            assert bathy["status"] == "no_bathymetry"
            assert bathy["fallback_flag"] is False
            assert "data_b64" not in bathy
            assert "curves" not in bathy
            assert "max_depth_m" not in bathy
            assert not any(
                entry["provenance_id"] == "prov:measurements:depth"
                for entry in provenance["observation"]
            )
            assert any(
                "no_bathymetry" in str(entry["dataset"])
                for entry in provenance["geospatial_modeled"]
            )
        width, height = bundle["grid"]["width"], bundle["grid"]["height"]
        terrain = decode_grid_b64(bundle["terrain"]["data_b64"])
        mask = decode_grid_b64(bundle["shoreline"]["mask_b64"])
        cover = decode_grid_b64(bundle["worldcover"]["data_b64"])
        assert terrain.shape == mask.shape == cover.shape == (height, width)
        assert terrain.dtype == np.uint16
        assert mask.dtype == cover.dtype == np.uint8
        assert set(np.unique(mask)) <= {0, 255}
        assert int(mask.max()) == 255
        if has_bathy:
            depth = decode_grid_b64(bundle["bathymetry"]["data_b64"])
            assert depth.shape == terrain.shape
            assert depth.dtype == np.uint16
            assert np.all(depth[mask == 0] == 0)
            assert bundle["bathymetry"]["curves"]["volume_m3"][-1] > 0
            assert bundle["bathymetry"]["hav_curve"]["area_frac"][0] == 1.0
            assert bundle["bathymetry"]["h_a_v_curve"] == bundle["bathymetry"]["hav_curve"]
        contract = bundle["entities"]["contract"]
        expected_contract = legacy_contract_ids if archetype == "lake" else v2_contract_ids
        assert len(contract) == len(expected_contract)
        assert set(contract) == expected_contract
        if archetype == "lake":
            assert {meta["guild"] for meta in contract.values()} == {
                "flora",
                "geology_shore",
                "aquatic_benthic",
                "fauna_evidence_gated",
            }
        else:
            assert "structure" in {meta["guild"] for meta in contract.values()}
        registry = bundle["entities"]["registry"]
        assert len(registry) == len(expected_contract) and set(registry) == expected_contract
        bin_bytes = base64.b64decode(bundle["entities"]["bin_b64"])
        assert len(bin_bytes) == 12 * bundle["entities"]["count"]
        assert hashlib.sha256(bin_bytes).hexdigest() == bundle["entities"]["sha256"]
        records = decode_entities_bin(bin_bytes)
        assert len(records) == bundle["entities"]["count"]
        assert records == sorted(records, key=lambda r: (r["entity_id"], r["y_q"], r["x_q"]))
        assert (
            bundle["members"]["dem.png"]
            == hashlib.sha256(base64.b64decode(bundle["terrain"]["data_b64"])).hexdigest()
        )
        assert bundle["members"]["entities.bin"] == bundle["entities"]["sha256"]
        observation_ids = {str(record["provenance_id"]) for record in provenance["observation"]}
        for item in bundle["entities"]["items"]:
            assert item["evidence_gate"]["passed"] is True
            assert item["provenance_ids"]
            assert item["canonical_id"] in contract
            assert item["canonical_id"] in registry
            assert (
                archetype
                in {
                    "lake": {"lake"},
                    "reservoir": {"reservoir"},
                    "wetland": {"wetland"},
                    "river": {"river"},
                    "sea": {"sea"},
                }[archetype]
                | {
                    "lake": {"lake"},
                    "reservoir": {"lake", "reservoir"},
                    "wetland": {"wetland"},
                    "river": {"river"},
                    "sea": {"sea"},
                }[archetype]
            )
            if item["canonical_id"] in evidence_required_ids:
                assert item["evidence_gate"]["evidence_ids"]
        mandatory_geology = {
            "geo_hydromagnesite_shelf",
            "geo_microbialite_tower",
            "geo_salt_crust",
            "geo_volcanic_basalt",
            "geo_karst_limestone",
        }
        gated_geology = [
            item
            for item in bundle["entities"]["items"]
            if item["canonical_id"] in mandatory_geology
        ]
        for item in gated_geology:
            gate = item["evidence_gate"]
            assert gate["evidence_type"] == "paper_observation"
            assert gate["evidence_ids"]
            assert set(gate["evidence_ids"]) <= observation_ids
            assert any(
                pid
                in {
                    "prov:measurements:geology",
                    "prov:habitat:features",
                    "prov:habitat:traits",
                    "prov:measurements:theme",
                }
                for pid in item["provenance_ids"]
            )
        for gap in bundle["entities"]["evidence_gaps"]:
            assert contract[gap["canonical_id"]]["placed_count"] == 0
        entry = next(e for e in manifest["lakes"] if e["water_body_id"] == lake_id)
        assert entry["file"] == f"lake-{lake_id}.json"
        assert entry["sha256"] == hashlib.sha256(raw).hexdigest()
        assert entry["gzip_bytes"] == len(gzip.compress(raw, compresslevel=9, mtime=0))
        assert entry["archetype"] == archetype
        assert entry["representation_mode"] == bundle.get("representation_mode", "full_basin")
        if archetype in {"wetland", "river"}:
            assert entry["max_depth_m"] is None
        else:
            assert entry["max_depth_m"] == bundle["bathymetry"]["max_depth_m"]
        twb_path = _TWIN_STATIC / entry["twb_file"]
        twb = twb_path.read_bytes()
        assert entry["twb_file"] == f"lake-{lake_id}.twb"
        assert entry["twb_sha256"] == hashlib.sha256(twb).hexdigest()
        assert entry["twb_bytes"] == len(twb) <= 150_000
        with tarfile.open(fileobj=io.BytesIO(gzip.decompress(twb)), mode="r:") as archive:
            expected_names = [
                "dem.png",
                "entities.bin",
                "manifest.json",
                "shore_mask.png",
                "worldcover.png",
            ]
            if has_bathy:
                expected_names.insert(0, "bathy.png")
            assert archive.getnames() == expected_names
            member_manifest = json.loads(archive.extractfile("manifest.json").read())
            assert member_manifest["water_body_id"] == lake_id
            assert "_b64" not in json.dumps(member_manifest)
            for member in archive.getnames():
                if member != "manifest.json":
                    assert (
                        hashlib.sha256(archive.extractfile(member).read()).hexdigest()
                        == bundle["members"][member]
                    )
            member_bin = archive.extractfile("entities.bin").read()
            assert member_bin == bin_bytes
    assert archetype_counts == {"lake": 30, "reservoir": 11, "wetland": 4, "river": 3, "sea": 4}
    bundles_by_id = {lake_id: bundle for lake_id, bundle, _ in _committed_bundles()}
    van_bundle = bundles_by_id[1]
    assert van_bundle["contradictions"]
    van = van_bundle
    water_ids = {
        "aqua_macrophyte",
        "aqua_littoral_cobble",
        "aqua_pelagic_shimmer",
        "geo_microbialite_tower",
        "aqua_seagrass_posidonia",
    }
    land_ids = {
        "flora_pinus_nigra",
        "flora_cedrus_libani",
        "flora_steppe_shrub",
        "flora_riparian_willow",
        "flora_halophyte",
        "geo_volcanic_basalt",
        "geo_karst_limestone",
        "flora_riparian_gallery",
        "geo_alluvial_bar",
        "geo_coastal_cliff",
        "struct_dam_crest",
    }
    for _lake_id, bundle, _raw in _committed_bundles():
        for item in bundle["entities"]["items"]:
            if item["canonical_id"] in water_ids:
                assert item["shore_dist_m"] < 0
            if item["canonical_id"] in land_ids:
                assert item["shore_dist_m"] > 0
    depth_values = [row["value_m"] for row in van["bathymetry"]["depth_observations"]]
    assert 460.0 in depth_values and 451.0 in depth_values
    assert van["bathymetry"]["status"] == "globathy_matched"
    assert 400.0 < van["bathymetry"]["max_depth_m"] <= 460.0
    tuz = bundles_by_id[2]
    assert tuz["bathymetry"]["status"] == "globathy_matched"
    assert tuz["bathymetry"]["max_depth_m"] < 15.0
    tuz_depth_values = [row["value_m"] for row in tuz["bathymetry"]["depth_observations"]]
    assert 90.0 not in tuz_depth_values
    assert 70.0 not in tuz_depth_values
    assert "obruk" not in tuz["bathymetry"]["max_depth_evidence"]["quote_span"].lower()
    assert "obruğ" not in tuz["bathymetry"]["max_depth_evidence"]["quote_span"].lower()
    for lake_id in legacy_ids:
        bundle = bundles_by_id[lake_id]
        bathy = bundle["bathymetry"]
        assert bathy["status"] == "globathy_matched"
        assert bathy["nodata_water_cells"] >= 0
        assert bathy["valid_water_cells"] > bathy["nodata_water_cells"]
        div = bathy["depth_divergence"]
        assert div["threshold_ratio"] == 2.0
        assert div["flagged"] == (div["ratio"] >= 2.0)
        assert div["cited_max_depth_m"] == bathy["max_depth_evidence"]["value_m"]
        assert div["modeled_max_depth_m"] == bathy["max_depth_m"]
        assert div["cited_observation"]["paper_id"] == bathy["max_depth_evidence"]["paper_id"]
        if lake_id == 4:
            assert div["flagged"] is True and div["direction"] == "overestimate"
            assert div["cited_max_depth_m"] == 13.5
        if lake_id == 17:
            assert div["flagged"] is True and div["direction"] == "underestimate"
            assert div["cited_max_depth_m"] == 184.0
    manyas = bundles_by_id[6]
    manyas_quotes = " ".join(
        row["evidence"]["quote_span"] for row in manyas["bathymetry"]["depth_observations"]
    )
    assert "yükseltide" not in manyas_quotes
    assert manyas["bathymetry"]["max_depth_evidence"]["value_m"] == 3.0
    assert 14.25 not in [row["value_m"] for row in manyas["bathymetry"]["depth_observations"]]
    for lake_id in (16, 4284, 8, 17):
        bundle = bundles_by_id[lake_id]
        expected_nodata = {16: 145, 4284: 125, 8: 40, 17: 38}[lake_id]
        assert bundle["bathymetry"]["nodata_water_cells"] == expected_nodata
    fauna_items = [
        item for item in van["entities"]["items"] if item["guild"] == "fauna_evidence_gated"
    ]
    assert fauna_items
    assert all(item["entity_type"] == "georeferenced_occurrence" for item in fauna_items)
    assert all(item["evidence_gate"]["occurrence_id"] for item in fauna_items)
    # Reservoirs: deterministic dam crest + canyon wall and no fabricated cited max depth.
    for lake_id in (35, 36, 4090):
        bundle = bundles_by_id[lake_id]
        assert bundle["entities"]["guild_counts"]["structure"]["struct_dam_crest"] > 0
        assert bundle["entities"]["guild_counts"]["geology_shore"]["geo_canyon_wall"] > 0
        assert (
            bundle["meta"]["archetype_profile"]["dam_outlet"]["source"] == "hydrolakes_pour_point"
        )
    # Wetlands and rivers: honest no_bathymetry surfaces, no fabricated depth values.
    for lake_id in (42, 43, 41):
        bundle = bundles_by_id[lake_id]
        assert bundle["bathymetry"]["status"] == "no_bathymetry"
        assert bundle["entities"]["guild_counts"]["flora"]["flora_water_lily"] > 0
        assert (
            bundle["entities"]["guild_counts"]["fauna_evidence_gated"]["fauna_wetland_pelican"] == 0
        )
        assert "Temsili" not in bundle["section_metadata"]["declaration_tr"]
    for lake_id in (21, 67, 23):
        bundle = bundles_by_id[lake_id]
        assert bundle["bathymetry"]["status"] == "no_bathymetry"
        assert "Temsili vadi kesiti" in bundle["section_metadata"]["declaration_tr"]
        assert bundle["entities"]["guild_counts"]["geology_shore"]["geo_alluvial_bar"] > 0
        assert bundle["entities"]["guild_counts"]["flora"]["flora_riparian_gallery"] > 0
    for lake_id in (31, 34, 33, 32):
        bundle = bundles_by_id[lake_id]
        assert bundle["bathymetry"]["status"] == "marine_bathymetry_matched"
        assert "Temsili kıyı şelfi kesiti" in bundle["section_metadata"]["declaration_tr"]
        assert bundle["entities"]["guild_counts"]["geology_shore"]["geo_coastal_cliff"] > 0
        posidonia = [
            item
            for item in bundle["entities"]["items"]
            if item["canonical_id"] == "aqua_seagrass_posidonia"
        ]
        if bundle["meta"]["theme_summary"]["counts"]["posidonia"] > 0:
            assert posidonia
            assert all(
                item["evidence_gate"]["evidence_type"] == "paper_observation"
                and item["evidence_gate"]["evidence_ids"]
                for item in posidonia
            )
        else:
            assert posidonia == []
            gap_ids = {gap["canonical_id"] for gap in bundle["entities"]["evidence_gaps"]}
            assert "aqua_seagrass_posidonia" in gap_ids
        assert (
            bundle["entities"]["guild_counts"]["fauna_evidence_gated"]["fauna_marine_seabird"] == 0
        )
        assert bundle["meta"]["theme_summary"]["counts"]["seabird"] == 0
        assert bundle["meta"]["species_summary"]["count"] == 0
        assert bundle["meta"]["water_quality_summary"]["temperature"]["count"] > 0


def test_committed_temporal_exports_retain_every_year_and_conflict_rows() -> None:
    """Every observed year has returned points and conflicts keep all values."""
    manifest = json.loads((_TWIN_STATIC / "manifest.json").read_text(encoding="utf-8"))
    temporal_by_id: dict[int, dict] = {}
    for entry in manifest["lakes"]:
        water_body_id = int(entry["water_body_id"])
        temporal = json.loads((_TWIN_STATIC / entry["temporal_file"]).read_text(encoding="utf-8"))
        temporal_by_id[water_body_id] = temporal
        assert temporal["truncated"] is False
        assert temporal["total_dated_observations"] == temporal["returned_dated_observations"]
        assert temporal["undated_observation_count"] >= 0
        assert temporal["outside_year_window_observation_count"] >= 0
        observed_years = set(temporal["observed_years"])
        point_years: set[int] = set()
        for group in temporal["groups"]:
            assert group["returned_points"] == group["total_points"]
            assert group["returned_points"] == len(group["points"])
            by_year: dict[int, list[dict]] = {}
            for point in group["points"]:
                year = int(point["year"])
                point_years.add(year)
                assert year in observed_years
                by_year.setdefault(year, []).append(point)
                assert point["is_conflict"] is (point["group_n_distinct_values"] > 1)
            for points in by_year.values():
                n_distinct = int(points[0]["group_n_distinct_values"])
                assert all(int(point["group_n_distinct_values"]) == n_distinct for point in points)
                distinct_values = {round(float(point["value_si"]), 6) for point in points}
                assert len(distinct_values) == n_distinct, (
                    water_body_id,
                    group["property_key"],
                    group["unit_si"],
                    points[0]["year"],
                    sorted(distinct_values),
                    n_distinct,
                )
                if n_distinct > 1:
                    assert len(points) >= n_distinct
        assert point_years == observed_years

    sea = temporal_by_id[31]
    for year in (1911, 1952, 1973):
        assert year in sea["observed_years"]
        assert any(point["year"] == year for group in sea["groups"] for point in group["points"])
    ph_group = next(
        group for group in sea["groups"] if group["property_key"] == "ph" and group["unit_si"] == ""
    )
    assert ph_group["total_points"] == len(ph_group["points"])
    year_1901 = [point for point in ph_group["points"] if point["year"] == 1901]
    assert sorted(round(float(point["value_si"]), 6) for point in year_1901) == [18.0, 1905.5]
    assert {point["measurement_id"] for point in year_1901} >= {4043333, 4043334}
    assert all(point["is_conflict"] is True for point in year_1901)
    assert all(int(point["group_n_distinct_values"]) == 2 for point in year_1901)


def test_validate_bundle_rejects_tampering() -> None:
    _lake_id, bundle, _raw = _committed_bundles()[0]
    tampered = json.loads(json.dumps(bundle))
    tampered["name"] = "tampered"
    assert "checksum mismatch" in validate_twin_bundle(tampered)

    broken = json.loads(json.dumps(bundle))
    broken["provenance_sources"][0]["sha256"] = "not-a-sha"
    assert any("sha256" in issue for issue in validate_twin_bundle(broken))

    missing_layer = json.loads(json.dumps(bundle))
    missing_layer["provenance_sources"] = [
        p for p in missing_layer["provenance_sources"] if p["layer"] != "terrain"
    ]
    assert any("layer: terrain" in issue for issue in validate_twin_bundle(missing_layer))

    bad_obs = json.loads(json.dumps(bundle))
    del bad_obs["provenance"]["observation"][0]["quote_span"]
    assert any("mandatory quote_span" in issue for issue in validate_twin_bundle(bad_obs))

    flat_provenance = json.loads(json.dumps(bundle))
    flat_provenance["provenance"] = flat_provenance["provenance_sources"]
    assert any("four-category object" in issue for issue in validate_twin_bundle(flat_provenance))

    big_grid = json.loads(json.dumps(bundle))
    big_grid["grid"]["width"] = 200
    big_grid["grid"]["height"] = 200
    assert any("grid.width must be 1..128" in issue for issue in validate_twin_bundle(big_grid))

    missing_canonical = json.loads(json.dumps(bundle))
    missing_canonical["entities"]["registry"] = missing_canonical["entities"]["registry"][:-1]
    assert any(
        "entities.registry must contain all 17 legacy canonical entity ids" in issue
        for issue in validate_twin_bundle(missing_canonical)
    )

    tampered_bin = json.loads(json.dumps(bundle))
    raw_bin = bytearray(base64.b64decode(tampered_bin["entities"]["bin_b64"]))
    first = list(struct.unpack("<HHHBBHH", raw_bin[:12]))
    first[1] = (first[1] + 1) % 65536
    raw_bin[:12] = struct.pack("<HHHBBHH", *first)
    encoded_bin = base64.b64encode(bytes(raw_bin)).decode("ascii")
    tampered_bin["entities"]["bin_b64"] = encoded_bin
    tampered_bin["entities"]["sha256"] = hashlib.sha256(bytes(raw_bin)).hexdigest()
    tampered_bin["members"]["entities.bin"] = tampered_bin["entities"]["sha256"]
    issues = validate_twin_bundle(tampered_bin)
    assert any("entities.bin_b64 contents do not match" in issue for issue in issues)

    no_bathy = json.loads(json.dumps(bundle))
    no_bathy["bathymetry"]["status"] = "no_bathymetry"
    no_bathy["bathymetry"].pop("data_b64", None)
    no_bathy["bathymetry"]["fallback_flag"] = False
    no_bathy["bathymetry"]["is_modeled"] = False
    no_bathy["members"].pop("bathy.png", None)
    no_bathy = finalize_bundle(no_bathy)
    assert not any(
        "no_bathymetry" in issue or "bathy.png" in issue for issue in validate_twin_bundle(no_bathy)
    )
    with_bathy = json.loads(json.dumps(no_bathy))
    with_bathy["bathymetry"]["data_b64"] = bundle["bathymetry"]["data_b64"]
    assert any(
        "no_bathymetry must not include bathy" in issue
        for issue in validate_twin_bundle(with_bathy)
    )

    bad_status = json.loads(json.dumps(bundle))
    bad_status["bathymetry"]["status"] = "invented"
    assert any("bathymetry.status" in issue for issue in validate_twin_bundle(bad_status))

    missing_divergence = json.loads(json.dumps(bundle))
    missing_divergence["bathymetry"].pop("depth_divergence")
    assert any("depth_divergence" in issue for issue in validate_twin_bundle(missing_divergence))

    wrong_ratio = json.loads(json.dumps(bundle))
    wrong_ratio["bathymetry"]["depth_divergence"]["ratio"] = 1.01
    assert any("ratio does not match" in issue for issue in validate_twin_bundle(wrong_ratio))

    wrong_flag = json.loads(json.dumps(bundle))
    div = wrong_flag["bathymetry"]["depth_divergence"]
    div["flagged"] = not div["flagged"]
    assert any("flagged disagrees" in issue for issue in validate_twin_bundle(wrong_flag))

    wrong_citation = json.loads(json.dumps(bundle))
    wrong_citation["bathymetry"]["depth_divergence"]["cited_observation"]["paper_id"] = 1
    assert any("cited_observation" in issue for issue in validate_twin_bundle(wrong_citation))

    missing_nodata = json.loads(json.dumps(bundle))
    missing_nodata["bathymetry"].pop("nodata_water_cells")
    assert any("nodata_water_cells" in issue for issue in validate_twin_bundle(missing_nodata))
    with pytest.raises(ValueError):
        decode_bundle(b'{"broken": true}')


def test_validate_bundle_rejects_nodata_parity_archetype_and_section_tampering() -> None:
    bundle = json.loads((_TWIN_STATIC / "lake-1.json").read_text(encoding="utf-8"))
    parity = json.loads(json.dumps(bundle))
    parity["bathymetry"]["nodata_water_cells"] = parity["bathymetry"]["valid_water_cells"]
    parity = finalize_bundle(parity)
    assert any(
        "nodata_water_cells must be smaller" in issue for issue in validate_twin_bundle(parity)
    )

    bad_arch = json.loads(json.dumps(bundle))
    bad_arch["archetype"] = "ocean"
    assert any("archetype must be" in issue for issue in validate_twin_bundle(bad_arch))
    bad_mode = json.loads(json.dumps(bundle))
    bad_mode["archetype"] = "river"
    assert any("representation_mode" in issue for issue in validate_twin_bundle(bad_mode))
    bad_section = json.loads(json.dumps(bundle))
    bad_section["archetype"] = "river"
    bad_section["representation_mode"] = "river_corridor_reach"
    bad_section["representation_label_tr"] = "Temsili vadi kesiti"
    bad_section["section_metadata"] = {
        "reach_name_tr": "Test reach",
        "bbox": [38.4, 38.3, 39.0, 38.7],
        "span_km": 50.0,
        "declaration_tr": "Temsili kıyı şelfi kesiti",
    }
    assert any("Temsili vadi kesiti" in issue for issue in validate_twin_bundle(bad_section))

    sea = json.loads((_TWIN_STATIC / "lake-31.json").read_text(encoding="utf-8"))
    sea_with_posidonia = json.loads((_TWIN_STATIC / "lake-32.json").read_text(encoding="utf-8"))
    broken_posidonia = json.loads(json.dumps(sea_with_posidonia))
    posidonia = next(
        item
        for item in broken_posidonia["entities"]["items"]
        if item["canonical_id"] == "aqua_seagrass_posidonia"
    )
    posidonia["evidence_gate"]["evidence_ids"] = []
    broken_posidonia = finalize_bundle(broken_posidonia)
    assert any(
        "evidence-gated entity requires evidence_ids" in issue
        for issue in validate_twin_bundle(broken_posidonia)
    )
    broken_marine = json.loads(json.dumps(sea))
    broken_marine["bathymetry"]["source_license"] = ""
    broken_marine = finalize_bundle(broken_marine)
    assert any("source_license" in issue for issue in validate_twin_bundle(broken_marine))


def _evidence_memory_db(rows: list[tuple]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE measurements (
            id INTEGER PRIMARY KEY,
            paper_id INTEGER,
            water_body_id INTEGER,
            property_key TEXT,
            value REAL,
            unit_raw TEXT,
            unit_si TEXT,
            value_si REAL,
            quote_span TEXT,
            extraction_method TEXT,
            confidence REAL,
            measurement_kind TEXT,
            page_no INTEGER
        )"""
    )
    conn.executemany(
        """INSERT INTO measurements (
            id, paper_id, water_body_id, property_key, value, unit_raw, unit_si,
            value_si, quote_span, extraction_method, confidence, measurement_kind, page_no
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pattern-v1', 0.9, 'observation', ?)""",
        rows,
    )
    return conn


def test_water_quality_evidence_rejects_mixed_units_absurd_values_and_bad_quotes() -> None:
    conn = _evidence_memory_db(
        [
            # valid temperature (Turkish comma decimal)
            (1, 1, 1, "temperature", 20.0, "°C", "°C", 20.0, "Su sıcaklığı 20,0 °C ölçüldü", 1),
            # mixed unit: length row labeled temperature
            (2, 1, 1, "temperature", 50.0, "m", "m", 50.0, "sıcaklık 50 m derinlik", 2),
            # absurd magnitude despite canonical unit
            (
                3,
                1,
                1,
                "temperature",
                423000000000.0,
                "°C",
                "°C",
                423000000000.0,
                "sıcaklık 423000000000 °C",
                3,
            ),
            # unsupported quote: no property/unit/value co-location
            (
                4,
                2,
                1,
                "temperature",
                54.0,
                "°C",
                "°C",
                54.0,
                "Expenditure of Water and Sewerage 54",
                4,
            ),
            # valid conductivity converted from µS/cm to mS/cm
            (
                5,
                3,
                1,
                "conductivity",
                77400.0,
                "µS/cm",
                "mS/cm",
                77.4,
                "İletkenlik değeri 77400 µS/cm olarak belirlenmiştir",
                5,
            ),
            # wrong unit for conductivity (temperature unit)
            (
                6,
                3,
                1,
                "conductivity",
                18.0,
                "°C",
                "°C",
                18.0,
                "iletkenlik 18 °C",
                6,
            ),
            # mixed/ambiguous °F must not enter temperature
            (7, 4, 1, "temperature", 68.0, "oF", "oF", 20.0, "sıcaklık 68 oF", 7),
        ]
    )
    evidence = load_water_quality_evidence(conn, 1)
    assert evidence["summary"]["temperature"]["count"] == 1
    assert evidence["summary"]["temperature"]["min"] == 20.0
    assert evidence["summary"]["temperature"]["max"] == 20.0
    assert evidence["summary"]["temperature"]["unit"] == "°C"
    assert evidence["summary"]["conductivity"]["count"] == 1
    assert evidence["summary"]["conductivity"]["max"] == 77.4
    assert evidence["summary"]["conductivity"]["unit"] == "mS/cm"
    assert evidence["summary"]["dissolved_oxygen"]["count"] == 0
    assert evidence["valid_row_count"] == 2
    assert {record["measurement_id"] for record in evidence["records"]} == {1, 5}
    assert all("oF" not in record["unit_si"] for record in evidence["records"])


def test_theme_evidence_rejects_instrument_seabird_and_incoherent_posidonia() -> None:
    conn = _evidence_memory_db(
        [
            # instrument string "SeaBird ... pH Sensor" is not a seabird taxon
            (
                1,
                10,
                33,
                "depth",
                5.0,
                "m",
                "m",
                5.0,
                "SeaBird SBE 25Plus pH Sensor deployed at 5 m depth",
                1,
            ),
            # real taxon quote remains eligible
            (
                2,
                11,
                33,
                "depth",
                5.0,
                "m",
                "m",
                5.0,
                "Larus michahellis observed at 5 m depth",
                2,
            ),
            # posidonia quote with unrelated unit (area must be m²)
            (3, 12, 33, "area", 40.0, "m", "m", 40.0, "Posidonia oceanica 40 m depth", 3),
            # posidonia quote with incoherent property/unit
            (
                4,
                13,
                33,
                "conductivity",
                3.0,
                "m",
                "m",
                3.0,
                "Posidonia meadows at 3 m depth",
                4,
            ),
            # coherent seagrass area observation
            (
                5,
                14,
                33,
                "area",
                25000.0,
                "m2",
                "m²",
                25000.0,
                "Coastal area: a total of 25000 m2 were screened for seagrass coverage maps",
                5,
            ),
        ]
    )
    evidence = load_theme_evidence(conn, 33, "sea")
    assert evidence["counts"]["seabird"] == 1
    assert evidence["records"]["seabird"][0]["quote_span"].startswith("Larus")
    assert evidence["counts"]["posidonia"] == 1
    assert evidence["records"]["posidonia"][0]["value"] == 25000.0
    assert evidence["records"]["posidonia"][0]["unit"] == "m²"
    assert evidence["valid_row_count"] == 3


def test_committed_theme_evidence_fails_closed_without_real_quotes() -> None:
    bundles = {lake_id: bundle for lake_id, bundle, _ in _committed_bundles()}
    # lake-33 previously reported a seabird from a SeaBird pH sensor quote.
    assert bundles[33]["meta"]["theme_summary"]["counts"]["seabird"] == 0
    assert bundles[31]["meta"]["theme_summary"]["counts"]["seabird"] == 0
    for lake_id in (31, 33, 34):
        assert bundles[lake_id]["meta"]["theme_summary"]["counts"]["posidonia"] == 0
    all_theme_quotes = [
        record["quote_span"]
        for lake_id in (31, 32, 33, 34)
        for records in bundles[lake_id]["meta"]["theme_summary"]["records"].values()
        for record in records
    ]
    assert not any("SeaBird SBE" in quote for quote in all_theme_quotes)


def test_overpass_wetland_provenance_and_all_source_ids() -> None:
    bundles = {lake_id: bundle for lake_id, bundle, _ in _committed_bundles()}
    for lake_id, expected_count in ((41, 42), (42, 26), (43, 147)):
        bundle = bundles[lake_id]
        osm = next(entry for entry in bundle["provenance_sources"] if entry["id"] == "prov:osm")
        assert osm["dataset"] == "OpenStreetMap Overpass water/wetland polygons"
        assert osm["license"] == "ODbL-1.0"
        assert "Nominatim" not in osm["dataset"]
        assert "overpass-api.de" in osm["source_url"]
        assert len(osm["source_ids"]) == expected_count == osm["source_count"]
        assert len(set(osm["source_ids"])) == expected_count
        assert osm["source_id"] in osm["source_ids"]
        shoreline = bundle["shoreline"]
        assert shoreline["dataset"] == "OpenStreetMap Overpass water/wetland polygons"
        assert shoreline["source_ids"] == osm["source_ids"]
        assert shoreline["source_count"] == expected_count
        assert len(shoreline["geometry_record_sha256"]) == 64


def test_ensure_geometry_input_records_overpass_dataset_and_all_source_ids(
    tmp_path: Path,
) -> None:
    geometry_dir = tmp_path / "geometry"
    geometry_dir.mkdir(parents=True)
    payload = {
        "type": "FeatureCollection",
        "source_osm_ids": ["way/2", "relation/1"],
        "features": [
            {
                "type": "Feature",
                "properties": {"osm_type": "way", "osm_id": 2},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
                },
            }
        ],
    }
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    (geometry_dir / "osm-99.geojson").write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    (geometry_dir / "osm-99.manifest.json").write_text(
        json.dumps(
            {
                "source_url": "https://overpass-api.de/api/interpreter?data=test",
                "retrieved_at": "2026-12-27T00:00:00Z",
                "source_sha256": sha,
                "query": "[out:json];out geom;",
                "attribution": "© OpenStreetMap contributors",
                "match_method": "spatial_join",
                "confidence": 0.85,
            }
        ),
        encoding="utf-8",
    )
    cache = TwinCache(tmp_path / "cache")
    geoms, entry = _ensure_geometry_input(
        cache,
        geometry_dir,
        99,
        {"osm_file": "osm-99.geojson", "osm_query_bbox": [0, 0, 1, 1]},
    )
    assert len(geoms) == 1
    assert entry["dataset"] == "OpenStreetMap Overpass water/wetland polygons"
    assert entry["license"] == "ODbL-1.0"
    assert entry["source_ids"] == ["osm-relation:1", "osm-way:2"]
    assert entry["source_count"] == 2
    assert entry["source_id"] in entry["source_ids"]
    assert entry["sha256"] == sha


def test_validator_enforces_per_archetype_contract_and_is_modeled_bool() -> None:
    legacy = json.loads((_TWIN_STATIC / "lake-1.json").read_text(encoding="utf-8"))
    sea = json.loads((_TWIN_STATIC / "lake-31.json").read_text(encoding="utf-8"))
    river = json.loads((_TWIN_STATIC / "lake-21.json").read_text(encoding="utf-8"))

    non_bool = json.loads(json.dumps(legacy))
    non_bool["bathymetry"]["is_modeled"] = "true"
    assert any(
        "bathymetry.is_modeled must be bool" in issue for issue in validate_twin_bundle(non_bool)
    )

    sea_unmodeled = json.loads(json.dumps(sea))
    sea_unmodeled["bathymetry"]["is_modeled"] = False
    assert any(
        "bathymetry.marine_bathymetry_matched must set is_modeled=true" in issue
        for issue in validate_twin_bundle(sea_unmodeled)
    )

    river_modeled = json.loads(json.dumps(river))
    river_modeled["bathymetry"]["is_modeled"] = True
    assert any(
        "bathymetry.no_bathymetry must set is_modeled=false" in issue
        for issue in validate_twin_bundle(river_modeled)
    )

    missing_lake_contract = json.loads(json.dumps(legacy))
    removed = missing_lake_contract["entities"]["contract"].pop("flora_reedbed")
    assert removed
    missing_lake_contract["entities"]["registry"].remove("flora_reedbed")
    assert any(
        "entities.contract must contain all 17 legacy canonical entity ids" in issue
        for issue in validate_twin_bundle(missing_lake_contract)
    )

    missing_v2_contract = json.loads(json.dumps(sea))
    removed_v2 = missing_v2_contract["entities"]["contract"].pop("aqua_seagrass_posidonia")
    assert removed_v2
    missing_v2_contract["entities"]["registry"].remove("aqua_seagrass_posidonia")
    assert any(
        "entities.contract must contain all 26 v2 canonical entity ids" in issue
        for issue in validate_twin_bundle(missing_v2_contract)
    )

    lake_with_v2 = json.loads(json.dumps(sea))
    lake_with_v2["archetype"] = "lake"
    assert any(
        "entities.contract must contain all 17 legacy canonical entity ids" in issue
        for issue in validate_twin_bundle(lake_with_v2)
    )

    sea_with_legacy_registry = json.loads(json.dumps(sea))
    sea_with_legacy_registry["entities"]["registry"] = [
        canonical_id
        for canonical_id in sea_with_legacy_registry["entities"]["registry"]
        if canonical_id in set(legacy["entities"]["contract"])
    ]
    assert any(
        "entities.registry must contain all 26 v2 canonical entity ids" in issue
        for issue in validate_twin_bundle(sea_with_legacy_registry)
    )


def _write_synthetic_inputs(base: Path) -> dict[str, Path]:
    cache_dir = base / "cache"
    geometry_dir = base / "geometry"
    habitat_dir = base / "habitat"
    db_path = base / "synthetic.sqlite"
    for directory in (cache_dir, geometry_dir, habitat_dir):
        directory.mkdir(parents=True, exist_ok=True)
    # Synthetic OSM polygon near Salda so lake 17 resolves to N37E029 + N36E027 tiles.
    polygon = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"osm_id": 1},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [29.65, 37.52],
                            [29.72, 37.52],
                            [29.72, 37.58],
                            [29.65, 37.58],
                            [29.65, 37.52],
                        ]
                    ],
                },
            }
        ],
    }
    geojson_path = geometry_dir / "osm-17.geojson"
    geo_bytes = json.dumps(polygon, separators=(",", ":")).encode("utf-8")
    geojson_path.write_bytes(geo_bytes)
    manifest = {
        "source_url": "https://example.invalid/osm-17",
        "retrieved_at": "2026-12-26T00:00:00Z",
        "source_sha256": hashlib.sha256(geo_bytes).hexdigest(),
        "attribution": "© OpenStreetMap contributors",
        "match_method": "spatial_join",
        "confidence": 0.8,
    }
    (geometry_dir / "osm-17.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    dem_path = cache_dir / "dem" / "Copernicus_DSM_COG_10_N37_00_E029_00_DEM.tif"
    dem_path.parent.mkdir(parents=True, exist_ok=True)
    dem = np.full((64, 64), 1200.0, dtype=np.float32)
    dem[29:, :] = 2000.0
    with rasterio.open(
        dem_path,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(29.0, 38.0, 1.0 / 64.0, 1.0 / 64.0),
    ) as dst:
        dst.write(dem, 1)
    wc_path = cache_dir / "worldcover" / "ESA_WorldCover_10m_2021_v200_N36E027_Map.tif"
    wc_path.parent.mkdir(parents=True, exist_ok=True)
    wc = np.full((64, 64), 30, dtype=np.uint8)
    wc[:8, :] = 10
    with rasterio.open(
        wc_path,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(27.0, 39.0, 3.0 / 64.0, 3.0 / 64.0),
    ) as dst:
        dst.write(wc, 1)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, name_en TEXT,"
            " type TEXT, basin TEXT, lat REAL, lon REAL, area_km2 REAL)"
        )
        conn.execute(
            "INSERT INTO water_bodies VALUES (17, 'Sentetik Göl', 'Synthetic Lake', 'lake',"
            " 'Test', 37.55, 29.685, 1.0)"
        )
        conn.execute(
            "CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,"
            " water_body_id INTEGER, property_key TEXT, value_si REAL, unit_si TEXT,"
            " quote_span TEXT, extraction_method TEXT, confidence REAL,"
            " measurement_kind TEXT, page_no INTEGER)"
        )
        conn.executemany(
            "INSERT INTO measurements (paper_id, water_body_id, property_key, value_si,"
            " unit_si, quote_span, extraction_method, confidence, measurement_kind, page_no)"
            " VALUES (?, 17, ?, ?, ?, ?, 'pattern-v1', 0.9, 'observation', ?)",
            [
                (1, "depth", 100.0, "m", "maksimum derinliği 100 m", 1),
                (1, "depth", 90.0, "m", "en derin yeri 90 m", 2),
                (2, "ph", 9.2, "", "pH değeri 9.2", 3),
                (3, "geology_note", 1.0, "", "Salda karstik bir göldür", 4),
            ],
        )
    (habitat_dir / "features.jsonl").write_text(
        json.dumps(
            {
                "feature_id": "f1",
                "feature_key": "microbialite",
                "water_body_id": "17",
                "review_status": "human_verified",
                "paper_id": "1",
                "page_no": 1,
                "quote_span": "mikrobiyalit",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (habitat_dir / "traits.jsonl").write_text(
        json.dumps(
            {
                "trait_id": "t1",
                "trait_key": "microbialite_field",
                "water_body_id": "17",
                "review_status": "human_verified",
                "paper_id": "1",
                "page_no": 1,
                "quote_span": "mikrobiyalit alanı",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (habitat_dir / "occurrences.jsonl").write_text("", encoding="utf-8")
    return {
        "cache": cache_dir,
        "geometry": geometry_dir,
        "habitat": habitat_dir,
        "db": db_path,
    }


def test_offline_builder_rebuild_is_byte_identical(tmp_path: Path) -> None:
    inputs = _write_synthetic_inputs(tmp_path)
    outputs: list[bytes] = []
    bundles: list[dict] = []
    for _ in range(2):
        cache = TwinCache(inputs["cache"])
        bundle, raw = build_lake_bundle(
            lake_id=17,
            db_path=inputs["db"],
            geometry_dir=inputs["geometry"],
            habitat_dir=inputs["habitat"],
            cache=cache,
            offline=True,
        )
        outputs.append(raw)
        bundles.append(bundle)
    assert outputs[0] == outputs[1]
    assert bundles[0] == bundles[1]
    assert validate_twin_bundle(bundles[0]) == ()
    assert bundles[0]["bathymetry"]["max_depth_m"] == 100.0
    assert bundles[0]["bathymetry"]["status"] == "modeled_fallback"
    assert bundles[0]["meta"]["shore_dist_convention"].startswith("signed meters")
    assert bundles[0]["provenance_sources"][0]["kind"] == "geospatial_measured"
    assert bundles[0]["provenance"]["geospatial_measured"]
    modeled = [p for p in bundles[0]["provenance_sources"] if p["kind"] == "geospatial_modeled"]
    assert modeled and modeled[0]["fallback"] is True
    assert bundles[0]["provenance"]["geospatial_modeled"][0]["fallback_flag"] is True
    observation = bundles[0]["provenance"]["observation"]
    assert observation
    assert any(row["provenance_id"] == "obs:measurement:4" for row in observation)
    assert any("karstik" in row["quote_span"] for row in observation)
    karst_items = [
        item
        for item in bundles[0]["entities"]["items"]
        if item["canonical_id"] == "geo_karst_limestone"
    ]
    assert karst_items
    assert all(
        item["evidence_gate"]["evidence_type"] == "paper_observation"
        and "obs:measurement:4" in item["evidence_gate"]["evidence_ids"]
        for item in karst_items
    )
    lake_items = bundles[0]["entities"]["items"]
    assert all(item["evidence_gate"]["passed"] for item in lake_items)
    assert bundles[0]["entities"]["guild_counts"]["fauna_evidence_gated"] == {
        "fauna_pearl_mullet": 0,
        "fauna_waterfowl_flamingo": 0,
        "fauna_freshwater_fish": 0,
    }
    out_dir = tmp_path / "static"
    manifest = write_static_exports(out_dir, [(bundles[0], outputs[0])])
    assert manifest["lakes"][0]["bytes"] == len(outputs[0])
    assert (out_dir / "lake-17.json").read_bytes() == outputs[0]
    assert (out_dir / "lake-17.twb").is_file()
    assert (out_dir / "manifest.json").is_file()
    assert (
        manifest["lakes"][0]["twb_sha256"]
        == hashlib.sha256((out_dir / "lake-17.twb").read_bytes()).hexdigest()
    )
    re_finalized = finalize_bundle(bundles[0])
    assert encode_bundle(re_finalized) == outputs[0]


def _write_synthetic_hydrolakes_zip(
    path: Path,
    features: list[dict],
) -> None:
    """Build a tiny official-layout HydroLAKES shapefile zip for offline tests."""
    import zipfile

    fields = [
        ("Hylak_id", "N", 9, 0),
        ("Lake_name", "C", 40, 0),
        ("Country", "C", 35, 0),
        ("Lake_area", "N", 13, 2),
        ("Pour_long", "N", 13, 6),
        ("Pour_lat", "N", 13, 6),
    ]
    header_len = 32 + 32 * len(fields) + 1
    record_len = 1 + sum(field[2] for field in fields)
    dbf = bytearray()
    dbf.extend(b"\x03" + b"\x00" * 3 + struct.pack("<I", len(features)))
    dbf.extend(struct.pack("<HH", header_len, record_len) + b"\x00" * 20)
    for name, ftype, length, decimals in fields:
        desc = bytearray(32)
        desc[: len(name)] = name.encode("ascii")
        desc[11] = ord(ftype)
        desc[16] = length
        desc[17] = decimals
        dbf.extend(desc)
    dbf.append(0x0D)
    shx = bytearray(100)
    shx[:4] = b"\x00\x00\x27\x0a"
    shp = bytearray(100)
    offset_words = 50
    for record_no, feature in enumerate(features, start=1):
        ring = [(float(x), float(y)) for x, y in feature["ring"]]
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        xs = [pt[0] for pt in ring]
        ys = [pt[1] for pt in ring]
        content = (
            struct.pack("<i", 5)
            + struct.pack("<4d", min(xs), min(ys), max(xs), max(ys))
            + struct.pack("<ii", 1, len(ring))
            + struct.pack("<i", 0)
            + b"".join(struct.pack("<dd", x, y) for x, y in ring)
        )
        content_words = len(content) // 2
        shx.extend(struct.pack(">II", offset_words, content_words))
        shp.extend(struct.pack(">II", record_no, content_words))
        shp.extend(content)
        offset_words += 4 + content_words

        def fmt(value: object, length: int, decimals: int, ftype: str) -> bytes:
            if ftype == "C":
                text = str(value)
                return text.ljust(length)[:length].encode("latin1")
            if decimals:
                return f"{float(value):.{decimals}f}".rjust(length).encode("ascii")
            return f"{int(value):d}".rjust(length).encode("ascii")

        values = [
            (feature["hylak_id"], 9, 0, "N"),
            (feature["lake_name"], 40, 0, "C"),
            ("Turkey", 35, 0, "C"),
            (feature.get("area_km2", 1.0), 13, 2, "N"),
            (feature.get("pour_lon", feature["ring"][0][0]), 13, 6, "N"),
            (feature.get("pour_lat", feature["ring"][0][1]), 13, 6, "N"),
        ]
        dbf.append(0x20)
        for (_name, ftype, length, decimals), (value, vlen, vdec, vtype) in zip(
            fields, values, strict=True
        ):
            assert ftype == vtype and length == vlen and decimals == vdec
            dbf.extend(fmt(value, length, decimals, ftype))
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        base = "HydroLAKES_polys_v10_shp/HydroLAKES_polys_v10"
        archive.writestr(base + ".dbf", bytes(dbf))
        archive.writestr(base + ".shp", bytes(shp))
        archive.writestr(base + ".shx", bytes(shx))


def _tuz_ring() -> list[tuple[float, float]]:
    return [
        (33.27, 38.67),
        (33.27, 38.73),
        (33.33, 38.73),
        (33.33, 38.67),
        (33.27, 38.67),
    ]


def test_hydrolakes_index_lookup_by_id_name_and_centroid(tmp_path: Path) -> None:
    from hydroindex_geometry.twin_fetch import (
        HYDROLAKES_ARCHIVE_KEY,
        TwinCache,
    )

    cache = TwinCache(tmp_path / "cache")
    archive = cache.root / HYDROLAKES_ARCHIVE_KEY
    _write_synthetic_hydrolakes_zip(
        archive,
        [
            {"hylak_id": 140, "lake_name": "Tuz", "ring": _tuz_ring(), "area_km2": 1290.0},
            {
                "hylak_id": 141,
                "lake_name": "Van",
                "ring": [(42.8, 38.5), (42.8, 38.7), (43.0, 38.7), (43.0, 38.5), (42.8, 38.5)],
            },
        ],
    )
    index_path, metadata = cache.ensure_hydrolakes_index(retrieved_at="2026-12-26T00:00:00Z")
    assert index_path.is_file()
    assert metadata["feature_count"] == 2
    assert metadata["license"] == "CC-BY-4.0"
    index = cache.load_hydrolakes_index(offline=True)
    assert index is not None
    assert index.lookup_by_hylak_id(140)["lake_name"] == "Tuz"
    entry, meta = index.lookup_by_name("Tuz Gölü", lon=33.3, lat=38.7)
    assert entry["hylak_id"] == 140
    assert meta["match_method"] == "hydrolakes_name_centroid"
    assert meta["confidence"] == 0.95
    centroid_entry, distance = index.lookup_by_centroid(33.3, 38.7)
    assert centroid_entry["hylak_id"] == 140
    assert distance < 5_000.0
    with pytest.raises(LookupError):
        index.lookup_by_hylak_id(999999)


def _write_tuz_bundle_inputs(base: Path) -> dict[str, Path]:
    from hydroindex_geometry.twin_fetch import HYDROLAKES_ARCHIVE_KEY, TwinCache

    cache_dir = base / "cache"
    geometry_dir = base / "geometry"
    habitat_dir = base / "habitat"
    db_path = base / "tuz.sqlite"
    for directory in (cache_dir, geometry_dir, habitat_dir):
        directory.mkdir(parents=True, exist_ok=True)
    cache = TwinCache(cache_dir)
    _write_synthetic_hydrolakes_zip(
        cache.root / HYDROLAKES_ARCHIVE_KEY,
        [{"hylak_id": 140, "lake_name": "Tuz", "ring": _tuz_ring(), "area_km2": 1290.0}],
    )
    cache.ensure_hydrolakes_index(retrieved_at="2026-12-26T00:00:00Z")
    dem_path = cache_dir / "dem" / "Copernicus_DSM_COG_10_N38_00_E033_00_DEM.tif"
    dem_path.parent.mkdir(parents=True, exist_ok=True)
    dem = np.full((64, 64), 1000.0, dtype=np.float32)
    dem[30:, :] = 1200.0
    with rasterio.open(
        dem_path,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(33.0, 39.0, 1.0 / 64.0, 1.0 / 64.0),
    ) as dst:
        dst.write(dem, 1)
    wc_path = cache_dir / "worldcover" / "ESA_WorldCover_10m_2021_v200_N36E033_Map.tif"
    wc_path.parent.mkdir(parents=True, exist_ok=True)
    wc = np.full((64, 64), 30, dtype=np.uint8)
    wc[:8, :] = 10
    with rasterio.open(
        wc_path,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(33.0, 39.0, 3.0 / 64.0, 3.0 / 64.0),
    ) as dst:
        dst.write(wc, 1)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE water_bodies (id INTEGER PRIMARY KEY, name_tr TEXT, name_en TEXT,"
            " type TEXT, basin TEXT, lat REAL, lon REAL, area_km2 REAL)"
        )
        conn.execute(
            "INSERT INTO water_bodies VALUES (2, 'Tuz Gölü', 'Salt Lake', 'lake',"
            " 'Konya Kapalı Havzası', 38.7, 33.3, 1300.0)"
        )
        conn.execute(
            "CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,"
            " water_body_id INTEGER, property_key TEXT, value_si REAL, unit_si TEXT,"
            " quote_span TEXT, extraction_method TEXT, confidence REAL,"
            " measurement_kind TEXT, page_no INTEGER)"
        )
        conn.execute(
            "INSERT INTO measurements (paper_id, water_body_id, property_key, value_si,"
            " unit_si, quote_span, extraction_method, confidence, measurement_kind, page_no)"
            " VALUES (1, 2, 'depth', 90.0, 'm', 'maksimum derinliği 90 m', 'pattern-v1', 0.9,"
            " 'observation', 1)"
        )
    for name in ("features.jsonl", "traits.jsonl", "occurrences.jsonl"):
        (habitat_dir / name).write_text("", encoding="utf-8")
    return {
        "cache": cache_dir,
        "geometry": geometry_dir,
        "habitat": habitat_dir,
        "db": db_path,
    }


def test_tuz_golu_resolves_shoreline_via_hydrolakes_and_builds(tmp_path: Path) -> None:
    inputs = _write_tuz_bundle_inputs(tmp_path)
    cache = TwinCache(inputs["cache"])
    bundle, raw = build_lake_bundle(
        lake_id=2,
        db_path=inputs["db"],
        geometry_dir=inputs["geometry"],
        habitat_dir=inputs["habitat"],
        cache=cache,
        offline=True,
    )
    assert validate_twin_bundle(bundle) == ()
    assert decode_bundle(raw) == bundle
    shoreline = bundle["shoreline"]
    assert shoreline["source"] == "hydrolakes"
    assert shoreline["source_id"] == "hydrolakes:Hylak_id:140"
    assert shoreline["license"] == "CC-BY-4.0"
    assert shoreline["geometry_record_sha256"] == shoreline["sha256"]
    assert len(shoreline["geometry_record_sha256"]) == 64
    assert bundle["meta"]["geometry_source"] == "hydrolakes"
    assert bundle["bathymetry"]["status"] == "modeled_fallback"
    assert bundle["bathymetry"]["fallback_flag"] is True
    assert "Hylak_id 140" in bundle["bathymetry"]["fallback_reason"]
    assert "no cached GLOBathy depth raster" in bundle["bathymetry"]["fallback_reason"]
    source = next(entry for entry in bundle["provenance_sources"] if entry["id"] == "prov:osm")
    assert source["dataset"] == "HydroLAKES v1.0 lake polygons"
    assert source["license"] == "CC-BY-4.0"
    assert source["source_kind"] == "hydrolakes"
    assert source["hylak_id"] == 140
    assert "grid" in bundle and bundle["grid"]["width"] <= 128


def test_globathy_sampling_validation_and_matched_bundle(tmp_path: Path) -> None:
    from hydroindex_geometry.twin_fetch import TwinCache
    from hydroindex_geometry.twin_raster import sample_globathy_depth

    grid = build_grid([33.0, 38.0, 33.2, 38.1], 38.05, max_dim=16)
    water = np.zeros((grid.height, grid.width), dtype=bool)
    water[2:8, 3:10] = True
    raster = tmp_path / "globathy.tif"
    values = np.full((64, 64), 40.0, dtype=np.float32)
    values[:, 32:] = 80.0
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=from_origin(33.0, 38.1, 0.2 / 64.0, 0.1 / 64.0),
    ) as dst:
        dst.write(values, 1)
    depth, max_depth, meta = sample_globathy_depth(raster, grid, water)
    assert depth.shape == (grid.height, grid.width)
    assert (depth[~water] == 0.0).all()
    assert max_depth == pytest.approx(80.0, abs=1e-4)
    assert meta["raster_width"] == 64 and meta["depth_sign"] == "positive"
    bad = tmp_path / "bad_nodata.tif"
    with rasterio.open(
        bad,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=from_origin(33.0, 38.1, 0.2 / 64.0, 0.1 / 64.0),
    ) as dst:
        dst.write(np.full((64, 64), -9999.0, dtype=np.float32), 1)
    with pytest.raises(ValueError, match="nodata/non-finite"):
        sample_globathy_depth(bad, grid, water)
    negative = tmp_path / "negative.tif"
    with rasterio.open(
        negative,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(33.0, 38.1, 0.2 / 64.0, 0.1 / 64.0),
    ) as dst:
        dst.write(np.full((64, 64), -5.0, dtype=np.float32), 1)
    with pytest.raises(ValueError, match="negative depth"):
        sample_globathy_depth(negative, grid, water)

    inputs = _write_synthetic_inputs(tmp_path / "bundle")
    cache = TwinCache(inputs["cache"])
    # Cache a matching HydroLAKES index entry and a real-format GLOBathy raster.
    from hydroindex_geometry.twin_fetch import HYDROLAKES_ARCHIVE_KEY

    _write_synthetic_hydrolakes_zip(
        cache.root / HYDROLAKES_ARCHIVE_KEY,
        [
            {
                "hylak_id": 14741,
                "lake_name": "Salda",
                "ring": [
                    (29.65, 37.52),
                    (29.65, 37.58),
                    (29.72, 37.58),
                    (29.72, 37.52),
                    (29.65, 37.52),
                ],
            }
        ],
    )
    cache.ensure_hydrolakes_index(retrieved_at="2026-12-26T00:00:00Z")
    synthetic_depth = tmp_path / "salda_globathy.tif"
    depth_values = np.full((64, 64), 60.0, dtype=np.float32)
    depth_values[:, 32:] = 120.0
    with rasterio.open(
        synthetic_depth,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=from_origin(29.5, 37.7, 0.4 / 64.0, 0.3 / 64.0),
    ) as dst:
        dst.write(depth_values, 1)
    cached = cache.cache_globathy_raster(
        14741, synthetic_depth, retrieved_at="2026-12-26T00:00:00Z"
    )
    assert cache.find_globathy_raster(14741)["sha256"] == cached["sha256"]
    bundle, raw = build_lake_bundle(
        lake_id=17,
        db_path=inputs["db"],
        geometry_dir=inputs["geometry"],
        habitat_dir=inputs["habitat"],
        cache=cache,
        offline=True,
    )
    assert validate_twin_bundle(bundle) == ()
    assert decode_bundle(raw) == bundle
    bathy = bundle["bathymetry"]
    assert bathy["status"] == "globathy_matched"
    assert bathy["fallback_flag"] is False
    assert bathy["dataset"] == "GLOBathy Bathymetry Rasters (v1)"
    assert bathy["model"] == "globathy_bathymetry_raster_v1"
    assert bathy["max_depth_m"] == pytest.approx(120.0, abs=0.5)
    assert bathy["dataset_license"] == "CC0-1.0"
    assert bathy["paper_license"] == "CC-BY-4.0"
    assert "fallback_reason" not in bathy
    modeled = [
        entry
        for entry in bundle["provenance"]["geospatial_modeled"]
        if entry["provenance_id"] == "prov:bathymetry"
    ]
    assert modeled and modeled[0]["dataset"] == "GLOBathy Bathymetry Rasters (v1)"
    assert modeled[0]["license"] == "CC0-1.0 (raster) / CC-BY-4.0 (paper)"
    assert modeled[0]["fallback_flag"] is False
    assert modeled[0]["paper_doi"] == "10.1038/s41597-022-01132-9"
    assert "match_method" in modeled[0] and "match_confidence" in modeled[0]
    assert len(gzip.compress(raw, compresslevel=9, mtime=0)) <= 150_000

    # Validation rejects matched status without GLOBathy provenance or positive depth.
    tampered = json.loads(json.dumps(bundle))
    for entry in tampered["provenance"]["geospatial_modeled"]:
        if entry.get("provenance_id") == "prov:bathymetry":
            entry["dataset"] = "modeled_parabolic_from_cited_max_depth"
    for entry in tampered["provenance_sources"]:
        if entry.get("id") == "prov:bathymetry":
            entry["dataset"] = "modeled_parabolic_from_cited_max_depth"
    tampered = finalize_bundle(tampered)
    issues = validate_twin_bundle(tampered)
    assert any("GLOBathy provenance" in issue for issue in issues)
    zero_depth = json.loads(json.dumps(bundle))
    zero_depth["bathymetry"]["max_depth_m"] = 0.0
    zero_depth = finalize_bundle(zero_depth)
    assert any("positive max_depth_m" in issue for issue in validate_twin_bundle(zero_depth))


def test_inspect_globathy_raster_derives_sign_units_and_rejects_mixed(tmp_path: Path) -> None:
    from hydroindex_geometry.twin_raster import inspect_globathy_raster

    transform = from_origin(29.0, 37.0, 0.001, 0.001)
    positive = tmp_path / "positive.tif"
    with rasterio.open(
        positive,
        "w",
        driver="GTiff",
        height=16,
        width=16,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=transform,
    ) as dst:
        values = np.full((16, 16), 12.5, dtype=np.float32)
        values[0, :] = -9999.0
        dst.write(values, 1)
    meta = inspect_globathy_raster(positive)
    assert meta["depth_sign"] == "positive"
    assert meta["depth_unit"] == "m"
    assert meta["crs"] == "EPSG:4326"
    assert meta["nodata"] == -9999.0
    assert meta["resolution_deg"] == [0.001, 0.001]
    assert meta["raster_max_m"] == pytest.approx(12.5, abs=1e-4)
    assert meta["nodata_pixel_count"] == 16

    negative = tmp_path / "negative.tif"
    with rasterio.open(
        negative,
        "w",
        driver="GTiff",
        height=16,
        width=16,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=transform,
    ) as dst:
        values = np.full((16, 16), -12.5, dtype=np.float32)
        values[0, :] = -9999.0
        dst.write(values, 1)
    assert inspect_globathy_raster(negative)["depth_sign"] == "negative"

    mixed = tmp_path / "mixed.tif"
    with rasterio.open(
        mixed,
        "w",
        driver="GTiff",
        height=16,
        width=16,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=transform,
    ) as dst:
        values = np.full((16, 16), -3.0, dtype=np.float32)
        values[0, :] = -9999.0
        values[1, 0] = 4.0
        dst.write(values, 1)
    with pytest.raises(ValueError, match="mixed/ambiguous"):
        inspect_globathy_raster(mixed)


def test_register_globathy_slice_verifies_digests_and_is_offline(tmp_path: Path) -> None:
    from hydroindex_geometry.twin_fetch import sha256_file

    cache = TwinCache(tmp_path / "cache")
    globathy_dir = cache.root / "globathy"
    globathy_dir.mkdir(parents=True)
    raster = globathy_dir / "Hylak_141.tif"
    transform = from_origin(42.0, 39.0, 0.001, 0.001)
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        height=16,
        width=16,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=transform,
    ) as dst:
        values = np.full((16, 16), 25.0, dtype=np.float32)
        values[0, :] = -9999.0
        dst.write(values, 1)
    digest = sha256_file(raster)
    manifest = {
        "archive_name": "Bathymetry_Rasters.zip",
        "archive_md5": "d848696696b5187541a7b572a9871cbe",
        "archive_bytes": 16727583261,
        "doi": "10.6084/m9.figshare.13404635.v1",
        "license": "CC0-1.0",
        "retrieved_at": "2026-12-26T17:31:17Z",
        "source_url": "https://ndownloader.figshare.com/files/28919850",
        "files": {
            "Hylak_141.tif": {
                "archive_member": "Bathymetry_Rasters/1_100K/141_bathymetry.tif",
                "bytes": raster.stat().st_size,
                "hylak_id": 141,
                "sha256": digest,
            }
        },
    }
    manifest_path = globathy_dir / "globathy-slice-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    summary = cache.register_globathy_slice()
    assert summary["verified_count"] == 1 and summary["registered_count"] == 1
    entry = cache.find_globathy_raster(141)
    assert entry["sha256"] == digest
    assert entry["depth_sign"] == "positive"
    assert entry["depth_unit"] == "m"
    assert entry["dataset_license"] == "CC0-1.0"
    assert entry["paper_doi"] == "10.1038/s41597-022-01132-9"
    assert entry["license"] == "CC0-1.0"
    assert entry["raw_archive_member"] == "Bathymetry_Rasters/1_100K/141_bathymetry.tif"
    assert (
        "depth_sign"
        in json.loads(cache.ledger_path.read_text(encoding="utf-8"))["globathy/Hylak_141.tif"]
    )
    assert cache.register_globathy_slice()["registered_count"] == 1

    bad_digest = json.loads(json.dumps(manifest))
    bad_digest["files"]["Hylak_141.tif"]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(bad_digest), encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        cache.register_globathy_slice()

    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    raster.unlink()
    with pytest.raises(FileNotFoundError, match="missing"):
        cache.register_globathy_slice()

    manifest_path.unlink()
    with pytest.raises(FileNotFoundError, match="manifest"):
        cache.register_globathy_slice()


def _depth_only_db(
    rows_by_lake: dict[int, list[tuple[int, int, float, str]]],
) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE measurements (id INTEGER PRIMARY KEY, paper_id INTEGER,"
        " water_body_id INTEGER, property_key TEXT, value_si REAL, unit_si TEXT,"
        " quote_span TEXT, extraction_method TEXT, confidence REAL,"
        " measurement_kind TEXT, page_no INTEGER)"
    )
    for lake_id, rows in rows_by_lake.items():
        for paper_id, page_no, value_m, quote in rows:
            conn.execute(
                "INSERT INTO measurements (paper_id, water_body_id, property_key, value_si,"
                " unit_si, quote_span, extraction_method, confidence, measurement_kind, page_no)"
                " VALUES (?, ?, 'depth', ?, 'm', ?, 'pattern-v1', 0.9, 'observation', ?)",
                (paper_id, lake_id, value_m, quote, page_no),
            )
    return conn


def test_depth_evidence_excludes_obruk_and_core_length_noise() -> None:
    from hydroindex_geometry.twin_cli import load_depth_evidence

    conn = _depth_only_db(
        {
            2: [
                (
                    589147,
                    10,
                    90.0,
                    "Obruğu: 1977 yılında oluşmuştur. Ağız çapı 30 m, derinliği 90 m olan obruk, "
                    "su tablasına ulaşmıştır (Canik & Arıgün, 2001).",
                ),
                (
                    589147,
                    10,
                    70.0,
                    "1972 yılında oluşan obruğun ağız çapı 12 m, derinliği 70 m olarak belirlenmiştir.",
                ),
                (
                    589147,
                    10,
                    8.5,
                    "1983 yılında oluşmuş obruğun ağız çapı 5 m, derinliği 8.5 m'dir.",
                ),
                (
                    107728,
                    1,
                    0.35,
                    "pH (7.37-8.12), su derinliği (8±1.00 cm-35±1.5 cm) ve bulanıklık değerleri.",
                ),
                (
                    107728,
                    1,
                    0.08,
                    "pH (7.37-8.12), su derinliği (8±1.00 cm-35±1.5 cm) ve bulanıklık değerleri.",
                ),
            ],
            15: [
                (
                    609132,
                    5,
                    15.0,
                    "Su derinliği 7.1 m 9.0 m 5.60 m 15.0 m 820 mm karotların lengths and values",
                ),
                (
                    609132,
                    5,
                    9.0,
                    "Su derinliği 7.1 m 9.0 m 5.60 m 15.0 m 820 mm karotların lengths and values",
                ),
                (
                    609132,
                    5,
                    0.6,
                    "Köyceğiz havzasından 7.1 m derinlikten alınan 600 mm uzuluğundaki "
                    "KÖYC-G01 karotunun alttan 50 mm'si çamurdan oluşmaktadır.",
                ),
            ],
            6: [
                (
                    212577,
                    9,
                    14.25,
                    "3,7 m derinlikte su ortamı başladığı düşünüldüğünde, 14,25 m yükseltide "
                    "su ortamı seviyesine ulaşılmıştır.",
                ),
                (
                    197064,
                    2,
                    3.0,
                    "genişliği 14 km, ortalama derinliği ise 3 m'dir.",
                ),
            ],
            3: [
                (
                    185009,
                    6,
                    4.2,
                    "su derinliğinin 4,2 m olduğu 1118,6 m kotuna inmeden, ekim alanını kapsar.",
                ),
                (
                    557577,
                    1,
                    11.0,
                    "gölün en derin yeri 11 m'yi bulmakla beraber ortalama su derinliği 6 m civarındadır.",
                ),
            ],
        }
    )
    try:
        tuz = load_depth_evidence(conn, 2)
        assert tuz["max_depth_m"] == 0.35
        assert "su derinliği" in tuz["max_depth_evidence"]["quote_span"].lower()
        assert "obruk" not in tuz["max_depth_evidence"]["quote_span"].lower()
        tuz_values = [row["value_m"] for row in tuz["depth_observations"]]
        assert tuz_values == [0.35, 0.08]
        koycegiz = load_depth_evidence(conn, 15)
        assert koycegiz["max_depth_m"] == 15.0
        # Conflicting genuine depth observations remain separate rows, never averaged.
        assert [row["value_m"] for row in koycegiz["depth_observations"]] == [15.0, 9.0]
        # Issue #101: Manyas stage-elevation quote (14.25 m yükseltide) is filtered
        # while the genuine lake-depth quote (3 m ortalama) is kept.
        manyas = load_depth_evidence(conn, 6)
        assert manyas["max_depth_m"] == 3.0
        assert [row["value_m"] for row in manyas["depth_observations"]] == [3.0]
        # A genuine depth quote that merely mentions another elevation value stays.
        beysehir = load_depth_evidence(conn, 3)
        assert sorted(row["value_m"] for row in beysehir["depth_observations"]) == [4.2, 11.0]
    finally:
        conn.close()


def test_depth_divergence_flag_threshold_and_direction() -> None:
    from hydroindex_geometry.twin_cli import build_depth_divergence

    evidence = {
        "max_depth_evidence": {
            "measurement_id": 1,
            "paper_id": 42,
            "page_no": 3,
            "quote_span": "maksimum derinlik 13.5 m",
            "extraction_method": "pattern-v1",
            "confidence": 0.9,
            "value_m": 13.5,
        }
    }
    over = build_depth_divergence(modeled_max_depth_m=177.21, depth_evidence=evidence)
    assert over["flagged"] is True and over["direction"] == "overestimate"
    assert over["ratio"] == 13.13
    under = build_depth_divergence(
        modeled_max_depth_m=31.19,
        depth_evidence={
            **evidence,
            "max_depth_evidence": {**evidence["max_depth_evidence"], "value_m": 184.0},
        },
    )
    assert under["flagged"] is True and under["direction"] == "underestimate"
    close = build_depth_divergence(
        modeled_max_depth_m=100.0,
        depth_evidence={
            **evidence,
            "max_depth_evidence": {**evidence["max_depth_evidence"], "value_m": 55.0},
        },
    )
    assert close["flagged"] is False and close["direction"] == "overestimate"
    aligned = build_depth_divergence(modeled_max_depth_m=13.5, depth_evidence=evidence)
    assert aligned["flagged"] is False and aligned["direction"] == "aligned"


def test_catalog_selection_excludes_noise_and_is_deterministic() -> None:
    from hydroindex_geometry.twin_cli import (
        CATALOG_PROFILES,
        is_excluded_noise_row,
        select_catalog_ids_from_rows,
    )

    assert is_excluded_noise_row({"id": 4525, "name_tr": "Water Pond - Animals"}) is True
    assert is_excluded_noise_row({"id": 999, "name_tr": "Havalandırma Tankı"}) is True
    assert is_excluded_noise_row({"id": 998, "name_tr": "Süs Havuzu"}) is True
    assert is_excluded_noise_row({"id": 1, "name_tr": "Van Gölü"}) is False

    names = {
        1: "Van Gölü",
        2: "Tuz Gölü",
        5: "Burdur Gölü",
        17: "Salda Gölü",
    }
    rows = [
        {
            "id": lake_id,
            "name_tr": names.get(lake_id, f"Göl {lake_id}"),
            "type": "lake",
            "lat": 38.0,
            "lon": 32.0,
        }
        for lake_id in CATALOG_PROFILES
    ]
    rows.append(
        {"id": 4525, "name_tr": "Water Pond - Animals", "type": "lake", "lat": 38.0, "lon": 39.0}
    )
    selected_a = select_catalog_ids_from_rows(
        rows,
        geometry_available=lambda lake_id: lake_id != 2953,
        depth_valid=lambda lake_id: lake_id != 4525,
    )
    selected_b = select_catalog_ids_from_rows(
        rows,
        geometry_available=lambda lake_id: lake_id != 2953,
        depth_valid=lambda lake_id: lake_id != 4525,
    )
    assert selected_a == selected_b
    assert len(selected_a) == len(CATALOG_PROFILES) - 1
    assert 20 <= len(selected_a) <= 50
    assert {1, 17, 5, 2} <= set(selected_a)
    assert 4525 not in selected_a and 2953 not in selected_a
    assert selected_a == sorted(selected_a)


def test_marine_depth_sampling_and_mask_vectorization(tmp_path: Path) -> None:
    from hydroindex_geometry.twin_raster import mask_to_polygons, sample_marine_depth

    grid = build_grid([29.5, 36.0, 30.0, 36.4], 36.2, max_dim=16)
    water = np.zeros((grid.height, grid.width), dtype=bool)
    water[:, grid.width // 2 :] = True
    raster = tmp_path / "marine.tif"
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        nodata=-9999.0,
        transform=from_origin(29.5, 36.4, 0.5 / 64.0, 0.4 / 64.0),
    ) as dst:
        values = np.full((64, 64), -120.0, dtype=np.float32)
        values[:, :16] = 300.0
        dst.write(values, 1)
    depth, max_depth, meta = sample_marine_depth(raster, grid, water)
    assert depth.shape == (grid.height, grid.width)
    assert (depth[~water] == 0.0).all()
    assert max_depth == pytest.approx(120.0, abs=1e-4)
    assert meta["valid_water_cells"] > 0 and meta["nodata_water_cells"] >= 0
    polys = mask_to_polygons(water, grid, min_component_cells=1)
    assert polys and polys[0]["type"] == "Polygon"
    ring = polys[0]["coordinates"][0]
    assert len(ring) >= 4 and ring[0] == ring[-1]

    bad = tmp_path / "land_only.tif"
    with rasterio.open(
        bad,
        "w",
        driver="GTiff",
        height=64,
        width=64,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=from_origin(29.5, 36.4, 0.5 / 64.0, 0.4 / 64.0),
    ) as dst:
        dst.write(np.full((64, 64), 250.0, dtype=np.float32), 1)
    with pytest.raises(ValueError, match="negative ocean"):
        sample_marine_depth(bad, grid, water)


def test_overpass_water_geojson_assembles_ways_and_relations() -> None:
    from hydroindex_geometry.twin_fetch import overpass_water_geojson

    payload = {
        "elements": [
            {
                "type": "way",
                "id": 1,
                "tags": {"natural": "water"},
                "geometry": [
                    {"lon": 35.0, "lat": 41.6},
                    {"lon": 35.1, "lat": 41.6},
                    {"lon": 35.1, "lat": 41.7},
                    {"lon": 35.0, "lat": 41.7},
                    {"lon": 35.0, "lat": 41.6},
                ],
            }
        ]
    }
    geojson = overpass_water_geojson(payload)
    assert geojson["type"] == "FeatureCollection"
    assert len(geojson["features"]) == 1
    assert geojson["features"][0]["geometry"]["type"] == "Polygon"
    assert geojson["source_osm_ids"] == ["way/1"]
