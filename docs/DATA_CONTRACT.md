# Data Contract — Business Decision Intelligence (BDI)

## Overview

BDI operates on **PostgreSQL 16** with `TZ=Asia/Bahrain` and monetary values denominated strictly in **BHD** (`NUMERIC(12,2)`). Every operational table is partitioned logically by `scenario_id` using composite `(scenario_id, entity_id)` primary and foreign keys.

## Operational Tables (14)

| Table | Composite Primary Key | Purpose |
| --- | --- | --- |
| `scenarios` | `scenario_id` | Scenario metadata, analysis/baseline windows, industry pack, currency |
| `competitors` | `(scenario_id, competitor_id)` | Tracked competitor registry and watchlist state (`is_watched`) |
| `accounts` | `(scenario_id, account_id)` | Customer/prospect organizations across `BH`, `SA`, `AE` |
| `campaigns` | `(scenario_id, campaign_id)` | Marketing campaigns across 7 channels |
| `leads` | `(scenario_id, lead_id)` | Acquired leads, ICP scores, rep/team assignment, first response timestamp |
| `lead_stage_events` | `(scenario_id, event_id)` | Append-only lead funnel events (`Lead`, `MQL`, `SQL`, `Disqualified`) |
| `opportunities` | `(scenario_id, opportunity_id)` | Sales opportunities, ACV, close outcome, loss reason, competitor attribution |
| `opportunity_stage_events` | `(scenario_id, event_id)` | Append-only deal stage events (`Qualified`, `Demo`, `Proposal`, `Closed Won/Lost`) |
| `subscriptions` | `(scenario_id, subscription_id)` | Active/churned recurring contracts with onboarding completion & churn reason |
| `support_tickets` | `(scenario_id, ticket_id)` | Support & onboarding tickets with response/resolution hours, SLA flag, CSAT |
| `campaign_daily_metrics` | `(scenario_id, metric_date, campaign_id)` | Daily spend (BHD), impressions, clicks |
| `market_daily_metrics` | `(scenario_id, metric_date, region)` | Regional demand index, sector search index, seasonal factor |
| `mrr_ledger` | `(scenario_id, ledger_id)` | Monthly revenue movement ledger (`opening_seed`, `new_business`, `recurring`, `churn`) |
| `external_signals` | `(scenario_id, signal_id)` | Three-layer news/competitor signals (`local_gcc_macro`, `global_macro`, `competitor_move`) |

## Key Contracts

1. **Event-History Truth:** Funnel conversions (`mql_to_sql_rate`, `sql_to_opp_rate`, `demo_to_proposal_rate`, `proposal_to_win_rate`) are computed exclusively from `lead_stage_events` and `opportunity_stage_events`.
2. **Causal Media Separation:** `campaign_daily_metrics` (`spend_bhd -> impressions -> clicks`) are generated upstream of lead quality (`icp_score`, `mql_to_sql_rate`).
3. **Unified Reason Taxonomies:** `loss_reason` and `churn_reason` use one shared `snake_case` taxonomy across `BASELINE` and all scenarios (`S1-S6`) with non-zero baseline shares.
4. **Neutral Signal Identifiers:** `external_signals` uses opaque chronological IDs (`SIG-YYYY-NNN`) and neutral source URLs; no ground-truth labels exist in any operational table.
5. **Accounting Precision:** Campaign return is labeled **`booked_new_arr_to_spend`** (never recognized-revenue ROAS). CAC payback states the explicit **`0.78` gross-margin assumption**.
6. **Evaluation Isolation:** `ground_truth.json` lives strictly offline in `data/generated/<scenario_id>/ground_truth.json` and is never loaded into PostgreSQL or served by any API endpoint.
