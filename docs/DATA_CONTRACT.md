# Data Contract — Business Decision Intelligence (BDI)

## Overview

BDI operates on **PostgreSQL 16** with `TZ=Asia/Bahrain` and monetary values denominated strictly in **BHD** (`NUMERIC(12,2)`). Every operational table is partitioned logically by `scenario_id` using composite `(scenario_id, entity_id)` primary and foreign keys.

## Operational Scenario Tables (21)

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
| `finance_invoices` | `(scenario_id, invoice_id)` | Monthly B2B invoices with discounting, recognized revenue, COGS, gross margin %, and AR aging |
| `service_deliveries` | `(scenario_id, delivery_id)` | Hardware, deployment, integration, and activation deliveries with SLA compliance and delay reasons |
| `team_capacity_monthly` | `(scenario_id, capacity_id)` | Strictly aggregate regional desk/team headcount, vacancies, ramp time, and utilization (no individual employee rows) |
| `product_releases` | `(scenario_id, release_id)` | Weekly software releases per module & region with defect rate, active seat utilization, adoption, and bug MTTR |
| `it_incidents` | `(scenario_id, incident_id)` | Infrastructure latency, downtime, SLA breach flags, and contractual SLA credits in BHD |
| `procurement_orders` | `(scenario_id, po_id)` | Hardware supplier purchase orders with promised vs. actual lead times, unit costs, and delay causes |
| `legal_contracts` | `(scenario_id, contract_id)` | Opportunity-linked contract redline review cycles, SLA breaches, compliance exceptions, and clause blockers |

## Persistent Executive Governance Tables (5)

These tables do **not** reference `scenarios` via foreign key and survive scenario CSV reloads:

| Table | Primary Key | Purpose |
| --- | --- | --- |
| `action_items` | `action_id` | Closed-loop action tracking with post-incident `T+60d` SQL KPI verification |
| `alert_rules` | `rule_id` | Role-governed proactive alert thresholds and channel routing (`teams`, `slack`, `email`) |
| `alert_events` | `event_id` | Seasonality-guarded triggered alert records with formatted channel payloads |
| `audit_log` | `audit_id` (`BIGSERIAL`) | Immutable governance audit trail of RBAC mutations, simulations, scans, budget updates, exports, and CSV uploads |
| `operating_budgets` | `budget_month` (`DATE`) | 24-month Board AOP targets (New MRR, Churn MRR, Ending MRR, Spend, Gross Margin %, DSO, On-Time Delivery %, Vacancy %) governed by `CEO` / `CFO` RBAC |

## Key Contracts

1. **Event-History Truth:** Funnel conversions (`mql_to_sql_rate`, `sql_to_opp_rate`, `demo_to_proposal_rate`, `proposal_to_win_rate`) are computed exclusively from `lead_stage_events` and `opportunity_stage_events`.
2. **Causal Media Separation:** `campaign_daily_metrics` (`spend_bhd -> impressions -> clicks`) are generated upstream of lead quality (`icp_score`, `mql_to_sql_rate`).
3. **Unified Reason Taxonomies:** `loss_reason`, `churn_reason`, `delay_reason`, `defect_cause`, `incident_type`, `procurement_orders.delay_cause`, and `blocker_type` each use one shared `snake_case` taxonomy across `BASELINE` and all scenarios (`S1-S12`) with non-zero baseline shares.
4. **Neutral Signal Identifiers:** `external_signals` uses opaque chronological IDs (`SIG-YYYY-NNN`) and neutral source URLs; no ground-truth labels exist in any operational table.
5. **Accounting Precision:** Underlying PostgreSQL storage is strictly denominated in **`BHD`**. Multi-currency GCC display conversion (`SAR`, `AED`, `KWD`, `USD` via `/api/fx-rates`) is display-only. Campaign return is labeled **`booked_new_arr_to_spend`** (never recognized-revenue ROAS). CAC payback states the explicit **`0.78` gross-margin assumption**. Recognized revenue is tracked distinctly from list billings and bookings inside `finance_invoices`.
6. **Zero Individual Surveillance:** `team_capacity_monthly` strictly aggregates team/desk-level staffing metrics without individual employee tracking.
7. **Evaluation Isolation:** `ground_truth.json` lives strictly offline in `data/generated/<scenario_id>/ground_truth.json` and is never loaded into PostgreSQL or served by any API endpoint.
8. **Self-Service Ingestion & Sector Lenses:** 13 operational tables (`finance_invoices`, `service_deliveries`, `team_capacity_monthly`, `support_tickets`, `campaigns`, `leads`, `opportunities`, `subscriptions`, `mrr_ledger`, `product_releases`, `it_incidents`, `procurement_orders`, `legal_contracts`) accept template download, schema validation, and isolated `LIVE_*` ingestion. Switching the interactive Industry Pack lens (`b2b_saas`, `banking`, `telecom`, `manufacturing`) adapts UI terminology only without mutating underlying BHD replay records.
