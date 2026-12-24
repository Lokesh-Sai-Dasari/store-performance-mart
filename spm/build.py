"""Build the DuckDB mart by running the SQL files in order, then check it."""
from __future__ import annotations

import re
import time
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
COUNTY_SEED = ROOT / "seeds" / "county_population.csv"

BUILD_FILES = [
    "01_staging.sql",
    "02_dim_date.sql",
    "03_dim_store.sql",
    "04_fact_store_month.sql",
    "05_mart_store_profile.sql",
    "06_mart_new_store_ramp.sql",
    "07_mart_new_vs_established.sql",
]
CHECK_FILE = "90_quality_checks.sql"

DEFAULT_PARAMS = {
    # Stores first seen in the first 12 months of data are "present at start".
    "left_censor_months": 12,
    # A store counts as established once it has been open this many months.
    "established_after_months": 24,
    # County-size groups, by 2020 census population of the store's county.
    "large_county_min_pop": 90000,
    "mid_county_min_pop": 20000,
    # The build fails if more than this percent of raw rows are rejected.
    "max_reject_pct": 1.0,
}


class DataQualityError(RuntimeError):
    """Raised when an error-level data-quality check fails."""


def render_sql(text: str, params: dict) -> str:
    """Fill {{name}} placeholders. Unknown placeholders are an error."""
    def repl(match: re.Match) -> str:
        key = match.group(1)
        if key not in params:
            raise KeyError(f"SQL placeholder {{{{{key}}}}} has no value")
        return str(params[key])
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", repl, text)


def run_sql_file(con: duckdb.DuckDBPyConnection, name: str, params: dict) -> float:
    started = time.time()
    con.execute(render_sql((SQL_DIR / name).read_text(encoding="utf-8"), params))
    return time.time() - started


def run_checks(con: duckdb.DuckDBPyConnection, params: dict) -> pd.DataFrame:
    """Run the quality checks and return one row per check."""
    run_sql_file(con, CHECK_FILE, params)
    return con.execute(
        "SELECT check_name, severity, observed, expected, passed, detail FROM dq_results"
    ).df()


def assert_checks(results: pd.DataFrame) -> None:
    """Stop the build if any error-level check failed."""
    failed = results[(results["severity"] == "error") & (~results["passed"].astype(bool))]
    if len(failed):
        lines = [f"  - {r.check_name}: observed {r.observed:,.2f}, expected {r.expected}"
                 for r in failed.itertuples()]
        raise DataQualityError("data-quality checks failed:\n" + "\n".join(lines))


def build_mart(db_path: Path | str, raw_glob: str, params: dict | None = None,
               log=print) -> tuple[duckdb.DuckDBPyConnection, pd.DataFrame]:
    """Build every table, run the checks, and return (connection, check results).

    Raises DataQualityError if an error-level check fails.
    """
    full = dict(DEFAULT_PARAMS)
    full.update(params or {})
    full["raw_glob"] = raw_glob
    full["county_seed"] = COUNTY_SEED.as_posix()

    if str(db_path) != ":memory:":
        db_path = Path(db_path)
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db_path.unlink(missing_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute("SET enable_progress_bar = false")
    for name in BUILD_FILES:
        seconds = run_sql_file(con, name, full)
        log(f"  {name:<32} {seconds:6.1f}s")
    results = run_checks(con, full)
    n_err = int(((results.severity == "error") & ~results.passed.astype(bool)).sum())
    n_warn = int(((results.severity == "warn") & ~results.passed.astype(bool)).sum())
    log(f"  quality checks: {len(results)} run, {n_err} failed, {n_warn} warnings")
    assert_checks(results)
    return con, results
