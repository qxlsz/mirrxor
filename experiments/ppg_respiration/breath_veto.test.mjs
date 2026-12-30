/**
 * Self-contained single-threaded Node test suite for experiments/ppg_respiration/breath_veto.mjs.
 * Run with: node --test --test-concurrency=1 experiments/ppg_respiration/breath_veto.test.mjs
 */

import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  DEFAULT_BG_VETO_CONFIG,
  DEFAULT_FUSION_CONFIG,
  DEFAULT_MULTI_ROI_CONFIG,
  DEFAULT_RPPG_CONFIG,
  FACIAL_ROI_NAMES,
  combineRppgConsensus,
  estimateRppgConsensus,
  estimateRppgRiav,
  estimateRppgRiiv,
  estimateRppgRsa,
  evaluateBackgroundReferenceVeto,
  evaluateBreathWindow,
  evaluateMultiRoiCoherence,
  extractPosCardiac,
  fuseWithBgMultiRoiStrictVeto,
  fuseWithBgRefVeto,
  fuseWithDisagreementVeto,
  fuseWithMultiRoiVeto,
  goertzelHannSpectrum,
  zeroPhaseBandpass,
} from "./breath_veto.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));

function makeTs(n = 1801, fps = 30.0) {
  return Array.from({ length: n }, (_, i) => i / fps);
}

function makeCleanRppgRgb(ts, { rrBpm = 15.0, hrBpm = 72.0, noise = 0.0, chromBpm = null, chromRgb = [0, 0, 0], chromPhase = 0, expGain = 0, dcScale = 1.0, riivScale = 1.0, rsaDepth = 0.048, riavDepth = 0.24, pulseAc = 0.0065 } = {}) {
  const dt = (ts[ts.length - 1] - ts[0]) / Math.max(1, ts.length - 1);
  const wr = (2 * Math.PI * rrBpm) / 60.0;
  const wc = chromBpm ? (2 * Math.PI * chromBpm) / 60.0 : 0.0;
  let cPhase = 0.7;
  let seed = 1337;
  const randn = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    const u1 = Math.max(1e-7, seed / 4294967296);
    seed = (seed * 1664525 + 1013904223) >>> 0;
    const u2 = seed / 4294967296;
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  };
  return ts.map((t) => {
    const rRsa = Math.sin(wr * t + 0.3);
    cPhase += 2 * Math.PI * (hrBpm / 60.0) * (1.0 + rsaDepth * rRsa) * dt;
    const pulse = (Math.sin(cPhase) + 0.32 * Math.sin(2 * cPhase - 0.85)) / 1.15;
    const rRiav = Math.sin(wr * t + 0.15);
    let amp = pulseAc * (1.0 + riavDepth * rRiav);
    let lr = 1.0, lg = 1.0, lb = 1.0;
    if (chromBpm) {
      const sc = Math.sin(wc * t + chromPhase);
      lr += chromRgb[0] * sc;
      lg += chromRgb[1] * sc;
      lb += chromRgb[2] * sc;
      if (expGain > 0) amp *= 1.0 + expGain * sc;
    }
    const riiv = -0.0032 * riivScale * Math.sin(wr * t + 0.2);
    const vr = 185 * dcScale * lr * (1 + 0.45 * riiv + 0.35 * amp * pulse) + (noise ? noise * randn() : 0);
    const vg = 138 * dcScale * lg * (1 + 1.0 * riiv + 1.0 * amp * pulse) + (noise ? noise * randn() : 0);
    const vb = 112 * dcScale * lb * (1 + 0.6 * riiv + 0.55 * amp * pulse) + (noise ? noise * randn() : 0);
    return [Math.max(1, Math.min(255, vr)), Math.max(1, Math.min(255, vg)), Math.max(1, Math.min(255, vb))];
  });
}

function makeBg(ts, { level = 128.0, spillBpm = null, spillRgb = [0, 0, 0], phase = 0, noise = 0.18, seed = 4242 } = {}) {
  const wc = spillBpm ? (2 * Math.PI * spillBpm) / 60.0 : 0.0;
  let st = seed >>> 0;
  const randn = () => {
    st = (st * 1664525 + 1013904223) >>> 0;
    const u1 = Math.max(1e-7, st / 4294967296);
    st = (st * 1664525 + 1013904223) >>> 0;
    const u2 = st / 4294967296;
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  };
  return ts.map((t) => {
    const sc = spillBpm ? Math.sin(wc * t + phase) : 0.0;
    return [
      Math.max(1, Math.min(255, level * 1.02 * (1 + spillRgb[0] * sc) + noise * randn())),
      Math.max(1, Math.min(255, level * 1.0 * (1 + spillRgb[1] * sc) + noise * randn())),
      Math.max(1, Math.min(255, level * 0.96 * (1 + spillRgb[2] * sc) + noise * randn())),
    ];
  });
}

test("browser purity: zero node:* imports, zero require/process/Buffer, and < 20 KB", () => {
  const p = path.join(__dirname, "breath_veto.mjs");
  const src = fs.readFileSync(p, "utf8");
  const bytes = Buffer.byteLength(src, "utf8");
  assert.ok(!/from\s+["']node:/.test(src), "breath_veto.mjs must not import node:*");
  assert.ok(!/\brequire\s*\(/.test(src), "breath_veto.mjs must not call require()");
  assert.ok(!/\bprocess\b|\bBuffer\b/.test(src), "breath_veto.mjs must not reference Node globals");
  assert.ok(!/^\s*import\s+/m.test(src), "breath_veto.mjs must have zero external imports");
  assert.ok(bytes < 20480, `breath_veto.mjs must be < 20480 bytes, got ${bytes}`);
});

test("frozen configs match Python protocol constants", () => {
  assert.deepEqual(FACIAL_ROI_NAMES, ["forehead", "left_cheek", "right_cheek"]);
  assert.equal(DEFAULT_RPPG_CONFIG.resp_min_bpm, 6.0);
  assert.equal(DEFAULT_RPPG_CONFIG.resp_max_bpm, 30.0);
  assert.equal(DEFAULT_FUSION_CONFIG.disagreement_veto_tol_bpm, 2.0);
  assert.equal(DEFAULT_BG_VETO_CONFIG.veto_min_snr_db, 8.5);
  assert.equal(DEFAULT_MULTI_ROI_CONFIG.max_spatial_phase_spread_deg, 35.0);
});

test("bandpass and Goertzel recover pure respiratory tone", () => {
  const ts = makeTs(1801, 30.0);
  const target = 16.5;
  const sig = ts.map((t) => 2.5 + 0.4 * Math.sin(2 * Math.PI * (target / 60) * t) + 0.8 * Math.sin(2 * Math.PI * 1.2 * t));
  const bp = zeroPhaseBandpass(sig, 30.0, 0.1, 0.5);
  const [freqs, powers] = goertzelHannSpectrum(bp, 30.0, 6 / 60, 30 / 60, 0.25 / 60);
  let best = 0;
  for (let i = 1; i < powers.length; i++) if (powers[i] > powers[best]) best = i;
  assert.ok(Math.abs(freqs[best] * 60 - target) <= 0.3);
});

test("clean breathing 8-24 BrPM passes full rPPG + BG + multi-ROI strict veto", () => {
  const ts = makeTs();
  for (const rr of [8.5, 14.0, 19.5, 23.5]) {
    const face = makeCleanRppgRgb(ts, { rrBpm: rr, hrBpm: 74.0 });
    const bg = makeBg(ts, { level: 125.0 });
    const rois = { forehead: face, left_cheek: face, right_cheek: face };
    const out = evaluateBreathWindow({
      timestampsS: ts,
      faceRgb: face,
      bgRgb: bg,
      roiRgbMap: rois,
      motionRes: { bpm: rr, quality: 0.92, reasons: [] },
    });
    assert.ok(out.rppg_consensus.bpm !== null, `consensus abstained at ${rr}`);
    assert.ok(out.fusion_bg_multi_roi_strict_veto.bpm !== null, `combined veto falsely blocked ${rr}`);
    assert.ok(Math.abs(out.fusion_bg_multi_roi_strict_veto.bpm - rr) < 0.75);
  }
});

test("shared sway-chromatic background spill veto blocks 10% and 2% wall spill", () => {
  const ts = makeTs();
  const decoy = 16.0;
  const face = makeCleanRppgRgb(ts, {
    rrBpm: 10.0,
    chromBpm: decoy,
    chromRgb: [0.006, 0.016, -0.01],
    expGain: 0.55,
  });
  const bg10 = makeBg(ts, { level: 130.0, spillBpm: decoy, spillRgb: [0.0006, 0.0016, -0.001] });
  const strict = { bpm: decoy, quality: 0.85, reasons: [], diagnostics: {} };
  const fBg = fuseWithBgRefVeto(strict, ts, bg10, face);
  assert.equal(fBg.bpm, null);
  assert.deepEqual(fBg.reasons, ["bg_ambient_spill_veto"]);

  // Off-frequency achromatic flicker does NOT false-veto clean 10 bpm breathing
  const cleanFace = makeCleanRppgRgb(ts, { rrBpm: 10.0 });
  const bgOff = makeBg(ts, { level: 130.0, spillBpm: 16.0, spillRgb: [0.015, 0.015, 0.015] });
  const evOff = evaluateBackgroundReferenceVeto(ts, bgOff, cleanFace, 10.0);
  assert.equal(evOff.usable, true);
  assert.equal(evOff.veto, false);
});

test("multi-ROI coherence catches phase divergence and specular-gradient static uneven sway", () => {
  const ts = makeTs();
  const decoy = 15.5;
  // Subtype A: phase divergence
  const r1 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.01, 0.022, -0.004], chromPhase: 0.0, expGain: 0.5 });
  const r2 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.012, 0.02, -0.016], chromPhase: 0.25, expGain: 0.5 });
  const r3 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.006, 0.01, -0.008], chromPhase: 2.1, expGain: 0.35 });
  const evA = evaluateMultiRoiCoherence(ts, { forehead: r1, left_cheek: r2, right_cheek: r3 }, decoy);
  assert.equal(evA.usable, true);
  assert.equal(evA.veto, true);
  assert.ok(evA.reasons.includes("multi_roi_phase_divergence"));

  // Subtype B: in-phase specular gradient + chromatic dispersion
  const s1 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.024, 0.028, 0.018], chromPhase: 0.0 });
  const s2 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.008, 0.019, -0.018], chromPhase: 0.15 });
  const s3 = makeCleanRppgRgb(ts, { rrBpm: 10.0, chromBpm: decoy, chromRgb: [0.002, 0.004, -0.003], chromPhase: 0.25 });
  const evB = evaluateMultiRoiCoherence(ts, { forehead: s1, left_cheek: s2, right_cheek: s3 }, decoy);
  assert.equal(evB.usable, true);
  assert.equal(evB.veto, true);
  assert.ok(evB.reasons.includes("multi_roi_specular_gradient_excess"));
  assert.ok(evB.reasons.includes("multi_roi_chromatic_dispersion"));
});

test("structural, usability, dark/saturated/frozen, missing ROI, and NaN/Inf edge cases", () => {
  const ts = makeTs();
  const face = makeCleanRppgRgb(ts, { rrBpm: 15.0 });
  const bg = makeBg(ts);

  // Frozen video
  const frozen = ts.map(() => [180, 135, 110]);
  assert.ok(estimateRppgRiiv(ts, frozen).reasons.includes("frozen_video"));
  assert.equal(evaluateBackgroundReferenceVeto(ts, frozen, face, 15.0).usable, false);

  // Short window, timestamp gap, non-monotonic, dark, saturated, missing ROI
  assert.ok(estimateRppgRiiv(ts.slice(0, 600), face.slice(0, 600)).reasons.includes("short_window"));
  const gapTs = ts.map((t, i) => (i >= 900 ? t + 0.6 : t));
  assert.ok(estimateRppgRiiv(gapTs, face).reasons.includes("timestamp_gap"));
  const badTs = ts.slice();
  badTs[500] = badTs[499];
  assert.ok(estimateRppgRiiv(badTs, face).reasons.includes("nonmonotonic_timestamps"));

  const dark = ts.map((_, i) => [0.5 + 0.01 * Math.sin(i), 0.5, 0.5]);
  assert.ok(extractPosCardiac(ts, dark).reasons.includes("dark_or_empty_roi"));
  const sat = ts.map((_, i) => [253 + 0.05 * Math.sin(i), 253, 253]);
  assert.ok(evaluateBackgroundReferenceVeto(ts, sat, face, 15.0).reasons.includes("bg_roi_saturated"));

  const miss = evaluateMultiRoiCoherence(ts, { forehead: face, left_cheek: face }, 15.0);
  assert.equal(miss.usable, false);
  assert.equal(miss.veto, true);
  assert.deepEqual(miss.reasons, ["missing_facial_roi_right_cheek"]);

  // NaN & Inf safety (no throws, matches Python abstain decisions)
  const nanG = face.map((p, i) => (i === 100 ? [p[0], Number.NaN, p[2]] : p));
  assert.equal(estimateRppgConsensus(ts, nanG).bpm, null);
  const infG = face.map((p, i) => (i === 100 ? [p[0], Number.POSITIVE_INFINITY, p[2]] : p));
  assert.equal(estimateRppgConsensus(ts, infG).bpm, null);
  const negInfG = face.map((p, i) => (i === 100 ? [p[0], Number.NEGATIVE_INFINITY, p[2]] : p));
  assert.equal(estimateRppgRiiv(ts, negInfG).bpm, null);
  assert.deepEqual(estimateRppgRiiv(ts, negInfG).reasons, ["dark_or_empty_roi"]);

  // Strict disagreement veto + fallback ablation
  const strictDis = fuseWithDisagreementVeto({ bpm: 15.0, quality: 0.9 }, { bpm: 10.0, quality: 0.8, diagnostics: { hr_bpm: 72 } }, undefined, false);
  assert.equal(strictDis.bpm, null);
  assert.deepEqual(strictDis.reasons, ["cross_cue_disagreement_veto"]);
  const fb = fuseWithDisagreementVeto({ bpm: 15.0, quality: 0.9 }, { bpm: null, quality: 0, diagnostics: {} }, undefined, true);
  assert.equal(fb.bpm, 15.0);
  assert.equal(fb.diagnostics.fallback_source, "optical_motion");
  const strictAbs = fuseWithBgMultiRoiStrictVeto({ bpm: null, quality: 0, reasons: ["rppg_abstained"], diagnostics: {} }, ts, bg, face, { forehead: face, left_cheek: face, right_cheek: face });
  assert.equal(strictAbs.bpm, null);
  assert.equal(strictAbs.diagnostics.bg_veto_evaluated, false);
  assert.equal(strictAbs.diagnostics.multi_roi_evaluated, false);
});

test("dark-skin low-SNR abstains honestly and 6-30 BrPM bounds + bradycardia behave cleanly", () => {
  const ts = makeTs();
  const darkLowSnr = makeCleanRppgRgb(ts, { rrBpm: 14.0, dcScale: 0.22, pulseAc: 0.0014, noise: 2.0 });
  const cDark = extractPosCardiac(ts, darkLowSnr);
  assert.equal(cDark.valid, false);
  assert.ok(cDark.reasons.includes("low_pulse_snr"));
  assert.equal(estimateRppgConsensus(ts, darkLowSnr).bpm, null);

  // Near-bound breathing (6.5 and 29.0 BrPM) with normal HR=78 bpm
  for (const rr of [6.5, 29.0]) {
    const f = makeCleanRppgRgb(ts, { rrBpm: rr, hrBpm: 78.0 });
    const res = estimateRppgConsensus(ts, f);
    assert.ok(res.bpm !== null, `consensus abstained at ${rr}`);
    assert.ok(Math.abs(res.bpm - rr) < 0.75);
  }

  // Bradycardia beat-Nyquist aliasing (HR=42, RR=24.5 -> RIAV/RSA fold to ~17.5 -> strict veto blocks)
  const fBrady = makeCleanRppgRgb(ts, { rrBpm: 24.5, hrBpm: 42.0 });
  const consB = estimateRppgConsensus(ts, fBrady);
  const fStrict = fuseWithDisagreementVeto({ bpm: 24.5, quality: 0.9, reasons: [] }, consB, undefined, false);
  assert.equal(fStrict.bpm, null);
  assert.deepEqual(fStrict.reasons, ["cross_cue_disagreement_veto"]);
});
