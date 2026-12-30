/**
 * Pure-JS, zero-dependency Web Bluetooth GATT Heart Rate Service (0x180D)
 * and Heart Rate Measurement (0x2A37) parser, RR-interval decoder,
 * reconnect-safe client, Safari fallback detector, and mirrxor.com
 * wearable correlation contract adapter.
 *
 * Derived from verified GO prototype `origin/qxlsz/sprint-web-bluetooth-hr`
 * (`ec29ba9`) with added 4-tuple `[start, end, bpm, source]` contract helpers
 * and 30-minute bounded retention cap for `mirrxor.com`.
 */

export const HEART_RATE_SERVICE_UUID = 0x180d;
export const HEART_RATE_SERVICE_UUID_FULL =
  "0000180d-0000-1000-8000-00805f9b34fb";
export const HEART_RATE_MEASUREMENT_UUID = 0x2a37;
export const HEART_RATE_MEASUREMENT_UUID_FULL =
  "00002a37-0000-1000-8000-00805f9b34fb";
export const BODY_SENSOR_LOCATION_UUID = 0x2a38;

// Exact in IEEE-754 float64: 1000 / 1024 = 125 / 128 = 0.9765625
export const RR_TICK_MS = 1000 / 1024;
export const DEFAULT_MAX_GAP_MS = 5000;
export const DEFAULT_RETENTION_MS = 1800000; // 30 minutes (matches webapp/public/correlation.js `limit`)
export const MIN_PLAUSIBLE_BPM = 25;
export const MAX_PLAUSIBLE_BPM = 240;
export const MIN_PLAUSIBLE_RR_MS = 200;
export const MAX_PLAUSIBLE_RR_MS = 3000;

export const BODY_SENSOR_LOCATIONS = Object.freeze([
  "other",
  "chest",
  "wrist",
  "finger",
  "hand",
  "ear_lobe",
  "foot",
]);

export const BLE_HR_PROFILE = Object.freeze({
  id: "ble_hr",
  label: "Web Bluetooth · live HR (~1 s)",
});

export class BleHrParseError extends Error {
  constructor(code, message, details = null) {
    super(message);
    this.name = "BleHrParseError";
    this.code = code;
    this.details = details;
  }
}

/**
 * Normalize DataView, ArrayBuffer, or any TypedArray view into a DataView
 * while strictly honoring byteOffset and byteLength.
 */
export function toDataView(input) {
  if (input instanceof DataView) {
    return input;
  }
  if (input instanceof ArrayBuffer) {
    return new DataView(input);
  }
  if (ArrayBuffer.isView(input)) {
    return new DataView(input.buffer, input.byteOffset, input.byteLength);
  }
  throw new BleHrParseError(
    "ERR_INVALID_INPUT",
    "Expected DataView, ArrayBuffer, or TypedArray",
  );
}

/**
 * Convert a single Bluetooth SIG 1/1024 s RR-interval uint16 tick to exact ms.
 */
export function decodeRrTicksToMs(rawTicks) {
  if (
    typeof rawTicks !== "number" ||
    !Number.isInteger(rawTicks) ||
    rawTicks < 0 ||
    rawTicks > 0xffff
  ) {
    throw new BleHrParseError(
      "ERR_INVALID_RR_TICK",
      `RR tick must be a uint16 integer, got ${rawTicks}`,
    );
  }
  return rawTicks * RR_TICK_MS;
}

/**
 * Parse Bluetooth SIG Body Sensor Location (0x2A38) single-byte characteristic.
 */
export function parseBodySensorLocation(input) {
  const view = toDataView(input);
  if (view.byteLength < 1) {
    throw new BleHrParseError(
      "ERR_PACKET_TOO_SHORT",
      "Body Sensor Location (0x2A38) requires at least 1 byte",
    );
  }
  const code = view.getUint8(0);
  return {
    code,
    location: BODY_SENSOR_LOCATIONS[code] ?? "reserved",
  };
}

/**
 * Parse a Bluetooth SIG Heart Rate Measurement (0x2A37) GATT payload.
 *
 * Bit layout of byte 0 (Flags):
 * - Bit 0 (0x01): 0 = uint8 HR, 1 = uint16 LE HR
 * - Bits 1-2 (0x06):
 *     00, 01 = sensor contact not supported (contactOk: null)
 *     10     = supported, contact NOT detected (contactOk: false)
 *     11     = supported, contact detected (contactOk: true)
 * - Bit 3 (0x08): Energy Expended uint16 LE (kJ) present
 * - Bit 4 (0x10): One or more RR-Interval uint16 LE (1/1024 s) values present
 * - Bits 5-7 (0xE0): Reserved for Future Use (preserved in reservedFlags)
 */
export function parseHeartRateMeasurement(input, options = {}) {
  const strict = options.strict ?? true;
  const view = toDataView(input);

  if (view.byteLength < 2) {
    throw new BleHrParseError(
      "ERR_PACKET_TOO_SHORT",
      `Heart Rate Measurement requires at least 2 bytes, got ${view.byteLength}`,
      { byteLength: view.byteLength },
    );
  }

  const flags = view.getUint8(0);
  const is16Bit = (flags & 0x01) !== 0;
  const contactBits = (flags >> 1) & 0x03;
  const contactSupported = (contactBits & 0x02) !== 0;
  const contactDetected = contactSupported ? (contactBits & 0x01) === 1 : null;
  const contactOk = contactSupported ? contactDetected : null;
  const energyPresent = (flags & 0x08) !== 0;
  const rrPresent = (flags & 0x10) !== 0;
  const reservedFlags = (flags & 0xe0) >> 5;

  let offset = 1;
  let bpm;
  if (is16Bit) {
    if (view.byteLength < 3) {
      throw new BleHrParseError(
        "ERR_TRUNCATED_HR16",
        `16-bit HR flag set but packet has only ${view.byteLength} bytes`,
        { flags, byteLength: view.byteLength },
      );
    }
    bpm = view.getUint16(offset, true);
    offset += 2;
  } else {
    bpm = view.getUint8(offset);
    offset += 1;
  }

  let energyExpendedKj = null;
  if (energyPresent) {
    if (offset + 2 > view.byteLength) {
      throw new BleHrParseError(
        "ERR_TRUNCATED_ENERGY",
        `Energy Expended flag set but only ${view.byteLength - offset} bytes remain`,
        { flags, offset, byteLength: view.byteLength },
      );
    }
    energyExpendedKj = view.getUint16(offset, true);
    offset += 2;
  }

  const rrIntervalsRaw = [];
  const rrMs = [];
  let trailingBytes = 0;

  if (rrPresent) {
    const remaining = view.byteLength - offset;
    if (remaining === 0) {
      throw new BleHrParseError(
        "ERR_MISSING_RR",
        "RR-Interval flag set but no RR bytes follow",
        { flags, offset, byteLength: view.byteLength },
      );
    }
    if (remaining % 2 !== 0) {
      throw new BleHrParseError(
        "ERR_ODD_RR_BYTES",
        `RR-Interval payload has odd byte count (${remaining})`,
        { flags, offset, remaining, byteLength: view.byteLength },
      );
    }
    while (offset < view.byteLength) {
      const raw = view.getUint16(offset, true);
      rrIntervalsRaw.push(raw);
      rrMs.push(raw * RR_TICK_MS);
      offset += 2;
    }
  } else {
    trailingBytes = view.byteLength - offset;
    if (trailingBytes > 0 && strict) {
      throw new BleHrParseError(
        "ERR_TRAILING_BYTES",
        `Unexpected ${trailingBytes} trailing byte(s) with RR-Interval flag clear`,
        { flags, offset, trailingBytes, byteLength: view.byteLength },
      );
    }
  }

  return {
    flags,
    hrFormat: is16Bit ? "uint16" : "uint8",
    bpm,
    plausibleBpm: bpm >= MIN_PLAUSIBLE_BPM && bpm <= MAX_PLAUSIBLE_BPM,
    contactBits,
    contactSupported,
    contactDetected,
    contactOk,
    energyPresent,
    energyExpendedKj,
    rrPresent,
    rrIntervalsRaw,
    rrMs,
    reservedFlags,
    trailingBytes,
    byteLength: view.byteLength,
  };
}

/**
 * Reconstruct approximate beat interval start/end UTC timestamps working
 * backward from packet arrival time (endMs). Per Bluetooth SIG HRS 1.0,
 * rrMs is ordered oldest-first, newest-last.
 */
export function reconstructBeatTimestampsMs(endMs, rrMs) {
  if (!Number.isFinite(endMs)) {
    throw new BleHrParseError(
      "ERR_INVALID_TIMESTAMP",
      `Expected finite endMs, got ${endMs}`,
    );
  }
  if (!Array.isArray(rrMs) || rrMs.length === 0) {
    return [];
  }
  const beats = new Array(rrMs.length);
  let cursor = endMs;
  for (let i = rrMs.length - 1; i >= 0; i--) {
    const intervalMs = rrMs[i];
    const approxEndMs = cursor;
    const approxStartMs = cursor - intervalMs;
    beats[i] = {
      beatIndex: i,
      intervalMs,
      approxStartMs,
      approxEndMs,
      plausibleRr:
        Number.isFinite(intervalMs) &&
        intervalMs >= MIN_PLAUSIBLE_RR_MS &&
        intervalMs <= MAX_PLAUSIBLE_RR_MS,
    };
    cursor = approxStartMs;
  }
  return beats;
}

/**
 * Normalize a BLE peripheral advertised name into a PII-free stable source tag.
 * Strips serial numbers, hex suffixes, and user-assigned device names.
 */
export function normalizeBleSource(deviceName) {
  const name = String(deviceName ?? "").trim();
  if (!name) return "ble_hr:generic";
  if (/polar\s*h10\b/i.test(name)) return "ble_hr:polar_h10";
  if (/polar\s*(?:verity\s*)?sense\b/i.test(name)) {
    return "ble_hr:polar_verity_sense";
  }
  if (/\bpolar\b/i.test(name)) return "ble_hr:polar";
  if (
    /\b(garmin|forerunner|fenix|epix|venu|instinct|vivoactive|hrm[\s-]?(?:pro|dual|fit|swim|run))\b/i.test(
      name,
    )
  ) {
    return "ble_hr:garmin";
  }
  if (/\b(wahoo|tickr)\b/i.test(name)) return "ble_hr:wahoo_tickr";
  if (/\b(coospo|h808s?|hw9|hw807|hw706)\b/i.test(name)) return "ble_hr:coospo";
  return "ble_hr:generic";
}

/**
 * Build the canonical 6-element live BLE HR record tuple:
 *   [start, end, bpm, rrMs, contactOk, source]
 *
 * Invariant: Number.isFinite(start) && Number.isFinite(end) && start <= end.
 */
export function toCorrelationRecord(
  parsed,
  {
    endMs,
    prevEndMs = null,
    source = "ble_hr:generic",
    maxGapMs = DEFAULT_MAX_GAP_MS,
  } = {},
) {
  if (!parsed || typeof parsed !== "object" || !Number.isFinite(parsed.bpm)) {
    throw new BleHrParseError(
      "ERR_INVALID_PARSED",
      "Parsed measurement object with finite bpm is required",
    );
  }
  if (!Number.isFinite(endMs)) {
    throw new BleHrParseError(
      "ERR_INVALID_TIMESTAMP",
      `endMs must be a finite number, got ${endMs}`,
    );
  }

  const end = Math.round(endMs);
  const rrMs = Array.isArray(parsed.rrMs) ? [...parsed.rrMs] : [];
  let start;

  if (
    prevEndMs !== null &&
    Number.isFinite(prevEndMs) &&
    end > Math.round(prevEndMs) &&
    end - Math.round(prevEndMs) <= maxGapMs
  ) {
    start = Math.round(prevEndMs);
  } else if (rrMs.length > 0) {
    const validSum = rrMs.reduce(
      (sum, ms) =>
        Number.isFinite(ms) &&
        ms >= MIN_PLAUSIBLE_RR_MS &&
        ms <= MAX_PLAUSIBLE_RR_MS
          ? sum + ms
          : sum,
      0,
    );
    start = validSum > 0 ? Math.min(end, end - Math.round(validSum)) : end;
  } else {
    start = end;
  }

  const contactOk =
    typeof parsed.contactOk === "boolean" ? parsed.contactOk : null;
  const normalizedSource =
    typeof source === "string" && source.startsWith("ble_hr:")
      ? source
      : normalizeBleSource(source);

  return [start, end, parsed.bpm, rrMs, contactOk, normalizedSource];
}

function validateRecordTuple(record) {
  if (!Array.isArray(record) || record.length !== 6) {
    throw new BleHrParseError(
      "ERR_INVALID_RECORD",
      "Correlation record must be a 6-tuple [start, end, bpm, rrMs, contactOk, source]",
    );
  }

  const [start, end, bpm, rrMs, contactOk, source] = record;
  if (
    !Number.isFinite(start) ||
    !Number.isFinite(end) ||
    start > end ||
    !Number.isFinite(bpm) ||
    !Array.isArray(rrMs) ||
    (contactOk !== null && typeof contactOk !== "boolean") ||
    typeof source !== "string"
  ) {
    throw new BleHrParseError(
      "ERR_INVALID_RECORD",
      "Correlation record contains invalid field types or start > end",
    );
  }
}

/**
 * Determine whether a 6-tuple record should be gated from live HR correlation.
 * Returns null if valid, or "no_contact" | "invalid_bpm".
 */
export function getHrGatingReason(record) {
  validateRecordTuple(record);
  const [, , bpm, , contactOk] = record;
  if (contactOk === false) return "no_contact";
  if (bpm <= 0 || bpm > 300) return "invalid_bpm";
  return null;
}

/**
 * Adapt a canonical 6-tuple [start, end, bpm, rrMs, contactOk, source] to the
 * 4-tuple [start, end, bpm, source] contract consumed by mirrxor.com's
 * wearable correlation pipeline (`webapp/public/wearables.js` `compareWatch`).
 *
 * Returns null for gated readings (contactOk === false or bpm <= 0 || bpm > 300)
 * unless `{ includeInvalid: true }` is explicitly passed.
 */
export function toWearableTuple(record, options = {}) {
  const includeInvalid = options.includeInvalid ?? false;
  validateRecordTuple(record);
  if (!includeInvalid && getHrGatingReason(record) !== null) {
    return null;
  }
  const [start, end, bpm, , , source] = record;
  return [start, end, bpm, source];
}

/**
 * Convert `[start, end, bpm, source]` wearable tuples into `{ timestampMs, bpm, source }`
 * samples using the exact window-clipping midpoint transform from
 * `webapp/public/wearables.js` `compareWatch(rows)`.
 */
export function wearableTuplesToCorrelationSamples(tuples, windowBounds) {
  if (!Array.isArray(tuples) || !windowBounds?.start || !windowBounds?.end) {
    return [];
  }
  const winStart = windowBounds.start.wall;
  const winEnd = windowBounds.end.wall;
  return tuples
    .filter(([start, end]) => start <= winEnd && end >= winStart)
    .map(([start, end, bpm, source]) => ({
      timestampMs: (Math.max(start, winStart) + Math.min(end, winEnd)) / 2,
      bpm,
      source,
    }));
}

/**
 * Adapt a canonical [start, end, bpm, rrMs, contactOk, source] tuple to the
 * { timestampMs, bpm, ... } sample shape consumed by mirrxor.com's correlate().
 *
 * Returns null for invalid/no-contact readings (bpm <= 0, bpm > 300, or
 * contactOk === false) unless { includeInvalid: true } is passed.
 */
export function toCorrelationSample(record, options = {}) {
  const includeInvalid = options.includeInvalid ?? false;
  validateRecordTuple(record);

  const [start, end, bpm, rrMs, contactOk, source] = record;
  if (!includeInvalid && getHrGatingReason(record) !== null) {
    return null;
  }

  return {
    timestampMs: end,
    startMs: start,
    endMs: end,
    bpm,
    rrMs: [...rrMs],
    contactOk,
    source,
  };
}

/**
 * Pure feature detection for Web Bluetooth with graceful Safari/iOS/Firefox/HTTP
 * fallback guidance. Never throws.
 */
export function detectWebBluetoothSupport(env = globalThis) {
  try {
    if (!env || typeof env !== "object") {
      return {
        supported: false,
        reason: "api_unavailable",
        fallback: "shortcut_or_import",
        message:
          "Web Bluetooth is unavailable in this environment. Import a wearable file or use Apple Watch Shortcut.",
      };
    }

    const loc = env.location ?? {};
    const secure =
      typeof env.isSecureContext === "boolean"
        ? env.isSecureContext
        : loc.protocol === "https:" ||
          loc.hostname === "localhost" ||
          loc.hostname === "127.0.0.1" ||
          loc.hostname === "::1";

    if (!secure) {
      return {
        supported: false,
        reason: "insecure_context",
        fallback: "shortcut_or_import",
        message:
          "Web Bluetooth requires HTTPS (or localhost). Open mirrxor.com over HTTPS or use delayed wearable import.",
      };
    }

    const nav = env.navigator ?? {};
    const ua = String(nav.userAgent ?? "");
    const hasRequestDevice =
      typeof nav.bluetooth?.requestDevice === "function";

    if (!hasRequestDevice) {
      const isIOS = /iPhone|iPad|iPod/i.test(ua);
      const isSafari =
        /Safari/i.test(ua) &&
        !/Chrome|Chromium|CriOS|Edg|OPR|Firefox|FxiOS|Android/i.test(ua);

      if (isIOS || isSafari) {
        return {
          supported: false,
          reason: "safari_unsupported",
          fallback: "shortcut_or_import",
          message:
            "Safari and iOS browsers do not support Web Bluetooth. Use Chrome or Edge on macOS/Android, or use Apple Watch Shortcut / local export.",
        };
      }

      return {
        supported: false,
        reason: "api_unavailable",
        fallback: "shortcut_or_import",
        message:
          "This browser does not support Web Bluetooth. Use Chrome or Edge on macOS/Android, or use delayed wearable import.",
      };
    }

    return {
      supported: true,
      reason: "available",
      fallback: null,
      message: "Web Bluetooth Heart Rate (0x180D) is available.",
    };
  } catch {
    return {
      supported: false,
      reason: "api_unavailable",
      fallback: "shortcut_or_import",
      message:
        "Web Bluetooth check failed safely. Fall back to Apple Watch Shortcut or local wearable export.",
    };
  }
}

/**
 * Async availability probe combining detectWebBluetoothSupport() with
 * navigator.bluetooth.getAvailability() when present.
 */
export async function probeBluetoothAvailability(env = globalThis) {
  const base = detectWebBluetoothSupport(env);
  if (!base.supported) return base;
  const bt = env?.navigator?.bluetooth;
  if (typeof bt?.getAvailability === "function") {
    try {
      const available = await bt.getAvailability();
      if (!available) {
        return {
          supported: false,
          reason: "bluetooth_unavailable",
          fallback: "shortcut_or_import",
          message:
            "No Bluetooth adapter is currently available on this device. Enable Bluetooth or use delayed wearable import.",
        };
      }
    } catch {
      return {
        supported: false,
        reason: "bluetooth_unavailable",
        fallback: "shortcut_or_import",
        message:
          "Bluetooth adapter availability could not be verified. Check browser permissions or use delayed wearable import.",
      };
    }
  }
  return base;
}

/**
 * Reconnect-safe Web Bluetooth GATT Heart Rate client (0x180D / 0x2A37).
 * Uses injected clock/timers/bluetooth for deterministic offline testing.
 */
export function createBleHrClient(options = {}) {
  const env = options.env ?? globalThis;
  const bluetooth = options.bluetooth ?? env?.navigator?.bluetooth;
  const now = options.now ?? (() => Date.now());
  const setTimer = options.setTimer ?? ((fn, ms) => setTimeout(fn, ms));
  const clearTimer = options.clearTimer ?? ((id) => clearTimeout(id));
  const maxReconnectAttempts = options.maxReconnectAttempts ?? 3;
  const baseReconnectDelayMs = options.baseReconnectDelayMs ?? 1000;
  const maxReconnectDelayMs = options.maxReconnectDelayMs ?? 8000;
  const maxGapMs = options.maxGapMs ?? DEFAULT_MAX_GAP_MS;
  const retentionMs = options.retentionMs ?? DEFAULT_RETENTION_MS;
  const strict = options.strict ?? true;
  const readBodySensorLocation = options.readBodySensorLocation ?? false;
  const onReading = options.onReading ?? (() => {});
  const onStateChange = options.onStateChange ?? (() => {});
  const onError = options.onError ?? (() => {});

  let state = "idle";
  let device = null;
  let characteristic = null;
  let source = "ble_hr:generic";
  let bodySensorLocation = null;
  let prevEndMs = null;
  let manualDisconnect = false;
  let reconnectTimer = null;
  let reconnectAttempt = 0;
  let reconnectCount = 0;
  let sessionToken = 0;
  let parseErrors = 0;
  const records = [];

  function setState(next, meta = {}) {
    state = next;
    onStateChange({ state: next, source, bodySensorLocation, ...meta });
  }

  function clearPendingTimer() {
    if (reconnectTimer !== null) {
      clearTimer(reconnectTimer);
      reconnectTimer = null;
    }
  }

  function pruneRecords(latestEndMs) {
    if (
      !Number.isFinite(retentionMs) ||
      retentionMs === Infinity ||
      records.length === 0
    ) {
      return;
    }
    const cutoff = latestEndMs - retentionMs;
    let drop = 0;
    while (drop < records.length && records[drop][1] < cutoff) {
      drop += 1;
    }
    if (drop > 0) {
      records.splice(0, drop);
    }
  }

  function detachCharacteristic() {
    if (characteristic) {
      try {
        characteristic.removeEventListener(
          "characteristicvaluechanged",
          handleValueChanged,
        );
      } catch {
        // Ignore teardown errors on already-detached GATT objects.
      }
      characteristic = null;
    }
  }

  function handleValueChanged(event) {
    if (manualDisconnect || state === "disconnected") return;
    const value = event?.target?.value ?? event?.value;
    try {
      const parsed = parseHeartRateMeasurement(value, { strict });
      const endMs = now();
      const record = toCorrelationRecord(parsed, {
        endMs,
        prevEndMs,
        source,
        maxGapMs,
      });
      prevEndMs = record[1];
      records.push(record);
      pruneRecords(record[1]);
      const wearableTuple = toWearableTuple(record);
      const sample = toCorrelationSample(record);
      onReading({ parsed, record, wearableTuple, sample });
    } catch (err) {
      parseErrors += 1;
      onError(err);
    }
  }

  async function subscribeGatt(targetDevice, token) {
    const server = await targetDevice.gatt.connect();
    if (token !== sessionToken || manualDisconnect) {
      try {
        targetDevice.gatt.disconnect();
      } catch {
        // Ignore disconnect error after cancellation.
      }
      return false;
    }
    const service = await server.getPrimaryService(HEART_RATE_SERVICE_UUID);
    if (token !== sessionToken || manualDisconnect) return false;

    if (readBodySensorLocation && bodySensorLocation === null) {
      try {
        const bslChar = await service.getCharacteristic(
          BODY_SENSOR_LOCATION_UUID,
        );
        if (bslChar && typeof bslChar.readValue === "function") {
          const bslView = await bslChar.readValue();
          if (token !== sessionToken || manualDisconnect) return false;
          bodySensorLocation = parseBodySensorLocation(bslView).location;
        }
      } catch {
        // Optional characteristic (0x2A38); absence is non-fatal.
      }
    }

    const char = await service.getCharacteristic(HEART_RATE_MEASUREMENT_UUID);
    if (token !== sessionToken || manualDisconnect) return false;

    detachCharacteristic();
    characteristic = char;
    characteristic.addEventListener(
      "characteristicvaluechanged",
      handleValueChanged,
    );
    await characteristic.startNotifications();
    if (token !== sessionToken || manualDisconnect) {
      detachCharacteristic();
      try {
        await char.stopNotifications?.();
      } catch {
        // Ignore stopNotifications error after cancellation.
      }
      return false;
    }
    return true;
  }

  function scheduleReconnect(token) {
    if (manualDisconnect || token !== sessionToken || !device) return;
    if (reconnectAttempt >= maxReconnectAttempts) {
      setState("disconnected", {
        reason: "reconnect_exhausted",
        attempts: reconnectAttempt,
      });
      return;
    }
    reconnectAttempt += 1;
    const delayMs = Math.min(
      baseReconnectDelayMs * 2 ** (reconnectAttempt - 1),
      maxReconnectDelayMs,
    );
    setState("reconnecting", { attempt: reconnectAttempt, delayMs });

    clearPendingTimer();
    reconnectTimer = setTimer(async () => {
      reconnectTimer = null;
      if (manualDisconnect || token !== sessionToken || !device) return;
      try {
        const ok = await subscribeGatt(device, token);
        if (!ok) return;
        const succeededAttempt = reconnectAttempt;
        reconnectAttempt = 0;
        reconnectCount += 1;
        setState("connected", {
          reconnected: true,
          attempt: succeededAttempt,
        });
      } catch (err) {
        onError(err);
        scheduleReconnect(token);
      }
    }, delayMs);
  }

  function handleGattDisconnected() {
    detachCharacteristic();
    if (manualDisconnect) {
      setState("disconnected", { reason: "user_disconnect" });
      return;
    }
    scheduleReconnect(sessionToken);
  }

  async function connect() {
    if (
      state === "connecting" ||
      state === "connected" ||
      state === "reconnecting"
    ) {
      return { ok: false, code: "ERR_ALREADY_ACTIVE", state };
    }

    const effectiveEnv = options.bluetooth
      ? {
          isSecureContext: env?.isSecureContext ?? true,
          navigator: {
            ...(env?.navigator ?? {}),
            bluetooth,
          },
          location: env?.location,
        }
      : env;

    const support = detectWebBluetoothSupport(effectiveEnv);
    if (!support.supported) {
      return { ok: false, code: "ERR_UNSUPPORTED", fallback: support };
    }

    manualDisconnect = false;
    reconnectAttempt = 0;
    bodySensorLocation = null;
    const token = ++sessionToken;
    setState("connecting");

    try {
      const requested = await bluetooth.requestDevice({
        filters: [{ services: [HEART_RATE_SERVICE_UUID] }],
      });
      if (token !== sessionToken || manualDisconnect) {
        return { ok: false, code: "ERR_DISCONNECTED" };
      }

      if (device) {
        try {
          device.removeEventListener(
            "gattserverdisconnected",
            handleGattDisconnected,
          );
        } catch {
          // Ignore old device teardown error.
        }
      }

      device = requested;
      source = normalizeBleSource(device?.name);
      device.addEventListener("gattserverdisconnected", handleGattDisconnected);

      const subscribed = await subscribeGatt(device, token);
      if (!subscribed) {
        try {
          device.removeEventListener(
            "gattserverdisconnected",
            handleGattDisconnected,
          );
        } catch {
          // Ignore teardown error.
        }
        return { ok: false, code: "ERR_DISCONNECTED" };
      }

      setState("connected", { reconnected: false });
      return { ok: true, source, bodySensorLocation };
    } catch (err) {
      if (device) {
        try {
          device.removeEventListener(
            "gattserverdisconnected",
            handleGattDisconnected,
          );
        } catch {
          // Ignore teardown error.
        }
      }
      if (err?.name === "NotFoundError") {
        setState("idle", { reason: "user_cancelled" });
        return { ok: false, cancelled: true, code: "ERR_USER_CANCELLED" };
      }
      onError(err);
      setState("idle", { reason: "connect_failed" });
      return {
        ok: false,
        code: err?.name || "ERR_CONNECT_FAILED",
        error: err,
      };
    }
  }

  async function disconnect() {
    manualDisconnect = true;
    sessionToken += 1;
    clearPendingTimer();

    const activeChar = characteristic;
    detachCharacteristic();
    if (activeChar && typeof activeChar.stopNotifications === "function") {
      try {
        await activeChar.stopNotifications();
      } catch {
        // Device may already be disconnected.
      }
    }

    if (device) {
      try {
        device.removeEventListener(
          "gattserverdisconnected",
          handleGattDisconnected,
        );
      } catch {
        // Ignore teardown error.
      }
      try {
        if (device.gatt?.connected) {
          device.gatt.disconnect();
        }
      } catch {
        // Ignore GATT disconnect error.
      }
    }

    prevEndMs = null;
    reconnectAttempt = 0;
    setState("disconnected", { reason: "user_disconnect" });
  }

  return {
    connect,
    disconnect,
    getState: () => state,
    getSource: () => source,
    getBodySensorLocation: () => bodySensorLocation,
    getParseErrorCount: () => parseErrors,
    getReconnectCount: () => reconnectCount,
    getRecords: () =>
      records.map((r) => [r[0], r[1], r[2], [...r[3]], r[4], r[5]]),
    getWearableTuples: (opts = {}) =>
      records.map((r) => toWearableTuple(r, opts)).filter(Boolean),
    getCorrelationSamples: (opts = {}) =>
      records.map((r) => toCorrelationSample(r, opts)).filter(Boolean),
    clearRecords: () => {
      records.length = 0;
      prevEndMs = null;
    },
  };
}
