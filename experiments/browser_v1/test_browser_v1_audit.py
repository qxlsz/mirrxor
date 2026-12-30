#!/usr/bin/env python3
"""Independent audit of mirrxor-browser-v1 at 2db8a77. Plan in AUDIT_PLAN.md, findings in AUDIT_REPORT.md.

    python -m unittest experiments.browser_v1.test_browser_v1_audit
    python experiments/browser_v1/test_browser_v1_audit.py study R3 N1     rows of the plan, one JSON file each
    BROWSER_V1_RUNTIME=<file> python -m unittest ...                       the same tests on another model_runtime.mjs

Inference only. Needs NumPy, Node and the staged weights. The browser runtime is read from its reviewed git
blob until webapp/public/model_runtime.mjs exists on this branch. Nothing is written into the repository.
"""
from __future__ import annotations

import ast
import csv
import functools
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
import unittest

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ[_name] = "1"

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True

from experiments.browser_v1 import physics_sim as sim
from macpulse.features import detect_awb_step, pos

RUNTIME_BLOB = "acacf935758473dfa8c25cd0df46a009e9850f3b"  # 42749b4:webapp/public/model_runtime.mjs, the version the plan names
MAIN_BLOB = "307625ad3d073997faa8c92b092b42855bdaabda"  # the same file on main since 19f8449. Newer built-in estimator, same path for this model
WEIGHTS_SHA = "1bf642554feee82ec8212b6e178d69c0246c0cc94a7af75a070dff9d6e516f3c"
SCRATCH = Path(os.environ.get("MIRRXOR_SCRATCH", "/Volumes/bujji1/delete_me_qxlsz/mirrxor"))
TMP = SCRATCH / "tmp" if (SCRATCH / "tmp").is_dir() else Path(tempfile.gettempdir())
OUT = TMP / "browser-v1-audit"
MANIFEST = HERE / "artifacts" / "mirrxor-browser-v1" / "manifest.json"
WEIGHTS = next((p for p in (MANIFEST.with_name("weights.bin"),
                            SCRATCH / "artifacts" / "mirrxor-browser-v1" / "weights.bin") if p.exists()), None)
PEOPLE = SCRATCH / "cache" / "mcd_green" / "extracted"
TRAIN = (3220, 3235, 3254, 3315, 3345, 3348)
HELD_OUT = (3363, 3364, 3385, 3394, 3401, 3406)
T = np.arange(600) / 30.0
TAU = 2 * np.pi


# ---------- The network again, in NumPy ----------

def read_manifest():
    return json.loads(MANIFEST.read_text())


class Net:
    """Forward pass in float32, adding in the order the browser code adds. Shares no code with model_py.py."""

    def __init__(self, raw=None):
        raw = WEIGHTS.read_bytes() if raw is None else raw
        self.raw = raw
        self.w = {name: np.frombuffer(raw, "<f4", int(np.prod(s["shape"])), s["byteOffset"]).reshape(s["shape"])
                  for name, s in read_manifest()["tensors"].items()}
        self.layers = read_manifest()["layers"]

    @staticmethod
    def normalise(rgb):
        x = np.asarray(rgb, np.float64).reshape(-1, 600, 9).transpose(0, 2, 1)
        return (x / np.maximum(1, x.mean(2, keepdims=True)) - 1).astype(np.float32)

    def forward(self, rgb):
        return self.stack(self.normalise(rgb))

    def stack(self, x):
        for layer in self.layers:
            if layer["type"] == "conv1d":
                k, pad, dil = self.w[layer["weight"]], layer["padding"], layer["dilation"]
                p = np.pad(x, ((0, 0), (0, 0), (pad, pad)))
                x = np.zeros((len(p), k.shape[0], 600), np.float32)
                for i in range(k.shape[1]):
                    for j in range(k.shape[2]):
                        x += p[:, i, None, j * dil:j * dil + 600] * k[None, :, i, j, None]
            elif layer["type"] == "relu":
                x = np.where(x > 0, x, np.float32(0))
            elif layer["type"] == "gelu":
                v = x.astype(np.float64)
                x = (0.5 * v * (1 + np.tanh(math.sqrt(2 / math.pi) * (v + 0.044715 * v * v * v)))).astype(np.float32)
        return x[:, 0]


HANN = 0.5 - 0.5 * np.cos(TAU * np.arange(600) / 599)


def head(wave):
    """Decision of the frequency head. BPM, 0 for no reading, the reason, and the strongest rate in any case."""
    y = np.asarray(wave, np.float64)
    amp = y.std(1)
    p = np.abs(np.fft.rfft((y - y.mean(1, keepdims=True)) * HANN, 1800)) ** 2
    s = p / np.maximum(1e-15, p[:, 42:181].sum(1))[:, None]
    bpm, why, peak = np.zeros(len(y), int), np.full(len(y), "", "U20"), np.zeros(len(y), int)
    for i, row in enumerate(s):
        best = peak[i] = 42 + int(row[42:181].argmax())
        overall = 30 + int(row[30:211].argmax())
        rival = max(row[42:best - 10].max(initial=0), row[best + 11:181].max(initial=0))
        if not np.isfinite(amp[i]):
            why[i] = "non_finite"
        elif amp[i] < 1e-6:
            why[i] = "weak_signal"
        elif not 42 <= overall <= 180 and row[overall] > row[best] * 1.1 or not 55 <= best <= 165:
            why[i] = "outside_band"
        elif row[best] < 1.5 * rival or row[best] < 0.08:
            why[i] = "weak_signal"
        else:
            bpm[i] = best
    return bpm, why, peak


# ---------- The browser runtime, pinned, and its two repaired copies ----------

GUARD = ('    if (this._bundle?.architecture === "temporal_conv1d") {\n      if (detectBuiltinAwbStep(rgb)) {',
         '    if (this._bundle?.architecture === "temporal_conv1d") {\n      if (detectAwbStep(rgb)) {')
RETURN = "      return {\n        bpm: out.bpm,\n"
VETO = ("      if (out.bpm != null && auditVeto(background, out.bpm)) {\n"
        "        return { bpm: null, trace: [], snrDb: out.snrDb, reason: \"lighting\", model: this.activeName };\n"
        "      }\n")
# The rule of the built-in path (model_runtime.mjs:1515-1533 and 1546-1554) for a trace of the frame margins.
VETO_RULE = """
function auditVeto(background, bpm) {
  if (!background || background.length !== WINDOW_SAMPLES || !(std1d(background) > 0.1)) return false;
  const p = powerSpectrum1800(background, HANN_600);
  let peak = 30, total = 0, rival = 0;
  for (let k = 30; k <= 210; k++) { total += p[k]; if (p[k] > p[peak]) peak = k; }
  for (let k = 30; k <= 210; k++) if (Math.abs(k - peak) > 10 && p[k] > rival) rival = p[k];
  return p[peak] > 0 && p[peak] >= 1.6 * rival && p[peak] >= 0.09 * total && Math.abs(peak - bpm) <= 5;
}
"""


def git_blob(name):
    out = subprocess.run(["git", "-C", str(ROOT), "cat-file", "blob", name], capture_output=True)
    return out.stdout.decode() if out.returncode == 0 else None


@functools.lru_cache(None)
def runtime_source():
    """The runtime under test: a chosen file, else the one in this checkout, else the reviewed one."""
    for path in (os.environ.get("BROWSER_V1_RUNTIME"), ROOT / "webapp" / "public" / "model_runtime.mjs"):
        if path and Path(path).exists():
            return Path(path).read_text()
    return git_blob(RUNTIME_BLOB)


def blob_id(text):
    data = text.encode()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def swap(text, old, new):
    if text.count(old) != 1:
        raise ValueError("Expression not found exactly once: " + old)
    return text.replace(old, new)


def repaired(text, veto):
    """RC1, or RC2 with the veto. A runtime that was changed since the review keeps what no longer applies."""
    text = text.replace(*GUARD)
    return (text.replace(RETURN, VETO + RETURN) if veto else text) + VETO_RULE


SHARED = r"""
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
    if (!x) return new Float32Array(600); // not finite, never compared
  }
  return x;
}
function windows(data, i) {
  const rgb = new Array(600);
  for (let t = 0, o = i * 5400; t < 600; t++, o += 9)
    rgb[t] = [[data[o], data[o + 1], data[o + 2]], [data[o + 3], data[o + 4], data[o + 5]], [data[o + 6], data[o + 7], data[o + 8]]];
  return rgb;
}
"""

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
const m = mod.shipped, builtin = new m.ModelRuntime(), now = new mod.main.ModelRuntime();
const { layers, tensors } = await m.parseWeightBundle(job.manifest, buffer);
let fallbacks = 0;
if (job.trap) for (const r of Object.values(rt)) r._estimateBuiltinPosChrom = () => { fallbacks++; return { bpm: 999 }; };

//SHARED
const read = (path) => { const b = readFileSync(path); return new Float64Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)); };
const say = (r) => [r.bpm ?? 0, r.reason ?? ""];

function run(q) {
  const data = read(q.path), out = { shipped: [], strict: [], weak: [], net: [], builtin: [], now: [], veto: [], full: [], traceGap: 0 };
  const waves = q.wave ? new Float32Array(q.n * 600) : null;
  for (let i = 0; i < q.n; i++) {
    const rgb = windows(data, i), wall = data.slice(q.n * 5400 + i * 600, q.n * 5400 + (i + 1) * 600);
    out.shipped.push(say(rt.shipped.estimate(rgb, wall)));
    out.strict.push(m.detectAwbStep(rgb) ? 1 : 0);
    out.weak.push(m.detectBuiltinAwbStep(rgb) ? 1 : 0);
    const g = m.runTemporalConv1DGraph(rgb, layers, tensors);
    out.net.push(say(g));
    out.builtin.push(say(builtin.estimate(rgb, wall)));
    out.now.push(say(now.estimate(rgb, wall)));
    out.veto.push(g.bpm != null && mod.rc2.auditVeto(wall, g.bpm) ? 1 : 0);
    if (q.full) out.full.push(["rc1", "rc2"].map((k) => say(rt[k].estimate(rgb, wall))));
    if (waves) {
      const w = rawWave(rgb);
      waves.set(w, i * 600);
      if (g.trace?.length) {
        const mean = w.reduce((a, b) => a + b, 0) / 600, sd = Math.sqrt(w.reduce((a, b) => a + (b - mean) ** 2, 0) / 600);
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
};
function broken(q) {
  const data = read(q.path), out = {};
  for (const [name, make] of Object.entries(BROKEN)) {
    out[name] = { readings: 0, errors: 0, reasons: {} };
    for (let i = 0; i < q.n; i++) for (const r of [rt.shipped, rt.rc1, rt.rc2, builtin, now]) {
      try {
        const a = r.estimate(make(windows(data, i), i), new Float64Array(600));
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
  return { "one bit changed": await tryLoad(job.manifest, flipped), "cut off": await tryLoad(job.manifest, buffer.slice(0, 7000)),
    "no file": await tryLoad(job.manifest, null), "NaN weight, no hash in manifest": await tryLoad(unhashed, nan) };
}
function clock(q) {
  const rgb = windows(read(q.path), 0), times = [];
  for (let i = 0; i < 50; i++) rt.rc1.estimate(rgb);
  for (let i = 0; i < 200; i++) { const a = process.cpuUsage(); rt.rc1.estimate(rgb); const b = process.cpuUsage(a); times.push((b.user + b.system) / 1000); }
  times.sort((a, b) => a - b);
  return { median: times[100], p95: times[190] };
}
const commands = { run, broken, bundles, clock, rss: () => process.resourceUsage().maxRSS, fallbacks: () => fallbacks };
for await (const line of createInterface({ input: process.stdin })) {
  const q = JSON.parse(line);
  console.log(JSON.stringify(await commands[q.cmd](q)));
}
"""


class Browser:
    """The runtime in one Node process without background threads. Python waits while it works."""

    def __init__(self, raw=None, trap=False):
        source = runtime_source()
        TMP.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="bv1a-", dir=TMP))
        weights = self.dir / "weights.bin"
        weights.write_bytes(WEIGHTS.read_bytes() if raw is None else raw)
        manifest = read_manifest()
        manifest["weights_sha256"] = hashlib.sha256(weights.read_bytes()).hexdigest()
        (self.dir / "harness.mjs").write_text(HARNESS.replace("//SHARED", SHARED))
        (self.dir / "job.json").write_text(json.dumps(dict(
            sources=dict(shipped=source, main=git_blob(MAIN_BLOB) or source, rc1=repaired(source, False), rc2=repaired(source, True) + "\nexport { auditVeto };\n"), manifest=manifest,
            weights=str(weights), trap=trap)))
        self.node = subprocess.Popen(
            ["node", "--single-threaded", "--max-old-space-size=64", "--max-semi-space-size=2", str(self.dir / "harness.mjs"), str(self.dir / "job.json")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=self.dir)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.node.stdin.close()
        self.node.wait(20)
        self.node.stdout.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def ask(self, cmd, rgb=None, wall=None, **more):
        if rgb is not None:
            wall = np.full((len(rgb), 600), 120.0) if wall is None else wall
            with open(self.dir / "windows.f64", "wb") as f:
                f.write(np.ascontiguousarray(rgb, "<f8").tobytes())
                f.write(np.ascontiguousarray(wall, "<f8").tobytes())
            more.update(path=str(self.dir / "windows.f64"), n=len(rgb))
        self.node.stdin.write(json.dumps(dict(cmd=cmd, **more)) + "\n")
        self.node.stdin.flush()
        line = self.node.stdout.readline()
        if not line:
            raise RuntimeError("Node stopped")
        return json.loads(line)


# Added after the lock, without weight in the verdict: now is the built-in estimator on main since 19f8449. rc3 is rc1 whose reading must
# lie within 5 BPM of the strongest rate in the untrained POS wave. pos is that wave alone, under the network's guard and decision rule.
PATHS = ("reference", "shipped", "rc1", "rc2", "builtin", "now", "network", "rc3", "pos")


def collect(stream, browser, net, chunk=20, full=False, wave=False):
    """Every path on the same windows. Items carry x, optionally wall, a true BPM or None, and notes that are kept."""
    rows, gaps, batch = [], dict(wave=0.0, trace=0.0, net=0, guard=0, full=0), []

    def flush():
        rgb = np.stack([b.pop("x") for b in batch])
        wall = np.stack([np.full(600, 120.0) if w is None else w for w in (b.pop("wall", None) for b in batch)])
        target = str(browser.dir / "waves.f32") if wave else None
        js = browser.ask("run", rgb, wall, full=full, wave=target)
        finite = np.isfinite(rgb).all((1, 2, 3))
        waves = net.forward(np.where(np.isfinite(rgb), rgb, 1.0))
        bpm = head(waves)[0]
        plain, _, peak = head([np.mean([pos(x[:, r]) for r in range(3)], 0) for x in np.where(np.isfinite(rgb), rgb, 1.0)])
        if wave:
            theirs = np.fromfile(target, "<f4").reshape(-1, 600)
            gaps["wave"] = max(gaps["wave"], float(np.abs(theirs - waves)[finite].max(initial=0)))
            gaps["trace"] = max(gaps["trace"], js["traceGap"])
        for i, notes in enumerate(batch):
            guard, strict, veto = bool(detect_awb_step(rgb[i])), js["strict"][i], js["veto"][i]
            n = js["net"][i][0]
            row = dict(notes, strict=strict, weak=js["weak"][i], veto=veto, network=n, why=js["net"][i][1],
                       reference=0 if guard or not finite[i] else int(bpm[i]), shipped=js["shipped"][i][0], shipped_why=js["shipped"][i][1],
                       rc1=0 if strict else n, rc2=0 if strict or veto else n, rc3=0 if strict or abs(peak[i] - n) > 5 else n,
                       pos=0 if strict else int(plain[i]),
                       builtin=js["builtin"][i][0], builtin_why=js["builtin"][i][1], now=js["now"][i][0])
            gaps["net"] += int(finite[i] and n != bpm[i])
            gaps["guard"] += int(guard != bool(strict))
            if full:
                gaps["full"] += int([f[0] for f in js["full"][i]] != [row["rc1"], row["rc2"]])
            rows.append(row)
        batch.clear()

    for item in stream:
        batch.append(item)
        if len(batch) == chunk:
            flush()
    if batch:
        flush()
    return rows, gaps


def interval(k, n, level=0.95):
    """Clopper-Pearson interval by bisection."""
    logs = np.concatenate([[0.0], np.cumsum(np.log(np.arange(1, n + 1)))])

    def tail(p, upto):
        i = np.arange(upto + 1)
        return float(np.exp(logs[n] - logs[i] - logs[n - i] + i * math.log(p) + (n - i) * math.log1p(-p)).sum())

    def solve(f):
        lo, hi = 1e-12, 1 - 1e-12
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) else (lo, mid)
        return (lo + hi) / 2
    a = (1 - level) / 2
    return (0.0 if k == 0 else solve(lambda p: 1 - tail(p, k - 1) < a), 1.0 if k == n else solve(lambda p: tail(p, k) > a))


def score(rows, path):
    """Readings, right (within 5 BPM), wrong, beyond 10 and mean error of one path."""
    n = len(rows)
    said = [r for r in rows if r[path]]
    err = [abs(r[path] - r["truth"]) for r in said if r["truth"] is not None]
    wrong = sum(r["truth"] is None or abs(r[path] - r["truth"]) > 5 for r in said)
    lo, hi = interval(wrong, n) if n else (0, 1)
    return dict(n=n, readings=len(said), right=sum(e <= 5 for e in err), wrong=wrong, over10=sum(e > 10 for e in err),
                mae=round(float(np.mean(err)), 3) if err else None, w=round(100 * wrong / max(n, 1), 2),
                w95=[round(100 * lo, 2), round(100 * hi, 2)])


def table(rows, paths=PATHS, by=None):
    cells = {None: rows}
    if by:
        cells = {}
        for r in rows:
            cells.setdefault(by(r), []).append(r)
    return {str(c): {p: score(v, p) for p in paths} for c, v in cells.items()}


# ---------- Windows of the auditor ----------

def rng_for(probe, cell, seed):
    digest = hashlib.sha256(f"browser-v1-audit:{probe}:{cell}:{seed}".encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "little"))


def slow(rng):
    w = sum(a * np.sin(TAU * rng.uniform(.05, .30) * T + rng.uniform(0, TAU)) for a in (.65, .35))
    return w / w.std()


def face(rng, dark=False, pulse=(.0045, .0085), bpm=None, ramp=0.0, noise=(.10, .25), drift=(.003, .012)):
    """Noise-free colour of three regions, the noise level and the rate over time. Blood absorbs, so light falls as it rises."""
    r = rng.uniform(58, 96) if dark else rng.uniform(135, 200)
    g = r * (rng.uniform(.66, .78) if dark else rng.uniform(.68, .80))
    b = g * (rng.uniform(.70, .85) if dark else rng.uniform(.72, .86))
    base = np.array([r, g, b]) * rng.uniform(.93, 1.07, (3, 1))
    rel = 1 + rng.uniform(*drift) * slow(rng)[:, None, None]
    rel = rel + np.stack([rng.uniform(.001, .004) * slow(rng) for _ in range(3)], 1)[:, :, None]
    rate = None
    if pulse:
        bpm = rng.uniform(58, 150) if bpm is None else bpm
        rate = bpm + ramp * T + np.sin(TAU * .10 * T + rng.uniform(0, TAU)) + .5 * np.sin(TAU * .25 * T + rng.uniform(0, TAU))
        phase = TAU * np.cumsum(rate) / 1800 + rng.uniform(0, TAU)
        w = np.sin(phase) + rng.uniform(.15, .40) * np.sin(2 * phase + rng.uniform(-.6, .6))
        w = (w - w.mean()) / w.std()  # blood volume, which rises fast and falls slowly
        rel = rel - rng.uniform(*pulse) * w[:, None, None] * np.array([.33, .77, .53]) * rng.uniform(.85, 1.15, 3)
    return base * rel, rng.uniform(*noise), rate


def film(rng, level, sigma):
    return np.clip(level + rng.normal(0, sigma, (600, 3, 3)), 1, 254)


ROOM = {"3000K": (1, .46, .15), "4000K": (1, .62, .38), "5000K": (1, .78, .62), "6500K": (1, 1, 1)}
SCREEN = {"white": (1, 1, 1), "blue": (.10, .25, 1), "accent": (1, .060, .089), "green": (.15, 1, .20)}


def tint(screen, room):
    t = np.array(SCREEN[screen]) / np.array(ROOM[room])
    return t / t.max()


def flicker(rng, colour, strength=(.003, .03), avoid=None, beat=False):
    """Light of a pulsing screen on three regions and on the wall behind, both as factors over time."""
    f = rng.uniform(60, 150)
    while avoid is not None and min(abs(f - k * avoid) for k in (.5, 1, 2)) < 20:
        f = rng.uniform(60, 150)
    if beat:  # the dashboard's own keyframes: up in the first tenth of a beat, down until half of it
        u = (f / 60 * T + rng.uniform()) % 1
        w = np.where(u < .1, u / .1, np.where(u < .5, (.5 - u) / .4, 0))
        w = w * w * (3 - 2 * w)
    else:
        phase = TAU * f / 60 * T + rng.uniform(0, TAU)
        w = np.sin(phase) + rng.uniform(0, .3) * np.sin(2 * phase + rng.uniform(0, TAU))
    w = w - w.mean()
    w = w / np.abs(w).max()
    m = math.exp(rng.uniform(math.log(strength[0]), math.log(strength[1])))
    lit = 1 + m * w[:, None, None] * rng.uniform(.6, 1, (3, 1)) * colour
    wall = rng.uniform(60, 180) * (1 + m * rng.uniform(.05, .5) * colour[1] * w) + rng.normal(0, rng.uniform(.04, .10), 600)
    return lit, wall, f


def people(group):
    """Cached windows of the public CC BY clips. Group, file key, window number, label and colours."""
    for pid in group:
        for step in ("before", "after"):
            with np.load(PEOPLE / f"{pid}_{step}.npz", allow_pickle=False) as d:
                for i, (x, bpm) in enumerate(zip(d["rgb"].astype(np.float64), d["bpm"])):
                    yield f"{pid}:{step}", i, float(bpm), x


def shared_noise(rng, cell):
    pad = 200
    raw = lambda *shape: rng.standard_normal((600 + 2 * pad,) + shape)

    def shape(x):
        if cell == "ar2":
            r, f = radius, centre
            a1, a2, y = 2 * r * math.cos(TAU * f / 1800), -r * r, np.zeros_like(x)
            for t in range(2, len(x)):
                y[t] = a1 * y[t - 1] + a2 * y[t - 2] + x[t]
        else:
            y = np.apply_along_axis(lambda v: np.convolve(v, kernel, "same"), 0, x)
        y = y[pad:-pad]
        return y / y.std(0)
    if cell == "ar2":
        radius, centre = rng.uniform(.96, .98), rng.uniform(60, 150)
    elif cell == "gaussian":
        s = rng.uniform(2, 5)
        kernel = np.exp(-.5 * (np.arange(-25, 26) / s) ** 2)
    else:
        kernel = np.ones({"short": (5, 7), "long": (13, 17), "quiet": (9,), "common": (9,)}[cell][int(rng.integers(2)) if cell in ("short", "long") else 0])
    part = 1.0 if cell == "common" else rng.uniform(.2, .8)
    mix = part * shape(raw(3))[:, None, :] + (1 - part) * shape(raw(3, 3))
    lo, hi = (.01, .15) if cell == "quiet" else (.2, 1.5)
    level, _, _ = face(rng, dark=rng.random() < .25, pulse=None, drift=(0, 0))
    still = np.broadcast_to(level.mean(0), (600, 3, 3))
    return film(rng, still + mix / mix.std(0) * math.exp(rng.uniform(math.log(lo), math.log(hi))), rng.uniform(.02, .10))


# ---------- Rows of the plan ----------

def script(name):
    return (HERE / name).read_text()


def constants(name):
    """Top-level literal assignments of a reviewed script, read without running it."""
    found = {}
    for node in ast.parse(script(name)).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            try:
                found[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return found


def function(name, of, scope):
    """One function of a reviewed script, compiled without importing the script."""
    node = next(n for n in ast.parse(script(of)).body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module([ast.parse("from __future__ import annotations").body[0], node], []), of, "exec"), scope)
    return scope[name]


def row_L1(browser, net):
    train, evaluate, extract = (constants(f"{n}.py") for n in ("train_browser_v1", "evaluate_browser_v1", "extract_mcd_green"))
    listed = [tuple(d["train_patient_ids"]) for d in read_manifest()["provenance"]["datasets"] if "train_patient_ids" in d]
    files = sorted(p.name for p in PEOPLE.iterdir())
    inside = {}
    for name in files:
        with np.load(PEOPLE / name, allow_pickle=False) as d:
            inside[name] = (int(d["pid"]), int(len(d["rgb"])))
    return dict(
        lists_agree=train["TRAIN_PIDS"] == extract["TRAIN_PIDS"] == TRAIN and set(listed) <= {TRAIN} and evaluate["EVAL_PIDS"] == extract["EVAL_PIDS"] == HELD_OUT,
        disjoint=not set(TRAIN) & set(HELD_OUT), files=len(files),
        only_expected_files=files == sorted(f"{p}_{s}.npz" for p in TRAIN + HELD_OUT for s in ("before", "after")),
        stored_ids_match=all(int(n.split("_")[0]) == v[0] for n, v in inside.items()),
        windows_train=sum(v[1] for n, v in inside.items() if v[0] in TRAIN), windows_held_out=sum(v[1] for v in inside.values() if v[0] in HELD_OUT),
        other_cached_folders=sorted(p.name for p in PEOPLE.parents[1].iterdir()))


def row_L2(browser, net):
    """File names only. Needs the public index of the pinned revision in the scratch folder, see AUDIT_REPORT.md."""
    index = json.loads((OUT / "mcd-index.json").read_text())
    ids = sorted(m[1] for f in index["siblings"] if (m := re.fullmatch(r"video/([0-9]+)_FullHDwebcam_after\.avi", f["rfilename"])))
    rank = {int(k): i + 1 for i, k in enumerate(ids)}
    main = OUT / "mcd-main.json"
    return dict(revision=index["sha"], people=len(ids), rank_64_is_2110=ids[63] == "2110",
                train_ranks=[rank[p] for p in TRAIN], held_out_ranks=[rank[p] for p in HELD_OUT],
                lowest=min(rank[p] for p in TRAIN + HELD_OUT), all_above_64=min(rank[p] for p in TRAIN + HELD_OUT) > 64,
                people_in_id_range=sum(3220 <= int(k) <= 3406 for k in ids), main_is_same_revision=json.loads(main.read_text())["sha"] == index["sha"] if main.exists() else None)


def row_L3(browser, net):
    a, b = (np.stack([x for *_, x in people(g)]).reshape(-1, 600, 9).transpose(2, 0, 1) for g in (TRAIN, HELD_OUT))
    unit = lambda v: (v - v.mean(2, keepdims=True)) / np.linalg.norm(v - v.mean(2, keepdims=True), axis=2, keepdims=True)
    cross = np.abs(unit(a) @ unit(b).transpose(0, 2, 1))
    same = sum(np.array_equal(x, y) for x in a.transpose(1, 0, 2) for y in b.transpose(1, 0, 2))
    keep = "^(" + "|".join(map(str, TRAIN + HELD_OUT)) + "),"
    meta = SCRATCH / "cache" / "mcd_meta" / "db.csv"
    lines = subprocess.run(["grep", "-E", keep, str(meta)], capture_output=True, text=True).stdout.splitlines()
    with open(meta) as f:
        names = next(csv.reader([f.readline()]))
    traits = {}
    for r in csv.DictReader(lines, names):
        traits[r["patient_id"]] = tuple(r[k] for k in ("age", "sex", "height", "weight"))
    return dict(pairs=int(cross[0].size), identical=int(same), highest_correlation=round(float(cross.max()), 4),
                people_with_traits=len(traits), two_people_share_all_traits=len(set(traits.values())) < len(traits),
                metadata_has_skin_tone=any(re.search("skin|fitz|tone|race|ethnic", n, re.I) for n in names))


def row_L4(browser, net):
    used = set()

    class Sample:
        def __init__(self, scenario, seed):
            used.add((scenario, seed))
            self.rgb, self.true_bpm, self.clean_wave = None, 0.0, None
    source = script("train_browser_v1.py")
    weights = np.array(ast.literal_eval(re.search(r"NEG_TRAIN_WEIGHTS = np\.array\((\[.*?\])", source, re.S)[1]))
    scope = dict(np=np, POSITIVE_SCENARIOS=sim.POSITIVE_SCENARIOS, ALL_NEGATIVES=sim.ALL_NEGATIVES, NEG_TRAIN_WEIGHTS=weights / weights.sum(),
                 generate_scenario=Sample, preprocess_rgb_to_f32=lambda rgb: np.zeros(1, np.float32))
    fill = function("fill_synthetic_pool", "train_browser_v1.py", scope)
    starts = [1001] + [1001 + e for e in (16, 31, 46, 61)]
    declared = "seed=1001," in source and "seed=1001 + epoch" in source and "epoch in (16, 31, 46, 61)" in source and "n_syn_pos = 1000" in source and "n_syn_neg = 1400" in source
    for s0 in starts:
        fill(np.zeros((2400, 1), np.float32), np.zeros(2400, bool), np.zeros(2400), np.zeros((2400, 1)), np.zeros(2400, bool), 1000, 1400, s0)
    seeds = [s for _, s in used]
    blocks = dict(development=range(18000, 18025), lock1=range(21000, 21100), parity1=range(22000, 22032), lock2=range(31000, 31100),
                  parity2=range(32000, 32032), audit=range(91000, 93000))
    words = r"\b(FIT|pilot|replay\d*|reserved|holdouts?|PURE|VIPL|MMPD|COHFACE|BP4D|RLAP|SCAMPS|UBFC|NIRP|PhysFormer|RhythmFormer|safetensors|torch\.load|\.pth?)\b"
    hits = {}
    for name in ("train_browser_v1.py", "evaluate_browser_v1.py", "extract_mcd_green.py", "model_py.py", "physics_sim.py", "test_browser_v1.py", "verify_browser_v1.mjs"):
        body = script(name)
        if name.endswith(".py"):  # docstrings and comments state what is excluded, so only code counts
            tree = ast.parse(body)
            for n in ast.walk(tree):
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(n):
                    n.body = n.body[1:] or [ast.Pass()]
            body = ast.unparse(tree)
        hits[name] = sorted({m[0] for m in re.finditer(words, body)})
        hits[name + " paths"] = sorted(set(re.findall(r"""["'](/Volumes/[^"']+|https?://[^"']+)["']""", body)))
    return dict(schedule_as_declared=declared, draws=5 * 2400, distinct=len(used), lowest=min(seeds), highest=max(seeds),
                overlap={k: len(set(seeds) & set(v)) for k, v in blocks.items()}, words={k: v for k, v in hits.items() if v and "paths" not in k},
                paths={k: v for k, v in hits.items() if v and "paths" in k})


def row_L5(browser, net):
    m = read_manifest()
    spans = sorted((t["byteOffset"], t["byteOffset"] + t["byteLength"]) for t in m["tensors"].values())
    w = np.concatenate([v.ravel() for v in net.w.values()])
    rng = np.random.default_rng(5)
    x = net.normalise(np.stack([sim.generate_scenario("pos_clean", 91000).rgb]))
    y, touched = net.stack(x), []
    for t0 in (0, 100, 300, 599):
        z = x.copy()
        z[:, :, t0] += rng.normal(0, .05, (1, 9)).astype(np.float32)
        moved = np.flatnonzero(net.stack(z)[0] != y[0])
        touched.append([t0, int(moved.min()), int(moved.max())])
    return dict(sha=hashlib.sha256(net.raw).hexdigest() == WEIGHTS_SHA == m["weights_sha256"], bytes=len(net.raw), tensors=len(spans),
                no_gap_or_overlap=spans[0][0] == 0 and spans[-1][1] == len(net.raw) and all(a[1] == b[0] for a, b in zip(spans, spans[1:])),
                values=int(w.size), finite=bool(np.isfinite(w).all()), largest=round(float(np.abs(w).max()), 3), values_from_42_to_180=int(((np.abs(w) >= 42) & (np.abs(w) <= 180)).sum()),
                bias=any("bias" in l for l in m["layers"]), layer_types=sorted({l["type"] for l in m["layers"]}), manifest_keys=sorted(m),
                layer_keys=sorted({k for l in m["layers"] for k in l}), reach=touched, within_64=all(a - 64 <= lo and hi <= a + 64 for a, lo, hi in touched))


def row_L6(browser, net):
    errors, amps, right, false = [], [], 0, 0
    for seed in range(18000, 18025):
        for sc in sim.POSITIVE_SCENARIOS + sim.ALL_NEGATIVES:
            t = sim.generate_scenario(sc, seed)
            if detect_awb_step(t.rgb):
                continue
            wave = net.forward(t.rgb[None])
            bpm = int(head(wave)[0][0])
            if bpm and t.has_pulse:
                errors.append(abs(bpm - t.true_bpm))
                amps.append(float(np.std(wave[0].astype(np.float64))))
                right += errors[-1] <= 5
            elif bpm:
                false += 1
    mine = dict(w5_rate=right / 150, pos_acc_rate=len(errors) / 150, mae=float(np.mean(errors)), med_pos_amp=round(float(np.median(amps)), 5), neg_fa_count=false)
    theirs = read_manifest()["provenance"]["best_dev_metrics"]
    return dict(mine=mine, recorded={k: theirs[k] for k in mine}, equal=all(abs(mine[k] - theirs[k]) < 1e-12 for k in mine))


def clear_pulses(n, probe="clear"):
    for seed in range(n):
        rng = rng_for(probe, "", seed)
        level, sigma, rate = face(rng, bpm=rng.uniform(80, 148))
        yield dict(cell="clear", truth=float(rate.mean()), x=film(rng, level, sigma))


def row_L7(browser, net):
    zero = bytes(len(net.raw))
    with Browser(raw=zero) as empty:
        rows, _ = collect(clear_pulses(200), empty, Net(zero), full=True)
    real, _ = collect(clear_pulses(200), browser, net)
    with Browser(trap=True) as trapped:
        items = (dict(cell=sc, truth=None, x=sim.generate_scenario(sc, seed).rgb) for sc in sim.ALL_SCENARIOS + ("pos_clean",) for seed in range(92000, 92025))
        calls, gaps = collect(items, trapped, net, full=True)
        fallbacks = trapped.ask("fallbacks")
    return dict(zero_weights={p: sum(r[p] > 0 for r in rows) for p in PATHS}, real_weights={p: sum(r[p] > 0 for r in real) for p in PATHS},
                trapped_windows=len(calls), fallback_calls=fallbacks, decisions_differ=gaps["full"])


def slowed(x, speed):
    at = np.arange(600) * speed
    return np.stack([np.interp(at, np.arange(600), c) for c in x.reshape(600, 9).T], 1).reshape(600, 3, 3)


def row_L8(browser, net):
    out = {}
    real = lambda group: (dict(cell=k, truth=b, x=x) for k, _, b, x in people(group))
    for name, items, limit in (("simulated", lambda: clear_pulses(200, "L8"), 3), ("training people", lambda: real(TRAIN), 4),
                               ("held-out people", lambda: real(HELD_OUT), 4)):
        plain, _ = collect(items(), browser, net)
        for speed in (.9, .8):
            slow_rows, _ = collect((dict(i, x=slowed(i["x"], speed)) for i in items()), browser, net)
            pairs = [(a["reference"], b["reference"]) for a, b in zip(plain, slow_rows) if a["reference"] and b["reference"]]
            out[f"{name}, speed {speed}"] = dict(pairs=len(pairs), scaled=sum(abs(b - speed * a) <= limit for a, b in pairs),
                                                 unchanged=sum(abs(b - a) <= limit for a, b in pairs), limit=limit)
    return out


def real_rows(browser, net, group=HELD_OUT):
    return collect((dict(cell=k, truth=b, x=x) for k, _, b, x in people(group)), browser, net)[0]


def row_L9(browser, net):
    rows = [r for r in real_rows(browser, net) if r["reference"]]
    truth, said = np.array([r["truth"] for r in rows]), np.array([r["reference"] for r in rows], float)
    guess = float(np.median([b for _, _, b, _ in people(TRAIN)]))
    rng = np.random.default_rng(9)
    draws = np.array([np.abs(rng.permutation(said) - truth).mean() for _ in range(10000)])
    mine = float(np.abs(said - truth).mean())
    return dict(windows=len(rows), model_mae=round(mine, 3), fixed_guess=guess, fixed_guess_mae=round(float(np.abs(guess - truth).mean()), 3),
                best_possible_guess_mae=round(float(np.abs(np.median(truth) - truth).mean()), 3),
                shuffled_at_least_as_good=float((draws <= mine).mean()), shuffled_mae=round(float(draws.mean()), 3), label_range=[float(truth.min()), float(truth.max())])


def row_L10(browser, net):
    a, b = real_rows(browser, net, TRAIN), real_rows(browser, net)
    return {n: dict({p: score(r, p) for p in ("reference", "shipped", "builtin", "now", "network")}, guard_stops=sum(x["strict"] for x in r))
            for n, r in (("training people", a), ("held-out people", b))}


def trials(scenarios, seeds):
    for sc in scenarios:
        for seed in seeds:
            t = sim.generate_scenario(sc, seed)
            yield dict(cell=sc, truth=t.true_bpm, x=t.rgb)


GROUPS = dict(legacy=sim.LEGACY_NEGATIVES, smoothed=sim.SMOOTHED_SHARED_NEGATIVES, shuffled=sim.SHUFFLED_ADVERSARIAL_NEGATIVES)


def row_R1(browser, net):
    recorded = json.loads((HERE / "results.json").read_text())
    rows, gaps = collect(trials(sim.ALL_SCENARIOS, range(31000, 31100)), browser, net)
    mine = table(rows, ("reference", "shipped", "network"), by=lambda r: r["cell"])
    differs = {}
    for sc, r in recorded["scenarios"].items():
        got = mine[sc]["reference"]
        want = (r["model_accepted"], r["model_within_5"] if r["has_pulse"] else 0, r["model_mae"])
        if (got["readings"], got["right"], got["mae"]) != want:
            differs[sc] = [want, (got["readings"], got["right"], got["mae"])]
    quiet = 0
    for sc in ("neg_smix30", "neg_smix50", "neg_smix60", "neg_ar2_narrow_noise", "neg_illum_shared_band"):
        for seed in range(31000, 31100):
            quiet += int(head(net.stack(net.normalise(sim.generate_scenario(sc, seed).rgb[None]) * np.float32(.35)))[0][0] > 0)
    negatives = [r for r in rows if r["truth"] is None]
    return dict(scenarios=len(recorded["scenarios"]), differs=differs, low_amplitude=f"{quiet}/500", gaps=gaps,
                negatives={p: sum(r[p] > 0 for r in negatives) for p in PATHS},
                reached_network={g: sum(not r["strict"] for r in negatives if r["cell"] in s) for g, s in GROUPS.items()})


def fresh_mix():
    yield from trials(sim.ALL_SCENARIOS, range(92000, 92100))
    for seed in range(92000, 92100):
        yield dict(cell="awb step", truth=None, x=sim.generate_awb_step_trial(seed))


def row_R2(browser, net):
    rows, gaps = collect(fresh_mix(), browser, net, full=True, wave=True)
    decided = sum(r["reference"] != r["rc1"] for r in rows)
    return dict(windows=len(rows), gaps=gaps, rc1_differs_from_reference=decided, shipped_differs_from_reference=sum(r["reference"] != r["shipped"] for r in rows),
                guards_differ=sum(r["strict"] != r["weak"] for r in rows), only_strict=sum(r["strict"] > r["weak"] for r in rows), only_shipped=sum(r["weak"] > r["strict"] for r in rows))


def row_R3(browser, net, start=91000, count=1000, scenarios=sim.ALL_NEGATIVES):
    rows, gaps = [], None
    for first in range(start, start + count, 100):
        part, g = collect(trials(scenarios, range(first, first + 100)), browser, net)
        rows += [dict({k: r[k] for k in PATHS}, cell=r["cell"], truth=None, strict=r["strict"], weak=r["weak"], block=first) for r in part]
        gaps = g if gaps is None else {k: max(gaps[k], v) if k in ("wave", "trace") else gaps[k] + v for k, v in g.items()}
    return dict(total=table(rows)["None"], groups={g: table([r for r in rows if r["cell"] in s])["None"] for g, s in GROUPS.items()},
                cells=table(rows, by=lambda r: r["cell"]), blocks={p: [sum(r[p] > 0 for r in rows if r["block"] == b) for b in range(start, start + count, 100)] for p in PATHS},
                reached_network={s: sum(not r["strict"] for r in rows if r["cell"] == s) for s in scenarios}, gaps=gaps)


def row_R5(browser, net):
    rows, _ = collect(trials(sim.POSITIVE_SCENARIOS, range(91000, 91200)), browser, net)
    awb, _ = collect((dict(cell="awb", truth=None, x=sim.generate_awb_step_trial(s)) for s in range(91000, 91200)), browser, net)
    nan, _ = collect((dict(cell="nan", truth=None, x=sim.generate_nan_inf_trial(s)) for s in range(91000, 91050)), browser, net)
    return dict(cells=table(rows, by=lambda r: r["cell"]), awb_readings={p: sum(r[p] > 0 for r in awb) for p in PATHS},
                nan_readings={p: sum(r[p] > 0 for r in nan) for p in PATHS},
                stopped_by_guard={sc: sum(r["strict"] for r in rows if r["cell"] == sc) for sc in sim.POSITIVE_SCENARIOS})


def shuffled(own=0):
    """The recorded shuffle of every held-out window, or fresh ones."""
    for key, i, _, x in people(HELD_OUT):
        for k in range(max(own, 1)):
            rng = rng_for("R6", f"{key}:{i}", k) if own else sim.make_rng(f"mcd_shuf:{key}", i)
            yield dict(cell=key.split(":")[0], truth=None, x=sim.block_shuffle_rgb(x, rng, min_block=8, max_block=20))


def row_R6(browser, net):
    real = real_rows(browser, net)
    old, _ = collect(shuffled(), browser, net)
    new, _ = collect(shuffled(20), browser, net)
    people_with_false = {p: len({r["cell"] for r in new if r[p]}) for p in PATHS}
    return dict(real=table(real)["None"], shuffled=table(old)["None"], fresh_shuffles=table(new)["None"], people_with_false_readings=people_with_false,
                guard=dict(real=sum(r["strict"] for r in real), shuffled=sum(r["strict"] for r in old), fresh=sum(r["strict"] for r in new), of=[len(real), len(old), len(new)]),
                within_5=dict(reference=list(interval(score(real, "reference")["right"], score(real, "reference")["readings"]))))


def row_R7(browser, net):
    x = next(clear_pulses(1))["x"]
    return dict(cpu_ms=browser.ask("clock", x[None]))


PARITY = ("pos_clean " * 3 + "pos_moderate_snr " * 2 + "pos_dark_skin_melanin " * 2 + "pos_vfr_h264_stressed " * 2 + "pos_high_common_starved "
          "pos_low_common_starved neg_flat neg_white_indep neg_white_mix50 neg_oob_36_39_186 neg_smix30 neg_smix50 neg_smix60 neg_illum_shared_band "
          "neg_ar2_narrow_noise neg_block_shuffle_pulse neg_phase_jump_bvp neg_periodic_illum neg_roi_phase_scrambled pos_clean pos_dark_skin_melanin "
          "pos_vfr_h264_stressed neg_smix50 neg_block_shuffle_pulse safety_awb safety_awb safety_nan").split()


def parity_cases():
    """The 32 recorded cases, rounded to six decimals as evaluate_browser_v1.py does."""
    for i, sc in enumerate(PARITY):
        make = dict(safety_awb=sim.generate_awb_step_trial, safety_nan=sim.generate_nan_inf_trial).get(sc, lambda s: sim.generate_scenario(sc, s).rgb)
        yield dict(cell=f"{i:02d} {sc}", truth=None, x=np.round(make(32000 + i), 6))


def row_S1(browser, net):
    rows, gaps = collect(parity_cases(), browser, net, full=True, wave=True)
    listed = re.findall(r'"((?:pos|neg|safety)_\w+)"', script("evaluate_browser_v1.py").split("base_scenarios = [")[1].split("]")[0])
    text = runtime_source()
    call = 1 + next(i for i, l in enumerate(text.splitlines(), 1) if '_bundle?.architecture === "temporal_conv1d"' in l)
    return dict(same_list=listed == PARITY, cases=len(rows), exported_guard_differs=sum(r["strict"] != bool(detect_awb_step(c["x"])) for r, c in zip(rows, parity_cases())),
                shipped_guard_differs=sum(r["strict"] != r["weak"] for r in rows), shipped_follows_the_other_guard=all((r["shipped_why"] == "awb_step") == bool(r["weak"]) for r in rows if r["cell"] != "31 safety_nan"),
                shipped_reading_differs=[r["cell"] for r in rows if r["shipped"] != r["reference"]], rc1_differs=sum(r["rc1"] != r["reference"] for r in rows),
                mismatches=[dict(case=r["cell"], guard=r["strict"], shipped_guard=r["weak"], reference=r["reference"], shipped=r["shipped"], shipped_reason=r["shipped_why"], network=r["why"] or r["network"]) for r in rows if r["strict"] != r["weak"]],
                line=call, source=text.splitlines()[call - 1].strip(), graph_reached=sum(not r["strict"] for r in rows), gaps=gaps)


def n1(arm, pulse=1.0):
    if arm in "ab":
        for screen in ("white", "blue"):
            for room in ROOM:
                for seed in range(90 if arm == "a" else 45):
                    rng = rng_for("N1" + arm, f"{screen}:{room}", seed)
                    level, sigma, rate = face(rng, pulse=(.0045 * pulse, .0085 * pulse) if arm == "b" else None)
                    truth = None if rate is None else float(rate.mean())
                    lit, wall, f = flicker(rng, tint(screen, room), avoid=truth)
                    yield dict(cell=f"{screen} {room}", truth=truth, seed=seed, x=film(rng, level * lit, sigma), wall=wall, light=f, strength=float(np.ptp(lit) / 2))
    elif arm == "c":
        for room in ("3000K", "4000K", "5000K"):
            for key, i, bpm, x in people(HELD_OUT):
                rng = rng_for("N1c", f"{room}:{key}", i)
                lit, wall, f = flicker(rng, tint("white", room), avoid=bpm)
                yield dict(cell=f"white {room}", truth=bpm, x=np.clip(x * lit, 1, 254), wall=wall, light=f, strength=float(np.ptp(lit) / 2))
    elif arm == "d":
        for screen in ("accent", "green"):
            for room in ROOM:
                for seed in range(45):
                    rng = rng_for("N1d", f"{screen}:{room}", seed)
                    level, sigma, _ = face(rng, pulse=None)
                    lit, wall, f = flicker(rng, tint(screen, room))
                    yield dict(cell=f"{screen} {room}", truth=None, x=film(rng, level * lit, sigma), wall=wall, light=f, strength=float(np.ptp(lit) / 2))
    else:
        for size in (0, .1, .2, .3, .5, .8):
            for seed in range(100):
                rng = rng_for("N1e", str(size), seed)
                level, sigma, _ = face(rng, pulse=None)
                turn = rng.uniform(0, TAU)
                colour = 1 + size * (math.cos(turn) * np.array([1, 0, -1]) / math.sqrt(2) + math.sin(turn) * np.array([1, -2, 1]) / math.sqrt(6))
                lit, wall, f = flicker(rng, colour / colour.max())
                yield dict(cell=f"tilt {size}", truth=None, x=film(rng, level * lit, sigma), wall=wall, light=f, strength=float(np.ptp(lit) / 2))
        for seed in range(100):
            rng = rng_for("N1e", "halo", seed)
            level, sigma, _ = face(rng, pulse=None)
            lit, wall, f = flicker(rng, tint("accent", list(ROOM)[seed % 4]), (.0003, .003), beat=True)
            yield dict(cell="own halo", truth=None, x=film(rng, level * lit, sigma), wall=wall, light=f, strength=float(np.ptp(lit) / 2))


def row_N1(browser, net):
    out = {}
    for arm in "abcde":
        rows, gaps = collect(n1(arm), browser, net)
        out[arm] = dict(total=table(rows)["None"] if arm != "e" else None, cells=table(rows, by=lambda r: r["cell"]), gaps=gaps,
                        reads_the_light={p: sum(r[p] > 0 and abs(r[p] - r["light"]) <= 5 for r in rows) for p in PATHS},
                        by_strength={f"{lo}-{hi}%": {p: f"{sum(r[p] > 0 for r in part)}/{len(part)}" for p in ("reference", "shipped", "rc2", "builtin", "now", "network")}
                                     for lo, hi in ((0, .3), (.3, .6), (.6, 1.2), (1.2, 3.1)) if (part := [r for r in rows if lo <= 100 * r["strength"] < hi])},
                        stopped=dict(guard=sum(r["strict"] for r in rows), veto=sum(r["veto"] and not r["strict"] for r in rows)))
        if arm == "c":
            base = real_rows(browser, net)
            out["c without light"] = table(base)["None"]
    return out


def row_N2(browser, net):
    def items():
        for ramp in (.5, 1., 1.5, 2.):
            for sign in (1, -1):
                for seed in range(100):
                    rng = rng_for("N2", str(ramp * sign), seed)
                    low, high = 58 - min(0, 20 * ramp * sign), 155 - max(0, 20 * ramp * sign)
                    level, sigma, rate = face(rng, bpm=rng.uniform(low, high), ramp=ramp * sign)
                    yield dict(cell=str(ramp), truth=float(rate.mean()), x=film(rng, level, sigma), end=float(rate[-1]))
    rows, gaps = collect(items(), browser, net)
    late = {c: {p: round(float(np.mean([abs(r[p] - r["end"]) for r in rows if r["cell"] == c and r[p]] or [np.nan])), 1) for p in ("reference", "builtin", "now")} for c in ("0.5", "1.0", "1.5", "2.0")}
    return dict(total=table(rows)["None"], cells=table(rows, by=lambda r: r["cell"]), distance_to_rate_now=late, gaps=gaps)


def row_N3(browser, net):
    base, seen = [], 0
    for item in clear_pulses(40, "N3"):
        row = collect([dict(item)], browser, net)[0][0]
        seen += 1
        if all(row[p] and abs(row[p] - row["truth"]) <= 5 for p in PATHS):
            base.append(item["x"])
        if len(base) == 10:
            break
    broken = browser.ask("broken", np.stack(base))

    def quiet():
        for name in ("glitch", "step", "1e-09", "1e-06", "0.0001", "0.001", "0.01", "0.03"):
            for seed in range(100):
                rng = rng_for("N3", name, seed)
                x = np.broadcast_to(face(rng, pulse=None)[0].mean(0), (600, 3, 3)).copy()
                at = int(rng.integers(20, 580))
                if name == "glitch":
                    x[at] += rng.uniform(1, 8, (3, 3))
                elif name == "step":
                    x[at:] += rng.uniform(.05, 1, (3, 3))
                else:
                    x += rng.normal(0, float(name), x.shape)
                yield dict(cell=name, truth=None, x=x)
    rows, gaps = collect(quiet(), browser, net)
    return dict(base_windows=len(base), cases=len(broken), readings={k: v["readings"] for k, v in broken.items() if v["readings"]},
                errors={k: v.get("message") for k, v in broken.items() if v["errors"]}, reasons={k: sorted(v["reasons"]) for k, v in broken.items()},
                near_constant=dict(total=table(rows)["None"], cells=table(rows, ("reference", "rc2", "shipped", "network", "builtin", "now"), by=lambda r: r["cell"])),
                bundles=browser.ask("bundles"), gaps=gaps)


def row_N4(browser, net):
    cells = {"D": (True, (.0011, .0019)), "D-low": (True, (.00048, .0010)), "L": (False, (.0011, .0019)), "D0": (True, None)}

    def items():
        for cell, (dark, pulse) in cells.items():
            for seed in range(200):
                rng = rng_for("N4", cell, seed)
                level, sigma, rate = face(rng, dark=dark, pulse=pulse, noise=(.08, .22))
                yield dict(cell=cell, truth=None if rate is None else float(rate.mean()), x=film(rng, level, sigma))
        for seed in range(200):
            rng = rng_for("N4", "authors", seed)
            x, bpm, _ = sim._synthesize_pulse_cube(rng, dark_skin=True, bvp_amp_range=(.0011, .0019), noise_sigma_range=(.08, .22),
                                                   global_drift_range=(.004, .014), roi_drift_range=(.001, .004))
            yield dict(cell="D, authors' generator", truth=bpm, x=x)
    rows, gaps = collect(items(), browser, net)
    return dict(cells=table(rows, by=lambda r: r["cell"]), gaps=gaps)


def row_N5(browser, net):
    names = ("short", "long", "gaussian", "ar2", "quiet", "common")
    rows, gaps = collect((dict(cell=c, truth=None, x=shared_noise(rng_for("N5", c, seed), c)) for c in names for seed in range(100)), browser, net)
    return dict(total=table(rows)["None"], cells=table(rows, by=lambda r: r["cell"]), reached_network={c: sum(not r["strict"] for r in rows if r["cell"] == c) for c in names}, gaps=gaps)


def row_N6(browser, net):
    def items():
        for seed in range(200):
            rng = rng_for("N6", "", seed)
            x, bpm, _ = sim._synthesize_pulse_cube(rng)
            at, gain = int(rng.integers(60, 540)), 1 + rng.uniform(.03, .06) * rng.choice([-1, 1])
            x[at:, :, 0] *= gain
            x[at:, :, 2] /= gain
            yield dict(cell="step", truth=bpm, x=np.clip(x, 5, 250))
    rows, gaps = collect(items(), browser, net)
    return dict(total=table(rows)["None"], stopped_by_guard=sum(r["strict"] for r in rows), gaps=gaps)


def row_A1(browser, net):
    """Added after the lock. Strength or colour? One heartbeat-shaped wave in four colours. Strength is RMS, averaged over the channels."""
    colours = {"blood": np.array([.33, .77, .53]), "grey light": np.ones(3), "white light in a 3000K room": tint("white", "3000K"), "blue light in a 5000K room": tint("blue", "5000K")}
    colours = {name: c / c.mean() for name, c in colours.items()}

    def items():
        for name, colour in colours.items():
            for rms in (.0005, .001, .002, .004, .008, .016, .032):
                for seed in range(60):
                    rng = rng_for("A1", str(rms), seed)  # the same face, wave and noise for every colour
                    level, sigma, _ = face(rng, pulse=None)
                    phase = TAU * rng.uniform(60, 150) / 60 * T + rng.uniform(0, TAU)
                    w = np.sin(phase) + rng.uniform(.15, .40) * np.sin(2 * phase + rng.uniform(-.6, .6))
                    lit = 1 - rms * ((w - w.mean()) / w.std())[:, None, None] * colour
                    yield dict(cell=f"{name}|{100 * rms:g}", truth=None, x=film(rng, level * lit, sigma))
    rows, gaps = collect(items(), browser, net)
    share = lambda c, p: round(100 * float(np.mean([r[p] > 0 for r in rows if r["cell"] == c])))
    return dict({p: {n: {c.split("|")[1]: share(c, p) for c in dict.fromkeys(r["cell"] for r in rows) if c.startswith(n)} for n in colours} for p in PATHS}, gaps=gaps)


def row_A2(browser, net):
    """Added after the lock. A still face without a pulse: slow drift and camera noise only. The authors' controls have no such case."""
    def items():
        for skin in ("light", "dark"):
            for seed in range(2000):
                rng = rng_for("A2", skin, seed)
                level, sigma, _ = face(rng, dark=skin == "dark", pulse=None, noise=(.08, .22))
                yield dict(cell=skin, truth=None, x=film(rng, level, sigma))
    rows, gaps = collect(items(), browser, net)
    return dict(total=table(rows)["None"], cells=table(rows, by=lambda r: r["cell"]), gaps=gaps)


def row_A4(browser, net):
    """Added after the lock, proposed by an independent critic. Arm b of N1 with weaker pulses."""
    out = {}
    for pulse in (1.0, .5, .25):
        rows, _ = collect(n1("b", pulse), browser, net)
        out[f"pulse x {pulse}"] = dict(table(rows)["None"], reads_the_light={p: sum(r[p] > 0 and abs(r[p] - r["light"]) <= 5 for r in rows) for p in PATHS})
    return out


def variant(*swaps):
    """The authors' simulator with single expressions exchanged."""
    text = script("physics_sim.py")
    for old, new in swaps:
        text = swap(text, old, new)
    module = type(sys)("variant_of_physics_sim")
    sys.modules[module.__name__] = module  # dataclasses look their module up
    exec(compile(text, "physics_sim.py", "exec"), module.__dict__)
    return module


def light_control(*changes):
    """The authors' periodic light control. Each change gives it one trait that all their pulses have. Constants are theirs."""
    strength, harmonic = "rel_amp = float(rng.uniform(0.008, 0.030))", "h2_ratio=float(rng.uniform(0.0, 0.2))"
    wave = "base[r, c] * (1.0 + rel_amp * r_scale * tint[c] * wave)"
    amplitude = strength.replace("0.008, 0.030", "0.001, 0.008") if "strength" in changes else strength
    if "drift" in changes:
        amplitude += "; apart = [_slow_drift(rng, GRID_T, 0.05, 0.28) * float(rng.uniform(0.001, 0.004)) for _ in range(3)]"
    level = "1.0 + apart[r]" if "drift" in changes else "1.0"
    return variant((strength, amplitude), (harmonic, harmonic.replace("0.0, 0.2", "0.15, 0.38") if "harmonic" in changes else harmonic),
                   (wave, wave.replace("1.0 +", level + (" -" if "sign" in changes else " +")))).generate_scenario


TRAITS = ((), ("drift",), ("strength",), ("sign",), ("harmonic",), ("strength", "drift"), ("strength", "drift", "sign"), ("strength", "drift", "sign", "harmonic"))


def row_A3(browser, net):
    """Added after the lock. What the network goes by, tested in the authors' own simulator."""
    out = {}
    for traits in TRAITS:
        make = light_control(*traits)
        rows, _ = collect((dict(cell="", truth=None, x=make("neg_periodic_illum", s).rgb) for s in range(91000, 91300)), browser, net)
        out["light, " + (" + ".join(traits) or "as recorded")] = {p: sum(r[p] > 0 for r in rows) for p in PATHS}
    for name in ("as recorded", "sign turned"):
        items = (sim.generate_scenario("pos_clean", s) for s in range(91000, 91300))
        rows, _ = collect((dict(cell="", truth=t.true_bpm, x=2 * t.rgb.mean(0) - t.rgb if name == "sign turned" else t.rgb) for t in items), browser, net)
        out["clear pulse, " + name] = {p: score(rows, p)["right"] for p in PATHS}
    return out


JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
JSC_HARNESS = """
import * as m from "./runtime.mjs";
const job = JSON.parse(readFile("job.json"));
const bytes = readFile("weights.bin", "binary");
const { layers, tensors } = await m.parseWeightBundle(job.manifest, bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength));
//SHARED
const raw = readFile("windows.f64", "binary");
const data = new Float64Array(raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength));
const out = { net: [], strict: [], waves: [] };
for (let i = 0; i < job.n; i++) {
  const rgb = windows(data, i);
  out.net.push(m.runTemporalConv1DGraph(rgb, layers, tensors).bpm ?? 0);
  out.strict.push(m.detectAwbStep(rgb) ? 1 : 0);
  out.waves.push(Array.from(rawWave(rgb)));
}
print(JSON.stringify(out));
"""


def row_R2_safari(browser, net):
    """The same functions in JavaScriptCore, the engine of Safari."""
    xs = [i["x"] for k, i in enumerate(fresh_mix()) if k % 31 == 0][:64]
    folder = browser.dir / "jsc"
    folder.mkdir()
    (folder / "runtime.mjs").write_text(runtime_source() + "\nexport { applyActivationFloat32 as activate };\n")
    (folder / "weights.bin").write_bytes(net.raw)
    (folder / "windows.f64").write_bytes(np.stack(xs).astype("<f8").tobytes())
    (folder / "job.json").write_text(json.dumps(dict(manifest=read_manifest(), n=len(xs))))
    (folder / "main.mjs").write_text(JSC_HARNESS.replace("//SHARED", SHARED))
    out = json.loads(subprocess.run([str(JSC), "-m", "main.mjs"], cwd=folder, capture_output=True, text=True, check=True, timeout=120).stdout)
    waves = net.forward(np.stack(xs))
    return dict(windows=len(xs), wave=float(np.abs(np.array(out["waves"]) - waves).max()), decisions_differ=int((np.array(out["net"]) != head(waves)[0]).sum()),
                guard_differs=sum(bool(a) != bool(detect_awb_step(x)) for a, x in zip(out["strict"], xs)), readings=int((np.array(out["net"]) > 0).sum()))


def torch_parity():
    """The authors' PyTorch path on 200 of the R2 windows. Run with an interpreter that has PyTorch, Node is not needed."""
    import torch
    torch.set_num_threads(1)
    from experiments.browser_v1 import model_py
    net, gap, differs, readings = Net(), 0.0, 0, 0
    with tempfile.TemporaryDirectory(dir=TMP) as folder:
        shutil.copy(MANIFEST, folder)
        (Path(folder) / "weights.bin").write_bytes(net.raw)
        model = model_py.load_browser_bundle(Path(folder) / "manifest.json")
    for k, item in enumerate(fresh_mix()):
        if k % 10 == 0:
            x = item["x"]
            wave = net.forward(x[None])
            with torch.no_grad():
                theirs = model(torch.from_numpy(model_py.preprocess_rgb_to_f32(x)[None])).numpy()
            gap = max(gap, float(np.abs(theirs - wave).max()))
            said = model_py.estimate_window_py(model, x)["bpm"] or 0
            readings += said > 0
            differs += said != (0 if detect_awb_step(x) else int(head(wave)[0][0]))
    broken = [np.full((600, 3, 3), v) for v in (0.0, 128.0, 255.0)] + [np.where(np.arange(5400).reshape(600, 3, 3) == 77, v, x) for v in (np.nan, np.inf, -np.inf)]
    return dict(torch=torch.__version__, numpy=np.__version__, wave=gap, windows=200, readings=readings, decisions_differ=differs,
                broken_readings=sum(model_py.estimate_window_py(model, x)["bpm"] is not None for x in broken),
                guard_source_equal=same_guard(), mb=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20))


def same_guard():
    """The guard in model_py.py is the one of macpulse/features.py, docstrings and annotations apart."""
    def body(path, name):
        node = next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.FunctionDef) and n.name == name)
        return [ast.dump(n) for n in node.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    return all(body(HERE / "model_py.py", n) == body(ROOT / "macpulse" / "features.py", n) for n in ("detect_awb_step", "_ramp_cancelled_step_3d", "_coherent_quorum_triggered"))


STUDY = {k[4:]: v for k, v in list(globals().items()) if k.startswith("row_")}


def main(names):
    OUT.mkdir(parents=True, exist_ok=True)
    net = Net()
    with Browser() as browser:
        for name in names or STUDY:
            t0 = time.process_time()
            result = STUDY[name](browser, net)
            (OUT / f"{name}.json").write_text(json.dumps(result, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n")
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20 + browser.ask("rss") / 2**10
            print(f"{name}: python {time.process_time() - t0:.1f} s CPU, python + node peak {rss:.0f} MB", flush=True)


# ---------- Tests ----------

REVIEWED = {"MODEL_CARD.md": "5ed353605cfcf6eba9f6247994966c8e5c391736", "NOTICE": "73533340937d47d880f8d03ffc3a9b6df35179d4",
            "artifacts/mirrxor-browser-v1/manifest.json": "01e9c681160d2dd9cd3c349974ef9a51a1b85c19"}


def unchanged(name):
    if name == "runtime":
        return blob_id(runtime_source()) in (RUNTIME_BLOB, MAIN_BLOB)
    if name == "weights":
        return hashlib.sha256(WEIGHTS.read_bytes()).hexdigest() == WEIGHTS_SHA
    return blob_id(script(name)) == REVIEWED[name]


def defect(message, *files):
    """A confirmed defect. The test demands the right behaviour. While every named file is still the reviewed one the demand
    has to fail with this message, afterwards this is an ordinary test."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if all(unchanged(f) for f in files):
                with self.assertRaisesRegex(AssertionError, message):
                    test(self)
            else:
                test(self)
        return run
    return wrap


READY = WEIGHTS is not None and shutil.which("node") is not None and runtime_source() is not None


@unittest.skipUnless(READY, "needs the staged weights.bin, Node and the browser runtime")
class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net, cls.browser = Net(), Browser()

    @classmethod
    def tearDownClass(cls):
        cls.browser.__exit__()

    def run_all(self, items, **options):
        rows, gaps = collect(items, self.browser, self.net, **options)
        self.assertEqual((gaps["net"], gaps["guard"], gaps["full"]), (0, 0, 0), "NumPy and the browser decide differently")
        return rows


class Holds(Audit):
    """What the audit confirmed."""

    @unittest.skipUnless(PEOPLE.is_dir(), "needs the cached CC BY windows")
    def test_people_are_disjoint(self):
        r = row_L1(self.browser, self.net)
        self.assertTrue(r["lists_agree"] and r["disjoint"] and r["only_expected_files"] and r["stored_ids_match"])
        self.assertEqual((r["windows_train"], r["windows_held_out"]), (90, 89))

    def test_training_never_drew_an_evaluation_seed(self):
        r = row_L4(self.browser, self.net)
        self.assertTrue(r["schedule_as_declared"])
        self.assertTrue(1000 <= r["lowest"] <= r["highest"] < 18000)
        self.assertEqual(set(r["overlap"].values()), {0})

    def test_weights_hold_1832_numbers_and_nothing_else(self):
        r = row_L5(self.browser, self.net)
        self.assertTrue(r["no_gap_or_overlap"] and r["finite"] and r["within_64"] and not r["bias"])
        self.assertEqual((r["values"], r["bytes"], r["layer_types"]), (1832, 7328, ["conv1d", "freq_head", "gelu", "relu"]))

    @unittest.skipUnless(WEIGHTS and unchanged("weights"), "describes the reviewed weights")
    def test_weights_belong_to_the_training_log(self):
        self.assertTrue(row_L6(self.browser, self.net)["equal"])

    def test_no_reading_without_the_network(self):
        r = row_L7(self.browser, self.net)
        self.assertEqual((r["zero_weights"]["network"], r["fallback_calls"], r["decisions_differ"]), (0, 0, 0))
        self.assertGreater(r["real_weights"]["network"], 190)

    def test_browser_and_numpy_agree(self):
        items = trials(sim.ALL_SCENARIOS, range(92000, 92010))
        rows, gaps = collect(items, self.browser, self.net, full=True, wave=True)
        self.assertLessEqual(max(gaps["wave"], gaps["trace"]), 1e-5)
        self.assertEqual((gaps["net"], gaps["guard"], gaps["full"]), (0, 0, 0))
        self.assertEqual([r["rc1"] for r in rows], [r["reference"] for r in rows])

    @unittest.skipUnless(WEIGHTS and unchanged("weights"), "describes the reviewed weights")
    def test_recorded_controls(self):
        rows = self.run_all(trials(sim.ALL_NEGATIVES, range(31000, 31100)))
        self.assertEqual(sum(r["reference"] > 0 for r in rows), 1)
        self.assertEqual(sum(r["reference"] > 0 for r in rows if r["cell"] in sim.SMOOTHED_SHARED_NEGATIVES), 0)

    def test_fresh_controls_stay_under_one_percent(self):
        rows = self.run_all(trials(sim.ALL_NEGATIVES, range(91000, 91050)))
        for path in ("reference", "shipped"):
            self.assertLessEqual(score(rows, path)["w"], 1)

    @unittest.skipUnless(PEOPLE.is_dir() and WEIGHTS and unchanged("weights"), "needs the cached CC BY windows and the reviewed weights")
    def test_held_out_people(self):
        real = score(real_rows(self.browser, self.net), "reference")
        self.assertEqual((real["n"], real["readings"], real["right"], real["over10"], round(real["mae"], 2)), (89, 23, 22, 1, 1.35))
        self.assertEqual(sum(r["reference"] > 0 for r in self.run_all(shuffled())), 0)

    def test_broken_input_gives_no_reading_and_no_error(self):
        r = row_N3(self.browser, self.net)
        self.assertEqual(r["errors"], {})
        self.assertLessEqual(set(r["readings"]), {"negative"})
        self.assertEqual(r["near_constant"]["total"]["shipped"]["readings"], 0)
        self.assertNotIn("loaded", r["bundles"].values())

    def test_noise_off_the_training_recipe(self):
        names = ("short", "long", "gaussian", "ar2", "quiet", "common")
        rows = self.run_all(dict(cell=c, truth=None, x=shared_noise(rng_for("N5", c, seed), c)) for c in names for seed in range(20))
        self.assertLessEqual(score(rows, "shipped")["wrong"], 1)

    def test_weak_pulse_on_dark_skin(self):
        def items():
            for seed in range(100):
                rng = rng_for("N4", "D", seed)
                level, sigma, rate = face(rng, dark=True, pulse=(.0011, .0019), noise=(.08, .22))
                yield dict(cell="D", truth=float(rate.mean()), x=film(rng, level, sigma))
        r = score(self.run_all(items()), "reference")
        self.assertEqual(r["wrong"], 0)
        self.assertGreaterEqual(r["right"], 85)


class Defects(Audit):
    """What has to change. See AUDIT_REPORT.md for the numbers behind each."""

    @defect("6 of 32 cases", "runtime")
    def test_browser_uses_the_evaluated_guard(self):
        rows = self.run_all(parity_cases())
        self.assertEqual([r["strict"] for r in rows], [int(detect_awb_step(c["x"])) for c in parity_cases()], "the exported guard itself agrees")
        wrong = sum((r["shipped_why"] == "awb_step") != bool(r["strict"]) for r in rows if r["shipped_why"] != "non_finite_input")
        self.assertEqual(wrong, 0, f"estimate() uses another white-balance guard in {wrong} of 32 cases")

    @defect("reads weak light as a pulse", "weights")
    def test_weak_light_is_not_a_pulse(self):
        rows = self.run_all(item for item in n1("a") if item["seed"] < 10)
        share = score(rows, "shipped")["w"]
        self.assertLessEqual(share, 5, f"the network reads weak light as a pulse in {share}% of windows without one")

    @defect("light that moves like a pulse", "weights")
    def test_colour_has_to_decide(self):
        """The authors' own grey light with the strength, drift, sign and harmonic of their own pulses."""
        make = light_control(*TRAITS[-1])
        share = score(self.run_all(dict(cell="", truth=None, x=make("neg_periodic_illum", s).rgb) for s in range(91000, 91060)), "shipped")["w"]
        self.assertLessEqual(share, 5, f"grey light that moves like a pulse gives a reading in {share}% of windows")

    @defect("follows the light", "weights", "runtime")
    @unittest.skipUnless(PEOPLE.is_dir(), "needs the cached CC BY windows")
    def test_real_faces_under_weak_light(self):
        share = score(self.run_all(n1("c")), "shipped")["w"]
        self.assertLessEqual(share, 5, f"on real faces the reading follows the light in {share}% of windows")

    @defect("ignores the light on the wall", "runtime")
    def test_lighting_veto_covers_the_network(self):
        rng = rng_for("veto", "", 0)
        level, sigma, rate = face(rng, bpm=96)
        row, = self.run_all([dict(cell="", truth=96.0, x=film(rng, level, sigma), wall=120 + 2 * np.sin(TAU * 96 / 60 * T))])
        self.assertEqual(row["builtin"], 0, "the built-in path has the veto")
        self.assertEqual(row["shipped"], 0, "the network path ignores the light on the wall")

    @defect("negative colours", "runtime")
    def test_colours_outside_a_camera_range(self):
        x = -np.stack([i["x"] for _, i in zip(range(10), clear_pulses(10, "N3"))])
        said = sum(a[0] > 0 for a in self.browser.ask("run", x)["shipped"])
        self.assertEqual(said, 0, f"{said} of 10 windows of negative colours give a reading")

    @defect("patient IDs", "artifacts/mirrxor-browser-v1/manifest.json", "MODEL_CARD.md")
    def test_release_files_name_no_participant(self):
        ids = r"\b(" + "|".join(map(str, TRAIN + HELD_OUT)) + r")\b"
        found = [n for n in ("artifacts/mirrxor-browser-v1/manifest.json", "MODEL_CARD.md") if re.search(ids, script(n))]
        self.assertEqual(found, [], "patient IDs in files meant for release")

    @defect("title", "NOTICE", "MODEL_CARD.md")
    def test_attribution_names_the_paper_as_published(self):
        title = "Gaze into the Heart: A Multi-View Video Dataset for rPPG and Health Biomarkers Estimation"
        for name in ("NOTICE", "MODEL_CARD.md"):
            self.assertIn(title, " ".join(script(name).split()), f"wrong paper title in {name}")

    @defect("revision", "artifacts/mirrxor-browser-v1/manifest.json")
    def test_manifest_pins_the_dataset(self):
        self.assertIn("bf59b3cd1414c2a510d83c3125f16bb87d469ebb", script("artifacts/mirrxor-browser-v1/manifest.json"), "no dataset revision in the manifest")


if __name__ == "__main__":
    if sys.argv[1:2] == ["study"]:
        main(sys.argv[2:])
    elif sys.argv[1:2] == ["torch"]:
        print(json.dumps(torch_parity()))
    else:
        unittest.main()
