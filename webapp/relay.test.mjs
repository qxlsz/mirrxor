import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { createCipheriv, randomBytes } from "node:crypto";
import jsQR from "jsqr";
import gif from "omggif";
import { relay } from "./loopback.mjs";
import { openReading } from "./public/pair.js";
import { createPair, joinManual } from "./public/pair.js";
import { readFileSync } from "node:fs";

const raw = randomBytes(32),
  invite = randomBytes(32).toString("base64url");
const key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, [
  "decrypt",
]);
function seal(payload, seq = 1) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", raw, iv);
  cipher.setAAD(Buffer.from("v1:" + invite + ":" + seq));
  const bytes = Buffer.isBuffer(payload)
    ? payload
    : Buffer.from(JSON.stringify(payload));
  return {
    seq,
    box: Buffer.concat([
      iv,
      cipher.update(bytes),
      cipher.final(),
      cipher.getAuthTag(),
    ]).toString("base64"),
  };
}
const sample = () => ({ bpm: 89, timestampMs: Date.now(), source: "watch" });
test("CryptoKit combined format, token and sequence AAD, nonce, ciphertext and tag integrity", async () => {
  const reading = sample(),
    frame = seal(reading);
  assert.deepEqual(await openReading(key, invite, frame), reading);
  await assert.rejects(
    openReading(key, randomBytes(32).toString("base64url"), frame),
  );
  await assert.rejects(openReading(key, invite, { ...frame, seq: 2 }));
  for (const i of [0, 12, -1]) {
    const bytes = Buffer.from(frame.box, "base64");
    bytes[i < 0 ? bytes.length - 1 : i] ^= 1;
    await assert.rejects(
      openReading(key, invite, { seq: 1, box: bytes.toString("base64") }),
    );
  }
});
test("authenticated malformed UTF-8 and invalid readings are rejected", async () => {
  for (const x of [
    { bpm: "73" },
    { bpm: 24 },
    { bpm: 251 },
    { timestampMs: 1.2 },
    { source: "fake" },
    { extra: 1 },
    { ["__proto__"]: 1 },
  ])
    await assert.rejects(openReading(key, invite, seal({ ...sample(), ...x })));
  await assert.rejects(openReading(key, invite, seal(Buffer.from([255]))));
});
test("D2 stale samples drop without throwing, positive and negative clock offsets tolerate drift", async () => {
  for (const offset of [-120000, -61000, -5000, 500, 5000, 30000, 65000]) {
    const reading = { ...sample(), timestampMs: Date.now() + offset };
    assert.deepEqual(
      await openReading(key, invite, seal(reading)),
      Math.abs(offset) > 60000 ? null : reading,
    );
  }
});
test("D5 noncanonical trailing bits fail before fetch", async () => {
  const bad = "A".repeat(42) + "B";
  for (const [t, k] of [
    [invite, bad],
    [bad, invite],
  ])
    await assert.rejects(
      joinManual("#v=1&t=" + t + "&k=" + k + "&e=1800000000000", () => {}),
      /Invalid code/,
    );
});

async function browser(t) {
  const app = relay();
  app.listen(0, "127.0.0.1");
  await once(app, "listening");
  t.after(() => {
    app.close();
    app.closeAllConnections();
  });
  const origin = "http://127.0.0.1:" + app.address().port;
  const events = new EventTarget(),
    urls = [],
    polls = [];
  const original = fetch,
    timeout = setTimeout;
  function patch(fields) {
    for (const [name, value] of Object.entries(fields)) {
      const prev = Object.getOwnPropertyDescriptor(globalThis, name);
      Object.defineProperty(globalThis, name, {
        value,
        configurable: true,
        writable: true,
      });
      t.after(() =>
        prev
          ? Object.defineProperty(globalThis, name, prev)
          : delete globalThis[name],
      );
    }
  }
  patch({
    location: { origin },
    window: events,
    addEventListener: events.addEventListener.bind(events),
    removeEventListener: events.removeEventListener.bind(events),
    fetch: (path, init) => {
      urls.push(path);
      return original(origin + path, {
        ...init,
        headers: { ...init.headers, origin },
      });
    },
    setTimeout: (fn, ms, ...args) => {
      if (fn.name !== "poll") return timeout(fn, ms, ...args);
      polls.push(fn);
      return 0;
    },
  });
  return { origin, urls, polls, patch, events };
}
function scan(viewer) {
  const image = new gif.GifReader(
    Buffer.from(viewer.qrDataUrl.split(",")[1], "base64"),
  );
  const pixels = new Uint8ClampedArray(image.width * image.height * 4);
  image.decodeAndBlitFrameRGBA(0, pixels);
  return new URL(jsQR(pixels, image.width, image.height).data);
}
test("QR and manual browser roundtrip over fixed URLs, clean pagehide", async (t) => {
  const { origin, urls, polls, events } = await browser(t);
  const states = [],
    readings = [];
  const viewer = await createPair({
    onState: (s) => states.push(s),
    onReading: (r) => readings.push(r),
  });
  const url = scan(viewer);
  assert.equal(url.origin + url.pathname, origin + "/pair");
  assert.equal(url.search, "");
  assert.match(url.hash, /^#v=1&t=[\w-]{43}&k=[\w-]{43}&e=\d{13}$/);
  const sender = await joinManual(url.hash, () => {});
  await sender.send(78);
  await polls[0]();
  assert.deepEqual(states, ["waiting", "connected"]);
  assert.equal(readings[0].source, "manual");
  assert.equal(readings[0].bpm, 78);
  events.dispatchEvent(new Event("pagehide"));
  await assert.rejects(sender.send(80));
  assert.deepEqual(urls, [
    "/api/session",
    "/api/join",
    "/api/send",
    "/api/poll",
    "/api/stop",
    "/api/stop",
  ]);
});
test("D2 disconnect mid-decrypt suppresses late reading", async (t) => {
  const { polls } = await browser(t);
  const readings = [];
  const viewer = await createPair({
    onState: () => {},
    onReading: (r) => readings.push(r),
  });
  const sender = await joinManual(scan(viewer).hash, () => {});
  await sender.send(83);
  const decrypt = crypto.subtle.decrypt.bind(crypto.subtle);
  t.mock.method(crypto.subtle, "decrypt", (...args) => {
    viewer.close();
    return decrypt(...args);
  });
  await polls[0]();
  assert.equal(crypto.subtle.decrypt.mock.callCount(), 1);
  assert.deepEqual(readings, []);
  sender.close();
});
test("D5 fragment scrub and synchronous disconnect as soon as form becomes visible", async (t) => {
  const { patch } = await browser(t);
  const viewer = await createPair({ onState: () => {}, onReading: () => {} });
  location.hash = scan(viewer).hash;
  const elements = new Map();
  const el = (k) => {
    if (!elements.has(k)) elements.set(k, {});
    return elements.get(k);
  };
  let scrubbed;
  patch({
    history: {
      replaceState(...args) {
        scrubbed = args;
      },
    },
    document: { querySelector: el },
  });
  Object.defineProperty(el("form"), "hidden", {
    set(hidden) {
      if (!hidden) el("#stop").onclick();
    },
  });
  await import("./public/manual.js");
  assert.deepEqual(scrubbed, [null, "", "/pair"]);
  await el("#join").onclick();
  assert.equal(el("[role=status]").textContent, "Disconnected.");
  viewer.close();
});
test("a second scan in an existing phone tab scrubs the fragment and enables manual entry", async (t) => {
  const { patch, events, urls } = await browser(t);
  const fields = new Map();
  function field(name) {
    if (!fields.has(name)) fields.set(name, { disabled: true });
    return fields.get(name);
  }
  patch({
    document: { querySelector: field },
    history: {
      replaceState(_data, _title, path) {
        assert.equal(path, "/pair");
        location.hash = "";
      },
    },
  });
  location.hash = "";
  await import("./public/manual.js?reused");
  const join = field("#join");
  assert.ok(join.disabled);
  const scanAgain = (hash) => {
    location.hash = hash;
    events.dispatchEvent(new Event("hashchange"));
    assert.equal(location.hash, "");
  };
  scanAgain("#v=1&t=incomplete");
  assert.ok(join.disabled);
  const valid =
    "#v=1&t=" + invite + "&k=" + raw.toString("base64url") + "&e=1800000000000";
  scanAgain("#" + encodeURIComponent(valid.slice(1)));
  assert.equal(join.disabled, false);
  events.dispatchEvent(new Event("pagehide"));
  assert.ok(join.disabled);
  scanAgain(valid);
  assert.equal(join.disabled, false);
  assert.deepEqual(urls, []);
});

test("public assets avoid remote resources, dynamic code and HTML injection", () => {
  for (const name of [
    "dashboard.js",
    "correlation.js",
    "wearables.js",
    "camera.js",
    "pair.js",
    "manual.js",
    "index.html",
    "pair.html",
    "styles.css",
    "pair.css",
  ]) {
    const source = readFileSync("public/" + name, "utf8");
    assert.doesNotMatch(
      source,
      /\.innerHTML|eval\(|document\.write|https:\/\/|wss?:\/\//,
    );
  }
});
test("D2 live dashboard ages by monotonic receipt, never resurrects, clears on disconnect and stop", async (t) => {
  const { patch, polls, events } = await browser(t);
  const ids = new Map();
  const makeEl = (id = "") => {
    const el = {
      id,
      hidden: false,
      disabled: false,
      textContent: id === "hint" ? "initial" : "",
      value: "",
      width: 0,
      height: 0,
      clientWidth: 300,
      clientHeight: 120,
      src: null,
      lastElementChild: { textContent: "" },
      parentElement: {},
      classList: { toggle() {} },
      getContext: () => ({
        translate() {},
        createRadialGradient: () => ({ addColorStop() {} }),
        createLinearGradient: () => ({ addColorStop() {} }),
        fillRect() {},
        strokeRect() {},
        lineTo() {},
        stroke() {},
      }),
      showModal() {},
      close() {},
      removeAttribute(a) {
        if (a === "src") this.src = null;
      },
      closest: () => null,
    };
    if (id) ids.set(id, el);
    return el;
  };
  for (const id of [
    "hint",
    "guide",
    "notice",
    "overlay",
    "trace",
    "empty",
    "mode",
    "elapsed",
    "start",
    "stop",
    "pair",
    "demo",
    "export",
    "feed",
    "cam",
    "bpm",
    "camTime",
    "source",
    "watchTime",
    "alignment",
    "delta",
    "chartTitle",
    "consent",
    "allow",
    "qr",
    "copy",
    "pairing",
    "expiry",
    "healthFile",
    "paste",
    "copyWindow",
    "fetchOura",
    "launch",
    "forget",
    "shortcut",
    "dmg",
    "cloud",
    "authorize",
    "disconnectOura",
    "links",
    "setup",
    "retain",
    "paired",
    "bounds",
    "comparison",
    "profile",
    "checksum",
  ])
    makeEl(id);
  let tick,
    monotonic = 5000;
  patch({
    document: {
      body: makeEl(),
      getElementById: (id) => ids.get(id),
      querySelector: () => makeEl(),
      querySelectorAll: () => [],
    },
    devicePixelRatio: 1,
    ResizeObserver: class {
      observe() {}
    },
    setInterval: (fn) => {
      tick = fn;
    },
  });
  const real = Date.now;
  let offset = 0;
  t.mock.method(Date, "now", () => real() + offset);
  t.mock.method(performance, "now", () => monotonic);
  await import("./public/dashboard.js");
  await ids.get("pair").onclick();
  const sender = await joinManual(
    scan({ qrDataUrl: ids.get("qr").src }).hash,
    () => {},
  );
  offset = 30000;
  await sender.send(99);
  offset = 0;
  await polls[0]();
  assert.equal(ids.get("bpm").textContent, "—");
  offset = 30000;
  tick();
  assert.equal(ids.get("bpm").textContent, "—");
  offset = 4500;
  await sender.send(88);
  offset = 0;
  await polls[0]();
  assert.equal(ids.get("bpm").textContent, 88);
  assert.match(ids.get("watchTime").title, /Sender timestamp/);
  monotonic += 11000;
  tick();
  assert.equal(ids.get("bpm").textContent, "—");
  offset = 30000;
  tick();
  assert.equal(ids.get("bpm").textContent, "—");
  offset = -3000;
  await sender.send(77);
  offset = 0;
  await polls.at(-1)();
  assert.equal(ids.get("bpm").textContent, 77);
  events.dispatchEvent(new Event("offline"));
  assert.equal(ids.get("bpm").textContent, "—");
  ids.get("stop").onclick();
  assert.ok(ids.get("export").disabled);
});
