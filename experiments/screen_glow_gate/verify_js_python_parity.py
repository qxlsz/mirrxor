"""Deterministic sequential Python-vs-Node parity verifier for CG1-CG6 (P1-P3).

Runs strictly single-threaded, one process at a time (Python writes a compact
chunk in $TMPDIR, invokes single-threaded Node to evaluate cg_gate.mjs, then
compares decisions and all scalar features to <= 1e-6).

Usage:
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 \\
    TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/screen-glow-js \\
    python3 -m experiments.screen_glow_gate.verify_js_python_parity
"""

from __future__ import annotations

import array
import json
import math
import os
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .dsp import FPS, N_FRAMES
from .gates import evaluate_cg_calibrated, evaluate_cg_verbatim, extract_observables
from .scenarios import SCENARIO_SPECS, SyntheticTrial, generate_trial

HERE = Path(__file__).resolve().parent
CG_GATE_JS = HERE / "cg_gate.mjs"
TOLERANCE = 1e-6
CHUNK_SIZE = 40

SCALAR_KEYS: Tuple[Tuple[str, str], ...] = (
    ("mu_r.0", "muR.0"), ("mu_r.1", "muR.1"), ("mu_r.2", "muR.2"),
    ("mu_g.0", "muG.0"), ("mu_g.1", "muG.1"), ("mu_g.2", "muG.2"),
    ("mu_b.0", "muB.0"), ("mu_b.1", "muB.1"), ("mu_b.2", "muB.2"),
    ("y_roi.0", "yRoi.0"), ("y_roi.1", "yRoi.1"), ("y_roi.2", "yRoi.2"),
    ("mu_min.0", "muMin.0"), ("mu_min.1", "muMin.1"), ("mu_min.2", "muMin.2"),
    ("y_face", "yFace"), ("y_bg", "yBg"),
    ("f_clip.0", "fClip.0"), ("f_clip.1", "fClip.1"), ("f_clip.2", "fClip.2"),
    ("sigma_hf_g.0", "sigmaHfG.0"), ("sigma_hf_g.1", "sigmaHfG.1"), ("sigma_hf_g.2", "sigmaHfG.2"),
    ("sigma_hf_b.0", "sigmaHfB.0"), ("sigma_hf_b.1", "sigmaHfB.1"), ("sigma_hf_b.2", "sigmaHfB.2"),
    ("rho_b", "rhoB"), ("c_rg", "cRg"), ("c_bg", "cBg"),
    ("e_bg_cardiac", "eBgCardiac"), ("r_skin_bg", "rSkinBg"),
    ("f_peak_bg_bpm", "fPeakBgBpm"), ("f_peak_skin_bpm", "fPeakSkinBpm"),
    ("kappa_bg", "kappaBg"), ("e_skin_cardiac", "eSkinCardiac"),
    ("delta_c_lr_static", "deltaCLrStatic"), ("delta_c_lr_dyn", "deltaCLrDyn"),
    ("active_pos_bpm", "activePosBpm"), ("active_pos_snr", "activePosSnr"),
    ("active_tier1_bpm", "activeTier1Bpm"), ("active_tier1_snr", "activeTier1Snr"),
)

NODE_EVAL_SCRIPT = r"""
import fs from 'node:fs';
import { evaluateCaptureGates } from './cg_gate.mjs';

const [manifestPath, binPath, outPath, benchFlag] = process.argv.slice(2);
const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
const buf = binPath && fs.existsSync(binPath) ? fs.readFileSync(binPath) : Buffer.alloc(0);
const f64 = new Float64Array(buf.buffer, buf.byteOffset, buf.byteLength >> 3);

function unpackWindow(item) {
  if (item.rawWindow !== undefined) return item.rawWindow;
  const n = item.n;
  let off = item.offset;
  const slice = () => { const s = f64.subarray(off, off + n); off += n; return s; };
  const roisMasked = [0, 1, 2].map(() => [slice(), slice(), slice()]);
  const bgPatches = [0, 1].map(() => [slice(), slice(), slice()]);
  const fClip = [0, 1, 2].map(() => slice());
  return { roisMasked, bgPatches, fClip, fps: item.fps ?? 30.0 };
}

function summarize(res) {
  return {
    accepted: res.accepted,
    bpm: res.bpm,
    snrDb: res.snrDb,
    reasons: res.reasons,
    adaptiveMode: res.adaptiveMode,
    droppedForehead: res.droppedForehead,
    uxAdvisories: res.uxAdvisories,
    invalidInput: res.invalidInput,
    invalidReason: res.invalidReason,
    gates: {
      awbStep: res.gates.awbStep.triggered,
      cg1: res.gates.cg1.triggered,
      cg2: res.gates.cg2.triggered,
      cg3: res.gates.cg3.triggered,
      cg3Tier: res.gates.cg3.tier,
      cg4: res.gates.cg4.triggered,
      cg5: res.gates.cg5.triggered,
      cg6Active: res.gates.cg6.active,
    },
    observables: res.observables,
  };
}

const results = [];
const windowsForBench = [];
for (const item of manifest) {
  const wd = unpackWindow(item);
  if (benchFlag === '1' && !item.malformed && windowsForBench.length < 20) {
    windowsForBench.push(wd);
  }
  const cal = evaluateCaptureGates(wd, { policy: 'calibrated' });
  const verb = evaluateCaptureGates(wd, { policy: 'verbatim' });
  results.push({ id: item.id, cal: summarize(cal), verb: summarize(verb) });
}

let latency = null;
if (benchFlag === '1' && windowsForBench.length > 0) {
  // Warm up V8 JIT across diverse scenarios
  for (let w = 0; w < 60; w++) evaluateCaptureGates(windowsForBench[w % windowsForBench.length]);
  const times = [];
  for (let i = 0; i < 400; i++) {
    const wd = windowsForBench[i % windowsForBench.length];
    const t0 = performance.now();
    evaluateCaptureGates(wd);
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const mean = times.reduce((a, b) => a + b, 0) / times.length;
  latency = {
    n: times.length,
    p50_ms: times[Math.floor(times.length * 0.5)],
    p95_ms: times[Math.floor(times.length * 0.95)],
    p99_ms: times[Math.floor(times.length * 0.99)],
    min_ms: times[0],
    max_ms: times[times.length - 1],
    mean_ms: mean,
  };
}

fs.writeFileSync(outPath, JSON.stringify({ results, latency }));
"""


def _get_nested(obj: Any, path: str) -> float:
    parts = path.split(".")
    cur = obj
    for p in parts:
        if isinstance(cur, dict):
            cur = cur[int(p)] if p.isdigit() else cur[p]
        elif isinstance(cur, (list, tuple)):
            cur = cur[int(p)]
        else:
            cur = getattr(cur, p)
    return float(cur)


def _synth_custom_trial(
    cid: str,
    seed: int,
    dc: Tuple[float, float, float] = (120.0, 100.0, 90.0),
    bg_dc: Tuple[float, float, float] = (70.0, 70.0, 70.0),
    hr_bpm: float = 76.0,
    bvp_amp: float = 0.004,
    noise_g: float = 0.0005,
    noise_b: float = 0.0006,
    scr_amp: float = 0.0,
    scr_bpm: float = 118.0,
    bg_scr_gain: float = 0.85,
    f_clip_vals: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    split_static: float = 0.0,
    split_dyn: float = 0.0,
    slow_bg_amp: float = 0.0,
    awb_step_at: int = -1,
    awb_step_mult: float = 1.07,
    clamp_mode: str = "normal",
) -> SyntheticTrial:
    rng = random.Random(seed)
    f_hr = hr_bpm / 60.0
    f_scr = scr_bpm / 60.0
    rois_m = []
    f_clips = []
    for r in range(3):
        rr, gg, bb = [0.0] * N_FRAMES, [0.0] * N_FRAMES, [0.0] * N_FRAMES
        fc = [f_clip_vals[r]] * N_FRAMES
        s_r = math.exp(0.5 * split_static) if r == 1 else (math.exp(-0.5 * split_static) if r == 2 else 1.0)
        s_b = math.exp(-0.5 * split_static) if r == 1 else (math.exp(0.5 * split_static) if r == 2 else 1.0)
        for t in range(N_FRAMES):
            sec = t / FPS
            if clamp_mode == "all_zero":
                rr[t] = gg[t] = bb[t] = 0.0
                continue
            if clamp_mode == "all_255":
                rr[t] = gg[t] = bb[t] = 255.0
                continue
            if clamp_mode == "rail_toggle":
                v = 255.0 if (t % 2 == 0) else 0.0
                rr[t], gg[t], bb[t] = v, 255.0 - v, v
                continue
            if clamp_mode == "negative_clamped":
                rr[t], gg[t], bb[t] = -5.0, 0.0, 0.5
                continue
            bvp = math.sin(2.0 * math.pi * f_hr * sec)
            m1 = scr_amp * math.sin(2.0 * math.pi * f_scr * sec)
            m2 = 0.55 * scr_amp * math.cos(2.0 * math.pi * f_scr * sec + 0.35)
            sd = split_dyn * math.sin(2.0 * math.pi * f_scr * sec) if r == 1 else 0.0
            step = awb_step_mult if (awb_step_at >= 0 and t >= awb_step_at) else 1.0
            vr = dc[0] * s_r * step * (1.0 - 0.35 * bvp_amp * bvp + rng.gauss(0.0, noise_g)) * (1.0 - 0.25 * m1 + 0.55 * m2 + sd)
            vg = dc[1] * (1.0 - bvp_amp * bvp + rng.gauss(0.0, noise_g)) * (1.0 + 0.65 * m1 - 0.10 * m2)
            vb = dc[2] * s_b * (1.0 - 0.50 * bvp_amp * bvp + rng.gauss(0.0, noise_b)) * (1.0 - 0.40 * m1 - 0.45 * m2 - sd)
            if clamp_mode == "clip_red_255":
                vr = 255.0
            elif clamp_mode == "clip_blue_0":
                vb = 0.0
            elif clamp_mode == "clip_green_255":
                vg = 255.0
            rr[t] = max(0.0, min(255.0, vr))
            gg[t] = max(0.0, min(255.0, vg))
            bb[t] = max(0.0, min(255.0, vb))
        rois_m.append((rr, gg, bb))
        f_clips.append(fc)

    bg_p = []
    for k in range(2):
        br, bg, bb = [0.0] * N_FRAMES, [0.0] * N_FRAMES, [0.0] * N_FRAMES
        for t in range(N_FRAMES):
            sec = t / FPS
            if clamp_mode == "all_zero":
                br[t] = bg[t] = bb[t] = 0.0
                continue
            if clamp_mode == "all_255":
                br[t] = bg[t] = bb[t] = 255.0
                continue
            m1 = scr_amp * bg_scr_gain * math.sin(2.0 * math.pi * f_scr * sec)
            m2 = 0.55 * scr_amp * bg_scr_gain * math.cos(2.0 * math.pi * f_scr * sec + 0.35)
            sl = slow_bg_amp * math.sin(2.0 * math.pi * 0.18 * sec)
            br[t] = max(0.0, min(255.0, bg_dc[0] * (1.0 - 0.25 * m1 + 0.55 * m2 + sl + rng.gauss(0.0, 0.0003))))
            bg[t] = max(0.0, min(255.0, bg_dc[1] * (1.0 + 0.65 * m1 - 0.10 * m2 - 0.3 * sl + rng.gauss(0.0, 0.0003))))
            bb[t] = max(0.0, min(255.0, bg_dc[2] * (1.0 - 0.40 * m1 - 0.45 * m2 - 0.5 * sl + rng.gauss(0.0, 0.0003))))
        bg_p.append((br, bg, bb))

    return SyntheticTrial(
        scenario_id=cid, group="ADV", seed=seed, fst_stratum="ADV",
        hr_true_bpm=hr_bpm, screen_freq_bpm=scr_bpm if scr_amp > 0 else 0.0,
        expect_dark_ux=False,
        rois_raw=(rois_m[0], rois_m[1], rois_m[2]),
        rois_masked=(rois_m[0], rois_m[1], rois_m[2]),
        f_clip=(f_clips[0], f_clips[1], f_clips[2]),
        bg_patches=(bg_p[0], bg_p[1]),
    )


def build_adversarial_suite() -> List[Dict[str, Any]]:
    """Build 60 fresh adversarial edge cases (42 finite 600-frame + 18 malformed fail-closed)."""
    cases: List[Dict[str, Any]] = []

    def add_fin(cid: str, cat: str, **kw: Any) -> None:
        trial = _synth_custom_trial(cid, seed=10000 + len(cases), **kw)
        cases.append({"id": cid, "category": cat, "malformed": False, "trial": trial})

    # 1. Clipped 0 / 255 channels & constant signals (8 finite 600-frame cases)
    add_fin("ADV_01_all_zero", "clipped_0_255", clamp_mode="all_zero")
    add_fin("ADV_02_all_255", "clipped_0_255", clamp_mode="all_255")
    add_fin("ADV_03_clip_red_255", "clipped_0_255", clamp_mode="clip_red_255")
    add_fin("ADV_04_clip_blue_0", "clipped_0_255", clamp_mode="clip_blue_0")
    add_fin("ADV_05_clip_green_255", "clipped_0_255", clamp_mode="clip_green_255")
    add_fin("ADV_06_rail_0_255_toggle", "clipped_0_255", clamp_mode="rail_toggle")
    add_fin("ADV_07_negative_clamped_to_1", "clipped_0_255", clamp_mode="negative_clamped")
    add_fin("ADV_08_flat_constant_mid", "clipped_0_255", dc=(100, 100, 100), bvp_amp=0.0, noise_g=0.0, noise_b=0.0)

    # 2. FST VI dark-room dim static XDR & CG1 fairness boundaries (10 finite cases)
    add_fin("ADV_09_fst6_xdr_welllit_low_iso", "fst6_dark_xdr", dc=(43, 36, 26), bg_dc=(12, 12, 12), noise_g=0.0010, noise_b=0.0013)
    add_fin("ADV_10_fst6_xdr_borderline_pass", "fst6_dark_xdr", dc=(36, 30, 21), bg_dc=(11, 11, 11), noise_g=0.0020, noise_b=0.0025)
    add_fin("ADV_11_fst6_xdr_joint_noise_block", "fst6_dark_xdr", dc=(42, 36, 26), bg_dc=(11, 11, 11), noise_g=0.0038, noise_b=0.0048)
    add_fin("ADV_12_fst6_hard_y_floor_block", "fst6_dark_xdr", dc=(24, 21, 15), bg_dc=(8, 8, 8), noise_g=0.0010, noise_b=0.0012)
    add_fin("ADV_13_fst6_hard_min_floor_block", "fst6_dark_xdr", dc=(40, 34, 9), bg_dc=(10, 10, 10), noise_g=0.0010, noise_b=0.0012)
    add_fin("ADV_14_fst6_cg6_yface_29_dark_ux", "fst6_dark_xdr", dc=(34, 29, 21), bg_dc=(10, 10, 10), noise_g=0.0012, noise_b=0.0015)
    add_fin("ADV_15_fst6_cg6_yface_27_below_28", "fst6_dark_xdr", dc=(31, 26.5, 20), bg_dc=(10, 10, 10), noise_g=0.0012, noise_b=0.0015)
    add_fin("ADV_16_fst6_cg3_ccm_noise_0p0062", "fst6_dark_xdr", dc=(65, 58, 45), bg_dc=(20, 20, 20), noise_g=0.0062, noise_b=0.0075)
    add_fin("ADV_17_fst6_warm_tungsten_low_b", "fst6_dark_xdr", dc=(62, 38, 16), bg_dc=(40, 40, 40), noise_g=0.0012, noise_b=0.0035)
    add_fin("ADV_18_fst6_daylight_bg_bright", "fst6_dark_xdr", dc=(52, 44, 33), bg_dc=(110, 110, 110), noise_g=0.0008, noise_b=0.0010)

    # 3. 0.5% chromatic swings & CG4 monitor-glow boundaries (10 finite cases)
    add_fin("ADV_19_0p5pct_swing_115bpm", "chromatic_swing", dc=(90, 80, 72), bg_dc=(15, 15, 15), hr_bpm=70, scr_amp=0.005, scr_bpm=115)
    add_fin("ADV_20_0p5pct_swing_55bpm", "chromatic_swing", dc=(90, 80, 72), bg_dc=(15, 15, 15), hr_bpm=95, scr_amp=0.005, scr_bpm=55)
    add_fin("ADV_21_0p5pct_swing_fst6", "chromatic_swing", dc=(42, 35, 26), bg_dc=(13, 13, 13), hr_bpm=72, scr_amp=0.005, scr_bpm=125)
    add_fin("ADV_22_0p5pct_swing_low_bg_gain", "chromatic_swing", dc=(95, 85, 76), bg_dc=(18, 18, 18), hr_bpm=74, scr_amp=0.005, scr_bpm=130, bg_scr_gain=0.65)
    add_fin("ADV_23_0p35pct_weak_swing", "chromatic_swing", dc=(100, 90, 80), bg_dc=(16, 16, 16), hr_bpm=76, scr_amp=0.0035, scr_bpm=122)
    add_fin("ADV_24_1p0pct_blindspot_edge", "chromatic_swing", dc=(85, 75, 68), bg_dc=(15, 15, 15), hr_bpm=68, scr_amp=0.010, scr_bpm=112)
    add_fin("ADV_25_2p5pct_skin_ceiling_hit", "chromatic_swing", dc=(100, 90, 80), bg_dc=(18, 18, 18), hr_bpm=75, scr_amp=0.025, scr_bpm=120, bg_scr_gain=0.0)
    add_fin("ADV_26_cheek_glare_subsat_hit", "chromatic_swing", dc=(100, 90, 80), bg_dc=(18, 18, 18), hr_bpm=75, scr_amp=0.014, scr_bpm=122, bg_scr_gain=0.0, f_clip_vals=(0.02, 0.14, 0.14))
    add_fin("ADV_27_slow_bg_drift_0p18hz", "chromatic_swing", dc=(120, 105, 92), bg_dc=(90, 90, 90), hr_bpm=78, slow_bg_amp=0.03)
    add_fin("ADV_28_peak_match_same_freq", "chromatic_swing", dc=(100, 90, 80), bg_dc=(16, 16, 16), hr_bpm=76, scr_amp=0.006, scr_bpm=76.5)

    # 4. Eyeglasses glare & CG2 boundaries (6 finite cases)
    add_fin("ADV_29_glare_fh_drop_0p36", "eyeglasses_glare", f_clip_vals=(0.36, 0.04, 0.04))
    add_fin("ADV_30_glare_fh_keep_0p34", "eyeglasses_glare", f_clip_vals=(0.34, 0.04, 0.04))
    add_fin("ADV_31_glare_2roi_abstain_0p21", "eyeglasses_glare", f_clip_vals=(0.21, 0.21, 0.04))
    add_fin("ADV_32_glare_2roi_pass_0p19", "eyeglasses_glare", f_clip_vals=(0.19, 0.19, 0.04))
    add_fin("ADV_33_glare_fh36_cheek21_abstain", "eyeglasses_glare", f_clip_vals=(0.36, 0.21, 0.04))
    add_fin("ADV_34_glare_all3_0p45_abstain", "eyeglasses_glare", f_clip_vals=(0.45, 0.45, 0.45))

    # 5. CG3 spectral tilt, CG5 split-screen, and AWB step boundaries (8 finite cases)
    add_fin("ADV_35_cg3_warm_tier1_crg", "spectral_split_awb", dc=(180, 100, 62), noise_b=0.0012)
    add_fin("ADV_36_cg3_warm_tier1_rhob", "spectral_split_awb", dc=(115, 100, 85), noise_g=0.0006, noise_b=0.0022)
    add_fin("ADV_37_cg3_tier2_extreme_red", "spectral_split_awb", dc=(245, 95, 30))
    add_fin("ADV_38_cg3_tier2_extreme_blue", "spectral_split_awb", dc=(65, 100, 185))
    add_fin("ADV_39_cg5_split_static_0p28", "spectral_split_awb", split_static=0.28)
    add_fin("ADV_40_cg5_split_dyn_0p007", "spectral_split_awb", split_dyn=0.007, scr_bpm=112)
    add_fin("ADV_41_awb_step_mid_t300", "spectral_split_awb", awb_step_at=300, awb_step_mult=1.08)
    add_fin("ADV_42_awb_step_edge_t4", "spectral_split_awb", awb_step_at=4, awb_step_mult=1.10)

    # 6. Malformed / NaN / +/-Inf / Zero-length / Short fail-closed cases (18 cases)
    base_clean = _synth_custom_trial("base", 99999)

    def _clone_wd(n: int = N_FRAMES) -> Dict[str, Any]:
        return {
            "roisMasked": [[list(c[:n]) for c in r] for r in base_clean.rois_masked],
            "bgPatches": [[list(c[:n]) for c in b] for b in base_clean.bg_patches],
            "fClip": [list(fc[:n]) for fc in base_clean.f_clip],
            "fps": FPS,
        }

    def add_bad(cid: str, cat: str, raw_wd: Any) -> None:
        cases.append({"id": cid, "category": cat, "malformed": True, "rawWindow": raw_wd})

    # NaN / Inf (10 cases)
    for idx, (lbl, mut) in enumerate([
        ("ADV_43_nan_roi0_r", lambda w: w["roisMasked"][0][0].__setitem__(5, float("nan"))),
        ("ADV_44_posinf_roi1_g", lambda w: w["roisMasked"][1][1].__setitem__(120, float("inf"))),
        ("ADV_45_neginf_roi2_b", lambda w: w["roisMasked"][2][2].__setitem__(599, float("-inf"))),
        ("ADV_46_nan_bg0_r", lambda w: w["bgPatches"][0][0].__setitem__(0, float("nan"))),
        ("ADV_47_posinf_bg1_b", lambda w: w["bgPatches"][1][2].__setitem__(300, float("inf"))),
        ("ADV_48_nan_fclip_series", lambda w: w["fClip"][0].__setitem__(10, float("nan"))),
        ("ADV_49_inf_fclip_scalar", lambda w: w.__setitem__("fClip", [float("inf"), 0.0, 0.0])),
        ("ADV_50_nan_fps", lambda w: w.__setitem__("fps", float("nan"))),
        ("ADV_51_neg_fps", lambda w: w.__setitem__("fps", -30.0)),
        ("ADV_52_zero_fps", lambda w: w.__setitem__("fps", 0.0)),
    ]):
        wd = _clone_wd()
        mut(wd)
        add_bad(lbl, "nan_inf_failclosed", wd)

    # Zero-length / short / shape-mismatched (8 cases)
    add_bad("ADV_53_zero_length", "zero_short_failclosed", _clone_wd(0))
    add_bad("ADV_54_len_1", "zero_short_failclosed", _clone_wd(1))
    add_bad("ADV_55_len_5", "zero_short_failclosed", _clone_wd(5))
    add_bad("ADV_56_len_47", "zero_short_failclosed", _clone_wd(47))
    add_bad("ADV_57_null_window", "zero_short_failclosed", None)
    add_bad("ADV_58_missing_roi", "zero_short_failclosed", {"roisMasked": _clone_wd()["roisMasked"][:2], "bgPatches": _clone_wd()["bgPatches"]})
    add_bad("ADV_59_missing_bg", "zero_short_failclosed", {"roisMasked": _clone_wd()["roisMasked"], "bgPatches": _clone_wd()["bgPatches"][:1]})
    wd_mis = _clone_wd()
    wd_mis["bgPatches"][1][0] = wd_mis["bgPatches"][1][0][:590]
    add_bad("ADV_60_mismatched_bg_len", "zero_short_failclosed", wd_mis)

    return cases


def _py_validate_malformed(raw_wd: Any) -> bool:
    """Reference fail-closed check matching JS_PARITY_PLAN.md §2.4 (returns True iff valid)."""
    if not isinstance(raw_wd, dict):
        return False
    fps = raw_wd.get("fps", 30.0)
    if not isinstance(fps, (int, float)) or not math.isfinite(fps) or fps <= 0:
        return False
    rois = raw_wd.get("roisMasked")
    bgs = raw_wd.get("bgPatches")
    if not isinstance(rois, list) or len(rois) != 3 or not isinstance(bgs, list) or len(bgs) != 2:
        return False
    n = None
    for grp in (rois, bgs):
        for chs in grp:
            if not isinstance(chs, (list, tuple)) or len(chs) != 3:
                return False
            for s in chs:
                if not isinstance(s, (list, tuple)):
                    return False
                if n is None:
                    n = len(s)
                elif len(s) != n:
                    return False
                if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in s):
                    return False
    if n is None or n < 48 or n > 2048:
        return False
    fc = raw_wd.get("fClip")
    if fc is not None:
        if not isinstance(fc, list) or len(fc) != 3:
            return False
        for item in fc:
            if isinstance(item, (int, float)):
                if not math.isfinite(item):
                    return False
            elif isinstance(item, (list, tuple)) and len(item) == n:
                if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in item):
                    return False
            else:
                return False
    return True


def _py_gate_flags(res, obs, calibrated: bool) -> Dict[str, Any]:
    reasons = set(res.reasons)
    cg3_tier = 2 if "spectral_tilt" in reasons else (1 if res.adaptive_mode == "cg3_tier1_pos_plus_gr" else 0)
    return {
        "awbStep": "awb_step" in reasons,
        "cg1": "low_light" in reasons,
        "cg2": "specular_clip" in reasons,
        "cg3": "spectral_tilt" in reasons,
        "cg3Tier": cg3_tier,
        "cg4": "monitor_glow" in reasons,
        "cg5": "spatial_lighting_gradient" in reasons,
        "cg6Active": len(res.ux_advisories) > 0,
    }


def _eval_chunk_node(
    chunk: List[Dict[str, Any]],
    tmp_dir: Path,
    bench_flag: bool = False,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    manifest = []
    f64 = array.array("d")
    for item in chunk:
        if item["malformed"]:
            manifest.append({"id": item["id"], "malformed": True, "rawWindow": item["rawWindow"]})
        else:
            tr: SyntheticTrial = item["trial"]
            offset = len(f64)
            for r in range(3):
                for c in range(3):
                    f64.extend(tr.rois_masked[r][c])
            for k in range(2):
                for c in range(3):
                    f64.extend(tr.bg_patches[k][c])
            for r in range(3):
                f64.extend(tr.f_clip[r])
            manifest.append({"id": item["id"], "malformed": False, "n": N_FRAMES, "offset": offset, "fps": FPS})

    manifest_path = tmp_dir / "parity_manifest.json"
    bin_path = tmp_dir / "parity_payload.f64"
    out_path = tmp_dir / "parity_js_out.json"
    runner_path = tmp_dir / "parity_node_eval.mjs"

    # Write JSON allowing NaN/Infinity via sentinel replacement for malformed cases
    def _sanitize_json(obj: Any) -> Any:
        if isinstance(obj, float):
            if math.isnan(obj):
                return "__NAN__"
            if math.isinf(obj):
                return "__POSINF__" if obj > 0 else "__NEGINF__"
            return obj
        if isinstance(obj, list):
            return [_sanitize_json(x) for x in obj]
        if isinstance(obj, dict):
            return {k: _sanitize_json(v) for k, v in obj.items()}
        return obj

    manifest_path.write_text(json.dumps(_sanitize_json(manifest)), encoding="utf-8")
    with open(bin_path, "wb") as bf:
        f64.tofile(bf)

    # Patch Node runner to revive NaN/Inf sentinels and import cg_gate.mjs via absolute file URL
    script_src = NODE_EVAL_SCRIPT.replace(
        "'./cg_gate.mjs'",
        json.dumps(CG_GATE_JS.as_uri()),
    ).replace(
        "JSON.parse(fs.readFileSync(manifestPath, 'utf8'))",
        "JSON.parse(fs.readFileSync(manifestPath, 'utf8'), (_, v) => v === '__NAN__' ? NaN : v === '__POSINF__' ? Infinity : v === '__NEGINF__' ? -Infinity : v)",
    )
    runner_path.write_text(script_src, encoding="utf-8")

    env = dict(os.environ)
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        env[var] = "1"
    proc = subprocess.run(
        ["node", str(runner_path), str(manifest_path), str(bin_path), str(out_path), "1" if bench_flag else "0"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    if proc.stderr.strip():
        print("[node stderr]", proc.stderr.strip(), file=sys.stderr)
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    for p in (manifest_path, bin_path, out_path, runner_path):
        if p.exists():
            p.unlink()
    return payload["results"], payload["latency"]


def run_parity_verification() -> Dict[str, Any]:
    t0 = time.perf_counter()
    tmp_base = Path(os.environ.get("TMPDIR", "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/screen-glow-js"))
    tmp_base.mkdir(parents=True, exist_ok=True)

    # 1. Build lazy descriptors for 400 locked trials + 60 adversarial cases so peak RSS stays < 80 MB
    locked_specs: List[Tuple[Any, int]] = [
        (spec, seed) for spec in SCENARIO_SPECS for seed in range(20)
    ]

    max_diff_by_feature: Dict[str, float] = {js_k: 0.0 for _, js_k in SCALAR_KEYS}
    max_diff_by_feature["bpm_calibrated"] = 0.0
    max_diff_by_feature["snrDb_calibrated"] = 0.0
    max_diff_by_feature["bpm_verbatim"] = 0.0
    max_diff_by_feature["snrDb_verbatim"] = 0.0

    mismatches: List[Dict[str, Any]] = []
    locked_cal_matches = 0
    locked_verb_matches = 0
    adv_fin_matches = 0
    adv_fin_total = 0
    adv_bad_matches = 0
    adv_bad_total = 0
    adv_by_category: Dict[str, Dict[str, int]] = {}
    latency_stats: Optional[Dict[str, Any]] = None

    def _iter_chunks():
        for i in range(0, len(locked_specs), CHUNK_SIZE):
            batch = []
            for spec, seed in locked_specs[i : i + CHUNK_SIZE]:
                batch.append({
                    "id": f"{spec.scenario_id}::seed{seed}",
                    "category": "locked_400",
                    "malformed": False,
                    "trial": generate_trial(spec, seed),
                })
            yield i == 0, batch
        adv_items = build_adversarial_suite()
        for i in range(0, len(adv_items), CHUNK_SIZE):
            yield False, adv_items[i : i + CHUNK_SIZE]

    for is_first_chunk, chunk in _iter_chunks():
        # Step A: Evaluate Python reference FIRST (single-threaded)
        py_refs = []
        for item in chunk:
            if item["malformed"]:
                assert not _py_validate_malformed(item["rawWindow"]), f"Expected malformed: {item['id']}"
                py_refs.append({"malformed": True})
            else:
                tr = item["trial"]
                obs = extract_observables(tr)
                cal = evaluate_cg_calibrated(tr, obs=obs)
                verb = evaluate_cg_verbatim(tr, obs=obs)
                py_refs.append({"malformed": False, "obs": obs, "cal": cal, "verb": verb})

        # Step B: Evaluate Node sequentially on same chunk (benchmark latency on first chunk)
        js_results, lat = _eval_chunk_node(chunk, tmp_base, bench_flag=is_first_chunk)
        if lat is not None:
            latency_stats = lat

        # Step C: Exact comparison of decisions, per-gate flags, and every scalar feature
        for item, py_r, js_r in zip(chunk, py_refs, js_results):
            cid = item["id"]
            cat = item["category"]
            if cat != "locked_400":
                adv_by_category.setdefault(cat, {"total": 0, "matched": 0})
                adv_by_category[cat]["total"] += 1

            if item["malformed"]:
                adv_bad_total += 1
                ok_bad = (
                    js_r["cal"]["accepted"] is False
                    and js_r["cal"]["invalidInput"] is True
                    and js_r["cal"]["bpm"] is None
                    and js_r["cal"]["reasons"] == ["invalid_input"]
                    and js_r["verb"]["accepted"] is False
                    and js_r["verb"]["invalidInput"] is True
                )
                if ok_bad:
                    adv_bad_matches += 1
                    adv_by_category[cat]["matched"] += 1
                else:
                    mismatches.append({"id": cid, "type": "malformed_failclosed", "js": js_r})
                continue

            obs = py_r["obs"]
            js_obs = js_r["cal"]["observables"]
            obs_ok = True
            for py_k, js_k in SCALAR_KEYS:
                pv = _get_nested(obs, py_k)
                jv = _get_nested(js_obs, js_k)
                diff = abs(pv - jv)
                if diff > max_diff_by_feature[js_k]:
                    max_diff_by_feature[js_k] = diff
                if not math.isfinite(diff) or diff > TOLERANCE:
                    obs_ok = False
                    mismatches.append({"id": cid, "type": "scalar_diff", "key": js_k, "py": pv, "js": jv, "diff": diff})

            if obs.awb_step_masked != js_obs["awbStepMasked"]:
                obs_ok = False
                mismatches.append({"id": cid, "type": "awb_step_masked", "py": obs.awb_step_masked, "js": js_obs["awbStepMasked"]})

            both_policies_ok = True
            for pol_key, py_res, is_cal in (("cal", py_r["cal"], True), ("verb", py_r["verb"], False)):
                jr = js_r[pol_key]
                py_flags = _py_gate_flags(py_res, obs, is_cal)
                dec_ok = (
                    py_res.accepted == jr["accepted"]
                    and list(py_res.reasons) == jr["reasons"]
                    and py_res.adaptive_mode == jr["adaptiveMode"]
                    and py_res.dropped_forehead == jr["droppedForehead"]
                    and list(py_res.ux_advisories) == jr["uxAdvisories"]
                    and py_flags == jr["gates"]
                    and jr["invalidInput"] is False
                )
                pol_name = "calibrated" if is_cal else "verbatim"
                snr_diff = abs(py_res.snr_db - jr["snrDb"])
                if snr_diff > max_diff_by_feature[f"snrDb_{pol_name}"]:
                    max_diff_by_feature[f"snrDb_{pol_name}"] = snr_diff
                if snr_diff > TOLERANCE:
                    dec_ok = False
                if py_res.bpm is None and jr["bpm"] is None:
                    pass
                elif py_res.bpm is not None and jr["bpm"] is not None:
                    bpm_diff = abs(py_res.bpm - jr["bpm"])
                    if bpm_diff > max_diff_by_feature[f"bpm_{pol_name}"]:
                        max_diff_by_feature[f"bpm_{pol_name}"] = bpm_diff
                    if bpm_diff > TOLERANCE:
                        dec_ok = False
                else:
                    dec_ok = False

                if not dec_ok:
                    both_policies_ok = False
                    mismatches.append({
                        "id": cid, "policy": pol_name, "type": "decision_mismatch",
                        "py": {"accepted": py_res.accepted, "reasons": list(py_res.reasons), "flags": py_flags, "ux": list(py_res.ux_advisories), "bpm": py_res.bpm},
                        "js": {"accepted": jr["accepted"], "reasons": jr["reasons"], "flags": jr["gates"], "ux": jr["uxAdvisories"], "bpm": jr["bpm"]},
                    })
                elif cat == "locked_400":
                    if is_cal:
                        locked_cal_matches += 1
                    else:
                        locked_verb_matches += 1

            if cat != "locked_400":
                adv_fin_total += 1
                if obs_ok and both_policies_ok:
                    adv_fin_matches += 1
                    adv_by_category[cat]["matched"] += 1

    wall_s = time.perf_counter() - t0
    bundle_bytes = CG_GATE_JS.stat().st_size
    max_overall_diff = max(max_diff_by_feature.values())

    p1_pass = (
        locked_cal_matches == 400
        and locked_verb_matches == 400
        and adv_fin_matches == adv_fin_total
        and adv_bad_matches == adv_bad_total
        and (adv_fin_total + adv_bad_total) >= 50
        and len(mismatches) == 0
    )
    p2_pass = max_overall_diff <= TOLERANCE
    p3_pass = (
        bundle_bytes < 16384
        and latency_stats is not None
        and latency_stats["p50_ms"] < 0.5
    )

    summary = {
        "locked_trials": 400,
        "locked_calibrated_exact_matches": locked_cal_matches,
        "locked_verbatim_exact_matches": locked_verb_matches,
        "adversarial_total": adv_fin_total + adv_bad_total,
        "adversarial_finite_matches": f"{adv_fin_matches}/{adv_fin_total}",
        "adversarial_failclosed_matches": f"{adv_bad_matches}/{adv_bad_total}",
        "adversarial_by_category": adv_by_category,
        "mismatch_count": len(mismatches),
        "mismatches_sample": mismatches[:10],
        "max_abs_diff_overall": max_overall_diff,
        "max_abs_diff_by_feature": max_diff_by_feature,
        "bundle_bytes": bundle_bytes,
        "latency_ms": latency_stats,
        "wall_time_s": round(wall_s, 3),
        "gates": {
            "P1_exact_decision_parity": p1_pass,
            "P2_numerical_parity_le_1e6": p2_pass,
            "P3_bundle_lt_16kb_and_p50_lt_0p5ms": p3_pass,
        },
    }
    return summary


if __name__ == "__main__":
    rep = run_parity_verification()
    print(json.dumps(rep, indent=2))
    if not all(rep["gates"].values()):
        sys.exit(1)
