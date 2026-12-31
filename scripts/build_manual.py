"""Build the 8-page A4 Business Decision Intelligence (BDI) User Manual PDF.

Renders styled HTML/CSS (with inline SVG diagrams and live screenshots from
docs/screenshots/) to docs/BDI_User_Manual.pdf using headless Google Chrome.
Temporary HTML is written outside the repository (system temp directory by
default, or --html-out).
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent.parent
SCREENSHOTS_DIR = REPO_ROOT / "docs" / "screenshots"
DEFAULT_PDF_OUT = REPO_ROOT / "docs" / "BDI_User_Manual.pdf"

CHROME_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)


def _file_uri(path: Path) -> str:
    posix = path.resolve().as_posix()
    if re.match(r"^[A-Za-z]:/", posix):
        return "file:///" + quote(posix, safe="/:")
    return "file://" + quote(posix, safe="/")


def _find_browser(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if not p.exists():
            raise FileNotFoundError(f"Browser executable not found: {p}")
        return p
    for cand in CHROME_CANDIDATES:
        if cand.exists():
            return cand
    raise FileNotFoundError(
        "No headless Chromium browser found (checked Chrome and Edge default paths)."
    )


def _count_pdf_pages(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    # Count PDF page objects: "/Type /Page" excluding "/Type /Pages".
    matches = re.findall(rb"/Type\s*/Page(?!s)\b", data)
    return len(matches)


def _img(name: str) -> str:
    path = SCREENSHOTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Missing required screenshot: {path}")
    return _file_uri(path)


def build_html() -> str:
    s01 = _img("01_executive_brief.png")
    s02 = _img("02_causal_graph_and_evidence.png")
    s03 = _img("03_seasonality_guard_s6.png")
    s04 = _img("04_explorer_product_s10.png")
    s05 = _img("05_command_planning_forecast.png")
    s06 = _img("06_command_governance_digest.png")
    s07 = _img("07_benchmark_ablation.png")
    s08 = _img("08_case_ai_drawer.png")
    s09 = _img("09_explorer_product_charts.png")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>Business Decision Intelligence (BDI) — User Manual</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 0;
  }}
  * {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }}
  html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    font-family: "Segoe UI", "Inter", system-ui, -apple-system, sans-serif;
    color: #0f172a;
    font-size: 8.2pt;
    line-height: 1.38;
  }}
  .page {{
    width: 210mm;
    height: 297mm;
    position: relative;
    overflow: hidden;
    page-break-after: always;
    break-after: page;
    background: #f8fafc;
    padding: 13mm 13mm 12mm 13mm;
  }}
  .page:last-child {{
    page-break-after: auto;
    break-after: auto;
  }}

  /* Cover page */
  .cover {{
    background:
      radial-gradient(circle at 86% 12%, rgba(99,102,241,0.34), transparent 38%),
      radial-gradient(circle at 12% 88%, rgba(16,185,129,0.16), transparent 36%),
      linear-gradient(155deg, #090e1a 0%, #0b1120 48%, #111827 100%);
    color: #f8fafc;
    padding: 18mm 16mm 14mm 16mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .cover-eyebrow {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 7.4pt;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #a5b4fc;
    background: rgba(99,102,241,0.14);
    border: 1px solid rgba(165,180,252,0.3);
    padding: 4px 11px;
    border-radius: 999px;
  }}
  .brand-row {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: 18px;
  }}
  .cover h1 {{
    font-size: 29pt;
    font-weight: 800;
    line-height: 1.08;
    margin: 22px 0 8px 0;
    letter-spacing: -0.025em;
    color: #ffffff;
  }}
  .cover-subtitle {{
    font-size: 13.5pt;
    font-weight: 600;
    color: #a5b4fc;
    margin: 0 0 14px 0;
  }}
  .cover-lead {{
    font-size: 9.6pt;
    line-height: 1.55;
    color: #cbd5e1;
    max-width: 158mm;
    margin: 0 0 20px 0;
  }}
  .kpi-strip {{
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 8px;
    margin: 12px 0 22px 0;
  }}
  .cover-kpi {{
    background: rgba(15, 23, 42, 0.78);
    border: 1px solid rgba(148, 163, 184, 0.24);
    border-top: 2.5px solid #6366f1;
    border-radius: 8px;
    padding: 10px 9px;
    text-align: center;
  }}
  .cover-kpi.em {{ border-top-color: #10b981; }}
  .cover-kpi .val {{
    font-size: 14.5pt;
    font-weight: 800;
    color: #ffffff;
    line-height: 1.1;
  }}
  .cover-kpi .lbl {{
    font-size: 6.7pt;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin-top: 3px;
  }}
  .toc-card {{
    background: rgba(15, 23, 42, 0.76);
    border: 1px solid rgba(148, 163, 184, 0.22);
    border-radius: 10px;
    padding: 14px 16px;
  }}
  .toc-title {{
    font-size: 7.6pt;
    font-weight: 700;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #a5b4fc;
    margin-bottom: 8px;
    border-bottom: 1px solid rgba(148,163,184,0.2);
    padding-bottom: 5px;
  }}
  .toc-row {{
    display: grid;
    grid-template-columns: 24px 1fr 22px;
    align-items: baseline;
    gap: 8px;
    padding: 4.5px 0;
    border-bottom: 1px dashed rgba(148,163,184,0.16);
    font-size: 8.2pt;
  }}
  .toc-row:last-child {{ border-bottom: none; }}
  .toc-num {{
    font-weight: 700;
    color: #6366f1;
    font-variant-numeric: tabular-nums;
  }}
  .toc-main strong {{ color: #f1f5f9; font-weight: 600; }}
  .toc-main span {{ color: #94a3b8; font-size: 7.5pt; display: block; }}
  .toc-pg {{
    text-align: right;
    font-weight: 700;
    color: #cbd5e1;
    font-variant-numeric: tabular-nums;
  }}
  .cover-foot {{
    border-top: 1px solid rgba(148, 163, 184, 0.22);
    padding-top: 9px;
    display: flex;
    justify-content: space-between;
    font-size: 7.2pt;
    color: #94a3b8;
  }}

  /* Running header & footer for interior pages */
  .page-hdr {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 5px;
    margin-bottom: 8px;
    border-bottom: 1.5px solid #0b1120;
  }}
  .hdr-left {{
    display: flex;
    align-items: center;
    gap: 7px;
    font-weight: 700;
    font-size: 7.4pt;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #0b1120;
  }}
  .hdr-dot {{
    width: 7px;
    height: 7px;
    border-radius: 2px;
    background: #6366f1;
    display: inline-block;
  }}
  .hdr-right {{
    font-size: 7.2pt;
    color: #64748b;
    font-weight: 600;
  }}
  .page-ftr {{
    position: absolute;
    left: 13mm;
    right: 13mm;
    bottom: 6mm;
    border-top: 1px solid #cbd5e1;
    padding-top: 4px;
    display: flex;
    justify-content: space-between;
    font-size: 6.7pt;
    color: #64748b;
  }}

  /* Typography & blocks */
  h2.section-title {{
    font-size: 13.8pt;
    font-weight: 800;
    color: #0b1120;
    margin: 0 0 3px 0;
    letter-spacing: -0.02em;
  }}
  .section-sub {{
    font-size: 7.8pt;
    color: #475569;
    margin: 0 0 8px 0;
  }}
  h3.sub-hdr {{
    font-size: 8.6pt;
    font-weight: 700;
    color: #0f172a;
    margin: 8px 0 4px 0;
    padding-left: 7px;
    border-left: 3px solid #6366f1;
    line-height: 1.2;
  }}
  .card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 7px;
    padding: 7px 9px;
  }}
  .card-dark {{
    background: #0b1120;
    color: #f8fafc;
    border-radius: 7px;
    padding: 7px 9px;
  }}
  .card-dark code {{
    background: rgba(99, 102, 241, 0.24);
    color: #e0e7ff;
    border: 1px solid rgba(165, 180, 252, 0.25);
  }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  .grid-3 {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 7px; }}
  .grid-4 {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }}
  .grid-5 {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 5px; }}
  .mt-6 {{ margin-top: 6px; }}
  .mt-8 {{ margin-top: 8px; }}

  /* Tables */
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 7.0pt;
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    overflow: hidden;
  }}
  th {{
    background: #0b1120;
    color: #f8fafc;
    text-align: left;
    padding: 4px 5.5px;
    font-weight: 700;
    font-size: 6.6pt;
    letter-spacing: 0.03em;
  }}
  td {{
    padding: 3.4px 5.5px;
    border-bottom: 1px solid #e2e8f0;
    vertical-align: top;
    color: #1e293b;
    line-height: 1.3;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  tr:last-child td {{ border-bottom: none; }}
  table.compact td, table.compact th {{ padding: 2.9px 4.6px; font-size: 6.5pt; }}
  table.compact th {{ font-size: 6.2pt; }}

  /* Code & Pills */
  code {{
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 6.7pt;
    background: #eef2ff;
    color: #3730a3;
    padding: 0.5px 3px;
    border-radius: 3px;
  }}
  pre {{
    margin: 4px 0 0 0;
    background: #0b1120;
    color: #e2e8f0;
    padding: 6px 8px;
    border-radius: 6px;
    font-family: "Cascadia Code", "Consolas", monospace;
    font-size: 6.3pt;
    line-height: 1.38;
    white-space: pre-wrap;
    word-break: break-word;
  }}
  .badge {{
    display: inline-block;
    font-size: 6.0pt;
    font-weight: 700;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    padding: 1.5px 5px;
    border-radius: 4px;
    white-space: nowrap;
  }}
  .b-em {{ background: #d1fae5; color: #065f46; border: 1px solid #6ee7b7; }}
  .b-in {{ background: #e0e7ff; color: #3730a3; border: 1px solid #a5b4fc; }}
  .b-ro {{ background: #ffe4e6; color: #9f1239; border: 1px solid #fda4af; }}
  .b-am {{ background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }}
  .b-sl {{ background: #e2e8f0; color: #334155; border: 1px solid #cbd5e1; }}

  /* Screenshots */
  .shot-wrap {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 7px;
    padding: 4px;
    box-shadow: 0 1px 3px rgba(15,23,42,0.06);
  }}
  .shot-wrap img {{
    width: 100%;
    height: auto;
    display: block;
    border-radius: 4px;
    border: 1px solid #e2e8f0;
  }}
  .shot-cap {{
    font-size: 6.3pt;
    color: #475569;
    margin-top: 3px;
    line-height: 1.28;
    padding: 0 2px;
  }}
  .shot-cap strong {{ color: #0b1120; }}

  .step-strip {{
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 5px;
    margin-top: 6px;
  }}
  .step-box {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-top: 2.5px solid #6366f1;
    border-radius: 6px;
    padding: 5px 6px;
    font-size: 6.5pt;
    line-height: 1.28;
  }}
  .step-box .sn {{
    font-size: 6.1pt;
    font-weight: 800;
    color: #6366f1;
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }}
  .step-box strong {{ display: block; color: #0b1120; font-size: 6.9pt; margin: 1px 0; }}

  .note-box {{
    background: #eef2ff;
    border: 1px solid #c7d2fe;
    border-left: 3.5px solid #6366f1;
    border-radius: 5px;
    padding: 5px 8px;
    font-size: 6.9pt;
    color: #1e293b;
  }}
  .note-box.em {{
    background: #ecfdf5;
    border-color: #a7f3d0;
    border-left-color: #059669;
  }}
  .note-box.am {{
    background: #fffbeb;
    border-color: #fde68a;
    border-left-color: #d97706;
  }}
  .yes {{ color: #047857; font-weight: 700; }}
  .no {{ color: #94a3b8; }}
  ul.tight {{ margin: 3px 0 0 0; padding-left: 13px; }}
  ul.tight li {{ margin-bottom: 2px; font-size: 6.8pt; line-height: 1.3; }}
  .tier-card {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    padding: 5.5px 6.5px;
    border-top: 3px solid #64748b;
  }}
  .tier-card.t1 {{ border-top-color: #e11d48; }}
  .tier-card.t2 {{ border-top-color: #d97706; }}
  .tier-card.t3 {{ border-top-color: #6366f1; }}
  .tier-card.t4 {{ border-top-color: #475569; }}
  .tier-card p {{ margin: 3px 0 0 0; font-size: 6.45pt; color: #334155; line-height: 1.28; }}
  .prin-grid {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 5px;
  }}
  .prin {{
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 5px;
    padding: 4.5px 6.5px;
    font-size: 6.55pt;
    line-height: 1.28;
  }}
  .prin strong {{ color: #0b1120; }}
  .prin.full {{ grid-column: span 2; }}
  .cadence {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
    margin-top: 4px;
  }}
  .cad-box {{
    background: #ffffff;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 5.5px 7px;
    border-left: 3px solid #6366f1;
    font-size: 6.5pt;
    line-height: 1.3;
  }}
  .cad-box .day {{
    font-size: 6.1pt;
    font-weight: 800;
    color: #6366f1;
    text-transform: uppercase;
    letter-spacing: 0.06em;
  }}
  .cad-box strong {{ display: block; color: #0b1120; font-size: 7.0pt; margin: 1px 0 2px 0; }}
</style>
</head>
<body>

<!-- ==================== PAGE 1: COVER ==================== -->
<section class="page cover">
  <div>
    <div class="cover-eyebrow">GCC Enterprise Edition &nbsp;·&nbsp; BHD Accounting Base &nbsp;·&nbsp; Asia/Bahrain</div>
    <div class="brand-row">
      <svg width="46" height="46" viewBox="0 0 46 46" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stop-color="#6366f1"/>
            <stop offset="100%" stop-color="#3730a3"/>
          </linearGradient>
        </defs>
        <rect x="0" y="0" width="46" height="46" rx="11" fill="url(#bgGrad)"/>
        <path d="M12 31 L18 22 L24 26 L34 14" stroke="#ffffff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        <circle cx="12" cy="31" r="2.3" fill="#a5b4fc"/>
        <circle cx="18" cy="22" r="2.3" fill="#c7d2fe"/>
        <circle cx="24" cy="26" r="2.3" fill="#c7d2fe"/>
        <circle cx="34" cy="14" r="2.6" fill="#34d399"/>
      </svg>
      <div>
        <div style="font-size:10.5pt;font-weight:700;color:#e2e8f0;letter-spacing:0.04em;">BDI PLATFORM</div>
        <div style="font-size:7.6pt;color:#94a3b8;">Executive &amp; Cross-Department Operating Manual</div>
      </div>
    </div>

    <h1>Business Decision<br/>Intelligence</h1>
    <p class="cover-subtitle">Evidence-Grounded Root-Cause Investigation &amp; Planning Manual</p>
    <p class="cover-lead">
      A complete operating guide to deploying, navigating, auditing, and governing BDI across
      <strong>10 connected enterprise departments</strong> and <strong>26 PostgreSQL 16 tables</strong>.
      Every metric, z-score, MRR bridge, and 90-day forecast is computed deterministically in SQL/Python;
      every AI conclusion passes a 5-check <strong>Adversarial Challenge</strong> and live PostgreSQL citation verification.
    </p>

    <div class="kpi-strip">
      <div class="cover-kpi"><div class="val">10</div><div class="lbl">Departments</div></div>
      <div class="cover-kpi"><div class="val">26</div><div class="lbl">PG 16 Tables</div></div>
      <div class="cover-kpi em"><div class="val">12/12</div><div class="lbl">Benchmark</div></div>
      <div class="cover-kpi em"><div class="val">100%</div><div class="lbl">SQL Verified</div></div>
      <div class="cover-kpi"><div class="val">Zero</div><div class="lbl">AI Math</div></div>
    </div>

    <div class="toc-card">
      <div class="toc-title">Manual Contents &amp; Quick Navigation</div>
      <div class="toc-row">
        <span class="toc-num">02</span>
        <div class="toc-main"><strong>Business Problem, Corporate Flow Transformation &amp; RBAC Matrix</strong><span>Why silos &amp; BI fall short, Before vs. After workflows, and all 8 enterprise roles.</span></div>
        <span class="toc-pg">2</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">03</span>
        <div class="toc-main"><strong>System Contents, Architecture &amp; Epistemic Guarantees</strong><span>End-to-end SVG pipeline, 10 department packs, 4-tier evidence scale, and 7 core principles.</span></div>
        <span class="toc-pg">3</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">04</span>
        <div class="toc-main"><strong>Getting Started, Deployment &amp; Global Interface Controls</strong><span>Local PowerShell &amp; Docker startup, service ports, FX rates, Industry Lenses, and Arabic RTL.</span></div>
        <span class="toc-pg">4</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">05</span>
        <div class="toc-main"><strong>Screen 1 — Executive Investigation Brief &amp; Evidence Drawer</strong><span>Reading verdicts, auditing live SQL rows, S6 seasonality guard, and exporting .pptx/.md/PDF.</span></div>
        <span class="toc-pg">5</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">06</span>
        <div class="toc-main"><strong>Screen 2 — 10-Department Explorer &amp; Grounded Case AI</strong><span>Domain-first diagnostics, ECharts lag inspection, external signals, and Ask AI Q&amp;A.</span></div>
        <span class="toc-pg">6</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">07</span>
        <div class="toc-main"><strong>Screen 3 — Manager Command Center &amp; Data Ingestion</strong><span>Board Plan &amp; 90d Forecast, Action Verification, 4 Simulators, 13-Table CSV, and Alerts/Digest.</span></div>
        <span class="toc-pg">7</span>
      </div>
      <div class="toc-row">
        <span class="toc-num">08</span>
        <div class="toc-main"><strong>Screen 4 — Benchmark, Weekly Cadence, Live AI &amp; Troubleshooting</strong><span>Measured 12-scenario ablation, Mon–Thu rhythm, LLM providers, and verification scripts.</span></div>
        <span class="toc-pg">8</span>
      </div>
    </div>
  </div>

  <div class="cover-foot">
    <span><strong>Release:</strong> BDI V3.3 &nbsp;·&nbsp; PostgreSQL 16 + FastAPI + Nuxt 3 + Apache ECharts</span>
    <span><strong>Accounting:</strong> BHD Base &nbsp;·&nbsp; Display FX: SAR / AED / KWD / USD &nbsp;·&nbsp; 8 Pages</span>
  </div>
</section>

<!-- ==================== PAGE 2: PROBLEM, FLOWS, ROLES ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Business Value &amp; Governance</div>
    <div class="hdr-right">Page 2 of 8</div>
  </div>

  <h2 class="section-title">The Business Problem &amp; Corporate Transformation</h2>
  <p class="section-sub">How BDI replaces slow spreadsheet debates and unverified AI summaries with one auditable, lag-aware decision cadence across GCC leadership teams.</p>

  <h3 class="sub-hdr">1. Why Existing Reporting Approaches Fail Leadership</h3>
  <div class="grid-4">
    <div class="card" style="border-top:3px solid #94a3b8;">
      <div style="font-weight:700;font-size:7.6pt;color:#0f172a;">Traditional BI</div>
      <div style="font-size:6.3pt;color:#64748b;margin:2px 0;"><em>Shows what moved</em></div>
      <p style="margin:0;font-size:6.55pt;color:#334155;">Reports &ldquo;New MRR fell 18%&rdquo; on disconnected charts. Cannot connect a Month 1 Marketing, Product, or Procurement issue to a Month 3 revenue miss.</p>
    </div>
    <div class="card" style="border-top:3px solid #d97706;">
      <div style="font-weight:700;font-size:7.6pt;color:#0f172a;">Manual Dept Silos</div>
      <div style="font-size:6.3pt;color:#92400e;margin:2px 0;"><em>Slow blame loops</em></div>
      <p style="margin:0;font-size:6.55pt;color:#334155;">Sales blames Marketing for lead quality, Marketing blames slow follow-up, and teams lose days reconciling spreadsheets over noisy headlines.</p>
    </div>
    <div class="card" style="border-top:3px solid #e11d48;">
      <div style="font-weight:700;font-size:7.6pt;color:#0f172a;">Unverified LLM Chat</div>
      <div style="font-size:6.3pt;color:#9f1239;margin:2px 0;"><em>Plausible guesses</em></div>
      <p style="margin:0;font-size:6.55pt;color:#334155;">Hallucinates percentages, invents math, treats irrelevant news distractors as causes, and leaves zero SQL or row-level audit trail for the board.</p>
    </div>
    <div class="card" style="border-top:3px solid #059669;background:#ecfdf5;border-color:#a7f3d0;">
      <div style="font-weight:700;font-size:7.6pt;color:#065f46;">BDI Platform</div>
      <div style="font-size:6.3pt;color:#047857;margin:2px 0;"><em>Verified root cause</em></div>
      <p style="margin:0;font-size:6.55pt;color:#064e3b;">100% SQL-computed KPIs &amp; z-scores, 25 lag edges, 5-check Adversarial Challenge, live PostgreSQL citations, and T+60d action closure.</p>
    </div>
  </div>

  <h3 class="sub-hdr mt-8">2. How BDI Transforms Corporate Operating Flows (Before vs. After)</h3>
  <table>
    <thead>
      <tr>
        <th style="width:19%;">Corporate Workflow</th>
        <th style="width:37%;">Before BDI (Manual / Siloed)</th>
        <th style="width:44%;">With BDI (Evidence-Grounded &amp; Lag-Aware)</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>Weekly Executive Review</strong></td>
        <td>2–3 days assembling departmental slides; meetings stall debating whose spreadsheet export is current.</td>
        <td>Opens directly to a <strong>100% PostgreSQL-verified Executive Brief</strong> showing incident verdict, MRR bridge, active causal lag path, and recoverable BHD impact.</td>
      </tr>
      <tr>
        <td><strong>Cross-Dept Escalation</strong></td>
        <td>Same-month correlation blame across Marketing, Sales, Support, Ops, IT, Product, and Legal.</td>
        <td>Traces real entity lineages (<code>campaigns &rarr; leads &rarr; opportunities &rarr; subscriptions &rarr; tickets &rarr; mrr_ledger</code>) across <strong>25 lag edges</strong>.</td>
      </tr>
      <tr>
        <td><strong>Fair Attribution &amp; Noise Filtering</strong></td>
        <td>External headlines or predictable summer slowdowns trigger panic discounting and unfair rep criticism.</td>
        <td><strong>YoY seasonality guards</strong> clear normal dips (<code>S6</code>); the 5-check <strong>Adversarial Challenge Pass</strong> verifies region, segment, timing, and CRM corroboration (<strong>12/12</strong> distractors rejected).</td>
      </tr>
      <tr>
        <td><strong>Board AOP &amp; 90-Day Risk Forecast</strong></td>
        <td>Static annual budgets reviewed quarterly; cost of letting an operational bottleneck linger is guesswork.</td>
        <td>Live <strong>24-month Synthetic Board Plan</strong> (<code>seed=202501</code>, independent of actuals) variance scorecard + deterministic <strong>T+30d / T+60d / T+90d</strong> No-Action vs. Remediation curves with <code>0.78</code> GM profit risk (demo-role edits by CEO/CFO).</td>
      </tr>
      <tr>
        <td><strong>Action Closure (T+60d Verify)</strong></td>
        <td>Action items stay in meeting minutes and are marked &ldquo;Done&rdquo; when tasks finish, not when KPIs recover.</td>
        <td>1-click <strong>Track Action</strong> persists owners and target KPIs in PostgreSQL; <strong>T+60d SQL verification</strong> tests whether the underlying metric actually recovered.</td>
      </tr>
      <tr>
        <td><strong>Board Reporting &amp; Exports</strong></td>
        <td>Analysts manually rebuild slides and copy SQL tables into board packs before every meeting.</td>
        <td>1-click <strong>6-slide native .pptx Board Deck</strong>, <strong>.md Executive Brief</strong>, Print/PDF layout, and CSV-exportable PostgreSQL Evidence Drawer rows.</td>
      </tr>
    </tbody>
  </table>

  <h3 class="sub-hdr mt-8">3. Target Users &amp; 8-Role RBAC Governance Matrix</h3>
  <p style="margin:0 0 4px 0;font-size:6.8pt;color:#475569;">Demo role switcher (<strong>not</strong> user login or authentication) enforced via <code>X-BDI-Role</code> (<code>backend/app/governance.py</code>). Missing or unknown roles return HTTP <code>403</code> on all write endpoints; actions append to DB-trigger-enforced <code>audit_log</code>.</p>
  <table class="compact">
    <thead>
      <tr>
        <th style="width:14%;">Role ID</th>
        <th style="width:18%;">Executive Title</th>
        <th style="width:22%;">Department Scope</th>
        <th style="width:7%;text-align:center;">Rules / AOP</th>
        <th style="width:6%;text-align:center;">CSV</th>
        <th style="width:9%;text-align:center;">Actions</th>
        <th style="width:24%;">Primary Decision Value</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><code>CEO</code></td><td>Chief Executive Officer</td><td>All departments (<code>*</code>)</td>
        <td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;" class="yes">All / Verify</td>
        <td>Company-wide verdict, seasonality guard, Board variance &amp; 6-slide .pptx pack.</td>
      </tr>
      <tr>
        <td><code>CFO</code></td><td>Chief Financial Officer</td><td>Finance, Outcomes, Mktg, Sales, Sup, Ops, Proc, Legal</td>
        <td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;" class="yes">All / Verify</td>
        <td>Discount/margin erosion, AR aging, 2026 AOP edits, What-If sensitivity, GM risk.</td>
      </tr>
      <tr>
        <td><code>VP_SALES</code></td><td>VP Sales &amp; Revenue</td><td>Sales, Marketing</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Separates rep SLA delays (<code>REP-03/04</code>) from lead ICP &amp; competitor pricing.</td>
      </tr>
      <tr>
        <td><code>VP_MARKETING</code></td><td>VP Marketing &amp; Demand</td><td>Marketing</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Isolates media spend/CPC from event-based MQL&rarr;SQL &amp; Booked New ARR / Spend.</td>
      </tr>
      <tr>
        <td><code>VP_OPS_SUPPORT</code></td><td>VP Operations &amp; Support</td><td>Operations, Support, Procurement</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Links supplier PO slippage &amp; onboarding backlogs to 90-day early cohort churn.</td>
      </tr>
      <tr>
        <td><code>CHRO</code></td><td>CHRO / People Operations</td><td>HR Workforce Capacity</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Aggregate regional desk/team utilization &amp; vacancies (no individual surveillance).</td>
      </tr>
      <tr>
        <td><code>CTO</code></td><td>Chief Technology Officer</td><td>Product, IT Infrastructure</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Connects release defect spikes, MTTR &amp; API P95 latency to seat drop &amp; tickets.</td>
      </tr>
      <tr>
        <td><code>GENERAL_COUNSEL</code></td><td>General Counsel &amp; Risk</td><td>Legal &amp; Compliance, Procurement</td>
        <td style="text-align:center;" class="no">No</td><td style="text-align:center;" class="yes">Yes</td><td style="text-align:center;">Dept / Verify</td>
        <td>Surfaces contract redline queue bottlenecks &amp; compliance exceptions stalling deals.</td>
      </tr>
    </tbody>
  </table>

  <div class="grid-2 mt-8">
    <div class="note-box em">
      <strong>Privacy &amp; Ethics Guarantee (Team-Level HR):</strong>
      <code>hr_capacity</code> operates strictly on aggregate regional desks (e.g., <em>Team-KSA</em>, <em>Support-BH</em>) inside <code>team_capacity_monthly</code>. No individual employee surveillance, keystroke, or personal performance scoring tables exist anywhere in BDI.
    </div>
    <div class="note-box">
      <strong>Deployment Security Note:</strong>
      The role selector is a demo <code>X-BDI-Role</code> header switcher — <strong>not</strong> login or authentication (missing/unknown headers return HTTP <code>403</code>). For production multi-tenant deployment, place FastAPI behind enterprise SSO/OIDC (e.g., Microsoft Entra ID) and TLS termination.
    </div>
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 1: Problem, Corporate Flows &amp; RBAC</span>
  </div>
</section>

<!-- ==================== PAGE 3: ARCHITECTURE & CONTENTS ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Architecture &amp; Contents</div>
    <div class="hdr-right">Page 3 of 8</div>
  </div>

  <h2 class="section-title">What the System Contains &amp; Core Architecture</h2>
  <p class="section-sub">A department-agnostic deterministic engine wrapped by pluggable packs, a 3-stage AI pipeline with adversarial self-challenge, and strict PostgreSQL verification.</p>

  <!-- Inline SVG Architecture Pipeline -->
  <div class="card" style="padding:7px 8px;background:#ffffff;">
    <svg width="100%" viewBox="0 0 740 128" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <marker id="arr" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
          <path d="M0,0 L7,3.5 L0,7 z" fill="#6366f1"/>
        </marker>
      </defs>
      <!-- Lane 1: Data -->
      <rect x="4" y="6" width="144" height="114" rx="8" fill="#f1f5f9" stroke="#cbd5e1"/>
      <text x="76" y="20" text-anchor="middle" font-size="8" font-weight="800" fill="#0b1120">1. DATA &amp; SIGNALS</text>
      <rect x="14" y="28" width="124" height="24" rx="5" fill="#0b1120"/>
      <text x="76" y="39" text-anchor="middle" font-size="7.4" font-weight="700" fill="#f8fafc">PostgreSQL 16 (26 Tables)</text>
      <text x="76" y="48" text-anchor="middle" font-size="6.1" fill="#a5b4fc">21 Scenario + 5 Governance</text>
      <rect x="14" y="57" width="124" height="21" rx="4" fill="#ffffff" stroke="#cbd5e1"/>
      <text x="76" y="70" text-anchor="middle" font-size="6.8" fill="#334155">13-Table CSV &rarr; LIVE_* Space</text>
      <rect x="14" y="83" width="124" height="21" rx="4" fill="#ffffff" stroke="#cbd5e1"/>
      <text x="76" y="96" text-anchor="middle" font-size="6.8" fill="#334155">Seeded Generator (BASELINE+S1–S12)</text>
      <text x="76" y="113" text-anchor="middle" font-size="5.9" fill="#64748b">Composite PK: (scenario_id, entity_id)</text>

      <!-- Arrow 1->2 -->
      <line x1="149" y1="63" x2="170" y2="63" stroke="#6366f1" stroke-width="2" marker-end="url(#arr)"/>

      <!-- Lane 2: Deterministic Core -->
      <rect x="172" y="6" width="174" height="114" rx="8" fill="#eef2ff" stroke="#a5b4fc"/>
      <text x="259" y="20" text-anchor="middle" font-size="8" font-weight="800" fill="#312e81">2. DETERMINISTIC CORE (0 AI MATH)</text>
      <rect x="182" y="28" width="154" height="20" rx="4" fill="#3730a3"/>
      <text x="259" y="41" text-anchor="middle" font-size="6.9" font-weight="700" fill="#ffffff">metric_tree.yaml (80 KPIs · 25 Edges)</text>
      <rect x="182" y="53" width="74" height="28" rx="4" fill="#ffffff" stroke="#a5b4fc"/>
      <text x="219" y="65" text-anchor="middle" font-size="6.7" font-weight="700" fill="#1e293b">DepartmentRegistry</text>
      <text x="219" y="74" text-anchor="middle" font-size="6.0" fill="#475569">10 Active Packs</text>
      <rect x="262" y="53" width="74" height="28" rx="4" fill="#ffffff" stroke="#a5b4fc"/>
      <text x="299" y="65" text-anchor="middle" font-size="6.7" font-weight="700" fill="#1e293b">MRR Bridge &amp; Lag</text>
      <text x="299" y="74" text-anchor="middle" font-size="6.0" fill="#475569">YoY Z / Prop Z-Test</text>
      <rect x="182" y="86" width="154" height="22" rx="4" fill="#0b1120"/>
      <text x="259" y="99" text-anchor="middle" font-size="6.8" font-weight="700" fill="#34d399">Frozen DeterministicEvidenceBundle</text>

      <!-- Arrow 2->3 -->
      <line x1="347" y1="63" x2="368" y2="63" stroke="#6366f1" stroke-width="2" marker-end="url(#arr)"/>

      <!-- Lane 3: 3-Stage AI + Verifier -->
      <rect x="370" y="6" width="184" height="114" rx="8" fill="#fefce8" stroke="#fde047"/>
      <text x="462" y="20" text-anchor="middle" font-size="8" font-weight="800" fill="#713f12">3. 3-STAGE AI + VERIFIER</text>
      <rect x="380" y="28" width="164" height="19" rx="4" fill="#ffffff" stroke="#cbd5e1"/>
      <text x="462" y="40" text-anchor="middle" font-size="6.7" font-weight="700" fill="#0f172a">Stage 1: Evidence Synthesizer</text>
      <rect x="380" y="51" width="164" height="20" rx="4" fill="#fef3c7" stroke="#f59e0b"/>
      <text x="462" y="64" text-anchor="middle" font-size="6.7" font-weight="700" fill="#92400e">Stage 2: Adversarial Challenge (5 Checks)</text>
      <rect x="380" y="75" width="164" height="17" rx="4" fill="#ffffff" stroke="#cbd5e1"/>
      <text x="462" y="86" text-anchor="middle" font-size="6.6" fill="#0f172a">Stage 3: Executive Brief Formatter</text>
      <rect x="380" y="96" width="164" height="18" rx="4" fill="#065f46"/>
      <text x="462" y="108" text-anchor="middle" font-size="6.7" font-weight="700" fill="#ecfdf5">✓ PG Citation &amp; Arithmetic Verifier</text>

      <!-- Arrow 3->4 -->
      <line x1="555" y1="63" x2="576" y2="63" stroke="#6366f1" stroke-width="2" marker-end="url(#arr)"/>

      <!-- Lane 4: Apps & Eval -->
      <rect x="578" y="6" width="158" height="114" rx="8" fill="#ecfdf5" stroke="#6ee7b7"/>
      <text x="657" y="20" text-anchor="middle" font-size="8" font-weight="800" fill="#065f46">4. DELIVERY &amp; GOVERNANCE</text>
      <rect x="588" y="28" width="138" height="22" rx="4" fill="#0b1120"/>
      <text x="657" y="41" text-anchor="middle" font-size="6.8" font-weight="700" fill="#ffffff">FastAPI (:8003) · RBAC · FX · PPTX</text>
      <rect x="588" y="55" width="138" height="22" rx="4" fill="#ffffff" stroke="#6ee7b7"/>
      <text x="657" y="68" text-anchor="middle" font-size="6.8" font-weight="700" fill="#065f46">Nuxt 3 + ECharts (:3003) · 4 Screens</text>
      <rect x="588" y="82" width="138" height="20" rx="4" fill="#ffffff" stroke="#cbd5e1"/>
      <text x="657" y="95" text-anchor="middle" font-size="6.6" fill="#334155">Offline Eval (S1–S12, isolated GT)</text>
      <text x="657" y="112" text-anchor="middle" font-size="5.9" fill="#047857">EN / العربية RTL · Pre-cached Instant Load</text>
    </svg>
  </div>

  <h3 class="sub-hdr mt-6">10 Active Department Packs &amp; Operational Data Lineage</h3>
  <table class="compact">
    <thead>
      <tr>
        <th style="width:19%;">Department Pack</th>
        <th style="width:21%;">Core PostgreSQL Table(s)</th>
        <th style="width:33%;">Signature Deterministic KPIs</th>
        <th style="width:14%;">Owner Role</th>
        <th style="width:13%;">MRR Lag Profile</th>
      </tr>
    </thead>
    <tbody>
      <tr><td><strong>Marketing</strong> (<code>marketing</code>)</td><td><code>campaigns</code>, <code>campaign_daily_metrics</code>, <code>leads</code></td><td>Spend, CTR/CPC/CPM, ICP score, MQL&rarr;SQL, Booked New ARR / Spend, CAC payback</td><td><code>VP_MARKETING</code></td><td>30–90 days</td></tr>
      <tr><td><strong>Sales</strong> (<code>sales</code>)</td><td><code>opportunities</code>, <code>opportunity_stage_events</code></td><td>First-response median/P90, Demo&rarr;Prop&rarr;Win, cycle length, competitor mention share</td><td><code>VP_SALES</code></td><td>0–60 days</td></tr>
      <tr><td><strong>Support &amp; Onboarding</strong></td><td><code>support_tickets</code>, <code>subscriptions</code></td><td>Resolution median/P90, onboarding SLA breach %, CSAT, 30-/90-day early churn</td><td><code>VP_OPS_SUPPORT</code></td><td>30–90 days</td></tr>
      <tr><td><strong>Finance, Margin &amp; AR</strong></td><td><code>finance_invoices</code>, <code>mrr_ledger</code></td><td>Discount %, gross margin %, recognized rev vs. bookings, DSO, AR aging &gt;60d</td><td><code>CFO</code></td><td>0–60 days</td></tr>
      <tr><td><strong>Operations &amp; Fulfillment</strong></td><td><code>service_deliveries</code></td><td>On-time delivery %, fulfillment days, stockout &amp; dispatch delay causes</td><td><code>VP_OPS_SUPPORT</code></td><td>30–90 days</td></tr>
      <tr><td><strong>HR Workforce Capacity</strong></td><td><code>team_capacity_monthly</code></td><td>Regional desk vacancy %, avg ramp months, workload-to-capacity ratio (team-level)</td><td><code>CHRO</code></td><td>30–90 days</td></tr>
      <tr><td><strong>Product &amp; Engineering</strong></td><td><code>product_releases</code></td><td>Release defect rate %, active seat utilization %, feature adoption, bug MTTR</td><td><code>CTO</code></td><td>30–90 days</td></tr>
      <tr><td><strong>IT &amp; Infrastructure</strong></td><td><code>it_incidents</code></td><td>API P95 latency (ms), downtime min, SLA breach flag, contractual SLA credits (BHD)</td><td><code>CTO</code></td><td>0–30 days</td></tr>
      <tr><td><strong>Procurement &amp; Vendors</strong></td><td><code>procurement_orders</code></td><td>Vendor on-time PO %, promised vs. actual lead days, unit cost variance vs. baseline</td><td><code>VP_OPS_SUPPORT</code></td><td>30–90 days</td></tr>
      <tr><td><strong>Legal &amp; Compliance</strong></td><td><code>legal_contracts</code></td><td>Redline cycle days, SLA breach %, compliance exceptions, stalled deal value (BHD)</td><td><code>GENERAL_COUNSEL</code></td><td>0–60 days</td></tr>
    </tbody>
  </table>
  <p style="font-size:6.4pt;color:#475569;margin:3px 0 0 0;">
    <strong>Extensible Blueprints:</strong> 4 declarative Industry Lenses live in <code>config/industry_packs/</code> (<code>b2b_saas.yaml</code>, <code>banking.yaml</code>, <code>telecom.yaml</code>, <code>manufacturing.yaml</code>). See <code>docs/ADDING_A_DEPARTMENT.md</code> to plug in additional modules without touching core code.
    <strong>Governance Tables (5 persistent):</strong> <code>action_items</code> (9 seeded), <code>alert_rules</code> (10), <code>alert_events</code>, <code>audit_log</code>, and <code>operating_budgets</code> (24 monthly AOP rows).
  </p>

  <h3 class="sub-hdr mt-6">Four-Tier Epistemic Evidence Scale (No Fake Attribution Weights)</h3>
  <div class="grid-4">
    <div class="tier-card t1">
      <span class="badge b-ro">confirmed_cause</span>
      <p>Statistically significant deviation + direct entity/cohort linkage + valid temporal precedence ahead of the downstream KPI shift.</p>
    </div>
    <div class="tier-card t2">
      <span class="badge b-am">contributing_factor</span>
      <p>Significant supporting shift or external signal corroborated directly by internal CRM, ticket, invoice, or contract records.</p>
    </div>
    <div class="tier-card t3">
      <span class="badge b-in">hypothesis</span>
      <p>Plausible signal lacking full cohort linkage or sample power (<code>n &lt; 20</code>); explicitly flagged for human verification.</p>
    </div>
    <div class="tier-card t4">
      <span class="badge b-sl">unknown</span>
      <p>Material unexplained variance or missing upstream data openly disclosed instead of guessing an attribution percentage.</p>
    </div>
  </div>

  <h3 class="sub-hdr mt-6">Seven Non-Negotiable Engineering Principles</h3>
  <div class="prin-grid">
    <div class="prin"><strong>1. Deterministic Math Owns Every Number:</strong> SQL and Python compute 100% of KPIs, stage rates, z-scores, GRR, and BHD impact. LLMs only interpret frozen evidence bundles.</div>
    <div class="prin"><strong>2. Event-History Truth Over Snapshots:</strong> MQL&rarr;SQL and Demo&rarr;Proposal&rarr;Win derive exclusively from append-only <code>lead_stage_events</code> and <code>opportunity_stage_events</code>.</div>
    <div class="prin"><strong>3. Time-Lagged Cohort Lineage:</strong> Never blame a department from same-month correlation. Trace entities backward across acquisition/close cohorts via 25 directed lag edges.</div>
    <div class="prin"><strong>4. Strict Epistemic Discipline:</strong> Zero invented split percentages (no &ldquo;55% internal / 30% competitor&rdquo;). Every claim sits strictly in one of the four evidence tiers above.</div>
    <div class="prin"><strong>5. 100% PostgreSQL Grounding:</strong> Programmatic verification checks every cited ID exists under <code>scenario_id</code> and every cited metric matches the bundle within &plusmn;0.01.</div>
    <div class="prin"><strong>6. Accounting Precision (BHD):</strong> Campaign return is explicitly labeled <em>Booked New ARR / Spend</em> (non-recognized ROAS); CAC payback states the <code>0.78</code> gross-margin assumption.</div>
    <div class="prin full"><strong>7. Strict Evaluation Boundary (Zero Data Leakage):</strong> <code>ground_truth.json</code> exists solely offline under <code>data/generated/&lt;scenario_id&gt;/</code> for <code>eval/run_benchmark.py</code>. It is never loaded into PostgreSQL, prompted to an LLM, or exposed via FastAPI. Red-herring signals use opaque IDs (<code>SIG-2026-001</code>) and baseline taxonomies use consistent <code>snake_case</code> enums.</div>
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 2: Architecture, 10 Departments &amp; Principles</span>
  </div>
</section>

<!-- ==================== PAGE 4: GETTING STARTED ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Getting Started</div>
    <div class="hdr-right">Page 4 of 8</div>
  </div>

  <h2 class="section-title">How to Start Working With BDI</h2>
  <p class="section-sub">Deploy locally in minutes using PowerShell scripts or full-stack Docker Compose, then orient yourself using the persistent global header controls.</p>

  <div class="card-dark" style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:8px;">
    <div><div style="font-size:6.1pt;color:#94a3b8;text-transform:uppercase;">Web Application</div><div style="font-size:8.8pt;font-weight:800;color:#34d399;">http://127.0.0.1:3003</div><div style="font-size:6.1pt;color:#cbd5e1;">Nuxt 3 + Apache ECharts</div></div>
    <div><div style="font-size:6.1pt;color:#94a3b8;text-transform:uppercase;">FastAPI REST API</div><div style="font-size:8.8pt;font-weight:800;color:#a5b4fc;">http://127.0.0.1:8003</div><div style="font-size:6.1pt;color:#cbd5e1;">Health: /api/health</div></div>
    <div><div style="font-size:6.1pt;color:#94a3b8;text-transform:uppercase;">OpenAPI Docs</div><div style="font-size:8.8pt;font-weight:800;color:#e2e8f0;">:8003/docs</div><div style="font-size:6.1pt;color:#cbd5e1;">Interactive endpoint spec</div></div>
    <div><div style="font-size:6.1pt;color:#94a3b8;text-transform:uppercase;">PostgreSQL 16</div><div style="font-size:8.8pt;font-weight:800;color:#f8fafc;">localhost:5435</div><div style="font-size:6.1pt;color:#cbd5e1;">TZ: Asia/Bahrain · bdi_db</div></div>
  </div>

  <p style="margin:0 0 6px 0;font-size:6.8pt;color:#334155;">
    <strong>Prerequisites:</strong> Docker Desktop (running), Python 3.12+, Node.js 20+ (CI uses Node 22), PowerShell 5.1+, and ~2 GB free RAM. Ports <code>5435 / 8003 / 3003</code> are intentionally isolated from standard defaults (<code>5432 / 8000 / 3000</code>).
  </p>

  <div class="grid-2">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong style="font-size:8.0pt;color:#0b1120;">Option A — Local Dev Stack (Recommended)</strong>
        <span class="badge b-in">PowerShell</span>
      </div>
      <div style="font-size:6.4pt;color:#475569;margin:2px 0;">1. One-time environment setup &amp; seeded fixtures (<code>seed=42</code>):</div>
      <pre>docker compose up -d postgres
py -3.12 -m venv .venv
.\\.venv\\Scripts\\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\\.venv\\Scripts\\python.exe -m data_gen.generator --seed 42
.\\.venv\\Scripts\\python.exe -m data_gen.load_scenario --all --replace</pre>
      <div style="font-size:6.4pt;color:#475569;margin:5px 0 1px 0;">2. Start PostgreSQL, FastAPI &amp; Nuxt 3 in one command:</div>
      <pre>.\\scripts\\start_local.ps1</pre>
      <div style="font-size:6.3pt;color:#334155;margin-top:4px;line-height:1.35;">
        <strong>Helpful Switches:</strong>
        <code>-SeedIfEmpty</code> auto-seeds on an empty DB ·
        <code>-ProductionPreview</code> builds &amp; serves <code>.output/</code> ·
        <code>-SkipPostgres</code> uses external PG ·
        <code>-Wait</code> shuts down child PIDs on <code>Ctrl+C</code>.
      </div>
    </div>

    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong style="font-size:8.0pt;color:#0b1120;">Option B — Full-Stack Docker Compose (Linux/macOS: bash)</strong>
        <span class="badge b-em">--profile full</span>
      </div>
      <div style="font-size:6.4pt;color:#475569;margin:2px 0;">1. Containerize PostgreSQL 16 + FastAPI + Nuxt 3 together:</div>
      <pre>docker compose --profile full up --build</pre>
      <div style="font-size:6.4pt;color:#475569;margin:5px 0 1px 0;">2. On a fresh Docker volume, generate, load &amp; cache inside backend:</div>
      <pre>docker compose --profile full exec backend ^
  python -m data_gen.generator --seed 42
docker compose --profile full exec backend ^
  python -m data_gen.load_scenario --all --replace
docker compose --profile full exec backend ^
  python -m eval.run_benchmark --modes with_challenge without_challenge --write-cache</pre>
      <div style="font-size:6.3pt;color:#334155;margin-top:4px;line-height:1.35;">
        <strong>Linux/macOS Setup:</strong> Run <code>python3.12 -m venv .venv &amp;&amp; source .venv/bin/activate &amp;&amp; pip install -r requirements.txt</code>, then <code>uvicorn backend.app.main:app --port 8003</code> and <code>npm run dev -- --port 3003</code> (CORS allows port <code>3003</code>).
      </div>
    </div>
  </div>

  <h3 class="sub-hdr mt-8">Global Navigation Header &amp; Interactive Controls</h3>
  <table class="compact">
    <thead>
      <tr>
        <th style="width:22%;">Control</th>
        <th style="width:26%;">Options / State</th>
        <th style="width:52%;">What It Does &amp; When To Use It</th>
      </tr>
    </thead>
    <tbody>
      <tr><td><strong>Scenario Switcher</strong></td><td><code>S1</code> &ndash; <code>S12</code> pills</td><td>Switches all 4 screens instantaneously between 12 isolated cases (red dot = incident, green dot = normal seasonality <code>S6</code>).</td></tr>
      <tr><td><strong>Primary Screen Tabs</strong></td><td>Brief · Explorer · Command · Benchmark</td><td>Navigates between <code>/</code>, <code>/explorer</code>, <code>/command</code>, and <code>/benchmark</code> while preserving active scenario, role, lens, and currency.</td></tr>
      <tr><td><strong>Demo Role Switcher</strong></td><td><code>CEO</code>, <code>CFO</code>, 6 Dept Heads</td><td>Demo <code>X-BDI-Role</code> header (not login); missing/unknown returns <code>403</code> on writes. Only <code>CEO</code>/<code>CFO</code> edit rules or budgets.</td></tr>
      <tr><td><strong>GCC FX Switcher</strong></td><td><code>BHD</code> · <code>SAR</code> · <code>AED</code> · <code>KWD</code> · <code>USD</code></td><td>Display-only currency conversion anchored to PostgreSQL <code>BHD</code> base ledgers (see parity table below).</td></tr>
      <tr><td><strong>Industry Lens</strong></td><td>B2B SaaS · Banking · Telecom · Mfg</td><td>Applies declarative vocabulary/KPI mappings from <code>config/industry_packs/*.yaml</code> to adapt terminology live.</td></tr>
      <tr><td><strong>Language / RTL</strong></td><td><code>EN</code> &harr; <code>العربية</code></td><td>Switches executive brief chrome and directionality seamlessly between English LTR and Arabic RTL.</td></tr>
      <tr><td><strong>Ask AI Button</strong></td><td>Top bar &amp; floating pill</td><td>Opens Case Q&amp;A drawer (<strong>Keyword-Based Q&amp;A</strong> offline; returns <code>out_of_scope</code> on unrelated queries) unless live LLM is enabled.</td></tr>
      <tr><td><strong>Data Health Modal</strong></td><td>Green dot status pill</td><td>Audits live row counts, date ranges, and MRR ledger reconciliation variance across all 21 operational + 5 governance tables.</td></tr>
    </tbody>
  </table>

  <div class="grid-2 mt-6">
    <div>
      <h3 class="sub-hdr" style="margin-top:2px;">GCC Pegged FX Display Rates (1 BHD Base)</h3>
      <table class="compact">
        <thead><tr><th>Currency</th><th>Rate / 1 BHD</th><th>Parity Basis</th></tr></thead>
        <tbody>
          <tr><td><strong>BHD</strong> (Base)</td><td><code>1.0000</code></td><td>PostgreSQL ledger accounting base</td></tr>
          <tr><td><strong>SAR</strong></td><td><code>9.9470</code></td><td>USD-pegged GCC parity (3.75 / 0.377)</td></tr>
          <tr><td><strong>AED</strong></td><td><code>9.7414</code></td><td>USD-pegged GCC parity (3.6725 / 0.377)</td></tr>
          <tr><td><strong>KWD</strong></td><td><code>0.8140</code></td><td>Reference GCC basket rate</td></tr>
          <tr><td><strong>USD</strong></td><td><code>2.6525</code></td><td>Official CBB peg (1 BHD = 2.6525 USD)</td></tr>
        </tbody>
      </table>
    </div>
    <div>
      <h3 class="sub-hdr" style="margin-top:2px;">Accounting &amp; Loaded Scenarios Reference</h3>
      <div class="card" style="font-size:6.45pt;line-height:1.33;">
        <strong>Base Dataset (<code>13</code> scenarios):</strong> <code>BASELINE</code> (healthy control) plus <code>S1</code> Sales SLA · <code>S2</code> Marketing <code>CAM-02</code> ICP · <code>S3</code> Support Onboarding · <code>S4</code> <code>COMP-ALPHA</code> Pricing · <code>S5</code> Macro Demand Shock · <code>S6</code> Normal Summer Seasonality · <code>S7</code> Finance Margin/AR · <code>S8</code> Ops Fulfillment · <code>S9</code> HR Team Capacity · <code>S10</code> Product + IT Latency · <code>S11</code> Procurement Cost/Slip · <code>S12</code> Legal Redlines.<br/>
        <span style="color:#475569;display:block;margin-top:3px;"><strong>Accounting Labels:</strong> FX conversion is <em>display-only</em>; campaign return is always <em>Booked New ARR / Spend</em> (non-recognized ROAS); CAC payback and gross-profit risk apply the documented <strong>0.78</strong> gross-margin constant.</span>
      </div>
    </div>
  </div>

  <div class="note-box mt-6">
    <strong>Quick First-10-Minutes Walkthrough:</strong> After opening <code>http://127.0.0.1:3003</code>, click <strong>S1</strong> &rarr; open the Confirmed Cause Evidence Drawer &rarr; click <strong>S6</strong> to see the emerald seasonality guard &rarr; open <strong>Explorer &rarr; Product &amp; Engineering</strong> on <strong>S10</strong> &rarr; visit <strong>Manager Command &rarr; Budget &amp; 90d Forecast</strong> &rarr; verify trust metrics on <strong>Benchmark</strong>.
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 3: Deployment, Ports &amp; Interface Controls</span>
  </div>
</section>

<!-- ==================== PAGE 5: SCREEN 1 EXECUTIVE BRIEF ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Screen 1: Executive Brief</div>
    <div class="hdr-right">Page 5 of 8</div>
  </div>

  <h2 class="section-title">Screen 1 — Executive Investigation Brief (<code>/</code>)</h2>
  <p class="section-sub">Your primary landing screen: confirm incidents in 10 seconds, trace causal lag paths, audit live PostgreSQL rows, and export board-ready deliverables.</p>

  <div class="shot-wrap" style="text-align:center;">
    <img src="{s01}" alt="Executive Brief for S1" style="width:auto;max-width:100%;max-height:80mm;margin:0 auto;" />
    <div class="shot-cap" style="text-align:left;"><strong>Figure 1 — Confirmed Incident View (S1, BHD, CEO):</strong> Top Obsidian verdict banner shows incident status (<code>INCIDENT CONFIRMED</code>), grounding badge (<code>100% Postgres Grounded · 8/8 IDs · 6/6 Metrics</code>), analysis vs. baseline window, action buttons (<code>Ask AI About Case</code>, <code>Board Deck (.pptx)</code>, <code>Export Brief (.md)</code>, <code>Print / PDF</code>, <code>Audit Controls</code>), 4 KPI summary tiles (<code>Avg New Business MRR: BHD 33,146 / -BHD 6,927</code>, <code>SQL Recoverable ARR Impact: BHD 181,400</code>), and the <strong>Synthetic Board Plan &amp; 90-Day Risk Strip</strong> (<code>OFF PLAN: BHD -18,988</code>, <code>90d Risk: BHD 43,082</code>, <code>Value Protected: BHD 25,887</code>).</div>
  </div>

  <div class="grid-2 mt-6">
    <div class="shot-wrap">
      <img src="{s02}" alt="Evidence Drawer open on S1" style="max-height:46mm;width:auto;max-width:100%;margin:0 auto;" />
      <div class="shot-cap"><strong>Figure 2 — Live PostgreSQL Evidence Drawer:</strong> Clicking any finding opens exact deterministic metrics (<code>REP-03: 28.46 vs 3.42 hrs, z=31.31</code>; <code>proposal_to_win_rate: 0.2727 vs 0.7111, z=-4.00</code>), the <strong>Row Lookup Query (Cited IDs)</strong> (row inspection only; KPIs computed separately), search/filter box, <strong>Copy CSV</strong>, and live <code>opportunities (8)</code> rows.</div>
    </div>
    <div class="shot-wrap">
      <img src="{s03}" alt="S6 Normal Seasonality Guard" style="max-height:46mm;width:auto;max-width:100%;margin:0 auto;" />
      <div class="shot-cap"><strong>Figure 3 — YoY Seasonality Guard (S6):</strong> Comparing Summer 2026 (<code>2026-07-01 &ndash; 2026-08-31</code>) against Summer 2025 clears normal GCC slowdown: emerald <code>NORMAL SEASONALITY — NO ACTION REQUIRED</code> banner, <code>SQL Recoverable ARR Impact: BHD 0</code>, and <code>90-Day Risk: BHD 0</code> (independent seeded plan tile shows <code>OFF PLAN: BHD -17,751</code>).</div>
    </div>
  </div>

  <h3 class="sub-hdr mt-6">Step-by-Step Operating Guide for the Executive Brief</h3>
  <div class="step-strip">
    <div class="step-box"><span class="sn">Step 1</span><strong>Read Verdict &amp; KPIs</strong>Check red <em>Incident Confirmed</em> vs. emerald <em>Normal Seasonality</em> plus the 100% grounding badge and MRR delta.</div>
    <div class="step-box"><span class="sn">Step 2</span><strong>Inspect MRR &amp; Lag Graph</strong>Scroll to the 24-month MRR Waterfall and 10-dept Causal Lag Graph to verify which upstream node broke first.</div>
    <div class="step-box"><span class="sn">Step 3</span><strong>Audit Evidence Drawer</strong>Click any finding card to open live SQL rows, inspect z-scores/p-values, search entities, or click <em>Copy CSV</em>.</div>
    <div class="step-box"><span class="sn">Step 4</span><strong>Review Challenge Log</strong>Expand the collapsible <em>Adversarial Challenge Log</em> (5 checks) to confirm which distractor signals were rejected.</div>
    <div class="step-box"><span class="sn">Step 5</span><strong>Act or Export</strong>Click <em>Track Action</em> to persist remediation in PostgreSQL, or export <code>.pptx</code>, <code>.md</code>, or Print/PDF directly.</div>
  </div>

  <div class="grid-2" style="margin-top:5px;">
    <div class="card" style="padding:5px 7px;">
      <strong style="font-size:7.0pt;color:#0b1120;">Custom Audit Controls &amp; Re-Investigation</strong>
      <ul class="tight">
        <li>Click <strong>Audit Controls &blacktriangledown;</strong> inside the verdict card to switch <strong>entry mode</strong> (<code>outcome_first</code> or any department slug) or adjust analysis/baseline date ranges.</li>
        <li>Default view loads pre-cached, verified briefs instantly (<code>&lt;100ms</code>, zero token cost). Live re-runs execute via <code>POST /api/scenarios/{{id}}/investigate</code> when <code>ENABLE_LIVE_LLM=true</code>.</li>
        <li>Use <strong>Open Plan &rarr;</strong> on the Board Plan strip to jump directly to <code>/command?tab=planning</code>.</li>
      </ul>
    </div>
    <div class="card" style="padding:5px 7px;">
      <strong style="font-size:7.0pt;color:#0b1120;">Executive Exports Included on Screen 1</strong>
      <ul class="tight">
        <li><strong>Board Deck (<code>.pptx</code>):</strong> Downloads a native 6-slide presentation (<code>GET /api/scenarios/{{id}}/board-deck.pptx</code>) covering verdict, MRR bridge, active root causes, 5&times;2 10-department grid, 90d forecast, and roadmap.</li>
        <li><strong>Export Brief (<code>.md</code>):</strong> Clean Markdown executive memo with metric tables, challenge log verdicts, and SQL citation IDs.</li>
        <li><strong>Print / PDF View:</strong> Formatted browser print stylesheet for board packets.</li>
      </ul>
    </div>
  </div>

  <div class="note-box em" style="margin-top:5px;padding:4px 7px;font-size:6.45pt;">
    <strong>Why the Adversarial Challenge Log Matters:</strong> On <code>S6</code> (and across all 11 incident cases), the Challenge Pass tests 5 mandatory checks: <em>(1) Seasonality / YoY parity, (2) Red-herring region/segment/CRM overlap, (3) Upstream lag precedence, (4) Sample-size &amp; outlier guard, and (5) Missing-data overclaim check.</em> Uncorroborated news items such as <code>SIG-2026-001</code> are explicitly logged as <strong>Rejected</strong>.
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 4: Executive Investigation Brief &amp; Evidence Auditing</span>
  </div>
</section>

<!-- ==================== PAGE 6: SCREEN 2 EXPLORER & CASE AI ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Screen 2: Explorer &amp; Case AI</div>
    <div class="hdr-right">Page 6 of 8</div>
  </div>

  <h2 class="section-title">Screen 2 — 10-Department Explorer &amp; Case AI Analyst</h2>
  <p class="section-sub">Investigate directly from any department pack before revenue peaks downward, corroborate competitor signals, and run PostgreSQL-grounded Q&amp;A.</p>

  <div class="grid-2">
    <div class="shot-wrap">
      <img src="{s04}" alt="Explorer 10 department tabs on S10" />
      <div class="shot-cap"><strong>Figure 4 — Metadata-Driven Explorer Tabs (S10):</strong> Dynamically renders all 10 registered department packs plus <code>Competitors &amp; External Signals</code>, alongside the inline domain-scoped <code>Ask AI — Product &amp; Engineering</code> bar with curated prompts.</div>
    </div>
    <div class="shot-wrap">
      <img src="{s09}" alt="Product & Engineering ECharts and field_mobile table" />
      <div class="shot-cap"><strong>Figure 5 — Live ECharts &amp; Cohort Breakdown (S10):</strong> <em>Release Defect Rate % vs. Active Seat Utilization %</em>, <em>Defect Root-Cause Breakdown</em>, and the highlighted <code>Module &times; Region Release Quality Matrix</code> isolating affected <code>field_mobile</code> releases.</div>
    </div>
  </div>

  <div class="card mt-6">
    <strong style="font-size:7.3pt;color:#0b1120;">Department-First Investigation Workflow (4 Steps)</strong>
    <div class="grid-4" style="margin-top:4px;font-size:6.45pt;color:#334155;">
      <div><strong>1. Select Dept Tab</strong><br/>Choose any of the 10 packs. Tabs &amp; KPI cards render dynamically from <code>GET /api/departments</code>.</div>
      <div><strong>2. Read Charts &amp; Deltas</strong><br/>Compare target window vs. baseline on dual-axis ECharts; highlighted rows flag statistically significant outliers.</div>
      <div><strong>3. Check External Signals</strong><br/>Open <em>Competitors &amp; External Signals</em> to test region/segment overlap &amp; CRM mention spikes before blaming headlines.</div>
      <div><strong>4. Ask Domain AI</strong><br/>Use suggested prompts or free-text questions scoped to the active scenario &amp; department tab.</div>
    </div>
  </div>

  <h3 class="sub-hdr mt-6">PostgreSQL-Grounded Case AI Analyst (Slide-Over Drawer &amp; Inline Bar)</h3>
  <div style="display:grid;grid-template-columns:1.42fr 1fr;gap:8px;align-items:start;">
    <div class="shot-wrap">
      <img src="{s08}" alt="Ask AI Drawer on S4 COMP-ALPHA" />
      <div class="shot-cap"><strong>Figure 6 — Case AI Analyst Drawer (S4 — <code>COMP-ALPHA</code>):</strong> Responding to <em>&ldquo;What counter-strategy should we run against COMP-ALPHA?&rdquo;</em> with <code>Keyword-Based Q&amp;A (Offline)</code>, <code>CONFIRMED CAUSE</code>, <code>&check; Postgres Verified</code>, corroborated <code>SIG-2026-001</code> (CRM mentions <code>13.6% &rarr; 60.7%, z=9.023</code>), rejected <code>SIG-2026-002</code>, metric tile, and clickable chips (<code>external_signals (2)</code>, <code>competitors (1)</code>).</div>
    </div>
    <div class="card" style="font-size:6.6pt;line-height:1.34;">
      <strong style="font-size:7.5pt;color:#0b1120;display:block;margin-bottom:3px;">How to Use &ldquo;Ask AI&rdquo; Effectively</strong>
      <ul class="tight">
        <li><strong>Always Scoped to Evidence:</strong> Answers pull pre-computed SQL metrics and verified IDs via <code>POST /api/scenarios/{{id}}/ask</code>. Zero ungrounded arithmetic is permitted.</li>
        <li><strong>Verify Every Claim Inline:</strong> Click any bottom chip (e.g., <code>external_signals (2) &rarr;</code> or <code>competitors (1) &rarr;</code>) to open the exact PostgreSQL rows in the Evidence Drawer immediately.</li>
        <li><strong>Clear or Follow Up:</strong> Click suggested follow-up pills to drill deeper into rep fairness, lagging impact, or remediation owners; press <em>Clear</em> to start a fresh thread.</li>
      </ul>
      <div style="margin-top:6px;padding-top:5px;border-top:1px solid #e2e8f0;">
        <strong style="font-size:6.8pt;color:#3730a3;display:block;margin-bottom:2px;">High-Value Prompts by Role</strong>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:4px;padding:3px 5px;margin-bottom:3px;"><em>CEO/Sales:</em> &ldquo;Why weren&rsquo;t Team-KSA reps flagged for execution failure?&rdquo;</div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:4px;padding:3px 5px;margin-bottom:3px;"><em>Marketing:</em> &ldquo;Compare CAM-02 spend vs. MQL&rarr;SQL and downstream ARR.&rdquo;</div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:4px;padding:3px 5px;margin-bottom:3px;"><em>CTO:</em> &ldquo;Which module and region drove defects and MTTR spikes?&rdquo;</div>
        <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:4px;padding:3px 5px;"><em>Legal:</em> &ldquo;Which clause blockers hold the highest stalled deal value?&rdquo;</div>
      </div>
    </div>
  </div>

  <div class="note-box mt-6">
    <strong>Marketing &amp; External Signal Nuance:</strong> In <code>marketing</code>, media spend/impressions/clicks are always separated from ICP quality and event-based <code>MQL&rarr;SQL</code>. On <em>Competitors &amp; External Signals</em>, neutral chronological IDs (e.g., <code>SIG-2026-001</code>) carry deterministic overlap flags (<code>region_overlap</code>, <code>segment_overlap</code>, <code>crm_mention_delta</code>) so executives verify real market impact vs. media noise.
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 5: 10-Department Explorer &amp; Grounded Case AI</span>
  </div>
</section>

<!-- ==================== PAGE 7: SCREEN 3 COMMAND CENTER ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Screen 3: Manager Command Center</div>
    <div class="hdr-right">Page 7 of 8</div>
  </div>

  <h2 class="section-title">Screen 3 — Manager Command Center (<code>/command</code>)</h2>
  <p class="section-sub">Turn diagnostics into governed action: track budgets &amp; 90-day risk, verify KPI recovery, simulate trade-offs, upload CSVs, and automate alert digests.</p>

  <div class="grid-2">
    <div class="shot-wrap">
      <img src="{s05}" alt="Planning & 90-Day Forecast on S7" />
      <div class="shot-cap"><strong>Figure 7 — Synthetic Board Plan &amp; 90d Forecast (<code>?tab=planning</code>, S7):</strong> Variance tiles (<code>NET MRR vs. Plan: +BHD 11,411</code>, <code>90d Risk: BHD 63,267</code>, <code>GM Risk: BHD 49,349</code>, <code>Protected: BHD 38,363</code>), 24-month Actual vs. Synthetic Board Plan bars, T+30d/60d/90d curves, and <code>Download 6-Slide Board Deck (.pptx)</code>.</div>
    </div>
    <div class="shot-wrap">
      <img src="{s06}" alt="Governance Alerts & Audit tab" />
      <div class="shot-cap"><strong>Figure 8 — Alerts, Digest &amp; Governance Audit:</strong> Sub-tab strip across all 5 modules, 10 RBAC-governed alert rules (<code>ALR-FIN-01</code>, <code>ALR-IT-01</code>, <code>ALR-LGL-01</code>, &hellip;), <code>Run 12-Scenario Executive Digest</code>, <code>Scan S7 Now</code>, and immutable PostgreSQL <code>audit_log</code> controls.</div>
    </div>
  </div>

  <h3 class="sub-hdr mt-6">Operating Procedures — All 5 Command Center Tabs</h3>
  <div style="display:flex;flex-direction:column;gap:5.5px;">
    <div class="card" style="display:grid;grid-template-columns:155px 1fr;gap:8px;align-items:start;">
      <div><span class="badge b-in">Tab 1 · Planning</span><div style="font-weight:800;font-size:7.6pt;color:#0b1120;margin-top:2px;">Budget &amp; 90d Forecast</div><div style="font-size:6.1pt;color:#64748b;"><code>?tab=planning</code> · CEO/CFO edit</div></div>
      <div style="font-size:6.55pt;color:#334155;">
        <strong>What to do:</strong> Review the 8-KPI <em>Analysis Window Budget vs. Actuals Scorecard</em> and inspect the deterministic <strong>T+30d / T+60d / T+90d</strong> remediation curve (staged recovery weights: <code>25% &rarr; 65% &rarr; 85%</code>). Under <code>CEO</code> or <code>CFO</code>, edit 2026 monthly <code>operating_budgets</code> targets inline (persisted to PostgreSQL &amp; audited). Click <strong>Download 6-Slide Board Deck (.pptx)</strong> for board packs.
      </div>
    </div>

    <div class="card" style="display:grid;grid-template-columns:155px 1fr;gap:8px;align-items:start;">
      <div><span class="badge b-em">Tab 2 · Execution</span><div style="font-weight:800;font-size:7.6pt;color:#0b1120;margin-top:2px;">Action Tracker &amp; Verify</div><div style="font-size:6.1pt;color:#64748b;">9 seeded actions (ACT-001–009)</div></div>
      <div style="font-size:6.55pt;color:#334155;">
        <strong>What to do:</strong> Create new actions (or send them straight from Screen 1 via <em>Track Action</em>) with owner department, role, due date, target metric, and estimated BHD impact. Update status (<code>open &rarr; in_progress &rarr; implemented</code>). Click <strong>Verify</strong> (<code>POST /api/actions/{{id}}/verify</code>) to run a live <strong>T+60d SQL check</strong> confirming whether the target KPI recovered toward goal.
      </div>
    </div>

    <div class="card" style="display:grid;grid-template-columns:155px 1fr;gap:8px;align-items:start;">
      <div><span class="badge b-am">Tab 3 · Trade-Offs</span><div style="font-weight:800;font-size:7.6pt;color:#0b1120;margin-top:2px;">What-If Financial Simulator</div><div style="font-size:6.1pt;color:#64748b;">4 SQL-anchored models</div></div>
      <div style="font-size:6.55pt;color:#334155;">
        <strong>What to do:</strong> Test leadership trade-offs using sliders anchored to real PostgreSQL scenario baselines (zero AI math):
        <code>pricing_discount</code> (discount % vs. gross profit),
        <code>headcount_capacity</code> (cost vs. actual recoverable pool, no floor),
        <code>marketing_reallocation</code> (spend shift), and
        <code>working_capital_ops</code> (uses real analysis-window days, e.g. 61d in S1). UI lists every assumed multiplier.
      </div>
    </div>

    <div class="card" style="display:grid;grid-template-columns:155px 1fr;gap:8px;align-items:start;">
      <div><span class="badge b-sl">Tab 4 · Self-Service</span><div style="font-weight:800;font-size:7.6pt;color:#0b1120;margin-top:2px;">13-Table CSV Upload</div><div style="font-size:6.1pt;color:#64748b;">Isolated LIVE_* workspaces</div></div>
      <div style="font-size:6.55pt;color:#334155;">
        <strong>What to do:</strong> Pick any table &rarr; click <strong>Download Template</strong> (3 realistic <code>BASELINE</code> sample rows) &rarr; populate your company extract &rarr; run <strong>Validate</strong> (checks columns, types &amp; numerics) &rarr; <strong>Ingest</strong> into a custom workspace (e.g., <code>LIVE_Q4</code>; reserved <code>BASELINE</code> / <code>S1–S12</code> are protected). Supported (13): <code>finance_invoices</code>, <code>service_deliveries</code>, <code>team_capacity_monthly</code>, <code>support_tickets</code>, <code>campaigns</code>, <code>leads</code>, <code>opportunities</code>, <code>subscriptions</code>, <code>mrr_ledger</code>, <code>product_releases</code>, <code>it_incidents</code>, <code>procurement_orders</code>, <code>legal_contracts</code>.
      </div>
    </div>

    <div class="card" style="display:grid;grid-template-columns:155px 1fr;gap:8px;align-items:start;">
      <div><span class="badge b-ro">Tab 5 · Governance</span><div style="font-weight:800;font-size:7.6pt;color:#0b1120;margin-top:2px;">Alerts, Digest &amp; Audit Log</div><div style="font-size:6.1pt;color:#64748b;">10 rules · Webhooks safe off</div></div>
      <div style="font-size:6.55pt;color:#334155;">
        <strong>What to do:</strong> Edit thresholds/enablement as <code>CEO</code> or <code>CFO</code> (one rule per department, seasonality-guarded so <code>S6</code> never causes alert fatigue). Click <strong>Scan S&lt;n&gt; Now</strong> or <strong>Run 12-Scenario Executive Digest</strong> (CLI equivalent: <code>.venv\\Scripts\\python.exe -m backend.app.alerts_engine --digest</code>). Webhook dispatch safely returns <code>preview_only</code> unless <code>ENABLE_ALERT_WEBHOOKS=true</code> + URLs are set in <code>.env</code>. Every mutation appends to <code>audit_log</code> (append-only DB triggers block <code>UPDATE</code>/<code>DELETE</code>/<code>TRUNCATE</code>).
      </div>
    </div>
  </div>

  <div class="note-box am mt-6">
    <strong>Seeded Action Examples (<code>ACT-001</code>&ndash;<code>ACT-009</code>):</strong> Each operational incident ships with a realistic owner-assigned remediation example: <code>ACT-001</code> Team-KSA &lt;4h SLA (VP Sales), <code>ACT-002</code> CAM-02 ICP filter (VP Mktg), <code>ACT-003</code> Onboarding surge (VP Ops), <code>ACT-004</code> &gt;15% discount gate (CFO), <code>ACT-005</code> KSA buffer stock (VP Ops), <code>ACT-006</code> Backfill hiring (CHRO), <code>ACT-007</code> <code>field_mobile</code> rollback + API autoscale (CTO), <code>ACT-008</code> Dual-source IoT POs (VP Ops), <code>ACT-009</code> UAE Legal fallback clauses (General Counsel).
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition</span>
    <span>Section 6: Manager Command Center &amp; Data Ingestion</span>
  </div>
</section>

<!-- ==================== PAGE 8: BENCHMARK, CADENCE, LIVE AI ==================== -->
<section class="page">
  <div class="page-hdr">
    <div class="hdr-left"><span class="hdr-dot"></span> BDI User Manual &nbsp;·&nbsp; Benchmark, Cadence &amp; Ops</div>
    <div class="hdr-right">Page 8 of 8</div>
  </div>

  <h2 class="section-title">Screen 4 — Benchmark, Weekly Cadence &amp; Operations</h2>
  <p class="section-sub">Objective trust grading across 12 scenarios, the recommended Mon–Thu executive rhythm, live LLM provider switching, and troubleshooting.</p>

  <div style="display:grid;grid-template-columns:1.22fr 1fr;gap:8px;align-items:stretch;">
    <div class="shot-wrap">
      <img src="{s07}" alt="12-Scenario Benchmark and Ablation Scorecard" />
      <div class="shot-cap"><strong>Figure 9 — Benchmark &amp; Ablation (<code>/benchmark</code>):</strong> Live un-rigged offline scorecard showing the amber disclosure banner, <code>100.0%</code> recall/precision, <code>12/12</code> distractors rejected, <code>S6 PASS</code>, and <code>0.0%</code> offline delta across all metrics.</div>
    </div>
    <div class="card" style="padding:6px 7px;">
      <strong style="font-size:7.2pt;color:#0b1120;display:block;margin-bottom:2px;">Measured 12-Scenario Benchmark &amp; Ablation</strong>
      <div style="font-size:5.8pt;color:#64748b;margin-bottom:4px;"><code>offline_deterministic</code> · <code>is_live_llm: false</code> · <code>2026-12-31 16:27 UTC</code></div>
      <table class="compact">
        <thead><tr><th>Metric (Gate)</th><th>3-Stage</th><th>No-Chal.</th><th>Delta</th></tr></thead>
        <tbody>
          <tr><td>Recall (<code>&ge;85%</code>)</td><td class="yes">100.0%</td><td class="yes">100.0%</td><td><code>0.0%</code></td></tr>
          <tr><td>Precision (<code>&ge;80%</code>)</td><td class="yes">100.0%</td><td class="yes">100.0%</td><td><code>0.0%</code></td></tr>
          <tr><td>Citations (<code>100%</code>)</td><td class="yes">95/95</td><td class="yes">95/95</td><td><code>0.0%</code></td></tr>
          <tr><td>Arithmetic (<code>100%</code>)</td><td class="yes">47/47</td><td class="yes">47/47</td><td><code>0.0%</code></td></tr>
          <tr><td>Red-Herring (<code>12/12</code>)</td><td class="yes">12/12</td><td class="yes">12/12*</td><td><code>0.0%</code></td></tr>
          <tr><td><code>S6</code> Guard (Pass)</td><td class="yes">PASS</td><td class="yes">PASS</td><td><code>0</code></td></tr>
        </tbody>
      </table>
      <p style="font-size:6.05pt;color:#334155;margin:4px 0 0 0;line-height:1.28;">
        Un-rigged offline Stage 1 emits zero synthetic distractors; *both pipelines pass every gate at <code>100.0%</code> (<code>0.0%</code> delta; <code>without_challenge</code> omits <code>challenge_log</code>). Enable live LLM to test generative Stage 2 lift.
      </p>
    </div>
  </div>

  <h3 class="sub-hdr mt-6">Recommended Weekly Executive Operating Cadence</h3>
  <div class="cadence">
    <div class="cad-box"><span class="day">Monday · 15 min</span><strong>Digest &amp; Alert Triage</strong>Run the 12-Scenario Executive Digest (<code>Alerts &amp; Audit</code> or CLI). Confirm no seasonality false alarms; flag active breaches by owner role.</div>
    <div class="cad-box" style="border-left-color:#e11d48;"><span class="day" style="color:#e11d48;">Tuesday · 30 min</span><strong>Root-Cause Audit</strong>Open red incidents on <code>/</code>, trace the Causal Lag Graph, open PostgreSQL Evidence Drawers, and inspect rejected distractors in the Challenge Log.</div>
    <div class="cad-box" style="border-left-color:#d97706;"><span class="day" style="color:#d97706;">Wednesday · 30 min</span><strong>Simulate &amp; Assign</strong>Test trade-offs in the What-If Simulator, review 90d Board Plan variance, create owners &amp; due dates via <em>Action Tracker</em>, check <code>LIVE_*</code> CSVs.</div>
    <div class="cad-box" style="border-left-color:#059669;"><span class="day" style="color:#059669;">Thursday · 20 min</span><strong>Board Pack &amp; Verify</strong>Export the 6-slide <code>.pptx</code> Board Deck and <code>.md</code> brief; run <code>T+60d</code> SQL verification on implemented actions; review <code>audit_log</code>.</div>
  </div>

  <div class="grid-2 mt-6">
    <div class="card">
      <strong style="font-size:7.4pt;color:#0b1120;">Switching to Live LLM Providers (<code>.env</code>)</strong>
      <table class="compact" style="margin-top:3px;">
        <thead><tr><th><code>LLM_PROVIDER</code></th><th>Key Settings</th><th>Mode</th></tr></thead>
        <tbody>
          <tr><td><code>cache</code> (default)</td><td><code>ENABLE_LIVE_LLM=false</code></td><td>Instant verified JSON, $0</td></tr>
          <tr><td><code>openai_compatible</code></td><td><code>LLM_BASE_URL</code> + <code>LLM_API_KEY</code></td><td>OpenRouter / DeepSeek / OpenAI</td></tr>
          <tr><td><code>ollama</code></td><td>Local endpoint, <code>num_ctx: 16384</code></td><td>Air-gapped GPU local LLM</td></tr>
          <tr><td><code>gemini</code> / <code>anthropic</code></td><td><code>LLM_API_KEY</code> + <code>LLM_MODEL</code></td><td>Structured JSON API</td></tr>
        </tbody>
      </table>
      <pre style="margin-top:4px;"># Re-benchmark &amp; refresh cache with live LLM:
.\\.venv\\Scripts\\python.exe -m eval.run_benchmark ^
  --modes with_challenge without_challenge --write-cache</pre>
      <div style="font-size:6.1pt;color:#475569;margin-top:3px;">Live runs stamp <code>is_live_llm: true</code> transparently inside <code>latest_benchmark.json</code> and the UI verdict card.</div>
    </div>

    <div class="card">
      <strong style="font-size:7.4pt;color:#0b1120;">Automated Verification &amp; Troubleshooting</strong>
      <pre style="margin-top:3px;">.\\scripts\\run_checks.ps1                    # Full suite
.\\scripts\\run_checks.ps1 -ReloadData        # Reset seed=42
.\\scripts\\run_checks.ps1 -SkipFrontendBuild # Backend only</pre>
      <ul class="tight" style="margin-top:4px;">
        <li><strong>Port 5435 unreachable:</strong> Confirm Docker Desktop is running, then run <code>docker compose up -d postgres</code>.</li>
        <li><strong>Empty scenario switcher:</strong> Run <code>.\\scripts\\start_local.ps1 -SeedIfEmpty</code> or <code>load_scenario --all --replace</code>.</li>
        <li><strong>HTTP 403 on rule/budget save:</strong> Expected RBAC protection — switch Role to <code>CEO</code> or <code>CFO</code> in the header.</li>
        <li><strong>Webhook shows <code>preview_only</code>:</strong> Safe default while <code>ENABLE_ALERT_WEBHOOKS=false</code>; add Teams/Slack URLs &amp; flip flag to deliver live.</li>
        <li><strong>Chart/UI stale after updates:</strong> Restart with <code>.\\scripts\\start_local.ps1 -ProductionPreview</code> or rebuild <code>frontend/</code>.</li>
      </ul>
    </div>
  </div>

  <div class="card-dark mt-6" style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;padding:7px 10px;">
    <div><div style="font-size:6.0pt;color:#a5b4fc;text-transform:uppercase;font-weight:700;">Technical Reference</div><div style="font-size:6.45pt;color:#e2e8f0;margin-top:2px;"><code>README.md</code> · <code>docs/PRD.md</code> · <code>docs/DATA_CONTRACT.md</code> · <code>docs/METRIC_TREE.md</code></div></div>
    <div><div style="font-size:6.0pt;color:#a5b4fc;text-transform:uppercase;font-weight:700;">Extensibility &amp; Eval</div><div style="font-size:6.45pt;color:#e2e8f0;margin-top:2px;"><code>docs/ADDING_A_DEPARTMENT.md</code> · <code>docs/EVALUATION.md</code> · <code>config/industry_packs/</code></div></div>
    <div><div style="font-size:6.0pt;color:#34d399;text-transform:uppercase;font-weight:700;">Automation &amp; CI</div><div style="font-size:6.45pt;color:#e2e8f0;margin-top:2px;"><code>scripts/start_local.ps1</code> · <code>scripts/run_checks.ps1</code> · <code>.github/workflows/ci.yml</code></div></div>
  </div>

  <div class="page-ftr">
    <span>Business Decision Intelligence (BDI) &nbsp;·&nbsp; GCC Enterprise Edition &nbsp;·&nbsp; End of Manual</span>
    <span>Section 7: Benchmark, Weekly Cadence &amp; Ops</span>
  </div>
</section>

</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Render docs/BDI_User_Manual.pdf (8 pages A4).")
    parser.add_argument("--pdf-out", type=Path, default=DEFAULT_PDF_OUT)
    parser.add_argument("--html-out", type=Path, default=None)
    parser.add_argument("--browser", type=str, default=None)
    args = parser.parse_args()

    html = build_html()
    if args.html_out:
        html_path = args.html_out.resolve()
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html, encoding="utf-8")
    else:
        tmp = Path(tempfile.gettempdir()) / "bdi_user_manual_render.html"
        tmp.write_text(html, encoding="utf-8")
        html_path = tmp

    pdf_out = args.pdf_out.resolve()
    pdf_out.parent.mkdir(parents=True, exist_ok=True)
    browser = _find_browser(args.browser)

    cmd = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--allow-file-access-from-files",
        f"--print-to-pdf={pdf_out}",
        _file_uri(html_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(f"Headless PDF render failed ({res.returncode}): {res.stderr}")
    if not pdf_out.exists():
        raise FileNotFoundError(f"Expected PDF not created: {pdf_out}")

    pages = _count_pdf_pages(pdf_out)
    size_kb = os.path.getsize(pdf_out) / 1024.0
    print(f"PDF generated: {pdf_out} ({pages} pages, {size_kb:.1f} KB) via {browser.name}")
    print(f"HTML source : {html_path}")
    if pages != 8:
        print(f"WARNING: expected 8 pages, got {pages}!", flush=True)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
