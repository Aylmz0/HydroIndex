"""Operational CLI for PH.6 spatial GBIF bounding-box fetch and polygon linking.

Derives buffer-padded WGS-84 bounding boxes from licensed OSM lake GeoJSON
polygons, runs polite sequential GBIF fetches (or offline raw JSONL imports),
and streams every candidate occurrence through the strict spatial and
CC0/CC-BY gates.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections.abc import Iterable
from pathlib import Path

from hydroindex_ecology.atomic import atomic_write_text
from hydroindex_ecology.fetch import FetchConfig, Fetcher, http_fetcher, run_fetch
from hydroindex_ecology.spatial import (
    SHORE_BUFFER_METERS,
    load_geojson_polygons,
    write_gbif_occurrence_export,
)

_METERS_PER_DEGREE_LAT = 111_320.0


def _sha256_file(path: Path) -> str:
    """Compute a streaming SHA-256 hex digest without buffering the whole file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def geojson_padded_bbox(
    geojson_path: Path,
    *,
    buffer_m: float = SHORE_BUFFER_METERS,
) -> tuple[float, float, float, float]:
    """Return ``(min_lon, min_lat, max_lon, max_lat)`` padded by ``buffer_m``."""
    polygons = load_geojson_polygons(geojson_path)
    if not polygons:
        raise ValueError(f"no polygons found in {geojson_path}")

    lons: list[float] = []
    lats: list[float] = []
    for poly in polygons:
        for lon, lat in poly[0]:
            lons.append(lon)
            lats.append(lat)
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)

    mid_lat = 0.5 * (min_lat + max_lat)
    pad_lat = buffer_m / _METERS_PER_DEGREE_LAT
    pad_lon = buffer_m / (_METERS_PER_DEGREE_LAT * max(0.05, math.cos(math.radians(mid_lat))))
    return (
        round(max(-180.0, min_lon - pad_lon), 5),
        round(max(-90.0, min_lat - pad_lat), 5),
        round(min(180.0, max_lon + pad_lon), 5),
        round(min(90.0, max_lat + pad_lat), 5),
    )


def _occurrence_key(row: dict) -> tuple[str, str]:
    """Return the deduplication key for one occurrence row."""
    return (str(row.get("water_body_id") or ""), str(row.get("occurrence_id") or ""))


def _iter_jsonl_rows(path: Path) -> Iterable[tuple[tuple[str, str], dict]]:
    """Stream ``(key, row)`` pairs from a JSONL file."""
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            yield _occurrence_key(row), row


def _jsonl_line(row: dict) -> str:
    """Return one canonical JSONL line for an occurrence row."""
    return json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"


def _target_is_sorted(path: Path) -> bool:
    """Return True when an existing JSONL file is ordered by occurrence key."""
    previous: tuple[str, str] | None = None
    for key, _ in _iter_jsonl_rows(path):
        if previous is not None and key < previous:
            return False
        previous = key
    return True


def _merged_rows(
    target_jsonl: Path,
    source_rows: dict[tuple[str, str], dict],
) -> Iterable[dict]:
    """Merge a sorted target stream with sorted source rows, letting source win."""
    source_keys = sorted(source_rows)
    if target_jsonl.is_file() and not _target_is_sorted(target_jsonl):
        by_key: dict[tuple[str, str], dict] = {}
        for key, row in _iter_jsonl_rows(target_jsonl):
            by_key[key] = row
        by_key.update(source_rows)
        for key in sorted(by_key):
            yield by_key[key]
        return

    index = 0
    previous: tuple[str, str] | None = None
    if target_jsonl.is_file():
        for key, row in _iter_jsonl_rows(target_jsonl):
            if key == previous:
                continue
            previous = key
            while index < len(source_keys) and source_keys[index] < key:
                yield source_rows[source_keys[index]]
                index += 1
            if index < len(source_keys) and source_keys[index] == key:
                yield source_rows[source_keys[index]]
                index += 1
                continue
            yield row
    while index < len(source_keys):
        yield source_rows[source_keys[index]]
        index += 1


def _water_body_sort_key(entry: dict) -> tuple[int, int, str]:
    """Sort manifest inputs numerically when the water-body id is numeric."""
    body_id = str(entry.get("water_body_id") or "")
    if body_id.isdigit():
        return (0, int(body_id), body_id)
    return (1, 0, body_id)


def _archive_body_artifacts(output_dir: Path, source_jsonl: Path) -> None:
    """Move per-body outputs and manifests under ``inputs/`` or drop orphan manifests."""
    inputs_dir = output_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    if source_jsonl.parent == output_dir:
        source_manifest = source_jsonl.with_name(source_jsonl.stem + ".manifest.json")
        if source_jsonl.is_file():
            source_jsonl.replace(inputs_dir / source_jsonl.name)
            if source_manifest.is_file():
                source_manifest.replace(inputs_dir / source_manifest.name)
        else:
            source_manifest.unlink(missing_ok=True)

    for manifest_path in output_dir.glob("occurrences-*.manifest.json"):
        body_name = manifest_path.name.removesuffix(".manifest.json") + ".jsonl"
        body_path = output_dir / body_name
        if body_path.is_file():
            body_path.replace(inputs_dir / body_path.name)
            manifest_path.replace(inputs_dir / manifest_path.name)
        else:
            manifest_path.unlink()


def _write_merge_manifest(
    target_jsonl: Path,
    source_jsonl: Path,
    *,
    input_manifest: dict | None,
    record_count: int,
) -> None:
    """Write the combined manifest from the archived per-body manifests."""
    output_dir = target_jsonl.parent
    inputs_dir = output_dir / "inputs"
    if input_manifest is not None and input_manifest.get("water_body_id") is not None:
        body_id = str(input_manifest["water_body_id"])
        source_manifest = inputs_dir / f"occurrences-{body_id}.manifest.json"
        if not source_manifest.is_file():
            payload = dict(input_manifest)
            payload["output_jsonl"] = f"inputs/{source_jsonl.name}"
            atomic_write_text(
                source_manifest,
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            )

    entries = []
    for manifest_path in inputs_dir.glob("occurrences-*.manifest.json"):
        try:
            body_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        body_name = Path(str(body_manifest.get("output_jsonl") or "")).name
        if not (inputs_dir / body_name).is_file():
            continue
        entries.append(
            {
                "water_body_id": str(body_manifest.get("water_body_id") or ""),
                "output_jsonl": f"inputs/{body_name}",
                "output_sha256": body_manifest.get("output_sha256"),
                "raw_sha256": body_manifest.get("raw_sha256"),
                "accepted_count": body_manifest.get("accepted_count"),
                "quarantined_count": body_manifest.get("quarantined_count"),
            }
        )
    entries.sort(key=_water_body_sort_key)

    raw_digest = hashlib.sha256()
    for entry in entries:
        raw_digest.update(str(entry["raw_sha256"] or "").encode("ascii", "replace"))

    manifest = {
        "schema": "hydroindex-gbif-spatial-merged-v1",
        "output_jsonl": target_jsonl.name,
        "record_count": record_count,
        "output_sha256": _sha256_file(target_jsonl),
        "raw_sha256": raw_digest.hexdigest(),
        "inputs": entries,
    }
    atomic_write_text(
        target_jsonl.with_name(target_jsonl.stem + ".manifest.json"),
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )


def merge_occurrences_jsonl(
    source_jsonl: Path,
    target_jsonl: Path,
    *,
    input_manifest: dict | None = None,
) -> int:
    """Stream-merge deduplicated occurrence rows and write a combined manifest.

    The target is read once as a sorted stream and replaced atomically. Per-body
    artifacts move under ``inputs/`` so every manifest in the publish directory
    points at a file that is still there.
    """
    source_rows: dict[tuple[str, str], dict] = {}
    if source_jsonl.is_file():
        for key, row in _iter_jsonl_rows(source_jsonl):
            source_rows[key] = row

    target_jsonl.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_jsonl.with_name(target_jsonl.name + ".tmp")
    record_count = 0
    try:
        with tmp_path.open("w", encoding="utf-8") as handle:
            for row in _merged_rows(target_jsonl, source_rows):
                handle.write(_jsonl_line(row))
                record_count += 1
        os.replace(tmp_path, target_jsonl)
    finally:
        tmp_path.unlink(missing_ok=True)

    _archive_body_artifacts(target_jsonl.parent, source_jsonl)
    _write_merge_manifest(
        target_jsonl,
        source_jsonl,
        input_manifest=input_manifest,
        record_count=record_count,
    )
    return record_count


def _iter_jsonl_lines(path: Path) -> Iterable[str]:
    """Stream non-empty lines from a JSONL file."""
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield line


def run_spatial_import(
    *,
    water_body_id: str,
    geojson_path: Path,
    output_dir: Path,
    source_id: str = "gbif-occurrence-search",
    attribution_text: str = "GBIF occurrence records (CC0/CC-BY)",
    buffer_m: float = SHORE_BUFFER_METERS,
    input_jsonl: Path | None = None,
    live: bool = False,
    limit: int = 100,
    max_pages: int = 3,
    delay_seconds: float = 2.0,
    merge_into: Path | None = None,
    fetcher: Fetcher | None = None,
) -> dict:
    """Fetch (optional) and spatially filter GBIF occurrences for one water body."""
    if not live and input_jsonl is None:
        raise ValueError("either input_jsonl or live=True must be set")

    bbox = geojson_padded_bbox(geojson_path, buffer_m=buffer_m)
    output_dir.mkdir(parents=True, exist_ok=True)
    fetch_manifest: dict | None = None

    if live:
        raw_dir = output_dir / f"raw-{water_body_id}"
        cfg = FetchConfig(
            limit=limit,
            max_pages=max_pages,
            offset_step=limit,
            delay_seconds=delay_seconds,
            bbox=bbox,
            licenses=("CC0_1_0", "CC_BY_4_0"),
            max_uncertainty_m=buffer_m,
        )
        fetch_manifest = run_fetch(
            fetcher or http_fetcher(),
            raw_dir,
            config=cfg,
            source_id=source_id,
        )
        raw_jsonl_path = output_dir / f"raw-{water_body_id}.jsonl"
        tmp_raw = raw_jsonl_path.with_name(raw_jsonl_path.name + ".tmp")
        with tmp_raw.open("w", encoding="utf-8") as out_f:
            for artifact in fetch_manifest["artifacts"]:
                page_data = json.loads((raw_dir / artifact["path"]).read_text(encoding="utf-8"))
                for rec in page_data.get("results", []):
                    out_f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
        tmp_raw.replace(raw_jsonl_path)
        source_path = raw_jsonl_path
    else:
        assert input_jsonl is not None
        source_path = input_jsonl

    raw_sha = _sha256_file(source_path)
    out_jsonl = output_dir / f"occurrences-{water_body_id}.jsonl"
    q_jsonl = output_dir / f"occurrences-{water_body_id}-quarantine.jsonl"
    manifest_path = output_dir / f"occurrences-{water_body_id}.manifest.json"

    export_manifest = write_gbif_occurrence_export(
        _iter_jsonl_lines(source_path),
        water_body_id=str(water_body_id),
        geojson_path=geojson_path,
        source_id=source_id,
        attribution_text=attribution_text,
        raw_sha256=raw_sha,
        output_jsonl=out_jsonl,
        quarantine_jsonl=q_jsonl,
        manifest_path=manifest_path,
        buffer_m=buffer_m,
    )

    result = {
        "water_body_id": str(water_body_id),
        "bbox": list(bbox),
        "accepted_count": export_manifest["accepted_count"],
        "quarantined_count": export_manifest["quarantined_count"],
        "output_sha256": export_manifest["output_sha256"],
    }
    if fetch_manifest is not None:
        result["raw_record_count"] = fetch_manifest["raw_record_count"]
    if merge_into is not None:
        result["merged_total"] = merge_occurrences_jsonl(
            out_jsonl,
            merge_into,
            input_manifest=export_manifest,
        )
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--water-body-id", required=True)
    parser.add_argument("--geojson", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--buffer-m", type=float, default=SHORE_BUFFER_METERS)
    parser.add_argument("--source-id", default="gbif-occurrence-search")
    parser.add_argument("--attribution", default="GBIF occurrence records (CC0/CC-BY)")
    parser.add_argument("--merge-into", type=Path, default=None)

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--input-jsonl", type=Path, default=None)
    mode.add_argument("--live", action="store_true")

    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--max-pages", type=int, default=3)
    parser.add_argument("--delay-seconds", type=float, default=2.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning exit status 0 on success."""
    args = _build_parser().parse_args(argv)
    summary = run_spatial_import(
        water_body_id=str(args.water_body_id),
        geojson_path=args.geojson,
        output_dir=args.output_dir,
        source_id=args.source_id,
        attribution_text=args.attribution,
        buffer_m=args.buffer_m,
        input_jsonl=args.input_jsonl,
        live=args.live,
        limit=args.limit,
        max_pages=args.max_pages,
        delay_seconds=args.delay_seconds,
        merge_into=args.merge_into,
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
