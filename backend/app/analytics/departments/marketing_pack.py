"""Marketing Department Pack — media efficiency vs. lead quality, pipeline, ARR/spend, CAC, retention."""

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


class MarketingDepartmentPack(BaseDepartmentModule):
    @property
    def department_id(self) -> str:
        return "marketing"

    def metadata(self) -> DepartmentMetadata:
        return DepartmentMetadata(
            department_id="marketing",
            display_name="Marketing Campaigns & Media",
            description="Evaluates per-campaign and per-channel spend, impressions, clicks, ICP quality, event-based MQL->SQL, booked new ARR/spend, CAC payback, and cohort retention.",
            owner_role="VP Marketing",
            entry_mode="marketing",
            entity_label="Campaign / Channel",
            primary_tables=["campaigns", "campaign_daily_metrics", "leads", "lead_stage_events"],
            kpi_ids=[
                "spend_bhd", "impressions", "clicks", "ctr", "cpc_bhd", "cpm_bhd",
                "leads_generated", "cpl_bhd", "avg_icp_score", "mql_to_sql_rate",
                "cost_per_sql_bhd", "attributed_pipeline_bhd", "pipeline_to_spend",
                "booked_new_arr_to_spend", "campaign_cac_bhd", "cac_payback_months",
                "cohort_90d_retention",
            ],
            chart_specs=[
                {"id": "media_vs_quality", "type": "dual_bar_line", "title": "Spend & Clicks vs. ICP & MQL->SQL"},
                {"id": "channel_economics", "type": "bar", "title": "Booked New ARR / Spend by Channel"},
            ],
        )

    def evidence_tables(self) -> list[str]:
        return ["campaigns", "leads", "lead_stage_events", "opportunities", "subscriptions"]

    def _query_campaign_summary(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        start: date,
        end: date,
        data_end: date,
    ) -> list[dict[str, Any]]:
        maturity_cutoff = data_end - timedelta(days=90)
        return fetch_all(
            conn,
            """
            WITH media AS (
                SELECT
                    campaign_id,
                    COALESCE(SUM(spend_bhd), 0) AS spend_bhd,
                    COALESCE(SUM(impressions), 0) AS impressions,
                    COALESCE(SUM(clicks), 0) AS clicks
                FROM campaign_daily_metrics
                WHERE scenario_id = %s AND metric_date BETWEEN %s AND %s
                GROUP BY campaign_id
            ),
            lead_ev AS (
                SELECT
                    scenario_id,
                    lead_id,
                    BOOL_OR(stage = 'MQL') AS reached_mql,
                    BOOL_OR(stage = 'SQL') AS reached_sql
                FROM lead_stage_events
                WHERE scenario_id = %s
                GROUP BY scenario_id, lead_id
            ),
            cohort AS (
                SELECT
                    l.campaign_id,
                    COUNT(DISTINCT l.lead_id) AS leads_count,
                    ROUND(AVG(l.icp_score), 2) AS avg_icp_score,
                    SUM(CASE WHEN COALESCE(le.reached_mql, FALSE) THEN 1 ELSE 0 END) AS mql_count,
                    SUM(CASE WHEN COALESCE(le.reached_sql, FALSE) THEN 1 ELSE 0 END) AS sql_count,
                    COALESCE(SUM(o.acv_bhd), 0) AS pipeline_acv_bhd,
                    SUM(CASE WHEN o.outcome = 'won' THEN 1 ELSE 0 END) AS won_customers,
                    COALESCE(SUM(CASE WHEN o.outcome = 'won' THEN o.acv_bhd ELSE 0 END), 0) AS won_acv_bhd,
                    SUM(CASE WHEN s.subscription_id IS NOT NULL AND s.started_at <= %s THEN 1 ELSE 0 END) AS matured_subs,
                    SUM(CASE WHEN s.subscription_id IS NOT NULL AND s.started_at <= %s
                              AND (s.churned_at IS NULL OR (s.churned_at - s.started_at) > 90)
                             THEN 1 ELSE 0 END) AS retained_90d_subs,
                    (ARRAY_AGG(l.lead_id ORDER BY l.icp_score ASC, l.lead_id))[1:6] AS sample_low_icp_leads
                FROM leads l
                LEFT JOIN lead_ev le ON le.scenario_id = l.scenario_id AND le.lead_id = l.lead_id
                LEFT JOIN opportunities o ON o.scenario_id = l.scenario_id AND o.lead_id = l.lead_id
                LEFT JOIN subscriptions s ON s.scenario_id = o.scenario_id AND s.opportunity_id = o.opportunity_id
                WHERE l.scenario_id = %s
                  AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                GROUP BY l.campaign_id
            )
            SELECT
                c.campaign_id,
                c.name,
                c.channel,
                c.target_region,
                c.target_segment,
                COALESCE(m.spend_bhd, 0) AS spend_bhd,
                COALESCE(m.impressions, 0) AS impressions,
                COALESCE(m.clicks, 0) AS clicks,
                COALESCE(ch.leads_count, 0) AS leads_count,
                ch.avg_icp_score,
                COALESCE(ch.mql_count, 0) AS mql_count,
                COALESCE(ch.sql_count, 0) AS sql_count,
                COALESCE(ch.pipeline_acv_bhd, 0) AS pipeline_acv_bhd,
                COALESCE(ch.won_customers, 0) AS won_customers,
                COALESCE(ch.won_acv_bhd, 0) AS won_acv_bhd,
                COALESCE(ch.matured_subs, 0) AS matured_subs,
                COALESCE(ch.retained_90d_subs, 0) AS retained_90d_subs,
                ch.sample_low_icp_leads
            FROM campaigns c
            LEFT JOIN media m ON m.campaign_id = c.campaign_id
            LEFT JOIN cohort ch ON ch.campaign_id = c.campaign_id
            WHERE c.scenario_id = %s
            ORDER BY c.campaign_id
            """,
            (scenario_id, start, end, scenario_id, maturity_cutoff, maturity_cutoff, scenario_id, start, end, scenario_id),
        )

    def _enrich_campaign_row(self, r: dict[str, Any], gross_margin: float) -> dict[str, Any]:
        spend = float(r["spend_bhd"])
        imps = int(r["impressions"])
        clicks = int(r["clicks"])
        leads = int(r["leads_count"])
        mql = int(r["mql_count"])
        sql = int(r["sql_count"])
        pipe = float(r["pipeline_acv_bhd"])
        won = int(r["won_customers"])
        won_acv = float(r["won_acv_bhd"])
        mat_subs = int(r["matured_subs"])
        ret_subs = int(r["retained_90d_subs"])
        avg_mrr = (won_acv / 12.0 / won) if won > 0 else None
        cac = (spend / won) if won > 0 else None
        payback = (cac / (avg_mrr * gross_margin)) if (cac is not None and avg_mrr and avg_mrr > 0) else None

        return {
            "campaign_id": r["campaign_id"],
            "name": r["name"],
            "channel": r["channel"],
            "target_region": r["target_region"],
            "target_segment": r["target_segment"],
            "spend_bhd": round(spend, 2),
            "impressions": imps,
            "clicks": clicks,
            "ctr": round(clicks / imps, 4) if imps > 0 else 0.0,
            "cpc_bhd": round(spend / clicks, 2) if clicks > 0 else None,
            "cpm_bhd": round((spend / imps) * 1000.0, 2) if imps > 0 else None,
            "leads_generated": leads,
            "cpl_bhd": round(spend / leads, 2) if leads > 0 else None,
            "avg_icp_score": float(r["avg_icp_score"]) if r["avg_icp_score"] is not None else None,
            "mql_count": mql,
            "sql_count": sql,
            "mql_to_sql_rate": round(sql / mql, 4) if mql > 0 else None,
            "cost_per_sql_bhd": round(spend / sql, 2) if sql > 0 else None,
            "attributed_pipeline_bhd": round(pipe, 2),
            "pipeline_to_spend": round(pipe / spend, 2) if spend > 0 else None,
            "won_customers": won,
            "booked_new_arr_bhd": round(won_acv, 2),
            "booked_new_arr_to_spend": round(won_acv / spend, 2) if spend > 0 else None,
            "booked_new_arr_to_spend_label": "Booked New ARR / Spend (non-recognized ROAS)",
            "campaign_cac_bhd": round(cac, 2) if cac is not None else None,
            "cac_payback_months": round(payback, 2) if payback is not None else None,
            "gross_margin_assumption": gross_margin,
            "matured_90d_subs": mat_subs,
            "cohort_90d_retention": round(ret_subs / mat_subs, 4) if mat_subs > 0 else None,
            "sample_low_icp_leads": list(r["sample_low_icp_leads"] or []),
        }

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

        curr_raw = self._query_campaign_summary(conn, scenario_id, analysis_start, analysis_end, data_end)
        base_raw = self._query_campaign_summary(conn, scenario_id, baseline_start, baseline_end, data_end)
        curr_by_id = {r["campaign_id"]: self._enrich_campaign_row(r, reg.gross_margin_assumption) for r in curr_raw}
        base_by_id = {r["campaign_id"]: self._enrich_campaign_row(r, reg.gross_margin_assumption) for r in base_raw}

        # Weekly ICP, spend, and clicks series per campaign for robust z-tests.
        is_yoy = analysis_start.month == baseline_start.month
        z_kind = "yoy_robust_z" if is_yoy else "seasonal_robust_z"

        base_weekly_icp = fetch_all(
            conn,
            """
            SELECT campaign_id, DATE_TRUNC('week', created_at AT TIME ZONE 'Asia/Bahrain')::date AS wk,
                   AVG(icp_score) AS avg_icp
            FROM leads
            WHERE scenario_id = %s
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            GROUP BY campaign_id, wk
            ORDER BY campaign_id, wk
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        icp_series: dict[str, list[float]] = {}
        for row in base_weekly_icp:
            icp_series.setdefault(row["campaign_id"], []).append(float(row["avg_icp"]))

        base_weekly_media = fetch_all(
            conn,
            """
            SELECT campaign_id, DATE_TRUNC('week', metric_date)::date AS wk,
                   AVG(spend_bhd) AS avg_spend,
                   AVG(clicks) AS avg_clicks
            FROM campaign_daily_metrics
            WHERE scenario_id = %s AND metric_date BETWEEN %s AND %s
            GROUP BY campaign_id, wk
            ORDER BY campaign_id, wk
            """,
            (scenario_id, baseline_start, baseline_end),
        )
        spend_series: dict[str, list[float]] = {}
        clicks_series: dict[str, list[float]] = {}
        for row in base_weekly_media:
            spend_series.setdefault(row["campaign_id"], []).append(float(row["avg_spend"]))
            clicks_series.setdefault(row["campaign_id"], []).append(float(row["avg_clicks"]))

        # Aggregate department-wide baseline win value per SQL for recoverable impact estimation.
        all_curr_mql = sum(c["mql_count"] for c in curr_by_id.values())
        all_curr_sql = sum(c["sql_count"] for c in curr_by_id.values())
        all_base_mql = sum(b["mql_count"] for b in base_by_id.values())
        all_base_sql = sum(b["sql_count"] for b in base_by_id.values())
        all_base_won = sum(b["won_customers"] for b in base_by_id.values())
        all_base_acv = sum(b["booked_new_arr_bhd"] for b in base_by_id.values())
        avg_won_acv = (all_base_acv / all_base_won) if all_base_won > 0 else 10000.0
        base_sql_to_win = (all_base_won / all_base_sql) if all_base_sql > 0 else 0.40

        findings: list[MetricFinding] = []
        adverse: list[MetricFinding] = []
        bottlenecks: list[EntityBottleneck] = []
        sample_ev: dict[str, list[str]] = {"campaigns": [], "leads": []}
        total_recoverable = 0.0

        days_curr = max(1, (analysis_end - analysis_start).days + 1)

        # Department-wide MQL->SQL check.
        dept_mql_sql_test = two_proportion_z_test(
            all_curr_sql, all_curr_mql, all_base_sql, all_base_mql,
            alpha=reg.default_alpha, min_abs_delta=0.06, min_rel_delta=0.15, min_n=reg.min_sample_size,
            note="Event-based MQL->SQL conversion across all campaigns (lead_stage_events).",
        )
        dept_finding = MetricFinding(
            metric_id="mql_to_sql_rate",
            display_name="MQL to SQL Conversion Rate",
            department_id="marketing",
            scope_type="department",
            scope_label="All Campaigns",
            stat_test=dept_mql_sql_test,
            is_adverse_anomaly=dept_mql_sql_test.is_significant and dept_mql_sql_test.direction == "lower",
            higher_is_better=True,
            evidence_table="campaigns",
            evidence_ids=list(curr_by_id.keys()),
        )
        findings.append(dept_finding)
        if dept_finding.is_adverse_anomaly:
            adverse.append(dept_finding)

        for cid, c in curr_by_id.items():
            b = base_by_id[cid]
            if c["avg_icp_score"] is None or b["avg_icp_score"] is None:
                continue

            icp_test = robust_z_score(
                c["avg_icp_score"],
                icp_series.get(cid, [b["avg_icp_score"]]),
                test_type=z_kind,
                alpha=reg.default_alpha,
                floor=2.0,
                min_abs_delta=8.0,
                min_rel_delta=0.12,
                sample_size_current=c["leads_generated"],
                note=f"Campaign {cid} weekly-normalized ICP score comparison.",
            )
            mql_test = two_proportion_z_test(
                c["sql_count"], c["mql_count"], b["sql_count"], b["mql_count"],
                alpha=reg.default_alpha,
                min_abs_delta=0.08,
                min_rel_delta=0.20,
                min_n=reg.min_sample_size,
                note=f"Campaign {cid} event-based MQL->SQL rate (lead_stage_events).",
            )
            spend_test = robust_z_score(
                c["spend_bhd"] / days_curr,
                spend_series.get(cid, []),
                test_type=z_kind,
                alpha=reg.default_alpha,
                floor=5.0,
                min_abs_delta=15.0,
                min_rel_delta=0.15,
                sample_size_current=days_curr,
                note=f"Campaign {cid} average daily spend (BHD).",
            )
            clicks_test = robust_z_score(
                c["clicks"] / days_curr,
                clicks_series.get(cid, []),
                test_type=z_kind,
                alpha=reg.default_alpha,
                floor=3.0,
                min_abs_delta=5.0,
                min_rel_delta=0.15,
                sample_size_current=days_curr,
                note=f"Campaign {cid} average daily clicks.",
            )

            icp_adv = icp_test.is_significant and icp_test.direction == "lower"
            mql_adv = mql_test.is_significant and mql_test.direction == "lower"
            media_stable = (
                not (spend_test.is_significant and spend_test.direction == "lower")
                and not (clicks_test.is_significant and clicks_test.direction == "lower")
            )

            icp_finding = MetricFinding(
                metric_id="avg_icp_score",
                display_name="Average ICP Fit Score",
                department_id="marketing",
                scope_type="campaign",
                scope_label=f"{cid} ({c['channel']})",
                stat_test=icp_test,
                is_adverse_anomaly=icp_adv,
                higher_is_better=True,
                evidence_table="leads",
                evidence_ids=c["sample_low_icp_leads"],
            )
            sql_finding = MetricFinding(
                metric_id="mql_to_sql_rate",
                display_name="MQL to SQL Conversion Rate",
                department_id="marketing",
                scope_type="campaign",
                scope_label=f"{cid} ({c['channel']})",
                stat_test=mql_test,
                is_adverse_anomaly=mql_adv,
                higher_is_better=True,
                evidence_table="campaigns",
                evidence_ids=[cid],
            )
            findings.extend([icp_finding, sql_finding])

            if icp_adv or mql_adv:
                recoverable_arr = 0.0
                if b["mql_to_sql_rate"] is not None and c["mql_to_sql_rate"] is not None:
                    missed_sqls = max(0.0, (b["mql_to_sql_rate"] - c["mql_to_sql_rate"]) * c["mql_count"])
                    recoverable_arr = round(missed_sqls * base_sql_to_win * avg_won_acv, 2)
                sql_finding.recoverable_impact_bhd = recoverable_arr
                total_recoverable += recoverable_arr
                if icp_adv:
                    adverse.append(icp_finding)
                if mql_adv:
                    adverse.append(sql_finding)
                sample_ev["campaigns"].append(cid)
                sample_ev["leads"].extend(c["sample_low_icp_leads"][:5])

                classification = "media_quality_divergence" if media_stable else "upstream_lead_drag"
                bottlenecks.append(
                    EntityBottleneck(
                        entity_type="campaign",
                        entity_id=cid,
                        entity_label=f"{cid} — {c['name']} ({c['channel']})",
                        department_id="marketing",
                        classification=classification,
                        summary=(
                            f"{cid} spend/clicks remained stable (spend delta={spend_test.delta_pct or 0:.1%}, "
                            f"clicks delta={clicks_test.delta_pct or 0:.1%}) while avg ICP dropped "
                            f"{b['avg_icp_score']:.1f} -> {c['avg_icp_score']:.1f} and MQL->SQL fell "
                            f"{(b['mql_to_sql_rate'] or 0):.1%} -> {(c['mql_to_sql_rate'] or 0):.1%}."
                        ),
                        metrics={
                            "channel": c["channel"],
                            "campaign_name": c["name"],
                            "target_region": c["target_region"],
                            "target_segment": c["target_segment"],
                            "spend_bhd": c["spend_bhd"],
                            "baseline_spend_bhd_scaled": round((b["spend_bhd"] / max(1, (baseline_end - baseline_start).days + 1)) * days_curr, 2),
                            "clicks": c["clicks"],
                            "media_stable": media_stable,
                            "avg_icp_score": c["avg_icp_score"],
                            "baseline_avg_icp_score": b["avg_icp_score"],
                            "mql_to_sql_rate": c["mql_to_sql_rate"],
                            "baseline_mql_to_sql_rate": b["mql_to_sql_rate"],
                            "attributed_pipeline_bhd": c["attributed_pipeline_bhd"],
                            "booked_new_arr_to_spend": c["booked_new_arr_to_spend"],
                            "spend_z": spend_test.z_score,
                            "clicks_z": clicks_test.z_score,
                        },
                        recoverable_bhd=recoverable_arr,
                        evidence_table="leads",
                        evidence_ids=c["sample_low_icp_leads"],
                    )
                )

        # Department-level summary KPIs.
        tot_spend = sum(c["spend_bhd"] for c in curr_by_id.values())
        tot_imps = sum(c["impressions"] for c in curr_by_id.values())
        tot_clicks = sum(c["clicks"] for c in curr_by_id.values())
        tot_leads = sum(c["leads_generated"] for c in curr_by_id.values())
        tot_pipe = sum(c["attributed_pipeline_bhd"] for c in curr_by_id.values())
        tot_arr = sum(c["booked_new_arr_bhd"] for c in curr_by_id.values())
        tot_won = sum(c["won_customers"] for c in curr_by_id.values())
        tot_mat = sum(c["matured_90d_subs"] for c in curr_by_id.values())
        weighted_icp = (
            sum((c["avg_icp_score"] or 0.0) * c["leads_generated"] for c in curr_by_id.values()) / max(1, tot_leads)
        )
        avg_mrr = (tot_arr / 12.0 / tot_won) if tot_won > 0 else None
        dept_cac = (tot_spend / tot_won) if tot_won > 0 else None
        dept_payback = (dept_cac / (avg_mrr * reg.gross_margin_assumption)) if (dept_cac and avg_mrr) else None

        health = "critical" if bottlenecks else ("warning" if adverse else "healthy")
        return DepartmentDiagnosticResult(
            department_id="marketing",
            display_name="Marketing Campaigns & Media",
            health_status=health,
            summary_kpis={
                "spend_bhd": round(tot_spend, 2),
                "impressions": tot_imps,
                "clicks": tot_clicks,
                "ctr": round(tot_clicks / tot_imps, 4) if tot_imps > 0 else 0.0,
                "cpc_bhd": round(tot_spend / tot_clicks, 2) if tot_clicks > 0 else None,
                "leads_generated": tot_leads,
                "cpl_bhd": round(tot_spend / tot_leads, 2) if tot_leads > 0 else None,
                "avg_icp_score": round(weighted_icp, 2),
                "mql_to_sql_rate": round(all_curr_sql / all_curr_mql, 4) if all_curr_mql > 0 else None,
                "cost_per_sql_bhd": round(tot_spend / all_curr_sql, 2) if all_curr_sql > 0 else None,
                "attributed_pipeline_bhd": round(tot_pipe, 2),
                "pipeline_to_spend": round(tot_pipe / tot_spend, 2) if tot_spend > 0 else None,
                "booked_new_arr_bhd": round(tot_arr, 2),
                "booked_new_arr_to_spend": round(tot_arr / tot_spend, 2) if tot_spend > 0 else None,
                "booked_new_arr_to_spend_note": "Booked New ARR / Spend (not recognized-revenue ROAS).",
                "campaign_cac_bhd": round(dept_cac, 2) if dept_cac is not None else None,
                "cac_payback_months": round(dept_payback, 2) if dept_payback is not None else None,
                "gross_margin_assumption": reg.gross_margin_assumption,
                "matured_90d_subs": tot_mat,
            },
            findings=findings,
            adverse_anomalies=adverse,
            bottlenecks=bottlenecks,
            sample_evidence={k: list(dict.fromkeys(v))[:12] for k, v in sample_ev.items() if v},
            recoverable_impact_bhd=round(total_recoverable, 2),
            notes=["MQL->SQL computed strictly from lead_stage_events; retention restricted to matured 90-day cohorts."],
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
        reg = load_metric_registry()
        sc = fetch_one(conn, "SELECT window_start, window_end FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        data_start = sc["window_start"] if sc else baseline_start
        data_end = sc["window_end"] if sc else analysis_end
        curr_rows = [
            self._enrich_campaign_row(r, reg.gross_margin_assumption)
            for r in self._query_campaign_summary(conn, scenario_id, analysis_start, analysis_end, data_end)
        ]
        base_rows = [
            self._enrich_campaign_row(r, reg.gross_margin_assumption)
            for r in self._query_campaign_summary(conn, scenario_id, baseline_start, baseline_end, data_end)
        ]
        # Aggregate by channel.
        by_channel: dict[str, dict[str, Any]] = {}
        for row in curr_rows:
            ch = row["channel"]
            agg = by_channel.setdefault(
                ch,
                {
                    "channel": ch, "spend_bhd": 0.0, "impressions": 0, "clicks": 0,
                    "leads_generated": 0, "mql_count": 0, "sql_count": 0,
                    "attributed_pipeline_bhd": 0.0, "booked_new_arr_bhd": 0.0, "won_customers": 0,
                },
            )
            for k in ("spend_bhd", "impressions", "clicks", "leads_generated", "mql_count", "sql_count", "attributed_pipeline_bhd", "booked_new_arr_bhd", "won_customers"):
                agg[k] += row[k]
        channels = []
        for agg in by_channel.values():
            agg["mql_to_sql_rate"] = round(agg["sql_count"] / agg["mql_count"], 4) if agg["mql_count"] > 0 else None
            agg["booked_new_arr_to_spend"] = round(agg["booked_new_arr_bhd"] / agg["spend_bhd"], 2) if agg["spend_bhd"] > 0 else None
            agg["cpl_bhd"] = round(agg["spend_bhd"] / agg["leads_generated"], 2) if agg["leads_generated"] > 0 else None
            agg["spend_bhd"] = round(agg["spend_bhd"], 2)
            agg["booked_new_arr_bhd"] = round(agg["booked_new_arr_bhd"], 2)
            agg["attributed_pipeline_bhd"] = round(agg["attributed_pipeline_bhd"], 2)
            channels.append(agg)

        monthly_rows = fetch_all(
            conn,
            """
            WITH media_monthly AS (
                SELECT
                    TO_CHAR(DATE_TRUNC('month', metric_date), 'YYYY-MM') AS month,
                    ROUND(COALESCE(SUM(spend_bhd), 0), 2) AS spend_bhd,
                    COALESCE(SUM(clicks), 0) AS clicks
                FROM campaign_daily_metrics
                WHERE scenario_id = %s
                  AND metric_date BETWEEN %s AND %s
                GROUP BY month
            ),
            lead_ev AS (
                SELECT
                    scenario_id,
                    lead_id,
                    BOOL_OR(stage = 'MQL') AS reached_mql,
                    BOOL_OR(stage = 'SQL') AS reached_sql
                FROM lead_stage_events
                WHERE scenario_id = %s
                GROUP BY scenario_id, lead_id
            ),
            lead_monthly AS (
                SELECT
                    TO_CHAR(DATE_TRUNC('month', l.created_at AT TIME ZONE 'Asia/Bahrain'), 'YYYY-MM') AS month,
                    COUNT(DISTINCT l.lead_id) AS leads,
                    SUM(CASE WHEN COALESCE(le.reached_mql, FALSE) THEN 1 ELSE 0 END) AS mqls,
                    SUM(CASE WHEN COALESCE(le.reached_sql, FALSE) THEN 1 ELSE 0 END) AS sqls,
                    ROUND(AVG(l.icp_score), 2) AS avg_icp_score
                FROM leads l
                LEFT JOIN lead_ev le ON le.scenario_id = l.scenario_id AND le.lead_id = l.lead_id
                WHERE l.scenario_id = %s
                  AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                GROUP BY month
            )
            SELECT
                COALESCE(m.month, l.month) AS month,
                COALESCE(m.spend_bhd, 0) AS spend_bhd,
                COALESCE(m.clicks, 0) AS clicks,
                COALESCE(l.leads, 0) AS leads,
                COALESCE(l.mqls, 0) AS mqls,
                COALESCE(l.sqls, 0) AS sqls,
                l.avg_icp_score
            FROM media_monthly m
            FULL OUTER JOIN lead_monthly l ON l.month = m.month
            ORDER BY month
            """,
            (scenario_id, data_start, data_end, scenario_id, scenario_id, data_start, data_end),
        )
        monthly_trend = [
            {
                "month": r["month"],
                "spend_bhd": round(float(r["spend_bhd"]), 2),
                "clicks": int(r["clicks"]),
                "leads": int(r["leads"]),
                "sqls": int(r["sqls"]),
                "mql_to_sql_rate": round(int(r["sqls"]) / int(r["mqls"]), 4) if int(r["mqls"]) > 0 else None,
                "avg_icp_score": float(r["avg_icp_score"]) if r["avg_icp_score"] is not None else None,
            }
            for r in monthly_rows
        ]

        return {
            "department_id": self.department_id,
            "campaigns": curr_rows,
            "baseline_campaigns": base_rows,
            "channels": sorted(channels, key=lambda x: x["spend_bhd"], reverse=True),
            "monthly_trend": monthly_trend,
            "accounting_notes": {
                "currency": "BHD",
                "roas_label": "Booked New ARR / Spend (non-recognized ROAS)",
                "gross_margin_assumption": reg.gross_margin_assumption,
            },
        }
