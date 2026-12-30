"""Licensed geometry metadata, gates and offline GeoParquet export."""

from hydroindex_geometry.gates import geometry_issues
from hydroindex_geometry.geoparquet import write_geoparquet
from hydroindex_geometry.importer import import_geojson_lines
from hydroindex_geometry.model import GeometryRecord
from hydroindex_geometry.sqlite_meta import CREATE_GEOMETRY_SQL

__all__ = [
    "CREATE_GEOMETRY_SQL",
    "GeometryRecord",
    "geometry_issues",
    "import_geojson_lines",
    "write_geoparquet",
]
