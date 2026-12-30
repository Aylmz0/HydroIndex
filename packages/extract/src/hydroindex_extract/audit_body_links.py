"""Read-only audit for evidence-backed measurement/body link proposals.

The audit never updates measurements. A page with exactly one distinct linked
water body produces a proposal; multiple bodies remain ambiguous; pages without
links stay unlinked. Every proposal keeps the measurement and page-link evidence.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
from pathlib import Path

from hydroindex_core.tr_fold import tr_fold

CLASSIFIER_VERSION = "body-link-audit-v1"
BATCH_SIZE = 1000
MAX_CANDIDATES = 100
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
    "page_no",
    "quote_span",
    "extraction_method",
    "measurement_kind",
)

_LINK_CTE = """
WITH ranked_links AS (
    SELECT l.*,
           ROW_NUMBER() OVER (
               PARTITION BY l.paper_id, l.page_no, l.water_body_id
               ORDER BY COALESCE(l.confidence, 0) DESC, l.id
           ) AS rn
    FROM paper_water_body l
    WHERE l.page_no IS NOT NULL
),
page_candidates AS (
    SELECT paper_id, page_no, water_body_id, mention_text,
           extraction_method AS link_method, confidence
    FROM ranked_links
    WHERE rn = 1
),
page_links AS (
    SELECT paper_id, page_no,
           COUNT(*) AS candidate_count,
           MIN(water_body_id) AS proposed_water_body_id,
           MIN(mention_text) AS mention_text,
           MIN(link_method) AS link_method,
           MAX(confidence) AS link_confidence
    FROM page_candidates
    GROUP BY paper_id, page_no
)
"""


def _sha256(path: Path) -> str:
    """Return a streaming SHA-256 for the source database."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def audit_body_links(
    db_path: str | Path,
    output_dir: str | Path,
    *,
    snapshot_sha256: str | None = None,
    batch_size: int = BATCH_SIZE,
) -> dict:
    """Audit unlinked observations against page-level body evidence.

    Args:
        db_path: Operational SQLite file.
        output_dir: Directory for proposal/ambiguity artifacts.
        snapshot_sha256: Known source hash; computed and verified when supplied.
        batch_size: Positive streaming fetch size.

    Returns:
        Summary dictionary with unlinked/proposed/ambiguous/no-link counts.

    Raises:
        ValueError: If the batch size or supplied snapshot hash is invalid.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")
    source = Path(db_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    source_hash = _sha256(source)
    if snapshot_sha256 is not None and snapshot_sha256 != source_hash:
        raise ValueError("snapshot_sha256 does not match the source database")
    proposal_path = destination / "body-link-proposals.jsonl"
    ambiguous_path = destination / "body-link-ambiguous.jsonl"
    proposal_tmp = proposal_path.with_name(proposal_path.name + ".tmp")
    ambiguous_tmp = ambiguous_path.with_name(ambiguous_path.name + ".tmp")
    proposed = 0
    ambiguous = 0
    unlinked = 0
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(measurements)")}
        selection = ", ".join(
            (
                "m.id AS measurement_id"
                if column == "id"
                else f"m.{column}"
                if column in existing
                else f"NULL AS {column}"
            )
            for column in _COLUMNS
        )
        query = (
            _LINK_CTE + f"SELECT {selection}, l.candidate_count,"
            " c.water_body_id AS candidate_water_body_id,"
            " c.mention_text AS candidate_mention, c.link_method AS candidate_method,"
            " c.confidence AS candidate_confidence"
            " FROM measurements m"
            " LEFT JOIN page_links l ON l.paper_id = m.paper_id AND l.page_no = m.page_no"
            " LEFT JOIN page_candidates c ON c.paper_id = m.paper_id AND c.page_no = m.page_no"
            " WHERE COALESCE(m.measurement_kind, 'observation') = 'observation'"
            " AND m.water_body_id IS NULL"
            " ORDER BY m.id, COALESCE(c.confidence, 0) DESC, c.water_body_id"
        )
        cursor = conn.execute(query)
        with (
            proposal_tmp.open("w", encoding="utf-8") as proposal_handle,
            ambiguous_tmp.open("w", encoding="utf-8") as ambiguous_handle,
        ):
            current_id: int | None = None
            group: list[dict] = []
            overflow = False

            def flush_group() -> None:
                nonlocal proposed, ambiguous, unlinked
                if current_id is None:
                    return
                unlinked += 1
                base = {
                    key: value
                    for key, value in group[0].items()
                    if key == "candidate_count" or not key.startswith("candidate_")
                }
                count = int(base.get("candidate_count") or 0)
                if count == 0:
                    return
                selected = group[0] if count == 1 else None
                match_method = "page-single-v1" if selected is not None else None
                if selected is None and not overflow:
                    quote = tr_fold(str(base.get("quote_span") or ""))
                    matches: dict[int, dict] = {}
                    for candidate in group:
                        mention = tr_fold(str(candidate.get("candidate_mention") or ""))
                        if len(mention) >= 4 and mention in quote:
                            matches[int(candidate["candidate_water_body_id"])] = candidate
                    if len(matches) == 1:
                        selected = next(iter(matches.values()))
                        match_method = "quote-mention-v1"
                provenance = {
                    "classifier_version": CLASSIFIER_VERSION,
                    "snapshot_sha256": source_hash,
                }
                if selected is not None:
                    payload = {
                        **base,
                        "proposed_water_body_id": selected["candidate_water_body_id"],
                        "mention_text": selected["candidate_mention"],
                        "link_method": selected["candidate_method"],
                        "link_confidence": selected["candidate_confidence"],
                        "match_method": match_method,
                        **provenance,
                    }
                    proposal_handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
                    proposed += 1
                    return
                candidates = [
                    {
                        "water_body_id": candidate["candidate_water_body_id"],
                        "mention_text": candidate["candidate_mention"],
                        "method": candidate["candidate_method"],
                        "confidence": candidate["candidate_confidence"],
                    }
                    for candidate in group
                ]
                payload = {
                    **base,
                    "candidate_count": count,
                    "candidates": candidates,
                    "candidate_list_truncated": overflow,
                    **provenance,
                }
                ambiguous_handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
                ambiguous += 1

            while rows := cursor.fetchmany(batch_size):
                for sqlite_row in rows:
                    row = dict(sqlite_row)
                    measurement_id = int(row["measurement_id"])
                    if current_id is not None and measurement_id != current_id:
                        flush_group()
                        group = []
                        overflow = False
                    current_id = measurement_id
                    if len(group) < MAX_CANDIDATES:
                        group.append(row)
                    else:
                        overflow = True
            flush_group()
        os.replace(proposal_tmp, proposal_path)
        os.replace(ambiguous_tmp, ambiguous_path)
    finally:
        conn.close()
        proposal_tmp.unlink(missing_ok=True)
        ambiguous_tmp.unlink(missing_ok=True)
    report = {
        "classifier_version": CLASSIFIER_VERSION,
        "source_db": str(source),
        "snapshot_sha256": source_hash,
        "batch_size": batch_size,
        "unlinked": unlinked,
        "proposed": proposed,
        "ambiguous": ambiguous,
        "no_page_link": unlinked - proposed - ambiguous,
        "policy": "proposal only; no measurement rows are modified",
    }
    summary_path = destination / "body-link-audit-summary.json"
    temporary = summary_path.with_name(summary_path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, summary_path)
    finally:
        temporary.unlink(missing_ok=True)
    return report


def main() -> None:
    """CLI entry point for the read-only body-link audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--snapshot-sha256")
    args = parser.parse_args()
    report = audit_body_links(
        args.db,
        args.output_dir,
        snapshot_sha256=args.snapshot_sha256,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
