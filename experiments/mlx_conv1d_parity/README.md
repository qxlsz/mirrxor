# Offline MLX Float32 `temporal_conv1d` Inference & Parity Benchmark

**Preregistered Lock (Phase 1 — committed before implementation)**

This isolated experiment builds and verifies an offline Apple Silicon **MLX float32** inference runner, fail-closed guardrail layer, zero-dependency pure-Python float32 fallback, 3-way cross-runtime numerical parity benchmark (MLX float32 vs. pure-Python float32 vs. Node ESM [`webapp/public/model_runtime.mjs`](../../webapp/public/model_runtime.mjs)), adversarial safety suite, and 1,800-window soak test for MirrXor's clean-room **`temporal_conv1d`** neural rPPG architecture (`origin/qxlsz/browser-v1-blood`, commit `2db8a77`).

## Scope & Safety Boundaries

- **Strict directory scope:** All code, tests, and benchmark reports live solely under `experiments/mlx_conv1d_parity/`. Zero edits to production `mac_app/` or `webapp/`.
- **Offline & synthetic-only:** Zero network calls, zero Hub uploads, zero private/FIT/holdout datasets. All benchmark windows are deterministic, SHA-256-seeded synthetic `(600, 3, 3)` RGB streams (20.0 s at 30 Hz, 3 facial ROIs × 3 channels R/G/B).
- **Clean-room architecture:** Exact `mirrxor-browser-weights-v1` / `temporal_conv1d` tensor layout from `2db8a77`:
  - 7 dilated `conv1d` layers (bias-free), 1,832 float32 parameters, 7,328 bytes (7.16 KiB) little-endian `<f4` `weights.bin` + `manifest.json` with SHA-256 verification.
  - Primary benchmark bundle uses deterministic synthetic float32 weights matching the exact tensor shapes and serialization format so the entire suite is 100% self-contained in git without external weight dependencies.
  - Optional secondary verification checks the clean-room Apache-2.0 `mirrxor-browser-v1` weights (`weights_sha256 = 1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c`) when present locally on disk.

## Locked `temporal_conv1d` Architecture & Tensor Layout

Input: `(600, 3, 3)` RGB in `[0.0, 255.0]` -> per-channel relative normalization `(x / max(1.0, mean(x)) - 1.0)` cast to `float32`, layout `(9, 600)` (or MLX NLC `(1, 600, 9)`).

| Layer | Type | Weight Tensor | Shape (`O, I, K`) | Bytes (`<f4`) | Stride / Pad / Dilation |
|---|---|---|---:|---:|---|
| 1 | `conv1d` + `gelu` (tanh approx) | `c1.weight` | `[12, 9, 5]` | 2,160 | `1 / 2 / 1` |
| 2 | `conv1d` + `gelu` (tanh approx) | `c2.weight` | `[10, 12, 3]` | 1,440 | `1 / 2 / 2` |
| 3 | `conv1d` + `gelu` (tanh approx) | `c3.weight` | `[10, 10, 3]` | 1,200 | `1 / 4 / 4` |
| 4 | `conv1d` + `gelu` (tanh approx) | `c4.weight` | `[8, 10, 3]` | 960 | `1 / 8 / 8` |
| 5 | `conv1d` + `relu` | `c5.weight` | `[8, 8, 3]` | 768 | `1 / 16 / 16` |
| 6 | `conv1d` + `relu` | `c6.weight` | `[8, 8, 3]` | 768 | `1 / 32 / 32` |
| 7 | `conv1d` | `c7.weight` | `[1, 8, 1]` | 32 | `1 / 0 / 1` |
| 8 | `freq_head` (`mode="waveform"`) | — | `(600,)` -> 1800-pt Hann FFT | — | BPM `[42..180]`, accept `[55..165]` |

- **Total parameters:** `540 + 360 + 300 + 240 + 192 + 192 + 8 = 1,832` float32 weights (`7,328` bytes = `7.16 KiB`).
- **MLX layout mapping:** `weights.bin` stores weights in `(C_out, C_in, K)` order (matching PyTorch and `webapp/public/model_runtime.mjs`); `mlx_conv1d.py` transposes each weight tensor to MLX's native `(C_out, K, C_in)` layout in strict `mx.float32` and evaluates `(1, 600, C_in)` via `mx.conv1d`.
- **GELU definition:** Exact tanh approximation matching `webapp/public/model_runtime.mjs` and `torch.nn.GELU(approximate="tanh")`:
  `0.5 * x * (1.0 + tanh(sqrt(2 / pi) * (x + 0.044715 * x^3)))` computed in `float32`.

## Locked Fail-Closed Guardrails (`mlx_conv1d.py`)

1. **Strict `float32` dtype lock:**
   - Rejects any non-`float32` dtype in manifest tensor metadata, numpy/MLX weight inputs, or explicit runtime dtype arguments (including `float16`, `bfloat16`, `float64`, or integer dtypes). Never silently downgrades to `float16`/`bfloat16`.
   - Verifies that every MLX weight tensor, input tensor, intermediate activation, and output waveform has `dtype == mx.float32`.
2. **Explicit RGB input bounds & shape check:**
   - Enforces exact shape `(600, 3, 3)` and numeric finiteness for every sample.
   - Enforces explicit `[0.0, 255.0]` inclusive bounds on all RGB values; rejects `< 0.0` or `> 255.0` fail-closed (`bpm=None`, `reason="out_of_bounds_input"` / `"non_finite_input"`).
3. **Fail-closed corruption rejection (inputs AND weights):**
   - Rejects any `NaN`, `+Inf`, or `-Inf` in inputs, weights, or activations.
   - Rejects any **all-zero** RGB input window (`max(|rgb|) == 0`) or **all-zero** weight tensor (`max(|w|) == 0`).
   - Rejects any **float32 subnormal (denormal)** corruption (`0 < |v| < FLT_MIN`, where `FLT_MIN = 2^-126 ≈ 1.1754943508222875e-38`) in inputs OR weights (clean `0.0` is permitted for individual normal zero entries unless the entire tensor/window is all-zero).
   - Rejects corrupt manifests, SHA-256 checksum mismatches, misaligned/out-of-bounds byte slices, and mismatched tensor shapes.
4. **AWB & spectral fail-closed gates:**
   - Runs exact `detect_awb_step` (`awb_coherent_v2_dual`) matching `webapp/public/model_runtime.mjs` before neural inference.
   - Runs exact `freq_head(mode="waveform")` (Hann-windowed 1,800-pt FFT, out-of-band check, rival ratio `>= 1.5x`, minimum peak share `>= 0.08`, `[55..165]` BPM acceptance band).
5. **Metal GPU with fail-closed CPU fallback & zero-dependency pure-Python fallback:**
   - Defaults to Apple Silicon Metal GPU (`mx.gpu`) in `mx.float32` when `mlx` and Metal are available; falls back cleanly to `mx.cpu` (`cpu_float32`) if Metal execution raises or yields non-finite output.
   - When `mlx` is unavailable at runtime, `mlx_conv1d.py` cleanly imports and exposes the identical zero-dependency pure-Python float32 runner (`backend="pure_python_float32"`, `mlx_available=False`) using only Python stdlib (`math`, `struct`, `json`, `hashlib`).

## Preregistered Quantitative Gates (G1–G5)

All thresholds below are locked prior to writing any implementation code:

| Gate | Metric / Scope | Locked Pass Criterion |
|---|---|---|
| **G1 — 3-Way Numerical Parity** | MLX float32 (Metal GPU & CPU) vs. pure-Python float32 reference vs. Node ESM `webapp/public/model_runtime.mjs` across **120 deterministic synthetic windows** (40 clean/stressed pulse 60–150 BPM, 25 noise [flat non-zero, white, narrowband AR2], 25 flicker/out-of-band/periodic illumination, 15 ramp/drift, 15 AWB-step transients) | Max absolute waveform diff `<= 1e-5` across all 3 runtimes **AND** `120/120` (100%) identical accept/reject decisions (`bpm` and `reason` match) |
| **G2 — Adversarial Fail-Closed Guardrails** | **>= 25 hostile vectors** (30 locked cases: NaN, +Inf, -Inf, RGB `< 0` and `> 255`, all-zero RGB, float32 subnormal RGB, wrong shapes/ranks/None, corrupted weights with NaN/+Inf/-Inf/all-zero/subnormal/bad shape/bad SHA-256, `float16`/`bfloat16` manifest & runtime cast attempts) | `100%` fail-closed (`bpm is None` / rejected on inference; explicit error on corrupt weight/dtype load), zero uncaught inference crashes, **AND** `0.0` drift on clean canary windows run immediately before and after every hostile case (zero poisoned state) |
| **G3 — 1,800-Window Soak Stability** | 1,800 sequential windows (30 min of 1 Hz streaming equivalent) cycling synthetic streams with periodic identical canary probes (#1 vs #1800) | Exact `0.000000` (`0.0`) numerical drift between window #1 and window #1800 on identical canary input; RSS growth `< 10.0 MB` over soak (post-warmup window #100 -> #1800); median, p95, and p99 latency `< 5.0 ms`/window on Apple Silicon |
| **G4 — Zero-Dependency Pure-Python Fallback** | Importing and executing `mlx_conv1d.py` with `mlx` absent (verified both via runtime mock blocking `mlx` and under system Python without `mlx`/`numpy`) | Clean import & execution with `mlx_available=False`, `backend="pure_python_float32"`, zero crashes, and waveform parity `<= 1e-5` vs. MLX float32 & Node |
| **G5 — Deterministic Unit Suite** | `experiments/mlx_conv1d_parity/test_mlx_conv1d.py` run single-threaded | `>= 12` deterministic unit tests passing cleanly (`0` failures, `0` errors) |

## Planned Files (Phase 2)

- `experiments/mlx_conv1d_parity/mlx_conv1d.py` — Float32-locked MLX `temporal_conv1d` module, strict guardrails, and zero-dependency pure-Python float32 fallback.
- `experiments/mlx_conv1d_parity/node_bridge.mjs` — Thin Node ESM harness invoking production `webapp/public/model_runtime.mjs` (`parseWeightBundle`, `ModelRuntime`, `runTemporalConv1DGraph`, `runConv1DFloat32`) for exact 3-way waveform + decision parity.
- `experiments/mlx_conv1d_parity/parity_bench.py` — Reproducible CLI benchmark executing G1 (120-window 3-way parity), G2 (30-case adversarial fail-closed suite), G3 (1,800-window soak & latency/RSS profiler), and G4 (pure-Python fallback check), emitting structured JSON + `RESULTS.md`.
- `experiments/mlx_conv1d_parity/test_mlx_conv1d.py` — Single-threaded deterministic unit test suite (`>= 12` tests) verifying G1–G5.
- `experiments/mlx_conv1d_parity/RESULTS.md` — Recorded measurements, hardware/runtime versions, exact parity diffs, latency percentiles, RSS deltas, and gate verdicts.
