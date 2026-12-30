"""Tests for the fixed-gold recall re-scoring harness."""

from __future__ import annotations

import json
from pathlib import Path

from hydroindex_extract.audit_recall_rerun import _match_gold_rows, _unit_si, rerun


def test_promil_is_not_read_as_metre():
    """The 'm' inside 'promil' must not become a length-unit match."""
    assert _unit_si("per 1000 (promil)") == "‰"
    assert _unit_si("promil") == "‰"


def test_known_units_still_resolve():
    assert _unit_si("mg/L") == "g/m³"
    assert _unit_si("pH") == ""
    assert _unit_si(None) is None


def test_matching_prefers_quote_evidence_over_row_order():
    text = "A 100 metre ölçüldü. B 100 metre ölçüldü."
    gold = [{"value": 100, "unit": "metre", "quote": "B 100 metre"}]
    rows = [
        {"value": 100.0, "unit_si": "m", "quote_span": "A 100 metre"},
        {"value": 100.0, "unit_si": "m", "quote_span": "B 100 metre"},
    ]
    hits, used = _match_gold_rows(gold, rows, text)
    assert hits == 1 and used == {1}


def test_rerun_uses_native_layout_sidecar(tmp_path):
    """The fixed gold text stays unchanged while native blocks add evidence."""
    fixture = Path(__file__).parent / "fixtures" / "standard_limit_layout.json"
    blocks = json.loads(fixture.read_text(encoding="utf-8"))
    text = "Tablo 1.Sulardaki fiziksel ölçüm sonuçları\npH T EC TDS\nWHO (2011) 600-"
    sample = tmp_path / "recall_sample.jsonl"
    sample.write_text(
        json.dumps(
            {
                "stratum": "H2_table",
                "oai": "oai:dergipark.org.tr:article/411182",
                "page_no": 6,
                "text": text,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "recall_blocks.json").write_text(
        json.dumps({"oai:dergipark.org.tr:article/411182|6": blocks}), encoding="utf-8"
    )
    labels = tmp_path / "labels_H2_table.json"
    labels.write_text(
        json.dumps(
            {
                "stratum": "H2_table",
                "pages": [
                    {
                        "oai": "oai:dergipark.org.tr:article/411182",
                        "page_no": 6,
                        "gold": [{"value": 600, "unit": "mg/L", "quote": "WHO (2011) 600-"}],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    report = rerun(sample, tmp_path)
    assert report["pooled_tp"] == 1
