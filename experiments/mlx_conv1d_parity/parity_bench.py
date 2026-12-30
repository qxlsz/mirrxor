#!/usr/bin/env python3
"""Offline Apple Silicon MLX float32 temporal_conv1d parity, guardrail, and soak benchmark.

Executes the preregistered Phase 1 protocol (G1-G4):
  - G1: 3-way numerical parity across 120 synthetic windows (MLX float32 vs. pure-Python
        float32 vs. Node ESM webapp/public/model_runtime.mjs), plus optional secondary
        verification on the clean-room 2db8a77 mirrxor-browser-v1 artifact when present.
  - G2: 30 adversarial fail-closed input, corrupted-weight, and dtype-lock cases with
        pre/post canary zero-poisoned-state verification.
  - G3: 1,800-window sequential soak test measuring #1 vs #1800 numerical drift,
        live RSS growth, and median/p95/p99 latency on Apple Silicon.
  - G4: Zero-dependency pure-Python fallback verification (with mlx unavailable).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    import numpy as np  # type: ignore

    NUMPY_AVAILABLE = True
except ImportError:
    np = None  # type: ignore
    NUMPY_AVAILABLE = False

THIS_DIR = Path(__file__).resolve().parent
REPO_ROOT = THIS_DIR.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from experiments.mlx_conv1d_parity.mlx_conv1d import (  # noqa: E402
    EXPECTED_TENSOR_SHAPES,
    EXPECTED_TOTAL_PARAMS,
    EXPECTED_WEIGHTS_BYTES,
    MLX_AVAILABLE,
    MLX_VERSION,
    WINDOW_SAMPLES,
    MLXTemporalConv1DRunner,
    PurePythonConv1DRunner,
    WeightBundle,
    build_synthetic_weight_bundle,
    create_runner,
    get_runtime_metadata,
    load_weight_bundle,
    parse_weight_bundle,
    serialize_weight_bundle,
)

FS = 30.0
TWO_PI = 2.0 * math.pi
CLEANROOM_V1_SHA256 = "1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c"
DEFAULT_REAL_MANIFEST = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/artifacts/mirrxor-browser-v1/manifest.json")


def _seeded_stream(tag: str, seed: int, count: int) -> List[float]:
    """Deterministic SHA-256 uniform(0, 1) float stream (stdlib-only, zero RNG drift)."""
    out: List[float] = []
    block = 0
    while len(out) < count:
        digest = hashlib.sha256(f"mirrxor_mlx_parity_v1:{tag}:{seed}:{block}".encode("ascii")).digest()
        block += 1
        for off in range(0, 32, 4):
            if len(out) >= count:
                break
            u = (int.from_bytes(digest[off : off + 4], "little") + 0.5) / 4294967296.0
            out.append(u)
    return out


def _seeded_normals(tag: str, seed: int, count: int) -> List[float]:
    us = _seeded_stream(tag, seed, count + (count & 1))
    out: List[float] = []
    for i in range(0, count, 2):
        u1 = max(1e-7, us[i])
        u2 = us[i + 1]
        r = math.sqrt(-2.0 * math.log(u1))
        a = TWO_PI * u2
        out.append(r * math.cos(a))
        if len(out) < count:
            out.append(r * math.sin(a))
    return out


def _clamp_rgb(v: float) -> float:
    return 1.0 if v < 1.0 else (254.0 if v > 254.0 else v)


def generate_parity_corpus() -> List[Dict[str, Any]]:
    """Generate 120 deterministic SHA-256-seeded synthetic (600, 3, 3) RGB windows.

    Breakdown:
      - 40 pulse windows (60..150 BPM, varied skin DC, SNR, harmonics, respiration)
      - 25 noise windows (8 flat non-zero, 9 white Gaussian, 8 narrowband AR2 / scrambled)
      - 25 flicker windows (9 low OOB 30-39 BPM, 8 high OOB 185-235 BPM, 8 common-mode white flicker)
      - 15 ramp windows (linear & quadratic illumination drift)
      - 15 awb_step windows (color temperature / exposure step transients)
    """
    cases: List[Dict[str, Any]] = []

    # 1. 40 pulse windows
    for idx in range(40):
        u = _seeded_stream("pulse_cfg", idx, 10)
        bpm = 60.0 + (idx * 2.25)  # 60.0 .. 147.75 BPM
        freq = bpm / 60.0
        phase0 = u[0] * TWO_PI
        # Varied skin tone DC (dark Fitzpatrick V-VI through light I-II)
        base_r = 55.0 + u[1] * 140.0
        base_g = base_r * (0.72 + 0.14 * u[2])
        base_b = base_r * (0.56 + 0.14 * u[3])
        bvp_amp = 0.008 + 0.012 * u[4]  # relative green modulation
        harm_amp = 0.18 * u[5]
        noise_std = 0.0008 + 0.0022 * u[6]
        resp_freq = 0.22 + 0.12 * u[7]
        resp_amp = 0.004 * u[8]
        norms = _seeded_normals("pulse_noise", idx, WINDOW_SAMPLES * 9)
        rgb: List[List[List[float]]] = []
        n_ptr = 0
        for t in range(WINDOW_SAMPLES):
            sec = t / FS
            bvp = math.sin(TWO_PI * freq * sec + phase0) + harm_amp * math.sin(2.0 * TWO_PI * freq * sec + 2.0 * phase0 + 0.4)
            resp = resp_amp * math.sin(TWO_PI * resp_freq * sec + u[9] * TWO_PI)
            frame: List[List[float]] = []
            for r in range(3):
                roi_gain = 1.0 + 0.05 * (r - 1)
                roi_bvp = bvp * (1.0 + 0.08 * (r - 1))
                # Beer-Lambert BVP weights: strongest in green, weakest in red
                rv = base_r * roi_gain * (1.0 + resp - 0.28 * bvp_amp * roi_bvp + noise_std * norms[n_ptr])
                gv = base_g * roi_gain * (1.0 + resp - 0.92 * bvp_amp * roi_bvp + noise_std * norms[n_ptr + 1])
                bv = base_b * roi_gain * (1.0 + resp - 0.48 * bvp_amp * roi_bvp + noise_std * norms[n_ptr + 2])
                n_ptr += 3
                frame.append([_clamp_rgb(rv), _clamp_rgb(gv), _clamp_rgb(bv)])
            rgb.append(frame)
        cases.append({"id": f"pulse_{idx:02d}", "category": "pulse", "target_bpm": round(bpm, 2), "rgb": rgb})

    # 2. 25 noise windows (8 flat non-zero, 9 white Gaussian, 8 AR2/uncorrelated)
    for idx in range(25):
        u = _seeded_stream("noise_cfg", idx, 6)
        base_r = 40.0 + u[0] * 170.0
        base_g = base_r * (0.75 + 0.1 * u[1])
        base_b = base_r * (0.60 + 0.1 * u[2])
        rgb = []
        if idx < 8:
            # Flat non-zero constant RGB
            frame = [
                [_clamp_rgb(base_r * (1.0 + 0.03 * (r - 1))), _clamp_rgb(base_g * (1.0 + 0.03 * (r - 1))), _clamp_rgb(base_b * (1.0 + 0.03 * (r - 1)))]
                for r in range(3)
            ]
            rgb = [[list(roi) for roi in frame] for _ in range(WINDOW_SAMPLES)]
            sub = "noise_flat"
        elif idx < 17:
            # Independent white Gaussian noise
            norms = _seeded_normals("noise_white", idx, WINDOW_SAMPLES * 9)
            n_ptr = 0
            sigma = 0.004 + 0.008 * u[3]
            for _ in range(WINDOW_SAMPLES):
                frame = []
                for r in range(3):
                    frame.append([
                        _clamp_rgb(base_r * (1.0 + sigma * norms[n_ptr])),
                        _clamp_rgb(base_g * (1.0 + sigma * norms[n_ptr + 1])),
                        _clamp_rgb(base_b * (1.0 + sigma * norms[n_ptr + 2])),
                    ])
                    n_ptr += 3
                rgb.append(frame)
            sub = "noise_white"
        else:
            # Broadband AR(1)/AR(2) independent colored noise per ROI/channel
            norms = _seeded_normals("noise_ar2", idx, WINDOW_SAMPLES * 9)
            prev1 = [0.0] * 9
            prev2 = [0.0] * 9
            n_ptr = 0
            for _ in range(WINDOW_SAMPLES):
                frame = []
                for r in range(3):
                    vals = []
                    bases = (base_r, base_g, base_b)
                    for c in range(3):
                        ch = r * 3 + c
                        cur = 0.55 * prev1[ch] - 0.18 * prev2[ch] + 0.004 * norms[n_ptr]
                        prev2[ch] = prev1[ch]
                        prev1[ch] = cur
                        n_ptr += 1
                        vals.append(_clamp_rgb(bases[c] * (1.0 + cur)))
                    frame.append(vals)
                rgb.append(frame)
            sub = "noise_ar2"
        cases.append({"id": f"{sub}_{idx:02d}", "category": "noise", "target_bpm": None, "rgb": rgb})

    # 3. 25 flicker windows (9 low OOB, 8 high OOB, 8 common-mode white flicker)
    for idx in range(25):
        u = _seeded_stream("flicker_cfg", idx, 6)
        base_r = 75.0 + u[0] * 110.0
        base_g = base_r * 0.82
        base_b = base_r * 0.68
        phase0 = u[1] * TWO_PI
        norms = _seeded_normals("flicker_noise", idx, WINDOW_SAMPLES * 9)
        n_ptr = 0
        rgb = []
        if idx < 9:
            bpm_f = 30.0 + idx * 1.0  # 30..38 BPM (below 42 BPM band)
            freq = bpm_f / 60.0
            sub = "flicker_oob_low"
            common_mode = False
        elif idx < 17:
            bpm_f = 186.0 + (idx - 9) * 6.0  # 186..228 BPM (above 180 BPM band)
            freq = bpm_f / 60.0
            sub = "flicker_oob_high"
            common_mode = False
        else:
            bpm_f = 70.0 + (idx - 17) * 10.0  # In-band common-mode white light flicker (R=G=B equal)
            freq = bpm_f / 60.0
            sub = "flicker_common_white"
            common_mode = True
        amp = 0.015 + 0.012 * u[2]
        for t in range(WINDOW_SAMPLES):
            sec = t / FS
            wave = math.sin(TWO_PI * freq * sec + phase0)
            frame = []
            for r in range(3):
                if common_mode:
                    # Pure multiplicative brightness flicker identical across R, G, B
                    gain = 1.0 + amp * wave
                    frame.append([
                        _clamp_rgb(base_r * gain + 0.2 * norms[n_ptr]),
                        _clamp_rgb(base_g * gain + 0.2 * norms[n_ptr + 1]),
                        _clamp_rgb(base_b * gain + 0.2 * norms[n_ptr + 2]),
                    ])
                else:
                    frame.append([
                        _clamp_rgb(base_r * (1.0 - 0.3 * amp * wave + 0.001 * norms[n_ptr])),
                        _clamp_rgb(base_g * (1.0 - 0.9 * amp * wave + 0.001 * norms[n_ptr + 1])),
                        _clamp_rgb(base_b * (1.0 - 0.5 * amp * wave + 0.001 * norms[n_ptr + 2])),
                    ])
                n_ptr += 3
            rgb.append(frame)
        cases.append({"id": f"{sub}_{idx:02d}", "category": "flicker", "target_bpm": None, "rgb": rgb})

    # 4. 15 smooth illumination ramp / drift windows (no AWB jump, no pulse)
    for idx in range(15):
        u = _seeded_stream("ramp_cfg", idx, 6)
        base_r = 70.0 + u[0] * 100.0
        base_g = base_r * 0.80
        base_b = base_r * 0.65
        slope = (0.14 + 0.14 * u[1]) * (1.0 if (idx % 2 == 0) else -1.0)
        quad = 0.06 * (u[2] - 0.5)
        norms = _seeded_normals("ramp_noise", idx, WINDOW_SAMPLES * 9)
        n_ptr = 0
        rgb = []
        for t in range(WINDOW_SAMPLES):
            tau = (t / (WINDOW_SAMPLES - 1)) - 0.5  # -0.5 .. +0.5
            drift = 1.0 + slope * tau + quad * (tau * tau)
            frame = []
            for r in range(3):
                frame.append([
                    _clamp_rgb(base_r * drift * (1.0 + 0.0015 * norms[n_ptr])),
                    _clamp_rgb(base_g * drift * (1.0 + 0.0015 * norms[n_ptr + 1])),
                    _clamp_rgb(base_b * drift * (1.0 + 0.0015 * norms[n_ptr + 2])),
                ])
                n_ptr += 3
            rgb.append(frame)
        cases.append({"id": f"ramp_{idx:02d}", "category": "ramp", "target_bpm": None, "rgb": rgb})

    # 5. 15 AWB step transient windows
    for idx in range(15):
        u = _seeded_stream("awb_cfg", idx, 6)
        base_r = 100.0 + u[0] * 60.0
        base_g = base_r * 0.82
        base_b = base_r * 0.66
        step_t = 90 + idx * 28  # spread across interior + near edges
        if idx >= 12:
            step_t = 4 if idx == 12 else (595 if idx == 13 else 5)  # edge-guard triggers
        r_mult = 1.12 if (idx % 2 == 0) else 0.88
        b_mult = 0.90 if (idx % 2 == 0) else 1.12
        norms = _seeded_normals("awb_noise", idx, WINDOW_SAMPLES * 9)
        n_ptr = 0
        rgb = []
        for t in range(WINDOW_SAMPLES):
            after = t >= step_t
            rm = r_mult if after else 1.0
            bm = b_mult if after else 1.0
            frame = []
            for r in range(3):
                frame.append([
                    _clamp_rgb(base_r * rm * (1.0 + 0.001 * norms[n_ptr])),
                    _clamp_rgb(base_g * (1.0 + 0.001 * norms[n_ptr + 1])),
                    _clamp_rgb(base_b * bm * (1.0 + 0.001 * norms[n_ptr + 2])),
                ])
                n_ptr += 3
            rgb.append(frame)
        cases.append({"id": f"awb_step_{idx:02d}", "category": "awb_step", "target_bpm": None, "rgb": rgb})

    assert len(cases) == 120
    return cases


def _max_abs_diff(a: Sequence[float], b: Sequence[float]) -> float:
    return max(abs(float(x) - float(y)) for x, y in zip(a, b))


def _run_node_bridge(
    manifest_path: Path,
    cases: List[Dict[str, Any]],
    tmp_dir: Path,
) -> Dict[str, Any]:
    cases_path = tmp_dir / "node_cases.json"
    out_path = tmp_dir / "node_out.json"
    cases_path.write_text(
        json.dumps([{"id": c["id"], "rgb": c["rgb"]} for c in cases]),
        encoding="utf-8",
    )
    bridge_path = THIS_DIR / "node_bridge.mjs"
    proc = subprocess.run(
        ["node", str(bridge_path), str(manifest_path), str(cases_path), str(out_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"node_bridge.mjs failed (rc={proc.returncode}): {proc.stderr or proc.stdout}")
    return json.loads(out_path.read_text(encoding="utf-8"))


def run_g1_parity(
    bundle: WeightBundle,
    manifest_path: Path,
    cases: List[Dict[str, Any]],
    tmp_dir: Path,
    *,
    label: str = "synthetic",
) -> Dict[str, Any]:
    """Run G1 3-way numerical parity: MLX float32 (GPU & CPU) vs pure-Python vs Node."""
    py_runner = PurePythonConv1DRunner(bundle)
    mlx_gpu = MLXTemporalConv1DRunner(bundle, device="gpu") if MLX_AVAILABLE else None
    mlx_cpu = MLXTemporalConv1DRunner(bundle, device="cpu") if MLX_AVAILABLE else None

    node_payload = _run_node_bridge(manifest_path, cases, tmp_dir)
    node_by_id = {r["id"]: r for r in node_payload["results"]}

    max_diff_gpu_py = 0.0
    max_diff_gpu_node = 0.0
    max_diff_py_node = 0.0
    max_diff_gpu_cpu = 0.0
    max_diff_raw_mx_conv1d_gpu_vs_node = 0.0
    wave_cases_compared = 0
    decision_matches = 0
    accepted_count = 0
    rejected_count = 0
    mismatches: List[Dict[str, Any]] = []
    by_category: Dict[str, Dict[str, Any]] = {}

    for c in cases:
        cid = c["id"]
        cat = c["category"]
        by_category.setdefault(
            cat,
            {"total": 0, "accepted": 0, "rejected": 0, "matched": 0, "max_abs_diff": 0.0},
        )
        by_category[cat]["total"] += 1

        rgb = c["rgb"]
        rgb_in = np.asarray(rgb, dtype=np.float64) if (NUMPY_AVAILABLE and np is not None) else rgb

        py_res = py_runner.estimate(rgb)
        node_res = node_by_id[cid]
        gpu_res = mlx_gpu.estimate(rgb_in) if mlx_gpu is not None else None
        cpu_res = mlx_cpu.estimate(rgb_in) if mlx_cpu is not None else None

        ref_res = gpu_res if gpu_res is not None else py_res
        if ref_res["accepted"]:
            accepted_count += 1
            by_category[cat]["accepted"] += 1
        else:
            rejected_count += 1
            by_category[cat]["rejected"] += 1

        # Compare decisions across all runtimes
        dec_py = (py_res["accepted"], py_res["bpm"], py_res["reason"])
        dec_node = (node_res["accepted"], node_res["bpm"], node_res["reason"])
        dec_gpu = (gpu_res["accepted"], gpu_res["bpm"], gpu_res["reason"]) if gpu_res is not None else dec_py
        dec_cpu = (cpu_res["accepted"], cpu_res["bpm"], cpu_res["reason"]) if cpu_res is not None else dec_py

        if dec_py == dec_node == dec_gpu == dec_cpu:
            decision_matches += 1
            by_category[cat]["matched"] += 1
        else:
            mismatches.append(
                {
                    "id": cid,
                    "py": dec_py,
                    "node": dec_node,
                    "mlx_gpu": dec_gpu,
                    "mlx_cpu": dec_cpu,
                }
            )

        if py_res["wave"] is not None and node_res["wave"] is not None:
            wave_cases_compared += 1
            d_pn = _max_abs_diff(py_res["wave"], node_res["wave"])
            case_max_d = d_pn
            if d_pn > max_diff_py_node:
                max_diff_py_node = d_pn
            if gpu_res is not None and gpu_res["wave"] is not None:
                d_gp = _max_abs_diff(gpu_res["wave"], py_res["wave"])
                d_gn = _max_abs_diff(gpu_res["wave"], node_res["wave"])
                case_max_d = max(case_max_d, d_gp, d_gn)
                if d_gp > max_diff_gpu_py:
                    max_diff_gpu_py = d_gp
                if d_gn > max_diff_gpu_node:
                    max_diff_gpu_node = d_gn
                if cpu_res is not None and cpu_res["wave"] is not None:
                    d_gc = _max_abs_diff(gpu_res["wave"], cpu_res["wave"])
                    case_max_d = max(case_max_d, d_gc)
                    if d_gc > max_diff_gpu_cpu:
                        max_diff_gpu_cpu = d_gc
                if mlx_gpu is not None:
                    raw_wave = mlx_gpu.forward_raw_mx_conv1d_diagnostic(rgb_in, device="gpu")
                    if raw_wave is not None:
                        d_raw = _max_abs_diff(raw_wave, node_res["wave"])
                        if d_raw > max_diff_raw_mx_conv1d_gpu_vs_node:
                            max_diff_raw_mx_conv1d_gpu_vs_node = d_raw
            if case_max_d > by_category[cat]["max_abs_diff"]:
                by_category[cat]["max_abs_diff"] = case_max_d

    overall_max_diff = max(max_diff_gpu_py, max_diff_gpu_node, max_diff_py_node, max_diff_gpu_cpu)
    passed = (
        len(cases) >= 100
        and overall_max_diff <= 1e-5
        and decision_matches == len(cases)
        and accepted_count > 0
        and rejected_count > 0
    )
    return {
        "label": label,
        "weights_sha256": bundle.weights_sha256,
        "total_params": bundle.total_params,
        "total_windows": len(cases),
        "wave_windows_compared": wave_cases_compared,
        "accepted_windows": accepted_count,
        "rejected_windows": rejected_count,
        "decision_matches": decision_matches,
        "decision_match_rate": decision_matches / len(cases),
        "max_abs_diff_mlx_gpu_vs_python": max_diff_gpu_py,
        "max_abs_diff_mlx_gpu_vs_node": max_diff_gpu_node,
        "max_abs_diff_python_vs_node": max_diff_py_node,
        "max_abs_diff_mlx_gpu_vs_mlx_cpu": max_diff_gpu_cpu,
        "diagnostic_raw_mx_conv1d_gpu_vs_node": max_diff_raw_mx_conv1d_gpu_vs_node,
        "overall_max_abs_diff": overall_max_diff,
        "node_version": node_payload["node_version"],
        "node_elapsed_ms": node_payload["elapsed_ms"],
        "by_category": by_category,
        "mismatches": mismatches[:10],
        "pass": passed,
    }


def _clone_rgb(rgb: List[List[List[float]]]) -> List[List[List[float]]]:
    return [[[float(c) for c in roi] for roi in frame] for frame in rgb]


def run_g2_adversarial(
    bundle: WeightBundle,
    manifest_template: Dict[str, Any],
    bin_bytes: bytes,
    canary_rgb: List[List[List[float]]],
) -> Dict[str, Any]:
    """Run G2 >= 25 (30) hostile input/weight/dtype fail-closed cases + canary state check."""
    runner = create_runner(bundle, backend="auto")
    canary_in = np.asarray(canary_rgb, dtype=np.float64) if (NUMPY_AVAILABLE and np is not None) else canary_rgb
    baseline = runner.estimate(canary_in)
    assert baseline["wave"] is not None, "Canary window must produce a valid waveform"

    def _check_canary(tag: str) -> Tuple[bool, float]:
        after = runner.estimate(canary_in)
        if after["wave"] is None or after["bpm"] != baseline["bpm"] or after["reason"] != baseline["reason"]:
            return False, float("inf")
        drift = _max_abs_diff(baseline["wave"], after["wave"])
        return drift == 0.0, drift

    records: List[Dict[str, Any]] = []

    # --- 20 Hostile Inference Inputs ---
    def _mut(fn):
        m = _clone_rgb(canary_rgb)
        fn(m)
        return m

    def _set_all(m, val):
        for t in range(WINDOW_SAMPLES):
            for r in range(3):
                for c in range(3):
                    m[t][r][c] = val

    hostile_inputs: List[Tuple[str, Any, str]] = [
        ("nan_single_center", _mut(lambda m: m[300][1].__setitem__(1, float("nan"))), "non_finite_input"),
        ("nan_first_sample", _mut(lambda m: m[0][0].__setitem__(0, float("nan"))), "non_finite_input"),
        ("nan_last_sample", _mut(lambda m: m[599][2].__setitem__(2, float("nan"))), "non_finite_input"),
        ("nan_all", _mut(lambda m: _set_all(m, float("nan"))), "non_finite_input"),
        ("pos_inf_single", _mut(lambda m: m[120][0].__setitem__(2, float("inf"))), "non_finite_input"),
        ("neg_inf_single", _mut(lambda m: m[420][2].__setitem__(0, float("-inf"))), "non_finite_input"),
        ("mixed_nan_inf", _mut(lambda m: (m[10][0].__setitem__(0, float("nan")), m[20][1].__setitem__(1, float("inf")), m[30][2].__setitem__(2, float("-inf")))), "non_finite_input"),
        ("rgb_neg_tiny", _mut(lambda m: m[100][1].__setitem__(1, -1e-6)), "out_of_bounds_input"),
        ("rgb_neg_one", _mut(lambda m: m[200][0].__setitem__(0, -1.0)), "out_of_bounds_input"),
        ("rgb_neg_255", _mut(lambda m: m[50][2].__setitem__(2, -255.0)), "out_of_bounds_input"),
        ("rgb_over_255_tiny", _mut(lambda m: m[150][1].__setitem__(0, 255.001)), "out_of_bounds_input"),
        ("rgb_over_255_int", _mut(lambda m: m[250][2].__setitem__(1, 256.0)), "out_of_bounds_input"),
        ("rgb_over_255_huge", _mut(lambda m: m[350][0].__setitem__(2, 1e6)), "out_of_bounds_input"),
        ("all_zero_rgb", [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(WINDOW_SAMPLES)], "all_zero_input"),
        ("subnormal_pos_1e_40", _mut(lambda m: m[12][1].__setitem__(1, 1e-40)), "subnormal_input"),
        ("subnormal_boundary_5e_39", _mut(lambda m: m[45][2].__setitem__(0, 5e-39)), "subnormal_input"),
        ("subnormal_neg_1e_42", _mut(lambda m: m[78][0].__setitem__(2, -1e-42)), "out_of_bounds_input"),
        ("wrong_shape_599", canary_rgb[:599], "invalid_shape"),
        ("wrong_shape_2_rois", [[frame[0], frame[1]] for frame in canary_rgb], "invalid_shape"),
        ("invalid_type_none", None, "invalid_input_type"),
    ]

    for name, payload, expected_reason in hostile_inputs:
        crashed = False
        try:
            res = runner.estimate(payload)
            rejected = (res["bpm"] is None) and (not res["accepted"])
            reason = res["reason"]
        except Exception as exc:
            crashed = True
            rejected = False
            reason = f"CRASH:{type(exc).__name__}:{exc}"
        canary_ok, canary_drift = _check_canary(name)
        ok = (not crashed) and rejected and (reason == expected_reason) and canary_ok
        records.append(
            {
                "case": name,
                "kind": "hostile_input",
                "expected_reason": expected_reason,
                "actual_reason": reason,
                "rejected": rejected,
                "crashed": crashed,
                "canary_zero_drift": canary_ok,
                "canary_drift": canary_drift,
                "pass": ok,
            }
        )

    # --- 10 Hostile Weight / Bundle / Float16-BFloat16 Cast Attempts ---
    def _corrupt_bin_float(offset_bytes: int, value: float) -> Tuple[Dict[str, Any], bytes]:
        ba = bytearray(bin_bytes)
        struct.pack_into("<f", ba, offset_bytes, value)
        new_bytes = bytes(ba)
        m = json.loads(json.dumps(manifest_template))
        m["weights_sha256"] = hashlib.sha256(new_bytes).hexdigest()
        return m, new_bytes

    def _zero_tensor_bin(tensor_name: str) -> Tuple[Dict[str, Any], bytes]:
        spec = manifest_template["tensors"][tensor_name]
        ba = bytearray(bin_bytes)
        off, ln = spec["byteOffset"], spec["byteLength"]
        ba[off : off + ln] = b"\x00" * ln
        new_bytes = bytes(ba)
        m = json.loads(json.dumps(manifest_template))
        m["weights_sha256"] = hashlib.sha256(new_bytes).hexdigest()
        return m, new_bytes

    def _subnormal_bin() -> Tuple[Dict[str, Any], bytes]:
        # Pack exact IEEE-754 float32 subnormal bits (0x00000001 ~= 1.4012985e-45)
        ba = bytearray(bin_bytes)
        struct.pack_into("<I", ba, 16, 0x00000001)
        new_bytes = bytes(ba)
        m = json.loads(json.dumps(manifest_template))
        m["weights_sha256"] = hashlib.sha256(new_bytes).hexdigest()
        return m, new_bytes

    def _bad_shape_manifest() -> Tuple[Dict[str, Any], bytes]:
        m = json.loads(json.dumps(manifest_template))
        m["tensors"]["c7.weight"]["shape"] = [2, 4, 1]
        return m, bin_bytes

    def _bad_sha_manifest() -> Tuple[Dict[str, Any], bytes]:
        m = json.loads(json.dumps(manifest_template))
        m["weights_sha256"] = "0" * 64
        return m, bin_bytes

    def _dtype_manifest(dt: str) -> Tuple[Dict[str, Any], bytes]:
        m = json.loads(json.dumps(manifest_template))
        m["tensors"]["c1.weight"]["dtype"] = dt
        return m, bin_bytes

    bundle_tests: List[Tuple[str, Any]] = [
        ("weight_nan", lambda: parse_weight_bundle(*_corrupt_bin_float(0, float("nan")))),
        ("weight_pos_inf", lambda: parse_weight_bundle(*_corrupt_bin_float(4, float("inf")))),
        ("weight_neg_inf", lambda: parse_weight_bundle(*_corrupt_bin_float(8, float("-inf")))),
        ("weight_all_zero_tensor", lambda: parse_weight_bundle(*_zero_tensor_bin("c4.weight"))),
        ("weight_subnormal_bits", lambda: parse_weight_bundle(*_subnormal_bin())),
        ("weight_wrong_shape", lambda: parse_weight_bundle(*_bad_shape_manifest())),
        ("weight_sha256_mismatch", lambda: parse_weight_bundle(*_bad_sha_manifest())),
        ("manifest_dtype_float16", lambda: parse_weight_bundle(*_dtype_manifest("float16"))),
        ("manifest_dtype_bfloat16", lambda: parse_weight_bundle(*_dtype_manifest("bfloat16"))),
    ]

    for name, fn in bundle_tests:
        rejected = False
        err_msg = ""
        try:
            fn()
        except (ValueError, TypeError) as exc:
            rejected = True
            err_msg = str(exc)
        canary_ok, canary_drift = _check_canary(name)
        records.append(
            {
                "case": name,
                "kind": "hostile_bundle",
                "rejected": rejected,
                "error": err_msg,
                "canary_zero_drift": canary_ok,
                "canary_drift": canary_drift,
                "pass": rejected and canary_ok,
            }
        )

    # Case 30: explicit runtime float16 / bfloat16 cast attempts on constructor & estimate
    cast_rejections = 0
    cast_attempts = ["float16", "bfloat16"]
    if MLX_AVAILABLE:
        import mlx.core as mx  # type: ignore

        cast_attempts.extend([mx.float16, mx.bfloat16])
    for dt in cast_attempts:
        try:
            create_runner(bundle, backend="auto", dtype=dt)
        except ValueError:
            cast_rejections += 1
        try:
            if hasattr(runner, "estimate"):
                if isinstance(runner, MLXTemporalConv1DRunner):
                    runner.estimate(canary_in, dtype=dt)
                else:
                    create_runner(bundle, backend="pure_python", dtype=dt)
        except ValueError:
            cast_rejections += 1
    canary_ok, canary_drift = _check_canary("runtime_dtype_cast")
    all_casts_rejected = cast_rejections == len(cast_attempts) * 2
    records.append(
        {
            "case": "runtime_dtype_float16_bfloat16_cast",
            "kind": "dtype_lock",
            "rejected": all_casts_rejected,
            "rejections": f"{cast_rejections}/{len(cast_attempts) * 2}",
            "canary_zero_drift": canary_ok,
            "canary_drift": canary_drift,
            "pass": all_casts_rejected and canary_ok,
        }
    )

    passed_count = sum(1 for r in records if r["pass"])
    return {
        "total_cases": len(records),
        "passed_cases": passed_count,
        "fail_closed_rate": passed_count / len(records),
        "canary_bpm": baseline["bpm"],
        "all_canary_zero_drift": all(r["canary_zero_drift"] for r in records),
        "pass": len(records) >= 25 and passed_count == len(records),
        "cases": records,
    }


def _current_rss_mb() -> float:
    """Measure live process RSS in MiB via `ps -o rss=` (macOS/POSIX accurate)."""
    proc = subprocess.run(
        ["ps", "-o", "rss=", "-p", str(os.getpid())],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip().isdigit():
        return int(proc.stdout.strip()) / 1024.0
    import resource

    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux reports KiB
    return (ru / (1024.0 * 1024.0)) if sys.platform == "darwin" else (ru / 1024.0)


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    n = len(sorted_vals)
    pos = (q / 100.0) * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return sorted_vals[lo] + (pos - lo) * (sorted_vals[hi] - sorted_vals[lo])


def run_g3_soak(
    bundle: WeightBundle,
    cases: List[Dict[str, Any]],
    *,
    num_windows: int = 1800,
) -> Dict[str, Any]:
    """Run G3 1,800-window sequential soak test on Apple Silicon MLX float32."""
    runner = create_runner(bundle, backend="auto")
    # Pre-convert rotating pool of 30 diverse clean + negative windows to float64 arrays
    pool_raw = [cases[i] for i in range(0, 120, 4)]  # 30 windows covering all 5 categories
    pool = [
        np.asarray(c["rgb"], dtype=np.float64) if (NUMPY_AVAILABLE and np is not None) else c["rgb"]
        for c in pool_raw
    ]
    canary = pool[0]  # pulse_00

    # Brief warmup (10 windows) before soak #1 so Metal shader compilation doesn't skew p99/RSS
    for i in range(10):
        runner.estimate(pool[i % len(pool)])

    wave_first: Optional[List[float]] = None
    wave_last: Optional[List[float]] = None
    bpm_first: Optional[int] = None
    bpm_last: Optional[int] = None
    max_periodic_drift = 0.0

    full_times_ms: List[float] = []
    forward_times_ms: List[float] = []
    rss_samples: Dict[int, float] = {}

    for step in range(1, num_windows + 1):
        is_canary = (step == 1) or (step == num_windows) or (step % 100 == 0)
        x = canary if is_canary else pool[step % len(pool)]

        t0 = time.perf_counter()
        res = runner.estimate(x)
        t1 = time.perf_counter()
        full_times_ms.append((t1 - t0) * 1000.0)

        if is_canary:
            assert res["wave"] is not None
            if step == 1:
                wave_first = res["wave"]
                bpm_first = res["bpm"]
            else:
                assert wave_first is not None
                d = _max_abs_diff(wave_first, res["wave"])
                if d > max_periodic_drift:
                    max_periodic_drift = d
                if step == num_windows:
                    wave_last = res["wave"]
                    bpm_last = res["bpm"]
            if step in (1, 100, 600, 1200, num_windows):
                rss_samples[step] = round(_current_rss_mb(), 3)

    # Also measure pure MLX float32 forward_waveform() latency across 300 windows
    for i in range(300):
        x = pool[i % len(pool)]
        t0 = time.perf_counter()
        runner.forward_waveform(x)
        t1 = time.perf_counter()
        forward_times_ms.append((t1 - t0) * 1000.0)

    assert wave_first is not None and wave_last is not None
    drift_1_vs_1800 = _max_abs_diff(wave_first, wave_last)
    rss_baseline = rss_samples.get(100, rss_samples[1])
    rss_final = rss_samples[num_windows]
    rss_growth_mb = round(rss_final - rss_baseline, 3)

    full_sorted = sorted(full_times_ms)
    fwd_sorted = sorted(forward_times_ms)
    full_med = round(_percentile(full_sorted, 50.0), 4)
    full_p95 = round(_percentile(full_sorted, 95.0), 4)
    full_p99 = round(_percentile(full_sorted, 99.0), 4)
    fwd_med = round(_percentile(fwd_sorted, 50.0), 4)
    fwd_p95 = round(_percentile(fwd_sorted, 95.0), 4)
    fwd_p99 = round(_percentile(fwd_sorted, 99.0), 4)

    passed = (
        drift_1_vs_1800 == 0.0
        and max_periodic_drift == 0.0
        and bpm_first == bpm_last
        and rss_growth_mb < 10.0
        and full_med < 5.0
        and full_p95 < 5.0
        and full_p99 < 5.0
    )

    return {
        "backend": runner.backend,
        "dtype": runner.dtype,
        "num_windows": num_windows,
        "canary_bpm_first": bpm_first,
        "canary_bpm_last": bpm_last,
        "drift_window_1_vs_1800": drift_1_vs_1800,
        "max_periodic_canary_drift": max_periodic_drift,
        "rss_samples_mb": rss_samples,
        "rss_growth_mb_post_warmup": rss_growth_mb,
        "full_estimate_latency_ms": {
            "median": full_med,
            "p95": full_p95,
            "p99": full_p99,
            "mean": round(sum(full_times_ms) / len(full_times_ms), 4),
            "max": round(full_sorted[-1], 4),
        },
        "mlx_forward_latency_ms": {
            "median": fwd_med,
            "p95": fwd_p95,
            "p99": fwd_p99,
            "mean": round(sum(forward_times_ms) / len(forward_times_ms), 4),
            "max": round(fwd_sorted[-1], 4),
        },
        "pass": passed,
    }


def run_g4_fallback_check(
    bundle: WeightBundle,
    canary_rgb: List[List[List[float]]],
    tmp_dir: Path,
) -> Dict[str, Any]:
    """Verify G4 zero-dependency pure-Python fallback in a subprocess with mlx blocked."""
    # Reference wave from current runner
    ref_runner = create_runner(bundle, backend="auto")
    ref_res = ref_runner.estimate(canary_rgb)
    assert ref_res["wave"] is not None

    canary_path = tmp_dir / "g4_canary.json"
    canary_path.write_text(json.dumps(canary_rgb), encoding="utf-8")

    # 1. Subprocess with sys.meta_path blocker hiding mlx and numpy (same Python)
    script = f"""
import importlib.abc, json, sys
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        top = fullname.split('.')[0]
        if top in ('mlx', 'numpy'):
            raise ImportError('Blocked ' + fullname)
        return None
sys.meta_path.insert(0, _Block())
sys.path.insert(0, {str(REPO_ROOT)!r})
from experiments.mlx_conv1d_parity.mlx_conv1d import (
    build_synthetic_weight_bundle, create_runner, get_runtime_metadata
)
meta = get_runtime_metadata()
bundle, _, _ = build_synthetic_weight_bundle()
runner = create_runner(bundle, backend='auto')
rgb = json.load(open({str(canary_path)!r}, 'r', encoding='utf-8'))
res = runner.estimate(rgb)
print(json.dumps({{
    'meta': meta,
    'info': runner.info(),
    'bpm': res['bpm'],
    'accepted': res['accepted'],
    'reason': res['reason'],
    'wave': res['wave'],
}}))
"""
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"G4 blocked-import subprocess failed: {proc.stderr}")
    sub_res = json.loads(proc.stdout)
    diff_blocked = _max_abs_diff(ref_res["wave"], sub_res["wave"])

    # 2. Also test system /usr/bin/python3 (genuinely zero-dependency, no mlx) if present
    sys_py_report: Optional[Dict[str, Any]] = None
    sys_py = Path("/usr/bin/python3")
    if sys_py.exists():
        sys_script = f"""
import json, sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from experiments.mlx_conv1d_parity.mlx_conv1d import (
    build_synthetic_weight_bundle, create_runner, get_runtime_metadata
)
meta = get_runtime_metadata()
bundle, _, _ = build_synthetic_weight_bundle()
runner = create_runner(bundle, backend='auto')
rgb = json.load(open({str(canary_path)!r}, 'r', encoding='utf-8'))
res = runner.estimate(rgb)
print(json.dumps({{
    'python': sys.version.split()[0],
    'meta': meta,
    'info': runner.info(),
    'bpm': res['bpm'],
    'accepted': res['accepted'],
    'reason': res['reason'],
    'wave': res['wave'],
}}))
"""
        p2 = subprocess.run([str(sys_py), "-c", sys_script], capture_output=True, text=True, check=False)
        if p2.returncode == 0:
            s2 = json.loads(p2.stdout)
            d2 = _max_abs_diff(ref_res["wave"], s2["wave"])
            sys_py_report = {
                "python_version": s2["python"],
                "mlx_available": s2["meta"]["mlx_available"],
                "backend": s2["info"]["backend"],
                "bpm": s2["bpm"],
                "max_abs_diff_vs_mlx": d2,
                "pass": (not s2["meta"]["mlx_available"]) and s2["info"]["backend"] == "pure_python_float32" and d2 <= 1e-5 and s2["bpm"] == ref_res["bpm"],
            }

    passed = (
        sub_res["meta"]["mlx_available"] is False
        and sub_res["info"]["mlx_available"] is False
        and sub_res["info"]["backend"] == "pure_python_float32"
        and sub_res["bpm"] == ref_res["bpm"]
        and sub_res["reason"] == ref_res["reason"]
        and diff_blocked <= 1e-5
        and (sys_py_report is None or sys_py_report["pass"])
    )
    return {
        "blocked_import_check": {
            "mlx_available": sub_res["meta"]["mlx_available"],
            "numpy_available": sub_res["meta"]["numpy_available"],
            "backend": sub_res["info"]["backend"],
            "fallback_used": sub_res["info"]["fallback_used"],
            "fallback_reason": sub_res["info"]["fallback_reason"],
            "bpm": sub_res["bpm"],
            "max_abs_diff_vs_mlx": diff_blocked,
        },
        "system_python_check": sys_py_report,
        "pass": passed,
    }


def _hardware_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "runtime": get_runtime_metadata(),
    }
    if MLX_AVAILABLE:
        import mlx.core as mx  # type: ignore

        dev_info_fn = getattr(mx, "device_info", None)
        if dev_info_fn is not None:
            try:
                di = dev_info_fn()
                info["mlx_device_info"] = {k: str(v) for k, v in di.items()}
            except Exception:
                pass
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description="Offline MLX float32 temporal_conv1d parity & soak benchmark")
    parser.add_argument("--soak-windows", type=int, default=1800, help="Number of soak windows (default: 1800)")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write machine-readable JSON")
    parser.add_argument(
        "--real-bundle",
        type=Path,
        default=DEFAULT_REAL_MANIFEST,
        help="Optional clean-room mirrxor-browser-v1 manifest.json for secondary 3-way parity check",
    )
    args = parser.parse_args()

    tmp_root = os.environ.get("TMPDIR")
    if tmp_root:
        Path(tmp_root).mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="mlx_conv1d_bench_", dir=tmp_root) as td:
        tmp_dir = Path(td)
        bundle, manifest, bin_bytes = build_synthetic_weight_bundle()
        manifest_path = tmp_dir / "manifest.json"
        bin_path = tmp_dir / "weights.bin"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        bin_path.write_bytes(bin_bytes)

        cases = generate_parity_corpus()

        g1 = run_g1_parity(bundle, manifest_path, cases, tmp_dir, label="synthetic_temporal_conv1d")

        # Optional secondary parity check against real clean-room mirrxor-browser-v1 weights if present
        g1_real: Optional[Dict[str, Any]] = None
        if args.real_bundle is not None and args.real_bundle.exists():
            real_bundle = load_weight_bundle(args.real_bundle)
            if real_bundle.weights_sha256 == CLEANROOM_V1_SHA256:
                g1_real = run_g1_parity(
                    real_bundle,
                    args.real_bundle,
                    cases,
                    tmp_dir,
                    label="cleanroom_mirrxor_browser_v1",
                )

        g2 = run_g2_adversarial(bundle, manifest, bin_bytes, cases[0]["rgb"])
        g3 = run_g3_soak(bundle, cases, num_windows=args.soak_windows)
        g4 = run_g4_fallback_check(bundle, cases[0]["rgb"], tmp_dir)

    report = {
        "hardware": _hardware_info(),
        "architecture": {
            "format": "mirrxor-browser-weights-v1",
            "architecture": "temporal_conv1d",
            "total_params": EXPECTED_TOTAL_PARAMS,
            "weights_bytes": EXPECTED_WEIGHTS_BYTES,
            "tensors": {k: list(v) for k, v in EXPECTED_TENSOR_SHAPES.items()},
        },
        "G1_parity_synthetic": g1,
        "G1_parity_cleanroom_v1": g1_real,
        "G2_adversarial_guardrails": g2,
        "G3_soak_stability": g3,
        "G4_pure_python_fallback": g4,
        "all_gates_pass": bool(
            g1["pass"]
            and g2["pass"]
            and g3["pass"]
            and g4["pass"]
        ),
        "secondary_cleanroom_v1_pass": None if g1_real is None else bool(g1_real["pass"]),
    }

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Compact stdout summary
    summary = {
        "all_gates_pass": report["all_gates_pass"],
        "mlx_version": MLX_VERSION,
        "G1_synthetic": {
            "pass": g1["pass"],
            "windows": g1["total_windows"],
            "accepted": g1["accepted_windows"],
            "rejected": g1["rejected_windows"],
            "decision_matches": f"{g1['decision_matches']}/{g1['total_windows']}",
            "max_abs_diff": g1["overall_max_abs_diff"],
        },
        "G1_cleanroom_v1": None
        if g1_real is None
        else {
            "pass": g1_real["pass"],
            "accepted": g1_real["accepted_windows"],
            "rejected": g1_real["rejected_windows"],
            "decision_matches": f"{g1_real['decision_matches']}/{g1_real['total_windows']}",
            "max_abs_diff": g1_real["overall_max_abs_diff"],
        },
        "G2_adversarial": {
            "pass": g2["pass"],
            "passed": f"{g2['passed_cases']}/{g2['total_cases']}",
            "all_canary_zero_drift": g2["all_canary_zero_drift"],
        },
        "G3_soak": {
            "pass": g3["pass"],
            "windows": g3["num_windows"],
            "drift_1_vs_1800": g3["drift_window_1_vs_1800"],
            "rss_growth_mb": g3["rss_growth_mb_post_warmup"],
            "full_ms": g3["full_estimate_latency_ms"],
            "fwd_ms": g3["mlx_forward_latency_ms"],
        },
        "G4_fallback": {
            "pass": g4["pass"],
            "blocked_diff": g4["blocked_import_check"]["max_abs_diff_vs_mlx"],
            "sys_python": g4["system_python_check"],
        },
    }
    print(json.dumps(summary, indent=2))
    return 0 if report["all_gates_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
