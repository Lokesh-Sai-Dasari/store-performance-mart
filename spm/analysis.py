"""Run the three analyses on a built mart and collect every reported number."""
from __future__ import annotations

import duckdb
import pandas as pd

from . import forecast, ramp, segments

RAMP_MONTHS = 24


def _records(df: pd.DataFrame, digits: int = 4) -> list[dict]:
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d")
        elif pd.api.types.is_float_dtype(out[col]):
            out[col] = out[col].round(digits)
    return [{k: (None if pd.isna(v) else v) for k, v in row.items()}
            for row in out.to_dict(orient="records")]


def data_summary(con: duckdb.DuckDBPyConnection) -> dict:
    one = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    p = con.execute("SELECT * FROM mart_params").df().iloc[0]
    raw_rows = one("SELECT count(*) FROM raw_sales")[0]
    stg_rows, dollars, bottles, orders = one(
        "SELECT count(*), sum(sales_dollars), sum(bottles), count(DISTINCT order_id) FROM stg_sales")
    stores = con.execute(
        """SELECT cohort, county_size_group, count(*) AS stores,
                  count(*) FILTER (WHERE opened_at_reused_address) AS at_reused_address,
                  count(*) FILTER (WHERE is_active) AS active
           FROM dim_store GROUP BY ALL ORDER BY ALL""").df()
    by_year = con.execute(
        """SELECT opening_year, count(*) AS new_stores,
                  count(*) FILTER (WHERE opened_at_reused_address) AS at_reused_address
           FROM dim_store WHERE cohort = 'new' GROUP BY 1 ORDER BY 1""").df()
    new = stores[stores.cohort == "new"]
    return {
        "raw_rows": int(raw_rows),
        "staged_rows": int(stg_rows),
        "rejected_rows": int(one("SELECT count(*) FROM stg_rejects")[0]),
        "total_dollars": float(dollars),
        "total_bottles": int(bottles),
        "distinct_orders": int(orders),
        "first_order_date": str(pd.Timestamp(p.first_date).date()),
        "last_order_date": str(pd.Timestamp(p.last_date).date()),
        "last_complete_month": str(pd.Timestamp(p.data_last_complete_month).date()),
        "new_store_cutoff_month": str(pd.Timestamp(p.new_store_cutoff_month).date()),
        "stores": int(stores.stores.sum()),
        "stores_present_at_start": int(stores[stores.cohort == "present_at_start"].stores.sum()),
        "new_stores": int(new.stores.sum()),
        "new_stores_at_reused_address": int(new.at_reused_address.sum()),
        "active_stores": int(stores.active.sum()),
        "fact_rows": int(one("SELECT count(*) FROM fact_store_month")[0]),
        "fact_rows_with_orders": int(one("SELECT count(*) FROM fact_store_month WHERE has_orders")[0]),
        "dim_date_rows": int(one("SELECT count(*) FROM dim_date")[0]),
        "stores_by_cohort_and_county_size": _records(stores),
        "new_stores_by_opening_year": _records(by_year),
    }


def ramp_analysis(con: duckdb.DuckDBPyConnection) -> tuple[dict, dict]:
    r = con.execute(
        "SELECT * FROM mart_new_store_ramp WHERE county_size_group <> 'unknown'").df()
    could_observe = con.execute(
        f"""SELECT store_no FROM dim_store, mart_params
            WHERE cohort = 'new' AND county_size_group <> 'unknown'
              AND datediff('month', opening_month, data_last_complete_month) + 1 >= {RAMP_MONTHS}"""
    ).df()["store_no"]

    r["site_type"] = r["opened_at_reused_address"].map(
        {True: "address used by an earlier store", False: "first store at the address"})
    overall = ramp.ramp_curve(r, RAMP_MONTHS)
    by_group = ramp.ramp_curve(r, RAMP_MONTHS, by="county_size_group")
    by_site = ramp.ramp_curve(r, RAMP_MONTHS, by="site_type")
    lines = ramp.ramp_curve(r, RAMP_MONTHS, value="lines_ratio")

    reach = ramp.months_to_reach(r, RAMP_MONTHS)
    reach_ok = reach[reach.store_no.isin(set(could_observe))]
    site = r.drop_duplicates("store_no").set_index("store_no")["site_type"]

    def at(curve, age):
        row = curve[curve.store_age_month == age]
        return float(row["median"].iloc[0]) if len(row) else None

    metrics = {
        "ramp_months": RAMP_MONTHS,
        "new_stores_in_ramp": int(r.store_no.nunique()),
        "median_share_of_established": {f"month_{a}": at(overall, a) for a in (1, 2, 3, 6, 12, 18, 24)},
        "median_order_lines_share_of_established": {f"month_{a}": at(lines, a) for a in (1, 2, 6, 12, 24)},
        "first_month_median_curve_reaches_established": ramp.first_age_at_or_above(overall),
        "reach": ramp.reach_summary(reach, could_observe, RAMP_MONTHS),
        "reach_by_site_type": {
            name: ramp.reach_summary(reach[reach.store_no.map(site) == name], could_observe, RAMP_MONTHS)
            for name in sorted(site.unique())
        },
        "curve_overall": _records(overall),
        "curve_by_county_size": _records(by_group),
        "curve_by_site_type": _records(by_site),
    }
    full = reach_ok[reach_ok.months_observed >= RAMP_MONTHS]
    never = full[full.reached_age.isna()].store_no
    late = r[(r.store_no.isin(set(never))) & (r.store_age_month.between(RAMP_MONTHS - 5, RAMP_MONTHS))]
    if len(late):
        per_store = late.groupby("store_no").apply(
            lambda g: g.sales_dollars.sum() / g.established_median_sales.sum(), include_groups=False)
        metrics["never_reached_median_share_in_last_6_months"] = float(per_store.median())
    cumulative = ramp.cumulative_reach(reach_ok, RAMP_MONTHS)
    metrics["cumulative_reach"] = _records(cumulative)
    frames = {"overall": overall, "by_group": by_group, "by_site": by_site,
              "cumulative": cumulative, "reach": reach_ok}
    return metrics, frames


def segment_analysis(con: duckdb.DuckDBPyConnection) -> tuple[dict, dict]:
    profile = con.execute(
        "SELECT * FROM mart_store_profile WHERE is_active AND county_population IS NOT NULL").df()
    seg = segments.segment_stores(profile)
    metrics = {
        "stores_classified": seg["n_stores"],
        "who": "stores still ordering in the last three complete months, with at least 12 months on record",
        "method": "k-means on 9 standardised measures; k chosen by silhouette score among 4, 5, 6",
        "k": seg["k"],
        "silhouette_by_k": seg["silhouette_by_k"],
        "stability_adjusted_rand_min": seg["stability_ari_min"],
        "stability_adjusted_rand_mean": seg["stability_ari_mean"],
        "segments": _records(seg["summary"]),
    }
    return metrics, {"summary": seg["summary"], "assignments": seg["assignments"]}


def forecast_analysis(con: duckdb.DuckDBPyConnection, test_years, rolling_years) -> tuple[dict, dict]:
    fact = con.execute(
        """SELECT store_no, store_age_month, sales_dollars, order_lines, orders, is_complete_month
           FROM fact_store_month WHERE store_age_month <= 12""").df()
    stores = con.execute("SELECT * FROM dim_store").df()
    data = forecast.build_dataset(fact, stores)
    n_new = int(((stores.cohort == "new") & stores.county_size_group.isin(forecast.GROUPS)).sum())
    main = forecast.evaluate(data, test_years)
    rolling = forecast.evaluate_rolling(data, rolling_years)
    preds = main.pop("predictions", None)
    metrics = {
        "target": "total dollars ordered in months 4-12 after opening",
        "inputs": "dollars in months 1, 2 and 3; order lines and orders in months 1-3; "
                  "county-size group; whether the address was used by an earlier store",
        "new_stores": n_new,
        "stores_with_12_complete_months": int(len(data)),
        "holdout": main,
        "rolling_one_year_at_a_time": rolling,
    }
    return metrics, {"predictions": preds}


def run_all(con: duckdb.DuckDBPyConnection, checks: pd.DataFrame, test_years, rolling_years):
    metrics = {"data": data_summary(con)}
    metrics["quality_checks"] = _records(checks, digits=4)
    nve = con.execute("SELECT * FROM mart_new_vs_established").df()
    nve["county_size_group"] = nve["county_size_group"].fillna("all")
    metrics["new_vs_established_last_12_months"] = _records(nve, digits=2)
    frames = {"new_vs_established": nve}
    metrics["ramp"], frames["ramp"] = ramp_analysis(con)
    metrics["segments"], frames["segments"] = segment_analysis(con)
    metrics["forecast"], frames["forecast"] = forecast_analysis(con, test_years, rolling_years)
    return metrics, frames
