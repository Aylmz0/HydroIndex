"""Tests for full-corpus recall aggregation."""

from hydroindex_extract.audit_recall_results import (
    cluster_bootstrap,
    pooled_wilson,
    weighted_recall,
)

STRATA = {"H1_prose": 76349, "H2_table": 57050, "H3_junk_formula": 1575, "H4_low_text": 6025}


def _pages(tp, gold):
    return [{"gold_count": g, "tp": t, "fn": g - t, "fp": 0} for t, g in zip(tp, gold, strict=True)]


def test_weighted_recall_uses_gold_volume():
    labels = {
        "H1_prose": {"pages": _pages([9, 9], [10, 10])},
        "H2_table": {"pages": _pages([1, 1], [10, 10])},
        "H3_junk_formula": {"pages": _pages([0, 0], [0, 0])},
        "H4_low_text": {"pages": _pages([0, 0], [0, 0])},
    }
    result = weighted_recall(labels, STRATA)
    # Equal sample gold, but H1 has more population pages, so its weight
    # is larger: (76349*0.9 + 57050*0.1) / (76349 + 57050) = 0.558.
    assert round(result["recall"], 3) == 0.558
    assert result["gold_sample"] == 40


def test_cluster_bootstrap_is_deterministic():
    labels = {
        "H1_prose": {"pages": _pages([9, 8, 10], [10, 10, 10])},
        "H2_table": {"pages": _pages([5, 6, 4], [10, 10, 10])},
        "H3_junk_formula": {"pages": _pages([0, 0, 0], [0, 0, 0])},
        "H4_low_text": {"pages": _pages([0, 0, 0], [0, 0, 0])},
    }
    a = cluster_bootstrap(labels, STRATA, iterations=50, seed=7)
    b = cluster_bootstrap(labels, STRATA, iterations=50, seed=7)
    assert a == b
    assert a["low"] <= a["estimate"] <= a["high"]


def test_wilson_sensitivity():
    interval = pooled_wilson(tp=18, gold=20)
    assert interval["low"] < 0.9 < interval["high"]
    assert round(interval["estimate"], 2) == 0.9
