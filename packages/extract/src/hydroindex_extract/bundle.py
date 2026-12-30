"""Compact flagship bundle builder for the VDS deployment (issue #28).

Reads the production database strictly ``mode=ro``, subsets only the
locked flagship water bodies (Van 1, Eğirdir 4, Salda 17), and emits a
single-file compact SQLite bundle (no FTS tables, VACUUMed), the gold
habitat JSONL files, a README, and a citation-audit manifest.

Strip-only: table DDL is copied verbatim from the source
``sqlite_master`` for the selected tables, so the bundle keeps exactly
the table/column names the web panel reads. No schema is invented here.

Citation gate scope (documented interpretation of issue #28): the
gate-failing "datum rows" are measurements plus gold features/traits.
``paper_water_body``/``paper_species`` link rows and GBIF occurrences
still appear in the manifest with their chain fields, but their
completeness is only reported, because abstract-scoped link rows
legitimately carry no page number, legacy ``paper_species`` has no
extraction-method column, and GBIF occurrences have no paper chain by
design (they stay labelled GBIF). A gated row fails the build when it
lacks any part of ``paper_id + page_no + quote_span +
extraction_method`` or any bibliography field (authors, year, title,
journal, volume, issue, DOI-or-DergiPark-URL).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from hydroindex_extract.bibliography_enrichment import (
    ENRICHMENT_SCHEMA,
    ISSUE_NOT_APPLICABLE,
    VOLUME_NOT_APPLICABLE,
    BibliographyEnrichment,
    load_bibliography_enrichment,
    resolve_applied_fields,
    validate_record_identity,
)

FLAGSHIP_LAKE_IDS: tuple[int, ...] = (
    1,
    2,
    3,
    4,
    5,
    6,
    8,
    9,
    10,
    15,
    16,
    17,
    18,
    2925,
    2936,
    2953,
    3201,
    3228,
    3241,
    3544,
    3825,
    4284,
)
FLAGSHIP_RESERVOIR_IDS: tuple[int, ...] = (35, 36, 4090)
FLAGSHIP_WETLAND_IDS: tuple[int, ...] = (42, 43, 41)
FLAGSHIP_RIVER_IDS: tuple[int, ...] = (21, 67, 23)
FLAGSHIP_SEA_IDS: tuple[int, ...] = (31, 32, 33, 34)
FLAGSHIP_IDS: tuple[int, ...] = (
    FLAGSHIP_LAKE_IDS
    + FLAGSHIP_RESERVOIR_IDS
    + FLAGSHIP_WETLAND_IDS
    + FLAGSHIP_RIVER_IDS
    + FLAGSHIP_SEA_IDS
)
# Expanded 35-body flagship bundle measures ~281 MB (~268 MiB: about
# 147.2 MB compact.sqlite + 133.7 MB citation manifest); 384 MiB keeps
# headroom while preserving the fail-closed size gate.
DEFAULT_MAX_BYTES = 384 * 1024 * 1024
SIZE_CAP_RATIONALE = (
    "Expanded 35-body flagship bundle measured ~281 MB (~268 MiB: "
    "147.2 MB compact.sqlite + 133.7 MB citation manifest); 384 MiB cap "
    "retains headroom and the builder still fails closed when exceeded."
)
MANIFEST_NAME = "citation-audit-manifest.json"
DATABASE_NAME = "compact.sqlite"
README_NAME = "README.md"
GOLD_DIR_NAME = Path("data") / "gold"
REQUIRED_GOLD_FILES = ("features.jsonl", "traits.jsonl")
OPTIONAL_GOLD_FILES = ("occurrences.jsonl",)
GATED_SOURCES = ("measurements", "gold/features.jsonl", "gold/traits.jsonl")

# Parent-first so foreign keys resolve even if a reader enables them.
SELECTED_TABLES = (
    "water_bodies",
    "water_body_aliases",
    "journals",
    "articles",
    "authors",
    "species",
    "paper_species",
    "paper_water_body",
    "measurements",
)


class BundleGateError(Exception):
    """The citation audit (or size cap) failed; the manifest is on disk."""

    def __init__(self, message: str, result: BundleResult) -> None:
        super().__init__(message)
        self.result = result


@dataclass
class BundleResult:
    """Outcome of a bundle build (also attached to gate failures)."""

    output_dir: Path
    manifest_path: Path
    manifest_sha256: str = ""
    total_bytes: int = 0
    gate_status: str = "FAIL"
    table_counts: dict[str, int] = field(default_factory=dict)
    gold_record_counts: dict[str, int] = field(default_factory=dict)
    violations: list[dict] = field(default_factory=list)
    enrichment_sha256: str = ""
    enrichment_applied_paper_ids: list[int] = field(default_factory=list)
    volume_waiver_paper_ids: list[int] = field(default_factory=list)
    issue_waiver_paper_ids: list[int] = field(default_factory=list)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _placeholders(count: int) -> str:
    return ",".join("?" for _ in range(count))


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _bibliography(
    conn: sqlite3.Connection,
    paper_id: int,
    article_ids: set[int] | None = None,
    enrichment: BibliographyEnrichment | None = None,
) -> dict | None:
    """Build the DergiPark bibliography for one article (mirrors web deps)."""
    if article_ids is None:
        article_ids = _article_ids(conn)
    if paper_id not in article_ids:
        return None
    cols = set(_columns(conn, "articles"))
    row = conn.execute("SELECT * FROM articles WHERE id = ?", (paper_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)

    def val(key: str) -> str | None:
        if key not in cols:
            return None
        value = data.get(key)
        text = str(value).strip() if value is not None else ""
        return text or None

    journal = val("journal_title")
    short_name = None
    journal_id = data.get("journal_id")
    if journal_id is not None and "journals" in _table_names(conn):
        jrow = conn.execute("SELECT * FROM journals WHERE id = ?", (journal_id,)).fetchone()
        if jrow is not None:
            jdata = dict(jrow)
            jname = jdata.get("name")
            journal = journal or (str(jname).strip() if jname else None)
            sname = jdata.get("short_name")
            short_name = str(sname).strip() if sname else None
    authors: list[str] = []
    if {"article_id", "name"} <= set(_columns(conn, "authors")):
        authors = [
            str(r[0]).strip()
            for r in conn.execute(
                "SELECT name FROM authors WHERE article_id = ? ORDER BY id",
                (paper_id,),
            ).fetchall()
            if str(r[0]).strip()
        ]
    year_match = re.search(r"\d{4}", val("publication_date") or "")
    doi = val("doi")
    oai = val("oai_identifier")
    dergipark_url = None
    if oai and "/" in oai and short_name:
        dergipark_url = (
            f"https://dergipark.org.tr/tr/pub/{short_name}/article/{oai.rsplit('/', 1)[-1]}"
        )
    result = {
        "source": "DergiPark",
        "paper_id": paper_id,
        "authors": authors,
        "year": int(year_match.group(0)) if year_match else None,
        "title": val("title"),
        "journal": journal,
        "volume": val("volume"),
        "issue": val("issue"),
        "doi": doi,
        "doi_url": f"https://doi.org/{doi}" if doi else None,
        "dergipark_url": dergipark_url,
    }
    if enrichment is not None:
        record = enrichment.record_for(paper_id)
        if record is not None:
            enrichment.apply(
                record,
                result,
                article_doi=doi,
                oai_identifier=oai,
                journal=journal,
                year=result["year"],
            )
    return result


def _table_names(conn: sqlite3.Connection) -> set[str]:
    return {
        r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }


def _article_ids(conn: sqlite3.Connection) -> set[int]:
    return {int(r[0]) for r in conn.execute("SELECT id FROM articles").fetchall()}


def _gold_rows(gold_dir: Path, flagship_ids: tuple[int, ...]) -> dict[str, list[dict]]:
    """Read gold JSONL files, keeping only flagship water-body rows."""
    flags = set(flagship_ids)
    out: dict[str, list[dict]] = {}
    for name in REQUIRED_GOLD_FILES:
        path = gold_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"required gold file missing: {path}")
        out[name] = _filter_gold_file(path, flags)
    for name in OPTIONAL_GOLD_FILES:
        path = gold_dir / name
        if path.is_file():
            out[name] = _filter_gold_file(path, flags)
    return out


def _filter_gold_file(path: Path, flags: set[int]) -> list[dict]:
    rows: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            try:
                body_id = int(str(row.get("water_body_id")))
            except TypeError, ValueError:
                continue
            if body_id in flags:
                rows.append(row)

    def sort_key(row: dict) -> tuple:
        ident = row.get("feature_id") or row.get("trait_id") or row.get("occurrence_id") or ""
        try:
            page = int(row.get("page_no") or 0)
        except TypeError, ValueError:
            page = 0
        return (
            int(str(row.get("water_body_id"))),
            str(row.get("paper_id") or ""),
            page,
            str(ident),
        )

    return sorted(rows, key=sort_key)


def _flagship_paper_ids(
    conn: sqlite3.Connection,
    flagship_ids: tuple[int, ...],
    gold: dict[str, list[dict]],
) -> list[int]:
    marks = _placeholders(len(flagship_ids))
    papers: set[int] = set()
    for table in ("paper_water_body", "measurements", "paper_species"):
        papers |= {
            int(r[0])
            for r in conn.execute(
                f"SELECT DISTINCT paper_id FROM {table} WHERE water_body_id IN ({marks})",
                flagship_ids,
            ).fetchall()
            if r[0] is not None
        }
    for rows in gold.values():
        for row in rows:
            try:
                papers.add(int(str(row.get("paper_id"))))
            except TypeError, ValueError:
                continue
    papers &= _article_ids(conn)
    return sorted(papers)


def _table_queries(
    flagship_ids: tuple[int, ...], paper_ids: list[int]
) -> list[tuple[str, str, tuple]]:
    """(table, SELECT with ? params, params) per selected table, ORDER BY id."""
    flags = _placeholders(len(flagship_ids))
    if paper_ids:
        papers = _placeholders(len(paper_ids))
        article_sql = f"SELECT * FROM articles WHERE id IN ({papers}) ORDER BY id"
        author_sql = f"SELECT * FROM authors WHERE article_id IN ({papers}) ORDER BY id"
        paper_params: tuple = tuple(paper_ids)
    else:
        article_sql = "SELECT * FROM articles WHERE 1 = 0 ORDER BY id"
        author_sql = "SELECT * FROM authors WHERE 1 = 0 ORDER BY id"
        paper_params = ()
    return [
        (
            "water_bodies",
            f"SELECT * FROM water_bodies WHERE id IN ({flags}) ORDER BY id",
            flagship_ids,
        ),
        (
            "water_body_aliases",
            f"SELECT * FROM water_body_aliases WHERE water_body_id IN ({flags}) ORDER BY id",
            flagship_ids,
        ),
        (
            "articles",
            article_sql,
            paper_params,
        ),
        (
            "authors",
            author_sql,
            paper_params,
        ),
        (
            "paper_species",
            f"SELECT * FROM paper_species WHERE water_body_id IN ({flags}) ORDER BY id",
            flagship_ids,
        ),
        (
            "paper_water_body",
            f"SELECT * FROM paper_water_body WHERE water_body_id IN ({flags}) ORDER BY id",
            flagship_ids,
        ),
        (
            "measurements",
            f"SELECT * FROM measurements WHERE water_body_id IN ({flags}) ORDER BY id",
            flagship_ids,
        ),
    ]


def _write_compact_db(
    src: sqlite3.Connection,
    dest_path: Path,
    flagship_ids: tuple[int, ...],
    paper_ids: list[int],
    enrichment: BibliographyEnrichment | None = None,
) -> dict[str, int]:
    """Copy the flagship subset into a fresh compact SQLite file."""
    if dest_path.exists():
        dest_path.unlink()
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = dest_path.with_name(dest_path.name + suffix)
        if sidecar.exists():
            sidecar.unlink()
    dest = sqlite3.connect(dest_path)
    try:
        dest.execute("PRAGMA page_size = 4096")
        journal_ids = (
            {
                int(r[0])
                for r in src.execute(
                    f"SELECT DISTINCT journal_id FROM articles WHERE id IN "
                    f"({_placeholders(len(paper_ids))})",
                    paper_ids,
                ).fetchall()
                if r[0] is not None
            }
            if paper_ids
            else set()
        )
        species_ids = {
            int(r[0])
            for r in src.execute(
                f"SELECT DISTINCT species_id FROM paper_species WHERE water_body_id IN "
                f"({_placeholders(len(flagship_ids))})",
                flagship_ids,
            ).fetchall()
            if r[0] is not None
        }
        queries: dict[str, tuple[str, tuple]] = {}
        for table, sql, params in _table_queries(flagship_ids, paper_ids):
            queries[table] = (sql, params)
        queries["journals"] = (
            (
                f"SELECT * FROM journals WHERE id IN ({_placeholders(len(journal_ids))}) ORDER BY id",
                tuple(sorted(journal_ids)),
            )
            if journal_ids
            else ("SELECT * FROM journals WHERE 1 = 0 ORDER BY id", ())
        )
        queries["species"] = (
            (
                f"SELECT * FROM species WHERE id IN ({_placeholders(len(species_ids))}) ORDER BY id",
                tuple(sorted(species_ids)),
            )
            if species_ids
            else ("SELECT * FROM species WHERE 1 = 0 ORDER BY id", ())
        )
        counts: dict[str, int] = {}
        for table in SELECTED_TABLES:
            ddl_row = src.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
                (table,),
            ).fetchone()
            if ddl_row is None or not ddl_row[0]:
                raise ValueError(f"source DB is missing required table: {table}")
            dest.execute(ddl_row[0])
            sql, params = queries[table]
            rows = src.execute(sql, params).fetchall()
            if rows:
                cols = _columns(src, table)
                marks = ",".join("?" for _ in cols)
                quoted = ",".join('"' + c.replace('"', '""') + '"' for c in cols)
                dest.executemany(f'INSERT INTO "{table}" ({quoted}) VALUES ({marks})', rows)
            counts[table] = len(rows)
        index_sql = [
            r[0]
            for r in src.execute(
                "SELECT sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL "
                f"AND tbl_name IN ({_placeholders(len(SELECTED_TABLES))}) ORDER BY name",
                SELECTED_TABLES,
            ).fetchall()
            if "fts" not in r[0].lower()
        ]
        for ddl in index_sql:
            dest.execute(ddl)
        if enrichment is not None:
            _apply_compact_article_enrichment(dest, enrichment)
        dest.commit()
        dest.execute("VACUUM")
    finally:
        dest.close()
    # Verify the bundle opens read-only and carries no FTS tables.
    check = sqlite3.connect(f"file:{dest_path.resolve()}?mode=ro", uri=True)
    try:
        names = _table_names(check)
        fts = sorted(n for n in names if "fts" in n.lower())
        if fts:
            raise RuntimeError(f"compact bundle unexpectedly contains FTS tables: {fts}")
    finally:
        check.close()
    return counts


def _apply_compact_article_enrichment(
    dest: sqlite3.Connection, enrichment: BibliographyEnrichment
) -> None:
    """Apply validated missing-only enrichment fields to compact article rows."""
    cols = set(_columns(dest, "articles"))
    required = {
        "id",
        "doi",
        "oai_identifier",
        "journal_title",
        "publication_date",
        "volume",
        "issue",
    }
    if not required <= cols:
        return
    updates: list[tuple[str, object]] = []
    dest.row_factory = sqlite3.Row
    for row in dest.execute("SELECT * FROM articles ORDER BY id").fetchall():
        data = dict(row)
        try:
            paper_id = int(data["id"])
        except TypeError, ValueError:
            continue
        record = enrichment.record_for(paper_id)
        if record is None:
            continue
        validate_record_identity(
            record,
            article_doi=data.get("doi"),
            oai_identifier=data.get("oai_identifier"),
        )
        year_match = re.search(r"\d{4}", str(data.get("publication_date") or ""))
        existing = {
            "year": int(year_match.group(0)) if year_match else None,
            "volume": data.get("volume"),
            "issue": data.get("issue"),
        }
        applied, _, _ = resolve_applied_fields(
            enrichment,
            record,
            existing=existing,
            journal_name=str(data.get("journal_title") or ""),
        )
        if not applied:
            continue
        assignments: list[str] = []
        params: list[object] = []
        if "year" in applied and "publication_date" in cols:
            assignments.append("publication_date = ?")
            params.append(str(applied["year"]))
        for field_name in ("volume", "issue"):
            if field_name in applied and field_name in cols:
                assignments.append(f"{field_name} = ?")
                params.append(str(applied[field_name]))
        if assignments:
            updates.append(
                (f"UPDATE articles SET {', '.join(assignments)} WHERE id = ?", (*params, paper_id))
            )
    for sql, params in updates:
        dest.execute(sql, params)


def _missing_fields(
    *,
    paper_id: object,
    page_no: object,
    quote: object,
    method: object,
    bibliography: dict | None,
) -> list[str]:
    missing: list[str] = []
    if paper_id is None or (isinstance(paper_id, str) and not paper_id.strip()):
        missing.append("paper_id")
    if page_no is None:
        missing.append("page_no")
    if quote is None or not str(quote).strip():
        missing.append("quote_span")
    if method is None or not str(method).strip():
        missing.append("extraction_method")
    bib = bibliography or {}
    if not bib.get("authors"):
        missing.append("authors")
    if bib.get("year") is None:
        missing.append("year")
    if not bib.get("title"):
        missing.append("title")
    if not bib.get("journal"):
        missing.append("journal")
    if not bib.get("volume"):
        waiver = bib.get("volume_waiver")
        waived = (
            isinstance(waiver, dict)
            and waiver.get("status") == VOLUME_NOT_APPLICABLE
            and bool(str(waiver.get("evidence_url") or "").strip())
            and bool(str(waiver.get("justification") or "").strip())
        )
        if not waived:
            missing.append("volume")
    if not bib.get("issue"):
        issue_waiver = bib.get("issue_waiver")
        issue_waived = (
            isinstance(issue_waiver, dict)
            and issue_waiver.get("status") == ISSUE_NOT_APPLICABLE
            and bool(str(issue_waiver.get("evidence_url") or "").strip())
            and bool(str(issue_waiver.get("justification") or "").strip())
        )
        if not issue_waived:
            missing.append("issue")
    if not bib.get("doi") and not bib.get("dergipark_url"):
        missing.append("doi_or_dergipark_url")
    return missing


def _audit_rows(
    src: sqlite3.Connection,
    flagship_ids: tuple[int, ...],
    gold: dict[str, list[dict]],
    bib_cache: dict[int, dict | None],
    enrichment: BibliographyEnrichment | None = None,
) -> tuple[list[dict], list[dict], dict[str, dict[str, int]]]:
    """Build manifest entries; return (entries, gate violations, link gaps)."""
    entries: list[dict] = []
    violations: list[dict] = []
    link_gaps: dict[str, dict[str, int]] = {}

    article_ids = _article_ids(src)

    def bib(paper_id: object) -> dict | None:
        try:
            pid = int(str(paper_id))
        except TypeError, ValueError:
            return None
        if pid not in bib_cache:
            bib_cache[pid] = _bibliography(src, pid, article_ids, enrichment)
        return bib_cache[pid]

    flags = _placeholders(len(flagship_ids))

    def add_gated(entry: dict, missing: list[str]) -> None:
        entries.append(entry)
        if missing:
            violations.append(
                {
                    "source": entry["source_table"],
                    "row_id": entry["row_id"],
                    "paper_id": entry["paper_id"],
                    "missing": missing,
                }
            )

    meas_cols = set(_columns(src, "measurements"))
    for row in src.execute(
        f"SELECT * FROM measurements WHERE water_body_id IN ({flags}) ORDER BY id",
        flagship_ids,
    ).fetchall():
        data = dict(row)
        b = bib(data.get("paper_id"))
        entry = {
            "source_table": "measurements",
            "source": "DergiPark",
            "row_id": data.get("id"),
            "water_body_id": data.get("water_body_id"),
            "paper_id": data.get("paper_id"),
            "page_no": data.get("page_no"),
            "quote_span": data.get("quote_span") if "quote_span" in meas_cols else None,
            "extraction_method": data.get("extraction_method")
            if "extraction_method" in meas_cols
            else None,
            "bibliography": b,
        }
        add_gated(
            entry,
            _missing_fields(
                paper_id=entry["paper_id"],
                page_no=entry["page_no"],
                quote=entry["quote_span"],
                method=entry["extraction_method"],
                bibliography=b,
            ),
        )

    for table, quote_col, method_col in (
        ("paper_water_body", "mention_text", "extraction_method"),
        ("paper_species", "quote", "evidence_method"),
    ):
        cols = set(_columns(src, table))
        gaps = {
            "rows": 0,
            "missing_page_no": 0,
            "missing_quote_span": 0,
            "missing_extraction_method": 0,
        }
        for row in src.execute(
            f"SELECT * FROM {table} WHERE water_body_id IN ({flags}) ORDER BY id",
            flagship_ids,
        ).fetchall():
            data = dict(row)
            quote = data.get(quote_col) if quote_col in cols else None
            method = data.get(method_col) if method_col in cols else None
            gaps["rows"] += 1
            gaps["missing_page_no"] += int(data.get("page_no") is None)
            gaps["missing_quote_span"] += int(not str(quote or "").strip())
            gaps["missing_extraction_method"] += int(not str(method or "").strip())
            entries.append(
                {
                    "source_table": table,
                    "source": "DergiPark",
                    "row_id": data.get("id"),
                    "water_body_id": data.get("water_body_id"),
                    "paper_id": data.get("paper_id"),
                    "page_no": data.get("page_no"),
                    "quote_span": quote,
                    "extraction_method": method,
                    "bibliography": bib(data.get("paper_id")),
                }
            )
        link_gaps[table] = gaps

    for name in REQUIRED_GOLD_FILES:
        for row in gold.get(name, []):
            b = bib(row.get("paper_id"))
            entry = {
                "source_table": f"gold/{name}",
                "source": "DergiPark",
                "row_id": row.get("feature_id") or row.get("trait_id"),
                "water_body_id": row.get("water_body_id"),
                "paper_id": row.get("paper_id"),
                "page_no": row.get("page_no"),
                "quote_span": row.get("quote_span"),
                "extraction_method": row.get("extraction_method"),
                "bibliography": b,
            }
            add_gated(
                entry,
                _missing_fields(
                    paper_id=entry["paper_id"],
                    page_no=entry["page_no"],
                    quote=entry["quote_span"],
                    method=entry["extraction_method"],
                    bibliography=b,
                ),
            )
    for row in gold.get("occurrences.jsonl", []):
        entries.append(
            {
                "source_table": "gold/occurrences.jsonl",
                "source": str(row.get("source") or "GBIF"),
                "row_id": row.get("occurrence_id") or row.get("id"),
                "water_body_id": row.get("water_body_id"),
                "paper_id": row.get("paper_id"),
                "page_no": row.get("page_no"),
                "quote_span": row.get("quote_span"),
                "extraction_method": row.get("extraction_method"),
                "bibliography": None,
                "gate_exempt_reason": "GBIF occurrence: no paper evidence chain by design",
            }
        )
    return entries, violations, link_gaps


README_TEXT = """# HydroIndex compact flagship bundle

Single-file read-only bundle for the VDS deployment (issue #28).
Flagships: 22 lakes, 3 reservoirs, 3 wetlands, 3 rivers and 4 seas
(see `flagship_ids` in the manifest).

Contents:

- `compact.sqlite` — flagship subset of the production DB (no FTS).
- `data/gold/` — gold habitat JSONL (features/traits, occurrences if present).
- `citation-audit-manifest.json` — per-row evidence chain + bibliography
  audit. Check `gate.status` is `PASS` before deploying. Bibliography fields
  absent from the read-only source DB are filled from the SHA-256-pinned
  DergiPark enrichment overlay (Crossref / OAI-PMH provenance).

Deploy (Release, Issue 3):

```sh
export HYDROINDEX_DB=/path/to/bundle/compact.sqlite
export HYDROINDEX_HABITAT_DIR=/path/to/bundle/data/gold
# HYDROINDEX_GOLD may be used instead: HYDROINDEX_GOLD=/path/to/bundle/data
# Leave HYDROINDEX_PDF_DIR unset on the VDS (no PDF corpus ships;
# pdf_url falls back to null, bibliography still shown).
uvicorn hydroindex_web.app:app --host 127.0.0.1 --port 8011 --workers 1
```

The web panel opens the database with `mode=ro`; a single worker on
port 8011 is the supported deployment shape.
"""


def build_bundle(
    db_path: Path,
    gold_dir: Path,
    output_dir: Path,
    flagship_ids: tuple[int, ...] = FLAGSHIP_IDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
    enrichment_path: Path | None = None,
    enrichment_sha256_path: Path | None = None,
) -> BundleResult:
    """Build the bundle; raise BundleGateError after writing the manifest
    when the citation gate or the size cap fails."""
    if not db_path.is_file():
        raise FileNotFoundError(f"source DB not found: {db_path}")
    enrichment = load_bibliography_enrichment(enrichment_path, enrichment_sha256_path)
    gold = _gold_rows(gold_dir, flagship_ids)
    output_dir.mkdir(parents=True, exist_ok=True)
    gold_out = output_dir / GOLD_DIR_NAME
    gold_out.mkdir(parents=True, exist_ok=True)
    for name, rows in gold.items():
        text = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
        (gold_out / name).write_text(text, encoding="utf-8")
    (output_dir / README_NAME).write_text(README_TEXT, encoding="utf-8")

    src = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    src.row_factory = sqlite3.Row
    try:
        paper_ids = _flagship_paper_ids(src, flagship_ids, gold)
        db_out = output_dir / DATABASE_NAME
        table_counts = _write_compact_db(
            src, db_out, flagship_ids, paper_ids, enrichment=enrichment
        )
        entries, violations, link_gaps = _audit_rows(
            src, flagship_ids, gold, {}, enrichment=enrichment
        )
    finally:
        src.close()

    applied_fields: dict[int, list[str]] = {}
    waiver_paper_ids: set[int] = set()
    issue_waiver_paper_ids: set[int] = set()
    for entry in entries:
        bibliography = entry.get("bibliography") or {}
        try:
            entry_paper_id = int(str(entry.get("paper_id")))
        except TypeError, ValueError:
            continue
        if bibliography.get("enrichment_fields"):
            applied_fields[entry_paper_id] = list(bibliography["enrichment_fields"])
        if bibliography.get("volume_waiver"):
            waiver_paper_ids.add(entry_paper_id)
        if bibliography.get("issue_waiver"):
            issue_waiver_paper_ids.add(entry_paper_id)
    enrichment_applied_ids = sorted(applied_fields)
    waiver_ids = sorted(waiver_paper_ids)
    issue_waiver_ids = sorted(issue_waiver_paper_ids)

    result = BundleResult(
        output_dir=output_dir,
        manifest_path=output_dir / MANIFEST_NAME,
        table_counts=table_counts,
        gold_record_counts={name: len(rows) for name, rows in gold.items()},
        violations=violations,
        enrichment_sha256=enrichment.sha256,
        enrichment_applied_paper_ids=enrichment_applied_ids,
        volume_waiver_paper_ids=waiver_ids,
        issue_waiver_paper_ids=issue_waiver_ids,
    )
    manifest: dict = {
        "schema": "hydroindex-bundle-manifest-v1",
        "source_db": db_path.name,
        "flagship_ids": list(flagship_ids),
        "flagship_paper_ids": paper_ids,
        "gate": {
            "status": "FAIL" if violations else "PASS",
            "scope": list(GATED_SOURCES),
            "violation_count": len(violations),
            "violations": violations,
        },
        "bibliography_enrichment": {
            "schema": ENRICHMENT_SCHEMA,
            "sha256": enrichment.sha256,
            "record_count": len(enrichment.records),
            "applied_paper_ids": enrichment_applied_ids,
            "volume_waiver_paper_ids": waiver_ids,
            "issue_waiver_paper_ids": issue_waiver_ids,
            "volumeless_journals": [
                {
                    "key": journal.key,
                    "journal": journal.journal,
                    "status": journal.status,
                    "verified_at": journal.verified_at,
                    "evidence_urls": list(journal.evidence_urls),
                    "justification": journal.justification,
                }
                for _, journal in sorted(enrichment.volumeless_journals.items())
            ],
            "issue_not_applicable_journals": [
                {
                    "key": journal.key,
                    "journal": journal.journal,
                    "status": journal.status,
                    "verified_at": journal.verified_at,
                    "evidence_urls": list(journal.evidence_urls),
                    "justification": journal.justification,
                }
                for _, journal in sorted(enrichment.issue_not_applicable_journals.items())
            ],
        },
        "link_row_completeness": link_gaps,
        "tables": table_counts,
        "gold_record_counts": result.gold_record_counts,
        "rows": entries,
        "files": [],
        "total_bundle_size_bytes": 0,
        "size_cap": {
            "limit_bytes": max_bytes,
            "status": "PASS" if not violations else "FAIL",
            "rationale": SIZE_CAP_RATIONALE,
        },
    }

    def file_entries() -> list[dict]:
        files = []
        db_file = output_dir / DATABASE_NAME
        files.append(
            {
                "path": DATABASE_NAME,
                "sha256": _sha256_file(db_file),
                "size_bytes": db_file.stat().st_size,
                "record_count": sum(table_counts.values()),
            }
        )
        for name in sorted(gold):
            path = gold_out / name
            files.append(
                {
                    "path": f"data/gold/{name}",
                    "sha256": _sha256_file(path),
                    "size_bytes": path.stat().st_size,
                    "record_count": len(gold[name]),
                }
            )
        readme = output_dir / README_NAME
        files.append(
            {
                "path": README_NAME,
                "sha256": _sha256_file(readme),
                "size_bytes": readme.stat().st_size,
                "record_count": None,
            }
        )
        return files

    # The manifest cannot hash itself; iterate until the recorded total
    # (which includes the manifest's own size) is stable.
    manifest["files"] = file_entries()
    for _ in range(10):
        text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        result.manifest_path.write_text(text, encoding="utf-8")
        total = sum(f["size_bytes"] for f in manifest["files"]) + len(text.encode("utf-8"))
        size_ok = total <= max_bytes
        size_status = "PASS" if size_ok else "FAIL"
        if (
            manifest["total_bundle_size_bytes"] == total
            and manifest["size_cap"]["status"] == size_status
        ):
            result.total_bytes = total
            break
        manifest["total_bundle_size_bytes"] = total
        manifest["size_cap"]["status"] = size_status
    else:
        raise RuntimeError("manifest total size did not converge")
    result.manifest_sha256 = _sha256_file(result.manifest_path)
    result.gate_status = manifest["gate"]["status"]

    if violations:
        raise BundleGateError(
            f"citation gate FAILED with {len(violations)} violation(s); see {result.manifest_path}",
            result,
        )
    if result.total_bytes > max_bytes:
        raise BundleGateError(
            f"bundle size {result.total_bytes} exceeds cap {max_bytes}; see {result.manifest_path}",
            result,
        )
    return result
