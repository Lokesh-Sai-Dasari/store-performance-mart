# Data dictionary

All tables live in one DuckDB file (`data/full/mart.duckdb` after a full run). They are built by the
SQL files in `sql/`, run in the order of their numbers.

Two words are used in a specific way throughout:

- **Sales** means the dollars a store ordered from the state wholesaler. It is a stand-in for what the
  store sold to customers, not a till figure.
- **Order line** means one product on one order. Order lines and orders are the stand-in for how busy
  a store is.

## Source

`raw_sales` (view over the downloaded Parquet files, every column kept as text)

| Column | Meaning |
| --- | --- |
| invoice_id | Invoice number. Until August 2025 it ends in a 5-digit line number; after that the portal publishes the invoice number only, repeated on each line. |
| ordered_on | Date of the order. |
| store_no | Store number issued by the state. Text, because newer numbers have leading zeros. |
| store_name, store_address, store_city, store_zip_code | Store details as written on the order. |
| county_fips_code, county_name | County of the store. Blank on some lines. |
| item_no, im_desc, category_code, category_name, vendor_number, vendor_name | Product, category and supplier. |
| pack, bottle_volume_ml, state_bottle_cost, state_bottle_retail | Product pack and price details. |
| sales_bottles, sales_dollars, sales_liters, sales_gallons | Quantity and value of the line. Negative values are returns. |
| source_dataset_id | Added at download: the portal dataset the row came from. |

`seed_county_population` (from `seeds/county_population.csv`, U.S. Census Bureau)

| Column | Meaning |
| --- | --- |
| county_fips | 5-digit county code. |
| county_name | County name. |
| population_2020 | Population, April 1, 2020 estimates base. Used for the county-size groups. |
| population_2024 | Population estimate for July 1, 2024. Not used in the analysis. |

## Staging

`stg_sales` - one row per valid order line

| Column | Meaning |
| --- | --- |
| invoice_line_id | The raw invoice id, trimmed. |
| order_id | The invoice id without its line number, so all lines of one order share it. |
| order_date | Order date. |
| month_start | First day of the order's month. |
| store_no | Store number. |
| store_name, store_address, store_city, store_zip | Store details, trimmed and upper-cased. |
| county_fips | County code as reported on the line (may be null). |
| item_no | Product number. |
| bottles, sales_dollars, liters | Quantity and value. `sales_dollars` is a decimal with 2 places. |
| is_return | True when `sales_dollars` is negative. |
| source_dataset_id | Portal dataset the row came from. |

`stg_rejects` - raw rows left out of `stg_sales`, with `reject_reason` (missing store number, missing or
unreadable date, missing or unreadable dollar amount). The checks require raw rows = staged + rejected.

`stg_store_address` - every (store number, street address) pair with the first date it was used. Used
to spot a new store number at an address an earlier store number already used.

`mart_params` - one row holding the dates and thresholds every later step agrees on

| Column | Meaning |
| --- | --- |
| first_date, last_date | First and last order date in the data. |
| data_first_month | First month in the data. |
| data_last_complete_month | Last month counted as complete (the data must reach within 3 days of month end). |
| left_censor_months, new_store_cutoff_month | Stores first seen before the cut-off month were already trading when the data starts. |
| established_after_months | Months open before a store counts as established (24). |
| large_county_min_pop, mid_county_min_pop | Population thresholds for the county-size groups (90,000 and 20,000). |

## Dimensions

`dim_store` - one row per store number (key: `store_no`)

| Column | Meaning |
| --- | --- |
| store_no | Store number. |
| store_name, store_address, store_city, store_zip | Most recent details seen for the store. |
| county_fips, county_name, county_population | County most often reported for the store; if none, the county most often reported for its city. |
| county_size_group | `large` (90,000 or more people), `mid` (20,000 to 89,999), `small` (under 20,000), `unknown`. |
| county_from_city | True when the county had to be filled in from the city. |
| first_order_date, last_order_date | First and last order on record. |
| opening_month | Month of the first order. This is the store's opening month for the analysis. |
| last_order_month | Month of the last order. |
| months_with_orders | Number of months with at least one order. |
| cohort | `present_at_start` if the opening month is in the first 12 months of the data (real opening date unknown), else `new`. |
| opening_year | Year of the opening month. |
| opened_at_reused_address | True when an earlier store number had already used the store's first address (likely a change of owner). |
| is_active | True when the store ordered in the last three complete months. |
| months_open_observed | Months from opening to its last order month. |

`dim_date` - one row per calendar day (key: `date_key`)

| Column | Meaning |
| --- | --- |
| date_key | The date. |
| month_start | First day of the month; joins to `fact_store_month.month_start`. |
| year, quarter, month, month_name | Calendar parts. |
| iso_weekday, weekday_name, is_weekend | Day of week (1 = Monday). |
| is_complete_month | False for a final month the data does not fully cover. |

## Fact

`fact_store_month` - one row per store per month from its opening month to its last order month
(key: `store_no`, `month_start`)

| Column | Meaning |
| --- | --- |
| store_no, month_start | Keys to `dim_store` and `dim_date`. |
| store_age_month | 1 in the opening month, 2 in the next, and so on. |
| sales_dollars | Dollars ordered in the month (returns netted off). |
| bottles, liters | Bottles and litres ordered. |
| order_lines | Number of order lines. |
| orders | Number of distinct orders. |
| order_days | Number of distinct days with an order. |
| distinct_items | Number of distinct products ordered. |
| return_lines | Lines with a negative dollar amount. |
| has_orders | False for a month inside the store's life with no orders; the measures are then zero. |
| is_complete_month | Copied from `dim_date`. Analyses use complete months only. |

## Analysis tables

`mart_store_profile` - one row per store with at least 12 complete months, measured over its most recent
24 complete months (12 if it has fewer than 24)

| Column | Meaning |
| --- | --- |
| avg_monthly_dollars | Average dollars ordered per month. |
| orders_per_month | Average number of orders per month. |
| dollars_per_order | Average order size in dollars. |
| lines_per_order | Average number of products on an order. |
| dollars_per_liter | Dollars per litre, a rough measure of how pricey the mix is. |
| summer_share | Share of dollars ordered in June to August (an even spread would be 0.25). |
| holiday_share | Share of dollars ordered in November and December (an even spread would be 0.167). |
| seasonality_cv | Spread of the 12 calendar-month totals relative to their average. |
| top_weekday_share, top_weekday | Share of orders placed on the store's most common weekday, and which day. |
| early_week_share | Share of orders placed on Monday or Tuesday. |
| share_of_months_with_orders | Share of months in the window with at least one order. |
| cohort, county_size_group, county_population, is_active | Copied from `dim_store`. |

`mart_established_benchmark` - per county-size group and month: the number of established stores and
their median sales, order lines and orders.

`mart_new_store_ramp` - one row per new store per month of age: its sales and order lines, the
established median for the same county-size group in the same calendar month, and the ratio of the two
(`sales_ratio`, `lines_ratio`).

`mart_new_vs_established` - medians over the last 12 complete months by store age band (months 1-12,
months 13-24, established) and county-size group.

`dq_results` - one row per data-quality check: `check_name`, `severity` (`error` stops the build,
`warn` is reported), `observed`, `expected`, `passed`, `detail`.
