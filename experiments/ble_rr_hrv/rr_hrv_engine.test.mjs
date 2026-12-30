import { describe, it, after } from "node:test";
import assert from "node:assert/strict";

import {
  BLE_RR_TICK_MS,
  ABSTENTION_REASONS,
  ARTIFACT_REASONS,
  bleTickToMs,
  bleTicksToMs,
  computeHrvFromRr,
  computeHrvFromBleTicks,
  BleRrHrvSession,
} from "./rr_hrv_engine.mjs";

// ---------------------------------------------------------------------------
// Deterministic PRNG & Independent Reference Ground-Truth Helpers
// ---------------------------------------------------------------------------

function makeRng(seed) {
  let state = seed >>> 0;
  return function next() {
    state = (state + 0x6d2b79f5) >>> 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeGaussian(rng) {
  let spare = null;
  return function nextGaussian() {
    if (spare !== null) {
      const val = spare;
      spare = null;
      return val;
    }
    let u = 0;
    let v = 0;
    while (u <= 1e-12) u = rng();
    v = rng();
    const mag = Math.sqrt(-2.0 * Math.log(u));
    spare = mag * Math.sin(2.0 * Math.PI * v);
    return mag * Math.cos(2.0 * Math.PI * v);
  };
}

/**
 * Independent direct reference calculator for uncorrupted clean NN intervals.
 */
function referenceHrv(rrList) {
  const n = rrList.length;
  assert.ok(n >= 2, "referenceHrv requires >= 2 intervals");
  let sum = 0;
  for (let i = 0; i < n; i += 1) sum += rrList[i];
  const mean = sum / n;

  let sumSqDev = 0;
  for (let i = 0; i < n; i += 1) {
    const d = rrList[i] - mean;
    sumSqDev += d * d;
  }
  const sdnnMs = Math.sqrt(sumSqDev / (n - 1));

  let sumSqDiff = 0;
  for (let i = 1; i < n; i += 1) {
    const diff = rrList[i] - rrList[i - 1];
    sumSqDiff += diff * diff;
  }
  const rmssdMs = Math.sqrt(sumSqDiff / (n - 1));
  const lnRmssd = rmssdMs > 0 ? Math.log(rmssdMs) : null;
  return { rmssdMs, lnRmssd, sdnnMs, meanNnMs: mean, durationMs: sum };
}

/**
 * Generate a deterministic synthetic physiological sinus RR stream with RSA,
 * Mayer-wave LF oscillation, optional slow HR drift, and BLE 1/1024 s ticks.
 */
function generateSinusRr({
  durationSec = 120,
  baseRrMs = 850,
  rsaAmpMs = 45,
  rsaFreqHz = 0.23,
  lfAmpMs = 25,
  lfFreqHz = 0.095,
  driftMsPerSec = 0,
  microJitterMs = 2.0,
  seed = 101,
}) {
  const rng = makeRng(seed);
  const randn = makeGaussian(rng);
  const continuousMs = [];
  const bleTicks = [];
  const bleMs = [];

  let tSec = 0;
  while (tSec < durationSec) {
    const rrCont =
      baseRrMs +
      driftMsPerSec * tSec +
      rsaAmpMs * Math.sin(2 * Math.PI * rsaFreqHz * tSec) +
      lfAmpMs * Math.sin(2 * Math.PI * lfFreqHz * tSec + 0.7) +
      microJitterMs * randn();
    const tick = Math.round((rrCont * 1024) / 1000);
    const rrQ = tick * BLE_RR_TICK_MS;

    continuousMs.push(rrCont);
    bleTicks.push(tick);
    bleMs.push(rrQ);
    tSec += rrQ / 1000;
  }

  return {
    continuousMs,
    bleTicks,
    bleMs,
    truthContinuous: referenceHrv(continuousMs),
    truthBle: referenceHrv(bleMs),
  };
}

/**
 * Pack RR intervals into realistic 1 Hz BLE 0x180D BleHrRecordTuple notifications:
 * `[start, end, bpm, rrMs, contactOk, source]`
 */
function packIntoBleTuples(
  rrList,
  {
    startEpochMs = 1_735_500_000_000,
    contactOk = true,
    source = "ble_hr:polar_h10",
  } = {},
) {
  const tuples = [];
  let cursorMs = startEpochMs;
  let packetStart = startEpochMs;
  let bucket = [];
  let bucketDuration = 0;

  for (let i = 0; i < rrList.length; i += 1) {
    const rr = rrList[i];
    bucket.push(rr);
    const dt = Number.isFinite(rr) && rr > 0 ? rr : 800;
    bucketDuration += dt;
    cursorMs += dt;

    if (bucketDuration >= 950 || i === rrList.length - 1) {
      const avgRr = bucketDuration / bucket.length;
      const bpm = Math.round(60000 / Math.max(300, avgRr));
      tuples.push([
        Math.round(packetStart),
        Math.round(cursorMs),
        bpm,
        bucket,
        contactOk,
        source,
      ]);
      packetStart = cursorMs;
      bucket = [];
      bucketDuration = 0;
    }
  }

  return tuples;
}

// Track summary metrics across tests for final diagnostic readout
const metricsLog = {
  cleanMaxRmssdParityErr: 0,
  cleanMaxSdnnParityErr: 0,
  cleanMaxLnRmssdParityErr: 0,
  cleanMaxContRmssdErr: 0,
  cleanMaxContSdnnErr: 0,
  cleanMaxFpRate: 0,
  ectopicInjected: 0,
  ectopicDetected: 0,
  ectopicNormalBeats: 0,
  ectopicNormalFp: 0,
  ectopicMaxRmssdErr: 0,
  ectopicMaxSdnnErr: 0,
  missedInjected: 0,
  missedDetected: 0,
  missedMaxRmssdErr: 0,
  missedMaxSdnnErr: 0,
  corruptedTotal: 0,
  corruptedAbstained: 0,
};

// ---------------------------------------------------------------------------
// T1 — Clean Sinus Rhythm Accuracy (Multi-Regime Ground-Truth Fidelity)
// ---------------------------------------------------------------------------

describe("T1: Clean Sinus Rhythm Accuracy & BLE 1/1024 s Ground-Truth Parity", () => {
  const regimes = [
    {
      name: "low-HRV elevated HR (~92 BPM, RMSSD ~15 ms)",
      params: {
        durationSec: 120,
        baseRrMs: 650,
        rsaAmpMs: 14,
        rsaFreqHz: 0.25,
        lfAmpMs: 18,
        lfFreqHz: 0.10,
        microJitterMs: 1.2,
        seed: 11,
      },
    },
    {
      name: "normal resting sinus (~71 BPM, RMSSD ~42 ms)",
      params: {
        durationSec: 120,
        baseRrMs: 850,
        rsaAmpMs: 36,
        rsaFreqHz: 0.23,
        lfAmpMs: 30,
        lfFreqHz: 0.095,
        microJitterMs: 2.0,
        seed: 22,
      },
    },
    {
      name: "high-HRV athletic RSA (~57 BPM, RMSSD ~88 ms)",
      params: {
        durationSec: 150,
        baseRrMs: 1050,
        rsaAmpMs: 74,
        rsaFreqHz: 0.20,
        lfAmpMs: 42,
        lfFreqHz: 0.085,
        microJitterMs: 2.5,
        seed: 33,
      },
    },
    {
      name: "slow HR recovery drift (750 -> 950 ms over 120 s)",
      params: {
        durationSec: 120,
        baseRrMs: 750,
        rsaAmpMs: 32,
        rsaFreqHz: 0.24,
        lfAmpMs: 20,
        lfFreqHz: 0.09,
        driftMsPerSec: 200 / 120,
        microJitterMs: 1.8,
        seed: 44,
      },
    },
  ];

  for (const regime of regimes) {
    it(`recovers exact RMSSD, lnRMSSD, SDNN on ${regime.name}`, () => {
      const synth = generateSinusRr(regime.params);
      const res = computeHrvFromBleTicks(synth.bleTicks);

      assert.equal(res.status, "ok");
      assert.equal(res.valid, true);
      assert.deepEqual(res.abstentionReasons, []);

      const fpRate = res.artifactCount / res.totalBeatCount;
      metricsLog.cleanMaxFpRate = Math.max(metricsLog.cleanMaxFpRate, fpRate);
      assert.ok(
        fpRate <= 0.01,
        `False positive rate ${(fpRate * 100).toFixed(2)}% exceeds 1.0% gate`,
      );

      const rmssdParityErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
      const sdnnParityErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
      const lnRmssdParityErr = Math.abs(res.lnRmssd - synth.truthBle.lnRmssd);

      metricsLog.cleanMaxRmssdParityErr = Math.max(
        metricsLog.cleanMaxRmssdParityErr,
        rmssdParityErr,
      );
      metricsLog.cleanMaxSdnnParityErr = Math.max(
        metricsLog.cleanMaxSdnnParityErr,
        sdnnParityErr,
      );
      metricsLog.cleanMaxLnRmssdParityErr = Math.max(
        metricsLog.cleanMaxLnRmssdParityErr,
        lnRmssdParityErr,
      );

      assert.ok(
        rmssdParityErr <= 0.01,
        `Quantized RMSSD parity error ${rmssdParityErr.toFixed(4)} ms > 0.01 ms`,
      );
      assert.ok(
        sdnnParityErr <= 0.01,
        `Quantized SDNN parity error ${sdnnParityErr.toFixed(4)} ms > 0.01 ms`,
      );
      assert.ok(
        lnRmssdParityErr <= 0.001,
        `Quantized lnRMSSD parity error ${lnRmssdParityErr.toFixed(5)} > 0.001`,
      );

      // Compare against pre-quantization continuous ground truth
      const contRmssdErr = Math.abs(res.rmssdMs - synth.truthContinuous.rmssdMs);
      const contSdnnErr = Math.abs(res.sdnnMs - synth.truthContinuous.sdnnMs);
      const contLnErr = Math.abs(res.lnRmssd - synth.truthContinuous.lnRmssd);

      metricsLog.cleanMaxContRmssdErr = Math.max(
        metricsLog.cleanMaxContRmssdErr,
        contRmssdErr,
      );
      metricsLog.cleanMaxContSdnnErr = Math.max(
        metricsLog.cleanMaxContSdnnErr,
        contSdnnErr,
      );

      assert.ok(
        contRmssdErr <= 0.5,
        `Continuous RMSSD error ${contRmssdErr.toFixed(4)} ms > 0.5 ms`,
      );
      assert.ok(
        contSdnnErr <= 0.5,
        `Continuous SDNN error ${contSdnnErr.toFixed(4)} ms > 0.5 ms`,
      );
      assert.ok(
        contLnErr <= 0.01,
        `Continuous lnRMSSD error ${contLnErr.toFixed(5)} > 0.01`,
      );
    });
  }
});

// ---------------------------------------------------------------------------
// T2 — Ectopic PVC Spikes (Classic, Subtle Low-HRV, Isolated, Edge)
// ---------------------------------------------------------------------------

describe("T2: Ectopic PVC Spike Rejection & Clean Recovery", () => {
  it("rejects classic PVC + compensatory pause (±30%) without flagging normal neighbor", () => {
    const synth = generateSinusRr({
      durationSec: 120,
      baseRrMs: 850,
      rsaAmpMs: 35,
      lfAmpMs: 22,
      seed: 201,
    });
    const corrupted = synth.bleMs.slice();
    const pvcStarts = [30, 80];
    const injectedSet = new Set();

    for (const idx of pvcStarts) {
      const base = corrupted[idx];
      corrupted[idx] = Math.round((base * 0.68 * 1024) / 1000) * BLE_RR_TICK_MS;
      corrupted[idx + 1] =
        Math.round((base * 1.32 * 1024) / 1000) * BLE_RR_TICK_MS;
      injectedSet.add(idx);
      injectedSet.add(idx + 1);
    }

    const unfiltered = referenceHrv(corrupted);
    const res = computeHrvFromRr(corrupted, { includeBeatAudit: true });

    assert.equal(res.status, "ok");
    assert.equal(res.valid, true);

    let detected = 0;
    let normalFp = 0;
    for (const beat of res.beatAudit) {
      if (injectedSet.has(beat.index)) {
        if (!beat.clean) detected += 1;
      } else if (!beat.clean) {
        normalFp += 1;
      }
    }

    metricsLog.ectopicInjected += injectedSet.size;
    metricsLog.ectopicDetected += detected;
    metricsLog.ectopicNormalBeats += corrupted.length - injectedSet.size;
    metricsLog.ectopicNormalFp += normalFp;

    assert.equal(detected, injectedSet.size, "Must detect 100% of PVC + pause beats");
    // Specifically verify normal beat immediately after compensatory pause is preserved
    for (const idx of pvcStarts) {
      assert.equal(
        res.beatAudit[idx + 2].clean,
        true,
        `Normal beat ${idx + 2} after compensatory pause must not be falsely rejected`,
      );
    }
    assert.ok(
      normalFp / (corrupted.length - injectedSet.size) <= 0.02,
      "Normal-beat FP rate must be <= 2%",
    );

    const rmssdErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
    const lnErr = Math.abs(res.lnRmssd - synth.truthBle.lnRmssd);
    const unfilteredRmssdErr = Math.abs(unfiltered.rmssdMs - synth.truthBle.rmssdMs);

    metricsLog.ectopicMaxRmssdErr = Math.max(metricsLog.ectopicMaxRmssdErr, rmssdErr);
    metricsLog.ectopicMaxSdnnErr = Math.max(metricsLog.ectopicMaxSdnnErr, sdnnErr);

    assert.ok(
      unfilteredRmssdErr > 25,
      "Sanity check: unfiltered PVC stream must heavily corrupt RMSSD",
    );
    assert.ok(rmssdErr <= 2.0, `Recovered RMSSD err ${rmssdErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(sdnnErr <= 2.0, `Recovered SDNN err ${sdnnErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(lnErr <= 0.05, `Recovered lnRMSSD err ${lnErr.toFixed(4)} > 0.05`);
  });

  it("rejects subtle low-HRV PVC (±16%, below Malik 20%) via Lipponen-Tarvainen mRR/dRR", () => {
    const synth = generateSinusRr({
      durationSec: 120,
      baseRrMs: 650,
      rsaAmpMs: 12,
      lfAmpMs: 14,
      microJitterMs: 1.0,
      seed: 202,
    });
    const corrupted = synth.bleMs.slice();
    const pvcIdx = 60;
    const base = corrupted[pvcIdx];
    // ±16% is strictly below Malik's 20% relative cutoff!
    corrupted[pvcIdx] = Math.round((base * 0.84 * 1024) / 1000) * BLE_RR_TICK_MS;
    corrupted[pvcIdx + 1] =
      Math.round((base * 1.16 * 1024) / 1000) * BLE_RR_TICK_MS;
    const injectedSet = new Set([pvcIdx, pvcIdx + 1]);

    const res = computeHrvFromRr(corrupted, { includeBeatAudit: true });
    assert.equal(res.status, "ok");

    let detected = 0;
    let normalFp = 0;
    for (const beat of res.beatAudit) {
      if (injectedSet.has(beat.index)) {
        if (!beat.clean) detected += 1;
      } else if (!beat.clean) {
        normalFp += 1;
      }
    }

    metricsLog.ectopicInjected += injectedSet.size;
    metricsLog.ectopicDetected += detected;
    metricsLog.ectopicNormalBeats += corrupted.length - injectedSet.size;
    metricsLog.ectopicNormalFp += normalFp;

    assert.equal(detected, 2, "LT mRR/dRR must catch both ±16% subtle PVC beats");
    assert.equal(
      res.beatAudit[pvcIdx + 2].clean,
      true,
      "Normal beat after subtle compensatory pause must stay clean",
    );
    assert.ok(
      res.artifactBreakdown.ltMrr + res.artifactBreakdown.ltDrr >= 2,
      "Subtle ±16% PVC should be caught by LT mRR/dRR rules rather than Malik",
    );

    const rmssdErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
    metricsLog.ectopicMaxRmssdErr = Math.max(metricsLog.ectopicMaxRmssdErr, rmssdErr);
    metricsLog.ectopicMaxSdnnErr = Math.max(metricsLog.ectopicMaxSdnnErr, sdnnErr);

    assert.ok(rmssdErr <= 2.0, `Subtle PVC RMSSD err ${rmssdErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(sdnnErr <= 2.0, `Subtle PVC SDNN err ${sdnnErr.toFixed(3)} ms > 2.0 ms`);
  });

  it("rejects isolated premature beat (-28%) and boundary edge ectopics (index 0 and N-1)", () => {
    const synth = generateSinusRr({
      durationSec: 110,
      baseRrMs: 820,
      rsaAmpMs: 30,
      lfAmpMs: 20,
      seed: 203,
    });
    const corrupted = synth.bleMs.slice();
    const last = corrupted.length - 1;
    const injectedSet = new Set([0, 45, last]);

    corrupted[0] = Math.round((820 * 0.70 * 1024) / 1000) * BLE_RR_TICK_MS;
    corrupted[45] = Math.round((820 * 0.72 * 1024) / 1000) * BLE_RR_TICK_MS;
    corrupted[last] = Math.round((820 * 1.32 * 1024) / 1000) * BLE_RR_TICK_MS;

    const res = computeHrvFromRr(corrupted, { includeBeatAudit: true });
    assert.equal(res.status, "ok");

    let detected = 0;
    let normalFp = 0;
    for (const beat of res.beatAudit) {
      if (injectedSet.has(beat.index)) {
        if (!beat.clean) detected += 1;
      } else if (!beat.clean) {
        normalFp += 1;
      }
    }

    metricsLog.ectopicInjected += injectedSet.size;
    metricsLog.ectopicDetected += detected;
    metricsLog.ectopicNormalBeats += corrupted.length - injectedSet.size;
    metricsLog.ectopicNormalFp += normalFp;

    assert.equal(detected, 3, "Must detect isolated and edge ectopics");
    assert.equal(res.beatAudit[1].clean, true);
    assert.equal(res.beatAudit[46].clean, true);

    const rmssdErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
    metricsLog.ectopicMaxRmssdErr = Math.max(metricsLog.ectopicMaxRmssdErr, rmssdErr);
    metricsLog.ectopicMaxSdnnErr = Math.max(metricsLog.ectopicMaxSdnnErr, sdnnErr);

    assert.ok(rmssdErr <= 2.0, `Edge ectopic RMSSD err ${rmssdErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(sdnnErr <= 2.0, `Edge ectopic SDNN err ${sdnnErr.toFixed(3)} ms > 2.0 ms`);
  });
});

// ---------------------------------------------------------------------------
// T3 — Missed-Beat 2x Doubling (and 3x Tripling)
// ---------------------------------------------------------------------------

describe("T3: Missed-Beat 2x Doubling & 3x Tripling Rejection", () => {
  it("rejects in-range 2x missed beats (~1680 ms) and 3x missed beat (>2000 ms) without bridging gap", () => {
    const synth = generateSinusRr({
      durationSec: 120,
      baseRrMs: 840,
      rsaAmpMs: 34,
      lfAmpMs: 24,
      seed: 301,
    });
    const base = synth.bleMs;

    // Build stream with three 2x merged beats (inside [300, 2000] ms) and one 3x beat (>2000 ms)
    const corrupted = [];
    const missedIndices = new Set();
    let i = 0;
    while (i < base.length) {
      if (i === 25 || i === 65 || i === 100) {
        missedIndices.add(corrupted.length);
        corrupted.push(base[i] + base[i + 1]); // ~1680 ms (in-range 2x doubling)
        i += 2;
      } else if (i === 120 && i + 2 < base.length) {
        missedIndices.add(corrupted.length);
        corrupted.push(base[i] + base[i + 1] + base[i + 2]); // ~2520 ms (>2000 ms 3x)
        i += 3;
      } else {
        corrupted.push(base[i]);
        i += 1;
      }
    }

    const res = computeHrvFromRr(corrupted, { includeBeatAudit: true });
    assert.equal(res.status, "ok");
    assert.equal(res.valid, true);

    let detected = 0;
    for (const idx of missedIndices) {
      assert.equal(res.beatAudit[idx].clean, false, `Missed beat at ${idx} must be rejected`);
      assert.equal(
        res.beatAudit[idx].clinicalClass,
        "missed_beat",
        `Missed beat at ${idx} must be classified as missed_beat`,
      );
      detected += 1;
    }

    metricsLog.missedInjected += missedIndices.size;
    metricsLog.missedDetected += detected;
    assert.equal(res.artifactBreakdown.missedBeat, missedIndices.size);

    // Verify contiguous-pair count excludes both pairs touching each interior missed beat
    const expectedPairs = corrupted.length - 1 - 2 * missedIndices.size;
    assert.equal(
      res.contiguousPairCount,
      expectedPairs,
      "Contiguous pair count must never bridge across rejected missed beats",
    );

    const rmssdErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
    const lnErr = Math.abs(res.lnRmssd - synth.truthBle.lnRmssd);

    metricsLog.missedMaxRmssdErr = Math.max(metricsLog.missedMaxRmssdErr, rmssdErr);
    metricsLog.missedMaxSdnnErr = Math.max(metricsLog.missedMaxSdnnErr, sdnnErr);

    assert.ok(rmssdErr <= 2.0, `Missed-beat RMSSD err ${rmssdErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(sdnnErr <= 2.0, `Missed-beat SDNN err ${sdnnErr.toFixed(3)} ms > 2.0 ms`);
    assert.ok(lnErr <= 0.05, `Missed-beat lnRMSSD err ${lnErr.toFixed(4)} > 0.05`);
  });
});

// ---------------------------------------------------------------------------
// T4 — Burst Dropout (Minor Recoverable vs Severe Fail-Closed)
// ---------------------------------------------------------------------------

describe("T4: Burst Dropout (Contact Loss, Out-of-Range & BLE Timestamp Outage)", () => {
  it("T4A: recovers cleanly from minor ~5% contact-loss burst inside 110 s stream", () => {
    const synth = generateSinusRr({
      durationSec: 110,
      baseRrMs: 850,
      rsaAmpMs: 36,
      lfAmpMs: 25,
      seed: 401,
    });
    const tuples = packIntoBleTuples(synth.bleMs);
    // Mark 4 consecutive ~1 s packets in the middle as contactOk = false (~4–5 beats)
    const burstStart = Math.floor(tuples.length / 2);
    let burstBeats = 0;
    for (let p = burstStart; p < burstStart + 4; p += 1) {
      tuples[p] = [...tuples[p]];
      tuples[p][4] = false; // contactOk = false
      burstBeats += tuples[p][3].length;
    }

    const res = computeHrvFromRr(tuples);
    assert.equal(res.status, "ok");
    assert.equal(res.valid, true);
    assert.equal(res.artifactBreakdown.noContact, burstBeats);
    assert.ok(res.artifactFraction <= 0.10);

    const rmssdErr = Math.abs(res.rmssdMs - synth.truthBle.rmssdMs);
    const sdnnErr = Math.abs(res.sdnnMs - synth.truthBle.sdnnMs);
    assert.ok(rmssdErr <= 2.5, `Minor burst RMSSD err ${rmssdErr.toFixed(3)} ms > 2.5 ms`);
    assert.ok(sdnnErr <= 2.5, `Minor burst SDNN err ${sdnnErr.toFixed(3)} ms > 2.5 ms`);
  });

  it("T4B-1: abstains fail-closed on severe >10% out-of-range / zero burst", () => {
    const synth = generateSinusRr({
      durationSec: 100,
      baseRrMs: 850,
      rsaAmpMs: 35,
      seed: 402,
    });
    const corrupted = synth.bleMs.slice();
    for (let i = 40; i < 60; i += 1) {
      corrupted[i] = i % 2 === 0 ? 0 : 2600;
    }
    const res = computeHrvFromRr(corrupted);
    metricsLog.corruptedTotal += 1;
    if (res.status === "abstain") metricsLog.corruptedAbstained += 1;

    assert.equal(res.status, "abstain");
    assert.equal(res.valid, false);
    assert.equal(res.rmssdMs, null);
    assert.equal(res.lnRmssd, null);
    assert.equal(res.sdnnMs, null);
    assert.ok(
      res.abstentionReasons.includes(ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION),
    );
  });

  it("T4B-2: abstains fail-closed on 15 s silent BLE packet outage (missing packets)", () => {
    const synth = generateSinusRr({
      durationSec: 90,
      baseRrMs: 850,
      rsaAmpMs: 35,
      seed: 403,
    });
    const tuples = packIntoBleTuples(synth.bleMs);
    // Insert a 15-second silent dropout in the middle (empty contact-lost packets)
    const splitIdx = Math.floor(tuples.length / 2);
    const gapMs = 15_000;
    const withGap = [];
    for (let i = 0; i < splitIdx; i += 1) {
      withGap.push(tuples[i]);
    }
    // Simulate Polar H10 sending empty contact-lost packets during outage
    const lastEnd = tuples[splitIdx - 1][1];
    for (let s = 1; s <= 14; s += 1) {
      withGap.push([
        lastEnd + (s - 1) * 1000,
        lastEnd + s * 1000,
        0,
        [],
        false,
        "ble_hr:polar_h10",
      ]);
    }
    for (let i = splitIdx; i < tuples.length; i += 1) {
      const t = tuples[i];
      withGap.push([t[0] + gapMs, t[1] + gapMs, t[2], t[3], t[4], t[5]]);
    }

    const res = computeHrvFromRr(withGap);
    metricsLog.corruptedTotal += 1;
    if (res.status === "abstain") metricsLog.corruptedAbstained += 1;

    assert.equal(res.status, "abstain");
    assert.equal(res.valid, false);
    assert.equal(res.rmssdMs, null);
    assert.equal(res.sdnnMs, null);
    assert.ok(res.artifactBreakdown.gapCount === 1);
    assert.ok(res.artifactBreakdown.estimatedGapBeats >= 15);
    assert.ok(
      res.abstentionReasons.includes(ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION),
    );
  });

  it("T4C: abstains fail-closed when burst pushes clean duration below 60 s", () => {
    const synth = generateSinusRr({
      durationSec: 64,
      baseRrMs: 850,
      rsaAmpMs: 30,
      seed: 404,
    });
    const corrupted = synth.bleMs.slice();
    // Corrupt 7 beats (~6 s -> ~9.2% artifact rate, under 10%, but clean duration < 60 s!)
    for (let i = 20; i < 27; i += 1) {
      corrupted[i] = 150;
    }
    const res = computeHrvFromRr(corrupted);
    metricsLog.corruptedTotal += 1;
    if (res.status === "abstain") metricsLog.corruptedAbstained += 1;

    assert.equal(res.status, "abstain");
    assert.equal(res.valid, false);
    assert.equal(res.rmssdMs, null);
    assert.equal(res.lnRmssd, null);
    assert.equal(res.sdnnMs, null);
    assert.ok(res.cleanDurationMs < 60000);
    assert.ok(
      res.abstentionReasons.includes(ABSTENTION_REASONS.INSUFFICIENT_CLEAN_DURATION),
    );
  });
});

// ---------------------------------------------------------------------------
// T5 — Noisy Non-Cardiac RR Streams (100% Fail-Closed Abstention)
// ---------------------------------------------------------------------------

describe("T5: Noisy Non-Cardiac RR Streams (Fail-Closed Abstention)", () => {
  const rng = makeRng(505);
  const randn = makeGaussian(rng);

  const scenarios = [
    {
      name: "wide uniform random [300, 2000] ms",
      build: () => Array.from({ length: 110 }, () => 300 + rng() * 1700),
    },
    {
      name: "loose-strap Gaussian noise (mean 800, sd 220 ms)",
      build: () => Array.from({ length: 120 }, () => 800 + randn() * 220),
    },
    {
      name: "moderate uniform noise [600, 1100] ms",
      build: () => Array.from({ length: 110 }, () => 600 + rng() * 500),
    },
    {
      name: "adversarial bounded white noise [690, 1010] ms (inside ±19% of mean)",
      build: () => Array.from({ length: 120 }, () => 690 + rng() * 320),
    },
    {
      name: "alternating bimodal chatter (620 / 980 ms)",
      build: () => Array.from({ length: 110 }, (_, i) => (i % 2 === 0 ? 620 : 980)),
    },
    {
      name: "tighter bimodal chatter (720 / 880 ms)",
      build: () => Array.from({ length: 110 }, (_, i) => (i % 2 === 0 ? 720 : 880)),
    },
    {
      name: "all-zero stuck sensor",
      build: () => Array.from({ length: 100 }, () => 0),
    },
    {
      name: "all-NaN corrupt stream",
      build: () => Array.from({ length: 100 }, () => Number.NaN),
    },
    {
      name: "all contactOk=false packets",
      build: () =>
        packIntoBleTuples(
          Array.from({ length: 100 }, () => 800),
          { contactOk: false },
        ),
    },
    {
      name: "empty input",
      build: () => [],
    },
  ];

  for (const sc of scenarios) {
    it(`abstains fail-closed on ${sc.name}`, () => {
      const res = computeHrvFromRr(sc.build());
      metricsLog.corruptedTotal += 1;
      if (res.status === "abstain") metricsLog.corruptedAbstained += 1;

      assert.equal(res.status, "abstain");
      assert.equal(res.valid, false);
      assert.equal(res.rmssdMs, null);
      assert.equal(res.lnRmssd, null);
      assert.equal(res.sdnnMs, null);
      assert.equal(res.meanNnMs, null);
      assert.equal(res.meanHrBpm, null);
      assert.ok(res.abstentionReasons.length >= 1);
    });
  }
});

// ---------------------------------------------------------------------------
// T6 — Boundary Conditions, BLE 1/1024 s Contract & Streaming Session Parity
// ---------------------------------------------------------------------------

describe("T6: Boundaries, BLE 1/1024 s Precision & BleRrHrvSession Parity", () => {
  it("converts BLE 0x180D 1/1024 s ticks with exact IEEE-754 precision and physiological cutoffs", () => {
    assert.equal(BLE_RR_TICK_MS, 0.9765625);
    assert.equal(bleTickToMs(1024), 1000);
    assert.equal(bleTickToMs(819), 799.8046875);
    assert.equal(bleTickToMs(307), 299.8046875); // < 300 ms -> reject
    assert.equal(bleTickToMs(308), 300.78125); // >= 300 ms -> accept
    assert.equal(bleTickToMs(2048), 2000); // <= 2000 ms -> accept
    assert.equal(bleTickToMs(2049), 2000.9765625); // > 2000 ms -> reject
    assert.ok(Number.isNaN(bleTickToMs(-1)));
    assert.ok(Number.isNaN(bleTickToMs(Number.NaN)));

    // Build 100 clean beats (~80 s) + test ticks 307 (<300) and 2049 (>2000)
    const ticks = Array.from({ length: 100 }, () => 819);
    ticks[10] = 307;
    ticks[20] = 2049;
    const res = computeHrvFromBleTicks(ticks, { includeBeatAudit: true });
    assert.equal(res.status, "ok");
    assert.equal(res.beatAudit[10].clean, false);
    assert.equal(res.beatAudit[10].reason, ARTIFACT_REASONS.OUT_OF_RANGE);
    assert.equal(res.beatAudit[20].clean, false);
    assert.equal(res.beatAudit[20].reason, ARTIFACT_REASONS.OUT_OF_RANGE);

    // Constant zero-variance metronome must yield rmssdMs = 0 and lnRmssd = null (never -Infinity)
    assert.equal(res.rmssdMs, 0);
    assert.equal(res.lnRmssd, null);
    assert.equal(res.sdnnMs, 0);
  });

  it("enforces exact 60.0 s clean duration boundary (60000 ms ok vs 59900 ms abstain)", () => {
    // 60 beats * 1000 ms = 60000 ms exact
    const ok60s = Array.from({ length: 60 }, (_, i) => 1000 + (i % 2 === 0 ? 10 : -10));
    const resOk = computeHrvFromRr(ok60s);
    assert.equal(resOk.status, "ok");
    assert.equal(resOk.cleanDurationMs, 60000);
    assert.equal(resOk.windowTier, "ultra_short_60s");

    // Smooth clean 59900 ms (< 60000 ms: 50 beats @ 998 ms + 10 beats @ 1000 ms = 59900 ms)
    const short599 = Array.from({ length: 60 }, (_, i) => (i < 50 ? 998 : 1000));
    const resShort = computeHrvFromRr(short599);
    assert.equal(resShort.status, "abstain");
    assert.equal(resShort.artifactCount, 0);
    assert.equal(resShort.cleanDurationMs, 59900);
    assert.ok(
      resShort.abstentionReasons.includes(ABSTENTION_REASONS.INSUFFICIENT_CLEAN_DURATION),
    );
  });

  it("enforces exact 10.0% artifact fraction boundary (10/100 ok vs 11/100 abstain)", () => {
    const clean100 = Array.from(
      { length: 100 },
      (_, i) => 800 + Math.round(15 * Math.sin((2 * Math.PI * i) / 6)),
    );

    const exact10 = clean100.slice();
    for (let k = 0; k < 10; k += 1) exact10[k * 9 + 3] = 2500; // 10/100 = 0.10 exact
    const res10 = computeHrvFromRr(exact10);
    assert.equal(res10.status, "ok");
    assert.equal(res10.artifactCount, 10);
    assert.equal(res10.artifactFraction, 0.10);

    const over11 = exact10.slice();
    over11[95] = 2500; // 11/100 = 0.11 > 0.10
    const res11 = computeHrvFromRr(over11);
    assert.equal(res11.status, "abstain");
    assert.equal(res11.artifactCount, 11);
    assert.equal(res11.rmssdMs, null);
    assert.ok(
      res11.abstentionReasons.includes(ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION),
    );
  });

  it("classifies 120 s and 300 s window tiers accurately", () => {
    const s150 = generateSinusRr({ durationSec: 150, baseRrMs: 850, seed: 601 });
    assert.equal(computeHrvFromRr(s150.bleMs).windowTier, "short_120s");

    const s310 = generateSinusRr({ durationSec: 310, baseRrMs: 850, seed: 602 });
    assert.equal(computeHrvFromRr(s310.bleMs).windowTier, "standard_300s");
  });

  it("matches batch output identically in BleRrHrvSession and caps 30-min retention buffer", () => {
    const synth = generateSinusRr({
      durationSec: 140,
      baseRrMs: 840,
      rsaAmpMs: 38,
      lfAmpMs: 25,
      seed: 603,
    });
    const tuples = packIntoBleTuples(synth.bleMs, { contactOk: null });
    const batch = computeHrvFromRr(tuples);

    const session = new BleRrHrvSession({ analysisWindowMs: 300_000 });
    session.pushReadings(tuples);
    const streamed = session.evaluate();

    assert.equal(streamed.status, "ok");
    assert.ok(Math.abs(streamed.rmssdMs - batch.rmssdMs) < 1e-12);
    assert.ok(Math.abs(streamed.lnRmssd - batch.lnRmssd) < 1e-12);
    assert.ok(Math.abs(streamed.sdnnMs - batch.sdnnMs) < 1e-12);

    // Retention cap test: push 35 minutes of 1 Hz notifications, ensure pruning caps size <= ~1801
    const longSession = new BleRrHrvSession({
      windowRetentionMs: 1_800_000,
      analysisWindowMs: 300_000,
    });
    const baseTs = 1_735_500_000_000;
    for (let sec = 0; sec < 2100; sec += 1) {
      const rr = 800 + 25 * Math.sin(2 * Math.PI * 0.22 * sec);
      longSession.pushReading({
        timestampMs: baseTs + sec * 1000,
        rrIntervalsRaw: [Math.round((rr * 1024) / 1000)],
        contactOk: true,
      });
    }
    assert.ok(
      longSession.size <= 1805,
      `Retention cap failed: buffer grew to ${longSession.size} packets`,
    );
    const longEval = longSession.evaluate();
    assert.equal(longEval.status, "ok");
    assert.equal(longEval.windowTier, "short_120s"); // 300 packets * ~0.8 s = ~240 s clean RR

    longSession.clear();
    assert.equal(longSession.size, 0);
    assert.equal(longSession.evaluate().status, "abstain");
  });

  it("handles TypedArray inputs (Uint16Array BLE ticks and Float64Array ms)", () => {
    const synth = generateSinusRr({ durationSec: 90, baseRrMs: 800, seed: 604 });
    const u16 = Uint16Array.from(synth.bleTicks);
    const f64 = Float64Array.from(synth.bleMs);

    const resU16 = computeHrvFromRr(u16);
    const resF64 = computeHrvFromRr(f64);
    assert.equal(resU16.status, "ok");
    assert.equal(resF64.status, "ok");
    assert.ok(Math.abs(resU16.rmssdMs - resF64.rmssdMs) < 1e-12);
    assert.equal(bleTicksToMs(u16).length, synth.bleTicks.length);
  });
});

// ---------------------------------------------------------------------------
// T7 — Resource Gate (< 80 MB Peak RSS) & Summary Audit Output
// ---------------------------------------------------------------------------

describe("T7: Resource Cap & Aggregate Preregistration Gate Verification", () => {
  it("satisfies aggregate recall, abstention, and < 80 MB RSS gates", () => {
    const rssMb = process.memoryUsage().rss / (1024 * 1024);
    const ectopicRecall =
      metricsLog.ectopicInjected > 0
        ? metricsLog.ectopicDetected / metricsLog.ectopicInjected
        : 0;
    const missedRecall =
      metricsLog.missedInjected > 0
        ? metricsLog.missedDetected / metricsLog.missedInjected
        : 0;
    const abstentionRate =
      metricsLog.corruptedTotal > 0
        ? metricsLog.corruptedAbstained / metricsLog.corruptedTotal
        : 0;

    assert.ok(ectopicRecall >= 0.98, `Ectopic recall ${ectopicRecall} < 0.98`);
    assert.ok(missedRecall >= 0.98, `Missed-beat recall ${missedRecall} < 0.98`);
    assert.equal(abstentionRate, 1.0, `Corrupted abstention rate ${abstentionRate} < 1.0`);
    assert.ok(rssMb < 80, `RSS ${rssMb.toFixed(2)} MB >= 80 MB cap`);
  });
});

after(() => {
  const rssMb = process.memoryUsage().rss / (1024 * 1024);
  const ectopicRecall =
    metricsLog.ectopicInjected > 0
      ? (100 * metricsLog.ectopicDetected) / metricsLog.ectopicInjected
      : 0;
  const ectopicNormalFpPct =
    metricsLog.ectopicNormalBeats > 0
      ? (100 * metricsLog.ectopicNormalFp) / metricsLog.ectopicNormalBeats
      : 0;
  const missedRecall =
    metricsLog.missedInjected > 0
      ? (100 * metricsLog.missedDetected) / metricsLog.missedInjected
      : 0;
  const abstentionPct =
    metricsLog.corruptedTotal > 0
      ? (100 * metricsLog.corruptedAbstained) / metricsLog.corruptedTotal
      : 0;

  console.log("\n=== BLE 0x180D RR-HRV ENGINE BENCHMARK SUMMARY ===");
  console.log(
    `Clean sinus parity vs BLE-quantized GT : max RMSSD err=${metricsLog.cleanMaxRmssdParityErr.toFixed(6)} ms | max SDNN err=${metricsLog.cleanMaxSdnnParityErr.toFixed(6)} ms | max lnRMSSD err=${metricsLog.cleanMaxLnRmssdParityErr.toFixed(6)} | max FP=${(metricsLog.cleanMaxFpRate * 100).toFixed(2)}%`,
  );
  console.log(
    `Clean sinus vs continuous pre-quant GT : max RMSSD err=${metricsLog.cleanMaxContRmssdErr.toFixed(4)} ms | max SDNN err=${metricsLog.cleanMaxContSdnnErr.toFixed(4)} ms`,
  );
  console.log(
    `Ectopic PVC rejection                  : recall=${metricsLog.ectopicDetected}/${metricsLog.ectopicInjected} (${ectopicRecall.toFixed(1)}%) | normal-beat FP=${metricsLog.ectopicNormalFp}/${metricsLog.ectopicNormalBeats} (${ectopicNormalFpPct.toFixed(2)}%) | max recovered RMSSD err=${metricsLog.ectopicMaxRmssdErr.toFixed(3)} ms | max SDNN err=${metricsLog.ectopicMaxSdnnErr.toFixed(3)} ms`,
  );
  console.log(
    `Missed-beat 2x/3x rejection            : recall=${metricsLog.missedDetected}/${metricsLog.missedInjected} (${missedRecall.toFixed(1)}%) | max recovered RMSSD err=${metricsLog.missedMaxRmssdErr.toFixed(3)} ms | max SDNN err=${metricsLog.missedMaxSdnnErr.toFixed(3)} ms`,
  );
  console.log(
    `Fail-closed abstention (corrupted/noise): ${metricsLog.corruptedAbstained}/${metricsLog.corruptedTotal} (${abstentionPct.toFixed(1)}%)`,
  );
  console.log(`Node process RSS                       : ${rssMb.toFixed(2)} MB (< 80 MB gate)`);
  console.log("==================================================\n");
});
