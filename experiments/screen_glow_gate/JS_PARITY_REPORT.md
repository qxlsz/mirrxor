# Pure-JS CG1–CG6 Capture-Gate Cross-Language Parity Report

> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-screen-glow-js-parity`
> **Base Commit:** `2746812` (`origin/qxlsz/sprint-screen-glow-gate`) · **Phase 1 Lock Commit:** `1cd7352` (`JS_PARITY_PLAN.md`)
> **Runtime:** Node `v26.13.0` & Python `3.9.6` (macOS, strictly single-threaded: `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`, external caches only)

---

## 1. Executive Verdict — `4 / 4` Preregistered Gates PASSED

| Gate | Locked Criterion (`JS_PARITY_PLAN.md`) | Measured Result | Verdict |
|---|---|---|:---:|
| **P1 — Exact Decision Parity** | `400/400` (100.0%) locked trials + `>= 50` fresh adversarial edge cases identical `accepted`, `reasons`, CG1–CG6 flags, `adaptiveMode`, `droppedForehead`, `uxAdvisories` | **`400/400`** calibrated + **`400/400`** verbatim (`800/800` locked policy evals) + **`60/60`** adversarial (`42/42` finite + `18/18` fail-closed), **`0` mismatches** | **PASS** |
| **P2 — Numerical Parity** | Max abs diff `<= 1e-6` on every scalar CG1–CG6 feature across all 400 locked + finite adversarial cases | **`4.676 × 10⁻⁸`** overall max diff (`21.4×` tighter than gate; medians/lumas `0.0` bit-exact; FFT RMS features `<= 5.10 × 10⁻¹⁷`) | **PASS** |
| **P3 — Bundle, Speed & Memory** | `< 16 KB` zero-dependency pure ESM JS, median latency `< 0.5 ms` per 20 s window, peak RSS `< 150 MB` | **`15,993 bytes` (`15.62 KiB`)**, zero imports/deps, **`p50 = 0.2956 ms`** (`p95 = 0.3480 ms`, `p99 = 0.4451 ms`), peak RSS **`78.17 MiB`** | **PASS** |
| **P4 — Python Immutability** | Existing `11/11` Python tests from `2746812` pass unchanged; zero modifications to existing files | **`11/11` PASSED** (`22.50 s`, `33.53 MiB` RSS); `git diff 2746812` confirms zero edits to any file from `2746812` | **PASS** |

---

## 2. Deliverable Summary

All files reside strictly under `experiments/screen_glow_gate/` (zero changes to `webapp/`, `mac_app/`, `bench/`, or any pre-existing Python file):

| File | Purpose | Size / Status |
|---|---|---|
| `experiments/screen_glow_gate/JS_PARITY_PLAN.md` | Phase 1 preregistered API & P1–P4 lock (`1cd7352`) | Locked before JS implementation |
| `experiments/screen_glow_gate/cg_gate.mjs` | Zero-dependency browser- & Node-compatible pure ESM CG1–CG6 + AWB step guard | **`15,993 bytes`** (`15.62 KiB`) |
| `experiments/screen_glow_gate/cg_gate.test.mjs` | Native `node --test --test-concurrency=1` unit, boundary, adversarial & latency suite | **`12 / 12` PASSED** (`0.25 s`) |
| `experiments/screen_glow_gate/verify_js_python_parity.py` | Deterministic sequential Python-vs-Node parity harness (`400` locked + `60` adversarial) | **`460 / 460` PASSED** (`13.29 s`) |
| `experiments/screen_glow_gate/JS_PARITY_REPORT.md` | This post-execution verification report | Final Phase 2 audit |

---

## 3. P1 Exact Decision Parity Breakdown (`400` Locked + `60` Adversarial)

### 3.1 Locked Benchmark Corpus (`20` Scenarios × `20` Seeds = `400` Trials)
- **Calibrated policy (`policy: 'calibrated'`):** **`400 / 400`** (`100.0%`) exact match on `accepted`, `reasons`, per-gate `awbStep`/`cg1`–`cg6` flags, `adaptiveMode`, `droppedForehead`, and `uxAdvisories`.
- **Verbatim policy (`policy: 'verbatim'`):** **`400 / 400`** (`100.0%`) exact match on all fields.

### 3.2 Fresh Adversarial Edge-Case Suite (`60` Cases — `>= 50` Required)

| Category | Cases | Matched | Scope Verified |
|---|---:|---:|---|
| `clipped_0_255` | 8 | **8 / 8** | All-`0`, all-`255`, single-channel `R=255`/`G=255`/`B=0` clipping, rail-to-rail `0/255` toggle, negative values clamped to `1.0`, flat constant signal |
| `fst6_dark_xdr` | 10 | **10 / 10** | Well-lit FST V–VI static XDR pass vs. joint `sigma_HF(G)` block, hard `Y`/`mu_min` floor block, CG6 `Y_face = 29` vs. `27` floor, CG3 CCM noise `0.0062`, warm FST VI low-B rescue, bright daylight |
| `chromatic_swing` | 10 | **10 / 10** | `0.5%` swings at `115/55/125/130 BPM` (including FST VI & low BG coupling), `0.35%` weak swing, `1.0%` blindspot edge, `2.5%` skin ceiling, sub-sat cheek glare `f_clip=0.14`, slow `0.18 Hz` drift negative control, same-frequency peak match |
| `eyeglasses_glare` | 6 | **6 / 6** | Forehead-only drop boundary (`0.36` vs. `0.34`), 2-ROI abstain boundary (`0.21` vs. `0.19`), mixed forehead `0.36` + cheek `0.21` abstain, all-3 `0.45` abstain |
| `spectral_split_awb` | 8 | **8 / 8** | CG3 Tier 1 warm `c_RG` & high `rho_B`, Tier 2 extreme red & blue, CG5 split static `0.28` & dynamic `0.007`, discrete AWB step mid-window (`t=300`) & edge (`t=4`) |
| `nan_inf_failclosed` | 10 | **10 / 10** | `NaN`, `+Infinity`, `-Infinity` injected into ROI R/G/B, BG R/G/B, `fClip` series/scalar, and `fps` (`NaN`, `-30`, `0`) — all fail closed cleanly without throwing |
| `zero_short_failclosed` | 8 | **8 / 8** | Zero-length (`N=0`), short (`N=1, 5, 47`), `null` window, missing ROI/BG, and mismatched channel lengths — all fail closed cleanly without throwing |
| **Total Adversarial** | **60** | **60 / 60** | **100.0% exact parity (`42/42` finite numerical + decision, `18/18` fail-closed)** |

---

## 4. P2 Scalar Numerical Parity (`442` Finite 600-Frame Windows, Limit `<= 1e-6`)

| Feature Group | Scalar Observables | Max Abs Diff (`|Python - JS|`) | Margin vs `1e-6` |
|---|---|---:|---:|
| ROI / BG Medians & Luma | `muR[0..2]`, `muG[0..2]`, `muB[0..2]`, `yRoi[0..2]`, `muMin[0..2]`, `yFace`, `yBg`, `fClip[0..2]` | **`0.0`** | Bit-exact |
| Static Log-Chromaticity | `cRg`, `cBg`, `deltaCLrStatic` | **`8.88 × 10⁻¹⁶`** | `1.1 × 10⁹×` |
| HF Temporal Noise & RMS | `sigmaHfG[0..2]`, `sigmaHfB[0..2]`, `eBgCardiac`, `eSkinCardiac`, `deltaCLrDyn` | **`5.10 × 10⁻¹⁷`** | `2.0 × 10¹⁰×` |
| Spectral Concentration & Ratios | `kappaBg` (`1.13 × 10⁻¹³`), `rhoB` (`2.74 × 10⁻¹²`), `fPeakBgBpm` (`1.99 × 10⁻¹²`), `rSkinBg` (`9.63 × 10⁻¹¹`) | **`9.63 × 10⁻¹¹`** | `1.0 × 10⁴×` |
| POS / Tier-1 HR (BPM) | `fPeakSkinBpm`, `activePosBpm` (`3.52 × 10⁻⁹`), `activeTier1Bpm`, `bpm` (`2.88 × 10⁻⁹`) | **`3.52 × 10⁻⁹`** | `284×` |
| POS / Tier-1 SNR (dB) | `activePosSnr` (`4.68 × 10⁻⁸`), `activeTier1Snr`, `snrDb` (`4.56 × 10⁻⁸`) | **`4.68 × 10⁻⁸`** | **`21.4×`** |
| **Overall Worst Feature** | **`activePosSnr` across all 442 finite windows** | **`4.676 × 10⁻⁸`** | **PASS (`<= 1e-6`)** |

---

## 5. P3 & P4 Bundle Size, Latency Percentiles, Wall Time & Peak RSS

### 5.1 Bundle Footprint (`cg_gate.mjs`)
- **File size:** **`15,993 bytes`** (`15.62 KiB`, strictly `< 16,000 B` and `< 16,384 B`).
- **Dependencies:** Zero `import` / `require` statements; pure standard ESM JS compatible with both browsers (`webapp/public/`) and Node.js.
- **Key performance engineering:** Monomorphic radix-2 2048-point FFT (unrolled stages 1–2, separated real/imag twiddle tables, zero-allocation module scratch buffers), exact 64-bin branchless histogram-accelerated median (`med`), and `O(T)` sliding-window overlap-add POS (`posTrace`).

### 5.2 Per-Window Evaluation Latency (Single-Threaded Node `v26.13.0`, 400 Evaluations Across 20 Rotating 600-Frame Synthetic Trials)

| Metric | Latency (ms / 20 s window) | Gate Criterion |
|---|---:|---|
| `min` | `0.2831 ms` | — |
| **`p50` (median)** | **`0.2956 ms`** | **`< 0.50 ms` (PASS)** |
| `mean` | `0.3060 ms` | — |
| `p95` | `0.3480 ms` | — |
| `p99` | `0.4451 ms` | — |
| `max` | `0.6015 ms` | — |

### 5.3 End-to-End Suite Wall Time & Peak RSS (`/usr/bin/time -l`)

| Suite | Result | Wall Time | Max RSS (`/usr/bin/time -l`) | Peak Memory Footprint |
|---|---|---:|---:|---:|
| `node --test --test-concurrency=1 experiments/screen_glow_gate/cg_gate.test.mjs` | **12 / 12 PASS** | `0.25 s` | **`71.89 MiB`** (`75,382,784 B`) | `16.91 MiB` |
| `python3 -m experiments.screen_glow_gate.verify_js_python_parity` | **460 / 460 PASS** | `13.29 s` | **`78.17 MiB`** (`81,969,152 B`) | `65.97 MiB` |
| `python3 -m unittest discover -s experiments/screen_glow_gate -p 'test_*.py' -v` | **11 / 11 PASS** | `22.50 s` | **`33.53 MiB`** (`35,160,064 B`) | `27.66 MiB` |

All three runs stayed well below the `< 150 MB` peak RSS cap and executed strictly single-threaded, one process at a time.

---

## 6. Reproducing

```sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/screen-glow-js
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
mkdir -p "$TMPDIR"

/usr/bin/time -l node --test --test-concurrency=1 experiments/screen_glow_gate/cg_gate.test.mjs
/usr/bin/time -l python3 -m experiments.screen_glow_gate.verify_js_python_parity
/usr/bin/time -l python3 -m unittest discover -s experiments/screen_glow_gate -p 'test_*.py' -v

rm -rf "$TMPDIR"
```
