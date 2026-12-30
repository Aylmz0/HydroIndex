"""Aggregate stratified page annotations into a corpus recall estimate.

The sampling unit is a page and the analysis unit is a gold measurement
occurrence. Weights are estimated gold volume per stratum:
``N_h * (t_h / n_h)``. The confidence interval resamples whole pages
(clusters) within each stratum, because occurrences on one page are not
independent. Wilson is reported only as a naive sensitivity check.

"""

from __future__ import annotations

import math
import random
from typing import Any

Z_95 = 1.959963984540054


def stratum_estimate(pages: list[dict]) -> dict[str, float | int]:
    """Return sample gold count and recall for one stratum."""
    gold = sum(int(p["gold_count"]) for p in pages)
    tp = sum(int(p["tp"]) for p in pages)
    return {"pages": len(pages), "gold": gold, "tp": tp, "recall": tp / gold if gold else 0.0}


def weighted_recall(
    labels: dict[str, Any], population_pages: dict[str, int]
) -> dict[str, float | int]:
    """Compute gold-volume-weighted recall across strata.

    Args:
        labels: Mapping stratum -> {"pages": [annotated page dicts]}.
        population_pages: N_h for each stratum from the sampling frame.

    Returns:
        Dict with recall, sample gold count and per-stratum estimates.
    """
    estimates: dict[str, dict[str, float | int]] = {}
    numerator = denominator = 0.0
    sample_gold = 0
    for stratum, payload in labels.items():
        pages = payload["pages"]
        est = stratum_estimate(pages)
        estimates[stratum] = est
        sample_gold += int(est["gold"])
        n_h = len(pages)
        if not n_h:
            continue
        weight = population_pages[stratum] * (int(est["gold"]) / n_h)
        numerator += weight * float(est["recall"])
        denominator += weight
    return {
        "recall": numerator / denominator if denominator else 0.0,
        "gold_sample": sample_gold,
        "strata": estimates,
    }


def cluster_bootstrap(
    labels: dict[str, Any],
    population_pages: dict[str, int],
    *,
    iterations: int = 400,
    seed: int = 20261123,
) -> dict[str, float]:
    """Percentile CI from within-stratum resampling of whole pages."""
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(iterations):
        resampled: dict[str, Any] = {}
        for stratum, payload in labels.items():
            pages = payload["pages"]
            resampled[stratum] = {"pages": [rng.choice(pages) for _ in pages] if pages else []}
        values.append(float(weighted_recall(resampled, population_pages)["recall"]))
    values.sort()

    def percentile(p: float) -> float:
        if not values:
            return 0.0
        index = min(len(values) - 1, max(0, int(round(p * (len(values) - 1)))))
        return values[index]

    estimate = float(weighted_recall(labels, population_pages)["recall"])
    return {"estimate": estimate, "low": percentile(0.025), "high": percentile(0.975)}


def pooled_wilson(tp: int, gold: int) -> dict[str, float]:
    """Naive occurrence-level Wilson interval (sensitivity only)."""
    if gold == 0:
        return {"estimate": 0.0, "low": 0.0, "high": 0.0}
    p = tp / gold
    z2 = Z_95**2
    denominator = 1 + z2 / gold
    center = (p + z2 / (2 * gold)) / denominator
    margin = Z_95 * math.sqrt(p * (1 - p) / gold + z2 / (4 * gold**2)) / denominator
    return {"estimate": p, "low": max(0.0, center - margin), "high": min(1.0, center + margin)}
