# Power BI 3-Page Operations Scorecard Spec

Load the 3 exported clean-grain CSVs from `data/export/` (`fact_orders_sla.csv`, `dim_sellers.csv`, `dim_geo_clean.csv`) with strict `1:Many` single-direction relationships (`dim_sellers[seller_id] -> fact_orders_sla[primary_seller_id]`).

---

## Core DAX Measures

```dax
Total Orders = DISTINCTCOUNT ( fact_orders_sla[order_id] )
Realized GMV = SUM ( fact_orders_sla[order_gmv] )
On-Time Delivery % = DIVIDE ( CALCULATE ( [Total Orders], fact_orders_sla[sla_status] = "Early/On-Time" ), [Total Orders] )
P90 Approval Lag (hrs) = PERCENTILEX.INC ( fact_orders_sla, fact_orders_sla[approval_lag_hrs], 0.90 )
P90 Seller Handover (hrs) = PERCENTILEX.INC ( fact_orders_sla, fact_orders_sla[seller_handover_hrs], 0.90 )
P90 Carrier Transit (days) = PERCENTILEX.INC ( fact_orders_sla, fact_orders_sla[carrier_transit_days], 0.90 )
Avg Review Score = AVERAGE ( fact_orders_sla[review_score] )
90d Repeat Rate % = DIVIDE ( SUM ( fact_orders_sla[repeat_order_90d] ), [Total Orders] )
```

---

## 3-Page Report Blueprint

1. **Page 1 — Stage-by-Stage P90 Bottlenecks:** KPI cards (`[Total Orders]`, `[On-Time Delivery %]`, `[Realized GMV]`) + Clustered Bar comparing P50 vs. P90 across Approval, Handover, and Carrier Transit + SLA Delay Bucket slicer.
2. **Page 2 — Interstate Corridor Delays & Elasticity:** Matrix (`seller_state` Rows × `customer_state` Columns colored by `late_rate_pct`) + Dual bar charts showing `[Avg Review Score]` & `[90d Repeat Rate %]` drop across `Early/On-Time`, `1-2 Days Late`, `3-5 Days Late`, and `>5 Days Late`.
3. **Page 3 — Seller SLA Penalty & Intervention Scorecard:** Ranked Seller table filtered to `total_orders >= 10` sorted descending by `[P90 Seller Handover (hrs)]` flagging the bottom `10%` SLA-breaching sellers for dispatch SLA enforcement.
