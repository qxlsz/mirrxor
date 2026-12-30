"""Cross-language Python (1b43878) vs pure-JS (jaw_veto.mjs) parity & performance verifier.

Pure Python 3 standard library + single-threaded Node subprocess.
Verifies:
- P1: 275/275 (100.0%) decision parity on p0_p1_guarded AND 1,375/1,375 across all 5 policies,
      PLUS 38 adversarial edge-case vectors (NaN/Inf, zero IOD, missing/occluded cheek traces,
      0.94-2.17 Hz Po et al. chewing sweep, harmonic & round-half-even collisions, simultaneous
      brow furrow + jaw motion, head turns, occlusion, flat/out-of-band/edge signals).
- P2: <= 1e-6 max absolute scalar diff across all unrounded spectral veto scores, kinematic &
      jaw-PSD ratios, pos_trace, and 0 BPM diff on all accepted/fallback BPM estimates.
- P3: Browser-pure ESM bundle size (< 15 KB), zero node:* / audio imports, single-threaded Node
      median & p95 latency (< 0.5 ms median per 20 s window).
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from experiments.jaw_veto.scenarios import SCENARIOS, generate_trial
from experiments.jaw_veto.veto import (
    FPS,
    POLICIES,
    ROI_NAMES,
    WINDOW_FRAMES,
    KinematicsWindow,
    ROIWindow,
    evaluate_precomputed,
    pos_trace,
    precompute_window,
)

SCALAR_TOL = 1e-6

_ROI_SUMMARY_KEYS = (
    "bpm_cand", "amp", "common", "peak_phase",
    "support", "mass", "margin", "outside_band", "peak_score",
)
_KIN_SCALAR_KEYS = (
    "jaw_rms", "jaw_cardiac_rms", "jaw_chew_conc", "jaw_chew_prom",
    "jaw_chew_bpm", "jaw_peak_bpm", "jaw_peak_conc", "jaw_peak_prom",
    "mar_rms", "mar_cardiac_rms", "mar_chew_conc", "mar_chew_prom",
    "mar_chew_bpm", "mar_peak_bpm", "mar_peak_conc", "mar_peak_prom",
    "lip_strain_rms", "lip_strain_mean_abs",
    "brow_rms", "brow_cardiac_rms", "brow_p95_dev",
    "yaw_p90_abs", "pitch_p90_abs", "ang_vel_p90",
    "pose_cardiac_rms", "pose_peak_bpm", "pose_peak_conc", "pose_peak_prom",
    "forehead_skin_p10", "cheek_skin_p10", "cheek_vs_forehead_ratio",
)


def _map_webapp_mode(mode: str) -> str:
    if mode in ("full_4roi", "legacy_3roi"):
        return "normal_3roi"
    if mode == "upper_forehead_fallback":
        return "forehead_fallback"
    return "abstain"


def _encode_val(v: Any) -> Any:
    if isinstance(v, float):
        if math.isnan(v):
            return "__NaN__"
        if math.isinf(v):
            return "__Inf__" if v > 0 else "__NegInf__"
        return v
    if isinstance(v, (list, tuple)):
        return [_encode_val(x) for x in v]
    if isinstance(v, dict):
        return {k: _encode_val(val) for k, val in v.items()}
    return v


def _serialize_window(rois: ROIWindow, kin: KinematicsWindow) -> Dict[str, Any]:
    return {
        "rois": {
            "glabella": _encode_val(rois.glabella),
            "medial_forehead": _encode_val(rois.medial_forehead),
            "left_malar": _encode_val(rois.left_malar),
            "right_malar": _encode_val(rois.right_malar),
        },
        "kin": {
            "d_jaw": _encode_val(kin.d_jaw),
            "mar": _encode_val(kin.mar),
            "lip_strain": _encode_val(kin.lip_strain),
            "brow_height": _encode_val(kin.brow_height),
            "yaw_deg": _encode_val(kin.yaw_deg),
            "pitch_deg": _encode_val(kin.pitch_deg),
            "forehead_skin_frac": _encode_val(kin.forehead_skin_frac),
            "cheek_skin_frac": _encode_val(kin.cheek_skin_frac),
        },
    }


def _clone_kin(kin: KinematicsWindow, **overrides: Any) -> KinematicsWindow:
    kwargs = {
        "d_jaw": kin.d_jaw,
        "mar": kin.mar,
        "lip_strain": kin.lip_strain,
        "brow_height": kin.brow_height,
        "yaw_deg": kin.yaw_deg,
        "pitch_deg": kin.pitch_deg,
        "forehead_skin_frac": kin.forehead_skin_frac,
        "cheek_skin_frac": kin.cheek_skin_frac,
    }
    kwargs.update(overrides)
    return KinematicsWindow(**kwargs)


def _clone_rois(rois: ROIWindow, **overrides: Any) -> ROIWindow:
    kwargs = {
        "glabella": rois.glabella,
        "medial_forehead": rois.medial_forehead,
        "left_malar": rois.left_malar,
        "right_malar": rois.right_malar,
    }
    kwargs.update(overrides)
    return ROIWindow(**kwargs)


def _synth_bvp_roi(bpm: float, amp: float = 0.006, s0: Tuple[float, float, float] = (165.0, 128.0, 102.0)) -> Tuple[Tuple[float, float, float], ...]:
    f = bpm / 60.0
    out = []
    for i in range(WINDOW_FRAMES):
        t = i / FPS
        w = amp * math.sin(2.0 * math.pi * f * t + 0.3)
        amb = 0.0025 * math.sin(2.0 * math.pi * 0.22 * t)
        g = 1.0 + amb
        out.append((
            s0[0] * (g + w * 0.33),
            s0[1] * (g + w * 0.77),
            s0[2] * (g + w * 0.54),
        ))
    return tuple(out)


def _synth_shadow_roi(bpm: float, amp: float, s0: Tuple[float, float, float] = (165.0, 128.0, 102.0)) -> Tuple[Tuple[float, float, float], ...]:
    f = bpm / 60.0
    out = []
    for i in range(WINDOW_FRAMES):
        t = i / FPS
        w = amp * math.sin(2.0 * math.pi * f * t)
        out.append((s0[0] * (1.0 - 0.38 * w), s0[1] * (1.0 + 0.72 * w), s0[2] * (1.0 + 0.20 * w)))
    return tuple(out)


def build_edge_cases() -> List[Tuple[str, ROIWindow, KinematicsWindow, Optional[Dict[str, Any]]]]:
    """Build 38 adversarial edge-case vectors (exceeding >= 30 P1 requirement)."""
    rest = generate_trial("S01_silent_rest", 0)
    speech = generate_trial("S03_casual_nonrhythmic_speech", 0)
    chew = generate_trial("A01_rhythmic_chewing_decoy", 0)
    frown = generate_trial("G01_brow_furrow_frown", 0)
    cases: List[Tuple[str, ROIWindow, KinematicsWindow, Optional[Dict[str, Any]]]] = []

    def mut1d(seq, idx, val):
        arr = list(seq)
        arr[idx] = val
        return tuple(arr)

    def mut_rgb(seq, idx, chan, val):
        arr = [list(p) for p in seq]
        arr[idx][chan] = val
        return tuple(tuple(p) for p in arr)

    # 1-11: NaN / +Inf / -Inf in landmarks and RGB traces
    cases.append(("edge_01_nan_d_jaw", rest.rois, _clone_kin(rest.kin, d_jaw=mut1d(rest.kin.d_jaw, 10, float("nan"))), None))
    cases.append(("edge_02_inf_d_jaw", rest.rois, _clone_kin(rest.kin, d_jaw=mut1d(rest.kin.d_jaw, 300, float("inf"))), None))
    cases.append(("edge_03_neginf_mar", rest.rois, _clone_kin(rest.kin, mar=mut1d(rest.kin.mar, 0, float("-inf"))), None))
    cases.append(("edge_04_nan_brow_height", rest.rois, _clone_kin(rest.kin, brow_height=mut1d(rest.kin.brow_height, 599, float("nan"))), None))
    cases.append(("edge_05_inf_yaw_deg", rest.rois, _clone_kin(rest.kin, yaw_deg=mut1d(rest.kin.yaw_deg, 123, float("inf"))), None))
    cases.append(("edge_06_nan_pitch_deg", rest.rois, _clone_kin(rest.kin, pitch_deg=mut1d(rest.kin.pitch_deg, 50, float("nan"))), None))
    cases.append(("edge_07_nan_forehead_skin", rest.rois, _clone_kin(rest.kin, forehead_skin_frac=mut1d(rest.kin.forehead_skin_frac, 200, float("nan"))), None))
    cases.append(("edge_08_nan_cheek_skin", rest.rois, _clone_kin(rest.kin, cheek_skin_frac=mut1d(rest.kin.cheek_skin_frac, 400, float("nan"))), None))
    cases.append(("edge_09_nan_glabella_rgb", _clone_rois(rest.rois, glabella=mut_rgb(rest.rois.glabella, 15, 1, float("nan"))), rest.kin, None))
    cases.append(("edge_10_inf_left_malar_rgb", _clone_rois(rest.rois, left_malar=mut_rgb(rest.rois.left_malar, 25, 0, float("inf"))), rest.kin, None))
    cases.append(("edge_11_neginf_right_malar_rgb", _clone_rois(rest.rois, right_malar=mut_rgb(rest.rois.right_malar, 55, 2, float("-inf"))), rest.kin, None))

    # 12-14: Zero / sub-epsilon interocular distance and mouth width via landmark helpers
    cases.append((
        "edge_12_zero_iod_landmark",
        rest.rois,
        _clone_kin(rest.kin, d_jaw=mut1d(rest.kin.d_jaw, 42, float("nan"))),
        {"helper": "zero_iod", "idx": 42, "pts": [{"x": 0.5, "y": 0.8}, {"x": 0.5, "y": 0.4}, {"x": 0.45, "y": 0.4}, {"x": 0.45, "y": 0.4}]},
    ))
    cases.append((
        "edge_13_subeps_iod_landmark",
        rest.rois,
        _clone_kin(rest.kin, d_jaw=mut1d(rest.kin.d_jaw, 100, float("nan"))),
        {"helper": "zero_iod", "idx": 100, "pts": [{"x": 0.5, "y": 0.8}, {"x": 0.5, "y": 0.4}, {"x": 0.45, "y": 0.4}, {"x": 0.45 + 1e-12, "y": 0.4}]},
    ))
    cases.append((
        "edge_14_zero_mouth_width_mar",
        rest.rois,
        _clone_kin(rest.kin, mar=mut1d(rest.kin.mar, 88, float("nan"))),
        {"helper": "zero_mar", "idx": 88, "pts": [{"x": 0.5, "y": 0.6}, {"x": 0.5, "y": 0.65}, {"x": 0.5, "y": 0.62}, {"x": 0.5, "y": 0.62}]},
    ))

    # 15-18: Missing / short / empty / overlong / occluded cheek traces
    cases.append(("edge_15_short_left_malar", _clone_rois(rest.rois, left_malar=rest.rois.left_malar[:100]), rest.kin, None))
    cases.append(("edge_16_empty_right_malar", _clone_rois(rest.rois, right_malar=()), rest.kin, None))
    cases.append(("edge_17_overlong_glabella", _clone_rois(rest.rois, glabella=rest.rois.glabella + (rest.rois.glabella[0],)), rest.kin, None))
    flat_cheek = tuple((120.0, 100.0, 85.0) for _ in range(WINDOW_FRAMES))
    cases.append((
        "edge_18_occluded_zero_skin_cheeks_fallback",
        _clone_rois(rest.rois, left_malar=flat_cheek, right_malar=flat_cheek),
        _clone_kin(rest.kin, cheek_skin_frac=tuple(0.0 for _ in range(WINDOW_FRAMES))),
        None,
    ))

    # 19-25: Po et al. 0.94-2.17 Hz chewing sweep + 0.85/2.30 Hz chewing band boundaries
    for idx_c, f_hz in enumerate((0.94, 1.10, 1.55, 1.95, 2.17, 0.85, 2.30), start=19):
        jaw_seq = tuple(rest.kin.d_jaw[i] + 0.045 * math.sin(2.0 * math.pi * f_hz * (i / FPS)) for i in range(WINDOW_FRAMES))
        mar_seq = tuple(rest.kin.mar[i] + 0.040 * math.sin(2.0 * math.pi * f_hz * (i / FPS)) for i in range(WINDOW_FRAMES))
        opt_bpm = round(f_hz * 60.0)
        sh_fh = _synth_shadow_roi(opt_bpm, 0.011)
        sh_ch = _synth_shadow_roi(opt_bpm, 0.017)
        cases.append((
            f"edge_{idx_c:02d}_chew_{int(round(f_hz * 100))}chz",
            ROIWindow(glabella=sh_fh, medial_forehead=sh_fh, left_malar=sh_ch, right_malar=sh_ch),
            _clone_kin(rest.kin, d_jaw=jaw_seq, mar=mar_seq),
            None,
        ))

    # 26-29: Harmonic (2x, 0.5x) and round-half-to-even boundary (85 -> 42.5 -> 42, 87 -> 43.5 -> 44) collisions
    def _harm_case(name: str, f_jaw_bpm: float, f_opt_bpm: float):
        f_j = f_jaw_bpm / 60.0
        jaw_seq = tuple(rest.kin.d_jaw[i] + 0.04 * math.sin(2.0 * math.pi * f_j * (i / FPS)) for i in range(WINDOW_FRAMES))
        mar_seq = tuple(rest.kin.mar[i] + 0.04 * math.sin(2.0 * math.pi * f_j * (i / FPS)) for i in range(WINDOW_FRAMES))
        sh_fh = _synth_shadow_roi(f_opt_bpm, 0.014)
        sh_ch = _synth_shadow_roi(f_opt_bpm, 0.018)
        cases.append((
            name,
            ROIWindow(glabella=sh_fh, medial_forehead=sh_fh, left_malar=sh_ch, right_malar=sh_ch),
            _clone_kin(rest.kin, d_jaw=jaw_seq, mar=mar_seq),
            None,
        ))

    _harm_case("edge_26_jaw_2x_harmonic_46_92", 46.0, 92.0)
    _harm_case("edge_27_jaw_half_harmonic_160_80", 160.0, 80.0)
    _harm_case("edge_28_round_half_even_85_to_42", 42.0, 85.0)
    _harm_case("edge_29_round_half_even_87_to_44", 44.0, 87.0)

    # 30-34: Simultaneous brow furrow + jaw motion & multi-guardrail stacks
    cases.append((
        "edge_30_simul_brow_furrow_plus_chewing",
        chew.rois,
        _clone_kin(chew.kin, brow_height=frown.kin.brow_height),
        None,
    ))
    cases.append((
        "edge_31_simul_brow_furrow_plus_speech",
        speech.rois,
        _clone_kin(speech.kin, brow_height=frown.kin.brow_height),
        None,
    ))
    cases.append((
        "edge_32_simul_brow_speech_yaw_occlusion",
        speech.rois,
        _clone_kin(
            speech.kin,
            brow_height=frown.kin.brow_height,
            yaw_deg=tuple(26.0 for _ in range(WINDOW_FRAMES)),
            forehead_skin_frac=tuple(0.72 for _ in range(WINDOW_FRAMES)),
        ),
        None,
    ))
    cases.append((
        "edge_33_calm_rest_severe_brow_furrow",
        rest.rois,
        _clone_kin(rest.kin, brow_height=tuple(0.32 + 0.035 * math.sin(2.0 * math.pi * 1.4 * (i / FPS)) for i in range(WINDOW_FRAMES))),
        None,
    ))
    cases.append((
        "edge_34_calm_rest_forehead_occluded",
        rest.rois,
        _clone_kin(rest.kin, forehead_skin_frac=tuple(0.65 for _ in range(WINDOW_FRAMES))),
        None,
    ))

    # 35-38: Static pitch turn, flat RGB, outside-band optical, edge BPM
    cases.append((
        "edge_35_static_pitch_27deg",
        rest.rois,
        _clone_kin(rest.kin, pitch_deg=tuple(27.0 for _ in range(WINDOW_FRAMES))),
        None,
    ))
    flat_all = tuple((150.0, 120.0, 95.0) for _ in range(WINDOW_FRAMES))
    cases.append((
        "edge_36_flat_constant_rgb",
        ROIWindow(glabella=flat_all, medial_forehead=flat_all, left_malar=flat_all, right_malar=flat_all),
        rest.kin,
        None,
    ))
    oob_roi = _synth_bvp_roi(34.0, amp=0.015)
    cases.append((
        "edge_37_outside_band_34bpm",
        ROIWindow(glabella=oob_roi, medial_forehead=oob_roi, left_malar=oob_roi, right_malar=oob_roi),
        rest.kin,
        None,
    ))
    edge_roi = _synth_bvp_roi(50.0, amp=0.010)
    cases.append((
        "edge_38_edge_bpm_50",
        ROIWindow(glabella=edge_roi, medial_forehead=edge_roi, left_malar=edge_roi, right_malar=edge_roi),
        rest.kin,
        None,
    ))

    return cases


_NODE_RUNNER_JS = r"""
import fs from "node:fs";
import readline from "node:readline";
import { performance } from "node:perf_hooks";
import {
  POLICIES,
  computeMouthAspectRatio,
  evaluatePolicy,
  evaluatePrecomputed,
  normalizeJawDistance,
  posTrace,
  precomputeWindow,
} from "./jaw_veto.mjs";

function decodeVal(v) {
  if (v === "__NaN__") return NaN;
  if (v === "__Inf__") return Infinity;
  if (v === "__NegInf__") return -Infinity;
  if (Array.isArray(v)) return v.map(decodeVal);
  if (v && typeof v === "object") {
    const out = {};
    for (const k of Object.keys(v)) out[k] = decodeVal(v[k]);
    return out;
  }
  return v;
}

const ROI_SUMMARY_KEYS = [
  "bpm_cand", "amp", "common", "peak_phase",
  "support", "mass", "margin", "outside_band", "peak_score",
];
const KIN_SCALAR_KEYS = [
  "jaw_rms", "jaw_cardiac_rms", "jaw_chew_conc", "jaw_chew_prom",
  "jaw_chew_bpm", "jaw_peak_bpm", "jaw_peak_conc", "jaw_peak_prom",
  "mar_rms", "mar_cardiac_rms", "mar_chew_conc", "mar_chew_prom",
  "mar_chew_bpm", "mar_peak_bpm", "mar_peak_conc", "mar_peak_prom",
  "lip_strain_rms", "lip_strain_mean_abs",
  "brow_rms", "brow_cardiac_rms", "brow_p95_dev",
  "yaw_p90_abs", "pitch_p90_abs", "ang_vel_p90",
  "pose_cardiac_rms", "pose_peak_bpm", "pose_peak_conc", "pose_peak_prom",
  "forehead_skin_p10", "cheek_skin_p10", "cheek_vs_forehead_ratio",
];

function pick(obj, keys) {
  if (!obj) return null;
  const out = {};
  for (const k of keys) out[k] = obj[k];
  return out;
}

function pct(arr, q) {
  const s = [...arr].sort((a, b) => a - b);
  const idx = (q / 100) * (s.length - 1);
  const lo = Math.floor(idx), hi = Math.min(s.length - 1, lo + 1);
  return s[lo] * (1 - (idx - lo)) + s[hi] * (idx - lo);
}

const inputPath = process.argv[2];
const outputPath = process.argv[3];
const summaryPath = process.argv[4];

const rl = readline.createInterface({
  input: fs.createReadStream(inputPath, { encoding: "utf8" }),
  crlfDelay: Infinity,
});
const outFd = fs.openSync(outputPath, "w");

const p01LatMs = [];
const fullPreLatMs = [];
let warmed = false;

for await (const line of rl) {
  if (!line) continue;
  const rec = decodeVal(JSON.parse(line));

  if (!warmed && rec.kind === "trial") {
    for (let w = 0; w < 120; w++) {
      evaluatePolicy(rec.rois, rec.kin, "p0_p1_guarded");
      precomputeWindow(rec.rois, rec.kin, { includeLegacy: true });
    }
    warmed = true;
  }

  if (rec.meta && rec.meta.helper === "zero_iod") {
    const [a, b, c, d] = rec.meta.pts;
    rec.kin.d_jaw[rec.meta.idx] = normalizeJawDistance(a, b, c, d);
  } else if (rec.meta && rec.meta.helper === "zero_mar") {
    const [a, b, c, d] = rec.meta.pts;
    rec.kin.mar[rec.meta.idx] = computeMouthAspectRatio(a, b, c, d);
  }

  let t0 = performance.now();
  const p01Direct = evaluatePolicy(rec.rois, rec.kin, "p0_p1_guarded");
  const dtP01 = performance.now() - t0;

  t0 = performance.now();
  const pre = precomputeWindow(rec.rois, rec.kin, { includeLegacy: true });
  const dtFullPre = performance.now() - t0;

  if (rec.kind === "trial") {
    p01LatMs.push(dtP01);
    fullPreLatMs.push(dtFullPre);
  }

  const results = {};
  for (const pol of POLICIES) {
    results[pol] = evaluatePrecomputed(pre, pol);
  }
  const posCheck = rec.check_pos ? Array.from(posTrace(rec.rois.left_malar)) : null;

  fs.writeSync(outFd, JSON.stringify({
    id: rec.id,
    kind: rec.kind,
    valid: pre.valid,
    p01_direct: p01Direct,
    results,
    scalars: pre.valid ? {
      legacy_3roi: pick(pre.legacy_3roi, ROI_SUMMARY_KEYS),
      full_4roi: pick(pre.full_4roi, ROI_SUMMARY_KEYS),
      upper_2roi: pick(pre.upper_2roi, ROI_SUMMARY_KEYS),
      kin: pick(pre.kin, KIN_SCALAR_KEYS),
    } : null,
    pos_check: posCheck,
  }) + "\n");
}
fs.closeSync(outFd);

const summary = {
  n_trials_timed: p01LatMs.length,
  p01_latency_ms: {
    median: pct(p01LatMs, 50),
    p95: pct(p01LatMs, 95),
    p99: pct(p01LatMs, 99),
    max: Math.max(...p01LatMs),
    mean: p01LatMs.reduce((a, b) => a + b, 0) / p01LatMs.length,
  },
  full_precompute_latency_ms: {
    median: pct(fullPreLatMs, 50),
    p95: pct(fullPreLatMs, 95),
    max: Math.max(...fullPreLatMs),
  },
};

fs.writeFileSync(summaryPath, JSON.stringify(summary));
"""


def _py_scalars(pre) -> Optional[Dict[str, Any]]:
    if not pre.valid:
        return None
    return {
        "legacy_3roi": {k: getattr(pre.legacy_3roi, k) for k in _ROI_SUMMARY_KEYS},
        "full_4roi": {k: getattr(pre.full_4roi, k) for k in _ROI_SUMMARY_KEYS},
        "upper_2roi": {k: getattr(pre.upper_2roi, k) for k in _ROI_SUMMARY_KEYS},
        "kin": {k: getattr(pre.kin, k) for k in _KIN_SCALAR_KEYS},
    }


def run_parity_verification(seeds_per_scenario: int = 25) -> Dict[str, Any]:
    t_start = time.perf_counter()
    pkg_dir = Path(__file__).resolve().parent
    tmp_dir = Path(os.environ.get("TMPDIR", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/jaw-veto-js-parity"))
    tmp_dir.mkdir(parents=True, exist_ok=True)

    in_path = tmp_dir / "parity_inputs.ndjson"
    out_path = tmp_dir / "parity_outputs.ndjson"
    summary_path = tmp_dir / "parity_summary.json"
    runner_path = pkg_dir / "_tmp_parity_runner.mjs"

    py_records: Dict[str, Dict[str, Any]] = {}
    trial_count = 0

    # Stream serialized inputs directly to disk to keep peak RSS minimal (< 100 MB)
    with in_path.open("w", encoding="utf-8") as fh:
        for spec in SCENARIOS:
            for seed in range(seeds_per_scenario):
                tr = generate_trial(spec.scenario_id, seed)
                rec_id = f"{spec.scenario_id}__seed{seed:02d}"
                pre = precompute_window(tr.rois, tr.kin)
                py_res = {pol: evaluate_precomputed(pre, pol) for pol in POLICIES}
                check_pos = (seed == 0)
                py_records[rec_id] = {
                    "kind": "trial",
                    "valid": pre.valid,
                    "results": py_res,
                    "scalars": _py_scalars(pre),
                    "pos_check": pos_trace(tr.rois.left_malar) if check_pos else None,
                }
                payload = _serialize_window(tr.rois, tr.kin)
                payload["id"] = rec_id
                payload["kind"] = "trial"
                payload["check_pos"] = check_pos
                fh.write(json.dumps(payload, separators=(",", ":")) + "\n")
                trial_count += 1

        edge_cases = build_edge_cases()
        for edge_id, rois, kin, meta in edge_cases:
            pre = precompute_window(rois, kin)
            py_res = {pol: evaluate_precomputed(pre, pol) for pol in POLICIES}
            py_records[edge_id] = {
                "kind": "edge",
                "valid": pre.valid,
                "results": py_res,
                "scalars": _py_scalars(pre),
                "pos_check": None,
            }
            payload = _serialize_window(rois, kin)
            payload["id"] = edge_id
            payload["kind"] = "edge"
            payload["meta"] = meta
            payload["check_pos"] = False
            fh.write(json.dumps(payload, separators=(",", ":")) + "\n")

    # Run Node runner strictly single-threaded
    runner_path.write_text(_NODE_RUNNER_JS, encoding="utf-8")
    try:
        subprocess.run(
            ["node", str(runner_path), str(in_path), str(out_path), str(summary_path)],
            cwd=str(pkg_dir),
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        if runner_path.exists():
            runner_path.unlink()

    timing = json.loads(summary_path.read_text(encoding="utf-8"))

    # Stream output NDJSON line-by-line and compare every decision, mode, reason, BPM, and scalar
    trial_p01_matches = 0
    trial_all_pol_matches = 0
    trial_all_pol_total = 0
    edge_p01_matches = 0
    edge_all_pol_matches = 0
    edge_all_pol_total = 0

    max_scalar_diff = 0.0
    max_scalar_info = ""
    max_diag_diff = 0.0
    max_pos_diff = 0.0
    max_bpm_diff = 0
    mismatches: List[str] = []

    with out_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            jrec = json.loads(line)
            rid = jrec["id"]
            prec = py_records[rid]
            is_trial = (prec["kind"] == "trial")

            if jrec["valid"] != prec["valid"]:
                mismatches.append(f"{rid}: valid py={prec['valid']} js={jrec['valid']}")

            if jrec["p01_direct"] != jrec["results"]["p0_p1_guarded"]:
                mismatches.append(f"{rid}: JS evaluatePolicy diverged from evaluatePrecomputed on p0_p1_guarded")

            for pol in POLICIES:
                pr = prec["results"][pol]
                jr = jrec["results"][pol]
                py_reasons = list(pr.reasons)
                py_webapp = _map_webapp_mode(pr.mode)
                ok = (
                    jr["accepted"] == pr.accepted
                    and jr["bpm"] == pr.bpm
                    and jr["mode"] == pr.mode
                    and jr["webappMode"] == py_webapp
                    and jr["reasons"] == py_reasons
                )
                if pr.bpm is not None and jr["bpm"] is not None:
                    max_bpm_diff = max(max_bpm_diff, abs(pr.bpm - jr["bpm"]))
                if is_trial:
                    trial_all_pol_total += 1
                    if ok:
                        trial_all_pol_matches += 1
                    if pol == "p0_p1_guarded" and ok:
                        trial_p01_matches += 1
                else:
                    edge_all_pol_total += 1
                    if ok:
                        edge_all_pol_matches += 1
                    if pol == "p0_p1_guarded" and ok:
                        edge_p01_matches += 1
                if not ok:
                    mismatches.append(
                        f"{rid} [{pol}]: py=(acc={pr.accepted}, bpm={pr.bpm}, mode={pr.mode}, reasons={py_reasons}) "
                        f"js=(acc={jr['accepted']}, bpm={jr['bpm']}, mode={jr['mode']}, webapp={jr['webappMode']}, reasons={jr['reasons']})"
                    )

                for dk, dv in pr.diagnostics.items():
                    jv = jr["diagnostics"].get(dk)
                    if jv is None:
                        mismatches.append(f"{rid} [{pol}]: missing diag key {dk}")
                    else:
                        max_diag_diff = max(max_diag_diff, abs(float(dv) - float(jv)))

            if prec["valid"] and jrec["valid"]:
                for section in ("legacy_3roi", "full_4roi", "upper_2roi", "kin"):
                    ps = prec["scalars"][section]
                    js = jrec["scalars"][section]
                    for k, pv in ps.items():
                        jv = js[k]
                        if isinstance(pv, bool):
                            if pv != jv:
                                mismatches.append(f"{rid}.{section}.{k}: bool py={pv} js={jv}")
                        else:
                            diff = abs(float(pv) - float(jv))
                            if diff > max_scalar_diff:
                                max_scalar_diff = diff
                                max_scalar_info = f"{rid}.{section}.{k} (py={pv}, js={jv})"

            if prec["pos_check"] is not None and jrec["pos_check"] is not None:
                for a, b in zip(prec["pos_check"], jrec["pos_check"]):
                    d = abs(a - b)
                    if d > max_pos_diff:
                        max_pos_diff = d

    # Check bundle size & static browser-purity
    mjs_path = pkg_dir / "jaw_veto.mjs"
    mjs_bytes = mjs_path.stat().st_size
    mjs_src = mjs_path.read_text(encoding="utf-8")
    forbidden_tokens = (
        "node:", "require(", "process.", "AudioContext", "webkitAudioContext",
        "getUserMedia", "MediaDevices", "MediaRecorder", "audioWorklet",
    )
    found_forbidden = [tok for tok in forbidden_tokens if tok in mjs_src]

    wall_s = time.perf_counter() - t_start
    p1_pass = (
        trial_p01_matches == trial_count
        and trial_all_pol_matches == trial_all_pol_total
        and edge_p01_matches == len(edge_cases)
        and edge_all_pol_matches == edge_all_pol_total
        and len(edge_cases) >= 30
        and len(mismatches) == 0
    )
    p2_pass = (max_scalar_diff <= SCALAR_TOL and max_pos_diff <= SCALAR_TOL and max_bpm_diff == 0)
    p3_pass = (
        mjs_bytes < 15000
        and len(found_forbidden) == 0
        and timing["p01_latency_ms"]["median"] < 0.5
    )

    report = {
        "trials_checked": trial_count,
        "edge_cases_checked": len(edge_cases),
        "p1_decision_parity": {
            "passed": p1_pass,
            "trial_p01_matches": f"{trial_p01_matches}/{trial_count}",
            "trial_all_policies_matches": f"{trial_all_pol_matches}/{trial_all_pol_total}",
            "edge_p01_matches": f"{edge_p01_matches}/{len(edge_cases)}",
            "edge_all_policies_matches": f"{edge_all_pol_matches}/{edge_all_pol_total}",
            "mismatches": mismatches[:20],
        },
        "p2_numerical_parity": {
            "passed": p2_pass,
            "tolerance": SCALAR_TOL,
            "max_unrounded_scalar_diff": max_scalar_diff,
            "max_scalar_location": max_scalar_info,
            "max_pos_trace_diff": max_pos_diff,
            "max_rounded_diag_diff": max_diag_diff,
            "max_bpm_diff": max_bpm_diff,
        },
        "p3_speed_and_size": {
            "passed": p3_pass,
            "bundle_bytes": mjs_bytes,
            "bundle_kb": round(mjs_bytes / 1024.0, 2),
            "forbidden_tokens": found_forbidden,
            "node_timing": timing,
        },
        "wall_time_s": round(wall_s, 3),
        "all_passed": p1_pass and p2_pass and p3_pass,
    }
    return report


if __name__ == "__main__":
    rep = run_parity_verification(seeds_per_scenario=25)
    print(json.dumps(rep, indent=2))
    sys.exit(0 if rep["all_passed"] else 1)
