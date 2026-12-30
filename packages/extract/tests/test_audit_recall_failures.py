"""Tests for recall failure taxonomy."""

from hydroindex_extract.audit_recall_failures import classify_failure

PAGE = "| Toplam Azot (TN) 35 | mg/L (~7 g/kişi.gün) |"


def test_split_cell_unit():
    gold = {"value": 35.0, "unit": "mg/L", "quote": "Toplam Azot (TN) 35"}
    assert classify_failure(gold, PAGE) == "split_cell_unit"


def test_range_context():
    text = "pH değerleri 7.00-7.80 arasında değişmektedir."
    gold = {"value": 7.4, "unit": "pH", "quote": "7.00-7.80"}
    assert classify_failure(gold, text) == "range_context"


def test_unknown_unit():
    gold = {"value": 10.21, "unit": "xyz", "quote": "10.21 xyz"}
    assert classify_failure(gold, "Ölçüm 10.21 xyz arasındadır.") == "unknown_unit"


def test_spacing_or_approx_marker():
    gold = {"value": 200.0, "unit": "L/gün", "quote": "⁓200 L/gün"}
    assert classify_failure(gold, "Debi ⁓200 L/gün civarındadır.") == "spacing_marker"


def test_other_fallback():
    gold = {"value": 5.0, "unit": "m", "quote": "5 m"}
    assert classify_failure(gold, "Uzunluk 5 m ölçüldü.") == "other"
