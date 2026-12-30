"""Five personal rPPG calibration strategies compared head-to-head.

1. uncalibrated_baseline
2. naive_ols_cal
3. unshrunk_ridge_cal
4. robust_shrunk_cal
5. robust_shrunk_with_rollback

All calibrated strategies fit strictly on Days 1-2 calibration windows using
only observable camera ROI estimates, camera quality, and consumer Watch labels
(never ground-truth reference_bpm or latent regime flags). Strategy 5 adds a
strictly causal one-way fail-closed Day-N rollback to population baseline.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
import statistics
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from .simulator import CohortData, WindowSample

STRATEGY_ORDER: Tuple[str, ...] = (
    "uncalibrated_baseline",
    "naive_ols_cal",
    "unshrunk_ridge_cal",
    "robust_shrunk_cal",
    "robust_shrunk_with_rollback",
)

# Locked hyperparameters matching experiments/personal_cal_drift/README.md
POP_WEIGHTS: Tuple[float, float, float] = (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
RIDGE_LAMBDA_A: float = 0.25
RIDGE_LAMBDA_B: float = 50.0

LAG_V3_MIN_QUALITY: float = 0.45
LAG_V3_MAX_STEP_BPM: float = 3.5
LAG_V3_MIN_DAYS: int = 2
LAG_V3_MIN_WINDOWS_PER_DAY: int = 3
LAG_V3_MAX_CROSS_DAY_DIFF_BPM: float = 3.0
CONVEX_HULL_MAX_MEDIAN_EXCESS_BPM: float = 1.75
HUBER_DELTA_BPM: float = 2.0
ROI_PRIOR_LAMBDA: float = 1.5
MAX_WEIGHT_SHIFT: float = 0.55
MIN_ACTIVE_WEIGHT_SHIFT: float = 0.05

# Locked Day-N causal rollback thresholds (README.md Section 3.5)
ROLLBACK_FINGERPRINT_SHIFT_BPM: float = 2.8
ROLLBACK_WATCH_RESIDUAL_BPM: float = 2.5
ROLLBACK_WATCH_MARGIN_BPM: float = 1.0


@dataclass(frozen=True)
class CalibrationModel:
    """Frozen per-person calibration state produced strictly from Days 1-2."""

    person_id: str
    strategy: str
    active: bool
    calibration_days: Tuple[int, ...]
    clean_windows_used: int
    # Affine parameters (used by naive_ols_cal and unshrunk_ridge_cal)
    intercept: float = 0.0
    slope: float = 1.0
    x_center: float = 0.0
    # Convex ROI weights (used by robust_shrunk_cal and robust_shrunk_with_rollback)
    weights: Tuple[float, float, float] = POP_WEIGHTS
    # Day 1-2 camera-internal ROI relative fingerprint for Strategy 5 rollback
    roi_fingerprint: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    top_roi_idx: int = 0
    refusal_reason: Optional[str] = None


@dataclass(frozen=True)
class EvaluationOutput:
    """Strategy predictions and rollback telemetry on unseen Days 3-7."""

    strategy: str
    models: Mapping[str, CalibrationModel]
    predictions: Mapping[str, float]  # window_id -> predicted BPM
    rollback_day: Mapping[str, Optional[int]]  # person_id -> first day rolled back or None


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def _median(values: Sequence[float]) -> float:
    return float(statistics.median(values))


def _mad(values: Sequence[float], center: Optional[float] = None) -> float:
    med = _median(values) if center is None else center
    return _median([abs(v - med) for v in values])


def _roi_relative_vector(roi_bpms: Tuple[float, float, float]) -> Tuple[float, float, float]:
    avg = math.fsum(roi_bpms) / 3.0
    return (roi_bpms[0] - avg, roi_bpms[1] - avg, roi_bpms[2] - avg)


def _lag_v3_filter_day(day_windows: Sequence[WindowSample]) -> List[WindowSample]:
    """Apply Lag-v3 steady-state, quality, and within-day MAD screens to one day."""
    ordered = sorted(day_windows, key=lambda w: w.slot)
    n = len(ordered)
    if n == 0:
        return []

    # Session-level camera ramp screen: if median consecutive camera step exceeds
    # steady-state threshold, the session is an active HR ramp (reject for Lag-v3).
    if n >= 2:
        all_cam_steps = [abs(ordered[i].pop_bpm - ordered[i - 1].pop_bpm) for i in range(1, n)]
        if _median(all_cam_steps) > LAG_V3_MAX_STEP_BPM:
            return []

    steady: List[WindowSample] = []
    for idx, w in enumerate(ordered):
        if w.watch_bpm is None or not (35.0 <= w.watch_bpm <= 210.0):
            continue
        if w.quality < LAG_V3_MIN_QUALITY:
            continue

        # Check local temporal stationarity against adjacent valid windows.
        # Using min() over available neighbors rejects sustained ramps and isolated
        # spikes without falsely discarding clean neighbors adjacent to a single spike.
        cam_steps: List[float] = []
        watch_steps: List[float] = []
        if idx > 0:
            prev = ordered[idx - 1]
            cam_steps.append(abs(w.pop_bpm - prev.pop_bpm))
            if prev.watch_bpm is not None:
                watch_steps.append(abs(w.watch_bpm - prev.watch_bpm))
        if idx + 1 < n:
            nxt = ordered[idx + 1]
            cam_steps.append(abs(nxt.pop_bpm - w.pop_bpm))
            if nxt.watch_bpm is not None:
                watch_steps.append(abs(nxt.watch_bpm - w.watch_bpm))

        if cam_steps and min(cam_steps) > LAG_V3_MAX_STEP_BPM:
            continue
        if watch_steps and min(watch_steps) > LAG_V3_MAX_STEP_BPM:
            continue
        steady.append(w)

    if not steady:
        return []

    # Within-day MAD outlier screen on Watch-vs-camera residual
    residuals = [w.watch_bpm - w.pop_bpm for w in steady if w.watch_bpm is not None]
    med_r = _median(residuals)
    mad_r = _mad(residuals, center=med_r)
    cutoff = max(4.0, 2.5 * 1.4826 * mad_r)
    return [w for w in steady if w.watch_bpm is not None and abs((w.watch_bpm - w.pop_bpm) - med_r) <= cutoff]


def _project_capped_simplex(
    v: Sequence[float],
    low: float = 0.0,
    high: float = 1.0 / 3.0 + MAX_WEIGHT_SHIFT,
) -> Tuple[float, float, float]:
    """Exact O(1) projection of 3D vector onto {w : sum(w) == 1, low <= w_k <= high}."""
    v0, v1, v2 = v[0], v[1], v[2]
    bps = sorted((v0 - high, v1 - high, v2 - high, v0 - low, v1 - low, v2 - low))

    def _sum_at(tau: float) -> float:
        a = v0 - tau
        a = low if a < low else (high if a > high else a)
        b = v1 - tau
        b = low if b < low else (high if b > high else b)
        c = v2 - tau
        c = low if c < low else (high if c > high else c)
        return a + b + c

    tau = bps[0]
    prev_t = bps[0]
    prev_s = _sum_at(prev_t)
    for cur_t in bps[1:]:
        cur_s = _sum_at(cur_t)
        if prev_s >= 1.0 >= cur_s:
            denom = prev_s - cur_s
            tau = prev_t if denom <= 1e-15 else prev_t + (cur_t - prev_t) * (prev_s - 1.0) / denom
            break
        prev_t, prev_s = cur_t, cur_s

    w0 = _clamp(v0 - tau, low, high)
    w1 = _clamp(v1 - tau, low, high)
    w2 = _clamp(v2 - tau, low, high)
    total = w0 + w1 + w2
    if abs(total - 1.0) > 1e-12:
        w0 /= total
        w1 /= total
        w2 /= total
    return (w0, w1, w2)


def _fit_huber_convex_roi_weights(
    clean_windows: Sequence[WindowSample],
) -> Tuple[float, float, float]:
    """Minimize mean Huber loss + L2 prior shrinkage over capped 3-simplex."""
    w0 = w1 = w2 = 1.0 / 3.0
    inv_n = 1.0 / float(len(clean_windows))
    max_w = 1.0 / 3.0 + MAX_WEIGHT_SHIFT
    delta = HUBER_DELTA_BPM
    two_lam = 2.0 * ROI_PRIOR_LAMBDA
    prior = 1.0 / 3.0

    # Center ROI features around pop_bpm to keep gradient scale small and well-conditioned
    centered = [
        (
            ws.roi_bpms[0] - ws.pop_bpm,
            ws.roi_bpms[1] - ws.pop_bpm,
            ws.roi_bpms[2] - ws.pop_bpm,
            ws.watch_bpm - ws.pop_bpm,  # type: ignore[operator]
        )
        for ws in clean_windows
    ]
    max_dx_sq = max(d0 * d0 + d1 * d1 + d2 * d2 for d0, d1, d2, _ in centered)
    lip = max(1.0, max_dx_sq + two_lam)
    lr = 0.85 / lip

    for _ in range(60):
        g0 = two_lam * (w0 - prior)
        g1 = two_lam * (w1 - prior)
        g2 = two_lam * (w2 - prior)
        for d0, d1, d2, target in centered:
            err = (w0 * d0 + w1 * d1 + w2 * d2) - target
            if err > delta:
                dl = delta * inv_n
            elif err < -delta:
                dl = -delta * inv_n
            else:
                dl = err * inv_n
            g0 += dl * d0
            g1 += dl * d1
            g2 += dl * d2
        nw0, nw1, nw2 = _project_capped_simplex((w0 - lr * g0, w1 - lr * g1, w2 - lr * g2), 0.0, max_w)
        if abs(nw0 - w0) < 1e-5 and abs(nw1 - w1) < 1e-5 and abs(nw2 - w2) < 1e-5:
            return (nw0, nw1, nw2)
        w0, w1, w2 = nw0, nw1, nw2
    return (w0, w1, w2)


def _fit_person(
    person_id: str,
    strategy: str,
    cal_windows: Sequence[WindowSample],
) -> CalibrationModel:
    """Fit one strategy for one participant using strictly Days 1-2 windows."""
    # Safety assertion: calibration never accepts test-role windows
    for w in cal_windows:
        if w.role != "calibration":
            raise ValueError("Calibration received non-calibration window (same-day/future leakage)")

    cal_days = tuple(sorted({w.day for w in cal_windows}))

    if strategy == "uncalibrated_baseline":
        return CalibrationModel(
            person_id=person_id,
            strategy=strategy,
            active=False,
            calibration_days=cal_days,
            clean_windows_used=0,
        )

    valid_pairs = [w for w in cal_windows if w.watch_bpm is not None]
    if not valid_pairs:
        return CalibrationModel(
            person_id=person_id,
            strategy=strategy,
            active=False,
            calibration_days=cal_days,
            clean_windows_used=0,
            refusal_reason="no_valid_watch_pairs",
        )

    if strategy == "naive_ols_cal":
        xs = [w.pop_bpm for w in valid_pairs]
        ys = [float(w.watch_bpm) for w in valid_pairs if w.watch_bpm is not None]
        mx = _mean(xs)
        my = _mean(ys)
        sxx = math.fsum((x - mx) ** 2 for x in xs)
        if sxx > 1e-6:
            b = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
            a = my - b * mx
        else:
            b = 1.0
            a = my - mx
        return CalibrationModel(
            person_id=person_id,
            strategy=strategy,
            active=True,
            calibration_days=cal_days,
            clean_windows_used=len(valid_pairs),
            intercept=a,
            slope=b,
            x_center=0.0,
        )

    if strategy == "unshrunk_ridge_cal":
        # y_hat = x + a + b * (x - mx) minimizing sum((x + a + b*(x - mx) - y)^2) + lam_a*a^2 + lam_b*b^2
        xs = [w.pop_bpm for w in valid_pairs]
        rs = [float(w.watch_bpm) - w.pop_bpm for w in valid_pairs if w.watch_bpm is not None]
        n = float(len(xs))
        mx = _mean(xs)
        sxx = math.fsum((x - mx) ** 2 for x in xs)
        sum_r = math.fsum(rs)
        sum_xr = math.fsum((x - mx) * r for x, r in zip(xs, rs))
        a = sum_r / (n + RIDGE_LAMBDA_A)
        b_delta = sum_xr / (sxx + RIDGE_LAMBDA_B)
        return CalibrationModel(
            person_id=person_id,
            strategy=strategy,
            active=True,
            calibration_days=cal_days,
            clean_windows_used=len(valid_pairs),
            intercept=a,
            slope=1.0 + b_delta,
            x_center=mx,
        )

    if strategy in ("robust_shrunk_cal", "robust_shrunk_with_rollback"):
        # Stage A: Lag-v3 steady-state & MAD screen per calibration day
        by_day: Dict[int, List[WindowSample]] = defaultdict(list)
        for w in cal_windows:
            by_day[w.day].append(w)

        clean_by_day: Dict[int, List[WindowSample]] = {}
        for day, d_wins in sorted(by_day.items()):
            cleaned = _lag_v3_filter_day(d_wins)
            if len(cleaned) >= LAG_V3_MIN_WINDOWS_PER_DAY:
                clean_by_day[day] = cleaned

        # Stage B: Minimum clean calibration days + cross-day consistency gate
        if len(clean_by_day) < LAG_V3_MIN_DAYS:
            return CalibrationModel(
                person_id=person_id,
                strategy=strategy,
                active=False,
                calibration_days=cal_days,
                clean_windows_used=sum(len(v) for v in clean_by_day.values()),
                refusal_reason="insufficient_clean_days",
            )

        day_medians = [
            _median([float(w.watch_bpm) - w.pop_bpm for w in d_wins if w.watch_bpm is not None])
            for _, d_wins in sorted(clean_by_day.items())
        ]
        if max(day_medians) - min(day_medians) > LAG_V3_MAX_CROSS_DAY_DIFF_BPM:
            return CalibrationModel(
                person_id=person_id,
                strategy=strategy,
                active=False,
                calibration_days=cal_days,
                clean_windows_used=sum(len(v) for v in clean_by_day.values()),
                refusal_reason="cross_day_inconsistency",
            )

        clean_all = [w for _, d_wins in sorted(clean_by_day.items()) for w in d_wins]

        # Stage C1: Convex-hull Watch-sanity gate
        # If Watch lies systematically outside all 3 physical facial ROIs, refuse adaptation!
        hull_excesses = [
            max(0.0, float(w.watch_bpm) - max(w.roi_bpms), min(w.roi_bpms) - float(w.watch_bpm))
            for w in clean_all
            if w.watch_bpm is not None
        ]
        if _median(hull_excesses) > CONVEX_HULL_MAX_MEDIAN_EXCESS_BPM:
            return CalibrationModel(
                person_id=person_id,
                strategy=strategy,
                active=False,
                calibration_days=cal_days,
                clean_windows_used=len(clean_all),
                refusal_reason="watch_outside_roi_convex_hull",
            )

        # Stage C2: Huber-shrunk convex multi-ROI weights (zero unanchored scalar intercept)
        weights = _fit_huber_convex_roi_weights(clean_all)
        max_shift = max(abs(weights[k] - POP_WEIGHTS[k]) for k in range(3))
        if max_shift < MIN_ACTIVE_WEIGHT_SHIFT:
            return CalibrationModel(
                person_id=person_id,
                strategy=strategy,
                active=False,
                calibration_days=cal_days,
                clean_windows_used=len(clean_all),
                weights=POP_WEIGHTS,
                refusal_reason="negligible_roi_shift",
            )

        # Compute Day 1-2 camera-internal relative ROI fingerprint for Strategy 5 rollback
        rel_vecs = [_roi_relative_vector(w.roi_bpms) for w in clean_all]
        fingerprint = (
            _median([v[0] for v in rel_vecs]),
            _median([v[1] for v in rel_vecs]),
            _median([v[2] for v in rel_vecs]),
        )
        top_roi = max(range(3), key=lambda k: weights[k])

        return CalibrationModel(
            person_id=person_id,
            strategy=strategy,
            active=True,
            calibration_days=cal_days,
            clean_windows_used=len(clean_all),
            weights=weights,
            roi_fingerprint=fingerprint,
            top_roi_idx=top_roi,
        )

    raise ValueError(f"Unknown strategy: {strategy}")


def fit_strategy(cohort: CohortData, strategy: str) -> Dict[str, CalibrationModel]:
    """Fit one strategy across all participants strictly on Days 1-2 calibration data."""
    if strategy not in STRATEGY_ORDER:
        raise ValueError(f"Unknown strategy: {strategy}")
    by_person: Dict[str, List[WindowSample]] = defaultdict(list)
    for w in cohort.calibration_windows:
        by_person[w.person_id].append(w)
    return {
        subj.person_id: _fit_person(subj.person_id, strategy, by_person[subj.person_id])
        for subj in cohort.subjects
    }


def _apply_model_to_window(model: CalibrationModel, w: WindowSample, rolled_back: bool) -> float:
    """Apply frozen calibration model (or population fallback) to one test window."""
    if not model.active or rolled_back or model.strategy == "uncalibrated_baseline":
        return w.pop_bpm
    if model.strategy == "naive_ols_cal":
        return _clamp(model.intercept + model.slope * w.pop_bpm, 25.0, 250.0)
    if model.strategy == "unshrunk_ridge_cal":
        return _clamp(
            w.pop_bpm + model.intercept + (model.slope - 1.0) * (w.pop_bpm - model.x_center),
            25.0,
            250.0,
        )
    # robust_shrunk_cal / robust_shrunk_with_rollback: convex ROI weighting
    pred = (
        model.weights[0] * w.roi_bpms[0]
        + model.weights[1] * w.roi_bpms[1]
        + model.weights[2] * w.roi_bpms[2]
    )
    return _clamp(pred, 25.0, 250.0)


def predict_test_windows(
    cohort: CohortData,
    models: Mapping[str, CalibrationModel],
) -> EvaluationOutput:
    """Generate strictly causal Day 3-7 predictions (and rollback trace for Strategy 5)."""
    # Verify strict future-day separation for every test window
    for w in cohort.test_windows:
        if w.role != "test":
            raise ValueError("Non-test window found in cohort.test_windows")
        model = models[w.person_id]
        if model.calibration_days and w.day <= max(model.calibration_days):
            raise ValueError(
                f"Same-day or backward leakage: test day {w.day} <= cal day {max(model.calibration_days)}"
            )

    strategy = next(iter(models.values())).strategy
    by_person_day: Dict[str, Dict[int, List[WindowSample]]] = defaultdict(lambda: defaultdict(list))
    for w in cohort.test_windows:
        by_person_day[w.person_id][w.day].append(w)

    predictions: Dict[str, float] = {}
    rollback_day: Dict[str, Optional[int]] = {subj.person_id: None for subj in cohort.subjects}

    for subj in cohort.subjects:
        pid = subj.person_id
        model = models[pid]
        rolled_back = False

        for day in sorted(by_person_day[pid]):
            day_wins = sorted(by_person_day[pid][day], key=lambda x: x.slot)
            day_rest_rel: List[float] = []
            day_rest_cal_res: List[float] = []
            day_rest_base_res: List[float] = []

            for w in day_wins:
                # Strictly causal Day-N rollback monitor for Strategy 5
                if (
                    strategy == "robust_shrunk_with_rollback"
                    and model.active
                    and not rolled_back
                    and w.state == "rest"
                ):
                    rel_vec = _roi_relative_vector(w.roi_bpms)
                    day_rest_rel.append(rel_vec[model.top_roi_idx])

                    if w.watch_bpm is not None and 35.0 <= w.watch_bpm <= 210.0:
                        cal_est = _apply_model_to_window(model, w, rolled_back=False)
                        day_rest_cal_res.append(cal_est - w.watch_bpm)
                        day_rest_base_res.append(w.pop_bpm - w.watch_bpm)

                    # Evaluate locked thresholds on 2-window resting check-in mean (or strong single-window excursion)
                    n_rest = len(day_rest_rel)
                    fp_shift = abs(_mean(day_rest_rel) - model.roi_fingerprint[model.top_roi_idx])
                    fp_trigger = (
                        (n_rest >= 2 and fp_shift >= ROLLBACK_FINGERPRINT_SHIFT_BPM)
                        or (n_rest == 1 and fp_shift >= 1.65 * ROLLBACK_FINGERPRINT_SHIFT_BPM)
                    )

                    watch_trigger = False
                    if len(day_rest_cal_res) >= 2:
                        err_cal = abs(_mean(day_rest_cal_res))
                        err_base = abs(_mean(day_rest_base_res))
                        if (
                            err_cal >= ROLLBACK_WATCH_RESIDUAL_BPM
                            and (err_cal - err_base) >= ROLLBACK_WATCH_MARGIN_BPM
                        ):
                            watch_trigger = True
                    elif len(day_rest_cal_res) == 1:
                        err_cal = abs(day_rest_cal_res[0])
                        err_base = abs(day_rest_base_res[0])
                        if (
                            err_cal >= 1.8 * ROLLBACK_WATCH_RESIDUAL_BPM
                            and (err_cal - err_base) >= 1.8 * ROLLBACK_WATCH_MARGIN_BPM
                        ):
                            watch_trigger = True

                    if fp_trigger or watch_trigger:
                        rolled_back = True
                        rollback_day[pid] = day

                predictions[w.window_id] = _apply_model_to_window(model, w, rolled_back=rolled_back)

    return EvaluationOutput(
        strategy=strategy,
        models=models,
        predictions=predictions,
        rollback_day=rollback_day,
    )


def evaluate_strategy_on_cohort(cohort: CohortData, strategy: str) -> EvaluationOutput:
    """Fit on Days 1-2 and predict strictly causally on unseen Days 3-7."""
    models = fit_strategy(cohort, strategy)
    return predict_test_windows(cohort, models)
