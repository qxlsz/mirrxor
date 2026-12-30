"""Focused regression tests for the production smoothed log-ratio AWB step guard.

Verifies `macpulse.features.detect_awb_step` (`awb_coherent_v2_dual`) integrated
into `macpulse.features.resample`:
- 0% FAR on periodic AWB hunting with per-ROI drift (square, ramped, wideband, VFR)
- Single-step, convergence-ramp, and edge-margin AWB rejection
- 0% false abstention on noisy clean pulse streams (sigma = 0.65-1.50), VFR low-SNR
  clean streams, slow flushing / ambient ramps, single-ROI glitches, and existing
  clean synthetic fixtures
- Fail-closed NaN/Inf interaction with zero RuntimeWarnings
- Clean SessionQualityTracker + Trace export + ExactIncrementalSession + Erase
  accounting of AWB-withheld windows
- Sub-1 ms per-window single-threaded CPU overhead and Build.command wiring

Uses deterministic synthetic RGB streams, runtime-only synthetic ranker fixtures,
and offscreen Qt only. Never accesses cameras, private weights, or networks.
"""
from __future__ import annotations

import gc
import json
import os
from pathlib import Path
import tempfile
from time import perf_counter_ns
import unittest
from unittest.mock import Mock, patch
import warnings

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox, QDialog

from macpulse import features as signal
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import load_synthetic_weights, write_synthetic_model_pair
from macpulse.verify import FixedFace, synthetic_frames
from . import app as app_mod, charts, native, profile_ui
from .app import Dashboard
from .camera_status import CameraStatusController, make_host_environment
from .comparison import CAMERAS, REASONS, snapshot
from .session import Session
from .session_quality import (
    QUALITY_ABSTENTION_CAUSES,
    QualityCategory,
    SessionQualityTracker,
    classify_decoder_status,
)
from .test_app import _SyntheticProcess

REPO_ROOT = Path(__file__).resolve().parents[1]


def _skin_rgb(
    rng: np.random.Generator,
    times: np.ndarray,
    bpm: float | None,
    *,
    pulse_scale: float = 0.70,
    noise_sigma: float = 0.45,
    roi_drift_amp: float = 3.0,
) -> np.ndarray:
    """Synthetic 3-ROI skin RGB stream with optional pulse and per-ROI slow drift."""
    t_len = len(times)
    base = np.array([165.0, 122.0, 95.0], dtype=np.float64)
    rgb = np.broadcast_to(base, (t_len, 3, 3)).copy()
    if roi_drift_amp > 0.0:
        for roi in range(3):
            freq = float(rng.uniform(0.03, 0.14))
            phase = float(rng.uniform(0.0, 2.0 * np.pi))
            drift = roi_drift_amp * np.sin(2.0 * np.pi * freq * times + phase)
            rgb[:, roi, :] += drift[:, None] * np.array([0.85, 1.0, 0.75])
    if bpm is not None and pulse_scale > 0.0:
        phi = float(rng.uniform(0.0, 2.0 * np.pi))
        wave = np.sin(2.0 * np.pi * (bpm / 60.0) * times + phi)
        rgb += wave[:, None, None] * (pulse_scale * np.array([0.14, 0.65, 0.10]))
    if noise_sigma > 0.0:
        rgb += rng.normal(0.0, noise_sigma, size=rgb.shape)
    return np.clip(rgb, 1.0, 255.0)


def _trapezoid_wave(times: np.ndarray, freq_hz: float, phi: float, ramp_s: float) -> np.ndarray:
    """Periodic [-1, +1] square or trapezoid wave with linear transitions of duration ramp_s."""
    if ramp_s <= 1e-6:
        return np.where(np.sin(2.0 * np.pi * freq_hz * times + phi) >= 0.0, 1.0, -1.0)
    u = (freq_hz * times + phi / (2.0 * np.pi)) % 1.0
    tr = min(0.24, ramp_s * freq_hz)
    out = np.empty_like(u)
    m1 = u < tr
    m2 = (u >= tr) & (u < 0.5)
    m3 = (u >= 0.5) & (u < 0.5 + tr)
    m4 = u >= 0.5 + tr
    out[m1] = -1.0 + 2.0 * (u[m1] / tr)
    out[m2] = 1.0
    out[m3] = 1.0 - 2.0 * ((u[m3] - 0.5) / tr)
    out[m4] = -1.0
    return out


def _apply_periodic_hunting(
    rgb: np.ndarray, times: np.ndarray, hunt_hz: float, mag: float, phi: float, ramp_s: float
) -> np.ndarray:
    wave = _trapezoid_wave(times, hunt_hz, phi, ramp_s)
    gain = np.column_stack([1.0 + mag * wave, np.ones_like(wave), 1.0 - mag * wave])
    return np.clip(rgb * gain[:, None, :], 1.0, 255.0)


def _apply_step(
    rgb: np.ndarray,
    times: np.ndarray,
    t_step: float,
    ramp_s: float,
    factor: np.ndarray,
) -> np.ndarray:
    if ramp_s <= 1e-6:
        alpha = (times >= t_step).astype(np.float64)
    else:
        alpha = np.clip((times - t_step) / ramp_s, 0.0, 1.0)
    gain = 1.0 + alpha[:, None] * (factor[None, :] - 1.0)
    return np.clip(rgb * gain[:, None, :], 1.0, 255.0)


def _vfr_times(rng: np.random.Generator, duration: float = 20.0) -> np.ndarray:
    """Strictly monotonic 18-30 fps variable-frame-rate timestamps spanning [0, duration)."""
    stamps = [0.0]
    t = 0.0
    while t < duration:
        fps = float(rng.uniform(18.0, 30.0))
        dt = 1.0 / fps + float(rng.normal(0.0, 0.002))
        dt = max(1.0 / 35.0, min(0.09, dt))
        t += dt
        if t < duration:
            stamps.append(t)
    return np.asarray(stamps, dtype=np.float64)


class AwbStepGuardTests(unittest.TestCase):
    """Regression suite for production `macpulse.features.detect_awb_step`."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_ramp_cancellation_invariants_and_zero_false_abstention_on_clean_and_flushing(self) -> None:
        # 1. Exact zero on arbitrary linear ramps, full preservation of pure steps.
        t = np.arange(600, dtype=np.float64)
        linear_m = np.broadcast_to((0.004 * t)[:, None, None], (600, 4, 3)).copy()
        for w in (6, 10):
            cs = np.vstack([np.zeros((1, 4, 3)), np.cumsum(linear_m, axis=0)])
            box = (cs[w:] - cs[:-w]) / float(w)
            excess = signal._ramp_cancelled_step_3d(box, w)
            np.testing.assert_allclose(excess, 0.0, atol=1e-12)

        step_arr = np.where(t >= 300, 0.08, 0.0)[:, None, None] * np.ones((1, 4, 3))
        for w in (6, 10):
            cs = np.vstack([np.zeros((1, 4, 3)), np.cumsum(step_arr, axis=0)])
            box = (cs[w:] - cs[:-w]) / float(w)
            excess = signal._ramp_cancelled_step_3d(box, w)
            self.assertAlmostEqual(float(excess.max()), 0.08, places=10)

        # 2. 0% false abstention on noisy clean pulse streams (sigma = 0.65-1.50) + VFR low-SNR.
        t30 = np.arange(600, dtype=np.float64) / 30.0
        for sigma in (0.65, 0.85, 1.00, 1.50):
            for seed in range(25):
                rng = np.random.default_rng(10_000 + int(sigma * 100) * 100 + seed)
                bpm = 54.0 + (seed % 6) * 18.0
                rgb = _skin_rgb(rng, t30, bpm, pulse_scale=0.65, noise_sigma=sigma, roi_drift_amp=2.5)
                flags: set[str] = set()
                out = signal.resample(t30, rgb, flags)
                self.assertIsNotNone(out, f"False abstention at sigma={sigma}, seed={seed}: {flags}")
                self.assertEqual(flags, set())

        # VFR 18-30 fps low-SNR clean pulse (Item 394 b1 regime: sigma=0.65).
        for seed in range(30):
            rng = np.random.default_rng(20_000 + seed)
            tv = _vfr_times(rng)
            bpm = 54.0 + (seed % 6) * 18.0
            rgb = _skin_rgb(rng, tv, bpm, pulse_scale=0.45, noise_sigma=0.65, roi_drift_amp=2.5)
            flags = set()
            out = signal.resample(tv, rgb, flags)
            self.assertIsNotNone(out, f"False abstention on VFR low-SNR seed={seed}: {flags}")
            self.assertEqual(flags, set())

        # 3. 0% false abstention on slow genuine flushing / perfusion and fast ambient raised-cosine ramps.
        for seed in range(20):
            rng = np.random.default_rng(30_000 + seed)
            bpm = 60.0 + (seed % 5) * 15.0
            # Slow 20-second linear/sinusoidal flushing drift (+6% to +12% R/G/B).
            rgb_slow = _skin_rgb(rng, t30, bpm, pulse_scale=0.70, noise_sigma=0.40, roi_drift_amp=2.0)
            amp_r = float(rng.uniform(0.06, 0.12))
            amp_g = float(rng.uniform(0.02, 0.05))
            amp_b = float(rng.uniform(-0.04, 0.04))
            trend = np.column_stack([
                1.0 + amp_r * (t30 / 20.0),
                1.0 + amp_g * np.sin(np.pi * t30 / 20.0),
                1.0 + amp_b * (t30 / 20.0),
            ])
            rgb_slow = np.clip(rgb_slow * trend[:, None, :], 1.0, 255.0)
            flags = set()
            self.assertIsNotNone(signal.resample(t30, rgb_slow, flags), f"Slow flush false trigger seed={seed}: {flags}")

            # 1.8 s raised-cosine ambient ramp (+10% R/B color-temp shift).
            rgb_fast = _skin_rgb(rng, t30, bpm, pulse_scale=0.70, noise_sigma=0.40, roi_drift_amp=2.0)
            t0 = float(rng.uniform(4.0, 14.0))
            u = np.clip((t30 - t0) / 1.8, 0.0, 1.0)
            rc = 0.5 * (1.0 - np.cos(np.pi * u))
            gain = np.column_stack([1.0 + 0.08 * rc, 1.0 + 0.03 * rc, 1.0 - 0.06 * rc])
            rgb_fast = np.clip(rgb_fast * gain[:, None, :], 1.0, 255.0)
            flags = set()
            self.assertIsNotNone(signal.resample(t30, rgb_fast, flags), f"Fast ramp false trigger seed={seed}: {flags}")

        # 4. 0% false abstention on single-ROI glitches (multi-ROI coherence immunity).
        for seed in range(20):
            rng = np.random.default_rng(40_000 + seed)
            rgb = _skin_rgb(rng, t30, 78.0, pulse_scale=0.75, noise_sigma=0.35, roi_drift_amp=2.0)
            roi_idx = seed % 3
            rgb[300:, roi_idx, 0] = np.clip(rgb[300:, roi_idx, 0] * 1.15, 1.0, 255.0)
            rgb[300:, roi_idx, 2] = np.clip(rgb[300:, roi_idx, 2] * 0.85, 1.0, 255.0)
            flags = set()
            self.assertIsNotNone(signal.resample(t30, rgb, flags), f"Single-ROI glitch false trigger seed={seed}: {flags}")

    def test_zero_far_on_periodic_awb_hunting_and_single_steps(self) -> None:
        t30 = np.arange(600, dtype=np.float64) / 30.0
        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights, include_signal=True)
            self.addCleanup(dec.close)

            # 1. Periodic AWB hunting with per-ROI drift across 4 families (square, ramped, wideband, VFR).
            hunting_total = 0
            hunting_false_accepts = 0
            hunting_awb_flagged = 0
            for family in ("b4_square", "ramped", "wideband", "vfr"):
                for seed in range(15):
                    hunting_total += 1
                    fam_id = ("b4_square", "ramped", "wideband", "vfr").index(family)
                    rng = np.random.default_rng(50_000 + 1_000 * fam_id + seed)
                    ts = _vfr_times(rng) if family == "vfr" else t30
                    rgb = _skin_rgb(rng, ts, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0)
                    if family == "b4_square":
                        hunt_hz = float(rng.uniform(1.15, 1.75))
                        mag = float(rng.uniform(0.025, 0.055))
                        ramp_s = 0.0
                    elif family == "ramped":
                        hunt_hz = float(rng.uniform(1.00, 1.80))
                        mag = float(rng.uniform(0.025, 0.060))
                        ramp_s = float(rng.uniform(2.0 / 30.0, 4.0 / 30.0))
                    elif family == "wideband":
                        hunt_hz = float(rng.uniform(0.75, 1.15) if seed % 2 == 0 else rng.uniform(1.75, 2.30))
                        mag = float(rng.uniform(0.025, 0.060))
                        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
                    else:
                        hunt_hz = float(rng.uniform(1.05, 1.80))
                        mag = float(rng.uniform(0.030, 0.060))
                        ramp_s = float(rng.uniform(0.0, 3.0 / 30.0))
                    phi = float(rng.uniform(0.0, 2.0 * np.pi))
                    rgb = _apply_periodic_hunting(rgb, ts, hunt_hz, mag, phi, ramp_s)

                    dec.batch.clear()
                    dec.batch.extend((float(t), rgb[i], set()) for i, t in enumerate(ts))
                    dec._evaluate(0.0)
                    r = dec.reading
                    if r["bpm"] is not None:
                        hunting_false_accepts += 1
                    if "awb_step" in r["status"].split("+"):
                        hunting_awb_flagged += 1
                    self.assertIsNone(r["bpm"], f"False accept on {family} seed={seed}: {r}")
                    self.assertIn("awb_step", r["status"].split("+"))
                    self.assertNotIn("green_ac", r)
                    serialized = json.dumps(r, allow_nan=False)
                    self.assertNotIn("NaN", serialized)

            self.assertEqual(hunting_total, 60)
            self.assertEqual(hunting_false_accepts, 0)
            self.assertEqual(hunting_awb_flagged, 60)

            # 2. Dual-scale advantage: 0.40-0.60 s 6% R/B AWB convergence ramps caught 100%.
            for seed in range(15):
                rng = np.random.default_rng(60_000 + seed)
                rgb = _skin_rgb(rng, t30, 72.0, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.5)
                t_step = float(rng.uniform(4.0, 15.0))
                ramp_s = float(rng.uniform(0.40, 0.60))
                sign = 1.0 if seed % 2 == 0 else -1.0
                rgb = _apply_step(rgb, t30, t_step, ramp_s, np.array([1.0 + sign * 0.06, 1.0, 1.0 - sign * 0.06]))
                flags: set[str] = set()
                self.assertIsNone(signal.resample(t30, rgb, flags))
                self.assertEqual(flags, {"awb_step"})

            # 3. Outer edge-margin AWB steps (W_edge=3 coverage at [0.13..0.20 s] and [19.80..19.87 s]).
            for seed, t_edge in enumerate((0.15, 19.85)):
                rng = np.random.default_rng(70_000 + seed)
                rgb = _skin_rgb(rng, t30, 84.0, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.0)
                rgb = _apply_step(rgb, t30, t_edge, 0.0, np.array([1.08, 1.0, 0.92]))
                flags = set()
                self.assertIsNone(signal.resample(t30, rgb, flags))
                self.assertEqual(flags, {"awb_step"})

            # 4. Existing clean synthetic_frames fixtures remain 100% accepted with accurate BPM.
            for bpm in (60, 72, 90, 120):
                dec.reset()
                dec.detector = FixedFace()
                res = None
                for i, frame in enumerate(synthetic_frames(bpm)):
                    res = dec.push(frame, i / 30.0)
                self.assertIsNotNone(res)
                self.assertEqual(res["status"], "accepted")
                self.assertEqual(res["bpm"], float(bpm))

    def test_nan_inf_and_clamped_input_fail_closed_without_warnings(self) -> None:
        t30 = np.arange(600, dtype=np.float64) / 30.0
        rng = np.random.default_rng(80_001)
        clean_rgb = _skin_rgb(rng, t30, 90.0, pulse_scale=0.70, noise_sigma=0.35, roi_drift_amp=2.0)

        with warnings.catch_warnings(record=True) as warned:
            warnings.simplefilter("always")
            # Direct detect_awb_step fails closed on NaN/+Inf/-Inf and malformed shapes.
            for bad_val in (np.nan, np.inf, -np.inf):
                bad_rgb = clean_rgb.copy()
                bad_rgb[300, 1, 1] = bad_val
                self.assertTrue(signal.detect_awb_step(bad_rgb))
            self.assertTrue(signal.detect_awb_step(np.zeros((600, 3), dtype=np.float64)))

            # resample() intercepts non-finite timestamps with non_finite_input before AWB/gap checks.
            for bad_t in (np.nan, np.inf, -np.inf):
                bad_times = t30.copy()
                bad_times[120] = bad_t
                flags: set[str] = set()
                self.assertIsNone(signal.resample(bad_times, clean_rgb, flags))
                self.assertIn("non_finite_input", flags)

            # Non-positive finite RGB values clamp cleanly to 1.0 without RuntimeWarnings.
            dark_rgb = np.zeros((600, 3, 3), dtype=np.float64)
            self.assertFalse(signal.detect_awb_step(dark_rgb))

        runtime_warnings = [w for w in warned if issubclass(w.category, RuntimeWarning)]
        self.assertEqual(runtime_warnings, [])

    def test_awb_withheld_windows_in_coverage_trace_incremental_stats_and_erase(self) -> None:
        # Static vocabulary checks.
        self.assertIn("awb_step", QUALITY_ABSTENTION_CAUSES)
        self.assertIn("awb_step", REASONS)
        self.assertEqual(
            classify_decoder_status("awb_step"),
            (QualityCategory.QUALITY_ABSTENTION, "awb_step"),
        )
        self.assertEqual(
            classify_decoder_status("color_jump+awb_step"),
            (QualityCategory.QUALITY_ABSTENTION, "color_jump"),
        )
        self.assertEqual(
            classify_decoder_status("awb_step+weak_peak"),
            (QualityCategory.QUALITY_ABSTENTION, "awb_step"),
        )
        self.assertTrue(profile_ui.PAUSED)

        t30 = np.arange(600, dtype=np.float64) / 30.0
        rng = np.random.default_rng(90_001)
        clean_90 = _skin_rgb(rng, t30, 90.0, pulse_scale=0.80, noise_sigma=0.25, roi_drift_amp=0.5)
        clean_72 = _skin_rgb(rng, t30, 72.0, pulse_scale=0.80, noise_sigma=0.25, roi_drift_amp=0.5)
        hunt_rgb = _apply_periodic_hunting(
            _skin_rgb(rng, t30, None, pulse_scale=0.0, noise_sigma=0.45, roi_drift_amp=3.0),
            t30,
            hunt_hz=1.45,
            mag=0.045,
            phi=0.7,
            ramp_s=2.0 / 30.0,
        )

        with tempfile.TemporaryDirectory() as tmp:
            st_path, _ = write_synthetic_model_pair(tmp)
            dec = PulseDecoder(st_path, weight_loader=load_synthetic_weights, include_signal=True)
            self.addCleanup(dec.close)

            def eval_window(start_s: float, rgb_arr: np.ndarray) -> dict:
                dec.batch.clear()
                dec.batch.extend((start_s + i / 30.0, rgb_arr[i], set()) for i in range(600))
                dec._evaluate(start_s)
                return dict(dec.reading)

            r_acc_1 = eval_window(980.0, clean_90)
            r_awb_1 = eval_window(980.4, hunt_rgb)
            r_awb_2 = eval_window(980.8, hunt_rgb)
            r_acc_2 = eval_window(981.2, clean_72)

            self.assertEqual(r_acc_1["status"], "accepted")
            self.assertEqual(r_acc_1["bpm"], 90.0)
            self.assertEqual(len(r_acc_1["green_ac"]), 200)
            self.assertEqual(r_awb_1["status"], "awb_step")
            self.assertIsNone(r_awb_1["bpm"])
            self.assertIsNone(r_awb_1["quality"])
            self.assertNotIn("green_ac", r_awb_1)
            self.assertEqual(r_awb_2["status"], "awb_step")
            self.assertEqual(r_acc_2["status"], "accepted")
            self.assertEqual(r_acc_2["bpm"], 72.0)

            clock = [1000.0]
            wall_offset = [1700000000.0]
            patches = [
                patch.object(native, "bridge", side_effect=AssertionError("native.bridge forbidden")),
                patch.object(native, "discover", Mock(return_value=[("cam-1", "Synthetic USB Cam")])),
                patch.object(native, "auth_status", Mock(return_value=native.AUTH_AUTHORIZED)),
                patch.object(native, "Camera", side_effect=AssertionError("native.Camera forbidden")),
                patch.object(app_mod, "QProcess", _SyntheticProcess),
                patch.object(profile_ui, "QProcess", _SyntheticProcess),
                patch("mac_app.lan.subprocess.run", side_effect=AssertionError("live LAN forbidden")),
                patch.object(app_mod.time, "monotonic", side_effect=lambda: clock[0]),
                patch.object(app_mod.time, "time", side_effect=lambda: wall_offset[0] + clock[0]),
                patch.object(charts.time, "monotonic", side_effect=lambda: clock[0]),
            ]
            for p in patches:
                p.start()
            self.addCleanup(lambda: [p.stop() for p in reversed(patches)])

            ui = Dashboard()
            ui.camera_status = CameraStatusController(env=make_host_environment(frozen=True))
            ui.show()
            self.app.processEvents()
            self.addCleanup(ui.close)
            ui.find()

            def opt_in(dialog):
                dialog.findChild(QComboBox).setCurrentIndex(0)
                dialog.findChild(QCheckBox).setChecked(True)
                return 1

            with patch.object(QDialog, "exec", opt_in):
                ui.trace.click()
            self.assertEqual(ui.session.camera_category, CAMERAS[0])
            self.assertTrue(ui.session.include_signal)

            ui.toggle()
            worker = ui.proc

            def pkt(t: float, reading: dict) -> bytes:
                res = dict(
                    reading,
                    progress=1.0,
                    trace=[0.2, 0.4, 0.6] if reading["status"] == "accepted" else [],
                    rois=[[0, 0, 1, 1]],
                )
                return json.dumps({"time": t, "w": 2, "h": 2, "result": res}, allow_nan=False).encode() + b"\n" + bytes(12)

            for t, reading in (
                (1000.0, r_acc_1),
                (1000.4, r_awb_1),
                (1000.8, r_awb_2),
                (1001.2, r_acc_2),
            ):
                clock[0] = t
                worker.feed(pkt(t, reading))

            sess: Session = ui.session
            base = wall_offset[0]
            self.assertEqual(sess.pair(base + 999.8, 88.0, "Relay", received=base + 1000.1), "Paired")
            self.assertEqual(sess.pair(base + 1000.2, 85.0, "Relay", received=base + 1000.5), "Camera abstained")
            self.assertEqual(sess.pair(base + 1000.6, 84.0, "Relay", received=base + 1000.9), "Camera abstained")
            self.assertEqual(sess.pair(base + 1001.0, 74.0, "Relay", received=base + 1001.3), "Paired")

            # ExactIncrementalSession stats unaffected by AWB-withheld windows: deltas +2 and -2 -> MAE=2, bias=0.
            n, mae, bias = sess.stats()
            self.assertEqual(n, 2)
            self.assertEqual(mae, 2.0)
            self.assertEqual(bias, 0.0)
            self.assertEqual(sess.usable, 2)
            self.assertEqual(len(sess.windows), 4)

            # SessionQualityTracker records the contiguous 2-window AWB-withheld episode cleanly.
            q = ui.quality_summary()
            self.assertEqual(q.quality_abstention_cause_counts.get("awb_step"), 1)
            self.assertEqual(q.quality_abstention_cause_counts.get("unknown_abstention", 0), 0)
            self.assertAlmostEqual(q.quality_abstention_cause_seconds.get("awb_step", 0.0), 0.8, places=6)

            # Trace export records allowlisted reasons=["awb_step"], strict finite JSON, green_ac_10hz=None on withheld.
            for research in (False, True):
                exported = snapshot(sess, research=research)
                parsed = json.loads(exported)
                rows = parsed["windows"]
                self.assertEqual(len(rows), 4)
                self.assertEqual(rows[0]["status"], "accepted")
                self.assertEqual(len(rows[0]["green_ac_10hz"]), 200)
                for idx in (1, 2):
                    self.assertEqual(rows[idx]["status"], "withheld")
                    self.assertEqual(rows[idx]["reasons"], ["awb_step"])
                    self.assertIsNone(rows[idx]["camera_bpm"])
                    self.assertIsNone(rows[idx]["quality"])
                    self.assertIsNone(rows[idx]["green_ac_10hz"])
                    self.assertIsNone(rows[idx]["watch"])
                self.assertEqual(rows[3]["status"], "accepted")

            # Reset/Erase clears everything cleanly.
            ui.reset()
            self.assertEqual(ui.session.windows, [])
            self.assertEqual(ui.session.pairs, [])
            self.assertEqual(ui.session.stats(), (0, None, None))
            self.assertEqual(ui.session._watch.sum_delta._partials, [])
            self.assertIsNone(ui.session.camera_category)
            self.assertFalse(ui.session.include_signal)
            self.assertEqual(ui.quality_summary(), SessionQualityTracker().summary())

    def test_sub_1ms_single_threaded_per_window_cpu_overhead(self) -> None:
        t30 = np.arange(600, dtype=np.float64) / 30.0
        rng = np.random.default_rng(95_001)
        windows = [
            _skin_rgb(rng, t30, 72.0 + (i % 5) * 12.0, pulse_scale=0.70, noise_sigma=0.65, roi_drift_amp=2.5)
            for i in range(100)
        ]
        # Warmup
        for w in windows[:10]:
            self.assertFalse(signal.detect_awb_step(w))

        gc_was_enabled = gc.isenabled()
        gc.disable()
        try:
            elapsed_ms = []
            for w in windows:
                t0 = perf_counter_ns()
                triggered = signal.detect_awb_step(w)
                elapsed_ms.append((perf_counter_ns() - t0) / 1e6)
                self.assertFalse(triggered)
        finally:
            if gc_was_enabled:
                gc.enable()

        p50 = float(np.percentile(elapsed_ms, 50))
        p95 = float(np.percentile(elapsed_ms, 95))
        self.assertLess(p50, 1.0, f"detect_awb_step p50 overhead exceeded 1.0 ms: {p50:.3f} ms (p95={p95:.3f} ms)")
        self.assertLess(p95, 2.0, f"detect_awb_step p95 overhead exceeded 2.0 ms: {p95:.3f} ms (p50={p50:.3f} ms)")

    def test_build_command_wires_awb_guard_before_soak_and_real_parity(self) -> None:
        build_lines = (REPO_ROOT / "mac_app" / "Build.command").read_text(encoding="utf-8").splitlines()
        build_text = "\n".join(build_lines)
        self.assertIn("mac_app.test_awb_guard", build_text)
        awb_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_awb_guard" in l)
        mlx_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_mlx_guardrails" in l)
        soak_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_soak" in l)
        parity_idx = next(i for i, l in enumerate(build_lines) if "mac_app.test_real_model_parity" in l)
        self.assertEqual(awb_idx, mlx_idx)
        self.assertLess(awb_idx, soak_idx)
        self.assertLess(soak_idx, parity_idx)


if __name__ == "__main__":
    unittest.main()
