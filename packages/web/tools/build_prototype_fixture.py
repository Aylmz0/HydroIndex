"""Build the frozen Faz 6 prototype fixture from a read-only SQLite snapshot.

Usage:
    python packages/web/tools/build_prototype_fixture.py \
        --db data/HydroIndex.sqlite \
        --snapshot-sha256 <sha256> \
        --output packages/web/src/hydroindex_web/prototype_fixture.json
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

from hydroindex_core.tr_fold import tr_fold

_BODY_NAMES = ("Van Gölü", "Eğirdir Gölü")
_PROPERTIES = (
    "temperature",
    "ph",
    "conductivity",
    "dissolved_oxygen",
    "volume",
    "flow",
    "precipitation",
    "salinity",
    "depth",
)
_PROPERTY_MARKERS = {
    "temperature": ("sicaklik", "temperature"),
    "ph": ("ph",),
    "conductivity": ("iletkenlik", "conductivity", "ec"),
    "dissolved_oxygen": ("oksijen", "oxygen"),
    "volume": ("hacim", "volume"),
    "flow": ("debi", "flow", "akim"),
    "precipitation": ("yagis", "precipitation", "rainfall"),
    "salinity": ("tuzluluk", "salinity"),
    "depth": ("derinlik", "depth"),
}
_UNSUPPORTED_CONTEXT_MARKERS = (
    "humidity",
    "pcr",
    "clinical",
    "mammal",
    "gene",
    "ethanol",
    "cell culture",
)
_VALUE_RANGES = {
    "temperature": (-5.0, 50.0),
    "ph": (0.0, 14.0),
    "conductivity": (0.0, 1000.0),
    "dissolved_oxygen": (0.0, 30.0),
    "volume": (1000.0, 1.0e15),
    "flow": (1.0, 1.0e7),
    "precipitation": (0.0, 5000.0),
    "salinity": (0.0, 50.0),
    "depth": (0.0, 1000.0),
}


def _quote_supports_value(row: dict) -> bool:
    """Require the value token near a property marker in the verbatim quote."""
    property_key = row["property_key"]
    value = row.get("value_si")
    if value is None:
        return False
    quote = tr_fold(row.get("quote_span") or "").replace(",", ".")
    token = format(float(value), "g")
    for marker in _PROPERTY_MARKERS[property_key]:
        for match in re.finditer(rf"(?<!\w){re.escape(marker)}", quote):
            window = quote[max(0, match.start() - 50) : match.end() + 50]
            if token in window:
                return True
    return False


def _plausible(row: dict) -> bool:
    """Keep only property-relevant, physically plausible prototype rows."""
    if not _quote_supports_value(row):
        return False
    quote = tr_fold(row.get("quote_span") or "")
    if any(marker in quote for marker in _UNSUPPORTED_CONTEXT_MARKERS):
        return False
    property_key = row["property_key"]
    value = row.get("value_si")
    if value is None:
        return False
    if property_key == "salinity" and row["unit_si"] == "mS/cm":
        return 0.0 <= value <= 1000.0
    lower, upper = _VALUE_RANGES[property_key]
    return lower <= value <= upper


def _source_url(row: dict) -> str:
    """Build a direct source link with the evidence page fragment."""
    pdf_url = str(row.get("pdf_url") or "")
    parsed = urlparse(pdf_url)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return f"{pdf_url}#page={row['page_no']}"
    oai_id = str(row.get("oai_identifier") or "")
    slug = str(row.get("short_name") or "")
    if oai_id and "/" in oai_id and slug:
        return f"https://dergipark.org.tr/tr/pub/{slug}/article/{oai_id.rsplit('/', 1)[-1]}"
    return ""


def build_fixture(db_path: str | Path, snapshot_sha256: str) -> dict:
    """Read a bounded, balanced sample without modifying the database.

    Args:
        db_path: SQLite snapshot to read.
        snapshot_sha256: Hash recorded with the generated fixture.

    Returns:
        JSON-serializable fixture dictionary.
    """
    source = Path(db_path)
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    try:
        bodies = [
            dict(row)
            for row in conn.execute(
                "SELECT id, name_tr, type, basin, lat, lon, area_km2, source_id"
                " FROM water_bodies WHERE name_tr IN (?, ?) ORDER BY id",
                _BODY_NAMES,
            )
        ]
        body_ids = [body["id"] for body in bodies]
        if not body_ids:
            raise ValueError("prototype water bodies are missing")
        marks = ",".join("?" for _ in body_ids)
        property_marks = ",".join("?" for _ in _PROPERTIES)
        rows = [
            dict(row)
            for row in conn.execute(
                f"""
                WITH ranked AS (
                    SELECT m.id, m.water_body_id, m.property_key, m.value, m.unit_raw,
                           m.value_si, m.unit_si, m.time_start, m.time_end,
                           m.time_precision, m.page_no, m.quote_span,
                           m.extraction_method, m.confidence, m.paper_id,
                           a.title, j.short_name, a.pdf_url, a.oai_identifier,
                           ROW_NUMBER() OVER (
                               PARTITION BY m.water_body_id, m.property_key
                               ORDER BY m.time_start, m.id
                           ) AS rn
                    FROM measurements m
                    JOIN articles a ON a.id = m.paper_id
                    JOIN journals j ON j.id = a.journal_id
                    WHERE m.measurement_kind = 'observation'
                      AND m.water_body_id IN ({marks})
                      AND m.property_key IN ({property_marks})
                      AND (
                          m.time_start IS NULL
                          OR CAST(substr(m.time_start, 1, 4) AS INTEGER) <= 2026
                      )
                      AND (
                          (m.property_key = 'temperature' AND m.unit_si = '°C')
                          OR (m.property_key = 'ph' AND m.unit_si = '')
                          OR (m.property_key = 'conductivity' AND m.unit_si = 'mS/cm')
                          OR (m.property_key = 'dissolved_oxygen' AND m.unit_si = 'g/m³')
                          OR (m.property_key = 'volume' AND m.unit_si = 'm³')
                          OR (m.property_key = 'flow' AND m.unit_si = 'm³/s')
                          OR (m.property_key = 'precipitation' AND m.unit_si = 'mm/yıl')
                          OR (m.property_key = 'salinity' AND m.unit_si IN ('‰', 'mS/cm'))
                          OR (m.property_key = 'depth' AND m.unit_si = 'm')
                      )
                )
                SELECT id, water_body_id, property_key, value, unit_raw, value_si,
                       unit_si, time_start, time_end, time_precision, page_no,
                       quote_span, extraction_method, confidence, paper_id, title,
                       short_name, pdf_url, oai_identifier
                FROM ranked
                WHERE rn <= 8
                ORDER BY water_body_id, property_key, time_start, id
                """,
                (*body_ids, *_PROPERTIES),
            )
        ]
    finally:
        conn.close()
    rows = [
        row
        for row in rows
        if _plausible(row)
        and not (
            row["property_key"] == "depth"
            and row["unit_raw"].lower() not in {"m", "metre", "metreden", "meters"}
        )
    ]
    for row in rows:
        row["source_url"] = _source_url(row)
    return {
        "snapshot_sha256": snapshot_sha256,
        "source_db": "cachy:HydroIndex-production",
        "bodies": bodies,
        "measurements": rows,
    }


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--snapshot-sha256", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    fixture = build_fixture(args.db, args.snapshot_sha256)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    temporary.write_text(
        json.dumps(fixture, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(output)
    print(json.dumps({"output": str(output), "measurements": len(fixture["measurements"])}))


if __name__ == "__main__":
    main()
