# Product Requirements Document (PRD) — Business Decision Intelligence (BDI V1)

## Product Vision

**Business Decision Intelligence (BDI)** is an evidence-grounded, cross-department root-cause investigation platform built for GCC enterprises. Instead of merely charting *what* moved, BDI investigates *why* key revenue, pipeline, retention, or operational metrics shifted across connected departments and time lags—separating controllable internal execution bottlenecks from upstream input degradation, competitor pressure, macro demand shifts, and recurring seasonality.

## Primary Users

- **Executive Leadership (CEO / COO / CFO):** Needs concise, auditable investigation briefs showing confirmed root causes, rejected false leads, and recoverable financial impact in BHD.
- **Department Heads (VP Marketing / VP Sales / VP Customer Support):** Needs fair, stage-level bottleneck diagnostics distinguishing team execution gaps from upstream lead quality or external competitor moves.
- **Business & Strategy Analysts:** Needs verifiable SQL metric deltas, lagged cohort traces, and raw PostgreSQL row-level citations.

## Core Functional Requirements (V1)

1. **Equal Multi-Department Entry Points:** Investigate from Company Outcomes, Marketing, Sales, or Support & Onboarding through one unified operational spine.
2. **Department-Agnostic Plug-In Engine:** Driven by `BaseDepartmentModule`, `DepartmentRegistry`, and `config/metric_tree.yaml` so additional departments (Finance, Operations, Product, IT, HR) and industries (Banking, Telecom, Manufacturing) attach without modifying core code.
3. **Deterministic Math & Statistical Rigor:** SQL/Python own 100% of metrics, robust YoY/seasonal z-scores, two-proportion z-tests (Fisher exact fallback), and time-lagged cohort tracing.
4. **External Signal & Competitor Corroboration:** Tracks selectable competitors (`competitors` table) alongside `local_gcc_macro`, `global_macro`, and `competitor_move` signals with deterministic corroboration checks.
5. **Four-Tier Epistemic Discipline:** Claims are strictly classified as `confirmed_cause`, `contributing_factor`, `hypothesis`, or `unknown`—never arbitrary percentage attribution weights.
6. **Adversarial Verification & Database Grounding:** All cited entity IDs and numerical claims are programmatically verified against PostgreSQL and the frozen evidence bundle.
7. **Provider-Agnostic AI Layer:** Configurable for cached replay, local Ollama, OpenRouter, DeepSeek, OpenAI-compatible endpoints, Gemini, or Anthropic via `.env`.

## Explicit V1 Non-Goals

- Authentication, RBAC, multi-tenant billing, and SaaS subscription management.
- Unconstrained chatbot SQL wrappers or unverified free-text AI summaries.
- Individual employee surveillance scoring.
- Graph databases (Neo4j), dbt, Kubernetes, or Celery orchestration overhead.
