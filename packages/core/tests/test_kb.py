"""Tests for OSM entity loading with hand-seed priority."""

import sqlite3

from hydroindex_core.kb import (
    ensure_kb_schema,
    load_osm_entities,
    merge_reservoir_lakes,
    seed_water_bodies,
)


def _miner(tmp_path):
    import sqlite3

    conn = sqlite3.connect(tmp_path / "m.sqlite")
    conn.execute("CREATE TABLE articles (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT)")
    ensure_kb_schema(conn)
    return conn


def _staging(tmp_path, rows):
    import sqlite3

    path = tmp_path / "s.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE osm_entities (name TEXT, kind TEXT, fragments INTEGER,"
        " minlon REAL, minlat REAL, maxlon REAL, maxlat REAL,"
        " clon REAL, clat REAL, size_proxy REAL, PRIMARY KEY (name, kind))"
    )
    conn.executemany("INSERT INTO osm_entities VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


def test_measurements_schema_tracks_regulatory_limits(tmp_path):
    from hydroindex_core.kb import ensure_measurements_schema

    conn = _miner(tmp_path)
    ensure_measurements_schema(conn)
    columns = {row[1]: row for row in conn.execute("PRAGMA table_info(measurements)")}
    for name in (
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
    ):
        assert name in columns
    assert columns["measurement_kind"][4] == "'observation'"
    assert columns["quote_origin"][4] == "'native_text_layer'"
    conn.execute("INSERT INTO measurements (paper_id, value) VALUES (1, 5)")
    assert conn.execute("SELECT measurement_kind FROM measurements").fetchone()[0] == "observation"
    assert (
        conn.execute("SELECT quote_origin FROM measurements").fetchone()[0] == "native_text_layer"
    )
    conn.close()


def test_measurements_schema_adds_query_indexes(tmp_path):
    from hydroindex_core.kb import ensure_measurements_schema

    conn = _miner(tmp_path)
    ensure_measurements_schema(conn)
    indexes = {row[1]: row[2] for row in conn.execute("PRAGMA index_list(measurements)")}
    assert indexes["idx_meas_kind_prop_unit_year"] == 0
    assert indexes["idx_meas_body_prop_unit_year"] == 0
    columns = [row[2] for row in conn.execute("PRAGMA index_info(idx_meas_kind_prop_unit_year)")]
    assert columns == ["measurement_kind", "property_key", "unit_si", "time_start"]
    conn.close()


def test_loader_inserts_with_osm_source(tmp_path):
    conn = _miner(tmp_path)
    staging = _staging(tmp_path, [("Karasu Çayı", "river", 95, 0, 0, 1, 1, 0.5, 0.5, 1.0)])
    assert load_osm_entities(conn, staging) == {"osm_bodies": 1}
    row = conn.execute("SELECT name_tr, type, lat, lon, source_id FROM water_bodies").fetchone()
    assert row == ("Karasu Çayı", "river", 0.5, 0.5, "osm")
    conn.close()


def test_hand_seed_wins_conflicts(tmp_path):
    conn = _miner(tmp_path)
    seed_water_bodies(
        conn,
        [
            {
                "name_tr": "Van Gölü",
                "type": "lake",
                "aliases": [],
            }
        ],
    )
    staging = _staging(tmp_path, [("Van Gölü", "lake", 1, 0, 0, 1, 1, 9.0, 9.0, 1.0)])
    load_osm_entities(conn, staging)
    row = conn.execute(
        "SELECT lat, lon, source_id FROM water_bodies WHERE name_tr = 'Van Gölü'"
    ).fetchone()
    assert row[2] == "seed" and row[0] is None
    conn.close()


def test_purge_placeholder_bodies_removes_links(tmp_path):
    # 18 Oct audit cleanup: pre-filter databases hold junk rows ("Baraj",
    # "Sulak Alan"); their links are wrong by construction and go too.
    from hydroindex_core.kb import purge_placeholder_bodies

    conn = _miner(tmp_path)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Baraj', 'reservoir', 'osm')"
    )
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, source_id) VALUES ('Mogan Gölü', 'lake', 'osm')"
    )
    conn.execute(
        "INSERT INTO water_body_aliases (water_body_id, alias, alias_type, lang)"
        " VALUES (1, 'Baraj Gölü', 'tr', 'tr')"
    )
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text,"
        " confidence, extraction_method) VALUES (1, 1, 'Baraj', 0.95, 'meta-full')"
    )
    conn.commit()
    stats = purge_placeholder_bodies(conn)
    assert stats == {"bodies": 1, "links": 1, "aliases": 1}
    assert conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM paper_water_body").fetchone()[0] == 0
    conn.close()


def test_fill_areas_never_overwrites(tmp_path):
    from hydroindex_core.kb import fill_areas_from_hydrolakes

    conn = _miner(tmp_path)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, area_km2, source_id) VALUES "
        "('Tuz Gölü', 'lake', 1300.0, 'seed'),"
        " ('Acıgöl', 'lake', NULL, 'osm')"
    )
    staging = tmp_path / "h.sqlite"
    s = sqlite3.connect(staging)
    s.execute(
        "CREATE TABLE hydrolakes_tr (hylak_id INTEGER PRIMARY KEY, name TEXT,"
        " country TEXT, area_km2 REAL, clon REAL, clat REAL,"
        " minlon REAL, minlat REAL, maxlon REAL, maxlat REAL)"
    )
    s.executemany(
        "INSERT INTO hydrolakes_tr VALUES (?,?,?,?,?,?,?,?,?,?)",
        [
            (1, "Tuz", "Turkey", 1664.7, 0, 0, 0, 0, 0, 0),
            (2, "Acigol", "Turkey", 152.4, 0, 0, 0, 0, 0, 0),
        ],
    )
    s.commit()
    s.close()
    assert fill_areas_from_hydrolakes(conn, staging) == {"areas_filled": 1}
    assert (
        conn.execute("SELECT area_km2 FROM water_bodies WHERE name_tr = 'Tuz Gölü'").fetchone()[0]
        == 1300.0
    )
    assert (
        conn.execute("SELECT area_km2 FROM water_bodies WHERE name_tr = 'Acıgöl'").fetchone()[0]
        == 152.4
    )
    conn.close()


def _kb_pair(tmp_path):
    from hydroindex_core.kb import ensure_measurements_schema

    conn = _miner(tmp_path)
    ensure_measurements_schema(conn)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, lat, lon, source_id) VALUES "
        "('Atatürk Barajı', 'reservoir', 37.9, 38.5, 'seed'),"
        " ('Atatürk Baraj Gölü', 'reservoir', 37.8, 38.75, 'osm'),"
        " ('Far Reservoir', 'reservoir', 10.0, 10.0, 'osm')"
    )
    conn.execute("INSERT INTO articles (title) VALUES ('t')")
    conn.execute(
        "INSERT INTO paper_water_body (paper_id, water_body_id, mention_text) VALUES (1, 2, 'm')"
    )
    conn.execute(
        "INSERT INTO water_body_aliases (water_body_id, alias, alias_type, lang)"
        " VALUES (2, 'Atatürk Baraj Gölü', 'tr', 'tr')"
    )
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " page_no, quote_span, extraction_method) VALUES (1, 2, 'area', 10, 1, 'x', 'pattern-v1')"
    )
    conn.commit()
    return conn


def test_merge_reservoir_lakes_unifies_pair(tmp_path):
    conn = _kb_pair(tmp_path)
    assert merge_reservoir_lakes(conn) == {"merged": 1}
    assert conn.execute("SELECT COUNT(*) FROM water_bodies").fetchone()[0] == 2
    assert (
        conn.execute("SELECT alias FROM water_body_aliases WHERE water_body_id = 1").fetchone()[0]
        == "Atatürk Baraj Gölü"
    )
    assert conn.execute("SELECT water_body_id FROM paper_water_body").fetchone()[0] == 1
    assert conn.execute("SELECT water_body_id FROM measurements").fetchone()[0] == 1
    assert (
        conn.execute(
            "SELECT water_body_id FROM water_body_aliases WHERE alias='Atatürk Baraj Gölü'"
        ).fetchone()[0]
        == 1
    )
    conn.close()


def test_merge_reservoir_lakes_remaps_taxonomy_evidence(tmp_path):
    from hydroindex_core.kb import ensure_measurements_schema, ensure_taxonomy_schema

    conn = _miner(tmp_path)
    ensure_measurements_schema(conn)
    ensure_taxonomy_schema(conn)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, lat, lon, source_id) VALUES"
        " ('Atatürk Barajı', 'reservoir', 37.9, 38.5, 'seed'),"
        " ('Atatürk Baraj Gölü', 'reservoir', 37.8, 38.75, 'osm')"
    )
    conn.execute("INSERT INTO articles (title) VALUES ('t')")
    conn.execute("INSERT INTO species (scientific_name) VALUES ('Test species')")
    conn.execute(
        "INSERT INTO paper_species (paper_id, species_id, water_body_id, page_no, quote)"
        " VALUES (1, 1, 2, 1, 'quote')"
    )
    conn.execute(
        "INSERT INTO paper_species_evidence (paper_species_id, page_no, water_body_id,"
        " quote, page_text_sha256, parquet_sha256, match_score, match_method,"
        " classifier_version, snapshot_sha256) VALUES (1, 1, 2, 'quote', 'a', 'b', 1.0,"
        " 'taxon-page-body-v1', 'taxonomy-evidence-v1', 'c')"
    )
    conn.commit()

    assert merge_reservoir_lakes(conn) == {"merged": 1}
    assert conn.execute("SELECT water_body_id FROM paper_species").fetchone()[0] == 1
    assert conn.execute("SELECT water_body_id FROM paper_species_evidence").fetchone()[0] == 1
    conn.close()


def test_merge_respects_distance_guard(tmp_path):
    conn = _miner(tmp_path)
    conn.execute(
        "INSERT INTO water_bodies (name_tr, type, lat, lon, source_id) VALUES "
        "('Atatürk Barajı', 'reservoir', 37.9, 38.5, 'seed'),"
        " ('Atatürk Baraj Gölü', 'reservoir', 0.0, 0.0, 'osm')"
    )
    conn.commit()
    assert merge_reservoir_lakes(conn) == {"merged": 0}
    conn.close()
