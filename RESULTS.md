# Results

Every number on this page is copied from the output of the runs described below. Nothing is estimated.

## The runs

Date: 2026-12-24.

Hardware: laptop, 11th Gen Intel Core i7-11800H (8 cores, 16 threads), 15.8 GB RAM, Windows 11 Home.
No GPU is used.

Software: Python 3.12.4, DuckDB 2.0.1, pandas 3.1.2, NumPy 2.5.5, scikit-learn 1.10.0, requests 2.34.2,
pytest 9.2.0 (the versions pinned in `requirements.txt`).

Commands, run in this order from an empty project folder (no `data/`, no `out/`, new `.venv`):

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python run.py --smoke
.venv\Scripts\python run.py
```

| Command | Result | Time |
| --- | --- | --- |
| `pytest -q` | 32 passed | 7.95 s to 13.94 s over three runs |
| `python run.py --smoke` (with download) | finished, 21 checks run, 0 failed | 8.5 s and 11.0 s on two runs (6.5 s and 9.2 s download) |
| `python run.py --smoke` (data cached) | finished, same numbers | 2.0 s |
| `python run.py` (first time, with download) | finished, 21 checks run, 0 failed | 270.2 s: 216.8 s download, 42.1 s build, 2.7 s analysis |
| `python run.py` (data cached) | finished, same numbers | 42.4 s and 55.2 s on two runs |

The full run was repeated from the cached files after the first run. Apart from the timings and the
download timestamps, `out/metrics.json` was identical between the first run and the repeat.

## Data version

Source: State of Iowa open-data portal, "Iowa Liquor Sales", one table per calendar year, licence CC BY.
Download address: `https://data.iowa.gov/api/dataset-download?path=datasets/<id>/rows.csv` (returns a zip
of CSV files). The portal's catalog pages showed "Data Last Updated December 06, 2026" for these tables
on the day of the run.

| Year | Portal dataset id | Rows | Download size (bytes) | Downloaded (UTC) |
| ---: | ---: | ---: | ---: | --- |
| 2012 | 1249 | 2,082,059 | 431,253,959 | 2026-12-24T06:35:59Z |
| 2013 | 1250 | 2,063,763 | 427,521,545 | 2026-12-24T06:36:33Z |
| 2014 | 1251 | 2,097,796 | 434,564,430 | 2026-12-24T06:35:55Z |
| 2015 | 1252 | 2,184,483 | 452,752,537 | 2026-12-24T06:35:47Z |
| 2016 | 1253 | 2,279,893 | 469,924,295 | 2026-12-24T06:36:39Z |
| 2017 | 1254 | 2,291,276 | 472,296,619 | 2026-12-24T06:36:47Z |
| 2018 | 1255 | 2,355,558 | 487,757,735 | 2026-12-24T06:36:48Z |
| 2019 | 1256 | 2,380,345 | 491,437,844 | 2026-12-24T06:37:25Z |
| 2020 | 1257 | 2,614,365 | 542,010,084 | 2026-12-24T06:37:32Z |
| 2021 | 1258 | 2,622,712 | 548,045,291 | 2026-12-24T06:38:27Z |
| 2022 | 1259 | 2,564,565 | 539,717,995 | 2026-12-24T06:37:40Z |
| 2023 | 1260 | 2,639,557 | 560,282,808 | 2026-12-24T06:38:44Z |
| 2024 | 1261 | 2,590,975 | 551,568,920 | 2026-12-24T06:38:14Z |
| 2025 | 1262 | 2,490,620 | 536,015,466 | 2026-12-24T06:38:20Z |
| 2026 | 1263 | 2,243,625 | 494,914,197 | 2026-12-24T06:38:45Z |
| Total | | 35,501,592 | 7,440,063,725 | |

The row count of every file matched the row count shown on its catalog page, and the total matches the
35,501,592 rows the portal shows for its combined "January 2012 - Current" table.

County populations: U.S. Census Bureau county population estimates, vintage 2024
(`co-est2024-alldata.csv`), 99 Iowa counties, April 1, 2020 estimates base.

Smoke run: four small filtered views of the same table (portal dataset ids 1088, 1079, 1085, 1081),
571,131 rows, 120,623,063 bytes, 146 stores. Its numbers are a pipeline test, not results.

## The mart

| Measure | Value |
| --- | ---: |
| Raw order lines | 35,501,592 |
| Order lines loaded | 35,501,582 |
| Order lines rejected (unreadable dollar amount) | 10 |
| Dollars | $5,313,753,532.79 |
| Bottles | 392,947,186 |
| Distinct orders | 1,265,924 |
| First order date | 2012-01-03 |
| Last order date | 2026-11-30 |
| Stores (`dim_store` rows) | 3,536 |
| Stores already trading in 2012 | 1,226 |
| New stores (opened January 2013 or later) | 2,310 |
| New stores at an address an earlier store number had used | 451 |
| Stores still ordering in the last three months | 2,127 |
| `dim_date` rows | 5,448 |
| `fact_store_month` rows | 290,300 |
| of which months with at least one order | 275,083 |

Stores by group:

| | Large counties | Mid-size counties | Small counties | County unknown |
| --- | ---: | ---: | ---: | ---: |
| Already trading in 2012 | 577 | 278 | 371 | 0 |
| New | 1,072 | 599 | 637 | 2 |

New stores by opening year: 2013: 111, 2014: 116, 2015: 135, 2016: 164, 2017: 160, 2018: 191, 2019: 207,
2020: 211, 2021: 166, 2022: 168, 2023: 169, 2024: 159, 2025: 187, 2026: 166 (to November).

## Quality checks

21 checks ran: 18 that stop the build and 3 warnings. All 21 passed.

| Check | Level | Observed | Expected |
| --- | --- | ---: | ---: |
| raw table is not empty | error | 35,501,592 | > 0 |
| every raw row is staged or rejected | error | 35,501,592 | 35,501,592 |
| rejected rows stay under the limit | error | 0.00% | <= 1.0% |
| fact rows match the store-month grid | error | 290,300 | 290,300 |
| dim_store has one row per staged store | error | 3,536 | 3,536 |
| dim_date has no missing days | error | 5,448 | 5,448 |
| no null keys in dim_store | error | 0 | 0 |
| no null keys in dim_date | error | 0 | 0 |
| no null keys in fact_store_month | error | 0 | 0 |
| no duplicate keys in dim_store | error | 0 | 0 |
| no duplicate keys in dim_date | error | 0 | 0 |
| no duplicate keys in fact_store_month | error | 0 | 0 |
| every fact row has a store in dim_store | error | 0 | 0 |
| every fact month exists in dim_date | error | 0 | 0 |
| dollars reconcile: raw = staged + rejected | error | 5,313,753,532.79 | 5,313,753,532.79 |
| dollars reconcile: fact = staged | error | 5,313,753,532.79 | 5,313,753,532.79 |
| bottles reconcile: fact = staged | error | 392,947,186 | 392,947,186 |
| order lines reconcile: fact = staged | error | 35,501,582 | 35,501,582 |
| stores with no usable county | warn | 0.06% | <= 2% |
| line ids are unique where the portal publishes line numbers | warn | 0 | 0 |
| return lines are a small share | warn | 0.03% | <= 1% |

## New versus established, last 12 complete months

Medians over store-months, December 2025 to November 2026.

| County size | Store age | Stores | Median sales / month | Median order lines / month | Median orders / month | Median $ per order |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| All counties | established (25+ months) | 1,899 | $6,431 | 59 | 4 | $1,848 |
| All counties | new, months 13-24 | 277 | $4,306 | 41 | 3 | $1,460 |
| All counties | new, months 1-12 | 344 | $4,486 | 48 | 3 | $1,389 |
| Large counties | established (25+ months) | 880 | $7,907 | 71 | 4 | $2,030 |
| Large counties | new, months 13-24 | 129 | $5,712 | 58 | 4 | $1,460 |
| Large counties | new, months 1-12 | 172 | $5,443 | 63 | 4 | $1,374 |
| Mid-size counties | established (25+ months) | 480 | $5,620 | 52 | 4 | $1,717 |
| Mid-size counties | new, months 13-24 | 70 | $3,942 | 33 | 3 | $1,437 |
| Mid-size counties | new, months 1-12 | 87 | $3,622 | 32 | 2 | $1,482 |
| Small counties | established (25+ months) | 539 | $5,426 | 47 | 4 | $1,714 |
| Small counties | new, months 13-24 | 78 | $2,797 | 26 | 2 | $1,480 |
| Small counties | new, months 1-12 | 85 | $3,568 | 36 | 3 | $1,314 |

The "months 1-12" rows include each store's opening stock-up order.

## Ramp-up

New-store sales as a share of the median established store in the same county-size group in the same
calendar month. 2,308 new stores (the 2 with no usable county are left out).

| Month after opening | Stores | Median | Lower quartile | Upper quartile |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2,308 | 96% | 49% | 180% |
| 2 | 2,259 | 48% | 15% | 125% |
| 3 | 2,235 | 49% | 20% | 121% |
| 6 | 2,157 | 52% | 22% | 123% |
| 9 | 2,067 | 54% | 24% | 129% |
| 12 | 1,979 | 56% | 25% | 130% |
| 15 | 1,863 | 59% | 27% | 134% |
| 18 | 1,780 | 61% | 29% | 141% |
| 21 | 1,715 | 62% | 30% | 145% |
| 24 | 1,643 | 66% | 33% | 140% |

The median curve does not reach 100% in any month from 2 to 24. Order lines follow the same pattern:
the median new store has 51% of the established median's order lines in month 2, 54% in month 12 and
61% in month 24.

Median share by county size:

| Month | Large counties | Mid-size counties | Small counties |
| ---: | ---: | ---: | ---: |
| 2 | 53% | 39% | 49% |
| 12 | 66% | 47% | 52% |
| 24 | 72% | 60% | 60% |

Median share by type of site:

| Month | First store at the address | Address used by an earlier store number |
| ---: | ---: | ---: |
| 2 | 40% (1,824 stores) | 89% (435 stores) |
| 12 | 49% (1,618 stores) | 90% (361 stores) |
| 24 | 58% (1,383 stores) | 114% (260 stores) |

Reaching the established median. A store counts as having reached it at the first month where its sales
over three months in a row are at least the established median over the same months. Month 1 is never
part of the window, so month 4 is the earliest possible.

| Measure | All new stores | First store at the address | Address used before |
| --- | ---: | ---: | ---: |
| Opened early enough for 24 months to be on record | 1,955 | 1,615 | 340 |
| Stopped ordering before month 24 | 312 | 232 | 80 |
| of which had reached the median before stopping | 106 | 75 | 31 |
| Have all 24 months | 1,643 | 1,383 | 260 |
| Reached the median within 24 months | 687 (41.8%) | 515 (37.2%) | 172 (66.2%) |
| Never reached it within 24 months | 956 | 868 | 88 |
| Median month of reaching it, among those that did | 4 | 4 | 4 |

Share of the 1,643 stores that had reached it by month 6: 31.6%; by month 12: 36.1%; by month 18: 38.8%;
by month 24: 41.8%. The 956 stores that never reached it ordered a median of 37% of the established
median in months 19-24.

## Segments

k-means on nine standardised measures, 1,964 stores (still ordering in the last three complete months,
at least 12 months on record). Silhouette score by number of segments: 4: 0.156, 5: 0.150, 6: 0.137, so
4 was used. Stability over five other random starts: adjusted Rand index 0.972 at worst, 0.985 on
average.

| Segment | Stores | Share of stores | Share of dollars | Median $ / month | Orders / month | $ per order | Products per order | $ per litre | Summer share | Nov-Dec share | Median county population | Opened since 2013 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 483 | 25% | 74% | $25,999 | 6.7 | $3,860 | 24.7 | $17.95 | 24.6% | 18.9% | 99,275 | 42% |
| B | 584 | 30% | 13% | $5,975 | 4.0 | $1,585 | 14.5 | $24.75 | 25.2% | 17.4% | 152,854 | 78% |
| C | 723 | 37% | 12% | $4,512 | 2.9 | $1,548 | 13.5 | $20.07 | 25.9% | 17.7% | 17,096 | 76% |
| D | 174 | 9% | 2% | $2,200 | 1.0 | $1,991 | 15.4 | $23.61 | 20.2% | 23.8% | 43,249 | 68% |

## Prediction

Target: total dollars ordered in months 4-12. Inputs: dollars in months 1, 2 and 3, order lines and
orders in months 1-3, county-size group, and whether the address had been used by an earlier store
number. 1,979 of the 2,308 new stores have 12 complete months and can be used.

Main test. Trained on 1,221 stores whose first 12 months ended before 2022 (opened January 2013 to
January 2021). Tested on 621 stores opened in 2022-2025. The median test store ordered $42,286 in
months 4-12 and the mean was $76,231.

| Method | Stores | Mean absolute error | Median absolute error | Median % error | Total absolute error / total sales |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline (county-size-group median) | 621 | $56,263 | $20,877 | 60% | 74% |
| Run-rate (months 2-3 x typical growth) | 621 | $31,235 | $12,695 | 33% | 41% |
| Ridge regression on first 3 months | 621 | $37,475 | $14,463 | 38% | 49% |

Difference in mean absolute error against the baseline, with a 95% interval from resampling the 621
test stores 2,000 times:

| Method | Difference | 95% interval |
| --- | ---: | ---: |
| Run-rate | -$25,029 | -$32,519 to -$17,531 |
| Ridge regression | -$18,789 | -$23,713 to -$13,940 |

Second test, one opening year at a time (for each year 2016 to 2025, train only on stores whose first
12 months ended before that year), 1,652 test stores in total:

| Method | Mean absolute error | Median absolute error | Median % error | Total absolute error / total sales |
| --- | ---: | ---: | ---: | ---: |
| Baseline (county-size-group median) | $53,483 | $20,409 | 66% | 76% |
| Run-rate (months 2-3 x typical growth) | $25,848 | $10,475 | 31% | 37% |
| Ridge regression on first 3 months | $29,955 | $10,377 | 34% | 42% |

Mean absolute error by opening year:

| Opening year | Baseline | Run-rate | Ridge |
| ---: | ---: | ---: | ---: |
| 2016 | $50,789 | $18,355 | $27,869 |
| 2017 | $42,977 | $18,793 | $18,817 |
| 2018 | $47,923 | $16,168 | $21,042 |
| 2019 | $27,788 | $17,373 | $13,870 |
| 2020 | $51,795 | $29,501 | $25,794 |
| 2021 | $101,193 | $36,922 | $53,828 |
| 2022 | $68,541 | $42,306 | $45,883 |
| 2023 | $67,500 | $25,666 | $34,308 |
| 2024 | $45,129 | $27,113 | $35,385 |
| 2025 | $41,562 | $28,426 | $30,309 |

The run-rate rule beat the baseline in every year. The ridge regression beat the run-rate rule in two of
the ten years (2019 and 2020).

## Things that did not work, or that I am unsure about

- The portal's older API address for this dataset (`https://data.iowa.gov/resource/m3tr-qhgy.json`)
  returned an error page. The current portal offers whole-table CSV and JSON downloads; its pages also
  have a query preview, but that is part of the web page and not a documented API, so I did not build
  on it. The whole table is therefore downloaded and aggregated locally.
- The invoice id is not a unique line id for the whole period. From September 2025 the portal publishes
  the invoice number without a line number, so it repeats on every line of an order. The mart therefore
  has no line-level key. Orders are counted by deriving an order id from the invoice id in both formats.
  I checked this on the smoke slice only: lines per order came to about 16 both before and after the
  change (34,682 lines on 2,204 orders in 2013; 41,658 lines on 2,649 orders in 2026).
- The ridge regression was expected to beat the simple run-rate rule and did not, on mean absolute
  error, in the main test.
- The segments overlap (silhouette 0.16). They are a useful way to cut the stores into groups, not
  proof that four natural types exist.
- The "address used before" flag depends on exact address spelling and is likely to miss some changes
  of owner.
