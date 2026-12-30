import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import {
  CG_THRESHOLDS_CALIBRATED,
  CG_THRESHOLDS_VERBATIM,
  buildCoachingHint,
  detectAwbStep,
  estimateHrAndSnr,
  evaluateCaptureGates,
  extractObservables,
  gMinusRTrace,
  posTrace,
} from './cg_gate.mjs';

const N = 600;
const FPS = 30.0;

function makeWindow({
  hrBpm = 75.0,
  dc = [120, 100, 90],
  bgDc = [70, 70, 70],
  bvpAmp = 0.004,
  noiseG = 0.0005,
  noiseB = 0.0005,
  scrAmp = 0.0,
  scrBpm = 115.0,
  bgScrGain = 0.85,
  fClip = [0, 0, 0],
  splitStatic = 0.0,
  splitDyn = 0.0,
  slowBgAmp = 0.0,
  awbStepAt = -1,
  n = N,
} = {}) {
  let state = 1337;
  const randn = () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const u1 = Math.max(1e-12, state / 4294967296);
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0;
    const u2 = state / 4294967296;
    return Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
  };
  const fHr = hrBpm / 60;
  const fScr = scrBpm / 60;
  const roisMasked = [];
  for (let r = 0; r < 3; r++) {
    const rr = new Float64Array(n);
    const gg = new Float64Array(n);
    const bb = new Float64Array(n);
    const sMulR = r === 1 ? Math.exp(0.5 * splitStatic) : r === 2 ? Math.exp(-0.5 * splitStatic) : 1;
    const sMulB = r === 1 ? Math.exp(-0.5 * splitStatic) : r === 2 ? Math.exp(0.5 * splitStatic) : 1;
    for (let t = 0; t < n; t++) {
      const sec = t / FPS;
      const bvp = Math.sin(2 * Math.PI * fHr * sec);
      const m1 = scrAmp * Math.sin(2 * Math.PI * fScr * sec);
      const m2 = 0.55 * scrAmp * Math.cos(2 * Math.PI * fScr * sec + 0.3);
      const sd = r === 1 ? splitDyn * Math.sin(2 * Math.PI * fScr * sec) : 0;
      const stepR = awbStepAt >= 0 && t >= awbStepAt ? 1.06 : 1.0;
      rr[t] = Math.min(255, Math.max(1, dc[0] * sMulR * stepR * (1 - 0.35 * bvpAmp * bvp + randn() * noiseG) * (1 - 0.25 * m1 + 0.55 * m2 + sd)));
      gg[t] = Math.min(255, Math.max(1, dc[1] * (1 - bvpAmp * bvp + randn() * noiseG) * (1 + 0.65 * m1 - 0.1 * m2)));
      bb[t] = Math.min(255, Math.max(1, dc[2] * sMulB * (1 - 0.5 * bvpAmp * bvp + randn() * noiseB) * (1 - 0.4 * m1 - 0.45 * m2 - sd)));
    }
    roisMasked.push([rr, gg, bb]);
  }
  const bgPatches = [];
  for (let k = 0; k < 2; k++) {
    const br = new Float64Array(n);
    const bg = new Float64Array(n);
    const bb = new Float64Array(n);
    for (let t = 0; t < n; t++) {
      const sec = t / FPS;
      const m1 = scrAmp * bgScrGain * Math.sin(2 * Math.PI * fScr * sec);
      const m2 = 0.55 * scrAmp * bgScrGain * Math.cos(2 * Math.PI * fScr * sec + 0.3);
      const slow = slowBgAmp * Math.sin(2 * Math.PI * 0.18 * sec);
      br[t] = Math.min(255, Math.max(1, bgDc[0] * (1 - 0.25 * m1 + 0.55 * m2 + slow + randn() * 0.0003)));
      bg[t] = Math.min(255, Math.max(1, bgDc[1] * (1 + 0.65 * m1 - 0.1 * m2 - 0.3 * slow + randn() * 0.0003)));
      bb[t] = Math.min(255, Math.max(1, bgDc[2] * (1 - 0.4 * m1 - 0.45 * m2 - 0.5 * slow + randn() * 0.0003)));
    }
    bgPatches.push([br, bg, bb]);
  }
  return { roisMasked, bgPatches, fClip, fps: FPS };
}

test('P3 bundle size < 16 KB and zero external dependencies', () => {
  const path = fileURLToPath(new URL('./cg_gate.mjs', import.meta.url));
  const src = fs.readFileSync(path, 'utf8');
  const bytes = Buffer.byteLength(src, 'utf8');
  assert.ok(bytes < 16384, `Expected cg_gate.mjs < 16384 B, got ${bytes} B`);
  assert.ok(bytes < 16000, `Expected cg_gate.mjs < 16000 B, got ${bytes} B`);
  assert.equal(/\bimport\s+/.test(src), false, 'cg_gate.mjs must have zero imports/dependencies');
  assert.equal(/\brequire\s*\(/.test(src), false, 'cg_gate.mjs must not use require()');
});

test('Thresholds are frozen and expose skin-tone-safe calibrated vs verbatim defaults', () => {
  assert.ok(Object.isFrozen(CG_THRESHOLDS_CALIBRATED));
  assert.ok(Object.isFrozen(CG_THRESHOLDS_VERBATIM));
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg1HardY, 26);
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg1JointSigmaHfG, 0.0028);
  assert.equal(CG_THRESHOLDS_CALIBRATED.cg6FaceLumaFloor, 28);
  assert.equal(CG_THRESHOLDS_VERBATIM.cg1HardY, 45);
  assert.equal(CG_THRESHOLDS_VERBATIM.cg1JointSigmaHfG, null);
});

test('DSP primitives: posTrace, gMinusRTrace, estimateHrAndSnr, detectAwbStep', () => {
  const wd = makeWindow({ hrBpm: 82.5, noiseG: 0.0002, noiseB: 0.0002 });
  const [r, g, b] = wd.roisMasked[0];
  const p = posTrace(r, g, b);
  const gr = gMinusRTrace(r, g);
  assert.equal(p.length, N);
  assert.equal(gr.length, N);
  const est = estimateHrAndSnr(p);
  assert.ok(Math.abs(est.bpm - 82.5) < 0.5, `Expected ~82.5 BPM, got ${est.bpm}`);
  assert.ok(est.snrDb > 12, `Expected SNR > 12 dB, got ${est.snrDb}`);
  assert.equal(detectAwbStep(wd.roisMasked), false);

  const stepWd = makeWindow({ awbStepAt: 300 });
  assert.equal(detectAwbStep(stepWd.roisMasked), true);
  assert.equal(detectAwbStep([[[NaN], [100], [90]], [[100], [100], [90]], [[100], [100], [90]]]), false);
  assert.equal(detectAwbStep([[[NaN, 1, 2, 3, 4, 5], [1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1]], [[1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1]], [[1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1]]]), true);
});

test('CG1 fairness: calibrated passes well-lit FST V-VI while verbatim rejects, both block dim high-ISO', () => {
  const wellLitDarkSkin = makeWindow({ dc: [44, 37, 27], bgDc: [14, 14, 14], noiseG: 0.0011, noiseB: 0.0014 });
  const cal = evaluateCaptureGates(wellLitDarkSkin, { policy: 'calibrated' });
  const verb = evaluateCaptureGates(wellLitDarkSkin, { policy: 'verbatim' });
  assert.equal(cal.accepted, true);
  assert.equal(cal.gates.cg1.pass, true);
  assert.ok(cal.uxAdvisories.includes('recommend_light_theme'));
  assert.equal(verb.accepted, false);
  assert.ok(verb.reasons.includes('low_light'));

  const dimHighIsoDarkSkin = makeWindow({ dc: [36, 30, 22], bgDc: [9, 9, 9], noiseG: 0.0045, noiseB: 0.006 });
  const calDim = evaluateCaptureGates(dimHighIsoDarkSkin, { policy: 'calibrated' });
  assert.equal(calDim.accepted, false);
  assert.ok(calDim.reasons.includes('low_light'));
});

test('CG2 forehead-only glare drop vs multi-ROI eyeglasses clipping abstain', () => {
  const fhDrop = makeWindow({ fClip: [0.42, 0.02, 0.02] });
  const resDrop = evaluateCaptureGates(fhDrop);
  assert.equal(resDrop.accepted, true);
  assert.equal(resDrop.droppedForehead, true);
  assert.equal(resDrop.gates.cg2.droppedForehead, true);
  assert.ok(resDrop.uxAdvisories.includes('reduce_glare'));
  assert.equal(resDrop.coachingHint.severity, 'warn');

  const clipAbstain = makeWindow({ fClip: [0.25, 0.28, 0.30] });
  const resClip = evaluateCaptureGates(clipAbstain);
  assert.equal(resClip.accepted, false);
  assert.ok(resClip.reasons.includes('specular_clip'));
  assert.equal(resClip.gates.cg2.pass, false);
});

test('CG3 Tier 1 warm adapt vs Tier 2 extreme colored abstain', () => {
  const warm = makeWindow({ dc: [185, 100, 48], noiseB: 0.002 });
  const resWarm = evaluateCaptureGates(warm);
  assert.equal(resWarm.accepted, true);
  assert.equal(resWarm.adaptiveMode, 'cg3_tier1_pos_plus_gr');
  assert.equal(resWarm.gates.cg3.tier, 1);
  assert.ok(resWarm.uxAdvisories.includes('pause_night_shift'));

  const red = makeWindow({ dc: [250, 90, 25] });
  const resRed = evaluateCaptureGates(red);
  assert.equal(resRed.accepted, false);
  assert.ok(resRed.reasons.includes('spectral_tilt'));
  assert.equal(resRed.gates.cg3.tier, 2);
});

test('CG4 catches 0.5% chromatic screen swing and ignores slow out-of-band BG drift', () => {
  const glow05 = makeWindow({ dc: [95, 80, 72], bgDc: [15, 15, 15], scrAmp: 0.005, scrBpm: 120 });
  const resGlow = evaluateCaptureGates(glow05);
  assert.equal(resGlow.accepted, false);
  assert.ok(resGlow.reasons.includes('monitor_glow'));
  assert.equal(resGlow.gates.cg4.pass, false);

  const slowDrift = makeWindow({ slowBgAmp: 0.025 });
  const resSlow = evaluateCaptureGates(slowDrift);
  assert.equal(resSlow.accepted, true);
  assert.equal(resSlow.gates.cg4.pass, true);
});

test('CG5 catches split-screen static and dynamic gradients', () => {
  const split = makeWindow({ splitStatic: 0.30, splitDyn: 0.006 });
  const res = evaluateCaptureGates(split);
  assert.equal(res.accepted, false);
  assert.ok(res.reasons.includes('spatial_lighting_gradient'));
  assert.equal(res.gates.cg5.pass, false);
});

test('Adversarial malformed inputs fail closed without throwing (NaN, Inf, zero-length, short, missing)', () => {
  const badCases = [
    null,
    undefined,
    {},
    { roisMasked: [], bgPatches: [] },
    { roisMasked: [[[], [], []], [[], [], []], [[], [], []]], bgPatches: [[[], [], []], [[], [], []]] },
    makeWindow({ n: 20 }),
    (() => { const w = makeWindow(); w.roisMasked[0][0][10] = NaN; return w; })(),
    (() => { const w = makeWindow(); w.roisMasked[1][2][50] = Infinity; return w; })(),
    (() => { const w = makeWindow(); w.bgPatches[0][1][100] = -Infinity; return w; })(),
    (() => { const w = makeWindow(); w.fClip = [NaN, 0, 0]; return w; })(),
    (() => { const w = makeWindow(); w.fps = 0; return w; })(),
    (() => { const w = makeWindow(); w.fps = NaN; return w; })(),
  ];
  for (const bc of badCases) {
    const res = evaluateCaptureGates(bc);
    assert.equal(res.accepted, false);
    assert.equal(res.invalidInput, true);
    assert.equal(res.bpm, null);
    assert.ok(Number.isFinite(res.snrDb));
    assert.deepEqual(res.reasons, ['invalid_input']);
    assert.equal(res.gates.cg1.pass, false);
    assert.equal(res.gates.cg6.pass, true);
    assert.equal(res.coachingHint.severity, 'block');
  }
});

test('Clipped 0 and 255 channels run cleanly with finite observables', () => {
  const zeros = makeWindow({ dc: [0, 0, 0], bgDc: [0, 0, 0] });
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) zeros.roisMasked[r][c].fill(0);
  for (let k = 0; k < 2; k++) for (let c = 0; c < 3; c++) zeros.bgPatches[k][c].fill(0);
  const res0 = evaluateCaptureGates(zeros);
  assert.equal(res0.invalidInput, false);
  assert.equal(res0.accepted, false);
  assert.ok(res0.reasons.includes('low_light'));
  assert.ok(Number.isFinite(res0.observables.yFace));

  const max255 = makeWindow();
  for (let r = 0; r < 3; r++) for (let c = 0; c < 3; c++) max255.roisMasked[r][c].fill(255);
  const res255 = evaluateCaptureGates(max255);
  assert.equal(res255.invalidInput, false);
  assert.equal(res255.observables.muG[0], 255);
});

test('Supports {r, g, b} object channels, rois alias, custom thresholds, and coaching hints', () => {
  const wd = makeWindow({ hrBpm: 72 });
  const objWd = {
    rois: wd.roisMasked.map(([r, g, b]) => ({ r, g, b })),
    bgPatches: wd.bgPatches.map(([r, g, b]) => ({ r, g, b })),
  };
  const r1 = evaluateCaptureGates(wd);
  const r2 = evaluateCaptureGates(objWd);
  assert.equal(r1.accepted, r2.accepted);
  assert.ok(Math.abs(r1.bpm - r2.bpm) < 1e-12);
  assert.equal(r1.coachingHint.severity, 'ok');
  const h = buildCoachingHint({ accepted: false, reasons: ['monitor_glow'], uxAdvisories: ['keep_screen_static'] });
  assert.equal(h.severity, 'block');
  assert.ok(h.tags.includes('monitor_glow'));
});

test('P3 median evaluation latency < 0.5 ms per 20 s window (single-threaded)', () => {
  const wd = makeWindow({ hrBpm: 74.0 });
  for (let i = 0; i < 60; i++) evaluateCaptureGates(wd);
  const times = [];
  for (let i = 0; i < 200; i++) {
    const t0 = performance.now();
    evaluateCaptureGates(wd);
    times.push(performance.now() - t0);
  }
  times.sort((a, b) => a - b);
  const p50 = times[Math.floor(times.length * 0.5)];
  assert.ok(p50 < 0.5, `Expected p50 < 0.5 ms, got ${p50.toFixed(4)} ms`);
});
