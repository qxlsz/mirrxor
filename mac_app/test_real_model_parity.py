"""Explicit real-model parity tests for owner-local frozen Pulse v0.4 weights.

Kept separate from public CI tests (mac_app.test_app) which use deterministic
synthetic fixtures. Uses the default production PulseDecoder loader only — never
accepts synthetic fixtures.

Run privately when .private/macpulse/model.{gguf,safetensors} are present:
    python -m unittest mac_app.test_real_model_parity
    MIRRXOR_REQUIRE_REAL_MODELS=1 python -m unittest mac_app.test_real_model_parity
"""
from __future__ import annotations

import os
from pathlib import Path
import unittest
from unittest.mock import Mock

import numpy as np

from mac_app import native
from macpulse.decoder import PulseDecoder
from macpulse.verify import FixedFace, synthetic_frames


def _real_model_paths() -> tuple[Path, Path]:
    base = Path(
        os.environ.get("MIRRXOR_REAL_MODEL_DIR", str(native.ROOT / "macpulse"))
    )
    gguf_path = base / "model.gguf"
    safetensors_path = base / "model.safetensors"
    missing = [str(p) for p in (gguf_path, safetensors_path) if not p.is_file()]
    if missing:
        msg = (
            "Real-model parity tests require owner-local frozen weights "
            f"({', '.join(missing)}). Set MIRRXOR_REQUIRE_REAL_MODELS=1 to enforce."
        )
        if os.environ.get("MIRRXOR_REQUIRE_REAL_MODELS") == "1":
            raise FileNotFoundError(msg)
        raise unittest.SkipTest(msg)
    return gguf_path, safetensors_path


class RealModelParityTests(unittest.TestCase):
    """Explicit owner-local real-model decoder invalidation, recovery, and parity."""

    def test_real_model_decoder_invalidations(self) -> None:
        gguf_path, _ = _real_model_paths()
        decoder = PulseDecoder(gguf_path)
        decoder.detector = FixedFace()
        for i, frame in enumerate(synthetic_frames()):
            r = decoder.push(frame, i / 30)
        self.assertEqual(r["bpm"], 90)
        self.assertIsNone(decoder.push(frame, 20.6)["bpm"])
        for faces, reason in [
            ([], "face"),
            ([[0, 0, 80, 80]] * 2, "multiple_faces"),
            ([[80, 80, 80, 80]], "motion"),
        ]:
            decoder.reset()
            decoder.detector = FixedFace()
            decoder.push(frame, 0)
            decoder.detector = Mock()
            decoder.detector.detectMultiScale.return_value = np.array(faces)
            r = decoder.push(frame, 0.3)
            self.assertEqual(r["status"], reason)
            self.assertIsNone(r["bpm"])
        decoder.reset()
        self.assertFalse(decoder.batch)

    def test_real_model_freeze_noise_recovery_and_clock(self) -> None:
        gguf_path, safetensors_path = _real_model_paths()
        for path in (gguf_path, safetensors_path):
            decoder = PulseDecoder(path)
            decoder.detector = FixedFace()
            for i, frame in enumerate(synthetic_frames()):
                r = decoder.push(frame, i / 30)
            self.assertEqual(r["bpm"], 90)
            rng = np.random.default_rng(2026)
            for i in range(90):
                noisy = (
                    frame
                    if i < 30
                    else (frame + rng.integers(-1, 2, frame.shape)).astype(np.uint8)
                )
                r = decoder.push(noisy, 20 + i / 30)
                self.assertIsNone(r["bpm"])
                self.assertFalse(r["scores"] or r["trace"])
                self.assertEqual(r["reading_id"], 1)
            self.assertEqual(r["status"], "frozen")
            for i, frame in enumerate(synthetic_frames()):
                r = decoder.push(frame, 23 + i / 30)
                if i < 599:
                    self.assertIsNone(r["bpm"])
            if not r["bpm"]:
                r = decoder.push(next(synthetic_frames()), 43)
            self.assertEqual(r["bpm"], 90)
            self.assertGreaterEqual(r["window_start"], 23)
            for t in (41, 42, 44, float("nan")):
                decoder.reset()
                decoder.push(frame, 42)
                r = decoder.push(frame, t)
                self.assertEqual(r["status"], "gap")
                self.assertFalse(
                    r["bpm"] or r["trace"] or r["scores"] or decoder.batch
                )

    def test_real_model_gguf_and_safetensors_score_parity(self) -> None:
        gguf_path, safetensors_path = _real_model_paths()
        dec_gg = PulseDecoder(gguf_path)
        dec_st = PulseDecoder(safetensors_path)
        for dec in (dec_gg, dec_st):
            dec.detector = FixedFace()
        for i, frame in enumerate(synthetic_frames(90)):
            r_gg = dec_gg.push(frame, i / 30)
            r_st = dec_st.push(frame, i / 30)
        self.assertEqual(r_gg["bpm"], 90)
        self.assertEqual(r_st["bpm"], 90)
        self.assertEqual(r_gg["status"], "accepted")
        self.assertEqual(r_st["status"], "accepted")
        np.testing.assert_array_equal(r_gg["scores"], r_st["scores"])


if __name__ == "__main__":
    unittest.main()
