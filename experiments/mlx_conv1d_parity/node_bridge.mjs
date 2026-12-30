#!/usr/bin/env node
// Thin Node ESM parity bridge calling production webapp/public/model_runtime.mjs directly.
// Evaluates both ModelRuntime.estimate(rgb) (end-to-end decision + AWB + freq_head)
// and raw float32 waveform output via model_runtime.mjs::runConv1DFloat32.

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..", "..");
const runtimePath = path.join(repoRoot, "webapp", "public", "model_runtime.mjs");

const mod = await import(`file://${runtimePath}`);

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

function forwardRawWaveformViaRuntime(rgb, parsedBundle) {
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
    } else if (layer.type === "gelu" || layer.type === "relu" || layer.type === "tanh" || layer.type === "silu") {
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

async function main() {
  const args = process.argv.slice(2);
  const manifestPath = args[0];
  const casesPath = args[1];
  const outPath = args[2];
  if (!manifestPath || !casesPath || !outPath) {
    console.error("Usage: node node_bridge.mjs <manifest.json> <cases.json> <out.json>");
    process.exit(2);
  }

  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  let ab = null;
  if (manifest.weights_file) {
    const binPath = path.join(path.dirname(manifestPath), manifest.weights_file);
    const buf = fs.readFileSync(binPath);
    ab = buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
  }

  const rt = new mod.ModelRuntime();
  const info = await rt.loadBundle(manifest, ab);
  const parsedBundle = await mod.parseWeightBundle(manifest, ab);

  const cases = JSON.parse(fs.readFileSync(casesPath, "utf8"));
  const results = [];
  const tStart = performance.now();
  for (const item of cases) {
    const est = rt.estimate(item.rgb);
    let wave = null;
    if (est.reason !== "non_finite_input" && est.reason !== "awb_step") {
      wave = forwardRawWaveformViaRuntime(item.rgb, parsedBundle);
    }
    results.push({
      id: item.id,
      bpm: est.bpm ?? null,
      accepted: est.bpm != null,
      reason: est.reason ?? null,
      snr_db: est.snrDb ?? null,
      wave,
    });
  }
  const elapsedMs = performance.now() - tStart;

  const payload = {
    node_version: process.version,
    runtime_path: runtimePath,
    bundle_info: info,
    total_cases: cases.length,
    elapsed_ms: Number(elapsedMs.toFixed(3)),
    results,
  };
  fs.writeFileSync(outPath, JSON.stringify(payload));
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
