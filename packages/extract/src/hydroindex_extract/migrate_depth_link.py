"""Offline migration for measurement-depth links.

Adds ``measurements.depth_measurement_id`` and its validation trigger, then
backfills only the rows whose paper/page/table context leaves exactly one
depth candidate. Everything else stays NULL.

Run against a verified database copy, never the read-only web file:

    hydroindex-migrate-depth-link --db /path/to/copy.sqlite
    hydroindex-migrate-depth-link --db /path/to/copy.sqlite --apply

Without ``--apply`` the tool reports what it would change and writes nothing;
that path opens the database read-only. With ``--apply`` the schema change and
backfill commit together, and a second run links no further rows.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from hydroindex_core.depth_link import (
    count_linkable_depth_measurements,
    link_depth_measurements,
)
from hydroindex_core.kb import ensure_measurements_schema


def migrate_depth_links(
    db_path: str | Path,
    *,
    apply: bool = False,
    paper_id: int | None = None,
) -> dict:
    """Migrate the schema and link deterministic depth rows.

    Args:
        db_path: Database to inspect or migrate.
        apply: Write the schema and backfill when true.
        paper_id: Optional article scope for the backfill.

    Returns:
        A report with schema state and the number of links written (or that a
        dry run would write).

    Raises:
        ValueError: When the database has no ``measurements`` table.
    """
    path = Path(db_path)
    conn = sqlite3.connect(path) if apply else sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if "measurements" not in tables:
            raise ValueError("measurements table is missing")
        columns = {row[1] for row in conn.execute("PRAGMA table_info(measurements)")}
        schema_pending = "depth_measurement_id" not in columns
        has_kind = "measurement_kind" in columns
        if apply:
            ensure_measurements_schema(conn)
            linked = link_depth_measurements(conn, paper_id=paper_id)
            conn.commit()
            linkable = count_linkable_depth_measurements(
                conn, paper_id=paper_id, only_unlinked=True
            )
        else:
            linked = 0
            linkable = count_linkable_depth_measurements(
                conn,
                paper_id=paper_id,
                only_unlinked=not schema_pending,
                require_kind=has_kind,
            )
        return {
            "db": str(path),
            "applied": apply,
            "schema_pending": schema_pending,
            "linked": linked,
            "linkable": linkable,
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for the offline depth-link migration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Database copy to migrate")
    parser.add_argument("--apply", action="store_true", help="Write schema and links")
    parser.add_argument("--paper-id", type=int, help="Limit the backfill to one article")
    args = parser.parse_args(argv)
    report = migrate_depth_links(args.db, apply=args.apply, paper_id=args.paper_id)
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()


__all__ = ["main", "migrate_depth_links"]
