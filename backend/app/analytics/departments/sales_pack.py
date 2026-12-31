"""Sales Department Pack — rep/team/region/segment funnel, response latency, and fair bottleneck isolation."""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

from backend.app.analytics.anomaly_detector import robust_z_score, two_proportion_z_test
from backend.app.analytics.base_department import (
    BaseDepartmentModule,
    DepartmentDiagnosticResult,
    DepartmentMetadata,
    EntityBottleneck,
    MetricFinding,
)
from backend.app.analytics.db import fetch_all
from backend.app.analytics.metrics_registry import load_metric_registry


class SalesDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "sales"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="sales",
            display_name="Sales Funnel & Execution",
            description="Evaluates rep/team/region/segment response latency, event-based stage conversion (Qualified->Demo->Proposal->Won), cycle length, win/loss reasons, and competitor pressure.",
            owner_role="VP Sales",
            entry_mode="sales",
            entity_label="Sales Rep / Regional Team / Segment",
            primary_tables=["leads", "opportunities", "opportunity_stage_events"],
            kpi_ids=[
                "median_first_response_hours", "p90_first_response_hours", "sql_to_opp_rate",
                "demo_to_proposal_rate", "proposal_to_win_rate", "overall_win_rate",
                "median_sales_cycle_days", "avg_won_acv_bhd",
                "competitor_mention_loss_share", "slow_follow_up_loss_share",
            ],
            chart_specs=[
                {"id": "rep_bottleneck_matrix", "type": "scatter", "title": "Response Time vs. Proposal-to-Win Rate by Rep"},
                {"id": "stage_funnel", "type": "funnel", "title": "Event-History Stage Conversion Funnel"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["leads", "opportunities", "opportunity_stage_events", "competitors"]

    def _query_lead_response(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
        group_col: str,
    ) -> dict[str, dict[str, Any]]:
        rows = fetch_all(
            conn,
            f"""
            SELECT
                {group_col} AS grp,
                COUNT(*) AS leads_count,
                ROUND(AVG(icp_score), 2) AS avg_icp,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                )::numeric, 2) AS med_resp_hrs,
                ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                )::numeric, 2) AS p90_resp_hrs,
                ARRAY_AGG(DISTINCT assigned_rep_id) AS rep_ids,
                MIN(assigned_team) AS team
            FROM leads
            WHERE scenario_id = %s
              AND first_response_at IS NOT NULL
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY {group_col}
            """,
            (scenario_id, start, end),
        )
        return {str(r["grp"]): r for r in rows}

    def _query_opp_funnel(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
        group_expr: str,
    ) -> dict[str, dict[str, Any]]:
        rows = fetch_all(
            conn,
            f"""
            WITH opp_ev AS (
                SELECT
                    scenario_id,
                    opportunity_id,
                    BOOL_OR(stage = 'Demo') AS reached_demo,
                    BOOL_OR(stage = 'Proposal') AS reached_proposal,
                    BOOL_OR(stage = 'Closed Won') AS reached_won
                FROM opportunity_stage_events
                WHERE scenario_id = %s
                GROUP BY scenario_id, opportunity_id
            )
            SELECT
                {group_expr} AS grp,
                COUNT(*) AS closed_opps,
                SUM(CASE WHEN oe.reached_demo THEN 1 ELSE 0 END) AS demo_opps,
                SUM(CASE WHEN oe.reached_proposal THEN 1 ELSE 0 END) AS proposal_opps,
                SUM(CASE WHEN o.outcome = 'won' THEN 1 ELSE 0 END) AS won_opps,
                SUM(CASE WHEN o.outcome = 'lost' THEN 1 ELSE 0 END) AS lost_opps,
                SUM(CASE WHEN o.outcome = 'lost' AND o.loss_reason = 'slow_follow_up' THEN 1 ELSE 0 END) AS slow_losses,
                SUM(CASE WHEN o.outcome = 'lost' AND o.loss_reason = 'competitor_pricing' THEN 1 ELSE 0 END) AS comp_price_losses,
                SUM(CASE WHEN o.outcome = 'lost' AND o.competitor_id IS NOT NULL THEN 1 ELSE 0 END) AS comp_losses,
                COALESCE(SUM(CASE WHEN o.outcome = 'won' THEN o.acv_bhd ELSE 0 END), 0) AS won_acv_bhd,
                ROUND(AVG(CASE WHEN o.outcome = 'won' THEN o.acv_bhd END), 2) AS avg_won_acv_bhd,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (o.closed_at - o.created_at)) / 86400.0
                )::numeric, 1) AS med_cycle_days,
                ARRAY_AGG(DISTINCT o.owner_rep_id) AS rep_ids,
                MIN(o.owner_team) AS team,
                MIN(o.region) AS region,
                (ARRAY_AGG(o.opportunity_id ORDER BY o.closed_at DESC)
                    FILTER (WHERE o.outcome = 'lost'))[1:6] AS sample_lost_opps
            FROM opportunities o
            LEFT JOIN opp_ev oe
              ON oe.scenario_id = o.scenario_id AND oe.opportunity_id = o.opportunity_id
            WHERE o.scenario_id = %s
              AND o.outcome IN ('won', 'lost')
              AND (o.closed_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY {group_expr}
            """,
            (scenario_id, scenario_id, start, end),
        )
        return {str(r["grp"]): r for r in rows}

    def run_diagnostics(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        analysis_start: date,
        analysis_end: date,
        baseline_start: date,
        baseline_end: date,
    ) -> DepartmentDiagnosticResult:
        reg = load_metric_registry()
        is_yoy = analysis_start.month == baseline_start.month
        z_kind = "yoy_robust_z" if is_yoy else "seasonal_robust_z"

        # 1. Rep-level analysis.
        rep_resp_curr = self._query_lead_response(conn, scenario_id, analysis_start, analysis_end, "assigned_rep_id")
        rep_resp_base = self._query_lead_response(conn, scenario_id, baseline_start, baseline_end, "assigned_rep_id")
        rep_opp_curr = self._query_opp_funnel(conn, scenario_id, analysis_start, analysis_end, "o.owner_rep_id")
        rep_opp_base = self._query_opp_funnel(conn, scenario_id, baseline_start, baseline_end, "o.owner_rep_id")

        base_weekly_resp = fetch_all(
            conn,
            """
            SELECT assigned_rep_id,
                   DATE_TRUNC('week', created_at AT TIME ZONE 'Asia/Bahrain')::date AS wk,
                   PERCENTILE_CONT(0.5) WITHIN GROUP (
                       ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                   ) AS med_resp
            FROM leads
            WHERE scenario_id = %s
              AND first_response_at IS NOT NULL
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY assigned_rep_id, wk
            ORDER BY assigned_rep_id, wk
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        resp_series: dict[str, list[float]] = {}
        for row in base_weekly_resp:
            resp_series.setdefault(row["assigned_rep_id"], []).append(float(row["med_resp"]))

        base_weekly_icp = fetch_all(
            conn,
            """
            SELECT assigned_rep_id,
                   DATE_TRUNC('week', created_at AT TIME ZONE 'Asia/Bahrain')::date AS wk,
                   AVG(icp_score) AS avg_icp
            FROM leads
            WHERE scenario_id = %s
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY assigned_rep_id, wk
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        rep_icp_series: dict[str, list[float]] = {}
        for row in base_weekly_icp:
            rep_icp_series.setdefault(row["assigned_rep_id"], []).append(float(row["avg_icp"]))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        sample_ev: dict[str, list[str]] = {"opportunities": [], "leads": []}
        total_recoverable = 0.0

        # Department-wide baseline avg won ACV fallback.
        all_base_won = sum(int(v["won_opps"]) for v in rep_opp_base.values())
        all_base_acv = sum(float(v["won_acv_bhd"]) for v in rep_opp_base.values())
        dept_avg_acv = (all_base_acv / all_base_won) if all_base_won > 0 else 10000.0

        rep_ids = sorted(set(rep_opp_curr.keys()) | set(rep_resp_curr.keys()))
        n_reps = max(1, len(rep_ids))
        bonf_alpha = reg.default_alpha / n_reps

        for rep_id in rep_ids:
            oc = rep_opp_curr.get(rep_id)
            ob = rep_opp_base.get(rep_id)
            rc = rep_resp_curr.get(rep_id)
            rb = rep_resp_base.get(rep_id)
            if not oc or not ob or not rc or not rb:
                continue

            resp_test = robust_z_score(
                float(rc["med_resp_hrs"]),
                resp_series.get(rep_id, [float(rb["med_resp_hrs"])]),
                test_type=z_kind,
                alpha=reg.default_alpha,
                floor=0.8,
                min_abs_delta=6.0,
                min_rel_delta=0.40,
                sample_size_current=int(rc["leads_count"]),
                note=f"Rep {rep_id} median first response time (hours).",
            )
            icp_test = robust_z_score(
                float(rc["avg_icp"]),
                rep_icp_series.get(rep_id, [float(rb["avg_icp"])]),
                test_type=z_kind,
                alpha=reg.default_alpha,
                floor=2.0,
                min_abs_delta=8.0,
                min_rel_delta=0.12,
                sample_size_current=int(rc["leads_count"]),
                note=f"Upstream lead quality (avg ICP) assigned to {rep_id}.",
            )
            prop_win_test = two_proportion_z_test(
                int(oc["won_opps"]), int(oc["proposal_opps"]),
                int(ob["won_opps"]), int(ob["proposal_opps"]),
                alpha=reg.default_alpha, min_abs_delta=0.12, min_rel_delta=0.25, min_n=reg.min_sample_size,
                note=f"Rep {rep_id} Proposal->Closed Won conversion (opportunity_stage_events).",
            )
            slow_test = two_proportion_z_test(
                int(oc["slow_losses"]), int(oc["lost_opps"]),
                int(ob["slow_losses"]), int(ob["lost_opps"]),
                alpha=reg.default_alpha, min_abs_delta=0.15, min_rel_delta=0.50, min_n=15,
                note=f"Rep {rep_id} share of lost deals citing slow_follow_up.",
            )
            comp_test = two_proportion_z_test(
                int(oc["comp_price_losses"]), int(oc["lost_opps"]),
                int(ob["comp_price_losses"]), int(ob["lost_opps"]),
                alpha=reg.default_alpha, min_abs_delta=0.15, min_rel_delta=0.50, min_n=15,
                note=f"Rep {rep_id} share of lost deals citing competitor_pricing.",
            )

            resp_adv = resp_test.is_significant and resp_test.direction == "higher"
            slow_adv = slow_test.is_significant and slow_test.direction == "higher"
            comp_adv = comp_test.is_significant and comp_test.direction == "higher"
            icp_drag = icp_test.is_significant and icp_test.direction == "lower"
            prop_sig_raw = prop_win_test.is_significant and prop_win_test.direction == "lower"
            # Guard standalone rep win-rate tests against multiple-testing false alarms.
            corroborated_rep_shift = resp_adv or slow_adv or comp_adv or icp_drag
            prop_adv = prop_sig_raw and (corroborated_rep_shift or prop_win_test.p_value < bonf_alpha)

            lost_ids = list(oc["sample_lost_opps"] or [])
            rf = MetricFinding(
                metric_id="median_first_response_hours",
                display_name="Median First Response Time (Hours)",
                department_id="sales",
                scope_type="rep",
                scope_label=rep_id,
                stat_test=resp_test,
                is_adverse_anomaly=resp_adv,
                higher_is_better=False,
                evidence_table="opportunities",
                evidence_ids=lost_ids,
            )
            pf = MetricFinding(
                metric_id="proposal_to_win_rate",
                display_name="Proposal to Closed-Won Rate",
                department_id="sales",
                scope_type="rep",
                scope_label=rep_id,
                stat_test=prop_win_test,
                is_adverse_anomaly=prop_adv,
                higher_is_better=True,
                evidence_table="opportunities",
                evidence_ids=lost_ids,
            )
            sf = MetricFinding(
                metric_id="slow_follow_up_loss_share",
                display_name="Slow Follow-Up Loss Share",
                department_id="sales",
                scope_type="rep",
                scope_label=rep_id,
                stat_test=slow_test,
                is_adverse_anomaly=slow_adv,
                higher_is_better=False,
                evidence_table="opportunities",
                evidence_ids=lost_ids,
            )
            findings.extend([rf, pf, sf])

            if resp_adv or prop_adv or slow_adv:
                base_wr = int(ob["won_opps"]) / max(1, int(ob["closed_opps"]))
                curr_wr = int(oc["won_opps"]) / max(1, int(oc["closed_opps"]))
                avg_acv = float(ob["avg_won_acv_bhd"]) if ob["avg_won_acv_bhd"] is not None else dept_avg_acv
                rec_arr = round(max(0.0, (base_wr - curr_wr) * int(oc["closed_opps"]) * avg_acv), 2)

                if icp_drag:
                    cls = "upstream_lead_drag"
                elif comp_adv and not resp_adv:
                    cls = "external_competitor_drag"
                else:
                    cls = "execution_gap"
                    total_recoverable += rec_arr

                if resp_adv:
                    adverse.append(rf)
                if prop_adv:
                    pf.recoverable_impact_bhd = rec_arr
                    adverse.append(pf)
                if slow_adv:
                    adverse.append(sf)
                sample_ev["opportunities"].extend(lost_ids[:4])

                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="rep",
                        entity_id=rep_id,
                        entity_label=rep_id,
                        department_id="sales",
                        classification=cls,
                        summary=(
                            f"{rep_id} median response {rb['med_resp_hrs']}h -> {rc['med_resp_hrs']}h, "
                            f"proposal-to-win {prop_win_test.baseline_value:.1%} -> {prop_win_test.current_value:.1%}, "
                            f"slow_follow_up loss share {slow_test.baseline_value:.1%} -> {slow_test.current_value:.1%}, "
                            f"assigned lead ICP={rc['avg_icp']}."
                        ),
                        metrics={
                            "team": rc.get("team") or oc.get("team") or "",
                            "region": oc.get("region") or "",
                            "med_resp_hrs": float(rc["med_resp_hrs"]),
                            "p90_resp_hrs": float(rc["p90_resp_hrs"]),
                            "baseline_med_resp_hrs": float(rb["med_resp_hrs"]),
                            "proposal_to_win_rate": prop_win_test.current_value,
                            "baseline_proposal_to_win_rate": prop_win_test.baseline_value,
                            "overall_win_rate": round(curr_wr, 4),
                            "baseline_overall_win_rate": round(base_wr, 4),
                            "slow_follow_up_loss_share": slow_test.current_value,
                            "competitor_pricing_loss_share": comp_test.current_value,
                            "assigned_lead_avg_icp": float(rc["avg_icp"]),
                            "closed_opps": int(oc["closed_opps"]),
                        },
                        recoverable_bhd=rec_arr if cls == "execution_gap" else 0.0,
                        evidence_table="opportunities",
                        evidence_ids=lost_ids,
                    )
                )

        # 2. Region x Segment analysis (isolates external competitor pricing shocks like S4).
        rs_curr = self._query_opp_funnel(conn, scenario_id, analysis_start, analysis_end, "o.region || '::' || o.segment")
        rs_base = self._query_opp_funnel(conn, scenario_id, baseline_start, baseline_end, "o.region || '::' || o.segment")
        for key in sorted(rs_curr.keys()):
            oc = rs_curr[key]
            ob = rs_base.get(key)
            if not ob:
                continue
            region, segment = key.split("::")
            wr_test = two_proportion_z_test(
                int(oc["won_opps"]), int(oc["closed_opps"]),
                int(ob["won_opps"]), int(ob["closed_opps"]),
                alpha=reg.default_alpha, min_abs_delta=0.10, min_rel_delta=0.25, min_n=reg.min_sample_size,
                note=f"Overall win rate for {region} {segment}.",
            )
            cp_test = two_proportion_z_test(
                int(oc["comp_price_losses"]), int(oc["lost_opps"]),
                int(ob["comp_price_losses"]), int(ob["lost_opps"]),
                alpha=reg.default_alpha, min_abs_delta=0.15, min_rel_delta=0.50, min_n=15,
                note=f"Competitor pricing loss share for {region} {segment}.",
            )
            wr_adv = wr_test.is_significant and wr_test.direction == "lower"
            cp_adv = cp_test.is_significant and cp_test.direction == "higher"
            lost_ids = list(oc["sample_lost_opps"] or [])
            if cp_adv and wr_adv:
                avg_acv = float(ob["avg_won_acv_bhd"]) if ob["avg_won_acv_bhd"] is not None else dept_avg_acv
                rec_arr = round(max(0.0, (wr_test.baseline_value - wr_test.current_value) * int(oc["closed_opps"]) * avg_acv), 2)
                total_recoverable += rec_arr

                wf = MetricFinding(
                    metric_id="overall_win_rate",
                    display_name="Overall Opportunity Win Rate",
                    department_id="sales",
                    scope_type="region_segment",
                    scope_label=f"{region} {segment}",
                    stat_test=wr_test,
                    is_adverse_anomaly=True,
                    higher_is_better=True,
                    evidence_table="opportunities",
                    evidence_ids=lost_ids,
                    recoverable_impact_bhd=rec_arr,
                )
                cf = MetricFinding(
                    metric_id="competitor_mention_loss_share",
                    display_name="Competitor Pricing Loss Share",
                    department_id="sales",
                    scope_type="region_segment",
                    scope_label=f"{region} {segment}",
                    stat_test=cp_test,
                    is_adverse_anomaly=True,
                    higher_is_better=False,
                    evidence_table="opportunities",
                    evidence_ids=lost_ids,
                )
                findings.extend([wf, cf])
                adverse.extend([wf, cf])
                sample_ev["opportunities"].extend(lost_ids[:6])
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="region_segment",
                        entity_id=key,
                        entity_label=f"{region} — {segment}",
                        department_id="sales",
                        classification="external_competitor_drag",
                        summary=(
                            f"{region} {segment} win rate dropped {wr_test.baseline_value:.1%} -> "
                            f"{wr_test.current_value:.1%} while competitor_pricing losses jumped "
                            f"{cp_test.baseline_value:.1%} -> {cp_test.current_value:.1%}."
                        ),
                        metrics={
                            "region": region,
                            "segment": segment,
                            "overall_win_rate": wr_test.current_value,
                            "baseline_overall_win_rate": wr_test.baseline_value,
                            "competitor_pricing_loss_share": cp_test.current_value,
                            "baseline_competitor_pricing_loss_share": cp_test.baseline_value,
                            "closed_opps": int(oc["closed_opps"]),
                        },
                        recoverable_bhd=rec_arr,
                        evidence_table="opportunities",
                        evidence_ids=lost_ids,
                    )
                )

        # Department-level summary KPIs.
        tot_closed = sum(int(v["closed_opps"]) for v in rep_opp_curr.values())
        tot_demo = sum(int(v["demo_opps"]) for v in rep_opp_curr.values())
        tot_prop = sum(int(v["proposal_opps"]) for v in rep_opp_curr.values())
        tot_won = sum(int(v["won_opps"]) for v in rep_opp_curr.values())
        tot_lost = sum(int(v["lost_opps"]) for v in rep_opp_curr.values())
        tot_arr = sum(float(v["won_acv_bhd"]) for v in rep_opp_curr.values())
        tot_comp_losses = sum(int(v["comp_price_losses"]) for v in rep_opp_curr.values())
        tot_slow_losses = sum(int(v["slow_losses"]) for v in rep_opp_curr.values())

        overall_resp_row = fetch_all(
            conn,
            """
            SELECT
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                )::numeric, 2) AS med_resp,
                ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                )::numeric, 2) AS p90_resp
            FROM leads
            WHERE scenario_id = %s
              AND first_response_at IS NOT NULL
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            """,
            (scenario_id, analysis_start, analysis_end),
        )[0]

        has_real_issue = any(b.classification in ("execution_gap", "external_competitor_drag") for b in bottlenecks)
        health = "critical" if has_real_issue else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id="sales",
            display_name="Sales Funnel & Execution",
            health_status=health,
            summary_kpis={
                "closed_opps": tot_closed,
                "won_opps": tot_won,
                "lost_opps": tot_lost,
                "demo_to_proposal_rate": round(tot_prop / tot_demo, 4) if tot_demo > 0 else None,
                "proposal_to_win_rate": round(tot_won / tot_prop, 4) if tot_prop > 0 else None,
                "overall_win_rate": round(tot_won / tot_closed, 4) if tot_closed > 0 else None,
                "booked_new_arr_bhd": round(tot_arr, 2),
                "avg_won_acv_bhd": round(tot_arr / tot_won, 2) if tot_won > 0 else None,
                "median_first_response_hours": float(overall_resp_row["med_resp"]) if overall_resp_row["med_resp"] is not None else None,
                "p90_first_response_hours": float(overall_resp_row["p90_resp"]) if overall_resp_row["p90_resp"] is not None else None,
                "competitor_pricing_loss_share": round(tot_comp_losses / tot_lost, 4) if tot_lost > 0 else None,
                "slow_follow_up_loss_share": round(tot_slow_losses / tot_lost, 4) if tot_lost > 0 else None,
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={k: list(dict.fromkeys(v))[:12] for k, v in sample_ev.items() if v},
            recoverable_impact_bhd=round(total_recoverable, 2),
            notes=["Stage conversion rates computed strictly from opportunity_stage_events."],
        )

    def get_explorer_payload(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        analysis_start: date,
        analysis_end: date,
        baseline_start: date,
        baseline_end: date,
    ) -> dict[str, Any]:
        rep_resp = self._query_lead_response(conn, scenario_id, analysis_start, analysis_end, "assigned_rep_id")
        rep_opp = self._query_opp_funnel(conn, scenario_id, analysis_start, analysis_end, "o.owner_rep_id")
        team_resp = self._query_lead_response(conn, scenario_id, analysis_start, analysis_end, "assigned_team")
        team_opp = self._query_opp_funnel(conn, scenario_id, analysis_start, analysis_end, "o.owner_team")
        rs_opp = self._query_opp_funnel(conn, scenario_id, analysis_start, analysis_end, "o.region || '::' || o.segment")

        teams = []
        for team_name in sorted(set(team_resp.keys()) | set(team_opp.keys())):
            tr = team_resp.get(team_name, {})
            to = team_opp.get(team_name, {})
            closed = int(to.get("closed_opps", 0))
            prop = int(to.get("proposal_opps", 0))
            won = int(to.get("won_opps", 0))
            lost = int(to.get("lost_opps", 0))
            rep_ids_union = set(tr.get("rep_ids") or []) | set(to.get("rep_ids") or [])
            teams.append(
                {
                    "team": team_name,
                    "rep_count": len(rep_ids_union),
                    "leads_count": int(tr.get("leads_count", 0)),
                    "avg_icp_score": float(tr["avg_icp"]) if tr.get("avg_icp") is not None else None,
                    "median_first_response_hours": float(tr["med_resp_hrs"]) if tr.get("med_resp_hrs") is not None else None,
                    "p90_first_response_hours": float(tr["p90_resp_hrs"]) if tr.get("p90_resp_hrs") is not None else None,
                    "closed_opps": closed,
                    "won_opps": won,
                    "proposal_to_win_rate": round(won / prop, 4) if prop > 0 else None,
                    "overall_win_rate": round(won / closed, 4) if closed > 0 else None,
                    "slow_follow_up_loss_share": round(int(to.get("slow_losses", 0)) / lost, 4) if lost > 0 else None,
                    "competitor_pricing_loss_share": round(int(to.get("comp_price_losses", 0)) / lost, 4) if lost > 0 else None,
                    "booked_new_arr_bhd": round(float(to.get("won_acv_bhd", 0.0)), 2),
                }
            )

        reps = []
        for rep_id in sorted(set(rep_resp.keys()) | set(rep_opp.keys())):
            rr = rep_resp.get(rep_id, {})
            ro = rep_opp.get(rep_id, {})
            closed = int(ro.get("closed_opps", 0))
            prop = int(ro.get("proposal_opps", 0))
            won = int(ro.get("won_opps", 0))
            lost = int(ro.get("lost_opps", 0))
            reps.append(
                {
                    "rep_id": rep_id,
                    "team": rr.get("team") or ro.get("team"),
                    "leads_count": int(rr.get("leads_count", 0)),
                    "avg_icp_score": float(rr["avg_icp"]) if rr.get("avg_icp") is not None else None,
                    "median_first_response_hours": float(rr["med_resp_hrs"]) if rr.get("med_resp_hrs") is not None else None,
                    "p90_first_response_hours": float(rr["p90_resp_hrs"]) if rr.get("p90_resp_hrs") is not None else None,
                    "closed_opps": closed,
                    "won_opps": won,
                    "proposal_to_win_rate": round(won / prop, 4) if prop > 0 else None,
                    "overall_win_rate": round(won / closed, 4) if closed > 0 else None,
                    "slow_follow_up_loss_share": round(int(ro.get("slow_losses", 0)) / lost, 4) if lost > 0 else None,
                    "competitor_pricing_loss_share": round(int(ro.get("comp_price_losses", 0)) / lost, 4) if lost > 0 else None,
                    "booked_new_arr_bhd": round(float(ro.get("won_acv_bhd", 0.0)), 2),
                }
            )

        segments = []
        for key, ro in sorted(rs_opp.items()):
            region, segment = key.split("::")
            closed = int(ro["closed_opps"])
            won = int(ro["won_opps"])
            lost = int(ro["lost_opps"])
            segments.append(
                {
                    "region": region,
                    "segment": segment,
                    "closed_opps": closed,
                    "won_opps": won,
                    "overall_win_rate": round(won / closed, 4) if closed > 0 else None,
                    "competitor_pricing_loss_share": round(int(ro["comp_price_losses"]) / lost, 4) if lost > 0 else None,
                    "booked_new_arr_bhd": round(float(ro["won_acv_bhd"]), 2),
                }
            )

        return {
            "department_id": self.department_id,
            "teams": teams,
            "reps": reps,
            "region_segments": segments,
        }
