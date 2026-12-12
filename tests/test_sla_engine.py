"""Unit tests proving fan-out prevention, geo zip deduplication & SLA stage elasticity."""

import pandas as pd

from slakit.engine import build_sla_warehouse


def test_pre_aggregation_prevents_cartesian_fanout_and_dedups_geo():
    # Single delivered order with 3 items, 2 payments, 2 reviews, and 3 geo rows for 1 zip
    tables = {
        "raw_olist_orders": pd.DataFrame(
            [
                {
                    "order_id": "O1",
                    "customer_id": "C1",
                    "order_status": "delivered",
                    "order_purchase_timestamp": "2024-01-01 10:00:00",
                    "order_approved_at": "2024-01-01 12:00:00",         # +2 hrs
                    "order_delivered_carrier_date": "2024-01-02 12:00:00",  # +24 hrs handover
                    "order_delivered_customer_date": "2024-01-05 12:00:00", # +3 days transit (late vs Jan 04)
                    "order_estimated_delivery_date": "2024-01-04 12:00:00", # 1.0 day late
                }
            ]
        ),
        "raw_olist_order_items": pd.DataFrame(
            [
                {"order_id": "O1", "order_item_id": 1, "product_id": "P1", "seller_id": "S1", "price": 100.0, "freight_value": 10.0},
                {"order_id": "O1", "order_item_id": 2, "product_id": "P1", "seller_id": "S1", "price": 50.0, "freight_value": 5.0},
                {"order_id": "O1", "order_item_id": 3, "product_id": "P1", "seller_id": "S1", "price": 50.0, "freight_value": 5.0},
            ]
        ),
        "raw_olist_order_payments": pd.DataFrame(
            [
                {"order_id": "O1", "payment_sequential": 1, "payment_type": "credit_card", "payment_value": 120.0},
                {"order_id": "O1", "payment_sequential": 2, "payment_type": "voucher", "payment_value": 100.0},
            ]
        ),
        "raw_olist_order_reviews": pd.DataFrame(
            [
                {"review_id": "R1", "order_id": "O1", "review_score": 4},
                {"review_id": "R2", "order_id": "O1", "review_score": 2},
            ]
        ),
        "raw_olist_customers": pd.DataFrame(
            [{"customer_id": "C1", "customer_unique_id": "CU1", "customer_zip_code_prefix": "10000", "customer_city": "SP", "customer_state": "SP"}]
        ),
        "raw_olist_sellers": pd.DataFrame(
            [{"seller_id": "S1", "seller_zip_code_prefix": "10000", "seller_city": "Hub", "seller_state": "SP"}]
        ),
        "raw_olist_products": pd.DataFrame(
            [{"product_id": "P1", "product_category_name": "electronics", "product_weight_g": 500}]
        ),
        "raw_olist_geolocation": pd.DataFrame(
            [
                {"geolocation_zip_code_prefix": "10000", "geolocation_lat": -23.5, "geolocation_lng": -46.6, "geolocation_city": "SP", "geolocation_state": "SP"},
                {"geolocation_zip_code_prefix": "10000", "geolocation_lat": -23.7, "geolocation_lng": -46.8, "geolocation_city": "SP", "geolocation_state": "SP"},
                {"geolocation_zip_code_prefix": "10000", "geolocation_lat": -23.6, "geolocation_lng": -46.7, "geolocation_city": "SP", "geolocation_state": "SP"},
            ]
        ),
    }

    con = build_sla_warehouse(tables)
    audit = con.execute("SELECT * FROM v_grain_fanout_audit").df().iloc[0]

    # Naive 3-item x 2-payment join produces 6 rows (100% GMV inflation!); fact_orders_sla preserves 1 row
    assert int(audit["naive_cartesian_rows"]) == 6
    assert int(audit["clean_orders"]) == 1
    assert float(audit["clean_gmv"]) == 200.0
    assert float(audit["naive_inflated_gmv"]) == 400.0
    assert float(audit["clean_payment_total"]) == 220.0

    fact = con.execute("SELECT * FROM fact_orders_sla").df().iloc[0]
    assert fact["approval_lag_hrs"] == 2.0
    assert fact["seller_handover_hrs"] == 24.0
    assert fact["carrier_transit_days"] == 3.0
    assert fact["sla_status"] == "1-2 Days Late"
    assert fact["review_score"] == 3.0

    geo = con.execute("SELECT * FROM dim_geo_clean").df()
    assert len(geo) == 1
    assert int(geo.iloc[0]["raw_zip_rows_collapsed"]) == 3
    assert abs(float(geo.iloc[0]["lat"]) - (-23.6)) < 1e-4


def test_repeat_order_90d_flag_triggers_within_90_days():
    tables = {
        "raw_olist_orders": pd.DataFrame(
            [
                {
                    "order_id": "O1", "customer_id": "C1", "order_status": "delivered",
                    "order_purchase_timestamp": "2024-01-01 10:00:00",
                    "order_approved_at": "2024-01-01 11:00:00",
                    "order_delivered_carrier_date": "2024-01-02 11:00:00",
                    "order_delivered_customer_date": "2024-01-04 11:00:00",
                    "order_estimated_delivery_date": "2024-01-06 11:00:00",
                },
                {
                    "order_id": "O2", "customer_id": "C2", "order_status": "delivered",
                    "order_purchase_timestamp": "2024-02-15 10:00:00",  # 45 days later
                    "order_approved_at": "2024-02-15 11:00:00",
                    "order_delivered_carrier_date": "2024-02-16 11:00:00",
                    "order_delivered_customer_date": "2024-02-18 11:00:00",
                    "order_estimated_delivery_date": "2024-02-20 11:00:00",
                },
            ]
        ),
        "raw_olist_order_items": pd.DataFrame(
            [
                {"order_id": "O1", "order_item_id": 1, "product_id": "P1", "seller_id": "S1", "price": 80.0, "freight_value": 10.0},
                {"order_id": "O2", "order_item_id": 1, "product_id": "P1", "seller_id": "S1", "price": 90.0, "freight_value": 10.0},
            ]
        ),
        "raw_olist_order_payments": pd.DataFrame(
            [
                {"order_id": "O1", "payment_sequential": 1, "payment_type": "credit_card", "payment_value": 90.0},
                {"order_id": "O2", "payment_sequential": 1, "payment_type": "credit_card", "payment_value": 100.0},
            ]
        ),
        "raw_olist_order_reviews": pd.DataFrame(
            [{"review_id": "R1", "order_id": "O1", "review_score": 5}, {"review_id": "R2", "order_id": "O2", "review_score": 5}]
        ),
        "raw_olist_customers": pd.DataFrame(
            [
                {"customer_id": "C1", "customer_unique_id": "SAME_CU", "customer_zip_code_prefix": "10000", "customer_city": "SP", "customer_state": "SP"},
                {"customer_id": "C2", "customer_unique_id": "SAME_CU", "customer_zip_code_prefix": "10000", "customer_city": "SP", "customer_state": "SP"},
            ]
        ),
        "raw_olist_sellers": pd.DataFrame(
            [{"seller_id": "S1", "seller_zip_code_prefix": "10000", "seller_city": "Hub", "seller_state": "SP"}]
        ),
        "raw_olist_products": pd.DataFrame(
            [{"product_id": "P1", "product_category_name": "electronics", "product_weight_g": 400}]
        ),
        "raw_olist_geolocation": pd.DataFrame(
            [{"geolocation_zip_code_prefix": "10000", "geolocation_lat": -23.5, "geolocation_lng": -46.6, "geolocation_city": "SP", "geolocation_state": "SP"}]
        ),
    }

    con = build_sla_warehouse(tables)
    rows = con.execute("SELECT order_id, repeat_order_90d FROM fact_orders_sla ORDER BY order_id").df()
    assert rows["repeat_order_90d"].tolist() == [1, 0]
