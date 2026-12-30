#!/usr/bin/env node
/**
 * Pure Node.js built-in ESM evaluator for MirrXor Cross-Device Parity Verifier.
 *
 * Loads staged Browser ESM modules from <stagingDir>/js/ (extracted read-only via
 * `git show <sha>:<path>`) and evaluates all 9 preregistered subsystems (540
 * canonical deterministic vectors) single-threaded with zero third-party deps.
 *
 * Usage:
 *   node --single-threaded node_runner.mjs <stagingDir> <manifestPath> <outPath>
 */

import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { pathToFileURL } from "node:url";

const [stagingDir, manifestPath, outPath] = process.argv.slice(2);
if (!stagingDir || !manifestPath || !outPath) {
  console.error("Usage: node node_runner.mjs <stagingDir> <manifestPath> <outPath>");
  process.exit(2);
}

function nonFiniteReviver(_key, val) {
  if (val && typeof val === "object" && !Array.isArray(val)) {
    const keys = Object.keys(val);
    if (keys.length === 1 && keys[0] === "__nonfinite__") {
      const tag = val.__nonfinite__;
      if (tag === "NaN") return Number.NaN;
      if (tag === "Inf") return Number.POSITIVE_INFINITY;
      if (tag === "-Inf") return Number.NEGATIVE_INFINITY;
    }
  }
  return val;
}

function sanitizeValue(val) {
  if (typeof val === "number") {
    if (Number.isNaN(val)) return { __nonfinite__: "NaN" };
    if (val === Number.POSITIVE_INFINITY) return { __nonfinite__: "Inf" };
    if (val === Number.NEGATIVE_INFINITY) return { __nonfinite__: "-Inf" };
    if (Object.is(val, -0)) return 0;
    return val;
  }
  if (Array.isArray(val)) return val.map(sanitizeValue);
  if (ArrayBuffer.isView(val)) return Array.from(val, sanitizeValue);
  if (val && typeof val === "object") {
    const out = {};
    for (const k of Object.keys(val)) {
      out[k] = sanitizeValue(val[k]);
    }
    return out;
  }
  return val;
}

function readJsonRevived(filePath) {
  return JSON.parse(fs.readFileSync(filePath, "utf8"), nonFiniteReviver);
}

async function importStaged(relPath) {
  const abs = path.join(stagingDir, "js", relPath);
  return import(pathToFileURL(abs).href);
}

function readF64File(filePath) {
  if (!filePath || !fs.existsSync(filePath)) return new Float64Array(0);
  const buf = fs.readFileSync(filePath);
  return new Float64Array(buf.buffer, buf.byteOffset, buf.byteLength >> 3);
}

function summarizeArrayMetrics(arr) {
  let maxAbs = 0.0;
  let sumSq = 0.0;
  let sum = 0.0;
  const n = arr.length;
  for (let i = 0; i < n; i++) {
    const v = arr[i];
    const av = Math.abs(v);
    if (av > maxAbs) maxAbs = av;
    sumSq += v * v;
    sum += v;
  }
  return {
    len: n,
    max_abs: maxAbs,
    l2: Math.sqrt(sumSq),
    sum,
  };
}

function evalS1(mod, fixturePath) {
  const bundle = readJsonRevived(fixturePath);
  const results = {};
  for (const vec of bundle.vectors) {
    results[vec.id] = mod.evaluateVector(vec);
  }
  return results;
}

async function evalS2(mod, fixturePath) {
  const results = {};
  const rl = readline.createInterface({
    input: fs.createReadStream(fixturePath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    if (!line.trim()) continue;
    const item = JSON.parse(line);
    const res = mod.evaluateWindowVeto(item.window, mod.UNIFIED_FLOOR_CONFIG);
    const rm = res.metadata.rawMetrics;
    results[item.id] = {
      bpm: res.bpm,
      pos_bpm: res.posBpm,
      reasons: res.reasons,
      quality: res.rawQuality,
      bg_valid_patches: res.metadata.bgValidPatches,
      bg_unavailable: res.metadata.bgUnavailable,
      vfr_danger: res.metadata.vfrDanger,
      measured_fps: rm.measuredFps,
      iqr_ratio: rm.iqrRatio,
      ntsc_beat_snr: rm.ntscBeatSnr,
      v1_max_snr: rm.v1MaxSnr,
      v1_max_e: rm.v1MaxE,
      bg_msc_at_bpm: rm.bgMscAtBpm,
      rs_band_snr_at_bpm: rm.rsBandSnrAtBpm,
      rs_band_inband_rms: rm.rsBandInbandRms,
    };
  }
  return results;
}

function summarizeCg(res) {
  return {
    accepted: res.accepted,
    bpm: res.bpm,
    snrDb: res.snrDb,
    reasons: res.reasons,
    adaptiveMode: res.adaptiveMode,
    droppedForehead: res.droppedForehead,
    uxAdvisories: res.uxAdvisories,
    invalidInput: res.invalidInput,
    invalidReason: res.invalidReason,
    gates: {
      awbStep: res.gates.awbStep.triggered,
      cg1: res.gates.cg1.triggered,
      cg2: res.gates.cg2.triggered,
      cg3: res.gates.cg3.triggered,
      cg3Tier: res.gates.cg3.tier,
      cg4: res.gates.cg4.triggered,
      cg5: res.gates.cg5.triggered,
      cg6Active: res.gates.cg6.active,
    },
    observables: res.observables,
  };
}

function evalS3(mod, fixturePath, binPath) {
  const bundle = readJsonRevived(fixturePath);
  const f64 = readF64File(binPath);
  const results = {};
  for (const item of bundle.vectors) {
    let wd;
    if (item.malformed) {
      wd = item.rawWindow;
    } else {
      const n = item.n;
      let off = item.offset;
      const slice = () => {
        const s = f64.subarray(off, off + n);
        off += n;
        return s;
      };
      const roisMasked = [0, 1, 2].map(() => [slice(), slice(), slice()]);
      const bgPatches = [0, 1].map(() => [slice(), slice(), slice()]);
      const fClip = [0, 1, 2].map(() => slice());
      wd = { roisMasked, bgPatches, fClip, fps: item.fps };
    }
    const cal = mod.evaluateCaptureGates(wd, { policy: "calibrated" });
    const verb = mod.evaluateCaptureGates(wd, { policy: "verbatim" });
    results[item.id] = {
      cal: summarizeCg(cal),
      verb: summarizeCg(verb),
    };
  }
  return results;
}

function evalS4(mod, fixturePath, binPath) {
  const bundle = readJsonRevived(fixturePath);
  const f64 = readF64File(binPath);
  const results = {};
  for (const item of bundle.vectors) {
    let rgb;
    if (item.rawRgb !== undefined) {
      rgb = item.rawRgb;
    } else {
      const tLen = item.tLen;
      let off = item.offset;
      rgb = new Array(tLen);
      for (let t = 0; t < tLen; t++) {
        const frame = new Array(3);
        for (let r = 0; r < 3; r++) {
          frame[r] = [f64[off], f64[off + 1], f64[off + 2]];
          off += 3;
        }
        rgb[t] = frame;
      }
    }
    const triggered = mod.detectAwbStep(rgb);
    const metrics = mod.computeAwbStepMetrics(rgb);
    results[item.id] = {
      triggered,
      metrics_triggered: metrics.triggered,
      invalid: metrics.invalid,
      sigma: metrics.sigma ? Array.from(metrics.sigma) : null,
      scales: metrics.scales.map((sc) => ({
        w: sc.w,
        mLen: sc.mLen,
        triggered: sc.triggered,
        step_summary: summarizeArrayMetrics(sc.step),
        sigma_step: Array.from(sc.sigmaStep),
      })),
      edge: metrics.edge
        ? {
            w: metrics.edge.w,
            count: metrics.edge.count,
            triggered: metrics.edge.triggered,
            step_summary: summarizeArrayMetrics(metrics.edge.step),
            sigma_step: Array.from(metrics.edge.sigmaStep),
          }
        : null,
    };
  }
  return results;
}

function evalS5(bleMod, hrvMod, corrMod, fixturePath) {
  const bundle = readJsonRevived(fixturePath);
  const results = {};

  for (const vec of bundle.vectors) {
    const op = vec.op;
    const inp = vec.input;
    if (op === "ble_parse_hrm") {
      try {
        const bytes = Uint8Array.from(inp.bytes);
        const parsed = bleMod.parseHeartRateMeasurement(bytes, inp.options ?? {});
        const out = { ok: true, parsed };
        if (inp.reconstructEndMs !== undefined) {
          out.beats = bleMod.reconstructBeatTimestampsMs(inp.reconstructEndMs, parsed.rrMs);
        }
        results[vec.id] = out;
      } catch (err) {
        results[vec.id] = { ok: false, errorCode: err.code ?? "ERR_UNKNOWN" };
      }
    } else if (op === "ble_parse_bsl") {
      try {
        const bytes = Uint8Array.from(inp.bytes);
        results[vec.id] = { ok: true, result: bleMod.parseBodySensorLocation(bytes) };
      } catch (err) {
        results[vec.id] = { ok: false, errorCode: err.code ?? "ERR_UNKNOWN" };
      }
    } else if (op === "ble_adapter") {
      const normalizedNames = (inp.deviceNames ?? []).map((n) => bleMod.normalizeBleSource(n));
      const records = [];
      const wearableTuples = [];
      const samples = [];
      let prevEndMs = null;
      for (const pkt of inp.packets ?? []) {
        const parsed = bleMod.parseHeartRateMeasurement(Uint8Array.from(pkt.bytes), { strict: true });
        const rec = bleMod.toCorrelationRecord(parsed, {
          endMs: pkt.endMs,
          prevEndMs,
          source: pkt.source,
          maxGapMs: pkt.maxGapMs ?? 5000,
        });
        prevEndMs = rec[1];
        records.push(rec);
        const wt = bleMod.toWearableTuple(rec);
        if (wt !== null) wearableTuples.push(wt);
        samples.push(bleMod.toCorrelationSample(rec));
      }
      const windowSamples = inp.windowBounds
        ? bleMod.wearableTuplesToCorrelationSamples(wearableTuples, inp.windowBounds)
        : [];
      results[vec.id] = {
        ok: true,
        normalizedNames,
        records,
        wearableTuples,
        samples,
        windowSamples,
      };
    } else if (op === "hrv_compute") {
      const res = hrvMod.computeHrvFromRr(inp.data, inp.options ?? {});
      results[vec.id] = res;
    } else if (op === "hrv_ticks") {
      const res = hrvMod.computeHrvFromBleTicks(inp.ticks, inp.options ?? {});
      results[vec.id] = res;
    } else if (op === "hrv_session") {
      const sess = new hrvMod.BleRrHrvSession(inp.sessionOptions ?? {});
      sess.pushReadings(inp.readings);
      const res = sess.evaluate(inp.evalOptions ?? {});
      results[vec.id] = {
        size: sess.size,
        result: res,
      };
    } else if (op === "corr_parse_health") {
      try {
        const samples = corrMod.parseHealth(inp.text);
        results[vec.id] = { ok: true, count: samples.length, samples };
      } catch {
        results[vec.id] = { ok: false, errorCode: "ERR_PARSE_HEALTH" };
      }
    } else if (op === "corr_correlate") {
      try {
        const res = corrMod.correlate(inp.session, inp.samples, inp.profile);
        results[vec.id] = { ok: true, result: res };
      } catch {
        results[vec.id] = { ok: false, errorCode: "ERR_CORRELATE" };
      }
    } else {
      throw new Error(`Unknown S5 op: ${op}`);
    }
  }
  return results;
}

async function evalS6(d7Mod, fixturePath) {
  const results = {};
  const rl = readline.createInterface({
    input: fs.createReadStream(fixturePath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    if (!line.trim()) continue;
    const vec = JSON.parse(line, nonFiniteReviver);
    if (vec.kind === "valid") {
      const res = d7Mod.runD7Guard(vec.rgb, {
        fs: vec.fs,
        bgRgb: vec.bg_rgb,
        allowDechirp: vec.allow_dechirp,
      });
      results[vec.id] = {
        kind: "valid",
        threw: false,
        accepted: res.accepted,
        bpm: res.bpm,
        score: res.score,
        reason: res.reason,
        failReasons: res.failReasons,
        axes: res.axes,
        evidence: res.evidence,
      };
    } else if (vec.kind === "invalid_input") {
      let threw = false;
      try {
        d7Mod.runD7Guard(vec.rgb, {
          fs: vec.fs,
          bgRgb: vec.bg_rgb,
          allowDechirp: vec.allow_dechirp,
        });
      } catch {
        threw = true;
      }
      results[vec.id] = {
        kind: "invalid_input",
        threw,
      };
    } else if (vec.kind === "nan_evidence") {
      const ev = { ...d7Mod.extractD7Evidence(vec.rgb, { fs: vec.fs, bgRgb: vec.bg_rgb }) };
      ev[vec.poison_field] = vec.poison_value;
      const dec = d7Mod.evaluateD7(ev);
      results[vec.id] = {
        kind: "nan_evidence",
        threw: false,
        accepted: dec.accepted,
        bpm: dec.bpm,
        score: dec.score,
        reason: dec.reason,
        failReasons: dec.failReasons,
        axes: dec.axes,
      };
    } else {
      throw new Error(`Unknown S6 kind: ${vec.kind}`);
    }
  }
  return results;
}

const S7_POLICIES = [
  "legacy_3roi_pos",
  "always_forehead_only",
  "jaw_veto_only",
  "unguarded_forehead_fallback",
  "p0_p1_guarded",
];

const S7_ROI_SUMMARY_KEYS = [
  "bpm_cand",
  "amp",
  "common",
  "peak_phase",
  "support",
  "mass",
  "margin",
  "outside_band",
  "peak_score",
];

const S7_KIN_SCALAR_KEYS = [
  "jaw_rms",
  "jaw_cardiac_rms",
  "jaw_chew_conc",
  "jaw_chew_prom",
  "jaw_chew_bpm",
  "jaw_peak_bpm",
  "jaw_peak_conc",
  "jaw_peak_prom",
  "mar_rms",
  "mar_cardiac_rms",
  "mar_chew_conc",
  "mar_chew_prom",
  "mar_chew_bpm",
  "mar_peak_bpm",
  "mar_peak_conc",
  "mar_peak_prom",
  "lip_strain_rms",
  "lip_strain_mean_abs",
  "brow_rms",
  "brow_cardiac_rms",
  "brow_p95_dev",
  "yaw_p90_abs",
  "pitch_p90_abs",
  "ang_vel_p90",
  "pose_cardiac_rms",
  "pose_peak_bpm",
  "pose_peak_conc",
  "pose_peak_prom",
  "forehead_skin_p10",
  "cheek_skin_p10",
  "cheek_vs_forehead_ratio",
];

function pickKeys(obj, keys) {
  const out = {};
  for (const k of keys) out[k] = obj[k];
  return out;
}

async function evalS7(jawMod, fixturePath) {
  const results = {};
  const rl = readline.createInterface({
    input: fs.createReadStream(fixturePath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    if (!line.trim()) continue;
    const rec = JSON.parse(line, nonFiniteReviver);
    if (rec.meta && rec.meta.helper === "zero_iod") {
      const [a, b, c, d] = rec.meta.pts;
      rec.kin.d_jaw[rec.meta.idx] = jawMod.normalizeJawDistance(a, b, c, d);
    } else if (rec.meta && rec.meta.helper === "zero_mar") {
      const [a, b, c, d] = rec.meta.pts;
      rec.kin.mar[rec.meta.idx] = jawMod.computeMouthAspectRatio(a, b, c, d);
    }
    const p01Direct = jawMod.evaluatePolicy(rec.rois, rec.kin, "p0_p1_guarded");
    const pre = jawMod.precomputeWindow(rec.rois, rec.kin, { includeLegacy: true });
    const polResults = {};
    for (const pol of S7_POLICIES) {
      polResults[pol] = jawMod.evaluatePrecomputed(pre, pol);
    }
    const posSummary = rec.check_pos
      ? summarizeArrayMetrics(jawMod.posTrace(rec.rois.left_malar))
      : null;
    results[rec.id] = {
      valid: pre.valid,
      p01_direct_matches:
        JSON.stringify(p01Direct) === JSON.stringify(polResults.p0_p1_guarded),
      results: polResults,
      scalars: pre.valid
        ? {
            legacy_3roi: pickKeys(pre.legacy_3roi, S7_ROI_SUMMARY_KEYS),
            full_4roi: pickKeys(pre.full_4roi, S7_ROI_SUMMARY_KEYS),
            upper_2roi: pickKeys(pre.upper_2roi, S7_ROI_SUMMARY_KEYS),
            kin: pickKeys(pre.kin, S7_KIN_SCALAR_KEYS),
          }
        : null,
      pos_summary: posSummary,
    };
  }
  return results;
}

function applyActF32(x, kind) {
  const out = new Float32Array(x.length);
  for (let i = 0; i < x.length; i++) {
    const v = x[i];
    let y;
    if (kind === "relu") {
      y = v > 0 ? v : 0;
    } else if (kind === "gelu") {
      const c = Math.sqrt(2 / Math.PI) * (v + 0.044715 * v * v * v);
      y = Math.fround(0.5 * v * (1 + Math.tanh(c)));
    } else if (kind === "tanh") {
      y = Math.fround(Math.tanh(v));
    } else if (kind === "silu") {
      y = Math.fround(v / (1 + Math.exp(-v)));
    } else {
      return null;
    }
    if (!Number.isFinite(y)) return null;
    out[i] = y;
  }
  return out;
}

function forwardRawWaveformViaRuntime(mod, rgb, parsedBundle) {
  const length0 = mod.WINDOW_SAMPLES;
  let channels = 9;
  let length = length0;
  let data = new Float32Array(channels * length);
  for (let r = 0; r < 3; r++) {
    for (let c = 0; c < 3; c++) {
      const chIdx = r * 3 + c;
      let m = 0;
      for (let t = 0; t < length; t++) m += rgb[t][r][c];
      m = Math.max(1, m / length);
      for (let t = 0; t < length; t++) {
        const v = Math.fround(rgb[t][r][c] / m - 1);
        if (!Number.isFinite(v)) return null;
        data[chIdx * length + t] = v;
      }
    }
  }
  for (const layer of parsedBundle.layers) {
    if (layer.type === "conv1d") {
      const w = parsedBundle.tensors.get(layer.weight);
      const b = layer.bias ? parsedBundle.tensors.get(layer.bias) : null;
      const res = mod.runConv1DFloat32(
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
      if (!res) return null;
      data = res.data;
      channels = res.channels;
      length = res.length;
    } else if (
      layer.type === "gelu" ||
      layer.type === "relu" ||
      layer.type === "tanh" ||
      layer.type === "silu"
    ) {
      data = applyActF32(data, layer.type);
      if (!data) return null;
    } else if (layer.type === "freq_head") {
      break;
    } else {
      return null;
    }
  }
  return Array.from(data.subarray(0, length));
}

async function evalS8(mod, fixturePath, manifestPath, binPath) {
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const buf = fs.readFileSync(binPath);
  const ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);

  const rt = new mod.ModelRuntime();
  await rt.loadBundle(manifest, ab);
  const parsedBundle = await mod.parseWeightBundle(manifest, ab);

  const results = {};
  const rl = readline.createInterface({
    input: fs.createReadStream(fixturePath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    if (!line.trim()) continue;
    const item = JSON.parse(line, nonFiniteReviver);
    if (item.kind === "corrupt_bundle") {
      let rejected = false;
      try {
        const badBin =
          item.bin_b64 !== null && item.bin_b64 !== undefined
            ? (() => {
                const b = Buffer.from(item.bin_b64, "base64");
                return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
              })()
            : null;
        await mod.parseWeightBundle(item.manifest, badBin);
      } catch {
        rejected = true;
      }
      results[item.id] = {
        kind: "corrupt_bundle",
        rejected,
      };
    } else {
      const est = rt.estimate(item.rgb);
      let wave = null;
      if (
        item.kind === "valid" &&
        est.reason !== "non_finite_input" &&
        est.reason !== "awb_step"
      ) {
        wave = forwardRawWaveformViaRuntime(mod, item.rgb, parsedBundle);
      }
      results[item.id] = {
        kind: item.kind,
        accepted: est.bpm !== null && est.bpm !== undefined,
        bpm: est.bpm ?? null,
        reason: est.reason ?? null,
        snr_db: est.snrDb ?? null,
        wave,
      };
    }
  }
  return results;
}

async function evalS9(mod, fixturePath) {
  const rt = new mod.ModelRuntime();
  const results = {};
  const rl = readline.createInterface({
    input: fs.createReadStream(fixturePath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });
  for await (const line of rl) {
    if (!line.trim()) continue;
    const item = JSON.parse(line, nonFiniteReviver);
    const est = rt.estimate(item.rgb, item.background ?? null);
    const builtinAwb = mod.detectBuiltinAwbStep(item.rgb);
    let posSummary = null;
    if (item.check_pos && Array.isArray(item.rgb) && item.rgb.length === 600) {
      const roi0 = item.rgb.map((f) => f[0]);
      posSummary = summarizeArrayMetrics(mod.posSignal(roi0));
    }
    results[item.id] = {
      group: item.group,
      accepted: est.bpm !== null && est.bpm !== undefined,
      bpm: est.bpm ?? null,
      reason: est.reason ?? null,
      snr_db: est.snrDb ?? null,
      builtin_awb: builtinAwb,
      pos_summary: posSummary,
    };
  }
  return results;
}

async function main() {
  const manifest = readJsonRevived(manifestPath);
  const [
    s1Mod,
    s2Mod,
    s3Mod,
    s4Mod,
    bleMod,
    hrvMod,
    corrMod,
    s6Mod,
    s7Mod,
    s89Mod,
  ] = await Promise.all([
    importStaged("compression_guard.mjs"),
    importStaged("flicker_veto.mjs"),
    importStaged("cg_gate.mjs"),
    importStaged("model_runtime.mjs"),
    importStaged("ble_hr_parser.mjs"),
    importStaged("rr_hrv_engine.mjs"),
    importStaged("correlation.js"),
    importStaged("d7_guard.mjs"),
    importStaged("jaw_veto.mjs"),
    importStaged("model_runtime_main.mjs"),
  ]);

  const out = {
    S1: evalS1(s1Mod, manifest.S1.fixturePath),
    S2: await evalS2(s2Mod, manifest.S2.fixturePath),
    S3: evalS3(s3Mod, manifest.S3.fixturePath, manifest.S3.binPath),
    S4: evalS4(s4Mod, manifest.S4.fixturePath, manifest.S4.binPath),
    S5: evalS5(bleMod, hrvMod, corrMod, manifest.S5.fixturePath),
    S6: await evalS6(s6Mod, manifest.S6.fixturePath),
    S7: await evalS7(s7Mod, manifest.S7.fixturePath),
    S8: await evalS8(
      s89Mod,
      manifest.S8.fixturePath,
      manifest.S8.bundleManifestPath,
      manifest.S8.bundleBinPath,
    ),
    S9: await evalS9(s89Mod, manifest.S9.fixturePath),
  };

  fs.writeFileSync(outPath, JSON.stringify(sanitizeValue(out)), "utf8");
}

await main();
