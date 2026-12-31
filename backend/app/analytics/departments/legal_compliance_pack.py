"""Legal, Risk & Compliance Department Pack — contract redline cycle times, review SLAs, and compliance blockers."""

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


class LegalComplianceDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "legal_compliance"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="legal_compliance",
            display_name="Legal, Risk & Compliance",
            description=(
                "Tracks contract redline turnaround cycles, legal review SLA breaches, compliance exceptions, "
                "and blocked ARR exposure by GCC region and customer segment."
            ),
            owner_role="General Counsel",
            entry_mode="legal_compliance",
            entity_label="Region × Segment Contract Cohort",
            primary_tables=["legal_contracts", "opportunities"],
            kpi_ids=[
                "legal_redline_cycle_days",
                "legal_sla_breach_rate",
                "compliance_exception_rate",
                "legal_blocked_acv_bhd",
            ],
            chart_specs=[
                {"id": "legal_redline_sla", "type": "dual_bar_line", "title": "Median Redline Days vs. SLA Breach %"},
                {"id": "legal_blockers", "type": "bar", "title": "Contract Clause Blocker Breakdown"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["legal_contracts", "opportunities"]

    def _query_cohort_stats(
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
                region,
                segment,
                COUNT(*) AS contract_count,
                COUNT(*) FILTER (WHERE sla_breached) AS breached_count,
                COUNT(*) FILTER (WHERE compliance_exception) AS exception_count,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY redline_cycle_days)::numeric, 2) AS med_redline_days,
                ROUND(AVG(sla_target_days)::numeric, 2) AS sla_target_days,
                ROUND(COALESCE(SUM(contract_value_bhd) FILTER (WHERE sla_breached), 0)::numeric, 2) AS breached_acv_bhd,
                (ARRAY_AGG(contract_id ORDER BY redline_cycle_days DESC) FILTER (WHERE sla_breached))[1:8] AS sample_contract_ids
            FROM legal_contracts
            WHERE scenario_id = %s AND submitted_date BETWEEN %s AND %s
            GROUP BY region, segment
            ORDER BY region, segment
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

        curr_rows = self._query_cohort_stats(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_cohort_stats(conn, scenario_id, baseline_start, baseline_end)
        base_map = {(r["region"], r["segment"]): r for r in base_rows}

        base_monthly = fetch_all(
            conn,
            """
            SELECT
                region,
                segment,
                DATE_TRUNC('month', submitted_date)::date AS mo,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY redline_cycle_days) AS med_days
            FROM legal_contracts
            WHERE scenario_id = %s AND submitted_date BETWEEN %s AND %s
            GROUP BY region, segment, mo
            ORDER BY region, segment, mo
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        base_red_s: dict[tuple[str, str], list[float]] = {}
        for mr in base_monthly:
            base_red_s.setdefault((mr["region"], mr["segment"]), []).append(float(mr["med_days"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        blocker_rows = fetch_all(
            conn,
            """
            SELECT region, segment, blocker_type, COUNT(*) AS cnt
            FROM legal_contracts
            WHERE scenario_id = %s
              AND submitted_date BETWEEN %s AND %s
              AND sla_breached
              AND blocker_type IS NOT NULL
            GROUP BY region, segment, blocker_type
            ORDER BY region, segment, cnt DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        top_blockers_map: dict[tuple[str, str], list[str]] = {}
        for br in blocker_rows:
            k = (br["region"], br["segment"])
            if len(top_blockers_map.setdefault(k, [])) < 3:
                top_blockers_map[k].append(str(br["blocker_type"]))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_con_ids: list[str] = []
        total_risk_bhd = 0.0

        tot_con = sum(int(r["contract_count"]) for r in curr_rows)
        tot_br = sum(int(r["breached_count"]) for r in curr_rows)
        tot_exc = sum(int(r["exception_count"]) for r in curr_rows)
        tot_acv_br = sum(float(r["breached_acv_bhd"]) for r in curr_rows)
        avg_med = sum(float(r["med_redline_days"]) * int(r["contract_count"]) for r in curr_rows) / max(1, tot_con)

        for row in curr_rows:
            key = (row["region"], row["segment"])
            base = base_map.get(key)
            if not base:
                continue
            curr_n = int(row["contract_count"])
            base_n = int(base["contract_count"])
            if curr_n < 15 or base_n < 15:
                continue

            scope_label = f"{row['region']} {row['segment']}"
            br_test = two_proportion_z_test(
                int(row["breached_count"]),
                curr_n,
                int(base["breached_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.15,
                min_rel_delta=0.60,
            )
            exc_test = two_proportion_z_test(
                int(row["exception_count"]),
                curr_n,
                int(base["exception_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.12,
                min_rel_delta=0.60,
            )
            red_test = robust_z_score(
                float(row["med_redline_days"]),
                base_red_s.get(key, [float(base["med_redline_days"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.8,
                min_abs_delta=3.0,
                min_rel_delta=0.40,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )

            br_adv = br_test.is_significant and br_test.direction == "higher"
            exc_adv = exc_test.is_significant and exc_test.direction == "higher"
            red_adv = red_test.is_significant and red_test.direction == "higher"

            con_ids = list(row["sample_contract_ids"] or [])
            slippage_risk_bhd = round(float(row["breached_acv_bhd"]) * 0.15, 2) if (br_adv and red_adv) else 0.0

            f_red = MetricFinding(
                metric_id="legal_redline_cycle_days",
                display_name="Legal Redline Cycle Time (Days)",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope_label,
                stat_test=red_test,
                is_adverse_anomaly=red_adv,
                higher_is_better=False,
                evidence_table="legal_contracts",
                evidence_ids=con_ids,
                recoverable_impact_bhd=slippage_risk_bhd,
            )
            f_br = MetricFinding(
                metric_id="legal_sla_breach_rate",
                display_name="Legal Review SLA Breach Rate",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope_label,
                stat_test=br_test,
                is_adverse_anomaly=br_adv,
                higher_is_better=False,
                evidence_table="legal_contracts",
                evidence_ids=con_ids,
                recoverable_impact_bhd=slippage_risk_bhd,
            )
            f_exc = MetricFinding(
                metric_id="compliance_exception_rate",
                display_name="Compliance Exception Rate",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope_label,
                stat_test=exc_test,
                is_adverse_anomaly=exc_adv,
                higher_is_better=False,
                evidence_table="legal_contracts",
                evidence_ids=con_ids,
            )
            for f in (f_red, f_br, f_exc):
                findings.append(f)
                if f.is_adverse_anomaly:
                    adverse.append(f)

            if br_adv and red_adv:
                ev_con_ids.extend(con_ids)
                total_risk_bhd += slippage_risk_bhd
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="region_segment",
                        entity_id=f"{row['region']}::{row['segment']}",
                        entity_label=scope_label,
                        department_id=self.department_id,
                        classification="legal_redline_bottleneck",
                        summary=(
                            f"{scope_label} median legal redline cycle jumped {float(base['med_redline_days']):.1f}d -> "
                            f"{float(row['med_redline_days']):.1f}d, SLA breaches rose "
                            f"{int(base['breached_count']) / max(1, base_n):.1%} -> {int(row['breached_count']) / max(1, curr_n):.1%}, "
                            f"with BHD {float(row['breached_acv_bhd']):,.0f} contract value delayed (15% slippage exposure: BHD {slippage_risk_bhd:,.2f})."
                        ),
                        metrics={
                            "region": row["region"],
                            "segment": row["segment"],
                            "contract_count": curr_n,
                            "legal_redline_cycle_days": float(row["med_redline_days"]),
                            "baseline_redline_cycle_days": float(base["med_redline_days"]),
                            "legal_sla_breach_rate": round(int(row["breached_count"]) / max(1, curr_n), 4),
                            "baseline_legal_sla_breach_rate": round(int(base["breached_count"]) / max(1, base_n), 4),
                            "compliance_exception_rate": round(int(row["exception_count"]) / max(1, curr_n), 4),
                            "breached_acv_bhd": float(row["breached_acv_bhd"]),
                            "slippage_risk_bhd": slippage_risk_bhd,
                            "top_blockers": top_blockers_map.get(key, []),
                        },
                        recoverable_bhd=slippage_risk_bhd,
                        evidence_table="legal_contracts",
                        evidence_ids=con_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="Legal, Risk & Compliance",
            health_status=health,
            summary_kpis={
                "contract_count": tot_con,
                "legal_redline_cycle_days": round(avg_med, 2),
                "legal_sla_breach_rate": round(tot_br / max(1, tot_con), 4),
                "compliance_exception_rate": round(tot_exc / max(1, tot_con), 4),
                "legal_blocked_acv_bhd": round(tot_acv_br, 2),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"legal_contracts": list(dict.fromkeys(ev_con_ids))[:12]},
            recoverable_impact_bhd=round(total_risk_bhd, 2),
            notes=[
                "Slippage exposure assumes 15% velocity-related ARR deferral/loss risk on SLA-breached contracts.",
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
        diag = self.run_diagnostics(conn, scenario_id, analysis_start, analysis_end, baseline_start, baseline_end)
        cohorts = fetch_all(
            conn,
            """
            SELECT
                region,
                segment,
                COUNT(*) AS contract_count,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY redline_cycle_days)::numeric, 2) AS med_redline_days,
                ROUND(AVG(sla_target_days)::numeric, 2) AS sla_target_days,
                ROUND((COUNT(*) FILTER (WHERE sla_breached)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS sla_breach_rate,
                ROUND((COUNT(*) FILTER (WHERE compliance_exception)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS compliance_exception_rate,
                ROUND(COALESCE(SUM(contract_value_bhd) FILTER (WHERE sla_breached), 0)::numeric, 2) AS breached_acv_bhd
            FROM legal_contracts
            WHERE scenario_id = %s AND submitted_date BETWEEN %s AND %s
            GROUP BY region, segment
            ORDER BY breached_acv_bhd DESC, region, segment
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        monthly = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', submitted_date), 'YYYY-MM') AS month,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY redline_cycle_days)::numeric, 2) AS med_redline_days,
                ROUND((COUNT(*) FILTER (WHERE sla_breached)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS sla_breach_rate,
                ROUND((COUNT(*) FILTER (WHERE compliance_exception)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS exception_rate
            FROM legal_contracts
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        blockers = fetch_all(
            conn,
            """
            SELECT blocker_type, COUNT(*) AS contract_count
            FROM legal_contracts
            WHERE scenario_id = %s AND submitted_date BETWEEN %s AND %s AND blocker_type IS NOT NULL
            GROUP BY blocker_type
            ORDER BY contract_count DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for c in cohorts:
            for k in ("med_redline_days", "sla_target_days", "sla_breach_rate", "compliance_exception_rate", "breached_acv_bhd"):
                c[k] = float(c[k])
        for row in monthly:
            for k in ("med_redline_days", "sla_breach_rate", "exception_rate"):
                row[k] = float(row[k])
        return {
            "diagnostics": diag.model_dump(mode="json"),
            "cohorts": cohorts,
            "monthly_trend": monthly,
            "blocker_type_breakdown": blockers,
        }
