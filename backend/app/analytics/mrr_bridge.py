"""Monthly MRR bridge / waterfall calculator from mrr_ledger."""

from __future__ import annotations

import calendar
from datetime import date

import psycopg
from pydantic import BaseModel

from backend.app.analytics.anomaly_detector import StatTestResult, robust_z_score
from backend.app.analytics.db import fetch_all


class MonthlyMrrRow(BaseModel):
    month: str
    starting_mrr_bhd: float
    opening_seed_bhd: float
    new_business_mrr_bhd: float
    churn_mrr_bhd: float
    net_mrr_change_bhd: float
    ending_mrr_bhd: float
    gross_revenue_retention: float | None


class MrrBridgeSummary(BaseModel):
    monthly_waterfall: list[MonthlyMrrRow]
    analysis_avg_new_business_bhd: float
    baseline_avg_new_business_bhd: float
    new_business_mean_delta_bhd: float = 0.0
    new_business_test: StatTestResult
    analysis_avg_churn_bhd: float
    baseline_avg_churn_bhd: float
    churn_mean_delta_bhd: float = 0.0
    churn_test: StatTestResult
    analysis_avg_grr: float | None = None
    baseline_avg_grr: float | None = None
    grr_test: StatTestResult
    analysis_net_change_bhd: float
    baseline_net_change_bhd: float
    lagged_mrr_months: list[MonthlyMrrRow]


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def compute_mrr_bridge(
    conn: psycopg.Connection,
    scenario_id: str,
    analysis_start: date,
    analysis_end: date,
    baseline_start: date,
    baseline_end: date,
) -> MrrBridgeSummary:
    rows = fetch_all(
        conn,
        """
        SELECT
            ledger_month,
            COALESCE(SUM(CASE WHEN movement_type = 'opening_seed' THEN amount_bhd ELSE 0 END), 0) AS opening_seed,
            COALESCE(SUM(CASE WHEN movement_type = 'recurring' THEN amount_bhd ELSE 0 END), 0) AS recurring,
            COALESCE(SUM(CASE WHEN movement_type = 'new_business' THEN amount_bhd ELSE 0 END), 0) AS new_business,
            COALESCE(SUM(CASE WHEN movement_type = 'churn' THEN ABS(amount_bhd) ELSE 0 END), 0) AS churn
        FROM mrr_ledger
        WHERE scenario_id = %s
        GROUP BY ledger_month
        ORDER BY ledger_month
        """,
        (scenario_id,),
    )

    waterfall: list[MonthlyMrrRow] = []
    running_mrr = 0.0
    for r in rows:
        m_date: date = r["ledger_month"]
        opening_seed = float(r["opening_seed"])
        new_biz = float(r["new_business"])
        churn = float(r["churn"])
        starting = running_mrr + opening_seed
        net_change = new_biz - churn
        ending = starting + net_change
        grr = (1.0 - (churn / starting)) if starting > 0 else None
        waterfall.append(
            MonthlyMrrRow(
                month=m_date.strftime("%Y-%m"),
                starting_mrr_bhd=round(starting, 2),
                opening_seed_bhd=round(opening_seed, 2),
                new_business_mrr_bhd=round(new_biz, 2),
                churn_mrr_bhd=round(churn, 2),
                net_mrr_change_bhd=round(net_change, 2),
                ending_mrr_bhd=round(ending, 2),
                gross_revenue_retention=round(grr, 4) if grr is not None else None,
            )
        )
        running_mrr = ending

    a_months = {m.strftime("%Y-%m") for m in _iter_month_starts(analysis_start, analysis_end)}
    b_months = {m.strftime("%Y-%m") for m in _iter_month_starts(baseline_start, baseline_end)}
    lag_start = _add_months(_month_start(analysis_end), 1)
    lag_end = _add_months(_month_start(analysis_end), 2)
    lag_months = {m.strftime("%Y-%m") for m in _iter_month_starts(lag_start, lag_end)}

    a_rows = [w for w in waterfall if w.month in a_months]
    b_rows = [w for w in waterfall if w.month in b_months]
    lag_rows = [w for w in waterfall if w.month in lag_months]

    a_new = sum(w.new_business_mrr_bhd for w in a_rows) / max(1, len(a_rows))
    b_new_series = [w.new_business_mrr_bhd for w in b_rows]
    b_new = sum(b_new_series) / max(1, len(b_new_series))

    a_churn = sum(w.churn_mrr_bhd for w in a_rows) / max(1, len(a_rows))
    b_churn_series = [w.churn_mrr_bhd for w in b_rows]
    b_churn = sum(b_churn_series) / max(1, len(b_churn_series))

    a_net = sum(w.net_mrr_change_bhd for w in a_rows)
    b_net = sum(w.net_mrr_change_bhd for w in b_rows)

    new_test = robust_z_score(
        a_new,
        b_new_series,
        test_type="yoy_robust_z" if analysis_start.month == baseline_start.month else "robust_z",
        floor=800.0,
        min_abs_delta=2000.0,
        min_rel_delta=0.18,
        sample_size_current=len(a_rows),
        min_baseline_points=2,
        note="Robust z-test uses baseline median/MAD; displayed KPI delta uses mean difference (new_business_mean_delta_bhd).",
    )
    churn_test = robust_z_score(
        a_churn,
        b_churn_series,
        test_type="yoy_robust_z" if analysis_start.month == baseline_start.month else "robust_z",
        floor=500.0,
        min_abs_delta=1500.0,
        min_rel_delta=0.35,
        sample_size_current=len(a_rows),
        min_baseline_points=2,
        note="Robust z-test uses baseline median/MAD; displayed KPI delta uses mean difference (churn_mean_delta_bhd).",
    )

    a_grr_series = [w.gross_revenue_retention for w in a_rows if w.gross_revenue_retention is not None]
    b_grr_series = [w.gross_revenue_retention for w in b_rows if w.gross_revenue_retention is not None]
    a_grr = (sum(a_grr_series) / len(a_grr_series)) if a_grr_series else None
    b_grr = (sum(b_grr_series) / len(b_grr_series)) if b_grr_series else None
    grr_test = robust_z_score(
        a_grr if a_grr is not None else 1.0,
        b_grr_series,
        test_type="yoy_robust_z" if analysis_start.month == baseline_start.month else "robust_z",
        floor=0.005,
        min_abs_delta=0.02,
        min_rel_delta=0.02,
        min_rel_scale_pct=0.005,
        sample_size_current=len(a_grr_series),
        min_baseline_points=2,
        note="Monthly average gross revenue retention (1 - churn/starting MRR).",
    )

    a_new_r = round(a_new, 2)
    b_new_r = round(b_new, 2)
    a_churn_r = round(a_churn, 2)
    b_churn_r = round(b_churn, 2)

    return MrrBridgeSummary(
        monthly_waterfall=waterfall,
        analysis_avg_new_business_bhd=a_new_r,
        baseline_avg_new_business_bhd=b_new_r,
        new_business_mean_delta_bhd=round(a_new_r - b_new_r, 2),
        new_business_test=new_test,
        analysis_avg_churn_bhd=a_churn_r,
        baseline_avg_churn_bhd=b_churn_r,
        churn_mean_delta_bhd=round(a_churn_r - b_churn_r, 2),
        churn_test=churn_test,
        analysis_avg_grr=round(a_grr, 4) if a_grr is not None else None,
        baseline_avg_grr=round(b_grr, 4) if b_grr is not None else None,
        grr_test=grr_test,
        analysis_net_change_bhd=round(a_net, 2),
        baseline_net_change_bhd=round(b_net, 2),
        lagged_mrr_months=lag_rows,
    )


def _iter_month_starts(start: date, end: date) -> list[date]:
    cur = _month_start(start)
    out: list[date] = []
    while cur <= _month_start(end):
        out.append(cur)
        cur = _add_months(cur, 1)
    return out
