"""Finance & Margin Department Pack — discount erosion, gross margin, recognized revenue, and AR aging."""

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


class FinanceDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "finance"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="finance",
            display_name="Finance, Margin & AR",
            description=(
                "Evaluates invoice discounting, realized gross margin percentage, recognized revenue vs. list billing, "
                "DSO collection velocity, and 60+ day accounts receivable aging by region and segment."
            ),
            owner_role="CFO / VP Finance",
            entry_mode="finance",
            entity_label="Region × Segment Invoices",
            primary_tables=["finance_invoices", "mrr_ledger"],
            kpi_ids=[
                "avg_discount_pct",
                "gross_margin_pct",
                "recognized_revenue_bhd",
                "bookings_to_recognized_ratio",
                "dso_days",
                "ar_overdue_60d_pct",
                "gross_profit_bhd",
            ],
            chart_specs=[
                {"id": "margin_discount_trend", "type": "dual_bar_line", "title": "Discount Rate vs. Gross Margin %"},
                {"id": "ar_aging", "type": "bar", "title": "Accounts Receivable Aging Buckets (BHD)"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["finance_invoices", "subscriptions"]

    def _query_rs_summary(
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
                COUNT(*) AS invoice_count,
                ROUND(COALESCE(SUM(list_amount_bhd), 0)::numeric, 2) AS list_amount_bhd,
                ROUND(COALESCE(SUM(net_billed_bhd), 0)::numeric, 2) AS net_billed_bhd,
                ROUND(COALESCE(SUM(recognized_revenue_bhd), 0)::numeric, 2) AS recognized_revenue_bhd,
                ROUND(COALESCE(SUM(cogs_bhd), 0)::numeric, 2) AS cogs_bhd,
                ROUND(COALESCE(SUM(recognized_revenue_bhd - cogs_bhd), 0)::numeric, 2) AS gross_profit_bhd,
                ROUND(AVG(discount_pct)::numeric, 2) AS avg_discount_pct,
                ROUND(
                    CASE WHEN COALESCE(SUM(recognized_revenue_bhd), 0) > 0
                         THEN ((SUM(recognized_revenue_bhd) - SUM(cogs_bhd)) / SUM(recognized_revenue_bhd)) * 100.0
                         ELSE 0 END::numeric,
                    2
                ) AS gross_margin_pct,
                COUNT(*) FILTER (WHERE days_to_pay IS NOT NULL) AS paid_count,
                ROUND(AVG(days_to_pay) FILTER (WHERE days_to_pay IS NOT NULL)::numeric, 2) AS dso_days,
                COUNT(*) FILTER (WHERE ar_status = 'overdue_60d_plus') AS overdue_60d_count,
                ROUND(COALESCE(SUM(net_billed_bhd) FILTER (WHERE ar_status = 'overdue_60d_plus'), 0)::numeric, 2) AS overdue_60d_bhd,
                (ARRAY_AGG(invoice_id ORDER BY discount_pct DESC))[1:8] AS top_discount_invoices,
                (ARRAY_AGG(invoice_id ORDER BY days_overdue DESC, net_billed_bhd DESC)
                    FILTER (WHERE ar_status = 'overdue_60d_plus'))[1:8] AS top_overdue_invoices
            FROM finance_invoices
            WHERE scenario_id = %s
              AND issued_date BETWEEN %s AND %s
            GROUP BY region, segment
            ORDER BY region, segment
            """,
            (scenario_id, start, end),
        )

    def _query_rs_weekly_series(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
    ) -> dict[tuple[str, str], list[dict[str, Any]]]:
        rows = fetch_all(
            conn,
            """
            SELECT
                region,
                segment,
                DATE_TRUNC('month', issued_date)::date AS mo,
                AVG(discount_pct) AS avg_discount_pct,
                CASE WHEN SUM(recognized_revenue_bhd) > 0
                     THEN ((SUM(recognized_revenue_bhd) - SUM(cogs_bhd)) / SUM(recognized_revenue_bhd)) * 100.0
                     ELSE 0 END AS gross_margin_pct,
                AVG(days_to_pay) FILTER (WHERE days_to_pay IS NOT NULL) AS dso_days
            FROM finance_invoices
            WHERE scenario_id = %s
              AND issued_date BETWEEN %s AND %s
            GROUP BY region, segment, mo
            ORDER BY region, segment, mo
            """,
            (scenario_id, start, end),
        )
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault((r["region"], r["segment"]), []).append(r)
        return grouped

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

        curr_rows = self._query_rs_summary(conn, scenario_id, analysis_start, analysis_end)
        base_rows = self._query_rs_summary(conn, scenario_id, baseline_start, baseline_end)
        base_map = {(r["region"], r["segment"]): r for r in base_rows}
        base_series = self._query_rs_weekly_series(conn, scenario_id, baseline_start, baseline_end)

        n_slices = max(1, len(curr_rows))
        alpha_bonf = reg.default_alpha / n_slices

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        evidence_inv_ids: list[str] = []
        total_recoverable_bhd = 0.0

        tot_list = sum(float(r["list_amount_bhd"]) for r in curr_rows)
        tot_net = sum(float(r["net_billed_bhd"]) for r in curr_rows)
        tot_rec = sum(float(r["recognized_revenue_bhd"]) for r in curr_rows)
        tot_cogs = sum(float(r["cogs_bhd"]) for r in curr_rows)
        tot_inv = sum(int(r["invoice_count"]) for r in curr_rows)
        tot_ov60 = sum(int(r["overdue_60d_count"]) for r in curr_rows)
        tot_ov60_bhd = sum(float(r["overdue_60d_bhd"]) for r in curr_rows)
        weighted_disc = (
            sum(float(r["avg_discount_pct"]) * int(r["invoice_count"]) for r in curr_rows) / max(1, tot_inv)
        )
        dept_gm_pct = ((tot_rec - tot_cogs) / tot_rec * 100.0) if tot_rec > 0 else 0.0
        paid_weighted = sum(int(r["paid_count"]) for r in curr_rows)
        dept_dso = (
            sum(float(r["dso_days"] or 0.0) * int(r["paid_count"]) for r in curr_rows) / max(1, paid_weighted)
            if paid_weighted > 0
            else 0.0
        )

        for row in curr_rows:
            key = (row["region"], row["segment"])
            base = base_map.get(key)
            if not base:
                continue
            scope = f"{row['region']} {row['segment']}"
            curr_n = int(row["invoice_count"])
            base_n = int(base["invoice_count"])
            if curr_n < 15 or base_n < 15:
                continue

            series = base_series.get(key, [])
            disc_vals = [float(s["avg_discount_pct"]) for s in series if s["avg_discount_pct"] is not None]
            gm_vals = [float(s["gross_margin_pct"]) for s in series if s["gross_margin_pct"] is not None]
            dso_vals = [float(s["dso_days"]) for s in series if s["dso_days"] is not None]

            curr_disc = float(row["avg_discount_pct"])
            curr_gm = float(row["gross_margin_pct"])
            curr_dso = float(row["dso_days"]) if row["dso_days"] is not None else 0.0

            disc_test = robust_z_score(
                curr_disc,
                disc_vals,
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=1.2,
                min_abs_delta=6.0,
                min_rel_delta=0.40,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            gm_test = robust_z_score(
                curr_gm,
                gm_vals,
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=0.8,
                min_abs_delta=3.5,
                min_rel_delta=0.04,
                min_rel_scale_pct=0.01,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            dso_test = robust_z_score(
                curr_dso,
                dso_vals,
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=2.5,
                min_abs_delta=12.0,
                min_rel_delta=0.30,
                sample_size_current=int(row["paid_count"]),
                min_baseline_points=2,
            )
            ov60_test = two_proportion_z_test(
                int(row["overdue_60d_count"]),
                curr_n,
                int(base["overdue_60d_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.14,
                min_rel_delta=0.60,
            )

            disc_adv = disc_test.is_significant and disc_test.direction == "higher"
            gm_adv = gm_test.is_significant and gm_test.direction == "lower"
            dso_adv = dso_test.is_significant and dso_test.direction == "higher"
            ov60_adv = ov60_test.is_significant and ov60_test.direction == "higher"

            disc_ev = list(row["top_discount_invoices"] or [])
            ov_ev = list(row["top_overdue_invoices"] or [])

            disc_rec_bhd = round(
                max(0.0, float(row["list_amount_bhd"]) * ((curr_disc - float(base["avg_discount_pct"])) / 100.0)),
                2,
            )
            ov_rec_bhd = round(float(row["overdue_60d_bhd"]), 2)

            f_disc = MetricFinding(
                metric_id="avg_discount_pct",
                display_name="Average Invoice Discount (%)",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope,
                stat_test=disc_test,
                is_adverse_anomaly=disc_adv,
                higher_is_better=False,
                evidence_table="finance_invoices",
                evidence_ids=disc_ev,
                recoverable_impact_bhd=disc_rec_bhd if disc_adv else 0.0,
            )
            f_gm = MetricFinding(
                metric_id="gross_margin_pct",
                display_name="Invoice Gross Margin (%)",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope,
                stat_test=gm_test,
                is_adverse_anomaly=gm_adv,
                higher_is_better=True,
                evidence_table="finance_invoices",
                evidence_ids=disc_ev,
                recoverable_impact_bhd=disc_rec_bhd if gm_adv else 0.0,
            )
            f_dso = MetricFinding(
                metric_id="dso_days",
                display_name="Days Sales Outstanding (DSO)",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope,
                stat_test=dso_test,
                is_adverse_anomaly=dso_adv,
                higher_is_better=False,
                evidence_table="finance_invoices",
                evidence_ids=ov_ev,
                recoverable_impact_bhd=ov_rec_bhd if dso_adv else 0.0,
            )
            f_ov60 = MetricFinding(
                metric_id="ar_overdue_60d_pct",
                display_name="AR Overdue 60+ Days Rate",
                department_id=self.department_id,
                scope_type="region_segment",
                scope_label=scope,
                stat_test=ov60_test,
                is_adverse_anomaly=ov60_adv,
                higher_is_better=False,
                evidence_table="finance_invoices",
                evidence_ids=ov_ev,
                recoverable_impact_bhd=ov_rec_bhd if ov60_adv else 0.0,
            )

            for ff in (f_disc, f_gm, f_dso, f_ov60):
                findings.append(ff)
                if ff.is_adverse_anomaly:
                    adverse.append(ff)

            if disc_adv and gm_adv:
                total_recoverable_bhd += disc_rec_bhd
                evidence_inv_ids.extend(disc_ev[:6])
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="region_segment",
                        entity_id=f"{row['region']}::{row['segment']}::margin",
                        entity_label=f"{scope} Margin Erosion",
                        department_id=self.department_id,
                        classification="discount_margin_erosion",
                        summary=(
                            f"{scope} average invoice discount jumped {float(base['avg_discount_pct']):.1f}% -> "
                            f"{curr_disc:.1f}%, compressing realized gross margin from {float(base['gross_margin_pct']):.1f}% "
                            f"to {curr_gm:.1f}% (recoverable gross profit: BHD {disc_rec_bhd:,.2f})."
                        ),
                        metrics={
                            "region": row["region"],
                            "segment": row["segment"],
                            "avg_discount_pct": curr_disc,
                            "baseline_avg_discount_pct": float(base["avg_discount_pct"]),
                            "gross_margin_pct": curr_gm,
                            "baseline_gross_margin_pct": float(base["gross_margin_pct"]),
                            "invoice_count": curr_n,
                        },
                        recoverable_bhd=disc_rec_bhd,
                        evidence_table="finance_invoices",
                        evidence_ids=disc_ev,
                    )
                )

            if dso_adv and ov60_adv:
                total_recoverable_bhd += ov_rec_bhd
                evidence_inv_ids.extend(ov_ev[:6])
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="region_segment",
                        entity_id=f"{row['region']}::{row['segment']}::ar",
                        entity_label=f"{scope} AR Collection Stall",
                        department_id=self.department_id,
                        classification="ar_collection_stall",
                        summary=(
                            f"{scope} DSO rose {float(base['dso_days'] or 0):.1f}d -> {curr_dso:.1f}d and 60+ day overdue "
                            f"invoices jumped {int(base['overdue_60d_count'])/base_n:.1%} -> {int(row['overdue_60d_count'])/curr_n:.1%}, "
                            f"trapping BHD {ov_rec_bhd:,.2f} in working capital."
                        ),
                        metrics={
                            "region": row["region"],
                            "segment": row["segment"],
                            "dso_days": curr_dso,
                            "baseline_dso_days": float(base["dso_days"] or 0),
                            "ar_overdue_60d_pct": round(int(row["overdue_60d_count"]) / curr_n, 4),
                            "baseline_ar_overdue_60d_pct": round(int(base["overdue_60d_count"]) / base_n, 4),
                            "overdue_60d_bhd": ov_rec_bhd,
                            "invoice_count": curr_n,
                        },
                        recoverable_bhd=ov_rec_bhd,
                        evidence_table="finance_invoices",
                        evidence_ids=ov_ev,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="Finance, Margin & AR",
            health_status=health,
            summary_kpis={
                "invoice_count": tot_inv,
                "recognized_revenue_bhd": round(tot_rec, 2),
                "net_billed_bhd": round(tot_net, 2),
                "list_amount_bhd": round(tot_list, 2),
                "gross_profit_bhd": round(tot_rec - tot_cogs, 2),
                "avg_discount_pct": round(weighted_disc, 2),
                "gross_margin_pct": round(dept_gm_pct, 2),
                "dso_days": round(dept_dso, 2),
                "ar_overdue_60d_pct": round(tot_ov60 / max(1, tot_inv), 4),
                "overdue_60d_bhd": round(tot_ov60_bhd, 2),
                "bookings_to_recognized_ratio": round(tot_net / max(1.0, tot_list), 4),
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={"finance_invoices": list(dict.fromkeys(evidence_inv_ids))[:12]},
            recoverable_impact_bhd=round(total_recoverable_bhd, 2),
            notes=[
                "Recognized revenue is tracked separately from list billings and bookings (currency: BHD).",
                "Gross margin % = (recognized_revenue_bhd - cogs_bhd) / recognized_revenue_bhd.",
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
        rs_curr = self._query_rs_summary(conn, scenario_id, analysis_start, analysis_end)
        for r in rs_curr:
            for k in ("list_amount_bhd", "net_billed_bhd", "recognized_revenue_bhd", "cogs_bhd", "gross_profit_bhd", "avg_discount_pct", "gross_margin_pct", "dso_days", "overdue_60d_bhd"):
                if r[k] is not None:
                    r[k] = float(r[k])
            r["ar_overdue_60d_pct"] = round(int(r["overdue_60d_count"]) / max(1, int(r["invoice_count"])), 4)

        aging_rows = fetch_all(
            conn,
            """
            SELECT
                ar_status,
                COUNT(*) AS invoice_count,
                ROUND(COALESCE(SUM(net_billed_bhd), 0)::numeric, 2) AS total_bhd
            FROM finance_invoices
            WHERE scenario_id = %s AND issued_date BETWEEN %s AND %s
            GROUP BY ar_status
            ORDER BY ar_status
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for r in aging_rows:
            r["total_bhd"] = float(r["total_bhd"])

        monthly_trend = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', issued_date), 'YYYY-MM') AS month,
                ROUND(AVG(discount_pct)::numeric, 2) AS avg_discount_pct,
                ROUND(
                    CASE WHEN SUM(recognized_revenue_bhd) > 0
                         THEN ((SUM(recognized_revenue_bhd) - SUM(cogs_bhd)) / SUM(recognized_revenue_bhd)) * 100.0
                         ELSE 0 END::numeric,
                    2
                ) AS gross_margin_pct,
                ROUND(COALESCE(AVG(days_to_pay) FILTER (WHERE days_to_pay IS NOT NULL), 0)::numeric, 2) AS dso_days,
                ROUND(COALESCE(SUM(recognized_revenue_bhd), 0)::numeric, 2) AS recognized_revenue_bhd,
                ROUND(COALESCE(SUM(net_billed_bhd) FILTER (WHERE ar_status = 'overdue_60d_plus'), 0)::numeric, 2) AS overdue_60d_bhd
            FROM finance_invoices
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        for r in monthly_trend:
            for k in ("avg_discount_pct", "gross_margin_pct", "dso_days", "recognized_revenue_bhd", "overdue_60d_bhd"):
                r[k] = float(r[k])

        top_invoices = fetch_all(
            conn,
            """
            SELECT invoice_id, account_id, region, segment, issued_date,
                   list_amount_bhd, discount_pct, net_billed_bhd, gross_margin_pct,
                   days_to_pay, days_overdue, ar_status
            FROM finance_invoices
            WHERE scenario_id = %s AND issued_date BETWEEN %s AND %s
            ORDER BY discount_pct DESC, days_overdue DESC
            LIMIT 15
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for r in top_invoices:
            r["issued_date"] = r["issued_date"].isoformat()
            for k in ("list_amount_bhd", "discount_pct", "net_billed_bhd", "gross_margin_pct"):
                r[k] = float(r[k])

        return {
            "region_segment_summary": rs_curr,
            "ar_aging_buckets": aging_rows,
            "monthly_trend": monthly_trend,
            "top_margin_erosion_invoices": top_invoices,
        }
