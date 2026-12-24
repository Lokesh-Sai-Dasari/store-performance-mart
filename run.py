"""Download the data, build the mart, run the analysis, write the report.

    python run.py            full run  (all years; first run downloads ~7.4 GB)
    python run.py --smoke    small real slice, finishes in under a minute

Downloads are cached as Parquet under data/, so later runs skip the download.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from datetime import date, datetime
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from spm import analysis, report
from spm.build import DEFAULT_PARAMS, DataQualityError, build_mart
from spm.download import FULL_DATASETS, SMOKE_DATASETS, fetch_all

ROOT = Path(__file__).resolve().parent

MODES = {
    # test_years: opening years held out for the prediction test
    # rolling_years: opening years for the one-year-at-a-time check
    "full": {"datasets": FULL_DATASETS, "data_dir": "data/full", "out_dir": "out",
             "test_years": [2022, 2023, 2024, 2025], "rolling_years": list(range(2016, 2026))},
    "smoke": {"datasets": SMOKE_DATASETS, "data_dir": "data/smoke", "out_dir": "out/smoke",
              "test_years": [2025], "rolling_years": [2024, 2025]},
}


def _json_default(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return None if np.isnan(obj) else float(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return str(obj)
    raise TypeError(f"cannot serialise {type(obj)}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--smoke", action="store_true", help="run on a small real slice (under a minute)")
    parser.add_argument("--workers", type=int, default=4, help="parallel downloads (default 4)")
    args = parser.parse_args(argv)

    mode = "smoke" if args.smoke else "full"
    cfg = MODES[mode]
    data_dir, out_dir = ROOT / cfg["data_dir"], ROOT / cfg["out_dir"]
    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    timings = {}

    print(f"[1/4] download ({mode}: {len(cfg['datasets'])} files from the state open-data portal)")
    t = time.time()
    manifest = fetch_all(cfg["datasets"], data_dir, workers=args.workers)
    timings["download_seconds"] = round(time.time() - t, 1)
    downloaded = sum(1 for e in manifest if not e["cached"])
    print(f"      {sum(e['rows'] for e in manifest):,} rows; {downloaded} file(s) downloaded, "
          f"{len(manifest) - downloaded} from cache; {timings['download_seconds']}s")

    print("[2/4] build the mart (sql/*.sql) and run the quality checks")
    t = time.time()
    try:
        con, checks = build_mart(data_dir / "mart.duckdb", (data_dir / "parquet" / "*.parquet").as_posix())
    except DataQualityError as exc:
        print(f"BUILD FAILED\n{exc}", file=sys.stderr)
        return 1
    timings["build_seconds"] = round(time.time() - t, 1)

    # The files on disk must be the rows that were downloaded.
    raw_rows = con.execute("SELECT count(*) FROM raw_sales").fetchone()[0]
    if raw_rows != sum(e["rows"] for e in manifest):
        print("BUILD FAILED\nraw row count does not match the download manifest", file=sys.stderr)
        return 1

    print("[3/4] analysis (ramp-up, segments, prediction)")
    t = time.time()
    metrics, _frames = analysis.run_all(con, checks, cfg["test_years"], cfg["rolling_years"])
    timings["analysis_seconds"] = round(time.time() - t, 1)
    con.close()

    timings["total_seconds"] = round(time.time() - started, 1)
    metrics = {
        "run": {
            "mode": mode,
            "run_date": date.today().isoformat(),
            "python": platform.python_version(),
            "duckdb": duckdb.__version__,
            "platform": platform.platform(),
            **timings,
        },
        "source": {
            "publisher": "State of Iowa open-data portal (data.iowa.gov), Iowa Liquor Sales",
            "licence": "CC BY",
            "files": [{k: e[k] for k in ("dataset_id", "label", "source_url", "zip_bytes", "rows",
                                           "downloaded_at_utc")} for e in manifest],
            "download_bytes": sum(e["zip_bytes"] for e in manifest),
            "county_population": "U.S. Census Bureau county population estimates, vintage 2024 "
                                 "(April 1, 2020 estimates base), seeds/county_population.csv",
        },
        "definitions": {k: DEFAULT_PARAMS[k] for k in (
            "left_censor_months", "established_after_months", "large_county_min_pop",
            "mid_county_min_pop", "max_reject_pct")},
        **metrics,
    }

    print("[4/4] write the report")
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2, default=_json_default), encoding="utf-8")
    # Render from the saved file, so the report can only show saved numbers.
    saved = json.loads((out_dir / "metrics.json").read_text(encoding="utf-8"))
    (out_dir / "report.html").write_text(report.render_html(saved), encoding="utf-8")
    (out_dir / "report.md").write_text(report.render_markdown(saved), encoding="utf-8")

    d, r, f = saved["data"], saved["ramp"], saved["forecast"]
    print("\nSUMMARY")
    print(f"  rows {d['raw_rows']:,} | dollars {d['total_dollars']:,.2f} | stores {d['stores']:,} "
          f"| new stores {d['new_stores']:,} | fact rows {d['fact_rows']:,}")
    share = r["median_share_of_established"]
    print("  median new store as share of established median: "
          + ", ".join(f"{k.replace('_', ' ')} {v:.3f}" for k, v in share.items() if v is not None))
    reach = r["reach"]
    print(f"  reach established median within {r['ramp_months']} months: {reach['reached_within_window']} of "
          f"{reach['stores_with_all_months']} (never: {reach['never_reached_within_window']})")
    print(f"  segments: k={saved['segments']['k']} on {saved['segments']['stores_classified']:,} stores")
    if "scores" in f["holdout"]:
        for name, sc in f["holdout"]["scores"].items():
            print(f"  {name}: MAE {sc['mae']:,.0f} | median abs error {sc['median_abs_error']:,.0f} "
                  f"| median % error {sc['median_abs_pct_error']:.3f}")
    else:
        print(f"  prediction: {f['holdout'].get('skipped')}")
    print(f"  timings: {timings}")
    print(f"  wrote {out_dir / 'report.html'}, report.md, metrics.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
