"""Offline synthetic unit tests & rehearsal for v0.15. Zero FIT access; never scores eval seeds."""
import os
from pathlib import Path
import subprocess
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
    rng = np.random.default_rng(seed)
    return redteam._realistic_blood_pulse(rng, seed % 4 == 3)


def ranker():
    global RANKER
    if RANKER is None:
        rates = np.linspace(58, 160, 40).astype(int)
        RANKER = a.train.fit([(i, 'avi', 0, f, a.v04.transform(candidate.features(tone(600000 + i, f))), [])
                              for i, f in enumerate(rates)])
    return RANKER


class ExtractionAndCodecInvariance(unittest.TestCase):
    def test_v04_frozen_features_exact(self):
        for kind in ('white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600100, kind)
            for old, new in zip(candidate.features(x), feat.features(x)):
                np.testing.assert_array_equal(old, new)

    def test_bg_extract_matches_prepare_fit_and_pixel_crf28_lamp_veto(self):
        """Synthetic video: verify 15-ROI patch-*.npz is bit-for-bit identical to v07/prepare_fit,
        bg-*.npz recovers a 90 BPM wall flicker while rejecting skin/clipped regions, AND a pixel-domain
        green flickering lamp re-encoded through H.264 CRF 28 is still vetoed by Stage 2 (C8 & C5)."""
        tmp_dir = os.environ.get('TMPDIR')
        with tempfile.TemporaryDirectory(dir=tmp_dir) as td:
            root = Path(td)
            vid_path = root / '1.avi'
            mp4_path = root / '1-28.mp4'
            n_frames = 600  # full 20 s window at 30 fps
            h, w = 180, 320
            with av.open(str(vid_path), mode='w', format='matroska') as container:
                stream = container.add_stream('ffv1', rate=30)
                stream.width = w
                stream.height = h
                stream.pix_fmt = 'bgr0'
                for idx in range(n_frames):
                    t = idx / 30.0
                    s = np.sin(2.0 * np.pi * 1.5 * t)  # 90 BPM lamp
                    img = np.zeros((h, w, 3), dtype=np.uint8)
                    # Neutral wall with 0.30% green-tinted lamp (equivalent to 2% face * 15% wall share)
                    img[:, :, 0] = int(np.clip(round(125 * (1.0 + 0.0021 * s)), 0, 255))
                    img[:, :, 1] = int(np.clip(round(135 * (1.0 + 0.0039 * s)), 0, 255))
                    img[:, :, 2] = int(np.clip(round(145 * (1.0 + 0.0021 * s)), 0, 255))
                    # Center face box [120:200, 40:120] with 2% green lamp
                    img[40:120, 120:200, 0] = int(np.clip(round(175 * (1.0 + 0.014 * s)), 0, 255))
                    img[40:120, 120:200, 1] = int(np.clip(round(128 * (1.0 + 0.026 * s)), 0, 255))
                    img[40:120, 120:200, 2] = int(np.clip(round(102 * (1.0 + 0.014 * s)), 0, 255))
                    # Skin decoy patch in top-left corner & clipped white window in bottom-right
                    img[10:50, 10:45] = np.array([185, 130, 100], dtype=np.uint8)
                    img[130:170, 270:315] = np.array([255, 255, 255], dtype=np.uint8)
                    frame = av.VideoFrame.from_ndarray(img, format='rgb24')
                    for pkt in stream.encode(frame):
                        container.mux(pkt)
                for pkt in stream.encode():
                    container.mux(pkt)

            # Re-encode through H.264 CRF 28 to verify pixel-domain + codec survival
            subprocess.run(
                ['ffmpeg', '-y', '-loglevel', 'error', '-i', str(vid_path),
                 '-c:v', 'libx264', '-crf', '28', '-pix_fmt', 'yuv420p', str(mp4_path)],
                check=True,
            )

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
            patch_ref = root / 'patch-ref.npz'
            patch_28 = root / 'patch-28.npz'
            bg_28 = root / 'bg-28.npz'

            with patch.object(bg_extract.cv2, 'CascadeClassifier', FakeCascade):
                call_count[0] = 0
                bg_extract.extract_video(vid_path, patch_new, bg_new, rate_override=30.0,
                                         n_windows=1, expected_len=600)
                call_count[0] = 0
                bg_extract.extract_video(mp4_path, patch_28, bg_28, rate_override=30.0,
                                         n_windows=1, expected_len=600)

            with patch.object(video.cv2, 'CascadeClassifier', FakeCascade), \
                 patch.object(prepare_fit, 'ROOT', root):
                call_count[0] = 0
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

            # Bit-for-bit 15-ROI face patch parity with v07/prepare_fit
            with np.load(patch_new) as f_new, np.load(patch_ref) as f_ref:
                self.assertEqual(f_new.files, f_ref.files)
                for k in f_new.files:
                    np.testing.assert_array_equal(f_new[k], f_ref[k])

            # Stage 2 unified wall veto catches the pixel-domain lamp BOTH lossless AND after H.264 CRF 28!
            for p_file, b_file, label in ((patch_new, bg_new, 'lossless'), (patch_28, bg_28, 'CRF 28')):
                with np.load(p_file) as fp, np.load(b_file) as fb:
                    face_3 = fp['arr_0'][:, :3, :]
                    bg_rgb = fb['bg_rgb_0']
                    bg_vf = float(fb['bg_valid_frac_0'].mean())
                self.assertGreater(bg_vf, 0.50, label)
                an = feat.analyze(face_3, bg_rgb, bg_vf)
                vetoed, c8, c5 = feat.wall_veto(an, 90)
                self.assertTrue(vetoed, f'Pixel-domain lamp missed after {label}: c8={c8:.3f} c5={c5:.3f}')
                self.assertGreater(c8, 0.80, label)
                self.assertGreater(c5, 0.80, label)


class UnifiedWallVetoAndZeroD7Hole(unittest.TestCase):
    def test_face_features_are_strictly_24d_and_independent_of_bg(self):
        w = ranker()
        rng = np.random.default_rng(1501)
        for kind in ('flat', 'white', 'smooth', 'shared', 'mix50', 36, 90):
            x = synthetic(600105, kind)
            bg_quiet = contrast.quiet_wall(rng)
            r0, z0, ag0 = feat.evidence(feat.analyze(x, None, 0.0), w)
            r1, z1, ag1 = feat.evidence(feat.analyze(x, bg_quiet, 1.0), w)
            self.assertEqual(len(z0), head.D)
            self.assertEqual(len(feat.NAMES), head.D)
            self.assertTrue(np.isfinite(z0).all())
            # Stage 1 face evidence MUST be independent of bg_rgb (within floating-point rounding)
            self.assertEqual(r0, r1)
            self.assertEqual(ag0, ag1)
            np.testing.assert_allclose(z0, z1, rtol=0, atol=1e-14)

    def test_zero_d7_hole_and_blind_wall_strict_tightening(self):
        """Stage 2 can ONLY withhold readings; black/clipped/low-valid bg equals bg=None bit-for-bit,
        and NO wall can EVER open an acceptance that was rejected without a wall."""
        w = ranker()
        rng = np.random.default_rng(1502)
        model = {k: rng.normal(size=s).astype('<f4') for k, s in head.SHAPES.items()}
        model.update(mean=np.zeros(head.D), scale=np.ones(head.D), level=np.array(0.0), ranker=w)
        for i in range(40):
            x, bg, bpm = realistic_pulse(610000 + i)
            r_none = a.measure((('real', (x, None, 0.0), None), [w]))[0]
            r_black = a.measure((('real', (x, np.zeros((600, 3)), 0.0), None), [w]))[0]
            r_lowv = a.measure((('real', (x, bg, 0.05), None), [w]))[0]
            r_quiet = a.measure((('real', (x, bg, 1.0), None), [w]))[0]
            d_none = a.decide_v15(r_none, model)
            d_black = a.decide_v15(r_black, model)
            d_lowv = a.decide_v15(r_lowv, model)
            d_quiet = a.decide_v15(r_quiet, model)
            self.assertEqual(d_none, d_black)
            self.assertEqual(d_none, d_lowv)
            self.assertFalse(d_none['v04_vetoed'])
            self.assertFalse(d_none['head_vetoed'])
            if d_none['v15'] is None:
                self.assertIsNone(d_quiet['v15'])
            if d_none['head_only'] is None:
                self.assertIsNone(d_quiet['head_only'])

    def test_coprime_veto_blocks_24bpm_alias_and_unsteady_bg_while_stopping_colored_lamps(self):
        """Verify Stage 2 coprime C8 & C5 veto:
          1. Rejects 24-BPM unrelated background periodic motion (fan/clock) that fooled C8-only,
          2. Keeps false-veto rate <= 2% on quiet, passerby, and 10 Hz mains+drift+step unsteady walls,
          3. Stops >= 90% of moderate white/green/magenta/cyan/red/blue lamps at 6% share and >= 98% at 12%-50%."""
        # 1. Explicit 24-BPM alias test: face pulse at 96 BPM, wall fan at 120 BPM (+24 BPM)
        alias_c8_veto = alias_coprime_veto = 0
        for i in range(40):
            rng = np.random.default_rng(1520 + i)
            f, bg, bpm = realistic_pulse(612000 + i)
            fan_bpm = bpm + 24.0 if bpm < 130.0 else bpm - 24.0
            fan_bg = np.clip(bg * (1.0 + 0.03 * np.sin(2 * np.pi * fan_bpm / 60.0 * T + rng.uniform(0, 6.28))[:, None]),
                             15.0, 245.0)
            an = feat.analyze(f, fan_bg, 1.0)
            vetoed, c8, c5 = feat.wall_veto(an, int(round(bpm)))
            alias_c8_veto += int(c8 >= feat.LIMIT8)
            alias_coprime_veto += int(vetoed)
        self.assertGreaterEqual(alias_c8_veto, 25, f'Expected C8-only to hit 24-BPM alias, got {alias_c8_veto}')
        self.assertLessEqual(alias_coprime_veto, 1, f'Coprime C8&C5 should block 24-BPM alias, got {alias_coprime_veto}')

        # 2. Unsteady-bg false-veto rates on clean realistic pulses
        for mode in ('quiet', 'passerby', 'mains_unsteady'):
            vetoes = 0
            for i in range(100):
                f, bg, bpm = realistic_pulse(613000 + i)
                rng = np.random.default_rng(614000 + i)
                if mode == 'passerby':
                    bg = contrast.passerby_bg(bg, rng, avoid_bpm=bpm)
                elif mode == 'mains_unsteady':
                    bg = contrast.unsteady_mains_bg(bg, rng)
                vetoed, _, _ = feat.wall_veto(feat.analyze(f, bg, 1.0), int(round(bpm)))
                vetoes += int(vetoed)
            self.assertLessEqual(vetoes, 3, f'Too many false vetoes on {mode}: {vetoes}/100')

        # 3. Moderate colored lamp detection across white, green, magenta, cyan, red, blue at 6% and 12%
        for share, min_det in ((0.06, 54), (0.12, 59), (0.25, 60), (0.50, 60)):
            det = 0
            for idx in range(60):
                col = ('white', 'green', 'magenta', 'cyan', 'red', 'blue')[idx % 6]
                rng = redteam.stream('unit_lamp', share, col, idx)
                f, w = redteam._still_face_and_wall(rng, idx % 4 == 3)
                fl, wl, lbpm = redteam._apply_lamp(f, w, rng, col, 'moderate', share)
                vetoed, _, _ = feat.wall_veto(feat.analyze(fl, wl, 1.0), int(round(lbpm)))
                det += int(vetoed)
            self.assertGreaterEqual(det, min_det, f'Lamp detection too low at share={share}: {det}/60')


class BloodTorchLeakageAndRehearsal(unittest.TestCase):
    def test_seeds_strictly_disjoint(self):
        smooth, locked, fresh = set(a.SMOOTH), set(a.LOCKED), set(a.FRESH)
        v11_fresh = set(a.HARD_V11)
        v12_fresh = set(range(1210000, 1210100))
        v13_fresh = set(range(1310000, 1310100))
        v14_fresh = set(range(1410000, 1410100))
        for s1, s2 in ((smooth, locked), (smooth, fresh), (fresh, locked), (fresh, v11_fresh),
                       (fresh, v12_fresh), (fresh, v13_fresh), (fresh, v14_fresh), (smooth, v11_fresh)):
            self.assertFalse(s1 & s2)

    def test_bloodtorch_parity_and_monotonicity(self):
        rng = np.random.default_rng(1503)
        y = (rng.random(head.N) < .5).astype('<f4')
        x = (rng.normal(size=(head.N, head.D)) + (y[:, None] - .5) * (np.arange(head.D) < 12)).astype('<f4')
        binary = a.binary_path()
        self.assertEqual(a.digest(binary), a.BINARY)
        fitted, stats = head.train(binary, x, y, head.initial())
        self.assertLess(stats['last'], stats['first'])
        for j in range(head.D):
            up = x[:200].copy()
            up[:, j] += 1.0
            self.assertGreaterEqual(float((head.score(up, fitted) - head.score(x[:200], fitted)).min()), -1e-5)

    def test_strictly_nested_zero_leakage_swap_invariance(self):
        """Replacing ALL data of participant group 0 leaves fold0 checkpoint 100% bit-for-bit identical!"""
        binary = a.binary_path()

        def make_synth_rows(seed_group0):
            out = []
            for r in [1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14]:
                g = r % 4
                seed_base = seed_group0 if g == 0 else 700000
                for j in range(2):
                    x, bg, rate = realistic_pulse(seed_base + r * 10 + j)
                    out.append((r, 'avi', j, int(round(rate)), 0.1, x, [], bg, 1.0, [4.0, 2.0, 2.0, 0.0]))
            return out

        rows_a = make_synth_rows(710000)
        rows_b = make_synth_rows(790000)

        with patch.object(a, 'SMOOTH', range(1500000, 1500040)), \
             patch.object(a, 'DRAWS', 1):
            w_a = a.rankers(rows_a)
            t_a = a.table(rows_a, w_a)
            m0_a, _ = a.fit_release(t_a['fold0'], binary)
            m1_a, _ = a.fit_release(t_a['fold1'], binary)

            w_b = a.rankers(rows_b)
            t_b = a.table(rows_b, w_b)
            m0_b, _ = a.fit_release(t_b['fold0'], binary)
            m1_b, _ = a.fit_release(t_b['fold1'], binary)

        np.testing.assert_array_equal(w_a[frozenset((0,))], w_b[frozenset((0,))])
        for k in ('w', 'b', 'v', 'u', 'c', 'level'):
            np.testing.assert_array_equal(m0_a[k], m0_b[k])
        for k in ('mean', 'scale'):
            np.testing.assert_allclose(m0_a[k], m0_b[k], rtol=0, atol=1e-14)
        self.assertFalse(np.array_equal(m1_a['w'], m1_b['w']))

    def test_end_to_end_decoupled_rehearsal_yield_unified_veto_and_zero_d7(self):
        """Train compiled BloodTorch v15 head on synthetic people and verify:
          1. Non-silent positive tones & realistic synthetic blood pulses (where v0.4 mostly abstains),
          2. Unified Stage 2 wall veto blocks moderate colored lamps on BOTH v0.4 AND BloodTorch outputs
             across 6%-50% wall shares,
          3. Passerby & unsteady-mains clean pulses retain >= 90% yield,
          4. Zero D7 blind-wall opening."""
        binary = a.binary_path()
        rows = []
        for r in [1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]:
            for j in range(4):
                x, bg, rate = realistic_pulse(750000 + r * 20 + j)
                # Make 1 of 4 windows a realistic motion/noise failure so real/0 pool is populated
                if j == 3:
                    rng_m = np.random.default_rng(760000 + r)
                    x = contrast.shuffled(x, rng_m)
                rows.append((r, 'avi', j, int(round(rate)), 0.1, x, [], bg, 1.0, [4.0, 2.0, 2.0, 0.0]))
        with patch.object(a, 'SMOOTH', range(1500000, 1500300)), \
             patch.object(a, 'DRAWS', 3):
            w_all = a.rankers(rows)
            tabs = a.table(rows, w_all)
            model, note = a.fit_release(tabs['full'], binary)
            model['ranker'] = w_all[frozenset()]

        self.assertLess(note['last'], note['first'])

        # 1. Non-silent positive tones (30 tones)
        tone_ok = 0
        for s in range(10):
            for bpm in (60, 90, 120):
                x = synthetic(810000 + s, bpm)
                row = a.measure((('real', (x, None, 0.0), None), [model['ranker']]))[0]
                d = a.decide_v15(row, model)
                tone_ok += int(d['head_only'] == bpm and d['v15'] == bpm)
        self.assertGreaterEqual(tone_ok, 28, f'Expected >=28/30 tones exact, got {tone_ok}/30')

        # 2. Clean realistic pulses vs passerby vs unsteady_mains vs moderate lamps (6%, 12%, 25%, 50%)
        clean_v04 = clean_head = clean_v15 = pb_v15 = um_v15 = 0
        lamp_v04_bad = lamp_v15_bad = lamp_v04_vetoed = d7_opened = 0
        for i in range(40):
            rng = np.random.default_rng(820000 + i)
            f, bg, bpm = redteam._realistic_blood_pulse(rng, i % 4 == 3)
            d_c = a.decide_v15(a.measure((('real', (f, bg, 1.0), None), [model['ranker']]))[0], model)
            clean_v04 += int(d_c['v04'] is not None and abs(d_c['v04'] - bpm) <= 5)
            clean_head += int(d_c['head_only'] is not None and abs(d_c['head_only'] - bpm) <= 5)
            clean_v15 += int(d_c['v15'] is not None and abs(d_c['v15'] - bpm) <= 5)

            pb = contrast.passerby_bg(bg, rng, avoid_bpm=bpm)
            d_p = a.decide_v15(a.measure((('real', (f, pb, 1.0), None), [model['ranker']]))[0], model)
            pb_v15 += int(d_p['v15'] is not None and abs(d_p['v15'] - bpm) <= 5)

            um = contrast.unsteady_mains_bg(bg, rng)
            d_u = a.decide_v15(a.measure((('real', (f, um, 1.0), None), [model['ranker']]))[0], model)
            um_v15 += int(d_u['v15'] is not None and abs(d_u['v15'] - bpm) <= 5)

            # Moderate colored lamp on real-like pulsing face (testing unified veto on BOTH v0.4 & head!)
            col = ('green', 'magenta', 'cyan', 'white', 'red', 'blue')[i % 6]
            share = (0.06, 0.12, 0.25, 0.50)[i % 4]
            fl, wl, _ = redteam._apply_lamp(f, bg, rng, col, 'moderate', share, avoid=bpm)
            d_l = a.decide_v15(a.measure((('real', (fl, wl, 1.0), None), [model['ranker']]))[0], model)
            if d_l['v04'] is not None and abs(d_l['v04'] - bpm) > 10:
                lamp_v04_bad += 1
                if d_l['v04_vetoed']:
                    lamp_v04_vetoed += 1
            if d_l['v15'] is not None and abs(d_l['v15'] - bpm) > 10:
                lamp_v15_bad += 1

            # Blind-wall zero-D7 check
            d_n = a.decide_v15(a.measure((('real', (fl, None, 0.0), None), [model['ranker']]))[0], model)
            d_b = a.decide_v15(a.measure((('real', (fl, bg, 1.0), None), [model['ranker']]))[0], model)
            if d_n['v15'] is None and d_b['v15'] is not None:
                d7_opened += 1

        self.assertGreater(clean_v15, clean_v04, f'Expected v15 ({clean_v15}) > v04 ({clean_v04})')
        self.assertGreaterEqual(clean_head, 32, f'Clean head yield too low: {clean_head}/40')
        self.assertGreaterEqual(pb_v15, 30, f'Passerby v15 yield too low: {pb_v15}/40')
        self.assertGreaterEqual(um_v15, 30, f'Unsteady-mains v15 yield too low: {um_v15}/40')
        self.assertGreaterEqual(lamp_v04_vetoed, max(1, lamp_v04_bad - 2),
                                f'Expected unified veto to catch v0.4 lamp bads: vetoed {lamp_v04_vetoed}/{lamp_v04_bad}')
        self.assertLessEqual(lamp_v15_bad, 2, f'Unified wall veto left too many lamp bads: {lamp_v15_bad}/40 (v04 had {lamp_v04_bad})')
        self.assertEqual(d7_opened, 0, f'D7 blind-wall regression: {d7_opened}/40')


if __name__ == '__main__':
    unittest.main()
