// Presentation only: sheets, the Watch step switcher and the theme toggle.
// Readings, pairing and consent live in dashboard.js.
const root = document.documentElement;
const $ = (id) => document.getElementById(id);
const sheets = [...document.querySelectorAll("dialog[data-sheet]")];

function open(id) {
  const sheet = $(id);
  for (const other of sheets) if (other !== sheet && other.open) other.close();
  if (!sheet.open) sheet.showModal();
  if (id === "mac") release();
}

function step(id) {
  for (const tab of document.querySelectorAll("#easyWatch [role=tab]")) {
    const selected = tab.id === id;
    tab.setAttribute("aria-selected", selected);
    $(tab.getAttribute("aria-controls")).hidden = !selected;
  }
}

document.addEventListener("click", (event) => {
  const target = event.target;
  const opener = target.closest("[data-open]");
  if (opener) {
    open(opener.dataset.open);
    if (opener.dataset.expand) {
      const panel = $(opener.dataset.expand);
      if (panel) panel.open = true;
    }
    return;
  }
  if (target.closest("[data-close]")) return target.closest("dialog").close();
  const next = target.closest("[role=tab], [data-step]");
  if (next) return step(next.dataset.step || next.id);
  // A click on the backdrop lands on the dialog itself, outside its box.
  if (target.matches("dialog[data-sheet]")) {
    const box = target.getBoundingClientRect();
    const inside =
      event.clientX >= box.left &&
      event.clientX <= box.right &&
      event.clientY >= box.top &&
      event.clientY <= box.bottom;
    if (!inside) target.close();
  }
});

// Once the phone has paired, show the readings.
new MutationObserver(() => {
  if (document.body.classList.contains("pair-connected") && $("watch").open)
    $("watch").close();
}).observe(document.body, { attributes: true, attributeFilter: ["class"] });

function returned() {
  if (location.hash !== "#shortcut") return;
  open("watch");
  $("import").open = true;
}
addEventListener("hashchange", returned);
returned();

function paint() {
  const light = root.dataset.theme === "light";
  $("theme").setAttribute(
    "aria-label",
    light ? "Switch to dark theme" : "Switch to light theme",
  );
  document
    .querySelector("meta[name=theme-color]")
    .setAttribute("content", light ? "#faf9f7" : "#09090b");
}
$("theme").onclick = () => {
  const theme = root.dataset.theme === "light" ? "dark" : "light";
  root.dataset.theme = theme;
  try {
    localStorage.setItem("mx-theme", theme);
  } catch {}
  paint();
};
paint();

let released;
async function release() {
  if (released) return;
  released = true;
  try {
    const response = await fetch("/api/mac-release");
    if (!response.ok) throw Error();
    const { version, url } = await response.json();
    if (version) $("macName").textContent = "MirrXor " + version;
    const file = url && new URL(url).pathname.split("/").pop();
    if (file) $("macFile").textContent = decodeURIComponent(file);
  } catch {
    released = false;
  }
}
