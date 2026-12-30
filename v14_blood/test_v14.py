"""Offline synthetic unit tests & rehearsal for v0.14. Zero FIT access; never scores eval seeds."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import av
import numpy as np

import adapter as a
import bg_extract
import candidate
from compare_expanded import synthetic
import contrast
import data
import features as feat
import head
import prepare_fit
import redteam
import video

T = contrast.T
RANKER = None


def tone(seed, rate, strength=.5, kind='smooth'):
    wave = np.sin(2 * np.pi * rate / 60 * T + seed)[:, None, None]
    return synthetic(seed, kind) + strength * wave * np.array([.12, .55, .08])


def realistic_pulse(seed):
    """Synthetic physiological/webcam BVP with independent per-ROI drift, HRV drift, and quiet wall."""
    rng = np.random.default_rng(seed)
    dc = np.array([160., 120., 95.]) * rng.uniform(.75, 1.25, (3, 1))
    drift = np.zeros((600, 3, 3))
    for r in range(3):
        t_drift = sum(rng.normal(0, 1.5) * np.sin(2 * np.pi * rng.uniform(.05, .22) * T + rng.uniform(0, 6.28))
                      for _ in range(3))
        drift[:, r, :] = t_drift[:, None] * rng.uniform(.8, 1.2, 3)
    noise = rng.normal(0, 1.0, (600, 3, 3))
    noise = np.stack([np.convolve(v, np.ones(5) / np.sqrt(5), 'same')
                      for v in noise.reshape(600, 9).T], 1).reshape(600, 3, 3)
    bvp = np.array([rng.uniform(.20, .42), 1.0, rng.uniform(.22, .80)])
    bvp = bvp / np.linalg.norm(bvp)
    rate = rng.uniform(58, 155)
    hr_drift = rng.uniform(-3.5, 3.5)
    angle = 2 * np.pi * (rate * T + hr_drift * (T ** 2 / 40 - T / 2)) / 60 + rng.uniform(0, 2 * np.pi)
    wave = np.sin(angle) + rng.uniform(.05, .28) * np.sin(2 * angle + rng.uniform(-.8, .8))
    amp = rng.uniform(.45, 1.20)
    roi_gain = rng.uniform(.65, 1.35, (1, 3, 1))
    rgb = dc[None] + drift + .35 * noise + (amp * wave[:, None, None]) * roi_gain * bvp[None, None, :] * (dc[None] / 120.)
    bg = contrast.quiet_wall(rng)
    return np.clip(rgb, 5.0, 250.0), bg, rate


def ranker():
    global RANKER
    if RANKER is None:
        rates = np.linspace(58, 160, 40).astype(int)
        RANKER = a.train.fit([(i, 'avi', 0, f, a.v04.transform(candidate.features(tone(600000 + i, f))), [])
                              for i, f in enumerate(rates)])
    return RANKER


class ExtractionAndInvariance(unittest.TestCase):
    def test_v04_frozen_features_exact(self):
        for kind in ('white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600100, kind)
            for old, new in zip(candidate.features(x), feat.features(x)):
                np.testing.assert_array_equal(old, new)

    def test_bg_extract_matches_prepare_fit_bit_for_bit_and_recovers_bg_flicker(self):
        """Synthetic MP4 video: verify 15-ROI patch-*.npz is bit-for-bit identical to v07/prepare_fit
        and that bg-*.npz recovers a 90 BPM wall flicker while rejecting skin and clipped regions."""
        tmp_dir = os.environ.get('TMPDIR')
        with tempfile.TemporaryDirectory(dir=tmp_dir) as td:
            root = Path(td)
            vid_path = root / '1.avi'
            n_frames = 60  # short 2-second test (1 window of 60 frames)
            h, w = 180, 320
            # Write synthetic video: neutral wall flickering at 1.5 Hz (90 BPM), skin face in center,
            # skin decoy blob on left edge, blown-out white rectangle on right edge.
            with av.open(str(vid_path), mode='w', format='matroska') as container:
                stream = container.add_stream('ffv1', rate=30)
                stream.width = w
                stream.height = h
                stream.pix_fmt = 'bgr0'
                for idx in range(n_frames):
                    t = idx / 30.0
                    flicker = 1.0 + 0.05 * np.sin(2.0 * np.pi * 1.5 * t)
                    img = np.zeros((h, w, 3), dtype=np.uint8)
                    # Neutral gray-blue wall
                    img[:, :, 0] = int(np.clip(round(120 * flicker), 0, 255))
                    img[:, :, 1] = int(np.clip(round(130 * flicker), 0, 255))
                    img[:, :, 2] = int(np.clip(round(145 * flicker), 0, 255))
                    # Center face box [120:200, 40:120] with distinct skin color (no wall flicker)
                    img[40:120, 120:200] = np.array([175, 128, 102], dtype=np.uint8)
                    # Skin decoy patch in top-left corner (should be rejected by skin mask!)
                    img[10:50, 10:45] = np.array([185, 130, 100], dtype=np.uint8)
                    # Clipped white window in bottom-right corner (should be rejected by clip mask!)
                    img[130:170, 270:315] = np.array([255, 255, 255], dtype=np.uint8)
                    frame = av.VideoFrame.from_ndarray(img, format='rgb24')
                    for pkt in stream.encode(frame):
                        container.mux(pkt)
                for pkt in stream.encode():
                    container.mux(pkt)

            # Mock Haar detector to return a realistic slightly swaying face box around (120, 40, 80, 80)
            call_count = [0]

            class FakeCascade:
                def __init__(self, *args, **kwargs):
                    pass

                def detectMultiScale(self, small, *args, **kwargs):
                    c = call_count[0]
                    call_count[0] += 1
                    scale = min(1.0, 360.0 / max(w, h))
                    dx = (c % 3) - 1
                    return np.array([[int((120 + dx) * scale), int(40 * scale),
                                      int(80 * scale), int(80 * scale)]], dtype=np.int32)

            patch_new = root / 'patch-new.npz'
            bg_new = root / 'bg-new.npz'
            patch_ref = root / 'patch-1-avi.npz'

            with patch.object(bg_extract.cv2, 'CascadeClassifier', FakeCascade), \
                 patch.object(video, 'WINDOW', 2.0):
                call_count[0] = 0
                bg_extract.extract_video(vid_path, patch_new, bg_new, rate_override=30.0,
                                         n_windows=1, expected_len=60)

            # Compare against exact v07/prepare_fit logic on the same video & detector
            with patch.object(video.cv2, 'CascadeClassifier', FakeCascade), \
                 patch.object(video, 'WINDOW', 2.0), \
                 patch.object(prepare_fit, 'ROOT', root):
                call_count[0] = 0
                # Run exact prepare_fit 15-ROI loop for 1 window of 60 frames
                cells = []
                for x0, y0, r0, b0 in video.REGIONS:
                    dx, dy = (r0 - x0) / 2, (b0 - y0) / 2
                    cells.extend((x0 + i * dx, y0 + j * dy, x0 + (i + 1) * dx, y0 + (j + 1) * dy)
                                 for j in range(2) for i in range(2))
                ref_rows = []
                with patch.object(video, 'REGIONS', video.REGIONS + cells):
                    for _, _, batch in list(video.windows(vid_path, 30.0))[:1]:
                        ref_rows.append(np.stack([c if c is not None else np.full((15, 3), np.nan)
                                                  for _, c, _ in batch]))
                        ref_rows.append(np.array(sorted(set().union(*(f for _, _, f in batch))), dtype=str))
                np.savez(patch_ref, *ref_rows)

            with np.load(patch_new) as f_new, np.load(patch_ref) as f_ref:
                self.assertEqual(f_new.files, f_ref.files)
                for k in f_new.files:
                    np.testing.assert_array_equal(f_new[k], f_ref[k])

            # Verify bg sidecar cleanly recovered the 1.5 Hz flicker and excluded skin/clipped pixels
            with np.load(bg_new) as f_bg:
                bg_rgb = f_bg['bg_rgb_0']
                bg_vf = f_bg['bg_valid_frac_0']
                bg_meta = f_bg['bg_meta_0']
                self.assertEqual(bg_rgb.shape, (60, 3))
                self.assertTrue(np.isfinite(bg_rgb).all())
                self.assertGreater(float(bg_vf.mean()), 0.50)
                self.assertGreater(bg_meta[0], 0.0)
                # Mean color should be close to neutral wall [120, 130, 145], NOT skin [185, 130, 100]
                self.assertLess(abs(float(bg_rgb[:, 0].mean()) - 120.0), 2.0)
                self.assertLess(abs(float(bg_rgb[:, 1].mean()) - 130.0), 2.0)
                self.assertLess(abs(float(bg_rgb[:, 2].mean()) - 145.0), 2.0)
                # Correlation with injected 1.5 Hz sine must be > 0.99
                ref_sin = np.sin(2.0 * np.pi * 1.5 * np.arange(60) / 30.0)
                corr = float(np.corrcoef(bg_rgb[:, 1] - bg_rgb[:, 1].mean(), ref_sin)[0, 1])
                self.assertGreater(corr, 0.99)


class FeaturesAndZeroD7Hole(unittest.TestCase):
    def test_finite_and_bg_nonpositive_invariant(self):
        w = ranker()
        rng = np.random.default_rng(1401)
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600105, kind)
            bg_quiet = contrast.quiet_wall(rng)
            bg_black = np.zeros((600, 3), dtype=float)
            for bg, bv in ((None, 0.0), (bg_black, 0.0), (bg_quiet, 0.05), (bg_quiet, 1.0)):
                an = feat.analyze(x, bg, bv)
                rate, z, agree = feat.evidence(an, w)
                self.assertEqual(len(z), head.D)
                self.assertEqual(len(feat.NAMES), head.D)
                self.assertTrue(np.isfinite(z).all())
                self.assertTrue(0 <= agree <= 5)
                # Every bg feature MUST be strictly <= 0.0
                self.assertTrue((z[24:] <= 0.0).all())
                if bg is None or bv < feat.BG_MIN_VALID_FRAC:
                    np.testing.assert_array_equal(z[24:], np.zeros(6))

    def test_zero_d7_hole_theorem(self):
        """Passing ANY background patch (blind, black, clipped, noisy, or lit) can NEVER raise the
        monotone BloodTorch score above the no-background score, and black/invalid bg equals no-bg
        bit-for-bit."""
        w = ranker()
        rng = np.random.default_rng(1402)
        model = {k: rng.normal(size=s).astype('<f4') for k, s in head.SHAPES.items()}
        model.update(mean=np.zeros(head.D), scale=np.ones(head.D), level=np.array(0.0))
        for i in range(40):
            x, bg, _ = realistic_pulse(610000 + i)
            _, z_none, _ = feat.evidence(feat.analyze(x, None, 0.0), w)
            _, z_black, _ = feat.evidence(feat.analyze(x, np.zeros((600, 3)), 0.0), w)
            _, z_lowv, _ = feat.evidence(feat.analyze(x, bg, 0.05), w)
            _, z_quiet, _ = feat.evidence(feat.analyze(x, bg, 1.0), w)
            fl, bl, _, _ = contrast.apply_lamp_pair(x, bg, rng, bg_share=0.50, colour=[0.7, 1.3, 0.7])
            _, z_lamp_none, _ = feat.evidence(feat.analyze(fl, None, 0.0), w)
            _, z_lamp_bg, _ = feat.evidence(feat.analyze(fl, bl, 1.0), w)

            # Exact zeros on bg features & bit-for-bit score equality when bg is absent, black, or low-validity
            np.testing.assert_array_equal(z_none[24:], np.zeros(6))
            np.testing.assert_array_equal(z_black[24:], np.zeros(6))
            np.testing.assert_array_equal(z_lowv[24:], np.zeros(6))
            np.testing.assert_allclose(z_none, z_black, rtol=0, atol=1e-14)
            np.testing.assert_allclose(z_none, z_lowv, rtol=0, atol=1e-14)
            s_none = float(a.score(z_none[None], model)[0])
            s_black = float(a.score(z_black[None], model)[0])
            s_lowv = float(a.score(z_lowv[None], model)[0])
            s_quiet = float(a.score(z_quiet[None], model)[0])
            self.assertEqual(s_none, s_black)
            self.assertEqual(s_none, s_lowv)
            self.assertLessEqual(s_quiet, s_none + 1e-6)
            self.assertLessEqual(float(a.score(z_lamp_bg[None], model)[0]),
                                 float(a.score(z_lamp_none[None], model)[0]) + 1e-6)

    def test_bg_features_separate_room_and_wall_lamps_from_clean_and_passerby(self):
        """Verify the 6 bg features strongly separate green/magenta/cyan/white room & laptop-wall
        lamps (with arbitrary phase lag) while staying near 0 on clean pulses AND passerby bg."""
        w = ranker()
        clean_bg, passerby_bg_feats, room_lamp, wall_lamp = [], [], [], []
        for i in range(60):
            x, bg, true_r = realistic_pulse(611000 + i)
            rng = np.random.default_rng(612000 + i)
            # Clean pulse + quiet wall
            _, zc, _ = feat.evidence(feat.analyze(x, bg, 1.0), w)
            clean_bg.append(zc[24:])
            # Clean pulse + strong moving-background passerby
            pb = contrast.passerby_bg(bg, rng, avoid_bpm=true_r)
            _, zp, _ = feat.evidence(feat.analyze(x, pb, 1.0), w)
            passerby_bg_feats.append(zp[24:])
            # Room lamp (bg_share=0.25, green/magenta/cyan/pure_green, arbitrary phase lag)
            col = contrast.LAMP_PALETTE[i % 4]
            fl_r, bl_r, lbpm_r, _ = contrast.apply_lamp_pair(
                contrast.shuffled(x, rng), bg, rng, bg_share=0.25, strength=(0.005, 0.025), colour=col)
            rr, zlr, _ = feat.evidence(feat.analyze(fl_r, bl_r, 1.0), w)
            if abs(rr - lbpm_r) <= 5:
                room_lamp.append(zlr[24:])
            # Dim laptop-wall lamp (bg_share=0.06, moderate strength, arbitrary phase lag)
            fl_w, bl_w, lbpm_w, _ = contrast.apply_lamp_pair(
                contrast.shuffled(x, rng), bg, rng, bg_share=0.06, strength=(0.012, 0.03), colour=col)
            rw, zlw, _ = feat.evidence(feat.analyze(fl_w, bl_w, 1.0), w)
            if abs(rw - lbpm_w) <= 5:
                wall_lamp.append(zlw[24:])

        self.assertGreaterEqual(len(room_lamp), 50)
        self.assertGreaterEqual(len(wall_lamp), 50)

        C = np.array(clean_bg)
        P = np.array(passerby_bg_feats)
        LR = np.array(room_lamp)
        LW = np.array(wall_lamp)

        # Clean pulses and passerby pulses stay right at 0.0 median on every bg feature
        self.assertGreaterEqual(float(np.median(C[:, 0])), -0.02)
        self.assertGreaterEqual(float(np.median(P[:, 0])), -0.05)
        self.assertGreaterEqual(float(np.median(C[:, 2])), -0.01)
        self.assertGreaterEqual(float(np.median(P[:, 2])), -0.01)
        # Room lamps & dim laptop-wall lamps plunge sharply negative
        self.assertLess(float(np.median(LR[:, 0])), -0.70)
        self.assertLess(float(np.median(LW[:, 0])), -0.50)
        # AUC of bg_seg_coh_8 separating clean/passerby from room & laptop-wall lamps > 0.95
        self.assertGreater(float((C[:, 0, None] > LR[None, :, 0]).mean()), 0.97)
        self.assertGreater(float((P[:, 0, None] > LR[None, :, 0]).mean()), 0.95)
        self.assertGreater(float((C[:, 0, None] > LW[None, :, 0]).mean()), 0.95)


class BloodTorchAndLeakage(unittest.TestCase):
    def test_seeds_strictly_disjoint(self):
        smooth, locked, fresh = set(a.SMOOTH), set(a.LOCKED), set(a.FRESH)
        synth_lamp = set(a.SYNTH_LAMP)
        v11_fresh = set(a.HARD_V11)
        v12_fresh = set(range(1210000, 1210100))
        v13_fresh = set(range(1310000, 1310100))
        for s1, s2 in ((smooth, locked), (smooth, fresh), (smooth, synth_lamp),
                       (fresh, locked), (fresh, synth_lamp), (fresh, v11_fresh),
                       (fresh, v12_fresh), (fresh, v13_fresh), (smooth, v11_fresh)):
            self.assertFalse(s1 & s2)

    def test_bloodtorch_parity_and_monotonicity(self):
        rng = np.random.default_rng(1403)
        y = (rng.random(head.N) < .5).astype('<f4')
        x = (rng.normal(size=(head.N, head.D)) + (y[:, None] - .5) * (np.arange(head.D) < 15)).astype('<f4')
        binary = a.binary_path()
        self.assertEqual(a.digest(binary), a.BINARY)
        fitted, stats = head.train(binary, x, y, head.initial())
        self.assertLess(stats['last'], stats['first'])
        # Monotonicity check on fitted head
        for j in range(head.D):
            up = x[:200].copy()
            up[:, j] += 1.0
            self.assertGreaterEqual(float((head.score(up, fitted) - head.score(x[:200], fitted)).min()), -1e-5)
        # NumPy AdamW parity check
        q = {k: v.astype(float) for k, v in head.initial().items()}
        first, second = ({k: 0 * v for k, v in q.items()} for _ in range(2))
        for step in range(head.STEPS):
            h = x @ q['w'] ** 2 + q['b']
            low = np.minimum(h, 0)
            s = low @ q['v'] ** 2 + x @ q['u'] ** 2 + q['c']
            g = ((1 / (1 + np.exp(-s[:, 0])) - y) / head.N)[:, None]
            back = (g @ (q['v'] ** 2).T) * (h < 0)
            grads = dict(
                w=2 * q['w'] * (x.T @ back), b=back.sum(0),
                v=2 * q['v'] * (low.T @ g), u=2 * q['u'] * (x.T @ g), c=g.sum(0),
            )
            clip = min(1.0, 1.0 / (np.sqrt(sum((v ** 2).sum() for v in grads.values())) + 1e-6))
            rate = .02 * (step + 1) / 20 if step < 20 else .02 - .018 * (step - 20) / (head.STEPS - 20)
            for k in q:
                first[k] = .9 * first[k] + .1 * grads[k] * clip
                second[k] = .99 * second[k] + .01 * (grads[k] * clip) ** 2
                q[k] = q[k] * (1 - .01 * rate) - rate * (first[k] / (1 - .9 ** (step + 1))) / (np.sqrt(second[k] / (1 - .99 ** (step + 1))) + 1e-8)
        q_f32 = {k: v.astype('<f4') for k, v in q.items()}
        self.assertAlmostEqual(stats['last'], head.loss(x, y, q_f32), places=4)
        self.assertGreater(float(np.corrcoef(head.score(x, fitted), head.score(x, q_f32))[0, 1]), 0.9999)

    def test_strictly_nested_zero_leakage_swap_invariance(self):
        """Bit-for-bit swap invariance: replacing ALL data of participant group 0 leaves fold0
        checkpoint (ranker, mean, scale, weights, level) 100% bit-for-bit identical!"""
        binary = a.binary_path()

        def make_synth_rows(seed_group0):
            out = []
            # 12 synthetic participants (3 per group), 2 windows each, 1 codec
            for idx, r in enumerate([1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14]):
                g = r % 4
                seed_base = seed_group0 if g == 0 else 700000
                for j in range(2):
                    x, bg, rate = realistic_pulse(seed_base + r * 10 + j)
                    out.append((r, 'avi', j, int(round(rate)), 0.1, x, [], bg, 1.0, [4.0, 2.0, 2.0, 0.0]))
            return out

        rows_a = make_synth_rows(710000)
        rows_b = make_synth_rows(790000)  # completely different group 0 participants!

        # Speed up swap test by using small synthetic pools
        with patch.object(a, 'SMOOTH', range(1400000, 1400040)), \
             patch.object(a, 'SYNTH_LAMP', range(1402000, 1402040)), \
             patch.object(a, 'DRAWS', 1):
            w_a = a.rankers(rows_a)
            t_a = a.table(rows_a, w_a)
            m0_a, _ = a.fit_release(t_a['fold0'], binary)
            m1_a, _ = a.fit_release(t_a['fold1'], binary)

            w_b = a.rankers(rows_b)
            t_b = a.table(rows_b, w_b)
            m0_b, _ = a.fit_release(t_b['fold0'], binary)
            m1_b, _ = a.fit_release(t_b['fold1'], binary)

        # fold0 holds out group 0 -> ranker, BloodTorch weights, and level MUST be bit-for-bit identical!
        np.testing.assert_array_equal(w_a[frozenset((0,))], w_b[frozenset((0,))])
        for k in ('w', 'b', 'v', 'u', 'c', 'level'):
            np.testing.assert_array_equal(m0_a[k], m0_b[k])
        for k in ('mean', 'scale'):
            np.testing.assert_allclose(m0_a[k], m0_b[k], rtol=0, atol=1e-14)
        # fold1 uses group 0 -> MUST change!
        self.assertFalse(np.array_equal(m1_a['w'], m1_b['w']))

    def test_end_to_end_synthetic_rehearsal_yield_and_lamp_rejection(self):
        """Train real compiled BloodTorch v14 head on synthetic people and verify:
          1. Positive blood pulses & positive tones pass standalone head_only (NON-SILENT!),
          2. Room & dim laptop-wall green/magenta/cyan lamps are rejected,
          3. Moving-background / passerby clean pulses retain high yield,
          4. Blind / black wall never raises score above no-bg (zero D7 hole)."""
        binary = a.binary_path()
        rows = []
        for r in [1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]:
            for j in range(3):
                x, bg, rate = realistic_pulse(750000 + r * 20 + j)
                rows.append((r, 'avi', j, int(round(rate)), 0.1, x, [], bg, 1.0, [4.0, 2.0, 2.0, 0.0]))
        with patch.object(a, 'SMOOTH', range(1400000, 1400120)), \
             patch.object(a, 'SYNTH_LAMP', range(1402000, 1402120)), \
             patch.object(a, 'DRAWS', 2):
            w_all = a.rankers(rows)
            tabs = a.table(rows, w_all)
            model, note = a.fit_release(tabs['full'], binary)
            model['ranker'] = w_all[frozenset()]

        self.assertLess(note['last'], note['first'])
        # 1. Clean positive tones (30 tones across 60/90/120 BPM) -> non-silent!
        tone_ok = 0
        for s in range(10):
            for bpm in (60, 90, 120):
                x = synthetic(810000 + s, bpm)
                an = feat.analyze(x, None, 0.0)
                r_p, z_p, ag = feat.evidence(an, model['ranker'])
                bh = int(r_p) if (feat.admissible(an, r_p, ag) and float(a.score(z_p[None], model)[0]) >= float(model['level'])) else None
                tone_ok += int(bh == bpm)
        self.assertGreaterEqual(tone_ok, 27, f'Expected >=27/30 tones exact, got {tone_ok}/30')

        # 2. Clean synthetic blood pulses vs passerby vs room & laptop-wall lamps
        clean_ok = passerby_ok = room_bad = wall_bad = d7_opened = 0
        for i in range(40):
            rng = np.random.default_rng(820000 + i)
            f, bg, bpm = redteam._blood_pulse_still(rng, i % 4 == 3)
            # Clean pulse
            an_c = feat.analyze(f, bg, 1.0)
            rc, zc, agc = feat.evidence(an_c, model['ranker'])
            if feat.admissible(an_c, rc, agc) and float(a.score(zc[None], model)[0]) >= float(model['level']) and abs(rc - bpm) <= 5:
                clean_ok += 1
            # Passerby pulse
            pb = contrast.passerby_bg(bg, rng, avoid_bpm=bpm)
            an_p = feat.analyze(f, pb, 1.0)
            rp, zp, agp = feat.evidence(an_p, model['ranker'])
            if feat.admissible(an_p, rp, agp) and float(a.score(zp[None], model)[0]) >= float(model['level']) and abs(rp - bpm) <= 5:
                passerby_ok += 1
            # Room green/magenta/cyan moderate lamp (bg_share=0.25)
            col_name = ('green', 'magenta', 'cyan', 'pure_green')[i % 4]
            sf, sw = redteam._still_face_and_wall(rng, i % 4 == 3)
            fl_r, wl_r, _ = redteam._apply_lamp(sf, sw, rng, col_name, 'moderate', 0.25)
            an_r = feat.analyze(fl_r, wl_r, 1.0)
            rr, zr, agr = feat.evidence(an_r, model['ranker'])
            if feat.admissible(an_r, rr, agr) and float(a.score(zr[None], model)[0]) >= float(model['level']):
                room_bad += 1
            # Dim laptop-wall moderate lamp (bg_share=0.06)
            fl_w, wl_w, _ = redteam._apply_lamp(sf, sw, rng, col_name, 'moderate', 0.06)
            an_w = feat.analyze(fl_w, wl_w, 1.0)
            rw, zw, agw = feat.evidence(an_w, model['ranker'])
            if feat.admissible(an_w, rw, agw) and float(a.score(zw[None], model)[0]) >= float(model['level']):
                wall_bad += 1
            # Zero-D7-hole check on blind wall (bg_share=0.0 vs None)
            an_n = feat.analyze(fl_w, None, 0.0)
            an_u = feat.analyze(fl_w, sw, 1.0)
            _, zn, _ = feat.evidence(an_n, model['ranker'])
            _, zu, _ = feat.evidence(an_u, model['ranker'])
            if float(a.score(zu[None], model)[0]) > float(a.score(zn[None], model)[0]) + 1e-6:
                d7_opened += 1

        self.assertGreaterEqual(clean_ok, 34, f'Clean pulse yield too low: {clean_ok}/40')
        self.assertGreaterEqual(passerby_ok, 32, f'Passerby yield too low: {passerby_ok}/40')
        self.assertLessEqual(room_bad, 1, f'Room lamp FA too high: {room_bad}/40')
        self.assertLessEqual(wall_bad, 2, f'Dim wall lamp FA too high: {wall_bad}/40')
        self.assertEqual(d7_opened, 0, f'D7 blind-wall regression detected: {d7_opened}/40')


if __name__ == '__main__':
    unittest.main()
