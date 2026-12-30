"""Cross-language parity & latency verifier: Python 3c4e57e vs pure-JS d7_guard.mjs.

Streams >= 240 deterministic test vectors as NDJSON so Python export, single-threaded
Node execution, and cross-language diff run sequentially with minimal RAM (< 80 MiB RSS).

Covers ALL 12 locked spoofs (S1..S12) + S0/S13, all 9 HARD negatives + F4 knob shifts,
weak ambient light, stressed real pulses (P0..P11 incl. P1 57°, P2a/b/c real-face cones,
P8/P9 ramps, P10 1-ROI occlusion), single- & multi-patch background-patch spoofs and
live-face HR recoveries, 140 BPM @ 60 fps, 70 BPM 2nd-harmonic, non-integer resampling
(25 Hz, 45 Hz), flat/clipped traces, and invalid NaN/Inf/shape inputs.

Usage (sequential low-RSS workflow):
  python3 experiments/shared_noise_guard/verify_d7_js_parity.py --mode export --tmp-dir "$TMPDIR"
  node "$TMPDIR/d7_parity_runner.mjs" "$TMPDIR/vectors.ndjson" "$TMPDIR/js_results.ndjson" "$TMPDIR/js_timing.json"
  python3 experiments/shared_noise_guard/verify_d7_js_parity.py --mode diff --tmp-dir "$TMPDIR" --summary-out "$TMPDIR/summary.json"

Or all-in-one (also streaming NDJSON):
  python3 experiments/shared_noise_guard/verify_d7_js_parity.py --tmp-dir "$TMPDIR"
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, Iterator, List, Sequence, Tuple

HERE = Path(__file__).resolve().parent
if __package__ in (None, ""):
    sys.path.insert(0, str(HERE.parents[1]))

from experiments.shared_noise_guard import discriminators as dis  # noqa: E402
from experiments.shared_noise_guard import test_d6_audit as aud  # noqa: E402
from experiments.shared_noise_guard import test_d7_prospective as prosp  # noqa: E402

SCALAR_FIELDS: Tuple[str, ...] = (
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

NODE_RUNNER_SCRIPT = r"""
import fs from "node:fs";
import readline from "node:readline";
import { performance } from "node:perf_hooks";
import { extractD7Evidence, evaluateD7, runD7Guard } from "__D7_GUARD_URI__";

const [inPath, outPath, timingPath] = process.argv.slice(2);

async function run() {
  const tWall0 = performance.now();
  // Warm up V8 JIT on first 8 valid lines (streamed)
  {
    let warm = 0;
    const rlWarm = readline.createInterface({ input: fs.createReadStream(inPath, "utf8"), crlfDelay: Infinity });
    for await (const line of rlWarm) {
      if (!line) continue;
      const vec = JSON.parse(line);
      if (vec.kind === "valid") {
        runD7Guard(vec.rgb, { fs: vec.fs, bgRgb: vec.bg_rgb, allowDechirp: vec.allow_dechirp });
        if (++warm >= 8) break;
      }
    }
    rlWarm.close();
  }

  const outStream = fs.createWriteStream(outPath, { encoding: "utf8" });
  const latenciesMs = [];
  const rl = readline.createInterface({ input: fs.createReadStream(inPath, "utf8"), crlfDelay: Infinity });

  for await (const line of rl) {
    if (!line) continue;
    const vec = JSON.parse(line);
    let rec;
    if (vec.kind === "valid") {
      const t0 = performance.now();
      const res = runD7Guard(vec.rgb, { fs: vec.fs, bgRgb: vec.bg_rgb, allowDechirp: vec.allow_dechirp });
      const dt = performance.now() - t0;
      latenciesMs.push(dt);
      rec = {
        id: vec.id,
        category: vec.category,
        kind: "valid",
        threw: false,
        accepted: res.accepted,
        bpm: res.bpm,
        score: res.score,
        reason: res.reason,
        failReasons: res.failReasons,
        axes: res.axes,
        evidence: res.evidence,
        latency_ms: dt,
      };
    } else if (vec.kind === "invalid_input") {
      const rgb = vec.rgb;
      let bg = vec.bg_rgb;
      if (vec.inject_nonfinite === "rgb_nan") rgb[1][2][100] = Number.NaN;
      if (vec.inject_nonfinite === "rgb_inf") rgb[0][1][200] = Number.POSITIVE_INFINITY;
      if (vec.inject_nonfinite === "rgb_ninf") rgb[2][0][300] = Number.NEGATIVE_INFINITY;
      if (vec.inject_nonfinite === "bg_nan") bg[1][50] = Number.NaN;
      const fsVal = vec.inject_nonfinite === "fs_nan" ? Number.NaN : vec.fs;
      let threw = false;
      let errMsg = "";
      try {
        runD7Guard(rgb, { fs: fsVal, bgRgb: bg });
      } catch (e) {
        threw = true;
        errMsg = String(e && e.message ? e.message : e);
      }
      rec = { id: vec.id, category: vec.category, kind: "invalid_input", threw, errMsg };
    } else if (vec.kind === "nan_evidence") {
      const ev = { ...extractD7Evidence(vec.rgb, { fs: vec.fs, bgRgb: vec.bg_rgb }) };
      ev[vec.poison_field] = vec.poison_value === "inf" ? Number.POSITIVE_INFINITY : Number.NaN;
      const dec = evaluateD7(ev);
      rec = {
        id: vec.id,
        category: vec.category,
        kind: "nan_evidence",
        threw: false,
        accepted: dec.accepted,
        bpm: dec.bpm,
        score: dec.score,
        reason: dec.reason,
        failReasons: dec.failReasons,
        axes: dec.axes,
      };
    }
    outStream.write(JSON.stringify(rec) + "\n");
  }

  await new Promise((resolve, reject) => {
    outStream.on("finish", resolve);
    outStream.on("error", reject);
    outStream.end();
  });

  latenciesMs.sort((a, b) => a - b);
  const pct = (arr, p) => arr[Math.min(arr.length - 1, Math.floor(p * (arr.length - 1)))];
  const meanMs = latenciesMs.reduce((a, b) => a + b, 0) / Math.max(latenciesMs.length, 1);
  const timing = {
    n_timed: latenciesMs.length,
    mean_ms: meanMs,
    median_ms: pct(latenciesMs, 0.5),
    p95_ms: pct(latenciesMs, 0.95),
    p99_ms: pct(latenciesMs, 0.99),
    max_ms: latenciesMs[latenciesMs.length - 1] || 0,
    node_wall_s: (performance.now() - tWall0) / 1000.0,
  };
  fs.writeFileSync(timingPath, JSON.stringify(timing, null, 2));
}

run().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def py_fail_reasons_and_axes(ev: dis.Evidence, disable: Sequence[str] = ()) -> Tuple[List[str], Dict[str, bool]]:
    """Reference per-axis fail-reason evaluation computed directly from Python 3c4e57e Evidence."""
    off = set(disable)
    vals = (
        ev.bpm,
        ev.amp,
        ev.d7_bpm,
        ev.d7_slope_bpm_s,
        ev.d7_chrom_amp,
        ev.d7_snr,
        ev.d7_lsnr,
        ev.d7_sub_agree,
        ev.d7_sub_snr_2nd,
        ev.d7_plv8,
        ev.d7_ecoh8,
        ev.d7_a_nb,
        ev.d7_h34,
        ev.d7_max_q_crest,
        ev.d7_rho_chrom,
        ev.d7_illum_snr,
        ev.d7_a_norm,
        ev.d7_zp_norm,
        ev.d7_angle_deg,
        ev.d7_c_pair,
        ev.d7_min_pair_snr,
        ev.d7_third_roi_snr,
        ev.d7_third_amp_ratio,
        ev.d7_third_cos,
        ev.d7_min_chrom_cos,
        ev.d7_min_rgb_cos,
        ev.d7_bg_snr,
        ev.d7_bg_coh_raw,
        ev.d7_bg_coh_post,
        ev.d7_bg_eta,
        ev.d7_rival_snr,
        ev.snr_full,
        ev.local_snr,
        ev.sub_agree,
        ev.sub_snr_2nd,
        ev.a_long,
        ev.rho_chrom,
        ev.cos_bvp2,
        ev.cos_bvp3,
        ev.c_roi,
        ev.roi_med_snr,
    )
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in vals):
        return ["nonfinite"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (ev.d7_chrom_amp >= 1e-5 or ev.amp >= 1e-4):
        return ["flat"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)
    if not (55.0 <= ev.d7_bpm <= 165.0):
        return ["out_of_band"], dict(integrity=False, bg=False, spec=False, temp=False, bvp=False, roi=False)

    reasons: List[str] = []
    if ev.d7_bg_present and "bg_veto" not in off:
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
    if "temporal_coherence" not in off and (not (ev.d7_plv8 >= 0.78) or not (ev.d7_ecoh8 >= 0.68)):
        reasons.append("temp:phase_incoherent")
    if "temporal_coherence" not in off and not (ev.d7_a_nb >= 0.48):
        reasons.append("temp:short_coherence")
    if "codec_sawtooth" not in off and (ev.d7_max_q_crest > 2.98 or (ev.d7_h34 > 0.14 and ev.d7_snr >= 35.0)):
        reasons.append("temp:codec_sawtooth")
    if not (ev.d7_rho_chrom >= 0.04):
        reasons.append("bvp:illumination_axis")
    if "illum_flicker" not in off and (ev.d7_rho_chrom < 0.13 and ev.d7_illum_snr >= 55.0):
        reasons.append("bvp:illum_flicker")
    if "angle_cone" not in off and (142.0 < ev.d7_angle_deg < 178.0):
        reasons.append("bvp:nonphys_angle")
    if (not ev.d7_bg_present) and "screen_envelope" not in off and (ev.d7_rival_snr >= 25.0 and ev.d7_snr >= 150.0):
        reasons.append("bvp:dual_oscillator_spoof")
    if (
        (not ev.d7_bg_present)
        and "screen_envelope" not in off
        and (ev.d7_illum_snr > 1.05 * ev.d7_snr and ev.d7_illum_snr >= 1500.0 and ev.d7_a_norm >= 0.0070)
    ):
        reasons.append("bvp:luma_dominant_source")
    if (not ev.d7_bg_present) and "screen_envelope" not in off and (ev.d7_rho_chrom > 0.62 and ev.d7_zp_norm >= 0.0040):
        reasons.append("bvp:anti_luma_screen")
    if (not ev.d7_bg_present) and "screen_envelope" not in off and (ev.d7_zp_norm > 0.0056 or ev.d7_a_norm > 0.0120):
        reasons.append("bvp:amp_nonphys")
    if ev.d7_bg_present and "screen_envelope" not in off and (ev.d7_zp_norm > 0.0150 or ev.d7_a_norm > 0.0250):
        reasons.append("bvp:amp_extreme")
    if "pair_roi_2of3" not in off and (not (ev.d7_c_pair >= 0.82) or not (ev.d7_min_pair_snr >= 4.5)):
        reasons.append("roi:pair_incoherent")
    if "roi_rgb_consistency" not in off and not (ev.d7_min_chrom_cos >= 0.58):
        reasons.append("roi:chrom_inconsistent")
    if "roi_rgb_consistency" not in off and (ev.d7_min_rgb_cos < 0.45 and ev.d7_illum_snr >= 12.0):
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


def _make_resampled_pulse(seed: int, fs: float, bpm: float = 84.0) -> List[List[List[float]]]:
    rng = prosp._prng(f"fs_{fs}", seed)
    n = int(round(20.0 * fs))
    phi0 = rng.uniform(0.0, prosp.TAU)
    col = aud.pulse_colour(rng)
    mod = rng.uniform(0.0035, 0.0055)
    cube = []
    for _ in range(3):
        gain = rng.uniform(0.85, 1.15)
        roi = []
        for c in range(3):
            ch = [
                prosp.DC[c]
                * (
                    1.0
                    + mod
                    * col[c]
                    * gain
                    * (
                        math.sin(prosp.TAU * bpm / 60.0 * (i / fs) + phi0)
                        + 0.2 * math.sin(2.0 * (prosp.TAU * bpm / 60.0 * (i / fs) + phi0))
                    )
                )
                + rng.gauss(0.0, 0.22)
                for i in range(n)
            ]
            roi.append(ch)
        cube.append(roi)
    return cube


def _make_clipped_pulse(seed: int) -> List[List[List[float]]]:
    _, cube = aud.positive("pos_clean", seed)
    out = []
    for r in range(3):
        roi = []
        for c in range(3):
            if c == 0:
                roi.append([min(255.0, max(0.0, v + 95.0)) for v in cube[r][c]])
            elif c == 2:
                roi.append([min(255.0, max(0.0, v - 105.0)) for v in cube[r][c]])
            else:
                roi.append([min(255.0, max(0.0, v)) for v in cube[r][c]])
        out.append(roi)
    return out


def iter_parity_vectors() -> Iterator[Dict[str, Any]]:
    """Yield 243 deterministic cross-language parity vectors lazily (low peak RSS)."""
    seeds4 = (51000, 51001, 51002, 51003)
    seeds3 = (51010, 51011, 51012)
    seeds5 = (51020, 51021, 51022, 51023, 51024)

    def mk_valid(vid: str, category: str, rgb: Any, fs: float = 30.0, bg_rgb: Any = None, allow_dechirp: bool = True) -> Dict[str, Any]:
        return dict(id=vid, category=category, kind="valid", rgb=rgb, fs=fs, bg_rgb=bg_rgb, allow_dechirp=allow_dechirp)

    # 1. All 12 locked spoofs (S1..S12) + S0 + S13 (56 vectors)
    for name, fn in aud.SPOOFS.items():
        tag = name.split()[0]
        for s in seeds4:
            _, cube = fn(s)
            yield mk_valid(f"spoof_{tag}_{s}", f"spoof:{name}", cube)

    # 2. All 9 HARD negatives + F4 knob shifts (33 vectors)
    for name in aud.HARD:
        for s in seeds3:
            yield mk_valid(f"hard_{name}_{s}", f"hard:{name}", aud.negative(name, s))
    for s in seeds3:
        yield mk_valid(f"f4_jump12_{s}", "hard:F4_jump1.2", aud.negative("neg_phase_jump_bvp", s, jump=1.2))
        yield mk_valid(f"f4_step96_{s}", "hard:F4_step96", aud.scrambled(s, 96.0))

    # 3. Weak ambient light face-only (15 vectors)
    for name, fn in aud.WEAK_LIGHT.items():
        tag = name.replace(" ", "_")
        for s in seeds3:
            _, cube = fn(s)
            yield mk_valid(f"weak_{tag}_{s}", f"weak:{name}", cube)

    # 4. Stressed real pulses P0..P11 incl. real-face cones, ramps, 1-ROI occlusion (64 vectors)
    pulse_keys = [
        "P0 none, clean",
        "P0 none, moderate",
        "P1 colour at 57 deg",
        "P2 colour, UBFC-Phys rest",
        "P2 colour, CMU India",
        "P2 colour, CMU Sierra Leone",
        "P3 brightness part, any phase",
        "P4 pulse / 3, clean",
        "P5 pulse / 5, clean",
        "P6 uneven frame times",
        "P7 one 2 s movement",
        "P8 ramp 0.5 BPM/s",
        "P9 ramp 1.0 BPM/s",
        "P10 one region lost",
        "P11 breathing swing 4 BPM",
    ]
    for name in pulse_keys:
        fn = aud.PULSES[name]
        tag = name.replace(" ", "_").replace(",", "").replace("/", "div")
        for s in seeds4:
            _, cube = fn(s)
            yield mk_valid(f"pulse_{tag}_{s}", f"pulse:{name}", cube)
    for s in seeds4:
        _, cube = aud.positive("pos_low_snr", s)
        yield mk_valid(f"pulse_low_snr_{s}", "pulse:pos_low_snr", cube)

    # 5. Background-patch spoofs, live-face recoveries, and multi-patch BG (40 vectors)
    bg_gens = {
        "BG_S0_bare": prosp.make_bg_bare_lamp("p_bg_s0", lambda rng, s: aud.pulse_colour(rng), (0.0030, 0.0075)),
        "BG_S1_green": prosp.make_bg_bare_lamp("p_bg_s1", lambda rng, s: aud.tilted(rng, 0.30)),
        "BG_S2_magenta": prosp.make_bg_bare_lamp("p_bg_s2", lambda rng, s: aud.tilted(rng, -0.30)),
        "BG_S3_screen": prosp.make_bg_bare_lamp("p_bg_s3", lambda rng, s: aud.screen(rng)),
        "BG_WEAK_S1": prosp.make_bg_bare_lamp("p_bg_ws1", lambda rng, s: aud.tilted(rng, 0.30), (0.0030, 0.0075)),
        "BG_S11_recover": prosp.make_bg_live_face_lamp("p_bg_s11", lambda rng, s: aud.tilted(rng, 0.30)),
        "BG_S12_recover": prosp.make_bg_live_face_lamp("p_bg_s12", lambda rng, s: aud.screen(rng)),
        "BG_S0_recover": prosp.make_bg_live_face_lamp("p_bg_s0f", lambda rng, s: aud.pulse_colour(rng), (0.0050, 0.0120)),
        "BG_pos_clean": prosp.make_bg_clean_face("pos_clean"),
        "BG_pos_low_snr": prosp.make_bg_clean_face("pos_low_snr"),
    }
    for name, fn in bg_gens.items():
        for idx, s in enumerate(seeds4):
            _, face, bg = fn(s)
            if idx == 3:
                bg2 = [[v * 1.05 + 0.5 for v in ch] for ch in bg]
                yield mk_valid(f"{name}_multi_{s}", f"bg_multi:{name}", face, bg_rgb=[bg, bg2])
            else:
                yield mk_valid(f"{name}_{s}", f"bg:{name}", face, bg_rgb=bg)

    # 6. Frame rates & harmonics: 140 BPM @ 60 fps, 70 BPM 2nd-harmonic, 25/45 fps (16 vectors)
    for s in seeds5:
        _, cube60 = prosp.make_sixty_fps_pulse(s, 140.0)
        yield mk_valid(f"fps60_140bpm_{s}", "fps60:140bpm", cube60, fs=60.0)
    for s in seeds5:
        _, cube_h = prosp.make_harmonic_heavy_pulse(s, 70.0)
        yield mk_valid(f"harm_70bpm_{s}", "harmonic:70bpm_2nd", cube_h, fs=30.0)
    for s in seeds3:
        yield mk_valid(f"fps25_84bpm_{s}", "resample:25fps", _make_resampled_pulse(s, 25.0, 84.0), fs=25.0)
        yield mk_valid(f"fps45_102bpm_{s}", "resample:45fps", _make_resampled_pulse(s, 45.0, 102.0), fs=45.0)

    # 7. Degenerate valid inputs: flat, clipped, no-dechirp (6 vectors)
    yield mk_valid("edge_flat_const", "edge:flat", [[[128.0] * 600 for _ in range(3)] for _ in range(3)])
    yield mk_valid("edge_clipped_255", "edge:clipped_255", [[[255.0] * 600 for _ in range(3)] for _ in range(3)])
    for s in (51090, 51091, 51092):
        yield mk_valid(f"edge_clipped_ch_{s}", "edge:clipped_channel", _make_clipped_pulse(s))
    _, ramp_c = aud.PULSES["P9 ramp 1.0 BPM/s"](51093)
    yield mk_valid("edge_ramp_no_dechirp", "edge:no_dechirp", ramp_c, allow_dechirp=False)

    # 8. Invalid inputs that MUST throw in both Python (ValueError) and JS (RangeError) (9 vectors)
    _, base_c = aud.positive("pos_clean", 51100)
    _, cube60_bad = prosp.make_sixty_fps_pulse(51101, 140.0)
    _, _, base_bg = prosp.make_bg_clean_face("pos_clean")(51102)
    invalid_specs = [
        ("inv_unstated_60fps", cube60_bad, 30.0, None, None),
        ("inv_short_300f", [[ch[:300] for ch in roi] for roi in base_c], 30.0, None, None),
        ("inv_two_rois", base_c[:2], 30.0, None, None),
        ("inv_fs_low", base_c, 10.0, None, None),
        ("inv_fs_nan", base_c, 30.0, None, "fs_nan"),
        ("inv_rgb_nan", base_c, 30.0, None, "rgb_nan"),
        ("inv_rgb_inf", base_c, 30.0, None, "rgb_inf"),
        ("inv_rgb_ninf", base_c, 30.0, None, "rgb_ninf"),
        ("inv_bg_nan", base_c, 30.0, base_bg, "bg_nan"),
    ]
    for vid, rgb, fs_v, bg_v, inj in invalid_specs:
        yield dict(id=vid, category="invalid", kind="invalid_input", rgb=rgb, fs=fs_v, bg_rgb=bg_v, inject_nonfinite=inj)

    # 9. NaN / Inf injected directly into Evidence (4 vectors)
    for field, pval in (("d7_snr", "nan"), ("d7_a_nb", "nan"), ("bpm", "inf"), ("d7_c_pair", "nan")):
        yield dict(
            id=f"nan_ev_{field}_{pval}",
            category="nan_evidence",
            kind="nan_evidence",
            rgb=base_c,
            fs=30.0,
            bg_rgb=None,
            poison_field=field,
            poison_value=pval,
        )


def eval_python_vector(vec: Dict[str, Any]) -> Dict[str, Any]:
    kind = vec["kind"]
    if kind == "valid":
        ev = dis.extract_evidence(vec["rgb"], fs=vec["fs"], bg_rgb=vec["bg_rgb"], allow_dechirp=vec["allow_dechirp"])
        dec = dis.evaluate_d7(ev)
        fail_reasons, axes = py_fail_reasons_and_axes(ev)
        assert (fail_reasons[0] if fail_reasons else "ok") == dec.reason, f"Ref mismatch {vec['id']}"
        ev_dict = {k: getattr(ev, k) for k in SCALAR_FIELDS}
        ev_dict["d7_bg_present"] = ev.d7_bg_present
        return dict(
            id=vec["id"],
            category=vec["category"],
            kind="valid",
            threw=False,
            accepted=dec.accepted,
            bpm=dec.bpm,
            score=dec.score,
            reason=dec.reason,
            failReasons=fail_reasons,
            axes=axes,
            evidence=ev_dict,
        )
    if kind == "invalid_input":
        rgb, bg, fs_v, inj = vec["rgb"], vec["bg_rgb"], vec["fs"], vec["inject_nonfinite"]
        if inj in ("rgb_nan", "rgb_inf", "rgb_ninf"):
            rgb = [[list(ch) for ch in roi] for roi in rgb]
            if inj == "rgb_nan":
                rgb[1][2][100] = math.nan
            elif inj == "rgb_inf":
                rgb[0][1][200] = math.inf
            else:
                rgb[2][0][300] = -math.inf
        elif inj == "bg_nan":
            bg = [list(ch) for ch in bg]
            bg[1][50] = math.nan
        elif inj == "fs_nan":
            fs_v = math.nan
        threw = False
        try:
            dis.extract_evidence(rgb, fs=fs_v, bg_rgb=bg)
        except ValueError:
            threw = True
        return dict(id=vec["id"], category=vec["category"], kind="invalid_input", threw=threw)

    ev = dis.extract_evidence(vec["rgb"], fs=vec["fs"], bg_rgb=vec["bg_rgb"])
    ev_bad = dataclasses.replace(ev, **{vec["poison_field"]: (math.inf if vec["poison_value"] == "inf" else math.nan)})
    dec = dis.evaluate_d7(ev_bad)
    fail_reasons, axes = py_fail_reasons_and_axes(ev_bad)
    return dict(
        id=vec["id"],
        category=vec["category"],
        kind="nan_evidence",
        threw=False,
        accepted=dec.accepted,
        bpm=dec.bpm,
        score=dec.score,
        reason=dec.reason,
        failReasons=fail_reasons,
        axes=axes,
    )


def mode_export(tmp_dir: Path) -> Dict[str, Any]:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    vec_path = tmp_dir / "vectors.ndjson"
    py_path = tmp_dir / "py_results.ndjson"
    runner_path = tmp_dir / "d7_parity_runner.mjs"
    meta_path = tmp_dir / "export_meta.json"

    t0 = time.perf_counter()
    counts = dict(total=0, valid=0, invalid_input=0, nan_evidence=0)
    with vec_path.open("w", encoding="utf-8") as fv, py_path.open("w", encoding="utf-8") as fp:
        for vec in iter_parity_vectors():
            py_res = eval_python_vector(vec)
            fv.write(json.dumps(vec) + "\n")
            fp.write(json.dumps(py_res) + "\n")
            counts["total"] += 1
            counts[vec["kind"]] += 1
    py_wall_s = time.perf_counter() - t0
    runner_path.write_text(
        NODE_RUNNER_SCRIPT.replace("__D7_GUARD_URI__", (HERE / "d7_guard.mjs").as_uri()),
        encoding="utf-8",
    )
    meta = dict(counts=counts, python_wall_s=py_wall_s)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Exported {counts['total']} vectors ({counts['valid']} valid, {counts['invalid_input']} invalid, {counts['nan_evidence']} nan-ev) in {py_wall_s:.3f} s")
    return meta


def mode_diff(tmp_dir: Path, summary_out: str, keep_tmp: bool = False) -> int:
    py_path = tmp_dir / "py_results.ndjson"
    js_path = tmp_dir / "js_results.ndjson"
    timing_path = tmp_dir / "js_timing.json"
    meta_path = tmp_dir / "export_meta.json"

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    js_timing = json.loads(timing_path.read_text(encoding="utf-8"))

    decision_mismatches: List[str] = []
    reason_mismatches: List[str] = []
    axes_mismatches: List[str] = []
    throw_mismatches: List[str] = []
    max_diff_by_field: Dict[str, float] = {k: 0.0 for k in SCALAR_FIELDS}
    max_diff_by_field["score"] = 0.0
    worst_case_by_field: Dict[str, str] = {k: "" for k in max_diff_by_field}
    bg_present_mismatches = 0
    total = 0

    with py_path.open("r", encoding="utf-8") as fp, js_path.open("r", encoding="utf-8") as fj:
        for line_p, line_j in zip(fp, fj):
            py_r = json.loads(line_p)
            js_r = json.loads(line_j)
            total += 1
            vid = py_r["id"]
            assert vid == js_r["id"], f"Order mismatch: {vid} vs {js_r['id']}"
            if py_r["kind"] == "invalid_input":
                if not (py_r["threw"] and js_r["threw"]):
                    throw_mismatches.append(f"{vid}: py={py_r['threw']} js={js_r['threw']}")
                continue
            if py_r["accepted"] != js_r["accepted"]:
                decision_mismatches.append(f"{vid}: py={py_r['accepted']}({py_r['reason']}) js={js_r['accepted']}({js_r['reason']})")
            if py_r["reason"] != js_r["reason"] or py_r["failReasons"] != js_r["failReasons"]:
                reason_mismatches.append(f"{vid}: py={py_r['failReasons']} js={js_r['failReasons']}")
            if py_r["axes"] != js_r["axes"]:
                axes_mismatches.append(f"{vid}: py={py_r['axes']} js={js_r['axes']}")

            s_diff = abs(float(py_r["score"]) - float(js_r["score"]))
            if s_diff > max_diff_by_field["score"]:
                max_diff_by_field["score"] = s_diff
                worst_case_by_field["score"] = vid

            if py_r["kind"] == "valid":
                pe, je = py_r["evidence"], js_r["evidence"]
                if bool(pe["d7_bg_present"]) != bool(je["d7_bg_present"]):
                    bg_present_mismatches += 1
                for k in SCALAR_FIELDS:
                    diff = abs(float(je[k]) - float(pe[k]))
                    if k == "d7_angle_deg":
                        diff = min(diff, 180.0 - diff)
                    if diff > max_diff_by_field[k]:
                        max_diff_by_field[k] = diff
                        worst_case_by_field[k] = vid

    overall_max_diff = max(max_diff_by_field.values())
    bundle_bytes = (HERE / "d7_guard.mjs").stat().st_size
    counts = meta["counts"]
    assert total == counts["total"]

    summary = dict(
        total_vectors=total,
        valid_vectors=counts["valid"],
        invalid_vectors=counts["invalid_input"],
        nan_evidence_vectors=counts["nan_evidence"],
        decision_mismatches=len(decision_mismatches),
        reason_mismatches=len(reason_mismatches),
        axes_mismatches=len(axes_mismatches),
        throw_mismatches=len(throw_mismatches),
        bg_present_mismatches=bg_present_mismatches,
        overall_max_abs_diff=overall_max_diff,
        max_diff_by_field=max_diff_by_field,
        worst_case_by_field=worst_case_by_field,
        bundle_bytes=bundle_bytes,
        python_wall_s=meta["python_wall_s"],
        js_timing=js_timing,
        gates=dict(
            P1_decision_parity=(
                len(decision_mismatches) == 0
                and len(reason_mismatches) == 0
                and len(axes_mismatches) == 0
                and len(throw_mismatches) == 0
                and bg_present_mismatches == 0
                and counts["valid"] >= 200
            ),
            P2_numerical_parity=(overall_max_diff <= 1e-6),
            P3_speed_and_size=(js_timing["median_ms"] < 2.0 and bundle_bytes < 24576),
        ),
    )

    print(
        f"Parity vectors: {total} total ({counts['valid']} valid, {counts['invalid_input']} invalid-throw, {counts['nan_evidence']} nan-evidence)\n"
        f"  P1 Decision/Reason/Axes/Throw mismatches: dec={len(decision_mismatches)} reason={len(reason_mismatches)} axes={len(axes_mismatches)} throw={len(throw_mismatches)}\n"
        f"  P2 Max |JS - Py| across all 31 scalar fields + score: {overall_max_diff:.3e} (gate <= 1e-6)\n"
        f"  P3 JS window latency: median={js_timing['median_ms']:.3f} ms, p95={js_timing['p95_ms']:.3f} ms, p99={js_timing['p99_ms']:.3f} ms, mean={js_timing['mean_ms']:.3f} ms (gate < 2.0 ms); bundle={bundle_bytes} B (< 24576 B)\n"
        f"  Python export wall={meta['python_wall_s']:.3f} s | Node wall={js_timing['node_wall_s']:.3f} s"
    )
    if summary_out:
        Path(summary_out).write_text(json.dumps(summary, indent=2), encoding="utf-8")

    if not keep_tmp:
        for name in ("vectors.ndjson", "py_results.ndjson", "js_results.ndjson", "js_timing.json", "export_meta.json", "d7_parity_runner.mjs"):
            p = tmp_dir / name
            if p.exists():
                p.unlink()

    return 0 if all(summary["gates"].values()) else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify Python 3c4e57e vs pure-JS d7_guard.mjs parity.")
    ap.add_argument("--mode", choices=("all", "export", "diff"), default="all")
    ap.add_argument("--tmp-dir", default=os.environ.get("TMPDIR", ""))
    ap.add_argument("--summary-out", default="")
    ap.add_argument("--keep-tmp", action="store_true")
    args = ap.parse_args()
    if not args.tmp_dir:
        raise SystemExit("Set TMPDIR or pass --tmp-dir pointing to external scratch directory")
    tmp_dir = Path(args.tmp_dir)

    if args.mode == "export":
        mode_export(tmp_dir)
        return 0
    if args.mode == "diff":
        return mode_diff(tmp_dir, args.summary_out, keep_tmp=args.keep_tmp)

    mode_export(tmp_dir)
    env = os.environ.copy()
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1")
    subprocess.run(
        [
            "node",
            str(tmp_dir / "d7_parity_runner.mjs"),
            str(tmp_dir / "vectors.ndjson"),
            str(tmp_dir / "js_results.ndjson"),
            str(tmp_dir / "js_timing.json"),
        ],
        env=env,
        check=True,
    )
    return mode_diff(tmp_dir, args.summary_out, keep_tmp=args.keep_tmp)


if __name__ == "__main__":
    raise SystemExit(main())
