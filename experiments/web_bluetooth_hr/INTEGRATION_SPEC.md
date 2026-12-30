# Browser Integration Spec — Web Bluetooth 0x180D Live HR on `mirrxor.com`

## 1. Browser & Device Compatibility Matrix

| Platform / Browser | Web Bluetooth (`0x180D`) | Behavior in `mirrxor.com` |
|---|---|---|
| Chrome / Edge on macOS (HTTPS / `localhost`) | Supported | Show **"Connect BLE HR Strap"** button; live 1 Hz correlation + RR capture |
| Chrome / Edge on Android (HTTPS) | Supported | Show **"Connect BLE HR Strap"** button; live 1 Hz correlation + RR capture |
| Safari on macOS & iOS / all iOS browsers | Unsupported | `detectWebBluetoothSupport()` returns `safari_unsupported`; hide/disable BLE button with concise note and route directly to existing Apple Watch Shortcut / QR relay / Health import / Oura Cloud |
| Firefox desktop / mobile | Unsupported | `detectWebBluetoothSupport()` returns `api_unavailable`; fall back to existing wearable import / QR relay |
| Non-HTTPS non-localhost origin | Unsupported | `detectWebBluetoothSupport()` returns `insecure_context`; prompt HTTPS or local file import |

### Target Standard BLE GATT `0x180D` Wearables
- **Polar H10** (chest ECG, 1 Hz HR + 1/1024 s RR intervals, sensor contact supported)
- **Polar Verity Sense** (optical armband, 1 Hz HR in HR mode, sensor contact supported)
- **Garmin Broadcast HR** (Forerunner / Fenix / Epix / Venu / HRM-Pro / HRM-Dual)
- **Wahoo TICKR / TICKR X** (chest ECG, 1 Hz HR + RR intervals)
- **Coospo H808S / HW9 / HW807** (standard 0x180D HR straps/armbands)

> Note: Apple Watch does **not** broadcast a standard GATT `0x180D` peripheral service to browsers; Safari/Apple Watch users continue using `mirrxor.com`'s existing Shortcut / QR relay / Health export flow.

---

## 2. Canonical Integration Contract

### Live Record Tuple
Every decoded `0x2A37` notification produces an immutable 6-element tuple via `toCorrelationRecord()`:

```ts
type BleHrRecordTuple = [
  start: number,          // UTC epoch ms of interval start (always <= end; never spans > maxGapMs outage)
  end: number,            // UTC epoch ms when GATT notification arrived
  bpm: number,            // Exact decoded wire integer BPM (0..65535)
  rrMs: number[],         // Exact float64 RR intervals in ms (raw * 1000 / 1024), oldest-first, [] if absent
  contactOk: boolean | null, // true = contact detected, false = no contact, null = unsupported by sensor
  source: string          // PII-free normalized tag, e.g. "ble_hr:polar_h10" | "ble_hr:garmin" | "ble_hr:generic"
];
```

### Adapter to `mirrxor.com` `webapp/public/correlation.js`
`toCorrelationSample(tuple)` converts valid tuples into the exact object consumed by `correlate({ start, end, windows }, samples, profile)`:

```js
{
  timestampMs: end,   // Matched against 20 s camera windows via start.mono + timestampMs - start.wall
  startMs: start,     // Interval start (preserved on output pair via { ...r })
  endMs: end,         // Interval end (preserved on output pair)
  bpm,                // Heart rate in BPM
  rrMs,               // Decoded RR intervals in ms (preserved for future HRV/beat analysis)
  contactOk,          // true | null (false is excluded by default; pass { includeInvalid: true } for audit)
  source,             // Normalized PII-free source tag
}
```

### Minimal Future `webapp/` Wiring Checklist (Deferred — Not Edited in This Sprint)
1. **Profile registry (`webapp/public/correlation.js`):** Add `ble_hr: "Web Bluetooth · live HR (~1 s)"` to `profiles`.
2. **UI feature gate (`webapp/public/wearables.js` / `dashboard.js`):** Call `detectWebBluetoothSupport(window)` on mount; only enable the **Connect BLE HR** button when `supported === true`. When `supported === false`, render `fallback.message` without throwing.
3. **User gesture requirement:** `client.connect()` MUST be invoked directly inside a click handler (`navigator.bluetooth.requestDevice({ filters: [{ services: [0x180d] }] })`).
4. **Live dashboard display & session buffer:**
   - On `onReading({ parsed, record, sample })`:
     - Update live wearable readout (`bpm`, contact badge showing `"Check strap contact"` when `contactOk === false`, `"Live BLE"` badge).
     - Append `record` to the in-memory session buffer (capped to `limit = 1800000` ms, matching existing 30-min retention cap).
   - On session `stop()`: call `correlate(session, client.getCorrelationSamples(), "ble_hr")` using the existing `{ wall, mono }` session clock anchors.
   - On `pagehide` / **Forget**: call `client.disconnect()` and `client.clearRecords()`.
5. **Security & Privacy Guarantees:**
   - Least-privilege device filter: `{ filters: [{ services: [0x180d] }] }` (never `acceptAllDevices: true`).
   - Zero network transmission: parsing, buffering, and correlation run 100% locally in the browser tab.
   - Zero PII/serial leakage: `normalizeBleSource()` strips device serial numbers and user-assigned names before emitting `source`.
   - Zero CSP impact: pure ES module, no `eval`, no external CDN, no third-party dependencies.

---

## 3. Clock & Timing Caveats

- BLE GATT `0x2A37` notifications carry **no device-origin UTC timestamp**; `end` is the browser's `Date.now()` receipt timestamp (subject to ~10–100 ms BLE connection-interval jitter).
- Electrical R-peaks (ECG chest straps) precede peripheral facial optical pulses (rPPG) by pulse transit time (~150–300 ms); compare window-level BPM over the same 20 s camera windows rather than treating beat instants as simultaneous.
- During a BLE outage (`end - prevEnd > 5000 ms`), `toCorrelationRecord()` resets `start` using the packet's own valid RR sum (or `end`), preventing false coverage claims across disconnects.
