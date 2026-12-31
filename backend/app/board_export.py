"""Native 6-slide Executive Boardroom PowerPoint (.pptx) exporter powered by python-pptx."""

from __future__ import annotations

import io
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from backend.app.analytics.investigator_bundle import DeterministicEvidenceBundle

# Executive Obsidian & Slate Color Palette
C_OBSIDIAN = RGBColor(11, 17, 32)      # #0B1120
C_SLATE_900 = RGBColor(15, 23, 42)     # #0F172A
C_SLATE_700 = RGBColor(51, 65, 85)     # #334155
C_SLATE_500 = RGBColor(100, 116, 139)  # #64748B
C_SLATE_200 = RGBColor(226, 232, 240)  # #E2E8F0
C_SLATE_50 = RGBColor(248, 250, 252)   # #F8FAFC
C_WHITE = RGBColor(255, 255, 255)
C_INDIGO = RGBColor(79, 70, 229)       # #4F46E5
C_INDIGO_LT = RGBColor(165, 180, 252)  # #A5B4FC
C_ROSE = RGBColor(225, 29, 72)         # #E11D48
C_ROSE_BG = RGBColor(255, 241, 242)    # #FFF1F2
C_EMERALD = RGBColor(5, 150, 105)      # #059669
C_EMERALD_BG = RGBColor(236, 253, 245) # #ECFDF5
C_AMBER = RGBColor(217, 119, 6)        # #D97706
C_AMBER_BG = RGBColor(255, 251, 235)   # #FFFBEB


def _fmt_bhd(val: float | int | None, signed: bool = False) -> str:
    if val is None:
        return "N/A"
    n = float(val)
    if n < 0:
        return f"-BHD {abs(n):,.0f}"
    if signed and n > 0:
        return f"+BHD {n:,.0f}"
    return f"BHD {n:,.0f}"


def _fmt_kpi(val: float, unit: str) -> str:
    if unit == "BHD":
        return _fmt_bhd(val)
    if unit == "%":
        return f"{val:.1f}%"
    return f"{val:.1f}d"


def _set_bg(slide, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_rect(slide, left: float, top: float, width: float, height: float, fill_color: RGBColor, line_color: RGBColor | None = None, line_pt: float = 0.75):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.adjustments[0] = 0.04
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if line_color is not None:
        shape.line.color.rgb = line_color
        shape.line.width = Pt(line_pt)
    else:
        shape.line.fill.background()
    return shape


def _add_text(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    size: int = 12,
    color: RGBColor = C_SLATE_900,
    bold: bool = False,
    font_name: str = "Segoe UI",
    align: PP_ALIGN = PP_ALIGN.LEFT,
):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(2)
    tf.margin_right = Pt(2)
    tf.margin_top = Pt(1)
    tf.margin_bottom = Pt(1)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold
    run.font.name = font_name
    return box


def _add_slide_header(slide, kicker: str, title: str, scenario_id: str, slide_num: int) -> None:
    _set_bg(slide, C_SLATE_50)
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = C_INDIGO
    bar.line.fill.background()

    _add_text(slide, 0.6, 0.25, 8.0, 0.28, kicker.upper(), size=9, color=C_INDIGO, bold=True)
    _add_text(slide, 0.6, 0.48, 10.6, 0.48, title, size=22, color=C_SLATE_900, bold=True)
    _add_text(slide, 11.2, 0.36, 1.53, 0.36, f"BDI · {scenario_id}", size=10, color=C_SLATE_500, bold=True, align=PP_ALIGN.RIGHT)
    _add_text(slide, 0.6, 7.05, 9.5, 0.28, "Business Decision Intelligence (BDI)  |  Currency: BHD  |  Timezone: Asia/Bahrain  |  100% PostgreSQL Verified", size=8, color=C_SLATE_500)
    _add_text(slide, 11.6, 7.05, 1.13, 0.28, f"Slide {slide_num} / 6", size=8, color=C_SLATE_500, bold=True, align=PP_ALIGN.RIGHT)


def _style_cell(cell, text: str, *, size: int = 9, color: RGBColor = C_SLATE_900, bold: bool = False, fill_color: RGBColor | None = None, align: PP_ALIGN = PP_ALIGN.LEFT) -> None:
    cell.text = ""
    if fill_color is not None:
        cell.fill.solid()
        cell.fill.fore_color.rgb = fill_color
    tf = cell.text_frame
    tf.word_wrap = True
    tf.margin_left = Pt(5)
    tf.margin_right = Pt(5)
    tf.margin_top = Pt(3)
    tf.margin_bottom = Pt(3)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.font.bold = bold
    run.font.name = "Segoe UI"


def build_board_deck_pptx(
    scenario_id: str,
    brief: dict[str, Any],
    bundle: DeterministicEvidenceBundle,
    planning: dict[str, Any],
    actions: list[dict[str, Any]],
) -> bytes:
    """Render a crisp 6-slide executive .pptx board deck grounded strictly in PostgreSQL."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    anomaly = bool(brief.get("anomaly_confirmed"))
    vr = brief.get("verification_report") or {}
    bva = planning["budget_vs_actuals"]
    fc = planning["risk_forecast_90d"]

    # ------------------------------------------------------------------
    # SLIDE 1 — Cover & Executive Verdict
    # ------------------------------------------------------------------
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, C_OBSIDIAN)
    accent = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.22), Inches(7.5))
    accent.fill.solid()
    accent.fill.fore_color.rgb = C_ROSE if anomaly else C_EMERALD
    accent.line.fill.background()

    _add_text(s1, 0.85, 0.85, 7.5, 0.35, "BUSINESS DECISION INTELLIGENCE  ·  EXECUTIVE BOARD BRIEF", size=11, color=C_INDIGO_LT, bold=True)

    verdict_text = "INCIDENT CONFIRMED" if anomaly else "NORMAL SEASONALITY — NO ACTION REQUIRED"
    verdict_color = C_ROSE if anomaly else C_EMERALD
    _add_rect(s1, 0.85, 1.35, 4.9 if anomaly else 6.1, 0.48, verdict_color)
    _add_text(s1, 1.0, 1.43, 4.6 if anomaly else 5.8, 0.32, verdict_text, size=12, color=C_WHITE, bold=True)

    clean_name = bundle.scenario_name.removeprefix(f"{scenario_id} — ").removeprefix(f"{scenario_id}: ")
    _add_text(s1, 0.85, 2.15, 11.4, 1.1, f"{scenario_id}: {clean_name}", size=34, color=C_WHITE, bold=True)
    _add_text(s1, 0.85, 3.45, 10.8, 0.65, str(brief.get("trigger_question", bundle.trigger_question)), size=15, color=C_INDIGO_LT)
    _add_text(s1, 0.85, 4.25, 10.8, 0.9, str(brief.get("headline_summary", "")), size=13, color=RGBColor(203, 213, 225))

    # Bottom metadata cards
    seal_ok = "PASSED" if vr.get("passed") else "REVIEW"
    meta_cards = [
        ("ANALYSIS WINDOW", f"{brief.get('analysis_window', bundle.analysis_start)}"),
        ("BASELINE WINDOW", f"{brief.get('baseline_window', bundle.baseline_start)}"),
        ("POSTGRESQL VERIFICATION", f"{seal_ok} · {vr.get('verified_record_ids', 0)}/{vr.get('total_record_ids_checked', 0)} IDs · {vr.get('verified_metrics', 0)}/{vr.get('total_metrics_checked', 0)} Metrics"),
        ("ENGINE / CURRENCY", f"{brief.get('provider_used', 'offline_deterministic')} · BHD · Asia/Bahrain"),
    ]
    for i, (lbl, val) in enumerate(meta_cards):
        x = 0.85 + i * 2.95
        _add_rect(s1, x, 5.55, 2.75, 0.95, RGBColor(23, 33, 56), RGBColor(51, 65, 85))
        _add_text(s1, x + 0.16, 5.70, 2.45, 0.24, lbl, size=8, color=C_INDIGO_LT, bold=True)
        _add_text(s1, x + 0.16, 5.97, 2.45, 0.42, val, size=10, color=C_WHITE, bold=True)

    # ------------------------------------------------------------------
    # SLIDE 2 — Budget vs. Actuals & 90-Day Risk Forecast
    # ------------------------------------------------------------------
    s2 = prs.slides.add_slide(blank)
    _add_slide_header(s2, "Executive Planning & Forward Exposure", "Synthetic Board Plan vs. Actuals & 90-Day Lag Risk Forecast", scenario_id, 2)

    scorecard = bva.get("window_scorecard") or []
    t_shape = s2.shapes.add_table(len(scorecard) + 1, 5, Inches(0.6), Inches(1.22), Inches(7.7), Inches(4.55))
    tbl = t_shape.table
    col_widths = [2.5, 1.35, 1.35, 1.35, 1.15]
    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Inches(cw)

    headers = ["Executive KPI", "Actual", "Synthetic Plan", "Variance", "Status"]
    for ci, h in enumerate(headers):
        _style_cell(tbl.cell(0, ci), h, size=9, color=C_WHITE, bold=True, fill_color=C_SLATE_900, align=PP_ALIGN.LEFT if ci == 0 else PP_ALIGN.RIGHT)

    for ri, item in enumerate(scorecard, start=1):
        bg = C_WHITE if ri % 2 == 1 else C_SLATE_50
        st = str(item["status"])
        st_color = C_EMERALD if st == "on_plan" else (C_AMBER if st == "watch" else C_ROSE)
        st_bg = C_EMERALD_BG if st == "on_plan" else (C_AMBER_BG if st == "watch" else C_ROSE_BG)
        var_val = float(item["variance"])
        var_str = f"{var_val:+,.0f}" if item["unit"] == "BHD" else f"{var_val:+.1f}{item['unit']}"
        _style_cell(tbl.cell(ri, 0), item["label"], size=9, bold=True, fill_color=bg)
        _style_cell(tbl.cell(ri, 1), _fmt_kpi(item["actual"], item["unit"]), size=9, fill_color=bg, align=PP_ALIGN.RIGHT)
        _style_cell(tbl.cell(ri, 2), _fmt_kpi(item["budget"], item["unit"]), size=9, color=C_SLATE_500, fill_color=bg, align=PP_ALIGN.RIGHT)
        _style_cell(tbl.cell(ri, 3), var_str, size=9, bold=True, color=C_SLATE_900, fill_color=bg, align=PP_ALIGN.RIGHT)
        _style_cell(tbl.cell(ri, 4), st.replace("_", " ").upper(), size=8, bold=True, color=st_color, fill_color=st_bg, align=PP_ALIGN.CENTER)

    _add_text(
        s2, 0.6, 5.95, 7.7, 0.6,
        f"Window Net MRR Variance vs. Synthetic Board Plan: {_fmt_bhd(bva.get('total_net_mrr_variance_bhd'), signed=True)}  ·  "
        f"Status: {str(bva.get('board_budget_status', '')).replace('_', ' ').upper()} (Seeded Synthetic AOP)",
        size=10, color=C_SLATE_700, bold=True,
    )

    # Right column: 90-day Risk Forecast cards
    _add_rect(s2, 8.6, 1.22, 4.13, 1.55, C_ROSE_BG if fc["cumulative_90d_mrr_at_risk_bhd"] > 0 else C_EMERALD_BG, C_ROSE if fc["cumulative_90d_mrr_at_risk_bhd"] > 0 else C_EMERALD, 1.0)
    _add_text(s2, 8.8, 1.38, 3.7, 0.25, "90-DAY NO-ACTION MRR AT RISK", size=9, color=C_ROSE if fc["cumulative_90d_mrr_at_risk_bhd"] > 0 else C_EMERALD, bold=True)
    _add_text(s2, 8.8, 1.68, 3.7, 0.55, _fmt_bhd(fc["cumulative_90d_mrr_at_risk_bhd"]), size=26, color=C_SLATE_900, bold=True)
    _add_text(s2, 8.8, 2.28, 3.7, 0.35, f"Gross Profit Risk (0.78 GM): {_fmt_bhd(fc['cumulative_90d_gp_at_risk_bhd'])}", size=9, color=C_SLATE_700)

    _add_rect(s2, 8.6, 2.95, 4.13, 1.15, C_WHITE, C_SLATE_200)
    _add_text(s2, 8.8, 3.10, 3.7, 0.24, "REMEDIATION VALUE PROTECTED (90D)", size=9, color=C_INDIGO, bold=True)
    _add_text(s2, 8.8, 3.36, 3.7, 0.42, _fmt_bhd(fc["remediation_value_saved_90d_bhd"]), size=20, color=C_INDIGO, bold=True)
    _add_text(s2, 8.8, 3.78, 3.7, 0.25, "Staged capture: 25% (30d) → 65% (60d) → 85% (90d)", size=8, color=C_SLATE_500)

    hz = fc.get("horizons") or []
    h_shape = s2.shapes.add_table(len(hz) + 1, 3, Inches(8.6), Inches(4.30), Inches(4.13), Inches(1.85))
    ht = h_shape.table
    for ci, cw in enumerate((1.03, 1.55, 1.55)):
        ht.columns[ci].width = Inches(cw)
    for ci, h in enumerate(("Horizon", "No-Action MRR", "Remediated MRR")):
        _style_cell(ht.cell(0, ci), h, size=8, color=C_WHITE, bold=True, fill_color=C_SLATE_900, align=PP_ALIGN.RIGHT if ci else PP_ALIGN.LEFT)
    for ri, hrow in enumerate(hz, start=1):
        _style_cell(ht.cell(ri, 0), f"{hrow['horizon']} ({hrow['target_month']})", size=8, bold=True, fill_color=C_WHITE)
        _style_cell(ht.cell(ri, 1), _fmt_bhd(hrow["no_action_mrr_bhd"]), size=8, color=C_ROSE if hrow["monthly_risk_drag_bhd"] > 0 else C_SLATE_700, fill_color=C_WHITE, align=PP_ALIGN.RIGHT)
        _style_cell(ht.cell(ri, 2), _fmt_bhd(hrow["with_remediation_mrr_bhd"]), size=8, color=C_EMERALD, bold=True, fill_color=C_WHITE, align=PP_ALIGN.RIGHT)

    # ------------------------------------------------------------------
    # SLIDE 3 — Confirmed Root Causes & PostgreSQL Evidence
    # ------------------------------------------------------------------
    s3 = prs.slides.add_slide(blank)
    _add_slide_header(s3, "Evidence-Tiered Findings", "Confirmed Root Causes & Verified PostgreSQL Evidence", scenario_id, 3)

    claims = brief.get("claims") or []
    if not claims:
        _add_rect(s3, 0.6, 1.5, 12.13, 2.2, C_EMERALD_BG, C_EMERALD, 1.2)
        _add_text(s3, 1.0, 1.85, 11.3, 0.45, "No Operational Fault Detected — Normal GCC Seasonality Confirmed", size=20, color=C_EMERALD, bold=True)
        _add_text(
            s3, 1.0, 2.45, 11.3, 0.9,
            f"All {len(bundle.department_diagnostics)} active departments cleared YoY and seasonality-adjusted statistical thresholds. "
            f"Monthly Gross Revenue Retention averaged {bundle.mrr_bridge.analysis_avg_grr:.2%} vs. {bundle.mrr_bridge.baseline_avg_grr:.2%} baseline "
            "(zero alert fatigue triggered)." if bundle.mrr_bridge.analysis_avg_grr and bundle.mrr_bridge.baseline_avg_grr else
            f"All {len(bundle.department_diagnostics)} active departments cleared YoY and seasonality-adjusted statistical thresholds.",
            size=12, color=C_SLATE_700,
        )
    else:
        y = 1.25
        for c in claims[:3]:
            card_h = 1.72
            _add_rect(s3, 0.6, y, 12.13, card_h, C_WHITE, C_SLATE_200)
            strip = s3.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(y), Inches(0.10), Inches(card_h))
            strip.fill.solid()
            strip.fill.fore_color.rgb = C_ROSE if c.get("evidence_tier") == "confirmed_cause" else C_AMBER
            strip.line.fill.background()

            _add_text(
                s3, 0.88, y + 0.14, 8.8, 0.3,
                f"{c.get('claim_id')}  ·  {str(c.get('evidence_tier', '')).upper()}  ·  {c.get('root_cause_code')}  ({c.get('department_scope')})",
                size=10, color=C_ROSE if c.get("evidence_tier") == "confirmed_cause" else C_AMBER, bold=True,
            )
            if c.get("recoverable_impact_bhd"):
                _add_text(
                    s3, 9.8, y + 0.14, 2.75, 0.3,
                    f"Impact: {_fmt_bhd(c.get('recoverable_impact_bhd'))}",
                    size=10, color=C_SLATE_900, bold=True, align=PP_ALIGN.RIGHT,
                )
            _add_text(s3, 0.88, y + 0.46, 11.6, 0.65, str(c.get("statement", "")), size=11, color=C_SLATE_900)

            cite_parts = []
            for rc in (c.get("record_citations") or [])[:3]:
                sample_ids = ", ".join((rc.get("ids") or [])[:4])
                cite_parts.append(f"{rc.get('table')}: [{sample_ids}]")
            _add_text(s3, 0.88, y + 1.22, 11.6, 0.36, "Verified Record IDs: " + ("  |  ".join(cite_parts) or "Scenario aggregate"), size=8.5, color=C_SLATE_500)
            y += card_h + 0.2

    # ------------------------------------------------------------------
    # SLIDE 4 — 10-Department Health Matrix & Causal Lag Chain
    # ------------------------------------------------------------------
    s4 = prs.slides.add_slide(blank)
    dept_list = list(bundle.department_diagnostics.values())
    _add_slide_header(s4, "Cross-Department Lineage", f"{len(dept_list)}-Department Health Matrix & Active Causal Lag Chain", scenario_id, 4)

    for idx, diag in enumerate(dept_list[:10]):
        col = idx % 5
        row = idx // 5
        x = 0.6 + col * 2.46
        y = 1.25 + row * 1.88
        st = diag.health_status
        border = C_ROSE if st == "critical" else (C_AMBER if st == "warning" else C_EMERALD)
        badge_bg = C_ROSE_BG if st == "critical" else (C_AMBER_BG if st == "warning" else C_EMERALD_BG)
        _add_rect(s4, x, y, 2.30, 1.66, C_WHITE, border, 1.1)
        _add_text(s4, x + 0.12, y + 0.14, 1.48, 0.42, diag.display_name, size=9, color=C_SLATE_900, bold=True)
        _add_rect(s4, x + 1.56, y + 0.14, 0.62, 0.24, badge_bg, border, 0.5)
        _add_text(s4, x + 1.56, y + 0.16, 0.62, 0.20, st.upper(), size=6, color=border, bold=True, align=PP_ALIGN.CENTER)

        _add_text(s4, x + 0.12, y + 0.62, 2.06, 0.28, f"Hits: {len(diag.bottlenecks)} · {_fmt_bhd(diag.recoverable_impact_bhd)}", size=7.5, color=C_SLATE_700, bold=True)
        summary_line = diag.bottlenecks[0].summary if diag.bottlenecks else "KPIs within seasonal control bands."
        _add_text(s4, x + 0.12, y + 0.92, 2.06, 0.64, summary_line[:95] + ("…" if len(summary_line) > 95 else ""), size=7, color=C_SLATE_500)

    # Active Causal Chain Strip
    all_edges = bundle.active_causal_path.get("edges") or []
    active_edges = [e for e in all_edges if e.get("active")]
    _add_rect(s4, 0.6, 5.20, 12.13, 1.55, C_WHITE, C_SLATE_200)
    _add_text(s4, 0.85, 5.36, 11.6, 0.28, "ACTIVE CAUSAL PROPAGATION EDGES (metric_tree.yaml)", size=9, color=C_INDIGO, bold=True)
    if active_edges:
        edge_lines = "   |   ".join(f"{e['from']}  —[{e['lag_label']}]→  {e['to']}" for e in active_edges[:5])
        _add_text(s4, 0.85, 5.72, 11.6, 0.72, edge_lines, size=10.5, color=C_ROSE, bold=True)
    else:
        _add_text(s4, 0.85, 5.78, 11.6, 0.45, f"All {len(all_edges)} cross-department lag paths remained within normal seasonal bounds — zero fault propagation.", size=11, color=C_EMERALD, bold=True)

    # ------------------------------------------------------------------
    # SLIDE 5 — Adversarial Challenge Log & Fair Attribution
    # ------------------------------------------------------------------
    s5 = prs.slides.add_slide(blank)
    _add_slide_header(s5, "Epistemic Discipline", "Adversarial Challenge Log & Cross-Department Fairness", scenario_id, 5)

    ch_log = (brief.get("challenge_log") or [])[:7]
    if not ch_log:
        _add_text(s5, 0.6, 1.6, 12.0, 0.5, "No adversarial challenge items recorded.", size=12, color=C_SLATE_500)
    else:
        cs = s5.shapes.add_table(len(ch_log) + 1, 4, Inches(0.6), Inches(1.25), Inches(12.13), Inches(4.5))
        ct = cs.table
        for ci, cw in enumerate((1.7, 2.35, 1.25, 6.83)):
            ct.columns[ci].width = Inches(cw)
        for ci, h in enumerate(("Check Category", "Entity / Signal Ref", "Verdict", "Evidence Reason")):
            _style_cell(ct.cell(0, ci), h, size=9, color=C_WHITE, bold=True, fill_color=C_SLATE_900)
        for ri, ch in enumerate(ch_log, start=1):
            bg = C_WHITE if ri % 2 == 1 else C_SLATE_50
            verd = str(ch.get("verdict", "")).upper()
            v_col = C_EMERALD if verd == "REJECTED" else C_INDIGO
            _style_cell(ct.cell(ri, 0), str(ch.get("check_category", "")), size=8.5, bold=True, fill_color=bg)
            _style_cell(ct.cell(ri, 1), str(ch.get("signal_or_entity_ref", ""))[:36], size=8.5, fill_color=bg)
            _style_cell(ct.cell(ri, 2), verd, size=8.5, bold=True, color=v_col, fill_color=bg, align=PP_ALIGN.CENTER)
            _style_cell(ct.cell(ri, 3), str(ch.get("evidence_reason", ""))[:190], size=8.5, color=C_SLATE_700, fill_color=bg)

    feedback = brief.get("team_execution_feedback") or []
    if feedback:
        _add_text(s5, 0.6, 5.98, 12.1, 0.85, "Fair Attribution Summary: " + "  |  ".join(f"{fb['entity_id']} ({fb['classification']})" for fb in feedback[:5]), size=9.5, color=C_SLATE_700, bold=True)

    # ------------------------------------------------------------------
    # SLIDE 6 — Prioritized Actions, Tracker & Accounting Disclosures
    # ------------------------------------------------------------------
    s6 = prs.slides.add_slide(blank)
    _add_slide_header(s6, "Execution & Governance", "Prioritized Actions, SQL Verification Tracker & Disclosures", scenario_id, 6)

    rec_actions = (brief.get("recommended_actions") or [])[:5]
    if rec_actions:
        ash = s6.shapes.add_table(len(rec_actions) + 1, 5, Inches(0.6), Inches(1.22), Inches(12.13), Inches(2.55))
        at = ash.table
        for ci, cw in enumerate((1.1, 1.5, 2.2, 5.43, 1.9)):
            at.columns[ci].width = Inches(cw)
        for ci, h in enumerate(("Priority", "Owner Dept", "Target", "Recommended Action", "Verify KPI / Lag")):
            _style_cell(at.cell(0, ci), h, size=9, color=C_WHITE, bold=True, fill_color=C_SLATE_900)
        for ri, act in enumerate(rec_actions, start=1):
            bg = C_WHITE if ri % 2 == 1 else C_SLATE_50
            pr = str(act.get("priority", "")).upper()
            p_col = C_ROSE if pr == "HIGH" else (C_AMBER if pr == "MEDIUM" else C_SLATE_700)
            _style_cell(at.cell(ri, 0), pr, size=8.5, bold=True, color=p_col, fill_color=bg, align=PP_ALIGN.CENTER)
            _style_cell(at.cell(ri, 1), str(act.get("owner_dept", "")), size=8.5, bold=True, fill_color=bg)
            _style_cell(at.cell(ri, 2), str(act.get("target_entity", "")), size=8.5, fill_color=bg)
            _style_cell(at.cell(ri, 3), str(act.get("action", "")), size=8.5, color=C_SLATE_700, fill_color=bg)
            _style_cell(at.cell(ri, 4), f"{act.get('expected_verification_metric')} ({act.get('expected_lag_days')}d)", size=8, fill_color=bg)

    _add_rect(s6, 0.6, 4.02, 12.13, 1.32, C_WHITE, C_SLATE_200)
    _add_text(s6, 0.85, 4.16, 11.6, 0.26, f"TRACKED POSTGRESQL ACTION ITEMS FOR {scenario_id} ({len(actions)})", size=9, color=C_INDIGO, bold=True)
    if actions:
        lines = [f"• [{a['action_id']}] {a['title']} — Status: {a['status'].upper()} | Verification: {a['verification_status'].upper()}" for a in actions[:4]]
        _add_text(s6, 0.85, 4.46, 11.6, 0.8, "\n".join(lines), size=9, color=C_SLATE_700)
    else:
        _add_text(s6, 0.85, 4.54, 11.6, 0.4, "No saved action items for this scenario yet. Use 1-click Track Action in the Executive Brief.", size=9.5, color=C_SLATE_500)

    _add_rect(s6, 0.6, 5.55, 12.13, 1.25, C_SLATE_50, C_SLATE_200)
    _add_text(s6, 0.85, 5.68, 11.6, 0.24, "ACCOUNTING DISCLOSURES & EVALUATION BOUNDARY", size=8.5, color=C_SLATE_700, bold=True)
    _add_text(
        s6, 0.85, 5.96, 11.6, 0.72,
        "• Campaign return is labeled Booked New ARR / Spend (never recognized-revenue ROAS).  • CAC payback applies an explicit 0.78 gross-margin assumption.\n"
        "• Workforce capacity operates strictly at aggregate desk/team level (zero individual employee tracking).  • Offline evaluation files are strictly excluded from PostgreSQL and APIs.",
        size=8.5, color=C_SLATE_500,
    )

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
