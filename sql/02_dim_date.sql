-- 02_dim_date.sql
-- One row per calendar day from the first month in the data to the end of the
-- last month in the data.

CREATE OR REPLACE TABLE dim_date AS
WITH bounds AS (
    SELECT
        data_first_month                                     AS first_day,
        last_day(CAST(date_trunc('month', last_date) AS DATE)) AS last_day_in_data,
        data_last_complete_month
    FROM mart_params
),
days AS (
    SELECT CAST(unnest(generate_series(first_day, last_day_in_data, INTERVAL 1 DAY)) AS DATE) AS date_key,
           data_last_complete_month
    FROM bounds
)
SELECT
    date_key,
    CAST(date_trunc('month', date_key) AS DATE) AS month_start,
    year(date_key)                              AS year,
    quarter(date_key)                           AS quarter,
    month(date_key)                             AS month,
    monthname(date_key)                         AS month_name,
    isodow(date_key)                            AS iso_weekday,       -- 1 = Monday
    dayname(date_key)                           AS weekday_name,
    isodow(date_key) >= 6                       AS is_weekend,
    date_trunc('month', date_key) <= data_last_complete_month AS is_complete_month
FROM days
ORDER BY date_key;
