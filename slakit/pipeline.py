"""Run Delivery SLA & Bottleneck Engine, export Power BI CSVs, charts & snapshot JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from slakit.config import N_CUSTOMERS, N_ORDERS, N_SELLERS, SEED
from slakit.engine import build_sla_warehouse
from slakit.simulate import load_or_generate_olist_tables

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
EXPORT_DIR = BASE_DIR / "data" / "export"
IMG_DIR = BASE_DIR / "images"
ASSETS_DIR = BASE_DIR / "assets"


def save_sla_charts(
    p90_df: pd.DataFrame,
    elast_df: pd.DataFrame,
    corr_df: pd.DataFrame,
    sellers_df: pd.DataFrame,
) -> None:
    """Generate 3 operational SLA charts in images/."""
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", palette="deep")

    # 1. Stage-by-Stage P50 vs P90 Bottlenecks
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    p_long = p90_df.melt(id_vars="stage", value_vars=["p50_value", "p90_value"], var_name="Percentile", value_name="Hours")
    sns.barplot(data=p_long, x="stage", y="Hours", hue="Percentile", ax=ax, palette=["#2563eb", "#dc2626"])
    ax.set_title("Fulfillment Lead-Time Decomposition: P50 vs. P90 (Hours)", fontweight="bold")
    ax.set_xlabel("Operational Stage")
    ax.set_ylabel("Duration (Hours)")
    for c in ax.containers:
        ax.bar_label(c, fmt="%.1f h", fontsize=8.5)
    ax.set_ylim(0, p_long["Hours"].max() * 1.15)
    plt.tight_layout()
    fig.savefig(IMG_DIR / "stage_p90_bottlenecks.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 2. Rating & 90-Day Repeat Elasticity by Delay Bucket
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    sns.barplot(data=elast_df, x="sla_status", y="avg_review_score", ax=axes[0], color="#2563eb")
    axes[0].set_title("Customer Review Score Elasticity by SLA Delay Bucket", fontweight="bold")
    axes[0].set_ylabel("Mean Review Score (1-5)")
    axes[0].set_ylim(0, 5.4)
    for c in axes[0].containers:
        axes[0].bar_label(c, fmt="%.2f", fontsize=9)

    sns.barplot(data=elast_df, x="sla_status", y="repeat_90d_pct", ax=axes[1], color="#16a34a")
    axes[1].set_title("90-Day Repeat Purchase Rate (%) by SLA Delay Bucket", fontweight="bold")
    axes[1].set_ylabel("90-Day Repeat Rate (%)")
    axes[1].set_ylim(0, elast_df["repeat_90d_pct"].max() * 1.2)
    for c in axes[1].containers:
        axes[1].bar_label(c, fmt="%.1f%%", fontsize=9)
    plt.tight_layout()
    fig.savefig(IMG_DIR / "sla_rating_repeat_elasticity.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # 3. Top Late Interstate Corridors & Bottom-10% Seller Breakers
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.0))
    top_corr = corr_df.head(10).sort_values("late_rate_pct", ascending=True)
    axes[0].barh(top_corr["corridor"], top_corr["late_rate_pct"], color="#ea580c")
    axes[0].set_title("Top 10 Congested Interstate Corridors (% Late)", fontweight="bold")
    axes[0].set_xlabel("Late Delivery Rate (%)")
    for i, v in enumerate(top_corr["late_rate_pct"].values):
        axes[0].text(v + 0.5, i, f"{v:.1f}%", va="center", fontsize=8.5)
    axes[0].set_xlim(0, top_corr["late_rate_pct"].max() * 1.18)

    sns.boxplot(data=sellers_df, x="sla_tier", y="p90_handover_hrs", hue="sla_tier", legend=False, ax=axes[1], palette={"BOTTOM_10_PCT_SLA": "#dc2626", "STANDARD": "#2563eb"})
    axes[1].set_title("Seller P90 Handover Hours: Bottom-10% Breakers vs. Standard", fontweight="bold")
    axes[1].set_ylabel("P90 Seller Handover (Hours)")
    axes[1].set_xlabel("Seller Intervention Tier")
    plt.tight_layout()
    fig.savefig(IMG_DIR / "corridor_and_seller_sla.png", dpi=150, bbox_inches="tight")
    plt.close(fig)


def run_pipeline(
    n_orders: int = N_ORDERS,
    n_sellers: int = N_SELLERS,
    n_customers: int = N_CUSTOMERS,
    seed: int = SEED,
) -> Dict[str, object]:
    """Execute full fan-out-safe DuckDB warehouse, export Power BI CSVs & charts."""
    tables = load_or_generate_olist_tables(
        raw_dir=RAW_DIR, n_orders=n_orders, n_sellers=n_sellers, n_customers=n_customers, seed=seed
    )
    con = build_sla_warehouse(tables)

    audit = con.execute("SELECT * FROM v_grain_fanout_audit").df().iloc[0].to_dict()
    p90_df = con.execute("SELECT * FROM v_stage_p90_bottlenecks").df()
    elast_df = con.execute("SELECT * FROM v_sla_rating_repeat_elasticity").df()
    corr_df = con.execute("SELECT * FROM v_corridor_delays").df()
    sellers_df = con.execute("SELECT * FROM v_seller_sla_penalty").df()

    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    con.execute("SELECT * FROM fact_orders_sla").df().to_csv(EXPORT_DIR / "fact_orders_sla.csv", index=False)
    con.execute("SELECT * FROM dim_sellers").df().to_csv(EXPORT_DIR / "dim_sellers.csv", index=False)
    con.execute("SELECT * FROM dim_geo_clean").df().to_csv(EXPORT_DIR / "dim_geo_clean.csv", index=False)

    save_sla_charts(p90_df, elast_df, corr_df, sellers_df)

    summary = {
        "fanout_audit": {k: float(v) if "gmv" in k or "payment" in k or "pct" in k else int(v) for k, v in audit.items()},
        "stage_p90_bottlenecks": p90_df.to_dict(orient="records"),
        "rating_repeat_elasticity": elast_df.to_dict(orient="records"),
        "top_corridors": corr_df.head(20).to_dict(orient="records"),
        "bottom_10_sellers": sellers_df[sellers_df["sla_tier"] == "BOTTOM_10_PCT_SLA"].head(50).to_dict(orient="records"),
    }

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "readout_snapshot.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    con.close()

    print(
        f"Clean orders: {summary['fanout_audit']['clean_orders']:,} vs Naive join rows: {summary['fanout_audit']['naive_cartesian_rows']:,} "
        f"(avoided +{summary['fanout_audit']['gmv_fanout_inflation_pct']}% GMV fan-out!)"
    )
    return summary


if __name__ == "__main__":
    run_pipeline()
