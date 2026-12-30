"""Write GeoParquet with explicit WKB geometry and license metadata.

Only 2D Point, LineString, Polygon and their multi variants are encoded. The
encoder is deliberately narrow: an unsupported token fails loudly instead of
writing an ambiguous geometry.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from hydroindex_geometry.model import GeometryRecord

_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_GEOMETRY_CODES = {
    "POINT": 1,
    "LINESTRING": 2,
    "POLYGON": 3,
    "MULTIPOINT": 4,
    "MULTILINESTRING": 5,
    "MULTIPOLYGON": 6,
}


def encode_wkb(wkt: str) -> bytes:
    """Encode narrow 2D WKT as little-endian WKB."""
    upper = wkt.strip().upper()
    kind_match = re.match(r"^(\w+)", upper)
    if not kind_match:
        raise ValueError("missing WKT geometry type")
    kind = kind_match.group(1)
    if kind not in _GEOMETRY_CODES:
        raise ValueError(f"unsupported geometry type: {kind}")
    if "MULTI" in kind:
        raise ValueError("multi geometries need explicit nested encoding")
    _, body = re.match(r"^(\w+)\s*\((.*)\)$", upper, re.DOTALL).groups()  # type: ignore[union-attr]
    text = body.replace("(", " ").replace(")", " ").replace(",", " ").split()
    numbers = []
    for index, token in enumerate(text):
        if not _NUMBER.fullmatch(token):
            raise ValueError(f"unexpected WKT token: {token}")
        if index % 2 == 0:
            numbers.append((float(token), float(text[index + 1])))
    header = struct.pack("<BI", 1, _GEOMETRY_CODES[kind])
    if kind == "POINT":
        if len(numbers) != 1:
            raise ValueError("point must have exactly one coordinate")
        return header + struct.pack("<dd", *numbers[0])
    payload = struct.pack("<I", len(numbers))
    for coordinate in numbers:
        payload += struct.pack("<dd", *coordinate)
    if kind == "POLYGON":
        # The narrow parser accepts one ring; holes require an explicit importer.
        return header + struct.pack("<I", 1) + payload
    return header + payload


def write_geoparquet(records: Iterable[GeometryRecord], output: Path) -> Path:
    """Write an atomically replaced GeoParquet file with deterministic rows."""
    rows = sorted(records, key=lambda row: (row.water_body_id, row.source_id))
    if not rows:
        raise ValueError("no geometry rows to write")
    schema = pa.schema(
        [
            ("water_body_id", pa.string()),
            ("source_id", pa.string()),
            ("license_id", pa.string()),
            ("attribution", pa.string()),
            ("source_sha256", pa.string()),
            ("geometry_type", pa.string()),
            ("geometry", pa.binary()),
            ("match_method", pa.string()),
            ("confidence", pa.float64()),
            ("bbox_west", pa.float64()),
            ("bbox_south", pa.float64()),
            ("bbox_east", pa.float64()),
            ("bbox_north", pa.float64()),
            ("review_status", pa.string()),
        ]
    )
    metadata = {
        b"geo": b'{"version":"1.1.0","primary_column":"geometry","columns":{"geometry":{"encoding":"WKB","geometry_types":["Point","LineString","Polygon"]}}}'
    }
    table = pa.Table.from_arrays(
        [
            pa.array([row.water_body_id for row in rows]),
            pa.array([row.source_id for row in rows]),
            pa.array([row.license_id for row in rows]),
            pa.array([row.attribution for row in rows]),
            pa.array([row.source_sha256 for row in rows]),
            pa.array([row.geometry_type for row in rows]),
            pa.array([encode_wkb(row.geometry_wkt) for row in rows]),
            pa.array([row.match_method for row in rows]),
            pa.array([row.confidence for row in rows]),
            pa.array([row.bbox[0] for row in rows]),
            pa.array([row.bbox[1] for row in rows]),
            pa.array([row.bbox[2] for row in rows]),
            pa.array([row.bbox[3] for row in rows]),
            pa.array([row.review_status for row in rows]),
        ],
        schema=schema,
    ).replace_schema_metadata(metadata)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".tmp")
    try:
        pq.write_table(table, temporary)
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


__all__ = ["encode_wkb", "write_geoparquet"]
