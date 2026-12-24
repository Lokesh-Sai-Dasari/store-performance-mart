"""Ramp-up of new stores against the established-store median.

Input for every function is the `mart_new_store_ramp` table as a DataFrame:
one row per new store per month of age, with `sales_dollars`,
`established_median_sales` (the median established store in the same
county-size group in the same calendar month) and `sales_ratio`.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ramp_curve(ramp: pd.DataFrame, max_age: int = 24, by: str | None = None,
               value: str = "sales_ratio") -> pd.DataFrame:
    """Median (and quartiles) of `value` across stores at each month of age.

    Returns one row per age 1..max_age (per group when `by` is given) with
    n_stores, median, p25 and p75. Ages with no stores are left out.
    """
    df = ramp[(ramp["store_age_month"] >= 1) & (ramp["store_age_month"] <= max_age)]
    df = df[df[value].notna()]
    keys = ([by] if by else []) + ["store_age_month"]
    out = (
        df.groupby(keys)[value]
        .agg(n_stores="count",
             median="median",
             p25=lambda s: s.quantile(0.25),
             p75=lambda s: s.quantile(0.75))
        .reset_index()
        .sort_values(keys)
        .reset_index(drop=True)
    )
    return out


def first_age_at_or_above(curve: pd.DataFrame, threshold: float = 1.0,
                          from_age: int = 2) -> int | None:
    """First age (>= from_age) at which the median curve reaches the threshold.

    Month 1 is skipped by default because the first month holds the opening
    stock-up order, which is not a normal month of trade.
    """
    hit = curve[(curve["store_age_month"] >= from_age) & (curve["median"] >= threshold)]
    return int(hit["store_age_month"].min()) if len(hit) else None


def months_to_reach(ramp: pd.DataFrame, max_age: int = 24, window: int = 3,
                    threshold: float = 1.0, from_age: int = 2) -> pd.DataFrame:
    """For each store, the first age at which it reaches the established median.

    A store "reaches" the median at age k when its sales summed over the
    `window` months ending at k are at least `threshold` times the established
    median summed over the same months. The window never includes months
    before `from_age` (month 1 is the opening stock-up).

    Returns one row per store: months_observed (within max_age), reached_age
    (NaN if it never reached within the months observed).
    """
    df = ramp[(ramp["store_age_month"] >= 1) & (ramp["store_age_month"] <= max_age)]
    df = df.sort_values(["store_no", "store_age_month"])
    rows = []
    for store_no, g in df.groupby("store_no", sort=False):
        ages = g["store_age_month"].to_numpy()
        usable = ages >= from_age
        sales = np.where(usable, g["sales_dollars"].to_numpy(dtype=float), 0.0)
        bench = np.where(usable, g["established_median_sales"].to_numpy(dtype=float), 0.0)
        csum_s = np.concatenate([[0.0], np.cumsum(sales)])
        csum_b = np.concatenate([[0.0], np.cumsum(bench)])
        reached = np.nan
        first_full = from_age + window - 1
        for i, age in enumerate(ages):
            if age < first_full or i + 1 < window:
                continue
            # the window must be `window` consecutive ages ending at this age
            if ages[i - window + 1] != age - window + 1:
                continue
            s = csum_s[i + 1] - csum_s[i + 1 - window]
            b = csum_b[i + 1] - csum_b[i + 1 - window]
            if b > 0 and s >= threshold * b:
                reached = float(age)
                break
        rows.append({"store_no": store_no,
                     "months_observed": int(ages.max()),
                     "reached_age": reached})
    return pd.DataFrame(rows, columns=["store_no", "months_observed", "reached_age"])


def reach_summary(reach: pd.DataFrame, could_observe, max_age: int = 24) -> dict:
    """Headline counts for "how long to reach the established median".

    `could_observe` is the collection of store numbers that opened early
    enough for all `max_age` months to fall inside the data. Stores that
    opened too recently are left out, because "not yet" is not "never".
    """
    r = reach[reach["store_no"].isin(set(could_observe))]
    full = r[r["months_observed"] >= max_age]
    stopped = r[r["months_observed"] < max_age]
    reached = full[full["reached_age"].notna()]
    out = {
        "stores_opened_early_enough": int(len(r)),
        "stores_with_all_months": int(len(full)),
        "stopped_ordering_before_end": int(len(stopped)),
        "stopped_but_had_reached": int(stopped["reached_age"].notna().sum()),
        "reached_within_window": int(len(reached)),
        "never_reached_within_window": int(len(full) - len(reached)),
        "share_reached_within_window": float(len(reached) / len(full)) if len(full) else None,
        "median_months_among_reached": float(reached["reached_age"].median()) if len(reached) else None,
    }
    for k in (6, 12, 18, 24):
        if k <= max_age and len(full):
            out[f"share_reached_by_month_{k}"] = float((full["reached_age"] <= k).mean())
    return out


def cumulative_reach(reach: pd.DataFrame, max_age: int = 24) -> pd.DataFrame:
    """Share of fully observed stores that have reached the median by each age."""
    full = reach[reach["months_observed"] >= max_age]
    n = len(full)
    ages = np.arange(1, max_age + 1)
    share = [float((full["reached_age"] <= a).mean()) if n else np.nan for a in ages]
    return pd.DataFrame({"store_age_month": ages, "share_reached": share, "n_stores": n})
