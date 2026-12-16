# Multi-Channel Quick-Commerce Delivery SLA & Bottleneck Engine

[![CI](https://github.com/PritamPalit-official/delivery-sla-bottleneck-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/PritamPalit-official/delivery-sla-bottleneck-engine/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-blue)
![DuckDB](https://img.shields.io/badge/SQL-DuckDB%202.0-yellow)
![Power BI](https://img.shields.io/badge/BI-Power%20BI%20Desktop-F2C811)
![Streamlit](https://img.shields.io/badge/App-Streamlit-FF4B4B)

**Live Streamlit App:** [https://pritampalit-official-delivery-sla-bottleneck-engine-app-qdguko.streamlit.app/](https://pritampalit-official-delivery-sla-bottleneck-engine-app-qdguko.streamlit.app/)

An end-to-end SQL warehouse and operations analytics engine modeled on the 8-table **Olist Brazilian E-Commerce** relational schema (`orders`, `order_items`, `order_payments`, `order_reviews`, `customers`, `sellers`, `products`, `geolocation`). The pipeline eliminates multi-table Cartesian fan-out traps via pre-aggregation, decomposes order fulfillment into three operational SLA stages, and quantifies the causal impact of late deliveries on customer review scores and 90-day repeat purchase retention.

> **Dataset Provenance & Reproducibility:** The engine automatically ingests all 8 official Kaggle Olist CSV files when placed in `data/raw/`. Because the full 8-table raw CSV bundle (`99,441` orders) is not tracked in git, the default build deterministically generates a schema-identical **25,000-order offline dataset (`seed=42`)** so every SQL mart, pytest assertion, chart, and dashboard runs end-to-end out of the box.

---

## 1. Solving the Multi-Table SQL Fan-Out Trap

Joining `olist_orders` directly to `olist_order_items` and `olist_order_payments` causes an immediate many-to-many explosion whenever an order contains multiple items and split payments (e.g., voucher + credit card).

This engine enforces strict **`order_id` grain integrity** inside [`sql/01_clean_grain_mart.sql`](sql/01_clean_grain_mart.sql) by pre-aggregating child tables (`items_agg`, `payments_agg`, `reviews_agg`) before joining and deduplicating `geolocation` into `dim_geo_clean` by zip code prefix:

| Metric | Naive Multi-Table Join | Pre-Aggregated `fact_orders_sla` | Distortion Prevented |
| --- | --- | --- | --- |
| **Delivered Order Rows** | `38,150` rows | **`25,000` rows** | `13,150` duplicate fan-out rows eliminated |
| **Gross Merchandise Value (GMV)** | `3,470,191.42` | **`2,952,603.53`** | **`+17.53%` GMV overstatement avoided** |
| **Recorded Payment Total** | `6,069,735.59` | **`3,925,063.49`** | **`+54.64%` payment double-counting avoided** |

---

## 2. Stage-by-Stage Lead-Time & P90 Bottlenecks

Total fulfillment duration (`created_at` → `delivered_customer_date`) is decomposed inside [`sql/02_sla_bottleneck_queries.sql`](sql/02_sla_bottleneck_queries.sql) into three measurable accountability stages:

| Operational Stage | Median (P50) | Tail (P90) | Mean Duration | Primary Owner |
| --- | --- | --- | --- | --- |
| **1. Payment Approval** (`approval_lag_hrs`) | `2.20 hrs` | `7.43 hrs` | `3.20 hrs` | Payment Gateway / Fraud |
| **2. Seller Handover** (`seller_handover_hrs`) | `20.05 hrs` | `60.88 hrs` | `28.74 hrs` | Marketplace Sellers |
| **3. Carrier Transit** (`carrier_transit_days`) | `137.04 hrs` (`5.71 d`) | `334.08 hrs` (`13.92 d`) | `171.61 hrs` (`7.15 d`) | Linehaul & Last-Mile Carriers |

![Fulfillment Lead-Time Decomposition P50 vs P90](images/stage_p90_bottlenecks.png)

---

## 3. SLA Breach Impact on Review Scores & 90-Day Repeat Retention

Grouping delivered orders into SLA delay buckets (`v_sla_rating_repeat_elasticity`) proves a steep deterioration in both customer sentiment and 90-day repurchase elasticity once deliveries cross the 2-day late threshold:

| SLA Bucket | Orders | Share | Avg Review Score | 90-Day Repeat Rate | Avg Seller Handover | Avg Carrier Transit |
| --- | --- | --- | --- | --- | --- | --- |
| **Early / On-Time** | `15,716` | `62.86%` | **`4.345 / 5.0`** | **`11.12%`** | `22.70 hrs` | `4.44 days` |
| **1–2 Days Late** | `3,692` | `14.77%` | `3.371 / 5.0` | `7.53%` | `35.24 hrs` | `7.95 days` |
| **3–5 Days Late** | `2,940` | `11.76%` | `2.347 / 5.0` | `3.64%` | `40.03 hrs` | `10.75 days` |
| **>5 Days Late** | `2,652` | `10.61%` | **`1.761 / 5.0`** | **`1.40%`** | `42.99 hrs` | `18.11 days` |

![SLA Delay Elasticity vs Review Score and 90-Day Repeat Rate](images/sla_rating_repeat_elasticity.png)

---

## 4. Corridor Congestion & Seller SLA Enforcement

* **High-Risk Interstate Corridors:** Southern/Southeastern dispatch lanes into northern states (`PA`, `AM`) suffer extreme linehaul congestion—led by `RS -> PA` (`60.0%` late rate, `26.23` P90 transit days, `2.81` avg review across `90` orders), `RJ -> AM` (`59.0%` late, `28.48` P90 transit days), `PR -> PA` (`58.44%` late, `243` orders), and high-volume `SP -> PA` (`56.74%` late across `742` orders).
* **Bottom-10% Seller Handover Breachers (`BOTTOM_10_PCT_SLA`):** `dim_sellers` isolates systemic dispatch offenders whose P90 handover lag reaches `127–180 hrs` (vs. ~`40 hrs` median P90 across standard sellers)—for example `SEL-1150` (`SP / Hub_10`: `179.82 hrs` P90 handover, `29.27%` on-time) and `SEL-1024` (`SP / Hub_24`: `169.62 hrs` P90 handover, `34.0%` on-time).

![Top 10 Congested Corridors and Seller P90 Handover Tiers](images/corridor_and_seller_sla.png)

---

## 5. Architecture & Repository Structure

```text
delivery-sla-bottleneck-engine/
├── .github/workflows/ci.yml          # GitHub Actions CI running pytest
├── assets/
│   └── readout_snapshot.json         # Deterministic verified readout summary
├── data/
│   ├── raw/                          # Optional drop-in folder for Kaggle Olist CSVs
│   └── export/                       # Clean mart CSVs exported for Power BI
├── docs/
│   └── DECISIONS.md                  # Architecture & SLA modeling trade-offs
├── images/                           # Auto-generated matplotlib/seaborn PNGs
├── powerbi/
│   └── delivery_sla_powerbi_spec.md  # 3-page Power BI Scorecard DAX & layout spec
├── slakit/
│   ├── config.py                     # Paths, schema config, simulation seed
│   ├── simulate.py                   # Real Kaggle loader + 25k-order offline fallback
│   ├── engine.py                     # DuckDB SQL mart execution & fan-out checks
│   └── pipeline.py                   # CLI orchestrator exporting marts, JSON & charts
├── sql/
│   ├── 01_clean_grain_mart.sql       # dim_geo_clean, fact_orders_sla, dim_sellers
│   └── 02_sla_bottleneck_queries.sql # Audit, P90 stage, elasticity & corridor views
├── tests/
│   └── test_sla_engine.py            # Grain integrity, geo dedup & 90d repeat unit tests
├── app.py                            # Interactive Streamlit SLA & Bottleneck Explorer
├── pytest.ini
└── requirements.txt
```

---

## 6. Quickstart (Python, DuckDB, Streamlit & Power BI)

### 1) Install Dependencies & Run Pipeline
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate | macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

# Execute DuckDB SQL marts, regenerate charts, and export CSVs to data/export/
python -m slakit.pipeline
```

*(Optional)* To run against the full public **Kaggle Brazilian E-Commerce (Olist)** dataset instead of the 25,000-order offline fallback, place the 8 `olist_*.csv` files inside `data/raw/` and re-run `python -m slakit.pipeline`.

### 2) Run Automated Grain & Elasticity Tests
```bash
pytest -q
```

### 3) Launch Interactive Streamlit Explorer
```bash
streamlit run app.py
```

### 4) Build the 3-Page Power BI Operations Scorecard
Import the exported warehouse tables (`data/export/fact_orders_sla.csv`, `data/export/dim_sellers.csv`, and `data/export/dim_geo_clean.csv`) into Power BI Desktop and follow [`powerbi/delivery_sla_powerbi_spec.md`](powerbi/delivery_sla_powerbi_spec.md) to configure the star schema relationships, DAX measures, and three report pages (Stage P90 Bottlenecks, Corridor Delays, and Seller SLA Penalty Matrix).
