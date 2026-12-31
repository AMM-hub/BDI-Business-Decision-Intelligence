"""Proactive scheduled alert rules, seasonality-aware scanning, and Teams/Slack/Email payloads."""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any

import psycopg
from fastapi import HTTPException

from backend.app.analytics.db import fetch_all, fetch_one, get_conn
from backend.app.analytics.investigator_bundle import build_evidence_bundle
from backend.app.governance import log_audit_event, require_role_permission


def is_alert_webhooks_enabled() -> bool:
    return os.getenv("ENABLE_ALERT_WEBHOOKS", "false").strip().lower() in ("1", "true", "yes")


def _serialize_rule(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["threshold_value"] = float(out["threshold_value"])
    if hasattr(out.get("updated_at"), "isoformat"):
        out["updated_at"] = out["updated_at"].isoformat()
    return out


def _serialize_event(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["measured_value"] = float(out["measured_value"])
    out["threshold_value"] = float(out["threshold_value"])
    if hasattr(out.get("created_at"), "isoformat"):
        out["created_at"] = out["created_at"].isoformat()
    return out


def list_alert_rules(conn: psycopg.Connection) -> list[dict[str, Any]]:
    rows = fetch_all(conn, "SELECT * FROM alert_rules ORDER BY rule_id")
    return [_serialize_rule(r) for r in rows]


def update_alert_rule(
    conn: psycopg.Connection,
    rule_id: str,
    payload: dict[str, Any],
    *,
    actor_role: str,
) -> dict[str, Any]:
    norm_role = require_role_permission(actor_role, "edit_alert_rules")
    existing = fetch_one(conn, "SELECT * FROM alert_rules WHERE rule_id = %s", (rule_id,))
    if not existing:
        raise HTTPException(status_code=404, detail=f"Alert rule '{rule_id}' not found.")

    sets = ["updated_by_role = %s", "updated_at = NOW()"]
    params: list[Any] = [norm_role]
    changes: dict[str, Any] = {}
    for field in ("threshold_value", "operator", "channel", "recipient_role", "enabled"):
        if field in payload and payload[field] is not None:
            sets.append(f"{field} = %s")
            params.append(payload[field])
            changes[field] = payload[field]
    params.append(rule_id)
    with conn.cursor() as cur:
        cur.execute(f"UPDATE alert_rules SET {', '.join(sets)} WHERE rule_id = %s", tuple(params))

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="update_alert_rule",
        resource_ref=rule_id,
        details=changes,
    )
    updated = fetch_one(conn, "SELECT * FROM alert_rules WHERE rule_id = %s", (rule_id,))
    return _serialize_rule(updated or {})


def list_alert_events(conn: psycopg.Connection, scenario_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    if scenario_id:
        rows = fetch_all(
            conn,
            "SELECT * FROM alert_events WHERE scenario_id = %s ORDER BY created_at DESC LIMIT %s",
            (scenario_id, max(1, min(limit, 200))),
        )
    else:
        rows = fetch_all(
            conn,
            "SELECT * FROM alert_events ORDER BY created_at DESC LIMIT %s",
            (max(1, min(limit, 200)),),
        )
    return [_serialize_event(r) for r in rows]


def acknowledge_alert_event(
    conn: psycopg.Connection,
    event_id: str,
    *,
    actor_role: str,
) -> dict[str, Any]:
    norm_role = require_role_permission(actor_role, "ack_alert")
    existing = fetch_one(conn, "SELECT * FROM alert_events WHERE event_id = %s", (event_id,))
    if not existing:
        raise HTTPException(status_code=404, detail=f"Alert event '{event_id}' not found.")
    with conn.cursor() as cur:
        cur.execute("UPDATE alert_events SET acknowledged = TRUE WHERE event_id = %s", (event_id,))
    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="acknowledge_alert",
        scenario_id=existing["scenario_id"],
        resource_ref=event_id,
    )
    updated = fetch_one(conn, "SELECT * FROM alert_events WHERE event_id = %s", (event_id,))
    return _serialize_event(updated or {})


def _build_channel_payload(channel: str, rule: dict[str, Any], scenario_id: str, measured: float, summary: str) -> dict[str, Any]:
    if channel == "teams":
        return {
            "type": "AdaptiveCard",
            "title": f"BDI Alert — {rule['name']} ({scenario_id})",
            "text": summary,
            "facts": [
                {"name": "Department", "value": rule["department_id"]},
                {"name": "Metric", "value": rule["metric_id"]},
                {"name": "Measured", "value": f"{measured}"},
                {"name": "Threshold", "value": f"{rule['operator']} {rule['threshold_value']}"},
            ],
        }
    if channel == "slack":
        return {
            "blocks": [
                {"type": "header", "text": {"type": "plain_text", "text": f"BDI Alert: {rule['name']} ({scenario_id})"}},
                {"type": "section", "text": {"type": "mrkdwn", "text": summary}},
            ]
        }
    return {
        "to_role": rule["recipient_role"],
        "subject": f"[BDI Alert] {scenario_id}: {rule['name']}",
        "body_preview": summary,
    }


def scan_alerts(
    conn: psycopg.Connection,
    scenario_id: str,
    *,
    actor_role: str = "CEO",
) -> dict[str, Any]:
    """Scan enabled alert rules against a live Evidence Bundle respecting seasonality guards."""
    norm_role = require_role_permission(actor_role, "run_alert_scan")
    rules = list_alert_rules(conn)
    bundle = build_evidence_bundle(scenario_id)

    # Suppress operational alert noise when seasonality / YoY baseline proves zero incident.
    if not bundle.anomaly_detected:
        log_audit_event(
            conn,
            actor_role=norm_role,
            action_type="scan_alerts",
            scenario_id=scenario_id,
            resource_ref="seasonality_guard",
            details={"alerts_triggered": 0, "reason": "No statistically confirmed incident."},
        )
        return {
            "scenario_id": scenario_id,
            "anomaly_detected": False,
            "alerts_triggered": 0,
            "suppressed_by_seasonality_guard": True,
            "events": [],
        }

    triggered: list[dict[str, Any]] = []
    for rule in rules:
        if not rule["enabled"]:
            continue
        dept = rule["department_id"]
        diag = bundle.department_diagnostics.get(dept)
        if not diag or not diag.adverse_anomalies:
            continue

        metric_id = rule["metric_id"]
        candidates = [f for f in diag.adverse_anomalies if f.metric_id == metric_id]
        if not candidates:
            continue

        # Pick worst offending adverse anomaly.
        op = rule["operator"]
        thr = float(rule["threshold_value"])
        worst = max(candidates, key=lambda c: c.stat_test.current_value) if op == "gt" else min(candidates, key=lambda c: c.stat_test.current_value)
        measured = float(worst.stat_test.current_value)
        breached = (measured > thr) if op == "gt" else (measured < thr)
        if not breached:
            continue

        event_id = f"EVT-{uuid.uuid4().hex[:8].upper()}"
        summary = (
            f"{rule['name']} breached in {scenario_id} ({worst.scope_label}): "
            f"{metric_id}={measured} vs threshold {op} {thr} (baseline={worst.stat_test.baseline_value}, z={worst.stat_test.z_score})."
        )
        payload = _build_channel_payload(rule["channel"], rule, scenario_id, measured, summary)
        severity = "critical" if diag.health_status == "critical" else "warning"

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO alert_events (
                    event_id, rule_id, scenario_id, department_id, metric_id,
                    measured_value, threshold_value, severity, channel, summary, payload_json
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    event_id, rule["rule_id"], scenario_id, dept, metric_id,
                    measured, thr, severity, rule["channel"], summary, json.dumps(payload),
                ),
            )
        ev_row = fetch_one(conn, "SELECT * FROM alert_events WHERE event_id = %s", (event_id,))
        if ev_row:
            triggered.append(_serialize_event(ev_row))

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="scan_alerts",
        scenario_id=scenario_id,
        resource_ref="alert_scan",
        details={"alerts_triggered": len(triggered)},
    )
    return {
        "scenario_id": scenario_id,
        "anomaly_detected": True,
        "alerts_triggered": len(triggered),
        "suppressed_by_seasonality_guard": False,
        "events": triggered,
    }


def dispatch_alert_event(
    conn: psycopg.Connection,
    event_id: str,
    *,
    actor_role: str = "CEO",
    webhook_url: str | None = None,
) -> dict[str, Any]:
    """Dispatch a persisted alert event to a Teams/Slack webhook, or return a safe preview when gated off."""
    norm_role = require_role_permission(actor_role, "edit_alert_rules")
    ev = fetch_one(conn, "SELECT * FROM alert_events WHERE event_id = %s", (event_id,))
    if not ev:
        raise HTTPException(status_code=404, detail=f"Alert event '{event_id}' not found.")

    channel = str(ev["channel"])
    payload = ev["payload_json"] if isinstance(ev["payload_json"], dict) else {}
    if not is_alert_webhooks_enabled():
        return {
            "event_id": event_id,
            "channel": channel,
            "dispatched": False,
            "mode": "preview_only",
            "reason": "Outbound webhook delivery is gated off (ENABLE_ALERT_WEBHOOKS=false). Returning verified payload preview.",
            "payload": payload,
        }

    env_url = os.getenv("TEAMS_WEBHOOK_URL") if channel == "teams" else (os.getenv("SLACK_WEBHOOK_URL") if channel == "slack" else "")
    target_url = (webhook_url or env_url or "").strip()
    if not target_url:
        raise HTTPException(
            status_code=400,
            detail=f"No webhook URL configured for channel '{channel}'. Provide webhook_url or set the corresponding env variable.",
        )
    if not (
        target_url.startswith("https://")
        or target_url.startswith("http://127.0.0.1")
        or target_url.startswith("http://localhost")
    ):
        raise HTTPException(status_code=400, detail="Webhook URL must use https:// (or localhost for testing).")

    req = urllib.request.Request(
        target_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            status_code = int(getattr(resp, "status", 200))
    except urllib.error.URLError as exc:
        raise HTTPException(status_code=502, detail=f"Webhook delivery failed: {exc}") from exc

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="dispatch_alert_webhook",
        scenario_id=ev["scenario_id"],
        resource_ref=event_id,
        details={"channel": channel, "http_status": status_code},
    )
    return {
        "event_id": event_id,
        "channel": channel,
        "dispatched": True,
        "mode": "live_webhook",
        "http_status": status_code,
        "payload": payload,
    }


def run_executive_digest(
    conn: psycopg.Connection,
    *,
    scenario_ids: list[str] | None = None,
    actor_role: str = "CEO",
    dispatch_webhooks: bool = False,
) -> dict[str, Any]:
    """Run seasonality-guarded alert scans across S1-S12 (or specified scenarios) and emit an executive digest."""
    norm_role = require_role_permission(actor_role, "edit_alert_rules")
    if scenario_ids:
        targets = list(dict.fromkeys(str(s).strip() for s in scenario_ids if str(s).strip()))
    else:
        rows = fetch_all(
            conn,
            """
            SELECT scenario_id
            FROM scenarios
            WHERE scenario_id ~ '^S[0-9]+$'
            ORDER BY SUBSTRING(scenario_id FROM 2)::int
            """,
        )
        targets = [r["scenario_id"] for r in rows]

    per_scenario: list[dict[str, Any]] = []
    incidents_detected = 0
    suppressed_count = 0
    total_triggered = 0
    dispatches: list[dict[str, Any]] = []

    for sid in targets:
        sc = fetch_one(conn, "SELECT scenario_id FROM scenarios WHERE scenario_id = %s", (sid,))
        if not sc:
            raise HTTPException(status_code=404, detail=f"Scenario '{sid}' not found.")
        scan_res = scan_alerts(conn, sid, actor_role=norm_role)
        if scan_res["anomaly_detected"]:
            incidents_detected += 1
        if scan_res["suppressed_by_seasonality_guard"]:
            suppressed_count += 1
        total_triggered += int(scan_res["alerts_triggered"])
        ev_ids = [e["event_id"] for e in scan_res["events"]]
        per_scenario.append(
            {
                "scenario_id": sid,
                "anomaly_detected": scan_res["anomaly_detected"],
                "suppressed_by_seasonality_guard": scan_res["suppressed_by_seasonality_guard"],
                "alerts_triggered": scan_res["alerts_triggered"],
                "event_ids": ev_ids,
            }
        )
        if dispatch_webhooks:
            for eid in ev_ids:
                dispatches.append(dispatch_alert_event(conn, eid, actor_role=norm_role))

    generated_at = datetime.now(timezone.utc).isoformat()
    md_lines = [
        f"# BDI Executive Anomaly Digest — {generated_at[:10]}",
        "",
        f"- **Scenarios Scanned:** {len(targets)}",
        f"- **Confirmed Incidents:** {incidents_detected}",
        f"- **Suppressed by Seasonality Guard:** {suppressed_count}",
        f"- **Total Alerts Triggered:** {total_triggered}",
        f"- **Webhook Delivery Mode:** {'live_webhook' if is_alert_webhooks_enabled() else 'preview_only'}",
        "",
        "| Scenario | Anomaly | Seasonality Guard | Alerts Triggered |",
        "| --- | --- | --- | ---: |",
    ]
    for row in per_scenario:
        md_lines.append(
            f"| `{row['scenario_id']}` | {'YES' if row['anomaly_detected'] else 'NO'} | "
            f"{'SUPPRESSED' if row['suppressed_by_seasonality_guard'] else '—'} | {row['alerts_triggered']} |"
        )

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="run_executive_digest",
        scenario_id=None,
        resource_ref="executive_digest",
        details={
            "scenarios_scanned": len(targets),
            "incidents_detected": incidents_detected,
            "seasonality_suppressed": suppressed_count,
            "total_alerts_triggered": total_triggered,
        },
    )
    return {
        "generated_at": generated_at,
        "scenarios_scanned": len(targets),
        "incidents_detected": incidents_detected,
        "seasonality_suppressed": suppressed_count,
        "total_alerts_triggered": total_triggered,
        "webhooks_enabled": is_alert_webhooks_enabled(),
        "webhook_dispatches": dispatches,
        "per_scenario": per_scenario,
        "markdown_digest": "\n".join(md_lines),
    }


def _main() -> None:
    parser = argparse.ArgumentParser(description="BDI scheduled alert digest runner.")
    parser.add_argument("--digest", action="store_true", help="Run executive digest across scenarios.")
    parser.add_argument("--scenarios", nargs="*", default=None, help="Optional subset of scenario IDs.")
    parser.add_argument("--dispatch", action="store_true", help="Dispatch webhooks when ENABLE_ALERT_WEBHOOKS=true.")
    parser.add_argument("--role", default="CEO", help="Governance actor role (default: CEO).")
    args = parser.parse_args()
    if not args.digest:
        parser.print_help()
        return
    with get_conn() as conn:
        result = run_executive_digest(
            conn,
            scenario_ids=args.scenarios or None,
            actor_role=args.role,
            dispatch_webhooks=args.dispatch,
        )
        conn.commit()
    print(result["markdown_digest"])


if __name__ == "__main__":
    _main()
