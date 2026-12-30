/**
 * Pure-JS BLE 0x180D / 0x2A37 RR-Interval HRV Artifact-Filtered Engine.
 *
 * Derived from verified GO prototype `origin/qxlsz/sprint-ble-rr-hrv` (`061e240`).
 * Zero dependencies. Compatible with decoded packets and BleHrRecordTuple
 * records emitted by `ble_hr_parser.mjs`.
 *
 * Implements Malik (1996) + Lipponen & Tarvainen (2019) ectopic/missed-beat
 * rejection, strict contiguous-pair RMSSD (including contiguity break across
 * brief empty-RR contact-loss packets), unbiased sample SDNN, and fail-closed
 * abstention gates (>= 60 s clean duration, <= 10% artifact fraction, >= 25
 * contiguous pairs).
 */

/** Exact IEEE-754 float64 ms per Bluetooth SIG 0x180D 1/1024 s RR tick. */
export const BLE_RR_TICK_MS = 1000 / 1024; // 0.9765625 exact

export const ABSTENTION_REASONS = Object.freeze({
  NO_VALID_DATA: "NO_VALID_DATA",
  EXCESSIVE_ARTIFACT_FRACTION: "EXCESSIVE_ARTIFACT_FRACTION",
  INSUFFICIENT_CLEAN_DURATION: "INSUFFICIENT_CLEAN_DURATION",
  INSUFFICIENT_CONTIGUOUS_PAIRS: "INSUFFICIENT_CONTIGUOUS_PAIRS",
});

export const ARTIFACT_REASONS = Object.freeze({
  NO_CONTACT: "NO_CONTACT",
  INVALID_VALUE: "INVALID_VALUE",
  OUT_OF_RANGE: "OUT_OF_RANGE",
  MALIK_REL: "MALIK_REL",
  LT_MRR: "LT_MRR",
  LT_DRR: "LT_DRR",
  PAIRWISE_MALIK: "PAIRWISE_MALIK",
});

export const DEFAULT_HRV_CONFIG = Object.freeze({
  minRrMs: 300,
  maxRrMs: 2000,
  malikRelThreshold: 0.20,
  medianWindowBeats: 11,
  qdWindowBeats: 91,
  ltAlpha: 5.2,
  ltC1: 0.13,
  ltC2: 0.17,
  th1MinMs: 25,
  th2MinMs: 25,
  maxArtifactFraction: 0.10,
  minCleanDurationMs: 60000,
  minContiguousPairs: 25,
  maxGapMs: 5000,
  missedBeatRatio: 1.75,
  windowRetentionMs: 1800000,
  analysisWindowMs: 300000,
});

/**
 * Convert a single raw BLE 0x180D uint16 RR-interval tick (1/1024 s) to ms.
 * Non-finite or negative values yield NaN so Stage 0 flags them fail-closed.
 */
export function bleTickToMs(tick) {
  if (typeof tick !== "number" || !Number.isFinite(tick) || tick < 0) {
    return Number.NaN;
  }
  return tick * BLE_RR_TICK_MS;
}

/**
 * Convert an array or TypedArray of raw BLE 0x180D uint16 RR ticks to ms.
 */
export function bleTicksToMs(ticks) {
  if (!ticks || typeof ticks.length !== "number") {
    return [];
  }
  const out = new Array(ticks.length);
  for (let i = 0; i < ticks.length; i += 1) {
    out[i] = bleTickToMs(ticks[i]);
  }
  return out;
}

function percentileSorted(sorted, p) {
  const n = sorted.length;
  if (n === 0) return 0;
  if (n === 1) return sorted[0];
  const pos = p * (n - 1);
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  const frac = pos - lo;
  return sorted[lo] + frac * (sorted[hi] - sorted[lo]);
}

function numericAsc(a, b) {
  return a - b;
}

function sliceMedian(values, start, end) {
  const len = end - start;
  if (len <= 0) return 0;
  const buf = new Array(len);
  for (let i = 0; i < len; i += 1) {
    buf[i] = values[start + i];
  }
  buf.sort(numericAsc);
  return percentileSorted(buf, 0.5);
}

function sliceAbsQuartileDeviation(values, start, end) {
  const len = end - start;
  if (len <= 1) return 0;
  const buf = new Array(len);
  for (let i = 0; i < len; i += 1) {
    buf[i] = Math.abs(values[start + i]);
  }
  buf.sort(numericAsc);
  return (percentileSorted(buf, 0.75) - percentileSorted(buf, 0.25)) / 2;
}

function windowBounds(index, total, winSize) {
  if (total <= winSize) {
    return [0, total];
  }
  const half = Math.floor(winSize / 2);
  const start = Math.max(0, Math.min(index - half, total - winSize));
  return [start, start + winSize];
}

function isBleHrRecordTuple(item) {
  return (
    Array.isArray(item) &&
    item.length >= 5 &&
    typeof item[0] === "number" &&
    typeof item[1] === "number" &&
    Array.isArray(item[3])
  );
}

function normalizeInput(input, config) {
  const beats = [];
  const gapEvents = [];
  if (!input) {
    return { beats, gapEvents };
  }

  const units = config.units === "ble_ticks" ? "ble_ticks" : "ms";

  if (ArrayBuffer.isView(input)) {
    const isTickTyped = units === "ble_ticks" || input instanceof Uint16Array;
    for (let i = 0; i < input.length; i += 1) {
      const val = input[i];
      beats.push({
        rrMs: isTickTyped ? bleTickToMs(val) : Number(val),
        contactOk: null,
        gapBefore: false,
        timestampMs: null,
      });
    }
    return { beats, gapEvents };
  }

  if (!Array.isArray(input) || input.length === 0) {
    return { beats, gapEvents };
  }

  const first = input[0];
  const isPlainNumericList =
    typeof first === "number" || first === null || first === undefined;

  if (isPlainNumericList) {
    for (let i = 0; i < input.length; i += 1) {
      const raw = input[i];
      const rrMs =
        typeof raw !== "number"
          ? Number.NaN
          : units === "ble_ticks"
            ? bleTickToMs(raw)
            : raw;
      beats.push({
        rrMs,
        contactOk: null,
        gapBefore: false,
        timestampMs: null,
      });
    }
    return { beats, gapEvents };
  }

  // Packet/tuple stream mode
  let lastRrPacketEndMs = null;
  let pendingContactBreak = false;

  for (let p = 0; p < input.length; p += 1) {
    const item = input[p];
    if (!item || typeof item !== "object") {
      beats.push({
        rrMs: Number.NaN,
        contactOk: null,
        gapBefore: false,
        timestampMs: null,
      });
      continue;
    }

    let packetEndMs = null;
    let packetRrMs = [];
    let contactOk = null;

    if (isBleHrRecordTuple(item)) {
      packetEndMs = Number.isFinite(item[1]) ? item[1] : null;
      packetRrMs = item[3];
      contactOk = item[4] === undefined ? null : item[4];
    } else {
      if (Number.isFinite(item.timestampMs)) {
        packetEndMs = item.timestampMs;
      } else if (Number.isFinite(item.endMs)) {
        packetEndMs = item.endMs;
      } else if (Number.isFinite(item.end)) {
        packetEndMs = item.end;
      }

      if (Array.isArray(item.rrMs) || ArrayBuffer.isView(item.rrMs)) {
        packetRrMs = item.rrMs;
      } else if (
        Array.isArray(item.rrIntervalsRaw) ||
        ArrayBuffer.isView(item.rrIntervalsRaw)
      ) {
        packetRrMs = bleTicksToMs(item.rrIntervalsRaw);
      } else if (typeof item.rrMs === "number") {
        packetRrMs = [item.rrMs];
      }

      contactOk = item.contactOk === undefined ? null : item.contactOk;
    }

    if (!packetRrMs || packetRrMs.length === 0) {
      // Empty RR packet (e.g., contact-lost notification or HR-only packet).
      // Do NOT advance lastRrPacketEndMs so outage duration is captured when RR
      // resumes. If contact was explicitly lost after prior beats, mark a
      // contiguity break so RMSSD never pairs beats across a brief strap-off.
      if (contactOk === false && beats.length > 0) {
        pendingContactBreak = true;
      }
      continue;
    }

    let packetRrSumMs = 0;
    for (let k = 0; k < packetRrMs.length; k += 1) {
      const v = packetRrMs[k];
      if (typeof v === "number" && Number.isFinite(v) && v > 0) {
        packetRrSumMs += v;
      }
    }

    let gapBeforeFirst = pendingContactBreak;
    pendingContactBreak = false;

    if (
      packetEndMs !== null &&
      lastRrPacketEndMs !== null &&
      packetEndMs > lastRrPacketEndMs
    ) {
      const elapsedMs = packetEndMs - lastRrPacketEndMs;
      const gapMs = elapsedMs - packetRrSumMs;
      if (gapMs > config.maxGapMs) {
        gapBeforeFirst = true;
        gapEvents.push({
          gapMs,
          afterBeatIndex: beats.length - 1,
        });
      }
    }

    for (let k = 0; k < packetRrMs.length; k += 1) {
      const raw = packetRrMs[k];
      const rrMs =
        typeof raw !== "number"
          ? Number.NaN
          : units === "ble_ticks"
            ? bleTickToMs(raw)
            : raw;
      beats.push({
        rrMs,
        contactOk,
        gapBefore: k === 0 ? gapBeforeFirst : false,
        timestampMs: packetEndMs,
      });
    }

    if (packetEndMs !== null) {
      lastRrPacketEndMs = packetEndMs;
    }
  }

  return { beats, gapEvents };
}

function classifyWindowTier(cleanDurationMs, minCleanDurationMs) {
  if (cleanDurationMs < minCleanDurationMs) return "insufficient";
  if (cleanDurationMs < 120000) return "ultra_short_60s";
  if (cleanDurationMs < 300000) return "short_120s";
  return "standard_300s";
}

/**
 * Compute artifact-filtered HRV (RMSSD, lnRMSSD, SDNN) from BLE 0x180D
 * RR-intervals, BleHrRecordTuples, or decoded notification objects.
 *
 * Fail-closed: if any quality or duration gate fails, primary metrics are
 * strictly `null` and `status === "abstain"`.
 */
export function computeHrvFromRr(input, options = {}) {
  const config = { ...DEFAULT_HRV_CONFIG, ...options };
  const { beats, gapEvents } = normalizeInput(input, config);
  const totalBeatCount = beats.length;

  const breakdown = {
    noContact: 0,
    invalidValue: 0,
    outOfRange: 0,
    malikRelative: 0,
    ltMrr: 0,
    ltDrr: 0,
    pairwiseMalik: 0,
    ectopic: 0,
    missedBeat: 0,
    estimatedGapBeats: 0,
    gapCount: gapEvents.length,
    gapDurationMs: 0,
  };

  if (totalBeatCount === 0) {
    return {
      status: "abstain",
      valid: false,
      abstentionReasons: [ABSTENTION_REASONS.NO_VALID_DATA],
      windowTier: "insufficient",
      rmssdMs: null,
      lnRmssd: null,
      sdnnMs: null,
      meanNnMs: null,
      meanHrBpm: null,
      cleanDurationMs: 0,
      totalDurationMs: 0,
      cleanBeatCount: 0,
      totalBeatCount: 0,
      contiguousPairCount: 0,
      artifactCount: 0,
      effectiveTotalBeatCount: 0,
      artifactFraction: 1,
      artifactBreakdown: breakdown,
      ...(config.includeBeatAudit ? { beatAudit: [] } : {}),
    };
  }

  const rejected = new Uint8Array(totalBeatCount);
  const rejectReason = new Array(totalBeatCount).fill(null);
  const clinicalClass = new Array(totalBeatCount).fill(null);

  const stage1Indices = [];
  const stage1Rr = [];
  let totalDurationMs = 0;

  for (let i = 0; i < totalBeatCount; i += 1) {
    const b = beats[i];
    if (Number.isFinite(b.rrMs) && b.rrMs > 0) {
      totalDurationMs += b.rrMs;
    }

    if (b.contactOk === false) {
      rejected[i] = 1;
      rejectReason[i] = ARTIFACT_REASONS.NO_CONTACT;
      breakdown.noContact += 1;
      continue;
    }

    if (typeof b.rrMs !== "number" || !Number.isFinite(b.rrMs) || b.rrMs <= 0) {
      rejected[i] = 1;
      rejectReason[i] = ARTIFACT_REASONS.INVALID_VALUE;
      breakdown.invalidValue += 1;
      continue;
    }

    if (b.rrMs < config.minRrMs || b.rrMs > config.maxRrMs) {
      rejected[i] = 1;
      rejectReason[i] = ARTIFACT_REASONS.OUT_OF_RANGE;
      breakdown.outOfRange += 1;
      continue;
    }

    stage1Indices.push(i);
    stage1Rr.push(b.rrMs);
  }

  const kLen = stage1Indices.length;
  const streamMedRrMs = kLen > 0 ? sliceMedian(stage1Rr, 0, kLen) : 800;

  for (let i = 0; i < totalBeatCount; i += 1) {
    if (
      rejectReason[i] === ARTIFACT_REASONS.OUT_OF_RANGE &&
      beats[i].rrMs > config.maxRrMs &&
      beats[i].rrMs >= config.missedBeatRatio * streamMedRrMs
    ) {
      clinicalClass[i] = "missed_beat";
      breakdown.missedBeat += 1;
    }
  }

  for (let g = 0; g < gapEvents.length; g += 1) {
    const gapMs = gapEvents[g].gapMs;
    breakdown.gapDurationMs += gapMs;
    const estBeats = Math.max(
      1,
      Math.round(gapMs / Math.max(300, streamMedRrMs)),
    );
    breakdown.estimatedGapBeats += estBeats;
  }

  if (kLen > 0) {
    const medRr = new Array(kLen);
    const mRr = new Array(kLen);
    const dRr = new Array(kLen);
    const contiguousWithPrev = new Uint8Array(kLen);

    for (let j = 0; j < kLen; j += 1) {
      const [mStart, mEnd] = windowBounds(j, kLen, config.medianWindowBeats);
      const med = sliceMedian(stage1Rr, mStart, mEnd);
      medRr[j] = med;
      mRr[j] = stage1Rr[j] - med;

      const origIdx = stage1Indices[j];
      const prevOrigIdx = j > 0 ? stage1Indices[j - 1] : -2;
      const isContig =
        j > 0 && origIdx === prevOrigIdx + 1 && !beats[origIdx].gapBefore;
      contiguousWithPrev[j] = isContig ? 1 : 0;
      dRr[j] = isContig ? stage1Rr[j] - stage1Rr[j - 1] : 0;
    }

    const th1 = new Array(kLen);
    const th2 = new Array(kLen);
    const dRrs = new Array(kLen);
    const mRrs = new Array(kLen);

    for (let j = 0; j < kLen; j += 1) {
      const [qStart, qEnd] = windowBounds(j, kLen, config.qdWindowBeats);
      const qdDrr = sliceAbsQuartileDeviation(dRr, qStart, qEnd);
      const qdMrr = sliceAbsQuartileDeviation(mRr, qStart, qEnd);
      const t1 = Math.max(config.th1MinMs, config.ltAlpha * qdDrr);
      const t2 = Math.max(config.th2MinMs, config.ltAlpha * qdMrr);
      th1[j] = t1;
      th2[j] = t2;
      dRrs[j] = dRr[j] / t1;
      mRrs[j] = mRr[j] / t2;
    }

    const stage1Map = new Int32Array(totalBeatCount).fill(-1);
    for (let j = 0; j < kLen; j += 1) {
      stage1Map[stage1Indices[j]] = j;
    }

    const markStage2Reject = (origIdx, j, reason) => {
      rejected[origIdx] = 1;
      rejectReason[origIdx] = reason;
      if (stage1Rr[j] >= config.missedBeatRatio * medRr[j]) {
        clinicalClass[origIdx] = "missed_beat";
        breakdown.missedBeat += 1;
      } else {
        clinicalClass[origIdx] = "ectopic";
        breakdown.ectopic += 1;
      }
    };

    // Pass 2A: Malik relative deviation
    for (let j = 0; j < kLen; j += 1) {
      const origIdx = stage1Indices[j];
      const med = medRr[j];
      if (
        med > 0 &&
        Math.abs(stage1Rr[j] - med) / med > config.malikRelThreshold
      ) {
        breakdown.malikRelative += 1;
        markStage2Reject(origIdx, j, ARTIFACT_REASONS.MALIK_REL);
      }
    }

    const cleanIncomingDrrs = (j) => {
      if (j <= 0 || contiguousWithPrev[j] !== 1) return 0;
      const prevOrig = stage1Indices[j - 1];
      if (rejected[prevOrig] === 1) return 0;
      return dRrs[j];
    };
    const cleanOutgoingDrrs = (j) => {
      if (j + 1 >= kLen || contiguousWithPrev[j + 1] !== 1) return 0;
      const nextOrig = stage1Indices[j + 1];
      if (rejected[nextOrig] === 1) return 0;
      return dRrs[j + 1];
    };

    // Pass 2B: Lipponen & Tarvainen (2019) mRR + step check
    const ltMrrFlags = [];
    for (let j = 0; j < kLen; j += 1) {
      const origIdx = stage1Indices[j];
      if (rejected[origIdx] === 1) continue;
      if (Math.abs(mRrs[j]) > 1.0) {
        const sIn = cleanIncomingDrrs(j);
        const sOut = cleanOutgoingDrrs(j);
        if (Math.abs(sIn) > 1.0 || Math.abs(sOut) > 1.0) {
          ltMrrFlags.push([origIdx, j]);
        }
      }
    }
    for (let idx = 0; idx < ltMrrFlags.length; idx += 1) {
      const [origIdx, j] = ltMrrFlags[idx];
      breakdown.ltMrr += 1;
      markStage2Reject(origIdx, j, ARTIFACT_REASONS.LT_MRR);
    }

    // Pass 2C: Lipponen & Tarvainen (2019) opposing dRR subspace check
    const ltDrrFlags = [];
    for (let j = 0; j < kLen; j += 1) {
      const origIdx = stage1Indices[j];
      if (rejected[origIdx] === 1) continue;
      if (
        contiguousWithPrev[j] === 1 &&
        j + 1 < kLen &&
        contiguousWithPrev[j + 1] === 1 &&
        rejected[stage1Indices[j - 1]] === 0 &&
        rejected[stage1Indices[j + 1]] === 0
      ) {
        const sIn = dRrs[j];
        const sOut = dRrs[j + 1];
        const isPosSpike = sIn > 1.0 && sOut < -config.ltC1 * sIn - config.ltC2;
        const isNegDip = sIn < -1.0 && sOut > -config.ltC1 * sIn + config.ltC2;
        if (isPosSpike || isNegDip) {
          ltDrrFlags.push([origIdx, j]);
        }
      }
    }
    for (let idx = 0; idx < ltDrrFlags.length; idx += 1) {
      const [origIdx, j] = ltDrrFlags[idx];
      breakdown.ltDrr += 1;
      markStage2Reject(origIdx, j, ARTIFACT_REASONS.LT_DRR);
    }

    // Rule 2D: Pairwise Malik check among surviving strictly contiguous pairs
    for (let i = 1; i < totalBeatCount; i += 1) {
      if (rejected[i - 1] === 1 || rejected[i] === 1 || beats[i].gapBefore) {
        continue;
      }
      const jPrev = stage1Map[i - 1];
      const jCurr = stage1Map[i];
      if (jPrev < 0 || jCurr < 0) continue;

      const refMed = Math.min(medRr[jPrev], medRr[jCurr]);
      if (refMed <= 0) continue;

      const stepRel = Math.abs(beats[i].rrMs - beats[i - 1].rrMs) / refMed;
      if (stepRel > config.malikRelThreshold) {
        const devPrev = Math.abs(mRr[jPrev]);
        const devCurr = Math.abs(mRr[jCurr]);
        const dropOrig = devPrev > devCurr ? i - 1 : i;
        const dropJ = dropOrig === i - 1 ? jPrev : jCurr;

        rejected[dropOrig] = 1;
        rejectReason[dropOrig] = ARTIFACT_REASONS.PAIRWISE_MALIK;
        breakdown.pairwiseMalik += 1;
        if (beats[dropOrig].rrMs >= config.missedBeatRatio * medRr[dropJ]) {
          clinicalClass[dropOrig] = "missed_beat";
          breakdown.missedBeat += 1;
        } else {
          clinicalClass[dropOrig] = "ectopic";
          breakdown.ectopic += 1;
        }
      }
    }
  }

  let cleanBeatCount = 0;
  let cleanDurationMs = 0;
  let artifactCount = 0;

  for (let i = 0; i < totalBeatCount; i += 1) {
    if (rejected[i] === 0) {
      cleanBeatCount += 1;
      cleanDurationMs += beats[i].rrMs;
    } else {
      artifactCount += 1;
    }
  }

  let contiguousPairCount = 0;
  let sumSqDiff = 0;
  for (let i = 1; i < totalBeatCount; i += 1) {
    if (rejected[i - 1] === 0 && rejected[i] === 0 && !beats[i].gapBefore) {
      const diff = beats[i].rrMs - beats[i - 1].rrMs;
      sumSqDiff += diff * diff;
      contiguousPairCount += 1;
    }
  }

  const effectiveArtifactCount = artifactCount + breakdown.estimatedGapBeats;
  const effectiveTotalBeatCount = totalBeatCount + breakdown.estimatedGapBeats;
  const artifactFraction =
    effectiveTotalBeatCount > 0
      ? effectiveArtifactCount / effectiveTotalBeatCount
      : 1;

  const abstentionReasons = [];
  if (cleanBeatCount < 2) {
    abstentionReasons.push(ABSTENTION_REASONS.NO_VALID_DATA);
  }
  if (artifactFraction > config.maxArtifactFraction + 1e-12) {
    abstentionReasons.push(ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION);
  }
  if (cleanDurationMs < config.minCleanDurationMs - 1e-9) {
    abstentionReasons.push(ABSTENTION_REASONS.INSUFFICIENT_CLEAN_DURATION);
  }
  if (contiguousPairCount < config.minContiguousPairs) {
    abstentionReasons.push(ABSTENTION_REASONS.INSUFFICIENT_CONTIGUOUS_PAIRS);
  }

  const beatAudit = config.includeBeatAudit
    ? beats.map((b, idx) => ({
        index: idx,
        rrMs: b.rrMs,
        clean: rejected[idx] === 0,
        reason: rejectReason[idx],
        clinicalClass: clinicalClass[idx],
        gapBefore: b.gapBefore,
      }))
    : undefined;

  if (abstentionReasons.length > 0) {
    return {
      status: "abstain",
      valid: false,
      abstentionReasons,
      windowTier: "insufficient",
      rmssdMs: null,
      lnRmssd: null,
      sdnnMs: null,
      meanNnMs: null,
      meanHrBpm: null,
      cleanDurationMs,
      totalDurationMs,
      cleanBeatCount,
      totalBeatCount,
      contiguousPairCount,
      artifactCount,
      effectiveTotalBeatCount,
      artifactFraction,
      artifactBreakdown: breakdown,
      ...(config.includeBeatAudit ? { beatAudit } : {}),
    };
  }

  const meanNnMs = cleanDurationMs / cleanBeatCount;
  const meanHrBpm = 60000 / meanNnMs;

  let sumSqDev = 0;
  for (let i = 0; i < totalBeatCount; i += 1) {
    if (rejected[i] === 0) {
      const dev = beats[i].rrMs - meanNnMs;
      sumSqDev += dev * dev;
    }
  }

  const sdnnMs = Math.sqrt(sumSqDev / (cleanBeatCount - 1));
  const rmssdMs = Math.sqrt(sumSqDiff / contiguousPairCount);
  const lnRmssd = rmssdMs > 0 ? Math.log(rmssdMs) : null;

  return {
    status: "ok",
    valid: true,
    abstentionReasons: [],
    windowTier: classifyWindowTier(cleanDurationMs, config.minCleanDurationMs),
    rmssdMs,
    lnRmssd,
    sdnnMs,
    meanNnMs,
    meanHrBpm,
    cleanDurationMs,
    totalDurationMs,
    cleanBeatCount,
    totalBeatCount,
    contiguousPairCount,
    artifactCount,
    effectiveTotalBeatCount,
    artifactFraction,
    artifactBreakdown: breakdown,
    ...(config.includeBeatAudit ? { beatAudit } : {}),
  };
}

/**
 * Convenience entry point for raw BLE 0x180D uint16 1/1024 s RR tick arrays.
 */
export function computeHrvFromBleTicks(ticks, options = {}) {
  return computeHrvFromRr(bleTicksToMs(ticks), { ...options, units: "ms" });
}

/**
 * Stateful bounded-memory streaming HRV session for live 1 Hz Web Bluetooth
 * 0x180D notifications (`BleHrRecordTuple` or decoded packet objects).
 */
export class BleRrHrvSession {
  constructor(options = {}) {
    this.config = { ...DEFAULT_HRV_CONFIG, ...options };
    this._records = [];
    this._maxUntimedRecords = Math.max(
      100,
      Math.ceil(this.config.windowRetentionMs / this.config.minRrMs),
    );
  }

  get size() {
    return this._records.length;
  }

  pushReading(reading) {
    if (reading === null || reading === undefined) return;

    if (typeof reading === "number") {
      this._records.push({
        timestampMs: null,
        rrMs: [reading],
        contactOk: null,
      });
    } else if (isBleHrRecordTuple(reading)) {
      this._records.push(reading);
    } else if (typeof reading === "object") {
      this._records.push(reading);
    } else {
      return;
    }

    this._prune();
  }

  pushReadings(readings) {
    if (!readings) return;
    for (const r of readings) {
      this.pushReading(r);
    }
  }

  _recordTimestampMs(rec) {
    if (isBleHrRecordTuple(rec)) {
      return Number.isFinite(rec[1]) ? rec[1] : null;
    }
    if (rec && typeof rec === "object") {
      if (Number.isFinite(rec.timestampMs)) return rec.timestampMs;
      if (Number.isFinite(rec.endMs)) return rec.endMs;
      if (Number.isFinite(rec.end)) return rec.end;
    }
    return null;
  }

  _prune() {
    const len = this._records.length;
    if (len === 0) return;

    const latestTs = this._recordTimestampMs(this._records[len - 1]);
    if (latestTs !== null) {
      const cutoff = latestTs - this.config.windowRetentionMs;
      let dropCount = 0;
      while (dropCount < len) {
        const ts = this._recordTimestampMs(this._records[dropCount]);
        if (ts !== null && ts < cutoff) {
          dropCount += 1;
        } else {
          break;
        }
      }
      if (dropCount > 0) {
        this._records.splice(0, dropCount);
      }
    } else if (len > this._maxUntimedRecords) {
      this._records.splice(0, len - this._maxUntimedRecords);
    }
  }

  evaluate(evalOptions = {}) {
    const merged = { ...this.config, ...evalOptions };
    const len = this._records.length;
    if (len === 0) {
      return computeHrvFromRr([], merged);
    }

    const winMs = merged.analysisWindowMs;
    if (winMs === null || winMs === Infinity || !Number.isFinite(winMs)) {
      return computeHrvFromRr(this._records, merged);
    }

    const latestTs = this._recordTimestampMs(this._records[len - 1]);
    if (latestTs !== null) {
      const cutoff = latestTs - winMs;
      let startIdx = 0;
      while (startIdx < len) {
        const ts = this._recordTimestampMs(this._records[startIdx]);
        if (ts !== null && ts < cutoff) {
          startIdx += 1;
        } else {
          break;
        }
      }
      return computeHrvFromRr(this._records.slice(startIdx), merged);
    }

    let accMs = 0;
    let startIdx = len;
    while (startIdx > 0 && accMs < winMs) {
      startIdx -= 1;
      const rec = this._records[startIdx];
      const rrList = isBleHrRecordTuple(rec) ? rec[3] : rec.rrMs;
      if (Array.isArray(rrList)) {
        for (let k = 0; k < rrList.length; k += 1) {
          const v = rrList[k];
          if (typeof v === "number" && Number.isFinite(v) && v > 0) {
            accMs += v;
          }
        }
      }
    }
    return computeHrvFromRr(this._records.slice(startIdx), merged);
  }

  clear() {
    this._records.length = 0;
  }
}
