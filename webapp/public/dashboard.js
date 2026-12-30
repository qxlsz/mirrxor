import { watchSync } from "./watch.js";
import { wearables } from "./wearables.js";
import { startCamera } from "./camera.js";
import { createPair } from "./pair.js";
import { feedbackPanel } from "./account.mjs";
import { bleBridge } from "./ble.js";

const $ = (id) => document.getElementById(id);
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
function drawBoxes(boxes) {
  const canvas = $("overlay");
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  if (!boxes || !canvas.width) return;
  const ctx = canvas.getContext("2d");
  ctx.lineWidth = Math.max(1, canvas.width / 640);
  ctx.strokeStyle = "#f4f4f6cc";
  for (const [x, y, w, h] of boxes) {
    const rect = [
      x * canvas.width,
      y * canvas.height,
      w * canvas.width,
      h * canvas.height,
    ];
    ctx.strokeRect(...rect);
  }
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
      ? "Face the camera with forehead and cheeks near the boxes. Estimates update on their own."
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
}

$("start").onclick = () => $("consent").showModal();
$("allow").onclick = async () => {
  $("consent").close();
  const current = (camera = new AbortController());
  feedback.begin();
  begin();
  cameraState = "starting";
  render();
  function fail() {
    if (camera !== current) return;
    feedback.finish(history);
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
      onState(state) {
        if (camera !== current) return;
        if (state === "error" || state === "stopped") return fail();
        if (state === "running") sync.start();
        cameraState = state;
        render();
      },
      onReading(r) {
        if (camera !== current) return;
        cameraReading = r;
        cameraState = r.status;
        drawBoxes(r.rois);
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
  const csv = [
    "source,timestamp_ms,bpm,status",
    ...history.map((r) =>
      [r.source, r.timestampMs, r.bpm, "provisional"].join(","),
    ),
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
    render();
  }
  demoTimer = setInterval(simulate, 1000);
  simulate();
};

function stop() {
  apple.clear();
  void ble.disconnect({ clearData: true });
  feedback.finish(history);
  sync.stop();
  const current = camera;
  camera = cameraReading = lastEstimate = sessionStart = undefined;
  current?.abort();
  cameraState = "off";
  history.length = 0;
  clearInterval(demoTimer);
  demoTimer = undefined;
  drawBoxes();
  $("notice").textContent = "";
  $("consent").close();
  disconnect();
}
$("stop").onclick = stop;
window.addEventListener("pagehide", stop);
setInterval(tick, 500);
render();
