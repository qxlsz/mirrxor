// Browser-local camera capture with automatic face/forehead/cheek ROI tracking
// and float32 rPPG model inference (built-in POS/CHROM or loaded MirrXor weights).
// Zero frame storage, zero external network access.
import { DEFAULT_ROIS, FaceTracker, skinProbability } from "./face_tracker.mjs";
import { ModelRuntime, WINDOW_SAMPLES } from "./model_runtime.mjs";
import {
  N_RS_ROWS,
  evaluateFlickerPreflight,
  median,
} from "./flicker_veto.mjs";

const GAP = 550;
const FALLBACK_SIZE = 160;
const MAX_ANALYSIS_W = 320;
const MAX_ANALYSIS_H = 240;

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

const PATCH_NAMES = Object.freeze(["L1", "R1", "L2", "R2"]);
const MIN_RS_ROW_PIXELS = 8;

function pixelLuma(pixels, idx) {
  return 0.299 * pixels[idx] + 0.587 * pixels[idx + 1] + 0.114 * pixels[idx + 2];
}

function measurePatch(pixels, width, height, x0, y0, x1, y1) {
  const pw = x1 - x0;
  const ph = y1 - y0;
  if (pw < 4 || ph < 4) {
    return {
      rgb: [0, 0, 0],
      yMean: 0,
      clippedFrac: 1,
      skinFrac: 0,
      sobelMaxGrad: 0,
      validPixelCount: 0,
    };
  }
  const total = pw * ph;
  let clipped = 0;
  let skin = 0;
  let valid = 0;
  let sumR = 0;
  let sumG = 0;
  let sumB = 0;
  let sumY = 0;
  let allR = 0;
  let allG = 0;
  let allB = 0;
  let allY = 0;

  for (let y = y0; y < y1; y++) {
    const rowOff = y * width;
    for (let x = x0; x < x1; x++) {
      const p = (rowOff + x) * 4;
      const r = pixels[p];
      const g = pixels[p + 1];
      const b = pixels[p + 2];
      const luma = 0.299 * r + 0.587 * g + 0.114 * b;
      allR += r;
      allG += g;
      allB += b;
      allY += luma;
      const isClipped = r >= 250 || g >= 250 || b >= 250 || luma < 20 || luma > 235;
      if (isClipped) clipped++;
      const isSkin = skinProbability(r, g, b) > 0;
      if (isSkin) skin++;
      if (!isClipped && !isSkin) {
        sumR += r;
        sumG += g;
        sumB += b;
        sumY += luma;
        valid++;
      }
    }
  }

  let sobelMaxGrad = 0;
  if (pw >= 3 && ph >= 3) {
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
  }

  const denom = valid > 0 ? valid : total;
  return {
    rgb:
      valid > 0
        ? [sumR / denom, sumG / denom, sumB / denom]
        : [allR / denom, allG / denom, allB / denom],
    yMean: (valid > 0 ? sumY : allY) / denom,
    clippedFrac: clipped / total,
    skinFrac: skin / total,
    sobelMaxGrad,
    validPixelCount: valid,
  };
}

// Safely sample row-aligned non-skin background strips outside the tracked face oval
// plus 32-bin non-skin vertical luma rows for Rule V3. Fails open if face fills frame.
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
  if (track?.faceLocked && Array.isArray(track.faceBox) && track.faceBox.length === 4) {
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

  const patches = {
    L1: measurePatch(pixels, width, height, leftX0, y1a, leftX1, y1b),
    R1: measurePatch(pixels, width, height, rightX0, y1a, rightX1, y1b),
    L2: measurePatch(pixels, width, height, leftX0, y2a, leftX1, y2b),
    R2: measurePatch(pixels, width, height, rightX0, y2a, rightX1, y2b),
  };

  const rsRowLuma = new Float64Array(N_RS_ROWS);
  let validRows = 0;
  const xStep = width > 200 ? 2 : 1;
  for (let r = 0; r < N_RS_ROWS; r++) {
    const ry0 = Math.floor((r * height) / N_RS_ROWS);
    const ry1 = Math.max(ry0 + 1, Math.floor(((r + 1) * height) / N_RS_ROWS));
    let sumY = 0;
    let valid = 0;
    for (let y = ry0; y < ry1; y++) {
      const rowOff = y * width;
      for (let x = leftX0; x < leftX1; x += xStep) {
        const p = (rowOff + x) * 4;
        const rv = pixels[p],
          gv = pixels[p + 1],
          bv = pixels[p + 2];
        const luma = 0.299 * rv + 0.587 * gv + 0.114 * bv;
        if (rv >= 250 || gv >= 250 || bv >= 250 || luma < 20 || luma > 235) continue;
        if (skinProbability(rv, gv, bv) > 0) continue;
        sumY += luma;
        valid++;
      }
      for (let x = rightX0; x < rightX1; x += xStep) {
        const p = (rowOff + x) * 4;
        const rv = pixels[p],
          gv = pixels[p + 1],
          bv = pixels[p + 2];
        const luma = 0.299 * rv + 0.587 * gv + 0.114 * bv;
        if (rv >= 250 || gv >= 250 || bv >= 250 || luma < 20 || luma > 235) continue;
        if (skinProbability(rv, gv, bv) > 0) continue;
        sumY += luma;
        valid++;
      }
    }
    if (valid >= MIN_RS_ROW_PIXELS) {
      rsRowLuma[r] = sumY / valid;
      validRows++;
    } else {
      rsRowLuma[r] = 0;
    }
  }

  return {
    patches,
    rsRowLuma,
    rsAllRowsValid: validRows === N_RS_ROWS,
  };
}

function resampleWindow(samples, end) {
  const rgb = new Array(WINDOW_SAMPLES);
  const background = new Float64Array(WINDOW_SAMPLES);
  const faceRgbResampled = [0, 1, 2].map(() => [
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
  ]);
  const bgAlignedRgbResampled = {};
  for (const name of PATCH_NAMES) {
    bgAlignedRgbResampled[name] = [
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
      new Float64Array(WINDOW_SAMPLES),
    ];
  }
  const rsRowLumaResampled = Array.from(
    { length: N_RS_ROWS },
    () => new Float64Array(WINDOW_SAMPLES),
  );

  let j = 0;
  for (let i = 0; i < WINDOW_SAMPLES; i++) {
    const t = end - 20000 + (i * 1000) / 30;
    while (j + 1 < samples.length && samples[j + 1].t < t) j++;
    const a = samples[j];
    const b = samples[Math.min(j + 1, samples.length - 1)];
    const dt = b.t - a.t;
    const w = dt > 0 ? Math.max(0, Math.min(1, (t - a.t) / dt)) : 0;
    rgb[i] = [0, 1, 2].map((r) => {
      const rv = a.colors[r][0] + w * (b.colors[r][0] - a.colors[r][0]);
      const gv = a.colors[r][1] + w * (b.colors[r][1] - a.colors[r][1]);
      const bv = a.colors[r][2] + w * (b.colors[r][2] - a.colors[r][2]);
      faceRgbResampled[r][0][i] = rv;
      faceRgbResampled[r][1][i] = gv;
      faceRgbResampled[r][2][i] = bv;
      return [rv, gv, bv];
    });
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
      rsRowLumaResampled[r][i] = ra[r] + w * (rb[r] - ra[r]);
    }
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
  };
}

function sampleFrame(ctx, video, width, height, tracker, nowMs) {
  ctx.drawImage(video, 0, 0, width, height);
  const pixels = ctx.getImageData(0, 0, width, height).data;
  const track = tracker.update(pixels, width, height, nowMs, video);

  if (!track.faceLocked && !track.skinPresent) {
    return { track, reason: "no_face", colors: null };
  }
  if (track.multipleFaces) {
    return { track, reason: "multiple_faces", colors: null };
  }
  if (track.faceLocked && track.motionPx > Math.max(10, width * 0.08)) {
    return { track, reason: "motion", colors: null };
  }

  let hash = 2166136261;
  const colors = [];
  for (const box of track.rois) {
    const x = Math.max(0, Math.min(width - 1, Math.round(box[0] * width)));
    const y = Math.max(0, Math.min(height - 1, Math.round(box[1] * height)));
    const w = Math.max(1, Math.min(width - x, Math.round(box[2] * width)));
    const h = Math.max(1, Math.min(height - y, Math.round(box[3] * height)));
    const rgb = [0, 0, 0];
    let count = 0;
    for (let i = y; i < y + h; i++) {
      for (let j = x; j < x + w; j++) {
        const p = (i * width + j) * 4;
        const r = pixels[p],
          g = pixels[p + 1],
          b = pixels[p + 2];
        hash = Math.imul(hash ^ ((r << 16) | (g << 8) | b), 16777619);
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
      };
    }
    colors.push(rgb.map((v) => v / count));
  }

  // Probe left/right margins away from the centered/tracked face for ambient flicker.
  let background = 0;
  const cols =
    width === FALLBACK_SIZE
      ? [8, 16, 143, 151]
      : [
          Math.round(width * 0.05),
          Math.round(width * 0.1),
          Math.round(width * 0.9) - 1,
          Math.round(width * 0.95) - 1,
        ];
  for (let i = 0; i < height; i++) {
    for (const col of cols) background += pixels[4 * (i * width + col) + 1];
  }

  const bgStrips = sampleBackgroundStrips(pixels, width, height, track);

  return {
    track,
    reason: null,
    colors,
    hash,
    background: background / (4 * height),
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
  let stream,
    track,
    handle,
    timer,
    closed = false,
    last,
    published,
    previousStatus,
    previousReason,
    smoothFps = 0,
    lastTrack = {
      rois: DEFAULT_ROIS.map((r) => [...r]),
      faceBox: null,
      faceLocked: false,
      faceConfidence: 0,
      motionPx: 0,
      mode: "guide",
    };
  const lifetime = new AbortController();

  function publish(status, result = {}) {
    const reason = result.reason ?? null;
    if (status !== "ready" && previousStatus === status && previousReason === reason) {
      return;
    }
    previousStatus = status;
    previousReason = reason;
    onReading({
      timestampMs: Date.now(),
      rois: lastTrack.rois,
      faceBox: lastTrack.faceBox,
      faceLocked: lastTrack.faceLocked,
      faceConfidence: lastTrack.faceConfidence,
      motionPx: lastTrack.motionPx,
      trackerMode: lastTrack.mode,
      fps: smoothFps,
      model: runtime.activeName,
      status,
      bpm: null,
      snrDb: null,
      trace: [],
      ...result,
    });
  }

  function reset(status = "stale", reason = null) {
    samples.length = 0;
    last = published = undefined;
    publish(status, { reason });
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
    tracker.reset();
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

      const data = sampleFrame(ctx, video, width, height, tracker, now);
      lastTrack = data.track;
      onTrack({ ...lastTrack, fps: smoothFps });

      if (!data.colors) {
        return reset("unreliable", data.reason || "no_face");
      }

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
      const win = resampleWindow(samples, t);
      const result = runtime.estimate(win.rgb, win.background);
      const flicker = evaluateFlickerPreflight({
        candidateBpm: result.bpm,
        timesSec: win.timesSec,
        faceRgbResampled: win.faceRgbResampled,
        bgAlignedRgbResampled: win.bgAlignedRgbResampled,
        bgHygiene: win.bgHygiene,
        rsRowLumaResampled: win.rsRowLumaResampled,
        rsAvailable: win.rsAvailable,
      });
      if (result.bpm != null && flicker.vetoed) {
        return publish("unreliable", {
          ...result,
          bpm: null,
          trace: [],
          reason: flicker.reason,
          flicker,
        });
      }
      publish(result.bpm != null ? "ready" : "unreliable", {
        ...result,
        flicker,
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
