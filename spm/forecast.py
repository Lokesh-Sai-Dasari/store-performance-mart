"""Predict a new store's sales in months 4-12 from its first 3 months.

Three methods are scored on stores held out by opening year:

  baseline   the median months-4-12 total of earlier new stores in the same
             county-size group (uses nothing about the store itself)
  run-rate   the store's own month 2 + month 3 sales, multiplied by the
             typical growth earlier stores in the same group showed from
             months 2-3 to months 4-12
  ridge      a regularised linear regression on the first three months

Only stores whose twelfth month had already finished before the test period
starts are used for training, so nothing from the future leaks in.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

GROUPS = ("large", "mid", "small")


def build_dataset(fact: pd.DataFrame, stores: pd.DataFrame) -> pd.DataFrame:
    """One row per new store that has 12 complete months on record.

    `fact` needs store_no, store_age_month, sales_dollars, order_lines, orders,
    is_complete_month. `stores` needs store_no, cohort, county_size_group,
    opening_month, opened_at_reused_address.
    """
    f = fact[(fact["is_complete_month"]) & (fact["store_age_month"] <= 12)].copy()
    f["sales_dollars"] = f["sales_dollars"].astype(float)
    new = stores[(stores["cohort"] == "new") & (stores["county_size_group"].isin(GROUPS))]
    f = f[f["store_no"].isin(new["store_no"])]
    n_months = f.groupby("store_no")["store_age_month"].nunique()
    keep = n_months[n_months == 12].index
    f = f[f["store_no"].isin(keep)]

    wide = f.pivot(index="store_no", columns="store_age_month", values="sales_dollars")
    out = pd.DataFrame({
        "m1": wide[1], "m2": wide[2], "m3": wide[3],
        "target": wide[[4, 5, 6, 7, 8, 9, 10, 11, 12]].sum(axis=1),
    })
    early = f[f["store_age_month"] <= 3].groupby("store_no")[["order_lines", "orders"]].sum()
    out["lines_3m"] = early["order_lines"]
    out["orders_3m"] = early["orders"]
    out = out.join(new.set_index("store_no")[
        ["county_size_group", "opening_month", "opened_at_reused_address"]])
    out["opening_month"] = pd.to_datetime(out["opening_month"])
    out["opening_year"] = out["opening_month"].dt.year
    return out.reset_index()


def split_by_opening_year(data: pd.DataFrame, test_years) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Test = stores opened in `test_years`. Train = stores whose month 12
    ended before the first test year began."""
    test_years = sorted(test_years)
    test = data[data["opening_year"].isin(test_years)]
    test_start = pd.Timestamp(year=test_years[0], month=1, day=1)
    month12 = data["opening_month"] + pd.DateOffset(months=11)
    train = data[month12 < test_start]
    return train, test


def predict_baseline(train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    overall = train["target"].median()
    by_group = train.groupby("county_size_group")["target"].median()
    return test["county_size_group"].map(by_group).fillna(overall).to_numpy(dtype=float)


def predict_run_rate(train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    def ratio_table(df):
        base = df["m2"] + df["m3"]
        ok = base > 0
        return (df.loc[ok, "target"] / base[ok])
    ratios = ratio_table(train)
    overall = ratios.median()
    by_group = ratios.groupby(train.loc[ratios.index, "county_size_group"]).median()
    mult = test["county_size_group"].map(by_group).fillna(overall).to_numpy(dtype=float)
    base = (test["m2"] + test["m3"]).to_numpy(dtype=float)
    pred = np.clip(base, 0, None) * mult
    # a store with nothing ordered in months 2-3 gets the baseline instead
    fallback = predict_baseline(train, test)
    return np.where(base > 0, pred, fallback)


def _design(df: pd.DataFrame) -> np.ndarray:
    def lg(col):
        return np.log1p(np.clip(df[col].to_numpy(dtype=float), 0, None))
    cols = [lg("m1"), lg("m2"), lg("m3"), lg("lines_3m"), lg("orders_3m"),
            df["opened_at_reused_address"].to_numpy(dtype=float)]
    for g in GROUPS[:-1]:
        cols.append((df["county_size_group"] == g).to_numpy(dtype=float))
    return np.column_stack(cols)


def predict_ridge(train: pd.DataFrame, test: pd.DataFrame) -> np.ndarray:
    y = np.log1p(np.clip(train["target"].to_numpy(dtype=float), 0, None))
    model = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 21)))
    model.fit(_design(train), y)
    return np.expm1(model.predict(_design(test)))


def score(actual, predicted) -> dict:
    """Error measures for one method. All in dollars except the two shares."""
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    if a.shape != p.shape:
        raise ValueError("actual and predicted must have the same length")
    if len(a) == 0:
        raise ValueError("nothing to score")
    err = np.abs(a - p)
    positive = a > 0
    return {
        "n": int(len(a)),
        "mae": float(err.mean()),
        "median_abs_error": float(np.median(err)),
        # median of |error| / actual, over stores with actual > 0
        "median_abs_pct_error": float(np.median(err[positive] / a[positive])) if positive.any() else None,
        # total absolute error as a share of total actual sales
        "wape": float(err.sum() / a.sum()) if a.sum() > 0 else None,
    }


def bootstrap_mae_difference(actual, pred_model, pred_base, n_boot: int = 2000,
                             seed: int = 0) -> dict:
    """95% interval for MAE(model) - MAE(baseline), resampling stores."""
    a = np.asarray(actual, dtype=float)
    em = np.abs(a - np.asarray(pred_model, dtype=float))
    eb = np.abs(a - np.asarray(pred_base, dtype=float))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(a), size=(n_boot, len(a)))
    diffs = em[idx].mean(axis=1) - eb[idx].mean(axis=1)
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return {"difference": float(em.mean() - eb.mean()), "ci_low": float(lo), "ci_high": float(hi)}


METHODS = {
    "baseline (county-size-group median)": predict_baseline,
    "run-rate (months 2-3 x typical growth)": predict_run_rate,
    "ridge regression on first 3 months": predict_ridge,
}
BASELINE = "baseline (county-size-group median)"


def evaluate(data: pd.DataFrame, test_years, min_train: int = 10, min_test: int = 5) -> dict:
    """Fit on the training stores, score every method on the held-out stores."""
    train, test = split_by_opening_year(data, test_years)
    result = {
        "test_opening_years": [int(y) for y in sorted(test_years)],
        "train_stores": int(len(train)),
        "test_stores": int(len(test)),
        "train_opening_months": [str(train["opening_month"].min().date()),
                                 str(train["opening_month"].max().date())] if len(train) else None,
    }
    if len(train) < min_train or len(test) < min_test:
        result["skipped"] = (f"needs at least {min_train} training and {min_test} test stores")
        return result
    preds = {name: fn(train, test) for name, fn in METHODS.items()}
    actual = test["target"].to_numpy(dtype=float)
    result["actual_median"] = float(np.median(actual))
    result["actual_mean"] = float(actual.mean())
    result["scores"] = {name: score(actual, p) for name, p in preds.items()}
    result["vs_baseline"] = {
        name: bootstrap_mae_difference(actual, p, preds[BASELINE])
        for name, p in preds.items() if name != BASELINE
    }
    result["predictions"] = pd.DataFrame({"store_no": test["store_no"].to_numpy(),
                                          "opening_year": test["opening_year"].to_numpy(),
                                          "actual": actual, **preds})
    return result


def evaluate_rolling(data: pd.DataFrame, years, min_train: int = 10, min_test: int = 5) -> dict:
    """One-year-at-a-time check: for each year, train only on earlier stores."""
    frames = []
    for year in years:
        res = evaluate(data, [year], min_train, min_test)
        if "predictions" in res:
            frames.append(res["predictions"])
    if not frames:
        return {"skipped": "no year had enough stores"}
    allp = pd.concat(frames, ignore_index=True)
    actual = allp["actual"].to_numpy()
    return {
        "years": sorted(int(y) for y in allp["opening_year"].unique()),
        "test_stores": int(len(allp)),
        "scores": {name: score(actual, allp[name].to_numpy()) for name in METHODS},
        "by_year": {
            int(y): {name: score(g["actual"].to_numpy(), g[name].to_numpy())["mae"] for name in METHODS}
            for y, g in allp.groupby("opening_year")
        },
    }
