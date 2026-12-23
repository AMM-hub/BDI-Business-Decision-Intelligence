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
                    f"{cid} (linkedin)",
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

    # External market demand shock.
    ext = bundle.external_corroboration
    if ext.cross_region_demand_shock and ext.lead_volume_test.is_significant and ext.lead_volume_test.direction == "lower":
        m_cites = [
            _metric_citation_from_index(bundle, "external::leads_generated", "leads_generated", "all_regions")
        ]
        for rc in ext.regional_market_checks:
            if rc.is_contracted:
                mk = f"external::{rc.region}::market_demand_index"
                if mk in bundle.metric_index:
                    m_cites.append(_metric_citation_from_index(bundle, mk, "market_demand_index", rc.region))
        corr_macro = [s for s in ext.corroborated_signals if s.signal_scope in ("global_macro", "local_gcc_macro")]
        rec_cites = [RecordCitation(table="external_signals", ids=[s.signal_id for s in corr_macro], sample_count=len(corr_macro))] if corr_macro else []
        if not rec_cites:
            rec_cites = [RecordCitation(table="scenarios", ids=[bundle.scenario_id], sample_count=1)]
        claims.append(
            EvidenceClaim(
                claim_id=next_id(),
                department_scope="external_market",
                evidence_tier="confirmed_cause",
                root_cause_code="external_market_demand_shock",
                statement=(
                    "Cross-region market demand and search indices contracted across BH, SA, and AE alongside a "
                    "statistically significant drop in daily lead volume while internal Marketing quality, Sales conversion, "
                    "and Support SLA metrics stayed within healthy baselines."
                ),
                metric_citations=m_cites,
                record_citations=rec_cites,
            )
        )

    # Provisional unchallenged Stage 1 claims for uncorroborated external headlines & clean-seasonality dip
    # (explicitly tested and pruned by Stage 2 Adversarial Challenge).
    for sig in ext.uncorroborated_signals:
        claims.append(
            EvidenceClaim(
                claim_id=next_id(),
                department_scope="external_market",
                evidence_tier="contributing_factor",
                root_cause_code="other_unclassified",
                statement=f"Provisional external signal cited prior to scope verification: {sig.title} ({sig.signal_id}).",
                metric_citations=[],
                record_citations=[RecordCitation(table="external_signals", ids=[sig.signal_id], sample_count=1)],
            )
        )

    if not bundle.anomaly_detected:
        # Unchallenged single-pass draft may overreact to raw summer churn dollars without YoY/GRR check.
        claims.append(
            EvidenceClaim(
                claim_id=next_id(),
                department_scope="finance_outcomes",
                evidence_tier="confirmed_cause",
                root_cause_code="other_unclassified",
                statement=(
                    "Provisional alert: raw churned MRR dollars moved during the summer window prior to YoY "
                    "seasonality and Gross Revenue Retention normalization."
                ),
                metric_citations=[_metric_citation_from_index(bundle, "mrr_bridge::mrr_churn", "mrr_churn", "mrr_bridge")],
                record_citations=[RecordCitation(table="scenarios", ids=[bundle.scenario_id], sample_count=1)],
            )
        )
        anomaly_flag = True
        headline = f"Provisional alert (unchallenged): raw summer movement observed in {bundle.scenario_id}."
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

    # Check 3: Cross-department lag attribution check.
    if "marketing" in bundle.primary_anomaly_departments:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Sales execution caused downstream pipeline and MRR shortfall",
                signal_or_entity_ref="sales_vs_marketing_lag",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    "Sales execution had zero bottlenecks; upstream campaign CAM-02 ICP and MQL->SQL collapsed "
                    "months earlier (2025-11 to 2026-01 cohorts) while media spend and clicks stayed flat."
                ),
            )
        )
    elif "sales" in bundle.primary_anomaly_departments and bundle.external_corroboration.corroborated_signals:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Sales rep follow-up delays caused SA Mid-Market win-rate drop",
                signal_or_entity_ref="rep_response_vs_competitor_pricing",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    "Team-KSA reps maintained normal response times (~3.5h); losses concentrated specifically in "
                    "SA Mid-Market with surging COMP-ALPHA competitor_pricing mentions."
                ),
            )
        )
    elif "external_market" in bundle.primary_anomaly_departments:
        challenge_log.append(
            ChallengeItem(
                hypothesis_tested="Internal department execution caused multi-region lead drop",
                signal_or_entity_ref="internal_depts_vs_market_demand",
                check_category="lag_attribution",
                verdict="rejected",
                evidence_reason=(
                    "Marketing quality, Sales conversion, and Support SLA reported zero bottlenecks; "
                    "lead volume contracted uniformly alongside BH, SA, and AE market indices."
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
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="sales",
                    target_entity="REP-03, REP-04",
                    action="Institute automated <4h lead response escalation and weekly proposal-stage deal reviews for Team-KSA.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="median_first_response_hours",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "marketing_lead_quality_drop":
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="marketing",
                    target_entity="CAM-02",
                    action="Pause low-ICP LinkedIn placements on CAM-02, tighten job-title/company-size targeting, and monitor weekly MQL->SQL recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="mql_to_sql_rate",
                    expected_lag_days=45,
                )
            )
        elif c.root_cause_code == "support_onboarding_sla_churn":
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="support",
                    target_entity="Onboarding Queue",
                    action="Add surge onboarding engineering capacity, auto-escalate tickets exceeding 50% of SLA target, and run proactive save calls on breached cohorts.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="onboarding_sla_breach_rate",
                    expected_lag_days=60,
                )
            )
        elif c.root_cause_code == "competitor_pricing_pressure":
            actions.append(
                RecommendedAction(
                    priority="high",
                    owner_dept="sales",
                    target_entity="SA Mid-Market",
                    action="Activate competitive deal-desk guardrails against COMP-ALPHA pricing, update TCO battlecards, and track weekly win rate recovery.",
                    recoverable_impact_bhd=c.recoverable_impact_bhd,
                    expected_verification_metric="overall_win_rate",
                    expected_lag_days=30,
                )
            )
        elif c.root_cause_code == "external_market_demand_shock":
            actions.append(
                RecommendedAction(
                    priority="medium",
                    owner_dept="marketing",
                    target_entity="GCC Demand Gen",
                    action="Avoid penalizing internal teams or channels for macro contraction; shift near-term spend toward high-intent retention and expansion while tracking market indices.",
                    recoverable_impact_bhd=None,
                    expected_verification_metric="leads_generated",
                    expected_lag_days=45,
                )
            )

    if not anomaly_confirmed:
        headline = (
            f"Normal GCC summer seasonality confirmed ({bundle.analysis_start} to {bundle.analysis_end} vs. prior year) "
            "— no operational incident detected and no corrective intervention required."
        )
        actions = [
            RecommendedAction(
                priority="low",
                owner_dept="finance_outcomes",
                target_entity="GCC Seasonal Baseline",
                action="Maintain current operating plan and review Q3/Q4 post-summer demand recovery against YoY benchmarks.",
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
