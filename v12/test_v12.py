"""Offline synthetic unit tests for v0.12. Zero FIT access; never scores an eval control seed."""
import unittest
from unittest.mock import patch

import numpy as np

import adapter as a
import candidate
from compare_expanded import synthetic
import contrast
import features as feat
import head

T = contrast.T
RANKER = None


def tone(seed, rate, strength=.5, kind='smooth'):
    wave = np.sin(2*np.pi*rate/60*T + seed)[:, None, None]
    return synthetic(seed, kind) + strength*wave*np.array([.12, .55, .08])


def realistic_pulse(seed):
    """Synthetic physiological BVP with independent per-ROI drift, HRV drift, 2nd harmonic, and noise."""
    rng = np.random.default_rng(seed)
    dc = np.array([160., 120., 95.]) * rng.uniform(.75, 1.25, (3, 1))
    drift = np.zeros((600, 3, 3))
    for r in range(3):
        t_drift = sum(rng.normal(0, 1.5) * np.sin(2*np.pi*rng.uniform(.05, .22)*T + rng.uniform(0, 6.28))
                      for _ in range(3))
        drift[:, r, :] = t_drift[:, None] * rng.uniform(.8, 1.2, 3)
    noise = rng.normal(0, 1.0, (600, 3, 3))
    noise = np.stack([np.convolve(v, np.ones(5)/np.sqrt(5), 'same')
                      for v in noise.reshape(600, 9).T], 1).reshape(600, 3, 3)
    bvp = np.array([rng.uniform(.20, .42), rng.uniform(.75, .95), rng.uniform(.18, .55)])
    bvp = bvp / np.linalg.norm(bvp)
    rate = rng.uniform(58, 155)
    hr_drift = rng.uniform(-3.5, 3.5)
    angle = 2*np.pi*(rate*T + hr_drift*(T**2/40 - T/2))/60 + rng.uniform(0, 2*np.pi)
    wave = np.sin(angle) + rng.uniform(.05, .28) * np.sin(2*angle + rng.uniform(-.8, .8))
    amp = rng.uniform(.40, 1.15)
    roi_gain = rng.uniform(.65, 1.35, (1, 3, 1))
    rgb = dc[None] + drift + .35*noise + (amp * wave[:, None, None]) * roi_gain * bvp[None, None, :] * (dc[None]/120.)
    return np.maximum(rgb, 5.0), rate


def ranker():
    global RANKER
    if RANKER is None:
        rates = np.linspace(58, 160, 40).astype(int)
        RANKER = a.train.fit([(i, 'avi', 0, f, a.v04.transform(candidate.features(tone(600000+i, f))), [])
                              for i, f in enumerate(rates)])
    return RANKER


class Features(unittest.TestCase):
    def test_frozen_features_exact(self):
        for kind in ('white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600100, kind)
            for old, new in zip(candidate.features(x), feat.features(x)):
                np.testing.assert_array_equal(old, new)

    def test_finite_on_all_synthetic_kinds(self):
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 36, 90):
            an = feat.analyze(synthetic(600105, kind))
            rate, z, agree = feat.evidence(an, ranker())
            self.assertEqual(len(z), head.D)
            self.assertEqual(len(feat.NAMES), head.D)
            self.assertTrue(np.isfinite(z).all(), f'Non-finite feature on {kind}')
            self.assertTrue(0 <= agree <= 5)

    def test_one_bad_subwindow(self):
        x = tone(600101, 90, 1.0)
        x[540:] += 4*np.sin(2*np.pi*140/60*T[540:])[:, None, None]*np.array([.12, .55, .08])
        rate, z, agree = feat.evidence(feat.analyze(x), ranker())
        self.assertLessEqual(abs(rate - 90), 3)
        self.assertGreaterEqual(agree, 4)
        self.assertTrue(np.isfinite(z).all())

    def test_admissible_rules(self):
        for kind in ('flat', 'white', 'shared', 'mix30', 'mix50', 'mix60', 36, 39, 186):
            for seed in range(600200, 600204):
                an = feat.analyze(synthetic(seed, kind))
                rate, _, agree = feat.evidence(an, ranker())
                self.assertFalse(feat.admissible(an, rate, agree))
        an = feat.analyze(tone(600300, 100, 1.0))
        rate, _, agree = feat.evidence(an, ranker())
        self.assertTrue(feat.admissible(an, rate, agree))
        self.assertFalse(feat.admissible(an, rate, 3))

    def test_chrominance_phase_separates_bvp_from_smix_and_shuffled(self):
        """Confirm Beer-Lambert chrominance and zero-overlap phase continuity separate BVP from noise."""
        w = ranker()
        idx_hb3 = feat.NAMES.index('hb_3d_cos')
        idx_inph = feat.NAMES.index('hb_rgb_inphase')
        idx_pc8 = feat.NAMES.index('phase_cont_8x2p5')
        idx_sharp = feat.NAMES.index('sidelobe_sharp')

        pulses, smixes, shufs = [], [], []
        for i in range(80):
            x, true_r = realistic_pulse(610000 + i)
            if i < 40:
                an = feat.analyze(x)
                r, z, ag = feat.evidence(an, w)
                if feat.admissible(an, r, ag) and abs(r - true_r) <= 5:
                    pulses.append(z)
            sh = contrast.shuffled(x, np.random.default_rng(620000 + i))
            an_s = feat.analyze(sh)
            rs, zs, ags = feat.evidence(an_s, w)
            if feat.admissible(an_s, rs, ags):
                shufs.append(zs)
        for i in range(160):
            x = a.fixture(630000 + i, a.HARD[i % 3])
            an = feat.analyze(x)
            r, z, ag = feat.evidence(an, w)
            if feat.admissible(an, r, ag):
                smixes.append(z)

        self.assertGreaterEqual(len(pulses), 30)
        self.assertGreaterEqual(len(smixes), 15)
        self.assertGreaterEqual(len(shufs), 5)
        P, SM, SH = np.array(pulses), np.array(smixes), np.array(shufs)

        # Beer-Lambert 3D cosine & RGB in-phase cleanly separate BVP from smix
        self.assertGreater((P[:, idx_hb3, None] > SM[None, :, idx_hb3]).mean(), 0.95)
        self.assertGreater((P[:, idx_inph, None] > SM[None, :, idx_inph]).mean(), 0.95)
        # Zero-overlap 8x2.5s phase continuity & sidelobe sharpness separate BVP from both smix & shuffled
        self.assertGreater((P[:, idx_pc8, None] > SM[None, :, idx_pc8]).mean(), 0.95)
        self.assertGreater((P[:, idx_pc8, None] > SH[None, :, idx_pc8]).mean(), 0.95)
        self.assertGreater((P[:, idx_sharp, None] > SM[None, :, idx_sharp]).mean(), 0.95)
        self.assertGreater((P[:, idx_sharp, None] > SH[None, :, idx_sharp]).mean(), 0.95)


class Controls(unittest.TestCase):
    def test_shuffle_and_pair(self):
        x = tone(600400, 90, 2.0) + 5*np.sin(T/5)[:, None, None]
        y = contrast.shuffled(x, np.random.default_rng(0))
        slow = contrast.trend(x)
        np.testing.assert_allclose(np.sort((x-slow).reshape(600, 9), 0), np.sort((y-slow).reshape(600, 9), 0))
        noise, pulse_x, rate = contrast.pair(x, np.random.default_rng(3))
        again = contrast.pair(x, np.random.default_rng(3))
        np.testing.assert_array_equal(noise, again[0])
        self.assertTrue(55 <= rate <= 165)

    def test_seeds_strictly_disjoint(self):
        smooth, locked, fresh = set(a.SMOOTH), set(a.LOCKED), set(a.FRESH)
        v11_fresh, v11_smooth = set(a.HARD_V11), set(range(1100000, 1101000))
        self.assertFalse(smooth & locked)
        self.assertFalse(smooth & fresh)
        self.assertFalse(smooth & v11_fresh)
        self.assertFalse(fresh & locked)
        self.assertFalse(fresh & v11_fresh)
        self.assertFalse(fresh & v11_smooth)
        self.assertFalse(fresh & set(range(12000, 12100)))


class BloodTorchHead(unittest.TestCase):
    def test_monotone(self):
        rng = np.random.default_rng(12)
        p = {k: rng.normal(size=s).astype('<f4') for k, s in head.SHAPES.items()}
        x = rng.normal(size=(200, head.D)).astype('<f4')
        for j in range(head.D):
            up = x.copy()
            up[:, j] += 1.0
            self.assertGreaterEqual((head.score(up, p) - head.score(x, p)).min(), -1e-5)

    def test_bloodtorch_parity_with_numpy(self):
        rng = np.random.default_rng(13)
        y = (rng.random(head.N) < .5).astype('<f4')
        x = (rng.normal(size=(head.N, head.D)) + (y[:, None] - .5)*(np.arange(head.D) < 12)).astype('<f4')
        binary = a.binary_path()
        self.assertEqual(a.digest(binary), a.BINARY)
        fitted, stats = head.train(binary, x, y, head.initial())
        self.assertLess(stats['last'], stats['first'])
        q = {k: v.astype(float) for k, v in head.initial().items()}
        first, second = ({k: 0*v for k, v in q.items()} for _ in range(2))
        for step in range(head.STEPS):
            h = x @ q['w']**2 + q['b']
            low = np.minimum(h, 0)
            s = low @ q['v']**2 + x @ q['u']**2 + q['c']
            g = ((1/(1 + np.exp(-s[:, 0])) - y) / head.N)[:, None]
            back = (g @ (q['v']**2).T) * (h < 0)
            grads = dict(
                w=2*q['w']*(x.T @ back), b=back.sum(0),
                v=2*q['v']*(low.T @ g), u=2*q['u']*(x.T @ g), c=g.sum(0),
            )
            clip = min(1.0, 1.0 / (np.sqrt(sum((v**2).sum() for v in grads.values())) + 1e-6))
            rate = .02*(step+1)/20 if step < 20 else .02 - .018*(step-20)/(head.STEPS-20)
            for k in q:
                first[k] = .9*first[k] + .1*grads[k]*clip
                second[k] = .99*second[k] + .01*(grads[k]*clip)**2
                q[k] = q[k]*(1 - .01*rate) - rate*(first[k]/(1 - .9**(step+1)))/(np.sqrt(second[k]/(1 - .99**(step+1))) + 1e-8)
        # Verify exact loss, score, and squared-parameter parity (w, v, u enter squared, so +w/-w near 0 are identical)
        q_f32 = {k: v.astype('<f4') for k, v in q.items()}
        self.assertAlmostEqual(stats['last'], head.loss(x, y, q_f32), places=4)
        sf, sq = head.score(x, fitted), head.score(x, q_f32)
        self.assertGreater(float(np.corrcoef(sf, sq)[0, 1]), 0.9999)
        for k in ('b', 'c'):
            np.testing.assert_allclose(fitted[k], q[k], atol=2e-2)
        for k in ('w', 'v', 'u'):
            np.testing.assert_allclose(fitted[k]**2, q[k]**2, atol=4e-2)
            self.assertLess(float(np.median(np.abs(fitted[k] - q[k]))), 3e-3)


class CalibrationAndLeakage(unittest.TestCase):
    def test_tail_level_immune_to_easy_garbage_tail(self):
        # Pushing easy negative scores much lower must NEVER raise the release threshold,
        # and deeply vetoed scores (s << 0) must not extrapolate above 0 across the min(h, 0) kink.
        base = np.array([1.0, 0.5, 0.0, -1.0, -2.0, -3.0, -4.0, -5.0, -6.0])
        lower_easy = np.array([1.0, 0.5, 0.0, -1.0, -10.0, -20.0, -40.0, -80.0, -120.0])
        self.assertAlmostEqual(a.tail_level(base, 1/3, .05), a.tail_level(lower_easy, 1/3, .05), places=9)
        self.assertGreater(a.tail_level(base, 1/3, .05), base.max())
        # Deeply vetoed negatives stay deeply negative (no linear overshoot to +35)
        vetoed = np.linspace(-100.0, -6.0, 60)
        lvl_v = a.tail_level(vetoed, 0.6, .02)
        self.assertGreater(lvl_v, vetoed.max())
        self.assertLess(lvl_v, -4.0)
        self.assertEqual(a.tail_level([], 1/3, .05), -a.NEVER)
        self.assertAlmostEqual(a.tail_level([-1.0, -2.0], 1/3, .05), 0.0)

    def test_anchor_untouched_and_head_only(self):
        model = {k: np.zeros(s, '<f4') for k, s in head.SHAPES.items()}
        model.update(mean=np.zeros(head.D), scale=np.ones(head.D), level=np.array(-1.0))
        z = np.zeros(head.D)
        self.assertEqual(a.release(dict(v04=77, v12=(120, z, True)), model), 77)
        self.assertEqual(a.head_only(dict(v04=77, v12=(120, z, True)), model), 120)
        self.assertEqual(a.release(dict(v04=None, v12=(120, z, True)), model), 120)
        self.assertIsNone(a.release(dict(v04=None, v12=(120, z, False)), model))
        model['level'] = np.array(1.0)
        self.assertIsNone(a.release(dict(v04=None, v12=(120, z, True)), model))
        self.assertIsNone(a.head_only(dict(v04=77, v12=(120, z, True)), model))

    def test_zero_fold_leakage(self):
        rows = [(r, c, 0, 90, .1, np.full((1,), r), []) for r in a.FIT for c in a.train.CODECS]
        with patch.object(a.candidate, 'features', lambda x: x), \
                patch.object(a.v04, 'transform', lambda x: x), \
                patch.object(a.train, 'fit', lambda kept: frozenset(row[0] % 4 for row in kept)):
            weights = a.rankers(rows)
        self.assertEqual(len(weights), 11)
        seen = []

        def fake(tasks):
            for (kind, value, _), sets in tasks:
                seen.append((kind, None if kind == 'smooth' else int(value[0]), sets))
                yield [dict(v04=None, misses=[], v12=(90, np.zeros(head.D), True)) for _ in sets]

        with patch.object(a, 'measured', fake), \
                patch.object(a.contrast, 'pair', lambda x, rng: (x, x, 90.0)):
            tables = a.table(rows, weights)
        for kind, rank, sets in seen:
            if rank is not None:
                self.assertTrue(all(rank % 4 not in s for s in sets))
        for name, t in tables.items():
            self.assertFalse(set(t['part']) & set(a.outer(name)))
            self.assertEqual(set(t['part']), set(range(4)) - set(a.outer(name)))


if __name__ == '__main__':
    unittest.main()
