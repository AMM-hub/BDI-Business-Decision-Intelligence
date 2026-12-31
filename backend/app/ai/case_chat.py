"""PostgreSQL-grounded AI Case Analyst supporting multi-turn case Q&A.

Every metric figure is pulled directly from the deterministic evidence bundle and
every cited record ID is programmatically verified against PostgreSQL before returning.
Never reads ground_truth.json or invents arithmetic.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.ai.llm_client import LLMConfig, UniversalLLMClient
from backend.app.ai.pipeline import run_investigation_pipeline
from backend.app.ai.prompts import build_compact_llm_bundle
from backend.app.ai.verifier import _existing_ids_in_db
from backend.app.analytics.db import ALLOWED_EVIDENCE_TABLES, get_conn
from backend.app.analytics.investigator_bundle import (
    DeterministicEvidenceBundle,
    build_evidence_bundle,
)

CACHE_DIR = Path("backend/app/cache")

ChatEvidenceTier = Literal[
    "confirmed_cause",
    "contributing_factor",
    "normal_seasonality",
    "diagnostic_context",
    "out_of_scope",
]


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class CaseChatMetric(BaseModel):
    label: str
    current: str
    baseline: str
    delta: str
    stat: str | None = None


class CaseChatRecordRef(BaseModel):
    table: str
    ids: list[str]


class CaseChatDraft(BaseModel):
    answer: str
    evidence_tier: ChatEvidenceTier
    cited_metrics: list[CaseChatMetric] = Field(default_factory=list)
    cited_records: list[CaseChatRecordRef] = Field(default_factory=list)
    follow_up_prompts: list[str] = Field(default_factory=list)


class CaseChatResponse(BaseModel):
    scenario_id: str
    department_scope: str | None = None
    question: str
    answer: str
    evidence_tier: ChatEvidenceTier
    cited_metrics: list[CaseChatMetric] = Field(default_factory=list)
    cited_records: list[CaseChatRecordRef] = Field(default_factory=list)
    follow_up_prompts: list[str] = Field(default_factory=list)
    provider_used: str
    model_used: str
    is_live_llm: bool = False
    routing_mode: Literal["keyword_rules", "live_llm"] = "keyword_rules"
    verified_postgres: bool


CASE_CHAT_SYSTEM_PROMPT = """You are the BDI Case Analyst for a GCC enterprise Decision Intelligence platform (currency BHD, timezone Asia/Bahrain).
Answer the user's question strictly using the provided Frozen Deterministic Evidence Bundle, Verified Executive Brief, and conversation history.
Rules:
1. ZERO ARITHMETIC: Copy every metric figure verbatim from the evidence bundle. Never invent percentages or uncomputed totals.
2. STRICT DATABASE GROUNDING: Cite only record IDs that actually exist in the evidence bundle. Never reference disallowed or hidden tables.
3. EPISTEMIC DISCIPLINE: Clearly separate confirmed causes from rejected external distractors and normal seasonality.
4. Keep answers crisp, structured, executive-ready (short paragraphs and bullet points with bold labels), and include 3 sharp follow_up_prompts."""


def _fmt_bhd(val: float | int | None) -> str:
    if val is None:
        return "—"
    return f"BHD {float(val):,.0f}"


def _fmt_pct(val: float | None, digits: int = 1) -> str:
    if val is None:
        return "—"
    return f"{float(val) * 100:.{digits}f}%"


def _fmt_z(val: float | None) -> str | None:
    if val is None:
        return None
    return f"z={float(val):.2f}"


def _load_or_build_brief(scenario_id: str) -> dict[str, Any]:
    cache_path = CACHE_DIR / f"{scenario_id}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    brief, _ = run_investigation_pipeline(
        scenario_id,
        llm_config=LLMConfig(provider="offline_deterministic"),
    )
    return brief.model_dump(mode="json")


def _verify_record_refs(
    scenario_id: str,
    refs: list[CaseChatRecordRef],
) -> tuple[list[CaseChatRecordRef], bool]:
    """Verify every cited record ID against live PostgreSQL, stripping any invalid ID."""
    if not refs:
        return [], True

    cleaned: list[CaseChatRecordRef] = []
    all_valid = True
    with get_conn() as conn:
        for ref in refs:
            if ref.table not in ALLOWED_EVIDENCE_TABLES or not ref.ids:
                all_valid = False
                continue
            uniq_ids = list(dict.fromkeys(str(i) for i in ref.ids))
            found = _existing_ids_in_db(conn, scenario_id, ref.table, uniq_ids)
            verified_ids = [rid for rid in uniq_ids if rid in found]
            if len(verified_ids) != len(uniq_ids):
                all_valid = False
            if verified_ids:
                cleaned.append(CaseChatRecordRef(table=ref.table, ids=verified_ids))
    return cleaned, all_valid


def _build_follow_ups(bundle: DeterministicEvidenceBundle, topic: str) -> list[str]:
    """Generate scenario-agnostic follow-up prompts strictly from the live evidence bundle."""
    pool: list[str] = []
    for dept_id, diag in bundle.department_diagnostics.items():
        if diag.bottlenecks:
            labels = ", ".join(b.entity_label for b in diag.bottlenecks[:2])
            pool.append(f"Explain the {dept_id.replace('_', ' ')} anomaly affecting {labels}")
    for sig in bundle.external_corroboration.corroborated_signals[:1]:
        pool.append(f"Why was external signal {sig.signal_id} corroborated?")
    for sig in bundle.external_corroboration.uncorroborated_signals[:1]:
        pool.append(f"Why was external signal {sig.signal_id} rejected?")
    if not bundle.anomaly_detected:
        pool.append("Why was this window classified as within normal baseline thresholds?")
        pool.append("How did Gross Revenue Retention (GRR) perform vs. baseline?")
    pool.append("Draft an executive action plan with recoverable BHD impact")
    pool.append("Show regional demand and search index checks across active markets")
    pool = list(dict.fromkeys(pool))
    topic_l = topic.lower()
    filtered = [p for p in pool if topic_l not in p.lower()][:3]
    return filtered if len(filtered) == 3 else pool[:3]


def _answer_external_signals(
    bundle: DeterministicEvidenceBundle,
    brief: dict[str, Any],
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    ext = bundle.external_corroboration
    lines: list[str] = []
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    all_sig_ids: list[str] = []

    if ext.corroborated_signals:
        lines.append("**Corroborated External Signal(s):**")
        for s in ext.corroborated_signals:
            all_sig_ids.append(s.signal_id)
            lines.append(f"- **`{s.signal_id}` — {s.title}** (`{s.region}` · `{s.segment}` · {s.published_date}): {s.corroboration_reason}")
        tier: ChatEvidenceTier = "confirmed_cause"
    else:
        lines.append("**Corroborated External Signals:** None — no active headline matched internal scope, timing, and CRM/market records.")
        tier = "normal_seasonality" if not bundle.anomaly_detected else "diagnostic_context"

    if ext.uncorroborated_signals:
        lines.append("")
        lines.append("**Rejected / Uncorroborated Distractor Signal(s):**")
        for s in ext.uncorroborated_signals:
            all_sig_ids.append(s.signal_id)
            lines.append(f"- **`{s.signal_id}` — {s.title}** (`{s.region}` · `{s.segment}` · {s.published_date}): {s.corroboration_reason}")

    if all_sig_ids:
        refs.append(CaseChatRecordRef(table="external_signals", ids=all_sig_ids))

    if ext.cross_region_demand_shock or not bundle.anomaly_detected:
        lines.append("")
        reg_list = ", ".join(rc.region for rc in ext.regional_market_checks) or "Tracked Markets"
        lines.append(f"**Regional Market Demand Checks ({reg_list}):**")
        for rc in ext.regional_market_checks:
            status = "Contracted" if rc.is_contracted else "Normal"
            lines.append(
                f"- **{rc.region}** ({status}): demand index {rc.demand_test.baseline_value:.1f} → "
                f"{rc.demand_test.current_value:.1f} (z={rc.demand_test.z_score}), "
                f"search index {rc.search_test.baseline_value:.1f} → {rc.search_test.current_value:.1f}."
            )
            metrics.append(
                CaseChatMetric(
                    label=f"{rc.region} Demand Index",
                    current=f"{rc.demand_test.current_value:.1f}",
                    baseline=f"{rc.demand_test.baseline_value:.1f}",
                    delta=f"{rc.demand_test.delta:+.1f}",
                    stat=_fmt_z(rc.demand_test.z_score),
                )
            )
    else:
        metrics.append(
            CaseChatMetric(
                label="Daily Lead Volume",
                current=f"{ext.lead_volume_test.current_value:.1f}",
                baseline=f"{ext.lead_volume_test.baseline_value:.1f}",
                delta=f"{ext.lead_volume_test.delta:+.1f}",
                stat=_fmt_z(ext.lead_volume_test.z_score),
            )
        )

    counter_moves = brief.get("competitor_counter_moves") or []
    if counter_moves:
        lines.append("")
        lines.append("**Recommended Competitor Counter-Strategy:**")
        for cm in counter_moves:
            lines.append(
                f"- **`{cm['competitor_id']}`** ({cm['affected_region']} · {cm['affected_segment']}, "
                f"corroborated loss share {_fmt_pct(cm.get('corroborated_loss_share'))}): {cm['counter_strategy']} "
                f"(Owner: `{cm['owner_dept']}`, verify via `{cm['verification_kpi']}`)."
            )
            refs.append(CaseChatRecordRef(table="competitors", ids=[cm["competitor_id"]]))

    return "\n".join(lines), tier, metrics[:4], refs


def _answer_sales(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    sales = bundle.department_diagnostics.get("sales")
    if not sales:
        return "Sales department pack is not registered in this run.", "diagnostic_context", [], []

    kpis = sales.summary_kpis
    lines: list[str] = [
        f"**Sales Funnel & Execution Status:** `{sales.health_status.upper()}` "
        f"(Closed Opps: {kpis.get('closed_opps')}, Overall Win Rate: {_fmt_pct(kpis.get('overall_win_rate'))}, "
        f"Proposal→Win: {_fmt_pct(kpis.get('proposal_to_win_rate'))}, Median First Response: {kpis.get('median_first_response_hours')}h, "
        f"P90: {kpis.get('p90_first_response_hours')}h)."
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if sales.bottlenecks else "diagnostic_context"

    exec_reps = [b for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "execution_gap"]
    ext_rs = [b for b in sales.bottlenecks if b.entity_type == "region_segment" and b.classification == "external_competitor_drag"]
    ext_reps = [b for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "external_competitor_drag"]

    if exec_reps:
        lines.append("")
        lines.append("**Controllable Execution Bottlenecks (Internal):**")
        opp_ids: list[str] = []
        for bn in exec_reps:
            lines.append(
                f"- **`{bn.entity_id}`**: median response jumped {bn.metrics.get('baseline_med_resp_hrs')}h → "
                f"**{bn.metrics.get('med_resp_hrs')}h** (P90 {bn.metrics.get('p90_resp_hrs')}h), proposal-to-win fell "
                f"{_fmt_pct(bn.metrics.get('baseline_proposal_to_win_rate'))} → **{_fmt_pct(bn.metrics.get('proposal_to_win_rate'))}**, "
                f"slow follow-up loss share **{_fmt_pct(bn.metrics.get('slow_follow_up_loss_share'))}**. "
                f"Assigned lead ICP stayed healthy at **{bn.metrics.get('assigned_lead_avg_icp')}**, isolating rep execution "
                f"(recoverable ARR: {_fmt_bhd(bn.recoverable_bhd)})."
            )
            opp_ids.extend(bn.evidence_ids[:4])
            mk_pw = f"sales::{bn.entity_id}::proposal_to_win_rate"
            if mk_pw in bundle.metric_index:
                st = bundle.metric_index[mk_pw]
                metrics.append(
                    CaseChatMetric(
                        label=f"{bn.entity_id} Prop→Win",
                        current=_fmt_pct(st["current_value"]),
                        baseline=_fmt_pct(st["baseline_value"]),
                        delta=f"{st['delta'] * 100:+.1f}pp",
                        stat=_fmt_z(st.get("z_score")),
                    )
                )
            mk_rs = f"sales::{bn.entity_id}::median_first_response_hours"
            if mk_rs in bundle.metric_index:
                st = bundle.metric_index[mk_rs]
                metrics.append(
                    CaseChatMetric(
                        label=f"{bn.entity_id} Med Resp",
                        current=f"{st['current_value']:.1f}h",
                        baseline=f"{st['baseline_value']:.1f}h",
                        delta=f"{st['delta']:+.1f}h",
                        stat=_fmt_z(st.get("z_score")),
                    )
                )
        if opp_ids:
            refs.append(CaseChatRecordRef(table="opportunities", ids=list(dict.fromkeys(opp_ids))[:8]))

    if ext_rs:
        lines.append("")
        lines.append("**External Competitor Pricing Drag (Not Rep Follow-Up Failure):**")
        opp_ids = []
        for bn in ext_rs:
            lines.append(
                f"- **`{bn.entity_label}`**: overall win rate dropped {_fmt_pct(bn.metrics.get('baseline_overall_win_rate'))} → "
                f"**{_fmt_pct(bn.metrics.get('overall_win_rate'))}** while `competitor_pricing` loss share surged "
                f"{_fmt_pct(bn.metrics.get('baseline_competitor_pricing_loss_share'))} → "
                f"**{_fmt_pct(bn.metrics.get('competitor_pricing_loss_share'))}** across {bn.metrics.get('closed_opps')} closed deals "
                f"(ARR at risk: {_fmt_bhd(bn.recoverable_bhd)})."
            )
            opp_ids.extend(bn.evidence_ids[:6])
            scope = f"{bn.metrics['region']} {bn.metrics['segment']}"
            for mid, label in (("overall_win_rate", f"{scope} Win Rate"), ("competitor_mention_loss_share", f"{scope} Comp Loss")):
                mk = f"sales::{scope}::{mid}"
                if mk in bundle.metric_index:
                    st = bundle.metric_index[mk]
                    metrics.append(
                        CaseChatMetric(
                            label=label,
                            current=_fmt_pct(st["current_value"]),
                            baseline=_fmt_pct(st["baseline_value"]),
                            delta=f"{st['delta'] * 100:+.1f}pp",
                            stat=_fmt_z(st.get("z_score")),
                        )
                    )
        if ext_reps:
            rep_names = ", ".join(b.entity_id for b in ext_reps)
            resp_sample = ext_reps[0].metrics.get("med_resp_hrs")
            lines.append(
                f"- **Fairness Protection:** Reps `{rep_names}` kept normal response times (~{resp_sample}h) and healthy lead ICP; "
                "lower close rates reflect corroborated regional competitor pricing rather than execution neglect."
            )
        if opp_ids:
            refs.append(CaseChatRecordRef(table="opportunities", ids=list(dict.fromkeys(opp_ids))[:8]))

    if not sales.bottlenecks:
        lines.append("")
        lines.append(
            "**Clearance Check:** Zero Sales rep or segment bottlenecks triggered. Rep response speed, stage-event conversions, "
            "and loss reason shares stayed within historical baselines — Sales is not the primary driver of variance in this scenario."
        )
        sample_opps = sales.sample_evidence.get("opportunities") or []
        if sample_opps:
            refs.append(CaseChatRecordRef(table="opportunities", ids=sample_opps[:6]))
        metrics.append(
            CaseChatMetric(
                label="Overall Win Rate",
                current=_fmt_pct(kpis.get("overall_win_rate")),
                baseline="Healthy",
                delta="In Range",
                stat=None,
            )
        )
        metrics.append(
            CaseChatMetric(
                label="Median First Response",
                current=f"{kpis.get('median_first_response_hours')}h",
                baseline="Healthy",
                delta="In Range",
                stat=None,
            )
        )

    return "\n".join(lines), tier, metrics[:4], refs


def _answer_marketing(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    mkt = bundle.department_diagnostics.get("marketing")
    if not mkt:
        return "Marketing department pack is not registered in this run.", "diagnostic_context", [], []

    kpis = mkt.summary_kpis
    lines: list[str] = [
        f"**Marketing Status:** `{mkt.health_status.upper()}` "
        f"(Spend: {_fmt_bhd(kpis.get('spend_bhd'))}, Leads: {kpis.get('leads_generated')}, Avg ICP: {kpis.get('avg_icp_score')}, "
        f"Event-based MQL→SQL: {_fmt_pct(kpis.get('mql_to_sql_rate'))}, "
        f"Booked New ARR / Spend: {kpis.get('booked_new_arr_to_spend')}x — non-recognized ROAS, "
        f"CAC Payback: {kpis.get('cac_payback_months')}m at {kpis.get('gross_margin_assumption')} gross margin)."
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if mkt.bottlenecks else "diagnostic_context"

    if mkt.bottlenecks:
        lines.append("")
        lines.append("**Media-vs-Quality Divergence Detected:**")
        for bn in mkt.bottlenecks:
            lines.append(
                f"- **`{bn.entity_label}`**: media spend ({_fmt_bhd(bn.metrics.get('spend_bhd'))}) and clicks "
                f"({bn.metrics.get('clicks'):,}) remained statistically stable (`media_stable={bn.metrics.get('media_stable')}`), "
                f"while avg ICP fit dropped {bn.metrics.get('baseline_avg_icp_score')} → **{bn.metrics.get('avg_icp_score')}** "
                f"and MQL→SQL collapsed {_fmt_pct(bn.metrics.get('baseline_mql_to_sql_rate'))} → "
                f"**{_fmt_pct(bn.metrics.get('mql_to_sql_rate'))}** (estimated recoverable ARR: {_fmt_bhd(bn.recoverable_bhd)})."
            )
            refs.append(CaseChatRecordRef(table="campaigns", ids=[bn.entity_id]))
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="leads", ids=bn.evidence_ids[:6]))
            scope = next((f.scope_label for f in mkt.adverse_anomalies if f.scope_label.startswith(bn.entity_id)), "")
            for mid, label, is_pct in (("avg_icp_score", f"{bn.entity_id} Avg ICP", False), ("mql_to_sql_rate", f"{bn.entity_id} MQL→SQL", True)):
                mk = f"marketing::{scope}::{mid}"
                if mk in bundle.metric_index:
                    st = bundle.metric_index[mk]
                    metrics.append(
                        CaseChatMetric(
                            label=label,
                            current=_fmt_pct(st["current_value"]) if is_pct else f"{st['current_value']:.1f}",
                            baseline=_fmt_pct(st["baseline_value"]) if is_pct else f"{st['baseline_value']:.1f}",
                            delta=f"{st['delta'] * 100:+.1f}pp" if is_pct else f"{st['delta']:+.1f}",
                            stat=_fmt_z(st.get("z_score")),
                        )
                    )
        if bundle.cohort_traces.flagged_campaign_cohorts:
            lines.append("")
            lines.append("**Lagged Cohort Impact (`T-3` to `T0`):**")
            for c in bundle.cohort_traces.flagged_campaign_cohorts[-4:]:
                lines.append(
                    f"- Cohort **{c.cohort_month}** (`{c.entity_scope}`): {c.leads_count} leads, ICP {c.avg_icp_score}, "
                    f"MQL→SQL {_fmt_pct(c.mql_to_sql_rate)}, Pipeline {_fmt_bhd(c.pipeline_acv_bhd)}, Won ARR {_fmt_bhd(c.won_acv_bhd)}."
                )
    else:
        lines.append("")
        lines.append(
            "**Clearance Check:** No campaign exhibited media-vs-quality divergence. "
            "Media spend, ICP fit scores, and event-based MQL→SQL conversion remained statistically aligned with baseline."
        )
        metrics.append(
            CaseChatMetric(
                label="MQL→SQL Rate",
                current=_fmt_pct(kpis.get("mql_to_sql_rate")),
                baseline="Healthy",
                delta="In Range",
                stat=None,
            )
        )
        metrics.append(
            CaseChatMetric(
                label="Booked ARR / Spend",
                current=f"{kpis.get('booked_new_arr_to_spend')}x",
                baseline="Non-GAAP ROAS",
                delta="—",
                stat=None,
            )
        )

    return "\n".join(lines), tier, metrics[:4], refs


def _answer_support(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    sup = bundle.department_diagnostics.get("support")
    if not sup:
        return "Support department pack is not registered in this run.", "diagnostic_context", [], []

    kpis = sup.summary_kpis
    lines: list[str] = [
        f"**Support & Onboarding Status:** `{sup.health_status.upper()}` "
        f"(Tickets: {kpis.get('ticket_volume')}, Onboarding SLA Breach: {_fmt_pct(kpis.get('onboarding_sla_breach_rate'))}, "
        f"Onboarding Med Resolution: {kpis.get('onboarding_median_resolution_hours')}h, "
        f"Onboarding CSAT: {kpis.get('onboarding_csat')}, "
        f"Matured 90d Early Churn: {_fmt_pct(kpis.get('early_90d_churn_rate'))})."
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if sup.bottlenecks else "diagnostic_context"

    if sup.bottlenecks:
        lines.append("")
        lines.append("**Onboarding Breakdown Linked to Early Cohort Churn:**")
        for bn in sup.bottlenecks:
            lines.append(
                f"- **`{bn.entity_label}`**: SLA breach surged to **{_fmt_pct(bn.metrics.get('onboarding_sla_breach_rate'))}**, "
                f"CSAT dropped to **{bn.metrics.get('onboarding_csat')}**, and 90-day early churn climbed "
                f"{_fmt_pct(bn.metrics.get('baseline_early_90d_churn_rate'))} → **{_fmt_pct(bn.metrics.get('early_90d_churn_rate'))}** "
                f"({bn.metrics.get('early_90d_churned_subs')} churned subscriptions). "
                f"Breached accounts churned at **{_fmt_pct(bn.metrics.get('breached_cohort_churn_rate'))}** vs. "
                f"{_fmt_pct(bn.metrics.get('clean_cohort_churn_rate'))} for clean onboarding cohorts "
                f"(estimated annualized attrition impact: {_fmt_bhd(bn.recoverable_bhd)})."
            )
            for f in sup.adverse_anomalies[:4]:
                st = f.stat_test
                is_pct = "rate" in f.metric_id or "lift" in f.metric_id
                metrics.append(
                    CaseChatMetric(
                        label=f.display_name,
                        current=_fmt_pct(st.current_value) if is_pct else f"{st.current_value:.2f}",
                        baseline=_fmt_pct(st.baseline_value) if is_pct else f"{st.baseline_value:.2f}",
                        delta=f"{st.delta * 100:+.1f}pp" if is_pct else f"{st.delta:+.2f}",
                        stat=_fmt_z(st.z_score),
                    )
                )
        tkt_ids = sup.sample_evidence.get("support_tickets", [])[:6]
        sub_ids = sup.sample_evidence.get("subscriptions", [])[:6]
        if tkt_ids:
            refs.append(CaseChatRecordRef(table="support_tickets", ids=tkt_ids))
        if sub_ids:
            refs.append(CaseChatRecordRef(table="subscriptions", ids=sub_ids))
    else:
        grr = bundle.mrr_bridge.grr_test
        lines.append("")
        lines.append(
            f"**Clearance Check:** Onboarding SLA breaches, resolution times, CSAT, and 90-day early churn stayed within "
            f"normal baselines. Monthly Gross Revenue Retention (GRR) averaged **{_fmt_pct(bundle.mrr_bridge.analysis_avg_grr, 2)}** "
            f"(baseline {_fmt_pct(bundle.mrr_bridge.baseline_avg_grr, 2)}, z={grr.z_score})."
        )
        metrics.append(
            CaseChatMetric(
                label="Monthly GRR",
                current=_fmt_pct(bundle.mrr_bridge.analysis_avg_grr, 2),
                baseline=_fmt_pct(bundle.mrr_bridge.baseline_avg_grr, 2),
                delta=f"{grr.delta * 100:+.2f}pp",
                stat=_fmt_z(grr.z_score),
            )
        )

    return "\n".join(lines), tier, metrics[:4], refs


def _answer_actions(
    bundle: DeterministicEvidenceBundle,
    brief: dict[str, Any],
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    actions = brief.get("recommended_actions") or []
    claims = brief.get("claims") or []
    total_rec = sum(float(c.get("recoverable_impact_bhd") or 0.0) for c in claims) if brief.get("anomaly_confirmed") else 0.0

    lines: list[str] = [
        f"**Executive Action Summary — `{bundle.scenario_id}`** "
        f"({('Incident Confirmed' if brief.get('anomaly_confirmed') else 'No Incident — Maintain Operating Plan')}):"
    ]
    if total_rec > 0:
        lines.append(f"- **Total Quantified Recoverable / At-Risk ARR:** **{_fmt_bhd(total_rec)}**")

    for act in actions:
        imp = f" | Recoverable: {_fmt_bhd(act.get('recoverable_impact_bhd'))}" if act.get("recoverable_impact_bhd") else ""
        lines.append(
            f"- **[{str(act.get('priority', '')).upper()}] `{act.get('owner_dept')}` → {act.get('target_entity')}**: "
            f"{act.get('action')} *(Verify via `{act.get('expected_verification_metric')}` in ~{act.get('expected_lag_days')}d{imp})*"
        )

    refs: list[CaseChatRecordRef] = []
    for c in claims[:1]:
        for rc in c.get("record_citations") or []:
            refs.append(CaseChatRecordRef(table=rc["table"], ids=rc["ids"][:6]))

    metrics = [
        CaseChatMetric(
            label="Avg New Business MRR",
            current=_fmt_bhd(bundle.mrr_bridge.analysis_avg_new_business_bhd),
            baseline=_fmt_bhd(bundle.mrr_bridge.baseline_avg_new_business_bhd),
            delta=f"{bundle.mrr_bridge.new_business_mean_delta_bhd:+,.0f} BHD",
            stat=_fmt_z(bundle.mrr_bridge.new_business_test.z_score),
        ),
        CaseChatMetric(
            label="Recoverable ARR Impact",
            current=_fmt_bhd(total_rec),
            baseline="BHD 0",
            delta=f"+{_fmt_bhd(total_rec)}" if total_rec > 0 else "BHD 0",
            stat=None,
        ),
    ]
    tier: ChatEvidenceTier = "confirmed_cause" if brief.get("anomaly_confirmed") else "normal_seasonality"
    return "\n".join(lines), tier, metrics, refs


def _answer_finance(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    fin = bundle.department_diagnostics.get("finance")
    if not fin:
        return "Finance diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = fin.summary_kpis
    lines = [
        f"**Finance, Margin & AR Summary (`{bundle.scenario_id}` — Status: `{fin.health_status.upper()}`):**",
        f"- **Recognized Revenue:** {_fmt_bhd(kpis.get('recognized_revenue_bhd'))} | **Gross Profit:** {_fmt_bhd(kpis.get('gross_profit_bhd'))} | **Gross Margin:** {kpis.get('gross_margin_pct')}%",
        f"- **Avg Discount:** {kpis.get('avg_discount_pct')}% | **DSO:** {kpis.get('dso_days')}d | **AR Overdue 60d+:** {_fmt_pct(kpis.get('ar_overdue_60d_pct'))} ({_fmt_bhd(kpis.get('overdue_60d_bhd'))})",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if fin.bottlenecks else "diagnostic_context"
    if fin.bottlenecks:
        lines.append("")
        lines.append("**Detected Finance & Working-Capital Bottlenecks:**")
        for bn in fin.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="finance_invoices", ids=bn.evidence_ids[:6]))
        for f in fin.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.2f}",
                    baseline=f"{st.baseline_value:.2f}",
                    delta=f"{st.delta:+.2f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Discounting, realized gross margin, DSO, and AR aging stayed within baseline control bands.")
        metrics.append(
            CaseChatMetric(
                label="Gross Margin %",
                current=f"{kpis.get('gross_margin_pct')}%",
                baseline=f"{bundle.gross_margin_assumption * 100:.1f}% (assumed)",
                delta="—",
                stat=None,
            )
        )
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_operations(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    ops = bundle.department_diagnostics.get("operations")
    if not ops:
        return "Operations diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = ops.summary_kpis
    lines = [
        f"**Operations & Fulfillment Summary (`{bundle.scenario_id}` — Status: `{ops.health_status.upper()}`):**",
        f"- **Deliveries:** {kpis.get('delivery_volume')} | **On-Time Rate:** {_fmt_pct(kpis.get('on_time_delivery_rate'))} | **Delay Rate:** {_fmt_pct(kpis.get('stockout_or_delay_rate'))}",
        f"- **Median Fulfillment Cycle:** {kpis.get('median_fulfillment_days')}d | **Delayed-Cohort 90d Churn:** {_fmt_pct(kpis.get('delayed_delivery_early_churn_rate'))}",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if ops.bottlenecks else "diagnostic_context"
    if ops.bottlenecks:
        lines.append("")
        lines.append("**Fulfillment Bottlenecks Linked to Downstream Churn:**")
        for bn in ops.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
        del_ids = ops.sample_evidence.get("service_deliveries", [])[:6]
        sub_ids = ops.sample_evidence.get("subscriptions", [])[:6]
        if del_ids:
            refs.append(CaseChatRecordRef(table="service_deliveries", ids=del_ids))
        if sub_ids:
            refs.append(CaseChatRecordRef(table="subscriptions", ids=sub_ids))
        for f in ops.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.3f}",
                    baseline=f"{st.baseline_value:.3f}",
                    delta=f"{st.delta:+.3f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Regional delivery SLAs and fulfillment cycle times remained within historical baselines.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_hr_capacity(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    hr = bundle.department_diagnostics.get("hr_capacity")
    if not hr:
        return "HR Workforce Capacity diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = hr.summary_kpis
    lines = [
        f"**HR & Workforce Capacity Summary (`{bundle.scenario_id}` — Status: `{hr.health_status.upper()}`):**",
        f"- **Vacancy Rate:** {_fmt_pct(kpis.get('vacancy_rate'))} | **Active/Planned Ratio:** {_fmt_pct(kpis.get('active_vs_planned_headcount_ratio'))} | **Workload/Capacity:** {kpis.get('workload_to_capacity_ratio')}x",
        "- *Governance:* Strictly aggregate regional desk/team metrics — zero individual employee surveillance.",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if hr.bottlenecks else "diagnostic_context"
    if hr.bottlenecks:
        lines.append("")
        lines.append("**Understaffed Regional Desks:**")
        for bn in hr.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="team_capacity_monthly", ids=bn.evidence_ids[:4]))
        for f in hr.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.3f}",
                    baseline=f"{st.baseline_value:.3f}",
                    delta=f"{st.delta:+.3f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Desk vacancies and utilization stayed balanced across all GCC teams.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_product(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    prd = bundle.department_diagnostics.get("product")
    if not prd:
        return "Product & Engineering diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = prd.summary_kpis
    lines = [
        f"**Product & Engineering Summary (`{bundle.scenario_id}` — Status: `{prd.health_status.upper()}`):**",
        f"- **Releases:** {kpis.get('total_releases')} | **Defect Rate:** {kpis.get('release_defect_rate_pct')}% | **Active Seat Utilization:** {kpis.get('active_seat_utilization_pct')}% | **Bug MTTR:** {kpis.get('bug_mttr_hours')}h",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if prd.bottlenecks else "diagnostic_context"
    if prd.bottlenecks:
        lines.append("")
        lines.append("**Defective Release Cohorts:**")
        for bn in prd.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="product_releases", ids=bn.evidence_ids[:4]))
        for f in prd.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.2f}",
                    baseline=f"{st.baseline_value:.2f}",
                    delta=f"{st.delta:+.2f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Weekly release defect rates and seat utilization remained within baseline control bands.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_it_infra(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    itd = bundle.department_diagnostics.get("it_infra")
    if not itd:
        return "IT & Infrastructure diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = itd.summary_kpis
    lines = [
        f"**IT & Infrastructure Summary (`{bundle.scenario_id}` — Status: `{itd.health_status.upper()}`):**",
        f"- **Incidents:** {kpis.get('incident_count')} | **API P95 Latency:** {kpis.get('api_p95_latency_ms')}ms | **SLA Breach Rate:** {_fmt_pct(kpis.get('it_sla_breach_rate'))} | **SLA Credits:** {_fmt_bhd(kpis.get('it_sla_credit_bhd'))}",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if itd.bottlenecks else "diagnostic_context"
    if itd.bottlenecks:
        lines.append("")
        lines.append("**Degraded Infrastructure Services:**")
        for bn in itd.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="it_incidents", ids=bn.evidence_ids[:4]))
        for f in itd.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.2f}",
                    baseline=f"{st.baseline_value:.2f}",
                    delta=f"{st.delta:+.2f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Regional API latency and SLA breach rates remained within healthy baselines.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_procurement(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    prc = bundle.department_diagnostics.get("procurement")
    if not prc:
        return "Procurement diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = prc.summary_kpis
    lines = [
        f"**Procurement & Vendor Management Summary (`{bundle.scenario_id}` — Status: `{prc.health_status.upper()}`):**",
        f"- **POs:** {kpis.get('po_count')} | **Vendor On-Time Rate:** {_fmt_pct(kpis.get('vendor_on_time_rate'))} | **Avg Lead Time:** {kpis.get('vendor_lead_time_days')}d | **Cost Overrun:** {_fmt_bhd(kpis.get('procurement_cost_overrun_bhd'))}",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if prc.bottlenecks else "diagnostic_context"
    if prc.bottlenecks:
        lines.append("")
        lines.append("**Supplier Slippage & Unit Cost Inflation:**")
        for bn in prc.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="procurement_orders", ids=bn.evidence_ids[:6]))
        for f in prc.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.2f}",
                    baseline=f"{st.baseline_value:.2f}",
                    delta=f"{st.delta:+.2f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Supplier PO lead times and unit costs remained within historical control bounds.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_legal_compliance(
    bundle: DeterministicEvidenceBundle,
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    lgl = bundle.department_diagnostics.get("legal_compliance")
    if not lgl:
        return "Legal & Compliance diagnostics are not registered for this scenario.", "diagnostic_context", [], []
    kpis = lgl.summary_kpis
    lines = [
        f"**Legal, Risk & Compliance Summary (`{bundle.scenario_id}` — Status: `{lgl.health_status.upper()}`):**",
        f"- **Contracts:** {kpis.get('contract_count')} | **Median Redline Cycle:** {kpis.get('legal_redline_cycle_days')}d | **SLA Breach Rate:** {_fmt_pct(kpis.get('legal_sla_breach_rate'))} | **Blocked ACV:** {_fmt_bhd(kpis.get('legal_blocked_acv_bhd'))}",
    ]
    metrics: list[CaseChatMetric] = []
    refs: list[CaseChatRecordRef] = []
    tier: ChatEvidenceTier = "confirmed_cause" if lgl.bottlenecks else "diagnostic_context"
    if lgl.bottlenecks:
        lines.append("")
        lines.append("**Contract Redline Bottlenecks:**")
        for bn in lgl.bottlenecks:
            lines.append(f"- **`{bn.entity_label}`**: {bn.summary}")
            if bn.evidence_ids:
                refs.append(CaseChatRecordRef(table="legal_contracts", ids=bn.evidence_ids[:6]))
        for f in lgl.adverse_anomalies[:4]:
            st = f.stat_test
            metrics.append(
                CaseChatMetric(
                    label=f"{f.scope_label} {f.display_name}",
                    current=f"{st.current_value:.2f}",
                    baseline=f"{st.baseline_value:.2f}",
                    delta=f"{st.delta:+.2f}",
                    stat=_fmt_z(st.z_score),
                )
            )
    else:
        lines.append("")
        lines.append("**Clearance Check:** Legal contract review turnarounds and compliance exception rates stayed normal.")
    return "\n".join(lines), tier, metrics[:4], refs


def _answer_overview(
    bundle: DeterministicEvidenceBundle,
    brief: dict[str, Any],
) -> tuple[str, ChatEvidenceTier, list[CaseChatMetric], list[CaseChatRecordRef]]:
    mrr = bundle.mrr_bridge
    lines: list[str] = []
    metrics: list[CaseChatMetric] = [
        CaseChatMetric(
            label="Avg New Business MRR",
            current=_fmt_bhd(mrr.analysis_avg_new_business_bhd),
            baseline=_fmt_bhd(mrr.baseline_avg_new_business_bhd),
            delta=f"{mrr.new_business_mean_delta_bhd:+,.0f} BHD",
            stat=_fmt_z(mrr.new_business_test.z_score),
        ),
        CaseChatMetric(
            label="Monthly GRR",
            current=_fmt_pct(mrr.analysis_avg_grr, 2),
            baseline=_fmt_pct(mrr.baseline_avg_grr, 2),
            delta=f"{mrr.grr_test.delta * 100:+.2f}pp",
            stat=_fmt_z(mrr.grr_test.z_score),
        ),
    ]
    refs: list[CaseChatRecordRef] = []

    if not bundle.anomaly_detected:
        lines.append(
            f"**Verdict: Normal GCC Summer Seasonality (`{bundle.analysis_start}` to `{bundle.analysis_end}` vs. prior year)**"
        )
        lines.append("")
        lines.append(brief.get("headline_summary", ""))
        lines.append("")
        lines.append(
            f"- **Zero Internal Faults:** All {len(bundle.department_diagnostics)} active departments cleared statistical thresholds.\n"
            f"- **Retention Stable:** Monthly GRR averaged **{_fmt_pct(mrr.analysis_avg_grr, 2)}** vs. {_fmt_pct(mrr.baseline_avg_grr, 2)} in Summer 2025."
        )
        for s in bundle.external_corroboration.uncorroborated_signals:
            lines.append(f"- **Rejected Distractor (`{s.signal_id}`):** {s.corroboration_reason}")
            refs.append(CaseChatRecordRef(table="external_signals", ids=[s.signal_id]))
        return "\n".join(lines), "normal_seasonality", metrics, refs

    lines.append(
        f"**Verdict: Incident Confirmed in `{', '.join(bundle.primary_anomaly_departments)}` "
        f"(`{bundle.analysis_start}` to `{bundle.analysis_end}`)**"
    )
    lines.append("")
    for c in brief.get("claims") or []:
        lines.append(f"- **`{c['evidence_tier'].upper()}` ({c['root_cause_code']}):** {c['statement']}")
        for rc in c.get("record_citations") or []:
            refs.append(CaseChatRecordRef(table=rc["table"], ids=rc["ids"][:6]))
    rejected = [ch for ch in (brief.get("challenge_log") or []) if ch.get("verdict") == "rejected" and ch.get("check_category") == "red_herring_scope"]
    if rejected:
        lines.append("")
        lines.append("**Explicitly Rejected Distractor Signal(s):**")
        for ch in rejected:
            lines.append(f"- **`{ch['signal_or_entity_ref']}`**: {ch['evidence_reason']}")

    return "\n".join(lines), "confirmed_cause", metrics, refs


def answer_case_question(
    scenario_id: str,
    question: str,
    *,
    department_scope: str | None = None,
    history: list[dict[str, str]] | None = None,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> CaseChatResponse:
    """Answer a free-text question about a specific scenario using PostgreSQL-grounded evidence."""
    clean_q = question.strip()
    bundle = build_evidence_bundle(scenario_id)
    brief = _load_or_build_brief(scenario_id)

    effective_provider = (provider or os.getenv("LLM_PROVIDER") or "offline_deterministic").strip().lower()
    if effective_provider == "cache":
        effective_provider = "offline_deterministic"

    if effective_provider != "offline_deterministic":
        cfg = LLMConfig.from_env(provider=effective_provider, model=model, base_url=base_url)
        client = UniversalLLMClient(cfg)
        compact = build_compact_llm_bundle(bundle)
        history_block = json.dumps((history or [])[-6:], separators=(",", ":"))
        user_prompt = (
            f"Active department view: {department_scope or 'executive_overview'}\n"
            f"Recent conversation history: {history_block}\n"
            f"User question: {clean_q}\n\n"
            f"Verified Executive Brief: {json.dumps(brief, separators=(',', ':'))}\n\n"
            f"Frozen Deterministic Evidence Bundle: {json.dumps(compact, separators=(',', ':'))}"
        )
        draft = client.complete_structured(CASE_CHAT_SYSTEM_PROMPT, user_prompt, CaseChatDraft)
        verified_refs, verified_ok = _verify_record_refs(scenario_id, draft.cited_records)
        return CaseChatResponse(
            scenario_id=scenario_id,
            department_scope=department_scope,
            question=clean_q,
            answer=draft.answer,
            evidence_tier=draft.evidence_tier,
            cited_metrics=draft.cited_metrics[:4],
            cited_records=verified_refs,
            follow_up_prompts=draft.follow_up_prompts[:3] or _build_follow_ups(bundle, clean_q),
            provider_used=cfg.provider,
            model_used=cfg.model,
            is_live_llm=True,
            routing_mode="live_llm",
            verified_postgres=verified_ok,
        )

    # Offline keyword-based routing over the frozen evidence bundle (no LLM).
    ql = clean_q.lower()
    scope = (department_scope or "").strip().lower() or None

    # Dynamically collect entity IDs and competitor/signal tokens from the live bundle.
    dyn_dept_tokens: dict[str, set[str]] = {}
    for dept_id, diag in bundle.department_diagnostics.items():
        toks = dyn_dept_tokens.setdefault(dept_id, set())
        for bn in diag.bottlenecks:
            if bn.entity_id and len(bn.entity_id) >= 3:
                toks.add(bn.entity_id.lower())
            for mk in ("team", "channel", "supplier_name", "module_name", "service_name"):
                val = bn.metrics.get(mk)
                if val and len(str(val)) >= 3:
                    toks.add(str(val).lower())
    ext_tokens: set[str] = set()
    for comp in bundle.external_corroboration.competitors:
        if comp.get("competitor_id"):
            ext_tokens.add(str(comp["competitor_id"]).lower())
        if comp.get("name"):
            ext_tokens.add(str(comp["name"]).lower())
    for sig in bundle.external_corroboration.signal_assessments:
        ext_tokens.add(sig.signal_id.lower())

    def _matched_dyn_dept() -> str | None:
        for dept_id, toks in dyn_dept_tokens.items():
            if any(t in ql for t in toks):
                return dept_id
        return None

    dyn_dept = _matched_dyn_dept()
    context_cues = ("this", "here", "metric", "show", "explain", "detail", "status", "trend", "data", "report")

    if any(k in ql for k in ("competitor", "news", "signal", "red herring", "reject", "distract", "market", "macro", "demand", "outside", "sig-")) or any(t in ql for t in ext_tokens):
        answer, tier, metrics, refs = _answer_external_signals(bundle, brief)
        topic = "signal"
    elif any(k in ql for k in ("action", "recommend", "fix", "recover", "board", "memo", "what should", "how to", "next step", "counter", "plan")):
        if "counter" in ql:
            answer, tier, metrics, refs = _answer_external_signals(bundle, brief)
            topic = "counter"
        else:
            answer, tier, metrics, refs = _answer_actions(bundle, brief)
            topic = "action"
    elif dyn_dept == "sales" or any(k in ql for k in ("sales", "rep", "team", "proposal", "response", "follow", "win rate", "deal", "close")):
        answer, tier, metrics, refs = _answer_sales(bundle)
        topic = "sales"
    elif dyn_dept == "marketing" or any(k in ql for k in ("marketing", "campaign", "spend", "click", "icp", "mql", "sql", "cac", "roas", "payback", "channel", "lag")):
        answer, tier, metrics, refs = _answer_marketing(bundle)
        topic = "marketing"
    elif dyn_dept == "finance" or any(k in ql for k in ("finance", "margin", "discount", "invoice", "dso", "overdue", "receivable", "ar ", "gross profit", "recognized")):
        answer, tier, metrics, refs = _answer_finance(bundle)
        topic = "finance"
    elif dyn_dept == "operations" or any(k in ql for k in ("operation", "fulfillment", "delivery", "deliveries", "stockout", "dispatch", "backlog", "on-time", "hardware")):
        answer, tier, metrics, refs = _answer_operations(bundle)
        topic = "operations"
    elif dyn_dept == "hr_capacity" or any(k in ql for k in ("hr", "headcount", "vacancy", "vacancies", "capacity", "staff", "hiring", "ramp", "utilization", "workload")):
        answer, tier, metrics, refs = _answer_hr_capacity(bundle)
        topic = "hr_capacity"
    elif dyn_dept == "product" or any(k in ql for k in ("product", "release", "defect", "bug", "mttr", "seat")):
        answer, tier, metrics, refs = _answer_product(bundle)
        topic = "product"
    elif dyn_dept == "it_infra" or any(k in ql for k in ("latency", "uptime", "downtime", "gateway", "p95", "it_infra", "infra", "credit", "api")):
        answer, tier, metrics, refs = _answer_it_infra(bundle)
        topic = "it_infra"
    elif dyn_dept == "procurement" or any(k in ql for k in ("procure", "vendor", "supplier", "po ", "purchase", "unit cost", "overrun", "lead time")):
        answer, tier, metrics, refs = _answer_procurement(bundle)
        topic = "procurement"
    elif dyn_dept == "legal_compliance" or any(k in ql for k in ("legal", "contract", "redline", "compliance", "clause", "residency", "liability", "counsel")):
        answer, tier, metrics, refs = _answer_legal_compliance(bundle)
        topic = "legal_compliance"
    elif dyn_dept == "support" or any(k in ql for k in ("support", "onboard", "ticket", "sla", "csat", "churn", "retention", "grr")):
        answer, tier, metrics, refs = _answer_support(bundle)
        topic = "support"
    elif any(k in ql for k in ("season", "summer", "false alarm", "normal", "july", "august", "jul", "aug", "summary", "summarize", "overview", "verdict", "root cause", "what happened", "incident", "mrr", "revenue", "kpi", "brief", "finding", "headline", "anomal", "alert", "scenario", "case")):
        answer, tier, metrics, refs = _answer_overview(bundle, brief)
        topic = "overview"
    elif scope and any(c in ql for c in context_cues):
        dept_handlers = {
            "competitors": lambda: _answer_external_signals(bundle, brief),
            "finance": lambda: _answer_finance(bundle),
            "operations": lambda: _answer_operations(bundle),
            "hr_capacity": lambda: _answer_hr_capacity(bundle),
            "product": lambda: _answer_product(bundle),
            "it_infra": lambda: _answer_it_infra(bundle),
            "procurement": lambda: _answer_procurement(bundle),
            "legal_compliance": lambda: _answer_legal_compliance(bundle),
            "sales": lambda: _answer_sales(bundle),
            "marketing": lambda: _answer_marketing(bundle),
            "support": lambda: _answer_support(bundle),
        }
        handler = dept_handlers.get(scope)
        if handler:
            answer, tier, metrics, refs = handler()
            topic = scope
        else:
            return CaseChatResponse(
                scenario_id=scenario_id,
                department_scope=department_scope,
                question=clean_q,
                answer=(
                    f"**Out of Scope (Keyword-Based Offline Mode):** I could not match \"{clean_q}\" to any business metric, "
                    f"department, or record in scenario `{scenario_id}`. Offline Q&A uses keyword-based routing rather than a live LLM. "
                    "Try asking about Marketing, Sales, Support, Finance, Operations, HR Capacity, Product, IT Infra, Procurement, Legal, "
                    "external signals, MRR, or recommended actions."
                ),
                evidence_tier="out_of_scope",
                cited_metrics=[],
                cited_records=[],
                follow_up_prompts=_build_follow_ups(bundle, "overview"),
                provider_used="keyword_router",
                model_used="keyword-rules-v1",
                is_live_llm=False,
                routing_mode="keyword_rules",
                verified_postgres=False,
            )
    else:
        return CaseChatResponse(
            scenario_id=scenario_id,
            department_scope=department_scope,
            question=clean_q,
            answer=(
                f"**Out of Scope (Keyword-Based Offline Mode):** I could not match \"{clean_q}\" to any business metric, "
                f"department, or record in scenario `{scenario_id}`. Offline Q&A uses keyword-based routing rather than a live LLM. "
                "Try asking about Marketing, Sales, Support, Finance, Operations, HR Capacity, Product, IT Infra, Procurement, Legal, "
                "external signals, MRR, or recommended actions."
            ),
            evidence_tier="out_of_scope",
            cited_metrics=[],
            cited_records=[],
            follow_up_prompts=_build_follow_ups(bundle, "overview"),
            provider_used="keyword_router",
            model_used="keyword-rules-v1",
            is_live_llm=False,
            routing_mode="keyword_rules",
            verified_postgres=False,
        )

    # Deduplicate refs by table while preserving ID order, then verify live in PostgreSQL.
    merged: dict[str, list[str]] = {}
    for r in refs:
        merged.setdefault(r.table, []).extend(r.ids)
    deduped = [CaseChatRecordRef(table=t, ids=list(dict.fromkeys(ids))[:10]) for t, ids in merged.items()]
    verified_refs, verified_ok = _verify_record_refs(scenario_id, deduped)

    return CaseChatResponse(
        scenario_id=scenario_id,
        department_scope=department_scope,
        question=clean_q,
        answer=answer,
        evidence_tier=tier,
        cited_metrics=metrics,
        cited_records=verified_refs,
        follow_up_prompts=_build_follow_ups(bundle, topic),
        provider_used="keyword_router",
        model_used="keyword-rules-v1",
        is_live_llm=False,
        routing_mode="keyword_rules",
        verified_postgres=verified_ok,
    )
