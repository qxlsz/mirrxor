// Browser-native float32 temporal neural rPPG inference runtime.
// Supports:
//  1. Built-in enhanced multi-ROI POS/CHROM baseline (zero external weights)
//  2. Frozen Pulse v0.4 35-feature float32 ranker (exact parity with macpulse/)
//  3. BloodTorch-style float32 temporal neural models (Conv1D / Norm / Linear / Freq head)
// Strictly fail-closed on NaN/Inf inputs, weights, activations, or scores.
// Zero third-party CDNs or network calls unless the user explicitly loads a configured URL.

export const BPM_MIN = 42;
export const BPM_MAX = 180;
export const BPM_COUNT = BPM_MAX - BPM_MIN + 1; // 139
export const BPM_AXIS = Int16Array.from({ length: BPM_COUNT }, (_, i) => BPM_MIN + i);
export const WINDOW_SAMPLES = 600; // 20 s @ 30 Hz
export const FFT_SIZE = 1800; // 30 Hz -> bin k === k BPM

const MAX_BUNDLE_BYTES = 16 * 1024 * 1024;
const MAD_TO_STD_DIFF = 0.6744897501960817 * Math.SQRT2;
const AWB_SCALES = [
  [6, [0.022, 0.022, 0.035, 0.035]],
  [10, [0.02, 0.02, 0.032, 0.03]],
];
const AWB_W_EDGE = 3;
const AWB_EDGE_LIMITS = [0.04, 0.04, 0.065];
const AWB_Z_3ROI = 3.8;
const AWB_Z_2ROI = 4.6;

const BASE_GATES = [0.005, 0.4, 0.012, 0.12, 0.04, 63, 0.12];
const V04_GATES = [0.12, 0.025, 0.15, 0.03];

const TILT_F32 = Float32Array.from({ length: BPM_COUNT }, (_, i) =>
  Math.fround(Math.min(1.5, Math.max(0.4, (BPM_MIN + i) / 90))),
);

const HANN_600 = Float64Array.from(
  { length: 600 },
  (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / 599),
);
const HANN_300 = Float64Array.from(
  { length: 300 },
  (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / 299),
);
const HANN_60 = Float64Array.from(
  { length: 60 },
  (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / 59),
);

// Mixed-radix FFT for N = 1800 (2^3 * 3^2 * 5^2) with exact parity vs numpy.fft.rfft.
const FFT_FACTORS = [2, 2, 2, 3, 3, 5, 5];
const fftReA = new Float64Array(FFT_SIZE);
const fftImA = new Float64Array(FFT_SIZE);
const fftReB = new Float64Array(FFT_SIZE);
const fftImB = new Float64Array(FFT_SIZE);

function complexFFT1800(inRe) {
  let srcRe = fftReA;
  let srcIm = fftImA;
  let dstRe = fftReB;
  let dstIm = fftImB;
  srcRe.fill(0);
  srcIm.fill(0);
  const len = Math.min(inRe.length, FFT_SIZE);
  for (let i = 0; i < len; i++) srcRe[i] = inRe[i];

  let stride = 1;
  for (let f = 0; f < FFT_FACTORS.length; f++) {
    const radix = FFT_FACTORS[f];
    const m = FFT_SIZE / (radix * stride);
    const angleStep = (-2 * Math.PI) / (radix * stride);

    for (let j = 0; j < stride; j++) {
      for (let k = 0; k < m; k++) {
        // Compute radix-r DFT across r = 0..radix-1
        const baseOut = j + k * stride * radix;
        if (radix === 2) {
          const idx0 = j + k * stride;
          const idx1 = idx0 + m * stride;
          const aRe = srcRe[idx0],
            aIm = srcIm[idx0];
          const ang = angleStep * j;
          const c = Math.cos(ang),
            s = Math.sin(ang);
          const bRe = srcRe[idx1] * c - srcIm[idx1] * s;
          const bIm = srcRe[idx1] * s + srcIm[idx1] * c;
          dstRe[baseOut] = aRe + bRe;
          dstIm[baseOut] = aIm + bIm;
          dstRe[baseOut + stride] = aRe - bRe;
          dstIm[baseOut + stride] = aIm - bIm;
        } else {
          // General small radix (3 or 5)
          const tRe = new Float64Array(radix);
          const tIm = new Float64Array(radix);
          for (let r = 0; r < radix; r++) {
            const idx = j + (k + r * m) * stride;
            const ang = angleStep * j * r;
            const c = Math.cos(ang),
              s = Math.sin(ang);
            tRe[r] = srcRe[idx] * c - srcIm[idx] * s;
            tIm[r] = srcRe[idx] * s + srcIm[idx] * c;
          }
          const subStep = (-2 * Math.PI) / radix;
          for (let p = 0; p < radix; p++) {
            let sumRe = tRe[0];
            let sumIm = tIm[0];
            for (let r = 1; r < radix; r++) {
              const ang = subStep * p * r;
              const c = Math.cos(ang),
                s = Math.sin(ang);
              sumRe += tRe[r] * c - tIm[r] * s;
              sumIm += tRe[r] * s + tIm[r] * c;
            }
            dstRe[baseOut + p * stride] = sumRe;
            dstIm[baseOut + p * stride] = sumIm;
          }
        }
      }
    }
    stride *= radix;
    const tmpRe = srcRe;
    srcRe = dstRe;
    dstRe = tmpRe;
    const tmpIm = srcIm;
    srcIm = dstIm;
    dstIm = tmpIm;
  }

  return { re: srcRe, im: srcIm };
}

function allFiniteArray(arr) {
  if (!arr || typeof arr.length !== "number") return false;
  for (let i = 0; i < arr.length; i++) {
    if (!Number.isFinite(arr[i])) return false;
  }
  return true;
}

function isValidRgbWindow(rgb) {
  if (!Array.isArray(rgb) || rgb.length !== WINDOW_SAMPLES) return false;
  for (let t = 0; t < WINDOW_SAMPLES; t++) {
    const frame = rgb[t];
    if (!Array.isArray(frame) || frame.length !== 3) return false;
    for (let r = 0; r < 3; r++) {
      const c = frame[r];
      if (
        !c ||
        c.length !== 3 ||
        !Number.isFinite(c[0]) ||
        !Number.isFinite(c[1]) ||
        !Number.isFinite(c[2]) ||
        c[0] < 0 ||
        c[0] > 255 ||
        c[1] < 0 ||
        c[1] > 255 ||
        c[2] < 0 ||
        c[2] > 255
      ) {
        return false;
      }
    }
  }
  return true;
}

function medianSorted(sorted) {
  const n = sorted.length;
  if (n === 0) return NaN;
  const mid = n >> 1;
  return n & 1 ? sorted[mid] : 0.5 * (sorted[mid - 1] + sorted[mid]);
}

function median(values) {
  const copy = Float64Array.from(values);
  copy.sort();
  return medianSorted(copy);
}

function percentile(values, q) {
  const copy = Float64Array.from(values);
  copy.sort();
  const n = copy.length;
  if (n === 0) return NaN;
  const pos = (q / 100) * (n - 1);
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  return copy[lo] + (pos - lo) * (copy[hi] - copy[lo]);
}

function mean1d(arr) {
  let s = 0;
  for (let i = 0; i < arr.length; i++) s += arr[i];
  return s / arr.length;
}

function std1d(arr) {
  const m = mean1d(arr);
  let s = 0;
  for (let i = 0; i < arr.length; i++) {
    const d = arr[i] - m;
    s += d * d;
  }
  return Math.sqrt(s / arr.length);
}

// Reflect indexing matching numpy.pad(..., mode="reflect").
function reflectIndex(i, n) {
  while (i < 0 || i >= n) {
    if (i < 0) i = -i;
    if (i >= n) i = 2 * n - 2 - i;
  }
  return i;
}

function awbQuorumTriggered(step, mLen, numCh, sigmaStep, absLimits) {
  if (mLen <= 0) return false;
  for (let c = 0; c < numCh; c++) {
    const lim = absLimits[c];
    const thr30 = Math.max(lim, AWB_Z_3ROI * sigmaStep[c * 3]);
    const thr31 = Math.max(lim, AWB_Z_3ROI * sigmaStep[c * 3 + 1]);
    const thr32 = Math.max(lim, AWB_Z_3ROI * sigmaStep[c * 3 + 2]);
    const thr20 = Math.max(lim, AWB_Z_2ROI * sigmaStep[c * 3]);
    const thr21 = Math.max(lim, AWB_Z_2ROI * sigmaStep[c * 3 + 1]);
    const thr22 = Math.max(lim, AWB_Z_2ROI * sigmaStep[c * 3 + 2]);
    for (let i = 0; i < mLen; i++) {
      const off = (i * numCh + c) * 3;
      const v0 = step[off],
        v1 = step[off + 1],
        v2 = step[off + 2];
      if (v0 > thr30 && v1 > thr31 && v2 > thr32) return true;
      if (v0 < -thr30 && v1 < -thr31 && v2 < -thr32) return true;
      const p2 = (v0 > thr20 ? 1 : 0) + (v1 > thr21 ? 1 : 0) + (v2 > thr22 ? 1 : 0);
      if (p2 >= 2) return true;
      const n2 = (v0 < -thr20 ? 1 : 0) + (v1 < -thr21 ? 1 : 0) + (v2 < -thr22 ? 1 : 0);
      if (n2 >= 2) return true;
    }
  }
  return false;
}

function computeAwbPrefixAndSigma(rgb) {
  if (!Array.isArray(rgb) || rgb.length === 0) return { invalid: true };
  const tLen = rgb.length;
  for (let t = 0; t < tLen; t++) {
    const frame = rgb[t];
    if (!Array.isArray(frame) || frame.length !== 3) return { invalid: true };
    for (let r = 0; r < 3; r++) {
      const c = frame[r];
      if (
        !c ||
        c.length !== 3 ||
        !Number.isFinite(c[0]) ||
        !Number.isFinite(c[1]) ||
        !Number.isFinite(c[2])
      ) {
        return { invalid: true };
      }
    }
  }
  if (tLen < 2 * AWB_W_EDGE) return { invalid: false, short: true, tLen };

  // ch[t * 12 + c * 3 + r] for c in 0..3 (ln R/G, ln B/G, ln R/B, ln G), r in 0..2
  const ch = new Float64Array(tLen * 12);
  for (let t = 0; t < tLen; t++) {
    const base = t * 12;
    for (let r = 0; r < 3; r++) {
      const lr = Math.log(Math.max(rgb[t][r][0], 1));
      const lg = Math.log(Math.max(rgb[t][r][1], 1));
      const lb = Math.log(Math.max(rgb[t][r][2], 1));
      ch[base + r] = lr - lg;
      ch[base + 3 + r] = lb - lg;
      ch[base + 6 + r] = lr - lb;
      ch[base + 9 + r] = lg;
    }
  }

  // VFR-safe max(lag-1, lag-2) MAD noise estimate per (channel, roi)
  const sigma = new Float64Array(12);
  const diffs1 = new Float64Array(tLen - 1);
  const diffs2 = tLen >= 4 ? new Float64Array(tLen - 2) : null;
  for (let k = 0; k < 12; k++) {
    for (let t = 0; t < tLen - 1; t++) {
      diffs1[t] = ch[(t + 1) * 12 + k] - ch[t * 12 + k];
    }
    const med1 = median(diffs1);
    for (let t = 0; t < diffs1.length; t++) diffs1[t] = Math.abs(diffs1[t] - med1);
    const s1 = median(diffs1) / MAD_TO_STD_DIFF;

    let s2 = s1;
    if (diffs2) {
      for (let t = 0; t < tLen - 2; t++) {
        diffs2[t] = ch[(t + 2) * 12 + k] - ch[t * 12 + k];
      }
      const med2 = median(diffs2);
      for (let t = 0; t < diffs2.length; t++) diffs2[t] = Math.abs(diffs2[t] - med2);
      s2 = median(diffs2) / MAD_TO_STD_DIFF;
    }
    sigma[k] = Math.max(s1, s2, 1e-4);
  }

  // Shared prefix sum cs[(tLen + 1) * 12]
  const cs = new Float64Array((tLen + 1) * 12);
  for (let t = 0; t < tLen; t++) {
    const prev = t * 12;
    const next = (t + 1) * 12;
    for (let k = 0; k < 12; k++) cs[next + k] = cs[prev + k] + ch[prev + k];
  }

  return { invalid: false, short: false, tLen, sigma, cs };
}

function computeAwbRampCancelledStep(cs, tLen, w) {
  const boxLen = tLen - w + 1;
  const mLen = boxLen - w;
  if (mLen <= 0) return { mLen: 0, step: new Float64Array(0) };
  const invW = 1 / w;
  const m = new Float64Array(boxLen * 12);
  for (let i = 0; i < boxLen; i++) {
    const a = i * 12;
    const b = (i + w) * 12;
    for (let k = 0; k < 12; k++) m[a + k] = (cs[b + k] - cs[a + k]) * invW;
  }
  const step = new Float64Array(mLen * 12);
  // Flanking slices require boxLen >= 3 * w (mLen >= 2 * w); fall back to center on ultra-short slices.
  const canCancelRamp = mLen >= 2 * w;
  for (let i = 0; i < mLen; i++) {
    for (let k = 0; k < 12; k++) {
      const center = m[(i + w) * 12 + k] - m[i * 12 + k];
      if (!canCancelRamp) {
        step[i * 12 + k] = center;
      } else {
        let flank;
        if (i < w) {
          flank = m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k];
        } else if (i >= mLen - w) {
          flank = m[i * 12 + k] - m[(i - w) * 12 + k];
        } else {
          flank =
            0.5 *
            (m[i * 12 + k] -
              m[(i - w) * 12 + k] +
              (m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k]));
        }
        const signC = center > 0 ? 1 : center < 0 ? -1 : 0;
        const ramp = Math.max(0, signC * flank);
        step[i * 12 + k] = signC * Math.max(0, Math.abs(center) - ramp);
      }
    }
  }
  return { mLen, step };
}

function computeAwbEdgeStep(cs, tLen) {
  const wE = AWB_W_EDGE;
  const wMin = AWB_SCALES[0][0];
  const eIdxSet = new Set();
  for (let i = wE; i < Math.min(wMin + 1, tLen - wE + 1); i++) eIdxSet.add(i);
  for (let i = Math.max(wE, tLen - wMin); i < tLen - wE + 1; i++) eIdxSet.add(i);
  const eIdx = [...eIdxSet].sort((a, b) => a - b);
  const invWE = 1 / wE;
  const mELen = tLen - wE + 1;
  const mE = new Float64Array(mELen * 9);
  for (let i = 0; i < mELen; i++) {
    const a = i * 12;
    const b = (i + wE) * 12;
    const o = i * 9;
    for (let k = 0; k < 9; k++) mE[o + k] = (cs[b + k] - cs[a + k]) * invWE;
  }
  const stepE = new Float64Array(eIdx.length * 9);
  for (let j = 0; j < eIdx.length; j++) {
    const idx = eIdx[j];
    const a = idx * 9;
    const b = (idx - wE) * 9;
    const o = j * 9;
    for (let k = 0; k < 9; k++) stepE[o + k] = mE[a + k] - mE[b + k];
  }
  return { count: eIdx.length, stepE };
}

// Closely coupled numerical helper exposing AWB intermediate arrays for cross-language parity verification.
export function computeAwbStepMetrics(rgb) {
  const prep = computeAwbPrefixAndSigma(rgb);
  if (prep.invalid) return { triggered: true, invalid: true, sigma: null, scales: [], edge: null };
  if (prep.short) return { triggered: false, invalid: false, sigma: null, scales: [], edge: null };
  const { tLen, sigma, cs } = prep;
  let triggered = false;
  const scales = [];
  for (const [w, lims] of AWB_SCALES) {
    const { mLen, step } = computeAwbRampCancelledStep(cs, tLen, w);
    const scaleFactor = Math.sqrt(2 / w);
    const sigmaStep = new Float64Array(12);
    for (let k = 0; k < 12; k++) sigmaStep[k] = sigma[k] * scaleFactor;
    const scaleTriggered = awbQuorumTriggered(step, mLen, 4, sigmaStep, lims);
    if (scaleTriggered) triggered = true;
    scales.push({ w, mLen, step, sigmaStep, triggered: scaleTriggered });
  }
  const { count, stepE } = computeAwbEdgeStep(cs, tLen);
  const edgeFactor = Math.sqrt(2 / AWB_W_EDGE);
  const sigmaE = new Float64Array(9);
  for (let k = 0; k < 9; k++) sigmaE[k] = sigma[k] * edgeFactor;
  const edgeTriggered = awbQuorumTriggered(stepE, count, 3, sigmaE, AWB_EDGE_LIMITS);
  if (edgeTriggered) triggered = true;
  return {
    triggered,
    invalid: false,
    sigma,
    scales,
    edge: { w: AWB_W_EDGE, count, step: stepE, sigmaStep: sigmaE, triggered: edgeTriggered },
  };
}

// Exact JS port of macpulse/features.py::detect_awb_step (awb_coherent_v2_dual).
// Fails closed (true) on non-finite or malformed RGB arrays.
export function detectAwbStep(rgb) {
  const prep = computeAwbPrefixAndSigma(rgb);
  if (prep.invalid) return true;
  if (prep.short) return false;
  const { tLen, sigma, cs } = prep;

  for (const [w, lims] of AWB_SCALES) {
    const { mLen, step } = computeAwbRampCancelledStep(cs, tLen, w);
    if (mLen <= 0) continue;
    const scaleFactor = Math.sqrt(2 / w);
    const sigmaStep = new Float64Array(12);
    for (let k = 0; k < 12; k++) sigmaStep[k] = sigma[k] * scaleFactor;
    if (awbQuorumTriggered(step, mLen, 4, sigmaStep, lims)) return true;
  }

  // Edge guard (w = 3)
  const { count, stepE } = computeAwbEdgeStep(cs, tLen);
  const edgeFactor = Math.sqrt(2 / AWB_W_EDGE);
  const sigmaE = new Float64Array(9);
  for (let k = 0; k < 9; k++) sigmaE[k] = sigma[k] * edgeFactor;
  return awbQuorumTriggered(stepE, count, 3, sigmaE, AWB_EDGE_LIMITS);
}

// Sustained AWB / auto-exposure step detector for the built-in POS/CHROM baseline:
// catches color-temperature steps in ln(R/B) immediately AND catches sustained
// 1-second baseline steps in ln(R/G), ln(B/G), ln(G) without false-triggering on
// high-amplitude synthetic periodic green waves (e.g. 60-120 BPM sine fixtures).
export function detectBuiltinAwbStep(rgb) {
  if (!isValidRgbWindow(rgb)) return true;
  const n = rgb.length;
  // 1. Color temperature ln(R/B) fast step check (w = 6, 10)
  const rb = new Float64Array(n * 3);
  const gLog = new Float64Array(n * 3);
  const rgLog = new Float64Array(n * 3);
  for (let t = 0; t < n; t++) {
    for (let r = 0; r < 3; r++) {
      const lr = Math.log(Math.max(rgb[t][r][0], 1));
      const lg = Math.log(Math.max(rgb[t][r][1], 1));
      const lb = Math.log(Math.max(rgb[t][r][2], 1));
      rb[t * 3 + r] = lr - lb;
      gLog[t * 3 + r] = lg;
      rgLog[t * 3 + r] = lr - lg;
    }
  }
  const hasCoherentStep = (series, w, limit) => {
    const cs = new Float64Array((n + 1) * 3);
    for (let t = 0; t < n; t++) {
      for (let r = 0; r < 3; r++) cs[(t + 1) * 3 + r] = cs[t * 3 + r] + series[t * 3 + r];
    }
    const invW = 1 / w;
    for (let i = w; i + w <= n; i++) {
      let pos = 0,
        neg = 0;
      for (let r = 0; r < 3; r++) {
        const before = (cs[i * 3 + r] - cs[(i - w) * 3 + r]) * invW;
        const after = (cs[(i + w) * 3 + r] - cs[i * 3 + r]) * invW;
        const diff = after - before;
        if (diff > limit) pos++;
        else if (diff < -limit) neg++;
      }
      if (pos >= 2 || neg >= 2) return true;
    }
    return false;
  };
  if (hasCoherentStep(rb, 6, 0.035) || hasCoherentStep(rb, 10, 0.032)) return true;
  // 2. Sustained 1-second (30-sample) baseline step in exposure ln(G) or tint ln(R/G)
  if (hasCoherentStep(gLog, 30, 0.04) || hasCoherentStep(rgLog, 30, 0.035)) return true;
  return false;
}

// 48-sample overlapping POS at 30 Hz (exact match to macpulse/features.py::pos).
export function posSignal(colors) {
  const n = colors.length;
  const out = new Float64Array(n);
  const s = new Float64Array(48);
  const d = new Float64Array(48);
  for (let i = 0; i + 48 <= n; i++) {
    let mr = 0,
      mg = 0,
      mb = 0;
    for (let k = 0; k < 48; k++) {
      mr += colors[i + k][0];
      mg += colors[i + k][1];
      mb += colors[i + k][2];
    }
    mr = Math.max(mr / 48, 1);
    mg = Math.max(mg / 48, 1);
    mb = Math.max(mb / 48, 1);
    let ms = 0,
      md = 0;
    for (let k = 0; k < 48; k++) {
      const r = colors[i + k][0] / mr;
      const g = colors[i + k][1] / mg;
      const b = colors[i + k][2] / mb;
      const sk = g - b;
      const dk = g + b - 2 * r;
      s[k] = sk;
      d[k] = dk;
      ms += sk;
      md += dk;
    }
    ms /= 48;
    md /= 48;
    let vs = 0,
      vd = 0;
    for (let k = 0; k < 48; k++) {
      vs += (s[k] - ms) ** 2;
      vd += (d[k] - md) ** 2;
    }
    const scale = Math.sqrt(vs / 48) / Math.max(Math.sqrt(vd / 48), 1e-9);
    const meanP = ms + scale * md;
    for (let k = 0; k < 48; k++) {
      out[i + k] += (s[k] + scale * d[k] - meanP) / 48;
    }
  }
  return out;
}

function powerSpectrum1800(wave, hann) {
  const n = wave.length;
  const m = mean1d(wave);
  const windowed = new Float64Array(n);
  for (let i = 0; i < n; i++) windowed[i] = (wave[i] - m) * hann[i];
  const { re, im } = complexFFT1800(windowed);
  const p = new Float64Array(901);
  for (let k = 0; k <= 900; k++) p[k] = re[k] * re[k] + im[k] * im[k];
  return p;
}

function normalizedSpectrum1800(wave, hann) {
  const p = powerSpectrum1800(wave, hann);
  let bandSum = 0;
  for (let bpm = BPM_MIN; bpm <= BPM_MAX; bpm++) bandSum += p[bpm];
  const denom = Math.max(1e-15, bandSum);
  for (let k = 0; k <= 900; k++) p[k] /= denom;
  return p;
}

// Compute SNR in dB around peak BPM (signal ±2 BPM vs out-of-band 42..180 BPM noise).
export function spectralSnrDb(spectrum, peakBpm) {
  if (!spectrum || !Number.isFinite(peakBpm)) return null;
  let sig = 0;
  let noise = 0;
  let noiseBins = 0;
  for (let bpm = BPM_MIN; bpm <= BPM_MAX; bpm++) {
    const val = spectrum[bpm];
    if (!Number.isFinite(val)) return null;
    if (Math.abs(bpm - peakBpm) <= 2) sig += val;
    else {
      noise += val;
      noiseBins++;
    }
  }
  if (sig <= 0 || noiseBins === 0) return null;
  const meanNoise = Math.max(1e-12, noise / noiseBins);
  const snr = 10 * Math.log10(sig / (meanNoise * 5));
  return Number.isFinite(snr) ? Math.round(snr * 10) / 10 : null;
}

// Exact JS port of macpulse/features.py::features + transform.
// Returns { matrix: Float64Array(139*35), pooled, amp, full, floor, phase, support, common, lag, trace }
export function extractV04Features(rgb) {
  const n = WINDOW_SAMPLES;
  // 1. Lag autocorrelation on mean-ROI RGB
  const meanRgb = Array.from({ length: n }, (_, t) => [
    (rgb[t][0][0] + rgb[t][1][0] + rgb[t][2][0]) / 3,
    (rgb[t][0][1] + rgb[t][1][1] + rgb[t][2][1]) / 3,
    (rgb[t][0][2] + rgb[t][1][2] + rgb[t][2][2]) / 3,
  ]);
  const chMeans = [0, 0, 0];
  for (let t = 0; t < n; t++) {
    chMeans[0] += meanRgb[t][0];
    chMeans[1] += meanRgb[t][1];
    chMeans[2] += meanRgb[t][2];
  }
  chMeans[0] /= n;
  chMeans[1] /= n;
  chMeans[2] /= n;
  const yZero = Array.from({ length: n }, (_, t) => [
    meanRgb[t][0] - chMeans[0],
    meanRgb[t][1] - chMeans[1],
    meanRgb[t][2] - chMeans[2],
  ]);
  const energy = [0, 0, 0];
  for (let t = 0; t < n; t++) {
    for (let c = 0; c < 3; c++) energy[c] += yZero[t][c] * yZero[t][c];
  }
  for (let c = 0; c < 3; c++) energy[c] = Math.max(energy[c], 1e-10);
  let lag = 0;
  for (const k of [1, 2, 3]) {
    for (let c = 0; c < 3; c++) {
      let acc = 0;
      for (let t = 0; t < n - k; t++) acc += yZero[t][c] * yZero[t + k][c];
      const v = Math.abs(acc) / energy[c];
      if (v > lag) lag = v;
    }
  }

  // 2. Chroma floor (10th percentile of mean |dG - dR| across 3 ROIs)
  const chromaDiffs = new Float64Array(n - 1);
  for (let t = 0; t < n - 1; t++) {
    let s = 0;
    for (let r = 0; r < 3; r++) {
      const dR = rgb[t + 1][r][0] - rgb[t][r][0];
      const dG = rgb[t + 1][r][1] - rgb[t][r][1];
      s += Math.abs(dG - dR);
    }
    chromaDiffs[t] = s / 3;
  }
  const chromaFloor = percentile(chromaDiffs, 10);

  // 3. Common-mode color variance ratio across ROIs
  const roiMean = Array.from({ length: 3 }, () => [0, 0, 0]);
  for (let t = 0; t < n; t++) {
    for (let r = 0; r < 3; r++) {
      for (let c = 0; c < 3; c++) roiMean[r][c] += rgb[t][r][c];
    }
  }
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) roiMean[r][c] /= n;
  }
  let common = 0;
  for (let c = 0; c < 3; c++) {
    let sumMean = 0,
      sumSqMean = 0,
      sumAll = 0,
      sumSqAll = 0;
    for (let t = 0; t < n; t++) {
      const l0 = rgb[t][0][c] - roiMean[0][c];
      const l1 = rgb[t][1][c] - roiMean[1][c];
      const l2 = rgb[t][2][c] - roiMean[2][c];
      const lm = (l0 + l1 + l2) / 3;
      sumMean += lm;
      sumSqMean += lm * lm;
      sumAll += l0 + l1 + l2;
      sumSqAll += l0 * l0 + l1 * l1 + l2 * l2;
    }
    const varMean = sumSqMean / n - (sumMean / n) ** 2;
    const varAll = sumSqAll / (n * 3) - (sumAll / (n * 3)) ** 2;
    const ratio = varMean / Math.max(1e-12, varAll);
    if (ratio > common) common = ratio;
  }

  // 4. Raw pooled POS before smoothing
  const raw = posSignal(meanRgb);

  // 5. 5-sample reflect-padded moving average of each (roi, ch)
  const sm = Array.from({ length: n }, () => [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ]);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      for (let t = 0; t < n; t++) {
        let s = 0;
        for (let k = -2; k <= 2; k++) s += rgb[reflectIndex(t + k, n)][r][c];
        sm[t][r][c] = s / 5;
      }
    }
  }

  // 6. 44-sample reflect-padded baseline normalization: norm = x / max(1, ma44) - 1
  const norm = Array.from({ length: 3 }, () => [
    new Float64Array(n),
    new Float64Array(n),
    new Float64Array(n),
  ]);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      const padded = new Float64Array(n + 44);
      for (let i = 0; i < n + 44; i++) {
        padded[i] = sm[reflectIndex(i - 22, n)][r][c];
      }
      const cum = new Float64Array(n + 44);
      cum[0] = padded[0];
      for (let i = 1; i < n + 44; i++) cum[i] = cum[i - 1] + padded[i];
      for (let t = 0; t < n; t++) {
        const ma = (cum[t + 44] - cum[t]) / 44;
        norm[r][c][t] = sm[t][r][c] / Math.max(1, ma) - 1;
      }
    }
  }

  // 7. Build 19 candidate waves: [trace, regions(3), chrom(3), g(3), g-r(3), g-b(3), g-(r+b)/2(3)]
  const smMean = Array.from({ length: n }, (_, t) => [
    (sm[t][0][0] + sm[t][1][0] + sm[t][2][0]) / 3,
    (sm[t][0][1] + sm[t][1][1] + sm[t][2][1]) / 3,
    (sm[t][0][2] + sm[t][1][2] + sm[t][2][2]) / 3,
  ]);
  const trace = posSignal(smMean);
  const regions = [0, 1, 2].map((r) => posSignal(sm.map((f) => f[r])));
  const chrom = [0, 1, 2].map((r) => {
    const a = new Float64Array(n);
    const d = new Float64Array(n);
    for (let t = 0; t < n; t++) {
      const rv = norm[r][0][t],
        gv = norm[r][1][t],
        bv = norm[r][2][t];
      a[t] = 3 * rv - 2 * gv;
      d[t] = 1.5 * rv + gv - 1.5 * bv;
    }
    const alpha = std1d(a) / Math.max(1e-9, std1d(d));
    const out = new Float64Array(n);
    for (let t = 0; t < n; t++) out[t] = a[t] - d[t] * alpha;
    return out;
  });

  const waves = new Array(19);
  waves[0] = trace;
  for (let r = 0; r < 3; r++) {
    waves[1 + r] = regions[r];
    waves[4 + r] = chrom[r];
    waves[7 + r] = Float64Array.from(norm[r][1]);
    const gr = new Float64Array(n);
    const gb = new Float64Array(n);
    const grb = new Float64Array(n);
    for (let t = 0; t < n; t++) {
      const rv = norm[r][0][t],
        gv = norm[r][1][t],
        bv = norm[r][2][t];
      gr[t] = gv - rv;
      gb[t] = gv - bv;
      grb[t] = gv - 0.5 * (rv + bv);
    }
    waves[10 + r] = gr;
    waves[13 + r] = gb;
    waves[16 + r] = grb;
  }

  // Winsorize each wave at +/- (5 * median(|w|) + 1e-8)
  const absTmp = new Float64Array(n);
  for (let w = 0; w < 19; w++) {
    const arr = waves[w];
    for (let t = 0; t < n; t++) absTmp[t] = Math.abs(arr[t]);
    const lim = 5 * median(absTmp) + 1e-8;
    const clipped = new Float64Array(n);
    for (let t = 0; t < n; t++) {
      const v = arr[t];
      clipped[t] = v > lim ? lim : v < -lim ? -lim : v;
    }
    waves[w] = clipped;
  }

  // 8. Normalized spectra for full (600), first (300), last (300), and pooled raw
  const full = waves.map((w) => normalizedSpectrum1800(w, HANN_600));
  const first = waves.map((w) => normalizedSpectrum1800(w.subarray(0, 300), HANN_300));
  const last = waves.map((w) => normalizedSpectrum1800(w.subarray(300, 600), HANN_300));
  const pooled = normalizedSpectrum1800(raw, HANN_600);

  // 9. Spatial phase coherence across regional POS (waves 1..3) without mean subtraction
  const fftRegs = [1, 2, 3].map((idx) => {
    const windowed = new Float64Array(n);
    for (let t = 0; t < n; t++) windowed[t] = waves[idx][t] * HANN_600[t];
    const { re, im } = complexFFT1800(windowed);
    return { re: Float64Array.from(re.subarray(0, 901)), im: Float64Array.from(im.subarray(0, 901)) };
  });
  const phase = new Float64Array(901);
  for (let k = 0; k <= 900; k++) {
    const mRe = (fftRegs[0].re[k] + fftRegs[1].re[k] + fftRegs[2].re[k]) / 3;
    const mIm = (fftRegs[0].im[k] + fftRegs[1].im[k] + fftRegs[2].im[k]) / 3;
    const num = mRe * mRe + mIm * mIm;
    const den =
      (fftRegs[0].re[k] ** 2 +
        fftRegs[0].im[k] ** 2 +
        fftRegs[1].re[k] ** 2 +
        fftRegs[1].im[k] ** 2 +
        fftRegs[2].re[k] ** 2 +
        fftRegs[2].im[k] ** 2) /
      3;
    phase[k] = num / Math.max(1e-15, den);
  }

  // Support: mean(min(first, last)) across regional POS waves 1..3
  const support = new Float64Array(901);
  for (let k = 0; k <= 900; k++) {
    support[k] =
      (Math.min(first[1][k], last[1][k]) +
        Math.min(first[2][k], last[2][k]) +
        Math.min(first[3][k], last[3][k])) /
      3;
  }

  // 10. Assemble transformed (139, 35) feature matrix matching macpulse/features.py::transform
  const groups = [
    [0],
    [1, 2, 3],
    [4, 5, 6],
    [7, 8, 9],
    [10, 11, 12],
    [13, 14, 15],
    [16, 17, 18],
  ];
  const matrix = new Float64Array(BPM_COUNT * 35);
  for (let bi = 0; bi < BPM_COUNT; bi++) {
    const bpm = BPM_MIN + bi;
    const row = bi * 35;
    for (let g = 0; g < groups.length; g++) {
      const idxs = groups[g];
      let sumP = 0,
        minP = Infinity,
        maxP = -Infinity,
        sumAg = 0;
      for (const idx of idxs) {
        const pv = full[idx][bpm];
        sumP += pv;
        if (pv < minP) minP = pv;
        if (pv > maxP) maxP = pv;
        sumAg += Math.sqrt(first[idx][bpm] * last[idx][bpm]);
      }
      const baseCol = row + g * 5;
      matrix[baseCol] = Math.sqrt(sumP / idxs.length);
      matrix[baseCol + 1] = Math.sqrt(minP);
      matrix[baseCol + 2] = maxP;
      matrix[baseCol + 3] = Math.sqrt(sumAg / idxs.length);
    }
    // Transform columns 4, 9, 14, 19, 24, 29, 34
    const posMean = (full[1][bpm] + full[2][bpm] + full[3][bpm]) / 3;
    const chromMean = (full[4][bpm] + full[5][bpm] + full[6][bpm]) / 3;
    let colorMean = 0;
    for (let idx = 10; idx < 19; idx++) colorMean += full[idx][bpm];
    colorMean /= 9;
    const freq = bpm / 90;
    matrix[row + 4] = pooled[bpm];
    matrix[row + 9] = Math.sqrt(posMean * chromMean);
    matrix[row + 14] = Math.sqrt(posMean * colorMean);
    matrix[row + 19] = posMean * phase[bpm];
    matrix[row + 24] = support[bpm];
    matrix[row + 29] = posMean * freq;
    matrix[row + 34] = colorMean * freq;
  }

  return {
    matrix,
    pooled,
    amp: std1d(trace),
    full,
    floor: chromaFloor,
    phase,
    support,
    common,
    lag,
    trace,
  };
}

// Float32 matrix-vector product + frequency tilt matching macpulse/decoder.py::rank.
export function rankV04Float32(matrix, weightsF32) {
  if (
    !matrix ||
    matrix.length !== BPM_COUNT * 35 ||
    !(weightsF32 instanceof Float32Array) ||
    weightsF32.length !== 35
  ) {
    return null;
  }
  if (!allFiniteArray(matrix) || !allFiniteArray(weightsF32)) return null;
  const scores = new Float32Array(BPM_COUNT);
  for (let i = 0; i < BPM_COUNT; i++) {
    let acc = Math.fround(0);
    const off = i * 35;
    for (let j = 0; j < 35; j++) {
      const m = Math.fround(matrix[off + j]);
      if (!Number.isFinite(m)) return null;
      acc = Math.fround(acc + Math.fround(m * weightsF32[j]));
    }
    const val = Math.fround(acc * TILT_F32[i]);
    if (!Number.isFinite(val)) return null;
    scores[i] = val;
  }
  return scores;
}

function decideV04(inputs, scores) {
  const { pooled, amp, full, floor, phase, support, common, lag } = inputs;
  let bestIdx = 0;
  let peak = -Infinity;
  for (let i = 0; i < BPM_COUNT; i++) {
    if (scores[i] > peak) {
      peak = scores[i];
      bestIdx = i;
    }
  }
  const bpm = BPM_AXIS[bestIdx];

  let rawBestIdx = 0;
  let rawBestVal = -Infinity;
  for (let i = 0; i < BPM_COUNT; i++) {
    const v = pooled[BPM_MIN + i];
    if (v > rawBestVal) {
      rawBestVal = v;
      rawBestIdx = i;
    }
  }
  const rawBpm = BPM_AXIS[rawBestIdx];

  const local = new Float64Array(19);
  for (let c = 0; c < 19; c++) {
    let s = 0;
    for (let k = bpm - 3; k <= bpm + 3; k++) s += full[c][k];
    local[c] = s;
  }

  let phaseMax = -Infinity;
  let supportSum = 0;
  for (let k = bpm - 2; k <= bpm + 2; k++) {
    if (phase[k] > phaseMax) phaseMax = phase[k];
    supportSum += support[k];
  }

  let mass = 0;
  for (let k = bpm - 3; k <= bpm + 3; k++) mass += pooled[k];

  const quality = median(local.subarray(1, 7));
  let peakLocal = -Infinity;
  for (let c = 0; c < 7; c++) if (local[c] > peakLocal) peakLocal = local[c];

  let strongest = 30;
  let height = -Infinity;
  for (let k = 30; k <= 210; k++) {
    if (pooled[k] > height) {
      height = pooled[k];
      strongest = k;
    }
  }

  let rival = -Infinity;
  for (let i = 0; i < BPM_COUNT; i++) {
    if (Math.abs(BPM_AXIS[i] - bpm) > 10 && scores[i] > rival) rival = scores[i];
  }
  const margin = peak - rival;

  const checkVals = [amp, floor, common, phaseMax, supportSum, mass, quality, peakLocal, height, lag, peak, margin];
  if (!allFiniteArray(checkVals)) {
    return { bpm: null, posBpm: null, quality: 0, reasons: ["non_finite_score"], snrDb: null };
  }

  const [chroma, coherence, halves, , , edge, outside] = BASE_GATES;
  const [massGate, qualityGate, minPeak, minSep] = V04_GATES;

  let reason = null;
  if (amp < 0.0001) reason = "flat";
  else if ((strongest < 42 || strongest > 180) && height >= outside) reason = "outside_band";
  else if (floor < chroma) reason = "stale_chroma";
  else if (bpm < 55 || bpm > 165 || (bpm < edge && mass < 0.35)) reason = "edge";
  else if (lag < 0.3) reason = "temporal_noise";
  else if (common < 0.45 || common > 0.9) reason = "spatial_correlation";
  else if (phaseMax < coherence || supportSum < halves) reason = "unstable";
  else if (mass < massGate) reason = "pos_disagreement";
  else if (quality < qualityGate || peakLocal < 0.13) reason = "weak_consensus";
  else if (peak < minPeak) reason = "weak_peak";
  else if (margin < minSep) reason = "competing_peak";

  const snrDb = spectralSnrDb(pooled, bpm);
  return {
    bpm: reason ? null : bpm,
    posBpm: reason ? null : rawBpm,
    quality: Math.round(quality * 1e6) / 1e6,
    reasons: reason ? [reason] : [],
    snrDb,
  };
}

// ---------- BloodTorch float32 temporal neural graph primitives ----------

function runLayerNorm1D(x, channels, length, gamma, beta, eps = 1e-5) {
  // Channel-wise normalization over time (each channel normalized independently across T)
  // or per-timestep across channels depending on gamma length.
  const out = new Float32Array(channels * length);
  for (let c = 0; c < channels; c++) {
    const off = c * length;
    let sum = 0;
    for (let t = 0; t < length; t++) sum += x[off + t];
    const mean = sum / length;
    let vSum = 0;
    for (let t = 0; t < length; t++) {
      const d = x[off + t] - mean;
      vSum += d * d;
    }
    const invStd = Math.fround(1 / Math.sqrt(vSum / length + eps));
    const g = gamma ? gamma[c] : Math.fround(1);
    const b = beta ? beta[c] : Math.fround(0);
    for (let t = 0; t < length; t++) {
      const v = Math.fround(Math.fround((x[off + t] - mean) * invStd) * g + b);
      if (!Number.isFinite(v)) return null;
      out[off + t] = v;
    }
  }
  return out;
}

function runBatchNorm1D(x, channels, length, weight, bias, runningMean, runningVar, eps = 1e-5) {
  const out = new Float32Array(channels * length);
  for (let c = 0; c < channels; c++) {
    const off = c * length;
    const mean = runningMean[c];
    const invStd = Math.fround(1 / Math.sqrt(runningVar[c] + eps));
    const g = weight ? weight[c] : Math.fround(1);
    const b = bias ? bias[c] : Math.fround(0);
    for (let t = 0; t < length; t++) {
      const v = Math.fround(Math.fround((x[off + t] - mean) * invStd) * g + b);
      if (!Number.isFinite(v)) return null;
      out[off + t] = v;
    }
  }
  return out;
}

export function runConv1DFloat32(x, inC, inLen, outC, kernelSize, weight, bias, stride = 1, padding = 0, dilation = 1) {
  const effKernel = (kernelSize - 1) * dilation + 1;
  const outLen = Math.floor((inLen + 2 * padding - effKernel) / stride) + 1;
  if (outLen <= 0) return null;
  const out = new Float32Array(outC * outLen);
  for (let oc = 0; oc < outC; oc++) {
    const bVal = bias ? bias[oc] : Math.fround(0);
    const wOutOff = oc * inC * kernelSize;
    const outOff = oc * outLen;
    for (let ot = 0; ot < outLen; ot++) {
      let acc = bVal;
      const baseT = ot * stride - padding;
      for (let ic = 0; ic < inC; ic++) {
        const xInOff = ic * inLen;
        const wInOff = wOutOff + ic * kernelSize;
        for (let k = 0; k < kernelSize; k++) {
          const it = baseT + k * dilation;
          if (it >= 0 && it < inLen) {
            acc = Math.fround(acc + Math.fround(x[xInOff + it] * weight[wInOff + k]));
          }
        }
      }
      if (!Number.isFinite(acc)) return null;
      out[outOff + ot] = acc;
    }
  }
  return { data: out, channels: outC, length: outLen };
}

export function runLinearFloat32(x, inFeatures, outFeatures, weight, bias) {
  const out = new Float32Array(outFeatures);
  for (let o = 0; o < outFeatures; o++) {
    let acc = bias ? bias[o] : Math.fround(0);
    const wOff = o * inFeatures;
    for (let i = 0; i < inFeatures; i++) {
      acc = Math.fround(acc + Math.fround(x[i] * weight[wOff + i]));
    }
    if (!Number.isFinite(acc)) return null;
    out[o] = acc;
  }
  return out;
}

function applyActivationFloat32(x, kind) {
  const out = new Float32Array(x.length);
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    let y;
    if (kind === "relu") y = v > 0 ? v : 0;
    else if (kind === "tanh") y = Math.fround(Math.tanh(v));
    else if (kind === "silu") y = Math.fround(v / (1 + Math.exp(-v)));
    else if (kind === "gelu") {
      // Exact-tanh approximation matching torch.nn.GELU(approximate='tanh')
      const c = Math.sqrt(2 / Math.PI) * (v + 0.044715 * v * v * v);
      y = Math.fround(0.5 * v * (1 + Math.tanh(c)));
    } else return null;
    if (!Number.isFinite(y)) return null;
    out[i] = y;
  }
  return out;
}

export function runTemporalConv1DGraph(rgb, layers, tensors) {
  // Input layout: (channels=9, length=600) normalized per-channel zero-mean/unit-std RGB across 3 ROIs
  // (or raw normalized (x/mean - 1) if first layer is norm).
  let channels = 9;
  let length = WINDOW_SAMPLES;
  let data = new Float32Array(channels * length);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      const chIdx = r * 3 + c;
      let m = 0;
      for (let t = 0; t < length; t++) m += rgb[t][r][c];
      m = Math.max(1, m / length);
      for (let t = 0; t < length; t++) {
        const v = Math.fround(rgb[t][r][c] / m - 1);
        if (!Number.isFinite(v)) return { ok: false, reason: "non_finite_input" };
        data[chIdx * length + t] = v;
      }
    }
  }

  let isFlatVector = false;

  for (const layer of layers) {
    const type = layer.type;
    if (type === "layernorm" || type === "norm") {
      const g = layer.weight ? tensors.get(layer.weight) : null;
      const b = layer.bias ? tensors.get(layer.bias) : null;
      data = runLayerNorm1D(data, channels, length, g, b, layer.eps ?? 1e-5);
      if (!data) return { ok: false, reason: "non_finite_score" };
    } else if (type === "batchnorm1d") {
      const g = layer.weight ? tensors.get(layer.weight) : null;
      const b = layer.bias ? tensors.get(layer.bias) : null;
      const rm = tensors.get(layer.running_mean);
      const rv = tensors.get(layer.running_var);
      if (!rm || !rv) return { ok: false, reason: "invalid_weights" };
      data = runBatchNorm1D(data, channels, length, g, b, rm, rv, layer.eps ?? 1e-5);
      if (!data) return { ok: false, reason: "non_finite_score" };
    } else if (type === "conv1d") {
      const w = tensors.get(layer.weight);
      const b = layer.bias ? tensors.get(layer.bias) : null;
      if (!w) return { ok: false, reason: "invalid_weights" };
      const res = runConv1DFloat32(
        data,
        layer.in_channels ?? channels,
        length,
        layer.out_channels,
        layer.kernel_size,
        w,
        b,
        layer.stride ?? 1,
        layer.padding ?? 0,
        layer.dilation ?? 1,
      );
      if (!res) return { ok: false, reason: "non_finite_score" };
      data = res.data;
      channels = res.channels;
      length = res.length;
    } else if (type === "relu" || type === "gelu" || type === "silu" || type === "tanh") {
      data = applyActivationFloat32(data, type);
      if (!data) return { ok: false, reason: "non_finite_score" };
    } else if (type === "global_avg_pool") {
      const pooled = new Float32Array(channels);
      for (let c = 0; c < channels; c++) {
        let s = 0;
        const off = c * length;
        for (let t = 0; t < length; t++) s += data[off + t];
        const v = Math.fround(s / length);
        if (!Number.isFinite(v)) return { ok: false, reason: "non_finite_score" };
        pooled[c] = v;
      }
      data = pooled;
      length = 1;
      isFlatVector = true;
    } else if (type === "linear") {
      const w = tensors.get(layer.weight);
      const b = layer.bias ? tensors.get(layer.bias) : null;
      if (!w) return { ok: false, reason: "invalid_weights" };
      if (!isFlatVector && length > 1) {
        // Pointwise linear across channels at each timestep (1x1 projection)
        const outC = layer.out_features;
        const out = new Float32Array(outC * length);
        for (let t = 0; t < length; t++) {
          for (let oc = 0; oc < outC; oc++) {
            let acc = b ? b[oc] : Math.fround(0);
            const wOff = oc * channels;
            for (let ic = 0; ic < channels; ic++) {
              acc = Math.fround(acc + Math.fround(data[ic * length + t] * w[wOff + ic]));
            }
            if (!Number.isFinite(acc)) return { ok: false, reason: "non_finite_score" };
            out[oc * length + t] = acc;
          }
        }
        data = out;
        channels = outC;
      } else {
        const res = runLinearFloat32(data, layer.in_features ?? data.length, layer.out_features, w, b);
        if (!res) return { ok: false, reason: "non_finite_score" };
        data = res;
        channels = layer.out_features;
        length = 1;
        isFlatVector = true;
      }
    } else if (type === "freq_head") {
      // Frequency head:
      //  - mode "waveform" (default): channel 0 is a temporal pulse waveform -> 1800-pt FFT peak in 42..180 BPM
      //  - mode "logits": vector of length 139 directly gives BPM_AXIS logits/scores
      const mode = layer.mode || (isFlatVector && data.length === BPM_COUNT ? "logits" : "waveform");
      if (mode === "logits") {
        if (data.length !== BPM_COUNT || !allFiniteArray(data)) {
          return { ok: false, reason: "non_finite_score" };
        }
        let bestIdx = 0;
        let bestScore = -Infinity;
        for (let i = 0; i < BPM_COUNT; i++) {
          if (data[i] > bestScore) {
            bestScore = data[i];
            bestIdx = i;
          }
        }
        let rival = -Infinity;
        for (let i = 0; i < BPM_COUNT; i++) {
          if (Math.abs(BPM_AXIS[i] - BPM_AXIS[bestIdx]) > 10 && data[i] > rival) {
            rival = data[i];
          }
        }
        const bpm = BPM_AXIS[bestIdx];
        const minMargin = layer.min_margin ?? 0.05;
        if (bpm < 55 || bpm > 165) return { ok: true, bpm: null, reason: "outside_band", scores: data, trace: [], snrDb: null };
        if (bestScore - rival < minMargin) return { ok: true, bpm: null, reason: "weak_signal", scores: data, trace: [], snrDb: null };
        return { ok: true, bpm, reason: null, scores: data, trace: [], snrDb: Math.round((bestScore - rival) * 10) / 10 };
      }

      // Waveform spectral head
      const wave = Float64Array.from(data.subarray(0, length));
      if (!allFiniteArray(wave)) return { ok: false, reason: "non_finite_score" };
      const amp = std1d(wave);
      if (amp < 1e-6) return { ok: true, bpm: null, reason: "weak_signal", trace: [], snrDb: null };
      const hann =
        length === 600
          ? HANN_600
          : Float64Array.from({ length }, (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / Math.max(1, length - 1)));
      const spec = normalizedSpectrum1800(wave, hann);
      let bestBpm = BPM_MIN;
      let bestPow = -Infinity;
      let strongestAll = 30;
      let maxAll = -Infinity;
      for (let k = 30; k <= 210; k++) {
        if (spec[k] > maxAll) {
          maxAll = spec[k];
          strongestAll = k;
        }
        if (k >= BPM_MIN && k <= BPM_MAX && spec[k] > bestPow) {
          bestPow = spec[k];
          bestBpm = k;
        }
      }
      if ((strongestAll < 42 || strongestAll > 180) && maxAll > bestPow * 1.1) {
        return { ok: true, bpm: null, reason: "outside_band", trace: [], snrDb: null };
      }
      let rival = 0;
      for (let k = BPM_MIN; k <= BPM_MAX; k++) {
        if (Math.abs(k - bestBpm) > 10 && spec[k] > rival) rival = spec[k];
      }
      const snrDb = spectralSnrDb(spec, bestBpm);
      const normTrace = Array.from(wave, (v) => Math.max(-1, Math.min(1, v / (3 * amp))));
      if (bestBpm < 55 || bestBpm > 165) {
        return { ok: true, bpm: null, reason: "outside_band", trace: normTrace, snrDb };
      }
      if (bestPow < 1.5 * rival || bestPow < 0.08) {
        return { ok: true, bpm: null, reason: "weak_signal", trace: normTrace, snrDb };
      }
      return { ok: true, bpm: bestBpm, reason: null, trace: normTrace, snrDb };
    } else {
      return { ok: false, reason: "unsupported_layer" };
    }
  }

  return { ok: false, reason: "missing_freq_head" };
}

// ---------- Weight bundle validation & loading (JSON or manifest.json + weights.bin) ----------

function toHex(buffer) {
  return Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function sha256Hex(arrayBuffer) {
  if (!globalThis.crypto?.subtle) return null;
  const digest = await globalThis.crypto.subtle.digest("SHA-256", arrayBuffer);
  return toHex(digest);
}

export function isAllowedModelUrl(rawUrl, origin = globalThis.location?.origin) {
  if (typeof rawUrl !== "string" || !rawUrl.trim()) return false;
  const trimmed = rawUrl.trim();
  if (trimmed.startsWith("/models/") && !trimmed.includes("..")) return true;
  try {
    const parsed = new URL(trimmed, origin || undefined);
    if (origin && parsed.origin === origin && parsed.pathname.startsWith("/models/")) return true;
    const isHttps = parsed.protocol === "https:";
    const isHfHost =
      parsed.hostname === "huggingface.co" ||
      parsed.hostname === "cdn-lfs.huggingface.co" ||
      parsed.hostname === "cdn-lfs-us-1.huggingface.co";
    return isHttps && isHfHost && /\.(json|bin)$/.test(parsed.pathname);
  } catch {
    return false;
  }
}

export async function parseWeightBundle(manifest, binaryBuffer = null) {
  if (!manifest || typeof manifest !== "object" || Array.isArray(manifest)) {
    throw new Error("Invalid model manifest object");
  }
  if (manifest.format !== "mirrxor-browser-weights-v1") {
    throw new Error("Unsupported model bundle format");
  }
  const arch = manifest.architecture;
  if (arch !== "v04_ranker" && arch !== "temporal_conv1d") {
    throw new Error("Unsupported model architecture: " + String(arch));
  }
  if (!manifest.tensors || typeof manifest.tensors !== "object") {
    throw new Error("Manifest missing tensors map");
  }

  if (binaryBuffer) {
    if (binaryBuffer.byteLength > MAX_BUNDLE_BYTES) {
      throw new Error("Weights binary exceeds 16 MiB limit");
    }
    if (manifest.weights_sha256) {
      const actual = await sha256Hex(binaryBuffer);
      if (actual && actual !== String(manifest.weights_sha256).toLowerCase()) {
        throw new Error("Weights SHA-256 checksum mismatch");
      }
    }
  }

  const tensors = new Map();
  let totalParams = 0;

  for (const [name, spec] of Object.entries(manifest.tensors)) {
    if (!spec || typeof spec !== "object") throw new Error("Malformed tensor spec: " + name);
    if (spec.dtype && spec.dtype !== "float32") {
      throw new Error("Only float32 tensors are supported (" + name + ")");
    }
    if (!Array.isArray(spec.shape) || !spec.shape.every((d) => Number.isInteger(d) && d > 0)) {
      throw new Error("Invalid tensor shape: " + name);
    }
    const count = spec.shape.reduce((a, b) => a * b, 1);
    let arr;
    if (Array.isArray(spec.data)) {
      if (spec.data.length !== count) {
        throw new Error("Tensor data length mismatch for " + name);
      }
      arr = new Float32Array(count);
      for (let i = 0; i < count; i++) {
        const v = Number(spec.data[i]);
        if (!Number.isFinite(v)) throw new Error("Non-finite weight in tensor " + name);
        arr[i] = Math.fround(v);
      }
    } else if (Number.isInteger(spec.byteOffset) && Number.isInteger(spec.byteLength)) {
      if (!binaryBuffer) {
        throw new Error("Manifest requires weights.bin binary file");
      }
      if (
        spec.byteOffset < 0 ||
        spec.byteOffset % 4 !== 0 ||
        spec.byteLength !== count * 4 ||
        spec.byteOffset + spec.byteLength > binaryBuffer.byteLength
      ) {
        throw new Error("Out-of-bounds or misaligned tensor slice: " + name);
      }
      const view = new DataView(binaryBuffer, spec.byteOffset, spec.byteLength);
      arr = new Float32Array(count);
      for (let i = 0; i < count; i++) {
        const v = view.getFloat32(i * 4, true);
        if (!Number.isFinite(v)) throw new Error("Non-finite weight in tensor " + name);
        arr[i] = v;
      }
    } else {
      throw new Error("Tensor " + name + " missing data or byteOffset/byteLength");
    }

    if (!allFiniteArray(arr)) throw new Error("Non-finite weight in tensor " + name);
    tensors.set(name, arr);
    totalParams += count;
  }

  if (arch === "v04_ranker") {
    const ranker = tensors.get("ranker");
    if (!ranker || ranker.length !== 35) {
      throw new Error("v04_ranker requires a float32 'ranker' tensor of shape [35]");
    }
  } else if (arch === "temporal_conv1d") {
    if (!Array.isArray(manifest.layers) || manifest.layers.length === 0) {
      throw new Error("temporal_conv1d requires a non-empty layers array");
    }
  }

  const rawName = typeof manifest.name === "string" && manifest.name.trim()
    ? manifest.name.trim().slice(0, 40)
    : arch === "v04_ranker"
      ? "Pulse v0.4"
      : "BloodTorch Temporal";

  return {
    architecture: arch,
    name: rawName,
    version: typeof manifest.version === "string" ? manifest.version.slice(0, 24) : "custom",
    layers: manifest.layers || [],
    tensors,
    totalParams,
  };
}

// ---------- Unified Browser Runtime ----------

export class ModelRuntime {
  constructor() {
    this._bundle = null;
  }

  get activeName() {
    return this._bundle ? this._bundle.name : "POS";
  }

  get activeArchitecture() {
    return this._bundle ? this._bundle.architecture : "pos_chrom";
  }

  get info() {
    if (!this._bundle) {
      return {
        name: "POS",
        architecture: "pos_chrom",
        version: "built-in",
        totalParams: 0,
        custom: false,
      };
    }
    return {
      name: this._bundle.name,
      architecture: this._bundle.architecture,
      version: this._bundle.version,
      totalParams: this._bundle.totalParams,
      custom: true,
    };
  }

  resetToBuiltin() {
    this._bundle = null;
    return this.info;
  }

  async loadBundle(manifest, binaryBuffer = null) {
    this._bundle = await parseWeightBundle(manifest, binaryBuffer);
    return this.info;
  }

  async loadLocalFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) throw new Error("Select a .json bundle or manifest.json + weights.bin");
    let manifestFile = null;
    let binFile = null;
    for (const f of files) {
      if (f.size > MAX_BUNDLE_BYTES) throw new Error("Selected weight file exceeds 16 MiB limit");
      if (f.name.toLowerCase().endsWith(".json")) manifestFile = f;
      else if (f.name.toLowerCase().endsWith(".bin")) binFile = f;
    }
    if (!manifestFile) throw new Error("Include a manifest .json file");
    const manifest = JSON.parse(await manifestFile.text());
    const binBuf = binFile ? await binFile.arrayBuffer() : null;
    return this.loadBundle(manifest, binBuf);
  }

  async loadFromUrl(url, fetchImpl = fetch) {
    if (!isAllowedModelUrl(url)) {
      throw new Error("Model URL must be same-origin /models/ or an allowlisted Hugging Face raw URL");
    }
    const resp = await fetchImpl(url, { cache: "no-store", credentials: "omit" });
    if (!resp.ok) throw new Error("Failed to fetch model manifest (" + resp.status + ")");
    const manifest = await resp.json();
    let binBuf = null;
    if (manifest.weights_file) {
      const binUrl = new URL(manifest.weights_file, new URL(url, globalThis.location?.origin || "http://localhost")).href;
      if (!isAllowedModelUrl(binUrl)) throw new Error("Disallowed weights binary URL");
      const binResp = await fetchImpl(binUrl, { cache: "no-store", credentials: "omit" });
      if (!binResp.ok) throw new Error("Failed to fetch weights binary (" + binResp.status + ")");
      binBuf = await binResp.arrayBuffer();
    }
    return this.loadBundle(manifest, binBuf);
  }

  // Evaluate a 600x3x3 resampled 30 Hz RGB window (plus optional background trace).
  // Strictly fail-closed on NaN/Inf, AWB steps, out-of-band peaks, and weak signal.
  estimate(rgb, background = null) {
    if (!isValidRgbWindow(rgb)) {
      return {
        bpm: null,
        trace: [],
        snrDb: null,
        reason: "non_finite_input",
        model: this.activeName,
      };
    }

    if (this._bundle?.architecture === "v04_ranker") {
      if (detectAwbStep(rgb)) {
        return {
          bpm: null,
          trace: [],
          snrDb: null,
          reason: "awb_step",
          model: this.activeName,
        };
      }
      const inputs = extractV04Features(rgb);
      const scores = rankV04Float32(inputs.matrix, this._bundle.tensors.get("ranker"));
      if (!scores) {
        return {
          bpm: null,
          trace: [],
          snrDb: null,
          reason: "non_finite_score",
          model: this.activeName,
        };
      }
      const decision = decideV04(inputs, scores);
      const amp = Math.max(1e-6, inputs.amp);
      const normTrace = Array.from(inputs.trace, (v) =>
        Math.max(-1, Math.min(1, v / (3 * amp))),
      );
      return {
        bpm: decision.bpm,
        trace: decision.bpm != null ? normTrace : [],
        snrDb: decision.snrDb,
        quality: decision.quality,
        reason: decision.reasons[0] || null,
        scores,
        model: this.activeName,
      };
    }

    if (this._bundle?.architecture === "temporal_conv1d") {
      if (detectAwbStep(rgb)) {
        return {
          bpm: null,
          trace: [],
          snrDb: null,
          reason: "awb_step",
          model: this.activeName,
        };
      }
      const out = runTemporalConv1DGraph(rgb, this._bundle.layers, this._bundle.tensors);
      if (!out.ok) {
        return {
          bpm: null,
          trace: [],
          snrDb: null,
          reason: out.reason || "non_finite_score",
          model: this.activeName,
        };
      }
      return {
        bpm: out.bpm,
        trace: out.bpm != null ? out.trace : [],
        snrDb: out.snrDb,
        reason: out.reason || null,
        model: this.activeName,
      };
    }

    // Default built-in enhanced multi-ROI POS/CHROM estimator
    if (detectBuiltinAwbStep(rgb)) {
      return {
        bpm: null,
        trace: [],
        snrDb: null,
        reason: "awb_step",
        model: this.activeName,
      };
    }
    return this._estimateBuiltinPosChrom(rgb, background);
  }

  _estimateBuiltinPosChrom(rgb, background) {
    const waves = [0, 1, 2].map((r) => posSignal(rgb.map((f) => f[r])));
    const pooled = new Float64Array(WINDOW_SAMPLES);
    for (let t = 0; t < WINDOW_SAMPLES; t++) {
      pooled[t] = (waves[0][t] + waves[1][t] + waves[2][t]) / 3;
    }
    const amp = std1d(pooled);
    const meanRegAmp = (std1d(waves[0]) + std1d(waves[1]) + std1d(waves[2])) / 3;
    if (!Number.isFinite(amp) || amp < 0.0001 || amp > 0.04 || amp < 0.65 * meanRegAmp) {
      return { bpm: null, trace: [], snrDb: null, reason: "weak_signal", model: this.activeName };
    }

    // Hann-scaled main-lobe power-share peak detector:
    // 20 s (HANN_600) has ENBW 4.5 BPM -> integrate ±3 BPM, exclude rivals <= 10 BPM;
    // 10 s (HANN_300) has ENBW 9.0 BPM -> integrate ±6 BPM, exclude rivals <= 14 BPM.
    const peakOf = (wave, hann, minLocalShare, minRatio = 1.6) => {
      const p = powerSpectrum1800(wave, hann);
      const isHalf = hann.length === 300;
      const halfW = isHalf ? 6 : 3;
      const rivalRadius = isHalf ? 14 : 10;
      let bestK = 30;
      let best = -Infinity;
      let total = 0;
      for (let k = 30; k <= 210; k++) {
        total += p[k];
        if (p[k] > best) {
          best = p[k];
          bestK = k;
        }
      }
      if (best <= 0 || total <= 0) return { bpm: null, p };
      let local = 0;
      const lo = Math.max(30, bestK - halfW);
      const hi = Math.min(210, bestK + halfW);
      for (let k = lo; k <= hi; k++) local += p[k];
      let rival = 0;
      for (let k = 30; k <= 210; k++) {
        if (Math.abs(k - bestK) > rivalRadius && p[k] > rival) rival = p[k];
      }
      if (best < minRatio * rival || local < minLocalShare * total) return { bpm: null, p };
      return { bpm: bestK, p };
    };

    const fullPeak = peakOf(pooled, HANN_600, 0.30, 1.6);
    if (!fullPeak.bpm) {
      return { bpm: null, trace: [], snrDb: null, reason: "weak_signal", model: this.activeName };
    }
    const bpm = fullPeak.bpm;
    const snrDb = spectralSnrDb(fullPeak.p, bpm);

    if (bpm < 55 || bpm > 165) {
      return { bpm: null, trace: [], snrDb, reason: "outside_band", model: this.activeName };
    }

    // Reject periodic lighting also visible in frame margins away from face ROIs.
    if (background && background.length === WINDOW_SAMPLES && std1d(background) > 0.1) {
      const bgPeak = peakOf(background, HANN_600, 0.25, 1.4);
      if (bgPeak.bpm != null && Math.abs(bgPeak.bpm - bpm) <= 5) {
        return { bpm: null, trace: [], snrDb, reason: "lighting", model: this.activeName };
      }
    }

    // Half-window stationarity check (10 s + 10 s with Hann-scaled ±6 BPM main-lobe share).
    const h1 = peakOf(pooled.subarray(0, 300), HANN_300, 0.32, 1.4);
    const h2 = peakOf(pooled.subarray(300, 600), HANN_300, 0.32, 1.4);
    if (
      h1.bpm == null ||
      h2.bpm == null ||
      Math.abs(h1.bpm - bpm) > 6 ||
      Math.abs(h2.bpm - bpm) > 6
    ) {
      return { bpm: null, trace: [], snrDb, reason: "weak_signal", model: this.activeName };
    }

    // Multi-ROI consensus: at least 2 of 3 ROIs agree within 5 BPM.
    const roiMatches = waves.filter((w) => {
      const rp = peakOf(w, HANN_600, 0.24, 1.4);
      return rp.bpm != null && Math.abs(rp.bpm - bpm) <= 5;
    }).length;
    if (roiMatches < 2) {
      return { bpm: null, trace: [], snrDb, reason: "weak_signal", model: this.activeName };
    }

    // Narrowband Beer-Lambert chromatic signature at candidate bpm (+/- 2 BPM):
    // reject achromatic / mildly-tinted illumination along [1, 1, 1] and non-hemoglobin
    // colored flicker (e.g. red/accent screen glow or independent non-BVP channel noise).
    let meanR = 0,
      meanG = 0,
      meanB = 0;
    const rNorm = new Float64Array(WINDOW_SAMPLES);
    const gNorm = new Float64Array(WINDOW_SAMPLES);
    const bNorm = new Float64Array(WINDOW_SAMPLES);
    for (let t = 0; t < WINDOW_SAMPLES; t++) {
      const f = rgb[t];
      const rv = (f[0][0] + f[1][0] + f[2][0]) / 3;
      const gv = (f[0][1] + f[1][1] + f[2][1]) / 3;
      const bv = (f[0][2] + f[1][2] + f[2][2]) / 3;
      rNorm[t] = rv;
      gNorm[t] = gv;
      bNorm[t] = bv;
      meanR += rv;
      meanG += gv;
      meanB += bv;
    }
    const invR = 1 / Math.max(1, meanR / WINDOW_SAMPLES);
    const invG = 1 / Math.max(1, meanG / WINDOW_SAMPLES);
    const invB = 1 / Math.max(1, meanB / WINDOW_SAMPLES);
    let rNMean = 0,
      gNMean = 0,
      bNMean = 0;
    for (let t = 0; t < WINDOW_SAMPLES; t++) {
      rNorm[t] = rNorm[t] * invR - 1;
      gNorm[t] = gNorm[t] * invG - 1;
      bNorm[t] = bNorm[t] * invB - 1;
      rNMean += rNorm[t];
      gNMean += gNorm[t];
      bNMean += bNorm[t];
    }
    rNMean /= WINDOW_SAMPLES;
    gNMean /= WINDOW_SAMPLES;
    bNMean /= WINDOW_SAMPLES;
    for (let t = 0; t < WINDOW_SAMPLES; t++) {
      const hw = HANN_600[t];
      rNorm[t] = (rNorm[t] - rNMean) * hw;
      gNorm[t] = (gNorm[t] - gNMean) * hw;
      bNorm[t] = (bNorm[t] - bNMean) * hw;
    }
    let pR = 0,
      pG = 0,
      pTot = 0,
      pIllum = 0;
    const kLo = Math.max(30, bpm - 2);
    const kHi = Math.min(210, bpm + 2);
    for (let k = kLo; k <= kHi; k++) {
      const wStep = (-2 * Math.PI * k) / FFT_SIZE;
      let rRe = 0,
        rIm = 0,
        gRe = 0,
        gIm = 0,
        bRe = 0,
        bIm = 0;
      for (let t = 0; t < WINDOW_SAMPLES; t++) {
        const ang = wStep * t;
        const c = Math.cos(ang);
        const s = Math.sin(ang);
        rRe += rNorm[t] * c;
        rIm += rNorm[t] * s;
        gRe += gNorm[t] * c;
        gIm += gNorm[t] * s;
        bRe += bNorm[t] * c;
        bIm += bNorm[t] * s;
      }
      const prk = rRe * rRe + rIm * rIm;
      const pgk = gRe * gRe + gIm * gIm;
      const pbk = bRe * bRe + bIm * bIm;
      const sumRe = rRe + gRe + bRe;
      const sumIm = rIm + gIm + bIm;
      pR += prk;
      pG += pgk;
      pTot += prk + pgk + pbk;
      pIllum += (sumRe * sumRe + sumIm * sumIm) / 3;
    }
    if (pTot <= 0 || pIllum > 0.95 * pTot || pG < 1.69 * pR || pG < 0.42 * pTot) {
      return { bpm: null, trace: [], snrDb, reason: "lighting", model: this.activeName };
    }

    // Zero-overlap 2-second (60-sample) sliding block phase coherence at refined peak freq:
    // rejects random phase jumps and incoherent narrowband noise while preserving smooth HRV.
    let bpmRef = bpm;
    if (bpm > 30 && bpm < 210) {
      const la = Math.log(Math.max(1e-30, fullPeak.p[bpm - 1]));
      const lb = Math.log(Math.max(1e-30, fullPeak.p[bpm]));
      const lc = Math.log(Math.max(1e-30, fullPeak.p[bpm + 1]));
      const denom = la - 2 * lb + lc;
      if (Math.abs(denom) > 1e-12) {
        const delta = Math.max(-0.5, Math.min(0.5, (0.5 * (la - lc)) / denom));
        bpmRef = bpm + delta;
      }
    }
    const blkLen = 60;
    const blkStep = 30;
    const numBlks = (WINDOW_SAMPLES - blkLen) / blkStep + 1;
    const zRe = new Float64Array(numBlks);
    const zIm = new Float64Array(numBlks);
    const wRef = (-2 * Math.PI * bpmRef) / FFT_SIZE;
    for (let m = 0; m < numBlks; m++) {
      const s = m * blkStep;
      let bm = 0;
      for (let j = 0; j < blkLen; j++) bm += pooled[s + j];
      bm /= blkLen;
      let re = 0,
        im = 0;
      for (let j = 0; j < blkLen; j++) {
        const v = (pooled[s + j] - bm) * HANN_60[j];
        const ang = wRef * (s + j);
        re += v * Math.cos(ang);
        im += v * Math.sin(ang);
      }
      zRe[m] = re;
      zIm[m] = im;
    }
    let crossRe = 0;
    let energySum = 0;
    for (let m = 0; m < numBlks - 2; m++) {
      const aRe = zRe[m],
        aIm = zIm[m];
      const bRe = zRe[m + 2],
        bIm = zIm[m + 2];
      crossRe += bRe * aRe + bIm * aIm;
      energySum += 0.5 * (aRe * aRe + aIm * aIm + bRe * bRe + bIm * bIm);
    }
    const phaseCoh = crossRe / Math.max(1e-18, energySum);
    if (!Number.isFinite(phaseCoh) || phaseCoh < 0.55) {
      return { bpm: null, trace: [], snrDb, reason: "unstable", model: this.activeName };
    }

    const trace = Array.from(pooled, (v) => Math.max(-1, Math.min(1, v / (3 * amp))));
    return {
      bpm,
      trace,
      snrDb,
      reason: null,
      model: this.activeName,
    };
  }
}
