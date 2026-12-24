"""The ramp-curve functions on small frames worked out by hand."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from spm import ramp


def frame(stores: dict[str, list[float]], bench: float = 100.0) -> pd.DataFrame:
    """stores: store_no -> sales for ages 1, 2, 3, ... The established median is `bench`."""
    rows = []
    for store_no, sales in stores.items():
        for age, s in enumerate(sales, start=1):
            rows.append({"store_no": store_no, "store_age_month": age, "sales_dollars": float(s),
                         "established_median_sales": bench, "sales_ratio": s / bench})
    return pd.DataFrame(rows)


def test_ramp_curve_is_the_median_ratio_at_each_age():
    df = frame({"a": [100, 20, 40], "b": [100, 60, 80], "c": [100, 100, 120]})
    curve = ramp.ramp_curve(df, max_age=3)
    assert curve["store_age_month"].tolist() == [1, 2, 3]
    assert curve["n_stores"].tolist() == [3, 3, 3]
    assert curve["median"].tolist() == pytest.approx([1.0, 0.6, 0.8])
    assert curve["p25"].tolist() == pytest.approx([1.0, 0.4, 0.6])
    assert curve["p75"].tolist() == pytest.approx([1.0, 0.8, 1.0])


def test_ramp_curve_counts_only_stores_still_open_at_each_age():
    df = frame({"a": [50, 50, 50, 50], "b": [150, 150]})
    curve = ramp.ramp_curve(df, max_age=4)
    assert curve["n_stores"].tolist() == [2, 2, 1, 1]
    assert curve["median"].tolist() == pytest.approx([1.0, 1.0, 0.5, 0.5])


def test_ramp_curve_by_group_and_max_age():
    df = frame({"a": [10, 20, 30], "b": [30, 40, 50]})
    df["county_size_group"] = df["store_no"].map({"a": "small", "b": "large"})
    curve = ramp.ramp_curve(df, max_age=2, by="county_size_group")
    assert len(curve) == 4
    large = curve[curve.county_size_group == "large"]
    assert large["median"].tolist() == pytest.approx([0.3, 0.4])


def test_first_age_at_or_above_skips_the_opening_month():
    curve = pd.DataFrame({"store_age_month": [1, 2, 3, 4], "median": [1.2, 0.5, 0.9, 1.0]})
    assert ramp.first_age_at_or_above(curve) == 4
    assert ramp.first_age_at_or_above(curve, threshold=1.1) is None
    assert ramp.first_age_at_or_above(curve, from_age=1) == 1


def test_months_to_reach_uses_a_three_month_window_and_ignores_month_one():
    df = frame({
        # huge opening order, then always below: never reaches
        "stockup": [900, 50, 50, 50, 50, 50],
        # ages 2-4 sum to 300 = 3 x 100: reaches at the first age the test allows
        "fast": [0, 100, 100, 100, 100, 100],
        # ages 4-6 are the first three in a row that sum to 300
        "slow": [0, 50, 50, 100, 100, 100],
        # one big month is not enough if the three-month total is short
        "spike": [0, 0, 250, 0, 0, 0],
    })
    reach = ramp.months_to_reach(df, max_age=6).set_index("store_no")
    assert np.isnan(reach.loc["stockup", "reached_age"])
    assert reach.loc["fast", "reached_age"] == 4
    assert reach.loc["slow", "reached_age"] == 6
    assert np.isnan(reach.loc["spike", "reached_age"])
    assert reach["months_observed"].tolist() == [6, 6, 6, 6]


def test_reach_summary_separates_never_from_not_yet():
    df = frame({
        "reached": [0, 100, 100, 100, 100, 100],
        "never": [0, 10, 10, 10, 10, 10],
        "closed_early": [0, 10, 10],
        "too_recent": [0, 100, 100, 100],
    })
    reach = ramp.months_to_reach(df, max_age=6)
    summary = ramp.reach_summary(reach, could_observe=["reached", "never", "closed_early"], max_age=6)
    assert summary["stores_opened_early_enough"] == 3
    assert summary["stores_with_all_months"] == 2
    assert summary["stopped_ordering_before_end"] == 1
    assert summary["reached_within_window"] == 1
    assert summary["never_reached_within_window"] == 1
    assert summary["share_reached_within_window"] == pytest.approx(0.5)
    assert summary["median_months_among_reached"] == 4


def test_cumulative_reach_rises_to_the_final_share():
    df = frame({"x": [0, 100, 100, 100, 100, 100], "y": [0, 50, 50, 100, 100, 100], "z": [0, 1, 1, 1, 1, 1]})
    cum = ramp.cumulative_reach(ramp.months_to_reach(df, max_age=6), max_age=6)
    assert cum["share_reached"].tolist() == pytest.approx([0, 0, 0, 1 / 3, 1 / 3, 2 / 3])
