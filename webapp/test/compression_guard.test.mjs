import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import process from "node:process";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  computeBppf,
  evaluateBrowserCapture,
  evaluateStream,
  evaluateVector,
  normalizeCodec,
  recommendedAVAssetWriterSettings,
  recommendedMediaRecorderMinBps,
  selectMediaRecorderConfig,
  validateAVAssetWriterConfig,
  validateMediaRecorderConfig,
} from "../public/compression_guard.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const VECTORS_PATH = path.resolve(
  HERE,
  "./fixtures/compression_guard_vectors.json",
);
const bundle = JSON.parse(fs.readFileSync(VECTORS_PATH, "utf8"));

test("frozen compression_guard_vectors.json contains all 30 locked vectors", () => {
  assert.equal(bundle.vectors.length, 30);
});

for (const vec of bundle.vectors) {
  test(`compression guard vector ${vec.id}: ${vec.description}`, () => {
    const res = evaluateVector(vec);
    const exp = vec.expected;
    assert.equal(res.verdict, exp.verdict);
    assert.equal(res.codec, exp.codec);
    if ("band" in exp) assert.equal(res.band, exp.band);
    if ("tier" in exp) assert.equal(res.tier, exp.tier);
    for (const code of exp.required_warnings) {
      assert.ok(
        res.warnings.includes(code),
        `missing warning ${code} in ${JSON.stringify(res.warnings)}`,
      );
    }
    for (const code of exp.required_rejections) {
      assert.ok(
        res.rejections.includes(code),
        `missing rejection ${code} in ${JSON.stringify(res.rejections)}`,
      );
    }
    if (exp.verdict === "pass") {
      assert.deepEqual(res.warnings, []);
      assert.deepEqual(res.rejections, []);
    }
  });
}

test("computeBppf matches across bitrate, bytes+duration, and bytes+frame_count", () => {
  const m1 = computeBppf({
    width: 1280,
    height: 720,
    fps: 30,
    videoBitrateBps: 6_000_000,
  });
  const m2 = computeBppf({
    width: 1280,
    height: 720,
    fps: 30,
    videoBytes: 15_000_000,
    durationSec: 20,
  });
  const m3 = computeBppf({
    width: 1280,
    height: 720,
    fps: 30,
    videoBytes: 15_000_000,
    frameCount: 600,
  });
  assert.ok(Math.abs(m1.bppf - m2.bppf) < 1e-12);
  assert.ok(Math.abs(m1.bppf - m3.bppf) < 1e-12);
  assert.ok(Math.abs(m1.kbps_per_mpx_sec - m1.bppf * 1000) < 1e-12);
  assert.ok(Math.abs(m1.bits_per_pixel_sec - m1.bppf * 30) < 1e-12);
});

test("epsilon boundaries for 0.015 / 0.050 / 0.080 / 0.150 bppf", () => {
  const pxS = 640 * 480 * 30;
  const cases = [
    [0.015 - 1e-6, "reject", "hard_reject"],
    [0.015, "warn", "elevated_risk"],
    [0.05 - 1e-6, "warn", "elevated_risk"],
    [0.05, "warn", "marginal"],
    [0.08 - 1e-6, "warn", "marginal"],
    [0.08, "pass", "safe_stationary"],
    [0.15 - 1e-6, "pass", "safe_stationary"],
    [0.15, "pass", "safe_robust"],
  ];
  for (const [targetBppf, verdict, band] of cases) {
    const res = evaluateStream({
      codec: "h264",
      width: 640,
      height: 480,
      fps: 30,
      videoBitrateBps: targetBppf * pxS,
    });
    assert.equal(res.verdict, verdict);
    assert.equal(res.band, band);
  }
});

test("invalid inputs fail closed in compression_guard.mjs", () => {
  const bad = [
    { codec: "h264", width: 0, height: 480, fps: 30, videoBitrateBps: 6_000_000 },
    {
      codec: "h264",
      width: 640,
      height: 480,
      fps: Number.NaN,
      videoBitrateBps: 6_000_000,
    },
    { codec: "h264", width: 640, height: 480, fps: 30, videoBitrateBps: -10 },
    { codec: "h264", width: 100, height: 100, fps: 30, videoBitrateBps: 6_000_000 },
    { codec: "mrxr_v1", mrxrProfile: "Z", colorSpace: "sRGB", fps: 30 },
  ];
  for (const spec of bad) {
    const res = evaluateStream(spec);
    assert.equal(res.verdict, "reject");
    assert.ok(res.rejections.length > 0);
  }
});

test("camelCase JS API and MediaRecorder / AVAssetWriter helpers pass validation", () => {
  assert.equal(recommendedMediaRecorderMinBps(640, 480, 30), 3_000_000);
  assert.equal(recommendedMediaRecorderMinBps(1280, 720, 30), 6_000_000);
  assert.equal(recommendedMediaRecorderMinBps(1920, 1080, 30), 12_000_000);

  const sel = selectMediaRecorderConfig(
    1280,
    720,
    30,
    (m) => m === "video/mp4;codecs=avc1.640028",
  );
  assert.equal(sel.options.mimeType, "video/mp4;codecs=avc1.640028");
  assert.equal(sel.options.videoBitsPerSecond, 6_000_000);
  assert.equal(sel.audio, false);

  const mr = validateMediaRecorderConfig({
    width: 1280,
    height: 720,
    fps: 30,
    mimeType: sel.options.mimeType,
    requestedVideoBitsPerSecond: sel.options.videoBitsPerSecond,
    actualVideoBitsPerSecond: sel.options.videoBitsPerSecond,
    audioEnabled: false,
  });
  assert.equal(mr.verdict, "pass");

  for (const tier of ["prores", "h264_short_gop", "hevc_short_gop"]) {
    const settings = recommendedAVAssetWriterSettings(tier, 1280, 720, 30);
    const av = validateAVAssetWriterConfig({
      ...settings,
      width: 1280,
      height: 720,
      fps: 30,
      audioEnabled: false,
    });
    assert.equal(av.verdict, "pass", `AVAssetWriter tier ${tier}`);
  }
});

test("codec alias normalization in JS", () => {
  assert.equal(normalizeCodec("avc1.640028"), "h264");
  assert.equal(normalizeCodec("video/mp4;codecs=hvc1"), "h265");
  assert.equal(normalizeCodec("video/webm;codecs=vp09.00.10.08"), "vp9");
  assert.equal(normalizeCodec("av01.0.04M.08"), "av1");
  assert.equal(normalizeCodec("apcs"), "prores");
  assert.equal(normalizeCodec("MRXR-v1"), "mrxr_v1");
});

test("evaluateBrowserCapture handles live uncompressed canvas and MediaRecorder telemetry", () => {
  const rawPass = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 640,
    height: 480,
    fps: 30,
    audioEnabled: false,
  });
  assert.equal(rawPass.verdict, "pass");
  assert.equal(rawPass.pipeline, "raw_canvas");
  assert.equal(rawPass.bppf, null);
  assert.equal(rawPass.label, "Uncompressed canvas · 640×480 @ 30 fps · Pass");

  const rawMeasuring = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 160,
    height: 160,
    fps: null,
    audioEnabled: false,
  });
  assert.equal(rawMeasuring.verdict, "pass");
  assert.ok(rawMeasuring.info.includes("fps_measuring"));
  assert.match(rawMeasuring.label, /Measuring fps/);

  const rawLowFps = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 640,
    height: 480,
    fps: 18,
    audioEnabled: false,
  });
  assert.equal(rawLowFps.verdict, "warn");
  assert.ok(rawLowFps.warnings.includes("fps_below_hrv_recommended"));
  assert.match(rawLowFps.label, /Low fps/);

  const rawTooSlow = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 640,
    height: 480,
    fps: 10,
  });
  assert.equal(rawTooSlow.verdict, "reject");
  assert.ok(rawTooSlow.rejections.includes("fps_below_minimum"));

  const rawSmall = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 96,
    height: 96,
    fps: 30,
  });
  assert.equal(rawSmall.verdict, "reject");
  assert.ok(rawSmall.rejections.includes("resolution_below_minimum"));

  const rawAudio = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 640,
    height: 480,
    fps: 30,
    audioEnabled: true,
  });
  assert.equal(rawAudio.verdict, "reject");
  assert.ok(rawAudio.rejections.includes("audio_track_forbidden"));

  const rawBad = evaluateBrowserCapture({
    pipeline: "raw_canvas",
    width: 640,
    height: 480,
    fps: Number.NaN,
  });
  assert.equal(rawBad.verdict, "reject");
  assert.ok(rawBad.rejections.includes("invalid_metadata"));

  // MediaRecorder delegation catches Chromium 1080p30 2.5 Mbps default collapse
  const mrReject = evaluateBrowserCapture({
    usingMediaRecorder: true,
    width: 1920,
    height: 1080,
    fps: 30,
    mimeType: "video/webm;codecs=vp9",
    browser: "chromium",
    audioEnabled: false,
  });
  assert.equal(mrReject.pipeline, "mediarecorder");
  assert.equal(mrReject.verdict, "reject");
  assert.ok(mrReject.rejections.includes("mediarecorder_below_safe_capture_floor"));
  assert.match(mrReject.label, /MediaRecorder · 1920×1080 @ 30 fps · 0\.040 bppf · Reject/);

  const mrPass = evaluateBrowserCapture({
    pipeline: "mediarecorder",
    width: 1280,
    height: 720,
    fps: 30,
    mimeType: "video/mp4;codecs=avc1.640028",
    requestedVideoBitsPerSecond: 6_000_000,
    actualVideoBitsPerSecond: 6_000_000,
    audioEnabled: false,
  });
  assert.equal(mrPass.verdict, "pass");
  assert.match(mrPass.label, /MediaRecorder · 1280×720 @ 30 fps · 0\.217 bppf · Pass/);
});

test("Node compression_guard RSS remains well below 200 MB politeness budget", () => {
  const beforeMb = process.memoryUsage().rss / (1024 * 1024);
  for (const vec of bundle.vectors) evaluateVector(vec);
  const deltaMb = process.memoryUsage().rss / (1024 * 1024) - beforeMb;
  assert.ok(
    deltaMb < 25,
    `In-process compression_guard RSS delta ${deltaMb.toFixed(2)} MB exceeded 25 MB budget`,
  );
  // Measure standalone compression_guard RSS cleanly even when earlier test suites share --test-isolation=none.
  const out = execFileSync(
    process.execPath,
    [
      "--single-threaded",
      "--input-type=module",
      "-e",
      `import fs from "node:fs";
       import { evaluateVector } from ${JSON.stringify(new URL("../public/compression_guard.mjs", import.meta.url).href)};
       const b = JSON.parse(fs.readFileSync(${JSON.stringify(VECTORS_PATH)}, "utf8"));
       for (const v of b.vectors) evaluateVector(v);
       console.log(process.memoryUsage().rss);`,
    ],
    { encoding: "utf8" },
  );
  const standaloneMb = Number(out.trim()) / (1024 * 1024);
  assert.ok(
    Number.isFinite(standaloneMb) && standaloneMb < 200,
    `Standalone compression_guard Node RSS ${standaloneMb.toFixed(2)} MB exceeded 200 MB budget`,
  );
});
