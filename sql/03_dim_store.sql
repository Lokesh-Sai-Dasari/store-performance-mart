-- 03_dim_store.sql
-- One row per store number, with the attributes the analysis groups by.
--
-- Opening month = month of the store's first order. Stores first seen in the
-- opening months of the data were already trading, so they are labelled
-- 'present_at_start' and never treated as new.

CREATE OR REPLACE TEMP TABLE store_span AS
SELECT
    store_no,
    min(order_date)                      AS first_order_date,
    max(order_date)                      AS last_order_date,
    count(DISTINCT month_start)          AS months_with_orders,
    arg_max(store_name, order_date)      AS store_name,
    arg_min(store_address, order_date)   AS first_address,
    arg_min(store_city, order_date)      AS first_city,
    arg_max(store_address, order_date)   AS store_address,
    arg_max(store_city, order_date)      AS store_city,
    arg_max(store_zip, order_date)       AS store_zip,
    mode(county_fips)                    AS county_fips_reported
FROM stg_sales
GROUP BY store_no;

-- County is blank on some order lines. Fall back to the county most often
-- reported for the same city by other lines.
CREATE OR REPLACE TEMP TABLE city_county AS
SELECT store_city, mode(county_fips) AS county_fips
FROM stg_sales
WHERE county_fips IS NOT NULL AND store_city IS NOT NULL
GROUP BY store_city;

-- Every (store, street address) pair with the first date it was used. A new
-- store number at an address that an earlier store number already used is
-- most likely a change of owner or licence, not a new site.
CREATE OR REPLACE TABLE stg_store_address AS
SELECT
    store_no,
    regexp_replace(store_address, '[^A-Z0-9]', '', 'g') || '|' || store_city AS address_key,
    min(order_date) AS first_seen
FROM stg_sales
WHERE store_address IS NOT NULL AND store_city IS NOT NULL
GROUP BY 1, 2;

CREATE OR REPLACE TABLE dim_store AS
WITH base AS (
    SELECT
        s.*,
        CAST(date_trunc('month', s.first_order_date) AS DATE) AS opening_month,
        CAST(date_trunc('month', s.last_order_date) AS DATE)  AS last_order_month,
        coalesce(s.county_fips_reported, c.county_fips)       AS county_fips,
        s.county_fips_reported IS NULL AND c.county_fips IS NOT NULL AS county_from_city,
        regexp_replace(s.first_address, '[^A-Z0-9]', '', 'g') || '|' || s.first_city AS first_address_key
    FROM store_span s
    LEFT JOIN city_county c USING (store_city)
),
reused AS (
    SELECT DISTINCT b.store_no
    FROM base b
    JOIN stg_store_address a
      ON a.address_key = b.first_address_key
     AND a.store_no <> b.store_no
     AND a.first_seen < b.first_order_date
)
SELECT
    b.store_no,
    b.store_name,
    b.store_address,
    b.store_city,
    b.store_zip,
    b.county_fips,
    p.county_name,
    p.population_2020                      AS county_population,
    CASE
        WHEN p.population_2020 IS NULL                        THEN 'unknown'
        WHEN p.population_2020 >= m.large_county_min_pop      THEN 'large'
        WHEN p.population_2020 >= m.mid_county_min_pop        THEN 'mid'
        ELSE 'small'
    END                                    AS county_size_group,
    b.county_from_city,
    b.first_order_date,
    b.last_order_date,
    b.opening_month,
    b.last_order_month,
    b.months_with_orders,
    CASE WHEN b.opening_month < m.new_store_cutoff_month
         THEN 'present_at_start' ELSE 'new' END AS cohort,
    year(b.opening_month)                  AS opening_year,
    r.store_no IS NOT NULL                 AS opened_at_reused_address,
    -- still ordering in the last three complete months of the data
    b.last_order_month >= m.data_last_complete_month - INTERVAL 2 MONTH AS is_active,
    -- months from opening to the last month it could have been observed
    least(datediff('month', b.opening_month, m.data_last_complete_month) + 1,
          datediff('month', b.opening_month, b.last_order_month) + 1)   AS months_open_observed
FROM base b
CROSS JOIN mart_params m
LEFT JOIN seed_county_population p ON p.county_fips = b.county_fips
LEFT JOIN reused r ON r.store_no = b.store_no
ORDER BY b.store_no;
