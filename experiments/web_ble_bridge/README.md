# Unified Web Bluetooth `0x180D` HR + RR-HRV Browser Controller — Preregistration Lock

> **Status:** Preregistered BEFORE implementation (research-value-loop lock).  
> **Scope:** Isolated prototype under `experiments/web_ble_bridge/` only. Zero edits to `webapp/` production files.  
> **Base:** `origin/main` (`adadbb6`).  
> **Unites verified GO prototypes:**
> - `origin/qxlsz/sprint-web-bluetooth-hr` (`ec29ba9`, 25/25 tests, **GO**) — Bluetooth SIG `0x180D` / `0x2A37` parser, RR `1/1024 s` decoder, reconnect-safe client, Safari fallback detector, `mirrxor.com` correlation adapter.
> - `origin/qxlsz/sprint-ble-rr-hrv` (`061e240`, 29/29 tests, **GO**) — Pure-JS Malik (1996) + Lipponen & Tarvainen (2019) ectopic/missed-beat artifact filter, strict contiguous-pair RMSSD, unbiased SDNN, `BleRrHrvSession`, fail-closed `>= 60 s` & `<= 10%` artifact abstention gates.

---

## 1. Objective & Architecture

Deliver one cohesive, zero-dependency pure-ES-module browser session controller (`experiments/web_ble_bridge/`) ready for drop-in wiring into `mirrxor.com`:

1. **`ble_hr_parser.mjs`** — Verified Bluetooth SIG `0x180D` / `0x2A37` / `0x2A38` binary parser, exact float64 `1/1024 s` RR decoder (`raw * 1000 / 1024`), PII-free `normalizeBleSource()`, graceful `detectWebBluetoothSupport()` / `probeBluetoothAvailability()`, canonical 6-tuple `toCorrelationRecord()`, `mirrxor.com` 4-tuple `toWearableTuple()`, `toCorrelationSample()`, and low-level `createBleHrClient()`.
2. **`rr_hrv_engine.mjs`** — Verified artifact-filtered RR-HRV engine (`computeHrvFromRr`, `computeHrvFromBleTicks`, `BleRrHrvSession`) with contact-loss contiguity break protection for brief (`<= 5 s`) empty-RR strap-off packets while preserving 100% parity with all 29 verified HRV gates.
3. **`ble_session_controller.mjs`** — Unified browser session controller (`createBleHrHrvController`) coordinating:
   - Least-privilege `navigator.bluetooth.requestDevice({ filters: [{ services: [0x180D] }] })` (never `acceptAllDevices: true`).
   - GATT connect, optional non-fatal `0x2A38` Body Sensor Location read, `0x2A37` notification subscription.
   - Bounded exponential-backoff auto-reconnect with strict listener hygiene (zero duplicate `characteristicvaluechanged` or `gattserverdisconnected` listeners across reconnects; immediate timer cancellation and listener teardown on `disconnect()`, `destroy()`, or `pagehide`).
   - Sensor-contact dropout gating (`contactOk === false` or `bpm <= 0 || bpm > 300` excluded from live HR correlation tuples and flagged as `gated: true`).
   - Graceful Safari / iOS / Firefox / insecure-HTTP / unavailable-adapter detection without throwing.
   - Real-time `[start, end, bpm, source]` tuple emission matching `mirrxor.com`'s `webapp/public/wearables.js` `compareWatch(rows)` contract AND `{ timestampMs, startMs, endMs, bpm, rrMs, contactOk, source }` sample emission matching `webapp/public/correlation.js` `correlate()`.
   - Continuous bounded-memory (`1800000 ms` / 30 min cap) feeding of decoded `1/1024 s` RR intervals and contact-status packets into `BleRrHrvSession`, emitting fail-closed `RMSSD`, `lnRMSSD`, and `SDNN` strictly when `>= 60.0 s` clean beats, `<= 10.0%` effective artifact fraction, and `>= 25` contiguous clean pairs accumulate (strictly `null` primary metrics otherwise).
4. **`mock_ble_gatt.mjs`** — Deterministic offline Web Bluetooth GATT device simulator, binary `0x2A37` packet encoder, listener-leak auditor, and virtual timer/clock driver.
5. **`ble_session_controller.test.mjs`** — End-to-end deterministic test suite covering the full unified pipeline, adversarial failure modes, parser/HRV regression checks, live correlation against read-only `webapp/public/correlation.js`, and resource cap verification.

---

## 2. Locked Contracts & Invariants

### A. Live HR Wearable Correlation Contract
- **4-tuple stream (`wearableTuple` / `getWearableTuples()`):**
  ```ts
  type WearableHrTuple = [start: number, end: number, bpm: number, source: string];
  ```
  Matches `webapp/public/wearables.js` `compareWatch(rows)` directly:
  - `Number.isFinite(start) && Number.isFinite(end) && start <= end`
  - `bpm > 0 && bpm <= 300`
  - `source` is PII-free normalized tag (`ble_hr:polar_h10`, `ble_hr:garmin`, `ble_hr:wahoo_tickr`, `ble_hr:coospo`, `ble_hr:polar_verity_sense`, `ble_hr:generic`) with serial numbers and personal names stripped.
  - Dropped/gated whenever `contactOk === false` or `bpm <= 0 || bpm > 300`.
- **Correlation sample stream (`correlationSample` / `getCorrelationSamples()`):**
  Matches `webapp/public/correlation.js` `correlate({ start, end, windows }, samples, profile)` directly without modifying `webapp/`.

### B. Fail-Closed RR-HRV Contract
- Primary HRV outputs (`rmssdMs`, `lnRmssd`, `sdnnMs`, `meanNnMs`, `meanHrBpm`) MUST be strictly `null` (`status: "abstain"`, `valid: false`) until ALL locked gates hold simultaneously:
  1. `cleanDurationMs >= 60000` (`>= 60.0 s` clean NN intervals)
  2. `artifactFraction <= 0.10` (`<= 10.0%` including estimated BLE outage gap beats)
  3. `contiguousPairCount >= 25` (strictly contiguous clean NN pairs; never bridging across rejected beats, contact loss, or `> 5000 ms` BLE outage gaps)
- Window tiers follow Shaffer & Ginsberg (2017): `insufficient` (`< 60 s`), `ultra_short_60s` (`60–119.9 s`), `short_120s` (`120–299.9 s`), `standard_300s` (`>= 300 s`).

### C. Transport Lifecycle & Privacy Invariants
- Zero network transmission, zero third-party packages, zero CSP relaxations.
- Bounded 30-minute (`1800000 ms`) in-memory retention cap for both HR tuples and HRV records.
- `disconnect({ clearData: true })`, `clear()`, and `destroy()` immediately purge retained data and detach all DOM/GATT listeners (`0` active listeners, `0` pending timers).

---

## 3. Preregistered E2E Test Matrix & Quantitative GO/NO-GO Gates

| Gate ID | Scenario | Locked Pass Criterion |
|---|---|---|
| **G1 — Browser Fallback & Least-Privilege Filter** | Safari macOS, iOS Safari, Firefox, insecure HTTP, unavailable adapter, Chrome/Edge HTTPS, user chooser cancel (`NotFoundError`) | `100%` graceful structured responses (`0` uncaught exceptions); `requestDevice` strictly uses `{ filters: [{ services: [0x180d] }] }` and never `acceptAllDevices` |
| **G2 — Live HR + `mirrxor.com` Correlation Parity** | 90 s synthetic 1 Hz Polar H10 stream (`0x2A37` binary packets + `0x2A38` `"chest"`) correlated against synthetic 20 s camera windows via read-only `webapp/public/correlation.js` `correlate()` (both `getCorrelationSamples()` and `getWearableTuples()` paths) | `100%` valid 4-tuples `[start, end, bpm, source]` with PII stripped; mean `|camera - wearable| <= 0.5 bpm`; median cadence `~1.0 s` |
| **G3 — Fail-Closed Warm-Up & Clean HRV Unlock** | Stream clean sinus rhythm (`1/1024 s` BLE RR ticks) from `t = 0 s` to `t = 125 s` | Strictly `status === "abstain"` & `rmssdMs === null, lnRmssd === null, sdnnMs === null` for every packet while `cleanDurationMs < 60000`; unlocks `status === "ok"` (`ultra_short_60s` then `short_120s`) at `>= 60 s` with RMSSD & SDNN error `<= 0.05 ms` vs BLE-quantized ground truth and `<= 0.5 ms` vs continuous ground truth |
| **G4 — Sensor-Contact Dropout Gating & Short/Long Recovery** | Brief 3 s strap-off (`contactOk: false`, `bpm: 0`, empty RR) inside a 95 s clean stream vs severe 16 s dropout (`> 10%` missing/no-contact) | Strap-off packets strictly gated (`wearableTuple === null`, `gatedReason === "no_contact"`); brief 3 s strap-off recovers HRV cleanly with zero cross-dropout RMSSD pairs (`err <= 2.5 ms`); severe 16 s dropout abstains fail-closed (`rmssdMs === null`, `EXCESSIVE_ARTIFACT_FRACTION`) |
| **G5 — Ectopic PVC & Missed-Beat Filtering + Corrupted Stream Abstention** | Inject isolated & subtle PVCs + 2x missed beats (`<= 10%`) in live binary GATT stream; separately stream `> 10%` ectopics / severe noise / HR-only (no RR) packets | Low-rate ectopics/missed beats rejected (`100%` recall, recovered RMSSD & SDNN error `<= 2.0 ms`); high-artifact, noisy, and HR-only streams abstain `100%` fail-closed with `null` primary metrics |
| **G6 — Auto-Reconnect, Listener Hygiene & Disconnect/Pagehide Cleanup** | Unexpected GATT drop -> failed attempt -> bounded exponential backoff reconnect -> resumed streaming; explicit `disconnect()` during backoff; `pagehide` event; `destroy()` | Exact backoff delays (`1000 ms`, `2000 ms`); `<= 1` active GATT characteristic & device listener at all times while connected; exactly `0` active GATT/pagehide listeners and `0` pending timers after `disconnect()`/`destroy()`; late async GATT resolutions ignored |
| **G7 — 30-Minute Retention Cap & Framing Error Resilience** | 35-minute synthetic stream + malformed truncated/odd-RR `0x2A37` packets mid-stream | Malformed packets increment `parseErrorCount` and notify `onError` without crashing stream; retained records & HRV buffer stay strictly bounded to `<= 1800000 ms` |
| **G8 — Lightweight Single-Threaded Resource Cap** | Run full suite under `OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1` with `TMPDIR` & `NPM_CONFIG_CACHE` under `/Volumes/bujji1/delete_me_qxlsz/mirrxor` | `100%` tests pass; Node RSS & OS peak RSS strictly `< 100 MB` |

---

## 4. Execution Command

```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/web_ble_bridge/ble_session_controller.test.mjs
```

---

## 5. Verification Results

### Executed Command
```sh
export TMPDIR=/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp
export NPM_CONFIG_CACHE=/Volumes/bujji1/delete_me_qxlsz/mirrxor/npm
/usr/bin/time -l env OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/web_ble_bridge/ble_session_controller.test.mjs
```

### Measured Benchmark Summary (14 / 14 E2E Tests Passing, 9 / 9 Suites + 54 / 54 Upstream Parity Tests)

| Gate | Measured Result | Locked Criterion | Verdict |
|---|---|---|---|
| **G0 — Wire Framing Parity** | 8-bit/16-bit HR, contact `00/01/10/11`, Energy Expended, multi-RR `1/1024 s`, RFU, non-zero `DataView.byteOffset`, `strict: false` all exact | `100%` pass | PASS |
| **G1 — Browser Fallback & Least-Privilege Filter** | Safari macOS, iOS Safari, Firefox, insecure HTTP, unavailable/throwing adapter, chooser cancel (`NotFoundError`), double-connect all handled cleanly; strictly `{ filters: [{ services: [0x180d] }] }` | `100%` graceful, zero `acceptAllDevices` | PASS |
| **G2 — Live HR + `mirrxor.com` Correlation Parity** | 92 s binary Polar H10 stream + `0x2A38` `"chest"` (and optional-absence fallback); PII stripped; both `getCorrelationSamples()` and `[start, end, bpm, source]` `getWearableTuples()` correlate via read-only `webapp/public/correlation.js` with `|mean diff| <= 0.5 bpm` and `~1.0 s` cadence | `<= 0.5 bpm`, `~1 Hz` | PASS |
| **G3 — Fail-Closed Warm-Up & Clean HRV Unlock** | Strictly `abstain` + `null` metrics for all packets `< 60 s`; unlocks `ultra_short_60s` then `short_120s` at `>= 60 s` with BLE GT err `<= 0.05 ms` and continuous GT err `<= 0.5 ms` | `null` before `60 s`, `<= 0.05 ms` BLE GT | PASS |
| **G4 — Sensor-Contact Dropout Gating & Outage Abstention** | 3 s strap-off strictly gated (`wearableTuple: null`, `no_contact`) with contiguity break preventing cross-dropout RMSSD pairs (`err <= 2.5 ms`); 16 s strap-off abstains fail-closed (`EXCESSIVE_ARTIFACT_FRACTION`); invalid BPM (`320`) gated (`invalid_bpm`) | Strict gating + fail-closed `> 10%` | PASS |
| **G5 — Live GATT Ectopic/Missed-Beat & Noise/HR-Only** | Classic PVC (`±30%`), subtle PVC (`±16%`), and 2x missed beat rejected in live binary stream (`err <= 2.0 ms`); `> 10%` burst, uniform noise, and HR-only streams abstain `100%` fail-closed (`null` metrics) | `100%` recall / `100%` abstain | PASS |
| **G6 — Auto-Reconnect, Listener Hygiene & Cleanup** | Exact exponential backoff (`1000 ms`, `2000 ms`), `<= 1` active GATT listener during reconnects, `0` listeners & `0` pending timers after `disconnect()`/`pagehide`/`destroy()`, reconnect exhaustion & pending-connect cancel safe | `0` leaks, `0` duplicate events | PASS |
| **G7 — 30-Min Cap & Malformed Framing Resilience** | 4 malformed frames counted via `onError` without crashing; 35-min soak strictly bounded to `<= 1800000 ms` (`<= 1801` records) and reaches `standard_300s` | `<= 1800000 ms` retained | PASS |
| **G8 — Lightweight Single-Threaded Resource Cap** | Duration `462 ms`; OS peak memory footprint `42.72 MB`; OS max RSS `74.73 MB` (`< 100 MB`); upstream compatibility verified `54/54` (`25/25` `ec29ba9` + `29/29` `061e240`, Node RSS `31.47 MB`) | `< 100 MB` RSS | PASS |

### Verdict: **GO**
All preregistered gates (`G0`–`G8`) and full upstream regression parity (`54/54`) pass with zero edits to `webapp/`. `experiments/web_ble_bridge/ble_session_controller.mjs` is ready for drop-in browser wiring into `mirrxor.com` (importing `createBleHrHrvController`, binding `connect()` to a user-gesture button, passing `pageTarget: window`, consuming `onWearableTuple([start, end, bpm, source])` and `onHrvUpdate(hrv)`, and wiring `correlateWithSession(session, correlate)`).

