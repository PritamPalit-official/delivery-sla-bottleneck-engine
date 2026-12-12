-- Stage 2: Fan-Out Verification, Stage P90 Bottlenecks, Rating/Repeat Elasticity & Seller Penalty Scorecard

-- 1. Prove naive raw join inflation vs pre-aggregated order_id grain
CREATE OR REPLACE VIEW v_grain_fanout_audit AS
WITH naive_join AS (
    SELECT
        o.order_id,
        i.price,
        p.payment_value
    FROM raw_olist_orders o
    JOIN raw_olist_order_items i ON o.order_id = i.order_id
    JOIN raw_olist_order_payments p ON o.order_id = p.order_id
    WHERE o.order_status = 'delivered'
),
clean_mart AS (
    SELECT
        COUNT(*) AS clean_orders,
        ROUND(SUM(order_gmv), 2) AS clean_gmv,
        ROUND(SUM(total_payment_value), 2) AS clean_payment_total
    FROM fact_orders_sla
)
SELECT
    (SELECT COUNT(*) FROM raw_olist_orders WHERE order_status = 'delivered') AS raw_delivered_orders,
    (SELECT COUNT(*) FROM naive_join) AS naive_cartesian_rows,
    (SELECT ROUND(SUM(price), 2) FROM naive_join) AS naive_inflated_gmv,
    (SELECT ROUND(SUM(payment_value), 2) FROM naive_join) AS naive_inflated_payments,
    clean_orders,
    clean_gmv,
    clean_payment_total,
    ROUND(100.0 * ((SELECT SUM(price) FROM naive_join) - clean_gmv) / NULLIF(clean_gmv, 0), 2) AS gmv_fanout_inflation_pct
FROM clean_mart;


-- 2. Stage-by-Stage P50 and P90 SLA Bottlenecks
CREATE OR REPLACE VIEW v_stage_p90_bottlenecks AS
SELECT
    '1. Payment Approval (hrs)' AS stage,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY approval_lag_hrs), 2) AS p50_value,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY approval_lag_hrs), 2) AS p90_value,
    ROUND(AVG(approval_lag_hrs), 2) AS mean_value
FROM fact_orders_sla
UNION ALL
SELECT
    '2. Seller Handover (hrs)' AS stage,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY seller_handover_hrs), 2) AS p50_value,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY seller_handover_hrs), 2) AS p90_value,
    ROUND(AVG(seller_handover_hrs), 2) AS mean_value
FROM fact_orders_sla
UNION ALL
SELECT
    '3. Carrier Transit (hrs)' AS stage,
    ROUND(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY carrier_transit_days * 24.0), 2) AS p50_value,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY carrier_transit_days * 24.0), 2) AS p90_value,
    ROUND(AVG(carrier_transit_days * 24.0), 2) AS mean_value
FROM fact_orders_sla;


-- 3. Rating & 90-Day Repeat Purchase Elasticity across SLA Delay Buckets
CREATE OR REPLACE VIEW v_sla_rating_repeat_elasticity AS
SELECT
    sla_status,
    CASE sla_status
        WHEN 'Early/On-Time' THEN 1
        WHEN '1-2 Days Late' THEN 2
        WHEN '3-5 Days Late' THEN 3
        ELSE 4
    END AS bucket_order,
    COUNT(*) AS orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS share_pct,
    ROUND(AVG(review_score), 3) AS avg_review_score,
    ROUND(100.0 * AVG(repeat_order_90d), 2) AS repeat_90d_pct,
    ROUND(AVG(seller_handover_hrs), 2) AS avg_handover_hrs,
    ROUND(AVG(carrier_transit_days), 2) AS avg_transit_days
FROM fact_orders_sla
GROUP BY sla_status
ORDER BY bucket_order;


-- 4. State-to-State Interstate Corridor Bottlenecks
CREATE OR REPLACE VIEW v_corridor_delays AS
SELECT
    seller_state || ' -> ' || customer_state AS corridor,
    seller_state,
    customer_state,
    COUNT(*) AS orders,
    ROUND(PERCENTILE_CONT(0.90) WITHIN GROUP (ORDER BY carrier_transit_days), 2) AS p90_transit_days,
    ROUND(100.0 * AVG(CASE WHEN sla_status <> 'Early/On-Time' THEN 1.0 ELSE 0.0 END), 2) AS late_rate_pct,
    ROUND(AVG(review_score), 2) AS avg_review_score
FROM fact_orders_sla
GROUP BY seller_state, customer_state
HAVING COUNT(*) >= 30
ORDER BY late_rate_pct DESC, orders DESC;


-- 5. Bottom-10% Seller SLA Breakers for Operations Intervention
CREATE OR REPLACE VIEW v_seller_sla_penalty AS
WITH active_sellers AS (
    SELECT
        *,
        NTILE(10) OVER (ORDER BY p90_handover_hrs DESC) AS breach_decile
    FROM dim_sellers
    WHERE total_orders >= 10
)
SELECT
    seller_id,
    seller_city,
    seller_state,
    total_orders,
    p90_handover_hrs,
    on_time_pct,
    avg_review_score,
    CASE WHEN breach_decile = 1 THEN 'BOTTOM_10_PCT_SLA' ELSE 'STANDARD' END AS sla_tier
FROM active_sellers
ORDER BY p90_handover_hrs DESC;
