-- =========================================================================
-- Zippto Night Owl — M3 Business Questions (Q1–Q12)
-- Dialect: ANSI SQL (compatible with MySQL 8.0+, PostgreSQL, DuckDB)
-- Tables:
--   orders_unit_economics  <- data/processed/orders_unit_economics.csv
--   store_night_calendar   <- data/processed/store_night_calendar.csv
--   stores                 <- data/raw/stores.csv
--   experiment_assignment  <- data/raw/experiment_assignment.csv
--   orders_raw             <- data/raw/orders.csv
-- =========================================================================

-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT COUNT(*) AS delivered_orders
FROM orders_unit_economics;

-- Q2: Net GMV by city since launch (ranked)
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(refund_gmv), 2) AS refund_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: Night order share since launch (%)
SELECT
    SUM(CASE WHEN is_night = TRUE THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_post_launch_orders,
    ROUND(
        100.0 * SUM(CASE WHEN is_night = TRUE THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS night_order_share_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE;

-- Q4: Average order value (GMV) — night vs. day since launch
SELECT
    CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END AS period_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS avg_gmv_aov
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END;

-- Q5: On-time % (delivered <= promised) — night vs. day since launch
SELECT
    CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END AS period_band,
    COUNT(*) AS orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time = TRUE THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END;

-- Q6: CM per order since launch — night vs. day (incl. zero-order store-nights)
WITH fixed_totals AS (
    SELECT
        COUNT(*) AS total_store_nights,
        SUM(CASE WHEN night_orders = 0 THEN 1 ELSE 0 END) AS zero_order_nights,
        SUM(fixed_cost) AS total_night_fixed_cost
    FROM store_night_calendar
),
order_totals AS (
    SELECT
        CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END AS period_band,
        COUNT(*) AS orders,
        SUM(cm_before_fixed) AS total_cm_before_fixed
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE
    GROUP BY CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END
)
SELECT
    o.period_band,
    o.orders,
    ROUND(o.total_cm_before_fixed / o.orders, 2) AS cm_before_fixed_per_order,
    ROUND(
        CASE WHEN o.period_band = 'Night (00-03)'
             THEN f.total_night_fixed_cost / o.orders
             ELSE 0.0
        END,
        2
    ) AS fixed_alloc_per_order,
    ROUND(
        CASE WHEN o.period_band = 'Night (00-03)'
             THEN (o.total_cm_before_fixed - f.total_night_fixed_cost) / o.orders
             ELSE o.total_cm_before_fixed / o.orders
        END,
        2
    ) AS cm_per_order
FROM order_totals o
CROSS JOIN fixed_totals f;

-- Q7: City with most negative contribution margin per night order
WITH city_fixed AS (
    SELECT
        s.city,
        COUNT(*) AS store_nights,
        SUM(c.fixed_cost) AS city_fixed_cost
    FROM store_night_calendar c
    INNER JOIN stores s ON c.store_id = s.store_id
    GROUP BY s.city
),
city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(cm_before_fixed) AS cm_before_fixed_total
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE AND is_night = TRUE
    GROUP BY city
)
SELECT
    co.city,
    co.night_orders,
    ROUND(co.cm_before_fixed_total / co.night_orders, 2) AS cm_before_fixed_per_order,
    ROUND(cf.city_fixed_cost / co.night_orders, 2) AS fixed_alloc_per_order,
    ROUND((co.cm_before_fixed_total - cf.city_fixed_cost) / co.night_orders, 2) AS cm_per_order,
    ROUND(co.cm_before_fixed_total - cf.city_fixed_cost, 2) AS total_night_cm,
    ROUND(1.0 * co.night_orders / cf.store_nights, 2) AS orders_per_store_night
FROM city_orders co
INNER JOIN city_fixed cf ON co.city = cf.city
ORDER BY cm_per_order ASC;

-- Q8: Night repeat rate (customers with >= 2 night orders / customers with >= 1)
WITH night_customers AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS active_night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * AVG(CASE WHEN night_orders >= 2 THEN 1.0 ELSE 0.0 END), 2) AS night_repeat_rate_pct,
    ROUND(AVG(1.0 * night_orders), 2) AS avg_night_orders_per_active_customer
FROM night_customers;

-- Q9: Refund rate (|refund_gmv| as % of GMV) — night vs. day since launch
SELECT
    CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END AS period_band,
    ROUND(100.0 * ABS(SUM(refund_gmv)) / NULLIF(SUM(gmv), 0), 2) AS refund_gmv_pct,
    ROUND(100.0 * AVG(CASE WHEN refund_gmv < 0 THEN 1.0 ELSE 0.0 END), 2) AS refund_order_pct
FROM orders_unit_economics
WHERE is_post_launch = TRUE
GROUP BY CASE WHEN is_night = TRUE THEN 'Night (00-03)' ELSE 'Day (06-23)' END;

-- Q10: Duplicate order_id rows removed (post-standardization total = 3,702)
SELECT
    COUNT(*) AS raw_rows,
    COUNT(DISTINCT TRIM(order_id)) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT TRIM(order_id)) AS duplicate_order_id_rows
FROM orders_raw;

-- Q11: Raw rows stamped in UTC (legacy_pos, ending in Z / +00:00 / +0000)
SELECT COUNT(*) AS raw_utc_rows
FROM orders_raw
WHERE RIGHT(TRIM(created_at), 1) = 'Z'
   OR RIGHT(TRIM(created_at), 6) = '+00:00'
   OR RIGHT(TRIM(created_at), 5) = '+0000';

-- Q12: Experiment — night orders per assigned user & % lift (preserves 0-order users)
WITH user_night_orders AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_unit_economics
    WHERE is_post_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
),
group_stats AS (
    SELECT
        TRIM(ea.experiment_group) AS experiment_group,
        COUNT(*) AS assigned_users,
        SUM(COALESCE(u.night_orders, 0)) AS total_night_orders,
        1.0 * SUM(COALESCE(u.night_orders, 0)) / COUNT(*) AS night_orders_per_user
    FROM experiment_assignment ea
    LEFT JOIN user_night_orders u
        ON TRIM(ea.customer_id) = u.customer_id
    GROUP BY TRIM(ea.experiment_group)
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (
            night_orders_per_user
            / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ()
            - 1.0
        ),
        2
    ) AS rel_lift_pct_vs_control
FROM group_stats
ORDER BY experiment_group;