# Analytics Scope — Business Decision Intelligence (BDI)

## Equal Multi-Department Scope

BDI treats **Marketing**, **Sales (Teams / Reps / Regional Channels)**, and **Customer Support & Onboarding** as equal diagnostic entry points over a shared lifecycle spine:

```text
campaigns -> leads -> opportunities -> subscriptions -> support_tickets -> mrr_ledger
```

All departments plug into a department-agnostic analytical core via `BaseDepartmentModule` and `DepartmentRegistry`, driven declaratively by `config/metric_tree.yaml` and `config/industry_packs/*.yaml`.

## Diagnostic Coverage

- **Financial Outcomes:** Monthly MRR waterfall (`starting_mrr`, `new_business_mrr`, `churn_mrr`, `net_mrr_change`, `ending_mrr`, `gross_revenue_retention`, `booked_new_arr`).
- **Marketing Intelligence:** Per-campaign and per-channel media efficiency (`spend_bhd`, `impressions`, `clicks`, `ctr`, `cpc_bhd`, `cpm_bhd`, `cpl_bhd`), quality (`avg_icp_score`, event-based `mql_to_sql_rate`, `cost_per_sql_bhd`), downstream economics (`attributed_pipeline_bhd`, `pipeline_to_spend`, `booked_new_arr_to_spend`, `campaign_cac_bhd`, `cac_payback_months`), and matured `cohort_90d_retention`.
- **Sales Execution Intelligence:** Rep, team, region, and segment response latency (`median_first_response_hours`, `p90_first_response_hours`), event-based stage conversion (`sql_to_opp_rate`, `demo_to_proposal_rate`, `proposal_to_win_rate`, `overall_win_rate`), sales cycle days, ACV, loss reasons, competitor mention share, and fair bottleneck isolation (`execution_gap` vs. `upstream_lead_drag` vs. `external_competitor_drag`).
- **Customer Support & Onboarding Intelligence:** Ticket volume by category/priority, response & resolution distributions (`median`, `P90`), SLA breach rates, onboarding health, CSAT, matured 30-/90-day early churn, and `support_correlated_churn_lift`.
- **External Market & Competitor Intelligence:** Regional `demand_index` and `sector_search_index` YoY/seasonal comparisons, competitor watchlist (`competitors`), and deterministic corroboration scoring across `local_gcc_macro`, `global_macro`, and `competitor_move` signals.

## Statistical Tests

- **Continuous / Count Series:** Seasonality-adjusted / Year-over-Year (YoY) robust z-score using `median` and `1.4826 * MAD` (with scale floor).
- **Rate / Proportion Metrics:** Pooled two-proportion z-test (Fisher exact test fallback when expected cell < 5), minimum sample-size flag (`n < 20`), requiring both `p < 0.01` and practical effect-size thresholds.
- **Cohort Maturity:** 90-day retention and early churn restrict denominators exclusively to cohorts with `started_at <= window_end - 90 days`.
