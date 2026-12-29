import { joinManual } from "./pair.js";
let fragment = location.hash;
history.replaceState(null, "", "/pair");
const status = document.querySelector("[role=status]");
const form = document.querySelector("form");
const join = document.querySelector("#join");
const input = document.querySelector("#bpm");
const send = document.querySelector("#send");
let pair;
function state(value) {
  const connected = value === "connected";
  join.hidden = true;
  input.value = "";
  status.textContent = connected
    ? "Connected for up to 30 minutes."
    : value === "closed"
      ? "Disconnected."
      : "Pairing unavailable. Scan a fresh code.";
  form.hidden = !connected;
}
if (fragment) {
  join.disabled = false;
  status.textContent = "Ready to connect.";
}
join.onclick = async () => {
  join.disabled = true;
  status.textContent = "Connecting…";
  try {
    pair = await joinManual(fragment, state);
    state("connected");
  } catch {
    state("error");
  } finally {
    fragment = "";
  }
};
form.onsubmit = async (event) => {
  event.preventDefault();
  if (!pair || send.disabled) return;
  send.disabled = true;
  try {
    await pair.send(input.valueAsNumber);
    input.value = "";
    status.textContent = "Manual reading sent.";
  } catch {
    pair?.close();
  } finally {
    setTimeout(() => {
      send.disabled = false;
    }, 500);
  }
};
document.querySelector("#stop").onclick = () => pair?.close();
