"""Deterministic measurement-to-depth links.

A measurement can reference the depth observation it belongs to only when
the row itself carries the context needed to choose one: same paper, same
page, same table caption, and exactly one valid depth candidate. Ambiguity
stays NULL. ``depth_m`` is never read or inferred here.

The link target must be a ``property_key='depth'`` row in ``unit_si='m'``;
``ensure_measurements_schema`` enforces that invariant with a trigger, so
this module can also run against a database that was just migrated offline.
"""

from __future__ import annotations

import sqlite3

# Depth candidates share the source measurement's page/table context. The
# null-safe ``IS`` keeps rows without a table caption on the same footing.
_CANDIDATE = (
    "d.paper_id = m.paper_id"
    " AND d.page_no = m.page_no"
    " AND d.table_ref IS m.table_ref"
    " AND d.property_key = 'depth'"
    " AND d.unit_si = 'm'"
    " AND d.value_si IS NOT NULL"
    " AND d.id != m.id"
)
_SOURCE = "m.property_key IS NOT NULL AND m.property_key != 'depth'"
_KIND = "m.measurement_kind = 'observation'"


def _source_clause(
    paper_id: int | None, *, only_unlinked: bool, require_kind: bool = True
) -> tuple[str, list[int]]:
    """Build the source-row predicate and its parameters."""
    clause = f"{_KIND} AND {_SOURCE}" if require_kind else _SOURCE
    params: list[int] = []
    if only_unlinked:
        clause = "m.depth_measurement_id IS NULL AND " + clause
    if paper_id is not None:
        clause += " AND m.paper_id = ?"
        params.append(paper_id)
    return clause, params


def count_linkable_depth_measurements(
    conn: sqlite3.Connection,
    *,
    paper_id: int | None = None,
    only_unlinked: bool = True,
    require_kind: bool = True,
) -> int:
    """Count source rows that have exactly one depth candidate.

    Args:
        conn: SQLite connection with the ``measurements`` table.
        paper_id: Optional article scope.
        only_unlinked: Skip rows that already carry a link. Pass false when
            the link column does not exist yet (dry-run before migration).
        require_kind: Require ``measurement_kind='observation'``. Pass false
            only when the legacy table has no such column yet; the migration
            adds it with that default.

    Returns:
        Number of rows the deterministic rule would link.
    """
    source, params = _source_clause(
        paper_id, only_unlinked=only_unlinked, require_kind=require_kind
    )
    row = conn.execute(
        "SELECT COUNT(*) FROM measurements m"
        f" WHERE {source}"
        f" AND (SELECT COUNT(*) FROM measurements d WHERE {_CANDIDATE}) = 1",
        params,
    ).fetchone()
    return int(row[0])


def link_depth_measurements(
    conn: sqlite3.Connection,
    *,
    paper_id: int | None = None,
) -> int:
    """Set ``depth_measurement_id`` where exactly one depth candidate exists.

    The update is idempotent: rows that already carry a link are skipped, so
    running extraction or the offline backfill twice changes nothing. Rows
    with zero or several candidates keep NULL.

    Args:
        conn: SQLite connection with the migrated ``measurements`` table.
        paper_id: Optional article scope, used after re-extracting one paper.

    Returns:
        Number of rows linked by this call.
    """
    source, params = _source_clause(paper_id, only_unlinked=True)
    cursor = conn.execute(
        "UPDATE measurements AS m"
        " SET depth_measurement_id = ("
        f"  SELECT d.id FROM measurements d WHERE {_CANDIDATE}"
        " )"
        f" WHERE {source}"
        f" AND (SELECT COUNT(*) FROM measurements d WHERE {_CANDIDATE}) = 1",
        params,
    )
    return max(cursor.rowcount, 0)


__all__ = ["count_linkable_depth_measurements", "link_depth_measurements"]
