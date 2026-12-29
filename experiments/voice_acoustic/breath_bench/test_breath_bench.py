"""Unit and seeded regression tests for experiments/voice_acoustic/breath_bench.

Pure stdlib, synthetic waveforms only. Designed to pass in both forward and reverse test order.
Run from repository root:
    python3 -m unittest discover -s experiments/voice_acoustic -t .
"""
import ast
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import unittest

from experiments.voice_acoustic import contract, verify, waves
from experiments.voice_acoustic.breath_bench import bench, estimators, synth

HERE = Path(__file__).resolve().parent


def _rms(x):
    return math.sqrt(math.fsum(v * v for v in x) / len(x))


class SyntheticPhysics(unittest.TestCase):
    def test_highpass_attenuates_low_freq_and_passes_breath_band(self):
        # 50 Hz sine vs 1200 Hz sine through 160 Hz 2nd-order Butterworth HPF
        n = 8000
        s50 = [math.sin(2.0 * math.pi * 50.0 * i / synth.RATE) for i in range(n)]
        s1200 = [math.sin(2.0 * math.pi * 1200.0 * i / synth.RATE) for i in range(n)]
        y50 = synth.highpass(s50, 160.0)[1000:]
        y1200 = synth.highpass(s1200, 160.0)[1000:]
        # At 50 Hz (~0.31*fc), 2nd-order Butterworth gain ~ -20 dB (< 0.15)
        self.assertLess(_rms(y50) / _rms(s50[1000:]), 0.15)
        # At 1200 Hz, passband gain ~ 0 dB (> 0.95)
        self.assertGreater(_rms(y1200) / _rms(s1200[1000:]), 0.95)

    def test_reverb_creates_decay_tail_scaled_by_rt60(self):
        # Impulse followed by 0.8 s silence
        imp = [1.0] + [0.0] * (int(0.8 * synth.RATE) - 1)
        y_short = synth.reverb(imp, rt60_s=0.2, wet=0.4)
        y_long = synth.reverb(imp, rt60_s=0.6, wet=0.4)
        # Tail energy between 0.10 s and 0.30 s must be strictly larger for RT60=0.6 than 0.2
        e_short = _rms(y_short[800:2400])
        e_long = _rms(y_long[800:2400])
        self.assertGreater(e_short, 1e-4)
        self.assertGreater(e_long, 3.0 * e_short)

    def test_snr_mixing_matches_requested_db(self):
        sig, _ = synth.quiet_breath(rate_bpm=14.0, seconds=10, seed=7)
        noise = synth.fan_hvac_noise(seconds=10, kind="fan", seed=8)
        for snr_db in (20.0, 10.0, 0.0):
            mixed = synth.mix_at_snr(sig, noise, snr_db)
            diff = [m - s for m, s in zip(mixed, sig)]
            got_snr = 20.0 * math.log10(_rms(sig) / _rms(diff))
            self.assertAlmostEqual(got_snr, snr_db, places=2)

    def test_quiet_breath_truth_rate_matches_target(self):
        for rate in (8.0, 14.0, 22.0):
            x, truth = synth.quiet_breath(rate_bpm=rate, mode="nasal", ie_ratio=1.6,
                                          exhale_gain=0.4, seed=42)
            self.assertEqual(len(x), synth.N_SAMPLES)
            self.assertAlmostEqual(truth["true_bpm"], rate, delta=0.5)
            self.assertGreaterEqual(truth["breath_count"], int(rate) - 2)

    def test_typing_clicks_have_high_crest_factor_and_no_vocal_pitch(self):
        clicks = synth.typing_clicks(seconds=10, pattern="bursty", seed=5)
        breath, _ = synth.quiet_breath(rate_bpm=14.0, seconds=10, seed=5)
        click_crest = max(abs(v) for v in clicks) / _rms(clicks)
        breath_crest = max(abs(v) for v in breath) / _rms(breath)
        self.assertGreater(click_crest, 10.0)
        self.assertGreater(click_crest, 2.0 * breath_crest)
        voiced_frac, _, _, _ = estimators._basic_voice_and_pauses(clicks)
        # Broadband clicks lack vocal-fold voicing (unlike speech's >0.15 voiced fraction)
        self.assertLess(voiced_frac, 0.03)

    def test_whispered_speech_has_no_vocal_fold_periodicity(self):
        whisper = synth.whispered_speech_decoy(pause_cycles_per_min=14.0, tempo="slow", seconds=10, seed=5)
        voiced_frac, _, _, _ = estimators._basic_voice_and_pauses(whisper)
        self.assertLessEqual(voiced_frac, 0.01)


class EstimatorBehavior(unittest.TestCase):
    def test_clean_quiet_breathing_accuracy_and_contract(self):
        for rate in (10.0, 16.0, 22.0):
            x, truth = synth.quiet_breath(rate_bpm=rate, mode="nasal", ie_ratio=1.6,
                                          exhale_gain=0.4, seed=10 + int(rate))
            for est_name in bench.ESTIMATOR_NAMES:
                payload_bytes, parsed = estimators.summarize(x, est_name)
                self.assertEqual(parsed["source"], "synthetic")
                self.assertEqual(parsed["task"], "quiet_breathing")
                self.assertEqual(contract.check(payload_bytes), parsed)
                est_bpm = parsed["descriptors"]["slow_cycles_per_min"]
                self.assertIsNotNone(est_bpm, (est_name, rate))
                self.assertLessEqual(abs(est_bpm - truth["true_bpm"]), 1.0, (est_name, rate, est_bpm))

    def test_spectral_flux_handles_reverb_hpf_and_moderate_fan_noise(self):
        x, truth = synth.quiet_breath(rate_bpm=14.0, mode="mouth", ie_ratio=1.8,
                                      exhale_gain=0.5, seed=33)
        x = synth.apply_room_chain(x, rt60_s=0.5, hpf_hz=180.0)
        fan = synth.highpass(synth.fan_hvac_noise(kind="both", seed=99), 180.0)
        x = synth.mix_at_snr(x, fan, 10.0)
        _, parsed = estimators.summarize(x, "spectral_flux_veto")
        est_bpm = parsed["descriptors"]["slow_cycles_per_min"]
        self.assertIsNotNone(est_bpm)
        self.assertLessEqual(abs(est_bpm - truth["true_bpm"]), 1.0)

    def test_spontaneous_speech_decoy_is_vetoed_as_voice_present(self):
        x = synth.spontaneous_speech_decoy(pause_cycles_per_min=14.0, pitch_hz=145.0,
                                           breaths_in_pauses=True, seed=71)
        x = synth.apply_room_chain(x, rt60_s=0.35, hpf_hz=120.0)
        for est_name in bench.ESTIMATOR_NAMES:
            _, parsed = estimators.summarize(x, est_name)
            self.assertEqual(parsed["reasons"], ["voice_present"], est_name)
            self.assertEqual(set(parsed["descriptors"].values()), {None}, est_name)

    def test_fan_hvac_and_bursty_typing_decoys_abstain_in_spectral_flux(self):
        fan = synth.apply_room_chain(synth.fan_hvac_noise(kind="both", drift=0.05, seed=81),
                                     rt60_s=0.4, hpf_hz=140.0)
        clicks = synth.apply_room_chain(synth.typing_clicks(pattern="bursty", seed=91),
                                        rt60_s=0.3, hpf_hz=120.0)
        for label, sig in (("fan_hvac", fan), ("typing_clicks", clicks)):
            _, parsed = estimators.summarize(sig, "spectral_flux_veto")
            self.assertIsNone(parsed["descriptors"]["slow_cycles_per_min"], label)
            self.assertTrue(parsed["reasons"], label)

    def test_edge_cases_abstain_with_exact_contract_reasons(self):
        cases = (
            ("silence", [0.0] * synth.N_SAMPLES),
            ("clipped", [max(-1.0, min(1.0, v)) for v in waves.noise(60, 1.0, seed=1)]),
            ("window_length", waves.noise(2, 0.05, seed=2)),
            ("no_slow_cycle", waves.noise(60, 0.05, seed=3)),
        )
        for expected_reason, sig in cases:
            for est_name in bench.ESTIMATOR_NAMES:
                _, parsed = estimators.summarize(sig, est_name)
                self.assertEqual(parsed["reasons"], [expected_reason], (est_name, expected_reason))
                self.assertIsNone(parsed["descriptors"]["slow_cycles_per_min"], (est_name, expected_reason))


class DeterminismContractAndIsolation(unittest.TestCase):
    ALLOWED_IMPORTS = {
        "__init__.py": set(),
        "synth.py": {"array", "math", "random"},
        "estimators.py": {"array", "math"},
        "bench.py": {"concurrent.futures", "json", "math", "os", "pathlib", "sys"},
        "test_breath_bench.py": {"ast", "json", "math", "os", "pathlib", "subprocess", "sys", "unittest"},
    }

    def test_fresh_processes_give_identical_contract_bytes(self):
        code = (
            "import sys; from experiments.voice_acoustic.breath_bench import estimators, synth;"
            "x, _ = synth.quiet_breath(rate_bpm=14.0, mode='nasal', ie_ratio=1.6, exhale_gain=0.45, seed=7);"
            "x = synth.apply_room_chain(x, rt60_s=0.35, hpf_hz=120.0);"
            "sys.stdout.buffer.write(estimators.summarize(x, 'spectral_flux_veto')[0])"
        )
        outputs = {
            subprocess.run(
                [sys.executable, "-c", code],
                cwd=HERE.parents[2],
                check=True,
                capture_output=True,
                env={**os.environ, "PYTHONHASHSEED": seed},
            ).stdout
            for seed in ("1", "2")
        }
        self.assertEqual(len(outputs), 1)
        payload = contract.check(outputs.pop())
        self.assertAlmostEqual(payload["descriptors"]["slow_cycles_per_min"], 14.0, delta=1.0)

    def test_zero_transcript_or_word_leakage_through_contract(self):
        catalogue = verify.attacks()
        self.assertGreaterEqual(len(catalogue), 128)
        self.assertEqual(sum(verify.accepted(d) for d in catalogue.values()), 0)
        self.assertLessEqual(contract.capacity_bits("quiet_breathing"), 33.51)

    def test_pure_stdlib_and_no_forbidden_io_or_audio_imports(self):
        self.assertEqual({p.name for p in HERE.glob("*.py")}, set(self.ALLOWED_IMPORTS))
        for name, allowed in self.ALLOWED_IMPORTS.items():
            tree = ast.parse((HERE / name).read_text(encoding="utf-8"))
            found = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    found |= {alias.name for alias in node.names}
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    if not (node.module or "").startswith("experiments.voice_acoustic"):
                        found.add(node.module)
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, {"open", "eval", "exec", "__import__", "input"}, name)
            self.assertLessEqual(found, allowed, name)


class SeededRegression(unittest.TestCase):
    def test_committed_results_match_locked_scenarios_and_seeded_spot_check(self):
        self.assertTrue(bench.RESULTS.exists(), "results.json must be generated via bench.py --write")
        committed = json.loads(bench.RESULTS.read_text(encoding="utf-8"))
        scenarios = bench.build_scenarios()
        self.assertEqual(committed["scenario_counts"]["total"], len(scenarios))
        self.assertEqual(committed["contract_audit"]["transcript_or_word_leaks"], 0)
        self.assertTrue(committed["contract_audit"]["all_passed_contract_check"])

        # Re-run a seeded cross-section (1 from each major group) and assert exact match to results.json
        by_id = {s["id"]: s for s in scenarios}
        committed_by_id = {r["id"]: r for r in committed["per_scenario"]}
        spot_ids = (
            "clean_14_nasal",
            "revhpf_14_rt06_hp200",
            "snr10_16_fan",
            "chg_10_to_20_snr10",
            "speech_16_m135_bp",
            "decoy_both_02",
            "decoy_click_burst_02",
            "whisper_slow_14",
        )
        for sid in spot_ids:
            recomputed = bench._eval_scenario(by_id[sid])
            self.assertEqual(recomputed, committed_by_id[sid], sid)

    def test_known_failure_modes_and_gates_recorded_in_results(self):
        committed = json.loads(bench.RESULTS.read_text(encoding="utf-8"))
        sf = committed["estimators"]["spectral_flux_veto"]
        self.assertTrue(sf["gates"]["all_primary_gates_pass"])
        self.assertLessEqual(sf["primary_breath"]["mae_bpm"], 1.0)
        self.assertEqual(sf["primary_decoys"]["false_accepts"], 0)
        # Honest retention of open failure modes: unvoiced whisper & strict 1:1 symmetry
        self.assertGreater(sf["whisper_probe"]["false_accepts"], 0)
        self.assertEqual(sf["primary_breath_subsets"]["equal_amp_ie_strict_1to1"]["doubled_or_halved"], 2)
        self.assertEqual(sf["primary_breath_subsets"]["equal_amp_ie_asymmetric"]["doubled_or_halved"], 0)

    def test_spectral_flux_beats_baselines_on_changing_rate_and_bursty_clicks(self):
        committed = json.loads(bench.RESULTS.read_text(encoding="utf-8"))
        ea = committed["estimators"]["envelope_autocorr"]
        bp = committed["estimators"]["bandpass_rms_peaks"]
        sf = committed["estimators"]["spectral_flux_veto"]
        self.assertFalse(ea["gates"]["all_primary_gates_pass"])
        self.assertFalse(bp["gates"]["all_primary_gates_pass"])
        self.assertGreater(ea["primary_decoy_subsets"]["typing_clicks"]["false_accepts"], 0)
        self.assertGreater(bp["primary_decoy_subsets"]["typing_clicks"]["false_accepts"], 0)
        self.assertEqual(sf["primary_decoy_subsets"]["typing_clicks"]["false_accepts"], 0)
        self.assertLess(sf["primary_breath_subsets"]["changing_rate"]["mae_bpm"], 1.0)


if __name__ == "__main__":
    unittest.main()
