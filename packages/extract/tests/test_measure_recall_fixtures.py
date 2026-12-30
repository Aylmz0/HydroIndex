"""Hand-labelled recall fixtures for measurement extraction.

Each case is a real page sentence from the corpus with the expected value
written from the domain meaning, not derived from the extractor's own
regex. These are tracer bullets for number/unit forms the first pass
missed; expected values are independent of the implementation.
"""

import json
from pathlib import Path

from hydroindex_extract.measure import _header_unit, extract_measurements


def _one(text: str) -> dict:
    rows = extract_measurements(text, 1)
    assert len(rows) == 1, rows
    return rows[0]


def test_english_decimal_dot_with_ascii_km2():
    """'121.2 km2' is one area, never the stray '2 km'."""
    r = _one("Its drainage basin is approximately 121.2 km2 The Sarma stream flows.")
    assert (r["value"], r["unit_raw"], r["unit_si"]) == (121.2, "km2", "m²")
    assert r["value_si"] == 121_200_000.0
    assert r["property_key"] == "area"


def test_compound_concentration_unit_with_minus_one():
    """'mg kg-1' is the same concentration as mg/L in water."""
    r = _one("Cu concentrations ranged from 0.04 to 83.40 mg kg-1.")
    assert round(r["value"], 2) == 41.72
    assert round(r["uncertainty"], 2) == 41.68
    assert r["unit_si"] == "g/m³"
    assert round(r["value_si"], 2) == 41.72
    assert r["property_key"] == "concentration"


def test_turkish_suffixed_area_unit():
    """'hektarlık' is an area of 250 hectares."""
    r = _one("Güllük dalyanı 250 hektarlık bir alanda faaliyet yapmaktadır.")
    assert (r["value"], r["unit_si"], r["value_si"]) == (250.0, "m²", 2_500_000.0)
    assert r["property_key"] == "area"


def test_turkish_spelled_length_unit():
    """'63 metre' is a 63 m length."""
    r = _one("Sarıyayla Barajı'nın yüksekliği ise 63 metre olacaktır.")
    assert (r["value"], r["unit_raw"], r["unit_si"]) == (63.0, "metre", "m")


def test_micromhos_conductivity_unit():
    """'micromhos/cm' is microsiemens per centimetre."""
    r = _one("tabansuyu tuzluluğu 5000 micromhos/cm'nin üzerinde ölçüldü.")
    assert (r["value"], r["unit_si"], r["value_si"]) == (5000.0, "mS/cm", 5.0)
    assert r["property_key"] == "salinity"


def test_turkish_suffixed_unit_and_million_area():
    """'metreden' and 'milyon ha' are real measurements on corpus pages."""
    length = _one("Anket çalışmaları 10 metreden büyük gemiler için tam sayım.")
    assert (length["value"], length["unit_si"]) == (10.0, "m")

    area = _one("Ülkemizde 8.5 milyon ha olarak belirtilen sulanabilir alan.")
    assert (area["value"], area["unit_si"]) == (8.5, "m²")
    assert area["value_si"] == 85_000_000_000.0


def test_annual_precipitation_rate():
    """'400-600 mm/yıl' is a precipitation range, midpoint 500 mm/yıl."""
    r = _one("Yıllık yağış miktarı ~ 400-600 mm/yıl arasındadır.")
    assert (r["value"], r["uncertainty"]) == (500.0, 100.0)
    assert r["unit_si"] == "mm/yıl"
    assert r["property_key"] == "precipitation"


def test_turkish_daily_flow_unit():
    """'64.822 m3/gün' is a daily flow, not a plain volume."""
    r = _one("ortalama debi miktarı (64.822 m3/gün) ile Kuşaklama noktasındaki debi.")
    # Turkish dot is a thousands separator: 64.822 = 64 822 m³/day.
    assert (r["value"], r["unit_raw"], r["unit_si"]) == (64822.0, "m3/gün", "m³/s")
    assert round(r["value_si"], 9) == round(64822 / 86400, 9)


def test_cubic_kilometre_volume():
    """'4.2 km3' is 4.2 billion m³ of freshwater inflow."""
    r = _one("toplam tatlı su girişi yılda 4.2 km3'tür.")
    assert (r["value"], r["unit_raw"], r["unit_si"]) == (4.2, "km3", "m³")
    assert r["value_si"] == 4_200_000_000.0


def test_space_before_unit_slash():
    """'m3 /gün' is the same daily flow as 'm3/gün'."""
    r = _one("maksimum kapasitesi 104.000 m3 /gün olarak verilmiştir.")
    assert (r["value"], r["unit_si"]) == (104000.0, "m³/s")
    assert round(r["value_si"], 9) == round(104000 / 86400, 9)


def test_space_as_thousands_separator():
    """'15 000 m³' is fifteen thousand cubic metres."""
    r = _one("15 000 m³ kapasiteli Dedekorkut deposu yapılmıştır.")
    assert (r["value"], r["unit_si"], r["value_si"]) == (15000.0, "m³", 15000.0)


def test_hectocubic_metres_per_year():
    """'30 hm3/yıl' is a water-volume rate."""
    r = _one("Altınapa Barajından 30 hm3/yıl su alınmaktadır.")
    assert (r["value"], r["unit_si"]) == (30.0, "m³/s")
    assert round(r["value_si"], 6) == round(30 * 1_000_000 / 86400, 6)


def test_header_unit_not_a_word_prefix():
    assert _header_unit("parametre değerleri") is None
    assert _header_unit("Derinlik (cm)") is not None


def test_table_caption_row_before_real_header():
    """A caption-like pipe row must not be mistaken for the header."""
    md = (
        "| Tablo | 1. İkizgöl parametreleri (*: alınmadı). |  |  |\n"
        "|---|---|---|---|\n"
        "| Tarih | Derinlik (cm) | Sıcaklık (°C) | pH |\n"
        "| Mart 1995 | 420 | 8.0 | 8.32 |"
    )
    rows = extract_measurements(md, 2)
    values = {(r["value"], r["unit_si"]) for r in rows}
    assert (420.0, "m") in values
    assert (8.0, "°C") in values
    assert any(r["property_key"] == "ph" for r in rows)


def test_table_value_and_unit_in_separate_cells():
    """A unit-only cell types the numeric cell before it in the same row."""
    md = (
        "**Tablo 2. Atıksu**\n\n"
        "| Parametre | Ortalama Değer |\n"
        "|---|---|\n"
        "| Toplam Azot (TN) 35 | mg/L (~7 g/kişi.gün) |\n"
        "| Toplam Fosfor (TP) 5,6 | mg/L (~1 g/kişi.gün) |"
    )
    rows = extract_measurements(md, 5)
    values = {(r["value"], r["unit_si"]) for r in rows}
    assert (35.0, "g/m³") in values
    assert (5.6, "g/m³") in values


def test_table_header_units_in_parentheses():
    """A unit embedded in a header cell types its column."""
    md = (
        "**Tablo 1. Su Kalitesi**\n\n"
        "| İstasyon | Ç.O. (mg/L O2) | T (°C) | EC (µmhos/cm) |\n"
        "|---|---|---|---|\n"
        "| 1 | 9,6 | 14,2 | 540 |\n"
        "| 2 | 12,4 | 13,8 | 565 |"
    )
    rows = extract_measurements(md, 4)
    values = {(r["value"], r["unit_si"]) for r in rows}
    assert (9.6, "g/m³") in values
    assert (14.2, "°C") in values
    assert (540.0, "mS/cm") in values
    assert all(r["table_ref"] == "Tablo 1" for r in rows)


def test_superscript_cubic_metre_per_day():
    rows = extract_measurements("minimum kapasitesi 28.512m³/gün (0,33 m3 /s) dir.", 1)
    assert any(r["value"] == 28512.0 and r["unit_si"] == "m³/s" for r in rows)


def test_bare_litre_cell():
    r = _one("her 200 L atıksuyun büyük kısmı gri sudur.")
    assert (r["value"], r["unit_si"], r["value_si"]) == (200.0, "m³", 0.2)


def test_table_cell_with_value_and_unit():
    md = "| Parametre | Ortalama |\n|---|---|\n| KOİ | 510 mg/L (⁓100 g/kişi.gün) |"
    rows = extract_measurements(md, 8)
    assert any(r["value"] == 510.0 and r["unit_si"] == "g/m³" for r in rows)


def test_context_inferred_ph_range():
    """A unitless pH range after 'pH değerleri' is still a measurement."""
    r = _one("pH değerleri 7.00-7.80 arasında değişmektedir.")
    assert (r["value"], round(r["uncertainty"], 2)) == (7.4, 0.4)
    assert r["property_key"] == "ph"


def test_range_with_unit_after_second_number():
    r = _one("Sıcaklıklar 9.40-14.00oC arasında değişmektedir.")
    assert (round(r["value"], 2), round(r["uncertainty"], 2)) == (11.7, 2.3)
    assert r["unit_si"] == "°C"


def test_approximate_marker_and_liter_units():
    r = _one("Kişi başına atıksu debisi ⁓200 L/gün civarındadır.")
    assert (r["value"], r["unit_si"]) == (200.0, "m³/s")


def test_extra_water_units():
    cases = [
        ("Alkalinite 1.6 meq/lt ölçüldü.", "meq/lt"),
        ("Sertlik 10.21 oF olarak bulundu.", "oF"),
        ("Koliform 107-109 adet/100 mL tespit edildi.", "adet/100 mL"),
        ("Derinlik 37.5 meters olarak verildi.", "meters"),
        ("EC 580 μS/cm ölçüldü.", "μS/cm"),
    ]
    for text, raw in cases:
        rows = extract_measurements(text, 1)
        assert rows, text
        assert raw in {r["unit_raw"] for r in rows}, (text, raw)


def test_header_with_number_in_unit_is_not_rejected():
    md = (
        "| Tablo | 1. İkizgöl sonuçları |  |  |  |\n"
        "|---|---|---|---|---|\n"
        "| Tarih | Derinlik (cm) | ÇO (mg/l) | Kondaktivite(µS20°C) | Alkalinite meq/lt |\n"
        "| Mart 95 | 420 | 10.00 | 387 | 1.6 |"
    )
    rows = extract_measurements(md, 2)
    values = {(r["value"], r["unit_si"]) for r in rows}
    assert (420.0, "m") in values
    assert (387.0, "mS/cm") in values
    assert (1.6, "meq/L") in values


def test_header_unit_after_space():
    assert _header_unit("Alkalinite meq/lt") is not None
    assert _header_unit("Kondaktivite (µS20°C)") is not None


def test_ocr_style_unit_aliases():
    cases = [
        ("Alkalinite 1.6-3.0 meq lt-1 arasındadır.", "meq/L"),
        ("Kondaktivite 201-407 µS arasında değişmektedir.", "mS/cm"),
        ("Çözünmüş oksijen 2.8-11.5 mg lt1 ölçüldü.", "g/m³"),
    ]
    for text, unit in cases:
        rows = extract_measurements(text, 1)
        assert any(r["unit_si"] == unit for r in rows), (text, rows)


def test_meq_per_litre_alias():
    r = _one("Alkalinite 1.6 meq/L olarak ölçüldü.")
    assert (r["value"], r["unit_si"], r["property_key"]) == (1.6, "meq/L", "alkalinity")


def test_french_hardness_header_alias():
    md = "| Özellik | Sertlik (Fo) |\n|---|---|\n| Yağpınarı | 16.45 |"
    rows = extract_measurements(md, 3)
    assert any(r["value"] == 16.45 and r["unit_si"] == "oF" for r in rows)


def test_in_cell_ila_range():
    md = "| Parametre | Değer |\n|---|---|\n| Azot | 0.26 ila 0.53 m |"
    rows = extract_measurements(md, 5)
    assert any(round(r["value"], 3) == 0.395 and round(r["uncertainty"], 3) == 0.135 for r in rows)


def test_borderless_range_keeps_page_number():
    rows = extract_measurements("| Düşük | 0.26 ila 0.53 m |", 7)
    assert rows
    assert all(r["page_no"] == 7 for r in rows)


def test_empty_ph_header_column_in_physical_quality_table():
    """A lost pH symbol leaves an empty column between EC and TDS headers."""
    md = (
        "Örnek Örnekleme Koordinat T EC pH TDS iken, diğer kaynaklarda\n"
        "| No | Tarihi | Z (m) | (OC) | (μS/cm) |  | mg/l |\n"
        "|---|---|---|---|---|---|---|\n"
        "| 1 | 23.04.2017 | 1155 | 10.00 | 520 | 7.80 | 240 |\n"
        "| 2 | 23.04.2017 | 1185 | 11.40 | 400 | 7.18 | 200 |"
    )
    rows = extract_measurements(md, 6)
    assert any(r["value"] == 7.80 and r["unit_si"] == "" for r in rows)
    assert any(r["value"] == 7.18 and r["unit_si"] == "" for r in rows)


def test_value_cell_unit_is_not_a_header():
    assert _header_unit("0.26 ila 0.53 m") is None
    assert _header_unit("Kondaktivite (µS20°C)") is not None


def test_bare_digit_is_not_a_unit():
    rows = extract_measurements("Debi 5 m3/s ölçüldü.", 1)
    assert any(r["value"] == 5.0 and r["unit_si"] == "m³/s" for r in rows)


def test_mm_per_year_decimal_not_thousands():
    rows = extract_measurements("Eğim 2.271 mm/yıl olarak hesaplandı.", 1)
    assert any(round(r["value"], 3) == 2.271 for r in rows)


def test_parenthetical_secondary_measurement():
    md = "| Parametre | Ortalama |\n|---|---|\n| KOİ | 510 mg/L (⁓100 g/kişi.gün) |"
    rows = extract_measurements(md, 8)
    assert any(r["value"] == 100.0 and r["unit_si"] == "g/m³" for r in rows)


def test_explicit_range_in_selected_header_row():
    md = (
        "| kaynaklarından alınmıştır. Sıcaklıkları 9.40-14.00oC, EC değerleri 210- |  |  |\n"
        "|---|---|---|\n"
        "| 580 μS/cm ve TDS değerleri 110-240 mg/L arasında | Kılınçaslan | kaynağı |"
    )
    rows = extract_measurements(md, 6)
    assert any(round(r["value"], 2) == 11.7 and r["unit_si"] == "°C" for r in rows)


def test_parenthetical_in_unit_only_cell():
    md = (
        "| Parametre | Ortalama | Birim |\n"
        "|---|---|---|\n"
        "| Toplam Azot | 35 | mg/L (~7 g/kişi.gün) |"
    )
    rows = extract_measurements(md, 8)
    assert any(r["value"] == 7.0 and r["unit_si"] == "g/m³" for r in rows)


def test_range_inside_captionless_pipe_block():
    """A borderless pipe block with real Turkish ranges must not be dropped."""
    md = "| Düşük | 0.26 ila 0.53 m | 0.35 ila 0.72 m |"
    rows = extract_measurements(md, 7)
    assert any(round(r["value"], 3) == 0.395 for r in rows)
    assert any(round(r["value"], 3) == 0.535 for r in rows)


def test_per_capita_litre_range():
    rows = extract_measurements("Şebekede ⁓80-100 L/kişi.gün katılım vardır.", 1)
    assert any(round(r["value"], 2) == 90.0 and r["unit_si"] == "m³/s" for r in rows)


def test_ocr_path_never_uses_native_standard_layout():
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    rows = extract_measurements("Tuzluluk 0.68 1000 1", 7, blocks, source_method="ocr-pattern-v1")
    assert not any(r.get("measurement_kind") == "regulatory_limit" for r in rows)
    assert any(r["value"] == 0.68 and r["unit_si"] == "‰" for r in rows)


def test_ocr_salinity_context_recovers_permil_values():
    text = (
        "Tuzluluk derinlikle biraz çoğalolarak 0.68 1000 1 eşit olduğu gözü\n"
        "tuzluluğun çok az, 0.34 1000 1 ünitesi\n"
        "tuz miktarı 0.30.1000 birçok kimseler"
    )
    rows = extract_measurements(text, 7, source_method="ocr-pattern-v1")
    salinity = [r for r in rows if r["unit_si"] == "‰"]
    assert {round(r["value"], 2) for r in salinity} == {0.68, 0.34, 0.30}
    assert all(r["extraction_method"] == "ocr-pattern-v1" for r in salinity)
    assert all(r["quote_span"] in text for r in salinity)


def test_leading_zero_comma_is_decimal():
    rows = extract_measurements("maksimum biyokütle derişimi 0,087 g/L olarak belirlenmiştir.", 1)
    assert any(r["value"] == 0.087 and r["unit_si"] == "g/m³" for r in rows)


def test_comma_thousands_with_dot_decimal():
    rows = extract_measurements("5,649.00 t/y ve 3,144.10 t/y yük bildirildi.", 1)
    assert {round(r["value"], 2) for r in rows} == {5649.0, 3144.1}
    assert all(r["unit_si"] == "t/y" for r in rows)


def test_mass_flow_and_gram_per_litre_units():
    rows = extract_measurements("Maksimum 6,8 g/L derişim ve 136 tons/year yük bildirildi.", 1)
    assert any(r["value"] == 6.8 and r["unit_si"] == "g/m³" for r in rows)
    assert any(r["value"] == 136.0 and r["unit_si"] == "t/y" for r in rows)


def test_turkish_dative_metreye():
    """OCR can recover '100 metreye'; the dative suffix keeps the unit."""
    r = _one("Her bir hususta yalnız 100 metreye kadar derinlikler söz konusudur.")
    assert (r["value"], r["unit_si"]) == (100.0, "m")


def test_standard_limits_follow_native_column_centers():
    """WHO/TS values inherit units from the aligned native table columns."""
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    md = (
        "Tablo 1.Sulardaki fiziksel ölçüm sonuçları\n"
        "pH T EC TDS\n"
        "WHO (2011) 600-\n"
        "6.5-8.5\n"
        "1000\n"
        "TS-266 (2005) 650-2500 6.5-9.5\n"
        "Tablo 2.Sulardaki kimyasal ölçüm sonuçları\n"
        "WHO (2011) 200 3000 - - 250 500 -\n"
        "TS-266 (2005) 200 250 250"
    )
    rows = extract_measurements(md, 6, blocks)
    limits = [r for r in rows if r.get("measurement_kind") == "regulatory_limit"]
    assert len(limits) == 12, limits
    values = {(round(r["value"], 3), r["unit_si"]) for r in limits}
    assert (600.0, "g/m³") in values
    assert (600.0, "mS/cm") not in values
    assert (7.5, "") in values and (8.0, "") in values
    assert (1000.0, "g/m³") in values
    assert (1575.0, "mS/cm") in values
    assert all(r["quote_span"] in md for r in limits)
    ts_ec = next(r for r in limits if r["value"] == 1575.0)
    assert (ts_ec["lower_bound"], ts_ec["upper_bound"]) == (650.0, 2500.0)
    assert ts_ec["uncertainty"] is None
    assert ts_ec["standard_body"] == "TS-266"
    assert ts_ec["extraction_method"] == "layout-standard-v1"


def test_standard_limit_ph_column_needs_page_context():
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    md = (
        "Tablo 1.Sulardaki fiziksel ölçüm sonuçları\n"
        "T EC TDS\n"
        "WHO (2011) 600-\n"
        "6.5-8.5\n"
        "1000\n"
        "TS-266 (2005) 650-2500 6.5-9.5\n"
        "Tablo 2.Sulardaki kimyasal ölçüm sonuçları\n"
        "WHO (2011) 200 3000 - - 250 500 -\n"
        "TS-266 (2005) 200 250 250"
    )
    rows = extract_measurements(md, 6, blocks)
    limits = [r for r in rows if r.get("measurement_kind") == "regulatory_limit"]
    assert not any(r["value"] in (7.5, 8.0) for r in limits)
    assert any(r["value"] == 1575.0 for r in limits)


def test_standard_limit_rejects_distant_table_and_column():
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    for block in blocks:
        if block["kind"] == "paragraph" and block["text"].startswith("TS-266 (2005) 650"):
            block["layout"]["bbox"][1] += 30
            for word in block["layout"]["words"]:
                word["y"] += 30
                if word["text"] == "650-2500":
                    word["x"] += 10
    md = "Tablo 1.Sulardaki fiziksel ölçüm sonuçları\npH T EC TDS\nTS-266 (2005) 650-2500 6.5-9.5"
    rows = extract_measurements(md, 6, blocks)
    limits = [r for r in rows if r.get("measurement_kind") == "regulatory_limit"]
    assert not any(r["value"] == 1575.0 for r in limits)


def test_bare_uncertainty_from_preceding_ph_label_table():
    md = (
        "| Parametre |  |\n|---|---|\n| pH |  |\n| İletkenlik |  |\n"
        "\n"
        "## Konsantrasyon 5,00 ± 0,2 3,07 ± 0,7 mS/cm 54,4 ± 0,5 mg/L"
    )
    rows = extract_measurements(md, 3)
    assert any(r["value"] == 5.0 and r["unit_si"] == "" for r in rows)
    assert not any(r["value"] == 3.0 for r in rows)


def test_bridge_range_across_pipe_lines():
    md = (
        "| kaynak sularının sıcaklıkları 9.40-14.00oC, EC değerleri 210- |  |  |\n"
        "|---|---|---|\n"
        "| 580 μS/cm ve TDS değerleri 110-240 mg/L arasında | Kılınçaslan | kaynağı |"
    )
    rows = extract_measurements(md, 6)
    bridged = [r for r in rows if round(r["value"]) == 395]
    assert bridged and bridged[0]["unit_si"] == "mS/cm"
    assert bridged[0]["quote_span"] in md


def test_header_range_ignores_calendar_years():
    md = (
        "| 1990-2000 oC ve 9.40-14.00oC | Kılınçaslan | kaynağı |\n"
        "|---|---|---|\n"
        "| 1 | 11.80 | 7.34 |"
    )
    rows = extract_measurements(md, 6)
    assert not any(round(r["value"]) == 1995 for r in rows)
    assert any(round(r["value"], 2) == 11.7 for r in rows)


def test_empty_header_needs_ph_context():
    """Without a pH word, an empty column stays untyped."""
    md = (
        "Örnek Örnekleme Koordinat T EC TDS iken, diğer kaynaklarda\n"
        "| No | Z (m) | (OC) | (μS/cm) |  | mg/l |\n"
        "|---|---|---|---|---|---|\n"
        "| 1 | 1155 | 10.00 | 520 | 7.80 | 240 |"
    )
    rows = extract_measurements(md, 6)
    assert not any(r["value"] == 7.80 for r in rows)


def test_parenthetical_without_unit_is_not_a_measurement():
    md = "| Parametre | Değer | Birim |\n|---|---|---|\n| Örnek | 35 (Tablo 3) (%59) | mg/L |"
    rows = extract_measurements(md, 8)
    assert not any(r["value"] in (3.0, 59.0) for r in rows)


def test_flow_thousands_not_affected_by_mm_decimal_rule():
    rows = extract_measurements("Debi 104.000 m3/gün olarak ölçüldü.", 1)
    assert any(r["value"] == 104000.0 for r in rows)


def test_existing_range_still_extracted():
    """Control case: Turkish decimal range was already correct."""
    r = _one("Güllük dalyanının derinliği 0,5-3 m arasında olup.")
    assert (r["value"], r["uncertainty"], r["unit_si"]) == (1.75, 1.25, "m")
