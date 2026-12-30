"""Read-only measurement quality audit with an evidence-preserving quarantine.

The audit never rewrites the operational database. It streams measurement rows,
applies the shared normalization quality gates, and atomically publishes a JSON
summary plus JSONL quarantine artifact with the original evidence fields.

Usage:
    hydroindex-audit-measurements --db data/HydroIndex.sqlite --output-dir audit
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

from hydroindex_normalize.quality import (
    CLASSIFIER_VERSION,
    measurement_evidence_issues,
    measurement_quality_issues,
)

BATCH_SIZE = 1000
_COLUMNS = (
    "id",
    "paper_id",
    "water_body_id",
    "property_key",
    "value",
    "unit_raw",
    "unit_si",
    "value_si",
    "time_start",
    "time_end",
    "page_no",
    "quote_span",
    "extraction_method",
    "measurement_kind",
    "block_id",
    "quote_origin",
    "text_artifact_id",
)


def _sha256(path: Path) -> str:
    """Return a streaming SHA-256 for a database file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, text: str) -> None:
    """Write a complete text artifact and atomically publish it."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def audit_measurement_quality(
    db_path: str | Path,
    output_dir: str | Path,
    *,
    snapshot_sha256: str | None = None,
    current_year: int | None = None,
    batch_size: int = BATCH_SIZE,
) -> dict:
    """Audit measurements without modifying the source database.

    Args:
        db_path: Operational SQLite file.
        output_dir: Directory for summary and quarantine artifacts.
        snapshot_sha256: Known source hash; computed when omitted.
        current_year: Upper observed year; defaults to the current UTC year.
        batch_size: Positive streaming fetch size.

    Returns:
        Summary dictionary also written to ``measurement-quality-summary.json``.

    Raises:
        ValueError: If ``batch_size`` is not positive.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    source = Path(db_path)
    effective_year = current_year if current_year is not None else datetime.now(UTC).year
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    source_hash = snapshot_sha256 or _sha256(source)
    issue_counts: Counter[str] = Counter()
    kind_totals: Counter[str] = Counter()
    kind_quarantined: Counter[str] = Counter()
    total = 0
    quarantined = 0
    quarantine_path = destination / "measurement-quarantine.jsonl"
    temporary = quarantine_path.with_name(quarantine_path.name + ".tmp")
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(measurements)")}
        selection = ", ".join(
            column if column in existing else f"NULL AS {column}" for column in _COLUMNS
        )
        cursor = conn.execute(f"SELECT {selection} FROM measurements ORDER BY id")
        with temporary.open("w", encoding="utf-8") as handle:
            while rows := cursor.fetchmany(batch_size):
                for sqlite_row in rows:
                    row: Mapping[str, object] = dict(sqlite_row)
                    issues = tuple(
                        dict.fromkeys(
                            (
                                *measurement_quality_issues(row, current_year=effective_year),
                                *measurement_evidence_issues(row),
                            )
                        )
                    )
                    total += 1
                    kind = str(row.get("measurement_kind") or "observation")
                    kind_totals[kind] += 1
                    if not issues:
                        continue
                    quarantined += 1
                    kind_quarantined[kind] += 1
                    issue_counts.update(issues)
                    payload = dict(row)
                    payload["issues"] = list(issues)
                    payload["classifier_version"] = CLASSIFIER_VERSION
                    payload["snapshot_sha256"] = source_hash
                    handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        os.replace(temporary, quarantine_path)
    finally:
        conn.close()
        temporary.unlink(missing_ok=True)

    report = {
        "classifier_version": CLASSIFIER_VERSION,
        "source_db": str(source),
        "snapshot_sha256": source_hash,
        "current_year": effective_year,
        "batch_size": batch_size,
        "total": total,
        "valid": total - quarantined,
        "quarantined": quarantined,
        "by_kind": {
            kind: {
                "total": count,
                "valid": count - kind_quarantined[kind],
                "quarantined": kind_quarantined[kind],
            }
            for kind, count in sorted(kind_totals.items())
        },
        "issues": dict(sorted(issue_counts.items())),
    }
    _atomic_write(
        destination / "measurement-quality-summary.json",
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
    )
    return report


def main() -> None:
    """CLI entry point for the read-only quality audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Miner SQLite path")
    parser.add_argument("--output-dir", required=True, help="Artifact output directory")
    parser.add_argument("--snapshot-sha256", help="Known source SHA-256")
    parser.add_argument("--current-year", type=int, help="Upper observed year")
    args = parser.parse_args()
    report = audit_measurement_quality(
        args.db,
        args.output_dir,
        snapshot_sha256=args.snapshot_sha256,
        current_year=args.current_year,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
