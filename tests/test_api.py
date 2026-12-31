"""FastAPI integration tests against live PostgreSQL 16 (port 5435)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as tc:
        yield tc


def test_health_and_dynamic_metadata_endpoints(client: TestClient) -> None:
    h = client.get("/api/health")
    assert h.status_code == 200
    body = h.json()
    assert body["database"] == "connected"
    assert set(["BASELINE", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"]).issubset(body["loaded_scenarios"])
    expected_depts = [
        "marketing", "sales", "support", "finance", "operations",
        "hr_capacity", "product", "it_infra", "procurement", "legal_compliance",
    ]
    assert body["registered_departments"] == expected_depts

    depts = client.get("/api/departments")
    assert depts.status_code == 200
    assert [d["department_id"] for d in depts.json()["departments"]] == expected_depts

    fx = client.get("/api/fx-rates")
    assert fx.status_code == 200
    fx_body = fx.json()
    assert fx_body["base_currency"] == "BHD"
    assert {"BHD", "SAR", "AED", "KWD", "USD"}.issubset({r["currency"] for r in fx_body["rates"]})

    packs = client.get("/api/industry-packs")
    assert packs.status_code == 200
    assert len(packs.json()["industry_packs"]) == 4


def test_scenarios_endpoint_excludes_ground_truth(client: TestClient) -> None:
    res = client.get("/api/scenarios")
    assert res.status_code == 200
    scenarios = res.json()["scenarios"]
    ids = [s["scenario_id"] for s in scenarios]
    assert ["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"] == [i for i in ids if i.startswith("S")]
    forbidden = {"expected_anomaly", "expected_root_causes", "red_herring_signal_ids", "corroborated_signal_ids"}
    for sc in scenarios:
        assert forbidden.isdisjoint(sc.keys())


def test_overview_and_department_explorer_endpoints(client: TestClient) -> None:
    ov = client.get("/api/scenarios/S2/overview")
    assert ov.status_code == 200
    assert ov.json()["departments"]["marketing"]["health_status"] == "critical"

    for slug in ("marketing", "sales", "support", "finance", "operations", "hr_capacity", "product", "it_infra", "procurement", "legal_compliance"):
        resp = client.get(f"/api/scenarios/S1/departments/{slug}")
        assert resp.status_code == 200
        assert resp.json()["metadata"]["department_id"] == slug

    assert client.get("/api/scenarios/S1/departments/nonexistent").status_code == 404


def test_competitors_watchlist_toggle_and_live_sync_gate(client: TestClient) -> None:
    comp = client.get("/api/scenarios/S4/competitors")
    assert comp.status_code == 200
    assert any(c["competitor_id"] == "COMP-ALPHA" for c in comp.json()["competitors"])

    p_off = client.patch("/api/scenarios/S4/competitors/COMP-ALPHA", headers={"X-BDI-Role": "CEO"}, json={"is_watched": False})
    assert p_off.status_code == 200
    assert p_off.json()["competitor"]["is_watched"] is False

    # Restore original watchlist state.
    p_on = client.patch("/api/scenarios/S4/competitors/COMP-ALPHA", headers={"X-BDI-Role": "CEO"}, json={"is_watched": True})
    assert p_on.status_code == 200
    assert p_on.json()["competitor"]["is_watched"] is True

    # Live sync must remain gated off by default (valid role supplied).
    sync_resp = client.post("/api/scenarios/S4/signals/sync-live", headers={"X-BDI-Role": "CEO"}, json={})
    assert sync_resp.status_code == 403


def test_cached_investigations_evidence_drawer_and_benchmark(client: TestClient) -> None:
    for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
        inv = client.get(f"/api/scenarios/{sid}/investigation")
        assert inv.status_code == 200
        data = inv.json()
        assert data["verification_report"]["passed"] is True
        assert data["verification_report"]["citation_grounding_rate"] == 1.0
        assert data["verification_report"]["arithmetic_match_rate"] == 1.0

    # S6 cached brief confirms no incident.
    s6 = client.get("/api/scenarios/S6/investigation").json()
    assert s6["anomaly_confirmed"] is False

    # On-demand offline deterministic re-run works; live provider blocked when ENABLE_LIVE_LLM=false.
    live_blocked = client.post("/api/scenarios/S1/investigate", json={"provider": "openai_compatible"})
    assert live_blocked.status_code == 403

    det_ok = client.post("/api/scenarios/S1/investigate", json={"provider": "offline_deterministic"})
    assert det_ok.status_code == 200
    assert det_ok.json()["verification_report"]["passed"] is True

    # Evidence drawer fetches real PostgreSQL rows and rejects ground_truth.
    ev = client.get("/api/scenarios/S4/evidence/external_signals?ids=SIG-2026-001")
    assert ev.status_code == 200
    assert ev.json()["returned_count"] == 1
    assert ev.json()["rows"][0]["competitor_id"] == "COMP-ALPHA"
    assert client.get("/api/scenarios/S4/evidence/ground_truth?ids=S4").status_code == 400

    bm = client.get("/api/benchmark")
    assert bm.status_code == 200
    assert bm.json()["overall_passed"] is True


def test_overview_active_causal_path_and_explorer_rollups(client: TestClient) -> None:
    s2_ov = client.get("/api/scenarios/S2/overview")
    assert s2_ov.status_code == 200
    s2_data = s2_ov.json()
    for required in ("scenario_id", "name", "currency", "analysis_window", "baseline_window", "mrr_bridge", "departments", "active_causal_path"):
        assert required in s2_data
    s2_active_edges = {(e["from"], e["to"]) for e in s2_data["active_causal_path"]["edges"] if e["active"]}
    assert s2_active_edges == {
        ("avg_icp_score", "mql_to_sql_rate"),
        ("mql_to_sql_rate", "attributed_pipeline_bhd"),
        ("attributed_pipeline_bhd", "mrr_new_business"),
    }

    s6_ov = client.get("/api/scenarios/S6/overview")
    assert s6_ov.status_code == 200
    s6_cp = s6_ov.json()["active_causal_path"]
    assert all(not e["active"] for e in s6_cp["edges"])
    assert all(n["status"] == "normal" for n in s6_cp["nodes"])

    assert client.get("/api/scenarios/UNKNOWN/overview").status_code == 404

    sales_exp = client.get("/api/scenarios/S1/departments/sales")
    assert sales_exp.status_code == 200
    teams = sales_exp.json()["explorer"]["teams"]
    assert [t["team"] for t in teams] == ["Team-BH", "Team-KSA", "Team-UAE"]
    assert all(t["booked_new_arr_bhd"] > 0 for t in teams)

    mkt_exp = client.get("/api/scenarios/S2/departments/marketing")
    assert mkt_exp.status_code == 200
    monthly_trend = mkt_exp.json()["explorer"]["monthly_trend"]
    assert len(monthly_trend) == 24
    assert monthly_trend[0]["month"] == "2025-01"
    assert monthly_trend[-1]["month"] == "2026-12"


def test_brief_markdown_export_endpoint(client: TestClient) -> None:
    expected_tokens = {
        "S1": ["INCIDENT CONFIRMED", "REP-03", "REP-04", "OPP-"],
        "S2": ["INCIDENT CONFIRMED", "CAM-02", "LEAD-"],
        "S3": ["INCIDENT CONFIRMED", "TKT-", "SUB-"],
        "S4": ["INCIDENT CONFIRMED", "COMP-ALPHA", "SIG-2026-001", "Competitor Counter-Move Playbook"],
        "S5": ["INCIDENT CONFIRMED", "SIG-2026-001", "market_demand_index"],
        "S6": ["NORMAL SEASONALITY", "PostgreSQL Verification Summary", "PASSED"],
    }
    for sid, tokens in expected_tokens.items():
        resp = client.get(f"/api/scenarios/{sid}/brief.md")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/markdown")
        body = resp.text
        assert "ground_truth" not in body.lower()
        assert "expected_root_causes" not in body.lower()
        assert "## Adversarial Challenge Log" in body
        assert "## Recommended Executive Actions" in body
        assert "## PostgreSQL Verification Summary" in body
        for tok in tokens:
            assert tok in body, f"Expected token '{tok}' in {sid}/brief.md"

        # Every cited record ID from the verified cached brief must appear in the rendered Markdown brief.
        cached = client.get(f"/api/scenarios/{sid}/investigation").json()
        for claim in cached.get("claims", []):
            for rc in claim.get("record_citations", []):
                for rid in rc.get("ids", []):
                    assert rid in body, f"Missing cited record ID {rid} in {sid}/brief.md"

    assert client.get("/api/scenarios/UNKNOWN/brief.md").status_code == 404


def test_data_health_endpoint_all_scenarios(client: TestClient) -> None:
    expected_tables = {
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
    }
    for sid in ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12"):
        resp = client.get(f"/api/scenarios/{sid}/data-health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["scenario_id"] == sid
        assert data["window"] == "2025-01-01 to 2026-12-31"
        assert data["timezone"] == "Asia/Bahrain"
        assert data["currency"] == "BHD"
        assert set(data["table_counts"].keys()) == expected_tables
        assert len(data["table_counts"]) == 21
        assert set(data["governance_counts"].keys()) == {"action_items", "alert_rules", "alert_events", "audit_log", "operating_budgets"}
        assert all(v > 0 for v in data["table_counts"].values())
        assert "ground_truth" not in data["table_counts"]
        assert isinstance(data["mrr_ledger_variance_bhd"], float)
        assert data["mrr_ledger_variance_bhd"] <= 0.05
        assert data["mrr_reconciled"] is True
        assert data["cohort_90d_maturity_cutoff"] == "2026-10-02"
        assert data["stage_event_tables_active"] is True

    assert client.get("/api/scenarios/UNKNOWN/data-health").status_code == 404


def test_case_ai_ask_endpoint_grounded_across_scenarios(client: TestClient) -> None:
    s1 = client.post("/api/scenarios/S1/ask", json={"question": "Why are REP-03 and REP-04 losing proposals?"})
    assert s1.status_code == 200
    b1 = s1.json()
    assert b1["verified_postgres"] is True
    assert "REP-03" in b1["answer"] and "REP-04" in b1["answer"]
    assert any(r["table"] == "opportunities" and len(r["ids"]) > 0 for r in b1["cited_records"])
    assert len(b1["follow_up_prompts"]) == 3

    s2 = client.post(
        "/api/scenarios/S2/ask",
        json={"question": "Explain CAM-02 media vs lead quality", "department_scope": "marketing"},
    )
    assert s2.status_code == 200
    b2 = s2.json()
    assert b2["verified_postgres"] is True
    assert "CAM-02" in b2["answer"]
    assert any(r["table"] == "campaigns" for r in b2["cited_records"])

    s4 = client.post("/api/scenarios/S4/ask", json={"question": "What counter-strategy should we run against COMP-ALPHA?"})
    assert s4.status_code == 200
    b4 = s4.json()
    assert b4["verified_postgres"] is True
    assert "COMP-ALPHA" in b4["answer"]
    assert "SIG-2026-001" in b4["answer"]
    assert "SIG-2026-002" in b4["answer"]

    s6 = client.post("/api/scenarios/S6/ask", json={"question": "Is Summer 2026 a real incident or seasonality?"})
    assert s6.status_code == 200
    b6 = s6.json()
    assert b6["verified_postgres"] is True
    assert b6["evidence_tier"] == "normal_seasonality"
    assert "ground_truth" not in b6["answer"].lower()

    assert client.post("/api/scenarios/S1/ask", json={"question": "   "}).status_code == 400
    assert client.post("/api/scenarios/S1/ask", json={"question": "Why?", "provider": "openai_compatible"}).status_code == 403
    assert client.post("/api/scenarios/UNKNOWN/ask", json={"question": "Why?"}).status_code == 404


def test_v2_command_center_actions_simulator_upload_alerts_and_rbac(client: TestClient) -> None:
    # 1. Roles endpoint
    roles = client.get("/api/roles")
    assert roles.status_code == 200
    assert {r["role_id"] for r in roles.json()["roles"]} >= {"CEO", "CFO", "VP_SALES", "CHRO"}

    # 2. Actions CRUD + Post-window SQL verification
    created = client.post(
        "/api/actions",
        headers={"X-BDI-Role": "CFO"},
        json={
            "scenario_id": "S7",
            "title": "Test CFO discount gate",
            "owner_dept": "finance",
            "target_entity": "AE Mid-Market",
            "target_metric_id": "gross_margin_pct",
            "baseline_metric_value": 71.5,
            "target_metric_value": 77.0,
            "estimated_impact_bhd": 15000,
        },
    )
    assert created.status_code == 200
    act_id = created.json()["action"]["action_id"]

    # RBAC check: VP_MARKETING cannot modify finance actions.
    forbidden = client.patch(
        f"/api/actions/{act_id}",
        headers={"X-BDI-Role": "VP_MARKETING"},
        json={"status": "implemented"},
    )
    assert forbidden.status_code == 403

    verified = client.post(f"/api/actions/{act_id}/verify", headers={"X-BDI-Role": "CFO"})
    assert verified.status_code == 200
    assert verified.json()["action"]["verified_metric_value"] is not None

    # Clean up test action row.
    from backend.app.analytics.db import get_conn
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM action_items WHERE action_id = %s", (act_id,))
        conn.commit()

    # 3. All 4 What-If deterministic simulations
    for sim_type, params in (
        ("pricing_discount", {"discount_pct": 12, "win_rate_lift_pp": 5}),
        ("headcount_capacity", {"added_ftes": 2, "monthly_cost_bhd": 1600, "ramp_months": 3}),
        ("marketing_reallocation", {"shift_pct": 30}),
        ("working_capital_ops", {"dso_reduction_days": 15, "delay_reduction_pct": 50}),
    ):
        sim = client.post("/api/scenarios/S7/simulate", headers={"X-BDI-Role": "CFO"}, json={"sim_type": sim_type, "params": params})
        assert sim.status_code == 200
        assert len(sim.json()["formula_disclosures"]) >= 1

    # 4. Alert rule RBAC (VP_SALES denied, CEO allowed) + S6 seasonality suppression
    assert client.patch("/api/alerts/rules/ALR-FIN-01", headers={"X-BDI-Role": "VP_SALES"}, json={"enabled": False}).status_code == 403
    s6_scan = client.post("/api/alerts/scan", headers={"X-BDI-Role": "CEO"}, json={"scenario_id": "S6"})
    assert s6_scan.status_code == 200
    assert s6_scan.json()["suppressed_by_seasonality_guard"] is True
    assert s6_scan.json()["alerts_triggered"] == 0

    # 5. CSV template, validate (never overwriting S1-S12), ingest into LIVE_TEST_WS, verify live fallback, and clean up.
    tpl = client.get("/api/upload/template/finance_invoices")
    assert tpl.status_code == 200
    val = client.post("/api/upload/validate", json={"table": "finance_invoices", "csv_text": tpl.text})
    assert val.status_code == 200
    assert val.json()["valid"] is True
    assert client.post(
        "/api/upload/ingest",
        headers={"X-BDI-Role": "CFO"},
        json={"table": "finance_invoices", "csv_text": tpl.text, "workspace_id": "S1", "workspace_name": "bad"},
    ).status_code == 400

    ing = client.post(
        "/api/upload/ingest",
        headers={"X-BDI-Role": "CFO"},
        json={
            "table": "finance_invoices",
            "csv_text": tpl.text,
            "workspace_id": "LIVE_TEST_WS",
            "workspace_name": "Temporary Upload Verification",
        },
    )
    assert ing.status_code == 200
    assert ing.json()["scenario_id"] == "LIVE_TEST_WS"
    assert ing.json()["rows_loaded"] == 3

    try:
        live_inv = client.get("/api/scenarios/LIVE_TEST_WS/investigation")
        assert live_inv.status_code == 200
        assert live_inv.json()["verification_report"]["passed"] is True
    finally:
        from data_gen.generator import TABLE_ORDER
        with get_conn() as conn:
            with conn.cursor() as cur:
                for tbl in reversed(TABLE_ORDER):
                    cur.execute(f"DELETE FROM {tbl} WHERE scenario_id = %s", ("LIVE_TEST_WS",))
            conn.commit()

    # 6. Audit log populated
    aud = client.get("/api/audit-log?limit=20")
    assert aud.status_code == 200
    assert len(aud.json()["entries"]) > 0

    # 7. New S7-S12 cached investigations, brief.md exports & Case AI Q&A grounded in Postgres
    for sid, expected_tok in (
        ("S7", "finance_discount_margin_erosion"),
        ("S8", "operations_fulfillment_backlog"),
        ("S9", "hr_team_capacity_deficit"),
        ("S10", "product_release_defect_spike"),
        ("S11", "procurement_supplier_cost_slippage"),
        ("S12", "legal_contract_redline_bottleneck"),
    ):
        inv = client.get(f"/api/scenarios/{sid}/investigation")
        assert inv.status_code == 200
        assert inv.json()["verification_report"]["passed"] is True
        md = client.get(f"/api/scenarios/{sid}/brief.md")
        assert md.status_code == 200
        assert expected_tok in md.text

    s10_ai = client.post("/api/scenarios/S10/ask", json={"question": "Show product release defects and MTTR"})
    assert s10_ai.status_code == 200
    assert s10_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "product_releases" for r in s10_ai.json()["cited_records"])

    s10_it = client.post("/api/scenarios/S10/ask", json={"question": "Show API P95 latency and SLA credits"})
    assert s10_it.status_code == 200
    assert s10_it.json()["verified_postgres"] is True
    assert any(r["table"] == "it_incidents" for r in s10_it.json()["cited_records"])

    s11_ai = client.post("/api/scenarios/S11/ask", json={"question": "Which supplier drove procurement lead-time slippage?"})
    assert s11_ai.status_code == 200
    assert s11_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "procurement_orders" for r in s11_ai.json()["cited_records"])

    s12_ai = client.post("/api/scenarios/S12/ask", json={"question": "Show legal contract redline bottleneck for AE Enterprise"})
    assert s12_ai.status_code == 200
    assert s12_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "legal_contracts" for r in s12_ai.json()["cited_records"])

    rules = client.get("/api/alerts/rules")
    assert rules.status_code == 200
    assert len(rules.json()["rules"]) == 10

    s7_ai = client.post("/api/scenarios/S7/ask", json={"question": "Show finance margin erosion and DSO"})
    assert s7_ai.status_code == 200
    assert s7_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "finance_invoices" for r in s7_ai.json()["cited_records"])

    s8_ai = client.post("/api/scenarios/S8/ask", json={"question": "Show Saudi fulfillment delays and early churn"})
    assert s8_ai.status_code == 200
    assert s8_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "service_deliveries" for r in s8_ai.json()["cited_records"])

    s9_ai = client.post("/api/scenarios/S9/ask", json={"question": "Which desks show vacancy and workload deficits?"})
    assert s9_ai.status_code == 200
    assert s9_ai.json()["verified_postgres"] is True
    assert any(r["table"] == "team_capacity_monthly" for r in s9_ai.json()["cited_records"])


def test_v3_planning_budget_forecast_rbac_and_pptx_board_deck(client: TestClient) -> None:
    import io
    from pptx import Presentation

    # 1. Operating budgets seeded (24 months).
    buds = client.get("/api/planning/budgets")
    assert buds.status_code == 200
    rows = buds.json()["budgets"]
    assert len(rows) == 24
    mar_2026 = next(r for r in rows if r["budget_month"] == "2026-03-01")
    orig_target = mar_2026["target_new_business_mrr_bhd"]
    orig_origin = mar_2026.get("plan_origin", "synthetic_seeded_v3")

    # 2. RBAC: VP_SALES blocked (403); CFO permitted (200), then restored.
    assert client.patch(
        "/api/planning/budgets/2026-03-01",
        headers={"X-BDI-Role": "VP_SALES"},
        json={"target_new_business_mrr_bhd": orig_target + 5000.0},
    ).status_code == 403

    updated = client.patch(
        "/api/planning/budgets/2026-03-01",
        headers={"X-BDI-Role": "CFO"},
        json={"target_new_business_mrr_bhd": orig_target + 5000.0},
    )
    assert updated.status_code == 200
    assert updated.json()["budget"]["target_new_business_mrr_bhd"] == pytest.approx(orig_target + 5000.0, abs=0.01)

    restored = client.patch(
        "/api/planning/budgets/2026-03-01",
        headers={"X-BDI-Role": "CFO"},
        json={"target_new_business_mrr_bhd": orig_target},
    )
    assert restored.status_code == 200
    from backend.app.analytics.db import get_conn
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE operating_budgets SET plan_origin = %s WHERE budget_month = DATE '2026-03-01'",
                (orig_origin,),
            )
        conn.commit()

    # 3. Budget vs Actuals + 90-day risk forecast: S7 positive risk vs S6 clean zero risk.
    s7 = client.get("/api/scenarios/S7/planning")
    assert s7.status_code == 200
    s7_body = s7.json()
    assert len(s7_body["budget_vs_actuals"]["window_scorecard"]) == 8
    assert s7_body["risk_forecast_90d"]["cumulative_90d_mrr_at_risk_bhd"] > 0
    assert len(s7_body["risk_forecast_90d"]["horizons"]) == 3

    s6 = client.get("/api/scenarios/S6/planning")
    assert s6.status_code == 200
    s6_fc = s6.json()["risk_forecast_90d"]
    assert s6_fc["anomaly_detected"] is False
    assert s6_fc["cumulative_90d_mrr_at_risk_bhd"] == 0.0
    assert s6_fc["cumulative_90d_gp_at_risk_bhd"] == 0.0

    # 4. Native 6-slide OOXML .pptx Board Deck export check.
    for sid, expected_token in (("S1", "REP-03"), ("S6", "NORMAL SEASONALITY"), ("S10", "Product & Engineering"), ("S12", "Legal, Risk & Compliance")):
        resp = client.get(f"/api/scenarios/{sid}/board-deck.pptx", headers={"X-BDI-Role": "CEO"})
        assert resp.status_code == 200
        assert "presentationml.presentation" in resp.headers["content-type"]
        prs = Presentation(io.BytesIO(resp.content))
        assert len(prs.slides) == 6
        all_text = "\n".join(
            shape.text for slide in prs.slides for shape in slide.shapes if shape.has_text_frame
        ) + "\n".join(
            cell.text
            for slide in prs.slides
            for shape in slide.shapes
            if shape.has_table
            for row in shape.table.rows
            for cell in row.cells
        )
        assert expected_token in all_text
        assert "ground_truth" not in all_text.lower()


def test_v33_13_upload_tables_9_actions_digest_and_webhook_preview(client: TestClient) -> None:
    # 1. All 13 uploadable CSV tables including V3 tables.
    tbls_resp = client.get("/api/upload/tables")
    assert tbls_resp.status_code == 200
    tbl_names = {t["table"] for t in tbls_resp.json()["tables"]}
    assert len(tbl_names) == 13
    assert {"product_releases", "it_incidents", "procurement_orders", "legal_contracts"}.issubset(tbl_names)

    for tbl in ("product_releases", "legal_contracts"):
        tpl = client.get(f"/api/upload/template/{tbl}")
        assert tpl.status_code == 200
        val = client.post("/api/upload/validate", json={"table": tbl, "csv_text": tpl.text})
        assert val.status_code == 200
        assert val.json()["valid"] is True

    # 2. All 9 seeded executive actions including S10-S12 (CTO & GENERAL_COUNSEL).
    acts = client.get("/api/actions")
    assert acts.status_code == 200
    act_ids = {a["action_id"] for a in acts.json()["actions"]}
    assert {f"ACT-{i:03d}" for i in range(1, 10)}.issubset(act_ids)

    # 3. Health exposes alert_webhooks_enabled flag; Digest RBAC enforced; S6 suppressed; webhook returns preview_only.
    health = client.get("/api/health").json()
    assert "alert_webhooks_enabled" in health

    assert client.post(
        "/api/alerts/digest",
        headers={"X-BDI-Role": "VP_SALES"},
        json={"scenario_ids": ["S1", "S6", "S10"]},
    ).status_code == 403

    digest = client.post(
        "/api/alerts/digest",
        headers={"X-BDI-Role": "CEO"},
        json={"scenario_ids": ["S1", "S6", "S10"], "dispatch_webhooks": False},
    )
    assert digest.status_code == 200
    db = digest.json()
    assert db["scenarios_scanned"] == 3
    assert db["seasonality_suppressed"] == 1
    assert db["total_alerts_triggered"] >= 1
    assert "BDI Executive Anomaly Digest" in db["markdown_digest"]

    by_sid = {r["scenario_id"]: r for r in db["per_scenario"]}
    assert by_sid["S6"]["suppressed_by_seasonality_guard"] is True
    assert by_sid["S6"]["alerts_triggered"] == 0

    created_events = [eid for r in db["per_scenario"] for eid in r["event_ids"]]
    try:
        ev_id = created_events[0]
        disp = client.post(f"/api/alerts/events/{ev_id}/dispatch", headers={"X-BDI-Role": "CEO"})
        assert disp.status_code == 200
        assert disp.json()["mode"] == "preview_only"
        assert disp.json()["dispatched"] is False
    finally:
        from backend.app.analytics.db import get_conn
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM alert_events WHERE event_id = ANY(%s)", (created_events,))
            conn.commit()
