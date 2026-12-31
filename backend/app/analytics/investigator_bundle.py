"""Assembles the frozen, department-agnostic DeterministicEvidenceBundle JSON."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.app.analytics.base_department import DepartmentDiagnosticResult, DepartmentRegistry
from backend.app.analytics.cohort_tracer import CohortTraceBundle, trace_cohorts
from backend.app.analytics.db import fetch_all, fetch_one, get_conn
from backend.app.analytics.departments import create_default_registry
from backend.app.analytics.external_correlator import (
    ExternalCorroborationReport,
    evaluate_external_signals,
)
from backend.app.analytics.metrics_registry import MetricRegistry, load_metric_registry
from backend.app.analytics.mrr_bridge import MrrBridgeSummary, compute_mrr_bridge


class InvalidWindowError(ValueError):
    """Raised when an investigation or overview window has reversed dates."""


class DeterministicEvidenceBundle(BaseModel):
    scenario_id: str
    scenario_name: str
    entry_mode: str
    trigger_question: str
    currency: str = "BHD"
    gross_margin_assumption: float = 0.78
    analysis_start: str
    analysis_end: str
    baseline_start: str
    baseline_end: str
    data_sufficiency: Literal["sufficient", "insufficient"] = "sufficient"
    analysis_window_observations: int = 0
    anomaly_detected: bool
    primary_anomaly_departments: list[str] = Field(default_factory=list)
    registered_departments: list[str] = Field(default_factory=list)
    mrr_bridge: MrrBridgeSummary
    department_diagnostics: dict[str, DepartmentDiagnosticResult]
    cohort_traces: CohortTraceBundle
    external_corroboration: ExternalCorroborationReport
    lag_edges: list[dict[str, Any]] = Field(default_factory=list)
    active_causal_path: dict[str, Any] = Field(default_factory=lambda: {"nodes": [], "edges": []})
    metric_index: dict[str, dict[str, Any]] = Field(default_factory=dict)


def _infer_affected_scopes(
    dept_results: dict[str, DepartmentDiagnosticResult],
    conn,
    scenario_id: str,
) -> tuple[set[str], set[str]]:
    """Derive affected regions and segments solely from detected bottlenecks — zero hardcoding."""
    affected_regions: set[str] = set()
    affected_segments: set[str] = set()

    for res in dept_results.values():
        for b in res.bottlenecks:
            if b.classification == "healthy":
                continue
            if "region" in b.metrics and b.metrics["region"] and str(b.metrics["region"]) != "GCC":
                affected_regions.add(str(b.metrics["region"]))
            if "segment" in b.metrics and b.metrics["segment"]:
                affected_segments.add(str(b.metrics["segment"]))

            if b.entity_type == "rep":
                row = fetch_one(
                    conn,
                    """
                    SELECT DISTINCT region
                    FROM opportunities
                    WHERE scenario_id = %s AND owner_rep_id = %s
                    LIMIT 1
                    """,
                    (scenario_id, b.entity_id),
                )
                if row:
                    affected_regions.add(row["region"])
                seg_rows = fetch_all(
                    conn,
                    """
                    SELECT segment, COUNT(*) AS cnt
                    FROM opportunities
                    WHERE scenario_id = %s AND owner_rep_id = %s
                    GROUP BY segment
                    ORDER BY cnt DESC
                    LIMIT 2
                    """,
                    (scenario_id, b.entity_id),
                )
                for sr in seg_rows:
                    affected_segments.add(sr["segment"])
            elif b.entity_type == "campaign":
                row = fetch_one(
                    conn,
                    """
                    SELECT target_region, target_segment
                    FROM campaigns
                    WHERE scenario_id = %s AND campaign_id = %s
                    """,
                    (scenario_id, b.entity_id),
                )
                if row:
                    if row["target_region"] != "GCC":
                        affected_regions.add(row["target_region"])
                    affected_segments.add(row["target_segment"])

    return affected_regions, affected_segments


def _flatten_metric_index(
    mrr_bridge: MrrBridgeSummary,
    dept_results: dict[str, DepartmentDiagnosticResult],
    ext: ExternalCorroborationReport,
) -> dict[str, dict[str, Any]]:
    """Flat lookup index of computed metrics so downstream verifiers can cross-check deterministically."""
    idx: dict[str, dict[str, Any]] = {}
    idx["mrr_bridge::mrr_new_business"] = mrr_bridge.new_business_test.model_dump(mode="json")
    idx["mrr_bridge::mrr_churn"] = mrr_bridge.churn_test.model_dump(mode="json")
    idx["mrr_bridge::gross_revenue_retention"] = mrr_bridge.grr_test.model_dump(mode="json")
    idx["external::leads_generated"] = ext.lead_volume_test.model_dump(mode="json")
    for rc in ext.regional_market_checks:
        idx[f"external::{rc.region}::market_demand_index"] = rc.demand_test.model_dump(mode="json")
        idx[f"external::{rc.region}::sector_search_index"] = rc.search_test.model_dump(mode="json")
    for dept_id, res in dept_results.items():
        for f in res.findings:
            key = f"{dept_id}::{f.scope_label}::{f.metric_id}"
            idx[key] = f.stat_test.model_dump(mode="json")
    return idx


def compute_active_causal_path(
    metric_reg: MetricRegistry,
    dept_results: dict[str, DepartmentDiagnosticResult],
    ext: ExternalCorroborationReport,
    primary_anomaly_departments: list[str],
    anomaly_detected: bool,
) -> dict[str, Any]:
    """Compute the deterministic causal metric graph and active propagation chain from metric_tree.yaml."""
    metric_map = metric_reg.metric_map()
    lag_edges = metric_reg.lag_edges

    node_order: list[str] = []
    outgoing: dict[str, list[str]] = {}
    parents_of: dict[str, set[str]] = {}
    in_degree: dict[str, int] = {}
    for edge in lag_edges:
        for mid in (edge.from_metric, edge.to_metric):
            if mid not in in_degree:
                node_order.append(mid)
                in_degree[mid] = 0
                outgoing[mid] = []
                parents_of[mid] = set()
        outgoing[edge.from_metric].append(edge.to_metric)
        parents_of[edge.to_metric].add(edge.from_metric)
        in_degree[edge.to_metric] += 1

    graph_node_set = set(node_order)
    directly_anomalous: set[str] = set()

    if anomaly_detected:
        primary_set = set(primary_anomaly_departments)
        for dept_id, res in dept_results.items():
            if dept_id not in primary_set:
                continue
            for finding in res.adverse_anomalies:
                if finding.metric_id in graph_node_set:
                    directly_anomalous.add(finding.metric_id)

        if ext.cross_region_demand_shock and "market_demand_index" in graph_node_set:
            directly_anomalous.add("market_demand_index")
            if (
                ext.lead_volume_test.is_significant
                and ext.lead_volume_test.direction == "lower"
                and "leads_generated" in graph_node_set
            ):
                directly_anomalous.add("leads_generated")

    # Keep any anomalous node that has no anomalous parent as a propagation seed.
    root_seeds = {m for m in directly_anomalous if not (parents_of.get(m, set()) & directly_anomalous)}
    seeds = root_seeds if root_seeds else set(directly_anomalous)

    reachable: set[str] = set()
    active_edge_pairs: set[tuple[str, str]] = set()
    queue = list(seeds)
    while queue:
        curr = queue.pop(0)
        if curr in reachable:
            continue
        reachable.add(curr)
        for nxt in outgoing.get(curr, []):
            active_edge_pairs.add((curr, nxt))
            if nxt not in reachable:
                queue.append(nxt)

    nodes: list[dict[str, Any]] = []
    for mid in node_order:
        meta = metric_map.get(mid)
        if mid not in reachable:
            status = "normal"
        elif mid in directly_anomalous:
            status = "anomalous"
        else:
            status = "impacted"
        nodes.append(
            {
                "metric_id": mid,
                "label": meta.display_name if meta else mid,
                "department_id": meta.department_id if meta else "unknown",
                "status": status,
            }
        )

    edges: list[dict[str, Any]] = []
    for edge in lag_edges:
        lag_label = (
            f"{edge.lag_min_days}d"
            if edge.lag_min_days == edge.lag_max_days
            else f"{edge.lag_min_days}-{edge.lag_max_days}d"
        )
        edges.append(
            {
                "from": edge.from_metric,
                "to": edge.to_metric,
                "lag_label": lag_label,
                "active": (edge.from_metric, edge.to_metric) in active_edge_pairs,
                "description": edge.description,
            }
        )

    return {"nodes": nodes, "edges": edges}


def build_evidence_bundle(
    scenario_id: str,
    *,
    entry_mode: str | None = None,
    analysis_start: date | None = None,
    analysis_end: date | None = None,
    baseline_start: date | None = None,
    baseline_end: date | None = None,
    registry: DepartmentRegistry | None = None,
) -> DeterministicEvidenceBundle:
    """Run all registered department packs, MRR bridge, cohort tracer, and external corroborator."""
    dept_registry = registry or create_default_registry()
    metric_reg = load_metric_registry()

    with get_conn() as conn:
        sc = fetch_one(conn, "SELECT * FROM scenarios WHERE scenario_id = %s", (scenario_id,))
        if not sc:
            raise ValueError(f"Scenario '{scenario_id}' not found in PostgreSQL.")

        a_start = analysis_start or sc["analysis_start"]
        a_end = analysis_end or sc["analysis_end"]
        b_start = baseline_start or sc["baseline_start"]
        b_end = baseline_end or sc["baseline_end"]
        if a_start > a_end:
            raise InvalidWindowError(f"analysis_start ({a_start}) must be on or before analysis_end ({a_end}).")
        if b_start > b_end:
            raise InvalidWindowError(f"baseline_start ({b_start}) must be on or before baseline_end ({b_end}).")
        mode = entry_mode or sc["default_entry_mode"]

        obs_row = fetch_one(
            conn,
            """
            SELECT (
                (SELECT COUNT(*) FROM mrr_ledger WHERE scenario_id = %s AND ledger_month BETWEEN DATE_TRUNC('month', %s::date)::date AND DATE_TRUNC('month', %s::date)::date)
              + (SELECT COUNT(*) FROM campaign_daily_metrics WHERE scenario_id = %s AND metric_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM market_daily_metrics WHERE scenario_id = %s AND metric_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM leads WHERE scenario_id = %s AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM opportunities WHERE scenario_id = %s AND closed_at IS NOT NULL AND (closed_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM support_tickets WHERE scenario_id = %s AND (created_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM finance_invoices WHERE scenario_id = %s AND issued_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM service_deliveries WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM product_releases WHERE scenario_id = %s AND release_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM it_incidents WHERE scenario_id = %s AND (occurred_at AT TIME ZONE 'Asia/Bahrain')::date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM procurement_orders WHERE scenario_id = %s AND ordered_date BETWEEN %s AND %s)
              + (SELECT COUNT(*) FROM legal_contracts WHERE scenario_id = %s AND submitted_date BETWEEN %s AND %s)
            )::int AS obs_count
            """,
            (
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
                scenario_id, a_start, a_end,
            ),
        )
        obs_count = int(obs_row["obs_count"]) if obs_row and obs_row["obs_count"] is not None else 0
        is_insufficient = obs_count == 0

        mrr = compute_mrr_bridge(conn, scenario_id, a_start, a_end, b_start, b_end)

        # Dynamically iterate over all registered department packs (zero hardcoded department branches).
        dept_results = dept_registry.run_all(
            conn,
            scenario_id=scenario_id,
            analysis_start=a_start,
            analysis_end=a_end,
            baseline_start=b_start,
            baseline_end=b_end,
        )

        # Collect flagged campaign IDs generically from bottleneck output for cohort tracing.
        flagged_campaigns = [
            b.entity_id
            for res in dept_results.values()
            for b in res.bottlenecks
            if b.entity_type == "campaign"
        ]
        cohorts = trace_cohorts(conn, scenario_id, a_start, a_end, flagged_campaign_ids=flagged_campaigns)

        affected_regions, affected_segments = _infer_affected_scopes(dept_results, conn, scenario_id)
        ext = evaluate_external_signals(
            conn,
            scenario_id=scenario_id,
            analysis_start=a_start,
            analysis_end=a_end,
            baseline_start=b_start,
            baseline_end=b_end,
            affected_regions=affected_regions,
            affected_segments=affected_segments,
        )

        if is_insufficient:
            primary_depts: list[str] = []
            anomaly_detected = False
            active_causal_path: dict[str, Any] = {"nodes": [], "edges": []}
        else:
            primary_depts = [
                dept_id
                for dept_id, res in dept_results.items()
                if res.health_status == "critical" or len(res.bottlenecks) > 0
            ]
            if ext.cross_region_demand_shock and ext.lead_volume_test.is_significant and ext.lead_volume_test.direction == "lower":
                primary_depts.append("external_market")

            anomaly_detected = bool(primary_depts) or bool(ext.corroborated_signals)
            active_causal_path = compute_active_causal_path(
                metric_reg=metric_reg,
                dept_results=dept_results,
                ext=ext,
                primary_anomaly_departments=primary_depts,
                anomaly_detected=anomaly_detected,
            )

        return DeterministicEvidenceBundle(
            scenario_id=scenario_id,
            scenario_name=sc["name"],
            entry_mode=mode,
            trigger_question=sc["trigger_question"],
            currency=sc["currency"],
            gross_margin_assumption=metric_reg.gross_margin_assumption,
            analysis_start=a_start.isoformat(),
            analysis_end=a_end.isoformat(),
            baseline_start=b_start.isoformat(),
            baseline_end=b_end.isoformat(),
            data_sufficiency="insufficient" if is_insufficient else "sufficient",
            analysis_window_observations=obs_count,
            anomaly_detected=anomaly_detected,
            primary_anomaly_departments=primary_depts,
            registered_departments=dept_registry.list_ids(),
            mrr_bridge=mrr,
            department_diagnostics=dept_results,
            cohort_traces=cohorts,
            external_corroboration=ext,
            lag_edges=[e.model_dump(mode="json") for e in metric_reg.lag_edges],
            active_causal_path=active_causal_path,
            metric_index=_flatten_metric_index(mrr, dept_results, ext),
        )
