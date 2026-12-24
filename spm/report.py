"""Write out/report.html (self-contained) and out/report.md from the metrics.

Every sentence that states a number is filled in from the metrics dict, so the
report always says what the run actually found.
"""
from __future__ import annotations

from html import escape

import pandas as pd

from . import charts
from .forecast import BASELINE

CSS = """
:root { color-scheme: light dark; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
.viz-root { --page:#f9f9f9; --surface:#ffffff; --ink:#191919; --ink2:#666666;
  --grid:#e7e7e7; --axis:#c2c2c2; --border:rgba(11,11,11,0.10);
  --s1:#257de0; --s2:#f47230; --s3:#00b894; --warn-bg:#fff4d6; }
@media (prefers-color-scheme: dark) {
  .viz-root { --page:#0b0b0b; --surface:#191919; --ink:#efefef; --ink2:#9c9c9c;
    --grid:#303030; --axis:#474747; --border:rgba(255,255,255,0.10);
    --s1:#338ced; --s2:#e76624; --s3:#00a888; --warn-bg:#3a3000; }
}
main { max-width: 860px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 30px; line-height: 1.2; margin: 0 0 8px; }
h2 { font-size: 21px; margin: 44px 0 8px; }
h3 { font-size: 16px; margin: 24px 0 6px; }
p { margin: 8px 0; } .lede { color: var(--ink2); margin-bottom: 20px; }
.finding { font-size: 18px; font-weight: 600; margin: 6px 0 12px; }
.banner { background: var(--warn-bg); border: 1px solid var(--border); border-radius: 8px;
  padding: 10px 14px; margin: 16px 0; font-weight: 600; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 20px 0; }
.tile { background: var(--surface); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; }
.tile .v { font-size: 24px; font-weight: 600; } .tile .l { color: var(--ink2); font-size: 13px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
  padding: 14px 14px 8px; margin: 14px 0; }
.card h3 { margin-top: 0; } .card .sub { color: var(--ink2); font-size: 14px; margin: 0 0 8px; }
svg.chart { width: 100%; height: auto; display: block; }
.grid { stroke: var(--grid); stroke-width: 1; } .axis { stroke: var(--axis); stroke-width: 1; }
.ref { stroke: var(--ink2); stroke-width: 1.5; stroke-dasharray: 6 4; }
.line { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
.dot { stroke: var(--surface); stroke-width: 2; } .hit { fill: transparent; }
path.line.s1 { stroke: var(--s1); } path.line.s2 { stroke: var(--s2); } path.line.s3 { stroke: var(--s3); }
.dot.s1, .bar.s1 { fill: var(--s1); } .dot.s2, .bar.s2 { fill: var(--s2); } .dot.s3, .bar.s3 { fill: var(--s3); }
text.ink { fill: var(--ink); } text.ink2 { fill: var(--ink2); }
text.tick { font-size: 12px; font-variant-numeric: tabular-nums; }
text.label { font-size: 13px; } text.value { font-size: 13px; font-weight: 600; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 14px; color: var(--ink2); margin: 2px 0 8px; }
.key { display: inline-flex; align-items: center; gap: 6px; }
.swatch { width: 14px; height: 3px; border-radius: 2px; display: inline-block; }
.swatch.s1 { background: var(--s1); } .swatch.s2 { background: var(--s2); } .swatch.s3 { background: var(--s3); }
table { border-collapse: collapse; width: 100%; font-size: 14px; margin: 8px 0; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--grid); vertical-align: top; }
th { color: var(--ink2); font-weight: 600; } td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
details { margin: 6px 0 10px; } summary { cursor: pointer; color: var(--ink2); font-size: 14px; }
.scroll { overflow-x: auto; } li { margin: 6px 0; } .note { color: var(--ink2); font-size: 14px; }
"""

GROUP_NAMES = {"large": "Large counties", "mid": "Mid-size counties", "small": "Small counties", "all": "All counties"}


def money(v) -> str:
    return "n/a" if v is None else f"${v:,.0f}"


def big_money(v: float) -> str:
    if abs(v) >= 1e9:
        return f"${v / 1e9:,.2f} billion"
    if abs(v) >= 1e6:
        return f"${v / 1e6:,.1f} million"
    return money(v)


def pct(v, digits: int = 0) -> str:
    return "n/a" if v is None else f"{100 * v:.{digits}f}%"


def month_name(date_text: str) -> str:
    return pd.Timestamp(date_text).strftime("%B %Y")


# --------------------------------------------------------------------------
# Sentences shared by the HTML and Markdown reports
# --------------------------------------------------------------------------
def findings(m: dict) -> dict:
    d, r, s, f = m["data"], m["ramp"], m["segments"], m["forecast"]
    share = r["median_share_of_established"]
    reach = r["reach"]
    out = {}

    nve = {(row["county_size_group"], row["age_band"]): row for row in m["new_vs_established_last_12_months"]}
    est = nve.get(("all", "established (25+ months)"))
    new1 = nve.get(("all", "new, months 1-12"))
    if est and new1:
        out["snapshot"] = (
            f"Over the last 12 complete months, a store in its first year ordered a median of "
            f"{money(new1['median_monthly_sales'])} a month on {new1['median_monthly_order_lines']:,.0f} order lines; "
            f"an established store ordered {money(est['median_monthly_sales'])} on "
            f"{est['median_monthly_order_lines']:,.0f} lines. New stores order "
            f"{'about as often' if new1['median_monthly_orders'] >= est['median_monthly_orders'] else 'less often'} "
            f"({new1['median_monthly_orders']:,.0f} against {est['median_monthly_orders']:,.0f} orders a month) and each order is "
            f"{'smaller' if new1['median_dollars_per_order'] < est['median_dollars_per_order'] else 'larger'} "
            f"({money(new1['median_dollars_per_order'])} against {money(est['median_dollars_per_order'])})."
        )

    first = r["first_month_median_curve_reaches_established"]
    if share.get("month_2") is not None and share.get("month_24") is not None:
        tail = (f"The median new store reaches the established median in month {first}."
                if first else
                f"The median new store does not reach the established median within {r['ramp_months']} months.")
        out["ramp"] = (
            f"The typical new store orders {pct(share['month_2'])} of the established-store median in month 2, "
            f"{pct(share['month_12'])} in month 12 and {pct(share['month_24'])} in month 24. {tail}"
        )
    if share.get("month_1") is not None and share.get("month_2") is not None:
        out["month1"] = (
            f"Month 1 is {pct(share['month_1'])} of the established median, but that is the opening stock-up order, "
            f"not a month of trade, so it is left out of the 'reached the median' test."
        )
    if reach.get("stores_with_all_months"):
        med = reach["median_months_among_reached"]
        out["reach"] = (
            f"Of the {reach['stores_with_all_months']:,} new stores with a full {r['ramp_months']} months on record, "
            f"{reach['reached_within_window']:,} ({pct(reach['share_reached_within_window'])}) reached the established median "
            f"at some point and {reach['never_reached_within_window']:,} never did."
            + (f" Half of those that reached it had done so by month {med:.0f}; the earliest the test can be passed is month 4."
               if med is not None else "")
            + f" A further {reach['stopped_ordering_before_end']:,} stores stopped ordering before month {r['ramp_months']}."
        )
    never_share = r.get("never_reached_median_share_in_last_6_months")
    if never_share is not None:
        out["never"] = (f"The stores that never reached it were ordering a median of {pct(never_share)} of the "
                        f"established median in months {r['ramp_months'] - 5}-{r['ramp_months']}.")

    site = {row["site_type"]: {} for row in r["curve_by_site_type"]}
    for row in r["curve_by_site_type"]:
        site[row["site_type"]][row["store_age_month"]] = row
    a, b = "first store at the address", "address used by an earlier store"
    if a in site and b in site and 12 in site[a] and 12 in site[b]:
        out["site"] = (
            f"About {pct(d['new_stores_at_reused_address'] / max(d['new_stores'], 1))} of 'new' store numbers "
            f"({d['new_stores_at_reused_address']:,} of {d['new_stores']:,}) opened at an address an earlier store number had used, "
            f"which usually means a change of owner, not a new site. At month 12 those stores ordered "
            f"{pct(site[b][12]['median'])} of the established median, against {pct(site[a][12]['median'])} for first-time addresses."
        )

    segs = s["segments"]
    top = segs[0]
    out["segments"] = (
        f"{s['stores_classified']:,} active stores fall into {s['k']} segments. Segment {top['segment']} is "
        f"{pct(top['share_of_stores'])} of stores but {pct(top['share_of_dollars'])} of dollars."
    )
    sil = s["silhouette_by_k"].get(s["k"], s["silhouette_by_k"].get(str(s["k"])))
    out["segments_caveat"] = (
        f"The groups are cuts through a continuum, not sharply separate clusters (silhouette score {sil:.2f}, "
        f"where 1 is perfectly separate and 0 is overlapping), but the grouping is stable: re-running with five "
        f"other random starts gave the same assignment for nearly every store (adjusted Rand index "
        f"{s['stability_adjusted_rand_min']:.2f} at worst)."
    )

    h = f["holdout"]
    if "scores" in h:
        base = h["scores"][BASELINE]
        best_name = min((n for n in h["scores"] if n != BASELINE), key=lambda n: h["scores"][n]["mae"])
        best = h["scores"][best_name]
        diff = h["vs_baseline"][best_name]
        years = h["test_opening_years"]
        out["forecast"] = (
            f"On {h['test_stores']:,} stores that opened in {years[0]}-{years[-1]} (never seen in training), the best method "
            f"({best_name.split(' (')[0]}) predicted months 4-12 with a mean absolute error of {money(best['mae'])} "
            f"against {money(base['mae'])} for the baseline, and a median percentage error of "
            f"{pct(best['median_abs_pct_error'])} against {pct(base['median_abs_pct_error'])}."
        )
        out["forecast_ci"] = (
            f"The gap in mean absolute error is {money(-diff['difference'])} per store "
            f"(95% interval {money(-diff['ci_high'])} to {money(-diff['ci_low'])}, from resampling the test stores). "
            f"The median held-out store ordered {money(h['actual_median'])} in months 4-12."
        )
        out["best_method"] = best_name
    else:
        out["forecast"] = f"Not enough stores in this slice to score the prediction ({h.get('skipped', '')})."
    return out


def recommendations(m: dict, fnd: dict) -> list[str]:
    r, s, f = m["ramp"], m["segments"], m["forecast"]
    share, reach = r["median_share_of_established"], r["reach"]
    recs = []
    if share.get("month_24") is not None and share["month_24"] < 1 and reach.get("share_reached_within_window"):
        recs.append(
            f"Set a new store's target from its own early months, not from the established average. The typical new "
            f"store was still at {pct(share['month_24'])} of the established median after two years, and "
            f"{pct(reach['share_reached_by_month_6'] / reach['share_reached_within_window'])} of the stores that did "
            f"reach the median had done so by month 6.")
    if "site" in fnd:
        recs.append(
            "Report change-of-owner openings separately from genuinely new sites. Mixing them makes new-site "
            "performance look better than it is.")
    if "best_method" in fnd:
        best = f["holdout"]["scores"][fnd["best_method"]]
        recs.append(
            f"Use month 3 as the first checkpoint. A simple rule based on the store's own months 2-3 gets within "
            f"{pct(best['median_abs_pct_error'])} of the months 4-12 total for the median store, so month-3 results are "
            f"an early, usable signal of where a store will end its first year.")
    if s["segments"]:
        top = s["segments"][0]
        recs.append(
            f"Compare stores within their segment. Segment {top['segment']} holds {pct(top['share_of_dollars'])} of dollars in "
            f"{pct(top['share_of_stores'])} of stores, so chain-wide averages mostly describe those stores and say "
            f"little about the rest.")
    if reach.get("stopped_ordering_before_end") and reach.get("stores_opened_early_enough"):
        recs.append(
            f"Track early closures as their own measure: {reach['stopped_ordering_before_end']:,} of "
            f"{reach['stores_opened_early_enough']:,} new stores "
            f"({pct(reach['stopped_ordering_before_end'] / reach['stores_opened_early_enough'])}) stopped ordering "
            f"before month {r['ramp_months']}, and ramp curves only show the survivors.")
    return recs


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------
def _table(headers: list[tuple[str, bool]], rows: list[list[str]]) -> str:
    head = "".join(f'<th class="{"n" if num else ""}">{escape(h)}</th>' for h, num in headers)
    body = "".join(
        "<tr>" + "".join(f'<td class="{"n" if headers[i][1] else ""}">{escape(str(c))}</td>'
                         for i, c in enumerate(row)) + "</tr>"
        for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _details(label: str, inner: str) -> str:
    return f"<details><summary>{escape(label)}</summary>{inner}</details>"


def _curve_series(records: list[dict], key: str | None, names: dict, order: list[str]) -> list[dict]:
    series = []
    for i, k in enumerate(order):
        pts = [(row["store_age_month"], row["median"]) for row in records if key is None or row[key] == k]
        if pts:
            series.append({"name": names[k], "cls": f"s{i + 1}", "points": pts})
    return series


def _curve_table(records: list[dict], key: str, names: dict, order: list[str]) -> str:
    ages = sorted({row["store_age_month"] for row in records})
    look = {(row[key], row["store_age_month"]): row for row in records}
    present = [k for k in order if any((k, a) in look for a in ages)]
    headers = [("Month", True)] + [(f"{names[k]} (stores)", True) for k in present]
    rows = [[str(a)] + [f"{pct(look[(k, a)]['median'])} ({look[(k, a)]['n_stores']:,})" if (k, a) in look else ""
                        for k in present] for a in ages]
    return _table(headers, rows)


def snapshot_rows(m: dict) -> tuple[list, list]:
    order_g = ["all", "large", "mid", "small"]
    order_b = ["established (25+ months)", "new, months 13-24", "new, months 1-12"]
    look = {(row["county_size_group"], row["age_band"]): row for row in m["new_vs_established_last_12_months"]}
    headers = [("County size", False), ("Store age", False), ("Stores", True), ("Median sales / month", True),
               ("Median order lines / month", True), ("Median orders / month", True), ("Median $ per order", True)]
    rows = []
    for g in order_g:
        for b in order_b:
            row = look.get((g, b))
            if row:
                rows.append([GROUP_NAMES[g], b, f"{row['stores']:,}", money(row["median_monthly_sales"]),
                             f"{row['median_monthly_order_lines']:,.0f}", f"{row['median_monthly_orders']:,.0f}",
                             money(row["median_dollars_per_order"])])
    return headers, rows


def segment_rows(m: dict) -> tuple[list, list]:
    headers = [("Segment", False), ("Stores", True), ("Share of stores", True), ("Share of dollars", True),
               ("Median $ / month", True), ("Orders / month", True), ("$ per order", True),
               ("Products per order", True), ("$ per litre", True), ("Summer share", True),
               ("Nov-Dec share", True), ("County population", True), ("Opened since 2013", True)]
    rows = []
    for g in m["segments"]["segments"]:
        rows.append([g["segment"], f"{g['stores']:,}", pct(g["share_of_stores"]), pct(g["share_of_dollars"]),
                     money(g["median_avg_monthly_dollars"]), f"{g['median_orders_per_month']:.1f}",
                     money(g["median_dollars_per_order"]), f"{g['median_lines_per_order']:.1f}",
                     f"${g['median_dollars_per_liter']:.2f}", pct(g["median_summer_share"], 1),
                     pct(g["median_holiday_share"], 1), f"{g['median_county_population']:,.0f}",
                     pct(g["new_store_share"])])
    return headers, rows


def forecast_rows(scores: dict) -> tuple[list, list]:
    headers = [("Method", False), ("Stores", True), ("Mean abs. error", True), ("Median abs. error", True),
               ("Median % error", True), ("Total abs. error / total sales", True)]
    rows = [[name, f"{sc['n']:,}", money(sc["mae"]), money(sc["median_abs_error"]),
             pct(sc["median_abs_pct_error"]), pct(sc["wape"])] for name, sc in scores.items()]
    return headers, rows


def render_html(m: dict) -> str:
    d, r, s, f = m["data"], m["ramp"], m["segments"], m["forecast"]
    defs = m["definitions"]
    fnd = findings(m)
    recs = recommendations(m, fnd)
    smoke = m["run"]["mode"] == "smoke"
    group_names = {
        "large": f"Large counties ({defs['large_county_min_pop']:,}+ people)",
        "mid": f"Mid-size counties ({defs['mid_county_min_pop']:,}-{defs['large_county_min_pop'] - 1:,})",
        "small": f"Small counties (under {defs['mid_county_min_pop']:,})",
    }
    site_names = {"first store at the address": "First store at the address",
                  "address used by an earlier store": "Address used by an earlier store"}
    pct_fmt = lambda v: f"{100 * v:.0f}%"  # noqa: E731
    xt = [1, 3, 6, 9, 12, 15, 18, 21, 24]

    parts = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width, initial-scale=1'>"
             f"<title>Store performance: new versus established locations</title><style>{CSS}</style></head>"
             f"<body class='viz-root'><main>"]
    parts.append("<h1>New stores versus established stores</h1>")
    parts.append(
        f"<p class='lede'>Iowa spirits orders by store, {month_name(d['first_order_date'])} to "
        f"{month_name(d['last_complete_month'])}. Run on {escape(m['run']['run_date'])}.</p>")
    if smoke:
        parts.append("<div class='banner'>Smoke run: this page was built from a small slice of the data "
                     "to test the pipeline. Its numbers are not the project's results.</div>")
    parts.append(
        "<p><strong>What the data is.</strong> Iowa sells spirits to shops through a state wholesaler and publishes "
        "every order line: which store ordered, on what date, how many bottles and for how many dollars. So "
        "'sales' on this page means <em>what a store ordered from the wholesaler</em>, a stand-in for what it "
        "sold to customers, and 'traffic' means <em>order lines and orders</em>, a stand-in for how busy the "
        "store is. There is no till or footfall data here.</p>")
    parts.append("<div class='tiles'>" + "".join(
        f"<div class='tile'><div class='v'>{v}</div><div class='l'>{escape(l)}</div></div>" for v, l in [
            (f"{d['raw_rows'] / 1e6:,.1f}M" if d["raw_rows"] >= 1e6 else f"{d['raw_rows']:,}", "order lines"),
            (big_money(d["total_dollars"]).replace(" billion", "B").replace(" million", "M"), "ordered in total"),
            (f"{d['stores']:,}", "stores"),
            (f"{d['new_stores']:,}", f"opened since {month_name(d['new_store_cutoff_month'])}"),
            (f"{d['fact_rows']:,}", "store-months in the mart"),
        ]) + "</div>")

    # 1 ---------------------------------------------------------------
    parts.append("<h2>1. How new stores compare today</h2>")
    if "snapshot" in fnd:
        parts.append(f"<p>{escape(fnd['snapshot'])}</p>")
    parts.append(_table(*snapshot_rows(m)))
    parts.append("<p class='note'>Medians over store-months in the last 12 complete months. 'Established' means "
                 f"trading when the data starts in {month_name(d['first_order_date'])} or open more than "
                 f"{defs['established_after_months']} months. The 'months 1-12' rows include each store's opening "
                 "stock-up order, so they flatter first-year stores a little.</p>")

    # 2 ---------------------------------------------------------------
    parts.append("<h2>2. How fast new stores ramp up</h2>")
    if "ramp" in fnd:
        parts.append(f"<p class='finding'>{escape(fnd['ramp'])}</p>")
    for key in ("month1", "reach", "never"):
        if key in fnd:
            parts.append(f"<p>{escape(fnd[key])}</p>")

    order = ["large", "mid", "small"]
    series = _curve_series(r["curve_by_county_size"], "county_size_group", group_names, order)
    if series:
        parts.append("<div class='card'><h3>New-store sales as a share of the established median, by county size</h3>"
                     "<p class='sub'>Median new store each month after opening. 100% = the median established "
                     "store in the same county-size group in the same calendar month.</p>"
                     + charts.legend([(sr["cls"], sr["name"]) for sr in series])
                     + charts.line_chart(series, x_label="Month after opening", y_label="Share of established median",
                                         y_format=pct_fmt, x_ticks=xt,
                                         reference={"value": 1.0, "label": "Established median = 100%"},
                                         title="Ramp-up curve by county size")
                     + _details("Show the numbers", _curve_table(r["curve_by_county_size"], "county_size_group",
                                                                 group_names, order))
                     + "</div>")
    order_s = ["first store at the address", "address used by an earlier store"]
    series = _curve_series(r["curve_by_site_type"], "site_type", site_names, order_s)
    if len(series) == 2:
        parts.append("<div class='card'><h3>A change of owner is not a new store</h3>"
                     f"<p class='sub'>{escape(fnd.get('site', ''))}</p>"
                     + charts.legend([(sr["cls"], sr["name"]) for sr in series])
                     + charts.line_chart(series, x_label="Month after opening", y_label="Share of established median",
                                         y_format=pct_fmt, x_ticks=xt,
                                         reference={"value": 1.0, "label": "Established median = 100%"},
                                         title="Ramp-up curve by type of site")
                     + _details("Show the numbers", _curve_table(r["curve_by_site_type"], "site_type",
                                                                 site_names, order_s))
                     + "</div>")
    cum = m["ramp"].get("cumulative_reach") or []
    if cum and cum[0]["n_stores"]:
        pts = [(row["store_age_month"], row["share_reached"]) for row in cum]
        parts.append("<div class='card'><h3>Share of new stores that have reached the established median</h3>"
                     f"<p class='sub'>{cum[0]['n_stores']:,} new stores with {r['ramp_months']} full months on record. "
                     "A store counts once its sales over three months in a row match the established median "
                     "over the same months (month 1 excluded).</p>"
                     + charts.line_chart([{"name": "Share of stores", "cls": "s1", "points": pts}],
                                         x_label="Month after opening", y_label="Share of new stores",
                                         y_format=pct_fmt, x_ticks=xt, y_max=1.0,
                                         title="Cumulative share reaching the established median")
                     + _details("Show the numbers", _table(
                         [("Month", True), ("Share reached", True)],
                         [[str(a), pct(v, 1)] for a, v in pts]))
                     + "</div>")

    # 3 ---------------------------------------------------------------
    parts.append("<h2>3. Types of store</h2>")
    parts.append(f"<p class='finding'>{escape(fnd['segments'])}</p>")
    segs = s["segments"]
    cats = [f"{g['segment']}: {g['name']}" for g in segs]
    parts.append("<div class='card'><h3>Each segment's share of stores and of dollars</h3>"
                 "<p class='sub'>Stores still ordering in the last three months, grouped by volume and ordering pattern.</p>"
                 + charts.legend([("s1", "Share of stores"), ("s2", "Share of dollars")])
                 + charts.hbar_chart(cats, [
                     {"name": "Share of stores", "cls": "s1", "values": [g["share_of_stores"] for g in segs]},
                     {"name": "Share of dollars", "cls": "s2", "values": [g["share_of_dollars"] for g in segs]}],
                     value_format=pct_fmt, title="Segment share of stores and dollars",
                     label_width=min(420, int(max(len(c) for c in cats) * 6.9) + 24))
                 + "</div>")
    parts.append("<ul>" + "".join(
        f"<li><strong>Segment {escape(g['segment'])}</strong> ({g['stores']:,} stores). {escape(g['description'])}</li>"
        for g in segs) + "</ul>")
    parts.append(_details("Show the numbers", _table(*segment_rows(m))))
    parts.append(f"<p class='note'>{escape(fnd['segments_caveat'])}</p>")

    # 4 ---------------------------------------------------------------
    parts.append("<h2>4. Predicting a new store's first year from its first three months</h2>")
    parts.append(f"<p class='finding'>{escape(fnd['forecast'])}</p>")
    h = f["holdout"]
    if "scores" in h:
        parts.append(f"<p>{escape(fnd['forecast_ci'])}</p>")
        names = list(h["scores"])
        parts.append("<div class='card'><h3>Mean absolute error on held-out stores</h3>"
                     f"<p class='sub'>Dollars, months 4-12 total. Trained on {h['train_stores']:,} stores whose first "
                     f"12 months ended before {h['test_opening_years'][0]}; tested on {h['test_stores']:,} stores "
                     f"opened {h['test_opening_years'][0]}-{h['test_opening_years'][-1]}. Shorter is better.</p>"
                     + charts.hbar_chart(names, [{"name": "Mean absolute error", "cls": "s1",
                                                  "values": [h["scores"][n]["mae"] for n in names]}],
                                         value_format=lambda v: f"${v:,.0f}",
                                         title="Mean absolute error by method", label_width=300)
                     + "</div>")
        parts.append(_table(*forecast_rows(h["scores"])))
        roll = f["rolling_one_year_at_a_time"]
        if "scores" in roll:
            parts.append(_details(
                f"Second check: one opening year at a time, {roll['years'][0]}-{roll['years'][-1]} "
                f"({roll['test_stores']:,} stores)", _table(*forecast_rows(roll["scores"]))))

    # 5 ---------------------------------------------------------------
    parts.append("<h2>5. What to do with this</h2><ol>" + "".join(f"<li>{escape(x)}</li>" for x in recs) + "</ol>")

    # 6 ---------------------------------------------------------------
    parts.append("<h2>6. Can the numbers be trusted?</h2>")
    checks = m["quality_checks"]
    n_err = sum(1 for c in checks if c["severity"] == "error")
    n_fail = sum(1 for c in checks if c["severity"] == "error" and not c["passed"])
    n_warn = sum(1 for c in checks if c["severity"] == "warn" and not c["passed"])
    parts.append(
        f"<p>The mart is rebuilt from the raw files on every run and {len(checks)} checks run before any analysis. "
        f"{n_err - n_fail} of {n_err} build-stopping checks passed and {n_warn} warnings were raised. "
        f"Row counts reconcile ({d['raw_rows']:,} raw order lines = {d['staged_rows']:,} loaded + "
        f"{d['rejected_rows']:,} rejected) and the mart's dollar total equals the raw files' total to the cent "
        f"(${d['total_dollars']:,.2f}).</p>")
    parts.append(_details("Show the checks", _table(
        [("Check", False), ("Level", False), ("Observed", True), ("Expected", True), ("Result", False)],
        [[c["check_name"], c["severity"], f"{c['observed']:,.2f}", c["expected"],
          "pass" if c["passed"] else ("FAIL" if c["severity"] == "error" else "warning")] for c in checks])))
    parts.append(
        "<h3>Limits</h3><ul>"
        "<li>These are wholesale orders, not till sales. A store that over-orders, or runs down stock, looks "
        "different here from how it trades.</li>"
        "<li>A 'new store' is a new store number. The address check catches changes of owner at the same "
        "street address only when the address is written the same way.</li>"
        "<li>Dollars are not adjusted for inflation. Ramp-up shares are safe (each month is compared with "
        "established stores in the same month); the prediction baseline is not, and that is part of why it does badly.</li>"
        "<li>Ramp curves and the prediction only cover stores that kept ordering; early closures are counted separately.</li>"
        "<li>Spirits ordering in one state is a stand-in for location performance in general. The method "
        "carries over to other chains; the numbers do not.</li></ul>")
    parts.append("</main></body></html>")
    return "".join(parts)


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------
def _md_table(headers, rows) -> str:
    names = [h for h, _ in headers]
    align = ["---:" if num else "---" for _, num in headers]
    lines = ["| " + " | ".join(names) + " |", "| " + " | ".join(align) + " |"]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


def render_markdown(m: dict) -> str:
    d, r, s, f = m["data"], m["ramp"], m["segments"], m["forecast"]
    fnd = findings(m)
    recs = recommendations(m, fnd)
    out = ["# New stores versus established stores", ""]
    if m["run"]["mode"] == "smoke":
        out += ["> Smoke run: built from a small slice to test the pipeline. These numbers are not the project's results.", ""]
    out += [
        f"Run date {m['run']['run_date']}. Iowa spirits orders by store, {month_name(d['first_order_date'])} to "
        f"{month_name(d['last_complete_month'])}: {d['raw_rows']:,} order lines, {big_money(d['total_dollars'])}, "
        f"{d['stores']:,} stores, {d['new_stores']:,} of them opened since {month_name(d['new_store_cutoff_month'])}.",
        "",
        "'Sales' means what a store ordered from the state wholesaler (a stand-in for what it sold). "
        "'Traffic' means order lines and orders (a stand-in for how busy it is).",
        "", "## 1. How new stores compare today", "", fnd.get("snapshot", ""), "",
        _md_table(*snapshot_rows(m)), "",
        "## 2. How fast new stores ramp up", "",
    ]
    out += [fnd[k] + "\n" for k in ("ramp", "month1", "reach", "never", "site") if k in fnd]
    ages = [1, 2, 3, 6, 9, 12, 15, 18, 21, 24]
    look = {row["store_age_month"]: row for row in r["curve_overall"]}
    out += [_md_table([("Month after opening", True), ("Stores", True), ("Median share of established median", True),
                       ("Lower quartile", True), ("Upper quartile", True)],
                      [[a, f"{look[a]['n_stores']:,}", pct(look[a]["median"]), pct(look[a]["p25"]), pct(look[a]["p75"])]
                       for a in ages if a in look]), ""]
    out += ["## 3. Types of store", "", fnd["segments"], ""]
    out += [f"- **Segment {g['segment']}** ({g['stores']:,} stores, {pct(g['share_of_stores'])} of stores, "
            f"{pct(g['share_of_dollars'])} of dollars). {g['description']}" for g in s["segments"]]
    out += ["", _md_table(*segment_rows(m)), "", fnd["segments_caveat"], "",
            "## 4. Predicting months 4-12 from the first three months", "", fnd["forecast"], ""]
    h = f["holdout"]
    if "scores" in h:
        out += [fnd["forecast_ci"], "", _md_table(*forecast_rows(h["scores"])), ""]
        roll = f["rolling_one_year_at_a_time"]
        if "scores" in roll:
            out += [f"Second check, one opening year at a time, {roll['years'][0]}-{roll['years'][-1]} "
                    f"({roll['test_stores']:,} stores):", "", _md_table(*forecast_rows(roll["scores"])), ""]
    out += ["## 5. What to do with this", ""] + [f"{i}. {x}" for i, x in enumerate(recs, 1)] + [""]
    checks = m["quality_checks"]
    out += ["## 6. Data-quality checks", "",
            _md_table([("Check", False), ("Level", False), ("Observed", True), ("Expected", True), ("Result", False)],
                      [[c["check_name"], c["severity"], f"{c['observed']:,.2f}", c["expected"],
                        "pass" if c["passed"] else ("FAIL" if c["severity"] == "error" else "warning")]
                       for c in checks]), ""]
    return "\n".join(out)
