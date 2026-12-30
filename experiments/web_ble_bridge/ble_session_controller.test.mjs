/**
 * Deterministic E2E Test Suite — Unified Web Bluetooth 0x180D HR + RR-HRV
 * Browser Session Controller (`experiments/web_ble_bridge/`).
 *
 * Verifies all locked gates (G1–G8) in `experiments/web_ble_bridge/README.md`,
 * including live correlation parity against read-only `webapp/public/correlation.js`.
 *
 * Run with:
 *   OMP_NUM_THREADS=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 experiments/web_ble_bridge/ble_session_controller.test.mjs
 */

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { correlate } from "../../webapp/public/correlation.js";
import {
  ABSTENTION_REASONS,
  BLE_RR_TICK_MS,
  HEART_RATE_SERVICE_UUID,
  computeHrvFromRr,
  createBleHrHrvController,
  detectWebBluetoothSupport,
  normalizeBleSource,
  parseHeartRateMeasurement,
  probeBluetoothAvailability,
} from "./ble_session_controller.mjs";
import {
  createFakeClockAndTimers,
  createMockBleEnvironment,
  encodeHeartRatePacket,
} from "./mock_ble_gatt.mjs";

// ---------------------------------------------------------------------------
// Deterministic Physiological Synthetic RR Generator (seeded PRNG)
// ---------------------------------------------------------------------------

function mulberry32(seed) {
  let a = seed >>> 0;
  return function next() {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function generateSinusRr({
  durationSec = 125,
  baseRrMs = 840,
  rsaAmpMs = 34,
  lfAmpMs = 20,
  jitterMs = 3.5,
  seed = 1001,
} = {}) {
  const rng = mulberry32(seed);
  const continuousMs = [];
  const bleTicks = [];
  const bleMs = [];

  let tSec = 0;
  while (tSec < durationSec) {
    const rsa = rsaAmpMs * Math.sin(2 * Math.PI * 0.25 * tSec);
    const lf = lfAmpMs * Math.sin(2 * Math.PI * 0.1 * tSec + 0.7);
    const noise = (rng() + rng() - 1) * jitterMs;
    const rr = baseRrMs + rsa + lf + noise;
    const tick = Math.round(rr / BLE_RR_TICK_MS);
    const qMs = tick * BLE_RR_TICK_MS;
    continuousMs.push(rr);
    bleTicks.push(tick);
    bleMs.push(qMs);
    tSec += qMs / 1000;
  }

  return {
    continuousMs,
    bleTicks,
    bleMs,
    truthContinuous: computeGroundTruth(continuousMs),
    truthBle: computeGroundTruth(bleMs),
  };
}

function computeGroundTruth(rrList) {
  const n = rrList.length;
  let sum = 0;
  for (let i = 0; i < n; i += 1) sum += rrList[i];
  const mean = sum / n;
  let sumSqDev = 0;
  for (let i = 0; i < n; i += 1) {
    const d = rrList[i] - mean;
    sumSqDev += d * d;
  }
  let sumSqDiff = 0;
  for (let i = 1; i < n; i += 1) {
    const d = rrList[i] - rrList[i - 1];
    sumSqDiff += d * d;
  }
  const rmssdMs = Math.sqrt(sumSqDiff / (n - 1));
  return {
    rmssdMs,
    lnRmssd: Math.log(rmssdMs),
    sdnnMs: Math.sqrt(sumSqDev / (n - 1)),
    meanNnMs: mean,
    durationMs: sum,
  };
}

/**
 * Group a beat sequence into realistic ~1 Hz BLE notification batches
 * (each notification carrying the beats that completed within that second).
 */
function groupBeatsIntoOneHzPackets(ticks) {
  const packets = [];
  let accMs = 0;
  let current = [];
  let elapsedTargetMs = 1000;

  for (let i = 0; i < ticks.length; i += 1) {
    const tick = ticks[i];
    const ms = tick * BLE_RR_TICK_MS;
    current.push(tick);
    accMs += ms;
    if (accMs >= elapsedTargetMs) {
      packets.push({
        arrivalOffsetMs: Math.round(accMs),
        rrTicks: current,
        bpm: Math.round(60000 / (current.reduce((s, t) => s + t * BLE_RR_TICK_MS, 0) / current.length)),
      });
      current = [];
      elapsedTargetMs = Math.floor(accMs / 1000) * 1000 + 1000;
    }
  }
  if (current.length > 0) {
    packets.push({
      arrivalOffsetMs: Math.round(accMs),
      rrTicks: current,
      bpm: Math.round(60000 / (current.reduce((s, t) => s + t * BLE_RR_TICK_MS, 0) / current.length)),
    });
  }
  return packets;
}

// ---------------------------------------------------------------------------
// G0 — Bluetooth SIG 0x2A37 Wire Framing Parity Checks
// ---------------------------------------------------------------------------

describe("G0: Bluetooth SIG 0x2A37 Wire Parsing Parity", () => {
  it("parses 8-bit/16-bit HR, contact bits 00/01/10/11, energy expended, multi-RR, RFU, and DataView slicing", () => {
    // Contact 00 & 01 -> unsupported (contactOk: null)
    const c00 = parseHeartRateMeasurement(new Uint8Array([0x00, 72]));
    assert.equal(c00.bpm, 72);
    assert.equal(c00.contactSupported, false);
    assert.equal(c00.contactOk, null);

    const c01 = parseHeartRateMeasurement(new Uint8Array([0x02, 60]));
    assert.equal(c01.contactSupported, false);
    assert.equal(c01.contactOk, null);

    // Contact 10 -> supported, not detected (contactOk: false)
    const c10 = parseHeartRateMeasurement(new Uint8Array([0x04, 0]));
    assert.equal(c10.contactSupported, true);
    assert.equal(c10.contactOk, false);
    assert.equal(c10.plausibleBpm, false);

    // All fields enabled: 16-bit HR=260, contact 11, EE=1025 kJ, 3 RRs + RFU bits + byteOffset slice
    const view = encodeHeartRatePacket({
      bpm: 260,
      hr16: true,
      contactSupported: true,
      contactDetected: true,
      energyExpendedKj: 1025,
      rrTicks: [1024, 0, 65535],
      rfuBits: 0b101,
      prefixPaddingBytes: 5,
      suffixPaddingBytes: 4,
    });
    const full = parseHeartRateMeasurement(view);
    assert.equal(full.hrFormat, "uint16");
    assert.equal(full.bpm, 260);
    assert.equal(full.contactOk, true);
    assert.equal(full.energyExpendedKj, 1025);
    assert.deepEqual(full.rrIntervalsRaw, [1024, 0, 65535]);
    assert.deepEqual(full.rrMs, [1000, 0, 65535 * (1000 / 1024)]);
    assert.equal(full.reservedFlags, 0b101);

    // Non-strict trailing bytes
    const nonStrict = parseHeartRateMeasurement(
      encodeHeartRatePacket({ bpm: 70, rrTicks: [], trailingBytes: 2 }),
      { strict: false },
    );
    assert.equal(nonStrict.bpm, 70);
    assert.equal(nonStrict.trailingBytes, 2);
  });
});

// ---------------------------------------------------------------------------
// G1 — Browser Fallback & Least-Privilege Filter
// ---------------------------------------------------------------------------

describe("G1: Browser Capability Detection, Safari Fallback & Least-Privilege Filter", () => {
  it("detects Safari macOS, iOS Safari, Firefox, insecure HTTP, and Chrome/Edge gracefully", async () => {
    const safariMac = detectWebBluetoothSupport({
      isSecureContext: true,
      navigator: {
        userAgent:
          "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
      },
    });
    assert.equal(safariMac.supported, false);
    assert.equal(safariMac.reason, "safari_unsupported");
    assert.equal(safariMac.fallback, "shortcut_or_import");

    const iosSafari = detectWebBluetoothSupport({
      isSecureContext: true,
      navigator: {
        userAgent:
          "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1",
      },
    });
    assert.equal(iosSafari.supported, false);
    assert.equal(iosSafari.reason, "safari_unsupported");

    const firefox = detectWebBluetoothSupport({
      isSecureContext: true,
      navigator: {
        userAgent:
          "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:128.0) Gecko/20100101 Firefox/128.0",
      },
    });
    assert.equal(firefox.supported, false);
    assert.equal(firefox.reason, "api_unavailable");

    const insecureHttp = detectWebBluetoothSupport({
      isSecureContext: false,
      location: { protocol: "http:", hostname: "mirrxor.com" },
      navigator: {
        userAgent: "Chrome/131.0.0.0",
        bluetooth: { requestDevice: async () => ({}) },
      },
    });
    assert.equal(insecureHttp.supported, false);
    assert.equal(insecureHttp.reason, "insecure_context");

    const noAdapter = createMockBleEnvironment({ bluetoothAvailable: false });
    const availOff = await probeBluetoothAvailability(noAdapter.env);
    assert.equal(availOff.supported, false);
    assert.equal(availOff.reason, "bluetooth_unavailable");

    const throwingAdapter = createMockBleEnvironment({
      getAvailabilityThrows: true,
    });
    const availErr = await probeBluetoothAvailability(throwingAdapter.env);
    assert.equal(availErr.supported, false);
    assert.equal(availErr.reason, "bluetooth_unavailable");

    const safariCtrl = createBleHrHrvController({
      env: {
        isSecureContext: true,
        navigator: {
          userAgent:
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 Version/17.5 Safari/605.1.15",
        },
      },
    });
    assert.equal(safariCtrl.checkSupport().reason, "safari_unsupported");
    const res = await safariCtrl.connect();
    assert.equal(res.ok, false);
    assert.equal(res.code, "ERR_UNSUPPORTED");
    assert.equal(res.fallback.reason, "safari_unsupported");
    assert.equal(safariCtrl.getState(), "idle");
  });

  it("enforces least-privilege 0x180D filter and handles chooser cancel & double-connect safely", async () => {
    const cancelMock = createMockBleEnvironment({ cancelChooser: true });
    const cancelCtrl = createBleHrHrvController({ env: cancelMock.env });
    const cancelRes = await cancelCtrl.connect();
    assert.equal(cancelRes.ok, false);
    assert.equal(cancelRes.cancelled, true);
    assert.equal(cancelRes.code, "ERR_USER_CANCELLED");
    assert.equal(cancelCtrl.getState(), "idle");

    const reqCalls = cancelMock.getRequestDeviceCalls();
    assert.equal(reqCalls.length, 1);
    assert.deepEqual(reqCalls[0], {
      filters: [{ services: [HEART_RATE_SERVICE_UUID] }],
    });
    assert.equal("acceptAllDevices" in reqCalls[0], false);

    // Active connection rejects concurrent connect()
    const okMock = createMockBleEnvironment();
    const okCtrl = createBleHrHrvController({ env: okMock.env });
    const first = await okCtrl.connect();
    assert.equal(first.ok, true);
    const second = await okCtrl.connect();
    assert.equal(second.ok, false);
    assert.equal(second.code, "ERR_ALREADY_ACTIVE");
    await okCtrl.destroy();
  });
});

// ---------------------------------------------------------------------------
// G2 — Live HR + mirrxor.com Correlation Parity
// ---------------------------------------------------------------------------

describe("G2: Live HR [start, end, bpm, source] Streaming & mirrxor.com Correlation Parity", () => {
  it("strips PII across wearable models, reads 0x2A38, and correlates cleanly via webapp/public/correlation.js", async () => {
    // PII normalization checks
    assert.equal(normalizeBleSource("Polar H10 9F3A21C8"), "ble_hr:polar_h10");
    assert.equal(
      normalizeBleSource("Polar Verity Sense B412"),
      "ble_hr:polar_verity_sense",
    );
    assert.equal(normalizeBleSource("Garmin Forerunner 965"), "ble_hr:garmin");
    assert.equal(normalizeBleSource("TICKR X 8812"), "ble_hr:wahoo_tickr");
    assert.equal(normalizeBleSource("Coospo H808S-4421"), "ble_hr:coospo");
    assert.equal(normalizeBleSource("Jane's Heart Strap 1234"), "ble_hr:generic");

    const startWall = 1735500000000;
    const startMono = 10000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({
      deviceName: "Polar H10 8E4F12A9",
      bodySensorLocationCode: 1, // chest
    });

    const streamedTuples = [];
    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
      onWearableTuple: (tuple) => streamedTuples.push(tuple),
    });

    const conn = await ctrl.connect();
    assert.equal(conn.ok, true);
    assert.equal(conn.source, "ble_hr:polar_h10");
    assert.equal(conn.bodySensorLocation, "chest");
    assert.equal(ctrl.getBodySensorLocation(), "chest");

    // Stream 90 s of live 1 Hz HR + RR binary packets with non-zero DataView byteOffset
    const synth = generateSinusRr({ durationSec: 92, baseRrMs: 833, seed: 201 });
    const packets = groupBeatsIntoOneHzPackets(synth.bleTicks);

    for (let i = 0; i < packets.length; i += 1) {
      const p = packets[i];
      clock.setTime(startWall + p.arrivalOffsetMs);
      mock.emitHeartRate({
        bpm: p.bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: p.rrTicks,
        prefixPaddingBytes: 3, // Exercise DataView byteOffset safety!
        suffixPaddingBytes: 2,
      });
    }

    assert.equal(streamedTuples.length, packets.length);
    for (const tuple of streamedTuples) {
      assert.equal(tuple.length, 4);
      const [start, end, bpm, source] = tuple;
      assert.ok(Number.isFinite(start) && Number.isFinite(end) && start <= end);
      assert.ok(bpm >= 50 && bpm <= 100);
      assert.equal(source, "ble_hr:polar_h10");
      assert.equal(source.includes("8E4F12A9"), false);
    }

    // Build mirrxor.com camera session with 20 s windows matching webapp/public/correlation.js
    const sessionEndOffsetMs = packets[packets.length - 1].arrivalOffsetMs + 500;
    const windows = [];
    for (let t = 20000; t <= sessionEndOffsetMs; t += 1000) {
      // Camera tracks true ~72 bpm with +0.2 bpm bias
      const nearestIdx = Math.min(
        packets.length - 1,
        Math.max(0, Math.floor((t - 10000) / 1000)),
      );
      windows.push({
        wall: startWall + t,
        mono: startMono + t,
        bpm: packets[nearestIdx].bpm + 0.2,
      });
    }

    const cameraSession = {
      start: { wall: startWall, mono: startMono },
      end: {
        wall: startWall + sessionEndOffsetMs,
        mono: startMono + sessionEndOffsetMs,
      },
      windows,
    };

    // Path A: direct getCorrelationSamples() -> webapp/public/correlation.js correlate()
    const corrSamples = ctrl.correlateWithSession(cameraSession, correlate, {
      profile: "health",
      useWearableTuples: false,
    });
    assert.ok(corrSamples.count >= 85);
    assert.ok(corrSamples.pairs.length >= 65);
    assert.ok(Math.abs(corrSamples.mean) <= 0.5, `Mean diff ${corrSamples.mean} > 0.5 bpm`);
    assert.ok(
      corrSamples.cadence >= 0.8 && corrSamples.cadence <= 1.2,
      `Cadence ${corrSamples.cadence} s outside ~1 Hz`,
    );

    // Path B: [start, end, bpm, source] wearable tuples -> compareWatch transform -> correlate()
    const corrTuples = ctrl.correlateWithSession(cameraSession, correlate, {
      profile: "health",
      useWearableTuples: true,
    });
    assert.ok(corrTuples.count >= 85);
    assert.ok(corrTuples.pairs.length >= 65);
    assert.ok(Math.abs(corrTuples.mean) <= 0.5, `Tuple mean diff ${corrTuples.mean} > 0.5 bpm`);

    await ctrl.destroy();
  });

  it("handles sensors without optional 0x2A38 Body Sensor Location gracefully", async () => {
    const mock = createMockBleEnvironment({
      deviceName: "Coospo HW9",
      bodySensorLocationCode: null,
    });
    const ctrl = createBleHrHrvController({ env: mock.env });
    const res = await ctrl.connect();
    assert.equal(res.ok, true);
    assert.equal(res.source, "ble_hr:coospo");
    assert.equal(res.bodySensorLocation, null);
    await ctrl.destroy();
  });
});

// ---------------------------------------------------------------------------
// G3 — Fail-Closed Warm-Up & Clean HRV Unlock
// ---------------------------------------------------------------------------

describe("G3: Fail-Closed <60 s Warm-Up & Exact BLE 1/1024 s HRV Unlock", () => {
  it("abstains with strictly null metrics until >= 60 s clean beats accumulate, then unlocks exact HRV", async () => {
    const startWall = 1735501000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Polar H10 001122" });

    const synth = generateSinusRr({
      durationSec: 126,
      baseRrMs: 850,
      rsaAmpMs: 38,
      lfAmpMs: 22,
      jitterMs: 3,
      seed: 301,
    });
    const packets = groupBeatsIntoOneHzPackets(synth.bleTicks);

    let firstOkCleanDurationMs = null;
    let firstOkTier = null;
    let sawShort120s = false;
    let abstainBefore60Count = 0;

    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
      onReading: ({ hrv, live }) => {
        if (hrv.cleanDurationMs < 60000) {
          assert.equal(hrv.status, "abstain");
          assert.equal(hrv.valid, false);
          assert.equal(hrv.rmssdMs, null);
          assert.equal(hrv.lnRmssd, null);
          assert.equal(hrv.sdnnMs, null);
          assert.equal(live.rmssdMs, null);
          assert.equal(live.hrvStatus, "abstain");
          assert.ok(
            hrv.abstentionReasons.includes(
              ABSTENTION_REASONS.INSUFFICIENT_CLEAN_DURATION,
            ),
          );
          abstainBefore60Count += 1;
        } else {
          assert.equal(hrv.status, "ok");
          assert.equal(hrv.valid, true);
          assert.ok(Number.isFinite(hrv.rmssdMs) && hrv.rmssdMs > 0);
          assert.ok(Number.isFinite(hrv.lnRmssd));
          assert.ok(Number.isFinite(hrv.sdnnMs) && hrv.sdnnMs > 0);
          if (firstOkCleanDurationMs === null) {
            firstOkCleanDurationMs = hrv.cleanDurationMs;
            firstOkTier = hrv.windowTier;
          }
          if (hrv.windowTier === "short_120s") {
            sawShort120s = true;
          }
        }
      },
    });

    await ctrl.connect();

    for (const p of packets) {
      clock.setTime(startWall + p.arrivalOffsetMs);
      mock.emitHeartRate({
        bpm: p.bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: p.rrTicks,
      });
    }

    assert.ok(abstainBefore60Count >= 55);
    assert.ok(firstOkCleanDurationMs >= 60000);
    assert.equal(firstOkTier, "ultra_short_60s");
    assert.equal(sawShort120s, true);

    const finalHrv = ctrl.getHrvSnapshot();
    assert.equal(finalHrv.status, "ok");
    assert.equal(finalHrv.windowTier, "short_120s");
    assert.equal(finalHrv.artifactCount, 0);
    assert.equal(finalHrv.artifactFraction, 0);

    const bleRmssdErr = Math.abs(finalHrv.rmssdMs - synth.truthBle.rmssdMs);
    const bleSdnnErr = Math.abs(finalHrv.sdnnMs - synth.truthBle.sdnnMs);
    const bleLnErr = Math.abs(finalHrv.lnRmssd - synth.truthBle.lnRmssd);
    assert.ok(bleRmssdErr <= 0.05, `BLE RMSSD err ${bleRmssdErr} > 0.05 ms`);
    assert.ok(bleSdnnErr <= 0.05, `BLE SDNN err ${bleSdnnErr} > 0.05 ms`);
    assert.ok(bleLnErr <= 0.001, `BLE lnRMSSD err ${bleLnErr} > 0.001`);

    const contRmssdErr = Math.abs(finalHrv.rmssdMs - synth.truthContinuous.rmssdMs);
    const contSdnnErr = Math.abs(finalHrv.sdnnMs - synth.truthContinuous.sdnnMs);
    assert.ok(contRmssdErr <= 0.5, `Continuous RMSSD err ${contRmssdErr} > 0.5 ms`);
    assert.ok(contSdnnErr <= 0.5, `Continuous SDNN err ${contSdnnErr} > 0.5 ms`);

    await ctrl.destroy();
  });
});

// ---------------------------------------------------------------------------
// G4 — Sensor-Contact Dropout Gating & Short/Long Recovery vs Abstention
// ---------------------------------------------------------------------------

describe("G4: Sensor-Contact Dropout Gating & Fail-Closed Outage Abstention", () => {
  it("gates brief 3 s strap-off from HR stream and breaks HRV contiguity cleanly", async () => {
    const startWall = 1735502000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Polar H10 5544" });

    const synth = generateSinusRr({ durationSec: 96, baseRrMs: 850, seed: 401 });
    const packets = groupBeatsIntoOneHzPackets(synth.bleTicks);

    const wearableTuples = [];
    const gatedEvents = [];
    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
      onWearableTuple: (t) => wearableTuples.push(t),
      onReading: (ev) => {
        if (ev.gated) gatedEvents.push(ev);
      },
    });

    await ctrl.connect();

    const mid = Math.floor(packets.length / 2);
    // Emit first half
    for (let i = 0; i < mid; i += 1) {
      clock.setTime(startWall + packets[i].arrivalOffsetMs);
      mock.emitHeartRate({
        bpm: packets[i].bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: packets[i].rrTicks,
      });
    }

    // Emit 3 s brief strap-off: 2 empty-RR no-contact packets + 1 non-empty no-contact packet
    const dropBase = packets[mid - 1].arrivalOffsetMs;
    clock.setTime(startWall + dropBase + 1000);
    mock.emitHeartRate({
      bpm: 0,
      contactSupported: true,
      contactDetected: false,
      rrTicks: [],
    });
    clock.setTime(startWall + dropBase + 2000);
    mock.emitHeartRate({
      bpm: 72,
      contactSupported: true,
      contactDetected: false,
      rrTicks: [920], // Garbage beat during strap-off -> must be flagged NO_CONTACT
    });
    clock.setTime(startWall + dropBase + 3000);
    mock.emitHeartRate({
      bpm: 0,
      contactSupported: true,
      contactDetected: false,
      rrTicks: [],
    });

    // Resume clean stream (+3000 ms shift)
    for (let i = mid; i < packets.length; i += 1) {
      clock.setTime(startWall + packets[i].arrivalOffsetMs + 3000);
      mock.emitHeartRate({
        bpm: packets[i].bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: packets[i].rrTicks,
      });
    }

    assert.equal(gatedEvents.length, 3);
    for (const ev of gatedEvents) {
      assert.equal(ev.wearableTuple, null);
      assert.equal(ev.correlationSample, null);
      assert.equal(ev.gatedReason, "no_contact");
      assert.equal(ev.live.bpm, null);
      assert.equal(ev.live.contactLabel, "check_contact");
    }
    assert.equal(wearableTuples.length, packets.length);
    assert.equal(ctrl.getWearableTuples().length, packets.length);
    assert.equal(ctrl.getMetrics().gatedNoContactCount, 3);

    // Check HRV recovers cleanly and did NOT form a cross-dropout pair
    const hrv = ctrl.getHrvSnapshot({ includeBeatAudit: true });
    assert.equal(hrv.status, "ok");
    assert.equal(hrv.artifactBreakdown.noContact, 1);

    // The first beat immediately after the empty contact-lost packet must have gapBefore === true
    const firstPostDropBeat = hrv.beatAudit.find(
      (b, idx) => idx > 0 && b.clean && b.gapBefore === true,
    );
    assert.ok(firstPostDropBeat, "Expected contiguity break after empty contact-lost packet");

    const rmssdErr = Math.abs(hrv.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(hrv.sdnnMs - synth.truthBle.sdnnMs);
    assert.ok(rmssdErr <= 2.5, `Short dropout RMSSD err ${rmssdErr} > 2.5 ms`);
    assert.ok(sdnnErr <= 2.5, `Short dropout SDNN err ${sdnnErr} > 2.5 ms`);

    await ctrl.destroy();
  });

  it("abstains fail-closed on severe 16 s contact-loss outage and gates invalid BPM values", async () => {
    const startWall = 1735503000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Polar H10 7788" });

    const synth = generateSinusRr({ durationSec: 88, baseRrMs: 850, seed: 402 });
    const packets = groupBeatsIntoOneHzPackets(synth.bleTicks);

    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
    });
    await ctrl.connect();

    const mid = Math.floor(packets.length / 2);
    for (let i = 0; i < mid; i += 1) {
      clock.setTime(startWall + packets[i].arrivalOffsetMs);
      mock.emitHeartRate({
        bpm: packets[i].bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: packets[i].rrTicks,
      });
    }

    // 16 s silent strap-off outage (> 10% estimated gap beats)
    const outageStart = packets[mid - 1].arrivalOffsetMs;
    for (let s = 1; s <= 15; s += 1) {
      clock.setTime(startWall + outageStart + s * 1000);
      mock.emitHeartRate({
        bpm: 0,
        contactSupported: true,
        contactDetected: false,
        rrTicks: [],
      });
    }

    for (let i = mid; i < packets.length; i += 1) {
      clock.setTime(startWall + packets[i].arrivalOffsetMs + 16000);
      mock.emitHeartRate({
        bpm: packets[i].bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: packets[i].rrTicks,
      });
    }

    // Also emit an invalid 16-bit BPM = 320 with contact unsupported -> gatedReason = invalid_bpm
    clock.setTime(startWall + packets[packets.length - 1].arrivalOffsetMs + 17000);
    mock.emitHeartRate({
      bpm: 320,
      hr16: true,
      contactSupported: false,
      rrTicks: [],
    });

    const metrics = ctrl.getMetrics();
    assert.equal(metrics.gatedNoContactCount, 15);
    assert.equal(metrics.gatedInvalidBpmCount, 1);

    const hrv = ctrl.getHrvSnapshot();
    assert.equal(hrv.status, "abstain");
    assert.equal(hrv.valid, false);
    assert.equal(hrv.rmssdMs, null);
    assert.equal(hrv.lnRmssd, null);
    assert.equal(hrv.sdnnMs, null);
    assert.equal(hrv.artifactBreakdown.gapCount, 1);
    assert.ok(
      hrv.abstentionReasons.includes(
        ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION,
      ),
    );

    await ctrl.destroy();
  });
});

// ---------------------------------------------------------------------------
// G5 — Ectopic PVC & Missed-Beat Filtering + Corrupted/HR-Only Fail-Closed
// ---------------------------------------------------------------------------

describe("G5: Live GATT Ectopic/Missed-Beat Filtering & Corrupted/HR-Only Abstention", () => {
  it("filters classic PVCs, subtle PVCs, and 2x missed beats in live binary GATT stream", async () => {
    const startWall = 1735504000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Wahoo TICKR X" });

    const synth = generateSinusRr({
      durationSec: 105,
      baseRrMs: 840,
      rsaAmpMs: 18,
      lfAmpMs: 12,
      jitterMs: 2,
      seed: 501,
    });
    const ticks = synth.bleTicks.slice();

    // Inject classic PVC + compensatory pause (±30%) at indices 25, 26
    ticks[25] = Math.round((synth.bleMs[25] * 0.70) / BLE_RR_TICK_MS);
    ticks[26] = Math.round((synth.bleMs[26] * 1.30) / BLE_RR_TICK_MS);
    // Inject subtle PVC (±16%, below Malik 20%) at indices 55, 56
    ticks[55] = Math.round((synth.bleMs[55] * 0.84) / BLE_RR_TICK_MS);
    ticks[56] = Math.round((synth.bleMs[56] * 1.16) / BLE_RR_TICK_MS);
    // Inject 2x missed beat (~1680 ms, in-range) at index 85
    ticks[85] = Math.round((synth.bleMs[85] * 2.0) / BLE_RR_TICK_MS);

    const packets = groupBeatsIntoOneHzPackets(ticks);
    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
    });
    await ctrl.connect();

    for (const p of packets) {
      clock.setTime(startWall + p.arrivalOffsetMs);
      mock.emitHeartRate({
        bpm: p.bpm,
        contactSupported: true,
        contactDetected: true,
        rrTicks: p.rrTicks,
      });
    }

    const hrv = ctrl.getHrvSnapshot({ includeBeatAudit: true });
    assert.equal(hrv.status, "ok");
    assert.equal(hrv.valid, true);
    for (const idx of [25, 26, 55, 56, 85]) {
      assert.equal(hrv.beatAudit[idx].clean, false, `Expected beat ${idx} rejected`);
    }
    assert.ok(hrv.artifactBreakdown.ectopic >= 4);
    assert.ok(hrv.artifactBreakdown.missedBeat >= 1);

    const rmssdErr = Math.abs(hrv.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(hrv.sdnnMs - synth.truthBle.sdnnMs);
    assert.ok(rmssdErr <= 2.0, `Recovered RMSSD err ${rmssdErr} > 2.0 ms`);
    assert.ok(sdnnErr <= 2.0, `Recovered SDNN err ${sdnnErr} > 2.0 ms`);

    await ctrl.destroy();
  });

  it("abstains fail-closed on >10% ectopic burst, non-cardiac noise, and HR-only (no RR) streams", async () => {
    // 1. >10% ectopic/corrupted burst
    const clock1 = createFakeClockAndTimers(1735505000000);
    const mock1 = createMockBleEnvironment();
    const ctrl1 = createBleHrHrvController({
      env: mock1.env,
      now: clock1.now,
      setTimer: clock1.setTimer,
      clearTimer: clock1.clearTimer,
    });
    await ctrl1.connect();

    const synth = generateSinusRr({ durationSec: 80, baseRrMs: 850, seed: 502 });
    const corrupted = synth.bleTicks.slice();
    for (let i = 20; i < 36; i += 1) {
      corrupted[i] = i % 2 === 0 ? 120 : 2500; // Out-of-range burst (>15%)
    }
    for (const p of groupBeatsIntoOneHzPackets(corrupted)) {
      clock1.setTime(1735505000000 + p.arrivalOffsetMs);
      mock1.emitHeartRate({ bpm: 72, rrTicks: p.rrTicks });
    }
    const hrv1 = ctrl1.getHrvSnapshot();
    assert.equal(hrv1.status, "abstain");
    assert.equal(hrv1.rmssdMs, null);
    assert.equal(hrv1.lnRmssd, null);
    assert.equal(hrv1.sdnnMs, null);
    assert.ok(
      hrv1.abstentionReasons.includes(
        ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION,
      ),
    );
    await ctrl1.destroy();

    // 2. Random non-cardiac noise RR stream (400..1600 ms uniform)
    const clock2 = createFakeClockAndTimers(1735506000000);
    const mock2 = createMockBleEnvironment();
    const ctrl2 = createBleHrHrvController({
      env: mock2.env,
      now: clock2.now,
      setTimer: clock2.setTimer,
      clearTimer: clock2.clearTimer,
    });
    await ctrl2.connect();
    const rng = mulberry32(503);
    const noisyTicks = [];
    for (let i = 0; i < 100; i += 1) {
      noisyTicks.push(Math.round((400 + rng() * 1200) / BLE_RR_TICK_MS));
    }
    for (const p of groupBeatsIntoOneHzPackets(noisyTicks)) {
      clock2.setTime(1735506000000 + p.arrivalOffsetMs);
      mock2.emitHeartRate({ bpm: 75, rrTicks: p.rrTicks });
    }
    const hrv2 = ctrl2.getHrvSnapshot();
    assert.equal(hrv2.status, "abstain");
    assert.equal(hrv2.rmssdMs, null);
    assert.equal(hrv2.sdnnMs, null);
    await ctrl2.destroy();

    // 3. HR-only sensor (no RR bytes): streams valid HR tuples while HRV abstains cleanly
    const clock3 = createFakeClockAndTimers(1735507000000);
    const mock3 = createMockBleEnvironment({ deviceName: "Polar Verity Sense" });
    const hrOnlyTuples = [];
    const ctrl3 = createBleHrHrvController({
      env: mock3.env,
      now: clock3.now,
      setTimer: clock3.setTimer,
      clearTimer: clock3.clearTimer,
      onWearableTuple: (t) => hrOnlyTuples.push(t),
    });
    await ctrl3.connect();
    for (let s = 1; s <= 75; s += 1) {
      clock3.setTime(1735507000000 + s * 1000);
      mock3.emitHeartRate({
        bpm: 68 + (s % 4),
        contactSupported: true,
        contactDetected: true,
        rrTicks: [],
      });
    }
    assert.equal(hrOnlyTuples.length, 75);
    const hrv3 = ctrl3.getHrvSnapshot();
    assert.equal(hrv3.status, "abstain");
    assert.equal(hrv3.rmssdMs, null);
    assert.equal(hrv3.sdnnMs, null);
    assert.ok(hrv3.abstentionReasons.includes(ABSTENTION_REASONS.NO_VALID_DATA));
    await ctrl3.destroy();
  });
});

// ---------------------------------------------------------------------------
// G6 — Auto-Reconnect, Listener Hygiene & Disconnect/Pagehide Cleanup
// ---------------------------------------------------------------------------

describe("G6: Auto-Reconnect Backoff, Listener Hygiene & Disconnect/Pagehide Cleanup", () => {
  it("reconnects with bounded exponential backoff, zero duplicate listeners, and clean teardown", async () => {
    const startWall = 1735508000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Polar H10 9900" });

    const states = [];
    const readings = [];
    const errors = [];

    const ctrl = createBleHrHrvController({
      env: mock.env,
      pageTarget: mock.pageTarget,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
      maxReconnectAttempts: 3,
      baseReconnectDelayMs: 1000,
      maxReconnectDelayMs: 8000,
      onStateChange: (ev) => states.push(ev),
      onReading: (ev) => readings.push(ev),
      onError: (err) => errors.push(err),
    });

    await ctrl.connect();
    assert.deepEqual(mock.getListenerCounts(), {
      deviceDisconnect: 1,
      deviceTotal: 1,
      hrValueChanged: 1,
      hrTotal: 1,
      pageHide: 1,
      pageTotal: 1,
    });

    // Emit 1 reading before disconnect
    clock.setTime(startWall + 1000);
    mock.emitHeartRate({ bpm: 70, rrTicks: [878] });
    assert.equal(readings.length, 1);

    // Unexpected drop; fail 1st reconnect attempt, succeed on 2nd
    mock.setConnectFailureCount(1);
    mock.triggerUnexpectedDisconnect();
    assert.equal(ctrl.getState(), "reconnecting");
    assert.equal(mock.getListenerCounts().hrValueChanged, 0);
    assert.deepEqual(clock.getPendingDelays(), [1000]);

    // Advance 1000 ms -> 1st attempt fails -> schedules 2nd attempt at 2000 ms
    await clock.advanceBy(1000);
    assert.equal(ctrl.getState(), "reconnecting");
    assert.equal(errors.length, 1);
    assert.deepEqual(clock.getPendingDelays(), [2000]);

    // Advance 2000 ms -> 2nd attempt succeeds!
    await clock.advanceBy(2000);
    assert.equal(ctrl.getState(), "connected");
    assert.equal(ctrl.getMetrics().reconnectCount, 1);

    // Strictly 1 listener each (zero duplicates!)
    assert.deepEqual(mock.getListenerCounts(), {
      deviceDisconnect: 1,
      deviceTotal: 1,
      hrValueChanged: 1,
      hrTotal: 1,
      pageHide: 1,
      pageTotal: 1,
    });

    // Single emitted packet produces strictly 1 reading (no duplicate handler!)
    clock.setTime(startWall + 4500);
    mock.emitHeartRate({ bpm: 72, rrTicks: [853] });
    assert.equal(readings.length, 2);

    // Trigger disconnect during reconnecting -> must cancel timer & suppress reconnect
    mock.triggerUnexpectedDisconnect();
    assert.equal(ctrl.getState(), "reconnecting");
    assert.equal(clock.pendingTimerCount(), 1);

    await ctrl.disconnect({ clearData: false });
    assert.equal(ctrl.getState(), "disconnected");
    assert.equal(clock.pendingTimerCount(), 0);
    assert.equal(mock.getListenerCounts().deviceDisconnect, 0);
    assert.equal(mock.getListenerCounts().hrValueChanged, 0);

    // Advancing clock must NOT reconnect
    await clock.advanceBy(10000);
    assert.equal(ctrl.getState(), "disconnected");
    assert.equal(ctrl.getRecords().length, 2);

    // Late packet after disconnect is completely ignored
    mock.emitHeartRate({ bpm: 88, rrTicks: [700] });
    assert.equal(readings.length, 2);

    // Destroy purges data and removes pagehide listener
    await ctrl.destroy();
    assert.equal(ctrl.isDestroyed(), true);
    assert.equal(ctrl.getRecords().length, 0);
    assert.equal(ctrl.getMetrics().hrvRecordCount, 0);
    assert.equal(mock.getListenerCounts().pageHide, 0);
    assert.equal(mock.getListenerCounts().deviceTotal, 0);
    assert.equal(mock.getListenerCounts().hrTotal, 0);

    // Connect after destroy fails closed
    const postDestroy = await ctrl.connect();
    assert.equal(postDestroy.ok, false);
    assert.equal(postDestroy.code, "ERR_DESTROYED");
  });

  it("handles reconnect exhaustion, pagehide auto-cleanup, and disconnect during pending GATT connect", async () => {
    // 1. Reconnect exhaustion
    const clock1 = createFakeClockAndTimers(1735509000000);
    const mock1 = createMockBleEnvironment();
    const states1 = [];
    const ctrl1 = createBleHrHrvController({
      env: mock1.env,
      now: clock1.now,
      setTimer: clock1.setTimer,
      clearTimer: clock1.clearTimer,
      maxReconnectAttempts: 2,
      baseReconnectDelayMs: 500,
      onStateChange: (ev) => states1.push(ev),
    });
    await ctrl1.connect();
    mock1.setConnectFailureCount(5);
    mock1.triggerUnexpectedDisconnect();
    await clock1.advanceBy(500);
    await clock1.advanceBy(1000);
    assert.equal(ctrl1.getState(), "disconnected");
    assert.equal(states1[states1.length - 1].reason, "reconnect_exhausted");
    assert.equal(clock1.pendingTimerCount(), 0);
    await ctrl1.destroy();

    // 2. pagehide auto-disconnect + privacy clear
    const clock2 = createFakeClockAndTimers(1735510000000);
    const mock2 = createMockBleEnvironment();
    const ctrl2 = createBleHrHrvController({
      env: mock2.env,
      pageTarget: mock2.pageTarget,
      now: clock2.now,
      setTimer: clock2.setTimer,
      clearTimer: clock2.clearTimer,
    });
    await ctrl2.connect();
    mock2.emitHeartRate({ bpm: 71, rrTicks: [860] });
    assert.equal(ctrl2.getRecords().length, 1);

    mock2.triggerPageHide();
    await clock2.flushMicrotasks();
    assert.equal(ctrl2.getState(), "disconnected");
    assert.equal(ctrl2.getRecords().length, 0);
    assert.equal(ctrl2.getMetrics().hrvRecordCount, 0);
    assert.equal(mock2.getListenerCounts().hrValueChanged, 0);
    await ctrl2.destroy();

    // 3. disconnect() called while gatt.connect() is still pending
    const clock3 = createFakeClockAndTimers(1735511000000);
    const mock3 = createMockBleEnvironment({ connectDeferred: true });
    const ctrl3 = createBleHrHrvController({
      env: mock3.env,
      now: clock3.now,
      setTimer: clock3.setTimer,
      clearTimer: clock3.clearTimer,
    });
    const connectPromise = ctrl3.connect();
    await clock3.flushMicrotasks();
    assert.equal(ctrl3.getState(), "connecting");

    await ctrl3.disconnect({ clearData: true });
    mock3.resolvePendingConnect();
    const connectResult = await connectPromise;
    assert.equal(connectResult.ok, false);
    assert.equal(connectResult.code, "ERR_DISCONNECTED");
    assert.equal(ctrl3.getState(), "disconnected");
    assert.equal(mock3.getListenerCounts().hrValueChanged, 0);
    assert.equal(mock3.getListenerCounts().deviceDisconnect, 0);
    await ctrl3.destroy();
  });
});

// ---------------------------------------------------------------------------
// G7 — 30-Minute Retention Cap & Malformed Framing Error Resilience
// ---------------------------------------------------------------------------

describe("G7: 30-Minute Retention Cap & Malformed 0x2A37 Framing Resilience", () => {
  it("survives malformed binary packets and enforces strict 1800000 ms retention cap over 35 min", async () => {
    const startWall = 1735512000000;
    const clock = createFakeClockAndTimers(startWall);
    const mock = createMockBleEnvironment({ deviceName: "Garmin HRM-Pro" });
    const errors = [];

    const ctrl = createBleHrHrvController({
      env: mock.env,
      now: clock.now,
      setTimer: clock.setTimer,
      clearTimer: clock.clearTimer,
      hrvEvalIntervalMs: 60000, // Throttle periodic HRV eval during 35-min soak
      onError: (err) => errors.push(err),
    });
    await ctrl.connect();

    // Inject malformed 0x2A37 frames:
    // 1. Too short (1 byte)
    mock.emitPacket(new DataView(new Uint8Array([0x00]).buffer));
    // 2. 16-bit HR flag truncated (2 bytes)
    mock.emitPacket(new DataView(new Uint8Array([0x01, 0x48]).buffer));
    // 3. Odd RR bytes
    mock.emitPacket(new DataView(new Uint8Array([0x10, 0x48, 0x00, 0x04, 0x01]).buffer));
    // 4. Unexpected trailing bytes with RR clear (strict mode)
    mock.emitPacket(encodeHeartRatePacket({ bpm: 70, rrTicks: [], trailingBytes: 2 }));

    assert.equal(errors.length, 4);
    assert.equal(ctrl.getMetrics().parseErrorCount, 4);
    assert.deepEqual(
      errors.map((e) => e.code),
      [
        "ERR_PACKET_TOO_SHORT",
        "ERR_TRUNCATED_HR16",
        "ERR_ODD_RR_BYTES",
        "ERR_TRAILING_BYTES",
      ],
    );

    // Stream 35 minutes (2100 s) of realistic ~60 bpm (1024 ticks ≈ 1000 ms/beat)
    // so each 300 s analysis window genuinely contains >= 300,000 ms of clean beats.
    for (let s = 1; s <= 2100; s += 1) {
      clock.setTime(startWall + s * 1000);
      const tick = 1024 + Math.round(24 * Math.sin((2 * Math.PI * s) / 4));
      mock.emitHeartRate({
        bpm: 60,
        contactSupported: true,
        contactDetected: true,
        rrTicks: [tick],
      });
    }

    const records = ctrl.getRecords();
    const spanMs = records[records.length - 1][1] - records[0][1];
    assert.ok(spanMs <= 1800000, `Retained HR span ${spanMs} ms exceeded 30 min cap`);
    assert.ok(records.length <= 1801, `Retained HR count ${records.length} exceeded 1801`);
    assert.ok(
      ctrl.getMetrics().hrvRecordCount <= 1801,
      `Retained HRV count ${ctrl.getMetrics().hrvRecordCount} exceeded 1801`,
    );

    const hrv = ctrl.getHrvSnapshot();
    assert.equal(hrv.status, "ok");
    assert.equal(hrv.windowTier, "standard_300s");
    assert.ok(hrv.cleanDurationMs >= 300000 && hrv.cleanDurationMs <= 305000);

    // Snapshot & clear verification
    const snap = ctrl.getSnapshot();
    assert.equal(snap.state, "connected");
    assert.equal(snap.source, "ble_hr:garmin");
    assert.equal(snap.hrv.status, "ok");

    ctrl.clear();
    assert.equal(ctrl.getRecords().length, 0);
    assert.equal(ctrl.getHrvSnapshot().status, "abstain");

    await ctrl.destroy();
  });
});

// ---------------------------------------------------------------------------
// G8 — Resource Cap & Direct Engine Parity Smoke Check
// ---------------------------------------------------------------------------

describe("G8: Single-Threaded Resource Cap (< 100 MB RSS) & Direct Engine Parity", () => {
  it("stays strictly under 100 MB RSS and preserves exact 60.0 s / 10.0% boundaries", () => {
    // Exact 60.0 s boundary check
    const exact60 = new Array(60).fill(1000);
    const short599 = new Array(59).fill(1000).concat([900]);
    assert.equal(computeHrvFromRr(exact60).status, "ok");
    assert.equal(computeHrvFromRr(short599).status, "abstain");

    // Exact 10.0% vs 11.0% artifact boundary check
    const ok10 = new Array(100).fill(1000);
    for (let i = 0; i < 10; i += 1) ok10[i] = 100; // 10%
    const bad11 = new Array(100).fill(1000);
    for (let i = 0; i < 11; i += 1) bad11[i] = 100; // 11%
    assert.equal(computeHrvFromRr(ok10).status, "ok");
    assert.equal(computeHrvFromRr(bad11).status, "abstain");

    const rssMb = process.memoryUsage().rss / (1024 * 1024);
    assert.ok(rssMb < 100, `Node RSS ${rssMb.toFixed(2)} MB exceeded 100 MB cap`);
  });
});
