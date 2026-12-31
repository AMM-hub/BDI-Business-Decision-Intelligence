"""Metadata-driven FastAPI REST endpoints for BDI.

Iterates dynamically over DepartmentRegistry — zero hardcoded department branching.
Never reads or exposes ground_truth.json.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from backend.app.actions_engine import create_action, list_actions, update_action, verify_action_impact
from backend.app.ai.case_chat import answer_case_question
from backend.app.ai.llm_client import LLMConfig
from backend.app.ai.pipeline import run_investigation_pipeline
from backend.app.alerts_engine import (
    acknowledge_alert_event,
    dispatch_alert_event,
    is_alert_webhooks_enabled,
    list_alert_events,
    list_alert_rules,
    run_executive_digest,
    scan_alerts,
    update_alert_rule,
)
from backend.app.analytics.cohort_tracer import trace_cohorts
from backend.app.analytics.db import ALLOWED_EVIDENCE_TABLES, fetch_all, fetch_evidence_rows, fetch_one, get_conn
from backend.app.analytics.departments import create_default_registry
from backend.app.analytics.investigator_bundle import (
    DeterministicEvidenceBundle,
    InvalidWindowError,
    build_evidence_bundle,
)
from backend.app.analytics.metrics_registry import load_industry_packs, load_metric_registry
from backend.app.board_export import build_board_deck_pptx
from backend.app.connectors.live_signals import is_live_signals_enabled, sync_live_signals_for_scenario
from backend.app.governance import (
    list_audit_log,
    list_roles,
    log_audit_event,
    require_role_permission,
    require_valid_role,
)
from backend.app.planning_engine import get_fx_rates_payload, get_scenario_planning, list_operating_budgets, update_operating_budget
from backend.app.simulator import run_simulation
from backend.app.uploader import get_csv_template, ingest_csv_upload, list_uploadable_tables, validate_csv_upload

router = APIRouter(prefix="/api")

CACHE_DIR = Path("backend/app/cache")
BENCHMARK_PATH = Path("eval/results/latest_benchmark.json")

# All 21 operational PostgreSQL scenario tables (allowlisted for health telemetry).
OPERATIONAL_TABLES: tuple[str, ...] = (
    "scenarios",
    "competitors",
    "accounts",
    "campaigns",
    "leads",
    "lead_stage_events",
    "opportunities",
    "opportunity_stage_events",
    "subscriptions",
    "support_tickets",
    "campaign_daily_metrics",
    "market_daily_metrics",
    "mrr_ledger",
    "external_signals",
    "finance_invoices",
    "service_deliveries",
    "team_capacity_monthly",
    "product_releases",
    "it_incidents",
    "procurement_orders",
    "legal_contracts",
)

GOVERNANCE_TABLES: tuple[str, ...] = ("action_items", "alert_rules", "alert_events", "audit_log", "operating_budgets")


class CompetitorWatchUpdate(BaseModel):
    is_watched: bool


class InvestigateRequest(BaseModel):
    entry_mode: str | None = None
    analysis_start: date | None = None
    analysis_end: date | None = None
    baseline_start: date | None = None
    baseline_end: date | None = None
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None
    skip_challenge: bool = False

    @model_validator(mode="after")
    def _validate_date_ranges(self) -> InvestigateRequest:
        if self.analysis_start and self.analysis_end and self.analysis_start > self.analysis_end:
            raise ValueError(f"analysis_start ({self.analysis_start}) must be on or before analysis_end ({self.analysis_end}).")
        if self.baseline_start and self.baseline_end and self.baseline_start > self.baseline_end:
            raise ValueError(f"baseline_start ({self.baseline_start}) must be on or before baseline_end ({self.baseline_end}).")
        return self


class LiveSyncRequest(BaseModel):
    rss_urls: list[str] = []
    max_items: int = 10


class CaseAskRequest(BaseModel):
    question: str
    department_scope: str | None = None
    history: list[dict[str, str]] = []
    provider: str | None = None
    model: str | None = None
    base_url: str | None = None


def _require_scenario(conn, scenario_id: str) -> dict[str, Any]:
    sc = fetch_one(conn, "SELECT * FROM scenarios WHERE scenario_id = %s", (scenario_id,))
    if not sc:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
    return sc


@router.get("/health")
def health_check() -> dict[str, Any]:
    with get_conn() as conn:
        rows = fetch_all(conn, "SELECT scenario_id FROM scenarios ORDER BY scenario_id")
    registry = create_default_registry()
    return {
        "status": "ok",
        "database": "connected",
        "loaded_scenarios": [r["scenario_id"] for r in rows],
        "registered_departments": registry.list_ids(),
        "live_llm_enabled": os.getenv("ENABLE_LIVE_LLM", "false").lower() in ("1", "true", "yes"),
        "live_signals_enabled": is_live_signals_enabled(),
        "alert_webhooks_enabled": is_alert_webhooks_enabled(),
    }


@router.get("/departments")
def list_departments() -> dict[str, Any]:
    registry = create_default_registry()
    metric_reg = load_metric_registry()
    return {
        "departments": [m.model_dump(mode="json") for m in registry.list_departments()],
        "currency": metric_reg.currency,
        "gross_margin_assumption": metric_reg.gross_margin_assumption,
        "lag_edges": [e.model_dump(mode="json") for e in metric_reg.lag_edges],
    }


@router.get("/industry-packs")
def list_industry_packs() -> dict[str, Any]:
    return {"industry_packs": load_industry_packs()}


@router.get("/fx-rates")
def get_fx_rates() -> dict[str, Any]:
    return get_fx_rates_payload()


@router.get("/scenarios")
def list_scenarios() -> dict[str, Any]:
    with get_conn() as conn:
        rows = fetch_all(
            conn,
            """
            SELECT scenario_id, name, description, industry_pack, currency,
                   window_start, window_end, analysis_start, analysis_end,
                   baseline_start, baseline_end, default_entry_mode, trigger_question
            FROM scenarios
            WHERE scenario_id <> 'BASELINE'
            ORDER BY
                CASE WHEN scenario_id ~ '^S[0-9]+$' THEN 0 ELSE 1 END,
                CASE WHEN scenario_id ~ '^S[0-9]+$' THEN SUBSTRING(scenario_id FROM 2)::int ELSE 999 END,
                scenario_id
            """,
        )
    for r in rows:
        for k in ("window_start", "window_end", "analysis_start", "analysis_end", "baseline_start", "baseline_end"):
            if hasattr(r[k], "isoformat"):
                r[k] = r[k].isoformat()
    return {"scenarios": rows}


def _md_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _fmt_bhd(value: float | None, currency: str = "BHD", signed: bool = False) -> str:
    if value is None:
        return "N/A"
    num = float(value)
    if num < 0:
        return f"-{currency} {abs(num):,.2f}"
    if signed and num > 0:
        return f"+{currency} {num:,.2f}"
    return f"{currency} {num:,.2f}"


def _fmt_kpi_summary(kpis: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, val in kpis.items():
        if val is None or isinstance(val, str):
            continue
        if isinstance(val, float):
            if key.endswith("_rate") or key.endswith("_share") or key == "ctr":
                parts.append(f"{key}={val:.1%}")
            else:
                parts.append(f"{key}={val:,.2f}")
        else:
            parts.append(f"{key}={val:,}")
        if len(parts) >= 5:
            break
    return "; ".join(parts) if parts else "N/A"


def _render_executive_brief_markdown(
    brief: dict[str, Any],
    bundle: DeterministicEvidenceBundle,
) -> str:
    """Render an executive boardroom Markdown brief directly from a verified brief and evidence bundle."""
    scenario_id = brief.get("scenario_id", bundle.scenario_id)
    currency = str(brief.get("currency") or bundle.currency).strip()
    anomaly_confirmed = bool(brief.get("anomaly_confirmed"))
    insufficient_data = bool(brief.get("insufficient_data"))
    if insufficient_data:
        verdict = "INSUFFICIENT DATA — NO VERDICT"
    elif anomaly_confirmed:
        verdict = "INCIDENT CONFIRMED"
    else:
        verdict = "NORMAL SEASONALITY — NO ACTION REQUIRED"
    clean_name = bundle.scenario_name.removeprefix(f"{scenario_id} — ").removeprefix(f"{scenario_id}: ")

    lines: list[str] = [
        f"# BDI Executive Investigation Brief — {scenario_id}: {clean_name}",
        "",
        f"> **Verdict:** {verdict}",
        f"> **Executive Summary:** {brief.get('headline_summary', '')}",
        "",
        "## Investigation Scope & Metadata",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Scenario | `{_md_cell(scenario_id)}` — {_md_cell(clean_name)} |",
        f"| Trigger Question | {_md_cell(brief.get('trigger_question', bundle.trigger_question))} |",
        f"| Entry Mode | `{_md_cell(brief.get('entry_mode', bundle.entry_mode))}` |",
        f"| Analysis Window | `{_md_cell(brief.get('analysis_window', f'{bundle.analysis_start} to {bundle.analysis_end}'))}` |",
        f"| Baseline Window | `{_md_cell(brief.get('baseline_window', f'{bundle.baseline_start} to {bundle.baseline_end}'))}` |",
        f"| Currency / Timezone | `{_md_cell(currency)}` / `Asia/Bahrain` |",
        f"| Pipeline / Engine | `{_md_cell(brief.get('pipeline_mode', 'with_challenge'))}` (`{_md_cell(brief.get('provider_used', 'offline_deterministic'))}` / `{_md_cell(brief.get('model_used', ''))}`) |",
        "",
        "## Executive KPI Snapshot",
        "",
        "### Financial Outcome Bridge (MRR Ledger)",
        "",
        "| Metric | Analysis Window | Baseline Window | Delta |",
        "| --- | ---: | ---: | ---: |",
        f"| Avg New Business MRR | {_fmt_bhd(bundle.mrr_bridge.analysis_avg_new_business_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.baseline_avg_new_business_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.analysis_avg_new_business_bhd - bundle.mrr_bridge.baseline_avg_new_business_bhd, currency, signed=True)} |",
        f"| Avg Churned MRR | {_fmt_bhd(bundle.mrr_bridge.analysis_avg_churn_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.baseline_avg_churn_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.analysis_avg_churn_bhd - bundle.mrr_bridge.baseline_avg_churn_bhd, currency, signed=True)} |",
        f"| Avg Gross Revenue Retention (GRR) | {f'{bundle.mrr_bridge.analysis_avg_grr:.2%}' if bundle.mrr_bridge.analysis_avg_grr is not None else 'N/A'} | {f'{bundle.mrr_bridge.baseline_avg_grr:.2%}' if bundle.mrr_bridge.baseline_avg_grr is not None else 'N/A'} | {f'{(bundle.mrr_bridge.analysis_avg_grr - bundle.mrr_bridge.baseline_avg_grr):+.2%}' if (bundle.mrr_bridge.analysis_avg_grr is not None and bundle.mrr_bridge.baseline_avg_grr is not None) else 'N/A'} |",
        f"| Cumulative Net MRR Change | {_fmt_bhd(bundle.mrr_bridge.analysis_net_change_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.baseline_net_change_bhd, currency)} | {_fmt_bhd(bundle.mrr_bridge.analysis_net_change_bhd - bundle.mrr_bridge.baseline_net_change_bhd, currency, signed=True)} |",
        "",
        "### Department Health & Diagnostics",
        "",
        "| Department | Status | Bottlenecks | Recoverable Impact | Key Summary Metrics |",
        "| --- | --- | ---: | ---: | --- |",
    ]

    for res in bundle.department_diagnostics.values():
        lines.append(
            f"| {_md_cell(res.display_name)} | `{_md_cell(res.health_status.upper())}` | {len(res.bottlenecks)} | "
            f"{_fmt_bhd(res.recoverable_impact_bhd, currency)} | {_md_cell(_fmt_kpi_summary(res.summary_kpis))} |"
        )

    lines.extend(["", "## Confirmed Claims & Root-Cause Evidence", ""])
    claims = brief.get("claims") or []
    if not claims:
        lines.append("No operational incident claims confirmed. All monitored departments remained within YoY / seasonal control bounds.")
        lines.append("")
    else:
        for claim in claims:
            rec_bhd = claim.get("recoverable_impact_bhd")
            lines.append(
                f"### {claim.get('claim_id', 'CLM')} — `{claim.get('root_cause_code', '')}` "
                f"({claim.get('evidence_tier', '')} | Scope: `{claim.get('department_scope', '')}`)"
            )
            lines.append("")
            lines.append(str(claim.get("statement", "")))
            if rec_bhd is not None:
                lines.append(f"\n- **Estimated Recoverable / At-Risk Impact:** {_fmt_bhd(rec_bhd, currency)}")
            lines.append("")

            metric_cites = claim.get("metric_citations") or []
            if metric_cites:
                lines.extend([
                    "#### Exact Metric Deltas",
                    "",
                    "| Metric | Scope | Current | Baseline | Delta | Stat Test (z) | p-value |",
                    "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
                ])
                for mc in metric_cites:
                    z_str = f"{mc['stat_test_value']}" if mc.get("stat_test_value") is not None else "N/A"
                    p_str = f"{mc['p_value']}" if mc.get("p_value") is not None else "N/A"
                    lines.append(
                        f"| `{_md_cell(mc.get('metric_id', ''))}` | {_md_cell(mc.get('scope_label', ''))} | "
                        f"{mc.get('current_value')} | {mc.get('baseline_value')} | {mc.get('delta')} | {z_str} | {p_str} |"
                    )
                lines.append("")

            rec_cites = claim.get("record_citations") or []
            if rec_cites:
                lines.append("#### Cited PostgreSQL Record IDs")
                lines.append("")
                for rc in rec_cites:
                    id_tokens = ", ".join(f"`{rid}`" for rid in (rc.get("ids") or []))
                    lines.append(f"- **`{rc.get('table', '')}`** ({rc.get('sample_count', len(rc.get('ids') or []))}): {id_tokens}")
                lines.append("")

    feedback = brief.get("team_execution_feedback") or []
    if feedback:
        lines.extend([
            "## Fair Team & Entity Execution Feedback",
            "",
            "| Entity | Department | Classification | Recoverable Impact | Guidance & Cited Records |",
            "| --- | --- | --- | ---: | --- |",
        ])
        for fb in feedback:
            rec_ids = ", ".join(f"`{rid}`" for rid in (fb.get("cited_record_ids") or []))
            guidance = str(fb.get("coaching_or_action_feedback", ""))
            if rec_ids:
                guidance = f"{guidance} (Records: {rec_ids})"
            lines.append(
                f"| `{_md_cell(fb.get('entity_id', ''))}` ({_md_cell(fb.get('entity_type', ''))}) | "
                f"`{_md_cell(fb.get('department_id', ''))}` | `{_md_cell(fb.get('classification', ''))}` | "
                f"{_fmt_bhd(fb.get('recoverable_bhd'), currency)} | {_md_cell(guidance)} |"
            )
        lines.append("")

    lines.extend(["## Competitor Counter-Move Playbook", ""])
    counter_moves = brief.get("competitor_counter_moves") or []
    if not counter_moves:
        lines.append("No corroborated competitor pricing or feature moves require counter-action in this window.")
        lines.append("")
    else:
        for cm in counter_moves:
            loss_share = cm.get("corroborated_loss_share")
            loss_str = f"{float(loss_share):.1%}" if loss_share is not None else "N/A"
            lines.extend([
                f"- **Competitor:** `{cm.get('competitor_id', '')}` | **Signal:** `{cm.get('signal_id', '')}` | "
                f"**Scope:** {cm.get('affected_region', '')} / {cm.get('affected_segment', '')} | "
                f"**Corroborated Loss Share:** {loss_str}",
                f"  - **Owner Department:** `{cm.get('owner_dept', '')}` | **Verification KPI:** `{cm.get('verification_kpi', '')}`",
                f"  - **Counter-Strategy:** {cm.get('counter_strategy', '')}",
            ])
        lines.append("")

    lines.extend(["## Adversarial Challenge Log", ""])
    challenge_log = brief.get("challenge_log") or []
    if not challenge_log:
        lines.append("No adversarial challenge checks recorded.")
        lines.append("")
    else:
        lines.extend([
            "| Category | Reference | Verdict | Hypothesis Tested | Evidence Reason |",
            "| --- | --- | --- | --- | --- |",
        ])
        for ch in challenge_log:
            lines.append(
                f"| `{_md_cell(ch.get('check_category', ''))}` | `{_md_cell(ch.get('signal_or_entity_ref', ''))}` | "
                f"**{_md_cell(str(ch.get('verdict', '')).upper())}** | {_md_cell(ch.get('hypothesis_tested', ''))} | "
                f"{_md_cell(ch.get('evidence_reason', ''))} |"
            )
        lines.append("")

    lines.extend(["## Recommended Executive Actions", ""])
    actions = brief.get("recommended_actions") or []
    if not actions:
        lines.append("No corrective actions required.")
        lines.append("")
    else:
        lines.extend([
            "| Priority | Owner Dept | Target Entity | Action | Recoverable Impact | Verification KPI | Expected Lag |",
            "| --- | --- | --- | --- | ---: | --- | ---: |",
        ])
        for act in actions:
            lines.append(
                f"| **{str(act.get('priority', '')).upper()}** | `{_md_cell(act.get('owner_dept', ''))}` | "
                f"{_md_cell(act.get('target_entity', ''))} | {_md_cell(act.get('action', ''))} | "
                f"{_fmt_bhd(act.get('recoverable_impact_bhd'), currency)} | "
                f"`{_md_cell(act.get('expected_verification_metric', ''))}` | {act.get('expected_lag_days', 0)}d |"
            )
        lines.append("")

    unknowns = brief.get("unknowns_and_limitations") or []
    if unknowns:
        lines.extend(["## Unknowns & Accounting Disclosures", ""])
        for item in unknowns:
            lines.append(f"- {item}")
        lines.append("")

    vr = brief.get("verification_report") or {}
    vr_passed = bool(vr.get("passed"))
    cit_rate = vr.get("citation_grounding_rate")
    arith_rate = vr.get("arithmetic_match_rate")
    violations = vr.get("violations") or []
    lines.extend([
        "## PostgreSQL Verification Summary",
        "",
        "| Verification Check | Result |",
        "| --- | --- |",
        f"| Overall Verification Gate | **{'PASSED' if vr_passed else 'FAILED'}** |",
        f"| Citation Grounding Rate | {f'{float(cit_rate):.1%}' if cit_rate is not None else 'N/A'} ({vr.get('verified_record_ids', 0)}/{vr.get('total_record_ids_checked', 0)} record IDs) |",
        f"| Arithmetic Match Rate | {f'{float(arith_rate):.1%}' if arith_rate is not None else 'N/A'} ({vr.get('verified_metrics', 0)}/{vr.get('total_metrics_checked', 0)} metrics) |",
        f"| Policy / Grounding Violations | {len(violations)} |",
        "",
    ])
    return "\n".join(lines)


@router.get("/scenarios/{scenario_id}/overview")
def scenario_overview(
    scenario_id: str,
    analysis_start: date | None = Query(default=None),
    analysis_end: date | None = Query(default=None),
    baseline_start: date | None = Query(default=None),
    baseline_end: date | None = Query(default=None),
) -> dict[str, Any]:
    try:
        bundle = build_evidence_bundle(
            scenario_id,
            analysis_start=analysis_start,
            analysis_end=analysis_end,
            baseline_start=baseline_start,
            baseline_end=baseline_end,
        )
    except InvalidWindowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "scenario_id": bundle.scenario_id,
        "name": bundle.scenario_name,
        "currency": bundle.currency,
        "analysis_window": f"{bundle.analysis_start} to {bundle.analysis_end}",
        "baseline_window": f"{bundle.baseline_start} to {bundle.baseline_end}",
        "mrr_bridge": bundle.mrr_bridge.model_dump(mode="json"),
        "departments": {
            dept_id: {
                "department_id": res.department_id,
                "display_name": res.display_name,
                "health_status": res.health_status,
                "summary_kpis": res.summary_kpis,
                "bottleneck_count": len(res.bottlenecks),
                "recoverable_impact_bhd": res.recoverable_impact_bhd,
            }
            for dept_id, res in bundle.department_diagnostics.items()
        },
        "active_causal_path": bundle.active_causal_path,
    }


@router.get("/scenarios/{scenario_id}/brief.md", response_class=PlainTextResponse)
def scenario_brief_markdown(scenario_id: str) -> PlainTextResponse:
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
    cache_path = CACHE_DIR / f"{scenario_id}.json"
    if not cache_path.exists():
        raise HTTPException(status_code=404, detail=f"No cached investigation brief for '{scenario_id}'.")
    brief = json.loads(cache_path.read_text(encoding="utf-8"))
    bundle = build_evidence_bundle(scenario_id)
    markdown_body = _render_executive_brief_markdown(brief, bundle)
    return PlainTextResponse(
        content=markdown_body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="BDI_Brief_{scenario_id}.md"'},
    )


@router.get("/scenarios/{scenario_id}/data-health")
def scenario_data_health(scenario_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        sc = _require_scenario(conn, scenario_id)
        union_sql = " UNION ALL ".join(
            f"SELECT '{tbl}' AS table_name, COUNT(*)::bigint AS row_count FROM {tbl} WHERE scenario_id = %s"
            for tbl in OPERATIONAL_TABLES
        )
        count_rows = fetch_all(conn, union_sql, tuple([scenario_id] * len(OPERATIONAL_TABLES)))
        table_counts = {str(r["table_name"]): int(r["row_count"]) for r in count_rows}

        sub_row = fetch_one(
            conn,
            """
            SELECT ROUND(COALESCE(SUM(mrr_bhd), 0), 2) AS active_mrr
            FROM subscriptions
            WHERE scenario_id = %s AND churned_at IS NULL
            """,
            (scenario_id,),
        )
        ledger_row = fetch_one(
            conn,
            """
            SELECT ROUND(COALESCE(SUM(amount_bhd), 0), 2) AS net_mrr
            FROM mrr_ledger
            WHERE scenario_id = %s
              AND movement_type IN ('opening_seed', 'new_business', 'churn')
            """,
            (scenario_id,),
        )

        gov_union = " UNION ALL ".join(
            f"SELECT '{tbl}' AS table_name, COUNT(*)::bigint AS row_count FROM {tbl}"
            for tbl in GOVERNANCE_TABLES
        )
        gov_rows = fetch_all(conn, gov_union)
        governance_counts = {str(r["table_name"]): int(r["row_count"]) for r in gov_rows}

    sub_active_mrr = float(sub_row["active_mrr"]) if sub_row and sub_row["active_mrr"] is not None else 0.0
    ledger_net_mrr = float(ledger_row["net_mrr"]) if ledger_row and ledger_row["net_mrr"] is not None else 0.0
    variance = round(abs(ledger_net_mrr - sub_active_mrr), 2)
    maturity_cutoff = sc["window_end"] - timedelta(days=90)
    stage_events_active = bool(
        table_counts.get("lead_stage_events", 0) > 0
        and table_counts.get("opportunity_stage_events", 0) > 0
    )

    return {
        "scenario_id": scenario_id,
        "window": f"{sc['window_start'].isoformat()} to {sc['window_end'].isoformat()}",
        "analysis_window": f"{sc['analysis_start'].isoformat()} to {sc['analysis_end'].isoformat()}",
        "baseline_window": f"{sc['baseline_start'].isoformat()} to {sc['baseline_end'].isoformat()}",
        "timezone": "Asia/Bahrain",
        "currency": str(sc["currency"]).strip(),
        "table_counts": table_counts,
        "governance_counts": governance_counts,
        "total_rows": sum(table_counts.values()),
        "mrr_ledger_variance_bhd": variance,
        "mrr_reconciled": variance <= 0.05,
        "cohort_90d_maturity_cutoff": maturity_cutoff.isoformat(),
        "stage_event_tables_active": stage_events_active,
    }


@router.get("/scenarios/{scenario_id}/departments/{dept_slug}")
def department_explorer(scenario_id: str, dept_slug: str) -> dict[str, Any]:
    registry = create_default_registry()
    try:
        module = registry.get(dept_slug)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    with get_conn() as conn:
        sc = _require_scenario(conn, scenario_id)
        diagnostics = module.run_diagnostics(
            conn,
            scenario_id=scenario_id,
            analysis_start=sc["analysis_start"],
            analysis_end=sc["analysis_end"],
            baseline_start=sc["baseline_start"],
            baseline_end=sc["baseline_end"],
        )
        explorer = module.get_explorer_payload(
            conn,
            scenario_id=scenario_id,
            analysis_start=sc["analysis_start"],
            analysis_end=sc["analysis_end"],
            baseline_start=sc["baseline_start"],
            baseline_end=sc["baseline_end"],
        )
        flagged_campaigns = [b.entity_id for b in diagnostics.bottlenecks if b.entity_type == "campaign"]
        cohorts = trace_cohorts(conn, scenario_id, sc["analysis_start"], sc["analysis_end"], flagged_campaign_ids=flagged_campaigns)

    return {
        "scenario_id": scenario_id,
        "metadata": module.metadata().model_dump(mode="json"),
        "diagnostics": diagnostics.model_dump(mode="json"),
        "explorer": explorer,
        "cohort_traces": cohorts.model_dump(mode="json"),
    }


@router.get("/scenarios/{scenario_id}/competitors")
def scenario_competitors(scenario_id: str) -> dict[str, Any]:
    bundle = build_evidence_bundle(scenario_id)
    ext = bundle.external_corroboration
    return {
        "scenario_id": scenario_id,
        "competitors": ext.competitors,
        "cross_region_demand_shock": ext.cross_region_demand_shock,
        "regional_market_checks": [r.model_dump(mode="json") for r in ext.regional_market_checks],
        "lead_volume_test": ext.lead_volume_test.model_dump(mode="json"),
        "signal_assessments": [s.model_dump(mode="json") for s in ext.signal_assessments],
    }


@router.patch("/scenarios/{scenario_id}/competitors/{competitor_id}")
def update_competitor_watchlist(
    scenario_id: str,
    competitor_id: str,
    body: CompetitorWatchUpdate,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    norm_role = require_role_permission(x_bdi_role, "manage_competitors")
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE competitors
                    SET is_watched = %s
                    WHERE scenario_id = %s AND competitor_id = %s
                    """,
                    (body.is_watched, scenario_id, competitor_id),
                )
                if cur.rowcount == 0:
                    raise HTTPException(status_code=404, detail=f"Competitor '{competitor_id}' not found in '{scenario_id}'.")
            log_audit_event(
                conn,
                actor_role=norm_role,
                action_type="update_competitor_watchlist",
                scenario_id=scenario_id,
                resource_ref=competitor_id,
                details={"is_watched": body.is_watched},
            )
        row = fetch_one(
            conn,
            "SELECT * FROM competitors WHERE scenario_id = %s AND competitor_id = %s",
            (scenario_id, competitor_id),
        )
    return {"competitor": row}


@router.post("/scenarios/{scenario_id}/signals/sync-live")
def sync_live_signals(
    scenario_id: str,
    body: LiveSyncRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    require_role_permission(x_bdi_role, "sync_signals")
    if not is_live_signals_enabled():
        raise HTTPException(
            status_code=403,
            detail="Live signal ingestion is disabled. Set ENABLE_LIVE_SIGNALS=true to enable live RSS/GDELT sync.",
        )
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        result = sync_live_signals_for_scenario(
            conn,
            scenario_id,
            rss_urls=body.rss_urls,
            max_items=max(1, min(body.max_items, 25)),
        )
    return result


@router.get("/scenarios/{scenario_id}/investigation")
def get_cached_investigation(scenario_id: str) -> dict[str, Any]:
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
    cache_path = CACHE_DIR / f"{scenario_id}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    # Live deterministic fallback for newly uploaded workspaces (e.g., LIVE_*).
    brief, _ = run_investigation_pipeline(
        scenario_id,
        llm_config=LLMConfig(provider="offline_deterministic"),
    )
    return brief.model_dump(mode="json")


@router.post("/scenarios/{scenario_id}/investigate")
def run_investigation(scenario_id: str, body: InvestigateRequest) -> dict[str, Any]:
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)

    requested_provider = (body.provider or os.getenv("LLM_PROVIDER") or "offline_deterministic").strip().lower()
    live_allowed = os.getenv("ENABLE_LIVE_LLM", "false").lower() in ("1", "true", "yes")
    if requested_provider not in ("offline_deterministic", "cache") and not live_allowed:
        raise HTTPException(
            status_code=403,
            detail="Live LLM execution is disabled. Set ENABLE_LIVE_LLM=true or use provider='offline_deterministic'.",
        )

    cfg = LLMConfig.from_env(
        provider="offline_deterministic" if requested_provider == "cache" else requested_provider,
        model=body.model,
        base_url=body.base_url,
    )
    try:
        brief, _ = run_investigation_pipeline(
            scenario_id,
            entry_mode=body.entry_mode,
            analysis_start=body.analysis_start,
            analysis_end=body.analysis_end,
            baseline_start=body.baseline_start,
            baseline_end=body.baseline_end,
            llm_config=cfg,
            skip_challenge=body.skip_challenge,
        )
    except InvalidWindowError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return brief.model_dump(mode="json")


@router.post("/scenarios/{scenario_id}/ask")
def ask_scenario_case_ai(scenario_id: str, body: CaseAskRequest) -> dict[str, Any]:
    if not body.question or not body.question.strip():
        raise HTTPException(status_code=400, detail="A non-empty question is required.")
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)

    requested_provider = (body.provider or os.getenv("LLM_PROVIDER") or "offline_deterministic").strip().lower()
    live_allowed = os.getenv("ENABLE_LIVE_LLM", "false").lower() in ("1", "true", "yes")
    if requested_provider not in ("offline_deterministic", "cache") and not live_allowed:
        raise HTTPException(
            status_code=403,
            detail="Live LLM chat is disabled. Set ENABLE_LIVE_LLM=true or omit provider to use grounded offline mode.",
        )

    res = answer_case_question(
        scenario_id,
        body.question,
        department_scope=body.department_scope,
        history=body.history,
        provider="offline_deterministic" if requested_provider == "cache" else requested_provider,
        model=body.model,
        base_url=body.base_url,
    )
    return res.model_dump(mode="json")


@router.get("/scenarios/{scenario_id}/evidence/{table}")
def get_evidence_records(
    scenario_id: str,
    table: str,
    ids: str = Query(..., description="Comma-separated entity IDs to inspect"),
) -> dict[str, Any]:
    if table not in ALLOWED_EVIDENCE_TABLES:
        raise HTTPException(
            status_code=400,
            detail=f"Table '{table}' is not allowlisted for evidence inspection.",
        )
    id_list = [i.strip() for i in ids.split(",") if i.strip()]
    if not id_list:
        raise HTTPException(status_code=400, detail="At least one record ID is required.")
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        rows = fetch_evidence_rows(conn, scenario_id, table, id_list, limit=100)
    return {
        "scenario_id": scenario_id,
        "table": table,
        "requested_ids": id_list,
        "returned_count": len(rows),
        "rows": rows,
    }


@router.get("/benchmark")
def get_benchmark_results() -> dict[str, Any]:
    if not BENCHMARK_PATH.exists():
        raise HTTPException(status_code=404, detail="Benchmark scorecard not generated yet.")
    return json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# V2 Manager Command Center: RBAC, Action Tracker, Simulator, CSV Upload, Alerts & Audit
# ---------------------------------------------------------------------------


class PricingDiscountParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    discount_pct: float = Field(default=10.0, ge=0.0, le=50.0, allow_inf_nan=False)
    win_rate_lift_pp: float = Field(default=6.0, ge=-50.0, le=50.0, allow_inf_nan=False)


class HeadcountCapacityParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_dept: str = Field(default="hr_capacity", min_length=1, max_length=64)
    added_ftes: int = Field(default=2, ge=1, le=50)
    monthly_cost_bhd: float = Field(default=1600.0, gt=0.0, le=50000.0, allow_inf_nan=False)
    ramp_months: float = Field(default=3.0, ge=0.0, le=24.0, allow_inf_nan=False)


class MarketingReallocationParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    shift_pct: float = Field(default=30.0, ge=5.0, le=80.0, allow_inf_nan=False)


class WorkingCapitalOpsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dso_reduction_days: float = Field(default=15.0, ge=0.0, le=90.0, allow_inf_nan=False)
    delay_reduction_pct: float = Field(default=50.0, ge=0.0, le=90.0, allow_inf_nan=False)


_SIM_PARAM_MODELS: dict[str, type[BaseModel]] = {
    "pricing_discount": PricingDiscountParams,
    "headcount_capacity": HeadcountCapacityParams,
    "marketing_reallocation": MarketingReallocationParams,
    "working_capital_ops": WorkingCapitalOpsParams,
}


class ActionCreateRequest(BaseModel):
    scenario_id: str
    claim_id: str | None = None
    title: str = Field(min_length=1, max_length=240)
    description: str | None = None
    owner_dept: str = "sales"
    owner_role: str | None = None
    target_entity: str = "Company"
    priority: Literal["high", "medium", "low"] = "high"
    status: Literal["open", "in_progress", "implemented", "verified", "closed"] = "open"
    due_date: date | None = None
    target_metric_id: str | None = None
    baseline_metric_value: float | None = Field(default=None, allow_inf_nan=False)
    target_metric_value: float | None = Field(default=None, allow_inf_nan=False)
    estimated_impact_bhd: float | None = Field(default=None, allow_inf_nan=False)


class ActionUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    description: str | None = None
    priority: Literal["high", "medium", "low"] | None = None
    status: Literal["open", "in_progress", "implemented", "verified", "closed"] | None = None
    due_date: date | None = None
    owner_role: str | None = None
    target_metric_id: str | None = None
    target_metric_value: float | None = Field(default=None, allow_inf_nan=False)


class SimulationRequest(BaseModel):
    sim_type: Literal["pricing_discount", "headcount_capacity", "marketing_reallocation", "working_capital_ops"] = "pricing_discount"
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_sim_params(self) -> SimulationRequest:
        model_cls = _SIM_PARAM_MODELS[self.sim_type]
        try:
            validated = model_cls.model_validate(self.params)
        except ValidationError as exc:
            raise ValueError(f"Invalid parameters for '{self.sim_type}': {exc.errors()[0]['msg']} ({exc.errors()[0]['loc']})") from exc
        self.params = validated.model_dump()
        return self


class CsvValidateRequest(BaseModel):
    table: str
    csv_text: str
    workspace_id: str | None = None


class CsvIngestRequest(BaseModel):
    table: str
    csv_text: str
    workspace_id: str
    workspace_name: str = ""
    analysis_start: date | None = None
    analysis_end: date | None = None


class AlertRuleUpdateRequest(BaseModel):
    threshold_value: float | None = Field(default=None, allow_inf_nan=False)
    operator: Literal["gt", "lt"] | None = None
    channel: Literal["teams", "slack", "email"] | None = None
    recipient_role: str | None = None
    enabled: bool | None = None


class AlertScanRequest(BaseModel):
    scenario_id: str = "S7"


@router.get("/roles")
def get_roles() -> dict[str, Any]:
    return {"roles": list_roles()}


@router.get("/actions")
def api_list_actions(
    scenario_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    with get_conn() as conn:
        items = list_actions(conn, scenario_id=scenario_id, status=status)
    return {"actions": items}


@router.post("/actions")
def api_create_action(
    body: ActionCreateRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        _require_scenario(conn, body.scenario_id)
        item = create_action(conn, body.model_dump(mode="json"), actor_role=x_bdi_role or "")
        conn.commit()
    return {"action": item}


@router.patch("/actions/{action_id}")
def api_update_action(
    action_id: str,
    body: ActionUpdateRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        item = update_action(conn, action_id, body.model_dump(mode="json", exclude_none=True), actor_role=x_bdi_role or "")
        conn.commit()
    return {"action": item}


@router.post("/actions/{action_id}/verify")
def api_verify_action(
    action_id: str,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        item = verify_action_impact(conn, action_id, actor_role=x_bdi_role or "")
        conn.commit()
    return {"action": item}


@router.post("/scenarios/{scenario_id}/simulate")
def api_simulate_scenario(
    scenario_id: str,
    body: SimulationRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    norm_role = require_valid_role(x_bdi_role)
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        result = run_simulation(scenario_id, body.sim_type, body.params)
        log_audit_event(
            conn,
            actor_role=norm_role,
            action_type="run_simulation",
            scenario_id=scenario_id,
            resource_ref=body.sim_type,
            details=body.params,
        )
        conn.commit()
    return result


@router.get("/upload/tables")
def api_upload_tables() -> dict[str, Any]:
    return {"tables": list_uploadable_tables()}


@router.get("/upload/template/{table}", response_class=PlainTextResponse)
def api_upload_template(table: str) -> PlainTextResponse:
    with get_conn() as conn:
        csv_body = get_csv_template(conn, table)
    return PlainTextResponse(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="bdi_template_{table}.csv"'},
    )


@router.post("/upload/validate")
def api_upload_validate(body: CsvValidateRequest) -> dict[str, Any]:
    with get_conn() as conn:
        return validate_csv_upload(conn, body.table, body.csv_text, workspace_id=body.workspace_id)


@router.post("/upload/ingest")
def api_upload_ingest(
    body: CsvIngestRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        res = ingest_csv_upload(
            conn,
            body.table,
            body.csv_text,
            body.workspace_id,
            body.workspace_name,
            analysis_start=body.analysis_start,
            analysis_end=body.analysis_end,
            actor_role=x_bdi_role or "",
        )
        conn.commit()
    return res


@router.get("/alerts/rules")
def api_list_alert_rules() -> dict[str, Any]:
    with get_conn() as conn:
        return {"rules": list_alert_rules(conn)}


@router.patch("/alerts/rules/{rule_id}")
def api_update_alert_rule(
    rule_id: str,
    body: AlertRuleUpdateRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        rule = update_alert_rule(conn, rule_id, body.model_dump(mode="json", exclude_none=True), actor_role=x_bdi_role or "")
        conn.commit()
    return {"rule": rule}


@router.post("/alerts/scan")
def api_scan_alerts(
    body: AlertScanRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        _require_scenario(conn, body.scenario_id)
        res = scan_alerts(conn, body.scenario_id, actor_role=x_bdi_role or "")
        conn.commit()
    return res


@router.get("/alerts/events")
def api_list_alert_events(
    scenario_id: str | None = Query(default=None),
    limit: int = Query(default=50),
) -> dict[str, Any]:
    with get_conn() as conn:
        return {"events": list_alert_events(conn, scenario_id=scenario_id, limit=limit)}


@router.patch("/alerts/events/{event_id}/ack")
def api_ack_alert_event(
    event_id: str,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        ev = acknowledge_alert_event(conn, event_id, actor_role=x_bdi_role or "")
        conn.commit()
    return {"event": ev}


class AlertDigestRequest(BaseModel):
    scenario_ids: list[str] | None = None
    dispatch_webhooks: bool = False


class AlertDispatchRequest(BaseModel):
    webhook_url: str | None = None


@router.post("/alerts/digest")
def api_run_alert_digest(
    body: AlertDigestRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        digest = run_executive_digest(
            conn,
            scenario_ids=body.scenario_ids,
            actor_role=x_bdi_role or "",
            dispatch_webhooks=body.dispatch_webhooks,
        )
        conn.commit()
    return digest


@router.post("/alerts/events/{event_id}/dispatch")
def api_dispatch_alert_event(
    event_id: str,
    body: AlertDispatchRequest | None = None,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        res = dispatch_alert_event(
            conn,
            event_id,
            actor_role=x_bdi_role or "",
            webhook_url=body.webhook_url if body else None,
        )
        conn.commit()
    return res


@router.get("/audit-log")
def api_audit_log(limit: int = Query(default=80)) -> dict[str, Any]:
    with get_conn() as conn:
        return {"entries": list_audit_log(conn, limit=limit)}


# ---------------------------------------------------------------------------
# V3 Executive Planning Layer: Budget vs. Actuals, 90-Day Forecast & Board Deck (.pptx)
# ---------------------------------------------------------------------------


class BudgetUpdateRequest(BaseModel):
    target_new_business_mrr_bhd: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    target_churn_mrr_bhd: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    target_ending_mrr_bhd: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    target_marketing_spend_bhd: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    target_gross_margin_pct: float | None = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False)
    target_dso_days: float | None = Field(default=None, ge=0.0, allow_inf_nan=False)
    target_on_time_delivery_pct: float | None = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False)
    target_vacancy_rate_pct: float | None = Field(default=None, ge=0.0, le=100.0, allow_inf_nan=False)


@router.get("/planning/budgets")
def api_list_operating_budgets() -> dict[str, Any]:
    with get_conn() as conn:
        return {"budgets": list_operating_budgets(conn)}


@router.patch("/planning/budgets/{budget_month}")
def api_update_operating_budget(
    budget_month: date,
    body: BudgetUpdateRequest,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> dict[str, Any]:
    with get_conn() as conn:
        row = update_operating_budget(
            conn,
            budget_month,
            body.model_dump(mode="json", exclude_none=True),
            actor_role=x_bdi_role or "",
        )
        conn.commit()
    return {"budget": row}


@router.get("/scenarios/{scenario_id}/planning")
def api_scenario_planning(
    scenario_id: str,
    analysis_start: date | None = Query(default=None),
    analysis_end: date | None = Query(default=None),
    baseline_start: date | None = Query(default=None),
    baseline_end: date | None = Query(default=None),
) -> dict[str, Any]:
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        try:
            return get_scenario_planning(
                conn,
                scenario_id,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
                baseline_start=baseline_start,
                baseline_end=baseline_end,
            )
        except InvalidWindowError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/scenarios/{scenario_id}/board-deck.pptx")
def api_export_board_deck_pptx(
    scenario_id: str,
    x_bdi_role: str | None = Header(default=None, alias="X-BDI-Role"),
) -> Response:
    norm_role = require_valid_role(x_bdi_role)
    with get_conn() as conn:
        _require_scenario(conn, scenario_id)
        cache_path = CACHE_DIR / f"{scenario_id}.json"
        if cache_path.exists():
            brief = json.loads(cache_path.read_text(encoding="utf-8"))
        else:
            generated, _ = run_investigation_pipeline(
                scenario_id,
                llm_config=LLMConfig(provider="offline_deterministic"),
            )
            brief = generated.model_dump(mode="json")
        bundle = build_evidence_bundle(scenario_id)
        planning = get_scenario_planning(conn, scenario_id)
        scenario_actions = list_actions(conn, scenario_id=scenario_id)
        pptx_bytes = build_board_deck_pptx(scenario_id, brief, bundle, planning, scenario_actions)
        log_audit_event(
            conn,
            actor_role=norm_role,
            action_type="export_board_deck",
            scenario_id=scenario_id,
            resource_ref=f"BDI_Board_Deck_{scenario_id}.pptx",
            details={"slides": 6, "bytes": len(pptx_bytes)},
        )
        conn.commit()
    return Response(
        content=pptx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="BDI_Board_Deck_{scenario_id}.pptx"'},
    )
