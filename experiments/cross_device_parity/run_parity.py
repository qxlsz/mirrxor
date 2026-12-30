#!/usr/bin/env python3
"""MirrXor Unified Cross-Device Python vs Browser ESM JS Parity Verifier.

Pure Python 3 stdlib + Node.js built-ins only (zero third-party dependencies).
Stages pinned artifacts cleanly via `git show <sha>:<path>` into `$TMPDIR`,
generates 280 canonical deterministic vectors across all 5 cross-device
subsystems (348 total policy/vector evaluations), runs Python and Node ESM
side-by-side single-threaded, verifies preregistered criteria C1-C4, and emits
deterministic `scorecard.json` plus `SCORECARD.md`.
"""

from __future__ import annotations

import argparse
import array
from datetime import datetime, timezone, timedelta
import gc
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import random
import re
import resource
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import types
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
NODE_RUNNER = HERE / "node_runner.mjs"
DEFAULT_TMP_ROOT = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/cross-device-parity")

TOLERANCE = 1e-6
MAX_WALL_S = 20.0
MAX_RSS_MB = 180.0

# Pinned read-only artifacts staged via `git show <sha>:<repo_path>`
STAGED_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    # (subsystem, sha, repo_path, staging_rel_path)
    ("S1", "057334f", "bench/compression_guard.py", "py/compression_guard.py"),
    ("S1", "057334f", "bench/fixtures/compression_guard_vectors.json", "fixtures/s1_locked_vectors.json"),
    ("S1", "057334f", "webapp/public/compression_guard.mjs", "js/compression_guard.mjs"),
    ("S2", "923f375", "experiments/flicker_veto/dsp.py", "py/flicker_veto/dsp.py"),
    ("S2", "923f375", "experiments/flicker_veto/simulator.py", "py/flicker_veto/simulator.py"),
    ("S2", "923f375", "experiments/flicker_veto/veto.py", "py/flicker_veto/veto.py"),
    ("S2", "04c2803", "webapp/public/flicker_veto.mjs", "js/flicker_veto.mjs"),
    ("S3", "48cfdd6", "experiments/screen_glow_gate/dsp.py", "py/screen_glow_gate/dsp.py"),
    ("S3", "48cfdd6", "experiments/screen_glow_gate/gates.py", "py/screen_glow_gate/gates.py"),
    ("S3", "48cfdd6", "experiments/screen_glow_gate/scenarios.py", "py/screen_glow_gate/scenarios.py"),
    ("S3", "48cfdd6", "experiments/screen_glow_gate/cg_gate.mjs", "js/cg_gate.mjs"),
    ("S4", "19f8449", "macpulse/features.py", "py/macpulse_features_ref.py"),
    ("S4", "cc08cc9", "webapp/public/model_runtime.mjs", "js/model_runtime.mjs"),
    ("S5", "19f8449", "webapp/public/ble_hr_parser.mjs", "js/ble_hr_parser.mjs"),
    ("S5", "19f8449", "webapp/public/rr_hrv_engine.mjs", "js/rr_hrv_engine.mjs"),
    ("S5", "19f8449", "webapp/public/correlation.js", "js/correlation.js"),
)

# S3 exact scalar observables (Python snake_case -> JS camelCase)
S3_SCALAR_KEYS: Tuple[Tuple[str, str], ...] = (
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

# S4 locked constants matching 19f8449:macpulse/features.py
_AWB_MAD_TO_STD_DIFF = 0.6744897501960817 * math.sqrt(2.0)
_AWB_SCALES: Tuple[Tuple[int, Tuple[float, float, float, float]], ...] = (
    (6, (0.022, 0.022, 0.035, 0.035)),
    (10, (0.020, 0.020, 0.032, 0.030)),
)
_AWB_W_EDGE = 3
_AWB_EDGE_LIMITS: Tuple[float, float, float] = (0.040, 0.040, 0.065)
_AWB_Z_3ROI = 3.8
_AWB_Z_2ROI = 4.6


# ---------------------------------------------------------------------------
# JSON non-finite sentinel encoding / decoding & utility helpers
# ---------------------------------------------------------------------------

def sanitize_json(obj: Any) -> Any:
    if isinstance(obj, bool) or obj is None or isinstance(obj, (int, str)):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj):
            return {"__nonfinite__": "NaN"}
        if math.isinf(obj):
            return {"__nonfinite__": "Inf" if obj > 0 else "-Inf"}
        if obj == 0.0:
            return 0.0
        return obj
    if isinstance(obj, (list, tuple)):
        return [sanitize_json(x) for x in obj]
    if isinstance(obj, dict):
        return {str(k): sanitize_json(v) for k, v in obj.items()}
    return obj


def revive_json(obj: Any) -> Any:
    if isinstance(obj, list):
        return [revive_json(x) for x in obj]
    if isinstance(obj, dict):
        if len(obj) == 1 and "__nonfinite__" in obj:
            tag = obj["__nonfinite__"]
            if tag == "NaN":
                return float("nan")
            if tag == "Inf":
                return float("inf")
            if tag == "-Inf":
                return float("-inf")
        return {k: revive_json(v) for k, v in obj.items()}
    return obj


def _js_round(x: float) -> int:
    return math.floor(x + 0.5)


def _peak_rss_mb(who: int = resource.RUSAGE_SELF) -> float:
    usage = resource.getrusage(who).ru_maxrss
    if sys.platform == "darwin":
        return usage / (1024.0 * 1024.0)
    return usage / 1024.0


def _resolve_tmp_root() -> Path:
    env_tmp = os.environ.get("TMPDIR", "").strip()
    if env_tmp and not env_tmp.startswith("/tmp"):
        return Path(env_tmp)
    return DEFAULT_TMP_ROOT


def _single_thread_env() -> Dict[str, str]:
    env = dict(os.environ)
    for var in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
    ):
        env[var] = "1"
    return env


# ---------------------------------------------------------------------------
# Read-only git-show staging into $TMPDIR
# ---------------------------------------------------------------------------

def stage_artifacts(staging_dir: Path) -> Dict[str, Dict[str, str]]:
    """Extract all pinned artifacts via `git show` and return provenance hashes."""
    provenance: Dict[str, Dict[str, str]] = {}
    for sub, sha, repo_path, rel_dst in STAGED_SPECS:
        data = subprocess.check_output(
            ["git", "show", f"{sha}:{repo_path}"],
            cwd=str(REPO_ROOT),
        )
        dst = staging_dir / rel_dst
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        provenance[f"{sub}:{sha}:{repo_path}"] = {
            "subsystem": sub,
            "commit": sha,
            "repo_path": repo_path,
            "sha256": digest,
            "bytes": str(len(data)),
        }

    # Ensure Node treats staged `.js` (`correlation.js`) as ESM
    (staging_dir / "js" / "package.json").write_text('{"type":"module"}\n', encoding="utf-8")
    # Ensure Python staged packages have __init__.py
    for pkg in ("flicker_veto", "screen_glow_gate"):
        init_file = staging_dir / "py" / pkg / "__init__.py"
        if not init_file.exists():
            init_file.write_text("", encoding="utf-8")
    return provenance


def load_staged_py_modules(staging_dir: Path) -> Dict[str, Any]:
    """Import staged Python modules cleanly from staging_dir/py."""
    py_root = staging_dir / "py"

    def _load_single(mod_name: str, file_path: Path) -> types.ModuleType:
        spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
        return mod

    def _load_pkg(pkg_name: str, dir_path: Path, submodules: Sequence[str]) -> Dict[str, types.ModuleType]:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(dir_path)]
        pkg.__package__ = pkg_name
        sys.modules[pkg_name] = pkg
        loaded: Dict[str, types.ModuleType] = {}
        for sub in submodules:
            full_name = f"{pkg_name}.{sub}"
            spec = importlib.util.spec_from_file_location(
                full_name,
                str(dir_path / f"{sub}.py"),
                submodule_search_locations=None,
            )
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            mod.__package__ = pkg_name
            sys.modules[full_name] = mod
            spec.loader.exec_module(mod)
            setattr(pkg, sub, mod)
            loaded[sub] = mod
        return loaded

    s1_cg = _load_single("_staged_s1_compression_guard", py_root / "compression_guard.py")
    s2_mods = _load_pkg("_staged_s2_flicker_veto", py_root / "flicker_veto", ("dsp", "simulator", "veto"))
    s3_mods = _load_pkg("_staged_s3_screen_glow", py_root / "screen_glow_gate", ("dsp", "gates", "scenarios"))
    macpulse_src = (py_root / "macpulse_features_ref.py").read_text(encoding="utf-8")
    return {
        "s1_cg": s1_cg,
        "s2": s2_mods,
        "s3": s3_mods,
        "macpulse_src": macpulse_src,
    }


# ---------------------------------------------------------------------------
# S1: 0.015 bppf Compression & Capture Guard (54 canonical vectors)
# ---------------------------------------------------------------------------

def build_s1_fixtures(staging_dir: Path) -> List[Dict[str, Any]]:
    locked_path = staging_dir / "fixtures" / "s1_locked_vectors.json"
    locked = json.loads(locked_path.read_text(encoding="utf-8"))["vectors"]
    vectors: List[Dict[str, Any]] = [
        {"id": str(v["id"]), "kind": v["kind"], "input": v["input"], "group": "locked"}
        for v in locked
    ]

    # 12 CRF/bppf boundary sweeps across codecs, resolutions, and frame rates
    boundary_specs: List[Tuple[str, str, Dict[str, Any]]] = [
        ("S1_B01", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": round(0.0149 * 1280 * 720 * 30)}),
        ("S1_B02", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": round(0.0150 * 1280 * 720 * 30)}),
        ("S1_B03", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": round(0.0151 * 1280 * 720 * 30)}),
        ("S1_B04", "stream", {"codec": "h265", "width": 1920, "height": 1080, "fps": 30, "video_bitrate_bps": round(0.0499 * 1920 * 1080 * 30)}),
        ("S1_B05", "stream", {"codec": "h265", "width": 1920, "height": 1080, "fps": 30, "video_bitrate_bps": round(0.0501 * 1920 * 1080 * 30)}),
        ("S1_B06", "stream", {"codec": "vp9", "width": 640, "height": 480, "fps": 24, "video_bitrate_bps": round(0.0801 * 640 * 480 * 24)}),
        ("S1_B07", "stream", {"codec": "av1", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": round(0.0999 * 1280 * 720 * 30)}),
        ("S1_B08", "stream", {"codec": "av1", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": round(0.1001 * 1280 * 720 * 30)}),
        ("S1_B09", "stream", {"codec": "vp8", "width": 1280, "height": 720, "fps": 15, "video_bitrate_bps": round(0.1501 * 1280 * 720 * 15)}),
        ("S1_B10", "stream", {"codec": "prores_422", "width": 1920, "height": 1080, "fps": 30, "video_bitrate_bps": round(0.499 * 1920 * 1080 * 30)}),
        ("S1_B11", "stream", {"codec": "prores_422", "width": 1920, "height": 1080, "fps": 30, "video_bitrate_bps": round(0.701 * 1920 * 1080 * 30)}),
        ("S1_B12", "stream", {"codec": "h264", "width": 3840, "height": 2160, "fps": 60, "video_bitrate_bps": round(0.082 * 3840 * 2160 * 60)}),
    ]
    for vid, kind, inp in boundary_specs:
        vectors.append({"id": vid, "kind": kind, "input": inp, "group": "boundary"})

    # 12 adversarial / non-finite / malformed inputs
    adversarial_specs: List[Tuple[str, str, Dict[str, Any]]] = [
        ("S1_A01", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": float("nan")}),
        ("S1_A02", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": float("inf")}),
        ("S1_A03", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": float("-inf"), "video_bitrate_bps": 4_000_000}),
        ("S1_A04", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": 0}),
        ("S1_A05", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": -30, "video_bitrate_bps": 4_000_000}),
        ("S1_A06", "stream", {"codec": "h264", "width": 96, "height": 96, "fps": 30, "video_bitrate_bps": 4_000_000}),
        ("S1_A07", "stream", {"width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": 4_000_000}),
        ("S1_A08", "stream", {"codec": "mystic_codec_99", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": 4_000_000}),
        ("S1_A09", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bitrate_bps": 4_000_000, "max_frame_gap_ms": 250.0}),
        ("S1_A10", "stream", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "video_bytes": 5_000_000, "duration_sec": float("nan")}),
        ("S1_A11", "mediarecorder", {"mimeType": "video/webm;codecs=vp9", "width": 1280, "height": 720, "fps": 30, "videoBitsPerSecond": float("nan")}),
        ("S1_A12", "avassetwriter", {"codec": "h264", "width": 1280, "height": 720, "fps": 30, "averageBitRate": -1000}),
    ]
    for vid, kind, inp in adversarial_specs:
        vectors.append({"id": vid, "kind": kind, "input": inp, "group": "adversarial"})

    assert len(vectors) == 54, f"Expected 54 S1 vectors, got {len(vectors)}"
    return vectors


def eval_s1_python(s1_cg: Any, vectors: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    return {vec["id"]: s1_cg.evaluate_vector(vec) for vec in vectors}


# ---------------------------------------------------------------------------
# S2: Stage-2 LED PWM Flicker Veto V1-V4 (46 canonical vectors)
# ---------------------------------------------------------------------------

def _window_to_js_payload(win: Any) -> Dict[str, Any]:
    return {
        "times": list(win.times),
        "faceRgb": [[list(px) for px in roi] for roi in win.face_rgb],
        "bgAlignedRgb": {
            k: [list(px) for px in seq]
            for k, seq in win.bg_aligned_rgb.items()
        },
        "bgHygiene": {
            k: {
                "medianY": h.median_y,
                "clippedFrac": h.clipped_frac,
                "skinFrac": h.skin_frac,
                "sobelMaxGrad": h.sobel_max_grad,
                "validPixelCount": h.valid_pixel_count,
                "validFrameFrac": h.valid_frame_frac,
                "temporalMad": h.temporal_mad,
            }
            for k, h in win.bg_hygiene.items()
        },
        "rsRowLuma": [list(row) for row in win.rs_row_luma],
    }


def _clone_s2_window(sim_mod: Any, win: Any, **overrides: Any) -> Any:
    fields = {
        "scenario_id": win.scenario_id,
        "group": win.group,
        "seed": win.seed,
        "true_hr_bpm": win.true_hr_bpm,
        "times": list(win.times),
        "face_rgb": [list(roi) for roi in win.face_rgb],
        "bg_aligned_rgb": {k: list(seq) for k, seq in win.bg_aligned_rgb.items()},
        "bg_hygiene": dict(win.bg_hygiene),
        "bg_low_rgb": list(win.bg_low_rgb),
        "rs_row_luma": [list(r) for r in win.rs_row_luma],
    }
    fields.update(overrides)
    return sim_mod.SyntheticWindow(**fields)


def _eval_s2_one_python(veto: Any, basis: Any, config: Any, win: Any) -> Dict[str, Any]:
    _, _, _, ctx = veto.prepare_window_evaluations(win, basis)
    py_res = veto.apply_veto_config(ctx, config)
    vfr_danger = ctx.vfr_danger_raw if config.enable_v4_tightening else False
    dts = [win.times[i + 1] - win.times[i] for i in range(len(win.times) - 1) if win.times[i + 1] > win.times[i]]
    med_dt = veto.median(dts) if dts else 0.0
    measured_fps = 1.0 / med_dt if med_dt > 0.0 else 0.0
    iqr_ratio = (
        (veto.percentile(dts, 75.0) - veto.percentile(dts, 25.0)) / med_dt
        if med_dt > 0.0
        else 0.0
    )
    max_v1_snr = 0.0
    max_v1_e = 0.0
    max_v2_msc = 0.0
    if ctx.base_pos.bpm is not None:
        for b in ctx.bands:
            for e_bg, snr_bg in b.v1_pairs:
                if snr_bg > max_v1_snr:
                    max_v1_snr = snr_bg
                if e_bg > max_v1_e:
                    max_v1_e = e_bg
            if b.v2_max_msc > max_v2_msc:
                max_v2_msc = b.v2_max_msc
    return {
        "bpm": py_res.bpm,
        "pos_bpm": py_res.pos_bpm,
        "reasons": list(py_res.reasons),
        "quality": py_res.quality,
        "bg_valid_patches": list(ctx.valid_patches),
        "bg_unavailable": ctx.bg_unavailable,
        "vfr_danger": vfr_danger,
        "measured_fps": measured_fps,
        "iqr_ratio": iqr_ratio,
        "ntsc_beat_snr": ctx.vfr_meta["ntsc_beat_snr"],
        "v1_max_snr": max_v1_snr,
        "v1_max_e": max_v1_e,
        "bg_msc_at_bpm": max_v2_msc,
        "rs_band_snr_at_bpm": ctx.rs_ratio,
        "rs_band_inband_rms": ctx.rs_rms,
    }


def stream_s2_build_and_eval(s2_mods: Mapping[str, Any], jsonl_path: Path) -> Dict[str, Any]:
    """Stream 46 S2 windows to JSONL and evaluate Python immediately to keep peak RSS low."""
    dsp = s2_mods["dsp"]
    sim = s2_mods["simulator"]
    veto = s2_mods["veto"]
    basis = dsp.SpectralBasis(n_rows=sim.N_RS_ROWS)
    config = veto.UNIFIED_FLOOR_CONFIG
    scenarios = sim.build_preregistered_scenarios()
    by_id = {sc.scenario_id: sc for sc in scenarios}
    py_out: Dict[str, Any] = {}

    with jsonl_path.open("w", encoding="utf-8") as fh:
        def _emit(vid: str, group: str, win: Any) -> None:
            py_out[vid] = _eval_s2_one_python(veto, basis, config, win)
            fh.write(json.dumps(sanitize_json({"id": vid, "group": group, "window": _window_to_js_payload(win)})) + "\n")

        # 36 preregistered windows (all 18 scenarios x 2 seeds: 1000+idx, 5000+idx)
        idx = 0
        for sc in scenarios:
            for base_seed in (1000, 5000):
                seed = base_seed + idx
                win = sim.simulate_window(sc, seed)
                _emit(f"S2_{sc.scenario_id}_s{seed}", "preregistered", win)
                idx += 1

        # 6 Fitzpatrick I-VI skin-reflectance & low-SNR modulation windows
        fst_gains = [
            ("S2_FST01_clean_I", "C01_clean_dc_desk_3000fps", 8101, 1.00, 0.70),
            ("S2_FST02_clean_II", "C01_clean_dc_desk_3000fps", 8102, 0.80, 0.55),
            ("S2_FST03_clean_III", "C02_clean_60hz_exact3000fps_outofband", 8103, 0.62, 0.50),
            ("S2_FST04_clean_IV", "C04_clean_dc_vfr_jitter", 8104, 0.46, 0.45),
            ("S2_FST05_contam_V", "M01_pulse_plus_ksf120_vfr2970", 8105, 0.34, 0.60),
            ("S2_FST06_clean_VI_lowsnr", "C01_clean_dc_desk_3000fps", 8106, 0.24, 0.35),
        ]
        for vid, sc_id, seed, refl_gain, ac_scale in fst_gains:
            base_win = sim.simulate_window(by_id[sc_id], seed)
            scaled_rois = []
            for roi in base_win.face_rgb:
                n_pts = len(roi)
                mu_r = sum(p[0] for p in roi) / n_pts
                mu_g = sum(p[1] for p in roi) / n_pts
                mu_b = sum(p[2] for p in roi) / n_pts
                scaled_rois.append([
                    (
                        max(1.0, (mu_r + (p[0] - mu_r) * ac_scale) * refl_gain),
                        max(1.0, (mu_g + (p[1] - mu_g) * ac_scale) * refl_gain),
                        max(1.0, (mu_b + (p[2] - mu_b) * ac_scale) * refl_gain),
                    )
                    for p in roi
                ])
            _emit(vid, "fitzpatrick_lowsnr", _clone_s2_window(sim, base_win, face_rgb=scaled_rois))

        # 4 adversarial / edge-case windows
        base_clean = sim.simulate_window(by_id["C01_clean_dc_desk_3000fps"], 9101)
        n_t = len(base_clean.times)
        _emit("S2_ADV01_flat_zero_var", "adversarial", _clone_s2_window(
            sim, base_clean,
            face_rgb=[[(100.0, 90.0, 80.0)] * n_t for _ in range(3)],
            bg_aligned_rgb={k: [(120.0, 120.0, 120.0)] * n_t for k in base_clean.bg_aligned_rgb},
            bg_low_rgb=[(120.0, 120.0, 120.0)] * n_t,
            rs_row_luma=[[120.0] * n_t for _ in base_clean.rs_row_luma],
        ))

        base_m02 = sim.simulate_window(by_id["M02_pulse_plus_rs_antiphase_100hz"], 9102)
        bad_hygiene = {
            k: sim.PatchHygieneSample(
                median_y=245.0, clipped_frac=0.18, skin_frac=0.22,
                sobel_max_grad=40.0, valid_pixel_count=128, valid_frame_frac=0.70, temporal_mad=12.0,
            )
            for k in base_m02.bg_hygiene
        }
        _emit("S2_ADV02_bg_unavailable_hygiene", "adversarial", _clone_s2_window(sim, base_m02, bg_hygiene=bad_hygiene))

        base_vfr = sim.simulate_window(by_id["F09_vfr_jitter_120hz"], 9103)
        rng_vfr = random.Random(9103)
        vfr_times = [0.0]
        while vfr_times[-1] < 19.98:
            vfr_times.append(vfr_times[-1] + (1.0 / 24.75) + rng_vfr.uniform(-0.0025, 0.0025))
        vfr_n = len(vfr_times)

        def _resize(seq: Sequence[Any], target_n: int) -> List[Any]:
            return list(seq[:target_n]) if len(seq) >= target_n else list(seq) + [seq[-1]] * (target_n - len(seq))

        _emit("S2_ADV03_vfr_danger_boundary", "adversarial", _clone_s2_window(
            sim, base_vfr,
            times=vfr_times,
            face_rgb=[_resize(roi, vfr_n) for roi in base_vfr.face_rgb],
            bg_aligned_rgb={k: _resize(seq, vfr_n) for k, seq in base_vfr.bg_aligned_rgb.items()},
            bg_low_rgb=_resize(base_vfr.bg_low_rgb, vfr_n),
            rs_row_luma=[_resize(r, vfr_n) for r in base_vfr.rs_row_luma],
        ))

        base_c05 = sim.simulate_window(by_id["C05_clean_dc_unilateral_shadow_bcg"], 9104)
        part_hygiene = dict(base_c05.bg_hygiene)
        for k in ("L1", "L2"):
            if k in part_hygiene:
                part_hygiene[k] = sim.PatchHygieneSample(
                    median_y=248.0, clipped_frac=0.25, skin_frac=0.0,
                    sobel_max_grad=5.0, valid_pixel_count=512, valid_frame_frac=1.0, temporal_mad=1.0,
                )
        _emit("S2_ADV04_partial_bg_clipped", "adversarial", _clone_s2_window(sim, base_c05, bg_hygiene=part_hygiene))

    assert len(py_out) == 46, f"Expected 46 S2 vectors, got {len(py_out)}"
    return py_out


# ---------------------------------------------------------------------------
# S3: Fairness-Calibrated Screen-Glow & Low-CRI CG1-CG6 (68 vectors, 136 evals)
# ---------------------------------------------------------------------------

def _s3_validate_malformed_py(raw_wd: Any) -> bool:
    """Reference fail-closed input contract matching 48cfdd6:cg_gate.mjs."""
    if not isinstance(raw_wd, dict):
        return False
    fps = raw_wd.get("fps", 30.0)
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(fps) or fps <= 0:
        return False
    rois = raw_wd.get("roisMasked")
    bgs = raw_wd.get("bgPatches")
    if not isinstance(rois, list) or len(rois) != 3:
        return False
    if not isinstance(bgs, list) or len(bgs) < 1:
        return False
    n = None
    for grp in (rois, bgs):
        for entry in grp:
            if not isinstance(entry, list) or len(entry) != 3:
                return False
            for ch in entry:
                if not isinstance(ch, list):
                    return False
                if n is None:
                    n = len(ch)
                elif len(ch) != n:
                    return False
                for v in ch:
                    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
                        return False
    if n is None or n < 48:
        return False
    f_clip = raw_wd.get("fClip")
    if f_clip is not None:
        if not isinstance(f_clip, list) or len(f_clip) != 3:
            return False
        for fc in f_clip:
            if isinstance(fc, list):
                if len(fc) != n:
                    return False
                for v in fc:
                    if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
                        return False
            elif isinstance(fc, (int, float)) and not isinstance(fc, bool):
                if not math.isfinite(fc):
                    return False
            else:
                return False
    return True


def _get_nested(obj: Any, dotted: str) -> float:
    cur = obj
    for part in dotted.split("."):
        if isinstance(cur, dict):
            cur = cur[int(part)] if part.isdigit() else cur[part]
        elif isinstance(cur, (list, tuple)):
            cur = cur[int(part)]
        else:
            cur = getattr(cur, part)
    return float(cur)


def _summarize_s3_py(res: Any, obs: Any) -> Dict[str, Any]:
    reasons = list(res.reasons)
    reason_set = set(reasons)
    cg3_tier = 2 if "spectral_tilt" in reason_set else (1 if res.adaptive_mode == "cg3_tier1_pos_plus_gr" else 0)
    return {
        "accepted": bool(res.accepted),
        "bpm": res.bpm,
        "snrDb": res.snr_db,
        "reasons": reasons,
        "adaptiveMode": res.adaptive_mode,
        "droppedForehead": bool(res.dropped_forehead),
        "uxAdvisories": list(res.ux_advisories),
        "invalidInput": False,
        "gates": {
            "awbStep": "awb_step" in reason_set,
            "cg1": "low_light" in reason_set,
            "cg2": "specular_clip" in reason_set,
            "cg3": "spectral_tilt" in reason_set,
            "cg3Tier": cg3_tier,
            "cg4": "monitor_glow" in reason_set,
            "cg5": "spatial_lighting_gradient" in reason_set,
            "cg6Active": len(res.ux_advisories) > 0,
        },
        "scalars": {js_k: _get_nested(obs, py_k) for py_k, js_k in S3_SCALAR_KEYS},
    }


def stream_s3_build_and_eval(s3_mods: Mapping[str, Any], json_path: Path, bin_path: Path) -> Dict[str, Any]:
    """Stream 68 S3 trials to binary f64 + manifest and evaluate Python immediately."""
    scen = s3_mods["scenarios"]
    dsp = s3_mods["dsp"]
    gates = s3_mods["gates"]
    n_frames = dsp.N_FRAMES
    fps = dsp.FPS

    f64 = array.array("d")
    js_manifest: List[Dict[str, Any]] = []
    py_out: Dict[str, Any] = {}

    def _emit_trial(vid: str, group: str, tr: Any) -> None:
        offset = len(f64)
        for r in range(3):
            for c in range(3):
                f64.extend(tr.rois_masked[r][c])
        for k in range(2):
            for c in range(3):
                f64.extend(tr.bg_patches[k][c])
        for r in range(3):
            f64.extend(tr.f_clip[r])
        js_manifest.append({"id": vid, "group": group, "malformed": False, "n": n_frames, "offset": offset, "fps": fps})
        obs = gates.extract_observables(tr)
        cal = gates.evaluate_cg_calibrated(tr, obs)
        verb = gates.evaluate_cg_verbatim(tr, obs)
        py_out[vid] = {
            "malformed": False,
            "cal": _summarize_s3_py(cal, obs),
            "verb": _summarize_s3_py(verb, obs),
        }

    # 60 preregistered scenario windows: all 20 SCENARIO_SPECS x 3 seeds (FST I-II, III-IV, V-VI)
    for spec in scen.SCENARIO_SPECS:
        for seed in (0, 1, 2):
            tr = scen.generate_trial(spec, seed)
            _emit_trial(f"S3_{spec.scenario_id}_s{seed}", "preregistered", tr)

    # 8 adversarial / edge-case windows (1 finite rail-toggle + 7 malformed fail-closed)
    base_tr = scen.generate_trial(scen.SCENARIO_SPECS[14], 77)  # C04 daylight clean
    rail_rois = tuple(
        tuple([255.0 if (t % 2 == 0) else 0.0 for t in range(n_frames)] for _ in range(3))
        for _ in range(3)
    )
    rail_bgs = tuple(
        tuple([255.0 if (t % 2 == 0) else 0.0 for t in range(n_frames)] for _ in range(3))
        for _ in range(2)
    )
    rail_fclip = tuple([0.5 for _ in range(n_frames)] for _ in range(3))
    rail_tr = scen.SyntheticTrial(
        scenario_id="S3_ADV01_rail_0_255",
        group="A",
        seed=9001,
        fst_stratum="FST34",
        hr_true_bpm=base_tr.hr_true_bpm,
        screen_freq_bpm=base_tr.screen_freq_bpm,
        expect_dark_ux=False,
        rois_raw=rail_rois,
        rois_masked=rail_rois,
        f_clip=rail_fclip,
        bg_patches=rail_bgs,
    )
    _emit_trial("S3_ADV01_rail_0_255", "adversarial", rail_tr)

    def _clone_raw(n: int = n_frames) -> Dict[str, Any]:
        return {
            "roisMasked": [[list(c[:n]) for c in r] for r in base_tr.rois_masked],
            "bgPatches": [[list(c[:n]) for c in b] for b in base_tr.bg_patches],
            "fClip": [list(fc[:n]) for fc in base_tr.f_clip],
            "fps": fps,
        }

    malformed_cases: List[Tuple[str, Any]] = []
    w_nan = _clone_raw(); w_nan["roisMasked"][0][0][7] = float("nan")
    malformed_cases.append(("S3_ADV02_nan_roi0_r", w_nan))
    w_inf = _clone_raw(); w_inf["bgPatches"][0][1][120] = float("inf")
    malformed_cases.append(("S3_ADV03_posinf_bg0_g", w_inf))
    w_ninf = _clone_raw(); w_ninf["fClip"][0][15] = float("-inf")
    malformed_cases.append(("S3_ADV04_neginf_fclip", w_ninf))
    w_fps = _clone_raw(); w_fps["fps"] = float("nan")
    malformed_cases.append(("S3_ADV05_nan_fps", w_fps))
    malformed_cases.append(("S3_ADV06_zero_length", _clone_raw(0)))
    malformed_cases.append(("S3_ADV07_short_32", _clone_raw(32)))
    w_mis = _clone_raw(); w_mis["bgPatches"][1][0] = w_mis["bgPatches"][1][0][:590]
    malformed_cases.append(("S3_ADV08_mismatched_bg_len", w_mis))

    for vid, raw_wd in malformed_cases:
        assert not _s3_validate_malformed_py(raw_wd), f"Malformed fixture {vid} unexpectedly passed validation"
        js_manifest.append({"id": vid, "group": "adversarial", "malformed": True, "rawWindow": raw_wd})
        fail_entry = {"accepted": False, "bpm": None, "snrDb": 0.0, "invalidInput": True}
        py_out[vid] = {"malformed": True, "cal": fail_entry, "verb": fail_entry}

    with bin_path.open("wb") as fh:
        f64.tofile(fh)
    json_path.write_text(json.dumps(sanitize_json({"vectors": js_manifest})), encoding="utf-8")

    assert len(py_out) == 68, f"Expected 68 S3 vectors, got {len(py_out)}"
    return py_out


# ---------------------------------------------------------------------------
# S4: detectAwbStep Parity Guard (52 canonical vectors, zero NumPy)
# ---------------------------------------------------------------------------

def verify_macpulse_awb_constants(macpulse_src: str) -> Dict[str, bool]:
    """Verify our pure-stdlib S4 constants match 19f8449:macpulse/features.py verbatim."""
    checks = {
        "mad_to_std_diff": "0.6744897501960817 * np.sqrt(2.0)" in macpulse_src,
        "scale_6": "(6, np.array((0.022, 0.022, 0.035, 0.035), dtype=np.float64))" in macpulse_src,
        "scale_10": "(10, np.array((0.020, 0.020, 0.032, 0.030), dtype=np.float64))" in macpulse_src,
        "w_edge_3": "_AWB_W_EDGE = 3" in macpulse_src,
        "edge_limits": "_AWB_EDGE_LIMITS = np.array((0.040, 0.040, 0.065), dtype=np.float64)" in macpulse_src,
        "z_3roi": "_AWB_Z_3ROI = 3.8" in macpulse_src,
        "z_2roi": "_AWB_Z_2ROI = 4.6" in macpulse_src,
    }
    if not all(checks.values()):
        raise RuntimeError(f"macpulse/features.py AWB constant drift detected: {checks}")
    return checks


def _median_list(vals: Sequence[float]) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n % 2 == 1:
        return float(s[mid])
    return 0.5 * (s[mid - 1] + s[mid])


def _ramp_cancelled_step_1d(m: Sequence[float], w: int) -> List[float]:
    m_len = len(m) - w
    if m_len <= 0:
        return []
    center = [m[i + w] - m[i] for i in range(m_len)]
    if m_len < 2 * w:
        return center
    out = [0.0] * m_len
    for i in range(m_len):
        if i < w:
            flank = m[i + 2 * w] - m[i + w]
        elif i >= m_len - w:
            flank = m[i] - m[i - w]
        else:
            flank = 0.5 * ((m[i] - m[i - w]) + (m[i + 2 * w] - m[i + w]))
        c = center[i]
        sign_c = 1.0 if c > 0.0 else (-1.0 if c < 0.0 else 0.0)
        ramp = max(0.0, sign_c * flank)
        out[i] = sign_c * max(0.0, abs(c) - ramp)
    return out


def _awb_quorum_triggered_py(
    step_flat: Sequence[float],
    m_len: int,
    num_ch: int,
    sigma_step: Sequence[float],
    abs_limits: Sequence[float],
) -> bool:
    if m_len <= 0:
        return False
    for c in range(num_ch):
        lim = abs_limits[c]
        thr30 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3])
        thr31 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3 + 1])
        thr32 = max(lim, _AWB_Z_3ROI * sigma_step[c * 3 + 2])
        thr20 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3])
        thr21 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3 + 1])
        thr22 = max(lim, _AWB_Z_2ROI * sigma_step[c * 3 + 2])
        for i in range(m_len):
            off = (i * num_ch + c) * 3
            v0, v1, v2 = step_flat[off], step_flat[off + 1], step_flat[off + 2]
            if v0 > thr30 and v1 > thr31 and v2 > thr32:
                return True
            if v0 < -thr30 and v1 < -thr31 and v2 < -thr32:
                return True
            p0, p1, p2 = v0 > thr20, v1 > thr21, v2 > thr22
            if (p0 and p1) or (p0 and p2) or (p1 and p2):
                return True
            n0, n1, n2 = v0 < -thr20, v1 < -thr21, v2 < -thr22
            if (n0 and n1) or (n0 and n2) or (n1 and n2):
                return True
    return False


def _summarize_flat(arr: Sequence[float]) -> Dict[str, Any]:
    max_abs = 0.0
    sum_sq = 0.0
    total = 0.0
    for v in arr:
        av = abs(v)
        if av > max_abs:
            max_abs = av
        sum_sq += v * v
        total += v
    return {"len": len(arr), "max_abs": max_abs, "l2": math.sqrt(sum_sq), "sum": total}


def compute_awb_step_metrics_py(rgb: Any) -> Dict[str, Any]:
    """Pure-stdlib exact mirror of 19f8449:macpulse/features.py::detect_awb_step + intermediates."""
    if not isinstance(rgb, (list, tuple)) or len(rgb) == 0:
        return {"triggered": True, "metrics_triggered": True, "invalid": True, "sigma": None, "scales": [], "edge": None}
    t_len = len(rgb)
    ch = [[0.0] * t_len for _ in range(12)]  # ch[c*3 + r][t]
    for t in range(t_len):
        frame = rgb[t]
        if not isinstance(frame, (list, tuple)) or len(frame) != 3:
            return {"triggered": True, "metrics_triggered": True, "invalid": True, "sigma": None, "scales": [], "edge": None}
        for r in range(3):
            px = frame[r]
            if not isinstance(px, (list, tuple)) or len(px) != 3:
                return {"triggered": True, "metrics_triggered": True, "invalid": True, "sigma": None, "scales": [], "edge": None}
            rv, gv, bv = px[0], px[1], px[2]
            if (
                not isinstance(rv, (int, float)) or isinstance(rv, bool) or not math.isfinite(rv)
                or not isinstance(gv, (int, float)) or isinstance(gv, bool) or not math.isfinite(gv)
                or not isinstance(bv, (int, float)) or isinstance(bv, bool) or not math.isfinite(bv)
            ):
                return {"triggered": True, "metrics_triggered": True, "invalid": True, "sigma": None, "scales": [], "edge": None}
            lr = math.log(rv if rv > 1.0 else 1.0)
            lg = math.log(gv if gv > 1.0 else 1.0)
            lb = math.log(bv if bv > 1.0 else 1.0)
            ch[0 * 3 + r][t] = lr - lg
            ch[1 * 3 + r][t] = lb - lg
            ch[2 * 3 + r][t] = lr - lb
            ch[3 * 3 + r][t] = lg

    if t_len < 2 * _AWB_W_EDGE:
        return {"triggered": False, "metrics_triggered": False, "invalid": False, "sigma": None, "scales": [], "edge": None}

    sigma = [0.0] * 12
    cs: List[List[float]] = []
    for k in range(12):
        arr = ch[k]
        d1 = [arr[i + 1] - arr[i] for i in range(t_len - 1)]
        m1 = _median_list(d1)
        s1 = _median_list([abs(v - m1) for v in d1]) / _AWB_MAD_TO_STD_DIFF
        if t_len >= 4:
            d2 = [arr[i + 2] - arr[i] for i in range(t_len - 2)]
            m2 = _median_list(d2)
            s2 = _median_list([abs(v - m2) for v in d2]) / _AWB_MAD_TO_STD_DIFF
        else:
            s2 = s1
        sigma[k] = max(s1, s2, 1e-4)
        p = [0.0] * (t_len + 1)
        acc = 0.0
        for t in range(t_len):
            acc += arr[t]
            p[t + 1] = acc
        cs.append(p)

    any_triggered = False
    scales_out: List[Dict[str, Any]] = []
    for w, lims in _AWB_SCALES:
        m_len = max(0, t_len - 2 * w + 1)
        inv_w = 1.0 / float(w)
        step_by_k = []
        for k in range(12):
            p = cs[k]
            m = [(p[i + w] - p[i]) * inv_w for i in range(t_len - w + 1)]
            step_by_k.append(_ramp_cancelled_step_1d(m, w))
        step_flat = [0.0] * (m_len * 12)
        for i in range(m_len):
            base = i * 12
            for k in range(12):
                step_flat[base + k] = step_by_k[k][i]
        scale_factor = math.sqrt(2.0 / float(w))
        sigma_step = [s * scale_factor for s in sigma]
        sc_trig = _awb_quorum_triggered_py(step_flat, m_len, 4, sigma_step, lims)
        if sc_trig:
            any_triggered = True
        scales_out.append({
            "w": w,
            "mLen": m_len,
            "triggered": sc_trig,
            "step_summary": _summarize_flat(step_flat),
            "sigma_step": sigma_step,
        })

    w_e = _AWB_W_EDGE
    w_min = _AWB_SCALES[0][0]
    e_set = set(range(w_e, min(w_min + 1, t_len - w_e + 1)))
    e_set.update(range(max(w_e, t_len - w_min), t_len - w_e + 1))
    e_idx = sorted(e_set)
    inv_we = 1.0 / float(w_e)
    m_e = [[(cs[k][i + w_e] - cs[k][i]) * inv_we for i in range(t_len - w_e + 1)] for k in range(9)]
    step_e = [0.0] * (len(e_idx) * 9)
    for idx_i, pos in enumerate(e_idx):
        base = idx_i * 9
        for k in range(9):
            step_e[base + k] = m_e[k][pos] - m_e[k][pos - w_e]
    edge_factor = math.sqrt(2.0 / float(w_e))
    sigma_e = [sigma[k] * edge_factor for k in range(9)]
    edge_trig = _awb_quorum_triggered_py(step_e, len(e_idx), 3, sigma_e, _AWB_EDGE_LIMITS)
    if edge_trig:
        any_triggered = True

    return {
        "triggered": any_triggered,
        "metrics_triggered": any_triggered,
        "invalid": False,
        "sigma": sigma,
        "scales": scales_out,
        "edge": {
            "w": w_e,
            "count": len(e_idx),
            "triggered": edge_trig,
            "step_summary": _summarize_flat(step_e),
            "sigma_step": sigma_e,
        },
    }


def _gen_awb_base(
    n: int,
    seed: int,
    dc: Tuple[float, float, float] = (140.0, 110.0, 90.0),
    bpm: float = 72.0,
    bvp_amp: float = 0.004,
    noise_sd: float = 0.0012,
) -> List[List[List[float]]]:
    rng = random.Random(seed)
    rgb: List[List[List[float]]] = []
    roi_offsets = ((1.02, 1.00, 0.98), (0.99, 1.01, 1.00), (0.97, 0.99, 1.02))
    for t in range(n):
        sec = t / 30.0
        pulse = math.sin(2.0 * math.pi * (bpm / 60.0) * sec)
        resp = 0.0015 * math.sin(2.0 * math.pi * 0.22 * sec)
        frame: List[List[float]] = []
        for r in range(3):
            ro = roi_offsets[r]
            rv = dc[0] * ro[0] * (1.0 + 0.35 * bvp_amp * pulse + resp + rng.gauss(0.0, noise_sd))
            gv = dc[1] * ro[1] * (1.0 + 1.00 * bvp_amp * pulse + resp + rng.gauss(0.0, noise_sd))
            bv = dc[2] * ro[2] * (1.0 + 0.55 * bvp_amp * pulse + resp + rng.gauss(0.0, noise_sd))
            frame.append([max(1.0, rv), max(1.0, gv), max(1.0, bv)])
        rgb.append(frame)
    return rgb


def build_s4_fixtures(bin_path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    f64 = array.array("d")
    js_manifest: List[Dict[str, Any]] = []
    py_items: List[Dict[str, Any]] = []

    def add_packed(vid: str, group: str, rgb: List[List[List[float]]]) -> None:
        offset = len(f64)
        for frame in rgb:
            for px in frame:
                f64.extend(px)
        js_manifest.append({"id": vid, "group": group, "tLen": len(rgb), "offset": offset})
        py_items.append({"id": vid, "group": group, "rgb": rgb, "packed": True})

    def add_raw(vid: str, group: str, raw_rgb: Any) -> None:
        js_manifest.append({"id": vid, "group": group, "rawRgb": raw_rgb})
        py_items.append({"id": vid, "group": group, "rgb": raw_rgb, "packed": False})

    # 16 clean & physiological windows (6 FST static + 6 rPPG BPMs + 4 smooth ramps)
    fst_dcs = [
        ("S4_CLN01_fst1", (215.0, 178.0, 152.0)),
        ("S4_CLN02_fst2", (192.0, 155.0, 130.0)),
        ("S4_CLN03_fst3", (162.0, 126.0, 102.0)),
        ("S4_CLN04_fst4", (126.0, 96.0, 74.0)),
        ("S4_CLN05_fst5", (84.0, 62.0, 46.0)),
        ("S4_CLN06_fst6", (48.0, 36.0, 26.0)),
    ]
    for idx, (vid, dc) in enumerate(fst_dcs):
        add_packed(vid, "clean", _gen_awb_base(600, 4100 + idx, dc=dc, bvp_amp=0.0025, noise_sd=0.0010))

    for idx, bpm in enumerate((48.0, 60.0, 75.0, 96.0, 120.0, 165.0)):
        add_packed(f"S4_CLN{7 + idx:02d}_bpm_{int(bpm)}", "clean", _gen_awb_base(600, 4200 + idx, bpm=bpm, bvp_amp=0.005))

    # 4 smooth ramps (linear luma, linear color temp, slow sine luma, quadratic drift)
    for idx, mode in enumerate(("lin_luma", "lin_ct", "sine_luma", "quad_ct")):
        rgb = _gen_awb_base(600, 4300 + idx, bvp_amp=0.003, noise_sd=0.0010)
        for t in range(600):
            u = t / 599.0
            for r in range(3):
                if mode == "lin_luma":
                    g = 1.0 + 0.12 * u
                    rgb[t][r] = [rgb[t][r][0] * g, rgb[t][r][1] * g, rgb[t][r][2] * g]
                elif mode == "lin_ct":
                    rgb[t][r][0] *= 1.0 + 0.10 * u
                    rgb[t][r][2] *= 1.0 - 0.08 * u
                elif mode == "sine_luma":
                    g = 1.0 + 0.04 * math.sin(2.0 * math.pi * 0.15 * (t / 30.0))
                    rgb[t][r] = [rgb[t][r][0] * g, rgb[t][r][1] * g, rgb[t][r][2] * g]
                else:
                    rgb[t][r][0] *= 1.0 + 0.06 * (u * u)
                    rgb[t][r][2] *= 1.0 - 0.05 * (u * u)
        add_packed(f"S4_CLN{13 + idx:02d}_ramp_{mode}", "clean", rgb)

    # 16 AWB / AE step triggers
    trigger_specs = [
        ("S4_TRG01_rg_pos_3roi_t300", 300, (0, 1, 2), (1.06, 1.00, 1.00), 0.0010),
        ("S4_TRG02_rg_neg_3roi_t250", 250, (0, 1, 2), (0.94, 1.00, 1.00), 0.0010),
        ("S4_TRG03_bg_pos_3roi_t320", 320, (0, 1, 2), (1.00, 1.00, 1.06), 0.0010),
        ("S4_TRG04_bg_neg_3roi_t180", 180, (0, 1, 2), (1.00, 1.00, 0.94), 0.0010),
        ("S4_TRG05_rb_ct_warm_t300", 300, (0, 1, 2), (1.05, 1.00, 0.95), 0.0010),
        ("S4_TRG06_rb_ct_cool_t400", 400, (0, 1, 2), (0.95, 1.00, 1.05), 0.0010),
        ("S4_TRG07_ae_g_pos_t280", 280, (0, 1, 2), (1.08, 1.08, 1.08), 0.0010),
        ("S4_TRG08_ae_g_neg_t350", 350, (0, 1, 2), (0.92, 0.92, 0.92), 0.0010),
        ("S4_TRG09_2roi_rg_01", 300, (0, 1), (1.06, 1.00, 1.00), 0.0010),
        ("S4_TRG10_2roi_bg_12", 290, (1, 2), (1.00, 1.00, 1.07), 0.0010),
        ("S4_TRG11_2roi_ae_02", 210, (0, 2), (1.08, 1.08, 1.08), 0.0010),
        ("S4_TRG12_edge_left_t4", 4, (0, 1, 2), (1.10, 1.00, 0.93), 0.0010),
        ("S4_TRG13_edge_right_t596", 596, (0, 1, 2), (1.00, 1.00, 1.11), 0.0010),
        ("S4_TRG14_edge_2roi_left_t5", 5, (0, 1), (1.12, 1.00, 0.92), 0.0010),
        ("S4_TRG15_w10_subtle_3roi", 300, (0, 1, 2), (1.028, 1.00, 1.00), 0.0005),
        ("S4_TRG16_noisy_strong_step", 300, (0, 1, 2), (1.18, 1.00, 0.88), 0.0080),
    ]
    for idx, (vid, t0, rois, mults, nsd) in enumerate(trigger_specs):
        rgb = _gen_awb_base(600, 4400 + idx, noise_sd=nsd)
        for t in range(t0, 600):
            for r in rois:
                rgb[t][r][0] *= mults[0]
                rgb[t][r][1] *= mults[1]
                rgb[t][r][2] *= mults[2]
        add_packed(vid, "trigger", rgb)

    # 8 non-triggering distractors
    # DIS01-02: single-ROI glitch (fails 2-of-3 quorum)
    for idx, r_only in enumerate((0, 2)):
        rgb = _gen_awb_base(600, 4500 + idx, noise_sd=0.0012)
        for t in range(300, 600):
            rgb[t][r_only][0] *= 1.15
            rgb[t][r_only][2] *= 0.85
        add_packed(f"S4_DIS{idx + 1:02d}_single_roi_{r_only}", "distractor", rgb)

    # DIS03-04: opposing-sign ROIs (fails sign coherence)
    for idx, mults in enumerate((((1.08, 1.0, 1.0), (0.92, 1.0, 1.0), (1.0, 1.0, 1.0)), ((1.0, 1.0, 1.09), (1.0, 1.0, 0.91), (1.0, 1.0, 1.0)))):
        rgb = _gen_awb_base(600, 4510 + idx, noise_sd=0.0012)
        for t in range(300, 600):
            for r in range(3):
                for c in range(3):
                    rgb[t][r][c] *= mults[r][c]
        add_packed(f"S4_DIS{idx + 3:02d}_opposing_sign", "distractor", rgb)

    # DIS05: tiny sub-abs-limit step (+0.8% ln(R/G) < 0.020)
    rgb_tiny = _gen_awb_base(600, 4520, noise_sd=0.0005)
    for t in range(300, 600):
        for r in range(3):
            rgb_tiny[t][r][0] *= 1.008
    add_packed("S4_DIS05_below_abs_limit", "distractor", rgb_tiny)

    # DIS06: high-noise stationary jitter (adaptive MAD raises threshold)
    add_packed("S4_DIS06_high_noise_stationary", "distractor", _gen_awb_base(600, 4521, noise_sd=0.015))

    # DIS07: short window t_len = 5 < 2 * W_EDGE (6) -> returns False
    add_packed("S4_DIS07_short_len_5", "distractor", _gen_awb_base(5, 4522, noise_sd=0.001))

    # DIS08: minimum valid window t_len = 6 clean
    add_packed("S4_DIS08_min_len_6_clean", "distractor", _gen_awb_base(6, 4523, noise_sd=0.0005))

    # 12 adversarial / fail-closed edge cases
    base_short = _gen_awb_base(48, 4600, noise_sd=0.001)
    def _clone_rgb(src: List[List[List[float]]]) -> List[List[List[float]]]:
        return [[list(px) for px in fr] for fr in src]

    r_nan0 = _clone_rgb(base_short); r_nan0[0][0][0] = float("nan")
    add_raw("S4_ADV01_nan_start", "adversarial", r_nan0)
    r_nanm = _clone_rgb(base_short); r_nanm[24][1][1] = float("nan")
    add_raw("S4_ADV02_nan_mid", "adversarial", r_nanm)
    r_nane = _clone_rgb(base_short); r_nane[47][2][2] = float("nan")
    add_raw("S4_ADV03_nan_end", "adversarial", r_nane)
    r_pinf = _clone_rgb(base_short); r_pinf[10][0][2] = float("inf")
    add_raw("S4_ADV04_posinf", "adversarial", r_pinf)
    r_ninf = _clone_rgb(base_short); r_ninf[20][2][0] = float("-inf")
    add_raw("S4_ADV05_neginf", "adversarial", r_ninf)
    # Finite <= 1.0 clamped to log(1.0) = 0.0 (zero & negative pixel values)
    r_zero = [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(48)]
    add_raw("S4_ADV06_all_zero_clamped", "adversarial", r_zero)
    r_neg = [[[-5.0, -2.0, 0.5] for _ in range(3)] for _ in range(48)]
    add_raw("S4_ADV07_neg_clamped", "adversarial", r_neg)
    add_raw("S4_ADV08_empty_array", "adversarial", [])
    add_raw("S4_ADV09_wrong_roi_count", "adversarial", [[fr[0], fr[1]] for fr in base_short])
    add_raw("S4_ADV10_wrong_ch_count", "adversarial", [[[px[0], px[1]] for px in fr] for fr in base_short])
    r_rag = _clone_rgb(base_short); r_rag[12] = [r_rag[12][0]]
    add_raw("S4_ADV11_ragged_frame", "adversarial", r_rag)
    add_raw("S4_ADV12_null_input", "adversarial", None)

    with bin_path.open("wb") as fh:
        f64.tofile(fh)

    assert len(py_items) == 52, f"Expected 52 S4 vectors, got {len(py_items)}"
    return js_manifest, py_items


def eval_s4_python(s3_dsp: Any, py_items: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Evaluate S4 using pure-stdlib macpulse mirror AND cross-check staged 48cfdd6:dsp.py."""
    out: Dict[str, Any] = {}
    for item in py_items:
        vid = item["id"]
        rgb = item["rgb"]
        res = compute_awb_step_metrics_py(rgb)
        # Cross-check against staged 48cfdd6:experiments/screen_glow_gate/dsp.py::detect_awb_step
        # for every well-formed (T, 3, 3) list
        if isinstance(rgb, list) and len(rgb) > 0 and all(
            isinstance(fr, list) and len(fr) == 3 and all(isinstance(px, list) and len(px) == 3 for px in fr)
            for fr in rgb
        ):
            rois_rgb = tuple(
                (
                    [fr[r][0] for fr in rgb],
                    [fr[r][1] for fr in rgb],
                    [fr[r][2] for fr in rgb],
                )
                for r in range(3)
            )
            dsp_trig = bool(s3_dsp.detect_awb_step(rois_rgb))
            if dsp_trig != res["triggered"]:
                raise AssertionError(
                    f"Internal Python S4 cross-check mismatch on {vid}: "
                    f"macpulse_mirror={res['triggered']} vs 48cfdd6:dsp.py={dsp_trig}"
                )
        out[vid] = res
    return out


# ---------------------------------------------------------------------------
# S5: Pure-stdlib Python oracle for BLE 0x180D/0x2A37, RR-HRV & Correlation
# ---------------------------------------------------------------------------

BLE_RR_TICK_MS = 1000.0 / 1024.0
BLE_MIN_PLAUSIBLE_BPM = 25
BLE_MAX_PLAUSIBLE_BPM = 240
BLE_MIN_PLAUSIBLE_RR_MS = 200.0
BLE_MAX_PLAUSIBLE_RR_MS = 3000.0
BLE_BODY_SENSOR_LOCATIONS = ("other", "chest", "wrist", "finger", "hand", "ear_lobe", "foot")

DEFAULT_HRV_CONFIG = {
    "minRrMs": 300.0,
    "maxRrMs": 2000.0,
    "malikRelThreshold": 0.20,
    "medianWindowBeats": 11,
    "qdWindowBeats": 91,
    "ltAlpha": 5.2,
    "ltC1": 0.13,
    "ltC2": 0.17,
    "th1MinMs": 25.0,
    "th2MinMs": 25.0,
    "maxArtifactFraction": 0.10,
    "minCleanDurationMs": 60000.0,
    "minContiguousPairs": 25,
    "maxGapMs": 5000.0,
    "missedBeatRatio": 1.75,
    "windowRetentionMs": 1800000.0,
    "analysisWindowMs": 300000.0,
}

CORR_PROFILES = {
    "workout": "Apple Watch · workout (~5 s)",
    "desk": "Apple Watch · desk (~30 s)",
    "oura": "Oura · daytime (~5 min)",
    "health": "Health export · variable cadence",
}


class PyBleError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def py_parse_bsl(raw_bytes: Sequence[int]) -> Dict[str, Any]:
    buf = bytes(raw_bytes)
    if len(buf) < 1:
        raise PyBleError("ERR_PACKET_TOO_SHORT")
    code = buf[0]
    loc = BLE_BODY_SENSOR_LOCATIONS[code] if code < len(BLE_BODY_SENSOR_LOCATIONS) else "reserved"
    return {"code": code, "location": loc}


def py_parse_hrm(raw_bytes: Sequence[int], strict: bool = True) -> Dict[str, Any]:
    buf = bytes(raw_bytes)
    n = len(buf)
    if n < 2:
        raise PyBleError("ERR_PACKET_TOO_SHORT")
    flags = buf[0]
    is16 = (flags & 0x01) != 0
    contact_bits = (flags >> 1) & 0x03
    contact_supported = (contact_bits & 0x02) != 0
    contact_detected = ((contact_bits & 0x01) == 1) if contact_supported else None
    contact_ok = contact_detected if contact_supported else None
    energy_present = (flags & 0x08) != 0
    rr_present = (flags & 0x10) != 0
    reserved_flags = (flags & 0xE0) >> 5

    offset = 1
    if is16:
        if n < 3:
            raise PyBleError("ERR_TRUNCATED_HR16")
        bpm = struct.unpack_from("<H", buf, offset)[0]
        offset += 2
    else:
        bpm = buf[offset]
        offset += 1

    energy_kj: Optional[int] = None
    if energy_present:
        if offset + 2 > n:
            raise PyBleError("ERR_TRUNCATED_ENERGY")
        energy_kj = struct.unpack_from("<H", buf, offset)[0]
        offset += 2

    rr_raw: List[int] = []
    rr_ms: List[float] = []
    trailing = 0
    if rr_present:
        rem = n - offset
        if rem == 0:
            raise PyBleError("ERR_MISSING_RR")
        if rem % 2 != 0:
            raise PyBleError("ERR_ODD_RR_BYTES")
        while offset < n:
            val = struct.unpack_from("<H", buf, offset)[0]
            rr_raw.append(val)
            rr_ms.append(val * BLE_RR_TICK_MS)
            offset += 2
    else:
        trailing = n - offset
        if trailing > 0 and strict:
            raise PyBleError("ERR_TRAILING_BYTES")

    return {
        "flags": flags,
        "hrFormat": "uint16" if is16 else "uint8",
        "bpm": bpm,
        "plausibleBpm": BLE_MIN_PLAUSIBLE_BPM <= bpm <= BLE_MAX_PLAUSIBLE_BPM,
        "contactBits": contact_bits,
        "contactSupported": contact_supported,
        "contactDetected": contact_detected,
        "contactOk": contact_ok,
        "energyPresent": energy_present,
        "energyExpendedKj": energy_kj,
        "rrPresent": rr_present,
        "rrIntervalsRaw": rr_raw,
        "rrMs": rr_ms,
        "reservedFlags": reserved_flags,
        "trailingBytes": trailing,
        "byteLength": n,
    }


def py_reconstruct_beats(end_ms: float, rr_ms: Sequence[float]) -> List[Dict[str, Any]]:
    if not math.isfinite(end_ms):
        raise PyBleError("ERR_INVALID_TIMESTAMP")
    if not rr_ms:
        return []
    beats: List[Optional[Dict[str, Any]]] = [None] * len(rr_ms)
    cursor = float(end_ms)
    for i in range(len(rr_ms) - 1, -1, -1):
        iv = float(rr_ms[i])
        approx_end = cursor
        approx_start = cursor - iv
        beats[i] = {
            "beatIndex": i,
            "intervalMs": iv,
            "approxStartMs": approx_start,
            "approxEndMs": approx_end,
            "plausibleRr": math.isfinite(iv) and BLE_MIN_PLAUSIBLE_RR_MS <= iv <= BLE_MAX_PLAUSIBLE_RR_MS,
        }
        cursor = approx_start
    return beats  # type: ignore[return-value]


def py_normalize_ble_source(device_name: Any) -> str:
    name = ("" if device_name is None else str(device_name)).strip()
    if not name:
        return "ble_hr:generic"
    if re.search(r"polar\s*h10\b", name, re.I):
        return "ble_hr:polar_h10"
    if re.search(r"polar\s*(?:verity\s*)?sense\b", name, re.I):
        return "ble_hr:polar_verity_sense"
    if re.search(r"\bpolar\b", name, re.I):
        return "ble_hr:polar"
    if re.search(r"\b(garmin|forerunner|fenix|epix|venu|instinct|vivoactive|hrm[\s-]?(?:pro|dual|fit|swim|run))\b", name, re.I):
        return "ble_hr:garmin"
    if re.search(r"\b(wahoo|tickr)\b", name, re.I):
        return "ble_hr:wahoo_tickr"
    if re.search(r"\b(coospo|h808s?|hw9|hw807|hw706)\b", name, re.I):
        return "ble_hr:coospo"
    return "ble_hr:generic"


def py_to_correlation_record(
    parsed: Mapping[str, Any],
    end_ms: float,
    prev_end_ms: Optional[float],
    source: str,
    max_gap_ms: float = 5000.0,
) -> List[Any]:
    end = _js_round(end_ms)
    rr_ms = list(parsed["rrMs"])
    if prev_end_ms is not None and math.isfinite(prev_end_ms):
        prev_r = _js_round(prev_end_ms)
        if end > prev_r and (end - prev_r) <= max_gap_ms:
            start = prev_r
        else:
            valid_sum = sum(
                ms for ms in rr_ms
                if math.isfinite(ms) and BLE_MIN_PLAUSIBLE_RR_MS <= ms <= BLE_MAX_PLAUSIBLE_RR_MS
            )
            start = min(end, end - _js_round(valid_sum)) if valid_sum > 0 else end
    elif rr_ms:
        valid_sum = sum(
            ms for ms in rr_ms
            if math.isfinite(ms) and BLE_MIN_PLAUSIBLE_RR_MS <= ms <= BLE_MAX_PLAUSIBLE_RR_MS
        )
        start = min(end, end - _js_round(valid_sum)) if valid_sum > 0 else end
    else:
        start = end

    contact_ok = parsed["contactOk"] if isinstance(parsed["contactOk"], bool) else None
    norm_src = source if isinstance(source, str) and source.startswith("ble_hr:") else py_normalize_ble_source(source)
    return [start, end, parsed["bpm"], rr_ms, contact_ok, norm_src]


def py_get_hr_gating_reason(rec: Sequence[Any]) -> Optional[str]:
    bpm, contact_ok = rec[2], rec[4]
    if contact_ok is False:
        return "no_contact"
    if bpm <= 0 or bpm > 300:
        return "invalid_bpm"
    return None


def py_to_wearable_tuple(rec: Sequence[Any]) -> Optional[List[Any]]:
    if py_get_hr_gating_reason(rec) is not None:
        return None
    return [rec[0], rec[1], rec[2], rec[5]]


def py_to_correlation_sample(rec: Sequence[Any]) -> Optional[Dict[str, Any]]:
    if py_get_hr_gating_reason(rec) is not None:
        return None
    return {
        "timestampMs": rec[1],
        "startMs": rec[0],
        "endMs": rec[1],
        "bpm": rec[2],
        "rrMs": list(rec[3]),
        "contactOk": rec[4],
        "source": rec[5],
    }


def py_wearable_tuples_to_samples(tuples: Sequence[Sequence[Any]], bounds: Mapping[str, Any]) -> List[Dict[str, Any]]:
    win_start = bounds["start"]["wall"]
    win_end = bounds["end"]["wall"]
    out = []
    for s, e, bpm, src in tuples:
        if s <= win_end and e >= win_start:
            out.append({
                "timestampMs": (max(s, win_start) + min(e, win_end)) / 2.0,
                "bpm": bpm,
                "source": src,
            })
    return out


# ---- RR-HRV pure-Python oracle (exact match to 19f8449:webapp/public/rr_hrv_engine.mjs) ----

def _percentile_sorted(sorted_vals: Sequence[float], p: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    pos = p * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    frac = pos - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _slice_median(vals: Sequence[float], start: int, end: int) -> float:
    if end <= start:
        return 0.0
    buf = sorted(vals[start:end])
    return _percentile_sorted(buf, 0.5)


def _slice_abs_qd(vals: Sequence[float], start: int, end: int) -> float:
    if end - start <= 1:
        return 0.0
    buf = sorted(abs(vals[i]) for i in range(start, end))
    return (_percentile_sorted(buf, 0.75) - _percentile_sorted(buf, 0.25)) / 2.0


def _window_bounds(index: int, total: int, win_size: int) -> Tuple[int, int]:
    if total <= win_size:
        return (0, total)
    half = win_size // 2
    start = max(0, min(index - half, total - win_size))
    return (start, start + win_size)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _ble_tick_to_ms(tick: Any) -> float:
    if not _is_num(tick) or not math.isfinite(tick) or tick < 0:
        return float("nan")
    return float(tick) * BLE_RR_TICK_MS


def _is_ble_tuple(item: Any) -> bool:
    return (
        isinstance(item, list)
        and len(item) >= 5
        and _is_num(item[0])
        and _is_num(item[1])
        and isinstance(item[3], list)
    )


def py_compute_hrv_from_rr(inp: Any, options: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    cfg = dict(DEFAULT_HRV_CONFIG)
    if options:
        cfg.update(options)
    units = "ble_ticks" if cfg.get("units") == "ble_ticks" else "ms"

    beats: List[Dict[str, Any]] = []
    gap_events: List[Dict[str, Any]] = []

    if isinstance(inp, list) and len(inp) > 0:
        first = inp[0]
        is_plain = _is_num(first) or first is None
        if is_plain:
            for raw in inp:
                if not _is_num(raw):
                    rr_val = float("nan")
                elif units == "ble_ticks":
                    rr_val = _ble_tick_to_ms(raw)
                else:
                    rr_val = float(raw)
                beats.append({"rrMs": rr_val, "contactOk": None, "gapBefore": False, "timestampMs": None})
        else:
            last_rr_end: Optional[float] = None
            pending_contact_break = False
            for item in inp:
                if not isinstance(item, (list, dict)):
                    beats.append({"rrMs": float("nan"), "contactOk": None, "gapBefore": False, "timestampMs": None})
                    continue
                pkt_end: Optional[float] = None
                pkt_rr: List[Any] = []
                contact_ok: Any = None
                if _is_ble_tuple(item):
                    pkt_end = float(item[1]) if math.isfinite(item[1]) else None
                    pkt_rr = item[3]
                    contact_ok = item[4]
                elif isinstance(item, dict):
                    for k in ("timestampMs", "endMs", "end"):
                        if _is_num(item.get(k)) and math.isfinite(item[k]):
                            pkt_end = float(item[k])
                            break
                    if isinstance(item.get("rrMs"), list):
                        pkt_rr = item["rrMs"]
                    elif isinstance(item.get("rrIntervalsRaw"), list):
                        pkt_rr = [_ble_tick_to_ms(t) for t in item["rrIntervalsRaw"]]
                    elif _is_num(item.get("rrMs")):
                        pkt_rr = [item["rrMs"]]
                    contact_ok = item.get("contactOk", None)
                if not pkt_rr:
                    if contact_ok is False and len(beats) > 0:
                        pending_contact_break = True
                    continue
                pkt_sum = sum(float(v) for v in pkt_rr if _is_num(v) and math.isfinite(v) and v > 0)
                gap_before_first = pending_contact_break
                pending_contact_break = False
                if pkt_end is not None and last_rr_end is not None and pkt_end > last_rr_end:
                    gap_ms = (pkt_end - last_rr_end) - pkt_sum
                    if gap_ms > cfg["maxGapMs"]:
                        gap_before_first = True
                        gap_events.append({"gapMs": gap_ms, "afterBeatIndex": len(beats) - 1})
                for k_i, raw in enumerate(pkt_rr):
                    if not _is_num(raw):
                        rr_val = float("nan")
                    elif units == "ble_ticks":
                        rr_val = _ble_tick_to_ms(raw)
                    else:
                        rr_val = float(raw)
                    beats.append({
                        "rrMs": rr_val,
                        "contactOk": contact_ok,
                        "gapBefore": gap_before_first if k_i == 0 else False,
                        "timestampMs": pkt_end,
                    })
                if pkt_end is not None:
                    last_rr_end = pkt_end

    total_n = len(beats)
    breakdown = {
        "noContact": 0, "invalidValue": 0, "outOfRange": 0, "malikRelative": 0,
        "ltMrr": 0, "ltDrr": 0, "pairwiseMalik": 0, "ectopic": 0, "missedBeat": 0,
        "estimatedGapBeats": 0, "gapCount": len(gap_events), "gapDurationMs": 0.0,
    }
    if total_n == 0:
        return {
            "status": "abstain", "valid": False, "abstentionReasons": ["NO_VALID_DATA"],
            "windowTier": "insufficient", "rmssdMs": None, "lnRmssd": None, "sdnnMs": None,
            "meanNnMs": None, "meanHrBpm": None, "cleanDurationMs": 0.0, "totalDurationMs": 0.0,
            "cleanBeatCount": 0, "totalBeatCount": 0, "contiguousPairCount": 0, "artifactCount": 0,
            "effectiveTotalBeatCount": 0, "artifactFraction": 1.0, "artifactBreakdown": breakdown,
        }

    rejected = [0] * total_n
    reject_reason: List[Optional[str]] = [None] * total_n
    stage1_idx: List[int] = []
    stage1_rr: List[float] = []
    total_dur = 0.0

    for i, b in enumerate(beats):
        rr = b["rrMs"]
        if math.isfinite(rr) and rr > 0:
            total_dur += rr
        if b["contactOk"] is False:
            rejected[i] = 1; reject_reason[i] = "NO_CONTACT"; breakdown["noContact"] += 1; continue
        if not math.isfinite(rr) or rr <= 0:
            rejected[i] = 1; reject_reason[i] = "INVALID_VALUE"; breakdown["invalidValue"] += 1; continue
        if rr < cfg["minRrMs"] or rr > cfg["maxRrMs"]:
            rejected[i] = 1; reject_reason[i] = "OUT_OF_RANGE"; breakdown["outOfRange"] += 1; continue
        stage1_idx.append(i)
        stage1_rr.append(rr)

    k_len = len(stage1_idx)
    stream_med = _slice_median(stage1_rr, 0, k_len) if k_len > 0 else 800.0
    for i in range(total_n):
        if reject_reason[i] == "OUT_OF_RANGE" and beats[i]["rrMs"] > cfg["maxRrMs"] and beats[i]["rrMs"] >= cfg["missedBeatRatio"] * stream_med:
            breakdown["missedBeat"] += 1
    for g in gap_events:
        gap_ms = g["gapMs"]
        breakdown["gapDurationMs"] += gap_ms
        est = max(1, _js_round(gap_ms / max(300.0, stream_med)))
        breakdown["estimatedGapBeats"] += est

    if k_len > 0:
        med_rr = [0.0] * k_len
        m_rr = [0.0] * k_len
        d_rr = [0.0] * k_len
        contig_prev = [0] * k_len
        for j in range(k_len):
            ms, me = _window_bounds(j, k_len, int(cfg["medianWindowBeats"]))
            med = _slice_median(stage1_rr, ms, me)
            med_rr[j] = med
            m_rr[j] = stage1_rr[j] - med
            oi = stage1_idx[j]
            poi = stage1_idx[j - 1] if j > 0 else -2
            is_c = j > 0 and oi == poi + 1 and not beats[oi]["gapBefore"]
            contig_prev[j] = 1 if is_c else 0
            d_rr[j] = (stage1_rr[j] - stage1_rr[j - 1]) if is_c else 0.0

        d_rrs = [0.0] * k_len
        m_rrs = [0.0] * k_len
        for j in range(k_len):
            qs, qe = _window_bounds(j, k_len, int(cfg["qdWindowBeats"]))
            t1 = max(cfg["th1MinMs"], cfg["ltAlpha"] * _slice_abs_qd(d_rr, qs, qe))
            t2 = max(cfg["th2MinMs"], cfg["ltAlpha"] * _slice_abs_qd(m_rr, qs, qe))
            d_rrs[j] = d_rr[j] / t1
            m_rrs[j] = m_rr[j] / t2

        stage1_map = [-1] * total_n
        for j, oi in enumerate(stage1_idx):
            stage1_map[oi] = j

        def _mark_s2(oi: int, j: int, reason: str) -> None:
            rejected[oi] = 1
            reject_reason[oi] = reason
            if stage1_rr[j] >= cfg["missedBeatRatio"] * med_rr[j]:
                breakdown["missedBeat"] += 1
            else:
                breakdown["ectopic"] += 1

        # Pass 2A
        for j in range(k_len):
            oi = stage1_idx[j]
            med = med_rr[j]
            if med > 0 and abs(stage1_rr[j] - med) / med > cfg["malikRelThreshold"]:
                breakdown["malikRelative"] += 1
                _mark_s2(oi, j, "MALIK_REL")

        def _clean_in(j: int) -> float:
            if j <= 0 or contig_prev[j] != 1 or rejected[stage1_idx[j - 1]] == 1:
                return 0.0
            return d_rrs[j]

        def _clean_out(j: int) -> float:
            if j + 1 >= k_len or contig_prev[j + 1] != 1 or rejected[stage1_idx[j + 1]] == 1:
                return 0.0
            return d_rrs[j + 1]

        # Pass 2B
        lt_mrr_flags: List[Tuple[int, int]] = []
        for j in range(k_len):
            oi = stage1_idx[j]
            if rejected[oi] == 1:
                continue
            if abs(m_rrs[j]) > 1.0:
                if abs(_clean_in(j)) > 1.0 or abs(_clean_out(j)) > 1.0:
                    lt_mrr_flags.append((oi, j))
        for oi, j in lt_mrr_flags:
            breakdown["ltMrr"] += 1
            _mark_s2(oi, j, "LT_MRR")

        # Pass 2C
        lt_drr_flags: List[Tuple[int, int]] = []
        for j in range(k_len):
            oi = stage1_idx[j]
            if rejected[oi] == 1:
                continue
            if (
                contig_prev[j] == 1
                and j + 1 < k_len
                and contig_prev[j + 1] == 1
                and rejected[stage1_idx[j - 1]] == 0
                and rejected[stage1_idx[j + 1]] == 0
            ):
                s_in = d_rrs[j]
                s_out = d_rrs[j + 1]
                pos_spike = s_in > 1.0 and s_out < -cfg["ltC1"] * s_in - cfg["ltC2"]
                neg_dip = s_in < -1.0 and s_out > -cfg["ltC1"] * s_in + cfg["ltC2"]
                if pos_spike or neg_dip:
                    lt_drr_flags.append((oi, j))
        for oi, j in lt_drr_flags:
            breakdown["ltDrr"] += 1
            _mark_s2(oi, j, "LT_DRR")

        # Pass 2D
        for i in range(1, total_n):
            if rejected[i - 1] == 1 or rejected[i] == 1 or beats[i]["gapBefore"]:
                continue
            jp, jc = stage1_map[i - 1], stage1_map[i]
            if jp < 0 or jc < 0:
                continue
            ref_med = min(med_rr[jp], med_rr[jc])
            if ref_med <= 0:
                continue
            if abs(beats[i]["rrMs"] - beats[i - 1]["rrMs"]) / ref_med > cfg["malikRelThreshold"]:
                drop_orig = (i - 1) if abs(m_rr[jp]) > abs(m_rr[jc]) else i
                drop_j = jp if drop_orig == i - 1 else jc
                rejected[drop_orig] = 1
                reject_reason[drop_orig] = "PAIRWISE_MALIK"
                breakdown["pairwiseMalik"] += 1
                if beats[drop_orig]["rrMs"] >= cfg["missedBeatRatio"] * med_rr[drop_j]:
                    breakdown["missedBeat"] += 1
                else:
                    breakdown["ectopic"] += 1

    clean_n = 0
    clean_dur = 0.0
    art_n = 0
    for i in range(total_n):
        if rejected[i] == 0:
            clean_n += 1
            clean_dur += beats[i]["rrMs"]
        else:
            art_n += 1

    contig_pairs = 0
    sum_sq_diff = 0.0
    for i in range(1, total_n):
        if rejected[i - 1] == 0 and rejected[i] == 0 and not beats[i]["gapBefore"]:
            diff = beats[i]["rrMs"] - beats[i - 1]["rrMs"]
            sum_sq_diff += diff * diff
            contig_pairs += 1

    eff_art = art_n + breakdown["estimatedGapBeats"]
    eff_tot = total_n + breakdown["estimatedGapBeats"]
    art_frac = (eff_art / eff_tot) if eff_tot > 0 else 1.0

    abst_reasons: List[str] = []
    if clean_n < 2:
        abst_reasons.append("NO_VALID_DATA")
    if art_frac > cfg["maxArtifactFraction"] + 1e-12:
        abst_reasons.append("EXCESSIVE_ARTIFACT_FRACTION")
    if clean_dur < cfg["minCleanDurationMs"] - 1e-9:
        abst_reasons.append("INSUFFICIENT_CLEAN_DURATION")
    if contig_pairs < int(cfg["minContiguousPairs"]):
        abst_reasons.append("INSUFFICIENT_CONTIGUOUS_PAIRS")

    if abst_reasons:
        return {
            "status": "abstain", "valid": False, "abstentionReasons": abst_reasons,
            "windowTier": "insufficient", "rmssdMs": None, "lnRmssd": None, "sdnnMs": None,
            "meanNnMs": None, "meanHrBpm": None, "cleanDurationMs": clean_dur,
            "totalDurationMs": total_dur, "cleanBeatCount": clean_n, "totalBeatCount": total_n,
            "contiguousPairCount": contig_pairs, "artifactCount": art_n,
            "effectiveTotalBeatCount": eff_tot, "artifactFraction": art_frac,
            "artifactBreakdown": breakdown,
        }

    mean_nn = clean_dur / clean_n
    mean_hr = 60000.0 / mean_nn
    sum_sq_dev = sum((beats[i]["rrMs"] - mean_nn) ** 2 for i in range(total_n) if rejected[i] == 0)
    sdnn = math.sqrt(sum_sq_dev / (clean_n - 1))
    rmssd = math.sqrt(sum_sq_diff / contig_pairs)
    ln_rmssd = math.log(rmssd) if rmssd > 0 else None

    if clean_dur < cfg["minCleanDurationMs"]:
        tier = "insufficient"
    elif clean_dur < 120000.0:
        tier = "ultra_short_60s"
    elif clean_dur < 300000.0:
        tier = "short_120s"
    else:
        tier = "standard_300s"

    return {
        "status": "ok", "valid": True, "abstentionReasons": [], "windowTier": tier,
        "rmssdMs": rmssd, "lnRmssd": ln_rmssd, "sdnnMs": sdnn,
        "meanNnMs": mean_nn, "meanHrBpm": mean_hr,
        "cleanDurationMs": clean_dur, "totalDurationMs": total_dur,
        "cleanBeatCount": clean_n, "totalBeatCount": total_n,
        "contiguousPairCount": contig_pairs, "artifactCount": art_n,
        "effectiveTotalBeatCount": eff_tot, "artifactFraction": art_frac,
        "artifactBreakdown": breakdown,
    }


def py_eval_hrv_session(readings: Sequence[Any], session_opts: Mapping[str, Any], eval_opts: Mapping[str, Any]) -> Dict[str, Any]:
    cfg = dict(DEFAULT_HRV_CONFIG)
    cfg.update(session_opts)
    max_untimed = max(100, math.ceil(cfg["windowRetentionMs"] / cfg["minRrMs"]))
    records: List[Any] = []

    def _rec_ts(rec: Any) -> Optional[float]:
        if _is_ble_tuple(rec):
            return float(rec[1]) if math.isfinite(rec[1]) else None
        if isinstance(rec, dict):
            for k in ("timestampMs", "endMs", "end"):
                if _is_num(rec.get(k)) and math.isfinite(rec[k]):
                    return float(rec[k])
        return None

    for r in readings:
        if r is None:
            continue
        if _is_num(r):
            records.append({"timestampMs": None, "rrMs": [r], "contactOk": None})
        elif isinstance(r, (list, dict)):
            records.append(r)
        else:
            continue
        latest_ts = _rec_ts(records[-1])
        if latest_ts is not None:
            cutoff = latest_ts - cfg["windowRetentionMs"]
            drop = 0
            while drop < len(records):
                ts = _rec_ts(records[drop])
                if ts is not None and ts < cutoff:
                    drop += 1
                else:
                    break
            if drop > 0:
                del records[:drop]
        elif len(records) > max_untimed:
            del records[: len(records) - max_untimed]

    merged = dict(cfg)
    merged.update(eval_opts)
    if not records:
        return {"size": 0, "result": py_compute_hrv_from_rr([], merged)}
    win_ms = merged.get("analysisWindowMs")
    if win_ms is None or not math.isfinite(win_ms):
        return {"size": len(records), "result": py_compute_hrv_from_rr(records, merged)}
    latest_ts = _rec_ts(records[-1])
    if latest_ts is not None:
        cutoff = latest_ts - win_ms
        start_idx = 0
        while start_idx < len(records):
            ts = _rec_ts(records[start_idx])
            if ts is not None and ts < cutoff:
                start_idx += 1
            else:
                break
        return {"size": len(records), "result": py_compute_hrv_from_rr(records[start_idx:], merged)}
    return {"size": len(records), "result": py_compute_hrv_from_rr(records, merged)}


# ---- Wearable correlation pure-Python oracle (exact match to 19f8449:webapp/public/correlation.js) ----

_ISO_RE = re.compile(
    r"^(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d)(?::(\d\d)(?:\.(\d+))?)? ?(Z|[+-]\d\d:?\d\d)$"
)


def _py_parse_time_ms(value: Any) -> float:
    s = ("" if value is None else str(value)).strip()
    if re.fullmatch(r"\d{10}", s):
        return float(int(s) * 1000)
    if re.fullmatch(r"\d{13}", s):
        return float(int(s))
    m = _ISO_RE.fullmatch(s)
    if not m:
        return float("nan")
    yr, mo, da, hr, mi, sc, frac, tz_s = m.groups()
    sc_i = int(sc) if sc else 0
    ms_val = int((frac or "0")[:3].ljust(3, "0"))
    if tz_s == "Z":
        tz = timezone.utc
    else:
        sign = 1 if tz_s[0] == "+" else -1
        tz_digits = tz_s[1:].replace(":", "")
        tz = timezone(timedelta(hours=sign * int(tz_digits[:2]), minutes=sign * int(tz_digits[2:])))
    try:
        dt = datetime(int(yr), int(mo), int(da), int(hr), int(mi), sc_i, ms_val * 1000, tzinfo=tz)
    except ValueError:
        return float("nan")
    return round(dt.timestamp() * 1000.0)


def _py_csv_line(line: str) -> List[str]:
    out: List[str] = []
    field = []
    quoted = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            if quoted and i + 1 < n and line[i + 1] == '"':
                field.append('"')
                i += 2
                continue
            quoted = not quoted
        elif ch == "," and not quoted:
            out.append("".join(field).strip())
            field = []
        else:
            field.append(ch)
        i += 1
    if quoted:
        raise ValueError("unclosed quote")
    out.append("".join(field).strip())
    return out


def py_parse_health(text: str) -> List[Dict[str, Any]]:
    if len(text) > 4 * 1024 * 1024:
        raise ValueError("oversized")
    text = text.strip()
    samples: List[Dict[str, Any]] = []

    def add(row: Any) -> None:
        if not isinstance(row, dict):
            return
        rtype = row.get("type")
        if rtype and not re.fullmatch(r"(HKQuantityTypeIdentifierHeartRate|HeartRateRecord|heart[ _-]?rate)", str(rtype), re.I):
            return
        unit = row.get("unit")
        if unit and not re.fullmatch(r"(count/min|bpm|beats/min)", str(unit), re.I):
            return
        ts_raw = None
        for k in ("timestampMs", "timestamp_ms", "timestamp", "time", "startDate", "startTime"):
            if row.get(k) is not None:
                ts_raw = row[k]
                break
        ts_ms = _py_parse_time_ms(ts_raw)
        val = None
        for k in ("bpm", "beatsPerMinute", "value"):
            if row.get(k) is not None:
                val = row[k]
                break
        if not (isinstance(val, str) or _is_num(val)):
            return
        try:
            bpm = float(val) if str(val).strip() != "" else 0.0
        except ValueError:
            return
        if math.isfinite(ts_ms) and 0.0 < bpm <= 300.0:
            samples.append({"timestampMs": ts_ms, "bpm": bpm})
        if len(samples) > 50000:
            raise ValueError("too many samples")

    if text.startswith("<"):
        for m in re.finditer(r"<(?:Record|HeartRateSample|sample)\s[^<>]*>", text, re.I):
            attrs = dict(re.findall(r'(\w+)\s*=\s*"([^"]*)"', m.group(0)))
            add(attrs)
    elif text and text[0] in "{[":
        data = json.loads(text)
        if isinstance(data, list):
            rows = data
        else:
            rows = data.get("records") if data.get("records") is not None else (
                data.get("HeartRateRecord") if data.get("HeartRateRecord") is not None else (
                    data.get("data") if data.get("data") is not None else [data]
                )
            )
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("samples"), list):
                if not row.get("type") or re.fullmatch(r"heart[ _-]?rate(record)?", str(row["type"]), re.I):
                    for item in row["samples"]:
                        add(item)
            else:
                add(row)
    else:
        lines = re.split(r"\r?\n", text)
        if len(lines) > 60000:
            raise ValueError("too many lines")
        header = _py_csv_line(lines[0])
        rename = {
            "timestampms": "timestampMs",
            "startdate": "startDate",
            "starttime": "startTime",
            "beatsperminute": "beatsPerMinute",
            "heartrate": "bpm",
        }
        keys = [rename.get(re.sub(r"[ _]", "", k.lower()), re.sub(r"[ _]", "", k.lower())) for k in header]
        named = any(k in ("time", "timestamp", "timestampMs", "startDate", "startTime") for k in keys)
        for line in lines[1 if named else 0 :]:
            vals = _py_csv_line(line)
            if named:
                row = {k: (vals[j] if j < len(vals) else None) for j, k in enumerate(keys)}
            else:
                row = {"timestamp": vals[0] if len(vals) > 0 else None, "bpm": vals[1] if len(vals) > 1 else None}
            add(row)
    if not samples:
        raise ValueError("empty")
    return samples


def py_correlate(session: Mapping[str, Any], samples: Sequence[Mapping[str, Any]], profile: str) -> Dict[str, Any]:
    start = session["start"]
    end = session.get("end")
    windows = session["windows"]
    if not end or abs(end["wall"] - start["wall"] - (end["mono"] - start["mono"])) > 1000:
        raise ValueError("clock_drift")
    dedup: Dict[float, Dict[str, Any]] = {}
    for r in samples:
        if start["wall"] <= r["timestampMs"] <= end["wall"]:
            dedup[r["timestampMs"]] = dict(r)
    rows = sorted(dedup.values(), key=lambda x: x["timestampMs"])
    pairs: List[Dict[str, Any]] = []
    intervals: List[float] = []
    i = 0
    for idx, r in enumerate(rows):
        if idx > 0:
            intervals.append(r["timestampMs"] - rows[idx - 1]["timestampMs"])
        t = start["mono"] + r["timestampMs"] - start["wall"]
        while i < len(windows) and windows[i]["mono"] < t:
            i += 1
        best = None
        j = i
        while j < len(windows) and windows[j]["mono"] <= t + 20000:
            w = windows[j]
            j += 1
            if w["mono"] > end["mono"] or abs(w["wall"] - start["wall"] - (w["mono"] - start["mono"])) > 1000:
                continue
            if best is None or abs(w["mono"] - t - 10000) < abs(best["mono"] - t - 10000):
                best = w
        if best is not None:
            p = dict(r)
            p["camera"] = best["bpm"]
            p["difference"] = best["bpm"] - r["bpm"]
            pairs.append(p)
    intervals.sort()
    mid = len(intervals) // 2
    cadence = (
        (intervals[mid] + intervals[(len(intervals) - 1) >> 1]) / 2000.0
        if intervals
        else None
    )
    mean_diff = (sum(p["difference"] for p in pairs) / len(pairs)) if pairs else None
    return {
        "source": CORR_PROFILES.get(profile),
        "count": len(rows),
        "pairs": pairs,
        "cadence": cadence,
        "mean": mean_diff,
    }


def _synth_rr_series(n_beats: int, mean_ms: float = 850.0, rsa_amp: float = 28.0, seed: int = 1) -> List[float]:
    rng = random.Random(seed)
    return [
        round(mean_ms + rsa_amp * math.sin(2.0 * math.pi * i / 7.5) + rng.uniform(-4.0, 4.0), 4)
        for i in range(n_beats)
    ]


def build_s5_fixtures() -> List[Dict[str, Any]]:
    vectors: List[Dict[str, Any]] = []

    def add(vid: str, group: str, op: str, inp: Dict[str, Any]) -> None:
        vectors.append({"id": vid, "group": group, "op": op, "input": inp})

    # --- 20 BLE 0x2A37 / 0x2A38 & adapter vectors ---
    add("S5_BLE01_u8_basic", "ble_gatt", "ble_parse_hrm", {"bytes": [0x00, 72]})
    add("S5_BLE02_u8_contact_ok", "ble_gatt", "ble_parse_hrm", {"bytes": [0x06, 68]})
    add("S5_BLE03_u8_contact_lost", "ble_gatt", "ble_parse_hrm", {"bytes": [0x04, 70]})
    add("S5_BLE04_u8_contact_unsup_01", "ble_gatt", "ble_parse_hrm", {"bytes": [0x02, 75]})
    add("S5_BLE05_u16_hr", "ble_gatt", "ble_parse_hrm", {"bytes": [0x01, 0x04, 0x01]})  # 260 bpm
    add("S5_BLE06_u8_energy_1rr", "ble_gatt", "ble_parse_hrm", {"bytes": [0x1E, 64, 0x2A, 0x01, 0x80, 0x03], "reconstructEndMs": 1700000001000})
    add("S5_BLE07_u8_multi_rr_3", "ble_gatt", "ble_parse_hrm", {"bytes": [0x16, 72, 0x40, 0x03, 0x50, 0x03, 0x60, 0x03], "reconstructEndMs": 1700000005000})
    add("S5_BLE08_u16_energy_2rr_rsv", "ble_gatt", "ble_parse_hrm", {"bytes": [0xF9, 0x50, 0x00, 0x0F, 0x00, 0x00, 0x04, 0x10, 0x04], "reconstructEndMs": 1700000010000})
    add("S5_BLE09_nonstrict_trailing", "ble_gatt", "ble_parse_hrm", {"bytes": [0x06, 66, 0xAA, 0xBB], "options": {"strict": False}})
    add("S5_BLE10_boundary_bpm_240", "ble_gatt", "ble_parse_hrm", {"bytes": [0x06, 240]})
    add("S5_BLE11_bsl_chest", "ble_gatt", "ble_parse_bsl", {"bytes": [1]})
    add("S5_BLE12_bsl_reserved", "ble_gatt", "ble_parse_bsl", {"bytes": [99]})
    add("S5_BLE13_adapter_pii_and_tuples", "ble_adapter", "ble_adapter", {
        "deviceNames": ["Polar H10 A1B2C3D4", "Polar Verity Sense 9988", "Garmin HRM-Pro Plus", "Wahoo TICKR X", "Coospo H808S", "Alice's Unknown Strap", ""],
        "packets": [
            {"bytes": [0x16, 70, 0x70, 0x03], "endMs": 1700000001000, "source": "Polar H10 12AB34CD"},
            {"bytes": [0x16, 71, 0x68, 0x03], "endMs": 1700000002000, "source": "Polar H10 12AB34CD"},
            {"bytes": [0x04, 71], "endMs": 1700000003000, "source": "Polar H10 12AB34CD"},  # no_contact gated
            {"bytes": [0x16, 0, 0x68, 0x03], "endMs": 1700000004000, "source": "Polar H10 12AB34CD"},  # invalid_bpm gated
        ],
        "windowBounds": {"start": {"wall": 1700000000500}, "end": {"wall": 1700000002500}},
    })
    add("S5_BLE14_adapter_gap_reset", "ble_adapter", "ble_adapter", {
        "deviceNames": ["Polar OH1"],
        "packets": [
            {"bytes": [0x16, 65, 0xA0, 0x03], "endMs": 1700000010000, "source": "ble_hr:polar"},
            {"bytes": [0x16, 66, 0x98, 0x03], "endMs": 1700000020000, "source": "ble_hr:polar"},  # >5000ms gap
        ],
        "windowBounds": {"start": {"wall": 1700000009000}, "end": {"wall": 1700000021000}},
    })
    add("S5_BLE15_adapter_no_rr_point", "ble_adapter", "ble_adapter", {
        "deviceNames": ["Garmin Fenix 7"],
        "packets": [{"bytes": [0x06, 74], "endMs": 1700000050000, "source": "Garmin Fenix 7"}],
        "windowBounds": {"start": {"wall": 1700000049000}, "end": {"wall": 1700000051000}},
    })
    add("S5_BLE16_err_too_short", "ble_error", "ble_parse_hrm", {"bytes": [0x00]})
    add("S5_BLE17_err_trunc_hr16", "ble_error", "ble_parse_hrm", {"bytes": [0x01, 0x40]})
    add("S5_BLE18_err_trunc_energy", "ble_error", "ble_parse_hrm", {"bytes": [0x08, 72, 0x01]})
    add("S5_BLE19_err_missing_rr", "ble_error", "ble_parse_hrm", {"bytes": [0x10, 72]})
    add("S5_BLE20_err_odd_rr_bytes", "ble_error", "ble_parse_hrm", {"bytes": [0x10, 72, 0x80, 0x03, 0x01]})

    # --- 24 RR-HRV engine vectors ---
    rr_80 = _synth_rr_series(80, 850.0, 26.0, seed=501)
    rr_150 = _synth_rr_series(150, 860.0, 32.0, seed=502)
    rr_360 = _synth_rr_series(360, 855.0, 35.0, seed=503)
    add("S5_HRV01_clean_60s_ultrashort", "hrv_clean", "hrv_compute", {"data": rr_80})
    add("S5_HRV02_clean_120s_short", "hrv_clean", "hrv_compute", {"data": rr_150})
    add("S5_HRV03_clean_300s_standard", "hrv_clean", "hrv_compute", {"data": rr_360})
    add("S5_HRV04_ble_ticks_60s", "hrv_clean", "hrv_ticks", {"ticks": [round(x / BLE_RR_TICK_MS) for x in rr_80]})
    add("S5_HRV05_ble_ticks_units_opt", "hrv_clean", "hrv_compute", {"data": [round(x / BLE_RR_TICK_MS) for x in rr_80], "options": {"units": "ble_ticks"}})

    # Malik relative ectopic (<10% so still ok, artifact detected)
    rr_malik = list(rr_80); rr_malik[25] = 520.0; rr_malik[55] = 1180.0
    add("S5_HRV06_malik_rel_2_ectopics", "hrv_artifact", "hrv_compute", {"data": rr_malik})

    # Lipponen-Tarvainen mRR + step (moderate ~14% spike below 20% Malik, above 5.2*QD)
    rr_flat_base = [800.0 + (2.0 if i % 2 == 0 else -2.0) for i in range(90)]
    rr_lt_mrr = list(rr_flat_base); rr_lt_mrr[40] = 910.0  # +13.75% (<20%), > th2
    add("S5_HRV07_lt_mrr_spike", "hrv_artifact", "hrv_compute", {"data": rr_lt_mrr})

    # Lipponen-Tarvainen opposing dRR negative dip
    rr_lt_drr = list(rr_flat_base); rr_lt_drr[45] = 720.0  # -10% dip with sharp opposing return
    add("S5_HRV08_lt_drr_dip", "hrv_artifact", "hrv_compute", {"data": rr_lt_drr})

    # Pairwise Malik step (within 20% of local median individually, >20% jump between adjacent beats)
    rr_pw = [800.0] * 90
    rr_pw[44] = 710.0
    rr_pw[45] = 900.0  # step = 190 / 800 = 23.75% > 20%
    add("S5_HRV09_pairwise_malik", "hrv_artifact", "hrv_compute", {"data": rr_pw})

    # Missed beat in-range (>= 1.75 * med) and out-of-range (> 2000 ms)
    rr_miss1 = list(rr_80); rr_miss1[30] = 1650.0
    add("S5_HRV10_missed_beat_inrange", "hrv_artifact", "hrv_compute", {"data": rr_miss1})
    rr_miss2 = list(rr_80); rr_miss2[30] = 2400.0
    add("S5_HRV11_missed_beat_oor", "hrv_artifact", "hrv_compute", {"data": rr_miss2})

    # Packet stream with >5000ms gap
    pkts_gap = []
    ts = 1700000000000.0
    for i, rr in enumerate(rr_80):
        if i == 40:
            ts += 7200.0  # 7.2s outage
        ts += rr
        pkts_gap.append([ts - rr, ts, 70, [rr], True, "ble_hr:polar_h10"])
    add("S5_HRV12_packet_gap_7p2s", "hrv_stream", "hrv_compute", {"data": pkts_gap})

    # Empty-RR contactOk=false contiguity break (brief strap-off)
    pkts_cbreak = []
    ts = 1700000000000.0
    for i, rr in enumerate(rr_80):
        if i == 35:
            pkts_cbreak.append([ts + 500, ts + 500, 70, [], False, "ble_hr:polar_h10"])
            ts += 1000.0
        ts += rr
        pkts_cbreak.append([ts - rr, ts, 70, [rr], True, "ble_hr:polar_h10"])
    add("S5_HRV13_empty_rr_contact_break", "hrv_stream", "hrv_compute", {"data": pkts_cbreak})

    # Streaming BleRrHrvSession with 30-min retention pruning & 5-min analysis window
    sess_readings = []
    ts = 1700000000000.0
    for i in range(110):
        rr = 840.0 + 20.0 * math.sin(i * 0.6)
        ts += rr
        sess_readings.append([ts - rr, ts, 71, [rr], True, "ble_hr:polar_h10"])
    add("S5_HRV14_session_windowed", "hrv_stream", "hrv_session", {
        "readings": sess_readings,
        "sessionOptions": {"windowRetentionMs": 1800000, "analysisWindowMs": 70000},
        "evalOptions": {},
    })

    # Packet objects with rrIntervalsRaw ticks
    tick_pkts = [
        {"timestampMs": 1700000000000 + (i + 1) * 850, "rrIntervalsRaw": [round(rr / BLE_RR_TICK_MS)], "contactOk": True}
        for i, rr in enumerate(rr_80)
    ]
    add("S5_HRV15_packet_obj_raw_ticks", "hrv_stream", "hrv_compute", {"data": tick_pkts})

    # Fail-closed abstention cases (9 vectors)
    add("S5_HRV16_abstain_short_45s", "hrv_abstain", "hrv_compute", {"data": rr_80[:50]})
    rr_noisy_15pct = list(rr_80)
    for k in range(5, 70, 5):  # 13 ectopics / 80 > 10%
        rr_noisy_15pct[k] = 450.0
    add("S5_HRV17_abstain_gt10pct_art", "hrv_abstain", "hrv_compute", {"data": rr_noisy_15pct})
    # < 25 contiguous pairs (alternating out-of-range breaks pairs while keeping duration >=60s via slow HR)
    rr_few_pairs = [1800.0 if i % 2 == 0 else 2500.0 for i in range(60)]
    add("S5_HRV18_abstain_few_pairs", "hrv_abstain", "hrv_compute", {"data": rr_few_pairs})
    add("S5_HRV19_abstain_empty", "hrv_abstain", "hrv_compute", {"data": []})
    add("S5_HRV20_abstain_all_no_contact", "hrv_abstain", "hrv_compute", {
        "data": [{"timestampMs": 1700000000000 + i * 850, "rrMs": [850.0], "contactOk": False} for i in range(80)]
    })
    rr_nan = list(rr_80); rr_nan[10] = float("nan"); rr_nan[20] = float("inf"); rr_nan[30] = -500.0
    add("S5_HRV21_nan_inf_neg_filtered", "hrv_edge", "hrv_compute", {"data": rr_nan})
    add("S5_HRV22_abstain_all_nan", "hrv_edge", "hrv_compute", {"data": [float("nan")] * 40})
    add("S5_HRV23_zero_rmssd_const_rr", "hrv_edge", "hrv_compute", {"data": [850.0] * 80})
    add("S5_HRV24_ticks_neg_nan", "hrv_edge", "hrv_ticks", {"ticks": [-5, float("nan"), float("inf")] + [870] * 78})

    # --- 16 Wearable parseHealth & correlate vectors ---
    add("S5_COR01_parse_apple_xml", "corr_parse", "corr_parse_health", {
        "text": (
            '<HealthData>'
            '<Record type="HKQuantityTypeIdentifierHeartRate" unit="count/min" startDate="2026-12-29 10:00:00 -0800" value="72"/>'
            '<Record type="HKQuantityTypeIdentifierStepCount" unit="count" startDate="2026-12-29 10:00:05 -0800" value="15"/>'
            '<Record type="HKQuantityTypeIdentifierHeartRate" unit="ms" startDate="2026-12-29 10:00:10 -0800" value="75"/>'
            '<Record type="HKQuantityTypeIdentifierHeartRate" unit="count/min" startDate="2026-12-29 10:00:15 -0800" value="74.5"/>'
            '</HealthData>'
        )
    })
    add("S5_COR02_parse_hc_json", "corr_parse", "corr_parse_health", {
        "text": json.dumps({
            "records": [
                {"type": "HeartRateRecord", "samples": [
                    {"time": "2026-12-29T18:00:00Z", "beatsPerMinute": 68},
                    {"time": "2026-12-29T18:00:05.500Z", "beatsPerMinute": 70},
                ]},
                {"type": "StepsRecord", "samples": [{"time": "2026-12-29T18:00:10Z", "beatsPerMinute": 99}]},
            ]
        })
    })
    add("S5_COR03_parse_quoted_csv", "corr_parse", "corr_parse_health", {
        "text": '"start_date","heart_rate","unit"\n"2026-12-29T18:00:00+05:30","66","bpm"\n"2026-12-29 18:00:10 +0530","69.25","count/min"\n'
    })
    add("S5_COR04_parse_unix_csv", "corr_parse", "corr_parse_health", {
        "text": "1700000000,71\n1700000005000,73.5\n1700000010,301\n1700000015,0\n"
    })
    add("S5_COR05_parse_err_no_tz", "corr_parse", "corr_parse_health", {
        "text": "timestamp,bpm\n2026-12-29T18:00:00,72\n"
    })
    add("S5_COR06_parse_err_unclosed_quote", "corr_parse", "corr_parse_health", {
        "text": '"2026-12-29T18:00:00Z,72'
    })

    # Correlate vectors (10)
    base_wall = 1700000000000
    base_mono = 50000
    base_windows = [
        {"wall": base_wall + k * 5000, "mono": base_mono + k * 5000, "bpm": 70.0 + (k % 5) * 0.5}
        for k in range(13)  # 0..60s
    ]
    base_sess = {
        "start": {"wall": base_wall, "mono": base_mono},
        "end": {"wall": base_wall + 60000, "mono": base_mono + 60000},
        "windows": base_windows,
    }
    add("S5_COR07_basic_workout", "corr_eval", "corr_correlate", {
        "session": base_sess,
        "samples": [
            {"timestampMs": base_wall + 5000, "bpm": 69.0},
            {"timestampMs": base_wall + 10000, "bpm": 70.5},
            {"timestampMs": base_wall + 15000, "bpm": 71.0},
            {"timestampMs": base_wall + 20000, "bpm": 72.0},
        ],
        "profile": "workout",
    })
    add("S5_COR08_inclusive_bounds", "corr_eval", "corr_correlate", {
        "session": base_sess,
        "samples": [
            {"timestampMs": base_wall - 1, "bpm": 60.0},
            {"timestampMs": base_wall, "bpm": 70.0},
            {"timestampMs": base_wall + 60000, "bpm": 71.0},
            {"timestampMs": base_wall + 60001, "bpm": 99.0},
        ],
        "profile": "desk",
    })
    add("S5_COR09_dedup_last_wins", "corr_eval", "corr_correlate", {
        "session": base_sess,
        "samples": [
            {"timestampMs": base_wall + 10000, "bpm": 60.0},
            {"timestampMs": base_wall + 10000, "bpm": 72.5},
            {"timestampMs": base_wall + 25000, "bpm": 71.0},
        ],
        "profile": "health",
    })
    add("S5_COR10_closest_midpoint", "corr_eval", "corr_correlate", {
        "session": {
            "start": {"wall": base_wall, "mono": base_mono},
            "end": {"wall": base_wall + 40000, "mono": base_mono + 40000},
            "windows": [
                {"wall": base_wall + 12000, "mono": base_mono + 12000, "bpm": 65.0},
                {"wall": base_wall + 19500, "mono": base_mono + 19500, "bpm": 73.0},
                {"wall": base_wall + 21000, "mono": base_mono + 21000, "bpm": 80.0},
            ],
        },
        "samples": [{"timestampMs": base_wall + 10000, "bpm": 72.0}],  # t+10000 = 20000 -> 19500 is closest
        "profile": "workout",
    })
    add("S5_COR11_even_cadence_median", "corr_eval", "corr_correlate", {
        "session": base_sess,
        "samples": [
            {"timestampMs": base_wall + 2000, "bpm": 70.0},
            {"timestampMs": base_wall + 7000, "bpm": 70.5},   # 5s
            {"timestampMs": base_wall + 17000, "bpm": 71.0},  # 10s
            {"timestampMs": base_wall + 23000, "bpm": 71.5},  # 6s
            {"timestampMs": base_wall + 38000, "bpm": 72.0},  # 15s -> sorted [5,6,10,15] -> median 8s
        ],
        "profile": "oura",
    })
    add("S5_COR12_no_window_overlap", "corr_eval", "corr_correlate", {
        "session": {
            "start": {"wall": base_wall, "mono": base_mono},
            "end": {"wall": base_wall + 60000, "mono": base_mono + 60000},
            "windows": [{"wall": base_wall + 5000, "mono": base_mono + 5000, "bpm": 70.0}],
        },
        "samples": [{"timestampMs": base_wall + 30000, "bpm": 72.0}],
        "profile": "workout",
    })
    add("S5_COR13_skewed_window_skipped", "corr_eval", "corr_correlate", {
        "session": {
            "start": {"wall": base_wall, "mono": base_mono},
            "end": {"wall": base_wall + 40000, "mono": base_mono + 40000},
            "windows": [
                {"wall": base_wall + 22000, "mono": base_mono + 20000, "bpm": 99.0},  # skew 2000ms > 1000 -> skip
                {"wall": base_wall + 25000, "mono": base_mono + 25000, "bpm": 71.5},  # valid
            ],
        },
        "samples": [{"timestampMs": base_wall + 10000, "bpm": 71.0}],
        "profile": "workout",
    })
    add("S5_COR14_empty_samples", "corr_eval", "corr_correlate", {
        "session": base_sess,
        "samples": [],
        "profile": "workout",
    })
    add("S5_COR15_err_clock_drift", "corr_eval", "corr_correlate", {
        "session": {
            "start": {"wall": base_wall, "mono": base_mono},
            "end": {"wall": base_wall + 62000, "mono": base_mono + 60000},  # drift 2000ms > 1000
            "windows": base_windows,
        },
        "samples": [{"timestampMs": base_wall + 10000, "bpm": 70.0}],
        "profile": "workout",
    })
    add("S5_COR16_err_missing_end", "corr_eval", "corr_correlate", {
        "session": {"start": {"wall": base_wall, "mono": base_mono}, "end": None, "windows": base_windows},
        "samples": [{"timestampMs": base_wall + 10000, "bpm": 70.0}],
        "profile": "workout",
    })

    assert len(vectors) == 60, f"Expected 60 S5 vectors, got {len(vectors)}"
    return vectors


def eval_s5_python(vectors: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for vec in vectors:
        op = vec["op"]
        inp = vec["input"]
        if op == "ble_parse_hrm":
            try:
                strict = inp.get("options", {}).get("strict", True)
                parsed = py_parse_hrm(inp["bytes"], strict=strict)
                res: Dict[str, Any] = {"ok": True, "parsed": parsed}
                if "reconstructEndMs" in inp:
                    res["beats"] = py_reconstruct_beats(inp["reconstructEndMs"], parsed["rrMs"])
                out[vec["id"]] = res
            except PyBleError as err:
                out[vec["id"]] = {"ok": False, "errorCode": err.code}
        elif op == "ble_parse_bsl":
            try:
                out[vec["id"]] = {"ok": True, "result": py_parse_bsl(inp["bytes"])}
            except PyBleError as err:
                out[vec["id"]] = {"ok": False, "errorCode": err.code}
        elif op == "ble_adapter":
            norm_names = [py_normalize_ble_source(n) for n in inp.get("deviceNames", [])]
            records = []
            wearable_tuples = []
            samples = []
            prev_end: Optional[float] = None
            for pkt in inp.get("packets", []):
                parsed = py_parse_hrm(pkt["bytes"], strict=True)
                rec = py_to_correlation_record(
                    parsed,
                    end_ms=pkt["endMs"],
                    prev_end_ms=prev_end,
                    source=pkt["source"],
                    max_gap_ms=pkt.get("maxGapMs", 5000.0),
                )
                prev_end = rec[1]
                records.append(rec)
                wt = py_to_wearable_tuple(rec)
                if wt is not None:
                    wearable_tuples.append(wt)
                samples.append(py_to_correlation_sample(rec))
            win_samples = (
                py_wearable_tuples_to_samples(wearable_tuples, inp["windowBounds"])
                if inp.get("windowBounds")
                else []
            )
            out[vec["id"]] = {
                "ok": True,
                "normalizedNames": norm_names,
                "records": records,
                "wearableTuples": wearable_tuples,
                "samples": samples,
                "windowSamples": win_samples,
            }
        elif op == "hrv_compute":
            out[vec["id"]] = py_compute_hrv_from_rr(inp["data"], inp.get("options"))
        elif op == "hrv_ticks":
            out[vec["id"]] = py_compute_hrv_from_rr(
                [_ble_tick_to_ms(t) for t in inp["ticks"]],
                {**(inp.get("options") or {}), "units": "ms"},
            )
        elif op == "hrv_session":
            out[vec["id"]] = py_eval_hrv_session(
                inp["readings"], inp.get("sessionOptions") or {}, inp.get("evalOptions") or {}
            )
        elif op == "corr_parse_health":
            try:
                samples = py_parse_health(inp["text"])
                out[vec["id"]] = {"ok": True, "count": len(samples), "samples": samples}
            except Exception:
                out[vec["id"]] = {"ok": False, "errorCode": "ERR_PARSE_HEALTH"}
        elif op == "corr_correlate":
            try:
                res_c = py_correlate(inp["session"], inp["samples"], inp["profile"])
                out[vec["id"]] = {"ok": True, "result": res_c}
            except Exception:
                out[vec["id"]] = {"ok": False, "errorCode": "ERR_CORRELATE"}
        else:
            raise ValueError(f"Unknown S5 op: {op}")
    return out


# ---------------------------------------------------------------------------
# Recursive Parity Comparator (strict discrete + <= 1e-6 float + NaN parity)
# ---------------------------------------------------------------------------

class ParityAccumulator:
    def __init__(self, subsystem: str) -> None:
        self.subsystem = subsystem
        self.vectors = 0
        self.evaluations = 0
        self.decision_checks = 0
        self.decision_matches = 0
        self.scalar_checks = 0
        self.max_abs_diff = 0.0
        self.worst_field = ""
        self.nan_drift_count = 0
        self.mismatches: List[str] = []

    def check_discrete(self, label: str, py_val: Any, js_val: Any) -> None:
        self.decision_checks += 1
        if py_val == js_val and type(py_val) is type(js_val) or (
            isinstance(py_val, (int, float)) and isinstance(js_val, (int, float))
            and not isinstance(py_val, bool) and not isinstance(js_val, bool)
            and py_val == js_val
        ):
            self.decision_matches += 1
        else:
            self.mismatches.append(f"{label}: discrete mismatch py={py_val!r} vs js={js_val!r}")

    def check_scalar(self, label: str, py_val: Any, js_val: Any, tol: float = TOLERANCE) -> None:
        self.scalar_checks += 1
        if py_val is None and js_val is None:
            return
        if py_val is None or js_val is None:
            self.mismatches.append(f"{label}: null mismatch py={py_val!r} vs js={js_val!r}")
            return
        pf = float(py_val)
        jf = float(js_val)
        if math.isnan(pf) or math.isnan(jf):
            if not (math.isnan(pf) and math.isnan(jf)):
                self.nan_drift_count += 1
                self.mismatches.append(f"{label}: NaN drift py={pf!r} vs js={jf!r}")
            return
        if math.isinf(pf) or math.isinf(jf):
            if pf != jf:
                self.nan_drift_count += 1
                self.mismatches.append(f"{label}: Inf drift py={pf!r} vs js={jf!r}")
            return
        diff = abs(pf - jf)
        if diff > self.max_abs_diff:
            self.max_abs_diff = diff
            self.worst_field = label
        if diff > tol:
            self.mismatches.append(f"{label}: scalar diff={diff:.3e} > {tol:.1e} (py={pf!r}, js={jf!r})")

    def compare_tree(self, prefix: str, py_obj: Any, js_obj: Any) -> None:
        if isinstance(py_obj, bool) or isinstance(js_obj, bool):
            self.check_discrete(prefix, py_obj, js_obj)
            return
        if py_obj is None or js_obj is None:
            self.check_discrete(prefix, py_obj, js_obj)
            return
        if isinstance(py_obj, (int, float)) and isinstance(js_obj, (int, float)):
            if isinstance(py_obj, int) and isinstance(js_obj, int):
                self.check_discrete(prefix, py_obj, js_obj)
            else:
                self.check_scalar(prefix, py_obj, js_obj)
            return
        if isinstance(py_obj, str) or isinstance(js_obj, str):
            self.check_discrete(prefix, py_obj, js_obj)
            return
        if isinstance(py_obj, (list, tuple)) and isinstance(js_obj, (list, tuple)):
            self.check_discrete(f"{prefix}.length", len(py_obj), len(js_obj))
            for i in range(min(len(py_obj), len(js_obj))):
                self.compare_tree(f"{prefix}[{i}]", py_obj[i], js_obj[i])
            return
        if isinstance(py_obj, dict) and isinstance(js_obj, dict):
            py_keys = sorted(py_obj.keys())
            js_keys = sorted(js_obj.keys())
            self.check_discrete(f"{prefix}.keys", py_keys, js_keys)
            for k in py_keys:
                if k in js_obj:
                    self.compare_tree(f"{prefix}.{k}", py_obj[k], js_obj[k])
            return
        self.check_discrete(prefix, py_obj, js_obj)

    def to_summary(self) -> Dict[str, Any]:
        agreement_pct = (
            100.0 * self.decision_matches / self.decision_checks
            if self.decision_checks > 0
            else 100.0
        )
        return {
            "vectors": self.vectors,
            "evaluations": self.evaluations,
            "decision_checks": self.decision_checks,
            "decision_matches": self.decision_matches,
            "decision_agreement_pct": round(agreement_pct, 6),
            "scalar_checks": self.scalar_checks,
            "max_abs_diff": self.max_abs_diff,
            "worst_field": self.worst_field or None,
            "nan_drift_count": self.nan_drift_count,
            "mismatch_count": len(self.mismatches),
            "sample_mismatches": self.mismatches[:10],
            "passed": (
                len(self.mismatches) == 0
                and self.decision_matches == self.decision_checks
                and self.max_abs_diff <= TOLERANCE
                and self.nan_drift_count == 0
            ),
        }


def compare_s1(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S1")
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        acc.compare_tree(vid, py_res[vid], js_res[vid])
    return acc.to_summary()


def compare_s2(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S2")
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        p, j = py_res[vid], js_res[vid]
        for k in ("bpm", "pos_bpm", "reasons", "bg_valid_patches", "bg_unavailable", "vfr_danger"):
            acc.check_discrete(f"{vid}.{k}", p[k], j[k])
        # quality is rounded to 6 decimals in 923f375:veto.py; compare against round(js, 6)
        acc.check_scalar(f"{vid}.quality", p["quality"], round(float(j["quality"]), 6))
        for k in ("measured_fps", "iqr_ratio", "v1_max_snr", "v1_max_e", "bg_msc_at_bpm", "rs_band_snr_at_bpm", "rs_band_inband_rms"):
            acc.check_scalar(f"{vid}.{k}", p[k], j[k])
        # ntsc_beat_snr is rounded to 3 decimals in 923f375:veto.py
        acc.check_scalar(f"{vid}.ntsc_beat_snr", p["ntsc_beat_snr"], round(float(j["ntsc_beat_snr"]), 3))
    return acc.to_summary()


def compare_s3(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S3")
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        p_entry, j_entry = py_res[vid], js_res[vid]
        for pol in ("cal", "verb"):
            acc.evaluations += 1
            p, j = p_entry[pol], j_entry[pol]
            if p_entry["malformed"]:
                acc.check_discrete(f"{vid}.{pol}.accepted", p["accepted"], j["accepted"])
                acc.check_discrete(f"{vid}.{pol}.bpm", p["bpm"], j["bpm"])
                acc.check_discrete(f"{vid}.{pol}.snrDb", p["snrDb"], j["snrDb"])
                acc.check_discrete(f"{vid}.{pol}.invalidInput", p["invalidInput"], j["invalidInput"])
            else:
                for k in ("accepted", "reasons", "adaptiveMode", "droppedForehead", "uxAdvisories", "invalidInput"):
                    acc.check_discrete(f"{vid}.{pol}.{k}", p[k], j[k])
                acc.compare_tree(f"{vid}.{pol}.gates", p["gates"], j["gates"])
                acc.check_scalar(f"{vid}.{pol}.bpm", p["bpm"], j["bpm"])
                acc.check_scalar(f"{vid}.{pol}.snrDb", p["snrDb"], j["snrDb"])
                if pol == "cal":
                    for _, js_k in S3_SCALAR_KEYS:
                        acc.check_scalar(f"{vid}.obs.{js_k}", p["scalars"][js_k], _get_nested(j["observables"], js_k))
    return acc.to_summary()


def compare_s4(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S4")
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        acc.compare_tree(vid, py_res[vid], js_res[vid])
    return acc.to_summary()


def compare_s5(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S5")
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        acc.compare_tree(vid, py_res[vid], js_res[vid])
    return acc.to_summary()


# ---------------------------------------------------------------------------
# End-to-End Execution & Deterministic Scorecard Rendering
# ---------------------------------------------------------------------------

def run_verifier(
    write_scorecard: bool = True,
    scorecard_json_path: Optional[Path] = None,
    scorecard_md_path: Optional[Path] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    t_start = time.perf_counter()
    tmp_root = _resolve_tmp_root()
    tmp_root.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix="run-", dir=str(tmp_root)))

    try:
        provenance = stage_artifacts(staging_dir)
        mods = load_staged_py_modules(staging_dir)
        awb_const_checks = verify_macpulse_awb_constants(mods["macpulse_src"])

        fx_dir = staging_dir / "fixtures"
        fx_dir.mkdir(parents=True, exist_ok=True)

        s1_fx = fx_dir / "s1.json"
        s2_fx = fx_dir / "s2.jsonl"
        s3_fx = fx_dir / "s3.json"
        s3_bin = fx_dir / "s3_payload.f64"
        s4_fx = fx_dir / "s4.json"
        s4_bin = fx_dir / "s4_payload.f64"
        s5_fx = fx_dir / "s5.json"

        # 1. Build fixtures & execute Python evaluations streamingly (low peak RSS)
        t_py0 = time.perf_counter()
        s1_vectors = build_s1_fixtures(staging_dir)
        s1_fx.write_text(json.dumps(sanitize_json({"vectors": s1_vectors})), encoding="utf-8")
        py_s1 = eval_s1_python(mods["s1_cg"], s1_vectors)
        del s1_vectors
        gc.collect()

        py_s2 = stream_s2_build_and_eval(mods["s2"], s2_fx)
        gc.collect()

        py_s3 = stream_s3_build_and_eval(mods["s3"], s3_fx, s3_bin)
        gc.collect()

        s4_js_manifest, s4_py_items = build_s4_fixtures(s4_bin)
        s4_fx.write_text(json.dumps(sanitize_json({"vectors": s4_js_manifest})), encoding="utf-8")
        py_s4 = eval_s4_python(mods["s3"]["dsp"], s4_py_items)
        del s4_js_manifest, s4_py_items
        gc.collect()

        s5_vectors = build_s5_fixtures()
        s5_fx.write_text(json.dumps(sanitize_json({"vectors": s5_vectors})), encoding="utf-8")
        py_s5 = eval_s5_python(s5_vectors)
        del s5_vectors
        gc.collect()

        py_results = {"S1": py_s1, "S2": py_s2, "S3": py_s3, "S4": py_s4, "S5": py_s5}
        py_wall_s = time.perf_counter() - t_py0

        manifest_path = fx_dir / "manifest.json"
        js_out_path = fx_dir / "node_results.json"
        manifest_path.write_text(
            json.dumps({
                "S1": {"fixturePath": str(s1_fx)},
                "S2": {"fixturePath": str(s2_fx)},
                "S3": {"fixturePath": str(s3_fx), "binPath": str(s3_bin)},
                "S4": {"fixturePath": str(s4_fx), "binPath": str(s4_bin)},
                "S5": {"fixturePath": str(s5_fx)},
            }),
            encoding="utf-8",
        )

        # 2. Execute Node ESM runner sequentially (single-threaded, zero overlap)
        t_js0 = time.perf_counter()
        proc = subprocess.run(
            [
                "node",
                "--single-threaded",
                "--max-semi-space-size=8",
                "--max-old-space-size=64",
                str(NODE_RUNNER),
                str(staging_dir),
                str(manifest_path),
                str(js_out_path),
            ],
            cwd=str(REPO_ROOT),
            env=_single_thread_env(),
            capture_output=True,
            text=True,
            check=True,
        )
        if proc.stderr.strip():
            print("[node_runner stderr]", proc.stderr.strip(), file=sys.stderr)
        js_wall_s = time.perf_counter() - t_js0
        js_results = revive_json(json.loads(js_out_path.read_text(encoding="utf-8")))

        # 3. Compare Python vs Node ESM across all 5 subsystems
        subsystems = {
            "S1_compression_guard": {
                "title": "0.015 bppf Compression & Capture Guard",
                "pinned_commits": ["057334f"],
                **compare_s1(py_results["S1"], js_results["S1"]),
            },
            "S2_flicker_veto": {
                "title": "Stage-2 LED PWM Flicker Veto (V1-V4)",
                "pinned_commits": ["923f375", "04c2803"],
                **compare_s2(py_results["S2"], js_results["S2"]),
            },
            "S3_screen_glow_gate": {
                "title": "Fairness-Calibrated Screen-Glow & Low-CRI Gate (CG1-CG6)",
                "pinned_commits": ["48cfdd6"],
                **compare_s3(py_results["S3"], js_results["S3"]),
            },
            "S4_detect_awb_step": {
                "title": "detectAwbStep Parity Guard (awb_coherent_v2_dual)",
                "pinned_commits": ["19f8449", "48cfdd6", "cc08cc9"],
                "macpulse_constant_checks": awb_const_checks,
                **compare_s4(py_results["S4"], js_results["S4"]),
            },
            "S5_ble_rr_hrv_correlation": {
                "title": "Web Bluetooth 0x180D HR, RR-HRV & Correlation Engine",
                "pinned_commits": ["19f8449"],
                **compare_s5(py_results["S5"], js_results["S5"]),
            },
        }

        total_vectors = sum(s["vectors"] for s in subsystems.values())
        total_evals = sum(s["evaluations"] for s in subsystems.values())
        total_decisions = sum(s["decision_checks"] for s in subsystems.values())
        total_decision_matches = sum(s["decision_matches"] for s in subsystems.values())
        total_scalars = sum(s["scalar_checks"] for s in subsystems.values())
        total_nan_drift = sum(s["nan_drift_count"] for s in subsystems.values())
        total_mismatches = sum(s["mismatch_count"] for s in subsystems.values())
        global_max_diff = max(s["max_abs_diff"] for s in subsystems.values())
        global_worst_field = None
        for s_key, s_val in subsystems.items():
            if s_val["max_abs_diff"] == global_max_diff and s_val["worst_field"] is not None:
                global_worst_field = f"{s_key}:{s_val['worst_field']}"
                break

        c1_pass = total_decision_matches == total_decisions and total_mismatches == 0
        c2_pass = global_max_diff <= TOLERANCE and total_nan_drift == 0

        # Deterministic scorecard (zero wall-clock timestamps or runtime variance -> C3 byte-identical)
        scorecard: Dict[str, Any] = {
            "schema_version": 1,
            "base_commit": "19f8449",
            "tolerance": TOLERANCE,
            "totals": {
                "subsystems": len(subsystems),
                "vectors": total_vectors,
                "evaluations": total_evals,
                "decision_checks": total_decisions,
                "decision_matches": total_decision_matches,
                "decision_agreement_pct": round(100.0 * total_decision_matches / total_decisions, 6) if total_decisions else 100.0,
                "scalar_checks": total_scalars,
                "max_abs_diff": global_max_diff,
                "worst_field": global_worst_field,
                "nan_drift_count": total_nan_drift,
                "mismatch_count": total_mismatches,
            },
            "criteria": {
                "C1_decision_agreement_100pct": c1_pass,
                "C2_max_abs_diff_le_1e6": c2_pass,
                "all_deterministic_gates_passed": c1_pass and c2_pass and total_vectors >= 250,
            },
            "subsystems": subsystems,
            "staged_artifacts": dict(sorted(provenance.items())),
        }

        total_wall_s = time.perf_counter() - t_start
        py_rss_mb = _peak_rss_mb(resource.RUSAGE_SELF)
        child_rss_mb = _peak_rss_mb(resource.RUSAGE_CHILDREN)
        max_rss_mb = max(py_rss_mb, child_rss_mb)
        telemetry = {
            "total_wall_s": round(total_wall_s, 3),
            "python_wall_s": round(py_wall_s, 3),
            "node_wall_s": round(js_wall_s, 3),
            "python_peak_rss_mb": round(py_rss_mb, 2),
            "node_peak_rss_mb": round(child_rss_mb, 2),
            "max_peak_rss_mb": round(max_rss_mb, 2),
            "c4_wall_under_20s": total_wall_s < MAX_WALL_S,
            "c4_rss_under_180mb": max_rss_mb < MAX_RSS_MB,
        }

        if write_scorecard:
            json_dst = scorecard_json_path or (HERE / "scorecard.json")
            md_dst = scorecard_md_path or (HERE / "SCORECARD.md")
            json_text = json.dumps(scorecard, indent=2, sort_keys=False) + "\n"
            json_dst.write_text(json_text, encoding="utf-8")
            md_dst.write_text(render_scorecard_md(scorecard, telemetry, hashlib.sha256(json_text.encode("utf-8")).hexdigest()), encoding="utf-8")

        return scorecard, telemetry
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def render_scorecard_md(
    scorecard: Mapping[str, Any],
    telemetry: Mapping[str, Any],
    scorecard_sha256: str,
) -> str:
    tot = scorecard["totals"]
    crit = scorecard["criteria"]
    lines = [
        "# MirrXor Cross-Device Reproducibility & Parity Scorecard",
        "",
        f"- **Base commit:** `{scorecard['base_commit']}` (`origin/main`)",
        f"- **Deterministic `scorecard.json` SHA-256:** `{scorecard_sha256}`",
        f"- **Canonical fixture vectors:** `{tot['vectors']}` (`{tot['evaluations']}` total policy/vector evaluations; preregistered floor `>= 250`)",
        f"- **Decision agreement (C1):** `{tot['decision_matches']}/{tot['decision_checks']}` (`{tot['decision_agreement_pct']:.4f}%`) — **{'PASS' if crit['C1_decision_agreement_100pct'] else 'FAIL'}**",
        f"- **Max scalar abs diff (C2):** `{tot['max_abs_diff']:.3e}` (limit `<= 1.000e-06`, worst: `{tot['worst_field'] or 'none'}`, NaN drift: `{tot['nan_drift_count']}`) — **{'PASS' if crit['C2_max_abs_diff_le_1e6'] else 'FAIL'}**",
        f"- **Single-threaded resource budget (C4):** total wall `{telemetry['total_wall_s']:.3f} s` (Python `{telemetry['python_wall_s']:.3f} s`, Node ESM `{telemetry['node_wall_s']:.3f} s`, limit `< 20.0 s`), peak RSS `{telemetry['max_peak_rss_mb']:.2f} MB` (Python `{telemetry['python_peak_rss_mb']:.2f} MB`, Node `{telemetry['node_peak_rss_mb']:.2f} MB`, limit `< 180.0 MB`) — **{'PASS' if (telemetry['c4_wall_under_20s'] and telemetry['c4_rss_under_180mb']) else 'FAIL'}**",
        "",
        "## Per-Subsystem Parity Matrix",
        "",
        "| Subsystem | Pinned Commit(s) | Vectors | Evals | Decision Checks | Agreement | Scalar Checks | Max Abs Diff | NaN Drift | Status |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for key, sub in scorecard["subsystems"].items():
        commits = ", ".join(f"`{c}`" for c in sub["pinned_commits"])
        status = "PASS" if sub["passed"] else "FAIL"
        lines.append(
            f"| **{key}** ({sub['title']}) | {commits} | {sub['vectors']} | {sub['evaluations']} | "
            f"{sub['decision_matches']}/{sub['decision_checks']} | {sub['decision_agreement_pct']:.2f}% | "
            f"{sub['scalar_checks']} | `{sub['max_abs_diff']:.3e}` | {sub['nan_drift_count']} | **{status}** |"
        )
    lines.extend([
        "",
        "## Staged Git Provenance (Read-Only `git show <sha>:<path>`)",
        "",
        "| Artifact | Commit | Bytes | SHA-256 (first 16 hex) |",
        "| --- | --- | ---: | --- |",
    ])
    for _, meta in scorecard["staged_artifacts"].items():
        lines.append(
            f"| `{meta['repo_path']}` | `{meta['commit']}` | {meta['bytes']} | `{meta['sha256'][:16]}` |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="MirrXor Cross-Device Python vs Browser JS Parity Verifier")
    parser.add_argument("--no-write", action="store_true", help="Do not write scorecard.json / SCORECARD.md")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path for scorecard.json")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional path for SCORECARD.md")
    args = parser.parse_args(argv)

    scorecard, telemetry = run_verifier(
        write_scorecard=not args.no_write,
        scorecard_json_path=args.json_out,
        scorecard_md_path=args.md_out,
    )
    digest = hashlib.sha256((json.dumps(scorecard, indent=2, sort_keys=False) + "\n").encode("utf-8")).hexdigest()
    tot = scorecard["totals"]
    print(
        f"[cross_device_parity] vectors={tot['vectors']} evals={tot['evaluations']} "
        f"decisions={tot['decision_matches']}/{tot['decision_checks']} ({tot['decision_agreement_pct']:.4f}%) "
        f"scalars={tot['scalar_checks']} max_diff={tot['max_abs_diff']:.3e} "
        f"mismatches={tot['mismatch_count']} sha256={digest[:16]} "
        f"wall={telemetry['total_wall_s']:.3f}s rss={telemetry['max_peak_rss_mb']:.2f}MB"
        f"(py={telemetry['python_peak_rss_mb']:.2f}MB,node={telemetry['node_peak_rss_mb']:.2f}MB)"
    )
    if not scorecard["criteria"]["all_deterministic_gates_passed"]:
        for key, sub in scorecard["subsystems"].items():
            if not sub["passed"]:
                print(f"  FAIL {key}: {sub['sample_mismatches']}", file=sys.stderr)
        return 1
    if not (telemetry["c4_wall_under_20s"] and telemetry["c4_rss_under_180mb"]):
        print(f"  FAIL C4 resource budget: {telemetry}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
