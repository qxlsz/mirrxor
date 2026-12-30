"""Deterministic synthetic GGUF v3 and safetensors test fixtures for public CI.

Test-only module. Generates tiny analytic non-learned ranker weights in valid
canonical safetensors and GGUF v3 containers with a distinct non-production
architecture and digest so production loaders reject them by default.
Never ship, bundle, or select these fixtures in production code.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct

import numpy as np
from safetensors.numpy import load as load_safetensors

from .weights import RANKER_SHA as PRODUCTION_RANKER_SHA
from .weights import SOURCE_SHA as PRODUCTION_SOURCE_SHA

SYNTHETIC_ARCHITECTURE = "mirrxor_pulse_synthetic_fixture"
SYNTHETIC_SAFETENSORS_FILENAME = "synthetic-fixture.safetensors"
SYNTHETIC_GGUF_FILENAME = "synthetic-fixture.gguf"

# Analytic non-learned ranker indices for synthetic pulse fixtures:
#   index 0: sqrt(mean normalized pooled-POS spectral power)
#   index 4: pooled-POS normalized spectral power at candidate BPM
_SYNTHETIC_ACTIVE_INDICES = ((0, 0.5), (4, 0.5))


def synthetic_ranker_weights() -> np.ndarray:
    """Return a deterministic 35-element little-endian F32 synthetic ranker."""
    weights = np.zeros(35, dtype="<f4")
    for index, value in _SYNTHETIC_ACTIVE_INDICES:
        weights[index] = np.float32(value)
    return weights


def _gguf_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<Q", len(encoded)) + encoded


def build_synthetic_safetensors() -> bytes:
    """Return canonical byte-for-byte deterministic synthetic safetensors bytes."""
    payload = synthetic_ranker_weights().tobytes()
    header_obj = {
        "__metadata__": {
            "fixture_only": "true",
            "general.architecture": SYNTHETIC_ARCHITECTURE,
            "not_for_production": "true",
        },
        "ranker": {
            "dtype": "F32",
            "shape": [35],
            "data_offsets": [0, len(payload)],
        },
    }
    header = json.dumps(
        header_obj, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return struct.pack("<Q", len(header)) + header + payload


SYNTHETIC_RANKER_SHA = hashlib.sha256(
    synthetic_ranker_weights().tobytes()
).hexdigest()
SYNTHETIC_SAFETENSORS_SHA = hashlib.sha256(
    build_synthetic_safetensors()
).hexdigest()


def synthetic_gguf_header(source_sha: str = SYNTHETIC_SAFETENSORS_SHA) -> bytes:
    """Return canonical 32-byte-aligned GGUF v3 header for the synthetic fixture."""
    metadata = (
        ("general.architecture", SYNTHETIC_ARCHITECTURE),
        (f"{SYNTHETIC_ARCHITECTURE}.fixture_only", "true"),
        (f"{SYNTHETIC_ARCHITECTURE}.source_sha256", source_sha),
    )
    header = struct.pack("<4sIQQ", b"GGUF", 3, 1, len(metadata))
    for key, value in metadata:
        header += _gguf_string(key) + struct.pack("<I", 8) + _gguf_string(value)
    # One 1D F32 tensor named "ranker" of length 35 at offset 0.
    header += _gguf_string("ranker") + struct.pack("<IQIQ", 1, 35, 0, 0)
    return header + bytes(-len(header) % 32)


def build_synthetic_gguf() -> bytes:
    """Return canonical byte-for-byte deterministic synthetic GGUF v3 bytes."""
    return synthetic_gguf_header() + synthetic_ranker_weights().tobytes()


SYNTHETIC_GGUF_SHA = hashlib.sha256(build_synthetic_gguf()).hexdigest()

# Hard invariant: synthetic fixtures must never collide with production hashes.
assert SYNTHETIC_SAFETENSORS_SHA != PRODUCTION_SOURCE_SHA
assert SYNTHETIC_RANKER_SHA != PRODUCTION_RANKER_SHA


def write_synthetic_safetensors(path: str | Path) -> Path:
    """Write the deterministic synthetic safetensors fixture to path."""
    dest = Path(path)
    if dest.suffix != ".safetensors":
        raise ValueError("Synthetic safetensors fixture must use .safetensors suffix")
    dest.write_bytes(build_synthetic_safetensors())
    return dest


def write_synthetic_gguf(path: str | Path) -> Path:
    """Write the deterministic synthetic GGUF v3 fixture to path."""
    dest = Path(path)
    if dest.suffix != ".gguf":
        raise ValueError("Synthetic GGUF fixture must use .gguf suffix")
    dest.write_bytes(build_synthetic_gguf())
    return dest


def write_synthetic_model_pair(directory: str | Path) -> tuple[Path, Path]:
    """Write deterministic synthetic safetensors and GGUF fixtures into directory."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    safetensors_path = write_synthetic_safetensors(root / SYNTHETIC_SAFETENSORS_FILENAME)
    gguf_path = write_synthetic_gguf(root / SYNTHETIC_GGUF_FILENAME)
    return safetensors_path, gguf_path


def load_synthetic_weights(path: str | Path) -> np.ndarray:
    """Strictly load ONLY the deterministic synthetic test fixture weights.

    Rejects production weights, tampered bytes, unexpected schemas, and
    unsupported extensions. Intended exclusively for explicit test injection.
    """
    file_path = Path(path)
    with file_path.open("rb") as handle:
        data = handle.read(4097)
    if file_path.suffix == ".safetensors":
        if hashlib.sha256(data).hexdigest() != SYNTHETIC_SAFETENSORS_SHA:
            raise ValueError("Expected deterministic synthetic Pulse safetensors fixture")
        weights = load_safetensors(data)["ranker"]
    elif file_path.suffix == ".gguf":
        header = synthetic_gguf_header()
        if (
            not data.startswith(header)
            or len(data) != len(header) + 140
            or hashlib.sha256(data).hexdigest() != SYNTHETIC_GGUF_SHA
        ):
            raise ValueError("Expected deterministic synthetic Pulse GGUF fixture")
        weights = np.frombuffer(data, "<f4", offset=len(header)).copy()
    else:
        raise ValueError("Expected synthetic .gguf or .safetensors fixture")
    digest = hashlib.sha256(weights.tobytes()).hexdigest()
    if (
        weights.shape != (35,)
        or weights.dtype != np.float32
        or digest != SYNTHETIC_RANKER_SHA
        or digest == PRODUCTION_RANKER_SHA
    ):
        raise ValueError("Invalid synthetic Pulse ranker fixture")
    return weights
