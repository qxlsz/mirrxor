// Lightweight local browser face/forehead/cheek ROI tracker.
// Zero network access, zero third-party CDNs, pure-JS YCbCr/CrCg skin-ellipse
// + neck-pinch head isolation + temporal luma template tracker, with optional
// native window.FaceDetector acceleration when the browser provides it.

export const DEFAULT_ROIS = Object.freeze([
  Object.freeze([0.445, 0.26, 0.11, 0.085]),
  Object.freeze([0.383, 0.495, 0.075, 0.105]),
  Object.freeze([0.542, 0.495, 0.075, 0.105]),
]);

// Anatomical forehead + left/right cheek sub-boxes relative to a face bounding
// box [fx, fy, fw, fh]. The eye/glasses band (0.33..0.54) is intentionally skipped.
export const FACE_ROI_LAYOUT = Object.freeze([
  Object.freeze([0.28, 0.14, 0.44, 0.19]), // Forehead
  Object.freeze([0.15, 0.54, 0.26, 0.18]), // Left cheek
  Object.freeze([0.59, 0.54, 0.26, 0.18]), // Right cheek
]);

const GRID_W = 40;
const GRID_H = 30;
const TEMPLATE_SIZE = 16;
const NO_FACE_HOLD_MS = 600;
const NATIVE_DETECT_INTERVAL_MS = 160;
const NATIVE_FRESH_MS = 550;

const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);

export function roisFromFaceBox(faceBox) {
  if (!Array.isArray(faceBox) || faceBox.length !== 4) {
    return DEFAULT_ROIS.map((r) => [...r]);
  }
  const [fx, fy, fw, fh] = faceBox;
  if (
    !Number.isFinite(fx) ||
    !Number.isFinite(fy) ||
    !Number.isFinite(fw) ||
    !Number.isFinite(fh) ||
    fw < 0.05 ||
    fh < 0.05
  ) {
    return DEFAULT_ROIS.map((r) => [...r]);
  }
  return FACE_ROI_LAYOUT.map(([rx, ry, rw, rh]) => {
    const x = clamp(fx + rx * fw, 0.01, 0.96);
    const y = clamp(fy + ry * fh, 0.01, 0.96);
    const w = clamp(rw * fw, 0.03, 0.99 - x);
    const h = clamp(rh * fh, 0.03, 0.99 - y);
    return [x, y, w, h];
  });
}

// Lighting-tolerant YCbCr + CrCg skin probability in [0, 1].
// Covers Fitzpatrick I-VI while rejecting neutral walls, clipped highlights, and black borders.
export function skinProbability(r, g, b) {
  if (r >= 250 || g < 20 || b < 12) return 0;
  const maxC = r > g ? (r > b ? r : b) : g > b ? g : b;
  const minC = r < g ? (r < b ? r : b) : g < b ? g : b;
  if (maxC - minC < 10) return 0;
  if (r <= b || r < g - 8) return 0;

  const y = 0.299 * r + 0.587 * g + 0.114 * b;
  if (y < 28 || y > 246) return 0;

  const cb = 128 - 0.168736 * r - 0.331264 * g + 0.5 * b;
  const cr = 128 + 0.5 * r - 0.418688 * g - 0.081312 * b;
  const cg = 128 - 0.318 * r + 0.439 * g - 0.121 * b;

  if (cb < 74 || cb > 132 || cr < 132 || cr > 178 || cg < 85 || cg > 138) {
    return 0;
  }

  const dCb = (cb - 104) / 26;
  const dCr = (cr - 152) / 22;
  const dist2 = dCb * dCb + dCr * dCr;
  return dist2 > 2.4 ? 0 : Math.exp(-0.5 * dist2);
}

// Pure-JS adaptive YCbCr/CrCg skin-ellipse detector with head-crown isolation
// and neck-pinch clamping so leaning back or open collars never pull ROIs to the chin/neck.
export function detectSkinFace(rgba, width, height, prevBox = null) {
  if (!rgba || width < 16 || height < 16 || rgba.length < width * height * 4) {
    return {
      faceBox: null,
      confidence: 0,
      skinFraction: 0,
      uniformSkin: false,
      multipleFaces: false,
    };
  }

  const cellScore = new Float32Array(GRID_W * GRID_H);
  const cellCount = new Uint16Array(GRID_W * GRID_H);
  const stepX = Math.max(1, Math.floor(width / 160));
  const stepY = Math.max(1, Math.floor(height / 120));

  let skinSamples = 0;
  let totalSamples = 0;

  for (let py = 0; py < height; py += stepY) {
    const gy = Math.min(GRID_H - 1, Math.floor((py * GRID_H) / height));
    const rowOffset = py * width * 4;
    const gridRow = gy * GRID_W;
    for (let px = 0; px < width; px += stepX) {
      const idx = rowOffset + px * 4;
      const p = skinProbability(rgba[idx], rgba[idx + 1], rgba[idx + 2]);
      const gx = Math.min(GRID_W - 1, Math.floor((px * GRID_W) / width));
      const gIdx = gridRow + gx;
      cellCount[gIdx]++;
      totalSamples++;
      if (p > 0) {
        cellScore[gIdx] += p;
        skinSamples++;
      }
    }
  }

  const skinFraction = totalSamples > 0 ? skinSamples / totalSamples : 0;
  if (skinFraction < 0.015) {
    return {
      faceBox: null,
      confidence: 0,
      skinFraction,
      uniformSkin: false,
      multipleFaces: false,
    };
  }

  // Uniform full-frame skin (e.g. synthetic flat patch fixtures) has no face boundary.
  if (skinFraction > 0.85) {
    return {
      faceBox: null,
      confidence: 0.45,
      skinFraction,
      uniformSkin: true,
      multipleFaces: false,
    };
  }

  const density = new Float32Array(GRID_W * GRID_H);
  const active = new Uint8Array(GRID_W * GRID_H);
  for (let i = 0; i < GRID_W * GRID_H; i++) {
    const d = cellCount[i] > 0 ? cellScore[i] / cellCount[i] : 0;
    density[i] = d;
    if (d >= 0.22) active[i] = 1;
  }

  // Connected-component search with 8-connectivity plus 2-row vertical bridging
  // so thick glasses frames do not split forehead from cheeks.
  const visited = new Uint8Array(GRID_W * GRID_H);
  const queue = new Int16Array(GRID_W * GRID_H);
  const components = [];

  for (let start = 0; start < GRID_W * GRID_H; start++) {
    if (!active[start] || visited[start]) continue;
    let qHead = 0;
    let qTail = 0;
    queue[qTail++] = start;
    visited[start] = 1;

    const cells = [];
    let scoreSum = 0;
    let minGx = GRID_W,
      maxGx = -1,
      minGy = GRID_H,
      maxGy = -1;

    while (qHead < qTail) {
      const curr = queue[qHead++];
      const gx = curr % GRID_W;
      const gy = (curr - gx) / GRID_W;
      cells.push(curr);
      scoreSum += density[curr];
      if (gx < minGx) minGx = gx;
      if (gx > maxGx) maxGx = gx;
      if (gy < minGy) minGy = gy;
      if (gy > maxGy) maxGy = gy;

      for (let dy = -2; dy <= 2; dy++) {
        const ny = gy + dy;
        if (ny < 0 || ny >= GRID_H) continue;
        const maxDx = Math.abs(dy) === 2 ? 0 : 1;
        for (let dx = -maxDx; dx <= maxDx; dx++) {
          if (dx === 0 && dy === 0) continue;
          const nx = gx + dx;
          if (nx < 0 || nx >= GRID_W) continue;
          const nIdx = ny * GRID_W + nx;
          if (active[nIdx] && !visited[nIdx]) {
            visited[nIdx] = 1;
            queue[qTail++] = nIdx;
          }
        }
      }
    }

    const areaFrac = cells.length / (GRID_W * GRID_H);
    if (areaFrac < 0.012 || areaFrac > 0.78) continue;

    const cx = (minGx + maxGx + 1) / (2 * GRID_W);
    const cy = (minGy + maxGy + 1) / (2 * GRID_H);
    const meanDensity = scoreSum / cells.length;

    let spatialPrior;
    if (prevBox) {
      const pcx = prevBox[0] + prevBox[2] * 0.5;
      const pcy = prevBox[1] + prevBox[3] * 0.5;
      const dist2 = (cx - pcx) ** 2 + (cy - pcy) ** 2;
      spatialPrior = Math.exp(-dist2 / 0.14);
    } else {
      // Mild preference for upper-center frame region (typical webcam framing).
      const dist2 = ((cx - 0.5) / 0.42) ** 2 + ((cy - 0.42) / 0.46) ** 2;
      spatialPrior = Math.exp(-0.5 * dist2);
    }

    const rankScore = Math.sqrt(areaFrac) * meanDensity * (0.35 + 0.65 * spatialPrior);
    components.push({
      cells,
      minGx,
      maxGx,
      minGy,
      maxGy,
      meanDensity,
      areaFrac,
      rankScore,
    });
  }

  if (!components.length) {
    return {
      faceBox: null,
      confidence: 0,
      skinFraction,
      uniformSkin: false,
      multipleFaces: false,
    };
  }

  components.sort((a, b) => b.rankScore - a.rankScore);
  const best = components[0];
  const multipleFaces =
    components.length > 1 &&
    components[1].areaFrac >= 0.035 &&
    components[1].rankScore >= best.rankScore * 0.62 &&
    (components[1].maxGx < best.minGx - 1 || components[1].minGx > best.maxGx + 1);

  // Build row-by-row horizontal span profile for the winning component.
  const rowMin = new Int16Array(GRID_H).fill(GRID_W);
  const rowMax = new Int16Array(GRID_H).fill(-1);
  const rowWeight = new Float32Array(GRID_H);
  for (const idx of best.cells) {
    const gx = idx % GRID_W;
    const gy = (idx - gx) / GRID_W;
    if (gx < rowMin[gy]) rowMin[gy] = gx;
    if (gx > rowMax[gy]) rowMax[gy] = gx;
    rowWeight[gy] += density[idx];
  }

  // Isolate the head crown from any connected neck/chest below by scanning
  // top-down from topGy: let width grow across the skull/cheekbones, and stop
  // as soon as a neck pinch appears (width <= 0.72 * headWidth) before any
  // wider shoulders/chest below can inflate headWidthCells.
  const topGy = best.minGy;
  const botGy = best.maxGy;
  const aspectPx = width / height;

  let headWidthCells = 0;
  let peakWidthGy = topGy;
  let chinGy = botGy;
  let sawPinch = false;

  for (let gy = topGy; gy <= botGy; gy++) {
    const wCells = rowMax[gy] >= rowMin[gy] ? rowMax[gy] - rowMin[gy] + 1 : 0;
    const rowsSinceTop = gy - topGy;
    const estHeadRows =
      headWidthCells >= 2
        ? Math.max(4, Math.round(clamp((headWidthCells / GRID_W) * aspectPx * 1.28, 0.14, 0.92) * GRID_H))
        : 6;
    if (wCells <= 0) {
      // Allow bridging a 1-2 row glasses band across the eyes; stop only below chin level.
      if (headWidthCells >= 2 && rowsSinceTop >= Math.max(4, Math.round(estHeadRows * 0.72))) {
        chinGy = gy - 1;
        sawPinch = true;
        break;
      }
      continue;
    }
    // Once we have passed the eye/cheekbone zone (>= 72% of expected head height)
    // and width narrows sharply below the jaw, mark the neck pinch and stop scanning.
    if (
      headWidthCells >= 3 &&
      rowsSinceTop >= Math.max(4, Math.round(estHeadRows * 0.72)) &&
      gy > peakWidthGy &&
      wCells <= headWidthCells * 0.72
    ) {
      chinGy = gy;
      sawPinch = true;
      break;
    }
    // Only allow headWidthCells to grow within plausible oval height from crown.
    if (rowsSinceTop <= Math.round(estHeadRows * 0.9) && wCells > headWidthCells) {
      headWidthCells = wCells;
      peakWidthGy = gy;
    }
  }

  if (headWidthCells < 2) {
    return {
      faceBox: null,
      confidence: 0,
      skinFraction,
      uniformSkin: false,
      multipleFaces,
    };
  }

  // Expected face height in grid rows for an upright oval (~1.28 * head width in pixels).
  const headWidthNorm = headWidthCells / GRID_W;
  const expectedHeadHeightNorm = clamp(headWidthNorm * aspectPx * 1.28, 0.14, 0.92);
  const expectedHeadRows = Math.max(4, Math.round(expectedHeadHeightNorm * GRID_H));
  if (!sawPinch && botGy > topGy + expectedHeadRows) {
    chinGy = topGy + expectedHeadRows;
  } else if (chinGy > topGy + Math.round(expectedHeadRows * 1.2)) {
    chinGy = topGy + Math.round(expectedHeadRows * 1.2);
  }

  // Compute refined horizontal bounds strictly over [topGy .. chinGy] using robust spans.
  const lefts = [];
  const rights = [];
  let headCells = 0;
  let headDensitySum = 0;
  for (let gy = topGy; gy <= chinGy; gy++) {
    if (rowMax[gy] < rowMin[gy]) continue;
    lefts.push(rowMin[gy]);
    rights.push(rowMax[gy] + 1);
    headCells += rowMax[gy] - rowMin[gy] + 1;
    headDensitySum += rowWeight[gy];
  }
  if (!lefts.length) {
    return {
      faceBox: null,
      confidence: 0,
      skinFraction,
      uniformSkin: false,
      multipleFaces,
    };
  }
  lefts.sort((a, b) => a - b);
  rights.sort((a, b) => a - b);
  // 15th percentile left / 85th percentile right trims stray ear/hair/collar outliers.
  const leftCell = lefts[Math.floor(lefts.length * 0.15)];
  const rightCell = rights[Math.min(rights.length - 1, Math.ceil(rights.length * 0.85) - 1)];

  const fx = clamp(leftCell / GRID_W, 0, 0.92);
  const fy = clamp(topGy / GRID_H, 0, 0.9);
  const fw = clamp((rightCell - leftCell) / GRID_W, 0.08, 1 - fx);
  const fh = clamp((chinGy - topGy + 1) / GRID_H, 0.1, 1 - fy);

  // Confidence combines fill density and aspect plausibility.
  const actualAspect = (fh * height) / Math.max(1, fw * width);
  const aspectFit = Math.exp(-(((actualAspect - 1.28) / 0.75) ** 2));
  const fillRatio = clamp(headDensitySum / Math.max(1, headCells), 0, 1);
  const confidence = clamp(fillRatio * 0.65 + aspectFit * 0.35, 0.1, 0.98);

  return {
    faceBox: [fx, fy, fw, fh],
    confidence,
    skinFraction,
    uniformSkin: false,
    multipleFaces,
  };
}

// Extract a 16x16 mean-removed luma template over the inner face box.
function extractLumaPatch(rgba, width, height, box, out) {
  const [fx, fy, fw, fh] = box;
  const x0 = fx + fw * 0.2;
  const y0 = fy + fh * 0.2;
  const pw = fw * 0.6;
  const ph = fh * 0.6;
  let mean = 0;
  let k = 0;
  for (let j = 0; j < TEMPLATE_SIZE; j++) {
    const py = clamp(Math.round((y0 + ((j + 0.5) / TEMPLATE_SIZE) * ph) * height), 0, height - 1);
    const rowOff = py * width * 4;
    for (let i = 0; i < TEMPLATE_SIZE; i++) {
      const px = clamp(Math.round((x0 + ((i + 0.5) / TEMPLATE_SIZE) * pw) * width), 0, width - 1);
      const idx = rowOff + px * 4;
      const lum = 0.299 * rgba[idx] + 0.587 * rgba[idx + 1] + 0.114 * rgba[idx + 2];
      out[k++] = lum;
      mean += lum;
    }
  }
  mean /= TEMPLATE_SIZE * TEMPLATE_SIZE;
  for (let i = 0; i < out.length; i++) out[i] -= mean;
}

// Coarse-to-fine SAD translational displacement around previous face box.
function trackTemplateShift(rgba, width, height, prevBox, prevPatch, scratch) {
  const [fx, fy, fw, fh] = prevBox;
  const stepX = 1 / width;
  const stepY = 1 / height;

  const evalOffset = (dxPx, dyPx) => {
    const cand = [
      clamp(fx + dxPx * stepX, 0, Math.max(0, 1 - fw)),
      clamp(fy + dyPx * stepY, 0, Math.max(0, 1 - fh)),
      fw,
      fh,
    ];
    extractLumaPatch(rgba, width, height, cand, scratch);
    let sad = 0;
    for (let i = 0; i < scratch.length; i++) {
      sad += Math.abs(scratch[i] - prevPatch[i]);
    }
    return sad / scratch.length;
  };

  let bestDx = 0;
  let bestDy = 0;
  let bestSad = evalOffset(0, 0);

  // Coarse 2-pixel grid over [-4..4]
  for (let dy = -4; dy <= 4; dy += 2) {
    for (let dx = -4; dx <= 4; dx += 2) {
      if (dx === 0 && dy === 0) continue;
      const sad = evalOffset(dx, dy);
      if (sad < bestSad) {
        bestSad = sad;
        bestDx = dx;
        bestDy = dy;
      }
    }
  }
  // Fine 1-pixel refinement around coarse optimum
  const baseDx = bestDx;
  const baseDy = bestDy;
  for (let dy = baseDy - 1; dy <= baseDy + 1; dy++) {
    for (let dx = baseDx - 1; dx <= baseDx + 1; dx++) {
      if (dx === bestDx && dy === bestDy) continue;
      const sad = evalOffset(dx, dy);
      if (sad < bestSad) {
        bestSad = sad;
        bestDx = dx;
        bestDy = dy;
      }
    }
  }

  // Reject unreliable template matches (e.g. abrupt illumination change or occlusion).
  if (bestSad > 26) return { valid: false, dxPx: 0, dyPx: 0, sad: bestSad };
  return { valid: true, dxPx: bestDx, dyPx: bestDy, sad: bestSad };
}

export class FaceTracker {
  constructor(options = {}) {
    this._detector = null;
    if (options.faceDetector !== undefined) {
      this._detector = options.faceDetector;
    } else if (typeof globalThis.FaceDetector === "function") {
      try {
        this._detector = new globalThis.FaceDetector({
          fastMode: true,
          maxDetectedFaces: 2,
        });
      } catch {
        this._detector = null;
      }
    }
    this._template = new Float32Array(TEMPLATE_SIZE * TEMPLATE_SIZE);
    this._scratch = new Float32Array(TEMPLATE_SIZE * TEMPLATE_SIZE);
    this.reset();
  }

  reset() {
    this._generation = (this._generation || 0) + 1;
    this._box = null;
    this._hasTemplate = false;
    this._lastLockMs = -Infinity;
    this._motionPx = 0;
    this._nativeBox = null;
    this._nativeAtMs = -Infinity;
    this._nativeMultiple = false;
    this._nativeLastKickMs = -Infinity;
    this._nativeInFlight = false;
  }

  _kickNative(source, width, height, timestampMs) {
    if (!this._detector || !source || this._nativeInFlight) return;
    if (timestampMs - this._nativeLastKickMs < NATIVE_DETECT_INTERVAL_MS) return;
    this._nativeLastKickMs = timestampMs;
    this._nativeInFlight = true;
    const gen = this._generation;
    const srcW = source.videoWidth || source.width || width;
    const srcH = source.videoHeight || source.height || height;
    Promise.resolve()
      .then(() => this._detector.detect(source))
      .then((faces) => {
        if (gen !== this._generation) return;
        this._nativeInFlight = false;
        if (!Array.isArray(faces) || faces.length === 0) {
          this._nativeMultiple = false;
          return;
        }
        this._nativeMultiple = faces.length > 1;
        // Pick largest face bounding box
        let best = null;
        let bestArea = -1;
        for (const f of faces) {
          const bb = f?.boundingBox;
          if (!bb) continue;
          const area = bb.width * bb.height;
          if (area > bestArea) {
            bestArea = area;
            best = bb;
          }
        }
        if (best && srcW > 0 && srcH > 0) {
          this._nativeBox = [
            clamp(best.x / srcW, 0, 0.92),
            clamp(best.y / srcH, 0, 0.9),
            clamp(best.width / srcW, 0.06, 1),
            clamp(best.height / srcH, 0.08, 1),
          ];
          this._nativeAtMs = timestampMs;
        }
      })
      .catch(() => {
        if (gen === this._generation) this._nativeInFlight = false;
      });
  }

  update(rgba, width, height, timestampMs = 0, detectSource = null) {
    if (detectSource) {
      this._kickNative(detectSource, width, height, timestampMs);
    }

    const nativeFresh =
      this._nativeBox !== null && timestampMs - this._nativeAtMs <= NATIVE_FRESH_MS;

    // 1. Temporal KLT-lite template tracking from prior frame when already locked.
    let templateMotionPx = 0;
    let predictedBox = this._box;
    if (this._box && this._hasTemplate && rgba && width >= 16 && height >= 16) {
      const shift = trackTemplateShift(
        rgba,
        width,
        height,
        this._box,
        this._template,
        this._scratch,
      );
      if (shift.valid) {
        templateMotionPx = Math.hypot(shift.dxPx, shift.dyPx);
        predictedBox = [
          clamp(this._box[0] + shift.dxPx / width, 0, Math.max(0, 1 - this._box[2])),
          clamp(this._box[1] + shift.dyPx / height, 0, Math.max(0, 1 - this._box[3])),
          this._box[2],
          this._box[3],
        ];
      }
    }

    // 2. Run pure-JS skin-ellipse detector (also gives skinFraction for uniform/no-face guards).
    const skin = detectSkinFace(rgba, width, height, predictedBox);

    let measuredBox = null;
    let mode = "guide";
    let confidence = 0;
    let multipleFaces = false;

    if (nativeFresh) {
      measuredBox = this._nativeBox;
      mode = "native";
      confidence = 0.96;
      multipleFaces = this._nativeMultiple;
    } else if (skin.faceBox) {
      measuredBox = skin.faceBox;
      mode = "skin";
      confidence = skin.confidence;
      multipleFaces = skin.multipleFaces;
    }

    let boxJumpPx = 0;
    if (measuredBox) {
      if (predictedBox) {
        const dx = (measuredBox[0] + measuredBox[2] * 0.5 - (predictedBox[0] + predictedBox[2] * 0.5)) * width;
        const dy = (measuredBox[1] + measuredBox[3] * 0.5 - (predictedBox[1] + predictedBox[3] * 0.5)) * height;
        boxJumpPx = Math.hypot(dx, dy);
        // Adaptive low-pass filter: smooth steady frames, track deliberate leaning quickly.
        const normDist = Math.hypot(
          measuredBox[0] - predictedBox[0],
          measuredBox[1] - predictedBox[1],
          measuredBox[2] - predictedBox[2],
          measuredBox[3] - predictedBox[3],
        );
        const alpha = normDist > 0.05 ? 0.44 : mode === "native" ? 0.32 : 0.24;
        this._box = [
          predictedBox[0] + alpha * (measuredBox[0] - predictedBox[0]),
          predictedBox[1] + alpha * (measuredBox[1] - predictedBox[1]),
          predictedBox[2] + alpha * (measuredBox[2] - predictedBox[2]),
          predictedBox[3] + alpha * (measuredBox[3] - predictedBox[3]),
        ];
      } else {
        this._box = [...measuredBox];
      }
      this._lastLockMs = timestampMs;
      if (rgba && width >= 16 && height >= 16) {
        extractLumaPatch(rgba, width, height, this._box, this._template);
        this._hasTemplate = true;
      }
      const instantMotion = Math.max(templateMotionPx, boxJumpPx * 0.6);
      this._motionPx = 0.65 * this._motionPx + 0.35 * instantMotion;

      return {
        rois: roisFromFaceBox(this._box),
        faceBox: [...this._box],
        faceLocked: true,
        skinPresent: true,
        faceConfidence: Math.round(confidence * 1000) / 1000,
        motionPx: Math.round(this._motionPx * 100) / 100,
        multipleFaces,
        mode,
      };
    }

    // Brief hold window across momentary blinks/occlusions before releasing lock.
    if (this._box && timestampMs - this._lastLockMs <= NO_FACE_HOLD_MS) {
      this._box = predictedBox;
      this._motionPx = 0.7 * this._motionPx + 0.3 * templateMotionPx;
      return {
        rois: roisFromFaceBox(this._box),
        faceBox: [...this._box],
        faceLocked: true,
        skinPresent: skin.skinFraction >= 0.015,
        faceConfidence: 0.45,
        motionPx: Math.round(this._motionPx * 100) / 100,
        multipleFaces: false,
        mode: "skin",
      };
    }

    // Lost lock or uniform synthetic skin patch: release box and fall back to centered guides.
    this._box = null;
    this._hasTemplate = false;
    this._motionPx = 0;

    return {
      rois: DEFAULT_ROIS.map((r) => [...r]),
      faceBox: null,
      faceLocked: false,
      skinPresent: skin.uniformSkin,
      faceConfidence: skin.uniformSkin ? skin.confidence : 0,
      motionPx: 0,
      multipleFaces: false,
      mode: "guide",
    };
  }
}
