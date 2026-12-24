"""HR & Workforce Capacity Department Pack — strictly aggregate team/desk level (zero individual surveillance)."""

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


class HrCapacityDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "hr_capacity"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="hr_capacity",
            display_name="HR & Workforce Capacity",
            description=(
                "Tracks strictly team/desk-level vacancies, workload-to-capacity ratios, average onboarding ramp time, "
                "and team attrition to separate structural staffing deficits from execution performance."
            ),
            owner_role="CHRO / People Ops",
            entry_mode="hr_capacity",
            entity_label="Regional Desk / Team",
            primary_tables=["team_capacity_monthly"],
            kpi_ids=[
                "vacancy_rate",
                "workload_to_capacity_ratio",
                "avg_ramp_months",
                "team_attrition_rate",
                "active_vs_planned_headcount_ratio",
            ],
            chart_specs=[
                {"id": "team_capacity_bar", "type": "dual_bar_line", "title": "Desk Vacancy Rate vs. Workload / Capacity"},
                {"id": "capacity_trend", "type": "line", "title": "24-Month Regional Desk Utilization Trend"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["team_capacity_monthly"]

    def _query_team_summary(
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
                department_id,
                team_name,
                region,
                COUNT(*) AS month_count,
                SUM(planned_headcount) AS planned_fte_months,
                SUM(active_headcount) AS active_fte_months,
                SUM(open_vacancies) AS vacancy_fte_months,
                ROUND(AVG(planned_headcount)::numeric, 1) AS avg_planned,
                ROUND(AVG(active_headcount)::numeric, 1) AS avg_active,
                ROUND(AVG(open_vacancies)::numeric, 1) AS avg_vacancies,
                ROUND(AVG(avg_ramp_months)::numeric, 2) AS avg_ramp_months,
                ROUND((SUM(monthly_workload_units) / NULLIF(SUM(monthly_capacity_units), 0))::numeric, 3) AS workload_to_capacity_ratio,
                SUM(team_attrition_events) AS attrition_events,
                (ARRAY_AGG(capacity_id ORDER BY month_date DESC))[1:6] AS sample_capacity_ids
            FROM team_capacity_monthly
            WHERE scenario_id = %s
              AND month_date BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date
            GROUP BY department_id, team_name, region
            ORDER BY department_id, team_name
            """,
            (scenario_id, start, end),
        )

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

        curr_rows = self._query_team_summary(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_team_summary(conn, scenario_id, baseline_start, baseline_end)
        base_map = {(r["department_id"], r["team_name"]): r for r in base_rows}

        base_monthly = fetch_all(
            conn,
            """
            SELECT department_id, team_name, month_date, workload_to_capacity_ratio, avg_ramp_months
            FROM team_capacity_monthly
            WHERE scenario_id = %s
              AND month_date BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date
            ORDER BY department_id, team_name, month_date
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        util_series: dict[tuple[str, str], list[float]] = {}
        ramp_series: dict[tuple[str, str], list[float]] = {}
        for br in base_monthly:
            key = (br["department_id"], br["team_name"])
            util_series.setdefault(key, []).append(float(br["workload_to_capacity_ratio"]))
            ramp_series.setdefault(key, []).append(float(br["avg_ramp_months"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_cap_ids: list[str] = []
        total_est_bhd = 0.0

        tot_plan = sum(int(r["planned_fte_months"]) for r in curr_rows)
        tot_active = sum(int(r["active_fte_months"]) for r in curr_rows)
        tot_vac = sum(int(r["vacancy_fte_months"]) for r in curr_rows)
        tot_attr = sum(int(r["attrition_events"]) for r in curr_rows)
        avg_util = (
            sum(float(r["workload_to_capacity_ratio"]) * int(r["planned_fte_months"]) for r in curr_rows) / max(1, tot_plan)
        )
        avg_ramp = (
            sum(float(r["avg_ramp_months"]) * int(r["planned_fte_months"]) for r in curr_rows) / max(1, tot_plan)
        )

        for row in curr_rows:
            key = (row["department_id"], row["team_name"])
            base = base_map.get(key)
            if not base:
                continue
            scope = f"{row['team_name']} ({row['department_id']})"
            curr_plan = int(row["planned_fte_months"])
            base_plan = int(base["planned_fte_months"])
            curr_vac = int(row["vacancy_fte_months"])
            base_vac = int(base["vacancy_fte_months"])
            curr_util = float(row["workload_to_capacity_ratio"])
            curr_ramp = float(row["avg_ramp_months"])

            vac_test = two_proportion_z_test(
                curr_vac,
                curr_plan,
                base_vac,
                base_plan,
                alpha=alpha_bonf,
                min_n=15,
                min_abs_delta=0.12,
                min_rel_delta=0.60,
            )
            util_test = robust_z_score(
                curr_util,
                util_series.get(key, [float(base["workload_to_capacity_ratio"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.05,
                min_abs_delta=0.18,
                min_rel_delta=0.18,
                sample_size_current=int(row["month_count"]),
                min_baseline_points=2,
            )
            ramp_test = robust_z_score(
                curr_ramp,
                ramp_series.get(key, [float(base["avg_ramp_months"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.35,
                min_abs_delta=0.8,
                min_rel_delta=0.25,
                sample_size_current=int(row["month_count"]),
                min_baseline_points=2,
            )

            vac_adv = vac_test.is_significant and vac_test.direction == "higher"
            util_adv = util_test.is_significant and util_test.direction == "higher"
            ramp_adv = ramp_test.is_significant and ramp_test.direction == "higher"
            cap_ids = list(row["sample_capacity_ids"] or [])

            # Capacity-linked SLA risk estimate: BHD 6,500 annualized pipeline/retention exposure per unfilled FTE above baseline.
            extra_vac_fte = max(0.0, float(row["avg_vacancies"]) - float(base["avg_vacancies"]))
            est_risk_bhd = round(extra_vac_fte * 6500.0, 2)

            f_vac = MetricFinding(
                metric_id="vacancy_rate",
                display_name="Desk Vacancy Rate",
                department_id=self.department_id,
                scope_type="team",
                scope_label=scope,
                stat_test=vac_test,
                is_adverse_anomaly=vac_adv,
                higher_is_better=False,
                evidence_table="team_capacity_monthly",
                evidence_ids=cap_ids,
                recoverable_impact_bhd=est_risk_bhd if vac_adv else 0.0,
            )
            f_util = MetricFinding(
                metric_id="workload_to_capacity_ratio",
                display_name="Workload / Capacity Ratio",
                department_id=self.department_id,
                scope_type="team",
                scope_label=scope,
                stat_test=util_test,
                is_adverse_anomaly=util_adv,
                higher_is_better=False,
                evidence_table="team_capacity_monthly",
                evidence_ids=cap_ids,
                recoverable_impact_bhd=est_risk_bhd if util_adv else 0.0,
            )
            f_ramp = MetricFinding(
                metric_id="avg_ramp_months",
                display_name="Average Desk Ramp Time (Months)",
                department_id=self.department_id,
                scope_type="team",
                scope_label=scope,
                stat_test=ramp_test,
                is_adverse_anomaly=ramp_adv,
                higher_is_better=False,
                evidence_table="team_capacity_monthly",
                evidence_ids=cap_ids,
            )

            for ff in (f_vac, f_util, f_ramp):
                findings.append(ff)
                if ff.is_adverse_anomaly:
                    adverse.append(ff)

            if vac_adv and util_adv:
                total_est_bhd += est_risk_bhd
                ev_cap_ids.extend(cap_ids[:4])
                curr_vac_rate = curr_vac / max(1, curr_plan)
                base_vac_rate = base_vac / max(1, base_plan)
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="team",
                        entity_id=row["team_name"],
                        entity_label=scope,
                        department_id=self.department_id,
                        classification="team_capacity_deficit",
                        summary=(
                            f"{scope} ran at {curr_vac_rate:.1%} vacancy rate (baseline {base_vac_rate:.1%}) and "
                            f"{curr_util:.2f}x workload-to-capacity (baseline {float(base['workload_to_capacity_ratio']):.2f}x). "
                            f"Structural desk understaffing explains downstream response/backlog drag without attributing blame to active staff."
                        ),
                        metrics={
                            "team_name": row["team_name"],
                            "owner_department": row["department_id"],
                            "region": row["region"],
                            "avg_planned": float(row["avg_planned"]),
                            "avg_active": float(row["avg_active"]),
                            "avg_vacancies": float(row["avg_vacancies"]),
                            "vacancy_rate": round(curr_vac_rate, 4),
                            "baseline_vacancy_rate": round(base_vac_rate, 4),
                            "workload_to_capacity_ratio": curr_util,
                            "baseline_workload_to_capacity_ratio": float(base["workload_to_capacity_ratio"]),
                            "avg_ramp_months": curr_ramp,
                        },
                        recoverable_bhd=est_risk_bhd,
                        evidence_table="team_capacity_monthly",
                        evidence_ids=cap_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="HR & Workforce Capacity",
            health_status=health,
            summary_kpis={
                "vacancy_rate": round(tot_vac / max(1, tot_plan), 4),
                "active_vs_planned_headcount_ratio": round(tot_active / max(1, tot_plan), 4),
                "workload_to_capacity_ratio": round(avg_util, 3),
                "avg_ramp_months": round(avg_ramp, 2),
                "team_attrition_rate": round(tot_attr / max(1, tot_plan), 4),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"team_capacity_monthly": list(dict.fromkeys(ev_cap_ids))[:12]},
            recoverable_impact_bhd=round(total_est_bhd, 2),
            notes=[
                "Strictly aggregate team/desk-level capacity metrics — zero individual employee tracking or surveillance.",
            ],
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
        teams = self._query_team_summary(conn, scenario_id, analysis_start, analysis_end)
        for r in teams:
            plan = max(1, int(r["planned_fte_months"]))
            r["vacancy_rate"] = round(int(r["vacancy_fte_months"]) / plan, 4)
            r["active_vs_planned_headcount_ratio"] = round(int(r["active_fte_months"]) / plan, 4)
            r["team_attrition_rate"] = round(int(r["attrition_events"]) / plan, 4)
            for k in ("avg_planned", "avg_active", "avg_vacancies", "avg_ramp_months", "workload_to_capacity_ratio"):
                r[k] = float(r[k])

        monthly_trend = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(month_date, 'YYYY-MM') AS month,
                ROUND((SUM(open_vacancies)::numeric / NULLIF(SUM(planned_headcount), 0)), 4) AS vacancy_rate,
                ROUND((SUM(monthly_workload_units) / NULLIF(SUM(monthly_capacity_units), 0))::numeric, 3) AS workload_to_capacity_ratio,
                ROUND(AVG(avg_ramp_months)::numeric, 2) AS avg_ramp_months
            FROM team_capacity_monthly
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        for r in monthly_trend:
            r["vacancy_rate"] = float(r["vacancy_rate"] or 0.0)
            r["workload_to_capacity_ratio"] = float(r["workload_to_capacity_ratio"] or 0.0)
            r["avg_ramp_months"] = float(r["avg_ramp_months"] or 0.0)

        return {
            "team_capacity_table": teams,
            "monthly_trend": monthly_trend,
            "governance_policy_note": (
                "All workforce capacity analytics operate strictly at regional desk/team aggregates. "
                "No individual employee performance scoring or surveillance data is stored or displayed."
            ),
        }
