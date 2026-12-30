"""Unit & invariant tests for the five-state primary-face lock prototype."""

from __future__ import annotations

import unittest

from experiments.multiface_lock.benchmark import run_benchmark
from experiments.multiface_lock.lock import (
    Box,
    FaceDetection,
    LockConfig,
    LockState,
    PrimaryFaceLock,
    box_edge_distance,
    box_iou,
)


class TestGeometry(unittest.TestCase):
    def test_iou_and_edge_distance(self) -> None:
        a = Box(100.0, 100.0, 100.0, 100.0)
        b = Box(100.0, 100.0, 100.0, 100.0)
        self.assertAlmostEqual(box_iou(a, b), 1.0)
        self.assertAlmostEqual(box_edge_distance(a, b), 0.0)

        c = Box(230.0, 100.0, 100.0, 100.0)
        self.assertAlmostEqual(box_iou(a, c), 0.0)
        self.assertAlmostEqual(box_edge_distance(a, c), 30.0)


class TestStateMachineInvariants(unittest.TestCase):
    def _lock_primary(self, lock: PrimaryFaceLock, box: Box, t0: float = 0.0) -> float:
        t = t0
        for _ in range(4):
            out = lock.step(t, [FaceDetection(box, 0.95)], is_detector_tick=True)
            t += 0.24
        self.assertEqual(out.lock_state, LockState.LOCKED.value)
        return t

    def test_five_state_lifecycle_and_epoch_monotonicity(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(240.0, 160.0, 160.0, 190.0)

        # UNLOCKED when no face
        o0 = lock.step(0.0, [], is_detector_tick=True)
        self.assertEqual(o0.lock_state, LockState.UNLOCKED.value)
        self.assertEqual(o0.identity_epoch, 0)
        self.assertIsNone(o0.primary_box)

        # UNLOCKED -> ACQUIRING -> LOCKED
        o1 = lock.step(0.24, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(o1.lock_state, LockState.ACQUIRING.value)
        lock.step(0.48, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        o3 = lock.step(0.72, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(o3.lock_state, LockState.LOCKED.value)
        self.assertEqual(o3.identity_epoch, 1)

        # LOCKED -> OCCLUDED_COAST -> LOCKED (brief 0.30s occlusion keeps epoch=1)
        oc1 = lock.step(0.96, [], is_detector_tick=True)
        self.assertEqual(oc1.lock_state, LockState.OCCLUDED_COAST.value)
        self.assertEqual(oc1.identity_epoch, 1)
        self.assertIsNotNone(oc1.primary_box)

        re1 = lock.step(1.20, [FaceDetection(primary, 0.95)], is_detector_tick=True)
        self.assertEqual(re1.lock_state, LockState.LOCKED.value)
        self.assertEqual(re1.identity_epoch, 1)

        # Long occlusion (>0.50s) -> REACQUIRE_OR_RESET -> identity_epoch bumps!
        lock.step(1.44, [], is_detector_tick=True)
        lock.step(1.68, [], is_detector_tick=True)
        rst = lock.step(1.96, [], is_detector_tick=True)
        self.assertEqual(rst.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(rst.identity_epoch, 2)
        self.assertIsNone(rst.primary_box)
        self.assertFalse(rst.window_valid)

        # Cooldown -> UNLOCKED -> ACQUIRING -> LOCKED (epoch = 3 > 1)
        u = lock.step(2.24, [], is_detector_tick=True)
        self.assertEqual(u.lock_state, LockState.UNLOCKED.value)
        t = self._lock_primary(lock, primary, t0=2.48)
        self.assertGreater(lock.identity_epoch, 2)
        self.assertGreater(t, 2.48)

    def test_persistent_35pct_background_face_recovers(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(220.0, 150.0, 160.0, 190.0)
        # 35% area background coworker cleanly separated on the right
        bg_35 = Box(460.0, 170.0, 94.6, 112.4)
        self.assertAlmostEqual(bg_35.area / primary.area, 0.35, places=2)

        valid_seen = False
        for i in range(int(25 * 30)):
            t = i / 30.0
            tick = (i % 7 == 0)
            out = lock.step(
                t,
                [FaceDetection(primary, 0.94), FaceDetection(bg_35, 0.90)],
                is_detector_tick=tick,
            )
            if out.window_valid:
                valid_seen = True
        self.assertTrue(valid_seen)
        self.assertEqual(lock.identity_epoch, 1)
        self.assertGreater(lock.ignored_background_faces, 50)

    def test_overlap_forces_immediate_fail_closed_reset(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(240.0, 160.0, 160.0, 190.0)
        t = self._lock_primary(lock, primary, t0=0.0)
        ep_before = lock.identity_epoch

        # Even a small overlapping face (IoU > 0.05) triggers immediate fail-closed reset
        overlapping = Box(340.0, 180.0, 100.0, 120.0)
        self.assertGreater(box_iou(primary, overlapping), 0.05)
        out = lock.step(
            t,
            [FaceDetection(primary, 0.95), FaceDetection(overlapping, 0.90)],
            is_detector_tick=True,
        )
        self.assertEqual(out.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(out.reason, "overlapping_faces")
        self.assertGreater(out.identity_epoch, ep_before)
        self.assertFalse(out.window_valid)

    def test_peer_foreground_intrusion_fails_closed_immediately(self) -> None:
        lock = PrimaryFaceLock(LockConfig())
        primary = Box(240.0, 160.0, 160.0, 190.0)
        t = self._lock_primary(lock, primary, t0=0.0)
        ep_before = lock.identity_epoch

        # Non-overlapping peer-sized foreground intruder (>= 75% primary area)
        peer_intruder = Box(20.0, 160.0, 155.0, 185.0)
        self.assertEqual(box_iou(primary, peer_intruder), 0.0)
        self.assertGreaterEqual(peer_intruder.area / primary.area, 0.75)
        out = lock.step(
            t,
            [FaceDetection(primary, 0.95), FaceDetection(peer_intruder, 0.94)],
            is_detector_tick=True,
        )
        self.assertEqual(out.lock_state, LockState.REACQUIRE_OR_RESET.value)
        self.assertEqual(out.reason, "peer_foreground_intrusion")
        self.assertGreater(out.identity_epoch, ep_before)

    def test_determinism_across_repeated_benchmark_runs(self) -> None:
        r1 = run_benchmark(write_path=None)
        r2 = run_benchmark(write_path=None)
        self.assertEqual(r1["results_sha256"], r2["results_sha256"])
        self.assertTrue(r1["gates"]["ALL_GATES_PASSED"])


if __name__ == "__main__":
    unittest.main()
