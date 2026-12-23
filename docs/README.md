# BDI Documentation Index

## Technical Specifications

- [PRD.md](PRD.md) — Product vision, personas, functional requirements, and explicit V1 scope boundaries.
- [DATA_CONTRACT.md](DATA_CONTRACT.md) — 14-table PostgreSQL schema contract, keys, taxonomies, and isolation rules.
- [ANALYTICS_SCOPE.md](ANALYTICS_SCOPE.md) — Multi-department diagnostic scope, statistical tests, and cohort maturity rules.
- [METRIC_TREE.md](METRIC_TREE.md) — Governed KPI definitions, SQL formulas, lag edges, and accounting assumptions.
- [ADDING_A_DEPARTMENT.md](ADDING_A_DEPARTMENT.md) — Plug-in specification for adding Finance, Operations, Product, IT, or HR packs.
- [EVALUATION.md](EVALUATION.md) — 6-scenario benchmark methodology, anti-leakage guarantees, and measured ablation results.
- [STEP1_AUDIT.md](STEP1_AUDIT.md) — Foundation schema, generator, and anti-leakage audit summary.

## Operations, Packaging & CI

- [Root README](../README.md) — Architecture overview, PowerShell automation scripts (`scripts/start_local.ps1`, `scripts/run_checks.ps1`), full-stack Docker Compose (`--profile full`), REST API catalog, and measured benchmark table.
- [Continuous Integration Workflow](../.github/workflows/ci.yml) — Automated GitHub Actions verification across PostgreSQL 16, Python 3.12, 6-scenario benchmark/ablation, `pytest`, Docker Compose validation, and Node 22 Nuxt 3 build.
- [Governed Metric Tree Config](../config/metric_tree.yaml) — Declarative KPI formulas, thresholds, and directed causal lag edges.
