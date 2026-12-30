"""Batch runner: PDFs -> page Parquet + paper_water_body links.

Reads downward (miner SQLite + local PDFs), writes its own layer
(silver/pages + paper_water_body). Usage:

    hydroindex-extract --db .../miner.sqlite --pdf-dir .../raw_pdfs \\
        --pages-dir .../silver/pages [--limit N] [--ocr-queue queue.jsonl]

Re-runs overwrite: existing paper_water_body rows for processed papers
are deleted first and stale batch files are cleared at start.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from hydroindex_core.filenames import pdf_filename
from hydroindex_core.kb import (
    ensure_measurements_schema,
    ensure_parse_quality_schema,
    seed_water_bodies,
)
from hydroindex_core.tr_fold import tr_fold
from loguru import logger

from hydroindex_extract.match import (
    build_variants,
    entries_with_aliases,
    find_mentions,
    is_linkable,
)
from hydroindex_extract.pages import PageExtractor, write_pages_parquet

# Articles per page-Parquet batch (bounded file count and memory).
_BATCH_ARTICLES = 20


def _db_entries(conn: sqlite3.Connection) -> list[dict]:
    """Read matcher entries from KB tables (seed rows first: priority).

    Aliases include the generated head + type-word forms so English
    titles ("Kayalıköy Reservoir") reach the Turkish-named entities;
    ambiguous same-type heads are skipped (see entries_with_aliases).

    Args:
        conn: Miner SQLite connection.

    Returns:
        Entry dicts with key, name_tr, aliases.
    """
    aliases: dict[int, list[str]] = {}
    for body_id, alias in conn.execute(
        "SELECT water_body_id, alias FROM water_body_aliases"
    ).fetchall():
        aliases.setdefault(body_id, []).append(alias)
    rows = [
        (body_id, name, body_type, aliases.get(body_id, []))
        for body_id, name, body_type in conn.execute(
            "SELECT id, name_tr, type FROM water_bodies ORDER BY id"
        ).fetchall()
    ]
    return entries_with_aliases(rows)


def _load_ocr_queue(path: str | Path | None) -> dict[str, set[int]]:
    """Load explicit OAI/page OCR overrides from a JSONL queue."""
    if path is None:
        return {}
    queue: dict[str, set[int]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        oai = str(row["oai"]).strip()
        page_no = int(row["page_no"])
        if oai and page_no > 0:
            queue.setdefault(oai, set()).add(page_no)
    return queue


def _quarantine_pdf(pdf: Path) -> None:
    """Move an unparseable PDF aside so later runs skip it, keeping evidence."""
    if not pdf.exists():
        return
    quarantine = pdf.parent / "invalid"
    quarantine.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    pdf.replace(quarantine / f"{pdf.name}.{stamp}")


def run_extraction(
    conn: sqlite3.Connection,
    pdf_dir: str | Path,
    pages_dir: str | Path,
    extractor: PageExtractor,
    *,
    limit: int = 0,
    ocr_queue: dict[str, set[int]] | None = None,
) -> dict:
    """Extract pages and link water bodies for articles with local PDFs.

    Gazetteer comes from the KB tables (hand seed, then OSM bulk rows:
    insertion order is the priority order).

    Args:
        conn: Miner SQLite connection (reads articles, writes links).
        pdf_dir: Directory of harvested PDFs.
        pages_dir: Destination for batch page-Parquet files.
        extractor: PageExtractor (injectable for tests).
        limit: Max articles (0 = unlimited).
        ocr_queue: Explicit OAI -> source page numbers for OCR override.

    Returns:
        Dict with articles, pages, links, failed counts.
    """
    pdf_dir, pages_dir = Path(pdf_dir), Path(pages_dir)
    pages_dir.mkdir(parents=True, exist_ok=True)
    seed_water_bodies(conn)
    ensure_measurements_schema(conn)
    ensure_parse_quality_schema(conn)
    variants = build_variants(_db_entries(conn))

    # Streaming cursor (fetchmany): unprocessed candidates only. Article
    # rows carry their own stage progress; a crash mid-run resumes at
    # the next article without redoing finished ones. Candidacy is
    # re-checked here: scope gates (18 Oct) can unselect an article whose
    # PDF was downloaded earlier, and a purged article must never be
    # re-extracted by accident.
    cursor = conn.execute(
        "SELECT a.id, a.oai_identifier FROM articles a "
        "WHERE a.oai_identifier IS NOT NULL AND a.oai_identifier != '' "
        "AND a.extracted_at IS NULL AND a.is_water_candidate = 1 ORDER BY a.id"
    )

    key_to_id = {
        f"wb:{body_id}": body_id
        for (body_id,) in conn.execute("SELECT id FROM water_bodies").fetchall()
    }
    sea_ids = {
        body_id
        for (body_id,) in conn.execute("SELECT id FROM water_bodies WHERE type = 'sea'").fetchall()
    }

    stats = {"articles": 0, "pages": 0, "links": 0, "measurements": 0, "failed": 0}
    batch_rows: list[dict] = []
    batch_start_aid: int | None = None

    def _flush() -> None:
        nonlocal batch_start_aid, batch_rows
        if not batch_rows or batch_start_aid is None:
            return
        # Batch named by its first article id: an interrupted run's file
        # is overwritten on retry (same ids); finished articles' files
        # keep distinct names and survive.
        write_pages_parquet(batch_rows, pages_dir / f"batch-{batch_start_aid:08d}.parquet")
        batch_rows = []
        batch_start_aid = None

    done = 0
    while True:
        batch = cursor.fetchmany(1000)
        if not batch:
            break
        for article_id, oai_id in batch:
            if limit > 0 and done >= limit:
                break
            done += 1
            pdf = pdf_dir / pdf_filename(oai_id)
            if not pdf.exists():
                # No PDF means this stage cannot produce evidence. Drop
                # stale page-level rows left by an earlier run; metadata
                # links are independent and stay.
                conn.execute(
                    "DELETE FROM paper_water_body WHERE paper_id = ? AND page_no IS NOT NULL",
                    (article_id,),
                )
                conn.execute("DELETE FROM measurements WHERE paper_id = ?", (article_id,))
                continue
            try:
                ocr_pages = (ocr_queue or {}).get(oai_id)
                if ocr_pages:
                    pages = extractor.extract(pdf, oai_id, ocr_pages=ocr_pages)
                else:
                    pages = extractor.extract(pdf, oai_id)
            except Exception as exc:
                logger.warning("Extract failed {}: {}", oai_id, exc)
                _quarantine_pdf(pdf)
                stats["failed"] += 1
                continue
            if batch_start_aid is None:
                batch_start_aid = article_id
            stats["articles"] += 1
            stats["pages"] += len(pages)
            batch_rows.extend(pages)
            links: list[tuple] = []
            for page in pages:
                mentions = find_mentions(page["text"], variants)
                # Fold the (long) page text only when a sea match needs
                # the context window.
                folded = (
                    tr_fold(page["text"])
                    if any(key_to_id[m["body_key"]] in sea_ids for m in mentions)
                    else ""
                )
                for m in mentions:
                    if not is_linkable(
                        m, folded=folded, is_sea=key_to_id[m["body_key"]] in sea_ids
                    ):
                        continue
                    links.append(
                        (
                            article_id,
                            key_to_id[m["body_key"]],
                            m["mention_text"],
                            page["page_no"],
                            m["char_start"],
                            m["char_end"],
                            m["confidence"],
                            m["method"],
                        )
                    )
            # Only page-level evidence belongs to this stage. Metadata
            # links (page_no IS NULL) come from meta_link.py and must
            # survive a re-extraction of the same article.
            conn.execute(
                "DELETE FROM paper_water_body WHERE paper_id = ? AND page_no IS NOT NULL",
                (article_id,),
            )
            if links:
                conn.executemany(
                    "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text, "
                    "page_no, char_start, char_end, confidence, extraction_method) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    links,
                )
                stats["links"] += len(links)
            stats["measurements"] += _store_measurements(conn, article_id, pages)
            conn.execute(
                "UPDATE articles SET parsed_at = datetime('now'),"
                " extracted_at = datetime('now') WHERE id = ?",
                (article_id,),
            )
            if stats["articles"] % _BATCH_ARTICLES == 0:
                _flush()
                conn.commit()
        if limit > 0 and done >= limit:
            break
    _flush()
    conn.commit()
    return stats


def _quarantine_tuple(
    article_id: int,
    body_id: int | None,
    row: dict,
    artifact_id: str | None,
) -> tuple:
    """Build one evidence-preserving quarantine row for insertion."""
    row = dict(row)
    if artifact_id:
        row["quote_origin"] = "ocr"
        row["text_artifact_id"] = artifact_id
        row["block_id"] = artifact_id
    else:
        row["quote_origin"] = "native_text_layer"
    return (
        article_id,
        body_id,
        row["property_key"],
        row["value"],
        row["unit_raw"],
        row["unit_si"],
        row["value_si"],
        row["time_start"],
        row["time_end"],
        row["time_precision"],
        row["page_no"],
        row["quote_span"],
        row["extraction_method"],
        row.get("measurement_kind", "observation"),
        row.get("block_id"),
        row["quote_origin"],
        row.get("text_artifact_id"),
        json.dumps(row["quality_issues"], ensure_ascii=False),
        row["classifier_version"],
    )


def _store_measurements(conn: sqlite3.Connection, article_id: int, pages: list[dict]) -> int:
    """Extract pattern measurements from pages and store them.

    Water-body attribution: bodies linked on the SAME page; exactly one
    → attached, zero or several → NULL (unattributed, kept with
    evidence). Time stays NULL (unknown, never guessed). A row links to a
    depth measurement only when the same page/table context yields exactly
    one candidate; ambiguous rows keep ``depth_measurement_id`` NULL.

    Args:
        conn: Miner SQLite connection.
        article_id: Article row ID.
        pages: Page row dicts with text and page_no.

    Returns:
        Stored measurement count.
    """
    import json

    from hydroindex_core.depth_link import link_depth_measurements
    from hydroindex_normalize.quality import CLASSIFIER_VERSION, measurement_evidence_issues

    from hydroindex_extract.measure import OCR_METHOD, extract_measurements

    conn.execute("DELETE FROM measurements WHERE paper_id = ?", (article_id,))
    conn.execute("DELETE FROM measurement_quarantine WHERE paper_id = ?", (article_id,))
    conn.execute("DELETE FROM parse_quality WHERE paper_id = ?", (article_id,))
    page_bodies: dict[int, list] = {}
    for page_no, body_id in conn.execute(
        "SELECT page_no, water_body_id FROM paper_water_body WHERE paper_id = ?",
        (article_id,),
    ).fetchall():
        page_bodies.setdefault(page_no, []).append(body_id)
    rows: list[tuple] = []
    quarantine_rows: list[tuple] = []
    quality: list[tuple] = []
    for page in pages:
        page_no = page["page_no"]
        quality.append(
            (
                article_id,
                page_no,
                page.get("page_label") or "",
                1 if page.get("low_text") else 0,
                page.get("page_error") or "",
                page.get("block_count") or 0,
                page.get("char_count") or 0,
            )
        )
        if page.get("page_error"):
            # A partially parsed page must not produce phantom quotes.
            logger.warning(
                "Skipping measurements on page {} of {}: {}",
                page_no,
                article_id,
                page["page_error"],
            )
            continue
        blocks = json.loads(page.get("blocks") or "[]")
        bodies = set(page_bodies.get(page_no, []))
        body_id = next(iter(bodies)) if len(bodies) == 1 else None
        ocr_text = page.get("ocr_text")
        rejected: list[dict] = []
        if ocr_text:
            measurements = extract_measurements(
                ocr_text,
                page_no,
                None,
                source_method=OCR_METHOD,
                quarantine=rejected,
            )
            metadata = json.loads(page.get("ocr_metadata") or "{}")
            artifact_id = metadata.get("artifact_id")
        else:
            measurements = extract_measurements(page["text"], page_no, blocks, quarantine=rejected)
            artifact_id = None
        for m in rejected:
            quarantine_rows.append(_quarantine_tuple(article_id, body_id, m, artifact_id))
        for m in measurements:
            evidence_issues = measurement_evidence_issues({**m, "paper_id": article_id})
            if evidence_issues:
                logger.warning(
                    "Quarantining measurement without evidence on page {} of {}: {}",
                    page_no,
                    article_id,
                    ", ".join(evidence_issues),
                )
                rejected_row = {
                    **m,
                    "quality_issues": list(evidence_issues),
                    "classifier_version": CLASSIFIER_VERSION,
                }
                quarantine_rows.append(
                    _quarantine_tuple(article_id, body_id, rejected_row, artifact_id)
                )
                continue
            if artifact_id:
                m["quote_origin"] = "ocr"
                m["text_artifact_id"] = artifact_id
                m["block_id"] = artifact_id
            else:
                m["quote_origin"] = "native_text_layer"
            rows.append(
                (
                    article_id,
                    body_id,
                    m["property_key"],
                    m["value"],
                    m["unit_raw"],
                    m["unit_si"],
                    m["value_si"],
                    m["uncertainty"],
                    None,
                    m["time_start"],
                    m["time_end"],
                    m["time_precision"],
                    m["page_no"],
                    m["table_ref"],
                    m["figure_ref"],
                    m["quote_span"],
                    m["extraction_method"],
                    m["confidence"],
                    m["extractor_version"],
                    m.get("block_id"),
                    m.get("measurement_kind", "observation"),
                    m.get("standard_body"),
                    m.get("lower_bound"),
                    m.get("upper_bound"),
                    m.get("source_x"),
                    m.get("column_key"),
                    m.get("quote_origin", "native_text_layer"),
                    m.get("text_artifact_id"),
                    m.get("unit_evidence_quote"),
                    m.get("normalization_rule"),
                )
            )
    if rows:
        conn.executemany(
            "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
            " unit_raw, unit_si, value_si, uncertainty, depth_m, time_start, time_end,"
            " time_precision, page_no, table_ref, figure_ref, quote_span,"
            " extraction_method, confidence, extractor_version, block_id,"
            " measurement_kind, standard_body, lower_bound, upper_bound, source_x, column_key,"
            " quote_origin, text_artifact_id, unit_evidence_quote, normalization_rule)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
    if quarantine_rows:
        conn.executemany(
            "INSERT INTO measurement_quarantine (paper_id, water_body_id, property_key,"
            " value, unit_raw, unit_si, value_si, time_start, time_end, time_precision,"
            " page_no, quote_span, extraction_method, measurement_kind, block_id,"
            " quote_origin, text_artifact_id, quality_issues, classifier_version)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            quarantine_rows,
        )
    if quality:
        conn.executemany(
            "INSERT INTO parse_quality (paper_id, page_no, page_label, low_text,"
            " page_error, block_count, char_count)"
            " VALUES (?,?,?,?,?,?,?)",
            quality,
        )
    # Let each observation point at its depth row only when this paper's
    # page/table context leaves exactly one valid candidate. Ambiguity stays
    # NULL; depth_m is never used as a fallback.
    link_depth_measurements(conn, paper_id=article_id)
    return len(rows)


def main(argv: list[str] | None = None) -> None:
    """CLI entry point (see module docstring)."""
    parser = argparse.ArgumentParser(description="HydroIndex page extraction")
    parser.add_argument("--db", required=True, help="Miner SQLite path")
    parser.add_argument("--pdf-dir", required=True, help="Harvested PDF directory")
    parser.add_argument("--pages-dir", required=True, help="Page-Parquet output directory")
    parser.add_argument("--limit", type=int, default=0, help="Max articles (0=unlimited)")
    parser.add_argument(
        "--meta-links",
        action="store_true",
        help="Only write metadata-level body links (no PDFs, no pages).",
    )
    parser.add_argument(
        "--ocr-queue",
        help="JSONL file of explicit OAI/page OCR overrides (no corpus-wide OCR).",
    )
    args = parser.parse_args(argv)

    conn = sqlite3.connect(args.db)
    conn.execute("PRAGMA foreign_keys = ON")
    if args.meta_links:
        from hydroindex_core.kb import seed_water_bodies

        from hydroindex_extract.meta_link import link_metadata

        seed_water_bodies(conn)
        stats = link_metadata(conn)
        conn.close()
        logger.info("Metadata linking done: {}", stats)
        return
    with PageExtractor() as extractor:
        stats = run_extraction(
            conn,
            args.pdf_dir,
            args.pages_dir,
            extractor,
            limit=args.limit,
            ocr_queue=_load_ocr_queue(args.ocr_queue),
        )
    conn.close()
    logger.info("Extraction done: {}", stats)


if __name__ == "__main__":
    main()
