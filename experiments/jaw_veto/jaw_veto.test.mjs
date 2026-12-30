import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  BPM_MAX,
  BPM_MIN,
  BPM_SEARCH_HI,
  BPM_SEARCH_LO,
  CHEEK_ROIS,
  CHEW_BPM_HI,
  CHEW_BPM_LO,
  FPS,
  HALF_FRAMES,
  KIN_BPM_HI,
  KIN_BPM_LO,
  N_DFT,
  POLICIES,
  POS_WIN,
  ROI_NAMES,
  UPPER_ROIS,
  WINDOW_FRAMES,
  computeMouthAspectRatio,
  dft1Bpm600,
  evaluatePolicy,
  evaluatePrecomputed,
  mapToWebappMode,
  normalizeJawDistance,
  posTrace,
  power1Bpm300,
  precomputeWindow,
} from "./jaw_veto.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MJS_PATH = path.join(__dirname, "jaw_veto.mjs");

function makePrng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (1664525 * s + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

function synthBvpWindow({ bpm = 76, seed = 1, s0 = [165, 128, 102], cheekArtFn = null, fhArtFn = null } = {}) {
  const rand = makePrng(seed);
  const f = bpm / 60;
  const twoPi = 2 * Math.PI;
  const makeRoi = (amp, sigma, artFn) => {
    const out = new Array(WINDOW_FRAMES);
    for (let i = 0; i < WINDOW_FRAMES; i++) {
      const t = i / FPS;
      const bvp = amp * (Math.sin(twoPi * f * t + 0.3) + 0.28 * Math.sin(2 * twoPi * f * t + 0.65));
      const amb = 0.0028 * Math.sin(twoPi * 0.22 * t + 0.5);
      const art = artFn ? artFn(i, t) : 0;
      const g = 1 + amb;
      const nR = (rand() - 0.5) * 2 * sigma;
      const nG = (rand() - 0.5) * 2 * sigma;
      const nB = (rand() - 0.5) * 2 * sigma;
      out[i] = [
        Math.max(1, Math.min(255, s0[0] * (g + bvp * 0.33 - art * 0.38) + nR)),
        Math.max(1, Math.min(255, s0[1] * (g + bvp * 0.77 + art * 0.72) + nG)),
        Math.max(1, Math.min(255, s0[2] * (g + bvp * 0.54 + art * 0.20) + nB)),
      ];
    }
    return out;
  };
  const rois = {
    glabella: makeRoi(0.0035, 0.2, fhArtFn),
    medial_forehead: makeRoi(0.0034, 0.2, fhArtFn),
    left_malar: makeRoi(0.0045, 0.14, cheekArtFn),
    right_malar: makeRoi(0.0045, 0.14, cheekArtFn),
  };
  const jitter = (base, mag) => Array.from({ length: WINDOW_FRAMES }, () => base + (rand() - 0.5) * 2 * mag);
  const kin = {
    d_jaw: jitter(1.85, 0.004),
    mar: jitter(0.04, 0.004),
    lip_strain: jitter(0.0, 0.004),
    brow_height: jitter(0.32, 0.003),
    yaw_deg: jitter(0.0, 0.35),
    pitch_deg: jitter(0.0, 0.35),
    forehead_skin_frac: Array.from({ length: WINDOW_FRAMES }, () => 0.95),
    cheek_skin_frac: Array.from({ length: WINDOW_FRAMES }, () => 0.95),
  };
  return { rois, kin };
}

function naivePosReference(rgb, win = POS_WIN) {
  const n = rgb.length;
  const out = new Float64Array(n);
  for (let t = 0; t <= n - win; t++) {
    let mr = 0, mg = 0, mb = 0;
    for (let i = 0; i < win; i++) {
      mr += rgb[t + i][0]; mg += rgb[t + i][1]; mb += rgb[t + i][2];
    }
    mr = Math.max(mr / win, 1);
    mg = Math.max(mg / win, 1);
    mb = Math.max(mb / win, 1);
    const s = new Float64Array(win);
    const d = new Float64Array(win);
    let ms = 0, md = 0;
    for (let i = 0; i < win; i++) {
      const p = rgb[t + i];
      s[i] = p[1] / mg - p[2] / mb;
      d[i] = p[1] / mg + p[2] / mb - (2 * p[0]) / mr;
      ms += s[i]; md += d[i];
    }
    ms /= win; md /= win;
    let vs = 0, vd = 0;
    for (let i = 0; i < win; i++) {
      vs += (s[i] - ms) ** 2;
      vd += (d[i] - md) ** 2;
    }
    const alpha = Math.sqrt(vs / win) / Math.max(Math.sqrt(vd / win), 1e-9);
    let mp = 0;
    const p = new Float64Array(win);
    for (let i = 0; i < win; i++) {
      p[i] = s[i] + alpha * d[i];
      mp += p[i];
    }
    mp /= win;
    for (let i = 0; i < win; i++) out[t + i] += p[i] - mp;
  }
  for (let i = 0; i < n; i++) out[i] /= win;
  return out;
}

test("static browser-purity, microphone-free hygiene, bundle size < 15 KB, and locked exports", () => {
  const bytes = fs.statSync(MJS_PATH).size;
  assert.ok(bytes < 15000, `Expected jaw_veto.mjs < 15000 bytes, got ${bytes}`);
  const src = fs.readFileSync(MJS_PATH, "utf8");
  for (const tok of [
    "node:", "require(", "process.", "AudioContext", "webkitAudioContext",
    "getUserMedia", "MediaDevices", "MediaRecorder", "audioWorklet",
  ]) {
    assert.ok(!src.includes(tok), `Forbidden token ${tok} found in jaw_veto.mjs`);
  }
  assert.equal(FPS, 30);
  assert.equal(WINDOW_FRAMES, 600);
  assert.equal(HALF_FRAMES, 300);
  assert.equal(N_DFT, 1800);
  assert.equal(POS_WIN, 48);
  assert.equal(BPM_MIN, 42);
  assert.equal(BPM_MAX, 180);
  assert.equal(BPM_SEARCH_LO, 30);
  assert.equal(BPM_SEARCH_HI, 210);
  assert.equal(KIN_BPM_LO, 38);
  assert.equal(KIN_BPM_HI, 184);
  assert.equal(CHEW_BPM_LO, 51);
  assert.equal(CHEW_BPM_HI, 138);
  assert.deepEqual(ROI_NAMES, ["glabella", "medial_forehead", "left_malar", "right_malar"]);
  assert.deepEqual(UPPER_ROIS, ["glabella", "medial_forehead"]);
  assert.deepEqual(CHEEK_ROIS, ["left_malar", "right_malar"]);
  assert.deepEqual(POLICIES, [
    "legacy_3roi_pos", "always_forehead_only", "jaw_veto_only",
    "unguarded_forehead_fallback", "p0_p1_guarded",
  ]);
});

test("O(N) posTrace matches naive O(N*L) reference to < 1e-10 and cancels pure specular modulation", () => {
  const { rois } = synthBvpWindow({ bpm: 78, seed: 11 });
  const fast = posTrace(rois.left_malar);
  const ref = naivePosReference(rois.left_malar);
  assert.equal(fast.length, ref.length);
  let maxDiff = 0;
  for (let i = 0; i < fast.length; i++) maxDiff = Math.max(maxDiff, Math.abs(fast[i] - ref[i]));
  assert.ok(maxDiff < 1e-10, `posTrace diverged from naive reference: ${maxDiff}`);

  // Pure specular modulation along S0 at 96 BPM with BVP at 72 BPM
  const s0 = [160, 125, 100];
  const rgb = Array.from({ length: WINDOW_FRAMES }, (_, i) => {
    const t = i / FPS;
    const spec = 1 + 0.08 * Math.sin(2 * Math.PI * (96 / 60) * t);
    const bvp = 0.005 * Math.sin(2 * Math.PI * (72 / 60) * t);
    return [s0[0] * (spec + bvp * 0.33), s0[1] * (spec + bvp * 0.77), s0[2] * (spec + bvp * 0.54)];
  });
  const tr = posTrace(rgb);
  const { power } = dft1Bpm600(tr, 42, 180, false);
  let peak = 42;
  for (let b = 43; b <= 180; b++) if (power[b] > power[peak]) peak = b;
  assert.ok(Math.abs(peak - 72) <= 1, `Expected peak near 72 BPM, got ${peak}`);
});

test("dft1Bpm600 and power1Bpm300 recover exact 1 BPM sinusoid peaks", () => {
  const target = 83;
  const sig = Array.from({ length: WINDOW_FRAMES }, (_, i) =>
    Math.sin(2 * Math.PI * (target / 60) * (i / FPS) + 0.4) + 0.01 * i
  );
  const { power } = dft1Bpm600(sig, 42, 180, true);
  let peak = 42;
  for (let b = 43; b <= 180; b++) if (power[b] > power[peak]) peak = b;
  assert.equal(peak, target);

  const halfSig = Array.from({ length: HALF_FRAMES }, (_, i) =>
    Math.sin(2 * Math.PI * (97 / 60) * (i / FPS))
  );
  const hp = power1Bpm300(halfSig);
  let hPeak = 42;
  for (let b = 43; b <= 180; b++) if (hp[b] > hp[hPeak]) hPeak = b;
  assert.equal(hPeak, 97);
});

test("mapToWebappMode and fail-closed landmark helpers (zero IOD, NaN, missing points)", () => {
  assert.equal(mapToWebappMode("full_4roi"), "normal_3roi");
  assert.equal(mapToWebappMode("legacy_3roi"), "normal_3roi");
  assert.equal(mapToWebappMode("upper_forehead_fallback"), "forehead_fallback");
  assert.equal(mapToWebappMode("vetoed"), "abstain");
  assert.equal(mapToWebappMode("unknown_mode"), "abstain");

  const valid = normalizeJawDistance({ x: 0.5, y: 0.87 }, { x: 0.5, y: 0.5 }, { x: 0.4, y: 0.5 }, { x: 0.6, y: 0.5 });
  assert.ok(Math.abs(valid - 1.85) < 1e-12);
  assert.ok(Number.isNaN(normalizeJawDistance({ x: 0.5, y: 0.8 }, { x: 0.5, y: 0.5 }, { x: 0.4, y: 0.5 }, { x: 0.4, y: 0.5 })));
  assert.ok(Number.isNaN(normalizeJawDistance({ x: NaN, y: 0.8 }, { x: 0.5, y: 0.5 }, { x: 0.4, y: 0.5 }, { x: 0.6, y: 0.5 })));
  assert.ok(Number.isNaN(normalizeJawDistance(null, { x: 0.5, y: 0.5 }, { x: 0.4, y: 0.5 }, { x: 0.6, y: 0.5 })));

  const marOk = computeMouthAspectRatio({ x: 0.5, y: 0.6 }, { x: 0.5, y: 0.64 }, { x: 0.4, y: 0.62 }, { x: 0.6, y: 0.62 });
  assert.ok(Math.abs(marOk - 0.2) < 1e-12);
  assert.ok(Number.isNaN(computeMouthAspectRatio({ x: 0.5, y: 0.6 }, { x: 0.5, y: 0.64 }, { x: 0.5, y: 0.62 }, { x: 0.5, y: 0.62 })));

  // Feeding zero-IOD NaN jaw distance into evaluatePolicy fails closed
  const { rois, kin } = synthBvpWindow({ bpm: 74, seed: 2 });
  kin.d_jaw[10] = normalizeJawDistance({ x: 0.5, y: 0.8 }, { x: 0.5, y: 0.4 }, { x: 0.45, y: 0.4 }, { x: 0.45, y: 0.4 });
  const res = evaluatePolicy(rois, kin, "p0_p1_guarded");
  assert.equal(res.accepted, false);
  assert.equal(res.mode, "vetoed");
  assert.equal(res.webappMode, "abstain");
  assert.deepEqual(res.reasons, ["invalid_input"]);
});

test("quiet rest stays normal_3roi (full_4roi) and casual speech switches to forehead_fallback", () => {
  const rest = synthBvpWindow({ bpm: 75, seed: 3 });
  const rRest = evaluatePolicy(rest.rois, rest.kin, "p0_p1_guarded");
  assert.equal(rRest.accepted, true);
  assert.equal(rRest.mode, "full_4roi");
  assert.equal(rRest.webappMode, "normal_3roi");
  assert.ok(Math.abs(rRest.bpm - 75) <= 1);

  const speech = synthBvpWindow({
    bpm: 82,
    seed: 4,
    cheekArtFn: (_, t) => 0.014 * Math.sin(2 * Math.PI * (112 / 60) * t),
  });
  // Broadband high-frequency syllabic speech (3.2-5.4 Hz, non-rhythmic in cardiac band)
  for (let i = 0; i < WINDOW_FRAMES; i++) {
    const t = i / FPS;
    const syll = 0.04 * Math.sin(2 * Math.PI * 3.4 * t) + 0.03 * Math.sin(2 * Math.PI * 4.7 * t);
    speech.kin.d_jaw[i] += syll;
    speech.kin.mar[i] += 1.4 * syll;
  }
  const rSp = evaluatePolicy(speech.rois, speech.kin, "p0_p1_guarded");
  assert.equal(rSp.accepted, true);
  assert.equal(rSp.mode, "upper_forehead_fallback");
  assert.equal(rSp.webappMode, "forehead_fallback");
  assert.ok(Math.abs(rSp.bpm - 82) <= 1);
});

test("Po et al. 0.94-2.17 Hz chewing sweep, harmonic collisions, brow furrow, and missing cheek traces", () => {
  for (const fHz of [0.94, 1.35, 1.80, 2.17]) {
    const w = synthBvpWindow({
      bpm: 70,
      seed: 5,
      cheekArtFn: (_, t) => 0.016 * Math.sin(2 * Math.PI * fHz * t),
      fhArtFn: (_, t) => 0.010 * Math.sin(2 * Math.PI * fHz * t),
    });
    for (let i = 0; i < WINDOW_FRAMES; i++) {
      const wave = Math.sin(2 * Math.PI * fHz * (i / FPS));
      w.kin.d_jaw[i] += 0.045 * wave;
      w.kin.mar[i] += 0.040 * wave;
    }
    const res = evaluatePolicy(w.rois, w.kin, "p0_p1_guarded");
    assert.equal(res.accepted, false);
    assert.equal(res.webappMode, "abstain");
    assert.ok(res.reasons.includes("active_chewing"), `Expected active_chewing at ${fHz} Hz, got ${res.reasons}`);
  }

  // Simultaneous brow furrow + casual speech -> brow_furrow_motion
  const bf = synthBvpWindow({ bpm: 78, seed: 6 });
  for (let i = 0; i < WINDOW_FRAMES; i++) {
    const t = i / FPS;
    bf.kin.d_jaw[i] += 0.04 * Math.sin(2 * Math.PI * 3.8 * t);
    bf.kin.brow_height[i] += 0.035 * Math.sin(2 * Math.PI * 1.4 * t);
  }
  const rBf = evaluatePolicy(bf.rois, bf.kin, "p0_p1_guarded");
  assert.equal(rBf.accepted, false);
  assert.ok(rBf.reasons.includes("brow_furrow_motion"));

  // Missing cheek trace fails closed; occluded cheek skin_frac=0 falls back cleanly
  const miss = synthBvpWindow({ bpm: 74, seed: 7 });
  const rMiss = evaluatePolicy({ ...miss.rois, left_malar: null }, miss.kin, "p0_p1_guarded");
  assert.equal(rMiss.accepted, false);
  assert.deepEqual(rMiss.reasons, ["invalid_input"]);

  const occ = synthBvpWindow({ bpm: 74, seed: 8 });
  occ.rois.left_malar = Array.from({ length: WINDOW_FRAMES }, () => [120, 100, 85]);
  occ.rois.right_malar = Array.from({ length: WINDOW_FRAMES }, () => [120, 100, 85]);
  occ.kin.cheek_skin_frac = Array.from({ length: WINDOW_FRAMES }, () => 0.0);
  const rOcc = evaluatePolicy(occ.rois, occ.kin, "p0_p1_guarded");
  assert.equal(rOcc.accepted, true);
  assert.equal(rOcc.mode, "upper_forehead_fallback");
  assert.equal(rOcc.webappMode, "forehead_fallback");
  assert.ok(Math.abs(rOcc.bpm - 74) <= 1);

  assert.throws(() => evaluatePrecomputed(precomputeWindow(occ.rois, occ.kin), "bogus_policy"), RangeError);
});

test("single-threaded median evaluation latency < 0.5 ms per 20 s window", () => {
  const windows = Array.from({ length: 60 }, (_, idx) => synthBvpWindow({ bpm: 64 + (idx % 40), seed: 100 + idx }));
  for (let w = 0; w < 2; w++) {
    for (const win of windows) evaluatePolicy(win.rois, win.kin, "p0_p1_guarded");
  }
  const times = [];
  for (const win of windows) {
    const t0 = performance.now();
    evaluatePolicy(win.rois, win.kin, "p0_p1_guarded");
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const medianMs = times[times.length >> 1];
  assert.ok(medianMs < 0.5, `Expected median latency < 0.5 ms, got ${medianMs.toFixed(4)} ms`);
});
