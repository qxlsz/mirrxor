import test from "node:test";
import assert from "node:assert/strict";
import { ModelRuntime } from "../public/model_runtime.mjs";

// Deterministic PRNG (Mulberry32) for self-contained Node negative-control & clean-face tests.
function makeRng(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeGauss(rng) {
  return () => Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(2 * Math.PI * rng());
}

const TAU = 2 * Math.PI;
const N = 600;
const FS = 30;
const U_BVP = (() => {
  const v = [-0.28, -0.84, -0.46];
  const n = Math.hypot(...v);
  return v.map((x) => x / n);
})();

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function skinBase(rng, dark = false) {
  const r = dark ? 58 + rng() * 38 : 130 + rng() * 75;
  const g = r * (dark ? 0.66 + rng() * 0.12 : 0.68 + rng() * 0.12);
  const b = g * (dark ? 0.70 + rng() * 0.15 : 0.72 + rng() * 0.14);
  return [0, 1, 2].map(() => {
    const s = 0.92 + rng() * 0.16;
    return [clamp(r * s, 20, 235), clamp(g * s, 20, 235), clamp(b * s, 20, 235)];
  });
}

function slowDrift(rng) {
  const f1 = 0.06 + rng() * 0.24;
  const f2 = 0.06 + rng() * 0.24;
  const p1 = rng() * TAU;
  const p2 = rng() * TAU;
  const w = new Float64Array(N);
  let mean = 0;
  for (let i = 0; i < N; i++) {
    const t = i / FS;
    w[i] = 0.65 * Math.sin(TAU * f1 * t + p1) + 0.35 * Math.sin(TAU * f2 * t + p2);
    mean += w[i];
  }
  mean /= N;
  let v = 0;
  for (let i = 0; i < N; i++) {
    w[i] -= mean;
    v += w[i] * w[i];
  }
  const sd = Math.max(1e-9, Math.sqrt(v / N));
  for (let i = 0; i < N; i++) w[i] /= sd;
  return w;
}

function boxcarSame(x, width, scale) {
  const half = Math.floor(width / 2);
  const out = new Float64Array(x.length);
  for (let i = 0; i < x.length; i++) {
    let s = 0;
    for (let k = -half; k <= width - 1 - half; k++) {
      const idx = i + k;
      if (idx >= 0 && idx < x.length) s += x[idx];
    }
    out[i] = s * scale;
  }
  return out;
}

function movingMeanReflect(x, width) {
  const half = Math.floor(width / 2);
  const n = x.length;
  const reflect = (i) => {
    while (i < 0 || i >= n) {
      if (i < 0) i = -i;
      if (i >= n) i = 2 * n - 2 - i;
    }
    return i;
  };
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    let s = 0;
    for (let k = -half; k <= width - 1 - half; k++) s += x[reflect(i + k)];
    out[i] = s / width;
  }
  return out;
}

function makePeriodicIllum(seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const bpm = 60 + rng() * 90;
  const phi0 = rng() * TAU;
  const h2 = rng() * 0.2;
  const phi2 = rng() * 1.2 - 0.6;
  const wave = new Float64Array(N);
  let mean = 0;
  for (let i = 0; i < N; i++) {
    const ang = (TAU * bpm * (i / FS)) / 60 + phi0;
    wave[i] = Math.sin(ang) + h2 * Math.sin(2 * ang + phi2);
    mean += wave[i];
  }
  mean /= N;
  let v = 0;
  for (let i = 0; i < N; i++) {
    wave[i] -= mean;
    v += wave[i] * wave[i];
  }
  const sd = Math.max(1e-9, Math.sqrt(v / N));
  for (let i = 0; i < N; i++) wave[i] /= sd;
  const relAmp = 0.008 + rng() * 0.022;
  const tint = [0.92 + rng() * 0.16, 0.92 + rng() * 0.16, 0.92 + rng() * 0.16];
  const rScales = [0.9 + rng() * 0.2, 0.9 + rng() * 0.2, 0.9 + rng() * 0.2];
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => clamp(base[r][c] * (1 + relAmp * rScales[r] * tint[c] * wave[i]) + gauss() * 0.15, 5, 250)),
    ),
  );
}

function makeIllumSharedBand(seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const raw = Float64Array.from({ length: N }, () => gauss());
  const lp = boxcarSame(raw, 9, 1 / 9);
  const trend = movingMeanReflect(lp, 45);
  const bp = new Float64Array(N);
  let mean = 0;
  for (let i = 0; i < N; i++) {
    bp[i] = lp[i] - trend[i];
    mean += bp[i];
  }
  mean /= N;
  let v = 0;
  for (let i = 0; i < N; i++) {
    bp[i] -= mean;
    v += bp[i] * bp[i];
  }
  const sd = Math.max(1e-9, Math.sqrt(v / N));
  for (let i = 0; i < N; i++) bp[i] /= sd;
  const relAmp = 0.008 + rng() * 0.017;
  const tint = [0.88 + rng() * 0.24, 0.88 + rng() * 0.24, 0.88 + rng() * 0.24];
  const rShare = [0.65 + rng() * 0.35, 0.65 + rng() * 0.35, 0.65 + rng() * 0.35];
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => clamp(base[r][c] * (1 + relAmp * rShare[r] * tint[c] * bp[i]) + gauss() * 0.25, 5, 250)),
    ),
  );
}

function makeSmix(seed, mix) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const smooth = [0, 1, 2].map(() =>
    [0, 1, 2].map(() => boxcarSame(Float64Array.from({ length: N }, () => gauss()), 9, 1 / 3)),
  );
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => clamp(base[r][c] + mix * smooth[0][c][i] + (1 - mix) * smooth[r][c][i], 5, 250)),
    ),
  );
}

function makePhaseJumpBvp(seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const bpm = 62 + rng() * 83;
  const relAmp = 0.005 + rng() * 0.004;
  const u = U_BVP.map((x) => x * (0.85 + rng() * 0.3));
  const uNorm = Math.hypot(...u);
  for (let c = 0; c < 3; c++) u[c] /= uNorm;
  const wave = new Float64Array(N);
  let idx = 0;
  while (idx < N) {
    const segLen = 25 + Math.floor(rng() * 30);
    const end = Math.min(N, idx + segLen);
    const phi = rng() * TAU;
    for (let i = idx; i < end; i++) wave[i] = Math.sin((TAU * bpm * (i / FS)) / 60 + phi);
    idx = end;
  }
  const gAmp = 0.004 + rng() * 0.01;
  const gDrift = slowDrift(rng);
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) =>
        clamp(base[r][c] * (1 + relAmp * u[c] * wave[i] + gAmp * gDrift[i]) + gauss() * 0.18, 5, 250),
      ),
    ),
  );
}

function makeRoiPhaseScrambled(seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const bpm = 60 + rng() * 90;
  const relAmp = 0.005 + rng() * 0.004;
  const phi0 = rng() * TAU;
  const phases = [phi0, phi0 + TAU / 3 + (rng() - 0.5) * 0.5, phi0 + (2 * TAU) / 3 + (rng() - 0.5) * 0.5];
  const gAmp = 0.005 + rng() * 0.01;
  const gDrift = slowDrift(rng);
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) => {
      const wr = Math.sin((TAU * bpm * (i / FS)) / 60 + phases[r]);
      return [0, 1, 2].map((c) =>
        clamp(base[r][c] * (1 + relAmp * U_BVP[c] * wr + gAmp * gDrift[i]) + gauss() * 0.15, 5, 250),
      );
    }),
  );
}

function makeAr2NarrowNoise(seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, rng() < 0.25);
  const freqHz = (65 + rng() * 80) / 60;
  const radius = 0.92 + rng() * 0.04;
  const ar2 = () => {
    const a1 = 2 * radius * Math.cos((TAU * freqHz) / FS);
    const a2 = -(radius * radius);
    const burn = 200;
    let y0 = 0,
      y1 = 0;
    const out = new Float64Array(N);
    let mean = 0;
    for (let i = 0; i < burn + N; i++) {
      const y2 = a1 * y1 + a2 * y0 + gauss();
      y0 = y1;
      y1 = y2;
      if (i >= burn) {
        out[i - burn] = y2;
        mean += y2;
      }
    }
    mean /= N;
    let v = 0;
    for (let i = 0; i < N; i++) {
      out[i] -= mean;
      v += out[i] * out[i];
    }
    const sd = Math.max(1e-9, Math.sqrt(v / N));
    for (let i = 0; i < N; i++) out[i] /= sd;
    return out;
  };
  const shared = [ar2(), ar2(), ar2()];
  const indep = [0, 1, 2].map(() => [ar2(), ar2(), ar2()]);
  const relAmp = 0.005 + rng() * 0.01;
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) =>
        clamp(base[r][c] * (1 + relAmp * (0.5 * shared[c][i] + 0.5 * indep[r][c][i])) + gauss() * 0.15, 5, 250),
      ),
    ),
  );
}

function makeAccentRedFlicker(seed, halo = false) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const base = skinBase(rng, false);
  const bpm = 60 + rng() * 90;
  const rooms = [
    [1, 0.46, 0.15],
    [1, 0.62, 0.38],
    [1, 0.78, 0.62],
    [1, 1, 1],
  ];
  const room = rooms[seed % rooms.length];
  const screen = [1, 0.06, 0.089];
  const raw = screen.map((s, c) => s / room[c]);
  const maxR = Math.max(...raw);
  const col = raw.map((v) => v / maxR);
  const phi = rng() * TAU;
  const m = halo ? 0.0003 * Math.pow(10, rng()) : 0.003 * Math.pow(10, rng());
  const rScales = [0.6 + rng() * 0.4, 0.6 + rng() * 0.4, 0.6 + rng() * 0.4];
  const wave = new Float64Array(N);
  let mean = 0;
  for (let i = 0; i < N; i++) {
    const t = i / FS;
    if (halo) {
      const u = ((bpm / 60) * t + phi / TAU) % 1;
      const w0 = u < 0.1 ? u / 0.1 : u < 0.5 ? (0.5 - u) / 0.4 : 0;
      wave[i] = w0 * w0 * (3 - 2 * w0);
    } else {
      wave[i] = Math.sin((TAU * bpm * t) / 60 + phi);
    }
    mean += wave[i];
  }
  mean /= N;
  let maxAbs = 1e-9;
  for (let i = 0; i < N; i++) {
    wave[i] -= mean;
    maxAbs = Math.max(maxAbs, Math.abs(wave[i]));
  }
  for (let i = 0; i < N; i++) wave[i] /= maxAbs;
  return Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => clamp(base[r][c] * (1 + m * rScales[r] * col[c] * wave[i]) + gauss() * 0.15, 1, 254)),
    ),
  );
}

function makeCleanPulseWindow(bpm = 78, amp = 0.7, seed = 42) {
  const rng = makeRng(seed);
  const base = [
    [162, 124, 96],
    [158, 120, 93],
    [160, 122, 95],
  ];
  return Array.from({ length: N }, (_, i) => {
    const t = i / FS;
    const pulse = amp * Math.sin((TAU * bpm * t) / 60);
    const drift = 0.35 * Math.sin(TAU * 0.11 * t);
    return base.map(([r0, g0, b0]) => [
      r0 + 0.18 * pulse + drift + (rng() - 0.5) * 0.35,
      g0 + 1.0 * pulse + drift + (rng() - 0.5) * 0.35,
      b0 + 0.32 * pulse + drift + (rng() - 0.5) * 0.35,
    ]);
  });
}

function makeUnseenCleanFace(scenario, seed) {
  const rng = makeRng(seed);
  const gauss = makeGauss(rng);
  const ar1 = (n, tauSec, std) => {
    const keep = Math.exp(-1 / (30 * tauSec));
    const kick = std * Math.sqrt(1 - keep * keep);
    let x = gauss() * std;
    const out = new Float64Array(n);
    for (let i = 0; i < n; i++) {
      out[i] = x;
      x = keep * x + kick * gauss();
    }
    return out;
  };
  const BASE = [165, 122, 95];
  const OFFSET = [
    [3.5, 2, 1.5],
    [-1.5, -1, -0.5],
    [-2, -1, -1],
  ];
  const PULSE = [0.12 / 165, 0.55 / 122, 0.08 / 95];
  const breath = 0.2 + rng() * 0.13;
  const strength = 0.55 + rng() * 0.45;
  const sensor = 0.25 + rng() * 0.2;
  const shared = 0.001 + rng() * 0.001;
  const own = 0.0008 + rng() * 0.001;
  const light = [new Float64Array(N), new Float64Array(N), new Float64Array(N)];
  const warm = [new Float64Array(N), new Float64Array(N), new Float64Array(N)];
  const green = [new Float64Array(N), new Float64Array(N), new Float64Array(N)];
  const back = new Float64Array(N);
  const angle = rng() * Math.PI;
  const room = ar1(N, 4, 0.005);
  for (let r = 0; r < 3; r++) {
    const u = ar1(N, 3, 0.0035);
    for (let i = 0; i < N; i++) light[r][i] += room[i] + u[i];
  }
  for (let i = 0; i < N; i++) back[i] = 0.5 * room[i];
  const com = ar1(N, 0.3, shared);
  for (let r = 0; r < 3; r++) {
    const ow = ar1(N, 0.3, own);
    const a2 = angle + (rng() * 1.2 - 0.6);
    for (let i = 0; i < N; i++) {
      warm[r][i] += com[i] * Math.cos(angle) + ow[i] * Math.cos(a2);
      green[r][i] += com[i] * Math.sin(angle) + ow[i] * Math.sin(a2);
    }
  }
  if (scenario === "breathing") {
    const size = 0.01 + rng() * 0.015;
    const sec = 0.35 + rng() * 0.25;
    const pA = rng() * TAU;
    const pB = rng() * TAU;
    const ang = rng() * TAU;
    for (let r = 0; r < 3; r++) {
      const k = size * (0.4 + rng() * 0.6);
      for (let i = 0; i < N; i++) {
        const ch = Math.sin(TAU * breath * (i / FS) + pA) + sec * Math.sin(2 * TAU * breath * (i / FS) + pB);
        light[r][i] += k * ch;
        warm[r][i] += 0.12 * k * ch * Math.cos(ang);
        green[r][i] += 0.12 * k * ch * Math.sin(ang);
      }
    }
  }
  const rates = [58, 66, 74, 82, 92, 104];
  const bpm0 = rates[seed % rates.length] + (rng() * 4 - 2);
  const wander = scenario === "restless" ? 2 : 1;
  const fast = wander * (1 + rng() * 3);
  const slow = wander * (1 + rng() * 2);
  const pA = rng() * TAU;
  const pB = rng() * TAU;
  const second = 0.15 + rng() * 0.2;
  const third = 0.03 + rng() * 0.07;
  const hA = rng() * TAU;
  const hB = rng() * TAU;
  let ph = rng() * TAU;
  let sumBpm = 0;
  const wave = new Float64Array(N);
  for (let i = 0; i < N; i++) {
    const t = i / FS;
    const rate = bpm0 + fast * Math.sin(TAU * breath * t + pA) + slow * Math.sin(TAU * 0.095 * t + pB);
    sumBpm += rate;
    ph += (TAU * rate) / (60 * FS);
    wave[i] = Math.sin(ph) + second * Math.sin(2 * ph + hA) + third * Math.sin(3 * ph + hB);
  }
  const beatScale = [0, 1, 2].map(() => strength * (0.9 + rng() * 0.25));
  const rgb = Array.from({ length: N }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => {
        const base = BASE[c] + OFFSET[r][c];
        const [kw, kg] = [
          [1, -0.5],
          [0, 1],
          [-1, -0.5],
        ][c];
        const v = 1 + light[r][i] + kw * warm[r][i] + kg * green[r][i] + beatScale[r] * PULSE[c] * wave[i];
        return clamp(base * v + gauss() * sensor, 1, 254);
      }),
    ),
  );
  const bg = Float64Array.from({ length: N }, (_, i) => 120 * (1 + back[i]) + gauss() * 0.05);
  return { rgb, bg, trueBpm: sumBpm / N };
}

function makeTinyConv1dManifest() {
  const convW = new Float32Array(9 * 3);
  for (const gc of [1, 4, 7]) {
    for (let k = 0; k < 3; k++) convW[gc * 3 + k] = 1 / 9;
  }
  return {
    format: "mirrxor-browser-weights-v1",
    architecture: "temporal_conv1d",
    name: "RangeGuard Conv1D",
    version: "test",
    layers: [
      {
        type: "conv1d",
        in_channels: 9,
        out_channels: 1,
        kernel_size: 3,
        padding: 1,
        weight: "conv.weight",
      },
      { type: "freq_head", mode: "waveform" },
    ],
    tensors: {
      "conv.weight": { shape: [1, 9, 3], dtype: "float32", data: Array.from(convW) },
    },
  };
}

function makeTinyV04Manifest() {
  const w = new Array(35).fill(0.02);
  w[0] = 0.35;
  w[4] = 0.45;
  w[5] = 0.25;
  return {
    format: "mirrxor-browser-weights-v1",
    architecture: "v04_ranker",
    name: "RangeGuard v04",
    version: "test",
    tensors: {
      ranker: { shape: [35], dtype: "float32", data: w },
    },
  };
}

test("0-255 RGB camera range guard fails closed across pos_chrom, v04_ranker, and temporal_conv1d", async () => {
  const valid = makeCleanPulseWindow(84, 1.4, 77);
  const negated = valid.map((f) => f.map(([r, g, b]) => [-r, -g, -b]));
  const singleNeg = valid.map((f, i) => f.map((c, r) => (i === 120 && r === 1 ? [c[0], -0.01, c[2]] : [...c])));
  const over255 = valid.map((f, i) => f.map((c, r) => (i === 300 && r === 2 ? [255.01, c[1], c[2]] : [...c])));
  const huge = valid.map((f) => f.map(() => [1e300, 1e300, 1e300]));
  const allZero = Array.from({ length: N }, () => [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ]);
  const all255 = Array.from({ length: N }, () => [
    [255, 255, 255],
    [255, 255, 255],
    [255, 255, 255],
  ]);

  const rtBuiltin = new ModelRuntime();
  const rtConv = new ModelRuntime();
  await rtConv.loadBundle(makeTinyConv1dManifest());
  const rtV04 = new ModelRuntime();
  await rtV04.loadBundle(makeTinyV04Manifest());

  assert.equal(rtBuiltin.estimate(valid).bpm, 84);
  assert.equal(rtConv.estimate(valid).bpm, 84);

  for (const rt of [rtBuiltin, rtConv, rtV04]) {
    for (const bad of [negated, singleNeg, over255, huge]) {
      const res = rt.estimate(bad);
      assert.equal(res.bpm, null, `${rt.activeArchitecture} should reject out-of-range RGB`);
      assert.equal(res.reason, "non_finite_input");
    }
    for (const edge of [allZero, all255]) {
      const res = rt.estimate(edge);
      assert.equal(res.bpm, null);
      assert.notEqual(res.reason, "non_finite_input");
    }
  }
});

test("builtin POS/CHROM rejects tinted periodic illumination (0/120 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (let s = 0; s < 120; s++) {
    if (rt.estimate(makePeriodicIllum(81000 + s)).bpm != null) fa++;
  }
  assert.equal(fa, 0, `neg_periodic_illum leaked ${fa}/120`);
});

test("builtin POS/CHROM rejects shared bandlimited illumination (0/100 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (let s = 0; s < 100; s++) {
    if (rt.estimate(makeIllumSharedBand(81500 + s)).bpm != null) fa++;
  }
  assert.equal(fa, 0, `neg_illum_shared_band leaked ${fa}/100`);
});

test("builtin POS/CHROM rejects red accent flicker and site red halo (0/160 FA)", () => {
  const rt = new ModelRuntime();
  let redFa = 0;
  let haloFa = 0;
  for (let s = 0; s < 80; s++) {
    if (rt.estimate(makeAccentRedFlicker(82000 + s, false)).bpm != null) redFa++;
    if (rt.estimate(makeAccentRedFlicker(83000 + s, true)).bpm != null) haloFa++;
  }
  assert.equal(redFa, 0, `red accent flicker leaked ${redFa}/80`);
  assert.equal(haloFa, 0, `site red halo leaked ${haloFa}/80`);
});

test("builtin POS/CHROM rejects smoothed shared noise smix30/50/60 (0/150 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (const [mix, base] of [
    [0.3, 83500],
    [0.5, 83600],
    [0.6, 83700],
  ]) {
    for (let s = 0; s < 50; s++) {
      if (rt.estimate(makeSmix(base + s, mix)).bpm != null) fa++;
    }
  }
  assert.equal(fa, 0, `smix30/50/60 leaked ${fa}/150`);
});

test("builtin POS/CHROM suppresses AR(2) narrowband noise (<=2/100 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (let s = 0; s < 100; s++) {
    if (rt.estimate(makeAr2NarrowNoise(84000 + s)).bpm != null) fa++;
  }
  assert.ok(fa <= 2, `neg_ar2_narrow_noise leaked ${fa}/100 (> 2)`);
});

test("builtin POS/CHROM rejects ROI phase-scrambled decoys (0/80 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (let s = 0; s < 80; s++) {
    if (rt.estimate(makeRoiPhaseScrambled(84500 + s)).bpm != null) fa++;
  }
  assert.equal(fa, 0, `neg_roi_phase_scrambled leaked ${fa}/80`);
});

test("builtin POS/CHROM suppresses phase-jump BVP decoys (<=3/100 FA)", () => {
  const rt = new ModelRuntime();
  let fa = 0;
  for (let s = 0; s < 100; s++) {
    if (rt.estimate(makePhaseJumpBvp(85000 + s)).bpm != null) fa++;
  }
  assert.ok(fa <= 3, `neg_phase_jump_bvp leaked ${fa}/100 (> 3)`);
});

test("builtin POS/CHROM preserves pulse recovery under weak white flicker (0 wrong)", () => {
  const rt = new ModelRuntime();
  let right = 0;
  let wrong = 0;
  for (let s = 0; s < 40; s++) {
    const rng = makeRng(86000 + s);
    const gauss = makeGauss(rng);
    const base = skinBase(rng, false);
    const bpm = 64 + (s % 10) * 8;
    const flickerBpm = bpm < 105 ? bpm + 28 : bpm - 28;
    const flickerAmp = 0.004 + rng() * 0.022;
    const phiP = rng() * TAU;
    const phiF = rng() * TAU;
    const relPulse = 0.005 + rng() * 0.003;
    const rgb = Array.from({ length: N }, (_, i) => {
      const t = i / FS;
      const pWave = Math.sin((TAU * bpm * t) / 60 + phiP) + 0.2 * Math.sin((2 * TAU * bpm * t) / 60 + 2 * phiP);
      const fWave = Math.sin((TAU * flickerBpm * t) / 60 + phiF);
      const lit = 1 + flickerAmp * fWave;
      return [0, 1, 2].map((r) =>
        [0, 1, 2].map((c) => clamp(base[r][c] * (1 + relPulse * U_BVP[c] * pWave) * lit + gauss() * 0.15, 5, 250)),
      );
    });
    const out = rt.estimate(rgb);
    if (out.bpm != null) {
      if (Math.abs(out.bpm - bpm) <= 5) right++;
      else wrong++;
    }
  }
  assert.ok(right >= 36, `expected >= 36/40 correct under white flicker, got ${right}`);
  assert.equal(wrong, 0, `expected 0 wrong readings under white flicker, got ${wrong}`);
});

test("builtin POS/CHROM preserves high clean-face yield on unseen seeds (>=85% still, >=75% breathing, >=80% restless)", () => {
  const rt = new ModelRuntime();
  for (const [scenario, baseSeed, count, minYield, maxMae] of [
    ["still", 15000, 60, 0.85, 1.0],
    ["breathing", 15100, 30, 0.75, 1.5],
    ["restless", 15200, 30, 0.8, 1.5],
  ]) {
    let acc = 0;
    let errSum = 0;
    let over5 = 0;
    for (let s = 0; s < count; s++) {
      const { rgb, bg, trueBpm } = makeUnseenCleanFace(scenario, baseSeed + s);
      const out = rt.estimate(rgb, bg);
      if (out.bpm != null) {
        acc++;
        const err = Math.abs(out.bpm - trueBpm);
        errSum += err;
        if (err > 5) over5++;
      }
    }
    const yld = acc / count;
    const mae = errSum / Math.max(1, acc);
    assert.ok(yld >= minYield, `${scenario} unseen yield ${(yld * 100).toFixed(1)}% < ${minYield * 100}%`);
    assert.ok(mae <= maxMae, `${scenario} unseen MAE ${mae.toFixed(2)} > ${maxMae}`);
    assert.equal(over5, 0, `${scenario} unseen had ${over5} errors > 5 BPM`);
  }
});
