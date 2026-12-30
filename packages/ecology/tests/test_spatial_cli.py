"""Tests for PH.6 spatial GBIF bounding-box calculation and import CLI."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from hydroindex_ecology import spatial_cli

_GEOM_DIR = Path(__file__).resolve().parents[3] / "data" / "gold" / "geometry"


@pytest.mark.parametrize(
    ("filename", "expected_lon_range", "expected_lat_range"),
    [
        ("osm-1.geojson", (42.0, 44.0), (38.0, 39.2)),
        ("osm-4.geojson", (30.6, 31.3), (37.8, 38.4)),
        ("osm-17.geojson", (29.5, 29.8), (37.4, 37.7)),
    ],
)
def test_geojson_padded_bbox_real_lakes(
    filename: str,
    expected_lon_range: tuple[float, float],
    expected_lat_range: tuple[float, float],
) -> None:
    path = _GEOM_DIR / filename
    if not path.is_file():
        pytest.skip(f"missing geometry fixture: {path}")
    min_lon, min_lat, max_lon, max_lat = spatial_cli.geojson_padded_bbox(path)
    assert expected_lon_range[0] <= min_lon < max_lon <= expected_lon_range[1]
    assert expected_lat_range[0] <= min_lat < max_lat <= expected_lat_range[1]


def test_offline_spatial_cli_and_idempotent_merge(tmp_path: Path, capsys) -> None:
    van_geo = _GEOM_DIR / "osm-1.geojson"
    if not van_geo.is_file():
        pytest.skip("osm-1.geojson missing")

    raw_jsonl = tmp_path / "van_raw.jsonl"
    raw_rows = [
        {
            "key": 5001,
            "taxonKey": 2361843,
            "species": "Alburnus tarichi",
            "basisOfRecord": "HUMAN_OBSERVATION",
            "occurrenceStatus": "PRESENT",
            "license": "CC_BY_4_0",
            "decimalLongitude": 42.90,
            "decimalLatitude": 38.62,
            "coordinateUncertaintyInMeters": 50.0,
            "eventDate": "2023-07-01",
        },
        {
            "key": 5002,
            "taxonKey": 2119518,
            "species": "Arctodiaptomus spinosus",
            "basisOfRecord": "HUMAN_OBSERVATION",
            "occurrenceStatus": "PRESENT",
            "license": "CC_BY_NC_4_0",
            "decimalLongitude": 42.90,
            "decimalLatitude": 38.62,
            "coordinateUncertaintyInMeters": 50.0,
        },
        {
            "key": 5003,
            "taxonKey": 2366596,
            "species": "Cyprinus carpio",
            "basisOfRecord": "HUMAN_OBSERVATION",
            "occurrenceStatus": "PRESENT",
            "license": "CC0_1_0",
            "decimalLongitude": 32.85,
            "decimalLatitude": 39.92,
            "coordinateUncertaintyInMeters": 25.0,
        },
    ]
    raw_jsonl.write_text("\n".join(json.dumps(r) for r in raw_rows) + "\n", encoding="utf-8")

    out_dir = tmp_path / "habitat"
    merged = out_dir / "occurrences.jsonl"
    argv = [
        "--water-body-id",
        "1",
        "--geojson",
        str(van_geo),
        "--output-dir",
        str(out_dir),
        "--input-jsonl",
        str(raw_jsonl),
        "--merge-into",
        str(merged),
    ]
    assert spatial_cli.main(argv) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["accepted_count"] == 1
    assert summary["quarantined_count"] == 2
    assert summary["merged_total"] == 1

    # Re-running merge is idempotent (no duplicate rows)
    assert spatial_cli.main(argv) == 0
    summary_again = json.loads(capsys.readouterr().out)
    assert summary_again["merged_total"] == 1


def test_live_spatial_import_sends_bbox_params_and_writes_manifests(tmp_path: Path) -> None:
    poly_path = tmp_path / "pond.geojson"
    poly_path.write_text(
        json.dumps(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[42.8, 38.5], [43.0, 38.5], [43.0, 38.7], [42.8, 38.7], [42.8, 38.5]]
                    ],
                },
            }
        ),
        encoding="utf-8",
    )

    seen_urls: list[str] = []

    def fake_fetcher(url: str) -> bytes:
        seen_urls.append(url)
        return json.dumps(
            {
                "results": [
                    {
                        "key": 7001,
                        "taxonKey": 2361843,
                        "species": "Alburnus tarichi",
                        "basisOfRecord": "HUMAN_OBSERVATION",
                        "occurrenceStatus": "PRESENT",
                        "license": "CC_BY_4_0",
                        "decimalLongitude": 42.90,
                        "decimalLatitude": 38.60,
                        "coordinateUncertaintyInMeters": 30.0,
                    }
                ]
            }
        ).encode("utf-8")

    out_dir = tmp_path / "live_out"
    res = spatial_cli.run_spatial_import(
        water_body_id="1",
        geojson_path=poly_path,
        output_dir=out_dir,
        live=True,
        limit=10,
        max_pages=1,
        fetcher=fake_fetcher,
    )
    assert len(seen_urls) == 1
    assert "decimalLongitude=" in seen_urls[0]
    assert "decimalLatitude=" in seen_urls[0]
    assert "license=CC0_1_0" in seen_urls[0]
    assert "license=CC_BY_4_0" in seen_urls[0]
    assert "coordinateUncertaintyInMeters=0%2C500" in seen_urls[0]
    assert res["raw_record_count"] == 1
    assert res["accepted_count"] == 1
    assert (out_dir / "raw-1" / "fetch.manifest.json").is_file()
    assert (out_dir / "occurrences-1.manifest.json").is_file()


def test_two_body_merge_writes_combined_manifest(tmp_path: Path) -> None:
    poly_path = tmp_path / "lake.geojson"
    poly_path.write_text(
        json.dumps(
            {
                "type": "Polygon",
                "coordinates": [
                    [[42.8, 38.5], [43.0, 38.5], [43.0, 38.7], [42.8, 38.7], [42.8, 38.5]]
                ],
            }
        ),
        encoding="utf-8",
    )

    out_dir = tmp_path / "publish"
    out_dir.mkdir()
    merged = out_dir / "occurrences.jsonl"
    stale = out_dir / "occurrences-9.manifest.json"
    stale.write_text('{"output_jsonl": "occurrences-9.jsonl"}', encoding="utf-8")

    def raw_rows(key: int) -> list[dict]:
        return [
            {
                "key": key,
                "taxonKey": 2361843,
                "species": "Alburnus tarichi",
                "basisOfRecord": "HUMAN_OBSERVATION",
                "occurrenceStatus": "PRESENT",
                "license": "CC_BY_4_0",
                "decimalLongitude": 42.9,
                "decimalLatitude": 38.6,
                "coordinateUncertaintyInMeters": 25.0,
            }
        ]

    for body_id, key in (("1", 8001), ("2", 8002)):
        raw_path = tmp_path / f"raw-{body_id}.jsonl"
        raw_path.write_text(
            "\n".join(json.dumps(row) for row in raw_rows(key)) + "\n",
            encoding="utf-8",
        )
        result = spatial_cli.run_spatial_import(
            water_body_id=body_id,
            geojson_path=poly_path,
            output_dir=out_dir,
            input_jsonl=raw_path,
            merge_into=merged,
        )
        assert result["accepted_count"] == 1

    lines = merged.read_text(encoding="utf-8").splitlines()
    manifest_path = out_dir / "occurrences.manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["record_count"] == len(lines) == 2
    assert manifest["output_sha256"] == hashlib.sha256(merged.read_bytes()).hexdigest()
    assert [entry["water_body_id"] for entry in manifest["inputs"]] == ["1", "2"]
    for entry in manifest["inputs"]:
        body_path = out_dir / entry["output_jsonl"]
        assert body_path.is_file()
        assert entry["output_sha256"] == hashlib.sha256(body_path.read_bytes()).hexdigest()

    # The orphan per-body manifest is gone and the publish directory holds only
    # manifests whose referenced file exists and matches its recorded hash.
    assert not stale.exists()
    publish_manifests = list(out_dir.glob("*.manifest.json"))
    assert [path.name for path in publish_manifests] == ["occurrences.manifest.json"]
    for path in publish_manifests:
        data = json.loads(path.read_text(encoding="utf-8"))
        published = out_dir / data["output_jsonl"]
        assert published.is_file()
        assert data["output_sha256"] == hashlib.sha256(published.read_bytes()).hexdigest()

    # Re-importing a body keeps the merged file and manifest idempotent.
    raw_path = tmp_path / "raw-1.jsonl"
    raw_path.write_text(
        "\n".join(json.dumps(row) for row in raw_rows(8001)) + "\n", encoding="utf-8"
    )
    again = spatial_cli.run_spatial_import(
        water_body_id="1",
        geojson_path=poly_path,
        output_dir=out_dir,
        input_jsonl=raw_path,
        merge_into=merged,
    )
    assert again["merged_total"] == 2
    updated = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert updated["record_count"] == 2
    assert [entry["water_body_id"] for entry in updated["inputs"]] == ["1", "2"]
