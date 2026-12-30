# BDI Documentation Index

## Executive User Manual & Visual Tour

- [BDI_User_Manual.pdf](BDI_User_Manual.pdf) — 8-page A4 executive & operations user manual covering the business problem, corporate flow transformation, 8-role RBAC matrix, system architecture, deployment, all 4 screens, GCC FX/RTL controls, 13-table CSV upload, weekly leadership cadence, live LLM switching, and troubleshooting.
- [screenshots/](screenshots/) — Curated live UI captures from the Nuxt 3 + Apache ECharts web application (`01_executive_brief.png` through `09_explorer_product_charts.png`) referenced in the root README and user manual.

## Technical Specifications

- [PRD.md](PRD.md) — Product vision, personas, functional requirements, and explicit V1 scope boundaries.
- [DATA_CONTRACT.md](DATA_CONTRACT.md) — 26-table PostgreSQL schema contract (21 operational + 5 governance), keys, taxonomies, and isolation rules.
- [ANALYTICS_SCOPE.md](ANALYTICS_SCOPE.md) — Multi-department diagnostic scope, statistical tests, and cohort maturity rules.
- [METRIC_TREE.md](METRIC_TREE.md) — Governed KPI definitions (`80` metrics), SQL formulas, `25` directed lag edges, and accounting assumptions.
- [ADDING_A_DEPARTMENT.md](ADDING_A_DEPARTMENT.md) — Plug-in specification for adding additional department packs without editing core code.
- [EVALUATION.md](EVALUATION.md) — 12-scenario benchmark methodology, anti-leakage guarantees, and measured ablation results.
- [STEP1_AUDIT.md](STEP1_AUDIT.md) — Foundation schema, generator, and anti-leakage audit summary.

## Operations, Packaging & CI

- [Root README](../README.md) — Problem statement, corporate flow transformation, RBAC role matrix, annotated visual tour, architecture overview, PowerShell automation scripts (`scripts/start_local.ps1`, `scripts/run_checks.ps1`, `scripts/build_manual.py`), full-stack Docker Compose (`--profile full`), REST API catalog, and measured 12-scenario benchmark table.
- [Continuous Integration Workflow](../.github/workflows/ci.yml) — Automated GitHub Actions verification across PostgreSQL 16, Python 3.12, benchmark/ablation, `pytest`, Docker Compose validation, and Node 22 Nuxt 3 build.
- [Governed Metric Tree Config](../config/metric_tree.yaml) — Declarative KPI formulas, thresholds, and directed causal lag edges.
