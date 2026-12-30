"""Tests for measurement quality gates used by extraction and audits."""

from hydroindex_normalize.quality import (
    classify_measurement_time,
    measurement_evidence_issues,
    measurement_quality_issues,
)


def test_property_unit_mismatch_is_reported():
    row = {
        "property_key": "temperature",
        "unit_si": "m",
        "time_start": "2005",
        "quote_span": "Sıcaklık 5 m olarak verildi.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("property_unit_mismatch",)


def test_compatible_property_unit_is_accepted():
    row = {
        "property_key": "temperature",
        "unit_si": "°C",
        "time_start": "2005",
        "quote_span": "Sıcaklık 5 °C olarak ölçüldü.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ()


def test_of_unit_outside_hardness_is_rejected():
    row = {
        "property_key": "temperature",
        "unit_si": "oF",
        "time_start": "2005",
        "quote_span": "Fruity number of trees.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("of_unit_without_hardness",)


def test_lowercase_of_is_rejected_even_when_mislabelled_as_hardness():
    row = {
        "property_key": "hardness",
        "unit_raw": "of",
        "unit_si": "oF",
        "time_start": "2005",
        "quote_span": "Fruity number of trees.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("of_unit_without_hardness",)


def test_explicit_hardness_spellings_keep_their_evidence():
    for unit_raw, quote in (("oF", "Sertlik 10.21 oF."), ("Fo", "16.45")):
        row = {
            "property_key": "hardness",
            "unit_raw": unit_raw,
            "unit_si": "oF",
            "time_start": "2005",
            "quote_span": quote,
        }
        assert measurement_quality_issues(row, current_year=2026) == ()


def test_uppercase_of_without_hardness_context_is_rejected():
    row = {
        "property_key": "hardness",
        "unit_raw": "OF",
        "unit_si": "oF",
        "time_start": "2005",
        "quote_span": "Fruity number of trees.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("of_unit_without_hardness",)


def test_empty_unit_is_rejected_except_for_ph():
    temperature = {
        "property_key": "temperature",
        "unit_si": "",
        "time_start": "2005",
        "quote_span": "Sıcaklık 5 olarak verildi.",
    }
    ph = {**temperature, "property_key": "ph", "quote_span": "pH 7,2 ölçüldü."}
    assert measurement_quality_issues(temperature, current_year=2026) == ("empty_unit",)
    assert measurement_quality_issues(ph, current_year=2026) == ()


def test_null_unit_is_unknown_not_dimensionless():
    row = {
        "property_key": "temperature",
        "unit_si": None,
        "time_start": "2005",
        "quote_span": "Sıcaklık 5 olarak verildi.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("unknown_unit",)


def test_evidence_gate_requires_source_fields():
    row = {
        "paper_id": 10,
        "page_no": 2,
        "quote_span": "Sıcaklık 5 °C.",
        "extraction_method": "pattern-v1",
    }
    assert measurement_evidence_issues(row) == ()
    assert measurement_evidence_issues({**row, "paper_id": None}) == ("missing_paper_id",)
    assert measurement_evidence_issues({**row, "page_no": 0}) == ("missing_page",)
    assert measurement_evidence_issues({**row, "quote_span": ""}) == ("missing_quote",)
    assert measurement_evidence_issues({**row, "extraction_method": ""}) == ("missing_method",)


def test_future_year_with_projection_evidence_is_a_reported_projection():
    quote = "RCP 4.5 senaryosunda 2050 yılında sıcaklık 2 °C artacak."
    assert classify_measurement_time("2050", quote, current_year=2026) == "reported_projection"


def test_future_year_without_projection_evidence_is_invalid():
    quote = "Kaynakça yılı 2050 olarak yazılmıştır."
    assert classify_measurement_time("2050", quote, current_year=2026) == "invalid_time"


def test_past_and_missing_years_are_observations():
    assert classify_measurement_time("2005", "Ölçüm 2005.", current_year=2026) == "observation"
    assert (
        classify_measurement_time(None, "Tarih belirtilmedi.", current_year=2026) == "observation"
    )


def test_malformed_or_ancient_year_is_invalid():
    assert classify_measurement_time("yyyy", "Ölçüm.", current_year=2026) == "invalid_time"
    assert classify_measurement_time("0200", "Ölçüm.", current_year=2026) == "invalid_time"
    assert classify_measurement_time("2050junk", "Ölçüm.", current_year=2026) == "invalid_time"


def test_time_end_is_validated_with_projection_evidence():
    assert (
        classify_measurement_time("2000", "Citation 2050.", time_end="2050", current_year=2026)
        == "invalid_time"
    )
    assert (
        classify_measurement_time(
            "2000", "RCP 4.5 scenario through 2050.", time_end="2050", current_year=2026
        )
        == "reported_projection"
    )


def test_reported_projection_kind_survives_after_the_year_passes():
    assert (
        classify_measurement_time(
            "2005",
            "RCP 4.5 scenario result.",
            measurement_kind="reported_projection",
            current_year=2030,
        )
        == "reported_projection"
    )


def test_reported_projection_still_requires_valid_dates():
    assert (
        classify_measurement_time(
            "bad",
            "RCP 4.5 scenario result.",
            measurement_kind="reported_projection",
            current_year=2026,
        )
        == "invalid_time"
    )
    assert (
        classify_measurement_time(
            None,
            "RCP 4.5 scenario result.",
            measurement_kind="reported_projection",
            current_year=2026,
        )
        == "invalid_time"
    )


def test_quality_gate_rejects_invalid_time_but_accepts_reported_projection():
    row = {
        "property_key": "temperature",
        "unit_si": "°C",
        "time_start": "2050",
        "quote_span": "Kaynakça yılı 2050 olarak yazılmıştır.",
    }
    assert measurement_quality_issues(row, current_year=2026) == ("invalid_time",)
    row["quote_span"] = "RCP 4.5 senaryosunda 2050 yılında sıcaklık 2 °C artacak."
    assert measurement_quality_issues(row, current_year=2026) == ()
