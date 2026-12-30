"""SQLite persistence layer for journals, articles, authors, and citations."""

import hashlib
import json
import sqlite3
from pathlib import Path

from src.tr_fold import tr_fold
from src.utils import PDF_BASE_URL


def _json_dumps(obj: list) -> str:
    """Serialize a list to JSON string for storage."""
    return json.dumps(obj, ensure_ascii=False)


_fold = tr_fold


_FTS_SUPPORTED: bool | None = None


def _fts_supported() -> bool:
    """True when this SQLite build has FTS5 with the trigram tokenizer."""
    global _FTS_SUPPORTED
    if _FTS_SUPPORTED is None:
        try:
            probe = sqlite3.connect(":memory:")
            probe.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='trigram')")
            probe.close()
            _FTS_SUPPORTED = True
        except sqlite3.OperationalError:
            _FTS_SUPPORTED = False
    return _FTS_SUPPORTED


_FTS_COLUMNS = (
    "rowid, title, abstract, keywords, jtitle, jname, atype, publisher, "
    "doi, issn, volume, issue, pages, oai, refs, authors"
)

_FTS_SELECT = """
    SELECT a.id, a.title, a.abstract, a.keywords,
           a.journal_title, j.name, a.article_type,
           a.publisher, a.doi, a.issn, a.volume, a.issue,
           a.pages, a.oai_identifier, a.[references],
           (SELECT GROUP_CONCAT(au.name, ' ')
            FROM authors au WHERE au.article_id = a.id)
    FROM articles a LEFT JOIN journals j ON j.id = a.journal_id
"""


def _init_fts(conn: sqlite3.Connection) -> None:
    """Create the FTS5 index and backfill it from existing articles.

    Runs on every init_db. Rebuilds the index only when the article
    count differs from the indexed count (new DB, or schema upgrade).
    """
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS articles_fts USING fts5("
        "title, abstract, keywords, jtitle, jname, atype, publisher, "
        "doi, issn, volume, issue, pages, oai, refs, authors, "
        "tokenize='trigram')"
    )
    articles = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    indexed = conn.execute("SELECT COUNT(*) FROM articles_fts").fetchone()[0]
    if indexed == articles:
        return
    conn.execute("DELETE FROM articles_fts")
    cursor = conn.execute(_FTS_SELECT)
    while batch := cursor.fetchmany(1000):
        conn.executemany(
            f"INSERT INTO articles_fts ({_FTS_COLUMNS}) VALUES ({', '.join('?' * 16)})",
            [(r[0], *[_fold(v) for v in r[1:]]) for r in batch],
        )


def fts_sync(conn: sqlite3.Connection, article_id: int) -> None:
    """Reindex one article row (and its authors) into articles_fts.

    Call after any INSERT/UPDATE on articles or authors. Standalone FTS
    table (no triggers): the application keeps it in sync explicitly.
    """
    if not _fts_supported():
        return
    row = conn.execute(f"{_FTS_SELECT} WHERE a.id = ?", (article_id,)).fetchone()
    if row is None:
        return
    conn.execute("DELETE FROM articles_fts WHERE rowid = ?", (article_id,))
    conn.execute(
        f"INSERT INTO articles_fts ({_FTS_COLUMNS}) VALUES ({', '.join('?' * 16)})",
        (row[0], *[_fold(v) for v in row[1:]]),
    )


def init_db(path: str | Path) -> sqlite3.Connection:
    """Initialize the database schema and return a connection.

    Creates tables with IF NOT EXISTS. Runs migrations for missing columns.
    Enables foreign key constraints (PRAGMA foreign_keys = ON).

    Schema:
        journals: id, short_name (UNIQUE), name, article_count,
                  topic_score, is_water_journal, created_at
        articles: id, journal_id (FK), title, doi, publication_date,
                  oai_identifier, abstract, keywords, language,
                  enriched_at, content_hash, is_water_candidate,
                  relevance_score, created_at
        water_bodies: id, name_tr, name_en, type, basin, lat, lon,
                      area_km2, altitude_m, source_id (UNIQUE name_tr+type)
        water_body_aliases: id, water_body_id (FK), alias, alias_type,
                      lang, first_seen_year (UNIQUE body+alias)
        paper_water_body: id, paper_id (FK), water_body_id (FK),
                      mention_text, page_no, char_start, char_end,
                      confidence, extraction_method
        authors: id, article_id (FK), name, created_at
        citations: id, citing_article_id (FK), cited_article_id (FK),
                   cited_openalex_id, cited_doi, cited_title, created_at
        harvest_cursors: journal_id (PK, FK), last_token, last_datestamp,
                         last_run_at, status (ok|token_expired|failed)

    Args:
        path: Path to the SQLite database file.

    Returns:
        Open sqlite3.Connection with foreign keys enabled.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(path)
    conn.create_function("tr_fold", 1, tr_fold, deterministic=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS journals (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            short_name   TEXT UNIQUE NOT NULL,
            name         TEXT,
            article_count INTEGER DEFAULT 0,
            created_at   TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS articles (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            journal_id     INTEGER NOT NULL,
            title          TEXT,
            doi            TEXT,
            publication_date TEXT,
            oai_identifier TEXT,
            abstract       TEXT,
            keywords       TEXT,
            language       TEXT,
            journal_title  TEXT,
            issn           TEXT,
            publisher      TEXT,
            volume         TEXT,
            issue          TEXT,
            firstpage      TEXT,
            lastpage       TEXT,
            pages          TEXT,
            pdf_url        TEXT,
            orcid          TEXT,
            article_type   TEXT,
            [references]   TEXT,
            author_institutions TEXT,
            metadata       TEXT,
            is_oa          INTEGER,
            enriched_at    TEXT,
            content_hash   TEXT,
            created_at     TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (journal_id) REFERENCES journals(id)
        );

        CREATE TABLE IF NOT EXISTS authors (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id INTEGER NOT NULL,
            name        TEXT NOT NULL,
            name_fold   TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (article_id) REFERENCES articles(id)
        );
        """
    )

    # Old databases may be missing columns; add them if needed
    _MIGRATE_COLUMNS = [
        ("oai_identifier", "TEXT"),
        ("enriched_at", "TEXT"),
        ("content_hash", "TEXT"),
        ("abstract", "TEXT"),
        ("keywords", "TEXT"),
        ("language", "TEXT"),
        ("journal_title", "TEXT"),
        ("issn", "TEXT"),
        ("publisher", "TEXT"),
        ("volume", "TEXT"),
        ("issue", "TEXT"),
        ("firstpage", "TEXT"),
        ("lastpage", "TEXT"),
        ("pages", "TEXT"),
        ("pdf_url", "TEXT"),
        ("orcid", "TEXT"),
        ("article_type", "TEXT"),
        ("[references]", "TEXT"),
        ("author_institutions", "TEXT"),
        ("metadata", "TEXT"),
        ("is_oa", "INTEGER"),
    ]
    cols = {row[1] for row in conn.execute("PRAGMA table_info(articles)").fetchall()}
    for col_name, col_type in _MIGRATE_COLUMNS:
        # [references] is stored as "references" in PRAGMA output
        lookup = col_name.strip("[]")
        if lookup not in cols:
            conn.execute(f"ALTER TABLE articles ADD COLUMN {col_name} {col_type}")
    if "is_water_candidate" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN is_water_candidate INTEGER")
    if "relevance_score" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN relevance_score REAL")
    # Per-article pipeline progress (journal cursor covers harvest;
    # these columns cover the stages after it — resumable at article
    # granularity, no whole-run redo).
    if "pdf_fetched_at" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN pdf_fetched_at TEXT")
    if "parsed_at" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN parsed_at TEXT")
    if "extracted_at" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN extracted_at TEXT")
    # Selection evidence: every article records why it was accepted
    # ("lexicon:taskin,alg", "name:Sakarya Nehri", "prior:strong")
    # or rejected ("reject:geo", "reject:conflict") — a selection that
    # cannot explain itself is a bug (evidence rule).
    if "selection_reason" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN selection_reason TEXT")
    # Relation classification (user taxonomy, 18 Oct): which axis
    # connects the article to water — ekoloji / afet / beşeri — plus a
    # normalized 0-1 water relevance for ranking and display.
    if "relation_categories" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN relation_categories TEXT")
    if "water_relevance" not in cols:
        conn.execute("ALTER TABLE articles ADD COLUMN water_relevance REAL")

    # Stored folded author names: author search must work for any reader
    # of the DB, including tools that do not register the tr_fold UDF.
    author_cols = {row[1] for row in conn.execute("PRAGMA table_info(authors)").fetchall()}
    if "name_fold" not in author_cols:
        conn.execute("ALTER TABLE authors ADD COLUMN name_fold TEXT")
        conn.execute("UPDATE authors SET name_fold = tr_fold(name)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_authors_name_fold ON authors(name_fold)")

    # Phase 1: topic scoring columns on journals (default NULL = unscored).
    journal_cols = {row[1] for row in conn.execute("PRAGMA table_info(journals)").fetchall()}
    if "article_count" not in journal_cols:
        conn.execute("ALTER TABLE journals ADD COLUMN article_count INTEGER DEFAULT 0")
    if "topic_score" not in journal_cols:
        conn.execute("ALTER TABLE journals ADD COLUMN topic_score REAL")
    if "is_water_journal" not in journal_cols:
        conn.execute("ALTER TABLE journals ADD COLUMN is_water_journal INTEGER")

    # Phase 1: per-journal harvest progress cursor (DB counterpart of
    # checkpoint.json resume_tokens; survives checkpoint rotation).
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS harvest_cursors (
            journal_id     INTEGER PRIMARY KEY REFERENCES journals(id),
            last_token     TEXT,
            last_datestamp TEXT,
            last_run_at    TEXT DEFAULT (datetime('now')),
            status         TEXT DEFAULT 'ok'
        )
        """
    )

    # Phase 2: knowledge-base tables (single SQLite file principle:
    # operational miner tables and KB tables share this database;
    # schema owned by hydroindex_core.kb).
    from hydroindex_core.kb import (
        ensure_kb_schema,
        ensure_measurements_schema,
        ensure_parse_quality_schema,
        ensure_taxonomy_schema,
    )

    ensure_kb_schema(conn)
    ensure_measurements_schema(conn)
    ensure_parse_quality_schema(conn)
    ensure_taxonomy_schema(conn)

    # Old crawls stored relative citation_pdf_url values (e.g.
    # "/tr/download/article-file/123"); absolutize them in place.
    conn.execute(
        "UPDATE articles SET pdf_url = ? || pdf_url "
        "WHERE pdf_url IS NOT NULL AND pdf_url LIKE '/%'",
        (PDF_BASE_URL,),
    )

    # Performance indexes
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_oai ON articles(oai_identifier)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_enriched ON articles(enriched_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_doi ON articles(doi)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_hash ON articles(content_hash)")
    # Dashboard aggregates must not scan the wide 7 GB articles table.
    # Small partial indexes answer the count predicates directly.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_oa ON articles(is_oa) WHERE is_oa = 1")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_articles_pdf_nonnull ON articles(1)"
        " WHERE pdf_url IS NOT NULL AND pdf_url != ''"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_articles_doi_nonnull ON articles(1)"
        " WHERE doi IS NOT NULL AND doi != ''"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_date ON articles(publication_date)")
    # The web panel aggregates author names per article in every list row;
    # without this index that correlated subquery scans the whole authors
    # table once per search candidate (seconds at full-corpus scale).
    conn.execute("CREATE INDEX IF NOT EXISTS idx_authors_article ON authors(article_id)")
    # Per-journal scans (journal audit after each harvest, journal-topic
    # sampling, incremental known-set): without this every call is a full
    # articles scan — at catalog scale that turned a 2,589-journal pass
    # into tens of TB of reads (found 28 Oct 2026 on the full sweep).
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_articles_journal ON articles(journal_id, publication_date)"
    )
    # Candidate scans (metadata linking, PDF cursor, coverage reports):
    # "WHERE is_water_candidate = 1" is a tiny slice of the catalog and
    # every consumer streams it; without the index each run re-reads the
    # whole articles table.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_articles_candidate ON articles(is_water_candidate)"
    )

    # Full-text index (FTS5 + trigram) for fast article search
    if _fts_supported():
        _init_fts(conn)

    conn.commit()
    return conn


def _resolve_journal(conn: sqlite3.Connection, short_name: str, name: str = "") -> int:
    """Resolve a journal short_name to its ID, inserting if needed.

    If the journal exists but has an empty name and a new name is provided,
    updates the name.

    Args:
        conn: SQLite connection.
        short_name: Journal short name (slug).
        name: Journal display name.

    Returns:
        The journal's row ID.
    """
    return resolve_journal(conn, short_name, name)


def resolve_journal(conn: sqlite3.Connection, short_name: str, name: str = "") -> int:
    """Resolve a journal short_name to its ID, inserting if needed.

    Public alias of the journal resolver for cross-module use (e.g. the
    incremental harvester). Empty existing names are filled when provided.

    Args:
        conn: SQLite connection.
        short_name: Journal short name (slug).
        name: Journal display name.

    Returns:
        The journal's row ID.
    """
    short_name = short_name or "__unknown__"
    row = conn.execute(
        "SELECT id, name FROM journals WHERE short_name = ?", (short_name,)
    ).fetchone()
    if row:
        journal_id = row[0]
        existing_name = row[1] or ""
        if not existing_name and name:
            conn.execute("UPDATE journals SET name = ? WHERE id = ?", (name, journal_id))
        return journal_id
    cur = conn.execute(
        "INSERT INTO journals (short_name, name) VALUES (?, ?)",
        (short_name, name),
    )
    return cur.lastrowid


def update_journal_article_count(conn: sqlite3.Connection, short_name: str, count: int) -> None:
    """Update the article count for a journal.

    Args:
        conn: SQLite connection.
        short_name: Journal short name (slug).
        count: Number of articles found in this journal.
    """
    conn.execute(
        "UPDATE journals SET article_count = ? WHERE short_name = ?",
        (count, short_name),
    )


def insert_journals(conn: sqlite3.Connection, journals: list[dict]) -> None:
    """Bulk insert or update journals in the database.

    Existing journals are skipped. Empty names are filled if provided.

    Args:
        conn: SQLite connection.
        journals: List of dicts with 'short_name' and 'name' keys.
    """
    for j in journals:
        _resolve_journal(conn, j.get("short_name", ""), j.get("name", ""))
    conn.commit()


def _make_content_hash(title: str, journal_id: int, publication_date: str) -> str:
    """Generate a content hash for deduplication when DOI/OAI ID are absent.

    Args:
        title: Article title.
        journal_id: Journal row ID.
        publication_date: Publication date string.

    Returns:
        MD5 hex digest of the combined fields.
    """
    raw = f"{title}|{journal_id}|{publication_date}"
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def insert_article(conn: sqlite3.Connection, article: dict) -> int:
    """Insert or update an article in the articles table.

    UPSERT priority: oai_identifier > doi > content_hash > new row.
    Authors are written to the authors table (old rows deleted on update).

    Args:
        conn: SQLite connection.
        article: Dict with keys: title, doi, authors, publication_date,
                 journal_shortname, oai_identifier, journal_name,
                 abstract, keywords, language, and all HTML-scraped fields.

    Returns:
        The article's row ID.
    """
    journal_id = _resolve_journal(
        conn, article.get("journal_shortname") or "", article.get("journal_name") or ""
    )
    title = article.get("title") or ""
    doi = article.get("doi") or ""
    publication_date = article.get("publication_date") or ""
    oai_identifier = article.get("oai_identifier") or ""
    authors = article.get("authors") or []
    abstract = article.get("abstract") or ""
    keywords = article.get("keywords") or []
    language = article.get("language") or ""

    article_id = None

    # 1. Find by oai_identifier
    if oai_identifier:
        existing = conn.execute(
            "SELECT id FROM articles WHERE oai_identifier = ?", (oai_identifier,)
        ).fetchone()
        if existing:
            article_id = existing[0]
            conn.execute(
                """
                UPDATE articles
                SET journal_id=?, title=?, doi=?, publication_date=?,
                    oai_identifier=?, abstract=?, keywords=?, language=?
                WHERE id=?
                """,
                (
                    journal_id,
                    title,
                    doi,
                    publication_date,
                    oai_identifier,
                    abstract,
                    _json_dumps(keywords),
                    language,
                    article_id,
                ),
            )

    # 2. Find by DOI
    if article_id is None and doi:
        existing = conn.execute("SELECT id FROM articles WHERE doi = ?", (doi,)).fetchone()
        if existing:
            article_id = existing[0]
            conn.execute(
                """
                UPDATE articles
                SET journal_id=?, title=?, publication_date=?, oai_identifier=?,
                    abstract=?, keywords=?, language=?
                WHERE id=?
                """,
                (
                    journal_id,
                    title,
                    publication_date,
                    oai_identifier,
                    abstract,
                    _json_dumps(keywords),
                    language,
                    article_id,
                ),
            )

    # 3. Find by content hash (when no DOI or OAI ID)
    if article_id is None and not oai_identifier and not doi and title:
        content_hash = _make_content_hash(title, journal_id, publication_date)
        existing = conn.execute(
            "SELECT id FROM articles WHERE content_hash = ?", (content_hash,)
        ).fetchone()
        if existing:
            article_id = existing[0]

    # 4. Insert new row
    if article_id is None:
        content_hash = None
        if not oai_identifier and not doi and title:
            content_hash = _make_content_hash(title, journal_id, publication_date)
        cur = conn.execute(
            """
            INSERT INTO articles (journal_id, title, doi, publication_date, oai_identifier,
                                  content_hash, abstract, keywords, language)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                journal_id,
                title,
                doi,
                publication_date,
                oai_identifier,
                content_hash,
                abstract,
                _json_dumps(keywords),
                language,
            ),
        )
        article_id = cur.lastrowid

    _write_authors(conn, article_id, authors)
    fts_sync(conn, article_id)
    return article_id


def _write_authors(conn: sqlite3.Connection, article_id: int, authors: list) -> None:
    """Replace all authors for an article (delete-then-insert).

    Args:
        conn: SQLite connection.
        article_id: Article row ID.
        authors: List of author name strings.
    """
    conn.execute("DELETE FROM authors WHERE article_id = ?", (article_id,))
    for name in authors:
        name = (name or "").strip()
        if not name:
            continue
        conn.execute(
            "INSERT INTO authors (article_id, name, name_fold) VALUES (?, ?, ?)",
            (article_id, name, tr_fold(name)),
        )


_CURSOR_STATUSES = ("ok", "partial", "token_expired", "failed")


def get_cursor(conn: sqlite3.Connection, journal_id: int) -> dict | None:
    """Fetch the harvest cursor for a journal.

    Args:
        conn: SQLite connection.
        journal_id: Journal row ID.

    Returns:
        Dict with last_token, last_datestamp, last_run_at, status;
        None when the journal was never harvested.
    """
    row = conn.execute(
        "SELECT last_token, last_datestamp, last_run_at, status "
        "FROM harvest_cursors WHERE journal_id = ?",
        (journal_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "last_token": row[0],
        "last_datestamp": row[1],
        "last_run_at": row[2],
        "status": row[3],
    }


def set_cursor(
    conn: sqlite3.Connection,
    journal_id: int,
    *,
    last_token: str | None,
    last_datestamp: str | None = None,
    status: str = "ok",
) -> None:
    """Upsert the harvest cursor for a journal.

    Args:
        conn: SQLite connection.
        journal_id: Journal row ID.
        last_token: OAI-PMH resumption token (None when fully harvested).
        last_datestamp: Newest OAI datestamp seen this run.
        status: One of ok|partial|token_expired|failed.

    Raises:
        ValueError: On unknown status.
    """
    if status not in _CURSOR_STATUSES:
        raise ValueError(f"unknown cursor status: {status!r}")
    conn.execute(
        """
        INSERT INTO harvest_cursors (journal_id, last_token, last_datestamp,
                                     last_run_at, status)
        VALUES (?, ?, ?, datetime('now'), ?)
        ON CONFLICT(journal_id) DO UPDATE SET
            last_token = excluded.last_token,
            last_datestamp = excluded.last_datestamp,
            last_run_at = excluded.last_run_at,
            status = excluded.status
        """,
        (journal_id, last_token, last_datestamp, status),
    )


def set_topic_score(
    conn: sqlite3.Connection,
    journal_id: int,
    score: float,
    is_water: bool,
) -> None:
    """Store a journal's topic score and water-journal flag.

    Args:
        conn: SQLite connection.
        journal_id: Journal row ID.
        score: Topic score (higher = more water-related).
        is_water: Whether the score passes the selection threshold.
    """
    conn.execute(
        "UPDATE journals SET topic_score = ?, is_water_journal = ? WHERE id = ?",
        (score, 1 if is_water else 0, journal_id),
    )


def water_journals(conn: sqlite3.Connection) -> list[dict]:
    """Journals selected for PDF download (is_water_journal = 1).

    Args:
        conn: SQLite connection.

    Returns:
        List of dicts with id, short_name, name, topic_score.
    """
    return [
        {"id": r[0], "short_name": r[1], "name": r[2], "topic_score": r[3]}
        for r in conn.execute(
            "SELECT id, short_name, name, topic_score FROM journals "
            "WHERE is_water_journal = 1 ORDER BY topic_score DESC"
        ).fetchall()
    ]


def pdf_wanted(conn: sqlite3.Connection, oai_id: str) -> bool:
    """True when an article's PDF should be downloaded.

    Selection is article-level: the persisted `is_water_candidate` flag
    alone decides. The journal flag stays a scoring prior, never a
    selector (supporting a whole journal wholesale was the wrong unit —
    the product is per-article water linkage).

    Args:
        conn: SQLite connection.
        oai_id: OAI identifier of the article.

    Returns:
        True when the article is selected.
    """
    row = conn.execute(
        "SELECT is_water_candidate FROM articles WHERE oai_identifier = ?",
        (oai_id,),
    ).fetchone()
    return bool(row and row[0] == 1)
