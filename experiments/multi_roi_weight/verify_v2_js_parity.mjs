#!/usr/bin/env node
/**
 * File-based cross-language parity & latency verifier for experiments/multi_roi_weight/multi_roi_v2.mjs.
 * Reads strict JSONL exported by export_v2_parity_batch.py from $TMPDIR (zero stdio pipes),
 * checks P1 (100% decision/bucket/reason parity), P2 (<= 1e-6 numerical parity), and
 * P3 (source size < 26 KB, zero node:* imports, < 4.0 ms median latency on 20 s 7-tile windows).
 */
import fs from "node:fs";
import path from "node:path";
import readline from "node:readline";
import { performance } from "node:perf_hooks";
import { fileURLToPath } from "node:url";

import { bpmBucket, estimateSoftQuality7TileV2 } from "./multi_roi_v2.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CORE_PATH = path.join(HERE, "multi_roi_v2.mjs");
const TOL = 1e-6;

function decodeObj(v) {
  if (v === "__NaN__") return Number.NaN;
  if (v === "__Inf__") return Number.POSITIVE_INFINITY;
  if (v === "__-Inf__") return Number.NEGATIVE_INFINITY;
  if (Array.isArray(v)) {
    const out = new Array(v.length);
    for (let i = 0; i < v.length; i++) out[i] = decodeObj(v[i]);
    return out;
  }
  if (v && typeof v === "object") {
    const out = {};
    for (const [k, val] of Object.entries(v)) out[k] = decodeObj(val);
    return out;
  }
  return v;
}

function pct(sorted, q) {
  if (sorted.length === 0) return 0;
  const pos = q * (sorted.length - 1);
  const lo = Math.floor(pos);
  const hi = Math.min(sorted.length - 1, lo + 1);
  const frac = pos - lo;
  return sorted[lo] * (1 - frac) + sorted[hi] * frac;
}

function parseArgs(argv) {
  const args = { batch: null, summaryOut: null, benchWarmup: 5 };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === "--batch" && i + 1 < argv.length) args.batch = argv[++i];
    else if (argv[i] === "--summary-out" && i + 1 < argv.length) args.summaryOut = argv[++i];
  }
  if (!args.batch) {
    console.error("Usage: node verify_v2_js_parity.mjs --batch <$TMPDIR/file.jsonl> [--summary-out <json>]");
    process.exit(2);
  }
  return args;
}

async function main() {
  const args = parseArgs(process.argv);
  const tStart = performance.now();

  // P3 static purity & bundle-size audit on multi_roi_v2.mjs.
  const coreSrc = fs.readFileSync(CORE_PATH, "utf8");
  const coreBytes = Buffer.byteLength(coreSrc, "utf8");
  const importMatches = coreSrc.match(/^\s*import\s+/gm) || [];
  const nodeImportMatches = coreSrc.match(/["']node:[^"']+["']/g) || [];
  const requireMatches = coreSrc.match(/\brequire\s*\(/g) || [];

  const scalarFields = [
    "bpm",
    "candidateBpm",
    "snrDb",
    "halfAgree",
    "looSnrDb",
    "peakRivalRatio",
    "localAnnulusRatio",
    "autocorrLong",
    "bvpChrPurity",
    "bvpLumPolarity",
    "halfAmpRatio",
  ];
  const exactFields = [
    "reason",
    "supportTiles",
    "votesFor",
    "votesAgainst",
    "votesAbstain",
    "bgVetoTriggered",
    "jawVetoTriggered",
  ];

  const maxDiffs = { weights: 0 };
  for (const f of scalarFields) maxDiffs[f] = 0;

  let total = 0;
  let scenarioCount = 0;
  let adversarialCount = 0;
  let decisionMismatches = 0;
  let bucketMismatches = 0;
  let exactMismatches = 0;
  let numericMismatches = 0;
  const failures = [];
  const latencies20sMs = [];
  let warmedUp = false;

  const rl = readline.createInterface({
    input: fs.createReadStream(args.batch, { encoding: "utf8" }),
    crlfDelay: Infinity,
  });

  for await (const line of rl) {
    if (!line) continue;
    const rec = JSON.parse(line);
    const tilesRgb = decodeObj(rec.tilesRgb);
    const options = decodeObj(rec.options || {});
    const exp = decodeObj(rec.expected);

    // Warm up V8 JIT once on the first valid 20 s window before collecting latency stats.
    const isStandard20s =
      rec.category !== "adversarial" &&
      Array.isArray(tilesRgb) &&
      tilesRgb.length === 7 &&
      Array.isArray(tilesRgb[0]) &&
      tilesRgb[0][0].length === 600 &&
      options.fs === undefined;

    if (isStandard20s && !warmedUp) {
      for (let w = 0; w < args.benchWarmup; w++) estimateSoftQuality7TileV2(tilesRgb, options);
      warmedUp = true;
    }

    const t0 = performance.now();
    const got = estimateSoftQuality7TileV2(tilesRgb, options);
    const dtMs = performance.now() - t0;
    if (isStandard20s) latencies20sMs.push(dtMs);

    total++;
    if (rec.category === "adversarial") adversarialCount++;
    else scenarioCount++;

    const caseErrs = [];

    const gotAcc = got.bpm !== null;
    const expAcc = exp.bpm !== null;
    if (gotAcc !== expAcc) {
      decisionMismatches++;
      caseErrs.push(`accept mismatch got=${gotAcc} exp=${expAcc} (gotReason=${got.reason} expReason=${exp.reason})`);
    }
    const gotBucket = bpmBucket(got.bpm);
    const expBucket = bpmBucket(exp.bpm);
    if (gotBucket !== expBucket) {
      bucketMismatches++;
      caseErrs.push(`bucket mismatch got=${gotBucket} exp=${expBucket}`);
    }

    for (const f of exactFields) {
      if (got[f] !== exp[f]) {
        exactMismatches++;
        caseErrs.push(`${f} mismatch got=${JSON.stringify(got[f])} exp=${JSON.stringify(exp[f])}`);
      }
    }

    for (const f of scalarFields) {
      const gv = got[f];
      const ev = exp[f];
      if (gv === null && ev === null) continue;
      if (gv === null || ev === null || !Number.isFinite(gv) || !Number.isFinite(ev)) {
        numericMismatches++;
        caseErrs.push(`${f} null/non-finite mismatch got=${gv} exp=${ev}`);
        continue;
      }
      const d = Math.abs(gv - ev);
      if (d > maxDiffs[f]) maxDiffs[f] = d;
      if (d > TOL) {
        numericMismatches++;
        caseErrs.push(`${f} diff=${d.toExponential(3)} (got=${gv}, exp=${ev})`);
      }
    }

    if (got.weights.length !== exp.weights.length) {
      numericMismatches++;
      caseErrs.push(`weights length mismatch got=${got.weights.length} exp=${exp.weights.length}`);
    } else {
      for (let k = 0; k < got.weights.length; k++) {
        const d = Math.abs(got.weights[k] - exp.weights[k]);
        if (d > maxDiffs.weights) maxDiffs.weights = d;
        if (d > TOL) {
          numericMismatches++;
          caseErrs.push(`weights[${k}] diff=${d.toExponential(3)} (got=${got.weights[k]}, exp=${exp.weights[k]})`);
        }
      }
    }

    if (caseErrs.length > 0 && failures.length < 25) {
      failures.push({ id: rec.id, category: rec.category, errors: caseErrs });
    }
  }

  latencies20sMs.sort((a, b) => a - b);
  const medianMs = pct(latencies20sMs, 0.50);
  const p95Ms = pct(latencies20sMs, 0.95);
  const p99Ms = pct(latencies20sMs, 0.99);
  const maxMs = latencies20sMs.length ? latencies20sMs[latencies20sMs.length - 1] : 0;
  const meanMs = latencies20sMs.length
    ? latencies20sMs.reduce((s, v) => s + v, 0) / latencies20sMs.length
    : 0;

  const overallMaxDiff = Math.max(...Object.values(maxDiffs));
  const p1Pass =
    scenarioCount >= 250 &&
    adversarialCount >= 25 &&
    decisionMismatches === 0 &&
    bucketMismatches === 0 &&
    exactMismatches === 0;
  const p2Pass = numericMismatches === 0 && overallMaxDiff <= TOL;
  const p3Pass =
    coreBytes < 26000 &&
    importMatches.length === 0 &&
    nodeImportMatches.length === 0 &&
    requireMatches.length === 0 &&
    medianMs < 4.0;

  const summary = {
    totalVectors: total,
    scenarioVectors: scenarioCount,
    adversarialVectors: adversarialCount,
    p1DecisionParity: {
      pass: p1Pass,
      decisionMismatches,
      bucketMismatches,
      exactFieldMismatches: exactMismatches,
    },
    p2NumericalParity: {
      pass: p2Pass,
      tolerance: TOL,
      numericMismatches,
      overallMaxAbsDiff: overallMaxDiff,
      maxAbsDiffByField: maxDiffs,
    },
    p3SpeedAndPurity: {
      pass: p3Pass,
      coreBytes,
      coreKiB: Number((coreBytes / 1024).toFixed(2)),
      importCount: importMatches.length,
      nodeImportCount: nodeImportMatches.length,
      requireCount: requireMatches.length,
      benchWindows20s: latencies20sMs.length,
      latencyMs: {
        median: Number(medianMs.toFixed(3)),
        mean: Number(meanMs.toFixed(3)),
        p95: Number(p95Ms.toFixed(3)),
        p99: Number(p99Ms.toFixed(3)),
        max: Number(maxMs.toFixed(3)),
      },
    },
    wallMs: Number((performance.now() - tStart).toFixed(1)),
    failures,
  };

  if (args.summaryOut) {
    fs.writeFileSync(args.summaryOut, JSON.stringify(summary, null, 2) + "\n", "utf8");
  }
  console.log(JSON.stringify(summary, null, 2));

  if (!p1Pass || !p2Pass || !p3Pass) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
