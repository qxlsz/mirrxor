// Browser-local camera capture with automatic face/forehead/cheek ROI tracking,
// opt-in 30 Hz KLT optical-flow ROI tracking, shared single-pass non-skin background
// sampling for LED PWM flicker veto (V1-V4) and calibrated CG1-CG6 screen-glow
// preflight, capture-quality telemetry, and float32 rPPG model inference.
// Zero frame storage, zero external network access.
import {
  DEFAULT_ROIS,
  FaceTracker,
  detectSkinFace,
  skinProbability,
} from "./face_tracker.mjs";
import { KltFaceRoiTracker } from "./klt_tracker.mjs";
import { ModelRuntime, WINDOW_SAMPLES } from "./model_runtime.mjs";
import {
  N_RS_ROWS,
  evaluateFlickerPreflight,
  median,
} from "./flicker_veto.mjs";
import { evaluateCaptureGates } from "./cg_gate.mjs";

const GAP = 550;
const FALLBACK_SIZE = 160;
const MAX_ANALYSIS_W = 320;
const MAX_ANALYSIS_H = 240;
const KLT_KEYFRAME_INTERVAL_MS = 330;
const PATCH_NAMES = Object.freeze(["L1", "R1", "L2", "R2"]);
const MIN_RS_ROW_PIXELS = 8;
const RS_SUM_SCRATCH = new Float64Array(N_RS_ROWS);
const RS_VALID_SCRATCH = new Int32Array(N_RS_ROWS);

function mapKltLossReason(reason) {
  if (reason === "scene_cut") return "cut";
  if (reason === "occlusion" || reason === "blank_frame") return "no_face";
  return "motion";
}

function resetKltState(kltState, tracker) {
  kltState.tracker?.reset();
  tracker?.reset();
  kltState.active = false;
  kltState.lastBox = null;
  kltState.lastKfMs = -Infinity;
}

function updateTrack(pixels, width, height, tracker, kltState, nowMs, video) {
  const enabled = kltState.isEnabled();
  if (!enabled) {
    if (kltState.wasEnabled) {
      kltState.tracker?.reset();
      kltState.active = false;
      kltState.lastBox = null;
      kltState.lastKfMs = -Infinity;
      kltState.wasEnabled = false;
    }
    const track = tracker.update(pixels, width, height, nowMs, video);
    return {
      track: {
        ...track,
        kltEnabled: false,
        trackerResets: kltState.resets,
      },
      kltLossReason: null,
    };
  }

  kltState.wasEnabled = true;
  if (!kltState.tracker) kltState.tracker = new KltFaceRoiTracker();
  const klt = kltState.tracker;

  if (kltState.active) {
    let kf = null;
    if (nowMs - kltState.lastKfMs >= KLT_KEYFRAME_INTERVAL_MS) {
      kltState.lastKfMs = nowMs;
      if (tracker instanceof FaceTracker && !tracker._detector) {
        const det = detectSkinFace(pixels, width, height, kltState.lastBox);
        if (det.multipleFaces) {
          kltState.resets += 1;
          resetKltState(kltState, tracker);
          return {
            track: {
              rois: DEFAULT_ROIS.map((r) => [...r]),
              faceBox: null,
              faceLocked: false,
              skinPresent: false,
              faceConfidence: 0,
              motionPx: 0,
              multipleFaces: true,
              mode: "klt",
              kltEnabled: true,
              kltState: "tracking_lost",
              kltReason: "multiple_faces",
              trackerResets: kltState.resets,
            },
            kltLossReason: "multiple_faces",
          };
        }
        if (det.faceBox) kf = { faceBox: det.faceBox };
      } else {
        const det = tracker.update(pixels, width, height, nowMs, video);
        if (det.multipleFaces) {
          kltState.resets += 1;
          resetKltState(kltState, tracker);
          return {
            track: {
              rois: DEFAULT_ROIS.map((r) => [...r]),
              faceBox: null,
              faceLocked: false,
              skinPresent: false,
              faceConfidence: 0,
              motionPx: 0,
              multipleFaces: true,
              mode: "klt",
              kltEnabled: true,
              kltState: "tracking_lost",
              kltReason: "multiple_faces",
              trackerResets: kltState.resets,
            },
            kltLossReason: "multiple_faces",
          };
        }
        if (det.faceLocked && det.faceBox) kf = { faceBox: det.faceBox };
      }
    }

    const kltRes = klt.update(pixels, width, height, nowMs, kf);
    if (kltRes.state === "tracking" && kltRes.rois) {
      kltState.lastBox = kltRes.faceBox;
      return {
        track: {
          rois: kltRes.rois,
          faceBox: kltRes.faceBox,
          faceLocked: true,
          skinPresent: true,
          faceConfidence: kltRes.confidence,
          motionPx: kltRes.motionPx,
          multipleFaces: false,
          mode: "klt",
          kltEnabled: true,
          kltState: "tracking",
          kltInliers: kltRes.inlierCount,
          trackerResets: kltState.resets,
        },
        kltLossReason: null,
      };
    }

    // Fail closed on occlusion, blank frame, low inliers, or seat swap / scene cut:
    // drop ROI lock immediately with zero background drift and increment tracker resets.
    kltState.resets += 1;
    resetKltState(kltState, tracker);
    return {
      track: {
        rois: DEFAULT_ROIS.map((r) => [...r]),
        faceBox: null,
        faceLocked: false,
        skinPresent: false,
        faceConfidence: 0,
        motionPx: 0,
        multipleFaces: false,
        mode: "klt",
        kltEnabled: true,
        kltState: "tracking_lost",
        kltReason: kltRes.reason || "occlusion",
        trackerResets: kltState.resets,
      },
      kltLossReason: mapKltLossReason(kltRes.reason),
    };
  }

  // Acquisition path: detect a face keyframe and lock KLT when facial texture supports it.
  const base = tracker.update(pixels, width, height, nowMs, video);
  if (
    !base.multipleFaces &&
    base.faceLocked &&
    base.faceBox &&
    nowMs - kltState.lastKfMs >= KLT_KEYFRAME_INTERVAL_MS
  ) {
    kltState.lastKfMs = nowMs;
    const kltRes = klt.update(pixels, width, height, nowMs, {
      faceBox: base.faceBox,
    });
    if (kltRes.state === "tracking" && kltRes.rois) {
      kltState.active = true;
      kltState.lastBox = kltRes.faceBox;
      return {
        track: {
          rois: kltRes.rois,
          faceBox: kltRes.faceBox,
          faceLocked: true,
          skinPresent: true,
          faceConfidence: kltRes.confidence,
          motionPx: kltRes.motionPx,
          multipleFaces: false,
          mode: "klt",
          kltEnabled: true,
          kltState: "tracking",
          kltInliers: kltRes.inlierCount,
          trackerResets: kltState.resets,
        },
        kltLossReason: null,
      };
    }
    klt.reset();
  }

  return {
    track: {
      ...base,
      kltEnabled: true,
      kltState: "idle",
      trackerResets: kltState.resets,
    },
    kltLossReason: null,
  };
}

function analysisSize(video) {
  const vw = video?.videoWidth || 0;
  const vh = video?.videoHeight || 0;
  if (vw <= 0 || vh <= 0) return [FALLBACK_SIZE, FALLBACK_SIZE];
  const scale = Math.min(1, MAX_ANALYSIS_W / vw, MAX_ANALYSIS_H / vh);
  return [
    Math.max(64, Math.round(vw * scale)),
    Math.max(64, Math.round(vh * scale)),
  ];
}

function pixelLuma(pixels, idx) {
  return 0.299 * pixels[idx] + 0.587 * pixels[idx + 1] + 0.114 * pixels[idx + 2];
}

function makePatchAcc() {
  return {
    total: 0,
    clipped: 0,
    skin: 0,
    valid: 0,
    sumR: 0,
    sumG: 0,
    sumB: 0,
    sumY: 0,
    allR: 0,
    allG: 0,
    allB: 0,
    allY: 0,
  };
}

function patchSobelMax(pixels, width, height, x0, y0, x1, y1) {
  const pw = x1 - x0;
  const ph = y1 - y0;
  if (pw < 4 || ph < 4) return 0;
  let sobelMaxGrad = 0;
  const step = pw * ph > 900 ? 2 : 1;
  const xMin = Math.max(1, x0 + 1);
  const xMax = Math.min(width - 2, x1 - 2);
  const yMin = Math.max(1, y0 + 1);
  const yMax = Math.min(height - 2, y1 - 2);
  for (let y = yMin; y <= yMax; y += step) {
    const rm1 = (y - 1) * width;
    const r0 = y * width;
    const rp1 = (y + 1) * width;
    for (let x = xMin; x <= xMax; x += step) {
      const ytl = pixelLuma(pixels, (rm1 + x - 1) * 4);
      const ytm = pixelLuma(pixels, (rm1 + x) * 4);
      const ytr = pixelLuma(pixels, (rm1 + x + 1) * 4);
      const yml = pixelLuma(pixels, (r0 + x - 1) * 4);
      const ymr = pixelLuma(pixels, (r0 + x + 1) * 4);
      const ybl = pixelLuma(pixels, (rp1 + x - 1) * 4);
      const ybm = pixelLuma(pixels, (rp1 + x) * 4);
      const ybr = pixelLuma(pixels, (rp1 + x + 1) * 4);
      const gx = ytr + 2 * ymr + ybr - (ytl + 2 * yml + ybl);
      const gy = ybl + 2 * ybm + ybr - (ytl + 2 * ytm + ytr);
      const grad = Math.hypot(gx, gy) * 0.25;
      if (grad > sobelMaxGrad) sobelMaxGrad = grad;
    }
  }
  return sobelMaxGrad;
}

function finalizePatch(acc, enabled, pixels, width, height, x0, y0, x1, y1) {
  if (!enabled || acc.total === 0) {
    return {
      rgb: [0, 0, 0],
      yMean: 0,
      clippedFrac: 1,
      skinFrac: 0,
      sobelMaxGrad: 0,
      validPixelCount: 0,
    };
  }
  const denom = acc.valid > 0 ? acc.valid : acc.total;
  return {
    rgb:
      acc.valid > 0
        ? [acc.sumR / denom, acc.sumG / denom, acc.sumB / denom]
        : [acc.allR / denom, acc.allG / denom, acc.allB / denom],
    yMean: (acc.valid > 0 ? acc.sumY : acc.allY) / denom,
    clippedFrac: acc.clipped / acc.total,
    skinFrac: acc.skin / acc.total,
    sobelMaxGrad: patchSobelMax(pixels, width, height, x0, y0, x1, y1),
    validPixelCount: acc.valid,
  };
}

// Single-pass non-skin background-strip extractor shared across flicker_veto (L1/R1/L2/R2
// patches + 32-bin RS row luma), cg_gate (left/right non-skin RGB strips + margin visibility),
// and ModelRuntime (4-column green background scalar). Zero redundant canvas reads.
export function sampleBackgroundStrips(pixels, width, height, track) {
  const rois = track?.rois?.length === 3 ? track.rois : DEFAULT_ROIS;
  const roiMinX = Math.min(rois[0][0], rois[1][0], rois[2][0]);
  const roiMaxX = Math.max(
    rois[0][0] + rois[0][2],
    rois[1][0] + rois[1][2],
    rois[2][0] + rois[2][2],
  );
  let faceLeft = Math.max(0, roiMinX - 0.1);
  let faceRight = Math.min(1, roiMaxX + 0.1);
  if (
    track?.faceLocked &&
    Array.isArray(track.faceBox) &&
    track.faceBox.length === 4
  ) {
    faceLeft = Math.min(track.faceBox[0], roiMinX);
    faceRight = Math.max(track.faceBox[0] + track.faceBox[2], roiMaxX);
  }

  const margin = 0.04;
  const leftX0 = Math.max(0, Math.round(0.02 * width));
  const leftX1 = Math.max(
    leftX0,
    Math.min(width, Math.round(Math.min(0.24, faceLeft - margin) * width)),
  );
  const rightX0 = Math.max(
    0,
    Math.min(width, Math.round(Math.max(0.76, faceRight + margin) * width)),
  );
  const rightX1 = Math.max(rightX0, Math.min(width, Math.round(0.98 * width)));

  const y1a = Math.max(0, Math.min(height - 1, Math.round(rois[0][1] * height)));
  const y1b = Math.max(
    y1a,
    Math.min(height, Math.round((rois[0][1] + rois[0][3]) * height)),
  );
  const cheekTop = Math.min(rois[1][1], rois[2][1]);
  const cheekBot = Math.max(rois[1][1] + rois[1][3], rois[2][1] + rois[2][3]);
  const y2a = Math.max(0, Math.min(height - 1, Math.round(cheekTop * height)));
  const y2b = Math.max(y2a, Math.min(height, Math.round(cheekBot * height)));

  const leftStripW = leftX1 - leftX0;
  const rightStripW = rightX1 - rightX0;
  const l1En = leftStripW >= 4 && y1b - y1a >= 4;
  const r1En = rightStripW >= 4 && y1b - y1a >= 4;
  const l2En = leftStripW >= 4 && y2b - y2a >= 4;
  const r2En = rightStripW >= 4 && y2b - y2a >= 4;

  const accL1 = makePatchAcc();
  const accR1 = makePatchAcc();
  const accL2 = makePatchAcc();
  const accR2 = makePatchAcc();

  RS_SUM_SCRATCH.fill(0);
  RS_VALID_SCRATCH.fill(0);
  const rsSum = RS_SUM_SCRATCH;
  const rsValid = RS_VALID_SCRATCH;

  let leftNonSkinR = 0,
    leftNonSkinG = 0,
    leftNonSkinB = 0,
    leftNonSkinN = 0,
    leftAllR = 0,
    leftAllG = 0,
    leftAllB = 0,
    leftAllN = 0,
    leftSkinN = 0;
  let rightNonSkinR = 0,
    rightNonSkinG = 0,
    rightNonSkinB = 0,
    rightNonSkinN = 0,
    rightAllR = 0,
    rightAllG = 0,
    rightAllB = 0,
    rightAllN = 0,
    rightSkinN = 0;

  const maxCol = Math.max(0, width - 1);
  const bgCols =
    width === FALLBACK_SIZE
      ? [8, 16, 143, 151]
      : [
          Math.min(maxCol, Math.max(0, Math.round(width * 0.05))),
          Math.min(maxCol, Math.max(0, Math.round(width * 0.1))),
          Math.min(maxCol, Math.max(0, Math.round(width * 0.9) - 1)),
          Math.min(maxCol, Math.max(0, Math.round(width * 0.95) - 1)),
        ];
  let backgroundSum = 0;

  let rsBin = 0;
  let nextBinY = Math.floor(((rsBin + 1) * height) / N_RS_ROWS);

  for (let y = 0; y < height; y++) {
    while (rsBin + 1 < N_RS_ROWS && y >= nextBinY) {
      rsBin++;
      nextBinY = Math.floor(((rsBin + 1) * height) / N_RS_ROWS);
    }
    const rowOff = y * width;
    backgroundSum +=
      pixels[4 * (rowOff + bgCols[0]) + 1] +
      pixels[4 * (rowOff + bgCols[1]) + 1] +
      pixels[4 * (rowOff + bgCols[2]) + 1] +
      pixels[4 * (rowOff + bgCols[3]) + 1];

    const inBand1 = y >= y1a && y < y1b;
    const inBand2 = y >= y2a && y < y2b;

    for (let x = leftX0; x < leftX1; x++) {
      const p = (rowOff + x) * 4;
      const r = pixels[p];
      const g = pixels[p + 1];
      const b = pixels[p + 2];
      const luma = 0.299 * r + 0.587 * g + 0.114 * b;
      const isClipped =
        r >= 250 || g >= 250 || b >= 250 || luma < 20 || luma > 235;
      const isSkin =
        skinProbability(r, g, b) > 0 || (luma < 60 && r > g && r - b >= 8); // shaded dark skin stops being "skin" at 28
      const isValid = !isClipped && !isSkin;

      leftAllR += r;
      leftAllG += g;
      leftAllB += b;
      leftAllN++;
      if (isSkin) {
        leftSkinN++;
      } else {
        leftNonSkinR += r;
        leftNonSkinG += g;
        leftNonSkinB += b;
        leftNonSkinN++;
      }

      if (isValid) {
        rsSum[rsBin] += luma;
        rsValid[rsBin]++;
      }

      if (inBand1 && l1En) {
        accL1.total++;
        accL1.allR += r;
        accL1.allG += g;
        accL1.allB += b;
        accL1.allY += luma;
        if (isClipped) accL1.clipped++;
        if (isSkin) accL1.skin++;
        if (isValid) {
          accL1.sumR += r;
          accL1.sumG += g;
          accL1.sumB += b;
          accL1.sumY += luma;
          accL1.valid++;
        }
      }
      if (inBand2 && l2En) {
        accL2.total++;
        accL2.allR += r;
        accL2.allG += g;
        accL2.allB += b;
        accL2.allY += luma;
        if (isClipped) accL2.clipped++;
        if (isSkin) accL2.skin++;
        if (isValid) {
          accL2.sumR += r;
          accL2.sumG += g;
          accL2.sumB += b;
          accL2.sumY += luma;
          accL2.valid++;
        }
      }
    }

    for (let x = rightX0; x < rightX1; x++) {
      const p = (rowOff + x) * 4;
      const r = pixels[p];
      const g = pixels[p + 1];
      const b = pixels[p + 2];
      const luma = 0.299 * r + 0.587 * g + 0.114 * b;
      const isClipped =
        r >= 250 || g >= 250 || b >= 250 || luma < 20 || luma > 235;
      const isSkin =
        skinProbability(r, g, b) > 0 || (luma < 60 && r > g && r - b >= 8); // shaded dark skin stops being "skin" at 28
      const isValid = !isClipped && !isSkin;

      rightAllR += r;
      rightAllG += g;
      rightAllB += b;
      rightAllN++;
      if (isSkin) {
        rightSkinN++;
      } else {
        rightNonSkinR += r;
        rightNonSkinG += g;
        rightNonSkinB += b;
        rightNonSkinN++;
      }

      if (isValid) {
        rsSum[rsBin] += luma;
        rsValid[rsBin]++;
      }

      if (inBand1 && r1En) {
        accR1.total++;
        accR1.allR += r;
        accR1.allG += g;
        accR1.allB += b;
        accR1.allY += luma;
        if (isClipped) accR1.clipped++;
        if (isSkin) accR1.skin++;
        if (isValid) {
          accR1.sumR += r;
          accR1.sumG += g;
          accR1.sumB += b;
          accR1.sumY += luma;
          accR1.valid++;
        }
      }
      if (inBand2 && r2En) {
        accR2.total++;
        accR2.allR += r;
        accR2.allG += g;
        accR2.allB += b;
        accR2.allY += luma;
        if (isClipped) accR2.clipped++;
        if (isSkin) accR2.skin++;
        if (isValid) {
          accR2.sumR += r;
          accR2.sumG += g;
          accR2.sumB += b;
          accR2.sumY += luma;
          accR2.valid++;
        }
      }
    }
  }

  const rsRowLuma = new Float64Array(N_RS_ROWS);
  let validRows = 0;
  for (let r = 0; r < N_RS_ROWS; r++) {
    if (rsValid[r] >= MIN_RS_ROW_PIXELS) {
      rsRowLuma[r] = rsSum[r] / rsValid[r];
      validRows++;
    } else {
      rsRowLuma[r] = 0;
    }
  }

  const patches = {
    L1: finalizePatch(accL1, l1En, pixels, width, height, leftX0, y1a, leftX1, y1b),
    R1: finalizePatch(accR1, r1En, pixels, width, height, rightX0, y1a, rightX1, y1b),
    L2: finalizePatch(accL2, l2En, pixels, width, height, leftX0, y2a, leftX1, y2b),
    R2: finalizePatch(accR2, r2En, pixels, width, height, rightX0, y2a, rightX1, y2b),
  };

  const bgLeft =
    leftNonSkinN > 0
      ? [
          leftNonSkinR / leftNonSkinN,
          leftNonSkinG / leftNonSkinN,
          leftNonSkinB / leftNonSkinN,
        ]
      : leftAllN > 0
        ? [leftAllR / leftAllN, leftAllG / leftAllN, leftAllB / leftAllN]
        : [0, 0, 0];
  const bgRight =
    rightNonSkinN > 0
      ? [
          rightNonSkinR / rightNonSkinN,
          rightNonSkinG / rightNonSkinN,
          rightNonSkinB / rightNonSkinN,
        ]
      : rightAllN > 0
        ? [rightAllR / rightAllN, rightAllG / rightAllN, rightAllB / rightAllN]
        : [0, 0, 0];

  const leftSkinFrac = leftAllN > 0 ? leftSkinN / leftAllN : 1;
  const rightSkinFrac = rightAllN > 0 ? rightSkinN / rightAllN : 1;
  const faceMarginsClear =
    !track?.faceBox ||
    (track.faceBox[0] > 0.12 && track.faceBox[0] + track.faceBox[2] < 0.88);
  const bgVisible =
    faceMarginsClear &&
    leftStripW >= 4 &&
    rightStripW >= 4 &&
    leftSkinFrac <= 0.25 &&
    rightSkinFrac <= 0.25;

  return {
    patches,
    rsRowLuma,
    rsAllRowsValid: validRows === N_RS_ROWS,
    cgBgPatches: [bgLeft, bgRight],
    bgVisible,
    background: height > 0 ? backgroundSum / (4 * height) : 0,
  };
}

function fallbackBgPatches(rois) {
  if (!Array.isArray(rois) || rois.length !== 3) return null;
  const firstR = Array.isArray(rois[0]) ? rois[0][0] : rois[0]?.r;
  const n = firstR?.length ?? 0;
  if (n <= 0) return null;
  let sum = 0;
  let cnt = 0;
  for (let r = 0; r < 3; r++) {
    const ch = Array.isArray(rois[r])
      ? rois[r]
      : [rois[r]?.r, rois[r]?.g, rois[r]?.b];
    if (!ch || !ch[0] || !ch[1] || !ch[2]) continue;
    const mid = Math.min(ch[0].length - 1, n >> 1);
    const y = 0.299 * ch[0][mid] + 0.587 * ch[1][mid] + 0.114 * ch[2][mid];
    if (Number.isFinite(y)) {
      sum += y;
      cnt++;
    }
  }
  const dc = cnt > 0 ? Math.max(40, Math.min(200, sum / cnt)) : 96;
  const makePatch = () => [
    new Float64Array(n).fill(dc),
    new Float64Array(n).fill(dc),
    new Float64Array(n).fill(dc),
  ];
  return [makePatch(), makePatch()];
}

// Non-intrusive dark-skin-fair CG1-CG6 lighting/screen-glow preflight.
// Always uses the calibrated policy (never verbatim CG1) and fails open on
// background-dependent checks when margin strips are not visible.
export function evaluateLightingPreflight({
  rois,
  bgPatches = null,
  fClip = null,
  fps = 30,
  bgVisible = true,
} = {}) {
  const usedBgVisible = bgVisible !== false && bgPatches != null;
  const effectiveBg = usedBgVisible ? bgPatches : fallbackBgPatches(rois);
  const res = evaluateCaptureGates(
    { roisMasked: rois, bgPatches: effectiveBg, fClip, fps },
    { policy: "calibrated" },
  );
  return {
    policy: "calibrated",
    accepted: res.accepted,
    invalidInput: res.invalidInput,
    bgVisible: usedBgVisible,
    severity: res.coachingHint.severity,
    headline: res.coachingHint.headline,
    message: res.coachingHint.message,
    reasons: [...res.reasons],
    advisories: [...res.uxAdvisories],
    adaptiveMode: res.adaptiveMode,
    droppedForehead: res.droppedForehead,
    yFace: res.observables ? Math.round(res.observables.yFace * 10) / 10 : null,
    yBg: res.observables ? Math.round(res.observables.yBg * 10) / 10 : null,
  };
}

function createWindowBuffers() {
  const bgAlignedRgbResampled = {};
  for (const name of PATCH_NAMES) {
    bgAlignedRgbResampled[name] = [
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
    ];
  }
  return {
    rgb: Array.from({ length: WINDOW_SAMPLES }, () => [
      [0, 0, 0],
      [0, 0, 0],
      [0, 0, 0],
    ]),
    background: new Float64Array(WINDOW_SAMPLES),
    faceRgbResampled: [0, 1, 2].map(() => [
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
    ]),
    bgAlignedRgbResampled,
    rsRowLumaResampled: Array.from(
      { length: N_RS_ROWS },
      () => new Float64Array(WINDOW_SAMPLES),
    ),
    cgBg: Array.from({ length: 2 }, () => [
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
    ]),
    cgClip: Array.from({ length: 3 }, () => new Float64Array(WINDOW_SAMPLES)),
  };
}

function resampleWindow(samples, end, bufs = createWindowBuffers()) {
  const {
    rgb,
    background,
    faceRgbResampled,
    bgAlignedRgbResampled,
    rsRowLumaResampled,
    cgBg,
    cgClip,
  } = bufs;
  let bgVisibleCount = 0;
  // A row without usable pixels has no brightness. Keep its last one instead of reading it as black.
  const held = Float64Array.from(
    { length: N_RS_ROWS },
    (_, r) =>
      samples.find((s) => s.bgStrips.rsRowLuma[r] > 0)?.bgStrips.rsRowLuma[r] ??
      0,
  );

  let j = 0;
  for (let i = 0; i < WINDOW_SAMPLES; i++) {
    const t = end - 20000 + (i * 1000) / 30;
    while (j + 1 < samples.length && samples[j + 1].t < t) j++;
    const a = samples[j];
    const b = samples[Math.min(j + 1, samples.length - 1)];
    const dt = b.t - a.t;
    const w = dt > 0 ? Math.max(0, Math.min(1, (t - a.t) / dt)) : 0;
    const frameRgb = rgb[i];
    for (let r = 0; r < 3; r++) {
      const rv = a.colors[r][0] + w * (b.colors[r][0] - a.colors[r][0]);
      const gv = a.colors[r][1] + w * (b.colors[r][1] - a.colors[r][1]);
      const bv = a.colors[r][2] + w * (b.colors[r][2] - a.colors[r][2]);
      faceRgbResampled[r][0][i] = rv;
      faceRgbResampled[r][1][i] = gv;
      faceRgbResampled[r][2][i] = bv;
      cgClip[r][i] =
        (a.fClip?.[r] ?? 0) + w * ((b.fClip?.[r] ?? 0) - (a.fClip?.[r] ?? 0));
      frameRgb[r][0] = rv;
      frameRgb[r][1] = gv;
      frameRgb[r][2] = bv;
    }
    background[i] = a.background + w * (b.background - a.background);

    for (const name of PATCH_NAMES) {
      const pa = a.bgStrips.patches[name].rgb;
      const pb = b.bgStrips.patches[name].rgb;
      const dst = bgAlignedRgbResampled[name];
      dst[0][i] = pa[0] + w * (pb[0] - pa[0]);
      dst[1][i] = pa[1] + w * (pb[1] - pa[1]);
      dst[2][i] = pa[2] + w * (pb[2] - pa[2]);
    }

    const ra = a.bgStrips.rsRowLuma;
    const rb = b.bgStrips.rsRowLuma;
    for (let r = 0; r < N_RS_ROWS; r++) {
      const from = ra[r] > 0 ? ra[r] : held[r],
        to = rb[r] > 0 ? rb[r] : from;
      rsRowLumaResampled[r][i] = held[r] = from + w * (to - from);
    }

    for (let k = 0; k < 2; k++) {
      for (let c = 0; c < 3; c++) {
        const av = a.bgStrips.cgBgPatches[k][c];
        const bv = b.bgStrips.cgBgPatches[k][c];
        cgBg[k][c][i] = av + w * (bv - av);
      }
    }
    if (a.bgStrips.bgVisible && b.bgStrips.bgVisible) bgVisibleCount++;
  }

  const n = samples.length;
  const t0 = samples[0].t;
  const timesSec = new Float64Array(n);
  let rsValidFrames = 0;
  for (let i = 0; i < n; i++) {
    timesSec[i] = (samples[i].t - t0) / 1000;
    if (samples[i].bgStrips.rsAllRowsValid) rsValidFrames++;
  }

  const bgHygiene = {};
  for (const name of PATCH_NAMES) {
    const ys = new Float64Array(n);
    const sobels = new Float64Array(n);
    let clippedSum = 0;
    let skinSum = 0;
    let validFrameCount = 0;
    let minValidPx = Infinity;
    for (let i = 0; i < n; i++) {
      const p = samples[i].bgStrips.patches[name];
      ys[i] = p.yMean;
      sobels[i] = p.sobelMaxGrad;
      clippedSum += p.clippedFrac;
      skinSum += p.skinFrac;
      if (p.validPixelCount >= 256) validFrameCount++;
      if (p.validPixelCount < minValidPx) minValidPx = p.validPixelCount;
    }
    const medY = median(ys);
    const absDevs = new Float64Array(n);
    for (let i = 0; i < n; i++) absDevs[i] = Math.abs(ys[i] - medY);
    bgHygiene[name] = {
      medianY: medY,
      clippedFrac: clippedSum / n,
      skinFrac: skinSum / n,
      sobelMaxGrad: median(sobels),
      validPixelCount: Number.isFinite(minValidPx) ? minValidPx : 0,
      validFrameFrac: validFrameCount / n,
      temporalMad: median(absDevs),
    };
  }

  return {
    rgb,
    background,
    timesSec,
    faceRgbResampled,
    bgAlignedRgbResampled,
    bgHygiene,
    rsRowLumaResampled,
    rsAvailable: n > 0 && rsValidFrames / n >= 0.85,
    cgBg,
    cgClip,
    bgVisible: bgVisibleCount >= WINDOW_SAMPLES * 0.8,
  };
}

const TOO_DIM = Object.freeze({
  policy: "calibrated",
  accepted: false,
  invalidInput: false,
  bgVisible: false,
  severity: "block",
  headline: "Too dim",
  message: "Add front light or light theme.",
  reasons: ["low_light"],
  advisories: ["recommend_light_theme"],
  adaptiveMode: "standard_pos",
});

// Mean brightness of the middle of the picture, where a face would be.
function centreLuma(pixels, width, height) {
  let sum = 0,
    n = 0;
  for (let y = height >> 2; y < (height * 3) >> 2; y += 4) {
    for (let x = (width * 3) >> 3; x < (width * 5) >> 3; x += 4) {
      sum += pixelLuma(pixels, (y * width + x) * 4);
      n++;
    }
  }
  return sum / Math.max(1, n);
}

function sampleFrame(ctx, video, width, height, tracker, kltState, nowMs) {
  ctx.drawImage(video, 0, 0, width, height);
  const pixels = ctx.getImageData(0, 0, width, height).data;
  const { track, kltLossReason } = updateTrack(
    pixels,
    width,
    height,
    tracker,
    kltState,
    nowMs,
    video,
  );

  if (kltLossReason) {
    return { track, reason: kltLossReason, colors: null };
  }
  if (!track.faceLocked && !track.skinPresent) {
    return {
      track,
      reason: "no_face",
      colors: null,
      dim: centreLuma(pixels, width, height) < 40,
    };
  }
  if (track.multipleFaces) {
    return { track, reason: "multiple_faces", colors: null };
  }
  if (track.faceLocked && track.motionPx > Math.max(10, width * 0.08)) {
    return { track, reason: "motion", colors: null };
  }

  let hash = 2166136261;
  const colors = [];
  const fClip = [];
  for (const box of track.rois) {
    const x = Math.max(0, Math.min(width - 1, Math.round(box[0] * width)));
    const y = Math.max(0, Math.min(height - 1, Math.round(box[1] * height)));
    const w = Math.max(1, Math.min(width - x, Math.round(box[2] * width)));
    const h = Math.max(1, Math.min(height - y, Math.round(box[3] * height)));
    const rgb = [0, 0, 0];
    let count = 0;
    let clipped = 0;
    for (let i = y; i < y + h; i++) {
      for (let j = x; j < x + w; j++) {
        const p = (i * width + j) * 4;
        const r = pixels[p],
          g = pixels[p + 1],
          b = pixels[p + 2];
        hash = Math.imul(hash ^ ((r << 16) | (g << 8) | b), 16777619);
        if (r >= 250 || g >= 250 || b >= 250) clipped++;
        // Exclude clipped, dark and neutral areas inside the tracked ROI.
        if (r >= 250 || g < 25 || b < 15 || r <= g || r <= b + 5) continue;
        rgb[0] += r;
        rgb[1] += g;
        rgb[2] += b;
        count++;
      }
    }
    if (count < w * h * 0.55) {
      return {
        track,
        reason: track.faceLocked ? "weak_signal" : "no_face",
        colors: null,
        dim: centreLuma(pixels, width, height) < 40,
      };
    }
    colors.push(rgb.map((v) => v / count));
    fClip.push(clipped / (w * h));
  }

  const bgStrips = sampleBackgroundStrips(pixels, width, height, track);

  return {
    track,
    reason: null,
    colors,
    fClip,
    hash,
    background: bgStrips.background,
    bgStrips,
  };
}

export async function startCamera(
  video,
  {
    onState = () => {},
    onReading = () => {},
    onTrack = () => {},
    runtime = new ModelRuntime(),
    tracker = new FaceTracker(),
    useKlt = false,
    kltTracker = null,
    signal,
  } = {},
) {
  signal?.throwIfAborted();
  const canvas = document.createElement("canvas");
  let [width, height] = analysisSize(video);
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const native = !!video.requestVideoFrameCallback;
  const samples = [],
    history = new Map();
  let windowBuffers = null;
  const kltState = {
    isEnabled: () => (typeof useKlt === "function" ? !!useKlt() : !!useKlt),
    tracker: kltTracker,
    active: false,
    wasEnabled: false,
    lastBox: null,
    lastKfMs: -Infinity,
    resets: 0,
  };
  let stream,
    track,
    handle,
    timer,
    closed = false,
    last,
    published,
    previousStatus,
    previousReason,
    previousResets = 0,
    dimFrames = 0,
    smoothFps = 0,
    lastTrack = {
      rois: DEFAULT_ROIS.map((r) => [...r]),
      faceBox: null,
      faceLocked: false,
      faceConfidence: 0,
      motionPx: 0,
      mode: "guide",
      kltEnabled: kltState.isEnabled(),
      trackerResets: 0,
    };
  const lifetime = new AbortController();

  function captureMeta() {
    const settings = track?.getSettings?.() || {};
    const cw = Math.round(settings.width || video.videoWidth || width || 0);
    const ch = Math.round(settings.height || video.videoHeight || height || 0);
    const reportedFps =
      Number.isFinite(settings.frameRate) && settings.frameRate > 0
        ? settings.frameRate
        : null;
    const cfps = smoothFps > 0 ? smoothFps : reportedFps;
    return {
      pipeline: "raw_canvas",
      width: cw > 0 ? cw : null,
      height: ch > 0 ? ch : null,
      fps: cfps,
      audioEnabled: false,
    };
  }

  function publish(status, result = {}) {
    const reason = result.reason ?? null;
    const resets = lastTrack.trackerResets ?? 0;
    if (
      status !== "ready" &&
      !result.flicker &&
      !result.lighting &&
      previousStatus === status &&
      previousReason === reason &&
      previousResets === resets
    ) {
      return;
    }
    previousStatus = status;
    previousReason = reason;
    previousResets = resets;
    onReading({
      timestampMs: Date.now(),
      rois: lastTrack.rois,
      faceBox: lastTrack.faceBox,
      faceLocked: lastTrack.faceLocked,
      faceConfidence: lastTrack.faceConfidence,
      motionPx: lastTrack.motionPx,
      trackerMode: lastTrack.mode,
      kltEnabled: !!lastTrack.kltEnabled,
      trackerResets: resets,
      fps: smoothFps,
      capture: closed ? null : captureMeta(),
      model: runtime.activeName,
      status,
      bpm: null,
      snrDb: null,
      trace: [],
      ...result,
    });
  }

  function reset(status = "stale", reason = null, extra = {}) {
    samples.length = 0;
    last = published = undefined;
    publish(status, { reason, ...extra });
  }

  function finish(state) {
    if (closed) return;
    closed = true;
    lifetime.abort();
    signal?.removeEventListener("abort", stop);
    clearInterval(timer);
    if (handle != null) {
      if (native) video.cancelVideoFrameCallback(handle);
      else cancelAnimationFrame(handle);
    }
    stream?.getTracks().forEach((t) => t.stop());
    if (stream && video.srcObject === stream) {
      video.pause();
      video.srcObject = null;
    }
    canvas.width = 0;
    history.clear();
    windowBuffers = null;
    resetKltState(kltState, tracker);
    reset("stopped");
    onState(state);
  }

  function stop() {
    finish("stopped");
  }

  function schedule() {
    if (!closed) {
      handle = native
        ? video.requestVideoFrameCallback(frame)
        : requestAnimationFrame(frame);
    }
  }

  function frame(now, meta) {
    if (closed) return;
    try {
      const t = (meta?.mediaTime ?? video.currentTime) * 1000;
      if (video.srcObject !== stream || track.readyState === "ended") {
        return finish("error");
      }
      if (
        document.hidden ||
        track.muted ||
        video.readyState < 2 ||
        !Number.isFinite(t)
      ) {
        return reset();
      }
      if (!native && last?.t === t) return;
      if (last && (t <= last.t || t - last.t > GAP || now - last.now > GAP)) {
        return reset();
      }

      if (last) {
        const instFps = 1000 / Math.max(1, t - last.t);
        if (Number.isFinite(instFps) && instFps > 0 && instFps <= 240) {
          smoothFps = smoothFps ? 0.85 * smoothFps + 0.15 * instFps : instFps;
        }
      }

      const [nextW, nextH] = analysisSize(video);
      if (nextW !== width || nextH !== height) {
        width = nextW;
        height = nextH;
        canvas.width = width;
        canvas.height = height;
      }

      const data = sampleFrame(ctx, video, width, height, tracker, kltState, now);
      lastTrack = data.track;
      onTrack({ ...lastTrack, fps: smoothFps, capture: captureMeta() });

      if (!data.colors) {
        // Five dark seconds without a usable face: the light is the reason, and nothing else would tell.
        dimFrames = data.dim ? dimFrames + 1 : 0;
        return reset(
          "unreliable",
          data.reason || "no_face",
          dimFrames === 150 ? { lighting: TOO_DIM } : {},
        );
      }
      dimFrames = 0;

      // Keep compact fingerprints for two minutes at 30 fps across resets.
      const repeated = history.has(data.hash);
      history.delete(data.hash);
      history.set(data.hash, true);
      if (history.size > 3600) history.delete(history.keys().next().value);
      if (repeated) return reset("loop", "loop");

      const first = samples[0];
      if (first && Math.abs(t - first.t - (now - first.now)) > GAP) {
        return reset("stale", "clock_drift");
      }
      if (
        last &&
        data.colors.some((rgb, i) =>
          rgb.some((v, k) => Math.abs(v - last.colors[i][k]) > 20),
        )
      ) {
        return reset("unreliable", "awb_step");
      }

      last = {
        t,
        now,
        colors: data.colors,
        fClip: data.fClip,
        background: data.background,
        bgStrips: data.bgStrips,
      };
      samples.push(last);
      while (samples.length > 1 && samples[1].t <= t - 20000) samples.shift();
      if (t - samples[0].t < 20000) return publish("warming");
      if (published != null && t - published < 1000) return;
      published = t;

      if (samples.length < 300) {
        return publish("unreliable", { reason: "weak_signal" });
      }
      if (!windowBuffers) windowBuffers = createWindowBuffers();
      const win = resampleWindow(samples, t, windowBuffers);
      const result = runtime.estimate(win.rgb, win.background);
      let lighting = null;
      try {
        lighting = evaluateLightingPreflight({
          rois: win.faceRgbResampled,
          bgPatches: win.cgBg,
          fClip: win.cgClip,
          fps: 30,
          bgVisible: win.bgVisible,
        });
      } catch {
        lighting = null;
      }
      let flickerOut = null;
      try {
        const flicker = evaluateFlickerPreflight({
          candidateBpm: result.bpm,
          timesSec: win.timesSec,
          faceRgbResampled: win.faceRgbResampled,
          bgAlignedRgbResampled: win.bgAlignedRgbResampled,
          bgHygiene: win.bgHygiene,
          rsRowLumaResampled: win.rsRowLumaResampled,
          rsAvailable: win.rsAvailable,
        });
        flickerOut = flicker;
      } catch {
        flickerOut = {
          status: "bg_unavailable",
          vetoed: false,
          triggers: [],
          reason: null,
          metadata: {},
        };
      }
      if (result.bpm != null && flickerOut.vetoed) {
        return publish("unreliable", {
          ...result,
          bpm: null,
          trace: [],
          reason: flickerOut.reason,
          flicker: flickerOut,
          lighting,
        });
      }
      publish(result.bpm != null ? "ready" : "unreliable", {
        ...result,
        flicker: flickerOut,
        lighting,
      });
    } catch {
      finish("error");
    } finally {
      schedule();
    }
  }

  const options = { signal: lifetime.signal };
  const cancelled = new Promise((_, reject) => {
    lifetime.signal.addEventListener("abort", () => reject(lifetime.signal.reason), {
      once: true,
    });
  });
  signal?.addEventListener("abort", stop, { once: true });

  try {
    onState("starting");
    if (!ctx || !navigator.mediaDevices?.getUserMedia) {
      throw new Error("Camera unavailable. Use HTTPS or localhost.");
    }
    const request = navigator.mediaDevices
      .getUserMedia({
        audio: false,
        video: { facingMode: "user", frameRate: { ideal: 30, max: 30 } },
      })
      .then((s) => {
        if (closed) s.getTracks().forEach((t) => t.stop());
        else stream = s;
      });
    await Promise.race([request, cancelled]);
    lifetime.signal.throwIfAborted();
    track = stream.getVideoTracks()[0];
    track.addEventListener("ended", () => finish("error"), options);
    track.addEventListener("mute", () => reset(), options);
    document.addEventListener("visibilitychange", () => reset(), options);
    window.addEventListener("pagehide", stop, options);
    video.muted = video.playsInline = true;
    video.srcObject = stream;
    await Promise.race([video.play(), cancelled]);
    lifetime.signal.throwIfAborted();
    timer = setInterval(() => {
      if (last && performance.now() - last.now > GAP) reset();
    }, 100);
    schedule();
    onState("running");
    return { stop };
  } catch (error) {
    finish("error");
    throw error;
  }
}
