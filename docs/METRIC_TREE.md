# Governed Metric Tree — Business Decision Intelligence (BDI)

All KPI definitions, grain rules, practical thresholds, and directed cross-department lag edges are stored declaratively in [`config/metric_tree.yaml`](../config/metric_tree.yaml) and loaded by `backend/app/analytics/metrics_registry.py`.

## Accounting Conventions

- **Currency:** All monetary columns and KPIs are denominated strictly in **BHD**.
- **Campaign Return Label:** `booked_new_arr_to_spend` is strictly labeled **Booked New ARR / Spend (non-recognized ROAS)**. It must never be reported as recognized-revenue ROAS.
- **CAC Payback Gross Margin Assumption:** `cac_payback_months = campaign_cac_bhd / (avg_new_mrr_bhd * 0.78)`, explicitly documenting the **`0.78`** gross margin assumption.
- **Cohort Maturity Rule:** `cohort_90d_retention`, `early_30d_churn_rate`, and `early_90d_churn_rate` restrict denominators strictly to subscriptions where `started_at <= data_end - horizon_days`.

## Causal Lifecycle Spine & Lag Edges

```mermaid
flowchart LR
    MD["market_demand_index"] -->|"0-14d"| LG["leads_generated"]
    ICP["avg_icp_score"] -->|"0-14d"| MS["mql_to_sql_rate"]
    MS -->|"7-35d"| AP["attributed_pipeline_bhd"]
    AP -->|"20-90d"| NM["mrr_new_business"]
    FR["median_first_response_hours"] -->|"10-45d"| PW["proposal_to_win_rate"]
    PW -->|"0-30d"| BA["booked_new_arr"]
    CP["competitor_mention_loss_share"] -->|"0-30d"| WR["overall_win_rate"]
    OSLA["onboarding_sla_breach_rate"] -->|"0-14d"| CSAT["onboarding_csat"]
    OSLA -->|"25-90d"| EC["early_90d_churn_rate"]
    EC -->|"30-90d"| MC["mrr_churn"]
    DISC["avg_discount_pct"] -->|"0-15d"| GM["gross_margin_pct"]
    DSO["dso_days"] -->|"30-60d"| OV60["ar_overdue_60d_pct"]
    ST["stockout_or_delay_rate"] -->|"0-14d"| FD["median_fulfillment_days"]
    FD -->|"15-60d"| DEC["delayed_delivery_early_churn_rate"]
    DEC -->|"30-90d"| MC
    VAC["vacancy_rate"] -->|"0-30d"| WC["workload_to_capacity_ratio"]
    WC -->|"0-30d"| FR
    RD["release_defect_rate_pct"] -->|"0-14d"| SU["active_seat_utilization_pct"]
    SU -->|"30-90d"| EC
    LAT["api_p95_latency_ms"] -->|"0-7d"| ITSLA["it_sla_breach_rate"]
    ITSLA -->|"0-30d"| ITCR["it_sla_credit_bhd"]
    VLT["vendor_lead_time_days"] -->|"7-21d"| ST
    UCV["unit_cost_variance_pct"] -->|"15-45d"| GM
    LRC["legal_redline_cycle_days"] -->|"0-14d"| LSLA["legal_sla_breach_rate"]
    LSLA -->|"7-30d"| BA
```

## Metric Groups

| Group | Governed Metrics | Event / Source Table | Statistical Test |
| --- | --- | --- | --- |
| Financial Outcomes | `mrr_ending`, `mrr_new_business`, `mrr_churn`, `mrr_net_change`, `gross_revenue_retention`, `booked_new_arr` | `mrr_ledger`, `opportunities` | `yoy_robust_z` |
| External Market | `market_demand_index`, `sector_search_index` | `market_daily_metrics` | `yoy_robust_z` / `seasonal_robust_z` |
| Marketing | `spend_bhd`, `impressions`, `clicks`, `ctr`, `cpc_bhd`, `cpm_bhd`, `leads_generated`, `cpl_bhd`, `avg_icp_score`, `mql_to_sql_rate`, `cost_per_sql_bhd`, `attributed_pipeline_bhd`, `pipeline_to_spend`, `booked_new_arr_to_spend`, `campaign_cac_bhd`, `cac_payback_months`, `cohort_90d_retention` | `campaign_daily_metrics`, `leads`, `lead_stage_events`, `opportunities`, `subscriptions` | `yoy_robust_z` / `two_proportion_z` |
| Sales | `median_first_response_hours`, `p90_first_response_hours`, `sql_to_opp_rate`, `demo_to_proposal_rate`, `proposal_to_win_rate`, `overall_win_rate`, `median_sales_cycle_days`, `avg_won_acv_bhd`, `competitor_mention_loss_share`, `slow_follow_up_loss_share` | `leads`, `opportunities`, `opportunity_stage_events` | `yoy_robust_z` / `two_proportion_z` |
| Support & Onboarding | `ticket_volume`, `median_resolution_hours`, `p90_resolution_hours`, `sla_breach_rate`, `onboarding_sla_breach_rate`, `mean_csat`, `onboarding_csat`, `early_30d_churn_rate`, `early_90d_churn_rate`, `support_correlated_churn_lift` | `support_tickets`, `subscriptions` | `yoy_robust_z` / `two_proportion_z` |
| Finance, Margin & AR | `avg_discount_pct`, `gross_margin_pct`, `recognized_revenue_bhd`, `bookings_to_recognized_ratio`, `dso_days`, `ar_overdue_60d_pct`, `gross_profit_bhd` | `finance_invoices`, `mrr_ledger` | `yoy_robust_z` / `two_proportion_z` |
| Operations & Fulfillment | `delivery_volume`, `median_fulfillment_days`, `p90_fulfillment_days`, `on_time_delivery_rate`, `stockout_or_delay_rate`, `delayed_delivery_early_churn_rate` | `service_deliveries`, `subscriptions` | `yoy_robust_z` / `two_proportion_z` |
| HR & Workforce Capacity | `vacancy_rate`, `workload_to_capacity_ratio`, `avg_ramp_months`, `team_attrition_rate`, `active_vs_planned_headcount_ratio` | `team_capacity_monthly` | `yoy_robust_z` / `two_proportion_z` |
| Product & Engineering | `release_defect_rate_pct`, `active_seat_utilization_pct`, `feature_adoption_pct`, `bug_mttr_hours`, `major_defect_release_rate` | `product_releases` | `yoy_robust_z` / `two_proportion_z` |
| IT & Infrastructure | `api_p95_latency_ms`, `mean_downtime_minutes`, `it_sla_breach_rate`, `it_sla_credit_bhd` | `it_incidents` | `yoy_robust_z` / `two_proportion_z` |
| Procurement & Vendor Mgmt | `vendor_lead_time_days`, `vendor_on_time_rate`, `unit_cost_variance_pct`, `procurement_cost_overrun_bhd` | `procurement_orders` | `yoy_robust_z` / `two_proportion_z` |
| Legal, Risk & Compliance | `legal_redline_cycle_days`, `legal_sla_breach_rate`, `compliance_exception_rate`, `legal_blocked_acv_bhd` | `legal_contracts` | `yoy_robust_z` / `two_proportion_z` |
