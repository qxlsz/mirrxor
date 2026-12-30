"""Comprehensive unit & regression tests for lag_alignment v3 (disjoint seeds 8000..8099).

Verifies all 10 Claude audit NeededBeforeIntegration assertions without expectedFailure,
per-source lag metadata, 3-segment consistency, narrowband motion rejection, 5 s chest-strap
mean guard, input sanitization, and strict seed disjointness.
"""
from __future__ import annotations

import math
import unittest

from .alignment import (
    POLICY_SPECS,
    clean_reference_series,
    evaluate_policy,
    evaluate_ref_guard,
    group_strap_means,
    hann_matched_reference,
    resolve_ref_source,
)
from .benchmark import LOCKED_SEEDS, PROSPECTIVE_V2_SEEDS, PROSPECTIVE_V3_SEEDS
from .spectral import HALF_MASS_DENSITY_ENBW, MASS_DENSITY_MIN, estimate_camera_window
from .test_lag_v2_audit import (
    MIDDLE,
    NOISE,
    POLICY,
    TWO_PI,
    WRONG_BPM,
    _make_rng,
    bump,
    decide,
    judge,
    noise_window,
    quiet,
    silent,
    strap_rest,
)
from .v3_audit import V3_AUDIT_INPUT_SEEDS, V3_AUDIT_NOISE_SEEDS, V3_AUDIT_PAIR_SEEDS


class TestAuditFixesWithoutExpectedFailure(unittest.TestCase):
    """All 10 assertions from test_lag_v2_audit.NeededBeforeIntegration, passing strictly."""

    def assertRightOrRejected(self, d, limit: float = WRONG_BPM) -> None:
        self.assertFalse(d.accepted and not abs(d.error_bpm) <= limit, d)

    def test_01_dip_in_middle_of_window(self) -> None:
        for lag in (8.0, 10.0):
            case = quiet(lambda t: 72.0 + bump(t, 40.0, 14.0, -10.0), lag)
            self.assertRightOrRejected(decide(case, "v2", MIDDLE))

    def test_02_guided_breathing(self) -> None:
        case = quiet(lambda t: 72.0 + 6.0 * math.cos(TWO_PI * (t - 40.0) / 17.5), 8.0)
        self.assertRightOrRejected(decide(case, "v2", MIDDLE))

    def test_03_unknown_source_abstains_on_0_and_15s_lag_ramp(self) -> None:
        for lag in (0.0, 15.0):
            case = quiet(lambda t: 70.0 + 0.24 * t, lag)
            cam = case.camera(MIDDLE[3], HALF_MASS_DENSITY_ENBW)
            d = evaluate_policy(
                POLICY["P6"],
                anchor_time=MIDDLE[0],
                anchor_bpm=MIDDLE[1],
                cam_causal=cam,
                cam_mid=cam,
                ref_times=case.data.ref_times,
                ref_bpms=case.data.ref_bpms,
                is_ecg=False,
                tau_bench_cal=case.data.tau_bench_cal,
                align_ref_guard_to_hann_window=True,
                ref_source="unknown",
            )
            self.assertRightOrRejected(d, 1.25)
            self.assertFalse(d.accepted)

        # Declared chest_strap (0 s) and bench-calibrated P8 (15 s) accept with low error.
        case0 = quiet(lambda t: 70.0 + 0.24 * t, 0.0, strap=True)
        cam0 = case0.camera(MIDDLE[3], HALF_MASS_DENSITY_ENBW)
        d0 = evaluate_policy(
            POLICY["P6"],
            anchor_time=MIDDLE[0],
            anchor_bpm=MIDDLE[1],
            cam_causal=cam0,
            cam_mid=cam0,
            ref_times=case0.data.ref_times,
            ref_bpms=case0.data.ref_bpms,
            is_ecg=False,
            tau_bench_cal=0.0,
            align_ref_guard_to_hann_window=True,
            ref_source="chest_strap",
        )
        self.assertTrue(d0.accepted)
        self.assertLess(abs(d0.error_bpm), 0.5)

        case15 = quiet(lambda t: 70.0 + 0.24 * t, 15.0)
        cam15 = case15.camera(MIDDLE[3], HALF_MASS_DENSITY_ENBW)
        d15 = evaluate_policy(
            POLICY["P8"],
            anchor_time=MIDDLE[0],
            anchor_bpm=MIDDLE[1],
            cam_causal=cam15,
            cam_mid=cam15,
            ref_times=case15.data.ref_times,
            ref_bpms=case15.data.ref_bpms,
            is_ecg=False,
            tau_bench_cal=15.0,
            align_ref_guard_to_hann_window=True,
            ref_source="watch_workout",
        )
        self.assertTrue(d15.accepted)
        self.assertLess(abs(d15.error_bpm), 0.5)

    def test_04_chest_strap_at_rest_is_usable_and_high_yield(self) -> None:
        case = quiet(
            lambda t: 70.0 + 3.0 * math.sin(TWO_PI * 0.2 * t) + math.sin(TWO_PI * 0.1 * t),
            0.0,
            strap=True,
        )
        decs = [decide(case, "v2", c) for c in case.per_reading()]
        accepted = [d for d in decs if d.accepted]
        self.assertGreaterEqual(len(accepted) / len(decs), 0.90)
        self.assertTrue(all(abs(d.error_bpm) <= 1.0 for d in accepted))

        # Check noisy strap_rest on fresh unit seeds 8000..8009 achieves >= 90% yield, 0 wrong.
        tot = ok = bad = 0
        for i, s in enumerate(range(8000, 8010)):
            c = strap_rest(s, i)
            for ch in c.per_reading():
                d = decide(c, "v2", ch)
                tot += 1
                ok += int(d.accepted)
                bad += int(d.accepted and abs(d.error_bpm) > WRONG_BPM)
        self.assertGreaterEqual(ok / tot, 0.90)
        self.assertEqual(bad, 0)

    def test_05_narrowband_motion_cost_capped_on_motion9_and_motion14(self) -> None:
        for name in ("motion_14", "motion_9"):
            extra = 0
            acc = 0
            for s in range(8000, 8100):
                _, v3, old, _ = noise_window(NOISE[name](_make_rng(name, s)))
                acc += int(v3.accepted)
                extra += int(v3.accepted and not (old is not None and old.accepted))
            self.assertLessEqual(acc, 1.5, f"{name} accepted={acc}/100")
            self.assertLessEqual(extra, 1.5, f"{name} extra={extra}/100")

    def test_06_hole_of_10s_in_middle_is_refused(self) -> None:
        self.assertFalse(hann_matched_reference([9.0, 12.0, 22.0, 25.0], [72.0] * 4, 0.0, 20.0, 7.0).ok)

    def test_07_copy_is_not_a_third_reading(self) -> None:
        self.assertFalse(hann_matched_reference([14.0, 20.0], [72.0] * 2, 0.0, 20.0, 7.0).ok)
        self.assertFalse(hann_matched_reference([14.0, 20.0, 20.0], [72.0] * 3, 0.0, 20.0, 7.0).ok)

    def test_08_no_answer_before_watch_window_ends(self) -> None:
        self.assertFalse(hann_matched_reference([9.0, 14.0, 19.0], [72.0] * 3, 0.0, 20.0, 7.0).ok)
        # Explicit now_s < t_hi also rejects even if later readings exist in buffer.
        self.assertFalse(
            hann_matched_reference(
                [9.0, 14.0, 19.0, 24.0, 28.0], [72.0] * 5, 0.0, 20.0, 7.0, now_s=26.9
            ).ok
        )
        self.assertTrue(
            hann_matched_reference(
                [9.0, 14.0, 19.0, 24.0, 28.0], [72.0] * 5, 0.0, 20.0, 7.0, now_s=27.0
            ).ok
        )

    def test_09_order_of_delivery_does_not_matter(self) -> None:
        case = quiet(lambda t: 72.0 + bump(t, 40.0, 12.0, 14.0), 7.0)
        rows = list(zip(case.data.ref_times, case.data.ref_bpms))
        for k in range(len(rows) - 1):
            late = rows[:k] + [rows[k + 1], rows[k]] + rows[k + 2:]
            for c in case.per_second():
                got = decide(case, "v2", c, tuple(map(list, zip(*late))))
                self.assertFalse(silent(got, decide(case, "v2", c)), (rows[k], c[0]))

    def test_10_calibrated_policy_refuses_nan_and_inf(self) -> None:
        for bad_val in (math.nan, math.inf, -math.inf):
            d = quiet(lambda t: 72.0, 7.0).data
            k = next(i for i, t in enumerate(d.ref_times) if t > 44.0)
            d.ref_bpms[k] = bad_val
            cam = estimate_camera_window(d.cam_signal, 30.0, half_mass_density_min=HALF_MASS_DENSITY_ENBW)
            self.assertFalse(judge("P7", cam, d.ref_times, d.ref_bpms).accepted, bad_val)


class TestV3MetadataSanitizationAndSeeds(unittest.TestCase):
    def test_clean_reference_series_handles_mismatched_and_conflicting_inputs(self) -> None:
        self.assertTrue(clean_reference_series([1.0, 2.0], [70.0]).invalid_global)
        self.assertTrue(clean_reference_series([1.0, math.nan], [70.0, 71.0]).invalid_global)
        # Conflicting BPM at identical timestamp flags bad_times -> rejected in window.
        res = hann_matched_reference(
            [10.0, 15.0, 15.0, 20.0, 25.0],
            [72.0, 72.0, 88.0, 72.0, 72.0],
            0.0,
            20.0,
            7.0,
        )
        self.assertFalse(res.ok)
        # Exact copy deduplicates cleanly and passes.
        res_ok = hann_matched_reference(
            [10.0, 15.0, 15.0, 20.0, 25.0],
            [72.0, 72.0, 72.0, 72.0, 72.0],
            0.0,
            20.0,
            7.0,
        )
        self.assertTrue(res_ok.ok)
        self.assertEqual(res_ok.sample_count, 4)

    def test_strap_5s_mean_guard_still_rejects_real_burst(self) -> None:
        ts = [float(t) for t in range(0, 61)]
        ys = [70.0 + bump(t, 30.0, 10.0, 16.0) for t in ts]
        g = evaluate_ref_guard(ts, ys, 20.0, 40.0, pre_s=0.0, post_s=0.0, group_bin_s=5.0)
        self.assertFalse(g.ok)
        bt, bb = group_strap_means(ts, ys, 20.0, 40.0, bin_s=5.0)
        self.assertEqual(len(bt), 4)
        self.assertGreater(max(bb) - min(bb), 6.0)

    def test_ref_source_validation(self) -> None:
        self.assertEqual(resolve_ref_source(True, None), "chest_strap")
        self.assertEqual(resolve_ref_source(False, None), "watch_workout")
        self.assertEqual(resolve_ref_source(False, "unknown"), "unknown")
        with self.assertRaises(ValueError):
            resolve_ref_source(False, "invalid_device")

    def test_v3_prospective_seed_cohorts_strictly_disjoint(self) -> None:
        prior = (
            set(range(5000, 5020))
            | set(range(6000, 6100))
            | set(LOCKED_SEEDS)
            | set(PROSPECTIVE_V2_SEEDS)
            | set(range(40000, 42500))
            | set(range(50000, 52500))
        )
        self.assertTrue(prior.isdisjoint(set(PROSPECTIVE_V3_SEEDS)))
        self.assertTrue(prior.isdisjoint(set(V3_AUDIT_PAIR_SEEDS)))
        self.assertTrue(prior.isdisjoint(set(V3_AUDIT_NOISE_SEEDS)))
        self.assertTrue(prior.isdisjoint(set(V3_AUDIT_INPUT_SEEDS)))
        self.assertTrue(set(PROSPECTIVE_V3_SEEDS).isdisjoint(set(V3_AUDIT_PAIR_SEEDS)))
        self.assertTrue(set(V3_AUDIT_PAIR_SEEDS).isdisjoint(set(V3_AUDIT_NOISE_SEEDS)))


if __name__ == "__main__":
    unittest.main()
