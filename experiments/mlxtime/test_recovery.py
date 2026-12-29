"""python -m unittest experiments.mlxtime.test_recovery

Synthetic only. Decoder integration tests require MLX Metal and OpenCV Haar.
"""
import unittest

import numpy as np

from .fresh import FreshDecoder
from .gaps_trial import run as run_trial
from .recovery import BOX_JUMP, BoundedRecovery, ROI_DELTA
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


class RecoveryUnit(unittest.TestCase):
    """Behavior and invariants of BoundedRecovery on the real 77ecb4a decoder."""

    def _make_live_decoder(self, seed=600):
        scene = Scene(seed)
        person = scene.person(72, 90)
        dec = load(LANDED)
        det = ControlledDetector(None)
        f0 = scene.frame(0.0, person)
        real_faces = dec.detector.detectMultiScale(f0[:, :, 1], 1.15, 5, minSize=(30, 30))
        self.assertEqual(len(real_faces), 1)
        det.box = tuple(int(v) for v in real_faces[0])
        dec.detector = det
        rec = BoundedRecovery(dec)
        return scene, person, det, rec

    def _warmup_to_next_check(self, scene, person, rec, min_frames=630):
        """Advance past min_frames until the next frame will trigger Haar detection."""
        i = 0
        row = None
        while i < min_frames or (i / 30) < rec.decoder.detect_at:
            row = rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
            i += 1
        return i, row

    def test_no_retained_imagery(self):
        scene, person, det, rec = self._make_live_decoder(600)
        for i in range(40):
            det.missed = (i == 24)
            rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
        for name, val in vars(rec).items():
            if name == "decoder":
                continue
            if isinstance(val, np.ndarray):
                self.assertLessEqual(val.size, 9, f"Unexpected array retained in {name}: {val.shape}")

    def test_blanks_immediately_on_miss_and_recovers_within_bound(self):
        scene, person, det, rec = self._make_live_decoder(601)
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        self.assertEqual(row["bpm"], 72.0)
        before_origin = rec.decoder.origin

        # Force one 0.24 s miss slot starting right on the Haar check frame.
        det.missed = True
        for i in range(start_i, start_i + 8):
            row = rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
            self.assertIsNone(row["bpm"])
            self.assertEqual(row["status"], "face")
            self.assertEqual(row["rois"], [])
            self.assertEqual(row["trace"], [])

        # Re-acquire cleanly; window origin is preserved and BPM recovers on next evaluation.
        det.missed = False
        recovered = []
        for i in range(start_i + 8, start_i + 45):
            row = rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
            recovered.append(row["bpm"])
        self.assertEqual(rec.decoder.origin, before_origin)
        self.assertIn(72.0, recovered)

    def test_hard_resets_when_gap_exceeds_max_gap(self):
        scene, person, det, rec = self._make_live_decoder(602)
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        self.assertEqual(row["bpm"], 72.0)

        # Force > 0.55 s of missed detections (20 frames = 0.67 s).
        det.missed = True
        for i in range(start_i, start_i + 20):
            row = rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
            self.assertIsNone(row["bpm"])
        self.assertIsNone(rec.decoder.origin)
        self.assertEqual(len(rec.decoder.batch), 0)

        # Returning requires a full 20-second window.
        det.missed = False
        for i in range(start_i + 20, start_i + 120):
            row = rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
            self.assertIsNone(row["bpm"])

    def test_hard_resets_on_empty_frame_even_between_haar_checks(self):
        scene, person, det, rec = self._make_live_decoder(603)
        # Stop right AFTER a Haar check so the next frame does NOT run Haar.
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        row = rec.push(scene.frame(start_i / 30, person), 100.0 + start_i / 30)
        self.assertEqual(row["bpm"], 72.0)

        # Empty wall frame between Haar checks triggers immediate ROI continuity hard reset.
        row = rec.push(scene.frame((start_i + 1) / 30, None), 100.0 + (start_i + 1) / 30)
        self.assertIsNone(row["bpm"])
        self.assertLess(row["progress"], 0.05)

    def test_hard_resets_on_empty_frame_during_short_miss(self):
        scene, person, det, rec = self._make_live_decoder(603)
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        self.assertEqual(row["bpm"], 72.0)

        # Person genuinely leaves frame (empty wall) on a Haar check for only 3 frames.
        det.missed = True
        for i in range(start_i, start_i + 3):
            row = rec.push(scene.frame(i / 30, None), 100.0 + i / 30)
            self.assertIsNone(row["bpm"])
        self.assertIsNone(rec.decoder.origin)
        self.assertEqual(len(rec.decoder.batch), 0)

    def test_hard_resets_on_box_jump_at_reacquisition(self):
        scene, person, det, rec = self._make_live_decoder(604)
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        self.assertEqual(row["bpm"], 72.0)
        orig_box = det.box
        before_id = row["reading_id"]

        # Miss one Haar check (8 frames = 0.267 s), then re-acquire shifted beyond BOX_JUMP.
        det.missed = True
        for i in range(start_i, start_i + 8):
            rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
        self.assertTrue(rec.in_gap)
        det.missed = False
        shift = int(np.ceil((BOX_JUMP + 0.05) * orig_box[2]))
        det.box = (orig_box[0] + shift, orig_box[1], orig_box[2], orig_box[3])
        row = rec.push(scene.frame((start_i + 8) / 30, person), 100.0 + (start_i + 8) / 30)
        self.assertIsNone(row["bpm"])
        self.assertLess(row["progress"], 0.05)
        self.assertGreaterEqual(row["reading_id"], before_id)

    def test_hard_resets_on_roi_color_shift_at_reacquisition(self):
        scene, person, det, rec = self._make_live_decoder(605)
        start_i, row = self._warmup_to_next_check(scene, person, rec)
        self.assertEqual(row["bpm"], 72.0)

        # Miss one Haar check, then re-acquire at exact same box with shifted skin brightness.
        det.missed = True
        for i in range(start_i, start_i + 8):
            rec.push(scene.frame(i / 30, person), 100.0 + i / 30)
        self.assertTrue(rec.in_gap)
        det.missed = False
        shifted_person = dict(person, skin=tuple(c - (ROI_DELTA + 6.0) for c in person["skin"]))
        row = rec.push(scene.frame((start_i + 8) / 30, shifted_person), 100.0 + (start_i + 8) / 30)
        self.assertIsNone(row["bpm"])
        self.assertLess(row["progress"], 0.05)

    def test_monotonic_reading_id_with_fresh_guard(self):
        scene, person, det, rec = self._make_live_decoder(606)
        guard = FreshDecoder(rec)
        ids = []
        for i in range(670):
            t = 100.0 + i / 30
            det.missed = (630 <= i < 655)
            guard.push(scene.frame(i / 30, person), t)
            ids.append(guard.read(t)["reading_id"])
        self.assertTrue(all(b >= a for a, b in zip(ids, ids[1:])))
        self.assertGreater(ids[629], 0)


class RecoveryScenarios(unittest.TestCase):
    """Integration checks on development seed 600 verifying the contrasting mechanisms."""

    def test_dev_seed_contrast(self):
        # 1. Permanent loss: zero stale output in hard reset and recovery.
        loss_row = run_trial(("loss", 600))
        for arm in ("77ecb4a+guard", "77ecb4a+recovery+guard"):
            self.assertEqual(loss_row[arm]["stale_s"] + loss_row[arm]["new_s"], 0.0, arm)

        # 2. Same-place empty-gap switch (even < 0.24 s between Haar checks):
        #    per-frame ROI continuity catches it immediately (0 stale).
        gap_row = run_trial(("same_place_gap", 600))
        self.assertEqual(gap_row["77ecb4a+recovery+guard"]["stale_s"] + gap_row["77ecb4a+recovery+guard"]["new_s"], 0.0)

        # 3. Freeze immediately after a miss: still invalidated (0 stale).
        still_row = run_trial(("miss_then_still", 600))
        self.assertEqual(still_row["77ecb4a+recovery+guard"]["stale_s"] + still_row["77ecb4a+recovery+guard"]["new_s"], 0.0)

        # 4. Exact loop with FreshDecoder + BoundedRecovery: 0 stale output.
        loop_row = run_trial(("loop", 600))
        self.assertEqual(loop_row["77ecb4a+recovery+guard"]["stale_s"] + loop_row["77ecb4a+recovery+guard"]["new_s"], 0.0)

        # 5. Adversarial identical-appearance switch during a miss:
        #    hard reset catches it (0 stale), while non-identity recovery cannot.
        twin_row = run_trial(("same_place_twin_miss", 600))
        self.assertEqual(twin_row["77ecb4a+guard"]["stale_s"] + twin_row["77ecb4a+guard"]["new_s"], 0.0)
        self.assertGreater(twin_row["77ecb4a+recovery+guard"]["stale_s"], 0.0)


if __name__ == "__main__":
    unittest.main()
