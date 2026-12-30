"""Tests for unit normalization table."""

from hydroindex_normalize.units import PROPERTY_KEYWORDS, normalize_unit


def test_area_units():
    assert normalize_unit("km²") == ("area", "m²", 1_000_000.0)
    assert normalize_unit("KM2") == ("area", "m²", 1_000_000.0)
    assert normalize_unit("hektar") == ("area", "m²", 10_000.0)


def test_conductivity_equivalence():
    assert normalize_unit("dS/m")[1:] == ("mS/cm", 1.0)
    assert normalize_unit("µS/cm") == ("conductivity", "mS/cm", 0.001)


def test_flow_turkish_per_second():
    assert normalize_unit("m3/sn") == ("flow", "m³/s", 1.0)


def test_dimensionless():
    assert normalize_unit("pH") == ("ph", "", 1.0)
    assert normalize_unit("NTU") == ("turbidity", "NTU", 1.0)


def test_unknown_returns_none():
    assert normalize_unit("parsek") is None
    assert normalize_unit("") is None


def test_property_keywords_cover_groups():
    assert PROPERTY_KEYWORDS["derinlik"] == "depth"
    assert PROPERTY_KEYWORDS["debi"] == "flow"
    assert PROPERTY_KEYWORDS["alan"] == "area"
