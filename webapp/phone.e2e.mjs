// Synthetic loopback smoke test. Uses one headless Chromium process.
import { createRequire } from "node:module";
import { once } from "node:events";
import assert from "node:assert/strict";
import jsQR from "jsqr";
import { relay } from "./loopback.mjs";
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
    "--disable-background-networking",
    "--renderer-process-limit=1",
    "--num-raster-threads=1",
    "--js-flags=--single-threaded --max-old-space-size=64",
  ],
});
const server = relay().listen(0, "127.0.0.1");
await once(server, "listening");
const origin = "http://127.0.0.1:" + server.address().port;
try {
  const context = await browser.newContext({
    isMobile: true,
    hasTouch: true,
    viewport: { width: 390, height: 844 },
  });
  context.setDefaultTimeout(5000);
  const errors = [];
  context.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  context.on("weberror", (e) => errors.push(e.error().message));
  const viewer = await context.newPage();
  await viewer.goto(origin);
  await viewer.click("#connect");
  await viewer.click("#live > summary");
  await viewer.click("#pair");
  await viewer.waitForSelector("#qr:visible");
  const { size, pixels } = await viewer.locator("#qr").evaluate((img) => {
    const size = img.clientWidth;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = size;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0, size, size);
    return {
      size,
      pixels: Array.from(ctx.getImageData(0, 0, size, size).data),
    };
  });
  const decoded = jsQR(Uint8ClampedArray.from(pixels), size, size);
  assert.ok(decoded);
  const url = new URL(decoded.data);
  assert.equal(url.origin + url.pathname, origin + "/pair");
  const phone = await context.newPage();
  await phone.goto(origin + "/pair");
  assert.equal(await phone.title(), "Manual reference · MirrXor");
  assert.equal(await phone.textContent("footer"), "Built by Blood");
  if (process.env.PREVIEWS)
    await phone.screenshot({
      path: process.env.PREVIEWS + "/pair.png",
      fullPage: true,
      animations: "disabled",
    });
  assert.ok(await phone.isDisabled("#join"));
  async function paste(text) {
    return phone.locator("#privateLink").evaluate((field, text) => {
      const clipboardData = new DataTransfer();
      clipboardData.setData("text/plain", text);
      const event = new ClipboardEvent("paste", {
        clipboardData,
        cancelable: true,
      });
      field.dispatchEvent(event);
      return event.defaultPrevented && field.value === "";
    }, text);
  }
  assert.ok(await paste("https://other.invalid/pair" + url.hash));
  assert.ok(await phone.isDisabled("#join"));
  assert.ok(await paste(url.href));
  assert.ok(await phone.isEnabled("#join"));
  await phone.reload();
  assert.ok(await phone.isDisabled("#join"));
  await phone.goto("about:blank");
  await phone.goto(url.href);
  assert.ok(await phone.isEnabled("#join"));
  assert.ok(!new URL(phone.url()).hash);
  await phone.reload();
  assert.ok(await phone.isDisabled("#join"));
  await phone.evaluate((hash) => {
    location.hash = hash;
  }, url.hash);
  await phone.waitForFunction(
    () => !location.hash && !document.querySelector("#join").disabled,
  );
  await phone.click("#join");
  await phone.fill("#bpm", "75");
  await phone.click("#send");
  await viewer.waitForFunction(
    () => document.querySelector("#bpm").textContent === "75",
  );
  await viewer.click("#stop");
  // Verify mobile ?klt=1 opt-in flag toggles cleanly with no layout overflow or console errors.
  await viewer.goto(origin + "/?klt=1");
  assert.equal(await viewer.isChecked("#kltToggle"), true);
  assert.equal(await viewer.textContent("#statTracker"), "KLT 30 Hz (opt-in)");
  assert.ok(
    await viewer.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  );
  assert.deepEqual(errors, []);
  console.log(
    "QR scan, paste, fresh navigation, reused tab and encrypted manual delivery passed",
  );
} finally {
  await browser.close();
  server.close();
}
