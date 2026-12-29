"""Phase 1 release gate tests — live PostgreSQL deterministic diagnostics across S1-S6 with zero LLM calls."""

from __future__ import annotations

import json

import pytest

from backend.app.analytics.base_department import DepartmentRegistry
from backend.app.analytics.db import close_pool, fetch_evidence_rows, get_conn
from backend.app.analytics.departments import create_default_registry
from backend.app.analytics.investigator_bundle import build_evidence_bundle
from backend.app.analytics.metrics_registry import load_industry_packs, load_metric_registry


@pytest.fixture(scope="module", autouse=True)
def _cleanup_pool():
    yield
    close_pool()


def test_metric_registry_and_industry_packs_loaded() -> None:
    reg = load_metric_registry()
    assert reg.currency == "BHD"
    assert reg.gross_margin_assumption == 0.78
    assert len(reg.metrics) >= 35
    assert len(reg.lag_edges) >= 8

    packs = {p["pack_id"]: p for p in load_industry_packs()}
    assert {"b2b_saas", "banking", "telecom", "manufacturing"}.issubset(packs.keys())
    assert packs["b2b_saas"]["status"] == "active"


def test_department_registry_dynamic_discovery() -> None:
    registry = create_default_registry()
    assert isinstance(registry, DepartmentRegistry)
    ids = registry.list_ids()
    assert ids == [
        "marketing",
        "sales",
        "support",
        "finance",
        "operations",
        "hr_capacity",
        "product",
        "it_infra",
        "procurement",
        "legal_compliance",
    ]
    metas = registry.list_departments()
    assert all(m.kpi_ids and m.primary_tables for m in metas)


def test_allowlisted_evidence_lookup_and_rejection() -> None:
    with get_conn() as conn:
        rows = fetch_evidence_rows(conn, "S4", "external_signals", ["SIG-2026-001"])
        assert len(rows) == 1
        assert rows[0]["competitor_id"] == "COMP-ALPHA"
        with pytest.raises(ValueError):
            fetch_evidence_rows(conn, "S4", "ground_truth", ["x"])


def test_s1_detects_rep03_rep04_execution_gap_and_rejects_uae_signal() -> None:
    bundle = build_evidence_bundle("S1")
    assert bundle.anomaly_detected is True
    assert "sales" in bundle.primary_anomaly_departments

    sales = bundle.department_diagnostics["sales"]
    exec_reps = {b.entity_id for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "execution_gap"}
    assert {"REP-03", "REP-04"}.issubset(exec_reps), f"Expected REP-03 & REP-04, got {exec_reps}"
    assert sales.recoverable_impact_bhd > 0

    for rep_id in ("REP-03", "REP-04"):
        bn = next(b for b in sales.bottlenecks if b.entity_id == rep_id)
        assert bn.metrics["med_resp_hrs"] > bn.metrics["baseline_med_resp_hrs"] * 3.0
        assert bn.metrics["proposal_to_win_rate"] < bn.metrics["baseline_proposal_to_win_rate"] - 0.20

    # Distractor UAE Enterprise signal must be marked no_overlap.
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"

    # JSON serializable cleanly.
    payload = json.dumps(bundle.model_dump(mode="json"))
    assert "REP-03" in payload and "REP-04" in payload


def test_s2_detects_cam02_media_quality_divergence_and_rejects_bh_signal() -> None:
    bundle = build_evidence_bundle("S2")
    assert bundle.anomaly_detected is True
    assert "marketing" in bundle.primary_anomaly_departments

    mkt = bundle.department_diagnostics["marketing"]
    cam02_list = [b for b in mkt.bottlenecks if b.entity_id == "CAM-02"]
    assert len(cam02_list) == 1
    cam02 = cam02_list[0]
    assert cam02.classification == "media_quality_divergence"
    assert cam02.metrics["media_stable"] is True
    assert cam02.metrics["avg_icp_score"] < cam02.metrics["baseline_avg_icp_score"] - 20.0
    assert cam02.metrics["mql_to_sql_rate"] < cam02.metrics["baseline_mql_to_sql_rate"] - 0.20

    # Cohort tracer must trace CAM-02 across Nov 2025 - Jan 2026.
    traced_months = {c.cohort_month for c in bundle.cohort_traces.flagged_campaign_cohorts if c.entity_scope == "CAM-02"}
    assert {"2025-11", "2025-12", "2026-01"}.issubset(traced_months)

    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2025-001"].corroboration_status == "no_overlap"

    json.dumps(bundle.model_dump(mode="json"))


def test_s3_detects_onboarding_sla_and_early_churn_and_rejects_macro_signal() -> None:
    bundle = build_evidence_bundle("S3")
    assert bundle.anomaly_detected is True
    assert "support" in bundle.primary_anomaly_departments

    sup = bundle.department_diagnostics["support"]
    assert len(sup.bottlenecks) >= 1
    onb = sup.bottlenecks[0]
    assert onb.classification == "onboarding_sla_breakdown"
    assert onb.metrics["onboarding_sla_breach_rate"] >= 0.40
    assert onb.metrics["onboarding_csat"] <= 3.1
    assert onb.metrics["early_90d_churn_rate"] >= 0.25
    assert onb.metrics["early_90d_churned_subs"] >= 40
    assert onb.metrics["breached_cohort_churn_rate"] > onb.metrics["clean_cohort_churn_rate"] + 0.15

    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"

    json.dumps(bundle.model_dump(mode="json"))


def test_s4_detects_sa_midmarket_competitor_pressure_and_corroborates_alpha() -> None:
    bundle = build_evidence_bundle("S4")
    assert bundle.anomaly_detected is True
    assert "sales" in bundle.primary_anomaly_departments

    sales = bundle.department_diagnostics["sales"]
    exec_reps = {b.entity_id for b in sales.bottlenecks if b.entity_type == "rep" and b.classification == "execution_gap"}
    assert exec_reps == set(), f"Unexpected execution_gap rep(s) in S4: {exec_reps}"
    rs_hits = [b for b in sales.bottlenecks if b.entity_id == "SA::Mid-Market"]
    assert len(rs_hits) == 1
    sa_mm = rs_hits[0]
    assert sa_mm.classification == "external_competitor_drag"
    assert sa_mm.metrics["overall_win_rate"] < sa_mm.metrics["baseline_overall_win_rate"] - 0.18
    assert sa_mm.metrics["competitor_pricing_loss_share"] > sa_mm.metrics["baseline_competitor_pricing_loss_share"] + 0.35

    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "corroborated"
    assert sigs["SIG-2026-001"].competitor_id == "COMP-ALPHA"
    assert sigs["SIG-2026-002"].corroboration_status == "no_overlap"

    json.dumps(bundle.model_dump(mode="json"))


def test_s5_detects_cross_region_demand_shock_with_healthy_execution() -> None:
    bundle = build_evidence_bundle("S5")
    assert bundle.anomaly_detected is True
    assert "external_market" in bundle.primary_anomaly_departments

    ext = bundle.external_corroboration
    assert ext.cross_region_demand_shock is True
    assert sum(1 for r in ext.regional_market_checks if r.is_contracted) == 3
    assert ext.lead_volume_test.is_significant is True
    assert ext.lead_volume_test.direction == "lower"

    # Internal execution departments remain clean (no false blame on marketing quality/sales/support).
    assert bundle.department_diagnostics["marketing"].bottlenecks == []
    assert bundle.department_diagnostics["sales"].bottlenecks == []
    assert bundle.department_diagnostics["support"].bottlenecks == []

    sigs = {s.signal_id: s for s in ext.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "corroborated"
    assert sigs["SIG-2026-002"].corroboration_status == "no_overlap"

    json.dumps(bundle.model_dump(mode="json"))


def test_s6_yoy_seasonal_baseline_produces_no_alarm() -> None:
    bundle = build_evidence_bundle("S6")
    assert bundle.anomaly_detected is False
    assert bundle.primary_anomaly_departments == []
    assert bundle.external_corroboration.cross_region_demand_shock is False
    for dept_id, res in bundle.department_diagnostics.items():
        assert res.bottlenecks == [], f"Unexpected bottleneck in S6.{dept_id}: {res.bottlenecks}"

    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"

    json.dumps(bundle.model_dump(mode="json"))


def test_active_causal_path_across_all_scenarios_s1_to_s6() -> None:
    expected_edges: dict[str, set[tuple[str, str]]] = {
        "S1": {
            ("median_first_response_hours", "proposal_to_win_rate"),
            ("proposal_to_win_rate", "booked_new_arr"),
        },
        "S2": {
            ("avg_icp_score", "mql_to_sql_rate"),
            ("mql_to_sql_rate", "attributed_pipeline_bhd"),
            ("attributed_pipeline_bhd", "mrr_new_business"),
        },
        "S3": {
            ("onboarding_sla_breach_rate", "onboarding_csat"),
            ("onboarding_sla_breach_rate", "early_90d_churn_rate"),
            ("early_90d_churn_rate", "mrr_churn"),
        },
        "S4": {
            ("competitor_mention_loss_share", "overall_win_rate"),
            ("proposal_to_win_rate", "booked_new_arr"),
        },
        "S5": {
            ("market_demand_index", "leads_generated"),
        },
        "S6": set(),
    }

    expected_anomalous: dict[str, set[str]] = {
        "S1": {"median_first_response_hours", "proposal_to_win_rate"},
        "S2": {"avg_icp_score", "mql_to_sql_rate"},
        "S3": {"onboarding_sla_breach_rate", "onboarding_csat", "early_90d_churn_rate"},
        "S4": {"competitor_mention_loss_share", "overall_win_rate", "proposal_to_win_rate"},
        "S5": {"market_demand_index", "leads_generated"},
        "S6": set(),
    }

    expected_impacted: dict[str, set[str]] = {
        "S1": {"booked_new_arr"},
        "S2": {"attributed_pipeline_bhd", "mrr_new_business"},
        "S3": {"mrr_churn"},
        "S4": {"booked_new_arr"},
        "S5": set(),
        "S6": set(),
    }

    for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
        bundle = build_evidence_bundle(sid)
        cp = bundle.active_causal_path
        assert "nodes" in cp and "edges" in cp
        assert len(cp["nodes"]) >= 12
        assert len(cp["edges"]) >= 10

        for node in cp["nodes"]:
            assert {"metric_id", "label", "department_id", "status"}.issubset(node.keys())
            assert node["status"] in ("anomalous", "impacted", "normal")
        for edge in cp["edges"]:
            assert {"from", "to", "lag_label", "active", "description"}.issubset(edge.keys())
            assert isinstance(edge["active"], bool)
            assert edge["lag_label"].endswith("d")

        active_pairs = {(e["from"], e["to"]) for e in cp["edges"] if e["active"]}
        assert active_pairs == expected_edges[sid], f"{sid} active edges mismatch: {active_pairs}"

        anomalous_nodes = {n["metric_id"] for n in cp["nodes"] if n["status"] == "anomalous"}
        impacted_nodes = {n["metric_id"] for n in cp["nodes"] if n["status"] == "impacted"}
        assert anomalous_nodes == expected_anomalous[sid], f"{sid} anomalous nodes mismatch: {anomalous_nodes}"
        assert impacted_nodes == expected_impacted[sid], f"{sid} impacted nodes mismatch: {impacted_nodes}"

        if sid == "S6":
            assert all(not e["active"] for e in cp["edges"])
            assert all(n["status"] == "normal" for n in cp["nodes"])


def test_sales_teams_rollup_and_marketing_monthly_trend() -> None:
    registry = create_default_registry()
    sales_mod = registry.get("sales")
    mkt_mod = registry.get("marketing")

    with get_conn() as conn:
        from backend.app.analytics.db import fetch_one

        s1 = fetch_one(conn, "SELECT * FROM scenarios WHERE scenario_id = 'S1'")
        assert s1 is not None
        sales_exp = sales_mod.get_explorer_payload(
            conn, "S1", s1["analysis_start"], s1["analysis_end"], s1["baseline_start"], s1["baseline_end"]
        )
        teams = sales_exp["teams"]
        assert [t["team"] for t in teams] == ["Team-BH", "Team-KSA", "Team-UAE"]
        required_team_keys = {
            "team",
            "rep_count",
            "leads_count",
            "avg_icp_score",
            "median_first_response_hours",
            "p90_first_response_hours",
            "closed_opps",
            "won_opps",
            "proposal_to_win_rate",
            "overall_win_rate",
            "slow_follow_up_loss_share",
            "competitor_pricing_loss_share",
            "booked_new_arr_bhd",
        }
        for t in teams:
            assert required_team_keys.issubset(t.keys())
            assert t["rep_count"] >= 2
            assert t["leads_count"] > 0
            assert t["closed_opps"] > 0

        by_team = {t["team"]: t for t in teams}
        assert by_team["Team-KSA"]["median_first_response_hours"] > 15.0
        assert by_team["Team-BH"]["median_first_response_hours"] < 6.0
        assert by_team["Team-UAE"]["median_first_response_hours"] < 6.0
        assert by_team["Team-KSA"]["proposal_to_win_rate"] < by_team["Team-BH"]["proposal_to_win_rate"] - 0.20
        assert sum(t["rep_count"] for t in teams) == len(sales_exp["reps"])
        assert sum(t["leads_count"] for t in teams) == sum(r["leads_count"] for r in sales_exp["reps"])
        assert sum(t["closed_opps"] for t in teams) == sum(r["closed_opps"] for r in sales_exp["reps"])

        s2 = fetch_one(conn, "SELECT * FROM scenarios WHERE scenario_id = 'S2'")
        assert s2 is not None
        mkt_exp = mkt_mod.get_explorer_payload(
            conn, "S2", s2["analysis_start"], s2["analysis_end"], s2["baseline_start"], s2["baseline_end"]
        )
        trend = mkt_exp["monthly_trend"]
        assert len(trend) == 24
        assert trend[0]["month"] == "2025-01"
        assert trend[-1]["month"] == "2026-12"
        required_trend_keys = {
            "month",
            "spend_bhd",
            "clicks",
            "leads",
            "sqls",
            "mql_to_sql_rate",
            "avg_icp_score",
        }
        for row in trend:
            assert required_trend_keys.issubset(row.keys())
            assert row["spend_bhd"] > 0
            assert row["clicks"] > 0
            assert row["leads"] > 0

        by_month = {r["month"]: r for r in trend}
        incident_icp = sum(by_month[m]["avg_icp_score"] for m in ("2025-11", "2025-12", "2026-01")) / 3.0
        baseline_icp = sum(by_month[m]["avg_icp_score"] for m in ("2025-05", "2025-06", "2025-07")) / 3.0
        assert incident_icp < baseline_icp - 3.0


def test_s7_finance_discount_and_ar_stall_and_rejects_bh_signal() -> None:
    bundle = build_evidence_bundle("S7")
    assert bundle.anomaly_detected is True
    assert "finance" in bundle.primary_anomaly_departments
    fin = bundle.department_diagnostics["finance"]
    classes = {b.classification for b in fin.bottlenecks}
    assert {"discount_margin_erosion", "ar_collection_stall"}.issubset(classes)
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"
    # No false positives on unrelated departments.
    assert bundle.department_diagnostics["operations"].bottlenecks == []
    assert bundle.department_diagnostics["hr_capacity"].bottlenecks == []


def test_s8_operations_backlog_drives_early_churn_without_onboarding_false_alarm() -> None:
    bundle = build_evidence_bundle("S8")
    assert bundle.anomaly_detected is True
    assert "operations" in bundle.primary_anomaly_departments
    ops = bundle.department_diagnostics["operations"]
    assert any(b.classification == "fulfillment_backlog_delay" and b.metrics["region"] == "SA" for b in ops.bottlenecks)
    assert bundle.department_diagnostics["support"].bottlenecks == []
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"


def test_s9_hr_capacity_deficit_detected_and_rejects_uae_rate_signal() -> None:
    bundle = build_evidence_bundle("S9")
    assert bundle.anomaly_detected is True
    assert "hr_capacity" in bundle.primary_anomaly_departments
    hr = bundle.department_diagnostics["hr_capacity"]
    desks = {b.entity_id for b in hr.bottlenecks if b.classification == "team_capacity_deficit"}
    assert {"Team-KSA", "Support-BH"}.issubset(desks)
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"


def test_s10_product_defect_and_it_latency_detected_and_rejects_bh_promo() -> None:
    bundle = build_evidence_bundle("S10")
    assert bundle.anomaly_detected is True
    assert {"product", "it_infra"}.issubset(set(bundle.primary_anomaly_departments))
    prd = bundle.department_diagnostics["product"]
    itd = bundle.department_diagnostics["it_infra"]
    assert any(b.classification == "product_defect_regression" and "field_mobile" in b.entity_id for b in prd.bottlenecks)
    assert any(b.classification == "it_latency_sla_degradation" and "gcc_api_gateway" in b.entity_id for b in itd.bottlenecks)
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"
    for clean_dept in ("marketing", "sales", "support", "finance", "operations", "hr_capacity", "procurement", "legal_compliance"):
        assert bundle.department_diagnostics[clean_dept].bottlenecks == [], f"Unexpected bottleneck in S10.{clean_dept}"


def test_s11_procurement_supplier_slippage_and_cost_inflation_detected() -> None:
    bundle = build_evidence_bundle("S11")
    assert bundle.anomaly_detected is True
    assert "procurement" in bundle.primary_anomaly_departments
    prc = bundle.department_diagnostics["procurement"]
    assert any(b.entity_id == "SUP-RIYADH-IOT" and b.classification == "supplier_slippage_cost_inflation" for b in prc.bottlenecks)
    assert prc.recoverable_impact_bhd > 0
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"
    for clean_dept in ("product", "it_infra", "legal_compliance", "operations"):
        assert bundle.department_diagnostics[clean_dept].bottlenecks == [], f"Unexpected bottleneck in S11.{clean_dept}"


def test_s12_legal_redline_bottleneck_detected_for_ae_enterprise() -> None:
    bundle = build_evidence_bundle("S12")
    assert bundle.anomaly_detected is True
    assert "legal_compliance" in bundle.primary_anomaly_departments
    lgl = bundle.department_diagnostics["legal_compliance"]
    assert any(b.entity_id == "AE::Enterprise" and b.classification == "legal_redline_bottleneck" for b in lgl.bottlenecks)
    assert lgl.recoverable_impact_bhd > 0
    sigs = {s.signal_id: s for s in bundle.external_corroboration.signal_assessments}
    assert sigs["SIG-2026-001"].corroboration_status == "no_overlap"
    for clean_dept in ("product", "it_infra", "procurement", "sales"):
        assert bundle.department_diagnostics[clean_dept].bottlenecks == [], f"Unexpected bottleneck in S12.{clean_dept}"
