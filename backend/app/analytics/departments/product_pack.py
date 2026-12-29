"""Product & Engineering Department Pack — release defect rates, seat utilization, adoption, and bug MTTR."""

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


class ProductDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "product"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="product",
            display_name="Product & Engineering",
            description=(
                "Tracks weekly software release defect rates, active customer seat utilization, feature adoption, "
                "bug MTTR, and major-defect release incidence across GCC modules and regions."
            ),
            owner_role="CTO",
            entry_mode="product",
            entity_label="Module × Region Release Cohort",
            primary_tables=["product_releases"],
            kpi_ids=[
                "release_defect_rate_pct",
                "active_seat_utilization_pct",
                "feature_adoption_pct",
                "bug_mttr_hours",
                "major_defect_release_rate",
            ],
            chart_specs=[
                {"id": "module_defect_util", "type": "dual_bar_line", "title": "Release Defect % vs. Seat Utilization %"},
                {"id": "defect_causes", "type": "bar", "title": "Defect Root-Cause Breakdown"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["product_releases"]

    def _query_module_stats(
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
                module_name,
                region,
                COUNT(*) AS release_count,
                ROUND(AVG(defect_rate_pct)::numeric, 2) AS avg_defect_pct,
                ROUND(AVG(active_seat_utilization_pct)::numeric, 2) AS avg_seat_util_pct,
                ROUND(AVG(feature_adoption_pct)::numeric, 2) AS avg_feature_adoption_pct,
                ROUND(AVG(bug_mttr_hours)::numeric, 2) AS avg_bug_mttr_hrs,
                COUNT(*) FILTER (WHERE release_severity = 'major_defect') AS major_defect_count,
                (ARRAY_AGG(release_id ORDER BY defect_rate_pct DESC))[1:8] AS sample_release_ids
            FROM product_releases
            WHERE scenario_id = %s AND release_date BETWEEN %s AND %s
            GROUP BY module_name, region
            ORDER BY module_name, region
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

        curr_rows = self._query_module_stats(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_module_stats(conn, scenario_id, baseline_start, baseline_end)
        base_map = {(r["module_name"], r["region"]): r for r in base_rows}

        base_monthly = fetch_all(
            conn,
            """
            SELECT
                module_name,
                region,
                DATE_TRUNC('month', release_date)::date AS mo,
                AVG(defect_rate_pct) AS avg_defect_pct,
                AVG(active_seat_utilization_pct) AS avg_util_pct,
                AVG(bug_mttr_hours) AS avg_mttr_hrs
            FROM product_releases
            WHERE scenario_id = %s AND release_date BETWEEN %s AND %s
            GROUP BY module_name, region, mo
            ORDER BY module_name, region, mo
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        base_def_s: dict[tuple[str, str], list[float]] = {}
        base_util_s: dict[tuple[str, str], list[float]] = {}
        base_mttr_s: dict[tuple[str, str], list[float]] = {}
        for mr in base_monthly:
            key = (mr["module_name"], mr["region"])
            base_def_s.setdefault(key, []).append(float(mr["avg_defect_pct"]))
            base_util_s.setdefault(key, []).append(float(mr["avg_util_pct"]))
            base_mttr_s.setdefault(key, []).append(float(mr["avg_mttr_hrs"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_rel_ids: list[str] = []
        total_recoverable_bhd = 0.0

        tot_rel = sum(int(r["release_count"]) for r in curr_rows)
        tot_major = sum(int(r["major_defect_count"]) for r in curr_rows)
        avg_def = sum(float(r["avg_defect_pct"]) * int(r["release_count"]) for r in curr_rows) / max(1, tot_rel)
        avg_util = sum(float(r["avg_seat_util_pct"]) * int(r["release_count"]) for r in curr_rows) / max(1, tot_rel)
        avg_adopt = sum(float(r["avg_feature_adoption_pct"]) * int(r["release_count"]) for r in curr_rows) / max(1, tot_rel)
        avg_mttr = sum(float(r["avg_bug_mttr_hrs"]) * int(r["release_count"]) for r in curr_rows) / max(1, tot_rel)

        for row in curr_rows:
            key = (row["module_name"], row["region"])
            base = base_map.get(key)
            if not base:
                continue
            curr_n = int(row["release_count"])
            base_n = int(base["release_count"])
            if curr_n < 8 or base_n < 8:
                continue

            scope_label = f"{row['module_name']} ({row['region']})"
            def_test = robust_z_score(
                float(row["avg_defect_pct"]),
                base_def_s.get(key, [float(base["avg_defect_pct"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.6,
                min_abs_delta=4.5,
                min_rel_delta=0.50,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            util_test = robust_z_score(
                float(row["avg_seat_util_pct"]),
                base_util_s.get(key, [float(base["avg_seat_util_pct"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=1.5,
                min_abs_delta=8.0,
                min_rel_delta=0.10,
                min_rel_scale_pct=0.015,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            mttr_test = robust_z_score(
                float(row["avg_bug_mttr_hrs"]),
                base_mttr_s.get(key, [float(base["avg_bug_mttr_hrs"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=1.0,
                min_abs_delta=6.0,
                min_rel_delta=0.50,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            maj_test = two_proportion_z_test(
                int(row["major_defect_count"]),
                curr_n,
                int(base["major_defect_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=10,
                min_abs_delta=0.15,
                min_rel_delta=0.80,
            )

            def_adv = def_test.is_significant and def_test.direction == "higher"
            util_adv = util_test.is_significant and util_test.direction == "lower"
            mttr_adv = mttr_test.is_significant and mttr_test.direction == "higher"
            maj_adv = maj_test.is_significant and maj_test.direction == "higher"

            rel_ids = list(row["sample_release_ids"] or [])
            util_drop_pts = max(0.0, float(base["avg_seat_util_pct"]) - float(row["avg_seat_util_pct"]))
            impact_bhd = round(curr_n * util_drop_pts * 180.0, 2) if (def_adv and (util_adv or mttr_adv)) else 0.0

            f_def = MetricFinding(
                metric_id="release_defect_rate_pct",
                display_name="Release Defect Rate (%)",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=def_test,
                is_adverse_anomaly=def_adv,
                higher_is_better=False,
                evidence_table="product_releases",
                evidence_ids=rel_ids,
                recoverable_impact_bhd=impact_bhd,
            )
            f_util = MetricFinding(
                metric_id="active_seat_utilization_pct",
                display_name="Active Seat Utilization (%)",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=util_test,
                is_adverse_anomaly=util_adv,
                higher_is_better=True,
                evidence_table="product_releases",
                evidence_ids=rel_ids,
                recoverable_impact_bhd=impact_bhd if util_adv else 0.0,
            )
            f_mttr = MetricFinding(
                metric_id="bug_mttr_hours",
                display_name="Bug MTTR (Hours)",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=mttr_test,
                is_adverse_anomaly=mttr_adv,
                higher_is_better=False,
                evidence_table="product_releases",
                evidence_ids=rel_ids,
            )
            f_maj = MetricFinding(
                metric_id="major_defect_release_rate",
                display_name="Major Defect Release Rate",
                department_id=self.department_id,
                scope_type="cohort",
                scope_label=scope_label,
                stat_test=maj_test,
                is_adverse_anomaly=maj_adv,
                higher_is_better=False,
                evidence_table="product_releases",
                evidence_ids=rel_ids,
            )
            for f in (f_def, f_util, f_mttr, f_maj):
                findings.append(f)
                if f.is_adverse_anomaly:
                    adverse.append(f)

            if def_adv and (util_adv or mttr_adv):
                ev_rel_ids.extend(rel_ids)
                total_recoverable_bhd += impact_bhd
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="module_region",
                        entity_id=f"{row['module_name']}::{row['region']}",
                        entity_label=scope_label,
                        department_id=self.department_id,
                        classification="product_defect_regression",
                        summary=(
                            f"{scope_label} defect rate spiked {float(base['avg_defect_pct']):.1f}% -> "
                            f"{float(row['avg_defect_pct']):.1f}% with bug MTTR "
                            f"{float(base['avg_bug_mttr_hrs']):.1f}h -> {float(row['avg_bug_mttr_hrs']):.1f}h "
                            f"and active seat utilization dropping {float(base['avg_seat_util_pct']):.1f}% -> "
                            f"{float(row['avg_seat_util_pct']):.1f}%."
                        ),
                        metrics={
                            "module_name": row["module_name"],
                            "region": row["region"],
                            "release_count": curr_n,
                            "defect_rate_pct": float(row["avg_defect_pct"]),
                            "baseline_defect_rate_pct": float(base["avg_defect_pct"]),
                            "active_seat_utilization_pct": float(row["avg_seat_util_pct"]),
                            "baseline_active_seat_utilization_pct": float(base["avg_seat_util_pct"]),
                            "bug_mttr_hours": float(row["avg_bug_mttr_hrs"]),
                            "baseline_bug_mttr_hours": float(base["avg_bug_mttr_hrs"]),
                            "major_defect_rate": round(int(row["major_defect_count"]) / max(1, curr_n), 4),
                        },
                        recoverable_bhd=impact_bhd,
                        evidence_table="product_releases",
                        evidence_ids=rel_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="Product & Engineering",
            health_status=health,
            summary_kpis={
                "total_releases": tot_rel,
                "release_defect_rate_pct": round(avg_def, 2),
                "active_seat_utilization_pct": round(avg_util, 2),
                "feature_adoption_pct": round(avg_adopt, 2),
                "bug_mttr_hours": round(avg_mttr, 2),
                "major_defect_release_rate": round(tot_major / max(1, tot_rel), 4),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"product_releases": list(dict.fromkeys(ev_rel_ids))[:12]},
            recoverable_impact_bhd=round(total_recoverable_bhd, 2),
            notes=[
                "Release metrics are tracked at module x region grain across weekly GCC deployments.",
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
        modules = fetch_all(
            conn,
            """
            SELECT
                module_name,
                region,
                COUNT(*) AS releases,
                ROUND(AVG(defect_rate_pct)::numeric, 2) AS defect_rate_pct,
                ROUND(AVG(active_seat_utilization_pct)::numeric, 2) AS active_seat_utilization_pct,
                ROUND(AVG(feature_adoption_pct)::numeric, 2) AS feature_adoption_pct,
                ROUND(AVG(bug_mttr_hours)::numeric, 2) AS bug_mttr_hours,
                ROUND((COUNT(*) FILTER (WHERE release_severity = 'major_defect')::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS major_defect_rate
            FROM product_releases
            WHERE scenario_id = %s AND release_date BETWEEN %s AND %s
            GROUP BY module_name, region
            ORDER BY defect_rate_pct DESC, module_name, region
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        monthly = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', release_date), 'YYYY-MM') AS month,
                ROUND(AVG(defect_rate_pct)::numeric, 2) AS avg_defect_pct,
                ROUND(AVG(active_seat_utilization_pct)::numeric, 2) AS avg_seat_util_pct,
                ROUND(AVG(bug_mttr_hours)::numeric, 2) AS avg_bug_mttr_hrs
            FROM product_releases
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        causes = fetch_all(
            conn,
            """
            SELECT defect_cause, COUNT(*) AS release_count
            FROM product_releases
            WHERE scenario_id = %s AND release_date BETWEEN %s AND %s
            GROUP BY defect_cause
            ORDER BY release_count DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for m in modules:
            for k in ("defect_rate_pct", "active_seat_utilization_pct", "feature_adoption_pct", "bug_mttr_hours", "major_defect_rate"):
                m[k] = float(m[k])
        for row in monthly:
            for k in ("avg_defect_pct", "avg_seat_util_pct", "avg_bug_mttr_hrs"):
                row[k] = float(row[k])
        return {
            "diagnostics": diag.model_dump(mode="json"),
            "modules": modules,
            "monthly_trend": monthly,
            "defect_cause_breakdown": causes,
        }
