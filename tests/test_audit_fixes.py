"""Regression tests for the Honesty & Correctness Audit (Items 1-10)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.app.actions_engine import _measure_post_window_metric
from backend.app.ai.case_chat import answer_case_question
from backend.app.ai.llm_client import LLMConfig
from backend.app.ai.pipeline import _offline_stage1_synthesizer, run_investigation_pipeline
from backend.app.analytics.db import fetch_all, fetch_one, get_conn
from backend.app.analytics.investigator_bundle import build_evidence_bundle
from backend.app.governance import build_synthetic_board_plan, ensure_default_governance_seeds
from backend.app.main import app
from data_gen.generator import TABLE_ORDER


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as tc:
        yield tc


def _delete_scenario(conn: psycopg.Connection, scenario_id: str) -> None:
    with conn.cursor() as cur:
        for tbl in reversed(TABLE_ORDER):
            cur.execute(f"DELETE FROM {tbl} WHERE scenario_id = %s", (scenario_id,))


def _clone_s1_swapped_to_rep07_rep08(conn: psycopg.Connection, target_sid: str) -> None:
    """Clone S1 into target_sid and swap REP-03<->REP-07, REP-04<->REP-08, Team-KSA<->Team-UAE, SA<->AE."""
    _delete_scenario(conn, target_sid)
    with conn.cursor() as cur:
        cols_sc = [
            r["column_name"]
            for r in fetch_all(
                conn,
                """
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'scenarios'
                ORDER BY ordinal_position
                """,
            )
        ]
        sel_sc = ["%s AS scenario_id" if c == "scenario_id" else c for c in cols_sc]
        cur.execute(
            f"INSERT INTO scenarios ({', '.join(cols_sc)}) SELECT {', '.join(sel_sc)} FROM scenarios WHERE scenario_id = 'S1'",
            (target_sid,),
        )
        for tbl in TABLE_ORDER:
            if tbl == "scenarios":
                continue
            cols = [
                r["column_name"]
                for r in fetch_all(
                    conn,
                    """
                    SELECT column_name FROM information_schema.columns
                    WHERE table_schema = 'public' AND table_name = %s
                    ORDER BY ordinal_position
                    """,
                    (tbl,),
                )
            ]
            sel = ["%s AS scenario_id" if c == "scenario_id" else c for c in cols]
            cur.execute(
                f"INSERT INTO {tbl} ({', '.join(cols)}) SELECT {', '.join(sel)} FROM {tbl} WHERE scenario_id = 'S1'",
                (target_sid,),
            )

        # Swap REP-03<->REP-07 and REP-04<->REP-08 along with team/region on those reps' leads & opportunities.
        cur.execute(
            """
            UPDATE leads
            SET assigned_rep_id = CASE assigned_rep_id
                    WHEN 'REP-03' THEN 'REP-07'
                    WHEN 'REP-07' THEN 'REP-03'
                    WHEN 'REP-04' THEN 'REP-08'
                    WHEN 'REP-08' THEN 'REP-04'
                END,
                assigned_team = CASE assigned_rep_id
                    WHEN 'REP-03' THEN 'Team-UAE'
                    WHEN 'REP-04' THEN 'Team-UAE'
                    WHEN 'REP-07' THEN 'Team-KSA'
                    WHEN 'REP-08' THEN 'Team-KSA'
                END,
                region = CASE assigned_rep_id
                    WHEN 'REP-03' THEN 'AE'
                    WHEN 'REP-04' THEN 'AE'
                    WHEN 'REP-07' THEN 'SA'
                    WHEN 'REP-08' THEN 'SA'
                END
            WHERE scenario_id = %s
              AND assigned_rep_id IN ('REP-03', 'REP-04', 'REP-07', 'REP-08')
            """,
            (target_sid,),
        )
        cur.execute(
            """
            UPDATE opportunities
            SET owner_rep_id = CASE owner_rep_id
                    WHEN 'REP-03' THEN 'REP-07'
                    WHEN 'REP-07' THEN 'REP-03'
                    WHEN 'REP-04' THEN 'REP-08'
                    WHEN 'REP-08' THEN 'REP-04'
                END,
                owner_team = CASE owner_rep_id
                    WHEN 'REP-03' THEN 'Team-UAE'
                    WHEN 'REP-04' THEN 'Team-UAE'
                    WHEN 'REP-07' THEN 'Team-KSA'
                    WHEN 'REP-08' THEN 'Team-KSA'
                END,
                region = CASE owner_rep_id
                    WHEN 'REP-03' THEN 'AE'
                    WHEN 'REP-04' THEN 'AE'
                    WHEN 'REP-07' THEN 'SA'
                    WHEN 'REP-08' THEN 'SA'
                END
            WHERE scenario_id = %s
              AND owner_rep_id IN ('REP-03', 'REP-04', 'REP-07', 'REP-08')
            """,
            (target_sid,),
        )
        # Refresh planner stats so queries over freshly cloned TEST_S1_REPS stay sub-second.
        for tbl in (
            "leads", "lead_stage_events", "opportunities", "opportunity_stage_events",
            "subscriptions", "support_tickets", "finance_invoices", "service_deliveries",
            "mrr_ledger", "product_releases", "it_incidents", "procurement_orders", "legal_contracts",
            "campaign_daily_metrics", "market_daily_metrics",
        ):
            cur.execute(f"ANALYZE {tbl}")


def test_item1_no_hardcoded_targets_and_swapped_s1_names_rep07_rep08() -> None:
    forbidden = ("REP-03", "REP-04", "CAM-02", "SUP-RIYADH-IOT", "COMP-ALPHA")
    for rel in (
        "backend/app/ai/pipeline.py",
        "backend/app/ai/case_chat.py",
        "backend/app/actions_engine.py",
    ):
        text = Path(rel).read_text(encoding="utf-8")
        for tok in forbidden:
            assert tok not in text, f"Hardcoded target '{tok}' found in {rel}"

    sid = "TEST_S1_REPS"
    with get_conn() as conn:
        _clone_s1_swapped_to_rep07_rep08(conn, sid)
        conn.commit()
    try:
        brief, _ = run_investigation_pipeline(sid, llm_config=LLMConfig(provider="offline_deterministic"))
        assert brief.verification_report is not None and brief.verification_report.passed is True

        claims_text = " ".join(c.statement for c in brief.claims)
        fb_text = " ".join(f"{f.entity_id} {f.coaching_or_action_feedback}" for f in brief.team_execution_feedback)
        actions_text = " ".join(f"{a.target_entity} {a.action}" for a in brief.recommended_actions)
        challenge_text = " ".join(f"{ch.hypothesis_tested} {ch.evidence_reason}" for ch in brief.challenge_log)

        for blob in (claims_text, fb_text, actions_text):
            assert "REP-07" in blob and "REP-08" in blob
            assert "REP-03" not in blob and "REP-04" not in blob
            assert "Team-KSA" not in blob
        assert "Team-UAE" in actions_text
        assert "REP-03" not in challenge_text and "REP-04" not in challenge_text

        chat = answer_case_question(sid, "Why are REP-07 and REP-08 losing proposals?")
        assert chat.verified_postgres is True
        assert "REP-07" in chat.answer and "REP-08" in chat.answer
        assert "REP-03" not in chat.answer and "REP-04" not in chat.answer

        with get_conn() as conn:
            val_rep, src = _measure_post_window_metric(
                conn, sid, "median_first_response_hours", date(2026, 3, 1), date(2026, 4, 30), "REP-07, REP-08"
            )
            direct = fetch_one(
                conn,
                """
                SELECT ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (
                    ORDER BY EXTRACT(EPOCH FROM (first_response_at - created_at)) / 3600.0
                )::numeric, 3) AS val
                FROM leads
                WHERE scenario_id = %s
                  AND first_response_at IS NOT NULL
                  AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s
                  AND assigned_rep_id IN ('REP-07', 'REP-08')
                """,
                (sid, date(2026, 3, 1), date(2026, 4, 30)),
            )
        assert src == "leads"
        assert val_rep == pytest.approx(float(direct["val"]), abs=0.01)
    finally:
        with get_conn() as conn:
            _delete_scenario(conn, sid)
            conn.commit()


def test_item2_no_rigged_other_unclassified_claims_in_stage1() -> None:
    for i in range(1, 13):
        sid = f"S{i}"
        bundle = build_evidence_bundle(sid)
        draft = _offline_stage1_synthesizer(bundle)
        assert all(c.root_cause_code != "other_unclassified" for c in draft.claims), (
            f"Stage 1 emitted rigged other_unclassified claim in {sid}"
        )
        if sid == "S6":
            assert draft.anomaly_confirmed is False
            assert draft.claims == []


def test_item3_reversed_dates_422_and_empty_window_insufficient_data(client: TestClient) -> None:
    rev_a = client.post(
        "/api/scenarios/S1/investigate",
        json={"analysis_start": "2026-05-01", "analysis_end": "2026-03-01"},
    )
    assert rev_a.status_code == 422

    rev_b = client.post(
        "/api/scenarios/S1/investigate",
        json={"baseline_start": "2026-02-01", "baseline_end": "2025-11-01"},
    )
    assert rev_b.status_code == 422

    rev_ov = client.get("/api/scenarios/S1/overview?analysis_start=2026-05-01&analysis_end=2026-03-01")
    assert rev_ov.status_code == 422

    empty = client.post(
        "/api/scenarios/S1/investigate",
        json={"analysis_start": "2030-01-01", "analysis_end": "2030-03-31"},
    )
    assert empty.status_code == 200
    body = empty.json()
    assert body["insufficient_data"] is True
    assert body["anomaly_confirmed"] is False
    assert "insufficient data" in body["headline_summary"].lower()
    assert "incident confirmed" not in body["headline_summary"].lower()
    assert body["claims"] == []
    assert body["verification_report"]["passed"] is True


def test_item4_mrr_mean_delta_matches_displayed_values(client: TestClient) -> None:
    s1_delta = 0.0
    for i in range(1, 13):
        ov = client.get(f"/api/scenarios/S{i}/overview")
        assert ov.status_code == 200
        mrr = ov.json()["mrr_bridge"]
        assert mrr["new_business_mean_delta_bhd"] == pytest.approx(
            round(mrr["analysis_avg_new_business_bhd"] - mrr["baseline_avg_new_business_bhd"], 2),
            abs=0.01,
        )
        assert mrr["churn_mean_delta_bhd"] == pytest.approx(
            round(mrr["analysis_avg_churn_bhd"] - mrr["baseline_avg_churn_bhd"], 2),
            abs=0.01,
        )
        if i == 1:
            s1_delta = mrr["new_business_mean_delta_bhd"]
            assert s1_delta < -5000.0

    chat = answer_case_question("S1", "Summarize the MRR overview for this scenario")
    new_metric = next(m for m in chat.cited_metrics if m.label == "Avg New Business MRR")
    assert f"{s1_delta:+,.0f}" in new_metric.delta


def test_item5_independent_synthetic_board_plan(client: TestClient) -> None:
    plan_a = build_synthetic_board_plan(seed=202501)
    plan_b = build_synthetic_board_plan(seed=202501)
    assert plan_a == plan_b
    assert len(plan_a) == 24

    with get_conn() as conn:
        ensure_default_governance_seeds(conn)
        conn.commit()
        base_mrr = fetch_all(
            conn,
            """
            SELECT ledger_month,
                   COALESCE(SUM(CASE WHEN movement_type = 'new_business' THEN amount_bhd ELSE 0 END), 0) AS new_biz,
                   COALESCE(SUM(CASE WHEN movement_type = 'churn' THEN ABS(amount_bhd) ELSE 0 END), 0) AS churn
            FROM mrr_ledger WHERE scenario_id = 'BASELINE'
            GROUP BY ledger_month ORDER BY ledger_month
            """,
        )
        buds = fetch_all(conn, "SELECT * FROM operating_budgets ORDER BY budget_month")

    assert len(buds) == 24
    assert all(b["plan_origin"] in ("synthetic_seeded_v3", "manual_edit") for b in buds)
    new_ratios = [
        round(float(b["target_new_business_mrr_bhd"]) / max(1.0, float(m["new_biz"])), 4)
        for b, m in zip(buds, base_mrr)
    ]
    assert not all(abs(r - 1.02) < 0.002 for r in new_ratios)

    pl = client.get("/api/scenarios/S1/planning").json()
    assert pl["budget_vs_actuals"]["is_synthetic_plan"] is True
    assert "Synthetic Board Plan" in pl["budget_vs_actuals"]["plan_source_label"]


def test_item6_simulator_real_window_days_no_floor_and_assumptions(client: TestClient) -> None:
    s1_bundle = build_evidence_bundle("S1")
    rec_rev = float(s1_bundle.department_diagnostics["finance"].summary_kpis["recognized_revenue_bhd"])
    expected_wc = round(rec_rev / 61.0 * 15.0, 2)
    wrong_90d_wc = round(rec_rev / 90.0 * 15.0, 2)

    s1_wc = client.post(
        "/api/scenarios/S1/simulate",
        headers={"X-BDI-Role": "CFO"},
        json={"sim_type": "working_capital_ops", "params": {"dso_reduction_days": 15, "delay_reduction_pct": 50}},
    )
    assert s1_wc.status_code == 200
    body = s1_wc.json()
    assert body["window_days"] == 61
    assert body["simulated_metrics"]["released_working_capital_bhd"] == pytest.approx(expected_wc, abs=0.05)
    assert abs(body["simulated_metrics"]["released_working_capital_bhd"] - wrong_90d_wc) > 1000.0
    assert body["simulated_metrics"]["prevented_churn_arr_bhd"] == 0.0
    assert len(body["assumptions"]) >= 3

    s6_hc = client.post(
        "/api/scenarios/S6/simulate",
        headers={"X-BDI-Role": "CFO"},
        json={"sim_type": "headcount_capacity", "params": {"added_ftes": 2}},
    )
    assert s6_hc.status_code == 200
    hc = s6_hc.json()
    assert hc["baseline_metrics"]["recoverable_exposure_bhd"] == 0.0
    assert hc["simulated_metrics"]["payback_months"] is None
    assert len(hc["assumptions"]) >= 3

    for sim_type, params in (
        ("pricing_discount", {"discount_pct": 10, "win_rate_lift_pp": 5}),
        ("marketing_reallocation", {"shift_pct": 30}),
    ):
        resp = client.post("/api/scenarios/S1/simulate", headers={"X-BDI-Role": "CFO"}, json={"sim_type": sim_type, "params": params})
        assert resp.status_code == 200
        assert len(resp.json()["assumptions"]) >= 3


def test_item7_missing_and_unknown_role_rejected_with_403(client: TestClient) -> None:
    write_calls = [
        ("PATCH", "/api/scenarios/S4/competitors/COMP-ALPHA", {"is_watched": False}),
        ("POST", "/api/scenarios/S4/signals/sync-live", {}),
        ("POST", "/api/actions", {"scenario_id": "S1", "title": "x", "owner_dept": "sales"}),
        ("PATCH", "/api/actions/ACT-001", {"status": "open"}),
        ("POST", "/api/actions/ACT-001/verify", {}),
        ("POST", "/api/scenarios/S1/simulate", {"sim_type": "pricing_discount", "params": {}}),
        ("POST", "/api/upload/ingest", {"table": "finance_invoices", "csv_text": "", "workspace_id": "LIVE_X"}),
        ("PATCH", "/api/alerts/rules/ALR-FIN-01", {"enabled": False}),
        ("POST", "/api/alerts/scan", {"scenario_id": "S1"}),
        ("PATCH", "/api/alerts/events/EVT-FAKE/ack", {}),
        ("POST", "/api/alerts/digest", {"scenario_ids": ["S1"]}),
        ("POST", "/api/alerts/events/EVT-FAKE/dispatch", {}),
        ("PATCH", "/api/planning/budgets/2026-03-01", {"target_dso_days": 30}),
        ("GET", "/api/scenarios/S1/board-deck.pptx", None),
    ]
    for method, path, payload in write_calls:
        for hdrs in ({}, {"X-BDI-Role": "HACKER"}):
            if method == "GET":
                resp = client.get(path, headers=hdrs)
            elif method == "POST":
                resp = client.post(path, headers=hdrs, json=payload)
            else:
                resp = client.patch(path, headers=hdrs, json=payload)
            assert resp.status_code == 403, f"Expected 403 on {method} {path} with headers={hdrs}, got {resp.status_code}"


def test_item8_invalid_inputs_return_422_never_500(client: TestClient) -> None:
    hdr = {"X-BDI-Role": "CEO"}
    assert client.post(
        "/api/scenarios/S1/simulate",
        headers=hdr,
        json={"sim_type": "headcount_capacity", "params": {"added_ftes": "abc"}},
    ).status_code == 422
    assert client.post(
        "/api/scenarios/S1/simulate",
        headers=hdr,
        json={"sim_type": "bogus_model", "params": {}},
    ).status_code == 422
    assert client.post(
        "/api/scenarios/S1/simulate",
        headers=hdr,
        json={"sim_type": "pricing_discount", "params": {"discount_pct": 999}},
    ).status_code == 422
    assert client.post(
        "/api/scenarios/S1/simulate",
        headers=hdr,
        json={"sim_type": "pricing_discount", "params": {"unknown_param": 1}},
    ).status_code == 422
    assert client.post(
        "/api/actions",
        headers=hdr,
        json={"scenario_id": "S1", "title": "bad", "priority": "urgent", "status": "open"},
    ).status_code == 422
    assert client.patch(
        "/api/alerts/rules/ALR-FIN-01",
        headers=hdr,
        json={"operator": "eq"},
    ).status_code == 422
    assert client.patch(
        "/api/alerts/rules/ALR-FIN-01",
        headers=hdr,
        json={"channel": "sms"},
    ).status_code == 422
    assert client.patch(
        "/api/planning/budgets/2026-03-01",
        headers=hdr,
        json={"target_gross_margin_pct": 150},
    ).status_code == 422


def test_item9_ask_ai_out_of_scope_and_keyword_mode_label(client: TestClient) -> None:
    for dept in (None, "marketing"):
        resp = client.post(
            "/api/scenarios/S1/ask",
            json={"question": "What is the weather in Tokyo tomorrow?", "department_scope": dept},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["evidence_tier"] == "out_of_scope"
        assert body["cited_metrics"] == []
        assert body["cited_records"] == []
        assert body["verified_postgres"] is False
        assert body["provider_used"] == "keyword_router"
        assert body["routing_mode"] == "keyword_rules"
        assert body["is_live_llm"] is False

    in_scope = client.post("/api/scenarios/S1/ask", json={"question": "Why are REP-03 and REP-04 losing proposals?"}).json()
    assert in_scope["provider_used"] == "keyword_router"
    assert in_scope["routing_mode"] == "keyword_rules"
    assert in_scope["is_live_llm"] is False


def test_item10_audit_log_append_only_trigger() -> None:
    with get_conn() as conn:
        ensure_default_governance_seeds(conn)
        conn.commit()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO audit_log (actor_role, action_type, scenario_id, resource_ref, details_json)
                VALUES ('SYSTEM', 'trigger_test', NULL, 'audit_log_check', '{}'::jsonb)
                RETURNING audit_id
                """
            )
            row = cur.fetchone()
            audit_id = row["audit_id"] if isinstance(row, dict) else row[0]

            for stmt, params in (
                ("UPDATE audit_log SET action_type = 'tampered' WHERE audit_id = %s", (audit_id,)),
                ("DELETE FROM audit_log WHERE audit_id = %s", (audit_id,)),
                ("TRUNCATE TABLE audit_log", ()),
            ):
                cur.execute("SAVEPOINT sp_audit_guard")
                with pytest.raises(psycopg.errors.RaiseException):
                    cur.execute(stmt, params)
                cur.execute("ROLLBACK TO SAVEPOINT sp_audit_guard")
        conn.rollback()


def test_item13_synthetic_data_realism_bounds() -> None:
    with get_conn() as conn:
        monthly = fetch_all(
            conn,
            """
            SELECT ledger_month,
                   COALESCE(SUM(CASE WHEN movement_type = 'opening_seed' THEN amount_bhd ELSE 0 END), 0) AS opening_seed,
                   COALESCE(SUM(CASE WHEN movement_type = 'new_business' THEN amount_bhd ELSE 0 END), 0) AS new_biz,
                   COALESCE(SUM(CASE WHEN movement_type = 'churn' THEN ABS(amount_bhd) ELSE 0 END), 0) AS churn
            FROM mrr_ledger
            WHERE scenario_id = 'BASELINE'
            GROUP BY ledger_month
            ORDER BY ledger_month
            """,
        )
        funnel = fetch_one(
            conn,
            """
            SELECT
                (SELECT COALESCE(SUM(spend_bhd), 0) FROM campaign_daily_metrics WHERE scenario_id = 'BASELINE') AS spend_24m,
                (SELECT COALESCE(SUM(acv_bhd), 0) FROM opportunities WHERE scenario_id = 'BASELINE' AND outcome = 'won' AND (closed_at AT TIME ZONE 'Asia/Bahrain')::date >= DATE '2025-01-01') AS arr_24m,
                (SELECT COUNT(*) FROM opportunities WHERE scenario_id = 'BASELINE' AND outcome = 'won' AND (closed_at AT TIME ZONE 'Asia/Bahrain')::date >= DATE '2025-01-01') AS won_24m
            """,
        )

    assert len(monthly) == 24
    opening_m1 = float(monthly[0]["opening_seed"])
    running = 0.0
    grrs: list[float] = []
    for row in monthly:
        starting = running + float(row["opening_seed"])
        new_b = float(row["new_biz"])
        churn = float(row["churn"])
        if starting > 0:
            grrs.append(1.0 - churn / starting)
        running = starting + new_b - churn
    end_m24 = running
    growth_mult = end_m24 / opening_m1
    avg_grr = sum(grrs) / len(grrs)

    spend_24m = float(funnel["spend_24m"])
    arr_24m = float(funnel["arr_24m"])
    won_24m = int(funnel["won_24m"])
    arr_to_spend = arr_24m / spend_24m
    avg_mrr_won = (arr_24m / won_24m) / 12.0
    cac = spend_24m / won_24m
    payback_mo = cac / (avg_mrr_won * 0.78)

    assert 1.5 <= growth_mult <= 4.0, f"Unrealistic 24m MRR growth multiple: {growth_mult:.2f}x"
    assert 0.95 <= avg_grr <= 0.992, f"Unrealistic avg monthly GRR: {avg_grr:.4f}"
    assert 1.5 <= arr_to_spend <= 6.0, f"Unrealistic 24m Booked ARR / Spend: {arr_to_spend:.2f}x"
    assert 2.5 <= payback_mo <= 12.0, f"Unrealistic implied CAC payback (months): {payback_mo:.2f}"
