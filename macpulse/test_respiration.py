"""Deterministic pure-stdlib unit & adversarial tests for macpulse.respiration.

Runs on stock Python 3.9.6+ and under mac_app/offline.sb with zero third-party
dependencies, zero cameras, zero network access, and zero coupling to
PulseDecoder v0.4.

Usage:
    python3 -m unittest macpulse.test_respiration -v
"""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
from typing import Dict, List, Optional, Sequence, Tuple
import unittest

from macpulse import respiration as resp


def _make_ts(n: int = 1801, fps: float = 30.0) -> Tuple[float, ...]:
    return tuple(i / fps for i in range(n))


def _synth_face_rgb(
    ts: Sequence[float],
    *,
    rr_bpm: float = 15.0,
    hr_bpm: float = 72.0,
    noise: float = 0.08,
    seed: int = 1337,
    dc_scale: float = 1.0,
    pulse_ac: float = 0.0065,
    riiv_depth: float = 0.0032,
    riav_depth: float = 0.24,
    rsa_depth: float = 0.048,
    chrom_bpm: Optional[float] = None,
    chrom_rgb: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    chrom_phase: float = 0.0,
    exp_gain: float = 0.0,
    resp_phase: float = 0.3,
) -> Tuple[Tuple[float, float, float], ...]:
    rng = random.Random(seed)
    n = len(ts)
    dt = (ts[-1] - ts[0]) / max(1, n - 1)
    wr = 2.0 * math.pi * (rr_bpm / 60.0)
    wc = 2.0 * math.pi * (chrom_bpm / 60.0) if chrom_bpm is not None else 0.0
    c_phase = 0.7
    out: List[Tuple[float, float, float]] = []
    for t in ts:
        r_rsa = math.sin(wr * t + resp_phase)
        c_phase += 2.0 * math.pi * (hr_bpm / 60.0) * (1.0 + rsa_depth * r_rsa) * dt
        pulse = (math.sin(c_phase) + 0.32 * math.sin(2.0 * c_phase - 0.85)) / 1.15
        r_riav = math.sin(wr * t + resp_phase - 0.15)
        amp = pulse_ac * (1.0 + riav_depth * r_riav)
        lr = lg = lb = 1.0
        if chrom_bpm is not None:
            sc = math.sin(wc * t + chrom_phase)
            lr += chrom_rgb[0] * sc
            lg += chrom_rgb[1] * sc
            lb += chrom_rgb[2] * sc
            if exp_gain > 0.0:
                amp *= 1.0 + exp_gain * sc
        riiv = -riiv_depth * math.sin(wr * t + resp_phase - 0.10)
        vr = 185.0 * dc_scale * lr * (1.0 + 0.45 * riiv + 0.35 * amp * pulse) + (
            rng.gauss(0.0, noise) if noise > 0.0 else 0.0
        )
        vg = 138.0 * dc_scale * lg * (1.0 + 1.00 * riiv + 1.00 * amp * pulse) + (
            rng.gauss(0.0, noise) if noise > 0.0 else 0.0
        )
        vb = 112.0 * dc_scale * lb * (1.0 + 0.60 * riiv + 0.55 * amp * pulse) + (
            rng.gauss(0.0, noise) if noise > 0.0 else 0.0
        )
        out.append(
            (
                max(1.0, min(255.0, vr)),
                max(1.0, min(255.0, vg)),
                max(1.0, min(255.0, vb)),
            )
        )
    return tuple(out)


def _synth_bg_rgb(
    ts: Sequence[float],
    *,
    level: float = 128.0,
    spill_bpm: Optional[float] = None,
    spill_rgb: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    phase: float = 0.0,
    noise: float = 0.18,
    seed: int = 4242,
) -> Tuple[Tuple[float, float, float], ...]:
    rng = random.Random(seed)
    wc = 2.0 * math.pi * (spill_bpm / 60.0) if spill_bpm is not None else 0.0
    out: List[Tuple[float, float, float]] = []
    for t in ts:
        sc = math.sin(wc * t + phase) if spill_bpm is not None else 0.0
        r = level * 1.02 * (1.0 + spill_rgb[0] * sc) + (rng.gauss(0.0, noise) if noise > 0.0 else 0.0)
        g = level * 1.00 * (1.0 + spill_rgb[1] * sc) + (rng.gauss(0.0, noise) if noise > 0.0 else 0.0)
        b = level * 0.96 * (1.0 + spill_rgb[2] * sc) + (rng.gauss(0.0, noise) if noise > 0.0 else 0.0)
        out.append((max(1.0, min(255.0, r)), max(1.0, min(255.0, g)), max(1.0, min(255.0, b))))
    return tuple(out)


def _same_rois(face: Sequence[Tuple[float, float, float]]) -> Dict[str, Sequence[Tuple[float, float, float]]]:
    return {"forehead": face, "left_cheek": face, "right_cheek": face}


class MacpulseRespirationTests(unittest.TestCase):
    def test_01_pure_stdlib_imports_and_research_only_metadata(self) -> None:
        src_path = Path(resp.__file__).resolve()
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        allowed = {"__future__", "dataclasses", "math", "statistics", "typing"}
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
        self.assertTrue(found.issubset(allowed), f"Unexpected imports: {found - allowed}")
        self.assertEqual(resp.RESEARCH_ONLY_LABEL, "non_diagnostic_research_only")
        self.assertIn("not a medical", resp.RESEARCH_ONLY_NOTICE.lower())
        self.assertEqual(resp.FACIAL_ROI_NAMES, ("forehead", "left_cheek", "right_cheek"))

    def test_02_signal_ops_bandpass_goertzel_resample_and_cardiac_snr(self) -> None:
        ts = _make_ts(1801, 30.0)
        f_resp = 15.0 / 60.0
        sig = [math.sin(2.0 * math.pi * f_resp * t) + 0.5 * math.sin(2.0 * math.pi * 1.2 * t) for t in ts]
        bp = resp.zero_phase_bandpass(sig, fs=30.0, low_hz=0.10, high_hz=0.50)
        freqs, powers = resp.goertzel_hann_spectrum(bp, fs=30.0, min_hz=0.10, max_hz=0.50, step_hz=0.25 / 60.0)
        peak_idx = max(range(len(powers)), key=lambda i: powers[i])
        self.assertAlmostEqual(freqs[peak_idx] * 60.0, 15.0, delta=0.25)
        self.assertGreater(resp.spectral_concentration(powers, peak_idx, half_bins=4), 0.75)

        grid = [0.0, 0.5, 1.0, 1.5, 2.0]
        rs = resp.resample_linear([0.0, 1.0, 2.0], [10.0, 20.0, 40.0], grid)
        self.assertEqual(rs, [10.0, 15.0, 20.0, 30.0, 40.0])

        pulse = [math.sin(2.0 * math.pi * 1.2 * t) for t in ts]
        hr_bpm, snr_db, conc = resp.estimate_cardiac_hr_and_snr(pulse, fs=30.0)
        self.assertAlmostEqual(hr_bpm, 72.0, delta=0.6)
        self.assertGreater(snr_db, 10.0)
        self.assertGreater(conc, 0.80)

    def test_03_clean_resting_breathing_across_6_to_30_brpm_band(self) -> None:
        ts = _make_ts()
        for idx, rr in enumerate((6.5, 10.0, 15.0, 22.0, 29.0)):
            face = _synth_face_rgb(ts, rr_bpm=rr, hr_bpm=78.0, seed=100 + idx)
            res = resp.estimate_rppg_consensus(ts, face)
            self.assertIsNotNone(res["bpm"], f"Abstained at clean {rr} BrPM: {res}")
            self.assertLess(abs(float(res["bpm"]) - rr), 0.75)
            self.assertEqual(res["reasons"], [])
            self.assertGreater(res["quality"], 0.22)

    def test_04_out_of_band_breathing_abstains_or_does_not_fabricate_band_match(self) -> None:
        ts = _make_ts()
        for idx, rr in enumerate((3.5, 38.0)):
            face = _synth_face_rgb(ts, rr_bpm=rr, hr_bpm=78.0, riiv_depth=0.0032, seed=200 + idx)
            res = resp.estimate_rppg_consensus(ts, face)
            # Out-of-band rates are filtered out of [6, 30] BrPM; consensus must abstain
            # or at minimum disagree with an out-of-band motion reference.
            fused = resp.fuse_with_disagreement_veto(
                {"bpm": rr, "quality": 0.9, "reasons": []}, res, allow_single_cue_fallback=False
            )
            self.assertIsNone(fused["bpm"], f"Out-of-band {rr} BrPM unexpectedly emitted: {fused}")

    def test_05_suppressed_rsa_recovers_via_riiv_riav_2_of_3_consensus(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(
            ts, rr_bpm=10.0, hr_bpm=72.0, rsa_depth=0.0, riav_depth=0.14, noise=0.02, seed=303
        )
        cardiac = resp.extract_pos_cardiac(ts, face)
        rsa = resp.estimate_rppg_rsa(ts, face, cardiac=cardiac)
        self.assertIsNone(rsa["bpm"])
        self.assertIn("suppressed_rsa_amplitude", rsa["reasons"])
        cons = resp.estimate_rppg_consensus(ts, face)
        self.assertIsNotNone(cons["bpm"])
        self.assertAlmostEqual(float(cons["bpm"]), 10.0, delta=0.75)
        self.assertEqual(cons["diagnostics"]["agreeing_cues"], ["riiv", "riav"])

    def test_06_bradycardia_beat_nyquist_aliasing_vetoed_by_strict_fusion(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=24.5, hr_bpm=42.0, seed=301)
        cons = resp.estimate_rppg_consensus(ts, face)
        fused = resp.fuse_with_disagreement_veto(
            {"bpm": 24.5, "quality": 0.9, "reasons": []}, cons, allow_single_cue_fallback=False
        )
        self.assertIsNone(fused["bpm"])
        self.assertEqual(fused["reasons"], ["cross_cue_disagreement_veto"])
        self.assertTrue(fused["diagnostics"].get("beat_nyquist_risk"))

    def test_07_tachycardia_with_slow_breathing_accepted(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=8.5, hr_bpm=135.0, seed=302)
        cons = resp.estimate_rppg_consensus(ts, face)
        self.assertIsNotNone(cons["bpm"])
        self.assertAlmostEqual(float(cons["bpm"]), 8.5, delta=0.75)
        self.assertGreater(cons["diagnostics"]["hr_bpm"], 125.0)

    def test_08_torso_heave_and_shrug_decoys_blocked_by_disagreement_veto(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=11.0, hr_bpm=72.0, seed=401)
        cons = resp.estimate_rppg_consensus(ts, face)
        self.assertIsNotNone(cons["bpm"])
        for decoy_bpm in (18.0, 22.0):
            fused = resp.fuse_with_disagreement_veto(
                {"bpm": decoy_bpm, "quality": 0.92, "reasons": []},
                cons,
                allow_single_cue_fallback=False,
            )
            self.assertIsNone(fused["bpm"])
            self.assertEqual(fused["reasons"], ["cross_cue_disagreement_veto"])

    def test_09_strict_vs_fallback_fusion_ablation_behavior(self) -> None:
        motion_ok = {"bpm": 15.0, "quality": 0.88, "reasons": []}
        rppg_abs = {"bpm": None, "quality": 0.0, "reasons": ["insufficient_rppg_cues"], "diagnostics": {}}
        strict = resp.fuse_with_disagreement_veto(motion_ok, rppg_abs, allow_single_cue_fallback=False)
        self.assertIsNone(strict["bpm"])
        self.assertEqual(strict["reasons"], ["rppg_abstained"])

        fb = resp.fuse_with_disagreement_veto(motion_ok, rppg_abs, allow_single_cue_fallback=True)
        self.assertEqual(fb["bpm"], 15.0)
        self.assertEqual(fb["diagnostics"]["fallback_source"], "optical_motion")

        motion_abs = {"bpm": None, "quality": 0.0, "reasons": ["motion_abstained"]}
        rppg_ok = {"bpm": 14.5, "quality": 0.72, "reasons": [], "diagnostics": {"hr_bpm": 72.0}}
        fb_r = resp.fuse_with_disagreement_veto(motion_abs, rppg_ok, allow_single_cue_fallback=True)
        self.assertEqual(fb_r["bpm"], 14.5)
        self.assertEqual(fb_r["diagnostics"]["fallback_source"], "rppg_consensus")

    def test_10_clean_bg_invariance_normal_dim_and_bright_static_walls(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=14.0, hr_bpm=72.0, seed=501)
        cons = resp.estimate_rppg_consensus(ts, face)
        strict = resp.fuse_with_disagreement_veto(
            {"bpm": 14.0, "quality": 0.9, "reasons": []}, cons, allow_single_cue_fallback=False
        )
        self.assertIsNotNone(strict["bpm"])
        for level in (42.0, 128.0, 220.0):
            bg = _synth_bg_rgb(ts, level=level, noise=0.18, seed=int(level))
            res = resp.fuse_with_bg_multi_roi_strict_veto(strict, ts, bg, face, _same_rois(face))
            self.assertIsNotNone(res["bpm"], f"Falsely vetoed clean static wall level={level}: {res}")
            self.assertAlmostEqual(float(res["bpm"]), 14.0, delta=0.75)

    def test_11_off_frequency_achromatic_bg_flicker_does_not_false_veto(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=10.0, hr_bpm=72.0, seed=601)
        bg = _synth_bg_rgb(
            ts,
            level=128.0,
            spill_bpm=16.0,
            spill_rgb=(0.015, 0.015, 0.015),
            noise=0.18,
            seed=602,
        )
        ev = resp.evaluate_background_reference_veto(ts, bg, face, 10.0)
        self.assertTrue(ev["usable"])
        self.assertFalse(ev["veto"])
        self.assertEqual(ev["reasons"], [])

    def test_12_bg_spill_dose_response_30_10_2pct_blocked_and_0pct_identifiability_limit(self) -> None:
        ts = _make_ts()
        decoy = 19.0
        src = (0.014, 0.022, -0.016)
        face = _synth_face_rgb(
            ts,
            rr_bpm=11.0,
            hr_bpm=72.0,
            chrom_bpm=decoy,
            chrom_rgb=src,
            exp_gain=0.40,
            seed=701,
        )
        cons = resp.estimate_rppg_consensus(ts, face)
        strict = resp.fuse_with_disagreement_veto(
            {"bpm": decoy, "quality": 0.9, "reasons": []}, cons, allow_single_cue_fallback=False
        )
        self.assertIsNotNone(strict["bpm"])

        for frac in (0.30, 0.10, 0.02):
            bg = _synth_bg_rgb(
                ts,
                level=128.0,
                spill_bpm=decoy,
                spill_rgb=(src[0] * frac, src[1] * frac, src[2] * frac),
                noise=0.18,
                seed=710 + int(frac * 100),
            )
            res = resp.fuse_with_bg_ref_veto(strict, ts, bg, face)
            self.assertIsNone(res["bpm"], f"BG veto missed {frac*100:.0f}% spill")
            self.assertIn("bg_ambient_spill_veto", res["reasons"])

        # Exact camera-only identifiability limit: 0% wall spill + spatially uniform face illumination
        bg_zero = _synth_bg_rgb(ts, level=128.0, noise=0.18, seed=799)
        res_zero = resp.fuse_with_bg_multi_roi_strict_veto(
            strict, ts, bg_zero, face, _same_rois(face)
        )
        self.assertIsNotNone(res_zero["bpm"])

    def test_13_standalone_bg_snr_quadrature_phase_shifted_veto(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=15.0, hr_bpm=72.0, seed=801)
        bg = _synth_bg_rgb(
            ts,
            level=128.0,
            spill_bpm=15.0,
            spill_rgb=(0.020, 0.025, -0.015),
            phase=0.5 * math.pi,
            noise=0.18,
            seed=802,
        )
        ev = resp.evaluate_background_reference_veto(ts, bg, face, 15.0)
        self.assertTrue(ev["usable"])
        self.assertTrue(ev["veto"])
        self.assertEqual(ev["reasons"], ["bg_ambient_spill_veto"])

    def test_14_static_uneven_lighting_sway_lateral_phase_divergence_veto(self) -> None:
        ts = _make_ts()
        decoy = 18.0
        f_fh = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.012, 0.018, -0.012), chrom_phase=0.0, seed=901)
        f_lc = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.012, 0.018, -0.012), chrom_phase=2.4, seed=902)
        f_rc = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.012, 0.018, -0.012), chrom_phase=-2.4, seed=903)
        ev = resp.evaluate_multi_roi_coherence(
            ts, {"forehead": f_fh, "left_cheek": f_lc, "right_cheek": f_rc}, decoy
        )
        self.assertTrue(ev["usable"])
        self.assertTrue(ev["veto"])
        self.assertIn("multi_roi_phase_divergence", ev["reasons"])
        self.assertIn("multi_roi_low_spatial_corr", ev["reasons"])

    def test_15_static_uneven_lighting_sway_specular_gradient_and_chromaticity_veto(self) -> None:
        ts = _make_ts()
        decoy = 18.0
        s1 = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.024, 0.028, 0.018), chrom_phase=0.0, seed=911)
        s2 = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.008, 0.019, -0.018), chrom_phase=0.15, seed=912)
        s3 = _synth_face_rgb(ts, rr_bpm=10.0, chrom_bpm=decoy, chrom_rgb=(0.002, 0.004, -0.003), chrom_phase=0.25, seed=913)
        ev = resp.evaluate_multi_roi_coherence(
            ts, {"forehead": s1, "left_cheek": s2, "right_cheek": s3}, decoy
        )
        self.assertTrue(ev["usable"])
        self.assertTrue(ev["veto"])
        self.assertIn("multi_roi_specular_gradient_excess", ev["reasons"])
        self.assertIn("multi_roi_chromatic_dispersion", ev["reasons"])

    def test_16_combined_veto_never_turns_upstream_abstention_into_emission(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=15.0, seed=1001)
        bg = _synth_bg_rgb(ts, level=128.0, seed=1002)
        abstained = {"bpm": None, "quality": 0.0, "reasons": ["rppg_abstained"], "diagnostics": {}}
        r_bg = resp.fuse_with_bg_ref_veto(abstained, ts, bg, face)
        r_mr = resp.fuse_with_multi_roi_veto(abstained, ts, _same_rois(face))
        r_both = resp.fuse_with_bg_multi_roi_strict_veto(abstained, ts, bg, face, _same_rois(face))
        for res in (r_bg, r_mr, r_both):
            self.assertIsNone(res["bpm"])
            self.assertEqual(res["reasons"], ["rppg_abstained"])
        self.assertFalse(r_both["diagnostics"]["bg_veto_evaluated"])
        self.assertFalse(r_both["diagnostics"]["multi_roi_evaluated"])

    def test_17_dark_skin_low_snr_abstains_honestly(self) -> None:
        ts = _make_ts()
        dark_low_snr = _synth_face_rgb(
            ts, rr_bpm=14.0, dc_scale=0.22, pulse_ac=0.0014, noise=2.0, seed=1101
        )
        cardiac = resp.extract_pos_cardiac(ts, dark_low_snr)
        self.assertFalse(cardiac.valid)
        self.assertIn("low_pulse_snr", cardiac.reasons)
        self.assertIsNone(resp.estimate_rppg_consensus(ts, dark_low_snr)["bpm"])

    def test_18_unusable_bg_rois_dark_saturated_frozen_short_low_fps_nonmonotonic(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=15.0, seed=1201)

        dark_bg = tuple((3.0 + 0.05 * math.sin(i), 3.0, 3.0) for i in range(len(ts)))
        self.assertIn("bg_roi_dark", resp.evaluate_background_reference_veto(ts, dark_bg, face, 15.0)["reasons"])

        sat_bg = tuple((253.0 + 0.05 * math.sin(i), 253.0, 253.0) for i in range(len(ts)))
        self.assertIn("bg_roi_saturated", resp.evaluate_background_reference_veto(ts, sat_bg, face, 15.0)["reasons"])

        frz_bg = tuple((120.0, 120.0, 120.0) for _ in range(len(ts)))
        self.assertIn("bg_roi_frozen", resp.evaluate_background_reference_veto(ts, frz_bg, face, 15.0)["reasons"])

        self.assertIn(
            "bg_roi_short_window",
            resp.evaluate_background_reference_veto(ts[:600], face[:600], face[:600], 15.0)["reasons"],
        )

        ts_low = tuple(i / 10.0 for i in range(601))
        self.assertIn(
            "bg_roi_low_fps",
            resp.evaluate_background_reference_veto(ts_low, face[:601], face[:601], 15.0)["reasons"],
        )

        ts_bad = list(ts)
        ts_bad[200] = ts_bad[199]
        self.assertIn(
            "bg_roi_nonmonotonic_timestamps",
            resp.evaluate_background_reference_veto(ts_bad, face, face, 15.0)["reasons"],
        )

    def test_19_unusable_multi_roi_missing_dark_saturated_frozen_short(self) -> None:
        ts = _make_ts()
        ok = _synth_face_rgb(ts, rr_bpm=15.0, seed=1301)

        miss = resp.evaluate_multi_roi_coherence(ts, {"forehead": ok, "left_cheek": ok}, 15.0)
        self.assertFalse(miss["usable"])
        self.assertTrue(miss["veto"])
        self.assertEqual(miss["reasons"], ["missing_facial_roi_right_cheek"])

        dark = tuple((4.0 + 0.05 * math.sin(i), 4.0, 4.0) for i in range(len(ts)))
        ev_dark = resp.evaluate_multi_roi_coherence(ts, {"forehead": dark, "left_cheek": ok, "right_cheek": ok}, 15.0)
        self.assertTrue(ev_dark["veto"])
        self.assertIn("multi_roi_forehead_dark", ev_dark["reasons"])

        sat = tuple((253.0 + 0.05 * math.sin(i), 253.0, 253.0) for i in range(len(ts)))
        ev_sat = resp.evaluate_multi_roi_coherence(ts, {"forehead": sat, "left_cheek": ok, "right_cheek": ok}, 15.0)
        self.assertTrue(ev_sat["veto"])
        self.assertIn("multi_roi_forehead_saturated", ev_sat["reasons"])

        frz = tuple((150.0, 120.0, 100.0) for _ in range(len(ts)))
        ev_frz = resp.evaluate_multi_roi_coherence(ts, {"forehead": frz, "left_cheek": ok, "right_cheek": ok}, 15.0)
        self.assertTrue(ev_frz["veto"])
        self.assertIn("multi_roi_forehead_frozen", ev_frz["reasons"])

        ev_short = resp.evaluate_multi_roi_coherence(ts[:600], _same_rois(ok[:600]), 15.0)
        self.assertTrue(ev_short["veto"])
        self.assertIn("multi_roi_forehead_short_window", ev_short["reasons"])

    def test_20_structural_window_guards_short_gap_low_fps_nonmonotonic_empty_frozen(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=15.0, seed=1401)

        self.assertIn("insufficient_frames", resp.estimate_rppg_riiv([], [])["reasons"])
        self.assertIn("short_window", resp.estimate_rppg_riiv(ts[:1620], face[:1620])["reasons"])

        ts_gap = tuple(t + (0.60 if i >= 900 else 0.0) for i, t in enumerate(ts))
        self.assertIn("timestamp_gap", resp.estimate_rppg_riiv(ts_gap, face)["reasons"])

        ts_low = tuple(i / 10.0 for i in range(601))
        self.assertIn("low_fps", resp.estimate_rppg_riiv(ts_low, face[:601])["reasons"])

        ts_nm = list(ts)
        ts_nm[500] = ts_nm[499]
        self.assertIn("nonmonotonic_timestamps", resp.estimate_rppg_riiv(ts_nm, face)["reasons"])

        frz81 = tuple(face[0] if i < 1465 else face[i] for i in range(len(ts)))
        self.assertIn("frozen_video", resp.estimate_rppg_riiv(ts, frz81)["reasons"])

        frz79 = tuple(face[0] if i < 1415 else face[i] for i in range(len(ts)))
        self.assertNotIn("frozen_video", resp.estimate_rppg_riiv(ts, frz79)["reasons"])

    def test_21_nan_injections_fail_closed_with_strict_json_allow_nan_false(self) -> None:
        ts = _make_ts()
        face = list(_synth_face_rgb(ts, rr_bpm=15.0, seed=1501))
        bg = list(_synth_bg_rgb(ts, level=128.0, seed=1502))

        nan = float("nan")
        # Timestamp NaN (must fail closed, never emit a BPM)
        ts_nan = list(ts)
        ts_nan[120] = nan
        w_ts = resp.evaluate_respiration_window(ts_nan, face, bg_rgb=bg, roi_rgb_map=_same_rois(face))
        self.assertIsNone(w_ts["final"]["bpm"])
        self.assertIn("non_finite_input", w_ts["rppg_riiv"]["reasons"])
        json.dumps(w_ts, allow_nan=False)

        # Face R, G, B single-sample NaN
        for ch_idx in (0, 1, 2):
            f_bad = list(face)
            p = list(f_bad[100])
            p[ch_idx] = nan
            f_bad[100] = (p[0], p[1], p[2])
            w_f = resp.evaluate_respiration_window(ts, f_bad, bg_rgb=bg, roi_rgb_map=_same_rois(face))
            self.assertIsNone(w_f["final"]["bpm"])
            self.assertIn("non_finite_input", w_f["rppg_riiv"]["reasons"])
            json.dumps(w_f, allow_nan=False)

        # BG G NaN -> fail closed (veto=True, usable=False)
        bg_bad = list(bg)
        bg_bad[250] = (125.0, nan, 120.0)
        ev_bg = resp.evaluate_background_reference_veto(ts, bg_bad, face, 15.0)
        self.assertFalse(ev_bg["usable"])
        self.assertTrue(ev_bg["veto"])
        self.assertEqual(ev_bg["reasons"], ["bg_roi_non_finite"])
        json.dumps(ev_bg, allow_nan=False)

        # Forehead G NaN -> fail closed (veto=True, usable=False)
        fh_bad = list(face)
        fh_bad[300] = (180.0, nan, 110.0)
        ev_mr = resp.evaluate_multi_roi_coherence(
            ts, {"forehead": fh_bad, "left_cheek": face, "right_cheek": face}, 15.0
        )
        self.assertFalse(ev_mr["usable"])
        self.assertTrue(ev_mr["veto"])
        self.assertEqual(ev_mr["reasons"], ["multi_roi_forehead_non_finite"])
        json.dumps(ev_mr, allow_nan=False)

        # Candidate BPM / motion BPM / consensus cue NaN
        self.assertTrue(resp.evaluate_background_reference_veto(ts, bg, face, nan)["veto"])
        self.assertTrue(resp.evaluate_multi_roi_coherence(ts, _same_rois(face), nan)["veto"])
        f_nan = resp.fuse_with_disagreement_veto(
            {"bpm": nan, "quality": 0.9}, {"bpm": 15.0, "quality": 0.8, "diagnostics": {}}
        )
        self.assertIsNone(f_nan["bpm"])
        self.assertEqual(f_nan["reasons"], ["non_finite_input"])
        json.dumps(f_nan, allow_nan=False)

    def test_22_posinf_and_neginf_injections_fail_closed_with_strict_json_allow_nan_false(self) -> None:
        ts = _make_ts()
        face = list(_synth_face_rgb(ts, rr_bpm=15.0, seed=1601))
        bg = list(_synth_bg_rgb(ts, level=128.0, seed=1602))

        for bad_val in (float("inf"), float("-inf")):
            f_bad = list(face)
            f_bad[100] = (180.0, bad_val, 110.0)
            w_f = resp.evaluate_respiration_window(ts, f_bad, bg_rgb=bg, roi_rgb_map=_same_rois(face))
            self.assertIsNone(w_f["final"]["bpm"])
            self.assertIn("non_finite_input", w_f["rppg_riiv"]["reasons"])
            json.dumps(w_f, allow_nan=False)

            bg_bad = list(bg)
            bg_bad[200] = (bad_val, 125.0, 120.0)
            ev_bg = resp.evaluate_background_reference_veto(ts, bg_bad, face, 15.0)
            self.assertFalse(ev_bg["usable"])
            self.assertTrue(ev_bg["veto"])
            self.assertEqual(ev_bg["reasons"], ["bg_roi_non_finite"])
            json.dumps(ev_bg, allow_nan=False)

            ts_bad = list(ts)
            ts_bad[120] = bad_val
            w_ts = resp.evaluate_respiration_window(ts_bad, face, bg_rgb=bg, roi_rgb_map=_same_rois(face))
            self.assertIsNone(w_ts["final"]["bpm"])
            json.dumps(w_ts, allow_nan=False)

            self.assertTrue(resp.evaluate_multi_roi_coherence(ts, _same_rois(face), bad_val)["veto"])

    def test_23_clipped_and_saturated_face_rails_fail_closed(self) -> None:
        ts = _make_ts()
        # Synthetic oscillation pinned at the 255 saturation rail
        sat_osc = tuple(
            (
                min(255.0, 253.5 + 1.5 * math.sin(2.0 * math.pi * 0.25 * t) + 0.3 * math.sin(2.0 * math.pi * 1.2 * t)),
                min(255.0, 253.5 + 1.5 * math.sin(2.0 * math.pi * 0.25 * t) + 0.6 * math.sin(2.0 * math.pi * 1.2 * t)),
                min(255.0, 253.5 + 1.5 * math.sin(2.0 * math.pi * 0.25 * t) + 0.4 * math.sin(2.0 * math.pi * 1.2 * t)),
            )
            for t in ts
        )
        w_sat = resp.evaluate_respiration_window(ts, sat_osc)
        self.assertIsNone(w_sat["final"]["bpm"])
        json.dumps(w_sat, allow_nan=False)

        zero_clipped = tuple((0.1 + (i % 2) * 0.1, 0.2 + (i % 3) * 0.1, 0.1) for i in range(len(ts)))
        w_zero = resp.evaluate_respiration_window(ts, zero_clipped)
        self.assertIsNone(w_zero["final"]["bpm"])
        json.dumps(w_zero, allow_nan=False)

    def test_24_evaluate_respiration_window_rppg_only_and_multimodal_modes(self) -> None:
        ts = _make_ts()
        face = _synth_face_rgb(ts, rr_bpm=14.5, hr_bpm=72.0, seed=1701)
        bg = _synth_bg_rgb(ts, level=128.0, noise=0.18, seed=1702)
        rois = _same_rois(face)

        # rPPG-only + BG + multi-ROI veto (no motion_res)
        w_rppg = resp.evaluate_respiration_window(ts, face, bg_rgb=bg, roi_rgb_map=rois)
        self.assertEqual(w_rppg["label"], resp.RESEARCH_ONLY_LABEL)
        self.assertTrue(w_rppg["non_diagnostic"])
        self.assertTrue(w_rppg["research_only"])
        self.assertIn("rppg_bg_multi_roi_strict_veto", w_rppg)
        self.assertIsNotNone(w_rppg["final"]["bpm"])
        self.assertAlmostEqual(float(w_rppg["final"]["bpm"]), 14.5, delta=0.75)
        json.dumps(w_rppg, allow_nan=False)

        # Full multimodal with motion_res + BG + multi-ROI veto
        w_full = resp.evaluate_respiration_window(
            ts,
            face,
            bg_rgb=bg,
            roi_rgb_map=rois,
            motion_res={"bpm": 14.5, "quality": 0.9, "reasons": []},
        )
        self.assertIn("fusion_bg_multi_roi_strict_veto", w_full)
        self.assertIsNotNone(w_full["final"]["bpm"])
        self.assertAlmostEqual(float(w_full["final"]["bpm"]), 14.5, delta=0.75)
        json.dumps(w_full, allow_nan=False)

    def test_25_determinism_repeatability_and_zero_input_mutation(self) -> None:
        ts = list(_make_ts())
        face = list(_synth_face_rgb(ts, rr_bpm=13.0, hr_bpm=74.0, seed=1801))
        bg = list(_synth_bg_rgb(ts, level=128.0, noise=0.18, seed=1802))
        ts_snap = list(ts)
        face_snap = list(face)
        bg_snap = list(bg)

        r1 = resp.evaluate_respiration_window(
            ts, face, bg_rgb=bg, roi_rgb_map=_same_rois(face), motion_res={"bpm": 13.0, "quality": 0.85, "reasons": []}
        )
        r2 = resp.evaluate_respiration_window(
            ts, face, bg_rgb=bg, roi_rgb_map=_same_rois(face), motion_res={"bpm": 13.0, "quality": 0.85, "reasons": []}
        )
        self.assertEqual(r1, r2)
        self.assertEqual(ts, ts_snap)
        self.assertEqual(face, face_snap)
        self.assertEqual(bg, bg_snap)


if __name__ == "__main__":
    unittest.main()
