# D7 Multi-Axis Noise Guard — Pure-JS Browser Parity Preregistration Lock

> **Status:** PREREGISTERED (locked, committed, and pushed prior to writing any JavaScript or parity verification code).  
> **Base commit:** `3c4e57e` (`origin/qxlsz/sprint-d7-noise-guard`, `D7_multi_axis_guard` validated at 30/30 `D6_AUDIT_GATE=1`, 12/12 `test_guard.py`, 200 unseen prospective seeds, 11/11 leave-one-condition-out ablations).  
> **Branch:** `qxlsz/sprint-d7-js-parity`.  
> **Scope:** New files strictly under `experiments/shared_noise_guard/` (`JS_PARITY_PLAN.md`, `d7_guard.mjs`, `d7_guard.test.mjs`, `verify_d7_js_parity.py`, `JS_PARITY_REPORT.md`). Zero modifications to any Python source or test file from `3c4e57e`.

---

## 1. Mission & Browser Integration Contract

Port the validated `D7_multi_axis_guard` signal-processing pipeline and decision engine from pure Python (`experiments/shared_noise_guard/dsp.py` + `discriminators.py` at `3c4e57e`) to a **browser-pure, zero-dependency ESM JavaScript module** (`experiments/shared_noise_guard/d7_guard.mjs`) suitable for direct future inclusion in `webapp/public/` alongside `mirrxor-browser-v1` / `browser-v2`, proving exact cross-language numerical and decision parity against Python `3c4e57e`.

### Hard Module Constraints
- **Path:** `experiments/shared_noise_guard/d7_guard.mjs`
- **Module format:** Standard ES Module (`.mjs`), zero `node:*` imports, zero external packages, zero DOM/Canvas/Node globals required (pure ECMAScript + TypedArrays `Float64Array` / `Int32Array`).
- **Footprint:** Unminified source `< 24 KB` (`< 24,576` bytes).
- **Arithmetic:** Deterministic IEEE-754 `Float64` (`Float64Array` / JS `number`) matching Python `float`, with exact round-half-to-even (`roundHalfToEven`) matching Python `round()`, non-negative modulo for `d7_angle_deg`, and deterministic Mixed-Radix-4/2 FFT (`512` & `1024`).

---

## 2. Locked Browser-Pure ESM API (`d7_guard.mjs`)

### Exported Constants
- `D7_VERSION = "d7-js-parity-3c4e57e"`
- `D7_CONSTANTS`: `{ FS: 30.0, N_FRAMES: 600, N_ROIS: 3, N_CHANNELS: 3, MIN_FS: 15.0, MAX_FS: 120.0, MIN_BPM: 55.0, MAX_BPM: 165.0 }`
- `D7_THRESHOLDS`: frozen object holding all locked D7 decision thresholds from `3c4e57e` (`snr: 12.0`, `lsnr: 6.0`, `subAgree: 4`, `subSnr2nd: 3.5`, `plv8: 0.78`, `ecoh8: 0.68`, `aNb: 0.48`, `maxQCrest: 2.98`, `h34: 0.14`, `h34SnrMin: 35.0`, `rhoChromMin: 0.04`, `illumFlickerRhoMax: 0.13`, `illumFlickerSnrMin: 55.0`, `angleBadLo: 142.0`, `angleBadHi: 178.0`, `rivalSnrMin: 25.0`, `rivalMainSnrMin: 150.0`, `lumaDomRatio: 1.05`, `lumaDomSnrMin: 1500.0`, `lumaDomANormMin: 0.0070`, `antiLumaRhoMin: 0.62`, `antiLumaZpMin: 0.0040`, `zpNormMax: 0.0056`, `aNormMax: 0.0120`, `bgZpNormMax: 0.0150`, `bgANormMax: 0.0250`, `bgSnrMin: 14.0`, `bgCohPostMin: 0.72`, `bgCohRawMin: 0.70`, `bgEtaMax: 0.35`, `cPairMin: 0.82`, `minPairSnrMin: 4.5`, `minChromCosMin: 0.58`, `minRgbCosMin: 0.45`, `minRgbIllumSnrMin: 12.0`).

### Exported Functions
1. `extractD7Evidence(rgb, options = {}) -> D7Evidence`
   - **`rgb`**: 3 ROIs × 3 channels × `expectedN` frames (`Array` or `Float64Array`/`Float32Array` per channel), where `expectedN = roundHalfToEven(20.0 * fs)`.
   - **`options`**:
     * `fs = 30.0`: sampling rate in Hz, finite in `[15.0, 120.0]`.
     * `bgRgb = null`: optional non-skin background patch as `(3, expectedN)` single patch or `(K, 3, expectedN)` multi-patch array (`K >= 1`).
     * `allowDechirp = true`: enable rate-following Theil-Sen chirp demodulation.
   - **Strict Validation (`RangeError` on invalid input, matching Python `ValueError`):**
     * Non-finite or out-of-range `fs`, wrong ROI count (`!== 3`), wrong channel count (`!== 3`), wrong frame count (`!== expectedN`), empty `bgRgb`, or any non-finite / non-numeric sample (`NaN`, `Infinity`, `-Infinity`, `boolean`, `null`, `undefined`) in `rgb` or `bgRgb`.
   - **Exact Pipeline Parity with `3c4e57e`:**
     * Anti-aliased resampling to canonical `600 @ 30.0 Hz` when `|fs - 30.0| > 1e-6` (exact boxcar decimation for integer multiples like `60.0 Hz -> 30.0 Hz`; reflect moving-mean + linear interpolation otherwise).
     * Pooled `pos_trace(..., win=48, hop=4)` `amp = std_pop(pos_pooled)` for bit-exact `flat` early-exit parity even when `bgRgb` nulls a bare lamp.
     * 45-sample reflect-padded moving-mean relative AC reflectance per ROI and mean.
     * Spectral-gated joint R/G/B narrowband background extraction (`SNR >= 10`, side-bin expansion `>= 12`, secondary channel `>= 14`), Gram-Schmidt orthogonalization, and signed projection (`beta ∈ [-6, 6]`) when `bgRgb != null`.
     * 2D orthonormal chrominance `(E1, E2, U_ILLUM)`, 5× 10 s sub-window 512-pt parabolic peaks, Theil-Sen median slope `r_est ∈ [-1.2, +1.2]` with `>= 3` line inliers within `8.0 BPM`, dechirped 1024-pt 2D spectrum adoption (`pkr > 1.02 * pk0`), fundamental-vs-subharmonic disambiguation (`f*/2 >= 55`, `snr_half >= 12`, `p_half >= 0.35 * p_full_pk`), matched chrominance direction `(u1, u2)` & angle `d7_angle_deg ∈ [0, 180)`.
     * All 32 `D7Evidence` fields matching Python `Evidence` 1:1:
       `bpm`, `amp`, `d7_bpm`, `d7_slope_bpm_s`, `d7_chrom_amp`, `d7_snr`, `d7_lsnr`, `d7_sub_agree`, `d7_sub_snr_2nd`, `d7_plv8`, `d7_ecoh8`, `d7_a_nb`, `d7_h34`, `d7_max_q_crest`, `d7_rho_chrom`, `d7_illum_snr`, `d7_a_norm`, `d7_zp_norm`, `d7_angle_deg`, `d7_c_pair`, `d7_min_pair_snr`, `d7_third_roi_snr`, `d7_third_amp_ratio`, `d7_third_cos`, `d7_min_chrom_cos`, `d7_min_rgb_cos`, `d7_bg_present`, `d7_bg_snr`, `d7_bg_coh_raw`, `d7_bg_coh_post`, `d7_bg_eta`, `d7_rival_snr`.

2. `evaluateD7(ev, options = {}) -> D7Decision`
   - **`options`**: `{ disable = [] }` (same ablation flags as Python `evaluate_d7`).
   - Fail-closed finiteness check across all numeric fields of `ev` (including any extra numeric fields if injected, returning `reason: "nonfinite"`).
   - Returns frozen object:
     ```js
     {
       accepted: boolean,       // exact parity with Python Decision.accepted
       bpm: number | null,      // exact parity with Python Decision.bpm
       score: number,           // exact parity with Python Decision.score
       reason: string,          // exact primary cascade reason matching Python Decision.reason
       failReasons: string[],   // all failing gate reasons in canonical cascade order ([] when accepted)
       axes: {                  // per-axis pass/fail booleans (true = passed, false = failed)
         integrity: boolean,
         bg: boolean,
         spec: boolean,
         temp: boolean,
         bvp: boolean,
         roi: boolean,
       },
     }
     ```
   - `failReasons[0]` is guaranteed equal to `reason` whenever `accepted === false`.

3. `runD7Guard(rgb, options = {}) -> D7GuardResult`
   - Convenience entry point combining `extractD7Evidence` and `evaluateD7`, returning `{ ...decision, evidence }`.

---

## 3. Locked Parity, Performance & Immutability Gates

All four gates below are locked prior to implementation and MUST pass 100% in Phase 2:

### Gate P1 — Decision & Per-Axis Fail-Reason Parity (`100.0%`)
- **Dataset:** `>= 200` deterministic cross-language test vectors exported from Python `3c4e57e` (`verify_d7_js_parity.py`) covering **every** locked threat, stress, background-patch, frame-rate, and edge-case class:
  1. **All 12 locked spoofs (`S1..S12`) + `S0` + `S13`** (face-only), including green-tilted (`S1`), magenta-tilted (`S2`), random screen (`S3`), nod shading (`S4`), nod redder skin (`S5`), breathing harmonics (`S6`), codec staircase (`S7`), keyframe pumping (`S8`), delayed smoothed noise (`S9`), AR(2) narrowband noise (`S10`), live face + green lamp (`S11`), live face + random screen (`S12`).
  2. **All 9 `HARD` negatives + `F4` knob shifts** (`neg_smix30/50/60`, `neg_illum_shared_band`, `neg_ar2_narrow_noise`, `neg_block_shuffle_pulse`, `neg_phase_jump_bvp`, `neg_periodic_illum`, `neg_roi_phase_scrambled`, `F4` jump×1.2, `F4` 96° step).
  3. **Stressed real pulses:** `pos_clean`, `pos_moderate_snr`, `pos_low_snr`, `P1 (57°)`, `P2a` (UBFC-Phys), `P2b` (CMU India), `P2c` (CMU Sierra Leone), `P3` (brightness any phase), `P4/P5` (pulse/3, pulse/5), `P6` (uneven times), `P7` (2 s movement), `P8 (0.5 BPM/s)`, `P9 (1.0 BPM/s)` ramps, `P10` (1-ROI occlusion), `P11` (breathing swing).
  4. **Background-patch (`bg_rgb`) vectors (single-patch `(3, N)` AND multi-patch `(K, 3, N)`):** `BG_S0` pulse-colored bare lamp, `BG_S1` green, `BG_S2` magenta, `BG_S3` screen, `BG_WEAK_S1/S2/S3`, `BG_S11` live-face + green lamp recovery, `BG_S12` live-face + screen recovery, `BG_S0_live_face` recovery, and `BG_pos_clean`/`BG_pos_low_snr` non-degradation.
  5. **Frame-rate & harmonic vectors:** `140 BPM @ 60 fps` (`fs=60.0`, 1200 frames), `70 BPM` 2nd-harmonic-heavy (`0.75×` at 140 BPM), non-integer resampling (`fs=25.0`, 500 frames; `fs=45.0`, 900 frames), and unstated 60 fps refusal (`1200` frames at default `fs=30.0`).
  6. **Adversarial & degenerate inputs:** flat/constant signals, hard-clipped `[0, 255]` saturation traces, out-of-band frequencies, `NaN`/`+Inf`/`-Inf` in `rgb` and `bg_rgb` (must throw in both languages), wrong shapes (2 ROIs, 300 frames, 900 frames, empty `bg_rgb`, out-of-range `fs`), and `NaN`/`Inf` injected directly into `D7Evidence` (must fail closed with `reason === "nonfinite"`).
- **Requirement:** `100.0%` identical `accepted`, `reason`, `failReasons`, per-axis `axes` flags, and error/throw behavior across all vectors.

### Gate P2 — Numerical Parity (`<= 1e-6`)
- Across all valid cross-language test vectors (`>= 200`), the maximum absolute difference `|js_val - py_val|` MUST be `<= 1e-6` across **all 31 scalar numeric fields** (`bpm`, `amp`, `d7_bpm`, `d7_slope_bpm_s`, `d7_chrom_amp`, `d7_snr`, `d7_lsnr`, `d7_sub_agree`, `d7_sub_snr_2nd`, `d7_plv8`, `d7_ecoh8`, `d7_a_nb`, `d7_h34`, `d7_max_q_crest`, `d7_rho_chrom`, `d7_illum_snr`, `d7_a_norm`, `d7_zp_norm`, `d7_angle_deg`, `d7_c_pair`, `d7_min_pair_snr`, `d7_third_roi_snr`, `d7_third_amp_ratio`, `d7_third_cos`, `d7_min_chrom_cos`, `d7_min_rgb_cos`, `d7_bg_snr`, `d7_bg_coh_raw`, `d7_bg_coh_post`, `d7_bg_eta`, `d7_rival_snr`) AND `decision.score` (plus exact `d7_bg_present` boolean match).
- Circular angle comparison handles `0° / 180°` wraparound explicitly if needed, while raw `d7_angle_deg` is also reported.

### Gate P3 — Speed, Footprint & Zero-Dependency Purity
- **Median single-window latency (`runD7Guard`):** `< 2.0 ms` in single-threaded Node (`OMP_NUM_THREADS=1 ...`, measured over `>= 200` real parity vectors after warm-up; report median, p95, p99, and mean).
- **Peak RSS:** `< 150 MB` (`< 150 MiB`) measured via `/usr/bin/time -l` for both Node test/parity runs and Python parity export.
- **Bundle size:** `d7_guard.mjs` `< 24 KB` (`< 24,576` bytes).
- **Import purity:** Zero `node:*` imports, zero `require()`, zero `process`/`Buffer`/`fs` references in `d7_guard.mjs` (verified programmatically in `d7_guard.test.mjs`).

### Gate P4 — Python `3c4e57e` Immutability & Audit Gate
- `git diff 3c4e57e -- experiments/shared_noise_guard/dsp.py experiments/shared_noise_guard/discriminators.py experiments/shared_noise_guard/test_d6_audit.py` MUST be completely empty (in fact, zero modified files from `3c4e57e`).
- `D6_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d6_audit.py -v` MUST pass **30/30** unchanged (0 failures, 3 audit-skipped as coded).

---

## 4. Execution & Environment Discipline

- All runs execute sequentially (one single-threaded process at a time) with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` and `node --test --test-concurrency=1`.
- Temporary parity payloads live exclusively under `$TMPDIR = /Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d7-js-parity` and are deleted completely upon exit.
- Every commit verifies author and committer are both `qxlsz <qxlsz@users.noreply.github.com>`.
