// Import from the dashboard. Invoke mutations only on explicit user actions.
export const loginURL = "/api/auth/google/login";
async function api(path, data, id) {
  const headers = id ? { "X-Mx-Account": id } : {};
  const response = await fetch(
    "/api/" + path,
    data === undefined
      ? { headers }
      : {
          method: "POST",
          headers: { ...headers, "Content-Type": "application/json" },
          body: JSON.stringify(data),
        },
  );
  if (!response.ok)
    throw Error("Account request failed (" + response.status + ")");
  return response.json();
}

// Keep only the final estimate, an aligned Watch sample, aggregate counts, and optional session stats.
export function summarize(rows, start, end, sessionStats = undefined) {
  const since = Math.max(start, end - 1800000);
  const samples = rows.filter(
    (r) => r.received >= since && r.source === "webcam",
  );
  const last = samples.at(-1);
  if (!last) return null;
  const watch = rows.findLast(
    (r) =>
      r.received >= since &&
      (r.source === "watch" || r.source.startsWith("ble_hr")) &&
      Math.abs(r.timestampMs - last.timestampMs) <= 2000,
  );
  const durationSec = Math.max(1, Math.ceil((end - since) / 1000));
  const seconds = new Set(
    samples.map((r) => Math.floor((r.received - since) / 1000)),
  );
  const summary = {
    estimatedBpm: last.bpm,
    wearableBpm: watch?.bpm,
    source: watch ? (watch.source === "watch" ? "watch" : "ble_hr") : "webcam",
    trace: {
      durationSec,
      samples: samples.length,
      coverage: Math.min(1, seconds.size / durationSec),
    },
  };
  if (sessionStats && typeof sessionStats === "object") {
    summary.stats = sessionStats;
  }
  return summary;
}

export function feedbackPanel($) {
  const buttons = document.querySelectorAll("[data-account]");
  const notice = $("accountNotice");
  const local = $("localSummary");
  let state, started, draft, expiry, upload;
  function clearDraft() {
    clearTimeout(expiry);
    draft = null;
    $("feedbackNote").value = "";
    $("draft").hidden = $("reportActions").hidden = true;
    $("summary").textContent =
      "Stop a camera session to review its summary here.";
  }
  function choices() {
    const { numericTraceOptIn: numeric, replayVideoOptIn: replay } =
      state.consent;
    $("saveConsent").disabled =
      $("numeric").checked === numeric && $("replay").checked === replay;
    $("revoke").hidden = !numeric && !replay;
    $("sendReport").disabled = !numeric || !$("numeric").checked;
    $("uploadClip").disabled =
      !replay || !$("replay").checked || !$("clip").files.length;
  }
  function updateLocal() {
    $("review").hidden = !local.checked;
    if (!local.checked) {
      started = null;
      clearDraft();
    }
  }
  local.onchange = updateLocal;
  function render() {
    const { signedIn, user, consent, ingestConfigured } = state;
    $("accountBar").hidden = $("account").hidden = state.configured === false;
    $("accountEmail").textContent = user?.email || "";
    for (const b of buttons)
      b.textContent = signedIn
        ? "Sign out"
        : b.closest("#accountBar")
          ? "Sign in"
          : "Sign in with Google";
    $("identity").textContent = signedIn
      ? "Signed in as " + user.email
      : "Sign in to share session feedback and see guidance.";
    $("preferences").hidden = $("localChoice").hidden = !signedIn;
    const numeric = !!consent?.numericTraceOptIn && signedIn;
    const replay = !!consent?.replayVideoOptIn && signedIn;
    $("numeric").checked = numeric;
    $("replay").checked = replay;
    $("replay").disabled = !ingestConfigured && !replay;
    $("reports").hidden = !numeric;
    $("clips").hidden = !replay || !ingestConfigured;
    $("sharing").textContent =
      (numeric ? "Numeric feedback on" : "Numeric feedback off") +
      " · " +
      (!ingestConfigured
        ? "Studio unavailable"
        : replay
          ? "Replay on"
          : "Replay off");
    if (!signedIn) {
      local.checked = false;
      updateLocal();
    }
    if (!numeric) $("guidance").textContent = $("previous").textContent = "";
    if (!replay) {
      upload?.abort();
      $("clip").value = "";
      $("uploadClip").disabled = true;
    }
    if (signedIn) choices();
  }
  async function refresh() {
    if (!state.signedIn || !state.consent.numericTraceOptIn) return;
    const current = state;
    try {
      const { guidance, records, summary } = await history(state.user.id);
      if (current !== state) return;
      $("guidance").textContent = guidance[0]
        ? "MirrXor guidance · " + guidance[0]
        : "No guidance yet.";
      const last = records[0];
      $("previous").textContent = last
        ? "Last sent · " +
          last.estimatedBpm +
          " bpm" +
          (last.note ? " · " + last.note : "") +
          (summary.paired
            ? " · Mean error " +
              summary.meanAbsoluteErrorBpm.toFixed(1) +
              " bpm across " +
              summary.paired +
              " paired reports"
            : "")
        : "No feedback sent yet.";
    } catch {
      if (current === state)
        $("guidance").textContent =
          "Guidance unavailable. Reload to try again.";
    }
  }
  function action(fn) {
    return async () => {
      notice.textContent = "";
      const controls = [
        ...buttons,
        local,
        $("numeric"),
        $("replay"),
        $("clip"),
        $("saveConsent"),
        $("revoke"),
        $("sendReport"),
        $("uploadClip"),
      ];
      for (const b of controls) b.disabled = true;
      try {
        await fn();
      } catch {
        notice.textContent =
          "Could not complete the request. Check your connection and account.";
      } finally {
        for (const b of controls) b.disabled = false;
        $("replay").disabled =
          !state.ingestConfigured && !state.consent?.replayVideoOptIn;
        if (state.signedIn) choices();
      }
    };
  }
  for (const b of buttons)
    b.onclick = action(async () => {
      if (!state.signedIn) return location.assign(loginURL);
      await logout();
      state = { configured: true, signedIn: false };
      render();
    });
  $("numeric").onchange = $("replay").onchange = choices;
  function save(revoke) {
    return action(async () => {
      const numericTraceOptIn = !revoke && $("numeric").checked;
      const replayVideoOptIn = !revoke && $("replay").checked;
      if (
        (revoke || (state.consent.numericTraceOptIn && !numericTraceOptIn)) &&
        !confirm(
          "Delete your saved feedback and guidance? Clips already sent to Studio remain there.",
        )
      )
        return;
      const { consent } = await saveConsent(
        { numericTraceOptIn, replayVideoOptIn },
        state.user.id,
      );
      if (revoke) {
        local.checked = false;
        updateLocal();
      }
      state = { ...state, consent };
      render();
      await refresh();
    });
  }
  $("saveConsent").onclick = save(false);
  $("revoke").onclick = save(true);
  $("discard").onclick = clearDraft;
  $("sendReport").onclick = action(async () => {
    const current = draft;
    if (!current) return;
    await submitFeedback(
      { ...current, note: $("feedbackNote").value.trim() },
      state.user.id,
    );
    if (current === draft) clearDraft();
    notice.textContent = "Feedback sent.";
    await refresh();
  });
  $("clip").onchange = choices;
  $("uploadClip").onclick = action(async () => {
    const file = $("clip").files[0];
    if (
      !file ||
      !["video/mp4", "video/webm", "video/quicktime"].includes(file.type) ||
      !file.size ||
      file.size > 100 * 1024 * 1024
    ) {
      notice.textContent = "Choose a nonempty MP4, MOV or WebM up to 100 MiB.";
      return;
    }
    const current = draft;
    upload = new AbortController();
    notice.textContent = "Uploading to Studio…";
    const { ingestId } = await uploadToStudio(
      file,
      state.user.id,
      upload.signal,
    );
    if (current && current === draft) current.studioIngestId = ingestId;
    $("clip").value = "";
    notice.textContent = "Clip sent to Studio.";
  });
  async function load() {
    try {
      state = await me();
      render();
      await refresh();
    } catch {
      $("accountBar").hidden = $("account").hidden = true;
    }
  }
  clearDraft();
  load();
  window.addEventListener("pagehide", () => {
    started = null;
    clearDraft();
    upload?.abort();
    state = { configured: false, signedIn: false };
    render();
    notice.textContent = "";
  });
  window.addEventListener("pageshow", (e) => {
    if (e.persisted) load();
  });
  return {
    begin() {
      if (!state?.signedIn || !local.checked) return;
      clearDraft();
      started = Date.now();
      notice.textContent = "";
      $("summary").textContent = "Stop the camera to review this session.";
    },
    finish(rows, sessionStats) {
      if (!started) return;
      draft = summarize(rows, started, Date.now(), sessionStats);
      started = null;
      if (!draft) {
        $("summary").textContent =
          "No camera estimate available for this session.";
        return;
      }
      const statBits = draft.stats
        ? [
            draft.stats.modelName,
            draft.stats.captureWidth && draft.stats.captureHeight
              ? draft.stats.captureWidth + "×" + draft.stats.captureHeight
              : null,
            draft.stats.flickerStatus
              ? "flicker " + draft.stats.flickerStatus
              : null,
            draft.stats.cgStatus ? "lighting " + draft.stats.cgStatus : null,
            draft.stats.trackerMode
              ? "tracker " + draft.stats.trackerMode
              : null,
            "session stats",
          ]
            .filter(Boolean)
            .join(", ")
        : "";
      $("summary").textContent =
        "Last estimate · " +
        draft.estimatedBpm +
        " bpm" +
        (draft.wearableBpm ? " · Watch " + draft.wearableBpm + " bpm" : "") +
        " · " +
        draft.trace.samples +
        " readings over " +
        draft.trace.durationSec +
        " s" +
        (statBits ? " · Includes " + statBits : "") +
        " · Kept here for 30 minutes";
      $("draft").hidden = $("reportActions").hidden = false;
      expiry = setTimeout(clearDraft, 1800000);
    },
  };
}
export const me = () => api("auth/google/me");
export const logout = () => api("auth/google/logout", {});
export const saveConsent = (flags, id) => api("feedback/consent", flags, id);
export const submitFeedback = (record, id) =>
  api("feedback/report", record, id);
export const history = (id) => api("feedback/guidance", undefined, id);
export async function uploadToStudio(blob, id, signal) {
  const { url, token } = await api("auth/google/ingest-token", {}, id);
  const response = await fetch(url, {
    method: "POST",
    signal,
    redirect: "error",
    credentials: "omit",
    referrerPolicy: "no-referrer",
    headers: { Authorization: "Bearer " + token, "Content-Type": blob.type },
    body: blob,
  });
  if (!response.ok)
    throw Error("Studio upload failed (" + response.status + ")");
  return response.json();
}
