"""Pure PNG codec, raster window sampling and terrain/grid derivations for twins.

GeoTIFF windows are read with rasterio (BSD-3-Clause) only for the requested
grid; no full-resolution raster is ever loaded into memory. Grid arrays are
north-to-south rows and west-to-east columns in EPSG:4326.
"""

from __future__ import annotations

import base64
import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize, shapes
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.windows import from_bounds
from scipy import ndimage

from hydroindex_geometry.twin_model import WORLDCOVER_LABELS

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True, slots=True)
class GridGeometry:
    """Regular lon/lat grid covering a padded lake bounding box."""

    west: float
    south: float
    east: float
    north: float
    width: int
    height: int
    center_lat: float

    @property
    def dx_deg(self) -> float:
        return (self.east - self.west) / self.width

    @property
    def dy_deg(self) -> float:
        return (self.north - self.south) / self.height

    @property
    def lon_edges(self) -> np.ndarray:
        return self.west + np.arange(self.width + 1, dtype=np.float64) * self.dx_deg

    @property
    def lat_edges(self) -> np.ndarray:
        return self.north - np.arange(self.height + 1, dtype=np.float64) * self.dy_deg

    @property
    def lon_centers(self) -> np.ndarray:
        return self.west + (np.arange(self.width, dtype=np.float64) + 0.5) * self.dx_deg

    @property
    def lat_centers(self) -> np.ndarray:
        return self.north - (np.arange(self.height, dtype=np.float64) + 0.5) * self.dy_deg

    @property
    def dx_m(self) -> float:
        return (
            self.dx_deg
            * (math.pi / 180.0)
            * EARTH_RADIUS_M
            * math.cos(math.radians(self.center_lat))
        )

    @property
    def dy_m(self) -> float:
        return self.dy_deg * (math.pi / 180.0) * EARTH_RADIUS_M

    @property
    def cell_area_m2(self) -> float:
        return self.dx_m * self.dy_m

    @property
    def transform(self):
        return from_origin(self.west, self.north, self.dx_deg, self.dy_deg)

    @property
    def bbox(self) -> list[float]:
        return [
            round(self.west, 6),
            round(self.south, 6),
            round(self.east, 6),
            round(self.north, 6),
        ]

    def cell_center(self, row: int, col: int) -> tuple[float, float]:
        """Return (lon, lat) for an integer grid cell."""
        return (
            self.west + (col + 0.5) * self.dx_deg,
            self.north - (row + 0.5) * self.dy_deg,
        )

    def lonlat_at(self, x: float, y: float) -> tuple[float, float]:
        """Convert continuous grid coordinates (x=col, y=row) to lon/lat."""
        return (
            self.west + (x + 0.5) * self.dx_deg,
            self.north - (y + 0.5) * self.dy_deg,
        )

    def grid_at(self, lon: float, lat: float) -> tuple[float, float]:
        """Convert lon/lat to continuous grid coordinates (x=col, y=row)."""
        return (
            (lon - self.west) / self.dx_deg - 0.5,
            (self.north - lat) / self.dy_deg - 0.5,
        )


def build_grid(bbox: list[float], center_lat: float, max_dim: int = 128) -> GridGeometry:
    """Build a bounded square-cell grid from a padded lon/lat bbox."""
    west, south, east, north = (float(v) for v in bbox)
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError(f"invalid grid bbox: {bbox}")
    width_m = (
        (east - west) * (math.pi / 180.0) * EARTH_RADIUS_M * math.cos(math.radians(center_lat))
    )
    height_m = (north - south) * (math.pi / 180.0) * EARTH_RADIUS_M
    if width_m <= 0 or height_m <= 0:
        raise ValueError("grid bbox must have positive extent")
    if width_m >= height_m:
        width = max_dim
        height = max(32, min(max_dim, round(max_dim * height_m / width_m)))
    else:
        height = max_dim
        width = max(32, min(max_dim, round(max_dim * width_m / height_m)))
    return GridGeometry(west, south, east, north, width, height, center_lat)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def encode_png(array: np.ndarray, *, bit_depth: int | None = None) -> bytes:
    """Encode a 2-D uint8/uint16 array as an 8/16-bit grayscale PNG (filter 0)."""
    arr = np.asarray(array)
    if arr.ndim != 2:
        raise ValueError("PNG grid must be 2-D")
    if arr.dtype not in (np.uint8, np.uint16):
        raise ValueError(f"unsupported PNG dtype: {arr.dtype}")
    depth = bit_depth or (8 if arr.dtype == np.uint8 else 16)
    if depth == 8:
        if arr.dtype != np.uint8:
            raise ValueError("8-bit PNG requires uint8")
        raw_rows = arr
    elif depth == 16:
        if arr.dtype != np.uint16:
            raise ValueError("16-bit PNG requires uint16")
        raw_rows = arr.astype(">u2", copy=False)
    else:
        raise ValueError("only 8/16-bit grayscale PNG is supported")
    height, width = arr.shape
    scanlines = bytearray()
    for row in raw_rows:
        scanlines.append(0)
        scanlines.extend(row.tobytes())
    header = struct.pack(">IIBBBBB", width, height, depth, 0, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(scanlines), 9))
        + _png_chunk(b"IEND", b"")
    )


def decode_png(data: bytes) -> np.ndarray:
    """Decode an 8/16-bit grayscale PNG produced by :func:`encode_png`."""
    if data[:8] != PNG_SIGNATURE:
        raise ValueError("not a PNG file")
    pos = 8
    width = height = depth = 0
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos : pos + 4])[0]
        tag = data[pos + 4 : pos + 8]
        payload = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            width, height, depth, color, comp, filt, interlace = struct.unpack(">IIBBBBB", payload)
            if color != 0 or comp != 0 or filt != 0 or interlace != 0:
                raise ValueError("only non-interlaced grayscale PNG is supported")
            if depth not in (8, 16):
                raise ValueError(f"unsupported PNG bit depth: {depth}")
        elif tag == b"IDAT":
            idat.extend(payload)
        elif tag == b"IEND":
            break
    if width <= 0 or height <= 0:
        raise ValueError("PNG header missing")
    raw = zlib.decompress(bytes(idat))
    bpp = 1 if depth == 8 else 2
    stride = width * bpp
    expected = (stride + 1) * height
    if len(raw) != expected:
        raise ValueError("PNG scanline length mismatch")
    rows = np.frombuffer(raw, dtype=np.uint8).reshape(height, stride + 1)
    if np.any(rows[:, 0] != 0):
        raise ValueError("only PNG filter type 0 is supported")
    pixels = rows[:, 1:]
    if depth == 8:
        return pixels.copy()
    return pixels.copy().view(">u2").reshape(height, width).astype(np.uint16)


def encode_grid_b64(array: np.ndarray) -> str:
    """Return base64 PNG bytes for a quantized grid."""
    return base64.b64encode(encode_png(array)).decode("ascii")


def decode_grid_b64(data: str) -> np.ndarray:
    """Decode base64 PNG bytes into a grid array."""
    return decode_png(base64.b64decode(data, validate=True))


def _tile_paths_exist(tile_paths: list[Path]) -> None:
    for path in tile_paths:
        if not path.is_file():
            raise FileNotFoundError(f"raster tile missing: {path}")


def sample_mosaic(
    tile_paths: list[Path],
    grid: GridGeometry,
    *,
    resampling: str = "bilinear",
    fill_value: int | float = 0,
) -> np.ndarray:
    """Window-resample one or more EPSG:4326 tiles onto ``grid``."""
    _tile_paths_exist(tile_paths)
    mode = Resampling.bilinear if resampling == "bilinear" else Resampling.nearest
    dtype = np.float32 if resampling == "bilinear" else np.uint8
    out = np.full((grid.height, grid.width), fill_value, dtype=dtype)
    covered = np.zeros((grid.height, grid.width), dtype=bool)
    lons = grid.lon_centers
    lats = grid.lat_centers
    lon_edges = grid.lon_edges
    lat_edges = grid.lat_edges
    for tile_path in tile_paths:
        with rasterio.open(tile_path) as src:
            if src.crs is None or src.crs.to_string() != "EPSG:4326":
                raise ValueError(f"tile is not EPSG:4326: {tile_path}")
            left, bottom, right, top = (float(v) for v in src.bounds)
            cols = np.where((lons >= left) & (lons <= right))[0]
            rows = np.where((lats >= bottom) & (lats <= top))[0]
            if cols.size == 0 or rows.size == 0:
                continue
            c0, c1 = int(cols[0]), int(cols[-1])
            r0, r1 = int(rows[0]), int(rows[-1])
            west_e = max(float(lon_edges[c0]), left)
            east_e = min(float(lon_edges[c1 + 1]), right)
            north_e = min(float(lat_edges[r0]), top)
            south_e = max(float(lat_edges[r1 + 1]), bottom)
            if east_e <= west_e or north_e <= south_e:
                continue
            window = from_bounds(west_e, south_e, east_e, north_e, transform=src.transform)
            arr = src.read(
                1,
                window=window,
                out_shape=(r1 - r0 + 1, c1 - c0 + 1),
                resampling=mode,
                boundless=True,
                fill_value=fill_value,
            ).astype(dtype, copy=False)
            out[r0 : r1 + 1, c0 : c1 + 1] = arr
            covered[r0 : r1 + 1, c0 : c1 + 1] = True
    if not bool(covered.all()):
        missing = int((~covered).sum())
        raise ValueError(f"{missing} grid cells are not covered by raster tiles")
    return out


def inspect_globathy_raster(
    raster_path: Path,
    *,
    max_depth_limit_m: float = 3_000.0,
) -> dict[str, Any]:
    """Validate a GLOBathy depth GeoTIFF and report its physical raster metadata.

    GLOBathy rasters store depth in metres and use ``-9999`` as nodata; the
    sign is derived from the actual valid pixels instead of assumed. Mixed or
    zero-only rasters are rejected because they indicate a corrupt or wrong
    input.

    Args:
        raster_path: Path to a local GLOBathy GeoTIFF.
        max_depth_limit_m: Upper plausibility bound for normalized depth.

    Returns:
        Dictionary with CRS, nodata, resolution, pixel bounds and depth sign.

    Raises:
        FileNotFoundError: If the raster does not exist.
        ValueError: If CRS, nodata, pixel values or depth sign are invalid.
    """
    path = Path(raster_path)
    if not path.is_file():
        raise FileNotFoundError(f"GLOBathy raster missing: {path}")
    with rasterio.open(path) as src:
        if src.crs is None or src.crs.to_string() != "EPSG:4326":
            raise ValueError(f"GLOBathy raster is not EPSG:4326: {path}")
        if not all(math.isfinite(v) for v in src.bounds):
            raise ValueError(f"GLOBathy raster bounds are non-finite: {path}")
        raw_nodata = src.nodata
        sampled = src.read(1, masked=True)
        data = np.ma.getdata(sampled).astype(np.float64)
        data_mask = np.ma.getmaskarray(sampled)
        if raw_nodata is not None and math.isfinite(raw_nodata):
            data_mask = data_mask | (data == float(raw_nodata))
        valid = data[~data_mask]
        valid = valid[np.isfinite(valid)]
        if valid.size == 0:
            raise ValueError(f"GLOBathy raster has no valid pixels: {path}")
        if bool((valid >= 0.0).all()) and bool((valid > 0.0).any()):
            depth_sign = "positive"
            normalized = valid
        elif bool((valid <= 0.0).all()) and bool((valid < 0.0).any()):
            depth_sign = "negative"
            normalized = -valid
        else:
            raise ValueError(f"GLOBathy raster depth sign is mixed/ambiguous: {path}")
        if bool((normalized > max_depth_limit_m).any()):
            raise ValueError(
                f"GLOBathy depth exceeds plausible limit {max_depth_limit_m} m: "
                f"max={float(normalized.max())}"
            )
        return {
            "crs": src.crs.to_string(),
            "dtype": str(src.dtypes[0]),
            "nodata": None
            if raw_nodata is None or not math.isfinite(raw_nodata)
            else float(raw_nodata),
            "depth_sign": depth_sign,
            "depth_unit": "m",
            "raster_width": int(src.width),
            "raster_height": int(src.height),
            "resolution_deg": [
                round(float(src.res[0]), 10),
                round(float(src.res[1]), 10),
            ],
            "raster_min_m": round(float(normalized.min()), 4),
            "raster_max_m": round(float(normalized.max()), 4),
            "valid_pixel_count": int(valid.size),
            "nodata_pixel_count": int(data_mask.sum()),
        }


def sample_globathy_depth(
    raster_path: Path,
    grid: GridGeometry,
    water_mask: np.ndarray,
    *,
    depth_sign: str = "positive",
    max_depth_limit_m: float = 3_000.0,
) -> tuple[np.ndarray, float, dict[str, Any]]:
    """Sample a GLOBathy depth GeoTIFF onto the lake grid with strict validation.

    Validates CRS, finite extent, nodata and depth sign, rejects negative or
    implausibly deep values instead of clamping. Water cells whose centre lies
    outside the GLOBathy valid footprint (shoreline disagreement) are kept at
    0 modelled depth and counted in metadata; a raster with no valid water
    cells or nodata over most of the lake fails loudly. Land cells are 0.
    """
    path = Path(raster_path)
    if not path.is_file():
        raise FileNotFoundError(f"GLOBathy raster missing: {path}")
    water = np.asarray(water_mask, dtype=bool)
    if water.shape != (grid.height, grid.width):
        raise ValueError("water_mask shape does not match grid")
    if not bool(water.any()):
        raise ValueError("water_mask has no water cells")
    if depth_sign not in {"positive", "negative"}:
        raise ValueError(f"unsupported GLOBathy depth_sign: {depth_sign}")
    with rasterio.open(path) as src:
        if src.crs is None or src.crs.to_string() != "EPSG:4326":
            raise ValueError(f"GLOBathy raster is not EPSG:4326: {path}")
        if not all(math.isfinite(v) for v in src.bounds):
            raise ValueError(f"GLOBathy raster bounds are non-finite: {path}")
        src_bounds = src.bounds
        raw_nodata = src.nodata
        raster_meta = {
            "raster_width": int(src.width),
            "raster_height": int(src.height),
            "nodata": None
            if raw_nodata is None or not math.isfinite(raw_nodata)
            else float(raw_nodata),
            "source_bounds": [float(v) for v in src_bounds],
            "resolution_deg": [
                round(float(src.res[0]), 10),
                round(float(src.res[1]), 10),
            ],
            "depth_sign": depth_sign,
            "depth_unit": "m",
        }
        vrt_options: dict[str, Any] = {
            "crs": "EPSG:4326",
            "transform": grid.transform,
            "width": grid.width,
            "height": grid.height,
            "resampling": Resampling.bilinear,
            "dtype": "float64",
            "dst_nodata": float("nan"),
        }
        if raw_nodata is not None and math.isfinite(raw_nodata):
            vrt_options["src_nodata"] = float(raw_nodata)
        with WarpedVRT(src, **vrt_options) as vrt:
            sampled = vrt.read(1, masked=True).astype(np.float64)
            data_mask = np.ma.getmaskarray(sampled)
            values = np.ma.getdata(sampled).astype(np.float64)
    if values.shape != (grid.height, grid.width):
        raise ValueError("GLOBathy sample shape mismatch")
    invalid_water = water & (data_mask | ~np.isfinite(values))
    valid_water = water & ~invalid_water
    water_count = int(water.sum())
    invalid_count = int(invalid_water.sum())
    if not bool(valid_water.any()):
        raise ValueError(
            f"GLOBathy raster has nodata/non-finite values over all {water_count} water cells"
        )
    if invalid_count > water_count * 0.5:
        raise ValueError(
            f"GLOBathy raster has nodata/non-finite values over {invalid_count} of "
            f"{water_count} water cells; raster does not match the lake shoreline"
        )
    water_values = values[valid_water]
    if depth_sign == "negative":
        water_values = -water_values
    if bool((water_values < -1e-6).any()):
        raise ValueError("GLOBathy raster produced negative depth after sign normalization")
    water_values = np.where(water_values < 0.0, 0.0, water_values)
    if bool((~np.isfinite(water_values)).any()):
        raise ValueError("GLOBathy raster contains non-finite depth values")
    if bool((water_values > max_depth_limit_m).any()):
        raise ValueError(
            f"GLOBathy depth exceeds plausible limit {max_depth_limit_m} m: max={float(water_values.max())}"
        )
    depth = np.zeros((grid.height, grid.width), dtype=np.float64)
    depth[valid_water] = water_values
    max_depth_m = float(depth[valid_water].max())
    if not math.isfinite(max_depth_m) or max_depth_m <= 0.0:
        raise ValueError("GLOBathy raster has no positive depth over water cells")
    raster_meta["max_depth_m"] = round(max_depth_m, 4)
    raster_meta["nodata_water_cells"] = invalid_count
    raster_meta["valid_water_cells"] = int(valid_water.sum())
    return depth, max_depth_m, raster_meta


def terrain_metrics(elevation_m: np.ndarray, grid: GridGeometry) -> tuple[np.ndarray, np.ndarray]:
    """Return slope in degrees and downslope aspect azimuth (clockwise from north)."""
    elev = np.asarray(elevation_m, dtype=np.float64)
    d_row, d_col = np.gradient(elev)
    dz_deast = d_col / grid.dx_m
    dz_dnorth = -d_row / grid.dy_m
    slope = np.degrees(np.arctan(np.hypot(dz_deast, dz_dnorth)))
    aspect = (np.degrees(np.arctan2(-dz_deast, -dz_dnorth)) + 360.0) % 360.0
    aspect = np.where((slope < 1e-6) | ~np.isfinite(aspect), 0.0, aspect)
    return slope.astype(np.float64), aspect.astype(np.float64)


def shore_distance_m(water_mask: np.ndarray, grid: GridGeometry) -> np.ndarray:
    """Signed grid distance in meters to shoreline: positive land, negative water."""
    water = np.asarray(water_mask, dtype=bool)
    if water.all() or not water.any():
        return np.zeros(water.shape, dtype=np.float64)
    sampling = (grid.dy_m, grid.dx_m)
    land_to_water = ndimage.distance_transform_edt(~water, sampling=sampling)
    water_to_land = ndimage.distance_transform_edt(water, sampling=sampling)
    offset = 0.5 * (grid.dx_m + grid.dy_m) * 0.5
    land_dist = np.maximum(land_to_water - offset, 1e-3)
    water_dist = np.maximum(water_to_land - offset, 1e-3)
    # ADR suitability schema: positive on land, negative on water.
    return np.where(water, -water_dist, land_dist).astype(np.float64)


def model_bathymetry(
    water_mask: np.ndarray,
    shore_dist: np.ndarray,
    max_depth_m: float,
) -> tuple[np.ndarray, dict[str, float]]:
    """Build an explicit parabolic depth model from cited max depth and shore distance."""
    if not math.isfinite(max_depth_m) or max_depth_m <= 0:
        raise ValueError("max_depth_m must be positive")
    water = np.asarray(water_mask, dtype=bool)
    dist = np.abs(np.asarray(shore_dist, dtype=np.float64))
    if not water.any():
        raise ValueError("water mask has no cells")
    water_dist = dist[water]
    d_min = float(water_dist.min())
    d_max = float(water_dist.max())
    if d_max <= d_min:
        norm = np.ones_like(dist, dtype=np.float64)
    else:
        norm = np.clip((dist - d_min) / (d_max - d_min), 0.0, 1.0)
    depth = np.where(water, max_depth_m * (1.0 - (1.0 - norm) ** 2), 0.0)
    depth = np.where(water, np.maximum(depth, 0.0), 0.0)
    params = {
        "d_min_m": round(d_min, 3),
        "d_max_m": round(d_max, 3),
        "exponent": 2.0,
    }
    return depth.astype(np.float64), params


def depth_area_volume_curves(
    depth_m: np.ndarray,
    water_mask: np.ndarray,
    cell_area_m2: float,
    max_depth_m: float,
    levels: int = 21,
) -> dict[str, list[float]]:
    """Compute h-A-V curves from the modeled depth grid."""
    depth = np.asarray(depth_m, dtype=np.float64)
    water = np.asarray(water_mask, dtype=bool)
    grid_levels = np.linspace(0.0, float(max_depth_m), levels)
    areas: list[float] = []
    volumes: list[float] = []
    for level in grid_levels:
        areas.append(round(float(np.sum(water & (depth >= level)) * cell_area_m2), 1))
        volumes.append(
            round(float(np.sum(np.where(water, np.minimum(depth, level), 0.0)) * cell_area_m2), 1)
        )
    return {
        "depth_m": [round(float(level), 4) for level in grid_levels],
        "area_m2": areas,
        "volume_m3": volumes,
        "note": "area at depth z = water cells with depth >= z; volume = water volume from surface to depth z",
    }


def inspect_marine_raster(
    raster_path: Path,
    *,
    max_depth_limit_m: float = 12_000.0,
) -> dict[str, Any]:
    """Validate an elevation-sign marine bathymetry GeoTIFF and report metadata.

    EMODnet/ETOPO/GEBCO grids store elevation relative to sea level: negative
    values are ocean depth. The raster must be EPSG:4326, finite and contain
    at least one plausible ocean cell; values deeper than ``max_depth_limit_m``
    are rejected instead of clamped.

    Args:
        raster_path: Path to a local marine GeoTIFF.
        max_depth_limit_m: Upper plausibility bound for ocean depth.

    Returns:
        Dictionary with CRS, nodata, resolution, bounds, sign and depth range.

    Raises:
        FileNotFoundError: If the raster does not exist.
        ValueError: If CRS, extent or values are invalid.
    """
    path = Path(raster_path)
    if not path.is_file():
        raise FileNotFoundError(f"marine raster missing: {path}")
    with rasterio.open(path) as src:
        if src.crs is None or src.crs.to_string() != "EPSG:4326":
            raise ValueError(f"marine raster is not EPSG:4326: {path}")
        if not all(math.isfinite(v) for v in src.bounds):
            raise ValueError(f"marine raster bounds are non-finite: {path}")
        raw_nodata = src.nodata
        sampled = src.read(1, masked=True)
        data = np.ma.getdata(sampled).astype(np.float64)
        data_mask = np.ma.getmaskarray(sampled) | ~np.isfinite(data)
        if raw_nodata is not None and math.isfinite(raw_nodata):
            data_mask = data_mask | (data == float(raw_nodata))
        valid = data[~data_mask]
        if valid.size == 0:
            raise ValueError(f"marine raster has no valid pixels: {path}")
        ocean = valid[valid < 0.0]
        if ocean.size == 0:
            raise ValueError(f"marine raster has no negative ocean depths: {path}")
        max_depth = float(-ocean.min())
        if max_depth > max_depth_limit_m:
            raise ValueError(
                f"marine depth exceeds plausible limit {max_depth_limit_m} m: max={max_depth}"
            )
        return {
            "crs": src.crs.to_string(),
            "dtype": str(src.dtypes[0]),
            "nodata": None
            if raw_nodata is None or not math.isfinite(raw_nodata)
            else float(raw_nodata),
            "value_sign": "elevation_negative_ocean",
            "depth_unit": "m",
            "raster_width": int(src.width),
            "raster_height": int(src.height),
            "resolution_deg": [
                round(float(src.res[0]), 10),
                round(float(src.res[1]), 10),
            ],
            "source_bounds": [float(v) for v in src.bounds],
            "ocean_valid_pixel_count": int(ocean.size),
            "max_depth_m": round(max_depth, 4),
        }


def sample_marine_depth(
    raster_path: Path,
    grid: GridGeometry,
    water_mask: np.ndarray,
    *,
    max_depth_limit_m: float = 12_000.0,
) -> tuple[np.ndarray, float, dict[str, Any]]:
    """Sample negative-ocean marine bathymetry onto the grid with strict validation.

    Only water cells are used; positive/zero land elevations and nodata on
    water cells are counted as nodata-water cells. If every water cell is
    invalid or more than half are invalid the raster does not match the
    section mask and the build fails loudly instead of inventing depths.
    """
    path = Path(raster_path)
    if not path.is_file():
        raise FileNotFoundError(f"marine raster missing: {path}")
    water = np.asarray(water_mask, dtype=bool)
    if water.shape != (grid.height, grid.width):
        raise ValueError("water_mask shape does not match grid")
    if not bool(water.any()):
        raise ValueError("water_mask has no water cells")
    with rasterio.open(path) as src:
        if src.crs is None or src.crs.to_string() != "EPSG:4326":
            raise ValueError(f"marine raster is not EPSG:4326: {path}")
        if not all(math.isfinite(v) for v in src.bounds):
            raise ValueError(f"marine raster bounds are non-finite: {path}")
        raw_nodata = src.nodata
        raster_meta: dict[str, Any] = {
            "raster_width": int(src.width),
            "raster_height": int(src.height),
            "nodata": None
            if raw_nodata is None or not math.isfinite(raw_nodata)
            else float(raw_nodata),
            "source_bounds": [float(v) for v in src.bounds],
            "resolution_deg": [
                round(float(src.res[0]), 10),
                round(float(src.res[1]), 10),
            ],
            "value_sign": "elevation_negative_ocean",
            "depth_unit": "m",
        }
        vrt_options: dict[str, Any] = {
            "crs": "EPSG:4326",
            "transform": grid.transform,
            "width": grid.width,
            "height": grid.height,
            "resampling": Resampling.bilinear,
            "dtype": "float32",
            "dst_nodata": float("nan"),
        }
        if raw_nodata is not None and math.isfinite(raw_nodata):
            vrt_options["src_nodata"] = float(raw_nodata)
        with WarpedVRT(src, **vrt_options) as vrt:
            sampled = vrt.read(1, masked=True).astype(np.float64)
            data_mask = np.ma.getmaskarray(sampled)
            values = np.ma.getdata(sampled).astype(np.float64)
    if values.shape != (grid.height, grid.width):
        raise ValueError("marine raster sample shape mismatch")
    invalid_water = water & (data_mask | ~np.isfinite(values) | (values >= 0.0))
    valid_water = water & ~invalid_water
    water_count = int(water.sum())
    invalid_count = int(invalid_water.sum())
    if not bool(valid_water.any()):
        raise ValueError(
            f"marine raster has no negative ocean cells over any of {water_count} water cells"
        )
    if invalid_count > water_count * 0.5:
        raise ValueError(
            f"marine raster has nodata/land values over {invalid_count} of "
            f"{water_count} water cells; raster does not match the section mask"
        )
    depth_values = -values[valid_water]
    if bool((~np.isfinite(depth_values)).any()):
        raise ValueError("marine raster contains non-finite depth values")
    if bool((depth_values > max_depth_limit_m).any()):
        raise ValueError(
            f"marine depth exceeds plausible limit {max_depth_limit_m} m: "
            f"max={float(depth_values.max())}"
        )
    depth = np.zeros((grid.height, grid.width), dtype=np.float64)
    depth[valid_water] = depth_values
    max_depth_m = float(depth[valid_water].max())
    if not math.isfinite(max_depth_m) or max_depth_m <= 0.0:
        raise ValueError("marine raster has no positive depth over water cells")
    raster_meta["max_depth_m"] = round(max_depth_m, 4)
    raster_meta["nodata_water_cells"] = invalid_count
    raster_meta["valid_water_cells"] = int(valid_water.sum())
    return depth, max_depth_m, raster_meta


def mask_to_polygons(
    mask: np.ndarray,
    grid: GridGeometry,
    *,
    min_component_cells: int = 1,
    max_components: int = 24,
) -> list[dict[str, Any]]:
    """Vectorize a boolean water mask into real-pixel GeoJSON polygons.

    Connected components are ranked by cell count so tiny speckle is never
    allowed to bloat bundles or dominate shoreline geometry. Coordinates are
    WGS84 lon/lat from the grid transform.
    """
    water = np.asarray(mask, dtype=bool)
    if water.shape != (grid.height, grid.width):
        raise ValueError("water mask shape does not match grid")
    if not bool(water.any()):
        raise ValueError("cannot vectorize an empty water mask")
    labels, count = ndimage.label(water)
    if count == 0:
        raise ValueError("water mask has no connected components")
    sizes = ndimage.sum(water, labels, index=np.arange(1, count + 1))
    ranked = sorted(
        (
            (int(size), idx + 1)
            for idx, size in enumerate(sizes)
            if int(size) >= min_component_cells
        ),
        key=lambda item: (-item[0], item[1]),
    )[:max_components]
    geoms: list[dict[str, Any]] = []
    for _size, label_id in ranked:
        component = labels == label_id
        for shape, value in shapes(
            component.astype(np.uint8), mask=component, transform=grid.transform
        ):
            if int(value) != 1 and shape.get("type") != "Polygon":
                continue
            if shape.get("type") == "Polygon":
                geoms.append(shape)
    if not geoms:
        raise ValueError("water mask vectorization produced no polygons")
    return geoms


def iter_polygon_rings(
    geometries: list[dict[str, Any]],
) -> list[list[list[tuple[float, float]]]]:
    """Extract polygon rings (exterior + holes) from Polygon/MultiPolygon GeoJSON."""
    polygons: list[list[list[tuple[float, float]]]] = []
    for geom in geometries:
        gtype = geom.get("type")
        coords = geom.get("coordinates")
        if gtype == "Polygon" and isinstance(coords, list):
            polygons.append(
                [[(float(pt[0]), float(pt[1])) for pt in ring] for ring in coords if len(ring) >= 4]
            )
        elif gtype == "MultiPolygon" and isinstance(coords, list):
            for poly in coords:
                if isinstance(poly, list):
                    polygons.append(
                        [
                            [(float(pt[0]), float(pt[1])) for pt in ring]
                            for ring in poly
                            if len(ring) >= 4
                        ]
                    )
    return [poly for poly in polygons if poly and poly[0]]


def _ring_area(ring: list[tuple[float, float]]) -> float:
    area = 0.0
    for idx in range(len(ring) - 1):
        x0, y0 = ring[idx]
        x1, y1 = ring[idx + 1]
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5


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
    if abs(twice_area) < 1e-15:
        return ring[0]
    return cx / (3.0 * twice_area), cy / (3.0 * twice_area)


def polygon_bounds(
    polygons: list[list[list[tuple[float, float]]]],
) -> tuple[list[float], tuple[float, float], float]:
    """Return [west,south,east,north], largest-exterior centroid and total planar area deg^2."""
    if not polygons:
        raise ValueError("at least one and polygon is required")
    xs = [pt[0] for poly in polygons for ring in poly for pt in ring]
    ys = [pt[1] for poly in polygons for ring in poly for pt in ring]
    bbox = [min(xs), min(ys), max(xs), max(ys)]
    largest = max(polygons, key=lambda poly: _ring_area(poly[0]))
    centroid = _ring_centroid(largest[0])
    area = sum(_ring_area(poly[0]) - sum(_ring_area(h) for h in poly[1:]) for poly in polygons)
    return bbox, centroid, max(area, 0.0)


def rasterize_water_mask(geometries: list[dict[str, Any]], grid: GridGeometry) -> np.ndarray:
    """Rasterize real polygons onto the grid (1 = water, 0 = land)."""
    shapes = [(geom, 1) for geom in geometries if geom.get("type") in {"Polygon", "MultiPolygon"}]
    if not shapes:
        raise ValueError("no Polygon/MultiPolygon geometry to rasterize")
    mask = rasterize(
        shapes,
        out_shape=(grid.height, grid.width),
        transform=grid.transform,
        fill=0,
        all_touched=False,
        dtype=np.uint8,
    )
    if not bool(mask.any()):
        raise ValueError("shoreline mask is empty after rasterization")
    return mask.astype(bool)


def _douglas_peucker(
    points: list[tuple[float, float]], tolerance: float
) -> list[tuple[float, float]]:
    if len(points) <= 3:
        return points
    start, end = points[0], points[-1]
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    denom = dx * dx + dy * dy
    max_dist = -1.0
    index = 0
    for idx in range(1, len(points) - 1):
        px, py = points[idx]
        if denom <= 1e-18:
            dist = math.hypot(px - start[0], py - start[1])
        else:
            t = max(0.0, min(1.0, ((px - start[0]) * dx + (py - start[1]) * dy) / denom))
            dist = math.hypot(px - (start[0] + t * dx), py - (start[1] + t * dy))
        if dist > max_dist:
            max_dist = dist
            index = idx
    if max_dist > tolerance:
        left = _douglas_peucker(points[: index + 1], tolerance)
        right = _douglas_peucker(points[index:], tolerance)
        return left[:-1] + right
    return [start, end]


def _simplify_ring(ring: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    if len(ring) <= 4:
        return ring
    pts = list(ring)
    if pts[0] != pts[-1]:
        pts = [*pts, pts[0]]
    simplified = _douglas_peucker(pts, tolerance)
    if simplified[0] != simplified[-1]:
        simplified.append(simplified[0])
    return simplified


def compact_shoreline_geometry(
    polygons: list[list[list[tuple[float, float]]]], *, max_points: int = 700
) -> list[dict[str, Any]]:
    """Simplify polygon rings deterministically until total vertices fit budget."""
    tolerance = 0.0004
    for _ in range(12):
        compact: list[dict[str, Any]] = []
        total = 0
        for poly in polygons:
            exterior = _simplify_ring(poly[0], tolerance)
            if len(exterior) < 4:
                continue
            holes: list[list[list[float]]] = []
            for hole in poly[1:]:
                simplified_hole = _simplify_ring(hole, tolerance)
                if len(simplified_hole) >= 4:
                    holes.append([[round(x, 6), round(y, 6)] for x, y in simplified_hole])
                    total += len(simplified_hole)
            compact.append(
                {
                    "exterior": [[round(x, 6), round(y, 6)] for x, y in exterior],
                    "holes": holes,
                }
            )
            total += len(exterior)
        if total <= max_points:
            return compact
        tolerance *= 1.6
    return compact


def quantize_grid(
    values: np.ndarray, *, minimum: float, maximum: float, signed: bool = False
) -> tuple[np.ndarray, dict[str, float]]:
    """Quantize float values to uint16 with explicit min/step metadata."""
    arr = np.asarray(values, dtype=np.float64)
    if maximum < minimum:
        raise ValueError("maximum must be >= minimum")
    span = maximum - minimum
    step = max(0.001, math.ceil(span / 65535.0 * 1_000_000.0) / 1_000_000.0)
    quantized = np.clip(np.rint((arr - minimum) / step), 0, 65535).astype(np.uint16)
    if signed:
        raise ValueError("signed quantization metadata is not needed for non-negative ranges")
    return quantized, {"min_m": round(float(minimum), 4), "step_m": float(step)}


def dequantize_grid(quantized: np.ndarray, scale: dict[str, float]) -> np.ndarray:
    """Recover float values from a uint16 PNG grid and scale metadata."""
    return quantized.astype(np.float64) * float(scale["step_m"]) + float(scale["min_m"])


def worldcover_presentations(
    mask: np.ndarray,
) -> tuple[list[int], dict[str, str], dict[str, float]]:
    """Return sorted classes, labels and percentage coverage for a WorldCover grid."""
    values, counts = np.unique(mask, return_counts=True)
    total = int(mask.size)
    classes = [int(v) for v in values]
    labels: dict[str, str] = {}
    percentages: dict[str, float] = {}
    for code, count in zip(values, counts, strict=True):
        code_int = int(code)
        if code_int == 0:
            label = "nodata"
        else:
            label = WORLDCOVER_LABELS.get(code_int)
            if label is None:
                raise ValueError(f"unknown ESA WorldCover class code: {code_int}")
        labels[str(code_int)] = label
        percentages[str(code_int)] = round(100.0 * int(count) / total, 3)
    return classes, labels, percentages


__all__ = [
    "GridGeometry",
    "build_grid",
    "compact_shoreline_geometry",
    "decode_grid_b64",
    "decode_png",
    "dequantize_grid",
    "depth_area_volume_curves",
    "encode_grid_b64",
    "encode_png",
    "inspect_globathy_raster",
    "inspect_marine_raster",
    "iter_polygon_rings",
    "mask_to_polygons",
    "model_bathymetry",
    "polygon_bounds",
    "quantize_grid",
    "rasterize_water_mask",
    "sample_globathy_depth",
    "sample_marine_depth",
    "sample_mosaic",
    "shore_distance_m",
    "terrain_metrics",
    "worldcover_presentations",
]
