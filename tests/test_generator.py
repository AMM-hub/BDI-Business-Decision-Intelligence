"""Generator integrity, reproducibility, causal media independence, and anti-leakage tests."""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pytest

from data_gen.generator import (
    GENERATED_ROOT,
    SCENARIO_SPECS,
    TABLE_ORDER,
    generate_scenario,
)

SPEC_BY_ID = {spec.scenario_id: spec for spec in SCENARIO_SPECS}
FORBIDDEN_SIGNAL_TOKENS = ("rh", "red-herring", "red_herring", "distractor")


def _read_csv(scenario_id: str, table: str) -> list[dict[str, str]]:
    path = GENERATED_ROOT / scenario_id / f"{table}.csv"
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_generated_files_present_for_all_scenarios() -> None:
    for spec in SCENARIO_SPECS:
        sdir = GENERATED_ROOT / spec.scenario_id
        assert sdir.exists(), f"Missing directory {sdir}"
        for table in TABLE_ORDER:
            assert (sdir / f"{table}.csv").exists(), f"Missing {table}.csv for {spec.scenario_id}"
        assert (sdir / "fixture.json").exists()
        assert (sdir / "ground_truth.json").exists()


def test_deterministic_reproducibility_seed_42() -> None:
    spec = SPEC_BY_ID["S2"]
    run_a = generate_scenario(spec, seed=42)
    run_b = generate_scenario(spec, seed=42)
    for table in TABLE_ORDER:
        assert run_a[table] == run_b[table], f"Non-deterministic output in {table}"


def test_foreign_key_integrity_across_all_scenarios() -> None:
    for spec in SCENARIO_SPECS:
        sid = spec.scenario_id
        competitors = {r["competitor_id"] for r in _read_csv(sid, "competitors")}
        accounts = {r["account_id"] for r in _read_csv(sid, "accounts")}
        campaigns = {r["campaign_id"] for r in _read_csv(sid, "campaigns")}
        leads = {r["lead_id"] for r in _read_csv(sid, "leads")}
        opps = {r["opportunity_id"] for r in _read_csv(sid, "opportunities")}
        subs = {r["subscription_id"] for r in _read_csv(sid, "subscriptions")}

        for r in _read_csv(sid, "leads"):
            assert r["campaign_id"] in campaigns
            assert r["account_id"] in accounts
        for r in _read_csv(sid, "lead_stage_events"):
            assert r["lead_id"] in leads
        for r in _read_csv(sid, "opportunities"):
            assert r["lead_id"] in leads
            assert r["account_id"] in accounts
            assert r["campaign_id"] in campaigns
            if r["competitor_id"]:
                assert r["competitor_id"] in competitors
        for r in _read_csv(sid, "opportunity_stage_events"):
            assert r["opportunity_id"] in opps
        for r in _read_csv(sid, "subscriptions"):
            assert r["account_id"] in accounts
            assert r["opportunity_id"] in opps
            assert r["campaign_id"] in campaigns
        for r in _read_csv(sid, "support_tickets"):
            assert r["subscription_id"] in subs
            assert r["account_id"] in accounts
        for r in _read_csv(sid, "mrr_ledger"):
            assert r["subscription_id"] in subs
            assert r["account_id"] in accounts
        for r in _read_csv(sid, "external_signals"):
            if r["competitor_id"]:
                assert r["competitor_id"] in competitors
        for r in _read_csv(sid, "finance_invoices"):
            assert r["account_id"] in accounts
            assert r["subscription_id"] in subs
        for r in _read_csv(sid, "service_deliveries"):
            assert r["account_id"] in accounts
            assert r["subscription_id"] in subs
        for r in _read_csv(sid, "legal_contracts"):
            assert r["opportunity_id"] in opps
            assert r["account_id"] in accounts


def test_stage_event_chronology_monotonic() -> None:
    lead_rank = {"Lead": 0, "MQL": 1, "SQL": 2, "Disqualified": 2}
    opp_rank = {"Qualified": 0, "Demo": 1, "Proposal": 2, "Closed Won": 3, "Closed Lost": 3}

    for sid in ("BASELINE", "S1", "S2", "S3", "S4"):
        lead_events: dict[str, list[tuple[str, datetime]]] = {}
        for r in _read_csv(sid, "lead_stage_events"):
            lead_events.setdefault(r["lead_id"], []).append((r["stage"], datetime.fromisoformat(r["entered_at"])))
        for lid, seq in lead_events.items():
            for i in range(1, len(seq)):
                assert seq[i][1] >= seq[i - 1][1], f"Lead {lid} timestamp went backward in {sid}"
                assert lead_rank[seq[i][0]] > lead_rank[seq[i - 1][0]], f"Lead {lid} invalid stage order in {sid}"

        opp_events: dict[str, list[tuple[str, datetime]]] = {}
        for r in _read_csv(sid, "opportunity_stage_events"):
            opp_events.setdefault(r["opportunity_id"], []).append((r["stage"], datetime.fromisoformat(r["entered_at"])))
        for oid, seq in opp_events.items():
            for i in range(1, len(seq)):
                assert seq[i][1] >= seq[i - 1][1], f"Opp {oid} timestamp went backward in {sid}"
                assert opp_rank[seq[i][0]] > opp_rank[seq[i - 1][0]], f"Opp {oid} invalid stage order in {sid}"


def test_s2_cam02_media_independent_of_quality_collapse() -> None:
    start, end = date(2025, 11, 1), date(2026, 1, 31)

    def summarize(sid: str) -> tuple[float, int, int, float]:
        spend = 0.0
        imps = 0
        clicks = 0
        for r in _read_csv(sid, "campaign_daily_metrics"):
            if r["campaign_id"] == "CAM-02" and start <= date.fromisoformat(r["metric_date"]) <= end:
                spend += float(r["spend_bhd"])
                imps += int(r["impressions"])
                clicks += int(r["clicks"])
        icps = [
            float(r["icp_score"])
            for r in _read_csv(sid, "leads")
            if r["campaign_id"] == "CAM-02" and start <= datetime.fromisoformat(r["created_at"]).date() <= end
        ]
        return spend, imps, clicks, sum(icps) / len(icps)

    b_spend, b_imps, b_clicks, b_icp = summarize("BASELINE")
    s_spend, s_imps, s_clicks, s_icp = summarize("S2")

    assert s_spend == pytest.approx(b_spend, rel=0.001)
    assert s_imps == b_imps
    assert s_clicks == b_clicks
    assert b_icp - s_icp >= 20.0


def test_no_red_herring_label_leakage_in_external_signals() -> None:
    for spec in SCENARIO_SPECS:
        rows = _read_csv(spec.scenario_id, "external_signals")
        for row in rows:
            for col, val in row.items():
                lowered = val.lower()
                # Check exact token boundaries for short token "rh".
                tokens = [t.strip(".,:;()[]{}'\"") for t in lowered.replace("-", " ").replace("_", " ").replace("/", " ").split()]
                assert "rh" not in tokens, f"Leaked 'RH' token in {spec.scenario_id}.external_signals.{col}={val}"
                for bad in ("red-herring", "red_herring", "distractor"):
                    assert bad not in lowered, f"Leaked '{bad}' in {spec.scenario_id}.external_signals.{col}={val}"


def test_unified_reason_taxonomies_present_in_baseline() -> None:
    base_loss = Counter(r["loss_reason"] for r in _read_csv("BASELINE", "opportunities") if r["loss_reason"])
    base_churn = Counter(r["churn_reason"] for r in _read_csv("BASELINE", "subscriptions") if r["churn_reason"])
    base_delay = Counter(r["delay_reason"] for r in _read_csv("BASELINE", "service_deliveries") if r["delay_reason"])
    base_defect = Counter(r["defect_cause"] for r in _read_csv("BASELINE", "product_releases") if r["defect_cause"])
    base_inc = Counter(r["incident_type"] for r in _read_csv("BASELINE", "it_incidents") if r["incident_type"])
    base_po_delay = Counter(r["delay_cause"] for r in _read_csv("BASELINE", "procurement_orders") if r["delay_cause"])
    base_blocker = Counter(r["blocker_type"] for r in _read_csv("BASELINE", "legal_contracts") if r["blocker_type"])

    assert len(base_loss) == 6
    assert len(base_churn) == 5
    assert len(base_delay) == 5
    assert len(base_defect) == 5
    assert len(base_inc) == 5
    assert len(base_po_delay) == 5
    assert len(base_blocker) == 5
    for tax in (base_loss, base_churn, base_delay, base_defect, base_inc, base_po_delay, base_blocker):
        for val, cnt in tax.items():
            assert val == val.lower() and " " not in val
            assert cnt > 0

    for spec in SCENARIO_SPECS:
        if spec.scenario_id == "BASELINE":
            continue
        scen_loss = {r["loss_reason"] for r in _read_csv(spec.scenario_id, "opportunities") if r["loss_reason"]}
        scen_churn = {r["churn_reason"] for r in _read_csv(spec.scenario_id, "subscriptions") if r["churn_reason"]}
        scen_delay = {r["delay_reason"] for r in _read_csv(spec.scenario_id, "service_deliveries") if r["delay_reason"]}
        scen_defect = {r["defect_cause"] for r in _read_csv(spec.scenario_id, "product_releases") if r["defect_cause"]}
        scen_inc = {r["incident_type"] for r in _read_csv(spec.scenario_id, "it_incidents") if r["incident_type"]}
        scen_po_delay = {r["delay_cause"] for r in _read_csv(spec.scenario_id, "procurement_orders") if r["delay_cause"]}
        scen_blocker = {r["blocker_type"] for r in _read_csv(spec.scenario_id, "legal_contracts") if r["blocker_type"]}
        assert scen_loss.issubset(base_loss.keys()), f"Unseen loss_reason in {spec.scenario_id}: {scen_loss - base_loss.keys()}"
        assert scen_churn.issubset(base_churn.keys()), f"Unseen churn_reason in {spec.scenario_id}: {scen_churn - base_churn.keys()}"
        assert scen_delay.issubset(base_delay.keys()), f"Unseen delay_reason in {spec.scenario_id}: {scen_delay - base_delay.keys()}"
        assert scen_defect.issubset(base_defect.keys()), f"Unseen defect_cause in {spec.scenario_id}: {scen_defect - base_defect.keys()}"
        assert scen_inc.issubset(base_inc.keys()), f"Unseen incident_type in {spec.scenario_id}: {scen_inc - base_inc.keys()}"
        assert scen_po_delay.issubset(base_po_delay.keys()), f"Unseen delay_cause in {spec.scenario_id}: {scen_po_delay - base_po_delay.keys()}"
        assert scen_blocker.issubset(base_blocker.keys()), f"Unseen blocker_type in {spec.scenario_id}: {scen_blocker - base_blocker.keys()}"


def test_s6_year2_seasonal_window_and_baseline_parity() -> None:
    fixture = json.loads((GENERATED_ROOT / "S6" / "fixture.json").read_text(encoding="utf-8"))
    gt = json.loads((GENERATED_ROOT / "S6" / "ground_truth.json").read_text(encoding="utf-8"))
    assert fixture["analysis_start"] == "2026-07-01"
    assert fixture["analysis_end"] == "2026-08-31"
    assert fixture["baseline_start"] == "2025-07-01"
    assert fixture["baseline_end"] == "2025-08-31"
    assert gt["expected_anomaly"] is False
    assert gt["expected_root_causes"] == []

    # Operational tables excluding scenarios and external_signals must match BASELINE row-for-row after stripping scenario_id.
    op_tables = [t for t in TABLE_ORDER if t not in ("scenarios", "external_signals")]
    for table in op_tables:
        base_rows = [{k: v for k, v in r.items() if k != "scenario_id"} for r in _read_csv("BASELINE", table)]
        s6_rows = [{k: v for k, v in r.items() if k != "scenario_id"} for r in _read_csv("S6", table)]
        assert base_rows == s6_rows, f"S6 operational table {table} diverged from BASELINE"
        assert _sha256_file(GENERATED_ROOT / "S6" / f"{table}.csv") != _sha256_file(GENERATED_ROOT / "BASELINE" / f"{table}.csv")


def test_ground_truth_excluded_from_fixture_json() -> None:
    forbidden_keys = {"expected_anomaly", "expected_root_causes", "red_herring_signal_ids", "corroborated_signal_ids"}
    for spec in SCENARIO_SPECS:
        fixture = json.loads((GENERATED_ROOT / spec.scenario_id / "fixture.json").read_text(encoding="utf-8"))
        assert forbidden_keys.isdisjoint(fixture.keys())
