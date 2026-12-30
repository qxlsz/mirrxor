# Preregistered JS Parity Plan — Facial rPPG Respiration & Background/Multi-ROI Strict Veto

**Branch:** `qxlsz/sprint-breath-bg-veto-js` (atop `origin/qxlsz/sprint-breath-bg-veto`, commit `e46adf2`)
**Experiment folder:** `experiments/ppg_respiration/`
**Lock phase:** Phase 1 (committed and pushed BEFORE writing any JavaScript implementation)
**Target module:** `experiments/ppg_respiration/breath_veto.mjs`

---

## 1. Objective & Scope

Port the verified pure-stdlib Python facial rPPG respiratory estimator and background-spill / multi-ROI strict veto stack in `experiments/ppg_respiration/` to a **browser-pure, zero-dependency ESM JavaScript module** (`breath_veto.mjs`) with exact decision and numerical parity against Python.

### Source Python Modules Ported (Read-Only Reference)
- `experiments/ppg_respiration/signal_ops.py` — 4th-order zero-phase Butterworth bandpass (`filtfilt` with odd-reflected padding), Goertzel Hann-windowed power spectrum, linear resampling, cardiac HR/SNR estimation, sub-frame parabolic peak/trough detection, and valid IBI outlier filtering.
- `experiments/ppg_respiration/protocol.py` — Frozen `RPPGRespirationConfig` and `FusionConfig` defaults.
- `experiments/ppg_respiration/estimators.py` — Wang et al. (2017) windowed POS cardiac extraction, `rppg_riiv`, `rppg_riav`, `rppg_rsa`, 2-of-3 `rppg_consensus`, and `fuse_with_disagreement_veto` (`strict_veto` and `fallback_veto`).
- `experiments/ppg_respiration/bg_veto_protocol.py` — Frozen `BackgroundReferenceVetoConfig`, `MultiROICoherenceConfig`, and `FACIAL_ROI_NAMES`.
- `experiments/ppg_respiration/bg_veto_estimators.py` — Candidate-locked static background/wall spill reference veto (`evaluate_background_reference_veto`, `fuse_with_bg_ref_veto`), 3-ROI spatial phase & specular-gradient coherence (`evaluate_multi_roi_coherence`, `fuse_with_multi_roi_veto`), and combined strict veto (`fuse_with_bg_multi_roi_strict_veto`).

### Strict Immutability & Purity Boundaries
- **Zero edits** to any existing Python source, fixture, benchmark, JSON result, README, or test file on `origin/qxlsz/sprint-breath-bg-veto`.
- **Zero edits** to production app/web/macOS files.
- **Zero `node:*` imports** and **zero external dependencies** in `breath_veto.mjs` (100% browser-pure standard ES module using only ECMAScript built-ins such as `Math` and `Float64Array`).
- **No interactive stdio pipes** between Python and Node: cross-language parity verification exchanges newline-delimited JSON (`.jsonl`) batch files exclusively inside `$TMPDIR`.

---

## 2. Locked Browser-Pure ESM API (`experiments/ppg_respiration/breath_veto.mjs`)

### Frozen Constants & Default Configs
| Export | Mirrors Python Symbol |
|---|---|
| `FACIAL_ROI_NAMES` | `bg_veto_protocol.FACIAL_ROI_NAMES` (`["forehead", "left_cheek", "right_cheek"]`) |
| `DEFAULT_RPPG_CONFIG` | `protocol.RPPGRespirationConfig()` |
| `DEFAULT_FUSION_CONFIG` | `protocol.FusionConfig()` |
| `DEFAULT_BG_VETO_CONFIG` | `bg_veto_protocol.BackgroundReferenceVetoConfig()` |
| `DEFAULT_MULTI_ROI_CONFIG` | `bg_veto_protocol.MultiROICoherenceConfig()` |

### DSP Primitives
- `meanVal(values)`
- `stdVal(values)`
- `zeroPhaseBandpass(signal, fs, lowHz, highHz)`
- `resampleLinear(timestampsS, values, gridS)`
- `goertzelHannSpectrum(signal, fs, minHz, maxHz, stepHz)`
- `spectralConcentration(powers, peakIdx, halfBins = 4)`
- `estimateCardiacHrAndSnr(pulse, fs, minHz = 0.60, maxHz = 3.20, stepHz = 0.01)`
- `detectSystolicPeaksAndTroughs(timestampsS, pulse, fs, hrBpmEst)`
- `filterValidIbis(peakTimesS)`

### Facial rPPG Estimators & Disagreement-Veto Fusion
- `extractPosCardiac(timestampsS, rgbSeries, config = DEFAULT_RPPG_CONFIG)`
- `estimateRppgRiiv(timestampsS, rgbSeries, config = DEFAULT_RPPG_CONFIG)`
- `estimateRppgRiav(timestampsS, rgbSeries, config = DEFAULT_RPPG_CONFIG, cardiac = null)`
- `estimateRppgRsa(timestampsS, rgbSeries, config = DEFAULT_RPPG_CONFIG, cardiac = null)`
- `combineRppgConsensus(riivRes, riavRes, rsaRes, config = DEFAULT_RPPG_CONFIG, hrBpm = null)`
- `estimateRppgConsensus(timestampsS, rgbSeries, config = DEFAULT_RPPG_CONFIG)`
- `fuseWithDisagreementVeto(motionRes, rppgRes, fusionConfig = DEFAULT_FUSION_CONFIG, allowSingleCueFallback = false)`

### Background-Reference & Multi-ROI Strict Vetoes
- `evaluateBackgroundReferenceVeto(timestampsS, bgRgbSeries, faceRgbSeries, candidateBpm, config = DEFAULT_BG_VETO_CONFIG)`
- `evaluateMultiRoiCoherence(timestampsS, roiRgbMap, candidateBpm, config = DEFAULT_MULTI_ROI_CONFIG)`
- `fuseWithBgRefVeto(strictRes, timestampsS, bgRgbSeries, faceRgbSeries, bgConfig = DEFAULT_BG_VETO_CONFIG)`
- `fuseWithMultiRoiVeto(strictRes, timestampsS, roiRgbMap, multiRoiConfig = DEFAULT_MULTI_ROI_CONFIG)`
- `fuseWithBgMultiRoiStrictVeto(strictRes, timestampsS, bgRgbSeries, faceRgbSeries, roiRgbMap, bgConfig = DEFAULT_BG_VETO_CONFIG, multiRoiConfig = DEFAULT_MULTI_ROI_CONFIG)`

### Convenience Window Evaluator
- `evaluateBreathWindow(input)` — evaluates `rppg_riiv`, `pos_cardiac`, `rppg_riav`, `rppg_rsa`, `rppg_consensus`, `fusion_strict_veto`, `fusion_fallback_veto`, and (when `bgRgb` / `roiRgbMap` are supplied) `fusion_bg_ref_veto`, `fusion_multi_roi_veto`, and `fusion_bg_multi_roi_strict_veto` sharing one POS cardiac extraction per window.

### Return Contract Parity
Every estimator returns the exact Python JSON-compatible shape:
- Rate/fusion estimators: `{ bpm: number | null, quality: number, reasons: string[], diagnostics: object }`
- Veto evaluators (`evaluateBackgroundReferenceVeto`, `evaluateMultiRoiCoherence`): `{ usable: boolean, veto: boolean, reasons: string[], diagnostics: object }`
- Semantic parity helpers explicitly match Python IEEE-754 tie-breaking:
  - Banker's rounding (round-half-to-even) matching Python `round(x)` and `round(x, ndigits)`.
  - Positive modulo wrapping `((x % m) + m) % m` matching Python `%` in `_wrap_angle_diff_deg`.
  - First-wins NaN-safe `min`/`max` comparison matching Python built-in `min`/`max` semantics so adversarial `NaN`/`Inf` inputs yield identical decisions and reason codes.

---

## 3. Locked Parity & Performance Gates

All four gates must pass without exception in Phase 2:

### P1 — Decision Parity (100.0%)
- **100.0% identical** accept / veto / abstain decisions (`bpm === null` vs non-null, `usable`, `veto`) AND **100.0% identical** ordered `reasons` arrays against Python across:
  1. All **132 locked `bg_veto` trials** (11 scenarios × 3 seeds × 4 trials: normal/dim/bright static clean 8–24 BrPM, whole-torso sway/heave decoys, symmetric shoulder-shrug decoys, low-SNR facial pulse, shared sway-chromatic 30%/10%/2% spill, static uneven lighting + sway phase & specular subtypes, and 0% spill identifiability limit).
  2. All **120 locked base `ppg_respiration` trials** (10 scenarios × 3 seeds × 4 trials: clean 8–24 BrPM, torso heave & shoulder shrug decoys, 0.25 Hz achromatic & chromatic screen flicker, low-SNR facial pulse, suppressed RSA, bradycardia cardiac-harmonic beat-Nyquist aliasing, low-SNR + torso decoy, and shared sway-chromatic limit).
  3. **>= 30 adversarial edge cases** (36 planned) covering:
     - Breathing-rate band extremes (`6.0` BrPM, `30.0` BrPM, out-of-band `4.5` & `36.0` BrPM)
     - Dark-skin low-SNR & near-threshold dark ROIs
     - Static / frozen frames (whole-face, background, single facial sub-ROI, 79% vs 81% frozen boundary)
     - Mixed cardiac + respiratory signals (bradycardia + fast RR, tachycardia + slow RR, suppressed RSA)
     - Off-frequency achromatic wall flicker, standalone BG SNR vs dual SNR+corr triggers, missing facial sub-ROIs
     - Adversarial `NaN`, `+Infinity`, `-Infinity` injections (RGB channels, timestamps, all-NaN, all-Inf)
     - Clipped / saturated (`255`, `>250`) and near-black (`0`, `<=1`) signals
     - Structural window violations (empty, single frame, `<60` frames, length mismatch, `<55 s` short window, `<12 fps`, `>0.25 s` timestamp gap, duplicate/decreasing timestamps).
- **Total locked cross-language verification corpus:** `132 + 120 + 36 = 288` trials/cases.

### P2 — Numerical Parity (`<= 1e-6`)
- Maximum absolute difference `<= 1e-6` between Python and JS across all 288 cases (where finite) on:
  - Estimated breaths-per-minute (`bpm`) for every estimator (`rppg_riiv`, `rppg_riav`, `rppg_rsa`, `rppg_consensus`, `fusion_strict_veto`, `fusion_fallback_veto`, `fusion_bg_ref_veto`, `fusion_multi_roi_veto`, `fusion_bg_multi_roi_strict_veto`).
  - Quality scores (`quality`), cardiac HR (`hr_bpm`), pulse SNR (`pulse_snr_db`), and cardiac spectral concentration.
  - Background-veto scores (`best_snr_db`, `best_abs_corr`, `best_conc`, `best_peak_bpm`, per-channel `snr_db`/`abs_corr`/`conc`/`peak_bpm`, `bg_mean_rgb`).
  - Multi-ROI coherence scores (`max_spatial_phase_spread_deg`, `min_pairwise_corr`, `spatial_gradient_ratio`, `max_chromatic_dispersion`, `roi_green_phasor_mags`, `roi_mean_rgb`).
  - Trigger metadata (`best_channel`, `trigger_mode`, `valid_cues`, `agreeing_cues`).

### P3 — Speed, Size & Browser Purity
- **Bundle size:** `breath_veto.mjs` strictly `< 20,480` bytes (`< 20 KB` UTF-8 uncompressed).
- **Browser purity:** Strictly **zero** `node:*` imports, **zero** `require(...)` calls, **zero** `process`/`Buffer`/`fs` references, and **zero** external package dependencies in `breath_veto.mjs` (verified programmatically in `breath_veto.test.mjs`).
- **Latency:** Strictly `< 2.0 ms` median per 60 s (1,801-frame @ 30 fps) window in single-threaded Node (`--test-concurrency=1`, single-threaded BLAS/OMP env) for both the background+multi-ROI veto stage (`fuseWithBgMultiRoiStrictVeto`) AND full end-to-end `rppg_consensus` + strict BG/multi-ROI veto evaluation. Report median, mean, p95, and max latency.
- **Peak RSS:** Strictly `< 150 MB` measured via `/usr/bin/time -l` for Node unit tests and cross-language parity verification.

### P4 — Python Immutability & Regression Safety
- `git diff origin/qxlsz/sprint-breath-bg-veto -- experiments/ppg_respiration/*.py experiments/ppg_respiration/*.json experiments/ppg_respiration/README.md` is empty (zero modifications to pre-existing files).
- All 24 existing Python unit & pinned-determinism regression tests (`python3 -m unittest discover -s experiments/ppg_respiration -v`) continue to pass 100%.

---

## 4. Phase 2 Execution & Verification Plan

1. Implement `experiments/ppg_respiration/breath_veto.mjs`.
2. Implement `experiments/ppg_respiration/breath_veto.test.mjs` (pure Node `node:test` suite verifying DSP primitives, browser-purity static/AST checks, `< 20 KB` size gate, clean breathing, sway-lighting spill vetoes, multi-ROI spatial/specular vetoes, and >= 30 adversarial edge cases).
3. Implement file-based cross-language parity tooling (no stdio pipes, sequential single-process runs via `$TMPDIR`):
   - `experiments/ppg_respiration/export_parity_batch.py` — generates `$TMPDIR/parity_cases.jsonl` (all 132 `bg_veto` trials + all 120 base trials + 36 adversarial edge cases, with Python reference outputs and lossless non-finite float tags).
   - `experiments/ppg_respiration/verify_js_parity.mjs` — streams `$TMPDIR/parity_cases.jsonl` line-by-line, executes `breath_veto.mjs`, checks P1/P2/P3 gates, benchmarks per-window latency percentiles, and writes `$TMPDIR/parity_summary.json`.
4. Run sequentially (one single-threaded process at a time, measuring `/usr/bin/time -l` peak RSS and wall time):
   1. `python3 -m unittest discover -s experiments/ppg_respiration -v`
   2. `node --test --test-concurrency=1 experiments/ppg_respiration/breath_veto.test.mjs`
   3. `python3 experiments/ppg_respiration/export_parity_batch.py`
   4. `node experiments/ppg_respiration/verify_js_parity.mjs`
5. Record all exact measurements, parity diffs, latency percentiles, RSS, and gate outcomes in `experiments/ppg_respiration/JS_PARITY_REPORT.md`.
6. Remove `$TMPDIR` completely, verify `qxlsz <qxlsz@users.noreply.github.com>` author & committer on every new commit, and push to `origin/qxlsz/sprint-breath-bg-veto-js`.
