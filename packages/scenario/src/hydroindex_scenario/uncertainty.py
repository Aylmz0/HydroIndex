"""Deterministic seeded perturbation sampling without third-party runtime deps."""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence


def sample_perturbations(
    base: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    samples: int,
    *,
    seed: int,
) -> list[dict[str, float]]:
    """Create bounded multiplicative perturbations around base values."""
    if samples < 2 or samples > 10_000:
        raise ValueError("samples must be between 2 and 10000")
    generator = random.Random(seed)
    rows = []
    for index in range(samples):
        row = dict(base)
        for key, (low, high) in ranges.items():
            if key not in row:
                raise ValueError(f"unknown perturbation key: {key}")
            row[key] = row[key] * generator.uniform(low, high)
        row["sample_index"] = index
        rows.append(row)
    return rows


def _quantile(values: Sequence[float], fraction: float) -> float:
    """Return a linearly interpolated quantile."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("values must not be empty")
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def summarise(values: Sequence[float]) -> dict[str, float | list[float]]:
    """Return P10/P50/P90 and a bounded convergence curve."""
    if not values:
        raise ValueError("values must not be empty")
    curve = []
    for count in range(10, len(values) + 1, max(1, len(values) // 10)):
        window = values[:count]
        curve.append(round(_quantile(window, 0.5), 6))
    return {
        "p10": round(_quantile(values, 0.1), 6),
        "p50": round(_quantile(values, 0.5), 6),
        "p90": round(_quantile(values, 0.9), 6),
        "convergence": curve,
        "label": "assumption range, not measurement confidence interval",
    }
