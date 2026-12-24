-- 04_fact_store_month.sql
-- Grain: one row per store per calendar month, from the store's opening month
-- to the month of its last order. Months inside that span with no orders are
-- kept as zero rows (has_orders = false) so that a quiet month counts as a
-- quiet month instead of disappearing from averages and medians.

CREATE OR REPLACE TABLE fact_store_month AS
WITH monthly AS (
    SELECT
        store_no,
        month_start,
        sum(sales_dollars)                    AS sales_dollars,
        sum(bottles)                          AS bottles,
        sum(liters)                           AS liters,
        count(*)                              AS order_lines,
        count(DISTINCT order_id)              AS orders,
        count(DISTINCT order_date)            AS order_days,
        count(DISTINCT item_no)               AS distinct_items,
        count(*) FILTER (WHERE is_return)     AS return_lines
    FROM stg_sales
    GROUP BY store_no, month_start
),
months AS (
    SELECT DISTINCT month_start, is_complete_month FROM dim_date
),
grid AS (
    SELECT s.store_no, s.opening_month, d.month_start, d.is_complete_month
    FROM dim_store s
    JOIN months d
      ON d.month_start BETWEEN s.opening_month AND s.last_order_month
)
SELECT
    g.store_no,
    g.month_start,
    datediff('month', g.opening_month, g.month_start) + 1 AS store_age_month,
    CAST(coalesce(m.sales_dollars, 0) AS DECIMAL(16, 2))  AS sales_dollars,
    coalesce(m.bottles, 0)                                AS bottles,
    coalesce(m.liters, 0.0)                               AS liters,
    coalesce(m.order_lines, 0)                            AS order_lines,
    coalesce(m.orders, 0)                                 AS orders,
    coalesce(m.order_days, 0)                             AS order_days,
    coalesce(m.distinct_items, 0)                         AS distinct_items,
    coalesce(m.return_lines, 0)                           AS return_lines,
    m.store_no IS NOT NULL                                AS has_orders,
    g.is_complete_month
FROM grid g
LEFT JOIN monthly m
  ON m.store_no = g.store_no AND m.month_start = g.month_start
ORDER BY g.store_no, g.month_start;
