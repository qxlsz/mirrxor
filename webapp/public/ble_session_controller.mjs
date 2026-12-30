/**
 * Unified Web Bluetooth 0x180D HR + RR-HRV Browser Session Controller.
 *
 * Pure ES module, zero third-party dependencies, wired into `mirrxor.com`
 * for live Bluetooth SIG 0x180D HR streaming and fail-closed RR-HRV.
 *
 * Unites:
 * - Bluetooth SIG 0x180D / 0x2A37 / 0x2A38 transport, reconnect listener hygiene,
 *   sensor-contact dropout gating, and Safari/unsupported-browser detection
 *   (`ble_hr_parser.mjs`).
 * - Artifact-filtered 1/1024 s RR-interval HRV streaming (`BleRrHrvSession` from
 *   `rr_hrv_engine.mjs`) with fail-closed >= 60 s clean-duration and <= 10%
 *   artifact-fraction gating.
 * - Real-time `[start, end, bpm, source]` tuples matching `mirrxor.com`'s
 *   wearable correlation contract (`webapp/public/wearables.js` & `correlation.js`).
 */

import {
  BLE_HR_PROFILE,
  BODY_SENSOR_LOCATION_UUID,
  BleHrParseError,
  DEFAULT_MAX_GAP_MS,
  DEFAULT_RETENTION_MS,
  HEART_RATE_MEASUREMENT_UUID,
  HEART_RATE_SERVICE_UUID,
  createBleHrClient,
  detectWebBluetoothSupport,
  getHrGatingReason,
  normalizeBleSource,
  parseBodySensorLocation,
  parseHeartRateMeasurement,
  probeBluetoothAvailability,
  reconstructBeatTimestampsMs,
  toCorrelationRecord,
  toCorrelationSample,
  toWearableTuple,
  wearableTuplesToCorrelationSamples,
} from "./ble_hr_parser.mjs";
import {
  ABSTENTION_REASONS,
  ARTIFACT_REASONS,
  BLE_RR_TICK_MS,
  BleRrHrvSession,
  DEFAULT_HRV_CONFIG,
  bleTickToMs,
  bleTicksToMs,
  computeHrvFromBleTicks,
  computeHrvFromRr,
} from "./rr_hrv_engine.mjs";

export {
  ABSTENTION_REASONS,
  ARTIFACT_REASONS,
  BLE_HR_PROFILE,
  BLE_RR_TICK_MS,
  BODY_SENSOR_LOCATION_UUID,
  BleHrParseError,
  BleRrHrvSession,
  DEFAULT_HRV_CONFIG,
  DEFAULT_MAX_GAP_MS,
  DEFAULT_RETENTION_MS,
  HEART_RATE_MEASUREMENT_UUID,
  HEART_RATE_SERVICE_UUID,
  bleTickToMs,
  bleTicksToMs,
  computeHrvFromBleTicks,
  computeHrvFromRr,
  detectWebBluetoothSupport,
  getHrGatingReason,
  normalizeBleSource,
  parseBodySensorLocation,
  parseHeartRateMeasurement,
  probeBluetoothAvailability,
  reconstructBeatTimestampsMs,
  toCorrelationRecord,
  toCorrelationSample,
  toWearableTuple,
  wearableTuplesToCorrelationSamples,
};

function formatContactLabel(contactOk) {
  if (contactOk === true) return "good";
  if (contactOk === false) return "check_contact";
  return "unsupported";
}

function resolveEffectiveEnv(env, bluetooth) {
  if (!bluetooth) return env;
  return {
    isSecureContext: env?.isSecureContext ?? true,
    navigator: {
      ...(env?.navigator ?? {}),
      bluetooth,
    },
    location: env?.location,
  };
}

/**
 * Create a unified Web Bluetooth 0x180D HR + RR-HRV browser session controller.
 *
 * @param {object} [options]
 */
export function createBleHrHrvController(options = {}) {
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
  const readBodySensorLocation = options.readBodySensorLocation ?? true;
  const hrvEvalIntervalMs = options.hrvEvalIntervalMs ?? 0;
  const clearOnPageHide = options.clearOnPageHide ?? true;
  const pageTarget = options.pageTarget ?? null;

  const onReading = options.onReading ?? (() => {});
  const onWearableTuple = options.onWearableTuple ?? (() => {});
  const onHrvUpdate = options.onHrvUpdate ?? (() => {});
  const onStateChange = options.onStateChange ?? (() => {});
  const onError = options.onError ?? (() => {});

  const hrvSession = new BleRrHrvSession({
    maxGapMs,
    windowRetentionMs: retentionMs,
    ...(options.hrvConfig ?? {}),
  });

  let destroyed = false;
  let lastHrvEvalMs = -Infinity;
  let latestHrv = hrvSession.evaluate();
  let latestReading = null;

  let packetCount = 0;
  let validHrCount = 0;
  let gatedNoContactCount = 0;
  let gatedInvalidBpmCount = 0;

  const client = createBleHrClient({
    env,
    bluetooth,
    now,
    setTimer,
    clearTimer,
    maxReconnectAttempts,
    baseReconnectDelayMs,
    maxReconnectDelayMs,
    maxGapMs,
    retentionMs,
    strict,
    readBodySensorLocation,
    onStateChange: (ev) => {
      onStateChange({
        ...ev,
        destroyed,
      });
    },
    onError: (err) => {
      onError(err);
    },
    onReading: ({ parsed, record, wearableTuple, sample }) => {
      if (destroyed) return;

      packetCount += 1;
      const gatedReason = getHrGatingReason(record);
      const gated = gatedReason !== null;

      if (gatedReason === "no_contact") {
        gatedNoContactCount += 1;
      } else if (gatedReason === "invalid_bpm") {
        gatedInvalidBpmCount += 1;
      } else {
        validHrCount += 1;
      }

      // Feed every 6-tuple into BleRrHrvSession so contact-loss packets and
      // timestamped BLE outage gaps are strictly enforced fail-closed.
      hrvSession.pushReading(record);

      const packetEndMs = record[1];
      const shouldEvalHrv =
        hrvEvalIntervalMs <= 0 ||
        packetEndMs - lastHrvEvalMs >= hrvEvalIntervalMs ||
        parsed.contactOk === false;

      const prevHrvStatus = latestHrv.status;
      if (shouldEvalHrv) {
        latestHrv = hrvSession.evaluate();
        lastHrvEvalMs = packetEndMs;
      }

      const live = {
        bpm: gated ? null : record[2],
        rawBpm: record[2],
        validBpm: !gated,
        contactOk: record[4],
        contactLabel: formatContactLabel(record[4]),
        source: record[5],
        bodySensorLocation: client.getBodySensorLocation(),
        timestampMs: packetEndMs,
        hrvStatus: latestHrv.status,
        hrvValid: latestHrv.valid,
        windowTier: latestHrv.windowTier,
        rmssdMs: latestHrv.rmssdMs,
        lnRmssd: latestHrv.lnRmssd,
        sdnnMs: latestHrv.sdnnMs,
        cleanDurationMs: latestHrv.cleanDurationMs,
        artifactFraction: latestHrv.artifactFraction,
      };

      const readingEvent = {
        parsed,
        record: [
          record[0],
          record[1],
          record[2],
          [...record[3]],
          record[4],
          record[5],
        ],
        wearableTuple: wearableTuple ? [...wearableTuple] : null,
        correlationSample: sample
          ? { ...sample, rrMs: [...sample.rrMs] }
          : null,
        gated,
        gatedReason,
        hrv: latestHrv,
        live,
      };

      latestReading = readingEvent;

      if (!gated && readingEvent.wearableTuple) {
        onWearableTuple([...readingEvent.wearableTuple], readingEvent);
      }

      if (shouldEvalHrv) {
        onHrvUpdate(latestHrv, {
          previousStatus: prevHrvStatus,
          statusChanged: prevHrvStatus !== latestHrv.status,
          timestampMs: packetEndMs,
          source: record[5],
        });
      }

      onReading(readingEvent);
    },
  });

  function handlePageHide() {
    void disconnect({ clearData: clearOnPageHide });
  }

  let pageHideAttached = false;
  if (
    pageTarget &&
    typeof pageTarget.addEventListener === "function" &&
    typeof pageTarget.removeEventListener === "function"
  ) {
    pageTarget.addEventListener("pagehide", handlePageHide);
    pageHideAttached = true;
  }

  function detachPageHide() {
    if (pageHideAttached && pageTarget) {
      try {
        pageTarget.removeEventListener("pagehide", handlePageHide);
      } catch {
        // Ignore teardown errors on synthetic targets.
      }
      pageHideAttached = false;
    }
  }

  function checkSupport() {
    return detectWebBluetoothSupport(resolveEffectiveEnv(env, bluetooth));
  }

  async function probeAvailability() {
    return probeBluetoothAvailability(resolveEffectiveEnv(env, bluetooth));
  }

  async function connect() {
    if (destroyed) {
      return { ok: false, code: "ERR_DESTROYED" };
    }
    return client.connect();
  }

  function clear() {
    client.clearRecords();
    hrvSession.clear();
    lastHrvEvalMs = -Infinity;
    latestHrv = hrvSession.evaluate();
    latestReading = null;
  }

  async function disconnect({ clearData = false } = {}) {
    await client.disconnect();
    if (clearData) {
      clear();
    }
  }

  async function destroy() {
    if (destroyed) return;
    destroyed = true;
    detachPageHide();
    await disconnect({ clearData: true });
  }

  function getHrvSnapshot(evalOptions = {}) {
    if (evalOptions && Object.keys(evalOptions).length > 0) {
      return hrvSession.evaluate(evalOptions);
    }
    latestHrv = hrvSession.evaluate();
    return latestHrv;
  }

  function getMetrics() {
    return {
      packetCount,
      validHrCount,
      gatedNoContactCount,
      gatedInvalidBpmCount,
      parseErrorCount: client.getParseErrorCount(),
      reconnectCount: client.getReconnectCount(),
      retainedRecordCount: client.getRecords().length,
      hrvRecordCount: hrvSession.size,
    };
  }

  /**
   * Correlate buffered BLE readings against a mirrxor.com camera session
   * (`{ start: { wall, mono }, end: { wall, mono }, windows }`) using either
   * direct `getCorrelationSamples()` or the `wearables.js` `compareWatch`
   * `[start, end, bpm, source]` tuple contract.
   */
  function correlateWithSession(
    cameraSession,
    correlateFn,
    { profile = "health", useWearableTuples = false, includeInvalid = false } = {},
  ) {
    if (typeof correlateFn !== "function") {
      throw new BleHrParseError(
        "ERR_INVALID_CORRELATE_FN",
        "correlateFn must be a function",
      );
    }
    const samples = useWearableTuples
      ? wearableTuplesToCorrelationSamples(
          client.getWearableTuples({ includeInvalid }),
          cameraSession,
        )
      : client.getCorrelationSamples({ includeInvalid });
    return correlateFn(cameraSession, samples, profile);
  }

  return {
    checkSupport,
    probeAvailability,
    connect,
    disconnect,
    destroy,
    clear,
    getState: () => client.getState(),
    getSource: () => client.getSource(),
    getBodySensorLocation: () => client.getBodySensorLocation(),
    isDestroyed: () => destroyed,
    getRecords: () => client.getRecords(),
    getWearableTuples: (opts = {}) => client.getWearableTuples(opts),
    getCorrelationSamples: (opts = {}) => client.getCorrelationSamples(opts),
    getHrvSnapshot,
    correlateWithSession,
    getMetrics,
    getSnapshot: () => ({
      state: client.getState(),
      source: client.getSource(),
      bodySensorLocation: client.getBodySensorLocation(),
      destroyed,
      latestReading,
      hrv: getHrvSnapshot(),
      metrics: getMetrics(),
    }),
  };
}
