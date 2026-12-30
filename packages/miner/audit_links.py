"""Automated metadata-link audit (evidence, generics, distribution).

Reads paper_water_body metadata rows and verifies, for every link, that
the quoted mention actually occurs in the article's title, keywords or
abstract, and that no generic-name body slipped through. Prints the
type/body/journal distributions used by the full-corpus verification
record.

Usage (from packages/miner):

    uv run python audit_links.py
"""

from __future__ import annotations

import sqlite3
from collections import Counter

from hydroindex_core.match import GENERIC_BODY_NAMES
from hydroindex_core.tr_fold import tr_fold

DB = "data/HydroIndex.sqlite"


def main() -> None:
    """Run the link audit and print one summary block."""
    conn = sqlite3.connect(DB)
    rows = conn.execute(
        """
        SELECT l.mention_text, w.name_tr, w.type, a.title, a.keywords, a.abstract
        FROM paper_water_body l
        JOIN water_bodies w ON w.id = l.water_body_id
        JOIN articles a ON a.id = l.paper_id
        WHERE l.page_no IS NULL
        """
    )
    links = missing = generic = 0
    types: Counter[str] = Counter()
    bodies: Counter[str] = Counter()
    for mention, name, body_type, title, keywords, abstract in rows:
        links += 1
        types[body_type] += 1
        bodies[name] += 1
        if tr_fold(name) in GENERIC_BODY_NAMES:
            generic += 1
        needle = tr_fold(mention or "")
        if not any(needle in tr_fold(field or "") for field in (title, keywords, abstract)):
            missing += 1
    print(f"links: {links} | evidence-missing: {missing} | generic-name links: {generic}")
    print(f"types: {dict(types)}")
    print(f"top bodies: {bodies.most_common(12)}")
    print(
        "empty-category candidates:",
        conn.execute(
            "SELECT COUNT(*) FROM articles WHERE is_water_candidate = 1"
            " AND (relation_categories = '' OR relation_categories IS NULL)"
        ).fetchone()[0],
    )
    print(
        "top journals:",
        conn.execute(
            "SELECT j.short_name, COUNT(*) FROM articles a"
            " JOIN journals j ON j.id = a.journal_id"
            " WHERE a.is_water_candidate = 1 GROUP BY 1 ORDER BY 2 DESC LIMIT 10"
        ).fetchall(),
    )
    conn.close()


if __name__ == "__main__":
    main()
