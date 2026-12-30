import test from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import path from "node:path";
import {
  GRID,
  GRID_N,
  N_RS_ROWS,
  TWO_PI,
  UNIFIED_FLOOR_CONFIG,
  VERBATIM_CONFIG,
  SpectralBasis,
  checkPatchHygiene,
  classifyVfrDanger,
  evaluateFlickerPreflight,
  posTrace,
} from "../public/flicker_veto.mjs";
import { sampleBackgroundStrips, startCamera } from "../public/camera.js";
import {
  SessionStats,
  normalizeWithholdCause,
} from "../public/session_stats.mjs";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PARITY_SCRIPT = path.join(__dirname, "check_flicker_parity.py");

test("prefix-sum posTrace matches direct 48-sample overlap-add reference to < 1e-10", () => {
  const r = Float64Array.from(
    GRID,
    (t) => 140.0 + 1.2 * Math.sin(TWO_PI * 1.2 * t) + 0.3 * Math.cos(TWO_PI * 0.3 * t),
  );
  const g = Float64Array.from(
    GRID,
    (t) => 115.0 + 2.5 * Math.sin(TWO_PI * 1.2 * t) + 0.2 * Math.sin(TWO_PI * 0.4 * t),
  );
  const b = Float64Array.from(
    GRID,
    (t) => 95.0 + 1.4 * Math.sin(TWO_PI * 1.2 * t) - 0.1 * Math.cos(TWO_PI * 0.5 * t),
  );
  const fast = posTrace(r, g, b);

  const win = 48;
  const ref = new Float64Array(GRID_N);
  for (let st = 0; st <= GRID_N - win; st++) {
    let mr = 0,
      mg = 0,
      mb = 0;
    for (let k = 0; k < win; k++) {
      mr += r[st + k];
      mg += g[st + k];
      mb += b[st + k];
    }
    mr = Math.max(mr / win, 1.0);
    mg = Math.max(mg / win, 1.0);
    mb = Math.max(mb / win, 1.0);
    const sArr = new Float64Array(win);
    const dArr = new Float64Array(win);
    let ms = 0,
      md = 0;
    for (let k = 0; k < win; k++) {
      const rn = r[st + k] / mr;
      const gn = g[st + k] / mg;
      const bn = b[st + k] / mb;
      sArr[k] = gn - bn;
      dArr[k] = gn + bn - 2.0 * rn;
      ms += sArr[k];
      md += dArr[k];
    }
    ms /= win;
    md /= win;
    let vs = 0,
      vd = 0;
    for (let k = 0; k < win; k++) {
      vs += (sArr[k] - ms) ** 2;
      vd += (dArr[k] - md) ** 2;
    }
    const alpha = Math.sqrt(vs / win) / Math.max(Math.sqrt(vd / win), 1e-9);
    const pArr = new Float64Array(win);
    let mp = 0;
    for (let k = 0; k < win; k++) {
      pArr[k] = sArr[k] + alpha * dArr[k];
      mp += pArr[k];
    }
    mp /= win;
    for (let k = 0; k < win; k++) ref[st + k] += pArr[k] - mp;
  }
  let maxErr = 0;
  for (let i = 0; i < GRID_N; i++) {
    maxErr = Math.max(maxErr, Math.abs(fast[i] - ref[i] / win));
  }
  assert.ok(maxErr < 1e-10, `maxErr=${maxErr} >= 1e-10`);
});

test("Welch MSC is phase-invariant across 0, 65, 80.7 and 180 degree lags", () => {
  const basis = new SpectralBasis(N_RS_ROWS);
  const f = 72.0 / 60.0;
  const u = Float64Array.from(GRID, (t) => Math.cos(TWO_PI * f * t));
  for (const deg of [0.0, 65.0, 80.7, 180.0]) {
    const phi = (deg * Math.PI) / 180.0;
    const v = Float64Array.from(GRID, (t) => Math.cos(TWO_PI * f * t + phi));
    const msc = basis.welchMsc(u, v, [72]).get(72);
    assert.ok(msc > 0.999, `MSC dropped to ${msc} at phase lag ${deg} deg`);
  }
});

test("Rule V3 2D FFT detects BOTH upward (+f_y) and downward (-f_y) rolling-shutter stripes", () => {
  const basis = new SpectralBasis(N_RS_ROWS);
  const ft = 72.0 / 60.0;
  const fy = 3.0;
  for (const sign of [1.0, -1.0]) {
    const rows = Array.from({ length: N_RS_ROWS }, (_, r) => {
      const staticDc =
        120.0 + 40.0 * (r / N_RS_ROWS) + 15.0 * Math.sin((TWO_PI * 2.0 * r) / N_RS_ROWS);
      const yPhase = (TWO_PI * fy * r) / N_RS_ROWS;
      return Float64Array.from(
        GRID,
        (t) => staticDc + 3.0 * Math.cos(TWO_PI * ft * t + sign * yPhase),
      );
    });
    const [ratio, inbandRms] = basis.rsBanding2DMetrics(rows, 72);
    assert.ok(ratio > 100.0, `Missed traveling wave sign=${sign}: ratio=${ratio}`);
    assert.ok(inbandRms > 0.01, `Unexpected low inbandRms=${inbandRms}`);
  }
});

test("Step B patch hygiene and Rule V4 VFR danger classifier enforce locked gates", () => {
  const basis = new SpectralBasis(N_RS_ROWS);
  const flatY = new Float64Array(GRID_N).fill(130.0);

  assert.equal(
    checkPatchHygiene(
      {
        medianY: 130,
        clippedFrac: 0.01,
        skinFrac: 0,
        sobelMaxGrad: 8,
        validPixelCount: 1024,
        validFrameFrac: 1,
        temporalMad: 1,
      },
      flatY,
    ).ok,
    true,
  );
  assert.deepEqual(
    checkPatchHygiene(
      {
        medianY: 130,
        clippedFrac: 0.01,
        skinFrac: 0.12,
        sobelMaxGrad: 32,
        validPixelCount: 1024,
        validFrameFrac: 1,
        temporalMad: 1,
      },
      flatY,
    ).fails,
    ["shadow_edge", "skin"],
  );

  // 30.000 fps -> not in VFR danger
  const t30 = Float64Array.from({ length: 605 }, (_, i) => i / 30.0);
  assert.equal(classifyVfrDanger(t30, null, basis).danger, false);

  // 29.70 fps -> in 120 Hz aliasing danger band
  const t297 = Float64Array.from({ length: 600 }, (_, i) => 12.5 + i / 29.7);
  assert.equal(classifyVfrDanger(t297, null, basis).danger, true);

  // 24.000 fps -> in 50 Hz asymmetric cinema/AE band
  const t24 = Float64Array.from({ length: 490 }, (_, i) => i / 24.0);
  assert.equal(classifyVfrDanger(t24, null, basis).danger, true);

  // 29.970 fps + 0.24 Hz NTSC beat in background -> VFR danger via ntscHit
  const tNtsc = Float64Array.from({ length: 605 }, (_, i) => i / (30000 / 1001));
  const beatY = Float64Array.from(
    GRID,
    (t) => 120.0 + 4.0 * Math.cos(TWO_PI * 0.24 * t),
  );
  const ntsc = classifyVfrDanger(tNtsc, beatY, basis);
  assert.equal(ntsc.danger, true);
  assert.equal(ntsc.meta.ntscHit, true);
  assert.ok(ntsc.meta.ntscBeatSnr > 4.0);
});

test("Stage-2 UNIFIED_FLOOR_CONFIG quantization floor suppresses sub-0.0015 noise false vetoes", () => {
  const f = 78.0 / 60.0;
  const faceRgb = [0, 1, 2].map(() => [
    Float64Array.from(GRID, (t) => 160 + 0.4 * Math.sin(TWO_PI * f * t)),
    Float64Array.from(GRID, (t) => 120 + 1.2 * Math.sin(TWO_PI * f * t)),
    Float64Array.from(GRID, (t) => 95 + 0.3 * Math.sin(TWO_PI * f * t)),
  ]);
  // Tiny 0.03% background ripple (below 0.0015 quantization floor) coherent at 78 BPM.
  const tinyBg = [
    Float64Array.from(GRID, (t) => 120 + 0.03 * Math.sin(TWO_PI * f * t)),
    Float64Array.from(GRID, (t) => 120 + 0.03 * Math.sin(TWO_PI * f * t)),
    Float64Array.from(GRID, (t) => 120 + 0.03 * Math.sin(TWO_PI * f * t)),
  ];
  const bgAligned = { L1: tinyBg, R1: tinyBg, L2: tinyBg, R2: tinyBg };
  const okHyg = {
    medianY: 120,
    clippedFrac: 0,
    skinFrac: 0,
    sobelMaxGrad: 1,
    validPixelCount: 1024,
    validFrameFrac: 1,
    temporalMad: 0.2,
  };
  const bgHygiene = { L1: okHyg, R1: okHyg, L2: okHyg, R2: okHyg };

  const verbatim = evaluateFlickerPreflight(
    { candidateBpm: 78, timesSec: GRID, faceRgbResampled: faceRgb, bgAlignedRgbResampled: bgAligned, bgHygiene },
    VERBATIM_CONFIG,
  );
  const unified = evaluateFlickerPreflight(
    { candidateBpm: 78, timesSec: GRID, faceRgbResampled: faceRgb, bgAlignedRgbResampled: bgAligned, bgHygiene },
    UNIFIED_FLOOR_CONFIG,
  );
  assert.equal(verbatim.vetoed, true);
  assert.equal(unified.vetoed, false);
  assert.equal(unified.status, "clear");
});

test("exact Python (923f375) vs JS numerical parity <= 1e-6 across all 18 scenarios (36 vectors)", () => {
  const out = execFileSync("python3", [PARITY_SCRIPT], {
    encoding: "utf8",
    env: {
      ...process.env,
      OMP_NUM_THREADS: "1",
      OPENBLAS_NUM_THREADS: "1",
      MKL_NUM_THREADS: "1",
      VECLIB_MAXIMUM_THREADS: "1",
    },
  });
  const report = JSON.parse(out.trim());
  assert.equal(report.status, "PASS");
  assert.equal(report.scenarios, 18);
  assert.ok(report.vectors >= 36);
  assert.ok(
    report.max_abs_float_err <= 1e-6,
    `Parity error ${report.max_abs_float_err} > 1e-6 on ${report.max_err_field}`,
  );
  assert.equal(report.flicker_far, "0/20");
  assert.equal(report.contam_far, "0/6");
  assert.equal(report.clean_fvr, "0/10");
});

function cameraHarness(t, width = 160, height = 160) {
  let callback,
    stops = 0,
    tick,
    now = 0;
  const readings = [];
  const track = Object.assign(new EventTarget(), { stop() { stops++; } });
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
    push(nowMs, mediaTimeSec) {
      now = nowMs;
      callback(nowMs, { mediaTime: mediaTimeSec });
    },
    start: () => startCamera(video, { onReading: (r) => readings.push(r) }),
    stopped: () => assert.equal(stops, 1),
  };
}

test("sampleBackgroundStrips fails open cleanly when face fills frame or margins are skin/dark", () => {
  const w = 160,
    h = 160;
  const pixels = new Uint8ClampedArray(w * h * 4);
  // Fill entire frame with skin color -> face fills frame.
  for (let i = 0; i < w * h; i++) {
    pixels[i * 4] = 165;
    pixels[i * 4 + 1] = 122;
    pixels[i * 4 + 2] = 95;
    pixels[i * 4 + 3] = 255;
  }
  const fullFace = sampleBackgroundStrips(pixels, w, h, {
    faceLocked: true,
    faceBox: [0.02, 0.05, 0.96, 0.9],
    rois: [
      [0.35, 0.2, 0.3, 0.12],
      [0.2, 0.5, 0.2, 0.15],
      [0.6, 0.5, 0.2, 0.15],
    ],
  });
  for (const p of Object.values(fullFace.patches)) {
    assert.equal(p.validPixelCount, 0);
  }
  assert.equal(fullFace.rsAllRowsValid, false);
});

test("startCamera accepts clean face with clear background and fails open when background is occluded", async (t) => {
  for (const occluded of [false, true]) {
    const h = cameraHarness(t, 160, 160);
    const cam = await h.start();
    const fps = 30.0;
    const bpm = 78;
    let s = occluded ? 7100 : 7200;
    const rng = () => {
      s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
      return s / 2 ** 32 - 0.5;
    };
    for (let i = 0; i <= 630; i++) {
      const sec = i / fps;
      const pulse = Math.sin((TWO_PI * bpm * sec) / 60);
      const rFace = Math.round(165 + 0.4 * pulse + rng() * 0.6);
      const gFace = Math.round(122 + 2.2 * pulse + rng() * 0.6);
      const bFace = Math.round(95 + 0.3 * pulse + rng() * 0.6);
      for (let y = 0; y < 160; y++) {
        for (let x = 0; x < 160; x++) {
          const idx = (y * 160 + x) * 4;
          const dx = (x - 80) / 36;
          const dy = (y - 78) / 48;
          if (dx * dx + dy * dy <= 1) {
            h.pixels[idx] = rFace;
            h.pixels[idx + 1] = gFace;
            h.pixels[idx + 2] = bFace;
          } else if (occluded) {
            // Dark occluded background (Y=5 < 20) -> must fail open to bg_unavailable
            h.pixels[idx] = 5;
            h.pixels[idx + 1] = 5;
            h.pixels[idx + 2] = 5;
          } else {
            // Clean non-skin desk wall (Y=110)
            h.pixels[idx] = 112;
            h.pixels[idx + 1] = 110;
            h.pixels[idx + 2] = 108;
          }
          h.pixels[idx + 3] = 255;
        }
      }
      // Balanced two-pixel variation inside forehead so loop hash stays unique without biasing mean.
      const v0 = i % 32;
      const v1 = Math.floor(i / 32) % 32;
      const p0 = (44 * 160 + 76) * 4 + 2;
      h.pixels[p0] = Math.min(250, h.pixels[p0] + v0);
      h.pixels[p0 + 4] = Math.max(20, h.pixels[p0 + 4] - v0);
      h.pixels[p0 + 8] = Math.min(250, h.pixels[p0 + 8] + v1);
      h.pixels[p0 + 12] = Math.max(20, h.pixels[p0 + 12] - v1);
      h.push((i * 1000) / fps, sec);
    }
    const ready = h.readings.filter((r) => r.status === "ready" && r.bpm != null);
    assert.ok(ready.length >= 1, `Expected ready readings when occluded=${occluded}`);
    assert.ok(Math.abs(ready.at(-1).bpm - bpm) <= 2);
    assert.equal(
      ready.at(-1).flicker.status,
      occluded ? "bg_unavailable" : "clear",
    );
    assert.equal(ready.at(-1).flicker.vetoed, false);
    cam.stop();
    h.stopped();
  }
});

test("startCamera vetoes rolling-shutter LED PWM flicker on non-skin strips (0% FAR)", async (t) => {
  const h = cameraHarness(t, 160, 160);
  const cam = await h.start();
  const fps = 29.7; // VFR danger band: 120 Hz aliases to 72 BPM
  const fAlias = 72 / 60;
  const fy = 1.0; // Exact 1 cycle/frame: cancels full-column average, proving V1-V4 rescue!
  for (let i = 0; i <= 630; i++) {
    const sec = i / fps;
    for (let y = 0; y < 160; y++) {
      const yNorm = y / 160;
      const stripe = Math.cos(TWO_PI * fAlias * sec + TWO_PI * fy * yNorm);
      // Realistic single-lamp KSF red lag (-80.7 deg, -15.8 dB) + traveling stripes on non-skin wall
      const stripeR = Math.cos(TWO_PI * fAlias * sec + TWO_PI * fy * yNorm - 1.408);
      for (let x = 0; x < 160; x++) {
        const idx = (y * 160 + x) * 4;
        const dx = (x - 80) / 36;
        const dy = (y - 78) / 48;
        if (dx * dx + dy * dy <= 1) {
          h.pixels[idx] = Math.round(165 + 0.25 * stripeR);
          h.pixels[idx + 1] = Math.round(122 + 1.6 * stripe);
          h.pixels[idx + 2] = Math.round(95 + 1.2 * stripe);
        } else {
          const wall = Math.round(115 + 2.2 * stripe);
          h.pixels[idx] = wall;
          h.pixels[idx + 1] = wall;
          h.pixels[idx + 2] = wall;
        }
        h.pixels[idx + 3] = 255;
      }
    }
    const v0 = i % 32;
    const v1 = Math.floor(i / 32) % 32;
    const p0 = (44 * 160 + 76) * 4 + 2;
    h.pixels[p0] = Math.min(250, h.pixels[p0] + v0);
    h.pixels[p0 + 4] = Math.max(20, h.pixels[p0 + 4] - v0);
    h.pixels[p0 + 8] = Math.min(250, h.pixels[p0 + 8] + v1);
    h.pixels[p0 + 12] = Math.max(20, h.pixels[p0 + 12] - v1);
    h.push((i * 1000) / fps, sec);
  }
  assert.ok(h.readings.every((r) => r.bpm === null), "Expected 0% FAR on RS LED flicker");
  const flickerReading = h.readings.find((r) => r.flicker?.vetoed);
  assert.ok(flickerReading, "Expected V1-V4 flicker veto trigger on 1-cycle/frame RS stripes");
  assert.equal(flickerReading.flicker.metadata.vfrDanger, true);
  assert.deepEqual(flickerReading.flicker.triggers, [
    "flicker_bg_peak",
    "flicker_bg_msc",
    "flicker_rs_banding",
  ]);
  cam.stop();
  h.stopped();
});

test("SessionStats maps flicker veto reasons to lighting and preserves strict feedback schema", () => {
  assert.equal(normalizeWithholdCause("flicker_bg_peak"), "lighting");
  assert.equal(normalizeWithholdCause("flicker_bg_msc"), "lighting");
  assert.equal(normalizeWithholdCause("flicker_rs_banding"), "lighting");

  let now = 0;
  const stats = new SessionStats(() => now);
  stats.start("POS");
  now += 5000;
  stats.onReading({
    status: "unreliable",
    reason: "flicker_bg_msc",
    fps: 29.7,
    flicker: {
      status: "vetoed",
      vetoed: true,
      triggers: ["flicker_bg_peak", "flicker_bg_msc"],
      metadata: {
        vfrDanger: true,
        bgValidPatches: ["L1", "R1", "L2", "R2"],
        bgMscAtBpm: 0.91,
        rsBandSnrAtBpm: 42.5,
      },
    },
  });
  now += 3000;
  stats.tick();

  const flk = stats.flickerSnapshot();
  assert.equal(flk.status, "vetoed");
  assert.equal(flk.vetoCount, 1);
  assert.equal(flk.vfrDanger, true);
  assert.equal(flk.bgPatches, 4);
  assert.deepEqual(flk.triggers, ["flicker_bg_peak", "flicker_bg_msc"]);

  const snap = stats.snapshot();
  assert.equal(snap.topWithholdCause, "lighting");
  const payload = summarize(
    [{ source: "webcam", timestampMs: 2000, received: 2000, bpm: 72 }],
    1000,
    9000,
    snap,
  );
  assert.equal(validFeedback(payload), true);
});
