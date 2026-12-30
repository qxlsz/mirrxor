# MirrXor Cross-Device Reproducibility & Parity Verifier (Preregistration Lock)

> **Phase 1 Preregistration Lock** — This document locks the exact target commits, staging methodology, canonical fixture matrix, and pass/fail criteria **before** any verifier code is written or executed.

## 1. Mission & Scope

MirrXor executes its core signal-processing and capture-preflight contracts across two local runtimes:

- **macOS Python / Swift path** (`bench/`, `macpulse/`, `experiments/`, `mac_app/`)
- **Browser zero-dependency ESM JavaScript path** (`webapp/public/`)

This verifier (`experiments/cross_device_parity/`) provides a single, deterministic, zero-dependency (pure Python 3 stdlib + Node.js built-ins only) side-by-side runner that stages read-only copies of the pinned sprint artifacts directly from local git history into `$TMPDIR` via `git show <sha>:<path>`, executes Python and Node ESM on identical canonical fixture vectors, and emits a machine-readable `scorecard.json` plus a human-readable `SCORECARD.md`.

Production directories (`webapp/`, `mac_app/`, `bench/`, `macpulse/`) are **never** mutated or duplicated in git.

---

## 2. Pinned Cross-Device Subsystems (5 Contracts)

| ID | Subsystem | Pinned Commit(s) | Python Target (Staged / Verified) | Browser ESM JS Target (Staged via `git show`) |
| --- | --- | --- | --- | --- |
| **S1** | `0.015 bppf` Compression & Capture Guard | `057334f` (`origin/qxlsz/sprint-bppf-guard-integration`) | `057334f:bench/compression_guard.py` (`evaluate_vector`, `evaluate_stream`, `validate_mediarecorder_config`, `validate_avassetwriter_config`, `compute_bppf`) + `057334f:bench/fixtures/compression_guard_vectors.json` | `057334f:webapp/public/compression_guard.mjs` (`evaluateVector`, `evaluateStream`, `validateMediaRecorderConfig`, `validateAVAssetWriterConfig`, `computeBppf`) |
| **S2** | Stage-2 LED PWM Flicker Veto (V1–V4) | Python `923f375` (`origin/qxlsz/sprint-led-flicker-veto-proto`) vs JS `04c2803` (`origin/qxlsz/sprint-web-flicker-veto`) | `923f375:experiments/flicker_veto/{dsp.py,simulator.py,veto.py}` (`prepare_window_evaluations`, `apply_veto_config`, `UNIFIED_FLOOR_CONFIG` parameters matching `04c2803:webapp/test/check_flicker_parity.py`) | `04c2803:webapp/public/flicker_veto.mjs` (`evaluateWindowVeto`, `UNIFIED_FLOOR_CONFIG`) |
| **S3** | Fairness-Calibrated Screen-Glow & Low-CRI Gate (CG1–CG6) | `48cfdd6` (`origin/qxlsz/sprint-screen-glow-js-parity`) | `48cfdd6:experiments/screen_glow_gate/{dsp.py,gates.py,scenarios.py}` (`evaluate_cg_calibrated`, `evaluate_cg_verbatim`, `extract_observables`, plus fail-closed input validation contract) | `48cfdd6:experiments/screen_glow_gate/cg_gate.mjs` (`evaluateCaptureGates` under both `calibrated` and `verbatim` policies) |
| **S4** | `detectAwbStep` Parity Guard (`awb_coherent_v2_dual`) | JS `cc08cc9` (`origin/qxlsz/sprint-web-awb-parity-fix`) vs Python `19f8449` (`origin/main` `macpulse/features.py`) & `48cfdd6` (`experiments/screen_glow_gate/dsp.py`) | Pure-stdlib Python `detect_awb_step` & intermediate metrics (`sigma`, `w=6` / `w=10` ramp-cancelled steps, `w=3` edge steps) cross-checked against staged `48cfdd6:experiments/screen_glow_gate/dsp.py::detect_awb_step` and constants parsed from `19f8449:macpulse/features.py` (zero NumPy dependency) | `cc08cc9:webapp/public/model_runtime.mjs` (`detectAwbStep`, `computeAwbStepMetrics`) |
| **S5** | Web Bluetooth `0x180D` HR, RR-HRV & Correlation Engine | `19f8449` (`origin/main`) | Pure-stdlib Python 3 specification oracle matching Bluetooth SIG HRS 1.0 `0x2A37`/`0x2A38` framing, Malik (1996) + Lipponen & Tarvainen (2019) artifact-filtered RR-HRV, and inclusive-boundary closest-midpoint wearable correlation (`parseHealth` & `correlate`) | `19f8449:webapp/public/ble_hr_parser.mjs`, `19f8449:webapp/public/rr_hrv_engine.mjs`, `19f8449:webapp/public/correlation.js` |

### Read-Only Staging Protocol (`$TMPDIR`)

At runtime, `run_parity.py` creates an isolated ephemeral staging tree inside `$TMPDIR` (defaulting to `/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/cross-device-parity`, never `/tmp`):

1. Extracts every pinned Python and JS file listed above using `git show <commit>:<path>` into `<staging>/py/...` and `<staging>/js/...` (with a minimal `{"type":"module"}` `package.json` in `<staging>/js/` so `correlation.js` loads cleanly as ESM).
2. Verifies SHA-256 hashes of every staged artifact and records them in `scorecard.json` for full provenance.
3. Generates deterministic canonical fixture bundles inside `<staging>/fixtures/` (using explicit JSON sentinels `{"__nonfinite__": "NaN" | "Inf" | "-Inf"}` so exact IEEE-754 non-finite edge cases cross the Python–Node IPC boundary identically).
4. Executes Python evaluations single-threaded, then invokes a single-threaded `node node_runner.mjs` process (never overlapping heavy processes).
5. Always deletes the ephemeral run staging directory in a `finally:` block so zero temporary artifacts remain on disk.

---

## 3. Canonical Fixture Matrix (280 Deterministic Vectors)

All synthetic fixtures use explicit fixed seeds and deterministic math (pure Python stdlib `random.Random(seed)` / `hashlib.sha256` / analytic trig), guaranteeing byte-identical fixture generation across runs.

| Subsystem | Total Vectors | Breakdown |
| --- | ---: | --- |
| **S1 · Compression Guard (`0.015 bppf`)** | **54** | 30 upstream locked preregistered vectors (`V01`–`V30`, H.264/H.265/VP9/VP8/AV1/ProRes/MRXR streams, MediaRecorder, AVAssetWriter) + 12 CRF/bppf boundary sweeps (`0.015`, `0.050`, `0.080`, `0.100`, `0.150`, `0.500`, `0.700` bppf across 480p/720p/1080p/4K and 15/24/30/60 fps) + 12 adversarial/edge cases (`NaN`, `+Inf`, `-Inf`, `0`/negative bitrate & fps, sub-120px dims, excessive frame gap, missing/unknown codec) |
| **S2 · LED PWM Flicker Veto (V1–V4)** | **46** | 36 preregistered rolling-shutter/KSF/VFR/clean windows (all 18 scenarios `F01`–`F10`, `M01`–`M03`, `C01`–`C05` × 2 seeds `1000`, `5000`) + 6 Fitzpatrick I–VI skin-reflectance & low-SNR boundary windows + 4 adversarial/edge windows (flat zero-variance trace, all-BG-unavailable hygiene fail, VFR danger-band boundary jitter, clipped/saturated background patches) |
| **S3 · Screen-Glow & Low-CRI Gate (CG1–CG6)** | **68** *(136 policy evals)* | 60 preregistered scenario windows (all 20 scenarios `A01`–`A11`, `C01`–`C09` × 3 deterministic seeds `0`, `1`, `2` spanning Fitzpatrick I–II, III–IV, V–VI across daylight, XDR KSF-631, tungsten 2700K, low-CRI LED, colored glow, specular glare, unilateral shadow, dark room) + 8 adversarial/malformed fail-closed cases (`NaN` in ROI, `+Inf` in BG, `-Inf` in `fClip`, non-finite/non-positive `fps`, zero-length, short `< 48` frames, mismatched channel length, flat/saturated `0`/`255` rails), each verified under **both** `calibrated` and `verbatim` policies |
| **S4 · `detectAwbStep` Parity Guard** | **52** | 16 clean & physiological windows (Fitzpatrick I–VI static skin tones, 48–165 BPM rPPG + respiration, smooth linear/sinusoidal illumination ramps exercising ramp cancellation) + 16 AWB/AE step triggers (`w=6`, `w=10`, edge `w=3` left/right, 3-of-3 & 2-of-3 positive/negative coherent steps across `ln(R/G)`, `ln(B/G)`, `ln(R/B)`, `ln(G)`, near-threshold noise-adaptive steps) + 8 non-triggering distractors (1-of-3 ROI glitch, opposing-sign ROI changes, sub-threshold jitter, short `< 6` frame window) + 12 adversarial fail-closed cases (`NaN`, `+Inf`, `-Inf` at start/mid/end, zero/negative clamped RGB `<= 1.0`, empty/malformed/ragged shapes) |
| **S5 · BLE `0x180D` HR, RR-HRV & Correlation** | **60** | 20 BLE `0x2A37`/`0x2A38` GATT packet & adapter vectors (uint8/uint16 HR, contact bits `00`/`01`/`10`/`11`, energy expended, single/multi RR `1/1024 s` ticks, reserved flags, PII-free `normalizeBleSource`, 6-tuple/4-tuple/sample adaptation, fail-closed malformed/truncated/odd-RR/trailing-bytes errors) + 24 RR-HRV engine vectors (`computeHrvFromRr`, `computeHrvFromBleTicks`, `BleRrHrvSession`: 60s/120s/300s clean sinus+RSA, Malik rel, Lipponen-Tarvainen `mRR`/`dRR`, pairwise Malik, missed beats, `> 5000 ms` gap estimation, empty-RR `contactOk=false` contiguity break, fail-closed `< 60s` / `> 10%` artifact / `< 25` pairs / empty / `NaN` / `Inf` / negative RR) + 16 wearable `parseHealth` & `correlate` vectors (Apple XML, Health Connect JSON, quoted/headerless CSV, timezone offsets, inclusive boundary clipping, closest-midpoint 20s window matching, dedup, cadence median, `> 1000 ms` clock-drift rejection, invalid/empty inputs) |
| **TOTAL** | **280** *(348 evals)* | Exceeds preregistered floor of `>= 250` deterministic vectors |

---

## 4. Locked Pass / Fail Criteria

The verifier passes **if and only if** all four preregistered criteria hold simultaneously:

- **C1 — 100.0% Decision Agreement:** Exact discrete parity (`100.0%`, `0` mismatches) across every cross-language subsystem: verdicts, rejection/warning codes, veto reasons, `bpm` / `pos_bpm`, `accepted`, `adaptiveMode`, `droppedForehead`, `uxAdvisories`, `invalidInput`, `awb_step` boolean trigger, BLE error codes, HRV `status` / `valid` / `windowTier` / `abstentionReasons` / artifact counts, and correlation match counts & fail-closed rejections.
- **C2 — `<= 1e-6` Numerical Parity:** Maximum absolute scalar difference `<= 1e-6` across every compared finite floating-point observable across all 5 subsystems (and exact `NaN`/`null`/`None` agreement with zero unexpected `NaN`/crash drift on adversarial inputs).
- **C3 — Deterministic Idempotence:** Two sequential runs of `run_parity.py` produce **byte-identical** `scorecard.json` outputs (achieved by keeping the deterministic scorecard free of wall-clock timestamps and runtime-variance telemetry; execution wall-time and RSS benchmarks are emitted separately to stdout / verification logs and recorded cleanly outside the hashed deterministic body or in `SCORECARD.md` only).
- **C4 — Resource & Latency Budget:** Single-threaded execution (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`) completes in **`< 20 s`** wall time total with peak RSS **`< 180 MB`** (verified via `/usr/bin/time -l`).

---

## 5. Planned Deliverables (Phase 2)

- `experiments/cross_device_parity/run_parity.py` — Pure-stdlib orchestrator, git-show stager, deterministic fixture generator, Python evaluators & S5 oracle, comparator, and `scorecard.json` / `SCORECARD.md` writer.
- `experiments/cross_device_parity/node_runner.mjs` — Pure Node built-in ESM evaluator consuming staged JS modules and fixture bundles.
- `experiments/cross_device_parity/test_cross_device_parity.py` — Pure-stdlib `unittest` suite verifying staging hygiene, vector counts (`>= 250`), C1–C4 gates, and deterministic idempotence.
- `experiments/cross_device_parity/scorecard.json` & `experiments/cross_device_parity/SCORECARD.md` — Generated cross-device reproducibility scorecard.
