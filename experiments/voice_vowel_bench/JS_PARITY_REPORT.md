# Pure-JS Sustained-Vowel (`/a:/`) Vocal-Load Contract & Parity Report

**Preregistration lock:** `a071563` (`experiments/voice_vowel_bench/JS_PARITY_PLAN.md`)
**Python reference commit:** `81b2681` (`origin/qxlsz/sprint-voice-vowel-bench`)
**Branch:** `qxlsz/sprint-voice-vowel-js-parity`
**Verdict:** **5 / 5 locked gates PASSED (`P1`–`P5`)** with zero deviations from `JS_PARITY_PLAN.md`.

---

## 1. Deliverables & Scope Verification

All new files live strictly under `experiments/voice_vowel_bench/`:
- `experiments/voice_vowel_bench/JS_PARITY_PLAN.md` — Phase 1 preregistration lock (committed & pushed before any JS code).
- `experiments/voice_vowel_bench/js/vowel_contract.mjs` — Zero-dependency browser-pure ESM (`18,895` bytes / `18.45 KiB`, `378` lines, `0` `node:*` imports, `0` npm deps, `0` microphone/WebAudio/network/ASR symbols).
- `experiments/voice_vowel_bench/js/vowel_contract.test.mjs` — Native single-threaded `node --test --test-concurrency=1` suite (`5/5` passing).
- `experiments/voice_vowel_bench/verify_js_python_parity.py` — Pure-stdlib cross-language parity, decoy, adversarial, fuzz, and latency verifier using non-blocking `$TMPDIR` batch files.
- `experiments/voice_vowel_bench/JS_PARITY_REPORT.md` — This verified measurement report.

Existing Python reference files (`contract.py`, `extractor.py`, `synth.py`, `trackers.py`, `bench.py`, `test_contract_audit.py`, `test_voice_vowel_bench.py`, `README.md`, `results.json`), `webapp/`, and `mac_app/` are **100% unmodified** vs `81b2681`.

---

## 2. Locked Gate Scorecard (`P1`–`P5`)

| Gate | Requirement | Measured Result | Verdict |
|---|---|---|---|
| **P1** | 100% byte-identical payloads across 168 locked scenarios (`f64` & `f32`), raw scalar max diff `<= 1e-5`, within-person z-score max diff `<= 1e-5` across 72 eval windows | **`168 / 168`** `f64` byte-identical (`max_raw_diff = 3.098e-12`), **`168 / 168`** `f32` byte-identical (`max_raw_diff = 1.443e-11`), **`168 / 168`** `f32` JS vs `f64` Python byte-identical; **`72 / 72`** within-person eval windows matched (`max_z_diff = 0.000e+00`, `0` pred mismatches) | **PASS** |
| **P2** | `36 / 36` decoys rejected fail-closed with 100% identical reason codes & all-null descriptors (`0 / 14` speech+whisper FA) | **`36 / 36`** rejected fail-closed, **`36 / 36`** identical reason codes, **`0 / 36`** false accepts (**`0 / 14`** speech+whisper) | **PASS** |
| **P3** | `0 / 128` adversarial attacks & `0 / 12,000` fuzzed payloads accepted; `0` JS-vs-Python disagreements; `0` `node:*`/npm/mic symbols in `vowel_contract.mjs` | **`0 / 309`** valid disagreements, **`0 / 128`** attacks accepted (`0` disagreements), **`0 / 12,000`** fuzzed accepted (`0` disagreements); exact `36.2201` bits/payload (`80,043,279,885` payloads) & `0.6037` bits/s `WindowGate`; **`0`** forbidden imports/symbols | **PASS** |
| **P4** | `< 20 KB` (`< 20,000` B) uncompressed browser-pure ESM, `< 10 ms` per window (single-threaded Node), peak RSS `< 150 MB` | **`18,895` bytes** (`18.45 KiB`); **`mean = 0.803 ms`**, `median = 0.794 ms`, **`p95 = 0.962 ms`**, `max = 1.310 ms` per 4 s (`32,000`-sample) `Float32Array` window; max RSS **`111.48 MB`** | **PASS** |
| **P5** | Zero edits to `81b2681` Python suite, `webapp/`, or `mac_app/`; `12 / 12` Python tests pass unchanged | `git diff --stat 81b2681` on all existing files is **empty**; **`12 / 12`** Python unit & red-team audit tests pass unchanged | **PASS** |

---

## 3. Sequential Execution, Wall Time & Peak RSS (`/usr/bin/time -l`)

Environment: macOS (Apple Silicon), Node `v26.13.0`, Python `3.9.6`, single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`, `node --test --test-concurrency=1`), external `$TMPDIR` under `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/voice-vowel-js` (deleted on exit).

| Sequential Step | Command | Result | Wall Time | Peak RSS (`/usr/bin/time -l`) |
|---|---|---|---:|---:|
| 1. Python Reference Suite (`81b2681`) | `python3 -m unittest discover -s experiments/voice_vowel_bench -t . -v` | **12 / 12 OK** | `2.69 s` | `27.58 MB` (`28,917,760` B) |
| 2. Node Native Test Suite | `node --test --test-concurrency=1 experiments/voice_vowel_bench/js/vowel_contract.test.mjs` | **5 / 5 PASS** | `0.20 s` | `87.78 MB` (`92,045,312` B) |
| 3. Cross-Language Parity & Fuzz Harness | `python3 -m experiments.voice_vowel_bench.verify_js_python_parity` | **4 / 4 PASS** | `17.66 s` | `111.48 MB` (`116,899,840` B) |

---

## 4. Reproducible Verification Commands

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/voice-vowel-js
export XDG_CACHE_HOME=/Volumes/bujji1/delete_me_qxlsz/mirrxor/cache
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
export PYTHONPYCACHEPREFIX="$TMPDIR/pycache"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
mkdir -p "$TMPDIR"

python3 -m unittest discover -s experiments/voice_vowel_bench -t . -v
node --test --test-concurrency=1 experiments/voice_vowel_bench/js/vowel_contract.test.mjs
python3 -m experiments.voice_vowel_bench.verify_js_python_parity
rm -rf "$TMPDIR"
```

---

## 5. Privacy & Scope Confirmation

- **Acoustic-only, non-reconstructible:** Only the locked 6 window-level summary scalars (`f0_median_hz`, `cpps_db`, `hnr_db`, `jitter_local_pct`, `shimmer_local_pct`, `spectral_tilt_db_oct`) quantized to `36.2201` bits/payload (`0.6037` bits/s under 60 s `WindowGate`) can ever pass `checkPayload` / `exportPayload`.
- **Within-person baseline only:** `scoreVocalLoad` strictly requires a fitted personal baseline (`fitPersonalBaseline`) and refuses to emit uncalibrated cross-person diagnostic labels.
- **Zero microphone / zero app edits:** Microphone permissions remain OFF; `vowel_contract.mjs` operates exclusively on offline in-memory `Float32Array`/`Float64Array` synthetic waveforms and contains zero `getUserMedia`, WebAudio, network, ASR, or Node-specific APIs.
