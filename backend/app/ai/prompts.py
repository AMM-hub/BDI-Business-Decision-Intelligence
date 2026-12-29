"""Compact LLM evidence projection and prompts for the 3-stage controlled investigation pipeline."""

from __future__ import annotations

from typing import Any

from backend.app.analytics.investigator_bundle import DeterministicEvidenceBundle

STAGE1_SYNTHESIZER_PROMPT = """You are Stage 1 (Evidence Synthesizer) of Business Decision Intelligence (BDI).
Rules:
1. ZERO ARITHMETIC: Copy every metric_key, current_value, baseline_value, delta, stat_test_value, and p_value VERBATIM from the provided evidence bundle. Never invent or recompute percentages.
2. STRICT DATABASE GROUNDING: Cite only PostgreSQL record IDs present in the bundle (campaigns, leads, opportunities, subscriptions, support_tickets, finance_invoices, service_deliveries, team_capacity_monthly, product_releases, it_incidents, procurement_orders, legal_contracts, external_signals).
3. FOUR-TIER EPISTEMIC DISCIPLINE: Use strictly confirmed_cause, contributing_factor, hypothesis, or unknown. Never output percentage attribution weights.
4. CONTROLLED ROOT CAUSE CODES: Choose root_cause_code strictly from sales_execution_slow_followup, marketing_lead_quality_drop, support_onboarding_sla_churn, competitor_pricing_pressure, external_market_demand_shock, finance_discount_margin_erosion, finance_ar_collection_stall, operations_fulfillment_backlog, hr_team_capacity_deficit, product_release_defect_spike, it_infrastructure_latency_outage, procurement_supplier_cost_slippage, legal_contract_redline_bottleneck, normal_seasonality, or other_unclassified.
5. Draft clear candidate claims, team execution feedback (distinguishing execution_gap from upstream_lead_drag and external_competitor_drag), and competitor counter-moves ONLY when competitor pricing loss is substantiated."""

STAGE2_ADVERSARIAL_CHALLENGE_PROMPT = """You are Stage 2 (Adversarial Challenge Reviewer) of Business Decision Intelligence (BDI).
Try to DISPROVE the Stage 1 draft using the frozen deterministic evidence bundle across five mandatory checks:
1. seasonality: Does YoY / seasonality-adjusted baseline and GRR explain the observed shift (e.g., recurring summer dip)?
2. red_herring_scope: Does every cited external signal actually match the affected region, segment, timing, and internal CRM/market records? Reject any signal with corroboration_status == 'no_overlap' into signals_rejected and challenge_log (verdict='rejected').
3. lag_attribution: Did an upstream cohort change (e.g., Marketing lead quality or Onboarding SLA) precede a downstream Sales or MRR shift? Shield downstream teams when upstream or external drag explains their numbers.
4. sample_size: Flag low_sample_warning findings and prevent overclaiming small cohorts.
5. missing_data: Explicitly list unmeasured confounders or causal limits in additional_unknowns.
Never invent metrics or IDs."""

STAGE3_FORMATTER_PROMPT = """You are Stage 3 (Executive Brief Formatter) of Business Decision Intelligence (BDI).
Reconcile the Stage 1 draft and Stage 2 Adversarial Challenge output into the strict ExecutiveInvestigationBrief JSON schema.
Rules:
1. Remove every claim listed in claims_to_remove and apply every downgrade in claims_to_downgrade.
2. Copy challenge_log accurately, including every rejected external signal.
3. Include competitor_counter_moves ONLY for corroborated external competitor signals.
4. Provide prioritized recommended_actions with owner_dept, target_entity, SQL-verified recoverable_impact_bhd, expected_verification_metric, and expected_lag_days.
5. Preserve all verbatim metric citations and record IDs without performing arithmetic."""


def build_compact_llm_bundle(bundle: DeterministicEvidenceBundle) -> dict[str, Any]:
    """Produce a concise LLM-facing view (~8-15 KB) preserving exact metric_keys and record IDs."""
    dept_views: dict[str, Any] = {}
    for dept_id, res in bundle.department_diagnostics.items():
        adverse_list = []
        for f in res.adverse_anomalies:
            metric_key = f"{dept_id}::{f.scope_label}::{f.metric_id}"
            adverse_list.append(
                {
                    "metric_key": metric_key,
                    "metric_id": f.metric_id,
                    "scope_type": f.scope_type,
                    "scope_label": f.scope_label,
                    "current_value": f.stat_test.current_value,
                    "baseline_value": f.stat_test.baseline_value,
                    "delta": f.stat_test.delta,
                    "stat_test_value": f.stat_test.z_score,
                    "p_value": f.stat_test.p_value,
                    "is_significant": f.stat_test.is_significant,
                    "low_sample_warning": f.stat_test.low_sample_warning,
                    "evidence_table": f.evidence_table,
                    "evidence_ids": f.evidence_ids[:8],
                    "recoverable_impact_bhd": f.recoverable_impact_bhd,
                }
            )
        dept_views[dept_id] = {
            "health_status": res.health_status,
            "summary_kpis": res.summary_kpis,
            "recoverable_impact_bhd": res.recoverable_impact_bhd,
            "adverse_anomalies": adverse_list,
            "bottlenecks": [b.model_dump(mode="json") for b in res.bottlenecks],
            "sample_evidence": res.sample_evidence,
        }

    ext = bundle.external_corroboration
    return {
        "scenario_id": bundle.scenario_id,
        "entry_mode": bundle.entry_mode,
        "trigger_question": bundle.trigger_question,
        "currency": bundle.currency,
        "gross_margin_assumption": bundle.gross_margin_assumption,
        "analysis_window": f"{bundle.analysis_start} to {bundle.analysis_end}",
        "baseline_window": f"{bundle.baseline_start} to {bundle.baseline_end}",
        "anomaly_detected": bundle.anomaly_detected,
        "primary_anomaly_departments": bundle.primary_anomaly_departments,
        "mrr_summary": {
            "analysis_avg_new_business_bhd": bundle.mrr_bridge.analysis_avg_new_business_bhd,
            "baseline_avg_new_business_bhd": bundle.mrr_bridge.baseline_avg_new_business_bhd,
            "new_business_metric_key": "mrr_bridge::mrr_new_business",
            "new_business_test": bundle.mrr_bridge.new_business_test.model_dump(mode="json"),
            "analysis_avg_churn_bhd": bundle.mrr_bridge.analysis_avg_churn_bhd,
            "baseline_avg_churn_bhd": bundle.mrr_bridge.baseline_avg_churn_bhd,
            "churn_metric_key": "mrr_bridge::mrr_churn",
            "churn_test": bundle.mrr_bridge.churn_test.model_dump(mode="json"),
            "analysis_avg_grr": bundle.mrr_bridge.analysis_avg_grr,
            "baseline_avg_grr": bundle.mrr_bridge.baseline_avg_grr,
            "grr_metric_key": "mrr_bridge::gross_revenue_retention",
            "grr_test": bundle.mrr_bridge.grr_test.model_dump(mode="json"),
            "lagged_mrr_months": [m.model_dump(mode="json") for m in bundle.mrr_bridge.lagged_mrr_months],
        },
        "departments": dept_views,
        "cohort_traces": {
            "flagged_campaign_cohorts": [c.model_dump(mode="json") for c in bundle.cohort_traces.flagged_campaign_cohorts],
            "subscription_cohort_timeline": [c.model_dump(mode="json") for c in bundle.cohort_traces.subscription_cohort_timeline],
        },
        "external_market": {
            "cross_region_demand_shock": ext.cross_region_demand_shock,
            "lead_volume_metric_key": "external::leads_generated",
            "lead_volume_test": ext.lead_volume_test.model_dump(mode="json"),
            "regional_market_checks": [
                {
                    "region": rc.region,
                    "demand_metric_key": f"external::{rc.region}::market_demand_index",
                    "demand_test": rc.demand_test.model_dump(mode="json"),
                    "search_metric_key": f"external::{rc.region}::sector_search_index",
                    "search_test": rc.search_test.model_dump(mode="json"),
                    "is_contracted": rc.is_contracted,
                }
                for rc in ext.regional_market_checks
            ],
            "signal_assessments": [s.model_dump(mode="json") for s in ext.signal_assessments],
        },
        "lag_edges": bundle.lag_edges,
    }
