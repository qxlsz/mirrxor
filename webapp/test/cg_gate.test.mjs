import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import {
  CG_THRESHOLDS_CALIBRATED,
  CG_THRESHOLDS_VERBATIM,
  buildCoachingHint,
  detectAwbStep,
  estimateHrAndSnr,
  evaluateCaptureGates,
  gMinusRTrace,
  posTrace,
} from "../public/cg_gate.mjs";
import { evaluateLightingPreflight, startCamera } from "../public/camera.js";
import { SessionStats, normalizeWithholdCause } from "../public/session_stats.mjs";
import { summarize } from "../public/account.mjs";
import { validFeedback } from "../lib/feedback.mjs";

const N = 600;
const FPS = 30.0;

function makeWindow({
  hrBpm = 75.0,
  dc = [120, 100, 90],
  bgDc = [70, 70, 70],
  bvpAmp = 0.004,
  noiseG = 0.0005,
  noiseB = 0.0005,
  scrAmp = 0.0,
  scrBpm = 115.0,
  bgScrGain = 0.85,
  fClip = [0, 0, 0],
  splitStatic = 0.0,
  splitDyn = 0.0,
  slowBgAmp = 0.0,
  awbStepAt = -1,
  n = N,
} = {}) {
  let state = 1337;
  const randn = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const u1 = Math.max(1e-12, state / 4294967296);
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const u2 = state / 4294967296;
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  };
  const fHr = hrBpm / 60;
  const fScr = scrBpm / 60;
  const roisMasked = [];
  for (let r = 0; r < 3; r++) {
    const rr = new Float64Array(n);
    const gg = new Float64Array(n);
    const bb = new Float64Array(n);
    const sMulR =
      r === 1 ? Math.exp(0.5 * splitStatic) : r === 2 ? Math.exp(-0.5 * splitStatic) : 1;
    const sMulB =
      r === 1 ? Math.exp(-0.5 * splitStatic) : r === 2 ? Math.exp(0.5 * splitStatic) : 1;
    for (let t = 0; t < n; t++) {
      const sec = t / FPS;
      const bvp = Math.sin(2 * Math.PI * fHr * sec);
      const m1 = scrAmp * Math.sin(2 * Math.PI * fScr * sec);
      const m2 = 0.55 * scrAmp * Math.cos(2 * Math.PI * fScr * sec + 0.3);
      const sd = r === 1 ? splitDyn * Math.sin(2 * Math.PI * fScr * sec) : 0;
      const stepR = awbStepAt >= 0 && t >= awbStepAt ? 1.06 : 1.0;
      rr[t] = Math.min(
        255,
        Math.max(
          1,
          dc[0] *
            sMulR *
            stepR *
            (1 - 0.35 * bvpAmp * bvp + randn() * noiseG) *
            (1 - 0.25 * m1 + 0.55 * m2 + sd),
        ),
      );
      gg[t] = Math.min(
        255,
        Math.max(
          1,
          dc[1] *
            (1 - bvpAmp * bvp + randn() * noiseG) *
            (1 + 0.65 * m1 - 0.1 * m2),
        ),
      );
      bb[t] = Math.min(
        255,
        Math.max(
          1,
          dc[2] *
            sMulB *
            (1 - 0.5 * bvpAmp * bvp + randn() * noiseB) *
            (1 - 0.4 * m1 - 0.45 * m2 - sd),
        ),
      );
    }
    roisMasked.push([rr, gg, bb]);
  }
  const bgPatches = [];
  for (let k = 0; k < 2; k++) {
    const br = new Float64Array(n);
    const bg = new Float64Array(n);
    const bb = new Float64Array(n);
    for (let t = 0; t < n; t++) {
      const sec = t / FPS;
      const m1 = scrAmp * bgScrGain * Math.sin(2 * Math.PI * fScr * sec);
      const m2 =
        0.55 * scrAmp * bgScrGain * Math.cos(2 * Math.PI * fScr * sec + 0.3);
      const slow = slowBgAmp * Math.sin(2 * Math.PI * 0.18 * sec);
      br[t] = Math.min(
        255,
        Math.max(1, bgDc[0] * (1 - 0.25 * m1 + 0.55 * m2 + slow + randn() * 0.0003)),
      );
      bg[t] = Math.min(
        255,
        Math.max(1, bgDc[1] * (1 + 0.65 * m1 - 0.1 * m2 - 0.3 * slow + randn() * 0.0003)),
      );
      bb[t] = Math.min(
        255,
        Math.max(1, bgDc[2] * (1 - 0.4 * m1 - 0.45 * m2 - 0.5 * slow + randn() * 0.0003)),
      );
    }
    bgPatches.push([br, bg, bb]);
  }
  return { roisMasked, bgPatches, fClip, fps: FPS };
}

test("webapp/public/cg_gate.mjs is < 16 KiB, zero-dependency pure ESM with frozen calibrated thresholds", () => {
  const path = fileURLToPath(new URL("../public/cg_gate.mjs", import.meta.url));
  const src = fs.readFileSync(path, "utf8");
  const bytes = Buffer.byteLength(src, "utf8");
  assert.ok(bytes < 16384, `Expected cg_gate.mjs < 16384 B, got ${bytes} B`);
  assert.equal(/\bimport\s+/.test(src), false, "cg_gate.mjs must have zero imports");
  assert.equal(/\brequire\s*\(/.test(src), false, "cg_gate.mjs must not call require()");
  assert.ok(Object.isFrozen(CG_THRESHOLDS_CALIBRATED));
  assert.ok(Object.isFrozen(CG_THRESHOLDS_VERBATIM));
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg1HardY, 26);
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg1JointSigmaHfG, 0.0028);
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg6FaceLumaFloor, 28);
  assert.equal(CG_THRESHOLDS_VERBATIM.cg1HardY, 45);
});

test("Dark-skin fairness: well-lit FST V-VI accepted by calibrated CG1 and browser preflight (rejected by verbatim CG1)", () => {
  // Well-lit Fitzpatrick V-VI (Y ~ 39.5, low HF sensor noise)
  const fst6Clean = makeWindow({
    dc: [50, 38, 28],
    bgDc: [40, 40, 40],
    noiseG: 0.0006,
    noiseB: 0.0007,
  });
  const cal = evaluateCaptureGates(fst6Clean, { policy: "calibrated" });
  const verb = evaluateCaptureGates(fst6Clean, { policy: "verbatim" });
  assert.equal(cal.accepted, true);
  assert.equal(cal.gates.cg1.pass, true);
  assert.equal(cal.coachingHint.severity, "ok");
  assert.equal(verb.accepted, false, "Verbatim uncalibrated CG1 falsely rejects well-lit FST V-VI");
  assert.ok(verb.reasons.includes("low_light"));

  const preflight = evaluateLightingPreflight({
    rois: fst6Clean.roisMasked,
    bgPatches: fst6Clean.bgPatches,
    fClip: fst6Clean.fClip,
    fps: 30,
    bgVisible: true,
  });
  assert.equal(preflight.policy, "calibrated");
  assert.equal(preflight.accepted, true);
  assert.equal(preflight.severity, "ok");
  assert.equal(preflight.bgVisible, true);

  // Truly dark + high-ISO noisy window IS still blocked by calibrated joint CG1
  const noisyDark = makeWindow({
    dc: [42, 34, 22],
    bgDc: [15, 15, 15],
    noiseG: 0.005,
    noiseB: 0.006,
  });
  const calNoisy = evaluateCaptureGates(noisyDark, { policy: "calibrated" });
  assert.equal(calNoisy.accepted, false);
  assert.ok(calNoisy.reasons.includes("low_light"));

  // Below hard floor is blocked regardless of noise
  const pitchDark = makeWindow({ dc: [22, 18, 8], bgDc: [10, 10, 10], noiseG: 0.0004 });
  const calPitch = evaluateCaptureGates(pitchDark, { policy: "calibrated" });
  assert.equal(calPitch.accepted, false);
  assert.ok(calPitch.reasons.includes("low_light"));
});

test("CG4 catches 0.5% and 1.0% dark-room chromatic screen-glow swings while ignoring slow out-of-band drift", () => {
  for (const amp of [0.005, 0.01]) {
    const glow = makeWindow({
      dc: [95, 80, 72],
      bgDc: [15, 15, 15],
      scrAmp: amp,
      scrBpm: 120,
    });
    const res = evaluateLightingPreflight({
      rois: glow.roisMasked,
      bgPatches: glow.bgPatches,
      fClip: glow.fClip,
      fps: 30,
      bgVisible: true,
    });
    assert.equal(res.accepted, false, `Expected ${amp * 100}% screen glow rejected`);
    assert.ok(res.reasons.includes("monitor_glow"));
    assert.equal(res.severity, "block");
    assert.equal(res.headline, "Screen flicker");
  }

  const slowDrift = makeWindow({ slowBgAmp: 0.025 });
  const resSlow = evaluateLightingPreflight({
    rois: slowDrift.roisMasked,
    bgPatches: slowDrift.bgPatches,
    fClip: slowDrift.fClip,
    fps: 30,
    bgVisible: true,
  });
  assert.equal(resSlow.accepted, true);
  assert.equal(resSlow.reasons.length, 0);
});

test("Fail-open safety when background strip is not visible (close-up dark-skin never starved)", () => {
  const fst6CloseUp = makeWindow({
    dc: [52, 40, 30],
    bgDc: [52, 40, 30],
    noiseG: 0.0005,
    noiseB: 0.0006,
  });
  // Simulate occluded margins carrying cardiac-band screen/skin energy
  const occludedBg = [fst6CloseUp.roisMasked[1], fst6CloseUp.roisMasked[2]];
  const resOccluded = evaluateLightingPreflight({
    rois: fst6CloseUp.roisMasked,
    bgPatches: occludedBg,
    fClip: [0, 0, 0],
    fps: 30,
    bgVisible: false,
  });
  assert.equal(resOccluded.policy, "calibrated");
  assert.equal(resOccluded.bgVisible, false);
  assert.equal(resOccluded.invalidInput, false);
  assert.equal(resOccluded.accepted, true);
  assert.deepEqual(resOccluded.reasons, []);
  assert.equal(resOccluded.severity, "ok");

  // Missing bgPatches also fails open cleanly
  const resMissingBg = evaluateLightingPreflight({
    rois: fst6CloseUp.roisMasked,
    bgPatches: null,
    fClip: [0, 0, 0],
    fps: 30,
    bgVisible: true,
  });
  assert.equal(resMissingBg.bgVisible, false);
  assert.equal(resMissingBg.invalidInput, false);
  assert.equal(resMissingBg.accepted, true);
});

test("CG2 specular glare, CG3 Tier 1/2 spectral tilt, CG5 split gradient, CG6 dark-room advisory, and AWB step", () => {
  // CG2 forehead glare drop vs 2-ROI abstain
  const fhGlare = makeWindow({ fClip: [0.4, 0.02, 0.02] });
  const rFh = evaluateCaptureGates(fhGlare);
  assert.equal(rFh.accepted, true);
  assert.equal(rFh.droppedForehead, true);
  assert.equal(rFh.coachingHint.severity, "warn");

  const multiGlare = makeWindow({ fClip: [0.25, 0.25, 0.02] });
  const rMulti = evaluateCaptureGates(multiGlare);
  assert.equal(rMulti.accepted, false);
  assert.ok(rMulti.reasons.includes("specular_clip"));

  // CG3 Tier 1 warm light vs Tier 2 extreme red
  const warm = makeWindow({ dc: [185, 100, 48], noiseB: 0.002 });
  const rWarm = evaluateCaptureGates(warm);
  assert.equal(rWarm.accepted, true);
  assert.equal(rWarm.adaptiveMode, "cg3_tier1_pos_plus_gr");
  assert.ok(rWarm.uxAdvisories.includes("pause_night_shift"));

  const extremeRed = makeWindow({ dc: [250, 90, 25] });
  assert.ok(evaluateCaptureGates(extremeRed).reasons.includes("spectral_tilt"));

  // CG5 split-screen lighting
  const split = makeWindow({ splitStatic: 0.3, splitDyn: 0.006 });
  assert.ok(evaluateCaptureGates(split).reasons.includes("spatial_lighting_gradient"));

  // CG6 dark-room static front-lit face advisory (advisory-only, still accepted)
  const darkRoom = makeWindow({ dc: [95, 78, 65], bgDc: [12, 12, 12] });
  const rDark = evaluateCaptureGates(darkRoom);
  assert.equal(rDark.accepted, true);
  assert.equal(rDark.gates.cg6.frontLitDark, true);
  assert.ok(rDark.uxAdvisories.includes("recommend_light_theme"));
  assert.equal(rDark.coachingHint.severity, "info");

  // AWB step detection
  const awb = makeWindow({ awbStepAt: 300 });
  assert.equal(detectAwbStep(awb.roisMasked), true);
  assert.ok(evaluateCaptureGates(awb).reasons.includes("awb_step"));

  // DSP primitives sanity
  const clean = makeWindow({ hrBpm: 80, noiseG: 0.0002, noiseB: 0.0002 });
  const [r, g, b] = clean.roisMasked[0];
  const est = estimateHrAndSnr(posTrace(r, g, b), gMinusRTrace(r, g), 30);
  assert.ok(Math.abs(est.bpm - 80) < 0.6);
  const hint = buildCoachingHint({ accepted: false, reasons: ["monitor_glow"] });
  assert.equal(hint.severity, "block");
});

test("Adversarial NaN/Inf/short inputs fail closed without throwing and clipped 0/255 channels remain finite", () => {
  const badCases = [
    null,
    undefined,
    {},
    { rois: [], bgPatches: [] },
    {
      rois: [
        [[], [], []],
        [[], [], []],
        [[], [], []],
      ],
      bgPatches: [
        [[], [], []],
        [[], [], []],
      ],
    },
    (() => {
      const w = makeWindow({ n: 20 });
      return { rois: w.roisMasked, bgPatches: w.bgPatches };
    })(),
    (() => {
      const w = makeWindow();
      w.roisMasked[0][0][10] = Number.NaN;
      return { rois: w.roisMasked, bgPatches: w.bgPatches };
    })(),
    (() => {
      const w = makeWindow();
      w.roisMasked[1][2][50] = Number.POSITIVE_INFINITY;
      return { rois: w.roisMasked, bgPatches: w.bgPatches };
    })(),
    (() => {
      const w = makeWindow();
      w.bgPatches[0][1][100] = Number.NEGATIVE_INFINITY;
      return { rois: w.roisMasked, bgPatches: w.bgPatches };
    })(),
    (() => {
      const w = makeWindow();
      return { rois: w.roisMasked, bgPatches: w.bgPatches, fClip: [Number.NaN, 0, 0] };
    })(),
    (() => {
      const w = makeWindow();
      return { rois: w.roisMasked, bgPatches: w.bgPatches, fps: 0 };
    })(),
  ];
  for (const bc of badCases) {
    const res = evaluateLightingPreflight(bc ?? undefined);
    assert.equal(res.accepted, false);
    assert.equal(res.invalidInput, true);
    assert.deepEqual(res.reasons, ["invalid_input"]);
    assert.equal(res.severity, "block");
  }

  // Clipped 0 and 255 channels run cleanly with finite observables
  const zeros = makeWindow({ dc: [0, 0, 0], bgDc: [0, 0, 0] });
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) zeros.roisMasked[r][c].fill(0);
  for (let k = 0; k < 2; k++) for (let c = 0; c < 3; c++) zeros.bgPatches[k][c].fill(0);
  const r0 = evaluateLightingPreflight({
    rois: zeros.roisMasked,
    bgPatches: zeros.bgPatches,
    fClip: [0, 0, 0],
    bgVisible: true,
  });
  assert.equal(r0.invalidInput, false);
  assert.equal(r0.accepted, false);
  assert.ok(r0.reasons.includes("low_light"));
  assert.ok(Number.isFinite(r0.yFace));

  const max255 = makeWindow();
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) max255.roisMasked[r][c].fill(255);
  const r255 = evaluateLightingPreflight({
    rois: max255.roisMasked,
    bgPatches: max255.bgPatches,
    fClip: [1, 1, 1],
    bgVisible: true,
  });
  assert.equal(r255.invalidInput, false);
  assert.ok(r255.reasons.includes("specular_clip"));
  assert.ok(Number.isFinite(r255.yFace));
});

test("SessionStats and validFeedback accept calibrated CG telemetry and reject verbatim/invalid CG fields", () => {
  let now = 0;
  const stats = new SessionStats(() => now);
  stats.start("POS");
  now += 2000;
  stats.onReading({
    status: "ready",
    bpm: 74,
    snrDb: 10.5,
    fps: 30,
    lighting: {
      policy: "calibrated",
      accepted: true,
      bgVisible: true,
      severity: "ok",
      headline: "Lighting good",
      message: "Steady lighting for sensing.",
      reasons: [],
      advisories: [],
      adaptiveMode: "standard_pos",
    },
  });
  now += 1000;
  stats.onReading({
    status: "ready",
    bpm: 75,
    snrDb: 9.2,
    fps: 30,
    lighting: {
      policy: "calibrated",
      accepted: false,
      bgVisible: true,
      severity: "block",
      headline: "Screen flicker",
      message: "Pause video/scroll; stay static.",
      reasons: ["monitor_glow"],
      advisories: ["recommend_light_theme", "keep_screen_static"],
      adaptiveMode: "standard_pos",
    },
  });

  const snap = stats.snapshot();
  assert.equal(snap.cgPolicy, "calibrated");
  assert.equal(snap.cgStatus, "block");
  assert.equal(snap.cgReason, "monitor_glow");
  assert.equal(snap.cgBgVisible, true);
  assert.equal(snap.cgWindows, 2);
  assert.equal(snap.cgFlaggedWindows, 1);
  assert.equal(snap.cgGlowWindows, 1);
  assert.equal(normalizeWithholdCause("monitor_glow"), "lighting");
  assert.equal(normalizeWithholdCause("low_light"), "lighting");

  const rows = [
    { source: "webcam", timestampMs: 2000, received: 2000, bpm: 75 },
    { source: "watch", timestampMs: 2200, received: 2200, bpm: 74 },
  ];
  const payload = summarize(rows, 1000, 5000, snap);
  assert.equal(validFeedback(payload), true);
  assert.equal(
    validFeedback({ ...payload, stats: { ...snap, cgPolicy: "verbatim" } }),
    false,
  );
  assert.equal(
    validFeedback({ ...payload, stats: { ...snap, cgStatus: "bogus" } }),
    false,
  );
});

test("startCamera attaches calibrated lighting preflight on well-lit FST V-VI oval without starving BPM", async (t) => {
  let callback, tick, now = 0;
  const readings = [];
  const track = Object.assign(new EventTarget(), { stop() {} });
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] };
  const video = {
    videoWidth: 160,
    videoHeight: 160,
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
  const pixels = new Uint8ClampedArray(160 * 160 * 4);
  const ctx = { drawImage() {}, getImageData: () => ({ data: pixels }) };
  const globals = {
    navigator: { mediaDevices: { async getUserMedia() { return stream; } } },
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

  const cam = await startCamera(video, { onReading: (r) => readings.push(r) });
  // Well-lit FST V-VI face (R~56, G~40, B~30 -> Y ~ 43.6 < verbatim 45, >= calibrated 26)
  // in a steady neutral room (bg = 48) with 84 BPM pulse (sub-pixel dithered across ROI).
  let s = 7777;
  const rng = () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296 - 0.5;
  };
  for (let i = 0; i <= 525; i++) {
    now = i * 40;
    const pulse = Math.sin((2 * Math.PI * 84 * (i / 25)) / 60);
    const rMean = 56 + 0.08 * pulse;
    const gMean = 40 + 0.28 * pulse;
    const bMean = 30 + 0.06 * pulse;
    for (let y = 0; y < 160; y++) {
      for (let x = 0; x < 160; x++) {
        const idx = (y * 160 + x) * 4;
        const dx = (x - 80) / 36;
        const dy = (y - 78) / 48;
        if (dx * dx + dy * dy <= 1) {
          pixels[idx] = Math.round(rMean + rng() * 1.4);
          pixels[idx + 1] = Math.round(gMean + rng() * 1.4);
          pixels[idx + 2] = Math.round(bMean + rng() * 1.4);
        } else {
          pixels[idx] = 48;
          pixels[idx + 1] = 48;
          pixels[idx + 2] = 48;
        }
        pixels[idx + 3] = 255;
      }
    }
    callback(now, { mediaTime: i / 25 });
  }
  cam.stop();

  const ready = readings.filter((r) => r.status === "ready" && r.bpm != null);
  assert.ok(ready.length >= 1, "Expected well-lit FST V-VI oval to produce ready BPM readings");
  const last = ready.at(-1);
  assert.ok(Math.abs(last.bpm - 84) <= 2, `Expected ~84 BPM, got ${last.bpm}`);
  assert.ok(last.lighting, "Expected calibrated lighting preflight attached to reading");
  assert.equal(last.lighting.policy, "calibrated");
  assert.equal(last.lighting.accepted, true);
  assert.equal(last.lighting.severity, "ok");
  assert.equal(last.lighting.bgVisible, true);
});

test("Single-threaded calibrated preflight median latency < 0.5 ms per 20 s window", () => {
  const wd = makeWindow({ hrBpm: 74.0 });
  for (let i = 0; i < 40; i++) {
    evaluateLightingPreflight({
      rois: wd.roisMasked,
      bgPatches: wd.bgPatches,
      fClip: wd.fClip,
      fps: 30,
      bgVisible: true,
    });
  }
  const times = [];
  for (let i = 0; i < 120; i++) {
    const t0 = performance.now();
    evaluateLightingPreflight({
      rois: wd.roisMasked,
      bgPatches: wd.bgPatches,
      fClip: wd.fClip,
      fps: 30,
      bgVisible: true,
    });
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const p50 = times[Math.floor(times.length * 0.5)];
  assert.ok(p50 < 0.5, `Expected p50 < 0.5 ms, got ${p50.toFixed(4)} ms`);
});
