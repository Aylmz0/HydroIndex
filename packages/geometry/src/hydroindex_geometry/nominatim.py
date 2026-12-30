"""One-time, cached OSM geometry import through Nominatim.

This is a deliberate offline import, not a generic geocoding service. It makes
at most one request per second, identifies the application, writes the raw
response with its SHA-256, and never presents a name match as proof of identity
without a centroid check. OSM data is ODbL 1.0 and attribution is mandatory.

Policy: https://operations.osmfoundation.org/policies/nominatim (accessed 2026-12-02).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path

from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.geoparquet import write_geoparquet
from hydroindex_geometry.model import GeometryRecord
from hydroindex_geometry.sqlite_meta import CREATE_GEOMETRY_SQL, insert_geometries

_USER_AGENT = "HydroIndex-research/0.1 (offline OSM geometry import)"
_BASE_URL = "https://nominatim.openstreetmap.org/search"
_MIN_INTERVAL = 1.0
_LICENSE = "ODbL-1.0"
_ATTRIBUTION = "© OpenStreetMap contributors"


def search_url(name: str) -> str:
    """Build a bounded Nominatim GeoJSON search URL."""
    query = urllib.parse.urlencode(
        {
            "q": f"{name}, Türkiye",
            "format": "geojson",
            "polygon_geojson": "1",
            "limit": "1",
            "countrycodes": "tr",
        }
    )
    return f"{_BASE_URL}?{query}"


def http_fetcher(url: str) -> bytes:
    """Fetch one URL with an identifying User-Agent and a hard timeout."""
    request = urllib.request.Request(
        url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def _bbox(coordinates: list) -> tuple[float, float, float, float]:
    """Return the bounding box of a nested Polygon coordinate list."""
    points: list[tuple[float, float]] = []

    def walk(value: object) -> None:
        if isinstance(value, (list, tuple)):
            if len(value) == 2 and all(isinstance(item, (int, float)) for item in value):
                points.append((float(value[0]), float(value[1])))
            else:
                for item in value:
                    walk(item)

    walk(coordinates)
    if not points:
        raise ValueError("empty polygon")
    longitudes = [point[0] for point in points]
    latitudes = [point[1] for point in points]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def _wkt(kind: str, coordinates: list) -> str:
    """Convert a narrow GeoJSON Polygon to WKT."""
    if kind != "Polygon":
        raise ValueError(f"unsupported geometry type: {kind}")
    ring = coordinates[0]
    if len(ring) < 4:
        raise ValueError("polygon ring needs at least four points")
    pairs = " ".join(f"{point[0]} {point[1]}" for point in ring if len(point) == 2)
    return f"POLYGON (({pairs}))"


def records_from_feature(
    feature: Mapping[str, object],
    *,
    water_body_id: int,
    centre: tuple[float, float],
    source_sha256: str,
    retrieved_at: str,
) -> list[GeometryRecord]:
    """Build one or more Polygon records, splitting a MultiPolygon by part.

    A MultiPolygon is stored as separate Polygon records so the narrow WKB
    encoder stays honest; each part keeps the same source hash and attribution.
    """
    properties = feature.get("properties")
    props = properties if isinstance(properties, Mapping) else {}
    osm_type = str(props.get("osm_type") or "").strip()
    osm_id = str(props.get("osm_id") or "").strip()
    if osm_type and osm_id:
        source_id = f"osm-{osm_type}:{osm_id}"
    else:
        source_id = f"nominatim-place:{props.get('place_id', 'unknown')}"
    geometry = feature.get("geometry")
    if not isinstance(geometry, Mapping):
        raise ValueError("Nominatim feature has no geometry")
    kind = str(geometry.get("type") or "")
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list):
        raise ValueError("Nominatim feature has no coordinates")
    if kind == "Polygon":
        parts = [(f"{source_id}", coordinates)]
    elif kind == "MultiPolygon":
        parts = [
            (f"{source_id}:part{index}", part)
            for index, part in enumerate(coordinates, start=1)
            if isinstance(part, list) and part
        ]
    else:
        raise ValueError(f"unsupported geometry type: {kind}")
    records = []
    for part_source_id, part_coordinates in parts:
        records.append(
            _record_for_polygon(
                part_source_id,
                part_coordinates,
                water_body_id=water_body_id,
                centre=centre,
                source_sha256=source_sha256,
                retrieved_at=retrieved_at,
            )
        )
    if not records:
        raise ValueError("empty MultiPolygon")
    return records


def record_from_feature(
    feature: Mapping[str, object],
    *,
    water_body_id: int,
    centre: tuple[float, float],
    source_sha256: str,
    retrieved_at: str,
) -> GeometryRecord:
    """Return the first polygon record, rejecting name-only or mismatched matches."""
    return records_from_feature(
        feature,
        water_body_id=water_body_id,
        centre=centre,
        source_sha256=source_sha256,
        retrieved_at=retrieved_at,
    )[0]


def _record_for_polygon(
    source_id: str,
    coordinates: list,
    *,
    water_body_id: int,
    centre: tuple[float, float],
    source_sha256: str,
    retrieved_at: str,
) -> GeometryRecord:
    """Build one Polygon record after the bounded centre check."""
    west, south, east, north = _bbox(coordinates)
    # The production centroid is a coarse representative point, not a measured
    # shoreline coordinate. Accept a bounded geographic neighbourhood and lower
    # confidence; never claim an exact centroid containment we cannot prove.
    mid_lat, mid_lon = (south + north) / 2, (west + east) / 2
    mean_lat = math.radians((centre[0] + mid_lat) / 2)
    dx = (centre[1] - mid_lon) * 111.32 * math.cos(mean_lat)
    dy = (centre[0] - mid_lat) * 110.57
    distance_km = math.hypot(dx, dy)
    if distance_km > 25:
        raise ValueError("geometry does not match the water-body centre")
    confidence = 0.9 if west <= centre[1] <= east and south <= centre[0] <= north else 0.8
    return GeometryRecord(
        water_body_id=str(water_body_id),
        source_id=source_id,
        license_id=_LICENSE,
        attribution=_ATTRIBUTION,
        source_sha256=source_sha256,
        geometry_type="Polygon",
        geometry_wkt=_wkt("Polygon", coordinates),
        match_method="spatial_join",
        confidence=confidence,
        bbox=(west, south, east, north),
        review_status="machine_checked",
        retrieved_at=retrieved_at,
    )


def import_water_body(
    *,
    water_body_id: int,
    name: str,
    centre: tuple[float, float],
    output_dir: Path,
    sqlite_path: Path,
    fetcher: Callable[[str], bytes] = http_fetcher,
    sleep: Callable[[float], None] = time.sleep,
    retrieved_at: str = "1970-01-01T00:00:00+00:00",
    raw_path: Path | None = None,
) -> dict:
    """Fetch (or reuse cached raw), hash, validate and store one geometry."""
    url = search_url(name)
    if raw_path is not None and raw_path.is_file():
        raw = raw_path.read_bytes()
    else:
        sleep(_MIN_INTERVAL)
        raw = fetcher(url)
    digest = hashlib.sha256(raw).hexdigest()
    payload = json.loads(raw)
    features = payload.get("features", [])
    if not features:
        raise ValueError(f"no OSM geometry found for {name}")
    records = records_from_feature(
        features[0],
        water_body_id=water_body_id,
        centre=centre,
        source_sha256=digest,
        retrieved_at=retrieved_at,
    )
    for record in records:
        issues = geometry_issues(record)
        if issues:
            raise ValueError(f"geometry gate rejected {name}: {', '.join(issues)}")
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = output_dir / f"osm-{water_body_id}.geojson"
    temporary = raw_path.with_name(raw_path.name + ".tmp")
    try:
        temporary.write_bytes(raw)
        os.replace(temporary, raw_path)
    finally:
        temporary.unlink(missing_ok=True)
    parquet_path = write_geoparquet(records, output_dir / f"osm-{water_body_id}.parquet")
    connection = sqlite3.connect(sqlite_path)
    try:
        for statement in CREATE_GEOMETRY_SQL:
            connection.execute(statement)
        connection.execute(
            "DELETE FROM geometry_metadata WHERE water_body_id = ? AND source_id LIKE 'osm-%'",
            (str(water_body_id),),
        )
        insert_geometries(connection, records)
        connection.commit()
    finally:
        connection.close()
    manifest = {
        "schema": "hydroindex-osm-geometry-v1",
        "water_body_id": water_body_id,
        "query_name": name,
        "source_url": url,
        "source_sha256": digest,
        "license_id": _LICENSE,
        "attribution": _ATTRIBUTION,
        "polygon_count": len(records),
        "match_method": records[0].match_method,
        "confidence": records[0].confidence,
        "bbox": list(records[0].bbox),
        "retrieved_at": retrieved_at,
        "raw_artifact": str(raw_path),
        "parquet_artifact": str(parquet_path),
        "policy": "https://operations.osmfoundation.org/policies/nominatim",
    }
    manifest_path = output_dir / f"osm-{water_body_id}.manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return manifest


def main(argv: list[str] | None = None) -> None:
    """CLI for a single polite OSM geometry import."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--water-body-id", type=int, required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--lon", type=float, required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--sqlite", required=True)
    parser.add_argument("--retrieved-at", default="1970-01-01T00:00:00+00:00")
    parser.add_argument("--raw", default="", help="Reuse an existing cached GeoJSON file")
    args = parser.parse_args(argv)
    manifest = import_water_body(
        water_body_id=args.water_body_id,
        name=args.name,
        centre=(args.lat, args.lon),
        output_dir=Path(args.output_dir),
        sqlite_path=Path(args.sqlite),
        retrieved_at=args.retrieved_at,
        raw_path=Path(args.raw) if args.raw else None,
    )
    print(
        json.dumps(
            {"water_body_id": manifest["water_body_id"], "sha256": manifest["source_sha256"]}
        )
    )


if __name__ == "__main__":
    main()
