"""Offline unit, parity, and integration tests for mac_app.lag_align_v3.

Pure Python standard library only — no camera, weights, Qt, NumPy, or network
required. Verifies exact algorithmic parity with lag-alignment v3 (29b4a37),
explicit ref_source fail-closed defaults, Early/masked exclusion, backward
compatibility with mac_app/comparison.py, and MirrXor packaging invariants.
"""
from __future__ import annotations

import ast
import json
import math
from pathlib import Path
import random
import unittest

from . import comparison, lag_align_v3 as v3, portability
from .session import Session, TYPED

REPO_ROOT = Path(__file__).resolve().parents[1]
TWO_PI = 2.0 * math.pi
START_UTC = 1_800_000_000.0


def _bump(t: float, center: float, width: float, height: float) -> float:
    u = (t - center) / width
    return height * 0.5 * (1.0 + math.cos(math.pi * u)) if abs(u) < 1.0 else 0.0


def _synthesize_case(
    hr_fn,
    lag_s: float,
    *,
    duration_s: float = 90.0,
    fs_hz: float = 30.0,
    strap: bool = False,
    step_s: float | None = None,
):
    """Build deterministic cardiac waveform + lagged Watch or 1 Hz chest-strap reference."""
    dt = 1.0 / fs_hz
    n = int(round(duration_s * fs_hz))
    phase = 0.0
    sig = [0.0] * n
    for i in range(n):
        t = i * dt
        sig[i] = math.sin(phase) + 0.15 * math.sin(2.0 * phase + 0.2)
        phase += TWO_PI * (hr_fn(t) / 60.0) * dt

    # Reference samples: either instantaneous 1 Hz chest strap or boxcar-lagged Watch (mean lag = lag_s).
    ref_step = 1.0 if strap else (step_s if step_s is not None else 5.0)
    box_w = 2.0 * lag_s
    ref_times: list[float] = []
    ref_bpms: list[float] = []
    t_ref = 1.0 if strap else 2.5
    while t_ref <= duration_s + 20.0:
        if strap or box_w <= 1e-9:
            bpm_ref = hr_fn(max(0.0, t_ref - lag_s))
        else:
            # Causal boxcar average over [t_ref - 2*lag_s, t_ref] (mean lag == lag_s).
            k_pts = 20
            acc = 0.0
            for k in range(k_pts):
                tk = t_ref - box_w * (k + 0.5) / k_pts
                acc += hr_fn(max(0.0, tk))
            bpm_ref = acc / k_pts
        ref_times.append(t_ref)
        ref_bpms.append(bpm_ref)
        t_ref += ref_step
    return sig, ref_times, ref_bpms


def _ar2_narrowband_noise(seed: int, fwhm_bpm: float, *, n: int = 600, fs_hz: float = 30.0) -> list[float]:
    """Generate AR(2) narrowband Lorentzian motion noise matching 29b4a37 audit attacks."""
    rng = random.Random(seed)
    f0_hz = rng.uniform(62.0, 140.0) / 60.0
    bw_hz = fwhm_bpm / 60.0
    r = math.exp(-math.pi * bw_hz / fs_hz)
    a1 = 2.0 * r * math.cos(TWO_PI * f0_hz / fs_hz)
    a2 = -(r * r)
    y1 = 0.0
    y2 = 0.0
    burn = 300
    out: list[float] = []
    for i in range(burn + n):
        x = rng.gauss(0.0, 1.0)
        y = x + a1 * y1 + a2 * y2
        y2, y1 = y1, y
        if i >= burn:
            out.append(y)
    return out


class TestLagAlignV3PurityAndPackaging(unittest.TestCase):
    def test_lag_align_v3_is_pure_stdlib_only(self) -> None:
        src = (REPO_ROOT / "mac_app" / "lag_align_v3.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        allowed = {"__future__", "bisect", "cmath", "dataclasses", "math", "typing"}
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    self.fail("mac_app/lag_align_v3.py must not use relative imports")
                if node.module:
                    imported.add(node.module.split(".")[0])
        self.assertTrue(imported.issubset(allowed), f"Unexpected imports: {imported - allowed}")

    def test_portability_build_command_and_mirrxor_invariants(self) -> None:
        self.assertIn("mac_app/lag_align_v3.py", portability.SOURCE_FILES_TO_SCAN)
        self.assertIn("mac_app/comparison.py", portability.SOURCE_FILES_TO_SCAN)

        rep = portability.check_source(REPO_ROOT)
        self.assertTrue(rep.ok, rep.findings)
        self.assertEqual(rep.warnings, [], rep.warnings)

        build_text = (REPO_ROOT / "mac_app" / "Build.command").read_text(encoding="utf-8")
        self.assertIn("mac_app.test_lag_align_v3", build_text)

        # Verify Personalize stays paused and no microphone permission exists.
        profile_src = (REPO_ROOT / "mac_app" / "profile_ui.py").read_text(encoding="utf-8")
        self.assertIn("PAUSED = True", profile_src)
        for spec_name in ("Pulse.spec", "Public.spec"):
            spec_text = (REPO_ROOT / "mac_app" / spec_name).read_text(encoding="utf-8")
            self.assertNotIn("NSMicrophoneUsageDescription", spec_text)


class TestLagAlignV3CoreAlgorithmicParity(unittest.TestCase):
    """Exact algorithmic parity with lag-alignment v3 (29b4a37) on core v3 cases."""

    def _eval_v3(
        self,
        sig: list[float],
        ref_times: list[float],
        ref_bpms: list[float],
        window_start: float,
        *,
        policy_id: str = "P6_hann_prior7p0_gate2p5_dual",
        is_ecg: bool = False,
        ref_source: str | None = None,
        tau_bench_cal: float = 0.0,
        now_s: float | None = None,
    ) -> v3.PolicyDecision:
        cam = v3.estimate_camera_window(
            sig,
            window_start,
            half_mass_density_min=v3.HALF_MASS_DENSITY_ENBW,
        )
        return v3.evaluate_policy(
            v3.POLICY_BY_ID[policy_id],
            anchor_time=window_start + 10.0,
            anchor_bpm=72.0,
            cam_causal=cam,
            cam_mid=cam,
            ref_times=ref_times,
            ref_bpms=ref_bpms,
            is_ecg=is_ecg,
            tau_bench_cal=tau_bench_cal,
            align_ref_guard_to_hann_window=True,
            ref_source=ref_source,
            now_s=now_s,
        )

    def test_01_dip_in_middle_of_window_rejected_or_accurate(self) -> None:
        for lag in (8.0, 10.0):
            sig, rt, rb = _synthesize_case(
                lambda t: 72.0 + _bump(t, 40.0, 14.0, -10.0), lag
            )
            d = self._eval_v3(sig, rt, rb, 30.0, ref_source="apple_watch_workout")
            self.assertFalse(d.accepted and abs(d.error_bpm) > 1.25, d)

    def test_02_guided_breathing_zero_wrong_accepted(self) -> None:
        sig, rt, rb = _synthesize_case(
            lambda t: 72.0 + 6.0 * math.cos(TWO_PI * (t - 40.0) / 17.5), 8.0
        )
        for ws in range(20, 56):
            d = self._eval_v3(sig, rt, rb, float(ws), ref_source="apple_watch_workout")
            self.assertFalse(d.accepted and abs(d.error_bpm) > 1.25, (ws, d))

    def test_03_ramp_rejection_unknown_vs_declared_strap_and_calibrated_p8(self) -> None:
        # Unknown source MUST abstain on 0 s and 15 s lag ramps.
        for lag in (0.0, 15.0):
            sig, rt, rb = _synthesize_case(lambda t: 70.0 + 0.24 * t, lag)
            d = self._eval_v3(sig, rt, rb, 30.0, ref_source="unknown_legacy")
            self.assertFalse(d.accepted, (lag, d))

        # Declared ble_chest_strap (0 s lag) accepts with < 0.5 BPM error.
        sig0, rt0, rb0 = _synthesize_case(lambda t: 70.0 + 0.24 * t, 0.0, strap=True)
        d0 = self._eval_v3(sig0, rt0, rb0, 30.0, ref_source="ble_chest_strap")
        self.assertTrue(d0.accepted, d0)
        self.assertLess(abs(d0.error_bpm), 0.5)

        # Bench-calibrated P8 with apple_watch_workout (15 s lag) accepts with < 0.5 BPM error.
        sig15, rt15, rb15 = _synthesize_case(lambda t: 70.0 + 0.24 * t, 15.0)
        d15 = self._eval_v3(
            sig15,
            rt15,
            rb15,
            30.0,
            policy_id="P8_hann_benchcal_gate2p5_dual",
            ref_source="apple_watch_workout",
            tau_bench_cal=15.0,
        )
        self.assertTrue(d15.accepted, d15)
        self.assertLess(abs(d15.error_bpm), 0.5)

    def test_04_chest_strap_at_rest_high_yield_and_5s_guard_rejects_burst(self) -> None:
        sig, rt, rb = _synthesize_case(
            lambda t: 70.0 + 3.0 * math.sin(TWO_PI * 0.2 * t) + math.sin(TWO_PI * 0.1 * t),
            0.0,
            strap=True,
        )
        decs = [
            self._eval_v3(sig, rt, rb, float(ws), ref_source="ble_chest_strap")
            for ws in range(10, 61)
        ]
        accepted = [d for d in decs if d.accepted]
        self.assertGreaterEqual(len(accepted) / len(decs), 0.90)
        self.assertTrue(all(abs(d.error_bpm) <= 1.0 for d in accepted))

        # 5 s mean-grouped guard still rejects a real +16 BPM burst.
        ts = [float(t) for t in range(0, 61)]
        ys = [70.0 + _bump(t, 30.0, 10.0, 16.0) for t in ts]
        g = v3.evaluate_ref_guard(ts, ys, 20.0, 40.0, pre_s=0.0, post_s=0.0, group_bin_s=5.0)
        self.assertFalse(g.ok)
        bt, bb = v3.group_strap_means(ts, ys, 20.0, 40.0, bin_s=5.0)
        self.assertEqual(len(bt), 4)
        self.assertGreater(max(bb) - min(bb), 6.0)

    def test_05_narrowband_motion_9_and_14_rejection(self) -> None:
        for label, fwhm in (("motion_14", 14.0), ("motion_9", 9.0)):
            accepted = 0
            for s in range(9100, 9200):
                wave = _ar2_narrowband_noise(s, fwhm, n=600, fs_hz=30.0)
                cam = v3.estimate_camera_window(
                    wave, 0.0, half_mass_density_min=v3.HALF_MASS_DENSITY_ENBW
                )
                if cam.spectral_ok and cam.half_spectral_ok and cam.tight_half_gate_ok:
                    accepted += 1
            self.assertLessEqual(accepted, 2, f"{label} accepted={accepted}/100")

    def test_06_strict_input_validation_and_order_invariance(self) -> None:
        # 1. >8 s hole in middle refused.
        self.assertFalse(
            v3.hann_matched_reference([9.0, 12.0, 22.0, 25.0], [72.0] * 4, 0.0, 20.0, 7.0).ok
        )
        # 2. Duplicate timestamp is not a third reading; conflicting BPM fails closed.
        self.assertFalse(
            v3.hann_matched_reference([14.0, 20.0, 20.0], [72.0] * 3, 0.0, 20.0, 7.0).ok
        )
        self.assertFalse(
            v3.hann_matched_reference(
                [10.0, 15.0, 15.0, 20.0, 25.0],
                [72.0, 72.0, 88.0, 72.0, 72.0],
                0.0,
                20.0,
                7.0,
            ).ok
        )
        ok_dedup = v3.hann_matched_reference(
            [10.0, 15.0, 15.0, 20.0, 25.0],
            [72.0, 72.0, 72.0, 72.0, 72.0],
            0.0,
            20.0,
            7.0,
        )
        self.assertTrue(ok_dedup.ok)
        self.assertEqual(ok_dedup.sample_count, 4)

        # 3. Early call before shifted Watch window ends refused.
        self.assertFalse(
            v3.hann_matched_reference([9.0, 14.0, 19.0], [72.0] * 3, 0.0, 20.0, 7.0).ok
        )
        self.assertFalse(
            v3.hann_matched_reference(
                [9.0, 14.0, 19.0, 24.0, 28.0], [72.0] * 5, 0.0, 20.0, 7.0, now_s=26.9
            ).ok
        )
        self.assertTrue(
            v3.hann_matched_reference(
                [9.0, 14.0, 19.0, 24.0, 28.0], [72.0] * 5, 0.0, 20.0, 7.0, now_s=27.0
            ).ok
        )

        # 4. Mismatched lengths, bools, and non-finite inputs fail closed.
        self.assertTrue(v3.clean_reference_series([1.0, 2.0], [70.0]).invalid_global)
        self.assertTrue(v3.clean_reference_series([1.0, math.nan], [70.0, 71.0]).invalid_global)
        self.assertTrue(v3.clean_reference_series([True, 2.0], [70.0, 71.0]).invalid_global)
        for bad_val in (math.nan, math.inf, -math.inf):
            sig, rt, rb = _synthesize_case(lambda t: 72.0, 7.0)
            k = next(i for i, t in enumerate(rt) if t > 44.0)
            rb[k] = bad_val
            for pid in ("P6_hann_prior7p0_gate2p5_dual", "P7_hann_benchcal_legacy"):
                d = self._eval_v3(sig, rt, rb, 30.0, policy_id=pid, tau_bench_cal=7.0)
                self.assertFalse(d.accepted, (pid, bad_val, d))
                self.assertTrue(d.ref_bpm is None or math.isfinite(d.ref_bpm))

        # 5. Non-finite sample in camera signal fails closed.
        sig_bad, rt, rb = _synthesize_case(lambda t: 72.0, 7.0)
        sig_bad[1000] = math.nan
        cam_bad = v3.estimate_camera_window(sig_bad, 30.0, half_mass_density_min=v3.HALF_MASS_DENSITY_ENBW)
        self.assertFalse(cam_bad.spectral_ok)
        self.assertFalse(cam_bad.tight_half_gate_ok)

        # 6. Order of delivery (late reading / adjacent swaps) produces 0 silent changes.
        sig_b, rt_b, rb_b = _synthesize_case(
            lambda t: 72.0 + _bump(t, 40.0, 12.0, 14.0), 7.0
        )
        baseline = [
            self._eval_v3(sig_b, rt_b, rb_b, float(ws), ref_source="apple_watch_workout")
            for ws in range(15, 56, 2)
        ]
        rows = list(zip(rt_b, rb_b))
        for k in range(0, len(rows) - 1, 3):
            swapped = rows[:k] + [rows[k + 1], rows[k]] + rows[k + 2:]
            st, sb = [p[0] for p in swapped], [p[1] for p in swapped]
            got = [
                self._eval_v3(sig_b, st, sb, float(ws), ref_source="apple_watch_workout")
                for ws in range(15, 56, 2)
            ]
            self.assertEqual(got, baseline)


class TestMacRefSourceAndComparisonIntegration(unittest.TestCase):
    def test_explicit_ref_source_mapping_and_fail_closed_defaults(self) -> None:
        self.assertEqual(
            v3.normalize_mac_ref_source("apple_watch_workout"),
            ("apple_watch_workout", "watch_workout"),
        )
        self.assertEqual(
            v3.normalize_mac_ref_source("ble_chest_strap"),
            ("ble_chest_strap", "chest_strap"),
        )
        self.assertEqual(
            v3.normalize_mac_ref_source("unknown_legacy"),
            ("unknown_legacy", "unknown"),
        )
        for legacy in (None, "", "Relay", "CSV", "Shortcut", "BLE", TYPED, "typed"):
            self.assertEqual(
                v3.normalize_mac_ref_source(legacy),
                ("unknown_legacy", "unknown"),
                f"Expected fail-closed unknown_legacy for {legacy!r}",
            )
        for bad in ("invalid_device", "garmin_guess", 42):
            with self.assertRaises(ValueError):
                v3.normalize_mac_ref_source(bad)  # type: ignore[arg-type]

    def _build_10hz_session(
        self,
        hr_fn,
        lag_s: float,
        *,
        strap: bool = False,
        ref_source: str | None = None,
        include_signal: bool = True,
        starts: range = range(0, 41, 2),
    ):
        sig10, rt, rb = _synthesize_case(
            hr_fn, lag_s, duration_s=80.0, fs_hz=10.0, strap=strap
        )
        sess = Session(comparison.CAMERAS[0], include_signal=include_signal, ref_source=ref_source)
        for ws in starts:
            idx0 = int(round(ws * 10.0))
            seg = sig10[idx0:idx0 + 200]
            if include_signal:
                cam_bpm = v3.estimate_camera_window_10hz(seg, float(ws)).bpm_full
                bpm_val = cam_bpm if cam_bpm is not None else hr_fn(ws + 10.0)
            else:
                bpm_val = hr_fn(ws + 10.0)
            res = {
                "window_start": float(ws),
                "window_end": float(ws + 20.0),
                "window_seconds": 20,
                "status": "accepted",
                "bpm": round(bpm_val, 3),
                "quality": 0.31,
            }
            if include_signal:
                res["green_ac"] = seg
            sess.append(res, START_UTC)
        ref_samples_abs = [(START_UTC + t, b) for t, b in zip(rt, rb)]
        return sess, ref_samples_abs, list(zip(rt, rb))

    def test_snapshot_backward_compatibility_and_opted_in_lag_alignment(self) -> None:
        sess, ref_abs, _ = self._build_10hz_session(lambda t: 72.0, 7.0)
        # 1. Default legacy snapshot omits lag_alignment_v3 (100% backward compatible).
        raw_legacy = comparison.snapshot(sess)
        parsed_legacy = json.loads(raw_legacy)
        self.assertNotIn("lag_alignment_v3", parsed_legacy)

        # 2. Opting in via include_lag_alignment=True embeds allowlisted relative-time block.
        raw_v3 = comparison.snapshot(
            sess,
            research=True,
            ref_source="apple_watch_workout",
            ref_samples=ref_abs,
            include_lag_alignment=True,
        )
        for secret in (str(int(START_UTC)), "2027-", "NaN", "Infinity"):
            self.assertNotIn(secret, raw_v3)
        parsed_v3 = json.loads(raw_v3)
        block = parsed_v3["lag_alignment_v3"]
        self.assertEqual(block["version"], "v3")
        self.assertEqual(block["ref_source"], "apple_watch_workout")
        self.assertEqual(block["core_ref_source"], "watch_workout")
        self.assertEqual(block["tau_hat_s"], 7.0)
        self.assertTrue(block["provisional"])
        self.assertGreater(block["accepted_pairs"], 15)
        self.assertLess(block["mae_bpm"], 0.5)
        self.assertTrue(all(p["camera_spectral_verified"] for p in block["pairs"]))
        self.assertTrue(all(p["provisional"] is True for p in block["pairs"]))

        # 3. Session.reset() clears ref_source cleanly.
        sess_tagged = Session(comparison.CAMERAS[0], ref_source="ble_chest_strap")
        self.assertEqual(sess_tagged.ref_source, "ble_chest_strap")
        sess_tagged.reset()
        self.assertIsNone(sess_tagged.ref_source)

    def test_10hz_trace_pairing_guided_breathing_strap_rest_and_legacy_dict(self) -> None:
        # Clean steady session on parsed legacy Trace JSON defaults fail-closed to unknown_legacy.
        sess_steady, _, ref_rel = self._build_10hz_session(lambda t: 74.0, 7.0)
        parsed_legacy = json.loads(comparison.snapshot(sess_steady))
        summary_legacy = comparison.align_trace_v3(parsed_legacy, ref_samples=ref_rel)
        self.assertEqual(summary_legacy.ref_source, "unknown_legacy")
        self.assertEqual(summary_legacy.core_ref_source, "unknown")
        self.assertGreater(summary_legacy.accepted_pairs, 15)
        self.assertLess(summary_legacy.mae_bpm, 0.5)

        # Guided breathing on 10 Hz green_ac_10hz is rejected by 3-segment gate.
        sess_gb, ref_gb_abs, _ = self._build_10hz_session(
            lambda t: 72.0 + 6.0 * math.cos(TWO_PI * (t - 40.0) / 17.5),
            8.0,
            starts=range(20, 45, 2),
        )
        summary_gb = comparison.align_trace_v3(
            sess_gb, ref_source="apple_watch_workout", ref_samples=ref_gb_abs
        )
        self.assertEqual(summary_gb.accepted_pairs, 0)

        # Narrowband motion 10 Hz waveform is rejected by local SNR / 4-quarter coherence.
        motion_sess = Session(comparison.CAMERAS[0], include_signal=True)
        motion_wave = _ar2_narrowband_noise(9201, 9.0, n=200, fs_hz=10.0)
        motion_sess.append(
            {
                "window_start": 0.0,
                "window_end": 20.0,
                "window_seconds": 20,
                "status": "accepted",
                "bpm": 72.0,
                "quality": 0.25,
                "green_ac": motion_wave,
            },
            START_UTC,
        )
        ref_flat = [(START_UTC + t, 72.0) for t in range(0, 40, 5)]
        summary_motion = comparison.align_trace_v3(
            motion_sess, ref_source="apple_watch_workout", ref_samples=ref_flat
        )
        self.assertEqual(summary_motion.accepted_pairs, 0)

        # Chest strap at rest (1 Hz HRV) achieves high yield with tau_hat=0.0 s.
        sess_strap, ref_strap_abs, _ = self._build_10hz_session(
            lambda t: 70.0 + 3.0 * math.sin(TWO_PI * 0.2 * t) + math.sin(TWO_PI * 0.1 * t),
            0.0,
            strap=True,
            ref_source="ble_chest_strap",
            starts=range(10, 45, 2),
        )
        summary_strap = comparison.align_trace_v3(sess_strap, ref_samples=ref_strap_abs)
        self.assertEqual(summary_strap.ref_source, "ble_chest_strap")
        self.assertEqual(summary_strap.tau_hat_s, 0.0)
        self.assertGreaterEqual(summary_strap.accepted_pairs / summary_strap.evaluated_windows, 0.90)
        self.assertLess(summary_strap.mae_bpm, 0.5)

    def test_bpm_only_fallback_and_typed_exclusion(self) -> None:
        # Session without green_ac_10hz (include_signal=False): BPM-only fallback + v3 ref guards.
        sess = Session(comparison.CAMERAS[1], include_signal=False)
        for ws in range(0, 35):
            sess.append(
                {
                    "window_start": float(ws),
                    "window_end": float(ws + 20.0),
                    "window_seconds": 20,
                    "status": "accepted",
                    "bpm": 72.0,
                    "quality": 0.3,
                },
                START_UTC,
            )
            # Pair Relay Watch samples every 5 s, and a conflicting-BPM TYPED entry elsewhere.
            if ws % 5 == 0:
                sess.pair(START_UTC + ws + 19.5, 72.0, "Relay", received=START_UTC + ws + 20.0)
            elif ws == 12:
                sess.pair(START_UTC + ws + 19.5, 110.0, TYPED)

        # Manual TYPED sample (110 BPM) must be excluded from Hann reference series!
        summary = comparison.align_trace_v3(sess, ref_source="apple_watch_workout")
        self.assertGreater(summary.accepted_pairs, 5)
        self.assertLess(summary.mae_bpm, 0.1)
        self.assertTrue(all(not d.camera_spectral_verified for d in summary.decisions if d.accepted))

        # Ramp under unknown_legacy fails closed even without green_ac_10hz.
        sess_ramp, ref_ramp_abs, _ = self._build_10hz_session(
            lambda t: 70.0 + 0.24 * t, 0.0, include_signal=False, starts=range(0, 41)
        )
        summary_ramp = comparison.align_trace_v3(
            sess_ramp, ref_source="unknown_legacy", ref_samples=ref_ramp_abs
        )
        self.assertEqual(summary_ramp.accepted_pairs, 0)

    def test_early_and_masked_provisional_windows_strictly_excluded(self) -> None:
        sig10, rt, rb = _synthesize_case(lambda t: 75.0, 7.0, duration_s=70.0, fs_hz=10.0)
        sess = Session(comparison.CAMERAS[0], include_signal=True)

        # 1. Early 10 s provisional window (from short_window_pos.py)
        sess.append(
            {
                "window_start": 0.0,
                "window_end": 10.0,
                "window_seconds": 10,
                "status": "accepted",
                "bpm": 75.0,
                "quality": 0.4,
                "early": True,
                "masked": False,
                "provisional": True,
            },
            START_UTC,
        )
        # 2. Early 12 s provisional window
        sess.append(
            {
                "window_start": 0.0,
                "window_end": 12.0,
                "window_seconds": 12,
                "status": "accepted",
                "bpm": 75.0,
                "quality": 0.4,
                "early": True,
                "masked": False,
                "provisional": True,
            },
            START_UTC,
        )
        # 3. Bridged 20 s masked provisional window (5 s confirmed disturbance mask)
        sess.append(
            {
                "window_start": 0.0,
                "window_end": 20.0,
                "window_seconds": 20,
                "status": "accepted",
                "bpm": 75.0,
                "quality": 0.4,
                "early": False,
                "masked": True,
                "provisional": True,
                "green_ac": sig10[0:200],
            },
            START_UTC,
        )
        # 4. Generic provisional 20 s window
        sess.append(
            {
                "window_start": 1.0,
                "window_end": 21.0,
                "window_seconds": 20,
                "status": "accepted",
                "bpm": 75.0,
                "quality": 0.4,
                "early": False,
                "masked": False,
                "provisional": True,
                "green_ac": sig10[10:210],
            },
            START_UTC,
        )
        # 5. Full unmasked 20 s windows (eligible for pairing & alignment)
        for ws in (2, 4, 6):
            sess.append(
                {
                    "window_start": float(ws),
                    "window_end": float(ws + 20.0),
                    "window_seconds": 20,
                    "status": "accepted",
                    "bpm": 75.0,
                    "quality": 0.4,
                    "early": False,
                    "masked": False,
                    "provisional": False,
                    "green_ac": sig10[ws * 10:ws * 10 + 200],
                },
                START_UTC,
            )

        # Session.pair() strictly rejects all 4 early/masked/provisional windows.
        for stamp_rel in (9.5, 11.5, 19.5, 20.5):
            self.assertEqual(
                sess.pair(START_UTC + stamp_rel, 75.0, "Relay"),
                "Early provisional window",
            )
        self.assertEqual(sess.early_usable, 4)
        self.assertEqual(sess.usable, 3)

        # align_trace_v3() on Session AND exported Trace JSON strictly excludes all 4.
        ref_abs = [(START_UTC + t, b) for t, b in zip(rt, rb)]
        ref_rel = list(zip(rt, rb))
        summary_sess = comparison.align_trace_v3(
            sess, ref_source="apple_watch_workout", ref_samples=ref_abs
        )
        self.assertEqual(summary_sess.excluded_early_provisional, 4)
        self.assertEqual(summary_sess.reject_reason_counts.get("early_provisional_excluded"), 4)
        self.assertEqual(summary_sess.accepted_pairs, 3)
        self.assertEqual([d.start_s for d in summary_sess.decisions if d.accepted], [2.0, 4.0, 6.0])

        parsed_trace = json.loads(comparison.snapshot(sess, public=True))
        summary_trace = comparison.align_trace_v3(
            parsed_trace, ref_source="apple_watch_workout", ref_samples=ref_rel
        )
        self.assertEqual(summary_trace.excluded_early_provisional, 4)
        self.assertEqual(summary_trace.accepted_pairs, 3)
        self.assertEqual([d.start_s for d in summary_trace.decisions if d.accepted], [2.0, 4.0, 6.0])

    def test_align_trace_v3_rejects_new_identity_epoch_after_seat_swap(self) -> None:
        """Regression test for re-audit condition X8: never pair a second person against person A's Watch."""
        # Raw trace dict with epoch 1 (72 BPM) then epoch 3 (108 BPM) against 72 BPM Watch.
        windows = [
            {
                "start_s": float(a),
                "end_s": float(a + 20.0),
                "window_seconds": 20,
                "status": "accepted",
                "early": False,
                "masked": False,
                "provisional": False,
                "camera_bpm": 72.0,
                "green_ac_10hz": None,
                "identity_epoch": 1,
            }
            for a in range(0, 30)
        ] + [
            {
                "start_s": float(a),
                "end_s": float(a + 20.0),
                "window_seconds": 20,
                "status": "accepted",
                "early": False,
                "masked": False,
                "provisional": False,
                "camera_bpm": 108.0,
                "green_ac_10hz": None,
                "identity_epoch": 3,
            }
            for a in range(55, 85)
        ]
        ref_rel = [(float(t), 72.0) for t in range(0, 120, 5)]
        summary = comparison.align_trace_v3(
            {"windows": windows}, ref_source="apple_watch_workout", ref_samples=ref_rel
        )
        self.assertGreater(summary.accepted_pairs, 0)
        self.assertEqual(summary.reject_reason_counts.get("new_identity_epoch"), 30)
        self.assertFalse(any(d.accepted and d.camera_bpm == 108.0 for d in summary.decisions))
        self.assertLessEqual(summary.mae_bpm or 0.0, 1.0)

        # Session object carries identity_epoch into align_trace_v3 too.
        sess = Session("Mac webcam", True, ref_source="apple_watch_workout")
        for w in windows:
            sess.append(
                {
                    "window_start": w["start_s"],
                    "window_end": w["end_s"],
                    "window_seconds": 20,
                    "status": "accepted",
                    "bpm": w["camera_bpm"],
                    "early": False,
                    "masked": False,
                    "provisional": False,
                },
                START_UTC,
                identity_epoch=w["identity_epoch"],
            )
        ref_abs = [(START_UTC + t, b) for t, b in ref_rel]
        summary_sess = comparison.align_trace_v3(
            sess, ref_source="apple_watch_workout", ref_samples=ref_abs
        )
        self.assertEqual(summary_sess.reject_reason_counts.get("new_identity_epoch"), 30)
        self.assertFalse(any(d.accepted and d.camera_bpm == 108.0 for d in summary_sess.decisions))


if __name__ == "__main__":
    unittest.main()
