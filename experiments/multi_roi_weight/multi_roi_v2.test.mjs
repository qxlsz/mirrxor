/**
 * Single-threaded Node unit & adversarial tests for browser-pure multi_roi_v2.mjs.
 * Run via: node --test --test-concurrency=1 experiments/multi_roi_weight/multi_roi_v2.test.mjs
 */
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import estimateDefault, {
  TILE_NAMES,
  V2_CONSTANTS,
  bandpassCardiac,
  bpmBucket,
  estimateSoftQuality7TileV2,
  posRgb,
  snrAtBpm,
  standardize,
} from "./multi_roi_v2.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CORE_PATH = path.join(HERE, "multi_roi_v2.mjs");

function makeSyntheticFace({ bpm = 72, fs = 30, n = 600, k = 7, amp = 0.0022, dc = [165, 130, 108], noise = 0.05 } = {}) {
  let state = 123456789;
  const rand = () => {
    state = (1664525 * state + 1013904223) >>> 0;
    return state / 4294967296 - 0.5;
  };
  const bvpVec = [-0.35, 0.85, 0.35];
  const tiles = [];
  for (let t = 0; t < k; t++) {
    const r = new Float64Array(n);
    const g = new Float64Array(n);
    const b = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      const ph = (2 * Math.PI * (bpm / 60) * i) / fs;
      const w = Math.sin(ph) + 0.25 * Math.sin(2 * ph + 0.4);
      r[i] = dc[0] * (1 + amp * bvpVec[0] * w) + noise * rand();
      g[i] = dc[1] * (1 + amp * bvpVec[1] * w) + noise * rand();
      b[i] = dc[2] * (1 + amp * bvpVec[2] * w) + noise * rand();
    }
    tiles.push([r, g, b]);
  }
  return tiles;
}

test("browser purity, zero imports, and < 26 KB bundle budget", () => {
  const src = fs.readFileSync(CORE_PATH, "utf8");
  const bytes = Buffer.byteLength(src, "utf8");
  assert.ok(bytes < 26000, `Expected < 26000 bytes, got ${bytes}`);
  assert.equal((src.match(/^\s*import\s+/gm) || []).length, 0, "Core module must have zero import statements");
  assert.equal((src.match(/["']node:[^"']+["']/g) || []).length, 0, "Core module must not reference node:*");
  assert.equal((src.match(/\brequire\s*\(/g) || []).length, 0, "Core module must not call require()");
  assert.strictEqual(estimateDefault, estimateSoftQuality7TileV2);
  assert.equal(TILE_NAMES.length, 7);
  assert.equal(V2_CONSTANTS.RMS_MAX, 0.01);
  assert.equal(V2_CONSTANTS.LOCAL_ANNULUS_RATIO_MIN, 12.5);
  assert.equal(V2_CONSTANTS.STEADY_AUTOCORR_LONG_MIN, 0.32);
  assert.equal(V2_CONSTANTS.VOTE_MAX_NOISE_FRAC, 0.55);
});

test("clean 7-tile synthetic face reads accurately for both tuple and {r,g,b} object inputs", () => {
  const tiles = makeSyntheticFace({ bpm: 75 });
  const rTuple = estimateSoftQuality7TileV2(tiles);
  const objTiles = tiles.map(([r, g, b]) => ({ r: Array.from(r), g: Array.from(g), b: Array.from(b) }));
  const rObj = estimateSoftQuality7TileV2(objTiles);

  assert.equal(rTuple.reason, null);
  assert.ok(rTuple.bpm !== null && Math.abs(rTuple.bpm - 75) < 0.5, `Expected ~75 BPM, got ${rTuple.bpm}`);
  assert.equal(bpmBucket(rTuple.bpm), 75);
  assert.equal(bpmBucket(null), null);
  assert.deepEqual(rObj, rTuple);
  const wSum = rTuple.weights.reduce((s, v) => s + v, 0);
  assert.ok(Math.abs(wSum - 1) < 1e-12);
  assert.ok(rTuple.weights.every((w) => w <= V2_CONSTANTS.MAX_TILE_WEIGHT + 1e-12));
});

test("optional bgRgb and jawTrace hooks trigger vetoes when matched and stay silent when resting", () => {
  const tiles = makeSyntheticFace({ bpm: 84 });
  const [r0, g0, b0] = tiles[0];

  // Matching background flicker at 84 BPM must trigger bg_light_veto.
  const rBg = estimateSoftQuality7TileV2(tiles, { bgRgb: { r: r0, g: g0, b: b0 } });
  assert.equal(rBg.bpm, null);
  assert.equal(rBg.reason, "bg_light_veto");
  assert.equal(rBg.bgVetoTriggered, true);

  // Static noisy background must not veto clean face.
  const staticBg = [
    Float64Array.from({ length: 600 }, (_, i) => 140 + 0.05 * Math.sin(i * 1.7)),
    Float64Array.from({ length: 600 }, (_, i) => 136 + 0.05 * Math.cos(i * 2.3)),
    Float64Array.from({ length: 600 }, (_, i) => 132 + 0.05 * Math.sin(i * 2.9)),
  ];
  const rStatic = estimateSoftQuality7TileV2(tiles, { bgRgb: staticBg });
  assert.equal(rStatic.reason, null);
  assert.equal(rStatic.bgVetoTriggered, false);

  // Matching jaw kinematics at 84 BPM must trigger jaw_kinematics_veto.
  const jawActive = Float64Array.from({ length: 600 }, (_, i) => 0.03 * Math.sin((2 * Math.PI * (84 / 60) * i) / 30));
  const rJaw = estimateSoftQuality7TileV2(tiles, { jawTrace: jawActive });
  assert.equal(rJaw.bpm, null);
  assert.equal(rJaw.reason, "jaw_kinematics_veto");
  assert.equal(rJaw.jawVetoTriggered, true);

  // Resting jaw trace must not veto.
  const jawRest = Float64Array.from({ length: 600 }, (_, i) => 0.0004 * Math.sin(i * 0.9));
  const rJawRest = estimateSoftQuality7TileV2(tiles, { jawTrace: jawRest });
  assert.equal(rJawRest.reason, null);
  assert.equal(rJawRest.jawVetoTriggered, false);
});

test("adversarial broken inputs never throw and follow exact refusal / single-tile recovery rules", () => {
  const clean = makeSyntheticFace({ bpm: 68 });

  // Single NaN, +Inf, -Inf, black, zero-variance tile -> zero weight on bad tile, recover HR.
  for (const mutate of [
    (t) => { t[1][0][300] = Number.NaN; },
    (t) => { t[1][0][300] = Number.POSITIVE_INFINITY; },
    (t) => { t[1][0][300] = Number.NEGATIVE_INFINITY; },
    (t) => { t[1] = [new Float64Array(600), new Float64Array(600), new Float64Array(600)]; },
    (t) => { t[1] = [new Float64Array(600).fill(120), new Float64Array(600).fill(120), new Float64Array(600).fill(120)]; },
    (t) => { t[1] = [t[1][0].subarray(0, 590), t[1][1].subarray(0, 590), t[1][2].subarray(0, 590)]; },
  ]) {
    const copy = clean.map(([r, g, b]) => [Float64Array.from(r), Float64Array.from(g), Float64Array.from(b)]);
    mutate(copy);
    const res = estimateSoftQuality7TileV2(copy);
    assert.equal(res.reason, null);
    assert.equal(res.weights[1], 0);
    assert.ok(res.bpm !== null && Math.abs(res.bpm - 68) < 1.0);
  }

  // All-NaN -> invalid_input.
  const allNan = clean.map(([r, g, b]) => {
    const r2 = Float64Array.from(r);
    r2[10] = Number.NaN;
    return [r2, g, b];
  });
  assert.equal(estimateSoftQuality7TileV2(allNan).reason, "invalid_input");

  // Bad window lengths, tile counts, and invalid fs.
  assert.equal(estimateSoftQuality7TileV2(clean.slice(0, 3)).reason, "insufficient_tiles");
  assert.equal(estimateSoftQuality7TileV2([]).reason, "insufficient_tiles");
  assert.equal(estimateSoftQuality7TileV2(null).reason, "insufficient_tiles");
  assert.equal(estimateSoftQuality7TileV2(clean.map(([r, g, b]) => [r.subarray(0, 450), g.subarray(0, 450), b.subarray(0, 450)])).reason, "bad_window_length");
  assert.equal(estimateSoftQuality7TileV2(clean, { fs: 10 }).reason, "invalid_fs");
  assert.equal(estimateSoftQuality7TileV2(clean, { fs: Number.NaN }).reason, "invalid_fs");

  // Non-default fs = 25 Hz (500 frames = 20 s) reads cleanly.
  const tiles25 = makeSyntheticFace({ bpm: 78, fs: 25, n: 500 });
  const r25 = estimateSoftQuality7TileV2(tiles25, { fs: 25 });
  assert.equal(r25.reason, null);
  assert.ok(r25.bpm !== null && Math.abs(r25.bpm - 78) < 1.0);
});

test("exported DSP primitives (posRgb, bandpassCardiac, standardize, snrAtBpm) work standalone", () => {
  const tiles = makeSyntheticFace({ bpm: 90 });
  const [r, g, b] = tiles[0];
  const raw = posRgb(r, g, b);
  const bp = bandpassCardiac(raw);
  const { trace, rms } = standardize(bp);
  assert.equal(trace.length, 600);
  assert.ok(rms > 1e-4 && rms < 0.01);
  const mean = trace.reduce((s, v) => s + v, 0) / trace.length;
  const std = Math.sqrt(trace.reduce((s, v) => s + v * v, 0) / trace.length);
  assert.ok(Math.abs(mean) < 1e-12);
  assert.ok(Math.abs(std - 1) < 1e-12);
  const pwr = new Float64Array(513);
  pwr[51] = 100; // ~89.65 BPM at 30 Hz / 1024 FFT
  const s = snrAtBpm(pwr, 90);
  assert.ok(s.snrDb > 20 && s.sigFrac > 0.99);
});
