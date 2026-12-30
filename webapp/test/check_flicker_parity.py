#!/usr/bin/env python3
"""Cross-language Python (923f375) vs JS (webapp/public/flicker_veto.mjs) parity verifier.

Loads 923f375:experiments/flicker_veto/{dsp.py,simulator.py,veto.py} directly from git
in memory (zero temp files left behind), generates 36 deterministic scenario windows
(all 18 preregistered rolling-shutter/KSF/VFR/clean scenarios x 2 seeds), runs both
Python UNIFIED_FLOOR_CONFIG and Node.js flicker_veto.mjs, and enforces <= 1e-6 float
parity plus exact classification parity (0% FAR flicker/contam, 0% FVR clean).
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
import types
from pathlib import Path

REF_COMMIT = "923f375"
SEEDS = (1000, 5000)
TOL = 1e-6

REPO_ROOT = Path(__file__).resolve().parents[2]
JS_MODULE = REPO_ROOT / "webapp" / "public" / "flicker_veto.mjs"

NODE_HARNESS = r"""
import readline from "node:readline";
import { pathToFileURL } from "node:url";

const modUrl = pathToFileURL(process.argv[1]).href;
const { evaluateWindowVeto, UNIFIED_FLOOR_CONFIG } = await import(modUrl);

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
for await (const line of rl) {
  if (!line.trim()) continue;
  const win = JSON.parse(line);
  const res = evaluateWindowVeto(win, UNIFIED_FLOOR_CONFIG);
  const rm = res.metadata.rawMetrics;
  process.stdout.write(JSON.stringify({
    bpm: res.bpm,
    pos_bpm: res.posBpm,
    reasons: res.reasons,
    quality: res.rawQuality,
    bg_valid_patches: res.metadata.bgValidPatches,
    bg_unavailable: res.metadata.bgUnavailable,
    vfr_danger: res.metadata.vfrDanger,
    measured_fps: rm.measuredFps,
    iqr_ratio: rm.iqrRatio,
    ntsc_beat_snr: rm.ntscBeatSnr,
    v1_max_snr: rm.v1MaxSnr,
    v1_max_e: rm.v1MaxE,
    bg_msc_at_bpm: rm.bgMscAtBpm,
    rs_band_snr_at_bpm: rm.rsBandSnrAtBpm,
    rs_band_inband_rms: rm.rsBandInbandRms,
  }) + "\n");
}
"""


def _load_ref_modules():
    pkg = types.ModuleType("ref_flicker_veto")
    pkg.__path__ = []
    sys.modules["ref_flicker_veto"] = pkg
    loaded = {}
    for name in ("dsp", "simulator", "veto"):
        src = subprocess.check_output(
            ["git", "show", f"{REF_COMMIT}:experiments/flicker_veto/{name}.py"],
            cwd=str(REPO_ROOT),
            text=True,
        )
        mod = types.ModuleType(f"ref_flicker_veto.{name}")
        mod.__package__ = "ref_flicker_veto"
        sys.modules[mod.__name__] = mod
        exec(compile(src, f"{REF_COMMIT}:experiments/flicker_veto/{name}.py", "exec"), mod.__dict__)
        setattr(pkg, name, mod)
        loaded[name] = mod
    return loaded["dsp"], loaded["simulator"], loaded["veto"]


def _py_unrounded_metrics(ctx, py_res, veto_mod, config):
    vfr_danger = ctx.vfr_danger_raw if config.enable_v4_tightening else False
    dts = [
        ctx.times[i + 1] - ctx.times[i]
        for i in range(len(ctx.times) - 1)
        if ctx.times[i + 1] > ctx.times[i]
    ]
    med_dt = veto_mod.median(dts)
    measured_fps = 1.0 / med_dt if med_dt > 0.0 else 0.0
    iqr_ratio = (veto_mod.percentile(dts, 75.0) - veto_mod.percentile(dts, 25.0)) / med_dt if med_dt > 0.0 else 0.0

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


def main() -> int:
    dsp, simulator, veto = _load_ref_modules()
    basis = dsp.SpectralBasis(n_rows=simulator.N_RS_ROWS)
    scenarios = simulator.build_preregistered_scenarios()
    config = veto.UNIFIED_FLOOR_CONFIG

    proc = subprocess.Popen(
        ["node", "--single-threaded", "--input-type=module", "-e", NODE_HARNESS, str(JS_MODULE)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=str(REPO_ROOT),
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None

    max_abs_err = 0.0
    max_err_field = ""
    total = 0
    flicker_n = 0
    flicker_fa = 0
    contam_n = 0
    contam_fa = 0
    clean_n = 0
    clean_fv = 0

    try:
        for sc in scenarios:
            for s_idx, base_seed in enumerate(SEEDS):
                seed = base_seed + total
                win = simulator.simulate_window(sc, seed)
                _, _, _, ctx = veto.prepare_window_evaluations(win, basis)
                ctx.times = win.times  # attach for raw fps/iqr check
                py_res = veto.apply_veto_config(ctx, config)
                py_m = _py_unrounded_metrics(ctx, py_res, veto, config)

                payload = {
                    "times": win.times,
                    "faceRgb": win.face_rgb,
                    "bgAlignedRgb": win.bg_aligned_rgb,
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
                    "rsRowLuma": win.rs_row_luma,
                }
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
                line = proc.stdout.readline()
                if not line:
                    err = proc.stderr.read()
                    raise RuntimeError(f"Node worker exited early: {err}")
                js_m = json.loads(line)

                for k in ("bpm", "pos_bpm", "reasons", "bg_valid_patches", "bg_unavailable", "vfr_danger"):
                    if py_m[k] != js_m[k]:
                        raise AssertionError(
                            f"Discrete mismatch on {sc.scenario_id} seed={seed} field={k}: py={py_m[k]!r} vs js={js_m[k]!r}"
                        )

                float_fields = (
                    ("quality", 1e-6),  # py_res.quality is rounded to 6 decimals
                    ("measured_fps", TOL),
                    ("iqr_ratio", TOL),
                    ("v1_max_snr", TOL),
                    ("v1_max_e", TOL),
                    ("bg_msc_at_bpm", TOL),
                    ("rs_band_snr_at_bpm", TOL),
                    ("rs_band_inband_rms", TOL),
                )
                for field, tol in float_fields:
                    diff = abs(float(py_m[field]) - float(js_m[field]))
                    if field != "quality" and diff > max_abs_err:
                        max_abs_err = diff
                        max_err_field = f"{sc.scenario_id}:{seed}:{field}"
                    if not math.isfinite(diff) or diff > tol:
                        raise AssertionError(
                            f"Float mismatch on {sc.scenario_id} seed={seed} field={field}: "
                            f"py={py_m[field]} vs js={js_m[field]} (diff={diff})"
                        )
                # ntsc_beat_snr in py_m is rounded to 3 decimals in veto.py
                ntsc_diff = abs(float(py_m["ntsc_beat_snr"]) - round(float(js_m["ntsc_beat_snr"]), 3))
                if ntsc_diff > 1e-3 + 1e-9:
                    raise AssertionError(
                        f"NTSC beat SNR mismatch on {sc.scenario_id}: py={py_m['ntsc_beat_snr']} vs js={js_m['ntsc_beat_snr']}"
                    )

                if sc.group == "flicker_only":
                    flicker_n += 1
                    if js_m["bpm"] is not None:
                        flicker_fa += 1
                elif sc.group == "contaminated":
                    contam_n += 1
                    if js_m["bpm"] is not None:
                        contam_fa += 1
                elif sc.group == "clean_pulse":
                    clean_n += 1
                    if js_m["bpm"] is None:
                        clean_fv += 1
                total += 1
    finally:
        proc.stdin.close()
        stderr_out = proc.stderr.read()
        rc = proc.wait()
        if rc != 0:
            sys.stderr.write(stderr_out)
            return rc

    assert flicker_fa == 0, f"Flicker FAR non-zero: {flicker_fa}/{flicker_n}"
    assert contam_fa == 0, f"Contaminated FAR non-zero: {contam_fa}/{contam_n}"
    assert clean_fv == 0, f"Clean FVR non-zero: {clean_fv}/{clean_n}"

    print(
        json.dumps(
            {
                "status": "PASS",
                "vectors": total,
                "scenarios": len(scenarios),
                "max_abs_float_err": max_abs_err,
                "max_err_field": max_err_field,
                "flicker_far": f"{flicker_fa}/{flicker_n}",
                "contam_far": f"{contam_fa}/{contam_n}",
                "clean_fvr": f"{clean_fv}/{clean_n}",
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
