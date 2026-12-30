"""Imperative download/cache shell for the offline LakeTwinBundle builder.

Raw rasters and cached source copies live outside git (default
``~/.cache/hydroindex/twin``). Every cached input has a SHA-256 and retrieval
date recorded in ``sources.json`` so bundle provenance is reproducible.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import struct
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

DEM_BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"
WORLDCOVER_BASE_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com"
HYDROLAKES_URL = "https://data.hydrosheds.org/file/hydrolakes/HydroLAKES_polys_v10_shp.zip"
HYDROLAKES_ARCHIVE_KEY = "hydrolakes/HydroLAKES_polys_v10_shp.zip"
HYDROLAKES_INDEX_KEY = "hydrolakes/hydrolakes_tr_v10.jsonl"
HYDROLAKES_COUNTRY_FILTER = "Turkey"
GLOBATHY_DATASET_URL = "https://doi.org/10.6084/m9.figshare.13404635.v1"
GLOBATHY_FILE_URL = "https://ndownloader.figshare.com/files/28919850"
GLOBATHY_PAPER_DOI = "10.1038/s41597-022-01132-9"
GLOBATHY_PAPER_LICENSE = "CC-BY-4.0"
GLOBATHY_RASTER_KEY_PREFIX = "globathy/Hylak_"
GLOBATHY_SLICE_MANIFEST_KEY = "globathy/globathy-slice-manifest.json"
OSM_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
MARINE_WCS_URL = "https://ows.emodnet-bathymetry.eu/wcs"
MARINE_COVERAGE_ID = "emodnet__mean_2022"
MARINE_DATASET = "EMODnet Bathymetry DTM 2022 (mean depth, WCS bbox subset)"
MARINE_LICENSE = "CC-BY-4.0"
MARINE_ATTRIBUTION = (
    "© EMODnet Bathymetry Consortium (2022), EMODnet Digital Bathymetry (DTM 2022), "
    "European Marine Observation and Data Network (EMODnet); CC-BY-4.0"
)
HTTP_TIMEOUT_SECONDS = 120.0
DOWNLOAD_CHUNK_BYTES = 1024 * 1024

DATASET_LICENSES = {
    "dem": {
        "dataset": "Copernicus DEM GLO-30 (Cloud Optimized GeoTIFF)",
        "license": "Copernicus DEM license: free use with attribution",
        "resolution_m": 30.0,
        "attribution": (
            "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 "
            "provided under COPERNICUS by the European Union and ESA"
        ),
    },
    "worldcover": {
        "dataset": "ESA WorldCover 10m v200 2021",
        "license": "CC-BY-4.0",
        "resolution_m": 10.0,
        "attribution": (
            "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel "
            "data (2021) processed by ESA WorldCover consortium"
        ),
    },
    "hydrolakes": {
        "dataset": "HydroLAKES v1.0 lake polygons",
        "license": "CC-BY-4.0",
        "resolution_m": None,
        "attribution": (
            "Messager, M. L., Lehner, B., Grill, G., Nedeva, I., & Schmitt, O. "
            "(2016). Estimating the volume and age of water stored in global lakes "
            "using a geo-statistical approach. Nature Communications 7:13603. "
            "HydroLAKES v1.0, CC-BY-4.0."
        ),
    },
    "globathy_raster": {
        "dataset": "GLOBathy Bathymetry Rasters (v1)",
        "license": "CC0-1.0",
        "resolution_m": 30.0,
        "attribution": (
            "Khazaei, B., Read, L. K., Casali, M., Sampson, K. M., & Yates, D. N. "
            "(2022). GLOBathy, the global lakes bathymetry dataset. Scientific Data "
            "9:36. Paper CC-BY-4.0 (10.1038/s41597-022-01132-9); rasters CC0-1.0 "
            "(Figshare DOI 10.6084/m9.figshare.13404635.v1)."
        ),
    },
    "osm": {
        "dataset": "OpenStreetMap Nominatim water-body polygon",
        "license": "ODbL-1.0",
        "resolution_m": None,
        "attribution": "© OpenStreetMap contributors",
    },
    "osm_water": {
        "dataset": "OpenStreetMap Overpass water/wetland polygons",
        "license": "ODbL-1.0",
        "resolution_m": None,
        "attribution": "© OpenStreetMap contributors",
    },
    "marine_bathymetry": {
        "dataset": MARINE_DATASET,
        "license": MARINE_LICENSE,
        "resolution_m": 125.0,
        "attribution": MARINE_ATTRIBUTION,
    },
    "habitat_features": {
        "dataset": "HydroIndex reviewed habitat features (paper evidence)",
        "license": "Source-paper citations (HydroIndex reviewed extraction)",
        "resolution_m": None,
        "attribution": "HydroIndex reviewed habitat feature extraction",
    },
    "habitat_traits": {
        "dataset": "HydroIndex reviewed habitat traits (paper evidence)",
        "license": "Source-paper citations (HydroIndex reviewed extraction)",
        "resolution_m": None,
        "attribution": "HydroIndex reviewed habitat trait extraction",
    },
    "gbif": {
        "dataset": "GBIF occurrence records (spatial-gated by HydroIndex)",
        "license": "CC0-1.0 / CC-BY-4.0",
        "resolution_m": None,
        "attribution": "GBIF occurrence records (CC0/CC-BY)",
    },
}


def default_cache_dir() -> Path:
    """Return the default out-of-repo twin cache directory."""
    configured = os.environ.get("HYDROINDEX_TWIN_CACHE")
    if configured:
        return Path(configured).expanduser()
    return Path.home() / ".cache" / "hydroindex" / "twin"


def utc_now_iso() -> str:
    """Return the current UTC timestamp in compact ISO-8601 form."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path: Path) -> str:
    """Return the streaming SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(DOWNLOAD_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def dem_tile_key(tile: str) -> str:
    """Return the cache key for a Copernicus DEM tile name (e.g. N38_00_E042_00)."""
    return f"dem/Copernicus_DSM_COG_10_{tile}_DEM.tif"


def dem_tile_url(tile: str) -> str:
    """Return the verified public HTTPS URL for a Copernicus DEM GLO-30 tile."""
    name = f"Copernicus_DSM_COG_10_{tile}_DEM"
    return f"{DEM_BASE_URL}/{name}/{name}.tif"


def worldcover_tile_key(tile: str) -> str:
    """Return the cache key for an ESA WorldCover tile name (e.g. N36E030)."""
    return f"worldcover/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"


def worldcover_tile_url(tile: str) -> str:
    """Return the verified public HTTPS URL for an ESA WorldCover 10m tile."""
    return f"{WORLDCOVER_BASE_URL}/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"


def globathy_raster_key(hylak_id: int) -> str:
    """Return the cache key for one GLOBathy depth raster (matched by Hylak_id)."""
    return f"{GLOBATHY_RASTER_KEY_PREFIX}{int(hylak_id)}.tif"


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Return great-circle distance in metres between two WGS84 points."""
    radius = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(max(0.0, a))))


def _normalize_lake_name(value: str) -> str:
    folded = (
        value.strip()
        .lower()
        .replace("ı", "i")
        .replace("İ", "i")
        .replace("ş", "s")
        .replace("Ş", "s")
        .replace("ğ", "g")
        .replace("Ğ", "g")
        .replace("ü", "u")
        .replace("Ü", "u")
        .replace("ö", "o")
        .replace("Ö", "o")
        .replace("ç", "c")
        .replace("Ç", "c")
    )
    tokens = [token for token in folded.replace("-", " ").split() if token]
    while tokens and tokens[-1] in {"golu", "gol", "lake", "lakes"}:
        tokens.pop()
    return " ".join(tokens)


def _signed_ring_area(ring: list[tuple[float, float]]) -> float:
    total = 0.0
    for idx in range(len(ring) - 1):
        x0, y0 = ring[idx]
        x1, y1 = ring[idx + 1]
        total += x0 * y1 - x1 * y0
    return total * 0.5


def _ring_centroid(ring: list[tuple[float, float]]) -> tuple[float, float]:
    twice_area = 0.0
    cx = cy = 0.0
    for idx in range(len(ring) - 1):
        x0, y0 = ring[idx]
        x1, y1 = ring[idx + 1]
        cross = x0 * y1 - x1 * y0
        twice_area += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(twice_area) < 1e-18:
        return ring[0]
    return cx / (3.0 * twice_area), cy / (3.0 * twice_area)


def _parse_dbf_fields(handle: Any) -> tuple[int, int, list[tuple[str, str, int, int]], int]:
    header = handle.read(32)
    if len(header) < 32:
        raise ValueError("truncated DBF header")
    num_records = struct.unpack("<I", header[4:8])[0]
    header_len = struct.unpack("<H", header[8:10])[0]
    record_len = struct.unpack("<H", header[10:12])[0]
    if header_len < 33:
        raise ValueError("invalid DBF header length")
    field_block = handle.read(header_len - 32)
    if len(field_block) != header_len - 32:
        raise ValueError("truncated DBF field descriptors")
    fields: list[tuple[str, str, int, int]] = []
    offset = 1
    pos = 0
    while pos + 32 <= len(field_block) and field_block[pos] != 0x0D:
        raw = field_block[pos : pos + 32]
        name = raw[:11].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        ftype = chr(raw[11])
        length = raw[16]
        decimals = raw[17]
        fields.append((name, ftype, length, decimals))
        offset += length
        pos += 32
    if not fields:
        raise ValueError("DBF has no field descriptors")
    return num_records, record_len, fields, offset


def _decode_dbf_value(raw: bytes, ftype: str, decimals: int) -> Any:
    text = raw.decode("latin1", errors="replace").strip().strip("\x00")
    if not text:
        return None
    if ftype in {"N", "F"}:
        try:
            if decimals == 0 and "." not in text:
                return int(text)
            return float(text)
        except ValueError:
            return None
    return text


def _parse_shapefile_polygon(content: bytes) -> dict[str, Any]:
    if len(content) < 44:
        raise ValueError("truncated shapefile polygon record")
    shape_type = struct.unpack_from("<i", content, 0)[0]
    if shape_type == 0:
        raise ValueError("empty shapefile polygon record")
    if shape_type not in (5, 15, 25):
        raise ValueError(f"unsupported shapefile shape type: {shape_type}")
    num_parts, num_points = struct.unpack_from("<ii", content, 36)
    if num_parts <= 0 or num_points < 4:
        raise ValueError("invalid shapefile polygon ring dimensions")
    parts = list(struct.unpack_from(f"<{num_parts}i", content, 44))
    points_offset = 44 + 4 * num_parts
    if len(content) < points_offset + 16 * num_points:
        raise ValueError("truncated shapefile polygon points")
    points = [
        struct.unpack_from("<dd", content, points_offset + 16 * idx) for idx in range(num_points)
    ]
    rings: list[list[tuple[float, float]]] = []
    for part_idx, start in enumerate(parts):
        end = parts[part_idx + 1] if part_idx + 1 < num_parts else num_points
        ring = [(float(x), float(y)) for x, y in points[start:end]]
        if len(ring) < 4:
            continue
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        if not all(math.isfinite(x) and -180 <= x <= 180 for x, _ in ring) or not all(
            math.isfinite(y) and -90 <= y <= 90 for _, y in ring
        ):
            raise ValueError("shapefile polygon coordinate out of WGS84 range")
        rings.append(ring)
    if not rings:
        raise ValueError("shapefile polygon has no valid rings")
    exteriors = [ring for ring in rings if _signed_ring_area(ring) < 0]
    holes = [ring for ring in rings if _signed_ring_area(ring) >= 0]
    if not exteriors:
        largest = max(rings, key=lambda ring: abs(_signed_ring_area(ring)))
        exteriors = [largest]
        holes = [ring for ring in rings if ring is not largest]
    polygons = [[ring, *holes] for ring in exteriors]
    if len(polygons) == 1:
        geometry: dict[str, Any] = {
            "type": "Polygon",
            "coordinates": [[[round(x, 7), round(y, 7)] for x, y in ring] for ring in polygons[0]],
        }
    else:
        geometry = {
            "type": "MultiPolygon",
            "coordinates": [[[[round(x, 7), round(y, 7)] for x, y in ring] for ring in polygons]],
        }
    xs = [x for ring in rings for x, _ in ring]
    ys = [y for ring in rings for _, y in ring]
    total_area = sum(_signed_ring_area(ring) for ring in [*exteriors, *holes])
    cx = cy = 0.0
    for ring in [*exteriors, *holes]:
        area = _signed_ring_area(ring)
        rx, ry = _ring_centroid(ring)
        cx += rx * area
        cy += ry * area
    if abs(total_area) < 1e-18:
        cx, cy = _ring_centroid(exteriors[0])
    else:
        cx, cy = cx / total_area, cy / total_area
    return {
        "geometry": geometry,
        "bbox": [round(min(xs), 7), round(min(ys), 7), round(max(xs), 7), round(max(ys), 7)],
        "centroid": [round(cx, 7), round(cy, 7)],
    }


def build_hydrolakes_index(archive_path: Path, output_path: Path) -> int:
    """Filter an official HydroLAKES shapefile zip to Turkey and write JSONL index."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_name(output_path.name + ".tmp")
    records_written = 0
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        shp_name = next((n for n in names if n.lower().endswith(".shp")), None)
        shx_name = next((n for n in names if n.lower().endswith(".shx")), None)
        dbf_name = next((n for n in names if n.lower().endswith(".dbf")), None)
        if not (shp_name and shx_name and dbf_name):
            raise ValueError(f"HydroLAKES archive missing shp/shx/dbf members: {archive_path}")
        shx = archive.read(shx_name)
        if shx[:4] != b"\x00\x00\x27\x0a":
            raise ValueError(f"invalid shapefile index header: {shx_name}")
        shx_entries = (len(shx) - 100) // 8
        with (
            archive.open(dbf_name) as dbf,
            archive.open(shp_name) as shp,
            tmp.open("w", encoding="utf-8") as out,
        ):
            num_records, record_len, fields, _ = _parse_dbf_fields(dbf)
            if num_records > shx_entries:
                raise ValueError("DBF record count exceeds shapefile index entries")
            offsets: list[int] = []
            offset = 1
            for _, _, length, _ in fields:
                offsets.append(offset)
                offset += length
            if offset > record_len:
                raise ValueError("DBF field lengths exceed record length")
            country_idx = next(
                idx for idx, (name, _, _, _) in enumerate(fields) if name.lower() == "country"
            )
            c_off, c_len = offsets[country_idx], fields[country_idx][2]
            selected: list[tuple[int, dict[str, Any]]] = []
            for record_idx in range(num_records):
                raw = dbf.read(record_len)
                if len(raw) < record_len:
                    raise ValueError("truncated DBF record")
                if raw[:1] == b"*":
                    continue
                country = raw[c_off : c_off + c_len].decode("latin1", errors="replace").strip()
                if country != HYDROLAKES_COUNTRY_FILTER:
                    continue
                attrs: dict[str, Any] = {}
                for idx, (name, ftype, length, decimals) in enumerate(fields):
                    value = _decode_dbf_value(
                        raw[offsets[idx] : offsets[idx] + length], ftype, decimals
                    )
                    attrs[name.lower()] = value
                hylak_id = attrs.get("hylak_id")
                if not isinstance(hylak_id, int) or hylak_id <= 0:
                    raise ValueError(f"invalid Hylak_id in HydroLAKES record {record_idx + 1}")
                shx_pos = 100 + record_idx * 8
                shp_offset_words, content_words = struct.unpack(">II", shx[shx_pos : shx_pos + 8])
                shp.seek(shp_offset_words * 2)
                rec_header = shp.read(8)
                if len(rec_header) < 8:
                    raise ValueError("truncated shapefile record header")
                _rec_num, rec_len_words = struct.unpack(">II", rec_header)
                if rec_len_words != content_words:
                    raise ValueError("shapefile .shx/.shp length mismatch")
                content = shp.read(content_words * 2)
                if len(content) != content_words * 2:
                    raise ValueError("truncated shapefile record content")
                polygon = _parse_shapefile_polygon(content)
                selected.append(
                    (
                        hylak_id,
                        {
                            "hylak_id": hylak_id,
                            "lake_name": attrs.get("lake_name"),
                            "country": attrs.get("country"),
                            "lake_type": attrs.get("lake_type"),
                            "lake_area_km2": attrs.get("lake_area"),
                            "shore_len_km": attrs.get("shore_len"),
                            "shore_dev": attrs.get("shore_dev"),
                            "vol_total_km3": attrs.get("vol_total"),
                            "depth_avg_m": attrs.get("depth_avg"),
                            "elevation_m": attrs.get("elevation"),
                            "pour_lon": attrs.get("pour_long"),
                            "pour_lat": attrs.get("pour_lat"),
                            "geometry": polygon["geometry"],
                            "bbox": polygon["bbox"],
                            "centroid": polygon["centroid"],
                        },
                    )
                )
            for _hylak_id, entry in sorted(selected, key=lambda item: item[0]):
                out.write(
                    json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                )
                out.write("\n")
                records_written += 1
    if records_written == 0:
        tmp.unlink(missing_ok=True)
        raise ValueError("HydroLAKES filter produced zero features")
    tmp.replace(output_path)
    return records_written


class HydrolakesIndex:
    """Local read-only HydroLAKES lookup by Hylak_id, name and centroid."""

    def __init__(self, entries: list[dict[str, Any]], entry_metadata: dict[str, Any]):
        self.entries = entries
        self.metadata = entry_metadata
        self._by_id: dict[int, dict[str, Any]] = {}
        for entry in entries:
            hylak_id = int(entry["hylak_id"])
            if hylak_id in self._by_id:
                raise ValueError(f"duplicate Hylak_id in HydroLAKES index: {hylak_id}")
            self._by_id[hylak_id] = entry

    @classmethod
    def from_path(cls, path: Path, metadata: dict[str, Any]) -> HydrolakesIndex:
        entries: list[dict[str, Any]] = []
        with Path(path).open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, start=1):
                text = line.strip()
                if not text:
                    continue
                try:
                    entry = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"invalid HydroLAKES index line {line_no}: {exc}") from exc
                if not isinstance(entry, dict):
                    raise ValueError(f"HydroLAKES index line {line_no} must be an object")
                for field in ("hylak_id", "geometry", "bbox", "centroid", "lake_name"):
                    if field not in entry:
                        raise ValueError(f"HydroLAKES index line {line_no} missing {field}")
                entries.append(entry)
        return cls(entries, metadata)

    def lookup_by_hylak_id(self, hylak_id: int) -> dict[str, Any]:
        """Return the HydroLAKES feature for an exact Hylak_id."""
        value = int(hylak_id)
        if value not in self._by_id:
            raise LookupError(f"HydroLAKES Hylak_id not in local index: {value}")
        return self._by_id[value]

    def candidates_by_centroid(
        self, lon: float, lat: float, *, max_distance_m: float = 25_000.0
    ) -> list[tuple[dict[str, Any], float]]:
        """Return features sorted by centroid distance within the threshold."""
        if not (math.isfinite(lon) and math.isfinite(lat)):
            raise ValueError("centroid lookup requires finite lon/lat")
        scored: list[tuple[dict[str, Any], float]] = []
        for entry in self.entries:
            cx, cy = entry["centroid"]
            distance = haversine_m(float(lon), float(lat), float(cx), float(cy))
            if distance <= max_distance_m:
                scored.append((entry, distance))
        scored.sort(key=lambda item: (item[1], int(item[0]["hylak_id"])))
        return scored

    def lookup_by_centroid(
        self, lon: float, lat: float, *, max_distance_m: float = 25_000.0
    ) -> tuple[dict[str, Any], float]:
        """Return the nearest feature within threshold or raise LookupError."""
        scored = self.candidates_by_centroid(lon, lat, max_distance_m=max_distance_m)
        if not scored:
            raise LookupError(
                f"no HydroLAKES feature within {max_distance_m} m of ({lon:.5f}, {lat:.5f})"
            )
        return scored[0]

    def lookup_by_name(
        self,
        name: str,
        *,
        lon: float | None = None,
        lat: float | None = None,
        max_distance_m: float = 25_000.0,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Match normalized lake name, optionally disambiguated by centroid."""
        target = _normalize_lake_name(name)
        if not target:
            raise ValueError("HydroLAKES name lookup requires a non-blank name")
        matches = [
            entry
            for entry in self.entries
            if _normalize_lake_name(str(entry.get("lake_name") or "")) == target
        ]
        if not matches:
            raise LookupError(f"HydroLAKES lake name not in local index: {name}")
        scored: list[tuple[float, dict[str, Any]]] = []
        for entry in matches:
            if lon is not None and lat is not None:
                cx, cy = entry["centroid"]
                distance = haversine_m(float(lon), float(lat), float(cx), float(cy))
                if distance > max_distance_m:
                    continue
                scored.append((distance, entry))
            else:
                scored.append((0.0, entry))
        if not scored:
            raise LookupError(
                f"HydroLAKES name match '{name}' is farther than {max_distance_m} m from centroid"
            )
        scored.sort(key=lambda item: (item[0], int(item[1]["hylak_id"])))
        distance, entry = scored[0]
        return entry, {
            "match_method": "hydrolakes_name_centroid"
            if lon is not None and lat is not None
            else "hydrolakes_name",
            "confidence": 0.95 if lon is not None and lat is not None else 0.85,
            "distance_m": round(distance, 1),
        }

    def match(
        self,
        name: str,
        lon: float,
        lat: float,
        *,
        max_distance_m: float = 25_000.0,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Resolve a DB lake by name+centroid first, then centroid fallback."""
        try:
            return self.lookup_by_name(name, lon=lon, lat=lat, max_distance_m=max_distance_m)
        except LookupError:
            entry, distance = self.lookup_by_centroid(lon, lat, max_distance_m=max_distance_m)
            return entry, {
                "match_method": "hydrolakes_centroid",
                "confidence": 0.9,
                "distance_m": round(distance, 1),
            }


def _ring_from_segment(segment: list[tuple[float, float]]) -> list[tuple[float, float]] | None:
    if len(segment) < 4:
        return None
    if segment[0] != segment[-1]:
        segment = [*segment, segment[0]]
    return segment


def _assemble_relation_rings(
    members: list[dict[str, Any]], role: str
) -> list[list[tuple[float, float]]]:
    segments: list[list[tuple[float, float]]] = []
    for member in members:
        if member.get("role") != role:
            continue
        geometry = member.get("geometry")
        if not isinstance(geometry, list):
            continue
        coords = [
            (float(pt["lon"]), float(pt["lat"]))
            for pt in geometry
            if isinstance(pt, dict) and "lon" in pt and "lat" in pt
        ]
        if len(coords) >= 2:
            segments.append(coords)
    rings: list[list[tuple[float, float]]] = []
    pending = list(segments)
    while pending:
        current = pending.pop(0)
        changed = True
        while changed and current[0] != current[-1]:
            changed = False
            for idx, segment in enumerate(pending):
                if current[-1] == segment[0]:
                    current = current + segment[1:]
                elif current[-1] == segment[-1]:
                    current = current + list(reversed(segment))[1:]
                elif current[0] == segment[-1]:
                    current = segment[:-1] + current
                elif current[0] == segment[0]:
                    current = list(reversed(segment))[:-1] + current
                else:
                    continue
                pending.pop(idx)
                changed = True
                break
        ring = _ring_from_segment(current)
        if ring is not None:
            rings.append(ring)
    return rings


def _point_in_ring(lon: float, lat: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    for idx in range(len(ring) - 1):
        x1, y1 = ring[idx]
        x2, y2 = ring[idx + 1]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def overpass_water_geojson(payload: dict[str, Any]) -> dict[str, Any]:
    """Convert an Overpass ``out geom`` JSON document to OSM water polygons."""
    features: list[dict[str, Any]] = []
    osm_ids: list[str] = []
    for element in payload.get("elements") or []:
        if not isinstance(element, dict):
            continue
        element_type = element.get("type")
        element_id = element.get("id")
        tags = element.get("tags") if isinstance(element.get("tags"), dict) else {}
        if element_type == "way":
            geometry = element.get("geometry")
            if not isinstance(geometry, list):
                continue
            coords = [
                (float(pt["lon"]), float(pt["lat"]))
                for pt in geometry
                if isinstance(pt, dict) and "lon" in pt and "lat" in pt
            ]
            ring = _ring_from_segment(coords)
            if ring is None:
                continue
            features.append(
                {
                    "type": "Feature",
                    "properties": {"osm_type": "way", "osm_id": element_id, **tags},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [[[round(x, 7), round(y, 7)] for x, y in ring]],
                    },
                }
            )
            osm_ids.append(f"way/{element_id}")
        elif element_type == "relation":
            members = element.get("members")
            if not isinstance(members, list):
                continue
            outers = _assemble_relation_rings(members, "outer")
            inners = _assemble_relation_rings(members, "inner")
            for outer in outers:
                holes = [
                    [[round(x, 7), round(y, 7)] for x, y in inner]
                    for inner in inners
                    if _point_in_ring(inner[0][0], inner[0][1], outer)
                ]
                features.append(
                    {
                        "type": "Feature",
                        "properties": {"osm_type": "relation", "osm_id": element_id, **tags},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [[round(x, 7), round(y, 7)] for x, y in outer],
                                *holes,
                            ],
                        },
                    }
                )
                osm_ids.append(f"relation/{element_id}")
    if not features:
        raise ValueError("Overpass query returned no closed OSM water polygons")
    return {
        "type": "FeatureCollection",
        "licence": "Data © OpenStreetMap contributors, ODbL 1.0. http://osm.org/copyright",
        "features": features,
        "source_osm_ids": sorted(set(osm_ids)),
    }


class TwinCache:
    """Persistent cache with a deterministic source metadata ledger."""

    def __init__(self, root: Path):
        self.root = Path(root).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.ledger_path = self.root / "sources.json"
        if self.ledger_path.is_file():
            payload = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError(f"cache ledger must be an object: {self.ledger_path}")
            self.ledger: dict[str, Any] = payload
        else:
            self.ledger = {}

    def save(self) -> None:
        """Atomically write the source ledger with stable formatting."""
        payload = json.dumps(self.ledger, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        tmp = self.ledger_path.with_name(self.ledger_path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self.ledger_path)

    def _record(self, key: str, metadata: dict[str, Any], digest: str, retrieved_at: str) -> dict:
        entry = {
            **metadata,
            "sha256": digest,
            "retrieved_at": retrieved_at,
        }
        self.ledger[key] = entry
        self.save()
        return {**entry, "key": key, "path": str(self.root / key)}

    def ensure_url(
        self,
        key: str,
        url: str,
        dataset_kind: str,
        *,
        offline: bool = False,
        retrieved_at: str | None = None,
    ) -> dict[str, Any]:
        """Ensure a remote tile exists in cache, downloading atomically if needed."""
        metadata = dict(DATASET_LICENSES[dataset_kind])
        metadata["source_url"] = url
        dest = self.root / key
        existing = self.ledger.get(key)
        if dest.is_file():
            digest = sha256_file(dest)
            if (
                isinstance(existing, dict)
                and existing.get("sha256")
                and existing["sha256"] != digest
            ):
                raise ValueError(
                    f"cached file checksum mismatch for {key}: ledger {existing['sha256']} != {digest}"
                )
            if isinstance(existing, dict) and existing.get("sha256") == digest:
                return {**existing, "key": key, "path": str(dest)}
            return self._record(key, metadata, digest, retrieved_at or utc_now_iso())
        if offline:
            raise FileNotFoundError(f"missing cached input (offline): {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        digest = hashlib.sha256()
        with httpx.stream(
            "GET", url, timeout=HTTP_TIMEOUT_SECONDS, follow_redirects=True
        ) as response:
            response.raise_for_status()
            with tmp.open("wb") as handle:
                for chunk in response.iter_bytes(chunk_size=DOWNLOAD_CHUNK_BYTES):
                    handle.write(chunk)
                    digest.update(chunk)
        tmp.replace(dest)
        final_digest = digest.hexdigest()
        return self._record(key, metadata, final_digest, retrieved_at or utc_now_iso())

    def ensure_local(
        self,
        key: str,
        source_path: Path,
        dataset_kind: str,
        *,
        source_url: str,
        retrieved_at: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Copy a local ignored artifact into cache (once) and record its metadata."""
        metadata = dict(DATASET_LICENSES[dataset_kind])
        metadata["source_url"] = source_url
        if extra:
            metadata.update(extra)
        dest = self.root / key
        existing = self.ledger.get(key)
        if not dest.is_file():
            source = Path(source_path)
            if not source.is_file():
                raise FileNotFoundError(f"missing local input: {source}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".tmp")
            shutil.copyfile(source, tmp)
            tmp.replace(dest)
        digest = sha256_file(dest)
        if isinstance(existing, dict) and existing.get("sha256") == digest:
            merged = {**existing, **metadata, "sha256": digest}
            if merged != existing:
                self.ledger[key] = merged
                self.save()
            return {**merged, "key": key, "path": str(dest)}
        return self._record(key, metadata, digest, retrieved_at or utc_now_iso())

    def ensure_hydrolakes_index(
        self, *, offline: bool = False, retrieved_at: str | None = None
    ) -> tuple[Path, dict[str, Any]]:
        """Return cached Turkey HydroLAKES index, building it from the official archive once."""
        index_path = self.root / HYDROLAKES_INDEX_KEY
        existing = self.ledger.get(HYDROLAKES_INDEX_KEY)
        if index_path.is_file() and isinstance(existing, dict) and existing.get("sha256"):
            digest = sha256_file(index_path)
            if existing["sha256"] != digest:
                raise ValueError(
                    f"HydroLAKES index checksum mismatch: ledger {existing['sha256']} != {digest}"
                )
            return index_path, {**existing, "key": HYDROLAKES_INDEX_KEY, "path": str(index_path)}
        if offline:
            raise FileNotFoundError(f"missing cached HydroLAKES index (offline): {index_path}")
        archive_entry = self.ensure_url(
            HYDROLAKES_ARCHIVE_KEY,
            HYDROLAKES_URL,
            "hydrolakes",
            offline=offline,
            retrieved_at=retrieved_at,
        )
        archive_path = Path(archive_entry["path"])
        count = build_hydrolakes_index(archive_path, index_path)
        digest = sha256_file(index_path)
        metadata = {
            **DATASET_LICENSES["hydrolakes"],
            "source_url": HYDROLAKES_URL,
            "source_archive_key": HYDROLAKES_ARCHIVE_KEY,
            "source_archive_sha256": archive_entry["sha256"],
            "country_filter": HYDROLAKES_COUNTRY_FILTER,
            "format": "hydrolakes-index-v1",
            "feature_count": count,
        }
        recorded = self._record(
            HYDROLAKES_INDEX_KEY,
            metadata,
            digest,
            retrieved_at or archive_entry["retrieved_at"],
        )
        return index_path, recorded

    def load_hydrolakes_index(self, *, offline: bool = False) -> HydrolakesIndex | None:
        """Load an existing cached HydroLAKES index without downloading when absent."""
        index_path = self.root / HYDROLAKES_INDEX_KEY
        entry = self.ledger.get(HYDROLAKES_INDEX_KEY)
        if not index_path.is_file():
            if offline or not isinstance(entry, dict):
                return None
            index_path, entry = self.ensure_hydrolakes_index(offline=False)
        if not isinstance(entry, dict) or not entry.get("sha256"):
            return None
        digest = sha256_file(index_path)
        if entry["sha256"] != digest:
            raise ValueError(
                f"HydroLAKES index checksum mismatch: ledger {entry['sha256']} != {digest}"
            )
        return HydrolakesIndex.from_path(index_path, entry)

    def cache_globathy_raster(
        self,
        hylak_id: int,
        source_path: Path,
        *,
        source_url: str = GLOBATHY_DATASET_URL,
        raw_archive_member: str | None = None,
        retrieved_at: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Cache one validated-in-advance GLOBathy depth raster keyed by Hylak_id."""
        key = globathy_raster_key(hylak_id)
        metadata = {
            "hylak_id": int(hylak_id),
            "dataset_license": "CC0-1.0",
            "paper_doi": GLOBATHY_PAPER_DOI,
            "paper_license": GLOBATHY_PAPER_LICENSE,
            "raw_archive_member": raw_archive_member or Path(source_path).name,
            "parser_version": "globathy-v1",
        }
        inspect_path = Path(source_path) if Path(source_path).is_file() else self.root / key
        if "depth_sign" not in metadata and inspect_path.is_file():
            from hydroindex_geometry.twin_raster import inspect_globathy_raster

            metadata.update(inspect_globathy_raster(inspect_path))
        if extra:
            metadata.update(extra)
        return self.ensure_local(
            key,
            Path(source_path),
            "globathy_raster",
            source_url=source_url,
            retrieved_at=retrieved_at,
            extra=metadata,
        )

    def register_globathy_slice(
        self,
        manifest_path: Path | None = None,
        *,
        retrieved_at: str | None = None,
    ) -> dict[str, Any]:
        """Verify a local GLOBathy slice manifest and register every raster offline.

        Reads ``globathy/globathy-slice-manifest.json``, validates every file's
        SHA-256, byte size and GeoTIFF metadata (CRS, nodata, depth sign and
        units), then records all verified entries in ``sources.json`` without
        any network access. All files are validated before the ledger is
        mutated, so a mismatch leaves the cache untouched and raises loudly.

        Args:
            manifest_path: Optional explicit path to the slice manifest.
            retrieved_at: Optional ISO timestamp override for ledger rows.

        Returns:
            Summary with verified/registered counts, total bytes and Hylak ids.

        Raises:
            FileNotFoundError: If the manifest or a listed raster is missing.
            ValueError: If any digest, size or raster metadata check fails.
        """
        from hydroindex_geometry.twin_raster import inspect_globathy_raster

        path = Path(manifest_path) if manifest_path else self.root / GLOBATHY_SLICE_MANIFEST_KEY
        if not path.is_file():
            raise FileNotFoundError(f"missing GLOBathy slice manifest: {path}")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise ValueError(f"GLOBathy slice manifest must be an object: {path}")
        files = manifest.get("files")
        if not isinstance(files, dict) or not files:
            raise ValueError(f"GLOBathy slice manifest has no files map: {path}")
        by_id: dict[int, tuple[str, dict[str, Any]]] = {}
        for filename, info in files.items():
            if not isinstance(info, dict):
                raise ValueError(f"GLOBathy manifest entry must be an object: {filename}")
            hylak_id = info.get("hylak_id")
            if not isinstance(hylak_id, int) or hylak_id <= 0:
                raise ValueError(f"invalid Hylak_id in GLOBathy manifest: {filename}")
            if filename != f"Hylak_{hylak_id}.tif":
                raise ValueError(f"GLOBathy manifest filename/Hylak_id mismatch: {filename}")
            if hylak_id in by_id:
                raise ValueError(f"duplicate Hylak_id in GLOBathy manifest: {hylak_id}")
            expected = str(info.get("sha256") or "").lower()
            if len(expected) != 64 or any(c not in "0123456789abcdef" for c in expected):
                raise ValueError(f"invalid SHA-256 in GLOBathy manifest for {filename}")
            by_id[hylak_id] = (filename, info)
        verified_at = retrieved_at or str(manifest.get("retrieved_at") or utc_now_iso())
        pending: list[tuple[str, int, dict[str, Any]]] = []
        total_bytes = 0
        for hylak_id in sorted(by_id):
            filename, info = by_id[hylak_id]
            raster_path = self.root / globathy_raster_key(hylak_id)
            if not raster_path.is_file():
                raise FileNotFoundError(
                    f"GLOBathy raster listed in manifest is missing: {raster_path}"
                )
            size = raster_path.stat().st_size
            if info.get("bytes") is not None and int(info["bytes"]) != size:
                raise ValueError(
                    f"GLOBathy raster byte size mismatch for {filename}: "
                    f"manifest {info['bytes']} != {size}"
                )
            digest = sha256_file(raster_path)
            expected = str(info["sha256"]).lower()
            if digest != expected:
                raise ValueError(
                    f"GLOBathy raster checksum mismatch for {filename}: manifest {expected} != {digest}"
                )
            key = globathy_raster_key(hylak_id)
            existing = self.ledger.get(key)
            if isinstance(existing, dict) and existing.get("sha256") not in (None, digest):
                raise ValueError(
                    f"cache ledger checksum mismatch for {key}: "
                    f"ledger {existing['sha256']} != {digest}"
                )
            inspected = inspect_globathy_raster(raster_path)
            metadata = {
                **DATASET_LICENSES["globathy_raster"],
                "source_url": str(manifest.get("source_url") or GLOBATHY_FILE_URL),
                "dataset_url": GLOBATHY_DATASET_URL,
                "doi": str(manifest.get("doi") or "10.6084/m9.figshare.13404635.v1"),
                "hylak_id": hylak_id,
                "dataset_license": "CC0-1.0",
                "paper_doi": GLOBATHY_PAPER_DOI,
                "paper_license": GLOBATHY_PAPER_LICENSE,
                "raw_archive_name": manifest.get("archive_name"),
                "raw_archive_member": info.get("archive_member"),
                "raw_archive_md5": manifest.get("archive_md5"),
                "raw_archive_bytes": manifest.get("archive_bytes"),
                "parser_version": "globathy-v1",
                **inspected,
                "sha256": digest,
                "retrieved_at": verified_at,
            }
            pending.append((key, hylak_id, metadata))
            total_bytes += size
        for key, _hylak_id, metadata in pending:
            self.ledger[key] = metadata
        self.save()
        return {
            "status": "registered",
            "manifest": str(path),
            "verified_count": len(pending),
            "registered_count": len(pending),
            "total_bytes": total_bytes,
            "hylak_ids": [item[1] for item in pending],
            "retrieved_at": verified_at,
        }

    def find_globathy_raster(self, hylak_id: int) -> dict[str, Any] | None:
        """Return a cached GLOBathy raster ledger entry for Hylak_id, if present."""
        key = globathy_raster_key(hylak_id)
        entry = self.ledger.get(key)
        if not isinstance(entry, dict):
            return None
        path = self.root / key
        if not path.is_file():
            raise FileNotFoundError(f"GLOBathy raster ledger entry missing file: {path}")
        digest = sha256_file(path)
        if entry.get("sha256") != digest:
            raise ValueError(
                f"GLOBathy raster checksum mismatch for {key}: ledger {entry.get('sha256')} != {digest}"
            )
        return {**entry, "key": key, "path": str(path)}

    def ensure_marine_bathymetry(
        self,
        section_id: int,
        bbox: list[float],
        *,
        offline: bool = False,
        retrieved_at: str | None = None,
    ) -> dict[str, Any]:
        """Ensure a small Turkey coastal EMODnet WCS bbox subset is cached.

        Only the declared shelf-section bbox is requested from the EMODnet
        Bathymetry WCS (DTM 2022 coverage); no global archive is downloaded.
        The GeoTIFF is validated for CRS/nodata/sign before the ledger entry is
        written with SHA-256, exact license and attribution.
        """
        west, south, east, north = (float(value) for value in bbox)
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError(f"invalid marine section bbox: {bbox}")
        key = f"marine/EMODnet_DTM2022_{int(section_id)}.tif"
        metadata = {
            **DATASET_LICENSES["marine_bathymetry"],
            "section_id": int(section_id),
            "coverage_id": MARINE_COVERAGE_ID,
            "bbox": [west, south, east, north],
            "match_method": "emodnet_wcs_bbox_subset",
            "source_url": MARINE_WCS_URL,
            "source_license": MARINE_LICENSE,
            "source_attribution": MARINE_ATTRIBUTION,
        }
        dest = self.root / key
        existing = self.ledger.get(key)
        if dest.is_file():
            digest = sha256_file(dest)
            if (
                isinstance(existing, dict)
                and existing.get("sha256")
                and existing["sha256"] != digest
            ):
                raise ValueError(
                    f"cached marine raster checksum mismatch for {key}: "
                    f"ledger {existing['sha256']} != {digest}"
                )
            if isinstance(existing, dict) and existing.get("sha256") == digest:
                return {**existing, "key": key, "path": str(dest)}
            from hydroindex_geometry.twin_raster import inspect_marine_raster

            metadata.update(inspect_marine_raster(dest))
            return self._record(key, metadata, digest, retrieved_at or utc_now_iso())
        if offline:
            raise FileNotFoundError(f"missing cached marine bathymetry (offline): {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        params = {
            "service": "WCS",
            "version": "2.0.1",
            "request": "GetCoverage",
            "coverageId": MARINE_COVERAGE_ID,
            "format": "image/tiff",
            "subset": [f"Long({west},{east})", f"Lat({south},{north})"],
            "subsettingCrs": "http://www.opengis.net/def/crs/EPSG/0/4326",
            "outputCrs": "http://www.opengis.net/def/crs/EPSG/0/4326",
        }
        with httpx.stream(
            "GET",
            MARINE_WCS_URL,
            params=params,
            timeout=HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
        ) as response:
            response.raise_for_status()
            with tmp.open("wb") as handle:
                for chunk in response.iter_bytes(chunk_size=DOWNLOAD_CHUNK_BYTES):
                    handle.write(chunk)
        from hydroindex_geometry.twin_raster import inspect_marine_raster

        try:
            inspected = inspect_marine_raster(tmp)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        tmp.replace(dest)
        metadata.update(inspected)
        digest = sha256_file(dest)
        full_url = str(response.url)
        metadata["request_url"] = full_url
        return self._record(key, metadata, digest, retrieved_at or utc_now_iso())

    def find_marine_bathymetry(self, section_id: int) -> dict[str, Any] | None:
        """Return a cached EMODnet marine raster ledger entry for a section id."""
        key = f"marine/EMODnet_DTM2022_{int(section_id)}.tif"
        entry = self.ledger.get(key)
        if not isinstance(entry, dict):
            return None
        path = self.root / key
        if not path.is_file():
            raise FileNotFoundError(f"marine raster ledger entry missing file: {path}")
        digest = sha256_file(path)
        if entry.get("sha256") != digest:
            raise ValueError(
                f"marine raster checksum mismatch for {key}: ledger {entry.get('sha256')} != {digest}"
            )
        return {**entry, "key": key, "path": str(path)}

    def ensure_osm_water_polygons(
        self,
        section_id: int,
        osm_file: str,
        bbox: list[float],
        *,
        offline: bool = False,
        retrieved_at: str | None = None,
    ) -> dict[str, Any]:
        """Ensure real OSM water/wetland polygons for a delta section are cached.

        Uses a bounded Overpass ``out geom`` query for the declared section
        bbox only. The resulting GeoJSON is cached under
        ``gold/geometry/<osm_file>`` with companion manifest and ledger row.
        """
        west, south, east, north = (float(value) for value in bbox)
        if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
            raise ValueError(f"invalid OSM water bbox: {bbox}")
        key = f"gold/geometry/{osm_file}"
        dest = self.root / key
        manifest_path = dest.with_name(dest.name.replace(".geojson", ".manifest.json"))
        existing = self.ledger.get(key)
        if dest.is_file() and isinstance(existing, dict) and existing.get("sha256"):
            digest = sha256_file(dest)
            if existing["sha256"] != digest:
                raise ValueError(
                    f"cached OSM water checksum mismatch for {key}: "
                    f"ledger {existing['sha256']} != {digest}"
                )
            return {**existing, "key": key, "path": str(dest)}
        if offline:
            raise FileNotFoundError(f"missing cached OSM water polygons (offline): {dest}")
        bbox_text = f"{south},{west},{north},{east}"
        overpass_query = (
            "[out:json][timeout:60];("
            f'way["natural"="water"]({bbox_text});'
            f'way["wetland"]({bbox_text});'
            f'way["natural"="wetland"]({bbox_text});'
            f'relation["natural"="water"]({bbox_text});'
            f'relation["wetland"]({bbox_text});'
            ");out geom;"
        )
        response = httpx.post(
            OSM_OVERPASS_URL,
            data={"data": overpass_query},
            headers={"User-Agent": "HydroIndex-twin-build/1.0"},
            timeout=HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
        )
        response.raise_for_status()
        geojson = overpass_water_geojson(response.json())
        geojson["section_bbox"] = [west, south, east, north]
        raw = (
            json.dumps(geojson, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n"
        ).encode("utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(dest)
        digest = sha256_file(dest)
        timestamp = retrieved_at or utc_now_iso()
        manifest = {
            "source_url": f"{OSM_OVERPASS_URL}?data={overpass_query}",
            "retrieved_at": timestamp,
            "source_sha256": digest,
            "attribution": "© OpenStreetMap contributors",
            "match_method": "spatial_join",
            "confidence": 0.85,
            "query": overpass_query,
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        metadata = {
            **DATASET_LICENSES["osm_water"],
            "source_url": OSM_OVERPASS_URL,
            "query": overpass_query,
            "section_bbox": [west, south, east, north],
            "match_method": "spatial_join",
            "confidence": 0.85,
        }
        return self._record(key, metadata, digest, timestamp)

    def db_retrieved_at(self) -> str:
        """Return the persisted retrieval timestamp for SQLite observation rows."""
        value = self.ledger.get("_db_snapshot", {}).get("retrieved_at")
        if isinstance(value, str) and value:
            return value
        stamp = utc_now_iso()
        self.ledger["_db_snapshot"] = {"retrieved_at": stamp}
        self.save()
        return stamp


__all__ = [
    "DATASET_LICENSES",
    "DEM_BASE_URL",
    "GLOBATHY_DATASET_URL",
    "GLOBATHY_FILE_URL",
    "GLOBATHY_PAPER_DOI",
    "GLOBATHY_PAPER_LICENSE",
    "GLOBATHY_SLICE_MANIFEST_KEY",
    "HYDROLAKES_ARCHIVE_KEY",
    "MARINE_ATTRIBUTION",
    "MARINE_COVERAGE_ID",
    "MARINE_DATASET",
    "MARINE_LICENSE",
    "MARINE_WCS_URL",
    "OSM_OVERPASS_URL",
    "HYDROLAKES_INDEX_KEY",
    "HYDROLAKES_URL",
    "WORLDCOVER_BASE_URL",
    "HydrolakesIndex",
    "TwinCache",
    "build_hydrolakes_index",
    "default_cache_dir",
    "dem_tile_key",
    "dem_tile_url",
    "globathy_raster_key",
    "haversine_m",
    "overpass_water_geojson",
    "sha256_file",
    "utc_now_iso",
    "worldcover_tile_key",
    "worldcover_tile_url",
]
