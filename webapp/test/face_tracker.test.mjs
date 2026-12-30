import test from "node:test";
import assert from "node:assert/strict";
import {
  DEFAULT_ROIS,
  FaceTracker,
  detectSkinFace,
  roisFromFaceBox,
} from "../public/face_tracker.mjs";

function makeFrame(width, height, bg = [28, 30, 34]) {
  const rgba = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < width * height; i++) {
    rgba[i * 4] = bg[0];
    rgba[i * 4 + 1] = bg[1];
    rgba[i * 4 + 2] = bg[2];
    rgba[i * 4 + 3] = 255;
  }
  return rgba;
}

function drawEllipse(rgba, width, height, cx, cy, rx, ry, rgb = [182, 134, 102]) {
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const dx = (x - cx) / rx;
      const dy = (y - cy) / ry;
      if (dx * dx + dy * dy <= 1) {
        const idx = (y * width + x) * 4;
        rgba[idx] = rgb[0];
        rgba[idx + 1] = rgb[1];
        rgba[idx + 2] = rgb[2];
        rgba[idx + 3] = 255;
      }
    }
  }
}

function drawRect(rgba, width, height, x0, y0, w, h, rgb) {
  const x1 = Math.min(width, Math.round(x0 + w));
  const y1 = Math.min(height, Math.round(y0 + h));
  for (let y = Math.max(0, Math.round(y0)); y < y1; y++) {
    for (let x = Math.max(0, Math.round(x0)); x < x1; x++) {
      const idx = (y * width + x) * 4;
      rgba[idx] = rgb[0];
      rgba[idx + 1] = rgb[1];
      rgba[idx + 2] = rgb[2];
      rgba[idx + 3] = 255;
    }
  }
}

test("locks onto a centered face oval and places forehead + cheeks inside face bounds", () => {
  const w = 320,
    h = 240;
  const rgba = makeFrame(w, h);
  drawEllipse(rgba, w, h, 160, 110, 46, 62);
  const tracker = new FaceTracker({ faceDetector: null });
  const res = tracker.update(rgba, w, h, 100);
  assert.equal(res.faceLocked, true);
  assert.equal(res.mode, "skin");
  assert.ok(res.faceConfidence > 0.5);
  assert.equal(res.rois.length, 3);
  const [forehead, leftCheek, rightCheek] = res.rois;
  const fhCenterX = forehead[0] + forehead[2] / 2;
  const fhCenterY = forehead[1] + forehead[3] / 2;
  // Forehead sits near horizontal center and upper third of the head oval (y ~ 48..88 / 240 = 0.20..0.37)
  assert.ok(Math.abs(fhCenterX - 0.5) < 0.06, `forehead X=${fhCenterX}`);
  assert.ok(fhCenterY > 0.2 && fhCenterY < 0.4, `forehead Y=${fhCenterY}`);
  // Left & right cheeks sit symmetrically below forehead
  assert.ok(leftCheek[0] + leftCheek[2] < rightCheek[0]);
  assert.ok(leftCheek[1] > forehead[1] + forehead[3]);
});

test("leaning back with exposed neck/chest keeps ROIs locked on head oval, not chin/neck", () => {
  const w = 320,
    h = 240;
  const rgba = makeFrame(w, h);
  // Small leaned-back face shifted upper-right (head top y=34, chin y=114, center x=204, y=74)
  drawEllipse(rgba, w, h, 204, 74, 30, 40, [178, 129, 98]);
  // Connected narrow neck (y=108..148) + wide open-collar chest (y=148..220)
  drawRect(rgba, w, h, 190, 108, 28, 42, [174, 126, 95]);
  drawRect(rgba, w, h, 152, 148, 104, 72, [172, 124, 94]);

  const tracker = new FaceTracker({ faceDetector: null });
  const res = tracker.update(rgba, w, h, 100);
  assert.equal(res.faceLocked, true);
  const [forehead, leftCheek, rightCheek] = res.rois;
  const fhCenterX = forehead[0] + forehead[2] / 2;
  const fhCenterY = forehead[1] + forehead[3] / 2;
  const cheekBottomY = Math.max(
    leftCheek[1] + leftCheek[3],
    rightCheek[1] + rightCheek[3],
  );
  // Forehead X follows shifted head center (~204/320 = 0.6375), NOT centered static 0.50!
  assert.ok(Math.abs(fhCenterX - 204 / w) < 0.08, `forehead X=${fhCenterX}`);
  // Forehead Y sits on the leaned-back forehead (~45..70 / 240 = 0.18..0.30)
  assert.ok(fhCenterY > 0.15 && fhCenterY < 0.34, `forehead Y=${fhCenterY}`);
  // Cheeks stay ABOVE the neck/chest boundary (y < 120/240 = 0.50)
  assert.ok(cheekBottomY < 0.52, `cheek bottom slid to neck: ${cheekBottomY}`);
});

test("tracks side-to-side movement smoothly with temporal template motion measurement", () => {
  const w = 320,
    h = 240;
  const tracker = new FaceTracker({ faceDetector: null });
  let lastX = null;
  let maxMotion = 0;
  for (let i = 0; i < 12; i++) {
    const cx = 120 + i * 7;
    const rgba = makeFrame(w, h);
    drawEllipse(rgba, w, h, cx, 112, 40, 52);
    // Add subtle facial structure so luma template has contrast
    drawRect(rgba, w, h, cx - 18, 98, 12, 6, [60, 48, 42]);
    drawRect(rgba, w, h, cx + 6, 98, 12, 6, [60, 48, 42]);
    const res = tracker.update(rgba, w, h, i * 33);
    assert.equal(res.faceLocked, true);
    const curX = res.faceBox[0] + res.faceBox[2] / 2;
    if (lastX !== null) assert.ok(curX >= lastX - 0.005);
    lastX = curX;
    if (res.motionPx > maxMotion) maxMotion = res.motionPx;
  }
  assert.ok(lastX > 0.56, `expected tracked face to follow right shift, got ${lastX}`);
  assert.ok(maxMotion > 1, `expected non-zero motionPx, got ${maxMotion}`);
});

test("handles dark glasses frames across the eye band without splitting the face", () => {
  const w = 320,
    h = 240;
  const rgba = makeFrame(w, h);
  drawEllipse(rgba, w, h, 160, 116, 44, 58);
  // Thick dark glasses band across eye region (y=102..114)
  drawRect(rgba, w, h, 116, 102, 88, 12, [18, 18, 22]);
  const res = detectSkinFace(rgba, w, h);
  assert.ok(res.faceBox);
  const [forehead, leftCheek] = roisFromFaceBox(res.faceBox);
  // Forehead stays above glasses (y < 102/240 = 0.425) and cheek starts below glasses (y > 114/240 = 0.475)
  assert.ok(forehead[1] + forehead[3] < 0.45);
  assert.ok(leftCheek[1] > 0.46);
});

test("returns faceLocked=false and falls back to centered guides when no face is present", () => {
  const w = 320,
    h = 240;
  const rgba = makeFrame(w, h, [40, 42, 46]);
  const tracker = new FaceTracker({ faceDetector: null });
  const res = tracker.update(rgba, w, h, 100);
  assert.equal(res.faceLocked, false);
  assert.equal(res.skinPresent, false);
  assert.equal(res.mode, "guide");
  assert.deepEqual(res.rois, DEFAULT_ROIS.map((r) => [...r]));
});

test("uses native FaceDetector when available and flags multiple faces", async () => {
  const w = 320,
    h = 240;
  let calls = 0;
  const fakeDetector = {
    async detect() {
      calls++;
      if (calls === 1) {
        return [{ boundingBox: { x: 80, y: 40, width: 100, height: 120 } }];
      }
      return [
        { boundingBox: { x: 40, y: 40, width: 90, height: 110 } },
        { boundingBox: { x: 180, y: 45, width: 90, height: 110 } },
      ];
    },
  };
  const tracker = new FaceTracker({ faceDetector: fakeDetector });
  const rgba = makeFrame(w, h, [30, 30, 30]);
  const source = { videoWidth: w, videoHeight: h };
  tracker.update(rgba, w, h, 0, source);
  await new Promise((r) => setTimeout(r, 10));
  const locked = tracker.update(rgba, w, h, 50, source);
  assert.equal(locked.mode, "native");
  assert.equal(locked.faceLocked, true);
  assert.equal(locked.multipleFaces, false);
  assert.ok(Math.abs(locked.faceBox[0] - 80 / w) < 0.01);

  tracker.update(rgba, w, h, 250, source);
  await new Promise((r) => setTimeout(r, 10));
  const multi = tracker.update(rgba, w, h, 280, source);
  assert.equal(multi.multipleFaces, true);
});
