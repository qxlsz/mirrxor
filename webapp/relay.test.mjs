import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { createCipheriv, randomBytes } from "node:crypto";
import { WebSocket } from "ws";
import jsQR from "jsqr";
import gif from "omggif";
import { relay } from "./server.mjs";
import { openReading } from "./public/pair.js";

async function local(t, options = {}) {
  const server = relay({ production: false, origin: null, ...options });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const origin = "http://127.0.0.1:" + server.address().port;
  const clients = [];
  t.after(() => {
    for (const ws of clients) ws.terminate();
    server.close();
  });
  function socket(headers = { origin }) {
    const ws = new WebSocket(origin.replace("http", "ws") + "/relay", {
      headers,
    });
    clients.push(ws);
    return ws;
  }
  async function open() {
    const ws = socket();
    await once(ws, "open");
    return ws;
  }
  async function create() {
    const viewer = await open();
    send(viewer, { type: "create" });
    const { token, expiresAt } = await read(viewer);
    return { viewer, token, expiresAt };
  }
  async function both() {
    const { viewer, token } = await create();
    const sender = await open();
    const ack = read(viewer);
    send(sender, { type: "join", token });
    const connected = await read(sender);
    assert.equal(connected.type, "connected");
    assert.deepEqual(await ack, connected);
    return { viewer, sender, token };
  }
  return { origin, socket, open, create, both };
}
const send = (ws, m) => ws.send(JSON.stringify(m));
const read = async (ws) => JSON.parse((await once(ws, "message"))[0]);
const code = async (ws) => (await once(ws, "close"))[0];
const frame = {
  type: "reading",
  seq: 1,
  box: randomBytes(96).toString("base64"),
};

test(
  "actual QR round trip, manual client and live receiver",
  { timeout: 5000 },
  async (t) => {
    const { origin } = await local(t);
    // Load the same two JS responses served to the browser.
    const source = async (path) => (await fetch(origin + path)).text();
    const moduleUrl = (s) =>
      "data:text/javascript;base64," + Buffer.from(s).toString("base64");
    const pair = await import(
      moduleUrl(
        (await source("/pair.js")).replace(
          "./qr.mjs",
          moduleUrl(await source("/qr.mjs")),
        ),
      )
    );
    const events = new EventTarget();
    const browser = {
      location: { origin },
      WebSocket: class extends WebSocket {
        constructor(url) {
          super(url, { origin });
        }
      },
      addEventListener: events.addEventListener.bind(events),
      removeEventListener: events.removeEventListener.bind(events),
    };
    for (const [name, value] of Object.entries(browser)) {
      const previous = Object.getOwnPropertyDescriptor(globalThis, name);
      Object.defineProperty(globalThis, name, { value, configurable: true });
      t.after(() =>
        previous
          ? Object.defineProperty(globalThis, name, previous)
          : delete globalThis[name],
      );
    }
    const states = [];
    const reading = Promise.withResolvers(),
      closed = Promise.withResolvers();
    const viewer = await pair.createPair({
      onState: (s) => states.push(s),
      onReading: reading.resolve,
    });
    t.after(viewer.close);
    const image = new gif.GifReader(
      Buffer.from(viewer.qrDataUrl.split(",")[1], "base64"),
    );
    const pixels = new Uint8ClampedArray(image.width * image.height * 4);
    image.decodeAndBlitFrameRGBA(0, pixels);
    const link = new URL(jsQR(pixels, image.width, image.height).data);
    assert.equal(link.origin + link.pathname, origin + "/pair");
    assert.equal(link.search, "");
    assert.match(link.hash, /^#v=1&t=[\w-]{43}&k=[\w-]{43}&e=\d{13}$/);
    const sender = await pair.joinManual(link.hash, (s) => {
      if (s === "closed") closed.resolve();
    });
    t.after(sender.close);
    await sender.send(78);
    const result = await reading.promise;
    assert.equal(result.source, "manual");
    assert.equal(result.bpm, 78);
    await assert.rejects(viewer.copyLink(), /unavailable/);
    viewer.close();
    await closed.promise;
    assert.deepEqual(states, ["waiting", "connected", "closed"]);
  },
);

test("AES-GCM Watch combined format authenticates token, sequence and bytes", async () => {
  const raw = randomBytes(32),
    token = randomBytes(32).toString("base64url");
  const key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, [
    "decrypt",
  ]);
  const reading = { source: "watch", timestampMs: Date.now(), bpm: 73.2 };
  function seal(data) {
    const iv = randomBytes(12);
    const c = createCipheriv("aes-256-gcm", raw, iv);
    c.setAAD(Buffer.from("v1:" + token + ":1"));
    return Buffer.concat([
      iv,
      c.update(JSON.stringify(data)),
      c.final(),
      c.getAuthTag(),
    ]).toString("base64");
  }
  const box = seal(reading);
  assert.deepEqual(await openReading(key, token, { seq: 1, box }), reading);
  await assert.rejects(openReading(key, token, { seq: 2, box }));
  await assert.rejects(openReading(key, "wrong", { seq: 1, box }));
  await assert.rejects(
    openReading(key, token, { seq: 1, box: box.slice(0, -4) + "AAAA" }),
  );
  for (const patch of [{ source: "other" }, { timestampMs: 1 }, { bpm: -1 }]) {
    await assert.rejects(
      openReading(key, token, { seq: 1, box: seal({ ...reading, ...patch }) }),
      /Invalid reading/,
    );
  }
});

test("single-use join and frame replay rejection", async (t) => {
  const { both, open } = await local(t);
  const { viewer, sender, token } = await both();
  const extra = await open();
  send(extra, { type: "join", token });
  assert.equal(await code(extra), 4003);
  send(sender, frame);
  assert.deepEqual(await read(viewer), frame);
  const stopped = code(viewer);
  send(sender, frame);
  assert.equal(await code(sender), 4003);
  assert.equal(await stopped, 4003);
});
test("stop revokes unclaimed invite, sender stop ends active session", async (t) => {
  const { create, open, both } = await local(t);
  const { viewer, token } = await create();
  viewer.close(1000);
  await code(viewer);
  const extra = await open();
  send(extra, { type: "join", token });
  assert.equal(await code(extra), 4003);
  const active = await both();
  active.sender.close(1000);
  assert.equal(await code(active.viewer), 1000);
});
test("expiry applies both before and after join", async (t) => {
  const { create, both } = await local(t, { inviteMs: 120, sessionMs: 75 });
  const { viewer } = await create();
  assert.equal(await code(viewer), 4001);
  const active = await both();
  assert.deepEqual(
    await Promise.all([code(active.viewer), code(active.sender)]),
    [4001, 4001],
  );
});
test("capacity, malformed JSON, binary frames, cleartext and rate limits", async (t) => {
  const { create, open, both } = await local(t, { capacity: 1 });
  const { viewer } = await create();
  for (const bad of ["{", "null", '{"type":"create"}', Buffer.from("binary")]) {
    const ws = await open();
    ws.send(bad);
    assert.equal(await code(ws), 4003);
  }
  viewer.close();
  await code(viewer);
  const { sender } = await both();
  send(sender, { ...frame, box: '{"bpm":70}' });
  assert.equal(await code(sender), 4003);
  const active = await both();
  for (let seq = 1; seq <= 16; seq++) send(active.sender, { ...frame, seq });
  assert.equal(await code(active.sender), 4003);
});
test("reject more than thirty upgrade attempts per address per minute", async (t) => {
  const { open, socket } = await local(t);
  for (let i = 0; i < 30; i++) {
    const ws = await open();
    ws.close();
    await code(ws);
  }
  await once(socket(), "error");
});
test("origin, TLS proxy gate, health, mobile page and private routes", async (t) => {
  assert.throws(() => relay({ production: true, origin: null }));
  const { origin, socket } = await local(t);
  await once(socket({ origin: "https://bad.invalid" }), "error");
  await once(socket({}), "error");
  assert.equal((await fetch(origin + "/server.mjs")).status, 404);
  assert.match(
    await (await fetch(origin + "/pair")).text(),
    /Manual reference/,
  );
  const prod = await local(t, {
    production: true,
    origin: "https://example.invalid",
  });
  assert.equal((await fetch(prod.origin + "/healthz")).status, 200);
  assert.equal((await fetch(prod.origin + "/pair")).status, 403);
  const headers = {
    host: "example.invalid",
    origin: "https://example.invalid",
    "fly-client-ip": "127.0.0.1",
  };
  await once(prod.socket(headers), "error");
  await once(prod.socket({ ...headers, "x-forwarded-proto": "https" }), "open");
});
