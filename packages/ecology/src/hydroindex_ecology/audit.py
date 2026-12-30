"""Read-only data-quality audit for a local ecology evidence database."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

_TABLES = (
    "taxon_mentions",
    "occurrence_evidence",
    "abundance_evidence",
    "threat_assessments",
    "designation_sites",
    "ecosystem_service_classes",
    "service_flow_observations",
    "value_observations",
    "relation_evidence",
    "pressure_records",
    "environmental_context",
)
_MAX_ROWS = 5000
_VALID_REVIEW = frozenset(
    {"unreviewed", "machine_checked", "needs_review", "human_verified", "rejected"}
)


def audit_ecology_db(database: Path) -> dict:
    """Return a bounded, deterministic ecology quality report."""
    if not database.is_file():
        raise FileNotFoundError(f"ecology database missing: {database}")
    connection = sqlite3.connect(f"file:{database.resolve()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    counts: dict[str, int] = {}
    issues: list[dict] = []
    truncated = False
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        for table in _TABLES:
            if table not in tables:
                counts[table] = 0
                continue
            counts[table] = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
            rows = connection.execute(f"SELECT * FROM {table} LIMIT ?", (_MAX_ROWS + 1,)).fetchall()
            if len(rows) > _MAX_ROWS:
                truncated = True
                rows = rows[:_MAX_ROWS]
            for row in rows:
                record = dict(row)
                if record.get("review_status") not in _VALID_REVIEW:
                    issues.append(
                        {
                            "table": table,
                            "id": _record_id(record),
                            "issue": "invalid_review_status",
                        }
                    )
                if "license_id" in columns and not str(record.get("license_id") or "").strip():
                    issues.append(
                        {"table": table, "id": _record_id(record), "issue": "missing_license"}
                    )
                if (
                    "attribution_text" in columns
                    and not str(record.get("attribution_text") or "").strip()
                ):
                    issues.append(
                        {"table": table, "id": _record_id(record), "issue": "missing_attribution"}
                    )
                has_quote = bool(str(record.get("evidence_quote") or "").strip())
                has_url = bool(str(record.get("source_record_url") or "").strip())
                if not has_quote and not has_url:
                    issues.append(
                        {"table": table, "id": _record_id(record), "issue": "missing_evidence"}
                    )
                if record.get("paper_id") is not None and (
                    not record.get("page_no")
                    or not str(record.get("quote_span") or "").strip()
                    or not str(record.get("extraction_method") or "").strip()
                ):
                    issues.append(
                        {
                            "table": table,
                            "id": _record_id(record),
                            "issue": "incomplete_paper_evidence",
                        }
                    )
    finally:
        connection.close()
    return {
        "schema": "hydroindex-ecology-audit-v1",
        "counts": counts,
        "issue_count": len(issues),
        "issues": issues[:1000],
        "issues_truncated": len(issues) > 1000,
        "rows_truncated": truncated,
        "conflicts_averaged": False,
    }


def _record_id(record: dict) -> str:
    """Return the first available identifier for an audited row."""
    for key in (
        "occurrence_id",
        "abundance_id",
        "assessment_id",
        "mention_id",
        "site_id",
        "class_code",
        "flow_id",
        "value_id",
        "relation_id",
        "pressure_id",
        "context_id",
    ):
        if record.get(key) is not None:
            return str(record[key])
    return "-"


def write_audit(report: dict, output: Path) -> Path:
    """Write a deterministic audit report."""
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return output


__all__ = ["audit_ecology_db", "write_audit"]
