"""Customer Support & Onboarding Department Pack — SLA, resolution, CSAT, and early cohort churn."""

from __future__ import annotations

from datetime import date, timedelta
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
from backend.app.analytics.db import fetch_all, fetch_one
from backend.app.analytics.metrics_registry import load_metric_registry


class SupportDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "support"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="support",
            display_name="Support & Onboarding Health",
            description="Evaluates ticket volume, first-response and resolution distributions, SLA breach rates, onboarding CSAT, and matured 30-/90-day cohort early churn.",
            owner_role="VP Customer Support",
            entry_mode="support",
            entity_label="Ticket Category / Onboarding Cohort",
            primary_tables=["support_tickets", "subscriptions"],
            kpi_ids=[
                "ticket_volume", "median_resolution_hours", "p90_resolution_hours",
                "sla_breach_rate", "onboarding_sla_breach_rate", "mean_csat",
                "onboarding_csat", "early_30d_churn_rate", "early_90d_churn_rate",
                "support_correlated_churn_lift",
            ],
            chart_specs=[
                {"id": "sla_csat_trend", "type": "dual_bar_line", "title": "Onboarding SLA Breach vs. CSAT"},
                {"id": "cohort_churn", "type": "bar", "title": "90-Day Early Churn by Subscription Cohort"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["support_tickets", "subscriptions"]

    def _query_ticket_stats(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
    ) -> list[dict[str, Any]]:
        return fetch_all(
            conn,
            """
            SELECT
                category,
                COUNT(*) AS ticket_count,
                SUM(CASE WHEN sla_breached THEN 1 ELSE 0 END) AS breached_count,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY first_response_hours)::numeric, 2) AS med_first_hrs,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2) AS med_res_hrs,
                ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY resolution_hours)::numeric, 2) AS p90_res_hrs,
                ROUND(AVG(csat_score)::numeric, 2) AS mean_csat,
                (ARRAY_AGG(ticket_id ORDER BY resolution_hours DESC) FILTER (WHERE sla_breached))[1:8] AS sample_breached_tickets
            FROM support_tickets
            WHERE scenario_id = %s
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY category
            ORDER BY category
            """,
            (scenario_id, start, end),
        )

    def _query_cohort_churn(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
        data_end: date,
    ) -> dict[str, Any]:
        mat_30 = data_end - timedelta(days=30)
        mat_90 = data_end - timedelta(days=90)
        rows = fetch_all(
            conn,
            """
            WITH onb_flags AS (
                SELECT
                    scenario_id,
                    subscription_id,
                    BOOL_OR(sla_breached) AS had_onb_breach
                FROM support_tickets
                WHERE scenario_id = %s AND category = 'onboarding'
                GROUP BY scenario_id, subscription_id
            )
            SELECT
                COUNT(*) FILTER (WHERE s.started_at <= %s) AS matured_30d,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 30) AS churn_30d,
                COUNT(*) FILTER (WHERE s.started_at <= %s) AS matured_90d,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90) AS churn_90d,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90
                                   AND s.churn_reason = 'onboarding_support_issue') AS onb_issue_churn_90d,
                COALESCE(SUM(CASE WHEN s.started_at <= %s AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90
                                  THEN s.mrr_bhd ELSE 0 END), 0) AS churned_mrr_90d,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND COALESCE(f.had_onb_breach, FALSE)) AS breach_cohort_n,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND COALESCE(f.had_onb_breach, FALSE)
                                   AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90) AS breach_cohort_churn,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND NOT COALESCE(f.had_onb_breach, FALSE)) AS clean_cohort_n,
                COUNT(*) FILTER (WHERE s.started_at <= %s AND NOT COALESCE(f.had_onb_breach, FALSE)
                                   AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90) AS clean_cohort_churn,
                (ARRAY_AGG(s.subscription_id ORDER BY s.churned_at)
                    FILTER (WHERE s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90))[1:8] AS sample_churned_subs
            FROM subscriptions s
            LEFT JOIN onb_flags f ON f.scenario_id = s.scenario_id AND f.subscription_id = s.subscription_id
            WHERE s.scenario_id = %s
              AND s.started_at BETWEEN %s AND %s
            """,
            (scenario_id, mat_30, mat_30, mat_90, mat_90, mat_90, mat_90, mat_90, mat_90, mat_90, mat_90, scenario_id, start, end),
        )
        return rows[0]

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
        sc = fetch_one(conn, "SELECT window_end FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        data_end = sc["window_end"] if sc else analysis_end
        is_yoy = analysis_start.month == baseline_start.month
        z_kind = "yoy_robust_z" if is_yoy else "seasonal_robust_z"

        t_curr = {r["category"]: r for r in self._query_ticket_stats(conn, scenario_id, analysis_start, analysis_end)}
        t_base = {r["category"]: r for r in self._query_ticket_stats(conn, scenario_id, baseline_start, baseline_end)}

        # Weekly onboarding series for robust z-tests.
        onb_weekly = fetch_all(
            conn,
            """
            SELECT
                DATE_TRUNC('week', created_at AT TIME ZONE 'Asia/Bahrain')::date AS wk,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY resolution_hours) AS med_res,
                AVG(csat_score) AS mean_csat
            FROM support_tickets
            WHERE scenario_id = %s AND category = 'onboarding'
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY wk
            ORDER BY wk
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        onb_res_series = [float(r["med_res"]) for r in onb_weekly]
        onb_csat_series = [float(r["mean_csat"]) for r in onb_weekly if r["mean_csat"] is not None]

        ch_curr = self._query_cohort_churn(conn, scenario_id, analysis_start, analysis_end, data_end)
        ch_base = self._query_cohort_churn(conn, scenario_id, baseline_start, baseline_end, data_end)

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        sample_ev: dict[str, list[str]] = {"support_tickets": [], "subscriptions": []}
        recoverable_arr = 0.0

        onb_c = t_curr.get("onboarding")
        onb_b = t_base.get("onboarding")
        if onb_c and onb_b:
            breach_tkts = list(onb_c["sample_breached_tickets"] or [])
            res_test = robust_z_score(
                float(onb_c["med_res_hrs"]), onb_res_series or [float(onb_b["med_res_hrs"])],
                test_type=z_kind, alpha=reg.default_alpha, floor=1.0, min_abs_delta=6.0, min_rel_delta=0.40,
                sample_size_current=int(onb_c["ticket_count"]),
                note="Onboarding ticket median resolution hours.",
            )
            sla_test = two_proportion_z_test(
                int(onb_c["breached_count"]), int(onb_c["ticket_count"]),
                int(onb_b["breached_count"]), int(onb_b["ticket_count"]),
                alpha=reg.default_alpha, min_abs_delta=0.15, min_rel_delta=0.50, min_n=reg.min_sample_size,
                note="Onboarding SLA breach rate.",
            )
            csat_test = robust_z_score(
                float(onb_c["mean_csat"]), onb_csat_series or [float(onb_b["mean_csat"])],
                test_type=z_kind, alpha=reg.default_alpha, floor=0.15, min_abs_delta=0.60, min_rel_delta=0.15,
                sample_size_current=int(onb_c["ticket_count"]),
                note="Onboarding mean CSAT score (1-5).",
            )
            f_res = MetricFinding(
                metric_id="median_resolution_hours",
                display_name="Onboarding Median Resolution (Hours)",
                department_id="support",
                scope_type="category",
                scope_label="onboarding",
                stat_test=res_test,
                is_adverse_anomaly=res_test.is_significant and res_test.direction == "higher",
                higher_is_better=False,
                evidence_table="support_tickets",
                evidence_ids=breach_tkts,
            )
            f_sla = MetricFinding(
                metric_id="onboarding_sla_breach_rate",
                display_name="Onboarding SLA Breach Rate",
                department_id="support",
                scope_type="category",
                scope_label="onboarding",
                stat_test=sla_test,
                is_adverse_anomaly=sla_test.is_significant and sla_test.direction == "higher",
                higher_is_better=False,
                evidence_table="support_tickets",
                evidence_ids=breach_tkts,
            )
            f_csat = MetricFinding(
                metric_id="onboarding_csat",
                display_name="Onboarding CSAT Score",
                department_id="support",
                scope_type="category",
                scope_label="onboarding",
                stat_test=csat_test,
                is_adverse_anomaly=csat_test.is_significant and csat_test.direction == "lower",
                higher_is_better=True,
                evidence_table="support_tickets",
                evidence_ids=breach_tkts,
            )
            findings.extend([f_res, f_sla, f_csat])
            for ff in (f_res, f_sla, f_csat):
                if ff.is_adverse_anomaly:
                    adverse.append(ff)
            if f_res.is_adverse_anomaly or f_sla.is_adverse_anomaly:
                sample_ev["support_tickets"].extend(breach_tkts)

        # Cohort 90-day early churn & SLA-breach lift.
        churn_90_test = two_proportion_z_test(
            int(ch_curr["churn_90d"]), int(ch_curr["matured_90d"]),
            int(ch_base["churn_90d"]), int(ch_base["matured_90d"]),
            alpha=reg.default_alpha, min_abs_delta=0.10, min_rel_delta=0.50, min_n=reg.min_sample_size,
            note="Matured 90-day early churn rate (started_at <= data_end - 90d).",
        )
        lift_test = two_proportion_z_test(
            int(ch_curr["breach_cohort_churn"]), int(ch_curr["breach_cohort_n"]),
            int(ch_curr["clean_cohort_churn"]), int(ch_curr["clean_cohort_n"]),
            alpha=reg.default_alpha, min_abs_delta=0.12, min_rel_delta=0.50, min_n=15,
            note="90-day churn comparison: onboarding SLA-breached vs clean subscriptions.",
        )
        churned_sub_ids = list(ch_curr["sample_churned_subs"] or [])
        f_churn = MetricFinding(
            metric_id="early_90d_churn_rate",
            display_name="Early 90-Day Churn Rate",
            department_id="support",
            scope_type="cohort",
            scope_label=f"{analysis_start.strftime('%Y-%m')}..{analysis_end.strftime('%Y-%m')} subs",
            stat_test=churn_90_test,
            is_adverse_anomaly=churn_90_test.is_significant and churn_90_test.direction == "higher",
            higher_is_better=False,
            evidence_table="subscriptions",
            evidence_ids=churned_sub_ids,
        )
        f_lift = MetricFinding(
            metric_id="support_correlated_churn_lift",
            display_name="SLA-Breach Early Churn Lift",
            department_id="support",
            scope_type="cohort",
            scope_label="breached_vs_clean_onboarding",
            stat_test=lift_test,
            is_adverse_anomaly=lift_test.is_significant and lift_test.direction == "higher",
            higher_is_better=False,
            evidence_table="subscriptions",
            evidence_ids=churned_sub_ids,
        )
        findings.extend([f_churn, f_lift])
        if f_churn.is_adverse_anomaly:
            excess_subs = max(0.0, (churn_90_test.current_value - churn_90_test.baseline_value) * int(ch_curr["matured_90d"]))
            avg_churn_mrr = float(ch_curr["churned_mrr_90d"]) / max(1, int(ch_curr["churn_90d"]))
            recoverable_arr = round(excess_subs * avg_churn_mrr * 12.0, 2)
            f_churn.recoverable_impact_bhd = recoverable_arr
            adverse.append(f_churn)
            sample_ev["subscriptions"].extend(churned_sub_ids)
        if f_lift.is_adverse_anomaly:
            adverse.append(f_lift)

        # Require actual onboarding SLA breach degradation so downstream churn caused by another
        # department (e.g., fulfillment delays) or normal baseline variance is never misattributed.
        if any(f.is_adverse_anomaly for f in findings if f.metric_id == "onboarding_sla_breach_rate"):
            breach_rate = (int(onb_c["breached_count"]) / int(onb_c["ticket_count"])) if onb_c and int(onb_c["ticket_count"]) > 0 else 0.0
            bottlenecks.append(
                EntityBottleneck(
                    entity_type="onboarding_cohort",
                    entity_id=f"ONB-{analysis_start.strftime('%Y%m')}-{analysis_end.strftime('%Y%m')}",
                    entity_label=f"Onboarding Cohort ({analysis_start.strftime('%Y-%m')} to {analysis_end.strftime('%Y-%m')})",
                    department_id="support",
                    classification="onboarding_sla_breakdown",
                    summary=(
                        f"Onboarding SLA breach rate rose to {breach_rate:.1%}, resolution median reached "
                        f"{onb_c['med_res_hrs'] if onb_c else 0}h, CSAT fell to {onb_c['mean_csat'] if onb_c else 0}, "
                        f"and 90-day early churn climbed {churn_90_test.baseline_value:.1%} -> "
                        f"{churn_90_test.current_value:.1%} ({ch_curr['churn_90d']} early churns; "
                        f"breached-cohort churn lift={lift_test.delta:+.1%})."
                    ),
                    metrics={
                        "onboarding_sla_breach_rate": round(breach_rate, 4),
                        "onboarding_med_res_hrs": float(onb_c["med_res_hrs"]) if onb_c else None,
                        "onboarding_csat": float(onb_c["mean_csat"]) if onb_c else None,
                        "early_90d_churn_rate": churn_90_test.current_value,
                        "baseline_early_90d_churn_rate": churn_90_test.baseline_value,
                        "early_90d_churned_subs": int(ch_curr["churn_90d"]),
                        "matured_90d_subs": int(ch_curr["matured_90d"]),
                        "breached_cohort_churn_rate": lift_test.current_value,
                        "clean_cohort_churn_rate": lift_test.baseline_value,
                        "churned_mrr_90d_bhd": float(ch_curr["churned_mrr_90d"]),
                    },
                    recoverable_bhd=recoverable_arr,
                    evidence_table="subscriptions",
                    evidence_ids=churned_sub_ids,
                )
            )

        # Department-level summary KPIs.
        tot_tkts = sum(int(v["ticket_count"]) for v in t_curr.values())
        tot_breach = sum(int(v["breached_count"]) for v in t_curr.values())
        onb_breach_rate = (
            int(onb_c["breached_count"]) / int(onb_c["ticket_count"])
            if onb_c and int(onb_c["ticket_count"]) > 0 else None
        )
        weighted_csat = (
            sum(float(v["mean_csat"]) * int(v["ticket_count"]) for v in t_curr.values() if v["mean_csat"] is not None)
            / max(1, tot_tkts)
        )
        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id="support",
            display_name="Support & Onboarding Health",
            health_status=health,
            summary_kpis={
                "ticket_volume": tot_tkts,
                "sla_breach_rate": round(tot_breach / tot_tkts, 4) if tot_tkts > 0 else None,
                "onboarding_sla_breach_rate": round(onb_breach_rate, 4) if onb_breach_rate is not None else None,
                "onboarding_median_resolution_hours": float(onb_c["med_res_hrs"]) if onb_c else None,
                "onboarding_csat": float(onb_c["mean_csat"]) if onb_c else None,
                "mean_csat": round(weighted_csat, 2),
                "early_30d_churn_rate": (
                    round(int(ch_curr["churn_30d"]) / int(ch_curr["matured_30d"]), 4)
                    if int(ch_curr["matured_30d"]) > 0 else None
                ),
                "early_90d_churn_rate": churn_90_test.current_value,
                "early_90d_churned_subs": int(ch_curr["churn_90d"]),
                "support_correlated_churn_lift": lift_test.delta,
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={k: list(dict.fromkeys(v))[:12] for k, v in sample_ev.items() if v},
            recoverable_impact_bhd=round(recoverable_arr, 2),
            notes=["Early 30-/90-day churn restricted strictly to matured subscription cohorts."],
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
        sc = fetch_one(conn, "SELECT window_end FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        data_end = sc["window_end"] if sc else analysis_end
        cats = self._query_ticket_stats(conn, scenario_id, analysis_start, analysis_end)
        ch = self._query_cohort_churn(conn, scenario_id, analysis_start, analysis_end, data_end)
        monthly = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', created_at AT TIME ZONE 'Asia/Bahrain'), 'YYYY-MM') AS month,
                COUNT(*) FILTER (WHERE category = 'onboarding') AS onb_tickets,
                COUNT(*) FILTER (WHERE category = 'onboarding' AND sla_breached) AS onb_breached,
                ROUND(AVG(csat_score) FILTER (WHERE category = 'onboarding')::numeric, 2) AS onb_csat,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY resolution_hours)
                      FILTER (WHERE category = 'onboarding')::numeric, 2) AS onb_med_res
            FROM support_tickets
            WHERE scenario_id = %s
            GROUP BY month
            ORDER BY month
            """,
            (scenario_id,),
        )
        return {
            "department_id": self.department_id,
            "categories": [
                {
                    "category": r["category"],
                    "ticket_count": int(r["ticket_count"]),
                    "sla_breach_rate": round(int(r["breached_count"]) / int(r["ticket_count"]), 4) if int(r["ticket_count"]) > 0 else 0.0,
                    "median_first_response_hours": float(r["med_first_hrs"]),
                    "median_resolution_hours": float(r["med_res_hrs"]),
                    "p90_resolution_hours": float(r["p90_res_hrs"]),
                    "mean_csat": float(r["mean_csat"]) if r["mean_csat"] is not None else None,
                }
                for r in cats
            ],
            "cohort_churn": {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in ch.items() if k != "sample_churned_subs"},
            "monthly_onboarding_trend": [
                {
                    "month": m["month"],
                    "onb_tickets": int(m["onb_tickets"]),
                    "onb_sla_breach_rate": round(int(m["onb_breached"]) / int(m["onb_tickets"]), 4) if int(m["onb_tickets"]) > 0 else 0.0,
                    "onb_csat": float(m["onb_csat"]) if m["onb_csat"] is not None else None,
                    "onb_med_res": float(m["onb_med_res"]) if m["onb_med_res"] is not None else None,
                }
                for m in monthly
            ],
        }
