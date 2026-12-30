"""Apply reviewed body-link proposals to an explicit database copy.

The tool refuses to run without ``confirm_copy=True`` and verifies the target
hash before writing. Measurement updates and their provenance rows commit in a
single transaction; any invalid proposal rolls the whole batch back.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from hydroindex_core.kb import ensure_measurements_schema


def _sha256(path: Path) -> str:
    """Return a streaming SHA-256 for the target database."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def apply_body_link_proposals(
    target_db: str | Path,
    proposals_path: str | Path,
    expected_snapshot_sha256: str,
    *,
    confirm_copy: bool = False,
) -> dict:
    """Apply proposal JSONL to a verified database copy.

    Args:
        target_db: Writable copy of the audited source database.
        proposals_path: JSONL emitted by ``audit_body_links``.
        expected_snapshot_sha256: Hash of the copy before remediation.
        confirm_copy: Explicit safety acknowledgement; must be true.

    Returns:
        Dictionary with the applied proposal count.

    Raises:
        ValueError: On missing confirmation, hash mismatch, missing measurement,
            or a conflicting existing body link.
    """
    if not confirm_copy:
        raise ValueError("confirm_copy=True is required; never apply to production")
    target = Path(target_db)
    if _sha256(target) != expected_snapshot_sha256:
        raise ValueError("target database hash does not match the audited snapshot")
    conn = sqlite3.connect(target)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        ensure_measurements_schema(conn)
        applied = 0
        with conn, Path(proposals_path).open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    proposal = json.loads(line)
                    measurement_id = int(proposal["measurement_id"])
                    water_body_id = int(proposal["proposed_water_body_id"])
                except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
                    raise ValueError(f"invalid proposal on line {line_number}") from exc
                current = conn.execute(
                    "SELECT water_body_id FROM measurements WHERE id = ?",
                    (measurement_id,),
                ).fetchone()
                if current is None:
                    raise ValueError(f"missing measurement {measurement_id}")
                if current[0] is not None and current[0] != water_body_id:
                    raise ValueError(f"measurement {measurement_id} already has another body")
                conn.execute(
                    "UPDATE measurements SET water_body_id = ? WHERE id = ?",
                    (water_body_id, measurement_id),
                )
                conn.execute(
                    """
                        INSERT INTO measurement_body_links (
                            measurement_id, water_body_id, mention_text, link_method,
                            confidence, match_method, classifier_version, snapshot_sha256
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(measurement_id) DO UPDATE SET
                            water_body_id = excluded.water_body_id,
                            mention_text = excluded.mention_text,
                            link_method = excluded.link_method,
                            confidence = excluded.confidence,
                            match_method = excluded.match_method,
                            classifier_version = excluded.classifier_version,
                            snapshot_sha256 = excluded.snapshot_sha256,
                            applied_at = datetime('now')
                        """,
                    (
                        measurement_id,
                        water_body_id,
                        proposal.get("mention_text"),
                        proposal.get("link_method"),
                        proposal.get("link_confidence"),
                        proposal.get("match_method"),
                        proposal.get("classifier_version"),
                        expected_snapshot_sha256,
                    ),
                )
                applied += 1
    finally:
        conn.close()
    return {"applied": applied}


def main() -> None:
    """CLI entry point for applying proposals to a verified copy."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Writable database copy")
    parser.add_argument("--proposals", required=True, help="Proposal JSONL")
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--confirm-copy", action="store_true")
    args = parser.parse_args()
    report = apply_body_link_proposals(
        args.db,
        args.proposals,
        args.snapshot_sha256,
        confirm_copy=args.confirm_copy,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
