"""Cases 1-4. Signal quality, band edge, amplitude and blockiness on synthetic input.

Tests named control_* are positive controls and must pass. Tests marked
expectedFailure assert the correct behaviour that the current gates do not
deliver. Tests named pinned_* record current behaviour so a change is visible.
They do not endorse it.
"""
import unittest

import numpy as np

import mirror
from compression.synthetic import BASE, batch, flat, grid, smooth, tone, white

SEED = 20261228
TRIALS = 300
NULL_TARGET = .05  # Test criterion for signal-free windows. Not a production threshold.


def estimate(colors):
    spectra, quality, flags = mirror.analyze(0, 20, batch(colors))
    return None if flags else int(mirror.BPM[spectra[:, 0].argmax()]), quality, flags


def null_acceptance(noise):
    rng = np.random.default_rng(SEED)
    return sum(estimate(BASE + noise(rng))[0] is not None for _ in range(TRIALS)) / TRIALS


class NullAcceptance(unittest.TestCase):
    """Case 1. Windows that contain no pulse must abstain."""

    def test_control_pulse_in_noise(self):
        for bpm in (50, 84, 120, 165):
            rng = np.random.default_rng(SEED)
            for _ in range(25):
                got, _, flags = estimate(tone(bpm, .3) + white(rng))
                self.assertEqual(flags, [])
                self.assertLessEqual(abs(got - bpm), 2)

    def test_control_static(self):
        self.assertEqual(estimate(flat()), (None, 0., ["insufficient_signal"]))

    @unittest.expectedFailure
    def test_white_noise_abstains(self):
        self.assertLessEqual(null_acceptance(white), NULL_TARGET)

    @unittest.expectedFailure
    def test_smoothed_noise_abstains(self):
        self.assertLessEqual(null_acceptance(lambda rng: smooth(rng, .8)), NULL_TARGET)

    @unittest.expectedFailure
    def test_heavily_smoothed_noise_abstains(self):
        self.assertLessEqual(null_acceptance(lambda rng: smooth(rng, .95)), NULL_TARGET)

    def test_pinned_null_acceptance_does_not_grow(self):
        # Measured 87, 169 and 246 of 300 with numpy 1.26.4. Ceilings allow five windows.
        self.assertLessEqual(null_acceptance(white), 92/TRIALS)
        self.assertLessEqual(null_acceptance(lambda rng: smooth(rng, .8)), 174/TRIALS)
        self.assertLessEqual(null_acceptance(lambda rng: smooth(rng, .95)), 251/TRIALS)


class BandEdge(unittest.TestCase):
    """Case 2. Periodic energy outside 42-180 BPM must not become an estimate."""

    def test_control_in_band_near_edges(self):
        for bpm in (45, 177):
            self.assertEqual(estimate(tone(bpm))[0], bpm)

    @unittest.expectedFailure
    def test_below_band_36_abstains(self):
        self.assertIsNone(estimate(tone(36))[0])

    @unittest.expectedFailure
    def test_below_band_39_abstains(self):
        self.assertIsNone(estimate(tone(39))[0])

    @unittest.expectedFailure
    def test_above_band_186_abstains(self):
        self.assertIsNone(estimate(tone(186))[0])

    def test_pinned_out_of_band_lands_on_edge(self):
        self.assertEqual([estimate(tone(bpm))[0] for bpm in (36, 39, 186)], [43, 42, 179])


class AmplitudeFloor(unittest.TestCase):
    """Case 3. Where the 0.0001 POS amplitude gate actually sits."""

    def test_control_quantised_away(self):
        # A 0.4 grey-level pulse rounded to 8 bits leaves no signal.
        self.assertEqual(estimate(np.round(tone(84, .4)))[2], ["insufficient_signal"])

    def test_control_survives_quantisation(self):
        self.assertEqual(estimate(np.round(tone(84, .6)))[0], 84)

    def test_pinned_floor_between_005_and_01_grey_levels(self):
        self.assertEqual(estimate(tone(84, .01))[0], 84)
        self.assertEqual(estimate(tone(84, .005))[2], ["insufficient_signal"])


class Blockiness(unittest.TestCase):
    """Case 4. The 8-pixel edge detector and its blind spots (threshold 3)."""

    def test_control_aligned_grid(self):
        self.assertGreater(mirror.blockiness(grid(30)), 3)
        self.assertGreater(mirror.blockiness(grid(30, 16)), 3)

    def test_control_smooth_noisy_image(self):
        rng = np.random.default_rng(1)
        ramp = np.add.outer(np.arange(128), np.arange(128))/4
        image = np.clip(100 + ramp + rng.normal(0, 4, (128, 128)), 0, 255).astype(np.uint8)
        self.assertLess(mirror.blockiness(image), 3)

    @unittest.expectedFailure
    def test_shifted_grid_flagged(self):
        # Crop or resize moves block edges off the frame's 8-pixel grid.
        self.assertGreater(mirror.blockiness(grid(30, offset=3)), 3)

    @unittest.expectedFailure
    def test_large_block_grid_flagged(self):
        # 64-pixel coding units, as in HEVC and AV1.
        self.assertGreater(mirror.blockiness(grid(30, 64)), 3)

    def test_pinned_step_floor(self):
        self.assertGreater(mirror.blockiness(grid(4)), 3)
        self.assertLess(mirror.blockiness(grid(3)), 3)


if __name__ == "__main__":
    unittest.main()
