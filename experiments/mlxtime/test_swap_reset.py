"""python -m unittest experiments.mlxtime.test_swap_reset

Synthetic only. Decoder integration tests require MLX Metal and OpenCV Haar.
"""
import unittest

import numpy as np

from .discontinuity import BOX_STEP, DiscontinuityReset, REL_DELTA, RawRoiReset
from .fresh import FreshDecoder
from .swap_trial import run as run_trial
from .synthetic import Scene
from .trial import LANDED, load


class ControlledDetector:
    """Returns a test-controlled face box or empty tuple for missed detections."""

    def __init__(self, box):
        self.box = box
        self.missed = False

    def detectMultiScale(self, *args, **kwargs):
        if self.missed or self.box is None:
            return ()
        return np.array([self.box], dtype=np.int32)


class DiscontinuityUnit(unittest.TestCase):
    """Invariants and behavior of DiscontinuityReset and RawRoiReset on 77ecb4a."""

    def _make_live(self, seed=700, wrapper_cls=DiscontinuityReset):
        scene = Scene(seed)
        person = scene.person(72, 90)
        dec = load(LANDED)
        det = ControlledDetector(None)
        f0 = scene.frame(0.0, person)
        faces = dec.detector.detectMultiScale(f0[:, :, 1], 1.15, 5, minSize=(30, 30))
        self.assertEqual(len(faces), 1)
        det.box = tuple(int(v) for v in faces[0])
        dec.detector = det
        wrap = wrapper_cls(dec)
        return scene, person, det, wrap

    def _warmup_to_next_check(self, scene, person, wrap, min_frames=630):
        i = 0
        row = None
        while i < min_frames or (i / 30) < wrap.decoder.detect_at:
            row = wrap.push(scene.frame(i / 30, person), 100.0 + i / 30)
            i += 1
        return i, row

    def test_no_retained_imagery_or_templates(self):
        for cls in (DiscontinuityReset, RawRoiReset):
            scene, person, det, wrap = self._make_live(700, cls)
            for i in range(40):
                wrap.push(scene.frame(i / 30, person), 100.0 + i / 30)
            total_scalars = 0
            for name, val in vars(wrap).items():
                if name == "decoder":
                    continue
                if isinstance(val, np.ndarray):
                    self.assertLessEqual(val.size, 9, f"Unexpected array in {name}: {val.shape}")
                    total_scalars += val.size
            self.assertLessEqual(total_scalars, 16)

    def test_never_weakens_single_miss_hard_reset(self):
        scene, person, det, wrap = self._make_live(701)
        start_i, row = self._warmup_to_next_check(scene, person, wrap)
        self.assertEqual(row["bpm"], 72.0)

        # Single missed Haar check MUST still clear the entire 20-second window.
        det.missed = True
        row = wrap.push(scene.frame(start_i / 30, person), 100.0 + start_i / 30)
        self.assertIsNone(row["bpm"])
        self.assertEqual(row["status"], "face")
        self.assertEqual(row["progress"], 0.0)
        self.assertIsNone(wrap.decoder.origin)
        self.assertEqual(len(wrap.decoder.batch), 0)
        self.assertIsNone(wrap.prev_colors)
        self.assertIsNone(wrap.prev_bg)
        self.assertIsNone(wrap.prev_raw_box)

    def test_survives_global_brightness_step_while_raw_roi_resets(self):
        scene_a, person_a, _, disc = self._make_live(702, DiscontinuityReset)
        scene_b, person_b, _, raw = self._make_live(702, RawRoiReset)
        start_i, row_d = self._warmup_to_next_check(scene_a, person_a, disc)
        _, row_r = self._warmup_to_next_check(scene_b, person_b, raw)
        self.assertEqual(row_d["bpm"], 72.0)
        self.assertEqual(row_r["bpm"], 72.0)

        # 1-frame +10% global ambient flash hits both face and background identically.
        flash_d = np.clip(scene_a.frame(start_i / 30, person_a).astype(np.float32) * 1.10, 0, 255).astype(np.uint8)
        flash_r = np.clip(scene_b.frame(start_i / 30, person_b).astype(np.float32) * 1.10, 0, 255).astype(np.uint8)
        res_d = disc.push(flash_d, 100.0 + start_i / 30)
        res_r = raw.push(flash_r, 100.0 + start_i / 30)
        self.assertNotEqual(res_d["status"], "discontinuity")
        self.assertGreater(res_d["progress"], 0.95)
        self.assertEqual(res_r["status"], "discontinuity")
        self.assertEqual(res_r["progress"], 0.0)

    def test_resets_on_zero_gap_skin_jump(self):
        scene, person, _, wrap = self._make_live(703)
        start_i, row = self._warmup_to_next_check(scene, person, wrap)
        self.assertEqual(row["bpm"], 72.0)
        before_id = row["reading_id"]

        # Same exact box, zero gap, skin shifts by REL_DELTA + 6 levels while wall stays unchanged.
        other = dict(person, skin=tuple(c - (REL_DELTA + 6.0) for c in person["skin"]))
        res = wrap.push(scene.frame(start_i / 30, other), 100.0 + start_i / 30)
        self.assertIsNone(res["bpm"])
        self.assertEqual(res["status"], "discontinuity")
        self.assertEqual(res["progress"], 0.0)
        self.assertGreaterEqual(res["reading_id"], before_id)
        self.assertIsNone(wrap.decoder.origin)

    def test_resets_on_unsmoothed_box_step_without_ema_lag(self):
        scene, person, det, wrap = self._make_live(700)
        start_i, row = self._warmup_to_next_check(scene, person, wrap)
        self.assertEqual(row["bpm"], 72.0)
        orig_box = det.box

        # Shift raw Haar box by BOX_STEP + 0.04 face widths (still well below 0.35 base motion gate).
        shift = int(np.ceil((BOX_STEP + 0.04) * orig_box[2]))
        det.box = (orig_box[0] + shift, orig_box[1], orig_box[2], orig_box[3])
        res = wrap.push(scene.frame(start_i / 30, person), 100.0 + start_i / 30)
        self.assertIsNone(res["bpm"])
        self.assertEqual(res["status"], "discontinuity")
        self.assertEqual(res["progress"], 0.0)

    def test_monotonic_reading_id_with_fresh_guard(self):
        scene, person, det, wrap = self._make_live(701)
        guard = FreshDecoder(wrap)
        ids = []
        other = dict(person, skin=tuple(c - 18.0 for c in person["skin"]))
        for i in range(670):
            t = 100.0 + i / 30
            who = person if i < 640 else other
            guard.push(scene.frame(i / 30, who), t)
            ids.append(guard.read(t)["reading_id"])
        self.assertTrue(all(b >= a for a, b in zip(ids, ids[1:])))
        self.assertGreater(ids[635], 0)


class DiscontinuityScenarios(unittest.TestCase):
    """Integration checks on dev seed 700 separating baseline, raw ROI, and DiscontinuityReset."""

    def test_dev_seed_mechanisms(self):
        # 1. Zero-gap geometric swap: baseline leaks stale BPM, DiscontinuityReset catches it (0 stale).
        geom = run_trial(("swap_geom", 700))
        self.assertGreater(geom["77ecb4a+guard"]["stale_s"], 1.0)
        self.assertEqual(geom["77ecb4a+discontinuity+guard"]["stale_s"] +
                         geom["77ecb4a+discontinuity+guard"]["new_s"], 0.0)

        # 2. Global 1-frame brightness blip: raw ROI drops coverage, DiscontinuityReset matches baseline.
        blip = run_trial(("light_blip_global", 700))
        self.assertGreater(blip["77ecb4a+discontinuity+guard"]["right"],
                           blip["77ecb4a+raw_roi+guard"]["right"] + 0.30)
        self.assertAlmostEqual(blip["77ecb4a+discontinuity+guard"]["right"],
                               blip["77ecb4a+guard"]["right"], places=3)

        # 3. Indistinguishable zero-gap swap: all arms still leak stale BPM (hard non-identifying limit).
        indist = run_trial(("swap_indistinguishable", 700))
        for arm in ("77ecb4a+guard", "77ecb4a+raw_roi+guard", "77ecb4a+discontinuity+guard"):
            self.assertGreater(indist[arm]["stale_s"], 1.0, arm)

        # 4. Existing safety resets are never weakened (loop, loss, twin miss = 0 stale).
        for sc in ("loop", "loss", "same_place_twin_miss"):
            row = run_trial((sc, 700))
            self.assertEqual(row["77ecb4a+discontinuity+guard"]["stale_s"] +
                             row["77ecb4a+discontinuity+guard"]["new_s"], 0.0, sc)


if __name__ == "__main__":
    unittest.main()
