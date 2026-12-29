"""New-seed synthetic benchmark for symmetric shoulder-bobbing motion abstention.

Addresses the 08b9e43 `silent_nod_decoy_nonrigid_limit` failure by evaluating a
predeclared, frozen motion-abstention prototype (`motion_abstention_hybrid`)
against:
  - `compensated_onset_hybrid` (08b9e43 baseline, 3-ROI)
  - `amplitude_cap_only` (naive single-gate 3-ROI RMS-ceiling ablation)
  - `chest_coupled_abstention_hybrid` (closest 4-ROI spatial-coupling rival)

Evaluates 12 synthetic conditions across 3 brand-new seeds disjoint from
20261229 (`20270107`, `20270214`, `20270321`), directly comparing matched
decoys and genuine breathing at overlapping frequencies, quantifying accuracy,
decoy-lock rate, and retained coverage, and mapping exact 3-ROI and 4-ROI
identifiability limits.

Pure Python standard library (Python 3.9+). Synthetic fixtures only: no
cameras, participant media, hardware tests, or trained weights.

Run:
    python3 experiments/respiration/decoy_eval.py
"""

from __future__ import annotations

import json
import math
import random
from dataclasses import asdict
from pathlib import Path
from statistics import mean, median
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from .belt_adapter import is_decoy_lock
    from .estimator import (
        MotionAbstentionConfig,
        estimate_amplitude_cap_hybrid,
        estimate_compensated_onset_hybrid,
        estimate_motion_abstention_hybrid,
    )
    from .synthetic_eval import (
        _clothing_texture,
        _generate_quiet_waveform,
        _generate_speech_waveform,
    )
except ImportError:
    from belt_adapter import is_decoy_lock
    from estimator import (
        MotionAbstentionConfig,
        estimate_amplitude_cap_hybrid,
        estimate_compensated_onset_hybrid,
        estimate_motion_abstention_hybrid,
    )
    from synthetic_eval import (
        _clothing_texture,
        _generate_quiet_waveform,
        _generate_speech_waveform,
    )


DEFAULT_NEW_SEEDS: Tuple[int, ...] = (20270107, 20270214, 20270321)
METHOD_NAMES: Tuple[str, ...] = (
    "compensated_onset_hybrid",
    "amplitude_cap_only",
    "motion_abstention_hybrid",
    "chest_coupled_abstention_hybrid",
)

CONDITION_ORDER: Tuple[str, ...] = (
    "genuine_quiet_overlap_freq",
    "genuine_speech_overlap_freq",
    "genuine_rigid_nod_control",
    "genuine_deep_breathing_high_amp",
    "genuine_apical_weak_chest",
    "decoy_08b9e43_nonrigid_bob",
    "decoy_speech_nonrigid_bob",
    "decoy_matched_amp_distinct_freq",
    "decoy_matched_amp_near_freq",
    "decoy_matched_amp_dominant_overlap",
    "decoy_asymmetric_shrug_speech_mimic",
    "decoy_coupled_torso_heave_limit",
)


def _render_patch(
    displacement_px: float,
    rng: random.Random,
    rows: int = 16,
    cols: int = 2,
    noise_sigma: float = 0.25,
) -> List[List[float]]:
    """Render a synthetic 2D grayscale ROI shifted upward by displacement_px."""
    patch: List[List[float]] = []
    for r in range(rows):
        y_src = r + displacement_px
        row_vals: List[float] = []
        for c in range(cols):
            val = _clothing_texture(y_src, c) + rng.gauss(0.0, noise_sigma)
            row_vals.append(max(0.0, min(255.0, val)))
        patch.append(row_vals)
    return patch


def _lag_series(values: Sequence[float], lag_frames: int) -> List[float]:
    """Shift a waveform forward by lag_frames with edge clamping (models mild chest-shoulder lag)."""
    if lag_frames <= 0:
        return list(values)
    n = len(values)
    return [values[0] if i < lag_frames else values[i - lag_frames] for i in range(n)]


def _simulate_decoy_trial(
    condition: str,
    trial_idx: int,
    seed: int,
    config: MotionAbstentionConfig,
) -> Dict[str, Any]:
    """Simulate one 60 s synthetic 4-ROI trial and score all 4 methods."""
    rng = random.Random(seed)
    fps = 15.0
    duration_s = 60.0
    n_frames = int(round(duration_s * fps)) + 1
    timestamps_s = [i / fps for i in range(n_frames)]

    decoy_bpm: Optional[float] = None
    is_decoy_condition = condition.startswith("decoy_")
    sway = [0.03 * math.sin(2.0 * math.pi * 0.05 * t + 0.3) for t in timestamps_s]
    chest_lag_frames = rng.randint(1, 2)  # ~67-133 ms mild anatomical phase lag

    if condition == "genuine_quiet_overlap_freq":
        target_bpm = rng.uniform(13.0, 19.0)
        amp = rng.uniform(0.26, 0.42)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=amp, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        c_scale = rng.uniform(1.05, 1.25)
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_resp, sway)]

    elif condition == "genuine_speech_overlap_freq":
        mean_ibi = rng.uniform(3.8, 5.6)  # ~10.7-15.8 bpm overlapping decoy band
        amp = rng.uniform(0.32, 0.42)
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=amp)
        sway_freq = rng.uniform(0.23, 0.40)
        sway_phase = rng.uniform(0.0, 2.0 * math.pi)
        rigid = [1.05 * math.sin(2.0 * math.pi * sway_freq * t + sway_phase) for t in timestamps_s]
        c_scale = rng.uniform(1.05, 1.25)
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp, rigid)]
        disp_r = [0.94 * r + s for r, s in zip(resp, rigid)]
        disp_ref = list(rigid)
        disp_chest = [c_scale * r + s for r, s in zip(chest_resp, rigid)]

    elif condition == "genuine_rigid_nod_control":
        target_bpm = rng.uniform(9.5, 11.5) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.5)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.36, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        decoy_bpm = round(rng.uniform(14.5, 17.5), 2)
        nod_phase = rng.uniform(0.0, 2.0 * math.pi)
        nod = [1.05 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + nod_phase) for t in timestamps_s]
        c_scale = rng.uniform(1.05, 1.20)
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + n for r, s, n in zip(resp, sway, nod)]
        disp_r = [0.95 * r + s + n for r, s, n in zip(resp, sway, nod)]
        disp_ref = [s + n for s, n in zip(sway, nod)]
        disp_chest = [c_scale * r + s + n for r, s, n in zip(chest_resp, sway, nod)]

    elif condition == "genuine_deep_breathing_high_amp":
        target_bpm = rng.uniform(13.0, 19.0)
        amp = rng.uniform(0.64, 0.80)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=amp, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        c_scale = rng.uniform(1.05, 1.25)
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp, sway)]
        disp_r = [0.96 * r + s for r, s in zip(resp, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_resp, sway)]

    elif condition == "genuine_apical_weak_chest":
        target_bpm = rng.uniform(12.5, 18.5)
        amp = rng.uniform(0.34, 0.42)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=amp, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        c_scale = rng.uniform(0.25, 0.35)  # attenuated sternum (loose garment / apical breathing)
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s for r, s in zip(resp, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp, sway)]
        disp_ref = list(sway)
        disp_chest = [c_scale * r + s for r, s in zip(chest_resp, sway)]

    elif condition == "decoy_08b9e43_nonrigid_bob":
        target_bpm = rng.uniform(9.5, 11.5) if trial_idx % 2 == 0 else rng.uniform(20.5, 22.5)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.36, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        decoy_bpm = round(rng.uniform(14.5, 17.5), 2)
        bob_phase = rng.uniform(0.0, 2.0 * math.pi)
        bob = [0.78 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + bob_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_speech_nonrigid_bob":
        mean_ibi = rng.uniform(4.8, 6.2)  # ~9.5-12.5 bpm speech breathing
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.36)
        decoy_bpm = round(rng.uniform(16.0, 19.0), 2)
        bob_phase = rng.uniform(0.0, 2.0 * math.pi)
        bob = [0.78 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + bob_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.95 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_matched_amp_distinct_freq":
        # Non-harmonic separation >= 4 bpm, amplitude matched to genuine breathing
        if trial_idx % 2 == 0:
            target_bpm = rng.uniform(9.5, 11.0)
            decoy_bpm = round(rng.uniform(14.5, 16.5), 2)
        else:
            target_bpm = rng.uniform(21.0, 22.5)
            decoy_bpm = round(rng.uniform(14.5, 16.5), 2)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.36, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        bob_phase = rng.uniform(0.0, 2.0 * math.pi)
        bob = [0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + bob_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_matched_amp_near_freq":
        # Overlapping / beating frequency within 1.5-2.4 bpm inside 12-20 bpm band
        target_bpm = rng.uniform(13.5, 17.5)
        delta_bpm = (1.0 if trial_idx % 2 == 0 else -1.0) * rng.uniform(1.6, 2.4)
        decoy_bpm = round(target_bpm + delta_bpm, 2)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.36, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        bob_phase = rng.uniform(0.0, 2.0 * math.pi)
        bob = [0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + bob_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_matched_amp_dominant_overlap":
        # Single-tone 3-ROI identifiability limit: matched-amplitude isolated bob at 14-17.5 bpm
        # over shallow breathing (0.10 px) >= 4 bpm away
        target_bpm = rng.uniform(9.5, 10.5) if trial_idx % 2 == 0 else rng.uniform(20.5, 21.5)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.10, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        decoy_bpm = round(rng.uniform(14.0, 17.5), 2)
        bob_phase = rng.uniform(0.0, 2.0 * math.pi)
        bob = [0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + bob_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.96 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_asymmetric_shrug_speech_mimic":
        # Sawtooth shoulder shrug mimicking speech-breathing kinematics at 13.5-17 bpm
        target_bpm = rng.uniform(9.0, 10.2) if trial_idx % 2 == 0 else rng.uniform(21.0, 22.5)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.10, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        shrug_mean_ibi = rng.uniform(3.6, 4.3)  # ~14-16.7 bpm
        bob, shrug_bpm = _generate_speech_waveform(timestamps_s, rng, shrug_mean_ibi, amp_px=0.38)
        decoy_bpm = shrug_bpm
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_r = [0.95 * r + s + b for r, s, b in zip(resp, sway, bob)]
        disp_ref = list(sway)
        disp_chest = [1.15 * r + s + 0.10 * b for r, s, b in zip(chest_resp, sway, bob)]

    elif condition == "decoy_coupled_torso_heave_limit":
        # Fundamental 4-ROI identifiability limit: matched-amplitude whole-torso heave moving
        # shoulders and upper chest together (0.92 coupling) at overlapping frequency
        target_bpm = rng.uniform(9.5, 10.5) if trial_idx % 2 == 0 else rng.uniform(20.5, 21.5)
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.10, phase=rng.uniform(0.0, 2.0 * math.pi)
        )
        decoy_bpm = round(rng.uniform(14.0, 17.5), 2)
        heave_phase = rng.uniform(0.0, 2.0 * math.pi)
        heave = [0.38 * math.sin(2.0 * math.pi * (decoy_bpm / 60.0) * t + heave_phase) for t in timestamps_s]
        chest_resp = _lag_series(resp, chest_lag_frames)
        disp_l = [r + s + h for r, s, h in zip(resp, sway, heave)]
        disp_r = [0.96 * r + s + h for r, s, h in zip(resp, sway, heave)]
        disp_ref = list(sway)
        disp_chest = [1.10 * r + s + 0.92 * h for r, s, h in zip(chest_resp, sway, heave)]

    else:
        raise ValueError(f"Unknown condition: {condition}")

    left_frames = [_render_patch(d, rng) for d in disp_l]
    right_frames = [_render_patch(d, rng) for d in disp_r]
    ref_frames = [_render_patch(d, rng) for d in disp_ref]
    chest_frames = [_render_patch(d, rng) for d in disp_chest]

    results = {
        "compensated_onset_hybrid": estimate_compensated_onset_hybrid(
            timestamps_s, left_frames, right_frames, rigid_ref=ref_frames
        ),
        "amplitude_cap_only": estimate_amplitude_cap_hybrid(
            timestamps_s,
            left_frames,
            right_frames,
            rigid_ref=ref_frames,
            max_bilateral_rms_px=config.max_bilateral_rms_px,
        ),
        "motion_abstention_hybrid": estimate_motion_abstention_hybrid(
            timestamps_s,
            left_frames,
            right_frames,
            rigid_ref=ref_frames,
            upper_chest=None,
            config=config,
        ),
        "chest_coupled_abstention_hybrid": estimate_motion_abstention_hybrid(
            timestamps_s,
            left_frames,
            right_frames,
            rigid_ref=ref_frames,
            upper_chest=chest_frames,
            config=config,
        ),
    }

    return {
        "condition": condition,
        "seed": seed,
        "trial": trial_idx,
        "is_decoy_condition": is_decoy_condition,
        "reference_bpm": round(ref_bpm, 2),
        "decoy_bpm": decoy_bpm,
        "methods": results,
    }


def _summarize_condition(
    rows: Sequence[Dict[str, Any]],
    constant_bpm: float,
    shuffle_seed: int,
) -> Dict[str, Any]:
    """Summarize retained coverage, accuracy, decoy-lock rate, and abstention reasons."""
    n = len(rows)
    refs = [float(r["reference_bpm"]) for r in rows]
    decoys = [r["decoy_bpm"] for r in rows if r["decoy_bpm"] is not None]
    const_errs = [abs(constant_bpm - y) for y in refs]

    rng = random.Random(shuffle_seed)
    shuffled_refs = list(refs)
    if len(shuffled_refs) > 1:
        rng.shuffle(shuffled_refs)
        if shuffled_refs == refs:
            shuffled_refs = shuffled_refs[1:] + shuffled_refs[:1]

    methods_summary: Dict[str, Any] = {}
    for m_name in METHOD_NAMES:
        accepted = 0
        errs: List[float] = []
        signed: List[float] = []
        shuf_errs: List[float] = []
        decoy_locks = 0
        decoy_scorable = 0
        bad_emissions = 0  # emitted error > 2.5 bpm on decoy/control windows
        reasons: Dict[str, int] = {}

        for idx, r in enumerate(rows):
            res = r["methods"][m_name]
            pred = res["bpm"]
            y = float(r["reference_bpm"])
            d_bpm = r["decoy_bpm"]
            if d_bpm is not None and abs(y - float(d_bpm)) >= 3.0:
                decoy_scorable += 1
            if pred is None:
                for reason in res["reasons"]:
                    reasons[reason] = reasons.get(reason, 0) + 1
            else:
                accepted += 1
                err = abs(float(pred) - y)
                errs.append(err)
                signed.append(float(pred) - y)
                shuf_errs.append(abs(float(pred) - shuffled_refs[idx]))
                if err > 2.5:
                    bad_emissions += 1
                if d_bpm is not None and is_decoy_lock(float(pred), y, float(d_bpm)):
                    decoy_locks += 1

        methods_summary[m_name] = {
            "accepted": accepted,
            "retained_coverage": round(accepted / n, 3) if n else 0.0,
            "abstention_rate": round(1.0 - (accepted / n), 3) if n else 0.0,
            "mae_bpm": round(mean(errs), 3) if errs else None,
            "rmse_bpm": round(math.sqrt(mean([e * e for e in errs])), 3) if errs else None,
            "signed_bias_bpm": round(mean(signed), 3) if signed else None,
            "fraction_over_2_bpm": (
                round(sum(1 for e in errs if e > 2.0) / len(errs), 3) if errs else None
            ),
            "bad_emission_rate_over_2_5_bpm": round(bad_emissions / n, 3) if n else 0.0,
            "shuffled_reference_mae_bpm": round(mean(shuf_errs), 3) if shuf_errs else None,
            "decoy_scorable_windows": decoy_scorable,
            "decoy_lock_rate": (
                round(decoy_locks / decoy_scorable, 3) if decoy_scorable > 0 else None
            ),
            "abstention_reasons": reasons,
        }

    return {
        "trials": n,
        "is_decoy_condition": rows[0]["is_decoy_condition"] if rows else False,
        "reference_range_bpm": [round(min(refs), 2), round(max(refs), 2)] if refs else None,
        "decoy_range_bpm": [round(min(decoys), 2), round(max(decoys), 2)] if decoys else None,
        "constant_control_bpm": round(constant_bpm, 2),
        "constant_control_mae_bpm": round(mean(const_errs), 3) if const_errs else None,
        "methods": methods_summary,
    }


def run_decoy_benchmark(
    seeds: Sequence[int] = DEFAULT_NEW_SEEDS,
    trials_per_seed: int = 4,
    config: MotionAbstentionConfig = MotionAbstentionConfig(),
) -> Dict[str, Any]:
    """Run all 12 decoy & overlapping-frequency conditions across new seeds."""
    all_rows: Dict[str, List[Dict[str, Any]]] = {cond: [] for cond in CONDITION_ORDER}
    per_seed_rows: Dict[int, Dict[str, List[Dict[str, Any]]]] = {
        int(s): {cond: [] for cond in CONDITION_ORDER} for s in seeds
    }

    for s_idx, base_seed in enumerate(seeds):
        for c_idx, cond in enumerate(CONDITION_ORDER):
            for t_idx in range(trials_per_seed):
                trial_seed = int(base_seed) + c_idx * 1000 + t_idx * 37 + s_idx * 13
                row = _simulate_decoy_trial(cond, t_idx, seed=trial_seed, config=config)
                all_rows[cond].append(row)
                per_seed_rows[int(base_seed)][cond].append(row)

    quiet_median = median(
        float(r["reference_bpm"]) for r in all_rows["genuine_quiet_overlap_freq"]
    )
    speech_median = median(
        float(r["reference_bpm"]) for r in all_rows["genuine_speech_overlap_freq"]
    )

    conditions_out: Dict[str, Any] = {}
    for c_idx, cond in enumerate(CONDITION_ORDER):
        const_bpm = speech_median if "speech" in cond else quiet_median
        conditions_out[cond] = _summarize_condition(
            all_rows[cond],
            constant_bpm=const_bpm,
            shuffle_seed=int(seeds[0]) + 500000 + c_idx,
        )

    # Compact per-seed audit for core genuine retention and 08b9e43 decoy blocking
    per_seed_summary: Dict[str, Any] = {}
    for base_seed in seeds:
        s_key = str(base_seed)
        per_seed_summary[s_key] = {}
        for cond in (
            "genuine_quiet_overlap_freq",
            "genuine_speech_overlap_freq",
            "decoy_08b9e43_nonrigid_bob",
            "decoy_matched_amp_distinct_freq",
            "decoy_matched_amp_dominant_overlap",
            "decoy_coupled_torso_heave_limit",
        ):
            const_bpm = speech_median if "speech" in cond else quiet_median
            summ = _summarize_condition(
                per_seed_rows[int(base_seed)][cond],
                constant_bpm=const_bpm,
                shuffle_seed=int(base_seed) + 777,
            )
            per_seed_summary[s_key][cond] = {
                m: {
                    "retained_coverage": summ["methods"][m]["retained_coverage"],
                    "mae_bpm": summ["methods"][m]["mae_bpm"],
                    "decoy_lock_rate": summ["methods"][m]["decoy_lock_rate"],
                }
                for m in METHOD_NAMES
            }

    return {
        "schema": "mirrxor-respiration-decoy-abstention/1",
        "seeds": [int(s) for s in seeds],
        "trials_per_seed": trials_per_seed,
        "trials_per_condition": len(seeds) * trials_per_seed,
        "fps": 15.0,
        "window_duration_s": 60.0,
        "synthetic_only": True,
        "hardware_tested": False,
        "predeclared_config": asdict(config),
        "conditions": conditions_out,
        "per_seed_audit": per_seed_summary,
    }


def main() -> None:
    report = run_decoy_benchmark()
    out_path = Path(__file__).resolve().parent / "decoy_results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    print("New-Seed Shoulder-Decoy Motion Abstention Benchmark (breaths/min)")
    print("-" * 124)
    print(
        f"{'Condition':<36} | {'Hyb Cov/MAE/Lock':>19} | {'Amp Cov/MAE/Lock':>19} | "
        f"{'3ROI Cov/MAE/Lock':>19} | {'4ROI Cov/MAE/Lock':>19}"
    )
    print("-" * 124)

    def _fmt(m: Dict[str, Any]) -> str:
        cov = f"{m['retained_coverage']:.0%}"
        mae = f"{m['mae_bpm']:.2f}" if m["mae_bpm"] is not None else "abst"
        lock = f"{m['decoy_lock_rate']:.0%}" if m["decoy_lock_rate"] is not None else "n/a"
        return f"{cov:>4}/{mae:>5}/{lock:>4}"

    for cond, data in report["conditions"].items():
        ms = data["methods"]
        print(
            f"{cond:<36} | {_fmt(ms['compensated_onset_hybrid']):>19} | "
            f"{_fmt(ms['amplitude_cap_only']):>19} | "
            f"{_fmt(ms['motion_abstention_hybrid']):>19} | "
            f"{_fmt(ms['chest_coupled_abstention_hybrid']):>19}"
        )


if __name__ == "__main__":
    main()
