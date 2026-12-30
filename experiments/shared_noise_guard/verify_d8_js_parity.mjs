/**
 * File-based ($TMPDIR JSONL) cross-language parity & latency verifier:
 * Python D8_multi_axis_guard (b140bf8) vs browser-pure JS d8_guard.mjs.
 *
 * Streams d8_parity_batch.jsonl line-by-line (zero interactive stdio pipes, low RSS),
 * checks 100.0% decision/reason/failReasons/axes/throw parity (P1), <= 1e-6 max scalar
 * diff across all 37 D8 scalar fields + bpm + score (P2), and < 2.0 ms median latency
 * + < 28 KB bundle size (P3).
 *
 * Usage:
 *   node experiments/shared_noise_guard/verify_d8_js_parity.mjs \
 *     --batch "$TMPDIR/d8_parity_batch.jsonl" \
 *     --summary-out "$TMPDIR/d8_parity_summary.json"
 */
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";

import { evaluateD8, extractD8Evidence, runD8Guard } from "./d8_guard.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MODULE_PATH = path.join(HERE, "d8_guard.mjs");

const SCALAR_FIELDS = [
  "bpm",
  "amp",
  "d7_bpm",
  "d7_slope_bpm_s",
  "d7_chrom_amp",
  "d7_snr",
  "d7_lsnr",
  "d7_sub_agree",
  "d7_sub_snr_2nd",
  "d7_plv8",
  "d7_ecoh8",
  "d7_a_nb",
  "d7_h34",
  "d7_max_q_crest",
  "d7_rho_chrom",
  "d7_illum_snr",
  "d7_a_norm",
  "d7_zp_norm",
  "d7_angle_deg",
  "d7_c_pair",
  "d7_min_pair_snr",
  "d7_third_roi_snr",
  "d7_third_amp_ratio",
  "d7_third_cos",
  "d7_min_chrom_cos",
  "d7_min_rgb_cos",
  "d7_bg_snr",
  "d7_bg_coh_raw",
  "d7_bg_coh_post",
  "d7_bg_eta",
  "d7_rival_snr",
  "d8_roundness",
  "d8_sub55_ratio",
  "d8_rival_twin_ratio",
  "d8_bg_peak_snr",
  "d8_bg_peak_bpm",
  "d8_bg_lag_s",
];

function parseArgs(argv) {
  const out = { batch: "", summaryOut: "" };
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === "--batch" && argv[i + 1]) out.batch = argv[++i];
    else if (argv[i] === "--summary-out" && argv[i + 1]) out.summaryOut = argv[++i];
  }
  if (!out.batch) {
    const tmp = process.env.TMPDIR || "";
    if (!tmp) throw new Error("Pass --batch <path> or set TMPDIR");
    out.batch = path.join(tmp, "d8_parity_batch.jsonl");
  }
  return out;
}

function applyBadJs(rgb, bg, fsVal, injectBad) {
  if (!injectBad) return { rgb, bg, fsVal };
  if (injectBad === "fs_nan") return { rgb, bg, fsVal: Number.NaN };
  if (injectBad === "fs_bool") return { rgb, bg, fsVal: true };
  if (injectBad === "fs_str") return { rgb, bg, fsVal: "30.0" };
  if (injectBad === "rgb_nan") rgb[1][2][100] = Number.NaN;
  else if (injectBad === "rgb_inf") rgb[0][1][200] = Number.POSITIVE_INFINITY;
  else if (injectBad === "rgb_ninf") rgb[2][0][300] = Number.NEGATIVE_INFINITY;
  else if (injectBad === "rgb_bool_true") rgb[1][1][50] = true;
  else if (injectBad === "rgb_bool_false") rgb[0][2][51] = false;
  else if (injectBad === "rgb_str") rgb[2][1][52] = "122.0";
  else if (injectBad === "rgb_null") rgb[1][0][53] = null;
  else if (injectBad === "bg_nan") bg[1][50] = Number.NaN;
  else if (injectBad === "bg_bool") bg[2][50] = false;
  return { rgb, bg, fsVal };
}

function sameArray(a, b) {
  return Array.isArray(a) && Array.isArray(b) && a.length === b.length && a.every((v, i) => v === b[i]);
}

function sameAxes(a, b) {
  for (const k of ["integrity", "bg", "spec", "temp", "bvp", "roi"]) {
    if (Boolean(a[k]) !== Boolean(b[k])) return false;
  }
  return true;
}

async function main() {
  const { batch, summaryOut } = parseArgs(process.argv.slice(2));
  const tWall0 = performance.now();

  // Warm up V8 JIT on first 12 valid vectors (streamed)
  {
    let warm = 0;
    const rlWarm = readline.createInterface({
      input: fs.createReadStream(batch, "utf8"),
      crlfDelay: Infinity,
    });
    for await (const line of rlWarm) {
      if (!line) continue;
      const vec = JSON.parse(line);
      if (vec.kind === "valid") {
        runD8Guard(vec.rgb, {
          fs: vec.fs,
          bgRgb: vec.bg_rgb,
          allowDechirp: vec.allow_dechirp,
          allowBgRetime: vec.allow_bg_retime,
          disable: vec.disable,
        });
        if (++warm >= 12) break;
      }
    }
    rlWarm.close();
  }

  const maxDiffByField = { score: 0, decision_bpm: 0 };
  const worstCaseByField = { score: "", decision_bpm: "" };
  for (const k of SCALAR_FIELDS) {
    maxDiffByField[k] = 0;
    worstCaseByField[k] = "";
  }
  let maxRawAngleDiff = 0;

  const decisionMismatches = [];
  const reasonMismatches = [];
  const failReasonsMismatches = [];
  const axesMismatches = [];
  const throwMismatches = [];
  let bgPresentMismatches = 0;
  const counts = { total: 0, valid: 0, invalid_input: 0, nan_evidence: 0 };
  const latenciesMs = [];

  const rl = readline.createInterface({
    input: fs.createReadStream(batch, "utf8"),
    crlfDelay: Infinity,
  });

  for await (const line of rl) {
    if (!line) continue;
    const vec = JSON.parse(line);
    const py = vec.py;
    counts.total++;
    counts[vec.kind]++;

    if (vec.kind === "valid") {
      const opts = {
        fs: vec.fs,
        bgRgb: vec.bg_rgb,
        allowDechirp: vec.allow_dechirp,
        allowBgRetime: vec.allow_bg_retime,
        disable: vec.disable,
      };
      const t0 = performance.now();
      const res = runD8Guard(vec.rgb, opts);
      const dt = performance.now() - t0;
      latenciesMs.push(dt);

      if (Boolean(res.accepted) !== Boolean(py.accepted)) {
        decisionMismatches.push(`${vec.id}: py=${py.accepted}(${py.reason}) js=${res.accepted}(${res.reason})`);
      }
      if (res.reason !== py.reason) {
        reasonMismatches.push(`${vec.id}: py=${py.reason} js=${res.reason}`);
      }
      if (!sameArray(res.failReasons, py.failReasons)) {
        failReasonsMismatches.push(`${vec.id}: py=${JSON.stringify(py.failReasons)} js=${JSON.stringify(res.failReasons)}`);
      }
      if (!sameAxes(res.axes, py.axes)) {
        axesMismatches.push(`${vec.id}: py=${JSON.stringify(py.axes)} js=${JSON.stringify(res.axes)}`);
      }

      const sDiff = Math.abs(Number(res.score) - Number(py.score));
      if (sDiff > maxDiffByField.score) {
        maxDiffByField.score = sDiff;
        worstCaseByField.score = vec.id;
      }
      if (res.accepted && py.accepted) {
        const bDiff = Math.abs(Number(res.bpm) - Number(py.bpm));
        if (bDiff > maxDiffByField.decision_bpm) {
          maxDiffByField.decision_bpm = bDiff;
          worstCaseByField.decision_bpm = vec.id;
        }
      }

      const pe = py.evidence;
      const je = res.evidence;
      if (Boolean(pe.d7_bg_present) !== Boolean(je.d7_bg_present)) {
        bgPresentMismatches++;
      }
      for (const k of SCALAR_FIELDS) {
        let diff = Math.abs(Number(je[k]) - Number(pe[k]));
        if (k === "d7_angle_deg") {
          if (diff > maxRawAngleDiff) maxRawAngleDiff = diff;
          diff = Math.min(diff, 180.0 - diff);
        }
        if (diff > maxDiffByField[k]) {
          maxDiffByField[k] = diff;
          worstCaseByField[k] = vec.id;
        }
      }
    } else if (vec.kind === "invalid_input") {
      const { rgb, bg, fsVal } = applyBadJs(vec.rgb, vec.bg_rgb, vec.fs, vec.inject_bad);
      let threw = false;
      try {
        runD8Guard(rgb, { fs: fsVal, bgRgb: bg });
      } catch (e) {
        threw = e instanceof RangeError;
      }
      if (threw !== Boolean(py.threw)) {
        throwMismatches.push(`${vec.id}: py=${py.threw} js=${threw}`);
      }
    } else if (vec.kind === "nan_evidence") {
      const ev = { ...extractD8Evidence(vec.rgb, { fs: vec.fs, bgRgb: vec.bg_rgb }) };
      ev[vec.poison_field] = vec.poison_value === "inf" ? Number.POSITIVE_INFINITY : Number.NaN;
      const dec = evaluateD8(ev);
      if (Boolean(dec.accepted) !== Boolean(py.accepted)) {
        decisionMismatches.push(`${vec.id}: py=${py.accepted} js=${dec.accepted}`);
      }
      if (dec.reason !== py.reason) {
        reasonMismatches.push(`${vec.id}: py=${py.reason} js=${dec.reason}`);
      }
      if (!sameArray(dec.failReasons, py.failReasons)) {
        failReasonsMismatches.push(`${vec.id}: py=${JSON.stringify(py.failReasons)} js=${JSON.stringify(dec.failReasons)}`);
      }
      if (!sameAxes(dec.axes, py.axes)) {
        axesMismatches.push(`${vec.id}: py=${JSON.stringify(py.axes)} js=${JSON.stringify(dec.axes)}`);
      }
    }
  }

  latenciesMs.sort((a, b) => a - b);
  const pct = (arr, p) => arr[Math.min(arr.length - 1, Math.floor(p * (arr.length - 1)))] || 0;
  const meanMs = latenciesMs.reduce((a, b) => a + b, 0) / Math.max(latenciesMs.length, 1);
  const nodeWallS = (performance.now() - tWall0) / 1000.0;
  const bundleBytes = fs.statSync(MODULE_PATH).size;
  const overallMaxDiff = Math.max(...Object.values(maxDiffByField));

  const timing = {
    n_timed: latenciesMs.length,
    mean_ms: meanMs,
    median_ms: pct(latenciesMs, 0.5),
    p95_ms: pct(latenciesMs, 0.95),
    p99_ms: pct(latenciesMs, 0.99),
    max_ms: latenciesMs[latenciesMs.length - 1] || 0,
    node_wall_s: nodeWallS,
  };

  const gates = {
    P1_decision_parity:
      counts.total >= 300 &&
      decisionMismatches.length === 0 &&
      reasonMismatches.length === 0 &&
      failReasonsMismatches.length === 0 &&
      axesMismatches.length === 0 &&
      throwMismatches.length === 0 &&
      bgPresentMismatches === 0,
    P2_numerical_parity: overallMaxDiff <= 1e-6,
    P3_speed_and_size: timing.median_ms < 2.0 && bundleBytes < 28672,
  };

  const summary = {
    counts,
    decision_mismatches: decisionMismatches.length,
    reason_mismatches: reasonMismatches.length,
    fail_reasons_mismatches: failReasonsMismatches.length,
    axes_mismatches: axesMismatches.length,
    throw_mismatches: throwMismatches.length,
    bg_present_mismatches: bgPresentMismatches,
    mismatch_samples: {
      decision: decisionMismatches.slice(0, 10),
      reason: reasonMismatches.slice(0, 10),
      failReasons: failReasonsMismatches.slice(0, 10),
      axes: axesMismatches.slice(0, 10),
      throw: throwMismatches.slice(0, 10),
    },
    overall_max_abs_diff: overallMaxDiff,
    max_raw_angle_diff: maxRawAngleDiff,
    max_diff_by_field: maxDiffByField,
    worst_case_by_field: worstCaseByField,
    bundle_bytes: bundleBytes,
    js_timing: timing,
    gates,
  };

  console.log(
    `D8 JS Parity: ${counts.total} vectors (${counts.valid} valid, ${counts.invalid_input} invalid, ${counts.nan_evidence} nan_evidence)`
  );
  console.log(
    `  P1 Decision/Reason/FailReasons/Axes/Throw mismatches: dec=${decisionMismatches.length} reason=${reasonMismatches.length} failReasons=${failReasonsMismatches.length} axes=${axesMismatches.length} throw=${throwMismatches.length} bgPresent=${bgPresentMismatches}`
  );
  console.log(
    `  P2 Max |JS - Py| across all 37 scalar fields + bpm + score: ${overallMaxDiff.toExponential(3)} (raw angle max: ${maxRawAngleDiff.toExponential(3)}, gate <= 1e-6)`
  );
  console.log(
    `  P3 JS latency: median=${timing.median_ms.toFixed(3)} ms, p95=${timing.p95_ms.toFixed(3)} ms, p99=${timing.p99_ms.toFixed(3)} ms, mean=${timing.mean_ms.toFixed(3)} ms (gate < 2.0 ms); bundle=${bundleBytes} B (< 28672 B); wall=${nodeWallS.toFixed(3)} s`
  );
  console.log(`  Gates: P1=${gates.P1_decision_parity} P2=${gates.P2_numerical_parity} P3=${gates.P3_speed_and_size}`);

  if (decisionMismatches.length || reasonMismatches.length || failReasonsMismatches.length || axesMismatches.length || throwMismatches.length) {
    console.error("Mismatch samples:", JSON.stringify(summary.mismatch_samples, null, 2));
  }

  if (summaryOut) {
    fs.writeFileSync(summaryOut, JSON.stringify(summary, null, 2) + "\n", "utf8");
  }

  if (!Object.values(gates).every(Boolean)) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
