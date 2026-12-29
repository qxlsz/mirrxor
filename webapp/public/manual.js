import { joinManual, parseInvite } from "./pair.js";

const status = document.querySelector("[role=status]");
const form = document.querySelector("form");
const join = document.querySelector("#join");
const input = document.querySelector("#bpm");
const send = document.querySelector("#send");
const fallback = document.querySelector("#fallback");
const paste = document.querySelector("#privateLink");
let pair, fragment, attempt;

function reset(message) {
  attempt = fragment = undefined;
  const previous = pair;
  pair = undefined;
  previous?.close();
  form.hidden = true;
  input.value = paste.value = "";
  join.hidden = false;
  join.disabled = true;
  fallback.hidden = false;
  status.textContent = message;
}

function prepare(value) {
  reset("Scan the code or paste a private link to begin.");
  if (!value) return;
  try {
    // Some scanners escape the separators in the fragment.
    fragment = parseInvite(decodeURIComponent(value))[0];
    fallback.hidden = true;
    join.disabled = false;
    status.textContent = "Ready to connect.";
  } catch {
    status.textContent =
      "Incomplete link. Scan again or paste the full private link.";
  }
}

// Navigating to another /pair#... in this tab does not reload the module.
function capture() {
  const hash = location.hash;
  if (!hash) return;
  history.replaceState(null, "", "/pair");
  prepare(hash);
}
addEventListener("hashchange", capture);
addEventListener("pageshow", capture);
addEventListener("pagehide", () => reset("Scan a fresh code to reconnect."));
capture();

paste.onpaste = (event) => {
  event.preventDefault();
  const link = event.clipboardData?.getData("text/plain").trim() || "";
  const prefix = location.origin + "/pair";
  if (!link.startsWith(prefix + "#")) {
    reset("Paste the full private link from this dashboard.");
    return;
  }
  prepare(link.slice(prefix.length));
};

join.onclick = async () => {
  if (!fragment || join.disabled) return;
  join.disabled = true;
  status.textContent = "Connecting…";
  const current = (attempt = {});
  const code = fragment;
  fragment = undefined;
  function ended(state) {
    if (attempt !== current) return;
    reset(
      state === "closed"
        ? "Disconnected."
        : "Pairing unavailable. Scan a fresh code.",
    );
  }
  try {
    const connection = await joinManual(code, ended);
    if (attempt !== current) return connection.close();
    pair = connection;
    join.hidden = true;
    status.textContent = "Connected for up to 30 minutes.";
    form.hidden = false;
  } catch {
    ended("error");
  }
};
form.onsubmit = async (event) => {
  event.preventDefault();
  if (!pair || send.disabled) return;
  const current = pair;
  send.disabled = true;
  try {
    await current.send(input.valueAsNumber);
    if (current !== pair) return;
    input.value = "";
    status.textContent = "Manual reading sent.";
  } catch {
    current.close();
  } finally {
    setTimeout(() => {
      send.disabled = false;
    }, 500);
  }
};
document.querySelector("#stop").onclick = () => pair?.close();
