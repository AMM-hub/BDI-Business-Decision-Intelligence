"""Time-lagged entity-spine cohort tracer across campaign -> lead -> opp -> sub -> ticket -> mrr_ledger."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

import psycopg
from pydantic import BaseModel, Field

from backend.app.analytics.db import fetch_all


class CohortTraceEntry(BaseModel):
    cohort_month: str
    entity_scope: str
    leads_count: int = 0
    avg_icp_score: float | None = None
    mql_count: int = 0
    sql_count: int = 0
    mql_to_sql_rate: float | None = None
    pipeline_acv_bhd: float = 0.0
    won_acv_bhd: float = 0.0
    subscriptions_started: int = 0
    early_90d_churned: int = 0
    early_90d_churn_rate: float | None = None
    onboarding_sla_breach_rate: float | None = None
    attributed_mrr_churn_bhd: float = 0.0
    sample_lead_ids: list[str] = Field(default_factory=list)
    sample_subscription_ids: list[str] = Field(default_factory=list)


class CohortTraceBundle(BaseModel):
    acquisition_cohort_timeline: list[CohortTraceEntry]
    flagged_campaign_cohorts: list[CohortTraceEntry]
    subscription_cohort_timeline: list[CohortTraceEntry]
    lagged_summary: dict[str, Any] = Field(default_factory=dict)


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def trace_cohorts(
    conn: psycopg.Connection,
    scenario_id: str,
    analysis_start: date,
    analysis_end: date,
    flagged_campaign_ids: list[str] | None = None,
) -> CohortTraceBundle:
    """Trace cohorts from T-3 months before analysis_start through analysis_end."""
    trace_start = date(_add_months(analysis_start, -3).year, _add_months(analysis_start, -3).month, 1)
    trace_end = analysis_end

    # Acquisition cohort trace (campaign -> lead -> lead_stage_events -> opportunity -> subscription).
    acq_rows = fetch_all(
        conn,
        """
        WITH lead_ev AS (
            SELECT
                scenario_id,
                lead_id,
                BOOL_OR(stage = 'MQL') AS reached_mql,
                BOOL_OR(stage = 'SQL') AS reached_sql
            FROM lead_stage_events
            WHERE scenario_id = %s
            GROUP BY scenario_id, lead_id
        ),
        lead_agg AS (
            SELECT
                TO_CHAR(DATE_TRUNC('month', l.created_at AT TIME ZONE 'Asia/Bahrain'), 'YYYY-MM') AS cohort_month,
                l.lead_id,
                l.campaign_id,
                l.icp_score,
                COALESCE(le.reached_mql, FALSE) AS reached_mql,
                COALESCE(le.reached_sql, FALSE) AS reached_sql,
                o.acv_bhd AS opp_acv,
                CASE WHEN o.outcome = 'won' THEN o.acv_bhd ELSE 0 END AS won_acv
            FROM leads l
            LEFT JOIN lead_ev le ON le.scenario_id = l.scenario_id AND le.lead_id = l.lead_id
            LEFT JOIN opportunities o ON o.scenario_id = l.scenario_id AND o.lead_id = l.lead_id
            WHERE l.scenario_id = %s
              AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
        )
        SELECT
            cohort_month,
            COUNT(*) AS leads_count,
            ROUND(AVG(icp_score), 2) AS avg_icp_score,
            SUM(CASE WHEN reached_mql THEN 1 ELSE 0 END) AS mql_count,
            SUM(CASE WHEN reached_sql THEN 1 ELSE 0 END) AS sql_count,
            ROUND(COALESCE(SUM(opp_acv), 0), 2) AS pipeline_acv_bhd,
            ROUND(COALESCE(SUM(won_acv), 0), 2) AS won_acv_bhd,
            (ARRAY_AGG(lead_id ORDER BY lead_id))[1:5] AS sample_lead_ids
        FROM lead_agg
        GROUP BY cohort_month
        ORDER BY cohort_month
        """,
        (scenario_id, scenario_id, trace_start, trace_end),
    )

    acq_timeline = [
        CohortTraceEntry(
            cohort_month=r["cohort_month"],
            entity_scope="all_campaigns",
            leads_count=int(r["leads_count"]),
            avg_icp_score=float(r["avg_icp_score"]) if r["avg_icp_score"] is not None else None,
            mql_count=int(r["mql_count"]),
            sql_count=int(r["sql_count"]),
            mql_to_sql_rate=round(int(r["sql_count"]) / int(r["mql_count"]), 4) if int(r["mql_count"]) > 0 else None,
            pipeline_acv_bhd=float(r["pipeline_acv_bhd"]),
            won_acv_bhd=float(r["won_acv_bhd"]),
            sample_lead_ids=list(r["sample_lead_ids"] or []),
        )
        for r in acq_rows
    ]

    flagged_campaign_cohorts: list[CohortTraceEntry] = []
    if flagged_campaign_ids:
        fc_rows = fetch_all(
            conn,
            """
            WITH lead_ev AS (
                SELECT
                    scenario_id,
                    lead_id,
                    BOOL_OR(stage = 'MQL') AS reached_mql,
                    BOOL_OR(stage = 'SQL') AS reached_sql
                FROM lead_stage_events
                WHERE scenario_id = %s
                GROUP BY scenario_id, lead_id
            ),
            lead_agg AS (
                SELECT
                    TO_CHAR(DATE_TRUNC('month', l.created_at AT TIME ZONE 'Asia/Bahrain'), 'YYYY-MM') AS cohort_month,
                    l.campaign_id,
                    l.lead_id,
                    l.icp_score,
                    COALESCE(le.reached_mql, FALSE) AS reached_mql,
                    COALESCE(le.reached_sql, FALSE) AS reached_sql,
                    o.acv_bhd AS opp_acv,
                    CASE WHEN o.outcome = 'won' THEN o.acv_bhd ELSE 0 END AS won_acv
                FROM leads l
                LEFT JOIN lead_ev le ON le.scenario_id = l.scenario_id AND le.lead_id = l.lead_id
                LEFT JOIN opportunities o ON o.scenario_id = l.scenario_id AND o.lead_id = l.lead_id
                WHERE l.scenario_id = %s
                  AND l.campaign_id = ANY(%s)
                  AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            )
            SELECT
                cohort_month,
                campaign_id,
                COUNT(*) AS leads_count,
                ROUND(AVG(icp_score), 2) AS avg_icp_score,
                SUM(CASE WHEN reached_mql THEN 1 ELSE 0 END) AS mql_count,
                SUM(CASE WHEN reached_sql THEN 1 ELSE 0 END) AS sql_count,
                ROUND(COALESCE(SUM(opp_acv), 0), 2) AS pipeline_acv_bhd,
                ROUND(COALESCE(SUM(won_acv), 0), 2) AS won_acv_bhd,
                (ARRAY_AGG(lead_id ORDER BY lead_id))[1:5] AS sample_lead_ids
            FROM lead_agg
            GROUP BY cohort_month, campaign_id
            ORDER BY campaign_id, cohort_month
            """,
            (scenario_id, scenario_id, flagged_campaign_ids, trace_start, trace_end),
        )
        flagged_campaign_cohorts = [
            CohortTraceEntry(
                cohort_month=r["cohort_month"],
                entity_scope=r["campaign_id"],
                leads_count=int(r["leads_count"]),
                avg_icp_score=float(r["avg_icp_score"]) if r["avg_icp_score"] is not None else None,
                mql_count=int(r["mql_count"]),
                sql_count=int(r["sql_count"]),
                mql_to_sql_rate=round(int(r["sql_count"]) / int(r["mql_count"]), 4) if int(r["mql_count"]) > 0 else None,
                pipeline_acv_bhd=float(r["pipeline_acv_bhd"]),
                won_acv_bhd=float(r["won_acv_bhd"]),
                sample_lead_ids=list(r["sample_lead_ids"] or []),
            )
            for r in fc_rows
        ]

    # Subscription onboarding cohort trace (subscription -> onboarding support_tickets -> 90d churn -> mrr loss).
    sub_rows = fetch_all(
        conn,
        """
        WITH onb_tkt AS (
            SELECT
                scenario_id,
                subscription_id,
                COUNT(*) AS onb_tickets,
                SUM(CASE WHEN sla_breached THEN 1 ELSE 0 END) AS breached_tickets
            FROM support_tickets
            WHERE scenario_id = %s AND category = 'onboarding'
            GROUP BY scenario_id, subscription_id
        )
        SELECT
            TO_CHAR(DATE_TRUNC('month', s.started_at), 'YYYY-MM') AS cohort_month,
            COUNT(*) AS subs_started,
            SUM(CASE WHEN s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90 THEN 1 ELSE 0 END) AS early_90d_churned,
            ROUND(COALESCE(SUM(CASE WHEN s.churned_at IS NOT NULL AND (s.churned_at - s.started_at) <= 90 THEN s.mrr_bhd ELSE 0 END), 0), 2) AS churned_mrr_bhd,
            COALESCE(SUM(ot.onb_tickets), 0) AS onb_tickets_total,
            COALESCE(SUM(ot.breached_tickets), 0) AS onb_breached_total,
            (ARRAY_AGG(s.subscription_id ORDER BY s.subscription_id))[1:5] AS sample_sub_ids
        FROM subscriptions s
        LEFT JOIN onb_tkt ot ON ot.scenario_id = s.scenario_id AND ot.subscription_id = s.subscription_id
        WHERE s.scenario_id = %s
          AND s.started_at BETWEEN %s AND %s
        GROUP BY cohort_month
        ORDER BY cohort_month
        """,
        (scenario_id, scenario_id, trace_start, trace_end),
    )

    sub_timeline = [
        CohortTraceEntry(
            cohort_month=r["cohort_month"],
            entity_scope="subscription_cohort",
            subscriptions_started=int(r["subs_started"]),
            early_90d_churned=int(r["early_90d_churned"]),
            early_90d_churn_rate=round(int(r["early_90d_churned"]) / int(r["subs_started"]), 4) if int(r["subs_started"]) > 0 else None,
            onboarding_sla_breach_rate=(
                round(int(r["onb_breached_total"]) / int(r["onb_tickets_total"]), 4)
                if int(r["onb_tickets_total"]) > 0
                else None
            ),
            attributed_mrr_churn_bhd=float(r["churned_mrr_bhd"]),
            sample_subscription_ids=list(r["sample_sub_ids"] or []),
        )
        for r in sub_rows
    ]

    return CohortTraceBundle(
        acquisition_cohort_timeline=acq_timeline,
        flagged_campaign_cohorts=flagged_campaign_cohorts,
        subscription_cohort_timeline=sub_timeline,
        lagged_summary={
            "trace_start": trace_start.isoformat(),
            "trace_end": trace_end.isoformat(),
            "flagged_campaigns_traced": list(flagged_campaign_ids or []),
        },
    )
