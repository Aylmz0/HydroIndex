"""Tests for independent annotation agreement."""

import json

from hydroindex_extract.annotation_agreement import compare


def test_compare_matches_same_value_unit_and_quote(tmp_path):
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir()
    (gold_dir / "labels_H2_table.json").write_text(
        json.dumps(
            {
                "stratum": "H2_table",
                "pages": [
                    {
                        "oai": "oai:x/1",
                        "page_no": 2,
                        "gold": [
                            {
                                "value": 656,
                                "unit": "km²",
                                "property": "area",
                                "quote": "alan 656 km²",
                            }
                        ],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    independent = tmp_path / "independent.jsonl"
    independent.write_text(
        json.dumps(
            {
                "oai": "oai:x/1",
                "page_no": 2,
                "value": 656,
                "unit": "km²",
                "property": "area",
                "quote": "656 km²",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    result = compare(gold_dir, [independent])
    assert result["gold_count"] == 1
    assert result["independent_count"] == 1
    assert result["matched"] == 1
    assert result["cohen_kappa"] == 1.0
