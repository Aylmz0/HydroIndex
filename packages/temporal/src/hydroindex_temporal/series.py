"""Temporal aggregation and trend analysis (Phase 4).

Built for sparse yearly points (a handful of dated measurements per
body-property), not dense sensor series: yearly aggregation per
(water_body, property), Mann-Kendall trend with tie correction and
Sen's slope (pure Python, no new dependency), and ruptures breakpoints
where points suffice (n >= 6). Everything is a pure function over
Polars frames, except the point-series helpers which take plain
(year, value) pairs (the shape ruptures/numpy consume).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal, TypedDict

import polars as pl

# Minimum points for breakpoint detection (ruptures needs room).
_MIN_BREAKPOINT_N = 6

# Two-sided 5% significance level (95% confidence convention).
_MK_ALPHA = 0.05

# Ruptures penalty: uncalibrated default (sparse data cannot calibrate
# it honestly); revisit when dense series exist.
_RUPTURES_PEN = 10


class MKResult(TypedDict):
    """Mann-Kendall outcome (trend is a closed vocabulary)."""

    s: int
    tau: float
    p_value: float
    trend: Literal["up", "down", "flat"]
    sens_slope: float


def yearly_series(df: pl.DataFrame) -> pl.DataFrame:
    """Aggregate measurements to one row per (body, property, year).

    Years are extracted as the leading 4 digits (tolerates "2005-06");
    unparseable values are dropped, never guessed.

    Args:
        df: Frame with water_body_id, property_key, time_start,
            value_si columns. Rows without year are dropped.

    Returns:
        Frame with n, sorted source values, conflict flag, min/max and
        non-conflicting mean/first/last per group. Conflicting values are
        never averaged into a synthetic observation.
    """
    dated = (
        df.with_columns(
            pl.col("time_start")
            .cast(pl.String)
            .str.extract(r"(\d{4})", 1)
            .cast(pl.Int64, strict=False)
            .alias("year")
        )
        .filter(pl.col("year").is_not_null() & pl.col("value_si").is_not_null())
        .drop_nulls()
    )
    return (
        dated.group_by(["water_body_id", "property_key", "year"])
        .agg(
            pl.len().alias("n"),
            pl.col("value_si").sort().alias("values"),
            (pl.col("value_si").n_unique() > 1).alias("has_conflict"),
            pl.col("value_si").min().alias("min"),
            pl.col("value_si").max().alias("max"),
            pl.when(pl.col("value_si").n_unique() == 1)
            .then(pl.col("value_si").mean())
            .otherwise(None)
            .alias("mean"),
            pl.when(pl.col("value_si").n_unique() == 1)
            .then(pl.col("value_si").first())
            .otherwise(None)
            .alias("first"),
            pl.when(pl.col("value_si").n_unique() == 1)
            .then(pl.col("value_si").last())
            .otherwise(None)
            .alias("last"),
        )
        .sort(["water_body_id", "property_key", "year"])
    )


def rolling_mean(values: Sequence[float], window: int) -> list[float | None]:
    """Trailing rolling mean (None until the window fills).

    Args:
        values: Ordered values.
        window: Window size (>= 1).

    Returns:
        List with None for the first window-1 positions.
    """
    if window < 1:
        raise ValueError(f"window must be >= 1, got {window}")
    out: list[float | None] = [None] * len(values)
    for i in range(window - 1, len(values)):
        out[i] = sum(values[i - window + 1 : i + 1]) / window
    return out


def period_change(first: float, last: float) -> float | None:
    """Relative change from first to last ((last-first)/|first|).

    Args:
        first: Earlier value.
        last: Later value.

    Returns:
        Ratio, or None when the base is zero.
    """
    if first == 0:
        return None
    return (last - first) / abs(first)


def mann_kendall(points: Sequence[tuple[int, float]]) -> MKResult:
    """Mann-Kendall trend test with tie correction and Sen's slope.

    Normal approximation; ties shrink the variance term (without it,
    repeated values inflate significance).

    Args:
        points: (year, value) pairs, any order (sorted inside).

    Returns:
        MKResult dict. Fewer than 3 points yields p_value 1.0, "flat".
    """
    ordered = sorted(points)
    years = [p[0] for p in ordered]
    values = [p[1] for p in ordered]
    n = len(values)
    if n < 3:
        return {"s": 0, "tau": 0.0, "p_value": 1.0, "trend": "flat", "sens_slope": 0.0}
    stat_s = 0
    for i in range(n):
        for j in range(i + 1, n):
            stat_s += (values[j] > values[i]) - (values[j] < values[i])
    n_pairs = n * (n - 1) / 2
    tau = stat_s / n_pairs if n_pairs else 0.0
    tie_adjust = 0
    run = 1
    ranked = sorted(values)
    for i in range(1, n + 1):
        if i < n and ranked[i] == ranked[i - 1]:
            run += 1
        else:
            tie_adjust += run * (run - 1) * (2 * run + 5)
            run = 1
    var_s = (n * (n - 1) * (2 * n + 5) - tie_adjust) / 18
    z = (abs(stat_s) - 1) / math.sqrt(var_s) if var_s > 0 else 0.0
    p_value = 2 * (1 - 0.5 * (1 + math.erf(z / math.sqrt(2))))
    slopes = sorted(
        (values[j] - values[i]) / (years[j] - years[i])
        for i in range(n)
        for j in range(i + 1, n)
        if years[j] != years[i]
    )
    sens = slopes[len(slopes) // 2] if slopes else 0.0
    trend: Literal["up", "down", "flat"] = (
        "flat" if p_value >= _MK_ALPHA else ("up" if stat_s > 0 else "down")
    )
    return {"s": stat_s, "tau": tau, "p_value": p_value, "trend": trend, "sens_slope": sens}


def trends(series: pl.DataFrame) -> pl.DataFrame:
    """Mann-Kendall trend per (body, property) over non-conflicting years.

    Groups containing a conflicting year are omitted rather than averaged.

    Args:
        series: Output of yearly_series.

    Returns:
        Frame with water_body_id, property_key, n_years, trend,
        p_value, sens_slope_per_year.
    """
    rows = []
    clean = series
    if "has_conflict" in series.columns:
        conflicted = (
            series.filter(pl.col("has_conflict")).select(["water_body_id", "property_key"]).unique()
        )
        clean = series.join(conflicted, on=["water_body_id", "property_key"], how="anti")
    for (body, prop), group in clean.group_by(["water_body_id", "property_key"]):
        group = group.sort("year")
        mk = mann_kendall(list(zip(group["year"].to_list(), group["mean"].to_list(), strict=True)))
        rows.append(
            {
                "water_body_id": body,
                "property_key": prop,
                "n_years": group.height,
                "trend": mk["trend"],
                "p_value": mk["p_value"],
                "sens_slope_per_year": mk["sens_slope"],
            }
        )
    if not rows:
        return pl.DataFrame(
            schema={
                "water_body_id": pl.Int64,
                "property_key": pl.String,
                "n_years": pl.Int64,
                "trend": pl.String,
                "p_value": pl.Float64,
                "sens_slope_per_year": pl.Float64,
            }
        )
    return pl.DataFrame(rows)


def breakpoints(points: Sequence[tuple[int, float]]) -> list[int]:
    """Ruptures change points (Pelt, l2) as year values.

    Args:
        points: (year, value) pairs, any order (sorted inside).

    Returns:
        Breakpoint years — each the last stable year (change happens
        between it and the next point). Empty below _MIN_BREAKPOINT_N.
    """
    import numpy as np
    import ruptures as rpt

    ordered = sorted(points)
    years = [p[0] for p in ordered]
    values = [p[1] for p in ordered]
    if len(values) < _MIN_BREAKPOINT_N:
        return []
    signal = np.array(values, dtype=float).reshape(-1, 1)
    result = rpt.Pelt(model="l2").fit(signal).predict(pen=_RUPTURES_PEN)
    return [years[i - 1] for i in result[:-1] if 0 < i <= len(years)]


def load_gold(path: str) -> pl.DataFrame:
    """Load the gold measurements dataset for analysis.

    Args:
        path: Path to measurements.parquet (see normalize.gold).

    Returns:
        Frame with the analysis columns (body, property, year, value).
    """
    from pathlib import Path

    return (
        pl.scan_parquet(Path(path))
        .select("water_body_id", "property_key", "time_start", "value_si")
        .collect()
    )
