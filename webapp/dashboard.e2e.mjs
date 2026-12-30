import jsQR from "jsqr";
import gif from "omggif";
// Run with Node 22 after installing webapp dependencies and browser/ Playwright.
// All camera input is synthetic and all connections stay on loopback.
import { createRequire } from "node:module";
import { once } from "node:events";
import { readFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { relay } from "./loopback.mjs";

import { randomBytes, createCipheriv } from "node:crypto";
const { chromium } = createRequire(
  new URL("../browser/package.json", import.meta.url),
)("playwright");
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM_PATH,
  args: [
    "--single-process",
    "--no-zygote",
    "--disable-gpu",
    "--enable-low-end-device-mode",
    "--disable-back-forward-cache",
    "--disable-threaded-animation",
    "--renderer-process-limit=1",
    "--num-raster-threads=1",
    "--js-flags=--single-threaded --max-old-space-size=64",
    "--disable-background-networking",
    "--use-fake-device-for-media-stream",
  ],
});
const server = relay({ inviteMs: 5000 });
server.listen(0, "127.0.0.1");
await once(server, "listening");
const origin = "http://127.0.0.1:" + server.address().port;

try {
  const context = await browser.newContext({
    serviceWorkers: "block",
    viewport: { width: 1440, height: 940 },
  });
  const errors = [];
  context.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  context.on("weberror", (e) => errors.push(e.error().message));
  await context.route("**/*", (route) =>
    new URL(route.request().url()).origin === origin
      ? route.continue()
      : route.abort(),
  );
  await context.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: {
        async writeText(link) {
          window.privateLink = link;
        },
      },
    });
    const deviceListeners = new Map();
    const charListeners = new Map();
    const addL = (m, t, fn) => {
      if (!m.has(t)) m.set(t, new Set());
      m.get(t).add(fn);
    };
    const remL = (m, t, fn) => m.get(t)?.delete(fn);
    let bleConnected = false;
    let bleNotify = false;
    const hrChar = {
      value: null,
      addEventListener: (t, fn) => addL(charListeners, t, fn),
      removeEventListener: (t, fn) => remL(charListeners, t, fn),
      async startNotifications() {
        bleNotify = true;
      },
      async stopNotifications() {
        bleNotify = false;
      },
    };
    const bslChar = {
      async readValue() {
        const v = new DataView(new ArrayBuffer(1));
        v.setUint8(0, 1);
        return v;
      },
    };
    const bleDevice = {
      name: "Polar H10 1A2B3C4D",
      addEventListener: (t, fn) => addL(deviceListeners, t, fn),
      removeEventListener: (t, fn) => remL(deviceListeners, t, fn),
      gatt: {
        get connected() {
          return bleConnected;
        },
        async connect() {
          bleConnected = true;
          return {
            async getPrimaryService(uuid) {
              if (uuid !== 0x180d) throw Error("Unexpected service");
              return {
                async getCharacteristic(cUuid) {
                  if (cUuid === 0x2a37) return hrChar;
                  if (cUuid === 0x2a38) return bslChar;
                  throw Error("Unknown characteristic");
                },
              };
            },
          };
        },
        disconnect() {
          if (!bleConnected) return;
          bleConnected = false;
          bleNotify = false;
          for (const fn of [...(deviceListeners.get("gattserverdisconnected") ?? [])]) {
            fn({ target: bleDevice });
          }
        },
      },
    };
    const mockBleRequests = [];
    Object.defineProperty(navigator, "bluetooth", {
      configurable: true,
      value: {
        async getAvailability() {
          return true;
        },
        async requestDevice(opts) {
          mockBleRequests.push(opts);
          return bleDevice;
        },
      },
    });
    window.__mockBle = {
      requests: mockBleRequests,
      counts() {
        const sum = (m) => [...m.values()].reduce((a, s) => a + s.size, 0);
        return {
          deviceListeners: sum(deviceListeners),
          charListeners: sum(charListeners),
          connected: bleConnected,
          notify: bleNotify,
        };
      },
      emit({ bpm, contactSupported = true, contactDetected = true, rrTicks = [] }) {
        if (!bleConnected || !bleNotify) return;
        let flags = 0;
        if (contactSupported) flags |= contactDetected ? 0x06 : 0x04;
        if (rrTicks.length) flags |= 0x10;
        const view = new DataView(new ArrayBuffer(2 + rrTicks.length * 2));
        view.setUint8(0, flags);
        view.setUint8(1, bpm);
        rrTicks.forEach((tick, i) => view.setUint16(2 + i * 2, tick, true));
        hrChar.value = view;
        for (const fn of [...(charListeners.get("characteristicvaluechanged") ?? [])]) {
          fn({ target: hrChar });
        }
      },
    };
    if (location.protocol !== "http:") return;
    navigator.mediaDevices.getUserMedia = async () => {
      if (window.deny) throw Error("Denied");
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 160;
      const ctx = canvas.getContext("2d");
      const stream = canvas.captureStream(25);
      const track = (window.testTrack = stream.getVideoTracks()[0]);
      const timer = setInterval(() => {
        if (track.readyState === "ended") return clearInterval(timer);
        const green =
          120 + Math.round(2 * Math.sin(performance.now() * Math.PI * 0.003));
        ctx.fillStyle = "black";
        ctx.fillRect(0, 0, 160, 160);
        ctx.fillStyle = "rgb(160," + green + ",90)";
        ctx.fillRect(25, 0, 110, 160);
        for (let i = 0; i < 12; i++) {
          ctx.fillStyle =
            "rgb(160," +
            green +
            "," +
            Math.floor(70 + Math.random() * 40) +
            ")";
          ctx.fillRect(72 + i, 44, 1, 1);
        }
      }, 40);
      return stream;
    };
  });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  await page.goto(origin);
  await page.waitForSelector("#setup:visible");
  assert.equal(await page.isVisible("#account"), false);
  const user = { id: "fixture", email: "alex@example.com" };
  let consent = { numericTraceOptIn: false, replayVideoOptIn: false };
  let records = [],
    uploads = 0;
  await page.route("**/api/auth/google/me", (r) =>
    r.fulfill({
      json: {
        configured: true,
        signedIn: true,
        user,
        consent,
        ingestConfigured: true,
      },
    }),
  );
  await page.route("**/api/auth/google/logout", (r) =>
    r.fulfill({ json: { signedIn: false } }),
  );
  await page.route("**/api/auth/google/ingest-token", (r) =>
    r.fulfill({ json: { url: origin + "/ingest", token: "fixture" } }),
  );
  await page.route("**/ingest", (r) => {
    assert.ok(consent.replayVideoOptIn);
    assert.equal(r.request().headers().authorization, "Bearer fixture");
    assert.equal(r.request().postData(), "sample");
    uploads++;
    return r.fulfill({ json: { ingestId: "a".repeat(32) } });
  });
  await page.route("**/api/feedback/*", (r) => {
    const req = r.request();
    assert.equal(req.headers()["x-mx-account"], user.id);
    if (req.url().endsWith("/consent")) {
      consent = req.postDataJSON();
      if (!consent.numericTraceOptIn) records = [];
      return r.fulfill({ json: { consent } });
    }
    assert.ok(consent.numericTraceOptIn);
    if (req.url().endsWith("/report")) {
      records.unshift(req.postDataJSON());
      return r.fulfill({ json: { record: records[0] } });
    }
    assert.ok(req.url().endsWith("/guidance"));
    return r.fulfill({
      json: {
        records,
        summary: { paired: 0 },
        guidance: ["Keep your face evenly lit during the next session."],
      },
    });
  });
  await page.reload();
  // Controls live in the Watch, Mac and Settings sheets. Reach one the way a
  // person would: close another sheet, open its own, pick its step or fold.
  const reach = async (selector) => {
    const at = await page.evaluate((selector) => {
      const el = document.querySelector(selector);
      if (el.closest("dialog[open]")) return {};
      return {
        close: document.querySelector("dialog[data-sheet][open]")?.id,
        sheet: el.closest("dialog[data-sheet]")?.id,
      };
    }, selector);
    if (at.close) await page.click("#" + at.close + " [data-close]");
    if (at.sheet) await page.click('.dock [data-open="' + at.sheet + '"]');
    const inner = await page.evaluate((selector) => {
      const el = document.querySelector(selector);
      const panel = el.closest("[role=tabpanel][hidden]");
      const folds = [];
      for (
        let fold = el.closest("details");
        fold;
        fold = fold.parentElement.closest("details")
      )
        if (!fold.open && fold !== el) folds.unshift(fold.id);
      return { tab: panel?.getAttribute("aria-labelledby"), folds };
    }, selector);
    if (inner.tab) await page.click("#" + inner.tab);
    for (const id of inner.folds) await page.click("#" + id + " > summary");
  };
  const click = async (id) => {
    await reach("#" + id);
    await page.locator("#" + id).click();
  };
  const check = async (selector) => {
    await reach(selector);
    await page.check(selector);
  };
  const waitText = (id, text) =>
    page.waitForFunction(
      ([id, text]) => document.getElementById(id).textContent === text,
      [id, text],
    );
  const preview = async (name) => {
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    if (
      process.env.PREVIEWS &&
      (!process.env.ACCOUNT_ONLY || name.endsWith("-account"))
    )
      await page.screenshot({
        path: process.env.PREVIEWS + "/" + name + ".png",
        fullPage: true,
        animations: "disabled",
      });
  };
  await page.waitForSelector("#setup:visible");
  assert.equal(await page.title(), "MirrXor");
  assert.equal(await page.textContent("h1"), "MirrXor");
  assert.equal(await page.textContent("footer"), "Built by Blood");
  assert.equal(await page.isChecked("#kltToggle"), false);
  assert.equal(await page.textContent("#statTracker"), "Standard");
  assert.equal(await page.textContent("#statTrackerResets"), "0");
  assert.equal(await page.textContent("#statFlicker"), "Standby");
  assert.equal(await page.textContent("#statCapture"), "Standby");
  assert.equal(await page.textContent("#statLighting"), "Standby");
  assert.match(await page.textContent("#dmg"), /MirrXor for Mac/);
  await page.waitForFunction(() =>
    document.querySelector("#cloud").textContent.includes("OURA_CLIENT_ID"),
  );
  await waitText("accountEmail", user.email);
  assert.ok(await page.isHidden("#reports"));
  assert.ok(await page.isHidden("#review"));
  await check("#localSummary");
  assert.ok(await page.isVisible("#review"));
  assert.equal(consent.numericTraceOptIn, false);
  assert.ok(await page.isDisabled("#saveConsent"));
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
  await preview("desktop");
  await page.setViewportSize({ width: 390, height: 844 });
  await preview("phone");
  await click("demo");
  await waitText("delta", "2 bpm");
  await preview("phone-demo");
  await page.setViewportSize({ width: 1440, height: 940 });
  await preview("desktop-demo");
  assert.ok(await page.isDisabled("#export"));
  await click("stop");
  assert.ok(await page.isHidden("#draft"));
  await click("start");
  await page.keyboard.press("Escape");
  assert.ok(await page.evaluate(() => !window.testTrack));
  await click("pair");
  await page.waitForSelector("#qr:visible");
  await page.keyboard.press("Escape");
  assert.equal(await page.getAttribute("#qr", "src"), null);
  await click("pair");
  await waitText("watchTime", "Pairing expired");
  assert.equal(await page.getAttribute("#qr", "src"), null);
  const invite = async () => {
    await click("pair");
    await click("copy");
    await waitText("copy", "Copied");
    return page.evaluate(() => window.privateLink);
  };
  const phone = await context.newPage();
  await phone.goto(await invite());
  await phone.click("#join");
  await phone.fill("#bpm", "71");
  await phone.click("#send");
  await waitText("source", "Manual");
  assert.equal(await page.isVisible("#setup"), false);
  await waitText("bpm", "71");
  await waitText("delta", "— bpm");
  await click("stop");
  await phone.close();
  await page.evaluate(() => (window.deny = true));
  await click("start");
  await click("allow");
  await waitText("camTime", "Camera unavailable");
  await page.evaluate(() => (window.deny = false));
  await click("start");
  await click("allow");
  await waitText("feed", "Camera on");
  await page.waitForFunction(
    () => document.querySelector("#cam").textContent !== "—",
    null,
    { timeout: 33000 },
  );
  const cam = Number(await page.textContent("#cam"));
  assert.ok(Math.abs(cam - 90) <= 3);
  assert.equal(await page.isVisible("#empty"), false);
  assert.equal(
    await page.evaluate(() => document.querySelector("#overlay").width),
    160,
  );
  const params = new URLSearchParams(new URL(await invite()).hash.slice(1));
  const token = params.get("t");
  const headers = { Origin: origin, "Content-Type": "application/json" };
  async function post(op, body) {
    const response = await fetch(origin + "/api/" + op, {
      method: "POST",
      headers,
      body: JSON.stringify(body),
    });
    assert.equal(response.status, 200);
    return response.json();
  }
  const { sessionId, senderToken } = await post("join", { invite: token });
  headers.Authorization = "Bearer " + senderToken;
  headers["X-Session-Id"] = sessionId;
  async function send(seq, bpm, timestampMs) {
    const iv = randomBytes(12);
    const cipher = createCipheriv(
      "aes-256-gcm",
      Buffer.from(params.get("k"), "base64url"),
      iv,
    );
    cipher.setAAD(Buffer.from("v1:" + token + ":" + seq));
    const bytes = cipher.update(
      JSON.stringify({ source: "watch", bpm, timestampMs }),
    );
    const box = Buffer.concat([
      iv,
      bytes,
      cipher.final(),
      cipher.getAuthTag(),
    ]).toString("base64");
    await post("send", { seq, box });
  }
  await send(1, 73, Date.now() + 4500);
  await waitText("bpm", "73");
  assert.match(await page.textContent("#watchTime"), /^Received/);
  await send(2, 75, Date.now() - 6000);
  await waitText("bpm", "75");
  await waitText("alignment", "Over 2 s apart");
  await send(3, 89, Date.now());
  await waitText("bpm", "89");
  await waitText("alignment", "End times within 2 s");
  assert.equal(
    await page.textContent("#delta"),
    Math.abs(Number(await page.textContent("#cam")) - 89) + " bpm",
  );
  const download = page.waitForEvent("download");
  await click("export");
  const csv = await readFile(await (await download).path(), "utf8");
  assert.match(csv, /webcam,/);
  assert.match(csv, /watch,\d+,89,provisional/);
  assert.doesNotMatch(csv, /manual/);
  assert.match(csv, /session_stat,value/);
  assert.match(csv, /model,POS/);
  assert.match(csv, /watch_pairs,[1-9]\d*/);
  assert.match(csv, /capture_mode,raw_canvas/);
  assert.match(csv, /capture_verdict,(pass|warn)/);
  assert.match(csv, /capture_resolution,160x160/);
  assert.match(csv, /capture_bppf,/);
  assert.match(csv, /flicker_status,(clear|bg_unavailable|checking|vetoed)/);
  assert.match(csv, /flicker_veto_count,0/);
  assert.match(csv, /cg_policy,calibrated/);
  assert.match(csv, /cg_status,(ok|info|warn|block)/);
  assert.match(csv, /cg_windows,[1-9]\d*/);
  assert.match(csv, /klt_enabled,0/);
  assert.match(csv, /tracker_resets,0/);
  assert.match(csv, /tracker_mode,/);
  // All 4 preflight telemetry rows live quietly inside Settings drawer, never on the Radial dial.
  await reach("#statCapture");
  assert.match(
    await page.textContent("#statCapture"),
    /Uncompressed canvas · 160×160 @ \d+ fps · (Pass|Low fps \(<24\))/,
  );
  assert.notEqual((await page.textContent("#statFlicker")).trim(), "Standby");
  assert.notEqual((await page.textContent("#statLighting")).trim(), "Standby");
  assert.ok((await page.textContent("#statLightingHint")).trim().length > 0);
  assert.equal(await page.textContent("#statTracker"), "Standard");
  assert.equal(await page.textContent("#statTrackerResets"), "0");
  await check("#retain");
  await click("stop");
  await waitText("cam", "—");
  await waitText("bpm", "—");
  assert.ok(await page.isDisabled("#export"));
  assert.ok(
    await page.evaluate(
      () =>
        window.testTrack.readyState === "ended" &&
        !document.querySelector("video").srcObject,
    ),
  );
  const url = new URL(await page.getAttribute("#launch", "href"));
  const [start, end] = url.searchParams.get("text").split("\n").map(Date.parse);
  assert.ok(end - start >= 20000);
  const sample = start + 12000;
  await click("showWatch");
  await page.waitForSelector("#watchCode:visible");
  await page.waitForFunction(() =>
    document.querySelector("#watchStatus").textContent.includes("Waiting"),
  );
  const run = new URL(await page.getAttribute("#runWatch", "href"));
  const image = new gif.GifReader(
    Buffer.from(
      (await page.getAttribute("#watchCode", "src")).split(",")[1],
      "base64",
    ),
  );
  const pixels = new Uint8ClampedArray(image.width * image.height * 4);
  image.decodeAndBlitFrameRGBA(0, pixels);
  assert.equal(jsQR(pixels, image.width, image.height).data, run.href);
  assert.equal(run.searchParams.get("name"), "MirrXor Watch Sync");
  for (const [name, width] of [
    ["desktop", 1440],
    ["mobile", 390],
  ]) {
    await page.setViewportSize({ width, height: 940 });
    if (process.env.PREVIEWS)
      await page.locator("#easyWatch").screenshot({
        path: process.env.PREVIEWS + "/" + name + "-watch.png",
        animations: "disabled",
      });
    assert.ok(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await page.setViewportSize({ width: 1440, height: 940 });
  const push = new URL(run.searchParams.get("text"));
  assert.equal(push.origin, origin);
  const posted = await fetch(push, {
    method: "POST",
    body:
      new Date(sample).toISOString() +
      "|" +
      new Date(sample + 500).toISOString() +
      "|82|bpm|Apple Watch",
  });
  assert.equal(posted.status, 200);
  await page.waitForFunction(() =>
    document.querySelector("#watchResult").textContent.includes("82 bpm"),
  );
  assert.match(await page.textContent("#comparison"), /Apple Health.*1 paired/);
  assert.equal(await page.textContent("#watchStatus"), "Received 1 reading.");
  await waitText("bpm", "82");
  await page.waitForSelector("#watchCode", { state: "hidden" });
  await click("clearWatch");
  await waitText("bpm", "—");
  assert.equal(await page.textContent("#paired"), "");
  // Verify >5 s phone clock skew surfaces a quiet plain-English notice in the Watch QR modal.
  await click("showWatch");
  await page.waitForSelector("#watchCode:visible");
  const skewRun = new URL(await page.getAttribute("#runWatch", "href"));
  const skewPush = new URL(skewRun.searchParams.get("text"));
  const skewPosted = await fetch(skewPush, {
    method: "POST",
    headers: {
      "Content-Type": "text/plain",
      "X-MirrXor-Phone-Time": new Date(Date.now() - 25000).toISOString(),
    },
    body:
      new Date(sample).toISOString() +
      "|" +
      new Date(sample + 500).toISOString() +
      "|84|bpm|Apple Watch",
  });
  assert.equal(skewPosted.status, 200);
  await page.waitForFunction(() =>
    document
      .querySelector("#watchStatus")
      .textContent.includes("Phone clock is about"),
  );
  assert.match(
    await page.textContent("#watchStatus"),
    /Received 1 reading\. Phone clock is about 2[456] s behind; turn on Set Automatically before comparing\./,
  );
  await waitText("bpm", "84");
  await click("clearWatch");
  await waitText("bpm", "—");
  assert.equal(await page.textContent("#watchStatus"), "");
  assert.equal(await page.textContent("#paired"), "");
  const requests = [];
  page.on("request", (r) => requests.push(r.url()));
  await reach("#profile");
  await page.selectOption("#profile", "workout");
  await page.locator("#paste").evaluate((input, t) => {
    const clipboardData = new DataTransfer();
    clipboardData.setData("text/plain", new Date(t).toISOString() + ",87");
    input.dispatchEvent(new ClipboardEvent("paste", { clipboardData }));
  }, sample);
  assert.match(
    await page.textContent("#comparison"),
    /Health Shortcut.*5 s.*1 paired/,
  );
  await page.setInputFiles("#healthFile", {
    name: "heart.json",
    mimeType: "application/json",
    buffer: Buffer.from(
      JSON.stringify([{ samples: [{ time: sample, beatsPerMinute: 78 }] }]),
    ),
  });
  await page.waitForFunction(() =>
    document.querySelector("#comparison").textContent.includes("Local file"),
  );
  assert.match(await page.textContent("#paired"), /78.0/);
  assert.deepEqual(requests, []);
  await click("forget");
  assert.equal(await page.isVisible("#setup"), true);
  assert.equal(await page.textContent("#paired"), "");
  assert.equal(records.length, 0);
  await reach("#draft");
  await page.waitForSelector("#draft:visible");
  assert.ok(await page.isDisabled("#sendReport"));
  await check("#numeric");
  assert.ok(await page.isDisabled("#sendReport"));
  await click("saveConsent");
  await page.waitForSelector("#reports:visible");
  assert.ok(await page.isHidden("#clips"));
  await page.waitForSelector("#sendReport:enabled");
  await page.fill("#feedbackNote", "The watch reading was steady.");
  await page.locator("#feedbackNote").blur();
  await page.setViewportSize({ width: 1280, height: 850 });
  await preview("desktop-account");
  await page.setViewportSize({ width: 390, height: 844 });
  await preview("mobile-account");
  await page.setViewportSize({ width: 1440, height: 940 });
  await check("#replay");
  await click("saveConsent");
  await page.waitForSelector("#clips:visible");
  await page.setInputFiles("#clip", {
    name: "clip.mp4",
    mimeType: "video/mp4",
    buffer: Buffer.from("sample"),
  });
  assert.equal(uploads, 0);
  await click("uploadClip");
  await waitText("accountNotice", "Clip sent to Studio.");
  await click("sendReport");
  await waitText("accountNotice", "Feedback sent.");
  assert.equal(records.length, 1);
  assert.ok(records[0].trace.samples > 0);
  assert.equal(records[0].stats.modelName, "POS");
  assert.equal(records[0].stats.captureMode, "raw_canvas");
  assert.ok(["pass", "warn"].includes(records[0].stats.captureVerdict));
  assert.equal(records[0].stats.captureWidth, 160);
  assert.equal(records[0].stats.captureHeight, 160);
  assert.equal(records[0].stats.captureBppf, null);
  assert.equal(records[0].stats.cgPolicy, "calibrated");
  assert.ok(records[0].stats.cgWindows >= 1);
  assert.equal(records[0].stats.flickerVetoCount, 0);
  assert.equal(records[0].stats.trackerResets, 0);
  assert.ok(records[0].stats.watchPairs >= 1);
  assert.ok(Number.isFinite(records[0].stats.maeBpm));
  assert.ok(Number.isFinite(records[0].stats.biasBpm));
  assert.equal(records[0].studioIngestId, "a".repeat(32));
  assert.equal(records[0].note, "The watch reading was steady.");
  assert.match(await page.textContent("#guidance"), /evenly lit/);

  // Verify clickable stats readout pill opens Settings + expands Session stats,
  // and local float32 weights picker loads valid bundles & rejects NaN fail-closed.
  await page.click("#settings [data-close]");
  await page.click("#statsPill");
  assert.equal(
    await page.evaluate(() => document.getElementById("sessionStatsPanel").open),
    true,
  );
  assert.equal(await page.textContent("#statFlicker"), "Standby");
  assert.equal(await page.textContent("#statCapture"), "Standby");
  assert.equal(await page.textContent("#statLighting"), "Standby");
  await page.click("#modelPanel > summary");
  const synthBundle = {
    format: "mirrxor-browser-weights-v1",
    architecture: "v04_ranker",
    name: "Pulse v0.4 E2E",
    version: "0.4-e2e",
    tensors: {
      ranker: { shape: [35], dtype: "float32", data: Array(35).fill(0.05) },
    },
  };
  await page.setInputFiles("#modelFiles", {
    name: "v04-e2e.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(synthBundle)),
  });
  await page.waitForFunction(() =>
    document.getElementById("modelStatus").textContent.includes("Pulse v0.4 E2E"),
  );
  assert.equal(await page.textContent("#statModel"), "Pulse v0.4 E2E");
  await page.setViewportSize({ width: 1440, height: 940 });
  await page.evaluate(() => {
    document.getElementById("settings").scrollTop = 0;
  });
  await preview("desktop-stats");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.evaluate(() => {
    document.getElementById("settings").scrollTop = 0;
  });
  await preview("mobile-stats");
  await page.setViewportSize({ width: 1440, height: 940 });
  // Corrupt JSON with non-finite/null weight must fail closed while keeping previous model
  await page.setInputFiles("#modelFiles", {
    name: "bad.json",
    mimeType: "application/json",
    buffer: Buffer.from(
      JSON.stringify({ ...synthBundle, tensors: { ranker: { shape: [35], dtype: "float32", data: ["NaN", ...Array(34).fill(0)] } } }),
    ),
  });
  await page.waitForFunction(() =>
    document.getElementById("modelStatus").textContent.includes("Weights rejected"),
  );
  assert.equal(await page.textContent("#statModel"), "Pulse v0.4 E2E");
  await page.click("#resetModel");
  await waitText("statModel", "POS");
  page.once("dialog", (d) => d.accept());
  await click("revoke");
  await page.waitForSelector("#reports", { state: "hidden" });
  assert.equal(records.length, 0);
  assert.ok(await page.isHidden("#clips"));
  assert.ok(await page.isHidden("#review"));
  assert.ok(!(await page.isChecked("#localSummary")));
  await reach("#accountBar button");
  await page.click("#accountBar button");
  await waitText(
    "identity",
    "Sign in to share session feedback and see guidance.",
  );
  await preview("signed-out");
  let linked = true;
  const sha = "a".repeat(64);
  await page.route("**/api/oura/*", (route) => {
    if (route.request().url().endsWith("/disconnect")) linked = false;
    return route.fulfill({
      json: {
        configured: true,
        linked,
        dmg: "https://example.test/mac.dmg",
        sha,
      },
    });
  });
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await waitText("links", "Linked · Oura Cloud");
  assert.equal(await page.isVisible("#setup"), false);
  await click("disconnectOura");
  await waitText("links", "No wearable linked");
  assert.equal(
    await page.getAttribute("#dmg", "href"),
    "https://example.test/mac.dmg",
  );
  assert.ok((await page.textContent("#checksum")).includes(sha));

  // Web Bluetooth 0x180D HR + fail-closed RR-HRV mock-GATT flow in Chrome.
  await reach("#bleConnect");
  assert.equal(await page.isVisible("#bleNotice"), false);
  assert.equal(await page.isVisible("#bleConnect"), true);
  await click("bleConnect");
  await waitText("links", "Linked · Bluetooth HR");
  assert.equal(await page.isVisible("#setup"), false);
  await waitText("bleStatus", "Connected · Polar H10 · chest");
  assert.deepEqual(await page.evaluate(() => window.__mockBle.requests), [
    { filters: [{ services: [0x180d] }] },
  ]);
  await page.evaluate(() => {
    const rsaTick = (i) =>
      Math.round(((800 + 28 * Math.sin((2 * Math.PI * i) / 7)) * 1024) / 1000);
    for (let i = 0; i < 5; i++) {
      window.__mockBle.emit({ bpm: 76, rrTicks: [rsaTick(i)] });
    }
  });
  await waitText("bpm", "76");
  await waitText("source", "Bluetooth HR");
  assert.match(await page.textContent("#watchTime"), /^Bluetooth/);
  await waitText("bleHr", "76 bpm");
  assert.equal(await page.textContent("#bleRmssd"), "—");
  assert.equal(await page.textContent("#bleSdnn"), "—");
  assert.match(await page.textContent("#bleHrv"), /HRV pending/);

  // Sensor contact loss must gate invalid BPM and pause HRV fail-closed.
  await page.evaluate(() => {
    window.__mockBle.emit({
      bpm: 199,
      contactSupported: true,
      contactDetected: false,
      rrTicks: [400],
    });
  });
  await waitText("bleHr", "—");
  assert.equal(await page.textContent("#bpm"), "76");
  assert.match(await page.textContent("#bleStatus"), /Check sensor contact/);
  assert.equal(await page.textContent("#bleRmssd"), "—");

  // Accumulate >= 60 s clean RR intervals -> unlock RMSSD & SDNN.
  await page.evaluate(() => {
    const rsaTick = (i) =>
      Math.round(((800 + 28 * Math.sin((2 * Math.PI * i) / 7)) * 1024) / 1000);
    for (let i = 0; i < 80; i++) {
      window.__mockBle.emit({ bpm: 75, rrTicks: [rsaTick(i + 5)] });
    }
  });
  await waitText("bpm", "75");
  await waitText("bleHr", "75 bpm");
  assert.match(await page.textContent("#bleRmssd"), /^\d+\.\d ms$/);
  assert.match(await page.textContent("#bleSdnn"), /^\d+\.\d ms$/);
  assert.match(await page.textContent("#bleHrv"), /clean RR/);

  // Verify Light & Dark themes and responsive layout with BLE open.
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  await page.setViewportSize({ width: 1440, height: 940 });
  await page.click("#watch [data-close]");
  await page.click("#theme");
  assert.equal(
    await page.evaluate(() => document.documentElement.dataset.theme),
    "light",
  );
  await page.click("#theme");
  assert.equal(
    await page.evaluate(() => document.documentElement.dataset.theme),
    "dark",
  );

  // Export CSV captures live BLE HR source cleanly.
  const bleDownload = page.waitForEvent("download");
  await click("export");
  const bleCsv = await readFile(await (await bleDownload).path(), "utf8");
  assert.match(bleCsv, /ble_hr:polar_h10,\d+,75,provisional/);

  // Stop disconnects BLE cleanly and removes all GATT listeners.
  await click("stop");
  await waitText("links", "No wearable linked");
  await waitText("bpm", "—");
  assert.equal(await page.isVisible("#bleMetrics"), false);
  assert.deepEqual(await page.evaluate(() => window.__mockBle.counts()), {
    deviceListeners: 0,
    charListeners: 0,
    connected: false,
    notify: false,
  });

  // Opt-in ?klt=1 flow: verifies toggle defaults ON via query flag, KLT locks on textured
  // synthetic face, fails closed on occlusion (+1 tracker reset), and toggles cleanly.
  const kltPage = await context.newPage();
  kltPage.setDefaultTimeout(8000);
  await kltPage.addInitScript(() => {
    window.__kltOcclude = false;
    navigator.mediaDevices.getUserMedia = async () => {
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = 240;
      const ctx = canvas.getContext("2d");
      const stream = canvas.captureStream(30);
      const track = (window.__kltTrack = stream.getVideoTracks()[0]);
      const timer = setInterval(() => {
        if (track.readyState === "ended") return clearInterval(timer);
        ctx.fillStyle = window.__kltOcclude ? "#08080a" : "#1c1e22";
        ctx.fillRect(0, 0, 320, 240);
        if (window.__kltOcclude) return;
        const cx = 160 + Math.round(4 * Math.sin(performance.now() * 0.002));
        const cy = 120;
        ctx.fillStyle = "rgb(188,140,108)";
        ctx.beginPath();
        ctx.ellipse(cx, cy, 54, 68, 0, 0, Math.PI * 2);
        ctx.fill();
        // Deterministic facial texture markers inside forehead and cheeks for KLT corners
        for (let gy = -56; gy <= 56; gy += 8) {
          for (let gx = -44; gx <= 44; gx += 8) {
            if ((gx / 50) ** 2 + (gy / 64) ** 2 > 0.92) continue;
            const d = ((gx * 7 + gy * 13) & 15) - 8;
            ctx.fillStyle =
              "rgb(" + (188 + d * 2) + "," + (140 + d * 2) + "," + (108 + d) + ")";
            ctx.fillRect(cx + gx - 2, cy + gy - 2, 4, 4);
          }
        }
        ctx.fillStyle = "rgb(82,64,54)";
        ctx.fillRect(cx - 26, cy - 12, 16, 6);
        ctx.fillRect(cx + 10, cy - 12, 16, 6);
      }, 33);
      return stream;
    };
  });
  await kltPage.goto(origin + "/?klt=1");
  await kltPage.waitForSelector("#start:visible");
  assert.equal(await kltPage.isChecked("#kltToggle"), true);
  assert.equal(await kltPage.textContent("#statTracker"), "KLT 30 Hz (opt-in)");
  assert.equal(await kltPage.textContent("#statTrackerResets"), "0");
  await kltPage.click("#start");
  await kltPage.click("#allow");
  await kltPage.waitForFunction(
    () => document.getElementById("statFace").textContent === "Locked (klt)",
  );
  assert.equal(await kltPage.textContent("#statTracker"), "KLT 30 Hz (active)");
  assert.equal(await kltPage.textContent("#statTrackerResets"), "0");
  await kltPage.evaluate(() => {
    window.__kltOcclude = true;
  });
  await kltPage.waitForFunction(
    () => Number(document.getElementById("statTrackerResets").textContent) >= 1,
  );
  await kltPage.click("#stop");
  assert.ok(
    await kltPage.evaluate(
      () =>
        window.__kltTrack.readyState === "ended" &&
        !document.querySelector("video").srcObject,
    ),
  );
  await kltPage.click('.dock [data-open="settings"]');
  await kltPage.uncheck("#kltToggle");
  assert.equal(await kltPage.textContent("#statTracker"), "Standard");
  await kltPage.close();

  // Safari / unsupported browser graceful 1-line fallback check.
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "userAgent", {
      configurable: true,
      value:
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15",
    });
    Object.defineProperty(navigator, "bluetooth", {
      configurable: true,
      value: undefined,
    });
  });
  await page.reload();
  await page.click("#connect");
  await page.click("#ble > summary");
  assert.equal(await page.isVisible("#bleNotice"), true);
  assert.equal(
    (await page.textContent("#bleNotice")).trim(),
    "Chrome or Edge required for Bluetooth HR; use Apple Shortcut QR above.",
  );
  assert.equal(await page.isVisible("#bleControls"), false);

  assert.deepEqual(errors, []);
  console.log("Dashboard synthetic Chromium checks passed");
} finally {
  await browser.close();
  server.close();
}
