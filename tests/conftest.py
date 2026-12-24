"""A tiny hand-made raw table, small enough to check every total by hand.

Three stores in one large county:
  1001  trading from the first month (2012-01) to 2014-06: 30 months,
        one order a month with two lines ($600 + $400)
  1002  the same 30 months, one order a month with one line ($2,000)
  2001  opens 2013-03 (so it is "new"), runs to 2014-06 = 16 months,
        one $500 line a month, and skips 2013-08

Hand totals: 60 + 30 + 15 = 105 order lines; $30,000 + $60,000 + $7,500 =
$97,500; 30 + 30 + 16 = 76 store-months. The established median is
median($1,000, $2,000) = $1,500 every month.
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

RAW_COLUMNS = [
    "invoice_id", "ordered_on", "store_no", "store_name", "store_address", "store_city",
    "store_zip_code", "county_fips_code", "county_name", "category_code", "category_name",
    "vendor_number", "vendor_name", "item_no", "im_desc", "pack", "bottle_volume_ml",
    "state_bottle_cost", "state_bottle_retail", "sales_bottles", "sales_dollars",
    "sales_liters", "sales_gallons",
]


def _months(first: tuple[int, int], count: int):
    year, month = first
    for _ in range(count):
        yield year, month
        month += 1
        if month == 13:
            year, month = year + 1, 1


def raw_row(order_no: int, line: int, day: str, store: str, dollars, address: str = "1 MAIN ST") -> tuple:
    values = {
        "invoice_id": f"S{order_no:06d}{line:05d}",
        "ordered_on": day,
        "store_no": store,
        "store_name": f"TEST STORE {store}",
        "store_address": address,
        "store_city": "DES MOINES",
        "store_zip_code": "50309",
        "county_fips_code": "19153",
        "county_name": "POLK",
        "item_no": str(100 + line),
        "sales_bottles": "12",
        "sales_dollars": str(dollars),
        "sales_liters": "9",
    }
    return tuple(values.get(col) for col in RAW_COLUMNS)


def base_rows() -> list[tuple]:
    rows, order_no = [], 0
    for year, month in _months((2012, 1), 30):
        # the last month's orders fall on its final day, so the month counts as complete
        day = f"{year}-{month:02d}-{'30' if (year, month) == (2014, 6) else '15'}"
        order_no += 1
        rows.append(raw_row(order_no, 1, day, "1001", "600.00", "1 MAIN ST"))
        rows.append(raw_row(order_no, 2, day, "1001", "400.00", "1 MAIN ST"))
        order_no += 1
        rows.append(raw_row(order_no, 1, day, "1002", "2000.00", "2 OAK AVE"))
        if (year, month) >= (2013, 3) and (year, month) != (2013, 8):
            order_no += 1
            rows.append(raw_row(order_no, 1, day, "2001", "500.00", "3 ELM RD"))
    return rows


def write_raw(path: Path, rows: list[tuple]) -> str:
    con = duckdb.connect()
    cols = ", ".join(f"{c} VARCHAR" for c in RAW_COLUMNS)
    con.execute(f"CREATE TABLE raw ({cols})")
    con.executemany(f"INSERT INTO raw VALUES ({', '.join('?' * len(RAW_COLUMNS))})", rows)
    con.execute(f"COPY (SELECT *, 1 AS source_dataset_id FROM raw) TO '{path.as_posix()}' (FORMAT parquet)")
    con.close()
    return path.as_posix()


@pytest.fixture
def raw_path(tmp_path):
    return write_raw(tmp_path / "raw.parquet", base_rows())


@pytest.fixture
def mart(raw_path):
    from spm.build import build_mart
    con, checks = build_mart(":memory:", raw_path, log=lambda *_: None)
    yield con, checks
    con.close()
