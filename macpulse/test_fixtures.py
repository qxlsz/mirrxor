"""Tests for deterministic synthetic GGUF/safetensors fixtures and loader isolation.

Run offline with:
    python -m unittest macpulse.test_fixtures
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np
from safetensors import safe_open
from safetensors.numpy import load as load_safetensors

from mac_app import capture
from macpulse.decoder import PulseDecoder
from macpulse.fixtures import (
    SYNTHETIC_ARCHITECTURE,
    SYNTHETIC_GGUF_SHA,
    SYNTHETIC_RANKER_SHA,
    SYNTHETIC_SAFETENSORS_SHA,
    build_synthetic_gguf,
    build_synthetic_safetensors,
    load_synthetic_weights,
    synthetic_gguf_header,
    synthetic_ranker_weights,
    write_synthetic_gguf,
    write_synthetic_model_pair,
    write_synthetic_safetensors,
)
from macpulse.verify import FixedFace, synthetic_frames
from macpulse.weights import RANKER_SHA, SOURCE_SHA, export, load_weights

REPO_ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_MODULES = (
    REPO_ROOT / "macpulse" / "weights.py",
    REPO_ROOT / "macpulse" / "decoder.py",
    REPO_ROOT / "macpulse" / "features.py",
    REPO_ROOT / "mac_app" / "app.py",
    REPO_ROOT / "mac_app" / "capture.py",
    REPO_ROOT / "mac_app" / "native.py",
    REPO_ROOT / "mac_app" / "synthetic.py",
    REPO_ROOT / "mac_app" / "__main__.py",
    REPO_ROOT / "pulse" / "v04.py",
)


def _parse_gguf_v3(blob: bytes) -> tuple[dict[str, str], list[tuple[str, int, tuple[int, ...], int, int]], int]:
    """Minimal canonical GGUF v3 parser for string metadata and 1D/ND tensor headers."""
    pos = 0
    magic, version, tensor_count, kv_count = struct.unpack_from("<4sIQQ", blob, pos)
    assert magic == b"GGUF" and version == 3
    pos += struct.calcsize("<4sIQQ")

    def read_str() -> str:
        nonlocal pos
        (length,) = struct.unpack_from("<Q", blob, pos)
        pos += 8
        value = blob[pos : pos + length].decode("utf-8")
        pos += length
        return value

    metadata: dict[str, str] = {}
    for _ in range(kv_count):
        key = read_str()
        (value_type,) = struct.unpack_from("<I", blob, pos)
        pos += 4
        assert value_type == 8, f"Expected GGUF string type 8, got {value_type}"
        metadata[key] = read_str()

    tensors = []
    for _ in range(tensor_count):
        name = read_str()
        (n_dims,) = struct.unpack_from("<I", blob, pos)
        pos += 4
        dims = struct.unpack_from(f"<{n_dims}Q", blob, pos)
        pos += 8 * n_dims
        ggml_type, offset = struct.unpack_from("<IQ", blob, pos)
        pos += 12
        tensors.append((name, n_dims, dims, ggml_type, offset))

    aligned_data_start = pos + (-pos % 32)
    return metadata, tensors, aligned_data_start


class SyntheticFixtureGenerationTests(unittest.TestCase):
    def test_generation_is_byte_deterministic_and_distinct_from_production(self) -> None:
        st_a = build_synthetic_safetensors()
        st_b = build_synthetic_safetensors()
        gg_a = build_synthetic_gguf()
        gg_b = build_synthetic_gguf()
        self.assertEqual(st_a, st_b)
        self.assertEqual(gg_a, gg_b)
        self.assertEqual(hashlib.sha256(st_a).hexdigest(), SYNTHETIC_SAFETENSORS_SHA)
        self.assertEqual(hashlib.sha256(gg_a).hexdigest(), SYNTHETIC_GGUF_SHA)
        self.assertNotEqual(SYNTHETIC_SAFETENSORS_SHA, SOURCE_SHA)
        self.assertNotEqual(SYNTHETIC_RANKER_SHA, RANKER_SHA)
        self.assertNotEqual(SYNTHETIC_ARCHITECTURE, "mirrxor_pulse_v04")

        with tempfile.TemporaryDirectory() as tmp:
            st1, gg1 = write_synthetic_model_pair(Path(tmp) / "run1")
            st2, gg2 = write_synthetic_model_pair(Path(tmp) / "run2")
            self.assertEqual(st1.read_bytes(), st2.read_bytes())
            self.assertEqual(gg1.read_bytes(), gg2.read_bytes())

    def test_safetensors_and_gguf_containers_are_structurally_valid(self) -> None:
        expected = synthetic_ranker_weights()
        with tempfile.TemporaryDirectory() as tmp:
            st_path, gg_path = write_synthetic_model_pair(tmp)

            # Verify safetensors via both numpy.load and safe_open metadata reader.
            loaded = load_safetensors(st_path.read_bytes())["ranker"]
            np.testing.assert_array_equal(loaded, expected)
            with safe_open(st_path, framework="numpy") as handle:
                meta = handle.metadata()
                self.assertEqual(meta["general.architecture"], SYNTHETIC_ARCHITECTURE)
                self.assertEqual(meta["fixture_only"], "true")
                self.assertEqual(meta["not_for_production"], "true")
                np.testing.assert_array_equal(handle.get_tensor("ranker"), expected)

            # Verify GGUF v3 binary structure, 32-byte alignment, and payload.
            blob = gg_path.read_bytes()
            header = synthetic_gguf_header()
            self.assertEqual(len(header) % 32, 0)
            self.assertTrue(blob.startswith(header))
            metadata, tensors, data_start = _parse_gguf_v3(blob)
            self.assertEqual(data_start, len(header))
            self.assertEqual(metadata["general.architecture"], SYNTHETIC_ARCHITECTURE)
            self.assertEqual(metadata[f"{SYNTHETIC_ARCHITECTURE}.fixture_only"], "true")
            self.assertEqual(
                metadata[f"{SYNTHETIC_ARCHITECTURE}.source_sha256"],
                SYNTHETIC_SAFETENSORS_SHA,
            )
            self.assertEqual(tensors, [("ranker", 1, (35,), 0, 0)])
            self.assertEqual(data_start % 32, 0)
            self.assertEqual(len(blob) - data_start, 35 * 4)
            np.testing.assert_array_equal(
                np.frombuffer(blob, "<f4", offset=data_start), expected
            )

            # Verify test-only loader returns identical weights for both formats.
            np.testing.assert_array_equal(load_synthetic_weights(st_path), expected)
            np.testing.assert_array_equal(load_synthetic_weights(gg_path), expected)

    @unittest.skipIf(
        importlib.util.find_spec("gguf") is None,
        "Optional gguf package not installed",
    )
    def test_gguf_reader_independently_parses_synthetic_fixture(self) -> None:
        from gguf import GGUFReader

        expected = synthetic_ranker_weights()
        with tempfile.TemporaryDirectory() as tmp:
            _, gg_path = write_synthetic_model_pair(tmp)
            reader = GGUFReader(gg_path)
            self.assertEqual(
                reader.get_field("general.architecture").contents(),
                SYNTHETIC_ARCHITECTURE,
            )
            self.assertEqual(
                reader.get_field(f"{SYNTHETIC_ARCHITECTURE}.fixture_only").contents(),
                "true",
            )
            self.assertEqual(
                reader.get_field(f"{SYNTHETIC_ARCHITECTURE}.source_sha256").contents(),
                SYNTHETIC_SAFETENSORS_SHA,
            )
            (tensor,) = reader.tensors
            self.assertEqual(tensor.name, "ranker")
            self.assertEqual(tensor.data.dtype, np.float32)
            np.testing.assert_array_equal(tensor.data, expected)

    def test_synthetic_loader_rejects_tampered_and_invalid_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path, gg_path = write_synthetic_model_pair(tmp)
            for src in (st_path, gg_path):
                raw = src.read_bytes()
                for idx in (0, len(raw) // 2, len(raw) - 1):
                    mutated = bytearray(raw)
                    mutated[idx] ^= 0x01
                    bad = Path(tmp) / f"flip_{idx}{src.suffix}"
                    bad.write_bytes(mutated)
                    with self.assertRaises(ValueError):
                        load_synthetic_weights(bad)
                truncated = Path(tmp) / f"trunc{src.suffix}"
                truncated.write_bytes(raw[:-4])
                with self.assertRaises(ValueError):
                    load_synthetic_weights(truncated)
                extended = Path(tmp) / f"extra{src.suffix}"
                extended.write_bytes(raw + b"\x00")
                with self.assertRaises(ValueError):
                    load_synthetic_weights(extended)

            wrong_ext = Path(tmp) / "synthetic-fixture.bin"
            wrong_ext.write_bytes(gg_path.read_bytes())
            with self.assertRaises(ValueError):
                load_synthetic_weights(wrong_ext)

            with self.assertRaises(ValueError):
                write_synthetic_safetensors(Path(tmp) / "bad.gguf")
            with self.assertRaises(ValueError):
                write_synthetic_gguf(Path(tmp) / "bad.safetensors")

    def test_synthetic_gguf_and_safetensors_decoder_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path, gg_path = write_synthetic_model_pair(tmp)
            dec_st = PulseDecoder(st_path, weight_loader=load_synthetic_weights)
            dec_gg = PulseDecoder(gg_path, weight_loader=load_synthetic_weights)
            for dec in (dec_st, dec_gg):
                dec.detector = FixedFace()

            for i, frame in enumerate(synthetic_frames(90)):
                r_st = dec_st.push(frame, i / 30)
                r_gg = dec_gg.push(frame, i / 30)
            self.assertEqual(r_st["bpm"], 90)
            self.assertEqual(r_gg["bpm"], 90)
            self.assertEqual(r_st["status"], "accepted")
            self.assertEqual(r_gg["status"], "accepted")
            np.testing.assert_array_equal(r_st["scores"], r_gg["scores"])

            for dec in (dec_st, dec_gg):
                dec.reset()
                dec.detector = FixedFace()
            for i, frame in enumerate(synthetic_frames("flat")):
                f_st = dec_st.push(frame, 100 + i / 30)
                f_gg = dec_gg.push(frame, 100 + i / 30)
            self.assertIsNone(f_st["bpm"])
            self.assertIsNone(f_gg["bpm"])
            self.assertEqual(f_st["status"], "frozen")
            self.assertEqual(f_gg["status"], "frozen")


class ProductionLoaderIsolationTests(unittest.TestCase):
    """Prove synthetic fixtures cannot be selected by production loaders by default."""

    def test_production_weights_and_decoder_reject_synthetic_fixtures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            st_path, gg_path = write_synthetic_model_pair(root)
            # Also copy fixtures to exact production filenames model.{safetensors,gguf}.
            prod_st = root / "model.safetensors"
            prod_gg = root / "model.gguf"
            prod_st.write_bytes(st_path.read_bytes())
            prod_gg.write_bytes(gg_path.read_bytes())

            for candidate in (st_path, gg_path, prod_st, prod_gg):
                with self.assertRaises(ValueError):
                    load_weights(candidate)
                with self.assertRaises(ValueError):
                    PulseDecoder(candidate)

            # Production exporter must refuse synthetic safetensors and create no file.
            exported = root / "exported.gguf"
            with self.assertRaises(ValueError):
                export(prod_st, exported)
            self.assertFalse(exported.exists())

    def test_capture_worker_default_factory_rejects_synthetic_fixtures_without_opening_camera(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            st_path, gg_path = write_synthetic_model_pair(tmp)
            for candidate in (st_path, gg_path):
                source = Mock(side_effect=AssertionError("camera source must not open"))
                with patch.object(capture, "send") as send:
                    capture.run(candidate, threading.Event(), source)
                source.assert_not_called()
                send.assert_called_once()
                self.assertIn("Model unavailable", send.call_args.args[0]["error"])

    def test_v04_reference_loader_rejects_synthetic_safetensors(self) -> None:
        pulse_dir = str(REPO_ROOT / "pulse")
        added_path = pulse_dir not in sys.path
        if added_path:
            sys.path.insert(0, pulse_dir)
        injected_av = "av" not in sys.modules and importlib.util.find_spec("av") is None
        preexisting = {name: sys.modules.get(name) for name in ("v04", "candidate", "pulse", "video")}
        if injected_av:
            sys.modules["av"] = types.ModuleType("av")
        try:
            import v04

            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                write_synthetic_safetensors(folder / "model.safetensors")
                (folder / "config.json").write_text(
                    json.dumps({"model_type": v04.TYPE, "sha256": SOURCE_SHA}),
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    v04.load_model(folder)
        finally:
            if injected_av:
                sys.modules.pop("av", None)
                for name, prev in preexisting.items():
                    if prev is None:
                        sys.modules.pop(name, None)
                    else:
                        sys.modules[name] = prev
            if added_path:
                sys.path.remove(pulse_dir)

    def test_production_modules_never_import_fixtures_or_expose_bypass(self) -> None:
        for path in PRODUCTION_MODULES:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(
                            "fixtures",
                            alias.name,
                            f"Production module {path.name} must not import fixtures",
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    self.assertNotIn(
                        "fixtures",
                        mod,
                        f"Production module {path.name} must not import from fixtures",
                    )
                    for alias in node.names:
                        self.assertNotEqual(
                            alias.name,
                            "fixtures",
                            f"Production module {path.name} must not import fixtures",
                        )
                        self.assertNotEqual(
                            alias.name,
                            "load_synthetic_weights",
                            f"Production module {path.name} must not import synthetic loader",
                        )

        weights_src = (REPO_ROOT / "macpulse" / "weights.py").read_text(encoding="utf-8")
        self.assertNotIn("synthetic", weights_src.lower())
        self.assertNotIn("environ", weights_src)
        self.assertNotIn("getenv", weights_src)

    def test_real_model_parity_suite_stays_separate_and_rejects_synthetic_weights(
        self,
    ) -> None:
        from mac_app.test_real_model_parity import RealModelParityTests

        with tempfile.TemporaryDirectory() as tmp:
            empty_dir = Path(tmp) / "empty"
            empty_dir.mkdir()
            # Default: skips cleanly when owner-local private weights are absent.
            with patch.dict(
                os.environ,
                {"MIRRXOR_REAL_MODEL_DIR": str(empty_dir)},
                clear=False,
            ):
                os.environ.pop("MIRRXOR_REQUIRE_REAL_MODELS", None)
                suite = unittest.defaultTestLoader.loadTestsFromTestCase(
                    RealModelParityTests
                )
                result = unittest.TestResult()
                suite.run(result)
                self.assertEqual(len(result.errors), 0)
                self.assertEqual(len(result.failures), 0)
                self.assertEqual(len(result.skipped), 3)

            # Explicit strict mode: fails loudly if real models are required but missing.
            with patch.dict(
                os.environ,
                {
                    "MIRRXOR_REAL_MODEL_DIR": str(empty_dir),
                    "MIRRXOR_REQUIRE_REAL_MODELS": "1",
                },
                clear=False,
            ):
                suite = unittest.defaultTestLoader.loadTestsFromTestCase(
                    RealModelParityTests
                )
                result = unittest.TestResult()
                suite.run(result)
                self.assertEqual(len(result.skipped), 0)
                self.assertEqual(len(result.errors) + len(result.failures), 3)

            # Pointing real-model parity at synthetic fixtures renamed to model.* must FAIL.
            spoof_dir = Path(tmp) / "spoof"
            spoof_dir.mkdir()
            write_synthetic_safetensors(spoof_dir / "model.safetensors")
            write_synthetic_gguf(spoof_dir / "model.gguf")
            with patch.dict(
                os.environ,
                {"MIRRXOR_REAL_MODEL_DIR": str(spoof_dir)},
                clear=False,
            ):
                os.environ.pop("MIRRXOR_REQUIRE_REAL_MODELS", None)
                suite = unittest.defaultTestLoader.loadTestsFromTestCase(
                    RealModelParityTests
                )
                result = unittest.TestResult()
                suite.run(result)
                self.assertEqual(len(result.skipped), 0)
                self.assertEqual(len(result.errors), 3)
                for _, trace in result.errors:
                    self.assertIn("ValueError", trace)


if __name__ == "__main__":
    unittest.main()
