"""Deterministic PostgreSQL citation, arithmetic, and epistemic tier verifier."""

from __future__ import annotations

from typing import Any

import psycopg

from backend.app.ai.schemas import (
    ExecutiveInvestigationBrief,
    MetricCitation,
    VerificationSummary,
    VerificationViolation,
)
from backend.app.analytics.db import ALLOWED_EVIDENCE_TABLES, fetch_all
from backend.app.analytics.investigator_bundle import DeterministicEvidenceBundle

ARITHMETIC_TOLERANCE = 0.01


def _resolve_metric_entry(
    mc: MetricCitation,
    metric_index: dict[str, dict[str, Any]],
) -> dict[str, Any] | None:
    if mc.metric_key in metric_index:
        return metric_index[mc.metric_key]
    suffix = f"::{mc.scope_label}::{mc.metric_id}"
    for k, v in metric_index.items():
        if k.endswith(suffix):
            return v
    return None


def _existing_ids_in_db(
    conn: psycopg.Connection,
    scenario_id: str,
    table: str,
    ids: list[str],
) -> set[str]:
    if table not in ALLOWED_EVIDENCE_TABLES or not ids:
        return set()
    pk_col = ALLOWED_EVIDENCE_TABLES[table]
    if table == "scenarios":
        rows = fetch_all(conn, "SELECT scenario_id AS id FROM scenarios WHERE scenario_id = ANY(%s)", (ids,))
    else:
        rows = fetch_all(
            conn,
            f"SELECT {pk_col} AS id FROM {table} WHERE scenario_id = %s AND {pk_col} = ANY(%s)",
            (scenario_id, ids),
        )
    return {str(r["id"]) for r in rows}


def verify_brief(
    brief: ExecutiveInvestigationBrief,
    bundle: DeterministicEvidenceBundle,
    conn: psycopg.Connection,
) -> ExecutiveInvestigationBrief:
    """Validate every record ID, metric figure, and epistemic tier rule against PostgreSQL and the frozen bundle."""
    violations: list[VerificationViolation] = []
    metric_index = bundle.metric_index
    no_overlap_signals = {
        s.signal_id
        for s in bundle.external_corroboration.signal_assessments
        if s.corroboration_status == "no_overlap"
    }

    # 1. Batch-collect cited IDs per table.
    ids_by_table: dict[str, list[str]] = {}
    total_record_ids = 0
    verified_record_ids = 0

    for claim in brief.claims:
        for rc in claim.record_citations:
            if rc.table not in ALLOWED_EVIDENCE_TABLES:
                violations.append(
                    VerificationViolation(
                        code="DISALLOWED_TABLE",
                        severity="error",
                        message=f"Claim {claim.claim_id} cites disallowed table '{rc.table}'.",
                        ref=f"{claim.claim_id}:{rc.table}",
                    )
                )
                total_record_ids += len(rc.ids)
                continue
            if rc.sample_count != len(rc.ids):
                violations.append(
                    VerificationViolation(
                        code="SAMPLE_COUNT_MISMATCH",
                        severity="warning",
                        message=f"Claim {claim.claim_id} table '{rc.table}' sample_count={rc.sample_count} != len(ids)={len(rc.ids)}.",
                        ref=f"{claim.claim_id}:{rc.table}",
                    )
                )
            ids_by_table.setdefault(rc.table, []).extend(rc.ids)

    for cm in brief.competitor_counter_moves:
        ids_by_table.setdefault("competitors", []).append(cm.competitor_id)
        ids_by_table.setdefault("external_signals", []).append(cm.signal_id)
        if cm.signal_id in no_overlap_signals:
            violations.append(
                VerificationViolation(
                    code="UNCORROBORATED_COMPETITOR_MOVE",
                    severity="error",
                    message=f"Competitor counter-move promotes uncorroborated signal '{cm.signal_id}'.",
                    ref=cm.signal_id,
                )
            )

    existing_cache: dict[str, set[str]] = {}
    for table, id_list in ids_by_table.items():
        if table in ALLOWED_EVIDENCE_TABLES:
            unique_ids = list(dict.fromkeys(id_list))
            existing_cache[table] = _existing_ids_in_db(conn, brief.scenario_id, table, unique_ids)

    # Verify each individual ID citation.
    for claim in brief.claims:
        claim_has_verified_record = False
        for rc in claim.record_citations:
            if rc.table not in ALLOWED_EVIDENCE_TABLES:
                continue
            found = existing_cache.get(rc.table, set())
            for rid in rc.ids:
                total_record_ids += 1
                if rid in found:
                    verified_record_ids += 1
                    claim_has_verified_record = True
                else:
                    violations.append(
                        VerificationViolation(
                            code="MISSING_DB_RECORD",
                            severity="error",
                            message=f"Cited ID '{rid}' in table '{rc.table}' does not exist for scenario '{brief.scenario_id}'.",
                            ref=f"{rc.table}:{rid}",
                        )
                    )
            if rc.table == "external_signals" and claim.evidence_tier in ("confirmed_cause", "contributing_factor"):
                for rid in rc.ids:
                    if rid in no_overlap_signals:
                        violations.append(
                            VerificationViolation(
                                code="NO_OVERLAP_SIGNAL_PROMOTED",
                                severity="error",
                                message=f"Claim {claim.claim_id} elevates no_overlap signal '{rid}' to '{claim.evidence_tier}'.",
                                ref=rid,
                            )
                        )

        if claim.evidence_tier == "confirmed_cause" and not claim_has_verified_record:
            violations.append(
                VerificationViolation(
                    code="CONFIRMED_CLAIM_MISSING_RECORDS",
                    severity="error",
                    message=f"Claim {claim.claim_id} is confirmed_cause but has zero verified database record IDs.",
                    ref=claim.claim_id,
                )
            )

    for cm in brief.competitor_counter_moves:
        for tbl, rid in (("competitors", cm.competitor_id), ("external_signals", cm.signal_id)):
            total_record_ids += 1
            if rid in existing_cache.get(tbl, set()):
                verified_record_ids += 1
            else:
                violations.append(
                    VerificationViolation(
                        code="MISSING_DB_RECORD",
                        severity="error",
                        message=f"Counter-move ID '{rid}' in table '{tbl}' not found for scenario '{brief.scenario_id}'.",
                        ref=f"{tbl}:{rid}",
                    )
                )

    # 2. Arithmetic verification against frozen metric_index (+/- 0.01).
    total_metrics = 0
    verified_metrics = 0
    for claim in brief.claims:
        claim_has_sig_metric = False
        for mc in claim.metric_citations:
            total_metrics += 1
            expected = _resolve_metric_entry(mc, metric_index)
            if expected is None:
                violations.append(
                    VerificationViolation(
                        code="UNKNOWN_METRIC_KEY",
                        severity="error",
                        message=f"Claim {claim.claim_id} cites unknown metric_key '{mc.metric_key}'.",
                        ref=mc.metric_key,
                    )
                )
                continue

            checks = (
                ("current_value", mc.current_value, expected["current_value"]),
                ("baseline_value", mc.baseline_value, expected["baseline_value"]),
                ("delta", mc.delta, expected["delta"]),
            )
            metric_ok = True
            for field_name, cited_val, exp_val in checks:
                if abs(float(cited_val) - float(exp_val)) > ARITHMETIC_TOLERANCE:
                    metric_ok = False
                    violations.append(
                        VerificationViolation(
                            code="ARITHMETIC_MISMATCH",
                            severity="error",
                            message=(
                                f"Metric '{mc.metric_key}' {field_name} mismatch: "
                                f"cited={cited_val}, expected={exp_val}."
                            ),
                            ref=mc.metric_key,
                        )
                    )
            if mc.stat_test_value is not None and expected.get("z_score") is not None:
                if abs(float(mc.stat_test_value) - float(expected["z_score"])) > ARITHMETIC_TOLERANCE:
                    metric_ok = False
                    violations.append(
                        VerificationViolation(
                            code="STAT_TEST_MISMATCH",
                            severity="error",
                            message=(
                                f"Metric '{mc.metric_key}' stat_test_value mismatch: "
                                f"cited={mc.stat_test_value}, expected={expected['z_score']}."
                            ),
                            ref=mc.metric_key,
                        )
                    )
            if metric_ok:
                verified_metrics += 1
                if expected.get("is_significant"):
                    claim_has_sig_metric = True

        if claim.evidence_tier == "confirmed_cause":
            if not brief.anomaly_confirmed:
                violations.append(
                    VerificationViolation(
                        code="TIER_VIOLATION_NO_ANOMALY",
                        severity="error",
                        message=f"Claim {claim.claim_id} is confirmed_cause while anomaly_confirmed is False.",
                        ref=claim.claim_id,
                    )
                )
            if not claim_has_sig_metric:
                violations.append(
                    VerificationViolation(
                        code="CONFIRMED_CLAIM_NOT_SIGNIFICANT",
                        severity="error",
                        message=f"Claim {claim.claim_id} is confirmed_cause without a verified statistically significant metric citation.",
                        ref=claim.claim_id,
                    )
                )

    # 3. Scenario-level non-alarm guardrail.
    if not bundle.anomaly_detected:
        if brief.anomaly_confirmed:
            violations.append(
                VerificationViolation(
                    code="FALSE_ALARM_OVER_CLEAN_BASELINE",
                    severity="error",
                    message="Brief reports anomaly_confirmed=True when deterministic engine reports anomaly_detected=False.",
                    ref=brief.scenario_id,
                )
            )
        if any(c.evidence_tier == "confirmed_cause" for c in brief.claims):
            violations.append(
                VerificationViolation(
                    code="CONFIRMED_CAUSE_ON_CLEAN_BASELINE",
                    severity="error",
                    message="Brief emits confirmed_cause claim(s) when deterministic engine reports no anomaly.",
                    ref=brief.scenario_id,
                )
            )

    citation_rate = (verified_record_ids / total_record_ids) if total_record_ids > 0 else 1.0
    arith_rate = (verified_metrics / total_metrics) if total_metrics > 0 else 1.0
    has_errors = any(v.severity == "error" for v in violations)

    brief.verification_report = VerificationSummary(
        passed=not has_errors,
        citation_grounding_rate=round(citation_rate, 4),
        arithmetic_match_rate=round(arith_rate, 4),
        total_record_ids_checked=total_record_ids,
        verified_record_ids=verified_record_ids,
        total_metrics_checked=total_metrics,
        verified_metrics=verified_metrics,
        violations=violations,
    )
    return brief
