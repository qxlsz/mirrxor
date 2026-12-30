#!/usr/bin/env node
/**
 * Pure Node.js built-in ESM evaluator for MirrXor Cross-Device Parity Verifier.
 *
 * Loads staged Browser ESM modules from <stagingDir>/js/ (extracted read-only via
 * `git show <sha>:<path>`) and evaluates all 5 preregistered subsystems (280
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
  ] = await Promise.all([
    importStaged("compression_guard.mjs"),
    importStaged("flicker_veto.mjs"),
    importStaged("cg_gate.mjs"),
    importStaged("model_runtime.mjs"),
    importStaged("ble_hr_parser.mjs"),
    importStaged("rr_hrv_engine.mjs"),
    importStaged("correlation.js"),
  ]);

  const out = {
    S1: evalS1(s1Mod, manifest.S1.fixturePath),
    S2: await evalS2(s2Mod, manifest.S2.fixturePath),
    S3: evalS3(s3Mod, manifest.S3.fixturePath, manifest.S3.binPath),
    S4: evalS4(s4Mod, manifest.S4.fixturePath, manifest.S4.binPath),
    S5: evalS5(bleMod, hrvMod, corrMod, manifest.S5.fixturePath),
  };

  fs.writeFileSync(outPath, JSON.stringify(sanitizeValue(out)), "utf8");
}

await main();
