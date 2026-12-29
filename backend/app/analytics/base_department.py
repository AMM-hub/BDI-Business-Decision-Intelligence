"""Department-agnostic plugin contract and dynamic DepartmentRegistry."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from typing import Any, Literal

import psycopg
from pydantic import BaseModel, Field

from backend.app.analytics.anomaly_detector import StatTestResult


class DepartmentMetadata(BaseModel):
    department_id: str
    display_name: str
    description: str
    owner_role: str
    entry_mode: str
    entity_label: str
    primary_tables: list[str]
    kpi_ids: list[str]
    chart_specs: list[dict[str, Any]] = Field(default_factory=list)


class MetricFinding(BaseModel):
    metric_id: str
    display_name: str
    department_id: str
    scope_type: str  # "department" | "campaign" | "channel" | "rep" | "team" | "region_segment" | "category" | "cohort"
    scope_label: str
    stat_test: StatTestResult
    is_adverse_anomaly: bool
    higher_is_better: bool
    evidence_table: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    recoverable_impact_bhd: float | None = None
    notes: str = ""


class EntityBottleneck(BaseModel):
    entity_type: str  # "campaign" | "rep" | "team" | "region_segment" | "onboarding_cohort"
    entity_id: str
    entity_label: str
    department_id: str
    classification: Literal[
        "execution_gap",
        "upstream_lead_drag",
        "external_competitor_drag",
        "media_quality_divergence",
        "onboarding_sla_breakdown",
        "discount_margin_erosion",
        "ar_collection_stall",
        "fulfillment_backlog_delay",
        "team_capacity_deficit",
        "product_defect_regression",
        "it_latency_sla_degradation",
        "supplier_slippage_cost_inflation",
        "legal_redline_bottleneck",
        "healthy",
    ]
    summary: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    recoverable_bhd: float | None = None
    evidence_table: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class DepartmentDiagnosticResult(BaseModel):
    department_id: str
    display_name: str
    health_status: Literal["critical", "warning", "healthy"]
    summary_kpis: dict[str, Any] = Field(default_factory=dict)
    findings: list[MetricFinding] = Field(default_factory=list)
    adverse_anomalies: list[MetricFinding] = Field(default_factory=list)
    bottlenecks: list[EntityBottleneck] = Field(default_factory=list)
    sample_evidence: dict[str, list[str]] = Field(default_factory=dict)
    recoverable_impact_bhd: float = 0.0
    notes: list[str] = Field(default_factory=list)


class BaseDepartmentModule(ABC):
    """Contract implemented by every pluggable department pack."""

    @property
    @abstractmethod
    def department_id(self) -> str:
        """Unique slug for this department pack (e.g., 'marketing', 'sales', 'support')."""

    @abstractmethod
    def metadata(self) -> DepartmentMetadata:
        """Metadata driving API discovery and dynamic UI rendering."""

    @abstractmethod
    def evidence_tables(self) -> list[str]:
        """PostgreSQL operational tables owned/queried by this department pack."""

    @abstractmethod
    def run_diagnostics(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        analysis_start: date,
        analysis_end: date,
        baseline_start: date,
        baseline_end: date,
    ) -> DepartmentDiagnosticResult:
        """Compute governed KPIs, statistical tests, and entity bottlenecks."""

    @abstractmethod
    def get_explorer_payload(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        analysis_start: date,
        analysis_end: date,
        baseline_start: date,
        baseline_end: date,
    ) -> dict[str, Any]:
        """Return tabular breakdowns and chart series for the Department Explorer view."""


class DepartmentRegistry:
    """Dynamic registry ensuring zero hardcoded department branching in the core engine."""

    def __init__(self) -> None:
        self._modules: dict[str, BaseDepartmentModule] = {}

    def register(self, module: BaseDepartmentModule) -> None:
        self._modules[module.department_id] = module

    def list_departments(self) -> list[DepartmentMetadata]:
        return [m.metadata() for m in self._modules.values()]

    def list_ids(self) -> list[str]:
        return list(self._modules.keys())

    def get(self, department_id: str) -> BaseDepartmentModule:
        if department_id not in self._modules:
            raise KeyError(f"Unregistered department pack: {department_id}")
        return self._modules[department_id]

    def run_all(
        self,
        conn: psycopg.Connection,
        scenario_id: str,
        analysis_start: date,
        analysis_end: date,
        baseline_start: date,
        baseline_end: date,
    ) -> dict[str, DepartmentDiagnosticResult]:
        return {
            dept_id: mod.run_diagnostics(
                conn,
                scenario_id=scenario_id,
                analysis_start=analysis_start,
                analysis_end=analysis_end,
                baseline_start=baseline_start,
                baseline_end=baseline_end,
            )
            for dept_id, mod in self._modules.items()
        }
