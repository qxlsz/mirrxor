import {
  ABSTENTION_REASONS,
  createBleHrHrvController,
} from "./ble_session_controller.mjs";

export const UNSUPPORTED_NOTICE =
  "Chrome or Edge required for Bluetooth HR; use Apple Shortcut QR above.";

const SOURCE_LABELS = {
  "ble_hr:generic": "Bluetooth HR",
  "ble_hr:polar_h10": "Polar H10",
  "ble_hr:polar_verity": "Polar Verity",
  "ble_hr:polar": "Polar",
  "ble_hr:garmin": "Garmin",
  "ble_hr:wahoo": "Wahoo",
  "ble_hr:coospo": "Coospo",
  "ble_hr:scosche": "Scosche",
  "ble_hr:suunto": "Suunto",
  "ble_hr:whoop": "WHOOP",
  "ble_hr:apple_watch": "Apple Watch BLE",
  "ble_hr:coros": "COROS",
};

const WINDOW_LABELS = {
  ultra_short_60s: "60 s+ window",
  short_120s: "2 min+ window",
  standard_300s: "5 min window",
};

export function formatBleSource(source, bodySensorLocation) {
  const base =
    SOURCE_LABELS[source] ||
    (typeof source === "string" && source.startsWith("ble_hr:")
      ? source
          .slice(7)
          .replaceAll("_", " ")
          .replace(/\b\w/g, (c) => c.toUpperCase())
      : "Bluetooth HR");
  if (bodySensorLocation && bodySensorLocation !== "other") {
    return base + " · " + bodySensorLocation.replaceAll("_", " ");
  }
  return base;
}

function setMetric(el, text) {
  if (!el) return;
  el.textContent = text;
  el.classList.toggle("blank", String(text).startsWith("—"));
}

export function bleBridge($, options = {}) {
  const notice = $("bleNotice");
  const controls = $("bleControls");
  const statusEl = $("bleStatus");
  const metricsEl = $("bleMetrics");
  const hrEl = $("bleHr");
  const rmssdEl = $("bleRmssd");
  const sdnnEl = $("bleSdnn");
  const hrvEl = $("bleHrv");
  const connectBtn = $("bleConnect");
  const disconnectBtn = $("bleDisconnect");

  const onBeforeConnect = options.onBeforeConnect ?? (() => {});
  const onReading = options.onReading ?? (() => {});
  const onState = options.onState ?? (() => {});
  const onDisconnect = options.onDisconnect ?? (() => {});

  let state = "idle";
  let demo = false;
  let lastMeta = {};
  let latestLive = null;
  let latestHrv = null;
  let packetCount = 0;

  const controller = createBleHrHrvController({
    env: options.env,
    bluetooth: options.bluetooth,
    now: options.now,
    setTimer: options.setTimer,
    clearTimer: options.clearTimer,
    maxReconnectAttempts: options.maxReconnectAttempts,
    baseReconnectDelayMs: options.baseReconnectDelayMs,
    maxReconnectDelayMs: options.maxReconnectDelayMs,
    hrvConfig: options.hrvConfig,
    pageTarget: options.pageTarget ?? globalThis.window ?? null,
    onStateChange(ev) {
      state = ev.state;
      lastMeta = ev;
      if (state === "disconnected" || state === "idle") {
        if (ev.reason === "user_disconnect") {
          latestLive = null;
          latestHrv = null;
          packetCount = 0;
        }
      }
      paint();
      onState(state, ev);
    },
    onWearableTuple(tuple, event) {
      const [, endMs, bpm, source] = tuple;
      onReading({
        timestampMs: endMs,
        bpm,
        source,
        arrived: globalThis.performance?.now?.() ?? Date.now(),
        ble: true,
        event,
      });
    },
    onReading(event) {
      packetCount += 1;
      latestLive = event.live;
      latestHrv = event.hrv;
      paint();
    },
    onError() {
      // Malformed GATT frames and reconnect failures are reflected in status without console noise.
    },
  });

  const support = controller.checkSupport();
  if (!support.supported) {
    if (notice) {
      notice.textContent = UNSUPPORTED_NOTICE;
      notice.hidden = false;
    }
    if (controls) controls.hidden = true;
    return {
      supported: false,
      get active() {
        return false;
      },
      get state() {
        return "unsupported";
      },
      get contactLost() {
        return false;
      },
      get controller() {
        return controller;
      },
      setDemo() {},
      async disconnect() {},
      clear() {},
    };
  }

  if (notice) notice.hidden = true;
  if (controls) controls.hidden = false;

  function isActive() {
    return state === "connected" || state === "reconnecting";
  }

  function isContactLost() {
    return state === "connected" && latestLive?.contactOk === false;
  }

  function paint() {
    const active = isActive();
    const busy = state === "connecting";
    const contactLost = isContactLost();
    const sourceText = formatBleSource(
      controller.getSource(),
      controller.getBodySensorLocation(),
    );

    let statusText =
      "Ready · standard 0x180D chest strap, armband or Watch BLE app";
    let statusKind = "idle";

    if (busy) {
      statusText = "Choose a Bluetooth HR sensor…";
      statusKind = "connecting";
    } else if (state === "connected") {
      if (contactLost) {
        statusText = "Check sensor contact · " + sourceText;
        statusKind = "warning";
      } else {
        statusText = "Connected · " + sourceText;
        statusKind = "connected";
      }
    } else if (state === "reconnecting") {
      statusText = "Reconnecting · " + sourceText + "…";
      statusKind = "connecting";
    } else if (state === "disconnected") {
      if (lastMeta.reason === "reconnect_exhausted") {
        statusText = "Sensor disconnected · reconnect failed";
        statusKind = "error";
      } else {
        statusText = "Disconnected · ready to connect";
        statusKind = "idle";
      }
    } else if (lastMeta.reason === "connect_failed") {
      statusText = "Connection failed · check Bluetooth permission and retry";
      statusKind = "error";
    }

    if (statusEl) {
      statusEl.textContent = statusText;
      statusEl.dataset.state = statusKind;
    }

    if (connectBtn) {
      connectBtn.hidden = active;
      connectBtn.disabled = demo || busy;
    }
    if (disconnectBtn) {
      disconnectBtn.hidden = !active && !busy;
    }

    const showMetrics = active || latestLive !== null;
    if (metricsEl) metricsEl.hidden = !showMetrics;

    if (!showMetrics) {
      setMetric(hrEl, "—");
      setMetric(rmssdEl, "—");
      setMetric(sdnnEl, "—");
      if (hrvEl) hrvEl.textContent = "";
      return;
    }

    setMetric(
      hrEl,
      latestLive && latestLive.validBpm
        ? Math.round(latestLive.bpm) + " bpm"
        : "—",
    );

    const hrv = latestHrv;
    const hrvUnlocked =
      !contactLost &&
      hrv?.valid === true &&
      Number.isFinite(hrv.rmssdMs) &&
      Number.isFinite(hrv.sdnnMs);

    if (hrvUnlocked) {
      setMetric(rmssdEl, hrv.rmssdMs.toFixed(1) + " ms");
      setMetric(sdnnEl, hrv.sdnnMs.toFixed(1) + " ms");
      if (hrvEl) {
        const cleanSec = Math.round(hrv.cleanDurationMs / 1000);
        const artPct = (hrv.artifactFraction * 100).toFixed(1);
        const tier = WINDOW_LABELS[hrv.windowTier] || "provisional window";
        hrvEl.textContent =
          cleanSec +
          " s clean RR · " +
          artPct +
          "% artifacts · " +
          tier +
          " · provisional";
      }
      return;
    }

    // Fail-closed: never display RMSSD or SDNN unless >= 60 s clean RR & <= 10% artifacts.
    setMetric(rmssdEl, "—");
    setMetric(sdnnEl, "—");

    if (!hrvEl) return;
    if (contactLost) {
      hrvEl.textContent = "Sensor contact lost · HR and HRV paused";
    } else if (
      hrv?.abstentionReasons?.includes(
        ABSTENTION_REASONS.EXCESSIVE_ARTIFACT_FRACTION,
      )
    ) {
      const pct = Math.round((hrv.artifactFraction ?? 1) * 100);
      hrvEl.textContent =
        "HRV withheld · " + pct + "% RR artifacts (max 10%)";
    } else if (packetCount > 0 && (hrv?.totalBeatCount ?? 0) === 0) {
      hrvEl.textContent =
        "HRV unavailable · sensor sends BPM only (no RR intervals)";
    } else if (active) {
      const cleanSec = Math.floor((hrv?.cleanDurationMs ?? 0) / 1000);
      hrvEl.textContent =
        "HRV pending · " + cleanSec + " / 60 s clean RR (≤ 10% artifacts)";
    } else {
      hrvEl.textContent = "";
    }
  }

  async function disconnect({ clearData = true } = {}) {
    if (state === "idle" && latestLive === null && packetCount === 0) return;
    await controller.disconnect({ clearData });
    if (clearData) {
      latestLive = null;
      latestHrv = null;
      packetCount = 0;
    }
    paint();
    onDisconnect();
  }

  if (connectBtn) {
    connectBtn.onclick = async () => {
      if (demo || isActive() || state === "connecting") return;
      onBeforeConnect();
      await controller.connect();
      paint();
    };
  }

  if (disconnectBtn) {
    disconnectBtn.onclick = async () => {
      await disconnect({ clearData: true });
    };
  }

  paint();

  return {
    supported: true,
    get active() {
      return isActive();
    },
    get state() {
      return state;
    },
    get contactLost() {
      return isContactLost();
    },
    get controller() {
      return controller;
    },
    setDemo(next) {
      if (demo !== next) {
        demo = next;
        paint();
      }
    },
    disconnect,
    clear() {
      controller.clear();
      latestLive = null;
      latestHrv = null;
      packetCount = 0;
      paint();
    },
  };
}
