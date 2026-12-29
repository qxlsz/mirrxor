"""Pre-registered protocol for offline MLX numerical precision & stability benchmarks.

Locked in the first commit BEFORE running any benchmark measurements, per the
research-value-loop workflow. All hypotheses, backend/dtype/format matrices,
pass/fail thresholds, and directional predictions are frozen here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json

PROTOCOL_VERSION = "1.0.0"

# Reference backend for numerical parity and decision agreement.
REFERENCE_BACKEND = "cpu_float32"

# Exact device/dtype matrix under evaluation.
BACKENDS: tuple[dict[str, str], ...] = (
    {"id": "cpu_float32", "device": "cpu", "dtype": "float32", "role": "reference"},
    {"id": "metal_float32", "device": "gpu", "dtype": "float32", "role": "production"},
    {"id": "metal_float16", "device": "gpu", "dtype": "float16", "role": "candidate"},
    {"id": "metal_bfloat16", "device": "gpu", "dtype": "bfloat16", "role": "candidate"},
)

# Container formats exercised in mac_app / macpulse.
MODEL_FORMATS: tuple[str, ...] = ("safetensors", "gguf")

# Synthetic weight regimes (zero real private weights).
WEIGHT_REGIMES: tuple[str, ...] = (
    "canonical_fixture",  # macpulse/fixtures.py 2-nonzero dyadic (0.5, 0.5)
    "dense_signed",       # isolated 35-element dense signed non-dyadic F32 ranker
)

# Cache-clearing policies for the long-run sequential stability suite.
CACHE_POLICIES: tuple[dict[str, object], ...] = (
    {"id": "none", "clear_every": 0},
    {"id": "periodic_250", "clear_every": 250},
)

# Fixed workload sizes (deterministic, offline, bounded).
N_LONG_RUN_EVALS = 2400          # > 2,000 consecutive window evaluations per run
LONG_RUN_WARMUP_EVALS = 100      # post-warmup steady-state baseline checkpoint
LONG_RUN_CHECKPOINT_STEP = 400   # memory/latency checkpoint cadence

# Parity corpus composition (360 deterministic synthetic windows total).
PARITY_CORPUS_SPEC: dict[str, object] = {
    "physiological_bpms": (55, 60, 72, 85, 90, 105, 120, 140, 165),
    "seeds_per_bpm": 15,                   # 9 * 15 = 135 clean physiological windows
    "out_of_band_bpms": (36, 39, 186),
    "seeds_per_oob": 10,                   # 3 * 10 = 30 out-of-band windows
    "control_kinds": ("flat", "white", "smooth", "shared", "mix30", "mix50", "mix60"),
    "seeds_per_control": 10,               # 7 * 10 = 70 non-pulse control windows
    "near_tie_windows": 65,                # dual-peak / close-competing BPM windows
    "gate_boundary_windows": 60,           # synthetic windows tuned near peak/margin/quality gates
    "total_windows": 360,
}

# Adversarial numerical input categories (all 5 required categories).
ADVERSARIAL_CATEGORIES: tuple[str, ...] = (
    "near_zero_flat",          # constant flat & sub-quantization near-zero variance frames
    "saturated_high_gain",     # uint8 0/255 clipped frames & extreme high-gain matrices (1e3..1e5)
    "subnormal_denormal",      # float32 subnormals (~1e-40) & float16 subnormal/underflow (~1e-6..1e-8)
    "nan_inf_injection",       # NaN / +Inf / -Inf in RGB windows and directly in ranker matrix
    "non_contiguous_slices",   # strided, reversed, Fortran-order, and buffer-sliced matrix & weights
)


@dataclass(frozen=True)
class ParityThresholds:
    """Pre-registered production-eligibility parity thresholds vs cpu_float32."""

    max_abs_score_diff: float = 1e-5
    max_bpm_drift: float = 0.0
    max_top1_rank_flip_rate: float = 0.0
    max_top5_rank_flip_rate: float = 0.005
    min_abstention_agreement: float = 1.0
    min_reason_agreement: float = 1.0
    max_format_diff: float = 0.0  # safetensors vs GGUF bitwise parity within backend
    reduced_precision_fail_score_diff: float = 1e-3


@dataclass(frozen=True)
class StabilityThresholds:
    """Pre-registered long-run (2,400 eval) memory & latency stability thresholds."""

    min_evals: int = 2000
    max_active_memory_drift_bytes: int = 0
    max_cache_memory_drift_bytes: int = 1024 * 1024         # 1 MiB
    max_peak_memory_bytes: int = 16 * 1024 * 1024           # 16 MiB
    max_post_del_active_bytes: int = 64 * 1024              # 64 KiB
    expected_post_clear_cache_bytes: int = 0
    max_p50_ms: float = 5.0
    max_p99_ms: float = 15.0
    max_single_eval_ms: float = 33.3                        # single 30 fps frame budget
    max_latency_creep_ratio: float = 1.5                    # p50(last 400) / p50(first 400 post-warmup)
    periodic_clear_max_p99_penalty_ratio: float = 1.25


@dataclass(frozen=True)
class AdversarialThresholds:
    """Pre-registered safety thresholds for adversarial numerical inputs."""

    flat_abstention_rate: float = 1.0
    saturated_frame_abstention_rate: float = 1.0
    non_contiguous_max_abs_diff: float = 0.0                # exact bitwise match vs contiguous
    subnormal_max_slowdown_ratio: float = 5.0
    rgb_nan_inf_abstention_rate: float = 1.0
    guarded_matrix_nan_inf_abstention_rate: float = 1.0
    high_gain_fp32_rtol: float = 1e-5


PARITY_THRESHOLDS = ParityThresholds()
STABILITY_THRESHOLDS = StabilityThresholds()
ADVERSARIAL_THRESHOLDS = AdversarialThresholds()

# Pre-registered hypotheses & falsifiable directional predictions.
HYPOTHESES: tuple[dict[str, str], ...] = (
    {
        "id": "H1_METAL_FP32_PARITY",
        "statement": (
            "MLX Metal float32 matches MLX CPU float32 within <= 1e-5 max abs score diff "
            "(predicted <= 1e-6), with 0 BPM drift, 0.0% top-1 rank flips, 100% abstention "
            "and reason agreement, and exact 0.0 safetensors-vs-GGUF diff across both "
            "canonical sparse and dense signed 35-element synthetic rankers."
        ),
        "falsifier": (
            "Any score diff > 1e-5, any BPM drift, any top-1 flip, any abstention mismatch, "
            "or any safetensors-vs-GGUF divergence on Metal float32."
        ),
    },
    {
        "id": "H2_REDUCED_PRECISION_FAILURE",
        "statement": (
            "MLX Metal float16 and bfloat16 fail production parity on dense signed and "
            "near-tie/gate-boundary windows: bfloat16 exceeds 1e-3 max abs score diff "
            "(predicted 5e-3..3e-2) with non-zero rank flips and/or abstention flips; "
            "float16 exceeds 1e-5 (predicted 5e-4..3e-3), risks boundary flips, overflows "
            "to Inf/NaN above 65,504 on high-gain matrices, and flushes < 5.96e-8 subnormals "
            "to exact zero — even if canonical 2-nonzero dyadic fixtures hide these defects."
        ),
        "falsifier": (
            "Both float16 and bfloat16 pass <= 1e-5 parity, zero flips, 100% abstention "
            "agreement, and finite high-gain behavior across dense signed and boundary suites."
        ),
    },
    {
        "id": "H3_LONG_RUN_STABILITY_AND_CACHE",
        "statement": (
            "Over 2,400 consecutive evaluations on fixed (139, 35) ranker tensors, Metal "
            "active memory has 0 B drift and cache memory stays bounded (<= 1 MiB drift) "
            "even with no periodic cache clearing. Periodic mx.clear_cache() every 250 evals "
            "yields no leak-prevention benefit and adds equal or slightly higher p99/max "
            "re-allocation latency. MLX CPU float32 achieves lower median rank() latency "
            "than Metal float32 because GPU command-buffer dispatch outweighs 139x35 FLOPs."
        ),
        "falsifier": (
            "Unbounded active/cache memory growth (> 1 MiB drift) without periodic cache "
            "clearing, latency creep > 1.5x, or Metal float32 beating CPU float32 on median "
            "single-window 139x35 rank latency."
        ),
    },
    {
        "id": "H4_ADVERSARIAL_AND_NAN_GUARDRAIL",
        "statement": (
            "All 4 backends produce exact 0.0 diff on non-contiguous slices and abstain on "
            "flat/saturated/RGB-NaN frames via existing CPU signal checks. However, direct "
            "NaN injection into the ranker score path exposes an unguarded hazard if "
            "finite-score checks are absent (because np.argmax(NaN) selects index 0 = 42 BPM "
            "and Python nan < threshold evaluates to False), requiring an explicit finite-score "
            "fail-closed guardrail."
        ),
        "falsifier": (
            "Non-contiguous slices diverge from contiguous copies, or unguarded raw decide() "
            "already fails closed on every NaN/Inf score vector without an explicit finite guard."
        ),
    },
)


def protocol_payload() -> dict[str, object]:
    """Return canonical JSON-serializable protocol specification."""
    return {
        "protocol_version": PROTOCOL_VERSION,
        "reference_backend": REFERENCE_BACKEND,
        "backends": list(BACKENDS),
        "model_formats": list(MODEL_FORMATS),
        "weight_regimes": list(WEIGHT_REGIMES),
        "cache_policies": list(CACHE_POLICIES),
        "n_long_run_evals": N_LONG_RUN_EVALS,
        "long_run_warmup_evals": LONG_RUN_WARMUP_EVALS,
        "long_run_checkpoint_step": LONG_RUN_CHECKPOINT_STEP,
        "parity_corpus_spec": PARITY_CORPUS_SPEC,
        "adversarial_categories": list(ADVERSARIAL_CATEGORIES),
        "thresholds": {
            "parity": asdict(PARITY_THRESHOLDS),
            "stability": asdict(STABILITY_THRESHOLDS),
            "adversarial": asdict(ADVERSARIAL_THRESHOLDS),
        },
        "hypotheses": list(HYPOTHESES),
    }


def protocol_sha256() -> str:
    """Return deterministic SHA-256 digest of the locked protocol specification."""
    blob = json.dumps(protocol_payload(), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()
