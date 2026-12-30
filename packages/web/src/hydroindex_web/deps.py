"""Shared read-only dependencies and page template for the web panel."""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from fastapi import HTTPException
from fastapi.responses import HTMLResponse
from hydroindex_core.filenames import pdf_filename
from hydroindex_core.tr_fold import tr_fold
from hydroindex_normalize.quality import PROPERTY_UNITS
from jinja2 import Template

# Cache-bust token for the map scripts: static assets are edge-cached for
# hours, so a basemap change must ship under a new ?v= value (see #38).
MAP_ASSET_VERSION = "esri1"

# Page/row caps (bounded responses, never the full table).
MAX_LIST_ROWS = 200
DETAIL_MEASURE_LIMIT = 200
MARKER_LIMIT = 5000
API_MAX_LIMIT = 1000
MAX_ARTICLE_LINK_IDS = 100
_SAFE_PATH_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x20\x7f\\]")

# Closed water-type vocabulary (spec data language).
WATER_TYPES = ("lake", "river", "sea", "reservoir", "wetland")

# Curated/distilled habitat artifacts that feed the habitat scene API. Their
# size and mtime participate in the snapshot descriptor.
_HABITAT_ARTIFACT_NAMES = (
    "taxon-mentions.parquet",
    "features.jsonl",
    "traits.jsonl",
    "occurrences.jsonl",
)

# Canonical measurement columns; old DBs lack the later evidence/quality fields.
_MEASUREMENT_COLUMNS = (
    "id",
    "paper_id",
    "water_body_id",
    "property_key",
    "value",
    "unit_raw",
    "unit_si",
    "value_si",
    "uncertainty",
    "depth_m",
    "depth_measurement_id",
    "time_start",
    "time_end",
    "time_precision",
    "page_no",
    "table_ref",
    "figure_ref",
    "quote_span",
    "extraction_method",
    "confidence",
    "extractor_version",
    "measurement_kind",
    "standard_body",
    "lower_bound",
    "upper_bound",
    "source_x",
    "column_key",
    "quote_origin",
    "text_artifact_id",
    "unit_evidence_quote",
    "normalization_rule",
    "block_id",
)


def _create_measurement_view(conn: sqlite3.Connection) -> None:
    """Add a temp view with canonical columns to a legacy read-only DB."""
    existing = {row[1] for row in conn.execute("PRAGMA main.table_info(measurements)")}
    expressions = []
    for column in _MEASUREMENT_COLUMNS:
        if column in existing:
            expressions.append(column)
        elif column == "measurement_kind":
            expressions.append("'observation' AS measurement_kind")
        else:
            expressions.append(f"NULL AS {column}")
    conn.execute("DROP VIEW IF EXISTS temp.measurements")
    conn.execute(
        f"CREATE TEMP VIEW measurements AS SELECT {', '.join(expressions)} FROM main.measurements"
    )


def _db_path() -> Path:
    """Resolve the SQLite file (env override or repo default).

    Returns:
        Path to the operational database file.
    """
    env = os.environ.get("HYDROINDEX_DB")
    if env:
        return Path(env)
    root = Path(__file__).resolve().parents[4]
    return root / "data" / "HydroIndex.sqlite"


def _gold_dir() -> Path:
    """Resolve the gold artifacts directory (env override or repo default).

    ``HYDROINDEX_GOLD`` is the canonical name (Stage 2 #29);
    ``HYDROINDEX_GOLD_DIR`` is kept as a legacy alias. With neither set the
    historical lake-page default is preserved exactly.
    """
    configured = os.environ.get("HYDROINDEX_GOLD") or os.environ.get("HYDROINDEX_GOLD_DIR")
    if configured:
        return Path(configured)
    root = Path(__file__).resolve().parents[4]
    return root / "data" / "gold" / "cachy-2026-11-30"


def _habitat_dir() -> Path:
    """Resolve optional distilled habitat artifacts directory (env or repo default).

    Precedence: ``HYDROINDEX_HABITAT_DIR`` wins; otherwise ``<gold>/habitat``
    when a gold env var is set; otherwise the historical repo default
    ``data/gold/habitat`` (current behaviour preserved).
    """
    configured = os.environ.get("HYDROINDEX_HABITAT_DIR")
    if configured:
        return Path(configured)
    if os.environ.get("HYDROINDEX_GOLD") or os.environ.get("HYDROINDEX_GOLD_DIR"):
        return _gold_dir() / "habitat"
    root = Path(__file__).resolve().parents[4]
    return root / "data" / "gold" / "habitat"


def _pdf_dir() -> Path:
    """Resolve the local harvested-PDF directory from env or repo default."""
    configured = os.environ.get("HYDROINDEX_PDF_DIR")
    if configured:
        return Path(configured)
    root = Path(__file__).resolve().parents[4]
    return root / "packages" / "miner" / "data" / "raw_pdfs"


def _local_pdf_path(conn: sqlite3.Connection, paper_id: int) -> Path | None:
    """Resolve an allowlisted local PDF from the article's OAI identifier."""
    row = conn.execute("SELECT oai_identifier FROM articles WHERE id = ?", (paper_id,)).fetchone()
    if row is None or not row[0]:
        return None
    base = _pdf_dir().resolve()
    candidate = (base / pdf_filename(row[0])).resolve()
    if candidate.parent != base or candidate.suffix.lower() != ".pdf":
        return None
    return candidate if candidate.is_file() else None


@contextmanager
def _session() -> Iterator[sqlite3.Connection]:
    """Yield a read-only connection with tr_fold registered, then close."""
    conn = sqlite3.connect(f"file:{_db_path()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.create_function("tr_fold", 1, tr_fold)
    try:
        _create_measurement_view(conn)
        yield conn
    finally:
        conn.close()


PAGE = Template(
    """<!doctype html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} — HydroIndex</title>
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="preload" href="/assets/fonts/SourceSans3VF-Upright.ttf.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/fraunces-latin-ext.woff2" as="font" type="font/woff2" crossorigin>
<link rel="preload" href="/assets/fonts/inter-500.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/assets/panel.css?v=5">
<script src="/assets/vendor/htmx.min.js" defer></script>
<script src="/assets/sw-register.js" defer></script>
<script src="/assets/nav-active.js" defer></script>
</head>
<body>
<a class="skip-link" href="#main">İçeriğe geç</a>
<header class="masthead"><div class="masthead__inner">
<h1 class="brand"><a class="brand__link" href="/" aria-label="HydroIndex ana sayfa"><svg class="brand__mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false"><path d="M2 13c4-5 8-5 12 0s8 5 12 0" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/><path d="M2 21c4-5 8-5 12 0s8 5 12 0" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" opacity=".55"/></svg><span class="brand__word">HydroIndex</span><span class="brand__edition">TR·ATLAS</span></a></h1>
<nav aria-label="Ana gezinme"><a class="nav-link" href="/">Atlas</a><a class="nav-link" href="/sular">Sular</a><a class="nav-link" href="/harita">Harita</a><a class="nav-link" href="/kartlar">Bilgi kartları</a><a class="nav-link" href="/sozluk">Sözlük</a><a class="nav-link" href="/senaryolar">Senaryolar</a><a class="nav-link" href="/yontem">Yöntem</a></nav>
</div>
</header>
<main id="main" tabindex="-1">{{ body }}</main>
</body></html>"""
)


def _render(title: str, body: str) -> HTMLResponse:
    """Wrap a body fragment in the site page.

    Args:
        title: Page title.
        body: HTML body fragment.

    Returns:
        Full HTML response.
    """
    return HTMLResponse(PAGE.render(title=escape(title), body=body))


def _check_type(water_type: str) -> None:
    """Reject unknown water types loudly (closed vocabulary).

    Args:
        water_type: Filter value ("" means no filter).

    Raises:
        HTTPException: 400 on unknown type.
    """
    if water_type and water_type not in WATER_TYPES:
        raise HTTPException(status_code=400, detail=f"bilinmeyen tür: {water_type}")


def _observation_filter(alias: str = "m") -> tuple[str, list[int]]:
    """Build the shared SQL gate for publishable observation rows.

    Legacy production rows predate the extraction quality gate. The panel must
    still hide future years, reported projections, ambiguous oF units and known
    property/unit mismatches until an offline remediation artifact is produced.

    Args:
        alias: SQL alias for the measurements table.

    Returns:
        SQL predicate and its upper-year parameter.
    """
    cases = []
    for property_key, units in sorted(PROPERTY_UNITS.items()):
        literals = ", ".join("'" + unit.replace("'", "''") + "'" for unit in sorted(units))
        cases.append(f"WHEN '{property_key}' THEN {alias}.unit_si IN ({literals})")
    unit_gate = "CASE " + alias + ".property_key " + " ".join(cases) + " ELSE 1 END"
    evidence = (
        f"COALESCE({alias}.quote_span, '') || ' ' ||"
        f" COALESCE({alias}.unit_evidence_quote, '') || ' ' ||"
        f" COALESCE({alias}.column_key, '')"
    )
    of_gate = (
        f"NOT ({alias}.unit_si = 'oF' AND ("
        f"{alias}.property_key != 'hardness' OR ("
        f"lower({alias}.unit_raw) = 'of' AND"
        f" instr(lower({evidence}), 'sertlik') = 0 AND"
        f" instr(lower({evidence}), 'hardness') = 0)))"
    )
    upper_year = datetime.now(UTC).year
    start_year = (
        f"length(trim({alias}.time_start)) = 4"
        f" AND trim({alias}.time_start) GLOB '[0-9][0-9][0-9][0-9]'"
        f" AND CAST(trim({alias}.time_start) AS INTEGER) BETWEEN 1900 AND ?"
    )
    end_year = (
        f"length(trim({alias}.time_end)) = 4"
        f" AND trim({alias}.time_end) GLOB '[0-9][0-9][0-9][0-9]'"
        f" AND CAST(trim({alias}.time_end) AS INTEGER)"
        f" BETWEEN CAST(trim({alias}.time_start) AS INTEGER) AND ?"
    )
    time_gate = (
        f"(({alias}.time_start IS NULL AND {alias}.time_end IS NULL) OR ("
        f"{alias}.time_start IS NOT NULL AND {start_year} AND ("
        f"{alias}.time_end IS NULL OR {end_year})))"
    )
    predicate = (
        f"{alias}.measurement_kind = 'observation'"
        f" AND {alias}.paper_id IS NOT NULL"
        f" AND {alias}.page_no > 0"
        f" AND trim(COALESCE({alias}.quote_span, '')) != ''"
        f" AND trim(COALESCE({alias}.extraction_method, '')) != ''"
        f" AND {alias}.unit_si IS NOT NULL"
        f" AND ({alias}.unit_si != '' OR {alias}.property_key = 'ph')"
        f" AND {of_gate} AND ({unit_gate}) AND {time_gate}"
    )
    return predicate, [upper_year, upper_year]


def _habitat_artifact_fingerprint() -> str:
    """Describe habitat artifact state so snapshot hashes track curated layers.

    The habitat scene combines SQLite observations with taxon mentions, curated
    features/traits and GBIF occurrences read from artifacts. Hashing only the
    SQLite file lets those artifacts change while the snapshot stays identical.

    Returns:
        A deterministic descriptor; absent artifacts are marked explicitly so a
        pending staging approval is never confused with an empty artifact.
    """
    directory = _habitat_dir()
    parts = []
    for name in _HABITAT_ARTIFACT_NAMES:
        path = directory / name
        if path.is_file():
            stat = path.stat()
            parts.append(f"{name}:file:{stat.st_size}:{stat.st_mtime_ns}")
        else:
            parts.append(f"{name}:absent")
    return "|".join(parts)


def _snapshot_hash() -> str:
    """Return a stable-enough snapshot identifier without hashing the full DB."""
    configured = os.environ.get("HYDROINDEX_SNAPSHOT_SHA256")
    if configured:
        return configured
    path = _db_path()
    stat = path.stat()
    wal = Path(str(path) + "-wal")
    wal_size = wal.stat().st_size if wal.exists() else 0
    raw = (
        f"{stat.st_size}:{stat.st_mtime_ns}:{wal_size}|{_habitat_artifact_fingerprint()}"
    ).encode()
    return hashlib.sha256(raw).hexdigest()


def _parse_bbox(value: str | None) -> tuple[float, float, float, float] | None:
    """Parse and validate a min-lon,min-lat,max-lon,max-lat bounding box."""
    if not value:
        return None
    try:
        min_lon, min_lat, max_lon, max_lat = (float(part) for part in value.split(","))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="geçersiz bbox") from exc
    if not (-180 <= min_lon <= max_lon <= 180 and -90 <= min_lat <= max_lat <= 90):
        raise HTTPException(status_code=422, detail="geçersiz bbox")
    return min_lon, min_lat, max_lon, max_lat


def _safe_http_url(url: str | None) -> str | None:
    """Parse and return an absolute HTTP(S) URL, else None.

    Only http/https with a host and without embedded credentials, control
    characters, whitespace or backslashes pass the allowlist. This is the
    backend boundary for stored article URLs and derived evidence links.
    """
    if not isinstance(url, str):
        return None
    text = url.strip()
    if not text or _CONTROL_OR_SPACE_RE.search(text):
        return None
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if not parsed.hostname or parsed.username is not None or parsed.password is not None:
        return None
    return text


def _article_url(oai_id: str | None, slug: str | None) -> str | None:
    """Build the public DergiPark article URL from validated identifiers."""
    if not oai_id or "/" not in oai_id or not slug:
        return None
    slug_text = str(slug).strip()
    suffix = str(oai_id).strip().rsplit("/", 1)[-1]
    if not _SAFE_PATH_SEGMENT_RE.fullmatch(slug_text):
        return None
    if not _SAFE_PATH_SEGMENT_RE.fullmatch(suffix):
        return None
    return _safe_http_url(f"https://dergipark.org.tr/tr/pub/{slug_text}/article/{suffix}")


def _doi_url(doi: str | None) -> str | None:
    """Return a validated doi.org link when the stored DOI is clean."""
    value = str(doi).strip() if doi is not None else ""
    if not value or _CONTROL_OR_SPACE_RE.search(value):
        return None
    return _safe_http_url(f"https://doi.org/{value}")


def _page_anchored_url(url: str | None, page_no: object) -> str | None:
    """Return a validated PDF URL with ``#page=N`` when a positive page is known."""
    if not isinstance(url, str) or not url:
        return None
    if url.startswith("/pdf/") and not _CONTROL_OR_SPACE_RE.search(url):
        safe: str | None = url
    else:
        safe = _safe_http_url(url)
    if not safe:
        return None
    if isinstance(page_no, int) and not isinstance(page_no, bool) and page_no > 0:
        return f"{safe.split('#', 1)[0]}#page={page_no}"
    return safe


def _article_link_map(
    conn: sqlite3.Connection, paper_ids: list[int] | set[int] | tuple[int, ...]
) -> dict[int, dict[str, str | None]]:
    """Resolve validated public links for a bounded set of paper IDs.

    Queries are chunked to at most ``MAX_ARTICLE_LINK_IDS`` parameters per
    statement. Missing optional columns/tables yield None fields; unknown
    paper IDs are omitted from the result. Every caller shares this single
    DergiPark PDF/article + DOI resolution path.
    """
    ids: list[int] = []
    seen: set[int] = set()
    for raw in paper_ids:
        if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
            continue
        if raw not in seen:
            seen.add(raw)
            ids.append(raw)
    if not ids:
        return {}
    acols = {row[1] for row in conn.execute("PRAGMA table_info(articles)").fetchall()}
    if "id" not in acols:
        return {}
    jcols = {row[1] for row in conn.execute("PRAGMA table_info(journals)").fetchall()}
    has_pdf_url = "pdf_url" in acols
    has_oai = "oai_identifier" in acols
    has_doi = "doi" in acols
    has_journal = "journal_id" in acols and {"id", "short_name"} <= jcols
    fields = [
        "a.id AS id",
        "a.pdf_url AS pdf_url" if has_pdf_url else "NULL AS pdf_url",
        "a.oai_identifier AS oai_identifier" if has_oai else "NULL AS oai_identifier",
        "a.doi AS doi" if has_doi else "NULL AS doi",
        "j.short_name AS short_name" if has_journal else "NULL AS short_name",
    ]
    join = " LEFT JOIN journals j ON j.id = a.journal_id" if has_journal else ""
    resolved: dict[int, dict[str, str | None]] = {}
    for start in range(0, len(ids), MAX_ARTICLE_LINK_IDS):
        chunk = ids[start : start + MAX_ARTICLE_LINK_IDS]
        marks = ",".join("?" for _ in chunk)
        rows = conn.execute(
            f"SELECT {', '.join(fields)} FROM articles a{join} WHERE a.id IN ({marks})",
            tuple(chunk),
        ).fetchall()
        for row in rows:
            data = dict(row)
            paper_id = int(data["id"])
            resolved[paper_id] = {
                "pdf_url": _safe_http_url(data.get("pdf_url")),
                "dergipark_url": _article_url(data.get("oai_identifier"), data.get("short_name")),
                "doi_url": _doi_url(data.get("doi")),
            }
    return resolved


def _evidence_pdf_url(
    link: dict[str, str | None] | None,
    page_no: object,
    paper_id: int,
    *,
    local_pdf_exists: bool = False,
) -> tuple[str | None, bool]:
    """Resolve one evidence row's primary PDF link and presence flag.

    Public DergiPark PDF URL wins (with ``#page=N`` when positive), falling
    back to a local same-origin viewer only when no public DergiPark PDF or
    article URL exists and a local PDF is present. With a DergiPark article
    URL present but no PDF URL, pdf_url stays None so the frontend can open
    the DergiPark article page explicitly.
    """
    public_pdf = link.get("pdf_url") if link else None
    public_article = link.get("dergipark_url") if link else None
    if public_pdf:
        return _page_anchored_url(public_pdf, page_no), True
    if public_article:
        return None, False
    if local_pdf_exists:
        local = _page_anchored_url(f"/pdf/{paper_id}", page_no)
        return local, local is not None
    return None, False


def _attach_article_links(
    conn: sqlite3.Connection,
    rows: list[dict],
    *,
    page_key: str = "page_no",
    local_cache: dict[int, bool] | None = None,
    link_map: dict[int, dict[str, str | None]] | None = None,
) -> None:
    """Attach ``pdf_url``, ``pdf_present`` and ``dergipark_url`` to evidence dicts."""
    cache = local_cache if local_cache is not None else {}
    paper_ids: list[int] = []
    for row in rows:
        raw = row.get("paper_id")
        if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
            paper_ids.append(raw)
    links = link_map if link_map is not None else _article_link_map(conn, paper_ids)
    for row in rows:
        raw = row.get("paper_id")
        paper_id = raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else None
        link = links.get(paper_id) if paper_id is not None else None
        local_exists = False
        if paper_id is not None and not (
            link and (link.get("pdf_url") or link.get("dergipark_url"))
        ):
            if paper_id not in cache:
                cache[paper_id] = _local_pdf_path(conn, paper_id) is not None
            local_exists = cache[paper_id]
        pdf_url, present = (
            _evidence_pdf_url(link, row.get(page_key), paper_id, local_pdf_exists=local_exists)
            if paper_id is not None
            else (None, False)
        )
        row["pdf_url"] = pdf_url
        row["pdf_present"] = present
        row["dergipark_url"] = link.get("dergipark_url") if link else None


def _bibliography(conn: sqlite3.Connection, paper_id: int) -> dict | None:
    """Return the DergiPark bibliography for one article, defensively.

    Compact bundles may omit optional columns/tables, so every lookup is
    gated on the live schema (PRAGMA) instead of assuming it. Returns None
    when the article row itself is absent; missing optional fields come
    back as None/[] rather than raising — the drawer fallback must still
    show quote + page, never fabricated bibliographic data.
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(articles)").fetchall()}
    if "id" not in cols:
        return None
    row = conn.execute("SELECT * FROM articles WHERE id = ?", (paper_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)

    def _val(key: str) -> str | None:
        value = data.get(key)
        text = str(value).strip() if value is not None else ""
        return text or None

    journal = _val("journal_title")
    short_name = None
    journal_id = data.get("journal_id")
    jcols = {r[1] for r in conn.execute("PRAGMA table_info(journals)").fetchall()}
    if jcols and journal_id is not None:
        jrow = conn.execute("SELECT * FROM journals WHERE id = ?", (journal_id,)).fetchone()
        if jrow is not None:
            jdata = dict(jrow)
            journal = journal or _val_from(jdata, "name") or _val_from(jdata, "short_name")
            short_name = _val_from(jdata, "short_name")
    authors: list[str] = []
    if {r[1] for r in conn.execute("PRAGMA table_info(authors)").fetchall()} >= {
        "article_id",
        "name",
    }:
        authors = [
            str(r[0]).strip()
            for r in conn.execute(
                "SELECT name FROM authors WHERE article_id = ? ORDER BY id", (paper_id,)
            ).fetchall()
            if str(r[0]).strip()
        ]
    pub_date = _val("publication_date") or ""
    year_match = re.search(r"\d{4}", pub_date)
    doi = _val("doi")
    return {
        "source": "DergiPark",
        "source_label": "DergiPark",
        "paper_id": paper_id,
        "authors": authors,
        "year": int(year_match.group(0)) if year_match else None,
        "title": _val("title"),
        "journal": journal,
        "volume": _val("volume"),
        "issue": _val("issue"),
        "doi": doi,
        "doi_url": _doi_url(doi),
        "pdf_url": _safe_http_url(_val("pdf_url")),
        "dergipark_url": _article_url(_val("oai_identifier"), short_name),
    }


def _val_from(data: dict, key: str) -> str | None:
    """Return a stripped string field from a row dict, or None."""
    value = data.get(key)
    text = str(value).strip() if value is not None else ""
    return text or None
