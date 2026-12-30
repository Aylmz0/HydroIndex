"""Crossref/OpenAlex metadata enrichment (Phase 5, no LLM).

Fills gaps the miner leaves: abstracts, publication dates, and
reference counts for articles with DOIs. Both APIs are CC0, keyless,
and polite (mailto + 1s spacing). Never overwrites miner data —
fills empties only (same rule as HTML enrichment).
"""

from __future__ import annotations

import time

import httpx
from loguru import logger

CROSSREF_URL = "https://api.crossref.org/works/"
OPENALEX_URL = "https://api.openalex.org/works/https://doi.org/"
_MAILTO = "mailto=hydroindex@localhost"
_POLITE_SECONDS = 1.0


def crossref_meta(client: httpx.Client, doi: str) -> dict | None:
    """Fetch Crossref metadata for a DOI.

    Args:
        client: Sync HTTP client.
        doi: Bare DOI string.

    Returns:
        Dict with abstract/title/date/cites, or None on failure.
    """
    try:
        resp = client.get(
            f"{CROSSREF_URL}{doi}", params={"mailto": "hydroindex@localhost"}, timeout=30.0
        )
        if resp.status_code != 200:
            return None
        msg = resp.json().get("message", {})
        date = (msg.get("published") or {}).get("date-parts", [[]])[0]
        return {
            "title": (msg.get("title") or [""])[0],
            "abstract": msg.get("abstract", ""),
            "date": "-".join(str(p) for p in date) if date else "",
            "cites": msg.get("reference-count"),
        }
    except Exception as exc:
        logger.debug("Crossref failed for {}: {}", doi, exc)
        return None


def openalex_meta(client: httpx.Client, doi: str) -> dict | None:
    """Fetch OpenAlex metadata for a DOI (CC0, richer citations).

    Args:
        client: Sync HTTP client.
        doi: Bare DOI string.

    Returns:
        Dict with abstract/title/date/cites, or None on failure.
    """
    try:
        resp = client.get(
            f"{OPENALEX_URL}{doi}", params={"mailto": "hydroindex@localhost"}, timeout=30.0
        )
        if resp.status_code != 200:
            return None
        work = resp.json()
        abstract = work.get("abstract") or ""
        if not abstract and work.get("abstract_inverted_index"):
            inv = work["abstract_inverted_index"]
            words = sorted(((pos, w) for w, ps in inv.items() for pos in ps))
            abstract = " ".join(w for _, w in words)
        return {
            "title": work.get("title") or "",
            "abstract": abstract,
            "date": work.get("publication_date") or "",
            "cites": work.get("cited_by_count"),
        }
    except Exception as exc:
        logger.debug("OpenAlex failed for {}: {}", doi, exc)
        return None


def fill_article(conn, article_id: int, meta: dict) -> bool:
    """Fill empty title/abstract/date fields from fetched metadata.

    Args:
        conn: Miner SQLite connection.
        article_id: Article row ID.
        meta: Dict with title/abstract/date keys.

    Returns:
        True when at least one field was filled.
    """
    row = conn.execute(
        "SELECT title, abstract, publication_date FROM articles WHERE id = ?",
        (article_id,),
    ).fetchone()
    if row is None:
        return False
    updates: dict[str, str] = {}
    if not row[0] and meta.get("title"):
        updates["title"] = meta["title"]
    if not row[1] and meta.get("abstract"):
        updates["abstract"] = meta["abstract"][:4000]
    if not row[2] and meta.get("date"):
        updates["publication_date"] = meta["date"][:10]
    if updates:
        conn.execute(
            "UPDATE articles SET {} WHERE id = ?".format(", ".join(f"{k} = ?" for k in updates)),
            (*updates.values(), article_id),
        )
        conn.commit()
    return bool(updates)


def enrich_article(conn, article_id: int, doi: str) -> bool:
    """Fill empty metadata fields from Crossref, OpenAlex fallback.

    Args:
        conn: Miner SQLite connection.
        article_id: Article row ID.
        doi: Bare DOI string.

    Returns:
        True when at least one field was filled.
    """
    if not doi:
        return False
    with httpx.Client() as client:
        meta = crossref_meta(client, doi) or openalex_meta(client, doi)
        time.sleep(_POLITE_SECONDS)
    if not meta:
        return False
    return fill_article(conn, article_id, meta)
