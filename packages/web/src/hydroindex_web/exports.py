"""Bounded, evidence-preserving observation exports for the Faz 6 atlas."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sqlite3
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import pyarrow as pa
import pyarrow.parquet as pq
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

MAX_EXPORT_ROWS = 100_000
MAX_EXPORT_BYTES = 50_000_000
EXPORT_BATCH_SIZE = 2_000
ATTRIBUTION = "HydroIndex/DergiPark; every row keeps paper, page, quote and method"
DERIVATION_METHOD = "hydroindex-observation-export-v1"
SOURCE_URL = "https://dergipark.org.tr/"

_EXPORT_FIELDS = (
    "measurement_id",
    "paper_id",
    "water_body_id",
    "property_key",
    "value",
    "unit_raw",
    "value_si",
    "unit_si",
    "time_start",
    "time_end",
    "page_no",
    "quote_span",
    "extraction_method",
    "confidence",
    "measurement_kind",
    "article_title",
    "journal",
    "source_url",
    "evidence_link",
    "source",
    "source_version",
    "license_id",
    "derivation_method",
    "retrieved_at",
)
_ARROW_SCHEMA = pa.schema(
    [
        ("measurement_id", pa.int64()),
        ("paper_id", pa.int64()),
        ("water_body_id", pa.int64()),
        ("property_key", pa.string()),
        ("value", pa.float64()),
        ("unit_raw", pa.string()),
        ("value_si", pa.float64()),
        ("unit_si", pa.string()),
        ("time_start", pa.string()),
        ("time_end", pa.string()),
        ("page_no", pa.int64()),
        ("quote_span", pa.string()),
        ("extraction_method", pa.string()),
        ("confidence", pa.float64()),
        ("measurement_kind", pa.string()),
        ("article_title", pa.string()),
        ("journal", pa.string()),
        ("source_url", pa.string()),
        ("evidence_link", pa.string()),
        ("source", pa.string()),
        ("source_version", pa.string()),
        ("license_id", pa.string()),
        ("derivation_method", pa.string()),
        ("retrieved_at", pa.string()),
    ]
)


def _csv_value(value: object) -> str:
    """Neutralize spreadsheet formula injection in text cells."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    text = str(value)
    if text and text.lstrip()[:1] in {"=", "+", "-", "@"}:
        return "'" + text
    return text


def _safe_source_url(value: object) -> str:
    """Keep only absolute HTTP(S) source URLs in exports."""
    text = str(value or "")
    parsed = urlparse(text)
    return text if parsed.scheme in {"http", "https"} and parsed.netloc else SOURCE_URL


def _license_id(metadata: object) -> str:
    """Prefer a recorded source license; fall back to the corpus terms label."""
    try:
        payload = json.loads(str(metadata or ""))
    except TypeError, ValueError:
        payload = {}
    if isinstance(payload, dict):
        for key in ("license", "license_id", "rights"):
            value = payload.get(key)
            if value:
                return f"source:{value}"
    return "DergiPark-terms"


def _export_row(row: sqlite3.Row, snapshot: str, retrieved_at: str) -> dict:
    """Map one SQL row to an attributed export record."""
    item = dict(row)
    item["source_url"] = _safe_source_url(item.get("source_url"))
    item["evidence_link"] = f"/makaleler/{item['paper_id']}#olcum-{item['measurement_id']}"
    item["source"] = ATTRIBUTION
    item["license_id"] = _license_id(item.get("source_metadata"))
    item["derivation_method"] = DERIVATION_METHOD
    item["source_version"] = snapshot
    item["retrieved_at"] = retrieved_at
    return {field: item.get(field) for field in _EXPORT_FIELDS}


def _query_rows(
    conn: sqlite3.Connection,
    where: str,
    params: list,
    limit: int,
    snapshot: str,
    retrieved_at: str,
):
    """Yield bounded export rows from one read-only connection."""
    article_columns = {row[1] for row in conn.execute("PRAGMA main.table_info(articles)")}
    metadata_expression = (
        "a.metadata AS source_metadata"
        if "metadata" in article_columns
        else "NULL AS source_metadata"
    )
    cursor = conn.execute(
        "SELECT m.id AS measurement_id, m.paper_id, m.water_body_id, m.property_key,"
        " m.value, m.unit_raw, m.value_si, m.unit_si, m.time_start, m.time_end,"
        " m.page_no, m.quote_span, m.extraction_method, m.confidence, m.measurement_kind,"
        " a.title AS article_title, j.short_name AS journal, a.pdf_url AS source_url,"
        f" {metadata_expression}"
        " FROM measurements m"
        " JOIN articles a ON a.id = m.paper_id"
        " JOIN journals j ON j.id = a.journal_id"
        f" WHERE {where} ORDER BY m.id LIMIT ?",
        (*params, limit),
    )
    while batch := cursor.fetchmany(EXPORT_BATCH_SIZE):
        for row in batch:
            yield _export_row(row, snapshot, retrieved_at)


def _spool(
    export_format: str,
    rows,
    output_dir: Path,
) -> tuple[Path, int]:
    """Write a bounded artifact to disk and return path plus exported row count."""
    suffix = {"csv": ".csv", "json": ".jsonl", "parquet": ".parquet"}[export_format]
    descriptor, name = tempfile.mkstemp(suffix=suffix, dir=output_dir)
    os.close(descriptor)
    path = Path(name)
    write_bytes = 0
    exported = 0
    try:
        if export_format in {"csv", "json"}:
            with path.open("wb") as target:
                if export_format == "csv":
                    buffer = io.StringIO()
                    writer = csv.writer(buffer, lineterminator="\n")

                    def write_record(record: dict) -> bytes:
                        buffer.seek(0)
                        buffer.truncate(0)
                        writer.writerow([_csv_value(record[field]) for field in _EXPORT_FIELDS])
                        return buffer.getvalue().encode("utf-8")

                    buffer.seek(0)
                    buffer.truncate(0)
                    writer.writerow(_EXPORT_FIELDS)
                    header_bytes = buffer.getvalue().encode("utf-8")
                    write_bytes += len(header_bytes)
                    target.write(header_bytes)
                else:
                    write_record = None
                for row in rows:
                    payload = (
                        write_record(row)
                        if export_format == "csv"
                        else (
                            json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                        ).encode("utf-8")
                    )
                    write_bytes += len(payload)
                    if write_bytes > MAX_EXPORT_BYTES:
                        raise HTTPException(status_code=413, detail="export byte cap exceeded")
                    target.write(payload)
                    exported += 1
        else:
            with pq.ParquetWriter(path, _ARROW_SCHEMA, compression="zstd") as writer:
                batch_rows = []
                for row in rows:
                    batch_rows.append(row)
                    exported += 1
                    if len(batch_rows) >= EXPORT_BATCH_SIZE:
                        writer.write_table(pa.Table.from_pylist(batch_rows, schema=_ARROW_SCHEMA))
                        batch_rows = []
                if batch_rows:
                    writer.write_table(pa.Table.from_pylist(batch_rows, schema=_ARROW_SCHEMA))
            if path.stat().st_size > MAX_EXPORT_BYTES:
                raise HTTPException(status_code=413, detail="export byte cap exceeded")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path, exported


def build_exports_router(
    session_factory: Callable[[], AbstractContextManager],
    observation_filter: Callable[[str], tuple[str, list[int]]],
    snapshot_hash: Callable[[], str],
    *,
    row_cap: int = MAX_EXPORT_ROWS,
) -> APIRouter:
    """Create the export router from the web app's read-only dependencies."""
    router = APIRouter(prefix="/api/v1/exports")

    @router.get("/observations", name="export_observations")
    def export_observations(
        format: str = Query(default="csv", pattern="^(csv|json|parquet)$"),
        water_body_id: int | None = None,
        property_key: str = Query(default="", alias="property"),
        unit: str = Query(default="", alias="unit"),
        from_year: int | None = Query(default=None, ge=1900, le=2199),
        to_year: int | None = Query(default=None, ge=1900, le=2199),
        method: str = "",
        limit: int = Query(default=10_000, ge=1, le=row_cap),
    ) -> StreamingResponse:
        """Export filtered observations with attribution and a manifest.

        Args:
            format: One of csv, json (line-delimited) or parquet.
            water_body_id: Optional water-body filter.
            property_key: Optional property filter.
            unit: Optional canonical-unit filter.
            from_year: Inclusive lower observation year.
            to_year: Inclusive upper observation year.
            method: Optional extraction-method filter.
            limit: Maximum exported rows.

        Returns:
            Streaming response with snapshot/query manifest headers.

        Raises:
            HTTPException: 422 for an inverted year range, 413 for the byte cap.
        """
        if from_year is not None and to_year is not None and from_year > to_year:
            raise HTTPException(status_code=422, detail="from_year > to_year")
        snapshot = snapshot_hash()
        filters = {
            "water_body_id": water_body_id,
            "property": property_key,
            "unit": unit,
            "from_year": from_year,
            "to_year": to_year,
            "method": method,
            "limit": limit,
        }
        descriptor = {**filters, "snapshot": snapshot, "format": format}
        query_hash = hashlib.sha256(
            json.dumps(descriptor, ensure_ascii=False, sort_keys=True).encode()
        ).hexdigest()

        predicate, predicate_params = observation_filter("m")
        clauses = [predicate]
        params: list = list(predicate_params)
        if water_body_id is not None:
            clauses.append("m.water_body_id = ?")
            params.append(water_body_id)
        if property_key:
            clauses.append("m.property_key = ?")
            params.append(property_key)
        if unit:
            clauses.append("m.unit_si = ?")
            params.append(unit)
        if from_year is not None:
            clauses.append("CAST(m.time_start AS INTEGER) >= ?")
            params.append(from_year)
        if to_year is not None:
            clauses.append("CAST(m.time_start AS INTEGER) <= ?")
            params.append(to_year)
        if method:
            clauses.append("m.extraction_method = ?")
            params.append(method)
        where = " AND ".join(clauses)
        retrieved_at = datetime.now(UTC).isoformat()
        session = session_factory()
        conn = session.__enter__()
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM measurements m"
                " JOIN articles a ON a.id = m.paper_id"
                " JOIN journals j ON j.id = a.journal_id"
                f" WHERE {where}",
                params,
            ).fetchone()[0]
            path, exported = _spool(
                format,
                _query_rows(conn, where, params, limit, snapshot, retrieved_at),
                Path(tempfile.gettempdir()),
            )
        except BaseException:
            session.__exit__(*sys.exc_info())
            raise
        session.__exit__(None, None, None)

        generated_at = datetime.now(UTC).isoformat()
        manifest = {
            "attribution": ATTRIBUTION,
            "data_snapshot_hash": snapshot,
            "derivation_method": DERIVATION_METHOD,
            "filters": filters,
            "format": format,
            "generated_at": generated_at,
            "license_id": "DergiPark-terms",
            "query_hash": query_hash,
            "retrieved_at": retrieved_at,
            "row_cap": row_cap,
            "byte_cap": MAX_EXPORT_BYTES,
            "source_url": SOURCE_URL,
            "source_version": snapshot,
            "total_count": total,
            "returned_count": exported,
            "truncated": exported < total,
        }
        content_type = {
            "csv": "text/csv; charset=utf-8",
            "json": "application/x-ndjson",
            "parquet": "application/vnd.apache.parquet",
        }[format]
        filename = "observations.jsonl" if format == "json" else f"observations.{format}"
        headers = {
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": content_type,
            "X-Data-Snapshot-Hash": snapshot,
            "X-Query-Hash": query_hash,
            "X-Export-Manifest": json.dumps(manifest, ensure_ascii=True, separators=(",", ":")),
            "X-Export-Total": str(total),
            "X-Export-Truncated": "true" if exported < total else "false",
        }

        def cleanup() -> None:
            path.unlink(missing_ok=True)

        def chunks() -> Iterator[bytes]:
            try:
                with path.open("rb") as source:
                    while chunk := source.read(256 * 1024):
                        yield chunk
            finally:
                cleanup()

        return StreamingResponse(chunks(), headers=headers, background=BackgroundTask(cleanup))

    return router
