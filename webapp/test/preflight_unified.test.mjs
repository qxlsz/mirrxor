import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  evaluateLightingPreflight,
  sampleBackgroundStrips,
  startCamera,
} from "../public/camera.js";
import {
  ModelRuntime,
  computeAwbStepMetrics,
  detectAwbStep,
} from "../public/model_runtime.mjs";
import { SessionStats } from "../public/session_stats.mjs";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const WEBAPP_ROOT = path.resolve(HERE, "..");
const TWO_PI = 2 * Math.PI;

function unifiedCameraHarness(t, width = 160, height = 160) {
  let callback = null;
  let stops = 0;
  let now = 0;
  const readings = [];
  const tracks = [];
  const track = Object.assign(new EventTarget(), {
    stop() {
      stops++;
    },
    getSettings() {
      return { width, height, frameRate: 30 };
    },
  });
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] };
  const video = {
    videoWidth: width,
    videoHeight: height,
    readyState: 4,
    play: async () => {},
    pause() {},
    requestVideoFrameCallback(fn) {
      callback = fn;
      return 1;
    },
    cancelVideoFrameCallback() {
      callback = null;
    },
  };
  const pixels = new Uint8ClampedArray(width * height * 4);
  const ctx = { drawImage() {}, getImageData: () => ({ data: pixels }) };
  const globals = {
    navigator: {
      mediaDevices: {
        async getUserMedia(constraints) {
          assert.equal(constraints.audio, false);
          return stream;
        },
      },
    },
    window: new EventTarget(),
    document: Object.assign(new EventTarget(), {
      createElement: () => ({ getContext: () => ctx }),
    }),
    setInterval() {
      return 1;
    },
    clearInterval() {},
    performance: { now: () => now },
  };
  for (const [key, value] of Object.entries(globals)) {
    const old = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, { configurable: true, value });
    t.after(() => {
      if (old) Object.defineProperty(globalThis, key, old);
      else delete globalThis[key];
    });
  }
  return {
    pixels,
    readings,
    tracks,
    push(nowMs, mediaTimeSec) {
      now = nowMs;
      callback(nowMs, { mediaTime: mediaTimeSec });
    },
    start: (opts = {}) =>
      startCamera(video, {
        onReading: (r) => readings.push(r),
        onTrack: (tr) => tracks.push(tr),
        ...opts,
      }),
    stopped: () => assert.equal(stops, 1),
  };
}

function paintTexturedFace(pixels, width, height, {
  frameIdx,
  cx,
  cy,
  rx,
  ry,
  rBase,
  gBase,
  bBase,
  bgR = 112,
  bgG = 110,
  bgB = 108,
  textured = false,
  occluded = false,
  noiseFn = null,
}) {
  if (occluded) {
    pixels.fill(8);
    for (let i = 3; i < pixels.length; i += 4) pixels[i] = 255;
    return;
  }
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const idx = (y * width + x) * 4;
      const dx = (x - cx) / rx;
      const dy = (y - cy) / ry;
      if (dx * dx + dy * dy <= 1) {
        let d = 0;
        if (textured) {
          const gx = Math.floor((x - cx) / 6);
          const gy = Math.floor((y - cy) / 6);
          d = (((gx * 7 + gy * 13) & 7) - 3.5) * 1.2;
        }
        const n = noiseFn ? noiseFn() : 0;
        pixels[idx] = Math.max(20, Math.min(245, Math.round(rBase + d + n)));
        pixels[idx + 1] = Math.max(20, Math.min(245, Math.round(gBase + d + n)));
        pixels[idx + 2] = Math.max(15, Math.min(245, Math.round(bBase + d * 0.6 + n)));
      } else {
        pixels[idx] = bgR;
        pixels[idx + 1] = bgG;
        pixels[idx + 2] = bgB;
      }
      pixels[idx + 3] = 255;
    }
  }
  // Balanced two-pixel variation inside forehead so loop hash stays unique without biasing mean.
  const v0 = frameIdx % 32;
  const v1 = Math.floor(frameIdx / 32) % 32;
  const fy = Math.round(cy - ry * 0.62);
  const fx = Math.round(cx - 4);
  const p0 = (fy * width + fx) * 4 + 2;
  pixels[p0] = Math.min(248, pixels[p0] + v0);
  pixels[p0 + 4] = Math.max(16, pixels[p0 + 4] - v0);
  pixels[p0 + 8] = Math.min(248, pixels[p0 + 8] + v1);
  pixels[p0 + 12] = Math.max(16, pixels[p0 + 12] - v1);
}

test("shared single-pass sampleBackgroundStrips serves flicker_veto, cg_gate, and ModelRuntime cleanly", () => {
  const w = 160;
  const h = 160;
  const pixels = new Uint8ClampedArray(w * h * 4);
  paintTexturedFace(pixels, w, h, {
    frameIdx: 1,
    cx: 80,
    cy: 78,
    rx: 34,
    ry: 46,
    rBase: 165,
    gBase: 122,
    bBase: 95,
    bgR: 118,
    bgG: 116,
    bgB: 114,
  });
  const track = {
    faceLocked: true,
    faceBox: [0.28, 0.2, 0.44, 0.58],
    rois: [
      [0.38, 0.24, 0.24, 0.12],
      [0.32, 0.48, 0.14, 0.14],
      [0.54, 0.48, 0.14, 0.14],
    ],
  };
  const strips = sampleBackgroundStrips(pixels, w, h, track);
  assert.equal(strips.bgVisible, true);
  assert.equal(strips.rsAllRowsValid, true);
  assert.equal(strips.rsRowLuma.length, 32);
  assert.equal(strips.cgBgPatches.length, 2);
  assert.ok(Math.abs(strips.cgBgPatches[0][0] - 118) < 1);
  assert.ok(Math.abs(strips.cgBgPatches[1][1] - 116) < 1);
  assert.ok(Math.abs(strips.background - 116) < 1);
  for (const name of ["L1", "R1", "L2", "R2"]) {
    assert.ok(strips.patches[name].validPixelCount > 256, name);
    assert.equal(strips.patches[name].skinFrac, 0, name);
  }

  // Full-frame skin face -> fail open for BOTH flicker_veto and cg_gate.
  for (let i = 0; i < w * h; i++) {
    pixels[i * 4] = 165;
    pixels[i * 4 + 1] = 122;
    pixels[i * 4 + 2] = 95;
    pixels[i * 4 + 3] = 255;
  }
  const fullFace = sampleBackgroundStrips(pixels, w, h, {
    ...track,
    faceBox: [0.02, 0.05, 0.96, 0.9],
  });
  assert.equal(fullFace.bgVisible, false);
  assert.equal(fullFace.rsAllRowsValid, false);
  for (const p of Object.values(fullFace.patches)) {
    assert.equal(p.validPixelCount, 0);
  }
});

test("all four preflights run together cleanly on default (KLT OFF) and opt-in KLT ON sessions", async (t) => {
  for (const useKlt of [false, true]) {
    const w = useKlt ? 240 : 160;
    const h = useKlt ? 180 : 160;
    const harness = unifiedCameraHarness(t, w, h);
    let nowMs = 0;
    const stats = new SessionStats(() => nowMs);
    stats.start("POS");
    stats.kltEnabled = useKlt;

    const cam = await harness.start({
      useKlt,
      onTrack(tr) {
        harness.tracks.push(tr);
        stats.trackerMode = tr.mode;
        stats.kltEnabled = !!tr.kltEnabled;
        if (tr.capture) stats.updateCapture(tr.capture);
      },
      onReading(r) {
        harness.readings.push(r);
        stats.onReading(r, nowMs);
      },
    });

    const fps = 30;
    const bpm = 76;
    let seed = useKlt ? 8101 : 8100;
    const rng = () => {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return (seed / 4294967296 - 0.5) * 1.6;
    };
    for (let i = 0; i <= 630; i++) {
      const sec = i / fps;
      nowMs = sec * 1000;
      const pulse = Math.sin((TWO_PI * bpm * sec) / 60);
      const driftX = useKlt ? 2.5 * Math.sin(TWO_PI * 0.1 * sec) : 0;
      paintTexturedFace(harness.pixels, w, h, {
        frameIdx: i,
        cx: w / 2 + driftX,
        cy: h / 2,
        rx: w * 0.22,
        ry: h * 0.3,
        rBase: 165 + 0.12 * pulse,
        gBase: 122 + 0.65 * pulse,
        bBase: 95 + 0.08 * pulse,
        bgR: 112,
        bgG: 110,
        bgB: 108,
        textured: useKlt,
        noiseFn: rng,
      });
      harness.push(nowMs, sec);
    }

    const ready = harness.readings.filter((r) => r.status === "ready" && r.bpm != null);
    assert.ok(ready.length >= 1, `Expected ready readings for useKlt=${useKlt}`);
    const last = ready.at(-1);
    assert.ok(Math.abs(last.bpm - bpm) <= 2, `BPM ${last.bpm} != ${bpm}`);
    assert.equal(last.capture.pipeline, "raw_canvas");
    assert.equal(last.flicker.status, "clear");
    assert.equal(last.flicker.vetoed, false);
    assert.equal(last.lighting.policy, "calibrated");
    assert.equal(last.lighting.accepted, true);
    assert.equal(last.lighting.severity, "ok");
    assert.equal(last.lighting.bgVisible, true);
    assert.equal(last.kltEnabled, useKlt);
    assert.equal(last.trackerResets, 0);
    if (useKlt) {
      assert.equal(last.trackerMode, "klt");
    } else {
      assert.notEqual(last.trackerMode, "klt");
    }

    // Verify full unified snapshot passes strict feedback validator.
    const snap = stats.snapshot(nowMs);
    assert.equal(snap.captureMode, "raw_canvas");
    assert.equal(snap.captureVerdict, "pass");
    assert.equal(snap.flickerStatus, "clear");
    assert.equal(snap.flickerVetoCount, 0);
    assert.equal(snap.cgPolicy, "calibrated");
    assert.equal(snap.cgStatus, "ok");
    assert.ok(snap.cgWindows >= 1);
    assert.equal(snap.trackerResets, 0);
    const payload = summarize(
      [{ source: "webcam", timestampMs: 21000, received: 21000, bpm: last.bpm }],
      0,
      21000,
      snap,
    );
    assert.equal(validFeedback(payload), true);

    if (useKlt) {
      // Occlusion triggers 1-frame fail-closed KLT reset while keeping telemetry coherent.
      nowMs += 33.3;
      paintTexturedFace(harness.pixels, w, h, {
        frameIdx: 631,
        cx: w / 2,
        cy: h / 2,
        rx: w * 0.22,
        ry: h * 0.3,
        rBase: 165,
        gBase: 122,
        bBase: 95,
        occluded: true,
      });
      harness.push(nowMs, 631 / fps);
      assert.equal(harness.readings.at(-1).trackerResets, 1);
      assert.equal(stats.snapshot(nowMs).trackerResets, 1);
    }

    cam.stop();
    harness.stopped();
  }
});

test("unified preflight preserves ff7b5dc ModelRuntime 0-255 RGB guard, AWB parity, and strict feedback bounds", () => {
  const rt = new ModelRuntime();
  const validRgb = Array.from({ length: 600 }, () => [
    [160, 120, 90],
    [160, 120, 90],
    [160, 120, 90],
  ]);
  const outOfRange = validRgb.map((frame, i) =>
    i === 100 ? [[260, 120, 90], frame[1], frame[2]] : frame,
  );
  const resHi = rt.estimate(outOfRange, new Float64Array(600));
  assert.equal(resHi.bpm, null);
  assert.equal(resHi.reason, "non_finite_input");

  const negRgb = validRgb.map((frame, i) =>
    i === 100 ? [[-1, 120, 90], frame[1], frame[2]] : frame,
  );
  const resLo = rt.estimate(negRgb, new Float64Array(600));
  assert.equal(resLo.bpm, null);
  assert.equal(resLo.reason, "non_finite_input");

  // AWB parity exports from ff7b5dc remain intact.
  const awbMetrics = computeAwbStepMetrics(validRgb);
  assert.equal(detectAwbStep(validRgb), false);
  assert.equal(awbMetrics.triggered, false);
  assert.equal(awbMetrics.invalid, false);

  // Calibrated lighting preflight stays non-throwing on malformed inputs.
  const badCg = evaluateLightingPreflight({ rois: [], bgPatches: [] });
  assert.equal(badCg.policy, "calibrated");
  assert.equal(badCg.invalidInput, true);

  // Feedback validator rejects invalid unified preflight fields.
  const stats = new SessionStats(() => 0);
  stats.start("POS");
  const snap = stats.snapshot(0);
  const base = summarize(
    [{ source: "webcam", timestampMs: 1000, received: 1000, bpm: 72 }],
    0,
    1000,
    snap,
  );
  assert.equal(validFeedback(base), true);
  assert.equal(
    validFeedback({ ...base, stats: { ...snap, flickerStatus: "unknown" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...base, stats: { ...snap, flickerBgPatches: 5 } }),
    false,
  );
  assert.equal(
    validFeedback({ ...base, stats: { ...snap, cgPolicy: "verbatim" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...base, stats: { ...snap, captureMode: "ffmpeg" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...base, stats: { ...snap, trackerResets: -1 } }),
    false,
  );
});

test("production invariants: single Vercel API router.mjs and zero external imports in all 4 preflight modules", () => {
  const apiFiles = fs.readdirSync(path.join(WEBAPP_ROOT, "api")).sort();
  assert.deepEqual(apiFiles, ["router.mjs"]);

  for (const mod of [
    "compression_guard.mjs",
    "flicker_veto.mjs",
    "cg_gate.mjs",
    "klt_tracker.mjs",
  ]) {
    const src = fs.readFileSync(path.join(WEBAPP_ROOT, "public", mod), "utf8");
    const imports = [...src.matchAll(/^\s*import\s+.*from\s+["']([^"']+)["']/gm)];
    for (const [, target] of imports) {
      assert.ok(
        target.startsWith("./") || target.startsWith("../"),
        `${mod} has non-relative import ${target}`,
      );
    }
    assert.ok(!/https?:\/\//i.test(src.replace(/\/\/.*$/gm, "")), `${mod} contains runtime URL`);
  }
});
