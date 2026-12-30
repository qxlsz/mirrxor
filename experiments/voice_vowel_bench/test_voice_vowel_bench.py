"""Regression, AST isolation, acoustic physics, decoy rejection, and determinism tests."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import unittest

from experiments.voice_vowel_bench import contract, extractor, synth, trackers

BENCH_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_CORE_STDLIB = frozenset(
    (
        "__future__",
        "argparse",
        "dataclasses",
        "json",
        "math",
        "operator",
        "os",
        "random",
        "re",
        "resource",
        "sys",
        "time",
    )
)
FORBIDDEN_IMPORTS = frozenset(
    (
        "numpy",
        "scipy",
        "torch",
        "torchaudio",
        "librosa",
        "parselmouth",
        "sounddevice",
        "soundfile",
        "pyaudio",
        "wave",
        "audioop",
        "urllib",
        "http",
        "socket",
        "requests",
        "AVFoundation",
        "speech_recognition",
        "whisper",
    )
)


class IsolationAndDeterminismTest(unittest.TestCase):
    def test_ast_pure_stdlib_and_zero_audio_network_imports(self):
        """G-PRIV-3: Verify pure-stdlib acoustic isolation across all benchmark modules."""
        core_files = ("__init__.py", "contract.py", "extractor.py", "synth.py", "trackers.py", "bench.py")
        for fname in core_files:
            path = os.path.join(BENCH_DIR, fname)
            with open(path, "r", encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=fname)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_IMPORTS, f"Forbidden import {top} in {fname}")
                        if top != "experiments":
                            self.assertIn(top, ALLOWED_CORE_STDLIB, f"Unexpected import {top} in {fname}")
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        top = node.module.split(".")[0]
                        self.assertNotIn(top, FORBIDDEN_IMPORTS, f"Forbidden import {top} in {fname}")
                        if top != "experiments":
                            self.assertIn(top, ALLOWED_CORE_STDLIB, f"Unexpected import {top} in {fname}")

        # Verify contract descriptors never contain frame/MFCC/waveform/transcript fields
        forbidden_fields = {"audio", "pcm", "waveform", "frames", "mfcc", "mel", "transcript", "words", "f1_hz", "f2_hz"}
        self.assertTrue(set(contract.DESCRIPTORS).isdisjoint(forbidden_fields))

    def test_fresh_process_determinism_across_hash_seeds(self):
        """G-DET: Identical bytes across fresh processes with PYTHONHASHSEED=1 vs 2."""
        script = (
            "import json; "
            "from experiments.voice_vowel_bench import synth, extractor; "
            "scs = synth.build_scenarios(); "
            "picks = [scs[0], scs[3], scs[5], scs[-1], scs[-10], scs[-25]]; "
            "out = [extractor.extract_payload(synth.render_scenario(s)).decode('ascii') for s in picks]; "
            "print(json.dumps(out))"
        )
        outputs = []
        for seed in ("1", "2"):
            env = dict(os.environ)
            env["PYTHONHASHSEED"] = seed
            env["OMP_NUM_THREADS"] = "1"
            env["OPENBLAS_NUM_THREADS"] = "1"
            env["MKL_NUM_THREADS"] = "1"
            env["VECLIB_MAXIMUM_THREADS"] = "1"
            proc = subprocess.run(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                env=env,
                check=True,
            )
            outputs.append(proc.stdout)
        self.assertEqual(outputs[0], outputs[1])


class AcousticPhysicsAndDecoyTest(unittest.TestCase):
    def test_known_f0_and_vocal_load_monotonic_shifts(self):
        """Verify extractor accurately recovers F0 and responds monotonically to vocal load."""
        base_male = synth.synth_sustained_vowel(
            seed=101, f0_hz=120.0, f1_hz=700.0, f2_hz=1150.0, f3_hz=2500.0,
            breath_noise=0.025, jitter_sd=0.0025, shimmer_sd=0.012, glottal_tilt=0.58,
            rt60=0.20, dist_cm=18.0, mic_hpf_hz=100.0, room_snr_db=35.0,
        )
        load_male = synth.synth_sustained_vowel(
            seed=102, f0_hz=120.0, f1_hz=700.0, f2_hz=1150.0, f3_hz=2500.0,
            breath_noise=0.110, jitter_sd=0.0095, shimmer_sd=0.036, glottal_tilt=0.72,
            rt60=0.20, dist_cm=18.0, mic_hpf_hz=100.0, room_snr_db=35.0,
        )
        base_female = synth.synth_sustained_vowel(
            seed=103, f0_hz=220.0, f1_hz=800.0, f2_hz=1300.0, f3_hz=2750.0,
            breath_noise=0.025, jitter_sd=0.0025, shimmer_sd=0.012, glottal_tilt=0.58,
            rt60=0.20, dist_cm=18.0, mic_hpf_hz=100.0, room_snr_db=35.0,
        )
        p_bm = contract.check(extractor.extract_payload(base_male))
        p_lm = contract.check(extractor.extract_payload(load_male))
        p_bf = contract.check(extractor.extract_payload(base_female))

        self.assertEqual(p_bm["reasons"], [])
        self.assertEqual(p_lm["reasons"], [])
        self.assertEqual(p_bf["reasons"], [])

        # Accurate F0 recovery within 4 Hz
        self.assertLessEqual(abs(p_bm["descriptors"]["f0_median_hz"] - 120.0), 4.0)
        self.assertLessEqual(abs(p_bf["descriptors"]["f0_median_hz"] - 220.0), 4.0)

        # Vocal load lowers CPPS and HNR and raises jitter & shimmer
        self.assertLess(p_lm["descriptors"]["cpps_db"], p_bm["descriptors"]["cpps_db"])
        self.assertLess(p_lm["descriptors"]["hnr_db"], p_bm["descriptors"]["hnr_db"])
        self.assertGreater(p_lm["descriptors"]["jitter_local_pct"], p_bm["descriptors"]["jitter_local_pct"])
        self.assertGreater(p_lm["descriptors"]["shimmer_local_pct"], p_bm["descriptors"]["shimmer_local_pct"])

        # Isolated glottal roll-off steepening makes spectral_tilt_db_oct strictly more negative
        bright_male = synth.synth_sustained_vowel(
            seed=104, f0_hz=120.0, f1_hz=700.0, f2_hz=1150.0, f3_hz=2500.0,
            breath_noise=0.050, jitter_sd=0.0035, shimmer_sd=0.015, glottal_tilt=0.48,
            rt60=0.20, dist_cm=18.0, mic_hpf_hz=100.0, room_snr_db=35.0,
        )
        steep_male = synth.synth_sustained_vowel(
            seed=104, f0_hz=120.0, f1_hz=700.0, f2_hz=1150.0, f3_hz=2500.0,
            breath_noise=0.050, jitter_sd=0.0035, shimmer_sd=0.015, glottal_tilt=0.74,
            rt60=0.20, dist_cm=18.0, mic_hpf_hz=100.0, room_snr_db=35.0,
        )
        p_brm = contract.check(extractor.extract_payload(bright_male))
        p_sm = contract.check(extractor.extract_payload(steep_male))
        self.assertEqual(p_brm["reasons"], [])
        self.assertEqual(p_sm["reasons"], [])
        self.assertLess(p_sm["descriptors"]["spectral_tilt_db_oct"], p_brm["descriptors"]["spectral_tilt_db_oct"])

    def test_all_adversarial_decoy_families_fail_closed(self):
        """Every decoy scenario (speech, whisper, music, noise, severe room/edge) must fail closed."""
        decoys = [sc for sc in synth.build_scenarios() if sc.group == "decoy"]
        self.assertEqual(len(decoys), 36)
        for sc in decoys:
            payload = contract.check(extractor.extract_payload(synth.render_scenario(sc)))
            self.assertEqual(len(payload["reasons"]), 1, f"Decoy {sc.scenario_id} was falsely accepted!")
            self.assertTrue(
                all(v is None for v in payload["descriptors"].values()),
                f"Decoy {sc.scenario_id} emitted non-null descriptor!",
            )

        # Also check NaN sample fail-closed
        nan_wave = [0.0] * extractor.N_SAMPLES
        nan_wave[100] = float("nan")
        payload = contract.check(extractor.extract_payload(nan_wave))
        self.assertEqual(payload["reasons"], ["out_of_range"])

    def test_roc_auc_exact_with_ties(self):
        self.assertAlmostEqual(trackers.compute_roc_auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]), 1.0)
        self.assertAlmostEqual(trackers.compute_roc_auc([0, 0, 1, 1], [0.5, 0.5, 0.5, 0.5]), 0.5)
        self.assertAlmostEqual(trackers.compute_roc_auc([0, 1], [0.9, 0.1]), 0.0)

    def test_saved_results_json_passes_all_locked_gates(self):
        results_path = os.path.join(BENCH_DIR, "results.json")
        if not os.path.exists(results_path):
            self.skipTest("results.json not written yet")
        with open(results_path, "r", encoding="ascii") as fh:
            data = json.load(fh)
        for gid in ("G-PRIV-2", "G-DECOY", "G-CAL-1", "G-CAL-2"):
            self.assertTrue(data["gates"][gid]["pass"], f"Locked gate {gid} failed: {data['gates'][gid]}")


if __name__ == "__main__":
    unittest.main()
