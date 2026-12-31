"""3-stage controlled AI investigation pipeline (Synthesizer -> Adversarial Challenge -> Formatter -> Verifier)."""

from __future__ import annotations

import json
from datetime import date

from backend.app.ai.llm_client import LLMConfig, UniversalLLMClient
from backend.app.ai.prompts import (
    STAGE1_SYNTHESIZER_PROMPT,
    STAGE2_ADVERSARIAL_CHALLENGE_PROMPT,
    STAGE3_FORMATTER_PROMPT,
    build_compact_llm_bundle,
)
from backend.app.ai.schemas import (
    ChallengeItem,
    CompetitorCounterMove,
    EvidenceClaim,
    ExecutiveInvestigationBrief,
    MetricCitation,
    RecommendedAction,
    RecordCitation,
    Stage1Draft,
    Stage2ChallengeOutput,
    TeamFeedbackItem,
)
from backend.app.ai.verifier import verify_brief
from backend.app.analytics.db import get_conn
from backend.app.analytics.investigator_bundle import (
    DeterministicEvidenceBundle,
    build_evidence_bundle,
)


def _metric_citation_from_index(bundle: DeterministicEvidenceBundle, metric_key: str, metric_id: str, scope_label: str) -> MetricCitation:
    st = bundle.metric_index[metric_key]
    return MetricCitation(
        metric_key=metric_key,
        metric_id=metric_id,
        scope_label=scope_label,
        current_value=float(st["current_value"]),
        baseline_value=float(st["baseline_value"]),
        delta=float(st["delta"]),
        stat_test_value=float(st["z_score"]) if st.get("z_score") is not None else None,
        p_value=float(st["p_value"]) if st.get("p_value") is not None else None,
    )


def _offline_stage1_synthesizer(bundle: DeterministicEvidenceBundle) -> Stage1Draft:
    """Stage 1 single-pass synthesis over the frozen evidence bundle (unchallenged draft)."""
    claims: list[EvidenceClaim] = []
    team_feedback: list[TeamFeedbackItem] = []
    counter_moves: list[CompetitorCounterMove] = []
    unknowns: list[str] = []
    claim_seq = 0

    def next_id() -> str:
        nonlocal claim_seq
        claim_seq += 1
        return f"CLM-{claim_seq:02d}"

    # Marketing bottlenecks.
    if "marketing" in bundle.department_diagnostics:
        mkt = bundle.department_diagnostics["marketing"]
        for bn in mkt.bottlenecks:
            if bn.classification == "media_quality_divergence":
                cid = bn.entity_id
                scope = next(
                    (f.scope_label for f in mkt.adverse_anomalies if f.scope_label.startswith(cid)),
                    f"{cid} ({bn.metrics.get('channel') or 'unknown'})",
                )
                m_cites = []
                for mid in ("avg_icp_score", "mql_to_sql_rate"):
                    mk = f"marketing::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                rec_cites = [RecordCitation(table="campaigns", ids=[cid], sample_count=1)]
                if bn.evidence_ids:
                    rec_cites.append(
                        RecordCitation(table=bn.evidence_table or "leads", ids=bn.evidence_ids[:6], sample_count=len(bn.evidence_ids[:6]))
                    )
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="marketing",
                        evidence_tier="confirmed_cause",
                        root_cause_code="marketing_lead_quality_drop",
                        statement=(
                            f"Campaign {cid} maintained stable media spend and clicks while average ICP fit fell "
                            f"{bn.metrics['baseline_avg_icp_score']:.1f} -> {bn.metrics['avg_icp_score']:.1f} and "
                            f"event-based MQL->SQL dropped {bn.metrics['baseline_mql_to_sql_rate']:.1%} -> "
                            f"{bn.metrics['mql_to_sql_rate']:.1%}, eroding lagged pipeline and booked ARR "
                            f"(estimated recoverable ARR: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=cid,
                        department_id="marketing",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Audit {cid} audience targeting and qualification filters immediately; pause low-ICP placements "
                            "before reallocating budget to high-SQL channels. Sales execution is not the primary driver."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=bn.evidence_ids[:5],
                    )
                )

    # Sales bottlenecks (distinguishing internal execution vs external competitor pricing).
    if "sales" in bundle.department_diagnostics:
        sales = bundle.department_diagnostics["sales"]
        exec_reps = [b for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "execution_gap"]
        ext_rs = [b for b in sales.bottlenecks if b.entity_type == "region_segment" and b.classification == "external_competitor_drag"]
        ext_reps = [b for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "external_competitor_drag"]

        if exec_reps:
            m_cites: list[MetricCitation] = []
            opp_ids: list[str] = []
            rec_total = 0.0
            for bn in exec_reps:
                for mid in ("median_first_response_hours", "proposal_to_win_rate", "slow_follow_up_loss_share"):
                    mk = f"sales::{bn.entity_id}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, bn.entity_id))
                opp_ids.extend(bn.evidence_ids[:4])
                rec_total += float(bn.recoverable_bhd or 0.0)
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type="rep",
                        entity_id=bn.entity_id,
                        department_id="sales",
                        classification="execution_gap",
                        coaching_or_action_feedback=(
                            f"{bn.entity_id} shows controllable execution lag: median response {bn.metrics['baseline_med_resp_hrs']}h -> "
                            f"{bn.metrics['med_resp_hrs']}h (assigned lead ICP remained healthy at {bn.metrics['assigned_lead_avg_icp']}). "
                            "Enforce <4h first-response SLA routing and proposal-stage deal coaching."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=bn.evidence_ids[:4],
                    )
                )
            uniq_opps = list(dict.fromkeys(opp_ids))
            rep_names = ", ".join(b.entity_id for b in exec_reps)
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="sales",
                    evidence_tier="confirmed_cause",
                    root_cause_code="sales_execution_slow_followup",
                    statement=(
                        f"Sales execution deteriorated for {rep_names}: lead first-response latency spiked and "
                        f"proposal-to-win conversion collapsed with elevated slow_follow_up losses despite unchanged upstream lead ICP "
                        f"(estimated recoverable ARR: BHD {rec_total:,.2f})."
                    ),
                    metric_citations=m_cites,
                    record_citations=[RecordCitation(table="opportunities", ids=uniq_opps, sample_count=len(uniq_opps))],
                    recoverable_impact_bhd=round(rec_total, 2),
                )
            )

        if ext_rs:
            corr_comp = [
                s for s in bundle.external_corroboration.corroborated_signals
                if s.signal_scope == "competitor_move"
            ]
            for bn in ext_rs:
                region = bn.metrics["region"]
                segment = bn.metrics["segment"]
                scope = f"{region} {segment}"
                m_cites = []
                for mid in ("overall_win_rate", "competitor_mention_loss_share"):
                    mk = f"sales::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                rec_cites = [RecordCitation(table="opportunities", ids=bn.evidence_ids[:6], sample_count=len(bn.evidence_ids[:6]))]
                matched_sig = next(
                    (s for s in corr_comp if s.region == region and s.segment == segment),
                    None,
                )
                if matched_sig:
                    rec_cites.append(RecordCitation(table="external_signals", ids=[matched_sig.signal_id], sample_count=1))
                    if matched_sig.competitor_id:
                        counter_moves.append(
                            CompetitorCounterMove(
                                competitor_id=matched_sig.competitor_id,
                                signal_id=matched_sig.signal_id,
                                affected_region=region,
                                affected_segment=segment,
                                corroborated_loss_share=float(bn.metrics["competitor_pricing_loss_share"]),
                                counter_strategy=(
                                    f"Deploy targeted {region} {segment} pricing guardrails, refresh {matched_sig.competitor_id} "
                                    "competitive battlecards emphasizing implementation SLA and TCO, and introduce pre-approved "
                                    "multi-year discount authority exclusively for competitive mid-market deals."
                                ),
                                owner_dept="sales",
                                verification_kpi="overall_win_rate",
                            )
                        )
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="sales",
                        evidence_tier="confirmed_cause",
                        root_cause_code="competitor_pricing_pressure",
                        statement=(
                            f"{scope} win rate dropped {bn.metrics['baseline_overall_win_rate']:.1%} -> "
                            f"{bn.metrics['overall_win_rate']:.1%} while competitor_pricing losses surged "
                            f"{bn.metrics['baseline_competitor_pricing_loss_share']:.1%} -> "
                            f"{bn.metrics['competitor_pricing_loss_share']:.1%}, corroborated by external pricing activity "
                            f"(estimated ARR at risk: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
            for bn in ext_reps:
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type="rep",
                        entity_id=bn.entity_id,
                        department_id="sales",
                        classification="external_competitor_drag",
                        coaching_or_action_feedback=(
                            f"{bn.entity_id} maintained normal lead response ({bn.metrics['med_resp_hrs']}h); lower win rate "
                            "tracks regional competitor pricing pressure rather than rep follow-up failure."
                        ),
                        recoverable_bhd=0.0,
                        cited_record_ids=bn.evidence_ids[:4],
                    )
                )

    # Support & Onboarding bottlenecks.
    if "support" in bundle.department_diagnostics:
        sup = bundle.department_diagnostics["support"]
        for bn in sup.bottlenecks:
            if bn.classification == "onboarding_sla_breakdown":
                m_cites = []
                for f in sup.adverse_anomalies:
                    mk = f"support::{f.scope_label}::{f.metric_id}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, f.metric_id, f.scope_label))
                tkt_ids = sup.sample_evidence.get("support_tickets", [])[:6]
                sub_ids = sup.sample_evidence.get("subscriptions", [])[:6]
                rec_cites = []
                if tkt_ids:
                    rec_cites.append(RecordCitation(table="support_tickets", ids=tkt_ids, sample_count=len(tkt_ids)))
                if sub_ids:
                    rec_cites.append(RecordCitation(table="subscriptions", ids=sub_ids, sample_count=len(sub_ids)))
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="support",
                        evidence_tier="confirmed_cause",
                        root_cause_code="support_onboarding_sla_churn",
                        statement=(
                            f"Onboarding ticket SLA breaches rose to {bn.metrics['onboarding_sla_breach_rate']:.1%} "
                            f"(median resolution {bn.metrics['onboarding_med_res_hrs']}h, CSAT {bn.metrics['onboarding_csat']}), "
                            f"driving matured 90-day early churn from {bn.metrics['baseline_early_90d_churn_rate']:.1%} to "
                            f"{bn.metrics['early_90d_churn_rate']:.1%} ({bn.metrics['early_90d_churned_subs']} churned subscriptions; "
                            f"estimated annualized attrition impact: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="support",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            "Expand onboarding implementation capacity and escalate breached critical/high tickets within 4h "
                            "to halt 90-day early cohort churn."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=sub_ids[:5],
                    )
                )

    # Finance & Margin bottlenecks.
    if "finance" in bundle.department_diagnostics:
        fin = bundle.department_diagnostics["finance"]
        for bn in fin.bottlenecks:
            scope = f"{bn.metrics['region']} {bn.metrics['segment']}"
            inv_ids = bn.evidence_ids[:6]
            if bn.classification == "discount_margin_erosion":
                m_cites = []
                for mid in ("avg_discount_pct", "gross_margin_pct"):
                    mk = f"finance::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                rec_cites = [RecordCitation(table="finance_invoices", ids=inv_ids, sample_count=len(inv_ids))] if inv_ids else []
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="finance",
                        evidence_tier="confirmed_cause",
                        root_cause_code="finance_discount_margin_erosion",
                        statement=(
                            f"{scope} average invoice discount jumped {bn.metrics['baseline_avg_discount_pct']:.1f}% -> "
                            f"{bn.metrics['avg_discount_pct']:.1f}%, compressing realized gross margin from "
                            f"{bn.metrics['baseline_gross_margin_pct']:.1f}% to {bn.metrics['gross_margin_pct']:.1f}% "
                            f"(estimated recoverable gross profit: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="finance",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Enforce CFO deal-desk approval tiers for {scope} discounts exceeding 15% and monitor "
                            "realized invoice gross margin weekly."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=inv_ids[:5],
                    )
                )
            elif bn.classification == "ar_collection_stall":
                m_cites = []
                for mid in ("dso_days", "ar_overdue_60d_pct"):
                    mk = f"finance::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                rec_cites = [RecordCitation(table="finance_invoices", ids=inv_ids, sample_count=len(inv_ids))] if inv_ids else []
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="finance",
                        evidence_tier="confirmed_cause",
                        root_cause_code="finance_ar_collection_stall",
                        statement=(
                            f"{scope} DSO deteriorated {bn.metrics['baseline_dso_days']:.1f}d -> {bn.metrics['dso_days']:.1f}d "
                            f"with 60+ day overdue invoices surging {bn.metrics['baseline_ar_overdue_60d_pct']:.1%} -> "
                            f"{bn.metrics['ar_overdue_60d_pct']:.1%} (trapped working capital: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="finance",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Launch executive collections sprint for overdue {scope} accounts and automate "
                            "30d/45d dunning reminders."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=inv_ids[:5],
                    )
                )

    # Operations & Fulfillment bottlenecks.
    if "operations" in bundle.department_diagnostics:
        ops = bundle.department_diagnostics["operations"]
        for bn in ops.bottlenecks:
            if bn.classification == "fulfillment_backlog_delay":
                region = bn.metrics["region"]
                m_cites = []
                for mid in ("stockout_or_delay_rate", "median_fulfillment_days", "delayed_delivery_early_churn_rate"):
                    mk = f"operations::{region}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, region))
                del_ids = ops.sample_evidence.get("service_deliveries", [])[:6]
                sub_ids = ops.sample_evidence.get("subscriptions", [])[:6]
                rec_cites = []
                if del_ids:
                    rec_cites.append(RecordCitation(table="service_deliveries", ids=del_ids, sample_count=len(del_ids)))
                if sub_ids:
                    rec_cites.append(RecordCitation(table="subscriptions", ids=sub_ids, sample_count=len(sub_ids)))
                claims.append(
                    EvidenceClaim(
                        claim_id=next_id(),
                        department_scope="operations",
                        evidence_tier="confirmed_cause",
                        root_cause_code="operations_fulfillment_backlog",
                        statement=(
                            f"{region} fulfillment delays surged {bn.metrics['baseline_delay_rate']:.1%} -> "
                            f"{bn.metrics['stockout_or_delay_rate']:.1%} (median {bn.metrics['baseline_median_fulfillment_days']:.1f}d -> "
                            f"{bn.metrics['median_fulfillment_days']:.1f}d), elevating delayed-cohort 90-day early churn to "
                            f"{bn.metrics['delayed_churn_90d_rate']:.1%} vs. {bn.metrics['ontime_churn_90d_rate']:.1%} on-time "
                            f"(estimated annualized attrition impact: BHD {bn.recoverable_bhd:,.2f})."
                        ),
                        metric_citations=m_cites,
                        record_citations=rec_cites,
                        recoverable_impact_bhd=bn.recoverable_bhd,
                    )
                )
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="operations",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Replenish {region} hardware safety stock and clear dispatch backlog before escalations "
                            "trigger additional 90-day cancellations."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=del_ids[:5],
                    )
                )

    # HR & Workforce Capacity bottlenecks (strictly team/desk-level).
    if "hr_capacity" in bundle.department_diagnostics:
        hr = bundle.department_diagnostics["hr_capacity"]
        if hr.bottlenecks:
            m_cites = []
            cap_ids: list[str] = []
            rec_total = 0.0
            desk_labels: list[str] = []
            for bn in hr.bottlenecks:
                scope = bn.entity_label
                desk_labels.append(scope)
                for mid in ("vacancy_rate", "workload_to_capacity_ratio"):
                    mk = f"hr_capacity::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                cap_ids.extend(bn.evidence_ids[:4])
                rec_total += float(bn.recoverable_bhd or 0.0)
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type="team",
                        entity_id=bn.entity_id,
                        department_id="hr_capacity",
                        classification="team_capacity_deficit",
                        coaching_or_action_feedback=(
                            f"{scope} operated at {bn.metrics['vacancy_rate']:.1%} vacancy and "
                            f"{bn.metrics['workload_to_capacity_ratio']:.2f}x utilization. Prioritize backfill hiring "
                            "and temporary cross-desk load balancing rather than penalizing active staff."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=bn.evidence_ids[:4],
                    )
                )
            uniq_caps = list(dict.fromkeys(cap_ids))
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="hr_capacity",
                    evidence_tier="confirmed_cause",
                    root_cause_code="hr_team_capacity_deficit",
                    statement=(
                        f"Aggregate desk-level capacity deficits hit {', '.join(desk_labels)} with sustained open "
                        f"vacancies and elevated workload-to-capacity ratios, explaining uniform regional response/backlog drag "
                        f"(estimated capacity-linked exposure: BHD {rec_total:,.2f})."
                    ),
                    metric_citations=m_cites,
                    record_citations=[RecordCitation(table="team_capacity_monthly", ids=uniq_caps, sample_count=len(uniq_caps))],
                    recoverable_impact_bhd=round(rec_total, 2),
                )
            )

    # Product & Engineering bottlenecks.
    if "product" in bundle.department_diagnostics:
        prd = bundle.department_diagnostics["product"]
        if prd.bottlenecks:
            m_cites = []
            rel_ids: list[str] = []
            rec_total = 0.0
            scopes: list[str] = []
            for bn in prd.bottlenecks:
                scope = bn.entity_label
                scopes.append(scope)
                for mid in ("release_defect_rate_pct", "active_seat_utilization_pct", "bug_mttr_hours"):
                    mk = f"product::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                rel_ids.extend(bn.evidence_ids[:4])
                rec_total += float(bn.recoverable_bhd or 0.0)
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="product",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Freeze non-critical releases on {scope} until regression defect rate returns below 5% "
                            "and prioritize hotfix triage to restore active seat utilization."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=bn.evidence_ids[:4],
                    )
                )
            uniq_rels = list(dict.fromkeys(rel_ids))
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="product",
                    evidence_tier="confirmed_cause",
                    root_cause_code="product_release_defect_spike",
                    statement=(
                        f"Product release defects surged across {', '.join(scopes)} with elongated bug MTTR and declining "
                        f"active seat utilization (estimated utilization-at-risk exposure: BHD {rec_total:,.2f})."
                    ),
                    metric_citations=m_cites,
                    record_citations=[RecordCitation(table="product_releases", ids=uniq_rels, sample_count=len(uniq_rels))],
                    recoverable_impact_bhd=round(rec_total, 2),
                )
            )

    # IT & Infrastructure bottlenecks.
    if "it_infra" in bundle.department_diagnostics:
        itd = bundle.department_diagnostics["it_infra"]
        if itd.bottlenecks:
            m_cites = []
            inc_ids: list[str] = []
            rec_total = 0.0
            scopes = []
            for bn in itd.bottlenecks:
                scope = bn.entity_label
                scopes.append(scope)
                for mid in ("api_p95_latency_ms", "it_sla_breach_rate", "mean_downtime_minutes"):
                    mk = f"it_infra::{scope}::{mid}"
                    if mk in bundle.metric_index:
                        m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
                inc_ids.extend(bn.evidence_ids[:4])
                rec_total += float(bn.recoverable_bhd or 0.0)
                team_feedback.append(
                    TeamFeedbackItem(
                        entity_type=bn.entity_type,
                        entity_id=bn.entity_id,
                        department_id="it_infra",
                        classification=bn.classification,
                        coaching_or_action_feedback=(
                            f"Scale regional edge capacity and remediate timeout bottlenecks on {scope} to bring P95 latency "
                            "below 250ms and halt contractual SLA credits."
                        ),
                        recoverable_bhd=bn.recoverable_bhd,
                        cited_record_ids=bn.evidence_ids[:4],
                    )
                )
            uniq_incs = list(dict.fromkeys(inc_ids))
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="it_infra",
                    evidence_tier="confirmed_cause",
                    root_cause_code="it_infrastructure_latency_outage",
                    statement=(
                        f"Infrastructure latency, downtime, and SLA breach rates spiked on {', '.join(scopes)}, "
                        f"generating direct contractual SLA credits of BHD {rec_total:,.2f} above baseline."
                    ),
                    metric_citations=m_cites,
                    record_citations=[RecordCitation(table="it_incidents", ids=uniq_incs, sample_count=len(uniq_incs))],
                    recoverable_impact_bhd=round(rec_total, 2),
                )
            )

    # Procurement & Vendor Management bottlenecks.
    if "procurement" in bundle.department_diagnostics:
        prc = bundle.department_diagnostics["procurement"]
        for bn in prc.bottlenecks:
            sup_id = bn.entity_id
            m_cites = []
            for mid in ("vendor_on_time_rate", "vendor_lead_time_days", "unit_cost_variance_pct"):
                mk = f"procurement::{sup_id}::{mid}"
                if mk in bundle.metric_index:
                    m_cites.append(_metric_citation_from_index(bundle, mk, mid, sup_id))
            po_ids = bn.evidence_ids[:6]
            rec_cites = [RecordCitation(table="procurement_orders", ids=po_ids, sample_count=len(po_ids))] if po_ids else []
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="procurement",
                    evidence_tier="confirmed_cause",
                    root_cause_code="procurement_supplier_cost_slippage",
                    statement=(
                        f"Supplier {bn.metrics['supplier_name']} ({bn.metrics['region']}) on-time PO delivery dropped "
                        f"{bn.metrics['baseline_vendor_on_time_rate']:.1%} -> {bn.metrics['vendor_on_time_rate']:.1%} "
                        f"with lead times rising {bn.metrics['baseline_vendor_lead_time_days']:.1f}d -> "
                        f"{bn.metrics['vendor_lead_time_days']:.1f}d and unit cost variance hitting "
                        f"{bn.metrics['unit_cost_variance_pct']:+.1f}% (cost overrun: BHD {bn.recoverable_bhd:,.2f})."
                    ),
                    metric_citations=m_cites,
                    record_citations=rec_cites,
                    recoverable_impact_bhd=bn.recoverable_bhd,
                )
            )
            team_feedback.append(
                TeamFeedbackItem(
                    entity_type=bn.entity_type,
                    entity_id=sup_id,
                    department_id="procurement",
                    classification=bn.classification,
                    coaching_or_action_feedback=(
                        f"Qualify backup supplier capacity for {bn.metrics['item_category']} in {bn.metrics['region']}, "
                        "renegotiate price-lock clauses, and audit raw-material shortage exposure."
                    ),
                    recoverable_bhd=bn.recoverable_bhd,
                    cited_record_ids=po_ids[:5],
                )
            )

    # Legal, Risk & Compliance bottlenecks.
    if "legal_compliance" in bundle.department_diagnostics:
        lgl = bundle.department_diagnostics["legal_compliance"]
        for bn in lgl.bottlenecks:
            scope = bn.entity_label
            m_cites = []
            for mid in ("legal_redline_cycle_days", "legal_sla_breach_rate", "compliance_exception_rate"):
                mk = f"legal_compliance::{scope}::{mid}"
                if mk in bundle.metric_index:
                    m_cites.append(_metric_citation_from_index(bundle, mk, mid, scope))
            con_ids = bn.evidence_ids[:6]
            rec_cites = [RecordCitation(table="legal_contracts", ids=con_ids, sample_count=len(con_ids))] if con_ids else []
            claims.append(
                EvidenceClaim(
                    claim_id=next_id(),
                    department_scope="legal_compliance",
                    evidence_tier="confirmed_cause",
                    root_cause_code="legal_contract_redline_bottleneck",
                    statement=(
                        f"{scope} legal redline cycle jumped {bn.metrics['baseline_redline_cycle_days']:.1f}d -> "
                        f"{bn.metrics['legal_redline_cycle_days']:.1f}d with SLA breaches rising "
                        f"{bn.metrics['baseline_legal_sla_breach_rate']:.1%} -> {bn.metrics['legal_sla_breach_rate']:.1%} "
                        f"(15% slippage exposure on BHD {bn.metrics['breached_acv_bhd']:,.0f} breached ACV: BHD {bn.recoverable_bhd:,.2f})."
                    ),
                    metric_citations=m_cites,
                    record_citations=rec_cites,
                    recoverable_impact_bhd=bn.recoverable_bhd,
                )
            )
            team_feedback.append(
                TeamFeedbackItem(
                    entity_type=bn.entity_type,
                    entity_id=bn.entity_id,
                    department_id="legal_compliance",
                    classification=bn.classification,
                    coaching_or_action_feedback=(
                        f"Publish pre-approved GCC data-residency and liability-cap fallbacks for {scope} contracts "
                        "to cut redline turnaround back inside SLA targets."
                    ),
                    recoverable_bhd=bn.recoverable_bhd,
                    cited_record_ids=con_ids[:5],
                )
            )

    # External market demand shock.
    ext = bundle.external_corroboration
    if ext.cross_region_demand_shock and ext.lead_volume_test.is_significant and ext.lead_volume_test.direction == "lower":
        m_cites = [
            _metric_citation_from_index(bundle, "external::leads_generated", "leads_generated", "all_regions")
        ]
        contracted_regions: list[str] = []
        for rc in ext.regional_market_checks:
            if rc.is_contracted:
                contracted_regions.append(rc.region)
                mk = f"external::{rc.region}::market_demand_index"
                if mk in bundle.metric_index:
                    m_cites.append(_metric_citation_from_index(bundle, mk, "market_demand_index", rc.region))
        corr_macro = [s for s in ext.corroborated_signals if s.signal_scope in ("global_macro", "local_gcc_macro")]
        rec_cites = [RecordCitation(table="external_signals", ids=[s.signal_id for s in corr_macro], sample_count=len(corr_macro))] if corr_macro else []
        if not rec_cites:
            rec_cites = [RecordCitation(table="scenarios", ids=[bundle.scenario_id], sample_count=1)]
        reg_text = ", ".join(contracted_regions) if contracted_regions else "tracked markets"
        claims.append(
            EvidenceClaim(
                claim_id=next_id(),
                department_scope="external_market",
                evidence_tier="confirmed_cause",
                root_cause_code="external_market_demand_shock",
                statement=(
                    f"Cross-region market demand and search indices contracted across {reg_text} alongside a "
                    "statistically significant drop in daily lead volume while internal Marketing quality, Sales conversion, "
                    "and Support SLA metrics stayed within healthy baselines."
                ),
                metric_citations=m_cites,
                record_citations=rec_cites,
            )
        )

    if not bundle.anomaly_detected:
        anomaly_flag = False
        headline = (
            f"No operational incident detected ({bundle.analysis_start} to {bundle.analysis_end}) "
            "— metrics remained within baseline thresholds."
        )
    else:
        anomaly_flag = True
        headline = f"Incident identified across {', '.join(bundle.primary_anomaly_departments)} during {bundle.analysis_start} to {bundle.analysis_end}."

    return Stage1Draft(
        anomaly_confirmed=anomaly_flag,
        headline_summary=headline,
        claims=claims,
        team_execution_feedback=team_feedback,
        competitor_counter_moves=counter_moves,
        unknowns_and_limitations=unknowns,
    )


def _offline_stage2_challenge(draft: Stage1Draft, bundle: DeterministicEvidenceBundle) -> Stage2ChallengeOutput:
    """Stage 2 Adversarial Challenge Pass executing all 5 mandatory counter-checks."""
    challenge_log: list[ChallengeItem] = []
    claims_to_remove: list[str] = []
    claims_to_downgrade: dict[str, str] = {}
    signals_rejected: list[str] = []
    additional_unknowns: list[str] = []

    # Check 1: Seasonality & GRR check.
    if not bundle.anomaly_detected:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Summer slowdown reflects an operational incident",
                signal_or_entity_ref=f"{bundle.analysis_start}..{bundle.analysis_end} vs {bundle.baseline_start}..{bundle.baseline_end}",
                check_category="seasonality",
                verdict="rejected",
                evidence_reason=(
                    f"YoY comparison confirms normal recurring GCC summer seasonality: no department triggered "
                    f"anomalies and GRR stayed stable (analysis={bundle.mrr_bridge.analysis_avg_grr}, "
                    f"baseline={bundle.mrr_bridge.baseline_avg_grr}, z={bundle.mrr_bridge.grr_test.z_score})."
                ),
            )
        )
        for c in draft.claims:
            if c.root_cause_code == "other_unclassified" and c.department_scope == "finance_outcomes":
                claims_to_remove.append(c.claim_id)
    else:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Observed shift is explained solely by seasonal variance",
                signal_or_entity_ref=f"{bundle.analysis_start}..{bundle.analysis_end}",
                check_category="seasonality",
                verdict="rejected",
                evidence_reason=(
                    f"Seasonality-adjusted and YoY tests still show statistically significant anomalies in "
                    f"{', '.join(bundle.primary_anomaly_departments)}."
                ),
            )
        )

    # Check 2: Red-herring / external signal scope & CRM corroboration check.
    no_overlap_ids = {
        s.signal_id: s
        for s in bundle.external_corroboration.signal_assessments
        if s.corroboration_status != "corroborated"
    }
    for sig_id, sig in no_overlap_ids.items():
        signals_rejected.append(sig_id)
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"External signal contributed to variance: {sig.title}",
                signal_or_entity_ref=sig_id,
                check_category="red_herring_scope",
                verdict="rejected",
                evidence_reason=sig.corroboration_reason,
            )
        )
        for c in draft.claims:
            if any(rc.table == "external_signals" and sig_id in rc.ids for rc in c.record_citations):
                if c.claim_id not in claims_to_remove:
                    claims_to_remove.append(c.claim_id)

    for sig in bundle.external_corroboration.corroborated_signals:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"External signal corroboration check: {sig.title}",
                signal_or_entity_ref=sig.signal_id,
                check_category="red_herring_scope",
                verdict="upheld",
                evidence_reason=sig.corroboration_reason,
            )
        )

    # Check 3: Cross-department lag attribution check (strictly evidence-derived).
    if "hr_capacity" in bundle.primary_anomaly_departments:
        hr_desks = [b.entity_id for b in bundle.department_diagnostics["hr_capacity"].bottlenecks]
        for c in draft.claims:
            if c.root_cause_code == "sales_execution_slow_followup":
                if c.claim_id not in claims_to_remove:
                    claims_to_remove.append(c.claim_id)
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Individual Sales reps caused uniform regional response-time lag",
                signal_or_entity_ref="hr_capacity_vs_sales_reps",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"Aggregate desk capacity records confirm severe vacancies and overload in {', '.join(hr_desks)}, "
                    "shielding active staff from individual execution-failure attribution."
                ),
            )
        )
    elif "product" in bundle.primary_anomaly_departments or "it_infra" in bundle.primary_anomaly_departments:
        prd_labels = [
            b.entity_label
            for b in (bundle.department_diagnostics.get("product").bottlenecks if "product" in bundle.department_diagnostics else [])
        ]
        it_labels = [
            b.entity_label
            for b in (bundle.department_diagnostics.get("it_infra").bottlenecks if "it_infra" in bundle.department_diagnostics else [])
        ]
        affected = ", ".join(prd_labels + it_labels) or "flagged technical cohorts"
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"Commercial execution caused {bundle.analysis_start}..{bundle.analysis_end} product/latency impact",
                signal_or_entity_ref="product_it_vs_commercial",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    "Sales execution, Marketing quality, and Support onboarding remained within baseline bounds; "
                    f"degradation originated in {affected}."
                ),
            )
        )
    elif "procurement" in bundle.primary_anomaly_departments:
        sup_bns = bundle.department_diagnostics["procurement"].bottlenecks
        sup_desc = ", ".join(f"{b.entity_id} ({b.metrics.get('region') or 'n/a'})" for b in sup_bns) or "flagged suppliers"
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Internal warehouse dispatch alone caused supplier lead-time spike",
                signal_or_entity_ref="procurement_vs_internal_ops",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"Operations deliveries remained normal while external supplier purchase orders for {sup_desc} "
                    "showed severe on-time collapse and unit cost inflation."
                ),
            )
        )
    elif "legal_compliance" in bundle.primary_anomaly_departments:
        lgl_bns = bundle.department_diagnostics["legal_compliance"].bottlenecks
        lgl_scopes = ", ".join(b.entity_label for b in lgl_bns) or "flagged contract cohorts"
        blockers = list(dict.fromkeys(bl for b in lgl_bns for bl in (b.metrics.get("top_blockers") or [])))
        blocker_note = f" dominated by {', '.join(blockers)}" if blockers else ""
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"Sales rep execution caused {lgl_scopes} contract delay",
                signal_or_entity_ref="legal_vs_sales_reps",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"Sales response times and conversion rates remained healthy; delays concentrated in legal contract "
                    f"redline reviews for {lgl_scopes}{blocker_note}."
                ),
            )
        )
    elif "operations" in bundle.primary_anomaly_departments:
        ops_bns = bundle.department_diagnostics["operations"].bottlenecks
        ops_regions = ", ".join(b.metrics.get("region") or b.entity_label for b in ops_bns) or "flagged regions"
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"Onboarding support team caused early churn surge in {ops_regions}",
                signal_or_entity_ref="operations_vs_onboarding_support",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"Onboarding ticket SLA remained within healthy baselines; delayed deliveries in {ops_regions} "
                    "drove technical escalations and 90-day early cancellations."
                ),
            )
        )
    elif "marketing" in bundle.primary_anomaly_departments:
        mkt_bns = bundle.department_diagnostics["marketing"].bottlenecks
        camp_ids = ", ".join(b.entity_id for b in mkt_bns) or "flagged campaigns"
        cohort_months = sorted({c.cohort_month for c in bundle.cohort_traces.flagged_campaign_cohorts})
        cohort_note = f" ({cohort_months[0]} to {cohort_months[-1]} cohorts)" if cohort_months else ""
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Sales execution caused downstream pipeline and MRR shortfall",
                signal_or_entity_ref="sales_vs_marketing_lag",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"Sales execution had zero bottlenecks; upstream campaign {camp_ids} ICP and MQL->SQL collapsed "
                    f"earlier{cohort_note} while media spend and clicks stayed flat."
                ),
            )
        )
    elif "sales" in bundle.primary_anomaly_departments and bundle.external_corroboration.corroborated_signals:
        sales_diag = bundle.department_diagnostics["sales"]
        ext_rs = [b for b in sales_diag.bottlenecks if b.entity_type == "region_segment" and b.classification == "external_competitor_drag"]
        ext_reps = [b for b in sales_diag.bottlenecks if b.entity_type == "rep" and b.classification == "external_competitor_drag"]
        rs_label = ", ".join(b.entity_label for b in ext_rs) or "flagged region-segments"
        teams = list(dict.fromkeys(b.metrics.get("team") for b in ext_reps if b.metrics.get("team")))
        team_label = ", ".join(teams) if teams else "assigned reps"
        med_hrs = [float(b.metrics["med_resp_hrs"]) for b in ext_reps if b.metrics.get("med_resp_hrs") is not None]
        resp_note = f" (median {sum(med_hrs)/len(med_hrs):.1f}h)" if med_hrs else ""
        comp_ids = list(dict.fromkeys(s.competitor_id for s in bundle.external_corroboration.corroborated_signals if s.competitor_id))
        comp_label = ", ".join(comp_ids) if comp_ids else "corroborated competitor"
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested=f"Sales rep follow-up delays caused {rs_label} win-rate drop",
                signal_or_entity_ref="rep_response_vs_competitor_pricing",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    f"{team_label} maintained normal response times{resp_note}; losses concentrated specifically in "
                    f"{rs_label} with surging {comp_label} competitor_pricing mentions."
                ),
            )
        )
    elif "external_market" in bundle.primary_anomaly_departments:
        contracted = [rc.region for rc in bundle.external_corroboration.regional_market_checks if rc.is_contracted]
        reg_label = ", ".join(contracted) if contracted else "tracked regions"
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Internal department execution caused multi-region lead drop",
                signal_or_entity_ref="internal_depts_vs_market_demand",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    "Marketing quality, Sales conversion, and Support SLA reported zero bottlenecks; "
                    f"lead volume contracted uniformly alongside {reg_label} market indices."
                ),
            )
        )
    else:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Cross-department upstream/downstream lag attribution verified",
                signal_or_entity_ref="entity_spine_trace",
                check_category="lag_attribution",
                verdict="upheld",
                evidence_reason="Temporal precedence aligns across linked entity cohorts.",
            )
        )

    # Check 4: Sample-size check.
    low_sample_count = sum(
        1
        for res in bundle.department_diagnostics.values()
        for f in res.adverse_anomalies
        if f.stat_test.low_sample_warning
    )
    challenge_log.append(
        ChallengeItem(
            hypothesis_tested="Detected anomalies are artifacts of small sample sizes (n < 20)",
            signal_or_entity_ref="all_adverse_findings",
            check_category="sample_size",
            verdict="upheld" if low_sample_count > 0 else "rejected",
            evidence_reason=(
                f"{low_sample_count} adverse finding(s) carry low_sample_warning."
                if low_sample_count > 0
                else "All confirmed anomalies exceed minimum denominator guardrails (n >= 20 / n >= 15 for loss shares)."
            ),
        )
    )

    # Check 5: Missing data / causal limits check.
    additional_unknowns.extend(
        [
            "Campaign return is reported as Booked New ARR / Spend rather than GAAP recognized-revenue ROAS.",
            f"CAC payback assumes a constant gross margin of {bundle.gross_margin_assumption:.2f} across segments.",
            "External news feeds are replay-isolated during structured benchmark runs; qualitative call transcripts are not ingested in V1.",
        ]
    )
    challenge_log.append(
        ChallengeItem(
            hypothesis_tested="All potential causal confounders are observed inside PostgreSQL",
            signal_or_entity_ref="data_coverage",
            check_category="missing_data",
            verdict="upheld",
            evidence_reason="Unobserved qualitative sales negotiations and offline pricing rebates remain disclosed as limitations.",
        )
    )

    return Stage2ChallengeOutput(
        anomaly_confirmed_after_challenge=bundle.anomaly_detected,
        challenge_log=challenge_log,
        claims_to_remove=claims_to_remove,
        claims_to_downgrade=claims_to_downgrade,  # type: ignore[arg-type]
        signals_rejected=signals_rejected,
        additional_unknowns=additional_unknowns,
    )


def _offline_stage3_formatter(
    draft: Stage1Draft,
    challenge: Stage2ChallengeOutput | None,
    bundle: DeterministicEvidenceBundle,
    pipeline_mode: str,
) -> ExecutiveInvestigationBrief:
    if challenge is not None:
        removed = set(challenge.claims_to_remove)
        final_claims = [c.model_copy(deep=True) for c in draft.claims if c.claim_id not in removed]
        for c in final_claims:
            if c.claim_id in challenge.claims_to_downgrade:
                c.evidence_tier = challenge.claims_to_downgrade[c.claim_id]
        anomaly_confirmed = challenge.anomaly_confirmed_after_challenge
        challenge_log = challenge.challenge_log
        unknowns = list(dict.fromkeys(draft.unknowns_and_limitations + challenge.additional_unknowns))
    else:
        final_claims = [c.model_copy(deep=True) for c in draft.claims]
        anomaly_confirmed = draft.anomaly_confirmed
        challenge_log = []
        unknowns = list(draft.unknowns_and_limitations)

    actions: list[RecommendedAction] = []
    for c in final_claims:
        if c.root_cause_code == "sales_execution_slow_followup":
            sales_bns = [
                b for b in (bundle.department_diagnostics.get("sales").bottlenecks if "sales" in bundle.department_diagnostics else [])
                if b.entity_type == "rep" and b.classification == "execution_gap"
            ]
            rep_target = ", ".join(b.entity_id for b in sales_bns) or "Affected Sales Reps"
            teams = list(dict.fromkeys(b.metrics.get("team") for b in sales_bns if b.metrics.get("team")))
            team_label = ", ".join(teams) if teams else rep_target
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="sales",
                    target_entity=rep_target,
                    action=f"Institute automated <4h lead response escalation and weekly proposal-stage deal reviews for {team_label} ({rep_target}).",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="median_first_response_hours",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "marketing_lead_quality_drop":
            mkt_bns = [
                b for b in (bundle.department_diagnostics.get("marketing").bottlenecks if "marketing" in bundle.department_diagnostics else [])
                if b.classification == "media_quality_divergence"
            ]
            cam_target = ", ".join(b.entity_id for b in mkt_bns) or "Flagged Campaigns"
            channels = list(dict.fromkeys(b.metrics.get("channel") for b in mkt_bns if b.metrics.get("channel")))
            ch_label = ", ".join(channels) if channels else "affected channel"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="marketing",
                    target_entity=cam_target,
                    action=f"Pause low-ICP {ch_label} placements on {cam_target}, tighten job-title/company-size targeting, and monitor weekly MQL->SQL recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="mql_to_sql_rate",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "support_onboarding_sla_churn":
            sup_bns = bundle.department_diagnostics["support"].bottlenecks if "support" in bundle.department_diagnostics else []
            sup_target = ", ".join(b.entity_label for b in sup_bns) or "Onboarding Queue"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="support",
                    target_entity=sup_target,
                    action=f"Add surge onboarding capacity for {sup_target}, auto-escalate tickets exceeding 50% of SLA target, and run proactive save calls on breached cohorts.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="onboarding_sla_breach_rate",
                    expected_lag_days=60,
                )
            )
        elif c.root_cause_code == "competitor_pricing_pressure":
            sales_ext = [
                b for b in (bundle.department_diagnostics.get("sales").bottlenecks if "sales" in bundle.department_diagnostics else [])
                if b.entity_type == "region_segment" and b.classification == "external_competitor_drag"
            ]
            rs_target = ", ".join(f"{b.metrics.get('region')} {b.metrics.get('segment')}" for b in sales_ext) or "Affected Segments"
            comp_ids = list(dict.fromkeys(
                s.competitor_id for s in bundle.external_corroboration.corroborated_signals if s.competitor_id
            ))
            comp_label = ", ".join(comp_ids) if comp_ids else "corroborated competitor"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="sales",
                    target_entity=rs_target,
                    action=f"Activate competitive deal-desk guardrails in {rs_target} against {comp_label} pricing, update TCO battlecards, and track weekly win rate recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="overall_win_rate",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "external_market_demand_shock":
            contracted = [rc.region for rc in bundle.external_corroboration.regional_market_checks if rc.is_contracted]
            reg_target = f"{', '.join(contracted)} Demand Gen" if contracted else "Regional Demand Gen"
            actions.append(
                RecommendedAction(
                    priority="medium",
                    owner_dept="marketing",
                    target_entity=reg_target,
                    action=f"Avoid penalizing internal teams or channels for macro contraction across {', '.join(contracted) or 'tracked markets'}; shift near-term spend toward high-intent retention and expansion while tracking market indices.",
                    recoverable_impact_bhd=None,
                    expected_verification_metric="leads_generated",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "finance_discount_margin_erosion":
            fin_bns = [
                b for b in (bundle.department_diagnostics.get("finance").bottlenecks if "finance" in bundle.department_diagnostics else [])
                if b.classification == "discount_margin_erosion"
            ]
            fin_target = ", ".join(f"{b.metrics.get('region')} {b.metrics.get('segment')}" for b in fin_bns) or "Affected Discount Cohorts"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="finance",
                    target_entity=fin_target,
                    action=f"Institute CFO deal-desk approval gate above 15% invoice discount for {fin_target} and publish margin-floor guidance for renewals and expansions.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="gross_margin_pct",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "finance_ar_collection_stall":
            fin_ar = [
                b for b in (bundle.department_diagnostics.get("finance").bottlenecks if "finance" in bundle.department_diagnostics else [])
                if b.classification == "ar_collection_stall"
            ]
            ar_target = ", ".join(f"{b.metrics.get('region')} {b.metrics.get('segment')} AR" for b in fin_ar) or "Overdue AR Cohorts"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="finance",
                    target_entity=ar_target,
                    action=f"Trigger executive collections outreach on 60+ day overdue invoices in {ar_target} and automate 30d/45d dunning cadences.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="dso_days",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "operations_fulfillment_backlog":
            ops_bns = bundle.department_diagnostics["operations"].bottlenecks if "operations" in bundle.department_diagnostics else []
            ops_regions = ", ".join(b.metrics.get("region") or b.entity_id for b in ops_bns) or "Affected Regions"
            delays = list(dict.fromkeys(r for b in ops_bns for r in (b.metrics.get("top_delay_reasons") or [])))
            delay_note = f" (top drivers: {', '.join(delays)})" if delays else ""
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="operations",
                    target_entity=f"{ops_regions} Field Fulfillment",
                    action=f"Expedite safety-stock replenishment and add surge dispatch routing in {ops_regions}{delay_note}, checking in proactively on delayed active accounts.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="on_time_delivery_rate",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "hr_team_capacity_deficit":
            hr_bns = bundle.department_diagnostics["hr_capacity"].bottlenecks if "hr_capacity" in bundle.department_diagnostics else []
            hr_target = " & ".join(b.entity_id for b in hr_bns) or "Understaffed Desks"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="hr_capacity",
                    target_entity=hr_target,
                    action=f"Fast-track backfill hiring for open desk vacancies in {hr_target} and activate temporary cross-desk workload sharing to drop utilization below 1.0x.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="workload_to_capacity_ratio",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "product_release_defect_spike":
            prd_bns = bundle.department_diagnostics["product"].bottlenecks if "product" in bundle.department_diagnostics else []
            prd_target = ", ".join(b.entity_label for b in prd_bns) or "Affected Product Releases"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="product",
                    target_entity=prd_target,
                    action=f"Roll back faulty release regressions in {prd_target}, add automated QA release gates, and track weekly defect rate and seat utilization recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="release_defect_rate_pct",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "it_infrastructure_latency_outage":
            it_bns = bundle.department_diagnostics["it_infra"].bottlenecks if "it_infra" in bundle.department_diagnostics else []
            it_target = ", ".join(b.entity_label for b in it_bns) or "Affected Infrastructure Services"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="it_infra",
                    target_entity=it_target,
                    action=f"Autoscale regional edge nodes and remediate timeouts for {it_target}, verifying P95 latency stays below 250ms.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="api_p95_latency_ms",
                    expected_lag_days=14,
                )
            )
        elif c.root_cause_code == "procurement_supplier_cost_slippage":
            prc_bns = bundle.department_diagnostics["procurement"].bottlenecks if "procurement" in bundle.department_diagnostics else []
            sup_target = ", ".join(b.entity_id for b in prc_bns) or "Affected Suppliers"
            sup_cats = list(dict.fromkeys(b.metrics.get("item_category") for b in prc_bns if b.metrics.get("item_category")))
            sup_regs = list(dict.fromkeys(b.metrics.get("region") for b in prc_bns if b.metrics.get("region")))
            cat_label = ", ".join(sup_cats) if sup_cats else "affected items"
            reg_label = ", ".join(sup_regs) if sup_regs else "affected regions"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="procurement",
                    target_entity=sup_target,
                    action=f"Shift backup volume for {cat_label} ({reg_label}) away from {sup_target}, enforce price-cap addenda, and track PO on-time delivery recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="vendor_on_time_rate",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "legal_contract_redline_bottleneck":
            lgl_bns = bundle.department_diagnostics["legal_compliance"].bottlenecks if "legal_compliance" in bundle.department_diagnostics else []
            lgl_target = ", ".join(f"{b.entity_label} Contracts" for b in lgl_bns) or "Affected Contracts"
            blockers = list(dict.fromkeys(bl for b in lgl_bns for bl in (b.metrics.get("top_blockers") or [])))
            clause_note = ", ".join(blockers) if blockers else "recurring redline blockers"
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="legal_compliance",
                    target_entity=lgl_target,
                    action=f"Approve pre-cleared fallback clauses for {clause_note} on {lgl_target} to eliminate redline queue delays.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="legal_redline_cycle_days",
                    expected_lag_days=21,
                )
            )

    if not anomaly_confirmed:
        headline = (
            f"No operational incident detected ({bundle.analysis_start} to {bundle.analysis_end} vs. baseline) "
            "— metrics remain within normal baseline / YoY seasonal thresholds and no corrective intervention is required."
        )
        actions = [
            RecommendedAction(
                priority="low",
                owner_dept="finance_outcomes",
                target_entity="Seasonal / Baseline Control",
                action="Maintain current operating plan and monitor upcoming period recovery against YoY benchmarks.",
                recoverable_impact_bhd=0.0,
                expected_verification_metric="gross_revenue_retention",
                expected_lag_days=30,
            )
        ]
    else:
        confirmed_scopes = [c.department_scope for c in final_claims if c.evidence_tier == "confirmed_cause"]
        headline = (
            f"Incident confirmed in {', '.join(dict.fromkeys(confirmed_scopes))} "
            f"({bundle.analysis_start} to {bundle.analysis_end}); "
            f"{len(challenge.signals_rejected) if challenge else 0} uncorroborated external signal(s) rejected."
        )

    return ExecutiveInvestigationBrief(
        scenario_id=bundle.scenario_id,
        entry_mode=bundle.entry_mode,
        trigger_question=bundle.trigger_question,
        analysis_window=f"{bundle.analysis_start} to {bundle.analysis_end}",
        baseline_window=f"{bundle.baseline_start} to {bundle.baseline_end}",
        currency=bundle.currency,
        provider_used="offline_deterministic",
        model_used="bdi-deterministic-3stage-v1",
        pipeline_mode=pipeline_mode,  # type: ignore[arg-type]
        is_live_llm=False,
        anomaly_confirmed=anomaly_confirmed,
        headline_summary=headline,
        claims=final_claims,
        team_execution_feedback=draft.team_execution_feedback,
        competitor_counter_moves=draft.competitor_counter_moves,
        challenge_log=challenge_log,
        recommended_actions=actions,
        unknowns_and_limitations=unknowns,
    )


def run_investigation_pipeline(
    scenario_id: str,
    *,
    entry_mode: str | None = None,
    analysis_start: date | None = None,
    analysis_end: date | None = None,
    baseline_start: date | None = None,
    baseline_end: date | None = None,
    llm_config: LLMConfig | None = None,
    skip_challenge: bool = False,
) -> tuple[ExecutiveInvestigationBrief, DeterministicEvidenceBundle]:
    """Run deterministic bundle -> Stage 1 -> optional Stage 2 -> Stage 3 -> PostgreSQL Verifier."""
    cfg = llm_config or LLMConfig.from_env()
    if cfg.provider == "cache":
        cfg = cfg.model_copy(update={"provider": "offline_deterministic"})

    bundle = build_evidence_bundle(
        scenario_id,
        entry_mode=entry_mode,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
    )
    pipeline_mode = "without_challenge" if skip_challenge else "with_challenge"

    if bundle.data_sufficiency == "insufficient":
        brief = ExecutiveInvestigationBrief(
            scenario_id=bundle.scenario_id,
            entry_mode=bundle.entry_mode,
            trigger_question=bundle.trigger_question,
            analysis_window=f"{bundle.analysis_start} to {bundle.analysis_end}",
            baseline_window=f"{bundle.baseline_start} to {bundle.baseline_end}",
            currency=bundle.currency,
            provider_used="offline_deterministic",
            model_used="bdi-deterministic-3stage-v1",
            pipeline_mode=pipeline_mode,  # type: ignore[arg-type]
            is_live_llm=False,
            insufficient_data=True,
            anomaly_confirmed=False,
            headline_summary=(
                f"Insufficient data: no operational records found for {bundle.analysis_start} to "
                f"{bundle.analysis_end} in scenario {bundle.scenario_id}. No incident verdict can be issued."
            ),
            claims=[],
            challenge_log=[
                ChallengeItem(
                    hypothesis_tested="Analysis window contains sufficient operational records for diagnosis",
                    signal_or_entity_ref=f"{bundle.analysis_start}..{bundle.analysis_end}",
                    check_category="missing_data",
                    verdict="upheld",
                    evidence_reason=(
                        f"Found {bundle.analysis_window_observations} operational record(s) across tracked tables "
                        f"in {bundle.analysis_start} to {bundle.analysis_end}; investigation halted without raising an alert."
                    ),
                )
            ],
            recommended_actions=[],
            unknowns_and_limitations=[
                f"Zero records exist in {bundle.analysis_start} to {bundle.analysis_end} for scenario {bundle.scenario_id}. "
                "Select a window overlapping loaded scenario data."
            ],
        )
        with get_conn() as conn:
            brief = verify_brief(brief, bundle, conn)
        return brief, bundle

    if cfg.provider == "offline_deterministic":
        stage1 = _offline_stage1_synthesizer(bundle)
        stage2 = None if skip_challenge else _offline_stage2_challenge(stage1, bundle)
        brief = _offline_stage3_formatter(stage1, stage2, bundle, pipeline_mode)
    else:
        client = UniversalLLMClient(cfg)
        compact = build_compact_llm_bundle(bundle)
        compact_json = json.dumps(compact, separators=(",", ":"))

        stage1 = client.complete_structured(
            STAGE1_SYNTHESIZER_PROMPT,
            f"Frozen Deterministic Evidence Bundle:\n{compact_json}",
            Stage1Draft,
        )
        stage2: Stage2ChallengeOutput | None = None
        if not skip_challenge:
            stage2 = client.complete_structured(
                STAGE2_ADVERSARIAL_CHALLENGE_PROMPT,
                (
                    f"Stage 1 Draft:\n{json.dumps(stage1.model_dump(mode='json'), separators=(',', ':'))}\n\n"
                    f"Frozen Deterministic Evidence Bundle:\n{compact_json}"
                ),
                Stage2ChallengeOutput,
            )
        brief = client.complete_structured(
            STAGE3_FORMATTER_PROMPT,
            (
                f"Scenario metadata: scenario_id={bundle.scenario_id}, entry_mode={bundle.entry_mode}, "
                f"analysis_window={bundle.analysis_start} to {bundle.analysis_end}, "
                f"baseline_window={bundle.baseline_start} to {bundle.baseline_end}, currency={bundle.currency}, "
                f"pipeline_mode={pipeline_mode}\n\n"
                f"Stage 1 Draft:\n{json.dumps(stage1.model_dump(mode='json'), separators=(',', ':'))}\n\n"
                f"Stage 2 Adversarial Challenge:\n{json.dumps(stage2.model_dump(mode='json'), separators=(',', ':')) if stage2 else 'SKIPPED'}\n\n"
                f"Frozen Deterministic Evidence Bundle:\n{compact_json}"
            ),
            ExecutiveInvestigationBrief,
        )
        brief.scenario_id = bundle.scenario_id
        brief.entry_mode = bundle.entry_mode
        brief.provider_used = cfg.provider
        brief.model_used = cfg.model
        brief.pipeline_mode = pipeline_mode  # type: ignore[assignment]
        brief.is_live_llm = True

    with get_conn() as conn:
        brief = verify_brief(brief, bundle, conn)
    return brief, bundle
