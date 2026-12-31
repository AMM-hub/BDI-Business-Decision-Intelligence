"""Closed-loop Action Tracker with automated post-incident SQL impact verification."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

import psycopg
from fastapi import HTTPException

from backend.app.analytics.db import fetch_all, fetch_one
from backend.app.governance import log_audit_event, require_role_permission

HIGHER_IS_BETTER_METRICS: dict[str, bool] = {
    "proposal_to_win_rate": True,
    "median_first_response_hours": False,
    "mql_to_sql_rate": True,
    "avg_icp_score": True,
    "onboarding_sla_breach_rate": False,
    "early_90d_churn_rate": False,
    "overall_win_rate": True,
    "avg_discount_pct": False,
    "gross_margin_pct": True,
    "dso_days": False,
    "on_time_delivery_rate": True,
    "median_fulfillment_days": False,
    "vacancy_rate": False,
    "workload_to_capacity_ratio": False,
    "mrr_new_business": True,
}


def _serialize_action(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for k in ("due_date", "verified_at", "created_at", "updated_at"):
        if out.get(k) is not None and hasattr(out[k], "isoformat"):
            out[k] = out[k].isoformat()
    for k in (
        "baseline_metric_value",
        "target_metric_value",
        "estimated_impact_bhd",
        "verified_metric_value",
        "verified_delta",
    ):
        if out.get(k) is not None:
            out[k] = float(out[k])
    return out


def list_actions(
    conn: psycopg.Connection,
    *,
    scenario_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if scenario_id:
        clauses.append("scenario_id = %s")
        params.append(scenario_id)
    if status:
        clauses.append("status = %s")
        params.append(status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = fetch_all(
        conn,
        f"SELECT * FROM action_items {where_sql} ORDER BY updated_at DESC, action_id DESC",
        tuple(params),
    )
    return [_serialize_action(r) for r in rows]


def create_action(
    conn: psycopg.Connection,
    payload: dict[str, Any],
    *,
    actor_role: str,
) -> dict[str, Any]:
    owner_dept = str(payload.get("owner_dept") or "sales").strip()
    norm_role = require_role_permission(actor_role, "manage_action", owner_dept=owner_dept)

    action_id = f"ACT-{uuid.uuid4().hex[:6].upper()}"
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO action_items (
                action_id, scenario_id, claim_id, title, description, owner_dept, owner_role,
                target_entity, priority, status, due_date, target_metric_id,
                baseline_metric_value, target_metric_value, estimated_impact_bhd, created_by_role
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                action_id,
                str(payload["scenario_id"]),
                payload.get("claim_id"),
                str(payload["title"]),
                str(payload.get("description") or payload["title"]),
                owner_dept,
                str(payload.get("owner_role") or norm_role),
                str(payload.get("target_entity") or "Company"),
                str(payload.get("priority") or "high"),
                str(payload.get("status") or "open"),
                payload.get("due_date"),
                payload.get("target_metric_id"),
                payload.get("baseline_metric_value"),
                payload.get("target_metric_value"),
                payload.get("estimated_impact_bhd"),
                norm_role,
            ),
        )
    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="create_action",
        scenario_id=str(payload["scenario_id"]),
        resource_ref=action_id,
        details={"title": payload["title"], "owner_dept": owner_dept, "target_metric_id": payload.get("target_metric_id")},
    )
    row = fetch_one(conn, "SELECT * FROM action_items WHERE action_id = %s", (action_id,))
    return _serialize_action(row or {})


def update_action(
    conn: psycopg.Connection,
    action_id: str,
    payload: dict[str, Any],
    *,
    actor_role: str,
) -> dict[str, Any]:
    existing = fetch_one(conn, "SELECT * FROM action_items WHERE action_id = %s", (action_id,))
    if not existing:
        raise HTTPException(status_code=404, detail=f"Action item '{action_id}' not found.")
    norm_role = require_role_permission(actor_role, "manage_action", owner_dept=existing["owner_dept"])

    allowed_fields = ("title", "description", "priority", "status", "due_date", "owner_role", "target_metric_id", "target_metric_value")
    sets = ["updated_at = NOW()"]
    params: list[Any] = []
    changes: dict[str, Any] = {}
    for field in allowed_fields:
        if field in payload and payload[field] is not None:
            sets.append(f"{field} = %s")
            params.append(payload[field])
            changes[field] = payload[field]
    params.append(action_id)
    with conn.cursor() as cur:
        cur.execute(f"UPDATE action_items SET {', '.join(sets)} WHERE action_id = %s", tuple(params))

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="update_action",
        scenario_id=existing["scenario_id"],
        resource_ref=action_id,
        details=changes,
    )
    row = fetch_one(conn, "SELECT * FROM action_items WHERE action_id = %s", (action_id,))
    return _serialize_action(row or {})


def _parse_regions(target_entity: str) -> list[str]:
    found = re.findall(r"\b(BH|SA|AE)\b", target_entity or "")
    return list(dict.fromkeys(found))


def _parse_segment(target_entity: str) -> str | None:
    text = target_entity or ""
    for seg in ("Mid-Market", "Enterprise", "SMB"):
        if seg.lower() in text.lower():
            return seg
    return None


def _parse_teams(target_entity: str) -> list[str]:
    found = re.findall(r"\b(?:Team|Support)-[A-Za-z0-9_-]+\b", target_entity or "")
    return list(dict.fromkeys(found))


def _measure_post_window_metric(
    conn: psycopg.Connection,
    scenario_id: str,
    metric_id: str,
    start: date,
    end: date,
    target_entity: str,
) -> tuple[float | None, str]:
    """Query PostgreSQL strictly over [start, end] for post-incident recovery verification."""
    reps = list(dict.fromkeys(re.findall(r"\bREP-\d+\b", target_entity or "")))
    campaigns = list(dict.fromkeys(re.findall(r"\bCAM-\d+\b", target_entity or "")))
    regions = _parse_regions(target_entity)
    segment = _parse_segment(target_entity)
    teams = _parse_teams(target_entity)

    if metric_id == "median_first_response_hours":
        r = fetch_one(
            conn,
            """
            SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (
                ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
            ) AS val
            FROM leads
            WHERE scenario_id = %s
              AND first_response_at IS NOT NULL
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
              AND (%s = FALSE OR assigned_rep_id = ANY(%s) OR assigned_team = ANY(%s))
            """,
            (scenario_id, start, end, bool(reps or teams), reps, teams),
        )
        return (round(float(r["val"]), 3), "leads") if r and r["val"] is not None else (None, "leads")

    if metric_id == "proposal_to_win_rate":
        r = fetch_one(
            conn,
            """
            WITH ev AS (
                SELECT opportunity_id,
                       BOOL_OR(stage = 'Proposal') AS hit_prop,
                       BOOL_OR(stage = 'Closed Won') AS hit_won
                FROM opportunity_stage_events
                WHERE scenario_id = %s
                  AND (entered_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                GROUP BY opportunity_id
            )
            SELECT (COUNT(*) FILTER (WHERE hit_won)::numeric / NULLIF(COUNT(*) FILTER (WHERE hit_prop), 0)) AS val
            FROM ev
            """,
            (scenario_id, start, end),
        )
        return (round(float(r["val"]), 4), "opportunity_stage_events") if r and r["val"] is not None else (None, "opportunity_stage_events")

    if metric_id == "overall_win_rate":
        r = fetch_one(
            conn,
            """
            SELECT (COUNT(*) FILTER (WHERE outcome = 'won')::numeric / NULLIF(COUNT(*) FILTER (WHERE outcome IN ('won','lost')), 0)) AS val
            FROM opportunities
            WHERE scenario_id = %s
              AND closed_at IS NOT NULL
              AND (closed_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
              AND (%s::text IS NULL OR segment = %s)
            """,
            (scenario_id, start, end, bool(regions), regions, segment, segment),
        )
        return (round(float(r["val"]), 4), "opportunities") if r and r["val"] is not None else (None, "opportunities")

    if metric_id == "mql_to_sql_rate":
        if campaigns:
            r = fetch_one(
                conn,
                """
                WITH ev AS (
                    SELECT l.lead_id,
                           BOOL_OR(e.stage = 'MQL') AS hit_mql,
                           BOOL_OR(e.stage = 'SQL') AS hit_sql
                    FROM leads l
                    JOIN lead_stage_events e ON e.scenario_id = l.scenario_id AND e.lead_id = l.lead_id
                    WHERE l.scenario_id = %s AND l.campaign_id = ANY(%s)
                      AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                    GROUP BY l.lead_id
                )
                SELECT (COUNT(*) FILTER (WHERE hit_sql)::numeric / NULLIF(COUNT(*) FILTER (WHERE hit_mql), 0)) AS val
                FROM ev
                """,
                (scenario_id, campaigns, start, end),
            )
        else:
            r = fetch_one(
                conn,
                """
                WITH ev AS (
                    SELECT l.lead_id,
                           BOOL_OR(e.stage = 'MQL') AS hit_mql,
                           BOOL_OR(e.stage = 'SQL') AS hit_sql
                    FROM leads l
                    JOIN lead_stage_events e ON e.scenario_id = l.scenario_id AND e.lead_id = l.lead_id
                    WHERE l.scenario_id = %s
                      AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                    GROUP BY l.lead_id
                )
                SELECT (COUNT(*) FILTER (WHERE hit_sql)::numeric / NULLIF(COUNT(*) FILTER (WHERE hit_mql), 0)) AS val
                FROM ev
                """,
                (scenario_id, start, end),
            )
        return (round(float(r["val"]), 4), "lead_stage_events") if r and r["val"] is not None else (None, "lead_stage_events")

    if metric_id == "avg_icp_score":
        r = fetch_one(
            conn,
            """
            SELECT AVG(icp_score) AS val
            FROM leads
            WHERE scenario_id = %s
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
              AND (%s = FALSE OR campaign_id = ANY(%s))
            """,
            (scenario_id, start, end, bool(campaigns), campaigns),
        )
        return (round(float(r["val"]), 2), "leads") if r and r["val"] is not None else (None, "leads")

    if metric_id == "onboarding_sla_breach_rate":
        r = fetch_one(
            conn,
            """
            SELECT (COUNT(*) FILTER (WHERE sla_breached)::numeric / NULLIF(COUNT(*), 0)) AS val
            FROM support_tickets
            WHERE scenario_id = %s AND category = 'onboarding'
              AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
            """,
            (scenario_id, start, end),
        )
        return (round(float(r["val"]), 4), "support_tickets") if r and r["val"] is not None else (None, "support_tickets")

    if metric_id == "early_90d_churn_rate":
        r = fetch_one(
            conn,
            """
            SELECT (COUNT(*) FILTER (WHERE churned_at IS NOT NULL AND (churned_at - started_at) <= 90)::numeric / NULLIF(COUNT(*), 0)) AS val
            FROM subscriptions
            WHERE scenario_id = %s AND started_at BETWEEN %s AND %s
            """,
            (scenario_id, start, end),
        )
        return (round(float(r["val"]), 4), "subscriptions") if r and r["val"] is not None else (None, "subscriptions")

    if metric_id == "avg_discount_pct":
        r = fetch_one(
            conn,
            """
            SELECT AVG(discount_pct) AS val
            FROM finance_invoices
            WHERE scenario_id = %s AND issued_date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
              AND (%s::text IS NULL OR segment = %s)
            """,
            (scenario_id, start, end, bool(regions), regions, segment, segment),
        )
        return (round(float(r["val"]), 2), "finance_invoices") if r and r["val"] is not None else (None, "finance_invoices")

    if metric_id == "gross_margin_pct":
        r = fetch_one(
            conn,
            """
            SELECT ((SUM(recognized_revenue_bhd) - SUM(cogs_bhd)) / NULLIF(SUM(recognized_revenue_bhd), 0)) * 100.0 AS val
            FROM finance_invoices
            WHERE scenario_id = %s AND issued_date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
              AND (%s::text IS NULL OR segment = %s)
            """,
            (scenario_id, start, end, bool(regions), regions, segment, segment),
        )
        return (round(float(r["val"]), 2), "finance_invoices") if r and r["val"] is not None else (None, "finance_invoices")

    if metric_id == "dso_days":
        r = fetch_one(
            conn,
            """
            SELECT AVG(days_to_pay) AS val
            FROM finance_invoices
            WHERE scenario_id = %s AND days_to_pay IS NOT NULL
              AND issued_date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
              AND (%s::text IS NULL OR segment = %s)
            """,
            (scenario_id, start, end, bool(regions), regions, segment, segment),
        )
        return (round(float(r["val"]), 2), "finance_invoices") if r and r["val"] is not None else (None, "finance_invoices")

    if metric_id == "on_time_delivery_rate":
        r = fetch_one(
            conn,
            """
            SELECT (COUNT(*) FILTER (WHERE on_time)::numeric / NULLIF(COUNT(*), 0)) AS val
            FROM service_deliveries
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
            """,
            (scenario_id, start, end, bool(regions), regions),
        )
        return (round(float(r["val"]), 4), "service_deliveries") if r and r["val"] is not None else (None, "service_deliveries")

    if metric_id == "median_fulfillment_days":
        r = fetch_one(
            conn,
            """
            SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY fulfillment_days) AS val
            FROM service_deliveries
            WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s
              AND (%s = FALSE OR region = ANY(%s))
            """,
            (scenario_id, start, end, bool(regions), regions),
        )
        return (round(float(r["val"]), 2), "service_deliveries") if r and r["val"] is not None else (None, "service_deliveries")

    if metric_id == "vacancy_rate":
        r = fetch_one(
            conn,
            """
            SELECT (SUM(open_vacancies)::numeric / NULLIF(SUM(planned_headcount), 0)) AS val
            FROM team_capacity_monthly
            WHERE scenario_id = %s
              AND month_date BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date
              AND (%s = FALSE OR team_name = ANY(%s))
            """,
            (scenario_id, start, end, bool(teams), teams),
        )
        return (round(float(r["val"]), 4), "team_capacity_monthly") if r and r["val"] is not None else (None, "team_capacity_monthly")

    if metric_id == "workload_to_capacity_ratio":
        r = fetch_one(
            conn,
            """
            SELECT (SUM(monthly_workload_units) / NULLIF(SUM(monthly_capacity_units), 0)) AS val
            FROM team_capacity_monthly
            WHERE scenario_id = %s
              AND month_date BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date
              AND (%s = FALSE OR team_name = ANY(%s))
            """,
            (scenario_id, start, end, bool(teams), teams),
        )
        return (round(float(r["val"]), 3), "team_capacity_monthly") if r and r["val"] is not None else (None, "team_capacity_monthly")

    if metric_id == "mrr_new_business":
        r = fetch_one(
            conn,
            """
            SELECT COALESCE(SUM(amount_bhd), 0) AS val
            FROM mrr_ledger
            WHERE scenario_id = %s AND movement_type = 'new_business'
              AND ledger_month BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date
            """,
            (scenario_id, start, end),
        )
        return (round(float(r["val"]), 2), "mrr_ledger") if r else (None, "mrr_ledger")

    return None, "unknown"


def verify_action_impact(
    conn: psycopg.Connection,
    action_id: str,
    *,
    actor_role: str,
) -> dict[str, Any]:
    """Verify whether the target KPI recovered in PostgreSQL during the post-incident T+60d window."""
    action = fetch_one(conn, "SELECT * FROM action_items WHERE action_id = %s", (action_id,))
    if not action:
        raise HTTPException(status_code=404, detail=f"Action item '{action_id}' not found.")

    norm_role = require_role_permission(actor_role, "verify_action", owner_dept=action["owner_dept"])
    metric_id = action.get("target_metric_id") or ""
    if not metric_id:
        raise HTTPException(status_code=400, detail="Action item has no target_metric_id configured.")

    sc = fetch_one(conn, "SELECT analysis_end, window_end FROM scenarios WHERE scenario_id = %s", (action["scenario_id"],))
    if not sc:
        raise HTTPException(status_code=404, detail=f"Scenario '{action['scenario_id']}' not found.")

    post_start = sc["analysis_end"] + timedelta(days=1)
    post_end = min(sc["window_end"], sc["analysis_end"] + timedelta(days=60))
    measured, source_tbl = _measure_post_window_metric(
        conn, action["scenario_id"], metric_id, post_start, post_end, action["target_entity"]
    )
    if measured is None:
        raise HTTPException(status_code=400, detail=f"No post-window data found for metric '{metric_id}'.")

    baseline_val = float(action["baseline_metric_value"]) if action["baseline_metric_value"] is not None else measured
    target_val = float(action["target_metric_value"]) if action["target_metric_value"] is not None else None
    delta = round(measured - baseline_val, 4)
    higher_good = HIGHER_IS_BETTER_METRICS.get(metric_id, True)

    improved = (measured > baseline_val) if higher_good else (measured < baseline_val)
    hit_target = (
        ((measured >= target_val) if higher_good else (measured <= target_val))
        if target_val is not None
        else improved
    )

    if hit_target:
        ver_status = "recovered"
        new_status = "verified"
    elif improved:
        ver_status = "on_track"
        new_status = action["status"]
    else:
        ver_status = "not_recovered"
        new_status = action["status"]

    note = (
        f"Verified against PostgreSQL `{source_tbl}` over {post_start.isoformat()} → {post_end.isoformat()}: "
        f"{metric_id} moved {baseline_val} → {measured} (delta {delta:+})."
    )
    now_ts = datetime.now(timezone.utc)
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE action_items
            SET verified_metric_value = %s,
                verified_delta = %s,
                verification_status = %s,
                verification_note = %s,
                verified_at = %s,
                status = %s,
                updated_at = NOW()
            WHERE action_id = %s
            """,
            (measured, delta, ver_status, note, now_ts, new_status, action_id),
        )

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="verify_action",
        scenario_id=action["scenario_id"],
        resource_ref=action_id,
        details={"metric_id": metric_id, "measured": measured, "delta": delta, "verification_status": ver_status},
    )
    updated = fetch_one(conn, "SELECT * FROM action_items WHERE action_id = %s", (action_id,))
    return _serialize_action(updated or {})
