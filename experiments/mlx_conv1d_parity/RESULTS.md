# Offline MLX Float32 `temporal_conv1d` Parity & Soak Results

Recorded against preregistered Phase 1 lock [`README.md`](README.md) (commit `ff8dad7`) on branch `qxlsz/sprint-mlx-conv1d-parity`.

## Environment & Hardware

| Field | Value |
|---|---|
| Host OS | `macOS-27.3-arm64-arm-64bit` |
| Apple Silicon GPU | `Apple M5 Max` (`applegpu_g17s`, 48 GiB unified memory) |
| MLX Runtime | `mlx 0.33.0` (`mx.gpu` Metal available, locked `mx.float32`) |
| Python (MLX venv) | `3.12.16` (`/Volumes/bujji1/qxlszm6/mirror/pulse-mlx/.venv/bin/python`, `numpy 2.6.0`) |
| Python (Zero-dep fallback) | `/usr/bin/python3` `3.9.6` (stdlib only; no `mlx`, no `numpy`) |
| Node.js Runtime | `v26.13.0` calling production [`webapp/public/model_runtime.mjs`](../../webapp/public/model_runtime.mjs) |
| Model Architecture | `mirrxor-browser-weights-v1` / `temporal_conv1d` (`1,832` float32 params, `7,328` bytes / `7.16 KiB`) |
| Threading | Single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) |

## Key Engineering Finding — Silent Apple M5 Max Metal NAX/TF32 Truncation in Raw `mx.conv1d`

Testing the real multi-channel `temporal_conv1d` graph (`9 -> 12 -> 10 -> 10 -> 8 -> 8 -> 8 -> 1`) on **Apple M5 Max (`applegpu_g17s`) + MLX 0.33.0** exposed a critical hardware-specific precision hazard that did **not** appear in earlier single-output ranker benchmarks (`(139, 35) @ (35,)`, GEMV):

- Even with every tensor locked to `mx.float32`, raw `mx.conv1d(..., stream=mx.gpu)` (and `mx.matmul` for `N > 1`) on Apple M5 Max dispatches non-8-aligned layers (`c1: 9->12`, `c2: 12->10`, `c3: 10->10`, `c4: 10->8`) to Metal's implicit-GEMM Neural Accelerator (NAX) kernel, which silently truncates operands to ~10-bit TF32 (`~8e-4` relative error per layer).
- Across the 7-layer network, raw `mx.conv1d` on Metal GPU produced:
  - **`2.724e-4`** max absolute error vs. Node `model_runtime.mjs` on synthetic `temporal_conv1d` (**27×** above the `1e-5` gate).
  - **`2.411e-2`** max absolute error vs. Node `model_runtime.mjs` on the clean-room `2db8a77` `mirrxor-browser-v1` weights (**2,411×** above the `1e-5` gate).
- **Mitigation implemented in [`mlx_conv1d.py`](mlx_conv1d.py):** Executing each dilated 1D convolution via exact IEEE-754 float32 Metal elementwise multiply-reduce (`mx.sum(hp_tap * w_tap, axis=-1)` in `mx.float32`) completely bypasses NAX TF32 truncation on Apple M5 Max while running in **`0.64 ms` median** (`3.25 ms` p99) on Metal GPU:
  - Synthetic `temporal_conv1d` max error dropped **3,702×** (`2.724e-4` -> **`7.357e-8`**).
  - Clean-room `mirrxor-browser-v1` max error dropped **2,298×** (`2.411e-2` -> **`1.049e-5`** overall; **`1.729e-6`** on pulse windows).

## Preregistered Gate Verdicts (G1–G5)

| Gate | Criterion | Measured Result | Verdict |
|---|---|---|---|
| **G1 — 3-Way Numerical Parity** | `>= 100` windows, max abs diff `<= 1e-5`, `100%` identical accept/reject decisions | `120/120` decisions matched (`42` accepted / `78` rejected); max abs diff = **`7.357e-8`** (`MLX GPU` vs `Python`: `2.887e-8`, `MLX GPU` vs `Node`: `7.357e-8`, `Python` vs `Node`: `6.240e-8`, `MLX GPU` vs `MLX CPU`: `4.284e-8`) | **PASS** |
| **G2 — Adversarial Guardrails** | `>= 25` hostile input/weight/dtype cases, `100%` fail-closed, `0` crashes, `0.0` canary drift | **`30/30` (100%)** fail-closed (`20` hostile inputs + `9` corrupt bundles + runtime `float16`/`bfloat16` cast lock); `0` uncaught crashes; **`0.0`** canary drift after all 30 cases | **PASS** |
| **G3 — 1,800-Window Soak** | `0.0` drift (#1 vs #1800), RSS growth `< 10 MB`, median/p95/p99 `< 5 ms`/window | Drift #1 vs #1800 = **`0.000000`** (all periodic canaries `0.0`); post-warmup RSS growth = **`+0.219 MiB`** (`155.312 -> 155.531 MiB`); full `estimate()` latency **`1.287 ms` med / `2.157 ms` p95 / `3.024 ms` p99**; MLX GPU forward **`0.640 ms` med / `1.540 ms` p95 / `3.246 ms` p99** | **PASS** |
| **G4 — Zero-Dep Pure-Python Fallback** | Clean fallback when `mlx` absent (`mlx_available=False`), diff `<= 1e-5` | Verified both with `mlx`+`numpy` import-blocked (`mlx_available=False`, `backend=pure_python_float32`, diff = **`7.451e-9`**) and on stock macOS `/usr/bin/python3` 3.9.6 (`mlx_available=False`, diff = **`7.451e-9`**) | **PASS** |
| **G5 — Unit Suite** | `>= 12` deterministic single-threaded unit tests passing | **`16/16` tests PASS** in `1.814 s` (MLX venv); **`14/14` non-MLX tests PASS** (`2` MLX-only skipped) on stock `/usr/bin/python3` 3.9.6 | **PASS** |

## Detailed Measurements

### G1 — 3-Way Parity Breakdown (Primary Synthetic Bundle)

- Bundle SHA-256: `68d9415381304ef67fc0cc55a7955fc1203e6992207f4a488a41894786e1bfa2` (`1,832` params, `7,328` bytes).
- Node `model_runtime.mjs` total wall time across 120 windows: `615.349 ms` (~`5.13 ms`/window).

| Category | Windows | Accepted | Rejected | Decision Matches | Max Abs Diff (3-Way) |
|---|---:|---:|---:|---:|---:|
| `pulse` (60–148 BPM, varied melanin/SNR) | 40 | 37 | 3 | 40/40 | `1.211e-8` |
| `noise` (flat non-zero, white, AR2) | 25 | 0 | 25 | 25/25 | `1.304e-8` |
| `flicker` (OOB low/high, common-mode white) | 25 | 5 | 20 | 25/25 | `1.583e-8` |
| `ramp` (linear/quadratic illumination drift) | 15 | 0 | 15 | 15/15 | `7.357e-8` |
| `awb_step` (AWB/exposure transients) | 15 | 0 | 15 | 15/15 | `0.000e+0` |
| **Total** | **120** | **42** | **78** | **120/120 (100%)** | **`7.357e-8`** |

### Optional Secondary Check — Clean-Room `2db8a77` `mirrxor-browser-v1` Weights

Executed against local clean-room artifact (`weights_sha256 = 1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c`, Apache-2.0, `1,832` params) over the same 120-window synthetic corpus:

- **Decision parity:** `120/120 (100%)` identical (`33` accepted, `87` rejected; `0` mismatches).
- **Pairwise max absolute diffs (exact-FP32 Metal GPU):**
  - `MLX GPU` vs. `Pure-Python`: **`6.676e-6`** (`<= 1e-5`)
  - `MLX GPU` vs. `MLX CPU`: **`6.944e-6`** (`<= 1e-5`)
  - `Pure-Python` vs. `Node model_runtime.mjs`: **`7.093e-6`** (`<= 1e-5`)
  - `MLX GPU` vs. `Node model_runtime.mjs`: **`1.049e-5`** overall — by category: `pulse` `1.729e-6`, `noise` `4.843e-7`, `flicker` `2.272e-7`, `awb_step` `0.0`, `ramp` `1.049e-5`. The `1.049e-5` tail (~5.5 float32 ULPs) occurs exclusively on extreme ±25% illumination ramps where `mirrxor-browser-v1`'s `15x`-amplified `c1.weight` produces internal activations of `|h| = 30.1` (where 1 binary32 ULP = `1.907e-6`), and all 15 ramp windows are identically rejected (`bpm=None`).
  - Diagnostic comparison: raw `mx.conv1d` on Metal GPU drifted to **`2.411e-2`** (`2,298x` larger) on the exact same windows.

### G3 — 1,800-Window Soak Telemetry (`mlx_metal_float32`)

| Metric | Window #1 | Window #100 | Window #600 | Window #1200 | Window #1800 |
|---|---:|---:|---:|---:|---:|
| Process RSS (MiB) | `155.219` | `155.312` | `155.422` | `155.516` | `155.531` |
| Canary BPM (`pulse_00`) | `60` | `60` | `60` | `60` | `60` |
| Canary Max Abs Drift vs #1 | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` |

| Latency Path | Median (ms) | p95 (ms) | p99 (ms) | Mean (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|
| Full `estimate()` (bounds + AWB + MLX GPU conv1d + 1800-pt FFT) | `1.2865` | `2.1572` | `3.0239` | `1.2959` | `4.0706` |
| MLX Metal GPU `forward_waveform()` (7 dilated conv1d + 4 GELU + 2 ReLU) | `0.6399` | `1.5396` | `3.2455` | `0.7983` | `5.1509` |

## Reproduce Offline

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/mlx-conv1d-parity
mkdir -p "$TMPDIR"

# 1. Single-threaded unit tests (MLX venv + stock Python fallback)
/Volumes/bujji1/qxlszm6/mirror/pulse-mlx/.venv/bin/python -m unittest -v experiments.mlx_conv1d_parity.test_mlx_conv1d
/usr/bin/python3 -m unittest -v experiments.mlx_conv1d_parity.test_mlx_conv1d

# 2. Full G1-G4 parity, adversarial, soak, and fallback benchmark
/Volumes/bujji1/qxlszm6/mirror/pulse-mlx/.venv/bin/python experiments/mlx_conv1d_parity/parity_bench.py --soak-windows 1800

rm -rf "$TMPDIR"
```
