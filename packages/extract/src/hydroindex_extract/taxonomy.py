"""Taxonomic resolution, stage catalogue (Phase 5, no LLM).

GBIF species/match first (global backbone, includes CoL checklists —
a separate Catalogue of Life client is deferred as redundant);
WoRMS Aphia as the marine fallback. Both are free, keyless, CC-BY/CC0
data. Resolution never invents: matchType NONE (GBIF) or empty list
(WoRMS) yields None.
"""

from __future__ import annotations

import httpx
from loguru import logger

GBIF_MATCH_URL = "https://api.gbif.org/v1/species/match"
WORMS_URL = "https://www.marinespecies.org/rest/AphiaRecordsByName"

# GBIF match types we accept (below: synonyms and fuzzy guesses).
_GBIF_OK = {"EXACT"}

# Ranks too coarse to be useful as species rows (content-free).
_REJECT_RANKS = {"kingdom"}
_GEOGRAPHIC_NAMES = {"russia", "nigeria"}


def _looks_like_author_or_place(name: str) -> bool:
    """Reject citation/geography strings before any taxonomic API call."""
    from hydroindex_core.tr_fold import tr_fold

    folded = tr_fold(name or "")
    return (
        any(character.isdigit() for character in folded)
        or "," in folded
        or "&" in folded
        or " and " in folded
        or " ve " in folded
        or folded in _GEOGRAPHIC_NAMES
    )


def is_plausible_taxon_name(name: str) -> bool:
    """Return whether a candidate looks like a taxon rather than citation/place text."""
    return bool((name or "").strip()) and not _looks_like_author_or_place(name)


def gbif_match(client: httpx.Client, name: str) -> dict | None:
    """Resolve a name via GBIF species/match.

    Args:
        client: Sync HTTP client.
        name: Candidate scientific name.

    Returns:
        Record dict or None on no/confident match.
    """
    if _looks_like_author_or_place(name):
        return None
    try:
        resp = client.get(GBIF_MATCH_URL, params={"name": name, "strict": "true"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.warning("GBIF match failed for {!r}: {}", name, exc)
        return None
    if data.get("matchType") not in _GBIF_OK or not data.get("usageKey"):
        return None
    rank = (data.get("rank") or "").lower() or None
    if rank in _REJECT_RANKS:
        return None
    scientific_name = data.get("scientificName") or name
    return {
        "scientific_name": scientific_name,
        "canonical_name": data.get("canonicalName") or scientific_name,
        "rank": rank,
        "taxon_id": f"gbif:{data['usageKey']}",
        "kingdom": data.get("kingdom"),
        "source": "gbif",
        "match_type": data.get("matchType"),
        "match_confidence": data.get("confidence"),
        "taxonomic_status": data.get("status"),
    }


def worms_match(client: httpx.Client, name: str) -> dict | None:
    """Resolve a marine name via WoRMS Aphia records.

    Args:
        client: Sync HTTP client.
        name: Candidate scientific name.

    Returns:
        Record dict or None when WoRMS knows nothing by that name.
    """
    if _looks_like_author_or_place(name):
        return None
    try:
        resp = client.get(f"{WORMS_URL}/{name}", params={"like": "false", "marine_only": "true"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.warning("WoRMS match failed for {!r}: {}", name, exc)
        return None
    if not isinstance(data, list) or not data:
        return None
    rec = data[0]
    if not rec.get("AphiaID"):
        return None
    scientific_name = rec.get("scientificname") or name
    return {
        "scientific_name": scientific_name,
        "canonical_name": rec.get("valid_name") or scientific_name,
        "rank": (rec.get("rank") or "").lower() or None,
        "taxon_id": f"worms:{rec['AphiaID']}",
        "kingdom": rec.get("kingdom"),
        "source": "worms",
        "match_type": "EXACT",
        "match_confidence": None,
        "taxonomic_status": rec.get("status"),
    }


def resolve_species(client: httpx.Client, name: str) -> dict | None:
    """Resolve a name: GBIF first, WoRMS marine fallback.

    Args:
        client: Sync HTTP client.
        name: Candidate scientific name.

    Returns:
        Record dict or None from both sources.
    """
    name = (name or "").strip()
    if not name:
        return None
    return gbif_match(client, name) or worms_match(client, name)


def link_paper_species(
    conn,
    paper_id: int,
    name: str,
    record: dict,
    *,
    page_no: int | None = None,
    quote: str | None = None,
    water_body_id: int | None = None,
    evidence_method: str | None = None,
) -> int | None:
    """Upsert species and link it to a paper (counts unknown → NULL).

    Args:
        conn: Miner SQLite connection.
        paper_id: Article row ID.
        name: Mentioned name (vernacular filler when scientific differs).
        record: Resolver record dict.
        page_no: Evidence page.
        quote: Evidence quote.
        water_body_id: Linked water body, if known.
        evidence_method: Resolution/evidence method recorded on the link.

    Returns:
        paper_species row ID, or None when record is empty.
    """
    if not record or not record.get("scientific_name"):
        return None
    conn.execute(
        "INSERT OR IGNORE INTO species (scientific_name, vernacular_tr, rank,"
        " taxon_id, kingdom, source, canonical_name, match_type, match_confidence,"
        " taxonomic_status, evidence_method) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            record["scientific_name"],
            name if name != record["scientific_name"] else None,
            record.get("rank"),
            record.get("taxon_id"),
            record.get("kingdom"),
            record.get("source"),
            record.get("canonical_name"),
            record.get("match_type"),
            record.get("match_confidence"),
            record.get("taxonomic_status"),
            evidence_method,
        ),
    )
    species_id = conn.execute(
        "SELECT id FROM species WHERE scientific_name = ?", (record["scientific_name"],)
    ).fetchone()[0]
    conn.execute(
        "UPDATE species SET canonical_name = COALESCE(canonical_name, ?),"
        " match_type = COALESCE(match_type, ?),"
        " match_confidence = COALESCE(match_confidence, ?),"
        " taxonomic_status = COALESCE(taxonomic_status, ?),"
        " evidence_method = COALESCE(evidence_method, ?) WHERE id = ?",
        (
            record.get("canonical_name"),
            record.get("match_type"),
            record.get("match_confidence"),
            record.get("taxonomic_status"),
            evidence_method,
            species_id,
        ),
    )
    cur = conn.execute(
        "INSERT INTO paper_species (paper_id, species_id, water_body_id, page_no, quote,"
        " review_status, evidence_method) VALUES (?, ?, ?, ?, ?, 'unverified', ?)",
        (paper_id, species_id, water_body_id, page_no, quote, evidence_method),
    )
    return cur.lastrowid
