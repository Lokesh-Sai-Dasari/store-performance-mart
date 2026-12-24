"""Scoring, the baseline, the run-rate rule and the hold-out split."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from spm import forecast


def stores(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=["store_no", "county_size_group", "opening_month", "m1", "m2", "m3", "target"])
    df["opening_month"] = pd.to_datetime(df["opening_month"])
    df["opening_year"] = df["opening_month"].dt.year
    df["lines_3m"] = 30
    df["orders_3m"] = 6
    df["opened_at_reused_address"] = False
    return df


TRAIN = stores([
    ("a", "large", "2015-01-01", 900, 100, 100, 1000),   # growth 1000 / 200 = 5
    ("b", "large", "2015-06-01", 900, 200, 200, 2800),   # 7
    ("c", "large", "2016-02-01", 900, 300, 300, 5400),   # 9
    ("d", "small", "2016-03-01", 500, 100, 100, 400),    # 2
    ("e", "small", "2016-04-01", 500, 100, 100, 800),    # 4
])
TEST = stores([
    ("x", "large", "2019-01-01", 900, 150, 250, 3000),
    ("y", "small", "2019-05-01", 500, 0, 0, 100),
    ("z", "mid", "2019-07-01", 700, 50, 50, 600),
])


def test_score_matches_hand_calculation():
    s = forecast.score([100, 200, 400], [110, 150, 400])
    assert s["n"] == 3
    assert s["mae"] == pytest.approx(20.0)                    # (10 + 50 + 0) / 3
    assert s["median_abs_error"] == pytest.approx(10.0)
    assert s["median_abs_pct_error"] == pytest.approx(0.10)   # median of 0.10, 0.25, 0
    assert s["wape"] == pytest.approx(60 / 700)


def test_score_ignores_zero_actuals_in_percentage_error_only():
    s = forecast.score([0, 100], [50, 150])
    assert s["mae"] == pytest.approx(50.0)
    assert s["median_abs_pct_error"] == pytest.approx(0.5)


def test_score_rejects_mismatched_or_empty_input():
    with pytest.raises(ValueError):
        forecast.score([1, 2], [1])
    with pytest.raises(ValueError):
        forecast.score([], [])


def test_perfect_prediction_scores_zero():
    s = forecast.score([5, 10], [5, 10])
    assert (s["mae"], s["median_abs_error"], s["wape"]) == (0.0, 0.0, 0.0)


def test_baseline_is_the_training_median_of_the_same_group():
    pred = forecast.predict_baseline(TRAIN, TEST)
    # large: median(1000, 2800, 5400); small: median(400, 800); mid: no training stores -> overall median
    assert pred.tolist() == pytest.approx([2800, 600, 1000])


def test_run_rate_multiplies_months_2_and_3_by_the_group_growth():
    pred = forecast.predict_run_rate(TRAIN, TEST)
    # x: (150 + 250) x median(5, 7, 9) = 2800
    # y: nothing ordered in months 2-3 -> falls back to the small-group baseline, 600
    # z: (50 + 50) x overall median(5, 7, 9, 2, 4) = 500
    assert pred.tolist() == pytest.approx([2800, 600, 500])


def test_ridge_returns_one_finite_non_negative_prediction_per_store():
    pred = forecast.predict_ridge(TRAIN, TEST)
    assert pred.shape == (3,)
    assert np.isfinite(pred).all() and (pred > -1).all()


def test_split_keeps_only_training_stores_whose_first_year_is_over():
    data = pd.concat([TRAIN, TEST, stores([
        ("late", "large", "2018-03-01", 900, 100, 100, 1000),   # month 12 = 2019-02, inside the test period
        ("edge", "large", "2018-01-01", 900, 100, 100, 1000),   # month 12 = 2018-12, just in time
    ])], ignore_index=True)
    train, test = forecast.split_by_opening_year(data, [2019])
    assert set(test.store_no) == {"x", "y", "z"}
    assert set(train.store_no) == {"a", "b", "c", "d", "e", "edge"}
    assert not set(train.store_no) & set(test.store_no)


def test_evaluate_reports_every_method_and_a_better_model_beats_the_baseline():
    res = forecast.evaluate(pd.concat([TRAIN, TEST], ignore_index=True), [2019], min_train=3, min_test=2)
    assert res["train_stores"] == 5 and res["test_stores"] == 3
    assert set(res["scores"]) == set(forecast.METHODS)
    base = res["scores"][forecast.BASELINE]
    run_rate = res["scores"]["run-rate (months 2-3 x typical growth)"]
    assert base["mae"] == pytest.approx((200 + 500 + 400) / 3)
    assert run_rate["mae"] == pytest.approx((200 + 500 + 100) / 3)
    assert run_rate["mae"] < base["mae"]


def test_evaluate_declines_to_score_when_there_are_too_few_stores():
    res = forecast.evaluate(pd.concat([TRAIN, TEST], ignore_index=True), [2019], min_train=50, min_test=2)
    assert "scores" not in res and "skipped" in res


def test_build_dataset_needs_twelve_complete_months():
    fact_rows = []
    for store, months in (("full", 12), ("short", 8)):
        for age in range(1, months + 1):
            fact_rows.append({"store_no": store, "store_age_month": age, "sales_dollars": 100.0 * age,
                              "order_lines": 10, "orders": 2, "is_complete_month": True})
    dim = pd.DataFrame({"store_no": ["full", "short"], "cohort": ["new", "new"],
                        "county_size_group": ["mid", "mid"],
                        "opening_month": pd.to_datetime(["2015-01-01", "2015-01-01"]),
                        "opened_at_reused_address": [False, True]})
    data = forecast.build_dataset(pd.DataFrame(fact_rows), dim)
    assert data.store_no.tolist() == ["full"]
    row = data.iloc[0]
    assert (row.m1, row.m2, row.m3) == (100.0, 200.0, 300.0)
    assert row.target == sum(100.0 * a for a in range(4, 13))
    assert (row.lines_3m, row.orders_3m) == (30, 6)
