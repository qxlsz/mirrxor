import { watchSync } from "./watch.js";
import { wearables } from "./wearables.js";
import { startCamera } from "./camera.js";
import { createPair } from "./pair.js";
import { feedbackPanel } from "./account.mjs";
import { ModelRuntime } from "./model_runtime.mjs";
import { SessionStats, formatDuration } from "./session_stats.mjs";
import { bleBridge } from "./ble.js";

const $ = (id) => document.getElementById(id);
const runtime = new ModelRuntime();
const stats = new SessionStats();
let kltEnabled =
  new URLSearchParams(globalThis.location?.search || "").get("klt") === "1";
stats.kltEnabled = kltEnabled;
const kltToggle = $("kltToggle");
if (kltToggle) {
  kltToggle.checked = kltEnabled;
  kltToggle.addEventListener("change", () => {
    kltEnabled = kltToggle.checked;
    stats.kltEnabled = kltEnabled;
    render();
  });
}
const sync = wearables($);
const apple = watchSync($, sync);
$("forget").addEventListener("click", apple.clear);
const feedback = feedbackPanel($);
const video = document.querySelector("video");
const pairButtons = [...document.querySelectorAll("[data-pair]")];
const initialHint = $("hint").textContent;
const clock = (seconds) =>
  [Math.floor(seconds / 60), seconds % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");

const calm = !!globalThis.matchMedia?.("(prefers-reduced-motion: reduce)")
  .matches;
const css = (name) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// The halo and status dot beat at the displayed rate. A new period waits for
// the current beat to finish so the rhythm never jumps.
const beat = document.querySelector(".kicker i");
let period = 4,
  nextPeriod = 4;
beat.onanimationiteration = () => {
  if (period === nextPeriod) return;
  period = nextPeriod;
  document.documentElement.style.setProperty("--pulse-period", period + "s");
};
function show(id, value) {
  const el = $(id);
  if (el.textContent === String(value)) return;
  el.textContent = value;
  el.classList.toggle("blank", String(value).startsWith("—"));
  if (!calm)
    el.animate?.(
      [{ opacity: 0.55, transform: "translateY(0.06em)" }, { opacity: 1 }],
      { duration: 420, easing: "cubic-bezier(0.22, 0.61, 0.36, 1)" },
    );
}

let camera, pairing, sessionStart, demoTimer, cameraReading, watchReading;
// Last valid camera estimate. Display only: it stays out of the difference,
// the export and delayed comparison, which use fresh readings alone.
let lastEstimate;
const hold = 60000;
let cameraState = "off",
  pairState = "closed";
let history = [];
const retention = 30 * 60 * 1000;
const ble = bleBridge($, {
  onBeforeConnect() {
    if (pairing) disconnect();
  },
  onState(state) {
    if (state === "connected") begin();
    render();
  },
  onReading(r) {
    if (demoTimer) return;
    begin();
    record(r.source, r);
    watchReading = r;
    render();
  },
  onDisconnect() {
    if (watchReading?.ble) watchReading = undefined;
    render();
  },
});
const states = {
  off: "Camera off",
  starting: "Awaiting access",
  running: "Finding signal",
  warming: "Collecting 20 s",
  unreliable: "Weak signal",
  stale: "Signal lost",
  loop: "Repeated frames",
  error: "Camera unavailable",
  stopped: "Camera off",
};

function begin() {
  sessionStart ??= Date.now();
  $("notice").textContent = "";
}
function record(source, reading) {
  if (!Number.isFinite(reading.bpm)) return;
  history.push({
    source,
    received: Date.now(),
    timestampMs: reading.timestampMs,
    bpm: reading.bpm,
  });
}
function drawBoxes(boxes, faceLocked = false) {
  const canvas = $("overlay");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  if (!boxes || !canvas.width) return;
  const ctx = canvas.getContext("2d");
  ctx.lineWidth = Math.max(1.25, canvas.width / 520);
  ctx.strokeStyle = faceLocked ? "#f4f4f6e6" : "#f4f4f678";
  ctx.setLineDash?.(faceLocked ? [] : [4, 4]);
  for (const [x, y, w, h] of boxes) {
    const rect = [
      x * canvas.width,
      y * canvas.height,
      w * canvas.width,
      h * canvas.height,
    ];
    ctx.strokeRect(...rect);
  }
  ctx.setLineDash?.([]);
}
// A smooth ribbon over a soft fill. Each new 20 s window scrolls in at the
// pace readings arrive, blending the previous window at the same instants. The
// tail fades out on the left and a soft dot leads at the newest end.
let plotted, wave, previous, changed, drawing;
let pace = 1000;
const step = 30;
const tint = (hex, alpha) =>
  "rgba(" +
  [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16)).join(",") +
  "," +
  alpha +
  ")";
function draw(now) {
  drawing = undefined;
  const canvas = $("trace");
  const ratio = Math.min(3, devicePixelRatio || 1);
  const w = (canvas.width = Math.round(canvas.clientWidth * ratio));
  const h = (canvas.height = Math.round(canvas.clientHeight * ratio));
  if (!wave?.length || !w) return;
  const k = calm ? 1 : Math.min(1, (now - changed) / pace);
  const peak = (x) => Math.max(0.001, ...x.map(Math.abs));
  const old = previous?.length === wave.length ? previous : null;
  const scale =
    (h * 0.36) / (old ? peak(old) + (peak(wave) - peak(old)) * k : peak(wave));
  const at = (x, i) => {
    const j = Math.floor(i);
    return x[j] + ((x[Math.min(j + 1, x.length - 1)] ?? x[j]) - x[j]) * (i - j);
  };
  const last = wave.length - 1;
  const value = (i) => {
    const a = i + step * k,
      b = a - step;
    if (!old || a > last) return at(wave, Math.max(0, b));
    return b < 0 ? at(old, a) : at(old, a) + (at(wave, b) - at(old, a)) * k;
  };
  const ctx = canvas.getContext("2d");
  const ink = css("--ink"),
    accent = css("--accent");
  const right = w - 12 * ratio;
  const mid = h * 0.46;
  // Every second sample is a knot of a Catmull-Rom spline drawn as cubics.
  const knots = [];
  for (let i = 0; i <= last; i += 2)
    knots.push([(i * right) / last, mid - value(i) * scale]);
  if (last % 2) knots.push([right, mid - value(last) * scale]);
  const curve = () => {
    ctx.beginPath();
    ctx.moveTo(...knots[0]);
    for (let i = 0; i < knots.length - 1; i++) {
      const a = knots[Math.max(0, i - 1)],
        b = knots[i],
        c = knots[i + 1],
        d = knots[Math.min(knots.length - 1, i + 2)];
      ctx.bezierCurveTo(
        b[0] + (c[0] - a[0]) / 6,
        b[1] + (c[1] - a[1]) / 6,
        c[0] - (d[0] - b[0]) / 6,
        c[1] - (d[1] - b[1]) / 6,
        c[0],
        c[1],
      );
    }
  };
  const fill = ctx.createLinearGradient(0, mid - h * 0.36, 0, h);
  fill.addColorStop(0, tint(accent, 0.2));
  fill.addColorStop(1, tint(accent, 0));
  curve();
  ctx.lineTo(right, h);
  ctx.lineTo(0, h);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  curve();
  ctx.strokeStyle = ink;
  ctx.lineWidth = 1.75 * ratio;
  ctx.lineJoin = ctx.lineCap = "round";
  ctx.stroke();
  const fade = ctx.createLinearGradient(0, 0, right, 0);
  fade.addColorStop(0, "rgba(0,0,0,0)");
  fade.addColorStop(0.45, "rgba(0,0,0,1)");
  ctx.globalCompositeOperation = "destination-in";
  ctx.fillStyle = fade;
  ctx.fillRect(0, 0, w, h);
  ctx.globalCompositeOperation = "source-over";
  const glow = calm ? 0.5 : 0.5 + 0.5 * Math.sin(now / (160 * period));
  const [x, y] = knots.at(-1);
  ctx.fillStyle = tint(accent, 0.16 + 0.1 * glow);
  ctx.beginPath();
  ctx.arc(x, y, (7 + 3 * glow) * ratio, 0, 2 * Math.PI);
  ctx.fill();
  ctx.shadowColor = accent;
  ctx.shadowBlur = (8 + 10 * glow) * ratio;
  ctx.fillStyle = accent;
  ctx.beginPath();
  ctx.arc(x, y, 3.5 * ratio, 0, 2 * Math.PI);
  ctx.fill();
  if (!calm) drawing = requestAnimationFrame(draw);
}
function plot(samples) {
  if (plotted === samples) return;
  previous = plotted && samples ? plotted : null;
  plotted = wave = samples;
  const now = performance.now();
  if (previous) pace = Math.min(1400, Math.max(600, now - changed));
  changed = now;
  document.body.classList.toggle("traced", !!samples?.length);
  $("empty").hidden = !!samples?.length;
  if (drawing == null) draw(changed);
}
new ResizeObserver(() => {
  plotted = null;
  render();
}).observe($("trace").parentElement);

function render() {
  sync.relay(pairState === "connected");
  sync.ble(ble.active);
  const now = Date.now();
  const demo = !!demoTimer;
  ble.setDemo(demo);
  const streaming = !!camera && cameraState !== "starting";
  const active = sessionStart != null;
  const age = (r) =>
    r.arrived == null ? now - r.timestampMs : performance.now() - r.arrived;
  const fresh = (r, limit) =>
    r && age(r) >= 0 && age(r) <= limit && Number.isFinite(r.bpm);
  const cam = fresh(cameraReading, 3000) && cameraState === "ready";
  const held =
    !cam && camera && performance.now() - lastEstimate?.at <= hold
      ? lastEstimate
      : null;
  const watch = fresh(watchReading, 10000);
  const manual = watchReading?.source === "manual";
  const skew =
    cam && watch
      ? Math.abs(cameraReading.timestampMs - watchReading.timestampMs)
      : Infinity;
  const aligned = !manual && skew <= 2000;
  if (aligned && cam && watch && !demo) {
    stats.recordWatchPair(
      cameraReading.bpm,
      watchReading.bpm,
      cameraReading.timestampMs + ":" + watchReading.timestampMs,
    );
  }
  while (history.length && now - history[0].received > retention)
    history.shift();
  document.body.classList.toggle("active", active);
  document.body.classList.toggle("streaming", streaming);
  document.body.classList.toggle("synthetic", demo);
  document.body.classList.toggle("held", !!held);
  for (const state of ["waiting", "connected", "expired", "error"])
    document.body.classList.toggle("pair-" + state, pairState === state);
  for (const button of pairButtons) {
    button.hidden = demo;
    button.disabled = !!pairing;
  }
  const mode = demo ? "Demo" : active ? "Live" : "Standby";
  if ($("mode").textContent !== mode) $("mode").textContent = mode;
  $("elapsed").textContent = clock(
    active ? Math.max(0, Math.floor((now - sessionStart) / 1000)) : 0,
  );
  $("start").hidden = !!camera || demo;
  $("stop").hidden = !active && !pairing && !ble.active;
  $("showWatch").disabled = demo;
  $("pair").hidden = demo;
  $("pair").disabled = !!pairing;
  $("pair").lastElementChild.textContent =
    pairState === "connected" ? "Paired" : "Pair Watch";
  $("demo").hidden = active || !!pairing || ble.active;
  $("export").disabled = !history.length || demo;
  $("feed").textContent = demo
    ? "Synthetic · Camera off"
    : streaming
      ? "Camera on"
      : states[cameraState];
  const hint = demo
    ? "Simulated readings only. No camera or Watch in use."
    : streaming
      ? "Face the camera in even light. Forehead and cheek regions track automatically."
      : initialHint;
  if ($("hint").textContent !== hint) $("hint").textContent = hint;
  const rate = cam
    ? cameraReading.bpm
    : held
      ? held.bpm
      : watch
        ? watchReading.bpm
        : null;
  nextPeriod = rate ? Math.round(6000 / rate) / 100 : 4;
  show("cam", cam ? Math.round(cameraReading.bpm) : held ? Math.round(held.bpm) : "—");
  const synced = !demo && !pairing && !ble.active && !watch ? apple.latest : null;
  show("bpm", watch ? Math.round(watchReading.bpm) : synced ? Math.round(synced.bpm) : "—");
  const timing = (r) => Math.floor(age(r) / 1000) + " s ago";
  const status = states[cameraState] || "Signal lost";
  $("camTime").textContent = cam
    ? "20 s window · " + timing(cameraReading)
    : held
      ? status +
        " · held " +
        Math.floor((performance.now() - held.at) / 1000) +
        " s ago"
      : status;
  $("source").textContent = manual
    ? "Manual"
    : watch && watchReading?.ble
      ? "Bluetooth HR"
      : synced
        ? "Apple Health"
        : "Watch";
  const watchTime = synced
    ? "Synced · " + synced.time
    : watch
      ? (demo ? "Synthetic" : watchReading?.ble ? "Bluetooth" : "Received") +
        " · " +
        timing(watchReading)
      : ble.state === "reconnecting"
        ? "Bluetooth reconnecting"
        : ble.state === "connected"
          ? ble.contactLost
            ? "Check sensor contact"
            : "Awaiting Bluetooth HR"
          : watchReading
            ? "No fresh reading"
            : {
                waiting: "Waiting for scan",
                connected: "Awaiting reading",
                expired: "Pairing expired",
                error: "Pairing failed",
              }[pairState] || "Not paired";
  if ($("watchTime").textContent !== watchTime)
    $("watchTime").textContent = watchTime;
  $("watchTime").title =
    watch && !demo
      ? "Sender timestamp · " + new Date(watchReading.timestampMs).toISOString()
      : "";
  $("alignment").textContent = manual
    ? "Manual entry excluded"
    : aligned
      ? "End times within 2 s"
      : cam && watch
        ? "Over 2 s apart"
        : "Waiting for both sources";
  show(
    "gap",
    aligned
      ? Math.abs(Math.round(cameraReading.bpm) - Math.round(watchReading.bpm))
      : "—",
  );
  $("chartTitle").textContent = demo ? "Synthetic signal" : "Waveform";
  $("empty").textContent = camera
    ? $("camTime").textContent
    : "Waiting for camera signal";
  plot(cam ? cameraReading.trace : held?.trace);
  renderStats(demo, active);
}

function setText(id, value) {
  const el = $(id);
  if (el && el.textContent !== String(value)) el.textContent = String(value);
}

function renderStats(demo, active) {
  const camActive = !!camera;
  const snap = stats.snapshot();
  setText("statFresh", formatDuration(snap.freshSec));
  setText("statWarmup", formatDuration(snap.warmupSec));
  setText("statWithheld", formatDuration(snap.withheldSec));
  setText("statLost", formatDuration(snap.lostSec));
  setText(
    "statCause",
    snap.topWithholdCause === "none" ? "—" : snap.topWithholdCause,
  );
  setText("statSnr", snap.snrDb == null ? "—" : snap.snrDb.toFixed(1) + " dB");
  setText("statFps", snap.fps > 0 ? snap.fps.toFixed(1) + " fps" : "—");
  setText(
    "statFace",
    !camActive
      ? "Standby"
      : stats.faceLocked
        ? "Locked (" + stats.trackerMode + ")"
        : cameraState === "unreliable" && stats.topWithholdCause === "no face"
          ? "No face"
          : "Tracking",
  );
  setText("statPairs", snap.watchPairs);
  setText("statMae", snap.maeBpm == null ? "—" : snap.maeBpm.toFixed(1) + " bpm");
  setText(
    "statBias",
    snap.biasBpm == null
      ? "—"
      : (snap.biasBpm > 0 ? "+" : "") + snap.biasBpm.toFixed(1) + " bpm",
  );
  setText("statModel", snap.modelName);
  setText(
    "statTracker",
    kltEnabled
      ? stats.trackerMode === "klt" && active
        ? "KLT 30 Hz (active)"
        : "KLT 30 Hz (opt-in)"
      : "Standard",
  );
  setText("statTrackerResets", snap.trackerResets);

  const flk = stats.flickerSnapshot();
  let flickerLabel = "Standby";
  if (demo) {
    flickerLabel = "Demo";
  } else if (camActive) {
    if (flk.status === "vetoed") {
      const codes = flk.triggers
        .map((r) =>
          r === "flicker_bg_peak"
            ? "V1"
            : r === "flicker_bg_msc"
              ? "V2"
              : r === "flicker_rs_banding"
                ? "V3"
                : r,
        )
        .join("/");
      flickerLabel = codes ? "Vetoed (" + codes + ")" : "Vetoed";
    } else if (flk.status === "clear") {
      flickerLabel = flk.vfrDanger ? "Clear · VFR" : "Clear";
    } else if (flk.status === "bg_unavailable") {
      flickerLabel = flk.vfrDanger ? "No bg · VFR" : "No bg";
    } else {
      flickerLabel = "Checking";
    }
  }
  setText("statFlicker", flickerLabel);
  if ($("statFlicker")) {
    $("statFlicker").title =
      camActive && !demo
        ? "BG patches: " +
          flk.bgPatches +
          "/4 · VFR danger: " +
          (flk.vfrDanger ? "yes" : "no") +
          " · Vetoes: " +
          flk.vetoCount
        : "";
  }

  setText(
    "statCapture",
    demo ? "Synthetic demo (no camera)" : camActive ? stats.captureLabel : "Standby",
  );

  const lightingRow = $("statLightingRow");
  if (demo) {
    if (lightingRow?.dataset) lightingRow.dataset.severity = "standby";
    setText("statLighting", "Demo");
    setText(
      "statLightingHint",
      "Synthetic signal; live lighting preflight inactive.",
    );
  } else if (!camActive) {
    if (lightingRow?.dataset) lightingRow.dataset.severity = "standby";
    setText("statLighting", "Standby");
    setText(
      "statLightingHint",
      "Calibrated CG1–CG6 preflight active when camera runs.",
    );
  } else if (snap.cgWindows === 0) {
    if (lightingRow?.dataset) lightingRow.dataset.severity = "standby";
    setText("statLighting", "Collecting 20 s");
    setText(
      "statLightingHint",
      "Calibrated CG1–CG6 preflight checks lighting on each 20 s window.",
    );
  } else {
    if (lightingRow?.dataset) lightingRow.dataset.severity = snap.cgStatus;
    const bgNote = snap.cgBgVisible === false ? " · bg occluded" : "";
    setText("statLighting", stats.cgHeadline + bgNote);
    setText("statLightingHint", stats.cgMessage || "Steady lighting for sensing.");
  }

  const summaryBits = [
    snap.modelName,
    snap.fps > 0 ? Math.round(snap.fps) + " fps" : null,
    snap.snrDb != null ? "SNR " + snap.snrDb.toFixed(1) + " dB" : null,
    active ? "Fresh " + formatDuration(snap.freshSec) : null,
  ].filter(Boolean);
  setText(
    "statsSummary",
    active ? "Fresh " + formatDuration(snap.freshSec) : "Standby",
  );
  setText(
    "statsPill",
    active
      ? summaryBits.join(" · ")
      : runtime.activeName + " · Session stats",
  );
  if (demo) setText("statsSummary", "Demo");
}

let publicModelUrl = null;
let modelConfigChecked = false;
function updateModelControls(message) {
  const info = runtime.info;
  stats.setModelName(info.name);
  setText("modelSummary", info.custom ? info.name : "POS baseline");
  setText("statModel", info.name);
  if ($("resetModel")) $("resetModel").hidden = !info.custom;
  if (message) setText("modelStatus", message);
  render();
}

async function checkPublicModel() {
  if (modelConfigChecked) return;
  modelConfigChecked = true;
  try {
    const res = await fetch("/api/model-config", { cache: "no-store" });
    if (!res.ok) return;
    const data = await res.json();
    if (data?.publicModelUrl && $("loadPublicModel")) {
      publicModelUrl = data.publicModelUrl;
      $("loadPublicModel").hidden = false;
    }
  } catch {}
}

$("modelPanel")?.addEventListener?.("toggle", () => {
  if ($("modelPanel").open) checkPublicModel();
});

$("modelFiles")?.addEventListener?.("change", async (e) => {
  const files = e.target.files;
  if (!files?.length) return;
  try {
    const info = await runtime.loadLocalFiles(files);
    updateModelControls(
      "Loaded " +
        info.name +
        " (" +
        info.architecture +
        ", " +
        info.totalParams +
        " f32 params) in browser RAM.",
    );
  } catch (err) {
    setText("modelStatus", "Weights rejected: " + (err?.message || "invalid bundle"));
  } finally {
    e.target.value = "";
  }
});

$("loadPublicModel")?.addEventListener?.("click", async () => {
  if (!publicModelUrl) return;
  setText("modelStatus", "Loading hosted MirrXor weights…");
  try {
    const info = await runtime.loadFromUrl(publicModelUrl);
    updateModelControls(
      "Loaded " +
        info.name +
        " (" +
        info.architecture +
        ", " +
        info.totalParams +
        " f32 params) in browser RAM.",
    );
  } catch (err) {
    setText("modelStatus", "Could not load hosted weights: " + (err?.message || "error"));
  }
});

$("resetModel")?.addEventListener?.("click", () => {
  runtime.resetToBuiltin();
  updateModelControls("Built-in multi-ROI POS/CHROM active.");
});

$("start").onclick = () => $("consent").showModal();
$("allow").onclick = async () => {
  $("consent").close();
  const current = (camera = new AbortController());
  stats.start(runtime.activeName);
  stats.kltEnabled = kltEnabled;
  feedback.begin();
  begin();
  cameraState = "starting";
  render();
  function fail() {
    if (camera !== current) return;
    const snap = stats.snapshot();
    stats.stop();
    feedback.finish(history, snap);
    apple.clear();
    sync.stop();
    camera = cameraReading = lastEstimate = undefined;
    if (!history.length && pairState !== "connected" && !ble.active)
      sessionStart = undefined;
    cameraState = "error";
    drawBoxes();
    $("notice").textContent =
      "Camera unavailable. Check camera permission and use HTTPS or localhost.";
    render();
  }
  try {
    await startCamera(video, {
      signal: current.signal,
      runtime,
      useKlt: () => kltEnabled,
      onState(state) {
        if (camera !== current) return;
        if (state === "error" || state === "stopped") return fail();
        if (state === "running") sync.start();
        cameraState = state;
        stats.onCameraState(state);
        render();
      },
      onTrack(t) {
        if (camera !== current) return;
        drawBoxes(t.rois, t.faceLocked);
        stats.faceLocked = t.faceLocked;
        stats.faceConfidence = t.faceConfidence;
        stats.motionPx = t.motionPx;
        stats.trackerMode = t.mode;
        stats.kltEnabled = !!t.kltEnabled;
        if (Number.isInteger(t.trackerResets) && t.trackerResets >= 0) {
          stats.trackerResets = Math.max(stats.trackerResets, t.trackerResets);
        }
        if (Number.isFinite(t.fps) && t.fps > 0) {
          stats.fps = Math.round(t.fps * 10) / 10;
        }
        if (t.capture) {
          stats.updateCapture(t.capture);
        }
      },
      onReading(r) {
        if (camera !== current) return;
        cameraReading = r;
        cameraState = r.status;
        stats.onReading(r);
        drawBoxes(r.rois, r.faceLocked);
        if (r.status === "ready") {
          lastEstimate = { bpm: r.bpm, trace: r.trace, at: performance.now() };
          record("webcam", r);
          sync.record(r);
        }
        render();
      },
    });
  } catch {
    fail();
  }
};

function hidePair() {
  $("qr").hidden = true;
  $("qr").removeAttribute("src");
  $("copy").disabled = true;
  $("copy").textContent = "Copy private link";
  $("pairing").close();
}
function disconnect(state = "closed") {
  const previous = pairing;
  pairing = watchReading = undefined;
  pairState = state;
  previous?.connection?.close();
  hidePair();
  render();
}
function tick() {
  stats.tick();
  if (pairState === "waiting" && pairing?.connection) {
    const remaining = Math.ceil(
      (pairing.connection.deadline - performance.now()) / 1000,
    );
    if (remaining <= 0) {
      hidePair();
      return;
    }
    $("expiry").textContent = "Code expires in " + clock(remaining);
  }
  render();
}
$("pair").onclick = async () => {
  if (ble.active) void ble.disconnect({ clearData: true });
  const current = (pairing = {});
  pairState = "waiting";
  $("expiry").textContent = "Creating a private code…";
  $("pairing").showModal();
  render();
  try {
    const connection = await createPair({
      onState(state) {
        if (pairing !== current) return;
        pairState = state;
        if (state === "connected") {
          hidePair();
          begin();
        } else if (state !== "waiting") return disconnect(state);
        render();
      },
      onReading(r) {
        if (pairing !== current || pairState !== "connected") return;
        // Decide once. A future-dated value must never appear later as clocks catch up.
        const sampleAge = Date.now() - r.timestampMs;
        if (sampleAge < -5000) return;
        record(r.source, r);
        if (sampleAge <= 10000) watchReading = r;
        render();
      },
    });
    if (pairing !== current) return connection.close();
    current.connection = connection;
    if (pairState === "waiting") {
      $("qr").src = connection.qrDataUrl;
      $("qr").hidden = false;
      $("copy").disabled = !connection.copyLink;
    }
    tick();
  } catch {
    if (pairing === current) disconnect("error");
  }
};
$("copy").onclick = async () => {
  const current = pairing;
  let label = "Copied";
  try {
    await current.connection.copyLink();
  } catch {
    label = "Copy failed · Scan instead";
  }
  if (current === pairing && pairState === "waiting")
    $("copy").textContent = label;
};
$("pairing").oncancel = () => disconnect();
for (const button of pairButtons) button.onclick = () => $("pair").onclick();
for (const button of document.querySelectorAll("[data-dismiss]")) {
  button.onclick = () =>
    button.closest("dialog") === $("pairing")
      ? disconnect()
      : $("consent").close();
}

$("export").onclick = () => {
  if (demoTimer || !history.length) return;
  const snap = stats.snapshot();
  const flk = stats.flickerSnapshot();
  const csv = [
    "source,timestamp_ms,bpm,status",
    ...history.map((r) =>
      [r.source, r.timestampMs, r.bpm, "provisional"].join(","),
    ),
    "",
    "session_stat,value",
    "model," + snap.modelName,
    "fresh_sec," + snap.freshSec,
    "warmup_sec," + snap.warmupSec,
    "withheld_sec," + snap.withheldSec,
    "lost_sec," + snap.lostSec,
    "top_withhold_cause," + snap.topWithholdCause,
    "snr_db," + (snap.snrDb ?? ""),
    "watch_pairs," + snap.watchPairs,
    "mae_bpm," + (snap.maeBpm ?? ""),
    "bias_bpm," + (snap.biasBpm ?? ""),
    "fps," + snap.fps,
    "capture_mode," + snap.captureMode,
    "capture_verdict," + snap.captureVerdict,
    "capture_resolution," +
      (snap.captureWidth && snap.captureHeight
        ? snap.captureWidth + "x" + snap.captureHeight
        : ""),
    "capture_bppf," + (snap.captureBppf ?? ""),
    "flicker_status," + flk.status,
    "flicker_veto_count," + flk.vetoCount,
    "flicker_vfr_danger," + flk.vfrDanger,
    "flicker_bg_patches," + flk.bgPatches,
    "cg_policy," + snap.cgPolicy,
    "cg_status," + snap.cgStatus,
    "cg_reason," + snap.cgReason,
    "cg_bg_visible," + (snap.cgBgVisible ?? ""),
    "cg_windows," + snap.cgWindows,
    "cg_flagged_windows," + snap.cgFlaggedWindows,
    "cg_glow_windows," + snap.cgGlowWindows,
    "tracker_mode," + snap.trackerMode,
    "klt_enabled," + (kltEnabled ? "1" : "0"),
    "tracker_resets," + snap.trackerResets,
  ];
  const link = document.createElement("a");
  link.download = "mirrxor-" + sessionStart + ".csv";
  link.href = URL.createObjectURL(
    new Blob([csv.join("\r\n")], { type: "text/csv" }),
  );
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};

$("demo").onclick = () => {
  apple.clear();
  stats.start(runtime.activeName + " (demo)");
  if (ble.active) void ble.disconnect({ clearData: true });
  begin();
  function simulate() {
    const timestampMs = Date.now();
    const t = (timestampMs - sessionStart) / 1000;
    const bpm = 72 + Math.round(2 * Math.sin(t / 5));
    const trace = Array.from({ length: 600 }, (_, i) => {
      const phase = (2 * Math.PI * (i / 30 + t) * bpm) / 60;
      return (
        (1 + 0.15 * Math.cos(phase / 5)) *
        (Math.sin(phase) +
          0.38 * Math.sin(2 * phase - 0.6) +
          0.18 * Math.sin(3 * phase - 0.2))
      );
    });
    cameraState = "ready";
    cameraReading = { timestampMs, bpm, trace };
    watchReading = { timestampMs, bpm: bpm + 2, source: "watch" };
    stats.onReading({
      status: "ready",
      bpm,
      snrDb: 11.8,
      fps: 30,
      faceLocked: true,
      trackerMode: "skin",
      model: runtime.activeName + " (demo)",
    });
    render();
  }
  demoTimer = setInterval(simulate, 1000);
  simulate();
};

function stop() {
  apple.clear();
  const snap = stats.snapshot();
  stats.stop();
  feedback.finish(history, snap);
  void ble.disconnect({ clearData: true });
  sync.stop();
  const current = camera;
  camera = cameraReading = lastEstimate = sessionStart = undefined;
  current?.abort();
  cameraState = "off";
  history.length = 0;
  clearInterval(demoTimer);
  demoTimer = undefined;
  stats.reset(runtime.activeName);
  stats.kltEnabled = kltEnabled;
  drawBoxes();
  $("notice").textContent = "";
  $("consent").close();
  disconnect();
}
$("stop").onclick = stop;
window.addEventListener("pagehide", stop);
setInterval(tick, 500);
render();
