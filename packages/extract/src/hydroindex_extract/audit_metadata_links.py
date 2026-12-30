"""Read-only audit of metadata-only ``paper_water_body`` links.

A metadata link is not an occurrence. This audit classifies each link by the
strength of its textual mention: title/keyword evidence, abstract-only
evidence, generic body names, short names and missing evidence. It writes an
evidence-preserving JSONL report and a deterministic summary; it never edits
the operational database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

from hydroindex_core.match import GENERIC_BODY_NAMES
from hydroindex_core.tr_fold import tr_fold

_CLASSIFIER_VERSION = "metadata-link-audit-v1"
_MAX_ROWS = 100_000


def classify_metadata_link(
    *,
    mention_text: str,
    body_name: str,
    title: str,
    keywords: str,
    abstract: str,
) -> tuple[str, ...]:
    """Return stable reason codes for one metadata link.

    ``abstract_only`` is weak evidence, not a proven false match; it is reported
    separately so the UI can refuse to present it as a measured article.
    """
    mention = tr_fold(mention_text or "")
    name = tr_fold(body_name or "")
    folded_title = tr_fold(title or "")
    folded_keywords = tr_fold(keywords or "")
    folded_abstract = tr_fold(abstract or "")
    issues: list[str] = []
    if not mention:
        issues.append("missing_mention")
    elif not any(mention in field for field in (folded_title, folded_keywords, folded_abstract)):
        issues.append("missing_evidence")
    elif mention not in folded_title and mention not in folded_keywords:
        issues.append("abstract_only")
    if not name:
        issues.append("missing_body_name")
    elif name in GENERIC_BODY_NAMES:
        issues.append("generic_name")
    if name and len(name) < 4:
        issues.append("short_name")
    return tuple(dict.fromkeys(issues))


def _sha256(path: Path) -> str:
    """Return a streaming SHA-256 for the source database."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_text(path: Path, text: str) -> None:
    """Write text atomically."""
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def audit_metadata_links(
    db_path: str | Path,
    output_dir: str | Path,
    *,
    snapshot_sha256: str | None = None,
) -> dict:
    """Classify metadata links and write bounded, reproducible artifacts."""
    source = Path(db_path)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    source_hash = _sha256(source)
    if snapshot_sha256 is not None and snapshot_sha256 != source_hash:
        raise ValueError("snapshot_sha256 does not match the source database")
    connection = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    counts: Counter[str] = Counter()
    by_body: Counter[str] = Counter()
    by_body_unique: Counter[str] = Counter()
    seen: set[tuple[int, int]] = set()
    rows_written = 0
    report_path = destination / "metadata-link-audit.jsonl"
    temporary = report_path.with_name(report_path.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            cursor = connection.execute(
                "SELECT l.paper_id, l.water_body_id, l.mention_text, w.name_tr,"
                " w.type, a.title, a.keywords, a.abstract FROM paper_water_body l"
                " JOIN water_bodies w ON w.id = l.water_body_id"
                " JOIN articles a ON a.id = l.paper_id"
                " WHERE l.page_no IS NULL ORDER BY l.paper_id, l.water_body_id LIMIT ?",
                (_MAX_ROWS,),
            )
            for row in cursor:
                issues = classify_metadata_link(
                    mention_text=row["mention_text"] or "",
                    body_name=row["name_tr"] or "",
                    title=row["title"] or "",
                    keywords=row["keywords"] or "",
                    abstract=row["abstract"] or "",
                )
                key = (int(row["paper_id"]), int(row["water_body_id"]))
                if key in seen:
                    issues = (*issues, "duplicate_link")
                else:
                    by_body_unique[row["name_tr"] or "-"] += 1
                seen.add(key)
                for issue in issues:
                    counts[issue] += 1
                by_body[row["name_tr"] or "-"] += 1
                handle.write(
                    json.dumps(
                        {
                            "paper_id": row["paper_id"],
                            "water_body_id": row["water_body_id"],
                            "mention_text": row["mention_text"],
                            "body_name": row["name_tr"],
                            "body_type": row["type"],
                            "title": row["title"],
                            "issues": list(issues),
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "\n"
                )
                rows_written += 1
        temporary.replace(report_path)
    finally:
        temporary.unlink(missing_ok=True)
        connection.close()
    summary = {
        "schema": "hydroindex-metadata-link-audit-v1",
        "classifier_version": _CLASSIFIER_VERSION,
        "source_sha256": source_hash,
        "rows": rows_written,
        "unique_links": len(seen),
        "duplicate_rows": rows_written - len(seen),
        "counts": dict(sorted(counts.items())),
        "top_bodies": by_body.most_common(20),
        "top_bodies_unique": by_body_unique.most_common(20),
        "report": report_path.name,
        "note": "metadata links are not occurrences; abstract_only is weak evidence",
    }
    _atomic_text(
        destination / "metadata-link-summary.json",
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    return summary


def main(argv: list[str] | None = None) -> None:
    """CLI for the read-only metadata-link audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--snapshot-sha256", default="")
    args = parser.parse_args(argv)
    summary = audit_metadata_links(
        args.db,
        args.output_dir,
        snapshot_sha256=args.snapshot_sha256 or None,
    )
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
