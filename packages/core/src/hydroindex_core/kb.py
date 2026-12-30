"""Knowledge-base schema and seed (shared by miner and extract).

Single SQLite file principle: operational miner tables and KB tables
coexist; this module owns the KB side so both packages use one
definition. Alias rows take the contracted tr|en vocabulary by language.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

# Maximum centroid gap for merging a dam row with its lake row (~100 km).
# Same name + same kind is not enough: common names repeat country-wide.
_MERGE_MAX_DEG = 1.0


def ensure_kb_schema(conn: sqlite3.Connection) -> None:
    """Create water_bodies, aliases, and paper_water_body tables."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS water_bodies (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name_tr     TEXT NOT NULL,
            name_en     TEXT,
            type        TEXT NOT NULL,
            basin       TEXT,
            lat         REAL,
            lon         REAL,
            area_km2    REAL,
            altitude_m  REAL,
            source_id   TEXT,
            UNIQUE (name_tr, type)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS water_body_aliases (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            water_body_id INTEGER NOT NULL REFERENCES water_bodies(id),
            alias          TEXT NOT NULL,
            alias_type     TEXT,
            lang           TEXT,
            first_seen_year INTEGER,
            UNIQUE (water_body_id, alias)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_water_body (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id        INTEGER NOT NULL REFERENCES articles(id),
            water_body_id  INTEGER NOT NULL REFERENCES water_bodies(id),
            mention_text   TEXT,
            page_no        INTEGER,
            char_start     INTEGER,
            char_end       INTEGER,
            confidence     REAL,
            extraction_method TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pwb_paper ON paper_water_body(paper_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pwb_body ON paper_water_body(water_body_id)")


def ensure_measurements_schema(conn: sqlite3.Connection) -> None:
    """Create the measurements table (Phase 3, spec column names kept)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS measurements (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id        INTEGER NOT NULL REFERENCES articles(id),
            water_body_id  INTEGER REFERENCES water_bodies(id),
            property_key   TEXT,
            value          REAL,
            unit_raw       TEXT,
            unit_si        TEXT,
            value_si       REAL,
            uncertainty    REAL,
            depth_m        REAL,
            depth_measurement_id INTEGER REFERENCES measurements(id) ON DELETE SET NULL,
            time_start     TEXT,
            time_end       TEXT,
            time_precision TEXT,
            page_no        INTEGER,
            table_ref      TEXT,
            figure_ref     TEXT,
            quote_span     TEXT,
            extraction_method TEXT,
            confidence     REAL,
            extractor_version TEXT,
            measurement_kind TEXT NOT NULL DEFAULT 'observation',
            standard_body  TEXT,
            lower_bound    REAL,
            upper_bound    REAL,
            source_x       REAL,
            column_key     TEXT,
            quote_origin   TEXT NOT NULL DEFAULT 'native_text_layer',
            text_artifact_id TEXT,
            unit_evidence_quote TEXT,
            normalization_rule TEXT
        )
        """
    )
    # Block-level evidence: a measurement can point at the exact liteparse
    # block (paper:pN:bM) that contained it, not just the whole page.
    columns = {row[1] for row in conn.execute("PRAGMA table_info(measurements)")}
    if "block_id" not in columns:
        conn.execute("ALTER TABLE measurements ADD COLUMN block_id TEXT")
    additions = {
        "measurement_kind": "TEXT NOT NULL DEFAULT 'observation'",
        "standard_body": "TEXT",
        "lower_bound": "REAL",
        "upper_bound": "REAL",
        "source_x": "REAL",
        "column_key": "TEXT",
        "quote_origin": "TEXT NOT NULL DEFAULT 'native_text_layer'",
        "text_artifact_id": "TEXT",
        "unit_evidence_quote": "TEXT",
        "normalization_rule": "TEXT",
        # A measurement may point at the depth observation it was sampled at.
        # Nullable: an absent unambiguous depth candidate stays unknown.
        "depth_measurement_id": ("INTEGER REFERENCES measurements(id) ON DELETE SET NULL"),
    }
    for name, definition in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE measurements ADD COLUMN {name} {definition}")
    # A depth link is valid only when its target is a depth row in metres.
    # Enforced in SQLite because the invariant crosses rows, not columns.
    for event, suffix in (("INSERT", ""), ("UPDATE OF depth_measurement_id", "_update")):
        conn.execute(
            f"""
            CREATE TRIGGER IF NOT EXISTS trg_measurements_depth_link{suffix}
            BEFORE {event} ON measurements
            WHEN NEW.depth_measurement_id IS NOT NULL
             AND (
                NEW.depth_measurement_id = NEW.id
                OR NOT EXISTS (
                    SELECT 1 FROM measurements d
                    WHERE d.id = NEW.depth_measurement_id
                      AND d.property_key = 'depth'
                      AND d.unit_si = 'm'
                )
             )
            BEGIN
                SELECT RAISE(
                    ABORT,
                    'depth_measurement_id must reference a depth measurement in metres'
                );
            END
            """
        )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_meas_paper ON measurements(paper_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_meas_body ON measurements(water_body_id)")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_meas_kind_prop_unit_year"
        " ON measurements(measurement_kind, property_key, unit_si, time_start)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_meas_body_prop_unit_year"
        " ON measurements(water_body_id, property_key, unit_si, time_start)"
    )
    # Candidate lookup for depth links: same paper/page/table context.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_meas_depth_context"
        " ON measurements(paper_id, page_no, property_key, unit_si)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS measurement_quarantine (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id            INTEGER REFERENCES articles(id),
            water_body_id       INTEGER REFERENCES water_bodies(id),
            property_key        TEXT,
            value               REAL,
            unit_raw            TEXT,
            unit_si             TEXT,
            value_si            REAL,
            time_start          TEXT,
            time_end            TEXT,
            time_precision      TEXT,
            page_no             INTEGER,
            quote_span          TEXT,
            extraction_method   TEXT,
            measurement_kind    TEXT,
            block_id            TEXT,
            quote_origin        TEXT,
            text_artifact_id    TEXT,
            quality_issues      TEXT NOT NULL,
            classifier_version  TEXT NOT NULL,
            created_at          TEXT DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_meas_quarantine_paper ON measurement_quarantine(paper_id)"
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS measurement_body_links (
            measurement_id     INTEGER PRIMARY KEY REFERENCES measurements(id),
            water_body_id      INTEGER NOT NULL REFERENCES water_bodies(id),
            mention_text       TEXT,
            link_method        TEXT,
            confidence         REAL,
            match_method       TEXT,
            classifier_version TEXT NOT NULL,
            snapshot_sha256    TEXT NOT NULL,
            applied_at         TEXT DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_meas_body_link_body"
        " ON measurement_body_links(water_body_id)"
    )


def ensure_parse_quality_schema(conn: sqlite3.Connection) -> None:
    """Create per-page parse-quality diagnostics (advisory, never a gate).

    Pages that liteparse could not parse, or that contain too little text,
    are recorded so an operator can route them to visual review instead of
    silently producing phantom measurements from partial text.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS parse_quality (
            paper_id    INTEGER NOT NULL REFERENCES articles(id),
            page_no     INTEGER NOT NULL,
            page_label  TEXT,
            low_text    INTEGER,
            page_error  TEXT,
            block_count INTEGER,
            char_count  INTEGER,
            PRIMARY KEY (paper_id, page_no)
        )
        """
    )


def ensure_taxonomy_schema(conn: sqlite3.Connection) -> None:
    """Create species and paper_species tables (Phase 5, spec columns)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS species (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            scientific_name TEXT NOT NULL UNIQUE,
            vernacular_tr   TEXT,
            rank            TEXT,
            taxon_id        TEXT,
            kingdom         TEXT,
            source          TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_species (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id        INTEGER NOT NULL REFERENCES articles(id),
            species_id      INTEGER NOT NULL REFERENCES species(id),
            water_body_id  INTEGER REFERENCES water_bodies(id),
            count_value     REAL,
            count_unit      TEXT,
            life_stage      TEXT,
            habitat         TEXT,
            page_no         INTEGER,
            quote           TEXT
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pspecies_paper ON paper_species(paper_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pspecies_taxon ON paper_species(species_id)")
    species_columns = {row[1] for row in conn.execute("PRAGMA table_info(species)")}
    for name, definition in {
        "canonical_name": "TEXT",
        "match_type": "TEXT",
        "match_confidence": "REAL",
        "taxonomic_status": "TEXT",
        "review_status": "TEXT NOT NULL DEFAULT 'unverified'",
        "evidence_method": "TEXT",
    }.items():
        if name not in species_columns:
            conn.execute(f"ALTER TABLE species ADD COLUMN {name} {definition}")
    link_columns = {row[1] for row in conn.execute("PRAGMA table_info(paper_species)")}
    for name, definition in {
        "review_status": "TEXT NOT NULL DEFAULT 'unverified'",
        "evidence_method": "TEXT",
    }.items():
        if name not in link_columns:
            conn.execute(f"ALTER TABLE paper_species ADD COLUMN {name} {definition}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS paper_species_evidence (
            paper_species_id   INTEGER PRIMARY KEY REFERENCES paper_species(id),
            page_no            INTEGER NOT NULL,
            water_body_id      INTEGER NOT NULL REFERENCES water_bodies(id),
            quote              TEXT NOT NULL,
            page_text_sha256   TEXT NOT NULL,
            parquet_sha256     TEXT NOT NULL,
            match_score        REAL NOT NULL,
            match_method       TEXT NOT NULL,
            body_link_method   TEXT,
            classifier_version TEXT NOT NULL,
            snapshot_sha256    TEXT NOT NULL,
            verified_at        TEXT DEFAULT (datetime('now'))
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pspecies_evidence_body"
        " ON paper_species_evidence(water_body_id)"
    )


def seed_water_bodies(conn: sqlite3.Connection, entries: list[dict] | None = None) -> dict:
    """Load the gazetteer seed (idempotent, INSERT OR IGNORE).

    Args:
        conn: SQLite connection.
        entries: Gazetteer entries (defaults to WATER_BODIES).

    Returns:
        Dict with bodies/aliases row counts after seeding.
    """
    from hydroindex_core.gazetteer import WATER_BODIES as _default

    entries = entries if entries is not None else _default
    ensure_kb_schema(conn)
    for entry in entries:
        conn.execute(
            """
            INSERT OR IGNORE INTO water_bodies
                (name_tr, name_en, type, basin, lat, lon, area_km2, source_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry["name_tr"],
                entry.get("name_en"),
                entry["type"],
                entry.get("basin"),
                entry.get("lat"),
                entry.get("lon"),
                entry.get("area_km2"),
                entry.get("source", "seed"),
            ),
        )
        body_id = conn.execute(
            "SELECT id FROM water_bodies WHERE name_tr = ? AND type = ?",
            (entry["name_tr"], entry["type"]),
        ).fetchone()[0]
        for alias in entry["aliases"]:
            # Contract vocabulary is tr|en|historical|colloquial: the alias
            # takes its language; finer types need curation we don't have.
            lang = "en" if alias == entry["name_en"] else "tr"
            conn.execute(
                """
                INSERT OR IGNORE INTO water_body_aliases
                    (water_body_id, alias, alias_type, lang)
                VALUES (?, ?, ?, ?)
                """,
                (body_id, alias, lang, lang),
            )
    conn.commit()
    bodies = conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0]
    aliases = conn.execute("SELECT COUNT(*) FROM water_body_aliases").fetchone()[0]
    return {"bodies": bodies, "aliases": aliases}


def purge_placeholder_bodies(conn: sqlite3.Connection) -> dict:
    """Delete placeholder-name bodies imported before the audit filter.

    The 18 Oct metadata audit found OSM rows whose names are generic
    words or non-water objects ("Baraj", "Sulak Alan", "Road", "ASKİ").
    osm_merge's GENERIC_NAMES now blocks them at import; this function
    cleans databases built before that filter. Links pointing at these
    rows are wrong by construction, so they are deleted, not remapped.

    Args:
        conn: Miner SQLite connection (KB tables must exist).

    Returns:
        Dict with deleted body/link/alias counts.
    """
    from hydroindex_core.osm_merge import GENERIC_NAMES
    from hydroindex_core.tr_fold import tr_fold

    doomed = [
        body_id
        for (body_id, name) in conn.execute("SELECT id, name_tr FROM water_bodies").fetchall()
        if tr_fold(name) in GENERIC_NAMES
    ]
    if not doomed:
        return {"bodies": 0, "links": 0, "aliases": 0}
    marks = ",".join("?" * len(doomed))
    links = conn.execute(
        f"DELETE FROM paper_water_body WHERE water_body_id IN ({marks})", doomed
    ).rowcount
    aliases = conn.execute(
        f"DELETE FROM water_body_aliases WHERE water_body_id IN ({marks})", doomed
    ).rowcount
    conn.execute(f"DELETE FROM water_bodies WHERE id IN ({marks})", doomed)
    conn.commit()
    return {"bodies": len(doomed), "links": links, "aliases": aliases}


def load_osm_entities(conn: sqlite3.Connection, staging_path: str | Path) -> dict:
    """Load merged OSM entities into water_bodies (source='osm').

    Hand-seeded rows win on (name_tr, type) conflicts via INSERT OR
    IGNORE (seed runs first, so it holds the lower rowids). Coordinates
    are largest-fragment centers; area stays NULL (bbox proxy is not
    km² — DSİ/hand areas win).

    Args:
        conn: Miner SQLite connection (KB tables must exist).
        staging_path: SQLite file with osm_entities(name, kind, clon, clat).

    Returns:
        Dict with osm_bodies/Osm total counts.
    """
    import os

    conn.execute("ATTACH DATABASE ? AS staging", (os.fspath(staging_path),))
    try:
        conn.execute(
            "INSERT OR IGNORE INTO water_bodies (name_tr, type, lat, lon, source_id)"
            " SELECT name, kind, clat, clon, 'osm' FROM staging.osm_entities"
        )
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE staging")
    total = conn.execute("SELECT COUNT(*) FROM water_bodies WHERE source_id = 'osm'").fetchone()[0]
    return {"osm_bodies": total}


def merge_reservoir_lakes(conn: sqlite3.Connection) -> dict:
    """Merge OSM "{X} Baraj Gölü" rows into hand "{X} Barajı" rows.

    The dam and its lake are one referent for measurement linking; two
    rows split the evidence. Merge rule (all must hold): OSM row is a
    reservoir whose folded name contains the hand row's first token and
    "baraj golu"; hand row is a reservoir containing "baraj"; centroids
    within 1.0 degree (~100 km). Loser links remap, loser row deletes,
    OSM name becomes an alias of the winner.

    Args:
        conn: Miner SQLite connection.

    Returns:
        Dict with merged count.
    """
    import math

    from hydroindex_core.tr_fold import tr_fold

    hand = conn.execute(
        "SELECT id, name_tr, lat, lon FROM water_bodies"
        " WHERE source_id = 'seed' AND type = 'reservoir'"
    ).fetchall()
    candidates = conn.execute(
        "SELECT id, name_tr, lat, lon FROM water_bodies"
        " WHERE source_id = 'osm' AND type = 'reservoir'"
    ).fetchall()
    merged = 0
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    try:
        for hid, hname, hlat, hlon in hand:
            folded_hand = tr_fold(hname)
            if "baraj" not in folded_hand:
                continue
            head = folded_hand.split()[0]
            for oid, oname, olat, olon in candidates:
                folded_osm = tr_fold(oname)
                if head not in folded_osm.split() or "baraj golu" not in folded_osm:
                    continue
                if (
                    hlat is None
                    or olat is None
                    or math.dist((hlat, hlon or 0.0), (olat, olon or 0.0)) > _MERGE_MAX_DEG
                ):
                    continue
                aliases = conn.execute(
                    "SELECT alias, alias_type, lang, first_seen_year FROM water_body_aliases"
                    " WHERE water_body_id = ?",
                    (oid,),
                ).fetchall()
                for alias, alias_type, lang, first_seen in aliases:
                    conn.execute(
                        "INSERT OR IGNORE INTO water_body_aliases"
                        " (water_body_id, alias, alias_type, lang, first_seen_year)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (hid, alias, alias_type, lang, first_seen),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO water_body_aliases"
                    " (water_body_id, alias, alias_type, lang) VALUES (?, ?, 'tr', 'tr')",
                    (hid, oname),
                )
                for table in (
                    "paper_water_body",
                    "measurements",
                    "paper_species",
                    "paper_species_evidence",
                ):
                    if table in tables:
                        conn.execute(
                            f"UPDATE {table} SET water_body_id = ? WHERE water_body_id = ?",
                            (hid, oid),
                        )
                conn.execute("DELETE FROM water_body_aliases WHERE water_body_id = ?", (oid,))
                conn.execute("DELETE FROM water_bodies WHERE id = ?", (oid,))
                merged += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"merged": merged}


def fill_areas_from_hydrolakes(conn: sqlite3.Connection, staging_path: str | Path) -> dict:
    """Backfill NULL area_km2 from HydroLAKES Turkey polygons.

    Joins on normalized token coverage (generic suffixes dropped,
    prefix-tolerant: "baraji" matches "baraj"). Never overwrites:
    DSİ/hand areas win (e.g. Tuz 1300 vs HydroLAKES 1664 — different
    methods/seasons, averaged never).

    Args:
        conn: Miner SQLite connection.
        staging_path: SQLite file with hydrolakes_tr(name, area_km2).

    Returns:
        Dict with filled count.
    """
    import os

    from hydroindex_core.tr_fold import tr_fold

    drop = {
        "golu",
        "gol",
        "baraji",
        "baraj",
        "dam",
        "reservoir",
        "lake",
        "gole",
        "nehri",
        "cayi",
        "deresi",
        "deltasi",
    }

    def norm(name: str) -> set[str]:
        return {t for t in tr_fold(name).split() if t not in drop and len(t) >= 3}

    def covers(hl_tokens: set[str], kb_tokens: set[str]) -> bool:
        return bool(hl_tokens) and all(
            any(o.startswith(h) or h.startswith(o) for o in kb_tokens) for h in hl_tokens
        )

    conn.execute("ATTACH DATABASE ? AS staging", (os.fspath(staging_path),))
    try:
        hl = conn.execute(
            "SELECT name, area_km2 FROM staging.hydrolakes_tr"
            " WHERE country = 'Turkey' AND name != '' AND area_km2 IS NOT NULL"
        ).fetchall()
        kb = conn.execute("SELECT id, name_tr FROM water_bodies WHERE area_km2 IS NULL").fetchall()
        hl_normed = [(norm(name), area) for name, area in hl]
        kb_normed = [(body_id, norm(kb_name)) for body_id, kb_name in kb]
        filled = 0
        for body_id, kb_tokens in kb_normed:
            best: tuple | None = None
            for hl_tokens, area in hl_normed:
                if covers(hl_tokens, kb_tokens) and (best is None or area > best[1]):
                    best = (hl_tokens, area)
            if best is not None:
                conn.execute(
                    "UPDATE water_bodies SET area_km2 = ? WHERE id = ?",
                    (round(best[1], 1), body_id),
                )
                filled += 1
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE staging")
    return {"areas_filled": filled}
