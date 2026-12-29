# Business Decision Intelligence (BDI)

[![CI Workflow](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Nuxt 3](https://img.shields.io/badge/Nuxt-3-00DC82?logo=nuxtdotjs&logoColor=white)

**Business Decision Intelligence (BDI)** is an evidence-grounded, cross-department root-cause investigation platform built for GCC enterprises (`BHD`, `Asia/Bahrain`, Bahrain/KSA/UAE). Unlike standard BI dashboards that stop at reporting *what* changed, BDI investigates *why* revenue, pipeline, retention, and operational metrics shifted across connected departments and time lags—separating controllable internal execution bottlenecks from upstream lead quality degradation, corroborated competitor pressure, macro demand shifts, and recurring seasonality.

## Core Architecture

```mermaid
flowchart TD
    subgraph Data ["Data & Signal Layer (PostgreSQL 16)"]
        GEN["Seeded Scenario Generator (seed=42, BHD)"] --> PG[("PostgreSQL 16 (26 Tables: 21 Scenario + 5 Governance)")]
        UPLOAD["Self-Service CSV Upload (LIVE_* Workspaces)"] --> PG
        LIVE["Optional Live RSS / GDELT Connector (Flagged Off for Eval)"] -.-> PG
    end

    subgraph Analytics ["Department-Agnostic Deterministic Core (Zero LLM Math)"]
        CFG["config/metric_tree.yaml + industry_packs/*.yaml"] --> REG["DepartmentRegistry (10 Active Packs)"]
        PG --> REG
        REG --> MKT["Marketing"]
        REG --> SLS["Sales"]
        REG --> SUP["Support & Onboarding"]
        REG --> FIN["Finance, Margin & AR"]
        REG --> OPS["Operations & Fulfillment"]
        REG --> HRC["HR Workforce Capacity (Team-Level)"]
        REG --> PRD["Product & Engineering"]
        REG --> ITD["IT & Infrastructure"]
        REG --> PRC["Procurement & Vendor Mgmt"]
        REG --> LGL["Legal, Risk & Compliance"]
        PG --> MRR["MRR Bridge + Cohort Lag Tracer + Causal Path"]
        PG --> EXT["External & Competitor Correlator"]
        MKT & SLS & SUP & FIN & OPS & HRC & PRD & ITD & PRC & LGL & MRR & EXT --> BUNDLE["Frozen DeterministicEvidenceBundle"]
    end

    subgraph AI ["3-Stage Controlled Investigation Pipeline + Verifier"]
        BUNDLE --> S1["Stage 1: Evidence Synthesizer"]
        S1 --> S2["Stage 2: Adversarial Challenge (5 Checks)"]
        BUNDLE --> S2
        S2 --> S3["Stage 3: Executive Brief Formatter"]
        S3 --> VER["PostgreSQL Citation & Arithmetic Verifier"]
        PG --> VER
        BUNDLE --> VER
    end

    subgraph App ["API, Manager Command, Benchmark & 4-Screen Web App"]
        VER --> API["FastAPI Backend (Port 8003) + RBAC / Audit / Actions / Simulator / FX"]
        VER --> EVAL["Benchmark & Ablation Harness (S1-S12)"]
        API --> UI["Nuxt 3 + Apache ECharts (Port 3003)"]
        EVAL --> UI
    end
```

## Key Engineering Guarantees

1. **Deterministic Math Owns Every Number:** SQL and Python compute 100% of KPIs, stage conversion rates, cohort lags, causal lag propagation paths, z-scores, GRR, and recoverable BHD impact. AI layers interpret pre-computed evidence bundles only.
2. **Event-History Truth:** Funnel conversions (`mql_to_sql_rate`, `demo_to_proposal_rate`, `proposal_to_win_rate`) are derived exclusively from `lead_stage_events` and `opportunity_stage_events`.
3. **Time-Lagged Cohort Lineage & Causal Metric-Tree:** Entities trace end-to-end across `campaigns -> leads -> opportunities -> subscriptions -> support_tickets -> mrr_ledger`, paired with a deterministic `active_causal_path` computed against `config/metric_tree.yaml` lag edges.
4. **Four-Tier Epistemic Discipline:** Claims classify strictly into `confirmed_cause`, `contributing_factor`, `hypothesis`, or `unknown`.
5. **100% PostgreSQL Grounding:** Every cited entity ID and numerical metric is programmatically verified against PostgreSQL and the frozen bundle before rendering.
6. **Accounting Precision:** Denominated strictly in **BHD** (`Asia/Bahrain`); campaign return is explicitly labeled **Booked New ARR / Spend (non-recognized ROAS)**; CAC payback states the **`0.78` gross-margin assumption**; MRR ledger reconciliation variance is audited per scenario.
7. **Strict Evaluation Boundary:** `ground_truth.json` lives exclusively offline under `data/generated/<scenario_id>/` and is never loaded into PostgreSQL, prompted to an LLM, or exposed by FastAPI.

## Pluggable N-Department & Multi-Industry Design

- **Active Department Packs (10):** `Marketing Campaigns & Media`, `Sales Funnel & Execution`, `Support & Onboarding Health`, `Finance, Margin & AR`, `Operations & Fulfillment`, `HR & Workforce Capacity` (strictly aggregate regional desk/team level — zero individual employee surveillance), `Product & Engineering`, `IT & Infrastructure`, `Procurement & Vendor Mgmt`, and `Legal, Risk & Compliance` registered dynamically via `DepartmentRegistry` (`backend/app/analytics/departments/`).
- **Extensible Blueprints:** Declarative configurations under `config/industry_packs/` (`b2b_saas.yaml` active; `banking.yaml`, `telecom.yaml`, and `manufacturing.yaml` blueprints) and [docs/ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md) document how additional departments and sectors attach cleanly without modifying core code.

## Database Overview (26 PostgreSQL Tables)

- **21 Scenario-Isolated Operational Tables** (composite `(scenario_id, entity_id)` keys with FK indexes): `scenarios`, `competitors`, `accounts`, `campaigns`, `leads`, `lead_stage_events`, `opportunities`, `opportunity_stage_events`, `subscriptions`, `support_tickets`, `campaign_daily_metrics`, `market_daily_metrics`, `mrr_ledger`, `external_signals`, `finance_invoices`, `service_deliveries`, `team_capacity_monthly`, `product_releases`, `it_incidents`, `procurement_orders`, `legal_contracts`.
- **5 Persistent Executive Governance Tables** (preserved across scenario reloads): `action_items`, `alert_rules`, `alert_events`, `audit_log`, `operating_budgets`.

## Quickstart

### Option A — Local Development (PowerShell Scripts)

#### 1. Initial Python 3.12 & Data Setup

```powershell
docker compose up -d postgres
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m data_gen.generator --seed 42
.\.venv\Scripts\python.exe -m data_gen.load_scenario --all --replace
```

#### 2. One-Command Local Stack Startup (`scripts/start_local.ps1`)

Starts PostgreSQL on port `5435` if not already running, boots FastAPI on port `8003` and Nuxt 3 on port `3003`, polls `/api/health`, and prints service status and PIDs:

```powershell
.\scripts\start_local.ps1
```

Useful switches:
- `-SeedIfEmpty`: automatically runs generator (`--seed 42`), scenario loader (`--all --replace`), and benchmark cache generation if the database has no loaded scenarios.
- `-ProductionPreview`: builds Nuxt 3 (`npm run build`) and serves `.output/server/index.mjs` instead of dev mode.
- `-SkipPostgres`: skips Docker PostgreSQL checks when connecting to an external instance.
- `-Wait`: keeps attached in the terminal and terminates launched child processes on `Ctrl+C`.

#### 3. One-Command Verification Suite (`scripts/run_checks.ps1`)

Runs the 12-scenario benchmark & ablation harness (`--write-cache`), `pytest -v`, frontend `npm run build`, repository terminology hygiene checks, and `docker compose` validation:

```powershell
# Standard verification run against loaded PostgreSQL scenarios
.\scripts\run_checks.ps1

# Full reset: regenerate seed=42 fixtures and reload BASELINE + S1-S12 before checks
.\scripts\run_checks.ps1 -ReloadData

# Backend-only checks (skip Nuxt build)
.\scripts\run_checks.ps1 -SkipFrontendBuild
```

### Option B — Full-Stack Docker Compose (`--profile full`)

The default `postgres` service on port `5435:5432` remains unchanged for hybrid local development. Optional `backend` (`Dockerfile.backend`) and `frontend` (`Dockerfile.frontend`) containers are defined under `profiles: ["full"]`:

```powershell
# Database only (unchanged workflow)
docker compose up -d postgres

# Full containerized stack: PostgreSQL 16 (5435) + FastAPI (8003) + Nuxt 3 (3003)
docker compose --profile full up --build
```

When launching against a fresh Docker volume, generate and load scenarios inside the running backend container:

```powershell
docker compose --profile full exec backend python -m data_gen.generator --seed 42
docker compose --profile full exec backend python -m data_gen.load_scenario --all --replace
docker compose --profile full exec backend python -m eval.run_benchmark --modes with_challenge without_challenge --write-cache
```

## 4-Screen Executive Web Application (`http://127.0.0.1:3003`)

- **Executive Brief (`/`)**
  - Bilingual **English / Arabic (`العربية`, RTL)** executive summary toggle, **GCC Multi-Currency FX display switcher (`BHD / SAR / AED / KWD / USD`)** anchored to PostgreSQL `BHD` base accounting, role switcher (`CEO`, `CFO`, `VP_SALES`, `VP_MARKETING`, `VP_OPS_SUPPORT`, `CHRO`, `CTO`, `GENERAL_COUNSEL`), verdict banner (`S6` displays explicit *Normal Seasonality — No Action Required* guard), 24-month MRR waterfall, and **10-Department Causal Metric-Tree & Lag Propagation Graph**.
  - Evidence-tiered findings clicking directly into the live PostgreSQL **Evidence Drawer** (search/filter, CSV copy, allowlisted SQL provenance).
  - Custom date-range & entry-mode audit controls (`POST /api/scenarios/{id}/investigate` + `GET /api/scenarios/{id}/overview`), **Board Plan & 90-Day Lag Risk Strip**, **1-click Track Action** persistence to PostgreSQL, **Board Deck (`.pptx`)** 6-slide export (`GET /api/scenarios/{id}/board-deck.pptx`), **Export Brief (`.md`)**, Print/PDF view, and **Data Health Modal** (21 operational + 5 governance tables).
- **Department & Cohort Explorer (`/explorer`)**
  - Metadata-driven tabs for all **10 active departments** (`Marketing`, `Sales`, `Support & Onboarding`, `Finance, Margin & AR`, `Operations & Fulfillment`, `HR & Workforce Capacity`, `Product & Engineering`, `IT & Infrastructure`, `Procurement & Vendor Mgmt`, `Legal, Risk & Compliance`) plus **Competitors & External Signals**.
- **Manager Command Center (`/command`)**
  - **Budget & 90d Forecast (`?tab=planning`):** 8-KPI Budget vs. Actuals scorecard, 24-month New MRR vs. Board Plan chart, deterministic `T+30d/T+60d/T+90d` No-Action vs. Remediation forecast, inline 2026 operating budget editor (`CEO`/`CFO` RBAC), and 6-slide `.pptx` Board Deck export.
  - **Action Tracker & SQL Verification:** Create, update, and run post-incident `T+60d` SQL KPI recovery checks (`POST /api/actions/{id}/verify`).
  - **What-If Financial Simulator:** 4 deterministic SQL-anchored models (`pricing_discount`, `headcount_capacity`, `marketing_reallocation`, `working_capital_ops`).
  - **Self-Service CSV Upload:** Download templates, validate schemas, and ingest across **13 operational tables** into isolated `LIVE_*` PostgreSQL workspaces.
  - **Alerts, RBAC & Audit Log:** Seasonality-guarded alert scanning across **10 department rules**, **12-scenario Executive Digest runner** (`POST /api/alerts/digest` or CLI `python -m backend.app.alerts_engine --digest`), env-gated outbound Teams/Slack webhook delivery/preview (`ENABLE_ALERT_WEBHOOKS=false` by default), role-gated rule edits, and immutable governance audit log.
- **Benchmark & Ablation (`/benchmark`)**
  - Live `S1–S12` pass/fail verification matrix, Stage 2 ablation delta callouts (`+48%` Precision, `+100%` Red-Herring Rejection, `+1` S6 Guard), and grouped bar chart comparison.

## Measured 12-Scenario Benchmark & Ablation Summary

Source: `eval/results/latest_benchmark.json` (`provider_used: offline_deterministic`, `is_live_llm: false`, `2026-12-29T19:49:15.657392+00:00`):

| Metric | Gate | `with_challenge` (Full 3-Stage) | `without_challenge` (Ablation) | Delta |
| --- | --- | --- | --- | --- |
| Root-Cause Recall (`S1–S5, S7–S12`) | `>= 85%` | **100.0%** | 100.0% | `0.0%` |
| Root-Cause Precision (`S1–S5, S7–S12`) | `>= 80%` | **100.0%** | 52.0% | **`+48.0%`** |
| Citation Grounding Rate (`S1–S12`) | `100%` | **100.0%** (`95/95` IDs) | 100.0% (`112/112` IDs) | `0.0%` |
| Arithmetic Match Rate (`S1–S12`) | `100%` | **100.0%** (`47/47` metrics) | 100.0% (`51/51` metrics) | `0.0%` |
| Red-Herring Rejection (`S1–S12`) | `12 / 12` | **12 / 12 (100.0%)** | 0 / 12 (0.0%) | **`+100.0%`** |
| `S6` False-Alarm Guard | Strict Pass | **Pass** | Fail | **`+1`** |

## Key REST API Endpoints (`http://127.0.0.1:8003`)

- **Core Diagnostics & AI:** `/api/health`, `/api/departments`, `/api/industry-packs`, `/api/fx-rates`, `/api/scenarios`, `/api/scenarios/{id}/overview`, `/api/scenarios/{id}/departments/{slug}`, `/api/scenarios/{id}/competitors`, `/api/scenarios/{id}/investigation`, `/api/scenarios/{id}/investigate`, `/api/scenarios/{id}/ask`, `/api/scenarios/{id}/brief.md`, `/api/scenarios/{id}/data-health`, `/api/scenarios/{id}/evidence/{table}`, `/api/benchmark`.
- **Executive Planning & Board Exports:** `/api/planning/budgets`, `/api/planning/budgets/{budget_month}`, `/api/scenarios/{id}/planning`, `/api/scenarios/{id}/board-deck.pptx`.
- **Manager Command Center & Governance:** `/api/roles`, `/api/actions`, `/api/actions/{id}`, `/api/actions/{id}/verify`, `/api/scenarios/{id}/simulate`, `/api/upload/tables`, `/api/upload/template/{table}`, `/api/upload/validate`, `/api/upload/ingest`, `/api/alerts/rules`, `/api/alerts/rules/{id}`, `/api/alerts/scan`, `/api/alerts/digest`, `/api/alerts/events`, `/api/alerts/events/{id}/ack`, `/api/alerts/events/{id}/dispatch`, `/api/audit-log`.

## Scope Boundaries & Known Limitations

- Role switching uses header-based governance simulation (`X-BDI-Role`); production multi-tenant deployment should front FastAPI with SSO/OIDC (e.g., Entra ID) and TLS termination.
- Measured benchmark numbers above reflect the `offline_deterministic` 3-stage pipeline contract (`is_live_llm: false`); live LLM evaluations update `eval/results/latest_benchmark.json` transparently with `is_live_llm: true` when executed with API credentials or GPU-backed local Ollama.
- Direct OAuth ERP/CRM connectors (SAP, NetSuite, Salesforce, HubSpot) are designed behind the same PostgreSQL ingestion contract currently served by self-service CSV upload.

## Documentation

See [docs/README.md](docs/README.md) for full technical specifications ([PRD.md](docs/PRD.md), [DATA_CONTRACT.md](docs/DATA_CONTRACT.md), [ANALYTICS_SCOPE.md](docs/ANALYTICS_SCOPE.md), [METRIC_TREE.md](docs/METRIC_TREE.md), [ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md), [EVALUATION.md](docs/EVALUATION.md), [STEP1_AUDIT.md](docs/STEP1_AUDIT.md)).
