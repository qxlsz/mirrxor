// Deterministic multi-seed synthetic textured-face video generator and G1-G6 benchmark
// for experiments/klt_face_roi/klt_tracker.mjs. Zero external dependencies.

import fs from "node:fs";
import zlib from "node:zlib";
import { performance } from "node:perf_hooks";
import { pathToFileURL } from "node:url";
import { FACE_ROI_LAYOUT, KltFaceRoiTracker, boxIoU } from "./klt_tracker.mjs";

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

export const SKIN_PRESETS = Object.freeze({
  fst_1_2: Object.freeze({ name: "Fitzpatrick I-II", rgb: [216, 182, 160], contrast: 0.058 }),
  fst_3_4: Object.freeze({ name: "Fitzpatrick III-IV", rgb: [164, 122, 94], contrast: 0.058 }),
  fst_5_6: Object.freeze({ name: "Fitzpatrick V-VI", rgb: [78, 52, 38], contrast: 0.058 }),
});

// Deterministic Mulberry32 PRNG.
export function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Smooth 2D value-noise grid for deterministic skin pores & background texture.
function makeNoiseField(gridSize, seed) {
  const rng = mulberry32(seed);
  const g = new Float32Array(gridSize * gridSize);
  for (let i = 0; i < g.length; i++) g[i] = rng() * 2 - 1;
  return { g, n: gridSize };
}

function sampleNoise(field, u, v) {
  const n = field.n, g = field.g;
  const x = ((u % n) + n) % n, y = ((v % n) + n) % n;
  const x0 = x | 0, y0 = y | 0;
  const x1 = (x0 + 1) % n, y1 = (y0 + 1) % n;
  const fx = x - x0, fy = y - y0;
  const sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
  const v00 = g[y0 * n + x0], v10 = g[y0 * n + x1];
  const v01 = g[y1 * n + x0], v11 = g[y1 * n + x1];
  return (v00 * (1 - sx) + v10 * sx) * (1 - sy) + (v01 * (1 - sx) + v11 * sx) * sy;
}

// Pre-bake a textured face canvas + textured background for fast 30 Hz synthetic rendering.
export function createSyntheticScene({
  width = 320,
  height = 240,
  seed = 101,
  skin = SKIN_PRESETS.fst_1_2,
  glasses = false,
} = {}) {
  const bgF1 = makeNoiseField(32, seed * 17 + 3);
  const bgF2 = makeNoiseField(64, seed * 17 + 9);
  const bg = new Uint8ClampedArray(width * height * 4);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const n1 = sampleNoise(bgF1, x * 0.14, y * 0.14);
      const n2 = sampleNoise(bgF2, x * 0.42, y * 0.42);
      const stripe = Math.sin(x * 0.11 + seed) * 14 + Math.cos(y * 0.09 - seed) * 10;
      const base = 112 + stripe + n1 * 28 + n2 * 14;
      const p = (y * width + x) * 4;
      bg[p] = clamp(base * 0.94, 24, 225);
      bg[p + 1] = clamp(base * 0.98, 24, 225);
      bg[p + 2] = clamp(base * 1.05, 24, 225);
      bg[p + 3] = 255;
    }
  }

  // Canonical face texture map (128x160) in face-local coords u in [-0.5, 0.5], v in [-0.5, 0.5].
  const tw = 128, th = 160;
  const f1 = makeNoiseField(24, seed * 31 + 5);
  const f2 = makeNoiseField(48, seed * 31 + 11);
  const f3 = makeNoiseField(96, seed * 31 + 19);
  const texR = new Float32Array(tw * th);
  const texG = new Float32Array(tw * th);
  const texB = new Float32Array(tw * th);
  const mask = new Uint8Array(tw * th);
  const [sr, sg, sb] = skin.rgb;
  const c = skin.contrast;

  for (let j = 0; j < th; j++) {
    const v = (j + 0.5) / th - 0.5; // -0.5 top .. +0.5 chin
    const v01 = v + 0.5;
    for (let i = 0; i < tw; i++) {
      const u = (i + 0.5) / tw - 0.5; // -0.5 left .. +0.5 right
      const u01 = u + 0.5;
      const ell = (u / 0.46) ** 2 + (v / 0.48) ** 2;
      const idx = j * tw + i;
      if (ell > 1.0) continue;
      mask[idx] = 1;

      // Subtle 3D shading + multi-frequency dermal texture (pores, freckles, micro-ridges).
      const shade = 0.86 + 0.22 * Math.sqrt(Math.max(0, 1 - ell * 0.85));
      const dTex =
        0.55 * sampleNoise(f1, u01 * 18, v01 * 22) +
        0.35 * sampleNoise(f2, u01 * 38, v01 * 46) +
        0.25 * sampleNoise(f3, u01 * 76, v01 * 90);
      const gain = shade * (1 + c * 2.2 * dTex);
      let r = sr * gain, g = sg * gain, b = sb * gain;

      // Hairline at very top (v01 < 0.11).
      if (v01 < 0.11 + 0.02 * Math.sin(u01 * 18 + seed)) {
        r *= 0.28; g *= 0.25; b *= 0.24;
      }
      // Eyebrows around v01 in [0.33, 0.37].
      const inBrowY = v01 > 0.33 && v01 < 0.375;
      if (inBrowY && ((u01 > 0.21 && u01 < 0.43) || (u01 > 0.57 && u01 < 0.79))) {
        r *= 0.35; g *= 0.32; b *= 0.30;
      }
      // Eyes around v01 = 0.42, u01 = 0.31 / 0.69.
      const le = ((u01 - 0.31) / 0.08) ** 2 + ((v01 - 0.42) / 0.032) ** 2;
      const re = ((u01 - 0.69) / 0.08) ** 2 + ((v01 - 0.42) / 0.032) ** 2;
      if (le < 1 || re < 1) {
        const iris = ((u01 - (le < 1 ? 0.31 : 0.69)) / 0.03) ** 2 + ((v01 - 0.42) / 0.025) ** 2;
        if (iris < 1) { r = 38; g = 34; b = 32; }
        else { r = 215; g = 212; b = 208; }
      }
      // Nose bridge shading.
      const nose = Math.exp(-(((u01 - 0.5) / 0.06) ** 2 + ((v01 - 0.55) / 0.11) ** 2));
      r += 10 * nose * (sr / 200); g += 9 * nose * (sg / 180); b += 8 * nose * (sb / 160);
      // Mouth around v01 = 0.76.
      const mouth = ((u01 - 0.5) / 0.14) ** 2 + ((v01 - 0.76) / 0.032) ** 2;
      if (mouth < 1) { r *= 0.78; g *= 0.56; b *= 0.58; }

      // Optional eyeglasses rims across the eye band (v01 in [0.35..0.50]).
      if (glasses) {
        const lRim = ((u01 - 0.31) / 0.15) ** 2 + ((v01 - 0.425) / 0.078) ** 2;
        const rRim = ((u01 - 0.69) / 0.15) ** 2 + ((v01 - 0.425) / 0.078) ** 2;
        const bridge = v01 > 0.405 && v01 < 0.435 && u01 >= 0.45 && u01 <= 0.55;
        if ((lRim >= 0.72 && lRim <= 1.05) || (rRim >= 0.72 && rRim <= 1.05) || bridge) {
          r = 26; g = 26; b = 30;
        }
      }

      texR[idx] = r; texG[idx] = g; texB[idx] = b;
    }
  }

  return { width, height, bg, tw, th, texR, texG, texB, mask, seed, skin, glasses };
}

// Render one frame with exact ground-truth face pose, optional glare, occlusion, blanking, or noise.
export function renderSyntheticFrame(scene, pose, opts = {}) {
  const { width, height, bg, tw, th, texR, texG, texB, mask } = scene;
  const out = opts.out instanceof Uint8ClampedArray ? opts.out : new Uint8ClampedArray(width * height * 4);

  if (opts.blank === "black") {
    out.fill(0);
    for (let i = 3; i < out.length; i += 4) out[i] = 255;
    return out;
  }
  if (opts.blank === "white") {
    out.fill(255);
    return out;
  }

  out.set(bg);
  const { cx, cy, baseW, baseH, scale, rollRad } = pose;
  const fw = baseW * scale, fh = baseH * scale;
  const cosR = Math.cos(rollRad), sinR = Math.sin(rollRad);
  const rad = Math.ceil(0.55 * Math.hypot(fw, fh)) + 2;
  const x0 = clamp(Math.floor(cx - rad), 0, width - 1);
  const x1 = clamp(Math.ceil(cx + rad), 0, width - 1);
  const y0 = clamp(Math.floor(cy - rad), 0, height - 1);
  const y1 = clamp(Math.ceil(cy + rad), 0, height - 1);

  const illum = opts.illumGain ?? 1.0;
  const pulse = opts.pulseDelta ?? 0; // subtle rPPG green modulation

  for (let y = y0; y <= y1; y++) {
    const dy = y - cy;
    const rowOff = y * width * 4;
    for (let x = x0; x <= x1; x++) {
      const dx = x - cx;
      const lx = cosR * dx + sinR * dy;
      const ly = -sinR * dx + cosR * dy;
      const u = lx / fw + 0.5;
      const v = ly / fh + 0.5;
      if (u <= 0 || u >= 1 || v <= 0 || v >= 1) continue;
      const tx = u * (tw - 1), ty = v * (th - 1);
      const ix = tx | 0, iy = ty | 0;
      const i0 = iy * tw + ix;
      if (!mask[i0]) continue;
      const fx = tx - ix, fy = ty - iy;
      const i1 = i0 + 1, i2 = i0 + tw, i3 = i2 + 1;
      const w00 = (1 - fx) * (1 - fy), w10 = fx * (1 - fy), w01 = (1 - fx) * fy, w11 = fx * fy;
      const r = (texR[i0] * w00 + texR[i1] * w10 + texR[i2] * w01 + texR[i3] * w11) * illum;
      const g = (texG[i0] * w00 + texG[i1] * w10 + texG[i2] * w01 + texG[i3] * w11) * illum * (1 + pulse);
      const b = (texB[i0] * w00 + texB[i1] * w10 + texB[i2] * w01 + texB[i3] * w11) * illum;
      const p = rowOff + x * 4;
      out[p] = clamp(r, 0, 255);
      out[p + 1] = clamp(g, 0, 255);
      out[p + 2] = clamp(b, 0, 255);
      out[p + 3] = 255;
    }
  }

  // Optional bright specular glasses glare blobs (moving independently of head skin!).
  if (opts.glare) {
    for (const g of opts.glare) {
      const gx = cx + g.ux * fw, gy = cy + g.uy * fh, gr = g.r * fw;
      const gx0 = clamp(Math.floor(gx - gr), 0, width - 1);
      const gx1 = clamp(Math.ceil(gx + gr), 0, width - 1);
      const gy0 = clamp(Math.floor(gy - gr), 0, height - 1);
      const gy1 = clamp(Math.ceil(gy + gr), 0, height - 1);
      for (let y = gy0; y <= gy1; y++) {
        for (let x = gx0; x <= gx1; x++) {
          const d2 = ((x - gx) ** 2 + (y - gy) ** 2) / (gr * gr);
          if (d2 > 1) continue;
          const p = (y * width + x) * 4;
          const w = d2 < 0.45 ? 1 : (1 - d2) / 0.55;
          out[p] = clamp(out[p] + (255 - out[p]) * w, 0, 255);
          out[p + 1] = clamp(out[p + 1] + (255 - out[p + 1]) * w, 0, 255);
          out[p + 2] = clamp(out[p + 2] + (255 - out[p + 2]) * w, 0, 255);
        }
      }
    }
  }

  // Optional opaque textured occluder (sweeping hand on 1 cheek or full face).
  if (opts.occluder) {
    const oc = opts.occluder; // { x, y, w, h, seed }
    const ox0 = clamp(Math.floor(oc.x), 0, width - 1);
    const ox1 = clamp(Math.ceil(oc.x + oc.w), 0, width - 1);
    const oy0 = clamp(Math.floor(oc.y), 0, height - 1);
    const oy1 = clamp(Math.ceil(oc.y + oc.h), 0, height - 1);
    const [cr, cg, cb] = oc.rgb ?? [92, 108, 128];
    for (let y = oy0; y <= oy1; y++) {
      const ly = y - oc.y;
      for (let x = ox0; x <= ox1; x++) {
        const lx = x - oc.x;
        const pat = Math.sin(lx * 0.45 + oc.seed) * 14 + Math.cos(ly * 0.35 - oc.seed) * 12;
        const p = (y * width + x) * 4;
        out[p] = clamp(cr + pat, 15, 235);
        out[p + 1] = clamp(cg + pat * 0.9, 15, 235);
        out[p + 2] = clamp(cb + pat * 1.1, 15, 235);
      }
    }
  }

  // Deterministic lightweight sensor read noise.
  if (opts.noiseSigma && opts.noiseSigma > 0) {
    const rng = mulberry32((opts.frameIdx ?? 0) * 9973 + scene.seed * 37);
    const amp = opts.noiseSigma * 1.732;
    for (let i = 0; i < out.length; i += 4) {
      const n = (rng() * 2 - 1) * amp;
      out[i] = clamp(out[i] + n, 0, 255);
      out[i + 1] = clamp(out[i + 1] + n, 0, 255);
      out[i + 2] = clamp(out[i + 2] + n, 0, 255);
    }
  }

  return out;
}

export function groundTruthFromPose(pose, width, height) {
  const { cx, cy, baseW, baseH, scale, rollRad } = pose;
  const c = Math.cos(rollRad) * scale, s = Math.sin(rollRad) * scale;
  const mapPt = (lx, ly) => [(cx + c * lx - s * ly) / width, (cy + s * lx + c * ly) / height];

  const hw = 0.5 * baseW, hh = 0.5 * baseH;
  const fCorners = [mapPt(-hw, -hh), mapPt(hw, -hh), mapPt(hw, hh), mapPt(-hw, hh)];
  let fx0 = Infinity, fy0 = Infinity, fx1 = -Infinity, fy1 = -Infinity;
  for (const [x, y] of fCorners) {
    if (x < fx0) fx0 = x; if (x > fx1) fx1 = x;
    if (y < fy0) fy0 = y; if (y > fy1) fy1 = y;
  }
  const faceBox = [clamp(fx0, 0, 0.98), clamp(fy0, 0, 0.98), clamp(fx1 - fx0, 0.02, 1), clamp(fy1 - fy0, 0.02, 1)];
  const leftEye = mapPt(-0.19 * baseW, -0.08 * baseH);
  const rightEye = mapPt(0.19 * baseW, -0.08 * baseH);

  const rois = FACE_ROI_LAYOUT.map(([rx, ry, rw, rh]) => {
    const lx0 = (rx - 0.5) * baseW, ly0 = (ry - 0.5) * baseH;
    const lx1 = (rx + rw - 0.5) * baseW, ly1 = (ry + rh - 0.5) * baseH;
    const poly = [mapPt(lx0, ly0), mapPt(lx1, ly0), mapPt(lx1, ly1), mapPt(lx0, ly1)];
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, sx = 0, sy = 0;
    for (const [x, y] of poly) {
      if (x < x0) x0 = x; if (x > x1) x1 = x;
      if (y < y0) y0 = y; if (y > y1) y1 = y;
      sx += x; sy += y;
    }
    return { polygon: poly, box: [x0, y0, x1 - x0, y1 - y0], center: [sx * 0.25, sy * 0.25] };
  });

  return { faceBox, landmarks: { leftEye, rightEye }, forehead: rois[0], leftCheek: rois[1], rightCheek: rois[2], rois };
}

// Exact convex polygon IoU via Sutherland-Hodgman clipping + shoelace area.
function polyArea(poly) {
  let a = 0;
  for (let i = 0; i < poly.length; i++) {
    const p = poly[i], q = poly[(i + 1) % poly.length];
    a += p[0] * q[1] - q[0] * p[1];
  }
  return Math.abs(a) * 0.5;
}

export function polygonIoU(subj, clip) {
  let out = subj;
  for (let i = 0; i < clip.length; i++) {
    const a = clip[i], b = clip[(i + 1) % clip.length];
    const input = out;
    out = [];
    if (!input.length) return 0;
    const inside = (p) => (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= -1e-12;
    const intersect = (p, q) => {
      const dx1 = b[0] - a[0], dy1 = b[1] - a[1];
      const dx2 = q[0] - p[0], dy2 = q[1] - p[1];
      const denom = dx1 * dy2 - dy1 * dx2;
      if (Math.abs(denom) < 1e-12) return q;
      const t = ((a[0] - p[0]) * dy1 - (a[1] - p[1]) * dx1) / (-denom);
      return [p[0] + t * dx2, p[1] + t * dy2];
    };
    let s = input[input.length - 1];
    for (const e of input) {
      if (inside(e)) {
        if (!inside(s)) out.push(intersect(s, e));
        out.push(e);
      } else if (inside(s)) {
        out.push(intersect(s, e));
      }
      s = e;
    }
  }
  const inter = polyArea(out);
  const uni = polyArea(subj) + polyArea(clip) - inter;
  return uni > 0 ? inter / uni : 0;
}

function roisFromAxisBox(box) {
  const [fx, fy, fw, fh] = box;
  return FACE_ROI_LAYOUT.map(([rx, ry, rw, rh]) => {
    const x = fx + rx * fw, y = fy + ry * fh, w = rw * fw, h = rh * fh;
    const poly = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
    return { polygon: poly, box: [x, y, w, h], center: [x + w * 0.5, y + h * 0.5] };
  });
}

// Baseline 2: Luma-box 16x16 SAD translational template shift (matching webapp/public/face_tracker.mjs).
class LumaBoxBaseline {
  constructor() {
    this.box = null;
    this.tpl = new Float32Array(256);
    this.tmp = new Float32Array(256);
  }
  _extract(rgba, w, h, box, out) {
    const [fx, fy, fw, fh] = box;
    let m = 0, k = 0;
    for (let j = 0; j < 16; j++) {
      const py = clamp(Math.round((fy + fh * (0.2 + ((j + 0.5) / 16) * 0.6)) * h), 0, h - 1);
      for (let i = 0; i < 16; i++) {
        const px = clamp(Math.round((fx + fw * (0.2 + ((i + 0.5) / 16) * 0.6)) * w), 0, w - 1);
        const p = (py * w + px) * 4;
        const y = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
        out[k++] = y; m += y;
      }
    }
    m /= 256;
    for (let i = 0; i < 256; i++) out[i] -= m;
  }
  update(rgba, w, h, keyframe) {
    if (keyframe?.faceBox) {
      this.box = [...keyframe.faceBox];
      this._extract(rgba, w, h, this.box, this.tpl);
      return roisFromAxisBox(this.box);
    }
    if (!this.box) return null;
    const evalOff = (dx, dy) => {
      const cand = [clamp(this.box[0] + dx / w, 0, 1 - this.box[2]), clamp(this.box[1] + dy / h, 0, 1 - this.box[3]), this.box[2], this.box[3]];
      this._extract(rgba, w, h, cand, this.tmp);
      let s = 0;
      for (let i = 0; i < 256; i++) s += Math.abs(this.tmp[i] - this.tpl[i]);
      return s / 256;
    };
    let bdx = 0, bdy = 0, best = evalOff(0, 0);
    for (let dy = -4; dy <= 4; dy += 2) {
      for (let dx = -4; dx <= 4; dx += 2) {
        if (!dx && !dy) continue;
        const s = evalOff(dx, dy);
        if (s < best) { best = s; bdx = dx; bdy = dy; }
      }
    }
    const cdx = bdx, cdy = bdy;
    for (let dy = cdy - 1; dy <= cdy + 1; dy++) {
      for (let dx = cdx - 1; dx <= cdx + 1; dx++) {
        const s = evalOff(dx, dy);
        if (s < best) { best = s; bdx = dx; bdy = dy; }
      }
    }
    if (best <= 26) {
      this.box[0] = clamp(this.box[0] + bdx / w, 0, 1 - this.box[2]);
      this.box[1] = clamp(this.box[1] + bdy / h, 0, 1 - this.box[3]);
      this._extract(rgba, w, h, this.box, this.tpl);
    }
    return roisFromAxisBox(this.box);
  }
}

function percentile(arr, p) {
  if (!arr.length) return 0;
  const s = arr.slice().sort((a, b) => a - b);
  const idx = clamp(Math.floor((s.length - 1) * p), 0, s.length - 1);
  return s[idx];
}

function makeTrajectoryPose(t, seed, width, height) {
  const sgn = seed % 2 === 0 ? 1 : -1;
  const fMod = 0.85 + (seed % 5) * 0.08;
  const scaleFactor = width / 320;
  // Smooth 30 Hz head motion starting upright at t=0 and spanning ±25 px, ±15% scale, ±12 deg roll.
  const dx = sgn * 25 * scaleFactor * Math.sin(2 * Math.PI * 0.36 * fMod * t);
  const dy = (seed % 3 === 0 ? -1 : 1) * 14 * scaleFactor * Math.sin(2 * Math.PI * 0.44 * fMod * t);
  const sc = 1.0 + sgn * 0.15 * Math.sin(2 * Math.PI * 0.32 * fMod * t);
  const rollDeg = sgn * 12 * Math.sin(2 * Math.PI * 0.38 * fMod * t);
  return {
    cx: width * 0.5 + dx,
    cy: height * 0.5 + dy,
    baseW: width * 0.34,
    baseH: height * 0.54,
    scale: sc,
    rollRad: (rollDeg * Math.PI) / 180,
  };
}

function evalRoiMetrics(predRois, gtRois, width, height, indices = [0, 1, 2]) {
  const errs = [], ious = [];
  for (const idx of indices) {
    const p = predRois[idx], g = gtRois[idx];
    errs.push(Math.hypot((p.center[0] - g.center[0]) * width, (p.center[1] - g.center[1]) * height));
    ious.push(polygonIoU(p.polygon, g.polygon));
  }
  return { errs, ious };
}

export function runBenchmarks() {
  const seeds = [101, 202, 303, 404, 505];

  // --- G1: Bundle size & zero dependencies ---
  const trackerPath = new URL("./klt_tracker.mjs", import.meta.url);
  const rawSrc = fs.readFileSync(trackerPath, "utf8");
  const stripped = rawSrc
    .replace(/\/\/[^\n]*/g, "")
    .replace(/\s+/g, " ")
    .replace(/\s*([{}()[\];,:+\-*/=<>!&|?])\s*/g, "$1")
    .trim();
  const g1 = {
    rawBytes: Buffer.byteLength(rawSrc, "utf8"),
    minifiedBytes: Buffer.byteLength(stripped, "utf8"),
    gzipBytes: zlib.gzipSync(Buffer.from(rawSrc, "utf8")).length,
    externalImports: (rawSrc.match(/^\s*import\s+/gm) || []).length,
  };
  g1.pass = g1.rawBytes < 20480 && g1.minifiedBytes < 20480 && g1.externalImports === 0;

  // --- G2: Speed at 320x240 and 640x480 ---
  const benchSpeed = (width, height, useLumaFloat) => {
    const scene = createSyntheticScene({ width, height, seed: 101 });
    const tracker = new KltFaceRoiTracker();
    const frameBuf = new Uint8ClampedArray(width * height * 4);
    const lumaBuf = useLumaFloat ? new Float32Array(width * height) : null;
    const times = [];
    for (let f = 0; f < 140; f++) {
      const pose = makeTrajectoryPose(f / 30, 101, width, height);
      renderSyntheticFrame(scene, pose, { out: frameBuf, frameIdx: f, noiseSigma: 1.0 });
      let input = frameBuf;
      if (lumaBuf) {
        for (let i = 0, p = 0; i < lumaBuf.length; i++, p += 4) {
          lumaBuf[i] = 0.299 * frameBuf[p] + 0.587 * frameBuf[p + 1] + 0.114 * frameBuf[p + 2];
        }
        input = lumaBuf;
      }
      const kf = f % 10 === 0 ? { faceBox: groundTruthFromPose(pose, width, height).faceBox } : null;
      const t0 = performance.now();
      tracker.update(input, width, height, (f * 1000) / 30, kf);
      const dt = performance.now() - t0;
      if (f >= 20) times.push(dt); // exclude JIT warmup
    }
    return {
      medianMs: +percentile(times, 0.5).toFixed(3),
      p95Ms: +percentile(times, 0.95).toFixed(3),
      p99Ms: +percentile(times, 0.99).toFixed(3),
      meanMs: +(times.reduce((a, b) => a + b, 0) / times.length).toFixed(3),
    };
  };
  const g2 = {
    rgba320x240: benchSpeed(320, 240, false),
    luma320x240: benchSpeed(320, 240, true),
    rgba640x480: benchSpeed(640, 480, false),
    luma640x480: benchSpeed(640, 480, true),
  };
  g2.pass =
    g2.rgba320x240.medianMs < 2.0 && g2.rgba320x240.p95Ms < 4.0 &&
    g2.rgba640x480.medianMs < 2.0 && g2.rgba640x480.p95Ms < 4.0 &&
    g2.luma640x480.medianMs < 2.0 && g2.luma640x480.p95Ms < 4.0;

  // --- G3: 30 Hz Accuracy vs Hold & Luma-Box baselines (3 Hz keyframe cadence) ---
  const runAccuracyGroup = (skinPreset) => {
    const kltErr = [], kltIou = [], holdErr = [], holdIou = [], boxErr = [], boxIouArr = [];
    let falseLosses = 0;
    const width = 320, height = 240;
    const frameBuf = new Uint8ClampedArray(width * height * 4);
    for (const seed of seeds) {
      const scene = createSyntheticScene({ width, height, seed, skin: skinPreset });
      const klt = new KltFaceRoiTracker();
      const lumaBox = new LumaBoxBaseline();
      let holdRois = null;
      for (let f = 0; f < 90; f++) {
        const t = f / 30;
        const pose = makeTrajectoryPose(t, seed, width, height);
        const gt = groundTruthFromPose(pose, width, height);
        const illum = 1.0 + 0.03 * Math.sin(2 * Math.PI * 0.4 * t);
        const pulse = 0.008 * Math.sin(2 * Math.PI * 1.2 * t);
        renderSyntheticFrame(scene, pose, { out: frameBuf, frameIdx: f, illumGain: illum, pulseDelta: pulse, noiseSigma: 1.2 });
        const kf = f % 10 === 0 ? { faceBox: gt.faceBox } : null;
        if (kf) holdRois = roisFromAxisBox(kf.faceBox);
        const res = klt.update(frameBuf, width, height, t * 1000, kf);
        const lbRois = lumaBox.update(frameBuf, width, height, kf);
        if (f === 0) continue;
        if (res.state !== "tracking") {
          falseLosses++;
          continue;
        }
        const mK = evalRoiMetrics([res.forehead, res.leftCheek, res.rightCheek], gt.rois, width, height);
        const mH = evalRoiMetrics(holdRois, gt.rois, width, height);
        const mL = evalRoiMetrics(lbRois, gt.rois, width, height);
        kltErr.push(...mK.errs); kltIou.push(...mK.ious);
        holdErr.push(...mH.errs); holdIou.push(...mH.ious);
        boxErr.push(...mL.errs); boxIouArr.push(...mL.ious);
      }
    }
    return {
      klt: { medianErrPx: +percentile(kltErr, 0.5).toFixed(3), p95ErrPx: +percentile(kltErr, 0.95).toFixed(3), medianIoU: +percentile(kltIou, 0.5).toFixed(4) },
      hold: { medianErrPx: +percentile(holdErr, 0.5).toFixed(3), medianIoU: +percentile(holdIou, 0.5).toFixed(4) },
      lumaBox: { medianErrPx: +percentile(boxErr, 0.5).toFixed(3), medianIoU: +percentile(boxIouArr, 0.5).toFixed(4) },
      falseLosses,
    };
  };

  const accLight = runAccuracyGroup(SKIN_PRESETS.fst_1_2);
  const accDark = runAccuracyGroup(SKIN_PRESETS.fst_5_6);
  const g3 = {
    klt: accLight.klt,
    holdBaseline: accLight.hold,
    lumaBoxBaseline: accLight.lumaBox,
    pass:
      accLight.klt.medianErrPx < 2.0 &&
      accLight.klt.medianIoU >= 0.85 &&
      accLight.klt.medianErrPx < accLight.hold.medianErrPx &&
      accLight.klt.medianErrPx < accLight.lumaBox.medianErrPx &&
      accLight.klt.medianIoU > accLight.hold.medianIoU &&
      accLight.klt.medianIoU > accLight.lumaBox.medianIoU,
  };

  // --- G4: Skin-tone fairness (FST I-II vs FST V-VI) ---
  const iouGap = Math.abs(accLight.klt.medianIoU - accDark.klt.medianIoU);
  const g4 = {
    fst_1_2: { ...accLight.klt, falseLosses: accLight.falseLosses },
    fst_5_6: { ...accDark.klt, falseLosses: accDark.falseLosses },
    iouGap: +iouGap.toFixed(4),
    falseLossDisparity: Math.abs(accLight.falseLosses - accDark.falseLosses),
    pass:
      iouGap <= 0.03 &&
      accLight.klt.medianIoU >= 0.85 && accDark.klt.medianIoU >= 0.85 &&
      accLight.klt.medianErrPx < 2.0 && accDark.klt.medianErrPx < 2.0 &&
      accLight.falseLosses === 0 && accDark.falseLosses === 0,
  };

  // --- G5: Specular glasses glare & partial 1-cheek occlusion ---
  const g5ForeheadErr = [], g5UnoccIou = [];
  let g5Tracked = 0, g5Total = 0;
  {
    const width = 320, height = 240;
    const frameBuf = new Uint8ClampedArray(width * height * 4);
    for (const seed of seeds) {
      const scene = createSyntheticScene({ width, height, seed, skin: SKIN_PRESETS.fst_3_4, glasses: true });
      const klt = new KltFaceRoiTracker();
      const occCheek = seed % 2 === 0 ? 1 : 2; // alternate leftCheek / rightCheek occlusion
      const keepIndices = occCheek === 1 ? [0, 2] : [0, 1];
      for (let f = 0; f < 90; f++) {
        const t = f / 30;
        const pose = makeTrajectoryPose(t, seed, width, height);
        const gt = groundTruthFromPose(pose, width, height);
        const glare = [
          { ux: -0.19 + 0.05 * Math.sin(f * 0.4), uy: -0.08 + 0.03 * Math.cos(f * 0.3), r: 0.075 },
          { ux: 0.19 + 0.05 * Math.cos(f * 0.35), uy: -0.08 + 0.03 * Math.sin(f * 0.45), r: 0.075 },
        ];
        // Sweep opaque hand across 1 cheek during frames 20..65.
        let occluder = null;
        if (f >= 20 && f <= 65) {
          const target = gt.rois[occCheek].box;
          const sweep = Math.sin(((f - 20) / 45) * Math.PI);
          occluder = {
            x: (target[0] - 0.03) * width + (1 - sweep) * (occCheek === 1 ? -18 : 18),
            y: (target[1] - 0.03) * height,
            w: (target[2] + 0.07) * width,
            h: (target[3] + 0.08) * height,
            seed: seed + 77,
          };
        }
        renderSyntheticFrame(scene, pose, { out: frameBuf, frameIdx: f, glare, occluder, noiseSigma: 1.2 });
        const kf = f % 10 === 0 ? { faceBox: gt.faceBox } : null;
        const res = klt.update(frameBuf, width, height, t * 1000, kf);
        if (f === 0) continue;
        g5Total++;
        if (res.state === "tracking") {
          g5Tracked++;
          const mF = evalRoiMetrics([res.forehead, res.leftCheek, res.rightCheek], gt.rois, width, height, [0]);
          const mU = evalRoiMetrics([res.forehead, res.leftCheek, res.rightCheek], gt.rois, width, height, keepIndices);
          g5ForeheadErr.push(...mF.errs);
          g5UnoccIou.push(...mU.ious);
        }
      }
    }
  }
  const g5 = {
    continuity: +(g5Tracked / Math.max(1, g5Total)).toFixed(4),
    foreheadMedianErrPx: +percentile(g5ForeheadErr, 0.5).toFixed(3),
    foreheadP95ErrPx: +percentile(g5ForeheadErr, 0.95).toFixed(3),
    unoccludedMedianIoU: +percentile(g5UnoccIou, 0.5).toFixed(4),
  };
  g5.pass = g5.continuity >= 0.95 && g5.foreheadMedianErrPx < 2.5 && g5.unoccludedMedianIoU >= 0.80;

  // --- G6: Fail-closed loss, blank frame & scene-cut / seat-swap ---
  const g6Latencies = { fullOcclusion: [], blankBlack: [], blankWhite: [], seatSwap: [] };
  let g6DriftFrames = 0;
  let g6ReacquireOk = 0;
  {
    const width = 320, height = 240;
    const frameBuf = new Uint8ClampedArray(width * height * 4);
    for (const seed of seeds) {
      const sceneA = createSyntheticScene({ width, height, seed, skin: SKIN_PRESETS.fst_1_2 });
      const sceneB = createSyntheticScene({ width, height, seed: seed + 999, skin: SKIN_PRESETS.fst_5_6 });

      const runEvent = (kind) => {
        const klt = new KltFaceRoiTracker();
        let lostAt = null;
        for (let f = 0; f < 40; f++) {
          const t = f / 30;
          const pose = makeTrajectoryPose(t, seed, width, height);
          const gt = groundTruthFromPose(pose, width, height);
          const kf = f === 0 || f === 10 || f === 20 ? { faceBox: gt.faceBox } : null;
          if (f < 25) {
            renderSyntheticFrame(sceneA, pose, { out: frameBuf, frameIdx: f, noiseSigma: 1.0 });
          } else if (kind === "fullOcclusion") {
            const occ = { x: pose.cx - pose.baseW * 0.7, y: pose.cy - pose.baseH * 0.7, w: pose.baseW * 1.4, h: pose.baseH * 1.4, seed: seed + 5 };
            renderSyntheticFrame(sceneA, pose, { out: frameBuf, frameIdx: f, occluder: occ, noiseSigma: 1.0 });
          } else if (kind === "blankBlack") {
            renderSyntheticFrame(sceneA, pose, { out: frameBuf, blank: "black" });
          } else if (kind === "blankWhite") {
            renderSyntheticFrame(sceneA, pose, { out: frameBuf, blank: "white" });
          } else if (kind === "seatSwap") {
            // Instant seat swap to Person B in the exact same seat (adversarial case!).
            renderSyntheticFrame(sceneB, pose, { out: frameBuf, frameIdx: f, noiseSigma: 1.0 });
          }
          const res = klt.update(frameBuf, width, height, t * 1000, f < 25 ? kf : null);
          if (f >= 25) {
            if (lostAt === null && res.state === "tracking_lost") {
              lostAt = f - 25 + 1; // 1 = detected on first event frame
            } else if (lostAt !== null && res.state === "tracking") {
              g6DriftFrames++;
            }
          }
        }
        // Verify clean re-acquisition on fresh keyframe after loss.
        const poseR = makeTrajectoryPose(40 / 30, seed, width, height);
        const gtR = groundTruthFromPose(poseR, width, height);
        renderSyntheticFrame(sceneB, poseR, { out: frameBuf, frameIdx: 40, noiseSigma: 1.0 });
        const reRes = klt.update(frameBuf, width, height, (40 * 1000) / 30, { faceBox: gtR.faceBox });
        if (reRes.state === "tracking") g6ReacquireOk++;
        return lostAt ?? 99;
      };

      g6Latencies.fullOcclusion.push(runEvent("fullOcclusion"));
      g6Latencies.blankBlack.push(runEvent("blankBlack"));
      g6Latencies.blankWhite.push(runEvent("blankWhite"));
      g6Latencies.seatSwap.push(runEvent("seatSwap"));
    }
  }
  const maxFrames = (arr) => Math.max(...arr);
  const g6 = {
    maxFramesFullOcclusion: maxFrames(g6Latencies.fullOcclusion),
    maxFramesBlankBlack: maxFrames(g6Latencies.blankBlack),
    maxFramesBlankWhite: maxFrames(g6Latencies.blankWhite),
    maxFramesSeatSwap: maxFrames(g6Latencies.seatSwap),
    postLossDriftFrames: g6DriftFrames,
    reacquirePassed: `${g6ReacquireOk}/${seeds.length * 4}`,
  };
  g6.pass =
    g6.maxFramesFullOcclusion <= 2 &&
    g6.maxFramesBlankBlack <= 2 &&
    g6.maxFramesBlankWhite <= 2 &&
    g6.maxFramesSeatSwap <= 2 &&
    g6.postLossDriftFrames === 0 &&
    g6ReacquireOk === seeds.length * 4;

  const summary = {
    g1, g2, g3, g4, g5, g6,
    allPassed: g1.pass && g2.pass && g3.pass && g4.pass && g5.pass && g6.pass,
  };
  return summary;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const res = runBenchmarks();
  console.log(JSON.stringify(res, null, 2));
  if (!res.allPassed) process.exitCode = 1;
}
