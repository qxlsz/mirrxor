"""Unit and falsification tests for experiments/signal-loss synthetic codec suite."""
from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import synthetic_codec_test as sct  # noqa: E402


class SyntheticCodecTests(unittest.TestCase):
    def test_pos_and_spectrum_exact_sinusoid(self):
        # Pure physiological RGB sinusoid at 78 BPM should recover exact 78 BPM and >90% ±3 mass.
        bpm = 78
        omega = 2.0 * math.pi * (bpm / 60.0) / sct.FPS
        rgb = [
            (
                180.0 + 0.35 * math.sin(omega * t),
                140.0 + 1.00 * math.sin(omega * t),
                115.0 + 0.55 * math.sin(omega * t),
            )
            for t in range(sct.FRAMES)
        ]
        spec = sct.normalized_spectrum(sct.pos_1d(rgb))
        peak = max(sct.BPM_GRID, key=lambda b: spec[b])
        self.assertEqual(peak, bpm)
        mass = sum(spec[b] for b in range(bpm - 3, bpm + 4))
        self.assertGreater(mass, 0.90)

    def test_flat_signal_is_finite_and_zero_sac(self):
        flat = [[(150.0, 120.0, 100.0)] * 3 for _ in range(sct.FRAMES)]
        sac_g = [[120.0] * 4 for _ in range(sct.FRAMES)]
        edge = [100.0] * sct.FRAMES
        res = sct.evaluate_traces({"rois": flat, "sac_g": sac_g, "edge_luma": edge}, 72)
        self.assertEqual(res["freeze_frac"], 1.0)
        self.assertEqual(res["chroma_floor"], 0.0)
        self.assertEqual(res["sac"], 0.0)
        self.assertEqual(res["ref_mass_pct"], 0.0)

    def test_recorded_results_falsification_invariants(self):
        data = json.loads((HERE / "synthetic-results.json").read_text())

        # 1. Amplitude-dependent collapse (Nowara 2021 Sec 4.4 / quantization dead-zone):
        # Moderate PPG retains strong mass at CRF 28; low-amp dark skin collapses to null (~5%).
        mod = data["exp1_crf_sweep"]["moderate_ppg_amp1.5"]
        low = data["exp1_crf_sweep"]["low_amp_dark_skin_amp0.6"]
        self.assertEqual(mod["raw"]["within5"], 3)
        self.assertEqual(low["raw"]["within5"], 3)
        self.assertGreater(mod["h264_crf28"]["mean_ref_mass_pct"], 25.0)
        self.assertLess(low["h264_crf28"]["mean_ref_mass_pct"], 10.0)
        self.assertEqual(low["h264_crf28"]["within5"], 0)
        self.assertGreater(low["h264_crf28"]["mean_freeze_frac"], 0.90)

        # 2. Mechanism ablation: inter-frame quantization dead-zone dominates over 4:2:0 chroma subsampling.
        abl = data["exp2_mechanism_ablation"]
        self.assertEqual(abl["h264_intra_crf43"]["abs_err_bpm"], 0)
        self.assertGreater(abl["h264_intra_crf43"]["ref_mass_pct"], 70.0)
        self.assertGreater(abl["h264_444_crf43"]["abs_err_bpm"], 10)
        self.assertLess(abl["h264_444_crf43"]["ref_mass_pct"], 20.0)
        self.assertGreater(abl["mcd_cascade_crf43"]["abs_err_bpm"], 10)
        self.assertLess(abl["mcd_cascade_crf43"]["ref_mass_pct"], 10.0)
        self.assertGreater(abl["mcd_cascade_crf43"]["freeze_frac"], 0.95)

        # 3. Non-color edge-BCG confound survives CRF 43 while interior skin color stays null.
        bcg = data["exp4_edge_bcg_confound"]
        for mode in ("raw", "h264_crf28", "h264_crf36", "h264_crf43"):
            self.assertEqual(bcg[mode]["edge_abs_err_bpm"], 0)
            self.assertGreater(bcg[mode]["edge_ref_mass_pct"], 80.0)
            self.assertLess(bcg[mode]["ref_mass_pct"], 10.0)
            self.assertGreater(bcg[mode]["abs_err_bpm"], 5)

        # 4. Null controls stay near uniform null (~5.04%) across seeds and CRF levels.
        null_masses = [
            data["exp5_null_controls"][s][m]["ref_mass_pct"]
            for s in ("seed_501", "seed_502", "seed_503")
            for m in ("raw", "h264_crf28", "h264_crf43")
        ]
        self.assertLess(sum(null_masses) / len(null_masses), 8.0)

    def test_live_ffmpeg_mechanism_smoke(self):
        # Live end-to-end FFmpeg check: all-intra CRF 43 preserves pulse while cascaded CRF 43 destroys it.
        raw = sct.generate_raw_frames(bpm=84, amp_g=1.5, noise_sigma=1.5, seed=284)
        dec_intra, _ = sct.transcode_frames(raw, "h264_intra_crf43")
        dec_casc, _ = sct.transcode_frames(raw, "mcd_cascade_crf43")
        m_intra = sct.evaluate_traces(sct.extract_traces(dec_intra), 84)
        m_casc = sct.evaluate_traces(sct.extract_traces(dec_casc), 84)
        self.assertEqual(m_intra["abs_err_bpm"], 0)
        self.assertGreater(m_intra["ref_mass_pct"], 70.0)
        self.assertGreater(m_casc["abs_err_bpm"], 10)
        self.assertLess(m_casc["ref_mass_pct"], 10.0)


if __name__ == "__main__":
    unittest.main()
