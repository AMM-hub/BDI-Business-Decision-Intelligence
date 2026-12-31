"""Strict Pydantic v2 contracts for the 3-stage investigation pipeline and verifier."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EvidenceTier = Literal["confirmed_cause", "contributing_factor", "hypothesis", "unknown"]
RootCauseCode = Literal[
    "sales_execution_slow_followup",
    "marketing_lead_quality_drop",
    "support_onboarding_sla_churn",
    "competitor_pricing_pressure",
    "external_market_demand_shock",
    "finance_discount_margin_erosion",
    "finance_ar_collection_stall",
    "operations_fulfillment_backlog",
    "hr_team_capacity_deficit",
    "product_release_defect_spike",
    "it_infrastructure_latency_outage",
    "procurement_supplier_cost_slippage",
    "legal_contract_redline_bottleneck",
    "normal_seasonality",
    "other_unclassified",
]
CheckCategory = Literal["seasonality", "red_herring_scope", "lag_attribution", "sample_size", "missing_data"]
ChallengeVerdict = Literal["rejected", "downgraded", "upheld"]
ActionPriority = Literal["high", "medium", "low"]


class MetricCitation(BaseModel):
    metric_key: str
    metric_id: str
    scope_label: str
    current_value: float
    baseline_value: float
    delta: float
    stat_test_value: float | None = None
    p_value: float | None = None


class RecordCitation(BaseModel):
    table: str
    ids: list[str]
    sample_count: int


class EvidenceClaim(BaseModel):
    claim_id: str
    department_scope: str
    evidence_tier: EvidenceTier
    root_cause_code: RootCauseCode
    statement: str
    metric_citations: list[MetricCitation] = Field(default_factory=list)
    record_citations: list[RecordCitation] = Field(default_factory=list)
    recoverable_impact_bhd: float | None = None


class TeamFeedbackItem(BaseModel):
    entity_type: str
    entity_id: str
    department_id: str
    classification: str
    coaching_or_action_feedback: str
    recoverable_bhd: float | None = None
    cited_record_ids: list[str] = Field(default_factory=list)


class CompetitorCounterMove(BaseModel):
    competitor_id: str
    signal_id: str
    affected_region: str
    affected_segment: str
    corroborated_loss_share: float
    counter_strategy: str
    owner_dept: str
    verification_kpi: str


class ChallengeItem(BaseModel):
    hypothesis_tested: str
    signal_or_entity_ref: str
    check_category: CheckCategory
    verdict: ChallengeVerdict
    evidence_reason: str


class RecommendedAction(BaseModel):
    priority: ActionPriority
    owner_dept: str
    target_entity: str
    action: str
    recoverable_impact_bhd: float | None = None
    expected_verification_metric: str
    expected_lag_days: int


class VerificationViolation(BaseModel):
    code: str
    severity: Literal["error", "warning"]
    message: str
    ref: str | None = None


class VerificationSummary(BaseModel):
    passed: bool
    citation_grounding_rate: float
    arithmetic_match_rate: float
    total_record_ids_checked: int
    verified_record_ids: int
    total_metrics_checked: int
    verified_metrics: int
    violations: list[VerificationViolation] = Field(default_factory=list)


class Stage1Draft(BaseModel):
    anomaly_confirmed: bool
    insufficient_data: bool = False
    headline_summary: str
    claims: list[EvidenceClaim] = Field(default_factory=list)
    team_execution_feedback: list[TeamFeedbackItem] = Field(default_factory=list)
    competitor_counter_moves: list[CompetitorCounterMove] = Field(default_factory=list)
    unknowns_and_limitations: list[str] = Field(default_factory=list)


class Stage2ChallengeOutput(BaseModel):
    anomaly_confirmed_after_challenge: bool
    challenge_log: list[ChallengeItem] = Field(default_factory=list)
    claims_to_remove: list[str] = Field(default_factory=list)
    claims_to_downgrade: dict[str, EvidenceTier] = Field(default_factory=dict)
    signals_rejected: list[str] = Field(default_factory=list)
    additional_unknowns: list[str] = Field(default_factory=list)


class ExecutiveInvestigationBrief(BaseModel):
    scenario_id: str
    entry_mode: str
    trigger_question: str
    analysis_window: str
    baseline_window: str
    currency: str = "BHD"
    provider_used: str
    model_used: str
    pipeline_mode: Literal["with_challenge", "without_challenge"] = "with_challenge"
    is_live_llm: bool = False
    insufficient_data: bool = False
    anomaly_confirmed: bool
    headline_summary: str
    claims: list[EvidenceClaim] = Field(default_factory=list)
    team_execution_feedback: list[TeamFeedbackItem] = Field(default_factory=list)
    competitor_counter_moves: list[CompetitorCounterMove] = Field(default_factory=list)
    challenge_log: list[ChallengeItem] = Field(default_factory=list)
    recommended_actions: list[RecommendedAction] = Field(default_factory=list)
    unknowns_and_limitations: list[str] = Field(default_factory=list)
    verification_report: VerificationSummary | None = None
