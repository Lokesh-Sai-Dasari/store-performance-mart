"""The mart builds correctly on a hand-checkable table, and the quality checks
stop the build when the mart is damaged."""
from __future__ import annotations

import pytest

from conftest import base_rows, raw_row, write_raw
from spm.build import DEFAULT_PARAMS, DataQualityError, assert_checks, build_mart, render_sql, run_checks


def failed(results):
    bad = results[(results.severity == "error") & (~results.passed.astype(bool))]
    return set(bad.check_name)


def test_clean_build_passes_every_check(mart):
    con, checks = mart
    assert len(checks) >= 18
    assert failed(checks) == set()
    assert_checks(checks)  # does not raise


def test_mart_totals_match_hand_totals(mart):
    con, _ = mart
    assert con.execute("SELECT count(*) FROM stg_sales").fetchone()[0] == 105
    assert con.execute("SELECT count(*) FROM fact_store_month").fetchone()[0] == 76
    assert float(con.execute("SELECT sum(sales_dollars) FROM fact_store_month").fetchone()[0]) == 97500.00
    assert con.execute("SELECT sum(order_lines), sum(orders) FROM fact_store_month").fetchone() == (105, 75)


def test_store_dimension_labels_new_and_existing_stores(mart):
    con, _ = mart
    rows = dict(con.execute("SELECT store_no, cohort FROM dim_store").fetchall())
    assert rows == {"1001": "present_at_start", "1002": "present_at_start", "2001": "new"}
    opening, group, months = con.execute(
        "SELECT CAST(opening_month AS VARCHAR), county_size_group, months_open_observed "
        "FROM dim_store WHERE store_no = '2001'").fetchone()
    assert (opening, group, months) == ("2013-03-01", "large", 16)


def test_quiet_month_is_kept_as_a_zero_row(mart):
    con, _ = mart
    row = con.execute(
        "SELECT sales_dollars, order_lines, has_orders, store_age_month FROM fact_store_month "
        "WHERE store_no = '2001' AND month_start = DATE '2013-08-01'").fetchone()
    assert (float(row[0]), row[1], row[2], row[3]) == (0.0, 0, False, 6)


def test_ramp_mart_compares_with_established_median(mart):
    con, _ = mart
    ratio, bench = con.execute(
        "SELECT sales_ratio, established_median_sales FROM mart_new_store_ramp "
        "WHERE store_no = '2001' AND store_age_month = 2").fetchone()
    assert bench == 1500.0
    assert ratio == pytest.approx(500 / 1500)


def test_duplicate_fact_key_fails_the_build(mart):
    con, _ = mart
    con.execute("INSERT INTO fact_store_month SELECT * FROM fact_store_month LIMIT 1")
    results = run_checks(con, DEFAULT_PARAMS)
    assert "no duplicate keys in fact_store_month" in failed(results)
    with pytest.raises(DataQualityError, match="no duplicate keys in fact_store_month"):
        assert_checks(results)


def test_duplicate_store_key_fails_the_build(mart):
    con, _ = mart
    con.execute("INSERT INTO dim_store SELECT * FROM dim_store WHERE store_no = '1001'")
    assert "no duplicate keys in dim_store" in failed(run_checks(con, DEFAULT_PARAMS))


def test_null_key_fails_the_build(mart):
    con, _ = mart
    con.execute("UPDATE fact_store_month SET store_no = NULL WHERE store_no = '2001' AND store_age_month = 1")
    names = failed(run_checks(con, DEFAULT_PARAMS))
    assert "no null keys in fact_store_month" in names


def test_changed_dollars_fail_reconciliation(mart):
    con, _ = mart
    con.execute("UPDATE fact_store_month SET sales_dollars = sales_dollars + 0.01 "
                "WHERE store_no = '1001' AND store_age_month = 1")
    names = failed(run_checks(con, DEFAULT_PARAMS))
    assert names == {"dollars reconcile: fact = staged"}


def test_dropped_fact_rows_fail_row_count_and_reconciliation(mart):
    con, _ = mart
    con.execute("DELETE FROM fact_store_month WHERE store_no = '1002' AND store_age_month = 3")
    names = failed(run_checks(con, DEFAULT_PARAMS))
    assert {"fact rows match the store-month grid", "dollars reconcile: fact = staged",
            "order lines reconcile: fact = staged"} <= names


def test_orphan_fact_row_fails_the_build(mart):
    con, _ = mart
    con.execute("DELETE FROM dim_store WHERE store_no = '2001'")
    assert "every fact row has a store in dim_store" in failed(run_checks(con, DEFAULT_PARAMS))


def test_bad_rows_are_rejected_and_still_counted(tmp_path):
    rows = base_rows()
    rows.append(raw_row(900, 1, "2013-05-15", "", "50.00"))           # no store number
    rows.append(raw_row(901, 1, "not a date", "1001", "50.00"))       # unreadable date
    rows.append(raw_row(902, 1, "2013-05-15", "1001", "abc"))         # unreadable amount
    path = write_raw(tmp_path / "raw.parquet", rows)
    con, checks = build_mart(":memory:", path, params={"max_reject_pct": 5}, log=lambda *_: None)
    assert failed(checks) == set()
    reasons = dict(con.execute("SELECT reject_reason, count(*) FROM stg_rejects GROUP BY 1").fetchall())
    assert reasons == {"missing store number": 1, "missing or unreadable order date": 1,
                       "missing or unreadable dollar amount": 1}
    assert con.execute("SELECT count(*) FROM stg_sales").fetchone()[0] == 105
    con.close()


def test_too_many_rejected_rows_stop_the_build(tmp_path):
    rows = base_rows() + [raw_row(900 + i, 1, "2013-05-15", "", "50.00") for i in range(10)]
    path = write_raw(tmp_path / "raw.parquet", rows)
    with pytest.raises(DataQualityError, match="rejected rows stay under the limit"):
        build_mart(":memory:", path, params={"max_reject_pct": 1.0}, log=lambda *_: None)


def test_sql_placeholder_without_a_value_is_an_error():
    assert render_sql("SELECT {{ a }} + {{b}}", {"a": 1, "b": 2}) == "SELECT 1 + 2"
    with pytest.raises(KeyError):
        render_sql("SELECT {{missing}}", {})
