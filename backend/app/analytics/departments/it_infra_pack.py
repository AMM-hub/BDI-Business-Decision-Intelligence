"""IT & Infrastructure Department Pack — API P95 latency, downtime, SLA breaches, and service credits."""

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


class ItInfraDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "it_infra"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="it_infra",
            display_name="IT & Infrastructure",
            description=(
                "Monitors GCC API gateway latency (P95), mean downtime minutes, infrastructure SLA breach rates, "
                "and direct contractual SLA credit exposure by service and region."
            ),
            owner_role="CTO",
            entry_mode="it_infra",
            entity_label="Service × Region Telemetry Cohort",
            primary_tables=["it_incidents"],
            kpi_ids=[
                "api_p95_latency_ms",
                "mean_downtime_minutes",
                "it_sla_breach_rate",
                "it_sla_credit_bhd",
            ],
            chart_specs=[
                {"id": "service_latency_sla", "type": "dual_bar_line", "title": "API P95 Latency (ms) vs. SLA Breach %"},
                {"id": "incident_types", "type": "bar", "title": "Infrastructure Incident Type Breakdown"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["it_incidents"]

    def _query_service_stats(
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
                service_name,
                region,
                COUNT(*) AS incident_count,
                COUNT(*) FILTER (WHERE sla_breached) AS breached_count,
                ROUND(AVG(p95_latency_ms)::numeric, 2) AS avg_p95_ms,
                ROUND(AVG(downtime_minutes)::numeric, 2) AS avg_downtime_min,
                ROUND(COALESCE(SUM(sla_credit_bhd), 0)::numeric, 2) AS total_sla_credit_bhd,
                (ARRAY_AGG(incident_id ORDER BY p95_latency_ms DESC) FILTER (WHERE sla_breached))[1:8] AS sample_inc_ids
            FROM it_incidents
            WHERE scenario_id = %s
              AND (occurred_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY service_name, region
            ORDER BY service_name, region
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

        curr_rows = self._query_service_stats(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_service_stats(conn, scenario_id, baseline_start, baseline_end)
        base_map = {(r["service_name"], r["region"]): r for r in base_rows}
        scale = max(1, (analysis_end - analysis_start).days + 1) / max(1, (baseline_end - baseline_start).days + 1)

        base_monthly = fetch_all(
            conn,
            """
            SELECT
                service_name,
                region,
                DATE_TRUNC('month', occurred_at AT TIME ZONE 'Asia/Bahrain')::date AS mo,
                AVG(p95_latency_ms) AS avg_p95_ms,
                AVG(downtime_minutes) AS avg_downtime_min
            FROM it_incidents
            WHERE scenario_id = %s
              AND (occurred_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY service_name, region, mo
            ORDER BY service_name, region, mo
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        base_lat_s: dict[tuple[str, str], list[float]] = {}
        base_dt_s: dict[tuple[str, str], list[float]] = {}
        for mr in base_monthly:
            key = (mr["service_name"], mr["region"])
            base_lat_s.setdefault(key, []).append(float(mr["avg_p95_ms"]))
            base_dt_s.setdefault(key, []).append(float(mr["avg_downtime_min"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_inc_ids: list[str] = []
        total_recoverable_bhd = 0.0

        tot_inc = sum(int(r["incident_count"]) for r in curr_rows)
        tot_br = sum(int(r["breached_count"]) for r in curr_rows)
        tot_cred = sum(float(r["total_sla_credit_bhd"]) for r in curr_rows)
        avg_lat = sum(float(r["avg_p95_ms"]) * int(r["incident_count"]) for r in curr_rows) / max(1, tot_inc)
        avg_dt = sum(float(r["avg_downtime_min"]) * int(r["incident_count"]) for r in curr_rows) / max(1, tot_inc)

        for row in curr_rows:
            key = (row["service_name"], row["region"])
            base = base_map.get(key)
            if not base:
                continue
            curr_n = int(row["incident_count"])
            base_n = int(base["incident_count"])
            if curr_n < 15 or base_n < 15:
                continue

            scope_label = f"{row['service_name']} ({row['region']})"
            lat_test = robust_z_score(
                float(row["avg_p95_ms"]),
                base_lat_s.get(key, [float(base["avg_p95_ms"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=12.0,
                min_abs_delta=120.0,
                min_rel_delta=0.50,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            dt_test = robust_z_score(
                float(row["avg_downtime_min"]),
                base_dt_s.get(key, [float(base["avg_downtime_min"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.8,
                min_abs_delta=8.0,
                min_rel_delta=0.60,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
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

            lat_adv = lat_test.is_significant and lat_test.direction == "higher"
            dt_adv = dt_test.is_significant and dt_test.direction == "higher"
            br_adv = br_test.is_significant and br_test.direction == "higher"

            inc_ids = list(row["sample_inc_ids"] or [])
            excess_credits = round(max(0.0, float(row["total_sla_credit_bhd"]) - float(base["total_sla_credit_bhd"]) * scale), 2)

            f_lat = MetricFinding(
                metric_id="api_p95_latency_ms",
                display_name="API P95 Latency (ms)",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=lat_test,
                is_adverse_anomaly=lat_adv,
                higher_is_better=False,
                evidence_table="it_incidents",
                evidence_ids=inc_ids,
                recoverable_impact_bhd=excess_credits if (lat_adv and (br_adv or dt_adv)) else 0.0,
            )
            f_dt = MetricFinding(
                metric_id="mean_downtime_minutes",
                display_name="Mean Downtime (Minutes)",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=dt_test,
                is_adverse_anomaly=dt_adv,
                higher_is_better=False,
                evidence_table="it_incidents",
                evidence_ids=inc_ids,
            )
            f_br = MetricFinding(
                metric_id="it_sla_breach_rate",
                display_name="IT Infrastructure SLA Breach Rate",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=br_test,
                is_adverse_anomaly=br_adv,
                higher_is_better=False,
                evidence_table="it_incidents",
                evidence_ids=inc_ids,
                recoverable_impact_bhd=excess_credits if br_adv else 0.0,
            )
            for f in (f_lat, f_dt, f_br):
                findings.append(f)
                if f.is_adverse_anomaly:
                    adverse.append(f)

            if lat_adv and (br_adv or dt_adv):
                ev_inc_ids.extend(inc_ids)
                total_recoverable_bhd += excess_credits
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="service_region",
                        entity_id=f"{row['service_name']}::{row['region']}",
                        entity_label=scope_label,
                        department_id=self.department_id,
                        classification="it_latency_sla_degradation",
                        summary=(
                            f"{scope_label} API P95 latency surged {float(base['avg_p95_ms']):.0f}ms -> "
                            f"{float(row['avg_p95_ms']):.0f}ms (downtime {float(base['avg_downtime_min']):.1f}m -> "
                            f"{float(row['avg_downtime_min']):.1f}m), pushing SLA breach rate to "
                            f"{int(row['breached_count']) / max(1, curr_n):.1%} and excess SLA credits to BHD {excess_credits:,.2f}."
                        ),
                        metrics={
                            "service_name": row["service_name"],
                            "region": row["region"],
                            "incident_count": curr_n,
                            "avg_p95_latency_ms": float(row["avg_p95_ms"]),
                            "baseline_p95_latency_ms": float(base["avg_p95_ms"]),
                            "avg_downtime_minutes": float(row["avg_downtime_min"]),
                            "baseline_downtime_minutes": float(base["avg_downtime_min"]),
                            "it_sla_breach_rate": round(int(row["breached_count"]) / max(1, curr_n), 4),
                            "baseline_it_sla_breach_rate": round(int(base["breached_count"]) / max(1, base_n), 4),
                            "sla_credit_bhd": float(row["total_sla_credit_bhd"]),
                            "excess_sla_credit_bhd": excess_credits,
                        },
                        recoverable_bhd=excess_credits,
                        evidence_table="it_incidents",
                        evidence_ids=inc_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="IT & Infrastructure",
            health_status=health,
            summary_kpis={
                "incident_count": tot_inc,
                "api_p95_latency_ms": round(avg_lat, 2),
                "mean_downtime_minutes": round(avg_dt, 2),
                "it_sla_breach_rate": round(tot_br / max(1, tot_inc), 4),
                "it_sla_credit_bhd": round(tot_cred, 2),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"it_incidents": list(dict.fromkeys(ev_inc_ids))[:12]},
            recoverable_impact_bhd=round(total_recoverable_bhd, 2),
            notes=[
                "SLA credits reflect direct contractual penalties in BHD from breached infrastructure incidents.",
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
        services = fetch_all(
            conn,
            """
            SELECT
                service_name,
                region,
                COUNT(*) AS incident_count,
                ROUND(AVG(p95_latency_ms)::numeric, 2) AS avg_p95_latency_ms,
                ROUND(AVG(downtime_minutes)::numeric, 2) AS avg_downtime_minutes,
                ROUND((COUNT(*) FILTER (WHERE sla_breached)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS sla_breach_rate,
                ROUND(COALESCE(SUM(sla_credit_bhd), 0)::numeric, 2) AS sla_credit_bhd
            FROM it_incidents
            WHERE scenario_id = %s
              AND (occurred_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY service_name, region
            ORDER BY avg_p95_latency_ms DESC, service_name, region
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        monthly = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', occurred_at AT TIME ZONE 'Asia/Bahrain'), 'YYYY-MM') AS month,
                ROUND(AVG(p95_latency_ms)::numeric, 2) AS avg_p95_ms,
                ROUND((COUNT(*) FILTER (WHERE sla_breached)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS sla_breach_rate,
                ROUND(COALESCE(SUM(sla_credit_bhd), 0)::numeric, 2) AS sla_credit_bhd
            FROM it_incidents
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        types = fetch_all(
            conn,
            """
            SELECT incident_type, COUNT(*) AS incident_count
            FROM it_incidents
            WHERE scenario_id = %s
              AND (occurred_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY incident_type
            ORDER BY incident_count DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for s in services:
            for k in ("avg_p95_latency_ms", "avg_downtime_minutes", "sla_breach_rate", "sla_credit_bhd"):
                s[k] = float(s[k])
        for row in monthly:
            for k in ("avg_p95_ms", "sla_breach_rate", "sla_credit_bhd"):
                row[k] = float(row[k])
        return {
            "diagnostics": diag.model_dump(mode="json"),
            "services": services,
            "monthly_trend": monthly,
            "incident_type_breakdown": types,
        }
