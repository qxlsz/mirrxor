// Independent offline security, privacy & pairing-protocol red-team audit suite
// Target: origin/qxlsz/web-dashboard (833cd33) + read-only cross-check of origin/qxlsz/web-watch (226a1b3)
// Strictly local loopback (127.0.0.1) only; zero external network traffic.
import test, { describe } from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { createCipheriv, randomBytes } from "node:crypto";
import { spawn, execFileSync } from "node:child_process";
import http from "node:http";
import net from "node:net";
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { WebSocket } from "ws";
import { relay } from "../server.mjs";
import { openReading } from "../public/pair.js";

const webappDir = fileURLToPath(new URL("..", import.meta.url));
const sendJson = (ws, msg) => ws.send(JSON.stringify(msg));
const readJson = async (ws) => JSON.parse((await once(ws, "message"))[0]);
const closeCode = async (ws) => (await once(ws, "close"))[0];

async function startRelay(t, options = {}) {
  const server = relay({ production: false, origin: null, ...options });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const port = server.address().port;
  const origin = "http://127.0.0.1:" + port;
  const clients = [];
  t.after(() => {
    for (const ws of clients) ws.terminate();
    server.close();
  });
  function socket(headers = { origin }, path = "/relay", extraOpts = {}) {
    const ws = new WebSocket("ws://127.0.0.1:" + port + path, {
      headers,
      ...extraOpts,
    });
    clients.push(ws);
    return ws;
  }
  async function open(headers = { origin }, path = "/relay", extraOpts = {}) {
    const ws = socket(headers, path, extraOpts);
    await once(ws, "open");
    return ws;
  }
  async function create(headers = { origin }) {
    const viewer = await open(headers);
    sendJson(viewer, { type: "create" });
    const msg = await readJson(viewer);
    assert.equal(msg.type, "waiting");
    return { viewer, token: msg.token, expiresAt: msg.expiresAt };
  }
  async function pair(viewerHeaders = { origin }, senderHeaders = { origin }) {
    const { viewer, token, expiresAt } = await create(viewerHeaders);
    const sender = await open(senderHeaders);
    const viewerAck = readJson(viewer);
    sendJson(sender, { type: "join", token });
    const senderAck = await readJson(sender);
    assert.equal(senderAck.type, "connected");
    assert.deepEqual(await viewerAck, senderAck);
    return { viewer, sender, token, expiresAt: senderAck.expiresAt };
  }
  return { server, port, origin, socket, open, create, pair };
}

function sealReading(rawKey, token, seq, payload) {
  const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", rawKey, iv);
  cipher.setAAD(Buffer.from("v1:" + token + ":" + seq));
  const data =
    typeof payload === "string" || Buffer.isBuffer(payload)
      ? payload
      : JSON.stringify(payload);
  return Buffer.concat([
    iv,
    cipher.update(data),
    cipher.final(),
    cipher.getAuthTag(),
  ]).toString("base64");
}

function rawHttp(port, { method = "GET", path = "/", headers = {} } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request(
      { host: "127.0.0.1", port, method, path, headers },
      (res) => {
        const chunks = [];
        res.on("data", (c) => chunks.push(c));
        res.on("end", () =>
          resolve({
            status: res.statusCode,
            headers: res.headers,
            body: Buffer.concat(chunks).toString("utf8"),
          }),
        );
      },
    );
    req.on("error", reject);
    req.end();
  });
}

function rawTcp(port, payload) {
  return new Promise((resolve, reject) => {
    const sock = net.connect(port, "127.0.0.1", () => sock.write(payload));
    const chunks = [];
    sock.on("data", (c) => chunks.push(c));
    sock.on("end", () => resolve(Buffer.concat(chunks).toString("utf8")));
    sock.on("close", () => resolve(Buffer.concat(chunks).toString("utf8")));
    sock.on("error", (err) => {
      if (err.code === "ECONNRESET" || err.code === "EPIPE") {
        resolve(Buffer.concat(chunks).toString("utf8"));
      } else {
        reject(err);
      }
    });
    sock.setTimeout(1500, () => {
      sock.destroy();
      resolve(Buffer.concat(chunks).toString("utf8"));
    });
  });
}

async function freePort() {
  const probe = net.createServer();
  probe.listen(0, "127.0.0.1");
  await once(probe, "listening");
  const port = probe.address().port;
  probe.close();
  await once(probe, "close");
  return port;
}

async function loadBrowserPair(origin) {
  const source = async (path) => (await fetch(origin + path)).text();
  const moduleUrl = (s) =>
    "data:text/javascript;base64," + Buffer.from(s).toString("base64");
  return import(
    moduleUrl(
      (await source("/pair.js")).replace(
        "./qr.mjs",
        moduleUrl(await source("/qr.mjs")),
      ),
    )
  );
}

function installBrowserGlobals(t, origin, overrides = {}) {
  const events = new EventTarget();
  const globals = {
    location: { origin, hash: "" },
    WebSocket: class extends WebSocket {
      constructor(url) {
        super(url, { origin });
      }
    },
    addEventListener: events.addEventListener.bind(events),
    removeEventListener: events.removeEventListener.bind(events),
    ...overrides,
  };
  for (const [name, value] of Object.entries(globals)) {
    const previous = Object.getOwnPropertyDescriptor(globalThis, name);
    Object.defineProperty(globalThis, name, { value, configurable: true });
    t.after(() =>
      previous
        ? Object.defineProperty(globalThis, name, previous)
        : delete globalThis[name],
    );
  }
  return events;
}

// ============================================================================
// PART A: PASSING SECURITY & PRIVACY INVARIANTS
// ============================================================================

describe("Passing Security & Privacy Invariants", () => {
  test(
    "V1: server.mjs emits zero stdout/stderr and zero token/key/BPM leaks across full lifecycle and error paths",
    { timeout: 10000 },
    async (t) => {
      const port = await freePort();
      const origin = "http://127.0.0.1:" + port;
      const child = spawn(process.execPath, ["server.mjs"], {
        cwd: webappDir,
        env: { ...process.env, PORT: String(port), NODE_ENV: "development" },
        stdio: ["ignore", "pipe", "pipe"],
      });
      let stdout = "";
      let stderr = "";
      child.stdout.on("data", (d) => (stdout += d.toString("utf8")));
      child.stderr.on("data", (d) => (stderr += d.toString("utf8")));
      t.after(() => {
        if (child.exitCode === null) child.kill("SIGTERM");
      });

      // Wait until /healthz responds on loopback.
      let ready = false;
      for (let i = 0; i < 40; i++) {
        try {
          const r = await rawHttp(port, { path: "/healthz" });
          if (r.status === 200) {
            assert.equal(r.body, "ok\n");
            ready = true;
            break;
          }
        } catch {
          await new Promise((r) => setTimeout(r, 50));
        }
      }
      assert.ok(ready, "server.mjs did not start on loopback");

      // Exercise error HTTP paths.
      const errResponses = [
        await rawHttp(port, { method: "POST", path: "/pair" }),
        await rawHttp(port, { path: "/", headers: { host: "evil.invalid" } }),
        await rawHttp(port, { path: "/../server.mjs" }),
        await rawHttp(port, { path: "/nonexistent" }),
      ];
      assert.deepEqual(
        errResponses.map((r) => r.status),
        [405, 403, 404, 404],
      );

      // Exercise full encrypted pairing + sentinel reading + attack probes.
      const viewer = new WebSocket("ws://127.0.0.1:" + port + "/relay", {
        headers: { origin },
      });
      await once(viewer, "open");
      sendJson(viewer, { type: "create" });
      const { token } = await readJson(viewer);
      const rawKey = randomBytes(32);
      const sender = new WebSocket("ws://127.0.0.1:" + port + "/relay", {
        headers: { origin },
      });
      await once(sender, "open");
      sendJson(sender, { type: "join", token });
      await Promise.all([readJson(viewer), readJson(sender)]);

      const box = sealReading(rawKey, token, 1, {
        bpm: 77.7,
        timestampMs: Date.now(),
        source: "watch",
      });
      sendJson(sender, { type: "reading", seq: 1, box });
      const forwarded = await readJson(viewer);
      assert.equal(forwarded.box, box);

      // Trigger malformed, binary, and oversized close paths.
      const bad = new WebSocket("ws://127.0.0.1:" + port + "/relay", {
        headers: { origin },
      });
      await once(bad, "open");
      bad.send("not-json-" + token);
      assert.equal(await closeCode(bad), 4003);

      const big = new WebSocket("ws://127.0.0.1:" + port + "/relay", {
        headers: { origin },
      });
      await once(big, "open");
      big.send("x".repeat(2048));
      await once(big, "close");

      viewer.close(1000);
      await once(sender, "close");

      // Re-check /healthz after active traffic.
      const healthAfter = await rawHttp(port, { path: "/healthz" });
      assert.equal(healthAfter.status, 200);
      assert.equal(healthAfter.body, "ok\n");

      // Check zero leaks in error bodies and zero bytes on stdout/stderr.
      const keyB64 = rawKey.toString("base64url");
      for (const r of [...errResponses, healthAfter]) {
        for (const secret of [token, keyB64, "77.7", "server.mjs", "Error"]) {
          assert.doesNotMatch(r.body, new RegExp(secret.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
        }
      }

      child.kill("SIGTERM");
      await once(child, "exit");
      assert.equal(stdout, "", "server.mjs must emit zero bytes to stdout");
      assert.equal(stderr, "", "server.mjs must emit zero bytes to stderr");
    },
  );

  test(
    "V2: 20-way concurrent single-use join race yields strictly 1 winner and 19 rejections",
    { timeout: 5000 },
    async (t) => {
      const { create, open } = await startRelay(t);
      const { viewer, token } = await create();
      const racers = await Promise.all(Array.from({ length: 20 }, () => open()));

      const viewerMessages = [];
      viewer.on("message", (d) => viewerMessages.push(JSON.parse(d.toString())));

      const outcomes = racers.map(
        (ws) =>
          new Promise((resolve) => {
            ws.once("message", (d) =>
              resolve({ kind: "msg", data: JSON.parse(d.toString()), ws }),
            );
            ws.once("close", (code) => resolve({ kind: "close", code, ws }));
          }),
      );

      // Fire all 20 join frames synchronously in the same tick.
      for (const ws of racers) sendJson(ws, { type: "join", token });

      const settled = await Promise.all(outcomes);
      const winners = settled.filter((o) => o.kind === "msg");
      const losers = settled.filter((o) => o.kind === "close");
      assert.equal(winners.length, 1);
      assert.equal(winners[0].data.type, "connected");
      assert.equal(losers.length, 19);
      assert.ok(losers.every((l) => l.code === 4003));

      // Winner can send a reading and viewer receives only 1 connected + 1 reading.
      const frame = {
        type: "reading",
        seq: 1,
        box: randomBytes(96).toString("base64"),
      };
      sendJson(winners[0].ws, frame);
      await new Promise((r) => setTimeout(r, 30));
      assert.deepEqual(
        viewerMessages.map((m) => m.type),
        ["connected", "reading"],
      );
      assert.equal(viewerMessages[1].box, frame.box);
    },
  );

  test(
    "V3: cross-session ciphertext transplant, bit-flips, truncated boxes, and invalid decrypted payloads rejected",
    { timeout: 5000 },
    async () => {
      const rawA = randomBytes(32);
      const rawB = randomBytes(32);
      const tokenA = randomBytes(32).toString("base64url");
      const tokenB = randomBytes(32).toString("base64url");
      const keyA = await crypto.subtle.importKey("raw", rawA, "AES-GCM", false, [
        "decrypt",
      ]);
      const keyB = await crypto.subtle.importKey("raw", rawB, "AES-GCM", false, [
        "decrypt",
      ]);
      const good = { bpm: 74.5, timestampMs: Date.now(), source: "watch" };
      const boxA = sealReading(rawA, tokenA, 1, good);

      assert.deepEqual(await openReading(keyA, tokenA, { seq: 1, box: boxA }), good);

      // Cross-session transplants: different key+token, same key+different token, different seq.
      await assert.rejects(openReading(keyB, tokenB, { seq: 1, box: boxA }));
      await assert.rejects(openReading(keyA, tokenB, { seq: 1, box: boxA }));
      await assert.rejects(openReading(keyA, tokenA, { seq: 2, box: boxA }));

      // Single-bit flips in IV (offset 0), ciphertext (offset 14), and GCM tag (last byte).
      const rawBox = Buffer.from(boxA, "base64");
      for (const offset of [0, 14, rawBox.length - 1]) {
        const mutated = Buffer.from(rawBox);
        mutated[offset] ^= 0x01;
        await assert.rejects(
          openReading(keyA, tokenA, { seq: 1, box: mutated.toString("base64") }),
        );
      }

      // Truncated box (< 28 bytes).
      await assert.rejects(
        openReading(keyA, tokenA, {
          seq: 1,
          box: randomBytes(20).toString("base64"),
        }),
      );

      // Invalid decrypted UTF-8 and schema/type bypasses.
      await assert.rejects(
        openReading(keyA, tokenA, {
          seq: 1,
          box: sealReading(rawA, tokenA, 1, Buffer.from([0xff, 0xfe, 0xfd])),
        }),
      );
      const invalidPayloads = [
        "null",
        "[1,2,3]",
        '{"bpm":72,"timestampMs":' + Date.now() + ',"source":"watch","extra":1}',
        '{"bpm":72,"timestampMs":' + Date.now() + ',"source":"watch","__proto__":{}}',
        JSON.stringify({ bpm: "72", timestampMs: Date.now(), source: "watch" }),
        JSON.stringify({ bpm: true, timestampMs: Date.now(), source: "watch" }),
        JSON.stringify({ bpm: 24.99, timestampMs: Date.now(), source: "watch" }),
        JSON.stringify({ bpm: 250.01, timestampMs: Date.now(), source: "watch" }),
        JSON.stringify({ bpm: 72, timestampMs: Date.now() + 0.5, source: "watch" }),
        JSON.stringify({ bpm: 72, timestampMs: String(Date.now()), source: "watch" }),
        JSON.stringify({ bpm: 72, timestampMs: Date.now(), source: "spoofed" }),
      ];
      for (const payload of invalidPayloads) {
        await assert.rejects(
          openReading(keyA, tokenA, {
            seq: 1,
            box: sealReading(rawA, tokenA, 1, payload),
          }),
        );
      }
    },
  );

  test(
    "V3: relay enforces strict sequence monotonicity, exact keys, prototype safety, and canonical base64",
    { timeout: 5000 },
    async (t) => {
      const { pair, open } = await startRelay(t);
      const validBox = randomBytes(96).toString("base64");

      // Prototype-key token lookup must not crash or match.
      for (const tok of ["__proto__", "constructor", "toString", "valueOf"]) {
        const ws = await open();
        sendJson(ws, { type: "join", token: tok });
        assert.equal(await closeCode(ws), 4003);
      }

      // Bad reading payloads on an active session must revoke both endpoints with 4003.
      // Split across fresh relay instances to stay well under the 30 upgrades/min/IP limit.
      const badFrames = [
        JSON.stringify({ type: "reading", seq: 0, box: validBox }),
        JSON.stringify({ type: "reading", seq: 2, box: validBox }),
        JSON.stringify({ type: "reading", seq: -1, box: validBox }),
        JSON.stringify({ type: "reading", seq: 1.5, box: validBox }),
        JSON.stringify({ type: "reading", seq: "1", box: validBox }),
        JSON.stringify({ type: "reading", seq: 1, box: validBox, extra: 1 }),
        `{"type":"reading","seq":1,"box":"${validBox}","__proto__":{}}`,
        JSON.stringify({ type: "reading", seq: 1, box: '{"bpm":72,"timestampMs":1700000000000,"source":"watch"}' }),
        JSON.stringify({ type: "reading", seq: 1, box: randomBytes(96).toString("base64url") }),
        JSON.stringify({ type: "reading", seq: 1, box: validBox.slice(0, -1) }),
        JSON.stringify({ type: "reading", seq: 1, box: validBox.slice(0, 20) + "\n" + validBox.slice(20) }),
        JSON.stringify({ type: "reading", seq: 1, box: randomBytes(20).toString("base64") }), // < 40 chars
        JSON.stringify({ type: "reading", seq: 1, box: randomBytes(400).toString("base64") }), // > 512 chars
        JSON.stringify({ type: "join", token: "x".repeat(43) }),
      ];
      for (let i = 0; i < badFrames.length; i += 10) {
        const batch = await startRelay(t);
        for (const raw of badFrames.slice(i, i + 10)) {
          const { viewer, sender } = await batch.pair();
          const viewerClosed = closeCode(viewer);
          sender.send(raw);
          assert.equal(await closeCode(sender), 4003);
          assert.equal(await viewerClosed, 4003);
        }
      }

      // Viewer attempting to send any message revokes session with 4003.
      {
        const { viewer, sender } = await pair();
        const senderClosed = closeCode(sender);
        sendJson(viewer, { type: "reading", seq: 1, box: validBox });
        assert.equal(await closeCode(viewer), 4003);
        assert.equal(await senderClosed, 4003);
      }
    },
  );

  test(
    "V4: oversized single/fragmented frames rejected, permessage-deflate refused, malformed upgrade survives",
    { timeout: 5000 },
    async (t) => {
      const { port, origin, pair, open } = await startRelay(t);

      // 1. Server refuses permessage-deflate negotiation even if client offers it.
      const wsComp = new WebSocket("ws://127.0.0.1:" + port + "/relay", {
        headers: { origin },
        perMessageDeflate: true,
      });
      t.after(() => wsComp.terminate());
      const [upgradeRes] = await once(wsComp, "upgrade");
      assert.equal(upgradeRes.headers["sec-websocket-extensions"], undefined);
      wsComp.close();

      // 2. Single oversized frame (> 1024 B) closes sender with 1009 and revokes peer with 4003.
      {
        const { viewer, sender } = await pair();
        const viewerClosed = closeCode(viewer);
        sender.send("A".repeat(1025));
        assert.equal(await closeCode(sender), 1009);
        assert.equal(await viewerClosed, 4003);
      }

      // 3. Multi-frame fragmented message (> 1024 B total across 3 fragments) rejected with 1009.
      {
        const { viewer, sender } = await pair();
        const viewerClosed = closeCode(viewer);
        sender.send("A".repeat(400), { fin: false });
        sender.send("B".repeat(400), { fin: false });
        sender.send("C".repeat(400), { fin: true });
        assert.equal(await closeCode(sender), 1009);
        assert.equal(await viewerClosed, 4003);
      }

      // 4. Malformed HTTP Upgrade missing Sec-WebSocket-Key does not crash server.
      const rawReply = await rawTcp(
        port,
        `GET /relay HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nOrigin: ${origin}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n`,
      );
      assert.match(rawReply, /^HTTP\/1\.1 400 /);

      // Server remains healthy afterward.
      const healthy = await open();
      healthy.close();
    },
  );

  test(
    "V4: idle post-upgrade socket closed by 5s hello timeout",
    { timeout: 8000 },
    async (t) => {
      const { open } = await startRelay(t);
      const idle = await open();
      const started = Date.now();
      assert.equal(await closeCode(idle), 4003);
      const elapsed = Date.now() - started;
      assert.ok(elapsed >= 4500 && elapsed <= 6500, `unexpected timeout ${elapsed}ms`);
    },
  );

  test(
    "V5: PUBLIC_ORIGIN validation, Host/X-Forwarded-Proto/Origin spoofing, CSP, CORS, and path traversal",
    { timeout: 5000 },
    async (t) => {
      // Startup validation matrix.
      assert.throws(() => relay({ production: true, origin: null }));
      assert.throws(() => relay({ production: true, origin: "" }));
      for (const badOrigin of [
        "http://mirrxor.com",
        "https://mirrxor.com/",
        "https://mirrxor.com:443",
        "https://MIRRXOR.COM",
        "https://mirrxor.com/pair",
        "https://user:pass@mirrxor.com",
        "not-a-url",
      ]) {
        assert.throws(() => relay({ production: true, origin: badOrigin }), badOrigin);
      }

      // Production server checks.
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
      });
      const goodHeaders = {
        host: "mirrxor.com",
        "x-forwarded-proto": "https",
      };

      // Untrusted Host / X-Forwarded-Proto / CSP injection attempts -> 403 empty body.
      const badHttpHeaders = [
        { host: "evil.com", "x-forwarded-proto": "https" },
        { host: "mirrxor.com:443", "x-forwarded-proto": "https" },
        { host: "mirrxor.com.evil.com", "x-forwarded-proto": "https" },
        { host: "mirrxor.com; script-src 'unsafe-inline'", "x-forwarded-proto": "https" },
        { host: "mirrxor.com", "x-forwarded-proto": "http" },
        { host: "mirrxor.com", "x-forwarded-proto": "HTTPS" },
        { host: "mirrxor.com", "x-forwarded-proto": "https, http" },
        { host: "mirrxor.com" },
      ];
      for (const headers of badHttpHeaders) {
        const res = await rawHttp(prod.port, { path: "/", headers });
        assert.equal(res.status, 403);
        assert.equal(res.body, "");
      }

      // Trusted HTTP responses: CSP, no-store preserved across sirv assets, no CORS.
      for (const route of ["/", "/pair", "/app.js", "/pair.js", "/qr.mjs"]) {
        const res = await rawHttp(prod.port, { path: route, headers: goodHeaders });
        assert.equal(res.status, 200, route);
        assert.equal(res.headers["cache-control"], "no-store", route);
        assert.equal(res.headers["referrer-policy"], "no-referrer", route);
        assert.equal(res.headers["x-content-type-options"], "nosniff", route);
        assert.equal(res.headers["access-control-allow-origin"], undefined, route);
        assert.match(
          res.headers["content-security-policy"],
          /default-src 'self'; connect-src 'self' wss:\/\/mirrxor\.com; script-src 'self';.*frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'/,
        );
      }

      // Disallowed HTTP methods & CORS preflight -> 405 empty body.
      for (const method of ["POST", "PUT", "DELETE", "PATCH", "OPTIONS"]) {
        const res = await rawHttp(prod.port, {
          method,
          path: "/pair",
          headers: { ...goodHeaders, origin: "https://evil.com" },
        });
        assert.equal(res.status, 405);
        assert.equal(res.body, "");
        assert.equal(res.headers["access-control-allow-origin"], undefined);
      }

      // Raw path traversal probes (bypassing fetch URL normalization) -> 404.
      for (const traversal of [
        "/../server.mjs",
        "/%2e%2e/server.mjs",
        "/..%2fpackage.json",
        "/%2e%2e%2fDockerfile",
        "/.dockerignore",
        "/relay.test.mjs",
      ]) {
        const res = await rawHttp(prod.port, { path: traversal, headers: goodHeaders });
        assert.equal(res.status, 404, traversal);
      }

      // WS upgrade spoofing probes (Origin, path query, Fly-Client-IP, proto).
      const badWsCases = [
        { headers: { ...goodHeaders, origin: "https://evil.com", "fly-client-ip": "198.51.100.1" } },
        { headers: { ...goodHeaders, origin: "https://mirrxor.com.evil.com", "fly-client-ip": "198.51.100.1" } },
        { headers: { ...goodHeaders, origin: "HTTPS://MIRRXOR.COM", "fly-client-ip": "198.51.100.1" } },
        { headers: { ...goodHeaders, origin: "null", "fly-client-ip": "198.51.100.1" } },
        { headers: { ...goodHeaders, "fly-client-ip": "198.51.100.1" } },
        { headers: { ...goodHeaders, origin: "https://mirrxor.com" } },
        { headers: { ...goodHeaders, origin: "https://mirrxor.com", "fly-client-ip": "not-an-ip" } },
        { headers: { ...goodHeaders, origin: "https://mirrxor.com", "fly-client-ip": "1.2.3.4, 5.6.7.8" } },
        { headers: { host: "mirrxor.com", origin: "https://mirrxor.com", "fly-client-ip": "198.51.100.1", "x-forwarded-proto": "http" } },
        { path: "/relay?token=leak", headers: { ...goodHeaders, origin: "https://mirrxor.com", "fly-client-ip": "198.51.100.1" } },
        { path: "/relay/", headers: { ...goodHeaders, origin: "https://mirrxor.com", "fly-client-ip": "198.51.100.1" } },
      ];
      for (const c of badWsCases) {
        const ws = prod.socket(c.headers, c.path ?? "/relay");
        await once(ws, "error");
      }

      // Valid production upgrade succeeds.
      const okWs = await prod.open({
        ...goodHeaders,
        origin: "https://mirrxor.com",
        "fly-client-ip": "198.51.100.1",
      });
      okWs.close();
    },
  );

  test(
    "V5: static frontend code has zero DOM XSS sinks and zero external subresource URLs",
    async () => {
      const publicDir = fileURLToPath(new URL("../public", import.meta.url));
      const files = readdirSync(publicDir);
      for (const file of files) {
        const content = readFileSync(publicDir + "/" + file, "utf8");
        assert.doesNotMatch(
          content,
          /\b(innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\s*\(|new\s+Function)\b/,
          `DOM XSS sink in ${file}`,
        );
        // Only the W3C SVG XML namespace URL is permitted in HTML.
        const urls = content.match(/https?:\/\/[^\s"'<>)]+/g) ?? [];
        assert.deepEqual(
          urls.filter((u) => u !== "http://www.w3.org/2000/svg"),
          [],
          `Unexpected external URL in ${file}`,
        );
      }
    },
  );

  test(
    "V7: late in-flight async decrypt after disconnect is suppressed; manual.js strips URL fragment immediately",
    { timeout: 5000 },
    async (t) => {
      const { origin, open } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);

      const readings = [];
      const states = [];
      const viewer = await pairMod.createPair({
        onState: (s) => states.push(s),
        onReading: (r) => readings.push(r),
      });
      t.after(viewer.close);

      // Extract token and key by intercepting clipboard writeText.
      let copiedLink = "";
      const prevNav = Object.getOwnPropertyDescriptor(globalThis, "navigator");
      Object.defineProperty(globalThis, "navigator", {
        value: {
          clipboard: {
            async writeText(text) {
              copiedLink = text;
            },
          },
        },
        configurable: true,
      });
      t.after(() =>
        prevNav
          ? Object.defineProperty(globalThis, "navigator", prevNav)
          : delete globalThis.navigator,
      );
      await viewer.copyLink();
      const params = new URLSearchParams(new URL(copiedLink).hash.slice(1));
      const token = params.get("t");
      const rawKey = Buffer.from(params.get("k"), "base64url");

      const sender = await open();
      sendJson(sender, { type: "join", token });
      await readJson(sender);
      await new Promise((r) => setTimeout(r, 20));
      assert.ok(states.includes("connected"));

      // Intercept crypto.subtle.decrypt so we can close viewer while decrypt is pending.
      const realDecrypt = crypto.subtle.decrypt.bind(crypto.subtle);
      const gate = Promise.withResolvers();
      const started = Promise.withResolvers();
      crypto.subtle.decrypt = async (...args) => {
        started.resolve();
        await gate.promise;
        return realDecrypt(...args);
      };
      t.after(() => {
        crypto.subtle.decrypt = realDecrypt;
      });

      sendJson(sender, {
        type: "reading",
        seq: 1,
        box: sealReading(rawKey, token, 1, {
          bpm: 75,
          timestampMs: Date.now(),
          source: "watch",
        }),
      });
      await started.promise;
      viewer.close();
      gate.resolve();
      await new Promise((r) => setTimeout(r, 30));
      assert.equal(readings.length, 0, "late decrypted reading after close must be suppressed");

      // Verify manual.js immediately clears fragment via history.replaceState on module load.
      const replaced = [];
      const mockEl = () => ({ hidden: false, disabled: true, value: "", textContent: "" });
      const prevHist = Object.getOwnPropertyDescriptor(globalThis, "history");
      const prevDoc = Object.getOwnPropertyDescriptor(globalThis, "document");
      Object.defineProperty(globalThis, "location", {
        value: { origin, hash: new URL(copiedLink).hash },
        configurable: true,
      });
      Object.defineProperty(globalThis, "history", {
        value: { replaceState: (...args) => replaced.push(args) },
        configurable: true,
      });
      Object.defineProperty(globalThis, "document", {
        value: { querySelector: () => mockEl() },
        configurable: true,
      });
      t.after(() => {
        if (prevHist) Object.defineProperty(globalThis, "history", prevHist);
        else delete globalThis.history;
        if (prevDoc) Object.defineProperty(globalThis, "document", prevDoc);
        else delete globalThis.document;
      });
      const manualSource = readFileSync(
        fileURLToPath(new URL("../public/manual.js", import.meta.url)),
        "utf8",
      );
      const pairUrl = new URL("../public/pair.js", import.meta.url).href;
      await import(
        "data:text/javascript;base64," +
          Buffer.from(manualSource.replace("./pair.js", pairUrl)).toString("base64"),
      );
      assert.deepEqual(replaced, [[null, "", "/pair"]]);
    },
  );

  test(
    "V9: Swift WebRelay.swift (origin/qxlsz/web-watch 226a1b3) wire contract aligns with relay and pair.js",
    { timeout: 5000 },
    async (t) => {
      const swift = execFileSync(
        "git",
        ["show", "origin/qxlsz/web-watch:watch_reference/WebRelay.swift"],
        { cwd: webappDir, encoding: "utf8" },
      );
      // Verify documented security/protocol contract constants in WebRelay.swift.
      assert.match(swift, /value\.utf8\.count <= 512/);
      assert.match(swift, /\[A-Za-z0-9_-\]\{43\}/);
      assert.match(swift, /"ws" \+ origin\.dropFirst\(4\) \+ "\/relay"/);
      assert.match(swift, /setValue\(origin, forHTTPHeaderField: "Origin"\)/);
      assert.match(swift, /URLSessionConfiguration\.ephemeral/);
      assert.match(swift, /socket\.maximumMessageSize = 1024/);
      assert.match(swift, /willPerformHTTPRedirection/);
      assert.match(swift, /"v1:\\\(token\):\\\(seq\)"/);
      assert.match(swift, /"source":"watch"/);
      assert.match(swift, /now\.timeIntervalSince\(lastSend\) >= 0\.21/);
      assert.match(swift, /min\(end, Date\(\)\.addingTimeInterval\(900\)\)/);

      // End-to-end loopback wire check using exact Swift message encoding.
      const { origin, open } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);
      const got = Promise.withResolvers();
      const viewer = await pairMod.createPair({
        onState: () => {},
        onReading: got.resolve,
      });

      let copied = "";
      const prevNav = Object.getOwnPropertyDescriptor(globalThis, "navigator");
      Object.defineProperty(globalThis, "navigator", {
        value: { clipboard: { async writeText(v) { copied = v; } } },
        configurable: true,
      });
      t.after(() =>
        prevNav
          ? Object.defineProperty(globalThis, "navigator", prevNav)
          : delete globalThis.navigator,
      );
      await viewer.copyLink();
      const url = new URL(copied);
      const params = new URLSearchParams(url.hash.slice(1));
      const token = params.get("t");
      const rawKey = Buffer.from(params.get("k"), "base64url");
      assert.equal(token.length, 43);
      assert.equal(rawKey.length, 32);

      // Exact Swift join + reading wire format.
      const sender = await open();
      sender.send(`{"type":"join","token":"${token}"}`);
      const ack = await readJson(sender);
      assert.equal(ack.type, "connected");
      const ts = Date.now();
      const swiftJson = `{"bpm":72.5,"timestampMs":${ts},"source":"watch"}`;
      const box = sealReading(rawKey, token, 1, swiftJson);
      sender.send(`{"type":"reading","seq":1,"box":"${box}"}`);
      assert.deepEqual(await got.promise, {
        bpm: 72.5,
        timestampMs: ts,
        source: "watch",
      });
      viewer.close();
      await once(sender, "close");
    },
  );
});

// ============================================================================
// PART B: CONFIRMED DEFECT REPRODUCTIONS (audit-only against 833cd33)
// Each test strictly reproduces a confirmed defect on unmodified 833cd33.
// When fixed in a follow-up PR, flip these into post-fix regression assertions.
// ============================================================================

describe("Confirmed Defect Reproductions (833cd33 — fix in follow-up PR)", () => {
  test(
    "[DEFECT D1] zombie sender socket at invite-expiry boundary ignores close, malformed JSON, binary, and rate limits (server.mjs:162-165)",
    { timeout: 5000 },
    async (t) => {
      const { create, open } = await startRelay(t, { inviteMs: 60_000 });
      const { viewer, token, expiresAt } = await create();
      const sender = await open();
      const viewerClosed = closeCode(viewer);

      // Simulate clock crossing expiresAt before setTimeout callback executes.
      const realNow = Date.now;
      Date.now = () => expiresAt + 5;
      t.after(() => {
        Date.now = realNow;
      });

      sendJson(sender, { type: "join", token });
      assert.equal(await viewerClosed, 4001);

      // DEFECT: session.sender was not set before stop(4001), hello was cleared,
      // and session was already deleted from sessions -> sender stays OPEN forever!
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(
        sender.readyState,
        WebSocket.OPEN,
        "Expected D1 reproduction: sender stayed OPEN instead of closing with 4001",
      );

      // DEFECT AMPLIFICATION: subsequent malformed JSON, binary frames, and >12/s flood
      // all invoke stop() -> revoke() -> sessions.delete(session) === false -> NO-OP!
      sender.send("{not-json");
      sender.send(Buffer.from("binary-ignored"));
      for (let i = 0; i < 25; i++) sender.send('{"type":"junk"}');
      await new Promise((r) => setTimeout(r, 60));
      assert.equal(
        sender.readyState,
        WebSocket.OPEN,
        "Expected D1 reproduction: zombie sender survived malformed, binary, and rate-limit violations",
      );
    },
  );

  test(
    "[DEFECT D2a] positive phone-vs-laptop clock skew silently suppresses live readings in app.js and resurrects future readings (app.js:140-144 vs pair.js:31)",
    { timeout: 5000 },
    async (t) => {
      const { origin, open } = await startRelay(t);

      // Build minimal DOM harness to run the unmodified webapp/public/app.js.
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
        "hint", "guide", "notice", "overlay", "trace", "empty", "mode",
        "elapsed", "start", "stop", "pair", "demo", "export", "feed",
        "cam", "bpm", "camTime", "source", "watchTime", "alignment",
        "delta", "chartTitle", "consent", "allow", "qr", "copy",
        "pairing", "expiry",
      ]) makeEl(id);

      const timers = [];
      const realSetInterval = globalThis.setInterval;
      let copiedLink = "";
      const windowEvents = new EventTarget();
      const prev = {};
      const patch = {
        devicePixelRatio: 1,
        ResizeObserver: class { observe() {} },
        window: windowEvents,
        document: {
          body: { classList: { toggle() {} } },
          getElementById: (id) => ids.get(id),
          querySelector: () => ({ videoWidth: 0, videoHeight: 0 }),
          querySelectorAll: () => [],
          createElement: () => ({ click() {} }),
        },
        navigator: {
          clipboard: {
            async writeText(text) {
              copiedLink = text;
            },
          },
        },
        setInterval: (fn, ms) => {
          const handle = realSetInterval(fn, ms);
          timers.push(handle);
          return handle;
        },
        location: { origin, hash: "" },
        WebSocket: class extends WebSocket {
          constructor(url) {
            super(url, { origin });
          }
        },
        addEventListener: windowEvents.addEventListener.bind(windowEvents),
        removeEventListener: windowEvents.removeEventListener.bind(windowEvents),
      };
      for (const [k, v] of Object.entries(patch)) {
        prev[k] = Object.getOwnPropertyDescriptor(globalThis, k);
        Object.defineProperty(globalThis, k, { value: v, configurable: true });
      }
      t.after(() => {
        for (const h of timers) clearInterval(h);
        // Stop app.js before restoring globals so ws.onclose doesn't invoke render() without document.
        try {
          ids.get("stop")?.onclick?.();
        } catch {}
        for (const [k, d] of Object.entries(prev)) {
          if (d) Object.defineProperty(globalThis, k, d);
          else delete globalThis[k];
        }
      });

      const appSrc = readFileSync(
        fileURLToPath(new URL("../public/app.js", import.meta.url)),
        "utf8",
      );
      const cameraUrl = new URL("../public/camera.js", import.meta.url).href;
      const pairSrc = (await (await fetch(origin + "/pair.js")).text()).replace(
        "./qr.mjs",
        "data:text/javascript;base64," +
          Buffer.from(await (await fetch(origin + "/qr.mjs")).text()).toString("base64"),
      );
      const pairUrl =
        "data:text/javascript;base64," + Buffer.from(pairSrc).toString("base64");
      await import(
        "data:text/javascript;base64," +
          Buffer.from(
            appSrc
              .replace("./camera.js", cameraUrl)
              .replace("./pair.js", pairUrl),
          ).toString("base64"),
      );

      // Start pairing from dashboard UI and copy link.
      await ids.get("pair").onclick();
      await ids.get("copy").onclick();
      const params = new URLSearchParams(new URL(copiedLink).hash.slice(1));
      const token = params.get("t");
      const rawKey = Buffer.from(params.get("k"), "base64url");

      const sender = await open();
      sendJson(sender, { type: "join", token });
      await readJson(sender);
      await new Promise((r) => setTimeout(r, 30));

      // Send a live Watch reading with +600ms positive phone-vs-laptop clock skew.
      // pair.js openReading ACCEPTS it (|skew| <= 60_000), history records it (export enabled),
      // yet app.js fresh() rejects age < 0 -> live BPM hidden as "—" / "No fresh reading"!
      const futureTs = Date.now() + 600;
      sendJson(sender, {
        type: "reading",
        seq: 1,
        box: sealReading(rawKey, token, 1, {
          bpm: 84,
          timestampMs: futureTs,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(ids.get("export").disabled, false, "Reading was accepted into history");
      assert.equal(ids.get("bpm").textContent, "—", "Expected D2a: +600ms skew hides live BPM");
      assert.equal(
        ids.get("watchTime").textContent,
        "No fresh reading",
        "Expected D2a: +600ms skew reports No fresh reading",
      );

      // Wait until laptop clock catches up AND the 500ms tick() re-renders:
      // the hidden future reading materializes late!
      await new Promise((r) => setTimeout(r, 1250));
      assert.equal(
        String(ids.get("bpm").textContent),
        "84",
        "Expected D2a: hidden future-dated reading materialized once laptop clock caught up",
      );

      // Confirm disconnect immediately clears stale reading on screen.
      const closed = once(sender, "close");
      sender.close(1000);
      await closed;
      await new Promise((r) => setTimeout(r, 60));
      assert.equal(ids.get("bpm").textContent, "—");
      ids.get("stop").onclick();
      for (const h of timers) clearInterval(h);
      await new Promise((r) => setTimeout(r, 40));
    },
  );

  test(
    "[DEFECT D2b] single sample crossing 60s skew+transit boundary tears down entire pairing session (pair.js:31,77 vs WebRelay.swift:63)",
    { timeout: 5000 },
    async (t) => {
      const { origin, open } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);
      const states = [];
      const readings = [];
      const viewer = await pairMod.createPair({
        onState: (s) => states.push(s),
        onReading: (r) => readings.push(r),
      });
      t.after(viewer.close);

      let copied = "";
      const prevNav = Object.getOwnPropertyDescriptor(globalThis, "navigator");
      Object.defineProperty(globalThis, "navigator", {
        value: { clipboard: { async writeText(v) { copied = v; } } },
        configurable: true,
      });
      t.after(() =>
        prevNav
          ? Object.defineProperty(globalThis, "navigator", prevNav)
          : delete globalThis.navigator,
      );
      await viewer.copyLink();
      const params = new URLSearchParams(new URL(copied).hash.slice(1));
      const token = params.get("t");
      const rawKey = Buffer.from(params.get("k"), "base64url");

      const sender = await open();
      sendJson(sender, { type: "join", token });
      await readJson(sender);
      await new Promise((r) => setTimeout(r, 20));

      // First reading succeeds.
      sendJson(sender, {
        type: "reading",
        seq: 1,
        box: sealReading(rawKey, token, 1, {
          bpm: 72,
          timestampMs: Date.now() - 5000,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 30));
      assert.equal(readings.length, 1);

      // Second reading is 61s old (e.g. 56s-old HealthKit sample passing WebRelay.swift <60s + 5s skew).
      // DEFECT: openReading throws -> ws.onmessage .catch() tears down the entire session with "error"!
      const senderClosed = closeCode(sender);
      sendJson(sender, {
        type: "reading",
        seq: 2,
        box: sealReading(rawKey, token, 2, {
          bpm: 73,
          timestampMs: Date.now() - 61_000,
          source: "watch",
        }),
      });
      await senderClosed;
      assert.equal(states.at(-1), "error");
    },
  );

  test(
    "[DEFECT D3a] single IP staying under 30 upgrades/min exhausts 100% of global session capacity (server.mjs:77-84,143)",
    { timeout: 5000 },
    async (t) => {
      // Scale capacity=6 to prove there is zero per-IP concurrent session cap;
      // at default capacity=128, one IP fills all 128 paired 30-min sessions in 9 minutes.
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
        capacity: 6,
      });
      const base = {
        host: "mirrxor.com",
        origin: "https://mirrxor.com",
        "x-forwarded-proto": "https",
      };
      const attackerHeaders = { ...base, "fly-client-ip": "198.51.100.10" };
      const victimHeaders = { ...base, "fly-client-ip": "203.0.113.99" };

      // Single IP creates 6 paired sessions (12 upgrades <= 30/min limit).
      for (let i = 0; i < 6; i++) {
        await prod.pair(attackerHeaders, attackerHeaders);
      }

      // Victim on a completely different IP is globally denied service (4003).
      const victim = await prod.open(victimHeaders);
      sendJson(victim, { type: "create" });
      assert.equal(await closeCode(victim), 4003);
    },
  );

  test(
    "[DEFECT D3b] 4096-entry attempts cap enables global new-user lockout via IPv6 /64 rotation or spoofed Fly-Client-IP (server.mjs:72,81-84)",
    { timeout: 15000 },
    async (t) => {
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
      });
      const base = {
        host: "mirrxor.com",
        origin: "https://mirrxor.com",
        "x-forwarded-proto": "https",
      };

      // Send 4,096 distinct IPv6 addresses from a single /64 prefix.
      // Notice: even malformed upgrades (omitting Sec-WebSocket-Key) consume attempts slots!
      const batchSize = 64;
      for (let start = 1; start <= 4096; start += batchSize) {
        await Promise.all(
          Array.from({ length: Math.min(batchSize, 4097 - start) }, (_, j) => {
            const ip = `2001:db8:abcd:1234::${(start + j).toString(16)}`;
            return rawTcp(
              prod.port,
              `GET /relay HTTP/1.1\r\nHost: mirrxor.com\r\nOrigin: https://mirrxor.com\r\nX-Forwarded-Proto: https\r\nFly-Client-IP: ${ip}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n`,
            );
          }),
        );
      }

      // A completely unrelated legitimate new IP is now globally locked out for up to 60s!
      const victim = prod.socket({ ...base, "fly-client-ip": "203.0.113.42" });
      await once(victim, "error");
    },
  );

  test(
    "[DEFECT D4] production HTTP omits HSTS/Permissions-Policy/COOP/X-Frame-Options and unsolicited WS pong frames bypass rate() (server.mjs:43-59,111)",
    { timeout: 5000 },
    async (t) => {
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
      });
      const res = await rawHttp(prod.port, {
        path: "/",
        headers: { host: "mirrxor.com", "x-forwarded-proto": "https" },
      });
      assert.equal(res.status, 200);
      assert.equal(res.headers["strict-transport-security"], undefined);
      assert.equal(res.headers["permissions-policy"], undefined);
      assert.equal(res.headers["cross-origin-opener-policy"], undefined);
      assert.equal(res.headers["x-frame-options"], undefined);

      // Contrast: ping flood IS rate-limited (>12/s closes with 4003), whereas unsolicited pong flood is NOT.
      const local = await startRelay(t);
      const pingWs = await local.open();
      for (let i = 0; i < 15; i++) pingWs.ping();
      assert.equal(await closeCode(pingWs), 4003);

      const pongWs = await local.open();
      sendJson(pongWs, { type: "create" });
      await readJson(pongWs);
      for (let i = 0; i < 50; i++) pongWs.pong(Buffer.from("flood"));
      await new Promise((r) => setTimeout(r, 60));
      assert.equal(
        pongWs.readyState,
        WebSocket.OPEN,
        "Expected D4: 50 unsolicited pong frames did not trigger rate()",
      );
    },
  );

  test(
    "[DEFECT D5] Swift WebPairing enforces 5s negative clock-skew cliff on 120s QR codes & pair.js joinManual invokes onState synchronously before resolve",
    { timeout: 5000 },
    async (t) => {
      const swift = execFileSync(
        "git",
        ["show", "origin/qxlsz/web-watch:watch_reference/WebRelay.swift"],
        { cwd: webappDir, encoding: "utf8" },
      );
      // server.mjs issues expiresAt = now + 120_000 (2 * minute);
      // WebRelay.swift rejects expires.timeIntervalSince(now) > 125 -> only 5s negative skew margin!
      assert.match(swift, /expires\.timeIntervalSince\(now\) <= 125/);
      const serverSrc = readFileSync(
        fileURLToPath(new URL("../server.mjs", import.meta.url)),
        "utf8",
      );
      assert.match(serverSrc, /inviteMs = 2 \* minute/);

      // Demonstrate joinManual invokes onState("connected") synchronously before its promise resolves
      // (meaning manual.js:52 `pair.close()` runs with `pair === undefined` if clicked in that window).
      const { origin, create } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);
      const { token, expiresAt } = await create();
      const k = randomBytes(32).toString("base64url");
      let assigned = false;
      let assignedWhenConnectedFired = null;
      const p = pairMod.joinManual(`#v=1&t=${token}&k=${k}&e=${expiresAt}`, (s) => {
        if (s === "connected") assignedWhenConnectedFired = assigned;
      });
      const manual = await p;
      assigned = true;
      assert.equal(
        assignedWhenConnectedFired,
        false,
        "Expected D5: onState('connected') fired before joinManual promise assigned `pair`",
      );
      manual.close();
      await new Promise((r) => setTimeout(r, 20));
    },
  );
});
