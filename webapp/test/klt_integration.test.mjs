import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { startCamera } from "../public/camera.js";
import { DEFAULT_ROIS } from "../public/face_tracker.mjs";
import {
  FACE_ROI_LAYOUT,
  KltFaceRoiTracker,
  boxIoU,
} from "../public/klt_tracker.mjs";
import {
  SessionStats,
  normalizeWithholdCause,
} from "../public/session_stats.mjs";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";

// Deterministic textured synthetic face renderer (zero dependencies) for KLT integration tests.
function makeRng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) | 0;
    let x = Math.imul(s ^ (s >>> 15), 1 | s);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 4294967296;
  };
}

function makeNoiseField(gridSize, seed) {
  const rng = makeRng(seed);
  const g = new Float32Array(gridSize * gridSize);
  for (let i = 0; i < g.length; i++) g[i] = rng() * 2 - 1;
  return { g, n: gridSize };
}

function sampleNoise(field, u, v) {
  const n = field.n,
    g = field.g;
  const x = ((u % n) + n) % n,
    y = ((v % n) + n) % n;
  const x0 = x | 0,
    y0 = y | 0;
  const x1 = (x0 + 1) % n,
    y1 = (y0 + 1) % n;
  const fx = x - x0,
    fy = y - y0;
  const sx = fx * fx * (3 - 2 * fx),
    sy = fy * fy * (3 - 2 * fy);
  const v00 = g[y0 * n + x0],
    v10 = g[y0 * n + x1];
  const v01 = g[y1 * n + x0],
    v11 = g[y1 * n + x1];
  return (v00 * (1 - sx) + v10 * sx) * (1 - sy) + (v01 * (1 - sx) + v11 * sx) * sy;
}

function createTexturedFace(seed, baseRgb = [188, 140, 108]) {
  const tw = 128,
    th = 160;
  const f1 = makeNoiseField(24, seed * 31 + 5);
  const f2 = makeNoiseField(48, seed * 31 + 11);
  const f3 = makeNoiseField(96, seed * 31 + 19);
  const texR = new Float32Array(tw * th);
  const texG = new Float32Array(tw * th);
  const texB = new Float32Array(tw * th);
  const mask = new Uint8Array(tw * th);
  const [sr, sg, sb] = baseRgb;
  for (let j = 0; j < th; j++) {
    const v = (j + 0.5) / th - 0.5;
    const v01 = v + 0.5;
    for (let i = 0; i < tw; i++) {
      const u = (i + 0.5) / tw - 0.5;
      const u01 = u + 0.5;
      const ell = (u / 0.46) ** 2 + (v / 0.48) ** 2;
      const idx = j * tw + i;
      if (ell > 1) continue;
      mask[idx] = 1;
      const shade = 0.86 + 0.22 * Math.sqrt(Math.max(0, 1 - ell * 0.85));
      const dTex =
        0.55 * sampleNoise(f1, u01 * 18, v01 * 22) +
        0.35 * sampleNoise(f2, u01 * 38, v01 * 46) +
        0.25 * sampleNoise(f3, u01 * 76, v01 * 90);
      const gain = shade * (1 + 0.13 * dTex);
      let r = sr * gain,
        g = sg * gain,
        b = sb * gain;
      if (v01 > 0.33 && v01 < 0.375 && ((u01 > 0.21 && u01 < 0.43) || (u01 > 0.57 && u01 < 0.79))) {
        r *= 0.35;
        g *= 0.32;
        b *= 0.3;
      }
      texR[idx] = r;
      texG[idx] = g;
      texB[idx] = b;
    }
  }
  return { tw, th, texR, texG, texB, mask, seed };
}

function renderTexturedFace(
  rgba,
  width,
  height,
  face,
  {
    cx = width * 0.5,
    cy = height * 0.5,
    bw = width * 0.34,
    bh = height * 0.54,
    pulseG = 0,
    bg = [26, 28, 34],
    occluded = false,
    frameSeed = 0,
  } = {},
) {
  const rng = makeRng((face.seed * 31 + frameSeed * 131) >>> 0);
  const { tw, th, texR, texG, texB, mask } = face;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const idx = (y * width + x) * 4;
      if (occluded) {
        rgba[idx] = 8;
        rgba[idx + 1] = 8;
        rgba[idx + 2] = 10;
        rgba[idx + 3] = 255;
        continue;
      }
      const tx = ((x - cx) / bw + 0.5) * tw - 0.5;
      const ty = ((y - cy) / bh + 0.5) * th - 0.5;
      const ix = Math.floor(tx);
      const iy = Math.floor(ty);
      if (ix >= 0 && iy >= 0 && ix + 1 < tw && iy + 1 < th && mask[iy * tw + ix]) {
        const fx = tx - ix,
          fy = ty - iy;
        const p00 = iy * tw + ix,
          p10 = p00 + 1,
          p01 = p00 + tw,
          p11 = p01 + 1;
        const w00 = (1 - fx) * (1 - fy),
          w10 = fx * (1 - fy),
          w01 = (1 - fx) * fy,
          w11 = fx * fy;
        const n = (rng() - 0.5) * 1.4;
        const r = texR[p00] * w00 + texR[p10] * w10 + texR[p01] * w01 + texR[p11] * w11 + n;
        const g = texG[p00] * w00 + texG[p10] * w10 + texG[p01] * w01 + texG[p11] * w11 + pulseG + n;
        const b = texB[p00] * w00 + texB[p10] * w10 + texB[p01] * w01 + texB[p11] * w11 + n;
        rgba[idx] = Math.min(242, Math.max(20, Math.round(r)));
        rgba[idx + 1] = Math.min(235, Math.max(16, Math.round(g)));
        rgba[idx + 2] = Math.min(220, Math.max(12, Math.round(b)));
      } else {
        rgba[idx] = bg[0];
        rgba[idx + 1] = bg[1];
        rgba[idx + 2] = bg[2];
      }
      rgba[idx + 3] = 255;
    }
  }
}

function cameraFixture(t, width = 320, height = 240) {
  let callback,
    stops = 0,
    tick,
    now = 0;
  const readings = [],
    tracks = [],
    states = [];
  const track = Object.assign(new EventTarget(), {
    stop() {
      stops++;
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
  const ctx = {
    drawImage() {},
    getImageData: () => ({ data: pixels }),
  };
  const mediaDevices = { async getUserMedia() { return stream; } };
  const globals = {
    navigator: { mediaDevices },
    window: new EventTarget(),
    document: Object.assign(new EventTarget(), {
      createElement: () => ({ getContext: () => ctx }),
    }),
    setInterval(fn) {
      tick = fn;
      return 1;
    },
    clearInterval() {
      tick = null;
    },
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
    states,
    start(opts = {}) {
      return startCamera(video, {
        onState: (s) => states.push(s),
        onReading: (r) => readings.push(r),
        onTrack: (tr) => tracks.push(tr),
        ...opts,
      });
    },
    pushFrame(i, fps = 30) {
      now = (i * 1000) / fps;
      callback(now, { mediaTime: i / fps });
    },
    stopped() {
      assert.equal(stops, 1);
      assert.ok(!callback && !tick && !video.srcObject);
    },
  };
}

test("ported klt_tracker.mjs has zero external imports and stays under 20 KB", () => {
  const src = readFileSync(
    new URL("../public/klt_tracker.mjs", import.meta.url),
    "utf8",
  );
  assert.ok(Buffer.byteLength(src, "utf8") < 20000);
  assert.doesNotMatch(src, /^\s*import\s+/m);
  assert.equal(FACE_ROI_LAYOUT.length, 3);
  assert.equal(boxIoU([0, 0, 0.5, 0.5], [0, 0, 0.5, 0.5]), 1);
});

test("KltFaceRoiTracker unit: blank/null frames fail closed and same-chair seat swap resets in 1 frame", () => {
  const w = 320,
    h = 240;
  const tracker = new KltFaceRoiTracker();
  const empty = new Uint8ClampedArray(w * h * 4);
  const rNull = tracker.update(null, w, h, 0, null);
  assert.equal(rNull.state, "tracking_lost");
  assert.equal(rNull.reason, "blank_frame");

  const rBlank = tracker.update(empty, w, h, 33, {
    faceBox: [0.33, 0.23, 0.34, 0.54],
  });
  assert.equal(rBlank.state, "tracking_lost");
  assert.equal(rBlank.reason, "blank_frame");

  tracker.reset();
  const faceA = createTexturedFace(101, [196, 146, 114]); // FST I-II
  const faceB = createTexturedFace(909, [118, 82, 62]); // FST V-VI
  const rgba = new Uint8ClampedArray(w * h * 4);
  const box = [0.33, 0.23, 0.34, 0.54];

  for (let f = 0; f < 10; f++) {
    renderTexturedFace(rgba, w, h, faceA, { frameSeed: f });
    const res = tracker.update(rgba, w, h, f * 33.3, f === 0 ? { faceBox: box } : null);
    assert.equal(res.state, "tracking");
    assert.equal(res.rois.length, 3);
  }
  // Instant seat swap on frame 10 with identical keyframe box must fail closed in 1 frame!
  renderTexturedFace(rgba, w, h, faceB, { frameSeed: 10 });
  const swap = tracker.update(rgba, w, h, 333, { faceBox: box });
  assert.equal(swap.state, "tracking_lost");
  assert.equal(swap.rois, null);
});

test("startCamera defaults to KLT OFF (100% invariant, KLT never invoked)", async (t) => {
  const f = cameraFixture(t);
  let kltCalls = 0;
  const spyKlt = {
    update() {
      kltCalls++;
      throw new Error("KLT must never run when useKlt is OFF");
    },
    reset() {},
  };
  const face = createTexturedFace(42);
  const cam = await f.start({ kltTracker: spyKlt });

  for (let i = 0; i < 15; i++) {
    renderTexturedFace(f.pixels, 320, 240, face, {
      cx: 160 + i * 0.5,
      frameSeed: i,
    });
    f.pushFrame(i);
  }
  assert.equal(kltCalls, 0);
  assert.ok(f.tracks.length === 15);
  assert.ok(f.tracks.every((tr) => tr.kltEnabled === false && tr.mode !== "klt"));
  assert.ok(f.tracks.every((tr) => tr.trackerResets === 0));
  assert.equal(f.tracks.at(-1).faceLocked, true);
  cam.stop();
  f.stopped();
});

test("startCamera with opt-in useKlt tracks 30 Hz moving face and supports dynamic toggling", async (t) => {
  const f = cameraFixture(t);
  const face = createTexturedFace(77, [182, 134, 102]);
  let enabled = false;
  const cam = await f.start({ useKlt: () => enabled });

  // First 5 frames with KLT OFF -> standard skin mode
  for (let i = 0; i < 5; i++) {
    renderTexturedFace(f.pixels, 320, 240, face, { frameSeed: i });
    f.pushFrame(i);
  }
  assert.equal(f.tracks.at(-1).mode, "skin");
  assert.equal(f.tracks.at(-1).kltEnabled, false);

  // Toggle KLT ON -> acquires and tracks moving face in mode === "klt"
  enabled = true;
  for (let i = 5; i < 40; i++) {
    const cx = 160 + 18 * Math.sin((2 * Math.PI * (i - 5)) / 45);
    const cy = 120 + 8 * Math.cos((2 * Math.PI * (i - 5)) / 45) - 8;
    renderTexturedFace(f.pixels, 320, 240, face, { cx, cy, frameSeed: i });
    f.pushFrame(i);
  }
  const kltTracks = f.tracks.slice(5);
  assert.ok(kltTracks.every((tr) => tr.mode === "klt" && tr.faceLocked === true));
  assert.ok(kltTracks.every((tr) => tr.trackerResets === 0));
  // Verify forehead ROI tracks lateral shift smoothly
  const firstFhX = kltTracks[0].rois[0][0] + kltTracks[0].rois[0][2] * 0.5;
  const peakFhX = kltTracks[11].rois[0][0] + kltTracks[11].rois[0][2] * 0.5;
  assert.ok(peakFhX - firstFhX > 0.03, `expected KLT forehead to follow right shift: ${firstFhX} -> ${peakFhX}`);

  // Toggle KLT OFF mid-session -> cleanly returns to standard skin tracker
  enabled = false;
  renderTexturedFace(f.pixels, 320, 240, face, { frameSeed: 40 });
  f.pushFrame(40);
  assert.equal(f.tracks.at(-1).kltEnabled, false);
  assert.equal(f.tracks.at(-1).mode, "skin");

  cam.stop();
  f.stopped();
});

test("startCamera with useKlt fails closed in 1 frame on occlusion without background drift and re-acquires cleanly", async (t) => {
  const f = cameraFixture(t);
  const face = createTexturedFace(303);
  const cam = await f.start({ useKlt: true });

  for (let i = 0; i < 12; i++) {
    renderTexturedFace(f.pixels, 320, 240, face, { frameSeed: i });
    f.pushFrame(i);
  }
  assert.equal(f.tracks.at(-1).mode, "klt");
  assert.equal(f.tracks.at(-1).faceLocked, true);
  assert.equal(f.tracks.at(-1).trackerResets, 0);

  // Sudden full occlusion on frame 12 -> 1-frame fail-closed reset!
  renderTexturedFace(f.pixels, 320, 240, face, { occluded: true, frameSeed: 12 });
  f.pushFrame(12);
  const lostTrack = f.tracks.at(-1);
  assert.equal(lostTrack.faceLocked, false);
  assert.equal(lostTrack.kltState, "tracking_lost");
  assert.equal(lostTrack.trackerResets, 1);
  assert.deepEqual(lostTrack.rois, DEFAULT_ROIS.map((r) => [...r]));
  const lostReading = f.readings.at(-1);
  assert.equal(lostReading.status, "unreliable");
  assert.equal(lostReading.bpm, null);
  assert.equal(lostReading.trackerResets, 1);

  // Stay occluded for 3 more frames: must stay unlocked with zero drift & no reset spam
  for (let i = 13; i < 16; i++) {
    renderTexturedFace(f.pixels, 320, 240, face, { occluded: true, frameSeed: i });
    f.pushFrame(i);
    assert.equal(f.tracks.at(-1).faceLocked, false);
    assert.equal(f.tracks.at(-1).trackerResets, 1);
  }

  // Face returns on frame 16 -> re-acquires cleanly in KLT mode
  renderTexturedFace(f.pixels, 320, 240, face, { frameSeed: 16 });
  f.pushFrame(16);
  assert.equal(f.tracks.at(-1).mode, "klt");
  assert.equal(f.tracks.at(-1).faceLocked, true);
  assert.equal(f.tracks.at(-1).trackerResets, 1);

  cam.stop();
  f.stopped();
});

test("startCamera with useKlt fails closed in 1 frame on adversarial same-chair seat swap", async (t) => {
  const f = cameraFixture(t);
  const personA = createTexturedFace(11, [198, 148, 114]); // FST I-II
  const personB = createTexturedFace(99, [118, 82, 62]); // FST V-VI
  const cam = await f.start({ useKlt: true });

  for (let i = 0; i < 12; i++) {
    renderTexturedFace(f.pixels, 320, 240, personA, { frameSeed: i });
    f.pushFrame(i);
  }
  assert.equal(f.tracks.at(-1).mode, "klt");
  assert.equal(f.tracks.at(-1).trackerResets, 0);

  // Instant seat swap to Person B in the exact same position on frame 12!
  renderTexturedFace(f.pixels, 320, 240, personB, { frameSeed: 12 });
  f.pushFrame(12);
  const swapTrack = f.tracks.at(-1);
  assert.equal(swapTrack.faceLocked, false);
  assert.equal(swapTrack.kltState, "tracking_lost");
  assert.equal(swapTrack.trackerResets, 1);
  const swapReading = f.readings.at(-1);
  assert.equal(swapReading.status, "unreliable");
  assert.equal(swapReading.bpm, null);
  assert.equal(swapReading.trackerResets, 1);

  // On frame 13, Person B is freshly acquired in KLT mode (new 20 s buffer)
  renderTexturedFace(f.pixels, 320, 240, personB, { frameSeed: 13 });
  f.pushFrame(13);
  assert.equal(f.tracks.at(-1).mode, "klt");
  assert.equal(f.tracks.at(-1).faceLocked, true);
  assert.equal(f.tracks.at(-1).trackerResets, 1);

  cam.stop();
  f.stopped();
});

test("SessionStats and validFeedback record trackerMode and trackerResets safely", () => {
  let now = 0;
  const stats = new SessionStats(() => now);
  stats.start("POS");
  now += 1000;
  stats.onReading({
    status: "warming",
    trackerMode: "klt",
    kltEnabled: true,
    trackerResets: 0,
    fps: 30,
    faceLocked: true,
  });
  now += 1000;
  stats.onReading({
    status: "unreliable",
    reason: "scene_cut",
    trackerMode: "klt",
    kltEnabled: true,
    trackerResets: 1,
    fps: 30,
    faceLocked: false,
  });
  now += 1000;
  stats.tick();

  const snap = stats.snapshot();
  assert.equal(snap.trackerMode, "klt");
  assert.equal(snap.trackerResets, 1);
  assert.equal(snap.topWithholdCause, "motion");
  assert.equal(normalizeWithholdCause("occlusion"), "no face");
  assert.equal(normalizeWithholdCause("scene_cut"), "motion");

  const payload = summarize(
    [{ source: "webcam", timestampMs: 2000, received: 2000, bpm: 72 }],
    1000,
    3000,
    snap,
  );
  assert.equal(validFeedback(payload), true);
  assert.equal(
    validFeedback({ ...payload, stats: { ...snap, trackerMode: "invalid" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...snap, trackerResets: -1 } }),
    false,
  );
});
