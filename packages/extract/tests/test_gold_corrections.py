"""Tests for evidence-backed gold corrections."""

import json

from hydroindex_extract.gold_corrections import apply_corrections, deduplicate_gold


def test_correction_is_idempotent(tmp_path):
    labels_dir = tmp_path / "labels"
    labels_dir.mkdir()
    label_path = labels_dir / "labels_H2_table.json"
    original = {
        "stratum": "H2_table",
        "pages": [
            {
                "oai": "oai:dergipark.org.tr:article/411182",
                "page_no": 6,
                "gold": [
                    {
                        "value": 600,
                        "unit": "µS/cm",
                        "property": "conductivity",
                        "quote": "WHO (2011) 600-",
                    }
                ],
            }
        ],
    }
    label_path.write_text(json.dumps(original), encoding="utf-8")
    corrections = tmp_path / "corrections.json"
    corrections.write_text(
        json.dumps(
            [
                {
                    "oai": "oai:dergipark.org.tr:article/411182",
                    "page_no": 6,
                    "quote": "WHO (2011) 600-",
                    "value": 600,
                    "from_unit": "µS/cm",
                    "to_unit": "mg/L",
                    "from_property": "conductivity",
                    "to_property": "concentration",
                    "reason": "WordBox places value under mg/l column",
                }
            ]
        ),
        encoding="utf-8",
    )
    assert apply_corrections(labels_dir, corrections) == {"labels_H2_table.json": 1}
    assert apply_corrections(labels_dir, corrections) == {"labels_H2_table.json": 0}
    gold = json.loads(label_path.read_text(encoding="utf-8"))["pages"][0]["gold"][0]
    assert gold["unit"] == "mg/L" and gold["property"] == "concentration"
    assert gold["quote"] == "WHO (2011) 600-" and gold["value"] == 600
    corrections.write_text(
        json.dumps(
            [
                {
                    "oai": "oai:dergipark.org.tr:article/411182",
                    "page_no": 6,
                    "quote": "WHO (2011) 600-",
                    "value": 600,
                    "remove": True,
                    "reason": "test removal",
                }
            ]
        ),
        encoding="utf-8",
    )
    assert apply_corrections(labels_dir, corrections) == {"labels_H2_table.json": 1}
    gold = json.loads(label_path.read_text(encoding="utf-8"))["pages"][0]["gold"][0]
    assert gold["excluded"] is True and gold["exclusion_reason"] == "test removal"

    corrections.write_text(
        json.dumps(
            [
                {
                    "action": "add",
                    "oai": "oai:dergipark.org.tr:article/411182",
                    "page_no": 6,
                    "value": 7.3,
                    "unit": "t/y",
                    "property": "pollution_load",
                    "quote": "7.30 t/y",
                    "reason": "adjudicated independent annotation",
                }
            ]
        ),
        encoding="utf-8",
    )
    assert apply_corrections(labels_dir, corrections) == {"labels_H2_table.json": 1}
    assert apply_corrections(labels_dir, corrections) == {"labels_H2_table.json": 0}
    added = [
        item
        for item in json.loads(label_path.read_text(encoding="utf-8"))["pages"][0]["gold"]
        if item.get("added_by") == "adjudication"
    ]
    assert len(added) == 1 and added[0]["value"] == 7.3

    page = json.loads(label_path.read_text(encoding="utf-8"))["pages"][0]
    page["gold"].append(
        {
            "value": 7.3,
            "unit": "t/y",
            "property": "pollution_load",
            "quote": "7.30 t/y",
            "matched": False,
        }
    )
    label_path.write_text(json.dumps({"stratum": "H2_table", "pages": [page]}), encoding="utf-8")
    assert deduplicate_gold(labels_dir) == {"labels_H2_table.json": 1}
    assert deduplicate_gold(labels_dir) == {"labels_H2_table.json": 0}
    saved = json.loads(label_path.read_text(encoding="utf-8"))["pages"][0]
    excluded = [g for g in saved["gold"] if g.get("excluded")]
    assert any("duplicate" in item["exclusion_reason"] for item in excluded)
