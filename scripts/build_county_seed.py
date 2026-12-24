"""Rebuild seeds/county_population.csv from the Census Bureau's county file.

    python scripts/build_county_seed.py

Source: U.S. Census Bureau, county population estimates, vintage 2024
(co-est2024-alldata.csv). Only the 99 Iowa counties are kept.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

import requests

URL = ("https://www2.census.gov/programs-surveys/popest/datasets/"
       "2020-2024/counties/totals/co-est2024-alldata.csv")
OUT = Path(__file__).resolve().parent.parent / "seeds" / "county_population.csv"


def main() -> None:
    text = requests.get(URL, timeout=120).content.decode("latin-1")
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        if r["STATE"] == "19" and r["SUMLEV"] == "050":
            rows.append((r["STATE"] + r["COUNTY"], r["CTYNAME"].replace(" County", ""),
                         int(r["ESTIMATESBASE2020"]), int(r["POPESTIMATE2024"])))
    rows.sort()
    with open(OUT, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["county_fips", "county_name", "population_2020_base", "population_2024_estimate"])
        writer.writerows(rows)
    print(f"wrote {len(rows)} counties to {OUT}")


if __name__ == "__main__":
    main()
