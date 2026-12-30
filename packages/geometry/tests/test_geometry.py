"""Tests for geometry gates, import quarantine and GeoParquet output."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys

import pyarrow.parquet as pq
from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.geoparquet import encode_wkb, write_geoparquet
from hydroindex_geometry.importer import import_geojson_lines
from hydroindex_geometry.model import GeometryRecord
from hydroindex_geometry.sqlite_meta import CREATE_GEOMETRY_SQL, insert_geometries

SHA = "a" * 64


def _record(**changes: object) -> GeometryRecord:
    values = {
        "water_body_id": "1",
        "source_id": "osm-tr",
        "license_id": "ODbL-1.0",
        "attribution": "OpenStreetMap contributors",
        "source_sha256": SHA,
        "geometry_type": "Polygon",
        "geometry_wkt": "POLYGON ((42 38, 43 38, 43 39, 42 38))",
        "match_method": "explicit_id",
        "confidence": 0.9,
        "bbox": (42.0, 38.0, 43.0, 39.0),
    }
    values.update(changes)
    return GeometryRecord(**values)  # type: ignore[arg-type]


def test_geometry_gate_rejects_missing_evidence_and_bad_bbox() -> None:
    """Geometry without licence, hash or match method never publishes."""
    assert geometry_issues(_record()) == ()
    assert "missing_attribution" in geometry_issues(_record(attribution=""))
    assert "invalid_source_sha256" in geometry_issues(_record(source_sha256="xyz"))
    assert "unknown_match_method" in geometry_issues(_record(match_method="centroid_proximity"))
    assert "invalid_bbox" in geometry_issues(_record(bbox=(43.0, 38.0, 42.0, 39.0)))


def test_importer_streams_valid_and_quarantined_rows() -> None:
    """Bad geometry tokens get explicit reason codes, not silent drops."""
    valid = {
        "water_body_id": "1",
        "geometry_type": "Polygon",
        "coordinates": [[[42, 38], [43, 38], [43, 39], [42, 38]]],
        "confidence": 0.8,
    }
    bad = {"water_body_id": "2", "geometry_type": "MultiPolygon", "coordinates": []}
    results = list(
        import_geojson_lines(
            [json.dumps(valid), "not-json", json.dumps(bad)],
            source_id="osm-tr",
            license_id="ODbL-1.0",
            attribution="OpenStreetMap contributors",
            source_sha256=SHA,
            retrieved_at="2026-12-01T00:00:00Z",
        )
    )
    assert results[0].record is not None
    assert results[1].reason_codes == ("invalid_json",)
    assert results[2].reason_codes == ("unsupported_geometry",)


def test_wkb_encoder_is_deterministic_and_rejects_unknown_types() -> None:
    """WKB bytes are little-endian, stable and narrow."""
    first = encode_wkb("POINT (42 38)")
    assert first == encode_wkb("POINT (42 38)")
    assert first[:5] == b"\x01\x01\x00\x00\x00"
    assert len(first) == 21
    try:
        encode_wkb("GEOMETRYCOLLECTION EMPTY")
    except ValueError:
        pass
    else:
        raise AssertionError("unsupported geometry accepted")


def test_geoparquet_has_geo_metadata_and_stable_rows(tmp_path) -> None:
    """GeoParquet declares WKB and keeps deterministic row order."""
    second = _record(water_body_id="2", source_id="hydro lakes")
    path = write_geoparquet([second, _record()], tmp_path / "g.parquet")
    table = pq.read_table(path)
    assert table.num_rows == 2
    assert table.schema.metadata is not None
    assert b'"encoding":"WKB"' in table.schema.metadata[b"geo"]
    assert table.column("water_body_id").to_pylist() == ["1", "2"]


def test_sqlite_metadata_import_is_local_only(tmp_path) -> None:
    """Geometry schema lives in a disposable DB, never in measurements."""
    connection = sqlite3.connect(":memory:")
    try:
        for statement in CREATE_GEOMETRY_SQL:
            connection.execute(statement)
        assert insert_geometries(connection, [_record()]) == 1
        row = connection.execute(
            "SELECT match_method, confidence FROM geometry_metadata WHERE water_body_id = '1'"
        ).fetchone()
        assert row == ("explicit_id", 0.9)
        tables = {
            item[0]
            for item in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "measurements" not in tables
    finally:
        connection.close()


def test_nominatim_import_is_hashed_centre_checked_and_bounded(tmp_path) -> None:
    """OSM import caches raw bytes, checks the centre and stores licensed geometry."""
    import json

    from hydroindex_geometry.nominatim import import_water_body, record_from_feature

    ring = [[42.0, 38.0], [43.0, 38.0], [43.0, 39.0], [42.0, 39.0], [42.0, 38.0]]
    payload = {
        "features": [
            {
                "id": "way/1",
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {"name": "Van Gölü"},
            }
        ]
    }
    raw = json.dumps(payload).encode("utf-8")
    manifest = import_water_body(
        water_body_id=1,
        name="Van Gölü",
        centre=(38.5, 42.5),
        output_dir=tmp_path / "geometry",
        sqlite_path=tmp_path / "geometry.sqlite",
        fetcher=lambda _url: raw,
        sleep=lambda _seconds: None,
    )
    assert manifest["license_id"] == "ODbL-1.0"
    assert manifest["match_method"] == "spatial_join"
    assert manifest["source_sha256"] == hashlib.sha256(raw).hexdigest()
    assert manifest["source_url"].startswith("https://nominatim.openstreetmap.org/search")
    assert (tmp_path / "geometry" / "osm-1.geojson").read_bytes() == raw
    connection = sqlite3.connect(tmp_path / "geometry.sqlite")
    try:
        count = connection.execute(
            "SELECT COUNT(*) FROM geometry_metadata WHERE water_body_id = '1'"
        ).fetchone()[0]
    finally:
        connection.close()
    assert count == 1
    try:
        record_from_feature(
            payload["features"][0],
            water_body_id=1,
            centre=(40.0, 45.0),
            source_sha256="a" * 64,
            retrieved_at="x",
        )
    except ValueError as error:
        assert "centre" in str(error)
    else:
        raise AssertionError("centre mismatch accepted")


def test_multipolygon_is_split_into_polygon_records() -> None:
    """A MultiPolygon becomes separate Polygon records, not a dropped feature."""
    from hydroindex_geometry.nominatim import records_from_feature

    feature = {
        "properties": {"osm_type": "relation", "osm_id": 42},
        "geometry": {
            "type": "MultiPolygon",
            "coordinates": [
                [[[42.0, 38.0], [43.0, 38.0], [43.0, 39.0], [42.0, 38.0]]],
                [[[42.1, 38.1], [43.1, 38.1], [43.1, 39.1], [42.1, 38.1]]],
            ],
        },
    }
    records = records_from_feature(
        feature,
        water_body_id=7,
        centre=(38.5, 42.5),
        source_sha256="a" * 64,
        retrieved_at="2026-12-02T00:00:00Z",
    )
    assert len(records) == 2
    assert [record.source_id for record in records] == [
        "osm-relation:42:part1",
        "osm-relation:42:part2",
    ]
    assert all(record.geometry_type == "Polygon" for record in records)


def test_cli_writes_hash_manifest(tmp_path) -> None:
    """CLI quarantines bad rows and records source/parquet hashes."""
    source = tmp_path / "g.jsonl"
    source.write_text(
        json.dumps(
            {
                "water_body_id": "1",
                "geometry_type": "Point",
                "coordinates": [42.0, 38.0],
                "confidence": 0.9,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "hydroindex_geometry.cli",
            "--input",
            str(source),
            "--sqlite",
            str(tmp_path / "g.sqlite"),
            "--geoparquet",
            str(tmp_path / "g.parquet"),
            "--source-id",
            "osm-tr",
            "--license-id",
            "ODbL-1.0",
            "--attribution",
            "OSM contributors",
            "--retrieved-at",
            "2026-12-01T00:00:00Z",
            "--manifest",
            str(manifest),
        ],
        check=True,
    )
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["accepted_rows"] == 1
    assert payload["quarantined_rows"] == 0
    assert len(payload["parquet_sha256"]) == 64
