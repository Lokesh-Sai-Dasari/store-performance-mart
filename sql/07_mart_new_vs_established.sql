-- 07_mart_new_vs_established.sql
-- A like-for-like snapshot over the last 12 complete months: store-months are
-- labelled by how long the store had been open in that month, then summarised
-- per county-size group. Medians are used because a few very large stores
-- would dominate an average.

CREATE OR REPLACE TABLE mart_new_vs_established AS
WITH window_months AS (
    SELECT
        f.store_no,
        s.county_size_group,
        CASE
            WHEN s.cohort = 'present_at_start' OR f.store_age_month > 24 THEN 'established (25+ months)'
            WHEN f.store_age_month > 12                                   THEN 'new, months 13-24'
            ELSE                                                               'new, months 1-12'
        END                                   AS age_band,
        CAST(f.sales_dollars AS DOUBLE)       AS sales_dollars,
        f.order_lines,
        f.orders,
        CASE WHEN f.orders > 0 THEN CAST(f.sales_dollars AS DOUBLE) / f.orders END AS dollars_per_order
    FROM fact_store_month f
    JOIN dim_store s USING (store_no)
    CROSS JOIN mart_params p
    WHERE f.is_complete_month
      AND f.month_start > p.data_last_complete_month - INTERVAL 12 MONTH
      AND s.county_size_group <> 'unknown'
)
SELECT
    county_size_group,
    age_band,
    count(DISTINCT store_no)       AS stores,
    count(*)                       AS store_months,
    median(sales_dollars)          AS median_monthly_sales,
    median(order_lines)            AS median_monthly_order_lines,
    median(orders)                 AS median_monthly_orders,
    median(dollars_per_order)      AS median_dollars_per_order
FROM window_months
GROUP BY GROUPING SETS ((county_size_group, age_band), (age_band))
ORDER BY county_size_group NULLS FIRST, age_band;
