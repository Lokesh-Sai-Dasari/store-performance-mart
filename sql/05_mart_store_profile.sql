-- 05_mart_store_profile.sql
-- One row per store with the measures used to group stores into segments.
-- Each store is described over its most recent 24 complete months (12 if it
-- has fewer than 24), so every store's window covers whole calendar years and
-- the seasonal measures are comparable. Stores with under 12 complete months
-- are left out.

CREATE OR REPLACE TABLE mart_store_profile AS
WITH complete AS (
    SELECT
        f.*,
        row_number() OVER (PARTITION BY store_no ORDER BY month_start DESC) AS recency,
        count(*)     OVER (PARTITION BY store_no)                           AS months_available
    FROM fact_store_month f
    WHERE f.is_complete_month
),
win AS (
    SELECT *
    FROM complete
    WHERE months_available >= 12
      AND recency <= CASE WHEN months_available >= 24 THEN 24 ELSE 12 END
),
agg AS (
    SELECT
        store_no,
        count(*)                                   AS window_months,
        min(month_start)                           AS window_first_month,
        max(month_start)                           AS window_last_month,
        CAST(sum(sales_dollars) AS DOUBLE)         AS dollars,
        sum(orders)                                AS orders,
        sum(order_lines)                           AS order_lines,
        sum(liters)                                AS liters,
        CAST(sum(sales_dollars) FILTER (WHERE month(month_start) IN (6, 7, 8)) AS DOUBLE) AS summer_dollars,
        CAST(sum(sales_dollars) FILTER (WHERE month(month_start) IN (11, 12)) AS DOUBLE)  AS holiday_dollars,
        avg(CAST(has_orders AS INTEGER))           AS share_of_months_with_orders
    FROM win
    GROUP BY store_no
),
month_of_year AS (
    SELECT store_no, month(month_start) AS moy, CAST(sum(sales_dollars) AS DOUBLE) AS dollars
    FROM win
    GROUP BY 1, 2
),
seasonality AS (
    SELECT store_no, stddev_pop(dollars) / nullif(avg(dollars), 0) AS seasonality_cv
    FROM month_of_year
    GROUP BY store_no
),
orders_in_window AS (
    SELECT DISTINCT s.store_no, s.order_id, s.order_date
    FROM stg_sales s
    JOIN agg a
      ON a.store_no = s.store_no
     AND s.month_start BETWEEN a.window_first_month AND a.window_last_month
),
weekday_counts AS (
    SELECT store_no, isodow(order_date) AS iso_weekday, count(*) AS n
    FROM orders_in_window
    GROUP BY 1, 2
),
weekday_mix AS (
    SELECT
        store_no,
        max(n) / sum(n)                                   AS top_weekday_share,
        arg_max(iso_weekday, n)                           AS top_weekday,
        coalesce(sum(n) FILTER (WHERE iso_weekday <= 2), 0) / sum(n) AS early_week_share
    FROM weekday_counts
    GROUP BY store_no
)
SELECT
    a.store_no,
    d.cohort,
    d.county_size_group,
    d.county_population,
    d.is_active,
    a.window_months,
    a.window_first_month,
    a.window_last_month,
    a.dollars / a.window_months                 AS avg_monthly_dollars,
    a.orders / a.window_months                  AS orders_per_month,
    a.dollars / a.orders                        AS dollars_per_order,
    a.order_lines / a.orders                    AS lines_per_order,
    a.dollars / nullif(a.liters, 0)             AS dollars_per_liter,
    coalesce(a.summer_dollars, 0) / a.dollars   AS summer_share,    -- 3 of 12 months: even spread = 0.25
    coalesce(a.holiday_dollars, 0) / a.dollars  AS holiday_share,   -- 2 of 12 months: even spread = 0.167
    s.seasonality_cv,
    w.top_weekday_share,
    w.top_weekday,
    w.early_week_share,
    a.share_of_months_with_orders
FROM agg a
JOIN dim_store d USING (store_no)
JOIN seasonality s USING (store_no)
JOIN weekday_mix w USING (store_no)
WHERE a.dollars > 0 AND a.orders > 0 AND a.liters > 0
ORDER BY a.store_no;
