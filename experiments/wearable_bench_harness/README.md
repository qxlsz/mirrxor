# Wearable Bench Harness (`experiments/wearable_bench_harness/`)

> **Status:** Phase 1 Preregistration Lock (written & committed before implementation code)
> **Base Commit:** `462a672` (`origin/main`) · **Branch:** `qxlsz/sprint-wearable-bench-harness`
> **Reference Commits (Read-Only):**
> - `origin/main` (`462a672`): `webapp/lib/shortcut.mjs`, `webapp/public/watch.js`, `webapp/public/ble_hr_parser.mjs`, `webapp/public/rr_hrv_engine.mjs`, `bench/` (`change-gates`, `fairness-gates`, `compression-check`, `e36c690` R1–R3 guards)
> - `origin/qxlsz/sprint-lag-align-v3` (`29b4a37`): Lag-alignment v3 (`experiments/support/lag_alignment/{alignment.py,spectral.py}`, 20/20 audit attacks cleared)
> - `origin/qxlsz/sprint-watch-stream-playbook` (`cd2d115`): `docs/watch-streaming-master-playbook.md` (45-minute physical device bench protocol)

---

## 1. Mission & Strict Scope Boundaries

This harness provides a **single turnkey offline & synthetic multi-device bench replay runner** that ingests raw multi-source session artifacts (Apple Watch Shortcut JSON + BLE `0x180D`/`0x2A37` binary/JSON packet stream + Mac/Web camera window stream + capture metadata + optional cohort `mirrxor-bench/1` JSONL) and runs four fail-closed readiness stages:

1. **Clock-Skew & Packet Integrity Gate (`<= 5 s`)** — Validates Apple Watch Shortcut payloads (`webapp/lib/shortcut.mjs` rules) and enforces `|serverNowMs - phoneNowMs| <= 5000 ms`, while decoding raw BLE `0x2A37` GATT packets and computing Malik + Lipponen–Tarvainen artifact-filtered HRV by invoking `webapp/public/ble_hr_parser.mjs` and `webapp/public/rr_hrv_engine.mjs` **read-only** via a zero-dependency Node bridge using `$TMPDIR` JSON files (never interactive stdio pipes).
2. **Compression & Capture Preflight Gate (`python3 -m bench compression-check --strict`)** — Evaluates capture codec/bitrate/bppf/CRF/FPS metadata directly via `bench/` on `origin/main` (`462a672`). Any `reject` verdict (e.g., CRF 28 or `< 0.015 bppf`) fails closed immediately.
3. **`ref_source`-Aware Lag-Alignment v3 Pairing** — Runs a pure-stdlib self-contained Lag-v3 pairing & 3-segment spectral consistency engine matching `29b4a37` locked math & constants, honoring explicit `ref_source` provenance:
   - `apple_watch_workout` -> `tau_hat = 7.0 s` minimax prior (or calibrated `tau_bench_cal`), 3-segment spectral & coherence gate (`seg_spread <= 2.5 BPM`, `seg_to_full <= 3.0 BPM`, `C_3 >= 0.78`, `C_12 >= 0.72`, `C_4 >= 0.80`, `local_peak_to_bg >= 25.0`, `amp_ratio_4q >= 0.40`), Hann-kernel quadrature (`>= 3` samples, `>= 0.75` mass, `<= 8 s` internal gap), and Watch OLS slope/range/step/residual guard.
   - `ble_chest_strap` -> `tau_hat = 0.0 s`, 5 s mean-grouped reference guard (`STRAP_BIN_S = 5.0 s`) to preserve resting RSA/HRV yield while blocking real HR ramps.
   - `unknown` -> strictest conservative abstention (`seg_spread <= 1.0 BPM`, pre-window 20 s stationarity required, tightened reference slope/range/step/residual bounds).
   - **Dual-Reference Provenance Separation:** When both `apple_watch_workout` and `ble_chest_strap` are present, each source is paired independently (never blended) and cross-device overlap delta statistics are reported separately.
4. **Unified `bench` `change-gates` & `fairness-gates` Evaluation** — Invokes `python3 -m bench validate`, `python3 -m bench change-gates`, and `python3 -m bench fairness-gates` read-only from `origin/main` (`462a672`) on cohort `mirrxor-bench/1` window bundles, surfacing `e36c690` R1–R3 diagnostics (`people_not_scored`, `test_windows_without_reference`, `people_without_calibration`) without echoing PII/person IDs.

**Hard Scope & Safety Rules:**
- **Zero edits outside `experiments/wearable_bench_harness/`.** `webapp/`, `bench/`, `mac_app/`, and `watch_reference/` are strictly read-only.
- **Pure Python stdlib + zero-dep Node ESM** (`node >= 20`, Python `>= 3.9`), strictly single-threaded (`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`).
- **No physical hardware or participant data:** Never opens a camera, Bluetooth adapter, or `.private/` file.
- **External caches only:** All temporary bridge files live under `$TMPDIR` (`/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/wearable-bench-harness`) and are cleaned up on exit.

---

## 2. Locked Session Bundle Schema & CLI

### 2.1 Session Directory Layout (`<session_dir>/`)

A session bundle directory contains `session_manifest.json` plus any subset of the source artifacts it declares:

```text
<session_dir>/
├── session_manifest.json      # Required: session ID, clock metadata, capture_spec, declared sources
├── camera_windows.jsonl       # Optional if camera_trace.json provided: pre-extracted Lag-v3 window records
├── camera_trace.json          # Optional: raw 30 Hz synthetic pulse waveform evaluated via Lag-v3 FFT
├── watch_shortcut.json        # Optional: Apple Watch Shortcut payload (webapp/lib/shortcut.mjs contract)
├── ble_packets.json           # Optional: BLE 0x180D / 0x2A37 notification stream (hex/byte payloads + endMs)
└── bench_windows.jsonl        # Optional: mirrxor-bench/1 cohort window JSONL for change-gates & fairness-gates
```

#### `session_manifest.json`
```json
{
  "schema": "mirrxor-wearable-bench-session/1",
  "session_id": "S01_clean_mac_apple_watch_workout",
  "description": "Human-readable scenario description",
  "platform": "mac_native",
  "session_start_epoch_ms": 1767040000000,
  "capture_spec": {
    "kind": "stream",
    "input": {
      "codec": "mrxr_v1",
      "width": 640,
      "height": 480,
      "fps": 30,
      "mrxr_profile": "A"
    }
  },
  "sources": {
    "watch_shortcut": {
      "path": "watch_shortcut.json",
      "ref_source": "apple_watch_workout",
      "tau_mode": "prior_7p0",
      "tau_bench_cal_s": 7.0
    },
    "ble_hr": {
      "path": "ble_packets.json",
      "ref_source": "ble_chest_strap",
      "device_name": "Polar H10"
    }
  },
  "camera": {
    "trace_path": "camera_trace.json",
    "windows_path": "camera_windows.jsonl",
    "window_step_s": 5.0
  },
  "bench_cohort": {
    "windows_path": "bench_windows.jsonl",
    "run_change_gates": true,
    "run_fairness_gates": true,
    "tier": "tier1",
    "condition": "original",
    "tier2_condition": null,
    "min_people": 10,
    "min_group_people": 5,
    "resamples": 40,
    "seed": 42
  }
}
```

#### `watch_shortcut.json`
Follows `webapp/lib/shortcut.mjs` (`payload()` + `classifyClockSkew()`):
```json
{
  "serverNowMs": 1767040180000,
  "phoneTime": "2025-12-29T20:29:38.800Z",
  "samples": [
    {
      "start": "2025-12-29T20:26:40.000Z",
      "end": "2025-12-29T20:26:45.000Z",
      "bpm": 72.0,
      "unit": "bpm",
      "source": "Apple Watch"
    }
  ],
  "oxygen": []
}
```
- Accepts either structured JSON object rows, 4/5-element arrays, or pipe-delimited text lines (including `PHONE_TIME|<iso>` header line), matching `webapp/lib/shortcut.mjs`.
- Enforces: `|serverNowMs - phoneNowMs| <= 5000 ms`, valid ISO-8601/integer timestamps, `start <= end`, monotonic non-decreasing sample `end` timestamps (out-of-order timestamps fail closed), `25 <= bpm <= 250`, non-empty sanitized source string (`<= 128` chars, no control chars), and `1 <= len(samples) <= 500`.

#### `ble_packets.json`
```json
{
  "deviceName": "Polar H10 9A1B2C",
  "packets": [
    {
      "endMs": 1767040001000,
      "hex": "16483403"
    }
  ]
}
```
- Each packet specifies `endMs` (finite epoch ms, strictly monotonic non-decreasing across the stream; backwards timestamps fail closed) and either `hex` (even-length hex string) or `bytes` (array of integers `0..255`).
- Decoded in Node directly through `webapp/public/ble_hr_parser.mjs` (`parseHeartRateMeasurement`, `toCorrelationRecord`, `toWearableTuple`, `getHrGatingReason`, `normalizeBleSource`) and `webapp/public/rr_hrv_engine.mjs` (`computeHrvFromRr`).

#### `camera_trace.json` / `camera_windows.jsonl`
- `camera_trace.json`: `{ "fs_hz": 30.0, "start_epoch_ms": <int>, "signal": [<float>...], "window_starts_s": [<float>...], "true_hr_bpm": [<float>...] }` (optional `true_hr_bpm` for synthetic accuracy audit; Lag-v3 spectral analyzer computes 20 s windows, 3-segment spread, local peak-to-background, `C_3`, `C_12`, `C_4`, `amp_ratio_4q`, and pre-window stationarity directly from `signal`).
- `camera_windows.jsonl`: One JSON object per 20 s camera window containing pre-computed `CameraWindowEstimate` fields when replaying already-extracted camera logs.

### 2.2 Locked CLI Contract

```sh
# Evaluate one session bundle and emit JSON + Markdown Device Bench Readiness Report
python3 -m experiments.wearable_bench_harness evaluate <session_dir> \
    [--out-json <path>] [--out-md <path>] [--format markdown|json]

# Generate all 8 locked synthetic E2E session bundles into <out_dir>
python3 -m experiments.wearable_bench_harness generate-fixtures <out_dir>

# Run all 8 synthetic E2E scenarios (optionally verifying byte-identical determinism across 2 runs)
python3 -m experiments.wearable_bench_harness run-suite \
    [--out-dir <path>] [--scenarios all|<csv>] [--determinism-check]
```

Exit codes:
- `evaluate`: `0` on `GO`, `2` on `FAIL-CLOSED` (unless `--allow-fail-closed` is passed for inspection), `1` on usage/IO error.
- `run-suite`: `0` iff **100% of requested scenarios match their expected preregistered outcome** (and determinism check passes when requested); `2` otherwise.

---

## 3. Locked 8 Synthetic End-to-End Device-Bench Scenarios

Every scenario runs through the full harness pipeline (packet/clock validation -> Node BLE parser bridge where applicable -> `bench compression-check` -> `ref_source`-aware Lag-v3 pairing -> `bench change-gates` & `fairness-gates` where cohort provided -> deterministic JSON + Markdown report).

| # | Scenario ID | Setup & Injected Conditions | Expected Readiness Verdict | Locked Pass Assertions |
|---|---|---|---|---|
| 1 | `S01_clean_mac_apple_watch_workout` | Mac raw capture (`mrxr_v1` Profile A, 30 fps) + Apple Watch Workout Shortcut (~5 s cadence, true optical lag `7.0 s`, steady pulse ~72 BPM, phone clock skew `+1.2 s`) | **GO** | `clock_skew_status == "ok"` (`+1200 ms`), compression `pass`, `ref_source == "apple_watch_workout"`, pair acceptance `>= 80%`, MAE `< 1.0 BPM`, `wrong_accept_count == 0` (`> 2 BPM`). |
| 2 | `S02_clean_web_chrome_ble_strap_hrv` | Web Chrome high-bitrate capture (`h264`, 1280x720, 30 fps, `6.0 Mbps`, `0.217 bppf`) + BLE `0x180D` Polar H10 chest strap (~1 Hz `0x2A37` packets with exact 1/1024 s RR ticks, resting RSA ~65 BPM + 2 injected ectopic beats) | **GO** | Node bridge parses 100% of packets, `ble_hr:polar_h10` PII-free tag, `rr_hrv_engine.mjs` rejects ectopic beats (`artifactCount >= 2`, `status == "ok"`, `artifactFraction <= 0.10`), `ble_chest_strap` 5 s mean-grouped Lag-v3 guard achieves `>= 90%` acceptance, MAE `< 0.5 BPM`, `wrong_accept_count == 0`. |
| 3 | `S03_clock_skew_violation` | Clean Mac capture + Apple Watch Shortcut payload whose `phoneTime` is skewed `+7.5 s` (`7500 ms > 5000 ms` gate) | **FAIL-CLOSED** | `clock_skew_status == "warn_skew"` (`7500 ms`), stage 1 blocks session, **0 paired windows emitted**, report includes plain-English Set Automatically remediation. |
| 4 | `S04_guided_breathing_watch_dip` | Clean Mac capture + Apple Watch Workout during guided breathing (12 s sinusoidal HR dip `±8 BPM` around 70 BPM, true Watch lag `7.0 s`) | **FAIL-CLOSED** (no usable steady pairs) | Lag-v3 3-segment gate + Watch ref guard blocks dip mis-pairing: **`wrong_accept_count == 0` (`0.0%` wrong accepts `> 2 BPM`)**, rejected windows cite `camera_tight_2p5_reject` or `ref_slope_burst_reject`. |
| 5 | `S05_overcompressed_crf28_capture` | H.264 capture at CRF 28 & `250 kbps` (`1280x720 @ 30 fps` -> `0.00904 bppf < 0.015 bppf` hard reject floor) + clean Apple Watch Shortcut | **FAIL-CLOSED** | `bench compression-check --strict` exits `2` with `verdict == "reject"` (`heavy_compression` + `crf_exceeds_reject_limit`), **0 paired windows emitted**. |
| 6 | `S06_dual_ref_watch_vs_ble_strap` | Clean Mac capture + simultaneous Apple Watch Workout (`tau = 7.5 s`, ~5 s cadence) AND BLE `0x180D` Polar H10 chest strap (`tau = 0.0 s`, 1 Hz) | **GO** | Both sources paired independently with strict `ref_source` provenance separation (`apple_watch_workout` vs `ble_chest_strap`), both MAE `< 1.0 BPM`, `wrong_accept_count == 0`, cross-device overlap comparison block emitted (`overlap_windows >= 10`, `cross_device_mae_bpm < 1.5`). |
| 7 | `S07_uncalibrated_dark_skin_missing_ref_cohort` | Clean capture + multi-participant `mirrxor-bench/1` cohort with 10 uncalibrated dark-skin (`V-VI`/`D`) people and missing references fed into `bench change-gates` & `bench fairness-gates` | **FAIL-CLOSED** | `bench validate` passes; `change-gates` reports `arms["arm@60s"].evaluable.people_not_scored == 10` and `test_windows_without_reference > 0`; `fairness-gates` reports `arms["arm@60s"].people_without_calibration == 10`; `e36c690` R1–R3 guards fire cleanly with zero person IDs leaked in diagnostics. |
| 8 | `S08_malformed_shortcut_and_ble_packets` | Truncated BLE `0x2A37` packet (16-bit HR flag on 2-byte payload + odd RR bytes) AND malformed/out-of-order Watch Shortcut payload (reversed sample timestamps + invalid BPM `320`) | **FAIL-CLOSED** | Both parsers fail closed with structured error codes (`ERR_TRUNCATED_HR16` / `ERR_ODD_RR_BYTES` + Shortcut schema/order errors), **0 paired windows emitted**, plain-English diagnostics reported for both sources. |

---

## 4. Locked Verification Gates (Success Criteria)

All six verification gates below are locked prior to implementation:

| Gate ID | Requirement | Target |
|---|---|---|
| **G-E2E** | End-to-end synthetic scenario suite (`S01`–`S08`) | **8 / 8 (100%) PASS** |
| **G-DET** | Determinism across two sequential full-suite runs | **Byte-identical JSON** (`sha256` equality) |
| **G-UNIT** | Unit test suite (`experiments/wearable_bench_harness/test_harness.py`) | **`>= 12` tests, 100% PASS** |
| **G-PERF** | Single-threaded full-suite wall time & peak memory (`/usr/bin/time -l`) | **`< 15.0 s` wall time**, **`< 180 MB` peak RSS** |
| **G-SCOPE** | Repository cleanliness & cache hygiene | **0 edits outside `experiments/wearable_bench_harness/`**, 0 touches to `/tmp` or `~/.cache`, `$TMPDIR` deleted on exit |
| **G-GIT** | Git author & committer attribution | Every commit has both Author and Committer = `qxlsz <qxlsz@users.noreply.github.com>` |

---

## 5. Planned Module Layout (Phase 2)

```text
experiments/wearable_bench_harness/
├── README.md                  # This preregistration lock
├── __init__.py                # Package exports & version constants
├── __main__.py                # CLI entry point (evaluate, generate-fixtures, run-suite)
├── shortcut_validator.py      # Watch Shortcut parser & <=5 s clock-skew validator
├── ble_bridge.mjs             # Zero-dep Node ESM bridge -> webapp/public/{ble_hr_parser,rr_hrv_engine}.mjs
├── ble_validator.py           # Subprocess wrapper over ble_bridge.mjs via $TMPDIR JSON files
├── lag_v3.py                  # Pure-stdlib Lag-v3 spectral & ref_source-aware pairing engine (29b4a37 math)
├── bench_runner.py            # Read-only invoker for python3 -m bench {compression-check,validate,change-gates,fairness-gates}
├── orchestrator.py            # End-to-end 4-stage session evaluator & dual-reference comparator
├── report.py                  # Deterministic JSON + Markdown Device Bench Readiness Report renderer
├── synthetic_sessions.py      # Deterministic generator for all 8 locked E2E synthetic scenarios
├── test_harness.py            # >= 12 unit & integration tests
├── SAMPLE_BENCH_REPORT.md     # Generated sample readiness report (Phase 2)
└── RESULTS.md                 # Final verification log, timings, RSS, determinism SHA-256 (Phase 2)
```
