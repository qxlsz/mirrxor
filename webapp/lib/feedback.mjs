import { randomUUID } from "node:crypto";

const flags = ["numericTraceOptIn", "replayVideoOptIn"];
const only = (value, keys) =>
  value &&
  typeof value === "object" &&
  !Array.isArray(value) &&
  Object.keys(value).every((k) => keys.includes(k));
export const validConsent = (value) =>
  only(value, flags) && flags.every((k) => typeof value[k] === "boolean");
const bpm = (n) => Number.isFinite(n) && n >= 20 && n <= 300;

const withholdCauses = new Set([
  "none",
  "awb step",
  "motion",
  "outside band",
  "weak signal",
  "no face",
  "lighting",
  "repeated frames",
  "clock drift",
  "other",
]);
const captureModes = new Set(["standby", "raw_canvas", "mediarecorder"]);
const captureVerdicts = new Set(["standby", "pass", "warn", "reject"]);
const flickerStatuses = new Set([
  "standby",
  "checking",
  "clear",
  "bg_unavailable",
  "vetoed",
]);
const cgStatuses = new Set(["standby", "ok", "info", "warn", "block"]);
const cgReasons = new Set([
  "none",
  "awb_step",
  "low_light",
  "specular_clip",
  "spectral_tilt",
  "monitor_glow",
  "spatial_lighting_gradient",
  "invalid_input",
]);
const trackerModes = new Set(["guide", "skin", "native", "klt"]);
const numIn = (n, lo, hi) => Number.isFinite(n) && n >= lo && n <= hi;
const optCount = (n) =>
  n === undefined || (Number.isInteger(n) && n >= 0 && n <= 100000);
const validStats = (stats) =>
  only(stats, [
    "freshSec",
    "warmupSec",
    "withheldSec",
    "lostSec",
    "topWithholdCause",
    "snrDb",
    "watchPairs",
    "maeBpm",
    "biasBpm",
    "modelName",
    "fps",
    "captureMode",
    "captureVerdict",
    "captureWidth",
    "captureHeight",
    "captureBppf",
    "flickerStatus",
    "flickerVetoCount",
    "flickerVfrDanger",
    "flickerBgPatches",
    "cgPolicy",
    "cgStatus",
    "cgReason",
    "cgBgVisible",
    "cgWindows",
    "cgFlaggedWindows",
    "cgGlowWindows",
    "trackerMode",
    "trackerResets",
  ]) &&
  numIn(stats.freshSec, 0, 86400) &&
  numIn(stats.warmupSec, 0, 86400) &&
  numIn(stats.withheldSec, 0, 86400) &&
  numIn(stats.lostSec, 0, 86400) &&
  typeof stats.topWithholdCause === "string" &&
  withholdCauses.has(stats.topWithholdCause) &&
  (stats.snrDb == null || numIn(stats.snrDb, -60, 100)) &&
  Number.isInteger(stats.watchPairs) &&
  stats.watchPairs >= 0 &&
  stats.watchPairs <= 100000 &&
  (stats.maeBpm == null || numIn(stats.maeBpm, 0, 200)) &&
  (stats.biasBpm == null || numIn(stats.biasBpm, -200, 200)) &&
  typeof stats.modelName === "string" &&
  /^[A-Za-z0-9 ._+/()-]{1,48}$/.test(stats.modelName) &&
  (stats.fps == null || numIn(stats.fps, 0, 240)) &&
  (stats.captureMode == null ||
    (typeof stats.captureMode === "string" &&
      captureModes.has(stats.captureMode))) &&
  (stats.captureVerdict == null ||
    (typeof stats.captureVerdict === "string" &&
      captureVerdicts.has(stats.captureVerdict))) &&
  (stats.captureWidth == null ||
    (Number.isInteger(stats.captureWidth) &&
      stats.captureWidth >= 0 &&
      stats.captureWidth <= 16384)) &&
  (stats.captureHeight == null ||
    (Number.isInteger(stats.captureHeight) &&
      stats.captureHeight >= 0 &&
      stats.captureHeight <= 16384)) &&
  (stats.captureBppf == null || numIn(stats.captureBppf, 0, 1000)) &&
  (stats.flickerStatus == null ||
    (typeof stats.flickerStatus === "string" &&
      flickerStatuses.has(stats.flickerStatus))) &&
  (stats.flickerVetoCount == null ||
    (Number.isInteger(stats.flickerVetoCount) &&
      stats.flickerVetoCount >= 0 &&
      stats.flickerVetoCount <= 100000)) &&
  (stats.flickerVfrDanger == null ||
    typeof stats.flickerVfrDanger === "boolean") &&
  (stats.flickerBgPatches == null ||
    (Number.isInteger(stats.flickerBgPatches) &&
      stats.flickerBgPatches >= 0 &&
      stats.flickerBgPatches <= 4)) &&
  (stats.cgPolicy === undefined || stats.cgPolicy === "calibrated") &&
  (stats.cgStatus === undefined ||
    (typeof stats.cgStatus === "string" && cgStatuses.has(stats.cgStatus))) &&
  (stats.cgReason === undefined ||
    (typeof stats.cgReason === "string" && cgReasons.has(stats.cgReason))) &&
  (stats.cgBgVisible === undefined ||
    stats.cgBgVisible === null ||
    typeof stats.cgBgVisible === "boolean") &&
  optCount(stats.cgWindows) &&
  optCount(stats.cgFlaggedWindows) &&
  optCount(stats.cgGlowWindows) &&
  (stats.trackerMode == null ||
    (typeof stats.trackerMode === "string" &&
      trackerModes.has(stats.trackerMode))) &&
  (stats.trackerResets == null ||
    (Number.isInteger(stats.trackerResets) &&
      stats.trackerResets >= 0 &&
      stats.trackerResets <= 100000));

export function validFeedback(value) {
  if (
    !only(value, [
      "estimatedBpm",
      "wearableBpm",
      "source",
      "note",
      "studioIngestId",
      "trace",
      "stats",
    ])
  )
    return false;
  const {
    estimatedBpm,
    wearableBpm,
    source,
    note = "",
    studioIngestId,
    trace,
    stats,
  } = value;
  if (
    !bpm(estimatedBpm) ||
    (wearableBpm != null && !bpm(wearableBpm)) ||
    typeof source !== "string" ||
    !/^[A-Za-z0-9 ._-]{1,40}$/.test(source) ||
    !source.trim() ||
    typeof note !== "string" ||
    note.length > 280 ||
    (studioIngestId !== undefined &&
      (typeof studioIngestId !== "string" ||
        !/^[a-f0-9]{32}$/.test(studioIngestId)))
  )
    return false;
  const traceOk =
    trace === undefined ||
    (only(trace, ["durationSec", "samples", "coverage"]) &&
      Number.isFinite(trace.durationSec) &&
      trace.durationSec > 0 &&
      trace.durationSec <= 86400 &&
      Number.isInteger(trace.samples) &&
      trace.samples > 0 &&
      trace.samples <= 1000000 &&
      Number.isFinite(trace.coverage) &&
      trace.coverage >= 0 &&
      trace.coverage <= 1);
  return traceOk && (stats === undefined || validStats(stats));
}

// Serialize revocation with writes, so an in-flight submit cannot recreate deleted history.
const transaction = `
local user, history, notes = KEYS[1], KEYS[2], KEYS[3]
local op = ARGV[1]
if op == 'consent' then
  local flags = cjson.decode(ARGV[2])
  if not flags.numericTraceOptIn then redis.call('DEL',history,notes) end
  if flags.numericTraceOptIn or flags.replayVideoOptIn then
    redis.call('SET',user,ARGV[2])
  else
    redis.call('DEL',user)
  end
  return ARGV[2]
end
local raw = redis.call('GET',user) or '{"numericTraceOptIn":false,"replayVideoOptIn":false}'
if op == 'submit' or op == 'history' then
  if not cjson.decode(raw).numericTraceOptIn then return 0 end
  if op == 'submit' then
    redis.call('LPUSH',history,ARGV[2])
    redis.call('LTRIM',history,0,49)
    return 1
  end
  return {redis.call('LRANGE',history,0,49), redis.call('LRANGE',notes,0,9)}
end
return raw`;

export async function feedback(db, sub, op, input, reply) {
  const run = (data = null) =>
    db([
      "EVAL",
      transaction,
      3,
      "mx:user:" + sub,
      "mx:fb:" + sub,
      "mx:guidance:" + sub,
      op,
      JSON.stringify(data),
    ]);
  if (op === "consent") {
    if (!validConsent(input)) return reply(400);
    return reply(200, { consent: JSON.parse(await run(input)) });
  }
  if (op === "submit") {
    if (!validFeedback(input)) return reply(400);
    const record = {
      ...input,
      id: randomUUID(),
      createdAt: new Date().toISOString(),
    };
    return (await run(record)) ? reply(201, { record }) : reply(403);
  }
  if (op === "history") {
    const rows = await run();
    if (!rows) return reply(403);
    const records = rows[0].map((s) => JSON.parse(s));
    const paired = records.filter((r) => r.wearableBpm != null);
    const summary = {
      total: records.length,
      paired: paired.length,
      coverage: records.length ? paired.length / records.length : 0,
      meanAbsoluteErrorBpm: paired.length
        ? paired.reduce(
            (sum, r) => sum + Math.abs(r.estimatedBpm - r.wearableBpm),
            0,
          ) / paired.length
        : null,
    };
    return reply(200, {
      records,
      summary,
      guidance: rows[1].map((s) => s.slice(0, 500)),
    });
  }
  const flags = JSON.parse(await run());
  if (!validConsent(flags)) throw Error();
  return flags;
}
