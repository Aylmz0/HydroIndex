"""JSONL export — single file, all journals. Parquet export — partitioned."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

import polars as pl
from loguru import logger


def _normalize_doi(doi: str | None) -> str | None:
    """Remove https://doi.org/ or http://doi.org/ prefix from a DOI.

    Args:
        doi: DOI string or None.

    Returns:
        Normalized DOI string, or None if input was None/empty.
    """
    if not doi:
        return None
    return doi.removeprefix("https://doi.org/").removeprefix("http://doi.org/")


def _json_loads(text: str | None) -> list | dict:
    """Deserialize a JSON string, returning [] on failure."""
    if not text:
        return []
    try:
        result = json.loads(text)
        return result if isinstance(result, (list, dict)) else []
    except json.JSONDecodeError, TypeError:
        return []


_FETCH_SIZE = 1000


def export_all_articles(
    conn: sqlite3.Connection,
    output_path: str | Path,
) -> Path:
    """Export all articles to a single JSONL file.

    Uses streaming cursor with fetchmany() + single JOIN query (no N+1).

    Args:
        conn: SQLite connection.
        output_path: Destination file path.

    Returns:
        Path to the written JSONL file.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(".tmp")

    conn.row_factory = None

    # Single query: authors aggregated via GROUP_CONCAT (no N+1)
    cursor = conn.execute(
        """
        SELECT a.id, a.title, a.doi, a.publication_date,
               a.oai_identifier, a.abstract, a.keywords, a.language,
               a.journal_title, a.issn, a.publisher, a.volume, a.issue,
               a.firstpage, a.lastpage, a.pages, a.pdf_url,
               a.orcid, a.article_type, a.[references], a.is_oa,
               a.author_institutions,
               j.short_name,
               GROUP_CONCAT(au.name, '||') AS author_names
        FROM articles a
        JOIN journals j ON a.journal_id = j.id
        LEFT JOIN authors au ON au.article_id = a.id
        GROUP BY a.id
        ORDER BY j.short_name, a.id
        """
    )

    succeeded = 0
    failed = 0
    with open(tmp_path, "w", encoding="utf-8") as f:
        while True:
            batch = cursor.fetchmany(_FETCH_SIZE)
            if not batch:
                break
            for article in batch:
                try:
                    authors = [n for n in (article[23] or "").split("||") if n]
                    row = _build_row(article, authors)
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    succeeded += 1
                except Exception as exc:
                    failed += 1
                    logger.warning("Export skip article id={}: {}", article[0], exc)

    # Atomic rename: old file stays valid until rename succeeds
    tmp_path.rename(output_path)
    logger.info("Export: {} succeeded, {} failed", succeeded, failed)
    return output_path


def _build_row(article: tuple, authors: list[str]) -> dict:
    """Build a JSONL row dict from a raw cursor row + authors.

    Args:
        article: Tuple from SELECT query.
        authors: Pre-aggregated author name list.

    Returns:
        Dict ready for JSON serialization.
    """
    oai_id = article[4] or ""
    slug = article[22]
    article_number = oai_id.split("/")[-1] if "/" in oai_id else ""
    url = (
        f"https://dergipark.org.tr/tr/pub/{slug}/article/{article_number}" if article_number else ""
    )
    references = _json_loads(article[19])

    return {
        "slug": slug,
        "article_id": oai_id,
        "article_url": url,
        "title": article[1],
        "authors": authors,
        "journal_title": article[8] or "",
        "issn": article[9] or "",
        "publisher": article[10] or "",
        "volume": article[11] or "",
        "issue": article[12] or "",
        "firstpage": article[13] or "",
        "lastpage": article[14] or "",
        "pages": article[15] or "",
        "date": article[3],
        "language": article[7] or "",
        "doi": _normalize_doi(article[2]),
        "abstract": article[5] or "",
        "keywords": _json_loads(article[6]),
        "is_oa": bool(article[20]),
        "pdf_url": article[16] or None,
        "orcid": _json_loads(article[17]),
        "article_type": article[18] or "",
        "references": references,
        "references_count": len(references),
        "author_institutions": _json_loads(article[21]),
    }


# ---------------------------------------------------------------------------
# Parquet export (Phase 1): partitioned by journal slug and year.
#
# The query orders by (slug, year) so each partition arrives contiguously:
# only one partition buffer is ever held — streaming, not bulk. JSONL
# export above is kept for backward compatibility.
# ---------------------------------------------------------------------------

_PARQUET_SELECT = """
    SELECT a.id, a.title, a.doi, a.publication_date,
           a.oai_identifier, a.abstract, a.keywords, a.language,
           a.journal_title, a.issn, a.publisher, a.volume, a.issue,
           a.firstpage, a.lastpage, a.pages, a.pdf_url,
           a.orcid, a.article_type, a.[references], a.is_oa,
           a.author_institutions,
           j.short_name,
           GROUP_CONCAT(au.name, '||') AS author_names
    FROM articles a
    JOIN journals j ON a.journal_id = j.id
    LEFT JOIN authors au ON au.article_id = a.id
    GROUP BY a.id
    ORDER BY j.short_name, substr(a.publication_date, 1, 4), a.id
"""


def _partition_year(date: str | None) -> str:
    """Map a publication date to a partition label (YYYY or "unknown")."""
    if date and len(date) >= 4 and date[:4].isdigit():
        return date[:4]
    return "unknown"


def _partition_slug(slug: str | None) -> str:
    """Sanitize a journal slug for use as a directory name."""
    clean = re.sub(r"[^A-Za-z0-9_-]", "_", slug or "")
    return clean or "unknown"


# Explicit Parquet schema: every partition file carries identical dtypes
# even when a partition holds only nulls/empty lists (Polars would
# otherwise infer Null per file and break dataset-wide reads).
_PARQUET_SCHEMA = {
    "slug": pl.String,
    "article_id": pl.String,
    "article_url": pl.String,
    "title": pl.String,
    "authors": pl.List(pl.String),
    "journal_title": pl.String,
    "issn": pl.String,
    "publisher": pl.String,
    "volume": pl.String,
    "issue": pl.String,
    "firstpage": pl.String,
    "lastpage": pl.String,
    "pages": pl.String,
    "date": pl.String,
    "language": pl.String,
    "doi": pl.String,
    "abstract": pl.String,
    "keywords": pl.List(pl.String),
    "is_oa": pl.Boolean,
    "pdf_url": pl.String,
    "orcid": pl.List(pl.String),
    "article_type": pl.String,
    "references": pl.List(pl.String),
    "references_count": pl.Int64,
    "author_institutions": pl.List(pl.String),
}


def export_articles_parquet(
    conn: sqlite3.Connection,
    out_dir: str | Path,
) -> dict:
    """Export all articles to journal/year-partitioned Parquet.

    Layout: <out_dir>/<slug>/<year>/part-0001.parquet (zstd). Existing
    part files under out_dir are cleared first so reruns stay idempotent.
    Rows stream through fetchmany batches; one partition buffer max.

    Args:
        conn: SQLite connection.
        out_dir: Destination dataset directory.

    Returns:
        Dict with rows, files, partitions counts.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in sorted(out_dir.rglob("part-*.parquet")):
        stale.unlink()

    conn.row_factory = None
    cursor = conn.execute(_PARQUET_SELECT)

    rows = files = partitions = 0
    current_key: tuple | None = None
    buffer: list[dict] = []
    part_no = 0

    def _flush() -> None:
        nonlocal files, partitions, part_no, buffer
        if not buffer:
            return
        slug, year = current_key or ("unknown", "unknown")
        part_no += 1
        dest = out_dir / slug / year / f"part-{part_no:04d}.parquet"
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp")
        pl.DataFrame(buffer, schema=_PARQUET_SCHEMA).write_parquet(tmp, compression="zstd")
        tmp.rename(dest)
        files += 1
        partitions += 1
        buffer = []

    while True:
        batch = cursor.fetchmany(_FETCH_SIZE)
        if not batch:
            break
        for article in batch:
            try:
                authors = [n for n in (article[23] or "").split("||") if n]
                row = _build_row(article, authors)
                key = (_partition_slug(row["slug"]), _partition_year(row["date"]))
                if key != current_key:
                    _flush()
                    current_key = key
                    part_no = 0
                buffer.append(row)
                rows += 1
                if len(buffer) >= _FETCH_SIZE:
                    _flush()
            except Exception as exc:
                logger.warning("Parquet export skip article id={}: {}", article[0], exc)
    _flush()
    logger.info("Parquet export: {} rows in {} files ({} partitions)", rows, files, partitions)
    return {"rows": rows, "files": files, "partitions": partitions}
