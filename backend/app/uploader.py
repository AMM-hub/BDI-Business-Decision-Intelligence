"""Self-service CSV upload templates, schema validation, and transactional PostgreSQL ingestion."""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Any

import psycopg
from fastapi import HTTPException

from backend.app.analytics.db import fetch_all, fetch_one
from backend.app.governance import log_audit_event, require_role_permission
from data_gen.generator import TABLE_ORDER

UPLOADABLE_TABLES: dict[str, dict[str, Any]] = {
    "finance_invoices": {
        "required_cols": [
            "invoice_id", "account_id", "subscription_id", "region", "segment",
            "issued_date", "due_date", "paid_date", "list_amount_bhd", "discount_pct",
            "net_billed_bhd", "recognized_revenue_bhd", "cogs_bhd", "gross_margin_pct",
            "days_to_pay", "days_overdue", "ar_status",
        ],
        "numeric_cols": ["list_amount_bhd", "discount_pct", "net_billed_bhd", "recognized_revenue_bhd", "cogs_bhd", "gross_margin_pct", "days_overdue"],
        "description": "Monthly B2B invoices with discounting, recognized revenue, COGS, gross margin %, and AR aging.",
    },
    "service_deliveries": {
        "required_cols": [
            "delivery_id", "subscription_id", "account_id", "region", "segment",
            "delivery_type", "ordered_date", "promised_date", "delivered_date",
            "fulfillment_days", "sla_target_days", "on_time", "status", "delay_reason",
        ],
        "numeric_cols": ["fulfillment_days", "sla_target_days"],
        "description": "Hardware, deployment, integration, and activation delivery records with SLA compliance.",
    },
    "team_capacity_monthly": {
        "required_cols": [
            "capacity_id", "month_date", "department_id", "team_name", "region",
            "planned_headcount", "active_headcount", "open_vacancies", "vacancy_rate",
            "avg_ramp_months", "monthly_workload_units", "monthly_capacity_units",
            "workload_to_capacity_ratio", "team_attrition_events",
        ],
        "numeric_cols": ["planned_headcount", "active_headcount", "open_vacancies", "vacancy_rate", "avg_ramp_months", "monthly_workload_units", "monthly_capacity_units", "workload_to_capacity_ratio", "team_attrition_events"],
        "description": "Strictly aggregate desk/team headcount, vacancies, ramp time, and utilization (no individual employee rows).",
    },
    "support_tickets": {
        "required_cols": [
            "ticket_id", "subscription_id", "account_id", "category", "priority",
            "created_at", "first_response_hours", "resolution_hours", "sla_target_hours",
            "sla_breached", "csat_score",
        ],
        "numeric_cols": ["first_response_hours", "resolution_hours", "sla_target_hours"],
        "description": "Support & onboarding ticket log with SLA breach flag and CSAT score.",
    },
    "campaigns": {
        "required_cols": [
            "campaign_id", "name", "channel", "target_region", "target_segment",
            "planned_monthly_budget_bhd", "start_date", "end_date",
        ],
        "numeric_cols": ["planned_monthly_budget_bhd"],
        "description": "Marketing campaign catalog and planned BHD budgets.",
    },
    "leads": {
        "required_cols": [
            "lead_id", "campaign_id", "account_id", "region", "segment", "icp_score",
            "assigned_rep_id", "assigned_team", "created_at", "first_response_at", "current_stage",
        ],
        "numeric_cols": ["icp_score"],
        "description": "Marketing & inbound leads with ICP fit score and response timestamp.",
    },
    "opportunities": {
        "required_cols": [
            "opportunity_id", "lead_id", "account_id", "campaign_id", "owner_rep_id",
            "owner_team", "region", "segment", "acv_bhd", "created_at", "closed_at",
            "outcome", "loss_reason", "competitor_id",
        ],
        "numeric_cols": ["acv_bhd"],
        "description": "CRM sales opportunities with outcome, loss_reason, and competitor mention.",
    },
    "subscriptions": {
        "required_cols": [
            "subscription_id", "account_id", "opportunity_id", "campaign_id",
            "region", "segment", "mrr_bhd", "started_at", "churned_at",
            "churn_reason", "onboarding_completed_at",
        ],
        "numeric_cols": ["mrr_bhd"],
        "description": "Recurring subscriptions linked to upstream opportunities and onboarding completion.",
    },
    "mrr_ledger": {
        "required_cols": [
            "ledger_id", "ledger_month", "subscription_id", "account_id",
            "movement_type", "amount_bhd",
        ],
        "numeric_cols": ["amount_bhd"],
        "description": "Monthly MRR movement ledger (opening_seed, new_business, recurring, churn).",
    },
    "product_releases": {
        "required_cols": [
            "release_id", "release_date", "module_name", "region", "defect_rate_pct",
            "active_seat_utilization_pct", "feature_adoption_pct", "bug_mttr_hours",
            "release_severity", "defect_cause",
        ],
        "numeric_cols": ["defect_rate_pct", "active_seat_utilization_pct", "feature_adoption_pct", "bug_mttr_hours"],
        "description": "Weekly software releases per module & region with defect rate, seat utilization, adoption, and bug MTTR.",
    },
    "it_incidents": {
        "required_cols": [
            "incident_id", "occurred_at", "service_name", "region", "downtime_minutes",
            "p95_latency_ms", "sla_credit_bhd", "incident_type", "severity", "sla_breached",
        ],
        "numeric_cols": ["downtime_minutes", "p95_latency_ms", "sla_credit_bhd"],
        "description": "Infrastructure latency, downtime, SLA breach flags, and contractual SLA credits in BHD.",
    },
    "procurement_orders": {
        "required_cols": [
            "po_id", "ordered_date", "supplier_id", "supplier_name", "region",
            "item_category", "promised_lead_days", "actual_lead_days", "on_time",
            "unit_cost_bhd", "baseline_unit_cost_bhd", "order_qty", "delay_cause",
        ],
        "numeric_cols": ["promised_lead_days", "actual_lead_days", "unit_cost_bhd", "baseline_unit_cost_bhd", "order_qty"],
        "description": "Hardware supplier purchase orders with promised vs. actual lead days, unit cost variance, and delay causes.",
    },
    "legal_contracts": {
        "required_cols": [
            "contract_id", "opportunity_id", "account_id", "region", "segment",
            "submitted_date", "approved_date", "redline_cycle_days", "sla_target_days",
            "sla_breached", "compliance_exception", "blocker_type", "contract_value_bhd",
        ],
        "numeric_cols": ["redline_cycle_days", "sla_target_days", "contract_value_bhd"],
        "description": "Opportunity-linked contract redline turnaround cycles, SLA breaches, compliance exceptions, and clause blockers.",
    },
}

RESERVED_SCENARIOS = {"BASELINE", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"}
WORKSPACE_RE = re.compile(r"^[A-Z0-9_-]{3,24}$")


def list_uploadable_tables() -> list[dict[str, Any]]:
    return [
        {
            "table": tbl,
            "required_columns": meta["required_cols"],
            "description": meta["description"],
        }
        for tbl, meta in UPLOADABLE_TABLES.items()
    ]


def get_csv_template(conn: psycopg.Connection, table: str) -> str:
    """Build a valid CSV template populated with 3 realistic BASELINE sample rows."""
    if table not in UPLOADABLE_TABLES:
        raise HTTPException(status_code=400, detail=f"Table '{table}' is not uploadable.")
    cols = UPLOADABLE_TABLES[table]["required_cols"]
    col_sql = ", ".join(cols)
    rows = fetch_all(conn, f"SELECT {col_sql} FROM {table} WHERE scenario_id = 'BASELINE' LIMIT 3")

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols)
    writer.writeheader()
    for r in rows:
        out = {}
        for c in cols:
            v = r.get(c)
            if v is None:
                out[c] = ""
            elif hasattr(v, "isoformat"):
                out[c] = v.isoformat()
            elif isinstance(v, bool):
                out[c] = "true" if v else "false"
            else:
                out[c] = str(v)
        writer.writerow(out)
    return buf.getvalue()


def _parse_csv(csv_text: str) -> tuple[list[str], list[dict[str, str]]]:
    if not csv_text or not csv_text.strip():
        raise HTTPException(status_code=400, detail="CSV content is empty.")
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    headers = [h.strip() for h in (reader.fieldnames or []) if h]
    rows: list[dict[str, str]] = []
    for raw in reader:
        rows.append({k.strip(): (v.strip() if v is not None else "") for k, v in raw.items() if k})
    return headers, rows


def validate_csv_upload(
    conn: psycopg.Connection,
    table: str,
    csv_text: str,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    if table not in UPLOADABLE_TABLES:
        raise HTTPException(status_code=400, detail=f"Table '{table}' is not supported for CSV upload.")
    meta = UPLOADABLE_TABLES[table]
    headers, rows = _parse_csv(csv_text)
    errors: list[str] = []
    warnings: list[str] = []

    req_cols = meta["required_cols"]
    missing = [c for c in req_cols if c not in headers]
    if missing:
        errors.append(f"Missing required column(s): {', '.join(missing)}")
    if not rows:
        errors.append("CSV must contain at least 1 data row.")

    if not errors:
        num_cols = meta["numeric_cols"]
        for idx, row in enumerate(rows[:500], start=2):
            for nc in num_cols:
                raw = row.get(nc, "")
                if raw == "":
                    errors.append(f"Row {idx}: numeric column '{nc}' is blank.")
                else:
                    try:
                        float(raw)
                    except ValueError:
                        errors.append(f"Row {idx}: column '{nc}' value '{raw}' is not a valid number.")
            if len(errors) >= 15:
                warnings.append("Validation error list truncated at 15 errors.")
                break

        ref_scenario = workspace_id if (workspace_id and fetch_one(conn, "SELECT 1 FROM scenarios WHERE scenario_id = %s", (workspace_id,))) else "BASELINE"
        if table in ("finance_invoices", "service_deliveries", "support_tickets", "mrr_ledger"):
            acct_ids = {r.get("account_id", "") for r in rows if r.get("account_id")}
            if acct_ids:
                found = {
                    r["account_id"]
                    for r in fetch_all(
                        conn,
                        "SELECT account_id FROM accounts WHERE scenario_id = %s AND account_id = ANY(%s)",
                        (ref_scenario, list(acct_ids)[:500]),
                    )
                }
                bad = sorted(acct_ids - found)[:5]
                if bad:
                    warnings.append(f"Reference account_id(s) not found in '{ref_scenario}' spine: {', '.join(bad)}")

    return {
        "valid": len(errors) == 0,
        "table": table,
        "row_count": len(rows),
        "columns_detected": headers,
        "errors": errors,
        "warnings": warnings,
        "preview_rows": rows[:5],
    }


def _clone_baseline_spine(
    conn: psycopg.Connection,
    workspace_id: str,
    workspace_name: str,
    analysis_start: date | None,
    analysis_end: date | None,
) -> None:
    """Clone BASELINE scenario into a new isolated LIVE_* workspace using fast server-side SQL."""
    base_sc = fetch_one(conn, "SELECT * FROM scenarios WHERE scenario_id = 'BASELINE'")
    if not base_sc:
        raise HTTPException(status_code=500, detail="BASELINE scenario missing in PostgreSQL.")

    a_start = analysis_start or base_sc["analysis_start"]
    a_end = analysis_end or base_sc["analysis_end"]

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO scenarios (
                scenario_id, name, description, industry_pack, currency,
                window_start, window_end, analysis_start, analysis_end,
                baseline_start, baseline_end, default_entry_mode, trigger_question, seed
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                workspace_id,
                workspace_name,
                f"Manager-uploaded CSV workspace cloned from BASELINE spine ({workspace_id}).",
                base_sc["industry_pack"],
                base_sc["currency"],
                base_sc["window_start"],
                base_sc["window_end"],
                a_start,
                a_end,
                base_sc["baseline_start"],
                base_sc["baseline_end"],
                "outcome_first",
                f"What changed in uploaded workspace {workspace_id} compared against baseline?",
                base_sc["seed"],
            ),
        )
        for tbl in TABLE_ORDER:
            if tbl == "scenarios":
                continue
            cols = [
                r["column_name"]
                for r in fetch_all(
                    conn,
                    """
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                    ORDER BY ordinal_position
                    """,
                    (tbl,),
                )
            ]
            select_cols = ["%s AS scenario_id" if c == "scenario_id" else c for c in cols]
            cur.execute(
                f"INSERT INTO {tbl} ({', '.join(cols)}) SELECT {', '.join(select_cols)} FROM {tbl} WHERE scenario_id = 'BASELINE'",
                (workspace_id,),
            )
    # Refresh planner stats so investigations over freshly cloned workspaces stay sub-second.
    with conn.cursor() as cur:
        for tbl in (
            "leads", "lead_stage_events", "opportunities", "opportunity_stage_events",
            "subscriptions", "support_tickets", "finance_invoices", "service_deliveries",
            "mrr_ledger", "product_releases", "it_incidents", "procurement_orders", "legal_contracts",
        ):
            cur.execute(f"ANALYZE {tbl}")


def ingest_csv_upload(
    conn: psycopg.Connection,
    table: str,
    csv_text: str,
    workspace_id: str,
    workspace_name: str,
    *,
    analysis_start: date | None = None,
    analysis_end: date | None = None,
    actor_role: str = "CEO",
) -> dict[str, Any]:
    norm_role = require_role_permission(actor_role, "upload_csv")
    ws_id = workspace_id.strip().upper()
    if ws_id in RESERVED_SCENARIOS:
        raise HTTPException(
            status_code=400,
            detail=f"Workspace ID '{ws_id}' is reserved. Use a custom ID such as LIVE_Q2_OPS.",
        )
    if not WORKSPACE_RE.match(ws_id):
        raise HTTPException(
            status_code=400,
            detail="Workspace ID must be 3-24 characters matching A-Z, 0-9, underscore, or hyphen.",
        )

    validation = validate_csv_upload(conn, table, csv_text, workspace_id=ws_id)
    if not validation["valid"]:
        raise HTTPException(status_code=400, detail=f"CSV validation failed: {'; '.join(validation['errors'])}")

    headers, rows = _parse_csv(csv_text)
    req_cols = UPLOADABLE_TABLES[table]["required_cols"]

    buf = io.StringIO()
    copy_cols = ["scenario_id"] + req_cols
    writer = csv.DictWriter(buf, fieldnames=copy_cols)
    writer.writeheader()
    for r in rows:
        out = {"scenario_id": ws_id}
        for c in req_cols:
            out[c] = r.get(c, "")
        writer.writerow(out)
    buf.seek(0)

    try:
        with conn.transaction():
            exists = fetch_one(conn, "SELECT 1 FROM scenarios WHERE scenario_id = %s", (ws_id,))
            if not exists:
                _clone_baseline_spine(conn, ws_id, workspace_name.strip() or ws_id, analysis_start, analysis_end)
            with conn.cursor() as cur:
                # Upsert/replace uploaded rows by deleting colliding PKs or replacing the full target table.
                cur.execute(f"DELETE FROM {table} WHERE scenario_id = %s", (ws_id,))
                copy_sql = f"COPY {table} ({', '.join(copy_cols)}) FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')"
                with cur.copy(copy_sql) as copy:
                    copy.write(buf.getvalue())
                cur.execute(f"SELECT COUNT(*) AS cnt FROM {table} WHERE scenario_id = %s", (ws_id,))
                row = cur.fetchone()
                loaded = int(row["cnt"] if isinstance(row, dict) else row[0])
    except psycopg.Error as exc:
        raise HTTPException(status_code=400, detail=f"PostgreSQL ingestion rejected CSV payload: {exc}") from exc

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="csv_ingest",
        scenario_id=ws_id,
        resource_ref=table,
        details={"rows_loaded": loaded, "workspace_name": workspace_name},
    )
    return {
        "scenario_id": ws_id,
        "workspace_name": workspace_name.strip() or ws_id,
        "table": table,
        "rows_loaded": loaded,
        "ready_for_investigation": True,
    }
