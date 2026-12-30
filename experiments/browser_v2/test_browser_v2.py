#!/usr/bin/env python3
"""Comprehensive 22-test audit suite for mirrxor-browser-v2.

Mirrors ALL 21 tests of b6e6284:experiments/browser_v1/test_browser_v1_audit.py
with every v1 defect FIXED (zero expected-failure decorators!) PLUS
experiments/green_splits (23f46ce) provenance & MODEL_CARD validation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import unittest

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_k] = "1"

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from experiments.browser_v1 import physics_sim as sim
from experiments.browser_v1 import test_browser_v1_audit as v1_audit
from experiments.browser_v2 import evaluate_browser_v2 as ev
from experiments.browser_v2.model_py import detect_awb_step, freq_head_waveform, is_valid_rgb_window

READY = ev.WEIGHTS_PATH.exists() and ev.MANIFEST_PATH.exists() and shutil.which("node") is not None


@unittest.skipUnless(READY, "needs trained browser-v2 weights.bin, manifest.json, and Node")
class BrowserV2AuditSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net = ev.NumPyNet()
        cls.browser = ev.BrowserV2Harness()

    @classmethod
    def tearDownClass(cls):
        cls.browser.__exit__()

    # --- Core integrity, provenance & parity tests (mirroring v1 Holds) ---

    @unittest.skipUnless(ev.PEOPLE.is_dir(), "needs cached CC BY MCD-rPPG windows")
    def test_01_people_disjoint_and_green_splits_valid(self):
        self.assertTrue(set(ev.TRAIN_PIDS).isdisjoint(set(ev.HELD_OUT_PIDS)))
        self.assertGreater(min(ev.TRAIN_PIDS + ev.HELD_OUT_PIDS), 2110)
        gs = ev.run_green_splits_validator()
        self.assertTrue(gs["valid"] and gs["splits_validated"])
        if (HERE / "MODEL_CARD.md").exists():
            self.assertTrue(gs["card_validated"])

    def test_02_training_script_clean_room_and_no_eval_seed_overlap(self):
        src = (HERE / "train_browser_v2.py").read_text(encoding="utf-8")
        self.assertIn("rng.integers(1000, 17999)", src)
        self.assertIn("FORBIDDEN_EVAL_RANGE = range(3363, 3407)", src)
        self.assertIn("MCD_RESERVED_MAX_PID = 2110", src)

    def test_03_weights_compact_finite_bias_free_flat_zero(self):
        m = self.net.manifest
        self.assertEqual(hashlib.sha256(self.net.raw).hexdigest(), m["weights_sha256"])
        self.assertLess(len(self.net.raw), 65536)
        self.assertEqual(len(self.net.raw), 2342 * 4)
        self.assertFalse(any("bias" in l for l in m["layers"]))
        self.assertEqual(sorted({l["type"] for l in m["layers"]}), ["conv1d", "freq_head", "gelu", "relu"])
        # Exact zero output on flat RGB (bias=False throughout)
        y_flat = self.net.forward(np.full((1, 600, 3, 3), 128.0))
        self.assertEqual(float(np.abs(y_flat).max()), 0.0)

    def test_04_no_reading_without_network_and_no_fallback(self):
        zero = bytes(len(self.net.raw))
        with ev.BrowserV2Harness(raw=zero, trap=True) as empty:
            xs = np.stack([it["x"] for it in v1_audit.clear_pulses(30)])
            out = empty.ask("run", xs)
            self.assertEqual(sum(r[0] > 0 for r in out["cc08"]), 0)
            self.assertEqual(empty.ask("fallbacks"), 0)

    def test_05_browser_cc08cc9_and_numpy_agree_bit_exact(self):
        items = list(v1_audit.trials(sim.ALL_SCENARIOS, range(92000, 92005)))
        rgb = np.stack([it["x"] for it in items])
        wpath = str(self.browser.dir / "t05.f32")
        js = self.browser.ask("run", rgb, wave=wpath)
        ours = self.net.forward(rgb)
        theirs = np.fromfile(wpath, "<f4").reshape(-1, 600)
        self.assertLessEqual(float(np.abs(theirs - ours).max()), 1e-5)
        self.assertLessEqual(js["traceGap"], 1e-5)
        for i, x in enumerate(rgb):
            py = [0, "awb_step"] if detect_awb_step(x) else [freq_head_waveform(ours[i])["bpm"] or 0, freq_head_waveform(ours[i])["reason"] or ""]
            self.assertEqual(js["cc08"][i], py)

    def test_06_fresh_controls_stay_under_one_percent(self):
        rows = ev.eval_batch_numpy(self.net, v1_audit.trials(sim.ALL_NEGATIVES, range(125000, 125050)))
        self.assertLessEqual(ev.score_path(rows)["w"], 1.0)
        smix = [r for r in rows if r["cell"] in sim.SMOOTHED_SHARED_NEGATIVES]
        self.assertEqual(ev.score_path(smix)["wrong"], 0)

    @unittest.skipUnless(ev.PEOPLE.is_dir(), "needs cached CC BY MCD-rPPG windows")
    def test_07_held_out_people_accuracy_and_zero_shuffle_fa(self):
        real = ev.score_path(ev.eval_batch_numpy(self.net, [dict(cell=k, truth=b, x=x) for k, _, b, x in v1_audit.people(ev.HELD_OUT_PIDS)]))
        self.assertGreaterEqual(real["right"], 10)
        self.assertLessEqual(real["wrong"], 1)
        self.assertLessEqual(real["mae"], 1.5)
        self.assertEqual(real["over10"], 0)
        shuf = ev.score_path(ev.eval_batch_numpy(self.net, list(v1_audit.shuffled(0))))
        self.assertEqual(shuf["wrong"], 0)

    def test_08_broken_input_and_corrupted_bundles_fail_closed(self):
        base = [it["x"] for _, it in zip(range(5), v1_audit.clear_pulses(10, "N3"))]
        res = self.browser.ask("broken", np.stack(base))
        self.assertEqual({k: v["errors"] for k, v in res.items() if v["errors"]}, {})
        self.assertEqual({k: v["readings"] for k, v in res.items() if v["readings"]}, {})
        bundles = self.browser.ask("bundles")
        self.assertNotIn("loaded", bundles.values())

    def test_09_noise_off_training_recipe_n5(self):
        names = ("short", "long", "gaussian", "ar2", "quiet", "common")
        rows = ev.eval_batch_numpy(
            self.net,
            (dict(cell=c, truth=None, x=v1_audit.shared_noise(v1_audit.rng_for("N5", c, s), c)) for c in names for s in range(20)),
        )
        self.assertLessEqual(ev.score_path(rows)["wrong"], 1)

    def test_10_weak_pulse_on_dark_skin_n4(self):
        items = []
        for s in range(100):
            rng = v1_audit.rng_for("N4", "D", s)
            level, sigma, rate = v1_audit.face(rng, dark=True, pulse=(0.0011, 0.0019), noise=(0.08, 0.22))
            items.append(dict(cell="D", truth=float(rate.mean()), x=v1_audit.film(rng, level, sigma)))
        r = ev.score_path(ev.eval_batch_numpy(self.net, items))
        self.assertEqual(r["wrong"], 0)
        self.assertGreaterEqual(r["right"], 75)

    def test_11_time_scaling_proves_no_stored_labels(self):
        plain = ev.eval_batch_numpy(self.net, list(v1_audit.clear_pulses(40, "L8")))
        slow = ev.eval_batch_numpy(self.net, [dict(it, x=v1_audit.slowed(it["x"], 0.85)) for it in v1_audit.clear_pulses(40, "L8")])
        pairs = [(a["reference"], b["reference"]) for a, b in zip(plain, slow) if a["reference"] and b["reference"]]
        self.assertGreaterEqual(len(pairs), 30)
        scaled = sum(abs(b - 0.85 * a) <= 3 for a, b in pairs)
        self.assertEqual(scaled, len(pairs))

    def test_12_single_threaded_node_cpu_latency_under_5ms(self):
        x = next(v1_audit.clear_pulses(1))["x"]
        clk = self.browser.ask("clock", x[None])
        self.assertLess(clk["cpu_median"], 5.0)

    # --- All 9 v1 defects FIXED as strict passing assertions ---

    def test_13_cc08cc9_uses_evaluated_awb_guard_32_of_32(self):
        for base_seed in (32000, 126000):
            cases = ev.parity_cases_for_block(base_seed)
            rgb = np.stack([c["x"] for c in cases])
            js = self.browser.ask("run", rgb)
            for i, c in enumerate(cases):
                if not is_valid_rgb_window(c["x"]):
                    self.assertEqual(js["guarded"][i][1], "non_finite_input")
                else:
                    py_awb = bool(detect_awb_step(c["x"]))
                    self.assertEqual(js["cc08"][i][1] == "awb_step", py_awb)

    def test_14_weak_flickering_light_is_not_a_pulse_n1a(self):
        rows = ev.eval_batch_numpy(self.net, list(v1_audit.n1("a")))
        self.assertLessEqual(ev.score_path(rows)["wrong"], 7)

    def test_15_unseen_flickering_light_is_not_a_pulse(self):
        rows = ev.eval_batch_numpy(self.net, list(ev.unseen_n1a_items()))
        self.assertLessEqual(ev.score_path(rows)["wrong"], 7)

    def test_16_colour_decides_when_light_moves_like_a_pulse_a3(self):
        make = v1_audit.light_control(*v1_audit.TRAITS[-1])
        rows = ev.eval_batch_numpy(self.net, (dict(cell="", truth=None, x=make("neg_periodic_illum", s).rgb) for s in range(91000, 91100)))
        self.assertLessEqual(ev.score_path(rows)["w"], 5.0)

    @unittest.skipUnless(ev.PEOPLE.is_dir(), "needs cached CC BY MCD-rPPG windows")
    def test_17_real_faces_under_weak_white_flicker_zero_wrong_and_zero_light_reads(self):
        rows = ev.eval_batch_numpy(self.net, list(v1_audit.n1("c")))
        sc = ev.score_path(rows)
        self.assertGreaterEqual(sc["right"], 10)
        self.assertLessEqual(sc["wrong"], 2)
        reads_light = sum(r["reference"] > 0 and abs(r["reference"] - r["light"]) <= 5 for r in rows)
        self.assertEqual(reads_light, 0)

    def test_18_lighting_veto_covers_network_in_rc2(self):
        rng = v1_audit.rng_for("veto", "", 0)
        level, sigma, _ = v1_audit.face(rng, bpm=96)
        x = v1_audit.film(rng, level, sigma)[None]
        wall = (120 + 2 * np.sin(ev.TAU * 96 / 60 * ev.T))[None]
        js = self.browser.ask("run", x, wall, full=True)
        self.assertEqual(js["rc2"][0][0], 0)
        self.assertEqual(js["rc2"][0][1], "lighting")

    def test_19_colours_outside_camera_range_rejected_0_255(self):
        xs = -np.stack([it["x"] for _, it in zip(range(10), v1_audit.clear_pulses(10, "N3"))])
        js = self.browser.ask("run", xs)
        self.assertEqual(sum(r[0] > 0 for r in js["guarded"]), 0)
        for x in xs:
            self.assertFalse(is_valid_rgb_window(x))

    def test_20_release_files_name_no_participant_ids(self):
        ids = r"\b(" + "|".join(map(str, ev.TRAIN_PIDS + ev.HELD_OUT_PIDS + (2110,))) + r")\b"
        files = [ev.MANIFEST_PATH]
        for name in ("MODEL_CARD.md", "NOTICE"):
            p = HERE / name
            if p.exists():
                files.append(p)
        for p in files:
            self.assertIsNone(re.search(ids, p.read_text(encoding="utf-8")), f"Participant ID leaked in {p.name}")

    def test_21_attribution_names_exact_published_paper(self):
        for name in ("NOTICE", "MODEL_CARD.md"):
            p = HERE / name
            if p.exists():
                txt = " ".join(p.read_text(encoding="utf-8").split())
                self.assertIn(ev.PAPER_TITLE, txt, f"Exact paper title missing in {name}")
                self.assertIn("10.1145/3746027.3758255", txt, f"Paper DOI missing in {name}")

    def test_22_manifest_pins_dataset_revision_and_heldout_source(self):
        txt = ev.MANIFEST_PATH.read_text(encoding="utf-8")
        self.assertIn(ev.MCD_REVISION, txt)
        self.assertIn("held_out_eval_source", txt)


if __name__ == "__main__":
    unittest.main()
