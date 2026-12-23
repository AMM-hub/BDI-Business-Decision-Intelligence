"""Scope-appropriate statistical anomaly tests (robust z-score, YoY seasonal, two-proportion z / Fisher)."""

from __future__ import annotations

import math
from typing import Literal, Sequence

import numpy as np
from pydantic import BaseModel
from scipy import stats


class StatTestResult(BaseModel):
    test_type: Literal["robust_z", "yoy_robust_z", "seasonal_robust_z", "two_proportion_z", "fisher_exact"]
    current_value: float
    baseline_value: float
    delta: float
    delta_pct: float | None
    z_score: float | None
    p_value: float
    is_significant: bool
    direction: Literal["higher", "lower", "flat"]
    sample_size_current: int
    sample_size_baseline: int
    low_sample_warning: bool = False
    note: str = ""


def _round_opt(val: float | None, digits: int = 4) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(float(val), digits)


def robust_z_score(
    current_value: float,
    baseline_values: Sequence[float],
    *,
    test_type: Literal["robust_z", "yoy_robust_z", "seasonal_robust_z"] = "robust_z",
    alpha: float = 0.01,
    floor: float = 0.05,
    min_abs_delta: float = 0.0,
    min_rel_delta: float = 0.0,
    min_rel_scale_pct: float = 0.03,
    sample_size_current: int = 1,
    min_baseline_points: int = 2,
    note: str = "",
) -> StatTestResult:
    """Compare current_value against baseline_values via median/MAD robust z-score."""
    vals = [float(v) for v in baseline_values if v is not None and math.isfinite(float(v))]
    if len(vals) == 0:
        return StatTestResult(
            test_type=test_type,
            current_value=round(float(current_value), 4),
            baseline_value=0.0,
            delta=0.0,
            delta_pct=None,
            z_score=None,
            p_value=1.0,
            is_significant=False,
            direction="flat",
            sample_size_current=sample_size_current,
            sample_size_baseline=0,
            low_sample_warning=True,
            note="Insufficient baseline observations.",
        )

    arr = np.asarray(vals, dtype=float)
    median = float(np.median(arr))
    mad = float(np.median(np.abs(arr - median)))
    scale = max(1.4826 * mad, floor, abs(median) * min_rel_scale_pct)

    delta = float(current_value) - median
    delta_pct = (delta / abs(median)) if abs(median) > 1e-9 else None
    z = delta / scale
    p_val = float(2.0 * stats.norm.sf(abs(z)))

    low_sample = len(vals) < min_baseline_points
    rel_ok = True if delta_pct is None else (abs(delta_pct) >= min_rel_delta)
    abs_ok = abs(delta) >= min_abs_delta
    is_sig = (not low_sample) and (p_val < alpha) and abs_ok and rel_ok

    direction: Literal["higher", "lower", "flat"] = "flat"
    if delta > 1e-9:
        direction = "higher"
    elif delta < -1e-9:
        direction = "lower"

    return StatTestResult(
        test_type=test_type,
        current_value=round(float(current_value), 4),
        baseline_value=round(median, 4),
        delta=round(delta, 4),
        delta_pct=_round_opt(delta_pct, 4),
        z_score=_round_opt(z, 3),
        p_value=round(p_val, 6),
        is_significant=bool(is_sig),
        direction=direction,
        sample_size_current=sample_size_current,
        sample_size_baseline=len(vals),
        low_sample_warning=low_sample,
        note=note,
    )


def two_proportion_z_test(
    curr_num: int,
    curr_den: int,
    base_num: int,
    base_den: int,
    *,
    alpha: float = 0.01,
    min_abs_delta: float = 0.05,
    min_rel_delta: float = 0.0,
    min_n: int = 20,
    note: str = "",
) -> StatTestResult:
    """Pooled two-proportion z-test with Fisher exact fallback when expected cell count < 5."""
    if curr_den <= 0 or base_den <= 0:
        p_curr = (curr_num / curr_den) if curr_den > 0 else 0.0
        p_base = (base_num / base_den) if base_den > 0 else 0.0
        return StatTestResult(
            test_type="two_proportion_z",
            current_value=round(p_curr, 4),
            baseline_value=round(p_base, 4),
            delta=round(p_curr - p_base, 4),
            delta_pct=None,
            z_score=None,
            p_value=1.0,
            is_significant=False,
            direction="flat",
            sample_size_current=curr_den,
            sample_size_baseline=base_den,
            low_sample_warning=True,
            note="Empty denominator.",
        )

    p_curr = curr_num / curr_den
    p_base = base_num / base_den
    delta = p_curr - p_base
    delta_pct = (delta / p_base) if p_base > 1e-9 else None
    low_sample = curr_den < min_n or base_den < min_n

    total_num = curr_num + base_num
    total_den = curr_den + base_den
    p_pool = total_num / total_den
    exp_cells = (
        curr_den * p_pool,
        curr_den * (1.0 - p_pool),
        base_den * p_pool,
        base_den * (1.0 - p_pool),
    )

    test_used: Literal["two_proportion_z", "fisher_exact"] = "two_proportion_z"
    if min(exp_cells) < 5.0:
        test_used = "fisher_exact"
        table = [[curr_num, curr_den - curr_num], [base_num, base_den - base_num]]
        _, p_val = stats.fisher_exact(table, alternative="two-sided")
        p_val = float(p_val)
        z_equiv = float(stats.norm.isf(max(p_val / 2.0, 1e-12)))
        z_score = math.copysign(z_equiv, delta) if abs(delta) > 1e-12 else 0.0
    else:
        se = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 / curr_den + 1.0 / base_den))
        if se <= 1e-12:
            z_score = 0.0
            p_val = 1.0
        else:
            z_score = delta / se
            p_val = float(2.0 * stats.norm.sf(abs(z_score)))

    rel_ok = True if delta_pct is None else (abs(delta_pct) >= min_rel_delta)
    abs_ok = abs(delta) >= min_abs_delta
    is_sig = (not low_sample) and (p_val < alpha) and abs_ok and rel_ok

    direction: Literal["higher", "lower", "flat"] = "flat"
    if delta > 1e-9:
        direction = "higher"
    elif delta < -1e-9:
        direction = "lower"

    extra_note = note
    if low_sample:
        extra_note = (extra_note + " Low sample warning (n < " + str(min_n) + ").").strip()

    return StatTestResult(
        test_type=test_used,
        current_value=round(p_curr, 4),
        baseline_value=round(p_base, 4),
        delta=round(delta, 4),
        delta_pct=_round_opt(delta_pct, 4),
        z_score=_round_opt(z_score, 3),
        p_value=round(p_val, 6),
        is_significant=bool(is_sig),
        direction=direction,
        sample_size_current=curr_den,
        sample_size_baseline=base_den,
        low_sample_warning=low_sample,
        note=extra_note,
    )
