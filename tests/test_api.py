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
    assert set(["BASELINE", "S1", "S2", "S3", "S4", "S5", "S6"]).issubset(body["loaded_scenarios"])
    assert body["registered_departments"] == ["marketing", "sales", "support"]

    depts = client.get("/api/departments")
    assert depts.status_code == 200
    assert [d["department_id"] for d in depts.json()["departments"]] == ["marketing", "sales", "support"]

    packs = client.get("/api/industry-packs")
    assert packs.status_code == 200
    assert len(packs.json()["industry_packs"]) == 4


def test_scenarios_endpoint_excludes_ground_truth(client: TestClient) -> None:
    res = client.get("/api/scenarios")
    assert res.status_code == 200
    scenarios = res.json()["scenarios"]
    assert [s["scenario_id"] for s in scenarios] == ["S1", "S2", "S3", "S4", "S5", "S6"]
    forbidden = {"expected_anomaly", "expected_root_causes", "red_herring_signal_ids", "corroborated_signal_ids"}
    for sc in scenarios:
        assert forbidden.isdisjoint(sc.keys())


def test_overview_and_department_explorer_endpoints(client: TestClient) -> None:
    ov = client.get("/api/scenarios/S2/overview")
    assert ov.status_code == 200
    assert ov.json()["departments"]["marketing"]["health_status"] == "critical"

    for slug in ("marketing", "sales", "support"):
        resp = client.get(f"/api/scenarios/S1/departments/{slug}")
        assert resp.status_code == 200
        assert resp.json()["metadata"]["department_id"] == slug

    assert client.get("/api/scenarios/S1/departments/nonexistent").status_code == 404


def test_competitors_watchlist_toggle_and_live_sync_gate(client: TestClient) -> None:
    comp = client.get("/api/scenarios/S4/competitors")
    assert comp.status_code == 200
    assert any(c["competitor_id"] == "COMP-ALPHA" for c in comp.json()["competitors"])

    p_off = client.patch("/api/scenarios/S4/competitors/COMP-ALPHA", json={"is_watched": False})
    assert p_off.status_code == 200
    assert p_off.json()["competitor"]["is_watched"] is False

    # Restore original watchlist state.
    p_on = client.patch("/api/scenarios/S4/competitors/COMP-ALPHA", json={"is_watched": True})
    assert p_on.status_code == 200
    assert p_on.json()["competitor"]["is_watched"] is True

    # Live sync must remain gated off by default.
    sync_resp = client.post("/api/scenarios/S4/signals/sync-live", json={})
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
    }
    for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
        resp = client.get(f"/api/scenarios/{sid}/data-health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["scenario_id"] == sid
        assert data["window"] == "2025-01-01 to 2026-12-31"
        assert data["timezone"] == "Asia/Bahrain"
        assert data["currency"] == "BHD"
        assert set(data["table_counts"].keys()) == expected_tables
        assert len(data["table_counts"]) == 14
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
