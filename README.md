# Business Decision Intelligence (BDI)

[![CI Workflow](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Nuxt 3](https://img.shields.io/badge/Nuxt-3-00DC82?logo=nuxtdotjs&logoColor=white)

> **[Download the BDI Executive & Operations User Manual (8-Page PDF)](docs/BDI_User_Manual.pdf)** — Step-by-step operating guide covering system architecture, startup, all 4 screens, GCC FX/RTL controls, 13-table CSV upload, weekly leadership cadence, and troubleshooting.

**Business Decision Intelligence (BDI)** is an evidence-grounded, cross-department root-cause investigation and executive planning platform built for GCC enterprises (`BHD` accounting base with display-only `SAR / AED / KWD / USD` FX conversion, `Asia/Bahrain`, Bahrain/KSA/UAE). Instead of stopping at reporting *what* changed, BDI investigates *why* revenue, margin, retention, and operational metrics shifted across **10 connected departments** and **time lags**—separating controllable internal execution bottlenecks from upstream lead-quality degradation, corroborated competitor pressure, macro demand shifts, and recurring seasonality.

## The Problem We Solve

Modern enterprises rarely lack charts—they lack **defensible, cross-department causal truth**. When Net MRR, gross margin, or win rates slip, leadership teams are trapped between three inadequate approaches:

| Approach | What It Gives You | Why Executive Decisions Break Down |
| --- | --- | --- |
| **Traditional BI Dashboards** | Shows *what* moved (`"New MRR dropped 18%"`) | Stops at disconnected charts; cannot trace a Month 1 Marketing, Product, or Procurement shift into a Month 3 revenue miss. |
| **Manual Department Silos** | Weekly spreadsheet reconciliations and meetings | Sales blames Marketing for lead quality, Marketing blames Sales for slow follow-up, and teams lose days debating unverified headlines and normal seasonal dips. |
| **Unverified LLM Chatbots** | Fluent natural-language summaries | Hallucinates arithmetic, fabricates percentages, accepts noisy news red herrings as causes, and leaves leaders with zero SQL or record-level auditability. |
| **Business Decision Intelligence (BDI)** | **100% SQL-verified root causes + self-challenge + closed-loop governance** | Deterministic math computes every KPI and statistical test across `26` PostgreSQL tables; a 3-stage AI pipeline with a 5-check **Adversarial Challenge Pass** disproves false leads; every claim links straight to live PostgreSQL rows and `T+60d` action verification. |

## How BDI Transforms Corporate Operating Flows

BDI replaces reactive, meeting-heavy reporting loops with a single evidence-grounded operating cadence from anomaly detection to verified recovery:

| Corporate Workflow | Before BDI (Manual / Siloed) | With BDI (Evidence-Grounded & Lag-Aware) |
| --- | --- | --- |
| **Weekly Executive Review** | 2–3 days gathering department decks; debates over whose spreadsheet is current. | Opens directly to a **100% PostgreSQL-verified Executive Brief** showing incident status, MRR bridge, active causal lag path, and recoverable BHD impact. |
| **Cross-Department Escalation** | Same-month blame across Marketing, Sales, Support, Ops, IT, Product, and Legal. | Traces real cohort and entity lineages (`campaigns → leads → opportunities → subscriptions → tickets → mrr_ledger`) across **`25` directed lag edges** in `config/metric_tree.yaml`. |
| **Fair Attribution & Noise Filtering** | Unchecked news headlines or normal summer slowdowns trigger false panic and rep blame. | **YoY seasonality guards** clear normal dips (`S6`), while the **Adversarial Challenge Pass** checks region, segment, timing, and CRM corroboration—rejecting **`12/12`** distractors. |
| **Board AOP & 90-Day Risk Forecast** | Static annual budgets revisited quarterly; impact of unresolved bottlenecks is guesswork. | Live **24-month Board Plan Variance** scorecard paired with deterministic **`T+30d / T+60d / T+90d`** No-Action vs. Remediation MRR & gross-profit risk curves (with `CEO`/`CFO` RBAC edits). |
| **Action Closure (`T+60d` Verification)** | Action items live in slide notes and are marked "Done" when tasks finish, not when KPIs recover. | 1-click **Track Action** persists owners and target metrics in PostgreSQL; **`T+60d` SQL verification** checks whether the KPI actually recovered against target. |
| **Board Reporting & Exports** | Analysts spend hours formatting slides and copying SQL tables into decks. | 1-click **6-slide native `.pptx` Board Deck**, **`.md` Executive Brief**, printable PDF view, and CSV-exportable **PostgreSQL Evidence Drawer**. |

## Target Users & Company-Wide Value (RBAC Role Matrix)

Every user role logs into a shared source of truth with role-scoped visibility and governance permissions enforced via `X-BDI-Role` (`backend/app/governance.py`):

| Role (`role_id`) | Title | Department Scope | Edit Alert Rules & Budgets | CSV Upload | Manage All Actions | Verify Actions (`T+60d`) | Primary Business Value |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **`CEO`** | Chief Executive Officer | All (`*`) | Yes | Yes | Yes | Yes | Weekly cross-company verdict, seasonality guard, Board Plan variance, and 6-slide `.pptx` Board Pack. |
| **`CFO`** | Chief Financial Officer | Finance, Outcomes, Mktg, Sales, Support, Ops, Procurement, Legal | Yes | Yes | Yes | Yes | Margin/discount erosion alerts, AR aging, `2026` AOP budget editing, What-If sensitivity, and `0.78` GM profit risk. |
| **`VP_SALES`** | VP Sales & Revenue | Sales, Marketing | No | Yes | Dept-scoped | Yes | Separates rep response SLA delays (`REP-03/04`) from upstream lead ICP quality and competitor pricing (`COMP-ALPHA`). |
| **`VP_MARKETING`** | VP Marketing & Demand | Marketing | No | Yes | Dept-scoped | Yes | Isolates media efficiency (spend/clicks/CPC) from event-based `MQL→SQL`, pipeline quality, and **Booked New ARR / Spend**. |
| **`VP_OPS_SUPPORT`** | VP Operations & Support | Operations, Support, Procurement | No | Yes | Dept-scoped | Yes | Connects supplier PO delays, field fulfillment SLAs, and onboarding backlogs directly to 90-day early cohort churn. |
| **`CHRO`** | CHRO / People Operations | HR Workforce Capacity | No | Yes | Dept-scoped | Yes | Aggregate regional desk/team vacancy and workload-to-capacity diagnostics (**zero individual employee surveillance**). |
| **`CTO`** | Chief Technology Officer | Product, IT Infrastructure | No | Yes | Dept-scoped | Yes | Links `field_mobile` release defects, bug MTTR, and API P95 latency spikes to seat utilization and support ticket volume. |
| **`GENERAL_COUNSEL`** | General Counsel & Risk | Legal & Compliance, Procurement | No | Yes | Dept-scoped | Yes | Surfaces contract redline queue bottlenecks, SLA breach rates, and compliance exceptions stalling Enterprise deal closure. |

## Platform Visual Tour & Annotated Screenshots

All captures below are live renders from the production Nuxt 3 + Apache ECharts interface (`http://127.0.0.1:3003`, `BHD`, `GCC B2B SaaS Operations` lens, `CEO` role).

### 1. Executive Investigation Brief — Confirmed Incident (`S1`)

![Executive Investigation Brief for S1](docs/screenshots/01_executive_brief.png)

* **What it shows:** The Obsidian command header (`S1–S12` switcher, 4 screen tabs, Role, GCC FX selector, `العربية` RTL toggle, `Ask AI`, `Data Health`), **`INCIDENT CONFIRMED`** verdict banner with **`100% Postgres Grounded (8/8 IDs · 6/6 Metrics)`** badge, 4 KPI cards (`Avg New Business MRR`, `Churn & GRR`, `Net MRR Change`, `SQL Recoverable ARR Impact: BHD 663,220`), and the **Board Plan & 90-Day Risk Strip** (`OFF PLAN: BHD -76,685`, `90-Day Risk: BHD 157,515`, `Value Protected: BHD 94,647`).
* **How managers act on it:** Leaders confirm in 10 seconds whether revenue moved abnormally, export a 6-slide `.pptx` Board Deck or `.md` brief, or click **Ask AI About Case** and **Open Plan →** without requesting manual analyst pulls.

### 2. Interactive PostgreSQL Evidence Drawer & Provenance (`S1`)

![Causal Graph and Live PostgreSQL Evidence Drawer](docs/screenshots/02_causal_graph_and_evidence.png)

* **What it shows:** Clicking any finding slides open the **PostgreSQL Evidence Drawer** displaying exact deterministic metrics (`REP-03 median_first_response_hours: 26.55 vs 3.48 baseline, z = 28.84, p = 0.00000`; `proposal_to_win_rate: 0.1795 vs 0.7288, z = -6.05`), the **Read-Only SQL** provenance query executed against PostgreSQL, row search/filter, **Copy CSV**, and live `opportunities` rows (`OPP-002924`, `OPP-002938`, `OPP-002950`, …).
* **How managers act on it:** Every number presented in an executive meeting is backed by auditable record IDs (`LEAD-*`, `OPP-*`, `ACC-*`, `CAM-*`) ready for immediate inspection and rep coaching—eliminating disputes over data accuracy.

### 3. YoY Seasonality Guard — False-Alarm Rejection (`S6`)

![Normal Seasonality Guard for S6](docs/screenshots/03_seasonality_guard_s6.png)

* **What it shows:** On **S6** (July–August 2026 normal GCC summer slowdown), BDI evaluates against the same calendar months of the prior year (`2025-07-01` to `2025-08-31`), displays the emerald **`NORMAL SEASONALITY — NO ACTION REQUIRED`** banner, flags **`SQL Recoverable ARR Impact: BHD 0`**, **`Status: ON PLAN`**, and **`90-Day No-Action MRR at Risk: BHD 0`** while rejecting the uncorroborated competitor distractor (`SIG-2026-001`) in the Adversarial Challenge Log.
* **How managers act on it:** Prevents panic discounts, wasteful campaign pauses, and unnecessary firefighting during predictable seasonal dips.

### 4. 10-Department & Cohort Explorer (`S10` — Product & Engineering)

![10-Department Explorer Tabs on Product & Engineering](docs/screenshots/04_explorer_product_s10.png)

![Product & Engineering ECharts and Release Quality Matrix](docs/screenshots/09_explorer_product_charts.png)

* **What it shows:** Top capture shows metadata-driven tabs for all **10 active departments** plus **Competitors & External Signals** and the contextual **Ask AI — Product & Engineering** prompt bar. Scrolled capture shows both Apache ECharts panels (`Release Defect Rate % vs. Active Seat Utilization %` and `Defect Root-Cause Breakdown`) alongside the highlighted **`Module × Region Release Quality Matrix`** isolating affected `field_mobile` releases.
* **How managers act on it:** Department heads enter directly from their operational domain (`marketing`, `sales`, `support`, `finance`, `operations`, `hr_capacity`, `product`, `it_infra`, `procurement`, `legal_compliance`) without waiting for a company-wide MRR drop.

### 5. Manager Command Center — Board Plan Variance & 90-Day Lag Forecast (`S7`)

![Budget vs Actuals and 90-Day Lag Risk Forecast](docs/screenshots/05_command_planning_forecast.png)

* **What it shows:** Live **Board Plan Variance & 90-Day Lag Risk Forecast** for `S7` (`NET MRR VS. BOARD PLAN: BHD -7,641`, `90D RISK: BHD 107,987`, `GROSS PROFIT RISK (0.78 GM): BHD 84,230`, `VALUE PROTECTED: BHD 65,479`), **`24-Month New Business MRR: Actual vs. Board Plan`** chart, **`T+30d / T+60d / T+90d`** No-Action vs. Remediation trajectory, and the 1-click **`Download 6-Slide Board Deck (.pptx)`** button.
* **How managers act on it:** CFOs and CEOs compare actuals against the 2026 operating budget stored in PostgreSQL, weigh the cost of inaction over 90 days, edit AOP targets inline (RBAC-locked), and walk directly into board meetings with ready `.pptx` slides.

### 6. Manager Command Center — Alerts, RBAC, Digest & Governance Audit

![Proactive Alert Rules and Governance Audit](docs/screenshots/06_command_governance_digest.png)

* **What it shows:** Sub-navigation across all 5 Command Center tools (**Budget & 90d Forecast**, **Action Tracker**, **What-If Simulator**, **CSV Upload**, **Alerts & Audit**), the **10 seasonality-guarded department alert rules** (`ALR-FIN-01`, `ALR-HRC-01`, `ALR-IT-01`, `ALR-LGL-01`, `ALR-MKT-01`, `ALR-OPS-01`, …) routed to role owners via `EMAIL`, `TEAMS`, or `SLACK`, **`Run 12-Scenario Executive Digest`**, **`Scan S7 Now`**, and RBAC `Disable` / edit governance controls.
* **How managers act on it:** Enforces clear ownership, prevents alert fatigue via YoY seasonality guards, dispatches/previews executive digests safely (`ENABLE_ALERT_WEBHOOKS=false` by default), and logs every threshold or budget edit to the immutable PostgreSQL `audit_log`.

### 7. 12-Scenario Evaluation & Adversarial Ablation Scorecard

![12-Scenario Benchmark and Ablation Scorecard](docs/screenshots/07_benchmark_ablation.png)

* **What it shows:** Live scorecard reading `eval/results/latest_benchmark.json` (`ALL 5 HARD GATES PASSED`, `offline_deterministic`, `2026-12-29 20:33:15 UTC`): Stage 2 ablation delta cards (**`+48% Precision`**, **`+100% Rejection`**, **`+1 S6 Guard`**), 5 KPI summary tiles (**`100.0%` Recall**, **`100.0%` Precision**, **`100%` Citation Grounding**, **`12/12` Red-Herring Rejection**, **`S6 PASS`**), and the grouped ablation bar chart comparing 3-Stage vs. Single-Pass output.
* **How managers act on it:** Quantifies platform trust objectively against isolated `ground_truth.json` fixtures—proving that the **Adversarial Challenge Pass** eliminates false-positive headlines and false alarms rather than relying on unchecked AI drafts.

### 8. PostgreSQL-Grounded Case AI Analyst Drawer (`S4` — `COMP-ALPHA`)

![Ask AI Case Analyst Drawer for S4](docs/screenshots/08_case_ai_drawer.png)

* **What it shows:** Slide-over **Ask AI** drawer opened on **S4** (Saudi Mid-Market `COMP-ALPHA` pricing pressure) responding to *"What counter-strategy should we run against COMP-ALPHA?"* with deterministic SQL metrics, zero AI arithmetic, and clickable verified PostgreSQL citation chips linking straight back to the Evidence Drawer.
* **How managers act on it:** Executives ask follow-up strategic and counter-strategy questions directly inside the case context—receiving structured, evidence-verified recommendations instead of open-ended ungrounded chat.

## Core Architecture

```mermaid
flowchart TD
    subgraph Data ["Data & Signal Layer (PostgreSQL 16)"]
        GEN["Seeded Scenario Generator (seed=42, BHD)"] --> PG[("PostgreSQL 16 (26 Tables: 21 Scenario + 5 Governance)")]
        UPLOAD["Self-Service CSV Upload (13 Tables -> LIVE_* Workspaces)"] --> PG
        LIVE["Optional Live RSS / GDELT Connector (Flagged Off for Eval)"] -.-> PG
    end

    subgraph Analytics ["Department-Agnostic Deterministic Core (Zero LLM Math)"]
        CFG["config/metric_tree.yaml (80 Metrics, 25 Lag Edges) + industry_packs/*.yaml"] --> REG["DepartmentRegistry (10 Active Packs)"]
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
3. **Time-Lagged Cohort Lineage & Causal Metric-Tree:** Entities trace end-to-end across `campaigns -> leads -> opportunities -> subscriptions -> support_tickets -> mrr_ledger`, paired with a deterministic `active_causal_path` computed against **`80` metrics** and **`25` directed lag edges** in `config/metric_tree.yaml`.
4. **Four-Tier Epistemic Discipline:** Claims classify strictly into `confirmed_cause`, `contributing_factor`, `hypothesis`, or `unknown`.
5. **100% PostgreSQL Grounding:** Every cited entity ID and numerical metric is programmatically verified against PostgreSQL and the frozen bundle before rendering.
6. **Accounting Precision:** Denominated strictly in **BHD** (`Asia/Bahrain`); campaign return is explicitly labeled **Booked New ARR / Spend (non-recognized ROAS)**; CAC payback states the **`0.78` gross-margin assumption**; GCC FX rates (`SAR / AED / KWD / USD`) are display-only; MRR ledger reconciliation variance is audited per scenario.
7. **Strict Evaluation Boundary:** `ground_truth.json` lives exclusively offline under `data/generated/<scenario_id>/` and is never loaded into PostgreSQL, prompted to an LLM, or exposed by FastAPI.

## Pluggable N-Department & Multi-Industry Design

- **Active Department Packs (10):** `Marketing Campaigns & Media`, `Sales Funnel & Execution`, `Support & Onboarding Health`, `Finance, Margin & AR`, `Operations & Fulfillment`, `HR & Workforce Capacity` (strictly aggregate regional desk/team level — zero individual employee surveillance), `Product & Engineering`, `IT & Infrastructure`, `Procurement & Vendor Mgmt`, and `Legal, Risk & Compliance` registered dynamically via `DepartmentRegistry` (`backend/app/analytics/departments/`).
- **Extensible Blueprints:** Declarative industry lenses under `config/industry_packs/` (`b2b_saas.yaml`, `banking.yaml`, `telecom.yaml`, and `manufacturing.yaml`) selectable live from the header, plus [docs/ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md) explaining how additional departments attach cleanly without modifying core code.

## Database Overview (26 PostgreSQL Tables)

- **21 Scenario-Isolated Operational Tables** (composite `(scenario_id, entity_id)` keys with FK indexes): `scenarios`, `competitors`, `accounts`, `campaigns`, `leads`, `lead_stage_events`, `opportunities`, `opportunity_stage_events`, `subscriptions`, `support_tickets`, `campaign_daily_metrics`, `market_daily_metrics`, `mrr_ledger`, `external_signals`, `finance_invoices`, `service_deliveries`, `team_capacity_monthly`, `product_releases`, `it_incidents`, `procurement_orders`, `legal_contracts`.
- **5 Persistent Executive Governance Tables** (preserved across scenario reloads): `action_items` (`9` seeded actions `ACT-001`–`ACT-009`), `alert_rules` (`10` rules), `alert_events`, `audit_log`, `operating_budgets` (`24` monthly rows).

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

## Measured 12-Scenario Benchmark & Ablation Summary

Source: `eval/results/latest_benchmark.json` (`provider_used: offline_deterministic`, `is_live_llm: false`, `2026-12-29T20:33:15.250059+00:00`):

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
- Measured benchmark numbers above reflect the `offline_deterministic` 3-stage pipeline contract (`is_live_llm: false`); live LLM evaluations update `eval/results/latest_benchmark.json` transparently with `is_live_llm: true` when executed with API credentials or GPU-backed local Ollama (`LLM_PROVIDER=openai_compatible | ollama | gemini | anthropic`, `ENABLE_LIVE_LLM=true`).
- Outbound Teams/Slack webhook delivery is safely disabled by default (`ENABLE_ALERT_WEBHOOKS=false`, returning `preview_only` payloads). Direct OAuth ERP/CRM connectors (SAP, NetSuite, Salesforce, HubSpot) are designed behind the same PostgreSQL ingestion contract currently served by self-service 13-table CSV upload.

## Documentation

- **[BDI Executive & Operations User Manual (8-Page PDF)](docs/BDI_User_Manual.pdf)** — Complete operating guide, system overview, annotated screens, weekly leadership cadence, live LLM setup, and troubleshooting.
- See [docs/README.md](docs/README.md) for full technical specifications ([PRD.md](docs/PRD.md), [DATA_CONTRACT.md](docs/DATA_CONTRACT.md), [ANALYTICS_SCOPE.md](docs/ANALYTICS_SCOPE.md), [METRIC_TREE.md](docs/METRIC_TREE.md), [ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md), [EVALUATION.md](docs/EVALUATION.md), [STEP1_AUDIT.md](docs/STEP1_AUDIT.md)).
