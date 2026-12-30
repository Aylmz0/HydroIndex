"""Tests for gold layer export (temp DB, schema stability)."""

import polars as pl
from hydroindex_normalize.gold import (
    GOLD_SCHEMA,
    export_gold,
    export_gold_snapshot,
    export_measurement_aggregates,
)
from src.storage import init_db


def _db(tmp_path):
    conn = init_db(tmp_path / "g.sqlite")
    conn.execute("INSERT INTO journals (short_name, name) VALUES ('tjwsm', 'Water')")
    conn.execute(
        "INSERT INTO articles (journal_id, title, doi, publication_date, oai_identifier)"
        " VALUES (1, 'Göl', '10.1/x', '2024-03-01', 'oai:x/1')"
    )
    conn.execute("INSERT INTO water_bodies (name_tr, type) VALUES ('Van Gölü', 'lake')")
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value,"
        " unit_raw, value_si, unit_si, time_start, page_no, quote_span, confidence,"
        " extraction_method)"
        " VALUES (1, 1, 'area', 656.0, 'km²', 656000000.0, 'm²', '2005', 14, 'alan', 0.9, 'pattern-v1')"
    )
    conn.commit()
    return conn


def test_added_source_units_normalize():
    from hydroindex_normalize.units import normalize_unit

    assert normalize_unit("g/L") == ("concentration", "g/m³", 1000.0)
    assert normalize_unit("g/m³") == ("concentration", "g/m³", 1.0)
    assert normalize_unit("g/m3") == ("concentration", "g/m³", 1.0)
    assert normalize_unit("t/y") == ("mass_flow", "t/y", 1.0)
    assert normalize_unit("tons/year") == ("mass_flow", "t/y", 1.0)


def test_unit_suffixes_do_not_split_chemical_symbols():
    from hydroindex_normalize.units import normalize_unit

    assert normalize_unit("Li") is None
    assert normalize_unit("metreye") == ("length", "m", 1.0)
    assert normalize_unit("metreyi") == ("length", "m", 1.0)


def test_gold_roundtrip_schema(tmp_path):
    conn = _db(tmp_path)
    db_path = tmp_path / "g.sqlite"
    conn.close()
    out = export_gold(db_path, tmp_path / "gold.parquet")
    assert out == {"rows": 1}
    df = pl.read_parquet(tmp_path / "gold.parquet")
    assert df.schema == GOLD_SCHEMA
    row = df.row(0, named=True)
    assert (row["water_body"], row["value_si"], row["doi"], row["pub_year"]) == (
        "Van Gölü",
        656_000_000.0,
        "10.1/x",
        2024,
    )


def test_gold_empty_db(tmp_path):
    from src.storage import init_db as _init

    conn = _init(tmp_path / "e.sqlite")
    conn.close()
    out = export_gold(tmp_path / "e.sqlite", tmp_path / "gold.parquet")
    assert out == {"rows": 0}
    assert pl.read_parquet(tmp_path / "gold.parquet").schema == GOLD_SCHEMA


def test_gold_idempotent(tmp_path):
    conn = _db(tmp_path)
    db_path = tmp_path / "g.sqlite"
    conn.close()
    export_gold(db_path, tmp_path / "gold.parquet")
    first = (tmp_path / "gold.parquet").read_bytes()
    export_gold(db_path, tmp_path / "gold.parquet")
    assert (tmp_path / "gold.parquet").read_bytes() == first


def test_gold_snapshot_writes_manifest(tmp_path):
    import hashlib
    import json

    conn = _db(tmp_path)
    db_path = tmp_path / "g.sqlite"
    conn.close()
    output = tmp_path / "measurements.parquet"

    source_hash = hashlib.sha256(db_path.read_bytes()).hexdigest()
    report = export_gold_snapshot(db_path, output, snapshot_sha256=source_hash)

    manifest_path = output.with_suffix(".manifest.json")
    manifest = json.loads(manifest_path.read_text())
    assert report["rows"] == 1
    assert manifest["snapshot_sha256"] == source_hash
    assert manifest["output"] == "measurements.parquet"
    assert manifest["rows"] == 1
    assert manifest["output_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert manifest["schema"] == {name: str(dtype) for name, dtype in GOLD_SCHEMA.items()}


def test_measurement_aggregates_preserve_conflicts(tmp_path):
    import hashlib
    import json

    conn = _db(tmp_path)
    conn.execute(
        "INSERT INTO measurements (paper_id, water_body_id, property_key, value, unit_raw,"
        " value_si, unit_si, time_start, page_no, quote_span, confidence, extraction_method)"
        " VALUES (1, 1, 'area', 657.0, 'km²', 657000000.0, 'm²', '2005', 15, 'alan 657',"
        " 0.9, 'pattern-v1')"
    )
    conn.commit()
    db_path = tmp_path / "g.sqlite"
    conn.close()
    output = tmp_path / "measurements-aggregate.parquet"
    source_hash = hashlib.sha256(db_path.read_bytes()).hexdigest()

    report = export_measurement_aggregates(db_path, output, snapshot_sha256=source_hash)

    assert report["rows"] == 1
    row = pl.read_parquet(output).row(0, named=True)
    assert row["n_measurements"] == 2
    assert row["n_papers"] == 1
    assert row["n_values"] == 2
    assert row["min_value_si"] == 656_000_000.0
    assert row["max_value_si"] == 657_000_000.0
    manifest = json.loads(output.with_suffix(".manifest.json").read_text())
    assert manifest["snapshot_sha256"] == source_hash
    assert manifest["output"] == "measurements-aggregate.parquet"
