// Independent audit of the unified web preflight at 2bf7fa0. See ../AUDIT_PREFLIGHT_PLAN.md (locked first) and
// ../AUDIT_PREFLIGHT_REPORT.md.
//
//   node --test test/preflight_unified_audit.test.mjs      passes while the defects are as the report describes them
//   WEB_PREFLIGHT_AUDIT_GATE=1                             the same probes demand the locked limits. Gate for a repair
//   WEB_PREFLIGHT_AUDIT_ROOT=<folder>                      another copy of webapp/
//   WEB_PREFLIGHT_AUDIT_FULL=1                             full sample sizes, both versions side by side
//   WEB_PREFLIGHT_AUDIT_SEED=42000                         other seeds
//   WEB_PREFLIGHT_AUDIT_CELLS=<regex>                      only some cells of P2, P3c, P4 and P5, to split a full run. Prints, does not judge
//   CHROMIUM_PATH=<binary>                                 adds the probes on the real page
//
// Everything is synthetic and stays on this machine. No camera is opened.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import vm from "node:vm";
import v8 from "node:v8";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "../..");
const ROOT = path.resolve(process.env.WEB_PREFLIGHT_AUDIT_ROOT || path.join(HERE, ".."));
const GATE = process.env.WEB_PREFLIGHT_AUDIT_GATE === "1";
const FULL = process.env.WEB_PREFLIGHT_AUDIT_FULL === "1";
const CELLS = process.env.WEB_PREFLIGHT_AUDIT_CELLS ? new RegExp(process.env.WEB_PREFLIGHT_AUDIT_CELLS) : null;
const wanted = (cell) => !CELLS || CELLS.test(cell);
const SEED = Number(process.env.WEB_PREFLIGHT_AUDIT_SEED || 41000);
const STRIP_SEED = SEED + 10000;
const LIVE = "ff7b5dc";
const TAU = 2 * Math.PI;
const read = (file) => fs.readFileSync(path.join(ROOT, file), "utf8");
const at = (file) => import(pathToFileURL(path.join(ROOT, file)).href);

// A defect is either still as reported (default) or gone (gate).
function judge(t, label, value, { safe, reported }) {
  t.diagnostic(`${label}: ${typeof value === "string" ? value : JSON.stringify(value)}`);
  if (GATE) assert.ok(safe, `${label} breaks the locked limit: ${JSON.stringify(value)}`);
  else assert.ok(reported, `${label} is no longer as reported: ${JSON.stringify(value)}`);
}
const pct = (x) => Math.round(1000 * x) / 10;
function wilson(k, n, z = 1.96) {
  if (!n) return [0, 1];
  const p = k / n, d = 1 + (z * z) / n, c = p + (z * z) / (2 * n);
  const h = z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n));
  return [Math.max(0, (c - h) / d), Math.min(1, (c + h) / d)];
}

// ---------- Versions under test ----------

const fromLive = (file) =>
  execFileSync("git", ["show", `${LIVE}:webapp/${file}`], { cwd: REPO, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });

// Import a camera.js text. `extra` exports private functions, `edit` adds a spy. The reviewed file is never written.
function cameraFrom(text, { extra = "", edit = (s) => s } = {}) {
  const src = edit(text).replace(/from "\.\/([^"]+)"/g, (_, f) => `from "${pathToFileURL(path.join(ROOT, "public", f)).href}"`);
  return import("data:text/javascript;base64," + Buffer.from(src + "\n" + extra).toString("base64"));
}
const spy = (s) =>
  s
    .replace("const flicker = evaluateFlickerPreflight({", "const flicker = globalThis.__audit.flicker = evaluateFlickerPreflight({")
    .replace("lighting = evaluateLightingPreflight({", "lighting = globalThis.__audit.lighting = evaluateLightingPreflight({");
globalThis.__audit = {};

const { startCamera, sampleBackgroundStrips } = await at("public/camera.js");
const watched = await cameraFrom(read("public/camera.js"), { edit: spy, extra: "export { resampleWindow };" });
const { evaluateFlickerPreflight } = await at("public/flicker_veto.mjs");
const { ModelRuntime } = await at("public/model_runtime.mjs");
const { skinProbability, roisFromFaceBox } = await at("public/face_tracker.mjs");
const { SessionStats } = await at("public/session_stats.mjs");
const { summarize } = await at("public/account.mjs");
const { validFeedback } = await at("lib/feedback.mjs");
let live = null; // camera.js of the live version, when the history is at hand
try {
  live = await cameraFrom(fromLive("public/camera.js"));
} catch {}

// ---------- Scenes ----------

function rng32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const gaussOf = (rng) => () => Math.sqrt(-2 * Math.log(Math.max(1e-12, rng()))) * Math.cos(TAU * rng());
function ar1(gauss, n, dt, tau, std) {
  const keep = Math.exp(-dt / tau), kick = std * Math.sqrt(1 - keep * keep);
  let x = gauss() * std;
  return Float64Array.from({ length: n }, () => {
    const v = x;
    x = keep * x + kick * gauss();
    return v;
  });
}
const NOISE = Float32Array.from({ length: 1 << 19 }, gaussOf(rng32(7)));
const NM = NOISE.length - 1;

// Skin, light and pulse strength as in the project's own benchmark (2746812:scenarios.py).
const SKIN = {
  "I-II": { albedo: [0.95, 1.1], rg: 1.14, bg: 0.92, ac: [0.0038, 0.0045] },
  "III-IV": { albedo: [0.68, 0.84], rg: 1.16, bg: 0.84, ac: [0.0029, 0.0036] },
  "V-VI": { albedo: [0.35, 0.48], rg: 1.18, bg: 0.74, ac: [0.0021, 0.0026] },
};
const LIGHT = {
  daylight: { tint: [1.08, 1, 0.88], u: [0.43, 0.78, 0.45], contrast: 1 },
  monitor: { tint: [1.06, 1, 0.9], u: [0.27, 0.85, 0.46], contrast: 1.09 },
  tungsten: { tint: [1.66, 1, 0.54], u: [0.33, 0.8, 0.5], contrast: 1.04 },
};
const SHIRT = { navy: [30, 34, 48], grey: [90, 92, 96], white: [205, 205, 205] };
// NOISY is the locked camera. QUIET was added after the lock: with NOISY the live version reads no dark skin at all.
const NOISY = { white: 2, block: 0.41 };
const QUIET = { white: 1, block: 0 };
const cover = (d) => (d <= -0.7 ? 1 : d >= 0.7 ? 0 : 0.5 - 0.5 * Math.sin((Math.PI / 2) * (d / 0.7)));

function makeScene({
  seed = SEED, skin = "I-II", light = "daylight", lux = 75, wall = 120, shirt = "grey", bpm = null, seconds = 60, fps = 30, uneven = true,
  faceWidth = 0.28, cx = 0.5, cy = 0.44, side = 0, falloff = 0.25, white = 2, block = 0.41, blockPx = 16, pulse = 1, texture = 0.02,
  width = 320, height = 240, hand = null, passer = null, pane = 0, longHair = false, lamp = null, move = null, dim = null, grain = null, drift = 0,
} = {}) {
  const rng = rng32(seed), gauss = gaussOf(rng), w = width, h = height, S = SKIN[skin], L = LIGHT[light];
  const n = Math.round(seconds * fps) + 1, dt = 1 / fps;
  const g0 = Math.max(28, Math.min(145, 112 * Math.sqrt(lux / 75))) * (S.albedo[0] + rng() * (S.albedo[1] - S.albedo[0]));
  const skinRgb = [g0 * L.tint[0] * S.rg, g0, g0 * L.tint[2] * S.bg];
  const ac = (S.ac[0] + rng() * (S.ac[1] - S.ac[0])) * L.contrast * pulse, amp = L.u.map((u) => (u / L.u[1]) * ac);
  const hr = bpm ?? 62 + rng() * 50;
  const times = Float64Array.from({ length: n }, (_, i) => {
    const j = uneven ? Math.max(-0.25, Math.min(0.25, 0.024 * gauss())) * dt : 0;
    return i * dt + (i ? j : 0);
  });
  const rsa = 0.2 + rng() * 0.08, p0 = rng() * TAU, p1 = rng() * TAU, rate = (13 + rng() * 4) / 60, b0 = rng();
  const beat = Float64Array.from(times, (t) => {
    const ph = TAU * (hr / 60) * t + p0 + (0.02 / rsa) * Math.sin(TAU * rsa * t + p1);
    return Math.sin(ph) + 0.25 * Math.sin(2 * ph + 0.4);
  });
  const breath = Float64Array.from(times, (t) => {
    const x = (t * rate + b0) % 1;
    return x < 0.4 ? 0.5 - 0.5 * Math.cos((Math.PI * x) / 0.4) : 0.5 + 0.5 * Math.cos((Math.PI * (x - 0.4)) / 0.6);
  });
  const hx = ar1(gauss, n, dt, 1.5, 0.25), hy = ar1(gauss, n, dt, 1.5, 0.2), by = ar1(gauss, n, dt, 1, 0.1), dr = ar1(gauss, n, dt, 4, drift);

  const wallL = new Float32Array(w * h * 3), body = new Float32Array(w * h * 4), head = new Float32Array(w * h * 4), mask = new Float32Array(w * h);
  const fx = cx * w, fy = cy * h, rx = (faceWidth * w) / 2, ry = rx * 1.32, top = fy + ry * 1.28;
  for (let y = 0, k = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const p = y * w + x, i = p * 4, shade = 1 + 0.06 * (x / w - 0.5) - 0.06 * (y / h - 0.5);
      for (let c = 0; c < 3; c++) wallL[k++] = pane && x > (1 - pane) * w ? 262 : wall * [1, 1, 0.98][c] * shade;
      // Neck and sloping shoulders.
      const dx = Math.abs(x - fx), edge = top + Math.max(0, (dx - rx * 0.55) / (rx * 2.2)) ** 1.5 * ry * 0.75;
      const sh = dx < rx * 3 ? cover(edge - y) * cover(dx - rx * 2.95) : 0, nk = y > fy + ry * 0.7 ? cover(dx - rx * 0.5) : 0;
      const a = Math.max(sh, nk), fold = 0.85 + 0.15 * Math.sin(x * 0.21 + y * 0.13);
      if (a) {
        for (let c = 0; c < 3; c++) body[i + c] = sh >= nk ? SHIRT[shirt][c] * fold : skinRgb[c] * 0.72;
        body[i + 3] = a;
      }
      // Shaded face with a fixed fine texture, eyes, mouth and hair.
      const u = (x - fx) / rx, v = (y - fy) / ry, face = cover((Math.hypot(u, v) - 1) * rx);
      const hair = longHair ? cover((Math.hypot(u / 1.45, (Math.min(v, 0) + 0.08) / 1.14) - 1) * rx) * cover(y - fy - ry * 1.5) : v < 0.25 ? cover((Math.hypot(u / 1.12, (v + 0.08) / 1.12) - 1) * rx) : 0;
      const b = Math.max(face, hair);
      if (!b) continue;
      if ((v < -0.78 + 0.05 * Math.sin(x * 0.7) || face < 0.5) && hair) [head[i], head[i + 1], head[i + 2]] = [34, 30, 28];
      else {
        const eye = Math.hypot((Math.abs(u) - 0.42) / 0.17, (v + 0.12) / 0.07) < 1, lip = Math.hypot(u / 0.3, (v - 0.58) / 0.07) < 1;
        const m = (1 - falloff * u * u) * (1 + side * u) * (1 + texture * NOISE[(y * 397 + x * 31 + seed) & NM]) * (eye ? 0.45 : lip ? 0.8 : 1);
        for (let c = 0; c < 3; c++) head[i + c] = skinRgb[c] * m;
        mask[p] = face;
      }
      head[i + 3] = b;
    }
  let hx0 = w, hx1 = 0, hy0 = h, hy1 = 0, by0 = h;
  for (let p = 0; p < w * h; p++) {
    if (head[p * 4 + 3] > 0) {
      hx0 = Math.min(hx0, p % w); hx1 = Math.max(hx1, p % w); hy0 = Math.min(hy0, (p / w) | 0); hy1 = Math.max(hy1, (p / w) | 0);
    }
    if (body[p * 4 + 3] > 0) by0 = Math.min(by0, (p / w) | 0);
  }
  const px = new Float32Array(w * h * 3), bw = Math.ceil(w / blockPx), blk = new Float32Array(bw * Math.ceil(h / blockPx) * 3);
  const clip = (v, hi) => (v < 0 ? 0 : v > hi ? hi : v);

  // Paste a layer moved by (dx, dy) pixels, with bilinear edges.
  function paste(l, dx, dy, x0, x1, y0, y1, light1, pulseNow, t) {
    const xi = Math.floor(dx), yi = Math.floor(dy), xf = dx - xi, yf = dy - yi;
    const w00 = (1 - xf) * (1 - yf), w10 = xf * (1 - yf), w01 = (1 - xf) * yf, w11 = xf * yf;
    for (let y = clip(y0 + yi, h - 1); y <= clip(y1 + yi + 1, h - 1); y++) {
      const lm = lamp ? lamp(t, y / h) : null, ya = clip(y - yi, h - 1), yb = clip(y - yi - 1, h - 1);
      for (let x = clip(x0 + xi, w - 1); x <= clip(x1 + xi + 1, w - 1); x++) {
        const xa = clip(x - xi, w - 1), xb = clip(x - xi - 1, w - 1);
        const p = (ya * w + xa) * 4, q = (ya * w + xb) * 4, r = (yb * w + xa) * 4, z = (yb * w + xb) * 4;
        const ap = l[p + 3] * w00, aq = l[q + 3] * w10, ar = l[r + 3] * w01, az = l[z + 3] * w11, a = ap + aq + ar + az;
        if (a <= 0) continue;
        const k = (y * w + x) * 3, sk = pulseNow ? mask[ya * w + xa] * pulseNow : 0;
        for (let c = 0; c < 3; c++) {
          const v = (l[p + c] * ap + l[q + c] * aq + l[r + c] * ar + l[z + c] * az) * light1 * (1 - amp[c] * sk) * (lm ? 1 + lm[c] : 1);
          px[k + c] = px[k + c] * (1 - a) + v;
        }
      }
    }
  }
  function draw(i, out) {
    const t = times[i], l = 1 + dr[i], m = move ? move(t) : [0, 0];
    for (let k = 0; k < px.length; k++) px[k] = wallL[k] * l;
    if (lamp)
      for (let y = 0, k = 0; y < h; y++) {
        const lm = lamp(t, y / h);
        for (let x = 0; x < w; x++) for (let c = 0; c < 3; c++, k++) px[k] *= 1 + lm[c];
      }
    if (passer && t >= passer.at && t <= passer.at + passer.seconds) {
      const x0 = Math.round((-0.16 + (1.16 * (t - passer.at)) / passer.seconds) * w), x1 = x0 + Math.round(0.15 * w);
      for (let y = Math.round(h * 0.14); y < h; y++)
        for (let x = Math.max(0, x0); x < Math.min(w, x1); x++) [px[(y * w + x) * 3], px[(y * w + x) * 3 + 1], px[(y * w + x) * 3 + 2]] = [58, 60, 70];
    }
    paste(body, m[0], m[1] + by[i] - breath[i], 0, w - 1, by0 - 2, h - 1, 1, 0, t);
    paste(head, m[0] + hx[i], m[1] + hy[i], hx0, hx1, hy0, hy1, 1, beat[i], t);
    if (hand && t >= hand.at && t <= hand.at + hand.seconds) {
      const y0 = h * (1.12 - 0.42 * Math.sin((Math.PI * (t - hand.at)) / hand.seconds)), x0 = w * 0.12, r1 = w * 0.07, r2 = h * 0.17;
      for (let y = Math.max(0, Math.floor(y0 - r2)); y < Math.min(h, y0 + r2); y++)
        for (let x = Math.max(0, Math.floor(x0 - r1)); x < x0 + r1; x++)
          if (((x - x0) / r1) ** 2 + ((y - y0) / r2) ** 2 <= 1) for (let c = 0; c < 3; c++) px[(y * w + x) * 3 + c] = skinRgb[c];
    }
    if (dim) { const d = dim(t); for (let k = 0; k < px.length; k++) px[k] *= d; }
    const f = grain ? grain(t) : 1, fine = white * f;
    for (let k = 0; k < blk.length; k++) blk[k] = block * f * NOISE[(rng() * NOISE.length) | 0];
    for (let y = 0, k = 0, d = 0, o = (rng() * NOISE.length) | 0; y < h; y++) {
      const br = ((y / blockPx) | 0) * bw * 3;
      for (let x = 0; x < w; x++, d += 4) {
        const bi = br + ((x / blockPx) | 0) * 3;
        out[d] = px[k++] + fine * NOISE[o++ & NM] + blk[bi];
        out[d + 1] = px[k++] + fine * NOISE[o++ & NM] + blk[bi + 1];
        out[d + 2] = px[k++] + fine * NOISE[o++ & NM] + blk[bi + 2];
        out[d + 3] = 255;
      }
    }
  }
  return { n, times, draw, hr, skinRgb, mask, width: w, height: h };
}

// LED lamp with the project's numbers (923f375): 120 Hz seen at 29.7 fps is a beat of 72 a minute.
function lampOf({ hz = 120, fps = 29.7, depth = 0.15, red = true, cycles = 1.2, tint = [1, 1, 1] } = {}) {
  const alias = hz - Math.round(hz / fps) * fps, w = TAU * hz * 0.0081, gain = red ? 1 / Math.hypot(1, w) : 1, lag = red ? -Math.atan(w) : 0;
  const a = (depth * Math.sin(Math.PI * hz * 0.004)) / (Math.PI * hz * 0.004) / 2.2;
  const f = (t, y) => {
    const ph = TAU * (alias * t + cycles * y);
    return [a * tint[0] * gain * Math.cos(ph + lag), a * tint[1] * Math.cos(ph), a * tint[2] * Math.cos(ph)];
  };
  f.bpm = Math.abs(alias) * 60;
  return f;
}

// ---------- Running a camera without a browser ----------

function makeRig(width, height, { videoWidth = width, videoHeight = height, settings } = {}) {
  let now = 0;
  const pixels = new Uint8ClampedArray(width * height * 4), timers = new Set(), saved = [], cams = [];
  const ctx = { drawImage() {}, getImageData: () => ({ data: pixels }) };
  const swap = (key, value) => {
    saved.push([key, Object.getOwnPropertyDescriptor(globalThis, key)]);
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  };
  swap("window", new EventTarget());
  swap("document", Object.assign(new EventTarget(), { hidden: false, createElement: () => ({ getContext: () => ctx }) }));
  swap("setInterval", (fn) => { const id = { fn }; timers.add(id); return id; });
  swap("clearInterval", (id) => timers.delete(id));
  swap("performance", { now: () => now });
  swap("navigator", {});
  return {
    pixels, timers, cams,
    async open(start, options = {}) {
      const cam = { readings: [], states: [], stops: 0, callback: null, shown: null, track: null, fresh: false };
      const track = Object.assign(new EventTarget(), {
        stop() { cam.stops++; },
        getSettings: () => settings ?? { width: videoWidth, height: videoHeight, frameRate: 30 },
      });
      globalThis.navigator = { mediaDevices: { getUserMedia: async () => ({ getTracks: () => [track], getVideoTracks: () => [track] }) } };
      const video = {
        videoWidth, videoHeight, readyState: 4, play: async () => {}, pause() {},
        requestVideoFrameCallback(fn) { cam.callback = fn; return 1; },
        cancelVideoFrameCallback() { cam.callback = null; },
      };
      const handle = await start(video, {
        ...options,
        onState: (s) => { cam.states.push(s); options.onState?.(s); },
        onTrack: (tr) => { cam.track = tr; options.onTrack?.(tr); },
        onReading: (r) => { cam.readings.push(r); cam.shown = r; cam.fresh = true; options.onReading?.(r); },
      });
      cam.stop = handle.stop;
      cams.push(cam);
      return cam;
    },
    push(sec) {
      now = sec * 1000;
      for (const c of cams) { const f = c.callback; c.fresh = false; c.callback = null; f?.(now, { mediaTime: sec }); }
    },
    close() {
      for (const c of cams) c.stop?.();
      for (const [k, d] of saved.reverse()) d ? Object.defineProperty(globalThis, k, d) : delete globalThis[k];
    },
  };
}

// One scene through the candidate and, with full history, through the live version on the same frames and clock.
// Without it the candidate's own estimator tells what the live page shows. P6 checks that both are the same.
async function session(options, { both = FULL, size = {}, camera = {} } = {}) {
  const s = makeScene(options), rig = makeRig(s.width, s.height, { videoWidth: size.w ?? 640, videoHeight: size.h ?? 480 });
  const said = [], runtime = new ModelRuntime(), estimate = runtime.estimate.bind(runtime);
  runtime.estimate = (...a) => { const r = estimate(...a); said.push(r); return r; };
  const out = { hr: s.hr, windows: 0, right: 0, wrong: 0, lost: 0, vetoed: 0, red: 0, redAll: 0, astray: 0, rules: {}, hints: {}, rows: [], leak: null };
  try {
    const old = both && live ? await rig.open(live.startCamera) : null, cam = await rig.open(watched.startCamera, { runtime, ...camera });
    for (let i = 0; i < s.n; i++) {
      s.draw(i, rig.pixels);
      globalThis.__audit = {};
      said.length = 0;
      rig.push(s.times[i]);
      if (i === 90) out.track = cam.track;
      const { flicker, lighting } = globalThis.__audit;
      if (!flicker) continue; // one evaluation per second, after 20 s
      const liveBpm = old ? (old.shown.status === "ready" ? old.shown.bpm : null) : said[0].bpm;
      const right = liveBpm != null && Math.abs(liveBpm - s.hr) <= 5, shown = cam.shown.status === "ready" ? cam.shown.bpm : null;
      out.windows++;
      if (flicker.vetoed) out.vetoed++;
      if (liveBpm != null && !right) out.wrong++;
      const red = lighting?.severity === "block";
      if (/^(Uneven|Colored) light$/.test(lighting?.headline)) out.astray++; // the light of every scene is even
      if (red) { out.redAll++; for (const r of lighting.reasons) out.hints[r] = (out.hints[r] ?? 0) + 1; }
      if (right) {
        out.right++;
        if (red) out.red++;
        if (shown == null) { out.lost++; for (const r of flicker.triggers) out.rules[r] = (out.rules[r] ?? 0) + 1; }
      }
      out.rows.push({ t: s.times[i], live: liveBpm, shown, vetoed: flicker.vetoed, lighting, flicker });
    }
    out.cam = cam;
    out.scene = s;
    out.pixels = Uint8ClampedArray.from(rig.pixels);
  } finally {
    rig.close();
  }
  return out;
}
const total = (rows, key) => rows.reduce((a, r) => a + r[key], 0);
const share = (rows) => total(rows, "lost") / Math.max(1, total(rows, "right"));
// 95% interval over whole sessions, so that overlapping windows are not counted as independent.
function interval(rows, of = share) {
  if (rows.length < 3) return null;
  const rng = rng32(1), draws = Array.from({ length: 1000 }, () => of(rows.map(() => rows[(rng() * rows.length) | 0]))).sort((a, b) => a - b);
  return [draws[25], draws[974]];
}
const span = (i) => (i ? ` [${pct(i[0])}-${pct(i[1])}]` : "");

// ---------- Strips without pixels: many independent windows ----------
// Noise of the project's own simulator (923f375): 0.16 levels per patch, 0.18 per row, frame times uneven by 2.4%.

const runtime = new ModelRuntime();
function stripWindow({ seed, wall = 120, uneven = true, sides = "both", drift = 0, lamp = null, skin = null, pulse = 1, fps = 30, faceNoise = 0.16, candidate = "true", bpm = null, blank = null }) {
  const rng = rng32(seed), g = gaussOf(rng), n = Math.ceil(20.2 * fps), own = 58 + rng() * 57, hr = bpm ?? own, p0 = rng() * TAU;
  const S = SKIN[skin ?? "I-II"], G = 112 * (S.albedo[0] + rng() * (S.albedo[1] - S.albedo[0])), base = [G * 1.23, G, G * 0.88 * S.bg];
  const ac = (S.ac[0] + rng() * (S.ac[1] - S.ac[0])) * pulse, light = ar1(g, n, 1 / fps, 4, drift), samples = [];
  const on = { L: sides !== "right", R: sides !== "left" };
  for (let i = 0; i < n; i++) {
    const t = (i + (uneven && i ? Math.max(-0.25, Math.min(0.25, 0.024 * g())) : 0)) / fps, l = 1 + light[i];
    const b = Math.sin((TAU * hr * t) / 60 + p0) + 0.25 * Math.sin((2 * TAU * hr * t) / 60 + 2 * p0 + 0.4);
    const roi = (y) => { const m = lamp?.(t, y); return base.map((v, c) => v * (m ? 1 + m[c] : 1) * (1 - ac * [0.55, 1, 0.58][c] * b) + faceNoise * g()); };
    const patch = (y, used) => {
      if (!used) return { rgb: [0, 0, 0], yMean: 0, clippedFrac: 1, skinFrac: 0, sobelMaxGrad: 0, validPixelCount: 0 };
      const m = lamp?.(t, y), rgb = [wall, wall, wall * 0.98].map((v, c) => v * l * (m ? 1 + m[c] : 1) + 0.16 * g());
      return { rgb, yMean: 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2], clippedFrac: 0.005, skinFrac: 0, sobelMaxGrad: 6, validPixelCount: 1024 };
    };
    let green = 0;
    const rsRowLuma = Float64Array.from({ length: 32 }, (_, r) => {
      const y = (r + 0.5) / 32, m = lamp?.(t, y), v = wall * l * (1 + 0.12 * (y - 0.5) + 0.06 * Math.sin(TAU * 2.5 * y));
      green += v * (m ? 1 + m[1] : 1);
      return blank?.(t, r) ? 0 : v * (m ? 1 + 0.299 * m[0] + 0.587 * m[1] + 0.114 * m[2] : 1) + 0.18 * g();
    });
    samples.push({
      t: t * 1000, now: t * 1000, colors: [roi(0.3), roi(0.52), roi(0.52)], fClip: [0, 0, 0], background: green / 32,
      bgStrips: {
        patches: { L1: patch(0.3, on.L), R1: patch(0.3, on.R), L2: patch(0.52, on.L), R2: patch(0.52, on.R) },
        rsRowLuma, rsAllRowsValid: rsRowLuma.every((x) => x > 0), cgBgPatches: [[wall, wall, wall], [wall, wall, wall]], bgVisible: on.L && on.R,
      },
    });
  }
  const win = watched.resampleWindow(samples, samples.at(-1).t);
  const said = candidate === "true" ? Math.round(hr) : runtime.estimate(win.rgb, win.background).bpm;
  const veto = evaluateFlickerPreflight({
    candidateBpm: said, timesSec: win.timesSec, faceRgbResampled: win.faceRgbResampled, bgAlignedRgbResampled: win.bgAlignedRgbResampled,
    bgHygiene: win.bgHygiene, rsRowLumaResampled: win.rsRowLumaResampled, rsAvailable: win.rsAvailable,
  });
  return { hr, said, veto };
}
function vetoRate(options, n, seed0 = STRIP_SEED) {
  let vetoed = 0;
  const rules = {};
  for (let s = 0; s < n; s++) {
    const { veto } = stripWindow({ ...options, seed: seed0 + s });
    if (!veto.vetoed) continue;
    vetoed++;
    for (const r of veto.triggers) rules[r.replace("flicker_", "")] = (rules[r.replace("flicker_", "")] ?? 0) + 1;
  }
  const [lo, hi] = wilson(vetoed, n);
  return { rate: vetoed / n, lo, hi, n, rules };
}
const rateText = (r) => `${pct(r.rate)}% [${pct(r.lo)}-${pct(r.hi)}] of ${r.n} ${JSON.stringify(r.rules)}`;

// ---------- P1 ----------

test("P1 strip geometry never throws, never leaves the frame, never reads the locked face", (t) => {
  const finite = (s) =>
    [s.background, ...s.rsRowLuma, ...s.cgBgPatches.flat(), ...Object.values(s.patches).flatMap((p) => [...p.rgb, p.yMean, p.clippedFrac, p.skinFrac, p.sobelMaxGrad, p.validPixelCount])].every(Number.isFinite);
  const rng = rng32(STRIP_SEED), screens = { "portrait phone": [135, 240], "ultra-wide": [320, 134], small: [64, 64], fallback: [160, 160], webcam: [320, 240], tall: [64, 240] };
  const frames = Object.entries(screens).map(([name, [w, h]]) => ({ name, w, h, pixels: new Uint8ClampedArray(w * h * 4) }));
  let marked = 0;
  for (let i = 0; i < 5000; i++) {
    const { w, h, pixels } = frames[i % frames.length], wild = i % 4 === 0;
    const box = wild ? [0, 1, 2, 3].map(() => (rng() < 0.08 ? NaN : -0.5 + 2 * rng())) : [rng() * 0.7, rng() * 0.6, 0.05 + rng() * 0.6, 0.08 + rng() * 0.7];
    const track = { faceLocked: rng() < 0.9, faceBox: box, rois: rng() < 0.05 ? [] : roisFromFaceBox(box) };
    pixels.fill(100);
    // Paint the face box in clipped green. If one such pixel reached a strip, the wall would no longer be plain grey.
    const inside = !wild && track.faceLocked;
    if (inside) for (let y = Math.max(0, Math.ceil(box[1] * h)); y < Math.min(h, (box[1] + box[3]) * h); y++) for (let x = Math.ceil(box[0] * w); x < Math.min(w, (box[0] + box[2]) * w); x++) pixels.set([0, 255, 0, 255], (y * w + x) * 4);
    const s = sampleBackgroundStrips(pixels, w, h, track);
    assert.ok(finite(s), `not finite for ${JSON.stringify(track)}`);
    if (inside) {
      marked++;
      for (const p of Object.values(s.patches)) assert.ok(p.validPixelCount === 0 || p.clippedFrac === 0, `face pixel in a patch: ${JSON.stringify(box)}`);
      for (const side of s.cgBgPatches) assert.ok(side.every((v) => v === 100 || v === 0), `face pixel in a strip: ${JSON.stringify(box)}`);
    }
  }
  // Record every index on a small frame.
  let lowest = 0, highest = 0;
  const raw = new Uint8ClampedArray(64 * 64 * 4).fill(90);
  const recorded = new Proxy(raw, { get(o, k) { const i = Number(k); if (Number.isInteger(i)) { lowest = Math.min(lowest, i); highest = Math.max(highest, i); } return o[k]; } });
  for (let i = 0; i < 60; i++) sampleBackgroundStrips(recorded, 64, 64, { faceLocked: true, faceBox: [rng() * 1.4 - 0.3, rng(), rng(), rng()], rois: roisFromFaceBox([rng(), rng(), rng(), rng()]) });
  assert.ok(lowest >= 0 && highest < raw.length, `read outside the frame: ${lowest}..${highest}`);
  assert.equal(sampleBackgroundStrips(raw, 64, 64, null).bgVisible, true, "no track at all");
  t.diagnostic(`5000 boxes on ${frames.length} screens, ${marked} with a painted face, indices ${lowest}..${highest} of ${raw.length}`);
});

// ---------- P2 ----------

test("P2 the user's own face in the strips does not silence the reading", async (t) => {
  // Quiet camera, because with the locked one the live version reads no dark skin.
  const run = async (o, k) => {
    const r = await session({ seed: SEED + 200 + k, cy: 0.5, wall: 80, seconds: FULL ? 60 : 30, ...QUIET, ...o });
    const box = r.cam.track.faceBox ?? [0.3, 0, 0.4, 1], x1 = Math.min(0.24, box[0] - 0.04) * 320, x2 = Math.max(0.76, box[0] + box[2] + 0.04) * 320;
    let used = 0, own = 0;
    for (let p = 0; p < 320 * 240; p++) {
      const x = p % 320, [a, b, c] = [r.pixels[p * 4], r.pixels[p * 4 + 1], r.pixels[p * 4 + 2]], y = 0.299 * a + 0.587 * b + 0.114 * c;
      if (!((x >= 6 && x < x1) || (x >= x2 && x < 314)) || y < 20 || y > 235 || a >= 250 || b >= 250 || c >= 250 || skinProbability(a, b, c) > 0) continue;
      used++;
      if (r.scene.mask[p] > 0.5) own++;
    }
    r.leak = used ? own / used : 0;
    return r;
  };
  const by = {};
  for (const skin of FULL ? Object.keys(SKIN) : ["I-II", "V-VI"]) for (const faceWidth of FULL ? [0.45, 0.6, 0.8] : [0.8]) for (const side of FULL ? [0, 0.35] : [0.35]) {
    if (!wanted(`${skin} ${faceWidth}`)) continue;
    const set = [];
    for (const falloff of FULL ? [0.25, 0.45] : [0.45]) for (let k = 0; k < (FULL ? 2 : 1); k++) set.push(await run({ skin, faceWidth, side, falloff }, k));
    (by[skin] ??= []).push(...set);
    t.diagnostic(`${skin}, face ${pct(faceWidth)}% of the width${side ? ", light from one side" : ""}: lost ${total(set, "lost")} of ${total(set, "right")}, own skin up to ${pct(Math.max(...set.map((r) => r.leak)))}% of the strip`);
  }
  const shares = Object.fromEntries(Object.entries(by).map(([k, v]) => [k, share(v)]));
  for (const [k, v] of Object.entries(by)) t.diagnostic(`${k}: loses ${pct(share(v))}%${span(interval(v))} of ${total(v, "right")} right readings in ${v.length} sessions`);
  // Added after the lock: long hair beside the face, at the same distances.
  const hair = [];
  for (const skin of FULL ? ["I-II", "III-IV"] : ["I-II"]) for (const faceWidth of FULL ? [0.45, 0.6] : [0.45]) for (let k = 0; k < (FULL ? 3 : 1); k++) if (wanted(`hair ${skin}`)) hair.push(await run({ skin, faceWidth, longHair: true }, 50 + k));
  if (hair.length) t.diagnostic(`long hair, light and medium skin: loses ${pct(share(hair))}%${span(interval(hair))} of ${total(hair, "right")} right readings in ${hair.length} sessions`);
  for (const v of Object.values(by)) for (const r of v) t.diagnostic(`session ${JSON.stringify([r.right, r.lost, r.windows])}`);
  if (CELLS) return;
  const gap = shares["V-VI"] - Math.min(...Object.values(shares));
  judge(t, "skin gap in points", pct(gap), { safe: Object.values(shares).every((v) => v <= 0.02) && gap <= 0.05, reported: gap > 0.05 && shares["I-II"] <= 0.02 });
});

// ---------- P3 ----------

test("P3a false vetoes by wall brightness, project noise, no lamp", (t) => {
  const n = FULL ? 400 : 120, cells = {};
  for (const wall of [120, 65, 45, 30, 24]) for (const uneven of [false, true]) for (const sides of ["both", "right"]) {
    if (!FULL && (wall === 65 || wall === 30 || !uneven)) continue;
    const r = (cells[`${wall}/${uneven ? "uneven" : "even"}/${sides}`] = vetoRate({ wall, uneven, sides }, n));
    t.diagnostic(`wall ${wall}, ${uneven ? "uneven" : "even"} times, ${sides === "both" ? "both sides" : "one side"}: ${rateText(r)}`);
  }
  const bright = cells["120/uneven/both"], dark = cells["24/uneven/right"];
  assert.ok(bright.rate <= 0.02, `even a bright wall is vetoed: ${rateText(bright)}`);
  judge(t, "dark wall, one side usable", rateText(dark), { safe: Object.values(cells).every((r) => r.lo <= 0.02), reported: dark.lo > 0.05 });
});

test("P3b false vetoes without any rhythm: the wall only drifts at random", (t) => {
  const n = FULL ? 400 : 80, cells = {};
  for (const drift of FULL ? [0.0025, 0.005, 0.0075, 0.01, 0.02] : [0.0025, 0.0075]) for (const uneven of FULL ? [false, true] : [true]) {
    const r = (cells[`${drift}/${uneven}`] = vetoRate({ drift, uneven }, n, STRIP_SEED + 2000));
    t.diagnostic(`wall drifts by ${pct(drift)}% (one standard deviation, 4 s), ${uneven ? "uneven" : "even"} times: ${rateText(r)}`);
  }
  judge(t, "random drift of 0.75%", rateText(cells["0.0075/true"]), {
    safe: Object.entries(cells).every(([k, r]) => k.startsWith("0.02") || r.lo <= 0.02), reported: cells["0.0075/true"].lo > 0.5,
  });
});

test("P3d rows without usable pixels are not darkness", (t) => {
  // camera.js stores brightness 0 for a row band without 8 usable pixels and tolerates that in 15% of the frames.
  const strips = sampleBackgroundStrips(new Uint8ClampedArray(320 * 240 * 4).fill(255), 320, 240, null);
  assert.ok(strips.rsRowLuma.every((v) => v === 0) && !strips.rsAllRowsValid);
  const r = vetoRate({ uneven: false, blank: (x, row) => row >= 24 && row < 30 && x > 9 && x < 10 }, FULL ? 400 : 80, STRIP_SEED + 4000);
  judge(t, "six of 32 rows blank for one second, bright wall", rateText(r), { safe: r.lo <= 0.02, reported: r.lo > 0.05 });
});

test("P3c extra withheld readings at rest, whole frames", async (t) => {
  const grid = [], add = (o) => { for (const shirt of FULL ? Object.keys(SHIRT) : ["navy"]) for (let k = 0; k < (FULL ? 3 : 1); k++) grid.push({ ...o, shirt, seed: SEED + 300 + k }); };
  if (FULL) {
    for (const wall of [120, 45, 24]) for (const skin of ["I-II", "III-IV"]) add({ camera: "locked", wall, skin, ...NOISY });
    for (const wall of [120, 45, 24]) for (const skin of ["I-II", "V-VI"]) add({ camera: "quiet", wall, skin, ...QUIET });
    for (const wall of [120, 45, 24]) add({ camera: "locked, bright window on one side", wall, pane: 0.25, ...NOISY });
    for (const wall of [45, 24]) add({ camera: "fine-grained noise, bright window on one side", wall, pane: 0.25, white: 2, block: 0.82, blockPx: 8 });
  } else {
    add({ camera: "locked", wall: 120, ...NOISY });
    add({ camera: "locked", wall: 24, ...NOISY });
    add({ camera: "locked, bright window on one side", wall: 45, pane: 0.25, ...NOISY });
  }
  const cells = {};
  for (const { camera, ...o } of grid) {
    const name = `${camera} | wall ${o.wall} | ${o.skin ?? "I-II"}`;
    if (wanted(name)) (cells[name] ??= []).push(await session({ ...o, seconds: FULL ? 60 : 40 }));
  }
  for (const [k, v] of Object.entries(cells)) t.diagnostic(`${k}: live right in ${total(v, "right")} of ${total(v, "windows")}, lost ${pct(share(v))}%${span(interval(v))} ${JSON.stringify(v.reduce((a, r) => { for (const [x, y] of Object.entries(r.rules)) a[x.replace("flicker_", "")] = (a[x.replace("flicker_", "")] ?? 0) + y; return a; }, {}))}`);
  if (CELLS) return;
  const usable = Object.entries(cells).filter(([, v]) => total(v, "right") >= total(v, "windows") / 2);
  const losses = Object.fromEntries(usable.map(([k, v]) => [k, pct(share(v))]));
  judge(t, "right readings lost in %", losses, { safe: Object.values(losses).every((v) => v <= 2), reported: Math.max(...Object.values(losses)) > 5 });
});

// ---------- P4 ----------

test("P4 one harmless movement beside the face", async (t) => {
  const events = { "a hand in one strip for 1.5 s": { hand: { at: 30, seconds: 1.5 } }, "someone walks past behind for 2.5 s": { passer: { at: 30, seconds: 2.5 } } };
  const worst = {};
  for (const [name, e] of Object.entries(events)) {
    const rows = [];
    for (const wall of FULL ? [120, 65] : [120]) for (const skin of FULL ? ["I-II", "III-IV"] : ["I-II"]) for (let k = 0; k < (FULL ? 4 : 1); k++) if (wanted(name)) rows.push(await session({ seed: SEED + 400 + k, wall, skin, ...e, seconds: 60 }));
    if (!rows.length) continue;
    const lost = rows.map((r) => r.lost), mean = lost.reduce((a, b) => a + b, 0) / lost.length;
    t.diagnostic(`${name}: seconds lost on top of the live version ${lost.join(", ")} | mean ${mean.toFixed(1)}${rows.length > 2 ? ` [${interval(rows, (x) => total(x, "lost") / x.length).map((v) => v.toFixed(1)).join("-")}]` : ""} | live itself pauses ${rows.map((r) => r.windows - r.right).join(", ")}`);
    worst[name] = mean;
  }
  if (CELLS) return;
  const top = Math.max(...Object.values(worst));
  judge(t, "seconds lost per event", Object.fromEntries(Object.entries(worst).map(([k, v]) => [k, +v.toFixed(1)])), { safe: top <= 2, reported: top > 5 });
});

// ---------- P5 ----------

test("P5 the lighting hint in perfectly even light", async (t) => {
  const plan = [];
  if (FULL) for (const [name, cam] of [["quiet", QUIET], ["locked", NOISY]]) for (const light of Object.keys(LIGHT)) for (const skin of Object.keys(SKIN)) for (const lux of [45, 75, 150]) for (const faceWidth of [0.2, 0.26, 0.32]) plan.push({ name, cam, light, skin, lux, faceWidth, k: 0 });
  else for (const [light, skin, lux, faceWidth, k] of [["daylight", "I-II", 150, 0.28, 0], ["daylight", "V-VI", 150, 0.28, 0], ["tungsten", "I-II", 45, 0.2, 0], ["tungsten", "I-II", 45, 0.2, 1]]) plan.push({ name: "locked", cam: NOISY, light, skin, lux, faceWidth, k });
  const cells = {};
  for (const { name, cam, k, ...o } of plan) {
    const cell = `${name} | ${o.light} | ${o.skin}`;
    if (wanted(cell)) (cells[cell] ??= []).push(await session({ seed: SEED + 500 + k, wall: 100, falloff: 0.15, seconds: FULL ? 60 : 30, ...cam, ...o }));
  }
  const table = {};
  for (const [k, v] of Object.entries(cells)) {
    const why = {};
    for (const r of v) for (const [x, y] of Object.entries(r.hints)) why[x] = (why[x] ?? 0) + y;
    table[k] = { right: total(v, "right"), red: total(v, "red"), windows: total(v, "windows"), redAll: total(v, "redAll"), astray: total(v, "astray") };
    t.diagnostic(`${k}: red hint in ${table[k].red} of ${table[k].right} windows with a right reading, in ${table[k].redAll} of all ${table[k].windows}, "uneven" or "colored" in ${table[k].astray} ${JSON.stringify(why)}`);
  }
  if (CELLS) return;
  const wrongHint = Object.entries(table).filter(([, c]) => c.right >= 10 && c.red / c.right > 0.05).map(([k, c]) => `${k}: ${pct(c.red / c.right)}%`);
  const dark = table["locked | daylight | V-VI"], pale = table["locked | daylight | I-II"], gap = dark.astray / dark.windows - pale.astray / pale.windows;
  judge(t, "red hint although the light is even", { "with a right reading": wrongHint, "uneven or colored light claimed in even daylight, V-VI against I-II": `${dark.astray}/${dark.windows} against ${pale.astray}/${pale.windows}` }, {
    safe: wrongHint.length === 0 && gap <= 0.05, reported: wrongHint.length > 0 && gap > 0.5,
  });
});

// ---------- P6 ----------

// What a visitor would see, one line per message. Extra fields of the candidate are left out.
const seen = (r) => [r.status, r.bpm, r.reason ?? null, r.snrDb == null ? null : Math.round(r.snrDb * 10) / 10, r.trackerMode, r.faceLocked, Math.round(1000 * r.rois[0][0]), r.trace.length];

test("P6 KLT stays off unless asked for, and then every reading equals the live version", async (t) => {
  // The page's own expression, run with hostile and odd addresses.
  const expr = /let kltEnabled =\s*([\s\S]*?);/.exec(read("public/dashboard.js"))[1];
  const opens = (search) => new Function("globalThis", "URLSearchParams", `return ${expr}`)({ location: { search } }, URLSearchParams);
  for (const s of ["", "?klt", "?klt=", "?klt=0", "?klt=true", "?klt=01", "?klt=1 ", "?KLT=1", "?klt=<script>alert(1)</script>", "?klt=0&klt=1", "?x=klt=1", "?klt[]=1"]) assert.equal(opens(s), false, s);
  assert.equal(opens("?klt=1"), true);
  assert.match(read("public/index.html"), /<input type="checkbox" id="kltToggle" autocomplete="off" \/>/, "unchecked in the page");

  // A tracker that throws on any use, and a count of the large buffers a KLT tracker needs.
  const trap = new Proxy({}, { get(_, k) { if (k === "reset") return () => {}; throw Error("KLT touched"); }, set() { throw Error("KLT touched"); } });
  const Real = globalThis.Float32Array;
  let big = 0;
  globalThis.Float32Array = class extends Real { constructor(...a) { super(...a); if (typeof a[0] === "number" && a[0] >= 100000) big++; } };
  try {
    const s = makeScene({ seed: SEED, seconds: 3 }); // three layers of the scene itself are large, the camera adds none
    for (const useKlt of [false, true]) {
      big = 0;
      const rig = makeRig(320, 240), cam = await rig.open(startCamera, useKlt ? { useKlt: true } : { kltTracker: trap });
      for (let i = 0; i < s.n; i++) { s.draw(i, rig.pixels); rig.push(s.times[i]); }
      assert.notEqual(cam.track.mode, "guide");
      assert.equal(cam.states.includes("error"), false);
      if (!useKlt) { assert.equal(cam.track.kltEnabled, false); assert.equal(big, 0, "KLT buffers although it is off"); }
      else assert.ok(big > 0, "the count would have seen KLT buffers");
      rig.close();
    }
  } finally { globalThis.Float32Array = Real; }

  // Same frames through both versions. Only a veto may differ.
  let compared = 0, vetoes = 0;
  for (const [seed, o] of [[41600, { wall: 120 }], [41601, { wall: 120, hand: { at: 26, seconds: 1.5 } }], [41602, { wall: 30, skin: "III-IV" }]]) {
    const s = makeScene({ seed, seconds: 42, ...o }), rig = makeRig(320, 240, { videoWidth: 640, videoHeight: 480 });
    const old = live ? await rig.open(live.startCamera) : null, cam = await rig.open(watched.startCamera);
    for (let i = 0; i < s.n; i++) {
      s.draw(i, rig.pixels);
      globalThis.__audit = {};
      rig.push(s.times[i]);
      const veto = globalThis.__audit.flicker?.vetoed;
      if (veto) { vetoes++; assert.equal(cam.shown.bpm, null); assert.equal(cam.shown.status, "unreliable"); }
      if (old) {
        // After a veto the candidate's message differs. Everything else must be the same.
        if (old.fresh && !veto && cam.fresh) { compared++; assert.deepEqual(seen(cam.shown), seen(old.shown), `second ${s.times[i].toFixed(1)}`); assert.deepEqual(cam.shown.trace, old.shown.trace); }
        assert.deepEqual(cam.track.rois, old.track.rois);
      }
    }
    rig.close();
  }
  t.diagnostic(live ? `${compared} messages equal to ${LIVE}, apart from ${vetoes} vetoes` : `${LIVE} is not in this checkout, so the comparison did not run`);
  if (live) assert.ok(compared > 30, `${compared} messages`);
});

// ---------- P7 ----------

test("P7 KLT switched during a session, and 20 camera starts and stops", async (t) => {
  const move = (x) => [46 * Math.sin((TAU * x) / 26), 6 * Math.sin((TAU * x) / 17)];
  const s = makeScene({ seed: SEED + 700, seconds: 14, texture: 0.09, move, ...QUIET }), rig = makeRig(320, 240);
  let on = true;
  const never = await rig.open(startCamera), cam = await rig.open(startCamera, { useKlt: () => on });
  const mid = (r) => [(r[1][0] + r[2][0] + r[2][2]) / 2, r[1][1] + r[1][3] / 2];
  let klt = 0, frames = 0, off = 0, worst = 0;
  for (let i = 0; i < s.n; i++) {
    if (s.times[i] > 9) on = false;
    s.draw(i, rig.pixels);
    rig.push(s.times[i]);
    const box = cam.track.rois.flat();
    assert.ok(box.every((v) => Number.isFinite(v) && v >= 0 && v <= 1), `region outside the frame: ${box}`);
    if (cam.track.mode === "klt") klt++;
    if (on) continue;
    assert.notEqual(cam.track.mode, "klt");
    const [a, b] = [mid(cam.track.rois), mid(never.track.rois)], d = Math.hypot(a[0] - b[0], ((a[1] - b[1]) * 240) / 320);
    frames++;
    if (d > 0.03) off++;
    worst = Math.max(worst, d);
  }
  rig.close();
  assert.ok(klt > 100, `KLT was active in ${klt} frames only`);
  // Starting and stopping leaves nothing behind.
  const cycle = makeScene({ seed: SEED + 701, seconds: 1, texture: 0.09, ...QUIET });
  for (let k = 0; k < 20; k++) {
    const r = makeRig(320, 240), c = await r.open(startCamera, { useKlt: k % 2 === 0 });
    for (let i = 0; i < 20; i++) { cycle.draw(i, r.pixels); r.push(cycle.times[i]); }
    c.stop();
    assert.equal(r.timers.size, 0, "timer left");
    assert.equal(c.callback, null, "frame callback left");
    assert.equal(c.stops, 1);
    assert.equal(c.shown.status, "stopped");
    r.close();
  }
  t.diagnostic(`after switching KLT off ${off} frames are more than 3% of the width off, at most ${pct(worst)}%, after ${klt} KLT frames`);
  assert.ok(off <= 3, `${off} misplaced frames`);
});

// ---------- P8 ----------

test("P8 hostile feedback, addresses, camera settings and model names", async (t) => {
  const stats = new SessionStats(() => 0);
  stats.start("POS");
  const snap = stats.snapshot(0), base = summarize([{ source: "webcam", timestampMs: 1000, received: 1000, bpm: 72 }], 0, 1000, snap);
  assert.equal(validFeedback(base), true);
  const fields = Object.keys(snap), nasty = ["=CMD|'/C calc'!A0", "+1+1", "@SUM(A1)", "<img src=x onerror=alert(1)>", "a,b", "a\r\nb", "__proto__", "constructor", { x: 1 }, [1], [], {}, NaN, Infinity, -1e9, 1e309, "1", true, Symbol.iterator.toString()];
  let refused = 0;
  const allowed = new Set();
  for (const f of fields) for (const v of nasty) {
    const ok = validFeedback({ ...base, stats: { ...snap, [f]: v } });
    if (!ok) refused++;
    else { allowed.add(`${f}=${JSON.stringify(v)}`); assert.ok(f === "modelName" || (typeof v !== "string" && typeof v !== "object"), `accepted ${f}=${JSON.stringify(v)}`); }
  }
  for (const text of ['{"__proto__":{"admin":true}}', '{"constructor":{"prototype":{"admin":true}}}', '{"cgReason":["low_light"]}', '{"stats":{}}']) {
    assert.equal(validFeedback({ ...base, stats: { ...snap, ...JSON.parse(text), ...(text.includes("__proto__") ? {} : {}) } }) && Object.keys(JSON.parse(text)).some((k) => !fields.includes(k)), false, text);
    const own = JSON.parse(`{"estimatedBpm":72,"source":"webcam","stats":${text}}`);
    assert.equal(validFeedback(own), false, text);
  }
  assert.equal({}.admin, undefined, "prototype polluted");
  assert.equal(validFeedback({ ...base, stats: Object.fromEntries(Array.from({ length: 5000 }, (_, i) => ["k" + i, i])) }), false);

  // Camera settings as a hostile browser extension or a broken driver might report them.
  for (const settings of [{ width: "<b>1</b>", height: "=1+1", frameRate: "x" }, { width: NaN, height: NaN, frameRate: NaN }, { width: 1e309, height: 1e309, frameRate: 1e309 }, { width: -5, height: 0, frameRate: -1 }, { width: { valueOf: () => 7 }, height: [240], frameRate: null }, Object.create({ width: 9 })]) {
    const s = makeScene({ seed: SEED, seconds: 1 }), rig = makeRig(320, 240, { settings }), st = new SessionStats(() => 0);
    st.start("POS");
    const cam = await rig.open(startCamera, { onReading: (r) => st.onReading(r, 0), onTrack: (x) => st.updateCapture(x.capture) });
    for (let i = 0; i < 20; i++) { s.draw(i, rig.pixels); rig.push(s.times[i]); }
    assert.equal(cam.states.includes("error"), false);
    assert.doesNotMatch(st.captureLabel, /[<>="]|NaN|Infinity/);
    const v = st.snapshot(0);
    for (const k of ["captureWidth", "captureHeight"]) assert.ok(v[k] === null || (Number.isInteger(v[k]) && v[k] > 0), `${k}=${v[k]}`);
    rig.close();
  }

  // Every text that the new CSV lines can carry comes from a fixed list. The model name is the exception, and it is older.
  const page = read("public/dashboard.js"), csv = /const csv = \[([\s\S]*?)\n  \];/.exec(page)[1], names = [...csv.matchAll(/"([a-z_]+),"\s*\+/g)].map((m) => m[1]);
  assert.equal(new Set(names).size, names.length, "a CSV name appears twice");
  for (const key of ["captureMode", "captureVerdict", "flickerStatus", "cgPolicy", "cgStatus", "cgReason", "trackerMode"]) assert.match(String(snap[key]), /^[a-z_]+$/i);
  assert.doesNotMatch(page + read("public/session_stats.mjs"), /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(|new Function/);
  const named = new SessionStats(() => 0);
  named.start("=HYPERLINK(1)");
  const open = named.snapshot(0).modelName.startsWith("=") && csv.includes('"model," + snap.modelName');
  t.diagnostic(`${refused} hostile values refused, accepted only ${[...allowed].join(" ") || "none"}`);
  t.diagnostic(`a model name can still start a spreadsheet formula: ${open} (same line in ${LIVE}${live ? `: ${fromLive("public/dashboard.js").includes('"model," + snap.modelName')}` : ""})`);
});

// ---------- P9 ----------

async function submit(record) {
  const { dispatch } = await at("lib/router.mjs"), { sign } = await at("lib/signed.mjs");
  const env = { PUBLIC_ORIGIN: "https://mirrxor.com", GOOGLE_CLIENT_ID: "c", GOOGLE_CLIENT_SECRET: "s".repeat(40), UPSTASH_REDIS_REST_URL: "https://redis.invalid", UPSTASH_REDIS_REST_TOKEN: "t" };
  const text = JSON.stringify(record), user = { sub: "a".repeat(43), name: "Tester", email: "tester@example.org" };
  return new Promise((done) =>
    dispatch(
      { url: "/api/feedback/report", method: "POST", body: JSON.parse(text), headers: { host: "mirrxor.com", "x-forwarded-proto": "https", origin: env.PUBLIC_ORIGIN, cookie: "mx_session=" + sign(env.GOOGLE_CLIENT_SECRET, "session", user, 86400), "content-type": "application/json", "content-length": String(Buffer.byteLength(text)) } },
      { setHeader() {}, writeHead(s) { this.s = s; return this; }, end() { done(this.s); } },
      { env, request: async () => new Response(JSON.stringify({ result: 1 })) }, // stands in for Redis
    ),
  );
}
// A quarter of an hour of ordinary use, counted by the shipped code.
function ordinaryStats() {
  let now = 0;
  const st = new SessionStats(() => now);
  st.start("POS");
  for (let i = 0; i < 900; i++) {
    now += 1000;
    st.onReading({
      status: i % 4 ? "ready" : "unreliable", reason: i % 4 ? null : "weak_signal", bpm: 72, snrDb: 10.4, fps: 29.97, faceLocked: true, trackerMode: "skin", trackerResets: 0,
      capture: { pipeline: "raw_canvas", width: 1280, height: 720, fps: 29.97, audioEnabled: false },
      flicker: { status: "bg_unavailable", vetoed: false, triggers: [], metadata: { vfrDanger: true, bgValidPatches: ["L1", "R1"] } },
      lighting: { severity: "block", accepted: false, headline: "Uneven light", message: "", reasons: ["spatial_lighting_gradient"], advisories: [], bgVisible: true },
    });
    if (i % 5 === 0) st.recordWatchPair(72, 74, i);
  }
  return st.snapshot();
}
const draftOf = (stats) => summarize([{ source: "webcam", timestampMs: 9e5, received: 9e5, bpm: 72 }, { source: "watch", timestampMs: 9e5, received: 9e5, bpm: 74 }], 1, 9e5, stats);

test("P9 every note the page allows reaches the server", async (t) => {
  const max = Number(/id="feedbackNote"\s+maxlength="(\d+)"/.exec(read("public/index.html"))[1]);
  const now = draftOf(ordinaryStats()), size = (r) => Buffer.byteLength(JSON.stringify(r));
  const core = ["freshSec", "warmupSec", "withheldSec", "lostSec", "topWithholdCause", "snrDb", "watchPairs", "maeBpm", "biasBpm", "modelName", "fps"];
  const before = { ...now, stats: Object.fromEntries(core.map((k) => [k, now.stats[k]])) }; // what the live page sends
  const refused = [];
  for (const [name, ch] of Object.entries({ Latin: "a", Cyrillic: "д", Arabic: "ب", Hindi: "क", Tamil: "த", Chinese: "好", emoji: "🙂" }))
    for (const extra of [{}, { studioIngestId: "a".repeat(32) }]) {
      const note = ch.repeat(Math.floor(max / ch.length));
      assert.equal(await submit({ ...before, note, ...extra }), 201, `${name} was already refused before`);
      const code = await submit({ ...now, note, ...extra });
      if (code !== 201) refused.push(`${name}${extra.studioIngestId ? " with clip receipt" : ""} (${size({ ...now, note, ...extra })} B)`);
    }
  let longest = max;
  while ((await submit({ ...now, note: "த".repeat(longest) })) !== 201) longest--;
  t.diagnostic(`without a note ${size(before)} B before, ${size(now)} B now, limit 1024 B. Longest Tamil note ${longest} of ${max} characters`);
  judge(t, "refused by the real router", refused.join(", ") || "none", { safe: refused.length === 0, reported: refused.length >= 8 && !refused.some((r) => r.startsWith("Latin")) });
});

// ---------- P10 ----------

test("P10 headers, inline code, /privacy, /pair, emblem, theme switch and the single API file", (t) => {
  const csp = "default-src 'self'; connect-src 'self'; script-src 'self'; font-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'";
  const config = JSON.parse(read("vercel.json")), headers = Object.fromEntries(config.headers[0].headers.map((h) => [h.key, h.value]));
  assert.equal(headers["Content-Security-Policy"], csp);
  assert.equal(headers["Permissions-Policy"], "camera=(self), microphone=(), geolocation=()");
  assert.deepEqual(fs.readdirSync(path.join(ROOT, "api")), ["router.mjs"]);
  assert.deepEqual(Object.keys(JSON.parse(read("package.json")).dependencies), ["qrcode-generator"]);
  const html = read("public/index.html");
  assert.doesNotMatch(html, /\sstyle=|\son[a-z]+=|<style|javascript:/i);
  for (const m of html.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)) { assert.match(m[1], /src="[a-z_]+\.m?js"/); assert.equal(m[2].trim(), ""); }
  assert.match(html, /id="theme"/);
  assert.match(html, /favicon\.svg/);
  for (const f of ["compression_guard", "flicker_veto", "cg_gate", "klt_tracker"]) assert.doesNotMatch(read(`public/${f}.mjs`), /\bfetch\(|XMLHttpRequest|WebSocket|sendBeacon|localStorage|document\.|import\(/, f);
  if (live) {
    const kept = ["vercel.json", "package.json", "package-lock.json", "api/router.mjs", "lib/router.mjs", "public/model_runtime.mjs", "public/face_tracker.mjs", "public/pair.html", "public/theme.js", "public/ui.js", "public/favicon.svg"];
    for (const f of kept) assert.equal(read(f), fromLive(f), `${f} differs from ${LIVE}`);
    t.diagnostic(`${kept.length} files identical to ${LIVE}`);
  }
});

// ---------- P11 ----------

test("P11 long session: memory, NaN and time per frame", async (t) => {
  v8.setFlagsFromString("--expose-gc");
  const collect = vm.runInNewContext("gc"), minutes = FULL ? 3 : 1.1;
  const s = makeScene({ seed: SEED + 1100, seconds: 20, bpm: 72 });
  const frames = Array.from({ length: 150 }, (_, i) => { const p = new Uint8ClampedArray(320 * 240 * 4); s.draw(i, p); return p; });
  const run = async (start) => {
    const rt = new ModelRuntime(), estimate = rt.estimate.bind(rt), n = Math.round(minutes * 1800), frame = [], tick = [], heap = [];
    let judged = false;
    rt.estimate = (...a) => { judged = true; return estimate(...a); };
    const rig = makeRig(320, 240, { videoWidth: 640, videoHeight: 480 }), cam = await rig.open(start, { runtime: rt });
    for (let i = 0; i < n; i++) {
      rig.pixels.set(frames[i % 150]);
      // One pixel changes, so that the repeat check does not see a loop.
      rig.pixels[(76 * 320 + 160) * 4 + 2] = 40 + (i % 180);
      rig.pixels[(76 * 320 + 161) * 4 + 2] = 40 + (Math.floor(i / 180) % 180);
      judged = false;
      const a = process.hrtime.bigint();
      rig.push(i / 30);
      const ms = Number(process.hrtime.bigint() - a) / 1e6;
      if (i > 660) (judged ? tick : frame).push(ms);
      if (i % 1800 === 1799 || i === n - 1) { collect(); heap.push(process.memoryUsage().heapUsed / 1048576); }
    }
    const bad = cam.readings.flatMap((r) => Object.values(r)).filter((v) => typeof v === "number" && !Number.isFinite(v)).length, error = cam.states.includes("error");
    rig.close();
    const q = (a, p) => +a.sort((x, y) => x - y)[Math.floor(p * (a.length - 1))].toFixed(2);
    return { n, bad, error, ready: cam.readings.filter((r) => r.status === "ready").length, frame50: q(frame, 0.5), frame95: q(frame, 0.95), tick50: q(tick, 0.5), tick95: q(tick, 0.95), heap: heap.map((v) => +v.toFixed(1)) };
  };
  const now = await run(startCamera), old = live ? await run(live.startCamera) : null;
  t.diagnostic(`candidate ${JSON.stringify(now)}`);
  if (old) t.diagnostic(`live      ${JSON.stringify(old)}`);
  assert.equal(now.error, false);
  assert.equal(now.bad, 0);
  assert.ok(now.heap.at(-1) - now.heap.at(-2) < 2 || now.heap.length < 3, `memory grows: ${now.heap}`);
  // Generous here because this file may share the machine. The report quotes a quiet run.
  assert.ok(now.frame95 < (FULL ? 8 : 25) && now.tick95 < (FULL ? 33 : 90), JSON.stringify(now));
});

// ---------- P12 ----------

test("P12 all guards at once keep the books straight", async (t) => {
  // The lamp of P18 that fools the live version, 20 fps, KLT on and a covered lens at second 44.
  const lamp = lampOf({ cycles: 1, depth: 0.06, tint: [1.2, 1.3, 1.1] }), s = makeScene({ seed: SEED + 1200, pulse: 0, fps: 20, seconds: 50, texture: 0.09, lamp, ...NOISY });
  const rig = makeRig(320, 240, { videoWidth: 640, videoHeight: 480 });
  let now = 0;
  const stats = new SessionStats(() => now);
  stats.start("POS");
  const count = { windows: 0, vetoed: 0, flagged: 0, ready: 0 };
  const cam = await rig.open(watched.startCamera, { useKlt: true, onReading: (r) => stats.onReading(r, now), onTrack: (x) => { stats.trackerMode = x.mode; if (x.capture) stats.updateCapture(x.capture); } });
  for (let i = 0; i < s.n; i++) {
    now = s.times[i] * 1000;
    s.draw(i, rig.pixels);
    if (s.times[i] >= 44 && s.times[i] < 44.2) rig.pixels.fill(6);
    globalThis.__audit = {};
    rig.push(s.times[i]);
    if (i % 10 === 0) stats.tick(now);
    const { flicker, lighting } = globalThis.__audit;
    if (!flicker) continue;
    count.windows++;
    if (flicker.vetoed) count.vetoed++;
    if (lighting && !lighting.accepted) count.flagged++;
    if (cam.shown.status === "ready") count.ready++;
  }
  const snap = stats.snapshot(now), elapsed = s.times[s.n - 1];
  rig.close();
  assert.ok(Math.abs(snap.freshSec + snap.warmupSec + snap.withheldSec + snap.lostSec - elapsed) < 1, "seconds do not add up");
  assert.equal(validFeedback(draftOf(snap)), true);
  assert.equal(snap.captureVerdict, "warn");
  assert.ok(snap.trackerResets >= 1, "the covered lens resets KLT");
  for (const [k, v] of Object.entries(snap)) assert.doesNotMatch(String(v), /[,\r\n"]|^[=+@]/, `${k} would break the CSV`);
  assert.ok(count.vetoed >= 10, `the scene needs vetoes, got ${JSON.stringify(count)}`);
  const said = { "vetoed windows": count.vetoed, "veto count shown": snap.flickerVetoCount, "judged windows": count.windows, "windows shown": snap.cgWindows, "red windows": count.flagged, "red shown": snap.cgFlaggedWindows, resets: snap.trackerResets };
  judge(t, "counts", said, { safe: snap.flickerVetoCount === count.vetoed && snap.cgWindows === count.windows && snap.cgFlaggedWindows === count.flagged, reported: snap.flickerVetoCount < count.vetoed && snap.cgWindows < count.windows });
});

// ---------- P13 ----------

test("P13 the hint follows when the light is repaired", async (t) => {
  // A dim room with a grainy picture. From second 30 to 40 it gets brighter and the grain goes. The pulse stays too weak to read.
  const x = (t0) => Math.max(0, Math.min(1, (t0 - 30) / 10));
  const s = makeScene({ seed: SEED + 1300, skin: "V-VI", pulse: 0.2, seconds: 75, dim: (q) => 0.8 + 0.5 * x(q), grain: (q) => 1 - 0.75 * x(q), ...NOISY }), rig = makeRig(320, 240);
  let now = 0;
  const stats = new SessionStats(() => now);
  stats.start("POS");
  const cam = await rig.open(watched.startCamera, { onReading: (r) => stats.onReading(r, now) });
  let red = 0, wrongFor = 0, judged = null;
  for (let i = 0; i < s.n; i++) {
    now = s.times[i] * 1000;
    s.draw(i, rig.pixels);
    globalThis.__audit = {};
    rig.push(s.times[i]);
    judged = globalThis.__audit.lighting ?? judged;
    if (!judged) continue;
    if (judged.severity === "block") red++;
    if (stats.cgHeadline !== judged.headline) wrongFor += i ? s.times[i] - s.times[i - 1] : 0;
  }
  rig.close();
  assert.ok(red > 100, "the dim room must be flagged first");
  assert.equal(judged.severity === "block", false, "and must be fine at the end");
  judge(t, "hint", { "rule says at the end": judged.headline, "page says": stats.cgHeadline, "seconds out of step": Math.round(wrongFor), "readings during this": cam.readings.filter((r) => r.status === "ready").length }, { safe: wrongFor <= 3, reported: wrongFor > 3 });
});

// ---------- P14 ----------

test("P14 every field that leaves the device is named to the user", (t) => {
  const keys = Object.keys(new SessionStats(() => 0).snapshot(0)), old = new Set(["freshSec", "warmupSec", "withheldSec", "lostSec", "topWithholdCause", "snrDb", "watchPairs", "maeBpm", "biasBpm", "modelName", "fps"]);
  const plain = (s) => s.replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").toLowerCase();
  const policy = plain(read("public/privacy.html")), part = policy.slice(policy.indexOf("optional numeric feedback summaries"), policy.indexOf("optional separately-consented replay clips"));
  assert.match(part, /what is sent/);
  const words = { capture: /resolution|camera size|frame size/, flicker: /flicker/, cg: /lighting|screen glow/, tracker: /track(er|ing)/ };
  const missing = keys.filter((k) => { const w = Object.entries(words).find(([p]) => k.startsWith(p)); return w ? !w[1].test(part) : !/session statistics|session stats|statistics/.test(part); });
  const shown = /"Last estimate · " \+[\s\S]*?" · Kept here/.exec(read("public/account.mjs"))[0];
  t.diagnostic(`${keys.length} fields, ${missing.length} not covered by /privacy: ${missing.filter((k) => !old.has(k)).length} new and ${missing.filter((k) => old.has(k)).length} older. The summary shown before sending names ${(shown.match(/draft\.stats\?*\.(\w+)/g) ?? []).length ? "only the model" : "none"} of them`);
  judge(t, "not named", `${missing.length} of ${keys.length}`, { safe: missing.length === 0, reported: missing.length === keys.length });
});

// ---------- P15 ----------

test("P15 a face that is too dark to measure gets some lighting hint", async (t) => {
  const out = {};
  for (const skin of FULL ? Object.keys(SKIN) : ["V-VI"]) for (const lux of FULL ? [75, 40, 25, 15, 8] : [12]) {
    const s = makeScene({ seed: SEED + 1500, skin, lux: 75, wall: 70, seconds: 26, dim: () => Math.sqrt(lux / 75), ...QUIET }), rig = makeRig(320, 240);
    let now = 0;
    const stats = new SessionStats(() => now);
    stats.start("POS");
    const cam = await rig.open(startCamera, { onReading: (r) => stats.onReading(r, now) });
    for (let i = 0; i < s.n; i++) { now = s.times[i] * 1000; s.draw(i, rig.pixels); rig.push(s.times[i]); }
    rig.close();
    const dark = !cam.readings.some((r) => r.status === "ready");
    out[`${skin} ${lux} lx`] = { reads: !dark, reason: cam.readings.at(-2)?.reason ?? null, hint: stats.cgWindows ? stats.cgHeadline : "Collecting 20 s" };
  }
  for (const [k, v] of Object.entries(out)) t.diagnostic(`${k}: ${JSON.stringify(v)}`);
  const stuck = Object.entries(out).filter(([, v]) => !v.reads && v.hint === "Collecting 20 s").map(([k]) => k);
  judge(t, "no reading and no hint", stuck.join(", ") || "none", { safe: stuck.length === 0, reported: stuck.some((k) => k.startsWith("V-VI")) });
});

// ---------- P16 ----------

test("P16 the capture label claims only what the page can know", async (t) => {
  const seenLabels = new Set(), modes = new Set(), bppf = new Set();
  for (const settings of [{ width: 1280, height: 720, frameRate: 30 }, { width: 3840, height: 2160, frameRate: 30, codec: "h264", bitrate: 90000 }, { width: 640, height: 480, frameRate: 30, resizeMode: "crop-and-scale" }]) {
    const s = makeScene({ seed: SEED, seconds: 1 }), rig = makeRig(320, 240, { settings }), st = new SessionStats(() => 0);
    st.start("POS");
    await rig.open(startCamera, { onTrack: (x) => st.updateCapture(x.capture) });
    for (let i = 0; i < 25; i++) { s.draw(i, rig.pixels); rig.push(s.times[i]); }
    rig.close();
    seenLabels.add(st.captureLabel); modes.add(st.captureMode); bppf.add(st.captureBppf);
  }
  assert.match(read("public/camera.js"), /pipeline: "raw_canvas"/);
  const claim = [...seenLabels].every((l) => /uncompressed/i.test(l));
  judge(t, "labels", { labels: [...seenLabels], modes: [...modes], bppf: [...bppf] }, { safe: !claim, reported: claim && modes.size === 1 && bppf.size === 1 && bppf.has(null) });
});

// ---------- P17 ----------

const JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc";
if (fs.existsSync(JSC))
  test("P17 Safari's engine takes the same decisions", (t) => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "preflight-jsc-")), url = (f) => JSON.stringify(path.join(ROOT, "public", f));
    const script = `
      import { evaluateFlickerPreflight } from ${url("flicker_veto.mjs")};
      import { evaluateCaptureGates } from ${url("cg_gate.mjs")};
      import { evaluateBrowserCapture } from ${url("compression_guard.mjs")};
      import { KltFaceRoiTracker } from ${url("klt_tracker.mjs")};
      const rng32 = ${rng32}; const gaussOf = ${gaussOf.toString()}; const TAU = 2 * Math.PI; const out = [];
      for (let s = 0; s < 40; s++) {
        const g = gaussOf(rng32(900 + s)), hr = 60 + s, amp = s % 3 ? 0 : 0.004, N = 600, ch = (dc, a, noise) => Float64Array.from({ length: N }, (_, i) => dc * (1 + a * Math.sin((TAU * hr * i) / 1800)) + noise * g());
        const face = [0, 1, 2].map(() => [ch(150, 0.0022, 0.1), ch(110, 0.004, 0.1), ch(90, 0.0023, 0.1)]), wall = 20 + 3 * s, bg = {}, hyg = {};
        for (const n of ["L1", "R1", "L2", "R2"]) { bg[n] = [0, 1, 2].map(() => ch(wall, amp, 0.16)); hyg[n] = { medianY: wall, clippedFrac: 0, skinFrac: 0, sobelMaxGrad: 5, validPixelCount: 900, validFrameFrac: 1, temporalMad: 0.2 }; }
        const f = evaluateFlickerPreflight({ candidateBpm: hr, timesSec: Float64Array.from({ length: 601 }, (_, i) => i / 30 + (s % 2 ? 0.0008 * g() : 0)), faceRgbResampled: face, bgAlignedRgbResampled: bg, bgHygiene: hyg, rsRowLumaResampled: Array.from({ length: 32 }, () => ch(wall, amp, 0.18)), rsAvailable: true });
        const c = evaluateCaptureGates({ roisMasked: face, bgPatches: [bg.L1, bg.R1], fClip: [0, 0, 0], fps: 30 });
        const m = f.metadata; out.push([f.status, f.triggers.join("+"), Math.round(m.v1MaxSnr * 100), Math.round(m.bgMscAtBpm * 1000), Math.round(m.rsBandSnrAtBpm * 100), c.reasons.join("+"), c.adaptiveMode, evaluateBrowserCapture({ width: 640, height: 480, fps: 5 + s }).label]);
      }
      const k = new KltFaceRoiTracker(), g = gaussOf(rng32(5)), tex = Array.from({ length: 64 }, () => 30 * g());
      for (let f = 0; f < 12; f++) { const px = new Uint8ClampedArray(240 * 180 * 4).fill(255); for (let y = 0; y < 180; y++) for (let x = 0; x < 240; x++) { const v = 128 + tex[(((x - f) >> 3) & 7) * 8 + ((y >> 3) & 7)], i = (y * 240 + x) * 4; px[i] = v + 20; px[i + 1] = v; px[i + 2] = v - 15; } const r = k.update(px, 240, 180, f * 33, f ? null : { faceBox: [0.25, 0.15, 0.5, 0.7] }); out.push([r.state, r.inlierCount, r.faceBox?.map((v) => Math.round(v * 500))]); }
      (typeof print === "function" ? print : console.log)(JSON.stringify(out));`;
    try {
      const file = path.join(dir, "same.mjs");
      fs.writeFileSync(file, script);
      const a = JSON.parse(execFileSync(JSC, ["-m", file], { encoding: "utf8", env: { ...process.env, JSC_numberOfGCMarkers: "1" } })), b = JSON.parse(execFileSync(process.execPath, ["--single-threaded", file], { encoding: "utf8" }));
      assert.equal(a.length, 52);
      assert.deepEqual(a, b);
      t.diagnostic(`52 decisions identical, ${a.filter((r) => r[0] === "vetoed").length} vetoes, ${a.filter((r) => r[0] === "tracking").length} tracked frames`);
    } finally { fs.rmSync(dir, { recursive: true, force: true }); }
  });

// ---------- P18 ----------

test("P18 real lamp flicker is still stopped where the live version would read it", async (t) => {
  // Random lamps. The candidate BPM is what the live estimator says, right or wrong.
  const n = FULL ? 6000 : 700, c = { n, silent: 0, right: 0, rightLost: 0, lamp: 0, lampStopped: 0 };
  for (let s = 0; s < n; s++) {
    const rng = rng32(STRIP_SEED + 90000 + s), u = (a, b) => a + rng() * (b - a), alias = u(56, 118), bpm = alias > 87 ? u(58, alias - 10) : u(alias + 10, 115), red = rng() < 0.6, gain = red ? u(0.15, 0.6) : 1, lag = red ? -u(0.5, 1.4) : 0;
    // Stripes of about one turn per frame cancel in the live version's own margin check, so half of the lamps are of that kind.
    const depth = 0.002 * Math.exp(u(0, Math.log(15))), cycles = rng() < 0.5 ? u(0.8, 1.2) : u(0.3, 3), tint = [u(0.5, 1.5), u(0.5, 1.5), u(0.5, 1.5)], sign = rng() < 0.5 ? 1 : -1, q = u(0, TAU);
    const lamp = (x, y) => { const ph = sign * ((TAU * alias * x) / 60) + q + TAU * cycles * y; return [depth * tint[0] * gain * Math.cos(ph + lag), depth * tint[1] * Math.cos(ph), depth * tint[2] * Math.cos(ph)]; };
    const { hr, said, veto } = stripWindow({ seed: STRIP_SEED + 90000 + s, bpm, wall: u(60, 150), lamp, skin: ["I-II", "III-IV", "V-VI"][s % 3], pulse: s % 2, faceNoise: u(0.05, 0.16), uneven: s % 4 < 2, candidate: "live" });
    if (said == null) c.silent++;
    else if (s % 2 && Math.abs(said - hr) <= 5) { c.right++; if (veto.vetoed) c.rightLost++; }
    else { c.lamp++; if (veto.vetoed) c.lampStopped++; }
  }
  t.diagnostic(`random lamps: ${JSON.stringify(c)}`);
  assert.ok(c.lamp >= 10, "the search must find lamps that fool the live version");
  // 95% is the locked limit. The quick run has too few lamps to judge it that finely.
  assert.ok(c.lampStopped / c.lamp >= (FULL ? 0.95 : 0.88), `only ${c.lampStopped} of ${c.lamp} lamp readings stopped`);
  // Whole frames: the lamp alone, no pulse.
  const lamp = lampOf({ cycles: 1, depth: 0.06, tint: [1.2, 1.3, 1.1] }), r = await session({ seed: SEED + 1800, fps: 29.7, pulse: 0, lamp, seconds: FULL ? 60 : 32 });
  const fooled = r.rows.filter((x) => x.live != null).length, shown = r.rows.filter((x) => x.shown != null).length;
  t.diagnostic(`whole frames: live version reads the lamp in ${fooled} of ${r.windows} windows, candidate shows ${shown}`);
  assert.ok(shown <= 0.05 * r.windows, `${shown} of ${r.windows} windows show a lamp as pulse`);
});

// ---------- The real page in Chromium ----------

if (process.env.CHROMIUM_PATH)
  test("P20 what a visitor sees on the page", { timeout: 150000 }, async (t) => {
    const { createRequire } = await import("node:module"), { once } = await import("node:events"), { relay } = await at("loopback.mjs");
    const { chromium } = createRequire(path.join(ROOT, "../browser/package.json"))("playwright");
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args: ["--disable-gpu", "--disable-background-networking", "--renderer-process-limit=1", "--num-raster-threads=1", "--autoplay-policy=no-user-gesture-required"] });
    const server = relay().listen(0, "127.0.0.1");
    await once(server, "listening");
    const origin = "http://127.0.0.1:" + server.address().port, source = fs.readFileSync(fileURLToPath(import.meta.url), "utf8");
    const scenes = source.slice(source.indexOf("// ---------- Scenes ----------"), source.indexOf("// LED lamp with the project's numbers"));
    try {
      const context = await browser.newContext({ serviceWorkers: "block", viewport: { width: 1280, height: 900 } }), errors = [];
      context.setDefaultTimeout(9000);
      context.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
      context.on("weberror", (e) => errors.push(e.error().message));
      await context.route("**/*", (r) => (new URL(r.request().url()).origin === origin ? r.continue() : r.abort()));
      await context.addInitScript({ content: `(() => { if (!navigator.mediaDevices) return; const SEED = ${SEED}; const TAU = 2 * Math.PI; ${scenes}
        navigator.mediaDevices.getUserMedia = async () => {
          const s = makeScene({ seed: 41000, seconds: 70, passer: { at: 27, seconds: 2.5 }, ...QUIET }), canvas = document.createElement("canvas");
          canvas.width = 320; canvas.height = 240;
          const ctx = canvas.getContext("2d"), image = ctx.createImageData(320, 240), stream = canvas.captureStream(30), track = stream.getVideoTracks()[0], from = performance.now();
          window.__truth = s.hr;
          const id = setInterval(() => { if (track.readyState === "ended") return clearInterval(id); s.draw(Math.min(s.n - 1, Math.round((performance.now() - from) * 0.03)), image.data); ctx.putImageData(image, 0, 0); }, 33);
          return stream;
        };
        const listen = () => { const m = new Map(); return { m, addEventListener: (k, f) => m.set(k, f), removeEventListener: (k) => m.delete(k) }; };
        const hr = { ...listen(), startNotifications: async () => {}, stopNotifications: async () => {} }, device = { ...listen(), name: "Polar H10 TEST", gatt: { connected: false, async connect() { this.connected = true; return { getPrimaryService: async () => ({ getCharacteristic: async (id) => (id === 0x2a37 ? hr : { readValue: async () => new DataView(new ArrayBuffer(1)) }) }) }; }, disconnect() { this.connected = false; device.m.get("gattserverdisconnected")?.({ target: device }); } } };
        Object.defineProperty(navigator, "bluetooth", { configurable: true, value: { getAvailability: async () => true, requestDevice: async () => device } });
        window.__beat = (bpm) => { const v = new DataView(new ArrayBuffer(2)); v.setUint8(0, 6); v.setUint8(1, bpm); hr.value = v; hr.m.get("characteristicvaluechanged")?.({ target: hr }); };
      })();` });
      const page = await context.newPage(), text = (id) => page.textContent("#" + id).then((s) => s.trim());
      for (const [query, on] of [["", false], ["?klt=0", false], ["?klt=true", false], ["?klt=%3Cscript%3Ealert(1)%3C/script%3E", false], ["?klt=1", true]]) {
        await page.goto(origin + "/" + query);
        await page.waitForSelector("#start:visible");
        assert.equal(await page.isChecked("#kltToggle"), on, query);
      }
      await page.goto(origin);
      // A Bluetooth strap alone. The camera was never started.
      await page.click('.dock [data-open="watch"]');
      await page.evaluate(() => { for (let e = document.querySelector("#bleConnect"); e; e = e.parentElement) { if (e.tagName === "DETAILS") e.open = true; if (e.getAttribute("role") === "tabpanel") e.hidden = false; } });
      await page.click("#bleConnect");
      await page.waitForFunction(() => { window.__beat(71); return document.querySelector("#bpm").textContent === "71"; });
      const strap = { camera: await text("camTime"), flicker: await text("statFlicker"), light: await text("statLighting") };
      await page.reload();
      // The camera, a steady face, and someone who walks past after 27 s.
      await page.waitForSelector("#start:visible");
      await page.click("#start");
      await page.click("#allow");
      await page.waitForFunction(() => /window/.test(document.querySelector("#camTime").textContent), null, { timeout: 40000 });
      const truth = await page.evaluate(() => window.__truth), first = Number(await text("cam")), log = [], from = Date.now();
      while (Date.now() - from < 27000) {
        log.push({ fresh: /window/.test(await text("camTime")), time: await text("camTime"), flicker: await text("statFlicker"), cause: await text("statCause") });
        await page.waitForTimeout(500);
      }
      const gone = log.filter((r) => !r.fresh), veto = log.find((r) => r.flicker.startsWith("Vetoed"));
      const download = page.waitForEvent("download");
      await page.click("#export");
      const csv = fs.readFileSync(await (await download).path(), "utf8"), stats = csv.split("session_stat,value\r\n")[1].split("\r\n");
      assert.ok(stats.every((l) => l.split(",").length === 2), "one value per line");
      assert.equal(new Set(stats.map((l) => l.split(",")[0])).size, stats.length);
      assert.ok(Math.abs(first - truth) <= 5, `the page reads ${first}, the scene has ${truth.toFixed(0)}`);
      assert.deepEqual(errors, []);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      t.diagnostic(`true rate ${truth.toFixed(0)}, page shows ${first}. Reading gone for ${(gone.length / 2).toFixed(0)} s of the next 27 s. Dial: "${gone.at(-1)?.time ?? ""}", settings: "${veto?.flicker ?? log.at(-1).flicker}", cause "${log.at(-1).cause}"`);
      t.diagnostic(`CSV: ${stats.filter((l) => /^(flicker|cg_windows|cg_flagged|capture|klt|tracker)/.test(l)).join(" ")}`);
      judge(t, "strap only, camera off", strap, { safe: strap.flicker !== "Checking" && !/Collecting/.test(strap.light), reported: strap.flicker === "Checking" && /Collecting/.test(strap.light) });
      judge(t, "seconds without a reading after someone walked past", gone.length / 2, { safe: gone.length / 2 <= 4, reported: gone.length / 2 > 8 });
    } finally {
      await browser.close();
      server.close();
    }
  });
