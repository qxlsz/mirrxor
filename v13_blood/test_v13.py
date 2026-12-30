"""Offline synthetic unit tests for v0.13. Zero FIT access; never scores an eval control seed."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

import adapter as a
import candidate
from compare_expanded import synthetic
import contrast
import features as feat
import head
import redteam as rt

T = contrast.T
RANKER = None


def tone(seed, rate, strength=.5, kind='smooth'):
    wave = np.sin(2*np.pi*rate/60*T + seed)[:, None, None]
    return synthetic(seed, kind) + strength*wave*np.array([.12, .55, .08])


def realistic_pulse(seed, low_common=False):
    """Synthetic physiological BVP with independent per-ROI drift, HRV drift, 2nd harmonic, and noise."""
    rng = np.random.default_rng(seed)
    dc = np.array([160., 120., 95.]) * rng.uniform(.75, 1.25, (3, 1))
    drift = np.zeros((600, 3, 3))
    drift_scale = 3.5 if low_common else 1.5
    for r in range(3):
        t_drift = sum(rng.normal(0, drift_scale) * np.sin(2*np.pi*rng.uniform(.05, .22)*T + rng.uniform(0, 6.28))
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
    amp = rng.uniform(.25, .60)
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

    def test_admissible_restores_upper_spatial_limit(self):
        # Upper common > 0.90 (e.g. still face under global flickering lamp) MUST be refused!
        for cell in ('green moderate', 'magenta moderate', 'green weak', 'cyan moderate'):
            high_common = 0
            for i in range(20):
                x, _ = rt.make_still_cell(cell, 9000 + i)
                an = feat.analyze(x)
                r, _, ag = feat.evidence(an, ranker())
                if an[0][7] > 0.90:
                    high_common += 1
                    self.assertFalse(feat.admissible(an, r, ag), f'Still face {cell} leaked past common<=0.90!')
            self.assertGreaterEqual(high_common, 15)
        # Locked positive tones (60, 90, 120) must still be admitted!
        for kind in (60, 90, 120):
            for seed in range(600300, 600305):
                an = feat.analyze(synthetic(seed, kind))
                r, _, ag = feat.evidence(an, ranker())
                self.assertTrue(feat.admissible(an, r, ag))
        # Low-common (< 0.45) realistic pulses remain admitted!
        low_admitted = 0
        for i in range(20):
            x, true_r = realistic_pulse(605000 + i, low_common=True)
            an = feat.analyze(x)
            r, _, ag = feat.evidence(an, ranker())
            if an[0][7] < 0.45 and feat.admissible(an, r, ag) and abs(r - true_r) <= 5:
                low_admitted += 1
        self.assertGreaterEqual(low_admitted, 10)

    def test_beer_lambert_rejects_colored_lamps_and_slow_hearts(self):
        """Confirm signed Beer-Lambert & amplitude features separate BVP from colored lamps & slow hearts."""
        w = ranker()
        idx_slc = feat.NAMES.index('hb_signed_lum_coh')
        idx_scl = feat.NAMES.index('hb_signed_chroma_lum')
        idx_minrb = feat.NAMES.index('hb_min_rb_margin')
        idx_hor = feat.NAMES.index('hb_over_red')
        idx_redb = feat.NAMES.index('phys_red_bound')
        idx_sub = feat.NAMES.index('subharm_dom')

        pulses = []
        for i in range(40):
            x, tr = realistic_pulse(610000 + i)
            an = feat.analyze(x)
            r, z, ag = feat.evidence(an, w)
            if feat.admissible(an, r, ag) and abs(r - tr) <= 5:
                pulses.append(z)
        P = np.array(pulses)
        self.assertGreaterEqual(len(P), 25)

        # Collect drifting-face lamps (with common <= 0.90) for magenta, cyan, green moderate, green weak
        def sample_lamps(col, lo, hi, n=30):
            out = []
            for i in range(n):
                rng = np.random.default_rng([615000, int(col[0]*100), int(col[1]*100), int(col[2]*100), i])
                lvl, sig = rt._still(rng, i % 4 == 3, independent_drift=True)
                lit, bpm, _ = rt._lamp(rng, col, (lo, hi))
                x = np.clip(lvl * lit + rng.normal(0, sig, (600, 3, 3)), 1, 254)
                an = feat.analyze(x)
                r, z, ag = feat.evidence(an, w)
                if abs(r - bpm) <= 5:
                    out.append(z)
            return np.array(out)

        MAG = sample_lamps((1.3, 0.7, 1.3), 0.003, 0.02)
        CYA = sample_lamps((0.4, 1.2, 1.2), 0.003, 0.02)
        GRN_M = sample_lamps((0.7, 1.3, 0.7), 0.01, 0.03)
        GRN_W = sample_lamps((0.7, 1.3, 0.7), 0.002, 0.01)

        # Magenta has strictly negative signed luminance-chrominance coherence (vs ~+1 for blood)
        self.assertGreater((P[:, idx_slc, None] > MAG[None, :, idx_slc]).mean(), 0.99)
        self.assertLess(float(np.median(MAG[:, idx_scl])), -0.10)
        # Cyan has near-zero min(m_GR, m_GB) (vs ~+0.5 for blood)
        self.assertGreater((P[:, idx_minrb, None] > CYA[None, :, idx_minrb]).mean(), 0.98)
        # Green moderate is hammered by BOTH hb_over_red AND phys_red_bound
        self.assertGreater((P[:, idx_hor, None] > GRN_M[None, :, idx_hor]).mean(), 0.85)
        self.assertGreater((P[:, idx_redb, None] > GRN_M[None, :, idx_redb]).mean(), 0.98)
        # Green weak still cleanly separated on hb_over_red and hb_signed_chroma_lum
        self.assertGreater((P[:, idx_hor, None] > GRN_W[None, :, idx_hor]).mean(), 0.85)
        self.assertGreater((P[:, idx_scl, None] > GRN_W[None, :, idx_scl]).mean(), 0.85)

        # Slow hearts (34-44 BPM with strong 2nd harmonic) have low subharm_dom when doubled!
        slows = []
        for i in range(60):
            x, bpm = rt._slow_heart(np.random.default_rng([618000, i]), 'slow 34-44 strong', i)
            an = feat.analyze(x)
            r, z, ag = feat.evidence(an, w)
            if r >= 66 and abs(r - 2 * bpm) <= 6:
                slows.append(z)
        self.assertGreaterEqual(len(slows), 15)
        SH = np.array(slows)
        self.assertGreater((P[:, idx_sub, None] > SH[None, :, idx_sub]).mean(), 0.95)


class ControlsAndSeeds(unittest.TestCase):
    def test_seeds_strictly_disjoint(self):
        pools = [
            set(a.LOCKED),
            set(a.FRESH),
            set(a.HARD_V11),
            set(a.SMOOTH),
            set(a.SYNTH_LAMP),
            set(a.SYNTH_AR2),
            set(range(1200000, 1201000)),
            set(range(1210000, 1210100)),
            set(range(1390000, 1390300)),
        ]
        for i in range(len(pools)):
            for j in range(i + 1, len(pools)):
                self.assertFalse(pools[i] & pools[j], f'Seed overlap between pool {i} and {j}')


class BloodTorchHead(unittest.TestCase):
    def test_monotone(self):
        rng = np.random.default_rng(13)
        p = {k: rng.normal(size=s).astype('<f4') for k, s in head.SHAPES.items()}
        x = rng.normal(size=(200, head.D)).astype('<f4')
        for j in range(head.D):
            up = x.copy()
            up[:, j] += 1.0
            self.assertGreaterEqual((head.score(up, p) - head.score(x, p)).min(), -1e-5)

    def test_bloodtorch_parity_with_numpy(self):
        rng = np.random.default_rng(13)
        y = (rng.random(head.N) < .5).astype('<f4')
        x = (rng.normal(size=(head.N, head.D)) + (y[:, None] - .5)*(np.arange(head.D) < 16)).astype('<f4')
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
        q_f32 = {k: v.astype('<f4') for k, v in q.items()}
        self.assertAlmostEqual(stats['last'], head.loss(x, y, q_f32), delta=5e-4)
        sf, sq = head.score(x, fitted), head.score(x, q_f32)
        self.assertGreater(float(np.corrcoef(sf, sq)[0, 1]), 0.999)


class CalibrationAndStrictZeroLeakage(unittest.TestCase):
    def test_tail_and_lamp_levels(self):
        base = np.array([1.0, 0.5, 0.0, -1.0, -2.0, -3.0, -4.0, -5.0, -6.0])
        lower_easy = np.array([1.0, 0.5, 0.0, -1.0, -10.0, -20.0, -40.0, -80.0, -120.0])
        self.assertAlmostEqual(a.tail_level(base, 1/3, .05), a.tail_level(lower_easy, 1/3, .05), places=9)
        # lamp_level is robust to 1 extreme outlier among 200 rejected lamps
        lamps = np.concatenate([np.full(199, -5.0), [8.0]])
        lvl = a.lamp_level(lamps, q=0.99, margin=0.35)
        self.assertLess(lvl, 0.0)

    def test_strict_nested_zero_leakage_and_swap_invariance(self):
        """Verify BOTH outer held-out fold AND inner calibration group have ZERO leakage."""
        rows = [(r, c, 0, 90, .1, np.full((1,), r), []) for r in a.FIT for c in a.train.CODECS]
        with patch.object(a.candidate, 'features', lambda x: x), \
                patch.object(a.v04, 'transform', lambda x: x), \
                patch.object(a.train, 'fit', lambda kept: frozenset(row[0] % 4 for row in kept)):
            weights = a.rankers(rows)
        self.assertEqual(len(weights), 11)

        def fake_measured(tasks):
            for (kind, value, _), sets in tasks:
                rank = None if kind in ('smooth', 'synth_lamp', 'synth_ar2') else int(value[0])
                out = []
                for s in sets:
                    # Encode the ranker's training groups directly into z[0] so any leakage is visible!
                    val = float(sum(1 << g for g in s))
                    out.append(dict(v04=None, misses=[], v13=(90, np.full(head.D, val), True)))
                yield out

        with patch.object(a, 'measured', fake_measured), \
                patch.object(a.contrast, 'pair', lambda x, rng: (x, x, 90.0)):
            tables = a.table(rows, weights)

        for name, bundle in tables.items():
            O = set(a.outer(name))
            # 1. Outer table contains NO participant from O, and NO ranker ever saw O
            self.assertFalse(set(bundle['outer']['part']) & O)
            for row_mask in bundle['outer']['z'][:, 0]:
                seen_groups = {g for g in range(4) if int(row_mask) & (1 << g)}
                self.assertFalse(seen_groups & O)
            # 2. Inner table for calibration group c NEVER used a ranker that saw O OR c!
            for c, t_in in bundle['inner'].items():
                self.assertNotIn(c, O)
                self.assertFalse(set(t_in['part']) & O)
                for row_mask in t_in['z'][:, 0]:
                    seen_groups = {g for g in range(4) if int(row_mask) & (1 << g)}
                    self.assertFalse(seen_groups & O, f'{name} inner[{c}] saw outer {O}!')
                    self.assertNotIn(c, seen_groups, f'{name} inner[{c}] saw cal group {c}!')

    def test_end_to_end_swap_invariance_bit_identical(self):
        """Replace all data of group 0 on invented participants: fold0.npz must stay bit-identical."""
        def make_invented_rows(swap_g0=False):
            rows = []
            for r in a.FIT[:12]:  # 12 invented participants (3 per group 0..3)
                g = r % 4
                seed_base = 880000 + r * 100 + (50000 if (swap_g0 and g == 0) else 0)
                x, true_r = realistic_pulse(seed_base, low_common=(r % 2 == 0))
                rows.append((r, 'avi', 0, int(round(true_r)), 0.1, x, []))
            return rows

        # Shrink synthetic counts for fast unit-test swap check while running real BloodTorch binary!
        with patch.object(a, 'SMOOTH', range(1300000, 1300024)), \
                patch.object(a, 'SYNTH_LAMP', range(1302000, 1302024)), \
                patch.object(a, 'SYNTH_AR2', range(1303000, 1303012)), \
                patch.object(a, 'DRAWS', 1):
            with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
                p1, p2 = Path(d1), Path(d2)
                a.fit(p1, make_invented_rows(False), 'test-commit')
                a.fit(p2, make_invented_rows(True), 'test-commit')
                # fold0 held out group 0: MUST be bit-for-bit identical!
                self.assertEqual(
                    (p1 / 'checkpoints' / 'fold0.npz').read_bytes(),
                    (p2 / 'checkpoints' / 'fold0.npz').read_bytes(),
                    'fold0 changed when held-out group 0 was swapped!',
                )
                # fold1 saw group 0: MUST change (proving the swap test has power)!
                self.assertNotEqual(
                    (p1 / 'checkpoints' / 'fold1.npz').read_bytes(),
                    (p2 / 'checkpoints' / 'fold1.npz').read_bytes(),
                )


if __name__ == '__main__':
    unittest.main()
