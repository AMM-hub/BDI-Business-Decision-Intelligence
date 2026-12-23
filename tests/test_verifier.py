"""Adversarial unit tests for the deterministic PostgreSQL citation & arithmetic verifier."""

from __future__ import annotations

import pytest

from backend.app.ai.llm_client import LLMConfig
from backend.app.ai.pipeline import run_investigation_pipeline
from backend.app.ai.schemas import EvidenceClaim, RecordCitation
from backend.app.ai.verifier import verify_brief
from backend.app.analytics.db import close_pool, get_conn


@pytest.fixture(scope="module", autouse=True)
def _cleanup_pool():
    yield
    close_pool()


def test_verifier_passes_100pct_on_all_6_with_challenge_briefs() -> None:
    cfg = LLMConfig(provider="offline_deterministic")
    for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
        brief, _ = run_investigation_pipeline(sid, llm_config=cfg, skip_challenge=False)
        ver = brief.verification_report
        assert ver is not None
        assert ver.passed is True, f"Verifier failed on {sid}: {ver.violations}"
        assert ver.citation_grounding_rate == 1.0
        assert ver.arithmetic_match_rate == 1.0


def test_verifier_traps_fabricated_postgres_id() -> None:
    brief, bundle = run_investigation_pipeline("S1", llm_config=LLMConfig(provider="offline_deterministic"))
    tampered = brief.model_copy(deep=True)
    tampered.claims[0].record_citations[0].ids.append("OPP-999999")
    tampered.claims[0].record_citations[0].sample_count = len(tampered.claims[0].record_citations[0].ids)
    with get_conn() as conn:
        checked = verify_brief(tampered, bundle, conn)
    assert checked.verification_report is not None
    assert checked.verification_report.passed is False
    assert checked.verification_report.citation_grounding_rate < 1.0
    assert any(v.code == "MISSING_DB_RECORD" for v in checked.verification_report.violations)


def test_verifier_traps_disallowed_ground_truth_table() -> None:
    brief, bundle = run_investigation_pipeline("S1", llm_config=LLMConfig(provider="offline_deterministic"))
    tampered = brief.model_copy(deep=True)
    tampered.claims[0].record_citations.append(RecordCitation(table="ground_truth", ids=["S1"], sample_count=1))
    with get_conn() as conn:
        checked = verify_brief(tampered, bundle, conn)
    assert checked.verification_report is not None
    assert checked.verification_report.passed is False
    assert any(v.code == "DISALLOWED_TABLE" for v in checked.verification_report.violations)


def test_verifier_traps_altered_metric_arithmetic() -> None:
    brief, bundle = run_investigation_pipeline("S2", llm_config=LLMConfig(provider="offline_deterministic"))
    tampered = brief.model_copy(deep=True)
    tampered.claims[0].metric_citations[0].current_value += 2.5
    with get_conn() as conn:
        checked = verify_brief(tampered, bundle, conn)
    assert checked.verification_report is not None
    assert checked.verification_report.passed is False
    assert checked.verification_report.arithmetic_match_rate < 1.0
    assert any(v.code == "ARITHMETIC_MISMATCH" for v in checked.verification_report.violations)


def test_verifier_traps_confirmed_cause_on_clean_s6() -> None:
    brief, bundle = run_investigation_pipeline("S6", llm_config=LLMConfig(provider="offline_deterministic"))
    tampered = brief.model_copy(deep=True)
    tampered.anomaly_confirmed = True
    tampered.claims.append(
        EvidenceClaim(
            claim_id="CLM-FAKE",
            department_scope="finance_outcomes",
            evidence_tier="confirmed_cause",
            root_cause_code="other_unclassified",
            statement="Fabricated incident on clean seasonal baseline.",
            metric_citations=[],
            record_citations=[RecordCitation(table="scenarios", ids=["S6"], sample_count=1)],
        )
    )
    with get_conn() as conn:
        checked = verify_brief(tampered, bundle, conn)
    assert checked.verification_report is not None
    assert checked.verification_report.passed is False
    codes = {v.code for v in checked.verification_report.violations}
    assert "FALSE_ALARM_OVER_CLEAN_BASELINE" in codes
    assert "CONFIRMED_CAUSE_ON_CLEAN_BASELINE" in codes


def test_verifier_traps_promoted_no_overlap_signal() -> None:
    brief, bundle = run_investigation_pipeline("S1", llm_config=LLMConfig(provider="offline_deterministic"))
    tampered = brief.model_copy(deep=True)
    tampered.claims.append(
        EvidenceClaim(
            claim_id="CLM-RH",
            department_scope="external_market",
            evidence_tier="contributing_factor",
            root_cause_code="competitor_pricing_pressure",
            statement="Wrongly blaming UAE Enterprise distractor.",
            metric_citations=[],
            record_citations=[RecordCitation(table="external_signals", ids=["SIG-2026-001"], sample_count=1)],
        )
    )
    with get_conn() as conn:
        checked = verify_brief(tampered, bundle, conn)
    assert checked.verification_report is not None
    assert checked.verification_report.passed is False
    assert any(v.code == "NO_OVERLAP_SIGNAL_PROMOTED" for v in checked.verification_report.violations)
