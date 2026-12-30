import assert from "node:assert/strict";
import test from "node:test";
import {
  BLE_HR_PROFILE,
  BODY_SENSOR_LOCATION_UUID,
  BleHrParseError,
  HEART_RATE_MEASUREMENT_UUID,
  HEART_RATE_SERVICE_UUID,
  RR_TICK_MS,
  createBleHrClient,
  decodeRrTicksToMs,
  detectWebBluetoothSupport,
  normalizeBleSource,
  parseBodySensorLocation,
  parseHeartRateMeasurement,
  probeBluetoothAvailability,
  reconstructBeatTimestampsMs,
  toCorrelationRecord,
  toCorrelationSample,
} from "./ble_hr_parser.mjs";

function bytes(...hexOrNums) {
  return new Uint8Array(hexOrNums);
}

function viewOf(...nums) {
  const u8 = new Uint8Array(nums);
  return new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
}

/**
 * Minimal deterministic EventTarget-like mock for Web Bluetooth GATT testing.
 */
function createMockEventTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      listeners.get(type)?.delete(fn);
    },
    dispatchEvent(type, event = {}) {
      for (const fn of [...(listeners.get(type) ?? [])]) {
        fn(event);
      }
    },
    listenerCount(type) {
      return listeners.get(type)?.size ?? 0;
    },
  };
}

function createMockBleStack({
  deviceName = "Polar H10 9A4F2C11",
  failConnectCount = 0,
  requestDeviceError = null,
} = {}) {
  let connectAttempts = 0;
  let lastRequestOptions = null;
  let notificationsStarted = 0;
  let notificationsStopped = 0;
  let disconnectCalls = 0;

  const charTarget = createMockEventTarget();
  const characteristic = {
    uuid: HEART_RATE_MEASUREMENT_UUID,
    addEventListener: charTarget.addEventListener,
    removeEventListener: charTarget.removeEventListener,
    listenerCount: charTarget.listenerCount,
    async startNotifications() {
      notificationsStarted += 1;
      return characteristic;
    },
    async stopNotifications() {
      notificationsStopped += 1;
      return characteristic;
    },
    emitValue(u8) {
      const value = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
      charTarget.dispatchEvent("characteristicvaluechanged", {
        target: { value },
      });
    },
  };

  const service = {
    uuid: HEART_RATE_SERVICE_UUID,
    async getCharacteristic(uuid) {
      assert.equal(uuid, HEART_RATE_MEASUREMENT_UUID);
      return characteristic;
    },
  };

  const deviceTarget = createMockEventTarget();
  const gatt = {
    connected: false,
    async connect() {
      connectAttempts += 1;
      if (connectAttempts <= failConnectCount) {
        throw new Error(`Simulated GATT connect failure #${connectAttempts}`);
      }
      gatt.connected = true;
      return {
        async getPrimaryService(uuid) {
          assert.equal(uuid, HEART_RATE_SERVICE_UUID);
          return service;
        },
      };
    },
    disconnect() {
      disconnectCalls += 1;
      const wasConnected = gatt.connected;
      gatt.connected = false;
      if (wasConnected) {
        deviceTarget.dispatchEvent("gattserverdisconnected", { target: device });
      }
    },
  };

  const device = {
    name: deviceName,
    gatt,
    addEventListener: deviceTarget.addEventListener,
    removeEventListener: deviceTarget.removeEventListener,
    listenerCount: deviceTarget.listenerCount,
    simulateUnexpectedDrop() {
      gatt.connected = false;
      deviceTarget.dispatchEvent("gattserverdisconnected", { target: device });
    },
  };

  const bluetooth = {
    async requestDevice(opts) {
      lastRequestOptions = opts;
      if (requestDeviceError) throw requestDeviceError;
      return device;
    },
    async getAvailability() {
      return true;
    },
  };

  return {
    bluetooth,
    device,
    characteristic,
    stats: () => ({
      connectAttempts,
      lastRequestOptions,
      notificationsStarted,
      notificationsStopped,
      disconnectCalls,
    }),
  };
}

function createFakeScheduler() {
  let nextId = 1;
  const tasks = new Map();
  return {
    setTimer(fn, delayMs) {
      const id = nextId++;
      tasks.set(id, { id, fn, delayMs });
      return id;
    },
    clearTimer(id) {
      tasks.delete(id);
    },
    pending() {
      return [...tasks.values()].map(({ id, delayMs }) => ({ id, delayMs }));
    },
    async runNext() {
      const first = tasks.values().next().value;
      if (!first) return false;
      tasks.delete(first.id);
      await first.fn();
      return true;
    },
  };
}

// ============================================================================
// Preregistered Byte-Level Test Vectors (TV-01 .. TV-16)
// ============================================================================

test("TV-01: minimal 8-bit HR, contact unsupported (00), no EE, no RR", () => {
  const res = parseHeartRateMeasurement(viewOf(0x00, 0x48));
  assert.equal(res.hrFormat, "uint8");
  assert.equal(res.bpm, 72);
  assert.equal(res.plausibleBpm, true);
  assert.equal(res.contactBits, 0);
  assert.equal(res.contactSupported, false);
  assert.equal(res.contactDetected, null);
  assert.equal(res.contactOk, null);
  assert.equal(res.energyPresent, false);
  assert.equal(res.energyExpendedKj, null);
  assert.equal(res.rrPresent, false);
  assert.deepEqual(res.rrIntervalsRaw, []);
  assert.deepEqual(res.rrMs, []);
  assert.equal(res.reservedFlags, 0);
  assert.equal(res.trailingBytes, 0);
});

test("TV-02: 8-bit HR, contact bits 01 (bit2=0) still treated as unsupported per SIG", () => {
  const res = parseHeartRateMeasurement(bytes(0x02, 0x3c));
  assert.equal(res.bpm, 60);
  assert.equal(res.contactBits, 1);
  assert.equal(res.contactSupported, false);
  assert.equal(res.contactDetected, null);
  assert.equal(res.contactOk, null);
});

test("TV-03: 8-bit HR, contact supported & NOT detected (10), zero BPM strap-off", () => {
  const res = parseHeartRateMeasurement(bytes(0x04, 0x00));
  assert.equal(res.bpm, 0);
  assert.equal(res.plausibleBpm, false);
  assert.equal(res.contactBits, 2);
  assert.equal(res.contactSupported, true);
  assert.equal(res.contactDetected, false);
  assert.equal(res.contactOk, false);
});

test("TV-04: 8-bit HR, contact detected (11), 1 RR = 1024 ticks -> exact 1000 ms", () => {
  const res = parseHeartRateMeasurement(bytes(0x16, 0x3c, 0x00, 0x04));
  assert.equal(res.bpm, 60);
  assert.equal(res.contactSupported, true);
  assert.equal(res.contactDetected, true);
  assert.equal(res.contactOk, true);
  assert.equal(res.rrPresent, true);
  assert.deepEqual(res.rrIntervalsRaw, [1024]);
  assert.deepEqual(res.rrMs, [1000]);
});

test("TV-05: 16-bit HR LE = 260 bpm (>255), contact detected (11)", () => {
  const res = parseHeartRateMeasurement(bytes(0x07, 0x04, 0x01));
  assert.equal(res.hrFormat, "uint16");
  assert.equal(res.bpm, 260);
  assert.equal(res.plausibleBpm, false);
  assert.equal(res.contactOk, true);
});

test("TV-06: 16-bit HR LE = 78 bpm, contact detected (11), Energy Expended = 412 kJ", () => {
  const res = parseHeartRateMeasurement(bytes(0x0f, 0x4e, 0x00, 0x9c, 0x01));
  assert.equal(res.hrFormat, "uint16");
  assert.equal(res.bpm, 78);
  assert.equal(res.plausibleBpm, true);
  assert.equal(res.contactOk, true);
  assert.equal(res.energyPresent, true);
  assert.equal(res.energyExpendedKj, 412);
  assert.deepEqual(res.rrMs, []);
});

test("TV-07: all fields enabled (16-bit HR=142, EE=1025 kJ, 3 exact RR intervals)", () => {
  const res = parseHeartRateMeasurement(
    bytes(0x1f, 0x8e, 0x00, 0x01, 0x04, 0xb0, 0x01, 0xb4, 0x01, 0xac, 0x01),
  );
  assert.equal(res.hrFormat, "uint16");
  assert.equal(res.bpm, 142);
  assert.equal(res.contactOk, true);
  assert.equal(res.energyExpendedKj, 1025);
  assert.deepEqual(res.rrIntervalsRaw, [432, 436, 428]);
  assert.deepEqual(res.rrMs, [421.875, 425.78125, 417.96875]);
});

test("TV-08: 8-bit HR=128 + EE=0 kJ + 2 RR intervals (Polar H10 multi-beat)", () => {
  const res = parseHeartRateMeasurement(
    bytes(0x1e, 0x80, 0x00, 0x00, 0xe0, 0x01, 0xe4, 0x01),
  );
  assert.equal(res.hrFormat, "uint8");
  assert.equal(res.bpm, 128);
  assert.equal(res.energyPresent, true);
  assert.equal(res.energyExpendedKj, 0);
  assert.deepEqual(res.rrIntervalsRaw, [480, 484]);
  assert.deepEqual(res.rrMs, [468.75, 472.65625]);
});

test("TV-09: extreme uint16 RR ticks (65535 and 0) preserve exact IEEE-754 float64", () => {
  const res = parseHeartRateMeasurement(
    bytes(0x10, 0x28, 0xff, 0xff, 0x00, 0x00),
  );
  assert.equal(res.bpm, 40);
  assert.equal(RR_TICK_MS, 0.9765625);
  assert.deepEqual(res.rrIntervalsRaw, [65535, 0]);
  assert.deepEqual(res.rrMs, [63999.0234375, 0]);
});

test("TV-10: non-zero RFU bits (5-7) preserved for forward compatibility", () => {
  const res = parseHeartRateMeasurement(bytes(0xe6, 0x46));
  assert.equal(res.bpm, 70);
  assert.equal(res.contactOk, true);
  assert.equal(res.reservedFlags, 7);
});

test("TV-11: DataView with non-zero byteOffset and shorter byteLength ignores outer buffer", () => {
  const backing = new Uint8Array([0xff, 0xff, 0x16, 0x4b, 0x00, 0x04, 0xaa]);
  const slicedView = new DataView(backing.buffer, 2, 4);
  const res = parseHeartRateMeasurement(slicedView);
  assert.equal(res.bpm, 75);
  assert.equal(res.contactOk, true);
  assert.deepEqual(res.rrMs, [1000]);
  assert.equal(res.byteLength, 4);

  // Also test raw ArrayBuffer input directly.
  const exactBuf = backing.slice(2, 6).buffer;
  assert.equal(parseHeartRateMeasurement(exactBuf).bpm, 75);
});

test("TV-12: empty and 1-byte packets throw ERR_PACKET_TOO_SHORT", () => {
  for (const input of [bytes(), bytes(0x00)]) {
    assert.throws(
      () => parseHeartRateMeasurement(input),
      (err) => err instanceof BleHrParseError && err.code === "ERR_PACKET_TOO_SHORT",
    );
  }
  assert.throws(
    () => parseHeartRateMeasurement(null),
    (err) => err instanceof BleHrParseError && err.code === "ERR_INVALID_INPUT",
  );
});

test("TV-13: 16-bit HR flag with only 2 bytes throws ERR_TRUNCATED_HR16", () => {
  assert.throws(
    () => parseHeartRateMeasurement(bytes(0x01, 0x48)),
    (err) => err instanceof BleHrParseError && err.code === "ERR_TRUNCATED_HR16",
  );
});

test("TV-14: Energy Expended flag with <2 remaining bytes throws ERR_TRUNCATED_ENERGY", () => {
  assert.throws(
    () => parseHeartRateMeasurement(bytes(0x08, 0x48, 0x01)),
    (err) => err instanceof BleHrParseError && err.code === "ERR_TRUNCATED_ENERGY",
  );
});

test("TV-15: RR flag with 0 or odd RR bytes throws ERR_MISSING_RR / ERR_ODD_RR_BYTES", () => {
  assert.throws(
    () => parseHeartRateMeasurement(bytes(0x10, 0x48)),
    (err) => err instanceof BleHrParseError && err.code === "ERR_MISSING_RR",
  );
  assert.throws(
    () => parseHeartRateMeasurement(bytes(0x10, 0x48, 0x00, 0x04, 0x01)),
    (err) => err instanceof BleHrParseError && err.code === "ERR_ODD_RR_BYTES",
  );
});

test("TV-16: unexpected trailing bytes rejected in strict mode, counted when strict:false", () => {
  assert.throws(
    () => parseHeartRateMeasurement(bytes(0x00, 0x48, 0x99)),
    (err) => err instanceof BleHrParseError && err.code === "ERR_TRAILING_BYTES",
  );
  const relaxed = parseHeartRateMeasurement(bytes(0x00, 0x48, 0x99), {
    strict: false,
  });
  assert.equal(relaxed.bpm, 72);
  assert.equal(relaxed.trailingBytes, 1);
});

test("helper decoders: decodeRrTicksToMs, parseBodySensorLocation, reconstructBeatTimestampsMs", () => {
  assert.equal(decodeRrTicksToMs(512), 500);
  assert.throws(
    () => decodeRrTicksToMs(-1),
    (err) => err.code === "ERR_INVALID_RR_TICK",
  );
  assert.throws(
    () => decodeRrTicksToMs(65536),
    (err) => err.code === "ERR_INVALID_RR_TICK",
  );

  assert.equal(BODY_SENSOR_LOCATION_UUID, 0x2a38);
  assert.deepEqual(parseBodySensorLocation(bytes(1)), {
    code: 1,
    location: "chest",
  });
  assert.deepEqual(parseBodySensorLocation(bytes(2)), {
    code: 2,
    location: "wrist",
  });
  assert.deepEqual(parseBodySensorLocation(bytes(99)), {
    code: 99,
    location: "reserved",
  });

  // Oldest beat first, newest beat ends at packet endMs.
  const beats = reconstructBeatTimestampsMs(10_000, [800, 820]);
  assert.equal(beats.length, 2);
  assert.deepEqual(beats[0], {
    beatIndex: 0,
    intervalMs: 800,
    approxStartMs: 8380,
    approxEndMs: 9180,
    plausibleRr: true,
  });
  assert.deepEqual(beats[1], {
    beatIndex: 1,
    intervalMs: 820,
    approxStartMs: 9180,
    approxEndMs: 10000,
    plausibleRr: true,
  });
});

// ============================================================================
// Source Normalization & Correlation Contract (EC-05)
// ============================================================================

test("EC-05a: normalizeBleSource strips serial numbers and PII across supported straps", () => {
  assert.equal(normalizeBleSource("Polar H10 9A4F2C11"), "ble_hr:polar_h10");
  assert.equal(
    normalizeBleSource("Polar Sense 0B312A"),
    "ble_hr:polar_verity_sense",
  );
  assert.equal(
    normalizeBleSource("Polar Verity Sense 1234"),
    "ble_hr:polar_verity_sense",
  );
  assert.equal(normalizeBleSource("HRM-Pro Plus 55210"), "ble_hr:garmin");
  assert.equal(normalizeBleSource("Forerunner 965"), "ble_hr:garmin");
  assert.equal(normalizeBleSource("TICKR X 8F12"), "ble_hr:wahoo_tickr");
  assert.equal(normalizeBleSource("Coospo HW9-4412"), "ble_hr:coospo");
  assert.equal(normalizeBleSource("H808S-90123"), "ble_hr:coospo");
  assert.equal(normalizeBleSource("Alice's Personal Strap"), "ble_hr:generic");
  assert.equal(normalizeBleSource(""), "ble_hr:generic");
  assert.equal(normalizeBleSource(undefined), "ble_hr:generic");
});

test("EC-05b: [start, end, bpm, rrMs, contactOk, source] tuple invariants and gap clamping", () => {
  const base = Date.parse("2026-12-29T16:00:00Z");

  // First packet with RR: start derived from valid RR sum.
  const p1 = parseHeartRateMeasurement(bytes(0x16, 72, 0x55, 0x03)); // 853 ticks = 833.0078125 ms
  const r1 = toCorrelationRecord(p1, {
    endMs: base + 1000,
    prevEndMs: null,
    source: "Polar H10 AB12",
  });
  assert.deepEqual(r1, [
    base + 1000 - 833,
    base + 1000,
    72,
    [833.0078125],
    true,
    "ble_hr:polar_h10",
  ]);

  // Second contiguous packet (+1000 ms <= 5000 ms): start = prevEnd.
  const p2 = parseHeartRateMeasurement(bytes(0x16, 73, 0x48, 0x03)); // 840 ticks = 820.3125 ms
  const r2 = toCorrelationRecord(p2, {
    endMs: base + 2000,
    prevEndMs: r1[1],
    source: r1[5],
  });
  assert.equal(r2[0], base + 1000);
  assert.equal(r2[1], base + 2000);

  // Packet after 12 s outage (> maxGapMs = 5000): must NOT stretch start across outage.
  const r3 = toCorrelationRecord(p2, {
    endMs: base + 14000,
    prevEndMs: r2[1],
    source: r2[5],
  });
  assert.equal(r3[1], base + 14000);
  assert.equal(r3[0], base + 14000 - 820);
  assert.ok(r3[1] - r3[0] < 1000);

  // Packet without RR and no prior reading: instantaneous start === end.
  const pNoRr = parseHeartRateMeasurement(bytes(0x00, 68));
  const rNoRr = toCorrelationRecord(pNoRr, { endMs: base + 5000 });
  assert.deepEqual(rNoRr, [
    base + 5000,
    base + 5000,
    68,
    [],
    null,
    "ble_hr:generic",
  ]);

  // Correlation sample adapter filters contactOk === false and bpm <= 0 by default.
  const s1 = toCorrelationSample(r1);
  assert.deepEqual(s1, {
    timestampMs: base + 1000,
    startMs: base + 167,
    endMs: base + 1000,
    bpm: 72,
    rrMs: [833.0078125],
    contactOk: true,
    source: "ble_hr:polar_h10",
  });

  const dropoutTuple = [base + 2000, base + 3000, 72, [], false, "ble_hr:polar_h10"];
  assert.equal(toCorrelationSample(dropoutTuple), null);
  assert.equal(
    toCorrelationSample(dropoutTuple, { includeInvalid: true }).contactOk,
    false,
  );

  const zeroBpmTuple = [base + 2000, base + 3000, 0, [], true, "ble_hr:polar_h10"];
  assert.equal(toCorrelationSample(zeroBpmTuple), null);

  // Unsupported contact (contactOk: null) with valid BPM is accepted.
  assert.equal(toCorrelationSample(rNoRr).bpm, 68);
  assert.equal(toCorrelationSample(rNoRr).contactOk, null);

  // Malformed tuple (start > end) throws.
  assert.throws(
    () => toCorrelationSample([base + 5000, base + 4000, 70, [], true, "ble_hr:generic"]),
    (err) => err instanceof BleHrParseError && err.code === "ERR_INVALID_RECORD",
  );
});

// ============================================================================
// Safari / Non-Web-Bluetooth Graceful Fallback (EC-03)
// ============================================================================

test("EC-03: graceful Web Bluetooth detection across Safari, iOS, Firefox, HTTP, and Chrome", async () => {
  // macOS Safari (no navigator.bluetooth)
  const macSafari = detectWebBluetoothSupport({
    isSecureContext: true,
    navigator: {
      userAgent:
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.2 Safari/605.1.15",
    },
  });
  assert.equal(macSafari.supported, false);
  assert.equal(macSafari.reason, "safari_unsupported");
  assert.equal(macSafari.fallback, "shortcut_or_import");

  // iOS Chrome (WebKit engine, no Web Bluetooth)
  const iosChrome = detectWebBluetoothSupport({
    isSecureContext: true,
    navigator: {
      userAgent:
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.0.0 Mobile/15E148 Safari/604.1",
    },
  });
  assert.equal(iosChrome.supported, false);
  assert.equal(iosChrome.reason, "safari_unsupported");

  // Firefox desktop
  const firefox = detectWebBluetoothSupport({
    isSecureContext: true,
    navigator: {
      userAgent:
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0",
    },
  });
  assert.equal(firefox.supported, false);
  assert.equal(firefox.reason, "api_unavailable");

  // Insecure HTTP origin
  const httpChrome = detectWebBluetoothSupport({
    isSecureContext: false,
    location: { protocol: "http:", hostname: "mirrxor.com" },
    navigator: {
      userAgent: "Chrome/131.0.0.0 Safari/537.36",
      bluetooth: { requestDevice: async () => ({}) },
    },
  });
  assert.equal(httpChrome.supported, false);
  assert.equal(httpChrome.reason, "insecure_context");

  // Supported Chrome over HTTPS
  const httpsChrome = detectWebBluetoothSupport({
    isSecureContext: true,
    navigator: {
      userAgent:
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
      bluetooth: {
        requestDevice: async () => ({}),
        getAvailability: async () => true,
      },
    },
  });
  assert.equal(httpsChrome.supported, true);
  assert.equal(httpsChrome.reason, "available");
  assert.equal(httpsChrome.fallback, null);

  // Adapter unavailable via getAvailability() === false
  const noAdapter = await probeBluetoothAvailability({
    isSecureContext: true,
    navigator: {
      userAgent: "Chrome/131.0.0.0 Safari/537.36",
      bluetooth: {
        requestDevice: async () => ({}),
        getAvailability: async () => false,
      },
    },
  });
  assert.equal(noAdapter.supported, false);
  assert.equal(noAdapter.reason, "bluetooth_unavailable");

  // Null / hostile env never throws
  assert.equal(detectWebBluetoothSupport(null).supported, false);
  const hostile = Object.defineProperty({}, "navigator", {
    get() {
      throw new Error("denied");
    },
  });
  assert.equal(detectWebBluetoothSupport(hostile).supported, false);

  // Client connect() on Safari fails gracefully without throwing
  const safariClient = createBleHrClient({
    env: {
      isSecureContext: true,
      navigator: {
        userAgent: "Version/18.2 Safari/605.1.15",
      },
    },
  });
  const res = await safariClient.connect();
  assert.equal(res.ok, false);
  assert.equal(res.code, "ERR_UNSUPPORTED");
  assert.equal(res.fallback.reason, "safari_unsupported");
  assert.equal(safariClient.getState(), "idle");
});

// ============================================================================
// Lifecycle, Disconnect/Reconnect & Listener Safety (EC-01, EC-02, EC-04)
// ============================================================================

test("EC-04: user cancelling Web Bluetooth chooser returns cleanly to idle", async () => {
  const cancelErr = new Error("User cancelled the requestDevice() chooser.");
  cancelErr.name = "NotFoundError";
  const stack = createMockBleStack({ requestDeviceError: cancelErr });
  const states = [];
  const client = createBleHrClient({
    bluetooth: stack.bluetooth,
    onStateChange: (s) => states.push(s.state),
  });

  const res = await client.connect();
  assert.equal(res.ok, false);
  assert.equal(res.cancelled, true);
  assert.equal(res.code, "ERR_USER_CANCELLED");
  assert.equal(client.getState(), "idle");
  assert.deepEqual(states, ["connecting", "idle"]);
  assert.deepEqual(stack.stats().lastRequestOptions, {
    filters: [{ services: [HEART_RATE_SERVICE_UUID] }],
  });
});

test("EC-01: unexpected disconnect triggers bounded backoff reconnect with zero duplicate listeners", async () => {
  // First connect succeeds (attempt 1); next connect fails once (attempt 2); attempt 3 succeeds.
  let failOnceOnReconnect = true;
  const stack = createMockBleStack({ deviceName: "Polar H10 7788AA" });
  const origConnect = stack.device.gatt.connect;
  let calls = 0;
  stack.device.gatt.connect = async () => {
    calls += 1;
    if (calls === 2 && failOnceOnReconnect) {
      failOnceOnReconnect = false;
      throw new Error("Transient BLE link timeout");
    }
    return origConnect();
  };

  const scheduler = createFakeScheduler();
  let clock = Date.parse("2026-12-29T16:10:00Z");
  const states = [];
  const readings = [];
  const errors = [];

  const client = createBleHrClient({
    bluetooth: stack.bluetooth,
    now: () => clock,
    setTimer: scheduler.setTimer,
    clearTimer: scheduler.clearTimer,
    maxReconnectAttempts: 3,
    baseReconnectDelayMs: 1000,
    maxReconnectDelayMs: 4000,
    onStateChange: (s) => states.push(s),
    onReading: (r) => readings.push(r),
    onError: (e) => errors.push(e),
  });

  const conn = await client.connect();
  assert.equal(conn.ok, true);
  assert.equal(conn.source, "ble_hr:polar_h10");
  assert.equal(stack.characteristic.listenerCount("characteristicvaluechanged"), 1);

  // Reading 1 before drop
  stack.characteristic.emitValue(bytes(0x16, 70, 0x60, 0x03)); // 864 ticks = 843.75 ms
  assert.equal(readings.length, 1);

  // Malformed packet mid-stream increments parse error count but keeps stream alive
  stack.characteristic.emitValue(bytes(0x10, 70)); // missing RR
  assert.equal(client.getParseErrorCount(), 1);
  assert.equal(errors.length, 1);

  // Unexpected BLE drop
  stack.device.simulateUnexpectedDrop();
  assert.equal(client.getState(), "reconnecting");
  assert.equal(stack.characteristic.listenerCount("characteristicvaluechanged"), 0);
  assert.deepEqual(scheduler.pending(), [{ id: 1, delayMs: 1000 }]);

  // Reconnect attempt 1 fails -> schedules backoff 2000 ms
  clock += 1000;
  await scheduler.runNext();
  assert.equal(client.getState(), "reconnecting");
  assert.deepEqual(scheduler.pending(), [{ id: 2, delayMs: 2000 }]);

  // Reconnect attempt 2 succeeds after 10 s total outage
  clock += 9000;
  await scheduler.runNext();
  assert.equal(client.getState(), "connected");
  assert.equal(stack.characteristic.listenerCount("characteristicvaluechanged"), 1);
  assert.equal(states.at(-1).reconnected, true);

  // Post-reconnect notification must fire EXACTLY ONCE (no duplicate listeners)
  stack.characteristic.emitValue(bytes(0x16, 74, 0x40, 0x03)); // 832 ticks = 812.5 ms
  assert.equal(readings.length, 2);
  // Outage was 10 s (> 5 s maxGapMs), so start is derived from RR, not stretched across outage.
  const [start, end, bpm] = readings[1].record;
  assert.equal(bpm, 74);
  assert.equal(end - start, 813);

  await client.disconnect();
  assert.equal(stack.characteristic.listenerCount("characteristicvaluechanged"), 0);
  assert.equal(stack.device.listenerCount("gattserverdisconnected"), 0);
});

test("EC-01b: reconnect exhaustion transitions cleanly to disconnected", async () => {
  const stack = createMockBleStack({ deviceName: "TICKR 1234" });
  const origConnect = stack.device.gatt.connect;
  let calls = 0;
  stack.device.gatt.connect = async () => {
    calls += 1;
    if (calls >= 2) throw new Error("Out of range");
    return origConnect();
  };

  const scheduler = createFakeScheduler();
  const states = [];
  const client = createBleHrClient({
    bluetooth: stack.bluetooth,
    setTimer: scheduler.setTimer,
    clearTimer: scheduler.clearTimer,
    maxReconnectAttempts: 2,
    baseReconnectDelayMs: 500,
    onStateChange: (s) => states.push(s),
  });

  await client.connect();
  stack.device.simulateUnexpectedDrop();
  assert.equal(scheduler.pending()[0].delayMs, 500);
  await scheduler.runNext();
  assert.equal(scheduler.pending()[0].delayMs, 1000);
  await scheduler.runNext();

  assert.equal(client.getState(), "disconnected");
  assert.equal(states.at(-1).reason, "reconnect_exhausted");
  assert.equal(states.at(-1).attempts, 2);
  assert.equal(scheduler.pending().length, 0);
});

test("EC-02: explicit disconnect() during reconnecting cancels timer and suppresses auto-reconnect", async () => {
  const stack = createMockBleStack({ deviceName: "Garmin HRM-Pro 44" });
  const scheduler = createFakeScheduler();
  const client = createBleHrClient({
    bluetooth: stack.bluetooth,
    setTimer: scheduler.setTimer,
    clearTimer: scheduler.clearTimer,
    maxReconnectAttempts: 3,
    baseReconnectDelayMs: 1000,
  });

  await client.connect();
  stack.device.simulateUnexpectedDrop();
  assert.equal(client.getState(), "reconnecting");
  assert.equal(scheduler.pending().length, 1);

  await client.disconnect();
  assert.equal(client.getState(), "disconnected");
  assert.equal(scheduler.pending().length, 0);
  assert.equal(stack.device.listenerCount("gattserverdisconnected"), 0);
});

// ============================================================================
// End-to-End 1 Hz Synthetic Stream & mirrxor.com 20 s Window Correlation (EC-06)
// ============================================================================

/**
 * Exact reference copy of mirrxor.com's 20 s window midpoint correlation math
 * (from webapp/public/correlation.js) kept local to verify schema parity
 * without touching webapp/ production files.
 */
function correlateReference({ start, end, windows }, samples) {
  if (!end || Math.abs(end.wall - start.wall - (end.mono - start.mono)) > 1000) {
    throw new Error("Clock jump");
  }
  const rows = [
    ...new Map(
      samples
        .filter((r) => r.timestampMs >= start.wall && r.timestampMs <= end.wall)
        .map((r) => [r.timestampMs, r]),
    ).values(),
  ].sort((a, b) => a.timestampMs - b.timestampMs);

  const pairs = [];
  const intervals = [];
  let i = 0;
  for (const [index, r] of rows.entries()) {
    if (index) intervals.push(r.timestampMs - rows[index - 1].timestampMs);
    const t = start.mono + r.timestampMs - start.wall;
    while (i < windows.length && windows[i].mono < t) i++;
    let best;
    for (let j = i; j < windows.length && windows[j].mono <= t + 20000; j++) {
      const w = windows[j];
      if (
        w.mono > end.mono ||
        Math.abs(w.wall - start.wall - (w.mono - start.mono)) > 1000
      ) {
        continue;
      }
      if (!best || Math.abs(w.mono - t - 10000) < Math.abs(best.mono - t - 10000)) {
        best = w;
      }
    }
    if (best) {
      pairs.push({ ...r, camera: best.bpm, difference: best.bpm - r.bpm });
    }
  }
  intervals.sort((a, b) => a - b);
  const mid = Math.floor(intervals.length / 2);
  return {
    source: BLE_HR_PROFILE.label,
    count: rows.length,
    pairs,
    cadence: intervals.length
      ? (intervals[mid] + intervals[(intervals.length - 1) >> 1]) / 2000
      : null,
    mean: pairs.length
      ? pairs.reduce((sum, p) => sum + p.difference, 0) / pairs.length
      : null,
  };
}

test("EC-06: 60 s synthetic 1 Hz Polar H10 stream with dropout + disconnect correlates cleanly with 20 s camera windows", async () => {
  const baseWall = Date.parse("2026-12-29T16:20:00Z");
  const baseMono = 5000;
  let currentWall = baseWall;

  const stack = createMockBleStack({ deviceName: "Polar H10 3C99F0" });
  const scheduler = createFakeScheduler();
  const client = createBleHrClient({
    bluetooth: stack.bluetooth,
    now: () => currentWall,
    setTimer: scheduler.setTimer,
    clearTimer: scheduler.clearTimer,
    baseReconnectDelayMs: 1000,
  });

  await client.connect();

  // Emit 60 s of synthetic 1 Hz Polar H10 packets:
  // - t = 1..21 s: steady 72 bpm, contactOk = true, RR = 853 ticks (~833 ms)
  // - t = 22..29 s: 8 s strap dropout (contactOk = false, bpm = 0)
  // - t = 30..39 s: steady 76 bpm, contactOk = true, RR = 808 ticks (~789 ms)
  // - t = 40..49 s: 10 s BLE disconnect outage
  // - t = 50..60 s: reconnected, 74 bpm, contactOk = true, RR = 830 ticks (~810.5 ms)
  for (let sec = 1; sec <= 60; sec++) {
    currentWall = baseWall + sec * 1000;

    if (sec === 40) {
      stack.device.simulateUnexpectedDrop();
      continue;
    }
    if (sec > 40 && sec < 50) {
      continue;
    }
    if (sec === 50) {
      await scheduler.runNext();
      assert.equal(client.getState(), "connected");
    }

    if (sec >= 22 && sec <= 29) {
      stack.characteristic.emitValue(bytes(0x04, 0x00));
    } else if (sec <= 21) {
      stack.characteristic.emitValue(bytes(0x16, 72, 0x55, 0x03));
    } else if (sec <= 39) {
      stack.characteristic.emitValue(bytes(0x16, 76, 0x28, 0x03));
    } else {
      stack.characteristic.emitValue(bytes(0x16, 74, 0x3e, 0x03));
    }
  }

  const allRecords = client.getRecords();
  // 21 + 8 + 10 + 11 = 50 received packets (10 missed during disconnect)
  assert.equal(allRecords.length, 50);

  // Verify tuple contract invariant on every single emitted record
  for (const rec of allRecords) {
    assert.equal(rec.length, 6);
    const [start, end, bpm, rrMs, contactOk, source] = rec;
    assert.ok(Number.isFinite(start) && Number.isFinite(end) && start <= end);
    assert.ok(Number.isInteger(bpm));
    assert.ok(Array.isArray(rrMs));
    assert.ok(contactOk === true || contactOk === false || contactOk === null);
    assert.equal(source, "ble_hr:polar_h10");
  }

  // Reconnected packet at t = 50 s must NOT span the 10 s BLE outage
  const reconnectRecord = allRecords.find((r) => r[1] === baseWall + 50_000);
  assert.ok(reconnectRecord);
  assert.ok(reconnectRecord[1] - reconnectRecord[0] < 1000);

  // Filtered samples exclude the 8 dropout packets -> 42 valid samples
  const samples = client.getCorrelationSamples();
  assert.equal(samples.length, 42);
  assert.ok(samples.every((s) => s.contactOk === true && s.bpm > 0));

  // Synthetic camera 20 s windows at 20..60 s with +1.0 bpm constant bias
  const windows = [];
  for (let sec = 20; sec <= 60; sec++) {
    const midSec = sec - 10;
    const trueBpm = midSec <= 21 ? 72 : midSec <= 39 ? 76 : 74;
    windows.push({
      wall: baseWall + sec * 1000,
      mono: baseMono + sec * 1000,
      bpm: trueBpm + 1.0,
    });
  }

  const session = {
    start: { wall: baseWall, mono: baseMono },
    end: { wall: baseWall + 60_000, mono: baseMono + 60_000 },
    windows,
  };

  const result = correlateReference(session, samples);
  assert.equal(result.count, 42);
  assert.equal(result.pairs.length, 42);
  assert.equal(result.cadence, 1); // 1 Hz median cadence!
  assert.ok(Number.isFinite(result.mean));
  assert.ok(Math.abs(result.mean - 1.0) < 0.5);
  assert.equal(result.pairs[0].source, "ble_hr:polar_h10");
  assert.ok(Array.isArray(result.pairs[0].rrMs));

  await client.disconnect();
});
