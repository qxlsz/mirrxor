# D8 Multi-Axis Noise Guard — Pure-JS Browser Parity Preregistration Lock

> **Status:** PREREGISTERED (locked, committed, and pushed prior to writing any JavaScript or parity verification code).  
> **Base commit:** `b140bf8` (`origin/qxlsz/sprint-d8-noise-guard`, `D8_multi_axis_guard` prospectively validated at 30/30 `D6_AUDIT_GATE=1`, 31/31 `D7_AUDIT_GATE=1`, 63/63 unseen 200-seed prospective gates on `61000..61199`, and 18/18 leave-one-condition-out ablations).  
> **Branch:** `qxlsz/sprint-d8-js-parity`.  
> **Scope:** New files strictly under `experiments/shared_noise_guard/` (`D8_JS_PARITY_PLAN.md`, `d8_guard.mjs`, `d8_guard.test.mjs`, `export_d8_parity_batch.py`, `verify_d8_js_parity.mjs`, `D8_JS_PARITY_REPORT.md`). Zero modifications to any Python source or test file from `b140bf8` (`dsp.py`, `discriminators.py`, `test_d6_audit.py`, `test_d7_audit.py`, `test_d8_prospective.py`).

---

## 1. Mission & Closure of the `d7_guard.mjs` (`0692294`) Blind-Wall-Patch Hole

Claude Opus 5.6's independent audit (`d3160d7`) explicitly warned that `d7_guard.mjs` (`0692294`) shared `D7`'s blind-wall-patch defect (`!bgP` gating of core plausibility limits) and should not be wired into `browser-v2` until fixed. Python `D8_multi_axis_guard` (`b140bf8`) closed that hole together with six additional audited failure modes (`R0`–`R7`).

This sprint ports `D8_multi_axis_guard` (`b140bf8`) to a **browser-pure, zero-dependency ESM JavaScript module** (`experiments/shared_noise_guard/d8_guard.mjs`) maintaining clean ESM API continuity with `d7_guard.mjs` (`0692294`), and proves 100.0% decision/fail-reason/axis parity and `<= 1e-6` scalar numerical parity against Python `b140bf8` via **file-based `$TMPDIR` JSONL exchange** (no interactive stdio pipes).

### Hard Module & Exchange Constraints
- **Module path:** `experiments/shared_noise_guard/d8_guard.mjs`
- **Format & purity:** Standard ES Module (`.mjs`), zero `node:*` imports, zero npm dependencies, zero `require()`, zero DOM/Canvas/Node globals (`process`, `Buffer`, `fs`, etc.). Pure ECMAScript + TypedArrays (`Float64Array`, `Int32Array`, `Uint8Array`).
- **Footprint:** Unminified source `< 28 KB` (`< 28,672` bytes).
- **Arithmetic:** Deterministic IEEE-754 `Float64` (`Float64Array` / JS `number`) matching Python `float`, with exact round-half-to-even (`roundHalfToEven`) matching Python `round()`, non-negative `[0, 180)` modulo for `d7_angle_deg`, and deterministic Radix-2/pair-packed FFT (`512` & `1024`).
- **Cross-language verification exchange:** Strictly file-based JSONL under `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d8-js-parity` (`export_d8_parity_batch.py` writes streaming JSONL -> `verify_d8_js_parity.mjs` streams JSONL, runs `d8_guard.mjs`, checks parity & latency, writes summary JSON). Never interactive stdio pipes.

---

## 2. Locked Browser-Pure ESM API (`d8_guard.mjs`)

### Exported Constants
- `D8_VERSION = "d8-js-parity-b140bf8"`
- `D8_CONSTANTS`: frozen object:
  ```js
  { FS: 30, N_FRAMES: 600, N_ROIS: 3, N_CHANNELS: 3, MIN_FS: 15, MAX_FS: 120, MIN_BPM: 55, MAX_BPM: 165 }
  ```
- `D8_THRESHOLDS`: frozen object holding all locked D8 decision thresholds from `b140bf8`:
  - Inherited core thresholds: `snr: 12`, `lsnr: 6`, `subAgree: 4`, `subSnr2nd: 3.5`, `plv8: 0.78`, `ecoh8: 0.68`, `aNb: 0.48`, `maxQCrest: 2.98`, `h34: 0.14`, `h34SnrMin: 35`, `rhoChromMin: 0.04`, `illumFlickerRhoMax: 0.13`, `illumFlickerSnrMin: 55`, `angleBadLo: 142`, `angleBadHi: 178`, `rivalSnrMin: 25`, `rivalMainSnrMin: 150`, `lumaDomRatio: 1.05`, `lumaDomSnrMin: 1500`, `lumaDomANormMin: 0.007`, `antiLumaRhoMin: 0.62`, `antiLumaZpMin: 0.004`, `zpNormMax: 0.0056`, `aNormMax: 0.012`, `bgZpNormMax: 0.015`, `bgANormMax: 0.025`, `bgSnrMin: 14`, `bgCohPostMin: 0.72`, `bgCohRawMin: 0.7`, `bgEtaMax: 0.35`, `cPairMin: 0.82`, `minPairSnrMin: 4.5`, `minChromCosMin: 0.58`, `minRgbCosMin: 0.45`, `minRgbIllumSnrMin: 12`.
  - New D8 thresholds (`R2`–`R7`): `bgRetimeJointSnrMin: 42`, `bgPeakSnrHigh: 14`, `bgPeakSnrLow: 8`, `bgSameWallTolBpm: 8`, `bgOctaveWallTolBpm: 3`, `bgResidualEtaMax: 0.8`, `roundnessMax: 0.7`, `sub55RatioMax: 1.0`, `rivalTwinRatioMin: 0.25`, `dechirpSlopeMin: 0.35`, `dechirpEcoh8Min: 0.92`, `twoRoiThirdAmpMax: 0.35`, `twoRoiPlv8Min: 0.9`, `twoRoiEcoh8Min: 0.8`, `twoRoiANbMin: 0.75`.

### Exported Functions
1. `extractD8Evidence(rgb, options = {}) -> D8Evidence`
   - **`rgb`**: 3 ROIs × 3 channels × `expectedN` frames (`Array` or TypedArray excluding `DataView`), where `expectedN = roundHalfToEven(20.0 * fs)`.
   - **`options`**:
     * `fs = 30.0`: sampling rate in Hz, finite number in `[15.0, 120.0]`.
     * `bgRgb = null`: optional non-skin background patch as `(3, expectedN)` single patch or `(K, 3, expectedN)` multi-patch array (`K >= 1`).
     * `allowDechirp = true`: enable rate-following Theil-Sen chirp demodulation.
     * `allowBgRetime = true`: enable confidence-gated phase-derived wall lag alignment (`R3`).
   - **Strict Input Validation (`R0`, throws `RangeError` matching Python `ValueError`):**
     * Non-finite, non-number (`boolean`, `string`, `null`, `undefined`, `NaN`, `±Infinity`), or out-of-range `fs`; wrong ROI count (`!== 3`); wrong channel count (`!== 3`); wrong frame count (`!== expectedN`, including unstated 60 fps clips); empty or malformed `bgRgb`; or any non-numeric / boolean / string / `NaN` / `±Infinity` sample in `rgb` or `bgRgb`.
   - **Exact Pipeline Parity with `b140bf8`:**
     * Anti-aliased resampling to canonical `600 @ 30.0 Hz` when `|fs - 30.0| > 1e-6` (exact boxcar decimation for integer multiples like `60 Hz -> 30 Hz`; reflect moving-mean + linear interpolation otherwise).
     * Pooled `pos_trace(..., win=48, hop=4)` `amp = std_pop(pos_pooled)` for exact flat-signal early-exit parity.
     * 45-sample reflect-padded moving-mean relative AC reflectance per ROI, mean, and background patch.
     * **`R3` wall lag alignment:** Zero-slope 1024-pt Hann power spectra on `bg_norm_raw`, 3-channel joint SNR normalized by `median(pw[24:120])`; when `allowBgRetime && best_joint_snr >= 42.0`, compute 3-channel cross-DFT at `wall_bpm / 60`, shift `canon_bg` via clamped linear interpolation `timeShiftLinear` by `d8_bg_lag_s = atan2(Im, Re) / (2π f_wall)`, and recompute `bg_norm` and `pw_bg_hann`.
     * **`R2` wall peak summary:** Max channel peak SNR and BPM over `[ceil(bin(42)), floor(bin(180))]` normalized by `median(pw[24:104])`, stored as `d8_bg_peak_snr`, `d8_bg_peak_bpm` (preserved even on flat early exit).
     * Spectral-gated joint R/G/B narrowband background extraction (`>= 10`, side-bin expansion `>= 12`, secondary channel `>= 14`), Gram-Schmidt orthogonalization, and signed projection (`beta ∈ [-6, 6]`).
     * 2D orthonormal chrominance `(E1, E2, U_ILLUM)`, 5× 10 s sub-window 512-pt peaks, Theil-Sen slope `r_est ∈ [-1.2, +1.2]` (`>= 3` inliers within `8.0 BPM`), dechirped 1024-pt 2D spectrum adoption (`> 1.02×`), fundamental-vs-subharmonic disambiguation (`d7_bpm >= 110`).
     * **`R4` turning-hue roundness:** `d8_roundness = 2 |Im(Z_e1 conj(Z_e2))| / max(|Z_e1|^2 + |Z_e2|^2, 1e-30)`.
     * **`R5` slow-heart sub-55 ratio:** When `0.5 * d7_bpm < 55.0`, `d8_sub55_ratio = max(pw_2d_best[half±3]) / max(max(pw_2d_best[read±3]), 1e-30)`.
     * **`R6` breathing RSA twin sideband ratio:** At strongest non-harmonic rival bin `rival_bpm`, `twin_bpm = 2 * d7_bpm - rival_bpm`; when `twin_bpm ∈ [30, 360]`, `d8_rival_twin_ratio = max(pw_2d_best[twin±3]) / max(pw_2d_best[best_rival_k], 1e-30)`.
     * Matched-direction `sig_m`, `d7_snr`, `d7_lsnr`, 5-subwindow agreement & 2nd-worst SNR, 8-segment Winsorized `d7_plv8` & `d7_ecoh8`, gated Hann-tapered narrowband dechirped `d7_a_nb`, codec `d7_h34` & `d7_max_q_crest`, 3D chrominance geometry (`d7_a_norm`, `d7_zp_norm`, `d7_rho_chrom`, `d7_angle_deg`, `d7_illum_snr`), 2-of-3 ROI pair coherence + cross-ROI chrominance/RGB cosine, and BG narrowband SNR/coherence/attenuation.
   - **Returned `D8Evidence` (frozen plain object, 37 scalar numbers + 1 boolean `d7_bg_present`):**
     All 31 inherited D7 scalar fields (`bpm`, `amp`, `d7_bpm`, `d7_slope_bpm_s`, `d7_chrom_amp`, `d7_snr`, `d7_lsnr`, `d7_sub_agree`, `d7_sub_snr_2nd`, `d7_plv8`, `d7_ecoh8`, `d7_a_nb`, `d7_h34`, `d7_max_q_crest`, `d7_rho_chrom`, `d7_illum_snr`, `d7_a_norm`, `d7_zp_norm`, `d7_angle_deg`, `d7_c_pair`, `d7_min_pair_snr`, `d7_third_roi_snr`, `d7_third_amp_ratio`, `d7_third_cos`, `d7_min_chrom_cos`, `d7_min_rgb_cos`, `d7_bg_snr`, `d7_bg_coh_raw`, `d7_bg_coh_post`, `d7_bg_eta`, `d7_rival_snr`), boolean `d7_bg_present`, and all 6 new D8 scalar fields (`d8_roundness`, `d8_sub55_ratio`, `d8_rival_twin_ratio`, `d8_bg_peak_snr`, `d8_bg_peak_bpm`, `d8_bg_lag_s`).

2. `evaluateD8(ev, options = {}) -> D8Decision`
   - **`options`**: `{ disable = [] }` supporting every Python `evaluate_d8` ablation switch (`bg_veto`, `bg_residual_veto`, `sub55_harmonic`, `temporal_coherence`, `thin_dechirp`, `thin_two_roi`, `codec_sawtooth`, `illum_flicker`, `turning_hue`, `legacy_cos_bvp2`, `angle_cone`, `unconditional_limits`, `rsa_twin_exempt`, `screen_envelope`, `pair_roi_2of3`, `roi_rgb_consistency`).
   - **Fail-closed integrity:** Rejects non-objects, missing/non-finite required fields, non-boolean `d7_bg_present`, or any extra non-finite property (`reason: "nonfinite"`), flat traces (`reason: "flat"`), and out-of-band rates (`reason: "out_of_band"`).
   - **Unconditional `R1` + `R2` + `R4` + `R5` + `R6` + `R7` cascade:** Evaluates every gate in the exact Python `evaluate_d8` order and computes the identical monotonic `score` (including `<= 0.10` cap for BG vetoes and `<= 0.50` cap for the 13 `VETO50` reasons).
   - **Returned `D8Decision` (frozen object):**
     ```js
     {
       accepted: boolean,
       bpm: number | null,
       score: number,
       reason: string,              // "ok" or first triggered fail reason (exact Python match)
       failReasons: string[],       // all triggered fail reasons in cascade order
       axes: { integrity, bg, spec, temp, bvp, roi },
     }
     ```

3. `runD8Guard(rgb, options = {}) -> D8Result`
   - Convenience entry point calling `extractD8Evidence(rgb, options)` and `evaluateD8(evidence, options)`, returning frozen `{ ...decision, evidence }`.

---

## 3. Locked Parity & Performance Gates (`P1`–`P4`)

### Gate P1 — Decision, Fail-Reason, Per-Axis & Input-Validation Parity (`100.0%`)
- **Dataset:** `>= 300` canonical deterministic cross-language vectors exported by `export_d8_parity_batch.py` into `$TMPDIR` JSONL and verified by `verify_d8_js_parity.mjs`, spanning **ALL D6 and D7 audit attacks, wall-patch regimes, stressed pulses, frame rates, and invalid/adversarial inputs**:
  1. **Blind, laptop-distance (6% share), & mismatched wall patches (`W1`, `W2`, `W5`):** `S3` bare screen + unlit wall / black patch / white patch / laptop 6% wall / weak-lamp wall; `S12` live face under screen + unlit wall / black patch / white patch / laptop 6% wall / weak-lamp wall; `HONEST_LIMIT_S0_unlit_wall`.
  2. **Illuminated wall patches at 0 lag, row lag, arbitrary phase lag & tinted wall (`W3`, `W4`, `W6`, `W7`, `W8`, `W9`, multi-patch):** `BG_S0`, `BG_S1`, `BG_S2`, `BG_S3`, `BG_WEAK_S3` (incl. 15% dim wall), `BG_S11`, `BG_S12`, `BG_S0_live` (0 lag + any lag + tinted any lag + multi-patch), `W6` two lights, `W7` skin in patch, `W8` moving wall, `W9` dark skin before dark 8-bit wall.
  3. **All D7 audit second-order threats:** `H1` slow hearts (`34–44 BPM` and `45 BPM`), `H2` `160 BPM` @ `24 / 30 / 60 fps`, `H3` `170–190 BPM`, `H4` paced breathing (bare & live), `L4` turning-hue light, `L5` screen at double rate, `J1`/`J2` strong & bright pulses, `J3` breathing-swing RSA, `N1` gliding noise (face-only & quiet wall), `N2` gliding nod, `N3` gliding slow-red LED, `N4` covered `smix50`, `N5` covered narrowband (face-only & quiet wall), `N6` chewing.
  4. **All D6 audit spoofs (`S0..S13`), all 9 `HARD` negatives + `F4` shifts, weak ambient lights, & stressed real pulses (`P0..P11` incl. `P1 57°`, `P2a/b/c`, `P5`, `P8`, `P9 1.0 BPM/s` ramp, `P10` 1-ROI occlusion, `pos_low_snr`, `pos_high/low_common_starved`).**
  5. **Frame-rate resampling & ablation option vectors:** `24 / 25 / 45 / 60 fps`, `70 BPM` 2nd-harmonic-heavy, `allowDechirp=false`, `allowBgRetime=false`, and `evaluateD8` ablation switches (`unconditional_limits`, `bg_residual_veto`, `turning_hue`, `sub55_harmonic`, `rsa_twin_exempt`, `thin_dechirp`, `thin_two_roi`).
  6. **Degenerate, clipped, & invalid inputs:** flat constant (`128`), hard-clipped (`255`, `0`, per-channel saturation), `NaN`/`+Inf`/`-Inf` in `rgb`, `bg_rgb`, and `fs`, boolean (`true`/`false`), numeric string (`"122.0"`), `null`, wrong ROI/channel/frame counts, unstated `60 fps` (1200 frames at default `fs=30`), empty `bg_rgb`, out-of-range `fs`, and `NaN`/`Inf` injected into `D8Evidence` fields (including all 6 new `d8_*` fields).
- **Pass criterion:** `100.0%` exact match on `accepted`, `reason`, `failReasons`, per-axis `axes` (`integrity`, `bg`, `spec`, `temp`, `bvp`, `roi`), `d7_bg_present`, and throw/error refusal across all `>= 300` vectors (0 mismatches).

### Gate P2 — Numerical Parity (`<= 1e-6`)
- Across all valid cross-language test vectors, `max |js_val - py_val| <= 1e-6` across **all 37 scalar numeric `D8Evidence` fields**, `decision.bpm`, and `decision.score` (handling `0° / 180°` circular wrap on `d7_angle_deg` if near the branch cut, while also reporting raw max diff).

### Gate P3 — Speed, Footprint & Zero-Dependency Purity
- **Bundle size:** `experiments/shared_noise_guard/d8_guard.mjs` `< 28 KB` (`< 28,672` bytes).
- **Zero-dependency purity:** Zero `node:*` imports, zero `require()`, zero `process.`/`Buffer.`/`fs.` references (verified programmatically in `d8_guard.test.mjs`).
- **Median single-window latency (`runD8Guard`):** `< 2.0 ms` in single-threaded Node after JIT warm-up (report median, p95, p99, mean, and total wall time).
- **Peak RSS:** `< 150 MB` (`< 150 MiB`) measured via `/usr/bin/time -l` for Python export, Node parity verification, and Node unit tests.

### Gate P4 — Immutability & Unmodified Audit Gates
- `git diff b140bf8 -- experiments/shared_noise_guard/dsp.py experiments/shared_noise_guard/discriminators.py experiments/shared_noise_guard/test_d6_audit.py experiments/shared_noise_guard/test_d7_audit.py experiments/shared_noise_guard/test_d8_prospective.py` MUST be completely empty (zero bytes changed on any file from `b140bf8`).
- Unmodified `D6_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d6_audit.py` MUST pass **30/30** (0 failures, 3 audit-skipped).
- Unmodified `D7_AUDIT_GATE=1 python3 experiments/shared_noise_guard/test_d7_audit.py` MUST pass **31/31** (0 failures, 8 audit-skipped).

---

## 4. Execution, Cache, & Git Discipline

- All light single-threaded runs execute sequentially with `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1` and `node --test --test-concurrency=1`. Any command exceeding 2 GB RAM, 2 cores, or 5 minutes routes through `~/.local/bin/qex run --cpu 1 --mem 1G -- <cmd>`.
- All scratch/JSONL files live exclusively under `$TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/d8-js-parity` with `XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache` and `NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm`, and `$TMPDIR` is deleted completely on exit.
- Every commit verifies both author and committer are `qxlsz <qxlsz@users.noreply.github.com>` prior to pushing to `origin/qxlsz/sprint-d8-js-parity`.
