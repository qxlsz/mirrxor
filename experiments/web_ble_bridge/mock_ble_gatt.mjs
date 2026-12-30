/**
 * Deterministic Mock Web Bluetooth GATT Device & Virtual Timer Harness.
 *
 * Pure JS, zero dependencies. Enables offline E2E testing of:
 * - Bluetooth SIG 0x180D / 0x2A37 binary packet encoding (including non-zero DataView byteOffset)
 * - Optional 0x2A38 Body Sensor Location reads
 * - Least-privilege requestDevice({ filters: [{ services: [0x180D] }] }) enforcement
 * - Exact listener leak auditing on device, characteristic, and pageTarget
 * - Deterministic reconnect backoff timers and delayed/racy async GATT promises
 */

import {
  BODY_SENSOR_LOCATION_UUID,
  HEART_RATE_MEASUREMENT_UUID,
  HEART_RATE_SERVICE_UUID,
  RR_TICK_MS,
} from "./ble_hr_parser.mjs";

/**
 * Encode a Bluetooth SIG Heart Rate Measurement (0x2A37) packet as a DataView.
 * When `prefixPaddingBytes > 0`, wraps the packet inside a larger ArrayBuffer
 * with a non-zero `byteOffset` to verify DataView slicing safety.
 */
export function encodeHeartRatePacket({
  bpm = 72,
  hr16 = false,
  contactSupported = true,
  contactDetected = true,
  energyExpendedKj = null,
  rrTicks = null,
  rrMs = null,
  rfuBits = 0,
  trailingBytes = 0,
  prefixPaddingBytes = 0,
  suffixPaddingBytes = 0,
} = {}) {
  const use16 = hr16 || bpm > 255;
  const resolvedTicks = Array.isArray(rrTicks)
    ? rrTicks
    : Array.isArray(rrMs)
      ? rrMs.map((ms) => Math.max(0, Math.min(0xffff, Math.round(ms / RR_TICK_MS))))
      : [];

  let flags = 0;
  if (use16) flags |= 0x01;
  if (contactSupported) {
    flags |= 0x04;
    if (contactDetected) flags |= 0x02;
  }
  const hasEnergy =
    energyExpendedKj !== null && energyExpendedKj !== undefined;
  if (hasEnergy) flags |= 0x08;
  const hasRr = resolvedTicks.length > 0;
  if (hasRr) flags |= 0x10;
  flags |= (rfuBits & 0x07) << 5;

  const payloadLen =
    1 +
    (use16 ? 2 : 1) +
    (hasEnergy ? 2 : 0) +
    resolvedTicks.length * 2 +
    trailingBytes;

  const totalLen = prefixPaddingBytes + payloadLen + suffixPaddingBytes;
  const buffer = new ArrayBuffer(totalLen);
  const fullBytes = new Uint8Array(buffer);
  fullBytes.fill(0xaa); // Sentinel outer bytes to catch byteOffset bugs

  const view = new DataView(buffer, prefixPaddingBytes, payloadLen);
  let offset = 0;
  view.setUint8(offset, flags);
  offset += 1;

  if (use16) {
    view.setUint16(offset, bpm, true);
    offset += 2;
  } else {
    view.setUint8(offset, bpm);
    offset += 1;
  }

  if (hasEnergy) {
    view.setUint16(offset, energyExpendedKj, true);
    offset += 2;
  }

  for (let i = 0; i < resolvedTicks.length; i += 1) {
    view.setUint16(offset, resolvedTicks[i], true);
    offset += 2;
  }

  for (let i = 0; i < trailingBytes; i += 1) {
    view.setUint8(offset, 0xee);
    offset += 1;
  }

  return view;
}

/**
 * Create a lightweight EventTarget-compatible emitter with exact listener auditing.
 */
export function createAuditedEventTarget() {
  const listeners = new Map();

  function addEventListener(type, fn) {
    let set = listeners.get(type);
    if (!set) {
      set = new Set();
      listeners.set(type, set);
    }
    set.add(fn);
  }

  function removeEventListener(type, fn) {
    const set = listeners.get(type);
    if (set) {
      set.delete(fn);
      if (set.size === 0) listeners.delete(type);
    }
  }

  function dispatchEvent(type, event = {}) {
    const set = listeners.get(type);
    if (!set) return;
    for (const fn of [...set]) {
      fn(event);
    }
  }

  function listenerCount(type) {
    if (type !== undefined) {
      return listeners.get(type)?.size ?? 0;
    }
    let total = 0;
    for (const set of listeners.values()) {
      total += set.size;
    }
    return total;
  }

  return {
    addEventListener,
    removeEventListener,
    dispatchEvent,
    listenerCount,
  };
}

/**
 * Deterministic virtual clock + timer queue (zero real-time sleeps).
 */
export function createFakeClockAndTimers(startEpochMs = 1735500000000) {
  let currentMs = startEpochMs;
  let nextId = 1;
  const timers = new Map();

  function now() {
    return currentMs;
  }

  function setTimer(fn, delayMs) {
    const id = nextId++;
    timers.set(id, {
      id,
      fn,
      dueMs: currentMs + Math.max(0, delayMs),
      delayMs,
    });
    return id;
  }

  function clearTimer(id) {
    timers.delete(id);
  }

  function setTime(epochMs) {
    currentMs = epochMs;
  }

  async function flushMicrotasks(rounds = 8) {
    for (let i = 0; i < rounds; i += 1) {
      await Promise.resolve();
    }
  }

  async function advanceBy(ms) {
    const targetMs = currentMs + ms;
    while (true) {
      let nextDue = null;
      for (const entry of timers.values()) {
        if (entry.dueMs <= targetMs) {
          if (!nextDue || entry.dueMs < nextDue.dueMs || entry.id < nextDue.id) {
            nextDue = entry;
          }
        }
      }
      if (!nextDue) break;
      currentMs = nextDue.dueMs;
      timers.delete(nextDue.id);
      await nextDue.fn();
      await flushMicrotasks();
    }
    currentMs = targetMs;
    await flushMicrotasks();
  }

  return {
    now,
    setTime,
    setTimer,
    clearTimer,
    advanceBy,
    flushMicrotasks,
    pendingTimerCount: () => timers.size,
    getPendingDelays: () => [...timers.values()].map((t) => t.delayMs),
  };
}

/**
 * Create a deterministic mock Web Bluetooth browser environment + GATT peripheral.
 */
export function createMockBleEnvironment({
  deviceName = "Polar H10 A1B2C3D4",
  bodySensorLocationCode = 1, // 1 = chest; set null to simulate absent 0x2A38
  failConnectCount = 0,
  cancelChooser = false,
  secure = true,
  userAgent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
  bluetoothAvailable = true,
  getAvailabilityThrows = false,
  connectDeferred = false,
} = {}) {
  const deviceEvents = createAuditedEventTarget();
  const hrCharEvents = createAuditedEventTarget();
  const pageTarget = createAuditedEventTarget();

  const requestDeviceCalls = [];
  let remainingConnectFailures = failConnectCount;
  let connected = false;
  let notificationsActive = false;
  let connectCount = 0;
  let disconnectCount = 0;
  let startNotificationsCount = 0;
  let stopNotificationsCount = 0;
  let pendingConnectResolvers = [];

  const hrCharacteristic = {
    uuid: HEART_RATE_MEASUREMENT_UUID,
    value: null,
    addEventListener: hrCharEvents.addEventListener,
    removeEventListener: hrCharEvents.removeEventListener,
    async startNotifications() {
      startNotificationsCount += 1;
      notificationsActive = true;
      return hrCharacteristic;
    },
    async stopNotifications() {
      stopNotificationsCount += 1;
      notificationsActive = false;
      return hrCharacteristic;
    },
  };

  const bslCharacteristic =
    bodySensorLocationCode === null
      ? null
      : {
          uuid: BODY_SENSOR_LOCATION_UUID,
          async readValue() {
            return new DataView(new Uint8Array([bodySensorLocationCode]).buffer);
          },
        };

  const service = {
    uuid: HEART_RATE_SERVICE_UUID,
    async getCharacteristic(uuid) {
      if (uuid === HEART_RATE_MEASUREMENT_UUID || uuid === "heart_rate_measurement") {
        return hrCharacteristic;
      }
      if (
        (uuid === BODY_SENSOR_LOCATION_UUID || uuid === "body_sensor_location") &&
        bslCharacteristic
      ) {
        return bslCharacteristic;
      }
      const err = new Error(`Characteristic ${uuid} not found`);
      err.name = "NotFoundError";
      throw err;
    },
  };

  const gattServer = {
    get connected() {
      return connected;
    },
    async connect() {
      connectCount += 1;
      if (connectDeferred) {
        await new Promise((resolve) => {
          pendingConnectResolvers.push(resolve);
        });
      }
      if (remainingConnectFailures > 0) {
        remainingConnectFailures -= 1;
        const err = new Error("Mock GATT connect failure");
        err.name = "NetworkError";
        throw err;
      }
      connected = true;
      return gattServer;
    },
    disconnect() {
      disconnectCount += 1;
      const wasConnected = connected;
      connected = false;
      notificationsActive = false;
      if (wasConnected) {
        deviceEvents.dispatchEvent("gattserverdisconnected", { target: device });
      }
    },
    async getPrimaryService(uuid) {
      if (uuid !== HEART_RATE_SERVICE_UUID && uuid !== "heart_rate") {
        const err = new Error(`Primary service ${uuid} not found`);
        err.name = "NotFoundError";
        throw err;
      }
      return service;
    },
  };

  const device = {
    id: "mock-ble-device-001",
    name: deviceName,
    gatt: gattServer,
    addEventListener: deviceEvents.addEventListener,
    removeEventListener: deviceEvents.removeEventListener,
  };

  const bluetooth = {
    async getAvailability() {
      if (getAvailabilityThrows) {
        throw new Error("Permissions policy denied bluetooth");
      }
      return bluetoothAvailable;
    },
    async requestDevice(options) {
      requestDeviceCalls.push(options);
      if (cancelChooser) {
        const err = new Error("User cancelled the requestDevice() chooser.");
        err.name = "NotFoundError";
        throw err;
      }
      return device;
    },
  };

  const env = {
    isSecureContext: secure,
    location: {
      protocol: secure ? "https:" : "http:",
      hostname: "mirrxor.com",
    },
    navigator: {
      userAgent,
      bluetooth,
    },
  };

  function emitPacket(dataView) {
    hrCharacteristic.value = dataView;
    hrCharEvents.dispatchEvent("characteristicvaluechanged", {
      target: hrCharacteristic,
    });
  }

  function emitHeartRate(packetSpec) {
    const view = encodeHeartRatePacket(packetSpec);
    emitPacket(view);
    return view;
  }

  function triggerUnexpectedDisconnect() {
    connected = false;
    notificationsActive = false;
    deviceEvents.dispatchEvent("gattserverdisconnected", { target: device });
  }

  function resolvePendingConnect() {
    const resolvers = pendingConnectResolvers.splice(0);
    for (const r of resolvers) r();
  }

  function triggerPageHide() {
    pageTarget.dispatchEvent("pagehide", { persisted: false });
  }

  return {
    env,
    bluetooth,
    device,
    hrCharacteristic,
    pageTarget,
    emitPacket,
    emitHeartRate,
    triggerUnexpectedDisconnect,
    triggerPageHide,
    resolvePendingConnect,
    setConnectFailureCount: (n) => {
      remainingConnectFailures = n;
    },
    getRequestDeviceCalls: () => requestDeviceCalls,
    getListenerCounts: () => ({
      deviceDisconnect: deviceEvents.listenerCount("gattserverdisconnected"),
      deviceTotal: deviceEvents.listenerCount(),
      hrValueChanged: hrCharEvents.listenerCount("characteristicvaluechanged"),
      hrTotal: hrCharEvents.listenerCount(),
      pageHide: pageTarget.listenerCount("pagehide"),
      pageTotal: pageTarget.listenerCount(),
    }),
    getStats: () => ({
      connected,
      notificationsActive,
      connectCount,
      disconnectCount,
      startNotificationsCount,
      stopNotificationsCount,
    }),
  };
}
