/**
 * Unit & browser-purity tests for experiments/shared_noise_guard/d7_guard.mjs.
 * Run single-threaded: node --test --test-concurrency=1 experiments/shared_noise_guard/d7_guard.test.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  D7_CONSTANTS,
  D7_THRESHOLDS,
  D7_VERSION,
  evaluateD7,
  extractD7Evidence,
  runD7Guard,
} from "./d7_guard.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MODULE_PATH = path.join(HERE, "d7_guard.mjs");

// Deterministic Mulberry32 PRNG + Box-Muller Gaussian for pure-JS unit fixtures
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

function makeCleanPulse({ bpm = 78.0, fs = 30.0, slope = 0.0, mod = 0.004, seed = 101, deadRoi = -1 } = {}) {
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
        const wave = Math.sin(ang) + 0.22 * Math.sin(2.0 * ang + 0.3);
        ch[i] = dc[c] * (1.0 + mod * gain * u[c] * wave) + rng.gauss(0.22);
      }
      roi.push(ch);
    }
    cube.push(roi);
  }
  return cube;
}

test("P3 browser purity: zero node:* imports, zero Node globals, footprint < 24 KB", () => {
  const raw = fs.readFileSync(MODULE_PATH);
  assert.ok(raw.byteLength < 24576, `d7_guard.mjs must be < 24 KB, got ${raw.byteLength} B`);
  const src = raw.toString("utf8");
  assert.doesNotMatch(src, /from\s+["']node:/, "must not import node:* modules");
  assert.doesNotMatch(src, /\brequire\s*\(/, "must not call require()");
  assert.doesNotMatch(src, /\bprocess\./, "must not reference Node process global");
  assert.doesNotMatch(src, /\bBuffer\./, "must not reference Node Buffer global");
  assert.equal(D7_VERSION, "d7-js-parity-3c4e57e");
  assert.equal(D7_CONSTANTS.N_FRAMES, 600);
  assert.equal(D7_THRESHOLDS.snr, 12.0);
});

test("Clean cardiac pulse, 1 BPM/s ramp, 1-ROI occlusion, and 140 BPM @ 60 fps all accept accurately", () => {
  const clean = runD7Guard(makeCleanPulse({ bpm: 78.0, seed: 11 }));
  assert.equal(clean.accepted, true, `clean rejected: ${clean.reason}`);
  assert.ok(Math.abs(clean.bpm - 78.0) < 0.5, `clean bpm=${clean.bpm}`);
  assert.equal(clean.reason, "ok");
  assert.deepEqual(clean.failReasons, []);
  assert.deepEqual(clean.axes, { integrity: true, bg: true, spec: true, temp: true, bvp: true, roi: true });

  const ramp = runD7Guard(makeCleanPulse({ bpm: 92.0, slope: 1.0, seed: 22 }));
  assert.equal(ramp.accepted, true, `ramp rejected: ${ramp.reason}`);
  assert.ok(Math.abs(ramp.bpm - 92.0) < 1.5, `ramp bpm=${ramp.bpm}`);
  assert.ok(ramp.evidence.d7_slope_bpm_s > 0.7, `expected tracked slope, got ${ramp.evidence.d7_slope_bpm_s}`);

  const occ = runD7Guard(makeCleanPulse({ bpm: 84.0, deadRoi: 2, seed: 33 }));
  assert.equal(occ.accepted, true, `1-ROI occlusion rejected: ${occ.reason}`);
  assert.ok(Math.abs(occ.bpm - 84.0) < 0.5, `occ bpm=${occ.bpm}`);

  const fps60 = runD7Guard(makeCleanPulse({ bpm: 140.0, fs: 60.0, seed: 44 }), { fs: 60.0 });
  assert.equal(fps60.accepted, true, `60 fps 140 BPM rejected: ${fps60.reason}`);
  assert.ok(Math.abs(fps60.bpm - 140.0) < 1.0, `60 fps bpm=${fps60.bpm}`);
});

test("Background patch cancels pulse-colored ambient lamp and recovers live face HR (single & multi-patch)", () => {
  const face = makeCleanPulse({ bpm: 74.0, seed: 55 });
  const rng = makeRng(56);
  const lampBpm = 112.0;
  const lampCol = [0.35, 1.0, 0.22];
  const lampAmp = 0.011;
  const mixed = [];
  const bg1 = [new Float64Array(600), new Float64Array(600), new Float64Array(600)];
  const bg2 = [new Float64Array(600), new Float64Array(600), new Float64Array(600)];
  const wallDc = [140.0, 145.0, 130.0];
  for (let r = 0; r < 3; r++) {
    const roi = [];
    for (let c = 0; c < 3; c++) {
      const ch = new Float64Array(600);
      for (let i = 0; i < 600; i++) {
        const w = Math.sin((2.0 * Math.PI * lampBpm * i) / 1800.0 + 1.1);
        ch[i] = face[r][c][i] * (1.0 + lampAmp * lampCol[c] * w);
      }
      roi.push(ch);
    }
    mixed.push(roi);
  }
  for (let c = 0; c < 3; c++) {
    for (let i = 0; i < 600; i++) {
      const w = Math.sin((2.0 * Math.PI * lampBpm * i) / 1800.0 + 1.1);
      bg1[c][i] = wallDc[c] * (1.0 + 0.85 * lampAmp * lampCol[c] * w) + rng.gauss(0.2);
      bg2[c][i] = wallDc[c] * (1.0 + 1.15 * lampAmp * lampCol[c] * w) + rng.gauss(0.2);
    }
  }
  const singleRes = runD7Guard(mixed, { bgRgb: bg1 });
  assert.equal(singleRes.accepted, true, `single bg recovery failed: ${singleRes.reason}`);
  assert.ok(Math.abs(singleRes.bpm - 74.0) < 1.5, `recovered bpm=${singleRes.bpm}`);

  const multiRes = runD7Guard(mixed, { bgRgb: [bg1, bg2] });
  assert.equal(multiRes.accepted, true, `multi bg recovery failed: ${multiRes.reason}`);
  assert.ok(Math.abs(multiRes.bpm - 74.0) < 1.5, `multi recovered bpm=${multiRes.bpm}`);
});

test("Strict input validation rejects unstated 60 fps, wrong shapes, out-of-range fs, and NaN/Inf", () => {
  const cube60 = makeCleanPulse({ bpm: 140.0, fs: 60.0, seed: 66 });
  assert.throws(() => extractD7Evidence(cube60), RangeError);
  assert.throws(() => extractD7Evidence(cube60.slice(0, 2)), RangeError);
  assert.throws(() => extractD7Evidence(makeCleanPulse({ seed: 67 }), { fs: 10.0 }), RangeError);
  assert.throws(() => extractD7Evidence(makeCleanPulse({ seed: 67 }), { fs: Number.NaN }), RangeError);
  assert.throws(() => extractD7Evidence(makeCleanPulse({ seed: 67 }), { bgRgb: [] }), RangeError);

  const nanCube = makeCleanPulse({ seed: 68 });
  nanCube[1][2][123] = Number.NaN;
  assert.throws(() => extractD7Evidence(nanCube), RangeError);

  const infCube = makeCleanPulse({ seed: 69 });
  infCube[0][0][0] = Number.POSITIVE_INFINITY;
  assert.throws(() => extractD7Evidence(infCube), RangeError);

  const clean = makeCleanPulse({ seed: 70 });
  const badBg = [new Float64Array(600), new Float64Array(600), new Float64Array(600)];
  badBg[2][50] = Number.NEGATIVE_INFINITY;
  assert.throws(() => extractD7Evidence(clean, { bgRgb: badBg }), RangeError);
});

test("Fail-closed evaluateD7 rejects NaN/Inf in any Evidence field, flat signals, and clipped signals", () => {
  const ev = extractD7Evidence(makeCleanPulse({ bpm: 80.0, seed: 71 }));
  assert.equal(evaluateD7(ev).accepted, true);
  for (const key of ["bpm", "amp", "d7_snr", "d7_a_nb", "d7_c_pair", "d7_bg_snr"]) {
    const poisoned = { ...ev, [key]: Number.NaN };
    const dec = evaluateD7(poisoned);
    assert.equal(dec.accepted, false, `NaN in ${key} must fail closed`);
    assert.equal(dec.reason, "nonfinite");
    assert.equal(dec.axes.integrity, false);
  }
  const extraPoison = { ...ev, cos_bvp2: Number.NaN };
  assert.equal(evaluateD7(extraPoison).reason, "nonfinite");

  const flat = Array.from({ length: 3 }, () =>
    Array.from({ length: 3 }, () => new Float64Array(600).fill(128.0))
  );
  const flatRes = runD7Guard(flat);
  assert.equal(flatRes.accepted, false);
  assert.equal(flatRes.reason, "flat");
  assert.equal(flatRes.axes.integrity, false);

  // Hard-clipped saturated [255] sensor cube must also fail cleanly
  const clipped = Array.from({ length: 3 }, () =>
    Array.from({ length: 3 }, () => new Float64Array(600).fill(255.0))
  );
  const clipRes = runD7Guard(clipped);
  assert.equal(clipRes.accepted, false);
  assert.equal(clipRes.reason, "flat");
});
