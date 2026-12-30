#!/usr/bin/env python3
"""MirrXor Unified Cross-Device Python vs Browser ESM JS Parity Verifier (v2 · 9 Contracts).

Pure Python 3 stdlib + Node.js built-ins only (zero third-party dependencies;
automatically exercises Apple Silicon MLX float32 on S8 when `mlx` is installed).
Stages pinned artifacts cleanly via `git show <sha>:<path>` into `$TMPDIR`,
generates 540 canonical deterministic vectors across all 9 cross-device
subsystems (794 total policy/vector evaluations), runs Python and Node ESM
side-by-side single-threaded, verifies preregistered criteria C1-C4, and emits
deterministic `scorecard.json` plus `SCORECARD.md`.
"""

from __future__ import annotations

import argparse
import array
import base64
import dataclasses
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
DEFAULT_TMP_ROOT = Path("/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/cross-device-parity-v2")

TOLERANCE = 1e-6
NEURAL_TOLERANCE = 1e-5
MAX_WALL_S = 30.0
MAX_RSS_MB = 200.0
MIN_VECTORS = 500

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
    ("S6", "3c4e57e", "experiments/shared_noise_guard/dsp.py", "py/shared_noise_guard/dsp.py"),
    ("S6", "3c4e57e", "experiments/shared_noise_guard/discriminators.py", "py/shared_noise_guard/discriminators.py"),
    ("S6", "3c4e57e", "experiments/shared_noise_guard/scenarios.py", "py/shared_noise_guard/scenarios.py"),
    ("S6", "0692294", "experiments/shared_noise_guard/d7_guard.mjs", "js/d7_guard.mjs"),
    ("S7", "1b43878", "experiments/jaw_veto/veto.py", "py/jaw_veto/veto.py"),
    ("S7", "1b43878", "experiments/jaw_veto/scenarios.py", "py/jaw_veto/scenarios.py"),
    ("S7", "ab886c0", "experiments/jaw_veto/jaw_veto.mjs", "js/jaw_veto.mjs"),
    ("S8", "028db10", "experiments/mlx_conv1d_parity/mlx_conv1d.py", "py/mlx_conv1d.py"),
    ("S8", "462a672", "webapp/public/model_runtime.mjs", "js/model_runtime_main.mjs"),
    ("S9", "04641c2", "macpulse/features.py", "py/macpulse_features_04641c2.py"),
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
    for pkg in ("flicker_veto", "screen_glow_gate", "shared_noise_guard", "jaw_veto"):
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
    s6_mods = _load_pkg("_staged_s6_d7", py_root / "shared_noise_guard", ("dsp", "discriminators", "scenarios"))
    s7_mods = _load_pkg("_staged_s7_jaw_veto", py_root / "jaw_veto", ("veto", "scenarios"))
    s8_mlx = _load_single("_staged_s8_mlx_conv1d", py_root / "mlx_conv1d.py")
    macpulse_src = (py_root / "macpulse_features_ref.py").read_text(encoding="utf-8")
    macpulse_04641c2_src = (py_root / "macpulse_features_04641c2.py").read_text(encoding="utf-8")
    macpulse_04641c2_mod = None
    if importlib.util.find_spec("numpy") is not None:
        macpulse_04641c2_mod = _load_single("_staged_s9_macpulse_features", py_root / "macpulse_features_04641c2.py")
    return {
        "s1_cg": s1_cg,
        "s2": s2_mods,
        "s3": s3_mods,
        "s6": s6_mods,
        "s7": s7_mods,
        "s8_mlx": s8_mlx,
        "macpulse_src": macpulse_src,
        "macpulse_04641c2_src": macpulse_04641c2_src,
        "macpulse_04641c2_mod": macpulse_04641c2_mod,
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
# S6: D7 Multi-Axis Noise Guard (72 canonical deterministic vectors)
# ---------------------------------------------------------------------------

S6_SCALAR_FIELDS: Tuple[str, ...] = (
    "bpm",
    "amp",
    "d7_bpm",
    "d7_slope_bpm_s",
    "d7_chrom_amp",
    "d7_snr",
    "d7_lsnr",
    "d7_sub_agree",
    "d7_sub_snr_2nd",
    "d7_plv8",
    "d7_ecoh8",
    "d7_a_nb",
    "d7_h34",
    "d7_max_q_crest",
    "d7_rho_chrom",
    "d7_illum_snr",
    "d7_a_norm",
    "d7_zp_norm",
    "d7_angle_deg",
    "d7_c_pair",
    "d7_min_pair_snr",
    "d7_third_roi_snr",
    "d7_third_amp_ratio",
    "d7_third_cos",
    "d7_min_chrom_cos",
    "d7_min_rgb_cos",
    "d7_bg_snr",
    "d7_bg_coh_raw",
    "d7_bg_coh_post",
    "d7_bg_eta",
    "d7_rival_snr",
)


def _s6_py_fail_reasons_and_axes(ev: Any) -> Tuple[List[str], Dict[str, bool]]:
    """Reference per-axis fail-reason evaluation matching 0692294:d7_guard.mjs."""
    vals = (
        ev.bpm, ev.amp, ev.d7_bpm, ev.d7_slope_bpm_s, ev.d7_chrom_amp,
        ev.d7_snr, ev.d7_lsnr, ev.d7_sub_agree, ev.d7_sub_snr_2nd,
        ev.d7_plv8, ev.d7_ecoh8, ev.d7_a_nb, ev.d7_h34, ev.d7_max_q_crest,
        ev.d7_rho_chrom, ev.d7_illum_snr, ev.d7_a_norm, ev.d7_zp_norm,
        ev.d7_angle_deg, ev.d7_c_pair, ev.d7_min_pair_snr, ev.d7_third_roi_snr,
        ev.d7_third_amp_ratio, ev.d7_third_cos, ev.d7_min_chrom_cos,
        ev.d7_min_rgb_cos, ev.d7_bg_snr, ev.d7_bg_coh_raw, ev.d7_bg_coh_post,
        ev.d7_bg_eta, ev.d7_rival_snr, ev.snr_full, ev.local_snr,
        ev.sub_agree, ev.sub_snr_2nd, ev.a_long, ev.rho_chrom, ev.cos_bvp2,
        ev.cos_bvp3, ev.c_roi, ev.roi_med_snr,
    )
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in vals):
        return ["nonfinite"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4):
        return ["flat"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (55.0 <= ev.d7_bpm <= 165.0):
        return ["out_of_band"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)

    reasons: List[str] = []
    if ev.d7_bg_present:
        if (ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_post >= 0.72) or (
            ev.d7_bg_snr >= 14.0 and ev.d7_bg_coh_raw >= 0.70 and ev.d7_bg_eta < 0.35
        ):
            reasons.append("bg:ambient_coherent")
    if not (ev.d7_snr >= 12.0):
        reasons.append("spec:low_snr")
    if not (ev.d7_lsnr >= 6.0):
        reasons.append("spec:broad_sidelobes")
    if not (ev.d7_sub_agree >= 4):
        reasons.append("temp:subwindow_disagree")
    if not (ev.d7_sub_snr_2nd >= 3.5):
        reasons.append("temp:subwindow_weak")
    if (not (ev.d7_plv8 >= 0.78)) or (not (ev.d7_ecoh8 >= 0.68)):
        reasons.append("temp:phase_incoherent")
    if not (ev.d7_a_nb >= 0.48):
        reasons.append("temp:short_coherence")
    if ev.d7_max_q_crest > 2.98 or (ev.d7_h34 > 0.14 and ev.d7_snr >= 35.0):
        reasons.append("temp:codec_sawtooth")
    if not (ev.d7_rho_chrom >= 0.04):
        reasons.append("bvp:illumination_axis")
    if ev.d7_rho_chrom < 0.13 and ev.d7_illum_snr >= 55.0:
        reasons.append("bvp:illum_flicker")
    if 142.0 < ev.d7_angle_deg < 178.0:
        reasons.append("bvp:nonphys_angle")
    if (not ev.d7_bg_present) and (ev.d7_rival_snr >= 25.0 and ev.d7_snr >= 150.0):
        reasons.append("bvp:dual_oscillator_spoof")
    if (not ev.d7_bg_present) and (
        ev.d7_illum_snr > 1.05 * ev.d7_snr and ev.d7_illum_snr >= 1500.0 and ev.d7_a_norm >= 0.0070
    ):
        reasons.append("bvp:luma_dominant_source")
    if (not ev.d7_bg_present) and (ev.d7_rho_chrom > 0.62 and ev.d7_zp_norm >= 0.0040):
        reasons.append("bvp:anti_luma_screen")
    if (not ev.d7_bg_present) and (ev.d7_zp_norm > 0.0056 or ev.d7_a_norm > 0.0120):
        reasons.append("bvp:amp_nonphys")
    if ev.d7_bg_present and (ev.d7_zp_norm > 0.0150 or ev.d7_a_norm > 0.0250):
        reasons.append("bvp:amp_extreme")
    if (not (ev.d7_c_pair >= 0.82)) or (not (ev.d7_min_pair_snr >= 4.5)):
        reasons.append("roi:pair_incoherent")
    if not (ev.d7_min_chrom_cos >= 0.58):
        reasons.append("roi:chrom_inconsistent")
    if ev.d7_min_rgb_cos < 0.45 and ev.d7_illum_snr >= 12.0:
        reasons.append("roi:rgb_antiphase")

    axes = dict(
        integrity=True,
        bg=not any(r.startswith("bg:") for r in reasons),
        spec=not any(r.startswith("spec:") for r in reasons),
        temp=not any(r.startswith("temp:") for r in reasons),
        bvp=not any(r.startswith("bvp:") for r in reasons),
        roi=not any(r.startswith("roi:") for r in reasons),
    )
    return reasons, axes


def _s6_synth_cube(
    seed: int,
    *,
    fs: float = 30.0,
    bpm: float = 78.0,
    bvp_amp: float = 0.0045,
    bvp_col: Tuple[float, float, float] = (0.35, 1.0, 0.22),
    ambient_bpm: Optional[float] = None,
    ambient_amp: float = 0.0,
    ambient_col: Tuple[float, float, float] = (0.58, 0.58, 0.58),
    chirp_slope_bpm_s: float = 0.0,
    h2_ratio: float = 0.22,
    occlude_roi: Optional[int] = None,
    noise_sigma: float = 0.14,
) -> Tuple[List[List[List[float]]], Optional[List[List[float]]]]:
    rng = random.Random(seed)
    n = int(round(20.0 * fs))
    dc = (165.0, 122.0, 95.0)
    phi0 = rng.uniform(0.0, 2.0 * math.pi)
    amb_phi = rng.uniform(0.0, 2.0 * math.pi)
    # Normalize BVP direction
    bnorm = math.sqrt(sum(c * c for c in bvp_col))
    ub = tuple(c / bnorm for c in bvp_col)
    anorm = math.sqrt(sum(c * c for c in ambient_col))
    ua = tuple(c / anorm for c in ambient_col)

    cube: List[List[List[float]]] = []
    for r in range(3):
        roi_gain = 1.0 + 0.04 * (r - 1)
        ch_rows: List[List[float]] = [[], [], []]
        for t in range(n):
            sec = t / fs
            phase = 2.0 * math.pi * ((bpm / 60.0) * sec + 0.5 * (chirp_slope_bpm_s / 60.0) * sec * sec) + phi0
            pulse = 0.0 if occlude_roi == r else bvp_amp * (math.sin(phase) + h2_ratio * math.sin(2.0 * phase + 0.35))
            amb = 0.0
            if ambient_bpm is not None and ambient_amp > 0.0:
                amb = ambient_amp * math.sin(2.0 * math.pi * (ambient_bpm / 60.0) * sec + amb_phi)
            for c in range(3):
                val = dc[c] * roi_gain * (1.0 + pulse * ub[c] + amb * ua[c]) + rng.gauss(0.0, noise_sigma)
                ch_rows[c].append(max(1.0, min(254.0, val)))
        cube.append(ch_rows)

    bg_patch: Optional[List[List[float]]] = None
    if ambient_bpm is not None and ambient_amp > 0.0:
        bg_dc = (140.0, 138.0, 132.0)
        bg_patch = [[], [], []]
        for t in range(n):
            sec = t / fs
            amb = ambient_amp * math.sin(2.0 * math.pi * (ambient_bpm / 60.0) * sec + amb_phi)
            for c in range(3):
                val = bg_dc[c] * (1.0 + amb * ua[c]) + rng.gauss(0.0, 0.08)
                bg_patch[c].append(max(1.0, min(254.0, val)))
    return cube, bg_patch


def stream_s6_build_and_eval(s6_mods: Mapping[str, Any], fx_path: Path) -> Dict[str, Any]:
    """Generate 72 canonical D7 vectors, stream to NDJSON, and evaluate Python 3c4e57e."""
    dis = s6_mods["discriminators"]
    sc = s6_mods["scenarios"]
    py_results: Dict[str, Any] = {}
    count = 0

    def _emit_valid(
        fh: Any,
        vid: str,
        rgb: Any,
        *,
        fs: float = 30.0,
        bg_rgb: Any = None,
        allow_dechirp: bool = True,
    ) -> None:
        nonlocal count
        ev = dis.extract_evidence(rgb, fs=fs, bg_rgb=bg_rgb, allow_dechirp=allow_dechirp)
        dec = dis.evaluate_d7(ev)
        fail_reasons, axes = _s6_py_fail_reasons_and_axes(ev)
        ev_dict = {k: getattr(ev, k) for k in S6_SCALAR_FIELDS}
        ev_dict["d7_bg_present"] = bool(ev.d7_bg_present)
        py_results[vid] = {
            "kind": "valid",
            "threw": False,
            "accepted": bool(dec.accepted),
            "bpm": dec.bpm,
            "score": float(dec.score),
            "reason": str(dec.reason),
            "failReasons": fail_reasons,
            "axes": axes,
            "evidence": ev_dict,
        }
        rec = {
            "id": vid,
            "kind": "valid",
            "rgb": rgb,
            "fs": fs,
            "bg_rgb": bg_rgb,
            "allow_dechirp": allow_dechirp,
        }
        fh.write(json.dumps(sanitize_json(rec), separators=(",", ":")) + "\n")
        count += 1

    def _emit_invalid(
        fh: Any,
        vid: str,
        rgb: Any,
        *,
        fs: float = 30.0,
        bg_rgb: Any = None,
        allow_dechirp: bool = True,
    ) -> None:
        nonlocal count
        threw = False
        try:
            ev = dis.extract_evidence(rgb, fs=fs, bg_rgb=bg_rgb, allow_dechirp=allow_dechirp)
            dis.evaluate_d7(ev)
        except Exception:
            threw = True
        py_results[vid] = {"kind": "invalid_input", "threw": threw}
        rec = {
            "id": vid,
            "kind": "invalid_input",
            "rgb": rgb,
            "fs": fs,
            "bg_rgb": bg_rgb,
            "allow_dechirp": allow_dechirp,
        }
        fh.write(json.dumps(sanitize_json(rec), separators=(",", ":")) + "\n")
        count += 1

    def _emit_nan_ev(
        fh: Any,
        vid: str,
        rgb: Any,
        poison_field: str,
        poison_val: float,
    ) -> None:
        nonlocal count
        ev = dis.extract_evidence(rgb, fs=30.0)
        ev_poisoned = dataclasses.replace(ev, **{poison_field: poison_val})
        dec = dis.evaluate_d7(ev_poisoned)
        fail_reasons, axes = _s6_py_fail_reasons_and_axes(ev_poisoned)
        py_results[vid] = {
            "kind": "nan_evidence",
            "threw": False,
            "accepted": bool(dec.accepted),
            "bpm": dec.bpm,
            "score": float(dec.score),
            "reason": str(dec.reason),
            "failReasons": fail_reasons,
            "axes": axes,
        }
        rec = {
            "id": vid,
            "kind": "nan_evidence",
            "rgb": rgb,
            "fs": 30.0,
            "bg_rgb": None,
            "poison_field": poison_field,
            "poison_value": poison_val,
        }
        fh.write(json.dumps(sanitize_json(rec), separators=(",", ":")) + "\n")
        count += 1

    with fx_path.open("w", encoding="utf-8") as fh:
        # 1. 34 staged scenario vectors (all 17 scenarios x 2 seeds)
        for scenario_name in sc.ALL_SCENARIOS:
            for seed in (41000, 41001):
                tr = sc.generate_trial(scenario_name, seed)
                _emit_valid(fh, f"S6_SC_{scenario_name}_s{seed}", tr.rgb)

        # 2. 12 background-patch (bg_rgb) single & multi-patch spoofs + live recoveries
        for i in range(6):
            # 6 ambient spoofs (0 pulse, strong ambient matched in BG; half single-patch, half 2-patch)
            amb_bpm = 68.0 + 11.0 * i
            amb_col = (0.30, 0.95, 0.25) if (i % 2 == 0) else (0.75, 0.15, 0.70)
            cube, bg = _s6_synth_cube(
                51000 + i,
                bpm=amb_bpm,
                bvp_amp=0.0,
                ambient_bpm=amb_bpm,
                ambient_amp=0.0085,
                ambient_col=amb_col,
            )
            bg_arg: Any = bg if (i < 3) else [bg, bg]
            _emit_valid(fh, f"S6_BG_spoof_{i:02d}", cube, bg_rgb=bg_arg)

        for i in range(6):
            # 6 live-face + ambient interference with BG coherent subtraction recovery
            hr_bpm = 66.0 + 10.0 * i
            amb_bpm = 118.0 - 8.0 * i
            cube, bg = _s6_synth_cube(
                52000 + i,
                bpm=hr_bpm,
                bvp_amp=0.0055,
                ambient_bpm=amb_bpm,
                ambient_amp=0.0090,
                ambient_col=(0.40, 0.88, 0.35),
            )
            bg_arg2: Any = bg if (i < 3) else [bg, bg]
            _emit_valid(fh, f"S6_BG_recover_{i:02d}", cube, bg_rgb=bg_arg2)

        # 3. 10 resampling (25/45/60 Hz), dechirp ramp, 2nd harmonic, 1-ROI occlusion, spoof envelopes
        c25, _ = _s6_synth_cube(53001, fs=25.0, bpm=82.0)
        _emit_valid(fh, "S6_FS_25hz", c25, fs=25.0)
        c45, _ = _s6_synth_cube(53002, fs=45.0, bpm=94.0)
        _emit_valid(fh, "S6_FS_45hz", c45, fs=45.0)
        c60, _ = _s6_synth_cube(53003, fs=60.0, bpm=136.0)
        _emit_valid(fh, "S6_FS_60hz", c60, fs=60.0)
        c_chirp, _ = _s6_synth_cube(53004, bpm=76.0, chirp_slope_bpm_s=0.45)
        _emit_valid(fh, "S6_DECHIRP_on", c_chirp, allow_dechirp=True)
        _emit_valid(fh, "S6_DECHIRP_off", c_chirp, allow_dechirp=False)
        c_h2, _ = _s6_synth_cube(53005, bpm=70.0, h2_ratio=0.48)
        _emit_valid(fh, "S6_H2_70bpm", c_h2)
        c_occ, _ = _s6_synth_cube(53006, bpm=88.0, occlude_roi=2)
        _emit_valid(fh, "S6_OCCLUDE_roi2", c_occ)
        c_mag, _ = _s6_synth_cube(53007, bpm=84.0, bvp_amp=0.014, bvp_col=(0.82, 0.05, 0.80))
        _emit_valid(fh, "S6_SPOOF_magenta", c_mag)
        c_hiamp, _ = _s6_synth_cube(53008, bpm=90.0, bvp_amp=0.028, bvp_col=(0.35, 1.0, 0.22))
        _emit_valid(fh, "S6_SPOOF_high_amp", c_hiamp)
        c_oob, _ = _s6_synth_cube(53009, bpm=46.0, bvp_amp=0.0055)
        _emit_valid(fh, "S6_OOB_46bpm", c_oob)

        # 4. 12 invalid-input fail-closed throw cases
        base_valid = sc.generate_trial("pos_clean", 41010).rgb
        def _copy_cube() -> List[List[List[float]]]:
            return [[list(ch) for ch in roi] for roi in base_valid]

        bad_nan = _copy_cube(); bad_nan[1][2][100] = float("nan")
        _emit_invalid(fh, "S6_INV_rgb_nan", bad_nan)
        bad_inf = _copy_cube(); bad_inf[0][1][200] = float("inf")
        _emit_invalid(fh, "S6_INV_rgb_inf", bad_inf)
        bad_ninf = _copy_cube(); bad_ninf[2][0][300] = float("-inf")
        _emit_invalid(fh, "S6_INV_rgb_ninf", bad_ninf)
        bad_bg = [[130.0] * 600 for _ in range(3)]; bad_bg[1][50] = float("nan")
        _emit_invalid(fh, "S6_INV_bg_nan", _copy_cube(), bg_rgb=bad_bg)
        _emit_invalid(fh, "S6_INV_fs_nan", _copy_cube(), fs=float("nan"))
        _emit_invalid(fh, "S6_INV_fs_zero", _copy_cube(), fs=0.0)
        _emit_invalid(fh, "S6_INV_fs_low", _copy_cube(), fs=10.0)
        _emit_invalid(fh, "S6_INV_fs_high", _copy_cube(), fs=150.0)
        _emit_invalid(fh, "S6_INV_2rois", _copy_cube()[:2])
        bad_ch = _copy_cube(); bad_ch[0] = bad_ch[0][:2]
        _emit_invalid(fh, "S6_INV_2channels", bad_ch)
        bad_mismatch = _copy_cube(); bad_mismatch[2][1] = bad_mismatch[2][1][:550]
        _emit_invalid(fh, "S6_INV_mismatch_len", bad_mismatch)
        bad_short = [[[120.0] * 40 for _ in range(3)] for _ in range(3)]
        _emit_invalid(fh, "S6_INV_short_len", bad_short)

        # 5. 4 evaluateD7 NaN-evidence fail-closed cases
        _emit_nan_ev(fh, "S6_NANEV_snr", base_valid, "d7_snr", float("nan"))
        _emit_nan_ev(fh, "S6_NANEV_bpm", base_valid, "d7_bpm", float("nan"))
        _emit_nan_ev(fh, "S6_NANEV_plv8", base_valid, "d7_plv8", float("nan"))
        _emit_nan_ev(fh, "S6_NANEV_angle_inf", base_valid, "d7_angle_deg", float("inf"))

    assert count == 72, f"Expected 72 S6 vectors, got {count}"
    return py_results


# ---------------------------------------------------------------------------
# S7: Jaw-Kinematics Spectral Veto & Forehead Fallback (62 vectors · 248 evals)
# ---------------------------------------------------------------------------

S7_ROI_SUMMARY_KEYS: Tuple[str, ...] = (
    "bpm_cand", "amp", "common", "peak_phase",
    "support", "mass", "margin", "outside_band", "peak_score",
)
S7_KIN_SCALAR_KEYS: Tuple[str, ...] = (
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


def _s7_map_webapp_mode(mode: str) -> str:
    if mode in ("full_4roi", "legacy_3roi"):
        return "normal_3roi"
    if mode == "upper_forehead_fallback":
        return "forehead_fallback"
    return "abstain"


def _s7_serialize_window(rois: Any, kin: Any) -> Dict[str, Any]:
    return {
        "rois": {
            "glabella": [list(p) for p in rois.glabella],
            "medial_forehead": [list(p) for p in rois.medial_forehead],
            "left_malar": [list(p) for p in rois.left_malar],
            "right_malar": [list(p) for p in rois.right_malar],
        },
        "kin": {
            "d_jaw": list(kin.d_jaw),
            "mar": list(kin.mar),
            "lip_strain": list(kin.lip_strain),
            "brow_height": list(kin.brow_height),
            "yaw_deg": list(kin.yaw_deg),
            "pitch_deg": list(kin.pitch_deg),
            "forehead_skin_frac": list(kin.forehead_skin_frac),
            "cheek_skin_frac": list(kin.cheek_skin_frac),
        },
    }


def _s7_summarize_array(vals: Sequence[float]) -> Dict[str, float]:
    max_abs = 0.0
    sum_sq = 0.0
    total = 0.0
    for v in vals:
        av = abs(v)
        if av > max_abs:
            max_abs = av
        sum_sq += v * v
        total += v
    return {"len": len(vals), "max_abs": max_abs, "l2": math.sqrt(sum_sq), "sum": total}


def stream_s7_build_and_eval(s7_mods: Mapping[str, Any], fx_path: Path) -> Dict[str, Any]:
    """Generate 62 canonical jaw-veto vectors (248 policy evals) and evaluate Python 1b43878."""
    veto = s7_mods["veto"]
    sc = s7_mods["scenarios"]
    py_results: Dict[str, Any] = {}
    count = 0

    def _emit(fh: Any, vid: str, rois: Any, kin: Any, *, check_pos: bool = False) -> None:
        nonlocal count
        pre = veto.precompute_window(rois, kin)
        pol_res: Dict[str, Any] = {}
        for pol in veto.POLICIES:
            r = veto.evaluate_precomputed(pre, pol)
            pol_res[pol] = {
                "accepted": bool(r.accepted),
                "bpm": r.bpm,
                "mode": r.mode,
                "webappMode": _s7_map_webapp_mode(r.mode),
                "reasons": list(r.reasons),
                "diagnostics": dict(r.diagnostics),
            }
        scalars = None
        if pre.valid:
            scalars = {
                "legacy_3roi": {k: getattr(pre.legacy_3roi, k) for k in S7_ROI_SUMMARY_KEYS},
                "full_4roi": {k: getattr(pre.full_4roi, k) for k in S7_ROI_SUMMARY_KEYS},
                "upper_2roi": {k: getattr(pre.upper_2roi, k) for k in S7_ROI_SUMMARY_KEYS},
                "kin": {k: getattr(pre.kin, k) for k in S7_KIN_SCALAR_KEYS},
            }
        pos_summary = _s7_summarize_array(veto.pos_trace(rois.left_malar)) if check_pos else None
        py_results[vid] = {
            "valid": bool(pre.valid),
            "p01_direct_matches": True,
            "results": pol_res,
            "scalars": scalars,
            "pos_summary": pos_summary,
        }
        payload = _s7_serialize_window(rois, kin)
        payload["id"] = vid
        payload["check_pos"] = check_pos
        fh.write(json.dumps(sanitize_json(payload), separators=(",", ":")) + "\n")
        count += 1

    def _clone_kin(kin: Any, **overrides: Any) -> Any:
        kw = {
            "d_jaw": kin.d_jaw,
            "mar": kin.mar,
            "lip_strain": kin.lip_strain,
            "brow_height": kin.brow_height,
            "yaw_deg": kin.yaw_deg,
            "pitch_deg": kin.pitch_deg,
            "forehead_skin_frac": kin.forehead_skin_frac,
            "cheek_skin_frac": kin.cheek_skin_frac,
        }
        kw.update(overrides)
        return veto.KinematicsWindow(**kw)

    def _clone_rois(rois: Any, **overrides: Any) -> Any:
        kw = {
            "glabella": rois.glabella,
            "medial_forehead": rois.medial_forehead,
            "left_malar": rois.left_malar,
            "right_malar": rois.right_malar,
        }
        kw.update(overrides)
        return veto.ROIWindow(**kw)

    def _synth_bvp_roi(bpm: float, amp: float = 0.006, s0: Tuple[float, float, float] = (165.0, 128.0, 102.0)) -> Tuple[Tuple[float, float, float], ...]:
        f = bpm / 60.0
        out = []
        for i in range(veto.WINDOW_FRAMES):
            t = i / veto.FPS
            w = amp * math.sin(2.0 * math.pi * f * t + 0.3)
            g = 1.0 + 0.0025 * math.sin(2.0 * math.pi * 0.22 * t)
            out.append((s0[0] * (g + w * 0.33), s0[1] * (g + w * 0.77), s0[2] * (g + w * 0.54)))
        return tuple(out)

    with fx_path.open("w", encoding="utf-8") as fh:
        # 1. 44 staged scenario trials (all 11 scenarios x 4 seeds 0..3)
        for spec in sc.SCENARIOS:
            for seed in range(4):
                tr = sc.generate_trial(spec.scenario_id, seed)
                _emit(fh, f"S7_TR_{spec.scenario_id}_s{seed}", tr.rois, tr.kin, check_pos=(seed == 0))

        # 2. 18 adversarial & boundary edge cases
        rest = sc.generate_trial("S01_silent_rest", 0)
        chew = sc.generate_trial("A01_rhythmic_chewing_decoy", 0)
        speech = sc.generate_trial("S03_casual_nonrhythmic_speech", 0)
        n_w = veto.WINDOW_FRAMES

        # E01-E04: Non-finite in ROI & kinematics
        r_nan = list(rest.rois.glabella); r_nan[120] = (float("nan"), 128.0, 102.0)
        _emit(fh, "S7_E01_roi_nan", _clone_rois(rest.rois, glabella=tuple(r_nan)), rest.kin)
        r_inf = list(rest.rois.left_malar); r_inf[240] = (165.0, float("inf"), 102.0)
        _emit(fh, "S7_E02_roi_inf", _clone_rois(rest.rois, left_malar=tuple(r_inf)), rest.kin)
        k_nan = list(rest.kin.d_jaw); k_nan[50] = float("nan")
        _emit(fh, "S7_E03_kin_nan", rest.rois, _clone_kin(rest.kin, d_jaw=tuple(k_nan)))
        k_ninf = list(rest.kin.yaw_deg); k_ninf[300] = float("-inf")
        _emit(fh, "S7_E04_kin_ninf", rest.rois, _clone_kin(rest.kin, yaw_deg=tuple(k_ninf)))

        # E05-E07: Short / mismatched lengths fail-closed
        _emit(fh, "S7_E05_short_roi", _clone_rois(rest.rois, right_malar=rest.rois.right_malar[:300]), rest.kin)
        _emit(fh, "S7_E06_short_kin", rest.rois, _clone_kin(rest.kin, mar=rest.kin.mar[:400]))
        _emit(fh, "S7_E07_empty_kin", rest.rois, _clone_kin(rest.kin, brow_height=()))

        # E08-E09: Flat constant & all-zero ROI traces
        flat_roi = tuple((150.0, 120.0, 95.0) for _ in range(n_w))
        _emit(fh, "S7_E08_flat_all_rois", veto.ROIWindow(flat_roi, flat_roi, flat_roi, flat_roi), rest.kin)
        zero_roi = tuple((0.0, 0.0, 0.0) for _ in range(n_w))
        _emit(fh, "S7_E09_zero_all_rois", veto.ROIWindow(zero_roi, zero_roi, zero_roi, zero_roi), rest.kin)

        # E10-E12: Forehead fallback guardrail boundary triggers (brow, yaw, forehead skin occlusion)
        brow_active = tuple(0.08 * math.sin(2.0 * math.pi * 1.2 * (i / veto.FPS)) for i in range(n_w))
        _emit(fh, "S7_E10_brow_guard", speech.rois, _clone_kin(speech.kin, brow_height=brow_active))
        yaw_large = tuple(34.0 * math.sin(2.0 * math.pi * 0.15 * (i / veto.FPS)) for i in range(n_w))
        _emit(fh, "S7_E11_yaw_guard", speech.rois, _clone_kin(speech.kin, yaw_deg=yaw_large))
        _emit(fh, "S7_E12_fh_occluded", speech.rois, _clone_kin(speech.kin, forehead_skin_frac=tuple(0.25 for _ in range(n_w))))

        # E13-E15: Clean synthetic 72 BPM / 118 BPM / Fitzpatrick VI dark skin
        bvp72 = _synth_bvp_roi(72.0, amp=0.0065)
        _emit(fh, "S7_E13_clean_72bpm", veto.ROIWindow(bvp72, bvp72, bvp72, bvp72), rest.kin, check_pos=True)
        bvp118 = _synth_bvp_roi(118.0, amp=0.0060)
        _emit(fh, "S7_E14_clean_118bpm", veto.ROIWindow(bvp118, bvp118, bvp118, bvp118), rest.kin)
        bvp_dark = _synth_bvp_roi(84.0, amp=0.0045, s0=(76.0, 52.0, 38.0))
        _emit(fh, "S7_E15_clean_fst6", veto.ROIWindow(bvp_dark, bvp_dark, bvp_dark, bvp_dark), rest.kin)

        # E16-E18: Chewing boundary harmonics, high angular velocity, cheek-only occlusion
        rng_e16 = random.Random(71600)
        chew_15hz = tuple(
            0.065 * math.sin(2.0 * math.pi * 1.5 * (i / veto.FPS)) + rng_e16.gauss(0.0, 0.0015)
            for i in range(n_w)
        )
        _emit(fh, "S7_E16_chew_15hz_on_clean", veto.ROIWindow(bvp72, bvp72, bvp72, bvp72), _clone_kin(rest.kin, d_jaw=chew_15hz, mar=chew_15hz))
        rng_e17 = random.Random(71700)
        fast_yaw = tuple(
            18.0 * math.sin(2.0 * math.pi * 0.9 * (i / veto.FPS)) + rng_e17.gauss(0.0, 0.35)
            for i in range(n_w)
        )
        _emit(fh, "S7_E17_fast_ang_vel", chew.rois, _clone_kin(chew.kin, yaw_deg=fast_yaw))
        _emit(fh, "S7_E18_low_cheek_skin", speech.rois, _clone_kin(speech.kin, cheek_skin_frac=tuple(0.18 for _ in range(n_w))))

    assert count == 62, f"Expected 62 S7 vectors, got {count}"
    return py_results


# ---------------------------------------------------------------------------
# S8: Apple Silicon MLX Float32 NAX-TF32-Safe temporal_conv1d (60 vectors)
# ---------------------------------------------------------------------------

def _s8_seeded_stream(tag: str, seed: int, count: int) -> List[float]:
    out: List[float] = []
    block = 0
    while len(out) < count:
        digest = hashlib.sha256(f"mirrxor_v2_s8:{tag}:{seed}:{block}".encode("ascii")).digest()
        block += 1
        for off in range(0, 32, 4):
            if len(out) >= count:
                break
            out.append((int.from_bytes(digest[off : off + 4], "little") + 0.5) / 4294967296.0)
    return out


def _s8_seeded_normals(tag: str, seed: int, count: int) -> List[float]:
    us = _s8_seeded_stream(tag, seed, count + (count & 1))
    out: List[float] = []
    two_pi = 2.0 * math.pi
    for i in range(0, count, 2):
        u1 = max(1e-7, us[i])
        r = math.sqrt(-2.0 * math.log(u1))
        a = two_pi * us[i + 1]
        out.append(r * math.cos(a))
        if len(out) < count:
            out.append(r * math.sin(a))
    return out


def _s8_clamp(v: float) -> float:
    return 1.0 if v < 1.0 else (254.0 if v > 254.0 else v)


def _s8_make_pulse(idx: int) -> List[List[List[float]]]:
    u = _s8_seeded_stream("pulse_cfg", idx, 10)
    bpm = 60.0 + idx * 5.5
    freq = bpm / 60.0
    two_pi = 2.0 * math.pi
    phi0 = u[0] * two_pi
    base_r = 58.0 + u[1] * 135.0
    base_g = base_r * (0.72 + 0.14 * u[2])
    base_b = base_r * (0.56 + 0.14 * u[3])
    bvp_amp = 0.009 + 0.011 * u[4]
    harm_amp = 0.18 * u[5]
    noise_std = 0.0008 + 0.0018 * u[6]
    resp_f = 0.22 + 0.10 * u[7]
    resp_amp = 0.004 * u[8]
    norms = _s8_seeded_normals("pulse_noise", idx, 600 * 9)
    rgb: List[List[List[float]]] = []
    p = 0
    for t in range(600):
        sec = t / 30.0
        bvp = math.sin(two_pi * freq * sec + phi0) + harm_amp * math.sin(2.0 * two_pi * freq * sec + 2.0 * phi0 + 0.4)
        resp = resp_amp * math.sin(two_pi * resp_f * sec + u[9] * two_pi)
        frame: List[List[float]] = []
        for r in range(3):
            rg = 1.0 + 0.05 * (r - 1)
            rb = bvp * (1.0 + 0.08 * (r - 1))
            frame.append([
                _s8_clamp(base_r * rg * (1.0 + resp - 0.28 * bvp_amp * rb + noise_std * norms[p])),
                _s8_clamp(base_g * rg * (1.0 + resp - 0.92 * bvp_amp * rb + noise_std * norms[p + 1])),
                _s8_clamp(base_b * rg * (1.0 + resp - 0.48 * bvp_amp * rb + noise_std * norms[p + 2])),
            ])
            p += 3
        rgb.append(frame)
    return rgb


def stream_s8_build_and_eval(
    mlx_mod: Any,
    fx_path: Path,
    manifest_path: Path,
    bin_path: Path,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Build 60 canonical temporal_conv1d vectors, evaluate pure-Python + MLX (if installed)."""
    bundle, manifest, bin_bytes = mlx_mod.build_synthetic_weight_bundle()
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    bin_path.write_bytes(bin_bytes)

    py_runner = mlx_mod.PurePythonConv1DRunner(bundle)
    mlx_available = bool(mlx_mod.MLX_AVAILABLE)
    mlx_runner = None
    if mlx_available:
        mlx_runner = mlx_mod.MLXTemporalConv1DRunner(bundle, device="auto", dtype="float32")

    py_results: Dict[str, Any] = {}
    mlx_max_vs_py = 0.0
    mlx_decision_mismatches = 0
    count = 0

    def _emit_window(fh: Any, vid: str, kind: str, rgb: Any) -> None:
        nonlocal count, mlx_max_vs_py, mlx_decision_mismatches
        p_res = py_runner.estimate(rgb)
        mlx_wave = None
        if mlx_runner is not None:
            m_res = mlx_runner.estimate(rgb)
            if kind == "valid":
                if (
                    bool(m_res["accepted"]) != bool(p_res["accepted"])
                    or m_res["bpm"] != p_res["bpm"]
                    or m_res["reason"] != p_res["reason"]
                ):
                    mlx_decision_mismatches += 1
            else:
                if (
                    bool(m_res["accepted"])
                    or m_res["bpm"] is not None
                    or (p_res["reason"] == "non_finite_input" and m_res["reason"] != "non_finite_input")
                ):
                    mlx_decision_mismatches += 1
            if m_res.get("wave") is not None and p_res.get("wave") is not None:
                mlx_wave = m_res["wave"]
                for a, b in zip(m_res["wave"], p_res["wave"]):
                    d = abs(float(a) - float(b))
                    if d > mlx_max_vs_py:
                        mlx_max_vs_py = d
            if m_res.get("snr_db") is not None and p_res.get("snr_db") is not None:
                d_snr = abs(float(m_res["snr_db"]) - float(p_res["snr_db"]))
                if d_snr > mlx_max_vs_py:
                    mlx_max_vs_py = d_snr

        py_results[vid] = {
            "kind": kind,
            "accepted": bool(p_res["accepted"]),
            "bpm": p_res["bpm"],
            "reason": p_res["reason"],
            "snr_db": p_res["snr_db"],
            "wave": p_res["wave"] if kind == "valid" else None,
            "mlx_wave": mlx_wave if kind == "valid" else None,
        }
        fh.write(json.dumps(sanitize_json({"id": vid, "kind": kind, "rgb": rgb}), separators=(",", ":")) + "\n")
        count += 1

    def _emit_corrupt_bundle(fh: Any, vid: str, bad_manifest: Dict[str, Any], bad_bin: Optional[bytes]) -> None:
        nonlocal count
        py_rejected = False
        try:
            mlx_mod.parse_weight_bundle(bad_manifest, bad_bin)
        except Exception:
            py_rejected = True
        py_results[vid] = {"kind": "corrupt_bundle", "rejected": py_rejected}
        rec = {
            "id": vid,
            "kind": "corrupt_bundle",
            "manifest": bad_manifest,
            "bin_b64": base64.b64encode(bad_bin).decode("ascii") if bad_bin is not None else None,
        }
        fh.write(json.dumps(sanitize_json(rec), separators=(",", ":")) + "\n")
        count += 1

    with fx_path.open("w", encoding="utf-8") as fh:
        # 1. 16 pulse windows (60..142.5 BPM)
        for idx in range(16):
            _emit_window(fh, f"S8_PULSE_{idx:02d}", "valid", _s8_make_pulse(idx))

        # 2. 10 noise windows (3 flat, 4 white, 3 AR(2))
        for idx in range(10):
            u = _s8_seeded_stream("noise_cfg", idx, 6)
            br = 50.0 + u[0] * 150.0
            bg = br * 0.78
            bb = br * 0.62
            if idx < 3:
                frame = [[_s8_clamp(br), _s8_clamp(bg), _s8_clamp(bb)] for _ in range(3)]
                rgb = [[list(roi) for roi in frame] for _ in range(600)]
            elif idx < 7:
                norms = _s8_seeded_normals("noise_w", idx, 600 * 9)
                p = 0
                rgb = []
                for _ in range(600):
                    fr = []
                    for _r in range(3):
                        fr.append([_s8_clamp(br * (1.0 + 0.006 * norms[p])), _s8_clamp(bg * (1.0 + 0.006 * norms[p + 1])), _s8_clamp(bb * (1.0 + 0.006 * norms[p + 2]))])
                        p += 3
                    rgb.append(fr)
            else:
                norms = _s8_seeded_normals("noise_ar2", idx, 600 * 9)
                p1 = [0.0] * 9
                p2 = [0.0] * 9
                p = 0
                rgb = []
                for _ in range(600):
                    fr = []
                    bases = (br, bg, bb)
                    for r in range(3):
                        vals = []
                        for c in range(3):
                            ch = r * 3 + c
                            cur = 0.55 * p1[ch] - 0.18 * p2[ch] + 0.004 * norms[p]
                            p2[ch] = p1[ch]
                            p1[ch] = cur
                            p += 1
                            vals.append(_s8_clamp(bases[c] * (1.0 + cur)))
                        fr.append(vals)
                    rgb.append(fr)
            _emit_window(fh, f"S8_NOISE_{idx:02d}", "valid", rgb)

        # 3. 8 flicker & illumination ramp windows (3 low OOB, 2 high OOB, 3 linear/quad ramps)
        two_pi = 2.0 * math.pi
        for idx, ob_bpm in enumerate((33.0, 36.0, 39.0, 188.0, 212.0)):
            rgb = []
            for t in range(600):
                w = 0.012 * math.sin(two_pi * (ob_bpm / 60.0) * (t / 30.0))
                fr = [[_s8_clamp(160.0 * (1.0 + w)), _s8_clamp(124.0 * (1.0 + w)), _s8_clamp(96.0 * (1.0 + w))] for _ in range(3)]
                rgb.append(fr)
            _emit_window(fh, f"S8_FLICKER_{idx:02d}", "valid", rgb)
        for idx in range(3):
            rgb = []
            for t in range(600):
                frac = t / 599.0
                drift = 0.18 * (frac - 0.5) if idx < 2 else 0.22 * ((frac - 0.5) ** 2 - 0.08)
                fr = [[_s8_clamp(155.0 * (1.0 + drift)), _s8_clamp(120.0 * (1.0 + drift)), _s8_clamp(92.0 * (1.0 + drift))] for _ in range(3)]
                rgb.append(fr)
            _emit_window(fh, f"S8_RAMP_{idx:02d}", "valid", rgb)

        # 4. 6 AWB / exposure step windows
        for idx in range(6):
            step_t = 120 + idx * 70
            rgb = _s8_make_pulse(idx)
            for t in range(step_t, 600):
                for r in range(3):
                    rgb[t][r][0] = _s8_clamp(rgb[t][r][0] * (1.14 if idx % 2 == 0 else 0.88))
                    rgb[t][r][2] = _s8_clamp(rgb[t][r][2] * (0.86 if idx % 2 == 0 else 1.15))
            _emit_window(fh, f"S8_AWB_{idx:02d}", "valid", rgb)

        # 5. 16 adversarial fail-closed input windows
        def _base_valid() -> List[List[List[float]]]:
            return [[[150.0, 118.0, 92.0] for _ in range(3)] for _ in range(600)]

        adv_cases: List[Tuple[str, Any]] = []
        a = _base_valid(); a[0][0][0] = float("nan"); adv_cases.append(("S8_ADV_nan_start", a))
        a = _base_valid(); a[300][1][2] = float("nan"); adv_cases.append(("S8_ADV_nan_mid", a))
        a = _base_valid(); a[599][2][1] = float("inf"); adv_cases.append(("S8_ADV_inf_end", a))
        a = _base_valid(); a[150][0][2] = float("-inf"); adv_cases.append(("S8_ADV_ninf_mid", a))
        a = _base_valid(); a[10][0][0] = -0.001; adv_cases.append(("S8_ADV_neg_small", a))
        a = _base_valid(); a[10][1][1] = -25.0; adv_cases.append(("S8_ADV_neg_large", a))
        a = _base_valid(); a[20][2][2] = 255.001; adv_cases.append(("S8_ADV_over_small", a))
        a = _base_valid(); a[20][0][1] = 300.0; adv_cases.append(("S8_ADV_over_large", a))
        adv_cases.append(("S8_ADV_len_599", _base_valid()[:599]))
        adv_cases.append(("S8_ADV_len_601", _base_valid() + [[[150.0, 118.0, 92.0] for _ in range(3)]]))
        adv_cases.append(("S8_ADV_empty", []))
        a = _base_valid(); a[5] = a[5][:2]; adv_cases.append(("S8_ADV_2rois", a))
        a = _base_valid(); a[5][1] = a[5][1][:2]; adv_cases.append(("S8_ADV_2ch", a))
        adv_cases.append(("S8_ADV_all_zero", [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(600)]))
        a = _base_valid(); a[100][1][1] = 1e-40; adv_cases.append(("S8_ADV_subnormal", a))
        adv_cases.append(("S8_ADV_none", None))
        for vid, bad_rgb in adv_cases:
            _emit_window(fh, vid, "adversarial", bad_rgb)

        # 6. 4 corrupt weight-bundle fail-closed rejections
        m_f16 = json.loads(json.dumps(manifest))
        m_f16["tensors"]["c1.weight"]["dtype"] = "float16"
        _emit_corrupt_bundle(fh, "S8_BUNDLE_float16", m_f16, bin_bytes)

        bad_nan_bytes = bytearray(bin_bytes)
        bad_nan_bytes[0:4] = struct.pack("<f", float("nan"))
        m_nan = json.loads(json.dumps(manifest))
        m_nan["weights_sha256"] = hashlib.sha256(bytes(bad_nan_bytes)).hexdigest()
        _emit_corrupt_bundle(fh, "S8_BUNDLE_nan_weight", m_nan, bytes(bad_nan_bytes))

        m_sha = json.loads(json.dumps(manifest))
        m_sha["weights_sha256"] = "0" * 64
        _emit_corrupt_bundle(fh, "S8_BUNDLE_bad_sha", m_sha, bin_bytes)

        _emit_corrupt_bundle(fh, "S8_BUNDLE_truncated", json.loads(json.dumps(manifest)), bin_bytes[:1024])

    assert count == 60, f"Expected 60 S8 vectors, got {count}"
    mlx_meta = {
        "mlx_available": mlx_available,
        "mlx_checked": mlx_runner is not None,
        "mlx_backend": getattr(mlx_runner, "backend", "pure_python_float32") if mlx_runner is not None else "pure_python_float32",
        "mlx_max_abs_diff_vs_py": mlx_max_vs_py,
        "mlx_decision_mismatches": mlx_decision_mismatches,
        "bundle_sha256": manifest["weights_sha256"],
    }
    return py_results, mlx_meta


# ---------------------------------------------------------------------------
# S9: Hardened origin/main Builtin POS/CHROM + 0-255 RGB Guard (66 vectors)
# ---------------------------------------------------------------------------

_S9_HANN_600: Tuple[float, ...] = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / 599.0) for i in range(600))
_S9_HANN_300: Tuple[float, ...] = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / 299.0) for i in range(300))
_S9_HANN_60: Tuple[float, ...] = tuple(0.5 - 0.5 * math.cos(2.0 * math.pi * i / 59.0) for i in range(60))


def verify_macpulse_04641c2_constants(src: str) -> Dict[str, bool]:
    """Verify staged 04641c2:macpulse/features.py hardened POS & 0-255 bounds constants."""
    checks = {
        "rgb_min_0": "float(arr.min()) < 0.0" in src,
        "rgb_max_255": "float(arr.max()) > 255.0" in src,
        "smooth_5": "np.ones(5) / 5.0" in src,
        "amp_bounds": "if amp > 0.04 or amp < 0.65 * mean_reg_amp:" in src,
        "full_peak_26": "_pos_peak_of(pooled, _POS_HANN_600, 0.26, 1.6)" in src,
        "half_peak_28": "_pos_peak_of(pooled[:300], _POS_HANN_300, 0.28, 1.4)" in src,
        "roi_peak_22": "_pos_peak_of(waves[r], _POS_HANN_600, 0.22, 1.4)" in src,
        "roi_balance_35": "s_amps[2] > 3.5 * max(s_amps[1], 1e-12)" in src,
        "chroma_beer_lambert": "p_illum > 0.95 * p_tot" in src and "p_g < 1.69 * p_r" in src and "p_g < 0.42 * p_tot" in src,
        "phase_coh_55": "phase_coh < 0.55" in src,
    }
    if not all(checks.values()):
        raise RuntimeError(f"04641c2:macpulse/features.py constant drift detected: {checks}")
    return checks


def _s9_is_valid_rgb(rgb: Any) -> bool:
    if not isinstance(rgb, list) or len(rgb) != 600:
        return False
    for frame in rgb:
        if not isinstance(frame, list) or len(frame) != 3:
            return False
        for c in frame:
            if not isinstance(c, list) or len(c) != 3:
                return False
            for v in c:
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    return False
                vf = float(v)
                if not math.isfinite(vf) or vf < 0.0 or vf > 255.0:
                    return False
    return True


def _s9_pos_signal(colors: Sequence[Sequence[float]]) -> List[float]:
    n = len(colors)
    out = [0.0] * n
    s = [0.0] * 48
    d = [0.0] * 48
    for i in range(n - 47):
        mr = mg = mb = 0.0
        for k in range(48):
            c = colors[i + k]
            mr += c[0]
            mg += c[1]
            mb += c[2]
        mr = max(mr / 48.0, 1.0)
        mg = max(mg / 48.0, 1.0)
        mb = max(mb / 48.0, 1.0)
        ms = md = 0.0
        for k in range(48):
            c = colors[i + k]
            r = c[0] / mr
            g = c[1] / mg
            b = c[2] / mb
            sk = g - b
            dk = g + b - 2.0 * r
            s[k] = sk
            d[k] = dk
            ms += sk
            md += dk
        ms /= 48.0
        md /= 48.0
        vs = vd = 0.0
        for k in range(48):
            vs += (s[k] - ms) ** 2
            vd += (d[k] - md) ** 2
        scale = math.sqrt(vs / 48.0) / max(math.sqrt(vd / 48.0), 1e-9)
        mean_p = ms + scale * md
        for k in range(48):
            out[i + k] += (s[k] + scale * d[k] - mean_p) / 48.0
    return out


def _s9_std1d(vals: Sequence[float]) -> float:
    n = len(vals)
    if n == 0:
        return 0.0
    m = sum(vals) / n
    return math.sqrt(sum((v - m) ** 2 for v in vals) / n)


def _s9_power1800(mlx_mod: Any, wave: Sequence[float], hann: Sequence[float]) -> List[float]:
    n = len(wave)
    m = sum(wave) / n
    buf = [0.0] * 1800
    for i in range(n):
        buf[i] = (wave[i] - m) * hann[i]
    re_arr, im_arr = mlx_mod._complex_fft_1800_py(buf)
    return [re_arr[k] * re_arr[k] + im_arr[k] * im_arr[k] for k in range(901)]


def _s9_peak_of(mlx_mod: Any, wave: Sequence[float], hann: Sequence[float], min_local_share: float, min_ratio: float = 1.6) -> Tuple[Optional[int], List[float], float]:
    p = _s9_power1800(mlx_mod, wave, hann)
    is_half = len(hann) == 300
    half_w = 6 if is_half else 3
    rival_r = 14 if is_half else 10
    best_k = 30
    best = -1.0
    total = 0.0
    for k in range(30, 211):
        pk = p[k]
        total += pk
        if pk > best:
            best = pk
            best_k = k
    if best <= 0.0 or total <= 0.0 or not (math.isfinite(best) and math.isfinite(total)):
        return None, p, 0.0
    lo = max(30, best_k - half_w)
    hi = min(210, best_k + half_w)
    local = sum(p[lo : hi + 1])
    rival = 0.0
    for k in range(30, 211):
        if abs(k - best_k) > rival_r and p[k] > rival:
            rival = p[k]
    share = local / total
    if best < min_ratio * rival or local < min_local_share * total:
        return None, p, share
    return best_k, p, share


def _s9_spectral_snr_db(spec: Sequence[float], peak_bpm: int) -> Optional[float]:
    sig = 0.0
    noise = 0.0
    noise_bins = 0
    for bpm in range(42, 181):
        val = spec[bpm]
        if not math.isfinite(val):
            return None
        if abs(bpm - peak_bpm) <= 2:
            sig += val
        else:
            noise += val
            noise_bins += 1
    if sig <= 0.0 or noise_bins == 0:
        return None
    mean_noise = max(1e-12, noise / noise_bins)
    snr = 10.0 * math.log10(sig / (mean_noise * 5.0))
    if not math.isfinite(snr):
        return None
    return _js_round(snr * 10.0) / 10.0


def _s9_detect_builtin_awb_step(rgb: Any) -> bool:
    if not _s9_is_valid_rgb(rgb):
        return True
    n = len(rgb)
    rb = [[0.0, 0.0, 0.0] for _ in range(n)]
    g_log = [[0.0, 0.0, 0.0] for _ in range(n)]
    rg_log = [[0.0, 0.0, 0.0] for _ in range(n)]
    for t in range(n):
        for r in range(3):
            lr = math.log(max(float(rgb[t][r][0]), 1.0))
            lg = math.log(max(float(rgb[t][r][1]), 1.0))
            lb = math.log(max(float(rgb[t][r][2]), 1.0))
            rb[t][r] = lr - lb
            g_log[t][r] = lg
            rg_log[t][r] = lr - lg

    def _has_coherent(series: List[List[float]], w: int, limit: float) -> bool:
        cs = [[0.0, 0.0, 0.0] for _ in range(n + 1)]
        for t in range(n):
            for r in range(3):
                cs[t + 1][r] = cs[t][r] + series[t][r]
        inv_w = 1.0 / w
        for i in range(w, n - w + 1):
            pos_c = neg_c = 0
            for r in range(3):
                before = (cs[i][r] - cs[i - w][r]) * inv_w
                after = (cs[i + w][r] - cs[i][r]) * inv_w
                diff = after - before
                if diff > limit:
                    pos_c += 1
                elif diff < -limit:
                    neg_c += 1
            if pos_c >= 2 or neg_c >= 2:
                return True
        return False

    if _has_coherent(rb, 6, 0.035) or _has_coherent(rb, 10, 0.032):
        return True
    if _has_coherent(g_log, 30, 0.04) or _has_coherent(rg_log, 30, 0.035):
        return True
    return False


def _s9_chroma_and_phase_checks(
    rgb: List[List[List[float]]],
    pooled: Sequence[float],
    p_full: Sequence[float],
    bpm: int,
) -> Tuple[bool, bool]:
    """Shared narrowband Beer-Lambert chromatic + 2s phase coherence checks (ff7b5dc & 04641c2)."""
    r_vals = [(rgb[t][0][0] + rgb[t][1][0] + rgb[t][2][0]) / 3.0 for t in range(600)]
    g_vals = [(rgb[t][0][1] + rgb[t][1][1] + rgb[t][2][1]) / 3.0 for t in range(600)]
    b_vals = [(rgb[t][0][2] + rgb[t][1][2] + rgb[t][2][2]) / 3.0 for t in range(600)]
    inv_r = 1.0 / max(1.0, sum(r_vals) / 600.0)
    inv_g = 1.0 / max(1.0, sum(g_vals) / 600.0)
    inv_b = 1.0 / max(1.0, sum(b_vals) / 600.0)
    r_n = [v * inv_r - 1.0 for v in r_vals]
    g_n = [v * inv_g - 1.0 for v in g_vals]
    b_n = [v * inv_b - 1.0 for v in b_vals]
    rm, gm, bm = sum(r_n) / 600.0, sum(g_n) / 600.0, sum(b_n) / 600.0
    r_w = [(r_n[t] - rm) * _S9_HANN_600[t] for t in range(600)]
    g_w = [(g_n[t] - gm) * _S9_HANN_600[t] for t in range(600)]
    b_w = [(b_n[t] - bm) * _S9_HANN_600[t] for t in range(600)]

    p_r = p_g = p_tot = p_illum = 0.0
    for k in range(max(30, bpm - 2), min(210, bpm + 2) + 1):
        w_step = (-2.0 * math.pi * k) / 1800.0
        r_re = r_im = g_re = g_im = b_re = b_im = 0.0
        for t in range(600):
            ang = w_step * t
            c = math.cos(ang)
            s = math.sin(ang)
            r_re += r_w[t] * c; r_im += r_w[t] * s
            g_re += g_w[t] * c; g_im += g_w[t] * s
            b_re += b_w[t] * c; b_im += b_w[t] * s
        prk = r_re * r_re + r_im * r_im
        pgk = g_re * g_re + g_im * g_im
        pbk = b_re * b_re + b_im * b_im
        sre = r_re + g_re + b_re
        sim = r_im + g_im + b_im
        p_r += prk; p_g += pgk; p_tot += prk + pgk + pbk
        p_illum += (sre * sre + sim * sim) / 3.0
    chroma_ok = not (
        not (math.isfinite(p_tot) and math.isfinite(p_illum))
        or p_tot <= 0.0
        or p_illum > 0.95 * p_tot
        or p_g < 1.69 * p_r
        or p_g < 0.42 * p_tot
    )

    bpm_ref = float(bpm)
    if 30 < bpm < 210:
        la = math.log(max(1e-30, p_full[bpm - 1]))
        lb = math.log(max(1e-30, p_full[bpm]))
        lc = math.log(max(1e-30, p_full[bpm + 1]))
        denom = la - 2.0 * lb + lc
        if abs(denom) > 1e-12:
            delta = max(-0.5, min(0.5, 0.5 * (la - lc) / denom))
            bpm_ref = bpm + delta
    w_ref = (-2.0 * math.pi * bpm_ref) / 1800.0
    z_re: List[float] = []
    z_im: List[float] = []
    for m in range(19):
        s0 = m * 30
        blk = pooled[s0 : s0 + 60]
        bm_v = sum(blk) / 60.0
        re_s = im_s = 0.0
        for j in range(60):
            v = (blk[j] - bm_v) * _S9_HANN_60[j]
            ang = w_ref * (s0 + j)
            re_s += v * math.cos(ang)
            im_s += v * math.sin(ang)
        z_re.append(re_s)
        z_im.append(im_s)
    cross_re = energy_sum = 0.0
    for m in range(17):
        ar, ai = z_re[m], z_im[m]
        br, bi = z_re[m + 2], z_im[m + 2]
        cross_re += br * ar + bi * ai
        energy_sum += 0.5 * (ar * ar + ai * ai + br * br + bi * bi)
    phase_coh = cross_re / max(1e-18, energy_sum)
    phase_ok = math.isfinite(phase_coh) and phase_coh >= 0.55
    return chroma_ok, phase_ok


def py_estimate_builtin_pos_chrom_462a672(
    mlx_mod: Any,
    rgb: Any,
    background: Optional[Sequence[float]] = None,
) -> Dict[str, Any]:
    """Pure-stdlib exact Python oracle of 462a672:webapp/public/model_runtime.mjs builtin POS/CHROM."""
    if not _s9_is_valid_rgb(rgb):
        return {"accepted": False, "bpm": None, "reason": "non_finite_input", "snr_db": None}
    if _s9_detect_builtin_awb_step(rgb):
        return {"accepted": False, "bpm": None, "reason": "awb_step", "snr_db": None}
    waves = [_s9_pos_signal([rgb[t][r] for t in range(600)]) for r in range(3)]
    pooled = [(waves[0][t] + waves[1][t] + waves[2][t]) / 3.0 for t in range(600)]
    amp = _s9_std1d(pooled)
    mean_reg_amp = (_s9_std1d(waves[0]) + _s9_std1d(waves[1]) + _s9_std1d(waves[2])) / 3.0
    if not math.isfinite(amp) or amp < 0.0001 or amp > 0.04 or amp < 0.65 * mean_reg_amp:
        return {"accepted": False, "bpm": None, "reason": "weak_signal", "snr_db": None}
    bpm, p_full, _ = _s9_peak_of(mlx_mod, pooled, _S9_HANN_600, 0.30, 1.6)
    if bpm is None:
        return {"accepted": False, "bpm": None, "reason": "weak_signal", "snr_db": None}
    snr_db = _s9_spectral_snr_db(p_full, bpm)
    if bpm < 55 or bpm > 165:
        return {"accepted": False, "bpm": None, "reason": "outside_band", "snr_db": snr_db}
    if background is not None and len(background) == 600 and _s9_std1d(background) > 0.1:
        bg_bpm, _, _ = _s9_peak_of(mlx_mod, background, _S9_HANN_600, 0.25, 1.4)
        if bg_bpm is not None and abs(bg_bpm - bpm) <= 5:
            return {"accepted": False, "bpm": None, "reason": "lighting", "snr_db": snr_db}
    h1_bpm, _, _ = _s9_peak_of(mlx_mod, pooled[:300], _S9_HANN_300, 0.32, 1.4)
    h2_bpm, _, _ = _s9_peak_of(mlx_mod, pooled[300:], _S9_HANN_300, 0.32, 1.4)
    if h1_bpm is None or h2_bpm is None or abs(h1_bpm - bpm) > 6 or abs(h2_bpm - bpm) > 6:
        return {"accepted": False, "bpm": None, "reason": "weak_signal", "snr_db": snr_db}
    roi_matches = 0
    for r in range(3):
        rp_bpm, _, _ = _s9_peak_of(mlx_mod, waves[r], _S9_HANN_600, 0.24, 1.4)
        if rp_bpm is not None and abs(rp_bpm - bpm) <= 5:
            roi_matches += 1
    if roi_matches < 2:
        return {"accepted": False, "bpm": None, "reason": "weak_signal", "snr_db": snr_db}
    chroma_ok, phase_ok = _s9_chroma_and_phase_checks(rgb, pooled, p_full, bpm)
    if not chroma_ok:
        return {"accepted": False, "bpm": None, "reason": "lighting", "snr_db": snr_db}
    if not phase_ok:
        return {"accepted": False, "bpm": None, "reason": "unstable", "snr_db": snr_db}
    return {"accepted": True, "bpm": int(bpm), "reason": None, "snr_db": snr_db}


def py_estimate_pos_04641c2(mlx_mod: Any, rgb: Any) -> Dict[str, Any]:
    """Pure-stdlib exact mirror of 04641c2:macpulse/features.py::estimate_pos."""
    if not _s9_is_valid_rgb(rgb):
        return {"accepted": False, "bpm": None, "reason": "non_finite_input"}
    if mlx_mod.detect_awb_step_py(rgb):
        return {"accepted": False, "bpm": None, "reason": "awb_step"}

    # 5-sample reflect-padded moving average
    def _ref(idx: int) -> int:
        if idx < 0:
            return -idx
        if idx >= 600:
            return 1198 - idx
        return idx

    sm: List[List[List[float]]] = [
        [
            [sum(rgb[_ref(t + k)][r][c] for k in range(-2, 3)) / 5.0 for c in range(3)]
            for r in range(3)
        ]
        for t in range(600)
    ]
    waves = [_s9_pos_signal([sm[t][r] for t in range(600)]) for r in range(3)]
    pooled = [(waves[0][t] + waves[1][t] + waves[2][t]) / 3.0 for t in range(600)]
    amp = _s9_std1d(pooled)
    mean_reg_amp = (_s9_std1d(waves[0]) + _s9_std1d(waves[1]) + _s9_std1d(waves[2])) / 3.0
    if amp < 1e-4:
        return {"accepted": False, "bpm": None, "reason": "flat"}
    if amp > 0.04 or amp < 0.65 * mean_reg_amp:
        return {"accepted": False, "bpm": None, "reason": "weak_consensus"}
    bpm, p_full, share = _s9_peak_of(mlx_mod, pooled, _S9_HANN_600, 0.26, 1.6)
    if bpm is None:
        return {"accepted": False, "bpm": None, "reason": "weak_peak" if share < 0.26 else "competing_peak"}
    if not (55 <= bpm <= 165):
        return {"accepted": False, "bpm": None, "reason": "outside_band"}
    h1_bpm, _, _ = _s9_peak_of(mlx_mod, pooled[:300], _S9_HANN_300, 0.28, 1.4)
    h2_bpm, _, _ = _s9_peak_of(mlx_mod, pooled[300:], _S9_HANN_300, 0.28, 1.4)
    if h1_bpm is None or h2_bpm is None or abs(h1_bpm - bpm) > 6 or abs(h2_bpm - bpm) > 6:
        return {"accepted": False, "bpm": None, "reason": "unstable"}
    roi_matches = 0
    roi_amps: List[float] = []
    k_lo, k_hi = max(30, bpm - 2), min(210, bpm + 2)
    for r in range(3):
        rp_bpm, rp_pow, _ = _s9_peak_of(mlx_mod, waves[r], _S9_HANN_600, 0.22, 1.4)
        roi_amps.append(math.sqrt(max(0.0, sum(rp_pow[k_lo : k_hi + 1]))))
        if rp_bpm is not None and abs(rp_bpm - bpm) <= 5:
            roi_matches += 1
    if roi_matches < 2:
        return {"accepted": False, "bpm": None, "reason": "weak_consensus"}
    s_amps = sorted(roi_amps)
    if s_amps[2] > 3.5 * max(s_amps[1], 1e-12):
        return {"accepted": False, "bpm": None, "reason": "spatial_correlation"}
    chroma_ok, phase_ok = _s9_chroma_and_phase_checks(rgb, pooled, p_full, bpm)
    if not chroma_ok:
        return {"accepted": False, "bpm": None, "reason": "stale_chroma"}
    if not phase_ok:
        return {"accepted": False, "bpm": None, "reason": "unstable"}
    return {"accepted": True, "bpm": int(bpm), "reason": None}


def stream_s9_build_and_eval(
    mlx_mod: Any,
    macpulse_04641c2_mod: Any,
    fx_path: Path,
) -> Tuple[Dict[str, Any], int]:
    """Generate 66 canonical S9 vectors (clean, negative controls, 0-255 bounds, oracle)."""
    py_results: Dict[str, Any] = {}
    live_macpulse_checks = 0
    count = 0
    two_pi = 2.0 * math.pi
    u_bvp_raw = (-0.28, -0.84, -0.46)
    u_norm = math.sqrt(sum(x * x for x in u_bvp_raw))
    u_bvp = tuple(x / u_norm for x in u_bvp_raw)
    fitz = (
        (218.0, 178.0, 155.0),
        (195.0, 150.0, 122.0),
        (165.0, 122.0, 95.0),
        (138.0, 96.0, 70.0),
        (108.0, 74.0, 54.0),
        (82.0, 56.0, 41.0),
    )

    def _clamp255(v: float) -> float:
        return 0.0 if v < 0.0 else (255.0 if v > 255.0 else v)

    def _make_clean_face(seed: int, fitz_idx: int, bpm: float, *, amp: float = 0.0065, clamp_lo: float = 1.0, clamp_hi: float = 254.0) -> List[List[List[float]]]:
        rng = random.Random(seed)
        skin = fitz[fitz_idx]
        illum = (0.9867, 0.97, 0.97)
        phi = rng.uniform(0.0, two_pi)
        sway_hz = rng.uniform(0.16, 0.38)
        sway_phi = rng.uniform(0.0, two_pi)
        rgb: List[List[List[float]]] = []
        for t in range(600):
            sec = t / 30.0
            sway = 1.0 + 0.0025 * math.sin(two_pi * sway_hz * sec + sway_phi)
            bvp = math.sin(two_pi * (bpm / 60.0) * sec + phi) + 0.20 * math.sin(2.0 * two_pi * (bpm / 60.0) * sec + 2.0 * phi)
            fr: List[List[float]] = []
            for r in range(3):
                vals = []
                for c in range(3):
                    lvl = illum[r] * skin[c]
                    v = lvl * sway + lvl * (amp * u_bvp[c]) * bvp + rng.gauss(0.0, 0.04)
                    vals.append(max(clamp_lo, min(clamp_hi, v)))
                fr.append(vals)
            rgb.append(fr)
        return rgb

    def _emit(
        fh: Any,
        vid: str,
        group: str,
        rgb: Any,
        *,
        background: Optional[List[float]] = None,
        check_pos: bool = False,
        check_mac: bool = True,
    ) -> None:
        nonlocal count, live_macpulse_checks
        oracle = py_estimate_builtin_pos_chrom_462a672(mlx_mod, rgb, background)
        builtin_awb = _s9_detect_builtin_awb_step(rgb)
        mac_res = py_estimate_pos_04641c2(mlx_mod, rgb) if check_mac else None
        if check_mac and macpulse_04641c2_mod is not None and mac_res is not None:
            # Live cross-check against staged 04641c2:macpulse/features.py when numpy is installed
            live_row, _ = macpulse_04641c2_mod.estimate_pos(rgb)
            live_acc = live_row["bpm"] is not None
            live_reason = live_row["reasons"][0] if live_row["reasons"] else None
            if live_acc != mac_res["accepted"] or live_row["bpm"] != mac_res["bpm"] or live_reason != mac_res["reason"]:
                raise RuntimeError(
                    f"S9 pure-stdlib mirror diverged from live 04641c2:macpulse/features.py on {vid}: "
                    f"mirror={mac_res} vs live={(live_acc, live_row['bpm'], live_reason)}"
                )
            live_macpulse_checks += 1

        pos_summary = None
        if check_pos and _s9_is_valid_rgb(rgb):
            roi0 = [rgb[t][0] for t in range(600)]
            pos_summary = _s7_summarize_array(_s9_pos_signal(roi0))

        py_results[vid] = {
            "group": group,
            "oracle": oracle,
            "mac": mac_res,
            "builtin_awb": builtin_awb,
            "pos_summary": pos_summary,
        }
        fh.write(
            json.dumps(
                sanitize_json({
                    "id": vid,
                    "group": group,
                    "rgb": rgb,
                    "background": background,
                    "check_pos": check_pos,
                }),
                separators=(",", ":"),
            )
            + "\n"
        )
        count += 1

    with fx_path.open("w", encoding="utf-8") as fh:
        # Group A: 12 clean physiological pulse windows across Fitzpatrick I-VI (60..144 BPM)
        clean_specs = [
            (0, 62.0), (1, 68.0), (2, 74.0), (3, 82.0), (4, 90.0), (5, 96.0),
            (0, 104.0), (1, 112.0), (2, 120.0), (3, 128.0), (4, 136.0), (5, 144.0),
        ]
        for idx, (fidx, bpm) in enumerate(clean_specs):
            rgb = _make_clean_face(61000 + idx, fidx, bpm)
            _emit(fh, f"S9_CLEAN_{idx:02d}_fst{fidx + 1}_{int(bpm)}bpm", "clean_aligned", rgb, check_pos=(idx < 6))

        # Group B: 24 hardened negative-control windows (both Browser builtin & Mac estimate_pos must reject)
        # B01-B04: S09 pure-noise + 0.25% slow respiratory sway
        for idx in range(4):
            rng = random.Random(62000 + idx)
            skin = fitz[idx % 6]
            sway_hz = rng.uniform(0.15, 0.42)
            sway_phi = rng.uniform(0.0, two_pi)
            rgb = []
            for t in range(600):
                sway = 1.0 + 0.0025 * math.sin(two_pi * sway_hz * (t / 30.0) + sway_phi)
                fr = [[_clamp255(skin[c] * sway + rng.gauss(0.0, 0.07)) for c in range(3)] for _ in range(3)]
                rgb.append(fr)
            _emit(fh, f"S9_NEG_s09_sway_{idx:02d}", "neg_control", rgb)

        # B05-B07: Smoothed shared noise (smix30 / smix50 / smix60)
        for idx, mix in enumerate((0.30, 0.50, 0.60)):
            rng = random.Random(62100 + idx)
            raw = [[[rng.gauss(0.0, 1.0) for _ in range(3)] for _ in range(3)] for _ in range(600)]
            sm = [[[0.0] * 3 for _ in range(3)] for _ in range(600)]
            for r in range(3):
                for c in range(3):
                    for t in range(600):
                        lo = max(0, t - 4)
                        hi = min(600, t + 5)
                        sm[t][r][c] = sum(raw[k][r][c] for k in range(lo, hi)) / 3.0
            rgb = [
                [
                    [_clamp255(fitz[2][c] + 0.25 * (mix * sm[t][0][c] + (1.0 - mix) * sm[t][r][c])) for c in range(3)]
                    for r in range(3)
                ]
                for t in range(600)
            ]
            _emit(fh, f"S9_NEG_smix_{int(mix * 100)}", "neg_control", rgb)

        # B08-B10: Independent white Gaussian noise
        for idx in range(3):
            rng = random.Random(62200 + idx)
            skin = fitz[(idx * 2) % 6]
            rgb = [[[_clamp255(skin[c] + rng.gauss(0.0, 0.8)) for c in range(3)] for _ in range(3)] for _ in range(600)]
            _emit(fh, f"S9_NEG_white_{idx:02d}", "neg_control", rgb)

        # B11-B13: Colored AR(2) narrowband noise (shared & independent)
        for idx, (hz, shared) in enumerate(((1.35, 0.7), (1.75, 0.3), (1.15, 0.5))):
            rng = random.Random(62300 + idx)
            rad = 0.94
            a1 = 2.0 * rad * math.cos(two_pi * hz / 30.0)
            a2 = -(rad * rad)
            def _ar2() -> List[float]:
                y0 = y1 = 0.0
                out = []
                for i in range(800):
                    y2 = a1 * y1 + a2 * y0 + rng.gauss(0.0, 1.0)
                    y0, y1 = y1, y2
                    if i >= 200:
                        out.append(y2)
                sd = max(1e-9, _s9_std1d(out))
                m = sum(out) / 600.0
                return [(v - m) / sd for v in out]
            sh_sig = _ar2()
            ch_sigs = [[_ar2() for _ in range(3)] for _ in range(3)]
            rgb = [
                [
                    [_clamp255(fitz[2][c] + 0.6 * (shared * sh_sig[t] + (1.0 - shared) * ch_sigs[r][c][t])) for c in range(3)]
                    for r in range(3)
                ]
                for t in range(600)
            ]
            _emit(fh, f"S9_NEG_ar2_{idx:02d}", "neg_control", rgb)

        # B14-B16: Achromatic & tinted periodic illumination flicker
        for idx, (ibpm, tint) in enumerate(((78.0, (1.0, 1.0, 1.0)), (96.0, (1.05, 0.98, 0.95)), (114.0, (0.95, 1.02, 1.06)))):
            rgb = []
            for t in range(600):
                w = 0.015 * math.sin(two_pi * (ibpm / 60.0) * (t / 30.0))
                fr = [[_clamp255(fitz[2][c] * (1.0 + w * tint[c])) for c in range(3)] for _ in range(3)]
                rgb.append(fr)
            _emit(fh, f"S9_NEG_periodic_illum_{idx:02d}", "neg_control", rgb)

        # B17-B18: Red-accent & blue-accent non-hemoglobin screen flicker
        for idx, col in enumerate((((1.0, 0.12, 0.08), (0.10, 0.12, 1.0)))):
            rgb = []
            for t in range(600):
                w = 0.014 * math.sin(two_pi * (86.0 / 60.0) * (t / 30.0))
                fr = [[_clamp255(fitz[2][c] * (1.0 + w * col[c])) for c in range(3)] for _ in range(3)]
                rgb.append(fr)
            _emit(fh, f"S9_NEG_accent_flicker_{idx:02d}", "neg_control", rgb)

        # B19: Phase-jump BVP decoy (180 deg phase inversions every 2.0s destroying coherence)
        rgb_pj = []
        for t in range(600):
            blk = t // 60
            phi_jump = math.pi if (blk % 2 == 1) else 0.0
            bvp = math.sin(two_pi * (84.0 / 60.0) * (t / 30.0) + phi_jump)
            fr = [[_clamp255(fitz[2][c] * (1.0 + 0.007 * u_bvp[c] * bvp)) for c in range(3)] for _ in range(3)]
            rgb_pj.append(fr)
        _emit(fh, "S9_NEG_phase_jump", "neg_control", rgb_pj)

        # B20: ROI phase-scrambled decoy (0°, 120°, 240° across 3 ROIs -> cancels in pooled)
        rgb_sc = []
        for t in range(600):
            fr = []
            for r in range(3):
                bvp = math.sin(two_pi * (84.0 / 60.0) * (t / 30.0) + r * (two_pi / 3.0))
                fr.append([_clamp255(fitz[2][c] * (1.0 + 0.007 * u_bvp[c] * bvp)) for c in range(3)])
            rgb_sc.append(fr)
        _emit(fh, "S9_NEG_roi_scrambled", "neg_control", rgb_sc)

        # B21-B22: Out-of-band cardiac rates (36 BPM, 186 BPM)
        _emit(fh, "S9_NEG_oob_36bpm", "neg_control", _make_clean_face(62501, 2, 36.0))
        _emit(fh, "S9_NEG_oob_186bpm", "neg_control", _make_clean_face(62502, 2, 186.0))

        # B23-B24: Flat constant & sustained AWB step
        _emit(fh, "S9_NEG_flat", "neg_control", [[[165.0, 122.0, 95.0] for _ in range(3)] for _ in range(600)])
        awb_rgb = _make_clean_face(62503, 2, 78.0)
        for t in range(300, 600):
            for r in range(3):
                awb_rgb[t][r][0] = _clamp255(awb_rgb[t][r][0] * 1.18)
                awb_rgb[t][r][2] = _clamp255(awb_rgb[t][r][2] * 0.84)
        _emit(fh, "S9_NEG_awb_step", "neg_control", awb_rgb)

        # Group C: 18 0-255 RGB bounds, non-finite & bad-shape fail-closed cases (16 rejected + 2 exact 0/255 boundary)
        def _clean_base() -> List[List[List[float]]]:
            return _make_clean_face(63000, 2, 80.0)

        c_oob_specs: List[Tuple[str, Any]] = []
        x = _clean_base(); x[0][0][0] = -0.001; c_oob_specs.append(("S9_BND_neg_0001", x))
        x = _clean_base(); x[100][1][1] = -1.0; c_oob_specs.append(("S9_BND_neg_1", x))
        x = _clean_base(); x[599][2][2] = -255.0; c_oob_specs.append(("S9_BND_neg_255", x))
        x = _clean_base(); x[0][0][0] = 255.001; c_oob_specs.append(("S9_BND_over_255001", x))
        x = _clean_base(); x[200][1][0] = 256.0; c_oob_specs.append(("S9_BND_over_256", x))
        x = _clean_base(); x[450][2][1] = 1000.0; c_oob_specs.append(("S9_BND_over_1000", x))
        x = _clean_base(); x[50][0][1] = float("nan"); c_oob_specs.append(("S9_BND_nan", x))
        x = _clean_base(); x[250][1][2] = float("inf"); c_oob_specs.append(("S9_BND_inf", x))
        x = _clean_base(); x[550][2][0] = float("-inf"); c_oob_specs.append(("S9_BND_ninf", x))
        c_oob_specs.append(("S9_BND_len_599", _clean_base()[:599]))
        c_oob_specs.append(("S9_BND_len_601", _clean_base() + [[[165.0, 122.0, 95.0] for _ in range(3)]]))
        c_oob_specs.append(("S9_BND_empty", []))
        x = _clean_base(); x[10] = x[10][:2]; c_oob_specs.append(("S9_BND_2rois", x))
        x = _clean_base(); x[10][2] = x[10][2][:2]; c_oob_specs.append(("S9_BND_2ch", x))
        c_oob_specs.append(("S9_BND_none", None))
        x = _clean_base(); x[300][0][0] = -1e-9; c_oob_specs.append(("S9_BND_neg_eps", x))
        for vid, bad_rgb in c_oob_specs:
            _emit(fh, vid, "bounds_guard", bad_rgb)

        # Exact inclusive [0.0, 255.0] valid boundary windows (must NOT fail non_finite_input!)
        b_lo = [[[0.0, 0.0, 0.0] for _ in range(3)] for _ in range(600)]
        _emit(fh, "S9_BND_valid_0", "bounds_inclusive", b_lo)
        b_hi = [[[255.0, 255.0, 255.0] for _ in range(3)] for _ in range(600)]
        _emit(fh, "S9_BND_valid_255", "bounds_inclusive", b_hi)

        # Group D: 12 exact Browser builtin POS/CHROM oracle parity windows
        # D01-D04: Background lighting veto (matched vs unmatched BPM)
        for idx, (hr_bpm, bg_bpm) in enumerate(((76.0, 76.0), (92.0, 94.0), (80.0, 124.0), (108.0, 62.0))):
            rgb_d = _make_clean_face(64000 + idx, idx % 6, hr_bpm)
            bg_tr = [120.0 + 4.0 * math.sin(two_pi * (bg_bpm / 60.0) * (t / 30.0)) for t in range(600)]
            _emit(fh, f"S9_ORC_bg_{idx:02d}", "builtin_oracle", rgb_d, background=bg_tr, check_mac=False)

        # D05-D08: detectBuiltinAwbStep triggers (fast ln(R/B), sustained 1s ln(G), sustained 1s ln(R/G), clean pass)
        d_rb = _make_clean_face(64100, 1, 84.0)
        for t in range(200, 600):
            for r in range(3):
                d_rb[t][r][0] = _clamp255(d_rb[t][r][0] * 1.06)
                d_rb[t][r][2] = _clamp255(d_rb[t][r][2] * 0.94)
        _emit(fh, "S9_ORC_awb_rb", "builtin_oracle", d_rb, check_mac=False)

        d_gl = _make_clean_face(64101, 2, 84.0)
        for t in range(260, 600):
            for r in range(3):
                for c in range(3):
                    d_gl[t][r][c] = _clamp255(d_gl[t][r][c] * 1.08)
        _emit(fh, "S9_ORC_awb_luma1s", "builtin_oracle", d_gl, check_mac=False)

        d_rg = _make_clean_face(64102, 3, 84.0)
        for t in range(260, 600):
            for r in range(3):
                d_rg[t][r][0] = _clamp255(d_rg[t][r][0] * 1.06)
        _emit(fh, "S9_ORC_awb_tint1s", "builtin_oracle", d_rg, check_mac=False)

        _emit(fh, "S9_ORC_clean_90bpm", "builtin_oracle", _make_clean_face(64103, 0, 90.0), check_pos=True, check_mac=False)

        # D09-D12: Multi-ROI disagreement, half-window shift, extreme amplitude (>0.04), high-HR clean 152 BPM
        d_1roi = _make_clean_face(64200, 2, 84.0)
        for t in range(600):
            d_1roi[t][1] = [165.0, 122.0, 95.0]
            d_1roi[t][2] = [165.0, 122.0, 95.0]
        _emit(fh, "S9_ORC_single_roi_only", "builtin_oracle", d_1roi, check_mac=False)

        d_half = _make_clean_face(64201, 2, 72.0)
        d_half2 = _make_clean_face(64202, 2, 112.0)
        d_shift = d_half[:300] + d_half2[300:]
        _emit(fh, "S9_ORC_half_shift", "builtin_oracle", d_shift, check_mac=False)

        d_hiamp = _make_clean_face(64203, 2, 84.0, amp=0.08)
        _emit(fh, "S9_ORC_amp_over_004", "builtin_oracle", d_hiamp, check_mac=False)

        _emit(fh, "S9_ORC_clean_152bpm", "builtin_oracle", _make_clean_face(64204, 4, 152.0), check_pos=True, check_mac=False)

    assert count == 66, f"Expected 66 S9 vectors, got {count}"
    return py_results, live_macpulse_checks


# ---------------------------------------------------------------------------
# Recursive Parity Comparator (strict discrete + float tolerance + NaN parity)
# ---------------------------------------------------------------------------

class ParityAccumulator:
    def __init__(self, subsystem: str, tolerance: float = TOLERANCE) -> None:
        self.subsystem = subsystem
        self.tolerance = tolerance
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

    def check_scalar(self, label: str, py_val: Any, js_val: Any, tol: Optional[float] = None) -> None:
        eff_tol = self.tolerance if tol is None else tol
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
        if diff > eff_tol:
            self.mismatches.append(f"{label}: scalar diff={diff:.3e} > {eff_tol:.1e} (py={pf!r}, js={jf!r})")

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
            "tolerance": self.tolerance,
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
                and self.max_abs_diff <= self.tolerance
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


def compare_s6(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S6", tolerance=TOLERANCE)
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        p, j = py_res[vid], js_res[vid]
        acc.check_discrete(f"{vid}.kind", p["kind"], j["kind"])
        if p["kind"] == "invalid_input":
            acc.check_discrete(f"{vid}.threw", True, bool(p["threw"]) and bool(j["threw"]))
            continue
        acc.check_discrete(f"{vid}.accepted", p["accepted"], j["accepted"])
        acc.check_discrete(f"{vid}.reason", p["reason"], j["reason"])
        acc.check_discrete(f"{vid}.failReasons", p["failReasons"], j["failReasons"])
        acc.compare_tree(f"{vid}.axes", p["axes"], j["axes"])
        acc.check_scalar(f"{vid}.score", p["score"], j["score"])
        if p["bpm"] is None or j["bpm"] is None:
            acc.check_discrete(f"{vid}.bpm", p["bpm"], j["bpm"])
        else:
            acc.check_scalar(f"{vid}.bpm", p["bpm"], j["bpm"])
        if p["kind"] == "valid":
            pe, je = p["evidence"], j["evidence"]
            acc.check_discrete(f"{vid}.ev.d7_bg_present", bool(pe["d7_bg_present"]), bool(je["d7_bg_present"]))
            for k in S6_SCALAR_FIELDS:
                if k == "d7_angle_deg":
                    # Undirected chrominance line angle modulo 180 deg
                    pf, jf = float(pe[k]), float(je[k])
                    diff = abs(pf - jf)
                    wrapped_jf = pf + (diff if diff <= 90.0 else -(180.0 - diff)) if (math.isfinite(pf) and math.isfinite(jf)) else jf
                    acc.check_scalar(f"{vid}.ev.{k}", pf, wrapped_jf)
                else:
                    acc.check_scalar(f"{vid}.ev.{k}", pe[k], je[k])
    return acc.to_summary()


def compare_s7(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S7", tolerance=TOLERANCE)
    policies = (
        "legacy_3roi_pos",
        "always_forehead_only",
        "jaw_veto_only",
        "unguarded_forehead_fallback",
        "p0_p1_guarded",
    )
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        p, j = py_res[vid], js_res[vid]
        acc.check_discrete(f"{vid}.valid", p["valid"], j["valid"])
        acc.check_discrete(f"{vid}.p01_direct_matches", True, bool(j["p01_direct_matches"]))
        for pol in policies:
            acc.evaluations += 1
            pr, jr = p["results"][pol], j["results"][pol]
            for dk in ("accepted", "bpm", "mode", "webappMode", "reasons"):
                acc.check_discrete(f"{vid}.{pol}.{dk}", pr[dk], jr[dk])
            p_diag, j_diag = pr["diagnostics"], jr["diagnostics"]
            acc.check_discrete(f"{vid}.{pol}.diag.keys", sorted(p_diag.keys()), sorted(j_diag.keys()))
            for k in sorted(p_diag.keys()):
                if k in j_diag:
                    acc.check_scalar(f"{vid}.{pol}.diag.{k}", p_diag[k], j_diag[k])
        if p["valid"] and j["valid"]:
            for sec in ("legacy_3roi", "full_4roi", "upper_2roi", "kin"):
                ps, js = p["scalars"][sec], j["scalars"][sec]
                for k in sorted(ps.keys()):
                    pv, jv = ps[k], js[k]
                    if isinstance(pv, bool):
                        acc.check_discrete(f"{vid}.{sec}.{k}", pv, jv)
                    else:
                        acc.check_scalar(f"{vid}.{sec}.{k}", pv, jv)
        if p["pos_summary"] is not None:
            acc.compare_tree(f"{vid}.pos_summary", p["pos_summary"], j["pos_summary"])
    return acc.to_summary()


def compare_s8(
    py_res: Mapping[str, Any],
    js_res: Mapping[str, Any],
    mlx_meta: Mapping[str, Any],
) -> Dict[str, Any]:
    acc = ParityAccumulator("S8", tolerance=NEURAL_TOLERANCE)
    mlx_max_vs_js = 0.0
    if mlx_meta["mlx_checked"]:
        acc.check_discrete("S8.mlx_vs_py_decisions", 0, int(mlx_meta["mlx_decision_mismatches"]))
        acc.check_scalar("S8.mlx_vs_py_max_diff", 0.0, float(mlx_meta["mlx_max_abs_diff_vs_py"]), tol=NEURAL_TOLERANCE)
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        p, j = py_res[vid], js_res[vid]
        acc.check_discrete(f"{vid}.kind", p["kind"], j["kind"])
        if p["kind"] == "corrupt_bundle":
            acc.check_discrete(f"{vid}.rejected", True, bool(p["rejected"]) and bool(j["rejected"]))
            continue
        acc.check_discrete(f"{vid}.accepted", p["accepted"], j["accepted"])
        acc.check_discrete(f"{vid}.bpm", p["bpm"], j["bpm"])
        if p["kind"] == "valid":
            acc.check_discrete(f"{vid}.reason", p["reason"], j["reason"])
            acc.check_scalar(f"{vid}.snr_db", p["snr_db"], j["snr_db"], tol=NEURAL_TOLERANCE)
            pw, jw = p["wave"], j["wave"]
            if pw is None or jw is None:
                acc.check_discrete(f"{vid}.wave_present", pw is not None, jw is not None)
            else:
                acc.check_discrete(f"{vid}.wave.len", len(pw), len(jw))
                max_w_diff = 0.0
                for a, b in zip(pw, jw):
                    d = abs(float(a) - float(b))
                    if d > max_w_diff:
                        max_w_diff = d
                acc.check_scalar(f"{vid}.wave_max_abs_diff", 0.0, max_w_diff, tol=NEURAL_TOLERANCE)
                if p["mlx_wave"] is not None:
                    max_mj = 0.0
                    for a, b in zip(p["mlx_wave"], jw):
                        d = abs(float(a) - float(b))
                        if d > max_mj:
                            max_mj = d
                    if max_mj > mlx_max_vs_js:
                        mlx_max_vs_js = max_mj
                    acc.check_scalar(f"{vid}.mlx_vs_js_wave_max_diff", 0.0, max_mj, tol=NEURAL_TOLERANCE)
        else:
            # Adversarial inputs must fail closed (accepted=False, bpm=None) on both runtimes
            acc.check_discrete(f"{vid}.fail_closed", False, bool(p["accepted"]) or bool(j["accepted"]))
            if p["reason"] == "non_finite_input":
                acc.check_discrete(f"{vid}.reason", "non_finite_input", j["reason"])
    summary = acc.to_summary()
    summary["mlx_available"] = bool(mlx_meta["mlx_available"])
    summary["mlx_checked"] = bool(mlx_meta["mlx_checked"])
    summary["mlx_backend"] = str(mlx_meta["mlx_backend"])
    summary["mlx_max_abs_diff_vs_py"] = float(mlx_meta["mlx_max_abs_diff_vs_py"])
    summary["mlx_max_abs_diff_vs_js"] = mlx_max_vs_js
    summary["bundle_sha256"] = str(mlx_meta["bundle_sha256"])
    return summary


def compare_s9(py_res: Mapping[str, Any], js_res: Mapping[str, Any]) -> Dict[str, Any]:
    acc = ParityAccumulator("S9", tolerance=TOLERANCE)
    for vid in sorted(py_res.keys()):
        acc.vectors += 1
        acc.evaluations += 1
        p, j = py_res[vid], js_res[vid]
        group = p["group"]
        orc = p["oracle"]
        mac = p["mac"]

        # Exact parity between 462a672 JS builtin POS/CHROM and its pure-stdlib Python oracle
        acc.check_discrete(f"{vid}.oracle.accepted", orc["accepted"], j["accepted"])
        acc.check_discrete(f"{vid}.oracle.bpm", orc["bpm"], j["bpm"])
        acc.check_discrete(f"{vid}.oracle.reason", orc["reason"], j["reason"])
        acc.check_discrete(f"{vid}.builtin_awb", p["builtin_awb"], j["builtin_awb"])
        acc.check_scalar(f"{vid}.oracle.snr_db", orc["snr_db"], j["snr_db"])

        # Cross-runtime alignment with 04641c2:macpulse/features.py::estimate_pos
        if mac is not None:
            if group == "clean_aligned":
                acc.check_discrete(f"{vid}.mac_vs_js.accepted", True, bool(mac["accepted"]) and bool(j["accepted"]))
                acc.check_discrete(f"{vid}.mac_vs_js.bpm", mac["bpm"], j["bpm"])
            elif group == "neg_control":
                acc.check_discrete(f"{vid}.mac_vs_js.rejected", False, bool(mac["accepted"]) or bool(j["accepted"]))
                acc.check_discrete(f"{vid}.mac_vs_js.bpm_none", None, mac["bpm"] if mac["bpm"] is not None else j["bpm"])
            elif group == "bounds_guard":
                acc.check_discrete(f"{vid}.bounds.rejected", False, bool(mac["accepted"]) or bool(j["accepted"]))
                acc.check_discrete(f"{vid}.bounds.mac_reason", "non_finite_input", mac["reason"])
                acc.check_discrete(f"{vid}.bounds.js_reason", "non_finite_input", j["reason"])
            elif group == "bounds_inclusive":
                # Exact 0.0 / 255.0 must NOT be rejected by the 0-255 bounds guard (flat/weak instead)
                acc.check_discrete(f"{vid}.bounds_inc.mac_not_oob", True, mac["reason"] != "non_finite_input")
                acc.check_discrete(f"{vid}.bounds_inc.js_not_oob", True, j["reason"] != "non_finite_input")

        if p["pos_summary"] is not None:
            acc.compare_tree(f"{vid}.pos_summary", p["pos_summary"], j["pos_summary"])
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
        macpulse_04641c2_const_checks = verify_macpulse_04641c2_constants(mods["macpulse_04641c2_src"])

        fx_dir = staging_dir / "fixtures"
        fx_dir.mkdir(parents=True, exist_ok=True)

        s1_fx = fx_dir / "s1.json"
        s2_fx = fx_dir / "s2.jsonl"
        s3_fx = fx_dir / "s3.json"
        s3_bin = fx_dir / "s3_payload.f64"
        s4_fx = fx_dir / "s4.json"
        s4_bin = fx_dir / "s4_payload.f64"
        s5_fx = fx_dir / "s5.json"
        s6_fx = fx_dir / "s6.ndjson"
        s7_fx = fx_dir / "s7.ndjson"
        s8_fx = fx_dir / "s8.ndjson"
        s8_manifest = fx_dir / "s8_manifest.json"
        s8_bin = fx_dir / "s8_weights.bin"
        s9_fx = fx_dir / "s9.ndjson"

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

        py_s6 = stream_s6_build_and_eval(mods["s6"], s6_fx)
        gc.collect()

        py_s7 = stream_s7_build_and_eval(mods["s7"], s7_fx)
        gc.collect()

        py_s8, s8_mlx_meta = stream_s8_build_and_eval(mods["s8_mlx"], s8_fx, s8_manifest, s8_bin)
        gc.collect()

        py_s9, s9_live_macpulse_checks = stream_s9_build_and_eval(mods["s8_mlx"], mods["macpulse_04641c2_mod"], s9_fx)
        gc.collect()

        py_results = {
            "S1": py_s1,
            "S2": py_s2,
            "S3": py_s3,
            "S4": py_s4,
            "S5": py_s5,
            "S6": py_s6,
            "S7": py_s7,
            "S8": py_s8,
            "S9": py_s9,
        }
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
                "S6": {"fixturePath": str(s6_fx)},
                "S7": {"fixturePath": str(s7_fx)},
                "S8": {
                    "fixturePath": str(s8_fx),
                    "bundleManifestPath": str(s8_manifest),
                    "bundleBinPath": str(s8_bin),
                },
                "S9": {"fixturePath": str(s9_fx)},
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
                "--max-old-space-size=80",
                str(NODE_RUNNER),
                str(staging_dir),
                str(manifest_path),
                str(js_out_path),
            ],
            cwd=str(REPO_ROOT),
            env=_single_thread_env(),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"node_runner.mjs exited with code {proc.returncode}:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        if proc.stderr.strip():
            print("[node_runner stderr]", proc.stderr.strip(), file=sys.stderr)
        js_wall_s = time.perf_counter() - t_js0
        js_results = revive_json(json.loads(js_out_path.read_text(encoding="utf-8")))

        # 3. Compare Python vs Node ESM across all 9 subsystems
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
            "S6_d7_noise_guard": {
                "title": "D7 Multi-Axis Noise Guard",
                "pinned_commits": ["3c4e57e", "0692294"],
                **compare_s6(py_results["S6"], js_results["S6"]),
            },
            "S7_jaw_veto": {
                "title": "Microphone-Free Jaw-Kinematics Spectral Veto & Forehead Fallback",
                "pinned_commits": ["1b43878", "ab886c0"],
                **compare_s7(py_results["S7"], js_results["S7"]),
            },
            "S8_mlx_temporal_conv1d": {
                "title": "Apple Silicon MLX Float32 NAX-TF32-Safe temporal_conv1d",
                "pinned_commits": ["028db10", "462a672"],
                **compare_s8(py_results["S8"], js_results["S8"], s8_mlx_meta),
            },
            "S9_main_builtin_pos_chrom_guard": {
                "title": "Hardened origin/main Builtin POS/CHROM + 0-255 RGB Guard",
                "pinned_commits": ["462a672", "ff7b5dc", "04641c2"],
                "macpulse_04641c2_constant_checks": macpulse_04641c2_const_checks,
                "live_macpulse_checks": s9_live_macpulse_checks,
                **compare_s9(py_results["S9"], js_results["S9"]),
            },
        }

        total_vectors = sum(s["vectors"] for s in subsystems.values())
        total_evals = sum(s["evaluations"] for s in subsystems.values())
        total_decisions = sum(s["decision_checks"] for s in subsystems.values())
        total_decision_matches = sum(s["decision_matches"] for s in subsystems.values())
        total_scalars = sum(s["scalar_checks"] for s in subsystems.values())
        total_nan_drift = sum(s["nan_drift_count"] for s in subsystems.values())
        total_mismatches = sum(s["mismatch_count"] for s in subsystems.values())

        exact_keys = [k for k in subsystems.keys() if k != "S8_mlx_temporal_conv1d"]
        exact_max_diff = max(subsystems[k]["max_abs_diff"] for k in exact_keys)
        exact_worst_field = None
        for s_key in exact_keys:
            s_val = subsystems[s_key]
            if s_val["max_abs_diff"] == exact_max_diff and s_val["worst_field"] is not None:
                exact_worst_field = f"{s_key}:{s_val['worst_field']}"
                break

        neural_sub = subsystems["S8_mlx_temporal_conv1d"]
        neural_max_diff = float(neural_sub["max_abs_diff"])
        neural_worst_field = (
            f"S8_mlx_temporal_conv1d:{neural_sub['worst_field']}"
            if neural_sub["worst_field"] is not None
            else None
        )

        global_max_diff = max(s["max_abs_diff"] for s in subsystems.values())
        global_worst_field = None
        for s_key, s_val in subsystems.items():
            if s_val["max_abs_diff"] == global_max_diff and s_val["worst_field"] is not None:
                global_worst_field = f"{s_key}:{s_val['worst_field']}"
                break

        c1_pass = total_decision_matches == total_decisions and total_mismatches == 0
        c2_exact_pass = exact_max_diff <= TOLERANCE and total_nan_drift == 0
        c2_neural_pass = neural_max_diff <= NEURAL_TOLERANCE and neural_sub["nan_drift_count"] == 0

        # Deterministic scorecard (zero wall-clock timestamps or runtime variance -> C3 byte-identical)
        scorecard: Dict[str, Any] = {
            "schema_version": 2,
            "base_commit": "462a672",
            "tolerance": TOLERANCE,
            "neural_tolerance": NEURAL_TOLERANCE,
            "totals": {
                "subsystems": len(subsystems),
                "vectors": total_vectors,
                "evaluations": total_evals,
                "decision_checks": total_decisions,
                "decision_matches": total_decision_matches,
                "decision_agreement_pct": round(100.0 * total_decision_matches / total_decisions, 6) if total_decisions else 100.0,
                "scalar_checks": total_scalars,
                "exact_max_abs_diff": exact_max_diff,
                "exact_worst_field": exact_worst_field,
                "neural_max_abs_diff": neural_max_diff,
                "neural_worst_field": neural_worst_field,
                "max_abs_diff": global_max_diff,
                "worst_field": global_worst_field,
                "nan_drift_count": total_nan_drift,
                "mismatch_count": total_mismatches,
            },
            "criteria": {
                "C1_decision_agreement_100pct": c1_pass,
                "C2_max_abs_diff_le_1e6": c2_exact_pass,
                "C2_neural_max_abs_diff_le_1e5": c2_neural_pass,
                "all_deterministic_gates_passed": (
                    c1_pass
                    and c2_exact_pass
                    and c2_neural_pass
                    and total_vectors >= MIN_VECTORS
                    and all(s["passed"] for s in subsystems.values())
                ),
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
            "c4_wall_under_30s": total_wall_s < MAX_WALL_S,
            "c4_rss_under_200mb": max_rss_mb < MAX_RSS_MB,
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
    s8 = scorecard["subsystems"]["S8_mlx_temporal_conv1d"]
    lines = [
        "# MirrXor Cross-Device Reproducibility & Parity Scorecard (v2 · 9 Contracts)",
        "",
        f"- **Base commit:** `{scorecard['base_commit']}` (`origin/main`)",
        f"- **Deterministic `scorecard.json` SHA-256:** `{scorecard_sha256}`",
        f"- **Canonical fixture vectors:** `{tot['vectors']}` (`{tot['evaluations']}` total policy/vector evaluations across `{tot['subsystems']}` contracts; preregistered floor `>= {MIN_VECTORS}`)",
        f"- **Decision agreement (C1):** `{tot['decision_matches']}/{tot['decision_checks']}` (`{tot['decision_agreement_pct']:.4f}%`) — **{'PASS' if crit['C1_decision_agreement_100pct'] else 'FAIL'}**",
        f"- **Exact-contract scalar diff (C2 · S1–S7, S9):** `{tot['exact_max_abs_diff']:.3e}` (limit `<= 1.000e-06`, worst: `{tot['exact_worst_field'] or 'none'}`, NaN drift: `{tot['nan_drift_count']}`) — **{'PASS' if crit['C2_max_abs_diff_le_1e6'] else 'FAIL'}**",
        f"- **Neural float32 scalar diff (C2 · S8 `temporal_conv1d`):** `{tot['neural_max_abs_diff']:.3e}` (limit `<= 1.000e-05`, backend: `{s8['mlx_backend']}`, MLX checked: `{s8['mlx_checked']}`, worst: `{tot['neural_worst_field'] or 'none'}`) — **{'PASS' if crit['C2_neural_max_abs_diff_le_1e5'] else 'FAIL'}**",
        f"- **Single-threaded resource budget (C4):** total wall `{telemetry['total_wall_s']:.3f} s` (Python `{telemetry['python_wall_s']:.3f} s`, Node ESM `{telemetry['node_wall_s']:.3f} s`, limit `< 30.0 s`), peak RSS `{telemetry['max_peak_rss_mb']:.2f} MB` (Python `{telemetry['python_peak_rss_mb']:.2f} MB`, Node `{telemetry['node_peak_rss_mb']:.2f} MB`, limit `< 200.0 MB`) — **{'PASS' if (telemetry['c4_wall_under_30s'] and telemetry['c4_rss_under_200mb']) else 'FAIL'}**",
        "",
        "## Per-Subsystem Parity Matrix (9 Contracts)",
        "",
        "| Subsystem | Pinned Commit(s) | Vectors | Evals | Decision Checks | Agreement | Scalar Checks | Max Abs Diff | Limit | NaN Drift | Status |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for key, sub in scorecard["subsystems"].items():
        commits = ", ".join(f"`{c}`" for c in sub["pinned_commits"])
        status = "PASS" if sub["passed"] else "FAIL"
        lines.append(
            f"| **{key}** ({sub['title']}) | {commits} | {sub['vectors']} | {sub['evaluations']} | "
            f"{sub['decision_matches']}/{sub['decision_checks']} | {sub['decision_agreement_pct']:.2f}% | "
            f"{sub['scalar_checks']} | `{sub['max_abs_diff']:.3e}` | `<= {sub['tolerance']:.0e}` | {sub['nan_drift_count']} | **{status}** |"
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
    parser = argparse.ArgumentParser(description="MirrXor Cross-Device Python vs Browser JS Parity Verifier (v2 · 9 Contracts)")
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
        f"[cross_device_parity] contracts={tot['subsystems']} vectors={tot['vectors']} evals={tot['evaluations']} "
        f"decisions={tot['decision_matches']}/{tot['decision_checks']} ({tot['decision_agreement_pct']:.4f}%) "
        f"scalars={tot['scalar_checks']} exact_max_diff={tot['exact_max_abs_diff']:.3e} "
        f"neural_max_diff={tot['neural_max_abs_diff']:.3e} "
        f"mismatches={tot['mismatch_count']} sha256={digest[:16]} "
        f"wall={telemetry['total_wall_s']:.3f}s rss={telemetry['max_peak_rss_mb']:.2f}MB"
        f"(py={telemetry['python_peak_rss_mb']:.2f}MB,node={telemetry['node_peak_rss_mb']:.2f}MB)"
    )
    if not scorecard["criteria"]["all_deterministic_gates_passed"]:
        for key, sub in scorecard["subsystems"].items():
            if not sub["passed"]:
                print(f"  FAIL {key}: {sub['sample_mismatches']}", file=sys.stderr)
        return 1
    if not (telemetry["c4_wall_under_30s"] and telemetry["c4_rss_under_200mb"]):
        print(f"  FAIL C4 resource budget: {telemetry}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
