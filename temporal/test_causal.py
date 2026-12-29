"""Public fixtures only."""
import unittest

from causal import Observation, Track, bounds, paired


class CausalTest(unittest.TestCase):
    prior = Observation(None, (79,), ((79, 1.),))
    current = Observation(120, (120, 81, 60), ((120, 1.), (81, .75)))

    def test_only_current_peak_can_win(self):
        track = Track()
        self.assertEqual(track.step('a', 0, self.prior), (None, {}))
        new, scores = track.step('a', 1, self.current)
        self.assertEqual(new, 81)
        self.assertEqual(bounds(self.current, scores, 82), [True]*4)
        self.assertEqual(bounds(self.current, scores, 60), [True, False, False, False])
        self.assertEqual(bounds(self.current, scores, 100), [False]*4)
        # Raw previous winner still has full strength despite the override.
        self.assertEqual(track.step('a', 2, self.current)[1][120], 1.5)

    def test_resets(self):
        for session, slot, missing in [('b', 1, False), ('a', 2, False),
                                       ('a', 2, True), ('a', 0, False)]:
            track = Track()
            track.step('a', 0, self.prior)
            if missing:
                self.assertEqual(track.step('a', 1, None), (None, {}))
            self.assertEqual(track.step(session, slot, self.current),
                             (120, {120: 1., 81: .75}))

    def test_bonus_bound_and_tie(self):
        track = Track()
        track.step('a', 0, self.prior)
        tied = Observation(120, (120, 84), ((120, 1.), (84, .5)))
        winner, scores = track.step('a', 1, tied)
        self.assertEqual(winner, 120)
        self.assertEqual(bounds(tied, scores, 84), [True, True, True, False])

    def test_no_recursive_history_or_carry(self):
        track = Track()
        track.step('a', 0, self.prior)
        self.assertEqual(track.step('a', 1, Observation(None, (), ())), (None, {}))
        self.assertEqual(track.step('a', 2, self.current)[0], 120)
        self.assertEqual(track.step('a', 3, None), (None, {}))

    def test_lag_after_change(self):
        rows = [(0, 60, True, 60, 60), (1, 90, True, 90, 61),
                (2, 92, True, 91, 89), (3, 110, False, None, None),
                (4, 130, True, 130, 130), (5, 90, True, 130, 90),
                (6, 110, True, None, None), (7, 110, True, 110, 110)]
        result = paired(rows)
        self.assertEqual(result['single'], dict(hit=1, stale=1, followup=0, delayed=0))
        self.assertEqual(result['sequence'], dict(hit=1, stale=1, followup=1, delayed=1))
        self.assertEqual(result['changes'], 3)
        self.assertEqual(result['accepted_changes'], 2)
        for key in ('resets', 'added', 'removed', 'gains', 'losses'):
            self.assertEqual(result[key], 1)
