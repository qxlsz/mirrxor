# Pure-JS Jaw-Kinematics Spectral Veto & Upper-Forehead Fallback Parity Report

> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-jaw-veto-js-parity`  
> **Base Commit:** `1b43878` (`origin/qxlsz/sprint-jaw-kinematics-veto`)  
> **Preregistration Lock Commit:** `1c4f854` (`experiments/jaw_veto/JS_PARITY_PLAN.md`)  
> **Runtime & Hygiene:** Python 3.9.6 (pure stdlib) + Node v26.13.0 (`--test-concurrency=1`), single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), strictly microphone-free, zero `node:*` imports or npm dependencies in `jaw_veto.mjs`, temp/cache routed under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/` and cleaned on exit.

---

## 1. Executive Gate Summary (P1–P4)

| Gate | Requirement | Measured Result | Verdict |
|---|---|---|---|
| **P1 — Decision Parity** | 275/275 (100.0%) exact `accepted`, `bpm`, `mode` / `webappMode` (`normal_3roi`, `forehead_fallback`, `abstain`), and `reasons` parity vs Python `1b43878`, plus `>= 30` adversarial edge cases | **275/275 (100.0%)** on `p0_p1_guarded`, **1,375/1,375 (100.0%)** across all 5 policies; **38/38 (100.0%)** edge-case vectors (**190/190** across all 5 policies); **0 mismatches** | **PASS** |
| **P2 — Numerical Parity** | Max abs diff `<= 1e-6` on all spectral veto scores, jaw-PSD ratios, and fallback BPM estimates | Max unrounded scalar diff **`1.82e-8`** (`55×` tighter than `1e-6`), `posTrace` max diff **`1.34e-13`**, rounded `diagnostics` max diff **`0.0`**, integer BPM max diff **`0`** | **PASS** |
| **P3 — Speed, Size & Hygiene** | `< 15 KB` browser-pure ESM (zero `node:*` / audio APIs), median latency `< 0.5 ms` per 20 s window in single-threaded Node, peak RSS `< 150 MB` | **`14,923` bytes** (`14.57 KiB`, `0` forbidden tokens); median **`0.405 ms`** (`p0_p1_guarded`) / **`0.465 ms`** (full 5-policy precompute); max peak RSS **`119.55 MB`** across all runs | **PASS** |
| **P4 — Immutability** | Zero edits to `1b43878` Python source/tests; 16/16 existing Python unit tests pass unchanged | **0 modified** `1b43878` files; **16/16** Python unit tests PASS (`1.650 s`, `34.98 MB` RSS) | **PASS** |

---

## 2. Deliverables Added Under `experiments/jaw_veto/`

- `experiments/jaw_veto/JS_PARITY_PLAN.md` — Preregistered API contract and P1–P4 lock (committed & pushed at `1c4f854` prior to writing JS code).
- `experiments/jaw_veto/jaw_veto.mjs` — Browser-pure, zero-dependency ESM port (`14,923` bytes, 154 lines) implementing O(N) prefix-sum Wang et al. (2017) POS overlap-add, unrolled Stockham mixed-radix `{2,3,5}` exact `N = 600` and `N = 900` DFTs with paired real-input packing, O(N) quickselect percentiles, P0 microphone-free jaw/pose spectral veto, P1 guarded upper-forehead + glabella fallback, `mapToWebappMode`, `normalizeJawDistance`, and `computeMouthAspectRatio`.
- `experiments/jaw_veto/jaw_veto.test.mjs` — Single-threaded `node:test` suite (7 test groups covering static browser-purity/size hygiene, O(N) POS vs naive O(N·L) reference, specular cancellation, exact 1 BPM DFT/half-window peaks, fail-closed zero-IOD/NaN landmark helpers, normal vs forehead-fallback transitions, Po et al. `0.94–2.17 Hz` chewing sweep, simultaneous brow furrow + speech, missing vs occluded cheek traces, and `< 0.5 ms` median latency).
- `experiments/jaw_veto/verify_jaw_veto_js_parity.py` — Pure-stdlib streaming cross-language verifier driving Python `1b43878` and Node `jaw_veto.mjs` over all 275 trials (all 5 policies = 1,375 checks) plus 38 adversarial edge-case vectors (190 checks).
- `experiments/jaw_veto/JS_PARITY_REPORT.md` — This report.

---

## 3. Detailed Verification Results

### 3.1 Cross-Language Decision & Numerical Parity (275 Trials + 38 Edge Cases)

- **Synthetic benchmark suite (11 scenarios × 25 seeds = 275 trials):**
  - `p0_p1_guarded`: **275 / 275 (100.0%)** exact `accepted`, `bpm`, `mode` (`full_4roi` / `upper_forehead_fallback` / `vetoed`), `webappMode` (`normal_3roi` / `forehead_fallback` / `abstain`), and ordered `reasons` parity.
  - All 5 policies (`legacy_3roi_pos`, `always_forehead_only`, `jaw_veto_only`, `unguarded_forehead_fallback`, `p0_p1_guarded`): **1,375 / 1,375 (100.0%)** exact parity.
  - Direct `evaluatePolicy(..., "p0_p1_guarded")` vs `precomputeWindow + evaluatePrecomputed`: **313 / 313 (100.0%)** exact consistency.
- **38 Adversarial edge-case vectors (100.0% parity across all 5 policies = 190/190):**
  - `edge_01`–`edge_11`: `NaN`, `+Infinity`, `-Infinity` injected into `d_jaw`, `mar`, `brow_height`, `yaw_deg`, `pitch_deg`, `forehead_skin_frac`, `cheek_skin_frac`, `glabella`, `left_malar`, `right_malar` → fail-closed `invalid_input` / `abstain`.
  - `edge_12`–`edge_14`: Zero interocular distance (`d_IOD = 0`), sub-epsilon (`d_IOD = 1e-12`), and zero mouth width via `normalizeJawDistance` / `computeMouthAspectRatio` → `NaN` → fail-closed `invalid_input` / `abstain`.
  - `edge_15`–`edge_18`: Truncated (`100` frames), empty (`0` frames), and overlong (`601` frames) ROI traces → fail-closed `invalid_input`; occluded zero-skin cheeks (`cheek_skin_frac = 0.0`, valid 600-frame flat RGB) → guarded `upper_forehead_fallback` (`forehead_fallback`).
  - `edge_19`–`edge_25`: Po et al. chewing band sweep (`0.94, 1.10, 1.55, 1.95, 2.17 Hz`) plus `0.85 Hz` (`51 BPM`) and `2.30 Hz` (`138 BPM`) boundaries → vetoed (`active_chewing`).
  - `edge_26`–`edge_29`: `2×` harmonic collision (`46 BPM` jaw → `92 BPM` optical), `0.5×` sub-harmonic collision (`160 BPM` jaw → `80 BPM` optical), and Python round-half-to-even boundaries (`85 BPM → 42.5 → 42`, `87 BPM → 43.5 → 44`) → vetoed (`jaw_motion_aliasing`).
  - `edge_30`–`edge_34`: Simultaneous brow furrow + chewing, brow furrow + casual speech, multi-guardrail stack (`forehead_occluded` + `brow_furrow_motion` + `head_turn`), calm-rest severe brow furrow, and calm-rest forehead occlusion (`0.65 < 0.70`).
  - `edge_35`–`edge_38`: Static pitch turn (`27° > 25°`), constant/flat RGB (`flat`), out-of-band `34 BPM` dominance (`outside_band`), and edge `50 BPM` (`edge`).
- **Numerical precision:**
  - Worst unrounded scalar difference across all 58 continuous metrics × 313 windows: **`1.819e-8`** (`A02_rhythmic_headbob_15hz_decoy__seed15.kin.pose_peak_prom`: Python `45176.85566858178` vs JS `45176.85566856359`, relative error `4.0e-13`).
  - `posTrace` max absolute diff across 11 scenario seeds: **`1.340e-13`**.
  - Rounded `diagnostics` max absolute diff across all 1,565 evaluations: **`0.0`** (bit-identical).
  - Accepted / fallback BPM max diff: **`0`** BPM.

### 3.2 Sequential Performance, Latency & Memory Measurements (`/usr/bin/time -l`)

| Sequential Step | Wall Time (`real`) | Peak RSS (`ru_maxrss`) | Peak Memory Footprint | Key Result |
|---|---:|---:|---:|---|
| 1. `python3 -B -m unittest -v experiments/jaw_veto/test_jaw_veto.py` | `1.88 s` (`1.650 s` suite) | `34.98 MB` (`36,683,776` B) | `29.42 MB` | **16 / 16 PASS** (`1b43878` unchanged) |
| 2. `python3 -B experiments/jaw_veto/verify_jaw_veto_js_parity.py` | `13.91 s` (`13.731 s` script) | `112.27 MB` (`117,719,040` B) | `39.02 MB` | **ALL GATES PASS** (`275/275`, `1375/1375`, `38/38`) |
| 3. `node --test --test-concurrency=1 experiments/jaw_veto/jaw_veto.test.mjs` | `0.31 s` (`228.18 ms` suite) | `119.55 MB` (`125,353,984` B) | `16.25 MB` | **7 / 7 PASS** |

#### Single-Threaded Node Evaluation Latency (275 Synthetic 20 s Windows)
- **`evaluatePolicy(rois, kin, "p0_p1_guarded")`:**
  - **Median:** `0.405 ms` (`< 0.50 ms` gate)
  - **Mean:** `0.414 ms`
  - **p95:** `0.575 ms`
  - **p99:** `0.642 ms`
  - **Max:** `0.938 ms`
- **Full 5-policy `precomputeWindow(rois, kin, { includeLegacy: true })`:**
  - **Median:** `0.465 ms` (`< 0.50 ms`)
  - **p95:** `0.655 ms`
  - **Max:** `1.056 ms`
- **Bundle Size (`experiments/jaw_veto/jaw_veto.mjs`):** **`14,923` bytes** (`14.57 KiB`, `< 15,000` bytes).

---

## 4. Reproduction Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/jaw-veto-js-parity
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$TMPDIR"

/usr/bin/time -l python3 -B -m unittest -v experiments/jaw_veto/test_jaw_veto.py
/usr/bin/time -l python3 -B experiments/jaw_veto/verify_jaw_veto_js_parity.py
/usr/bin/time -l node --test --test-concurrency=1 experiments/jaw_veto/jaw_veto.test.mjs

rm -rf "$TMPDIR"
```
