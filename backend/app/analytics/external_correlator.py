"""Deterministic market demand analysis, competitor watchlist, and external signal corroborator."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from backend.app.analytics.anomaly_detector import StatTestResult, robust_z_score, two_proportion_z_test
from backend.app.analytics.db import fetch_all


class RegionalMarketCheck(BaseModel):
    region: str
    demand_test: StatTestResult
    search_test: StatTestResult
    is_contracted: bool


class SignalCorroboration(BaseModel):
    signal_id: str
    published_date: str
    signal_scope: str
    signal_type: str
    region: str
    segment: str
    competitor_id: str | None = None
    title: str
    summary: str
    source_name: str
    source_url: str
    is_live_ingested: bool = False
    temporal_precedence: bool
    region_overlap: bool
    segment_overlap: bool
    competitor_crm_mention_delta: float | None = None
    competitor_crm_test: StatTestResult | None = None
    market_index_z_score: float | None = None
    corroboration_status: Literal["corroborated", "weak_partial", "no_overlap"]
    corroboration_reason: str


class ExternalCorroborationReport(BaseModel):
    regional_market_checks: list[RegionalMarketCheck]
    cross_region_demand_shock: bool
    lead_volume_test: StatTestResult
    competitors: list[dict[str, Any]] = Field(default_factory=list)
    signal_assessments: list[SignalCorroboration]
    corroborated_signals: list[SignalCorroboration]
    uncorroborated_signals: list[SignalCorroboration]


def _prior_year_date(d: date) -> date:
    try:
        return date(d.year - 1, d.month, d.day)
    except ValueError:
        return date(d.year - 1, d.month, 28)


def evaluate_external_signals(
    conn: psycopg.Connection,
    scenario_id: str,
    analysis_start: date,
    analysis_end: date,
    baseline_start: date,
    baseline_end: date,
    affected_regions: set[str],
    affected_segments: set[str],
) -> ExternalCorroborationReport:
    """Evaluate market indices, cross-region lead volume, and external signal corroboration."""
    # Check whether prior-year same-calendar-window exists for exact YoY market comparison.
    yoy_start = _prior_year_date(analysis_start)
    yoy_end = _prior_year_date(analysis_end)

    competitors = fetch_all(
        conn,
        """
        SELECT competitor_id, name, primary_regions, target_segments, positioning, is_watched
        FROM competitors
        WHERE scenario_id = %s
        ORDER BY competitor_id
        """,
        (scenario_id,),
    )

    regional_checks: list[RegionalMarketCheck] = []
    contracted_regions = 0
    all_z_scores: list[float] = []
    for reg in ("BH", "SA", "AE"):
        curr_row = fetch_all(
            conn,
            """
            SELECT metric_date, demand_index, sector_search_index, seasonal_factor
            FROM market_daily_metrics
            WHERE scenario_id = %s AND region = %s AND metric_date BETWEEN %s AND %s
            ORDER BY metric_date
            """,
            (scenario_id, reg, analysis_start, analysis_end),
        )
        yoy_rows = fetch_all(
            conn,
            """
            SELECT metric_date, demand_index, sector_search_index, seasonal_factor
            FROM market_daily_metrics
            WHERE scenario_id = %s AND region = %s AND metric_date BETWEEN %s AND %s
            ORDER BY metric_date
            """,
            (scenario_id, reg, yoy_start, yoy_end),
        )
        use_yoy = len(yoy_rows) >= max(20, int(len(curr_row) * 0.8)) and len(curr_row) > 0
        if not curr_row:
            empty_note = f"No market_daily_metrics rows found for {reg} in analysis window."
            dem_test = StatTestResult(
                test_type="yoy_robust_z",
                current_value=0.0,
                baseline_value=0.0,
                delta=0.0,
                delta_pct=None,
                z_score=None,
                p_value=1.0,
                is_significant=False,
                direction="flat",
                sample_size_current=0,
                sample_size_baseline=len(yoy_rows),
                low_sample_warning=True,
                note=empty_note,
            )
            sea_test = dem_test.model_copy(deep=True)
            is_contracted = False
        else:
            if use_yoy:
                base_rows = yoy_rows
                curr_dem = sum(float(r["demand_index"]) for r in curr_row) / len(curr_row)
                curr_sea = sum(float(r["sector_search_index"]) for r in curr_row) / len(curr_row)
                base_dem_vals = [float(r["demand_index"]) for r in base_rows]
                base_sea_vals = [float(r["sector_search_index"]) for r in base_rows]
                test_kind: Literal["yoy_robust_z", "seasonal_robust_z"] = "yoy_robust_z"
                note = "Compared against same calendar window in prior year (YoY)."
            else:
                base_rows = fetch_all(
                    conn,
                    """
                    SELECT metric_date, demand_index, sector_search_index, seasonal_factor
                    FROM market_daily_metrics
                    WHERE scenario_id = %s AND region = %s AND metric_date BETWEEN %s AND %s
                    ORDER BY metric_date
                    """,
                    (scenario_id, reg, baseline_start, baseline_end),
                )
                curr_dem = sum(float(r["demand_index"]) / float(r["seasonal_factor"]) for r in curr_row) / len(curr_row)
                curr_sea = sum(float(r["sector_search_index"]) / float(r["seasonal_factor"]) for r in curr_row) / len(curr_row)
                base_dem_vals = [float(r["demand_index"]) / float(r["seasonal_factor"]) for r in base_rows]
                base_sea_vals = [float(r["sector_search_index"]) / float(r["seasonal_factor"]) for r in base_rows]
                test_kind = "seasonal_robust_z"
                note = "Seasonality-adjusted demand index (divided by seasonal_factor)."

            dem_test = robust_z_score(
                curr_dem,
                base_dem_vals,
                test_type=test_kind,
                floor=2.0,
                min_abs_delta=10.0,
                min_rel_delta=0.12,
                sample_size_current=len(curr_row),
                note=note,
            )
            sea_test = robust_z_score(
                curr_sea,
                base_sea_vals,
                test_type=test_kind,
                floor=2.0,
                min_abs_delta=10.0,
                min_rel_delta=0.12,
                sample_size_current=len(curr_row),
                note=note,
            )
            is_contracted = (
                dem_test.is_significant
                and dem_test.direction == "lower"
                and sea_test.is_significant
                and sea_test.direction == "lower"
            )
        if is_contracted:
            contracted_regions += 1
        if dem_test.z_score is not None:
            all_z_scores.append(dem_test.z_score)

        regional_checks.append(
            RegionalMarketCheck(
                region=reg,
                demand_test=dem_test,
                search_test=sea_test,
                is_contracted=is_contracted,
            )
        )

    cross_region_shock = contracted_regions >= 2
    avg_market_z = round(sum(all_z_scores) / len(all_z_scores), 3) if all_z_scores else None

    # Cross-region lead volume comparison (YoY when available, else seasonal-adjusted daily leads).
    curr_daily_leads = fetch_all(
        conn,
        """
        SELECT d::date AS metric_date, COUNT(l.lead_id) AS cnt
        FROM GENERATE_SERIES(%s::date, %s::date, INTERVAL '1 day') AS d
        LEFT JOIN leads l
          ON l.scenario_id = %s
         AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date = d::date
        GROUP BY d::date
        ORDER BY d::date
        """,
        (analysis_start, analysis_end, scenario_id),
    )
    has_yoy_leads = fetch_all(
        conn,
        """
        SELECT COUNT(*) AS cnt
        FROM leads
        WHERE scenario_id = %s
          AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
        """,
        (scenario_id, yoy_start, yoy_end),
    )
    use_yoy_leads = int(has_yoy_leads[0]["cnt"]) > 50
    lead_base_start = yoy_start if use_yoy_leads else baseline_start
    lead_base_end = yoy_end if use_yoy_leads else baseline_end
    base_daily_leads = fetch_all(
        conn,
        """
        SELECT d::date AS metric_date, COUNT(l.lead_id) AS cnt
        FROM GENERATE_SERIES(%s::date, %s::date, INTERVAL '1 day') AS d
        LEFT JOIN leads l
          ON l.scenario_id = %s
         AND (l.created_at AT TIME ZONE 'Asia/Bahrain')::date = d::date
        GROUP BY d::date
        ORDER BY d::date
        """,
        (lead_base_start, lead_base_end, scenario_id),
    )
    curr_total_leads = sum(int(r["cnt"]) for r in curr_daily_leads)
    base_total_leads_scaled = (
        sum(int(r["cnt"]) for r in base_daily_leads)
        * (len(curr_daily_leads) / max(1, len(base_daily_leads)))
    )
    # Build weekly totals for low-noise robust z test.
    def _chunk_means(rows: list[dict[str, Any]], chunk: int = 7) -> list[float]:
        out: list[float] = []
        for i in range(0, len(rows), chunk):
            part = rows[i : i + chunk]
            if len(part) >= 5:
                out.append(sum(int(r["cnt"]) for r in part) / len(part))
        return out

    curr_daily_mean = curr_total_leads / max(1, len(curr_daily_leads))
    base_weekly = _chunk_means(base_daily_leads)
    has_market_data = any(not rc.demand_test.low_sample_warning for rc in regional_checks)
    if curr_total_leads == 0 and not has_market_data:
        lead_volume_test = StatTestResult(
            test_type="yoy_robust_z" if use_yoy_leads else "seasonal_robust_z",
            current_value=0.0,
            baseline_value=0.0,
            delta=0.0,
            delta_pct=None,
            z_score=None,
            p_value=1.0,
            is_significant=False,
            direction="flat",
            sample_size_current=0,
            sample_size_baseline=len(base_weekly),
            low_sample_warning=True,
            note="No lead or market records found in analysis window.",
        )
    else:
        lead_volume_test = robust_z_score(
            curr_daily_mean,
            base_weekly,
            test_type="yoy_robust_z" if use_yoy_leads else "seasonal_robust_z",
            floor=0.8,
            min_abs_delta=2.0,
            min_rel_delta=0.14,
            sample_size_current=len(curr_daily_leads),
            note=(
                f"Daily leads mean (total={curr_total_leads} vs scaled baseline={round(base_total_leads_scaled, 1)}, "
                f"delta={round(curr_total_leads - base_total_leads_scaled, 1)} leads)."
            ),
        )

    # Evaluate every active external signal within [analysis_start - 30d, analysis_end].
    sig_start = analysis_start - timedelta(days=30)
    raw_signals = fetch_all(
        conn,
        """
        SELECT
            signal_id, published_date, signal_scope, signal_type,
            region, segment, competitor_id, title, summary,
            source_name, source_url, is_live_ingested
        FROM external_signals
        WHERE scenario_id = %s
          AND published_date BETWEEN %s AND %s
        ORDER BY published_date, signal_id
        """,
        (scenario_id, sig_start, analysis_end),
    )

    assessments: list[SignalCorroboration] = []
    for sig in raw_signals:
        pub: date = sig["published_date"]
        s_reg: str = sig["region"]
        s_seg: str = sig["segment"]
        s_comp: str | None = sig["competitor_id"] or None
        s_scope: str = sig["signal_scope"]
        s_type: str = sig["signal_type"]

        temporal_ok = sig_start <= pub <= analysis_end

        if s_scope == "competitor_move":
            reg_ok = (s_reg in affected_regions) or (s_reg in ("GCC", "GLOBAL") and len(affected_regions) >= 2)
            seg_ok = (s_seg in affected_segments) or (s_seg == "ALL" and len(affected_segments) >= 2)
            crm_test: StatTestResult | None = None
            crm_delta: float | None = None

            if s_comp:
                scope_reg = None if s_reg in ("GCC", "GLOBAL") else s_reg
                scope_seg = None if s_seg == "ALL" else s_seg
                crm_test = _competitor_crm_test(
                    conn,
                    scenario_id,
                    s_comp,
                    scope_reg,
                    scope_seg,
                    analysis_start,
                    analysis_end,
                    baseline_start,
                    baseline_end,
                )
                crm_delta = crm_test.delta

            if (
                temporal_ok
                and reg_ok
                and seg_ok
                and crm_test is not None
                and crm_test.is_significant
                and crm_test.direction == "higher"
            ):
                status: Literal["corroborated", "weak_partial", "no_overlap"] = "corroborated"
                reason = (
                    f"Matches affected scope ({s_reg} / {s_seg}) and timing ({pub.isoformat()}); "
                    f"CRM lost-deal mentions for {s_comp} surged from {crm_test.baseline_value:.1%} "
                    f"to {crm_test.current_value:.1%} (z={crm_test.z_score})."
                )
            elif reg_ok and seg_ok and crm_test is not None and (crm_delta or 0.0) > 0.05:
                status = "weak_partial"
                reason = (
                    f"Scope overlaps ({s_reg} / {s_seg}) with mild CRM movement, "
                    "but does not clear statistical corroboration thresholds."
                )
            else:
                status = "no_overlap"
                reasons: list[str] = []
                if not reg_ok:
                    reasons.append(f"region mismatch (signal={s_reg}, affected={sorted(affected_regions) or ['none']})")
                if not seg_ok:
                    reasons.append(f"segment mismatch (signal={s_seg}, affected={sorted(affected_segments) or ['none']})")
                if crm_test is not None and not (crm_test.is_significant and crm_test.direction == "higher"):
                    reasons.append(
                        f"no significant CRM mention surge for {s_comp} "
                        f"({crm_test.baseline_value:.1%} -> {crm_test.current_value:.1%}, p={crm_test.p_value})"
                    )
                reason = "Rejected: " + "; ".join(reasons or ["uncorroborated timing or scope"]) + "."
        else:
            # local_gcc_macro or global_macro
            reg_ok = cross_region_shock if s_reg in ("GCC", "GLOBAL") else (s_reg in affected_regions and cross_region_shock)
            seg_ok = cross_region_shock if s_seg == "ALL" else (s_seg in affected_segments and cross_region_shock)
            crm_test = None
            crm_delta = None
            if (
                temporal_ok
                and s_type in ("macro_demand", "industry_index")
                and cross_region_shock
                and lead_volume_test.is_significant
                and lead_volume_test.direction == "lower"
            ):
                status = "corroborated"
                reason = (
                    f"Macro demand signal ({pub.isoformat()}) is corroborated by multi-region "
                    f"market index contraction ({contracted_regions}/3 regions, avg z={avg_market_z}) "
                    f"and lead volume drop (z={lead_volume_test.z_score})."
                )
            else:
                status = "no_overlap"
                reason = (
                    "Rejected: macro headline lacks corroborating cross-region demand index contraction "
                    f"(contracted_regions={contracted_regions}/3, lead_z={lead_volume_test.z_score})."
                )

        assessments.append(
            SignalCorroboration(
                signal_id=sig["signal_id"],
                published_date=pub.isoformat(),
                signal_scope=s_scope,
                signal_type=s_type,
                region=s_reg,
                segment=s_seg,
                competitor_id=s_comp,
                title=sig["title"],
                summary=sig["summary"],
                source_name=sig["source_name"],
                source_url=sig["source_url"],
                is_live_ingested=bool(sig["is_live_ingested"]),
                temporal_precedence=temporal_ok,
                region_overlap=reg_ok,
                segment_overlap=seg_ok,
                competitor_crm_mention_delta=crm_delta,
                competitor_crm_test=crm_test,
                market_index_z_score=avg_market_z,
                corroboration_status=status,
                corroboration_reason=reason,
            )
        )

    return ExternalCorroborationReport(
        regional_market_checks=regional_checks,
        cross_region_demand_shock=cross_region_shock,
        lead_volume_test=lead_volume_test,
        competitors=competitors,
        signal_assessments=assessments,
        corroborated_signals=[s for s in assessments if s.corroboration_status == "corroborated"],
        uncorroborated_signals=[s for s in assessments if s.corroboration_status != "corroborated"],
    )


def _competitor_crm_test(
    conn: psycopg.Connection,
    scenario_id: str,
    competitor_id: str,
    region: str | None,
    segment: str | None,
    analysis_start: date,
    analysis_end: date,
    baseline_start: date,
    baseline_end: date,
) -> StatTestResult:
    def _counts(w_start: date, w_end: date) -> tuple[int, int]:
        where = [
            "scenario_id = %s",
            "outcome = 'lost'",
            "(closed_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s",
        ]
        params: list[Any] = [scenario_id, w_start, w_end]
        if region:
            where.append("region = %s")
            params.append(region)
        if segment:
            where.append("segment = %s")
            params.append(segment)
        row = fetch_all(
            conn,
            f"""
            SELECT
                COUNT(*) AS lost_total,
                SUM(CASE WHEN competitor_id = %s THEN 1 ELSE 0 END) AS comp_mentions
            FROM opportunities
            WHERE {' AND '.join(where)}
            """,
            tuple([competitor_id] + params),
        )[0]
        return int(row["comp_mentions"] or 0), int(row["lost_total"] or 0)

    c_num, c_den = _counts(analysis_start, analysis_end)
    b_num, b_den = _counts(baseline_start, baseline_end)
    return two_proportion_z_test(
        c_num,
        c_den,
        b_num,
        b_den,
        alpha=0.01,
        min_abs_delta=0.15,
        min_rel_delta=0.50,
        min_n=15,
        note=f"Share of lost opportunities citing {competitor_id} in CRM.",
    )
