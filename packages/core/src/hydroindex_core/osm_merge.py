"""OSM staging merge: fragments -> canonical entities (tohum v2).

Groups staging rows by folded name into one entity per name: union bbox,
centroid, fragment count, and a crude bbox-area size proxy for ranking
same-name duplicates (e.g. six different ponds all named "Tuz Gölü").

Exclusions (grounded in the 17.219-row staging pull):
- GENERIC_NAMES: bare generics ("Dere" xN, "Çay", "Gölet" x117) identify
  nothing; matching them would fire on every stream/pond mention.
- INFRA_HINTS: "Sulama Kanalı" (200 frags), "HES Kanalı" (93),
  "yangın söndürme havuzu" (90) — infrastructure, out of scope
  (see kapsam doc: kanal/hendek excluded).
- FCLASS_OUT: canal/drain/ditch (waterways), dock/glacier (water_a).
"""

from __future__ import annotations

import sqlite3

from hydroindex_core.tr_fold import tr_fold

GENERIC_NAMES = frozenset(
    {
        "dere",
        "cay",
        "su",
        "gol",
        "golet",
        "nehir",
        "irmak",
        "deniz",
        "kanal",
        "havuz",
        "buyuk",
        "pool",
        # Placeholder/junk names found in the 18 Oct metadata audit
        # (folded exact match). These matched everywhere ("Baraj" 37
        # mentions, "Nadır" collides with the word "nadir" = rare) or
        # are not water bodies at all (fountains, piers, pools, track
        # fragments). Real but generic-word names (gölcük, bataklık,
        # azmak...) are NOT dropped here: match.GENERIC_BODY_NAMES
        # demotes them to mention-only.
        "baraj",
        "baraj golu",
        "sulak alan",
        "cesme",
        "kopru",
        "akvaryum",
        "swamp",
        "yapay gol",
        "krater golu",
        "gecici gol",
        "nadir",
        "turna",
        "aski",
        "road",
        "noah",
        "jakuzi",
        "fiskiyeler",
        "sadirvan",
        "selale",
        "campwolftrack",
        "firepond",
        "ententeich",
        "sukaypark",
        "rafting",
        "dere#1",
        "dere#2",
        "yaryalux",
        "birikinti",
    }
)

# Bulk names shorter than this are collision-prone ("*", ",", "Ark",
# "Göz", "Duş" all fired live). Hand seed is curated and exempt.
_MIN_BULK_NAME_LEN = 4

INFRA_HINTS = frozenset({"sulama", "hes", "yangin", "aritma", "icme", "depo"})

FCLASS_OUT = frozenset({"canal", "drain", "ditch", "dock", "glacier"})

KIND_MAP = {
    "water": "lake",
    "reservoir": "reservoir",
    "riverbank": "river",
    "wetland": "wetland",
    "wetland_wet_meadow": "wetland",
    "wetland_marsh": "wetland",
    "wetland_saltmarsh": "wetland",
    "wetland_reedbed": "wetland",
    "wetland_bog": "wetland",
    "wetland_swamp": "wetland",
    "wetland_tidalflat": "wetland",
    "wetland_fen": "wetland",
    "river": "river",
    "stream": "river",
}


def merge_entities(conn: sqlite3.Connection) -> dict:
    """Merge osm_water fragments into canonical osm_entities.

    Args:
        conn: Staging SQLite with osm_water(name, fclass, layer, lon, lat,
            minlon, minlat, maxlon, maxlat).

    Returns:
        Dict with entities/kept/dropped_generic/dropped_infra counts.
    """
    conn.execute("DROP TABLE IF EXISTS osm_entities")
    conn.execute(
        "CREATE TABLE osm_entities (name TEXT, kind TEXT,"
        " fragments INTEGER, minlon REAL, minlat REAL,"
        " maxlon REAL, maxlat REAL, clon REAL, clat REAL, size_proxy REAL,"
        " PRIMARY KEY (name, kind))"
    )
    conn.execute("DELETE FROM osm_entities")
    groups: dict[str, dict] = {}
    dropped_generic = 0
    dropped_infra = 0
    # Streaming cursor (no fetchall): staging holds ~17k rows today and the
    # groups dict stays proportional to entity count, not fragment count.
    for name, fclass, lon, lat, x0, y0, x1, y1 in conn.execute(
        "SELECT name, fclass, lon, lat, minlon, minlat, maxlon, maxlat FROM osm_water"
    ):
        folded = tr_fold(name)
        if folded in GENERIC_NAMES or len(folded) < _MIN_BULK_NAME_LEN:
            dropped_generic += 1
            continue
        if fclass in FCLASS_OUT or any(h in folded for h in INFRA_HINTS):
            dropped_infra += 1
            continue
        kind = KIND_MAP.get(fclass, "")
        if not kind:
            dropped_infra += 1
            continue
        g = groups.setdefault(
            (folded, kind),
            {
                "name": name,
                "kind": kind,
                "fragments": 0,
                "best": 0.0,
                "bx0": 0.0,
                "by0": 0.0,
                "bx1": 0.0,
                "by1": 0.0,
                "clon": 0.0,
                "clat": 0.0,
            },
        )
        g["fragments"] += 1
        area = max(x1 - x0, 0.0) * max(y1 - y0, 0.0)
        if area > g["best"]:
            # Largest fragment represents the group: same-name duplicates
            # scatter across the country, so the union bbox lies.
            g["best"] = area
            g["bx0"], g["by0"], g["bx1"], g["by1"] = x0, y0, x1, y1
            g["clon"], g["clat"] = lon, lat
    rows = [
        (
            g["name"],
            g["kind"],
            g["fragments"],
            g["bx0"],
            g["by0"],
            g["bx1"],
            g["by1"],
            g["clon"],
            g["clat"],
            g["best"],
        )
        for g in groups.values()
    ]
    conn.executemany("INSERT INTO osm_entities VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    return {
        "entities": len(rows),
        "dropped_generic": dropped_generic,
        "dropped_infra": dropped_infra,
    }
