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
        GEN["Seeded Scenario Generator (seed=42, BHD)"] --> PG[("PostgreSQL 16 (14 Tables, Composite Keys)")]
        LIVE["Optional Live RSS / GDELT Connector (Flagged Off for Eval)"] -.-> PG
    end

    subgraph Analytics ["Department-Agnostic Deterministic Core (Zero LLM Math)"]
        CFG["config/metric_tree.yaml + industry_packs/*.yaml"] --> REG["DepartmentRegistry"]
        PG --> REG
        REG --> MKT["Marketing Pack (Campaigns + Monthly Trend)"]
        REG --> SLS["Sales Pack (Regional Teams + Rep Matrix)"]
        REG --> SUP["Support & Onboarding Pack"]
        PG --> MRR["MRR Bridge + Cohort Lag Tracer + Causal Path"]
        PG --> EXT["External & Competitor Correlator"]
        MKT & SLS & SUP & MRR & EXT --> BUNDLE["Frozen DeterministicEvidenceBundle"]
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

    subgraph App ["API, Benchmark & 3-Screen Web Application"]
        VER --> API["FastAPI Backend (Port 8003)"]
        VER --> EVAL["Benchmark & Ablation Harness (S1-S6)"]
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

- **Active V1 Department Packs:** `Marketing Campaigns & Media`, `Sales Funnel & Execution`, and `Support & Onboarding Health` registered dynamically via `DepartmentRegistry` (`backend/app/analytics/departments/`).
- **Extensible Blueprints:** Declarative configurations under `config/industry_packs/` (`b2b_saas.yaml` active; `banking.yaml`, `telecom.yaml`, and `manufacturing.yaml` blueprints) and [docs/ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md) document how additional departments (Finance, Operations, Product, IT, HR) and sectors attach cleanly without modifying core code.

## Database Overview (14 PostgreSQL Tables)

All tables use composite `(scenario_id, entity_id)` primary and foreign keys:
`scenarios`, `competitors`, `accounts`, `campaigns`, `leads`, `lead_stage_events`, `opportunities`, `opportunity_stage_events`, `subscriptions`, `support_tickets`, `campaign_daily_metrics`, `market_daily_metrics`, `mrr_ledger`, `external_signals`.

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

Runs the 6-scenario benchmark & ablation harness (`--write-cache`), `pytest -v`, frontend `npm run build`, repository terminology hygiene checks, and `docker compose` validation:

```powershell
# Standard verification run against loaded PostgreSQL scenarios
.\scripts\run_checks.ps1

# Full reset: regenerate seed=42 fixtures and reload BASELINE + S1-S6 before checks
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

## 3-Screen Executive Web Application (`http://127.0.0.1:3003`)

- **Executive Brief (`/`)**
  - Verdict banner (`S6` displays explicit *Normal Seasonality — No Action Required* guard), 24-month MRR waterfall, and **Interactive Causal Metric-Tree & Lag Propagation Graph** (`active_causal_path` highlighting anomalous/impacted nodes and active day-lag edges).
  - Evidence-tiered findings clicking directly into the live PostgreSQL **Evidence Drawer** (supporting row search/filtering, CSV copy, and allowlisted SQL provenance badges).
  - On-demand investigation controls (`entry_mode` and provider switcher via `POST /api/scenarios/{id}/investigate`), **Export Brief (`.md`)** download (`GET /api/scenarios/{id}/brief.md`), Print / Save PDF view, and top-bar **Data Health Modal** (`GET /api/scenarios/{id}/data-health`).
  - Competitor counter-move playbook, balanced team feedback, collapsible 5-check adversarial challenge log, prioritized recommendations, and explicit unknowns/disclosures.
- **Department & Cohort Explorer (`/explorer`)**
  - Metadata-driven department tabs rendered strictly from `GET /api/departments`:
    - **Marketing Campaigns & Media:** Campaign attribution, non-recognized ROAS, monthly spend vs. MQL->SQL trend (`monthly_trend`), and lagged cohort decay traces.
    - **Sales Funnel & Execution:** **Regional Team Performance Rollup** (`Team-BH`, `Team-KSA`, `Team-UAE`) side-by-side with the **Rep Execution & Fairness Matrix** and Region x Segment breakdown.
    - **Support & Onboarding Health:** Onboarding SLA compliance, CSAT, and 90-day cohort retention impact.
  - **Competitors & External Signals:** Watchlist toggle (`PATCH /api/scenarios/{id}/competitors/{competitor_id}`), macro market demand checks, corroborated vs. rejected red-herring signals, and optional live RSS/GDELT sync (`POST /api/scenarios/{id}/signals/sync-live`).
- **Benchmark & Ablation (`/benchmark`)**
  - Live `S1–S6` pass/fail verification matrix, Stage 2 ablation delta callouts (`+50%` Precision, `+100%` Red-Herring Rejection, `+1` S6 Guard), and grouped bar chart comparison.

## Key REST API Endpoints (`http://127.0.0.1:8003`)

| Method & Path | Purpose |
| --- | --- |
| `GET /api/health` | Database connectivity, loaded scenarios, registered departments, and live feature flags |
| `GET /api/departments` | Dynamic department metadata, currency (`BHD`), gross-margin assumption (`0.78`), and metric-tree `lag_edges` |
| `GET /api/industry-packs` | Active (`b2b_saas`) and blueprint (`banking`, `telecom`, `manufacturing`) industry packs |
| `GET /api/scenarios` | Scenario catalog (`S1–S6`) with analysis/baseline windows and trigger questions |
| `GET /api/scenarios/{id}/overview` | 24-month MRR bridge, per-department health summaries, and deterministic `active_causal_path` graph |
| `GET /api/scenarios/{id}/data-health` | 14-table row counts, MRR ledger reconciliation variance & status, `Asia/Bahrain` timezone, `BHD` currency, and 90-day cohort maturity cutoff |
| `GET /api/scenarios/{id}/investigation` | Verified cached `ExecutiveInvestigationBrief` JSON for the scenario |
| `POST /api/scenarios/{id}/investigate` | Runs the 3-stage pipeline on demand (`offline_deterministic` always permitted; live providers gated by `ENABLE_LIVE_LLM=true`) |
| `GET /api/scenarios/{id}/brief.md` | Downloads an executive boardroom Markdown brief (`text/markdown; charset=utf-8`) rendered directly from the verified cached brief |
| `GET /api/scenarios/{id}/evidence/{table}?ids=...` | Live allowlisted PostgreSQL row inspection for cited entity IDs |
| `GET /api/scenarios/{id}/departments/{dept_slug}` | Department diagnostics, cohort traces, and explorer payload (Sales `teams` rollup, Marketing `monthly_trend`, etc.) |
| `GET /api/scenarios/{id}/competitors` | Competitor watchlist, regional market checks, and corroborated/rejected external signal assessments |
| `PATCH /api/scenarios/{id}/competitors/{competitor_id}` | Updates `is_watched` flag for a tracked competitor in PostgreSQL |
| `POST /api/scenarios/{id}/signals/sync-live` | Optional zero-key RSS/GDELT live signal sync (gated by `ENABLE_LIVE_SIGNALS=true`) |
| `GET /api/benchmark` | Latest measured 6-scenario benchmark and Stage 2 ablation scorecard (`eval/results/latest_benchmark.json`) |

## Continuous Integration (`.github/workflows/ci.yml`)

GitHub Actions automates end-to-end validation on every push to `main`/`master` and every pull request via [.github/workflows/ci.yml](.github/workflows/ci.yml):

1. **`backend-benchmark-tests` (Python 3.12 + PostgreSQL 16 service container):**
   - Boots `postgres:16-alpine` on port `5435` (`TZ=Asia/Bahrain`) with health checks.
   - Initializes all 14 tables from `database/schema.sql`.
   - Generates deterministic scenario fixtures (`python -m data_gen.generator --seed 42`) and loads `BASELINE` + `S1–S6` (`python -m data_gen.load_scenario --all --replace`).
   - Runs `python -m eval.run_benchmark --modes with_challenge without_challenge --write-cache` to verify all hard evaluation gates.
   - Executes `pytest -v` and validates both `docker compose config --quiet` and `docker compose --profile full config --quiet`.
2. **`frontend-build` (Node.js 22):**
   - Runs `npm ci` and `npm run build` in `frontend/` to confirm clean TypeScript compilation and Nitro production bundling.

> Once pushed to a GitHub repository, replace the top workflow badge URL with your repository's live badge (`https://github.com/<owner>/<repo>/actions/workflows/ci.yml/badge.svg`).

## Universal LLM Provider Configuration

Set via `.env` (no code changes required):

| Provider | `LLM_PROVIDER` | `LLM_BASE_URL` | Example `LLM_MODEL` |
| --- | --- | --- | --- |
| Cached / Offline Deterministic | `cache` / `offline_deterministic` | *(none)* | `bdi-deterministic-3stage-v1` |
| Local Ollama (Native) | `ollama` | `http://localhost:11434` | `qwen2.5:14b` |
| OpenRouter / DeepSeek / OpenAI / vLLM / LM Studio | `openai_compatible` | `https://openrouter.ai/api/v1` | `deepseek/deepseek-chat` |
| Google Gemini | `gemini` | `https://generativelanguage.googleapis.com` | `gemini-2.5-flash` |
| Anthropic | `anthropic` | `https://api.anthropic.com` | `claude-sonnet-4-20250514` |

Set `ENABLE_LIVE_LLM=true` to permit live API re-runs via `POST /api/scenarios/{id}/investigate`. Set `ENABLE_LIVE_SIGNALS=true` to enable optional zero-key RSS/GDELT live news sync via `POST /api/scenarios/{id}/signals/sync-live`.

## Measured 6-Scenario Benchmark & Ablation Summary

Source: `eval/results/latest_benchmark.json` (`provider_used: offline_deterministic`, `is_live_llm: false`):

| Metric | Gate | `with_challenge` (Full 3-Stage) | `without_challenge` (Ablation) | Delta |
| --- | --- | --- | --- | --- |
| Root-Cause Recall (`S1–S5`) | `>= 85%` | **100.0%** | 100.0% | `0.0%` |
| Root-Cause Precision (`S1–S5`) | `>= 80%` | **100.0%** | 50.0% | **`+50.0%`** |
| Citation Grounding Rate (`S1–S6`) | `100%` | **100.0%** (`37/37` IDs) | 100.0% (`44/44` IDs) | `0.0%` |
| Arithmetic Match Rate (`S1–S6`) | `100%` | **100.0%** (`18/18` metrics) | 100.0% (`19/19` metrics) | `0.0%` |
| Red-Herring Rejection (`S1–S6`) | `6 / 6` | **6 / 6 (100.0%)** | 0 / 6 (0.0%) | **`+100.0%`** |
| `S6` False-Alarm Guard | Strict Pass | **Pass** | Fail | **`+1`** |

## V1 Scope Boundaries & Known Limitations

- Authentication, RBAC, billing, and multi-tenant deployment are intentionally excluded from V1.
- Measured benchmark numbers above reflect the `offline_deterministic` 3-stage pipeline contract (`is_live_llm: false`); live LLM evaluations update `eval/results/latest_benchmark.json` transparently with `is_live_llm: true` when executed with API credentials or local Ollama.
- Unstructured sales call transcripts and offline commercial rebates are not ingested in V1.

## Documentation

See [docs/README.md](docs/README.md) for full technical specifications ([PRD.md](docs/PRD.md), [DATA_CONTRACT.md](docs/DATA_CONTRACT.md), [ANALYTICS_SCOPE.md](docs/ANALYTICS_SCOPE.md), [METRIC_TREE.md](docs/METRIC_TREE.md), [ADDING_A_DEPARTMENT.md](docs/ADDING_A_DEPARTMENT.md), [EVALUATION.md](docs/EVALUATION.md), [STEP1_AUDIT.md](docs/STEP1_AUDIT.md)).
