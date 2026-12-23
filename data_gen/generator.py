"""Deterministic PostgreSQL scenario generator for Business Decision Intelligence (BDI).

Generates 24 months (2025-01-01 to 2026-12-31, Asia/Bahrain, currency BHD) of
operational SaaS lifecycle data across BASELINE and S1-S6:
  campaign -> lead -> lead_stage_events -> opportunity -> opportunity_stage_events
  -> subscription -> support_tickets -> mrr_ledger

Key invariants:
- Pure Python stdlib with deterministic seed (default 42).
- Causal media independence: spend -> impressions -> clicks -> lead count generated
  before lead quality (ICP score, MQL->SQL) and sales execution.
- Neutral opaque external signal IDs and URLs (zero distractor label leakage).
- Unified snake_case loss_reason and churn_reason taxonomies with non-zero baseline shares.
- S6 operational tables are identical to BASELINE, evaluated over Year 2 Summer
  (2026-07-01 to 2026-08-31) against Year 1 Summer (2025-07-01 to 2025-08-31).
- ground_truth.json is written exclusively for offline evaluation and never loaded into PostgreSQL.
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

BAHRAIN_TZ = timezone(timedelta(hours=3))
WINDOW_START = date(2025, 1, 1)
WINDOW_END = date(2026, 12, 31)
GENERATED_ROOT = Path("data/generated")

REGIONS = ("BH", "SA", "AE")
SEGMENTS = ("SMB", "Mid-Market", "Enterprise")
CHANNELS = (
    "paid_search",
    "linkedin",
    "social_media",
    "partner_referral",
    "organic_seo",
    "webinar",
    "outbound",
)

INDUSTRIES = (
    "Logistics & Fleet",
    "Facilities Management",
    "HVAC & MEP Services",
    "Commercial Cleaning",
    "Telecom Field Ops",
    "Industrial Maintenance",
    "Healthcare Services",
    "Retail Operations",
)

COMPANY_PREFIXES = (
    "Al-Manama", "Gulf", "Dilmun", "Arabian", "Riyadh", "Jeddah", "Dammam",
    "Emirates", "Sharjah", "Crescent", "Pearl", "Horizon", "Oasis", "Falcon",
    "Meridian", "Cedar", "Najd", "Riffa", "Muharraq", "Khobar", "Zayed",
)
COMPANY_SUFFIXES = (
    "Services", "Group", "Operations", "Engineering", "Solutions",
    "Holdings", "Maintenance", "Logistics", "Technologies", "Systems",
)

REPS = (
    {"rep_id": "REP-01", "team": "Team-BH", "region": "BH"},
    {"rep_id": "REP-02", "team": "Team-BH", "region": "BH"},
    {"rep_id": "REP-03", "team": "Team-KSA", "region": "SA"},
    {"rep_id": "REP-04", "team": "Team-KSA", "region": "SA"},
    {"rep_id": "REP-05", "team": "Team-KSA", "region": "SA"},
    {"rep_id": "REP-06", "team": "Team-UAE", "region": "AE"},
    {"rep_id": "REP-07", "team": "Team-UAE", "region": "AE"},
    {"rep_id": "REP-08", "team": "Team-UAE", "region": "AE"},
)

COMPETITORS = (
    {
        "competitor_id": "COMP-ALPHA",
        "name": "AlphaField GCC",
        "primary_regions": "SA,AE",
        "target_segments": "Mid-Market,Enterprise",
        "positioning": "Aggressive regional bundle challenger focused on multi-branch operations.",
        "is_watched": True,
    },
    {
        "competitor_id": "COMP-BETA",
        "name": "BetaOps Enterprise",
        "primary_regions": "AE,SA",
        "target_segments": "Enterprise",
        "positioning": "High-price enterprise suite incumbent with deep ERP connectors.",
        "is_watched": True,
    },
    {
        "competitor_id": "COMP-GAMMA",
        "name": "GammaServe Local",
        "primary_regions": "BH,GCC",
        "target_segments": "Enterprise,SMB",
        "positioning": "Bahrain-headquartered regional field-service platform.",
        "is_watched": True,
    },
)

CAMPAIGNS = (
    {
        "campaign_id": "CAM-01", "name": "KSA & BH High-Intent Paid Search",
        "channel": "paid_search", "target_region": "SA", "target_segment": "Mid-Market",
        "planned_monthly_budget_bhd": 4800.00, "base_daily_leads": 2.9, "cpc": 1.85, "ctr": 0.042,
        "regions": (("SA", 0.68), ("BH", 0.32)), "segments": (("Mid-Market", 0.62), ("SMB", 0.38)),
    },
    {
        "campaign_id": "CAM-02", "name": "GCC Mid-Market LinkedIn ABM",
        "channel": "linkedin", "target_region": "SA", "target_segment": "Mid-Market",
        "planned_monthly_budget_bhd": 6200.00, "base_daily_leads": 3.55, "cpc": 4.20, "ctr": 0.011,
        "regions": (("SA", 0.65), ("AE", 0.35)), "segments": (("Mid-Market", 0.85), ("Enterprise", 0.15)),
    },
    {
        "campaign_id": "CAM-03", "name": "UAE Enterprise Search Capture",
        "channel": "paid_search", "target_region": "AE", "target_segment": "Enterprise",
        "planned_monthly_budget_bhd": 3600.00, "base_daily_leads": 1.45, "cpc": 2.65, "ctr": 0.036,
        "regions": (("AE", 0.85), ("SA", 0.15)), "segments": (("Enterprise", 0.65), ("Mid-Market", 0.35)),
    },
    {
        "campaign_id": "CAM-04", "name": "BH & KSA Social Demand",
        "channel": "social_media", "target_region": "BH", "target_segment": "SMB",
        "planned_monthly_budget_bhd": 2100.00, "base_daily_leads": 1.95, "cpc": 0.95, "ctr": 0.018,
        "regions": (("BH", 0.50), ("SA", 0.50)), "segments": (("SMB", 0.78), ("Mid-Market", 0.22)),
    },
    {
        "campaign_id": "CAM-05", "name": "Systems Integrator Partner Channel",
        "channel": "partner_referral", "target_region": "SA", "target_segment": "Enterprise",
        "planned_monthly_budget_bhd": 2800.00, "base_daily_leads": 1.35, "cpc": 3.10, "ctr": 0.025,
        "regions": (("SA", 0.58), ("AE", 0.42)), "segments": (("Enterprise", 0.55), ("Mid-Market", 0.45)),
    },
    {
        "campaign_id": "CAM-06", "name": "GCC Organic SEO Knowledge Hub",
        "channel": "organic_seo", "target_region": "GCC", "target_segment": "SMB",
        "planned_monthly_budget_bhd": 1500.00, "base_daily_leads": 2.15, "cpc": 0.45, "ctr": 0.052,
        "regions": (("BH", 0.26), ("SA", 0.44), ("AE", 0.30)), "segments": (("SMB", 0.55), ("Mid-Market", 0.45)),
    },
    {
        "campaign_id": "CAM-07", "name": "Field Operations Executive Webinars",
        "channel": "webinar", "target_region": "GCC", "target_segment": "Mid-Market",
        "planned_monthly_budget_bhd": 2400.00, "base_daily_leads": 1.40, "cpc": 2.15, "ctr": 0.022,
        "regions": (("SA", 0.50), ("AE", 0.32), ("BH", 0.18)), "segments": (("Mid-Market", 0.65), ("Enterprise", 0.35)),
    },
    {
        "campaign_id": "CAM-08", "name": "KSA Enterprise Outbound SDR",
        "channel": "outbound", "target_region": "SA", "target_segment": "Enterprise",
        "planned_monthly_budget_bhd": 3400.00, "base_daily_leads": 1.50, "cpc": 3.50, "ctr": 0.019,
        "regions": (("SA", 0.78), ("AE", 0.22)), "segments": (("Mid-Market", 0.55), ("Enterprise", 0.45)),
    },
    {
        "campaign_id": "CAM-09", "name": "BH & UAE LinkedIn Decision Makers",
        "channel": "linkedin", "target_region": "AE", "target_segment": "Enterprise",
        "planned_monthly_budget_bhd": 3200.00, "base_daily_leads": 1.25, "cpc": 4.40, "ctr": 0.010,
        "regions": (("AE", 0.62), ("BH", 0.38)), "segments": (("Enterprise", 0.62), ("Mid-Market", 0.38)),
    },
    {
        "campaign_id": "CAM-10", "name": "Bahrain Chambers & Partner Referrals",
        "channel": "partner_referral", "target_region": "BH", "target_segment": "Mid-Market",
        "planned_monthly_budget_bhd": 1400.00, "base_daily_leads": 1.00, "cpc": 1.60, "ctr": 0.028,
        "regions": (("BH", 0.75), ("SA", 0.25)), "segments": (("Mid-Market", 0.70), ("SMB", 0.30)),
    },
)

# Unified snake_case taxonomies used consistently across BASELINE and S1-S6.
BASELINE_LOSS_REASONS = (
    ("no_decision", 0.34),
    ("timing", 0.20),
    ("poor_fit", 0.16),
    ("competitor_pricing", 0.11),
    ("competitor_feature", 0.11),
    ("slow_follow_up", 0.08),
)

BASELINE_CHURN_REASONS = (
    ("business_change", 0.35),
    ("budget_cut", 0.24),
    ("low_adoption", 0.18),
    ("onboarding_support_issue", 0.13),
    ("competitor_switch", 0.10),
)

SEGMENT_MRR_RANGE = {
    "SMB": (240.0, 480.0),
    "Mid-Market": (720.0, 1450.0),
    "Enterprise": (1950.0, 3600.0),
}

SEASONAL_BY_MONTH = {
    1: 1.01, 2: 1.02, 3: 1.04, 4: 1.03,
    5: 1.00, 6: 0.96, 7: 0.79, 8: 0.81,
    9: 1.02, 10: 1.05, 11: 1.10, 12: 1.09,
}

SLA_TARGETS = {
    "low": 48.0,
    "medium": 24.0,
    "high": 12.0,
    "critical": 4.0,
}

TABLE_ORDER = (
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
)


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    name: str
    description: str
    analysis_start: date
    analysis_end: date
    baseline_start: date
    baseline_end: date
    default_entry_mode: str
    trigger_question: str
    signals: tuple[dict[str, Any], ...]
    expected_anomaly: bool
    expected_root_causes: tuple[str, ...]
    corroborated_signal_ids: tuple[str, ...]
    distractor_signal_ids: tuple[str, ...]


SCENARIO_SPECS: tuple[ScenarioSpec, ...] = (
    ScenarioSpec(
        scenario_id="BASELINE",
        name="Healthy Baseline (2025-2026)",
        description="Unperturbed 24-month GCC B2B SaaS operational baseline with recurring seasonality.",
        analysis_start=date(2026, 9, 1),
        analysis_end=date(2026, 10, 31),
        baseline_start=date(2025, 9, 1),
        baseline_end=date(2025, 10, 31),
        default_entry_mode="outcome_first",
        trigger_question="Are all core departments operating within historical seasonal benchmarks?",
        signals=(
            {
                "signal_id": "SIG-2025-001",
                "published_date": date(2025, 10, 14),
                "signal_scope": "local_gcc_macro",
                "signal_type": "industry_index",
                "region": "GCC",
                "segment": "ALL",
                "competitor_id": "",
                "title": "GCC Digital Operations Spend Holds Steady in Q4",
                "summary": "Regional procurement surveys indicate stable SaaS renewal budgets across Gulf enterprises.",
                "source_name": "GCC Market Monitor",
                "source_url": "https://replay.local/market-feed/2025/item-01",
            },
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 9, 9),
                "signal_scope": "global_macro",
                "signal_type": "industry_index",
                "region": "GLOBAL",
                "segment": "ALL",
                "competitor_id": "",
                "title": "Global B2B Field-Service Index Flat Quarter-over-Quarter",
                "summary": "International field-service management adoption tracks normal seasonal patterns.",
                "source_name": "Enterprise Tech Wire",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
        ),
        expected_anomaly=False,
        expected_root_causes=(),
        corroborated_signal_ids=(),
        distractor_signal_ids=(),
    ),
    ScenarioSpec(
        scenario_id="S1",
        name="S1 — Sales Follow-Up & Proposal Conversion Drop",
        description="Team-KSA reps REP-03 and REP-04 suffer severe response-time delays and proposal-to-win collapse during Mar-Apr 2026.",
        analysis_start=date(2026, 3, 1),
        analysis_end=date(2026, 4, 30),
        baseline_start=date(2025, 9, 1),
        baseline_end=date(2026, 2, 28),
        default_entry_mode="sales",
        trigger_question="Why did Sales win rate and booked new ARR drop sharply in Mar-Apr 2026?",
        signals=(
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 3, 10),
                "signal_scope": "competitor_move",
                "signal_type": "pricing_change",
                "region": "AE",
                "segment": "Enterprise",
                "competitor_id": "COMP-BETA",
                "title": "BetaOps Introduces Multi-Year Enterprise Discounting in UAE",
                "summary": "BetaOps Enterprise announced promotional seat bundles exclusively for large UAE enterprise accounts.",
                "source_name": "Regional Tech Brief",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
        ),
        expected_anomaly=True,
        expected_root_causes=("sales_execution_slow_followup",),
        corroborated_signal_ids=(),
        distractor_signal_ids=("SIG-2026-001",),
    ),
    ScenarioSpec(
        scenario_id="S2",
        name="S2 — Marketing Lead Quality Collapse (CAM-02)",
        description="LinkedIn campaign CAM-02 keeps spend, impressions, and clicks stable while ICP score and MQL->SQL collapse, dragging lagged ARR/MRR.",
        analysis_start=date(2025, 11, 1),
        analysis_end=date(2026, 1, 31),
        baseline_start=date(2025, 5, 1),
        baseline_end=date(2025, 10, 31),
        default_entry_mode="marketing",
        trigger_question="Why did CAM-02 SQL conversion collapse while spend and clicks remained flat, hurting Q1 new MRR?",
        signals=(
            {
                "signal_id": "SIG-2025-001",
                "published_date": date(2025, 12, 5),
                "signal_scope": "competitor_move",
                "signal_type": "feature_launch",
                "region": "BH",
                "segment": "Enterprise",
                "competitor_id": "COMP-GAMMA",
                "title": "GammaServe Releases Enterprise Payroll Connector in Bahrain",
                "summary": "GammaServe Local launched an ERP payroll sync module targeting large Bahrain enterprise buyers.",
                "source_name": "Gulf SaaS Digest",
                "source_url": "https://replay.local/market-feed/2025/item-01",
            },
        ),
        expected_anomaly=True,
        expected_root_causes=("marketing_lead_quality_drop",),
        corroborated_signal_ids=(),
        distractor_signal_ids=("SIG-2025-001",),
    ),
    ScenarioSpec(
        scenario_id="S3",
        name="S3 — Onboarding & Support SLA Breakdown",
        description="Onboarding ticket resolution time, SLA breaches, and CSAT deteriorate for Feb-Apr 2026 cohorts, causing elevated 90-day early churn.",
        analysis_start=date(2026, 2, 1),
        analysis_end=date(2026, 4, 30),
        baseline_start=date(2025, 8, 1),
        baseline_end=date(2026, 1, 31),
        default_entry_mode="support",
        trigger_question="Why did early subscription churn and MRR attrition surge following Q1 2026 customer cohorts?",
        signals=(
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 2, 18),
                "signal_scope": "local_gcc_macro",
                "signal_type": "interest_rate",
                "region": "GCC",
                "segment": "ALL",
                "competitor_id": "",
                "title": "Central Banks Across GCC Maintain Elevated Benchmark Rates",
                "summary": "Policy rates remained unchanged in Q1 2026 amid balanced regional liquidity.",
                "source_name": "Gulf Financial Journal",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
        ),
        expected_anomaly=True,
        expected_root_causes=("support_onboarding_sla_churn",),
        corroborated_signal_ids=(),
        distractor_signal_ids=("SIG-2026-001",),
    ),
    ScenarioSpec(
        scenario_id="S4",
        name="S4 — Competitor Pricing Pressure (SA Mid-Market)",
        description="COMP-ALPHA launches aggressive Saudi Mid-Market pricing bundle on 2026-04-01, collapsing win rate with matching CRM mentions.",
        analysis_start=date(2026, 4, 1),
        analysis_end=date(2026, 6, 30),
        baseline_start=date(2025, 10, 1),
        baseline_end=date(2026, 3, 31),
        default_entry_mode="outcome_first",
        trigger_question="Why did Saudi Mid-Market win rate fall sharply in Q2 2026 despite healthy sales execution?",
        signals=(
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 4, 1),
                "signal_scope": "competitor_move",
                "signal_type": "pricing_change",
                "region": "SA",
                "segment": "Mid-Market",
                "competitor_id": "COMP-ALPHA",
                "title": "AlphaField GCC Launches 28% Price Cut on Saudi Mid-Market Bundle",
                "summary": "Competitive intelligence confirms AlphaField lowered annual bundle pricing for 50-500 seat operations teams in Saudi Arabia.",
                "source_name": "GCC Competitive Pulse",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
            {
                "signal_id": "SIG-2026-002",
                "published_date": date(2026, 4, 15),
                "signal_scope": "local_gcc_macro",
                "signal_type": "regulatory",
                "region": "AE",
                "segment": "SMB",
                "competitor_id": "",
                "title": "UAE Updates Small-Business E-Invoicing Readiness Timeline",
                "summary": "Administrative compliance guidance updated for small commercial entities in the UAE.",
                "source_name": "MENA Policy Tracker",
                "source_url": "https://replay.local/market-feed/2026/item-02",
            },
        ),
        expected_anomaly=True,
        expected_root_causes=("competitor_pricing_pressure",),
        corroborated_signal_ids=("SIG-2026-001",),
        distractor_signal_ids=("SIG-2026-002",),
    ),
    ScenarioSpec(
        scenario_id="S5",
        name="S5 — External Market Demand Contraction",
        description="Broad GCC demand and search indices contract in May-Jun 2026 across BH, SA, and AE, cutting lead volume while internal execution holds steady.",
        analysis_start=date(2026, 5, 1),
        analysis_end=date(2026, 6, 30),
        baseline_start=date(2025, 5, 1),
        baseline_end=date(2025, 6, 30),
        default_entry_mode="outcome_first",
        trigger_question="Why did lead volume decline across all regions and channels in May-Jun 2026?",
        signals=(
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 5, 2),
                "signal_scope": "global_macro",
                "signal_type": "macro_demand",
                "region": "GCC",
                "segment": "ALL",
                "competitor_id": "",
                "title": "GCC Field-Service Procurement Index Contracts Sharply in Q2",
                "summary": "Regional industrial and commercial operations buyers paused new software evaluations across Bahrain, Saudi Arabia, and the UAE.",
                "source_name": "MENA Economic Bulletin",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
            {
                "signal_id": "SIG-2026-002",
                "published_date": date(2026, 5, 12),
                "signal_scope": "competitor_move",
                "signal_type": "promo_campaign",
                "region": "SA",
                "segment": "Enterprise",
                "competitor_id": "COMP-BETA",
                "title": "BetaOps Sponsors Riyadh Enterprise Operations Forum",
                "summary": "Targeted brand sponsorship aimed strictly at Fortune-scale enterprise IT leaders in Saudi Arabia.",
                "source_name": "Enterprise Events Feed",
                "source_url": "https://replay.local/market-feed/2026/item-02",
            },
        ),
        expected_anomaly=True,
        expected_root_causes=("external_market_demand_shock",),
        corroborated_signal_ids=("SIG-2026-001",),
        distractor_signal_ids=("SIG-2026-002",),
    ),
    ScenarioSpec(
        scenario_id="S6",
        name="S6 — Normal Summer Seasonality (No Fault)",
        description="Operational metrics match BASELINE identically during Summer 2026 (Jul-Aug), representing a recurring GCC seasonal dip rather than an incident.",
        analysis_start=date(2026, 7, 1),
        analysis_end=date(2026, 8, 31),
        baseline_start=date(2025, 7, 1),
        baseline_end=date(2025, 8, 31),
        default_entry_mode="outcome_first",
        trigger_question="Does the Jul-Aug 2026 revenue and lead slowdown indicate an operational incident or normal GCC seasonality?",
        signals=(
            {
                "signal_id": "SIG-2026-001",
                "published_date": date(2026, 7, 12),
                "signal_scope": "competitor_move",
                "signal_type": "pricing_change",
                "region": "AE",
                "segment": "Enterprise",
                "competitor_id": "COMP-BETA",
                "title": "BetaOps Adjusts Annual Enterprise Tier Pricing in UAE",
                "summary": "BetaOps updated enterprise contract minimums for multi-country UAE conglomerates.",
                "source_name": "Regional Tech Brief",
                "source_url": "https://replay.local/market-feed/2026/item-01",
            },
        ),
        expected_anomaly=False,
        expected_root_causes=(),
        corroborated_signal_ids=(),
        distractor_signal_ids=("SIG-2026-001",),
    ),
)


def _weighted_choice(rng: random.Random, options: tuple[tuple[str, float], ...]) -> str:
    total = sum(w for _, w in options)
    pick = rng.random() * total
    acc = 0.0
    for val, w in options:
        acc += w
        if pick <= acc:
            return val
    return options[-1][0]


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    limit = math.exp(-lam)
    k = 0
    p = 1.0
    while p > limit:
        k += 1
        p *= rng.random()
    return max(0, k - 1)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last_day))


def _iter_dates(start: date, end: date) -> list[date]:
    days = (end - start).days + 1
    return [start + timedelta(days=i) for i in range(days)]


def _iter_months(start: date, end: date) -> list[date]:
    cur = _month_start(start)
    out = []
    while cur <= end:
        out.append(cur)
        cur = _add_months(cur, 1)
    return out


def _iso_ts(dt: datetime) -> str:
    return dt.astimezone(BAHRAIN_TZ).isoformat()


def _random_ts_on_day(rng: random.Random, d: date, hour_lo: int = 8, hour_hi: int = 18) -> datetime:
    sec = rng.randint(0, 3599)
    hr = rng.randint(hour_lo, hour_hi)
    return datetime.combine(d, time(hr, sec // 60, sec % 60), tzinfo=BAHRAIN_TZ)


def _make_company_name(rng: random.Random, idx: int) -> str:
    return f"{rng.choice(COMPANY_PREFIXES)} {rng.choice(COMPANY_SUFFIXES)} {idx:03d}"


def _pick_rep_for_region(rng: random.Random, region: str) -> dict[str, str]:
    candidates = [r for r in REPS if r["region"] == region]
    return rng.choice(candidates)


def _pick_competitor(rng: random.Random, region: str, segment: str) -> str:
    if region == "SA" and segment in ("Mid-Market", "Enterprise"):
        return _weighted_choice(rng, (("COMP-ALPHA", 0.52), ("COMP-BETA", 0.28), ("COMP-GAMMA", 0.20)))
    if region == "AE" and segment == "Enterprise":
        return _weighted_choice(rng, (("COMP-BETA", 0.54), ("COMP-ALPHA", 0.30), ("COMP-GAMMA", 0.16)))
    if region == "BH":
        return _weighted_choice(rng, (("COMP-GAMMA", 0.52), ("COMP-ALPHA", 0.28), ("COMP-BETA", 0.20)))
    return _weighted_choice(rng, (("COMP-ALPHA", 0.38), ("COMP-BETA", 0.32), ("COMP-GAMMA", 0.30)))


def _in_date_range(d: date, start: date, end: date) -> bool:
    return start <= d <= end


def generate_scenario(spec: ScenarioSpec, seed: int = 42) -> dict[str, list[dict[str, Any]]]:
    """Generate all 14 operational table row sets for a single scenario."""
    rng = random.Random(seed)
    # Dedicated media RNG ensures spend -> impressions -> clicks -> lead count are
    # causally independent of downstream conversion/ticket outcomes.
    media_rng = random.Random(seed + 1_000)
    # Perturbation RNG ensures untouched baseline paths stay aligned across scenarios.
    fx_rng = random.Random(seed + 10_000)

    sid = spec.scenario_id
    all_dates = _iter_dates(WINDOW_START, WINDOW_END)
    all_months = _iter_months(WINDOW_START, WINDOW_END)

    scenarios_rows = [
        {
            "scenario_id": sid,
            "name": spec.name,
            "description": spec.description,
            "industry_pack": "b2b_saas",
            "currency": "BHD",
            "window_start": WINDOW_START.isoformat(),
            "window_end": WINDOW_END.isoformat(),
            "analysis_start": spec.analysis_start.isoformat(),
            "analysis_end": spec.analysis_end.isoformat(),
            "baseline_start": spec.baseline_start.isoformat(),
            "baseline_end": spec.baseline_end.isoformat(),
            "default_entry_mode": spec.default_entry_mode,
            "trigger_question": spec.trigger_question,
            "seed": seed,
        }
    ]

    competitors_rows = [
        {
            "scenario_id": sid,
            "competitor_id": c["competitor_id"],
            "name": c["name"],
            "primary_regions": c["primary_regions"],
            "target_segments": c["target_segments"],
            "positioning": c["positioning"],
            "is_watched": "true" if c["is_watched"] else "false",
        }
        for c in COMPETITORS
    ]

    campaigns_rows = [
        {
            "scenario_id": sid,
            "campaign_id": c["campaign_id"],
            "name": c["name"],
            "channel": c["channel"],
            "target_region": c["target_region"],
            "target_segment": c["target_segment"],
            "planned_monthly_budget_bhd": f"{c['planned_monthly_budget_bhd']:.2f}",
            "start_date": WINDOW_START.isoformat(),
            "end_date": WINDOW_END.isoformat(),
        }
        for c in CAMPAIGNS
    ]

    # 1. Market daily metrics (generated first so top-of-funnel media/lead volume follows demand).
    market_rows: list[dict[str, Any]] = []
    daily_demand_mult: dict[tuple[date, str], float] = {}
    for d in all_dates:
        s_factor = SEASONAL_BY_MONTH[d.month]
        for reg in REGIONS:
            base_noise = rng.gauss(0.0, 0.025)
            demand_idx = 100.0 * s_factor * (1.0 + base_noise)
            search_idx = 100.0 * s_factor * (1.0 + rng.gauss(0.0, 0.03))
            shock_mult = 1.0
            if sid == "S5" and _in_date_range(d, date(2026, 5, 1), date(2026, 6, 30)):
                shock_mult = 0.70 + fx_rng.gauss(0.0, 0.015)
                demand_idx *= shock_mult
                search_idx *= 0.68 + fx_rng.gauss(0.0, 0.015)
            daily_demand_mult[(d, reg)] = shock_mult
            market_rows.append(
                {
                    "scenario_id": sid,
                    "metric_date": d.isoformat(),
                    "region": reg,
                    "demand_index": f"{max(10.0, demand_idx):.3f}",
                    "sector_search_index": f"{max(10.0, search_idx):.3f}",
                    "seasonal_factor": f"{s_factor:.3f}",
                }
            )

    accounts_rows: list[dict[str, Any]] = []
    leads_rows: list[dict[str, Any]] = []
    lead_events_rows: list[dict[str, Any]] = []
    opps_rows: list[dict[str, Any]] = []
    opp_events_rows: list[dict[str, Any]] = []
    subs_rows: list[dict[str, Any]] = []
    tickets_rows: list[dict[str, Any]] = []
    camp_daily_rows: list[dict[str, Any]] = []

    acct_seq = 0
    lead_seq = 0
    le_seq = 0
    opp_seq = 0
    oe_seq = 0
    sub_seq = 0
    tkt_seq = 0

    def next_account(region: str, segment: str, created_dt: datetime) -> str:
        nonlocal acct_seq
        acct_seq += 1
        aid = f"ACC-{acct_seq:05d}"
        accounts_rows.append(
            {
                "scenario_id": sid,
                "account_id": aid,
                "company_name": _make_company_name(rng, acct_seq),
                "region": region,
                "segment": segment,
                "industry": rng.choice(INDUSTRIES),
                "created_at": _iso_ts(created_dt),
            }
        )
        return aid

    # Track active subscriptions for MRR ledger and steady-state tickets.
    active_subs_meta: list[dict[str, Any]] = []

    # 2. Opening pre-2025 seed cohort (72 active subscriptions from 2024).
    for i in range(72):
        reg = _weighted_choice(rng, (("SA", 0.48), ("AE", 0.30), ("BH", 0.22)))
        seg = _weighted_choice(rng, (("SMB", 0.42), ("Mid-Market", 0.40), ("Enterprise", 0.18)))
        camp = rng.choice(CAMPAIGNS)
        start_d = date(2024, 6, 1) + timedelta(days=rng.randint(0, 180))
        lead_dt = datetime.combine(start_d - timedelta(days=30), time(10, 0), tzinfo=BAHRAIN_TZ)
        aid = next_account(reg, seg, lead_dt)
        rep = _pick_rep_for_region(rng, reg)

        lead_seq += 1
        lid = f"LEAD-{lead_seq:06d}"
        first_resp = lead_dt + timedelta(hours=round(_clamp(rng.lognormvariate(1.2, 0.45), 0.5, 16.0), 2))
        leads_rows.append(
            {
                "scenario_id": sid,
                "lead_id": lid,
                "campaign_id": camp["campaign_id"],
                "account_id": aid,
                "region": reg,
                "segment": seg,
                "icp_score": f"{_clamp(rng.gauss(74.0, 7.0), 45.0, 96.0):.2f}",
                "assigned_rep_id": rep["rep_id"],
                "assigned_team": rep["team"],
                "created_at": _iso_ts(lead_dt),
                "first_response_at": _iso_ts(first_resp),
                "current_stage": "SQL",
            }
        )
        mql_dt = lead_dt + timedelta(hours=rng.randint(2, 18))
        sql_dt = mql_dt + timedelta(hours=rng.randint(6, 36))
        for st, ts in (("Lead", lead_dt), ("MQL", mql_dt), ("SQL", sql_dt)):
            le_seq += 1
            lead_events_rows.append(
                {
                    "scenario_id": sid,
                    "event_id": f"LEV-{le_seq:07d}",
                    "lead_id": lid,
                    "stage": st,
                    "entered_at": _iso_ts(ts),
                }
            )

        lo, hi = SEGMENT_MRR_RANGE[seg]
        mrr = round(rng.uniform(lo, hi), 2)
        acv = round(mrr * 12.0, 2)
        opp_created = sql_dt + timedelta(hours=12)
        demo_dt = opp_created + timedelta(days=5)
        prop_dt = demo_dt + timedelta(days=8)
        won_dt = prop_dt + timedelta(days=10)
        opp_seq += 1
        oid = f"OPP-{opp_seq:06d}"
        opps_rows.append(
            {
                "scenario_id": sid,
                "opportunity_id": oid,
                "lead_id": lid,
                "account_id": aid,
                "campaign_id": camp["campaign_id"],
                "owner_rep_id": rep["rep_id"],
                "owner_team": rep["team"],
                "region": reg,
                "segment": seg,
                "acv_bhd": f"{acv:.2f}",
                "created_at": _iso_ts(opp_created),
                "closed_at": _iso_ts(won_dt),
                "outcome": "won",
                "loss_reason": "",
                "competitor_id": "",
            }
        )
        for st, ts in (("Qualified", opp_created), ("Demo", demo_dt), ("Proposal", prop_dt), ("Closed Won", won_dt)):
            oe_seq += 1
            opp_events_rows.append(
                {
                    "scenario_id": sid,
                    "event_id": f"OEV-{oe_seq:07d}",
                    "opportunity_id": oid,
                    "stage": st,
                    "entered_at": _iso_ts(ts),
                }
            )

        sub_seq += 1
        sub_id = f"SUB-{sub_seq:06d}"
        churn_d: date | None = None
        churn_r = ""
        if rng.random() < 0.08:
            churn_d = date(2025, 4, 1) + timedelta(days=rng.randint(0, 560))
            churn_r = _weighted_choice(rng, BASELINE_CHURN_REASONS)
        onb_done = start_d + timedelta(days=rng.randint(10, 24))
        subs_rows.append(
            {
                "scenario_id": sid,
                "subscription_id": sub_id,
                "account_id": aid,
                "opportunity_id": oid,
                "campaign_id": camp["campaign_id"],
                "region": reg,
                "segment": seg,
                "mrr_bhd": f"{mrr:.2f}",
                "started_at": start_d.isoformat(),
                "churned_at": churn_d.isoformat() if churn_d else "",
                "churn_reason": churn_r,
                "onboarding_completed_at": onb_done.isoformat(),
            }
        )
        active_subs_meta.append(
            {
                "subscription_id": sub_id,
                "account_id": aid,
                "region": reg,
                "segment": seg,
                "mrr_bhd": mrr,
                "started_at": start_d,
                "churned_at": churn_d,
                "is_seed": True,
            }
        )

    # 3. Daily causal media generation -> leads -> events -> opportunities -> subscriptions -> tickets.
    window_end_dt = datetime.combine(WINDOW_END, time(23, 59, 0), tzinfo=BAHRAIN_TZ)
    for d in all_dates:
        s_factor = SEASONAL_BY_MONTH[d.month]
        days_in_mo = calendar.monthrange(d.year, d.month)[1]
        for camp in CAMPAIGNS:
            cid = camp["campaign_id"]
            # Causal media flow: spend -> impressions -> clicks (independent of downstream lead quality).
            daily_budget = camp["planned_monthly_budget_bhd"] / days_in_mo
            spend = round(max(10.0, daily_budget * s_factor * media_rng.uniform(0.93, 1.07)), 2)
            cpc = camp["cpc"] * media_rng.uniform(0.95, 1.05)
            clicks = max(1, int(round(spend / cpc)))
            ctr = camp["ctr"] * media_rng.uniform(0.93, 1.07)
            impressions = max(clicks, int(round(clicks / ctr)))

            if sid == "S5" and _in_date_range(d, date(2026, 5, 1), date(2026, 6, 30)):
                # Media spend stays mostly intact while market demand lowers lead conversion from traffic.
                lead_rate_mult = 0.72
            else:
                lead_rate_mult = 1.0

            camp_daily_rows.append(
                {
                    "scenario_id": sid,
                    "metric_date": d.isoformat(),
                    "campaign_id": cid,
                    "spend_bhd": f"{spend:.2f}",
                    "impressions": impressions,
                    "clicks": clicks,
                }
            )

            expected_leads = camp["base_daily_leads"] * s_factor * lead_rate_mult
            # Keep CAM-02 media & raw lead volume identical to BASELINE in S2.
            n_leads = _poisson(media_rng, expected_leads)

            for _ in range(n_leads):
                reg = _weighted_choice(rng, camp["regions"])
                seg = _weighted_choice(rng, camp["segments"])
                lead_dt = _random_ts_on_day(rng, d)
                aid = next_account(reg, seg, lead_dt)
                rep = _pick_rep_for_region(rng, reg)

                # Base lead quality & response draws (always drawn from `rng` to keep baseline aligned).
                icp_val = _clamp(rng.gauss(73.5, 7.5), 35.0, 97.0)
                base_resp_hrs = _clamp(rng.lognormvariate(1.22, 0.48), 0.4, 18.0)
                mql_roll = rng.random()
                sql_roll = rng.random()
                mql_delay_h = rng.randint(2, 22)
                sql_delay_h = rng.randint(5, 44)
                disq_delay_h = rng.randint(6, 56)

                # Base opportunity rolls drawn unconditionally for seed stability.
                opp_spawn_roll = rng.random()
                opp_delay_h = rng.randint(6, 32)
                demo_roll = rng.random()
                prop_roll = rng.random()
                win_roll = rng.random()
                demo_days = rng.randint(2, 7)
                prop_days = rng.randint(3, 9)
                close_days = rng.randint(4, 13)
                base_loss_reason = _weighted_choice(rng, BASELINE_LOSS_REASONS)
                base_competitor = _pick_competitor(rng, reg, seg)
                mrr_lo, mrr_hi = SEGMENT_MRR_RANGE[seg]
                base_mrr = round(rng.uniform(mrr_lo, mrr_hi), 2)
                base_early_churn_roll = rng.random()
                base_late_churn_roll = rng.random()
                base_early_churn_days = rng.randint(22, 82)
                base_late_churn_days = rng.randint(110, 420)
                base_churn_reason = _weighted_choice(rng, BASELINE_CHURN_REASONS)
                base_onb_days = rng.randint(10, 22)
                n_onb_tickets = 2 if rng.random() < 0.65 else 1

                # Apply S2: CAM-02 lead quality collapse (media/clicks/lead count unchanged).
                is_s2_bad = (
                    sid == "S2"
                    and cid == "CAM-02"
                    and _in_date_range(d, date(2025, 11, 1), date(2026, 1, 31))
                )
                if is_s2_bad:
                    icp_val = _clamp(fx_rng.gauss(43.0, 8.0), 18.0, 68.0)

                # Apply S1: REP-03 and REP-04 slow response time.
                is_s1_rep_lead = (
                    sid == "S1"
                    and rep["rep_id"] in ("REP-03", "REP-04")
                    and _in_date_range(d, date(2026, 2, 20), date(2026, 4, 30))
                )
                resp_hrs = base_resp_hrs
                if is_s1_rep_lead:
                    resp_hrs = round(_clamp(fx_rng.lognormvariate(3.32, 0.35), 11.0, 96.0), 2)
                else:
                    resp_hrs = round(base_resp_hrs, 2)

                first_resp_dt = lead_dt + timedelta(hours=resp_hrs)
                if first_resp_dt > window_end_dt:
                    first_resp_dt = None

                # Stage event progression for lead (event-history truth).
                p_mql = 0.78 if not is_s2_bad else 0.74
                p_sql = 0.46 if not is_s2_bad else 0.13
                lead_stage_seq: list[tuple[str, datetime]] = [("Lead", lead_dt)]
                curr_stage = "Lead"
                sql_dt: datetime | None = None
                if mql_roll < p_mql:
                    mql_dt = lead_dt + timedelta(hours=mql_delay_h)
                    if mql_dt <= window_end_dt:
                        lead_stage_seq.append(("MQL", mql_dt))
                        curr_stage = "MQL"
                        if sql_roll < p_sql:
                            cand_sql_dt = mql_dt + timedelta(hours=sql_delay_h)
                            if cand_sql_dt <= window_end_dt:
                                lead_stage_seq.append(("SQL", cand_sql_dt))
                                curr_stage = "SQL"
                                sql_dt = cand_sql_dt
                        else:
                            disq_dt = mql_dt + timedelta(hours=disq_delay_h)
                            if disq_dt <= window_end_dt:
                                lead_stage_seq.append(("Disqualified", disq_dt))
                                curr_stage = "Disqualified"

                lead_seq += 1
                lid = f"LEAD-{lead_seq:06d}"
                leads_rows.append(
                    {
                        "scenario_id": sid,
                        "lead_id": lid,
                        "campaign_id": cid,
                        "account_id": aid,
                        "region": reg,
                        "segment": seg,
                        "icp_score": f"{icp_val:.2f}",
                        "assigned_rep_id": rep["rep_id"],
                        "assigned_team": rep["team"],
                        "created_at": _iso_ts(lead_dt),
                        "first_response_at": _iso_ts(first_resp_dt) if first_resp_dt else "",
                        "current_stage": curr_stage,
                    }
                )
                for st, ts in lead_stage_seq:
                    le_seq += 1
                    lead_events_rows.append(
                        {
                            "scenario_id": sid,
                            "event_id": f"LEV-{le_seq:07d}",
                            "lead_id": lid,
                            "stage": st,
                            "entered_at": _iso_ts(ts),
                        }
                    )

                # Opportunity creation from SQL lead.
                if sql_dt is None or opp_spawn_roll >= 0.92:
                    continue

                opp_created = sql_dt + timedelta(hours=opp_delay_h)
                if opp_created > window_end_dt:
                    continue

                demo_dt = opp_created + timedelta(days=demo_days)
                prop_dt = demo_dt + timedelta(days=prop_days)
                expected_close_dt = prop_dt + timedelta(days=close_days)
                close_d = expected_close_dt.date()

                # Determine scenario-specific conversion impacts.
                is_s1_opp = (
                    sid == "S1"
                    and rep["rep_id"] in ("REP-03", "REP-04")
                    and _in_date_range(close_d, date(2026, 3, 1), date(2026, 4, 30))
                )
                is_s4_opp = (
                    sid == "S4"
                    and reg == "SA"
                    and seg == "Mid-Market"
                    and _in_date_range(close_d, date(2026, 4, 1), date(2026, 6, 30))
                )

                p_demo = 0.83
                p_prop = 0.77
                p_prop_win = 0.70  # 0.83 * 0.77 * 0.70 ~= 44.7% overall baseline win rate.
                if is_s1_opp:
                    p_prop_win = 0.24  # ~15.3% overall win rate.
                elif is_s4_opp:
                    p_prop_win = 0.24  # ~15.3% overall win rate.

                opp_seq += 1
                oid = f"OPP-{opp_seq:06d}"
                acv = round(base_mrr * 12.0, 2)
                opp_events: list[tuple[str, datetime]] = [("Qualified", opp_created)]
                outcome = "open"
                closed_dt: datetime | None = None
                loss_reason = ""
                comp_id = ""

                if demo_roll < p_demo and demo_dt <= window_end_dt:
                    opp_events.append(("Demo", demo_dt))
                    if prop_roll < p_prop and prop_dt <= window_end_dt:
                        opp_events.append(("Proposal", prop_dt))
                        if expected_close_dt <= window_end_dt:
                            closed_dt = expected_close_dt
                            if win_roll < p_prop_win:
                                outcome = "won"
                                opp_events.append(("Closed Won", closed_dt))
                            else:
                                outcome = "lost"
                                opp_events.append(("Closed Lost", closed_dt))
                                if is_s1_opp:
                                    loss_reason = _weighted_choice(
                                        fx_rng,
                                        (
                                            ("slow_follow_up", 0.64),
                                            ("no_decision", 0.14),
                                            ("timing", 0.08),
                                            ("competitor_pricing", 0.06),
                                            ("competitor_feature", 0.04),
                                            ("poor_fit", 0.04),
                                        ),
                                    )
                                    if loss_reason in ("competitor_pricing", "competitor_feature"):
                                        comp_id = base_competitor
                                elif is_s4_opp:
                                    loss_reason = _weighted_choice(
                                        fx_rng,
                                        (
                                            ("competitor_pricing", 0.72),
                                            ("no_decision", 0.10),
                                            ("timing", 0.06),
                                            ("competitor_feature", 0.05),
                                            ("poor_fit", 0.04),
                                            ("slow_follow_up", 0.03),
                                        ),
                                    )
                                    if loss_reason == "competitor_pricing":
                                        comp_id = "COMP-ALPHA"
                                    elif loss_reason == "competitor_feature":
                                        comp_id = base_competitor
                                else:
                                    loss_reason = base_loss_reason
                                    if loss_reason in ("competitor_pricing", "competitor_feature"):
                                        comp_id = base_competitor
                    else:
                        # Lost before proposal.
                        early_lost_dt = demo_dt + timedelta(days=3)
                        if early_lost_dt <= window_end_dt:
                            outcome = "lost"
                            closed_dt = early_lost_dt
                            opp_events.append(("Closed Lost", closed_dt))
                            if is_s4_opp:
                                loss_reason = _weighted_choice(
                                    fx_rng,
                                    (
                                        ("competitor_pricing", 0.68),
                                        ("no_decision", 0.12),
                                        ("timing", 0.08),
                                        ("competitor_feature", 0.05),
                                        ("poor_fit", 0.04),
                                        ("slow_follow_up", 0.03),
                                    ),
                                )
                                if loss_reason == "competitor_pricing":
                                    comp_id = "COMP-ALPHA"
                                elif loss_reason == "competitor_feature":
                                    comp_id = base_competitor
                            else:
                                loss_reason = base_loss_reason
                                if loss_reason in ("competitor_pricing", "competitor_feature"):
                                    comp_id = base_competitor
                else:
                    # Lost before demo.
                    early_lost_dt = opp_created + timedelta(days=4)
                    if early_lost_dt <= window_end_dt:
                        outcome = "lost"
                        closed_dt = early_lost_dt
                        opp_events.append(("Closed Lost", closed_dt))
                        loss_reason = base_loss_reason
                        if loss_reason in ("competitor_pricing", "competitor_feature"):
                            comp_id = base_competitor

                opps_rows.append(
                    {
                        "scenario_id": sid,
                        "opportunity_id": oid,
                        "lead_id": lid,
                        "account_id": aid,
                        "campaign_id": cid,
                        "owner_rep_id": rep["rep_id"],
                        "owner_team": rep["team"],
                        "region": reg,
                        "segment": seg,
                        "acv_bhd": f"{acv:.2f}",
                        "created_at": _iso_ts(opp_created),
                        "closed_at": _iso_ts(closed_dt) if closed_dt else "",
                        "outcome": outcome,
                        "loss_reason": loss_reason,
                        "competitor_id": comp_id,
                    }
                )
                for st, ts in opp_events:
                    oe_seq += 1
                    opp_events_rows.append(
                        {
                            "scenario_id": sid,
                            "event_id": f"OEV-{oe_seq:07d}",
                            "opportunity_id": oid,
                            "stage": st,
                            "entered_at": _iso_ts(ts),
                        }
                    )

                if outcome != "won" or closed_dt is None:
                    continue

                # Create subscription starting shortly after deal close.
                sub_start = closed_dt.date() + timedelta(days=2)
                if sub_start > WINDOW_END:
                    continue

                is_s3_cohort = (
                    sid == "S3"
                    and _in_date_range(sub_start, date(2026, 2, 1), date(2026, 4, 30))
                )

                sub_seq += 1
                sub_id = f"SUB-{sub_seq:06d}"

                # Onboarding tickets created first so churn correlation is causally grounded.
                had_onb_sla_breach = False
                for ti in range(n_onb_tickets):
                    t_day = sub_start + timedelta(days=min(20, 2 + ti * 7))
                    if t_day > WINDOW_END:
                        continue
                    t_dt = _random_ts_on_day(rng, t_day)
                    prio = _weighted_choice(rng, (("medium", 0.50), ("high", 0.35), ("critical", 0.15)))
                    sla_tgt = SLA_TARGETS[prio]
                    b_first = round(_clamp(rng.lognormvariate(0.9, 0.45), 0.3, sla_tgt * 0.7), 2)
                    b_res = round(max(b_first + 0.5, _clamp(rng.lognormvariate(2.05, 0.45), 1.5, sla_tgt * 1.45)), 2)
                    b_csat = round(_clamp(rng.gauss(4.35, 0.42), 1.5, 5.0), 2)

                    if is_s3_cohort:
                        t_first = round(max(b_first, _clamp(fx_rng.lognormvariate(2.15, 0.38), 2.5, 28.0)), 2)
                        t_res = round(max(t_first + 2.0, _clamp(fx_rng.lognormvariate(3.55, 0.32), 14.0, 96.0)), 2)
                        t_csat = round(_clamp(fx_rng.gauss(2.45, 0.55), 1.0, 4.4), 2)
                    else:
                        t_first = b_first
                        t_res = b_res
                        t_csat = b_csat

                    breached = t_res > sla_tgt
                    if breached:
                        had_onb_sla_breach = True

                    tkt_seq += 1
                    tickets_rows.append(
                        {
                            "scenario_id": sid,
                            "ticket_id": f"TKT-{tkt_seq:07d}",
                            "subscription_id": sub_id,
                            "account_id": aid,
                            "category": "onboarding",
                            "priority": prio,
                            "created_at": _iso_ts(t_dt),
                            "first_response_hours": f"{t_first:.2f}",
                            "resolution_hours": f"{t_res:.2f}",
                            "sla_target_hours": f"{sla_tgt:.2f}",
                            "sla_breached": "true" if breached else "false",
                            "csat_score": f"{t_csat:.2f}",
                        }
                    )

                # Churn decision grounded in onboarding SLA breach.
                churn_d: date | None = None
                churn_r = ""
                if is_s3_cohort:
                    p_early = 0.52 if had_onb_sla_breach else 0.12
                    if fx_rng.random() < p_early:
                        cand_churn = sub_start + timedelta(days=fx_rng.randint(25, 86))
                        if cand_churn <= WINDOW_END:
                            churn_d = cand_churn
                            churn_r = _weighted_choice(
                                fx_rng,
                                (
                                    ("onboarding_support_issue", 0.78),
                                    ("low_adoption", 0.08),
                                    ("business_change", 0.06),
                                    ("budget_cut", 0.04),
                                    ("competitor_switch", 0.04),
                                ),
                            )
                else:
                    p_early = 0.10 if had_onb_sla_breach else 0.045
                    if base_early_churn_roll < p_early:
                        cand_churn = sub_start + timedelta(days=base_early_churn_days)
                        if cand_churn <= WINDOW_END:
                            churn_d = cand_churn
                            churn_r = base_churn_reason
                    elif base_late_churn_roll < 0.07:
                        cand_churn = sub_start + timedelta(days=base_late_churn_days)
                        if cand_churn <= WINDOW_END:
                            churn_d = cand_churn
                            churn_r = base_churn_reason

                onb_completed = sub_start + timedelta(days=(base_onb_days + 18 if is_s3_cohort else base_onb_days))
                if churn_d and onb_completed > churn_d:
                    onb_completed = None
                elif onb_completed > WINDOW_END:
                    onb_completed = None

                subs_rows.append(
                    {
                        "scenario_id": sid,
                        "subscription_id": sub_id,
                        "account_id": aid,
                        "opportunity_id": oid,
                        "campaign_id": cid,
                        "region": reg,
                        "segment": seg,
                        "mrr_bhd": f"{base_mrr:.2f}",
                        "started_at": sub_start.isoformat(),
                        "churned_at": churn_d.isoformat() if churn_d else "",
                        "churn_reason": churn_r,
                        "onboarding_completed_at": onb_completed.isoformat() if onb_completed else "",
                    }
                )
                active_subs_meta.append(
                    {
                        "subscription_id": sub_id,
                        "account_id": aid,
                        "region": reg,
                        "segment": seg,
                        "mrr_bhd": base_mrr,
                        "started_at": sub_start,
                        "churned_at": churn_d,
                        "is_seed": False,
                    }
                )

    # 4. Steady-state non-onboarding support tickets (unchanged across all scenarios).
    non_onb_rng = random.Random(seed + 50_000)
    for sub in active_subs_meta:
        start_d = max(WINDOW_START, sub["started_at"] + timedelta(days=30))
        end_d = min(WINDOW_END, sub["churned_at"] or WINDOW_END)
        if end_d <= start_d:
            continue
        span_days = (end_d - start_d).days
        n_steady = _poisson(non_onb_rng, span_days / 120.0)
        for _ in range(n_steady):
            t_day = start_d + timedelta(days=non_onb_rng.randint(0, span_days))
            t_dt = _random_ts_on_day(non_onb_rng, t_day)
            cat = _weighted_choice(non_onb_rng, (("technical", 0.50), ("billing", 0.25), ("feature_request", 0.25)))
            prio = _weighted_choice(non_onb_rng, (("low", 0.30), ("medium", 0.45), ("high", 0.20), ("critical", 0.05)))
            sla_tgt = SLA_TARGETS[prio]
            first_h = round(_clamp(non_onb_rng.lognormvariate(0.85, 0.45), 0.2, sla_tgt * 0.65), 2)
            res_h = round(max(first_h + 0.4, _clamp(non_onb_rng.lognormvariate(1.95, 0.48), 1.0, sla_tgt * 1.35)), 2)
            csat = round(_clamp(non_onb_rng.gauss(4.25, 0.48), 1.5, 5.0), 2)
            tkt_seq += 1
            tickets_rows.append(
                {
                    "scenario_id": sid,
                    "ticket_id": f"TKT-{tkt_seq:07d}",
                    "subscription_id": sub["subscription_id"],
                    "account_id": sub["account_id"],
                    "category": cat,
                    "priority": prio,
                    "created_at": _iso_ts(t_dt),
                    "first_response_hours": f"{first_h:.2f}",
                    "resolution_hours": f"{res_h:.2f}",
                    "sla_target_hours": f"{sla_tgt:.2f}",
                    "sla_breached": "true" if res_h > sla_tgt else "false",
                    "csat_score": f"{csat:.2f}",
                }
            )

    # 5. Monthly MRR ledger reconciled strictly to subscriptions.
    ledger_rows: list[dict[str, Any]] = []
    ldg_seq = 0
    for m_start in all_months:
        m_end = date(m_start.year, m_start.month, calendar.monthrange(m_start.year, m_start.month)[1])
        for sub in active_subs_meta:
            sub_start = sub["started_at"]
            churn_d = sub["churned_at"]
            mrr = sub["mrr_bhd"]
            if m_start == WINDOW_START and sub["is_seed"]:
                ldg_seq += 1
                ledger_rows.append(
                    {
                        "scenario_id": sid,
                        "ledger_id": f"LDG-{ldg_seq:07d}",
                        "ledger_month": m_start.isoformat(),
                        "subscription_id": sub["subscription_id"],
                        "account_id": sub["account_id"],
                        "movement_type": "opening_seed",
                        "amount_bhd": f"{mrr:.2f}",
                    }
                )
            elif m_start <= sub_start <= m_end and not sub["is_seed"]:
                ldg_seq += 1
                ledger_rows.append(
                    {
                        "scenario_id": sid,
                        "ledger_id": f"LDG-{ldg_seq:07d}",
                        "ledger_month": m_start.isoformat(),
                        "subscription_id": sub["subscription_id"],
                        "account_id": sub["account_id"],
                        "movement_type": "new_business",
                        "amount_bhd": f"{mrr:.2f}",
                    }
                )
                if churn_d is not None and m_start <= churn_d <= m_end:
                    ldg_seq += 1
                    ledger_rows.append(
                        {
                            "scenario_id": sid,
                            "ledger_id": f"LDG-{ldg_seq:07d}",
                            "ledger_month": m_start.isoformat(),
                            "subscription_id": sub["subscription_id"],
                            "account_id": sub["account_id"],
                            "movement_type": "churn",
                            "amount_bhd": f"{-mrr:.2f}",
                        }
                    )
            elif sub_start < m_start and (churn_d is None or churn_d >= m_start):
                ldg_seq += 1
                ledger_rows.append(
                    {
                        "scenario_id": sid,
                        "ledger_id": f"LDG-{ldg_seq:07d}",
                        "ledger_month": m_start.isoformat(),
                        "subscription_id": sub["subscription_id"],
                        "account_id": sub["account_id"],
                        "movement_type": "recurring",
                        "amount_bhd": f"{mrr:.2f}",
                    }
                )
                if churn_d is not None and m_start <= churn_d <= m_end:
                    ldg_seq += 1
                    ledger_rows.append(
                        {
                            "scenario_id": sid,
                            "ledger_id": f"LDG-{ldg_seq:07d}",
                            "ledger_month": m_start.isoformat(),
                            "subscription_id": sub["subscription_id"],
                            "account_id": sub["account_id"],
                            "movement_type": "churn",
                            "amount_bhd": f"{-mrr:.2f}",
                        }
                    )

    # 6. External signals with neutral chronological IDs and URLs.
    signals_rows = [
        {
            "scenario_id": sid,
            "signal_id": s["signal_id"],
            "published_date": s["published_date"].isoformat(),
            "signal_scope": s["signal_scope"],
            "signal_type": s["signal_type"],
            "region": s["region"],
            "segment": s["segment"],
            "competitor_id": s["competitor_id"],
            "title": s["title"],
            "summary": s["summary"],
            "source_name": s["source_name"],
            "source_url": s["source_url"],
            "is_live_ingested": "false",
        }
        for s in spec.signals
    ]

    return {
        "scenarios": scenarios_rows,
        "competitors": competitors_rows,
        "accounts": accounts_rows,
        "campaigns": campaigns_rows,
        "leads": leads_rows,
        "lead_stage_events": lead_events_rows,
        "opportunities": opps_rows,
        "opportunity_stage_events": opp_events_rows,
        "subscriptions": subs_rows,
        "support_tickets": tickets_rows,
        "campaign_daily_metrics": camp_daily_rows,
        "market_daily_metrics": market_rows,
        "mrr_ledger": ledger_rows,
        "external_signals": signals_rows,
    }


def write_scenario_files(spec: ScenarioSpec, tables: dict[str, list[dict[str, Any]]], out_root: Path, seed: int) -> None:
    sdir = out_root / spec.scenario_id
    sdir.mkdir(parents=True, exist_ok=True)
    for table_name in TABLE_ORDER:
        rows = tables[table_name]
        csv_path = sdir / f"{table_name}.csv"
        if not rows:
            raise ValueError(f"Table {table_name} generated 0 rows for {spec.scenario_id}")
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    fixture_meta = {
        "scenario_id": spec.scenario_id,
        "name": spec.name,
        "description": spec.description,
        "industry_pack": "b2b_saas",
        "currency": "BHD",
        "window_start": WINDOW_START.isoformat(),
        "window_end": WINDOW_END.isoformat(),
        "analysis_start": spec.analysis_start.isoformat(),
        "analysis_end": spec.analysis_end.isoformat(),
        "baseline_start": spec.baseline_start.isoformat(),
        "baseline_end": spec.baseline_end.isoformat(),
        "default_entry_mode": spec.default_entry_mode,
        "trigger_question": spec.trigger_question,
        "seed": seed,
    }
    (sdir / "fixture.json").write_text(json.dumps(fixture_meta, indent=2), encoding="utf-8")

    # Strictly offline evaluation file — never loaded into PostgreSQL or exposed via API.
    ground_truth = {
        "scenario_id": spec.scenario_id,
        "expected_anomaly": spec.expected_anomaly,
        "expected_root_causes": list(spec.expected_root_causes),
        "corroborated_signal_ids": list(spec.corroborated_signal_ids),
        "red_herring_signal_ids": list(spec.distractor_signal_ids),
    }
    (sdir / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")


def generate_all(seed: int = 42, out_root: Path = GENERATED_ROOT) -> None:
    out_root.mkdir(parents=True, exist_ok=True)
    for spec in SCENARIO_SPECS:
        tables = generate_scenario(spec, seed=seed)
        write_scenario_files(spec, tables, out_root, seed=seed)
        print(
            f"Generated {spec.scenario_id:8s} | accounts={len(tables['accounts']):5d} "
            f"leads={len(tables['leads']):5d} opps={len(tables['opportunities']):5d} "
            f"subs={len(tables['subscriptions']):4d} tickets={len(tables['support_tickets']):5d} "
            f"ledger={len(tables['mrr_ledger']):5d}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic BDI scenario CSV fixtures.")
    parser.add_argument("--seed", type=int, default=42, help="PRNG seed (default: 42)")
    parser.add_argument("--out", type=Path, default=GENERATED_ROOT, help="Output directory")
    args = parser.parse_args()
    generate_all(seed=args.seed, out_root=args.out)


if __name__ == "__main__":
    main()
