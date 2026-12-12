"""Interactive Streamlit Delivery SLA & Bottleneck Operations Scorecard."""

from __future__ import annotations

import json
from pathlib import Path
import pandas as pd
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT = BASE_DIR / "assets" / "readout_snapshot.json"

st.set_page_config(
    page_title="Delivery SLA & Bottleneck Engine",
    page_icon="🚚",
    layout="wide",
)


@st.cache_data
def load_snapshot() -> dict:
    return json.loads(SNAPSHOT.read_text(encoding="utf-8"))


data = load_snapshot()
audit = data["fanout_audit"]
elast_df = pd.DataFrame(data["rating_repeat_elasticity"])

st.title("Multi-Channel Delivery SLA & Bottleneck Engine")
st.caption(
    "Fan-Out-Safe DuckDB Star Schema (8 Olist tables pre-aggregated to order_id grain) · "
    "Stage-by-Stage P90 Bottlenecks & SLA Rating/Repeat Elasticity."
)

k1, k2, k3, k4 = st.columns(4)
k1.metric("Delivered Orders (Clean Grain)", f"{audit['clean_orders']:,}", f"Naive join would inflate to {audit['naive_cartesian_rows']:,} rows")
k2.metric("Prevented GMV Fan-Out", f"+{audit['gmv_fanout_inflation_pct']}%", "Pre-aggregated order_id grain")
k3.metric("On-Time Avg Rating", f"{elast_df.iloc[0]['avg_review_score']:.2f} ★", f"vs {elast_df.iloc[-1]['avg_review_score']:.2f} ★ when >5d late")
k4.metric("On-Time 90d Repeat Rate", f"{elast_df.iloc[0]['repeat_90d_pct']:.1f}%", f"vs {elast_df.iloc[-1]['repeat_90d_pct']:.1f}% when >5d late")

tab_stage, tab_elast, tab_corr, tab_seller = st.tabs(
    [
        "1. Stage P50/P90 Bottlenecks",
        "2. Rating & Repeat Elasticity",
        "3. Interstate Corridor Delays",
        "4. Bottom-10% Seller Penalty Queue",
    ]
)

with tab_stage:
    st.subheader("Stage-by-Stage Lead Time Decomposition")
    p90_df = pd.DataFrame(data["stage_p90_bottlenecks"])
    st.dataframe(p90_df, use_container_width=True)
    st.bar_chart(p90_df.set_index("stage")[["p50_value", "p90_value"]])

with tab_elast:
    st.subheader("Customer Review Score & 90-Day Repeat Rate Across Delay Buckets")
    st.dataframe(elast_df, use_container_width=True)
    st.bar_chart(elast_df.set_index("sla_status")[["avg_review_score", "repeat_90d_pct"]])

with tab_corr:
    st.subheader("Top Congested Interstate Delivery Corridors")
    corr_df = pd.DataFrame(data["top_corridors"])
    st.dataframe(corr_df, use_container_width=True)

with tab_seller:
    st.subheader("Bottom-10% Seller SLA Breakers (Highest P90 Handover Lag)")
    sel_df = pd.DataFrame(data["bottom_10_sellers"])
    st.dataframe(sel_df, use_container_width=True)
