// Zero-dependency pure-JS ESM port of MirrXor LED PWM Flicker Veto Rules V1-V4
// (unified Stage-2 AC/DC quantization floor from commit 923f375).
// Exact IEEE-754 float64 parity with experiments/flicker_veto/{dsp.py,veto.py}.

export const TWO_PI = 2.0 * Math.PI;
export const GRID_N = 600;
export const GRID_FPS = 30.0;
export const GRID = Float64Array.from({ length: GRID_N }, (_, i) => i / GRID_FPS);
export const FFT_N = 1800; // 1 BPM bin spacing at 30 Hz
export const BPM_MIN = 42;
export const BPM_MAX = 180;
export const N_RS_ROWS = 32;

export const NTSC_BEAT_BINS = Object.freeze(
  Array.from({ length: 16 }, (_, i) => 6 + i),
);

// Exact Section 1.3 VFR danger bands from 373f075:docs/led-pwm-flicker-aliasing.md
export const VFR_DANGER_BANDS = Object.freeze([
  // 100 Hz (k=4, 5, 7)
  [24.25, 24.825], [25.175, 25.75],
  [19.4, 19.86], [20.14, 20.6],
  [14.386, 14.714],
  // 120 Hz (k=4, 5, 6, 8)
  [29.25, 29.825], [30.175, 30.75],
  [23.4, 23.86], [24.14, 24.6],
  [19.5, 19.883], [20.117, 20.5],
  [14.625, 14.912], [15.088, 15.375],
  // 150 Hz (k=5, 6, 10)
  [29.4, 29.86], [30.14, 30.6],
  [24.5, 24.883], [25.117, 25.5],
  [14.7, 14.93], [15.07, 15.3],
  // 180 Hz (k=6, 7, 9, 12)
  [29.5, 29.883], [30.117, 30.5],
  [25.286, 25.614], [25.814, 26.143],
  [19.667, 19.922], [20.078, 20.333],
  [14.75, 14.942],
  // 200 Hz (k=7, 8, 10)
  [28.143, 28.471], [28.671, 29.0],
  [24.625, 24.913], [25.087, 25.375],
  [19.7, 19.93], [20.07, 20.3],
  // 240 Hz (k=8, 10, 12)
  [29.625, 29.913], [30.087, 30.375],
  [23.7, 23.93], [24.07, 24.3],
  [19.75, 19.942], [20.058, 20.25],
  // 300 Hz (k=10, 12, 15)
  [29.7, 29.93], [30.07, 30.3],
  [24.75, 24.942], [25.058, 25.25],
  [19.8, 19.953], [20.047, 20.2],
  // 50 Hz asymmetric cinema/AE 24.00 / 23.976 fps +/- 0.15 Hz (Section 4.3)
  [23.826, 24.15],
]);

export const VERBATIM_CONFIG = Object.freeze({
  enableV1: true,
  enableV2: true,
  enableV3: true,
  enableV4Tightening: true,
  v1RmsFloorNominal: 0.0,
  v1RmsFloorVfr: 0.0,
  v2BilateralGuard: false,
  v3RatioNominal: 12.0,
  v3RatioVfr: 8.0,
  v3RmsFloorNominal: 0.0,
  v3RmsFloorVfr: 0.0,
});

export const CALIBRATED_CONFIG = Object.freeze({
  enableV1: true,
  enableV2: true,
  enableV3: true,
  enableV4Tightening: true,
  v1RmsFloorNominal: 0.0,
  v1RmsFloorVfr: 0.0,
  v2BilateralGuard: true,
  v3RatioNominal: 16.0,
  v3RatioVfr: 13.5,
  v3RmsFloorNominal: 0.0015,
  v3RmsFloorVfr: 0.001,
});

// Stage-2 unified AC/DC quantization floor (0.0015 nominal / 0.0010 VFR-danger) across V1-V3.
export const UNIFIED_FLOOR_CONFIG = Object.freeze({
  enableV1: true,
  enableV2: true,
  enableV3: true,
  enableV4Tightening: true,
  v1RmsFloorNominal: 0.0015,
  v1RmsFloorVfr: 0.001,
  v2BilateralGuard: true,
  v3RatioNominal: 16.0,
  v3RatioVfr: 13.5,
  v3RmsFloorNominal: 0.0015,
  v3RmsFloorVfr: 0.001,
});

const PATCH_NAMES = Object.freeze(["L1", "R1", "L2", "R2"]);
// The brightness floors were set for the noise of the whole band. One line holds far less noise, so half of them is enough.
const LINE_GAIN = 2;
// Lamps stand out hundreds of times from neighbouring rates, chance peaks five to fifteen times.
const SHARP = 30;
const HANN200_SUM = 99.5;
const HANN_ROWS_SUM = 15.5;

function roundTo(val, digits) {
  if (!Number.isFinite(val)) return 0;
  const f = 10 ** digits;
  return Math.round(val * f) / f;
}

export function mean(xs) {
  const n = xs.length;
  if (n === 0) return 0.0;
  let s = 0.0;
  for (let i = 0; i < n; i++) s += xs[i];
  return s / n;
}

export function median(xs) {
  const n = xs.length;
  if (n === 0) return 0.0;
  const s = Float64Array.from(xs);
  s.sort();
  const mid = n >> 1;
  return n & 1 ? s[mid] : 0.5 * (s[mid - 1] + s[mid]);
}

export function percentile(xs, q) {
  const n = xs.length;
  if (n === 0) return 0.0;
  const s = Float64Array.from(xs);
  s.sort();
  if (n === 1) return s[0];
  const pos = (q / 100.0) * (n - 1);
  const lo = Math.floor(pos);
  const hi = Math.min(lo + 1, n - 1);
  const frac = pos - lo;
  return s[lo] * (1.0 - frac) + s[hi] * frac;
}

export function stdPop(xs) {
  const n = xs.length;
  if (n === 0) return 0.0;
  let sum = 0.0;
  for (let i = 0; i < n; i++) sum += xs[i];
  const m = sum / n;
  let v = 0.0;
  for (let i = 0; i < n; i++) {
    const d = xs[i] - m;
    v += d * d;
  }
  return Math.sqrt(v / n);
}

export function hanning(n) {
  const out = new Float64Array(n);
  if (n <= 1) {
    out.fill(1.0);
    return out;
  }
  const scale = TWO_PI / (n - 1);
  for (let i = 0; i < n; i++) {
    out[i] = 0.5 - 0.5 * Math.cos(scale * i);
  }
  return out;
}

export function buildInterpTable(grid, times) {
  const gn = grid.length;
  const n = times.length;
  if (n >= gn) {
    let exact =
      Math.abs(times[0] - grid[0]) < 1e-9 &&
      Math.abs(times[gn - 1] - grid[gn - 1]) < 1e-9 &&
      Math.abs(times[gn >> 1] - grid[gn >> 1]) < 1e-9;
    if (exact) {
      for (let i = 0; i < gn; i += 10) {
        if (Math.abs(times[i] - grid[i]) >= 1e-9) {
          exact = false;
          break;
        }
      }
      if (exact) return null;
    }
  }
  const lo = new Int32Array(gn);
  const hi = new Int32Array(gn);
  const alpha = new Float64Array(gn);
  if (n <= 1) return { lo, hi, alpha, length: gn };

  let j = 0;
  const t0 = times[0];
  const lastIdx = n - 1;
  const tLast = times[lastIdx];
  for (let i = 0; i < gn; i++) {
    const g = grid[i];
    if (g <= t0) {
      lo[i] = 0;
      hi[i] = 0;
      alpha[i] = 0.0;
    } else if (g >= tLast) {
      lo[i] = lastIdx;
      hi[i] = lastIdx;
      alpha[i] = 0.0;
    } else {
      while (j + 1 < n && times[j + 1] < g) j++;
      const dt = times[j + 1] - times[j];
      if (dt <= 0.0) {
        lo[i] = j;
        hi[i] = j;
        alpha[i] = 0.0;
      } else {
        lo[i] = j;
        hi[i] = j + 1;
        alpha[i] = (g - times[j]) / dt;
      }
    }
  }
  return { lo, hi, alpha, length: gn };
}

export function applyInterpTable(table, values) {
  if (table === null) {
    const out = new Float64Array(GRID_N);
    for (let i = 0; i < GRID_N; i++) out[i] = values[i];
    return out;
  }
  const gn = table.length;
  const { lo, hi, alpha } = table;
  const out = new Float64Array(gn);
  for (let i = 0; i < gn; i++) {
    const v0 = values[lo[i]];
    out[i] = v0 + alpha[i] * (values[hi[i]] - v0);
  }
  return out;
}

function reflectIndex(idx, n) {
  if (n <= 1) return 0;
  let i = idx;
  while (i < 0 || i >= n) {
    if (i < 0) i = -i;
    if (i >= n) i = 2 * n - 2 - i;
  }
  return i;
}

export function reflectPad(xs, pad) {
  const n = xs.length;
  if (pad === 0 || n <= 1) return Float64Array.from(xs);
  const out = new Float64Array(n + 2 * pad);
  for (let k = 0; k < pad; k++) {
    out[k] = xs[reflectIndex(pad - k, n)];
  }
  for (let i = 0; i < n; i++) out[pad + i] = xs[i];
  for (let k = 0; k < pad; k++) {
    out[pad + n + k] = xs[reflectIndex(n - 2 - k, n)];
  }
  return out;
}

export function reflectBoxcar(xs, width) {
  const n = xs.length;
  const pad = width >> 1;
  const padded = reflectPad(xs, pad);
  const invW = 1.0 / width;
  const pn = padded.length;
  const ps = new Float64Array(pn + 1);
  for (let i = 0; i < pn; i++) ps[i + 1] = ps[i] + padded[i];
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) out[i] = (ps[i + width] - ps[i]) * invW;
  return out;
}

export function posTrace(rSeq, gSeq, bSeq) {
  const n = rSeq.length;
  const win = 48;
  const out = new Float64Array(n);
  if (n < win) return out;

  const pr = new Float64Array(n + 1);
  const pg = new Float64Array(n + 1);
  const pb = new Float64Array(n + 1);
  const pr2 = new Float64Array(n + 1);
  const pg2 = new Float64Array(n + 1);
  const pb2 = new Float64Array(n + 1);
  const prg = new Float64Array(n + 1);
  const prb = new Float64Array(n + 1);
  const pgb = new Float64Array(n + 1);

  for (let i = 0; i < n; i++) {
    const r = rSeq[i];
    const g = gSeq[i];
    const b = bSeq[i];
    pr[i + 1] = pr[i] + r;
    pg[i + 1] = pg[i] + g;
    pb[i + 1] = pb[i] + b;
    pr2[i + 1] = pr2[i] + r * r;
    pg2[i + 1] = pg2[i] + g * g;
    pb2[i + 1] = pb2[i] + b * b;
    prg[i + 1] = prg[i] + r * g;
    prb[i + 1] = prb[i] + r * b;
    pgb[i + 1] = pgb[i] + g * b;
  }

  const invW = 1.0 / win;
  const nChunks = n - win + 1;
  const pcr = new Float64Array(nChunks + 1);
  const pcg = new Float64Array(nChunks + 1);
  const pcb = new Float64Array(nChunks + 1);
  const pc0 = new Float64Array(nChunks + 1);

  for (let w = 0; w < nChunks; w++) {
    const e = w + win;
    const mr = (pr[e] - pr[w]) * invW;
    const mg = (pg[e] - pg[w]) * invW;
    const mb = (pb[e] - pb[w]) * invW;
    const imr = mr > 1.0 ? 1.0 / mr : 1.0;
    const img = mg > 1.0 ? 1.0 / mg : 1.0;
    const imb = mb > 1.0 ? 1.0 / mb : 1.0;

    const mrn = mr * imr;
    const mgn = mg * img;
    const mbn = mb * imb;
    const ms = mgn - mbn;
    const md = mgn + mbn - 2.0 * mrn;

    const sr2 = (pr2[e] - pr2[w]) * invW * imr * imr;
    const sg2 = (pg2[e] - pg2[w]) * invW * img * img;
    const sb2 = (pb2[e] - pb2[w]) * invW * imb * imb;
    const srg = (prg[e] - prg[w]) * invW * imr * img;
    const srb = (prb[e] - prb[w]) * invW * imr * imb;
    const sgb = (pgb[e] - pgb[w]) * invW * img * imb;

    const vs = sg2 + sb2 - 2.0 * sgb - ms * ms;
    const vd = sg2 + sb2 + 4.0 * sr2 + 2.0 * sgb - 4.0 * srg - 4.0 * srb - md * md;
    const stdS = vs > 0.0 ? Math.sqrt(vs) : 0.0;
    const stdD = vd > 0.0 ? Math.sqrt(vd) : 0.0;
    const alpha = stdD > 1e-9 ? stdS / stdD : stdS * 1e9;

    pcr[w + 1] = pcr[w] + -2.0 * alpha * imr;
    pcg[w + 1] = pcg[w] + (1.0 + alpha) * img;
    pcb[w + 1] = pcb[w] + (alpha - 1.0) * imb;
    pc0[w + 1] = pc0[w] + -(ms + alpha * md);
  }

  for (let i = 0; i < n; i++) {
    const lo = i - win + 1 > 0 ? i - win + 1 : 0;
    const hi = i + 1 < nChunks ? i + 1 : nChunks;
    const dr = pcr[hi] - pcr[lo];
    const dg = pcg[hi] - pcg[lo];
    const db = pcb[hi] - pcb[lo];
    const d0 = pc0[hi] - pc0[lo];
    out[i] = (dr * rSeq[i] + dg * gSeq[i] + db * bSeq[i] + d0) * invW;
  }
  return out;
}

export function boxcar3x2Decimate3(xs) {
  const p = reflectPad(xs, 2);
  const inv9 = 1.0 / 9.0;
  const m = Math.floor(xs.length / 3);
  const out = new Float64Array(m);
  for (let j = 0; j < m; j++) {
    const i = 3 * j;
    out[j] =
      (p[i] + 2.0 * p[i + 1] + 3.0 * p[i + 2] + 2.0 * p[i + 3] + p[i + 4]) * inv9;
  }
  return out;
}

function dot(a, b) {
  let s = 0.0;
  const n = a.length;
  for (let i = 0; i < n; i++) s += a[i] * b[i];
  return s;
}

export class SpectralBasis {
  constructor(nRows = N_RS_ROWS) {
    this.nRows = nRows;
    this.hann600 = hanning(600);
    this.hann200 = hanning(200);
    let h200Pow = 0.0;
    for (let i = 0; i < 200; i++) h200Pow += this.hann200[i] * this.hann200[i];
    this.hann200Pow = h200Pow;
    this.hann100 = hanning(100);
    this.hann60 = hanning(60);
    this.hannRows = hanning(nRows);

    this._c600 = new Map();
    this._s600 = new Map();
    const bins600 = [];
    for (let k = 6; k <= 21; k++) bins600.push(k);
    for (let k = 30; k <= 210; k++) bins600.push(k);
    for (const k of bins600) {
      const w = (TWO_PI * k) / FFT_N;
      const c = new Float64Array(600);
      const s = new Float64Array(600);
      for (let n = 0; n < 600; n++) {
        c[n] = Math.cos(w * n);
        s[n] = Math.sin(w * n);
      }
      this._c600.set(k, c);
      this._s600.set(k, s);
    }

    this._c60 = new Map();
    this._s60 = new Map();
    for (let k = 36; k < 366; k++) {
      const w = (TWO_PI * k) / 900.0;
      const c = new Float64Array(60);
      const s = new Float64Array(60);
      for (let n = 0; n < 60; n++) {
        c[n] = Math.cos(w * n);
        s[n] = Math.sin(w * n);
      }
      this._c60.set(k, c);
      this._s60.set(k, s);
    }

    this.rayleighBpms = [];
    for (let k = 42; k <= 180; k += 3) this.rayleighBpms.push(k);
    this.outsideRayleighBpms = [];
    for (let k = 30; k <= 210; k += 3) this.outsideRayleighBpms.push(k);
    this.halfRayleighBpms = [];
    for (let k = 42; k <= 180; k += 6) this.halfRayleighBpms.push(k);
    this.v3BgBpms = [];
    for (let k = 42; k <= 180; k += 9) this.v3BgBpms.push(k);

    this._c200Dec = new Map();
    this._s200Dec = new Map();
    for (const k of bins600) {
      const w = (TWO_PI * k) / 600.0;
      const c = new Float64Array(200);
      const s = new Float64Array(200);
      for (let n = 0; n < 200; n++) {
        c[n] = Math.cos(w * n);
        s[n] = Math.sin(w * n);
      }
      this._c200Dec.set(k, c);
      this._s200Dec.set(k, s);
    }

    this._c100Half = new Map();
    this._s100Half = new Map();
    for (let k = 39; k <= 183; k++) {
      this._c100Half.set(k, this._c200Dec.get(k).subarray(0, 100));
      this._s100Half.set(k, this._s200Dec.get(k).subarray(0, 100));
    }

    this.fyBins = [];
    this._cy = [];
    this._sy = [];
    for (let m = 1; m <= 24; m++) {
      const fy = 0.5 * m;
      this.fyBins.push(fy);
      const wy = (TWO_PI * fy) / nRows;
      const cy = new Float64Array(nRows);
      const sy = new Float64Array(nRows);
      for (let r = 0; r < nRows; r++) {
        cy[r] = this.hannRows[r] * Math.cos(wy * r);
        sy[r] = this.hannRows[r] * Math.sin(wy * r);
      }
      this._cy.push(cy);
      this._sy.push(sy);
    }
  }

  _windowedCentered(xs, win) {
    const n = win.length;
    let sum = 0.0;
    for (let i = 0; i < n; i++) sum += xs[i];
    const m = sum / n;
    const out = new Float64Array(n);
    for (let i = 0; i < n; i++) out[i] = (xs[i] - m) * win[i];
    return out;
  }

  dft600Complex(xs, bins) {
    const w = this._windowedCentered(xs, this.hann600);
    const out = new Map();
    for (const k of bins) {
      const re = dot(w, this._c600.get(k));
      const im = -dot(w, this._s600.get(k));
      out.set(k, [re, im]);
    }
    return out;
  }

  power600(xs, bins) {
    const dec = boxcar3x2Decimate3(xs);
    const w = this._windowedCentered(dec, this.hann200);
    const out = new Map();
    for (const k of bins) {
      const re = dot(w, this._c200Dec.get(k));
      const im = dot(w, this._s200Dec.get(k));
      out.set(k, re * re + im * im);
    }
    return out;
  }

  peakAndLocalSpectrum(xs, checkOutside = false) {
    const dec = boxcar3x2Decimate3(xs);
    const w = this._windowedCentered(dec, this.hann200);
    const coarseBins = checkOutside ? this.outsideRayleighBpms : this.rayleighBpms;
    const pCoarse = new Map();
    for (const k of coarseBins) {
      const re = dot(w, this._c200Dec.get(k));
      const im = dot(w, this._s200Dec.get(k));
      pCoarse.set(k, re * re + im * im);
    }

    let bpmC = this.rayleighBpms[0];
    let bestRay = -Infinity;
    for (const k of this.rayleighBpms) {
      const v = pCoarse.get(k);
      if (v > bestRay) {
        bestRay = v;
        bpmC = k;
      }
    }

    let outC = bpmC;
    if (checkOutside) {
      let bestOut = -Infinity;
      for (const k of coarseBins) {
        const v = pCoarse.get(k);
        if (v > bestOut) {
          bestOut = v;
          outC = k;
        }
      }
    }

    const pFine = new Map(pCoarse);
    const ensureBin = (k) => {
      if (!pFine.has(k)) {
        const re = dot(w, this._c200Dec.get(k));
        const im = dot(w, this._s200Dec.get(k));
        pFine.set(k, re * re + im * im);
      }
    };

    for (let k = Math.max(42, bpmC - 4); k <= Math.min(180, bpmC + 4); k++) {
      ensureBin(k);
    }
    if (checkOutside && outC !== bpmC) {
      for (let k = Math.max(30, outC - 3); k <= Math.min(210, outC + 3); k++) {
        ensureBin(k);
      }
    }

    let bpm = Math.max(42, bpmC - 3);
    let bestBpmVal = -Infinity;
    for (let k = Math.max(42, bpmC - 3); k <= Math.min(180, bpmC + 3); k++) {
      const v = pFine.get(k);
      if (v > bestBpmVal) {
        bestBpmVal = v;
        bpm = k;
      }
    }

    let outsidePeak = bpm;
    if (checkOutside) {
      let bestAll = -Infinity;
      for (const [k, v] of pFine.entries()) {
        if (v > bestAll) {
          bestAll = v;
          outsidePeak = k;
        }
      }
    }

    const lo = Math.max(42, bpm - 3);
    const hi = Math.min(180, bpm + 3);
    let localSum = 0.0;
    let localMax = -Infinity;
    for (let k = lo; k <= hi; k++) {
      ensureBin(k);
      const v = pFine.get(k);
      localSum += v;
      if (v > localMax) localMax = v;
    }

    let raySum = 0.0;
    const rayVals = new Float64Array(this.rayleighBpms.length);
    for (let i = 0; i < this.rayleighBpms.length; i++) {
      const v = pCoarse.get(this.rayleighBpms[i]);
      rayVals[i] = v;
      raySum += v;
    }
    let total1bpm = 3.0 * raySum;
    if (total1bpm < 1e-15) total1bpm = 1e-15;
    const localE = localSum / total1bpm;
    const medRay = median(rayVals);
    const snr = localMax / (medRay > 1e-18 ? medRay : 1e-18);
    return { bpm, outsidePeak, localE, snr };
  }

  halfWindowNormalizedFromDec(decHalf, bins) {
    const w = this._windowedCentered(decHalf, this.hann100);
    let totalRay = 0.0;
    const pRay = new Map();
    for (const k of this.halfRayleighBpms) {
      const re = dot(w, this._c100Half.get(k));
      const im = dot(w, this._s100Half.get(k));
      const val = re * re + im * im;
      pRay.set(k, val);
      totalRay += val;
    }
    let denom = 6.0 * totalRay;
    if (denom < 1e-15) denom = 1e-15;
    const inv = 1.0 / denom;
    const out = new Map();
    for (const k of bins) {
      if (pRay.has(k)) {
        out.set(k, pRay.get(k) * inv);
      } else {
        const re = dot(w, this._c100Half.get(k));
        const im = dot(w, this._s100Half.get(k));
        out.set(k, (re * re + im * im) * inv);
      }
    }
    return out;
  }

  localEnergyAndSnrFromDec(dec, targetBpm) {
    const w = this._windowedCentered(dec, this.hann200);
    const pRay = new Map();
    let raySum = 0.0;
    const rayVals = new Float64Array(this.rayleighBpms.length);
    for (let i = 0; i < this.rayleighBpms.length; i++) {
      const k = this.rayleighBpms[i];
      const re = dot(w, this._c200Dec.get(k));
      const im = dot(w, this._s200Dec.get(k));
      const val = re * re + im * im;
      pRay.set(k, val);
      rayVals[i] = val;
      raySum += val;
    }
    const lo = Math.max(42, targetBpm - 3);
    const hi = Math.min(180, targetBpm + 3);
    let locSum = 0.0;
    let locMax = -Infinity;
    for (let k = lo; k <= hi; k++) {
      let val;
      if (pRay.has(k)) {
        val = pRay.get(k);
      } else {
        const re = dot(w, this._c200Dec.get(k));
        const im = dot(w, this._s200Dec.get(k));
        val = re * re + im * im;
      }
      locSum += val;
      if (val > locMax) locMax = val;
    }
    let total1bpm = 3.0 * raySum;
    if (total1bpm < 1e-15) total1bpm = 1e-15;
    const localE = locSum / total1bpm;
    const medRay = median(rayVals);
    const snr = locMax / (medRay > 1e-18 ? medRay : 1e-18);
    return [localE, snr];
  }

  localEnergyAndSnrAt(xs, targetBpm) {
    return this.localEnergyAndSnrFromDec(boxcar3x2Decimate3(xs), targetBpm);
  }

  _decimate2Fast(xs) {
    const outN = xs.length >> 1;
    const out = new Float64Array(outN);
    out[0] = 0.5 * xs[0] + 0.5 * xs[1];
    for (let j = 1; j < outN; j++) {
      const i = j << 1;
      out[j] = 0.25 * xs[i - 1] + 0.5 * xs[i] + 0.25 * xs[i + 1];
    }
    return out;
  }

  welchSegmentDfts(u, bins) {
    const ud = this._decimate2Fast(u);
    const hann = this.hann60;
    const reSegs = new Map();
    const imSegs = new Map();
    const puu = new Map();
    for (const k of bins) {
      reSegs.set(k, new Float64Array(9));
      imSegs.set(k, new Float64Array(9));
      puu.set(k, 0.0);
    }
    const wu = new Float64Array(60);
    let segIdx = 0;
    for (let start = 0; start <= 240; start += 30) {
      let mu = 0.0;
      for (let i = 0; i < 60; i++) mu += ud[start + i];
      mu /= 60.0;
      for (let i = 0; i < 60; i++) wu[i] = (ud[start + i] - mu) * hann[i];
      for (const k of bins) {
        const ure = dot(wu, this._c60.get(k));
        const uim = -dot(wu, this._s60.get(k));
        reSegs.get(k)[segIdx] = ure;
        imSegs.get(k)[segIdx] = uim;
        puu.set(k, puu.get(k) + ure * ure + uim * uim);
      }
      segIdx++;
    }
    return { reSegs, imSegs, puu };
  }

  welchMscFromDfts(uDft, vDft, bins) {
    const out = new Map();
    for (const k of bins) {
      const denom = uDft.puu.get(k) * vDft.puu.get(k);
      if (denom <= 1e-24) {
        out.set(k, 0.0);
      } else {
        const ukr = uDft.reSegs.get(k);
        const uki = uDft.imSegs.get(k);
        const vkr = vDft.reSegs.get(k);
        const vki = vDft.imSegs.get(k);
        let pRe = 0.0;
        let pIm = 0.0;
        for (let s = 0; s < 9; s++) {
          pRe += ukr[s] * vkr[s] + uki[s] * vki[s];
          pIm += uki[s] * vkr[s] - ukr[s] * vki[s];
        }
        const val = (pRe * pRe + pIm * pIm) / denom;
        out.set(k, val > 1.0 ? 1.0 : val);
      }
    }
    return out;
  }

  welchMsc(u, v, bins) {
    return this.welchMscFromDfts(
      this.welchSegmentDfts(u, bins),
      this.welchSegmentDfts(v, bins),
      bins,
    );
  }

  inbandRmsRatio(xs) {
    const dc = Math.abs(mean(xs));
    if (dc < 1e-9) return 0.0;
    const dec = boxcar3x2Decimate3(xs);
    const w = this._windowedCentered(dec, this.hann200);
    let bandEnergy = 0.0;
    for (const k of this.rayleighBpms) {
      const re = dot(w, this._c200Dec.get(k));
      const im = dot(w, this._s200Dec.get(k));
      bandEnergy += re * re + im * im;
    }
    const varInband = (2.0 * bandEnergy) / (200.0 * this.hann200Pow);
    return Math.sqrt(varInband) / dc;
  }

  rsBanding2DMetrics(rowSeries, targetBpm) {
    const nRows = rowSeries.length;
    if (nRows !== this.nRows) {
      throw new Error(`Expected ${this.nRows} RS rows, got ${nRows}`);
    }
    const hann = this.hann200;
    const decRows = new Array(nRows);
    let dcSum = 0.0;
    for (let r = 0; r < nRows; r++) {
      const raw = rowSeries[r];
      const rn = raw.length;
      let sum = 0.0;
      for (let i = 0; i < rn; i++) sum += raw[i];
      const m = sum / rn;
      dcSum += m;
      const centered = new Float64Array(rn);
      for (let i = 0; i < rn; i++) centered[i] = raw[i] - m;
      const dec = boxcar3x2Decimate3(centered);
      let dSum = 0.0;
      for (let i = 0; i < 200; i++) dSum += dec[i];
      const dm = dSum / 200.0;
      const wr = new Float64Array(200);
      for (let i = 0; i < 200; i++) wr[i] = (dec[i] - dm) * hann[i];
      decRows[r] = wr;
    }
    const dcMean = Math.abs(dcSum / nRows);

    const bgSet = new Set(this.v3BgBpms);
    const targetSet = new Set();
    const loT = Math.max(39, targetBpm - 3);
    const hiT = Math.min(183, targetBpm + 3);
    for (let k = loT; k <= hiT; k++) targetSet.add(k);

    const allSet = new Set([...bgSet, ...targetSet]);
    const allBins = Array.from(allSet).sort((a, b) => a - b);

    const aMat = new Map();
    const bMat = new Map();
    for (const k of allBins) {
      aMat.set(k, new Float64Array(nRows));
      bMat.set(k, new Float64Array(nRows));
    }

    let inbandRowEnergy = 0.0;
    for (let r = 0; r < nRows; r++) {
      const wr = decRows[r];
      for (const k of allBins) {
        const re = dot(wr, this._c200Dec.get(k));
        const im = -dot(wr, this._s200Dec.get(k));
        aMat.get(k)[r] = re;
        bMat.get(k)[r] = im;
        if (bgSet.has(k)) {
          inbandRowEnergy += re * re + im * im;
        }
      }
    }

    let inbandRmsRatio = 0.0;
    if (dcMean > 1e-9) {
      const varInband = (6.0 * inbandRowEnergy) / (nRows * 200.0 * this.hann200Pow);
      inbandRmsRatio = Math.sqrt(varInband) / dcMean;
    }

    const cyList = this._cy;
    const syList = this._sy;
    const bgPowers = [];
    let peakPower = 0.0;

    for (const k of allBins) {
      const ar = aMat.get(k);
      const br = bMat.get(k);
      const isBg = bgSet.has(k);
      const isTgt = targetSet.has(k);
      if (isTgt) {
        for (let idx = 0; idx < cyList.length; idx++) {
          const cy = cyList[idx];
          const sy = syList[idx];
          const ca = dot(ar, cy);
          const sa = dot(ar, sy);
          const cb = dot(br, cy);
          const sb = dot(br, sy);
          const pPos = (ca + sb) * (ca + sb) + (cb - sa) * (cb - sa);
          const pNeg = (ca - sb) * (ca - sb) + (cb + sa) * (cb + sa);
          if (isBg && (idx & 1)) {
            bgPowers.push(pPos, pNeg);
          }
          if (pPos > peakPower) peakPower = pPos;
          if (pNeg > peakPower) peakPower = pNeg;
        }
      } else if (isBg) {
        for (let idx = 1; idx < cyList.length; idx += 2) {
          const cy = cyList[idx];
          const sy = syList[idx];
          const ca = dot(ar, cy);
          const sa = dot(ar, sy);
          const cb = dot(br, cy);
          const sb = dot(br, sy);
          bgPowers.push(
            (ca + sb) * (ca + sb) + (cb - sa) * (cb - sa),
            (ca - sb) * (ca - sb) + (cb + sa) * (cb + sa),
          );
        }
      }
    }

    const medPower = median(bgPowers);
    if (medPower <= 1e-24) return [0.0, inbandRmsRatio];
    return [peakPower / medPower, inbandRmsRatio];
  }
}

// Neighbouring rates that tell what the background does without a lamp at the candidate rate.
const NEAR = [9, 12, 15, 18, 21, 24, 27, 30].flatMap((d) => [-d, d]);
const span = (bpm, lo, hi) => {
  const out = [];
  for (let k = Math.max(lo, bpm - 3); k <= Math.min(hi, bpm + 3); k++) out.push(k);
  return out;
};

// Strength of the brightness line at the candidate rate, and how far it stands out from neighbouring rates.
// A lamp gives a sharp line. Sensor noise, drifting light and movement do not.
export function lineAt(xs, bpm, basis = getDefaultBasis()) {
  const dc = Math.abs(mean(xs));
  if (dc < 1e-9) return { rms: 0, snr: 0 };
  const w = basis._windowedCentered(boxcar3x2Decimate3(xs), basis.hann200);
  const power = (k) => dot(w, basis._c200Dec.get(k)) ** 2 + dot(w, basis._s200Dec.get(k)) ** 2;
  const peak = Math.max(...span(bpm, 42, 180).map(power));
  const near = median(NEAR.map((d) => bpm + d).filter((k) => k >= 30 && k <= 210).map(power));
  return {
    rms: (LINE_GAIN * Math.SQRT2 * Math.sqrt(peak)) / (dc * HANN200_SUM),
    snr: peak / Math.max(near, 1e-18),
  };
}

// The same for travelling stripes: every vertical pattern is compared with itself at neighbouring rates.
export function stripesAt(rows, bpm, basis = getDefaultBasis()) {
  let dc = 0;
  const series = rows.map((row) => {
    dc += mean(row) / rows.length;
    return basis._windowedCentered(boxcar3x2Decimate3(row), basis.hann200);
  });
  if (dc < 1e-9) return [0, 0];
  const target = span(bpm, 39, 183);
  const near = NEAR.map((d) => bpm + d).filter((k) => k >= 30 && k <= 210);
  const spectrum = new Map(
    [...target, ...near].map((k) => [
      k,
      series.map((w) => [dot(w, basis._c200Dec.get(k)), -dot(w, basis._s200Dec.get(k))]),
    ]),
  );
  let best = [0, 0];
  for (let m = 0; m < basis._cy.length; m++) {
    for (const dir of [1, -1]) {
      const power = (k) => {
        let re = 0,
          im = 0;
        spectrum.get(k).forEach(([a, b], r) => {
          const c = basis._cy[m][r],
            s = dir * basis._sy[m][r];
          re += a * c + b * s;
          im += b * c - a * s;
        });
        return re * re + im * im;
      };
      const peak = Math.max(...target.map(power));
      const rms = (LINE_GAIN * Math.SQRT2 * Math.sqrt(peak)) / (dc * HANN200_SUM * HANN_ROWS_SUM);
      if (rms < 0.001) continue; // below the lowest brightness floor
      const ratio = peak / Math.max(median(near.map(power)), 1e-18);
      if (ratio >= SHARP && ratio > best[0]) best = [ratio, rms];
    }
  }
  return best;
}

let _defaultBasis = null;
export function getDefaultBasis() {
  if (!_defaultBasis) _defaultBasis = new SpectralBasis(N_RS_ROWS);
  return _defaultBasis;
}

function lumaSeries(r, g, b) {
  const n = r.length;
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    out[i] = 0.299 * r[i] + 0.587 * g[i] + 0.114 * b[i];
  }
  return out;
}

export function checkPatchHygiene(sample, resampledY) {
  const fails = [];
  if (!sample || !resampledY || resampledY.length < 7) {
    return { ok: false, fails: ["low_support"] };
  }
  const medY = sample.medianY ?? sample.median_y;
  const clippedFrac = sample.clippedFrac ?? sample.clipped_frac;
  const sobelMaxGrad = sample.sobelMaxGrad ?? sample.sobel_max_grad;
  const skinFrac = sample.skinFrac ?? sample.skin_frac;
  const validPixelCount = sample.validPixelCount ?? sample.valid_pixel_count;
  const validFrameFrac = sample.validFrameFrac ?? sample.valid_frame_frac;
  const temporalMad = sample.temporalMad ?? sample.temporal_mad;

  if (!Number.isFinite(medY) || medY < 20.0 || medY > 235.0 || clippedFrac >= 0.05) {
    fails.push("clipped");
  }
  if (!Number.isFinite(sobelMaxGrad) || sobelMaxGrad > 25.0) {
    fails.push("shadow_edge");
  }
  if (!Number.isFinite(skinFrac) || skinFrac > 0.05) {
    fails.push("skin");
  }
  if (
    !Number.isFinite(validPixelCount) ||
    validPixelCount < 256 ||
    !Number.isFinite(validFrameFrac) ||
    validFrameFrac < 0.85
  ) {
    fails.push("low_support");
  }
  if (!Number.isFinite(temporalMad) || temporalMad >= 8.0) {
    fails.push("nonstationary_mad");
  }
  if (fails.length > 0) return { ok: false, fails };

  const smooth = reflectBoxcar(resampledY, 7);
  const diffs = new Float64Array(smooth.length - 1);
  for (let i = 0; i < diffs.length; i++) {
    diffs[i] = Math.abs(smooth[i + 1] - smooth[i]);
  }
  if (percentile(diffs, 95.0) >= 3.0) {
    fails.push("nonstationary_jump");
  }
  return { ok: fails.length === 0, fails };
}

export function inVfrDangerBand(fps) {
  for (let i = 0; i < VFR_DANGER_BANDS.length; i++) {
    const [lo, hi] = VFR_DANGER_BANDS[i];
    if (lo <= fps && fps <= hi) return true;
  }
  return false;
}

export function classifyVfrDanger(times, bgYForNtsc, basis = getDefaultBasis()) {
  const dts = [];
  for (let i = 0; i < times.length - 1; i++) {
    const dt = times[i + 1] - times[i];
    if (dt > 0.0) dts.push(dt);
  }
  if (dts.length === 0) {
    return {
      danger: true,
      meta: {
        measuredFps: 0.0,
        iqrRatio: 1.0,
        bandHit: false,
        jitterHit: true,
        ntscBeatSnr: 0.0,
        ntscHit: false,
        rawMeasuredFps: 0.0,
        rawIqrRatio: 1.0,
        rawNtscBeatSnr: 0.0,
      },
    };
  }

  const medDt = median(dts);
  const measuredFps = medDt > 0.0 ? 1.0 / medDt : 0.0;
  const iqrDt = percentile(dts, 75.0) - percentile(dts, 25.0);
  const iqrRatio = medDt > 0.0 ? iqrDt / medDt : 0.0;

  const t0 = times[0];
  const subFps = [];
  for (const s0 of [0.0, 5.0, 10.0, 15.0]) {
    const subDts = [];
    for (let i = 0; i < times.length - 1; i++) {
      const rel = times[i] - t0;
      const dt = times[i + 1] - times[i];
      if (s0 <= rel && rel < s0 + 5.0 && dt > 0.0) {
        subDts.push(dt);
      }
    }
    if (subDts.length > 0) {
      const mSub = median(subDts);
      if (mSub > 0.0) subFps.push(1.0 / mSub);
    }
  }

  const bandHit =
    inVfrDangerBand(measuredFps) || subFps.some((f) => inVfrDangerBand(f));
  const jitterHit = iqrRatio > 0.03;

  let ntscBeatSnr = 0.0;
  let ntscHit = false;
  if (Math.abs(measuredFps - 29.97) < 0.02 && bgYForNtsc != null) {
    const pLow = basis.power600(bgYForNtsc, NTSC_BEAT_BINS);
    const vals = Array.from(pLow.values());
    const medP = median(vals);
    if (medP > 1e-18) {
      let maxV = -Infinity;
      for (const v of vals) if (v > maxV) maxV = v;
      ntscBeatSnr = maxV / medP;
      if (ntscBeatSnr > 4.0) ntscHit = true;
    }
  }

  const danger = bandHit || jitterHit || ntscHit;
  return {
    danger,
    meta: {
      measuredFps: roundTo(measuredFps, 4),
      iqrRatio: roundTo(iqrRatio, 5),
      bandHit,
      jitterHit,
      ntscBeatSnr: roundTo(ntscBeatSnr, 3),
      ntscHit,
      rawMeasuredFps: measuredFps,
      rawIqrRatio: iqrRatio,
      rawNtscBeatSnr: ntscBeatSnr,
    },
  };
}

function winsorize(xs) {
  const n = xs.length;
  const absVals = new Float64Array(n);
  for (let i = 0; i < n; i++) absVals[i] = Math.abs(xs[i]);
  const lim = 5.0 * median(absVals) + 1e-8;
  const out = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    const v = xs[i];
    out[i] = v > lim ? lim : v < -lim ? -lim : v;
  }
  return out;
}

function resampleRgbWithTable(table, rgbSeq) {
  const n = rgbSeq.length;
  const r = new Float64Array(n);
  const g = new Float64Array(n);
  const b = new Float64Array(n);
  for (let i = 0; i < n; i++) {
    r[i] = rgbSeq[i][0];
    g[i] = rgbSeq[i][1];
    b[i] = rgbSeq[i][2];
  }
  return [
    applyInterpTable(table, r),
    applyInterpTable(table, g),
    applyInterpTable(table, b),
  ];
}

function extractCorePosEstimate(faceResampled, basis) {
  const [r0, g0, b0] = faceResampled[0];
  const [r1, g1, b1] = faceResampled[1];
  const [r2, g2, b2] = faceResampled[2];
  const poolR = new Float64Array(GRID_N);
  const poolG = new Float64Array(GRID_N);
  const poolB = new Float64Array(GRID_N);
  for (let i = 0; i < GRID_N; i++) {
    poolR[i] = (r0[i] + r1[i] + r2[i]) / 3.0;
    poolG[i] = (g0[i] + g1[i] + g2[i]) / 3.0;
    poolB[i] = (b0[i] + b1[i] + b2[i]) / 3.0;
  }

  for (const ch of [poolR, poolG, poolB]) {
    const sm = reflectBoxcar(ch, 7);
    const diffs = new Float64Array(GRID_N - 1);
    for (let i = 0; i < GRID_N - 1; i++) diffs[i] = Math.abs(sm[i + 1] - sm[i]);
    if (percentile(diffs, 95.0) > 3.0) {
      return {
        res: { bpm: null, posBpm: null, reasons: ["color_jump"], quality: 0.0, metadata: {} },
        regTraces: [],
      };
    }
  }

  const rawTrace = posTrace(poolR, poolG, poolB);
  const amp = stdPop(rawTrace);
  const { bpm, outsidePeak, localE: pooledLocal } = basis.peakAndLocalSpectrum(
    rawTrace,
    true,
  );

  let earlyReason = null;
  if (amp < 1e-4) earlyReason = "flat";
  else if (outsidePeak < 42 || outsidePeak > 180) earlyReason = "outside_band";
  else if (bpm < 55 || bpm > 165) earlyReason = "edge";

  if (earlyReason !== null) {
    return {
      res: {
        bpm: null,
        posBpm: null,
        reasons: [earlyReason],
        quality: 0.0,
        metadata: { candidateBpm: bpm, pooledLocal: roundTo(pooledLocal, 4) },
      },
      regTraces: [],
    };
  }

  const regTraces = faceResampled.map(([r, g, b]) =>
    winsorize(posTrace(reflectBoxcar(r, 5), reflectBoxcar(g, 5), reflectBoxcar(b, 5))),
  );

  const phaseBins = [];
  for (let k = Math.max(42, bpm - 2); k <= Math.min(180, bpm + 2); k++) {
    phaseBins.push(k);
  }
  const regFfts = regTraces.map((rt) => basis.dft600Complex(rt, phaseBins));
  let maxPhase = 0.0;
  for (const k of phaseBins) {
    const z0 = regFfts[0].get(k);
    const z1 = regFfts[1].get(k);
    const z2 = regFfts[2].get(k);
    const zmRe = (z0[0] + z1[0] + z2[0]) / 3.0;
    const zmIm = (z0[1] + z1[1] + z2[1]) / 3.0;
    const powMean =
      (z0[0] * z0[0] +
        z0[1] * z0[1] +
        z1[0] * z1[0] +
        z1[1] * z1[1] +
        z2[0] * z2[0] +
        z2[1] * z2[1]) /
      3.0;
    const coh = (zmRe * zmRe + zmIm * zmIm) / (powMean > 1e-15 ? powMean : 1e-15);
    if (coh > maxPhase) maxPhase = coh;
  }

  const decRegs = regTraces.map((rt) => boxcar3x2Decimate3(rt));
  const firstSpecs = decRegs.map((dr) =>
    basis.halfWindowNormalizedFromDec(dr.subarray(0, 100), phaseBins),
  );
  const lastSpecs = decRegs.map((dr) =>
    basis.halfWindowNormalizedFromDec(dr.subarray(100, 200), phaseBins),
  );
  let supportSum = 0.0;
  for (const k of phaseBins) {
    supportSum +=
      (Math.min(firstSpecs[0].get(k), lastSpecs[0].get(k)) +
        Math.min(firstSpecs[1].get(k), lastSpecs[1].get(k)) +
        Math.min(firstSpecs[2].get(k), lastSpecs[2].get(k))) /
      3.0;
  }

  const regLocals = decRegs.map((dr) => basis.localEnergyAndSnrFromDec(dr, bpm)[0]);
  const quality = median(regLocals);
  const maxRegLocal = Math.max(regLocals[0], regLocals[1], regLocals[2]);

  let reason = null;
  if (maxPhase < 0.6 || supportSum < 0.025) reason = "unstable";
  else if (pooledLocal < 0.16) reason = "pos_disagreement";
  else if (quality < 0.065 || Math.max(pooledLocal, maxRegLocal) < 0.16) {
    reason = "weak_consensus";
  }

  return {
    res: {
      bpm: reason ? null : bpm,
      posBpm: reason ? null : bpm,
      reasons: reason ? [reason] : [],
      quality: roundTo(quality, 6),
      rawQuality: quality,
      metadata: {
        candidateBpm: bpm,
        phaseCoh: roundTo(maxPhase, 4),
        support: roundTo(supportSum, 4),
        pooledLocal: roundTo(pooledLocal, 4),
      },
    },
    regTraces,
  };
}

function maxMapValue(map) {
  let m = -Infinity;
  for (const v of map.values()) if (v > m) m = v;
  return m === -Infinity ? 0.0 : m;
}

function computeBandEvidence(bpm, faceBandTraces, validPatches, bgResRgb, bgResY, basis, onLine = false) {
  const strength = (xs) => (onLine ? lineAt(xs, bpm, basis).rms : basis.inbandRmsRatio(xs));
  const share = (xs, dc) => {
    const [e, snr] = basis.localEnergyAndSnrAt(xs, bpm);
    return onLine && lineAt(dc ? xs.map((v) => v + dc) : xs, bpm, basis).snr < SHARP ? [e, 0] : [e, snr];
  };
  const f1Bins = [];
  for (let k = Math.max(42, bpm - 3); k <= Math.min(180, bpm + 3); k++) f1Bins.push(k);
  const f2Bins = [];
  for (let k = Math.max(84, 2 * bpm - 4); k <= Math.min(360, 2 * bpm + 4); k++) {
    f2Bins.push(k);
  }
  const mscBins = [...f1Bins, ...f2Bins];
  const validSet = new Set(validPatches);
  const bands = [];

  for (const [bandIdx, lName, rName] of [
    [1, "L1", "R1"],
    [2, "L2", "R2"],
  ]) {
    const hasL = validSet.has(lName);
    const hasR = validSet.has(rName);
    if (!hasL && !hasR) continue;

    let br, bg, bb, yBg;
    if (hasL && hasR) {
      const [lr, lg, lb] = bgResRgb[lName];
      const [rr, rg, rb] = bgResRgb[rName];
      const yl = bgResY[lName];
      const yr = bgResY[rName];
      br = new Float64Array(GRID_N);
      bg = new Float64Array(GRID_N);
      bb = new Float64Array(GRID_N);
      yBg = new Float64Array(GRID_N);
      for (let i = 0; i < GRID_N; i++) {
        br[i] = 0.5 * (lr[i] + rr[i]);
        bg[i] = 0.5 * (lg[i] + rg[i]);
        bb[i] = 0.5 * (lb[i] + rb[i]);
        yBg[i] = 0.5 * (yl[i] + yr[i]);
      }
    } else if (hasL) {
      [br, bg, bb] = bgResRgb[lName];
      yBg = bgResY[lName];
    } else {
      [br, bg, bb] = bgResRgb[rName];
      yBg = bgResY[rName];
    }

    const pBg = posTrace(br, bg, bb);
    const v1Pairs = [share(yBg, 0), share(pBg, 1)];

    const pFace = faceBandTraces[bandIdx];
    const pfDft = basis.welchSegmentDfts(pFace, mscBins);
    const ybDft = basis.welchSegmentDfts(yBg, mscBins);
    const pbDft = basis.welchSegmentDfts(pBg, mscBins);
    const mscY = basis.welchMscFromDfts(pfDft, ybDft, mscBins);
    const mscP = basis.welchMscFromDfts(pfDft, pbDft, mscBins);
    // Coherence with the face counts only if the background has a line at this rate at all.
    const v2MaxMsc =
      onLine && lineAt(yBg, bpm, basis).snr < SHARP
        ? 0
        : Math.max(maxMapValue(mscY), maxMapValue(mscP));
    const v2Rms = strength(yBg);

    let lrMsc = 1.0;
    let bothSidesV1Ok = true;
    let v2LMsc = v2MaxMsc;
    let v2RMsc = v2MaxMsc;
    let v2LRms = v2Rms;
    let v2RRms = v2Rms;

    if (hasL && hasR) {
      const ylDft = basis.welchSegmentDfts(bgResY[lName], f1Bins);
      const yrDft = basis.welchSegmentDfts(bgResY[rName], f1Bins);
      lrMsc = maxMapValue(basis.welchMscFromDfts(ylDft, yrDft, f1Bins));
      if (lrMsc < 0.45) {
        const [, snrL] = basis.localEnergyAndSnrAt(bgResY[lName], bpm);
        const [, snrR] = basis.localEnergyAndSnrAt(bgResY[rName], bpm);
        bothSidesV1Ok = snrL >= 4.0 && snrR >= 4.0;
        v2LMsc = maxMapValue(basis.welchMscFromDfts(pfDft, ylDft, f1Bins));
        v2RMsc = maxMapValue(basis.welchMscFromDfts(pfDft, yrDft, f1Bins));
        v2LRms = strength(bgResY[lName]);
        v2RRms = strength(bgResY[rName]);
      }
    }

    bands.push({
      hasL,
      hasR,
      v1Pairs,
      v2MaxMsc,
      v2Rms,
      lrMsc,
      bothSidesV1Ok,
      v2LMsc,
      v2RMsc,
      v2LRms,
      v2RRms,
    });
  }
  return bands;
}

export function applyVetoDecisions(
  { candidateBpm, validPatches, bgUnavailable, vfrDangerRaw, vfrMeta, bands, rsRatio, rsRms },
  config = UNIFIED_FLOOR_CONFIG,
) {
  const vfrDanger = config.enableV4Tightening ? vfrDangerRaw : false;
  const meta = {
    bgValidPatches: [...validPatches],
    bgUnavailable,
    measuredFps: vfrMeta.measuredFps,
    iqrRatio: vfrMeta.iqrRatio,
    vfrDanger,
    vfrDangerRaw,
    ntscBeatSnr: vfrMeta.ntscBeatSnr,
    v1MaxSnr: 0.0,
    v1MaxE: 0.0,
    bgMscAtBpm: 0.0,
    rsBandSnrAtBpm: roundTo(rsRatio, 3),
    rsBandInbandRms: roundTo(rsRms, 5),
    vetoTriggers: [],
    rawMetrics: {
      measuredFps: vfrMeta.rawMeasuredFps,
      iqrRatio: vfrMeta.rawIqrRatio,
      ntscBeatSnr: vfrMeta.rawNtscBeatSnr,
      v1MaxSnr: 0.0,
      v1MaxE: 0.0,
      bgMscAtBpm: 0.0,
      rsBandSnrAtBpm: rsRatio,
      rsBandInbandRms: rsRms,
    },
  };

  if (candidateBpm == null || !Number.isFinite(candidateBpm)) {
    return { vetoed: false, triggers: [], meta };
  }

  const v1EThr = vfrDanger ? 0.12 : 0.18;
  const v1SnrThr = vfrDanger ? 5.0 : 8.0;
  const v1RmsThr = vfrDanger ? config.v1RmsFloorVfr : config.v1RmsFloorNominal;
  const v2MscThr = vfrDanger ? 0.48 : 0.62;
  const v2RmsThr = vfrDanger ? 0.001 : 0.0015;
  const v3SnrThr = vfrDanger ? config.v3RatioVfr : config.v3RatioNominal;
  const v3RmsThr = vfrDanger ? config.v3RmsFloorVfr : config.v3RmsFloorNominal;

  let v1Triggered = false;
  let v2Triggered = false;
  let maxV1Snr = 0.0;
  let maxV1E = 0.0;
  let maxV2Msc = 0.0;

  for (const b of bands) {
    if (config.enableV1) {
      const bothV1Sym =
        v1RmsThr > 0.0
          ? b.bothSidesV1Ok && b.v2LRms >= v1RmsThr && b.v2RRms >= v1RmsThr
          : b.bothSidesV1Ok;
      const symV1 = !(b.hasL && b.hasR) || b.lrMsc >= 0.45 || bothV1Sym;
      for (const [eBg, snrBg] of b.v1Pairs) {
        if (snrBg > maxV1Snr) maxV1Snr = snrBg;
        if (eBg > maxV1E) maxV1E = eBg;
        if (eBg >= v1EThr && snrBg >= v1SnrThr && b.v2Rms >= v1RmsThr && symV1) {
          v1Triggered = true;
        }
      }
    }

    if (config.enableV2) {
      if (b.v2MaxMsc > maxV2Msc) maxV2Msc = b.v2MaxMsc;
      if (b.v2MaxMsc >= v2MscThr && b.v2Rms >= v2RmsThr) {
        if (!config.v2BilateralGuard || !(b.hasL && b.hasR) || b.lrMsc >= 0.45) {
          v2Triggered = true;
        } else if (
          b.v2LMsc >= v2MscThr &&
          b.v2LRms >= v2RmsThr &&
          b.v2RMsc >= v2MscThr &&
          b.v2RRms >= v2RmsThr
        ) {
          v2Triggered = true;
        }
      }
    }
  }

  const triggers = [];
  if (v1Triggered) triggers.push("flicker_bg_peak");
  if (v2Triggered) triggers.push("flicker_bg_msc");
  if (config.enableV3 && rsRatio >= v3SnrThr && rsRms >= v3RmsThr) {
    triggers.push("flicker_rs_banding");
  }

  meta.v1MaxSnr = roundTo(maxV1Snr, 3);
  meta.v1MaxE = roundTo(maxV1E, 4);
  meta.bgMscAtBpm = roundTo(maxV2Msc, 4);
  meta.vetoTriggers = [...triggers];
  meta.rawMetrics.v1MaxSnr = maxV1Snr;
  meta.rawMetrics.v1MaxE = maxV1E;
  meta.rawMetrics.bgMscAtBpm = maxV2Msc;

  return { vetoed: triggers.length > 0, triggers, meta };
}

// Exact Python-parity full window evaluator matching 923f375:veto.py::estimate_with_veto.
export function evaluateWindowVeto(
  window,
  config = UNIFIED_FLOOR_CONFIG,
  basis = getDefaultBasis(),
) {
  const times = window.times;
  const faceRgb = window.faceRgb ?? window.face_rgb;
  const bgAlignedRgb = window.bgAlignedRgb ?? window.bg_aligned_rgb;
  const bgHygiene = window.bgHygiene ?? window.bg_hygiene;
  const rsRowLuma = window.rsRowLuma ?? window.rs_row_luma;

  const table = buildInterpTable(GRID, times);
  const faceRes = faceRgb.map((roi) => resampleRgbWithTable(table, roi));
  const { res: posRes, regTraces } = extractCorePosEstimate(faceRes, basis);

  const bgResRgb = {};
  const bgResY = {};
  const validPatches = [];
  for (const name of PATCH_NAMES) {
    const [r, g, b] = resampleRgbWithTable(table, bgAlignedRgb[name]);
    const y = lumaSeries(r, g, b);
    bgResRgb[name] = [r, g, b];
    bgResY[name] = y;
    const { ok } = checkPatchHygiene(bgHygiene[name], y);
    if (ok) validPatches.push(name);
  }

  const bgUnavailable = validPatches.length < 1;
  let ntscY = null;
  if (!bgUnavailable) {
    const invV = 1.0 / validPatches.length;
    ntscY = new Float64Array(GRID_N);
    for (let i = 0; i < GRID_N; i++) {
      let s = 0.0;
      for (const p of validPatches) s += bgResY[p][i];
      ntscY[i] = s * invV;
    }
  }

  const { danger: vfrDangerRaw, meta: vfrMeta } = classifyVfrDanger(times, ntscY, basis);

  let bands = [];
  let rsRatio = 0.0;
  let rsRms = 0.0;
  if (posRes.bpm != null) {
    const cheekAvg = new Float64Array(GRID_N);
    for (let i = 0; i < GRID_N; i++) {
      cheekAvg[i] = 0.5 * (regTraces[1][i] + regTraces[2][i]);
    }
    const faceBandTraces = { 1: regTraces[0], 2: cheekAvg };
    bands = computeBandEvidence(
      posRes.bpm,
      faceBandTraces,
      validPatches,
      bgResRgb,
      bgResY,
      basis,
    );
    const rsResampled = rsRowLuma.map((row) => applyInterpTable(table, row));
    [rsRatio, rsRms] = basis.rsBanding2DMetrics(rsResampled, posRes.bpm);
  }

  const decision = applyVetoDecisions(
    {
      candidateBpm: posRes.bpm,
      validPatches,
      bgUnavailable,
      vfrDangerRaw,
      vfrMeta,
      bands,
      rsRatio,
      rsRms,
    },
    config,
  );

  const combinedMeta = { ...posRes.metadata, ...decision.meta };
  if (posRes.bpm == null) {
    return {
      bpm: null,
      posBpm: null,
      reasons: [...posRes.reasons],
      quality: posRes.quality,
      rawQuality: posRes.rawQuality ?? posRes.quality,
      metadata: combinedMeta,
    };
  }
  if (decision.vetoed) {
    return {
      bpm: null,
      posBpm: null,
      reasons: decision.triggers,
      quality: posRes.quality,
      rawQuality: posRes.rawQuality ?? posRes.quality,
      metadata: combinedMeta,
    };
  }
  return {
    bpm: posRes.bpm,
    posBpm: posRes.posBpm,
    reasons: [],
    quality: posRes.quality,
    rawQuality: posRes.rawQuality ?? posRes.quality,
    metadata: combinedMeta,
  };
}

// Non-intrusive browser preflight helper called by camera.js on resampled 20 s windows.
// Strictly fails open to bgUnavailable when non-skin background strips are occluded or missing.
export function evaluateFlickerPreflight(
  {
    candidateBpm,
    timesSec,
    faceRgbResampled,
    bgAlignedRgbResampled,
    bgHygiene,
    rsRowLumaResampled = null,
    rsAvailable = false,
  },
  config = UNIFIED_FLOOR_CONFIG,
  basis = getDefaultBasis(),
) {
  const bgResRgb = {};
  const bgResY = {};
  const validPatches = [];

  if (bgAlignedRgbResampled && bgHygiene) {
    for (const name of PATCH_NAMES) {
      const rgb = bgAlignedRgbResampled[name];
      const hyg = bgHygiene[name];
      if (!rgb || !hyg) continue;
      const [r, g, b] = rgb;
      if (r.length !== GRID_N || g.length !== GRID_N || b.length !== GRID_N) continue;
      const y = lumaSeries(r, g, b);
      bgResRgb[name] = [r, g, b];
      bgResY[name] = y;
      const { ok } = checkPatchHygiene(hyg, y);
      if (ok) validPatches.push(name);
    }
  }

  const bgUnavailable = validPatches.length < 1;
  let ntscY = null;
  if (!bgUnavailable) {
    const invV = 1.0 / validPatches.length;
    ntscY = new Float64Array(GRID_N);
    for (let i = 0; i < GRID_N; i++) {
      let s = 0.0;
      for (const p of validPatches) s += bgResY[p][i];
      ntscY[i] = s * invV;
    }
  }

  const { danger: vfrDangerRaw, meta: vfrMeta } = classifyVfrDanger(
    timesSec || GRID,
    ntscY,
    basis,
  );

  const validBpm =
    candidateBpm != null && Number.isFinite(candidateBpm)
      ? Math.round(candidateBpm)
      : null;
  const inRangeBpm =
    validBpm != null && validBpm >= BPM_MIN && validBpm <= BPM_MAX ? validBpm : null;

  let bands = [];
  let rsRatio = 0.0;
  let rsRms = 0.0;

  if (inRangeBpm != null) {
    if (!bgUnavailable && faceRgbResampled && faceRgbResampled.length === 3) {
      const regTraces = faceRgbResampled.map(([r, g, b]) =>
        winsorize(posTrace(reflectBoxcar(r, 5), reflectBoxcar(g, 5), reflectBoxcar(b, 5))),
      );
      const cheekAvg = new Float64Array(GRID_N);
      for (let i = 0; i < GRID_N; i++) {
        cheekAvg[i] = 0.5 * (regTraces[1][i] + regTraces[2][i]);
      }
      bands = computeBandEvidence(
        inRangeBpm,
        { 1: regTraces[0], 2: cheekAvg },
        validPatches,
        bgResRgb,
        bgResY,
        basis,
        true,
      );
    }

    if (
      rsAvailable &&
      Array.isArray(rsRowLumaResampled) &&
      rsRowLumaResampled.length === N_RS_ROWS
    ) {
      [rsRatio, rsRms] = stripesAt(rsRowLumaResampled, inRangeBpm, basis);
    }
  }

  const decision = applyVetoDecisions(
    {
      candidateBpm: inRangeBpm,
      validPatches,
      bgUnavailable,
      vfrDangerRaw,
      vfrMeta,
      bands,
      rsRatio,
      rsRms,
    },
    config,
  );

  const status = decision.vetoed
    ? "vetoed"
    : bgUnavailable
      ? "bg_unavailable"
      : "clear";

  return {
    status,
    vetoed: decision.vetoed,
    triggers: decision.triggers,
    reason: decision.triggers[0] || null,
    metadata: decision.meta,
  };
}
