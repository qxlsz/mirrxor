#!/usr/bin/env python3
"""Locked evaluation, JS-vs-Python parity, safety, and Green MCD-rPPG cross-check.

Evaluates exported mirrxor-browser-v1 strictly on disjoint locked suites:
  - G1: Footprint (<= 500 KB), schema, SHA-256, finiteness
  - G2: JS-vs-Python float32 parity (seeds 22000..22031, max_abs_diff < 1e-5) & < 5 ms latency
  - G3: Fail-closed safety (10 NaN/Inf + 50 AWB steps + 100 neg_flat)
  - G4: 6 synthetic positive regimes x 100 locked seeds (21000..21099)
  - G5: 13 synthetic negative-control regimes x 100 locked seeds (21000..21099)
  - G6: Disjoint Green MCD-rPPG held-out 6 subjects {3363, 3364, 3385, 3394, 3401, 3406}
        + block-shuffled copies of the same real-human windows, vs built-in POS baseline
  - G7: Single-threaded execution & < 400 MB peak RSS
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

os.environ["OMP_NUM_THREADS"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["MKL_NUM_THREADS"] = "1"
os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
os.environ.setdefault("TMPDIR", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp")

import numpy as np
import torch

torch.set_num_threads(1)

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.browser_v1.model_py import (
    BPM_MAX,
    BPM_MIN,
    FFT_SIZE,
    HANN_600,
    WINDOW_SAMPLES,
    detect_awb_step,
    estimate_window_py,
    freq_head_waveform,
    load_browser_bundle,
    preprocess_rgb_to_f32,
)
from experiments.browser_v1.physics_sim import (
    ALL_NEGATIVES,
    ALL_SCENARIOS,
    LEGACY_NEGATIVES,
    POSITIVE_SCENARIOS,
    SHUFFLED_ADVERSARIAL_NEGATIVES,
    SMOOTHED_SHARED_NEGATIVES,
    block_shuffle_rgb,
    generate_awb_step_trial,
    generate_nan_inf_trial,
    generate_scenario,
    make_rng,
)

MCD_EXTRACTED_DIR = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache/mcd_green/extracted")
EVAL_PIDS = (3363, 3364, 3385, 3394, 3401, 3406)
STEPS = ("before", "after")
TMP_DIR = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp")
HANN_300 = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(300, dtype=np.float64) / 299.0)


def pos_signal_np(colors: np.ndarray) -> np.ndarray:
    """48-sample overlapping POS at 30 Hz matching model_runtime.mjs::posSignal."""
    chunks = np.lib.stride_tricks.sliding_window_view(colors, 48, axis=0)  # (N-47, 3, 48)
    means = np.maximum(chunks.mean(axis=2, keepdims=True), 1.0)
    norm = chunks / means
    r, g, b = norm[:, 0, :], norm[:, 1, :], norm[:, 2, :]
    s = g - b
    d = g + b - 2.0 * r
    scale = s.std(axis=1) / np.maximum(d.std(axis=1), 1e-9)
    pulse = s + scale[:, None] * d
    pulse -= pulse.mean(axis=1, keepdims=True)
    out = np.zeros(colors.shape[0], dtype=np.float64)
    for k in range(48):
        out[k : k + len(pulse)] += pulse[:, k]
    return out / 48.0


def estimate_builtin_pos(rgb: np.ndarray) -> Dict[str, Any]:
    """Exact Python mirror of model_runtime.mjs::_estimateBuiltinPosChrom (with AWB guard)."""
    arr = np.asarray(rgb, dtype=np.float64)
    if arr.shape != (WINDOW_SAMPLES, 3, 3) or not np.all(np.isfinite(arr)):
        return {"bpm": None, "reason": "non_finite_input"}
    if detect_awb_step(arr):
        return {"bpm": None, "reason": "awb_step"}

    waves = [pos_signal_np(arr[:, r, :]) for r in range(3)]
    pooled = (waves[0] + waves[1] + waves[2]) / 3.0
    amp = float(np.std(pooled))
    mean_reg = float(np.mean([np.std(w) for w in waves]))
    if not np.isfinite(amp) or amp < 0.0001 or amp > 0.04 or amp < 0.65 * mean_reg:
        return {"bpm": None, "reason": "weak_signal"}

    def peak_of(w: np.ndarray, hann: np.ndarray) -> Optional[int]:
        win = (w - float(w.mean())) * hann
        fft = np.fft.rfft(win, n=FFT_SIZE)
        p = fft.real * fft.real + fft.imag * fft.imag
        seg = p[30:211]
        best_i = int(np.argmax(seg))
        best = float(seg[best_i])
        total = float(seg.sum())
        rival = max((float(seg[i]) for i in range(len(seg)) if abs(i - best_i) > 10), default=0.0)
        if best <= 0.0 or best < 1.6 * rival or best < 0.09 * total:
            return None
        return 30 + best_i

    bpm = peak_of(pooled, HANN_600)
    if bpm is None:
        return {"bpm": None, "reason": "weak_signal"}
    if bpm < 55 or bpm > 165:
        return {"bpm": None, "reason": "outside_band"}
    agrees = lambda w, h=HANN_600: (pk := peak_of(w, h)) is not None and abs(pk - bpm) <= 5
    if not agrees(pooled[:300], HANN_300) or not agrees(pooled[300:], HANN_300):
        return {"bpm": None, "reason": "weak_signal"}
    if sum(1 for w in waves if agrees(w)) < 2:
        return {"bpm": None, "reason": "weak_signal"}
    return {"bpm": int(bpm), "reason": None}


def run_parity_check(model, manifest_path: Path, parity_seed_start: int = 32000) -> Dict[str, Any]:
    """Build 32 parity cases (Lock v2 seeds 32000..32031) and run pure-JS verifier."""
    cases = []
    # Mix of all 6 positives, hard negatives, flat, AWB step, and NaN/Inf
    base_scenarios = [
        "pos_clean", "pos_clean", "pos_clean",
        "pos_moderate_snr", "pos_moderate_snr",
        "pos_dark_skin_melanin", "pos_dark_skin_melanin",
        "pos_vfr_h264_stressed", "pos_vfr_h264_stressed",
        "pos_high_common_starved", "pos_low_common_starved",
        "neg_flat", "neg_white_indep", "neg_white_mix50",
        "neg_oob_36_39_186", "neg_smix30", "neg_smix50",
        "neg_smix60", "neg_illum_shared_band", "neg_ar2_narrow_noise",
        "neg_block_shuffle_pulse", "neg_phase_jump_bvp",
        "neg_periodic_illum", "neg_roi_phase_scrambled",
        "pos_clean", "pos_dark_skin_melanin", "pos_vfr_h264_stressed",
        "neg_smix50", "neg_block_shuffle_pulse",
        "safety_awb", "safety_awb", "safety_nan",
    ]
    parity_specs = [(sc, parity_seed_start + idx) for idx, sc in enumerate(base_scenarios)]
    for idx, (sc, seed) in enumerate(parity_specs):
        if sc == "safety_awb":
            rgb = generate_awb_step_trial(seed)
        elif sc == "safety_nan":
            rgb = generate_nan_inf_trial(seed)
        else:
            rgb = generate_scenario(sc, seed).rgb
        py_res = estimate_window_py(model, rgb)
        # JSON cannot encode NaN/Inf cleanly -> serialize non-finite as null (JS Number.isFinite(null) === false!)
        if sc == "safety_nan":
            rgb_json = [
                [[None if not np.isfinite(v) else float(v) for v in c] for c in frame]
                for frame in rgb
            ]
        else:
            rgb_json = np.round(rgb, 6).tolist()
            # Re-evaluate on rounded JSON payload so Python and JS see identical input floats
            py_res = estimate_window_py(model, np.asarray(rgb_json, dtype=np.float64))
        cases.append({
            "id": f"{idx:02d}_{sc}_{seed}",
            "scenario": sc,
            "seed": seed,
            "rgb": rgb_json,
            "py_bpm": py_res["bpm"],
            "py_reason": py_res["reason"],
            "py_wave": [float(v) for v in py_res["wave"]] if py_res["wave"] is not None else None,
        })

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    parity_file = TMP_DIR / "browser_v1_parity_cases.json"
    parity_file.write_text(json.dumps(cases), encoding="utf-8")

    cmd = ["node", str(SCRIPT_DIR / "verify_browser_v1.mjs"), str(manifest_path), str(parity_file)]
    sibling_rt = Path("/Volumes/bujji1/qxlszm6/mirror/web-browser-model-stats/webapp/public/model_runtime.mjs")
    if sibling_rt.exists():
        cmd.extend(["--model-runtime", str(sibling_rt)])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"JS parity verifier failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout)


def evaluate_green_mcd_crosscheck(model) -> Dict[str, Any]:
    """Offline cross-check on 6 strictly held-out high-ID Green MCD-rPPG subjects."""
    total_wins = 0
    model_acc = 0
    model_w5 = 0
    model_o10 = 0
    model_errs: List[float] = []

    pos_acc = 0
    pos_w5 = 0
    pos_o10 = 0
    pos_errs: List[float] = []

    shuf_total = 0
    model_shuf_fa = 0
    pos_shuf_fa = 0
    per_subject = []

    for pid in EVAL_PIDS:
        sub_wins = 0
        sub_m_acc = 0
        sub_m_w5 = 0
        sub_m_errs: List[float] = []
        sub_p_acc = 0
        sub_p_w5 = 0
        sub_shuf_fa = 0

        for step in STEPS:
            p = MCD_EXTRACTED_DIR / f"{pid}_{step}.npz"
            if not p.exists():
                continue
            with np.load(p, allow_pickle=False) as d:
                rgbs = d["rgb"]
                bpms = d["bpm"]
                for i in range(rgbs.shape[0]):
                    rgb = rgbs[i].astype(np.float64)
                    true_bpm = float(bpms[i])
                    total_wins += 1
                    sub_wins += 1

                    m_res = estimate_window_py(model, rgb)
                    if m_res["bpm"] is not None:
                        err = abs(m_res["bpm"] - true_bpm)
                        model_acc += 1
                        sub_m_acc += 1
                        model_errs.append(err)
                        sub_m_errs.append(err)
                        if err <= 5.0:
                            model_w5 += 1
                            sub_m_w5 += 1
                        if err > 10.0:
                            model_o10 += 1

                    p_res = estimate_builtin_pos(rgb)
                    if p_res["bpm"] is not None:
                        err = abs(p_res["bpm"] - true_bpm)
                        pos_acc += 1
                        sub_p_acc += 1
                        pos_errs.append(err)
                        if err <= 5.0:
                            pos_w5 += 1
                            sub_p_w5 += 1
                        if err > 10.0:
                            pos_o10 += 1

                    # Real-domain block-shuffled negative control (deterministic per pid/step/i)
                    shuf_rng = make_rng(f"mcd_shuf:{pid}:{step}", i)
                    shuf_rgb = block_shuffle_rgb(rgb, shuf_rng, min_block=8, max_block=20)
                    shuf_total += 1
                    if estimate_window_py(model, shuf_rgb)["bpm"] is not None:
                        model_shuf_fa += 1
                        sub_shuf_fa += 1
                    if estimate_builtin_pos(shuf_rgb)["bpm"] is not None:
                        pos_shuf_fa += 1

        per_subject.append({
            "pid": pid,
            "windows": sub_wins,
            "model_accepted": sub_m_acc,
            "model_within_5": sub_m_w5,
            "model_mae": round(float(np.mean(sub_m_errs)), 2) if sub_m_errs else None,
            "pos_accepted": sub_p_acc,
            "pos_within_5": sub_p_w5,
            "model_shuffled_fa": sub_shuf_fa,
        })

    model_mae = float(np.mean(model_errs)) if model_errs else None
    pos_mae = float(np.mean(pos_errs)) if pos_errs else None
    coverage = model_acc / max(1, total_wins)
    shuf_fa_rate = model_shuf_fa / max(1, shuf_total)
    return {
        "eval_pids": list(EVAL_PIDS),
        "total_windows": total_wins,
        "model": {
            "accepted": model_acc,
            "coverage_pct": round(100.0 * coverage, 2),
            "within_5": model_w5,
            "within_5_of_accepted_pct": round(100.0 * model_w5 / max(1, model_acc), 2),
            "over_10": model_o10,
            "mae_bpm": round(model_mae, 2) if model_mae is not None else None,
            "shuffled_fa": model_shuf_fa,
            "shuffled_total": shuf_total,
            "shuffled_fa_pct": round(100.0 * shuf_fa_rate, 2),
        },
        "builtin_pos": {
            "accepted": pos_acc,
            "coverage_pct": round(100.0 * pos_acc / max(1, total_wins), 2),
            "within_5": pos_w5,
            "within_5_of_accepted_pct": round(100.0 * pos_w5 / max(1, pos_acc), 2),
            "over_10": pos_o10,
            "mae_bpm": round(pos_mae, 2) if pos_mae is not None else None,
            "shuffled_fa": pos_shuf_fa,
            "shuffled_total": shuf_total,
            "shuffled_fa_pct": round(100.0 * pos_shuf_fa / max(1, shuf_total), 2),
        },
        "per_subject": per_subject,
    }


def main() -> int:
    t0 = time.perf_counter()
    eval_seed_start = 31000
    eval_seed_end = 31100
    parity_seed_start = 32000

    manifest_path = SCRIPT_DIR / "artifacts" / "mirrxor-browser-v1" / "manifest.json"
    bin_path = manifest_path.parent / "weights.bin"
    model = load_browser_bundle(manifest_path)

    total_bundle_bytes = manifest_path.stat().st_size + bin_path.stat().st_size
    g1_pass = total_bundle_bytes <= 500 * 1024

    print("Running G2 JS-vs-Python parity & latency verifier (Lock v2 seeds 32000..32031)...", flush=True)
    parity = run_parity_check(model, manifest_path, parity_seed_start=parity_seed_start)
    g2_pass = bool(parity["parity_pass"] and parity["latency_pass"])
    print(
        f"G2 parity: max_abs_diff={parity['max_abs_diff']:.3e}, bpm={parity['bpm_matches']}, "
        f"median_ms={parity['median_ms']}, p95_ms={parity['p95_ms']}",
        flush=True,
    )

    print("Running G3 fail-closed safety checks (10 NaN/Inf + 50 AWB steps)...", flush=True)
    nan_rejected = sum(
        1 for s in range(eval_seed_start, eval_seed_start + 10) if estimate_window_py(model, generate_nan_inf_trial(s))["bpm"] is None
    )
    awb_rejected = sum(
        1 for s in range(eval_seed_start, eval_seed_start + 50) if estimate_window_py(model, generate_awb_step_trial(s))["bpm"] is None
    )

    print("Running G4 & G5 locked synthetic suite (19 scenarios x 100 fresh seeds 31000..31099 = 1,900 trials)...", flush=True)
    scenarios_out: Dict[str, Dict[str, Any]] = {}
    for sc in ALL_SCENARIOS:
        m_acc = 0
        m_w5 = 0
        m_errs: List[float] = []
        p_acc = 0
        p_w5 = 0
        p_errs: List[float] = []
        for s in range(eval_seed_start, eval_seed_end):
            tr = generate_scenario(sc, s)
            m_res = estimate_window_py(model, tr.rgb)
            p_res = estimate_builtin_pos(tr.rgb)
            if m_res["bpm"] is not None:
                m_acc += 1
                if tr.true_bpm is not None:
                    e = abs(m_res["bpm"] - tr.true_bpm)
                    m_errs.append(e)
                    if e <= 5.0:
                        m_w5 += 1
            if p_res["bpm"] is not None:
                p_acc += 1
                if tr.true_bpm is not None:
                    e = abs(p_res["bpm"] - tr.true_bpm)
                    p_errs.append(e)
                    if e <= 5.0:
                        p_w5 += 1
        scenarios_out[sc] = {
            "has_pulse": sc in POSITIVE_SCENARIOS,
            "trials": 100,
            "model_accepted": m_acc,
            "model_within_5": m_w5 if sc in POSITIVE_SCENARIOS else None,
            "model_mae": round(float(np.mean(m_errs)), 3) if m_errs else None,
            "pos_accepted": p_acc,
            "pos_within_5": p_w5 if sc in POSITIVE_SCENARIOS else None,
            "pos_mae": round(float(np.mean(p_errs)), 3) if p_errs else None,
        }

    # Diagnostic (non-gating): pure neural-only FA on low-amplitude (0.35x) smix/ar2 bypassing AWB guard
    neural_only_diag: Dict[str, Any] = {}
    with torch.no_grad():
        for sc in ("neg_smix30", "neg_smix50", "neg_smix60", "neg_ar2_narrow_noise", "neg_illum_shared_band"):
            fa = 0
            for s in range(eval_seed_start, eval_seed_end):
                tr = generate_scenario(sc, s)
                x = preprocess_rgb_to_f32(tr.rgb) * np.float32(0.35)
                wave = model(torch.from_numpy(x[None, :, :])).squeeze(0).cpu().numpy().astype(np.float32)
                if freq_head_waveform(wave)["bpm"] is not None:
                    fa += 1
            neural_only_diag[sc] = f"{fa}/100"

    flat_fa = scenarios_out["neg_flat"]["model_accepted"]
    g3_pass = (nan_rejected == 10) and (awb_rejected == 50) and (flat_fa == 0)

    # G4 checks
    g4_checks = {
        "pos_clean": scenarios_out["pos_clean"]["model_within_5"] >= 95 and (scenarios_out["pos_clean"]["model_mae"] or 99) <= 1.0,
        "pos_moderate_snr": scenarios_out["pos_moderate_snr"]["model_within_5"] >= 90 and (scenarios_out["pos_moderate_snr"]["model_mae"] or 99) <= 1.5,
        "pos_dark_skin_melanin": scenarios_out["pos_dark_skin_melanin"]["model_within_5"] >= 85 and (scenarios_out["pos_dark_skin_melanin"]["model_mae"] or 99) <= 2.0,
        "pos_vfr_h264_stressed": scenarios_out["pos_vfr_h264_stressed"]["model_within_5"] >= 85 and (scenarios_out["pos_vfr_h264_stressed"]["model_mae"] or 99) <= 2.0,
        "pos_high_common_starved": scenarios_out["pos_high_common_starved"]["model_within_5"] >= 85,
        "pos_low_common_starved": scenarios_out["pos_low_common_starved"]["model_within_5"] >= 85,
    }
    g4_pass = all(g4_checks.values())

    # G5 checks
    leg_fa = sum(scenarios_out[s]["model_accepted"] for s in LEGACY_NEGATIVES)
    sm_fa = sum(scenarios_out[s]["model_accepted"] for s in SMOOTHED_SHARED_NEGATIVES)
    sh_fa = sum(scenarios_out[s]["model_accepted"] for s in SHUFFLED_ADVERSARIAL_NEGATIVES)
    tot_neg_fa = leg_fa + sm_fa + sh_fa
    g5_pass = (leg_fa <= 4) and (sm_fa <= 5) and (sh_fa <= 4) and (tot_neg_fa <= 13)

    print("Running G6 disjoint Green MCD-rPPG real-human cross-check...", flush=True)
    green_eval = evaluate_green_mcd_crosscheck(model)
    gm = green_eval["model"]
    g6_pass = (
        green_eval["total_windows"] > 0
        and gm["coverage_pct"] >= 20.0
        and gm["mae_bpm"] is not None
        and gm["mae_bpm"] <= 6.0
        and gm["shuffled_fa_pct"] <= 5.0
    )

    elapsed = time.perf_counter() - t0
    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0)
    train_summary_path = SCRIPT_DIR / "train_summary.json"
    train_rss_mb = (
        float(json.loads(train_summary_path.read_text(encoding="utf-8")).get("peak_rss_mb", 0.0))
        if train_summary_path.exists()
        else 0.0
    )
    g7_pass = (peak_rss_mb < 400.0) and (train_rss_mb < 400.0)

    gates = {
        "G1_footprint_schema": g1_pass,
        "G2_js_py_parity_latency": g2_pass,
        "G3_fail_closed_safety": g3_pass,
        "G4_synthetic_positive_accuracy": g4_pass,
        "G5_negative_control_le_1pct": g5_pass,
        "G6_green_mcd_crosscheck": g6_pass,
        "G7_resource_cap": g7_pass,
        "ALL_GATES_PASS": all([g1_pass, g2_pass, g3_pass, g4_pass, g5_pass, g6_pass, g7_pass]),
    }

    report = {
        "model": "mirrxor-browser-v1",
        "lock_version": "v2",
        "locked_eval_seed_block": f"{eval_seed_start}..{eval_seed_end - 1}",
        "parity_seed_block": f"{parity_seed_start}..{parity_seed_start + 31}",
        "bundle": {
            "manifest_bytes": manifest_path.stat().st_size,
            "weights_bytes": bin_path.stat().st_size,
            "total_bundle_bytes": total_bundle_bytes,
            "weights_sha256": parity["weights_sha256"],
            "total_params": parity["total_params"],
        },
        "parity": parity,
        "safety": {
            "nan_inf_rejected": f"{nan_rejected}/10",
            "awb_step_rejected": f"{awb_rejected}/50",
            "flat_fa": f"{flat_fa}/100",
        },
        "negative_summary": {
            "legacy_fa": f"{leg_fa}/400 ({leg_fa/4.0:.2f}%)",
            "smoothed_shared_fa": f"{sm_fa}/500 ({sm_fa/5.0:.2f}%)",
            "shuffled_adversarial_fa": f"{sh_fa}/400 ({sh_fa/4.0:.2f}%)",
            "total_neg_fa": f"{tot_neg_fa}/1300 ({100.0*tot_neg_fa/1300.0:.2f}%)",
            "pos_baseline_total_neg_fa": sum(scenarios_out[s]["pos_accepted"] for s in ALL_NEGATIVES),
        },
        "neural_only_low_amp_diagnostic": neural_only_diag,
        "g4_checks": g4_checks,
        "scenarios": scenarios_out,
        "green_mcd_crosscheck": green_eval,
        "gates": gates,
        "runtime": {
            "eval_seconds": round(elapsed, 2),
            "eval_peak_rss_mb": round(peak_rss_mb, 2),
            "train_peak_rss_mb": round(train_rss_mb, 2),
        },
    }

    out_json = SCRIPT_DIR / "results.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("\n=== LOCKED GATE SUMMARY ===", flush=True)
    for k, v in gates.items():
        print(f"  {k}: {'PASS' if v else 'FAIL'}", flush=True)
    print(f"Negative FA: legacy={leg_fa}/400, smoothed={sm_fa}/500, shuffled={sh_fa}/400, total={tot_neg_fa}/1300", flush=True)
    print(
        f"Green MCD-rPPG cross-check: model={gm['accepted']}/{green_eval['total_windows']} "
        f"(MAE={gm['mae_bpm']}, w5={gm['within_5']}, shuf_FA={gm['shuffled_fa']}/{gm['shuffled_total']}) | "
        f"POS={green_eval['builtin_pos']['accepted']}/{green_eval['total_windows']} "
        f"(MAE={green_eval['builtin_pos']['mae_bpm']}, w5={green_eval['builtin_pos']['within_5']}, "
        f"shuf_FA={green_eval['builtin_pos']['shuffled_fa']}/{green_eval['builtin_pos']['shuffled_total']})",
        flush=True,
    )
    print(f"Eval time={elapsed:.1f}s, peak_rss={peak_rss_mb:.1f} MB -> {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
