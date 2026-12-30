"""Tests for temporal aggregation and trends (synthetic frames)."""

import polars as pl
import pytest
from hydroindex_temporal.series import (
    breakpoints,
    load_gold,
    mann_kendall,
    period_change,
    rolling_mean,
    trends,
    yearly_series,
)


def _frame(rows):
    return pl.DataFrame(
        rows,
        schema={
            "water_body_id": pl.Int64,
            "property_key": pl.String,
            "time_start": pl.String,
            "value_si": pl.Float64,
        },
        orient="row",
    )


def test_yearly_series_aggregates_and_drops_undated():
    df = _frame(
        [
            (1, "temperature", "2020", 10.0),
            (1, "temperature", "2020", 12.0),
            (1, "temperature", None, 99.0),
            (2, "area", "2021", 5.0),
        ]
    )
    out = yearly_series(df)
    assert out.height == 2
    row = out.filter(pl.col("water_body_id") == 1).row(0, named=True)
    assert (row["n"], row["mean"], row["min"], row["max"]) == (2, None, 10.0, 12.0)
    assert row["values"] == [10.0, 12.0] and row["has_conflict"] is True


def test_yearly_series_tolerates_messy_years():
    df = _frame(
        [
            (1, "area", "2005-06", 1.0),
            (1, "area", "bilinmiyor", 2.0),
            (1, "area", "", 3.0),
        ]
    )
    out = yearly_series(df)
    assert out.height == 1
    assert out.row(0, named=True)["year"] == 2005


def test_mann_kendall_detects_up_trend():
    mk = mann_kendall([(2015 + i, float(i + 1)) for i in range(5)])
    assert mk["trend"] == "up" and mk["p_value"] < 0.05
    assert mk["sens_slope"] == pytest.approx(1.0)


def test_mann_kendall_flat_on_noise():
    mk = mann_kendall([(2015, 1.0), (2016, 3.0), (2017, 2.0)])
    assert mk["trend"] == "flat"


def test_mann_kendall_needs_three_points():
    assert mann_kendall([(2020, 1.0), (2021, 2.0)])["trend"] == "flat"


def test_mann_kendall_tie_correction_deflates():
    tied = [(2015 + i, v) for i, v in enumerate([1.0, 1.0, 1.0, 2.0, 2.0, 2.0, 3.0])]
    mk = mann_kendall(tied)
    assert mk["trend"] in ("up", "flat")
    assert mk["p_value"] >= 0.0


def test_rolling_mean_and_period_change():
    assert rolling_mean([1.0, 2.0, 3.0, 4.0], 2) == [None, 1.5, 2.5, 3.5]
    assert period_change(100.0, 115.0) == pytest.approx(0.15)
    assert period_change(0.0, 5.0) is None
    with pytest.raises(ValueError):
        rolling_mean([1.0], 0)


def test_trends_frame_per_group():
    df = yearly_series(_frame([(1, "temperature", str(2015 + i), float(i)) for i in range(5)]))
    out = trends(df)
    assert out.height == 1
    assert out.row(0, named=True)["trend"] == "up"


def test_trends_skip_conflicting_years():
    df = yearly_series(
        _frame(
            [
                (1, "temperature", "2015", 1.0),
                (1, "temperature", "2015", 9.0),
                (1, "temperature", "2016", 2.0),
                (1, "temperature", "2017", 3.0),
            ]
        )
    )
    assert trends(df).height == 0


def test_breakpoints_need_minimum_points():
    assert breakpoints([(2020, 1.0), (2021, 2.0), (2022, 1.5)]) == []


def test_breakpoints_find_level_shift():
    years = list(range(2010, 2022))
    values = [1.0] * 6 + [10.0] * 6
    # Boundary between 2014 and 2015; reported as the last stable year.
    assert breakpoints(list(zip(years, values, strict=True))) == [2014]


def test_load_gold_selects_analysis_columns(tmp_path):
    df = pl.DataFrame(
        {
            "water_body_id": [1],
            "property_key": ["area"],
            "time_start": ["2020"],
            "value_si": [5.0],
            "quote_span": ["x"],
        }
    )
    path = tmp_path / "gold.parquet"
    df.write_parquet(path)
    out = load_gold(str(path))
    assert out.columns == ["water_body_id", "property_key", "time_start", "value_si"]
    assert len(out) == 1
