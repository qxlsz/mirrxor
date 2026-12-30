#!/usr/bin/env node
// Pure-JavaScript float32 reference inference verifier for mirrxor-browser-v1.
// Zero third-party dependencies. Implements the exact mirrxor-browser-weights-v1
// schema, fail-closed NaN/Inf & detectAwbStep guards, temporal_conv1d forward
// pass, and 1800-pt Hann FFT freq_head (mode="waveform") compatible with
// webapp/public/model_runtime.mjs.

import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { performance } from "node:perf_hooks";

export const BPM_MIN = 42;
export const BPM_MAX = 180;
export const WINDOW_SAMPLES = 600;
export const FFT_SIZE = 1800;

const MAD_TO_STD_DIFF = 0.6744897501960817 * Math.SQRT2;
const AWB_SCALES = [
  [6, [0.022, 0.022, 0.035, 0.035]],
  [10, [0.02, 0.02, 0.032, 0.03]],
];
const AWB_W_EDGE = 3;
const AWB_EDGE_LIMITS = [0.04, 0.04, 0.065];
const AWB_Z_3ROI = 3.8;
const AWB_Z_2ROI = 4.6;

const HANN_600 = Float64Array.from(
  { length: WINDOW_SAMPLES },
  (_, i) => 0.5 - 0.5 * Math.cos((2 * Math.PI * i) / (WINDOW_SAMPLES - 1)),
);

// Mixed-radix FFT for N = 1800 (2^3 * 3^2 * 5^2) matching numpy.fft.rfft & model_runtime.mjs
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
        const baseOut = j + k * stride * radix;
        if (radix === 2) {
          const idx0 = j + k * stride;
          const idx1 = idx0 + m * stride;
          const aRe = srcRe[idx0];
          const aIm = srcIm[idx0];
          const ang = angleStep * j;
          const c = Math.cos(ang);
          const s = Math.sin(ang);
          const bRe = srcRe[idx1] * c - srcIm[idx1] * s;
          const bIm = srcRe[idx1] * s + srcIm[idx1] * c;
          dstRe[baseOut] = aRe + bRe;
          dstIm[baseOut] = aIm + bIm;
          dstRe[baseOut + stride] = aRe - bRe;
          dstIm[baseOut + stride] = aIm - bIm;
        } else {
          const tRe = new Float64Array(radix);
          const tIm = new Float64Array(radix);
          for (let r = 0; r < radix; r++) {
            const idx = j + (k + r * m) * stride;
            const ang = angleStep * j * r;
            const c = Math.cos(ang);
            const s = Math.sin(ang);
            tRe[r] = srcRe[idx] * c - srcIm[idx] * s;
            tIm[r] = srcRe[idx] * s + srcIm[idx] * c;
          }
          const subStep = (-2 * Math.PI) / radix;
          for (let p = 0; p < radix; p++) {
            let sumRe = tRe[0];
            let sumIm = tIm[0];
            for (let r = 1; r < radix; r++) {
              const ang = subStep * p * r;
              const c = Math.cos(ang);
              const s = Math.sin(ang);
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
    [srcRe, dstRe] = [dstRe, srcRe];
    [srcIm, dstIm] = [dstIm, srcIm];
  }
  return { re: srcRe, im: srcIm };
}

function allFinite(arr) {
  for (let i = 0; i < arr.length; i++) {
    if (!Number.isFinite(arr[i])) return false;
  }
  return true;
}

function median(values) {
  const copy = Float64Array.from(values);
  copy.sort();
  const n = copy.length;
  const mid = n >> 1;
  return n & 1 ? copy[mid] : 0.5 * (copy[mid - 1] + copy[mid]);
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

export function isValidRgbWindow(rgb) {
  if (!Array.isArray(rgb) || rgb.length !== WINDOW_SAMPLES) return false;
  for (let t = 0; t < WINDOW_SAMPLES; t++) {
    const f = rgb[t];
    if (!Array.isArray(f) || f.length !== 3) return false;
    for (let r = 0; r < 3; r++) {
      const c = f[r];
      if (!c || c.length !== 3 || !Number.isFinite(c[0]) || !Number.isFinite(c[1]) || !Number.isFinite(c[2])) {
        return false;
      }
    }
  }
  return true;
}

export function detectAwbStep(rgb) {
  if (!isValidRgbWindow(rgb)) return true;
  const tLen = rgb.length;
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
  const sigma = new Float64Array(12);
  const d1 = new Float64Array(tLen - 1);
  const d2 = new Float64Array(tLen - 2);
  for (let k = 0; k < 12; k++) {
    for (let t = 0; t < tLen - 1; t++) d1[t] = ch[(t + 1) * 12 + k] - ch[t * 12 + k];
    const m1 = median(d1);
    for (let t = 0; t < d1.length; t++) d1[t] = Math.abs(d1[t] - m1);
    const s1 = median(d1) / MAD_TO_STD_DIFF;
    for (let t = 0; t < tLen - 2; t++) d2[t] = ch[(t + 2) * 12 + k] - ch[t * 12 + k];
    const m2 = median(d2);
    for (let t = 0; t < d2.length; t++) d2[t] = Math.abs(d2[t] - m2);
    const s2 = median(d2) / MAD_TO_STD_DIFF;
    sigma[k] = Math.max(s1, s2, 1e-4);
  }
  const cs = new Float64Array((tLen + 1) * 12);
  for (let t = 0; t < tLen; t++) {
    const prev = t * 12;
    const next = (t + 1) * 12;
    for (let k = 0; k < 12; k++) cs[next + k] = cs[prev + k] + ch[prev + k];
  }
  function quorumTriggered(step, mLen, numCh, sigmaStep, absLimits) {
    for (let c = 0; c < numCh; c++) {
      const lim = absLimits[c];
      const thr3 = [0, 1, 2].map((r) => Math.max(lim, AWB_Z_3ROI * sigmaStep[c * 3 + r]));
      const thr2 = [0, 1, 2].map((r) => Math.max(lim, AWB_Z_2ROI * sigmaStep[c * 3 + r]));
      for (let i = 0; i < mLen; i++) {
        const off = (i * numCh + c) * 3;
        const v0 = step[off], v1 = step[off + 1], v2 = step[off + 2];
        if (v0 > thr3[0] && v1 > thr3[1] && v2 > thr3[2]) return true;
        if (v0 < -thr3[0] && v1 < -thr3[1] && v2 < -thr3[2]) return true;
        if ((v0 > thr2[0] ? 1 : 0) + (v1 > thr2[1] ? 1 : 0) + (v2 > thr2[2] ? 1 : 0) >= 2) return true;
        if ((v0 < -thr2[0] ? 1 : 0) + (v1 < -thr2[1] ? 1 : 0) + (v2 < -thr2[2] ? 1 : 0) >= 2) return true;
      }
    }
    return false;
  }
  for (const [w, lims] of AWB_SCALES) {
    const boxLen = tLen - w + 1;
    const mLen = boxLen - w;
    const invW = 1 / w;
    const m = new Float64Array(boxLen * 12);
    for (let i = 0; i < boxLen; i++) {
      const a = i * 12, b = (i + w) * 12;
      for (let k = 0; k < 12; k++) m[a + k] = (cs[b + k] - cs[a + k]) * invW;
    }
    const step = new Float64Array(mLen * 12);
    for (let i = 0; i < mLen; i++) {
      for (let k = 0; k < 12; k++) {
        const center = m[(i + w) * 12 + k] - m[i * 12 + k];
        let flank;
        if (i < w) flank = m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k];
        else if (i >= mLen - w) flank = m[i * 12 + k] - m[(i - w) * 12 + k];
        else flank = 0.5 * (m[i * 12 + k] - m[(i - w) * 12 + k] + (m[(i + 2 * w) * 12 + k] - m[(i + w) * 12 + k]));
        const signC = center > 0 ? 1 : center < 0 ? -1 : 0;
        const ramp = Math.max(0, signC * flank);
        step[i * 12 + k] = signC * Math.max(0, Math.abs(center) - ramp);
      }
    }
    const f = Math.sqrt(2 / w);
    const sigmaStep = Float64Array.from(sigma, (v) => v * f);
    if (quorumTriggered(step, mLen, 4, sigmaStep, lims)) return true;
  }
  const wE = AWB_W_EDGE;
  const wMin = AWB_SCALES[0][0];
  const eSet = new Set();
  for (let i = wE; i < Math.min(wMin + 1, tLen - wE + 1); i++) eSet.add(i);
  for (let i = Math.max(wE, tLen - wMin); i < tLen - wE + 1; i++) eSet.add(i);
  const eIdx = [...eSet].sort((a, b) => a - b);
  const invWE = 1 / wE;
  const mE = new Float64Array((tLen - wE + 1) * 9);
  for (let i = 0; i < tLen - wE + 1; i++) {
    for (let k = 0; k < 9; k++) mE[i * 9 + k] = (cs[(i + wE) * 12 + k] - cs[i * 12 + k]) * invWE;
  }
  const stepE = new Float64Array(eIdx.length * 9);
  for (let j = 0; j < eIdx.length; j++) {
    const idx = eIdx[j];
    for (let k = 0; k < 9; k++) stepE[j * 9 + k] = mE[idx * 9 + k] - mE[(idx - wE) * 9 + k];
  }
  const ef = Math.sqrt(2 / wE);
  const sigmaE = Float64Array.from(sigma.subarray(0, 9), (v) => v * ef);
  return quorumTriggered(stepE, eIdx.length, 3, sigmaE, AWB_EDGE_LIMITS);
}

export function loadBundleFromDisk(manifestPath) {
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  if (manifest.format !== "mirrxor-browser-weights-v1" || manifest.architecture !== "temporal_conv1d") {
    throw new Error("Unsupported bundle format/architecture");
  }
  const binPath = path.join(path.dirname(manifestPath), manifest.weights_file);
  const binBuf = fs.readFileSync(binPath);
  const sha = crypto.createHash("sha256").update(binBuf).digest("hex");
  if (sha !== manifest.weights_sha256) {
    throw new Error(`SHA-256 mismatch: expected ${manifest.weights_sha256}, got ${sha}`);
  }
  const tensors = new Map();
  let totalParams = 0;
  for (const [name, spec] of Object.entries(manifest.tensors)) {
    const count = spec.shape.reduce((a, b) => a * b, 1);
    const view = new DataView(binBuf.buffer, binBuf.byteOffset + spec.byteOffset, spec.byteLength);
    const arr = new Float32Array(count);
    for (let i = 0; i < count; i++) {
      const v = view.getFloat32(i * 4, true);
      if (!Number.isFinite(v)) throw new Error(`Non-finite weight in ${name}`);
      arr[i] = v;
    }
    tensors.set(name, arr);
    totalParams += count;
  }
  return { manifest, tensors, totalParams, sha256: sha, binBytes: binBuf.byteLength };
}

function runConv1D(x, inC, inLen, outC, kSize, w, b, stride = 1, pad = 0, dil = 1) {
  const effK = (kSize - 1) * dil + 1;
  const outLen = Math.floor((inLen + 2 * pad - effK) / stride) + 1;
  const out = new Float32Array(outC * outLen);
  for (let oc = 0; oc < outC; oc++) {
    const bVal = b ? b[oc] : Math.fround(0);
    const wOutOff = oc * inC * kSize;
    const outOff = oc * outLen;
    for (let ot = 0; ot < outLen; ot++) {
      let acc = bVal;
      const baseT = ot * stride - pad;
      for (let ic = 0; ic < inC; ic++) {
        const xOff = ic * inLen;
        const wOff = wOutOff + ic * kSize;
        for (let k = 0; k < kSize; k++) {
          const it = baseT + k * dil;
          if (it >= 0 && it < inLen) {
            acc = Math.fround(acc + Math.fround(x[xOff + it] * w[wOff + k]));
          }
        }
      }
      if (!Number.isFinite(acc)) return null;
      out[outOff + ot] = acc;
    }
  }
  return { data: out, channels: outC, length: outLen };
}

function applyAct(x, kind) {
  const out = new Float32Array(x.length);
  const kGelu = Math.sqrt(2 / Math.PI);
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    let y;
    if (kind === "relu") y = v > 0 ? v : 0;
    else if (kind === "gelu") {
      const c = kGelu * (v + 0.044715 * v * v * v);
      y = Math.fround(0.5 * v * (1 + Math.tanh(c)));
    } else return null;
    if (!Number.isFinite(y)) return null;
    out[i] = y;
  }
  return out;
}

export function estimateWindowJS(bundle, rgb) {
  if (!isValidRgbWindow(rgb)) {
    return { bpm: null, reason: "non_finite_input", wave: null };
  }
  if (detectAwbStep(rgb)) {
    return { bpm: null, reason: "awb_step", wave: null };
  }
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
        data[chIdx * length + t] = Math.fround(rgb[t][r][c] / m - 1);
      }
    }
  }

  for (const layer of bundle.manifest.layers) {
    if (layer.type === "conv1d") {
      const w = bundle.tensors.get(layer.weight);
      const b = layer.bias ? bundle.tensors.get(layer.bias) : null;
      const res = runConv1D(
        data, layer.in_channels ?? channels, length, layer.out_channels,
        layer.kernel_size, w, b, layer.stride ?? 1, layer.padding ?? 0, layer.dilation ?? 1,
      );
      if (!res) return { bpm: null, reason: "non_finite_score", wave: null };
      data = res.data;
      channels = res.channels;
      length = res.length;
    } else if (layer.type === "gelu" || layer.type === "relu") {
      data = applyAct(data, layer.type);
      if (!data) return { bpm: null, reason: "non_finite_score", wave: null };
    } else if (layer.type === "freq_head") {
      const waveF32 = data.subarray(0, length);
      const wave = Float64Array.from(waveF32);
      if (!allFinite(wave)) return { bpm: null, reason: "non_finite_score", wave: null };
      const amp = std1d(wave);
      if (amp < 1e-6) return { bpm: null, reason: "weak_signal", wave: Array.from(waveF32) };
      const m = mean1d(wave);
      const win = new Float64Array(length);
      for (let i = 0; i < length; i++) win[i] = (wave[i] - m) * HANN_600[i];
      const { re, im } = complexFFT1800(win);
      const p = new Float64Array(901);
      for (let k = 0; k <= 900; k++) p[k] = re[k] * re[k] + im[k] * im[k];
      let bandSum = 0;
      for (let k = BPM_MIN; k <= BPM_MAX; k++) bandSum += p[k];
      const denom = Math.max(1e-15, bandSum);
      for (let k = 0; k <= 900; k++) p[k] /= denom;

      let bestBpm = BPM_MIN, bestPow = -Infinity;
      let strongestAll = 30, maxAll = -Infinity;
      for (let k = 30; k <= 210; k++) {
        if (p[k] > maxAll) { maxAll = p[k]; strongestAll = k; }
        if (k >= BPM_MIN && k <= BPM_MAX && p[k] > bestPow) { bestPow = p[k]; bestBpm = k; }
      }
      if ((strongestAll < 42 || strongestAll > 180) && maxAll > bestPow * 1.1) {
        return { bpm: null, reason: "outside_band", wave: Array.from(waveF32) };
      }
      let rival = 0;
      for (let k = BPM_MIN; k <= BPM_MAX; k++) {
        if (Math.abs(k - bestBpm) > 10 && p[k] > rival) rival = p[k];
      }
      if (bestBpm < 55 || bestBpm > 165) {
        return { bpm: null, reason: "outside_band", wave: Array.from(waveF32) };
      }
      if (bestPow < 1.5 * rival || bestPow < 0.08) {
        return { bpm: null, reason: "weak_signal", wave: Array.from(waveF32) };
      }
      return { bpm: bestBpm, reason: null, wave: Array.from(waveF32) };
    }
  }
  return { bpm: null, reason: "missing_freq_head", wave: null };
}

// CLI mode: node verify_browser_v1.mjs <manifest.json> <parity_cases.json> [--model-runtime <path>]
if (import.meta.url === `file://${process.argv[1]}`) {
  const manifestPath = process.argv[2];
  const parityPath = process.argv[3];
  const runtimeIdx = process.argv.indexOf("--model-runtime");
  const modelRuntimePath = runtimeIdx >= 0 ? process.argv[runtimeIdx + 1] : null;

  if (!manifestPath || !parityPath) {
    console.error("Usage: node verify_browser_v1.mjs <manifest.json> <parity_cases.json> [--model-runtime <path>]");
    process.exit(2);
  }

  const bundle = loadBundleFromDisk(manifestPath);
  const cases = JSON.parse(fs.readFileSync(parityPath, "utf8"));

  let maxAbsDiff = 0;
  let bpmMatches = 0;
  let reasonMatches = 0;
  let waveCount = 0;
  const failures = [];

  for (const c of cases) {
    const res = estimateWindowJS(bundle, c.rgb);
    if (res.bpm === c.py_bpm) bpmMatches++;
    else failures.push({ id: c.id, kind: "bpm_mismatch", py: c.py_bpm, js: res.bpm });

    if (res.reason === c.py_reason) reasonMatches++;
    else failures.push({ id: c.id, kind: "reason_mismatch", py: c.py_reason, js: res.reason });

    if (c.py_wave && res.wave) {
      waveCount++;
      for (let i = 0; i < WINDOW_SAMPLES; i++) {
        const diff = Math.abs(res.wave[i] - c.py_wave[i]);
        if (diff > maxAbsDiff) maxAbsDiff = diff;
      }
    }
  }

  // Latency benchmark on first valid positive case (10 warmup + 60 timed)
  const benchRgb = cases.find((c) => c.py_bpm != null)?.rgb || cases[0].rgb;
  for (let i = 0; i < 10; i++) estimateWindowJS(bundle, benchRgb);
  const times = [];
  for (let i = 0; i < 60; i++) {
    const t0 = performance.now();
    estimateWindowJS(bundle, benchRgb);
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const medianMs = times[Math.floor(times.length / 2)];
  const p95Ms = times[Math.floor(times.length * 0.95)];

  // Optional direct compatibility check against webapp/public/model_runtime.mjs
  let runtimeCompat = null;
  if (modelRuntimePath && fs.existsSync(modelRuntimePath)) {
    const mod = await import(`file://${path.resolve(modelRuntimePath)}`);
    const rt = new mod.ModelRuntime();
    const manifestObj = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
    const binBuf = fs.readFileSync(path.join(path.dirname(manifestPath), manifestObj.weights_file));
    const ab = binBuf.buffer.slice(binBuf.byteOffset, binBuf.byteOffset + binBuf.byteLength);
    await rt.loadBundle(manifestObj, ab);
    const parsedBundle = await mod.parseWeightBundle(manifestObj, ab);
    let graphMatches = 0;
    let graphTotal = 0;
    let estMatches = 0;
    for (const c of cases) {
      const r = rt.estimate(c.rgb);
      if (r.bpm === c.py_bpm && (r.reason ?? null) === (c.py_reason ?? null)) estMatches++;
      // Direct neural graph check on all cases that reached the neural graph (non-NaN, non-AWB)
      if (c.py_wave) {
        graphTotal++;
        const g = mod.runTemporalConv1DGraph(c.rgb, parsedBundle.layers, parsedBundle.tensors);
        if (g.ok && g.bpm === c.py_bpm && (g.reason ?? null) === (c.py_reason ?? null)) graphMatches++;
      }
    }
    for (let i = 0; i < 10; i++) rt.estimate(benchRgb);
    const rtTimes = [];
    for (let i = 0; i < 60; i++) {
      const t0 = performance.now();
      rt.estimate(benchRgb);
      rtTimes.push(performance.now() - t0);
    }
    rtTimes.sort((a, b) => a - b);
    runtimeCompat = {
      path: modelRuntimePath,
      loaded_info: rt.info,
      neural_graph_matches: `${graphMatches}/${graphTotal}`,
      neural_graph_all_matched: graphMatches === graphTotal,
      full_estimate_matches: `${estMatches}/${cases.length}`,
      median_ms: Number(rtTimes[Math.floor(rtTimes.length / 2)].toFixed(3)),
      p95_ms: Number(rtTimes[Math.floor(rtTimes.length * 0.95)].toFixed(3)),
    };
  }

  const report = {
    total_cases: cases.length,
    wave_cases_compared: waveCount,
    max_abs_diff: maxAbsDiff,
    parity_pass: maxAbsDiff < 1e-5 && bpmMatches === cases.length && reasonMatches === cases.length,
    bpm_matches: `${bpmMatches}/${cases.length}`,
    reason_matches: `${reasonMatches}/${cases.length}`,
    median_ms: Number(medianMs.toFixed(3)),
    p95_ms: Number(p95Ms.toFixed(3)),
    latency_pass: medianMs < 5.0,
    total_params: bundle.totalParams,
    weights_bytes: bundle.binBytes,
    weights_sha256: bundle.sha256,
    model_runtime_compat: runtimeCompat,
    failures: failures.slice(0, 10),
  };
  console.log(JSON.stringify(report, null, 2));
  if (!report.parity_pass || !report.latency_pass || (runtimeCompat && !runtimeCompat.neural_graph_all_matched)) {
    process.exit(1);
  }
}
