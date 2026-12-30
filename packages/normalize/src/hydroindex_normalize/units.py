"""Unit normalization to canonical units (Phase 3).

Explicit factor table instead of Pint: fifteen rows, fully
deterministic, no hidden unit registry behavior. Canonical units follow
the project table (area m², volume m³, temperature °C, conductivity
mS/cm, pressure Pa, flow m³·s⁻¹, density kg·m⁻³, concentration g·m⁻³;
dimensionless pH/NTU pass through). If the table outgrows ~30 rows,
revisit Pint.
"""

from __future__ import annotations

# raw folded unit -> (property group, canonical SI-ish unit, factor).
# Factors multiply the raw value into the canonical unit.
UNIT_TABLE: dict[str, tuple[str, str, float]] = {
    # Area -> m²
    "km2": ("area", "m²", 1_000_000.0),
    "km²": ("area", "m²", 1_000_000.0),
    "ha": ("area", "m²", 10_000.0),
    "hektar": ("area", "m²", 10_000.0),
    # Turkish suffixed forms seen in corpus pages ("hektarlık bir alan").
    "hektarlik": ("area", "m²", 10_000.0),
    "milyon ha": ("area", "m²", 10_000_000_000.0),
    "m2": ("area", "m²", 1.0),
    "m²": ("area", "m²", 1.0),
    # Volume -> m³
    "m3": ("volume", "m³", 1.0),
    "l": ("volume", "m³", 0.001),
    "m³": ("volume", "m³", 1.0),
    "km3": ("volume", "m³", 1_000_000_000.0),
    "km³": ("volume", "m³", 1_000_000_000.0),
    "milyon m3": ("volume", "m³", 1_000_000.0),
    "milyon m³": ("volume", "m³", 1_000_000.0),
    # Temperature -> °C ("c" alone is too ambiguous: vitamin C etc.)
    "°c": ("temperature", "°C", 1.0),
    "oc": ("temperature", "°C", 1.0),
    "santigrat": ("temperature", "°C", 1.0),
    # Conductivity -> mS/cm (1 dS/m == 1 mS/cm == 0.1 S/m)
    "ms/cm": ("conductivity", "mS/cm", 1.0),
    "us/cm": ("conductivity", "mS/cm", 0.001),
    "μs/cm": ("conductivity", "mS/cm", 0.001),
    "µs/cm": ("conductivity", "mS/cm", 0.001),
    "ds/m": ("conductivity", "mS/cm", 1.0),
    # Older notation for microsiemens per centimetre.
    "micromhos/cm": ("conductivity", "mS/cm", 0.001),
    "µmhos/cm": ("conductivity", "mS/cm", 0.001),
    "μmhos/cm": ("conductivity", "mS/cm", 0.001),
    # Pressure -> Pa
    "bar": ("pressure", "Pa", 100_000.0),
    "atm": ("pressure", "Pa", 101_325.0),
    "psi": ("pressure", "Pa", 6_894.76),
    "pa": ("pressure", "Pa", 1.0),
    # Flow -> m³/s
    "m3/s": ("flow", "m³/s", 1.0),
    "m³/s": ("flow", "m³/s", 1.0),
    "m3/sn": ("flow", "m³/s", 1.0),
    "m3/gun": ("flow", "m³/s", 1.0 / 86400.0),
    "m³/gun": ("flow", "m³/s", 1.0 / 86400.0),
    # hm³ (10^6 m³) per year, common in dam/groundwater reporting.
    "hm3/yil": ("flow", "m³/s", 1_000_000.0 / 86400.0),
    "l/gun": ("flow", "m³/s", 0.001 / 86400.0),
    "l/kisi.gun": ("flow", "m³/s", 0.001 / 86400.0),
    "g/kisi.gun": ("concentration", "g/m³", 1.0),
    "adet/100 ml": ("concentration", "adet/100mL", 1.0),
    # Length-per-year rates (precipitation, groundwater level change).
    "mm/yil": ("rate", "mm/yıl", 1.0),
    "m/yil": ("rate", "mm/yıl", 1000.0),
    # Density -> kg/m³
    "g/cm3": ("density", "kg/m³", 1000.0),
    "g/cm³": ("density", "kg/m³", 1000.0),
    # Concentration -> g/m³ (1 mg/L == 1 g/m³)
    "mg/l": ("concentration", "g/m³", 1.0),
    "g/m³": ("concentration", "g/m³", 1.0),
    "g/m3": ("concentration", "g/m³", 1.0),
    "g/l": ("concentration", "g/m³", 1000.0),
    "t/y": ("mass_flow", "t/y", 1.0),
    "tons/year": ("mass_flow", "t/y", 1.0),
    "ton/yıl": ("mass_flow", "t/y", 1.0),
    # mg/kg and the geochemistry spelling "mg kg-1" are equivalent to
    # mg/L for water-density samples.
    "mg/kg": ("concentration", "g/m³", 1.0),
    "mg kg-1": ("concentration", "g/m³", 1.0),
    # Length -> m (property keywords like "derinlik" refine to depth)
    "m": ("length", "m", 1.0),
    "metre": ("length", "m", 1.0),
    "km": ("length", "m", 1000.0),
    "cm": ("length", "m", 0.01),
    "mm": ("length", "m", 0.001),
    # Dimensionless
    "ph": ("ph", "", 1.0),
    "ntu": ("turbidity", "NTU", 1.0),
    "meq/lt": ("alkalinity", "meq/L", 1.0),
    "meq/l": ("alkalinity", "meq/L", 1.0),
    "meq lt-1": ("alkalinity", "meq/L", 1.0),
    "mg lt1": ("concentration", "g/m³", 1.0),
    "µs": ("conductivity", "mS/cm", 0.001),
    "of": ("hardness", "oF", 1.0),
    "fo": ("hardness", "oF", 1.0),
    "promil": ("salinity", "‰", 1.0),
    "meters": ("length", "m", 1.0),
}

# Property keywords (folded) looked up in a window before the number.
PROPERTY_KEYWORDS: dict[str, str] = {
    "alan": "area",
    "yuzey": "area",
    "yuzeyi": "area",
    "hacim": "volume",
    "sicaklik": "temperature",
    "isi": "temperature",
    "iletkenlik": "conductivity",
    "ec": "conductivity",
    "basinc": "pressure",
    "debi": "flow",
    "akim": "flow",
    "akis": "flow",
    "yogunluk": "density",
    "derinlik": "depth",
    "derinligi": "depth",
    "oksijen": "dissolved_oxygen",
    "cozunmus": "dissolved_oxygen",
    "bulanik": "turbidity",
    "bulanikligi": "turbidity",
    "tuzluluk": "salinity",
    "tuzlulugu": "salinity",
    "fosfor": "phosphorus",
    "yagis": "precipitation",
    "alkalinite": "alkalinity",
    "sertlik": "hardness",
    "koliform": "microbiology",
    "azot": "nitrogen",
}


# Lookup keys ignore whitespace so OCR/liteparse forms like "m3 /gün"
# resolve the same as "m3/gün".
_UNIT_TABLE_NORM = {key.replace(" ", ""): value for key, value in UNIT_TABLE.items()}


def normalize_unit(unit_raw: str) -> tuple[str, str, float] | None:
    """Map a raw unit string to (group, canonical unit, factor).

    Args:
        unit_raw: Unit as written (folded inside; case ignored).

    Returns:
        Tuple or None when the unit is unknown.
    """
    from hydroindex_core.tr_fold import tr_fold

    key = tr_fold(unit_raw).strip().replace(" ", "")
    direct = _UNIT_TABLE_NORM.get(key)
    if direct is not None:
        return direct
    # Turkish suffix on a known unit ("10 metreden", "463 km2'lik").
    # Only a suffix whose bare stem is already in the table is accepted,
    # so unknown words never become measurements.
    for suffix in (
        "lerinden",
        "larindan",
        "lerinin",
        "larinin",
        "inden",
        "unden",
        "lik",
        "den",
        "dan",
        "lar",
        "ler",
        "nin",
        "in",
        "un",
        "ye",
        "ya",
        "yi",
        "yu",
    ):
        if key.endswith(suffix) and len(key) > len(suffix):
            stem = key[: -len(suffix)]
            if stem in _UNIT_TABLE_NORM:
                return _UNIT_TABLE_NORM[stem]
    return None
