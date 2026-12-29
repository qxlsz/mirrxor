"""Deterministic synthetic benchmark for shoulder & upper-chest video respiration.

Generates purely synthetic 2D grayscale shoulder, upper-chest, and rigid
reference image patches (no camera, no participant media, no model weights) to
stress-test zero-weight respiratory rate estimators across quiet rest,
asymmetric non-stationary speech breathing, rigid torso sway, unilateral
gestures, coarse video-codec quantization, and null rejection controls.

Run:
    python3 experiments/respiration/synthetic_eval.py
"""

from __future__ import annotations

import json
import math
import random
from pathlib import Path
from statistics import mean, median
from typing import Dict, List, Optional, Sequence, Tuple

try:
    from .estimator import (
        estimate_compensated_onset_hybrid,
        estimate_vertical_profile_fft,
    )
except ImportError:
    from estimator import (
        estimate_compensated_onset_hybrid,
        estimate_vertical_profile_fft,
    )


def _clothing_texture(y: float, x: int) -> float:
    """Smooth realistic collar/shoulder edge + subtle fabric vertical gradient."""
    # Strong horizontal shoulder/collar transition around row 10 + mild fabric folds
    edge = 42.0 / (1.0 + math.exp(-0.75 * (y - 10.0)))
    folds = 12.0 * math.sin(0.55 * y + 0.15 * x) + 6.0 * math.cos(0.9 * y - 0.1 * x)
    return 90.0 + edge + folds


def _render_patch(
    displacement_px: float,
    rows: int = 16,
    cols: int = 4,
    rng: Optional[random.Random] = None,
    noise_sigma: float = 0.25,
    quant_step: float = 0.0,
    contrast_scale: float = 1.0,
) -> List[List[float]]:
    """Render a synthetic 2D grayscale ROI shifted upward by displacement_px."""
    patch: List[List[float]] = []
    for r in range(rows):
        # Upward chest/shoulder lift shifts texture upward (sample at r + displacement_px)
        y_src = r + displacement_px
        row_vals: List[float] = []
        for c in range(cols):
            val = 128.0 + contrast_scale * (_clothing_texture(y_src, c) - 128.0)
            if rng is not None and noise_sigma > 0.0:
                val += rng.gauss(0.0, noise_sigma)
            if quant_step > 0.0:
                val = round(val / quant_step) * quant_step
            row_vals.append(max(0.0, min(255.0, val)))
        patch.append(row_vals)
    return patch


def _generate_quiet_waveform(
    timestamps_s: Sequence[float],
    target_bpm: float,
    amp_px: float,
    phase: float,
) -> Tuple[List[float], float]:
    """Symmetric sinusoidal quiet-rest respiratory displacement and reference BPM."""
    freq_hz = target_bpm / 60.0
    wave = [amp_px * math.sin(2.0 * math.pi * freq_hz * t + phase) for t in timestamps_s]
    return wave, target_bpm


def _generate_speech_waveform(
    timestamps_s: Sequence[float],
    rng: random.Random,
    mean_ibi_s: float,
    amp_px: float,
) -> Tuple[List[float], float]:
    """Asymmetric sawtooth-like speech breathing (Fuchs & Rochet-Capellan 2021).

    Models rapid inspiratory upstrokes (~0.40-0.55 s) followed by prolonged,
    linguistically variable expiratory breath groups (2.2-8.5 s).
    Reference BPM follows MirrXor's reviewed peak-to-peak definition:
        60 * (N - 1) / (t_last - t_first)
    computed from exact synthetic inspiratory onset timestamps inside the window.
    """
    duration_s = timestamps_s[-1] - timestamps_s[0]
    onsets: List[float] = []
    t_cur = rng.uniform(0.8, min(3.5, mean_ibi_s * 0.6))
    while t_cur < duration_s - 0.8:
        onsets.append(t_cur)
        # Speech breath-group duration varies widely with phrase length (CV ~ 28%)
        ibi = max(2.4, min(9.5, rng.gauss(mean_ibi_s, 0.28 * mean_ibi_s)))
        t_cur += ibi

    # Build continuous sawtooth displacement with realistic smooth inhalation ramp
    wave: List[float] = []
    insp_durs = [rng.uniform(0.38, 0.58) for _ in onsets]
    cycle_amps = [amp_px * rng.uniform(0.80, 1.25) for _ in onsets]

    for t in timestamps_s:
        # Locate active cycle
        val = 0.0
        for idx, t0 in enumerate(onsets):
            t_next = onsets[idx + 1] if idx + 1 < len(onsets) else duration_s + mean_ibi_s
            if t0 <= t < t_next:
                t_in = insp_durs[idx]
                a = cycle_amps[idx]
                dt = t - t0
                if dt <= t_in:
                    # Smooth fast cosine upstroke from -a to +a
                    u = dt / t_in
                    val = -a + 2.0 * a * 0.5 * (1.0 - math.cos(math.pi * u))
                else:
                    # Gradual, controlled expiratory decay from +a down to -a
                    exp_dur = max(0.5, (t_next - t0) - t_in)
                    u = min(1.0, (dt - t_in) / exp_dur)
                    # Slight concave-down speech recoil curve
                    val = a * (1.0 - 2.0 * (u ** 0.85))
                break
            elif idx == 0 and t < t0:
                # Pre-first-onset gentle expiration tail
                u = t / max(0.5, t0)
                val = cycle_amps[0] * (0.6 - 1.6 * u)
                break
        wave.append(val)

    ref_bpm = 60.0 * (len(onsets) - 1) / (onsets[-1] - onsets[0])
    return wave, round(ref_bpm, 2)


def _simulate_condition_trial(
    condition: str,
    trial_idx: int,
    seed: int,
) -> Dict[str, object]:
    """Generate one synthetic video-patch trial and evaluate both estimators."""
    rng = random.Random(seed)
    fps = 15.0
    duration_s = 20.0 if condition in ("quiet_20s_window", "speech_20s_window") else 60.0
    n_frames = int(round(duration_s * fps)) + 1
    timestamps_s = [i / fps for i in range(n_frames)]

    # Default parameters
    noise_sigma = 0.25
    quant_step = 0.0
    contrast_scale = 1.0
    ref_bpm: Optional[float] = None

    if condition in ("quiet_rest", "quiet_20s_window"):
        target_bpm = 10.0 + (trial_idx % 8) * 2.0  # 10 to 24 bpm
        resp, ref_bpm = _generate_quiet_waveform(
            timestamps_s, target_bpm=target_bpm, amp_px=0.35, phase=rng.uniform(0, 6.28)
        )
        sway = [0.03 * math.sin(2.0 * math.pi * 0.05 * t) for t in timestamps_s]
        disp_l = [r + s for r, s in zip(resp, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp, sway)]
        disp_ref = list(sway)

    elif condition in ("speech_clean", "speech_20s_window"):
        mean_ibi = 3.8 + (trial_idx % 6) * 0.7  # ~8.5 to 15.5 bpm
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.38)
        disp_l = list(resp)
        disp_r = [0.92 * r for r in resp]
        disp_ref = [0.0] * n_frames

    elif condition == "speech_rigid_sway":
        mean_ibi = 3.8 + (trial_idx % 6) * 0.7
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.36)
        # Common-mode head/torso sway at 0.22-0.42 Hz (3x larger than breathing!)
        sway_freq = rng.uniform(0.24, 0.42)
        sway_phase = rng.uniform(0.0, 6.28)
        sway = [
            1.10 * math.sin(2.0 * math.pi * sway_freq * t + sway_phase)
            for t in timestamps_s
        ]
        disp_l = [r + s for r, s in zip(resp, sway)]
        disp_r = [0.95 * r + s for r, s in zip(resp, sway)]
        disp_ref = list(sway)

    elif condition == "speech_gestures_mild":
        mean_ibi = 4.0 + (trial_idx % 6) * 0.65
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.38)
        disp_l = list(resp)
        disp_r = [0.94 * r for r in resp]
        disp_ref = [0.0] * n_frames
        # Inject 2 brief unilateral arm/shoulder gesture bursts (~1.2 s each, ~4% frames)
        for burst_t in (14.0 + (trial_idx % 5), 39.0 + (trial_idx % 4)):
            for i, t in enumerate(timestamps_s):
                if burst_t <= t <= burst_t + 1.2:
                    u = (t - burst_t) / 1.2
                    disp_l[i] += 2.2 * math.sin(math.pi * u)

    elif condition == "speech_heavy_motion":
        mean_ibi = 4.2 + (trial_idx % 5) * 0.6
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.35)
        # Severe continuous asymmetric shrugs/gestures corrupting >40% of window
        disp_l = []
        disp_r = []
        disp_ref = []
        for i, t in enumerate(timestamps_s):
            g_l = 2.8 * math.sin(2.0 * math.pi * 0.75 * t + 0.4) + rng.gauss(0.0, 0.55)
            g_r = 2.5 * math.cos(2.0 * math.pi * 0.53 * t + 1.1) + rng.gauss(0.0, 0.55)
            disp_l.append(resp[i] + g_l)
            disp_r.append(resp[i] + g_r)
            disp_ref.append(0.3 * math.sin(2.0 * math.pi * 0.2 * t))

    elif condition == "speech_quantized_codec":
        mean_ibi = 3.9 + (trial_idx % 6) * 0.65
        resp, ref_bpm = _generate_speech_waveform(timestamps_s, rng, mean_ibi, amp_px=0.22)
        # Simulate coarse H.264/HEVC quantization + skip-macroblock deadzone on small motion
        quant_step = 10.0
        noise_sigma = 0.6
        disp_l = [0.0 if abs(r) < 0.08 else round(r * 4.0) / 4.0 for r in resp]
        disp_r = [0.0 if abs(r) < 0.08 else round(r * 4.0) / 4.0 for r in resp]
        disp_ref = [0.0] * n_frames

    elif condition == "null_rejection":
        # Four deterministic failure modes: flat, low-contrast, frozen, gap
        mode = trial_idx % 4
        ref_bpm = None
        if mode == 0:  # Flat gray frames
            contrast_scale = 0.0
            noise_sigma = 0.0
            disp_l = [0.0] * n_frames
            disp_r = [0.0] * n_frames
            disp_ref = [0.0] * n_frames
        elif mode == 1:  # Frozen identical texture frames
            noise_sigma = 0.0
            disp_l = [0.0] * n_frames
            disp_r = [0.0] * n_frames
            disp_ref = [0.0] * n_frames
        elif mode == 2:  # Severe timestamp gap (> 0.25 s)
            disp_l = [0.3 * math.sin(2.0 * math.pi * 0.25 * t) for t in timestamps_s]
            disp_r = list(disp_l)
            disp_ref = [0.0] * n_frames
            timestamps_s = [t + (0.6 if i >= 120 else 0.0) for i, t in enumerate(timestamps_s)]
        else:  # Zero-motion noisy static scene
            disp_l = [0.0] * n_frames
            disp_r = [0.0] * n_frames
            disp_ref = [0.0] * n_frames
    else:
        raise ValueError(f"Unknown condition: {condition}")

    left_frames = [
        _render_patch(d, rng=rng, noise_sigma=noise_sigma, quant_step=quant_step, contrast_scale=contrast_scale)
        for d in disp_l
    ]
    right_frames = [
        _render_patch(d, rng=rng, noise_sigma=noise_sigma, quant_step=quant_step, contrast_scale=contrast_scale)
        for d in disp_r
    ]
    ref_frames = [
        _render_patch(d, rng=rng, noise_sigma=noise_sigma, quant_step=quant_step, contrast_scale=contrast_scale)
        for d in disp_ref
    ]

    fft_res = estimate_vertical_profile_fft(
        timestamps_s, left_frames, right_frames, rigid_ref=ref_frames
    )
    hybrid_res = estimate_compensated_onset_hybrid(
        timestamps_s, left_frames, right_frames, rigid_ref=ref_frames
    )

    return {
        "condition": condition,
        "trial": trial_idx,
        "duration_s": duration_s,
        "reference_bpm": ref_bpm,
        "vertical_profile_fft": fft_res,
        "compensated_onset_hybrid": hybrid_res,
    }


def _summarize_condition(
    rows: Sequence[Dict[str, object]],
    constant_bpm: float,
    shuffle_seed: int,
) -> Dict[str, object]:
    """Compute aggregate coverage, MAE, RMSE, >2 bpm error rate, and controls."""
    n = len(rows)
    refs = [r["reference_bpm"] for r in rows]
    valid_refs = [x for x in refs if x is not None]

    out: Dict[str, object] = {
        "trials": n,
        "duration_s": rows[0]["duration_s"] if rows else None,
        "reference_range_bpm": (
            [round(min(valid_refs), 2), round(max(valid_refs), 2)] if valid_refs else None
        ),
        "methods": {},
    }

    # Constant median control
    if valid_refs:
        const_errs = [abs(constant_bpm - y) for y in valid_refs]
        out["constant_control_bpm"] = round(constant_bpm, 2)
        out["constant_control_mae_bpm"] = round(mean(const_errs), 3)
    else:
        out["constant_control_bpm"] = None
        out["constant_control_mae_bpm"] = None

    rng = random.Random(shuffle_seed)
    shuffled_refs = list(valid_refs)
    if len(shuffled_refs) > 1:
        # Guarantee derangement-like shuffle
        rng.shuffle(shuffled_refs)
        if shuffled_refs == valid_refs:
            shuffled_refs = shuffled_refs[1:] + shuffled_refs[:1]

    for method in ("vertical_profile_fft", "compensated_onset_hybrid"):
        accepted = 0
        errs: List[float] = []
        signed: List[float] = []
        shuf_errs: List[float] = []
        reasons: Dict[str, int] = {}
        valid_idx = 0
        for r in rows:
            res = r[method]
            pred = res["bpm"]
            y = r["reference_bpm"]
            if pred is None:
                for reason in res["reasons"]:
                    reasons[reason] = reasons.get(reason, 0) + 1
            else:
                accepted += 1
                if y is not None:
                    errs.append(abs(pred - y))
                    signed.append(pred - y)
                    if shuffled_refs:
                        shuf_errs.append(abs(pred - shuffled_refs[valid_idx]))
            if y is not None:
                valid_idx += 1

        mae = round(mean(errs), 3) if errs else None
        rmse = round(math.sqrt(mean([e * e for e in errs])), 3) if errs else None
        bias = round(mean(signed), 3) if signed else None
        over_2 = round(sum(1 for e in errs if e > 2.0) / len(errs), 3) if errs else None
        shuf_mae = round(mean(shuf_errs), 3) if shuf_errs else None
        out["methods"][method] = {
            "accepted": accepted,
            "coverage": round(accepted / n, 3) if n else 0.0,
            "mae_bpm": mae,
            "rmse_bpm": rmse,
            "signed_bias_bpm": bias,
            "fraction_over_2_bpm": over_2,
            "shuffled_reference_mae_bpm": shuf_mae,
            "abstention_reasons": reasons,
        }

    return out


def run_benchmark(seed: int = 20261229, trials_per_condition: int = 12) -> Dict[str, object]:
    """Run all 8 synthetic stress conditions deterministically."""
    conditions = [
        "quiet_rest",
        "quiet_20s_window",
        "speech_20s_window",
        "speech_clean",
        "speech_rigid_sway",
        "speech_gestures_mild",
        "speech_heavy_motion",
        "speech_quantized_codec",
        "null_rejection",
    ]

    all_rows: Dict[str, List[Dict[str, object]]] = {}
    for c_idx, cond in enumerate(conditions):
        count = 8 if cond == "null_rejection" else trials_per_condition
        rows = [
            _simulate_condition_trial(cond, t, seed=seed + c_idx * 1000 + t * 17)
            for t in range(count)
        ]
        all_rows[cond] = rows

    # Use median of speech_clean references as the realistic constant-predictor control
    speech_refs = [r["reference_bpm"] for r in all_rows["speech_clean"] if r["reference_bpm"] is not None]
    quiet_refs = [r["reference_bpm"] for r in all_rows["quiet_rest"] if r["reference_bpm"] is not None]

    summary: Dict[str, object] = {
        "schema": "mirrxor-respiration-synthetic/1",
        "seed": seed,
        "fps": 15.0,
        "synthetic_only": True,
        "conditions": {},
    }
    for c_idx, cond in enumerate(conditions):
        const_ref = median(quiet_refs) if cond.startswith("quiet") else median(speech_refs)
        summary["conditions"][cond] = _summarize_condition(
            all_rows[cond], constant_bpm=const_ref, shuffle_seed=seed + 90000 + c_idx
        )
    return summary


def main() -> None:
    report = run_benchmark()
    out_path = Path(__file__).resolve().parent / "synthetic_results.json"
    out_path.write_text(json.dumps(report, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    print("Synthetic Respiration Benchmark Summary (breaths/min)")
    print("-" * 92)
    header = f"{'Condition':<24} {'Const MAE':>9} | {'FFT Cov':>7} {'FFT MAE':>8} | {'Hyb Cov':>7} {'Hyb MAE':>8} {'Shuf MAE':>9}"
    print(header)
    print("-" * 92)
    for cond, data in report["conditions"].items():
        c_mae = f"{data['constant_control_mae_bpm']:.2f}" if data["constant_control_mae_bpm"] is not None else "n/a"
        fft = data["methods"]["vertical_profile_fft"]
        hyb = data["methods"]["compensated_onset_hybrid"]
        f_mae = f"{fft['mae_bpm']:.2f}" if fft["mae_bpm"] is not None else "abstain"
        h_mae = f"{hyb['mae_bpm']:.2f}" if hyb["mae_bpm"] is not None else "abstain"
        s_mae = f"{hyb['shuffled_reference_mae_bpm']:.2f}" if hyb["shuffled_reference_mae_bpm"] is not None else "n/a"
        print(
            f"{cond:<24} {c_mae:>9} | {fft['coverage']:>6.0%}  {f_mae:>8} | "
            f"{hyb['coverage']:>6.0%}  {h_mae:>8} {s_mae:>9}"
        )


if __name__ == "__main__":
    main()
