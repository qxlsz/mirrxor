# Web Bluetooth GATT Heart Rate (`0x180D` / `0x2A37`) — Preregistration Lock

> **Status:** Preregistered BEFORE implementation (research-value-loop lock).  
> **Scope:** Isolated experiment under `experiments/web_bluetooth_hr/` only. No edits to `webapp/` production files.  
> **Target product path:** Zero-install 1 Hz live wearable correlation on `https://mirrxor.com` in Chrome/Edge on macOS & Android for standard BLE Heart Rate straps/watches (Polar H10, Polar Verity Sense, Garmin Broadcast HR, Wahoo TICKR, Coospo).

---

## 1. Objective & Design Constraints

1. **Pure ES module, zero dependencies:** `ble_hr_parser.mjs` uses only standard ECMAScript + Web Bluetooth browser globals (injected/mockable for offline Node tests).
2. **No hardware, secrets, or paid services:** Every protocol path and transport lifecycle state is verified deterministically via synthetic byte vectors and mock GATT adapters.
3. **Single-threaded lightweight execution:** Full test suite runs under:
   ```sh
   OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/web_bluetooth_hr/ble_hr_parser.test.mjs
   ```
   with peak RSS strictly `< 100 MB`.
4. **Schema parity with `mirrxor.com`:** Live readings emit the canonical 6-tuple `[start, end, bpm, rrMs, contactOk, source]` and adapt cleanly to `mirrxor.com`'s `{ timestampMs, bpm }` correlation sample input (20 s camera windows, `{ wall, mono }` clock anchors).

---

## 2. Bluetooth SIG `0x180D` / `0x2A37` Wire Specification

- **Service UUID:** `0x180D` (`heart_rate`, `0000180d-0000-1000-8000-00805f9b34fb`)
- **Measurement Characteristic UUID:** `0x2A37` (`heart_rate_measurement`, `00002a37-0000-1000-8000-00805f9b34fb`)
- **Optional Body Sensor Location UUID:** `0x2A38` (`body_sensor_location`)

### Byte 0 — Flags (`uint8`)

| Bits | Mask | Meaning | Decoded Semantics |
|---|---|---|---|
| Bit 0 | `0x01` | Heart Rate Value Format | `0` = `uint8` (1 byte @ offset 1); `1` = `uint16` little-endian (2 bytes @ offset 1..2) |
| Bits 1–2 | `0x06` | Sensor Contact Status (`(flags >> 1) & 0x03`) | `0b00` or `0b01` = not supported (`contactSupported: false, contactDetected: null, contactOk: null`); `0b10` = supported, no contact (`contactSupported: true, contactDetected: false, contactOk: false`); `0b11` = supported, contact detected (`contactSupported: true, contactDetected: true, contactOk: true`) |
| Bit 3 | `0x08` | Energy Expended Present | `0` = absent; `1` = `uint16` little-endian in kilojoules (kJ) immediately after HR |
| Bit 4 | `0x10` | RR-Interval Present | `0` = absent; `1` = one or more `uint16` little-endian values in `1/1024 s` units to end of packet |
| Bits 5–7 | `0xE0` | Reserved for Future Use (RFU) | Preserved in `reservedFlags = (flags & 0xE0) >> 5`; ignored for parsing forward-compatibility |

### Field & Precision Rules

1. **RR-Interval conversion:** Each raw `uint16` tick represents `1 / 1024` seconds. Conversion `ms = raw * (1000 / 1024)` is exact in IEEE-754 float64 (`1000 / 1024 = 125 / 128 = 0.9765625`, exact binary fraction) for every `0..65535` value.
2. **RR-Interval ordering:** Per Bluetooth SIG HRS 1.0, multiple RR intervals within one notification are ordered oldest-first (lowest byte offset) to newest-last. Order MUST be preserved.
3. **`DataView` slicing safety:** Parsers MUST honor `view.byteOffset` and `view.byteLength` (never indexing `view.buffer` from 0).
4. **Wire-truth preservation:** `bpm === 0` or out-of-range BPM (`< 25` or `> 240`) parses without mutation and sets `plausibleBpm: false`. Filtering happens at the correlation adapter boundary, not by silently altering decoded bytes.
5. **Hard framing errors (`BleHrParseError`):**
   - `byteLength < 2` -> `ERR_PACKET_TOO_SHORT`
   - `hr16 && byteLength < 3` -> `ERR_TRUNCATED_HR16`
   - `energyPresent && remaining < 2` -> `ERR_TRUNCATED_ENERGY`
   - `rrPresent && remaining === 0` -> `ERR_MISSING_RR`
   - `rrPresent && (remaining % 2 !== 0)` -> `ERR_ODD_RR_BYTES`
   - `!rrPresent && remaining > 0` -> `ERR_TRAILING_BYTES` when `strict: true` (default); recorded in `trailingBytes` when `strict: false`.

---

## 3. Preregistered Exact Byte-Level Test Vectors (`TV-01` .. `TV-16`)

| ID | Hex Bytes | Flags Breakdown | Expected Decoded Result |
|---|---|---|---|
| `TV-01` | `00 48` | 8-bit HR, contact `00` (unsupported), no EE, no RR | `hrFormat: "uint8"`, `bpm: 72`, `contactSupported: false`, `contactDetected: null`, `contactOk: null`, `energyExpendedKj: null`, `rrIntervalsRaw: []`, `rrMs: []`, `plausibleBpm: true` |
| `TV-02` | `02 3C` | 8-bit HR, contact `01` (bit 2=0 -> still unsupported) | `bpm: 60`, `contactSupported: false`, `contactDetected: null`, `contactOk: null` |
| `TV-03` | `04 00` | 8-bit HR, contact `10` (supported, NOT detected), BPM=0 | `bpm: 0`, `contactSupported: true`, `contactDetected: false`, `contactOk: false`, `plausibleBpm: false` |
| `TV-04` | `16 3C 00 04` | 8-bit HR, contact `11`, 1 RR = `1024` (`0x0400` LE) | `bpm: 60`, `contactOk: true`, `rrIntervalsRaw: [1024]`, `rrMs: [1000]` |
| `TV-05` | `07 04 01` | 16-bit HR LE = `260` (`0x0104`), contact `11` | `hrFormat: "uint16"`, `bpm: 260`, `contactOk: true`, `plausibleBpm: false` |
| `TV-06` | `0F 4E 00 9C 01` | 16-bit HR LE = `78`, contact `11`, EE = `412` kJ (`0x019C`) | `bpm: 78`, `energyExpendedKj: 412`, `contactOk: true`, `rrMs: []` |
| `TV-07` | `1F 8E 00 01 04 B0 01 B4 01 AC 01` | 16-bit HR = `142`, contact `11`, EE = `1025` kJ, 3 RRs = `[432, 436, 428]` | `bpm: 142`, `energyExpendedKj: 1025`, `rrIntervalsRaw: [432, 436, 428]`, `rrMs: [421.875, 425.78125, 417.96875]` |
| `TV-08` | `1E 80 00 00 E0 01 E4 01` | 8-bit HR = `128`, contact `11`, EE = `0` kJ, 2 RRs = `[480, 484]` | `bpm: 128`, `energyExpendedKj: 0`, `rrIntervalsRaw: [480, 484]`, `rrMs: [468.75, 472.65625]` |
| `TV-09` | `10 28 FF FF 00 00` | 8-bit HR = `40`, contact `00`, 2 RRs = `[65535, 0]` | `bpm: 40`, `rrIntervalsRaw: [65535, 0]`, `rrMs: [63999.0234375, 0]` |
| `TV-10` | `E6 46` | RFU bits `111`, 8-bit HR = `70`, contact `11` | `bpm: 70`, `contactOk: true`, `reservedFlags: 7` |
| `TV-11` | `[FF FF \| 16 4B 00 04 \| AA]` slice `(2, 4)` | Non-zero `DataView.byteOffset = 2`, `byteLength = 4` | `bpm: 75`, `contactOk: true`, `rrMs: [1000]` |
| `TV-12` | `""` and `00` | Truncated (< 2 bytes) | Throws `BleHrParseError` (`ERR_PACKET_TOO_SHORT`) |
| `TV-13` | `01 48` | 16-bit HR flag with 1 HR byte | Throws `BleHrParseError` (`ERR_TRUNCATED_HR16`) |
| `TV-14` | `08 48 01` | EE flag with 1 EE byte | Throws `BleHrParseError` (`ERR_TRUNCATED_ENERGY`) |
| `TV-15` | `10 48` and `10 48 00 04 01` | RR flag with 0 RR bytes / odd RR byte count | Throws `BleHrParseError` (`ERR_MISSING_RR` / `ERR_ODD_RR_BYTES`) |
| `TV-16` | `00 48 99` | RR flag clear with 1 trailing byte | Strict (default): throws `BleHrParseError` (`ERR_TRAILING_BYTES`); `{ strict: false }`: `bpm: 72, trailingBytes: 1` |

---

## 4. Lifecycle, Fallback & Correlation Edge Cases (`EC-01` .. `EC-06`)

- **`EC-01` Disconnect & bounded reconnect:** Unexpected `gattserverdisconnected` transitions `connected -> reconnecting`, retries with bounded exponential backoff (`maxReconnectAttempts`), re-acquires `0x180D`/`0x2A37`, re-enables notifications without duplicate listeners, and transitions to `disconnected` (`reason: "reconnect_exhausted"`) if retries fail.
- **`EC-02` Explicit disconnect cancellation:** Calling `disconnect()` from `connected` or `reconnecting` cancels scheduled timers, removes event listeners, calls `gatt.disconnect()`, and suppresses auto-reconnect.
- **`EC-03` Safari / Firefox / Insecure-context graceful fallback:** `detectWebBluetoothSupport(env)` never throws. On Safari (macOS/iOS), Firefox, non-HTTPS non-localhost origins, or missing `navigator.bluetooth`, it returns `{ supported: false, reason, fallback: "shortcut_or_import", message }` so `mirrxor.com` cleanly degrades to Apple Watch Shortcut / QR relay / Health import / Oura Cloud.
- **`EC-04` Chooser cancel & permission errors:** `NotFoundError` during `requestDevice()` resolves cleanly to `idle` state with `code: "ERR_USER_CANCELLED"` (no stuck `connecting` state).
- **`EC-05` Correlation contract `[start, end, bpm, rrMs, contactOk, source]`:**
  - `end`: integer UTC receipt epoch ms (`wallMs`).
  - `start`: previous contiguous reading's `end` if `0 < (end - prevEnd) <= maxGapMs` (default `5000` ms); otherwise `end - Math.round(sum(rrMs))` if valid RR intervals are present (clamped to `<= end`), else `end`. Always satisfies `start <= end`.
  - `bpm`: exact decoded integer BPM.
  - `rrMs`: exact float64 ms array (`[]` when absent).
  - `contactOk`: `true | false | null` (three-state contact fidelity).
  - `source`: PII-free normalized identifier (`ble_hr:polar_h10`, `ble_hr:polar_verity_sense`, `ble_hr:garmin`, `ble_hr:wahoo_tickr`, `ble_hr:coospo`, `ble_hr:generic`) stripping serial/MAC suffixes from `device.name`.
  - `toCorrelationSample(tuple)`: produces `{ timestampMs: end, startMs: start, endMs: end, bpm, rrMs, contactOk, source }` for `mirrxor.com`'s `correlate()`, returning `null` when `bpm <= 0 || bpm > 300 || contactOk === false` unless `{ includeInvalid: true }`.
- **`EC-06` End-to-end synthetic 1 Hz correlation:** A 60 s synthetic 1 Hz Polar H10 stream containing a mid-session contact dropout (`contactOk: false`) and a 10 s BLE disconnect/reconnect pairs cleanly with 20 s camera windows without stretching `start` across the outage or admitting dropout samples.

---

## 5. Pass/Fail Gates (`G1` .. `G7`)

| Gate | Requirement | Criterion |
|---|---|---|
| `G1` | Exact `0x2A37` vector fidelity | All 16 vectors (`TV-01`..`TV-16`) pass with exact field & float64 RR equality |
| `G2` | Lifecycle & reconnect safety | Zero duplicate listeners post-reconnect; bounded retries; clean cancel & disconnect (`EC-01`, `EC-02`, `EC-04`) |
| `G3` | Safari / non-Web-Bluetooth fallback | Zero uncaught exceptions; deterministic structured fallback across Safari/Firefox/HTTP/unavailable adapter (`EC-03`) |
| `G4` | Correlation contract alignment | `[start, end, bpm, rrMs, contactOk, source]` invariants + PII-free source + `mirrxor.com` 20 s window pairing (`EC-05`, `EC-06`) |
| `G5` | Zero dependencies & strict isolation | Pure ES module, zero external packages, zero edits outside `experiments/web_bluetooth_hr/` |
| `G6` | Single-threaded lightweight run | `OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1` passes with 0 failures and peak RSS `< 100 MB` |
| `G7` | Git attribution & lock ordering | This preregistration lock is committed and pushed to `origin/qxlsz/sprint-web-bluetooth-hr` before code/tests; every commit has `Author` and `Committer` = `qxlsz <qxlsz@users.noreply.github.com>` |

---

## 6. Verification Results & Integration Verdict

- **Preregistration lock commit:** `bc5e3eb` (pushed prior to implementation)
- **Implementation & spec files:**
  - `experiments/web_bluetooth_hr/ble_hr_parser.mjs` (pure ES module, 0 external imports)
  - `experiments/web_bluetooth_hr/ble_hr_parser.test.mjs` (single-threaded synthetic unit suite)
  - `experiments/web_bluetooth_hr/INTEGRATION_SPEC.md` (browser compatibility, `[start, end, bpm, rrMs, contactOk, source]` contract, and `webapp/` wiring checklist)
- **Test command:**
  ```sh
  OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/web_bluetooth_hr/ble_hr_parser.test.mjs
  ```
- **Observed results:** **25 / 25 tests passed** (`0 failed`, `0 skipped`, `~21 ms` duration, peak RSS `52.3 MB` / `49.9 MiB`, peak memory footprint `19.9 MB` — strictly `< 100 MB`).
- **Gate status:** `G1` PASS · `G2` PASS · `G3` PASS · `G4` PASS · `G5` PASS · `G6` PASS · `G7` PASS.
- **Integration verdict:** **GO (ready for staged `webapp/` integration on `mirrxor.com`).** Protocol decoding, exact `1/1024 s` RR conversion, listener-leak-free reconnects, Safari/iOS/Firefox/HTTP fallback, and `[start, end, bpm, rrMs, contactOk, source]` correlation parity are verified offline. Before flipping live on production `mirrxor.com`, run one interactive Chrome smoke test with a physical BLE strap (e.g. Polar H10 or Garmin Broadcast HR) to confirm OS Bluetooth permission UX and real-device notification cadence.

