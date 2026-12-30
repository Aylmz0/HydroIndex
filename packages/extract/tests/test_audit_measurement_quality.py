"""Tests for read-only measurement quality audit artifacts."""

import json
import sqlite3
from pathlib import Path

from hydroindex_extract.audit_measurement_quality import audit_measurement_quality


def _database(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE measurements (
            id INTEGER PRIMARY KEY,
            paper_id INTEGER,
            water_body_id INTEGER,
            property_key TEXT,
            value REAL,
            unit_raw TEXT,
            unit_si TEXT,
            value_si REAL,
            time_start TEXT,
            time_end TEXT,
            page_no INTEGER,
            quote_span TEXT,
            extraction_method TEXT,
            measurement_kind TEXT,
            block_id TEXT,
            quote_origin TEXT,
            text_artifact_id TEXT
        )
        """
    )
    rows = [
        (
            1,
            10,
            1,
            "temperature",
            5,
            "°C",
            "°C",
            5,
            "2005",
            None,
            2,
            "valid",
            "pattern-v1",
            "observation",
            None,
            "native_text_layer",
            None,
        ),
        (
            2,
            10,
            1,
            "temperature",
            5,
            "m",
            "m",
            5,
            "2005",
            None,
            3,
            "mismatch",
            "pattern-v1",
            "observation",
            None,
            "native_text_layer",
            None,
        ),
        (
            3,
            10,
            1,
            "temperature",
            2,
            "°C",
            "°C",
            2,
            "2050",
            None,
            4,
            "citation 2050",
            "pattern-v1",
            "observation",
            None,
            "native_text_layer",
            None,
        ),
        (
            4,
            10,
            1,
            "temperature",
            2,
            "°C",
            "°C",
            2,
            "2050",
            None,
            5,
            "RCP 4.5 scenario 2050",
            "pattern-v1",
            "reported_projection",
            None,
            "native_text_layer",
            None,
        ),
    ]
    conn.executemany("INSERT INTO measurements VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


def test_audit_writes_quarantine_without_mutating_database(tmp_path):
    db = tmp_path / "measurements.sqlite"
    _database(db)
    before = db.read_bytes()
    output = tmp_path / "audit"

    report = audit_measurement_quality(
        db,
        output,
        snapshot_sha256="abc123",
        current_year=2026,
    )

    assert report["total"] == 4
    assert report["valid"] == 2
    assert report["quarantined"] == 2
    assert report["issues"] == {"property_unit_mismatch": 1, "invalid_time": 1}
    assert report["by_kind"] == {
        "observation": {"total": 3, "valid": 1, "quarantined": 2},
        "reported_projection": {"total": 1, "valid": 1, "quarantined": 0},
    }
    assert report["snapshot_sha256"] == "abc123"
    assert db.read_bytes() == before

    summary = json.loads((output / "measurement-quality-summary.json").read_text())
    assert summary == report
    rows = [
        json.loads(line)
        for line in (output / "measurement-quarantine.jsonl").read_text().splitlines()
    ]
    assert [(row["id"], row["issues"]) for row in rows] == [
        (2, ["property_unit_mismatch"]),
        (3, ["invalid_time"]),
    ]
    assert rows[0]["paper_id"] == 10 and rows[0]["page_no"] == 3
    assert rows[0]["quote_span"] == "mismatch"


def test_audit_accepts_older_measurement_schema(tmp_path):
    db = tmp_path / "old.sqlite"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE measurements (id INTEGER PRIMARY KEY, property_key TEXT,"
        " unit_si TEXT, time_start TEXT, quote_span TEXT)"
    )
    conn.execute("INSERT INTO measurements VALUES (1, 'temperature', '°C', '2005', 'valid')")
    conn.commit()
    conn.close()

    report = audit_measurement_quality(
        db,
        tmp_path / "old-audit",
        snapshot_sha256="old",
    )
    assert report["total"] == 1
    assert report["valid"] == 0
    assert report["quarantined"] == 1
    assert isinstance(report["current_year"], int)
    assert report["issues"] == {
        "missing_paper_id": 1,
        "missing_page": 1,
        "missing_method": 1,
    }
