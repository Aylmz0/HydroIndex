"""CLI for offline geometry metadata import into local artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.geoparquet import write_geoparquet
from hydroindex_geometry.importer import import_geojson_lines, source_digest
from hydroindex_geometry.model import GeometryRecord
from hydroindex_geometry.sqlite_meta import CREATE_GEOMETRY_SQL, insert_geometries


def main(argv: list[str] | None = None) -> None:
    """Import JSONL geometries into a local SQLite DB and GeoParquet file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True)
    parser.add_argument("--sqlite", required=True)
    parser.add_argument("--geoparquet", required=True)
    parser.add_argument("--source-id", required=True)
    parser.add_argument("--license-id", required=True)
    parser.add_argument("--attribution", required=True)
    parser.add_argument("--retrieved-at", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)

    source = Path(args.input)
    digest = source_digest(source)
    lines = source.read_text(encoding="utf-8").splitlines()
    accepted: list[GeometryRecord] = []
    quarantine: list[dict] = []
    for outcome in import_geojson_lines(
        lines,
        source_id=args.source_id,
        license_id=args.license_id,
        attribution=args.attribution,
        source_sha256=digest,
        retrieved_at=args.retrieved_at,
    ):
        if outcome.record is not None and not geometry_issues(outcome.record):
            accepted.append(outcome.record)
        else:
            quarantine.append(
                {
                    "raw_id": outcome.raw_id,
                    "reason_codes": list(outcome.reason_codes or ("unspecified",)),
                }
            )
    connection = sqlite3.connect(args.sqlite)
    try:
        for statement in CREATE_GEOMETRY_SQL:
            connection.execute(statement)
        inserted = insert_geometries(connection, accepted)
        connection.commit()
    finally:
        connection.close()
    parquet_path = write_geoparquet(accepted, Path(args.geoparquet))
    manifest = {
        "schema": "hydroindex-geometry-import-v1",
        "source_sha256": digest,
        "source_rows": len(lines),
        "accepted_rows": inserted,
        "quarantined_rows": len(quarantine),
        "quarantine": quarantine,
        "parquet_sha256": hashlib.sha256(parquet_path.read_bytes()).hexdigest(),
    }
    destination = Path(args.manifest)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"accepted": inserted, "quarantined": len(quarantine)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
