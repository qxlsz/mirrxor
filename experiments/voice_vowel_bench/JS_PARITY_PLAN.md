# Pure-JS Sustained-Vowel (`/a:/`) Vocal-Load Contract & Parity Plan — Locked Preregistration

**Status at this commit:** Preregistered Phase 1 specification, browser-pure ESM API contract, and falsifiable parity/security/performance gates (`P1`–`P5`) **only**. Zero JavaScript code or parity scripts have been written or executed yet. Measurement results will be recorded in `experiments/voice_vowel_bench/JS_PARITY_REPORT.md` in Phase 2 after full cross-language verification.

**Reference Baseline:** `origin/qxlsz/sprint-voice-vowel-bench` commit `81b2681` (7/7 locked gates passed: `36.2201` bits/payload = `0.6037` bits/s under 60 s `WindowGate`, `0/128` adversarial attacks & `0/12,000` fuzzed payloads accepted, `36/36` decoys rejected fail-closed, `0.958` within-person ROC-AUC).

---

## 1. Hard Scope, Privacy & Isolation Invariants

- **Strict directory scope:** All new files live exclusively under `experiments/voice_vowel_bench/` (`JS_PARITY_PLAN.md`, `js/vowel_contract.mjs`, `js/vowel_contract.test.mjs`, `verify_js_python_parity.py`, `JS_PARITY_REPORT.md`). Existing Python contract, extractor, synth, tracker, benchmark, and test files from `81b2681` remain 100% unmodified. `webapp/`, `mac_app/`, and `watch_reference/` are untouched.
- **Acoustic-only, zero-transcript, zero-mic-access:** Pure offline synthetic waveforms (`Float32Array` / `Float64Array` / numeric `Array`) only. Zero `getUserMedia`, `navigator.mediaDevices`, `AudioContext`, microphone permissions, network calls, ASR, phonemes, words, transcripts, speaker IDs, or dense frame exports.
- **Browser-pure zero-dependency ESM:** `experiments/voice_vowel_bench/js/vowel_contract.mjs` MUST contain **zero `node:*` imports**, **zero external/npm dependencies**, **zero Node-only globals** (`Buffer`, `process`, `require`), and total uncompressed file size **`< 20 KB` (`< 20,000` bytes)**.
- **Shared-machine execution discipline:** All verification runs execute sequentially (single-threaded Node `--test-concurrency=1`, `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`), using external temp/cache paths only (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/...`), keeping peak RSS `< 150 MB`.

---

## 2. Locked Browser-Pure ESM API (`experiments/voice_vowel_bench/js/vowel_contract.mjs`)

All wire formats, quantization grids, rejection vocabularies, DSP constants, decoy thresholds, and within-person baseline regularization floors match the locked Python reference at `81b2681` identically:

### 2.1 Locked Constants & Wire Format
- `SCHEMA = "mirrxor-voice-vowel/1"`
- `SOURCE = "synthetic"`
- `RATE = 8000` (Hz), `WINDOW_S = 4` (s), `N_SAMPLES = 32000`
- `MIN_COOLDOWN_S = 60` (s)
- `DESCRIPTORS`: frozen ordered map of the exact 6 non-reconstructible window-level scalars:
  - `f0_median_hz`: `[70, 350, 2, 0]` (141 states)
  - `cpps_db`: `[2.0, 26.0, 0.5, 1]` (49 states)
  - `hnr_db`: `[0.0, 30.0, 0.5, 1]` (61 states)
  - `jitter_local_pct`: `[0.0, 5.0, 0.1, 1]` (51 states)
  - `shimmer_local_pct`: `[0.0, 15.0, 0.2, 1]` (76 states)
  - `spectral_tilt_db_oct`: `[-24.0, 0.0, 0.5, 1]` (49 states)
- `TASKS = Object.freeze({ sustained_vowel_a: DESCRIPTORS })`
- `CLEARED = Object.freeze(["sustained_vowel_a"])`
- `REJECTED`: frozen exact 9-code rejection list (`window_length`, `clipped`, `silence`, `no_voicing`, `non_stationary`, `pitch_unstable`, `not_vowel_spectrum`, `low_snr_or_reverb`, `out_of_range`)
- `CODES`: frozen exact 6-code error list (`not_bytes`, `not_in_grammar`, `unknown_task`, `task_not_allowed`, `nulls_do_not_match_reasons`, `rate_limited`)
- `MAX_BYTES`: exact maximum valid ASCII byte length matching `contract.MAX_BYTES`
- Within-person tracker constants matching `trackers.py`: `QUALITY_FEATURES`, `CONSUMER_CORE_FEATURES`, `POLARITY`, `SIGMA_FLOOR`, `WITHIN_THRESHOLD = 1.5`

### 2.2 Hardened Byte-Grammar Encoder, Decoder & Validator
- `class ContractError extends Error`:
  - Constructed only with a code in `CODES`; sets `this.code = code` and `this.message = code`. Never echoes rejected bytes, unknown keys, or task strings.
- `exactValidPayloadCount(task = "sustained_vowel_a") -> number`:
  - Exact integer count of valid payloads (`80_043_279_885` for `sustained_vowel_a`).
- `capacityBits(task = "sustained_vowel_a") -> number`:
  - `Math.log2(exactValidPayloadCount(task))` (`36.22007... <= 38.0` bits/payload).
- `checkPayload(data, allowed = CLEARED) -> object` (also exported as `check`):
  - Requires `data instanceof Uint8Array` (else `ContractError("not_bytes")`).
  - Validates `allowed` (rejects string, `Uint8Array`, non-iterable, non-string, or unknown task with `ContractError("unknown_task")`).
  - Rejects `data.length > MAX_BYTES` or any byte `>= 0x80` (non-ASCII) with `ContractError("not_in_grammar")`.
  - Matches exact anchored finite byte grammar `^(?:...)$` **before** calling `JSON.parse` (blocking duplicate keys, reordered keys, whitespace, Unicode escapes, scientific notation, `-0.0`, trailing digits, and injected fields).
  - Verifies `task` is in `allowed` (`task_not_allowed`) and strict all-or-nothing null-reason bijection (`nulls_do_not_match_reasons`).
- `exportPayload(described, task = "sustained_vowel_a", allowed = CLEARED) -> Uint8Array`:
  - Accepts `[rawDescriptors, reasons]` tuple; rejects malformed tuples, non-plain objects, non-array/non-string reasons, or any unknown descriptor key with `ContractError("not_in_grammar")`.
  - Explicit rejection (`reasons.length === 1` in `REJECTED`) emits all-null descriptors with that reason.
  - Accepted path quantizes all 6 finite scalars onto canonical grid steps using `Math.floor((val - low) / step + 0.5)` (canonicalizing `|v| < 1e-12` to `"0.0"`), failing closed to all-null with `["out_of_range"]` if any scalar is missing, non-finite, non-number (e.g., `boolean`, `null`, `string`), or outside `[low - 0.5*step, high + 0.5*step]`.
  - Self-verifies every emitted `Uint8Array` via `checkPayload(...)` before returning.
- `class WindowGate`:
  - `constructor({ allowed = CLEARED, minIntervalS = MIN_COOLDOWN_S } = {})` (rejects non-finite or `< WINDOW_S` interval with `ContractError("rate_limited")`).
  - `get maxBitsPerSecond() -> number` (`capacityBits("sustained_vowel_a") / minIntervalS`, `0.6037` bits/s at 60 s).
  - `check(data, nowS) -> object`: enforces finite `nowS` and `(nowS - lastS) >= minIntervalS` (`rate_limited`); validates payload via `checkPayload`; advances `lastS` **only** if `checkPayload` succeeds.

### 2.3 Acoustic-Only 6-Scalar Feature Extractor & Fail-Closed Decoy Gate
- `describeVowel(samples, rate = RATE) -> [rawDescriptors, reasons]`:
  - Pure offline DSP over `Float32Array | Float64Array | Array` of `32,000` mono samples (`4 s` at `8000 Hz`). Wrong length, wrong rate, or non-array input returns `[{}, ["window_length"]]`; non-finite or non-number sample returns `[{}, ["out_of_range"]]`.
  - Exact algorithmic mirror of `extractor.py` (using round-half-to-even `pyRound` to match Python 3 `round()` identically):
    1. Single-pass sanity check, clipping (`peak >= 0.99` or `clipped > 160` -> `clipped`), 40 Hz 1-pole high-pass filter, and RMS silence gate (`< 0.004` -> `silence`).
    2. Stage 1: 20 ms envelope stationarity & Goertzel 2.0–8.0 Hz syllabic modulation veto (`active_frac < 0.85`, `env_cv > 0.28`, `crest > 2.6`, `mod_ratio > 0.14` -> `non_stationary`).
    3. Stage 2: 18-frame split-real radix-2 512-point FFT (`twoRealFft`), cepstrum-validated shortest-strong-peak autocorrelation pitch & HNR, 12-band log-spaced spectral tilt, voicing completeness (`< 0.75` or `< 13` -> `no_voicing`), P10–P90 pitch stability (`> 2.5 st` -> `pitch_unstable`), inter-frame spectral flux (`> 2.6 dB` -> `non_stationary`), and `/a:/` vowel formant/valley + monophonic harmonicity/anti-polyphony gate (`not_vowel_spectrum`).
    4. Stage 3: 2D time-quefrency smoothed CPPS linear-trendline prominence + `low_snr_or_reverb` gate (`hnr < 4.0` or `cpps < 4.5`).
    5. Stage 4: Waveform-matched cycle-to-cycle local jitter (%) and Hann-tapered local shimmer (%) (`< 15` matched cycles -> `no_voicing`).
  - All local buffers are discarded on return; zero frame arrays or spectra are ever exposed.
- `extractPayload(samples, rate = RATE) -> Uint8Array`:
  - Returns `exportPayload(describeVowel(samples, rate), "sustained_vowel_a")`.

### 2.4 Within-Person Baseline-Normalized Vocal-Load Scorer
- `fitPersonalBaseline(validatedPayloads) -> { nCal, stats }`:
  - Consumes **only** `checkPayload`-validated payloads (each entry either a `Uint8Array` validated via `checkPayload`, or a validated payload object with `schema`, `descriptors`, and `reasons`).
  - Retains only accepted calibration windows (`reasons.length === 0`), requiring `nCal >= 1` (throws `ContractError("not_in_grammar")` if zero accepted calibration payloads).
  - Computes per-feature mean and regularized SD `Math.sqrt(varUnbiased + SIGMA_FLOOR[f] ** 2)` across all 6 descriptors, matching `trackers.fit_within_person_baselines`.
- `scoreVocalLoad(payloadOrBytes, baseline) -> object`:
  - Strictly requires a fitted personal `baseline` (`baseline.nCal >= 1` and all required feature stats); **never** computes or outputs uncalibrated cross-person diagnostic labels or population norms.
  - Validates `Uint8Array` input via `checkPayload` (or verifies validated payload object).
  - If payload is rejected (`reasons.length > 0`), returns `{ accepted: false, reasons, zFull: null, zConsumerCore: null, loadedFull: null, loadedConsumerCore: null, zByFeature: null }`.
  - If accepted, computes exact polarity-aligned composite z-scores `zFull` (`within_person_z_full`, 5 scalars) and `zConsumerCore` (`within_person_z_consumer_core`, 3 scalars), boolean threshold indicators `loadedFull = zFull >= 1.5` and `loadedConsumerCore = zConsumerCore >= 1.5`, and per-feature `zByFeature`.

---

## 3. Locked Parity, Security & Performance Gates

| Gate | Requirement | Pass Threshold |
|---|---|---|
| **P1** | **Feature & Payload Byte-Parity** across all 168 locked synthetic scenarios (`112` primary cohort + `20` hyperfunctional probe + `36` decoys) from `synth.py` vs Python `81b2681`, plus within-person tracker score parity across all 72 eval windows (`64` primary + `8` hyperfunctional) | **100% (`168/168`)** byte-identical ASCII payloads on matched float64 inputs AND **100% (`168/168`)** byte-identical ASCII payloads on matched `Float32Array` inputs; raw scalar max abs diff **`<= 1e-5`**; within-person `zFull` & `zConsumerCore` max abs diff **`<= 1e-5`** |
| **P2** | **Fail-Closed Decoy Parity** across all 36 speech/whisper/music/noise/extreme-room-edge decoys | **`36 / 36`** rejected fail-closed with **100%** identical rejection reason codes and all-null descriptors vs Python `81b2681` (`0/36` false accepts; `0/14` speech+whisper false accepts) |
| **P3** | **Adversarial, Fuzz & Isolation Parity** against `test_contract_audit.py` + static JS isolation audit | **`0 / 128`** adversarial attacks accepted, **`0 / 12,000`** fuzzed byte payloads accepted, **`0`** JS-vs-Python disagreements across valid/adversarial/fuzzed corpora, exact `WindowGate` parity, **`0`** `node:*` imports / npm deps / mic or WebAudio symbols in `vowel_contract.mjs` |
| **P4** | **Speed, Bundle Size & Resource Cap** | `vowel_contract.mjs` **`< 20 KB`** (`< 20,000` bytes); **`< 10 ms`** mean per sustained-vowel window (`4 s` / `32,000` samples @ `8000 Hz`, single-threaded Node); peak RSS **`< 150 MB`** across all runs |
| **P5** | **Python Suite Immutability** | Zero edits to any `81b2681` Python files, `webapp/`, or `mac_app/`; existing `12/12` Python unit/audit tests pass 100% unchanged |

---

## 4. Verification Artifacts Planned for Phase 2

1. `experiments/voice_vowel_bench/js/vowel_contract.mjs`: Browser-pure zero-dependency ESM module (`< 20 KB`).
2. `experiments/voice_vowel_bench/js/vowel_contract.test.mjs`: Native `node --test --test-concurrency=1` suite covering static browser-purity/size audit, contract grammar, `WindowGate`, synthetic offline `Float32Array` extraction & monotonic vocal-load shifts, decoy rejection, and within-person baseline normalizer.
3. `experiments/voice_vowel_bench/verify_js_python_parity.py`: Single-threaded cross-language harness driving Python `81b2681` and Node `vowel_contract.mjs` over all 168 locked scenarios (both exact float64 and `Float32Array`), all 72 within-person tracker eval windows, all 300 random valid + 9 rejected payloads, all 128 adversarial attacks, and all 12,000 fuzzed byte payloads, plus single-threaded Node latency benchmarking.
4. `experiments/voice_vowel_bench/JS_PARITY_REPORT.md`: Final measured scorecard for `P1`–`P5`, bundle size, wall time, latency, and `/usr/bin/time -l` peak RSS.
