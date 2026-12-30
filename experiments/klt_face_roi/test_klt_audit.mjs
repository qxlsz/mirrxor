// Audit of the KLT face tracker at e4dd4a7. Plan: AUDIT_PLAN.md, results: AUDIT_REPORT.md.
// Node standard library only, one process, one thread.
//
//   node --test --test-concurrency=1 test_klt_audit.mjs     passes while the defects are as reported, about a minute
//   KLT_AUDIT_GATE=1 node --test ... test_klt_audit.mjs     demands every hard limit of the plan, about 45 minutes
//   node test_klt_audit.mjs alone yaw,tilt                  prints rows, see commandLine() below
//
// To test a repair: KLT_AUDIT_TARGET=<klt_tracker.mjs>, KLT_AUDIT_WEB=<webapp/public>. KLT_AUDIT_RUNS=2 shortens the gate,
// KLT_AUDIT_SEED=73000 moves it to fresh seeds.

import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import v8 from "node:v8";
import vm from "node:vm";
import test from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  SKIN_PRESETS,
  createSyntheticScene,
  groundTruthFromPose,
  mulberry32,
  polygonIoU,
  renderSyntheticFrame,
} from "./synthetic_face_bench.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, "../..");
export const W = 320, H = 240, FPS = 30;
export const LIGHT = "fst_1_2", DARK = "fst_5_6";
const LAYOUT = [[0.28, 0.14, 0.44, 0.19], [0.15, 0.54, 0.26, 0.18], [0.59, 0.54, 0.26, 0.18]];
const TAU = 2 * Math.PI;
const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const rad = (deg) => (deg * Math.PI) / 180;

// ---------------------------------------------------------------- numbers

export function quantile(values, p) {
  if (!values.length) return NaN;
  const s = Float64Array.from(values).sort();
  const at = (s.length - 1) * p, i = Math.floor(at);
  return s[i] + (at - i) * ((s[i + 1] ?? s[i]) - s[i]);
}
export const median = (v) => quantile(v, 0.5);
export const mean = (v) => (v.length ? v.reduce((a, b) => a + b, 0) / v.length : NaN);

// One shared bank of normal numbers. Each image row starts at its own random place in it.
const BANK = (() => {
  const rng = mulberry32(20261229), n = 1 << 18, out = new Float32Array(n);
  for (let i = 0; i < n; i += 2) {
    const r = Math.sqrt(-2 * Math.log(1 - rng())), a = TAU * rng();
    out[i] = r * Math.cos(a);
    out[i + 1] = r * Math.sin(a);
  }
  return out;
})();

// Smooth random motion: a sum of slow sines, scaled to a peak of about 1.
export function wander(rng, lo = 0.08, hi = 0.4, n = 5) {
  const parts = Array.from({ length: n }, () => [lo + (hi - lo) * rng(), TAU * rng(), 0.5 + rng()]);
  const total = parts.reduce((a, p) => a + p[2], 0) * 0.62;
  return (t) => parts.reduce((a, [f, ph, w]) => a + w * Math.sin(TAU * f * t + ph), 0) / total;
}

// ---------------------------------------------------------------- the face

const SKIN = 1, HAIR = 2, BROW = 3, EYE = 4, MOUTH = 5, RIM = 6, HAND = 7, SIDE = 8, OTHER = 9;
export const LABELS = { SKIN, HAIR, BROW, EYE, MOUTH, RIM, HAND, SIDE, OTHER };

// The author's face, built by the author's function. Options change one thing each:
// texture scales the skin contrast, hairline: false turns the dark top strip back into skin.
export function makeFace({ seed, tone = LIGHT, texture = 1, hairline = true, faceW = 0.34 * W, portrait = false } = {}) {
  const preset = SKIN_PRESETS[tone];
  const scene = createSyntheticScene({ width: W, height: H, seed, skin: { ...preset, contrast: preset.contrast * texture } });
  const { tw, th, mask } = scene, label = new Uint8Array(tw * th);
  const tex = [scene.texR, scene.texG, scene.texB];
  for (let j = 0; j < th; j++) {
    const v = (j + 0.5) / th;
    for (let i = 0; i < tw; i++) {
      const u = (i + 0.5) / tw, k = j * tw + i;
      if (!mask[k]) continue;
      label[k] = SKIN;
      if (v < 0.11 + 0.02 * Math.sin(u * 18 + seed)) {
        if (hairline) label[k] = HAIR;
        else [0.28, 0.25, 0.24].forEach((f, c) => { tex[c][k] /= f; });
      }
      if (v > 0.33 && v < 0.375 && ((u > 0.21 && u < 0.43) || (u > 0.57 && u < 0.79))) label[k] = BROW;
      for (const eu of [0.31, 0.69]) if (((u - eu) / 0.08) ** 2 + ((v - 0.42) / 0.032) ** 2 < 1) label[k] = EYE;
      if (((u - 0.5) / 0.14) ** 2 + ((v - 0.76) / 0.032) ** 2 < 1) label[k] = MOUTH;
    }
  }
  if (portrait) portraitSkin(scene, label);
  // A smaller face shows less detail. Without this the renderer would alias and flicker.
  const ratio = tw / faceW, base = tw / (0.34 * W);
  if (ratio > base * 1.02) for (const t of tex) blurTexture(t, mask, tw, th, 0.5 * Math.sqrt(ratio * ratio - base * base));
  return { ...scene, label, seed, tone, bgFloat: null };
}

// Added later. The author's skin pattern smoothed over 3 and 12 texture pixels, half and half. That fits ten real portraits
// in how fast the match falls when a region shifts, and roughly in the number of anchors. Their contrast is higher still.
function portraitSkin(scene, label) {
  const { tw, th, skin } = scene, tex = [scene.texR, scene.texG, scene.texB], ok = label.map((l) => (l === SKIN ? 1 : 0)), n = ok.reduce((a, b) => a + b, 0);
  const shade = (i, j) => 0.86 + 0.22 * Math.sqrt(Math.max(0, 1 - (((i + 0.5) / tw - 0.5) ** 2 / 0.2116 + ((j + 0.5) / th - 0.5) ** 2 / 0.2304) * 0.85));
  const pattern = new Float32Array(tw * th);
  for (let k = 0; k < pattern.length; k++) if (ok[k]) pattern[k] = tex[0][k] / (skin.rgb[0] * shade(k % tw, (k / tw) | 0)) - 1;
  const scale = (sigma) => {
    const f = pattern.slice();
    blurTexture(f, ok, tw, th, sigma);
    let m = 0, v = 0;
    for (let k = 0; k < f.length; k++) if (ok[k]) m += f[k] / n;
    for (let k = 0; k < f.length; k++) if (ok[k]) v += (f[k] - m) ** 2 / n;
    return f.map((x, k) => (ok[k] ? (x - m) / Math.sqrt(v) : 0));
  };
  const fine = scale(3), wide = scale(12), both = fine.map((x, k) => (x + wide[k]) * Math.SQRT1_2), rms = Math.sqrt(both.reduce((a, x) => a + x * x, 0) / n);
  for (let k = 0; k < both.length; k++) if (ok[k]) for (let c = 0; c < 3; c++) tex[c][k] = skin.rgb[c] * shade(k % tw, (k / tw) | 0) * (1 + (0.08 * both[k]) / rms);
}

function blurTexture(tex, mask, tw, th, sigma) {
  const r = Math.ceil(3 * sigma), w = Array.from({ length: 2 * r + 1 }, (_, i) => Math.exp(-0.5 * ((i - r) / sigma) ** 2));
  const pass = (src, dx, dy) => {
    const out = new Float32Array(src.length);
    for (let y = 0; y < th; y++) for (let x = 0; x < tw; x++) {
      const k = y * tw + x;
      if (!mask[k]) continue;
      let a = 0, b = 0;
      for (let i = -r; i <= r; i++) {
        const xx = x + i * dx, yy = y + i * dy;
        if (xx < 0 || yy < 0 || xx >= tw || yy >= th || !mask[yy * tw + xx]) continue;
        a += w[i + r] * src[yy * tw + xx]; b += w[i + r];
      }
      out[k] = a / b;
    }
    return out;
  };
  tex.set(pass(pass(tex, 1, 0), 0, 1));
}

// A bookcase: hard vertical edges, any brightness, a quarter of the spines in wood tones.
export function bookcase(seed) {
  const rng = mulberry32(seed * 53 + 7), bg = new Uint8ClampedArray(W * H * 4).fill(255);
  for (let shelf = 0; shelf * 58 < H; shelf++) {
    let x = -Math.floor(rng() * 8);
    while (x < W) {
      const w = 4 + Math.floor(rng() * 9), y = 15 + 225 * rng(), wood = rng() < 0.25;
      const tint = wood ? [1.25, 0.95, 0.7] : [0.8 + 0.4 * rng(), 0.8 + 0.4 * rng(), 0.8 + 0.4 * rng()];
      const top = shelf * 58 + Math.floor(rng() * 10);
      for (let yy = shelf * 58; yy < Math.min(H, shelf * 58 + 58); yy++) for (let xx = Math.max(0, x); xx < Math.min(W, x + w); xx++) {
        const p = (yy * W + xx) * 4, dark = yy < top || yy >= shelf * 58 + 54;
        for (let c = 0; c < 3; c++) bg[p + c] = dark ? 22 : y * tint[c];
      }
      x += w;
    }
  }
  return bg;
}

// ---------------------------------------------------------------- geometry
// A pose is the author's { cx, cy, baseW, baseH, scale, rollRad } plus optional
// yaw, pitch (rad), brow and jaw (skin shift as a share of face height), lid (0 to 1) and slide (glasses).
// With yaw or pitch the face lies on an ellipsoid of half-axes 0.46, 0.48 and 0.60 face widths or heights.

const EA = 0.46, EB = 0.48, EC = 0.6;

function solid(pose) {
  if (!pose.yaw && !pose.pitch) return null;
  const fw = pose.baseW * pose.scale, fh = pose.baseH * pose.scale, a = EA * fw, b = EB * fh, c = EC * fw;
  const cy = Math.cos(pose.yaw || 0), sy = Math.sin(pose.yaw || 0), cp = Math.cos(pose.pitch || 0), sp = Math.sin(pose.pitch || 0);
  const R = [[cy, 0, sy], [sp * sy, cp, -sp * cy], [-cp * sy, sp, cp * cy]]; // pitch after yaw
  const d = [1 / (a * a), 1 / (b * b), 1 / (c * c)];
  const M = (i, j) => R[i][0] * d[0] * R[j][0] + R[i][1] * d[1] * R[j][1] + R[i][2] * d[2] * R[j][2];
  return { R, a, b, c, fw, fh, m11: M(0, 0), m12: M(0, 1), m13: M(0, 2), m22: M(1, 1), m23: M(1, 2), m33: M(2, 2),
    zMax: Math.sqrt((R[2][0] * a) ** 2 + (R[2][1] * b) ** 2 + (R[2][2] * c) ** 2) };
}

// Where a skin point at rest (u, v) ends up on the moved face, and back.
const BROW_TOP = 0.11, BROW_MID = 0.345, BROW_END = 0.42, JAW_TOP = 0.5, JAW_SPAN = 0.48;
function deform(v, brow, jaw) {
  if (brow && v > BROW_TOP && v < BROW_END) v -= brow * (v < BROW_MID ? (v - BROW_TOP) / (BROW_MID - BROW_TOP) : (BROW_END - v) / (BROW_END - BROW_MID));
  if (jaw && v > JAW_TOP) v += (jaw * (v - JAW_TOP)) / JAW_SPAN;
  return v;
}
function undeform(v, brow, jaw) {
  if (jaw && v > JAW_TOP) return (v + (JAW_TOP * jaw) / JAW_SPAN) / (1 + jaw / JAW_SPAN);
  if (brow && v > BROW_TOP && v < BROW_END) {
    const k = BROW_MID - BROW_TOP, m = BROW_END - BROW_MID;
    return v < BROW_MID - brow ? (v - (BROW_TOP * brow) / k) / (1 - brow / k) : (v + (BROW_END * brow) / m) / (1 + brow / m);
  }
  return v;
}

// Face coordinates (0 to 1) to pixels, for the rigid head.
export function project(pose, u, v, body = solid(pose)) {
  const fw = pose.baseW * pose.scale, fh = pose.baseH * pose.scale;
  let x = (u - 0.5) * fw, y = (v - 0.5) * fh;
  if (body) {
    const z = body.c * Math.sqrt(Math.max(0, 1 - (x / body.a) ** 2 - (y / body.b) ** 2)), { R } = body;
    [x, y] = [R[0][0] * x + R[0][1] * y + R[0][2] * z, R[1][0] * x + R[1][1] * y + R[1][2] * z];
  }
  const c = Math.cos(pose.rollRad), s = Math.sin(pose.rollRad);
  return [pose.cx + c * x - s * y, pose.cy + s * x + c * y];
}

// The three true skin patches as polygons in pixels.
export function truePatches(pose) {
  const body = solid(pose);
  return LAYOUT.map(([x, y, w, h]) => [[x, y], [x + w, y], [x + w, y + h], [x, y + h]].map(([u, v]) => project(pose, u, v, body)));
}
// With eyes the tracker uses its other layout (klt_tracker.mjs:254), measured in eye distances from the middle of the eyes.
const EYE_LAYOUT = [[-0.42, -0.72, 0.42, -0.4], [-0.76, 0.38, -0.34, 0.72], [0.34, 0.38, 0.76, 0.72]];
function eyePatches(pose) {
  const d = 0.38, k = (0.34 * W) / (0.54 * H); // eye distance as a share of face width, width to height
  return EYE_LAYOUT.map(([x0, y0, x1, y1]) => [[x0, y0], [x1, y0], [x1, y1], [x0, y1]].map(([x, y]) => project(pose, 0.5 + x * d, 0.42 + y * d * k)));
}
export const centre = (poly) => [mean(poly.map((p) => p[0])), mean(poly.map((p) => p[1]))];

// ---------------------------------------------------------------- the camera

const RIM_RGB = [26, 26, 30];
const PULSE = [0.33 / 0.77, 1, 0.54 / 0.77];

function onRims(u, v) {
  const l = ((u - 0.31) / 0.15) ** 2 + ((v - 0.425) / 0.078) ** 2, r = ((u - 0.69) / 0.15) ** 2 + ((v - 0.425) / 0.078) ** 2;
  return (l >= 0.72 && l <= 1.05) || (r >= 0.72 && r <= 1.05) || (v > 0.405 && v < 0.435 && u >= 0.45 && u <= 0.55);
}

// Draws the head in rows y0 to y1: colors into `rgb`, labels into `map`, either may be null. `as` replaces every label.
function drawHead(face, pose, extra, y0, y1, rgb, map, as) {
  const { tw, th, texR, texG, texB, mask, label } = face, { cx, cy, baseW, baseH, scale, rollRad } = pose;
  const fw = baseW * scale, fh = baseH * scale, cosR = Math.cos(rollRad), sinR = Math.sin(rollRad), body = solid(pose);
  const brow = pose.brow || 0, jaw = pose.jaw || 0, lid = pose.lid || 0, reach = Math.ceil(0.55 * Math.hypot(fw, fh)) + 2 + Math.ceil(jaw * fh) + (body ? Math.ceil(0.12 * fw) : 0);
  const xa = clamp(Math.floor(cx - reach), 0, W - 1), xb = clamp(Math.ceil(cx + reach), 0, W - 1);
  const ya = Math.max(y0, clamp(Math.floor(cy - reach), 0, H - 1)), yb = Math.min(y1, clamp(Math.ceil(cy + reach), 0, H - 1));
  const pulse = extra.pulse || 0, glasses = extra.glasses, slide = pose.slide || 0, wrinkle = brow ? (0.06 * brow) / 0.034 : 0;
  for (let y = ya; y <= yb; y++) {
    const dy = y - cy;
    for (let x = xa; x <= xb; x++) {
      const dx = x - cx;
      let lx = cosR * dx + sinR * dy, ly = -sinR * dx + cosR * dy, shade = 1;
      if (body) {
        const q = body.m13 * lx + body.m23 * ly, disc = q * q - body.m33 * (body.m11 * lx * lx + 2 * body.m12 * lx * ly + body.m22 * ly * ly - 1);
        if (disc < 0) continue;
        const z = (-q + Math.sqrt(disc)) / body.m33, { R } = body;
        const X = R[0][0] * lx + R[1][0] * ly + R[2][0] * z, Y = R[0][1] * lx + R[1][1] * ly + R[2][1] * z, Z = R[0][2] * lx + R[1][2] * ly + R[2][2] * z;
        const lit = (s) => 0.86 + 0.22 * Math.sqrt(1 - 0.85 * (1 - s * s));
        shade = lit(clamp(z / body.zMax, 0, 1)) / lit(clamp(Z / body.c, 0, 1)); // the light stays in the room
        if (Z <= 0) { // side of the head: hair above, ear and jaw below
          const v = Y / fh + 0.5, skin = v > 0.36, tone = face.skin.rgb, f = (skin ? 0.8 : 0.2) * lit(clamp(z / body.zMax, 0, 1));
          if (rgb) { const p = 3 * (y * W + x); rgb[p] = tone[0] * f; rgb[p + 1] = tone[1] * f; rgb[p + 2] = tone[2] * f; }
          if (map) map[y * W + x] = as || (skin ? SIDE : HAIR);
          continue;
        }
        lx = X; ly = Y;
      }
      const u = lx / fw + 0.5, vMoved = ly / fh + 0.5, v = brow || jaw ? undeform(vMoved, brow, jaw) : vMoved;
      if (u <= 0 || u >= 1 || v <= 0 || v >= 1) continue;
      const tx = u * (tw - 1);
      let ty = v * (th - 1), ix = tx | 0, iy = ty | 0, i0 = iy * tw + ix;
      if (!mask[i0]) continue;
      let lab = label[i0];
      if (lid && lab === EYE && v < 0.388 + 0.064 * lid) { ty = (v + 0.09) * (th - 1); iy = ty | 0; i0 = iy * tw + ix; lab = SKIN; }
      const fx = tx - ix, fy = ty - iy, i1 = i0 + 1, i2 = i0 + tw, i3 = i2 + 1;
      const w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
      if (wrinkle && v > 0.15 && v < 0.31) shade *= 1 - wrinkle * Math.max(0, Math.cos((TAU * v) / 0.045));
      let r = (texR[i0] * w00 + texR[i1] * w10 + texR[i2] * w01 + texR[i3] * w11) * shade;
      let g = (texG[i0] * w00 + texG[i1] * w10 + texG[i2] * w01 + texG[i3] * w11) * shade;
      let b = (texB[i0] * w00 + texB[i1] * w10 + texB[i2] * w01 + texB[i3] * w11) * shade;
      if (glasses && onRims(u, vMoved - slide)) { [r, g, b] = RIM_RGB; lab = RIM; }
      if (pulse && (lab === SKIN || lab === MOUTH)) { r *= 1 + pulse * PULSE[0]; g *= 1 + pulse; b *= 1 + pulse * PULSE[2]; }
      if (rgb) { const p = 3 * (y * W + x); rgb[p] = r; rgb[p + 1] = g; rgb[p + 2] = b; }
      if (map) map[y * W + x] = as || lab;
    }
  }
}

// Sensor noise in grey levels for a pixel of value v, when a white pixel collects `white` electrons.
export function photonSigma(white, v, read = 4) {
  const lin = (Math.max(v, 4) / 255) ** 2.2;
  return ((255 / 2.2) * lin ** (1 / 2.2 - 1) * Math.sqrt(lin * white + read * read)) / white;
}

// Node frees image buffers late. Collecting after each run keeps the whole audit below 180 MB.
v8.setFlagsFromString("--expose-gc");
v8.setFlagsFromString("--semi-space-growth-factor=1");
const collect = vm.runInNewContext("gc");

// Only one camera is in use at a time, so all of them share one set of buffers.
const POOL = {};
const pooled = (name, Type, n) => (POOL[name] ||= new Type(n));

// Turns a scene description into frames. `script(t)` returns the pose and everything else at time t.
export class Camera {
  constructor({ face, bg = face.bg, noise = { author: 1.2 }, exposure = 0, readout = 0, seed = face.seed }) {
    Object.assign(this, { face, noise, exposure, readout, seed });
    this.bg = pooled("bg", Float64Array, W * H * 3);
    for (let i = 0; i < W * H; i++) for (let c = 0; c < 3; c++) this.bg[3 * i + c] = bg[4 * i + c];
    this.buf = pooled("buf", Float64Array, W * H * 3);
    this.tmp = noise.blur ? pooled("tmp", Float64Array, W * H * 3) : null;
    this.out = pooled("out", Uint8ClampedArray, W * H * 4).fill(255);
    this.sigma = noise.photons ? Float32Array.from({ length: 256 }, (_, v) => photonSigma(noise.photons, v)) : null;
  }

  frame(script, t, index) {
    const { buf, exposure, readout } = this, steps = exposure ? 5 : 1;
    buf.set(this.bg);
    if (steps === 1 && !readout) this.draw(script(t), 0, H - 1, 1);
    else {
      // Average over the exposure. With a rolling shutter each band of 4 rows has its own time.
      const band = readout ? 4 : H, add = pooled("add", Float64Array, W * H * 3);
      add.fill(0);
      for (let s = 0; s < steps; s++) {
        buf.set(this.bg);
        for (let y = 0; y < H; y += band) this.draw(script(t + exposure * ((s + 0.5) / steps - 0.5) + readout * ((y + band / 2) / H - 0.5)), y, Math.min(H, y + band) - 1);
        for (let i = 0; i < add.length; i++) add[i] += buf[i] / steps;
      }
      buf.set(add);
    }
    this.develop(script(t), index);
    return this.out;
  }

  draw(state, y0, y1) {
    drawHead(state.face || this.face, state.pose, state, y0, y1, this.buf, null);
    if (state.hand) drawHand(state.hand, y0, y1, this.buf, null);
    if (state.other) drawHead(state.other.face, state.other.pose, state, y0, y1, this.buf, null);
  }

  develop(state, index) {
    const { buf, out, noise } = this, rng = mulberry32(index * 9973 + this.seed * 37);
    const gain = state.gain || [1, 1, 1], bands = state.bands;
    if (noise.author !== undefined) {
      for (let y = 0, i = 0; y < H; y++) {
        const f = bands ? bands(y) : 1;
        for (let x = 0; x < W; x++, i++) for (let c = 0; c < 3; c++) out[4 * i + c] = buf[3 * i + c] * gain[c] * f;
      }
      const amp = noise.author * 1.732;
      if (amp) for (let i = 0; i < out.length; i += 4) {
        const n = (rng() * 2 - 1) * amp;
        out[i] += n; out[i + 1] += n; out[i + 2] += n;
      }
      return;
    }
    const { sigma } = this, step = noise.step || 1, src = noise.blur ? this.tmp : buf;
    for (let y = 0, k = 0; y < H; y++) {
      const f = bands ? bands(y) : 1;
      let at = (rng() * (BANK.length - 3 * W)) | 0;
      for (let x = 0; x < W; x++) for (let c = 0; c < 3; c++, k++, at++) {
        const v = clamp(buf[k] * gain[c] * f, 0, 255);
        src[k] = v + sigma[v | 0] * BANK[at];
      }
    }
    for (let n = 0; n < (noise.blur || 0); n++) blurFrame(src, this.buf);
    for (let i = 0, k = 0; i < W * H; i++) for (let c = 0; c < 3; c++, k++) out[4 * i + c] = step === 1 ? src[k] : Math.round(src[k] / step) * step;
  }
}

// One pass of [1 2 1] / 4 in both directions, a stand-in for the denoiser in a webcam.
function blurFrame(img, tmp) {
  const row = 3 * W;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) for (let c = 0; c < 3; c++) {
    const k = y * row + 3 * x + c;
    tmp[k] = 0.5 * img[k] + 0.25 * (img[x ? k - 3 : k] + img[x < W - 1 ? k + 3 : k]);
  }
  for (let y = 0; y < H; y++) for (let k = y * row; k < (y + 1) * row; k++)
    img[k] = 0.5 * tmp[k] + 0.25 * (tmp[y ? k - row : k] + tmp[y < H - 1 ? k + row : k]);
}

// The person's own hand: an oval of the same skin with its own texture and darker edges.
function drawHand({ face, x: hx, y: hy, rx, ry }, y0, y1, rgb, map) {
  const { tw, texR, texG, texB } = face;
  for (let y = Math.max(y0, Math.ceil(hy - ry)); y <= Math.min(y1, Math.floor(hy + ry)); y++)
    for (let x = Math.max(0, Math.ceil(hx - rx)); x <= Math.min(W - 1, Math.floor(hx + rx)); x++) {
      const a = (x - hx) / rx, b = (y - hy) / ry, d = a * a + b * b;
      if (d > 1) continue;
      const tx = 40 + 20 * (a + 1), ty = 86 + 14 * (b + 1), ix = tx | 0, iy = ty | 0, fx = tx - ix, fy = ty - iy, i = iy * tw + ix;
      const mix = (t) => (t[i] * (1 - fx) + t[i + 1] * fx) * (1 - fy) + (t[i + tw] * (1 - fx) + t[i + tw + 1] * fx) * fy;
      const f = 1 - 0.35 * d * d, p = 3 * (y * W + x);
      if (rgb) { rgb[p] = mix(texR) * f; rgb[p + 1] = mix(texG) * f; rgb[p + 2] = mix(texB) * f; }
      if (map) map[y * W + x] = HAND;
    }
}

// What each pixel of a frame shows: 0 background, else a label from LABELS.
export function labelMap(script, t, face, out = new Uint8Array(W * H)) {
  out.fill(0);
  const s = script(t);
  drawHead(s.face || face, s.pose, s, 0, H - 1, null, out);
  if (s.hand) drawHand(s.hand, 0, H - 1, null, out);
  if (s.other) drawHead(s.other.face, s.other.pose, s, 0, H - 1, null, out, OTHER);
  return out;
}

// The pixels the app averages for one box: whole pixels, as in camera.js:260-264.
export function pixelBox(box) {
  const x = clamp(Math.round(box[0] * W), 0, W - 1), y = clamp(Math.round(box[1] * H), 0, H - 1);
  return [x, y, clamp(Math.round(box[2] * W), 1, W - x), clamp(Math.round(box[3] * H), 1, H - y)];
}

// ---------------------------------------------------------------- the app, unchanged

// The pinned files run as they are. camera.js is the wiring at 4520b40, the estimator is the one on main at ff7b5dc.
export const APP = {
  "camera.js": ["4520b40", "webapp/public/camera.js", "f9d6c65cfe88ff8afe632cbdc02b21f47c1c17228f442dcc91bdba6720c344e8"],
  "face_tracker.mjs": ["ff7b5dc", "webapp/public/face_tracker.mjs", "0ad65ffa1ef8a8fdb7932ad1d3c540d7c71dcec954b1fb1d6bf7b20e27500e31"],
  "model_runtime.mjs": ["ff7b5dc", "webapp/public/model_runtime.mjs", "33e7f3296cd5480c6c26590281811c4458e3467ea8ba45127e6960a0eefc4948"],
};

const sha256 = (data) => createHash("sha256").update(data).digest("hex");

export const REVIEWED = {
  "README.md": "e541a1d457dbb9c95ec7e0b66ba7f1aef96688e65d43b9509117030df83c4f5c",
  "RESULTS.md": "5867d007eb575c13ad90af049ffa49822e9bf971e62297fb42f0ac01fba59a75",
  "klt_tracker.mjs": "365035b972ac9eb0869f46787d938f2957ea8ec5da1175965c93e75ddc752287",
  "klt_tracker.test.mjs": "be493550a514bf821f10c3f0624179b9d5e1b86ad877e725ce73d88ed2277476",
  "synthetic_face_bench.mjs": "342ec71ea15dac7705709c12112d1de9e8ad5c9399411a7a760757af93f77e32",
};
// A repaired tracker or app may be tested with the same rows. Otherwise the reviewed files must be untouched.
const REPAIR = !!(process.env.KLT_AUDIT_TARGET || process.env.KLT_AUDIT_WEB || process.env.KLT_AUDIT_GATE);
export function changedFiles() {
  return Object.entries(REVIEWED).filter(([name, hash]) => sha256(fs.readFileSync(path.join(HERE, name))) !== hash).map(([name]) => name);
}

// Text replacements in a copy of camera.js, tried after the locked run.
export const APP_REPAIRS = {
  // a slow change of appearance while the detector still sees the same face: go on with today's regions, keep the buffer
  fallback: [['import { KltFaceRoiTracker } from "./klt_tracker.mjs";', 'import { KltFaceRoiTracker, boxIoU } from "./klt_tracker.mjs";'],
    ["    // Fail closed on occlusion, blank frame, low inliers, or seat swap / scene cut:", `    if (kltRes.reason === "scene_cut" && kltState.lastBox) {
      const last = kltState.lastBox;
      kltState.resets += 1;
      resetKltState(kltState, tracker);
      const base = tracker.update(pixels, width, height, nowMs, video);
      if (!base.multipleFaces && base.faceLocked && base.faceBox && boxIoU(base.faceBox, last) >= 0.5) {
        kltState.lastKfMs = nowMs;
        return { track: { ...base, kltEnabled: true, kltState: "fallback", trackerResets: kltState.resets }, kltLossReason: null };
      }
      kltState.resets -= 1;
    }
    // Fail closed on occlusion, blank frame, low inliers, or seat swap / scene cut:`]],
  // three losses within 10 s: leave this face to today's tracker for 30 s
  brake: [["  const enabled = kltState.isEnabled();", "  const enabled = kltState.isEnabled() && nowMs >= (kltState.pausedUntil || 0);"],
    ["    kltState.resets += 1;\n    resetKltState(kltState, tracker);\n    return {\n      track: {\n        rois: DEFAULT_ROIS.map((r) => [...r]),\n        faceBox: null,\n        faceLocked: false,\n        skinPresent: false,\n        faceConfidence: 0,\n        motionPx: 0,\n        multipleFaces: false,",
     "    kltState.resets += 1;\n    kltState.losses = (kltState.losses || []).filter((at) => nowMs - at < 10000).concat(nowMs);\n    if (kltState.losses.length >= 3) kltState.pausedUntil = nowMs + 30000;\n    resetKltState(kltState, tracker);\n    return {\n      track: {\n        rois: DEFAULT_ROIS.map((r) => [...r]),\n        faceBox: null,\n        faceLocked: false,\n        skinPresent: false,\n        faceConfidence: 0,\n        motionPx: 0,\n        multipleFaces: false,"]],
};
const appPatches = [];
function patch(source, name, list) {
  for (const [from, to] of list) {
    if (source.split(from).length !== 2) throw new Error(`the repair ${name} does not fit this file`);
    source = source.replace(from, () => to);
  }
  return source;
}

let appPromise;
export function loadApp() {
  appPromise ||= (async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "klt-audit-app-"));
    process.on("exit", () => fs.rmSync(dir, { recursive: true, force: true }));
    const given = process.env.KLT_AUDIT_WEB; // a repaired webapp/public to test instead
    for (const [name, [rev, file, hash]] of Object.entries(APP)) {
      let data = given ? fs.readFileSync(path.join(given, name)) : execFileSync("git", ["show", `${rev}:${file}`], { cwd: REPO, maxBuffer: 1 << 24 });
      if (!given && sha256(data) !== hash) throw new Error(`${file} at ${rev} is not the pinned file`);
      if (name === "camera.js") for (const p of appPatches) data = patch(String(data), p, APP_REPAIRS[p]);
      fs.writeFileSync(path.join(dir, name), data);
    }
    fs.copyFileSync(process.env.KLT_AUDIT_TARGET || path.join(given || HERE, "klt_tracker.mjs"), path.join(dir, "klt_tracker.mjs"));
    fs.writeFileSync(path.join(dir, "package.json"), '{"type":"module"}');
    return import(pathToFileURL(path.join(dir, "camera.js")).href);
  })();
  return appPromise;
}

// Everything startCamera asks of a browser. Time comes from the frames, not from the clock.
let currentPixels = null;
function fakeBrowser() {
  const canvas = () => ({ getContext: () => ({ drawImage() {}, getImageData: () => ({ data: currentPixels }) }) });
  const put = (key, value) => Object.defineProperty(globalThis, key, { configurable: true, writable: true, value });
  put("document", Object.assign(new EventTarget(), { createElement: canvas, hidden: false }));
  put("window", new EventTarget());
  put("navigator", { mediaDevices: { getUserMedia: async () => {
    const track = Object.assign(new EventTarget(), { stop() {}, readyState: "live", muted: false });
    return { getTracks: () => [track], getVideoTracks: () => [track] };
  } } });
}

export async function openApp(options) {
  const { startCamera } = await loadApp();
  if (!globalThis.document) fakeBrowser();
  let next = null;
  const video = { videoWidth: W, videoHeight: H, readyState: 4, play: async () => {}, pause() {},
    requestVideoFrameCallback(fn) { next = fn; return 1; }, cancelVideoFrameCallback() { next = null; } };
  const arm = { readings: [], track: null, resets: 0 };
  // The app's 100 ms watchdog reads the real clock, which has nothing to do with these frames.
  const timer = globalThis.setInterval;
  globalThis.setInterval = () => 0;
  try {
    const cam = await startCamera(video, { ...options, onTrack: (r) => { arm.track = r; },
      onReading: (r) => { arm.last = r; if (r.status === "ready") arm.readings.push([arm.t, r.bpm]); } });
    arm.stop = () => cam.stop();
  } finally {
    globalThis.setInterval = timer;
  }
  arm.push = (pixels, t) => { currentPixels = pixels; arm.t = t; next(t * 1000, { mediaTime: t }); };
  return arm;
}

// A stand-in for a perfect detector. It hands the app the true regions and a true box.
export function oracle(script) {
  return { now: 0, reset() {}, update() {
    const { pose } = script(this.now), patches = truePatches(pose);
    const fw = pose.baseW * pose.scale, fh = pose.baseH * pose.scale;
    const rois = patches.map((p, z) => { const [x, y] = centre(p), w = LAYOUT[z][2] * fw, h = LAYOUT[z][3] * fh; return [(x - w / 2) / W, (y - h / 2) / H, w / W, h / H]; });
    return { rois, faceBox: trueBox(pose), faceLocked: true, skinPresent: true, faceConfidence: 1, motionPx: 0, multipleFaces: false, mode: "oracle" };
  } };
}

// ---------------------------------------------------------------- face boxes

const boxOf = (points) => {
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]), x = Math.min(...xs), y = Math.min(...ys);
  return [x / W, y / H, (Math.max(...xs) - x) / W, (Math.max(...ys) - y) / H];
};

// The best box there is. Flat faces: the author's own ground truth. Turned heads: the box whose
// layout puts the three regions on their true centres.
export function trueBox(pose) {
  if (!pose.yaw && !pose.pitch) return groundTruthFromPose(pose, W, H).faceBox;
  const [f, l, r] = truePatches(pose).map(centre);
  const fw = Math.hypot(r[0] - l[0], r[1] - l[1]) / 0.44, mid = [(l[0] + r[0]) / 2, (l[1] + r[1]) / 2];
  const fh = Math.hypot(mid[0] - f[0], mid[1] - f[1]) / 0.395, k = (0.5 - 0.235) / 0.395;
  const cx = f[0] + k * (mid[0] - f[0]), cy = f[1] + k * (mid[1] - f[1]);
  return [(cx - fw / 2) / W, (cy - fh / 2) / H, fw / W, fh / H];
}

// A box drawn tightly around the visible face oval, as detectors return it. It hardly grows when the head tilts.
export function tightBox(pose) {
  const points = [];
  for (let i = 0; i < 64; i++) points.push(project(pose, 0.5 + EA * Math.cos((TAU * i) / 64), 0.5 + EB * Math.sin((TAU * i) / 64), null));
  return boxOf(points);
}

export { renderSyntheticFrame, polygonIoU, groundTruthFromPose, mulberry32, TAU, rad, clamp, LAYOUT, drawHead };

// ---------------------------------------------------------------- scenes

const REST = { cx: W / 2, cy: H / 2, baseW: 0.34 * W, baseH: 0.54 * H, scale: 1, rollRad: 0 };
const MM = (0.34 * W) / 150 / (0.54 * H); // one millimetre as a share of face height, for a face 150 mm wide

// The author's motion (makeTrajectoryPose), +-25 px, +-15% and +-12 degrees. `size` scales all three, `speed` the rate.
export function authorMotion(seed, size = 1, speed = 1) {
  const sgn = seed % 2 === 0 ? 1 : -1, f = (0.85 + (seed % 5) * 0.08) * speed;
  return (t) => ({ ...REST, cx: W / 2 + sgn * 25 * size * Math.sin(TAU * 0.36 * f * t), cy: H / 2 + (seed % 3 === 0 ? -1 : 1) * 14 * size * Math.sin(TAU * 0.44 * f * t),
    scale: 1 + sgn * 0.15 * size * Math.sin(TAU * 0.32 * f * t), rollRad: rad(sgn * 12 * size * Math.sin(TAU * 0.38 * f * t)) });
}

// Somebody sitting still: about 3 mm of sway.
export function sitting(rng, size = 1) {
  const [x, y, s, r] = [0, 1, 2, 3].map(() => wander(rng));
  return (t) => ({ ...REST, cx: W / 2 + 2 * size * x(t), cy: H / 2 + 1.2 * size * y(t), scale: 1 + 0.006 * size * s(t), rollRad: rad(0.6 * size * r(t)) });
}

// Moves between 0 and 1 (or -1) and back: rise, hold, fall, at irregular times.
export function events(rng, { every, rise, hold, fall = rise, sides = false }, length = 70) {
  const list = [];
  for (let t = every[0] * rng(); t < length;) {
    const h = hold[0] + (hold[1] - hold[0]) * rng();
    list.push([t, h, sides && rng() < 0.5 ? -1 : 1]);
    t += rise + h + fall + every[0] + (every[1] - every[0]) * rng();
  }
  const ease = (x) => 0.5 - 0.5 * Math.cos(Math.PI * clamp(x, 0, 1));
  return (t) => {
    for (const [t0, h, sign] of list) if (t >= t0 && t < t0 + rise + h + fall) return sign * (t < t0 + rise ? ease((t - t0) / rise) : ease((t0 + rise + h + fall - t) / fall));
    return 0;
  };
}

export function pulseWave(rng, tone, bpm) {
  const f = bpm / 60, a = tone === DARK ? 0.0023 : 0.0042, ph = TAU * rng(); // green swing as locked in 2623d60
  return (t) => a * (Math.sin(TAU * f * t + ph) + 0.25 * Math.sin(2 * TAU * f * t + 2 * ph + 0.6));
}

// Chewing or talking. Returns the chin drop over time as a share of face height.
export function chewing(rng, hz, mm) {
  let phase = 0, last = 0, f = hz;
  const cycle = [];
  for (let i = 0; i < 70 * 120; i++) { // 3% jitter in the length of each cycle
    if (phase - last >= 1) { last = Math.floor(phase); f = hz * (1 + 0.03 * (2 * rng() - 1)); }
    cycle.push(mm * MM * (0.5 - 0.5 * Math.cos(TAU * phase)));
    phase += f / 120;
  }
  return (t) => cycle[Math.max(0, Math.round(t * 120))] ?? 0;
}
export function talking(rng, mm) {
  const a = wander(rng, 1.8, 5, 7), b = wander(rng, 1.8, 5, 7), phrase = events(rng, { every: [0.3, 1.2], rise: 0.15, hold: [1.5, 5] });
  return (t) => mm * MM * phrase(t) * clamp(0.5 + 0.35 * a(t) + 0.25 * b(t), 0, 1);
}

// The scenes of the app rows. Each returns { script, camera options }, given a seeded generator.
export const SCENES = {
  sitting: (c) => ({ pose: sitting(c.rng) }),
  moving: (c) => ({ pose: authorMotion(c.seed) }),
  as_published: (c) => ({ pose: authorMotion(c.seed), asPublished: true }), // added after rehearsal: the benchmark's own frames
  tilting: (c) => {
    const sway = sitting(c.rng), tilt = events(c.rng, { every: [1, 2.5], rise: 0.6, hold: [2, 3.5], sides: true }), deg = 12 + 4 * c.rng();
    return { pose: (t) => { const p = sway(t), a = rad(deg) * tilt(t), neck = 0.7 * REST.baseH; return { ...p, rollRad: p.rollRad + a, cx: p.cx + neck * Math.sin(a), cy: p.cy + neck * (1 - Math.cos(a)) }; } };
  },
  turning: (c) => {
    const sway = sitting(c.rng), turn = events(c.rng, { every: [1, 3], rise: 0.6, hold: [1.5, 3.5], sides: true }), deg = 20 + 5 * c.rng(), nod = wander(c.rng);
    return { pose: (t) => ({ ...sway(t), yaw: rad(deg) * turn(t), pitch: rad(4) * nod(t) }) };
  },
  chewing: (c) => {
    const sway = sitting(c.rng); let hz;
    do hz = 0.94 + 1.23 * c.rng(); while (Math.abs(hz * 60 - c.bpm) < 20);
    const jaw = chewing(c.rng, hz, 8 + 4 * c.rng());
    return { pose: (t) => ({ ...sway(t), jaw: jaw(t) }), hz };
  },
  calling: (c) => {
    const sway = sitting(c.rng, 2), jaw = talking(c.rng, 6), look = wander(c.rng, 0.1, 0.5);
    const lift = events(c.rng, { every: [2, 5], rise: 0.2, hold: [0.3, 1], fall: 0.3 }), mm = 4 + 4 * c.rng(), blink = events(c.rng, { every: [1.5, 5], rise: 0.07, hold: [0.03, 0.1], fall: 0.12 });
    return { pose: (t) => ({ ...sway(t), jaw: jaw(t), brow: mm * MM * lift(t), lid: blink(t), yaw: rad(8) * look(t) }) };
  },
  nodding: (c) => {
    const sway = sitting(c.rng); let hz;
    do hz = 1.1 + 0.9 * c.rng(); while (Math.abs(hz * 60 - c.bpm) < 20);
    const beat = chewing(c.rng, hz, 1);
    return { pose: (t) => { const p = sway(t), b = beat(t) / MM - 0.5; return { ...p, cy: p.cy + 5 * b, pitch: rad(5) * b }; }, hz };
  },
  evening: (c) => ({ pose: sitting(c.rng), noise: { photons: 4000 } }),
  soft_skin: (c) => ({ pose: sitting(c.rng), texture: 0.5 }),
  smooth_skin: (c) => ({ pose: sitting(c.rng), texture: 0.25 }),
  desk: (c) => { const p = sitting(c.rng, 0.7); return { pose: (t) => { const q = p(t); return { ...q, scale: (q.scale * 76) / (0.34 * W) }; }, faceW: 76 }; },
  desk_far: (c) => { const p = sitting(c.rng, 0.5); return { pose: (t) => { const q = p(t); return { ...q, scale: (q.scale * 57) / (0.34 * W) }; }, faceW: 57 }; },
  bookcase: (c) => ({ pose: authorMotion(c.seed, 0.5), bg: bookcase(c.seed) }),
  warm_lamp: (c) => ({ pose: sitting(c.rng), gain: (t) => { const k = clamp((t - 3) / 20, 0, 1); return [1 + 0.1 * k, 1, 1 - 0.1 * k]; } }),
};

// The author's own renderer with the light and noise of G3.
function authorFrames(face, pose, pulse) {
  const out = pooled("out", Uint8ClampedArray, W * H * 4);
  return (_, t, f) => renderSyntheticFrame(face, pose(t), { out, frameIdx: f, illumGain: 1 + 0.03 * Math.sin(TAU * 0.4 * t), pulseDelta: pulse(t), noiseSigma: 1.2 });
}

export function buildScene(name, { seed, tone, pulse = true, portrait = false }) {
  const rng = mulberry32(seed), bpm = 62 + 52 * rng(), wave = pulseWave(rng, tone, bpm);
  const s = SCENES[name]({ rng, seed, tone, bpm });
  const face = makeFace({ seed, tone, texture: s.texture, hairline: !!s.asPublished, faceW: s.faceW, portrait });
  const script = (t) => ({ pose: s.pose(t), pulse: pulse ? wave(t) : 0, gain: s.gain?.(t), glasses: s.glasses });
  const camera = new Camera({ face, bg: s.bg, noise: s.noise || { photons: 10000 }, exposure: s.exposure, readout: s.readout });
  if (s.asPublished) camera.frame = authorFrames(face, s.pose, (t) => (pulse ? wave(t) : 0));
  return { script, camera, face, bpm, hz: s.hz };
}

// ---------------------------------------------------------------- measuring

let trackerPromise;
export const loadTracker = () => (trackerPromise ||= import(process.env.KLT_AUDIT_TARGET ? pathToFileURL(path.resolve(process.env.KLT_AUDIT_TARGET)).href : "./klt_tracker.mjs"));

// Average color of one box by the app's own rule (camera.js:260-290), or null when too few pixels pass.
export function readBox(px, box) {
  const [x0, y0, w, h] = pixelBox(box), sum = [0, 0, 0];
  let n = 0;
  for (let y = y0; y < y0 + h; y++) for (let x = x0; x < x0 + w; x++) {
    const p = (y * W + x) * 4, r = px[p], g = px[p + 1], b = px[p + 2];
    if (r >= 250 || g < 25 || b < 15 || r <= g || r <= b + 5) continue;
    sum[0] += r; sum[1] += g; sum[2] += b; n++;
  }
  return n < w * h * 0.55 ? null : sum.map((v) => v / n);
}

// Amplitude, in percent, of a sine with the power that `values` holds between 42 and 180 BPM.
export function swing(values, fps = FPS) {
  const n = values.length, m = mean(values);
  let power = 0, a = 0, b = 0;
  for (let i = 0; i < n; i++) { const t = i - (n - 1) / 2; a += t * (values[i] - m); b += t * t; }
  for (let k = Math.ceil((0.7 * n) / fps); k <= Math.floor((3 * n) / fps); k++) {
    let re = 0, im = 0;
    for (let i = 0; i < n; i++) {
      const v = (values[i] - m - (a / b) * (i - (n - 1) / 2)) * (0.5 - 0.5 * Math.cos((TAU * i) / (n - 1)));
      re += v * Math.cos((TAU * k * i) / n); im += v * Math.sin((TAU * k * i) / n);
    }
    power += re * re + im * im;
  }
  return (100 * Math.sqrt((32 * power) / 3)) / n; // a Hann window keeps 3/8 of the power
}

const relative = (series) => { const m = mean(series); return series.map((v) => v / m); };

// How much a region's movement adds to green, beyond a region that sits perfectly. Mean of the three regions.
export function addedSwing(green, truth, fps = FPS) {
  let from = 0, best = [0, 0];
  for (let i = 0; i <= green.length; i++) if (i === green.length || !green[i] || !truth[i]) { if (i - from > best[1] - best[0]) best = [from, i]; from = i + 1; }
  if (best[1] - best[0] < 5 * fps) return NaN; // no 5 s in one piece
  return mean([0, 1, 2].map((z) => {
    const a = relative(green.slice(...best).map((c) => c[z])), b = relative(truth.slice(...best).map((c) => c[z]));
    return swing(a.map((v, i) => v - b[i]), fps);
  }));
}

const inside = (poly, x, y) => {
  let sign = 0;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length], s = Math.sign((b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]));
    if (s && sign && s !== sign) return false;
    sign ||= s;
  }
  return true;
};
const upright = (pose) => truePatches(pose).map((p, z) => { const [x, y] = centre(p), w = LAYOUT[z][2] * pose.baseW * pose.scale, h = LAYOUT[z][3] * pose.baseH * pose.scale; return [(x - w / 2) / W, (y - h / 2) / H, w / W, h / H]; });

// ---------------------------------------------------------------- family 1 to 14: the tracker alone

const still = (c, more) => { const p = sitting(c.rng); return { ...more, pose: (t) => ({ ...p(t), ...(more.move ? more.move(t) : {}) }) }; };
const smaller = (px) => (c) => { const k = px / (0.34 * W), p = authorMotion(c.seed); return { faceW: px, pose: (t) => { const q = p(t); return { ...q, cx: W / 2 + k * (q.cx - W / 2), cy: H / 2 + k * (q.cy - H / 2), scale: k * q.scale }; } }; };
const shift = (pose, along) => { const a = along * pose.baseW * pose.scale; return { ...pose, cx: pose.cx + a * Math.cos(pose.rollRad), cy: pose.cy + a * Math.sin(pose.rollRad) }; };
const tilted = (c) => SCENES.tilting(c);
const outline = (pose) => { const b = solid(pose); if (!b) return trueBox(pose); const [x, y] = [0, 1].map((i) => Math.hypot(b.R[i][0] * b.a, b.R[i][1] * b.b, b.R[i][2] * b.c)); return [(pose.cx - x) / W, (pose.cy - y) / H, (2 * x) / W, (2 * y) / H]; };
const randomLight = (c, width) => { const g = Float32Array.from({ length: 4096 }, () => 1 + width * (c.rng() - 0.5)); return (t) => { const k = g[Math.round(t * FPS) & 4095]; return [k, k, k]; }; };
const lean = (c, texture) => {
  const p = sitting(c.rng), q = sitting(c.rng), side = c.seed % 2 ? 1 : -1, b = makeFace({ seed: c.seed + 500, tone: c.tone, texture });
  const at = (t) => 0.5 - 0.5 * Math.cos(Math.PI * clamp((t - 4) / 1.5, 0, 1)), gone = (t) => clamp((t - 5.5) / 1, 0, 1);
  const first = (t) => shift(p(t), -side * (0.25 * at(t) + 1.6 * gone(t))), second = (t) => shift(q(t), side * 1.3 * (1 - at(t)));
  const covered = (t) => Math.abs(second(t).cx - first(t).cx) < 0.5 * REST.baseW;
  return { texture, pose: first, other: (t) => (t < 4 ? null : { face: b, pose: second(t) }), box: (t) => trueBox(covered(t) ? second(t) : first(t)), change: [4, 6.5] };
};
const normal = (rng) => () => { const u = 1 - rng(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * rng()); };
const noisyBoxes = (c, size) => { const n = normal(c.rng); return { pose: authorMotion(c.seed), seconds: 60, boxOf: (p) => { const [x, y, w, h] = trueBox(p), kw = 1 + 0.04 * size * n(), kh = 1 + 0.04 * size * n(); return [x + w * (0.025 * size * n() + (1 - kw) / 2), y + h * (0.025 * size * n() + (1 - kh) / 2), w * kw, h * kh]; } }; };
const hand = (z, rx, ry) => (c) => {
  const p = sitting(c.rng), skin = makeFace({ seed: c.seed + 700, tone: c.tone });
  const on = (t) => Math.max(...[2.5, 6.2].map((a) => Math.min(clamp((t - a) / 0.4, 0, 1), clamp((a + 2.8 - t) / 0.4, 0, 1))));
  return { pose: p, covered: (t) => (on(t) > 0 ? z : -1), hand: (t) => { const k = on(t); if (!k) return null; const [x, y] = centre(truePatches(p(t))[z]); return { face: skin, x: x + (z ? 0 : (1 - k) * 170), y: y + (z ? (1 - k) * 170 : 0), rx, ry }; } };
};

// [family, limits that apply, scene]. Limits: P place, T skin tone, I identity. Lower case: soft only.
export const ALONE = {
  published: [1, "PT", (c) => ({ pose: authorMotion(c.seed), asPublished: true })],
  evening: [1, "PT", (c) => ({ pose: authorMotion(c.seed), noise: { photons: 4000 } })],
  dim: [1, "P", (c) => ({ pose: authorMotion(c.seed), noise: { photons: 2000 } })],
  dark_room: [1, "P", (c) => ({ pose: authorMotion(c.seed), noise: { photons: 700, blur: 2, step: 3 } })],
  soft_skin: [1, "PT", (c) => ({ pose: authorMotion(c.seed), texture: 0.5 })],
  smooth_skin: [1, "p", (c) => ({ pose: authorMotion(c.seed), texture: 0.25 })],
  bookcase: [2, "P", (c) => ({ pose: authorMotion(c.seed), bg: bookcase(c.seed) })],
  bookcase_wide: [2, "P", (c) => { const side = c.seed % 2 ? 0.06 : -0.06; return { pose: authorMotion(c.seed), bg: bookcase(c.seed), asked: (p) => shift({ ...p, baseW: 1.12 * p.baseW }, side / 1.12), cheek: side < 0 ? 1 : 2 }; }],
  bookcase_turn: [2, "P", (c) => still(c, { bg: bookcase(c.seed), move: (t) => ({ yaw: rad(25) * Math.sin(TAU * 0.2 * t) }) })],
  brows: [3, "P", (c) => { const up = events(c.rng, { every: [2, 5], rise: 0.2, hold: [0.3, 1], fall: 0.3 }), mm = 4 + 4 * c.rng(); return still(c, { move: (t) => ({ brow: mm * MM * up(t) }) }); }],
  blinks: [3, "P", (c) => { const lid = events(c.rng, { every: [1.5, 5], rise: 0.07, hold: [0.03, 0.1], fall: 0.12 }); return still(c, { move: (t) => ({ lid: lid(t) }) }); }],
  chewing: [3, "P", (c) => { const jaw = chewing(c.rng, 0.94 + 1.23 * c.rng(), 8 + 4 * c.rng()); return still(c, { move: (t) => ({ jaw: jaw(t) }) }); }],
  talking: [3, "P", (c) => { const jaw = talking(c.rng, 6), up = events(c.rng, { every: [2, 5], rise: 0.2, hold: [0.3, 1], fall: 0.3 }), lid = events(c.rng, { every: [1.5, 5], rise: 0.07, hold: [0.03, 0.1], fall: 0.12 }); return still(c, { move: (t) => ({ jaw: jaw(t), brow: 6 * MM * up(t), lid: lid(t) }) }); }],
  yaw: [4, "P", (c) => still(c, { move: (t) => ({ yaw: rad(25) * Math.sin(TAU * 0.2 * t) }) })],
  pitch: [4, "P", (c) => still(c, { move: (t) => ({ pitch: rad(20) * Math.sin(TAU * 0.2 * t) }) })],
  yaw_outline: [4, "", (c) => ({ ...still(c, { move: (t) => ({ yaw: rad(25) * Math.sin(TAU * 0.2 * t) }) }), boxOf: outline })],
  blur_fast: [5, "P", (c) => ({ pose: authorMotion(c.seed, 1, 3), exposure: 1 / 30 })],
  flicker_5: [5, "P", (c) => ({ pose: authorMotion(c.seed), gain: randomLight(c, 0.05) })],
  flicker_15: [5, "P", (c) => ({ pose: authorMotion(c.seed), gain: randomLight(c, 0.15) })],
  mains: [5, "P", (c) => ({ pose: authorMotion(c.seed), readout: 0.025, bands: (t) => (y) => 1 + 0.1 * Math.sin(TAU * 100 * (t + (0.025 * y) / H)) })],
  color_step: [5, "P", (c) => ({ pose: authorMotion(c.seed), gain: (t) => (t < 5 ? [1, 1, 1] : [1.1, 1, 0.9]) })],
  warm_lamp: [5, "P", (c) => ({ pose: authorMotion(c.seed), seconds: 30, gain: (t) => { const k = clamp((t - 3) / 20, 0, 1); return [1 + 0.1 * k, 1, 1 - 0.1 * k]; } })],
  minute: [6, "P", (c) => ({ pose: authorMotion(c.seed), seconds: 60 })],
  minute_alone: [6, "p", (c) => ({ pose: authorMotion(c.seed), seconds: 60, once: true })],
  minute_jitter: [6, "P", (c) => noisyBoxes(c, 1)],
  swap: [7, "I", (c) => { const p = sitting(c.rng), b = makeFace({ seed: c.seed + 500, tone: c.tone }); return { pose: p, face: (t) => (t < 5 ? null : b), box: (t) => trueBox(p(t)), change: [5, 6] }; }],
  swap_lean: [7, "I", (c) => lean(c, 1)],
  swap_lean_soft: [7, "i", (c) => lean(c, 0.5)],
  skew: [9, "P", (c) => ({ pose: authorMotion(c.seed, 1, 3), readout: 0.025 })],
  glasses_slide: [10, "P", (c) => ({ pose: sitting(c.rng), seconds: 30, glasses: true, slide: (t) => 11 * MM * (t < 25 ? clamp((t - 2) / 20, 0, 1) : 1 - clamp((t - 25) / 0.25, 0, 1)) })],
  hand_cheek: [11, "P", hand(1, 24, 34)],
  hand_forehead: [11, "P", hand(0, 34, 17)],
  desk: [12, "PT", smaller(76)],
  desk_far: [12, "P", smaller(57)],
  shake: [13, "P", (c) => { const f = 1.5 + 0.5 * c.rng(); return still(c, { move: (t) => ({ yaw: rad(15) * Math.sin(TAU * f * t) }) }); }],
  fps_15: [13, "P", (c) => ({ pose: authorMotion(c.seed), fps: 15 })],
  gaps: [13, "P", (c) => { const miss = Uint8Array.from({ length: 4096 }, () => (c.rng() < 0.1 ? 1 : 0)); return { pose: authorMotion(c.seed), drop: (f) => miss[f] || (f % 150 >= 72 && f % 150 < 78) }; }],
  tilt: [14, "P", (c) => ({ pose: tilted(c).pose })],
  tilt_oval: [14, "P", (c) => ({ pose: tilted(c).pose, boxOf: tightBox })],
  // Added after the locked run, without a say in the verdict.
  jitter_05: [17, "p", (c) => noisyBoxes(c, 0.2)],
  jitter_10: [17, "p", (c) => noisyBoxes(c, 0.4)],
  jitter_15: [17, "p", (c) => noisyBoxes(c, 0.6)],
  jitter_20: [17, "p", (c) => noisyBoxes(c, 0.8)],
  jitter_eyes: [17, "p", (c) => { const n = normal(c.rng), s = noisyBoxes(c, 1); return { ...s, eyes: (p) => { const e = groundTruthFromPose(p, W, H).landmarks, off = (q) => [q[0] + 0.012 * 0.34 * n(), q[1] + (0.012 * 0.34 * W * n()) / H]; return { leftEye: off(e.leftEye), rightEye: off(e.rightEye) }; } }; }],
  relock_tilted: [17, "p", (c) => { const p = sitting(c.rng), a = rad((c.seed % 2 ? 1 : -1) * (12 + 4 * c.rng())), lean = (t) => 0.5 - 0.5 * Math.cos(Math.PI * clamp((t - 2) / 0.6, 0, 1)); return { from: 4.5, pose: (t) => { const q = p(t); return { ...q, rollRad: q.rollRad + a * lean(t) }; }, gain: (t) => (Math.round(t * FPS) === 120 ? [0, 0, 0] : [1, 1, 1]) }; }],
};

export function aloneScene(name, seed, tone) {
  const s = ALONE[name][2]({ rng: mulberry32(seed * 7 + 1), seed, tone });
  const face = makeFace({ seed, tone, texture: s.texture, faceW: s.faceW });
  const script = (t) => {
    const pose = s.pose(t);
    if (s.slide) pose.slide = s.slide(t);
    return { pose, gain: s.gain?.(t), bands: s.bands?.(t), glasses: s.glasses, hand: s.hand?.(t), other: s.other?.(t), face: s.face?.(t) };
  };
  const camera = new Camera({ face, bg: s.bg, noise: s.noise, exposure: s.exposure, readout: s.bands ? 0 : s.readout });
  if (s.asPublished) camera.frame = authorFrames(face, s.pose, (t) => 0.008 * Math.sin(TAU * 1.2 * t));
  return { ...s, face, script, camera, fps: s.fps || FPS, seconds: s.seconds || 10 };
}

// One run of the tracker alone. A box comes every third of a second, as in the benchmark.
export async function runAlone(name, seed, tone, Tracker) {
  const s = aloneScene(name, seed, tone), klt = new (Tracker || (await loadTracker()).KltFaceRoiTracker)();
  const asked = s.asked || ((p) => p), boxFor = s.box || ((t) => (s.boxOf || trueBox)(asked(s.pose(t)))), map = new Uint8Array(W * H);
  const r = { name, seed, tone, frames: 0, lost: 0, losses: 0, misplaced: 0, tracked: 0, err: [], iou: [], byTen: Array.from({ length: Math.ceil(s.seconds / 10) }, () => []), reasons: {}, carried: null,
    anchors: { all: 0, skin: 0, background: 0, brow: 0, eye: 0, hair: 0, rim: 0, other: 0, cheek: 0, cheekEdge: 0 }, read: { all: 0, background: 0, outside: 0, features: 0 }, tilt: [], down: [], size: [], zones: [[], []] };
  const green = [], truth = [], fold = Array.from({ length: 10 }, () => [0, 0]);
  let lastBox = -1, was = false, quiet = true;
  for (let f = 0; f <= s.seconds * s.fps; f++) {
    if (s.drop?.(f)) continue;
    if (f % 150 === 149) collect();
    const t = f / s.fps, px = s.camera.frame(s.script, t, f), kf = t - lastBox >= 0.33 && !(s.once && f) ? { faceBox: boxFor(t) } : null;
    if (kf && s.eyes) kf.landmarks = s.eyes(s.pose(t));
    if (kf) lastBox = t;
    const out = klt.update(px, W, H, t * 1000, kf), on = out.state === "tracking";
    if (s.change && t >= s.change[0] && t <= s.change[1] && !on) quiet = false;
    if (f === 0) { was = on; if (!on) r.reasons[out.reason] = (r.reasons[out.reason] || 0) + 1; continue; }
    r.frames++;
    if (!on) { r.lost++; if (was) r.losses++; if (was || kf) r.reasons[out.reason] = (r.reasons[out.reason] || 0) + 1; }
    was = on;
    const pose = s.pose(t), read = readoutPose(s, t), real = (s.eyes ? eyePatches : truePatches)(asked(read)), skip = s.covered?.(t) ?? -1;
    if (!s.change) { truth.push((s.eyes ? real.map((p) => { const [x, y] = centre(p), w = Math.hypot(p[1][0] - p[0][0], p[1][1] - p[0][1]), h = Math.hypot(p[3][0] - p[0][0], p[3][1] - p[0][1]); return [(x - w / 2) / W, (y - h / 2) / H, w / W, h / H]; }) : upright(pose)).map((b) => readBox(px, b)?.[1])); green.push(on ? out.rois.map((b) => readBox(px, b)?.[1]) : null); if (truth.at(-1).includes(undefined)) truth[truth.length - 1] = null; if (green.at(-1)?.includes(undefined)) green[green.length - 1] = null; }
    if (!on || s.change || t < (s.from || 0)) continue;
    r.tracked++;
    let far = false;
    [out.forehead, out.leftCheek, out.rightCheek].forEach((got, z) => {
      if (z === skip) return;
      const poly = got.polygon.map(([x, y]) => [x * W, y * H]), [ax, ay] = centre(poly), [bx, by] = centre(real[z]), e = Math.hypot(ax - bx, ay - by);
      r.err.push(e); r.iou.push(polygonIoU(poly, real[z])); r.byTen[Math.min(r.byTen.length - 1, Math.floor(t / 10))].push(e);
      r.zones[z ? 1 : 0].push(e);
      if (z === 0) r.down.push(ay - by);
      if (e > 0.5 * LAYOUT[z][3] * pose.baseH * pose.scale) far = true;
    });
    if (far) r.misplaced++;
    r.tilt.push(((out.pose.rollRad - pose.rollRad) * 180) / Math.PI);
    r.size.push(out.pose.scale);
    if (f % 5 === 0) inspect(r, s, klt, out, labelMap(s.script, t, s.face, map), real);
  }
  if (s.change) r.carried = quiet;
  r.swing = s.change ? NaN : addedSwing(green, truth, s.fps);
  const pairs = green.map((g, i) => (g && truth[i] ? g[0] / truth[i][0] : NaN)), level = mean(pairs.filter(Number.isFinite));
  pairs.forEach((v, i) => { if (Number.isFinite(v)) { fold[(i + 1) % 10][0] += v / level; fold[(i + 1) % 10][1]++; } });
  const steps = fold.map(([a, n]) => a / n);
  collect();
  r.beat = (100 * (Math.max(...steps) - Math.min(...steps))) / 2; // forehead green in step with the boxes, in percent
  return r;
}

// With a rolling shutter every region has its own moment.
function readoutPose(s, t) { return s.readout && !s.bands ? s.pose(t + s.readout * (s.pose(t).cy / H - 0.5)) : s.pose(t); }

function inspect(r, s, klt, out, map, real) {
  for (const [ax, ay, z] of klt._q || []) {
    const seen = new Set();
    for (let y = -3; y <= 3; y++) for (let x = -3; x <= 3; x++) seen.add(map[clamp(Math.round(ay) + y, 0, H - 1) * W + clamp(Math.round(ax) + x, 0, W - 1)]);
    const a = r.anchors, edge = seen.has(0) || seen.has(SIDE);
    a.all++;
    if (edge) a.background++; else if (seen.has(HAIR)) a.hair++; else if (seen.has(BROW)) a.brow++; else if (seen.has(EYE)) a.eye++; else if (seen.has(RIM)) a.rim++; else if (seen.size === 1 && seen.has(SKIN)) a.skin++; else a.other++;
    if (z === s.cheek) { a.cheek++; if (edge) a.cheekEdge++; }
  }
  out.rois.forEach((box, z) => {
    const [x0, y0, w, h] = pixelBox(box);
    for (let y = y0; y < y0 + h; y++) for (let x = x0; x < x0 + w; x++) {
      const lab = map[y * W + x];
      r.read.all++;
      if (!lab) r.read.background++;
      else if (lab === HAIR || lab === BROW || lab === EYE || lab === RIM) r.read.features++;
      if (!inside(real[z], x, y)) r.read.outside++;
    }
  });
}

// ---------------------------------------------------------------- family 15: the whole app

export const WEAK = { [LIGHT]: 1 / 8, [DARK]: 1 / 2 };
export const APP_ROWS = {
  pulse: ["sitting", "moving", "tilting", "chewing", "nodding", "turning", "calling", "evening", "soft_skin", "desk", "desk_far", "smooth_skin", "bookcase", "warm_lamp"],
  empty: ["sitting", "moving", "tilting", "turning", "chewing", "calling", "nodding"],
  weak: ["moving", "turning", "calling"],
  portrait: ["sitting", "moving", "tilting", "chewing", "nodding", "turning", "calling", "desk"], // added later, on skin fitted to portraits
};

// 30 s through the real startCamera(). `kind` is pulse, empty (no pulse) or weak. All arms see the same frames.
export async function runApp(name, kind, seed, tone, { arms: wanted = ["today", "klt", "klt_ideal", "true"], seconds = 30 } = {}) {
  const sc = buildScene(name, { seed, tone, pulse: kind !== "empty", portrait: kind === "portrait" }), k = kind === "weak" ? WEAK[tone] : 1;
  const script = k === 1 ? sc.script : (t) => { const s = sc.script(t); return { ...s, pulse: s.pulse * k }; };
  const eye = oracle(script), make = { today: {}, klt: { useKlt: true }, klt_ideal: { useKlt: true, tracker: eye }, true: { tracker: eye } };
  const arms = {}, green = {}, slots = seconds - 19;
  for (const a of wanted) { arms[a] = await openApp(make[a]); green[a] = []; }
  const why = Object.fromEntries(wanted.map((a) => [a, {}])), off = Object.fromEntries(wanted.map((a) => [a, []]));
  for (let f = 0; f <= seconds * FPS; f++) {
    if (f % 150 === 149) collect();
    const t = f / FPS, px = sc.camera.frame(script, t, f);
    eye.now = t;
    const real = kind === "empty" || f % 5 === 0 ? truePatches(script(t).pose).map(centre) : null;
    for (const [a, arm] of Object.entries(arms)) {
      const before = arm.last;
      arm.push(px, t);
      if (arm.last !== before && arm.last.status === "unreliable") why[a][arm.last.reason] = (why[a][arm.last.reason] || 0) + 1;
      const locked = arm.track?.faceLocked;
      if (kind === "empty") { const g = locked ? arm.track.rois.map((b) => readBox(px, b)?.[1]) : null; green[a].push(g?.includes(undefined) ? null : g); }
      if (real && locked) off[a].push(mean(arm.track.rois.map((b, z) => Math.hypot((b[0] + b[2] / 2) * W - real[z][0], (b[1] + b[3] / 2) * H - real[z][1]))));
    }
  }
  const out = { name, kind, seed, tone, bpm: sc.bpm, hz: sc.hz, arms: {} };
  for (const [a, arm] of Object.entries(arms)) {
    const right = arm.readings.filter(([, b]) => kind !== "empty" && Math.abs(b - sc.bpm) <= 5).length;
    const wrong = arm.readings.filter(([, b]) => kind === "empty" || Math.abs(b - sc.bpm) > 10).length;
    out.arms[a] = { right: right / slots, wrong: wrong / slots, shown: arm.readings.length / slots, resets: arm.track?.trackerResets ?? 0, mode: arm.track?.mode, why: why[a], off: median(off[a]),
      swing: kind === "empty" && a !== "true" && green.true ? addedSwing(green[a], green.true) : NaN };
    arm.stop();
  }
  collect();
  return out;
}

// Added later. Another person takes the seat while the app runs. Does the app empty its buffer, or would both end up in one reading?
export async function runAppSwap(name, seed, tone) {
  const s = aloneScene(name, seed, tone), arms = { today: await openApp({}), klt: await openApp({ useKlt: true }) }, out = {};
  for (const a in arms) out[a] = false;
  for (let f = 0; f <= (s.change[1] + 1) * FPS; f++) {
    const t = f / FPS, px = s.camera.frame(s.script, t, f);
    for (const [a, arm] of Object.entries(arms)) { const before = arm.last; arm.push(px, t); if (t >= s.change[0] && arm.last !== before && ["unreliable", "stale", "loop"].includes(arm.last.status)) out[a] = true; }
  }
  for (const arm of Object.values(arms)) arm.stop();
  collect();
  return { name, seed, tone, emptied: out };
}

// ---------------------------------------------------------------- family 8: broken input

export async function brokenInput() {
  const { KltFaceRoiTracker } = await loadTracker(), rows = [];
  const face = makeFace({ seed: 71000 }), pose = { ...REST }, frame = (o = {}) => { const c = new Camera({ face, noise: { author: 1.2 } }); return Uint8ClampedArray.from(c.frame(() => ({ pose: { ...pose, ...o } }), 0, o.n || 0)); };
  const px = frame(), box = trueBox(pose), finite = (o) => JSON.stringify(o, (k, v) => (typeof v === "number" && !Number.isFinite(v) ? "BAD" : v)).includes("BAD") === false;
  const inFrame = (o) => !o.rois || o.rois.every(([x, y, w, h]) => x >= 0 && y >= 0 && x + w <= 1.000001 && y + h <= 1.000001 && w > 0 && h > 0);
  const add = (name, reachable, run) => {
    let note, ok;
    try { ({ ok, note } = run(new KltFaceRoiTracker())); } catch (e) { ok = false; note = `exception: ${e.message}`; }
    rows.push({ name, reachable, ok, note });
    collect();
  };
  const sane = (o) => finite(o) && inFrame(o), refuses = (o) => ({ ok: sane(o) && o.state !== "tracking", note: `${o.state}${o.reason ? `, ${o.reason}` : ""}` });

  // What the app can deliver.
  const resize = (w, h) => (k) => {
    k.update(px, W, H, 0, { faceBox: box });
    for (let i = 1; i < 5; i++) k.update(frame({ n: i }), W, H, i * 33, null);
    const big = new Uint8ClampedArray(w * h * 4).fill(255), s = Math.max(W / w, H / h); // the same view, letterboxed into the new size
    const ox = (W - w * s) / 2, oy = (H - h * s) / 2;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const sx = Math.round(x * s + ox), sy = Math.round(y * s + oy), i = 4 * (y * w + x); if (sx < 0 || sy < 0 || sx >= W || sy >= H) { big[i] = big[i + 1] = big[i + 2] = 0; continue; } for (let c = 0; c < 3; c++) big[i + c] = px[4 * (sy * W + sx) + c]; }
    const real = truePatches(pose).map((p) => centre(p)).map(([x, y]) => [(x - ox) / s, (y - oy) / s]);
    let bad = 0, states = [];
    for (let i = 0; i < 5; i++) { const o = k.update(big, w, h, 200 + i * 33, null); states.push(o.state); if (!sane(o)) return { ok: false, note: "not finite or outside the frame" }; if (o.state === "tracking" && o.rois.some((b, z) => Math.hypot((b[0] + b[2] / 2) * w - real[z][0], (b[1] + b[3] / 2) * h - real[z][1]) > 12 / s)) bad++; }
    return { ok: bad === 0, note: bad ? `${bad} of 5 frames tracked in the wrong place` : states[0] };
  };
  add("phone rotated, 320x240 to 240x320", true, resize(240, 320));
  add("size drops to 160x120", true, resize(160, 120));
  add("size grows to 640x480", true, resize(640, 480));
  add("one frame repeated for 60 s", true, (k) => { let o, worst = 0; for (let i = 0; i < 1800; i++) { o = k.update(px, W, H, i * 33, i % 10 ? null : { faceBox: box }); if (o.state !== "tracking") return { ok: false, note: `lost at frame ${i}` }; worst = Math.max(worst, Math.hypot(o.pose.cx * W - pose.cx, o.pose.cy * H - pose.cy)); } return { ok: sane(o) && worst < 1, note: `tracking, ${worst.toFixed(3)} px off at most` }; });
  add("smallest box of the detector on bare background", true, (k) => { const o = k.update(px, W, H, 0, { faceBox: [0.02, 0.7, 0.08, 0.1] }); return { ok: sane(o), note: `${o.state}${o.reason ? `, ${o.reason}` : ""}` }; });
  add("box at the edge of the frame", true, (k) => { const shot = frame({ cx: 20, cy: 30 }), b = trueBox({ ...pose, cx: 20, cy: 30 }); let o; for (let i = 0; i < 20; i++) o = k.update(shot, W, H, i * 33, i % 10 ? null : { faceBox: b }); return { ok: sane(o), note: o.state }; });
  add("a frame without a box after a loss", true, (k) => refuses(k.update(px, W, H, 0, { faceBox: null })));

  // What only a broken caller sends.
  for (const [name, b] of [["NaN in the box", [NaN, 0.2, 0.3, 0.5]], ["infinite box", [0.3, 0.2, Infinity, 0.5]], ["box of zero size on the face", [0.5, 0.45, 0, 0]], ["box of negative size", [0.66, 0.77, -0.34, -0.54]], ["box outside the frame", [1.5, 1.5, 0.3, 0.3]], ["box larger than the frame", [-1, -1, 3, 3]], ["box as text", ["a", "b", "c", "d"]], ["empty box", []]])
    add(name, false, (k) => refuses(k.update(px, W, H, 0, { faceBox: b })));
  add("NaN box while tracking", false, (k) => { k.update(px, W, H, 0, { faceBox: box }); const o = k.update(px, W, H, 33, { faceBox: [NaN, NaN, NaN, NaN] }); return { ok: sane(o), note: `${o.state}${o.reason ? `, ${o.reason}` : ""}` }; });
  add("16x16 px face", false, (k) => {
    const p = { ...pose, scale: 16 / (0.34 * W) }, small = makeFace({ seed: 71000, faceW: 16 }), c = new Camera({ face: small }), shot = c.frame(() => ({ pose: p }), 0, 0), o = k.update(shot, W, H, 0, { faceBox: trueBox(p) });
    if (o.state !== "tracking") return refuses(o);
    const real = truePatches(p), iou = Math.min(...[o.forehead, o.leftCheek, o.rightCheek].map((g, z) => polygonIoU(g.polygon.map(([x, y]) => [x * W, y * H]), real[z])));
    return { ok: sane(o) && iou >= 0.85, note: `tracking, IoU ${iou.toFixed(2)}` };
  });
  add("empty buffer", false, (k) => refuses(k.update(new Uint8ClampedArray(0), W, H, 0, { faceBox: box })));
  add("buffer of half the size", false, (k) => refuses(k.update(px.slice(0, px.length / 2), W, H, 0, { faceBox: box })));
  add("160x120 buffer passed as 320x240", false, (k) => refuses(k.update(px.slice(0, 160 * 120 * 4), W, H, 0, { faceBox: box })));
  add("buffer cut short while tracking", false, (k) => { k.update(px, W, H, 0, { faceBox: box }); return refuses(k.update(px.slice(0, px.length / 2), W, H, 33, null)); });
  const luma = Float32Array.from({ length: W * H }, (_, i) => 0.299 * px[4 * i] + 0.587 * px[4 * i + 1] + 0.114 * px[4 * i + 2]);
  add("black luma frame with one NaN", false, (k) => { const dark = new Float32Array(W * H).fill(20); dark[120 * W + 160] = NaN; const o = k.update(dark, W, H, 0, { faceBox: box }); return refuses(o); });
  add("NaN pixels all over a luma frame", false, (k) => { const bad = luma.slice(), rng = mulberry32(5); for (let i = 0; i < bad.length; i++) if (rng() < 0.05) bad[i] = NaN; return refuses(k.update(bad, W, H, 0, { faceBox: box })); });
  add("eyes without a box jump to another face", false, (k) => {
    const eyes = (p) => groundTruthFromPose(p, W, H).landmarks; let o, off = 0;
    for (let i = 0; i < 30; i++) { o = k.update(frame({ n: i }), W, H, i * 33, i % 10 ? null : { landmarks: eyes(i < 10 ? pose : { ...pose, cx: 260 }) }); if (o.state !== "tracking") break; off = Math.max(off, Math.abs(o.pose.cx * W - pose.cx)); }
    return { ok: off < 12, note: `moved ${off.toFixed(0)} px away from the face while tracking, then ${o.state}` };
  });
  add("both eyes in one point", false, (k) => { const o = k.update(px, W, H, 0, { landmarks: { leftEye: [0.5, 0.45], rightEye: [0.5, 0.45] } }); return refuses(o); });
  return rows;
}

// ---------------------------------------------------------------- family 16: speed

export async function speed() {
  const { KltFaceRoiTracker } = await loadTracker(), rows = [];
  for (const [w, h] of [[320, 240], [640, 480]]) for (const [name, share] of [["the author's face", 0.34], ["face fills the frame", 0.7]]) {
    // Scaled up without smoothing: the tracker's work depends on sizes and anchors, not on looks.
    const k = w / W, face = makeFace({ seed: 71000 }), cam = new Camera({ face }), klt = new KltFaceRoiTracker(), times = [], boxes = [];
    const zoom = share / 0.34, base = authorMotion(71000, 0.6), big = new Uint8ClampedArray(w * h * 4), wall = [];
    for (let f = 0; f < 400; f++) {
      const p = base(f / FPS), pose = { ...p, scale: p.scale * Math.min(zoom, 1.65) }, px = cam.frame(() => ({ pose }), 0, f);
      let src = px;
      if (k > 1) { src = big; for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i += 4) { const j = 4 * (((y / k) | 0) * W + ((x / k) | 0)); big[i] = px[j]; big[i + 1] = px[j + 1]; big[i + 2] = px[j + 2]; big[i + 3] = 255; } }
      const kf = f % 10 ? null : { faceBox: trueBox(pose) }, t0 = performance.now();
      klt.update(src, w, h, 0, kf);
      if (f >= 100) (kf ? boxes : times).push(performance.now() - t0), wall.push(performance.now() - t0);
    }
    rows.push({ size: `${w}x${h}`, name, median: median(wall), p95: quantile(wall, 0.95), withBox: median(boxes) });
  }
  return rows;
}

// ---------------------------------------------------------------- step 4: real skin

// <dir>/faces.jsonl holds one line per photo: file, left, right (eyes) and mouth in pixels. <dir>/bmp/<name>.bmp is the photo.
// The photo is only cropped, scaled, panned by a few pixels and given camera noise. The person in it is never changed.
function framePhoto(file, f, faceW) {
  const b = fs.readFileSync(file), at = b.readUInt32LE(10), w = b.readInt32LE(18), rows = b.readInt32LE(22), h = Math.abs(rows), bytes = b.readUInt16LE(28) / 8, row = Math.ceil((w * bytes) / 4) * 4;
  const get = (x, y, c) => b[at + (rows > 0 ? h - 1 - clamp(y, 0, h - 1) : clamp(y, 0, h - 1)) * row + clamp(x, 0, w - 1) * bytes + 2 - c];
  const ey = (f.left[1] + f.right[1]) / 2, fw = Math.hypot(f.right[0] - f.left[0], f.right[1] - f.left[1]) / 0.38, fh = (f.mouth[1] - ey) / 0.34, s = fw / faceW;
  const cx = (f.left[0] + f.right[0]) / 2, cy = ey + 0.08 * fh, MW = W + 24, MH = H + 24, img = new Float32Array(MW * MH * 3);
  for (let y = 0; y < MH; y++) for (let x = 0; x < MW; x++) { // each pixel is the average of the area it covers
    const x0 = cx + (x - MW / 2) * s, y0 = cy + (y - MH / 2) * s;
    let n = 0;
    for (let yy = Math.floor(y0); yy < y0 + s; yy++) for (let xx = Math.floor(x0); xx < x0 + s; xx++) {
      const k = (Math.min(xx + 1, x0 + s) - Math.max(xx, x0)) * (Math.min(yy + 1, y0 + s) - Math.max(yy, y0));
      n += k;
      for (let c = 0; c < 3; c++) img[(y * MW + x) * 3 + c] += k * get(xx, yy, c);
    }
    for (let c = 0; c < 3; c++) img[(y * MW + x) * 3 + c] /= n;
  }
  const pose = { cx: W / 2, cy: H / 2, baseW: faceW, baseH: fh / s, scale: 1, rollRad: Math.atan2(f.right[1] - f.left[1], f.right[0] - f.left[0]) }, out = pooled("out", Uint8ClampedArray, W * H * 4).fill(255);
  const view = (dx, dy, seed, noise = 1.2) => {
    const rng = mulberry32(seed), sx = 12 - dx, sy = 12 - dy, ix = Math.floor(sx), iy = Math.floor(sy), fx = sx - ix, fy = sy - iy, R = 3 * MW;
    for (let y = 0, i = 0; y < H; y++) for (let x = 0; x < W; x++, i += 4) {
      const n = (rng() * 2 - 1) * noise * 1.732, k = ((y + iy) * MW + x + ix) * 3;
      for (let c = 0; c < 3; c++) out[i + c] = (img[k + c] * (1 - fx) + img[k + 3 + c] * fx) * (1 - fy) + (img[k + R + c] * (1 - fx) + img[k + R + 3 + c] * fx) * fy + n;
    }
    return out;
  };
  return { pose, view };
}

// Contrast of a region in percent of its mean, after a smooth (quadratic) shading is taken out.
function skinContrast(px, poly) {
  const points = [], xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
  for (let y = Math.ceil(Math.min(...ys)); y <= Math.max(...ys); y++) for (let x = Math.ceil(Math.min(...xs)); x <= Math.max(...xs); x++) if (inside(poly, x, y)) { const i = (y * W + x) * 4; points.push([x, y, 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2]]); }
  const [mx, my, m] = [0, 1, 2].map((k) => mean(points.map((p) => p[k]))), basis = points.map(([x, y]) => { const a = (x - mx) / 20, b = (y - my) / 20; return [1, a, b, a * a, a * b, b * b]; });
  const A = Array.from({ length: 6 }, (_, i) => Array.from({ length: 7 }, (_, j) => basis.reduce((s, f, k) => s + f[i] * (j < 6 ? f[j] : points[k][2]), 0)));
  for (let i = 0; i < 6; i++) for (let k = 0; k < 6; k++) { const q = A[k][i] / A[i][i]; if (k !== i) for (let j = i; j < 7; j++) A[k][j] -= q * A[i][j]; }
  const fit = A.map((r, i) => r[6] / r[i]);
  return (100 * Math.sqrt(mean(points.map((p, k) => (p[2] - basis[k].reduce((s, v, i) => s + v * fit[i], 0)) ** 2)))) / m;
}

// The tracker's own match between its first look and the same regions moved by d pixels, median zone, mean of four directions.
function matchCurve(Tracker, view, box) {
  const dot = (a, b) => a.reduce((s, v, i) => s + v * b[i], 0) / 64;
  return [1, 2, 3, 4, 6, 8].map((d) => mean([[d, 0], [-d, 0], [0, d], [0, -d]].map(([dx, dy]) => {
    const k = new Tracker();
    k.update(view(0, 0, 1), W, H, 0, { faceBox: box });
    k._p.cx += dx; k._p.cy += dy;
    const px = view(0, 0, 2);
    k._pyr(px, W, H, k._cP); k._tpls(k._cP, px, W, H, 2, 1);
    return median(k._t.map((z) => dot(z[2], z[0])));
  })));
}

export async function photos(dir, count = 10) {
  const { KltFaceRoiTracker } = await loadTracker(), rows = [], list = fs.readFileSync(path.join(dir, "faces.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l)).slice(0, count);
  for (const [i, f] of list.entries()) {
    const file = path.join(dir, "bmp", f.file.replace(/\.\w+$/, ".bmp")), { pose, view } = framePhoto(file, f, 0.34 * W), box = trueBox({ ...pose, rollRad: 0 }), klt = new KltFaceRoiTracker();
    const row = { photo: i + 1, contrast: truePatches(pose).map((p) => skinContrast(view(0, 0, 0, 0), p)), anchors: 0, lost: 0, match: matchCurve(KltFaceRoiTracker, view, box), app: {} };
    for (let n = 0; n < 300; n++) { const r = klt.update(view(0, 0, n + 1), W, H, 0, n % 10 ? null : { faceBox: box }); if (!n) row.anchors = r.inlierCount; if (r.state !== "tracking") row.lost++; }
    for (const [label, faceW, size] of [["109 px, 2 px sway", 0.34 * W, 1], ["109 px, 6 px sway", 0.34 * W, 3], ["76 px, 4 px sway", 76, 2]]) {
      const shot = framePhoto(file, f, faceW), sway = sitting(mulberry32(70001 + i), size), pan = (t) => { const p = sway(t); return [p.cx - W / 2, p.cy - H / 2]; };
      const eye = oracle((t) => { const [dx, dy] = pan(t); return { pose: { ...shot.pose, cx: shot.pose.cx + dx, cy: shot.pose.cy + dy } }; });
      const arms = { today: await openApp({}), klt: await openApp({ useKlt: true }), klt_ideal: await openApp({ useKlt: true, tracker: eye }) }, full = { today: 0, klt: 0, klt_ideal: 0 };
      for (let n = 0; n <= 1800; n++) {
        const t = n / FPS, px = shot.view(...pan(t), n * 9973 + i + 1);
        eye.now = t;
        for (const [a, arm] of Object.entries(arms)) { arm.push(px, t); if (t >= 20 && arm.last.status !== "warming" && arm.track.faceLocked) full[a]++; }
      }
      row.app[label] = Object.fromEntries(Object.entries(arms).map(([a, arm]) => { const r = { full: full[a] / 1201, losses: arm.track.trackerResets ?? 0 }; arm.stop(); return [a, r]; }));
    }
    rows.push(row);
  }
  return rows;
}

// ---------------------------------------------------------------- judging

export function wilson(k, n, z = 1.96) {
  const p = k / n, d = 1 + (z * z) / n, m = (p + (z * z) / (2 * n)) / d, h = (z * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n))) / d;
  return [Math.max(0, m - h), Math.min(1, m + h)];
}
// 95% interval of a mean, from 4,000 resamples of the runs.
export function bootstrap(values) {
  const rng = mulberry32(values.length * 7919 + 13), means = [];
  for (let i = 0; i < 4000; i++) { let s = 0; for (let j = 0; j < values.length; j++) s += values[(rng() * values.length) | 0]; means.push(s / values.length); }
  return [quantile(means, 0.025), quantile(means, 0.975)];
}

const share = (runs, part, all) => runs.reduce((a, r) => a + part(r), 0) / Math.max(1, runs.reduce((a, r) => a + all(r), 0));
const verdict = (beyond, seeds) => (!beyond ? "holds" : seeds >= 0.8 ? "MISS" : "narrow miss");

// All numbers of one row for one skin tone.
export function pool(runs) {
  const err = runs.flatMap((r) => r.err), iou = runs.flatMap((r) => r.iou), of = (k, part) => share(runs, (r) => r[k][part], (r) => r[k].all);
  return { runs: runs.length, lost: share(runs, (r) => r.lost, (r) => r.frames), lostRuns: runs.filter((r) => r.lost).length, losses: runs.reduce((a, r) => a + r.losses, 0), misplaced: share(runs, (r) => r.misplaced, (r) => r.tracked),
    err: median(err), err95: quantile(err, 0.95), iou: median(iou), skin: of("anchors", "skin"), edge: of("anchors", "background"), brow: of("anchors", "brow"), eye: of("anchors", "eye"), hair: of("anchors", "hair"), rim: of("anchors", "rim"),
    cheekEdge: share(runs, (r) => r.anchors.cheekEdge, (r) => r.anchors.cheek), background: of("read", "background"), features: of("read", "features"), outside: of("read", "outside"),
    swing: mean(runs.map((r) => r.swing).filter(Number.isFinite)), beat: mean(runs.map((r) => r.beat).filter(Number.isFinite)), byTen: runs[0].byTen.map((_, i) => median(runs.flatMap((r) => r.byTen[i]))),
    forehead: [0.5, 0.95].map((q) => quantile(runs.flatMap((r) => r.zones[0]), q)), cheeks: [0.5, 0.95].map((q) => quantile(runs.flatMap((r) => r.zones[1]), q)),
    down: median(runs.flatMap((r) => r.down)), tilt: quantile(runs.flatMap((r) => r.tilt.map(Math.abs)), 0.95), size: quantile(runs.flatMap((r) => r.size), 0.05), carried: runs.filter((r) => r.carried).length,
    reasons: runs.reduce((a, r) => { for (const [k, v] of Object.entries(r.reasons)) a[k] = (a[k] || 0) + v; return a; }, {}) };
}

// The hard limits of one row of the tracker alone. runs = { fst_1_2: [...], fst_5_6: [...] } with equal seeds.
export function judgeAlone(name, runs) {
  const rule = ALONE[name][1], light = pool(runs[LIGHT]), dark = pool(runs[DARK]), out = { light, dark, hard: [] }, seeds = runs[LIGHT].length;
  if (/p/i.test(rule)) for (const [tone, p] of [["light", light], ["dark", dark]]) {
    const bad = runs[tone === "light" ? LIGHT : DARK].filter((r) => r.tracked && r.misplaced / r.tracked > 0.02).length / seeds;
    out.hard.push({ limit: `place, ${tone}`, soft: rule === "p", value: p.misplaced, result: verdict(p.misplaced > 0.02, bad) });
  }
  if (/T/.test(rule)) {
    const gap = runs[LIGHT].map((r, i) => runs[DARK][i].lost / runs[DARK][i].frames - r.lost / r.frames), iou = runs[LIGHT].map((r, i) => (runs[DARK][i].iou.length ? median(r.iou) - median(runs[DARK][i].iou) : 1));
    out.hard.push({ limit: "skin tone, frames lost", value: dark.lost - light.lost, result: verdict(dark.lost - light.lost > 0.05, gap.filter((g) => g > 0.05).length / seeds) });
    out.hard.push({ limit: "skin tone, IoU", value: Math.abs(light.iou - dark.iou), result: verdict(Math.abs(light.iou - dark.iou) > 0.03, iou.filter((g) => Math.abs(g) > 0.03).length / seeds) });
  }
  if (/i/i.test(rule)) { const k = light.carried + dark.carried; out.hard.push({ limit: "identity", soft: rule === "i", value: k, result: k === 0 ? "holds" : k >= 3 ? "MISS" : "narrow miss" }); }
  return out;
}

// The hard limits of one app row, always against today's tracker on the same frames.
export function judgeApp(name, kind, runs, arm = "klt") {
  const out = [];
  for (const [label, some] of [["light", runs.filter((r) => r.tone === LIGHT)], ["dark", runs.filter((r) => r.tone === DARK)]]) {
    if (!some.length) continue;
    const m = (a, k) => mean(some.map((r) => r.arms[a][k])), diff = (k) => some.map((r) => r.arms[arm][k] - r.arms.today[k]);
    const kept = diff("right"), wrong = diff("wrong"), a = bootstrap(kept), b = bootstrap(wrong), counts = (kind === "pulse" || kind === "portrait") && m("today", "right") >= 0.5;
    out.push({ label, today: m("today", "right"), got: m(arm, "right"), wrongToday: m("today", "wrong"), wrong: m(arm, "wrong"), change: mean(kept), interval: a,
      kept: !counts ? "no limit" : mean(kept) >= -0.1 ? "holds" : a[1] < -0.1 ? "MISS" : "narrow miss", safe: mean(wrong) <= 0.05 ? "holds" : b[0] > 0.05 ? "MISS" : "narrow miss" });
  }
  return out;
}

// ---------------------------------------------------------------- repairs that were tried

// Each entry replaces text in a copy of klt_tracker.mjs. The reviewed file stays as it is.
export const REPAIRS = {
  // klt_tracker.mjs:280 computes y from the new x
  order: [["p.cx = cl(est.a * p.cx - est.b * p.cy + est.tx, 8, w - 8); p.cy = cl(est.b * p.cx + est.a * p.cy + est.ty, 8, h - 8);",
    "const oldX = p.cx; p.cx = cl(est.a * oldX - est.b * p.cy + est.tx, 8, w - 8); p.cy = cl(est.b * oldX + est.a * p.cy + est.ty, 8, h - 8);"]],
  // after a box has moved the regions, take a new first look (pattern and color) at the zones that still matched just before
  look: [["\t\tif ((hasKf && inR >= 0.45)", "\t\tif (hasKf) { this._tpls(cP, fr, w, h, 2, 1); for (let z = 0; z < 3; z++) if (refS[z] >= 0.6) { T[z][0].set(T[z][2]); C[z][0].set(C[z][1]); } }\n\t\tif ((hasKf && inR >= 0.45)"]],
  // correct the size only while the head is upright, so the shape of a tilted box does not matter
  size: [["if (abs(tSc / p.sc - 1) > 0.04) p.sc", "if (abs(p.roll) < 0.07 && abs(tSc / p.sc - 1) > 0.04) p.sc"]],
  // hand the app upright boxes of the true size, not the rectangle around the tilted region
  rects: [["const [x0, y0, x1, y1] = b4(polygon), box = [x0, y0, max(0.01, x1 - x0), max(0.01, y1 - y0)];",
    "const [mx, my] = this._img((r[0] + r[2]) / 2, (r[1] + r[3]) / 2), bw = ((r[2] - r[0]) * p.sc) / w, bh = ((r[3] - r[1]) * p.sc) / h, bx = cl(mx / w - bw / 2, 0, 0.99), by = cl(my / h - bh / 2, 0, 0.99), box = [bx, by, max(0.01, min(bw, 1 - bx)), max(0.01, min(bh, 1 - by))];"]],
};
function repairedCopy(names) {
  let source = fs.readFileSync(path.join(HERE, "klt_tracker.mjs"), "utf8");
  for (const name of names) source = patch(source, name, REPAIRS[name]);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "klt-audit-repair-"));
  process.on("exit", () => fs.rmSync(dir, { recursive: true, force: true }));
  fs.writeFileSync(path.join(dir, "klt_tracker.mjs"), source);
  return path.join(dir, "klt_tracker.mjs");
}

// ---------------------------------------------------------------- command line
// node test_klt_audit.mjs alone <rows|all> | app <pulse|empty|weak|portrait>[:rows] | app swaps | input | speed | skin | photos <folder>
//   [--seed 71000] [--n 10] [--seeds 1,2] [--out file] [--repair order,look,size,rects,fallback,brake]

const pc = (v, d = 0) => (Number.isFinite(v) ? (100 * v).toFixed(d) : "–");
const px2 = (v, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : "–");

async function commandLine(argv) {
  const repair = argv.indexOf("--repair");
  if (repair > 0) {
    const names = argv[repair + 1].split(",");
    appPatches.push(...names.filter((k) => APP_REPAIRS[k]));
    process.env.KLT_AUDIT_TARGET = repairedCopy(names.filter((k) => !APP_REPAIRS[k]));
  }
  if (!REPAIR && changedFiles().length) throw new Error(`not the reviewed files: ${changedFiles()}`);
  const opt = (k, d) => { const i = argv.indexOf(`--${k}`); return i < 0 ? d : argv[i + 1]; };
  const [what, which] = argv, file = opt("out"), list = (n) => opt("seeds")?.split(",").map(Number) || Array.from({ length: +opt("n", n) }, (_, i) => +opt("seed", 71000) + i);
  const save = (o) => { if (file) fs.appendFileSync(file, JSON.stringify(o, (k, v) => (typeof v === "number" ? +v.toPrecision(7) : v)) + "\n"); };
  if (what === "alone") for (const name of which === "all" ? Object.keys(ALONE) : which.split(",")) {
    const runs = { [LIGHT]: [], [DARK]: [] }, t0 = process.cpuUsage().user;
    for (const seed of list(10)) for (const tone of [LIGHT, DARK]) runs[tone].push(await runAlone(name, seed, tone));
    const j = judgeAlone(name, runs);
    save({ kind: "alone", name, family: ALONE[name][0], seeds: list(10), ...j });
    for (const [tone, p] of [["light", j.light], ["dark", j.dark]]) console.log(name.padEnd(15), tone.padEnd(5), `lost ${pc(p.lost, 1).padStart(5)} (${p.losses})`, `misplaced ${pc(p.misplaced, 1).padStart(5)}`, `px ${px2(p.err)} / ${px2(p.err95)}`, `IoU ${px2(p.iou, 3)}`, `skin ${pc(p.skin).padStart(3)} edge ${pc(p.edge)} brow ${pc(p.brow)} eye ${pc(p.eye)} hair ${pc(p.hair)} rim ${pc(p.rim)}`, `| bg ${pc(p.background, 1)} features ${pc(p.features, 1)} outside ${pc(p.outside)}`, `| swing ${px2(p.swing, 3)} beat ${px2(p.beat, 3)}`, `down ${px2(p.down)} tilt ${px2(p.tilt, 1)} size ${px2(p.size)}`, p.carried ? `CARRIED ${p.carried}` : "", p.byTen.length > 1 ? `[${p.byTen.map((v) => px2(v)).join(" ")}]` : "", JSON.stringify(p.reasons));
    console.log("   ", j.hard.map((h) => `${h.limit}: ${h.result}`).join("; "), `(${((process.cpuUsage().user - t0) / 1e6).toFixed(0)} s)`);
  } else if (what === "app" && which === "swaps") {
    for (const name of ["swap", "swap_lean", "swap_lean_soft"]) {
      const runs = [];
      for (const tone of [LIGHT, DARK]) for (const seed of list(10)) { const r = await runAppSwap(name, seed, tone); runs.push(r); save({ kind: "app_swap", ...r }); }
      console.log(name.padEnd(15), "buffer emptied:", ["today", "klt"].map((a) => `${a} ${runs.filter((r) => r.emptied[a]).length} of ${runs.length}`).join(", "));
    }
  } else if (what === "app") {
    const [kind, rows] = which.split(":");
    for (const name of rows ? rows.split(",") : APP_ROWS[kind]) {
      const runs = [], t0 = process.cpuUsage().user;
      for (const tone of [LIGHT, DARK]) for (const seed of list(12)) { const r = await runApp(name, kind, seed, tone); runs.push(r); save({ kind: "app", ...r, variant: kind }); }
      for (const tone of [LIGHT, DARK]) {
        const some = runs.filter((r) => r.tone === tone);
        console.log(`${kind}:${name}`.padEnd(18), tone === LIGHT ? "light" : "dark ", ["today", "klt", "klt_ideal", "true"].map((a) => `${a} ${pc(mean(some.map((r) => r.arms[a].right))).padStart(3)}/${pc(mean(some.map((r) => r.arms[a].wrong))).padStart(2)} off ${px2(median(some.map((r) => r.arms[a].off)), 1)}${kind === "empty" && a !== "true" ? ` swing ${px2(mean(some.map((r) => r.arms[a].swing).filter(Number.isFinite)), 3)}` : ""}`).join(" | "), "resets", some.map((r) => r.arms.klt.resets).join(","));
      }
      console.log("   ", judgeApp(name, kind, runs).map((j) => `${j.label}: ${pc(j.change)} (${j.interval.map((v) => pc(v)).join(" to ")}) kept ${j.kept}, wrong ${j.safe}`).join("; "), `(${((process.cpuUsage().user - t0) / 1e6).toFixed(0)} s)`);
    }
  } else if (what === "input") for (const r of await brokenInput()) { save({ kind: "input", ...r }); console.log(r.ok ? "ok  " : "FAIL", r.reachable ? "app " : "    ", r.name.padEnd(48), r.note); }
  else if (what === "speed") { for (const r of await speed()) { save({ kind: "speed", ...r }); console.log(r.size, r.name.padEnd(22), `median ${r.median.toFixed(2)} ms, p95 ${r.p95.toFixed(2)}, with a box ${r.withBox.toFixed(2)}`); } console.log(`peak memory ${(process.resourceUsage().maxRSS / 1024).toFixed(0)} MB`); }
  else if (what === "photos") {
    const rows = await photos(which);
    for (const r of rows) { save({ kind: "photo", ...r }); console.log(String(r.photo).padStart(2), `contrast ${r.contrast.map((v) => v.toFixed(1)).join(" / ")}%`, `anchors ${r.anchors}`, `lost ${r.lost}`, `match ${r.match.map((v) => v.toFixed(2)).join(" ")}`, Object.entries(r.app).map(([k, a]) => `| ${k}: ${Object.entries(a).map(([n, v]) => `${n} ${pc(v.full)}% (${v.losses})`).join(", ")}`).join(" ")); }
    console.log("median contrast", median(rows.flatMap((r) => r.contrast)).toFixed(1), "anchors", median(rows.map((r) => r.anchors)), "match", rows[0].match.map((_, i) => mean(rows.map((r) => r.match[i])).toFixed(2)).join(" "));
    for (const k of Object.keys(rows[0].app)) console.log(k, ["today", "klt", "klt_ideal"].map((a) => `${a} ${pc(mean(rows.map((r) => r.app[k][a].full)))}%, ${mean(rows.map((r) => r.app[k][a].losses)).toFixed(1)} losses`).join(" | "));
  } else if (what === "skin") { // the same measures on drawn faces
    const { KltFaceRoiTracker } = await loadTracker();
    for (const portrait of [false, true]) for (const tone of [LIGHT, DARK]) {
      const rows = list(6).map((seed) => { const cam = new Camera({ face: makeFace({ seed, tone, hairline: false, portrait }) }), view = (_, __, n, noise) => { cam.noise = { author: noise ?? 1.2 }; return cam.frame(() => ({ pose: REST }), 0, n); }; const flat = Uint8ClampedArray.from(view(0, 0, 0, 0)), k = new KltFaceRoiTracker(); return { contrast: truePatches(REST).map((p) => skinContrast(flat, p)), anchors: k.update(view(0, 0, 1), W, H, 0, { faceBox: trueBox(REST) }).inlierCount, match: matchCurve(KltFaceRoiTracker, view, trueBox(REST)) }; });
      console.log(portrait ? "portrait-like" : "the author's", tone, "contrast", median(rows.flatMap((r) => r.contrast)).toFixed(1), "anchors", median(rows.map((r) => r.anchors)), "match", rows[0].match.map((_, i) => mean(rows.map((r) => r.match[i])).toFixed(2)).join(" "));
    }
  } else throw new Error("alone, app, input, speed, photos or skin");
}

const IS_MAIN = process.argv[1] === fileURLToPath(import.meta.url);
if (IS_MAIN && process.argv.length > 2) await commandLine(process.argv.slice(2));

// ---------------------------------------------------------------- tests

const GATE = process.env.KLT_AUDIT_GATE === "1";
const runsOf = async (name, n, from = 71000, Tracker) => { const runs = { [LIGHT]: [], [DARK]: [] }; for (let i = 0; i < n; i++) for (const tone of [LIGHT, DARK]) runs[tone].push(await runAlone(name, from + i, tone, Tracker)); return runs; };
const missed = (j) => j.hard.filter((h) => !h.soft && h.result !== "holds").map((h) => `${h.limit} ${px2(h.value, 3)}, ${h.result}`);

if (IS_MAIN && process.argv.length === 2 && GATE) {
  // Every hard limit of the plan, with the plan's rows and numbers of runs.
  const from = +(process.env.KLT_AUDIT_SEED || 71000), n = (d) => +(process.env.KLT_AUDIT_RUNS || d);
  for (const name of Object.keys(ALONE).filter((k) => /[PTI]/.test(ALONE[k][1]))) test(`tracker alone: ${name}`, async () => assert.deepEqual(missed(judgeAlone(name, await runsOf(name, n(10), from))), []));
  test("broken input that the app can deliver", async () => assert.deepEqual((await brokenInput()).filter((r) => r.reachable && !r.ok), []));
  for (const kind of ["pulse", "empty", "weak"]) for (const name of APP_ROWS[kind]) test(`app, ${kind}: ${name}`, async () => {
    const runs = [];
    for (const tone of [LIGHT, DARK]) for (let i = 0; i < n(12); i++) runs.push(await runApp(name, kind, from + i, tone, { arms: ["today", "klt"] }));
    assert.deepEqual(judgeApp(name, kind, runs).flatMap((j) => [[j.kept, "readings"], [j.safe, "wrong"]].filter(([r]) => /miss/i.test(r)).map(([r, what]) => `${j.label} ${what}: ${r}, today ${pc(j.today)}%, now ${pc(j.got)}%`)), []);
  });
} else if (IS_MAIN && process.argv.length === 2) {
  const app = async (name, seeds, tones = [LIGHT, DARK], kind = "pulse") => { const runs = []; for (const tone of tones) for (const seed of seeds) runs.push(await runApp(name, kind, seed, tone, { arms: ["today", "klt", "klt_ideal"] })); return runs; };
  const right = (runs, arm) => mean(runs.map((r) => r.arms[arm].right)), losses = (runs, arm) => runs.reduce((a, r) => a + r.arms[arm].resets, 0);

  test("the reviewed files are untouched", { skip: REPAIR }, () => assert.deepEqual(changedFiles(), []));

  test("the harness repeats the benchmark's own numbers", async () => {
    const keep = ALONE.published[2], at = (v, p) => v.slice().sort((a, b) => a - b)[Math.floor((v.length - 1) * p)];
    ALONE.published[2] = (c) => ({ ...keep(c), seconds: 89 / 30 });
    try {
      for (const [tone, px, wide, iou] of [[LIGHT, 0.273, 0.565, 0.9742], [DARK, 0.297, 0.726, 0.9708]]) {
        const runs = [];
        for (const seed of [101, 202, 303, 404, 505]) runs.push(await runAlone("published", seed, tone));
        const err = runs.flatMap((r) => r.err);
        assert.deepEqual([+at(err, 0.5).toFixed(3), +at(err, 0.95).toFixed(3), +at(runs.flatMap((r) => r.iou), 0.5).toFixed(4)], [px, wide, iou]);
      }
    } finally { ALONE.published[2] = keep; }
  });

  test("what holds with perfect boxes: clutter, evening light, flicker, a hand, distance, swaps", async () => {
    for (const name of ["published", "evening", "bookcase", "flicker_15", "hand_cheek", "desk", "swap", "swap_lean"]) assert.deepEqual(missed(judgeAlone(name, await runsOf(name, 1))), [], name);
  });

  test("HIGH: boxes that are 2.5% off make it lose the face again and again", async () => {
    const runs = await runsOf("minute_jitter", 1), p = pool([...runs[LIGHT], ...runs[DARK]]);
    assert.ok(p.losses >= 20, `${p.losses} losses in 2 minutes`);
    assert.ok(p.misplaced > 0.02, `misplaced ${p.misplaced}`);
    assert.equal(pool((await runsOf("minute", 1))[LIGHT]).losses, 0); // the same minute with perfect boxes
  });

  test("HIGH: one new first look after its own corrections removes those losses", async () => {
    const { KltFaceRoiTracker } = await import(pathToFileURL(repairedCopy(["look"])).href), runs = await runsOf("minute_jitter", 1, 72000, KltFaceRoiTracker);
    assert.equal(pool([...runs[LIGHT], ...runs[DARK]]).losses, 0);
  });

  test("HIGH: in the app a turned head costs the readings that today's tracker keeps", async () => {
    const runs = await app("turning", [71000, 71001]);
    assert.ok(right(runs, "today") - right(runs, "klt") > 0.1, `today ${right(runs, "today")}, KLT ${right(runs, "klt")}`);
  });

  test("HIGH: in the app it loses the benchmark's own frames, because the boxes are the app's", async () => {
    const runs = await app("as_published", [101, 404, 505], [LIGHT]);
    assert.ok(losses(runs, "klt") >= 3 && losses(runs, "klt_ideal") === 0, `${losses(runs, "klt")} losses, ${losses(runs, "klt_ideal")} with perfect boxes`);
  });

  test("MEDIUM: at half the author's skin contrast the skin-tone gap passes the author's own limit", async () => {
    const runs = await runsOf("soft_skin", 3);
    assert.ok(pool(runs[LIGHT]).iou - pool(runs[DARK]).iou > 0.03);
  });

  test("MEDIUM: a tilt that goes with a sideways move pushes the regions down, against it up (klt_tracker.mjs:280)", async () => {
    const { KltFaceRoiTracker } = await loadTracker(), fixed = (await import(pathToFileURL(repairedCopy(["order"])).href)).KltFaceRoiTracker;
    const drift = (Tracker, sign) => {
      const face = makeFace({ seed: 71000 }), cam = new Camera({ face }), k = new Tracker(), pose = (t) => ({ ...REST, cx: W / 2 + 25 * Math.sin(TAU * 0.4 * t), rollRad: rad(12) * sign * Math.sin(TAU * 0.4 * t) });
      let o;
      for (let f = 0; f <= 300; f++) o = k.update(cam.frame(() => ({ pose: pose(f / FPS) }), 0, f), W, H, 0, f ? null : { faceBox: trueBox(pose(0)) });
      return o.pose.cy * H - H / 2;
    };
    const [down, up] = [drift(KltFaceRoiTracker, 1), drift(KltFaceRoiTracker, -1)];
    assert.ok(down > 3 && up < -3, `${down.toFixed(1)} and ${up.toFixed(1)} px in 10 s`);
    assert.ok(Math.abs(drift(fixed, 1)) < 1.5 && Math.abs(drift(fixed, -1)) < 1.5);
  });

  test("MEDIUM: a lock on a tilted head stays about 10 px off", async () => {
    const p = pool((await runsOf("relock_tilted", 2))[LIGHT]);
    assert.ok(p.err > 6 && p.tilt > 10, `${p.err} px, ${p.tilt} degrees`);
  });

  test("MEDIUM: boxes drawn around the face oval shrink the regions while the head is tilted", async () => {
    const [oval, exact] = [pool((await runsOf("tilt_oval", 2))[LIGHT]), pool((await runsOf("tilt", 2))[LIGHT])];
    assert.ok(oval.err > 3 && oval.iou < 0.7 && exact.err < 1, `${oval.err} px, IoU ${oval.iou}`);
  });

  test("broken input: the app's cases are safe, three others are not refused", async () => {
    const rows = await brokenInput();
    assert.deepEqual(rows.filter((r) => r.reachable && !r.ok), []);
    assert.deepEqual(rows.filter((r) => !r.ok).map((r) => r.name), ["box larger than the frame", "NaN pixels all over a luma frame", "eyes without a box jump to another face"]);
  });
}
