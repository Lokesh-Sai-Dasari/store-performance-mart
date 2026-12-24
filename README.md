# Store performance mart

How do new store locations compare with established ones, what kinds of stores are there, and how early
can you tell how a new store's first year will go? This project answers those three questions on a real
public dataset, starting from the raw files and ending with a one-page report a manager can read.

It has two halves. The first is a small data mart: plain SQL files that turn 35.5 million raw order lines
into a store table, a date table and a monthly fact table, with checks that stop the build if the numbers
do not add up. The second is the analysis that runs on top of the mart.

## The data, and what it is not

Iowa sells spirits to shops through a state wholesaler, and the state publishes every order line since
January 2012: which store ordered, on what date, which product, how many bottles and for how many
dollars. The data is public (CC BY) on the State of Iowa open-data portal, `data.iowa.gov`, under
"Iowa Liquor Sales".

It is useful here because it has the same shape as a retail chain's own data: thousands of physical
locations, dated dollar amounts, and locations that open at different times. But it is important to be
clear about what it measures:

- **"Sales" in this project means what a store ordered from the wholesaler.** That is a stand-in for
  what the store sold to its customers. It is not till data.
- **"Traffic" means order lines and orders.** That is a stand-in for how busy a store is. There are no
  customer counts.
- **A "new store" is a new store number**, and its opening month is the month of its first order. Stores
  that were already ordering in 2012, the first year of the data, are never counted as new, because
  their real opening date is unknown.

## What it does

1. **Downloads** the 15 yearly files from the portal (about 7.4 GB as CSV) and stores them as Parquet.
2. **Builds the mart** in DuckDB by running the files in `sql/` in order:
   - `01_staging.sql` types and cleans the raw lines. Rows that cannot be used go to a rejects table
     with a reason; nothing is dropped silently.
   - `02_dim_date.sql` makes one row per calendar day.
   - `03_dim_store.sql` makes one row per store: opening month, county, county-size group, whether it
     is new, and whether it opened at an address an earlier store number had already used.
   - `04_fact_store_month.sql` makes one row per store per month with dollars, bottles, order lines and
     orders. A month with no orders inside a store's life is kept as a zero row.
   - `05` to `07` build the tables the analysis reads.
   - `90_quality_checks.sql` runs 21 checks. Any failed build-stopping check ends the run with an error.
3. **Compares new and established stores**: for every month after opening, a new store's sales as a
   share of the median established store in the same county-size group in the same calendar month.
4. **Groups stores into segments** by volume and ordering pattern, using k-means on nine measures.
5. **Predicts** a new store's sales in months 4-12 from its first 3 months, and scores the prediction
   against a naive baseline on stores it has never seen.
6. **Writes** `out/report.html` (one self-contained page with five charts), `out/report.md` and
   `out/metrics.json`.

The column-by-column description of every table is in [docs/data_dictionary.md](docs/data_dictionary.md).

## How to run it

Python 3.12 is needed.

```
python -m venv .venv
.venv\Scripts\activate            # on macOS or Linux: source .venv/bin/activate
pip install -r requirements.txt

pytest -q                         # 32 tests, about 10 seconds
python run.py --smoke             # small real slice (about 120 MB download), under a minute
python run.py                     # full run
```

The full run took 4 minutes 34 seconds from an empty folder on a laptop, most of it the download. The
downloaded files are cached under `data/`, so a second run takes under a minute. The smoke run writes to
`out/smoke/` and its report carries a banner saying its numbers are not the results.

To turn on automatic testing on GitHub, copy `ci/github-actions.yml` to `.github/workflows/ci.yml`.

## Results

These are copied from the full run on 2026-12-24 (data through 30 November 2026). The complete list,
with commands, is in [RESULTS.md](RESULTS.md).

**The data.** 35,501,592 order lines worth $5.31 billion, from 3,536 stores. 1,226 stores were already
trading in 2012; 2,310 opened from January 2013 onward. The mart has 290,300 store-months. All 21
quality checks passed, and the mart's dollar total matches the raw files to the cent. Ten raw lines were
rejected for an unreadable dollar amount.

**New stores do not grow into average stores within two years.** The typical new store orders 48% of the
established-store median in month 2, 56% in month 12 and 66% in month 24. (Month 1 comes out at 96%, but
that is the opening stock-up order, not a month of trade.) Of the 1,643 new stores with a full 24 months
on record, 687 (42%) reached the established median at some point and 956 never did. Those that reached
it mostly did so straight away: half were there by month 4, the earliest the test allows, and 76% by
month 6. The stores that never reached it were still ordering a median of 37% of the established median
in months 19-24. Another 312 stores stopped ordering before month 24.

| Month after opening | Stores | Median share of the established median |
| ---: | ---: | ---: |
| 1 (stock-up order) | 2,308 | 96% |
| 2 | 2,259 | 48% |
| 6 | 2,157 | 52% |
| 12 | 1,979 | 56% |
| 18 | 1,780 | 61% |
| 24 | 1,643 | 66% |

**One in five "new" stores is probably a change of owner.** 451 of the 2,310 new store numbers opened at
an address an earlier store number had used. At month 12 those stores ordered 90% of the established
median, against 49% for stores at a first-time address. Reporting the two together makes new sites look
better than they are.

**New versus established today.** Over the last 12 complete months, a store in its first year ordered a
median of $4,486 a month on 48 order lines. An established store ordered $6,431 on 59 lines. New stores
place fewer orders (3 a month against 4) and smaller ones ($1,389 against $1,848).

**Four types of store.** 1,964 stores that are still ordering fall into four segments:

| Segment | Stores | Share of stores | Share of dollars | In one sentence |
| --- | ---: | ---: | ---: | --- |
| A | 483 | 25% | 74% | High-volume stores that order about $26,000 a month, in large orders more than once a week. |
| B | 584 | 30% | 13% | Mid-volume stores in the biggest counties, ordering about weekly with the priciest product mix. |
| C | 723 | 37% | 12% | Small-county stores that order about $4,500 a month, roughly three small orders. |
| D | 174 | 9% | 2% | Low-volume stores that order about once a month and lean on November and December. |

The segments are cuts through a continuum, not sharply separate clusters (silhouette score 0.16), but
the grouping is stable when the method is re-run from different random starts (adjusted Rand index 0.97
at worst).

**A new store's first three months say a lot about its first year.** On 621 stores that opened in
2022-2025 and were never used for fitting:

| Method | Mean absolute error | Median absolute error | Median % error |
| --- | ---: | ---: | ---: |
| Baseline: median of earlier stores in the same county-size group | $56,263 | $20,877 | 60% |
| Run-rate: the store's own months 2-3, times typical growth | $31,235 | $12,695 | 33% |
| Ridge regression on the first three months | $37,475 | $14,463 | 38% |

The run-rate rule cuts the mean absolute error by $25,029 per store (95% interval $17,531 to $32,519).
The median held-out store ordered $42,286 in months 4-12. The more elaborate regression did not beat the
simple rule on mean absolute error, so the simple rule is the one I would use.

## What I would recommend from this

1. Set a new store's target from its own early months, not from the established average.
2. Report change-of-owner openings separately from genuinely new sites.
3. Use month 3 as the first checkpoint: by then a simple rule gets within 33% of the first-year total
   for the median store.
4. Compare stores within their segment. A quarter of stores hold three quarters of the dollars, so an
   overall average mostly describes those stores.
5. Track early closures as their own measure: 312 of 1,955 new stores (16%) stopped ordering before
   month 24, and a ramp curve only shows the survivors.

## Limits

- These are wholesale orders, not till sales. A store that over-orders, or runs down its stock, looks
  different here from how it actually trades.
- A new store number is not always a new shop. The address check only catches a change of owner when
  the street address is written the same way both times, so the real share may be higher than one in five.
- Dollars are not adjusted for inflation. The ramp-up shares are safe, because each month is compared
  with established stores in the same month. The prediction baseline is not, which is part of why it
  does badly.
- Ramp curves and the prediction cover only stores that kept ordering. Early closures are counted
  separately, not modelled.
- The county-size groups are my own cut (90,000 and 20,000 people, 2020 census base). Other thresholds
  would move the group numbers somewhat.
- Spirits ordering in one state is a stand-in for location performance in general. The method carries
  over to another chain's data; the numbers do not.
- The portal's older API address for this dataset (`/resource/m3tr-qhgy.json`) no longer answers, so
  the project uses the portal's current CSV export. If that address changes, `spm/download.py` is the
  one place to update.

## What is in the repo

```
run.py                     one command: download, build, check, analyse, report
sql/                       the mart, as plain SQL files run in order
spm/download.py            fetches the yearly files and stores them as Parquet
spm/build.py               runs the SQL files and the quality checks
spm/ramp.py                ramp-up curve and time-to-reach-the-median
spm/segments.py            store segments
spm/forecast.py            baseline, run-rate and ridge predictions, and scoring
spm/analysis.py            collects every reported number into metrics.json
spm/report.py, charts.py   writes the HTML and Markdown reports
seeds/county_population.csv   99 Iowa counties, U.S. Census Bureau (built by scripts/build_county_seed.py)
tests/                     32 tests on small hand-checkable tables
docs/data_dictionary.md    every table and column
ci/github-actions.yml      test workflow (copy to .github/workflows/ to enable)
```

Built with AI pair-programming (Claude Code); I reviewed and ran it.
