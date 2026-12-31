"""Guardrailed deterministic What-If Financial Simulator (zero AI arithmetic)."""

from __future__ import annotations

from datetime import date
from typing import Any

from backend.app.analytics.investigator_bundle import build_evidence_bundle
from backend.app.analytics.metrics_registry import load_metric_registry


def run_simulation(
    scenario_id: str,
    sim_type: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    """Compute exact SQL-anchored sensitivity projections for manager trade-off decisions."""
    bundle = build_evidence_bundle(scenario_id)
    reg = load_metric_registry()
    gm_const = reg.gross_margin_assumption
    window_days = max(
        1,
        (date.fromisoformat(bundle.analysis_end) - date.fromisoformat(bundle.analysis_start)).days + 1,
    )

    fin_kpis = bundle.department_diagnostics.get("finance").summary_kpis if "finance" in bundle.department_diagnostics else {}
    mkt_kpis = bundle.department_diagnostics.get("marketing").summary_kpis if "marketing" in bundle.department_diagnostics else {}
    sls_kpis = bundle.department_diagnostics.get("sales").summary_kpis if "sales" in bundle.department_diagnostics else {}
    ops_kpis = bundle.department_diagnostics.get("operations").summary_kpis if "operations" in bundle.department_diagnostics else {}
    hr_kpis = bundle.department_diagnostics.get("hr_capacity").summary_kpis if "hr_capacity" in bundle.department_diagnostics else {}

    base_arr = max(0.0, float(sls_kpis.get("booked_new_arr_bhd") or 0.0))
    base_gm_pct = float(fin_kpis.get("gross_margin_pct") if fin_kpis.get("gross_margin_pct") is not None else gm_const * 100.0)
    base_disc_pct = float(fin_kpis.get("avg_discount_pct") if fin_kpis.get("avg_discount_pct") is not None else 8.5)
    base_spend = max(0.0, float(mkt_kpis.get("spend_bhd") or 0.0))

    if sim_type == "pricing_discount":
        added_disc_pp = float(params.get("discount_pct", 10.0))
        win_lift_pp = float(params.get("win_rate_lift_pp", 6.0))
        base_win = max(0.01, float(sls_kpis.get("overall_win_rate") or 0.36))

        sim_win = min(0.85, base_win + (win_lift_pp / 100.0))
        volume_mult = sim_win / base_win
        base_list_arr = base_arr / max(0.40, 1.0 - base_disc_pct / 100.0)
        cogs_ratio = max(0.12, (1.0 - base_gm_pct / 100.0) * (1.0 - base_disc_pct / 100.0))

        eff_disc = min(50.0, base_disc_pct + added_disc_pp)
        sim_arr = base_list_arr * volume_mult * (1.0 - eff_disc / 100.0)
        sim_cogs = base_list_arr * volume_mult * cogs_ratio
        base_gp = base_arr - (base_list_arr * cogs_ratio)
        sim_gp = sim_arr - sim_cogs
        sim_gm_pct = (sim_gp / max(1.0, sim_arr)) * 100.0 if sim_arr > 0 else 0.0

        base_cac_payback = round(base_spend / (base_arr / 12.0 * (base_gm_pct / 100.0)), 1) if (base_arr > 0 and base_gm_pct > 0) else None
        sim_cac_payback = round(base_spend / (sim_arr / 12.0 * (sim_gm_pct / 100.0)), 1) if (sim_arr > 0 and sim_gm_pct > 0) else None

        # Breakeven win-rate lift to maintain baseline gross profit dollars.
        new_unit_gp_ratio = max(0.05, (1.0 - eff_disc / 100.0) - cogs_ratio)
        base_unit_gp_ratio = max(0.05, (1.0 - base_disc_pct / 100.0) - cogs_ratio)
        be_mult = base_unit_gp_ratio / new_unit_gp_ratio
        be_win_lift_pp = (be_mult - 1.0) * base_win * 100.0

        return {
            "scenario_id": scenario_id,
            "sim_type": sim_type,
            "currency": "BHD",
            "window_days": window_days,
            "baseline_metrics": {
                "booked_new_arr_bhd": round(base_arr, 2),
                "effective_discount_pct": round(base_disc_pct, 2),
                "gross_margin_pct": round(base_gm_pct, 2),
                "gross_profit_bhd": round(base_gp, 2),
                "cac_payback_months": base_cac_payback,
            },
            "simulated_metrics": {
                "booked_new_arr_bhd": round(sim_arr, 2),
                "effective_discount_pct": round(eff_disc, 2),
                "gross_margin_pct": round(sim_gm_pct, 2),
                "gross_profit_bhd": round(sim_gp, 2),
                "net_gross_profit_delta_bhd": round(sim_gp - base_gp, 2),
                "cac_payback_months": sim_cac_payback,
                "breakeven_win_rate_lift_pp": round(be_win_lift_pp, 2),
            },
            "chart_series": {
                "labels": ["Booked New ARR", "Gross Profit"],
                "baseline": [round(base_arr, 2), round(base_gp, 2)],
                "simulated": [round(sim_arr, 2), round(sim_gp, 2)],
            },
            "assumptions": [
                {"name": "Simulated Win-Rate Cap", "value": "85.0%", "source": "Illustrative upper bound"},
                {"name": "Effective Discount Cap", "value": "50.0%", "source": "Deal-desk hard ceiling"},
                {"name": "Minimum COGS Ratio", "value": "12.0% of list price", "source": "Model floor"},
                {"name": "Minimum Unit GP Ratio", "value": "5.0%", "source": "Breakeven division guard"},
                {"name": "Fallback Gross Margin", "value": f"{gm_const * 100:.1f}%", "source": "config/metric_tree.yaml (used only if finance KPI missing)"},
            ],
            "formula_disclosures": [
                f"Anchored to live PostgreSQL {scenario_id} baseline Booked New ARR (BHD {base_arr:,.0f}) and Gross Margin ({base_gm_pct:.1f}%).",
                f"Cost-to-serve held constant at {cogs_ratio:.1%} of list price while discounting compresses unit gross margin.",
                "CAC Payback uses period marketing spend divided by simulated monthly gross profit (explicit non-GAAP planning model).",
            ],
        }

    if sim_type == "headcount_capacity":
        target_dept = str(params.get("target_dept", "hr_capacity"))
        added_ftes = max(1, int(params.get("added_ftes", 2)))
        monthly_cost_bhd = float(params.get("monthly_cost_bhd", 1600.0))
        ramp_months = float(params.get("ramp_months", 3.0))

        base_util = float(hr_kpis.get("workload_to_capacity_ratio") or 0.95)
        recoverable_pool = (
            float(bundle.department_diagnostics[target_dept].recoverable_impact_bhd)
            if (target_dept in bundle.department_diagnostics and bundle.department_diagnostics[target_dept].recoverable_impact_bhd > 0)
            else 0.0
        )
        est_base_active = 12.0
        new_util = max(0.55, base_util * (est_base_active / (est_base_active + added_ftes)))
        effective_months_yr1 = max(1.0, 12.0 - ramp_months * 0.5)
        annual_cost = added_ftes * monthly_cost_bhd * 12.0
        capture_ratio = min(0.95, 0.35 * added_ftes)
        yr1_recovered = recoverable_pool * capture_ratio * (effective_months_yr1 / 12.0)
        net_roi_bhd = yr1_recovered - annual_cost
        payback_months = round(annual_cost / (yr1_recovered / 12.0), 1) if yr1_recovered > 0 else None

        return {
            "scenario_id": scenario_id,
            "sim_type": sim_type,
            "currency": "BHD",
            "window_days": window_days,
            "baseline_metrics": {
                "workload_to_capacity_ratio": round(base_util, 3),
                "annual_added_payroll_bhd": 0.0,
                "recoverable_exposure_bhd": round(recoverable_pool, 2),
            },
            "simulated_metrics": {
                "workload_to_capacity_ratio": round(new_util, 3),
                "annual_added_payroll_bhd": round(annual_cost, 2),
                "yr1_recovered_value_bhd": round(yr1_recovered, 2),
                "net_12m_roi_bhd": round(net_roi_bhd, 2),
                "payback_months": payback_months,
            },
            "chart_series": {
                "labels": ["Annual Added Cost", "Year-1 Recovered Value", "Net 12m ROI"],
                "baseline": [0.0, 0.0, 0.0],
                "simulated": [round(annual_cost, 2), round(yr1_recovered, 2), round(net_roi_bhd, 2)],
            },
            "assumptions": [
                {"name": "Estimated Baseline Active Desk Headcount", "value": "12 FTEs", "source": "Assumed scaling denominator"},
                {"name": "Utilization Floor", "value": "0.55x", "source": "Minimum modeled desk load"},
                {"name": "Capture Ratio per Added FTE", "value": "35% (capped at 95%)", "source": "Assumed recovery elasticity"},
                {"name": "Ramp Productivity Drag", "value": "0.5 × ramp_months", "source": "Linear onboarding ramp assumption"},
                {"name": "Recoverable Pool Floor", "value": "BHD 0 (no artificial floor)", "source": f"Actual SQL recoverable impact for {target_dept}"},
            ],
            "formula_disclosures": [
                f"Uses live PostgreSQL recoverable exposure pool for `{target_dept}` (BHD {recoverable_pool:,.0f}, zero artificial floor).",
                f"Accounts for {ramp_months:.1f}-month linear onboarding ramp ({effective_months_yr1:.1f} effective productive months in Year 1).",
                "Payback is omitted (null) when recoverable exposure is BHD 0.",
                "Zero individual employee data modeled — strictly aggregate desk capacity units.",
            ],
        }

    if sim_type == "marketing_reallocation":
        shift_pct = max(5.0, min(80.0, float(params.get("shift_pct", 30.0))))
        base_sql_rate = max(0.0, float(mkt_kpis.get("mql_to_sql_rate") or 0.0))
        base_booked_multiple = max(0.0, float(mkt_kpis.get("booked_new_arr_to_spend") or 0.0))
        shifted_spend = base_spend * 0.25 * (shift_pct / 100.0)
        lift_factor = 1.0 + (shift_pct / 100.0) * 0.22
        base_cost_per_sql = float(mkt_kpis.get("cost_per_sql_bhd") or 0.0)
        sim_cost_per_sql = (base_cost_per_sql / lift_factor) if base_cost_per_sql > 0 else 0.0
        base_sqls = (base_spend / base_cost_per_sql) if base_cost_per_sql > 0 else 0.0
        sim_sqls = base_sqls * lift_factor
        base_booked_arr = base_spend * base_booked_multiple
        sim_booked_arr = base_booked_arr * (1.0 + (shift_pct / 100.0) * 0.18)

        return {
            "scenario_id": scenario_id,
            "sim_type": sim_type,
            "currency": "BHD",
            "window_days": window_days,
            "baseline_metrics": {
                "shifted_spend_bhd": 0.0,
                "projected_sqls": round(base_sqls, 1),
                "cost_per_sql_bhd": round(base_cost_per_sql, 2),
                "booked_new_arr_bhd": round(base_booked_arr, 2),
                "booked_new_arr_to_spend": round(base_booked_multiple, 2),
            },
            "simulated_metrics": {
                "shifted_spend_bhd": round(shifted_spend, 2),
                "projected_sqls": round(sim_sqls, 1),
                "incremental_sqls": round(sim_sqls - base_sqls, 1),
                "cost_per_sql_bhd": round(sim_cost_per_sql, 2),
                "booked_new_arr_bhd": round(sim_booked_arr, 2),
                "booked_new_arr_to_spend": round(sim_booked_arr / base_spend, 2) if base_spend > 0 else 0.0,
            },
            "chart_series": {
                "labels": ["Projected Booked New ARR (BHD)", "Media Spend (BHD)"],
                "baseline": [round(base_booked_arr, 2), round(base_spend, 2)],
                "simulated": [round(sim_booked_arr, 2), round(base_spend, 2)],
            },
            "assumptions": [
                {"name": "Reallocatable Budget Share", "value": "25% of total spend", "source": "Lowest-quartile campaign pool assumption"},
                {"name": "SQL Efficiency Lift Multiplier", "value": "1 + (shift_pct/100) × 0.22", "source": "Assumed reallocation elasticity"},
                {"name": "Booked ARR Lift Multiplier", "value": "1 + (shift_pct/100) × 0.18", "source": "Assumed downstream ARR capture"},
                {"name": "Shift Pct Bounds", "value": "5% – 80%", "source": "Guardrail clamp"},
            ],
            "formula_disclosures": [
                "Label: Booked New ARR / Spend (non-recognized ROAS) — never recognized-revenue ROAS.",
                f"Assumes {shift_pct:.0f}% of lowest-quartile campaign budget (~BHD {shifted_spend:,.0f}) is reallocated into top-performing SQL channels.",
                f"Grounded to live PostgreSQL period spend (BHD {base_spend:,.0f}) and MQL→SQL ({base_sql_rate:.1%}).",
            ],
        }

    # working_capital_ops
    dso_cut_days = max(0.0, float(params.get("dso_reduction_days", 15.0)))
    delay_cut_pct = max(0.0, min(90.0, float(params.get("delay_reduction_pct", 50.0))))
    rec_rev = max(0.0, float(fin_kpis.get("recognized_revenue_bhd") or 0.0))
    daily_rev = rec_rev / window_days
    released_wc_bhd = daily_rev * dso_cut_days
    ops_churn_pool = (
        max(0.0, float(bundle.department_diagnostics["operations"].recoverable_impact_bhd))
        if "operations" in bundle.department_diagnostics
        else 0.0
    )
    prevented_churn_arr_bhd = ops_churn_pool * (delay_cut_pct / 100.0)
    base_dso = float(fin_kpis.get("dso_days") or 0.0)
    base_delay_rate = float(ops_kpis.get("stockout_or_delay_rate") or 0.0)

    return {
        "scenario_id": scenario_id,
        "sim_type": "working_capital_ops",
        "currency": "BHD",
        "window_days": window_days,
        "baseline_metrics": {
            "dso_days": round(base_dso, 1),
            "delay_rate_pct": round(base_delay_rate * 100.0, 1),
            "released_working_capital_bhd": 0.0,
            "prevented_churn_arr_bhd": 0.0,
        },
        "simulated_metrics": {
            "dso_days": round(max(10.0, base_dso - dso_cut_days), 1),
            "delay_rate_pct": round(base_delay_rate * 100.0 * (1.0 - delay_cut_pct / 100.0), 1),
            "released_working_capital_bhd": round(released_wc_bhd, 2),
            "prevented_churn_arr_bhd": round(prevented_churn_arr_bhd, 2),
            "total_cash_and_arr_benefit_bhd": round(released_wc_bhd + prevented_churn_arr_bhd, 2),
        },
        "chart_series": {
            "labels": ["Released Working Capital", "Prevented Churn ARR", "Total Benefit"],
            "baseline": [0.0, 0.0, 0.0],
            "simulated": [
                round(released_wc_bhd, 2),
                round(prevented_churn_arr_bhd, 2),
                round(released_wc_bhd + prevented_churn_arr_bhd, 2),
            ],
        },
        "assumptions": [
            {"name": "Revenue Period Denominator", "value": f"{window_days} actual window days", "source": f"{bundle.analysis_start} to {bundle.analysis_end}"},
            {"name": "Minimum Simulated DSO", "value": "10.0 days", "source": "Collection floor"},
            {"name": "Delay Reduction Elasticity", "value": "1:1 linear with SQL ops churn pool", "source": "Illustrative assumption (0 when no ops anomaly)"},
            {"name": "Ops Churn Pool Fallback", "value": "BHD 0 (no synthetic fallback)", "source": "Actual SQL operations recoverable_impact_bhd"},
        ],
        "formula_disclosures": [
            f"Working capital release = (Period Recognized Revenue / {window_days}d = BHD {daily_rev:,.2f}/day) × {dso_cut_days:.0f} days DSO cut.",
            f"Prevented churn ARR scales live PostgreSQL delayed-delivery churn exposure (BHD {ops_churn_pool:,.0f}) by {delay_cut_pct:.0f}% delay reduction.",
        ],
    }
