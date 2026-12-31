"""Operations & Fulfillment Department Pack — delivery SLAs, stockouts, and downstream churn linkage."""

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


class OperationsDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "operations"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="operations",
            display_name="Operations & Fulfillment",
            description=(
                "Monitors hardware kit, field deployment, ERP integration, and site activation delivery times, "
                "stockout/delay rates, on-time SLA compliance, and lagged 90-day churn linked to delayed deliveries."
            ),
            owner_role="VP Operations",
            entry_mode="operations",
            entity_label="Regional Fulfillment Cohort",
            primary_tables=["service_deliveries", "subscriptions"],
            kpi_ids=[
                "delivery_volume",
                "median_fulfillment_days",
                "p90_fulfillment_days",
                "on_time_delivery_rate",
                "stockout_or_delay_rate",
                "delayed_delivery_early_churn_rate",
            ],
            chart_specs=[
                {"id": "regional_fulfillment", "type": "dual_bar_line", "title": "Fulfillment Cycle Time vs. On-Time SLA %"},
                {"id": "delay_reasons", "type": "bar", "title": "Delay & Stockout Breakdown"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["service_deliveries", "subscriptions"]

    def _query_region_stats(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
        data_end: date,
    ) -> list[dict[str, Any]]:
        mat_90 = data_end - timedelta(days=90)
        return fetch_all(
            conn,
            """
            SELECT
                d.region,
                COUNT(*) AS delivery_count,
                COUNT(*) FILTER (WHERE d.on_time) AS on_time_count,
                COUNT(*) FILTER (WHERE NOT d.on_time) AS delayed_count,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY d.fulfillment_days)::numeric, 2) AS med_fulfill_days,
                ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY d.fulfillment_days)::numeric, 2) AS p90_fulfill_days,
                COUNT(*) FILTER (WHERE NOT d.on_time AND s.started_at <= %s) AS delayed_matured_90d,
                COUNT(*) FILTER (
                    WHERE NOT d.on_time AND s.started_at <= %s
                      AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90
                ) AS delayed_churn_90d,
                COALESCE(SUM(s.mrr_bhd) FILTER (
                    WHERE NOT d.on_time AND s.started_at <= %s
                      AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90
                ), 0) AS delayed_churned_mrr_90d,
                COUNT(*) FILTER (WHERE d.on_time AND s.started_at <= %s) AS ontime_matured_90d,
                COUNT(*) FILTER (
                    WHERE d.on_time AND s.started_at <= %s
                      AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90
                ) AS ontime_churn_90d,
                (ARRAY_AGG(d.delivery_id ORDER BY d.fulfillment_days DESC) FILTER (WHERE NOT d.on_time))[1:8] AS sample_delayed_ids,
                (ARRAY_AGG(s.subscription_id ORDER BY s.churned_at)
                    FILTER (WHERE NOT d.on_time AND s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90))[1:8] AS sample_churned_subs
            FROM service_deliveries d
            JOIN subscriptions s
              ON s.scenario_id = d.scenario_id AND s.subscription_id = d.subscription_id
            WHERE d.scenario_id = %s
              AND d.ordered_date BETWEEN %s AND %s
            GROUP BY d.region
            ORDER BY d.region
            """,
            (mat_90, mat_90, mat_90, mat_90, mat_90, scenario_id, start, end),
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
        sc = fetch_one(conn, "SELECT window_end FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        data_end = sc["window_end"] if sc else analysis_end
        is_yoy = analysis_start.month == baseline_start.month
        z_kind = "yoy_robust_z" if is_yoy else "seasonal_robust_z"

        curr_rows = self._query_region_stats(conn, scenario_id, analysis_start, analysis_end, data_end)
        base_rows = self._query_region_stats(conn, scenario_id, baseline_start, baseline_end, data_end)
        base_map = {r["region"]: r for r in base_rows}

        monthly_base_rows = fetch_all(
            conn,
            """
            SELECT
                region,
                DATE_TRUNC('month', ordered_date)::date AS mo,
                PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY fulfillment_days) AS med_days
            FROM service_deliveries
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
            GROUP BY region, mo
            ORDER BY region, mo
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        base_med_series: dict[str, list[float]] = {}
        for mr in monthly_base_rows:
            base_med_series.setdefault(mr["region"], []).append(float(mr["med_days"]))

        alpha_bonf = reg.default_alpha / max(1, len(curr_rows))

        delay_reason_rows = fetch_all(
            conn,
            """
            SELECT region, delay_reason, COUNT(*) AS cnt
            FROM service_deliveries
            WHERE scenario_id = %s
              AND ordered_date BETWEEN %s AND %s
              AND NOT on_time
              AND delay_reason IS NOT NULL
            GROUP BY region, delay_reason
            ORDER BY region, cnt DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        top_delays_map: dict[str, list[str]] = {}
        for dr in delay_reason_rows:
            if len(top_delays_map.setdefault(dr["region"], [])) < 3:
                top_delays_map[dr["region"]].append(str(dr["delay_reason"]))

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        ev_del_ids: list[str] = []
        ev_sub_ids: list[str] = []
        total_recoverable_bhd = 0.0

        tot_del = sum(int(r["delivery_count"]) for r in curr_rows)
        tot_ontime = sum(int(r["on_time_count"]) for r in curr_rows)
        tot_delayed = sum(int(r["delayed_count"]) for r in curr_rows)
        tot_del_mat = sum(int(r["delayed_matured_90d"]) for r in curr_rows)
        tot_del_ch = sum(int(r["delayed_churn_90d"]) for r in curr_rows)
        avg_med_days = (
            sum(float(r["med_fulfill_days"]) * int(r["delivery_count"]) for r in curr_rows) / max(1, tot_del)
        )

        for row in curr_rows:
            region = row["region"]
            base = base_map.get(region)
            if not base:
                continue
            curr_n = int(row["delivery_count"])
            base_n = int(base["delivery_count"])
            if curr_n < 15 or base_n < 15:
                continue

            delay_test = two_proportion_z_test(
                int(row["delayed_count"]),
                curr_n,
                int(base["delayed_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.15,
                min_rel_delta=0.60,
            )
            med_test = robust_z_score(
                float(row["med_fulfill_days"]),
                base_med_series.get(region, [float(base["med_fulfill_days"])]),
                test_type=z_kind,
                alpha=alpha_bonf,
                floor=1.0,
                min_abs_delta=2.5,
                min_rel_delta=0.35,
                sample_size_current=curr_n,
                min_baseline_points=2,
            )
            ontime_test = two_proportion_z_test(
                int(row["on_time_count"]),
                curr_n,
                int(base["on_time_count"]),
                base_n,
                alpha=alpha_bonf,
                min_n=reg.min_sample_size,
                min_abs_delta=0.15,
                min_rel_delta=0.15,
            )
            del_churn_test = two_proportion_z_test(
                int(row["delayed_churn_90d"]),
                int(row["delayed_matured_90d"]),
                int(row["ontime_churn_90d"]),
                int(row["ontime_matured_90d"]),
                alpha=reg.default_alpha,
                min_n=10,
                min_abs_delta=0.10,
                min_rel_delta=0.50,
            )

            delay_adv = delay_test.is_significant and delay_test.direction == "higher"
            med_adv = med_test.is_significant and med_test.direction == "higher"
            ontime_adv = ontime_test.is_significant and ontime_test.direction == "lower"
            churn_adv = del_churn_test.is_significant and del_churn_test.direction == "higher"

            del_ids = list(row["sample_delayed_ids"] or [])
            sub_ids = list(row["sample_churned_subs"] or [])
            annual_impact_bhd = round(float(row["delayed_churned_mrr_90d"]) * 12.0, 2)

            f_delay = MetricFinding(
                metric_id="stockout_or_delay_rate",
                display_name="Stockout / Delivery Delay Rate",
                department_id=self.department_id,
                scope_type="region",
                scope_label=region,
                stat_test=delay_test,
                is_adverse_anomaly=delay_adv,
                higher_is_better=False,
                evidence_table="service_deliveries",
                evidence_ids=del_ids,
                recoverable_impact_bhd=annual_impact_bhd if delay_adv else 0.0,
            )
            f_med = MetricFinding(
                metric_id="median_fulfillment_days",
                display_name="Median Fulfillment Time (Days)",
                department_id=self.department_id,
                scope_type="region",
                scope_label=region,
                stat_test=med_test,
                is_adverse_anomaly=med_adv,
                higher_is_better=False,
                evidence_table="service_deliveries",
                evidence_ids=del_ids,
                recoverable_impact_bhd=annual_impact_bhd if med_adv else 0.0,
            )
            f_ontime = MetricFinding(
                metric_id="on_time_delivery_rate",
                display_name="On-Time Delivery Rate",
                department_id=self.department_id,
                scope_type="region",
                scope_label=region,
                stat_test=ontime_test,
                is_adverse_anomaly=ontime_adv,
                higher_is_better=True,
                evidence_table="service_deliveries",
                evidence_ids=del_ids,
            )
            f_churn = MetricFinding(
                metric_id="delayed_delivery_early_churn_rate",
                display_name="Delayed-Delivery 90d Churn Rate",
                department_id=self.department_id,
                scope_type="region",
                scope_label=region,
                stat_test=del_churn_test,
                is_adverse_anomaly=churn_adv,
                higher_is_better=False,
                evidence_table="subscriptions",
                evidence_ids=sub_ids,
                recoverable_impact_bhd=annual_impact_bhd if churn_adv else 0.0,
            )

            for ff in (f_delay, f_med, f_ontime, f_churn):
                findings.append(ff)
                if ff.is_adverse_anomaly:
                    adverse.append(ff)

            if delay_adv and med_adv:
                total_recoverable_bhd += annual_impact_bhd
                ev_del_ids.extend(del_ids[:6])
                ev_sub_ids.extend(sub_ids[:6])
                delay_rate = int(row["delayed_count"]) / curr_n
                base_delay_rate = int(base["delayed_count"]) / base_n
                del_ch_rate = int(row["delayed_churn_90d"]) / max(1, int(row["delayed_matured_90d"]))
                on_ch_rate = int(row["ontime_churn_90d"]) / max(1, int(row["ontime_matured_90d"]))
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="region_segment",
                        entity_id=f"{region}::fulfillment",
                        entity_label=f"{region} Fulfillment Backlog",
                        department_id=self.department_id,
                        classification="fulfillment_backlog_delay",
                        summary=(
                            f"{region} delivery delays jumped {base_delay_rate:.1%} -> {delay_rate:.1%} "
                            f"(median cycle {float(base['med_fulfill_days']):.1f}d -> {float(row['med_fulfill_days']):.1f}d), "
                            f"driving {del_ch_rate:.1%} 90-day early churn vs. {on_ch_rate:.1%} for on-time deliveries "
                            f"(annualized attrition impact: BHD {annual_impact_bhd:,.2f})."
                        ),
                        metrics={
                            "region": region,
                            "delivery_count": curr_n,
                            "delayed_count": int(row["delayed_count"]),
                            "stockout_or_delay_rate": round(delay_rate, 4),
                            "baseline_delay_rate": round(base_delay_rate, 4),
                            "on_time_delivery_rate": round(int(row["on_time_count"]) / curr_n, 4),
                            "median_fulfillment_days": float(row["med_fulfill_days"]),
                            "baseline_median_fulfillment_days": float(base["med_fulfill_days"]),
                            "delayed_churn_90d_rate": round(del_ch_rate, 4),
                            "ontime_churn_90d_rate": round(on_ch_rate, 4),
                            "delayed_churn_90d_subs": int(row["delayed_churn_90d"]),
                            "top_delay_reasons": top_delays_map.get(region, []),
                        },
                        recoverable_bhd=annual_impact_bhd,
                        evidence_table="service_deliveries",
                        evidence_ids=del_ids,
                    )
                )

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id=self.department_id,
            display_name="Operations & Fulfillment",
            health_status=health,
            summary_kpis={
                "delivery_volume": tot_del,
                "on_time_delivery_rate": round(tot_ontime / max(1, tot_del), 4),
                "stockout_or_delay_rate": round(tot_delayed / max(1, tot_del), 4),
                "median_fulfillment_days": round(avg_med_days, 2),
                "delayed_delivery_early_churn_rate": round(tot_del_ch / max(1, tot_del_mat), 4) if tot_del_mat else 0.0,
                "delayed_churned_subs": tot_del_ch,
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={
                "service_deliveries": list(dict.fromkeys(ev_del_ids))[:12],
                "subscriptions": list(dict.fromkeys(ev_sub_ids))[:12],
            },
            recoverable_impact_bhd=round(total_recoverable_bhd, 2),
            notes=[
                "90-day early churn cohorts strictly apply maturity cutoff (window_end - 90 days).",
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
        sc = fetch_one(conn, "SELECT window_end FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        data_end = sc["window_end"] if sc else analysis_end
        reg_rows = self._query_region_stats(conn, scenario_id, analysis_start, analysis_end, data_end)
        for r in reg_rows:
            cnt = max(1, int(r["delivery_count"]))
            r["on_time_delivery_rate"] = round(int(r["on_time_count"]) / cnt, 4)
            r["stockout_or_delay_rate"] = round(int(r["delayed_count"]) / cnt, 4)
            r["med_fulfill_days"] = float(r["med_fulfill_days"])
            r["p90_fulfill_days"] = float(r["p90_fulfill_days"])
            r["delayed_churned_mrr_90d"] = float(r["delayed_churned_mrr_90d"])
            r["delayed_churn_90d_rate"] = round(int(r["delayed_churn_90d"]) / max(1, int(r["delayed_matured_90d"])), 4) if int(r["delayed_matured_90d"]) else 0.0
            r["ontime_churn_90d_rate"] = round(int(r["ontime_churn_90d"]) / max(1, int(r["ontime_matured_90d"])), 4) if int(r["ontime_matured_90d"]) else 0.0

        type_rows = fetch_all(
            conn,
            """
            SELECT
                delivery_type,
                COUNT(*) AS delivery_count,
                COUNT(*) FILTER (WHERE on_time) AS on_time_count,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY fulfillment_days)::numeric, 2) AS med_fulfill_days,
                ROUND(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY fulfillment_days)::numeric, 2) AS p90_fulfill_days
            FROM service_deliveries
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
            GROUP BY delivery_type
            ORDER BY delivery_type
            """,
            (scenario_id, analysis_start, analysis_end),
        )
        for r in type_rows:
            r["on_time_delivery_rate"] = round(int(r["on_time_count"]) / max(1, int(r["delivery_count"])), 4)
            r["med_fulfill_days"] = float(r["med_fulfill_days"])
            r["p90_fulfill_days"] = float(r["p90_fulfill_days"])

        reason_rows = fetch_all(
            conn,
            """
            SELECT delay_reason, COUNT(*) AS cnt
            FROM service_deliveries
            WHERE scenario_id = %s
              AND ordered_date BETWEEN %s AND %s
              AND delay_reason IS NOT NULL
            GROUP BY delay_reason
            ORDER BY cnt DESC
            """,
            (scenario_id, analysis_start, analysis_end),
        )

        monthly_trend = fetch_all(
            conn,
            """
            SELECT
                TO_CHAR(DATE_TRUNC('month', ordered_date), 'YYYY-MM') AS month,
                COUNT(*) AS delivery_count,
                ROUND((COUNT(*) FILTER (WHERE on_time)::numeric / NULLIF(COUNT(*), 0)), 4) AS on_time_delivery_rate,
                ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY fulfillment_days)::numeric, 2) AS med_fulfill_days
            FROM service_deliveries
            WHERE scenario_id = %s
            GROUP BY 1
            ORDER BY 1
            """,
            (scenario_id,),
        )
        for r in monthly_trend:
            r["on_time_delivery_rate"] = float(r["on_time_delivery_rate"] or 0.0)
            r["med_fulfill_days"] = float(r["med_fulfill_days"] or 0.0)

        delayed_vs_ontime = [
            {
                "cohort": r["region"],
                "delayed_churn_90d_rate": r["delayed_churn_90d_rate"],
                "ontime_churn_90d_rate": r["ontime_churn_90d_rate"],
                "delayed_n": int(r["delayed_matured_90d"]),
                "ontime_n": int(r["ontime_matured_90d"]),
            }
            for r in reg_rows
        ]

        return {
            "regional_fulfillment": reg_rows,
            "delivery_type_breakdown": type_rows,
            "delay_reason_breakdown": reason_rows,
            "monthly_trend": monthly_trend,
            "delayed_vs_ontime_churn": delayed_vs_ontime,
        }
