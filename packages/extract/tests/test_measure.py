"""Tests for deterministic measurement extraction."""

from hydroindex_extract.measure import extract_measurements


def _one(rows):
    assert len(rows) == 1
    return rows[0]


def test_area_with_property_keyword():
    r = _one(extract_measurements("Beyşehir Gölü'nün yüzey alanı 656 km² olarak belirlendi.", 14))
    assert (r["property_key"], r["value"], r["unit_raw"]) == ("area", 656.0, "km²")
    assert (r["unit_si"], r["value_si"]) == ("m²", 656_000_000.0)
    assert r["page_no"] == 14 and r["table_ref"] is None
    assert r["confidence"] == 0.9
    assert "656 km²" in r["quote_span"]


def test_block_id_attached_when_blocks_supplied():
    blocks = [{"id": "oai:1:p3:b2", "kind": "paragraph", "text": "Göl alanı 656 km² ölçüldü."}]
    r = _one(extract_measurements("Göl alanı 656 km² ölçüldü.", 3, blocks))
    assert r["block_id"] == "oai:1:p3:b2"


def test_block_id_none_without_blocks():
    r = _one(extract_measurements("Göl alanı 656 km² ölçüldü.", 3))
    assert r["block_id"] is None


def test_thousands_trap_end_to_end():
    r = _one(extract_measurements("Tuz Gölü 1.300 km² alana sahiptir.", 3))
    assert r["value_si"] == 1_300_000_000.0


def test_uncertainty_captured():
    r = _one(extract_measurements("Derinlik 12,5 ±0,3 m ölçüldü.", 5))
    assert (r["value"], r["uncertainty"], r["unit_si"]) == (12.5, 0.3, "m")
    assert r["property_key"] == "depth"


def test_years_without_units_ignored():
    assert extract_measurements("Çalışma 2024 yılında yapıldı, 15 makale incelendi.", 1) == []


def test_captioned_table_attributed():
    md = "Tablo 3. Su kalitesi\n\n| pH | Değer |\n| 7,2 | 8,1 |\n\nSonuçlar normal."
    rows = extract_measurements(md, 7)
    assert rows and all(r["table_ref"] == "Tablo 3" for r in rows)
    # Cell evidence must be literal page text, not a synthetic label.
    assert all(r["quote_span"] in md for r in rows)


def test_captionless_pipe_block_excluded():
    md = "Giriş metni.\n\n| 7,2 | 8,1 |\n\nKapanış."
    assert extract_measurements(md, 2) == []


def test_bare_unit_without_property_scores_lower():
    r = _one(extract_measurements("Değer 5 mg/L bulundu.", 1))
    assert (r["property_key"], r["confidence"]) == ("concentration", 0.7)
    assert r["value_si"] == 5.0


def test_english_of_is_not_accepted_as_hardness_without_context():
    assert extract_measurements("Fruity number of trees 5 of samples were counted.", 1) == []


def test_property_unit_mismatch_is_rejected():
    assert extract_measurements("Sıcaklık 5 m olarak verildi.", 1) == []


def test_range_becomes_midpoint_with_half_span():
    r = _one(extract_measurements("Sıcaklık 5-10 °C arasında değişti.", 2))
    assert (r["value"], r["uncertainty"], r["unit_si"]) == (7.5, 2.5, "°C")
    assert r["property_key"] == "temperature"
    # A range is still a measurement on page 2 — evidence chain is intact.
    assert r["page_no"] == 2
    assert "5-10 °C" in r["quote_span"]


def test_range_turkish_ile_form():
    rows = extract_measurements("Derinlik 5 ile 10 m arasındadır.", 1)
    assert len(rows) == 1
    assert (rows[0]["value"], rows[0]["uncertainty"]) == (7.5, 2.5)


def test_range_english_between_and():
    rows = extract_measurements("Temperature between 5 and 22 °C through summer.", 1)
    assert len(rows) == 1
    assert (rows[0]["value"], rows[0]["uncertainty"]) == (13.5, 8.5)


def test_markdown_links_do_not_yield_phantoms():
    rows = extract_measurements("See [Report 2019](https://x/2019-Ocak Raporu/2019) end.", 1)
    assert rows == []


def test_year_attributed_not_guessed():
    r = _one(extract_measurements("2005 yılında yüzey alanı 656 km² ölçüldü.", 4))
    assert (r["time_start"], r["time_end"], r["time_precision"]) == ("2005", "2005", "year")
    assert r["value_si"] == 656_000_000.0


def test_year_span_attributed():
    r = _one(extract_measurements("2010-2020 döneminde debi 3 m3/s idi.", 1))
    assert (r["time_start"], r["time_end"]) == ("2010", "2020")
    assert r["value"] == 3.0


def test_no_year_stays_null():
    r = _one(extract_measurements("Alan 656 km² bulundu.", 1))
    assert (r["time_start"], r["time_end"], r["time_precision"]) == (None, None, None)


def test_future_projection_is_labelled_and_kept_out_of_observations():
    text = "RCP 4.5 senaryosunda 2050 yılında sıcaklık 2 °C artacak."
    r = _one(extract_measurements(text, 1))
    assert r["measurement_kind"] == "reported_projection"
    assert r["time_start"] == "2050"


def test_future_year_without_projection_evidence_is_rejected():
    text = "Kaynakça 2050 yılında sıcaklık 2 °C olarak yazılmıştır."
    assert extract_measurements(text, 1) == []
