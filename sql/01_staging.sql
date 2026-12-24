-- 01_staging.sql
-- Raw order lines (all text) -> typed, cleaned order lines.
-- Nothing is dropped silently: every raw row lands in stg_sales or in
-- stg_rejects with a reason, and the checks reconcile the two to the raw table.

CREATE OR REPLACE VIEW raw_sales AS
SELECT * FROM read_parquet('{{raw_glob}}');

CREATE OR REPLACE TABLE seed_county_population AS
SELECT
    CAST(county_fips AS VARCHAR)              AS county_fips,
    county_name,
    CAST(population_2020_base AS INTEGER)     AS population_2020,
    CAST(population_2024_estimate AS INTEGER) AS population_2024
FROM read_csv('{{county_seed}}', header = true, all_varchar = true);

CREATE OR REPLACE TEMP TABLE stg_typed AS
SELECT
    nullif(trim(invoice_id), '')                             AS invoice_line_id,
    -- Until 2025-08 the invoice id ends in a 5-digit line number
    -- (S + 6 digits + line, or INV- + 6/7 digits + line). After that the
    -- portal publishes the invoice number only, repeated on every line.
    CASE
        WHEN length(trim(invoice_id)) >= 12
            THEN left(trim(invoice_id), length(trim(invoice_id)) - 5)
        ELSE nullif(trim(invoice_id), '')
    END                                                      AS order_id,
    try_cast(ordered_on AS DATE)                             AS order_date,
    nullif(trim(store_no), '')                               AS store_no,
    nullif(trim(store_name), '')                             AS store_name,
    nullif(upper(trim(regexp_replace(store_address, '\s+', ' ', 'g'))), '') AS store_address,
    nullif(upper(trim(store_city)), '')                      AS store_city,
    nullif(left(trim(store_zip_code), 5), '')                AS store_zip,
    nullif(trim(county_fips_code), '')                       AS county_fips,
    nullif(trim(item_no), '')                                AS item_no,
    try_cast(sales_bottles AS INTEGER)                       AS bottles,
    try_cast(sales_dollars AS DECIMAL(14, 2))                AS sales_dollars,
    try_cast(sales_liters AS DOUBLE)                         AS liters,
    source_dataset_id
FROM raw_sales;

CREATE OR REPLACE TABLE stg_rejects AS
SELECT
    CASE
        WHEN store_no IS NULL      THEN 'missing store number'
        WHEN order_date IS NULL    THEN 'missing or unreadable order date'
        WHEN sales_dollars IS NULL THEN 'missing or unreadable dollar amount'
    END AS reject_reason,
    *
FROM stg_typed
WHERE store_no IS NULL OR order_date IS NULL OR sales_dollars IS NULL;

CREATE OR REPLACE TABLE stg_sales AS
SELECT
    invoice_line_id,
    coalesce(order_id, store_no || '|' || CAST(order_date AS VARCHAR)) AS order_id,
    order_date,
    CAST(date_trunc('month', order_date) AS DATE) AS month_start,
    store_no,
    store_name,
    store_address,
    store_city,
    store_zip,
    county_fips,
    item_no,
    coalesce(bottles, 0)  AS bottles,
    sales_dollars,
    coalesce(liters, 0.0) AS liters,
    sales_dollars < 0     AS is_return,
    source_dataset_id
FROM stg_typed
WHERE store_no IS NOT NULL AND order_date IS NOT NULL AND sales_dollars IS NOT NULL;

-- One-row table of the dates every later step agrees on.
-- The last calendar month only counts as complete when the data reaches its
-- final days; an incomplete month would look like a sales drop.
CREATE OR REPLACE TABLE mart_params AS
WITH span AS (
    SELECT min(order_date) AS first_date, max(order_date) AS last_date
    FROM stg_sales
),
months AS (
    SELECT
        first_date,
        last_date,
        CAST(date_trunc('month', first_date) AS DATE) AS data_first_month,
        CASE
            WHEN last_date >= last_day(last_date) - INTERVAL 3 DAY
                THEN CAST(date_trunc('month', last_date) AS DATE)
            ELSE CAST(date_trunc('month', last_date) - INTERVAL 1 MONTH AS DATE)
        END AS data_last_complete_month
    FROM span
)
SELECT
    first_date,
    last_date,
    data_first_month,
    data_last_complete_month,
    {{left_censor_months}} AS left_censor_months,
    -- Stores first seen before this month were already trading when the data
    -- starts, so their real opening date is unknown.
    CAST(data_first_month + INTERVAL {{left_censor_months}} MONTH AS DATE) AS new_store_cutoff_month,
    {{established_after_months}} AS established_after_months,
    {{large_county_min_pop}} AS large_county_min_pop,
    {{mid_county_min_pop}}   AS mid_county_min_pop
FROM months;
