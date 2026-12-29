"""Deterministic synthetic fixtures and adversarial corpora for MLX precision tests.

Isolated under experiments/mlx_precision/. Never touches production weights or
mac_app/. Uses disjoint non-production architectures and SHA-256 digests so
production loaders reject all fixtures by default.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct

import numpy as np
from safetensors.numpy import load as load_safetensors

from macpulse import features as signal
from macpulse.fixtures import (
    SYNTHETIC_GGUF_SHA,
    SYNTHETIC_RANKER_SHA,
    SYNTHETIC_SAFETENSORS_SHA,
    load_synthetic_weights,
    write_synthetic_model_pair,
)
from macpulse.weights import (
    RANKER_SHA as PRODUCTION_RANKER_SHA,
    SOURCE_SHA as PRODUCTION_SOURCE_SHA,
)

DENSE_ARCHITECTURE = "mirrxor_pulse_precision_dense_fixture"
DENSE_SAFETENSORS_FILENAME = "dense-signed-fixture.safetensors"
DENSE_GGUF_FILENAME = "dense-signed-fixture.gguf"


def dense_signed_ranker_weights() -> np.ndarray:
    """Return a deterministic 35-element dense signed non-dyadic F32 ranker.

    Unlike the 2-nonzero dyadic (0.5, 0.5) CI fixture in macpulse/fixtures.py,
    every one of the 35 elements is a non-dyadic float32 with mixed signs so
    real 35-term dot-product accumulation, cancellation, and reduced-precision
    rounding errors are exercised while clean physiological pulse windows remain
    accurately accepted in the real GATES operating range.
    """
    rng = np.random.default_rng(20261229)
    # Non-dyadic small signed background weights across all 35 features.
    weights = rng.normal(0.0, 0.018, size=35).astype(np.float64)
    # Positive pulse-band evidence weights on core pooled/POS/CHROM/coherence columns.
    signal_weights = {
        0: 0.2731,   # sqrt(mean pooled POS power)
        4: 0.2417,   # pooled POS power at candidate BPM
        5: 0.1639,   # sqrt(mean regional POS power)
        9: 0.1483,   # sqrt(pos * chrom)
        10: 0.1173,  # sqrt(mean CHROM power)
        14: 0.0917,  # sqrt(pos * color)
        19: 0.1329,  # pos * phase coherence
        24: 0.1047,  # half-window support
        29: 0.0613,  # pos * freq
        34: 0.0419,  # color * freq
    }
    # Explicit negative weights on noisy/competing secondary features for signed cancellation.
    negative_weights = {
        1: -0.0537,
        2: -0.0413,
        6: -0.0629,
        11: -0.0481,
        16: -0.0573,
        21: -0.0391,
        26: -0.0449,
        31: -0.0367,
    }
    for idx, val in signal_weights.items():
        weights[idx] = val
    for idx, val in negative_weights.items():
        weights[idx] = val
    return np.asarray(weights, dtype="<f4")


def _gguf_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    return struct.pack("<Q", len(encoded)) + encoded


def build_dense_safetensors() -> bytes:
    """Return canonical deterministic safetensors bytes for the dense signed ranker."""
    payload = dense_signed_ranker_weights().tobytes()
    header_obj = {
        "__metadata__": {
            "fixture_only": "true",
            "general.architecture": DENSE_ARCHITECTURE,
            "not_for_production": "true",
        },
        "ranker": {
            "dtype": "F32",
            "shape": [35],
            "data_offsets": [0, len(payload)],
        },
    }
    header = json.dumps(header_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return struct.pack("<Q", len(header)) + header + payload


DENSE_RANKER_SHA = hashlib.sha256(dense_signed_ranker_weights().tobytes()).hexdigest()
DENSE_SAFETENSORS_SHA = hashlib.sha256(build_dense_safetensors()).hexdigest()


def dense_gguf_header(source_sha: str = DENSE_SAFETENSORS_SHA) -> bytes:
    """Return canonical 32-byte-aligned GGUF v3 header for the dense signed fixture."""
    metadata = (
        ("general.architecture", DENSE_ARCHITECTURE),
        (f"{DENSE_ARCHITECTURE}.fixture_only", "true"),
        (f"{DENSE_ARCHITECTURE}.source_sha256", source_sha),
    )
    header = struct.pack("<4sIQQ", b"GGUF", 3, 1, len(metadata))
    for key, value in metadata:
        header += _gguf_string(key) + struct.pack("<I", 8) + _gguf_string(value)
    header += _gguf_string("ranker") + struct.pack("<IQIQ", 1, 35, 0, 0)
    return header + bytes(-len(header) % 32)


def build_dense_gguf() -> bytes:
    """Return canonical deterministic GGUF v3 bytes for the dense signed ranker."""
    return dense_gguf_header() + dense_signed_ranker_weights().tobytes()


DENSE_GGUF_SHA = hashlib.sha256(build_dense_gguf()).hexdigest()

# Hard isolation invariants: dense fixture never collides with production or canonical CI fixture.
assert DENSE_RANKER_SHA not in (PRODUCTION_RANKER_SHA, SYNTHETIC_RANKER_SHA)
assert DENSE_SAFETENSORS_SHA not in (PRODUCTION_SOURCE_SHA, SYNTHETIC_SAFETENSORS_SHA)
assert DENSE_GGUF_SHA != SYNTHETIC_GGUF_SHA


def write_dense_model_pair(directory: str | Path) -> tuple[Path, Path]:
    """Write deterministic dense signed safetensors and GGUF v3 fixtures."""
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    st_path = root / DENSE_SAFETENSORS_FILENAME
    gg_path = root / DENSE_GGUF_FILENAME
    st_path.write_bytes(build_dense_safetensors())
    gg_path.write_bytes(build_dense_gguf())
    return st_path, gg_path


def load_dense_weights(path: str | Path) -> np.ndarray:
    """Strictly load ONLY the deterministic dense signed test fixture weights."""
    file_path = Path(path)
    with file_path.open("rb") as handle:
        data = handle.read(4097)
    if file_path.suffix == ".safetensors":
        if hashlib.sha256(data).hexdigest() != DENSE_SAFETENSORS_SHA:
            raise ValueError("Expected deterministic dense signed safetensors fixture")
        weights = load_safetensors(data)["ranker"]
    elif file_path.suffix == ".gguf":
        header = dense_gguf_header()
        if (
            not data.startswith(header)
            or len(data) != len(header) + 140
            or hashlib.sha256(data).hexdigest() != DENSE_GGUF_SHA
        ):
            raise ValueError("Expected deterministic dense signed GGUF fixture")
        weights = np.frombuffer(data, "<f4", offset=len(header)).copy()
    else:
        raise ValueError("Expected .gguf or .safetensors fixture")
    digest = hashlib.sha256(weights.tobytes()).hexdigest()
    if (
        weights.shape != (35,)
        or weights.dtype != np.float32
        or digest != DENSE_RANKER_SHA
        or digest == PRODUCTION_RANKER_SHA
    ):
        raise ValueError("Invalid dense signed ranker fixture")
    return weights


def write_regime_model_pair(regime: str, directory: str | Path) -> tuple[Path, Path]:
    """Write (safetensors, gguf) pair for a protocol weight regime."""
    if regime == "canonical_fixture":
        return write_synthetic_model_pair(directory)
    if regime == "dense_signed":
        return write_dense_model_pair(directory)
    raise ValueError(f"Unknown weight regime: {regime}")


def loader_for_regime(regime: str):
    """Return strict weight loader callable for a protocol weight regime."""
    if regime == "canonical_fixture":
        return load_synthetic_weights
    if regime == "dense_signed":
        return load_dense_weights
    raise ValueError(f"Unknown weight regime: {regime}")


def synthetic_rgb_window(seed: int, kind: int | str) -> np.ndarray:
    """Generate a deterministic (600, 3, 3) synthetic RGB ROI window.

    Mirrors pulse/controls.py and macpulse/verify.py without importing pulse/.
    """
    rng = np.random.default_rng(seed)
    rgb = np.zeros((600, 3, 3), dtype=np.float64) + [165.0, 122.0, 95.0]
    if kind == "flat":
        return rgb
    noise = rng.normal(size=rgb.shape)
    if kind == "shared":
        noise = 0.8 * noise[:, :1] + 0.2 * noise
    elif kind == "smooth":
        noise = np.stack(
            [np.convolve(v, np.ones(9) / 3.0, "same") for v in noise.reshape(600, 9).T],
            1,
        ).reshape(rgb.shape)
    elif isinstance(kind, str) and kind.startswith("mix"):
        mix = int(kind[3:]) / 100.0
        noise = mix * noise[:, :1] + (1.0 - mix) * noise
    elif isinstance(kind, int):
        pulse = np.sin(2.0 * np.pi * kind / 60.0 * signal.GRID + rng.uniform(0.0, 2.0 * np.pi))
        rgb += pulse[:, None, None] * [0.12, 0.55, 0.08]
    elif kind != "white":
        raise ValueError(f"Unsupported synthetic RGB kind: {kind}")
    return rgb + 0.25 * noise


def synthetic_near_tie_window(index: int) -> np.ndarray:
    """Generate a dual-peak RGB window with two competing BPMs tuned near tie.

    Balances two separated physiological frequencies (delta >= 16 BPM) against
    the tilt curve clip(BPM/90, 0.4, 1.5) so top-1 and runner-up scores sit
    within ~1e-4..2e-2, exercising rank-flip and competing-peak sensitivity.
    """
    pairs = (
        (66, 84),
        (72, 92),
        (78, 100),
        (84, 108),
        (90, 114),
        (68, 104),
        (74, 118),
        (80, 126),
        (62, 96),
        (95, 130),
    )
    bpm_a, bpm_b = pairs[index % len(pairs)]
    rng = np.random.default_rng(50_000 + index)
    tilt_a = float(np.clip(bpm_a / 90.0, 0.4, 1.5))
    tilt_b = float(np.clip(bpm_b / 90.0, 0.4, 1.5))
    # Compensate tilt ratio roughly in amplitude space, then sweep tiny offsets around 1.0.
    offset = -0.025 + 0.050 * ((index % 13) / 12.0)
    amp_a = 0.42
    amp_b = amp_a * float(np.sqrt(tilt_a / tilt_b)) * (1.0 + offset)
    phase_a = rng.uniform(0.0, 2.0 * np.pi)
    phase_b = rng.uniform(0.0, 2.0 * np.pi)
    wave_a = np.sin(2.0 * np.pi * bpm_a / 60.0 * signal.GRID + phase_a)
    wave_b = np.sin(2.0 * np.pi * bpm_b / 60.0 * signal.GRID + phase_b)
    rgb = np.zeros((600, 3, 3), dtype=np.float64) + [165.0, 122.0, 95.0]
    rgb += (amp_a * wave_a + amp_b * wave_b)[:, None, None] * [0.12, 0.55, 0.08]
    return rgb + 0.20 * rng.normal(size=rgb.shape)


def synthetic_gate_boundary_window(index: int) -> np.ndarray:
    """Generate a physiological RGB window tuned near GATES peak/margin thresholds.

    Sweeps pulse amplitude relative to noise and adds mild secondary harmonics
    so peak scores cluster near minimum=0.15 and margins cluster near 0.03.
    """
    bpms = (60, 68, 75, 84, 92, 104, 118, 132, 148, 158)
    bpm = bpms[index % len(bpms)]
    rng = np.random.default_rng(70_000 + index)
    # Sweep SNR smoothly across the weak_peak (0.15) and weak_consensus transition band.
    snr_frac = (index % 20) / 19.0
    amp = 0.14 + 0.34 * snr_frac
    competing_bpm = bpm + 22 if bpm <= 135 else bpm - 24
    competing_amp = amp * (0.35 + 0.40 * ((index // 10) % 3) / 2.0)
    wave = np.sin(2.0 * np.pi * bpm / 60.0 * signal.GRID + rng.uniform(0.0, 2.0 * np.pi))
    comp = np.sin(2.0 * np.pi * competing_bpm / 60.0 * signal.GRID + rng.uniform(0.0, 2.0 * np.pi))
    rgb = np.zeros((600, 3, 3), dtype=np.float64) + [165.0, 122.0, 95.0]
    rgb += (amp * wave + competing_amp * comp)[:, None, None] * [0.12, 0.55, 0.08]
    noise = rng.normal(size=rgb.shape)
    # Add light spatial correlation so windows pass spatial_correlation and test score gates.
    shared = 0.55 * noise[:, :1] + 0.45 * noise
    return rgb + 0.30 * shared


def build_parity_corpus(corpus_spec: dict[str, object]) -> list[dict[str, object]]:
    """Build the locked 360-window synthetic parity corpus with precomputed features."""
    cases: list[dict[str, object]] = []
    # 1. Clean physiological windows (9 * 15 = 135).
    for bpm in corpus_spec["physiological_bpms"]:
        for s in range(int(corpus_spec["seeds_per_bpm"])):
            seed = 10_000 + int(bpm) * 100 + s
            rgb = synthetic_rgb_window(seed, int(bpm))
            cases.append(
                {
                    "id": f"phys_{bpm}_s{s}",
                    "slice": "physiological",
                    "expected_kind": str(bpm),
                    "is_flat": False,
                    "rgb": rgb,
                    "data": signal.transform(signal.features(rgb)),
                }
            )
    # 2. Out-of-band BPMs (3 * 10 = 30).
    for bpm in corpus_spec["out_of_band_bpms"]:
        for s in range(int(corpus_spec["seeds_per_oob"])):
            seed = 20_000 + int(bpm) * 100 + s
            rgb = synthetic_rgb_window(seed, int(bpm))
            cases.append(
                {
                    "id": f"oob_{bpm}_s{s}",
                    "slice": "out_of_band",
                    "expected_kind": str(bpm),
                    "is_flat": False,
                    "rgb": rgb,
                    "data": signal.transform(signal.features(rgb)),
                }
            )
    # 3. Non-pulse control windows (7 * 10 = 70).
    for c_idx, kind in enumerate(corpus_spec["control_kinds"]):
        for s in range(int(corpus_spec["seeds_per_control"])):
            seed = 30_000 + c_idx * 100 + s
            rgb = synthetic_rgb_window(seed, str(kind))
            cases.append(
                {
                    "id": f"ctrl_{kind}_s{s}",
                    "slice": "control",
                    "expected_kind": str(kind),
                    "is_flat": str(kind) == "flat",
                    "rgb": rgb,
                    "data": signal.transform(signal.features(rgb)),
                }
            )
    # 4. Near-tie dual-peak windows (65).
    for idx in range(int(corpus_spec["near_tie_windows"])):
        rgb = synthetic_near_tie_window(idx)
        cases.append(
            {
                "id": f"near_tie_{idx:02d}",
                "slice": "near_tie",
                "expected_kind": "near_tie",
                "is_flat": False,
                "rgb": rgb,
                "data": signal.transform(signal.features(rgb)),
            }
        )
    # 5. Gate-boundary windows (60).
    for idx in range(int(corpus_spec["gate_boundary_windows"])):
        rgb = synthetic_gate_boundary_window(idx)
        cases.append(
            {
                "id": f"gate_boundary_{idx:02d}",
                "slice": "gate_boundary",
                "expected_kind": "gate_boundary",
                "is_flat": False,
                "rgb": rgb,
                "data": signal.transform(signal.features(rgb)),
            }
        )
    assert len(cases) == int(corpus_spec["total_windows"])
    return cases


def build_long_run_feature_bank(bank_size: int = 64) -> list[tuple[np.ndarray, tuple]]:
    """Build a deterministic bank of realistic transformed pulse windows for long runs.

    Returns (matrix_f32, full_transformed_data) pairs covering clean BPMs and noise
    so 2,400 consecutive evaluations exercise realistic rank + decide cycles with
    fresh per-step perturbations.
    """
    bpms = (60, 66, 72, 78, 84, 90, 96, 105, 114, 120, 132, 144)
    bank: list[tuple[np.ndarray, tuple]] = []
    for i in range(bank_size):
        if i % 8 == 7:
            rgb = synthetic_rgb_window(90_000 + i, "white")
        else:
            rgb = synthetic_rgb_window(90_000 + i, bpms[i % len(bpms)])
        data = signal.transform(signal.features(rgb))
        bank.append((np.ascontiguousarray(data[0], dtype=np.float32), data))
    return bank
