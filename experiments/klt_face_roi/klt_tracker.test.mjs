import test from "node:test";
import assert from "node:assert/strict";
import { FACE_ROI_LAYOUT, KltFaceRoiTracker, boxIoU } from "./klt_tracker.mjs";
import {
  SKIN_PRESETS,
  createSyntheticScene,
  groundTruthFromPose,
  polygonIoU,
  renderSyntheticFrame,
  runBenchmarks,
} from "./synthetic_face_bench.mjs";

test("API alignment: FACE_ROI_LAYOUT matches webapp/public/face_tracker.mjs geometry", () => {
  assert.equal(FACE_ROI_LAYOUT.length, 3);
  assert.deepEqual(FACE_ROI_LAYOUT[0], [0.28, 0.14, 0.44, 0.19]); // forehead
  assert.deepEqual(FACE_ROI_LAYOUT[1], [0.15, 0.54, 0.26, 0.18]); // leftCheek
  assert.deepEqual(FACE_ROI_LAYOUT[2], [0.59, 0.54, 0.26, 0.18]); // rightCheek
  assert.equal(boxIoU([0.2, 0.2, 0.4, 0.4], [0.2, 0.2, 0.4, 0.4]), 1);
  assert.equal(boxIoU([0.0, 0.0, 0.2, 0.2], [0.5, 0.5, 0.2, 0.2]), 0);
});

test("Idle, invalid inputs, and reset() fail closed cleanly", () => {
  const tracker = new KltFaceRoiTracker();
  const empty = new Uint8ClampedArray(320 * 240 * 4);
  const rIdle = tracker.update(empty, 320, 240, 0, null);
  assert.equal(rIdle.state, "idle");
  assert.equal(rIdle.rois, null);

  const rNull = tracker.update(null, 320, 240, 33, { faceBox: [0.3, 0.2, 0.35, 0.5] });
  assert.equal(rNull.state, "tracking_lost");
  assert.equal(rNull.reason, "blank_frame");

  const rBlank = tracker.update(empty, 320, 240, 66, { faceBox: [0.3, 0.2, 0.35, 0.5] });
  assert.equal(rBlank.state, "tracking_lost");
  assert.equal(rBlank.reason, "blank_frame");

  tracker.reset();
  const rAfterReset = tracker.update(empty, 320, 240, 100, null);
  assert.equal(rAfterReset.state, "idle");
});

test("Supports both Float32 luma and RGBA inputs at 640x480 with sub-pixel tracking", () => {
  const w = 640, h = 480;
  const scene = createSyntheticScene({ width: w, height: h, seed: 77, skin: SKIN_PRESETS.fst_3_4 });
  const tracker = new KltFaceRoiTracker();
  const rgba = new Uint8ClampedArray(w * h * 4);
  const luma = new Float32Array(w * h);

  for (let f = 0; f < 30; f++) {
    const t = f / 30;
    const pose = {
      cx: w * 0.5 + 32 * Math.sin(2 * Math.PI * 0.4 * t),
      cy: h * 0.5 + 16 * Math.sin(2 * Math.PI * 0.5 * t),
      baseW: w * 0.34,
      baseH: h * 0.54,
      scale: 1 + 0.1 * Math.sin(2 * Math.PI * 0.35 * t),
      rollRad: ((8 * Math.PI) / 180) * Math.sin(2 * Math.PI * 0.45 * t),
    };
    const gt = groundTruthFromPose(pose, w, h);
    renderSyntheticFrame(scene, pose, { out: rgba, frameIdx: f, noiseSigma: 1.0 });
    for (let i = 0, p = 0; i < luma.length; i++, p += 4) {
      luma[i] = 0.299 * rgba[p] + 0.587 * rgba[p + 1] + 0.114 * rgba[p + 2];
    }
    const kf = f % 10 === 0 ? { faceBox: gt.faceBox } : null;
    const res = tracker.update(luma, w, h, t * 1000, kf);
    assert.equal(res.state, "tracking", `lost track at frame ${f}: ${res.reason}`);
    assert.equal(res.rois.length, 3);
    assert.ok(polygonIoU(res.forehead.polygon, gt.forehead.polygon) >= 0.9);
  }
});

test("5-point landmark keyframe initialization tracks non-zero initial roll accurately", () => {
  const w = 320, h = 240;
  const scene = createSyntheticScene({ width: w, height: h, seed: 88, skin: SKIN_PRESETS.fst_5_6, glasses: true });
  const tracker = new KltFaceRoiTracker();
  const rgba = new Uint8ClampedArray(w * h * 4);

  for (let f = 0; f < 30; f++) {
    const t = f / 30;
    const pose = {
      cx: w * 0.5 + 14 * Math.sin(2 * Math.PI * 0.4 * t),
      cy: h * 0.5 + 8 * Math.cos(2 * Math.PI * 0.3 * t) - 8,
      baseW: w * 0.34,
      baseH: h * 0.54,
      scale: 1.04 + 0.08 * Math.sin(2 * Math.PI * 0.35 * t),
      rollRad: ((-10 + 18 * t) * Math.PI) / 180,
    };
    const gt = groundTruthFromPose(pose, w, h);
    renderSyntheticFrame(scene, pose, { out: rgba, frameIdx: f, noiseSigma: 1.0 });
    const kf = f % 10 === 0 ? { faceBox: gt.faceBox, landmarks: gt.landmarks } : null;
    const res = tracker.update(rgba, w, h, t * 1000, kf);
    assert.equal(res.state, "tracking", `lost track at frame ${f}: ${res.reason}`);
    const rollErrDeg = (Math.abs(res.pose.rollRad - pose.rollRad) * 180) / Math.PI;
    assert.ok(rollErrDeg < 2.0, `roll error ${rollErrDeg.toFixed(2)} deg >= 2.0 at frame ${f}`);
  }
});

test("Fail-closed seat swap even when a detector keyframe arrives on the exact swap frame", () => {
  const w = 320, h = 240;
  const sceneA = createSyntheticScene({ width: w, height: h, seed: 11, skin: SKIN_PRESETS.fst_1_2 });
  const sceneB = createSyntheticScene({ width: w, height: h, seed: 99, skin: SKIN_PRESETS.fst_5_6 });
  const tracker = new KltFaceRoiTracker();
  const rgba = new Uint8ClampedArray(w * h * 4);
  const pose = { cx: w * 0.5, cy: h * 0.5, baseW: w * 0.34, baseH: h * 0.54, scale: 1, rollRad: 0 };
  const gt = groundTruthFromPose(pose, w, h);

  for (let f = 0; f < 10; f++) {
    renderSyntheticFrame(sceneA, pose, { out: rgba, frameIdx: f, noiseSigma: 0.8 });
    const r = tracker.update(rgba, w, h, (f * 1000) / 30, f === 0 ? { faceBox: gt.faceBox } : null);
    assert.equal(r.state, "tracking");
  }
  // Instant seat swap to Person B on frame 10 WITH a same-box keyframe: must fail closed!
  renderSyntheticFrame(sceneB, pose, { out: rgba, frameIdx: 10, noiseSigma: 0.8 });
  const swapRes = tracker.update(rgba, w, h, (10 * 1000) / 30, { faceBox: gt.faceBox });
  assert.equal(swapRes.state, "tracking_lost");
  assert.equal(swapRes.rois, null);
});

test("Preregistered G1-G6 benchmark gates all pass", () => {
  const res = runBenchmarks();
  assert.equal(res.g1.pass, true, `G1 failed: ${JSON.stringify(res.g1)}`);
  assert.ok(res.g1.rawBytes < 20000, `G1 rawBytes ${res.g1.rawBytes} >= 20000`);
  assert.equal(res.g2.pass, true, `G2 failed: ${JSON.stringify(res.g2)}`);
  assert.equal(res.g3.pass, true, `G3 failed: ${JSON.stringify(res.g3)}`);
  assert.equal(res.g4.pass, true, `G4 failed: ${JSON.stringify(res.g4)}`);
  assert.equal(res.g5.pass, true, `G5 failed: ${JSON.stringify(res.g5)}`);
  assert.equal(res.g6.pass, true, `G6 failed: ${JSON.stringify(res.g6)}`);
  assert.equal(res.allPassed, true);
});
