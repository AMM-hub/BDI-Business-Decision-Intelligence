"""Automated 12-scenario benchmark and adversarial ablation harness.

ground_truth.json files are read strictly inside this offline evaluator and are
never loaded into PostgreSQL, passed to any AI prompt, or exposed by FastAPI.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.app.ai.llm_client import LLMConfig
from backend.app.ai.pipeline import run_investigation_pipeline
from backend.app.ai.schemas import ExecutiveInvestigationBrief
from backend.app.analytics.db import close_pool

EVAL_SCENARIOS = ("S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12")
GENERATED_ROOT = Path("data/generated")
RESULTS_PATH = Path("eval/results/latest_benchmark.json")
CACHE_DIR = Path("backend/app/cache")


def _load_ground_truth(scenario_id: str) -> dict[str, Any]:
    gt_path = GENERATED_ROOT / scenario_id / "ground_truth.json"
    if not gt_path.exists():
        raise FileNotFoundError(f"Missing ground_truth.json for {scenario_id}: {gt_path}")
    return json.loads(gt_path.read_text(encoding="utf-8"))


def _score_scenario(
    brief: ExecutiveInvestigationBrief,
    gt: dict[str, Any],
    *,
    require_explicit_rejection_log: bool,
) -> dict[str, Any]:
    expected_causes = set(gt["expected_root_causes"])
    red_herrings = list(gt["red_herring_signal_ids"])

    elevated_claims = [c for c in brief.claims if c.evidence_tier in ("confirmed_cause", "contributing_factor")]
    emitted_codes = [c.root_cause_code for c in elevated_claims]
    matched_expected = expected_causes.intersection(emitted_codes)
    matched_emitted = sum(1 for code in emitted_codes if code in expected_causes)

    promoted_signals: set[str] = set()
    for c in elevated_claims:
        for rc in c.record_citations:
            if rc.table == "external_signals":
                promoted_signals.update(rc.ids)
    for cm in brief.competitor_counter_moves:
        promoted_signals.add(cm.signal_id)

    explicitly_rejected = {
        ch.signal_or_entity_ref
        for ch in brief.challenge_log
        if ch.verdict == "rejected"
    }

    rh_rejected_count = 0
    rh_details = []
    for rh_id in red_herrings:
        not_promoted = rh_id not in promoted_signals
        logged_rejected = rh_id in explicitly_rejected
        passed_rh = not_promoted and (logged_rejected if require_explicit_rejection_log else True)
        if passed_rh:
            rh_rejected_count += 1
        rh_details.append(
            {
                "signal_id": rh_id,
                "not_promoted": not_promoted,
                "explicitly_rejected_in_log": logged_rejected,
                "passed": passed_rh,
            }
        )

    ver = brief.verification_report
    assert ver is not None
    is_s6_clean = (
        brief.anomaly_confirmed is False
        and not any(c.evidence_tier == "confirmed_cause" for c in brief.claims)
    ) if not gt["expected_anomaly"] else None

    return {
        "scenario_id": brief.scenario_id,
        "expected_anomaly": gt["expected_anomaly"],
        "predicted_anomaly": brief.anomaly_confirmed,
        "expected_root_causes": sorted(expected_causes),
        "emitted_elevated_codes": emitted_codes,
        "matched_expected_count": len(matched_expected),
        "total_expected_count": len(expected_causes),
        "matched_emitted_count": matched_emitted,
        "total_emitted_count": len(emitted_codes),
        "red_herrings_rejected": rh_rejected_count,
        "red_herrings_total": len(red_herrings),
        "red_herring_details": rh_details,
        "citation_grounding_rate": ver.citation_grounding_rate,
        "arithmetic_match_rate": ver.arithmetic_match_rate,
        "verified_record_ids": ver.verified_record_ids,
        "total_record_ids_checked": ver.total_record_ids_checked,
        "verified_metrics": ver.verified_metrics,
        "total_metrics_checked": ver.total_metrics_checked,
        "verifier_passed": ver.passed,
        "verifier_violation_count": len(ver.violations),
        "s6_false_alarm_rejected": is_s6_clean,
    }


def _evaluate_mode(
    mode: str,
    llm_config: LLMConfig,
    write_cache: bool,
) -> dict[str, Any]:
    skip_challenge = mode == "without_challenge"
    per_scenario: list[dict[str, Any]] = []
    if write_cache and not skip_challenge:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    for sid in EVAL_SCENARIOS:
        gt = _load_ground_truth(sid)
        brief, _ = run_investigation_pipeline(
            sid,
            llm_config=llm_config,
            skip_challenge=skip_challenge,
        )
        if write_cache and not skip_challenge:
            (CACHE_DIR / f"{sid}.json").write_text(
                json.dumps(brief.model_dump(mode="json"), indent=2),
                encoding="utf-8",
            )
        per_scenario.append(
            _score_scenario(brief, gt, require_explicit_rejection_log=not skip_challenge)
        )

    s1_s5 = [r for r in per_scenario if r["scenario_id"] != "S6"]
    s6 = next(r for r in per_scenario if r["scenario_id"] == "S6")

    tot_exp = sum(r["total_expected_count"] for r in s1_s5)
    tot_match_exp = sum(r["matched_expected_count"] for r in s1_s5)
    tot_emit = sum(r["total_emitted_count"] for r in s1_s5)
    tot_match_emit = sum(r["matched_emitted_count"] for r in s1_s5)
    tot_rh = sum(r["red_herrings_total"] for r in per_scenario)
    tot_rh_rej = sum(r["red_herrings_rejected"] for r in per_scenario)
    tot_rec = sum(r["total_record_ids_checked"] for r in per_scenario)
    ver_rec = sum(r["verified_record_ids"] for r in per_scenario)
    tot_met = sum(r["total_metrics_checked"] for r in per_scenario)
    ver_met = sum(r["verified_metrics"] for r in per_scenario)

    recall = (tot_match_exp / tot_exp) if tot_exp else 1.0
    precision = (tot_match_emit / tot_emit) if tot_emit else 0.0
    rh_rate = (tot_rh_rej / tot_rh) if tot_rh else 1.0
    cite_rate = (ver_rec / tot_rec) if tot_rec else 1.0
    arith_rate = (ver_met / tot_met) if tot_met else 1.0
    s6_ok = bool(s6["s6_false_alarm_rejected"])

    gates = {
        "root_cause_recall_ge_85pct": recall >= 0.85,
        "root_cause_precision_ge_80pct": precision >= 0.80,
        "citation_grounding_100pct": cite_rate == 1.0,
        "arithmetic_match_100pct": arith_rate == 1.0,
        "red_herring_rejection_100pct": rh_rate == 1.0,
        "s6_false_alarm_rejected": s6_ok,
    }

    return {
        "mode": mode,
        "summary": {
            "root_cause_recall": round(recall, 4),
            "root_cause_precision": round(precision, 4),
            "citation_grounding_rate": round(cite_rate, 4),
            "arithmetic_match_rate": round(arith_rate, 4),
            "red_herring_rejection_rate": round(rh_rate, 4),
            "red_herrings_rejected": tot_rh_rej,
            "red_herrings_total": tot_rh,
            "s6_false_alarm_rejected": s6_ok,
            "all_gates_passed": all(gates.values()),
        },
        "gates": gates,
        "scenarios": per_scenario,
    }


def run_benchmark(
    modes: list[str],
    *,
    provider: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    timeout_seconds: float | None = None,
    out_path: Path | None = None,
    write_cache: bool = False,
) -> dict[str, Any]:
    effective_provider = provider or "offline_deterministic"
    if effective_provider == "cache":
        effective_provider = "offline_deterministic"
    overrides: dict[str, Any] = {"provider": effective_provider, "model": model, "base_url": base_url}
    if timeout_seconds is not None:
        overrides["timeout_seconds"] = timeout_seconds
    cfg = LLMConfig.from_env(**overrides)

    mode_results: dict[str, Any] = {}
    try:
        for mode in modes:
            mode_results[mode] = _evaluate_mode(mode, cfg, write_cache=write_cache)
    finally:
        close_pool()

    ablation_delta: dict[str, Any] = {}
    if "with_challenge" in mode_results and "without_challenge" in mode_results:
        wc = mode_results["with_challenge"]["summary"]
        wo = mode_results["without_challenge"]["summary"]
        ablation_delta = {
            "recall_delta": round(wc["root_cause_recall"] - wo["root_cause_recall"], 4),
            "precision_delta": round(wc["root_cause_precision"] - wo["root_cause_precision"], 4),
            "red_herring_rejection_delta": round(wc["red_herring_rejection_rate"] - wo["red_herring_rejection_rate"], 4),
            "s6_false_alarm_guard_improvement": int(wc["s6_false_alarm_rejected"]) - int(wo["s6_false_alarm_rejected"]),
        }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider_used": cfg.provider,
        "model_used": "bdi-deterministic-3stage-v1" if cfg.provider == "offline_deterministic" else cfg.model,
        "is_live_llm": cfg.provider != "offline_deterministic",
        "scenarios_evaluated": list(EVAL_SCENARIOS),
        "modes": mode_results,
        "ablation_delta": ablation_delta,
        "overall_passed": bool(mode_results.get("with_challenge", {}).get("summary", {}).get("all_gates_passed", False)),
    }
    target_path = out_path or RESULTS_PATH
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BDI 12-scenario benchmark and ablation harness.")
    parser.add_argument("--modes", nargs="+", default=["with_challenge", "without_challenge"], choices=["with_challenge", "without_challenge"])
    parser.add_argument("--provider", type=str, default=None, help="offline_deterministic | openai_compatible | ollama | gemini | anthropic")
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--base-url", type=str, default=None)
    parser.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout per LLM call in seconds")
    parser.add_argument("--out", type=Path, default=RESULTS_PATH, help="Output JSON report path")
    parser.add_argument("--write-cache", action="store_true", help="Write verified with_challenge briefs to backend/app/cache/")
    args = parser.parse_args()

    report = run_benchmark(
        args.modes,
        provider=args.provider,
        model=args.model,
        base_url=args.base_url,
        timeout_seconds=args.timeout,
        out_path=args.out,
        write_cache=args.write_cache,
    )
    print(f"Benchmark completed | provider={report['provider_used']} | is_live_llm={report['is_live_llm']}")
    for mode, data in report["modes"].items():
        s = data["summary"]
        print(
            f"  [{mode:17s}] recall={s['root_cause_recall']:.1%} precision={s['root_cause_precision']:.1%} "
            f"cite={s['citation_grounding_rate']:.1%} arith={s['arithmetic_match_rate']:.1%} "
            f"rh_rej={s['red_herrings_rejected']}/{s['red_herrings_total']} "
            f"s6_ok={s['s6_false_alarm_rejected']} gates_passed={s['all_gates_passed']}"
        )
    if report["ablation_delta"]:
        print(f"  Ablation delta (with - without): {report['ablation_delta']}")

    if "with_challenge" in report["modes"] and not report["overall_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
