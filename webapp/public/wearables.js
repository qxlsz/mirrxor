import {
  correlate,
  limit,
  maxBytes,
  parseHealth,
  shortcut,
  stamp,
} from "./correlation.js";

export function wearables($) {
  let session,
    expiry,
    relay = false,
    ble = false,
    oura = false,
    imported = "",
    digest = "",
    revision = 0;
  const copySha = document.querySelector("#copySha");
  function links() {
    const list = [
      relay && "QR relay",
      ble && "Bluetooth HR",
      oura && "Oura Cloud",
      imported,
    ].filter(Boolean);
    $("links").textContent = list.length
      ? "Linked · " + list.join(" + ")
      : "No wearable linked";
    $("links").className = list.length ? "linked" : "";
    $("setup").hidden = !!list.length;
  }
  function controls() {
    const ready = !!session?.end;
    for (const id of ["healthFile", "paste", "copyWindow", "fetchOura"])
      $(id).disabled = !ready;
    $("launch").hidden = $("forget").hidden = !ready;
    if (ready) $("launch").href = shortcut(session);
    else $("launch").removeAttribute("href");
  }
  function clear() {
    clearTimeout(expiry);
    session = undefined;
    imported = "";
    $("retain").checked = false;
    $("copyWindow").textContent = "Copy Shortcut link";
    $("paired").hidden = true;
    $("paired").textContent = $("comparison").textContent = "";
    $("bounds").textContent =
      "Select delayed comparison before stopping the camera.";
    controls();
    links();
  }
  $("forget").onclick = clear;
  function start() {
    const keep = $("retain").checked;
    clear();
    $("retain").checked = keep;
    session = { start: stamp(), windows: [] };
    $("bounds").textContent =
      "Camera running · Select delayed comparison before Stop.";
  }
  function record(r) {
    if (!session || session.end) return;
    const w = { ...stamp(), wall: r.timestampMs, bpm: r.bpm };
    session.windows.push(w);
    while (session.windows[0]?.mono < w.mono - limit) session.windows.shift();
  }
  function stop() {
    if (!session || session.end) return;
    session.end = stamp();
    if (!$("retain").checked) return clear();
    $("retain").checked = false;
    expiry = setTimeout(clear, limit);
    $("bounds").textContent =
      [session.start, session.end]
        .map((s) => new Date(s.wall).toISOString())
        .join(" → ") +
      " · " +
      session.windows.length +
      " windows · Last 30 min retained for 30 min";
    controls();
  }
  function output(message, rows = "") {
    $("comparison").textContent = message;
    $("paired").textContent = rows;
    $("paired").hidden = !rows;
  }
  function compare(samples, profile, via, window = session) {
    const { source, count, pairs, cadence, mean } = correlate(
      window,
      samples,
      profile,
    );
    if (count && via !== "Oura Cloud") {
      imported = via + " (this session)";
      links();
    }
    const interval =
      cadence == null
        ? "cadence unknown"
        : "median spacing " + cadence.toFixed(1) + " s";
    output(
      [
        via,
        source,
        interval,
        count + " in session",
        pairs.length + " paired",
        mean == null
          ? "No overlap with valid windows"
          : "Provisional mean camera − wearable " + mean.toFixed(1) + " bpm",
      ].join(" · "),
      pairs.length
        ? [
            "Sample UTC                 Camera   Wearable   Δ bpm",
            ...pairs.map(
              (p) =>
                new Date(p.timestampMs).toISOString() +
                "   " +
                [p.camera, p.bpm, p.difference]
                  .map((n) => n.toFixed(1).padStart(6))
                  .join("    "),
            ),
          ].join("\n")
        : "",
    );
  }
  function compareWatch(rows) {
    if (!session) return "";
    const window = session.end ? session : { ...session, end: stamp() };
    const samples = rows
      .filter(
        ([start, end]) => start <= window.end.wall && end >= window.start.wall,
      )
      .map(([start, end, bpm, source]) => ({
        timestampMs:
          (Math.max(start, window.start.wall) +
            Math.min(end, window.end.wall)) /
          2,
        bpm,
        source,
      }));
    try {
      compare(samples, "health", "Apple Health", window);
      return $("comparison").textContent;
    } catch {
      return "Check your device clocks before comparing.";
    }
  }
  async function local(file, text) {
    const current = session,
      profile = $("profile").value;
    if (!current?.end) return;
    try {
      if (file?.size > maxBytes) throw Error();
      const samples = parseHealth(file ? await file.text() : text);
      if (current === session)
        compare(samples, profile, file ? "Local file" : "Health Shortcut");
    } catch {
      if (current === session)
        output(
          "Cannot compare. Check the export size, timestamp offsets, bpm and session clock.",
        );
    }
  }
  $("healthFile").onchange = (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (file) local(file);
  };
  $("paste").oninput = (e) => {
    e.target.value = "";
  };
  $("paste").onpaste = (e) => {
    e.preventDefault();
    local(null, e.clipboardData.getData("text/plain"));
  };
  $("copyWindow").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("launch").href);
      $("copyWindow").textContent = "Link copied";
    } catch {
      $("copyWindow").textContent = "Copy the link manually";
    }
  };
  copySha.onclick = async () => {
    try {
      await navigator.clipboard.writeText(digest);
      copySha.textContent = "SHA-256 copied";
    } catch {
      copySha.textContent = "Select the checksum to copy";
    }
  };
  async function api(path, data) {
    const response = await fetch(
      "/api/oura/" + path,
      data
        ? {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          }
        : {},
    );
    if (!response.ok) throw Error();
    return response.json();
  }
  async function status() {
    const id = ++revision;
    try {
      const { configured, linked, dmg, sha, releases } = await api("auth");
      if (id !== revision) return;
      $("dmg").hidden = !(dmg || releases);
      if (releases) $("dmg").href = releases;
      if (dmg) {
        $("dmg").href = dmg;
        $("dmg").textContent = "Download MirrXor for Mac";
        $("checksum").textContent =
          "SHA-256 · " + (sha || "Unavailable. Verify before opening.");
      }
      digest = (dmg && sha) || "";
      copySha.hidden = !digest;
      oura = linked;
      $("authorize").hidden = !configured || oura;
      $("fetchOura").hidden = $("disconnectOura").hidden = !oura;
      $("cloud").textContent = !configured
        ? "Oura OAuth is ready once OURA_CLIENT_ID and OURA_CLIENT_SECRET are added. Local imports still work."
        : oura
          ? "Connected · Return to the original tab. Compare sends only session times to the proxy, which reads Oura samples in transit. Disconnect clears this browser’s cookie."
          : "Authorize heart rate in a new tab, then return here.";
      links();
    } catch {
      if (id === revision)
        $("cloud").textContent = "Cannot check Oura. Local imports still work.";
    }
  }
  $("disconnectOura").onclick = async () => {
    try {
      await api("disconnect", {});
      await status();
    } catch {
      $("cloud").textContent = "Disconnect failed. Try again.";
    }
  };
  $("fetchOura").onclick = async () => {
    const current = session;
    if (!current?.end) return;
    try {
      const { samples } = await api("heartrate", {
        start: Math.max(current.start.wall, current.end.wall - limit),
        end: current.end.wall,
      });
      if (current === session && oura) compare(samples, "oura", "Oura Cloud");
    } catch {
      if (current === session)
        output(
          "Oura comparison unavailable. Check connection and session clock.",
        );
      status();
    }
  };
  function returned() {
    if (location.hash !== "#shortcut") return;
    $("shortcut").open = true;
    if (session?.end) $("paste").focus();
    else
      $("bounds").textContent =
        "Shortcut results copied? Return to the tab with your stopped session and paste there.";
  }
  window.addEventListener("hashchange", returned);
  returned();
  window.addEventListener("focus", () => {
    if (session?.end && Date.now() - session.end.wall >= limit) clear();
    status();
  });
  window.addEventListener("pagehide", clear);
  controls();
  status();
  return {
    start,
    record,
    compareWatch,
    clearWatch() {
      if ($("comparison").textContent.startsWith("Apple Health ·")) output("");
      if (imported === "Apple Health (this session)") {
        imported = "";
        links();
      }
    },
    stop,
    relay(active) {
      if (relay !== active) {
        relay = active;
        links();
      }
    },
    ble(active) {
      if (ble !== active) {
        ble = active;
        links();
      }
    },
  };
}
