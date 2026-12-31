# Evaluation & Ablation Methodology — Business Decision Intelligence (BDI)

## Evaluation Boundary & Anti-Leakage Controls

Every scenario `S1–S12` carries an offline `data/generated/<scenario_id>/ground_truth.json` file containing `expected_anomaly`, `expected_root_causes`, `corroborated_signal_ids`, and `red_herring_signal_ids`.

- `ground_truth.json` is **never** loaded into PostgreSQL, **never** read by `backend/`, **never** included in any AI prompt, and **never** returned by FastAPI.
- External signals use opaque chronological IDs (`SIG-2025-001`, `SIG-2026-001`, `SIG-2026-002`) and neutral source URLs.
- All reason enums (`loss_reason`, `churn_reason`, `service_deliveries.delay_reason`, `defect_cause`, `incident_type`, `procurement_orders.delay_cause`, `blocker_type`) share one unified `snake_case` taxonomy across `BASELINE` and `S1–S12` with non-zero baseline shares.
- `S6` runs identically to `BASELINE` in Year 2 Summer (`2026-07-01` to `2026-08-31`) evaluated against Year 1 Summer (`2025-07-01` to `2025-08-31`).

## Scenario Suite (`S1–S12`)

| Scenario | Primary Condition | Expected Root Cause Code | Distractor Signal | Expected Alert |
| --- | --- | --- | --- | --- |
| `S1` | Sales rep response delay & proposal drop (`REP-03`, `REP-04`) | `sales_execution_slow_followup` | `SIG-2026-001` (UAE Enterprise competitor pricing) | `true` |
| `S2` | LinkedIn `CAM-02` flat media vs. collapsed ICP & MQL->SQL | `marketing_lead_quality_drop` | `SIG-2025-001` (Bahrain Enterprise feature launch) | `true` |
| `S3` | Onboarding ticket SLA/CSAT breakdown & 90-day early churn | `support_onboarding_sla_churn` | `SIG-2026-001` (GCC interest-rate macro headline) | `true` |
| `S4` | `COMP-ALPHA` Saudi Mid-Market pricing bundle & CRM spike | `competitor_pricing_pressure` | `SIG-2026-002` (UAE SMB regulatory update) | `true` |
| `S5` | Cross-region (`BH`/`SA`/`AE`) demand & lead contraction | `external_market_demand_shock` | `SIG-2026-002` (Saudi Enterprise promo event) | `true` |
| `S6` | Normal Summer 2026 GCC seasonal dip (baseline parity) | *(none)* | `SIG-2026-001` (UAE Enterprise pricing update) | `false` |
| `S7` | `AE Mid-Market` discount margin erosion & `SA Enterprise` AR collection stall | `finance_discount_margin_erosion`, `finance_ar_collection_stall` | `SIG-2026-001` (Bahrain SMB referral promo) | `true` |
| `S8` | `SA` fulfillment backlog & stockouts driving technical escalations and 90-day early churn | `operations_fulfillment_backlog` | `SIG-2026-001` (UAE Enterprise ERP feature launch) | `true` |
| `S9` | Aggregate desk capacity deficit (`Team-KSA`, `Support-BH`) driving uniform regional lag | `hr_team_capacity_deficit` | `SIG-2026-001` (UAE SMB interest-rate headline) | `true` |
| `S10` | `field_mobile` release defects & seat utilization drop + `gcc_api_gateway` latency & SLA credits (`SA`/`AE`) | `product_release_defect_spike`, `it_infrastructure_latency_outage` | `SIG-2026-001` (Bahrain SMB onboarding promo) | `true` |
| `S11` | `SUP-RIYADH-IOT` hardware lead-time slippage & unit cost inflation (`SA`) | `procurement_supplier_cost_slippage` | `SIG-2026-001` (UAE SMB trial promotion) | `true` |
| `S12` | `AE Enterprise` contract legal redline cycle, SLA breaches & compliance exceptions | `legal_contract_redline_bottleneck` | `SIG-2026-001` (Saudi SMB scheduling launch) | `true` |

## Latest Measured Benchmark Results

Generated from `eval/results/latest_benchmark.json`:

- **Provider Used:** `offline_deterministic` (`bdi-deterministic-3stage-v1`, `is_live_llm: false`)
- **Timestamp:** `2026-12-31T16:27:20.731163+00:00`

| Metric | Gate | `with_challenge` (Full 3-Stage) | `without_challenge` (Ablation) | Delta |
| --- | --- | --- | --- | --- |
| Root-Cause Recall (`S1–S5, S7–S12`) | `>= 85%` | **100.0%** | 100.0% | `0.0%` |
| Root-Cause Precision (`S1–S5, S7–S12`) | `>= 80%` | **100.0%** (`13/13`) | 100.0% (`13/13`) | `0.0%` |
| Citation Grounding Rate (`S1–S12`) | `100%` | **100.0%** (`95/95` IDs) | 100.0% (`95/95` IDs) | `0.0%` |
| Arithmetic Match Rate (`S1–S12`) | `100%` | **100.0%** (`47/47` metrics) | 100.0% (`47/47` metrics) | `0.0%` |
| Red-Herring Rejection (`S1–S12`) | `12 / 12` | **12 / 12 (100.0%)** | 12 / 12 (100.0%, not promoted; no `challenge_log`) | `0.0%` |
| `S6` False-Alarm Guard | Strict Pass | **Pass** (`false`) | Pass (`false`) | `0` |
| **All Hard Gates Passed** | — | **Yes** | Yes | — |

> **Transparency Note:** Artificial distractor claims (`other_unclassified`) and the forced `S6` false alarm were removed from offline Stage 1 so the ablation is un-rigged. After recalibrating the synthetic generator with isolated `seed_rng`, **both** `with_challenge` and `without_challenge` achieve `100.0%` recall/precision, `12/12` red-herring rejection, and `S6 PASS` in `offline_deterministic` mode (`0.0%` offline ablation delta across all metrics; `with_challenge` still emits the auditable 5-check `challenge_log`). Measuring generative Stage 2 challenge lift requires running `eval/run_benchmark.py` with a live LLM (`ENABLE_LIVE_LLM=true`), which automatically stamps `is_live_llm: true` inside `latest_benchmark.json`.

## Live Local Ollama Smoke Check Finding

A real end-to-end check against local Ollama (`http://127.0.0.1:11434`, `qwen3:4b-instruct`) surfaced an important local-inference constraint and drove two hardening improvements in `backend/app/ai/`:

1. Default Ollama `num_ctx` (`4096`) rejected the full structured prompt (`9,954` tokens with pretty-printed JSON). Updated `llm_client.py` to set `num_ctx: 16384` and serialize JSON schemas/bundles compactly (`separators=(",", ":")`).
2. After fixing the context overflow, `qwen3:4b-instruct` exceeded the `180s` per-stage timeout on local hardware (`ReadTimeout` at `181.1s`). For production 3-stage runs, use a GPU-hosted local model (`>= 14B`) or a fast hosted API (`deepseek/deepseek-chat`, `gemini-2.5-flash`, `claude-sonnet-4`).

## Re-Running Against Any Live LLM Provider

```powershell
# Local Ollama
.\.venv\Scripts\python.exe -m eval.run_benchmark --provider ollama --base-url http://localhost:11434 --model qwen2.5:14b --modes with_challenge without_challenge --write-cache

# OpenRouter / DeepSeek / OpenAI-compatible
$env:LLM_API_KEY="sk-..."
.\.venv\Scripts\python.exe -m eval.run_benchmark --provider openai_compatible --base-url https://openrouter.ai/api/v1 --model deepseek/deepseek-chat --modes with_challenge without_challenge --write-cache

# Google Gemini
$env:LLM_API_KEY="..."
.\.venv\Scripts\python.exe -m eval.run_benchmark --provider gemini --model gemini-2.5-flash --modes with_challenge without_challenge --write-cache
```
