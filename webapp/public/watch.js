import qrcode from "./qr.mjs";

function code(link) {
  const qr = qrcode(0, "M");
  qr.addData(link);
  qr.make();
  return qr.createDataURL(6);
}

function skewNotice(clockSkewMs, clockSkewStatus) {
  if (clockSkewStatus !== "warn_skew" || !Number.isFinite(clockSkewMs))
    return "";
  const seconds = Math.abs(clockSkewMs) / 1000;
  const offset = seconds >= 10 ? Math.round(seconds) : seconds.toFixed(1);
  const direction = clockSkewMs > 0 ? "behind" : "ahead";
  return (
    " Phone clock is about " +
    offset +
    " s " +
    direction +
    "; turn on Set Automatically before comparing."
  );
}

export function watchSync($, { compareWatch, clearWatch }) {
  const status = $("watchStatus"),
    run = $("runWatch"),
    button = $("showWatch");
  let active, latest, expiry;
  $("installCode").src = code($("installWatch").href);

  function revoke(url) {
    if (url) fetch(url, { method: "DELETE", keepalive: true }).catch(() => {});
  }

  function close(message = "") {
    clearTimeout(active?.timer);
    revoke(active?.url);
    active = undefined;
    $("watchCode").hidden = run.hidden = true;
    run.removeAttribute("href");
    $("watchCode").removeAttribute("src");
    button.textContent = "Show Apple Watch QR";
    status.textContent = message;
  }

  function clear() {
    clearTimeout(expiry);
    close();
    latest = undefined;
    clearWatch();
    $("watchResult").textContent = "";
    $("clearWatch").hidden = true;
  }

  function receive({
    samples,
    oxygen,
    clockSkewMs = null,
    clockSkewStatus = "unknown",
  }) {
    const [, end, bpm, source] = samples.sort((a, b) => b[1] - a[1])[0];
    latest = {
      bpm,
      source,
      time: new Date(end).toLocaleTimeString(),
      clockSkewMs,
      clockSkewStatus,
    };
    const saturation = oxygen.sort((a, b) => b[1] - a[1])[0];
    const summary = [
      source + " · " + Math.round(bpm) + " bpm at " + latest.time,
      saturation &&
        "Blood oxygen " +
          Math.round(saturation[2]) +
          "% at " +
          new Date(saturation[1]).toLocaleTimeString(),
      compareWatch(samples),
    ].filter(Boolean);
    $("watchResult").textContent = summary.join(" · ");
    $("clearWatch").hidden = false;
    clearTimeout(expiry);
    expiry = setTimeout(clear, 600000);
    close(
      "Received " +
        samples.length +
        (samples.length === 1 ? " reading." : " readings.") +
        skewNotice(clockSkewMs, clockSkewStatus),
    );
  }

  async function poll(current) {
    if (current !== active) return;
    const seconds = Math.ceil((current.expiresAt - Date.now()) / 1000);
    if (seconds <= 0)
      return close("Code expired. Show a new code to try again.");
    try {
      const response = await fetch(current.url, {
        cache: "no-store",
        signal: AbortSignal.timeout(8000),
      });
      if (current !== active) return;
      if (response.status === 410)
        return close("Code expired. Show a new code to try again.");
      if (!response.ok) throw Error();
      const data = await response.json();
      if (active !== current) return;
      if (data.samples.length) return receive(data);
      status.textContent =
        "Waiting for your iPhone… " +
        Math.floor(seconds / 60) +
        ":" +
        String(seconds % 60).padStart(2, "0");
    } catch {
      if (active !== current) return;
      status.textContent = "Connection interrupted. Trying again…";
    }
    current.timer = setTimeout(() => poll(current), 1500);
  }

  button.onclick = async () => {
    if (active) return close();
    clear();
    const current = (active = {});
    button.textContent = "Cancel sync";
    status.textContent = "Getting your code…";
    try {
      const response = await fetch("/api/shortcut/session", {
        method: "POST",
        signal: AbortSignal.timeout(10000),
      });
      if (!response.ok) throw Error();
      const { sessionId, readToken, shortcutUrl, expiresAt } =
        await response.json();
      current.url =
        "/api/shortcut/poll?" + new URLSearchParams({ sessionId, readToken });
      if (current !== active) return revoke(current.url);
      current.expiresAt = expiresAt;
      run.href = shortcutUrl;
      $("watchCode").src = code(shortcutUrl);
      $("watchCode").hidden = run.hidden = false;
      poll(current);
    } catch {
      if (current === active)
        close("We couldn’t get a code. Try again or use manual pairing below.");
    }
  };
  $("clearWatch").onclick = clear;
  window.addEventListener("pagehide", clear);
  return {
    clear,
    get latest() {
      return latest;
    },
  };
}
