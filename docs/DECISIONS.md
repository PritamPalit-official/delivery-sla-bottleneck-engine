# Architectural Decisions & Fan-Out Audit Notes

1. **Pre-Aggregated Fan-Out Prevention:** Because `order_items` (~1.3 items/order) and `order_payments` (~1.2 payments/order) both sit at finer grains than `order_id`, joining them directly creates a Cartesian product (`items x payments`) inflating GMV and payment sums. `sql/01_clean_grain_mart.sql` aggregates `items_agg`, `payments_agg`, and `reviews_agg` independently before joining onto `olist_orders`.
2. **Geolocation Deduplication (`dim_geo_clean`):** Raw Olist geolocation tables contain multiple lat/lng records per `zip_code_prefix`. Collapsing via `AVG(geolocation_lat), AVG(geolocation_lng)` enforces a strict `zip_code_prefix` PK.
3. **Data Source Support:** `slakit/simulate.py` automatically loads all 8 official Kaggle Olist CSVs from `data/raw/` when present, and falls back cleanly to a 25,000-order schema-identical simulation offline so CI tests and Power BI CSV exports run reproducibly.
