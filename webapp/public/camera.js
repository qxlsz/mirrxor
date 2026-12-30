// Browser-local camera capture with automatic face/forehead/cheek ROI tracking
// and float32 rPPG model inference (built-in POS/CHROM or loaded MirrXor weights).
// Zero frame storage, zero external network access.
import { DEFAULT_ROIS, FaceTracker, detectSkinFace } from "./face_tracker.mjs";
import { KltFaceRoiTracker } from "./klt_tracker.mjs";
import { ModelRuntime, WINDOW_SAMPLES } from "./model_runtime.mjs";

const GAP = 550;
const FALLBACK_SIZE = 160;
const MAX_ANALYSIS_W = 320;
const MAX_ANALYSIS_H = 240;
const KLT_KEYFRAME_INTERVAL_MS = 330;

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

function resampleWindow(samples, end) {
  const rgb = new Array(WINDOW_SAMPLES);
  const background = new Float64Array(WINDOW_SAMPLES);
  let j = 0;
  for (let i = 0; i < WINDOW_SAMPLES; i++) {
    const t = end - 20000 + (i * 1000) / 30;
    while (j + 1 < samples.length && samples[j + 1].t < t) j++;
    const a = samples[j];
    const b = samples[Math.min(j + 1, samples.length - 1)];
    const dt = b.t - a.t;
    const w = dt > 0 ? Math.max(0, Math.min(1, (t - a.t) / dt)) : 0;
    rgb[i] = [0, 1, 2].map((r) => [
      a.colors[r][0] + w * (b.colors[r][0] - a.colors[r][0]),
      a.colors[r][1] + w * (b.colors[r][1] - a.colors[r][1]),
      a.colors[r][2] + w * (b.colors[r][2] - a.colors[r][2]),
    ]);
    background[i] = a.background + w * (b.background - a.background);
  }
  return { rgb, background };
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

  return {
    track,
    reason: null,
    colors,
    hash,
    background: background / (4 * height),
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

  function publish(status, result = {}) {
    const reason = result.reason ?? null;
    const resets = lastTrack.trackerResets ?? 0;
    if (
      status !== "ready" &&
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

      last = { t, now, colors: data.colors, background: data.background };
      samples.push(last);
      while (samples.length > 1 && samples[1].t <= t - 20000) samples.shift();
      if (t - samples[0].t < 20000) return publish("warming");
      if (published != null && t - published < 1000) return;
      published = t;

      if (samples.length < 300) {
        return publish("unreliable", { reason: "weak_signal" });
      }
      const { rgb, background } = resampleWindow(samples, t);
      const result = runtime.estimate(rgb, background);
      publish(result.bpm != null ? "ready" : "unreliable", result);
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
