# Preregistration Lock: Pure-JS Jaw-Kinematics Spectral Veto & Upper-Forehead Fallback Parity Module

> **Status:** PREREGISTRATION LOCK (committed and pushed **prior** to writing any JS implementation or parity harness code)  
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-jaw-veto-js-parity` (base `origin/qxlsz/sprint-jaw-kinematics-veto` `1b43878`)  
> **Reference Implementation:** `experiments/jaw_veto/veto.py` at `1b43878` (Python 3 stdlib, 275 trials, 16/16 unit tests, 0.0% aliasing FAR, 0.28 BPM MAE)  
> **Scope & Privacy Contract:** Add new files **only** under `experiments/jaw_veto/`; **zero edits** to existing `1b43878` Python source, tests, or docs; strictly **microphone-free** (zero audio APIs, zero `node:*` imports in `jaw_veto.mjs`, zero external npm dependencies); single-threaded execution (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`); external temp/cache routing under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/`.

---

## 1. Objective

Port the microphone-free `p0_p1_guarded` jaw-kinematics spectral veto (P0) and guarded upper-forehead + glabella fallback (P1) algorithm from `experiments/jaw_veto/veto.py` (`1b43878`) into a standalone, browser-pure, zero-dependency ESM module (`experiments/jaw_veto/jaw_veto.mjs`) ready for future `webapp/public/` integration alongside `face_tracker.mjs` / `klt_tracker.mjs`, and verify bit-level decision parity and `<= 1e-6` numerical parity against Python `1b43878` across all 275 preregistered synthetic trials plus `>= 30` adversarial edge-case vectors.

---

## 2. Locked Browser-Pure ESM API (`experiments/jaw_veto/jaw_veto.mjs`)

### 2.1 Strict Module Constraints
- **Path:** `experiments/jaw_veto/jaw_veto.mjs`
- **Format:** Standard browser-pure ES Module (`.mjs`), zero `node:*` imports, zero CommonJS `require`, zero external dependencies, zero network calls, zero audio / `MediaDevices` / `AudioContext` / `getUserMedia` APIs.
- **Size cap:** Strictly `< 15 KB` (`< 15,000` UTF-8 bytes uncompressed).
- **Exact DSP equivalence:** Implements the identical O(N) prefix-sum Wang et al. (2017) POS overlap-add (`POS_WIN = 48`), 5-frame reflect-padded box smoothing, `5 * MAD + 1e-8` winsorization, linear detrending, exact 1 BPM Hann-windowed spectra on `N_DFT = 600` (10 Hz, 3× box-decimated) and `N_DFT = 900` (15 Hz, 2× box-decimated) with exact box-average inverse gain correction, exact round-half-to-even `0.5×` harmonic index rounding, and identical P0/P1 thresholds. To achieve `< 0.5 ms` median latency per 20 s window in single-threaded JS without any approximation, exact mixed-radix (`2, 3, 5`) Cooley-Tukey FFTs of lengths `600` and `900` (with paired real-input packing) are used to compute the exact same mathematical DFT bins.

### 2.2 Locked Exported Constants
```js
export const FPS = 30.0;
export const WINDOW_FRAMES = 600;
export const HALF_FRAMES = 300;
export const N_DFT = 1800;
export const POS_WIN = 48;
export const BPM_MIN = 42;
export const BPM_MAX = 180;
export const BPM_SEARCH_LO = 30;
export const BPM_SEARCH_HI = 210;
export const KIN_BPM_LO = 38;
export const KIN_BPM_HI = 184;
export const CHEW_BPM_LO = 51;
export const CHEW_BPM_HI = 138;
export const ROI_NAMES = Object.freeze(["glabella", "medial_forehead", "left_malar", "right_malar"]);
export const UPPER_ROIS = Object.freeze(["glabella", "medial_forehead"]);
export const CHEEK_ROIS = Object.freeze(["left_malar", "right_malar"]);
export const POLICIES = Object.freeze([
  "legacy_3roi_pos",
  "always_forehead_only",
  "jaw_veto_only",
  "unguarded_forehead_fallback",
  "p0_p1_guarded",
]);
```

### 2.3 Locked Exported Functions & Data Contracts

1. **`posTrace(rgb, win = POS_WIN)`**
   - `rgb`: length-`N` sequence of `[r, g, b]` numeric triples.
   - Returns `Float64Array` of length `N` matching `veto.pos_trace(rgb, win)`.

2. **`dft1Bpm600(seq, kLo = BPM_SEARCH_LO, kHi = BPM_SEARCH_HI, detrend = false)`**
   - `seq`: length-600 numeric sequence.
   - Returns `{ real, imag, power, totalE }` (typed arrays indexed by integer BPM bin `k` for `kLo <= k <= kHi`) matching `veto.dft_1bpm_600`.

3. **`power1Bpm300(seq)`**
   - `seq`: length-300 numeric sequence.
   - Returns `Float64Array` indexed by integer BPM bin `k` (`BPM_MIN <= k <= BPM_MAX`) matching `veto.power_1bpm_300`.

4. **`precomputeWindow(rois, kin, options = {})`**
   - `rois`: `{ glabella, medial_forehead, left_malar, right_malar }` where each ROI is a length-600 sequence of finite `[r, g, b]` triples.
   - `kin`: `{ d_jaw, mar, lip_strain, brow_height, yaw_deg, pitch_deg, forehead_skin_frac, cheek_skin_frac }` where each field is a length-600 finite numeric sequence.
   - `options.includeLegacy` (default `true`): computes `legacy_3roi` alongside `full_4roi`, `upper_2roi`, and `kin`; when `false`, skips `legacy_3roi` for lean single-policy browser evaluation.
   - Fails closed (`{ valid: false, legacy_3roi: null, full_4roi: null, upper_2roi: null, kin: null }`) on null/missing objects, missing ROI/kinematic fields, wrong sequence lengths (`!== 600`), or any non-finite (`NaN`, `Infinity`, `-Infinity`, non-number) sample.

5. **`evaluatePrecomputed(pre, policy = "p0_p1_guarded")`**
   - Evaluates a `PrecomputedWindow` under any of the 5 locked policies (`POLICIES`). Throws `RangeError` for unknown policy names.
   - Returns a `VetoResult` object:
     ```js
     {
       policy: string,
       accepted: boolean,
       bpm: number | null,        // integer BPM in [42, 180] when accepted, else null
       mode: string,              // exact 1b43878 mode: "legacy_3roi" | "full_4roi" | "upper_forehead_fallback" | "vetoed"
       webappMode: string,        // canonical webapp mode: "normal_3roi" | "forehead_fallback" | "abstain"
       reasons: string[],         // ordered veto/rejection reasons (exact 1b43878 strings)
       diagnostics: {             // rounded scalars matching veto._diag_dict
         peak_phase, common, mass, margin, support,
         jaw_rms, jaw_cardiac_rms, jaw_chew_conc,
         pose_cardiac_rms, pose_peak_conc,
         brow_rms, yaw_p90_abs, forehead_skin_p10,
       }
     }
     ```

6. **`evaluatePolicy(rois, kin, policy = "p0_p1_guarded")`**
   - Single-window browser entry point: calls `precomputeWindow(rois, kin, { includeLegacy: policy === "legacy_3roi_pos" })` and returns `evaluatePrecomputed(pre, policy)`.

7. **Browser Integration Helpers (fail-closed landmark normalization & mode mapping):**
   - **`mapToWebappMode(mode)`**: Bijective mapping from `1b43878` modes to future `webapp/public/` UI/controller modes:
     - `"full_4roi"` / `"legacy_3roi"` → `"normal_3roi"`
     - `"upper_forehead_fallback"` → `"forehead_fallback"`
     - `"vetoed"` (or unknown) → `"abstain"`
   - **`normalizeJawDistance(chin, nasion, leftEye, rightEye)`**: Computes `||p_chin - p_nasion|| / ||p_leftEye - p_rightEye||` from 2D `{ x, y }` landmark points. Returns `NaN` if any coordinate is non-finite or interocular distance `d_IOD <= 1e-9` (causing `precomputeWindow` to fail closed with `reasons: ["invalid_input"]`, `mode: "vetoed"`, `webappMode: "abstain"`).
   - **`computeMouthAspectRatio(upperLip, lowerLip, leftMouth, rightMouth)`**: Computes `||p_upperLip - p_lowerLip|| / ||p_leftMouth - p_rightMouth||`. Returns `NaN` if any coordinate is non-finite or mouth width `<= 1e-9`.

---

## 3. Locked Parity & Performance Acceptance Gates

| Gate | Requirement | Locked Threshold |
|---|---|---|
| **P1 — Decision Parity** | Exact parity of `accepted`, `bpm`, `mode` (and mapped `webappMode`: `normal_3roi` / `forehead_fallback` / `abstain`), and `reasons` vs Python `1b43878` across all **275 synthetic trials** (11 scenarios × 25 seeds) on `p0_p1_guarded` AND across all 5 policies (`1,375 / 1,375` evaluations), **PLUS `>= 30` adversarial edge-case vectors** (36 planned vectors covering NaN/Inf landmarks & RGB, zero interocular distance `d_IOD = 0`, missing/short/occluded cheek traces, Po et al. `0.94–2.17 Hz` chewing sweep + harmonic collisions, simultaneous brow furrow + jaw motion, head turns, forehead occlusion, flat/out-of-band/edge signals, and round-half-to-even harmonic boundaries). | **275 / 275 (100.0%)** on `p0_p1_guarded`, **1,375 / 1,375 (100.0%)** across all 5 policies, and **100.0%** on all `>= 30` edge-case vectors |
| **P2 — Numerical Parity** | Max absolute difference against Python `1b43878` across all unrounded spectral veto scores (`peak_phase`, `common`, `mass`, `margin`, `support`, `peak_score`, `amp`), all kinematic & jaw-PSD ratios (`jaw_rms`, `jaw_cardiac_rms`, `jaw_chew_conc`, `jaw_chew_prom`, `jaw_peak_conc`, `jaw_peak_prom`, `mar_rms`, `mar_cardiac_rms`, `mar_chew_conc`, `mar_chew_prom`, `lip_strain_rms`, `lip_strain_mean_abs`, `brow_rms`, `brow_cardiac_rms`, `brow_p95_dev`, `yaw_p90_abs`, `pitch_p90_abs`, `ang_vel_p90`, `pose_cardiac_rms`, `pose_peak_conc`, `pose_peak_prom`, `forehead_skin_p10`, `cheek_skin_p10`, `cheek_vs_forehead_ratio`), `posTrace` outputs, and fallback/accepted BPM estimates. | Max abs diff **`<= 1e-6`** on all continuous scalars; **`0`** diff on integer BPMs |
| **P3 — Speed, Size & Hygiene** | Browser-pure ESM bundle size, zero `node:*` imports, zero audio APIs, zero npm deps; single-threaded Node per-window evaluation latency (median & p95 across 275 windows after warmup); peak RSS measured via `/usr/bin/time -l`. | Size **`< 15 KB`** (`< 15,000` bytes); median latency **`< 0.5 ms`** per 20 s window; peak RSS **`< 150 MB`** |
| **P4 — Immutability** | Existing `1b43878` Python files (`veto.py`, `scenarios.py`, `benchmark.py`, `test_jaw_veto.py`, `__init__.py`, `README.md`, `results.json`) remain untouched and all existing Python unit tests pass unchanged. | **0 modified** `1b43878` files; **16 / 16** Python unit tests PASS |

---

## 4. Planned Phase 2 Deliverables (Created Only After This Lock Is Pushed)

1. `experiments/jaw_veto/jaw_veto.mjs` — Browser-pure, zero-dependency ESM port (`< 15 KB`).
2. `experiments/jaw_veto/jaw_veto.test.mjs` — Single-threaded `node:test` unit + edge-case + static hygiene + latency suite (`node --test --test-concurrency=1`).
3. `experiments/jaw_veto/verify_jaw_veto_js_parity.py` — Pure-stdlib cross-language parity & performance verifier driving Python `1b43878` and Node `jaw_veto.mjs` over all 275 synthetic trials (all 5 policies) + 36 adversarial edge-case vectors.
4. `experiments/jaw_veto/JS_PARITY_REPORT.md` — Executed parity, latency, bundle size, and `/usr/bin/time -l` peak RSS verification report.
