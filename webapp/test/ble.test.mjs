import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { readdirSync } from "node:fs";
import {
  HEART_RATE_MEASUREMENT_UUID,
  HEART_RATE_SERVICE_UUID,
  BODY_SENSOR_LOCATION_UUID,
  detectWebBluetoothSupport,
  normalizeBleSource,
  parseBodySensorLocation,
  parseHeartRateMeasurement,
  reconstructBeatTimestampsMs,
} from "../public/ble_hr_parser.mjs";
import {
  ABSTENTION_REASONS,
  BleRrHrvSession,
  computeHrvFromBleTicks,
  computeHrvFromRr,
} from "../public/rr_hrv_engine.mjs";
import { createBleHrHrvController } from "../public/ble_session_controller.mjs";
import { UNSUPPORTED_NOTICE, bleBridge, formatBleSource } from "../public/ble.js";
import { correlate } from "../public/correlation.js";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";
import { relay } from "../loopback.mjs";

function encodeHrPacket({
  bpm = 72,
  uint16 = false,
  contactSupported = true,
  contactDetected = true,
  energyExpended = null,
  rrTicks = [],
} = {}) {
  let flags = 0;
  if (uint16) flags |= 0x01;
  if (contactSupported) {
    flags |= 0x04;
    if (contactDetected) flags |= 0x02;
  }
  if (energyExpended !== null) flags |= 0x08;
  if (rrTicks.length > 0) flags |= 0x10;
  const len =
    1 +
    (uint16 ? 2 : 1) +
    (energyExpended !== null ? 2 : 0) +
    rrTicks.length * 2;
  const buf = new ArrayBuffer(len);
  const view = new DataView(buf);
  let offset = 0;
  view.setUint8(offset++, flags);
  if (uint16) {
    view.setUint16(offset, bpm, true);
    offset += 2;
  } else {
    view.setUint8(offset++, bpm);
  }
  if (energyExpended !== null) {
    view.setUint16(offset, energyExpended, true);
    offset += 2;
  }
  for (const tick of rrTicks) {
    view.setUint16(offset, tick, true);
    offset += 2;
  }
  return view;
}

function createMockGatt({
  deviceName = "Polar H10 1A2B3C4D",
  bodySensorLocationByte = 1,
} = {}) {
  const deviceListeners = new Map();
  const charListeners = new Map();
  const requestCalls = [];
  let connected = false;
  let notifyActive = false;
  let failNextConnect = 0;

  const addListener = (map, type, fn) => {
    if (!map.has(type)) map.set(type, new Set());
    map.get(type).add(fn);
  };
  const removeListener = (map, type, fn) => {
    map.get(type)?.delete(fn);
  };
  const listenerCount = (map) =>
    [...map.values()].reduce((sum, s) => sum + s.size, 0);

  const hrChar = {
    uuid: HEART_RATE_MEASUREMENT_UUID,
    value: null,
    addEventListener: (t, fn) => addListener(charListeners, t, fn),
    removeEventListener: (t, fn) => removeListener(charListeners, t, fn),
    async startNotifications() {
      notifyActive = true;
    },
    async stopNotifications() {
      notifyActive = false;
    },
  };

  const bslChar = {
    uuid: BODY_SENSOR_LOCATION_UUID,
    async readValue() {
      const view = new DataView(new ArrayBuffer(1));
      view.setUint8(0, bodySensorLocationByte);
      return view;
    },
  };

  const service = {
    uuid: HEART_RATE_SERVICE_UUID,
    async getCharacteristic(uuid) {
      if (uuid === HEART_RATE_MEASUREMENT_UUID) return hrChar;
      if (uuid === BODY_SENSOR_LOCATION_UUID && bodySensorLocationByte != null)
        return bslChar;
      throw Object.assign(new Error("Characteristic not found"), {
        name: "NotFoundError",
      });
    },
  };

  const device = {
    name: deviceName,
    addEventListener: (t, fn) => addListener(deviceListeners, t, fn),
    removeEventListener: (t, fn) => removeListener(deviceListeners, t, fn),
    gatt: {
      get connected() {
        return connected;
      },
      async connect() {
        if (failNextConnect > 0) {
          failNextConnect -= 1;
          throw new Error("Simulated GATT reconnect failure");
        }
        connected = true;
        return {
          async getPrimaryService(uuid) {
            assert.equal(uuid, HEART_RATE_SERVICE_UUID);
            return service;
          },
        };
      },
      disconnect() {
        if (!connected) return;
        connected = false;
        notifyActive = false;
        for (const fn of [...(deviceListeners.get("gattserverdisconnected") ?? [])]) {
          fn({ target: device });
        }
      },
    },
  };

  const bluetooth = {
    async getAvailability() {
      return true;
    },
    async requestDevice(opts) {
      requestCalls.push(opts);
      return device;
    },
  };

  return {
    bluetooth,
    requestCalls,
    emitPacket(pktOpts) {
      if (!connected || !notifyActive) return;
      hrChar.value = encodeHrPacket(pktOpts);
      for (const fn of [
        ...(charListeners.get("characteristicvaluechanged") ?? []),
      ]) {
        fn({ target: hrChar });
      }
    },
    dropLink({ failReconnects = 0 } = {}) {
      failNextConnect = failReconnects;
      connected = false;
      notifyActive = false;
      for (const fn of [...(deviceListeners.get("gattserverdisconnected") ?? [])]) {
        fn({ target: device });
      }
    },
    counts() {
      return {
        deviceListeners: listenerCount(deviceListeners),
        charListeners: listenerCount(charListeners),
        connected,
        notifyActive,
      };
    },
  };
}

function createMockDom() {
  const makeEl = () => {
    const classes = new Set();
    return {
      textContent: "",
      hidden: false,
      disabled: false,
      dataset: {},
      onclick: null,
      classList: {
        toggle(name, force) {
          if (force) classes.add(name);
          else classes.delete(name);
        },
        contains(name) {
          return classes.has(name);
        },
      },
    };
  };
  const ids = [
    "bleNotice",
    "bleControls",
    "bleStatus",
    "bleMetrics",
    "bleHr",
    "bleRmssd",
    "bleSdnn",
    "bleHrv",
    "bleConnect",
    "bleDisconnect",
  ];
  const els = Object.fromEntries(ids.map((id) => [id, makeEl()]));
  els.bleNotice.hidden = true;
  els.bleMetrics.hidden = true;
  els.bleDisconnect.hidden = true;
  return {
    $: (id) => els[id],
    els,
  };
}

test("BLE 0x2A37 / 0x2A38 parser decodes wire framing and strips device PII", () => {
  const raw = encodeHrPacket({
    bpm: 74,
    contactSupported: true,
    contactDetected: true,
    energyExpended: 120,
    rrTicks: [819, 825],
  });
  // Test non-zero byteOffset slice parity.
  const padded = new Uint8Array(raw.byteLength + 4);
  padded.set(new Uint8Array(raw.buffer), 3);
  const sliced = new DataView(padded.buffer, 3, raw.byteLength);
  const parsed = parseHeartRateMeasurement(sliced);
  assert.equal(parsed.bpm, 74);
  assert.equal(parsed.contactOk, true);
  assert.equal(parsed.energyExpendedKj, 120);
  assert.equal(parsed.rrMs.length, 2);
  assert.ok(Math.abs(parsed.rrMs[0] - (819 * 1000) / 1024) < 1e-9);

  const beats = reconstructBeatTimestampsMs(10000, parsed.rrMs);
  assert.equal(beats.length, 2);
  assert.equal(beats[1].approxEndMs, 10000);

  const bsl = new DataView(new ArrayBuffer(1));
  bsl.setUint8(0, 1);
  assert.equal(parseBodySensorLocation(bsl).location, "chest");
  assert.equal(normalizeBleSource("Polar H10 A1B2C3D4"), "ble_hr:polar_h10");
  assert.equal(normalizeBleSource("Jane's HeartTX Watch"), "ble_hr:generic");
  assert.equal(formatBleSource("ble_hr:polar_h10", "chest"), "Polar H10 · chest");
});

test("RR-HRV engine stays fail-closed under 60 s and >10% artifacts and unlocks accurately at >= 60 s", () => {
  const shortTicks = Array.from({ length: 40 }, (_, i) => (i % 2 ? 820 : 800));
  const shortRes = computeHrvFromBleTicks(shortTicks);
  assert.equal(shortRes.valid, false);
  assert.equal(shortRes.rmssdMs, null);
  assert.equal(shortRes.sdnnMs, null);
  assert.ok(
    shortRes.abstentionReasons.includes(
      ABSTENTION_REASONS.INSUFFICIENT_CLEAN_DURATION,
    ),
  );

  // 80 clean sinus-arrhythmia beats (~64 s, ~0.18 Hz RSA): 0% artifacts, exact RMSSD/SDNN parity.
  const rrClean = Array.from(
    { length: 80 },
    (_, i) => 800 + 28 * Math.sin((2 * Math.PI * i) / 7),
  );
  const expectedRmssd = Math.sqrt(
    rrClean
      .slice(1)
      .reduce((acc, v, idx) => acc + (v - rrClean[idx]) ** 2, 0) /
      (rrClean.length - 1),
  );
  const cleanRes = computeHrvFromRr(rrClean);
  assert.equal(cleanRes.valid, true);
  assert.ok(Math.abs(cleanRes.rmssdMs - expectedRmssd) < 1e-6);
  assert.ok(cleanRes.sdnnMs > 16 && cleanRes.sdnnMs < 24);
  assert.equal(cleanRes.artifactFraction, 0);

  // Inject > 10% ectopic artifacts -> must abstain fail-closed.
  const rrNoisy = rrClean.map((v, i) => (i % 5 === 0 ? v * 0.55 : v));
  const noisyRes = computeHrvFromRr(rrNoisy);
  assert.equal(noisyRes.valid, false);
  assert.equal(noisyRes.rmssdMs, null);
  assert.equal(noisyRes.sdnnMs, null);
  assert.ok(
    noisyRes.abstentionReasons.includes(
      ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION,
    ),
  );

  // HR-only session (no RR) must abstain fail-closed.
  const session = new BleRrHrvSession();
  for (let i = 0; i < 70; i++) {
    session.pushReading([i * 1000, (i + 1) * 1000, 72, [], null, "ble_hr:generic"]);
  }
  const hrOnly = session.evaluate();
  assert.equal(hrOnly.valid, false);
  assert.equal(hrOnly.rmssdMs, null);
});

test("mock-GATT controller enforces least-privilege 0x180D filter, gates contact loss, reconnects and leaks zero listeners", async () => {
  const mock = createMockGatt({ deviceName: "Polar H10 99AA", bodySensorLocationByte: 1 });
  let clock = 1700000000000;
  const timers = new Map();
  let nextTimerId = 1;
  const setTimer = (fn, ms) => {
    const id = nextTimerId++;
    timers.set(id, { fn, ms });
    return id;
  };
  const clearTimer = (id) => timers.delete(id);

  const states = [];
  const tuples = [];
  const ctrl = createBleHrHrvController({
    bluetooth: mock.bluetooth,
    now: () => clock,
    setTimer,
    clearTimer,
    maxReconnectAttempts: 3,
    baseReconnectDelayMs: 1000,
    onStateChange: (ev) => states.push(ev),
    onWearableTuple: (t) => tuples.push(t),
  });

  const conn = await ctrl.connect();
  assert.equal(conn.ok, true);
  assert.deepEqual(mock.requestCalls, [
    { filters: [{ services: [HEART_RATE_SERVICE_UUID] }] },
  ]);
  assert.equal("acceptAllDevices" in mock.requestCalls[0], false);
  assert.equal(ctrl.getSource(), "ble_hr:polar_h10");
  assert.equal(ctrl.getBodySensorLocation(), "chest");

  // Stream 25 s of 1 Hz HR + RR (~800 ms -> 819 ticks).
  const startWall = clock;
  const windows = [];
  for (let s = 1; s <= 25; s++) {
    clock += 1000;
    mock.emitPacket({ bpm: 75, rrTicks: [819] });
    if (s >= 20) {
      windows.push({ wall: clock, mono: clock - startWall, bpm: 76 });
    }
  }
  assert.equal(tuples.length, 25);

  // Sensor contact dropout must NOT produce a wearable tuple.
  clock += 1000;
  mock.emitPacket({ bpm: 199, contactSupported: true, contactDetected: false, rrTicks: [400] });
  assert.equal(tuples.length, 25);

  // Correlate against mirrxor.com correlation.js.
  const camSession = {
    start: { wall: startWall, mono: 0 },
    end: { wall: clock, mono: clock - startWall },
    windows,
  };
  const corr = ctrl.correlateWithSession(camSession, correlate, {
    useWearableTuples: true,
  });
  assert.ok(corr.pairs.length >= 20);
  assert.ok(Math.abs(corr.mean - 1.0) <= 0.1);

  // Simulate unexpected GATT drop -> exponential backoff reconnect (1000 ms, then 2000 ms).
  mock.dropLink({ failReconnects: 1 });
  assert.equal(timers.size, 1);
  const [firstId, firstTimer] = [...timers.entries()][0];
  assert.equal(firstTimer.ms, 1000);
  timers.delete(firstId);
  await firstTimer.fn();

  assert.equal(timers.size, 1);
  const [secondId, secondTimer] = [...timers.entries()][0];
  assert.equal(secondTimer.ms, 2000);
  timers.delete(secondId);
  await secondTimer.fn();

  assert.equal(ctrl.getState(), "connected");
  assert.equal(mock.counts().charListeners, 1);
  assert.equal(mock.counts().deviceListeners, 1);

  await ctrl.destroy();
  assert.equal(mock.counts().charListeners, 0);
  assert.equal(mock.counts().deviceListeners, 0);
  assert.equal(timers.size, 0);
});

test("Safari and unsupported browsers render crisp 1-line fallback notice and hide BLE controls", () => {
  const safariEnv = {
    isSecureContext: true,
    navigator: {
      userAgent:
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15",
    },
  };
  assert.equal(detectWebBluetoothSupport(safariEnv).supported, false);

  const { $, els } = createMockDom();
  const bridge = bleBridge($, { env: safariEnv, pageTarget: null });
  assert.equal(bridge.supported, false);
  assert.equal(bridge.active, false);
  assert.equal(els.bleNotice.hidden, false);
  assert.equal(els.bleNotice.textContent, UNSUPPORTED_NOTICE);
  assert.equal(els.bleControls.hidden, true);
});

test("Chrome bleBridge streams 1 Hz HR, enforces fail-closed RMSSD/SDNN HRV and supports BPM-only Watch BLE", async () => {
  const mock = createMockGatt({
    deviceName: "Polar H10 42FF",
    bodySensorLocationByte: 1,
  });
  let clock = 1700001000000;
  const { $, els } = createMockDom();
  const readings = [];

  const bridge = bleBridge($, {
    env: {
      isSecureContext: true,
      navigator: { userAgent: "Chrome/159.0.0.0", bluetooth: mock.bluetooth },
    },
    bluetooth: mock.bluetooth,
    now: () => clock,
    pageTarget: null,
    onReading: (r) => readings.push(r),
  });

  assert.equal(bridge.supported, true);
  assert.equal(els.bleNotice.hidden, true);
  assert.equal(els.bleControls.hidden, false);

  await els.bleConnect.onclick();
  assert.equal(bridge.active, true);
  assert.equal(els.bleConnect.hidden, true);
  assert.equal(els.bleDisconnect.hidden, false);
  assert.equal(els.bleMetrics.hidden, false);
  assert.equal(els.bleStatus.textContent, "Connected · Polar H10 · chest");

  const rsaTick = (i) =>
    Math.round(((800 + 28 * Math.sin((2 * Math.PI * i) / 7)) * 1024) / 1000);

  // Stream 5 s (< 60 s): live HR appears, RMSSD & SDNN stay fail-closed ("—").
  for (let i = 0; i < 5; i++) {
    clock += 1000;
    mock.emitPacket({ bpm: 72, rrTicks: [rsaTick(i)] });
  }
  assert.equal(readings.length, 5);
  assert.equal(els.bleHr.textContent, "72 bpm");
  assert.equal(els.bleRmssd.textContent, "—");
  assert.equal(els.bleSdnn.textContent, "—");
  assert.equal(els.bleRmssd.classList.contains("blank"), true);
  assert.match(els.bleHrv.textContent, /HRV pending/);

  // Contact dropout must gate HR and pause HRV.
  clock += 1000;
  mock.emitPacket({ bpm: 188, contactSupported: true, contactDetected: false });
  assert.equal(readings.length, 5);
  assert.equal(els.bleHr.textContent, "—");
  assert.equal(els.bleRmssd.textContent, "—");
  assert.match(els.bleStatus.textContent, /Check sensor contact/);

  // Accumulate >= 60 s of clean RR intervals (78 beats @ ~800 ms = 62.4 s).
  for (let i = 0; i < 78; i++) {
    clock += 800;
    mock.emitPacket({ bpm: 75, rrTicks: [rsaTick(i + 5)] });
  }
  assert.equal(els.bleHr.textContent, "75 bpm");
  assert.match(els.bleRmssd.textContent, /^\d+\.\d ms$/);
  assert.match(els.bleSdnn.textContent, /^\d+\.\d ms$/);
  assert.equal(els.bleRmssd.classList.contains("blank"), false);
  assert.match(els.bleHrv.textContent, /clean RR/);

  // Disconnect cleans up state and listeners.
  await els.bleDisconnect.onclick();
  assert.equal(bridge.active, false);
  assert.equal(els.bleMetrics.hidden, true);
  assert.equal(els.bleConnect.hidden, false);
  assert.equal(mock.counts().charListeners, 0);
  assert.equal(mock.counts().deviceListeners, 0);

  // Watch BLE BPM-only device (no RR intervals) streams HR while keeping HRV fail-closed.
  const watchMock = createMockGatt({
    deviceName: "Watch HRM BLE",
    bodySensorLocationByte: null,
  });
  const watchDom = createMockDom();
  const watchReadings = [];
  const watchBridge = bleBridge(watchDom.$, {
    env: {
      isSecureContext: true,
      navigator: { userAgent: "Chrome/159.0.0.0", bluetooth: watchMock.bluetooth },
    },
    bluetooth: watchMock.bluetooth,
    now: () => clock,
    pageTarget: null,
    onReading: (r) => watchReadings.push(r),
  });
  await watchDom.els.bleConnect.onclick();
  for (let i = 0; i < 3; i++) {
    clock += 1000;
    watchMock.emitPacket({ bpm: 68, contactSupported: false, rrTicks: [] });
  }
  assert.equal(watchReadings.length, 3);
  assert.equal(watchDom.els.bleHr.textContent, "68 bpm");
  assert.equal(watchDom.els.bleRmssd.textContent, "—");
  assert.equal(watchDom.els.bleSdnn.textContent, "—");
  assert.match(watchDom.els.bleHrv.textContent, /BPM only/);
  await watchBridge.disconnect({ clearData: true });
});

test("session summary accepts aligned ble_hr readings and satisfies feedback schema", () => {
  const rows = [
    { source: "webcam", timestampMs: 2000, received: 2000, bpm: 74 },
    { source: "ble_hr:polar_h10", timestampMs: 2500, received: 2500, bpm: 75 },
  ];
  const draft = summarize(rows, 1000, 6000);
  assert.deepEqual(draft, {
    estimatedBpm: 74,
    wearableBpm: 75,
    source: "ble_hr",
    trace: { durationSec: 5, samples: 1, coverage: 0.2 },
  });
  assert.equal(validFeedback(draft), true);
});

test("loopback serves BLE ES modules with strict headers and keeps api/router.mjs as sole Vercel function", async (t) => {
  assert.deepEqual(readdirSync("api", { recursive: true }), ["router.mjs"]);
  const server = relay().listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => {
    server.close();
    server.closeAllConnections();
  });
  const origin = "http://127.0.0.1:" + server.address().port;
  for (const path of [
    "/ble_hr_parser.mjs",
    "/rr_hrv_engine.mjs",
    "/ble_session_controller.mjs",
    "/ble.js",
  ]) {
    const res = await fetch(origin + path);
    assert.equal(res.status, 200, path);
    assert.match(res.headers.get("content-type"), /javascript/);
    assert.match(res.headers.get("content-security-policy"), /script-src 'self'/);
  }
});
