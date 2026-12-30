"""Tests for PH.6 spatial polygon/buffer GBIF occurrence linking and license gates."""

from __future__ import annotations

import json
import math
from pathlib import Path

from hydroindex_ecology.fetch import FetchConfig, page_url
from hydroindex_ecology.spatial import (
    load_geojson_polygons,
    point_in_polygon,
    write_gbif_occurrence_export,
)

_VAN_GEOJSON = Path(__file__).resolve().parents[3] / "data" / "gold" / "geometry" / "osm-1.geojson"
_RAW_SHA = "a" * 64


def _shore_buffer_point() -> tuple[float, float]:
    """Compute a deterministic point ~150 m outside Van's easternmost vertex."""
    polygons = load_geojson_polygons(_VAN_GEOJSON)
    ring = polygons[0][0]
    east_lon, east_lat = max(ring, key=lambda pt: pt[0])
    # ~150 m east in degrees longitude
    d_lon = 150.0 / (111_320.0 * math.cos(math.radians(east_lat)))
    pt = (east_lon + d_lon, east_lat)
    assert not any(point_in_polygon(pt[0], pt[1], poly) for poly in polygons)
    return pt


def _gbif_row(**overrides: object) -> str:
    base: dict[str, object] = {
        "key": 1001,
        "taxonKey": 2361843,
        "species": "Alburnus tarichi",
        "basisOfRecord": "HUMAN_OBSERVATION",
        "occurrenceStatus": "PRESENT",
        "license": "CC_BY_4_0",
        "decimalLongitude": 42.90,
        "decimalLatitude": 38.62,
        "coordinateUncertaintyInMeters": 50.0,
        "eventDate": "2022-06-15",
    }
    base.update(overrides)
    return json.dumps(base)


def test_fetch_config_bbox_populates_gbif_url() -> None:
    cfg = FetchConfig(bbox=(42.1, 38.2, 43.7, 39.0))
    url = page_url(cfg, 0)
    assert "decimalLongitude=42.1%2C43.7" in url
    assert "decimalLatitude=38.2%2C39.0" in url


def test_van_spatial_gates_and_threatened_suppression(tmp_path: Path) -> None:
    shore_lon, shore_lat = _shore_buffer_point()
    lines = [
        _gbif_row(key=1),  # inside Van, CC-BY-4.0
        _gbif_row(key=2, decimalLongitude=shore_lon, decimalLatitude=shore_lat, license="CC0_1_0"),
        _gbif_row(key=3, decimalLongitude=32.85, decimalLatitude=39.92),  # Ankara -> outside
        _gbif_row(key=4, coordinateUncertaintyInMeters=1500.0),  # > 500 m buffer
        _gbif_row(key=5, license="CC_BY_NC_4_0"),  # NC disallowed
        _gbif_row(key=6, license="UNKNOWN"),  # unknown disallowed
        _gbif_row(key=7, basisOfRecord="LITERATURE"),  # mention not occurrence
        _gbif_row(key=8, iucnRedListCategory="EN"),  # threatened -> suppress coords
    ]
    out_jsonl = tmp_path / "van-occurrences.jsonl"
    q_jsonl = tmp_path / "van-quarantine.jsonl"
    manifest_path = tmp_path / "van-occurrences.manifest.json"

    manifest = write_gbif_occurrence_export(
        lines,
        water_body_id="1",
        geojson_path=_VAN_GEOJSON,
        source_id="gbif-van",
        attribution_text="GBIF CC0/CC-BY",
        raw_sha256=_RAW_SHA,
        output_jsonl=out_jsonl,
        quarantine_jsonl=q_jsonl,
        manifest_path=manifest_path,
    )

    assert manifest["accepted_count"] == 3
    assert manifest["quarantined_count"] == 5

    accepted = {
        row["occurrence_id"]: row
        for row in (json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines())
    }
    assert accepted["1"]["match_method"] == "spatial_inside"
    assert accepted["1"]["coordinates_suppressed"] is False
    assert accepted["2"]["match_method"] == "spatial_shore_buffer"
    assert accepted["8"]["coordinates_suppressed"] is True
    assert accepted["8"]["latitude"] is None and accepted["8"]["longitude"] is None

    quarantined = {
        row["raw_id"]: row["reason_codes"]
        for row in (json.loads(line) for line in q_jsonl.read_text(encoding="utf-8").splitlines())
    }
    assert "outside_polygon_and_buffer" in quarantined["3"]
    assert "uncertainty_exceeds_buffer" in quarantined["4"]
    assert "license_not_cc0_or_ccby" in quarantined["5"]
    assert "license_not_cc0_or_ccby" in quarantined["6"]
    assert "literature_mention_not_occurrence" in quarantined["7"]
