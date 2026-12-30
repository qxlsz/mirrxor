"""Generated inputs only. Never reads FIT and never scores a control seed used for evaluation."""
import unittest
from unittest.mock import patch

import numpy as np

import adapter as a
import candidate
from compare_expanded import synthetic
import contrast
import evidence
import head

T = contrast.T
RANKER = None


def tone(seed, rate, strength=.5, kind='smooth'):
    wave = np.sin(2*np.pi*rate/60*T + seed)[:, None, None]
    return synthetic(seed, kind) + strength*wave*np.array([.12, .55, .08])


def ranker():
    """A v0.4-shaped ranker fitted on invented tones."""
    global RANKER
    if RANKER is None:
        rates = np.linspace(58, 160, 40).astype(int)
        RANKER = a.train.fit([(i, 'avi', 0, f, a.v04.transform(candidate.features(tone(600000+i, f))), [])
                              for i, f in enumerate(rates)])
    return RANKER


class Evidence(unittest.TestCase):
    def test_frozen_features(self):
        for kind in ('white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600100, kind)
            for old, new in zip(candidate.features(x), evidence.features(x)):
                np.testing.assert_array_equal(old, new)

    def test_one_bad_subwindow(self):
        # A strong rhythm at another rate in the last 4 s reaches only the last sub-windows.
        x = tone(600101, 90, 1.)
        x[540:] += 4*np.sin(2*np.pi*140/60*T[540:])[:, None, None]*np.array([.12, .55, .08])
        rate, z, agree = evidence.evidence(evidence.analyze(x), ranker())
        self.assertLessEqual(abs(rate-90), 3)
        self.assertGreaterEqual(agree, 4)
        self.assertEqual(len(z), head.D)
        self.assertEqual(len(evidence.NAMES), head.D)

    def test_rules(self):
        for kind in ('flat', 'white', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186):
            for seed in range(600200, 600204):
                analysis = evidence.analyze(synthetic(seed, kind))
                for sub in (True, False):
                    rate, _, agree = evidence.evidence(analysis, ranker(), sub)
                    self.assertFalse(evidence.admissible(analysis, rate, agree))
        analysis = evidence.analyze(tone(600300, 100, 1.))
        rate, _, agree = evidence.evidence(analysis, ranker())
        self.assertTrue(evidence.admissible(analysis, rate, agree))
        self.assertFalse(evidence.admissible(analysis, rate, 3))

    def test_contrast_is_local(self):
        flat, low = np.ones(901), np.exp(-np.arange(901)/60)
        for power in (flat, low):
            raised = power.copy()
            raised[99:102] *= 20
            self.assertLess(evidence.contrast(power, 100, 3, 12, 40), .1)
            self.assertAlmostEqual(evidence.contrast(raised, 100, 3, 12, 40), np.log(20), delta=.1)


    def test_colour(self):
        wave = np.sin(2*np.pi*90/60*T)
        for colour, low, high in (([.12, .55, .08], .98, 1), ([.5, .1, -.4], -1, -.9)):
            x = np.full((600, 3, 3), 120.) + wave[:, None, None]*np.array(colour)
            value = evidence.in_phase(evidence.chroma(x), 90)
            self.assertTrue(low <= value <= high+1e-9, value)


class Controls(unittest.TestCase):
    def test_shuffle(self):
        x = tone(600400, 90, 2.) + 5*np.sin(T/5)[:, None, None]
        y = contrast.shuffled(x, np.random.default_rng(0))
        slow = contrast.trend(x)
        np.testing.assert_allclose(np.sort((x-slow).reshape(600, 9), 0), np.sort((y-slow).reshape(600, 9), 0))
        old, new = (abs(np.corrcoef(v[20:, 1, 1], v[:-20, 1, 1])[0, 1]) for v in (x-slow, y-slow))
        self.assertGreater(old, .5)
        self.assertLess(new, .35)

    def test_pair(self):
        x = tone(600500, 90)
        noise, pulse, rate = contrast.pair(x, np.random.default_rng(3))
        again = contrast.pair(x, np.random.default_rng(3))
        np.testing.assert_array_equal(noise, again[0])
        self.assertTrue(55 <= rate <= 165)
        power = abs(np.fft.rfft((pulse-noise)[:, 0, 1]*np.hanning(600), 1800))**2
        self.assertLessEqual(abs(int(power[40:200].argmax())+40-rate), 3)

    def test_seeds_disjoint(self):
        used = set(a.SMOOTH)
        self.assertFalse(used & (set(a.LOCKED) | set(a.FRESH)))
        self.assertFalse(set(a.FRESH) & set(range(12000, 12100)))
        x = a.training_noise(a.SMOOTH[0])
        np.testing.assert_array_equal(x, synthetic(a.SMOOTH[0], 'smooth'))
        self.assertGreater(np.corrcoef(a.training_noise(a.SMOOTH[1])[:, 0, 1], a.training_noise(a.SMOOTH[1])[:, 1, 1])[0, 1],
                           np.corrcoef(x[:, 0, 1], x[:, 1, 1])[0, 1])


class Head(unittest.TestCase):
    def test_monotone(self):
        rng = np.random.default_rng(5)
        p = {k: rng.normal(size=s).astype('<f4') for k, s in head.SHAPES.items()}
        x = rng.normal(size=(200, head.D)).astype('<f4')
        for j in range(head.D):
            up = x.copy()
            up[:, j] += 1
            self.assertGreaterEqual((head.score(up, p)-head.score(x, p)).min(), -1e-5)

    def test_bloodtorch_against_numpy(self):
        rng = np.random.default_rng(6)
        y = (rng.random(head.N) < .5).astype('<f4')
        x = (rng.normal(size=(head.N, head.D)) + (y[:, None]-.5)*(np.arange(head.D) < 8)).astype('<f4')
        binary = a.ROOT/'v11'
        self.assertEqual(a.digest(binary), a.BINARY)
        fitted, _ = head.train(binary, x, y, head.initial())
        q = {k: v.astype(float) for k, v in head.initial().items()}
        first, second = ({k: 0*v for k, v in q.items()} for _ in range(2))
        for step in range(head.STEPS):
            h = x @ q['w']**2 + q['b']
            low = np.minimum(h, 0)
            s = low @ q['v']**2 + x @ q['u']**2 + q['c']
            g = ((1/(1+np.exp(-s[:, 0])) - y)/head.N)[:, None]
            back = (g @ (q['v']**2).T)*(h < 0)
            grads = dict(w=2*q['w']*(x.T @ back), b=back.sum(0), v=2*q['v']*(low.T @ g), u=2*q['u']*(x.T @ g), c=g.sum(0))
            clip = min(1, 1/(np.sqrt(sum((v**2).sum() for v in grads.values()))+1e-6))
            rate = .02*(step+1)/20 if step < 20 else .02-.018*(step-20)/(head.STEPS-20)
            for k in q:
                first[k] = .9*first[k] + .1*grads[k]*clip
                second[k] = .99*second[k] + .01*(grads[k]*clip)**2
                q[k] = q[k]*(1-.01*rate) - rate*(first[k]/(1-.9**(step+1)))/(np.sqrt(second[k]/(1-.99**(step+1)))+1e-8)
        for k in q:
            np.testing.assert_allclose(fitted[k], q[k], atol=2e-3)


class Release(unittest.TestCase):
    def test_level(self):
        x = np.random.default_rng(7).normal(size=60)
        levels = []
        for budget in (.1, .03, .01):
            with patch.object(a, 'BUDGET', budget):
                levels.append(a.tail_level(x, 1/3))
        self.assertTrue(x.max() <= levels[0] <= levels[1] <= levels[2])
        self.assertGreater(levels[1], x.max())
        self.assertEqual(a.tail_level(x[:4], 1/3), a.NEVER)

    def test_anchor(self):
        model = {k: np.zeros(s, '<f4') for k, s in head.SHAPES.items()}
        model.update(mean=np.zeros(head.D), scale=np.ones(head.D), level=np.array(-1.))
        z = np.zeros(head.D)
        self.assertEqual(a.release(dict(v04=77, consensus=(120, z, True)), 'consensus', model), 77)
        self.assertEqual(a.release(dict(v04=None, consensus=(120, z, True)), 'consensus', model), 120)
        self.assertIsNone(a.release(dict(v04=None, consensus=(120, z, False)), 'consensus', model))
        model['level'] = np.array(1.)
        self.assertIsNone(a.release(dict(v04=None, consensus=(120, z, True)), 'consensus', model))

    def test_no_held_out_group(self):
        """Every ranker and every training row of a model excludes the groups that model scores."""
        rows = [(r, c, 0, 90, .1, np.full((1,), r), []) for r in a.FIT for c in a.train.CODECS]
        with patch.object(a.candidate, 'features', lambda x: x), patch.object(a.v04, 'transform', lambda x: x), \
                patch.object(a.train, 'fit', lambda kept: frozenset(row[0] % 4 for row in kept)):
            weights = a.rankers(rows)
        self.assertEqual(len(weights), 11)
        for left_out, used in weights.items():
            self.assertEqual(used, frozenset(range(4))-left_out)
        seen = []

        def fake(tasks):
            for (kind, value, key), sets in tasks:
                seen.append((kind, None if kind == 'smooth' else int(value[0]), sets))
                yield [dict(v04=None, consensus=(90, np.zeros(head.D), True), whole=(90, np.zeros(head.D), True))
                       for _ in sets]

        with patch.object(a, 'measured', fake), \
                patch.object(a.contrast, 'pair', lambda x, rng: (x, x, 90.)):
            tables = a.table(rows, weights)
        for kind, rank, sets in seen:
            if rank is not None:
                self.assertTrue(all(rank % 4 not in s for s in sets))
        for (name, _), t in tables.items():
            self.assertFalse(set(t['part']) & set(a.outer(name)))
            self.assertEqual(set(t['part']), set(range(4))-set(a.outer(name)))


if __name__ == '__main__':
    unittest.main()
