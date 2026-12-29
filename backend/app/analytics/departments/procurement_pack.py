"""Procurement & Vendor Management Department Pack — supplier lead times, on-time rate, and unit cost inflation."""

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


class ProcurementDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "procurement"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="procurement",
            display_name="Procurement & Vendor Mgmt",
            description=(
                "Monitors hardware supplier purchase-order lead times, vendor on-time delivery compliance, "
                "unit cost inflation vs. baseline pricing, and excess procurement spend in BHD."
            ),
            owner_role="VP Operations",
            entry_mode="procurement",
            entity_label="Hardware Supplier Cohort",
            primary_tables=["procurement_orders"],
            kpi_ids=[
                "vendor_lead_time_days",
                "vendor_on_time_rate",
                "unit_cost_variance_pct",
                "procurement_cost_overrun_bhd",
            ],
            chart_specs=[
                {"id": "supplier_lead_cost", "type": "dual_bar_line", "title": "Vendor Lead Days vs. Cost Variance %"},
                {"id": "po_delay_causes", "type": "bar", "title": "Supplier Delay Cause Breakdown"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["procurement_orders"]

    def _query_supplier_stats(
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
                supplier_id,
                supplier_name,
                region,
                item_category,
                COUNT(*) AS po_count,
                COUNT(*) FILTER (WHERE on_time) AS on_time_count,
                ROUND(AVG(promised_lead_days)::numeric, 2) AS promised_lead_days,
                ROUND(AVG(actual_lead_days)::numeric, 2) AS avg_lead_days,
                ROUND(AVG(((unit_cost_bhd - baseline_unit_cost_bhd) / baseline_unit_cost_bhd) * 100.0)::numeric, 2) AS avg_cost_var_pct,
                ROUND(COALESCE(SUM(GREATEST(0, unit_cost_bhd - baseline_unit_cost_bhd) * order_qty), 0)::numeric, 2) AS cost_overrun_bhd,
                (ARRAY_AGG(po_id ORDER BY actual_lead_days DESC) FILTER (WHERE NOT on_time))[1:8] AS sample_po_ids
            FROM procurement_orders
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
            GROUP BY supplier_id, supplier_name, region, item_category
            ORDER BY supplier_id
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

        curr_rows = self._query_supplier_stats(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_supplier_stats(conn, scenario_id, baseline_start, baseline_end)
        base_map = {r["supplier_id"]: r for r in base_rows}

        base_monthly = fetch_all(
            conn,
            """
            SELECT
                supplier_id,
                DATE_TRUNC('month', ordered_date)::date AS mo,
                AVG(actual_lead_days) AS avg_lead_days,
                AVG(((unit_cost_bhd - baseline_unit_cost_bhd) / baseline_unit_cost_bhd) * 100.0) AS avg_cost_var_pct
            FROM procurement_orders
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
            GROUP BY supplier_id, mo
            ORDER BY supplier_id, mo
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        base_lead_s: dict[str, list[float]] = {}
        base_cost_s: dict[str, list[float]] = {}
        for mr in base_monthly:
            base_lead_s.setdefault(mr["supplier_id"], []).append(float(mr["avg_lead_days"]))
            base_cost_s.setdefault(mr["supplier_id"], []).append(float(mr["avg_cost_var_pct"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_po_ids: list[str] = []
        total_overrun_bhd = 0.0

        tot_po = sum(int(r["po_count"]) for r in curr_rows)
        tot_ot = sum(int(r["on_time_count"]) for r in curr_rows)
        tot_over = sum(float(r["cost_overrun_bhd"]) for r in curr_rows)
        avg_lead = sum(float(r["avg_lead_days"]) * int(r["po_count"]) for r in curr_rows) / max(1, tot_po)
        avg_cv = sum(float(r["avg_cost_var_pct"]) * int(r["po_count"]) for r in curr_rows) / max(1, tot_po)

        for row in curr_rows:
            sup_id = row["supplier_id"]
            base = base_map.get(sup_id)
            if not base:
                continue
            curr_n = int(row["po_count"])
            base_n = int(base["po_count"])
            if curr_n < 15 or base_n < 15:
                continue

            ot_test = two_proportion_z_test(
                int(row["on_time_count"]),
                curr_n,
                int(base["on_time_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.15,
                min_rel_delta=0.15,
            )
            lead_test = robust_z_score(
                float(row["avg_lead_days"]),
                base_lead_s.get(sup_id, [float(base["avg_lead_days"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.8,
                min_abs_delta=3.0,
                min_rel_delta=0.40,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            cost_test = robust_z_score(
                float(row["avg_cost_var_pct"]),
                base_cost_s.get(sup_id, [float(base["avg_cost_var_pct"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=1.0,
                min_abs_delta=6.0,
                min_rel_delta=0.50,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )

            ot_adv = ot_test.is_significant and ot_test.direction == "lower"
            lead_adv = lead_test.is_significant and lead_test.direction == "higher"
            cost_adv = cost_test.is_significant and cost_test.direction == "higher"

            po_ids = list(row["sample_po_ids"] or [])
            overrun_bhd = round(float(row["cost_overrun_bhd"]), 2)

            f_ot = MetricFinding(
                metric_id="vendor_on_time_rate",
                display_name="Vendor On-Time Rate",
                department_id=self.department_id,
                scope_type="supplier",
                scope_label=sup_id,
                stat_test=ot_test,
                is_adverse_anomaly=ot_adv,
                higher_is_better=True,
                evidence_table="procurement_orders",
                evidence_ids=po_ids,
                recoverable_impact_bhd=overrun_bhd if (ot_adv and (lead_adv or cost_adv)) else 0.0,
            )
            f_lead = MetricFinding(
                metric_id="vendor_lead_time_days",
                display_name="Vendor Lead Time (Days)",
                department_id=self.department_id,
                scope_type="supplier",
                scope_label=sup_id,
                stat_test=lead_test,
                is_adverse_anomaly=lead_adv,
                higher_is_better=False,
                evidence_table="procurement_orders",
                evidence_ids=po_ids,
            )
            f_cost = MetricFinding(
                metric_id="unit_cost_variance_pct",
                display_name="Unit Cost Variance (%)",
                department_id=self.department_id,
                scope_type="supplier",
                scope_label=sup_id,
                stat_test=cost_test,
                is_adverse_anomaly=cost_adv,
                higher_is_better=False,
                evidence_table="procurement_orders",
                evidence_ids=po_ids,
                recoverable_impact_bhd=overrun_bhd if cost_adv else 0.0,
            )
            for f in (f_ot, f_lead, f_cost):
                findings.append(f)
                if f.is_adverse_anomaly:
                    adverse.append(f)

            if ot_adv and (lead_adv or cost_adv):
                ev_po_ids.extend(po_ids)
                total_overrun_bhd += overrun_bhd
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="supplier",
                        entity_id=sup_id,
                        entity_label=f"{sup_id} ({row['region']})",
                        department_id=self.department_id,
                        classification="supplier_slippage_cost_inflation",
                        summary=(
                            f"{row['supplier_name']} ({row['region']}) on-time PO delivery fell "
                            f"{int(base['on_time_count']) / max(1, base_n):.1%} -> {int(row['on_time_count']) / max(1, curr_n):.1%}, "
                            f"lead time jumped {float(base['avg_lead_days']):.1f}d -> {float(row['avg_lead_days']):.1f}d, "
                            f"and unit cost variance hit {float(row['avg_cost_var_pct']):+.1f}% (overrun: BHD {overrun_bhd:,.2f})."
                        ),
                        metrics={
                            "supplier_id": sup_id,
                            "supplier_name": row["supplier_name"],
                            "region": row["region"],
                            "item_category": row["item_category"],
                            "po_count": curr_n,
                            "vendor_on_time_rate": round(int(row["on_time_count"]) / max(1, curr_n), 4),
                            "baseline_vendor_on_time_rate": round(int(base["on_time_count"]) / max(1, base_n), 4),
                            "vendor_lead_time_days": float(row["avg_lead_days"]),
                            "baseline_vendor_lead_time_days": float(base["avg_lead_days"]),
                            "unit_cost_variance_pct": float(row["avg_cost_var_pct"]),
                            "baseline_unit_cost_variance_pct": float(base["avg_cost_var_pct"]),
                            "cost_overrun_bhd": overrun_bhd,
                        },
                        recoverable_bhd=overrun_bhd,
                        evidence_table="procurement_orders",
                        evidence_ids=po_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="Procurement & Vendor Mgmt",
            health_status=health,
            summary_kpis={
                "po_count": tot_po,
                "vendor_on_time_rate": round(tot_ot / max(1, tot_po), 4),
                "vendor_lead_time_days": round(avg_lead, 2),
                "unit_cost_variance_pct": round(avg_cv, 2),
                "procurement_cost_overrun_bhd": round(tot_over, 2),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"procurement_orders": list(dict.fromkeys(ev_po_ids))[:12]},
            recoverable_impact_bhd=round(total_overrun_bhd, 2),
            notes=[
                "Cost overrun equals SUM(GREATEST(0, unit_cost_bhd - baseline_unit_cost_bhd) * order_qty).",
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
        suppliers = fetch_all(
            conn,
            """
            SELECT
                supplier_id,
                supplier_name,
                region,
                item_category,
                COUNT(*) AS po_count,
                ROUND(AVG(actual_lead_days)::numeric, 2) AS avg_lead_days,
                ROUND(AVG(promised_lead_days)::numeric, 2) AS promised_lead_days,
                ROUND((COUNT(*) FILTER (WHERE on_time)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS on_time_rate,
                ROUND(AVG(((unit_cost_bhd - baseline_unit_cost_bhd) / baseline_unit_cost_bhd) * 100.0)::numeric, 2) AS unit_cost_variance_pct,
                ROUND(COALESCE(SUM(GREATEST(0, unit_cost_bhd - baseline_unit_cost_bhd) * order_qty), 0)::numeric, 2) AS cost_overrun_bhd
            FROM procurement_orders
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
            GROUP BY supplier_id, supplier_name, region, item_category
            ORDER BY cost_overrun_bhd DESC, supplier_id
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        monthly = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', ordered_date), 'YYYY-MM') AS month,
                ROUND(AVG(actual_lead_days)::numeric, 2) AS avg_lead_days,
                ROUND((COUNT(*) FILTER (WHERE on_time)::numeric / NULLIF(COUNT(*), 0))::numeric, 4) AS on_time_rate,
                ROUND(AVG(((unit_cost_bhd - baseline_unit_cost_bhd) / baseline_unit_cost_bhd) * 100.0)::numeric, 2) AS cost_var_pct
            FROM procurement_orders
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        delays = fetch_all(
            conn,
            """
            SELECT delay_cause, COUNT(*) AS po_count
            FROM procurement_orders
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s AND delay_cause IS NOT NULL
            GROUP BY delay_cause
            ORDER BY po_count DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for s in suppliers:
            for k in ("avg_lead_days", "promised_lead_days", "on_time_rate", "unit_cost_variance_pct", "cost_overrun_bhd"):
                s[k] = float(s[k])
        for row in monthly:
            for k in ("avg_lead_days", "on_time_rate", "cost_var_pct"):
                row[k] = float(row[k])
        return {
            "diagnostics": diag.model_dump(mode="json"),
            "suppliers": suppliers,
            "monthly_trend": monthly,
            "delay_cause_breakdown": delays,
        }
