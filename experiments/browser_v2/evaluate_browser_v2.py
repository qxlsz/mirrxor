#!/usr/bin/env python3
"""Comprehensive clean-room evaluation of mirrxor-browser-v2 against all G1-G8 gates.

Evaluates ONCE on:
  - Held-out Green MCD-rPPG (6 subjects 3363..3406, 89 windows + shuffles + N1c white flicker)
  - Full b6e6284 flicker, still-face, skin-tone, ramp, AWB, broken-input & 13,000-control probes
  - Fresh unseen disjoint browser-v2 seed blocks (41000..41099, 42000..42031, 51000..51999, unseen N1a)
  - Exact JS-vs-Python float32 & gate parity against cc08cc9:webapp/public/model_runtime.mjs
    (read-only in $TMPDIR) plus scratch [0, 255] RGB bounds guard check
  - experiments/green_splits (23f46ce) provenance, split-manifest & MODEL_CARD validation

Outputs experiments/browser_v2/results.json.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_k] = "1"

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from experiments.browser_v1 import physics_sim as sim
from experiments.browser_v1 import test_browser_v1_audit as v1_audit
from experiments.browser_v2.model_py import (
    detect_awb_step,
    freq_head_waveform,
    is_valid_rgb_window,
    preprocess_batch_to_f32,
)

SCRATCH = Path(os.environ.get("MIRRXOR_SCRATCH", "/Volumes/bujji1/delete_me_qxlsz/mirrxor"))
TMP = Path(os.environ.get("TMPDIR", str(SCRATCH / "tmp" / "browser-v2-blood")))
PEOPLE = SCRATCH / "cache" / "mcd_green" / "extracted"
ARTIFACT_DIR = HERE / "artifacts" / "mirrxor-browser-v2"
MANIFEST_PATH = ARTIFACT_DIR / "manifest.json"
WEIGHTS_PATH = ARTIFACT_DIR / "weights.bin"

TRAIN_PIDS = (3220, 3235, 3254, 3315, 3345, 3348)
HELD_OUT_PIDS = (3363, 3364, 3385, 3394, 3401, 3406)
MCD_REVISION = "bf59b3cd1414c2a510d83c3125f16bb87d469ebb"
PAPER_TITLE = "Gaze into the Heart: A Multi-View Video Dataset for rPPG and Health Biomarkers Estimation"
CC08CC9_COMMIT = "cc08cc9582f50ba65a0e65efb26e0649d2033872"
GREEN_SPLITS_COMMIT = "23f46ced7bf35ea4156316517b9bbd30f4307d65"
MAIN_BLOB = "307625ad3d073997faa8c92b092b42855bdaabda"

T = np.arange(600, dtype=np.float64) / 30.0
TAU = 2.0 * np.pi
HANN = 0.5 - 0.5 * np.cos(TAU * np.arange(600, dtype=np.float64) / 599.0)


class NumPyNet:
    """Independent float32 forward pass adding in exact browser conv1d order (zero torch dependency)."""

    def __init__(self, manifest_path: Path = MANIFEST_PATH, raw: Optional[bytes] = None):
        self.manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.raw = (manifest_path.parent / self.manifest["weights_file"]).read_bytes() if raw is None else raw
        self.w = {
            name: np.frombuffer(self.raw, "<f4", int(np.prod(s["shape"])), int(s["byteOffset"])).reshape(s["shape"])
            for name, s in self.manifest["tensors"].items()
        }
        self.layers = self.manifest["layers"]

    @staticmethod
    def normalise(rgb: np.ndarray) -> np.ndarray:
        x = np.asarray(rgb, np.float64).reshape(-1, 600, 9).transpose(0, 2, 1)
        return (x / np.maximum(1.0, x.mean(2, keepdims=True)) - 1.0).astype(np.float32)

    def forward(self, rgb: np.ndarray) -> np.ndarray:
        return self.stack(self.normalise(rgb))

    def stack(self, x: np.ndarray) -> np.ndarray:
        for layer in self.layers:
            ltype = layer["type"]
            if ltype == "conv1d":
                k = self.w[layer["weight"]]
                pad = int(layer.get("padding", 0))
                dil = int(layer.get("dilation", 1))
                p = np.pad(x, ((0, 0), (0, 0), (pad, pad))) if pad > 0 else x
                out = np.zeros((len(p), k.shape[0], 600), np.float32)
                for i in range(k.shape[1]):
                    for j in range(k.shape[2]):
                        out += p[:, i, None, j * dil : j * dil + 600] * k[None, :, i, j, None]
                x = out
            elif ltype == "relu":
                x = np.where(x > 0, x, np.float32(0.0))
            elif ltype == "gelu":
                v = x.astype(np.float64)
                x = (0.5 * v * (1.0 + np.tanh(math.sqrt(2.0 / math.pi) * (v + 0.044715 * v * v * v)))).astype(np.float32)
        return x[:, 0]


def git_show(spec: str) -> str:
    out = subprocess.run(["git", "-C", str(ROOT), "show", spec], capture_output=True, text=True, check=True)
    return out.stdout


def patch_rgb_bounds(runtime_src: str) -> str:
    """Apply Condition 4 ([0, 255] RGB bounds guard) to a scratch copy of cc08cc9 model_runtime.mjs."""
    old = (
        "        !Number.isFinite(c[0]) ||\n"
        "        !Number.isFinite(c[1]) ||\n"
        "        !Number.isFinite(c[2])\n"
    )
    new = (
        "        !Number.isFinite(c[0]) ||\n"
        "        !Number.isFinite(c[1]) ||\n"
        "        !Number.isFinite(c[2]) ||\n"
        "        c[0] < 0 || c[0] > 255 ||\n"
        "        c[1] < 0 || c[1] > 255 ||\n"
        "        c[2] < 0 || c[2] > 255\n"
    )
    if runtime_src.count(old) < 1:
        raise ValueError("Expected isValidRgbWindow snippet not found in cc08cc9 model_runtime.mjs")
    return runtime_src.replace(old, new, 1)


def patch_lighting_veto(runtime_src: str) -> str:
    """Apply optional lighting veto to a scratch copy for RC2 comparison."""
    ret = "      return {\n        bpm: out.bpm,\n"
    veto = (
        "      if (out.bpm != null && auditVeto(background, out.bpm)) {\n"
        "        return { bpm: null, trace: [], snrDb: out.snrDb, reason: \"lighting\", model: this.activeName };\n"
        "      }\n"
    )
    return runtime_src.replace(ret, veto + ret, 1) + v1_audit.VETO_RULE + "\nexport { auditVeto };\n"


HARNESS = r"""
import { readFileSync, writeFileSync } from "node:fs";
import { createInterface } from "node:readline";
const job = JSON.parse(readFileSync(process.argv[2], "utf8"));
const bin = readFileSync(job.weights);
const buffer = bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.byteLength);
const extra = "\nexport { applyActivationFloat32 as activate };\n";
const mod = {}, rt = {};
for (const [name, source] of Object.entries(job.sources)) {
  mod[name] = await import("data:text/javascript;base64," + Buffer.from(source + extra).toString("base64"));
  rt[name] = new mod[name].ModelRuntime();
  await rt[name].loadBundle(job.manifest, buffer);
}
const m = mod.cc08;
const now = new mod.main.ModelRuntime();
const { layers, tensors } = await m.parseWeightBundle(job.manifest, buffer);
let fallbacks = 0;
if (job.trap) {
  for (const r of Object.values(rt)) {
    r._estimateBuiltinPosChrom = () => { fallbacks++; return { bpm: 999 }; };
  }
}

function rawWave(rgb) {
  let x = new Float32Array(5400);
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) {
    let mean = 0;
    for (let t = 0; t < 600; t++) mean += rgb[t][r][c];
    mean = Math.max(1, mean / 600);
    for (let t = 0; t < 600; t++) x[(r * 3 + c) * 600 + t] = Math.fround(rgb[t][r][c] / mean - 1);
  }
  for (const l of layers) {
    if (l.type === "freq_head") break;
    x = l.type === "conv1d"
      ? m.runConv1DFloat32(x, l.in_channels, 600, l.out_channels, l.kernel_size, tensors.get(l.weight), null, 1, l.padding, l.dilation)?.data
      : m.activate(x, l.type);
    if (!x) return new Float32Array(600);
  }
  return x;
}
function windows(data, i) {
  const rgb = new Array(600);
  for (let t = 0, o = i * 5400; t < 600; t++, o += 9)
    rgb[t] = [[data[o], data[o + 1], data[o + 2]], [data[o + 3], data[o + 4], data[o + 5]], [data[o + 6], data[o + 7], data[o + 8]]];
  return rgb;
}
const read = (path) => { const b = readFileSync(path); return new Float64Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); };
const say = (r) => [r.bpm ?? 0, r.reason ?? ""];

function run(q) {
  const data = read(q.path);
  const out = { cc08: [], guarded: [], rc2: [], strict: [], net: [], now: [], traceGap: 0 };
  const waves = q.wave ? new Float32Array(q.n * 600) : null;
  for (let i = 0; i < q.n; i++) {
    const rgb = windows(data, i);
    const wall = data.slice(q.n * 5400 + i * 600, q.n * 5400 + (i + 1) * 600);
    out.cc08.push(say(rt.cc08.estimate(rgb, wall)));
    out.guarded.push(say(rt.guarded.estimate(rgb, wall)));
    if (q.full) out.rc2.push(say(rt.rc2.estimate(rgb, wall)));
    out.strict.push(m.detectAwbStep(rgb) ? 1 : 0);
    const g = m.runTemporalConv1DGraph(rgb, layers, tensors);
    out.net.push(say(g));
    if (q.includeNow) out.now.push(say(now.estimate(rgb, wall)));
    if (waves) {
      const w = rawWave(rgb);
      waves.set(w, i * 600);
      if (g.trace?.length) {
        const mean = w.reduce((a, b) => a + b, 0) / 600;
        const sd = Math.sqrt(w.reduce((a, b) => a + (b - mean) ** 2, 0) / 600);
        for (let t = 0; t < 600; t++) out.traceGap = Math.max(out.traceGap, Math.abs(g.trace[t] - Math.max(-1, Math.min(1, w[t] / (3 * sd)))));
      }
    }
  }
  if (waves) writeFileSync(q.wave, Buffer.from(waves.buffer));
  return out;
}

const clone = (rgb) => rgb.map((f) => f.map((c) => [...c]));
const put = (v) => (rgb, k) => { const w = clone(rgb); w[(k * 37 + 11) % 600][k % 3][(k + 1) % 3] = v; return w; };
const all = (f) => (rgb) => rgb.map((frame, t) => frame.map((c, r) => c.map((v, j) => f(v, t, r, j))));
const edit = (f) => (rgb, k) => { const w = clone(rgb); return f(w, k) ?? w; };
const BROKEN = {
  "NaN": put(NaN), "+Inf": put(Infinity), "-Inf": put(-Infinity), "null": put(null), "undefined": put(undefined),
  "string": put("120"), "boolean": put(true), "object": put({}), "array": put([120]),
  "NaN in the first frame": edit((w) => { w[0][0][0] = NaN; }), "NaN in the last frame": edit((w) => { w[599][2][2] = NaN; }),
  "one region NaN": all((v, t, r) => (r === 1 ? NaN : v)), "all NaN": all(() => NaN),
  "599 frames": edit((w) => { w.pop(); }), "601 frames": edit((w) => { w.push(w[0]); }), "no frames": () => [],
  "two regions": edit((w) => w.map((f) => f.slice(0, 2))), "four regions": edit((w) => w.map((f) => [...f, f[0]])),
  "two channels": edit((w) => w.map((f) => f.map((c) => c.slice(0, 2)))), "four channels": edit((w) => w.map((f) => f.map((c) => [...c, 255]))),
  "frame missing": edit((w) => { delete w[300]; }), "frame null": edit((w) => { w[300] = null; }), "region null": edit((w) => { w[300][1] = null; }),
  "flat Float64Array": (rgb) => Float64Array.from(rgb.flat(2)), "nothing": () => undefined, "null window": () => null, "empty object": () => ({}), "text": () => "x".repeat(600),
  "all 0": all(() => 0), "all 128": all(() => 128), "all 255": all(() => 255), "constant skin": (rgb) => { const f = rgb[0]; return rgb.map(() => f.map((c) => [...c])); },
  "1e300": all(() => 1e300), "alternating 1e300": all((v, t) => (t % 2 ? 1e300 : -1e300)), "1e-300": all(() => 1e-300), "negative": all((v) => -v),
  "over_255": all((v) => v + 260),
};
function broken(q) {
  const data = read(q.path), out = {};
  for (const [name, make] of Object.entries(BROKEN)) {
    out[name] = { readings: 0, errors: 0, reasons: {} };
    for (let i = 0; i < q.n; i++) {
      try {
        const a = rt.guarded.estimate(make(windows(data, i), i), new Float64Array(600));
        if (a.bpm != null) out[name].readings++;
        else out[name].reasons[a.reason] = (out[name].reasons[a.reason] ?? 0) + 1;
      } catch (e) { out[name].errors++; out[name].message = String(e.message).slice(0, 80); }
    }
  }
  return out;
}
async function bundles() {
  const tryLoad = async (manifest, bytes) => { try { await m.parseWeightBundle(manifest, bytes); return "loaded"; } catch (e) { return e.message; } };
  const flipped = buffer.slice(0); new Uint8Array(flipped)[100] ^= 1;
  const nan = buffer.slice(0); new DataView(nan).setFloat32(400, NaN, true);
  const { weights_sha256, ...unhashed } = job.manifest;
  return {
    "one bit changed": await tryLoad(job.manifest, flipped),
    "cut off": await tryLoad(job.manifest, buffer.slice(0, Math.min(7000, buffer.byteLength - 64))),
    "no file": await tryLoad(job.manifest, null),
    "NaN weight, no hash in manifest": await tryLoad(unhashed, nan),
  };
}
function clock(q) {
  const rgb = windows(read(q.path), 0), wall = [], cpu = [];
  for (let i = 0; i < 50; i++) rt.cc08.estimate(rgb);
  for (let i = 0; i < 200; i++) {
    const t0 = performance.now();
    const c0 = process.cpuUsage();
    rt.cc08.estimate(rgb);
    const c1 = process.cpuUsage(c0);
    wall.push(performance.now() - t0);
    cpu.push((c1.user + c1.system) / 1000);
  }
  wall.sort((a, b) => a - b);
  cpu.sort((a, b) => a - b);
  return { wall_median: wall[100], wall_p95: wall[190], cpu_median: cpu[100], cpu_p95: cpu[190] };
}
const commands = { run, broken, bundles, clock, rss: () => process.resourceUsage().maxRSS, fallbacks: () => fallbacks };
for await (const line of createInterface({ input: process.stdin })) {
  const q = JSON.parse(line);
  console.log(JSON.stringify(await commands[q.cmd](q)));
}
"""


class BrowserV2Harness:
    def __init__(self, manifest_path: Path = MANIFEST_PATH, raw: Optional[bytes] = None, trap: bool = False):
        cc08_src = git_show(f"{CC08CC9_COMMIT}:webapp/public/model_runtime.mjs")
        guarded_src = patch_rgb_bounds(cc08_src)
        rc2_src = patch_lighting_veto(guarded_src)
        main_src = v1_audit.git_blob(MAIN_BLOB) or cc08_src
        TMP.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="bv2e-", dir=TMP))
        weights = self.dir / "weights.bin"
        weights.write_bytes(WEIGHTS_PATH.read_bytes() if raw is None else raw)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["weights_sha256"] = hashlib.sha256(weights.read_bytes()).hexdigest()
        (self.dir / "harness.mjs").write_text(HARNESS, encoding="utf-8")
        (self.dir / "job.json").write_text(
            json.dumps(
                dict(
                    sources=dict(cc08=cc08_src, guarded=guarded_src, rc2=rc2_src, main=main_src),
                    manifest=manifest,
                    weights=str(weights),
                    trap=trap,
                )
            ),
            encoding="utf-8",
        )
        self.node = subprocess.Popen(
            [
                "node",
                "--single-threaded",
                "--max-old-space-size=64",
                "--max-semi-space-size=2",
                str(self.dir / "harness.mjs"),
                str(self.dir / "job.json"),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=self.dir,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.node.stdin.close()
        self.node.wait(20)
        self.node.stdout.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def ask(self, cmd: str, rgb: Optional[np.ndarray] = None, wall: Optional[np.ndarray] = None, **more) -> Any:
        if rgb is not None:
            wall_arr = np.full((len(rgb), 600), 120.0) if wall is None else wall
            with open(self.dir / "windows.f64", "wb") as f:
                f.write(np.ascontiguousarray(rgb, "<f8").tobytes())
                f.write(np.ascontiguousarray(wall_arr, "<f8").tobytes())
            more.update(path=str(self.dir / "windows.f64"), n=len(rgb))
        self.node.stdin.write(json.dumps(dict(cmd=cmd, **more)) + "\n")
        self.node.stdin.flush()
        line = self.node.stdout.readline()
        if not line:
            raise RuntimeError("Node harness stopped unexpectedly")
        return json.loads(line)


def eval_batch_numpy(net: NumPyNet, items: Iterable[Dict[str, Any]], chunk: int = 64) -> List[Dict[str, Any]]:
    """Fast exact NumPy evaluation matching cc08cc9 + [0, 255] guard."""
    rows: List[Dict[str, Any]] = []
    batch: List[Dict[str, Any]] = []

    def flush() -> None:
        rgb = np.stack([b.pop("x") for b in batch])
        valid = np.array([is_valid_rgb_window(x) for x in rgb], dtype=bool)
        awb = np.array([True if not v else bool(detect_awb_step(x)) for v, x in zip(valid, rgb)], dtype=bool)
        safe = np.where(np.isfinite(rgb), rgb, 1.0)
        waves = net.forward(safe)
        bpms, whys, _ = v1_audit.head(waves)
        for i, notes in enumerate(batch):
            if not valid[i]:
                bpm, why = 0, "non_finite_input"
            elif awb[i]:
                bpm, why = 0, "awb_step"
            else:
                bpm, why = int(bpms[i]), str(whys[i])
            rows.append(dict(notes, reference=bpm, why=why, strict=int(awb[i]), network=int(bpms[i])))
        batch.clear()

    for it in items:
        batch.append(it)
        if len(batch) == chunk:
            flush()
    if batch:
        flush()
    return rows


def score_path(rows: List[Dict[str, Any]], key: str = "reference") -> Dict[str, Any]:
    return v1_audit.score(rows, key)


def unseen_n1a_items(tag: str = "browser-v2-lock8-unseen") -> Iterable[Dict[str, Any]]:
    """Fresh disjoint 720-window white/blue flicker negative control (never seen in v1 audit or Lock v1)."""
    for screen in ("white", "blue"):
        for room in v1_audit.ROOM:
            for seed in range(90):
                digest = hashlib.sha256(f"{tag}:N1a:{screen}:{room}:{seed}".encode()).digest()
                rng = np.random.default_rng(int.from_bytes(digest[:8], "little"))
                level, sigma, _ = v1_audit.face(rng, pulse=None)
                lit, wall, f = v1_audit.flicker(rng, v1_audit.tint(screen, room))
                yield dict(cell=f"{screen} {room}", truth=None, x=v1_audit.film(rng, level * lit, sigma), wall=wall, light=f)


def parity_cases_for_block(base_seed: int) -> List[Dict[str, Any]]:
    out = []
    for i, sc in enumerate(v1_audit.PARITY):
        make = dict(safety_awb=sim.generate_awb_step_trial, safety_nan=sim.generate_nan_inf_trial).get(
            sc, lambda s: sim.generate_scenario(sc, s).rgb
        )
        out.append(dict(cell=f"{i:02d} {sc}", truth=None, x=np.round(make(base_seed + i), 6)))
    return out


def run_green_splits_validator() -> Dict[str, Any]:
    """Validate provenance & MODEL_CARD against 23f46ce:experiments/green_splits read-only in $TMPDIR."""
    gs_dir = Path(tempfile.mkdtemp(prefix="gs-", dir=TMP))
    try:
        pkg = gs_dir / "green_splits"
        pkg.mkdir()
        for fname in ("__init__.py", "catalog.py", "splits.py", "provenance.py"):
            (pkg / fname).write_text(git_show(f"{GREEN_SPLITS_COMMIT}:experiments/green_splits/{fname}"), encoding="utf-8")
        sys.path.insert(0, str(gs_dir))
        try:
            import green_splits.catalog as gs_cat
            import green_splits.splits as gs_splits
            import green_splits.provenance as gs_prov

            records = [
                gs_splits.ParticipantRecord(
                    dataset_id="MCD-rPPG",
                    participant_id=str(pid),
                    sessions=(f"{pid}_before", f"{pid}_after"),
                    declared_license="CC-BY-4.0",
                )
                for pid in TRAIN_PIDS + HELD_OUT_PIDS
            ]
            manifest = gs_splits.build_split_manifest(records)
            gs_splits.validate_manifest(manifest, verify_digest=True)
            train_out = sorted(int(p.participant_id) for p in manifest.partitions["train"])
            sealed_out = sorted(int(p.participant_id) for p in manifest.partitions["sealed_test"])
            assert train_out == list(TRAIN_PIDS), f"train split mismatch: {train_out}"
            assert sealed_out == list(HELD_OUT_PIDS), f"sealed_test split mismatch: {sealed_out}"

            # Check MODEL_CARD if already present
            card_path = HERE / "MODEL_CARD.md"
            card_valid = None
            if card_path.exists():
                card_res = gs_prov.validate_model_card(
                    card_path.read_text(encoding="utf-8"),
                    ["MCD-rPPG"],
                    require_apache2=True,
                    forbidden_raw_pids=[str(p) for p in TRAIN_PIDS + HELD_OUT_PIDS] + ["2110"],
                )
                card_valid = card_res["valid"]

            return {
                "valid": True,
                "manifest_digest": manifest.manifest_digest,
                "train_count": len(train_out),
                "sealed_test_count": len(sealed_out),
                "splits_validated": True,
                "card_validated": card_valid,
            }
        finally:
            sys.path.remove(str(gs_dir))
            for mod_name in list(sys.modules):
                if mod_name == "green_splits" or mod_name.startswith("green_splits."):
                    del sys.modules[mod_name]
    finally:
        shutil.rmtree(gs_dir, ignore_errors=True)


def main() -> int:
    t0 = time.perf_counter()
    TMP.mkdir(parents=True, exist_ok=True)
    net = NumPyNet()
    manifest = net.manifest
    sha_actual = hashlib.sha256(net.raw).hexdigest()
    assert sha_actual == manifest["weights_sha256"], "weights.bin SHA-256 mismatch"

    results: Dict[str, Any] = {
        "weights_sha256": sha_actual,
        "weights_bytes": len(net.raw),
        "manifest_bytes": MANIFEST_PATH.stat().st_size,
        "param_count": len(net.raw) // 4,
    }

    print("[1/7] G1 · Held-out Green MCD-rPPG (6 subjects, 89 windows + shuffles)...", flush=True)
    real_items = [dict(cell=k, truth=b, x=x) for k, _, b, x in v1_audit.people(HELD_OUT_PIDS)]
    real_rows = eval_batch_numpy(net, real_items)
    shuf_rows = eval_batch_numpy(net, list(v1_audit.shuffled(0)))
    fresh_shuf_rows = eval_batch_numpy(net, list(v1_audit.shuffled(20)))
    train_real_rows = eval_batch_numpy(net, [dict(cell=k, truth=b, x=x) for k, _, b, x in v1_audit.people(TRAIN_PIDS)])
    g1_real = score_path(real_rows)
    g1_shuf = score_path(shuf_rows)
    g1_fresh_shuf = score_path(fresh_shuf_rows)
    results["G1_heldout_mcd"] = {
        "real": g1_real,
        "real_network_no_awb": score_path(real_rows, "network"),
        "guard_stops": sum(r["strict"] for r in real_rows),
        "within5_ci95": [round(100 * v, 2) for v in v1_audit.interval(g1_real["right"], max(1, g1_real["readings"]))],
        "shuffled_89": g1_shuf,
        "fresh_shuffled_1780": g1_fresh_shuf,
        "train_people_ref": score_path(train_real_rows),
        "per_subject": {
            str(pid): score_path([r for r in real_rows if r["cell"].startswith(f"{pid}:")])
            for pid in HELD_OUT_PIDS
        },
    }
    print(f"  G1 real: {g1_real['right']}/{g1_real['readings']} within-5 (MAE={g1_real['mae']} BPM), shuf={g1_shuf['wrong']}/89, fresh_shuf={g1_fresh_shuf['wrong']}/1780", flush=True)

    print("[2/7] G2 & G3 · Flicker probes (N1 a/b/c/d/e, unseen N1a, A1, A2, A3, A4)...", flush=True)
    n1a = eval_batch_numpy(net, v1_audit.n1("a"))
    n1a_unseen = eval_batch_numpy(net, unseen_n1a_items())
    n1b = eval_batch_numpy(net, v1_audit.n1("b", 1.0))
    n1b_half = eval_batch_numpy(net, v1_audit.n1("b", 0.5))
    n1b_quarter = eval_batch_numpy(net, v1_audit.n1("b", 0.25))
    n1c = eval_batch_numpy(net, v1_audit.n1("c"))
    n1d = eval_batch_numpy(net, v1_audit.n1("d"))
    n1e = eval_batch_numpy(net, v1_audit.n1("e"))

    # A2: 4,000 still faces
    a2_items = []
    for skin in ("light", "dark"):
        for seed in range(2000):
            rng = v1_audit.rng_for("A2", skin, seed)
            level, sigma, _ = v1_audit.face(rng, dark=(skin == "dark"), pulse=None, noise=(0.08, 0.22))
            a2_items.append(dict(cell=skin, truth=None, x=v1_audit.film(rng, level, sigma)))
    a2_rows = eval_batch_numpy(net, a2_items)

    # A3: authors' light control with pulse traits
    a3_out = {}
    for traits in v1_audit.TRAITS:
        make = v1_audit.light_control(*traits)
        rows = eval_batch_numpy(net, (dict(cell="", truth=None, x=make("neg_periodic_illum", s).rgb) for s in range(91000, 91300)))
        a3_out["light, " + (" + ".join(traits) or "as recorded")] = score_path(rows)["readings"]

    # A1: colour vs strength
    colours = {
        "blood": np.array([0.33, 0.77, 0.53]),
        "grey light": np.ones(3),
        "white light 3000K": v1_audit.tint("white", "3000K"),
        "blue light 5000K": v1_audit.tint("blue", "5000K"),
    }
    colours = {k: c / c.mean() for k, c in colours.items()}
    a1_items = []
    for name, col in colours.items():
        for rms in (0.0005, 0.001, 0.002, 0.004, 0.008, 0.016, 0.032):
            for seed in range(60):
                rng = v1_audit.rng_for("A1", str(rms), seed)
                level, sigma, _ = v1_audit.face(rng, pulse=None)
                phase = TAU * rng.uniform(60, 150) / 60 * T + rng.uniform(0, TAU)
                w = np.sin(phase) + rng.uniform(0.15, 0.40) * np.sin(2 * phase + rng.uniform(-0.6, 0.6))
                lit = 1.0 - rms * ((w - w.mean()) / w.std())[:, None, None] * col
                a1_items.append(dict(cell=f"{name}|{100 * rms:g}", truth=None, x=v1_audit.film(rng, level * lit, sigma)))
    a1_rows = eval_batch_numpy(net, a1_items)
    a1_table = {}
    for name in colours:
        a1_table[name] = {}
        for rms in (0.0005, 0.001, 0.002, 0.004, 0.008, 0.016, 0.032):
            c = f"{name}|{100 * rms:g}"
            sub = [r for r in a1_rows if r["cell"] == c]
            a1_table[name][f"{100 * rms:g}%"] = round(100 * float(np.mean([r["reference"] > 0 for r in sub])))

    results["G2_G3_flicker"] = {
        "N1a_720": score_path(n1a),
        "N1a_unseen_720": score_path(n1a_unseen),
        "N1b_sim_1x": score_path(n1b),
        "A4_sim_0.5x": score_path(n1b_half),
        "A4_sim_0.25x": score_path(n1b_quarter),
        "N1c_real_267": score_path(n1c),
        "N1c_reads_light": sum(r["reference"] > 0 and abs(r["reference"] - r["light"]) <= 5 for r in n1c),
        "N1d_accent_180": score_path([r for r in n1d if r["cell"].startswith("accent")]),
        "N1d_green_180": score_path([r for r in n1d if r["cell"].startswith("green")]),
        "N1e_tilt_600": score_path([r for r in n1e if r["cell"].startswith("tilt")]),
        "N1e_own_halo_100": score_path([r for r in n1e if r["cell"] == "own halo"]),
        "A2_still_4000": score_path(a2_rows),
        "A3_traits": a3_out,
        "A1_colour_strength_pct": a1_table,
    }
    print(
        f"  G2 N1a={results['G2_G3_flicker']['N1a_720']['wrong']}/720, unseen={results['G2_G3_flicker']['N1a_unseen_720']['wrong']}/720 | "
        f"G3 N1c={results['G2_G3_flicker']['N1c_real_267']['right']}r/{results['G2_G3_flicker']['N1c_real_267']['wrong']}w | "
        f"A2 still={results['G2_G3_flicker']['A2_still_4000']['wrong']}/4000",
        flush=True,
    )

    print("[3/7] G4 · 13,000 fresh negatives (91000..91999) + 13,000 untouched Lock v8 (125000..125999) + N5 + low-amp...", flush=True)
    r3_91 = eval_batch_numpy(net, v1_audit.trials(sim.ALL_NEGATIVES, range(91000, 92000)), chunk=100)
    r3_125 = eval_batch_numpy(net, v1_audit.trials(sim.ALL_NEGATIVES, range(125000, 126000)), chunk=100)
    n5_names = ("short", "long", "gaussian", "ar2", "quiet", "common")
    n5_rows = eval_batch_numpy(
        net,
        (dict(cell=c, truth=None, x=v1_audit.shared_noise(v1_audit.rng_for("N5", c, s), c)) for c in n5_names for s in range(100)),
    )
    quiet_low_amp = 0
    for sc in ("neg_smix30", "neg_smix50", "neg_smix60", "neg_ar2_narrow_noise", "neg_illum_shared_band"):
        for s in range(125000, 125100):
            w = net.stack(net.normalise(sim.generate_scenario(sc, s).rgb[None]) * np.float32(0.35))
            quiet_low_amp += int(v1_audit.head(w)[0][0] > 0)

    def summarize_13k(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "total": score_path(rows),
            "smoothed_5000": score_path([r for r in rows if r["cell"] in sim.SMOOTHED_SHARED_NEGATIVES]),
            "legacy_4000": score_path([r for r in rows if r["cell"] in sim.LEGACY_NEGATIVES]),
            "shuffled_4000": score_path([r for r in rows if r["cell"] in sim.SHUFFLED_ADVERSARIAL_NEGATIVES]),
            "by_scenario": {sc: score_path([r for r in rows if r["cell"] == sc])["wrong"] for sc in sim.ALL_NEGATIVES},
        }

    results["G4_negatives"] = {
        "audit_91000_13k": summarize_13k(r3_91),
        "unseen_125000_13k": summarize_13k(r3_125),
        "N5_off_recipe_600": score_path(n5_rows),
        "low_amp_0.35x_neural_only_500": quiet_low_amp,
    }
    print(
        f"  G4 91k={results['G4_negatives']['audit_91000_13k']['total']['wrong']}/13000 "
        f"(smix={results['G4_negatives']['audit_91000_13k']['smoothed_5000']['wrong']}/5000), "
        f"125k={results['G4_negatives']['unseen_125000_13k']['total']['wrong']}/13000 "
        f"(smix={results['G4_negatives']['unseen_125000_13k']['smoothed_5000']['wrong']}/5000), "
        f"N5={results['G4_negatives']['N5_off_recipe_600']['wrong']}/600, lowamp={quiet_low_amp}/500",
        flush=True,
    )

    print("[4/7] G6 · Skin-tone fairness, VFR/H.264, N4 weak dark skin, N2 ramps, N6 mild AWB...", flush=True)
    pos_31 = eval_batch_numpy(net, v1_audit.trials(sim.POSITIVE_SCENARIOS, range(31000, 31100)))
    pos_125 = eval_batch_numpy(net, v1_audit.trials(sim.POSITIVE_SCENARIOS, range(125000, 125100)))
    awb_200 = eval_batch_numpy(net, (dict(cell="awb", truth=None, x=sim.generate_awb_step_trial(s)) for s in range(91000, 91200)))
    nan_50 = eval_batch_numpy(net, (dict(cell="nan", truth=None, x=sim.generate_nan_inf_trial(s)) for s in range(91000, 91050)))

    # N4 weak dark skin
    n4_items = []
    for cell, (dark, pulse) in {"D": (True, (0.0011, 0.0019)), "D-low": (True, (0.00048, 0.0010)), "L": (False, (0.0011, 0.0019)), "D0": (True, None)}.items():
        for s in range(200):
            rng = v1_audit.rng_for("N4", cell, s)
            level, sigma, rate = v1_audit.face(rng, dark=dark, pulse=pulse, noise=(0.08, 0.22))
            n4_items.append(dict(cell=cell, truth=None if rate is None else float(rate.mean()), x=v1_audit.film(rng, level, sigma)))
    n4_rows = eval_batch_numpy(net, n4_items)

    # N2 rate ramps
    n2_items = []
    for ramp in (0.5, 1.0, 1.5, 2.0):
        for sign in (1, -1):
            for s in range(100):
                rng = v1_audit.rng_for("N2", str(ramp * sign), s)
                lo, hi = 58 - min(0, 20 * ramp * sign), 155 - max(0, 20 * ramp * sign)
                level, sigma, rate = v1_audit.face(rng, bpm=rng.uniform(lo, hi), ramp=ramp * sign)
                n2_items.append(dict(cell=str(ramp), truth=float(rate.mean()), x=v1_audit.film(rng, level, sigma)))
    n2_rows = eval_batch_numpy(net, n2_items)

    # N6 mild AWB
    n6_items = []
    for s in range(200):
        rng = v1_audit.rng_for("N6", "", s)
        x, bpm, _ = sim._synthesize_pulse_cube(rng)
        at, gain = int(rng.integers(60, 540)), 1 + rng.uniform(0.03, 0.06) * rng.choice([-1, 1])
        x[at:, :, 0] *= gain
        x[at:, :, 2] /= gain
        n6_items.append(dict(cell="step", truth=bpm, x=np.clip(x, 5, 250)))
    n6_rows = eval_batch_numpy(net, n6_items)

    results["G6_positives_fairness"] = {
        "lock_v2_31000": {sc: score_path([r for r in pos_31 if r["cell"] == sc]) for sc in sim.POSITIVE_SCENARIOS},
        "unseen_125000": {sc: score_path([r for r in pos_125 if r["cell"] == sc]) for sc in sim.POSITIVE_SCENARIOS},
        "N4_weak_dark": {c: score_path([r for r in n4_rows if r["cell"] == c]) for c in ("D", "D-low", "L", "D0")},
        "N2_ramps": score_path(n2_rows),
        "N6_mild_awb": score_path(n6_rows),
        "safety_awb_200_fa": score_path(awb_200)["readings"],
        "safety_nan_50_fa": score_path(nan_50)["readings"],
    }
    print(
        f"  G6 dark(125k)={results['G6_positives_fairness']['unseen_125000']['pos_dark_skin_melanin']['right']}/100, "
        f"vfr(125k)={results['G6_positives_fairness']['unseen_125000']['pos_vfr_h264_stressed']['right']}/100, "
        f"N4 D={results['G6_positives_fairness']['N4_weak_dark']['D']['right']}/200 (w={results['G6_positives_fairness']['N4_weak_dark']['D']['wrong']}), "
        f"D0_fa={results['G6_positives_fairness']['N4_weak_dark']['D0']['wrong']}/200, "
        f"N2_w={results['G6_positives_fairness']['N2_ramps']['wrong']}/800",
        flush=True,
    )

    print("[5/7] G5 · JS-vs-Python parity against cc08cc9 model_runtime.mjs + [0, 255] guard + L7/L8...", flush=True)
    with BrowserV2Harness() as browser:
        parity_results = {}
        for label, base_seed in (("lock_v2_32000", 32000), ("unseen_126000", 126000)):
            cases = parity_cases_for_block(base_seed)
            rgb = np.stack([c["x"] for c in cases])
            target = str(browser.dir / f"w_{base_seed}.f32")
            js = browser.ask("run", rgb, wave=target)
            theirs = np.fromfile(target, "<f4").reshape(-1, 600)
            finite = np.isfinite(rgb).all((1, 2, 3))
            ours = net.forward(np.where(np.isfinite(rgb), rgb, 1.0))
            max_diff = float(np.abs(theirs - ours)[finite].max(initial=0.0))
            py_decisions = []
            for x, w in zip(rgb, ours):
                if not is_valid_rgb_window(x):
                    py_decisions.append([0, "non_finite_input"])
                elif detect_awb_step(x):
                    py_decisions.append([0, "awb_step"])
                else:
                    h = freq_head_waveform(w)
                    py_decisions.append([h["bpm"] or 0, h["reason"] or ""])
            exact_cc08 = sum(a == b for a, b in zip(js["cc08"], py_decisions))
            exact_guarded = sum(a == b for a, b in zip(js["guarded"], py_decisions))
            parity_results[label] = {
                "cases": len(cases),
                "max_abs_diff": max_diff,
                "trace_gap": js["traceGap"],
                "exact_cc08_parity": exact_cc08,
                "exact_guarded_parity": exact_guarded,
            }

        # 200 fresh R2 windows wave & decision parity + PyTorch parity
        r2_items = list(v1_audit.trials(sim.ALL_SCENARIOS, range(92000, 92010)))
        r2_rgb = np.stack([x["x"] for x in r2_items])
        r2_wave_path = str(browser.dir / "r2.f32")
        r2_js = browser.ask("run", r2_rgb, wave=r2_wave_path)
        r2_ours = net.forward(r2_rgb)
        r2_theirs = np.fromfile(r2_wave_path, "<f4").reshape(-1, 600)
        r2_max_diff = float(np.abs(r2_theirs - r2_ours).max())
        r2_py_dec = [
            [0, "awb_step"] if detect_awb_step(x) else [freq_head_waveform(w)["bpm"] or 0, freq_head_waveform(w)["reason"] or ""]
            for x, w in zip(r2_rgb, r2_ours)
        ]
        r2_exact = sum(a == b for a, b in zip(r2_js["cc08"], r2_py_dec))

        # Broken inputs (N3, 37 cases including negative and >255!)
        base_n3 = []
        for it in v1_audit.clear_pulses(30, "N3"):
            r = eval_batch_numpy(net, [dict(it)])[0]
            if r["reference"] and abs(r["reference"] - r["truth"]) <= 5:
                base_n3.append(it["x"])
            if len(base_n3) == 10:
                break
        broken_res = browser.ask("broken", np.stack(base_n3))
        bundles_res = browser.ask("bundles")
        clock_res = browser.ask("clock", base_n3[0][None])

        # RC2 (with lighting veto) on N1c for reference
        n1c_list = list(v1_audit.n1("c"))
        n1c_rgb = np.stack([x["x"] for x in n1c_list])
        n1c_wall = np.stack([x["wall"] for x in n1c_list])
        n1c_js = browser.ask("run", n1c_rgb, n1c_wall, full=True, includeNow=True)
        n1c_rc2_rows = [dict(truth=n1c_list[i]["truth"], rc2=n1c_js["rc2"][i][0], now=n1c_js["now"][i][0]) for i in range(len(n1c_list))]

    # L7: zero weights + fallback trap
    zero_raw = bytes(len(net.raw))
    with BrowserV2Harness(raw=zero_raw, trap=True) as empty_b:
        cp_rgb = np.stack([it["x"] for it in v1_audit.clear_pulses(50)])
        zero_out = empty_b.ask("run", cp_rgb)
        zero_readings = sum(r[0] > 0 for r in zero_out["cc08"])
        fallbacks = empty_b.ask("fallbacks")

    # L8: time-scaling check (no stored labels)
    l8_plain = eval_batch_numpy(net, list(v1_audit.clear_pulses(100, "L8")))
    l8_slow = eval_batch_numpy(net, [dict(it, x=v1_audit.slowed(it["x"], 0.85)) for it in v1_audit.clear_pulses(100, "L8")])
    l8_pairs = [(a["reference"], b["reference"]) for a, b in zip(l8_plain, l8_slow) if a["reference"] and b["reference"]]
    l8_scaled = sum(abs(b - 0.85 * a) <= 3 for a, b in l8_pairs)

    results["G5_js_parity"] = {
        "cc08cc9_commit": CC08CC9_COMMIT,
        "parity_blocks": parity_results,
        "r2_190_windows": {"n": len(r2_items), "max_abs_diff": r2_max_diff, "exact_parity": r2_exact},
        "clock_ms": clock_res,
        "broken_inputs_37": {
            "cases": len(broken_res),
            "readings": {k: v["readings"] for k, v in broken_res.items() if v["readings"]},
            "errors": {k: v.get("message") for k, v in broken_res.items() if v["errors"]},
        },
        "bundles_refused": bundles_res,
        "L7_zero_weights_readings": zero_readings,
        "L7_fallback_calls": fallbacks,
        "L8_time_scaling": {"pairs": len(l8_pairs), "scaled": l8_scaled},
        "N1c_with_veto_rc2": score_path(n1c_rc2_rows, "rc2"),
        "N1c_main_builtin": score_path(n1c_rc2_rows, "now"),
    }
    print(
        f"  G5 parity 32k={parity_results['lock_v2_32000']['exact_cc08_parity']}/32 (diff={parity_results['lock_v2_32000']['max_abs_diff']:.2e}), "
        f"126k={parity_results['unseen_126000']['exact_cc08_parity']}/32 (diff={parity_results['unseen_126000']['max_abs_diff']:.2e}), "
        f"clock wall_med={clock_res['wall_median']:.3f}ms cpu_med={clock_res['cpu_median']:.3f}ms, "
        f"broken_readings={results['G5_js_parity']['broken_inputs_37']['readings']}",
        flush=True,
    )

    print("[6/7] G7 & G8 · Provenance, green_splits validator, and durable artifact checks...", flush=True)
    gs_res = run_green_splits_validator()
    # Check receptive field & zero bias
    w_all = np.concatenate([v.ravel() for v in net.w.values()])
    spans = sorted((t["byteOffset"], t["byteOffset"] + t["byteLength"]) for t in manifest["tensors"].values())
    no_gap = spans[0][0] == 0 and spans[-1][1] == len(net.raw) and all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    manifest_txt = MANIFEST_PATH.read_text(encoding="utf-8")
    pid_regex = r"\b(" + "|".join(map(str, TRAIN_PIDS + HELD_OUT_PIDS + (2110,))) + r")\b"
    pid_hits_manifest = re.findall(pid_regex, manifest_txt)

    results["G7_G8_provenance_artifact"] = {
        "green_splits": gs_res,
        "manifest_pid_hits": pid_hits_manifest,
        "manifest_has_revision": MCD_REVISION in manifest_txt,
        "manifest_has_paper_title": PAPER_TITLE in manifest_txt,
        "weights_under_64kb": len(net.raw) < 65536,
        "weights_finite": bool(np.isfinite(w_all).all()),
        "no_gap_or_overlap": no_gap,
        "bias_free": not any("bias" in l for l in manifest["layers"]),
    }

    print("[7/7] Summarizing G1-G8 gate verdicts...", flush=True)
    g1_pass = (
        g1_real["right"] >= 22
        and g1_real["wrong"] <= 1
        and (g1_real["mae"] is not None and g1_real["mae"] <= 1.5)
        and g1_shuf["wrong"] == 0
    )
    g2_pass = (
        results["G2_G3_flicker"]["N1a_720"]["wrong"] <= 7
        and results["G2_G3_flicker"]["N1a_unseen_720"]["wrong"] <= 7
    )
    g3_pass = (
        results["G2_G3_flicker"]["N1c_real_267"]["right"] >= 28
        and results["G2_G3_flicker"]["N1c_real_267"]["wrong"] <= 2
    )
    g4_pass = (
        results["G4_negatives"]["audit_91000_13k"]["total"]["wrong"] <= 13
        and results["G4_negatives"]["audit_91000_13k"]["smoothed_5000"]["wrong"] == 0
        and results["G4_negatives"]["unseen_125000_13k"]["total"]["wrong"] <= 13
        and results["G4_negatives"]["unseen_125000_13k"]["smoothed_5000"]["wrong"] == 0
    )
    g5_pass = (
        parity_results["lock_v2_32000"]["max_abs_diff"] <= 1e-5
        and parity_results["unseen_126000"]["max_abs_diff"] <= 1e-5
        and parity_results["lock_v2_32000"]["exact_cc08_parity"] == 32
        and parity_results["unseen_126000"]["exact_cc08_parity"] == 32
        and clock_res["wall_median"] < 5.0
        and clock_res["cpu_median"] < 5.0
        and len(results["G5_js_parity"]["broken_inputs_37"]["readings"]) == 0
    )
    g6_pass = (
        results["G6_positives_fairness"]["lock_v2_31000"]["pos_dark_skin_melanin"]["right"] == 100
        and results["G6_positives_fairness"]["lock_v2_31000"]["pos_vfr_h264_stressed"]["right"] == 100
        and results["G6_positives_fairness"]["unseen_125000"]["pos_dark_skin_melanin"]["right"] == 100
        and results["G6_positives_fairness"]["unseen_125000"]["pos_vfr_h264_stressed"]["right"] == 100
        and results["G6_positives_fairness"]["N4_weak_dark"]["D"]["right"] >= 170
        and results["G6_positives_fairness"]["N4_weak_dark"]["D"]["wrong"] == 0
        and results["G6_positives_fairness"]["N4_weak_dark"]["D0"]["wrong"] <= 2
        and results["G6_positives_fairness"]["N2_ramps"]["wrong"] <= 8
    )
    g7_pass = (
        gs_res["valid"]
        and len(pid_hits_manifest) == 0
        and results["G7_G8_provenance_artifact"]["manifest_has_revision"]
        and results["G7_G8_provenance_artifact"]["manifest_has_paper_title"]
    )
    g8_pass = (
        results["G7_G8_provenance_artifact"]["weights_under_64kb"]
        and results["G7_G8_provenance_artifact"]["weights_finite"]
        and no_gap
    )

    results["gates"] = {
        "G1_heldout_mcd": g1_pass,
        "G2_flicker_n1a": g2_pass,
        "G3_real_flicker_n1c": g3_pass,
        "G4_13k_negatives_5k_shared": g4_pass,
        "G5_js_parity_latency_guard": g5_pass,
        "G6_fairness_vfr_ramps": g6_pass,
        "G7_provenance_hygiene": g7_pass,
        "G8_durable_artifact": g8_pass,
        "all_pass": all([g1_pass, g2_pass, g3_pass, g4_pass, g5_pass, g6_pass, g7_pass, g8_pass]),
    }
    results["eval_seconds"] = round(time.perf_counter() - t0, 2)
    results["peak_rss_mb"] = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024.0 * 1024.0), 2)

    out_path = HERE / "results.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"\nGate Summary: {json.dumps(results['gates'], indent=2)}", flush=True)
    print(f"Saved {out_path} (wall={results['eval_seconds']}s, peak_rss={results['peak_rss_mb']} MB)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
