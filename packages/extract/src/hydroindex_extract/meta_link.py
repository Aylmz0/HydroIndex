"""Metadata-level water-body association (Phase 2 lane, no PDF).

For every selected article (is_water_candidate = 1), scan title +
keywords + abstract with the gazetteer matcher and write
paper_water_body rows with page_no NULL and the matched text as quote.
Method names mirror the page lane ("meta-dict-full" etc.) so audits can
separate metadata evidence from page evidence. The page lane adds rows
for parsed articles; both coexist (different page_no semantics).

Acceptance is the shared policy in hydroindex_core.match.is_linkable
(confident tiers only for single tokens, sea-context window). Abstract
hits are kept but flagged in the method suffix "-abs" — title/keyword
hits are stronger evidence.
"""

from __future__ import annotations

import sqlite3

from hydroindex_core.match import (
    build_variants,
    entries_with_aliases,
    find_mentions,
    is_linkable,
)
from hydroindex_core.tr_fold import tr_fold
from loguru import logger

_BATCH = 500


def link_metadata(conn: sqlite3.Connection) -> dict:
    """Write metadata-level body associations for selected articles.

    Idempotent per article: existing metadata rows (page_no IS NULL)
    are replaced.

    Args:
        conn: Miner SQLite connection.

    Returns:
        Dict with articles scanned and links written.
    """
    variants = build_variants(_entries(conn))
    key_to_id = {
        f"wb:{body_id}": body_id
        for (body_id,) in conn.execute("SELECT id FROM water_bodies").fetchall()
    }
    sea_ids = {
        body_id
        for (body_id,) in conn.execute("SELECT id FROM water_bodies WHERE type = 'sea'").fetchall()
    }
    stats = {"articles": 0, "links": 0}
    rows: list[tuple] = []
    cur = conn.execute(
        "SELECT id, title, keywords, abstract FROM articles"
        " WHERE is_water_candidate = 1 ORDER BY id"
    )
    while True:
        batch = cur.fetchmany(_BATCH)
        if not batch:
            break
        for aid, title, keywords, abstract in batch:
            stats["articles"] += 1
            conn.execute(
                "DELETE FROM paper_water_body WHERE paper_id = ? AND page_no IS NULL",
                (aid,),
            )
            for field, suffix in ((title, ""), (keywords, ""), (abstract, "-abs")):
                if not field:
                    continue
                folded = tr_fold(field)
                for m in find_mentions(field, variants, fuzzy=False):
                    if not is_linkable(
                        m, folded=folded, is_sea=key_to_id[m["body_key"]] in sea_ids
                    ):
                        continue
                    rows.append(
                        (
                            aid,
                            key_to_id[m["body_key"]],
                            m["mention_text"],
                            None,
                            m["char_start"],
                            m["char_end"],
                            m["confidence"],
                            f"meta-{m['method'].removeprefix('dict-')}{suffix}",
                        )
                    )
                    stats["links"] += 1
        if rows:
            conn.executemany(
                "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text,"
                " page_no, char_start, char_end, confidence, extraction_method)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            rows = []
            conn.commit()
    conn.commit()
    logger.info(
        "Metadata links: {} articles scanned, {} links",
        stats["articles"],
        stats["links"],
    )
    return stats


def _entries(conn: sqlite3.Connection) -> list[dict]:
    """Gazetteer entries from KB tables (seed first, then OSM)."""
    aliases: dict[int, list[str]] = {}
    for body_id, alias in conn.execute(
        "SELECT water_body_id, alias FROM water_body_aliases"
    ).fetchall():
        aliases.setdefault(body_id, []).append(alias)
    rows = [
        (body_id, name, body_type, aliases.get(body_id, []))
        for body_id, name, body_type in conn.execute(
            "SELECT id, name_tr, type FROM water_bodies"
        ).fetchall()
    ]
    return entries_with_aliases(rows)
