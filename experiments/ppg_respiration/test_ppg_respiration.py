"""Unit and regression tests for the isolated facial rPPG respiration prototype.

Verifies:
  - Pure-stdlib protocol integrity and structural/null rejection gates
  - DSP primitives (zero-phase Butterworth bandpass, Goertzel spectrum, POS, beats)
  - Clean 8-24 bpm resting accuracy on belt-aligned fixtures
  - Whole-torso heave and symmetric shoulder shrug decoy veto (0% false-accept)
  - 0.25 Hz achromatic vs chromatic screen flicker failure & veto separation
  - Low-SNR facial pulse abstention and strict-vs-fallback decoy safety
  - Suppressed RSA diagnostics (30 fps quantization floor + AM-to-PM leakage)
  - Bradycardic beat-Nyquist cardiac-harmonic aliasing vs cross-cue veto
  - Shared sway + chromatic lighting fundamental failure boundary
  - Exact pinned determinism of `results.json` across all 3 fresh seeds
"""

from __future__ import annotations

import json
import math
import random
import unittest
from pathlib import Path

try:
    from experiments.ppg_respiration import benchmark, estimators, fixtures, protocol, signal_ops
except ImportError:
    import benchmark  # type: ignore[no-redef]
    import estimators  # type: ignore[no-redef]
    import fixtures  # type: ignore[no-redef]
    import protocol  # type: ignore[no-redef]
    import signal_ops  # type: ignore[no-redef]

BASE_DIR = Path(__file__).resolve().parent


class SignalOpsAndGateUnitTests(unittest.TestCase):
    def test_protocol_schema_and_predeclared_completeness(self) -> None:
        exported = protocol.export_predeclared_protocol()
        self.assertEqual(exported["schema"], "mirrxor-ppg-respiration-protocol/1")
        self.assertEqual(len(exported["scenario_order"]), 10)
        self.assertEqual(len(exported["candidate_estimators"]), 8)
        self.assertEqual(len(exported["hypotheses"]), 6)
        self.assertEqual(len(exported["seeds"]), 3)
        for sc in exported["scenario_order"]:
            self.assertIn(sc, exported["scenario_specs"])
            self.assertIn(sc, exported["predictions"])

    def test_bandpass_and_goertzel_recover_pure_tone(self) -> None:
        fs = 30.0
        n = 1801
        ts = [i / fs for i in range(n)]
        target_bpm = 16.5
        sig = [
            2.5
            + 0.4 * math.sin(2.0 * math.pi * (target_bpm / 60.0) * t)
            + 0.8 * math.sin(2.0 * math.pi * 1.2 * t)
            for t in ts
        ]
        bp = signal_ops.zero_phase_bandpass(sig, fs=fs, low_hz=0.10, high_hz=0.50)
        freqs, powers = signal_ops.goertzel_hann_spectrum(
            bp, fs=fs, min_hz=6.0 / 60.0, max_hz=30.0 / 60.0, step_hz=0.25 / 60.0
        )
        peak_bpm = freqs[max(range(len(powers)), key=lambda i: powers[i])] * 60.0
        self.assertAlmostEqual(peak_bpm, target_bpm, delta=0.30)

    def test_structural_and_null_inputs_rejected_honestly(self) -> None:
        ts = [i / 30.0 for i in range(1801)]
        frozen = [(180.0, 135.0, 110.0)] * len(ts)
        res_riiv = estimators.estimate_rppg_riiv(ts, frozen)
        res_cons = estimators.estimate_rppg_consensus(ts, frozen)
        self.assertIsNone(res_riiv["bpm"])
        self.assertIn("frozen_video", res_riiv["reasons"])
        self.assertIsNone(res_cons["bpm"])

        # Short window (< 55 s)
        short_ts = [i / 30.0 for i in range(600)]
        short_rgb = [(180.0 + 0.1 * math.sin(i), 135.0, 110.0) for i in range(600)]
        self.assertIn("short_window", estimators.estimate_rppg_riiv(short_ts, short_rgb)["reasons"])

        # Timestamp gap (> 0.25 s)
        gap_ts = list(ts)
        for i in range(900, len(gap_ts)):
            gap_ts[i] += 0.60
        noisy_rgb = [(180.0 + 0.2 * math.sin(0.5 * i), 135.0 + 0.2 * math.cos(0.4 * i), 110.0) for i in range(len(ts))]
        self.assertIn("timestamp_gap", estimators.estimate_rppg_riiv(gap_ts, noisy_rgb)["reasons"])

        # Non-monotonic timestamps
        bad_ts = list(ts)
        bad_ts[500] = bad_ts[499]
        self.assertIn("nonmonotonic_timestamps", estimators.estimate_rppg_riiv(bad_ts, noisy_rgb)["reasons"])

        # Dark / empty ROI
        dark = [(0.5 + 0.01 * math.sin(i), 0.5, 0.5) for i in range(len(ts))]
        self.assertIn("dark_or_empty_roi", estimators.extract_pos_cardiac(ts, dark).reasons)

    def test_clean_resting_tracks_full_8_to_24_bpm_range(self) -> None:
        for trial_idx in range(4):
            fx = fixtures.generate_trial_fixture(
                "clean_resting_8_24_bpm", trial_idx=trial_idx, seed=9001 + trial_idx * 19
            )
            row = benchmark.evaluate_trial(fx)
            ref = fx.belt_reference_bpm
            for m_name in protocol.CANDIDATE_ESTIMATORS:
                pred = row["methods"][m_name]["bpm"]
                self.assertIsNotNone(pred, f"{m_name} unexpectedly abstained on clean trial {trial_idx}")
                self.assertLess(abs(float(pred) - ref), 0.75, f"{m_name} error too large on clean trial")

    def test_decoy_veto_blocks_torso_heave_and_shoulder_shrug(self) -> None:
        fx_torso = fixtures.generate_trial_fixture(
            "whole_torso_sway_heave_decoy", trial_idx=0, seed=20270405 + 1009
        )
        row_t = benchmark.evaluate_trial(fx_torso)
        # rPPG consensus recovers true belt breathing while strict veto abstains safely
        self.assertIsNotNone(row_t["methods"]["rppg_consensus"]["bpm"])
        self.assertLess(
            abs(float(row_t["methods"]["rppg_consensus"]["bpm"]) - fx_torso.belt_reference_bpm),
            0.75,
        )
        self.assertIsNone(row_t["methods"]["fusion_strict_veto"]["bpm"])

        fx_shrug = fixtures.generate_trial_fixture(
            "symmetric_shoulder_shrug_decoy", trial_idx=1, seed=20270405 + 2 * 1009 + 43
        )
        row_s = benchmark.evaluate_trial(fx_shrug)
        self.assertIsNotNone(row_s["methods"]["optical_motion_3roi"]["bpm"])
        self.assertGreater(
            abs(float(row_s["methods"]["optical_motion_3roi"]["bpm"]) - fx_shrug.belt_reference_bpm),
            3.0,
        )
        self.assertIsNone(row_s["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIn("cross_cue_disagreement_veto", row_s["methods"]["fusion_strict_veto"]["reasons"])

    def test_flicker_achromatic_vs_chromatic_failure_modes(self) -> None:
        fx_a = fixtures.generate_trial_fixture(
            "screen_flicker_025hz_achromatic", trial_idx=0, seed=20270405 + 3 * 1009
        )
        row_a = benchmark.evaluate_trial(fx_a)
        # Raw RIIV locks onto 0.25 Hz (~15 bpm), while POS-cleaned RIAV/RSA and strict veto recover true RR
        self.assertLess(
            abs(float(row_a["methods"]["rppg_riiv"]["bpm"]) - float(fx_a.decoy_or_artifact_bpm)),
            1.0,
        )
        self.assertLess(
            abs(float(row_a["methods"]["fusion_strict_veto"]["bpm"]) - fx_a.belt_reference_bpm),
            0.75,
        )

        fx_c = fixtures.generate_trial_fixture(
            "screen_flicker_025hz_chromatic", trial_idx=0, seed=20270405 + 4 * 1009
        )
        row_c = benchmark.evaluate_trial(fx_c)
        # Chromatic + exposure flicker hijacks RIIV, RIAV, and 2-of-3 rPPG consensus; strict veto blocks it
        self.assertLess(
            abs(float(row_c["methods"]["rppg_consensus"]["bpm"]) - float(fx_c.decoy_or_artifact_bpm)),
            1.0,
        )
        self.assertIsNone(row_c["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIn("cross_cue_disagreement_veto", row_c["methods"]["fusion_strict_veto"]["reasons"])

    def test_low_snr_pulse_and_strict_vs_fallback_safety(self) -> None:
        fx = fixtures.generate_trial_fixture(
            "low_snr_pulse_plus_torso_decoy", trial_idx=0, seed=20270405 + 8 * 1009
        )
        row = benchmark.evaluate_trial(fx)
        self.assertLess(row["pulse_snr_db"], 3.0)
        self.assertIsNone(row["methods"]["rppg_riav"]["bpm"])
        self.assertIsNone(row["methods"]["rppg_rsa"]["bpm"])
        self.assertIsNone(row["methods"]["rppg_consensus"]["bpm"])
        self.assertIsNone(row["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIn("rppg_abstained", row["methods"]["fusion_strict_veto"]["reasons"])
        # Fallback mode exposes the torso decoy whenever motion emits
        if row["methods"]["optical_motion_3roi"]["bpm"] is not None:
            self.assertEqual(
                row["methods"]["fusion_fallback_veto"]["bpm"],
                round(float(row["methods"]["optical_motion_3roi"]["bpm"]), 2),
            )

    def test_bradycardia_beat_nyquist_aliasing_and_veto(self) -> None:
        fx = fixtures.generate_trial_fixture(
            "cardiac_harmonic_aliasing_bradycardia", trial_idx=0, seed=20270405 + 7 * 1009
        )
        row = benchmark.evaluate_trial(fx)
        expected_alias = fx.hr_bpm - fx.true_rr_bpm
        # Beat-sampled RIAV & RSA fold to HR - RR; frame-sampled RIIV & motion stay on true RR
        self.assertLess(abs(float(row["methods"]["rppg_riav"]["bpm"]) - expected_alias), 1.0)
        self.assertLess(abs(float(row["methods"]["rppg_rsa"]["bpm"]) - expected_alias), 1.0)
        self.assertLess(abs(float(row["methods"]["rppg_riiv"]["bpm"]) - fx.belt_reference_bpm), 0.75)
        self.assertLess(
            abs(float(row["methods"]["optical_motion_3roi"]["bpm"]) - fx.belt_reference_bpm),
            0.75,
        )
        self.assertIsNone(row["methods"]["fusion_strict_veto"]["bpm"])
        self.assertIn("cross_cue_disagreement_veto", row["methods"]["fusion_strict_veto"]["reasons"])

    def test_suppressed_rsa_without_riav_reveals_quantization_floor(self) -> None:
        ts = tuple(i / 30.0 for i in range(1801))
        rgb = fixtures._synthesize_facial_rgb(
            ts,
            rr_bpm=20.8,
            resp_phase=0.5,
            hr_bpm=66.0,
            rng=random.Random(1),
            riav_depth=0.0,
            rsa_depth_frac=0.002,
        )
        rsa_res = estimators.estimate_rppg_rsa(ts, rgb)
        # Documents exact 30 fps quantization floor (> 5.0 ms RMS) and mis-estimation when RIAV=0
        self.assertGreater(rsa_res["diagnostics"]["rsa_rms_ms"], 5.0)
        self.assertIsNotNone(rsa_res["bpm"])
        self.assertGreater(abs(float(rsa_res["bpm"]) - 20.8), 3.0)

    def test_shared_sway_chromatic_lighting_breaks_even_strict_veto(self) -> None:
        fx = fixtures.generate_trial_fixture(
            "shared_sway_chromatic_lighting_limit", trial_idx=0, seed=20270405 + 9 * 1009
        )
        row = benchmark.evaluate_trial(fx)
        # Motion and RIIV+RIAV consensus both lock onto the identical sway-lighting frequency
        self.assertIsNotNone(row["methods"]["fusion_strict_veto"]["bpm"])
        self.assertLess(
            abs(float(row["methods"]["fusion_strict_veto"]["bpm"]) - float(fx.decoy_or_artifact_bpm)),
            1.5,
        )
        # Standalone RSA timing remains resistant to pure chromatic illumination shift
        self.assertLess(
            abs(float(row["methods"]["rppg_rsa"]["bpm"]) - fx.belt_reference_bpm),
            0.75,
        )


class PinnedBenchmarkRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pinned = json.loads((BASE_DIR / "results.json").read_text(encoding="utf-8"))
        cls.recomputed = benchmark.run_benchmark()

    def test_pinned_results_match_recomputed_deterministically(self) -> None:
        self.assertEqual(
            benchmark._strip_runtimes_for_determinism(self.pinned),
            benchmark._strip_runtimes_for_determinism(self.recomputed),
        )

    def test_predeclared_gates_and_honest_h4_finding(self) -> None:
        gates = self.recomputed["gate_evaluation"]
        self.assertTrue(gates["H1_clean_resting_range"]["passed"])
        self.assertTrue(gates["H2_decoy_veto_breakthrough"]["passed"])
        self.assertTrue(gates["H3_flicker_failure_and_separation"]["passed"])
        self.assertTrue(gates["H5_cardiac_nyquist_aliasing_limit"]["passed"])
        self.assertTrue(gates["H6_strict_vs_fallback_and_shared_confounder"]["passed"])
        self.assertTrue(gates["runtime_budget"]["passed"])
        # Honest H4 finding: low-SNR abstention & consensus recovery passed; standalone RSA
        # beat our predeclared failure threshold due to 30 fps quantization floor + AM-to-PM leakage
        h4 = gates["H4_low_snr_and_suppressed_rsa_limits"]["checks"]
        self.assertTrue(h4["low_snr_riav_abstains"])
        self.assertTrue(h4["low_snr_rsa_abstains"])
        self.assertTrue(h4["low_snr_consensus_abstains"])
        self.assertTrue(h4["low_snr_strict_abstains"])
        self.assertTrue(h4["suppressed_rsa_consensus_recovers"])
        self.assertTrue(h4["suppressed_rsa_strict_recovers"])
        self.assertFalse(h4["suppressed_rsa_fails_or_abstains"])

    def test_per_seed_consistency_across_all_three_fresh_seeds(self) -> None:
        audit = self.recomputed["per_seed_audit"]
        self.assertEqual(set(audit.keys()), {"20270405", "20270512", "20270619"})
        for seed_key, sc_map in audit.items():
            self.assertEqual(sc_map["clean_resting_8_24_bpm"]["fusion_strict_veto"]["retained_coverage"], 1.0)
            self.assertLess(sc_map["clean_resting_8_24_bpm"]["fusion_strict_veto"]["mae_bpm"], 0.25)
            self.assertEqual(
                sc_map["whole_torso_sway_heave_decoy"]["fusion_strict_veto"]["decoy_false_accept_rate"],
                0.0,
                f"seed {seed_key} failed torso decoy veto",
            )
            self.assertEqual(
                sc_map["symmetric_shoulder_shrug_decoy"]["fusion_strict_veto"]["decoy_false_accept_rate"],
                0.0,
                f"seed {seed_key} failed shoulder shrug veto",
            )
            self.assertEqual(
                sc_map["screen_flicker_025hz_chromatic"]["fusion_strict_veto"]["decoy_false_accept_rate"],
                0.0,
                f"seed {seed_key} failed chromatic flicker veto",
            )


if __name__ == "__main__":
    unittest.main()
