# Pre-Registered Plan: Offline MLX Numerical Precision, Edge-Case Safety, and Long-Run Metal Stability

Locked **before** running any benchmark measurements, following `research-value-loop`.
Canonical machine-readable spec: [`protocol.py`](protocol.py).

## Research-Value-Loop Decision Record (Pre-Experiment)

- **Claim and gap:** MirrXor's Mac pulse ranker (`macpulse/decoder.py`: `scores = (matrix @ weights) * tilt`, shape `(139, 35) @ (35,) * (139,)`, followed by `macpulse/features.py` `measurements()` and `decide()` with `GATES = (0.12, 0.025, 0.15, 0.03)`) currently forces MLX Metal `float32`. Existing offline verification (`macpulse/DECODER.md` and `mac_app/test_soak.py`) tested only `float32` on Metal over 41–101 evaluations and 260 synthetic windows. We lack discriminating evidence on:
  1. Whether reduced-precision Metal (`float16`, `bfloat16`) preserves score parity, BPM agreement, rank ordering, and abstention decisions—not just on the 2-nonzero dyadic CI fixture (`w[0]=0.5, w[4]=0.5`), which hides rounding errors, but on dense 35-element signed rankers, near-tie candidate peaks, and gate-boundary windows.
  2. Whether Metal memory (`active`, `cache`, `peak`) and latency (`p50`, `p99`, `max`) stay flat over **2,400 consecutive window evaluations** (~40 minutes of 1 Hz live streaming) without cache clearing vs. with periodic `mx.clear_cache()` every 250 evaluations.
  3. Whether MLX Metal/CPU backends handle adversarial numerical inputs safely (flat/near-zero variance frames, saturated/high-gain inputs, subnormal/denormal values, `NaN`/`Inf` injection, and non-contiguous slices), and whether MLX CPU `float32` is a viable deterministic fallback.
- **Closest rival:**
  - Adopting `float16` or `bfloat16` on Metal based on sparse CI-fixture parity alone.
  - Extrapolating 41–101 evaluation soak tests to multi-thousand-window sessions without testing periodic vs. disabled Metal cache clearing.
  - Relying solely on `PulseDecoder`'s existing Metal-only path without quantifying CPU `float32` fallback latency/parity or auditing non-finite propagation through `argmax` / `decide()`.
- **Value:** Resolves the Apple Silicon dtype, cache-management, and CPU-fallback policy for MirrXor's Mac pulse path with exact falsifiable evidence before any production code change.
- **Decisive evidence:** Isolated offline benchmark + forward/reverse regression suite under `experiments/mlx_precision/` across 4 backends × 2 container formats (`.safetensors`, `.gguf`) × 2 synthetic weight regimes (`canonical_fixture`, `dense_signed`), covering 360 parity windows, 2,400-eval sequential runs (periodic vs. no cache clear), and all 5 adversarial input categories.
- **Decision and bounds:** Keep `mac_app/` and `macpulse/` untouched; synthetic weights and synthetic inputs only; zero private weights, zero physical cameras, zero network/downloads, zero paid compute; clean up any temporary environments; record observed results, limits, and explicit guardrail recommendations in `docs/mac-camera-preflight.md`.

## Backend, Format, and Weight Matrix

| Axis | Values |
| --- | --- |
| Backends (4) | `cpu_float32` (**reference**), `metal_float32` (production), `metal_float16`, `metal_bfloat16` |
| Container formats (2) | `.safetensors`, `.gguf` (canonical 32-byte-aligned GGUF v3, F32 `(35,)` tensor `"ranker"`) |
| Synthetic weight regimes (2) | `canonical_fixture` (`macpulse/fixtures.py`, 2-nonzero `0.5/0.5`), `dense_signed` (isolated 35-element signed non-dyadic F32 ranker) |
| Long-run cache policies (2) | `none` (no cache clearing during 2,400 evals), `periodic_250` (`mx.clear_cache()` every 250 evals) |

## Pre-Registered Pass / Fail Thresholds

### 1. Numerical Parity & Decision Agreement (vs. `cpu_float32`, 360 windows × 2 regimes)
- **Max abs score diff:** `<= 1e-5` (production pass); `> 1e-3` triggers explicit reduced-precision fail flag.
- **Max BPM drift (jointly accepted windows):** `0` BPM.
- **Top-1 rank-flip rate (non-flat windows):** `0.0%` (`top-5` diagnostic threshold `<= 0.5%`).
- **Abstention agreement & exact status/reason agreement:** `100.0%`.
- **Format parity (`.safetensors` vs. `.gguf` within backend):** `0.0` exact bitwise diff.

### 2. Long-Run Sequential Stability (2,400 consecutive window evaluations)
- **Active memory drift (eval 100 → eval 2,400):** `0` bytes.
- **Cache memory drift (eval 100 → eval 2,400):** `<= 1 MiB` (`1,048,576` bytes).
- **Peak Metal memory:** `<= 16 MiB`.
- **Post-delete / post-`clear_cache()` reclamation:** active `<= 64 KiB`, cache `0` bytes.
- **Latency (`rank()` per evaluation):** `p50 <= 5.0 ms`, `p99 <= 15.0 ms`, `max <= 33.3 ms` (30 fps budget), latency creep ratio `p50(last 400) / p50(first 400 post-warmup) <= 1.5`.
- **Periodic cache clearing policy rule:** Recommend periodic clearing only if `none` leaks cache (`> 1 MiB` drift) or periodic clearing reduces cache/peak without increasing `p99` latency by `> 25%`.

### 3. Adversarial Numerical Inputs (5 Categories)
1. **Near-zero variance / flat frames:** `100%` abstention, zero `NaN`/`Inf`.
2. **Saturated / high-gain frames & matrices:** `100%` abstention on clipped `0`/`255` frames; `float32` maintains finite `rtol <= 1e-5` on high-gain matrices (`1e3..1e5`); flag any backend that overflows finite high-gain inputs to `Inf`/`NaN`.
3. **Subnormal / denormal inputs:** Zero `NaN`/`Inf`, zero crash, `<= 5x` latency slowdown; quantify exact underflow-to-zero rate for `float16` vs. `bfloat16` vs. `float32`.
4. **NaN / +Inf / -Inf injection:** `100%` abstention on RGB-level `NaN`/`Inf` via `resample()`; audit raw vs. finite-guarded ranker-matrix `NaN`/`Inf` handling (`100%` abstention required under finite guardrail).
5. **Non-contiguous slices (strided, reversed, Fortran-order, buffer views):** `0.0` exact bitwise diff vs. contiguous copies across all 4 backends.

## Pre-Registered Predictions

- **P1 (`H1_METAL_FP32_PARITY`):** `metal_float32` passes every parity threshold (`max_abs_diff <= 1e-6`, `0` BPM drift, `0%` top-1 flips, `100%` abstention/reason agreement, `0.0` format diff).
- **P2 (`H2_REDUCED_PRECISION_FAILURE`):** `canonical_fixture` (`0.5, 0.5`) masks reduced-precision defects on easy windows, whereas `dense_signed` + near-tie/gate-boundary windows expose `metal_bfloat16` (`max_abs_diff ~ 5e-3..3e-2`, rank/abstention flips) and `metal_float16` (`max_abs_diff ~ 5e-4..3e-3`, high-gain overflow above `65,504`, subnormal flush `< 5.96e-8`), causing both to fail production eligibility.
- **P3 (`H3_LONG_RUN_STABILITY_AND_CACHE`):** Over 2,400 evals on fixed `(139, 35)` shapes, Metal active memory has `0 B` drift and cache stays flat/bounded (`<= 1 MiB`) even without cache clearing; periodic clearing adds no leak benefit and equal or higher `p99`/`max` latency; MLX `cpu_float32` achieves lower median `rank()` latency than `metal_float32` due to GPU dispatch overhead.
- **P4 (`H4_ADVERSARIAL_AND_NAN_GUARDRAIL`):** All 4 backends match `0.0` diff on non-contiguous slices and abstain on flat/saturated/RGB-NaN frames, while direct ranker-matrix `NaN` injection exposes an unguarded `argmax`/comparison hazard in raw `decide()`, proving an explicit finite-score guardrail is mandatory.
