"""Role-based access control (RBAC), audit logging, and idempotent executive workflow seeds."""

from __future__ import annotations

import json
from typing import Any

import psycopg
from fastapi import HTTPException

from backend.app.analytics.db import fetch_all, fetch_one

ROLES_CATALOG: dict[str, dict[str, Any]] = {
    "CEO": {
        "role_id": "CEO",
        "label": "Chief Executive Officer",
        "scope_depts": ["*"],
        "can_edit_alert_rules": True,
        "can_edit_budgets": True,
        "can_upload_csv": True,
        "can_manage_all_actions": True,
        "can_verify_actions": True,
    },
    "CFO": {
        "role_id": "CFO",
        "label": "Chief Financial Officer",
        "scope_depts": ["finance", "finance_outcomes", "marketing", "sales", "support", "operations", "procurement", "legal_compliance"],
        "can_edit_alert_rules": True,
        "can_edit_budgets": True,
        "can_upload_csv": True,
        "can_manage_all_actions": True,
        "can_verify_actions": True,
    },
    "VP_SALES": {
        "role_id": "VP_SALES",
        "label": "VP Sales & Revenue",
        "scope_depts": ["sales", "marketing"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
    "VP_MARKETING": {
        "role_id": "VP_MARKETING",
        "label": "VP Marketing & Demand",
        "scope_depts": ["marketing"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
    "VP_OPS_SUPPORT": {
        "role_id": "VP_OPS_SUPPORT",
        "label": "VP Operations & Support",
        "scope_depts": ["operations", "support", "procurement"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
    "CHRO": {
        "role_id": "CHRO",
        "label": "CHRO / People Operations",
        "scope_depts": ["hr_capacity"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
    "CTO": {
        "role_id": "CTO",
        "label": "Chief Technology Officer",
        "scope_depts": ["product", "it_infra"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
    "GENERAL_COUNSEL": {
        "role_id": "GENERAL_COUNSEL",
        "label": "General Counsel & Risk",
        "scope_depts": ["legal_compliance", "procurement"],
        "can_edit_alert_rules": False,
        "can_edit_budgets": False,
        "can_upload_csv": True,
        "can_manage_all_actions": False,
        "can_verify_actions": True,
    },
}


def normalize_role(role: str | None) -> str:
    candidate = (role or "CEO").strip().upper()
    return candidate if candidate in ROLES_CATALOG else "CEO"


def list_roles() -> list[dict[str, Any]]:
    return list(ROLES_CATALOG.values())


def require_role_permission(
    role: str | None,
    action: str,
    owner_dept: str | None = None,
) -> str:
    """Enforce deterministic role-based governance permissions for mutation endpoints."""
    norm = normalize_role(role)
    meta = ROLES_CATALOG[norm]

    if action == "edit_alert_rules":
        if not meta["can_edit_alert_rules"]:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{norm}' cannot modify alert threshold governance rules (requires CEO or CFO).",
            )
    elif action == "edit_budgets":
        if not meta["can_edit_budgets"]:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{norm}' cannot modify Board operating budget targets (requires CEO or CFO).",
            )
    elif action == "manage_action":
        if not meta["can_manage_all_actions"]:
            scope = set(meta["scope_depts"])
            if owner_dept and owner_dept not in scope and owner_dept != "finance_outcomes":
                raise HTTPException(
                    status_code=403,
                    detail=(
                        f"Role '{norm}' can manage actions only for departments {sorted(scope)} "
                        f"(attempted owner_dept='{owner_dept}')."
                    ),
                )
    elif action == "upload_csv":
        if not meta["can_upload_csv"]:
            raise HTTPException(status_code=403, detail=f"Role '{norm}' does not have CSV ingestion privileges.")
    return norm


def log_audit_event(
    conn: psycopg.Connection,
    *,
    actor_role: str,
    action_type: str,
    scenario_id: str | None = None,
    resource_ref: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_log (actor_role, action_type, scenario_id, resource_ref, details_json)
            VALUES (%s, %s, %s, %s, %s::jsonb)
            """,
            (
                normalize_role(actor_role),
                action_type,
                scenario_id,
                resource_ref,
                json.dumps(details or {}, default=str),
            ),
        )


def list_audit_log(conn: psycopg.Connection, limit: int = 80) -> list[dict[str, Any]]:
    rows = fetch_all(
        conn,
        """
        SELECT audit_id, actor_role, action_type, scenario_id, resource_ref, details_json, created_at
        FROM audit_log
        ORDER BY audit_id DESC
        LIMIT %s
        """,
        (max(1, min(limit, 250)),),
    )
    for r in rows:
        if hasattr(r["created_at"], "isoformat"):
            r["created_at"] = r["created_at"].isoformat()
    return rows


def ensure_default_governance_seeds(conn: psycopg.Connection) -> None:
    """Idempotently seed 10 default alert rules (1 per department) and initial action items."""
    default_rules = [
        ("ALR-MKT-01", "Marketing MQL→SQL Floor", "marketing", "mql_to_sql_rate", "lt", 0.35, "slack", "VP_MARKETING"),
        ("ALR-SLS-01", "Sales First-Response SLA Ceiling", "sales", "median_first_response_hours", "gt", 8.0, "teams", "VP_SALES"),
        ("ALR-SUP-01", "Onboarding SLA Breach Ceiling", "support", "onboarding_sla_breach_rate", "gt", 0.30, "teams", "VP_OPS_SUPPORT"),
        ("ALR-FIN-01", "Gross Margin Floor (%)", "finance", "gross_margin_pct", "lt", 74.0, "email", "CFO"),
        ("ALR-OPS-01", "On-Time Delivery SLA Floor", "operations", "on_time_delivery_rate", "lt", 0.80, "teams", "VP_OPS_SUPPORT"),
        ("ALR-HRC-01", "Desk Workload / Capacity Ceiling", "hr_capacity", "workload_to_capacity_ratio", "gt", 1.15, "email", "CHRO"),
        ("ALR-PRD-01", "Release Defect Rate Ceiling (%)", "product", "release_defect_rate_pct", "gt", 10.0, "slack", "CTO"),
        ("ALR-IT-01", "API P95 Latency Ceiling (ms)", "it_infra", "api_p95_latency_ms", "gt", 350.0, "teams", "CTO"),
        ("ALR-PRC-01", "Vendor On-Time PO SLA Floor", "procurement", "vendor_on_time_rate", "lt", 0.78, "teams", "VP_OPS_SUPPORT"),
        ("ALR-LGL-01", "Legal SLA Breach Ceiling", "legal_compliance", "legal_sla_breach_rate", "gt", 0.25, "email", "GENERAL_COUNSEL"),
    ]
    with conn.cursor() as cur:
        for rid, name, dept, mid, op, thr, ch, rec_role in default_rules:
            cur.execute(
                """
                INSERT INTO alert_rules (rule_id, name, department_id, metric_id, operator, threshold_value, channel, recipient_role, enabled, updated_by_role)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE, 'CEO')
                ON CONFLICT (rule_id) DO NOTHING
                """,
                (rid, name, dept, mid, op, thr, ch, rec_role),
            )

    default_actions = [
        (
            "ACT-001", "S1", "CLM-01",
            "Enforce <4h Team-KSA lead routing SLA",
            "Institute automated <4h lead response escalation and weekly proposal-stage reviews for REP-03 and REP-04.",
            "sales", "VP_SALES", "REP-03, REP-04", "high", "implemented", "2026-05-30",
            "median_first_response_hours", 27.5, 4.5, 85000.0,
        ),
        (
            "ACT-002", "S2", "CLM-01",
            "Tighten CAM-02 LinkedIn ICP targeting",
            "Pause low-ICP LinkedIn placements on CAM-02, restore director-level job-title filters, and monitor weekly MQL→SQL recovery.",
            "marketing", "VP_MARKETING", "CAM-02", "high", "in_progress", "2026-03-15",
            "mql_to_sql_rate", 0.18, 0.45, 110000.0,
        ),
        (
            "ACT-003", "S3", "CLM-01",
            "Deploy onboarding SLA surge capacity",
            "Add onboarding implementation specialists, escalate critical/high tickets at 50% SLA threshold, and run proactive save calls.",
            "support", "VP_OPS_SUPPORT", "Onboarding Queue", "high", "implemented", "2026-06-30",
            "onboarding_sla_breach_rate", 0.62, 0.20, 420000.0,
        ),
        (
            "ACT-004", "S7", "CLM-01",
            "Activate CFO >15% discount deal-desk gate",
            "Require CFO approval on AE Mid-Market invoice discounts exceeding 15% and enforce realized gross margin floor.",
            "finance", "CFO", "AE Mid-Market", "high", "implemented", "2026-07-01",
            "gross_margin_pct", 71.5, 77.5, 22000.0,
        ),
        (
            "ACT-005", "S8", "CLM-01",
            "Replenish KSA hardware safety stock",
            "Increase Riyadh warehouse buffer inventory for hardware kits and add surge field-deployment dispatch routing.",
            "operations", "VP_OPS_SUPPORT", "SA Field Fulfillment", "high", "implemented", "2026-06-15",
            "on_time_delivery_rate", 0.45, 0.88, 180000.0,
        ),
        (
            "ACT-006", "S9", "CLM-01",
            "Fast-track Team-KSA & Support-BH backfill hiring",
            "Approve priority backfill requisitions and temporary cross-GCC workload sharing to drop utilization below 1.0x.",
            "hr_capacity", "CHRO", "Team-KSA & Support-BH", "high", "in_progress", "2026-08-15",
            "workload_to_capacity_ratio", 1.38, 0.92, 32500.0,
        ),
        (
            "ACT-007", "S10", "CLM-01",
            "Roll back field_mobile regression & autoscale GCC API gateway",
            "Freeze non-critical field_mobile releases, deploy automated regression QA gates, and autoscale SA/AE API gateway edge nodes.",
            "product", "CTO", "field_mobile & gcc_api_gateway", "high", "in_progress", "2026-08-30",
            "release_defect_rate_pct", 18.8, 4.0, 115000.0,
        ),
        (
            "ACT-008", "S11", "CLM-01",
            "Dual-source Saudi IoT sensor POs & enforce unit price caps",
            "Shift 35% of SUP-RIYADH-IOT hardware volume to backup GCC suppliers and execute unit cost ceiling addenda.",
            "procurement", "VP_OPS_SUPPORT", "SUP-RIYADH-IOT", "high", "implemented", "2026-07-15",
            "vendor_on_time_rate", 0.42, 0.90, 64000.0,
        ),
        (
            "ACT-009", "S12", "CLM-01",
            "Publish UAE Enterprise data-residency & liability fallback clauses",
            "Approve pre-cleared UAE data-residency and liability-cap fallback clauses for Enterprise deal desk to eliminate redline queue delays.",
            "legal_compliance", "GENERAL_COUNSEL", "AE Enterprise Contracts", "high", "in_progress", "2026-08-01",
            "legal_sla_breach_rate", 0.64, 0.12, 95000.0,
        ),
    ]
    act_before = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM action_items")
    with conn.cursor() as cur:
        for row in default_actions:
            cur.execute(
                """
                INSERT INTO action_items (
                    action_id, scenario_id, claim_id, title, description, owner_dept, owner_role,
                    target_entity, priority, status, due_date, target_metric_id,
                    baseline_metric_value, target_metric_value, estimated_impact_bhd, created_by_role
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'CEO')
                ON CONFLICT (action_id) DO NOTHING
                """,
                row,
            )
    act_after = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM action_items")
    if int((act_after or {}).get("cnt", 0)) > int((act_before or {}).get("cnt", 0)):
        log_audit_event(
            conn,
            actor_role="CEO",
            action_type="system_seed",
            scenario_id=None,
            resource_ref="governance_defaults",
            details={"alert_rules_seeded": len(default_rules), "action_items_seeded": len(default_actions)},
        )

    bud_cnt = fetch_one(conn, "SELECT COUNT(*) AS cnt FROM operating_budgets")
    if not bud_cnt or int(bud_cnt["cnt"]) == 0:
        # Derive 24 monthly Board AOP target rows directly from BASELINE operational actuals.
        mrr_rows = fetch_all(
            conn,
            """
            SELECT
                ledger_month,
                COALESCE(SUM(CASE WHEN movement_type = 'opening_seed' THEN amount_bhd ELSE 0 END), 0) AS opening_seed,
                COALESCE(SUM(CASE WHEN movement_type = 'new_business' THEN amount_bhd ELSE 0 END), 0) AS new_business,
                COALESCE(SUM(CASE WHEN movement_type = 'churn' THEN ABS(amount_bhd) ELSE 0 END), 0) AS churn
            FROM mrr_ledger
            WHERE scenario_id = 'BASELINE'
            GROUP BY ledger_month
            ORDER BY ledger_month
            """,
        )
        if mrr_rows:
            spend_rows = fetch_all(
                conn,
                """
                SELECT
                    DATE_TRUNC('month', metric_date)::date AS mo,
                    COALESCE(SUM(spend_bhd), 0) AS spend_bhd
                FROM campaign_daily_metrics
                WHERE scenario_id = 'BASELINE'
                GROUP BY mo
                ORDER BY mo
                """,
            )
            spend_map = {r["mo"]: float(r["spend_bhd"]) for r in spend_rows}

            running_ending = 0.0
            with conn.cursor() as cur:
                for mr in mrr_rows:
                    mo = mr["ledger_month"]
                    opening_seed = float(mr["opening_seed"])
                    tgt_new = round(float(mr["new_business"]) * 1.02, 2)
                    tgt_churn = round(float(mr["churn"]) * 0.98, 2)
                    running_ending = round(running_ending + opening_seed + tgt_new - tgt_churn, 2)
                    tgt_spend = round(spend_map.get(mo, 0.0), 2)
                    cur.execute(
                        """
                        INSERT INTO operating_budgets (
                            budget_month, target_new_business_mrr_bhd, target_churn_mrr_bhd,
                            target_ending_mrr_bhd, target_marketing_spend_bhd,
                            target_gross_margin_pct, target_dso_days,
                            target_on_time_delivery_pct, target_vacancy_rate_pct,
                            updated_by_role
                        )
                        VALUES (%s, %s, %s, %s, %s, 78.00, 28.00, 91.50, 6.00, 'CFO')
                        ON CONFLICT (budget_month) DO NOTHING
                        """,
                        (mo, tgt_new, tgt_churn, running_ending, tgt_spend),
                    )
            log_audit_event(
                conn,
                actor_role="CFO",
                action_type="system_seed",
                scenario_id="BASELINE",
                resource_ref="operating_budgets",
                details={"months_seeded": len(mrr_rows)},
            )
