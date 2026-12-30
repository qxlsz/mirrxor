# Preregistration Lock: Pure-JS Multi-ROI v2.1 Parity Module (`multi_roi_v2.mjs`)

> **Status:** PREREGISTRATION LOCK — Committed and pushed **before** writing any JS or parity-harness code.
> **Date:** 2026-12-29 · **Branch:** `qxlsz/sprint-multi-roi-v2-js` · **Base Commit:** `5f53f5c` (`origin/qxlsz/sprint-multi-roi-v2`)
> **Strict Scope & Immutability Contract:**
> - Only new JS and parity-verification files are added under `experiments/multi_roi_weight/`:
>   1. `experiments/multi_roi_weight/JS_PARITY_PLAN.md` (this preregistration lock)
>   2. `experiments/multi_roi_weight/multi_roi_v2.mjs` (core browser-pure ESM module)
>   3. `experiments/multi_roi_weight/multi_roi_v2.test.mjs` (`node:test` unit + adversarial suite)
>   4. `experiments/multi_roi_weight/export_v2_parity_batch.py` (deterministic `$TMPDIR` JSONL vector exporter invoking Python `estimators_v2.py`)
>   5. `experiments/multi_roi_weight/verify_v2_js_parity.mjs` (file-based `$TMPDIR` JSONL parity & latency benchmark)
>   6. `experiments/multi_roi_weight/JS_PARITY_REPORT.md` (final parity, latency, bundle size, and RSS report)
> - **Zero modifications** to any Python or markdown file from `5f53f5c` or any audit/v1 file from `be95f65`, and zero edits to `webapp/`, `mac_app/`, `macpulse/`, or `pulse/`.
> - **Zero interactive stdio pipes** between Python and Node: cross-language parity exchanges strict RFC 8259 JSONL files exclusively under `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/multi-roi-v2-js` (cleaned up completely before exit).
> - **Single-threaded & external caches only:** `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`, `XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache`, `NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm`.

---

## 1. Objective

Port the validated label-free anatomical multi-ROI quality weighting engine `estimate_soft_quality_7tile_v2` (`v2.1`, commit `5f53f5c`) from pure-stdlib Python (`experiments/multi_roi_weight/estimators_v2.py` + `dsp.py` + `estimators.py`) into a **browser-pure, zero-dependency ES module** (`experiments/multi_roi_weight/multi_roi_v2.mjs`) ready for future `webapp/public/` integration, and prove exact decision and numerical parity against Python `estimators_v2.py`.

---

## 2. Locked Browser-Pure ESM API (`experiments/multi_roi_weight/multi_roi_v2.mjs`)

### 2.1 Purity & Bundle Constraints
- Standard ES2022 module (`.mjs`) with **zero `import` statements** (`node:*` forbidden, zero npm dependencies, zero DOM/Web-Worker-only globals).
- Relies strictly on standard JavaScript built-ins (`Math`, `Number.isFinite`, `Float64Array`, `Int32Array`, `Array`, `Object.freeze`).
- File size strictly **`< 26 KB`** (target `< 25,000` bytes uncompressed source).

### 2.2 Public Exports

```js
export const TILE_NAMES = Object.freeze([
  "fh_left",
  "fh_center",
  "fh_right",
  "lc_upper",
  "lc_lower",
  "rc_upper",
  "rc_lower",
]);

export const V2_CONSTANTS = Object.freeze({
  FS: 30.0,
  N_FRAMES: 600,
  POS_WIN: 48,
  N_FFT_FULL: 1024,
  N_FFT_HALF: 512,
  BPM_MIN: 42.0,
  BPM_MAX: 180.0,
  BPM_EDGE_LO: 45.0,
  BPM_EDGE_HI: 175.0,
  SNR_DB_GATE: -2.5,
  HALF_AGREE_GATE: 0.12,
  MAX_TILE_WEIGHT: 0.35,
  LOO_SNR_DB_GATE: -4.5,
  LOO_TILE_MASS_MIN: 0.14,
  LOO_MIN_SUPPORT_TILES: 2,
  RMS_MAX: 0.010,
  VOTE_FRAC: 0.30,
  VOTE_YES_NOISE_MULT: 1.30,
  VOTE_MAX_NOISE_FRAC: 0.55,
  SPILLOVER_RATIO: 2.5,
  SPILLOVER_SIG_FRAC: 0.30,
  SPILLOVER_SNR_DB: 0.0,
  HALF_AMP_RATIO_MIN: 0.25,
  RIVAL_RATIO_MIN: 1.80,
  LOCAL_ANNULUS_RATIO_MIN: 12.5,
  STEADY_AUTOCORR_LONG_MIN: 0.32,
  STEADY_HALF_BPM_TOL: 6.0,
  STEADY_HALF_RIVAL_MIN: 1.25,
  STEADY_HALF_RIVAL_GEOM_MIN: 1.50,
  RAMP_HALF_DIFF_MAX: 24.0,
  RAMP_MEAN_TOL: 5.5,
  RAMP_MID_TOL: 6.0,
  RAMP_HALF_RIVAL_MIN: 2.20,
  RAMP_HALF_SNR_DB_MIN: 1.50,
  BVP_CHR_PURITY_MIN: 0.65,
  BVP_ANTI_POL_THRESH: -0.25,
  BVP_ANTI_LUM_NOISE_MULT: 3.0,
  BVP_ANTI_LUM_CHR_RATIO: 1.5,
  TILE_ANTI_POL_THRESH: -0.30,
  TILE_ANTI_LUM_AMP_MIN: 0.003,
  TILE_ANTI_LUM_CHR_RATIO: 2.0,
  TILE_ANTI_SNR_DB_MIN: -1.0,
  TILE_ANTI_WEIGHT_FACTOR: 0.05,
  BG_POS_SNR_DB_MIN: -1.0,
  BG_POS_MASS_MIN: 0.22,
  BG_POS_AMP_FRAC: 0.35,
  BG_LUM_SNR_DB_MIN: 2.0,
  BG_LUM_MASS_MIN: 0.28,
  BG_LUM_AMP_FRAC: 0.35,
  JAW_RMS_MIN: 0.004,
  JAW_SNR_DB_MIN: -1.0,
  JAW_MASS_MIN: 0.22,
});

export function estimateSoftQuality7TileV2(tilesRgb, options = {})
export function posRgb(r, g, b, win = 48)
export function bandpassCardiac(x, fs = 30.0)
export function standardize(x)
export function snrAtBpm(pwr, targetBpm, fs = 30.0, nFft = 1024)
export function bpmBucket(bpm)
export default estimateSoftQuality7TileV2
```

### 2.3 Input Normalization & Optional Hooks
- `tilesRgb`: Array of `K` tiles (`K >= 4` required). Each tile accepts either:
  - Tuple form `[r, g, b]` (matching Python `TileRGB`), or
  - Object form `{ r, g, b }` (ergonomic for `webapp/public/` callers),
  where `r`, `g`, `b` are numeric `Array` or TypedArray (`Float64Array` / `Float32Array`) sequences.
- `options` (all optional):
  - `fs` (`number`, default `30.0`): sampling frequency in Hz; must be finite in `[15.0, 120.0]`.
  - `bgRgb` (`TileRGB | { r, g, b } | null`, default `null`): optional non-skin background patch for Step 10 `bg_light_veto`.
  - `jawTrace` (`Array<number> | Float64Array | null`, default `null`): optional jaw-aperture trace for Step 3 cheek weight attenuation (when `K === 7` and active) and Step 10 `jaw_kinematics_veto`.
  - `tileClipFracs` (`Array<number> | Float64Array | null`, default `null`): optional per-tile pixel-level saturation fractions in `[0, 1]` for Step 3 `q_sat`.
  - `ablation` (`Record<string, boolean> | null`, default `null`): optional feature flags mirroring Python `_ablation` (`unscaled_voting`, `size_ceiling`, `spillover_veto`, `fair_3rd_xroi`, `spectral_persistence`, `bvp_chrom_polarity`).

### 2.4 Return Contract (1-to-1 with Python `EstimateResultV2`)

Every call returns a frozen plain object (never throws on malformed numeric or geometric inputs):

| JS Field | Python `EstimateResultV2` Field | Type |
|---|---|---|
| `bpm` | `bpm` | `number \| null` |
| `candidateBpm` | `candidate_bpm` | `number` |
| `snrDb` | `snr_db` | `number` |
| `halfAgree` | `half_agree` | `number` |
| `reason` | `reason` | `string \| null` |
| `weights` | `weights` | `number[]` |
| `looSnrDb` | `loo_snr_db` | `number \| null` |
| `supportTiles` | `support_tiles` | `number \| null` |
| `votesFor` | `votes_for` | `number` |
| `votesAgainst` | `votes_against` | `number` |
| `votesAbstain` | `votes_abstain` | `number` |
| `peakRivalRatio` | `peak_rival_ratio` | `number` |
| `localAnnulusRatio` | `local_annulus_ratio` | `number` |
| `autocorrLong` | `autocorr_long` | `number` |
| `bvpChrPurity` | `bvp_chr_purity` | `number` |
| `bvpLumPolarity` | `bvp_lum_polarity` | `number` |
| `halfAmpRatio` | `half_amp_ratio` | `number` |
| `bgVetoTriggered` | `bg_veto_triggered` | `boolean` |
| `jawVetoTriggered` | `jaw_veto_triggered` | `boolean` |

All 15 reason codes are preserved identically:
`invalid_fs`, `insufficient_tiles`, `bad_window_length`, `invalid_input`, `excessive_amplitude`, `edge_bpm`, `low_snr`, `unstable_half`, `zero_unscaled_signal`, `unscaled_vote_veto`, `spillover_veto`, `loo_decoy_veto`, `single_tile_only`, `half_amp_imbalance`, `weak_peak_rival`, `spectral_persistence_veto`, `non_bvp_chrominance`, `anti_bvp_polarity`, `bg_light_veto`, `jaw_kinematics_veto`.

### 2.5 Exact Mathematical Equivalence Details
To guarantee IEEE-754 float64 parity well below `1e-6`:
- **POS (`posRgb`):** Exact O(N) sliding-window prefix-sum formulation from `dsp.py`, including both the fast `all_ge_one` path and the clamped-mean `c0_l` path.
- **Bandpass (`bandpassCardiac`):** Exact zero-phase forward-backward Butterworth biquad cascade (`HPF 0.65 Hz` -> `LPF 3.20 Hz`) with reflection padding `pad = min(24, n - 1)`.
- **FFT & Spectra:** Exact power-of-two radix-2 FFT (`N_FFT_FULL = 1024`, `N_FFT_HALF = 512`, `256`-pt dual-half complex FFT with `_HALF_BOXCAR_INV2` compensation when `n === 600 && |fs - 30| < 1e-9`, and `512`-pt dual-channel Parseval chrominance coherence).
- **Rounding & Tie-Breaking:** Python-compatible round-half-to-even (`roundHalfEven`) for `pos_win` and `chrom_and_s12_fs` bin bounds; strict `>` left-to-right tie-breaking on `best_k` and `drop_k`; exact trig recurrence for `_hann_dft_basis`.

---

## 3. Cross-Language File-Based Parity Batch (`$TMPDIR` JSONL)

`export_v2_parity_batch.py` writes deterministic vectors to `$TMPDIR/v2_parity_batch.jsonl` (strict RFC 8259 JSON with `allow_nan=False`; non-finite floats in adversarial vectors encoded as `"__NaN__"`, `"__Inf__"`, `"__-Inf__"` and decoded back to `NaN`/`Infinity`/`-Infinity` in `verify_v2_js_parity.mjs`).

### 3.1 Deterministic Vector Composition (`>= 300` total vectors)
1. **All 56 Claude Audit Attack Scenarios (`224` vectors):** 4 deterministic seeds per scenario from `audit.ATTACKS` (seeds `85000..85003`), covering every family:
   - 1/2/3-tile stray light (`one_*`, `pair_*`, `trio_*`), soft-edge dose (`edge_0_5`, `edge_1`, `edge_2`, `edge_5`, `edge_5_dark`, `edge_10`)
   - Dark-skin vs light-skin matched stress pairs (FST I–II vs V–VI: `one`, `pair`, `glasses`, `jaw_mild`, `yaw`)
   - Smoothed/shared/AR(2)/pink noise (`smix30`, `smix50`, `smix60`, `smooth_3of7`, `smooth_5of7`, `ar2_shared`, `pink_shared`)
   - Camera degradations (`dark_fresh`, `dark_shadow_fresh`, `dark_mjpeg`, `dark_awb`, `dark_mjpeg_awb`, `dark_noise_all`)
   - Pulse dynamics (`wide_hr`, `ramps`, `hrv`, `breathing`, `moving_dark`), clean/occlusion (`three_clean`, `two_clean`, `two_clean_shared`, `yaw_*`), assumptions (`s02_shared`, `s06_shared`, `lag_dark`, `ticks_dark`, `fading_dark`), photo/screen (`photo_drift`, `photo_tint`, `screen_walk`, `screen_all`)
2. **Half-Window Lit (`half_lit`, `4` vectors):** seeds `85000..85003`.
3. **Original 9 Benchmark Scenarios (`S01..S09`, `18` vectors):** 2 deterministic seeds each (`0`, `85000`).
4. **Optional Hook Scenarios (`28` vectors):** 4 deterministic seeds (`85000..85003`) each for:
   - `screen_all` + `bg_rgb` hook
   - `S01` + static noisy `bg_rgb` hook
   - `S05` (dark skin) + static noisy `bg_rgb` hook
   - `jaw_mild_dark` + `jaw_trace` hook
   - `chew_temples` + `jaw_trace` hook
   - `S01` + resting `jaw_trace` hook
   - `S05` + resting `jaw_trace` hook
   - Subtotal scenario vectors: **`274`** (exceeds locked `>= 250` minimum and covers all 52+ audit rows plus hooks).
5. **Adversarial & Boundary Edge Cases (`>= 30` vectors, exceeds locked `>= 25` minimum):**
   - Single-tile `NaN`, single-tile `+Inf`, single-tile `-Inf`, single-tile all-zeros (black), 2 invalid tiles + 5 valid tiles, 5 invalid tiles + 2 valid tiles, 6 invalid tiles + 1 valid tile (`invalid_input`), all-`NaN` (`invalid_input`)
   - Zero-variance constant non-black tiles (single tile, 5 tiles, all 7 tiles -> `rms < 1e-6` refusal)
   - Clipped `0` and `255` tiles (all-255 saturated tile, alternating 0/255 square flicker, `tile_clip_fracs` = `[0.0, 0.4, 0.8, ...]` hook)
   - Mismatched lengths (one tile truncated to 590 frames, one tile with mismatched G channel length, empty channel, tile with 2 channels instead of 3)
   - Window-length & tile-count boundaries (`300`, `450`, `539`, `540`, `599`, `601`, `660`, `661` frames; `0`, `3`, `4`, `6`, `8` tiles)
   - Sampling-rate boundaries (`fs = 25.0` with 500 frames, `fs = 15.0` with 300 frames, `fs = 14.9`, `fs = 120.1`, `fs = NaN`, `fs = Infinity`)
   - Excessive amplitude across 6/7 tiles (`excessive_amplitude`), rare `14 x 10%` step jumps, invalid `bg_rgb` (contains `NaN` / wrong length), invalid `jaw_trace` (contains `NaN` / wrong length), and `ablation` flag toggles.

---

## 4. Locked Parity & Performance Gates (`P1`–`P4`)

| Gate ID | Scope | Locked Pass Criterion |
|---|---|---|
| **P1 — Decision Parity** | All `>= 250` scenario vectors + `>= 25` adversarial vectors (`>= 300` total) | **100.0%** identical accept/reject decisions (`(bpm !== null) === (py.bpm !== null)`), **100.0%** identical BPM buckets (`bpmBucket(bpm) === bpmBucket(py.bpm)` where `bpmBucket(x) = x === null ? null : Math.round(x)`), and **100.0%** identical veto `reason` codes, `supportTiles`, `votesFor`, `votesAgainst`, `votesAbstain`, `bgVetoTriggered`, `jawVetoTriggered`. |
| **P2 — Numerical Parity** | Every continuous output across all vectors | Max absolute diff **`<= 1e-6`** on `bpm` (when accepted), `candidateBpm`, `snrDb`, `halfAgree`, all `weights[k]`, `looSnrDb` (when non-null), `peakRivalRatio`, `localAnnulusRatio`, `autocorrLong`, `bvpChrPurity`, `bvpLumPolarity`, and `halfAmpRatio`. |
| **P3 — Speed, Purity & Footprint** | `experiments/multi_roi_weight/multi_roi_v2.mjs` in single-threaded Node | Source size **`< 26 KB`** (`< 26,000` bytes); **0** `node:*` or external imports; median latency **`< 4.0 ms`** per 20 s 7-tile window in single-threaded Node; peak RSS **`< 150 MB`** (measured via `/usr/bin/time -l`). |
| **P4 — Immutability & Existing Python Suites** | `5f53f5c` & `be95f65` files | `git diff 5f53f5c` touches **zero** pre-existing files; `test_multi_roi_weight.py` (**9/9 PASS**) and `test_multi_roi_v2.py` (**12/12 PASS**) remain 100% untouched and passing. |

---

## 5. Verdict Policy

- **GO** iff **P1, P2, P3, and P4** all pass unconditionally on the locked test batch with zero skipped checks and zero edits to any `5f53f5c` or `be95f65` file.
- Any discrepancy is diagnosed and documented transparently in `JS_PARITY_REPORT.md`.
