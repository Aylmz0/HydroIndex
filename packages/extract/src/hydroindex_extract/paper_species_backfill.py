"""DergiPark paper-species backfill extractor (Layer 1 fauna/flora, issue #27).

Streams the silver pages Parquet (OAI-PMH harvest text layer), reuses the
PH.4 mention machinery (candidate detection, GBIF Backbone cache resolution,
water-body linking, presence typing, taxon-mention gate), and emits
candidate ``paper_species`` rows for flagship water bodies only.

Evidence rule: every emitted row carries ``paper_id + page_no +
quote_span + extraction_method``. Rows failing any part of the chain are
dropped, never invented. Stricter than raw mentions, per the 2026-12-05
PH.5 review (strict presence precision 0.40 on staging):

- ``mention_type == "presence"`` only (absence/laboratory/introduced out);
- ``link_scope == "same_page"`` only (paper-level fallback links out);
- GBIF ``taxon_id`` resolution required (labelled ``gbif_taxon_id``; the
  paper evidence itself is DergiPark, never GBIF);
- one row per (paper, taxon, water body): earliest page wins.

Output is a machine-checked JSONL candidate file plus a SHA-256 manifest.
It never writes a database by itself. ``write_species_rows`` applies
validated rows to a caller-owned connection (e.g. an owner-run DB copy);
the mining database is only ever opened read-only by the CLI.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path

import pyarrow.parquet as pq
from hydroindex_core.match import VariantIndex
from hydroindex_core.tr_fold import tr_fold

from hydroindex_extract.taxon_mentions import (
    DiskTaxonCache,
    extract_page_mentions,
    iter_page_parquet_files,
    resolve_page_id_column,
)

SPECIES_BACKFILL_VERSION = "paper-species-backfill-v1"
BACKFILL_SCHEMA = "hydroindex-paper-species-backfill-v1"


def _species_name_keys(name: str) -> tuple[str, ...]:
    """Folded lookup keys for a scientific name, authority suffix stripped."""
    keys = {tr_fold(name)}
    base = name.split(" (")[0].strip()
    if base:
        keys.add(tr_fold(base))
    parts = base.split()
    if len(parts) >= 2:
        keys.add(tr_fold(" ".join(parts[:2])))
    return tuple(sorted(keys))


def load_species_ids(conn: sqlite3.Connection) -> dict[str, int]:
    """Map folded species names (scientific + vernacular) to species ids."""
    mapping: dict[str, int] = {}
    rows = conn.execute("SELECT id, scientific_name, vernacular_tr FROM species").fetchall()
    for species_id, scientific_name, vernacular_tr in rows:
        for name in (scientific_name, vernacular_tr):
            if name:
                for key in _species_name_keys(str(name)):
                    mapping.setdefault(key, int(species_id))
    return mapping


def is_valid_backfill_row(row: Mapping[str, object]) -> bool:
    """True iff the row carries the full 4-part evidence chain."""
    paper_id = row.get("paper_id")
    page_no = row.get("page_no")
    quote = row.get("quote_span")
    method = row.get("extraction_method")
    body_id = row.get("water_body_id")
    if not paper_id or not str(paper_id).strip():
        return False
    if isinstance(page_no, bool) or not isinstance(page_no, int) or page_no <= 0:
        return False
    if not quote or not str(quote).strip():
        return False
    if not method or not str(method).strip():
        return False
    if isinstance(body_id, bool) or not isinstance(body_id, int) or body_id <= 0:
        return False
    return bool(row.get("scientific_name")) and bool(row.get("gbif_taxon_id"))


def rows_from_mentions(
    mentions: Iterable[Mapping[str, object]],
    *,
    flagship_body_ids: frozenset[int],
    species_id_by_key: Mapping[str, int],
) -> list[dict]:
    """Filter gated mention dicts to deduped paper-species candidate rows."""
    best: dict[tuple[str, str, int], dict] = {}
    for mention in mentions:
        if mention.get("mention_type") != "presence":
            continue
        if mention.get("link_scope") != "same_page":
            continue
        taxon_id = mention.get("taxon_id")
        if not taxon_id:
            continue
        try:
            body_id = int(str(mention.get("water_body_id")))
            page_no = int(str(mention.get("page_no")))
        except TypeError, ValueError:
            continue
        if body_id not in flagship_body_ids:
            continue
        scientific_name = str(
            mention.get("matched_name") or mention.get("taxon_name") or ""
        ).strip()
        if not scientific_name:
            continue
        species_id = None
        for candidate_name in (scientific_name, str(mention.get("taxon_name") or "")):
            for key in _species_name_keys(candidate_name):
                if key in species_id_by_key:
                    species_id = species_id_by_key[key]
                    break
            if species_id is not None:
                break
        row = {
            "paper_id": str(mention.get("paper_id") or ""),
            "species_id": species_id,
            "scientific_name": scientific_name,
            "gbif_taxon_id": str(taxon_id),
            "source": "DergiPark",
            "water_body_id": body_id,
            "page_no": page_no,
            "quote": str(mention.get("quote_span") or ""),
            "quote_span": str(mention.get("quote_span") or ""),
            "extraction_method": SPECIES_BACKFILL_VERSION,
            "habitat_zone": str(mention.get("habitat_zone") or "unproven"),
            "review_status": "machine_checked",
        }
        if not is_valid_backfill_row(row):
            continue
        key = (row["paper_id"], row["gbif_taxon_id"], body_id)
        current = best.get(key)
        if current is None or page_no < int(current["page_no"]):
            best[key] = row
    return sorted(
        best.values(),
        key=lambda r: (r["water_body_id"], r["paper_id"], r["page_no"], r["scientific_name"]),
    )


def _gbif_taxon_id_value(taxon_id: str) -> str:
    return taxon_id if taxon_id.startswith("gbif:") else f"gbif:{taxon_id}"


def write_species_rows(conn: sqlite3.Connection, rows: Iterable[Mapping[str, object]]) -> int:
    """Insert validated backfill rows into ``species``/``paper_species``.

    The caller owns the connection and transaction (this function never
    commits). Missing species are inserted from the GBIF-labelled taxon
    resolution. Re-running with the same rows inserts nothing. Returns the
    number of new ``paper_species`` rows inserted; invalid rows are skipped.
    """
    inserted = 0
    for row in rows:
        if not is_valid_backfill_row(row):
            continue
        try:
            paper_pk = int(str(row["paper_id"]))
        except TypeError, ValueError:
            continue
        species_id = row.get("species_id")
        if species_id is None:
            found = conn.execute(
                "SELECT id FROM species WHERE scientific_name = ?",
                (str(row["scientific_name"]),),
            ).fetchone()
            if found is None:
                cursor = conn.execute(
                    "INSERT INTO species (scientific_name, taxon_id, source) VALUES (?, ?, 'gbif')",
                    (str(row["scientific_name"]), _gbif_taxon_id_value(str(row["gbif_taxon_id"]))),
                )
                species_id = int(cursor.lastrowid)
            else:
                species_id = int(found[0])
        exists = conn.execute(
            "SELECT 1 FROM paper_species"
            " WHERE paper_id = ? AND species_id = ? AND water_body_id = ?",
            (paper_pk, int(species_id), int(row["water_body_id"])),
        ).fetchone()
        if exists is not None:
            continue
        habitat = str(row.get("habitat_zone") or "")
        conn.execute(
            "INSERT INTO paper_species"
            " (paper_id, species_id, water_body_id, habitat, page_no, quote)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                paper_pk,
                int(species_id),
                int(row["water_body_id"]),
                habitat if habitat and habitat != "unproven" else None,
                int(row["page_no"]),
                str(row["quote_span"]),
            ),
        )
        inserted += 1
    return inserted


def stream_species_backfill(
    pages_parquet: Path,
    *,
    cache: DiskTaxonCache,
    body_index: VariantIndex | None,
    paper_bodies_by_paper: Mapping[str, tuple[int, ...]],
    oai_to_paper_id: Mapping[str, str],
    flagship_body_ids: frozenset[int],
    species_id_by_key: Mapping[str, int],
    output_jsonl: Path,
    manifest_path: Path,
    batch_size: int = 1_000,
) -> dict:
    """Stream pages Parquet to a deduped backfill JSONL + SHA-256 manifest."""
    candidates: list[dict] = []
    for pq_file in iter_page_parquet_files(pages_parquet):
        pf = pq.ParquetFile(pq_file)
        id_col = resolve_page_id_column(pf, pq_file)
        for batch in pf.iter_batches(batch_size=batch_size, columns=[id_col, "page_no", "text"]):
            for row in batch.to_pylist():
                raw_id = str(row[id_col])
                pid = oai_to_paper_id.get(raw_id, raw_id) if id_col == "article_id" else raw_id
                accepted, _quarantined = extract_page_mentions(
                    paper_id=pid,
                    page_no=int(row["page_no"] or 0),
                    page_text=str(row.get("text") or ""),
                    cache=cache,
                    body_index=body_index,
                    paper_body_ids=paper_bodies_by_paper.get(pid, ()),
                )
                for mention in accepted:
                    if mention.get("mention_type") != "presence":
                        continue
                    if mention.get("link_scope") != "same_page":
                        continue
                    try:
                        if int(str(mention.get("water_body_id"))) not in flagship_body_ids:
                            continue
                    except TypeError, ValueError:
                        continue
                    candidates.append(mention)

    rows = rows_from_mentions(
        candidates,
        flagship_body_ids=flagship_body_ids,
        species_id_by_key=species_id_by_key,
    )

    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = output_jsonl.with_name(output_jsonl.name + ".tmp")
    with tmp_out.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    tmp_out.replace(output_jsonl)

    digest = hashlib.sha256()
    with output_jsonl.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)

    manifest = {
        "schema": BACKFILL_SCHEMA,
        "extractor_version": SPECIES_BACKFILL_VERSION,
        "record_count": len(rows),
        "flagship_body_ids": sorted(flagship_body_ids),
        "output_jsonl": output_jsonl.name,
        "output_sha256": digest.hexdigest(),
        "source": (
            "DergiPark pages Parquet (OAI-PMH harvest); gbif_taxon_id is the "
            "GBIF Backbone resolution label, not DergiPark evidence"
        ),
        "review_status": (
            "machine_checked; apply with write_species_rows on a DB copy, "
            "human review still required before publication"
        ),
    }
    tmp_m = manifest_path.with_name(manifest_path.name + ".tmp")
    tmp_m.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    tmp_m.replace(manifest_path)
    return manifest


__all__ = [
    "BACKFILL_SCHEMA",
    "SPECIES_BACKFILL_VERSION",
    "is_valid_backfill_row",
    "load_species_ids",
    "rows_from_mentions",
    "stream_species_backfill",
    "write_species_rows",
]
