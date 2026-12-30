// Isolated prototype — Google Health API v4 HR & SpO2 response parser.
// Preserves exact `[start, end, bpm, source]` provenance fidelity against the
// live Discovery schema (`health.googleapis.com/$discovery/rest?version=v4`, rev 20261217).
//
// Key schema facts enforced here:
//   1. `heartRate.beatsPerMinute` is protobuf `int64`, serialized in JSON as a STRING
//      (e.g. "72"). We strictly parse integer strings or safe integers in [1, 300].
//   2. `sampleTime.physicalTime` is RFC 3339 with explicit UTC/offset; timezone-less
//      timestamps are rejected fail-closed.
//   3. `sampleTime.utcOffset` is protobuf `google-duration` (e.g. "-28800s", "0s").
//   4. `dataSource` is present on `list` (`DataPoint`) and ABSENT on `:reconcile`
//      (`ReconciledDataPoint`); missing provenance is surfaced honestly as UNKNOWN.
//   5. `recordingMethod === "MANUAL"` is excluded by default so typed values never
//      silently contaminate optical/ECG wearable reference comparisons.

const RFC3339_RE =
  /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})$/;
const DURATION_SECONDS_RE = /^([+-]?\d+)(?:\.(\d+))?s$/;
const INT64_STRING_RE = /^\d+$/;

const KNOWN_PLATFORMS = new Set([
  "PLATFORM_UNSPECIFIED",
  "FITBIT",
  "HEALTH_CONNECT",
  "HEALTH_KIT",
  "FIT",
  "FITBIT_WEB_API",
  "NEST",
  "GOOGLE_WEB_API",
  "GOOGLE_PARTNER_INTEGRATION",
]);

const KNOWN_RECORDING_METHODS = new Set([
  "RECORDING_METHOD_UNSPECIFIED",
  "MANUAL",
  "PASSIVELY_MEASURED",
  "DERIVED",
  "ACTIVELY_MEASURED",
  "UNKNOWN",
]);

const KNOWN_FORM_FACTORS = new Set([
  "FORM_FACTOR_UNSPECIFIED",
  "FITNESS_BAND",
  "WATCH",
  "PHONE",
  "RING",
  "CHEST_STRAP",
  "SCALE",
  "TABLET",
  "HEAD_MOUNTED",
  "SMART_DISPLAY",
]);

export function parseRfc3339Ms(value) {
  if (typeof value !== "string") return NaN;
  const trimmed = value.trim();
  if (!RFC3339_RE.test(trimmed)) return NaN;
  const ms = Date.parse(trimmed);
  return Number.isFinite(ms) ? ms : NaN;
}

export function parseUtcOffsetSeconds(value) {
  if (value === undefined || value === null || value === "") return null;
  if (typeof value !== "string") return NaN;
  const m = DURATION_SECONDS_RE.exec(value.trim());
  if (!m) return NaN;
  const sec = Number(m[1]);
  // Valid UTC offsets span UTC-12:00 (-43200s) to UTC+14:00 (+50400s).
  if (!Number.isSafeInteger(sec) || sec < -43200 || sec > 50400) return NaN;
  return sec;
}

export function parseBeatsPerMinute(value) {
  let num;
  if (typeof value === "string") {
    const trimmed = value.trim();
    if (!INT64_STRING_RE.test(trimmed)) return NaN;
    num = Number(trimmed);
  } else if (typeof value === "number") {
    if (!Number.isInteger(value)) return NaN;
    num = value;
  } else {
    return NaN;
  }
  if (!Number.isSafeInteger(num) || num < 1 || num > 300) return NaN;
  return num;
}

function cleanString(value, maxLen = 160) {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  return trimmed ? trimmed.slice(0, maxLen) : null;
}

/**
 * Normalize Google Health v4 `DataPoint.dataSource` into a deterministic,
 * audit-friendly provenance record.
 */
export function normalizeDataSource(dataSource) {
  if (!dataSource || typeof dataSource !== "object") {
    return {
      provenancePresent: false,
      platform: "PLATFORM_UNSPECIFIED",
      recordingMethod: "RECORDING_METHOD_UNSPECIFIED",
      isManual: false,
      isThirdPartyLocalSync: false,
      appId: null,
      appIdKind: null,
      deviceFormFactor: null,
      deviceManufacturer: null,
      deviceDisplayName: null,
      label: "UNSPECIFIED (missing dataSource)",
    };
  }

  const rawPlatform = cleanString(dataSource.platform, 64);
  const platform =
    rawPlatform && KNOWN_PLATFORMS.has(rawPlatform)
      ? rawPlatform
      : rawPlatform || "PLATFORM_UNSPECIFIED";

  const rawMethod = cleanString(dataSource.recordingMethod, 64);
  const recordingMethod =
    rawMethod && KNOWN_RECORDING_METHODS.has(rawMethod)
      ? rawMethod
      : rawMethod || "RECORDING_METHOD_UNSPECIFIED";

  const app =
    dataSource.application && typeof dataSource.application === "object"
      ? dataSource.application
      : null;
  const packageName = cleanString(app?.packageName, 160);
  const googleWebClientId = cleanString(app?.googleWebClientId, 160);
  const webClientId = cleanString(app?.webClientId, 160);

  let appId = null;
  let appIdKind = null;
  if (packageName) {
    appId = packageName;
    appIdKind = "packageName";
  } else if (googleWebClientId) {
    appId = googleWebClientId;
    appIdKind = "googleWebClientId";
  } else if (webClientId) {
    appId = webClientId;
    appIdKind = "webClientId";
  }

  const dev =
    dataSource.device && typeof dataSource.device === "object"
      ? dataSource.device
      : null;
  const rawFormFactor = cleanString(dev?.formFactor, 64);
  const deviceFormFactor =
    rawFormFactor &&
    rawFormFactor !== "FORM_FACTOR_UNSPECIFIED" &&
    KNOWN_FORM_FACTORS.has(rawFormFactor)
      ? rawFormFactor
      : null;
  const deviceManufacturer = cleanString(dev?.manufacturer, 80);
  const deviceDisplayName = cleanString(dev?.displayName, 120);

  const isManual = recordingMethod === "MANUAL";
  const isThirdPartyLocalSync =
    platform === "HEALTH_CONNECT" || platform === "HEALTH_KIT";

  const head = appId ? `${platform}:${appId}` : platform;
  const deviceBits = [deviceFormFactor, deviceManufacturer, deviceDisplayName].filter(
    Boolean,
  );
  const label = deviceBits.length
    ? `${head} (${deviceBits.join(" · ")})`
    : head;

  return {
    provenancePresent: true,
    platform,
    recordingMethod,
    isManual,
    isThirdPartyLocalSync,
    appId,
    appIdKind,
    deviceFormFactor,
    deviceManufacturer,
    deviceDisplayName,
    label,
  };
}

function validateResponseEnvelope(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new TypeError("Google Health API response must be a JSON object");
  }
  if (payload.dataPoints !== undefined && !Array.isArray(payload.dataPoints)) {
    throw new TypeError("dataPoints must be an array when present");
  }
  const rawPoints = payload.dataPoints ?? [];
  const nextPageToken =
    typeof payload.nextPageToken === "string" && payload.nextPageToken.length > 0
      ? payload.nextPageToken
      : null;
  return { rawPoints, nextPageToken };
}

/**
 * Parse a `users.dataTypes.dataPoints.list` response for `heart-rate`.
 * Outputs canonical records preserving `[start, end, bpm, source]` provenance.
 */
export function parseHeartRateResponse(
  payload,
  {
    includeManual = false,
    requireProvenance = false,
    windowStartMs = null,
    windowEndMs = null,
    maxSamples = 50000,
  } = {},
) {
  const { rawPoints, nextPageToken } = validateResponseEnvelope(payload);
  const stats = {
    totalRaw: rawPoints.length,
    accepted: 0,
    excludedManual: 0,
    excludedMissingProvenance: 0,
    excludedOutOfWindow: 0,
    rejectedInvalid: 0,
    deduplicated: 0,
  };

  const seen = new Set();
  const samples = [];

  for (const dp of rawPoints) {
    if (!dp || typeof dp !== "object" || !dp.heartRate || typeof dp.heartRate !== "object") {
      stats.rejectedInvalid++;
      continue;
    }
    const hr = dp.heartRate;
    const sampleTime = hr.sampleTime;
    const start = parseRfc3339Ms(sampleTime?.physicalTime);
    const utcOffsetSeconds = parseUtcOffsetSeconds(sampleTime?.utcOffset);
    const bpm = parseBeatsPerMinute(hr.beatsPerMinute);

    if (
      !Number.isFinite(start) ||
      Number.isNaN(utcOffsetSeconds) ||
      !Number.isFinite(bpm)
    ) {
      stats.rejectedInvalid++;
      continue;
    }

    const source = normalizeDataSource(dp.dataSource);
    if (requireProvenance && !source.provenancePresent) {
      stats.excludedMissingProvenance++;
      continue;
    }
    if (!includeManual && source.isManual) {
      stats.excludedManual++;
      continue;
    }
    if (
      (windowStartMs !== null && start < windowStartMs) ||
      (windowEndMs !== null && start > windowEndMs)
    ) {
      stats.excludedOutOfWindow++;
      continue;
    }

    const dedupeKey = `${start}|${bpm}|${source.platform}|${source.appId ?? ""}|${source.deviceFormFactor ?? ""}`;
    if (seen.has(dedupeKey)) {
      stats.deduplicated++;
      continue;
    }
    seen.add(dedupeKey);

    if (samples.length >= maxSamples) {
      throw new RangeError(`Exceeded maxSamples cap (${maxSamples})`);
    }

    const startIso = new Date(start).toISOString();
    const meta = hr.metadata && typeof hr.metadata === "object" ? hr.metadata : null;
    samples.push({
      start,
      // `heart-rate` is an instantaneous Sample record (up to 1 s storage resolution).
      end: start,
      startIso,
      endIso: startIso,
      utcOffsetSeconds,
      bpm,
      source,
      motionContext: cleanString(meta?.motionContext, 64),
      sensorLocation: cleanString(meta?.sensorLocation, 64),
      name: cleanString(dp.name ?? dp.dataPointName, 200),
    });
    stats.accepted++;
  }

  samples.sort((a, b) => a.start - b.start || a.bpm - b.bpm);
  return { samples, nextPageToken, stats };
}

/**
 * Project a parsed HR record into the exact `[start, end, bpm, source]` tuple.
 */
export function toHrTuple(sample) {
  return [sample.start, sample.end, sample.bpm, sample.source];
}

/**
 * Adapt parsed HR records into MirrXor's correlation shape `{ timestampMs, bpm, source }`
 * without dropping provenance (unlike `webapp/public/correlation.js`).
 */
export function toCorrelationSamples(samples) {
  return samples.map((s) => ({
    timestampMs: s.start,
    endTimestampMs: s.end,
    bpm: s.bpm,
    source: s.source,
  }));
}

/**
 * Parse a `users.dataTypes.dataPoints.list` response for `oxygen-saturation`.
 * Note: On Fitbit and Pixel Watch, official docs confirm SpO2 is only recorded
 * every minute during sleep (with low-confidence/motion samples filtered out).
 */
export function parseOxygenSaturationResponse(
  payload,
  {
    includeManual = false,
    minPercentage = 50,
    maxPercentage = 100,
    windowStartMs = null,
    windowEndMs = null,
    maxSamples = 50000,
  } = {},
) {
  const { rawPoints, nextPageToken } = validateResponseEnvelope(payload);
  const stats = {
    totalRaw: rawPoints.length,
    accepted: 0,
    excludedManual: 0,
    excludedOutOfWindow: 0,
    rejectedInvalid: 0,
    deduplicated: 0,
  };

  const seen = new Set();
  const samples = [];

  for (const dp of rawPoints) {
    if (
      !dp ||
      typeof dp !== "object" ||
      !dp.oxygenSaturation ||
      typeof dp.oxygenSaturation !== "object"
    ) {
      stats.rejectedInvalid++;
      continue;
    }
    const spo2 = dp.oxygenSaturation;
    const start = parseRfc3339Ms(spo2.sampleTime?.physicalTime);
    const utcOffsetSeconds = parseUtcOffsetSeconds(spo2.sampleTime?.utcOffset);
    const pct =
      typeof spo2.percentage === "number" && Number.isFinite(spo2.percentage)
        ? spo2.percentage
        : NaN;

    if (
      !Number.isFinite(start) ||
      Number.isNaN(utcOffsetSeconds) ||
      !Number.isFinite(pct) ||
      pct < minPercentage ||
      pct > maxPercentage
    ) {
      stats.rejectedInvalid++;
      continue;
    }

    const source = normalizeDataSource(dp.dataSource);
    if (!includeManual && source.isManual) {
      stats.excludedManual++;
      continue;
    }
    if (
      (windowStartMs !== null && start < windowStartMs) ||
      (windowEndMs !== null && start > windowEndMs)
    ) {
      stats.excludedOutOfWindow++;
      continue;
    }

    const dedupeKey = `${start}|${pct}|${source.platform}|${source.appId ?? ""}`;
    if (seen.has(dedupeKey)) {
      stats.deduplicated++;
      continue;
    }
    seen.add(dedupeKey);

    if (samples.length >= maxSamples) {
      throw new RangeError(`Exceeded maxSamples cap (${maxSamples})`);
    }

    const startIso = new Date(start).toISOString();
    samples.push({
      start,
      end: start,
      startIso,
      endIso: startIso,
      utcOffsetSeconds,
      spo2Pct: pct,
      source,
      // Fitbit/Pixel Watch optical SpO2 is sleep-only per Google Health vitals docs.
      nocturnalOnlyLikely:
        source.platform === "FITBIT" || source.platform === "FITBIT_WEB_API",
      name: cleanString(dp.name ?? dp.dataPointName, 200),
    });
    stats.accepted++;
  }

  samples.sort((a, b) => a.start - b.start);
  return { samples, nextPageToken, stats };
}

/**
 * Parse a `users.dataTypes.dataPoints.list` response for `daily-oxygen-saturation`.
 * Explicitly marks output as `daily_sleep_summary` (never intraday awake SpO2).
 */
export function parseDailyOxygenSaturationResponse(payload) {
  const { rawPoints, nextPageToken } = validateResponseEnvelope(payload);
  const summaries = [];
  let rejectedInvalid = 0;

  for (const dp of rawPoints) {
    const d = dp?.dailyOxygenSaturation;
    const dateObj = d?.date;
    if (
      !d ||
      !dateObj ||
      !Number.isInteger(dateObj.year) ||
      !Number.isInteger(dateObj.month) ||
      !Number.isInteger(dateObj.day) ||
      dateObj.month < 1 ||
      dateObj.month > 12 ||
      dateObj.day < 1 ||
      dateObj.day > 31
    ) {
      rejectedInvalid++;
      continue;
    }
    const avg = d.averagePercentage;
    const low = d.lowerBoundPercentage;
    const high = d.upperBoundPercentage;
    if (
      ![avg, low, high].every(
        (v) => typeof v === "number" && Number.isFinite(v) && v >= 0 && v <= 100,
      )
    ) {
      rejectedInvalid++;
      continue;
    }
    const isoDate = `${String(dateObj.year).padStart(4, "0")}-${String(dateObj.month).padStart(2, "0")}-${String(dateObj.day).padStart(2, "0")}`;
    summaries.push({
      date: isoDate,
      cadence: "daily_sleep_summary",
      averagePercentage: avg,
      lowerBoundPercentage: low,
      upperBoundPercentage: high,
      standardDeviationPercentage:
        typeof d.standardDeviationPercentage === "number" &&
        Number.isFinite(d.standardDeviationPercentage)
          ? d.standardDeviationPercentage
          : null,
      source: normalizeDataSource(dp.dataSource),
      name: cleanString(dp.name ?? dp.dataPointName, 200),
    });
  }

  summaries.sort((a, b) => a.date.localeCompare(b.date));
  return {
    summaries,
    nextPageToken,
    stats: {
      totalRaw: rawPoints.length,
      accepted: summaries.length,
      rejectedInvalid,
    },
  };
}
