-- 90_quality_checks.sql
-- Data-quality checks. Each SELECT returns one row:
--   check_name, severity ('error' fails the build, 'warn' is reported only),
--   observed, expected, passed, detail.
-- The build stops if any 'error' check has passed = false.

CREATE OR REPLACE TABLE dq_results AS
WITH raw_totals AS (
    SELECT
        count(*)                                                       AS n,
        coalesce(sum(try_cast(sales_dollars AS DECIMAL(14, 2))), 0)    AS dollars
    FROM raw_sales
),
stg_totals AS (
    SELECT count(*) AS n, coalesce(sum(sales_dollars), 0) AS dollars, coalesce(sum(bottles), 0) AS bottles
    FROM stg_sales
),
rej_totals AS (
    SELECT count(*) AS n, coalesce(sum(sales_dollars), 0) AS dollars FROM stg_rejects
),
fact_totals AS (
    SELECT
        count(*)                        AS n,
        coalesce(sum(sales_dollars), 0) AS dollars,
        coalesce(sum(bottles), 0)       AS bottles,
        coalesce(sum(order_lines), 0)   AS order_lines
    FROM fact_store_month
)

-- 1. row counts ------------------------------------------------------------
SELECT 'raw table is not empty' AS check_name, 'error' AS severity,
       CAST(n AS DOUBLE) AS observed, '> 0' AS expected, n > 0 AS passed,
       'rows in the raw table' AS detail
FROM raw_totals

UNION ALL
SELECT 'every raw row is staged or rejected', 'error',
       CAST(s.n + j.n AS DOUBLE), CAST(r.n AS VARCHAR), s.n + j.n = r.n,
       'staged rows + rejected rows = raw rows'
FROM raw_totals r, stg_totals s, rej_totals j

UNION ALL
SELECT 'rejected rows stay under the limit', 'error',
       round(100.0 * j.n / greatest(r.n, 1), 4), '<= {{max_reject_pct}} %',
       100.0 * j.n / greatest(r.n, 1) <= {{max_reject_pct}},
       'percent of raw rows rejected for a missing store, date or amount'
FROM raw_totals r, rej_totals j

UNION ALL
SELECT 'fact rows match the store-month grid', 'error',
       CAST(f.n AS DOUBLE), CAST(g.n AS VARCHAR), f.n = g.n,
       'one fact row for every month between a store''s first and last order'
FROM fact_totals f,
     (SELECT coalesce(sum(datediff('month', opening_month, last_order_month) + 1), 0) AS n
      FROM dim_store) g

UNION ALL
SELECT 'dim_store has one row per staged store', 'error',
       CAST((SELECT count(*) FROM dim_store) AS DOUBLE),
       CAST((SELECT count(DISTINCT store_no) FROM stg_sales) AS VARCHAR),
       (SELECT count(*) FROM dim_store) = (SELECT count(DISTINCT store_no) FROM stg_sales),
       'store count in the dimension = distinct stores in staging'

UNION ALL
SELECT 'dim_date has no missing days', 'error',
       CAST((SELECT count(*) FROM dim_date) AS DOUBLE),
       CAST((SELECT datediff('day', min(date_key), max(date_key)) + 1 FROM dim_date) AS VARCHAR),
       (SELECT count(*) FROM dim_date) = (SELECT datediff('day', min(date_key), max(date_key)) + 1 FROM dim_date),
       'row count = days between the first and last date'

-- 2. null keys ---------------------------------------------------------------
UNION ALL
SELECT 'no null keys in dim_store', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'rows with a null store_no or opening_month'
FROM dim_store WHERE store_no IS NULL OR opening_month IS NULL

UNION ALL
SELECT 'no null keys in dim_date', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'rows with a null date_key or month_start'
FROM dim_date WHERE date_key IS NULL OR month_start IS NULL

UNION ALL
SELECT 'no null keys in fact_store_month', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'rows with a null store_no or month_start'
FROM fact_store_month WHERE store_no IS NULL OR month_start IS NULL

-- 3. duplicate keys ----------------------------------------------------------
UNION ALL
SELECT 'no duplicate keys in dim_store', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'store_no values that appear more than once'
FROM (SELECT store_no FROM dim_store GROUP BY 1 HAVING count(*) > 1)

UNION ALL
SELECT 'no duplicate keys in dim_date', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'date_key values that appear more than once'
FROM (SELECT date_key FROM dim_date GROUP BY 1 HAVING count(*) > 1)

UNION ALL
SELECT 'no duplicate keys in fact_store_month', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, '(store_no, month_start) pairs that appear more than once'
FROM (SELECT store_no, month_start FROM fact_store_month GROUP BY 1, 2 HAVING count(*) > 1)

-- 4. keys join ---------------------------------------------------------------
UNION ALL
SELECT 'every fact row has a store in dim_store', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'fact rows whose store_no is missing from dim_store'
FROM fact_store_month f ANTI JOIN dim_store s USING (store_no)

UNION ALL
SELECT 'every fact month exists in dim_date', 'error',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0, 'fact rows whose month_start is missing from dim_date'
FROM fact_store_month f ANTI JOIN (SELECT DISTINCT month_start FROM dim_date) d USING (month_start)

-- 5. totals reconcile --------------------------------------------------------
UNION ALL
SELECT 'dollars reconcile: raw = staged + rejected', 'error',
       CAST(s.dollars + j.dollars AS DOUBLE), CAST(r.dollars AS VARCHAR),
       s.dollars + j.dollars = r.dollars,
       'sum of sales_dollars, to the cent'
FROM raw_totals r, stg_totals s, rej_totals j

UNION ALL
SELECT 'dollars reconcile: fact = staged', 'error',
       CAST(f.dollars AS DOUBLE), CAST(s.dollars AS VARCHAR), f.dollars = s.dollars,
       'sum of sales_dollars, to the cent'
FROM fact_totals f, stg_totals s

UNION ALL
SELECT 'bottles reconcile: fact = staged', 'error',
       CAST(f.bottles AS DOUBLE), CAST(s.bottles AS VARCHAR), f.bottles = s.bottles,
       'sum of bottles'
FROM fact_totals f, stg_totals s

UNION ALL
SELECT 'order lines reconcile: fact = staged', 'error',
       CAST(f.order_lines AS DOUBLE), CAST(s.n AS VARCHAR), f.order_lines = s.n,
       'sum of order_lines in the fact = staged row count'
FROM fact_totals f, stg_totals s

-- 6. sense checks (reported, do not fail the build) --------------------------
UNION ALL
SELECT 'stores with no usable county', 'warn',
       round(100.0 * count(*) FILTER (WHERE county_size_group = 'unknown') / greatest(count(*), 1), 2),
       '<= 2 %',
       100.0 * count(*) FILTER (WHERE county_size_group = 'unknown') / greatest(count(*), 1) <= 2,
       'percent of stores whose county could not be matched to the population table'
FROM dim_store

UNION ALL
SELECT 'line ids are unique where the portal publishes line numbers', 'warn',
       CAST(count(*) AS DOUBLE), '0', count(*) = 0,
       'repeated invoice line ids among ids that carry a line number'
FROM (SELECT invoice_line_id FROM stg_sales
      WHERE length(invoice_line_id) >= 12
      GROUP BY 1 HAVING count(*) > 1)

UNION ALL
SELECT 'return lines are a small share', 'warn',
       round(100.0 * count(*) FILTER (WHERE is_return) / greatest(count(*), 1), 3), '<= 1 %',
       100.0 * count(*) FILTER (WHERE is_return) / greatest(count(*), 1) <= 1,
       'percent of staged lines with a negative dollar amount'
FROM stg_sales;
