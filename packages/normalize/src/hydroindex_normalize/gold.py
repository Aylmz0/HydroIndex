"""Gold layer export: measurements joined for analysis (Phase 4).

Reads the operational SQLite (read-only) and writes one explicit-schema
Parquet dataset: every measurement with its water body, article, and
journal context. Regenerable at any time; never hand-edited.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

GOLD_SCHEMA = {
    "measurement_id": pl.Int64,
    "paper_id": pl.Int64,
    "water_body_id": pl.Int64,
    "water_body": pl.String,
    "water_type": pl.String,
    "property_key": pl.String,
    "value": pl.Float64,
    "unit_raw": pl.String,
    "value_si": pl.Float64,
    "unit_si": pl.String,
    "uncertainty": pl.Float64,
    "time_start": pl.Int64,
    "time_end": pl.Int64,
    "page_no": pl.Int64,
    "table_ref": pl.String,
    "quote_span": pl.String,
    "confidence": pl.Float64,
    "extraction_method": pl.String,
    "measurement_kind": pl.String,
    "standard_body": pl.String,
    "lower_bound": pl.Float64,
    "upper_bound": pl.Float64,
    "source_x": pl.Float64,
    "column_key": pl.String,
    "quote_origin": pl.String,
    "text_artifact_id": pl.String,
    "unit_evidence_quote": pl.String,
    "normalization_rule": pl.String,
    "doi": pl.String,
    "pub_year": pl.Int64,
    "journal": pl.String,
}

AGGREGATE_SCHEMA = {
    "water_body_id": pl.Int64,
    "water_body": pl.String,
    "water_type": pl.String,
    "property_key": pl.String,
    "unit_si": pl.String,
    "measurement_kind": pl.String,
    "year": pl.Int64,
    "n_measurements": pl.Int64,
    "n_papers": pl.Int64,
    "n_values": pl.Int64,
    "min_value_si": pl.Float64,
    "max_value_si": pl.Float64,
}

_QUERY = """
SELECT m.id AS measurement_id, m.paper_id, m.water_body_id,
       b.name_tr AS water_body, b.type AS water_type,
       m.property_key, m.value, m.unit_raw, m.value_si, m.unit_si,
       m.uncertainty,
       CAST(NULLIF(substr(m.time_start, 1, 4), '') AS INTEGER) AS time_start,
       CAST(NULLIF(substr(m.time_end, 1, 4), '') AS INTEGER) AS time_end,
       m.page_no, m.table_ref,
       m.quote_span, m.confidence, m.extraction_method,
       m.measurement_kind, m.standard_body, m.lower_bound, m.upper_bound,
       m.source_x, m.column_key, m.quote_origin, m.text_artifact_id,
       m.unit_evidence_quote, m.normalization_rule,
       a.doi, CAST(NULLIF(substr(a.publication_date, 1, 4), '') AS INTEGER) AS pub_year,
       j.short_name AS journal
FROM measurements m
LEFT JOIN water_bodies b ON b.id = m.water_body_id
LEFT JOIN articles a ON a.id = m.paper_id
LEFT JOIN journals j ON j.id = a.journal_id
ORDER BY m.id
"""

_AGGREGATE_QUERY = """
SELECT m.water_body_id, b.name_tr AS water_body, b.type AS water_type,
       m.property_key, m.unit_si, m.measurement_kind,
       CASE
         WHEN length(trim(m.time_start)) = 4
          AND trim(m.time_start) GLOB '[0-9][0-9][0-9][0-9]'
         THEN CAST(trim(m.time_start) AS INTEGER)
       END AS year,
       COUNT(*) AS n_measurements,
       COUNT(DISTINCT m.paper_id) AS n_papers,
       COUNT(DISTINCT m.value_si) AS n_values,
       MIN(m.value_si) AS min_value_si,
       MAX(m.value_si) AS max_value_si
FROM measurements m
LEFT JOIN water_bodies b ON b.id = m.water_body_id
GROUP BY m.water_body_id, b.name_tr, b.type, m.property_key, m.unit_si,
         m.measurement_kind, year
ORDER BY m.water_body_id, m.property_key, m.unit_si, m.measurement_kind, year
"""

_BATCH = 2000


def export_gold(db_path: str | Path, out_path: str | Path) -> dict:
    """Export all measurements to a gold Parquet dataset.

    Streams row groups through a ParquetWriter: peak memory is one
    batch, never the corpus. Atomic rename; explicit schema so empty
    exports keep identical dtypes.

    Args:
        db_path: Miner SQLite path (opened read-only).
        out_path: Destination .parquet file.

    Returns:
        Dict with rows count.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    arrow_schema = pa.schema(
        [
            ("measurement_id", pa.int64()),
            ("paper_id", pa.int64()),
            ("water_body_id", pa.int64()),
            ("water_body", pa.string()),
            ("water_type", pa.string()),
            ("property_key", pa.string()),
            ("value", pa.float64()),
            ("unit_raw", pa.string()),
            ("value_si", pa.float64()),
            ("unit_si", pa.string()),
            ("uncertainty", pa.float64()),
            ("time_start", pa.int64()),
            ("time_end", pa.int64()),
            ("page_no", pa.int64()),
            ("table_ref", pa.string()),
            ("quote_span", pa.string()),
            ("confidence", pa.float64()),
            ("extraction_method", pa.string()),
            ("measurement_kind", pa.string()),
            ("standard_body", pa.string()),
            ("lower_bound", pa.float64()),
            ("upper_bound", pa.float64()),
            ("source_x", pa.float64()),
            ("column_key", pa.string()),
            ("quote_origin", pa.string()),
            ("text_artifact_id", pa.string()),
            ("unit_evidence_quote", pa.string()),
            ("normalization_rule", pa.string()),
            ("doi", pa.string()),
            ("pub_year", pa.int64()),
            ("journal", pa.string()),
        ]
    )
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = 0
    try:
        cursor = conn.execute(_QUERY)
        cols = [d[0] for d in cursor.description]
        with pq.ParquetWriter(tmp, arrow_schema, compression="zstd") as writer:
            while True:
                batch = cursor.fetchmany(_BATCH)
                if not batch:
                    break
                table = pa.Table.from_pylist(
                    [dict(zip(cols, row, strict=True)) for row in batch],
                    schema=arrow_schema,
                )
                writer.write_table(table)
                rows += len(batch)
    finally:
        conn.close()
    tmp.rename(out_path)
    return {"rows": rows}


def _file_sha256(path: Path) -> str:
    """Return a streaming SHA-256 for an artifact."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _verified_source_hash(source: Path, expected: str | None) -> str:
    """Hash a stable source snapshot and reject mismatched caller hashes."""
    source_hash = _file_sha256(source)
    if expected is not None and expected != source_hash:
        raise ValueError("snapshot_sha256 does not match the source database")
    return source_hash


def _publish_manifest(
    output: Path,
    source: Path,
    source_hash: str,
    rows: int,
    schema: dict[str, pl.DataType],
) -> dict:
    """Atomically write the shared reproducibility manifest."""
    manifest = {
        "schema_version": 1,
        "source_db": str(source),
        "snapshot_sha256": source_hash,
        "output": output.name,
        "output_sha256": _file_sha256(output),
        "rows": rows,
        "compression": "zstd",
        "schema": {name: str(dtype) for name, dtype in schema.items()},
        "generated_at": datetime.now(UTC).isoformat(),
    }
    manifest_path = output.with_suffix(".manifest.json")
    temporary = manifest_path.with_name(manifest_path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, manifest_path)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


def export_gold_snapshot(
    db_path: str | Path,
    out_path: str | Path,
    *,
    snapshot_sha256: str | None = None,
) -> dict:
    """Export measurements and atomically publish a reproducibility manifest.

    Args:
        db_path: Operational SQLite file, opened read-only by ``export_gold``.
        out_path: Destination Parquet file.
        snapshot_sha256: Known source hash; computed when omitted.

    Returns:
        Manifest dictionary with source/output hashes, schema and row count.
    """
    source = Path(db_path)
    output = Path(out_path)
    source_hash = _verified_source_hash(source, snapshot_sha256)
    result = export_gold(source, output)
    if _file_sha256(source) != source_hash:
        raise RuntimeError("source database changed during gold export")
    return _publish_manifest(output, source, source_hash, result["rows"], GOLD_SCHEMA)


def export_measurement_aggregates(
    db_path: str | Path,
    out_path: str | Path,
    *,
    snapshot_sha256: str | None = None,
) -> dict:
    """Export conflict-preserving measurement aggregates and a manifest.

    Groups retain counts, distinct values and min/max. They never average
    conflicting sources.

    Args:
        db_path: Operational SQLite file, opened read-only.
        out_path: Destination aggregate Parquet file.
        snapshot_sha256: Known source hash; verified when supplied.

    Returns:
        Manifest dictionary for the aggregate artifact.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    source = Path(db_path)
    output = Path(out_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    source_hash = _verified_source_hash(source, snapshot_sha256)
    temporary = output.with_suffix(".tmp")
    arrow_schema = pa.schema(
        [
            ("water_body_id", pa.int64()),
            ("water_body", pa.string()),
            ("water_type", pa.string()),
            ("property_key", pa.string()),
            ("unit_si", pa.string()),
            ("measurement_kind", pa.string()),
            ("year", pa.int64()),
            ("n_measurements", pa.int64()),
            ("n_papers", pa.int64()),
            ("n_values", pa.int64()),
            ("min_value_si", pa.float64()),
            ("max_value_si", pa.float64()),
        ]
    )
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    rows = 0
    try:
        cursor = conn.execute(_AGGREGATE_QUERY)
        columns = [description[0] for description in cursor.description]
        with pq.ParquetWriter(temporary, arrow_schema, compression="zstd") as writer:
            while batch := cursor.fetchmany(_BATCH):
                table = pa.Table.from_pylist(
                    [dict(zip(columns, row, strict=True)) for row in batch],
                    schema=arrow_schema,
                )
                writer.write_table(table)
                rows += len(batch)
        temporary.replace(output)
    finally:
        conn.close()
        temporary.unlink(missing_ok=True)
    if _file_sha256(source) != source_hash:
        raise RuntimeError("source database changed during aggregate export")
    return _publish_manifest(output, source, source_hash, rows, AGGREGATE_SCHEMA)


def main() -> None:
    """CLI entry point for the reproducible gold snapshot export."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Miner SQLite path")
    parser.add_argument("--output", required=True, help="Destination Parquet file")
    parser.add_argument("--snapshot-sha256", help="Known source SHA-256")
    parser.add_argument("--aggregate", action="store_true", help="Export grouped aggregates")
    args = parser.parse_args()
    exporter = export_measurement_aggregates if args.aggregate else export_gold_snapshot
    manifest = exporter(
        args.db,
        args.output,
        snapshot_sha256=args.snapshot_sha256,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
