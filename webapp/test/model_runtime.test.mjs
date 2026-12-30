import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { join, resolve } from "node:path";
import { tmpdir } from "node:os";
import {
  ModelRuntime,
  detectAwbStep,
  detectBuiltinAwbStep,
  extractV04Features,
  isAllowedModelUrl,
  parseWeightBundle,
  rankV04Float32,
  runConv1DFloat32,
  runLinearFloat32,
} from "../public/model_runtime.mjs";
import { dispatch } from "../lib/router.mjs";

function makeSyntheticRgb(bpm = 78, amp = 0.7, seed = 7) {
  let s = seed >>> 0;
  const rand = () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 2 ** 32 - 0.5;
  };
  const base = [
    [162, 124, 96],
    [158, 120, 93],
    [160, 122, 95],
  ];
  return Array.from({ length: 600 }, (_, i) => {
    const t = i / 30;
    const pulse = amp * Math.sin((2 * Math.PI * bpm * t) / 60);
    const drift = 0.35 * Math.sin(2 * Math.PI * 0.11 * t);
    return base.map(([r0, g0, b0]) => [
      r0 + 0.18 * pulse + drift + rand() * 0.35,
      g0 + 1.0 * pulse + drift + rand() * 0.35,
      b0 + 0.32 * pulse + drift + rand() * 0.35,
    ]);
  });
}

test("built-in POS/CHROM recovers BPM, reports SNR, and catches AWB steps", () => {
  const rt = new ModelRuntime();
  assert.equal(rt.activeName, "POS");
  const rgb = makeSyntheticRgb(84, 1.4);
  const ok = rt.estimate(rgb);
  assert.equal(ok.bpm, 84);
  assert.equal(ok.trace.length, 600);
  assert.ok(Number.isFinite(ok.snrDb) && ok.snrDb > 5);
  assert.equal(ok.reason, null);

  // Inject an abrupt AWB color-temperature step at sample 300
  const stepped = rgb.map((frame, i) =>
    i >= 300
      ? frame.map(([r, g, b]) => [r + 12, g, b - 8])
      : frame.map((c) => [...c]),
  );
  assert.equal(detectBuiltinAwbStep(stepped), true);
  assert.equal(detectAwbStep(stepped), true);
  const rejected = rt.estimate(stepped);
  assert.equal(rejected.bpm, null);
  assert.equal(rejected.reason, "awb_step");
});

test("strict fail-closed guards reject NaN/Inf inputs, corrupt weights, and SHA mismatches", async () => {
  const rt = new ModelRuntime();
  const rgb = makeSyntheticRgb(76, 1.2);
  rgb[120][1][1] = Number.NaN;
  const nanRes = rt.estimate(rgb);
  assert.equal(nanRes.bpm, null);
  assert.equal(nanRes.reason, "non_finite_input");

  rgb[120][1][1] = Number.POSITIVE_INFINITY;
  const infRes = rt.estimate(rgb);
  assert.equal(infRes.bpm, null);
  assert.equal(infRes.reason, "non_finite_input");

  // Reject NaN weight in JSON bundle
  await assert.rejects(
    parseWeightBundle({
      format: "mirrxor-browser-weights-v1",
      architecture: "v04_ranker",
      tensors: {
        ranker: { shape: [35], dtype: "float32", data: [NaN, ...Array(34).fill(0.1)] },
      },
    }),
    /Non-finite weight/,
  );

  // Reject non-float32 dtype
  await assert.rejects(
    parseWeightBundle({
      format: "mirrxor-browser-weights-v1",
      architecture: "v04_ranker",
      tensors: {
        ranker: { shape: [35], dtype: "float64", data: Array(35).fill(0.1) },
      },
    }),
    /float32/,
  );

  // Reject tampered weights.bin SHA-256
  const raw = new Float32Array(35).fill(0.1);
  const buf = raw.buffer.slice(0);
  await assert.rejects(
    parseWeightBundle(
      {
        format: "mirrxor-browser-weights-v1",
        architecture: "v04_ranker",
        weights_file: "weights.bin",
        weights_sha256: "0".repeat(64),
        tensors: {
          ranker: { shape: [35], dtype: "float32", byteOffset: 0, byteLength: 140 },
        },
      },
      buf,
    ),
    /SHA-256/,
  );

  // Reject overflowing weights -> non_finite_score fail-closed
  const huge = new Float32Array(35).fill(1e38);
  const features = extractV04Features(makeSyntheticRgb(76, 1.2));
  assert.equal(rankV04Float32(features.matrix, huge), null);
});

test("loads split binary (manifest.json + weights.bin) and single JSON temporal Conv1D bundles", async () => {
  // Single-channel Conv1D + LayerNorm + GELU + Linear + FreqHead that isolates the green pulse channel
  // Input channels: 9 = [r0,g0,b0, r1,g1,b1, r2,g2,b2]
  const convW = new Float32Array(2 * 9 * 3); // [out=2, in=9, k=3]
  // Output channel 0 averages green channels (1, 4, 7) across k=0,1,2
  for (const gc of [1, 4, 7]) {
    for (let k = 0; k < 3; k++) convW[0 * 27 + gc * 3 + k] = 1 / 9;
  }
  // Output channel 1 takes red-blue difference
  for (let k = 0; k < 3; k++) convW[1 * 27 + 0 * 3 + k] = 0.05;
  const convB = new Float32Array([0, 0]);
  const lnGamma = new Float32Array([1, 1]);
  const lnBeta = new Float32Array([0, 0]);
  const linW = new Float32Array([1, 0]); // [out=1, in=2]
  const linB = new Float32Array([0]);

  const concat = Buffer.concat([
    Buffer.from(convW.buffer),
    Buffer.from(convB.buffer),
    Buffer.from(lnGamma.buffer),
    Buffer.from(lnBeta.buffer),
    Buffer.from(linW.buffer),
    Buffer.from(linB.buffer),
  ]);
  const sha = createHash("sha256").update(concat).digest("hex");
  let off = 0;
  const sliceSpec = (arr, shape) => {
    const spec = {
      shape,
      dtype: "float32",
      byteOffset: off,
      byteLength: arr.byteLength,
    };
    off += arr.byteLength;
    return spec;
  };

  const manifest = {
    format: "mirrxor-browser-weights-v1",
    architecture: "temporal_conv1d",
    name: "BloodTorch Tiny",
    version: "test",
    weights_file: "weights.bin",
    weights_sha256: sha,
    layers: [
      {
        type: "conv1d",
        in_channels: 9,
        out_channels: 2,
        kernel_size: 3,
        padding: 1,
        weight: "conv.weight",
        bias: "conv.bias",
      },
      { type: "layernorm", weight: "ln.weight", bias: "ln.bias", eps: 1e-5 },
      { type: "tanh" },
      { type: "linear", in_features: 2, out_features: 1, weight: "head.weight", bias: "head.bias" },
      { type: "freq_head", mode: "waveform" },
    ],
    tensors: {
      "conv.weight": sliceSpec(convW, [2, 9, 3]),
      "conv.bias": sliceSpec(convB, [2]),
      "ln.weight": sliceSpec(lnGamma, [2]),
      "ln.bias": sliceSpec(lnBeta, [2]),
      "head.weight": sliceSpec(linW, [1, 2]),
      "head.bias": sliceSpec(linB, [1]),
    },
  };

  const rt = new ModelRuntime();
  const binArrayBuffer = concat.buffer.slice(concat.byteOffset, concat.byteOffset + concat.byteLength);
  const info = await rt.loadBundle(manifest, binArrayBuffer);
  assert.equal(info.name, "BloodTorch Tiny");
  assert.equal(info.architecture, "temporal_conv1d");
  assert.equal(info.totalParams, 63);

  const rgb = makeSyntheticRgb(92, 1.5);
  const out = rt.estimate(rgb);
  assert.equal(out.bpm, 92);
  assert.equal(out.model, "BloodTorch Tiny");
  assert.equal(out.trace.length, 600);
  assert.ok(out.snrDb > 5);

  // Reset restores built-in POS
  rt.resetToBuiltin();
  assert.equal(rt.activeName, "POS");
});

test("exact float32 numeric parity against Python macpulse v0.4 and tools/export_browser_weights.py", async (t) => {
  const repoRoot = resolve(import.meta.dirname, "../..");
  const venvPy = join(repoRoot, "../.venv/bin/python");
  const pythonBin = existsSync(venvPy) ? venvPy : "python3";
  // Verify numpy is available in chosen interpreter
  try {
    execFileSync(pythonBin, ["-c", "import numpy"], { stdio: "ignore" });
  } catch {
    t.skip("NumPy unavailable in Python environment");
    return;
  }

  const workDir = mkdtempSync(join(tmpdir(), "mx-parity-"));
  t.after(() => rmSync(workDir, { recursive: true, force: true }));

  const pyScript = `
import json, sys, pathlib
import numpy as np
sys.path.insert(0, ${JSON.stringify(repoRoot)})
from macpulse import features as signal
from tools.export_browser_weights import export_bundle

work = pathlib.Path(${JSON.stringify(workDir)})
rng = np.random.default_rng(2026)
t = np.arange(600, dtype=np.float64) / 30.0
pulse = 0.8 * np.sin(2 * np.pi * (82.0 / 60.0) * t)
# Independent per-ROI noise so common-mode correlation stays within [0.45, 0.90]
rgb = np.zeros((600, 3, 3), dtype=np.float64)
base = np.array([[162.0, 124.0, 96.0], [158.0, 120.0, 93.0], [160.0, 122.0, 95.0]])
drift = 0.25 * np.sin(2 * np.pi * 0.14 * t)
for r in range(3):
    local_noise = rng.normal(0, 0.35, 600)
    rgb[:, r, 0] = base[r, 0] + 0.12 * pulse + drift + local_noise + rng.normal(0, 0.08, 600)
    rgb[:, r, 1] = base[r, 1] + 1.00 * pulse + drift + local_noise + rng.normal(0, 0.08, 600)
    rgb[:, r, 2] = base[r, 2] + 0.30 * pulse + drift + local_noise + rng.normal(0, 0.08, 600)

weights = rng.normal(0.05, 0.03, size=(35,)).astype(np.float32)
weights[0] = 0.35
weights[4] = 0.45
weights[5] = 0.25

# Export via tools/export_browser_weights.py from .npz -> split bundle + single JSON
npz_path = work / "v04_synth.npz"
np.savez(npz_path, ranker=weights)
export_bundle(npz_path, work / "split", name="Pulse v0.4 Synth", version="0.4-synth")
export_bundle(npz_path, work / "single.json", name="Pulse v0.4 Synth", version="0.4-synth", single_json=True)

inputs = signal.transform(signal.features(rgb))
matrix_f32 = np.ascontiguousarray(inputs[0], dtype=np.float32)
tilt_f32 = np.ascontiguousarray(np.clip(signal.BPM / 90.0, 0.4, 1.5), dtype=np.float32)
scores = (matrix_f32 @ weights) * tilt_f32
values = signal.measurements(inputs, scores)
peak = float(scores.max())
margin = peak - float(scores[abs(signal.BPM - values[0]) > 10].max())
row = signal.decide((values, peak, margin), signal.GATES)

# Also compute Conv1D + Linear float32 reference
x_in = rng.normal(0, 1, size=(2, 12)).astype(np.float32)
w_conv = rng.normal(0, 0.4, size=(3, 2, 3)).astype(np.float32)
b_conv = rng.normal(0, 0.1, size=(3,)).astype(np.float32)
conv_out = np.zeros((3, 10), dtype=np.float32)
for oc in range(3):
    for ot in range(10):
        acc = b_conv[oc]
        for ic in range(2):
            for k in range(3):
                acc = np.float32(acc + np.float32(x_in[ic, ot + k] * w_conv[oc, ic, k]))
        conv_out[oc, ot] = acc

w_lin = rng.normal(0, 0.5, size=(4, 3)).astype(np.float32)
b_lin = rng.normal(0, 0.1, size=(4,)).astype(np.float32)
lin_in = conv_out[:, 0].copy()
lin_out = np.zeros((4,), dtype=np.float32)
for o in range(4):
    acc = b_lin[o]
    for i in range(3):
        acc = np.float32(acc + np.float32(lin_in[i] * w_lin[o, i]))
    lin_out[o] = acc

(work / "ref.json").write_text(json.dumps({
    "rgb": rgb.tolist(),
    "scores": scores.tolist(),
    "row": row,
    "conv": {"x": x_in.ravel().tolist(), "w": w_conv.ravel().tolist(), "b": b_conv.ravel().tolist(), "out": conv_out.ravel().tolist()},
    "lin": {"x": lin_in.tolist(), "w": w_lin.ravel().tolist(), "b": b_lin.ravel().tolist(), "out": lin_out.tolist()},
}))
`;
  execFileSync(pythonBin, ["-c", pyScript], { stdio: "pipe" });

  const ref = JSON.parse(readFileSync(join(workDir, "ref.json"), "utf8"));
  const splitManifest = JSON.parse(readFileSync(join(workDir, "split/manifest.json"), "utf8"));
  const splitBin = readFileSync(join(workDir, "split/weights.bin"));
  const singleManifest = JSON.parse(readFileSync(join(workDir, "single.json"), "utf8"));

  // Verify split binary bundle parity
  const rtSplit = new ModelRuntime();
  await rtSplit.loadBundle(
    splitManifest,
    splitBin.buffer.slice(splitBin.byteOffset, splitBin.byteOffset + splitBin.byteLength),
  );
  const outSplit = rtSplit.estimate(ref.rgb);

  // Verify single JSON bundle parity
  const rtSingle = new ModelRuntime();
  await rtSingle.loadBundle(singleManifest);
  const outSingle = rtSingle.estimate(ref.rgb);

  assert.equal(outSplit.bpm, ref.row.bpm);
  assert.equal(outSingle.bpm, ref.row.bpm);
  assert.equal(outSplit.quality, ref.row.quality);
  assert.deepEqual(outSplit.reason ? [outSplit.reason] : [], ref.row.reasons);
  const maxScoreDiff = Math.max(
    ...ref.scores.map((s, i) => Math.abs(s - outSplit.scores[i])),
  );
  assert.ok(maxScoreDiff < 1e-5, `v0.4 score max diff too large: ${maxScoreDiff}`);

  // Verify Conv1D & Linear float32 exact parity
  const convJs = runConv1DFloat32(
    Float32Array.from(ref.conv.x),
    2,
    12,
    3,
    3,
    Float32Array.from(ref.conv.w),
    Float32Array.from(ref.conv.b),
  );
  const maxConvDiff = Math.max(
    ...ref.conv.out.map((v, i) => Math.abs(v - convJs.data[i])),
  );
  assert.ok(maxConvDiff < 1e-6, `Conv1D max diff: ${maxConvDiff}`);

  const linJs = runLinearFloat32(
    Float32Array.from(ref.lin.x),
    3,
    4,
    Float32Array.from(ref.lin.w),
    Float32Array.from(ref.lin.b),
  );
  const maxLinDiff = Math.max(
    ...ref.lin.out.map((v, i) => Math.abs(v - linJs[i])),
  );
  assert.ok(maxLinDiff < 1e-6, `Linear max diff: ${maxLinDiff}`);
});

test("model URL allowlist and /api/model-config enforce strict self/HuggingFace policy", async () => {
  assert.equal(isAllowedModelUrl("/models/v04/manifest.json", "https://mirrxor.com"), true);
  assert.equal(
    isAllowedModelUrl(
      "https://huggingface.co/qxlsz/mirrxor-public/resolve/main/manifest.json",
      "https://mirrxor.com",
    ),
    true,
  );
  assert.equal(isAllowedModelUrl("/models/../secret.json", "https://mirrxor.com"), false);
  assert.equal(isAllowedModelUrl("https://evil.example/model.json", "https://mirrxor.com"), false);
  assert.equal(isAllowedModelUrl("http://huggingface.co/a/b.json", "https://mirrxor.com"), false);

  const callConfig = async (env = {}, method = "GET") => {
    let status, body;
    await dispatch(
      { url: "/api/model-config", method, headers: {} },
      {
        setHeader() {},
        writeHead(code) {
          status = code;
          return this;
        },
        end(s) {
          body = s && JSON.parse(s);
        },
      },
      { env },
    );
    return { status, body };
  };

  assert.deepEqual(await callConfig({}), { status: 200, body: { ok: true, publicModelUrl: null } });
  assert.deepEqual(
    await callConfig({ PUBLIC_MODEL_URL: "/models/v04/manifest.json" }),
    { status: 200, body: { ok: true, publicModelUrl: "/models/v04/manifest.json" } },
  );
  assert.deepEqual(
    await callConfig({ PUBLIC_MODEL_URL: "https://evil.example/manifest.json" }),
    { status: 200, body: { ok: true, publicModelUrl: null } },
  );
  assert.equal((await callConfig({}, "POST")).status, 405);
});

// Held-out synthetic physics (matching 25bc13c synth.py, fresh seeds >= 5000)
function makeHeldOutWindow(scenario, seed) {
  let a = seed >>> 0;
  const rng = () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const gauss = () =>
    Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(2 * Math.PI * rng());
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

  const n = 600;
  const BASE = [165, 122, 95];
  const OFFSET = [
    [3.5, 2, 1.5],
    [-1.5, -1, -0.5],
    [-2, -1, -1],
  ];
  const PULSE = [0.12 / 165, 0.55 / 122, 0.08 / 95];
  const breath = 0.2 + rng() * 0.13;
  let strength = 0.55 + rng() * 0.45;
  let sensor = 0.25 + rng() * 0.2;
  let shared = 0.001 + rng() * 0.001;
  let own = 0.0008 + rng() * 0.001;
  let memory = 0.3;
  let steady = 0.005;
  let unsteady = 0.0035;
  const hasPulse = ["still", "breathing", "restless"].includes(scenario);

  if (scenario === "n_noise") {
    sensor = 0.25 + rng() * 0.4;
    shared = own = steady = unsteady = 0;
  } else if (scenario === "n_photo") {
    const total = 0.001 + rng() * 0.0015;
    const part = 0.4 + rng() * 0.4;
    shared = total * Math.sqrt(part);
    own = total * Math.sqrt(1 - part);
    memory = 0.06 + rng() * 0.14;
    sensor = 0.1 + rng() * 0.1;
    steady = 0.004;
    unsteady = 0.001;
  } else if (scenario === "n_coloured") {
    const total = 0.003 + rng() * 0.005;
    const part = 0.4 + rng() * 0.4;
    shared = total * Math.sqrt(part);
    own = total * Math.sqrt(1 - part);
    memory = 0.15 + rng() * 0.35;
  } else if (scenario === "n_hunting") {
    unsteady = 0.01 + rng() * 0.01;
  }

  const light = [new Float64Array(n), new Float64Array(n), new Float64Array(n)];
  const warm = [new Float64Array(n), new Float64Array(n), new Float64Array(n)];
  const green = [new Float64Array(n), new Float64Array(n), new Float64Array(n)];
  const gain = [new Float64Array(n).fill(1), new Float64Array(n).fill(1), new Float64Array(n).fill(1)];
  const back = new Float64Array(n);
  const angle = rng() * Math.PI;

  if (steady) {
    const room = ar1(n, 4, steady);
    for (let r = 0; r < 3; r++) {
      const u = ar1(n, 3, unsteady);
      for (let i = 0; i < n; i++) light[r][i] += room[i] + u[i];
    }
    for (let i = 0; i < n; i++) back[i] = 0.5 * room[i];
  }
  if (shared || own) {
    const com = ar1(n, memory, shared);
    for (let r = 0; r < 3; r++) {
      const ow = ar1(n, memory, own);
      const a2 = angle + (rng() * 1.2 - 0.6);
      for (let i = 0; i < n; i++) {
        warm[r][i] += com[i] * Math.cos(angle) + ow[i] * Math.cos(a2);
        green[r][i] += com[i] * Math.sin(angle) + ow[i] * Math.sin(a2);
      }
    }
  }
  if (scenario === "breathing") {
    const size = 0.01 + rng() * 0.015;
    const sec = 0.35 + rng() * 0.25;
    const pA = rng() * 2 * Math.PI;
    const pB = rng() * 2 * Math.PI;
    const ang = rng() * 2 * Math.PI;
    for (let r = 0; r < 3; r++) {
      const k = size * (0.4 + rng() * 0.6);
      for (let i = 0; i < n; i++) {
        const ch =
          Math.sin(2 * Math.PI * breath * (i / 30) + pA) +
          sec * Math.sin(4 * Math.PI * breath * (i / 30) + pB);
        light[r][i] += k * ch;
        warm[r][i] += 0.12 * k * ch * Math.cos(ang);
        green[r][i] += 0.12 * k * ch * Math.sin(ang);
      }
    }
  }
  if (scenario === "n_flicker") {
    const hz = 0.8 + rng() * 1.7;
    const amp = 0.015 + rng() * 0.04;
    const pA = rng() * 2 * Math.PI;
    const colA = rng() * 2 * Math.PI;
    for (let i = 0; i < n; i++) {
      const w = Math.sin(2 * Math.PI * hz * (i / 30) + pA);
      back[i] += amp * w;
      for (let r = 0; r < 3; r++) {
        const k = 0.7 + 0.3 * (r / 2);
        light[r][i] += amp * k * w;
        warm[r][i] += 0.25 * amp * k * w * Math.cos(colA);
        green[r][i] += 0.25 * amp * k * w * Math.sin(colA);
      }
    }
  }
  if (scenario === "n_hunting") {
    const hz = 0.75 + rng() * 1.0;
    const size = 0.025 + rng() * 0.03;
    const pA = rng();
    const ramp = 0.01 + rng() * 0.09;
    const edge = 2 * ramp * hz;
    for (let i = 0; i < n; i++) {
      const u = 2 * ((hz * (i / 30) + pA) % 1);
      const v = u < 1 ? -1 + 2 * Math.min(1, u / edge) : 1 - 2 * Math.min(1, (u - 1) / edge);
      gain[0][i] *= 1 + size * v;
      gain[2][i] *= 1 - size * v;
    }
  }
  if (scenario === "heavy_motion") {
    const hz1 = 0.7 + rng() * 1.3;
    const hz2 = 0.2 + rng() * 0.5;
    for (let r = 0; r < 3; r++) {
      const sign = r === 1 ? -1 : 1;
      const m = ar1(n, 0.25, 0.025);
      for (let i = 0; i < n; i++) {
        const t = i / 30;
        light[r][i] += 0.06 * sign * Math.sin(2 * Math.PI * hz1 * t) + m[i];
        warm[r][i] += 0.02 * sign * Math.sin(2 * Math.PI * hz2 * t) + 0.5 * m[i];
        green[r][i] += 0.015 * Math.cos(2 * Math.PI * (hz1 + 0.3) * t) - 0.4 * m[i];
      }
    }
  }
  if (scenario === "n_bandpass_noise") {
    const sharedBand = new Float64Array(n);
    for (let k = 0; k < 25; k++) {
      const f = 0.7 + rng() * 2.3;
      const ph = rng() * 2 * Math.PI;
      const amp = 0.002 / Math.sqrt(25);
      for (let i = 0; i < n; i++) sharedBand[i] += amp * Math.sin(2 * Math.PI * f * (i / 30) + ph);
    }
    for (let r = 0; r < 3; r++) {
      for (let i = 0; i < n; i++) green[r][i] += sharedBand[i];
    }
  }

  let trueBpm = null;
  const wave = new Float64Array(n);
  if (hasPulse) {
    const rates = [58, 66, 74, 82, 92, 104];
    const bpm0 = rates[seed % rates.length] + (rng() * 4 - 2);
    const wander = scenario === "restless" ? 2 : 1;
    const fast = wander * (1 + rng() * 3);
    const slow = wander * (1 + rng() * 2);
    const pA = rng() * 2 * Math.PI;
    const pB = rng() * 2 * Math.PI;
    const second = 0.15 + rng() * 0.2;
    const third = 0.03 + rng() * 0.07;
    const hA = rng() * 2 * Math.PI;
    const hB = rng() * 2 * Math.PI;
    let ph = rng() * 2 * Math.PI;
    let sumBpm = 0;
    for (let i = 0; i < n; i++) {
      const t = i / 30;
      const rate =
        bpm0 +
        fast * Math.sin(2 * Math.PI * breath * t + pA) +
        slow * Math.sin(2 * Math.PI * 0.095 * t + pB);
      sumBpm += rate;
      ph += (2 * Math.PI * rate) / (60 * 30);
      wave[i] = Math.sin(ph) + second * Math.sin(2 * ph + hA) + third * Math.sin(3 * ph + hB);
    }
    trueBpm = sumBpm / n;
  }

  const beatScale = [0, 1, 2].map(() => strength * (0.9 + rng() * 0.25));
  const rgb = Array.from({ length: n }, (_, i) =>
    [0, 1, 2].map((r) =>
      [0, 1, 2].map((c) => {
        const base = BASE[c] + OFFSET[r][c];
        const [kw, kg] = [
          [1, -0.5],
          [0, 1],
          [-1, -0.5],
        ][c];
        let v = 1 + light[r][i] + kw * warm[r][i] + kg * green[r][i];
        if (hasPulse) v += beatScale[r] * PULSE[c] * wave[i];
        return base * v * gain[c][i] + gauss() * sensor;
      }),
    ),
  );
  const bg = Float64Array.from(
    { length: n },
    (_, i) => 120 * (1 + back[i]) * gain[1][i] + gauss() * 0.05,
  );
  return { rgb, bg, trueBpm };
}

test("Hann-scaled 20s POS gate achieves >=80% yield on held-out realistic clean webcam faces", () => {
  const rt = new ModelRuntime();
  const N = 60;
  let accepted = 0;
  let absErrSum = 0;
  let over5 = 0;
  for (let s = 0; s < N; s++) {
    const { rgb, bg, trueBpm } = makeHeldOutWindow("still", 5000 + s);
    const out = rt.estimate(rgb, bg);
    if (out.bpm != null) {
      accepted++;
      const err = Math.abs(out.bpm - trueBpm);
      absErrSum += err;
      if (err > 5) over5++;
    }
  }
  const yieldRate = accepted / N;
  const mae = absErrSum / Math.max(1, accepted);
  assert.ok(yieldRate >= 0.8, `still clean-face yield ${(yieldRate * 100).toFixed(1)}% < 80%`);
  assert.ok(mae <= 2.0, `still clean-face MAE ${mae.toFixed(2)} BPM > 2.0 BPM`);
  assert.equal(over5, 0, `expected 0 errors > 5 BPM, got ${over5}`);

  // Also verify breathing and restless HRV clean faces produce accurate readings without flips
  for (const [sc, baseSeed, minYield] of [
    ["breathing", 5100, 0.7],
    ["restless", 5200, 0.7],
  ]) {
    let ok = 0;
    let flips = 0;
    for (let s = 0; s < 30; s++) {
      const { rgb, bg, trueBpm } = makeHeldOutWindow(sc, baseSeed + s);
      const out = rt.estimate(rgb, bg);
      if (out.bpm != null) {
        ok++;
        if (Math.abs(out.bpm - trueBpm) > 5) flips++;
      }
    }
    assert.ok(ok / 30 >= minYield, `${sc} yield ${ok}/30 < ${minYield * 100}%`);
    assert.equal(flips, 0, `${sc} had ${flips} readings > 5 BPM off`);
  }
});

test("Hann-scaled 20s POS gate keeps 0% false accepts across held-out noise, photo, flicker, AWB hunting, and motion decoys", () => {
  const rt = new ModelRuntime();
  const decoys = [
    ["n_noise", 5300],
    ["n_photo", 5400],
    ["n_coloured", 5500],
    ["n_bandpass_noise", 5600],
    ["n_flicker", 5700],
    ["n_hunting", 5800],
    ["heavy_motion", 5900],
  ];
  for (const [scenario, baseSeed] of decoys) {
    let falseAccepts = 0;
    for (let s = 0; s < 40; s++) {
      const { rgb, bg } = makeHeldOutWindow(scenario, baseSeed + s);
      const out = rt.estimate(rgb, bg);
      if (out.bpm != null) falseAccepts++;
    }
    assert.equal(falseAccepts, 0, `${scenario} had ${falseAccepts}/40 false accepts`);
  }
});
