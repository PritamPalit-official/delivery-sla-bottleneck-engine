-- Stage 1: Fan-Out-Safe Pre-Aggregation, Geolocation Deduplication & Clean Grain Star Schema (DuckDB SQL)

-- 1. Deduplicated Geolocation Dimension (fixes raw multi-row zip_code_prefix fan-out)
CREATE OR REPLACE TABLE dim_geo_clean AS
SELECT
    geolocation_zip_code_prefix AS zip_code_prefix,
    ROUND(AVG(geolocation_lat), 6) AS lat,
    ROUND(AVG(geolocation_lng), 6) AS lng,
    ANY_VALUE(geolocation_city) AS city,
    ANY_VALUE(geolocation_state) AS state,
    COUNT(*) AS raw_zip_rows_collapsed
FROM raw_olist_geolocation
GROUP BY geolocation_zip_code_prefix;


-- 2. Fact Orders SLA at strict order_id grain (no item/payment fan-out)
CREATE OR REPLACE TABLE fact_orders_sla AS
WITH items_agg AS (
    SELECT
        order_id,
        MIN(seller_id) AS primary_seller_id,
        COUNT(order_item_id) AS item_count,
        ROUND(SUM(price), 2) AS order_gmv,
        ROUND(SUM(freight_value), 2) AS freight_value
    FROM raw_olist_order_items
    GROUP BY order_id
),
payments_agg AS (
    SELECT
        order_id,
        COUNT(*) AS payment_rows,
        ROUND(SUM(payment_value), 2) AS total_payment_value
    FROM raw_olist_order_payments
    GROUP BY order_id
),
reviews_agg AS (
    SELECT
        order_id,
        ROUND(AVG(review_score), 2) AS review_score
    FROM raw_olist_order_reviews
    GROUP BY order_id
),
customer_orders_seq AS (
    SELECT
        o.order_id,
        c.customer_unique_id,
        c.customer_state,
        c.customer_zip_code_prefix,
        o.order_status,
        CAST(o.order_purchase_timestamp AS TIMESTAMP) AS order_purchase_ts,
        CAST(o.order_approved_at AS TIMESTAMP) AS order_approved_ts,
        CAST(o.order_delivered_carrier_date AS TIMESTAMP) AS carrier_handover_ts,
        CAST(o.order_delivered_customer_date AS TIMESTAMP) AS delivered_customer_ts,
        CAST(o.order_estimated_delivery_date AS TIMESTAMP) AS estimated_delivery_ts,
        LEAD(CAST(o.order_purchase_timestamp AS TIMESTAMP)) OVER (
            PARTITION BY c.customer_unique_id
            ORDER BY CAST(o.order_purchase_timestamp AS TIMESTAMP)
        ) AS next_order_ts
    FROM raw_olist_orders o
    JOIN raw_olist_customers c ON o.customer_id = c.customer_id
)
SELECT
    co.order_id,
    co.customer_unique_id,
    i.primary_seller_id,
    s.seller_state,
    co.customer_state,
    co.order_status,
    co.order_purchase_ts,
    i.item_count,
    i.order_gmv,
    i.freight_value,
    COALESCE(p.total_payment_value, 0.0) AS total_payment_value,
    r.review_score,
    ROUND(DATE_DIFF('minute', co.order_purchase_ts, co.order_approved_ts) / 60.0, 2) AS approval_lag_hrs,
    ROUND(DATE_DIFF('minute', co.order_approved_ts, co.carrier_handover_ts) / 60.0, 2) AS seller_handover_hrs,
    ROUND(DATE_DIFF('hour', co.carrier_handover_ts, co.delivered_customer_ts) / 24.0, 2) AS carrier_transit_days,
    ROUND(DATE_DIFF('hour', co.estimated_delivery_ts, co.delivered_customer_ts) / 24.0, 2) AS delay_vs_promised_days,
    CASE
        WHEN co.delivered_customer_ts <= co.estimated_delivery_ts THEN 'Early/On-Time'
        WHEN DATE_DIFF('hour', co.estimated_delivery_ts, co.delivered_customer_ts) / 24.0 <= 2.0 THEN '1-2 Days Late'
        WHEN DATE_DIFF('hour', co.estimated_delivery_ts, co.delivered_customer_ts) / 24.0 <= 5.0 THEN '3-5 Days Late'
        ELSE '>5 Days Late'
    END AS sla_status,
    CASE
        WHEN co.next_order_ts IS NOT NULL
         AND DATE_DIFF('day', co.order_purchase_ts, co.next_order_ts) BETWEEN 0 AND 90 THEN 1
        ELSE 0
    END AS repeat_order_90d
FROM customer_orders_seq co
INNER JOIN items_agg i ON co.order_id = i.order_id
LEFT JOIN payments_agg p ON co.order_id = p.order_id
LEFT JOIN reviews_agg r ON co.order_id = r.order_id
LEFT JOIN raw_olist_sellers s ON i.primary_seller_id = s.seller_id
WHERE co.order_status = 'delivered'
  AND co.delivered_customer_ts IS NOT NULL
  AND co.order_approved_ts IS NOT NULL
  AND co.carrier_handover_ts IS NOT NULL;


-- 3. Seller Dimension with P90 Handover Benchmark
CREATE OR REPLACE TABLE dim_sellers AS
SELECT
    s.seller_id,
    s.seller_city,
    s.seller_state,
    COUNT(f.order_id) AS total_orders,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY f.seller_handover_hrs), 2) AS p90_handover_hrs,
    ROUND(100.0 * AVG(CASE WHEN f.sla_status = 'Early/On-Time' THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(f.review_score), 2) AS avg_review_score
FROM raw_olist_sellers s
JOIN fact_orders_sla f ON s.seller_id = f.primary_seller_id
GROUP BY s.seller_id, s.seller_city, s.seller_state;
