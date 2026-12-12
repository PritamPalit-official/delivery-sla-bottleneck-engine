"""Load full 8-table Kaggle Olist CSVs from data/raw/ or synthesize schema-identical tables."""

from __future__ import annotations

from pathlib import Path
from typing import Dict
import numpy as np
import pandas as pd

from slakit.config import (
    CATEGORIES,
    CUSTOMER_STATES,
    N_CUSTOMERS,
    N_ORDERS,
    N_SELLERS,
    SEED,
    SELLER_STATES,
)


def load_or_generate_olist_tables(
    raw_dir: Path | None = None,
    n_orders: int = N_ORDERS,
    n_sellers: int = N_SELLERS,
    n_customers: int = N_CUSTOMERS,
    seed: int = SEED,
) -> Dict[str, pd.DataFrame]:
    """Load 8 Olist CSVs from data/raw/ if present; else generate 8 relational tables offline."""
    csv_map = {
        "raw_olist_orders": "olist_orders_dataset.csv",
        "raw_olist_order_items": "olist_order_items_dataset.csv",
        "raw_olist_order_payments": "olist_order_payments_dataset.csv",
        "raw_olist_order_reviews": "olist_order_reviews_dataset.csv",
        "raw_olist_customers": "olist_customers_dataset.csv",
        "raw_olist_sellers": "olist_sellers_dataset.csv",
        "raw_olist_products": "olist_products_dataset.csv",
        "raw_olist_geolocation": "olist_geolocation_dataset.csv",
    }
    if raw_dir is not None and all((Path(raw_dir) / fname).exists() for fname in csv_map.values()):
        return {tbl: pd.read_csv(Path(raw_dir) / fname) for tbl, fname in csv_map.items()}

    rng = np.random.default_rng(seed)

    # 1. Geolocation with realistic duplicate zip_code_prefix rows
    unique_zips = [f"{10000 + i * 7}" for i in range(600)]
    geo_rows = []
    for z in unique_zips:
        st_code = str(rng.choice(CUSTOMER_STATES))
        base_lat = -23.5 + float(rng.uniform(-8, 18))
        base_lng = -46.6 + float(rng.uniform(-14, 10))
        for _ in range(int(rng.integers(2, 5))):
            geo_rows.append(
                {
                    "geolocation_zip_code_prefix": z,
                    "geolocation_lat": round(base_lat + float(rng.normal(0, 0.004)), 6),
                    "geolocation_lng": round(base_lng + float(rng.normal(0, 0.004)), 6),
                    "geolocation_city": f"City_{st_code}",
                    "geolocation_state": st_code,
                }
            )
    geo_df = pd.DataFrame(geo_rows)

    # 2. Sellers (12% chronic slow-handover bottleneck sellers)
    seller_ids = [f"SEL-{1000 + i}" for i in range(n_sellers)]
    slow_seller_flag = rng.random(n_sellers) < 0.12
    sellers_df = pd.DataFrame(
        {
            "seller_id": seller_ids,
            "seller_zip_code_prefix": rng.choice(unique_zips[:250], size=n_sellers),
            "seller_city": [f"Hub_{i % 35}" for i in range(n_sellers)],
            "seller_state": rng.choice(SELLER_STATES, size=n_sellers, p=[0.48, 0.16, 0.12, 0.10, 0.08, 0.06]),
        }
    )

    # 3. Customers (unique_id repeats to model 90-day reorders)
    cust_unique_ids = [f"CU-{100_000 + i}" for i in range(n_customers)]
    cust_rows = []
    cust_states = rng.choice(CUSTOMER_STATES, size=n_orders, p=[0.36, 0.13, 0.12, 0.06, 0.06, 0.06, 0.06, 0.05, 0.05, 0.05])
    for i in range(n_orders):
        # Assign customer_unique_id so ~22% share repeat buyer history
        uid = cust_unique_ids[i % n_customers] if i >= n_customers else cust_unique_ids[i]
        cust_rows.append(
            {
                "customer_id": f"CID-{i + 1}",
                "customer_unique_id": uid,
                "customer_zip_code_prefix": str(rng.choice(unique_zips)),
                "customer_city": f"Dest_{cust_states[i]}",
                "customer_state": str(cust_states[i]),
            }
        )
    customers_df = pd.DataFrame(cust_rows)

    # 4. Products
    n_prod = 800
    products_df = pd.DataFrame(
        {
            "product_id": [f"PROD-{i + 1}" for i in range(n_prod)],
            "product_category_name": rng.choice(CATEGORIES, size=n_prod),
            "product_weight_g": rng.integers(150, 6500, size=n_prod),
        }
    )

    # 5. Orders, multi-item order_items, multi-payment order_payments, and SLA-elastic reviews
    base_start = pd.Timestamp("2023-06-01")
    orders_rows = []
    items_rows = []
    pay_rows = []
    rev_rows = []

    remote_states = {"PA", "AM", "CE", "PE", "BA"}
    seller_state_map = dict(zip(seller_ids, sellers_df["seller_state"]))
    seller_slow_map = dict(zip(seller_ids, slow_seller_flag))

    # Track customer previous order timestamp + delay so late deliveries depress 90-day repeat likelihood
    last_order_by_uid = {}

    for i in range(n_orders):
        oid = f"ORD-{500_001 + i}"
        cid = customers_df.iloc[i]["customer_id"]
        uid = customers_df.iloc[i]["customer_unique_id"]
        c_state = str(cust_states[i])

        if uid in last_order_by_uid:
            prev_ts, prev_delay = last_order_by_uid[uid]
            # Monotonic 90-day repeat elasticity tied to prior delivery delay
            p_repeat90 = 0.78 if prev_delay <= 0 else (0.52 if prev_delay <= 2.0 else (0.24 if prev_delay <= 5.0 else 0.10))
            gap_days = int(rng.integers(12, 82)) if rng.random() < p_repeat90 else int(rng.integers(95, 220))
            purchase_ts = prev_ts + pd.Timedelta(days=gap_days)
        else:
            purchase_ts = base_start + pd.Timedelta(days=int(rng.integers(0, 360)), hours=int(rng.integers(0, 24)))

        approval_hrs = float(np.clip(rng.exponential(3.2), 0.1, 48.0))
        approved_ts = purchase_ts + pd.Timedelta(hours=approval_hrs)

        sel_idx = int(rng.integers(0, n_sellers))
        sid = seller_ids[sel_idx]
        s_state = str(seller_state_map[sid])
        is_slow_seller = bool(seller_slow_map[sid])

        handover_hrs = float(np.clip(rng.gamma(3.8 if is_slow_seller else 2.0, 22.0 if is_slow_seller else 10.5), 1.0, 240.0))
        carrier_ts = approved_ts + pd.Timedelta(hours=handover_hrs)

        # Longer carrier transit to remote Northern/Northeastern states (AM/PA)
        base_transit_days = 14.0 if c_state in ("AM", "PA") else (8.5 if c_state in remote_states else (3.2 if c_state == s_state else 6.0))
        transit_days = float(np.clip(rng.gamma(3.2, base_transit_days / 3.0), 1.0, 38.0))
        delivered_ts = carrier_ts + pd.Timedelta(days=transit_days)

        promised_days = 14.0 if c_state in ("AM", "PA") else (10.0 if c_state in remote_states else (6.0 if c_state == s_state else 8.5))
        estimated_ts = purchase_ts + pd.Timedelta(days=promised_days)

        delay_days = (delivered_ts - estimated_ts).total_seconds() / 86400.0
        is_late = delay_days > 0.0
        last_order_by_uid[uid] = (purchase_ts, delay_days)

        orders_rows.append(
            {
                "order_id": oid,
                "customer_id": cid,
                "order_status": "delivered",
                "order_purchase_timestamp": purchase_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "order_approved_at": approved_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "order_delivered_carrier_date": carrier_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "order_delivered_customer_date": delivered_ts.strftime("%Y-%m-%d %H:%M:%S"),
                "order_estimated_delivery_date": estimated_ts.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

        # Multi-item orders (24% of orders contain 2-3 items)
        n_items = int(rng.choice([1, 2, 3], p=[0.76, 0.18, 0.06]))
        order_total = 0.0
        for item_seq in range(1, n_items + 1):
            price = float(np.round(rng.lognormal(4.3, 0.65), 2))
            freight = float(np.round(rng.uniform(12.0, 48.0), 2))
            order_total += price + freight
            items_rows.append(
                {
                    "order_id": oid,
                    "order_item_id": item_seq,
                    "product_id": str(products_df.iloc[int(rng.integers(0, n_prod))]["product_id"]),
                    "seller_id": sid,
                    "price": price,
                    "freight_value": freight,
                }
            )

        # Multi-payment orders (18% split across 2 payment methods / vouchers)
        n_pay = 2 if rng.random() < 0.18 else 1
        split_val = round(order_total / n_pay, 2)
        for pseq in range(1, n_pay + 1):
            amt = split_val if pseq == 1 else round(order_total - split_val, 2)
            pay_rows.append(
                {
                    "order_id": oid,
                    "payment_sequential": pseq,
                    "payment_type": "credit_card" if pseq == 1 else "voucher",
                    "payment_value": amt,
                }
            )

        # Review score inversely tied to late delay
        if delay_days <= 0:
            probs = [0.03, 0.04, 0.08, 0.25, 0.60]
        elif delay_days <= 2:
            probs = [0.12, 0.14, 0.22, 0.28, 0.24]
        elif delay_days <= 5:
            probs = [0.35, 0.24, 0.20, 0.12, 0.09]
        else:
            probs = [0.62, 0.18, 0.10, 0.06, 0.04]
        score = int(rng.choice([1, 2, 3, 4, 5], p=probs))
        rev_rows.append({"review_id": f"REV-{i + 1}", "order_id": oid, "review_score": score})

    return {
        "raw_olist_orders": pd.DataFrame(orders_rows),
        "raw_olist_order_items": pd.DataFrame(items_rows),
        "raw_olist_order_payments": pd.DataFrame(pay_rows),
        "raw_olist_order_reviews": pd.DataFrame(rev_rows),
        "raw_olist_customers": customers_df,
        "raw_olist_sellers": sellers_df,
        "raw_olist_products": products_df,
        "raw_olist_geolocation": geo_df,
    }
