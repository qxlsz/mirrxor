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
  const click = (id) => page.locator("#" + id).click();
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
    if (process.env.PREVIEWS)
      await page.screenshot({
        path: process.env.PREVIEWS + "/" + name + ".png",
        fullPage: true,
      });
  };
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
  assert.deepEqual(errors, []);
  console.log("Dashboard synthetic Chromium checks passed");
} finally {
  await browser.close();
  server.close();
}
