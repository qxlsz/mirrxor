/**
 * Unit & browser-purity tests for experiments/shared_noise_guard/d8_guard.mjs.
 * Run single-threaded: node --test --test-concurrency=1 experiments/shared_noise_guard/d8_guard.test.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  D8_CONSTANTS,
  D8_THRESHOLDS,
  D8_VERSION,
  evaluateD8,
  extractD8Evidence,
  runD8Guard,
} from "./d8_guard.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MODULE_PATH = path.join(HERE, "d8_guard.mjs");

function makeRng(seed) {
  let a = seed >>> 0;
  const next = () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const gauss = (sigma = 1.0) => {
    const u1 = Math.max(next(), 1e-12);
    const u2 = next();
    return Math.sqrt(-2.0 * Math.log(u1)) * Math.cos(2.0 * Math.PI * u2) * sigma;
  };
  return { next, gauss };
}

function makeCleanPulse({ bpm = 78.0, fs = 30.0, slope = 0.0, mod = 0.004, seed = 101, deadRoi = -1, h2 = 0.22 } = {}) {
  const n = Math.round(20.0 * fs);
  const rng = makeRng(seed);
  const dc = [165.0, 128.0, 108.0];
  const col = [0.35, 1.0, 0.22];
  const colNorm = Math.hypot(...col);
  const u = col.map((v) => v / colNorm);
  const phi0 = 0.7;
  const cube = [];
  for (let r = 0; r < 3; r++) {
    const gain = r === deadRoi ? 0.0 : 0.9 + 0.1 * r;
    const roi = [];
    for (let c = 0; c < 3; c++) {
      const ch = new Float64Array(n);
      for (let i = 0; i < n; i++) {
        const t = i / fs;
        const tc = t - 10.0;
        const ang = 2.0 * Math.PI * ((bpm / 60.0) * tc + 0.5 * (slope / 60.0) * tc * tc) + phi0;
        const wave = Math.sin(ang) + h2 * Math.sin(2.0 * ang + 0.3);
        ch[i] = dc[c] * (1.0 + mod * gain * u[c] * wave) + rng.gauss(0.22);
      }
      roi.push(ch);
    }
    cube.push(roi);
  }
  return cube;
}

function makeBareScreen({ bpm = 96.0, amp = 0.014, col = [0.2, 0.95, 0.75], seed = 202 } = {}) {
  const rng = makeRng(seed);
  const dc = [165.0, 128.0, 108.0];
  const cube = [];
  for (let r = 0; r < 3; r++) {
    const gain = 0.92 + 0.08 * r;
    const roi = [];
    for (let c = 0; c < 3; c++) {
      const ch = new Float64Array(600);
      for (let i = 0; i < 600; i++) {
        const ang = (2.0 * Math.PI * bpm * i) / 1800.0 + 0.4;
        ch[i] = dc[c] * (1.0 + amp * gain * col[c] * (Math.sin(ang) + 0.15 * Math.sin(2 * ang))) + rng.gauss(0.2);
      }
      roi.push(ch);
    }
    cube.push(roi);
  }
  return cube;
}

test("P3 browser purity: zero node:* imports, zero Node globals, footprint < 28 KB", () => {
  const raw = fs.readFileSync(MODULE_PATH);
  assert.ok(raw.byteLength < 28672, `d8_guard.mjs must be < 28 KB, got ${raw.byteLength} B`);
  const src = raw.toString("utf8");
  assert.doesNotMatch(src, /from\s+["']node:/, "must not import node:* modules");
  assert.doesNotMatch(src, /\brequire\s*\(/, "must not call require()");
  assert.doesNotMatch(src, /\bprocess\./, "must not reference Node process global");
  assert.doesNotMatch(src, /\bBuffer\./, "must not reference Node Buffer global");
  assert.equal(D8_VERSION, "d8-js-parity-b140bf8");
  assert.equal(D8_CONSTANTS.N_FRAMES, 600);
  assert.equal(D8_THRESHOLDS.snr, 12);
  assert.equal(D8_THRESHOLDS.roundnessMax, 0.7);
  assert.equal(D8_THRESHOLDS.sub55RatioMax, 1.0);
  assert.equal(D8_THRESHOLDS.rivalTwinRatioMin, 0.25);
});

test("Clean pulse, 1 BPM/s ramp, 1-ROI occlusion, and 160 BPM @ 60 fps accept accurately", () => {
  const clean = runD8Guard(makeCleanPulse({ bpm: 78.0, seed: 11 }));
  assert.equal(clean.accepted, true, `clean rejected: ${clean.reason}`);
  assert.ok(Math.abs(clean.bpm - 78.0) < 0.5, `clean bpm=${clean.bpm}`);
  assert.equal(clean.reason, "ok");
  assert.deepEqual(clean.failReasons, []);
  assert.deepEqual(clean.axes, { integrity: true, bg: true, spec: true, temp: true, bvp: true, roi: true });

  const ramp = runD8Guard(makeCleanPulse({ bpm: 92.0, slope: 1.0, seed: 22 }));
  assert.equal(ramp.accepted, true, `ramp rejected: ${ramp.reason}`);
  assert.ok(Math.abs(ramp.bpm - 92.0) < 1.5, `ramp bpm=${ramp.bpm}`);
  assert.ok(ramp.evidence.d7_slope_bpm_s > 0.7, `expected tracked slope, got ${ramp.evidence.d7_slope_bpm_s}`);

  const occ = runD8Guard(makeCleanPulse({ bpm: 84.0, deadRoi: 2, seed: 33 }));
  assert.equal(occ.accepted, true, `1-ROI occlusion rejected: ${occ.reason}`);
  assert.ok(Math.abs(occ.bpm - 84.0) < 0.5, `occ bpm=${occ.bpm}`);

  const fps60 = runD8Guard(makeCleanPulse({ bpm: 160.0, fs: 60.0, seed: 44 }), { fs: 60.0 });
  assert.equal(fps60.accepted, true, `60 fps 160 BPM rejected: ${fps60.reason}`);
  assert.ok(Math.abs(fps60.bpm - 160.0) < 1.0, `60 fps bpm=${fps60.bpm}`);
});

test("R1 closes blind-wall-patch hole: unlit, black, and white walls never open bare screen", () => {
  const screenCube = makeBareScreen({ bpm: 96.0, amp: 0.015, col: [0.35, 1.0, 0.22], seed: 205 });
  const alone = runD8Guard(screenCube);
  assert.equal(alone.accepted, false, "bare strong screen must reject without patch");

  const rng = makeRng(206);
  const unlitWall = [0, 1, 2].map(() => Float64Array.from({ length: 600 }, () => 130.0 + rng.gauss(0.22)));
  const blackWall = [0, 1, 2].map(() => new Float64Array(600).fill(0.0));
  const whiteWall = [0, 1, 2].map(() => new Float64Array(600).fill(255.0));

  for (const [label, patch] of [
    ["unlit", unlitWall],
    ["black", blackWall],
    ["white", whiteWall],
  ]) {
    const res = runD8Guard(screenCube, { bgRgb: patch });
    assert.equal(res.accepted, false, `blind ${label} patch must NOT open guard (reason=${res.reason})`);
  }
});

test("R3 phase-derived wall lag alignment recovers live face HR under arbitrary-lag lamp (single & multi-patch)", () => {
  const face = makeCleanPulse({ bpm: 74.0, seed: 55 });
  const rng = makeRng(56);
  const lampBpm = 112.0;
  const lampCol = [0.35, 1.0, 0.22];
  const lampAmp = 0.012;
  const lagS = 0.21; // ~141 deg phase lag (breaks zero-lag D7 projection)
  const mixed = [];
  const bg1 = [new Float64Array(600), new Float64Array(600), new Float64Array(600)];
  const bg2 = [new Float64Array(600), new Float64Array(600), new Float64Array(600)];
  const wallDc = [140.0, 145.0, 130.0];
  for (let r = 0; r < 3; r++) {
    const roi = [];
    for (let c = 0; c < 3; c++) {
      const ch = new Float64Array(600);
      for (let i = 0; i < 600; i++) {
        const t = i / 30.0;
        const w = Math.sin(2.0 * Math.PI * (lampBpm / 60.0) * t + 1.1);
        ch[i] = face[r][c][i] * (1.0 + lampAmp * lampCol[c] * w);
      }
      roi.push(ch);
    }
    mixed.push(roi);
  }
  for (let c = 0; c < 3; c++) {
    for (let i = 0; i < 600; i++) {
      const t = i / 30.0 + lagS;
      const w = Math.sin(2.0 * Math.PI * (lampBpm / 60.0) * t + 1.1);
      bg1[c][i] = wallDc[c] * (1.0 + 0.85 * lampAmp * lampCol[c] * w) + rng.gauss(0.2);
      bg2[c][i] = wallDc[c] * (1.0 + 1.15 * lampAmp * lampCol[c] * w) + rng.gauss(0.2);
    }
  }
  const singleRes = runD8Guard(mixed, { bgRgb: bg1 });
  assert.equal(singleRes.accepted, true, `lag-aligned single bg recovery failed: ${singleRes.reason}`);
  assert.ok(Math.abs(singleRes.bpm - 74.0) < 1.5, `recovered bpm=${singleRes.bpm}`);
  assert.ok(Math.abs(singleRes.evidence.d8_bg_lag_s) > 0.05, "expected non-zero lag alignment");

  const multiRes = runD8Guard(mixed, { bgRgb: [bg1, bg2] });
  assert.equal(multiRes.accepted, true, `lag-aligned multi bg recovery failed: ${multiRes.reason}`);
  assert.ok(Math.abs(multiRes.bpm - 74.0) < 1.5, `multi recovered bpm=${multiRes.bpm}`);
});

test("R4 turning-hue light and R5 slow heart (38 BPM) are vetoed cleanly", () => {
  // Turning-hue ambient light (120 deg channel phase steps)
  const rng = makeRng(301);
  const dc = [165.0, 128.0, 108.0];
  const phases = [0, (2 * Math.PI) / 3, (4 * Math.PI) / 3];
  const hueCube = [];
  for (let r = 0; r < 3; r++) {
    const roi = [];
    for (let c = 0; c < 3; c++) {
      const ch = new Float64Array(600);
      for (let i = 0; i < 600; i++) {
        const ang = (2.0 * Math.PI * 86.0 * i) / 1800.0;
        ch[i] = dc[c] * (1.0 + 0.003 * (Math.sin(ang + phases[c]) + 1.1 * Math.sin(ang))) + rng.gauss(0.2);
      }
      roi.push(ch);
    }
    hueCube.push(roi);
  }
  const hueRes = runD8Guard(hueCube);
  assert.equal(hueRes.accepted, false, "turning-hue spoof must reject");
  assert.ok(hueRes.evidence.d8_roundness > 0.7, `expected roundness > 0.7, got ${hueRes.evidence.d8_roundness}`);
  assert.ok(hueRes.failReasons.includes("bvp:turning_hue"), `expected bvp:turning_hue in ${hueRes.failReasons}`);

  // Slow heart at 38 BPM with strong 2nd harmonic at 76 BPM -> must NOT be doubled
  const slowCube = makeCleanPulse({ bpm: 38.0, h2: 0.45, seed: 302 });
  const slowRes = runD8Guard(slowCube);
  assert.equal(slowRes.accepted, false, "38 BPM slow heart must not be accepted as doubled 76 BPM");
  assert.ok(slowRes.evidence.d8_sub55_ratio > 1.0, `expected sub55_ratio > 1.0, got ${slowRes.evidence.d8_sub55_ratio}`);
  assert.ok(
    slowRes.failReasons.includes("spec:sub55_fundamental"),
    `expected spec:sub55_fundamental in ${slowRes.failReasons}`
  );
});

test("R0 strict input validation rejects booleans, numeric strings, null, unstated 60 fps, wrong shapes, and NaN/Inf", () => {
  const cube60 = makeCleanPulse({ bpm: 140.0, fs: 60.0, seed: 66 });
  assert.throws(() => extractD8Evidence(cube60), RangeError);
  assert.throws(() => extractD8Evidence(cube60.slice(0, 2)), RangeError);
  assert.throws(() => extractD8Evidence(makeCleanPulse({ seed: 67 }), { fs: 10.0 }), RangeError);
  assert.throws(() => extractD8Evidence(makeCleanPulse({ seed: 67 }), { fs: Number.NaN }), RangeError);
  assert.throws(() => extractD8Evidence(makeCleanPulse({ seed: 67 }), { fs: true }), RangeError);
  assert.throws(() => extractD8Evidence(makeCleanPulse({ seed: 67 }), { fs: "30" }), RangeError);
  assert.throws(() => extractD8Evidence(makeCleanPulse({ seed: 67 }), { bgRgb: [] }), RangeError);

  for (const badVal of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, true, false, "122.0", null]) {
    const face = makeCleanPulse({ seed: 68 }).map((roi) => roi.map((ch) => Array.from(ch)));
    face[1][2][123] = badVal;
    assert.throws(() => extractD8Evidence(face), RangeError, `face sample ${String(badVal)} must throw`);

    const clean = makeCleanPulse({ seed: 69 });
    const bg = [0, 1, 2].map(() => Array.from({ length: 600 }, () => 120.0));
    bg[2][50] = badVal;
    assert.throws(() => extractD8Evidence(clean, { bgRgb: bg }), RangeError, `bg sample ${String(badVal)} must throw`);
  }
});

test("Fail-closed evaluateD8 rejects NaN/Inf in any Evidence field (incl. d8_*), flat, and clipped inputs", () => {
  const ev = extractD8Evidence(makeCleanPulse({ bpm: 80.0, seed: 71 }));
  assert.equal(evaluateD8(ev).accepted, true);
  for (const key of [
    "bpm",
    "amp",
    "d7_snr",
    "d7_a_nb",
    "d7_c_pair",
    "d7_bg_snr",
    "d8_roundness",
    "d8_sub55_ratio",
    "d8_rival_twin_ratio",
    "d8_bg_peak_snr",
    "d8_bg_peak_bpm",
    "d8_bg_lag_s",
  ]) {
    const poisoned = { ...ev, [key]: Number.NaN };
    const dec = evaluateD8(poisoned);
    assert.equal(dec.accepted, false, `NaN in ${key} must fail closed`);
    assert.equal(dec.reason, "nonfinite");
    assert.equal(dec.axes.integrity, false);
  }
  assert.equal(evaluateD8({ ...ev, cos_bvp2: Number.NaN }).reason, "nonfinite");

  const flat = Array.from({ length: 3 }, () => Array.from({ length: 3 }, () => new Float64Array(600).fill(128.0)));
  const flatRes = runD8Guard(flat);
  assert.equal(flatRes.accepted, false);
  assert.equal(flatRes.reason, "flat");
  assert.equal(flatRes.axes.integrity, false);

  const clipped = Array.from({ length: 3 }, () => Array.from({ length: 3 }, () => new Float64Array(600).fill(255.0)));
  const clipRes = runD8Guard(clipped);
  assert.equal(clipRes.accepted, false);
  assert.equal(clipRes.reason, "flat");
});
