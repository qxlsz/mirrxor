import { wearables } from "./wearables.js";
import { startCamera } from "./camera.js";
import { createPair } from "./pair.js";

const $ = (id) => document.getElementById(id);
const sync = wearables($);
const video = document.querySelector("video");
const pairButtons = [...document.querySelectorAll("[data-pair]")];
const initialHint = $("hint").textContent;
const clock = (seconds) =>
  [Math.floor(seconds / 60), seconds % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");

// Static alignment illustration. Displace a spherical grid around the eyes,
// cheeks, bridge, lips and chin. No captured pixels are used here.
function drawGuide() {
  const ctx = $("guide").getContext("2d");
  ctx.translate(550, 455);
  const light = ctx.createRadialGradient(0, 0, 30, 0, 0, 540);
  light.addColorStop(0, "#155052");
  light.addColorStop(1, "#09151c");
  ctx.fillStyle = light;
  ctx.fillRect(-550, -455, 1100, 880);
  ctx.fillStyle = "#7fe9e845";
  for (let x = -540; x <= 540; x += 30)
    for (let y = -450; y < 435; y += 30) ctx.fillRect(x, y, 2, 2);
  for (let row = -86; row <= 86; row++) {
    const y = row / 87;
    const radius = Math.sqrt(1 - y * y) * (1 - 0.24 * Math.max(y, 0));
    for (let col = -62; col <= 62; col++) {
      const angle = col * 0.025;
      const x = radius * Math.sin(angle);
      const gauss = (a, b, w, h) =>
        Math.exp(-(((Math.abs(x) - a) / w) ** 2 + ((y - b) / h) ** 2));
      const eyes = gauss(0.38, -0.08, 0.215, 0.08);
      const lip = gauss(0, 0.48, 0.26, 0.038);
      const z =
        radius * Math.cos(angle) +
        0.24 * gauss(0, 0.08, 0.115, 0.32) +
        0.23 * gauss(0, 0.232, 0.15, 0.082) +
        0.095 * gauss(0.145, 0.244, 0.07, 0.055) -
        0.16 * eyes +
        0.11 * gauss(0.38, -0.216, 0.25, 0.074) +
        0.1 * gauss(0.48, 0.16, 0.23, 0.18) +
        0.105 * gauss(0.09, 0.43, 0.16, 0.052) +
        0.11 * gauss(0, 0.53, 0.18, 0.055) -
        0.06 * lip +
        0.14 * gauss(0, 0.75, 0.28, 0.15);
      const u = x * 242;
      const v = y * 332 - z * 59 + 24;
      const strength =
        (0.42 + 0.34 * z + 0.16 * Math.cos(angle * 4) - 0.17 * x) *
        (1 - 0.95 * eyes) *
        (1 - 0.86 * lip);
      ctx.fillStyle = "rgba(101,249,228," + strength + ")";
      ctx.fillRect(u, v, 2.15, 2.15);
    }
  }
  const beam = ctx.createLinearGradient(-410, 0, 410, 0);
  ["#40ffe100", "#42ffe495", "#a8fff8", "#42ffe495", "#40ffe100"].forEach(
    (color, i) => beam.addColorStop(i / 4, color),
  );
  ctx.shadowColor = "#33ffcd";
  ctx.shadowBlur = 18;
  ctx.fillStyle = beam;
  ctx.fillRect(-410, 36, 820, 3);
}
drawGuide();

let camera, pairing, sessionStart, demoTimer, cameraReading, watchReading;
// Last valid camera estimate. Display only: it stays out of the difference,
// the export and delayed comparison, which use fresh readings alone.
let lastEstimate;
const hold = 60000;
let cameraState = "off",
  pairState = "closed";
let history = [];
const retention = 30 * 60 * 1000;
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
  ctx.lineWidth = Math.max(2, canvas.width / 500);
  ctx.strokeStyle = "#5eead4";
  ctx.fillStyle = "#5eead420";
  for (const [x, y, w, h] of boxes) {
    const rect = [
      x * canvas.width,
      y * canvas.height,
      w * canvas.width,
      h * canvas.height,
    ];
    ctx.fillRect(...rect);
    ctx.strokeRect(...rect);
  }
}
let plotted;
function plot(samples) {
  if (plotted === samples) return;
  plotted = samples;
  const canvas = $("trace");
  const w = (canvas.width = canvas.clientWidth * devicePixelRatio);
  const h = (canvas.height = canvas.clientHeight * devicePixelRatio);
  $("empty").hidden = !!samples?.length;
  if (!samples?.length) return;
  const ctx = canvas.getContext("2d");
  const scale = (h * 0.4) / Math.max(0.001, ...samples.map(Math.abs));
  const path = () => {
    ctx.beginPath();
    samples.forEach((v, i) =>
      ctx.lineTo((i * w) / (samples.length - 1), h / 2 - v * scale),
    );
  };
  ctx.strokeStyle = "#5eead440";
  ctx.lineWidth = devicePixelRatio;
  ctx.setLineDash([4 * devicePixelRatio, 6 * devicePixelRatio]);
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.stroke();
  ctx.setLineDash([]);
  const shade = ctx.createLinearGradient(0, 0, 0, h);
  shade.addColorStop(0, "#5eead430");
  shade.addColorStop(1, "#5eead400");
  path();
  ctx.lineTo(w, h);
  ctx.lineTo(0, h);
  ctx.fillStyle = shade;
  ctx.fill();
  path();
  ctx.strokeStyle = "#5eead4";
  ctx.lineWidth = 1.6 * devicePixelRatio;
  ctx.lineJoin = "round";
  ctx.stroke();
}
new ResizeObserver(() => {
  plotted = null;
  render();
}).observe($("trace").parentElement);

function render() {
  sync.relay(pairState === "connected");
  const now = Date.now();
  const demo = !!demoTimer;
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
  const mode = demo ? "Synthetic demo" : active ? "Session" : "Standby";
  if ($("mode").textContent !== mode) $("mode").textContent = mode;
  $("elapsed").textContent = clock(
    active ? Math.max(0, Math.floor((now - sessionStart) / 1000)) : 0,
  );
  $("start").hidden = !!camera || demo;
  $("stop").hidden = !active && !pairing;
  $("pair").hidden = demo;
  $("pair").disabled = !!pairing;
  $("pair").lastElementChild.textContent =
    pairState === "connected" ? "Paired" : "Pair Watch";
  $("demo").hidden = active || !!pairing;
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
  $("cam").textContent = cam
    ? Math.round(cameraReading.bpm)
    : held
      ? Math.round(held.bpm)
      : "—";
  $("bpm").textContent = watch ? Math.round(watchReading.bpm) : "—";
  const timing = (r) => Math.floor(age(r) / 1000) + "s ago";
  const status = states[cameraState] || "Signal lost";
  $("camTime").textContent = cam
    ? "20 s · " + timing(cameraReading)
    : held
      ? status +
        " · last estimate " +
        Math.floor((performance.now() - held.at) / 1000) +
        "s ago"
      : status;
  $("source").textContent = manual ? "Manual" : "Watch";
  const watchTime = watch
    ? (demo ? "Synthetic" : "Received") + " · " + timing(watchReading)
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
  $("delta").textContent =
    (aligned
      ? Math.abs(Math.round(cameraReading.bpm) - Math.round(watchReading.bpm))
      : "—") + " bpm";
  $("chartTitle").textContent = demo ? "Synthetic signal" : "Pulse signal";
  $("empty").textContent = camera
    ? $("camTime").textContent
    : "Waiting for camera signal";
  plot(cam ? cameraReading.trace : held?.trace);
}

$("start").onclick = () => $("consent").showModal();
$("allow").onclick = async () => {
  $("consent").close();
  const current = (camera = new AbortController());
  begin();
  cameraState = "starting";
  render();
  function fail() {
    if (camera !== current) return;
    sync.stop();
    camera = cameraReading = lastEstimate = undefined;
    if (!history.length && pairState !== "connected") sessionStart = undefined;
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
