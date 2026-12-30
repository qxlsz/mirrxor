import test from "node:test";
import assert from "node:assert/strict";
import {
  SessionStats,
  formatDuration,
  normalizeWithholdCause,
} from "../public/session_stats.mjs";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";

test("tracks Fresh / Warm-up / Withheld / Lost seconds, top withhold cause, SNR, FPS, MAE and Bias", () => {
  let nowMs = 0;
  const stats = new SessionStats(() => nowMs);
  stats.start("POS");

  // 20s warm-up
  nowMs += 20000;
  stats.onReading({
    status: "ready",
    bpm: 72,
    snrDb: 9.4,
    fps: 29.8,
    faceLocked: true,
    trackerMode: "skin",
    model: "POS",
  });

  // 4s fresh
  nowMs += 4000;
  stats.onReading({ status: "unreliable", reason: "awb_step", fps: 29.6 });

  // 3s withheld (awb step)
  nowMs += 3000;
  stats.onReading({ status: "unreliable", reason: "motion", fps: 29.5 });

  // 1s withheld (motion)
  nowMs += 1000;
  stats.onReading({ status: "stale" });

  // 2s lost
  nowMs += 2000;
  stats.tick();

  // Record aligned Watch evaluation pairs (+2 and -4 -> MAE 3.0, Bias -1.0)
  assert.equal(stats.recordWatchPair(74, 72, "p1"), true);
  assert.equal(stats.recordWatchPair(74, 72, "p1"), false); // deduplicated
  assert.equal(stats.recordWatchPair(68, 72, "p2"), true);
  assert.equal(stats.recordWatchPair(NaN, 72, "p3"), false);

  const snap = stats.snapshot();
  assert.equal(snap.warmupSec, 5); // capped per single jump to MAX_TICK_STEP_SEC=5 for pause safety
  assert.equal(snap.freshSec, 4);
  assert.equal(snap.withheldSec, 4);
  assert.equal(snap.lostSec, 2);
  assert.equal(snap.topWithholdCause, "awb step");
  assert.equal(snap.snrDb, 9.4);
  assert.equal(snap.watchPairs, 2);
  assert.equal(snap.maeBpm, 3);
  assert.equal(snap.biasBpm, -1);
  assert.equal(snap.modelName, "POS");
  assert.equal(snap.fps, 29.5);
  assert.equal(snap.captureMode, "standby");
  assert.equal(snap.captureVerdict, "standby");
  assert.equal(snap.flickerStatus, "checking");
  assert.equal(snap.cgPolicy, "calibrated");
  assert.equal(snap.trackerResets, 0);
});

test("tracks capture quality telemetry from live camera readings and MediaRecorder specs", () => {
  let nowMs = 0;
  const stats = new SessionStats(() => nowMs);
  stats.start("POS");

  stats.onReading({
    status: "warming",
    fps: 30,
    capture: {
      pipeline: "raw_canvas",
      width: 640,
      height: 480,
      fps: 30,
      audioEnabled: false,
    },
  });
  let snap = stats.snapshot();
  assert.equal(snap.captureMode, "raw_canvas");
  assert.equal(snap.captureVerdict, "pass");
  assert.equal(snap.captureWidth, 640);
  assert.equal(snap.captureHeight, 480);
  assert.equal(snap.captureBppf, null);
  assert.equal(stats.captureLabel, "Uncompressed canvas · 640×480 @ 30 fps · Pass");

  // MediaRecorder 1080p30 Chromium 2.5 Mbps default -> reject
  stats.updateCapture({
    pipeline: "mediarecorder",
    width: 1920,
    height: 1080,
    fps: 30,
    mimeType: "video/webm;codecs=vp9",
    browser: "chromium",
    audioEnabled: false,
  });
  snap = stats.snapshot();
  assert.equal(snap.captureMode, "mediarecorder");
  assert.equal(snap.captureVerdict, "reject");
  assert.equal(snap.captureWidth, 1920);
  assert.equal(snap.captureHeight, 1080);
  assert.ok(snap.captureBppf > 0.04 && snap.captureBppf < 0.041);
  assert.match(stats.captureLabel, /MediaRecorder · 1920×1080 @ 30 fps/);
});

test("accumulates continuous warm-up seconds across regular ticks and formats durations", () => {
  let nowMs = 1000;
  const stats = new SessionStats(() => nowMs);
  stats.start("Pulse v0.4");
  for (let i = 0; i < 40; i++) {
    nowMs += 500;
    stats.tick();
  }
  assert.equal(stats.snapshot().warmupSec, 20);
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(65), "1:05");
  assert.equal(normalizeWithholdCause("awb_step"), "awb step");
  assert.equal(normalizeWithholdCause("no_face"), "no face");
  assert.equal(normalizeWithholdCause("outside_band"), "outside band");
  assert.equal(normalizeWithholdCause("motion"), "motion");
  assert.equal(normalizeWithholdCause("weak_consensus"), "weak signal");
});

test("consented feedback payload accepts exact aggregate session stats and rejects malformed fields", () => {
  const rows = [
    { source: "webcam", timestampMs: 2000, received: 2000, bpm: 74 },
    { source: "watch", timestampMs: 2500, received: 2500, bpm: 72 },
  ];
  const statsSnap = {
    freshSec: 12.5,
    warmupSec: 20,
    withheldSec: 3,
    lostSec: 0,
    topWithholdCause: "awb step",
    snrDb: 10.2,
    watchPairs: 1,
    maeBpm: 2,
    biasBpm: 2,
    modelName: "Pulse v0.4",
    fps: 29.9,
  };
  const payload = summarize(rows, 1000, 36000, statsSnap);
  assert.deepEqual(payload.stats, statsSnap);
  assert.equal(validFeedback(payload), true);

  // Also accepts session stats with capture quality telemetry
  const statsWithCapture = {
    ...statsSnap,
    captureMode: "raw_canvas",
    captureVerdict: "pass",
    captureWidth: 640,
    captureHeight: 480,
    captureBppf: null,
  };
  assert.equal(
    validFeedback(summarize(rows, 1000, 36000, statsWithCapture)),
    true,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsWithCapture, captureMode: "unknown" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsWithCapture, captureVerdict: "ok" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsWithCapture, captureBppf: -0.01 } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsWithCapture, captureWidth: 99999 } }),
    false,
  );

  // Reject unknown stat keys, NaN, out-of-range, or invalid withhold cause
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsSnap, extra: 1 } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsSnap, topWithholdCause: "raw free text" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsSnap, snrDb: Number.NaN } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsSnap, freshSec: -1 } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...statsSnap, modelName: "<script>" } }),
    false,
  );
});
