"""Read-only taxonomy evidence audit against page Parquet and body links.

Existing ``paper_species.quote`` values are often keyword lists rather than
verbatim sentences. The audit therefore requires a taxon identifier token plus
sufficient quote-token coverage on a real page, then a unique page/body link.
Only verified page/body pairs are emitted for copy-only remediation.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from hydroindex_core.tr_fold import tr_fold

from hydroindex_extract.taxonomy import is_plausible_taxon_name

CLASSIFIER_VERSION = "taxonomy-evidence-v1"
MIN_TOKEN_COVERAGE = 0.6
MAX_PAGES = 10_000
MAX_BODY_LINKS_PER_PAPER = 5_000
PAGE_BATCH_SIZE = 2_000
_GENERIC_BODY_TOKENS = {
    "river",
    "lake",
    "dam",
    "reservoir",
    "stream",
    "water",
    "nehri",
    "golu",
    "baraj",
    "turkiye",
    "turkey",
}
_ALLOWED_RANKS = {"species", "subspecies", "variety", "genus", "family", "order", "class", "phylum"}


def _sha256_file(path: Path) -> str:
    """Return a streaming SHA-256 for a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(8 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _require_quiescent(path: Path) -> None:
    """Reject a source with a non-empty SQLite WAL."""
    wal = Path(str(path) + "-wal")
    if wal.exists() and wal.stat().st_size:
        raise ValueError("source database has a non-empty WAL; checkpoint before auditing")


def _sha256_text(text: str) -> str:
    """Return a SHA-256 for page text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _token_list(text: str | None) -> list[str]:
    """Return folded, alphanumeric evidence tokens in source order."""
    folded = tr_fold(html.unescape(text or ""))
    return [token for token in re.findall(r"[a-z0-9]+", folded) if len(token) >= 4]


def _tokens(text: str | None) -> set[str]:
    """Return folded evidence tokens."""
    return set(_token_list(text))


def _distinctive_tokens(text: str | None) -> set[str]:
    """Return name tokens that carry more meaning than generic water words."""
    return _tokens(text) - _GENERIC_BODY_TOKENS


def _taxon_phrase(scientific_name: str, rank: str | None) -> str:
    """Return a contiguous genus/species phrase for page matching."""
    tokens = _token_list(scientific_name)
    if not tokens:
        return ""
    if rank in {"species", "subspecies", "variety"} and len(tokens) >= 2:
        return " ".join(tokens[:2])
    return tokens[0]


def _load_body_evidence(
    conn: sqlite3.Connection, paper_id: int
) -> tuple[dict[tuple[int, int], list[dict]], dict[int, list[dict]], dict[int, list[str]]]:
    """Load a bounded set of page/article body candidates for one paper."""
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT paper_id, page_no, water_body_id, mention_text, confidence,"
            " extraction_method FROM paper_water_body WHERE paper_id = ?"
            " ORDER BY id LIMIT ?",
            (paper_id, MAX_BODY_LINKS_PER_PAPER + 1),
        )
    ]
    if len(rows) > MAX_BODY_LINKS_PER_PAPER:
        raise ValueError("body-link candidate count exceeds MAX_BODY_LINKS_PER_PAPER")
    page_candidates: dict[tuple[int, int], list[dict]] = defaultdict(list)
    article_candidates: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        article_candidates[row["paper_id"]].append(row)
        if row["page_no"] is not None:
            page_candidates[(row["paper_id"], int(row["page_no"]))].append(row)
    body_ids = sorted({int(row["water_body_id"]) for row in rows})
    names: dict[int, list[str]] = defaultdict(list)
    if body_ids:
        body_marks = ",".join("?" for _ in body_ids)
        for row in conn.execute(
            f"SELECT id, name_tr, name_en FROM water_bodies WHERE id IN ({body_marks})",
            body_ids,
        ):
            names[int(row[0])].extend(value for value in (row[1], row[2]) if value)
        for row in conn.execute(
            "SELECT water_body_id, alias FROM water_body_aliases"
            f" WHERE water_body_id IN ({body_marks})",
            body_ids,
        ):
            if row[1]:
                names[int(row[0])].append(row[1])
    return page_candidates, article_candidates, names


def _select_body(
    candidates: list[dict],
    names: dict[int, list[str]],
    quote_tokens: set[str],
    page_text: str,
) -> tuple[int | None, str]:
    """Select a unique body from explicit page/article evidence."""
    distinct = {int(row["water_body_id"]): row for row in candidates}
    if not distinct:
        return None, "body_not_linked"
    if len(distinct) == 1:
        body_id, row = next(iter(distinct.items()))
        return body_id, str(row.get("extraction_method") or "page-link-v1")
    page_tokens = _tokens(page_text)
    quote_matches = {
        body_id
        for body_id in distinct
        if any(
            token in quote_tokens
            for value in [*names.get(body_id, []), distinct[body_id].get("mention_text")]
            for token in _distinctive_tokens(value)
        )
    }
    if len(quote_matches) == 1:
        body_id = next(iter(quote_matches))
        return body_id, str(distinct[body_id].get("extraction_method") or "quote-body-v1")
    page_matches = {
        body_id
        for body_id in distinct
        if any(
            token in page_tokens
            for value in [*names.get(body_id, []), distinct[body_id].get("mention_text")]
            for token in _distinctive_tokens(value)
        )
    }
    if len(page_matches) == 1:
        body_id = next(iter(page_matches))
        return body_id, str(distinct[body_id].get("extraction_method") or "page-body-v1")
    return None, "body_ambiguous"


def audit_taxonomy_evidence(
    db_path: str | Path,
    pages_dir: str | Path,
    output_dir: str | Path,
    *,
    snapshot_sha256: str | None = None,
) -> dict:
    """Audit taxonomy links without modifying the operational database.

    Args:
        db_path: Operational SQLite file.
        pages_dir: Silver page Parquet directory.
        output_dir: Directory for verified/unresolved JSONL artifacts.
        snapshot_sha256: Known source hash; computed and verified when supplied.

    Returns:
        Summary with verified/unresolved counts and reason codes.

    Raises:
        ValueError: On hash mismatch or excessive candidate page count.
    """
    source = Path(db_path)
    pages_path = Path(pages_dir)
    destination = Path(output_dir)
    destination.mkdir(parents=True, exist_ok=True)
    _require_quiescent(source)
    source_hash = _sha256_file(source)
    if snapshot_sha256 is not None and snapshot_sha256 != source_hash:
        raise ValueError("snapshot_sha256 does not match the source database")
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        links = [
            dict(row)
            for row in conn.execute(
                "SELECT l.id, l.paper_id, l.species_id, l.water_body_id, l.page_no,"
                " l.quote, s.scientific_name, s.rank, a.oai_identifier"
                " FROM paper_species l"
                " JOIN species s ON s.id = l.species_id"
                " JOIN articles a ON a.id = l.paper_id ORDER BY l.id"
            )
        ]
    finally:
        conn.close()
    target_articles = {row["oai_identifier"] for row in links if row["oai_identifier"]}
    pages: dict[str, list[dict]] = defaultdict(list)
    page_count = 0
    for parquet_path in sorted(pages_path.glob("*.parquet")):
        parquet = pq.ParquetFile(parquet_path)
        for batch in parquet.iter_batches(
            batch_size=PAGE_BATCH_SIZE,
            columns=["article_id", "page_no", "text", "page_error"],
        ):
            for row in batch.to_pylist():
                article_id = row.get("article_id")
                if article_id not in target_articles or row.get("page_error"):
                    continue
                pages[article_id].append(
                    {
                        "page_no": int(row["page_no"]),
                        "text": row.get("text") or "",
                        "parquet_path": parquet_path,
                    }
                )
                page_count += 1
                if page_count > MAX_PAGES:
                    raise ValueError("candidate page count exceeds MAX_PAGES")
    verified_path = destination / "taxonomy-evidence-verified.jsonl"
    unresolved_path = destination / "taxonomy-evidence-unresolved.jsonl"
    verified_tmp = verified_path.with_name(verified_path.name + ".tmp")
    unresolved_tmp = unresolved_path.with_name(unresolved_path.name + ".tmp")
    reasons: Counter[str] = Counter()
    verified_count = 0
    parquet_hashes: dict[Path, str] = {}
    body_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    body_conn.row_factory = sqlite3.Row
    body_conn.execute("PRAGMA query_only = ON")
    try:
        with (
            verified_tmp.open("w", encoding="utf-8") as verified_handle,
            unresolved_tmp.open("w", encoding="utf-8") as unresolved_handle,
        ):
            for link in links:
                base = {
                    **link,
                    "paper_species_id": link["id"],
                    "classifier_version": CLASSIFIER_VERSION,
                    "snapshot_sha256": source_hash,
                }
                if not is_plausible_taxon_name(link["scientific_name"]):
                    reasons["invalid_taxon_name"] += 1
                    unresolved_handle.write(
                        json.dumps({**base, "reason": "invalid_taxon_name"}, ensure_ascii=False)
                        + "\n"
                    )
                    continue
                if link["rank"] not in _ALLOWED_RANKS:
                    reasons["invalid_rank"] += 1
                    unresolved_handle.write(
                        json.dumps({**base, "reason": "invalid_rank"}, ensure_ascii=False) + "\n"
                    )
                    continue
                quote_tokens = _tokens(link["quote"])
                taxon_phrase = _taxon_phrase(link["scientific_name"], link["rank"])
                if not quote_tokens or not taxon_phrase:
                    reasons["missing_quote_or_taxon"] += 1
                    unresolved_handle.write(
                        json.dumps(
                            {**base, "reason": "missing_quote_or_taxon"},
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    continue
                candidates = []
                for page in pages.get(link["oai_identifier"], []):
                    page_tokens = _tokens(page["text"])
                    page_normalized = " ".join(_token_list(page["text"]))
                    if taxon_phrase not in page_normalized:
                        continue
                    coverage = len(quote_tokens & page_tokens) / len(quote_tokens)
                    if coverage >= MIN_TOKEN_COVERAGE:
                        candidates.append((coverage, page))
                if not candidates:
                    reasons["page_not_found"] += 1
                    unresolved_handle.write(
                        json.dumps({**base, "reason": "page_not_found"}, ensure_ascii=False) + "\n"
                    )
                    continue
                candidates.sort(key=lambda item: (-item[0], item[1]["page_no"]))
                if (
                    len(candidates) > 1
                    and abs(candidates[0][0] - candidates[1][0]) <= 0.05
                    and candidates[0][1]["page_no"] != candidates[1][1]["page_no"]
                ):
                    reasons["page_ambiguous"] += 1
                    unresolved_handle.write(
                        json.dumps({**base, "reason": "page_ambiguous"}, ensure_ascii=False) + "\n"
                    )
                    continue
                coverage, page = candidates[0]
                page_candidates, article_candidates, body_names = _load_body_evidence(
                    body_conn, int(link["paper_id"])
                )
                page_body_rows = page_candidates.get((int(link["paper_id"]), page["page_no"]), [])
                body_rows = page_body_rows or article_candidates.get(int(link["paper_id"]), [])
                body_id, body_method = _select_body(
                    body_rows,
                    body_names,
                    quote_tokens,
                    page["text"],
                )
                if body_id is not None and not page_body_rows:
                    page_tokens = _tokens(page["text"])
                    explicit_body = any(
                        token in quote_tokens or token in page_tokens
                        for value in body_names.get(body_id, [])
                        for token in _distinctive_tokens(value)
                    )
                    if not explicit_body:
                        body_id = None
                        body_method = "body_not_page_linked"
                if body_id is None:
                    reasons[body_method] += 1
                    unresolved_handle.write(
                        json.dumps({**base, "reason": body_method}, ensure_ascii=False) + "\n"
                    )
                    continue
                parquet_path = page["parquet_path"]
                if parquet_path not in parquet_hashes:
                    parquet_hashes[parquet_path] = _sha256_file(parquet_path)
                page_normalized = " ".join(_token_list(page["text"]))
                phrase_position = page_normalized.find(taxon_phrase)
                excerpt_start = max(0, phrase_position - 160)
                excerpt_end = min(len(page_normalized), phrase_position + len(taxon_phrase) + 160)
                payload = {
                    **base,
                    "page_no": page["page_no"],
                    "water_body_id": body_id,
                    "match_score": round(coverage, 4),
                    "match_method": "taxon-page-body-v1",
                    "body_link_method": body_method,
                    "evidence_excerpt": page_normalized[excerpt_start:excerpt_end],
                    "page_text_sha256": _sha256_text(page["text"]),
                    "parquet_path": str(parquet_path),
                    "parquet_sha256": parquet_hashes[parquet_path],
                }
                verified_handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
                verified_count += 1
        os.replace(verified_tmp, verified_path)
        os.replace(unresolved_tmp, unresolved_path)
    finally:
        body_conn.close()
        verified_tmp.unlink(missing_ok=True)
        unresolved_tmp.unlink(missing_ok=True)
    report = {
        "classifier_version": CLASSIFIER_VERSION,
        "source_db": str(source),
        "snapshot_sha256": source_hash,
        "pages_dir": str(pages_path),
        "links": len(links),
        "verified": verified_count,
        "unresolved": len(links) - verified_count,
        "reasons": dict(sorted(reasons.items())),
        "policy": "verified page/body evidence only; no database writes",
    }
    summary_path = destination / "taxonomy-evidence-summary.json"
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
    """CLI entry point for the read-only taxonomy evidence audit."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--pages-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--snapshot-sha256")
    args = parser.parse_args()
    report = audit_taxonomy_evidence(
        args.db,
        args.pages_dir,
        args.output_dir,
        snapshot_sha256=args.snapshot_sha256,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
