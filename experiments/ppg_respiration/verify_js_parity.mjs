/**
 * File-based cross-language parity & performance verifier (Node vs Python).
 * Streams $TMPDIR/parity_cases.jsonl line-by-line (zero stdio pipes, low RSS),
 * checks P1 (100% decision & reason parity), P2 (<= 1e-6 numerical parity),
 * and P3 (< 20 KB pure browser ESM, < 2.0 ms median window latency).
 */

import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";

import {
  combineRppgConsensus,
  estimateRppgRiav,
  estimateRppgRiiv,
  estimateRppgRsa,
  evaluateBackgroundReferenceVeto,
  evaluateMultiRoiCoherence,
  extractPosCardiac,
  fuseWithBgMultiRoiStrictVeto,
  fuseWithBgRefVeto,
  fuseWithDisagreementVeto,
  fuseWithMultiRoiVeto,
} from "./breath_veto.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_TMPDIR = "/Volumes/bujji1/delete_me_qxlsz/mirrxor/tmp/breath-bg-veto-js";
const TOL = 1e-6;

function decodeNonfinite(obj) {
  if (obj === "__NaN__") return Number.NaN;
  if (obj === "__Inf__") return Number.POSITIVE_INFINITY;
  if (obj === "__-Inf__") return Number.NEGATIVE_INFINITY;
  if (Array.isArray(obj)) {
    for (let i = 0; i < obj.length; i++) obj[i] = decodeNonfinite(obj[i]);
    return obj;
  }
  if (obj && typeof obj === "object") {
    for (const k of Object.keys(obj)) obj[k] = decodeNonfinite(obj[k]);
    return obj;
  }
  return obj;
}

function percentile(sorted, p) {
  if (!sorted.length) return 0;
  const idx = Math.min(sorted.length - 1, Math.max(0, Math.round((p / 100) * (sorted.length - 1))));
  return sorted[idx];
}

function summarizeLatencies(arr) {
  const s = Array.from(arr).sort((a, b) => a - b);
  const sum = s.reduce((a, b) => a + b, 0);
  return {
    count: s.length,
    mean_ms: Number((sum / Math.max(1, s.length)).toFixed(4)),
    median_ms: Number(percentile(s, 50).toFixed(4)),
    p95_ms: Number(percentile(s, 95).toFixed(4)),
    max_ms: Number((s[s.length - 1] || 0).toFixed(4)),
  };
}

function compareDeep(pyVal, jsVal, pathStr, state) {
  if (pyVal === null || pyVal === undefined) {
    if (jsVal !== null && jsVal !== undefined) {
      state.mismatches.push(`${pathStr}: py=${pyVal} vs js=${jsVal}`);
    }
    return;
  }
  if (typeof pyVal === "number") {
    if (typeof jsVal !== "number") {
      state.mismatches.push(`${pathStr}: type py=number(${pyVal}) vs js=${typeof jsVal}(${jsVal})`);
      return;
    }
    if (Number.isNaN(pyVal) && Number.isNaN(jsVal)) return;
    if (!Number.isFinite(pyVal) || !Number.isFinite(jsVal)) {
      if (pyVal !== jsVal) state.mismatches.push(`${pathStr}: nonfinite py=${pyVal} vs js=${jsVal}`);
      return;
    }
    const diff = Math.abs(pyVal - jsVal);
    state.numChecks++;
    if (diff > state.maxAbsDiff) {
      state.maxAbsDiff = diff;
      state.maxAbsDiffAt = `${pathStr} (py=${pyVal}, js=${jsVal})`;
    }
    if (pathStr.endsWith(".bpm")) {
      if (diff > state.maxBpmDiff) state.maxBpmDiff = diff;
    } else if (
      pathStr.includes("bg_veto") ||
      pathStr.includes("multi_roi") ||
      pathStr.includes("direct_bg_veto") ||
      pathStr.includes("direct_multi_roi")
    ) {
      if (diff > state.maxVetoScoreDiff) state.maxVetoScoreDiff = diff;
    }
    if (diff > TOL) {
      state.mismatches.push(`${pathStr}: diff=${diff.toExponential(3)} (py=${pyVal}, js=${jsVal})`);
    }
    return;
  }
  if (typeof pyVal === "boolean" || typeof pyVal === "string") {
    if (pyVal !== jsVal) {
      state.mismatches.push(`${pathStr}: py=${JSON.stringify(pyVal)} vs js=${JSON.stringify(jsVal)}`);
    }
    return;
  }
  if (Array.isArray(pyVal)) {
    if (!Array.isArray(jsVal) || pyVal.length !== jsVal.length) {
      state.mismatches.push(`${pathStr}: array py=${JSON.stringify(pyVal)} vs js=${JSON.stringify(jsVal)}`);
      return;
    }
    for (let i = 0; i < pyVal.length; i++) {
      compareDeep(pyVal[i], jsVal[i], `${pathStr}[${i}]`, state);
    }
    return;
  }
  if (typeof pyVal === "object") {
    if (!jsVal || typeof jsVal !== "object" || Array.isArray(jsVal)) {
      state.mismatches.push(`${pathStr}: object mismatch`);
      return;
    }
    const pyKeys = Object.keys(pyVal).sort();
    const jsKeys = Object.keys(jsVal).sort();
    if (JSON.stringify(pyKeys) !== JSON.stringify(jsKeys)) {
      state.mismatches.push(`${pathStr}: keys py=${JSON.stringify(pyKeys)} vs js=${JSON.stringify(jsKeys)}`);
      return;
    }
    for (const k of pyKeys) {
      compareDeep(pyVal[k], jsVal[k], `${pathStr}.${k}`, state);
    }
  }
}

function checkDecisionEquality(pyObj, jsObj, label, state) {
  state.decisionChecks++;
  const pyReasons = JSON.stringify(pyObj.reasons || []);
  const jsReasons = JSON.stringify(jsObj.reasons || []);
  let ok = pyReasons === jsReasons;
  if ("bpm" in pyObj) {
    const pyAcc = pyObj.bpm !== null;
    const jsAcc = jsObj.bpm !== null;
    ok = ok && pyAcc === jsAcc;
  }
  if ("usable" in pyObj) {
    ok = ok && pyObj.usable === jsObj.usable && pyObj.veto === jsObj.veto;
  }
  if ("valid" in pyObj) {
    ok = ok && pyObj.valid === jsObj.valid;
  }
  if (ok) {
    state.decisionMatches++;
  } else {
    state.decisionFailures.push(
      `${label}: py={bpm:${pyObj.bpm},usable:${pyObj.usable},veto:${pyObj.veto},valid:${pyObj.valid},reasons:${pyReasons}} ` +
        `js={bpm:${jsObj.bpm},usable:${jsObj.usable},veto:${jsObj.veto},valid:${jsObj.valid},reasons:${jsReasons}}`
    );
  }
}

async function main() {
  const tmpdir = process.env.TMPDIR || DEFAULT_TMPDIR;
  const inPath = path.join(tmpdir, "parity_cases.jsonl");
  const outPath = path.join(tmpdir, "parity_summary.json");

  const modulePath = path.join(__dirname, "breath_veto.mjs");
  const moduleSrc = fs.readFileSync(modulePath, "utf8");
  const moduleBytes = Buffer.byteLength(moduleSrc, "utf8");
  const hasNodeImport = /from\s+["']node:|require\s*\(|process\.|Buffer\b/.test(moduleSrc);

  const state = {
    totalCases: 0,
    suiteCounts: {},
    decisionChecks: 0,
    decisionMatches: 0,
    decisionFailures: [],
    numChecks: 0,
    maxAbsDiff: 0,
    maxAbsDiffAt: "",
    maxBpmDiff: 0,
    maxVetoScoreDiff: 0,
    mismatches: [],
  };

  const latRppgCons = [];
  const latVetoActive = [];
  const latVetoOverall = [];
  const latEndToEndBg = [];

  const rl = readline.createInterface({
    input: fs.createReadStream(inPath, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });

  for await (const line of rl) {
    if (!line.trim()) continue;
    const rec = decodeNonfinite(JSON.parse(line));
    state.totalCases++;
    state.suiteCounts[rec.suite] = (state.suiteCounts[rec.suite] || 0) + 1;

    const ts = rec.timestamps_s;
    const face = rec.face_rgb;
    const bg = rec.bg_rgb;
    const rois = rec.roi_rgb_map;
    const motion = rec.motion_res;

    const t0 = performance.now();
    const riiv = estimateRppgRiiv(ts, face);
    const cardiac = extractPosCardiac(ts, face);
    const riav = estimateRppgRiav(ts, face, undefined, cardiac);
    const rsa = estimateRppgRsa(ts, face, undefined, cardiac);
    const consensus = combineRppgConsensus(riiv, riav, rsa, undefined, cardiac.hr_bpm);
    const tConsMs = performance.now() - t0;

    const jsRes = {
      rppg_riiv: riiv,
      pos_cardiac: {
        valid: cardiac.valid,
        reasons: cardiac.reasons,
        fps: cardiac.fps,
        hr_bpm: cardiac.hr_bpm,
        pulse_snr_db: cardiac.pulse_snr_db,
        cardiac_concentration: cardiac.cardiac_concentration,
        valid_beats: cardiac.valid_ibis_s.length,
        ibi_outlier_frac: cardiac.ibi_outlier_frac,
      },
      rppg_riav: riav,
      rppg_rsa: rsa,
      rppg_consensus: consensus,
    };

    if (motion !== null) {
      const fStrict = fuseWithDisagreementVeto(motion, consensus, undefined, false);
      const fFallback = fuseWithDisagreementVeto(motion, consensus, undefined, true);
      jsRes.fusion_strict_veto = fStrict;
      jsRes.fusion_fallback_veto = fFallback;

      if (bg !== null) {
        jsRes.fusion_bg_ref_veto = fuseWithBgRefVeto(fStrict, ts, bg, face);
      }
      if (rois !== null) {
        jsRes.fusion_multi_roi_veto = fuseWithMultiRoiVeto(fStrict, ts, rois);
      }
      if (bg !== null && rois !== null) {
        const tv0 = performance.now();
        jsRes.fusion_bg_multi_roi_strict_veto = fuseWithBgMultiRoiStrictVeto(
          fStrict,
          ts,
          bg,
          face,
          rois
        );
        const tvMs = performance.now() - tv0;
        if (rec.suite === "bg_veto_132") {
          latRppgCons.push(tConsMs);
          latVetoOverall.push(tvMs);
          if (fStrict.bpm !== null) latVetoActive.push(tvMs);
          latEndToEndBg.push(tConsMs + tvMs);
        }
      }
    }

    if (rec.direct_candidate_bpm !== null && rec.direct_candidate_bpm !== undefined) {
      if (bg !== null) {
        jsRes.direct_bg_veto = evaluateBackgroundReferenceVeto(ts, bg, face, rec.direct_candidate_bpm);
      }
      if (rois !== null) {
        jsRes.direct_multi_roi = evaluateMultiRoiCoherence(ts, rois, rec.direct_candidate_bpm);
      }
    }

    const pyRef = rec.python_ref;
    for (const k of Object.keys(pyRef)) {
      checkDecisionEquality(pyRef[k], jsRes[k], `${rec.id}.${k}`, state);
      compareDeep(pyRef[k], jsRes[k], `${rec.id}.${k}`, state);
    }
  }

  const latSummary = {
    rppg_consensus_ms: summarizeLatencies(latRppgCons),
    bg_multi_roi_veto_overall_ms: summarizeLatencies(latVetoOverall),
    bg_multi_roi_veto_active_ms: summarizeLatencies(latVetoActive),
    full_window_rppg_plus_bg_multi_roi_ms: summarizeLatencies(latEndToEndBg),
  };

  const gates = {
    P1_decision_parity_100pct:
      state.decisionChecks > 0 &&
      state.decisionMatches === state.decisionChecks &&
      state.decisionFailures.length === 0,
    P2_numerical_parity_le_1e6: state.maxAbsDiff <= TOL && state.mismatches.length === 0,
    P3_bundle_lt_20kb: moduleBytes < 20480,
    P3_zero_node_imports: !hasNodeImport,
    P3_veto_median_lt_2ms: latSummary.bg_multi_roi_veto_active_ms.median_ms < 2.0,
    P3_full_window_median_lt_2ms: latSummary.full_window_rppg_plus_bg_multi_roi_ms.median_ms < 2.0,
  };

  const summary = {
    total_cases: state.totalCases,
    suite_counts: state.suiteCounts,
    module_bytes: moduleBytes,
    has_node_import: hasNodeImport,
    decision_checks: state.decisionChecks,
    decision_matches: state.decisionMatches,
    decision_agreement_pct: Number(((100 * state.decisionMatches) / Math.max(1, state.decisionChecks)).toFixed(4)),
    numeric_checks: state.numChecks,
    max_abs_diff: state.maxAbsDiff,
    max_abs_diff_at: state.maxAbsDiffAt,
    max_bpm_diff: state.maxBpmDiff,
    max_veto_score_diff: state.maxVetoScoreDiff,
    mismatch_count: state.mismatches.length,
    sample_mismatches: state.mismatches.slice(0, 15),
    sample_decision_failures: state.decisionFailures.slice(0, 15),
    latencies: latSummary,
    gates,
    all_gates_passed: Object.values(gates).every(Boolean),
  };

  fs.writeFileSync(outPath, JSON.stringify(summary, null, 2));
  console.log(JSON.stringify(summary, null, 2));
  if (!summary.all_gates_passed) {
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
