"""Tests for the recall-review harness."""

from hydroindex_extract.audit_measure_recall import find_unmatched


def test_known_forms_are_not_flagged():
    """Forms fixed by the recall fixtures must not appear as unmatched."""
    assert find_unmatched("Its drainage basin is approximately 121.2 km2") == []
    assert find_unmatched("tabansuyu tuzluluğu 5000 micromhos/cm'nin üzerinde.") == []


def test_compound_unit_prefix_is_not_a_candidate():
    """'m3s-1' must not be reported as a metre measurement."""
    assert find_unmatched("Debi 4.61±0.038 m3s-1 olarak ölçüldü.") == []


def test_table_header_unit_is_not_a_candidate():
    """A header cell like '| 10 mg/l |' is a column unit, not a value."""
    assert find_unmatched("| 10 mg/l | Anesthesia |") == []


def test_uncertainty_value_is_not_a_false_candidate():
    """'0.195 ± 0.010 mm' accounts for both numbers."""
    assert find_unmatched("The film thickness was 0.195 ± 0.010 mm, and clear.") == []


def test_turkish_decimal_comma_is_not_a_false_candidate():
    """Range endpoints with comma decimals are accounted for by the extractor."""
    assert find_unmatched("Secchi derinlikleri 10,50-32,90 m arasında değişim göstermiştir.") == []


def test_unit_prefix_false_candidates_are_filtered():
    """'ml' and 'Haziran' must not be reported as metre/hectare."""
    assert find_unmatched("225 ml pepton suyu ve 26 Haziran 2019") == []


def test_unmatched_reports_token_and_snippet():
    """A numeric-looking token with no measurement is reported for review."""
    rows = find_unmatched("| 5 m ölçüldü |\n\nDiğer metin devam ediyor.")
    assert rows
    assert "token" in rows[0] and "snippet" in rows[0]
