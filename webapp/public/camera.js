// Browser-local camera capture with automatic face/forehead/cheek ROI tracking
// and float32 rPPG model inference (built-in POS/CHROM or loaded MirrXor weights).
// Zero frame storage, zero external network access.
import { DEFAULT_ROIS, FaceTracker } from "./face_tracker.mjs";
import { ModelRuntime, WINDOW_SAMPLES } from "./model_runtime.mjs";
import { evaluateCaptureGates } from "./cg_gate.mjs";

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

function resampleWindow(samples, end) {
  const rgb = new Array(WINDOW_SAMPLES);
  const background = new Float64Array(WINDOW_SAMPLES);
  const cgRois = Array.from({ length: 3 }, () => [
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
  ]);
  const cgBg = Array.from({ length: 2 }, () => [
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
    new Float64Array(WINDOW_SAMPLES),
  ]);
  const cgClip = Array.from({ length: 3 }, () => new Float64Array(WINDOW_SAMPLES));
  let bgVisibleCount = 0;
  let j = 0;
  for (let i = 0; i < WINDOW_SAMPLES; i++) {
    const t = end - 20000 + (i * 1000) / 30;
    while (j + 1 < samples.length && samples[j + 1].t < t) j++;
    const a = samples[j];
    const b = samples[Math.min(j + 1, samples.length - 1)];
    const dt = b.t - a.t;
    const w = dt > 0 ? Math.max(0, Math.min(1, (t - a.t) / dt)) : 0;
    rgb[i] = [0, 1, 2].map((r) => {
      const rr = a.colors[r][0] + w * (b.colors[r][0] - a.colors[r][0]);
      const gg = a.colors[r][1] + w * (b.colors[r][1] - a.colors[r][1]);
      const bb = a.colors[r][2] + w * (b.colors[r][2] - a.colors[r][2]);
      cgRois[r][0][i] = rr;
      cgRois[r][1][i] = gg;
      cgRois[r][2][i] = bb;
      cgClip[r][i] = (a.fClip?.[r] ?? 0) + w * ((b.fClip?.[r] ?? 0) - (a.fClip?.[r] ?? 0));
      return [rr, gg, bb];
    });
    for (let k = 0; k < 2; k++) {
      for (let c = 0; c < 3; c++) {
        const av = a.bgPatches?.[k]?.[c] ?? 0;
        const bv = b.bgPatches?.[k]?.[c] ?? 0;
        cgBg[k][c][i] = av + w * (bv - av);
      }
    }
    if (a.bgVisible !== false && b.bgVisible !== false) bgVisibleCount++;
    background[i] = a.background + w * (b.background - a.background);
  }
  return {
    rgb,
    background,
    cgRois,
    cgBg,
    cgClip,
    bgVisible: bgVisibleCount >= WINDOW_SAMPLES * 0.8,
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
      };
    }
    colors.push(rgb.map((v) => v / count));
    fClip.push(clipped / (w * h));
  }

  // Probe left/right margins away from the centered/tracked face for ambient flicker & CG4/CG6.
  const bgLeft = [0, 0, 0];
  const bgRight = [0, 0, 0];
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
    const row = i * width;
    for (let k = 0; k < 2; k++) {
      const pl = 4 * (row + cols[k]);
      bgLeft[0] += pixels[pl];
      bgLeft[1] += pixels[pl + 1];
      bgLeft[2] += pixels[pl + 2];
      const pr = 4 * (row + cols[k + 2]);
      bgRight[0] += pixels[pr];
      bgRight[1] += pixels[pr + 1];
      bgRight[2] += pixels[pr + 2];
    }
  }
  const invBg = 1 / (2 * height);
  bgLeft[0] *= invBg;
  bgLeft[1] *= invBg;
  bgLeft[2] *= invBg;
  bgRight[0] *= invBg;
  bgRight[1] *= invBg;
  bgRight[2] *= invBg;
  const bgVisible =
    !track.faceBox ||
    (track.faceBox[0] > 0.12 && track.faceBox[0] + track.faceBox[2] < 0.88);

  return {
    track,
    reason: null,
    colors,
    fClip,
    hash,
    background: 0.5 * (bgLeft[1] + bgRight[1]),
    bgPatches: [bgLeft, bgRight],
    bgVisible,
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
        fClip: data.fClip,
        background: data.background,
        bgPatches: data.bgPatches,
        bgVisible: data.bgVisible,
      };
      samples.push(last);
      while (samples.length > 1 && samples[1].t <= t - 20000) samples.shift();
      if (t - samples[0].t < 20000) return publish("warming");
      if (published != null && t - published < 1000) return;
      published = t;

      if (samples.length < 300) {
        return publish("unreliable", { reason: "weak_signal" });
      }
      const { rgb, background, cgRois, cgBg, cgClip, bgVisible } =
        resampleWindow(samples, t);
      const result = runtime.estimate(rgb, background);
      let lighting = null;
      try {
        lighting = evaluateLightingPreflight({
          rois: cgRois,
          bgPatches: cgBg,
          fClip: cgClip,
          fps: 30,
          bgVisible,
        });
      } catch {
        lighting = null;
      }
      publish(result.bpm != null ? "ready" : "unreliable", {
        ...result,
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
