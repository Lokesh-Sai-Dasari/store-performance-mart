-- 06_mart_new_store_ramp.sql
-- Compares each new store, month by month, with the typical established store
-- in the same county-size group in the same calendar month.
--
-- Established = already trading when the data starts, or open for more than
-- {{established_after_months}} months. Comparing within the same calendar
-- month removes seasonality and the long-run growth in prices and volumes.

CREATE OR REPLACE TABLE mart_established_benchmark AS
SELECT
    s.county_size_group,
    f.month_start,
    count(*)                               AS established_stores,
    CAST(median(f.sales_dollars) AS DOUBLE) AS median_sales_dollars,
    median(f.order_lines)                  AS median_order_lines,
    median(f.orders)                       AS median_orders
FROM fact_store_month f
JOIN dim_store s USING (store_no)
CROSS JOIN mart_params p
WHERE f.is_complete_month
  AND s.county_size_group <> 'unknown'
  AND (s.cohort = 'present_at_start' OR f.store_age_month > p.established_after_months)
GROUP BY s.county_size_group, f.month_start;

CREATE OR REPLACE TABLE mart_new_store_ramp AS
SELECT
    f.store_no,
    s.county_size_group,
    s.opening_month,
    s.opening_year,
    s.opened_at_reused_address,
    f.store_age_month,
    f.month_start,
    CAST(f.sales_dollars AS DOUBLE)                    AS sales_dollars,
    f.order_lines,
    f.orders,
    b.established_stores,
    b.median_sales_dollars                             AS established_median_sales,
    b.median_order_lines                               AS established_median_lines,
    CAST(f.sales_dollars AS DOUBLE) / nullif(b.median_sales_dollars, 0) AS sales_ratio,
    f.order_lines / nullif(b.median_order_lines, 0)    AS lines_ratio
FROM fact_store_month f
JOIN dim_store s USING (store_no)
JOIN mart_established_benchmark b
  ON b.county_size_group = s.county_size_group
 AND b.month_start = f.month_start
WHERE s.cohort = 'new'
  AND f.is_complete_month
ORDER BY f.store_no, f.store_age_month;
