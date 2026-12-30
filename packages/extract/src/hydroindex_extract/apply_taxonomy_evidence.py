"""Apply verified taxonomy page/body evidence to an explicit database copy."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from pathlib import Path

from hydroindex_core.kb import ensure_taxonomy_schema


def _sha256(path: Path) -> str:
    """Return a streaming SHA-256 for the target database."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _require_quiescent(path: Path) -> None:
    """Reject a target with a non-empty SQLite WAL."""
    wal = Path(str(path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("target database has a non-empty WAL; checkpoint the copy first")


def apply_taxonomy_evidence(
    target_db: str | Path,
    verified_path: str | Path,
    expected_snapshot_sha256: str,
    *,
    confirm_copy: bool = False,
) -> dict:
    """Apply verified taxonomy evidence to a hash-checked database copy.

    Args:
        target_db: Writable copy of the audited database.
        verified_path: JSONL emitted by ``audit_taxonomy_evidence``.
        expected_snapshot_sha256: Hash of the copy before remediation.
        confirm_copy: Explicit safety acknowledgement; must be true.

    Returns:
        Dictionary with the applied link count.

    Raises:
        ValueError: On missing confirmation, hash mismatch, missing link, or a
            conflicting existing page/body value.
    """
    if not confirm_copy:
        raise ValueError("confirm_copy=True is required; never apply to production")
    target = Path(target_db)
    _require_quiescent(target)
    if _sha256(target) != expected_snapshot_sha256:
        raise ValueError("target database hash does not match the audited snapshot")
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("BEGIN IMMEDIATE")
        ensure_taxonomy_schema(conn)
        applied = 0
        with Path(verified_path).open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    evidence = json.loads(line)
                    link_id = int(evidence["paper_species_id"])
                    page_no = int(evidence["page_no"])
                    water_body_id = int(evidence["water_body_id"])
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    raise ValueError(f"invalid taxonomy evidence on line {line_number}") from exc
                if evidence.get("snapshot_sha256") != expected_snapshot_sha256:
                    raise ValueError("evidence snapshot hash does not match target")
                if evidence.get("classifier_version") != "taxonomy-evidence-v1":
                    raise ValueError("unknown taxonomy evidence classifier")
                if evidence.get("match_method") != "taxon-page-body-v1":
                    raise ValueError("unknown taxonomy evidence method")
                for field in ("page_text_sha256", "parquet_sha256"):
                    value = evidence.get(field)
                    if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
                        raise ValueError(f"invalid {field}")
                score = float(evidence.get("match_score"))
                if not 0.0 <= score <= 1.0:
                    raise ValueError("invalid taxonomy match score")
                current = conn.execute(
                    "SELECT paper_id, species_id, quote, page_no, water_body_id"
                    " FROM paper_species WHERE id = ?",
                    (link_id,),
                ).fetchone()
                if current is None:
                    raise ValueError(f"missing paper_species {link_id}")
                if current[0] != evidence.get("paper_id") or current[1] != evidence.get(
                    "species_id"
                ):
                    raise ValueError(f"paper_species {link_id} source identity mismatch")
                if current[2] != evidence.get("quote"):
                    raise ValueError(f"paper_species {link_id} quote mismatch")
                if current[3] not in {None, page_no} or current[4] not in {None, water_body_id}:
                    raise ValueError(f"paper_species {link_id} already has conflicting evidence")
                conn.execute(
                    "UPDATE paper_species SET page_no = ?, water_body_id = ?,"
                    " review_status = 'machine_checked', evidence_method = ? WHERE id = ?",
                    (
                        page_no,
                        water_body_id,
                        evidence.get("match_method"),
                        link_id,
                    ),
                )
                conn.execute(
                    """
                        INSERT INTO paper_species_evidence (
                            paper_species_id, page_no, water_body_id, quote,
                            page_text_sha256, parquet_sha256, match_score,
                            match_method, body_link_method, classifier_version,
                            snapshot_sha256
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(paper_species_id) DO UPDATE SET
                            page_no = excluded.page_no,
                            water_body_id = excluded.water_body_id,
                            quote = excluded.quote,
                            page_text_sha256 = excluded.page_text_sha256,
                            parquet_sha256 = excluded.parquet_sha256,
                            match_score = excluded.match_score,
                            match_method = excluded.match_method,
                            body_link_method = excluded.body_link_method,
                            classifier_version = excluded.classifier_version,
                            snapshot_sha256 = excluded.snapshot_sha256,
                            verified_at = datetime('now')
                        """,
                    (
                        link_id,
                        page_no,
                        water_body_id,
                        evidence.get("quote"),
                        evidence["page_text_sha256"],
                        evidence["parquet_sha256"],
                        evidence["match_score"],
                        evidence["match_method"],
                        evidence.get("body_link_method"),
                        evidence.get("classifier_version"),
                        expected_snapshot_sha256,
                    ),
                )
                applied += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {"applied": applied}


def main() -> None:
    """CLI entry point for applying verified taxonomy evidence to a copy."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Writable database copy")
    parser.add_argument("--verified", required=True, help="Verified evidence JSONL")
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--confirm-copy", action="store_true")
    args = parser.parse_args()
    report = apply_taxonomy_evidence(
        args.db,
        args.verified,
        args.snapshot_sha256,
        confirm_copy=args.confirm_copy,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
