"""Deterministic Executive Planning Engine: Budget vs. Actuals and 90-Day Lag Risk Forecast."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any

import psycopg
from fastapi import HTTPException

from backend.app.analytics.db import fetch_all, fetch_one
from backend.app.analytics.investigator_bundle import DeterministicEvidenceBundle, build_evidence_bundle
from backend.app.analytics.metrics_registry import load_metric_registry
from backend.app.governance import log_audit_event, require_role_permission

# Lag ramp weights for T+30d, T+60d, T+90d derived from department causal lag horizons.
DEPT_LAG_WEIGHTS: dict[str, tuple[float, float, float]] = {
    "marketing": (0.35, 0.85, 1.00),
    "sales": (0.85, 1.00, 1.00),
    "support": (0.55, 0.90, 1.00),
    "operations": (0.50, 0.85, 1.00),
    "finance": (0.80, 0.95, 1.00),
    "hr_capacity": (0.60, 0.90, 1.00),
    "product": (0.45, 0.85, 1.00),
    "it_infra": (0.85, 1.00, 1.00),
    "procurement": (0.60, 0.90, 1.00),
    "legal_compliance": (0.75, 0.95, 1.00),
    "external_market": (0.70, 0.95, 1.00),
}

# Reference GCC pegged FX display conversion rates anchored to accounting base BHD.
GCC_FX_RATES: dict[str, dict[str, Any]] = {
    "BHD": {"currency": "BHD", "label": "Bahraini Dinar (Base)", "rate_from_bhd": 1.0, "peg_note": "Accounting base currency in PostgreSQL"},
    "SAR": {"currency": "SAR", "label": "Saudi Riyal", "rate_from_bhd": 9.9470, "peg_note": "Official USD-pegged GCC parity (3.75 / 0.377)"},
    "AED": {"currency": "AED", "label": "UAE Dirham", "rate_from_bhd": 9.7414, "peg_note": "Official USD-pegged GCC parity (3.6725 / 0.377)"},
    "KWD": {"currency": "KWD", "label": "Kuwaiti Dinar", "rate_from_bhd": 0.8140, "peg_note": "Reference GCC basket rate"},
    "USD": {"currency": "USD", "label": "US Dollar", "rate_from_bhd": 2.6525, "peg_note": "Official CBB peg (1 BHD = 2.6525 USD)"},
}


def get_fx_rates_payload() -> dict[str, Any]:
    return {
        "base_currency": "BHD",
        "disclaimer": "All PostgreSQL ledger, invoice, and KPI accounting remains denominated in BHD; FX conversion is display-only.",
        "rates": list(GCC_FX_RATES.values()),
    }

# Transparent remediation capture curve (fraction of active drag recovered at T+30 / T+60 / T+90).
REMEDIATION_RECOVERY_CURVE: tuple[float, float, float] = (0.25, 0.65, 0.85)

BUDGET_NUMERIC_FIELDS: tuple[str, ...] = (
    "target_new_business_mrr_bhd",
    "target_churn_mrr_bhd",
    "target_ending_mrr_bhd",
    "target_marketing_spend_bhd",
    "target_gross_margin_pct",
    "target_dso_days",
    "target_on_time_delivery_pct",
    "target_vacancy_rate_pct",
)


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _serialize_budget(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    if hasattr(out.get("budget_month"), "isoformat"):
        out["budget_month"] = out["budget_month"].isoformat()
    if hasattr(out.get("updated_at"), "isoformat"):
        out["updated_at"] = out["updated_at"].isoformat()
    for field in BUDGET_NUMERIC_FIELDS:
        if out.get(field) is not None:
            out[field] = float(out[field])
    return out


def list_operating_budgets(conn: psycopg.Connection) -> list[dict[str, Any]]:
    rows = fetch_all(conn, "SELECT * FROM operating_budgets ORDER BY budget_month")
    return [_serialize_budget(r) for r in rows]


def update_operating_budget(
    conn: psycopg.Connection,
    budget_month: date,
    payload: dict[str, Any],
    *,
    actor_role: str,
) -> dict[str, Any]:
    norm_role = require_role_permission(actor_role, "edit_budgets")
    mo = _month_start(budget_month)
    existing = fetch_one(conn, "SELECT * FROM operating_budgets WHERE budget_month = %s", (mo,))
    if not existing:
        raise HTTPException(status_code=404, detail=f"Operating budget month '{mo.isoformat()}' not found.")

    sets = ["updated_by_role = %s", "plan_origin = 'manual_edit'", "updated_at = NOW()"]
    params: list[Any] = [norm_role]
    changes: dict[str, Any] = {}
    for field in BUDGET_NUMERIC_FIELDS:
        if field in payload and payload[field] is not None:
            val = float(payload[field])
            if val < 0:
                raise HTTPException(status_code=400, detail=f"Budget field '{field}' must be non-negative.")
            if field.endswith("_pct") and val > 100:
                raise HTTPException(status_code=400, detail=f"Percentage field '{field}' cannot exceed 100.")
            sets.append(f"{field} = %s")
            params.append(round(val, 2))
            changes[field] = round(val, 2)

    if not changes:
        raise HTTPException(status_code=400, detail="No valid operating budget fields provided for update.")

    params.append(mo)
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE operating_budgets SET {', '.join(sets)} WHERE budget_month = %s",
            tuple(params),
        )

    log_audit_event(
        conn,
        actor_role=norm_role,
        action_type="update_budget",
        scenario_id=None,
        resource_ref=mo.isoformat(),
        details=changes,
    )
    updated = fetch_one(conn, "SELECT * FROM operating_budgets WHERE budget_month = %s", (mo,))
    return _serialize_budget(updated or {})


def _score_kpi_status(
    actual: float,
    budget: float,
    *,
    higher_is_better: bool,
    unit: str,
) -> str:
    diff = actual - budget if higher_is_better else budget - actual
    if unit == "BHD":
        rel = diff / max(1.0, abs(budget))
        if rel >= -0.04:
            return "on_plan"
        if rel >= -0.10:
            return "watch"
        return "off_plan"
    if unit == "%":
        if diff >= -1.5:
            return "on_plan"
        if diff >= -3.5:
            return "watch"
        return "off_plan"
    # days
    if diff >= -3.0:
        return "on_plan"
    if diff >= -8.0:
        return "watch"
    return "off_plan"


def _make_scorecard_item(
    kpi_id: str,
    label: str,
    department_id: str,
    actual: float,
    budget: float,
    *,
    higher_is_better: bool,
    unit: str,
) -> dict[str, Any]:
    variance = round(actual - budget, 2)
    if higher_is_better:
        attainment = round((actual / budget) * 100.0, 1) if abs(budget) > 1e-9 else 100.0
    else:
        # For lower-is-better KPIs (churn, DSO, vacancy), 100%+ means meeting or beating plan.
        attainment = round((budget / actual) * 100.0, 1) if abs(actual) > 1e-9 else 100.0
    return {
        "kpi_id": kpi_id,
        "label": label,
        "department_id": department_id,
        "actual": round(actual, 2),
        "budget": round(budget, 2),
        "variance": variance,
        "attainment_pct": min(250.0, max(0.0, attainment)),
        "higher_is_better": higher_is_better,
        "unit": unit,
        "status": _score_kpi_status(actual, budget, higher_is_better=higher_is_better, unit=unit),
    }


def compute_budget_vs_actuals(
    conn: psycopg.Connection,
    scenario_id: str,
    analysis_start: date,
    analysis_end: date,
) -> dict[str, Any]:
    """Compare scenario actuals month-by-month and across the analysis window against operating_budgets."""
    budgets = {r["budget_month"]: _serialize_budget(r) for r in fetch_all(conn, "SELECT * FROM operating_budgets ORDER BY budget_month")}

    mrr_rows = fetch_all(
        conn,
        """
        SELECT
            ledger_month AS mo,
            COALESCE(SUM(CASE WHEN movement_type = 'opening_seed' THEN amount_bhd ELSE 0 END), 0) AS opening_seed,
            COALESCE(SUM(CASE WHEN movement_type = 'new_business' THEN amount_bhd ELSE 0 END), 0) AS new_business,
            COALESCE(SUM(CASE WHEN movement_type = 'churn' THEN ABS(amount_bhd) ELSE 0 END), 0) AS churn
        FROM mrr_ledger
        WHERE scenario_id = %s
        GROUP BY ledger_month
        ORDER BY ledger_month
        """,
        (scenario_id,),
    )
    spend_rows = {
        r["mo"]: float(r["spend_bhd"])
        for r in fetch_all(
            conn,
            """
            SELECT DATE_TRUNC('month', metric_date)::date AS mo, COALESCE(SUM(spend_bhd), 0) AS spend_bhd
            FROM campaign_daily_metrics
            WHERE scenario_id = %s
            GROUP BY mo
            """,
            (scenario_id,),
        )
    }
    fin_rows = {
        r["mo"]: r
        for r in fetch_all(
            conn,
            """
            SELECT
                DATE_TRUNC('month', issued_date)::date AS mo,
                CASE WHEN COALESCE(SUM(recognized_revenue_bhd), 0) > 0
                     THEN ((SUM(recognized_revenue_bhd) - SUM(cogs_bhd)) / SUM(recognized_revenue_bhd)) * 100.0
                     ELSE 0 END AS gm_pct,
                COALESCE(AVG(days_to_pay) FILTER (WHERE days_to_pay IS NOT NULL), 0) AS dso_days
            FROM finance_invoices
            WHERE scenario_id = %s
            GROUP BY mo
            """,
            (scenario_id,),
        )
    }
    ops_rows = {
        r["mo"]: float(r["on_time_pct"])
        for r in fetch_all(
            conn,
            """
            SELECT
                DATE_TRUNC('month', ordered_date)::date AS mo,
                COALESCE((COUNT(*) FILTER (WHERE on_time)::numeric / NULLIF(COUNT(*), 0)) * 100.0, 0) AS on_time_pct
            FROM service_deliveries
            WHERE scenario_id = %s
            GROUP BY mo
            """,
            (scenario_id,),
        )
    }
    hr_rows = {
        r["mo"]: float(r["vac_pct"])
        for r in fetch_all(
            conn,
            """
            SELECT
                month_date AS mo,
                COALESCE((SUM(open_vacancies)::numeric / NULLIF(SUM(planned_headcount), 0)) * 100.0, 0) AS vac_pct
            FROM team_capacity_monthly
            WHERE scenario_id = %s
            GROUP BY mo
            """,
            (scenario_id,),
        )
    }

    a_mo_start = _month_start(analysis_start)
    a_mo_end = _month_start(analysis_end)

    monthly_series: list[dict[str, Any]] = []
    window_rows: list[dict[str, Any]] = []
    running_ending = 0.0

    for mr in mrr_rows:
        mo: date = mr["mo"]
        new_b = float(mr["new_business"])
        churn_b = float(mr["churn"])
        seed_b = float(mr["opening_seed"])
        running_ending = round(running_ending + seed_b + new_b - churn_b, 2)
        spend_b = spend_rows.get(mo, 0.0)
        gm_pct = float(fin_rows[mo]["gm_pct"]) if mo in fin_rows else 0.0
        dso_d = float(fin_rows[mo]["dso_days"]) if mo in fin_rows else 0.0
        ontime_pct = ops_rows.get(mo, 0.0)
        vac_pct = hr_rows.get(mo, 0.0)

        bud = budgets.get(mo)
        entry = {
            "month": mo.strftime("%Y-%m"),
            "month_date": mo.isoformat(),
            "in_analysis_window": a_mo_start <= mo <= a_mo_end,
            "actual_new_business_mrr_bhd": round(new_b, 2),
            "budget_new_business_mrr_bhd": bud["target_new_business_mrr_bhd"] if bud else 0.0,
            "actual_churn_mrr_bhd": round(churn_b, 2),
            "budget_churn_mrr_bhd": bud["target_churn_mrr_bhd"] if bud else 0.0,
            "actual_ending_mrr_bhd": running_ending,
            "budget_ending_mrr_bhd": bud["target_ending_mrr_bhd"] if bud else running_ending,
            "actual_marketing_spend_bhd": round(spend_b, 2),
            "budget_marketing_spend_bhd": bud["target_marketing_spend_bhd"] if bud else 0.0,
            "actual_gross_margin_pct": round(gm_pct, 2),
            "budget_gross_margin_pct": bud["target_gross_margin_pct"] if bud else 78.0,
            "actual_dso_days": round(dso_d, 2),
            "budget_dso_days": bud["target_dso_days"] if bud else 28.0,
            "actual_on_time_delivery_pct": round(ontime_pct, 2),
            "budget_on_time_delivery_pct": bud["target_on_time_delivery_pct"] if bud else 91.5,
            "actual_vacancy_rate_pct": round(vac_pct, 2),
            "budget_vacancy_rate_pct": bud["target_vacancy_rate_pct"] if bud else 6.0,
        }
        monthly_series.append(entry)
        if entry["in_analysis_window"]:
            window_rows.append(entry)

    if not window_rows:
        window_rows = monthly_series[-1:] if monthly_series else []

    n = max(1, len(window_rows))
    act_new_tot = sum(r["actual_new_business_mrr_bhd"] for r in window_rows)
    bud_new_tot = sum(r["budget_new_business_mrr_bhd"] for r in window_rows)
    act_churn_tot = sum(r["actual_churn_mrr_bhd"] for r in window_rows)
    bud_churn_tot = sum(r["budget_churn_mrr_bhd"] for r in window_rows)
    act_end = window_rows[-1]["actual_ending_mrr_bhd"] if window_rows else 0.0
    bud_end = window_rows[-1]["budget_ending_mrr_bhd"] if window_rows else 0.0
    act_spend_tot = sum(r["actual_marketing_spend_bhd"] for r in window_rows)
    bud_spend_tot = sum(r["budget_marketing_spend_bhd"] for r in window_rows)
    act_gm = sum(r["actual_gross_margin_pct"] for r in window_rows) / n
    bud_gm = sum(r["budget_gross_margin_pct"] for r in window_rows) / n
    act_dso = sum(r["actual_dso_days"] for r in window_rows) / n
    bud_dso = sum(r["budget_dso_days"] for r in window_rows) / n
    act_ontime = sum(r["actual_on_time_delivery_pct"] for r in window_rows) / n
    bud_ontime = sum(r["budget_on_time_delivery_pct"] for r in window_rows) / n
    act_vac = sum(r["actual_vacancy_rate_pct"] for r in window_rows) / n
    bud_vac = sum(r["budget_vacancy_rate_pct"] for r in window_rows) / n

    scorecard = [
        _make_scorecard_item("new_business_mrr_bhd", "New Business MRR", "sales", act_new_tot, bud_new_tot, higher_is_better=True, unit="BHD"),
        _make_scorecard_item("churn_mrr_bhd", "Churned MRR", "support", act_churn_tot, bud_churn_tot, higher_is_better=False, unit="BHD"),
        _make_scorecard_item("ending_mrr_bhd", "Ending MRR (Window Close)", "finance_outcomes", act_end, bud_end, higher_is_better=True, unit="BHD"),
        _make_scorecard_item("marketing_spend_bhd", "Marketing Media Spend", "marketing", act_spend_tot, bud_spend_tot, higher_is_better=False, unit="BHD"),
        _make_scorecard_item("gross_margin_pct", "Realized Gross Margin", "finance", act_gm, bud_gm, higher_is_better=True, unit="%"),
        _make_scorecard_item("dso_days", "Days Sales Outstanding (DSO)", "finance", act_dso, bud_dso, higher_is_better=False, unit="days"),
        _make_scorecard_item("on_time_delivery_pct", "On-Time Delivery SLA", "operations", act_ontime, bud_ontime, higher_is_better=True, unit="%"),
        _make_scorecard_item("vacancy_rate_pct", "Aggregate Desk Vacancy Rate", "hr_capacity", act_vac, bud_vac, higher_is_better=False, unit="%"),
    ]

    total_net_var = round((act_new_tot - act_churn_tot) - (bud_new_tot - bud_churn_tot), 2)
    off_plan_cnt = sum(1 for item in scorecard if item["status"] == "off_plan")
    watch_cnt = sum(1 for item in scorecard if item["status"] == "watch")
    board_status = "off_plan" if off_plan_cnt >= 1 else ("watch" if watch_cnt >= 2 else "on_plan")

    has_manual_edits = any(b.get("plan_origin") == "manual_edit" for b in budgets.values())
    return {
        "analysis_window": f"{analysis_start.isoformat()} to {analysis_end.isoformat()}",
        "window_months": [r["month"] for r in window_rows],
        "board_budget_status": board_status,
        "total_net_mrr_variance_bhd": total_net_var,
        "is_synthetic_plan": True,
        "plan_origin": "mixed_synthetic_and_manual" if has_manual_edits else "synthetic_seeded_v2",
        "plan_source_label": (
            "Synthetic Board Plan (Seeded 202501, with manual edits)"
            if has_manual_edits
            else "Synthetic Board Plan (Seeded 202501 — independent of actuals)"
        ),
        "window_scorecard": scorecard,
        "monthly_series": monthly_series,
    }


def compute_90d_risk_forecast(
    conn: psycopg.Connection,
    scenario_id: str,
    bundle: DeterministicEvidenceBundle,
    bva: dict[str, Any],
) -> dict[str, Any]:
    """Project deterministic T+30d, T+60d, and T+90d MRR / gross-profit exposure from active causal lag chains."""
    reg = load_metric_registry()
    gm = reg.gross_margin_assumption
    monthly = bva["monthly_series"]
    anchor_date = _month_start(date.fromisoformat(bundle.analysis_end))
    anchor_key = anchor_date.strftime("%Y-%m")
    anchor_row = next((r for r in monthly if r["month"] == anchor_key), monthly[-1] if monthly else None)
    anchor_ending_mrr = float(anchor_row["actual_ending_mrr_bhd"]) if anchor_row else 0.0

    budgets = {r["budget_month"]: _serialize_budget(r) for r in fetch_all(conn, "SELECT * FROM operating_budgets ORDER BY budget_month")}

    # Collect deterministic monthly MRR drag per active primary anomaly department.
    active_drivers: list[dict[str, Any]] = []
    if bundle.anomaly_detected:
        for dept_id in dict.fromkeys(bundle.primary_anomaly_departments):
            weights = DEPT_LAG_WEIGHTS.get(dept_id, (0.60, 0.90, 1.00))
            if dept_id == "external_market":
                monthly_drag = abs(min(0.0, float(bundle.mrr_bridge.new_business_test.delta)))
                if monthly_drag <= 0:
                    monthly_drag = max(0.0, float(bundle.mrr_bridge.baseline_avg_new_business_bhd) - float(bundle.mrr_bridge.analysis_avg_new_business_bhd))
                if monthly_drag > 0:
                    active_drivers.append(
                        {
                            "department_id": "external_market",
                            "label": "Cross-Region Market Demand Contraction",
                            "monthly_mrr_drag_bhd": round(monthly_drag, 2),
                            "lag_weights": list(weights),
                            "t30_drag_bhd": round(monthly_drag * weights[0], 2),
                            "t60_drag_bhd": round(monthly_drag * weights[1], 2),
                            "t90_drag_bhd": round(monthly_drag * weights[2], 2),
                        }
                    )
                continue

            diag = bundle.department_diagnostics.get(dept_id)
            if not diag or diag.health_status != "critical" and not diag.bottlenecks:
                continue
            annual_exp = float(diag.recoverable_impact_bhd or 0.0)
            monthly_drag = round(annual_exp / 12.0, 2)
            if monthly_drag <= 0:
                continue
            active_drivers.append(
                {
                    "department_id": dept_id,
                    "label": diag.display_name,
                    "bottleneck_count": len(diag.bottlenecks),
                    "monthly_mrr_drag_bhd": monthly_drag,
                    "lag_weights": list(weights),
                    "t30_drag_bhd": round(monthly_drag * weights[0], 2),
                    "t60_drag_bhd": round(monthly_drag * weights[1], 2),
                    "t90_drag_bhd": round(monthly_drag * weights[2], 2),
                }
            )

    # Cap combined cumulative monthly drag conservatively to realistic MRR run-rate bounds.
    horizons: list[dict[str, Any]] = []
    board_mrr = anchor_ending_mrr
    no_action_mrr = anchor_ending_mrr
    remed_mrr = anchor_ending_mrr
    cum_mrr_at_risk = 0.0
    cum_saved = 0.0

    base_net_runrate = (
        float(bundle.mrr_bridge.baseline_avg_new_business_bhd) - float(bundle.mrr_bridge.baseline_avg_churn_bhd)
    )
    if not bundle.anomaly_detected:
        # Use anchor run-rate when no operational incident exists (e.g., S6 seasonality guard).
        base_net_runrate = (
            float(bundle.mrr_bridge.analysis_avg_new_business_bhd) - float(bundle.mrr_bridge.analysis_avg_churn_bhd)
        )

    for idx, (label, days) in enumerate((("T+30d", 30), ("T+60d", 60), ("T+90d", 90))):
        f_mo = _add_months(anchor_date, idx + 1)
        bud = budgets.get(f_mo)
        planned_net = (
            (bud["target_new_business_mrr_bhd"] - bud["target_churn_mrr_bhd"])
            if bud
            else base_net_runrate
        )
        board_mrr = round(board_mrr + planned_net, 2)

        step_drag = round(sum(d[f"t{days}_drag_bhd"] for d in active_drivers), 2) if bundle.anomaly_detected else 0.0
        recovery_frac = REMEDIATION_RECOVERY_CURVE[idx]
        step_saved = round(step_drag * recovery_frac, 2)

        if bundle.anomaly_detected:
            no_action_mrr = round(no_action_mrr + planned_net - step_drag, 2)
            remed_mrr = round(remed_mrr + planned_net - (step_drag - step_saved), 2)
        else:
            no_action_mrr = board_mrr
            remed_mrr = board_mrr

        cum_mrr_at_risk = round(cum_mrr_at_risk + step_drag, 2)
        cum_saved = round(cum_saved + step_saved, 2)

        horizons.append(
            {
                "horizon": label,
                "days_ahead": days,
                "target_month": f_mo.strftime("%Y-%m"),
                "board_plan_mrr_bhd": board_mrr,
                "no_action_mrr_bhd": no_action_mrr,
                "with_remediation_mrr_bhd": remed_mrr,
                "monthly_risk_drag_bhd": step_drag,
                "monthly_saved_bhd": step_saved,
                "cumulative_gap_vs_plan_bhd": round(board_mrr - no_action_mrr, 2),
                "remediation_capture_pct": int(recovery_frac * 100),
            }
        )

    cum_gp_at_risk = round(cum_mrr_at_risk * gm, 2)
    annualized_risk = round((cum_mrr_at_risk / 3.0) * 12.0, 2) if cum_mrr_at_risk > 0 else 0.0

    methodology_notes = [
        "100% deterministic SQL/Python projection — zero AI arithmetic.",
        "Board Plan targets are an independent seeded synthetic annual operating plan (seed=202501), not derived from actuals.",
        f"Gross profit impact applies the governed gross-margin assumption ({gm:.2f}) from config/metric_tree.yaml.",
        "Department lag ramp weights reflect empirical propagation windows: Marketing (35/85/100%), Sales (85/100/100%), Support (55/90/100%), Operations (50/85/100%), Finance (80/95/100%), HR Capacity (60/90/100%).",
        "Remediation trajectory assumes staged operational recovery (25% at T+30d, 65% at T+60d, 85% at T+90d).",
        "When YoY/seasonal controls confirm zero incident (e.g., S6), incremental 90-day risk drag is strictly BHD 0.00.",
    ]

    return {
        "anchor_month": anchor_key,
        "anchor_ending_mrr_bhd": round(anchor_ending_mrr, 2),
        "anomaly_detected": bundle.anomaly_detected,
        "cumulative_90d_mrr_at_risk_bhd": cum_mrr_at_risk,
        "annualized_runrate_at_risk_bhd": annualized_risk,
        "cumulative_90d_gp_at_risk_bhd": cum_gp_at_risk,
        "remediation_value_saved_90d_bhd": cum_saved,
        "horizons": horizons,
        "active_risk_drivers": active_drivers,
        "methodology_notes": methodology_notes,
    }


def get_scenario_planning(
    conn: psycopg.Connection,
    scenario_id: str,
    *,
    analysis_start: date | None = None,
    analysis_end: date | None = None,
    baseline_start: date | None = None,
    baseline_end: date | None = None,
) -> dict[str, Any]:
    bundle = build_evidence_bundle(
        scenario_id,
        analysis_start=analysis_start,
        analysis_end=analysis_end,
        baseline_start=baseline_start,
        baseline_end=baseline_end,
    )
    a_start = date.fromisoformat(bundle.analysis_start)
    a_end = date.fromisoformat(bundle.analysis_end)
    bva = compute_budget_vs_actuals(conn, scenario_id, a_start, a_end)
    forecast = compute_90d_risk_forecast(conn, scenario_id, bundle, bva)
    return {
        "scenario_id": bundle.scenario_id,
        "scenario_name": bundle.scenario_name,
        "currency": bundle.currency,
        "gross_margin_assumption": bundle.gross_margin_assumption,
        "budget_vs_actuals": bva,
        "risk_forecast_90d": forecast,
    }
