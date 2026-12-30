"""Offline deterministic unit tests for macpulse.mlx_conv1d (MLX float32 + pure-Python fallback).

Runs cleanly on BOTH stock Python 3.9.6 (stdlib only, no mlx/numpy) AND Apple Silicon
Python with MLX (NAX-TF32-safe Metal GPU + CPU float32), including under mac_app/offline.sb.

Run offline with:
    python3 -m unittest macpulse.test_mlx_conv1d
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Sequence, Tuple
import unittest

from macpulse.mlx_conv1d import (
    EXPECTED_TENSOR_SHAPES,
    EXPECTED_TOTAL_PARAMS,
    EXPECTED_WEIGHTS_BYTES,
    MLX_AVAILABLE,
    NUMPY_AVAILABLE,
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

REPO_ROOT = Path(__file__).resolve().parents[1]
WEBAPP_RUNTIME_PATH = REPO_ROOT / "webapp" / "public" / "model_runtime.mjs"
FS = 30.0
TWO_PI = 2.0 * math.pi

_NODE_BRIDGE_MJS = """
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [runtimePath, manifestPath, casesPath, outPath] = process.argv.slice(2);
const mod = await import(pathToFileURL(runtimePath).href);

function applyActF32(x, kind) {
  const out = new Float32Array(x.length);
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    let y;
    if (kind === "relu") {
      y = v > 0 ? v : 0;
    } else if (kind === "gelu") {
      const c = Math.sqrt(2 / Math.PI) * (v + 0.044715 * v * v * v);
      y = Math.fround(0.5 * v * (1 + Math.tanh(c)));
    } else if (kind === "tanh") {
      y = Math.fround(Math.tanh(v));
    } else if (kind === "silu") {
      y = Math.fround(v / (1 + Math.exp(-v)));
    } else {
      return null;
    }
    if (!Number.isFinite(y)) return null;
    out[i] = y;
  }
  return out;
}

function forwardRawWaveform(rgb, parsedBundle) {
  const length0 = mod.WINDOW_SAMPLES;
  let channels = 9;
  let length = length0;
  let data = new Float32Array(channels * length);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      const chIdx = r * 3 + c;
      let m = 0;
      for (let t = 0; t < length; t++) m += rgb[t][r][c];
      m = Math.max(1, m / length);
      for (let t = 0; t < length; t++) {
        const v = Math.fround(rgb[t][r][c] / m - 1);
        if (!Number.isFinite(v)) return null;
        data[chIdx * length + t] = v;
      }
    }
  }
  for (const layer of parsedBundle.layers) {
    if (layer.type === "conv1d") {
      const w = parsedBundle.tensors.get(layer.weight);
      const b = layer.bias ? parsedBundle.tensors.get(layer.bias) : null;
      const res = mod.runConv1DFloat32(
        data,
        layer.in_channels ?? channels,
        length,
        layer.out_channels,
        layer.kernel_size,
        w,
        b,
        layer.stride ?? 1,
        layer.padding ?? 0,
        layer.dilation ?? 1,
      );
      if (!res) return null;
      data = res.data;
      channels = res.channels;
      length = res.length;
    } else if (layer.type === "gelu" || layer.type === "relu" || layer.type === "tanh" || layer.type === "silu") {
      data = applyActF32(data, layer.type);
      if (!data) return null;
    } else if (layer.type === "freq_head") {
      break;
    } else {
      return null;
    }
  }
  return Array.from(data.subarray(0, length));
}

const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
let ab = null;
if (manifest.weights_file) {
  const binPath = path.join(path.dirname(manifestPath), manifest.weights_file);
  const buf = fs.readFileSync(binPath);
  ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
}
const rt = new mod.ModelRuntime();
await rt.loadBundle(manifest, ab);
const parsedBundle = await mod.parseWeightBundle(manifest, ab);
const cases = JSON.parse(fs.readFileSync(casesPath, "utf8"));
const results = [];
for (const item of cases) {
  const est = rt.estimate(item.rgb);
  let wave = null;
  if (est.reason !== "non_finite_input" && est.reason !== "awb_step") {
    wave = forwardRawWaveform(item.rgb, parsedBundle);
  }
  results.push({
    id: item.id,
    bpm: est.bpm ?? null,
    accepted: est.bpm != null,
    reason: est.reason ?? null,
    snr_db: est.snrDb ?? null,
    wave,
  });
}
fs.writeFileSync(outPath, JSON.stringify({ node_version: process.version, results }));
"""


def _seeded_stream(tag: str, seed: int, count: int) -> List[float]:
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


def _clone_rgb(rgb: List[List[List[float]]]) -> List[List[List[float]]]:
    return [[[float(c) for c in roi] for roi in frame] for frame in rgb]


def _max_abs_diff(a: Sequence[float], b: Sequence[float]) -> float:
    return max(abs(float(x) - float(y)) for x, y in zip(a, b))


def _generate_parity_corpus() -> List[Dict[str, Any]]:
    """Generate 120 deterministic SHA-256-seeded synthetic (600, 3, 3) RGB windows."""
    cases: List[Dict[str, Any]] = []

    for idx in range(40):
        u = _seeded_stream("pulse_cfg", idx, 10)
        bpm = 60.0 + (idx * 2.25)
        freq = bpm / 60.0
        phase0 = u[0] * TWO_PI
        base_r = 55.0 + u[1] * 140.0
        base_g = base_r * (0.72 + 0.14 * u[2])
        base_b = base_r * (0.56 + 0.14 * u[3])
        bvp_amp = 0.008 + 0.012 * u[4]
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
                rv = base_r * roi_gain * (1.0 + resp - 0.28 * bvp_amp * roi_bvp + noise_std * norms[n_ptr])
                gv = base_g * roi_gain * (1.0 + resp - 0.92 * bvp_amp * roi_bvp + noise_std * norms[n_ptr + 1])
                bv = base_b * roi_gain * (1.0 + resp - 0.48 * bvp_amp * roi_bvp + noise_std * norms[n_ptr + 2])
                n_ptr += 3
                frame.append([_clamp_rgb(rv), _clamp_rgb(gv), _clamp_rgb(bv)])
            rgb.append(frame)
        cases.append({"id": f"pulse_{idx:02d}", "category": "pulse", "target_bpm": round(bpm, 2), "rgb": rgb})

    for idx in range(25):
        u = _seeded_stream("noise_cfg", idx, 6)
        base_r = 40.0 + u[0] * 170.0
        base_g = base_r * (0.75 + 0.1 * u[1])
        base_b = base_r * (0.60 + 0.1 * u[2])
        rgb = []
        if idx < 8:
            frame = [
                [_clamp_rgb(base_r * (1.0 + 0.03 * (r - 1))), _clamp_rgb(base_g * (1.0 + 0.03 * (r - 1))), _clamp_rgb(base_b * (1.0 + 0.03 * (r - 1)))]
                for r in range(3)
            ]
            rgb = [[list(roi) for roi in frame] for _ in range(WINDOW_SAMPLES)]
            sub = "noise_flat"
        elif idx < 17:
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
            bpm_f = 30.0 + idx * 1.0
            freq = bpm_f / 60.0
            sub = "flicker_oob_low"
            common_mode = False
        elif idx < 17:
            bpm_f = 186.0 + (idx - 9) * 6.0
            freq = bpm_f / 60.0
            sub = "flicker_oob_high"
            common_mode = False
        else:
            bpm_f = 70.0 + (idx - 17) * 10.0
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
            tau = (t / (WINDOW_SAMPLES - 1)) - 0.5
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

    for idx in range(15):
        u = _seeded_stream("awb_cfg", idx, 6)
        base_r = 100.0 + u[0] * 60.0
        base_g = base_r * 0.82
        base_b = base_r * 0.66
        step_t = 90 + idx * 28
        if idx >= 12:
            step_t = 4 if idx == 12 else (595 if idx == 13 else 5)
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


def _run_node_bridge(
    manifest: Dict[str, Any],
    bin_bytes: bytes,
    cases: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    tmp_root = os.environ.get("TMPDIR")
    if tmp_root:
        Path(tmp_root).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="macpulse_mlx_conv1d_node_", dir=tmp_root) as td:
        td_path = Path(td)
        bridge_path = td_path / "bridge.mjs"
        manifest_path = td_path / "manifest.json"
        bin_path = td_path / "weights.bin"
        cases_path = td_path / "cases.json"
        out_path = td_path / "out.json"
        bridge_path.write_text(_NODE_BRIDGE_MJS, encoding="utf-8")
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        bin_path.write_bytes(bin_bytes)
        cases_path.write_text(
            json.dumps([{"id": c["id"], "rgb": c["rgb"]} for c in cases]),
            encoding="utf-8",
        )
        proc = subprocess.run(
            ["node", str(bridge_path), str(WEBAPP_RUNTIME_PATH), str(manifest_path), str(cases_path), str(out_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Node model_runtime.mjs bridge failed (rc={proc.returncode}): {proc.stderr or proc.stdout}")
        return json.loads(out_path.read_text(encoding="utf-8"))


def _run_30_case_adversarial(
    bundle: WeightBundle,
    manifest_template: Dict[str, Any],
    bin_bytes: bytes,
    canary_rgb: List[List[List[float]]],
) -> Dict[str, Any]:
    """Execute 30 fail-closed adversarial input/weight/dtype attacks with 0.0 canary drift check."""
    runner = create_runner(bundle, backend="auto")
    if NUMPY_AVAILABLE:
        import numpy as np  # type: ignore

        canary_in: Any = np.asarray(canary_rgb, dtype=np.float64)
    else:
        canary_in = canary_rgb
    baseline = runner.estimate(canary_in)
    assert baseline["wave"] is not None, "Canary window must produce a valid waveform"

    def _check_canary() -> Tuple[bool, float]:
        after = runner.estimate(canary_in)
        if after["wave"] is None or after["bpm"] != baseline["bpm"] or after["reason"] != baseline["reason"]:
            return False, float("inf")
        drift = _max_abs_diff(baseline["wave"], after["wave"])
        return drift == 0.0, drift

    def _mut(fn: Any) -> List[List[List[float]]]:
        m = _clone_rgb(canary_rgb)
        fn(m)
        return m

    def _set_all(m: List[List[List[float]]], val: float) -> None:
        for t in range(WINDOW_SAMPLES):
            for r in range(3):
                for c in range(3):
                    m[t][r][c] = val

    records: List[Dict[str, Any]] = []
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

    # When running on MLX, verify canary after every attack; in pure-Python fallback,
    # verify every 5th attack plus immediately after the final attack of each group so
    # stock Python 3.9.6 stays fast while still verifying 0.0 canary drift.
    check_every = 1 if MLX_AVAILABLE else 5

    for idx, (name, payload, expected_reason) in enumerate(hostile_inputs):
        crashed = False
        try:
            res = runner.estimate(payload)
            rejected = (res["bpm"] is None) and (not res["accepted"])
            reason = res["reason"]
        except Exception as exc:
            crashed = True
            rejected = False
            reason = f"CRASH:{type(exc).__name__}:{exc}"
        if (idx % check_every == 0) or (idx == len(hostile_inputs) - 1):
            canary_ok, canary_drift = _check_canary()
        else:
            canary_ok, canary_drift = True, 0.0
        records.append(
            {
                "case": name,
                "expected_reason": expected_reason,
                "actual_reason": reason,
                "rejected": rejected,
                "crashed": crashed,
                "canary_zero_drift": canary_ok,
                "canary_drift": canary_drift,
                "pass": (not crashed) and rejected and (reason == expected_reason) and canary_ok,
            }
        )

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

    for idx, (name, fn) in enumerate(bundle_tests):
        rejected = False
        try:
            fn()
        except (ValueError, TypeError):
            rejected = True
        if (idx % check_every == 0) or (idx == len(bundle_tests) - 1):
            canary_ok, canary_drift = _check_canary()
        else:
            canary_ok, canary_drift = True, 0.0
        records.append(
            {
                "case": name,
                "rejected": rejected,
                "canary_zero_drift": canary_ok,
                "canary_drift": canary_drift,
                "pass": rejected and canary_ok,
            }
        )

    cast_rejections = 0
    cast_attempts: List[Any] = ["float16", "bfloat16"]
    if MLX_AVAILABLE:
        import mlx.core as mx  # type: ignore

        cast_attempts.extend([mx.float16, mx.bfloat16])
    for dt in cast_attempts:
        try:
            create_runner(bundle, backend="auto", dtype=dt)
        except ValueError:
            cast_rejections += 1
        try:
            runner.estimate(canary_in, dtype=dt)
        except ValueError:
            cast_rejections += 1
    canary_ok, canary_drift = _check_canary()
    all_casts_rejected = cast_rejections == len(cast_attempts) * 2
    records.append(
        {
            "case": "runtime_dtype_float16_bfloat16_cast",
            "rejected": all_casts_rejected,
            "canary_zero_drift": canary_ok,
            "canary_drift": canary_drift,
            "pass": all_casts_rejected and canary_ok,
        }
    )

    passed_count = sum(1 for r in records if r["pass"])
    return {
        "total_cases": len(records),
        "passed_cases": passed_count,
        "all_canary_zero_drift": all(r["canary_zero_drift"] for r in records),
        "pass": len(records) == 30 and passed_count == 30,
        "cases": records,
    }


class TestMacpulseMLXConv1D(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.bundle, cls.manifest, cls.bin_bytes = build_synthetic_weight_bundle()
        cls.corpus = _generate_parity_corpus()
        cls.pulse_rgb = cls.corpus[0]["rgb"]
        cls.awb_rgb = [c for c in cls.corpus if c["category"] == "awb_step"][0]["rgb"]
        cls.noise_rgb = [c for c in cls.corpus if c["category"] == "noise"][0]["rgb"]

    def test_01_synthetic_bundle_matches_canonical_layout(self) -> None:
        self.assertEqual(self.bundle.total_params, EXPECTED_TOTAL_PARAMS)
        self.assertEqual(len(self.bin_bytes), EXPECTED_WEIGHTS_BYTES)
        self.assertEqual(len(self.bundle.tensors), len(EXPECTED_TENSOR_SHAPES))
        for name, expected_shape in EXPECTED_TENSOR_SHAPES.items():
            shape, vals = self.bundle.tensors[name]
            self.assertEqual(shape, expected_shape)
            self.assertEqual(len(vals), expected_shape[0] * expected_shape[1] * expected_shape[2])
        # Both strict and flexible bundle parsers accept the canonical bundle.
        b_flex = parse_weight_bundle(self.manifest, self.bin_bytes, strict_architecture_shapes=False)
        b_strict = parse_weight_bundle(self.manifest, self.bin_bytes, strict_architecture_shapes=True)
        self.assertEqual(b_flex.weights_sha256, b_strict.weights_sha256)

    def test_02_manifest_sha256_mismatch_and_traversal_rejected(self) -> None:
        bad = json.loads(json.dumps(self.manifest))
        bad["weights_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            parse_weight_bundle(bad, self.bin_bytes)

        tmp_root = os.environ.get("TMPDIR")
        if tmp_root:
            Path(tmp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="macpulse_conv1d_trav_", dir=tmp_root) as td:
            m_trav = json.loads(json.dumps(self.manifest))
            m_trav["weights_file"] = "../outside.bin"
            mp = Path(td) / "manifest.json"
            mp.write_text(json.dumps(m_trav), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Invalid weights_file"):
                load_weight_bundle(mp)

    def test_03_manifest_float16_and_bfloat16_rejected(self) -> None:
        for bad_dt in ("float16", "bfloat16", "float64", "int8"):
            bad = json.loads(json.dumps(self.manifest))
            bad["tensors"]["c1.weight"]["dtype"] = bad_dt
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                parse_weight_bundle(bad, self.bin_bytes)

    def test_04_corrupted_weights_nan_inf_zero_subnormal_rejected(self) -> None:
        ba = bytearray(self.bin_bytes)
        struct.pack_into("<f", ba, 0, float("nan"))
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            parse_weight_bundle(m, bytes(ba))

        for val in (float("inf"), float("-inf")):
            ba = bytearray(self.bin_bytes)
            struct.pack_into("<f", ba, 4, val)
            m = json.loads(json.dumps(self.manifest))
            m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
            with self.assertRaisesRegex(ValueError, "Non-finite"):
                parse_weight_bundle(m, bytes(ba))

        ba = bytearray(self.bin_bytes)
        struct.pack_into("<I", ba, 12, 0x00000001)
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "Subnormal"):
            parse_weight_bundle(m, bytes(ba))

        spec = self.manifest["tensors"]["c7.weight"]
        ba = bytearray(self.bin_bytes)
        ba[spec["byteOffset"] : spec["byteOffset"] + spec["byteLength"]] = b"\x00" * spec["byteLength"]
        m = json.loads(json.dumps(self.manifest))
        m["weights_sha256"] = hashlib.sha256(bytes(ba)).hexdigest()
        with self.assertRaisesRegex(ValueError, "All-zero"):
            parse_weight_bundle(m, bytes(ba))

    def test_05_runtime_dtype_lock_rejects_float16_and_bfloat16(self) -> None:
        py_runner = PurePythonConv1DRunner(self.bundle)
        for bad_dt in ("float16", "bfloat16"):
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                create_runner(self.bundle, backend="auto", dtype=bad_dt)
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                PurePythonConv1DRunner(self.bundle, dtype=bad_dt)
            with self.assertRaisesRegex(ValueError, "Float32 lock"):
                py_runner.estimate(self.pulse_rgb, dtype=bad_dt)
        if MLX_AVAILABLE:
            import mlx.core as mx  # type: ignore

            runner = MLXTemporalConv1DRunner(self.bundle, device="auto")
            for bad_mx in (mx.float16, mx.bfloat16):
                with self.assertRaisesRegex(ValueError, "Float32 lock"):
                    MLXTemporalConv1DRunner(self.bundle, device="auto", dtype=bad_mx)
                with self.assertRaisesRegex(ValueError, "Float32 lock"):
                    runner.estimate(self.pulse_rgb, dtype=bad_mx)

    def test_06_rgb_bounds_nan_inf_subnormal_allzero_fail_closed(self) -> None:
        runner = create_runner(self.bundle, backend="auto")

        neg = _clone_rgb(self.pulse_rgb)
        neg[10][1][1] = -0.001
        r = runner.estimate(neg)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "out_of_bounds_input")

        over = _clone_rgb(self.pulse_rgb)
        over[20][2][0] = 255.1
        r = runner.estimate(over)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "out_of_bounds_input")

        for bad_val in (float("nan"), float("inf"), float("-inf")):
            corrupt = _clone_rgb(self.pulse_rgb)
            corrupt[30][0][2] = bad_val
            r = runner.estimate(corrupt)
            self.assertIsNone(r["bpm"])
            self.assertEqual(r["reason"], "non_finite_input")

        sub = _clone_rgb(self.pulse_rgb)
        sub[40][1][0] = 1e-40
        r = runner.estimate(sub)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "subnormal_input")

        zeros = [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(WINDOW_SAMPLES)]
        r = runner.estimate(zeros)
        self.assertIsNone(r["bpm"])
        self.assertEqual(r["reason"], "all_zero_input")

    def test_07_wrong_shape_and_non_numeric_inputs_fail_closed(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        for bad, expected in (
            (self.pulse_rgb[:599], "invalid_shape"),
            ([[[100.0, 100.0] for _ in range(3)] for _ in range(WINDOW_SAMPLES)], "invalid_shape"),
            (None, "invalid_input_type"),
            ("not_an_array", "invalid_input_type"),
        ):
            r = runner.estimate(bad)
            self.assertIsNone(r["bpm"])
            self.assertFalse(r["accepted"])
            self.assertEqual(r["reason"], expected)

    def test_08_awb_step_rejected_identically(self) -> None:
        py_r = PurePythonConv1DRunner(self.bundle).estimate(self.awb_rgb)
        auto_r = create_runner(self.bundle, backend="auto").estimate(self.awb_rgb)
        self.assertIsNone(py_r["bpm"])
        self.assertEqual(py_r["reason"], "awb_step")
        self.assertEqual(auto_r["reason"], "awb_step")
        self.assertIsNone(auto_r["bpm"])

    def test_09_pulse_accepted_and_noise_rejected(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        pos = runner.estimate(self.pulse_rgb)
        neg = runner.estimate(self.noise_rgb)
        self.assertTrue(pos["accepted"])
        self.assertIsNotNone(pos["bpm"])
        self.assertLessEqual(abs(pos["bpm"] - 60), 2)
        self.assertFalse(neg["accepted"])
        self.assertIsNone(neg["bpm"])

    def test_10_custom_v2_style_topology_bias_silu_tanh_parity(self) -> None:
        """Verify flexible temporal_conv1d topologies (bias + silu + tanh) match Node model_runtime.mjs."""
        layers = [
            {"type": "conv1d", "in_channels": 9, "out_channels": 6, "kernel_size": 3, "padding": 1, "dilation": 1, "weight": "b1.weight", "bias": "b1.bias"},
            {"type": "silu"},
            {"type": "conv1d", "in_channels": 6, "out_channels": 4, "kernel_size": 3, "padding": 2, "dilation": 2, "weight": "b2.weight", "bias": "b2.bias"},
            {"type": "tanh"},
            {"type": "conv1d", "in_channels": 4, "out_channels": 1, "kernel_size": 1, "padding": 0, "dilation": 1, "weight": "b3.weight", "bias": "b3.bias"},
            {"type": "freq_head", "mode": "waveform"},
        ]
        shapes = {
            "b1.weight": (6, 9, 3),
            "b1.bias": (6,),
            "b2.weight": (4, 6, 3),
            "b2.bias": (4,),
            "b3.weight": (1, 4, 1),
            "b3.bias": (1,),
        }
        tensors = {
            "b1.weight": [((i % 7) - 3) * 0.08 + 0.01 for i in range(6 * 9 * 3)],
            "b1.bias": [0.02, -0.01, 0.03, -0.02, 0.01, -0.03],
            "b2.weight": [((i % 5) - 2) * 0.11 + 0.02 for i in range(4 * 6 * 3)],
            "b2.bias": [-0.01, 0.02, -0.02, 0.01],
            "b3.weight": [0.45, -0.35, 0.25, -0.15],
            "b3.bias": [0.005],
        }
        manifest, bin_bytes = serialize_weight_bundle(
            tensors,
            name="MirrXor Custom V2 Test",
            version="2.0.0-test",
            layers=layers,
            tensor_shapes=shapes,
        )
        bundle = parse_weight_bundle(manifest, bin_bytes, strict_architecture_shapes=False)
        py_res = PurePythonConv1DRunner(bundle).estimate(self.pulse_rgb)
        auto_res = create_runner(bundle, backend="auto").estimate(self.pulse_rgb)
        self.assertIsNotNone(py_res["wave"])
        self.assertIsNotNone(auto_res["wave"])
        self.assertLessEqual(_max_abs_diff(py_res["wave"], auto_res["wave"]), 1e-5)

        if shutil.which("node") and WEBAPP_RUNTIME_PATH.is_file():
            node_out = _run_node_bridge(manifest, bin_bytes, [self.corpus[0]])
            node_res = node_out["results"][0]
            self.assertEqual((py_res["accepted"], py_res["bpm"], py_res["reason"]), (node_res["accepted"], node_res["bpm"], node_res["reason"]))
            self.assertEqual((auto_res["accepted"], auto_res["bpm"], auto_res["reason"]), (node_res["accepted"], node_res["bpm"], node_res["reason"]))
            self.assertLessEqual(_max_abs_diff(auto_res["wave"], node_res["wave"]), 1e-5)

    def test_11_mlx_gpu_vs_mlx_cpu_vs_pure_python_parity(self) -> None:
        if not MLX_AVAILABLE:
            self.skipTest("MLX not installed in this Python interpreter")
        py_runner = PurePythonConv1DRunner(self.bundle)
        gpu_runner = MLXTemporalConv1DRunner(self.bundle, device="gpu")
        cpu_runner = MLXTemporalConv1DRunner(self.bundle, device="cpu")
        sample_cases = [self.corpus[0], self.corpus[15], self.corpus[45], self.corpus[70], self.corpus[95], self.corpus[110]]
        for c in sample_cases:
            r_py = py_runner.estimate(c["rgb"])
            r_gpu = gpu_runner.estimate(c["rgb"])
            r_cpu = cpu_runner.estimate(c["rgb"])
            self.assertEqual((r_py["accepted"], r_py["bpm"], r_py["reason"]), (r_gpu["accepted"], r_gpu["bpm"], r_gpu["reason"]))
            self.assertEqual((r_cpu["accepted"], r_cpu["bpm"], r_cpu["reason"]), (r_gpu["accepted"], r_gpu["bpm"], r_gpu["reason"]))
            if r_py["wave"] is not None:
                self.assertLessEqual(_max_abs_diff(r_py["wave"], r_gpu["wave"]), 1e-5)
                self.assertLessEqual(_max_abs_diff(r_cpu["wave"], r_gpu["wave"]), 1e-5)

    def test_12_three_way_parity_including_node_model_runtime(self) -> None:
        if not shutil.which("node") or not WEBAPP_RUNTIME_PATH.is_file():
            self.skipTest("Node.js or webapp/public/model_runtime.mjs unavailable")

        # Full 120-window parity when MLX is available; stratified 10-window cross-category
        # subset on pure-Python-only interpreters (plus all 10 checked in pure-Python even when MLX is present).
        py_subset_ids = {
            self.corpus[0]["id"],
            self.corpus[10]["id"],
            self.corpus[25]["id"],
            self.corpus[42]["id"],
            self.corpus[52]["id"],
            self.corpus[66]["id"],
            self.corpus[78]["id"],
            self.corpus[85]["id"],
            self.corpus[92]["id"],
            self.corpus[108]["id"],
        }
        cases_to_run = self.corpus if MLX_AVAILABLE else [c for c in self.corpus if c["id"] in py_subset_ids]
        node_out = _run_node_bridge(self.manifest, self.bin_bytes, cases_to_run)
        node_by_id = {r["id"]: r for r in node_out["results"]}

        py_runner = PurePythonConv1DRunner(self.bundle)
        auto_runner = create_runner(self.bundle, backend="auto")
        cpu_runner = MLXTemporalConv1DRunner(self.bundle, device="cpu") if MLX_AVAILABLE else None

        max_diff_auto_node = 0.0
        max_diff_py_node = 0.0
        accepted_count = 0
        rejected_count = 0

        for c in cases_to_run:
            r_node = node_by_id[c["id"]]
            r_auto = auto_runner.estimate(c["rgb"])
            if r_auto["accepted"]:
                accepted_count += 1
            else:
                rejected_count += 1
            self.assertEqual(
                (r_auto["accepted"], r_auto["bpm"], r_auto["reason"]),
                (r_node["accepted"], r_node["bpm"], r_node["reason"]),
                msg=f"Decision mismatch on {c['id']}",
            )
            if r_auto["wave"] is not None and r_node["wave"] is not None:
                d_an = _max_abs_diff(r_auto["wave"], r_node["wave"])
                max_diff_auto_node = max(max_diff_auto_node, d_an)
                self.assertLessEqual(d_an, 1e-5, msg=f"auto vs node diff {d_an:.3e} on {c['id']}")

            if cpu_runner is not None:
                r_cpu = cpu_runner.estimate(c["rgb"])
                self.assertEqual((r_cpu["accepted"], r_cpu["bpm"], r_cpu["reason"]), (r_node["accepted"], r_node["bpm"], r_node["reason"]))
                if r_cpu["wave"] is not None and r_node["wave"] is not None:
                    self.assertLessEqual(_max_abs_diff(r_cpu["wave"], r_node["wave"]), 1e-5)

            if c["id"] in py_subset_ids:
                r_py = py_runner.estimate(c["rgb"])
                self.assertEqual((r_py["accepted"], r_py["bpm"], r_py["reason"]), (r_node["accepted"], r_node["bpm"], r_node["reason"]))
                if r_py["wave"] is not None and r_node["wave"] is not None:
                    d_pn = _max_abs_diff(r_py["wave"], r_node["wave"])
                    max_diff_py_node = max(max_diff_py_node, d_pn)
                    self.assertLessEqual(d_pn, 1e-5, msg=f"py vs node diff {d_pn:.3e} on {c['id']}")

        self.assertGreater(accepted_count, 0)
        self.assertGreater(rejected_count, 0)
        self.assertLessEqual(max_diff_auto_node, 1e-5)
        self.assertLessEqual(max_diff_py_node, 1e-5)

    def test_13_full_30_case_adversarial_suite_zero_canary_drift(self) -> None:
        report = _run_30_case_adversarial(self.bundle, self.manifest, self.bin_bytes, self.pulse_rgb)
        self.assertEqual(report["total_cases"], 30)
        self.assertTrue(report["pass"], msg=f"Adversarial failures: {[c for c in report['cases'] if not c['pass']]}")
        self.assertTrue(report["all_canary_zero_drift"])

    def test_14_zero_dependency_pure_python_fallback_when_mlx_absent(self) -> None:
        tmp_root = os.environ.get("TMPDIR")
        if tmp_root:
            Path(tmp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="macpulse_conv1d_fallback_", dir=tmp_root) as td:
            cp = Path(td) / "canary.json"
            cp.write_text(json.dumps(self.pulse_rgb), encoding="utf-8")
            script = f"""
import importlib.abc, json, sys
class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path, target=None):
        if fullname.split('.')[0] in ('mlx', 'numpy'):
            raise ImportError('blocked')
        return None
sys.meta_path.insert(0, _Block())
sys.path.insert(0, {str(REPO_ROOT)!r})
from macpulse.mlx_conv1d import build_synthetic_weight_bundle, create_runner, get_runtime_metadata
meta = get_runtime_metadata()
b, _, _ = build_synthetic_weight_bundle()
r = create_runner(b, backend='auto')
res = r.estimate(json.load(open({str(cp)!r}, encoding='utf-8')))
print(json.dumps({{'meta': meta, 'info': r.info(), 'bpm': res['bpm'], 'accepted': res['accepted'], 'wave': res['wave']}}))
"""
            proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True)
            out = json.loads(proc.stdout)
        self.assertFalse(out["meta"]["mlx_available"])
        self.assertFalse(out["info"]["mlx_available"])
        self.assertEqual(out["info"]["backend"], "pure_python_float32")
        self.assertTrue(out["accepted"])
        ref = create_runner(self.bundle, backend="auto").estimate(self.pulse_rgb)
        self.assertEqual(out["bpm"], ref["bpm"])
        self.assertLessEqual(_max_abs_diff(out["wave"], ref["wave"]), 1e-5)

    def test_15_mlx_metal_error_and_nonfinite_output_trigger_cpu_fallback(self) -> None:
        if not MLX_AVAILABLE:
            self.skipTest("MLX not installed")
        import mlx.core as mx  # type: ignore

        # Case A: Metal kernel exception triggers fail-closed CPU fallback
        runner = MLXTemporalConv1DRunner(self.bundle, device="gpu")
        orig_forward = runner._forward_on_device
        calls = {"gpu": 0, "cpu": 0}

        def _injected_err(x_host: Any, dev: Any) -> Any:
            if dev == mx.gpu:
                calls["gpu"] += 1
                raise RuntimeError("simulated Metal kernel fault")
            calls["cpu"] += 1
            return orig_forward(x_host, dev)

        runner._forward_on_device = _injected_err  # type: ignore[method-assign]
        res = runner.estimate(self.pulse_rgb)
        self.assertTrue(res["accepted"])
        self.assertTrue(runner.fallback_used)
        self.assertEqual(runner.backend, "mlx_cpu_float32")
        self.assertIn("metal_forward_error", runner.fallback_reason or "")
        self.assertEqual(calls["gpu"], 1)
        self.assertEqual(calls["cpu"], 1)

        # Case B: Non-finite Metal output triggers fail-closed CPU fallback
        runner2 = MLXTemporalConv1DRunner(self.bundle, device="gpu")
        orig_forward2 = runner2._forward_on_device

        def _injected_nan(x_host: Any, dev: Any) -> Any:
            if dev == mx.gpu:
                return [float("nan")] * WINDOW_SAMPLES
            return orig_forward2(x_host, dev)

        runner2._forward_on_device = _injected_nan  # type: ignore[method-assign]
        res2 = runner2.estimate(self.pulse_rgb)
        self.assertTrue(res2["accepted"])
        self.assertTrue(runner2.fallback_used)
        self.assertEqual(runner2.backend, "mlx_cpu_float32")
        self.assertEqual(runner2.fallback_reason, "metal_non_finite_score")

    def test_16_repeated_identical_windows_zero_drift(self) -> None:
        runner = create_runner(self.bundle, backend="auto")
        first = runner.estimate(self.pulse_rgb)
        self.assertIsNotNone(first["wave"])
        repeats = 25 if MLX_AVAILABLE else 5
        for _ in range(repeats):
            cur = runner.estimate(self.pulse_rgb)
            self.assertEqual(cur["bpm"], first["bpm"])
            self.assertEqual(_max_abs_diff(first["wave"], cur["wave"]), 0.0)

    def test_17_runtime_metadata_and_disk_bundle_roundtrip(self) -> None:
        meta = get_runtime_metadata()
        self.assertEqual(meta["locked_dtype"], "float32")
        self.assertIn(meta["default_backend"], ("mlx_metal_float32", "mlx_cpu_float32", "pure_python_float32"))
        self.assertIsInstance(meta["mlx_available"], bool)

        tmp_root = os.environ.get("TMPDIR")
        if tmp_root:
            Path(tmp_root).mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="macpulse_conv1d_disk_", dir=tmp_root) as td:
            mp = Path(td) / "manifest.json"
            bp = Path(td) / "weights.bin"
            mp.write_text(json.dumps(self.manifest), encoding="utf-8")
            bp.write_bytes(self.bin_bytes)
            loaded = load_weight_bundle(mp, strict_architecture_shapes=True)
            self.assertEqual(loaded.weights_sha256, self.bundle.weights_sha256)
            self.assertEqual(loaded.total_params, EXPECTED_TOTAL_PARAMS)
            runner = create_runner(loaded, backend="auto")
            runner.clear_cache()
            res = runner.estimate(self.pulse_rgb)
            self.assertTrue(res["accepted"])


if __name__ == "__main__":
    unittest.main()
