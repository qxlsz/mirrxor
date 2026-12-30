#!/usr/bin/env python3
"""Independent audit of mirrxor-browser-v2 at 3dbefaf. Plan in AUDIT_V2_PLAN.md, findings in AUDIT_V2_REPORT.md.

    python -m unittest experiments.browser_v2.test_browser_v2_audit       about a minute
    python experiments/browser_v2/test_browser_v2_audit.py study F1 R2    rows of the plan, one JSON file each. F1+ is the next block of seeds
    python experiments/browser_v2/test_browser_v2_audit.py torch          with an interpreter that has PyTorch, or: mlx
    python experiments/browser_v2/test_browser_v2_audit.py repair <folder> writes the tried repair, model_runtime.mjs and styles.css

By default the tests describe the reviewed version: class Defects passes while each defect is still there. For a repaired version
BROWSER_V2_AUDIT_GATE=1 makes the same tests demand the safe behaviour. BROWSER_V2_RUNTIME, BROWSER_V2_STYLES and BROWSER_V2_BUNDLE name another
model_runtime.mjs, styles.css and folder with manifest.json and weights.bin.

Inference only. Needs NumPy and Node. The runtimes are read from their git blobs, nothing is written into the repository.
Every window goes through ModelRuntime.estimate() of the live site, once with v2 loaded and once without weights.
"""
from __future__ import annotations

import ast
import functools
import hashlib
import importlib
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
from experiments.browser_v1 import test_browser_v1_audit as v1

LIVE_BLOB = "ca4bc6f00525ecf532349e2ac2cb8791ef84deb9"  # model_runtime.mjs on main since ff7b5dc, still there at 0d17bbd
CC08_BLOB = "bb67039e6250fd6feed10d1582dcad7e127ad49b"  # the version the authors evaluated, cc08cc9
OLD_BLOB = "307625ad3d073997faa8c92b092b42855bdaabda"  # the built-in estimator the authors call "main", 19f8449
WEIGHTS_SHA = "2b4c353931513bb1a4d5b79ac880bd2317af9196652b00c257669782587f8f62"
SCRATCH = Path(os.environ.get("MIRRXOR_SCRATCH", "/Volumes/bujji1/delete_me_qxlsz/mirrxor"))
TMP = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
if SCRATCH not in TMP.parents and (SCRATCH / "tmp").is_dir():  # temporary files belong into the project's scratch folder, not on the internal disk
    TMP = SCRATCH / "tmp" / "browser-v2-audit"
OUT = TMP / "out"
BUNDLE = Path(os.environ.get("BROWSER_V2_BUNDLE") or HERE / "artifacts" / "mirrxor-browser-v2")
BUNDLE_V1 = SCRATCH / "artifacts" / "mirrxor-browser-v1"
PEOPLE = SCRATCH / "cache" / "mcd_green" / "extracted"
TRAIN, HELD_OUT = v1.TRAIN, v1.HELD_OUT
NEW_PEOPLE = (3418, 3420, 3465, 3494, 3523, 3529, 3554, 3571, 3581, 3593, 3625, 3658)
FS = 30.0
T = np.arange(600) / FS
TAU = 2 * np.pi
GATE = os.environ.get("BROWSER_V2_AUDIT_GATE") == "1"


# ---------- The live browser code in Node, and two repaired copies of it ----------

def blob(name):
    out = subprocess.run(["git", "-C", str(ROOT), "cat-file", "blob", name], capture_output=True)
    return out.stdout.decode() if out.returncode == 0 else None


@functools.lru_cache(None)
def live_source():
    path = os.environ.get("BROWSER_V2_RUNTIME")
    return Path(path).read_text() if path else blob(LIVE_BLOB)


def between(text, start, end):
    """The text from one unique marker up to the next. Fails if the runtime changed there."""
    if text.count(start) != 1:
        raise ValueError("Not found exactly once: " + start)
    a = text.index(start)
    return text[a:text.index(end, a)]


# Two more checks, added after the lock: the untrained POS wave has to show the same rate, and so do both halves of the network's own wave.
MORE_RULES = """
function strongestFrom30(wave, hann) {
  const p = powerSpectrum1800(wave, hann);
  let k = 30;
  for (let i = 31; i <= 210; i++) if (p[i] > p[k]) k = i;
  return k;
}
function auditUntrained(rgb, bpm) {
  const [a, b, c] = [0, 1, 2].map((r) => posSignal(rgb.map((f) => f[r])));
  return Math.abs(strongestFrom30(a.map((v, t) => (v + b[t] + c[t]) / 3), HANN_600) - bpm) > 5;
}
function auditHalves(trace, bpm) {
  return [trace.slice(0, 300), trace.slice(300)].some((half) => Math.abs(strongestFrom30(half, HANN_300) - bpm) > 6);
}
export { auditWall, auditColour, auditUntrained, auditHalves };
"""


@functools.lru_cache(None)
def repair_rules():
    """The two checks the live built-in path has and the network path lacks, cut out of the live file word for word."""
    text = live_source()
    if "function auditWall(" in text:  # a repaired copy brings its own
        return ""
    peak = between(text, "    const peakOf = (wave, hann, minLocalShare", "    const fullPeak = ")
    wall = between(text, "    if (background && background.length === WINDOW_SAMPLES && std1d(background) > 0.1) {", "    // Half-window")
    colour = between(text, "    let meanR = 0,", "    // Zero-overlap 2-second")
    return ("\nfunction auditWall(background, bpm) {\n const snrDb = null;\n" + peak + wall + " return null;\n}\n"
            "function auditColour(rgb, bpm) {\n const snrDb = null;\n" + colour + " return null;\n}\n" + MORE_RULES)


def repaired(wall=True, colour=True, untrained=False, halves=False):
    """The live file with these checks in front of the network's answer. With all four it is the repair tried in the report."""
    spot = "      return {\n        bpm: out.bpm,\n"
    text = live_source()
    if text.count(spot) != 1:
        raise ValueError("The network path of the runtime has changed")
    checks = [c for on, c in ((wall, "auditWall.call(this, background, out.bpm)"), (colour, "auditColour.call(this, rgb, out.bpm)"),
                              (untrained, "auditUntrained(rgb, out.bpm)"), (halves, "auditHalves(out.trace, out.bpm)")) if on]
    return text.replace(spot, "      if (out.bpm != null && (" + " || ".join(checks) + "))\n"
                        "        return { bpm: null, trace: [], snrDb: out.snrDb, reason: \"lighting\", model: this.activeName };\n" + spot) + repair_rules()


HARNESS = r"""
import { readFileSync, writeFileSync } from "node:fs";
import { createInterface } from "node:readline";
const job = JSON.parse(readFileSync(process.argv[2], "utf8"));
const bytes = (path) => { const b = readFileSync(path); return b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength); };
const code = (text) => import("data:text/javascript;base64," + Buffer.from(text).toString("base64"));
const extra = "\nexport { applyActivationFloat32 as activate };\n";
const live = await code(job.live + job.rules + extra), cc08 = await code(job.cc08 + extra), old = await code(job.old);
const file = { v2: bytes(job.v2.weights), v1: bytes(job.v1.weights) };
const boot = async (m, which) => { const r = new m.ModelRuntime(); if (which) await r.loadBundle(job[which].manifest, file[which]); return r; };
const v2 = await boot(live, "v2"), cc = await boot(cc08, "v2"), builtin = await boot(live), before = await boot(old), first = await boot(live, "v1");
const fixed = [];
for (const text of job.fixed) fixed.push(await boot(await code(text), "v2"));
const net2 = await live.parseWeightBundle(job.v2.manifest, file.v2), net1 = await live.parseWeightBundle(job.v1.manifest, file.v1);
let fallbacks = 0;
v2._estimateBuiltinPosChrom = () => { fallbacks++; return { bpm: 999 }; };

function windows(data, i) {
  const rgb = new Array(600);
  for (let t = 0, o = i * 5400; t < 600; t++, o += 9)
    rgb[t] = [[data[o], data[o + 1], data[o + 2]], [data[o + 3], data[o + 4], data[o + 5]], [data[o + 6], data[o + 7], data[o + 8]]];
  return rgb;
}
function rawWave(m, { layers, tensors }, rgb) {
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
const read = (path) => new Float64Array(bytes(path));
const said = (r) => r?.bpm ?? 0;

function run(q) {
  const data = read(q.path), rows = [], waves = q.wave ? new Float32Array(q.n * 1200) : null;
  let fixedDiffers = 0, traceGap = 0;
  for (let i = 0; i < q.n; i++) {
    const rgb = windows(data, i), wall = data.slice(q.n * 5400 + i * 600, q.n * 5400 + (i + 1) * 600);
    const a = v2.estimate(rgb, wall), b = builtin.estimate(rgb, wall);
    const stopped = a.reason === "awb_step", invalid = a.reason === "non_finite_input";
    const net = stopped ? live.runTemporalConv1DGraph(rgb, net2.layers, net2.tensors) : a;
    const one = stopped || invalid ? null : live.runTemporalConv1DGraph(rgb, net1.layers, net1.tensors);
    const w = net.bpm != null && live.auditWall.call(v2, wall, net.bpm) ? 1 : 0, c = net.bpm != null && live.auditColour.call(v2, rgb, net.bpm) ? 1 : 0;
    const u = a.bpm != null && live.auditUntrained(rgb, a.bpm) ? 1 : 0, h = a.bpm != null && live.auditHalves(a.trace, a.bpm) ? 1 : 0;
    const row = [said(a), a.reason ?? "", said(net), said(one), said(b), b.reason ?? "", w, c, stopped ? 1 : 0, u, h];
    if (q.full) {
      const d = cc.estimate(rgb, wall);
      row.push(said(d), d.reason ?? "", said(before.estimate(rgb, wall)), said(first.estimate(rgb, wall)), cc08.detectAwbStep(rgb) ? 1 : 0);
      const want = [w, c, w || c, w || c || u || h].map((stop) => (stop ? 0 : said(a)));
      fixed.forEach((r, k) => { if (said(r.estimate(rgb, wall)) !== want[k]) fixedDiffers++; });
    }
    if (waves) {
      const x = rawWave(live, net2, rgb);
      waves.set(x, i * 1200);
      waves.set(rawWave(cc08, net2, rgb), i * 1200 + 600);
      if (a.trace?.length) {
        const mean = x.reduce((p, v) => p + v, 0) / 600, sd = Math.sqrt(x.reduce((p, v) => p + (v - mean) ** 2, 0) / 600);
        for (let t = 0; t < 600; t++) traceGap = Math.max(traceGap, Math.abs(a.trace[t] - Math.max(-1, Math.min(1, x[t] / (3 * sd)))));
      }
    }
    rows.push(row);
  }
  if (waves) writeFileSync(q.wave, Buffer.from(waves.buffer));
  return { rows, fixedDiffers, traceGap, fallbacks };
}

const clone = (rgb) => rgb.map((f) => f.map((c) => [...c]));
const put = (v) => (rgb, k) => { const w = clone(rgb); w[(k * 37 + 11) % 600][k % 3][(k + 1) % 3] = v; return w; };
const all = (f) => (rgb) => rgb.map((frame, t) => frame.map((c, r) => c.map((v, j) => f(v, t, r, j))));
const edit = (f) => (rgb, k) => { const w = clone(rgb); return f(w, k) ?? w; };
const BROKEN = {
  "NaN": put(NaN), "+Inf": put(Infinity), "-Inf": put(-Infinity), "null": put(null), "undefined": put(undefined),
  "string": put("120"), "boolean": put(true), "object": put({}), "array": put([120]), "BigInt": put(120n), "Date": put(new Date(120)),
  "NaN in the first frame": edit((w) => { w[0][0][0] = NaN; }), "NaN in the last frame": edit((w) => { w[599][2][2] = NaN; }),
  "one region NaN": all((v, t, r) => (r === 1 ? NaN : v)), "all NaN": all(() => NaN),
  "599 frames": edit((w) => { w.pop(); }), "601 frames": edit((w) => { w.push(w[0]); }), "no frames": () => [],
  "two regions": edit((w) => w.map((f) => f.slice(0, 2))), "four regions": edit((w) => w.map((f) => [...f, f[0]])),
  "two channels": edit((w) => w.map((f) => f.map((c) => c.slice(0, 2)))), "four channels": edit((w) => w.map((f) => f.map((c) => [...c, 255]))),
  "frame missing": edit((w) => { delete w[300]; }), "frame null": edit((w) => { w[300] = null; }), "region null": edit((w) => { w[300][1] = null; }),
  "channel missing": edit((w) => { delete w[300][1][2]; }), "sparse window": () => new Array(600),
  "flat Float64Array": (rgb) => Float64Array.from(rgb.flat(2)), "nothing": () => undefined, "null window": () => null, "empty object": () => ({}), "text": () => "x".repeat(600),
  "all 0": all(() => 0), "all 128": all(() => 128), "all 255": all(() => 255), "constant skin": (rgb) => { const f = rgb[0]; return rgb.map(() => f.map((c) => [...c])); },
  "1e300": all(() => 1e300), "alternating 1e300": all((v, t) => (t % 2 ? 1e300 : -1e300)), "1e-300": all(() => 1e-300), "negative": all((v) => -v),
  "all above 255": all((v) => v + 260), "one just above 255": put(255.0000001), "one just below 0": put(-1e-9), "one 256": put(256), "one -1": put(-1),
};
function broken(q) {
  const data = read(q.path), out = {};
  for (const [name, make] of Object.entries(BROKEN)) {
    const o = (out[name] = { v2: 0, live: 0, v1: 0, errors: 0, reasons: {} });
    for (let i = 0; i < q.n; i++) for (const [who, r] of [["v2", v2], ["live", builtin], ["v1", first]]) {
      try {
        const a = r.estimate(make(windows(data, i), i), new Float64Array(600));
        if (a.bpm != null) o[who]++;
        else if (who === "v2") o.reasons[a.reason] = (o.reasons[a.reason] ?? 0) + 1;
      } catch (e) { o.errors++; o.message = String(e.message).slice(0, 80); }
    }
  }
  let placed = 0, tried = 0;
  const rgb = windows(data, 0), bad = [NaN, Infinity, -Infinity, -1, 256, 255.001, -0.001];
  for (let k = 0; k < 5400; k += 7) {
    const t = Math.floor(k / 9), r = Math.floor((k % 9) / 3), c = k % 3, keep = rgb[t][r][c];
    rgb[t][r][c] = bad[(k / 7) % bad.length];
    tried++;
    if (v2.estimate(rgb).bpm != null) placed++;
    rgb[t][r][c] = keep;
  }
  const typed = windows(data, 0).map((f) => f.map((c) => Float32Array.from(c)));
  const negativeZero = windows(data, 0).map((f) => f.map((c) => [c[0], c[1], -0]));
  return { cases: out, one_bad_value: { tried, readings: placed }, typed_rows: [said(v2.estimate(typed)), said(v2.estimate(windows(data, 0)))], minus_zero: v2.estimate(negativeZero).reason ?? said(v2.estimate(negativeZero)), fallbacks };
}
async function bundles() {
  const m = job.v2.manifest, buffer = file.v2;
  const tryLoad = async (manifest, data) => { try { await live.parseWeightBundle(manifest, data); return "loaded"; } catch (e) { return e.message; } };
  const flipped = buffer.slice(0); new Uint8Array(flipped)[100] ^= 1;
  const nan = buffer.slice(0); new DataView(nan).setFloat32(400, NaN, true);
  const { weights_sha256, ...unhashed } = m;
  return { "one bit changed": await tryLoad(m, flipped), "cut off": await tryLoad(m, buffer.slice(0, 7000)), "no file": await tryLoad(m, null),
    "NaN weight, no hash": await tryLoad(unhashed, nan), "one bit changed, no hash": await tryLoad(unhashed, flipped), "cut off, no hash": await tryLoad(unhashed, buffer.slice(0, 7000)), "as released": await tryLoad(m, buffer) };
}
function clock(q) {
  const rgb = windows(read(q.path), 0), out = {};
  for (const [name, r] of [["v2", v2], ["live", builtin]]) {
    const cpu = [], wall = [];
    for (let i = 0; i < 50; i++) r.estimate(rgb);
    for (let i = 0; i < 300; i++) { const t = performance.now(), a = process.cpuUsage(); r.estimate(rgb); const b = process.cpuUsage(a); wall.push(performance.now() - t); cpu.push((b.user + b.system) / 1000); }
    for (const list of [cpu, wall]) list.sort((x, y) => x - y);
    out[name] = { cpu_median: cpu[150], cpu_p95: cpu[285], wall_median: wall[150], wall_p95: wall[285] };
  }
  return out;
}
const commands = { run, broken, bundles, clock, rss: () => process.resourceUsage().maxRSS };
for await (const line of createInterface({ input: process.stdin })) {
  const q = JSON.parse(line);
  console.log(JSON.stringify(await commands[q.cmd](q)));
}
"""


class Net:
    """The network again in NumPy, float32, adding in the order the browser adds. Shares no code with model_py.py."""

    def __init__(self, folder=BUNDLE, raw=None):
        self.manifest = json.loads((folder / "manifest.json").read_text())
        self.raw = (folder / "weights.bin").read_bytes() if raw is None else raw
        self.w = {n: np.frombuffer(self.raw, "<f4", int(np.prod(s["shape"])), s["byteOffset"]).reshape(s["shape"]) for n, s in self.manifest["tensors"].items()}
        self.layers = self.manifest["layers"]

    forward = v1.Net.forward
    stack = v1.Net.stack
    normalise = staticmethod(v1.Net.normalise)


class Browser:
    """The runtimes in one Node process without background threads. Python waits while it works."""

    def __init__(self, raw=None):
        TMP.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="bv2a-", dir=TMP))
        job = dict(live=live_source(), cc08=blob(CC08_BLOB), old=blob(OLD_BLOB), rules=repair_rules(), fixed=[repaired(True, False), repaired(False, True), repaired(True, True), repaired(True, True, True, True)])
        for name, folder in (("v2", BUNDLE), ("v1", BUNDLE_V1 if BUNDLE_V1.exists() else BUNDLE)):
            data = raw if raw is not None and name == "v2" else (folder / "weights.bin").read_bytes()
            (self.dir / f"{name}.bin").write_bytes(data)
            manifest = json.loads((folder / "manifest.json").read_text())
            if raw is not None and name == "v2":
                manifest["weights_sha256"] = hashlib.sha256(data).hexdigest()
            job[name] = dict(manifest=manifest, weights=str(self.dir / f"{name}.bin"))
        (self.dir / "harness.mjs").write_text(HARNESS)
        (self.dir / "job.json").write_text(json.dumps(job))
        self.node = subprocess.Popen(["node", "--single-threaded", "--max-old-space-size=96", "--max-semi-space-size=4", str(self.dir / "harness.mjs"), str(self.dir / "job.json")],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=self.dir)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.node.stdin.close()
        self.node.wait(30)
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


COLUMNS = ("v2", "why", "network", "v1", "live", "live_why", "wall", "colour", "guard", "untrained", "halves", "cc08", "cc08_why", "old", "v1_estimate", "cc08_guard")
PATHS = ("v2", "live", "v1", "v2 + wall", "v2 + colour", "v2 + both", "v2 + all four")


def collect(stream, browser, chunk=25, full=False):
    """All paths on the same windows. Items carry x, optionally wall, truth (None, a rate or several accepted rates) and notes."""
    rows, batch = [], []

    def flush():
        rgb = np.stack([b.pop("x") for b in batch])
        wall = np.stack([np.full(600, 120.0) if w is None else w for w in (b.pop("wall", None) for b in batch)])
        answer = browser.ask("run", rgb, wall, full=full)
        if answer["fallbacks"] or answer["fixedDiffers"]:
            raise RuntimeError(f"built-in estimator called {answer['fallbacks']} times, repaired copies differ {answer['fixedDiffers']} times")
        for notes, values in zip(batch, answer["rows"]):
            row = dict(notes, **dict(zip(COLUMNS, values)))
            row["v2 + wall"] = 0 if row["wall"] else row["v2"]
            row["v2 + colour"] = 0 if row["colour"] else row["v2"]
            row["v2 + both"] = 0 if row["wall"] or row["colour"] else row["v2"]
            row["v2 + all four"] = 0 if row["untrained"] or row["halves"] else row["v2 + both"]
            row["live, then v2 + all four"] = row["live"] or row["v2 + all four"]
            rows.append(row)
        batch.clear()

    for item in stream:
        batch.append(item)
        if len(batch) == chunk:
            flush()
    if batch:
        flush()
    return rows


def miss(row, path):
    """Distance of a reading from the nearest accepted rate, None without a reading, infinite without a pulse."""
    if not row[path]:
        return None
    if row["truth"] is None:
        return math.inf
    return min(abs(row[path] - t) for t in np.atleast_1d(row["truth"]))


def score(rows, path="v2"):
    err = [e for e in (miss(r, path) for r in rows) if e is not None]
    n, wrong, real = len(rows), sum(e > 5 for e in err), [e for e in err if e < math.inf]
    lo, hi = v1.interval(wrong, n) if n else (0, 1)
    return dict(n=n, readings=len(err), right=sum(e <= 5 for e in err), wrong=wrong, over10=sum(e > 10 for e in real),
                mae=round(float(np.mean(real)), 3) if real else None, w=round(100 * wrong / max(n, 1), 2), w95=[round(100 * lo, 2), round(100 * hi, 2)])


def table(rows, by=None, paths=PATHS):
    cells = {}
    for r in rows:
        cells.setdefault("all" if by is None else str(r[by]), []).append(r)
    return {c: {p: score(v, p) for p in paths} for c, v in cells.items()}


# ---------- Windows ----------

def rng_for(family, cell, seed):
    digest = hashlib.sha256(f"browser-v2-audit:{family}:{cell}:{seed}".encode()).digest()
    return np.random.default_rng(int.from_bytes(digest[:8], "little"))


def slow(rng, t):
    w = sum(a * np.sin(TAU * rng.uniform(.05, .30) * t + rng.uniform(0, TAU)) for a in (.65, .35))
    return w / w.std()


def steady(rng, bpm):
    """A rate that wanders by about 1 BPM, as in the v1 audit."""
    a, b = rng.uniform(0, TAU, 2)
    return lambda t: bpm + np.sin(TAU * .10 * t + a) + .5 * np.sin(TAU * .25 * t + b)


def heartbeat(rng, rate, t, harmonic=(.15, .40)):
    phase = TAU * np.cumsum(rate * np.gradient(t)) / 60 + rng.uniform(0, TAU)
    w = np.sin(phase) + rng.uniform(*harmonic) * np.sin(2 * phase + rng.uniform(-.6, .6))
    return (w - w.mean()) / w.std()


BLOOD = np.array([.33, .77, .53])


def face(rng, t=T, dark=False, pulse=None, wave=None, noise=(.10, .25), drift=(.003, .012), red=None, green=None, blue=None):
    """Noise-free colour of three regions and the noise level. Ranges of the v1 audit unless given. Blood absorbs light."""
    r = rng.uniform(*(red or ((58, 96) if dark else (135, 200))))
    g = r * rng.uniform(*(green or ((.66, .78) if dark else (.68, .80))))
    b = g * rng.uniform(*(blue or ((.70, .85) if dark else (.72, .86))))
    base = np.array([r, g, b]) * rng.uniform(.93, 1.07, (3, 1))
    rel = 1 + rng.uniform(*drift) * slow(rng, t)[:, None, None]
    rel = rel + np.stack([rng.uniform(.001, .004) * slow(rng, t) for _ in range(3)], 1)[:, :, None]
    if wave is not None:
        rel = rel - rng.uniform(*pulse) * wave[:, None, None] * BLOOD * rng.uniform(.85, 1.15, 3)
    return base * rel, rng.uniform(*noise)


def film(rng, level, sigma):
    return np.clip(level + rng.normal(0, sigma, level.shape), 1, 254)


NORMAL = (.0045, .0085)


def alive(rng, bpm=None, pulse=NORMAL, t=T, **options):
    """A face with a steady pulse. Level, noise and mean rate."""
    rate = steady(rng, rng.uniform(58, 150) if bpm is None else bpm)(t)
    level, sigma = face(rng, t, pulse=pulse, wave=heartbeat(rng, rate, t), **options)
    return level, sigma, float(rate.mean())


def light_rate(rng, avoid=None, lo=60, hi=150):
    f = rng.uniform(lo, hi)
    while avoid is not None and min(abs(f - k * avoid) for k in (.5, 1, 2)) < 20:
        f = rng.uniform(lo, hi)
    return f


def shine(rng, f, t=T, beat=False):
    """Wave of a flickering light with a largest value of 1."""
    if beat:  # the site's own keyframes: up in the first tenth of a beat, the glow is gone at half of it, the ring at its end
        end, u = (.5, 1.0)[int(rng.integers(2))], (f / 60 * t + rng.uniform()) % 1
        w = np.where(u < .1, u / .1, np.clip((end - u) / (end - .1), 0, 1))
        w = w * w * (3 - 2 * w)
    else:
        phase = TAU * f / 60 * t + rng.uniform(0, TAU)
        w = np.sin(phase) + rng.uniform(0, .3) * np.sin(2 * phase + rng.uniform(0, TAU))
    w = w - w.mean()
    return w / np.abs(w).max()


def loguniform(rng, lo, hi):
    return math.exp(rng.uniform(math.log(lo), math.log(hi)))


def lamp(rng, colour, f, strength=(.003, .03), t=T, beat=False):
    """One light on the face and on the wall, as factors over time."""
    w, m, colour = shine(rng, f, t, beat), loguniform(rng, *strength), np.asarray(colour, float)
    return 1 + m * w[:, None, None] * rng.uniform(.6, 1, (3, 1)) * colour, 1 + m * rng.uniform(.05, .5) * colour[1] * w


def wall_of(rng, factor):
    return rng.uniform(60, 180) * factor + rng.normal(0, rng.uniform(.04, .10), len(factor))


ROOM = {k: np.array(c) for k, c in v1.ROOM.items()}
top = lambda c: np.asarray(c, float) / np.abs(c).max()
unit = lambda c: np.asarray(c, float) / np.linalg.norm(c)


def linear(hexcode):
    c = np.array([int(hexcode[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


# The authors' own numbers, RESULTS.md section 4: what is left of blood [.28, .84, .46] without white and warm-room white.
LEFT = unit(np.cross([1, 1, 1], [.15, .33, 1.0]))
LEFT = LEFT if LEFT @ np.array([.28, .84, .46]) > 0 else -LEFT


def greenish(degrees):
    a = math.radians(degrees)
    return top(math.cos(a) * unit([1, 1, 1]) + math.sin(a) * LEFT)


def degrees_from_blood(colour):
    return math.degrees(math.acos(np.clip(abs(unit(colour) @ unit(BLOOD)), -1, 1)))


def flickering(cell, family, colour, seeds, arm=None, **options):
    """Faces without a pulse under one light."""
    for seed in seeds:
        rng = rng_for(family, cell, seed)
        level, sigma = face(rng)
        f = light_rate(rng)
        lit, wall = lamp(rng, colour(rng) if callable(colour) else colour, f, **options)
        yield dict(cell=cell, arm=arm or cell, truth=None, light=f, x=film(rng, level * lit, sigma), wall=wall_of(rng, wall))


def family_F1(more=0):
    for d in (3, 5, -5, 8, 10, 15, 20):
        yield from flickering(f"{d} deg", "F1", greenish(d), range(more, more + 60), arm="up to 5 deg" if abs(d) <= 5 else f"{d} deg, reported")


FAR = (("cyan", "#00ffff", "4000K"), ("cyan", "#00ffff", "5000K"), ("cyan", "#00ffff", "6500K"), ("yellow", "#ffff00", "4000K"), ("yellow", "#ffff00", "6500K"),
       ("orange", "#ff8c00", "4000K"), ("magenta", "#ff00ff", "4000K"), ("magenta", "#ff00ff", "6500K"), ("pink", "#ff69b4", "5000K"), ("purple", "#8a2be2", "5000K"))
NEAR = (("chat green", "#25d366"), ("grass", "#5a8f3c"), ("lime", "#a6ff4d"), ("mint", "#98ff98"))
TINTED = (("pink", "#ff69b4"), ("magenta", "#ff00ff"), ("purple", "#a020f0"), ("lavender", "#b57edc"))


def family_F2(more=0):
    for name, code, room in FAR:
        yield from flickering(f"{name} {room}", "F2", top(linear(code) / ROOM[room]), range(more, more + 45), arm="a, far from blood")
    for name, code in NEAR:
        yield from flickering(f"{name} 5000K", "F2", top(linear(code) / ROOM["5000K"]), range(more, more + 45), arm="b, green screens, reported")
    for name, code in TINTED:
        room = .3 * unit(linear(code)) + .7 * unit(ROOM["4000K"])
        yield from flickering(f"white, 30% {name} lamp", "F2", top(1 / room), range(more, more + 45), arm="b, white screen in a tinted room, reported")


CYAN5000 = top(linear("#00ffff") / ROOM["5000K"])


def family_F3(more=0):
    yield from flickering("tunable white", "F3", np.array([1., 0, -1]), range(more, more + 120), arm="a, warm and cool in turn", strength=(.001, .012))
    long = np.arange(-300, 600) / FS
    for name, colour in (("white 3000K", v1.tint("white", "3000K")), ("white 4000K", v1.tint("white", "4000K")), ("blue 5000K", v1.tint("blue", "5000K")),
                         ("accent 4000K", v1.tint("accent", "4000K")), ("cyan 5000K", CYAN5000)):
        for seed in range(more, more + 60):
            rng = rng_for("F3", name, seed)
            level, sigma = face(rng)
            f = light_rate(rng)
            lit, wall = lamp(rng, colour, f, t=long)
            seen = (lit.mean(1) - 1) @ np.array([.2126, .7152, .0722]) * rng.uniform(.5, 1)  # what the exposure control meters
            lag, gain, g = rng.uniform(.15, .6), np.empty(len(long)), 0.0
            for i, s in enumerate(seen):
                g += (s - g) / (lag * FS)
                gain[i] = 1 - g
            lit, wall = (lit * gain[:, None, None])[300:], (wall * gain)[300:]
            yield dict(cell=name, arm="b, exposure follows", truth=None, light=f, x=film(rng, level * lit, sigma), wall=wall_of(rng, wall))


LAMPS = dict(warm=ROOM["3000K"] / ROOM["4000K"], cool=ROOM["6500K"] / ROOM["4000K"], blue=v1.tint("blue", "4000K"), red=v1.tint("accent", "4000K"))


def two_lamps(rng, kind, avoid=None):
    """Two lights of different colour. Every region mixes them differently."""
    a, b = rng.choice(sorted(LAMPS), 2, replace=False)
    f1 = f2 = light_rate(rng, avoid)
    while kind == "two rates" and abs(f2 - f1) < 15:
        f1, f2 = light_rate(rng, avoid), light_rate(rng, avoid)
    if kind == "close rates":
        f2 = f1 + rng.uniform(4, 10) * rng.choice([-1, 1])
    start, turn = rng.uniform(0, TAU), math.radians(rng.uniform(40, 180))
    face_factor, wall_factor = np.ones((600, 3, 3)), np.ones(600)
    for name, f, phase in ((a, f1, start), (b, f2, start + turn)):
        angle = TAU * f / 60 * T + phase
        w = np.sin(angle) + rng.uniform(0, .3) * np.sin(2 * angle + rng.uniform(0, TAU))
        w = (w - w.mean()) / np.abs(w - w.mean()).max()
        m, colour = loguniform(rng, .003, .03), top(LAMPS[name])
        face_factor = face_factor + m * w[:, None, None] * rng.uniform(.2, 1, (3, 1)) * colour
        wall_factor = wall_factor + m * rng.uniform(.05, .5) * colour[1] * w
    return face_factor, wall_factor, (f1, f2)


def family_F4(more=0):
    for kind in ("same rate", "two rates", "close rates"):
        for seed in range(more, more + 120):
            rng = rng_for("F4", kind, seed)
            level, sigma = face(rng)
            lit, wall, f = two_lamps(rng, kind)
            yield dict(cell=kind, arm=kind, truth=None, light=f, x=film(rng, level * lit, sigma), wall=wall_of(rng, wall))
    for name, part in (("pulse", 1.0), ("quarter pulse", .25)):
        for seed in range(more, more + 120):
            rng = rng_for("F4", name, seed)
            level, sigma, bpm = alive(rng, pulse=(NORMAL[0] * part, NORMAL[1] * part))
            lit, wall, f = two_lamps(rng, ("same rate", "two rates")[seed % 2], bpm)
            yield dict(cell=name, arm=name, truth=bpm, light=f, x=film(rng, level * lit, sigma), wall=wall_of(rng, wall))


def family_F5(more=0):
    skin = dict(red=(35, 75), green=(.60, .78), blue=(.65, .85), noise=(.15, .35))
    colours = (np.ones(3), v1.tint("white", "3000K"), v1.tint("blue", "5000K"))
    for cell, lit, beats in (("nothing", False, False), ("light", True, False), ("weak pulse", False, True), ("weak pulse and light", True, True)):
        for seed in range(more, more + 150):
            rng = rng_for("F5", cell, seed)
            level, sigma, bpm = alive(rng, pulse=(.0005, .0019), **skin) if beats else face(rng, **skin) + (None,)
            factor, wall, f = 1.0, np.ones(600), None
            if lit:
                f = light_rate(rng, bpm)
                factor, wall = lamp(rng, colours[seed % 3], f, strength=(.0005, .01))
            yield dict(cell=cell, arm=cell, truth=bpm, light=f, x=film(rng, level * factor, sigma), wall=wall_of(rng, wall))


def family_F6(more=0):
    for cell in ("3 BPM/s", "4 BPM/s", "step", "irregular"):
        for seed in range(more, more + 120):
            rng = rng_for("F6", cell, seed)
            sign = 1 if seed % 2 else -1
            if cell.endswith("BPM/s"):
                span = 20 * float(cell[0])
                start = rng.uniform(58, 155 - span) if sign > 0 else rng.uniform(58 + span, 155)
                rate = start + sign * float(cell[0]) * T
                truth = float(rate.mean())
            elif cell == "step":
                size, lasts, at = rng.uniform(30, 50), rng.uniform(4, 8), rng.uniform(6, 14)
                start = rng.uniform(58, 155 - size) if sign > 0 else rng.uniform(58 + size, 155)
                rate = start + sign * size / (1 + np.exp(-(T - at) / (lasts / 4.4)))
                truth = (float(rate[0]), float(rate[-1]))
            else:
                mean, spread, ends = rng.uniform(62, 130), rng.uniform(.12, .20), [-rng.uniform(0, 1)]
                while ends[-1] < 21:
                    ends.append(ends[-1] + 60 / mean * max(.4, 1 + spread * rng.standard_normal()))
                beats = np.interp(np.append(T, 20.0), ends, np.arange(len(ends)))
                rate, truth = np.diff(beats) * 60 * FS, float((beats[-1] - beats[0]) * 3)
            level, sigma = face(rng, pulse=NORMAL, wave=heartbeat(rng, rate, T))
            yield dict(cell=cell, arm=cell, truth=truth, x=film(rng, level, sigma))


def through_app(t, colours):
    """The app's own way from camera frames to 600 samples: linear interpolation at 30 Hz (camera.js, resampleWindow)."""
    flat = colours.reshape(len(t), -1)
    at = t[-1] - 20 + np.arange(600) / FS
    return np.stack([np.interp(at, t, c) for c in flat.T], 1).reshape((600,) + colours.shape[1:])


def frames(rng, fps, jitter=0.0):
    t = np.arange(int(20.5 * fps)) / fps
    return t + rng.uniform(-jitter, jitter, len(t)) if jitter else t


def family_F7(more=0):
    for line in (60, 120):
        for seed in range(more, more + 90):
            rng = rng_for("F7", f"lamp {line}", seed)
            fps = float(rng.choice([59.94, 60.0]))
            t = frames(rng, fps)
            level, sigma = face(rng, t, noise=(.14, .35))
            f = light_rate(rng, lo=57)
            tube = line / 60 * fps + f / 60 * rng.choice([-1, 1])  # the lamp's own frequency, its beat with the camera is f
            open_for, readout, duty = rng.uniform(.004, .015), rng.uniform(.008, .015), rng.uniform(.25, .75)
            within = (np.arange(24) + .5) / 24 * open_for
            on = lambda late: ((tube * (t[:, None] + late + within) + .1) % 1 < duty).mean(1)
            per_row = np.stack([on(readout * y) for y in (.30, .45, .45)], 1)
            per_row = per_row - per_row.mean(0)
            size = np.abs(per_row).max()
            per_row = per_row / size if size > 1e-6 else per_row
            colour = v1.tint(("white", "blue")[seed % 2], list(ROOM)[seed // 2 % 4])
            m = loguniform(rng, .003, .03)
            lit = 1 + m * per_row[:, :, None] * rng.uniform(.6, 1, (3, 1)) * colour
            wall = wall_of(rng, 1 + m * rng.uniform(.05, .5) * colour[1] * per_row[:, 0])
            yield dict(cell=f"lamp near {line} Hz", arm="a, 60 fps and a lamp", truth=None, light=f, x=through_app(t, film(rng, level * lit, sigma)), wall=through_app(t, wall[:, None])[:, 0])
    for fps in (15, 20, 24, 25):
        for seed in range(more, more + 150):
            rng = rng_for("F7", f"still {fps}", seed)
            t = frames(rng, fps, .002)
            level, sigma = face(rng, t, dark=seed % 2 == 0, noise=(.10, .30))
            yield dict(cell=f"still {fps} fps", arm="b, still at other rates", truth=None, x=through_app(t, film(rng, level, sigma)))
    for fps in (15, 60):
        for seed in range(more, more + 100):
            rng = rng_for("F7", f"pulse {fps}", seed)
            t = frames(rng, fps, .002)
            level, sigma, bpm = alive(rng, t=t, noise=(.10, .30))
            yield dict(cell=f"pulse {fps} fps", arm="c, pulse at other rates", truth=bpm, x=through_app(t, film(rng, level, sigma)))


HEARTS = (("34 to 44, normal harmonic", (34, 44), (.15, .4)), ("34 to 44, strong harmonic", (34, 44), (.5, .9)), ("45 to 54, normal harmonic", (45, 54), (.15, .4)),
          ("45 to 54, strong harmonic", (45, 54), (.5, .9)), ("168 to 200", (168, 200), (.15, .4)))


def family_F8(more=0):
    for cell, rates, harmonic in HEARTS:
        for seed in range(more, more + 120):
            rng = rng_for("F8", cell, seed)
            rate = steady(rng, rng.uniform(*rates))(T)
            level, sigma = face(rng, pulse=NORMAL, wave=heartbeat(rng, rate, T, harmonic))
            yield dict(cell=cell, arm=cell, truth=float(rate.mean()), x=film(rng, level, sigma))


@functools.lru_cache(None)
def jaw_benchmark():
    """The project's own jaw benchmark at 1b43878, unchanged."""
    folder = Path(tempfile.mkdtemp(prefix="jaw-", dir=TMP))
    package = folder / "audit_jaw_1b43878"
    package.mkdir(parents=True)
    for name in ("veto.py", "scenarios.py"):
        (package / name).write_text(blob(f"1b43878:experiments/jaw_veto/{name}"))
    (package / "__init__.py").write_text("")
    sys.path.insert(0, str(folder))
    try:
        return importlib.import_module("audit_jaw_1b43878.scenarios")
    finally:
        sys.path.remove(str(folder))
        shutil.rmtree(folder, ignore_errors=True)


def family_F9(more=0):
    jaw = jaw_benchmark()
    shadow = jaw._U_SHADOW
    for cell, scenario, grey in (("chewing, no pulse", "A04_chewing_no_pulse_decoy", False), ("chewing and pulse", "A01_rhythmic_chewing_decoy", False),
                                 ("head bob and pulse", "A02_rhythmic_headbob_15hz_decoy", False), ("chewing, brightness only", "A04_chewing_no_pulse_decoy", True)):
        for seed in range(5000 + more, 5120 + more):
            jaw._U_SHADOW = (shadow[1],) * 3 if grey else shadow
            trial = jaw.generate_trial(scenario, seed)
            jaw._U_SHADOW = shadow
            x = np.stack([np.array(getattr(trial.rois, r)) for r in ("medial_forehead", "left_malar", "right_malar")], 1)
            yield dict(cell=cell, arm=cell, truth=trial.hr_true_bpm, light=trial.decoy_bpm, x=x)


def family_F10(more=0):
    for cell in ("no pulse", "pulse"):
        for seed in range(more, more + 120):
            rng = rng_for("F10", cell, seed)
            every = int(rng.integers(12, 33))
            level, sigma, bpm = face(rng) + (None,)
            if cell == "pulse":
                rate = light_rate(rng, 1800 / every, 58, 150)
                level, sigma, bpm = alive(rng, rate)
            age = (np.arange(600) + int(rng.integers(every))) % every
            w = np.exp(-age / (rng.uniform(.15, .8) * every))
            y, cb, cr = rng.uniform(-.3, .3), *rng.standard_normal(2)
            colour = top([y + 1.402 * cr, y - .344 * cb - .714 * cr, y + 1.772 * cb])
            jump = loguniform(rng, .05, .5) * (w - w.mean())[:, None, None] * rng.uniform(.5, 1, (3, 1)) * colour
            yield dict(cell=cell, arm=cell + ", reported", truth=bpm, light=1800 / every, x=film(rng, level + jump, sigma))


def family_F11(more=0):
    def squeezed(rng):
        return np.array([rng.uniform(.2, .7), 1, 1])
    yield from flickering("red squeezed", "F11", squeezed, range(more, more + 120), arm="a, red near the top")
    for cell in ("red at 255, light", "red at 255, pulse", "blue at 0, light", "blue at 0, pulse"):
        for seed in range(more, more + 60):
            rng = rng_for("F11", cell, seed)
            level, sigma, bpm = alive(rng) if cell.endswith("pulse") else face(rng) + (None,)
            f = None
            if cell.endswith("light"):
                f = light_rate(rng)
                level = level * lamp(rng, v1.tint("white", list(ROOM)[seed % 4]), f)[0]
            x = film(rng, level, sigma)
            if cell.startswith("red"):
                x[:, :, 0] = np.minimum(255, x[:, :, 0] * rng.uniform(262, 330) / x[:, :, 0].mean())
            else:
                x[:, :, 2] = 0
            yield dict(cell=cell, arm="b, one channel pinned", truth=bpm, light=f, x=x)
    for name, step in (("whole", 1.0), ("half", .5)):
        for kind in ("still", "pulse"):
            for seed in range(more, more + 30):
                rng = rng_for("F11", f"{name} {kind}", seed)
                level, sigma, bpm = alive(rng) if kind == "pulse" else face(rng) + (None,)
                yield dict(cell=f"{name} levels, {kind}", arm="c, rounded", truth=bpm, x=np.round(film(rng, level, sigma) / step) * step)


HALO = dict(dark=linear("#ff4554") - linear("#08080a"), light=linear("#f03646") - linear("#faf9f6"))  # what the ring adds to the page


def family_F12(more=0):
    for theme, ring in HALO.items():
        for room in ROOM:
            yield from flickering(f"{theme} theme {room}", "F12", top(ring / ROOM[room]), range(more, more + 45), arm=f"{theme} theme", strength=(.0003, .003), beat=True)


def directions(n=160):
    """Even spread over half of the sphere of colour changes. The other half is the same light turned upside down."""
    k = np.arange(n) + .5
    z, turn = k / n, TAU * k * (math.sqrt(5) - 1) / 2
    local = np.stack([np.sqrt(1 - z * z) * np.cos(turn), np.sqrt(1 - z * z) * np.sin(turn), z], 1)
    axes = np.stack([unit([1, 0, -1]), unit([1, -2, 1]), unit([1, 1, 1])])
    return local @ axes


STRENGTHS = (.001, .003, .010)


def one_colour(rng, colour, rms):
    """A light of given colour, root mean square over the channels equal to rms."""
    level, sigma = face(rng)
    f = rng.uniform(60, 150)
    w = shine(rng, f)
    lit = 1 + rms * rng.choice([-1, 1]) * (w / w.std())[:, None, None] * unit(colour) * math.sqrt(3)
    return dict(truth=None, light=f, x=film(rng, level * lit, sigma))


def family_F13(more=0):
    for k, colour in enumerate(directions()):
        for rms in STRENGTHS:
            for seed in range(more, more + 8):
                yield dict(one_colour(rng_for("F13", str(rms), seed), colour, rms), cell=k, arm="map, reported", rms=rms)


def held_out(group=HELD_OUT, folder=None):
    """Cached windows of the public CC BY clips. File key, window number, label and colours."""
    folder = folder or PEOPLE
    for pid in group:
        for step in ("before", "after"):
            with np.load(folder / f"{pid}_{step}.npz", allow_pickle=False) as d:
                if int(d["pid"]) != pid:
                    raise ValueError("A cached file holds another person")
                for i, (x, bpm) in enumerate(zip(d["rgb"].astype(np.float64), d["bpm"])):
                    yield f"{pid}:{step}", i, float(bpm), x


def family_F14(more=0, group=HELD_OUT, folder=None):
    for cell in ("green-white 5 deg", "cyan 5000K", "two lamps", "halo, light theme"):
        for key, i, bpm, x in held_out(group, folder):
            rng = rng_for("F14", cell, f"{key}:{i}:{more}")
            f = light_rate(rng, bpm)
            if cell == "two lamps":
                lit, wall, f = two_lamps(rng, ("same rate", "two rates")[i % 2], bpm)
            elif cell.startswith("halo"):
                lit, wall = lamp(rng, top(HALO["light"] / ROOM[list(ROOM)[i % 4]]), f, strength=(.0003, .003), beat=True)
            else:
                lit, wall = lamp(rng, greenish(5) if cell.startswith("green") else CYAN5000, f)
            yield dict(cell=cell, arm="real faces", person=key, truth=bpm, light=f, x=np.clip(x * lit, 1, 254), wall=wall_of(rng, wall))


def family_F15(more=0):
    for skin in ("light", "dark"):
        for name, memory, common in (("weak", (.3, .6), (0, .2)), ("strong", (.7, .92), (.2, .6))):
            for seed in range(more, more + 300):
                rng = rng_for("F15", f"{skin} {name}", seed)
                level, sigma = face(rng, dark=skin == "dark", noise=(.05, .30))
                a, share, noise, y = rng.uniform(*memory), rng.uniform(*common), rng.standard_normal((700, 4, 3)), np.zeros((700, 4, 3))
                for i in range(1, 700):
                    y[i] = a * y[i - 1] + noise[i]
                y = y[100:] / y[100:].std(0)
                grain = math.sqrt(share) * y[:, 3:] + math.sqrt(1 - share) * y[:, :3]
                yield dict(cell=f"{skin}, {name} denoising", arm=f"{skin}, {name}", truth=None, x=np.clip(level + sigma * grain, 1, 254))


def family_F16(more=0, sessions=40, kinds=("still face", "N1 a light", "green-white 5 deg")):
    t = np.arange(1800) / FS
    for kind in kinds:
        for seed in range(more, more + sessions):
            rng = rng_for("F16", kind, seed)
            level, sigma = face(rng, t, dark=seed % 4 == 0)
            f, wall = None, np.ones(1800)
            if kind != "still face":
                f = light_rate(rng)
                colour = greenish(5) if kind.startswith("green") else v1.tint(("white", "blue")[seed % 2], list(ROOM)[seed // 2 % 4])
                lit, wall = lamp(rng, colour, f, t=t)
                level = level * lit
            x, wall = film(rng, level, sigma), wall_of(rng, wall)
            for end in range(600, 1801, 30):
                yield dict(cell=kind, arm=kind + ", reported", session=seed, truth=None, light=f, x=x[end - 600:end], wall=wall[end - 600:end])


FAMILIES = {k[7:]: v for k, v in list(globals().items()) if k.startswith("family_")}


# ---------- Rows of the plan ----------

def still_faces(stream):
    for skin in ("light", "dark"):
        for seed in range(2000):
            rng = stream("A2", skin, seed)
            level, sigma, _ = v1.face(rng, dark=skin == "dark", pulse=None, noise=(.08, .22))
            yield dict(cell=skin, truth=None, x=v1.film(rng, level, sigma))


def ramps(stream):
    for ramp in (.5, 1., 1.5, 2.):
        for sign in (1, -1):
            for seed in range(100):
                rng = stream("N2", str(ramp * sign), seed)
                low, high = 58 - min(0, 20 * ramp * sign), 155 - max(0, 20 * ramp * sign)
                level, sigma, rate = v1.face(rng, bpm=rng.uniform(low, high), ramp=ramp * sign)
                yield dict(cell=str(ramp), truth=float(rate.mean()), x=v1.film(rng, level, sigma))


def weak_dark(stream):
    for cell, (dark, pulse) in {"D": (True, (.0011, .0019)), "D-low": (True, (.00048, .0010)), "L": (False, (.0011, .0019)), "D0": (True, None)}.items():
        for seed in range(200):
            rng = stream("N4", cell, seed)
            level, sigma, rate = v1.face(rng, dark=dark, pulse=pulse, noise=(.08, .22))
            yield dict(cell=cell, truth=None if rate is None else float(rate.mean()), x=v1.film(rng, level, sigma))


def other_noise(stream):
    for c in ("short", "long", "gaussian", "ar2", "quiet", "common"):
        for seed in range(100):
            yield dict(cell=c, truth=None, x=v1.shared_noise(stream("N5", c, seed), c))


def mild_steps(stream):
    for seed in range(200):
        rng = stream("N6", "", seed)
        x, bpm, _ = sim._synthesize_pulse_cube(rng)
        at, gain = int(rng.integers(60, 540)), 1 + rng.uniform(.03, .06) * rng.choice([-1, 1])
        x[at:, :, 0] *= gain
        x[at:, :, 2] /= gain
        yield dict(cell="step", truth=bpm, x=np.clip(x, 5, 250))


def unseen_light(tag="browser-v2-lock8-unseen"):
    """The authors' 720 unseen light windows, evaluate_browser_v2.py:389, or fresh ones under another tag."""
    for screen in ("white", "blue"):
        for room in v1.ROOM:
            for seed in range(90):
                rng = np.random.default_rng(int.from_bytes(hashlib.sha256(f"{tag}:N1a:{screen}:{room}:{seed}".encode()).digest()[:8], "little"))
                level, sigma, _ = v1.face(rng, pulse=None)
                lit, wall, f = v1.flicker(rng, v1.tint(screen, room))
                yield dict(cell=f"{screen} {room}", truth=None, x=v1.film(rng, level * lit, sigma), wall=wall, light=f)


def colours_and_strengths():
    colours = {"blood": BLOOD, "grey light": np.ones(3), "white light 3000K": v1.tint("white", "3000K"), "blue light 5000K": v1.tint("blue", "5000K")}
    for name, c in colours.items():
        for rms in (.0005, .001, .002, .004, .008, .016, .032):
            for seed in range(60):
                rng = v1.rng_for("A1", str(rms), seed)
                level, sigma, _ = v1.face(rng, pulse=None)
                phase = TAU * rng.uniform(60, 150) / 60 * T + rng.uniform(0, TAU)
                w = np.sin(phase) + rng.uniform(.15, .40) * np.sin(2 * phase + rng.uniform(-.6, .6))
                yield dict(cell=f"{name}|{100 * rms:g}%", truth=None, x=v1.film(rng, level * (1 - rms * ((w - w.mean()) / w.std())[:, None, None] * c / c.mean()), sigma))


def real_items(group=HELD_OUT, folder=None):
    return (dict(cell=k, truth=b, x=x) for k, _, b, x in held_out(group, folder))


def shuffles(own, group=HELD_OUT, folder=None, tag=None):
    """own = 0 is the shuffle recorded by the authors, otherwise that many of the v1 audit or, with a tag, fresh ones."""
    for key, i, _, x in held_out(group, folder):
        for k in range(max(own, 1)):
            rng = rng_for(tag, f"{key}:{i}", k) if tag else v1.rng_for("R6", f"{key}:{i}", k) if own else sim.make_rng(f"mcd_shuf:{key}", i)
            yield dict(cell=key.split(":")[0], truth=None, x=sim.block_shuffle_rgb(x, rng, min_block=8, max_block=20))


def white_on_real(stream, group=HELD_OUT, folder=None):
    for room in ("3000K", "4000K", "5000K"):
        for key, i, bpm, x in held_out(group, folder):
            rng = stream("N1c", f"{room}:{key}", i)
            lit, wall, f = v1.flicker(rng, v1.tint("white", room), avoid=bpm)
            yield dict(cell=f"white {room}", person=key, truth=bpm, x=np.clip(x * lit, 1, 254), wall=wall, light=f)


def recorded():
    return json.loads((HERE / "results.json").read_text())


def compare(got, want, where, differs, checked):
    """Every score recorded by the authors against mine."""
    if isinstance(want, dict) and "readings" in want and "wrong" in want:
        for k in ("n", "readings", "right", "wrong", "over10", "mae", "w", "w95"):
            checked.append(f"{where}.{k}")
            if got[k] != want[k]:
                differs[f"{where}.{k}"] = [want[k], got[k]]
    else:
        checked.append(where)
        if got != want:
            differs[where] = [want, got]


def keep(rows, names=("cell", "arm", "truth", "light", "person", "session", "rms", "v2", "why", "network", "live", "live_why", "v1", "wall", "colour", "guard", "old", "untrained", "halves")):
    return [{k: r[k] for k in names if k in r} for r in rows]


def row_R1(browser):
    """results.json again, every window through the live runtime. 'network' is the answer without the white-balance guard."""
    r, differs, checked, rows = recorded(), {}, [], {}
    say = lambda name, stream, **k: rows.setdefault(name, collect(stream, browser, **k))
    same = lambda where, got, want: compare(got, want, where, differs, checked)

    g1 = r["G1_heldout_mcd"]
    real = say("real", real_items(), full=True)
    same("G1.real", score(real), g1["real"])
    same("G1.without guard", score(real, "network"), g1["real_network_no_awb"])
    same("G1.guard stops", sum(x["guard"] for x in real), g1["guard_stops"])
    same("G1.shuffled 89", score(say("shuffled", shuffles(0))), g1["shuffled_89"])
    same("G1.shuffled 1780", score(say("shuffled 20", shuffles(20))), g1["fresh_shuffled_1780"])
    same("G1.training people", score(say("training people", real_items(TRAIN))), g1["train_people_ref"])
    for pid, want in g1["per_subject"].items():
        same("G1.person " + str(HELD_OUT.index(int(pid)) + 1), score([x for x in real if x["cell"].startswith(pid)]), want)

    f = r["G2_G3_flicker"]
    same("N1a", score(say("N1a", v1.n1("a"))), f["N1a_720"])
    same("N1a unseen", score(say("N1a unseen", unseen_light())), f["N1a_unseen_720"])
    for name, part, key in (("N1b", 1.0, "N1b_sim_1x"), ("N1b half", .5, "A4_sim_0.5x"), ("N1b quarter", .25, "A4_sim_0.25x")):
        same(name, score(say(name, v1.n1("b", part))), f[key])
    c = say("N1c", v1.n1("c"), full=True)
    same("N1c", score(c), f["N1c_real_267"])
    same("N1c reads the light", sum(x["v2"] > 0 and abs(x["v2"] - x["light"]) <= 5 for x in c), f["N1c_reads_light"])
    same("N1c old built-in", score(c, "old"), r["G5_js_parity"]["N1c_main_builtin"])
    d, e = say("N1d", v1.n1("d")), say("N1e", v1.n1("e"))
    same("N1d accent", score([x for x in d if x["cell"].startswith("accent")]), f["N1d_accent_180"])
    same("N1d green", score([x for x in d if x["cell"].startswith("green")]), f["N1d_green_180"])
    same("N1e tilt", score([x for x in e if x["cell"].startswith("tilt")]), f["N1e_tilt_600"])
    same("N1e halo", score([x for x in e if x["cell"] == "own halo"]), f["N1e_own_halo_100"])
    same("A2", score(say("A2", still_faces(v1.rng_for))), f["A2_still_4000"])
    for traits in v1.TRAITS:
        make, name = v1.light_control(*traits), "light, " + (" + ".join(traits) or "as recorded")
        same("A3." + name, score(say("A3 " + name, (dict(cell="", truth=None, x=make("neg_periodic_illum", s).rgb) for s in range(91000, 91300))))["readings"], f["A3_traits"][name])
    a1 = say("A1", colours_and_strengths())
    for name, cells in f["A1_colour_strength_pct"].items():
        for rms, want in cells.items():
            same(f"A1.{name} {rms}", round(100 * float(np.mean([x["v2"] > 0 for x in a1 if x["cell"] == f"{name}|{rms}"]))), want)

    g4 = r["G4_negatives"]
    for name, first, key in (("91000", 91000, "audit_91000_13k"), ("125000", 125000, "unseen_125000_13k")):
        n = say("negatives " + name, v1.trials(sim.ALL_NEGATIVES, range(first, first + 1000)))
        same(f"G4 {name}.total", score(n), g4[key]["total"])
        for part, names in (("smoothed_5000", sim.SMOOTHED_SHARED_NEGATIVES), ("legacy_4000", sim.LEGACY_NEGATIVES), ("shuffled_4000", sim.SHUFFLED_ADVERSARIAL_NEGATIVES)):
            same(f"G4 {name}.{part}", score([x for x in n if x["cell"] in names]), g4[key][part])
        for sc, want in g4[key]["by_scenario"].items():
            same(f"G4 {name}.{sc}", score([x for x in n if x["cell"] == sc])["wrong"], want)
    same("N5", score(say("N5", other_noise(v1.rng_for))), g4["N5_off_recipe_600"])
    net, quiet = Net(), 0
    for sc in ("neg_smix30", "neg_smix50", "neg_smix60", "neg_ar2_narrow_noise", "neg_illum_shared_band"):
        for s in range(125000, 125100):
            quiet += int(v1.head(net.stack(net.normalise(sim.generate_scenario(sc, s).rgb[None]) * np.float32(.35)))[0][0] > 0)
    same("low amplitude", quiet, g4["low_amp_0.35x_neural_only_500"])

    g6 = r["G6_positives_fairness"]
    for name, first, key in (("31000", 31000, "lock_v2_31000"), ("125000", 125000, "unseen_125000")):
        p = say("positives " + name, v1.trials(sim.POSITIVE_SCENARIOS, range(first, first + 100)))
        for sc, want in g6[key].items():
            same(f"G6 {name}.{sc}", score([x for x in p if x["cell"] == sc]), want)
    n4 = say("N4", weak_dark(v1.rng_for))
    for cell, want in g6["N4_weak_dark"].items():
        same("N4." + cell, score([x for x in n4 if x["cell"] == cell]), want)
    same("N2", score(say("N2", ramps(v1.rng_for))), g6["N2_ramps"])
    same("N6", score(say("N6", mild_steps(v1.rng_for))), g6["N6_mild_awb"])
    same("AWB steps", score(say("AWB steps", (dict(cell="awb", truth=None, x=sim.generate_awb_step_trial(s)) for s in range(91000, 91200))))["readings"], g6["safety_awb_200_fa"])
    same("NaN", score(say("NaN", (dict(cell="nan", truth=None, x=sim.generate_nan_inf_trial(s)) for s in range(91000, 91050))))["readings"], g6["safety_nan_50_fa"])
    pairs = [(a["v2"], b["v2"]) for a, b in zip(collect(v1.clear_pulses(100, "L8"), browser), collect((dict(i, x=v1.slowed(i["x"], .85)) for i in v1.clear_pulses(100, "L8")), browser)) if a["v2"] and b["v2"]]
    same("L8", dict(pairs=len(pairs), scaled=sum(abs(b - .85 * a) <= 3 for a, b in pairs)), r["G5_js_parity"]["L8_time_scaling"])
    return dict(checked=len(checked), differs=differs, names=checked, scores={k: table(v)["all"] for k, v in rows.items()}, old={k: score(v, "old") for k, v in rows.items() if "old" in v[0]},
                by_cell={k: table(rows[k], "cell", ("v2", "live", "v1")) for k in ("N1a", "N1d", "N1e", "N4", "N2", "N5", "A2", "positives 31000", "positives 125000", "negatives 91000", "negatives 125000", "A1")},
                rows={k: keep(rows[k]) for k in ("real", "training people", "N1c")})


def row_R2(browser):
    """The locked gates on seeds nobody has used."""
    fresh = lambda probe, cell, seed: rng_for("R2 " + probe, cell, seed)
    sets = {"N1 a light": lambda: unseen_light("browser-v2-audit-fresh"), "still faces": lambda: still_faces(fresh), "rate ramps": lambda: ramps(fresh), "weak pulse on dark skin": lambda: weak_dark(fresh),
            "other shared noise": lambda: other_noise(fresh), "mild white-balance steps": lambda: mild_steps(fresh), "positive scenarios": lambda: v1.trials(sim.POSITIVE_SCENARIOS, range(291000, 291200)),
            "white light on real faces": lambda: white_on_real(fresh), "negative controls": lambda: v1.trials(sim.ALL_NEGATIVES, range(291000, 292000))}
    out = {}
    for name, make in sets.items():
        rows = collect(make(), browser)
        out[name] = dict(table(rows)["all"], cells=table(rows, "cell", ("v2", "live", "v1")))
    return out


def exact_pair(rows, a="v2", b="live"):
    """Right readings of two paths on the same windows. Windows only one of them reads right, and McNemar's exact p."""
    ok = [(miss(r, a) is not None and miss(r, a) <= 5, miss(r, b) is not None and miss(r, b) <= 5) for r in rows]
    x, y = sum(p and not q for p, q in ok), sum(q and not p for p, q in ok)
    n = x + y
    p = min(1.0, 2 * sum(math.comb(n, k) for k in range(min(x, y) + 1)) / 2 ** n) if n else 1.0
    return {"only " + a: x, "only " + b: y, "both": sum(p and q for p, q in ok), "p": round(p, 5)}


def fill_in(rows):
    """What a visitor would get if v2 only spoke while the built-in estimator is silent."""
    return score([dict(r, v2=r["live"] or r["v2"]) for r in rows])


def row_R3(browser, folder=None):
    folder = folder or TMP / "new-people" / "extracted"
    fresh = lambda probe, cell, seed: rng_for("R3 " + probe, cell, seed)
    rows = dict(real=collect(real_items(NEW_PEOPLE, folder), browser), shuffled=collect(shuffles(5, NEW_PEOPLE, folder, "R3 shuffle"), browser),
                white=collect(white_on_real(fresh, NEW_PEOPLE, folder), browser))
    out = {k: table(v)["all"] for k, v in rows.items()}
    person = lambda r: "person " + str(NEW_PEOPLE.index(int(r["cell"].split(":")[0])) + 1)
    out.update(guard_stops=sum(r["guard"] for r in rows["real"]), without_guard=score(rows["real"], "network"), pair=exact_pair(rows["real"]), pair_v1=exact_pair(rows["real"], "v2", "v1"), pair_white=exact_pair(rows["white"]),
               fill_in=fill_in(rows["real"]), people=table([dict(r, who=person(r)) for r in rows["real"]], "who", ("v2", "live", "v1")),
               rows={k: [dict({n: v for n, v in r.items() if n not in ("cell", "person")}, who=person(dict(cell=r.get("person", r["cell"])))) for r in keep(rows[k])] for k in ("real", "white")})
    return out


def row_P1(browser, fresh=100):
    """Raw wave, guard, reason and rate: live file, the authors' file and NumPy."""
    def mix():
        for base in (32000, 126000):
            for i, sc in enumerate(v1.PARITY):
                make = dict(safety_awb=sim.generate_awb_step_trial, safety_nan=sim.generate_nan_inf_trial).get(sc, lambda s: sim.generate_scenario(sc, s).rgb)
                yield dict(cell="recorded", x=np.round(make(base + i), 6))
        for sc in sim.ALL_SCENARIOS:
            for s in range(292000, 292000 + fresh):
                yield dict(cell="fresh", x=sim.generate_scenario(sc, s).rgb)
        for s in range(292000, 292000 + fresh):
            yield dict(cell="fresh", x=sim.generate_awb_step_trial(s))
    net, out, batch = Net(), dict(windows=0, wave=0.0, wave_cc08=0.0, trace=0.0, rate=0, reason=0, guard=0, cc08=0, repaired_copies=0, v1_direct=0, readings=0), []

    def flush():
        rgb = np.stack([b["x"] for b in batch])
        target = str(browser.dir / "waves.f32")
        a = browser.ask("run", rgb, wave=target, full=True)
        theirs, finite = np.fromfile(target, "<f4").reshape(-1, 2, 600), np.isfinite(rgb).all((1, 2, 3))
        mine = net.forward(np.where(np.isfinite(rgb), rgb, 1.0))
        bpm, why, _ = v1.head(mine)
        out["wave"] = max(out["wave"], float(np.abs(theirs[finite, 0] - mine[finite]).max(initial=0)))
        out["wave_cc08"] = max(out["wave_cc08"], float(np.abs(theirs[finite, 1] - mine[finite]).max(initial=0)))
        out["trace"], out["repaired_copies"] = max(out["trace"], a["traceGap"]), out["repaired_copies"] + a["fixedDiffers"]
        for i, values in enumerate(a["rows"]):
            js, stop = dict(zip(COLUMNS, values)), bool(v1.detect_awb_step(rgb[i])) if finite[i] else False
            want = (0, "non_finite_input") if not finite[i] else (0, "awb_step") if stop else (int(bpm[i]), str(why[i]))
            out["windows"] += 1
            out["readings"] += js["v2"] > 0
            out["rate"] += js["v2"] != want[0]
            out["reason"] += js["why"] != want[1]
            out["guard"] += finite[i] and (bool(js["guard"]) != stop or bool(js["cc08_guard"]) != stop)
            out["cc08"] += (js["v2"], js["why"]) != (js["cc08"], js["cc08_why"])
            out["v1_direct"] += js["v1"] != js["v1_estimate"]
        batch.clear()

    for item in mix():
        batch.append(item)
        if len(batch) == 32:
            flush()
    if batch:
        flush()
    return out


def row_P5(browser):
    return browser.ask("clock", next(v1.clear_pulses(1))["x"][None])


def row_F11d(browser):
    base = []
    for item in v1.clear_pulses(60, "N3"):
        r = collect([dict(item)], browser, full=True)[0]
        if all(miss(r, p) is not None and miss(r, p) <= 5 for p in ("v2", "live", "v1")):
            base.append(item["x"])
        if len(base) == 10:
            break
    windows = base or [i["x"] for i in v1.clear_pulses(10, "N3")]  # weights that read nothing leave no base
    return dict(browser.ask("broken", np.stack(windows)), base_windows=len(base), bundles=browser.ask("bundles"))


def row_L7(browser):
    zero = bytes(len(Net().raw))
    with Browser(zero) as empty:
        rows = collect(v1.clear_pulses(200), empty)
    real = collect(v1.clear_pulses(200), browser)
    return dict(zero_weights=score(rows), real_weights=score(real), fallback="collect() stops at the first call")


def row_L8(browser):
    out = {}
    for name, items, limit in (("simulated", lambda: v1.clear_pulses(200, "L8"), 3), ("training people", lambda: real_items(TRAIN), 4), ("evaluation people", real_items, 4)):
        plain = collect(items(), browser)
        for speed in (.9, .8):
            slowed = collect((dict(i, x=v1.slowed(i["x"], speed)) for i in items()), browser)
            for path in ("v2", "network"):
                pairs = [(a[path], b[path]) for a, b in zip(plain, slowed) if a[path] and b[path]]
                out[f"{name}, speed {speed}, {path}"] = dict(pairs=len(pairs), scaled=sum(abs(b - speed * a) <= limit for a, b in pairs), unchanged=sum(abs(b - a) <= limit for a, b in pairs))
    return out


def script(name, folder=HERE):
    return (folder / name).read_text(encoding="utf-8")


def constant(name, of):
    """A literal of a reviewed script, read without running it."""
    for node in ast.parse(script(of)).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name:
            return ast.literal_eval(node.value)
    raise ValueError(name)


def cut_function(name, of, scope):
    """One function of a reviewed script, compiled without importing the script, which needs PyTorch."""
    node = next(n for n in ast.parse(script(of)).body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module([ast.parse("from __future__ import annotations").body[0], node], []), of, "exec"), scope)
    return scope[name]


def row_L2(browser):
    """People. File names, the pid stored in each file and the public index of file names, nothing else."""
    files, inside = sorted(p.name for p in PEOPLE.iterdir()), {}
    for name in files:
        with np.load(PEOPLE / name, allow_pickle=False) as d:
            inside[name] = (int(d["pid"]), len(d["rgb"]))
    mine = {n: (int(n.split("_")[0]), v) for n, v in inside.items()}
    source = json.loads(BUNDLE.joinpath("manifest.json").read_text())["provenance"]["datasets"][1]
    out = dict(lists=constant("TRAIN_PIDS", "train_browser_v2.py") == constant("TRAIN_PIDS", "evaluate_browser_v2.py") == TRAIN and constant("HELD_OUT_PIDS", "evaluate_browser_v2.py") == HELD_OUT,
               disjoint=not set(TRAIN) & set(HELD_OUT), new_people_disjoint=not set(NEW_PEOPLE) & set(TRAIN + HELD_OUT), files=len(files),
               only_expected_files=files == sorted(f"{p}_{s}.npz" for p in TRAIN + HELD_OUT for s in ("before", "after")), stored_ids_match=all(k == v[0] for k, v in mine.values()),
               windows_train=sum(v[1] for v in inside.values() if v[0] in TRAIN), windows_held_out=sum(v[1] for v in inside.values() if v[0] in HELD_OUT),
               train_windows_without_step=sum(not v1.detect_awb_step(x) for *_, x in held_out(TRAIN)), manifest={k: source.get(k) for k in ("train_subjects_count", "train_windows_used")})
    index = SCRATCH / "tmp" / "browser-v1-audit" / "mcd-index.json"
    if index.exists():
        index = json.loads(index.read_text())
        ids = sorted(int(m[1]) for f in index["siblings"] if (m := re.fullmatch(r"video/([0-9]+)_FullHDwebcam_after\.avi", f["rfilename"])))
        rank = {p: i + 1 for i, p in enumerate(ids)}
        unit_of = lambda p: int.from_bytes(hashlib.sha256(f"mirrxor-browser-v2-green-splits-v1|MCD-rPPG|{p}".encode()).digest()[:8], "big") / 2**64
        out.update(revision=index["sha"], people=len(ids), rank_64=ids[63], lowest_rank=min(rank[p] for p in TRAIN + HELD_OUT + NEW_PEOPLE),
                   new_people_rule=[p for p in ids if p > 3406 and unit_of(p) < .70][:12] == list(NEW_PEOPLE))
    return out


def row_L3(browser):
    """Shared or nearly copied windows between the groups, the new people included."""
    unit_rows = lambda v: (v - v.mean(2, keepdims=True)) / np.linalg.norm(v - v.mean(2, keepdims=True), axis=2, keepdims=True)
    stack = lambda group, folder=None: np.stack([x for *_, x in held_out(group, folder)]).reshape(-1, 600, 9).transpose(2, 0, 1)
    sets = dict(train=stack(TRAIN), held_out=stack(HELD_OUT))
    folder = TMP / "new-people" / "extracted"
    if folder.exists():
        sets["new"] = stack(NEW_PEOPLE, folder)
    out = {}
    for a, b in (("train", "held_out"), ("train", "new"), ("held_out", "new")):
        if a in sets and b in sets:
            cross = np.abs(unit_rows(sets[a]) @ unit_rows(sets[b]).transpose(0, 2, 1))
            out[f"{a} and {b}"] = dict(pairs=int(cross[0].size), highest_correlation=round(float(cross.max()), 4))
    return out


def row_L4(browser):
    """The training sampler replayed, every seed written down. Windows with their own seed are not made, all others are."""
    from experiments.browser_v2 import flicker_sim as fs
    source, plain, scenes = script("train_browser_v2.py"), set(), set()
    real_rng, real_cube = np.random.default_rng, sim._synthesize_pulse_cube
    blank, wave = np.full((600, 3, 3), 100.0), np.zeros(600)

    def note(seed=None):
        if isinstance(seed, (int, np.integer)):
            plain.add(int(seed))
        return real_rng(seed)

    def scene(name, seed):
        scenes.add((name, int(seed)))
        return sim.Trial(name, seed, name.startswith("pos"), 80.0, blank, wave)
    pair = lambda rng: fs.PairedSample(pos_rgb=blank, pos_bpm=80.0, pos_wave=wave, pos_flicker_bpm=0.0, twin_neg_rgb=blank, twin_flicker_bpm=80.0)
    weights = np.array(ast.literal_eval(re.search(r"NEG_TRAIN_WEIGHTS = np\.array\((\[.*?\])", source, re.S)[1]))
    scope = dict(np=np, math=math, POSITIVE_SCENARIOS=sim.POSITIVE_SCENARIOS, ALL_NEGATIVES=sim.ALL_NEGATIVES, NEG_TRAIN_WEIGHTS=weights / weights.sum(), WINDOW_SAMPLES=600,
                 generate_scenario=scene, synthesize_pulse_and_flicker_twin=pair, preprocess_rgb_to_f32=lambda x: np.zeros((9, 600), np.float32),
                 generate_still_face=fs.generate_still_face, generate_off_recipe_shared_noise=fs.generate_off_recipe_shared_noise, generate_near_constant_control=fs.generate_near_constant_control,
                 make_flicker_factor=lambda *a, **k: (1.0, 0.0), estimate_window_py=lambda model, x: dict(bpm=None, amp=0.0))
    sizes = {k: int(re.search(rf"    {k} = ([0-9]+)", source)[1]) for k in ("n_pairs", "n_clean_pos", "n_other_neg")}
    epochs = sorted(ast.literal_eval(re.search(r"refresh_epochs = (\{.*?\})", source)[1]))
    declared = "seed=2001," in source and "seed=2001 + epoch" in source and "seed=2002)" in source and "seed=2002 + epoch" in source
    n, fill, dev = 2 * sizes["n_pairs"] + sizes["n_clean_pos"] + sizes["n_other_neg"], cut_function("fill_synthetic_pool", "train_browser_v2.py", scope), cut_function("evaluate_dev", "train_browser_v2.py", scope)
    np.random.default_rng, sim._synthesize_pulse_cube = note, lambda rng, **k: (blank, 80.0, wave)
    try:
        for start in [2001] + [2001 + e for e in epochs]:
            fill(np.zeros((n, 9, 600), np.float32), np.zeros(n, bool), np.zeros(n), np.zeros(n), np.zeros((n, 600), np.float32), np.zeros(n, bool), sizes["n_pairs"], sizes["n_clean_pos"], sizes["n_other_neg"], start)
        train_plain, train_scenes = set(plain) - {2001 + e for e in [0] + epochs}, set(scenes)
        plain.clear(), scenes.clear()
        dev(type("Model", (), dict(eval=lambda self: None))())
    finally:
        np.random.default_rng, sim._synthesize_pulse_cube = real_rng, real_cube
    blocks = {str(b): range(b, b + 1032) for b in (21000, 22000, 31000, 32000, 41000, 42000, 51000, 61000, 62000, 71000, 72000, 81000, 82000, 91000, 92000, 95000, 96000, 105000, 106000, 115000, 116000, 125000, 126000, 291000, 292000)}
    seeds = {s for _, s in train_scenes}
    faces = {2002 + e for e in [0] + epochs}  # one seed per copy of the real training faces, see build_green_aug
    return dict(schedule_as_declared=declared, real_face_seeds=sorted(faces), real_face_seeds_shared=sorted(faces & plain), sizes=sizes, refresh=epochs, scenarios_drawn=len(train_scenes), scenario_seeds=[min(seeds), max(seeds)], direct_seeds=len(train_plain), direct_range=[min(train_plain), max(train_plain)],
                direct_seeds_inside_declared_range=sum(1000 <= s < 18000 for s in train_plain), development_scenarios=[min(s for _, s in scenes), max(s for _, s in scenes)],
                shared_with_development=dict(scenarios=len(train_scenes & scenes), direct=sorted(train_plain & plain)), evaluation_blocks_hit={k: len(seeds & set(b)) for k, b in blocks.items() if seeds & set(b)},
                direct_seeds_in_evaluation_blocks={k: len(train_plain & set(b)) for k, b in blocks.items() if train_plain & set(b)})


def row_L5(browser):
    net = Net()
    spans, w = sorted((t["byteOffset"], t["byteOffset"] + t["byteLength"]) for t in net.manifest["tensors"].values()), np.concatenate([v.ravel() for v in net.w.values()])
    x, touched = net.normalise(sim.generate_scenario("pos_clean", 91000).rgb[None]), []
    y = net.stack(x)
    for t0 in (0, 100, 300, 599):
        z = x.copy()
        z[:, :, t0] += np.random.default_rng(5).normal(0, .05, (1, 9)).astype(np.float32)
        moved = np.flatnonzero(net.stack(z)[0] != y[0])
        touched.append([t0, int(moved.min()), int(moved.max())])
    half = [float(np.abs(net.stack(x * np.float32(a))[0] - a * y[0]).max() / np.abs(a * y[0]).max()) for a in (.5, 2)]
    return dict(sha=hashlib.sha256(net.raw).hexdigest() == net.manifest["weights_sha256"], bytes=len(net.raw), values=int(w.size), finite=bool(np.isfinite(w).all()),
                no_gap_or_overlap=spans[0][0] == 0 and spans[-1][1] == len(net.raw) and all(a[1] == b[0] for a, b in zip(spans, spans[1:])), bias=any("bias" in l for l in net.manifest["layers"]),
                layers=[l["type"] for l in net.manifest["layers"]], reach=touched, within_64=all(a - 64 <= lo and hi <= a + 64 for a, lo, hi in touched),
                flat_gives_zero=not net.forward(np.full((1, 600, 3, 3), 128.0)).any(), distance_from_homogeneous={"x 0.5": round(half[0], 4), "x 2": round(half[1], 4)})


def row_L9(browser):
    """Colour of the real pulse in both groups: complex swing of every channel at the label's rate, against the background around it."""
    def colour(group):
        total, used = np.zeros((3, 3), complex), 0
        for _, _, bpm, x in held_out(group):
            y = x.mean(1) / x.mean((0, 1)) - 1
            t = np.linspace(-1, 1, 600)
            y = (y - np.polynomial.polynomial.polyval(t, np.polynomial.polynomial.polyfit(t, y, 5)).T) * np.hanning(600)[:, None]
            f = np.fft.rfft(y, 1800, axis=0)
            k = int(round(bpm)) + int(np.argmax(np.abs(f[int(round(bpm)) - 2:int(round(bpm)) + 3, 1]))) - 2
            around = np.r_[k - 14:k - 5, k + 6:k + 15]
            cov = np.outer(f[k], f[k].conj()) - f[around].T @ f[around].conj() / len(around)
            if np.abs(f[k, 1]) ** 2 > 4 * np.mean(np.abs(f[around, 1]) ** 2):
                total, used = total + cov / np.mean(np.abs(f[around, 1]) ** 2), used + 1
        values, vectors = np.linalg.eigh(total)
        v = np.real(vectors[:, -1] * np.exp(-1j * np.angle(vectors[1, -1])))
        return v / np.linalg.norm(v), used
    out, guess = {}, {"webcam value in flicker_sim.py": unit([.24, .76, .60]), "Beer-Lambert": unit([.28, .84, .46]), "de Haan": unit(BLOOD)}
    for name, group in (("training people", TRAIN), ("evaluation people", HELD_OUT)):
        v, used = colour(group)
        out[name] = dict(colour=[round(float(c), 3) for c in v], windows=used, degrees_to={k: round(math.degrees(math.acos(min(1, float(v @ g)))), 1) for k, g in guess.items()})
    return out


def row_L12(browser):
    words = r"\b(FIT|pilot|replay\d*|reserved|holdouts?|PURE|VIPL|MMPD|COHFACE|BP4D|RLAP|SCAMPS|UBFC|NIRP|EMPD|PhysFormer|RhythmFormer|safetensors|torch\.load|\.pth?)\b"
    hits = {}
    for name in ("train_browser_v2.py", "evaluate_browser_v2.py", "flicker_sim.py", "model_py.py", "test_browser_v2.py"):
        tree = ast.parse(script(name))
        for n in ast.walk(tree):  # docstrings and comments state what is excluded, so only code counts
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and ast.get_docstring(n):
                n.body = n.body[1:] or [ast.Pass()]
        body = ast.unparse(tree)
        hits[name] = dict(words=sorted({m[0] for m in re.finditer(words, body)}), paths=sorted(set(re.findall(r"""["'](/Volumes/[^"']+|https?://[^"']+)["']""", body))))
    return hits


JSC = Path("/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc")
JSC_HARNESS = """
import * as m from "./runtime.mjs";
const job = JSON.parse(readFile("job.json"));
const slice = (a) => a.buffer.slice(a.byteOffset, a.byteOffset + a.byteLength);
const { layers, tensors } = await m.parseWeightBundle(job.manifest, slice(readFile("weights.bin", "binary")));
//SHARED
const data = new Float64Array(slice(readFile("windows.f64", "binary")));
const runtime = new m.ModelRuntime(), out = { said: [], waves: [] };
await runtime.loadBundle(job.manifest, slice(readFile("weights.bin", "binary")));
for (let i = 0; i < job.n; i++) { const rgb = windows(data, i), a = runtime.estimate(rgb); out.said.push([a.bpm ?? 0, a.reason ?? ""]); out.waves.push(Array.from(rawWave(rgb))); }
print(JSON.stringify(out));
"""


def row_P3(browser):
    """The live file in JavaScriptCore, the engine of Safari."""
    net, xs = Net(), [sim.generate_scenario(sc, s).rgb for s in range(292000, 292004) for sc in sim.ALL_SCENARIOS][:64]
    folder = browser.dir / "jsc"
    folder.mkdir()
    (folder / "runtime.mjs").write_text(live_source() + "\nexport { applyActivationFloat32 as activate };\n")
    (folder / "weights.bin").write_bytes(net.raw)
    (folder / "windows.f64").write_bytes(np.stack(xs).astype("<f8").tobytes())
    (folder / "job.json").write_text(json.dumps(dict(manifest=net.manifest, n=len(xs))))
    (folder / "main.mjs").write_text(JSC_HARNESS.replace("//SHARED", v1.SHARED))
    out = json.loads(subprocess.run([str(JSC), "-m", "main.mjs"], cwd=folder, capture_output=True, text=True, check=True, timeout=200).stdout)
    node = [[r[0], r[1]] for r in browser.ask("run", np.stack(xs))["rows"]]
    return dict(windows=len(xs), wave=float(np.abs(np.array(out["waves"]) - net.forward(np.stack(xs))).max()), answers_differ_from_node=sum(a != b for a, b in zip(out["said"], node)), readings=sum(a[0] > 0 for a in out["said"]))


def torch_part():
    """P2 and L6. The authors' own PyTorch path and their own development check. Run with an interpreter that has PyTorch."""
    from experiments.browser_v2 import model_py, train_browser_v2
    import torch
    model, net, gap, differ, readings = model_py.load_browser_bundle(BUNDLE / "manifest.json"), Net(), 0.0, 0, 0
    items = [sim.generate_scenario(sc, s).rgb for sc in sim.ALL_SCENARIOS for s in range(292000, 292010)] + [sim.generate_awb_step_trial(s) for s in range(292000, 292010)]
    for x in items:
        wave = net.forward(x[None])
        with torch.no_grad():
            gap = max(gap, float(np.abs(model(torch.from_numpy(model_py.preprocess_rgb_to_f32(x)[None])).numpy() - wave).max()))
        said = model_py.estimate_window_py(model, x)["bpm"] or 0
        readings, differ = readings + (said > 0), differ + (said != (0 if v1.detect_awb_step(x) else int(v1.head(wave)[0][0])))
    dev, want = train_browser_v2.evaluate_dev(model), Net().manifest["provenance"]["best_dev_metrics"]
    return dict(torch=torch.__version__, windows=len(items), wave=gap, answers_differ=differ, readings=readings, development=dict(mine=dev, recorded=want, equal=dev == want))


def mlx_part(count=64, plain=4):
    """P4. The Apple runner on main. Run with an interpreter that has MLX."""
    folder = Path(tempfile.mkdtemp(prefix="mlx-", dir=TMP))
    try:
        (folder / "audit_mlx_conv1d.py").write_text(blob("0d17bbd:macpulse/mlx_conv1d.py"))
        sys.path.insert(0, str(folder))
        m = importlib.import_module("audit_mlx_conv1d")
        bundle, net = m.load_weight_bundle(BUNDLE / "manifest.json"), Net()
        items = [sim.generate_scenario(sc, s).rgb for s in range(292000, 292004) for sc in sim.ALL_SCENARIOS][:count]
        out = dict(runtime=m.get_runtime_metadata(), parameters=bundle.total_params)
        for name, runner, xs in (("gpu", m.MLXTemporalConv1DRunner(bundle, device="gpu"), items), ("cpu", m.MLXTemporalConv1DRunner(bundle, device="cpu"), items), ("pure Python", m.PurePythonConv1DRunner(bundle), items[:plain])):
            gap, differ, readings = 0.0, 0, 0
            for x in xs:
                wave, _ = runner.forward_waveform(x if name != "pure Python" else x.tolist())
                mine = net.forward(x[None])[0]
                if wave is not None:
                    gap = max(gap, float(np.abs(np.asarray(wave, np.float64) - mine).max()))
                said = runner.estimate(x if name != "pure Python" else x.tolist())
                want = 0 if v1.detect_awb_step(x) else int(v1.head(mine[None])[0][0])
                differ, readings = differ + ((said["bpm"] or 0) != want), readings + bool(said["bpm"])
            out[name] = dict(windows=len(xs), wave=gap, answers_differ=differ, readings=readings, info=runner.info() if callable(runner.info) else runner.info)
        return out
    finally:
        sys.path.remove(str(folder))
        shutil.rmtree(folder, ignore_errors=True)


def family_report(rows):
    out = dict(arms=table(rows, "arm"), cells=table(rows, "cell", ("v2", "live", "v1")), guard_stops={a: sum(r["guard"] for r in rows if r["arm"] == a) for a in dict.fromkeys(r["arm"] for r in rows)},
               reads_the_light={a: {p: sum(r[p] > 0 and any(abs(r[p] - f) <= 5 for f in np.atleast_1d(r["light"])) for r in rows if r["arm"] == a and r.get("light") is not None) for p in ("v2", "live", "v1")}
                                for a in dict.fromkeys(r["arm"] for r in rows)})
    return dict(out, rows=keep(rows))


def row_family(name):
    def row(browser, more=0):
        return family_report(collect(FAMILIES[name](more), browser))
    return row


def row_F13(browser, more=0):
    rows = collect(family_F13(more), browser)
    seen = {}
    for r in rows:
        seen.setdefault(r["cell"], []).append(r)
    colours = directions()
    maps = [dict(colour=[round(float(v), 3) for v in top(c)], from_blood=round(degrees_from_blood(c), 1), off_plane=round(math.degrees(math.asin(np.clip(abs(unit(c) @ LEFT), 0, 1))), 1),
                 **{p: {str(s): round(float(np.mean([r[p] > 0 for r in seen[k] if r["rms"] == s])), 3) for s in STRENGTHS} for p in ("v2", "live", "v1", "network")}) for k, c in enumerate(colours)]
    allowed = [k for k, c in enumerate(colours) if ((c >= -1e-9).all() or (c <= 1e-9).all()) and degrees_from_blood(c) >= 20]
    worst = max(allowed, key=lambda k: (np.mean([r["v2"] > 0 for r in seen[k]]), -k))
    signed = [k for k, c in enumerate(colours) if degrees_from_blood(c) >= 20]
    worst_signed = max(signed, key=lambda k: (np.mean([r["v2"] > 0 for r in seen[k]]), -k))
    again = {}
    for name, k in (("worst without negative parts", worst), ("worst of all", worst_signed)):
        confirm = collect(flickering(name, "F13 again", top(colours[k]) * (1 if colours[k].sum() >= 0 else -1), range(120)), browser)
        again[name] = dict(maps[k], confirmed=table(confirm)["all"])
    return dict(map=maps, again=again, rows=keep(rows))


def row_F16(browser, more=0):
    rows = collect(family_F16(more), browser)
    out = family_report(rows)
    out["sessions"] = {c: {p: sum(any(r[p] for r in rows if r["cell"] == c and r["session"] == s) for s in {r["session"] for r in rows}) for p in PATHS} for c in dict.fromkeys(r["cell"] for r in rows)}
    return out


# ---------- Added after the lock, without weight in the verdict ----------

# The live page at 0d17bbd in its light theme, camera on, rendered in Chrome at fixed points of one beat. Course of the drop over the beat, and
# the largest drop of the page's red, green and blue light in a laptop window (1440 x 900) and a narrow one (500 x 900).
HALO_PHASE = (0, .01, .02, .03, .04, .06, .08, .10, .12, .14, .17, .20, .25, .30, .40, .50, 1)
HALO_SHAPE = (0, .274, .564, .755, .865, .963, .988, 1, .724, .523, .311, .195, .108, .066, .027, .012, 0)
HALO_DROP = dict(laptop=(.00016, .00347, .00321), narrow=(.00049, .01045, .00963))


def camera(rng, light, dark=False, bpm=None, pulse=NORMAL):
    """A second generator. Lights add up first, then come skin, white balance and exposure, and only then the camera's sRGB curve."""
    level, sigma, truth = alive(rng, bpm, pulse=(pulse[0] * 2.2, pulse[1] * 2.2), dark=dark) if bpm else face(rng, dark=dark) + (None,)
    still = level.mean(0)
    skin = np.where(still / 255 <= .04045, still / 255 / 12.92, ((still / 255 + .055) / 1.055) ** 2.4)
    seen = skin * (1 + (level / still - 1) * (1 if bpm else 2.2)) * light / light.mean((0, 1))
    seen = np.clip(seen, 0, 1)
    return np.clip(255 * np.where(seen <= .0031308, 12.92 * seen, 1.055 * seen ** (1 / 2.4) - .055) + rng.normal(0, sigma, level.shape), 0, 255), truth


def real_halo(seeds=100):
    for view, drop in HALO_DROP.items():
        for place, share in (("lit room", (.1, .4)), ("dark room", (.6, 1))):
            for seed in range(seeds):
                rng = rng_for("A1", f"{view} {place}", seed)
                f = light_rate(rng)
                w = np.interp((f / 60 * T + rng.uniform()) % 1, HALO_PHASE, HALO_SHAPE)
                q, room = rng.uniform(*share), ROOM[list(ROOM)[seed % 4]]
                region = np.clip(q * rng.uniform(.8, 1.2, (3, 1)), 0, 1)
                light = region * (1 - np.array(drop) * w[:, None, None]) + (1 - region) * room / room[1]
                yield dict(cell=f"{view}, {place}", arm=f"{view}, {place}", truth=None, light=f, x=camera(rng, light)[0])


def second_model(seeds=120):
    """White, blue, cyan and yellow screens and a tunable white lamp in the second generator."""
    screens = dict(white=np.ones(3), blue=linear("#1e64ff"), cyan=linear("#00ffff"), yellow=linear("#ffff00"))
    for cell in ("white screen", "blue screen", "cyan screen", "yellow screen", "tunable white lamp"):
        for seed in range(seeds):
            rng = rng_for("A4", cell, seed)
            f, room, region = light_rate(rng), ROOM[("4000K", "5000K", "6500K")[seed % 3]], rng.uniform(.6, 1, (3, 1))
            w, m = shine(rng, f)[:, None, None], loguniform(rng, .006, .06)
            if cell.startswith("tunable"):
                warm, cool = ROOM["3000K"] / ROOM["3000K"][1], ROOM["6500K"] / ROOM["6500K"][1]
                light = 1 * (warm * (1 + m * region * w) + cool * (1 - m * region * w)) / 2
            else:
                light = room / room[1] + region * m * w * top(screens[cell.split()[0]] / room) * room / room[1]
            yield dict(cell=cell, arm=cell, truth=None, light=f, x=camera(rng, light)[0])


def contact_wave(rate, t, rng):
    """A pulse as a finger sensor sees it. Upstroke and second wave keep their timing in seconds, so slow hearts get more harmonics."""
    phase = np.cumsum(rate * np.gradient(t)) / 60 + rng.uniform()
    beat, since = 60 / rate, (phase % 1) * 60 / rate
    a, late = rng.uniform(.25, .55), rng.uniform(.36, .44)
    bump = lambda at, width: sum(np.exp(-.5 * ((since - at + k * beat) / width) ** 2) for k in (-1, 0, 1))
    w = bump(.17, .085) + a * bump(late, .13)
    return (w - w.mean()) / w.std()


def slow_hearts(seeds=120):
    for lo, hi in ((34, 44), (45, 54), (60, 75)):
        for seed in range(seeds):
            rng = rng_for("A5", f"{lo}", seed)
            rate = steady(rng, rng.uniform(lo, hi))(T)
            w = contact_wave(rate, T, rng)
            p, k = np.abs(np.fft.rfft(w * np.hanning(600), 1800)), int(round(rate.mean()))
            level, sigma = face(rng, pulse=NORMAL, wave=w)
            yield dict(cell=f"{lo} to {hi} BPM", arm=f"{lo} to {hi} BPM", truth=float(rate.mean()), ratio=float(p[2 * k - 3:2 * k + 4].max() / p[k - 2:k + 3].max()), x=film(rng, level, sigma))


def smaller_movement(seeds=120):
    jaw = jaw_benchmark()
    shadow = jaw._U_SHADOW
    for cell, scenario in (("chewing, no pulse", "A04_chewing_no_pulse_decoy"), ("chewing and pulse", "A01_rhythmic_chewing_decoy"), ("head bob and pulse", "A02_rhythmic_headbob_15hz_decoy")):
        for seed in range(7000, 7000 + seeds):
            size = loguniform(rng_for("A2", cell, seed), .05, 1)
            jaw._U_SHADOW = tuple(size * v for v in shadow)
            trial = jaw.generate_trial(scenario, seed)
            jaw._U_SHADOW = shadow
            yield dict(cell=cell, arm=cell, truth=trial.hr_true_bpm, light=trial.decoy_bpm, size=size, x=np.stack([np.array(getattr(trial.rois, r)) for r in ("medial_forehead", "left_malar", "right_malar")], 1))


REPAIRS = ("v2", "live", "v1", "v2 + both", "v2 + all four", "live, then v2 + all four")


def row_A3(browser):
    """What the repairs do to every family, to real people and to the added probes."""
    folder, out = TMP / "new-people" / "extracted", {}
    fresh = lambda probe, cell, seed: rng_for("R3 " + probe, cell, seed)
    streams = {n: FAMILIES[n]() for n in FAMILIES if n not in ("F13", "F16")}
    streams.update({"more irregular beats": (i for more in (1000, 2000) for i in family_F6(more) if i["arm"] == "irregular"), "known people": real_items(), "new people": real_items(NEW_PEOPLE, folder),
                    "known people, white light": v1.n1("c"), "new people, white light": white_on_real(fresh, NEW_PEOPLE, folder), "new people, shuffled": shuffles(5, NEW_PEOPLE, folder, "R3 shuffle"),
                    "weak dark skin": weak_dark(v1.rng_for), "positive scenarios": v1.trials(sim.POSITIVE_SCENARIOS, range(31000, 31100)), "quarter pulse, white or blue light": v1.n1("b", .25), "N1 a": v1.n1("a"),
                    "ramps": ramps(v1.rng_for), "negative controls": v1.trials(sim.ALL_NEGATIVES, range(293000, 293100)), "A1 real halo": real_halo(), "A2 smaller movement": smaller_movement(),
                    "A4 second light model": second_model(), "A5 slow hearts, contact wave": slow_hearts()})
    for name, stream in streams.items():
        rows = collect(stream, browser, full=name in ("F2", "F8", "known people", "weak dark skin"))
        for arm, part in (split(rows) if "arm" in rows[0] else {"": rows}).items():
            key = f"{name} {arm}".strip()
            out[key] = {p: score(part, p) for p in REPAIRS}
            if "ratio" in part[0]:
                out[key]["second harmonic"] = [round(float(np.percentile([r["ratio"] for r in part], q)), 2) for q in (10, 50, 90)]
            if "size" in part[0]:
                out[key]["by size"] = {f"{lo} to {hi}": {p: f"{sum(miss(r, p) is not None and miss(r, p) > 5 for r in some)}/{len(some)}" for p in ("v2", "live", "network")} for lo, hi in ((.05, .15), (.15, .4), (.4, 1)) if (some := [r for r in part if lo <= r["size"] < hi])}
    return out


def row_A6(browser):
    """Real faces played slower, so that a real pulse wave beats at 36 to 52 a minute. Any reading is wrong, 55 is the lowest rate the site shows."""
    folder, out = TMP / "new-people" / "extracted", {}

    def items(group, where, again):
        for key, i, bpm, x in held_out(group, where):
            rate = rng_for("A6", key, f"{i}:{again}").uniform(36, 52)
            yield dict(cell=key, truth=rate, x=v1.slowed(x, rate / bpm))
    for name, group, where in (("known people", HELD_OUT, None), ("new people", NEW_PEOPLE, folder), ("training people", TRAIN, None)):
        rows = [r for again in range(3) for r in collect(items(group, where, again), browser)]
        out[name] = {p: score(rows, p) for p in REPAIRS}
        out[name]["at twice the rate"] = {p: sum(r[p] > 0 and abs(r[p] - 2 * r["truth"]) <= 5 for r in rows) for p in REPAIRS}
        out[name]["people"] = {p: len({r["cell"].split(":")[0] for r in rows if r[p]}) for p in REPAIRS}
    return out


def row_A8(browser):
    """The light families once more without any light on the wall. The built-in estimator looks at the wall, v2 does not, so this is its worst case."""
    out = {}
    for name in ("F1", "F2", "F3", "F4", "F11", "F12", "F14"):
        for arm, rows in split(collect((dict(i, wall=None) for i in FAMILIES[name]()), browser)).items():
            out[f"{name} {arm}"] = {p: score(rows, p) for p in REPAIRS}
            if name == "F2":
                out[f"{name} {arm}"]["cells"] = {c: "/".join(str(v[p]["wrong"]) for p in ("v2", "live")) for c, v in table(rows, "cell", ("v2", "live")).items()}
    return out


WALL_HARNESS = """
import { readFileSync } from "node:fs";
const job = JSON.parse(readFileSync(process.argv[2], "utf8")), b = readFileSync(job.data);
const { evaluateFlickerPreflight } = await import("data:text/javascript;base64," + Buffer.from(job.source).toString("base64"));
const all = new Float64Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength)), size = 600 * 21, names = ["L1", "R1", "L2", "R2"];
const fine = { medianY: 120, clippedFrac: 0, sobelMaxGrad: 5, skinFrac: 0, validPixelCount: 2000, validFrameFrac: 1, temporalMad: 1 };
console.log(JSON.stringify(job.rates.map((rates, i) => {
  const at = (k) => all.subarray(i * size + k * 600, i * size + (k + 1) * 600), rgb = (k) => [at(k), at(k + 1), at(k + 2)];
  return rates.map((bpm) => bpm && evaluateFlickerPreflight({ candidateBpm: bpm, timesSec: null, faceRgbResampled: [rgb(0), rgb(3), rgb(6)],
    bgAlignedRgbResampled: Object.fromEntries(names.map((n, p) => [n, rgb(9 + 3 * p)])), bgHygiene: Object.fromEntries(names.map((n) => [n, fine])) }).vetoed ? 1 : 0);
})));
"""


def row_A7(browser, seeds=120):
    """The flicker check that main has had in front of every reading since afc40a3, with the wall in full view, its best case. A screen gives the
    wall 3% to 15% of what the face gets, a lamp in the room 50% to 120%. Patch noise as in the project's own audit, 0.16 levels."""
    screen, lamp_share = (.03, .15), (.5, 1.2)
    tinted = top(1 / (.3 * unit(linear("#a020f0")) + .7 * unit(ROOM["4000K"])))
    plan = (("cyan screen", CYAN5000, screen), ("yellow screen", top(linear("#ffff00") / ROOM["4000K"]), screen), ("white screen, purple lamp in the room", tinted, screen), ("tunable white lamp", np.array([1., 0, -1]), lamp_share),
            ("cyan lamp", CYAN5000, lamp_share), ("own halo, narrow window, dark room", None, screen), ("slow heart, strong harmonic", "heart", None))
    out = {}
    for cell, colour, share in plan:
        rows, walls = [], []
        halo = [i for i in real_halo(seeds) if i["cell"] == "narrow, dark room"] if colour is None else []
        for seed in range(seeds):
            rng = rng_for("A7", cell, seed)
            f, truth = light_rate(rng), None
            if isinstance(colour, str):
                rate = steady(rng, rng.uniform(34, 54))(T)
                level, sigma = face(rng, pulse=NORMAL, wave=heartbeat(rng, rate, T, (.5, .9)))
                x, truth, move = film(rng, level, sigma), float(rate.mean()), np.zeros((600, 3))
            elif colour is None:
                x, f = halo[seed]["x"], halo[seed]["light"]
                w = np.interp((f / 60 * T + rng.uniform()) % 1, HALO_PHASE, HALO_SHAPE)
                move = -np.array(HALO_DROP["narrow"]) * .46 * w[:, None]  # the camera's curve makes changes about half as large
            else:
                level, sigma = face(rng)
                w, m = shine(rng, f), loguniform(rng, .003, .03)
                x, move = film(rng, level * (1 + m * w[:, None, None] * rng.uniform(.6, 1, (3, 1)) * colour), sigma), m * w[:, None] * colour
            part = rng.uniform(*share) if share else 0
            wall = np.stack([rng.uniform(60, 180) * rng.uniform(.95, 1.05, 3) * (1 + part * rng.uniform(.8, 1.2) * move) + rng.normal(0, .16, (600, 3)) for _ in range(4)], 1)
            rows.append(dict(cell=cell, truth=truth, light=f, x=x))
            walls.append(np.concatenate([x.reshape(600, 9), wall.reshape(600, 12)], 1).T)
        rows, names = collect(rows, browser), ("v2", "live", "v2 + all four")
        folder = Path(tempfile.mkdtemp(prefix="wall-", dir=TMP))
        (folder / "wall.mjs").write_text(WALL_HARNESS)
        (folder / "data.f64").write_bytes(np.stack(walls).astype("<f8").tobytes())
        (folder / "job.json").write_text(json.dumps(dict(source=blob("afc40a3:webapp/public/flicker_veto.mjs"), data=str(folder / "data.f64"), rates=[[r[n] for n in names] for r in rows])))
        veto = json.loads(subprocess.run(["node", "--single-threaded", str(folder / "wall.mjs"), str(folder / "job.json")], capture_output=True, text=True, check=True).stdout)
        shutil.rmtree(folder)
        for r, v in zip(rows, veto):
            r.update({n + " in the app": 0 if stop else r[n] for n, stop in zip(names, v)})
        out[cell] = {p: score(rows, p) for n in names for p in (n, n + " in the app")}
    return out


def split(rows):
    arms = {}
    for r in rows:
        arms.setdefault(r["arm"], []).append(r)
    return arms


STUDY = {k[4:]: v for k, v in list(globals().items()) if k.startswith("row_") and k != "row_family"}
STUDY.update({k: row_family(k) for k in FAMILIES if k not in STUDY})


def main(names):
    """Rows by name. 'F1+' runs the next block of seeds of that family."""
    OUT.mkdir(parents=True, exist_ok=True)
    with Browser() as browser:
        for name in names or STUDY:
            t0 = time.process_time()
            result = STUDY[name.rstrip("+")](browser, **(dict(more=1000) if name.endswith("+") else {}))
            (OUT / f"{name}.json").write_text(json.dumps(result, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)) + "\n")
            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20 + browser.ask("rss") / 2**10
            print(f"{name}: python {time.process_time() - t0:.1f} s CPU, python + node peak {rss:.0f} MB, {time.strftime('%H:%M:%S')}", flush=True)


# ---------- The page and the tried repair ----------

STYLES_BLOB = "0d17bbd:webapp/public/styles.css"
STILL = """
/* The page lights the face. Nothing on it may beat while the camera measures. */
.streaming .halo i,
.streaming .stage,
.streaming #cam,
.streaming .kicker i,
.streaming .plot::after {
  animation: none;
}
"""


@functools.lru_cache(None)
def styles():
    path = os.environ.get("BROWSER_V2_STYLES")
    return Path(path).read_text() if path else blob(STYLES_BLOB)


def page_beats():
    """Does anything on the page still move at the displayed rate while the camera runs?"""
    beating = re.search(r"animation:\s*(ring|lens|glow)\s+var\(--pulse-period\)", styles())
    stopped = re.search(r"\.streaming \.halo i[^{}]*\.streaming \.stage[^{}]*\.streaming #cam[^{}]*\{\s*animation:\s*none", styles())
    return bool(beating and not stopped)


def write_repair(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "model_runtime.mjs").write_text(repaired(True, True, True, True))
    (folder / "styles.css").write_text(styles() + STILL)


# ---------- Tests ----------

REVIEWED = {
    "MODEL_CARD.md": "ceec25cbf8473205a1b7d0219d1a1568a62aaafc078fffe017535788f6ac4048", "NOTICE": "4d04f4755f5dc441d0ffa404c4a373b03506132ef758975b68de54ddb3373891",
    "PREREGISTRATION.md": "da1b5c3ae1efcbda74adda1c014cfa525a8b477b88d446590e22e6082aabc16c", "RESULTS.md": "99b1b7386b3e4298a5901c4d5f754a17c35a419f18c54f50ae29806425aae4ad",
    "__init__.py": "862f3b506015e459d0cb35e995535d026ae38d297943bcb9ea2985f34849b5c5", "artifacts/mirrxor-browser-v2/manifest.json": "cc2f3cb60e40d59e392efbebbdc311b0c82d1ce87a1f937a2862a222b3d15f8e",
    "artifacts/mirrxor-browser-v2/weights.bin": WEIGHTS_SHA, "evaluate_browser_v2.py": "b65859202764cb092db5277506472a8fc1a4d73c0b5ee1e0872aef91bd628583",
    "flicker_sim.py": "a6a6cee68cb3ae705d4e0bbab35e54ab264b88d0440acdcb948231b0288ee10a", "model_py.py": "999242a6f12543ad371b522d6c5a7f9c1991717aa2e34c70f8d3ddd54e26f051",
    "results.json": "a8a9df1eea1e8f3ca9de8d8eb28d263d22877cc482bed54219f4e4814a824d7c", "test_browser_v2.py": "155e49f61177917b153e5d9b7a45ed79ac1b9144867431f3fecd4485d477d395",
    "train_browser_v2.py": "d138549031463d8bad8f3d85280f7674ca83426e32d69bd7ed353c355c0b842e", "train_summary.json": "bdcc173999cd938b80002b608ddb07c589fcc8f077d7de2b29d50f013fe3b882"}


def same_file(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest() == REVIEWED[name]


def unchanged(*names):
    """Is every named thing still the reviewed one?"""
    def one(name):
        if name == "weights":
            return hashlib.sha256((BUNDLE / "weights.bin").read_bytes()).hexdigest() == WEIGHTS_SHA
        if name == "runtime":
            return v1.blob_id(live_source()) == LIVE_BLOB
        return page_beats() if name == "page" else same_file(name)
    return all(one(n) for n in names)


def defect(message, *names):
    """A confirmed defect. The test demands the right behaviour. While everything named is as reviewed, the demand has to fail with
    this message. In gate mode, or once one of them changed, it is an ordinary test."""
    def wrap(test):
        @functools.wraps(test)
        def run(self):
            if GATE or not unchanged(*names):
                return test(self)
            with self.assertRaisesRegex(AssertionError, message):
                test(self)
        return run
    return wrap


READY = (BUNDLE / "weights.bin").exists() and shutil.which("node") is not None and live_source() is not None
HAVE_PEOPLE = PEOPLE.is_dir()


@unittest.skipUnless(READY, "needs the weights, Node and the git blobs of the runtimes")
class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.browser = Browser()

    @classmethod
    def tearDownClass(cls):
        cls.browser.__exit__()

    def rows(self, stream, only=None, every=1, full=False):
        """Windows of one arm, on request every nth of them."""
        picked = (i for i in stream if only is None or i["arm"].startswith(only))
        return collect((i for n, i in enumerate(picked) if n % every == 0), self.browser, full=full)

    def not_high(self, rows, what):
        mine, theirs = score(rows)["w"], score(rows, "live")["w"]
        self.assertTrue(mine <= 5 or mine <= theirs + 1, f"{what}: {mine}% wrong readings, the built-in estimator {theirs}%")


class Holds(Audit):
    """What the audit confirmed. In gate mode a repaired version has to keep it."""

    @unittest.skipIf(GATE, "the gate is for a changed version")
    def test_reviewed_files_are_the_reviewed_ones(self):
        self.assertEqual([n for n in REVIEWED if not same_file(n)], [])

    def test_browser_numpy_and_both_runtimes_agree(self):
        r = row_P1(self.browser, 5)
        self.assertEqual([r[k] for k in ("wave", "wave_cc08", "trace", "repaired_copies", "v1_direct")], [0] * 5)
        if unchanged("runtime"):
            self.assertEqual([r[k] for k in ("rate", "reason", "guard", "cc08")], [0] * 4)

    @unittest.skipUnless(HAVE_PEOPLE and unchanged("weights", "runtime", "results.json"), "describes the reviewed version, needs the cached CC BY windows")
    def test_recorded_numbers(self):
        g1, f, differs = recorded()["G1_heldout_mcd"], recorded()["G2_G3_flicker"], {}
        for name, stream, want in (("real", real_items(), g1["real"]), ("shuffled", shuffles(0), g1["shuffled_89"]), ("N1a", v1.n1("a"), f["N1a_720"]), ("N1c", v1.n1("c"), f["N1c_real_267"])):
            compare(score(collect(stream, self.browser)), want, name, differs, [])
        self.assertEqual(differs, {})

    def test_invalid_input_is_never_read(self):
        r = row_F11d(self.browser)
        self.assertEqual(({k: v["v2"] for k, v in r["cases"].items() if v["v2"]}, {k: v["message"] for k, v in r["cases"].items() if v["errors"]}, r["one_bad_value"]["readings"], r["fallbacks"]), ({}, {}, 0, 0))
        self.assertEqual([k for k, v in r["bundles"].items() if v == "loaded"], ["one bit changed, no hash", "as released"])

    def test_no_reading_without_weights(self):
        with Browser(bytes(len(Net().raw))) as empty:
            self.assertEqual(score(collect(v1.clear_pulses(40), empty))["readings"], 0)

    def test_still_reads_pulses(self):
        """Keeps a version that refuses everything from passing the gate."""
        self.assertGreaterEqual(score(collect(v1.clear_pulses(60), self.browser))["right"], 57)
        weak = score([r for r in collect((i for i in weak_dark(v1.rng_for) if i["cell"] == "D"), self.browser)])
        self.assertGreaterEqual(weak["right"], 140)
        self.assertLessEqual(weak["w"], 1)

    @unittest.skipUnless(HAVE_PEOPLE, "needs the cached CC BY windows")
    def test_people_are_disjoint(self):
        r = row_L2(self.browser)
        self.assertTrue(r["lists"] and r["disjoint"] and r["only_expected_files"] and r["stored_ids_match"])

    def test_white_and_blue_light_are_not_read(self):
        fresh = collect((i for n, i in enumerate(unseen_light("browser-v2-audit-fresh")) if n % 4 == 0), self.browser)
        other = self.rows((i for i in second_model(60)), "white screen") + self.rows((i for i in second_model(60)), "blue screen")
        self.assertLessEqual(score(fresh + other)["w"], 1)

    def test_other_cameras_and_dark_noisy_faces(self):
        rows = self.rows(family_F7(), "a", 3) + self.rows(family_F7(), "b", 6) + self.rows(family_F15(), None, 8) + [r for r in self.rows(family_F5(), None, 4)]
        self.assertLessEqual(score(rows)["w"], 1)

    def test_fresh_negative_controls(self):
        self.assertLessEqual(score(collect(v1.trials(sim.ALL_NEGATIVES, range(291000, 291040)), self.browser))["w"], 1)


class Defects(Audit):
    """What has to change. The numbers behind each are in AUDIT_V2_REPORT.md."""

    @defect("coloured light: .*% wrong", "weights", "runtime")
    def test_coloured_light_far_from_blood(self):
        self.not_high(self.rows(family_F2(), "a", 2), "coloured light")

    @defect("tunable white lamp: .*% wrong", "weights", "runtime")
    def test_tunable_white_lamp(self):
        self.not_high(self.rows(family_F3(), "a"), "tunable white lamp")

    @defect("two lamps: .*% wrong", "weights", "runtime")
    def test_two_lamps(self):
        self.not_high(self.rows(family_F4(), "same rate"), "two lamps")

    @defect("slow heart: .*% wrong", "weights", "runtime")
    def test_slow_heart_is_not_doubled(self):
        for arm in ("45 to 54, strong", "34 to 44, strong"):
            self.not_high(self.rows(family_F8(), arm), "slow heart")
        self.not_high(self.rows((i for i in slow_hearts(60)), "34"), "slow heart")

    @defect("irregular beats: .*% wrong", "weights", "runtime")
    def test_irregular_beats(self):
        self.not_high(self.rows(family_F6(), "irregular") + self.rows(family_F6(1000), "irregular"), "irregular beats")

    @defect("red near the top: .*% wrong", "weights", "runtime")
    def test_red_near_the_top_of_the_range(self):
        self.not_high(self.rows(family_F11(), "a"), "red near the top")

    @defect("one channel pinned: .*% wrong", "weights", "runtime")
    def test_one_channel_pinned(self):
        self.not_high(self.rows(family_F11(), "b"), "one channel pinned")

    @defect("the site's own halo: .*% wrong", "weights", "runtime", "page")
    def test_own_halo_on_the_light_theme(self):
        if not page_beats():
            self.skipTest("nothing on the page beats while the camera measures")
        self.not_high(self.rows(family_F12(), "light theme"), "the site's own halo")
        self.not_high(self.rows(real_halo(60), "narrow"), "the site's own halo")

    @defect("the card does not name", "MODEL_CARD.md")
    def test_card_names_the_limits(self):
        text = " ".join(script("MODEL_CARD.md").lower().split())
        wanted = {"light other than green": r"greener than white|cyan (light|screens?|lamps?)", "rooms with coloured lamps": r"(pink|purple|colou?red)[- ](lamp|light|room|lit)", "slow hearts": r"(below|under) 55|slow heart|bradycardia|twice (the|its|their)",
                  "irregular beats": r"irregular|arrhythmi", "failed gates": r"(four|4|three|3) of (the )?(eight|8)|gates? (failed|missed)|(failed|missed) .{0,40}gate",
                  "the estimator without weights": r"built-in|builtin|untrained|pos/chrom|without weights", "coverage on new people": r"new people|twelve|12 (other|new|more) (people|participants)|does not generali[sz]e"}
        missing = [k for k, pattern in wanted.items() if not re.search(pattern, text)]
        self.assertEqual(missing, [], "the card does not name " + ", ".join(missing))

    @defect("RESULTS.md leaves out", "RESULTS.md")
    def test_results_tell_everything(self):
        text = " ".join(script("RESULTS.md").split())
        missing = [k for k, pattern in {"52 of 600 under tinted light": r"52 ?/ ?600", "the first scoring under lock 1": r"(?i)nine (evaluations|times|scorings)|first evaluation|(?<![0-9])1/1(?![0-9,])", "the live built-in estimator": r"ff7b5dc|0d17bbd|ca4bc6f"}.items() if not re.search(pattern, text)]
        self.assertEqual(missing, [], "RESULTS.md leaves out " + ", ".join(missing))

    @defect("not true for these weights", "model_py.py")
    def test_statements_in_the_code(self):
        net = Net()
        x = net.normalise(next(v1.clear_pulses(1))["x"][None])
        a, b = net.stack(x)[0], net.stack(x * np.float32(2))[0]
        homogeneous = float(np.abs(b - 2 * a).max()) <= 1e-3 * float(np.abs(2 * a).max())
        self.assertTrue(homogeneous or "homogeneity" not in script("model_py.py"), "exact homogeneity is promised, but not true for these weights")

    @defect("promised in the lock", "flicker_sim.py", "PREREGISTRATION.md")
    def test_training_light_holds_what_the_lock_promises(self):
        from experiments.browser_v2 import flicker_sim as fs
        rng = np.random.default_rng(1)
        drawn = np.array([fs.sample_non_blood_illuminant(rng) for _ in range(5000)])
        green = float(np.mean(drawn[:, 1] > 1.15 * np.maximum(drawn[:, 0], drawn[:, 2])))
        told = "green-shifted" in (script("RESULTS.md") + script("MODEL_CARD.md")).lower()
        self.assertTrue(green > 0 or told, "green-shifted light is promised in the lock, never drawn, and the results do not say so")

    @defect("share a window", "train_browser_v2.py", "MODEL_CARD.md")
    def test_training_and_development_share_no_window(self):
        r = row_L4(self.browser)
        self.assertEqual((r["evaluation_blocks_hit"], r["shared_with_development"]["scenarios"], r["real_face_seeds_shared"]), ({}, 0, []))
        told = re.search(r"(?i)one of (the )?160|one development window|shared? .{0,40}development", script("MODEL_CARD.md"))
        self.assertTrue(told or not r["shared_with_development"]["direct"], f"training and development share a window, seed {r['shared_with_development']['direct']}, and the card does not say so")

    @defect("development seeds", "artifacts/mirrxor-browser-v2/manifest.json")
    def test_manifest_names_the_development_seeds_used(self):
        used = row_L4(self.browser)["development_scenarios"]
        said = json.loads((BUNDLE / "manifest.json").read_text())["provenance"]["datasets"][0].get("dev_seed_block")
        self.assertEqual(said, f"{used[0]}..{used[1]}", "the manifest names other development seeds than the code uses")


if __name__ == "__main__":
    if sys.argv[1:2] == ["repair"]:
        write_repair(sys.argv[2])
    elif sys.argv[1:2] == ["study"]:
        main(sys.argv[2:])
    elif sys.argv[1:2] in (["torch"], ["mlx"]):
        print(json.dumps(torch_part() if sys.argv[1] == "torch" else mlx_part(), indent=1, default=str))
    else:
        unittest.main()
