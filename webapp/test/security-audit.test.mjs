// Independent offline security, privacy & pairing-protocol audit & hardening regression suite
// Baseline audited: origin/qxlsz/web-dashboard (833cd33) + read-only cross-check of origin/qxlsz/web-watch (226a1b3)
// Hardening branch: qxlsz/sprint-web-relay-hardening (D1-D4 + D5 JS half fixed and verified)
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
// PART B: HARDENED SECURITY ASSERTIONS (D1-D5 POST-FIX REGRESSION SUITE)
// All 7 originally reproduced defects from 833cd33 are flipped into strict
// passing security assertions verifying the hardening fixes, plus edge cases.
// ============================================================================

describe("Hardened Security Regressions (D1-D5 Fixes)", () => {
  test(
    "[FIXED D1] invite-expiry and active-expiry boundary joins/frames close BOTH viewer and sender with 4001 (no zombie sockets)",
    { timeout: 5000 },
    async (t) => {
      // 1. Invite-expiry boundary: clock crosses expiresAt before setTimeout fires.
      {
        const { create, open } = await startRelay(t, { inviteMs: 60_000 });
        const { viewer, token, expiresAt } = await create();
        const sender = await open();
        const viewerClosed = closeCode(viewer);
        const senderClosed = closeCode(sender);

        const realNow = Date.now;
        Date.now = () => expiresAt + 5;
        try {
          sendJson(sender, { type: "join", token });
          assert.equal(await viewerClosed, 4001);
          assert.equal(await senderClosed, 4001);
        } finally {
          Date.now = realNow;
        }
        assert.equal(sender.readyState, WebSocket.CLOSED);
        assert.equal(viewer.readyState, WebSocket.CLOSED);
      }

      // 2. Active-session expiry boundary: clock crosses session expiresAt before timer fires.
      {
        const { pair } = await startRelay(t, { sessionMs: 60_000 });
        const { viewer, sender, expiresAt } = await pair();
        const viewerClosed = closeCode(viewer);
        const senderClosed = closeCode(sender);

        const realNow = Date.now;
        Date.now = () => expiresAt + 5;
        try {
          sendJson(sender, {
            type: "reading",
            seq: 1,
            box: randomBytes(96).toString("base64"),
          });
          assert.equal(await viewerClosed, 4001);
          assert.equal(await senderClosed, 4001);
        } finally {
          Date.now = realNow;
        }
      }
    },
  );

  test(
    "[FIXED D2a] small positive clock skew displays live readings cleanly, far-future readings never resurrect, and stale/disconnect readings clear",
    { timeout: 5000 },
    async (t) => {
      const { origin, open } = await startRelay(t);

      // Build minimal DOM harness to run the actual webapp/public/app.js.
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
      let tickFn = null;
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
          if (ms === 500) tickFn = fn;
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
      const realNow = Date.now;
      t.after(() => {
        Date.now = realNow;
        for (const h of timers) clearInterval(h);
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

      // 1. Far-future reading (+30s) is rejected from live display and NEVER resurrects later.
      const baseTime = realNow();
      sendJson(sender, {
        type: "reading",
        seq: 1,
        box: sealReading(rawKey, token, 1, {
          bpm: 111,
          timestampMs: baseTime + 30_000,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(ids.get("bpm").textContent, "—");
      assert.equal(ids.get("export").disabled, true, "Far-future reading must not pollute history");

      // Advance clock by +30s and tick: the dropped +30s reading must NEVER materialize!
      Date.now = () => baseTime + 30_000;
      tickFn();
      assert.equal(ids.get("bpm").textContent, "—", "Far-future reading must never resurrect");
      Date.now = realNow;

      // 2. Small positive skew (+600ms) displays immediately with clamped "0s ago" (never "-1s ago").
      const now2 = realNow();
      sendJson(sender, {
        type: "reading",
        seq: 2,
        box: sealReading(rawKey, token, 2, {
          bpm: 84,
          timestampMs: now2 + 600,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(ids.get("export").disabled, false);
      assert.equal(String(ids.get("bpm").textContent), "84");
      assert.equal(ids.get("watchTime").textContent, "Provisional · 0s ago");

      // 3. Larger tolerated skew (+4000ms) displays immediately AND expires strictly at 10s wall time.
      const now3 = realNow();
      sendJson(sender, {
        type: "reading",
        seq: 3,
        box: sealReading(rawKey, token, 3, {
          bpm: 88,
          timestampMs: now3 + 4000,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(String(ids.get("bpm").textContent), "88");
      assert.equal(ids.get("watchTime").textContent, "Provisional · 0s ago");

      // At +10.5s wall time (even though timestampMs age is only 6.5s), receivedAt guard expires it!
      Date.now = () => now3 + 10_500;
      tickFn();
      assert.equal(ids.get("bpm").textContent, "—");
      assert.equal(ids.get("watchTime").textContent, "No fresh reading");
      Date.now = realNow;

      // Restore a live reading after expiry and confirm disconnect immediately clears stale reading.
      sendJson(sender, {
        type: "reading",
        seq: 4,
        box: sealReading(rawKey, token, 4, {
          bpm: 76,
          timestampMs: now3 + 4500,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(String(ids.get("bpm").textContent), "76");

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
    "[FIXED D2b] stale sample crossing 60s skew+transit boundary is dropped without tearing down session, while invalid/tampered frames remain fatal",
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
      // FIXED: stale reading is dropped without tearing down the authenticated session!
      sendJson(sender, {
        type: "reading",
        seq: 2,
        box: sealReading(rawKey, token, 2, {
          bpm: 73,
          timestampMs: Date.now() - 61_000,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(readings.length, 1, "Stale reading must be dropped");
      assert.equal(sender.readyState, WebSocket.OPEN, "Session must stay open after stale sample");
      assert.equal(states.at(-1), "connected");

      // Third reading (fresh, seq: 3) is received cleanly with sequence continuity intact.
      sendJson(sender, {
        type: "reading",
        seq: 3,
        box: sealReading(rawKey, token, 3, {
          bpm: 74,
          timestampMs: Date.now() - 1000,
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 40));
      assert.equal(readings.length, 2);
      assert.equal(readings[1].bpm, 74);

      // Fourth reading with invalid schema (bpm out of range) MUST still terminate the session!
      const senderClosed = closeCode(sender);
      sendJson(sender, {
        type: "reading",
        seq: 4,
        box: sealReading(rawKey, token, 4, {
          bpm: 999,
          timestampMs: Date.now(),
          source: "watch",
        }),
      });
      await senderClosed;
      assert.equal(states.at(-1), "error");
    },
  );

  test(
    "[FIXED D3a] per-IP and per-IPv6-/64 session & socket quotas prevent single-origin global capacity exhaustion",
    { timeout: 5000 },
    async (t) => {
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

      // Single IPv4 attacker can create at most 4 sessions; 5th is rejected with 4003.
      const attackerSessions = [];
      for (let i = 0; i < 4; i++) {
        attackerSessions.push(await prod.pair(attackerHeaders, attackerHeaders));
      }
      const fifth = await prod.open(attackerHeaders);
      sendJson(fifth, { type: "create" });
      assert.equal(await closeCode(fifth), 4003);

      // Victim on a different IP STILL succeeds in creating and pairing a session!
      const victimPair = await prod.pair(victimHeaders, victimHeaders);
      const frame = {
        type: "reading",
        seq: 1,
        box: randomBytes(96).toString("base64"),
      };
      sendJson(victimPair.sender, frame);
      assert.deepEqual(await readJson(victimPair.viewer), frame);

      // Closing attacker sessions cleanly releases per-IP quota.
      for (const s of attackerSessions) {
        const closed = closeCode(s.sender);
        s.viewer.close(1000);
        await closed;
      }
      victimPair.viewer.close(1000);
      await closeCode(victimPair.sender);

      // Same per-IP quota applies across distinct addresses within a single IPv6 /64 prefix!
      for (let i = 1; i <= 4; i++) {
        const h = { ...base, "fly-client-ip": `2001:db8:abcd:1234::${i}` };
        await prod.create(h);
      }
      const fifthV6 = await prod.open({
        ...base,
        "fly-client-ip": "2001:db8:abcd:1234::9999",
      });
      sendJson(fifthV6, { type: "create" });
      assert.equal(await closeCode(fifthV6), 4003);

      // Victim still succeeds even with IPv6 /64 attacker holding 4 waiting rooms.
      const victimAfterV6 = await prod.create(victimHeaders);
      assert.equal(victimAfterV6.token.length, 43);

      // Per-IP concurrent socket cap (maxSocketsPerIp) blocks idle socket hoarding without affecting other IPs.
      const socketProd = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
        maxSocketsPerIp: 4,
      });
      const hoarder = { ...base, "fly-client-ip": "198.51.100.55" };
      const held = [];
      for (let i = 0; i < 4; i++) held.push(await socketProd.open(hoarder));
      const fifthSock = socketProd.socket(hoarder);
      await once(fifthSock, "error");
      const otherIp = await socketProd.open(victimHeaders);
      otherIp.close();
      for (const ws of held) ws.close();
    },
  );

  test(
    "[FIXED D3b] IPv6 /64 normalization, pre-count upgrade validation, bounded LRU attempts, and trustFlyProxy=false defeat 4096-IP lockout",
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

      // 1. 4,096 malformed upgrades (missing Sec-WebSocket-Key) from an IPv6 /64 return 400
      //    and do NOT pollute attempts or lock out legitimate users.
      const batchSize = 64;
      for (let start = 1; start <= 4096; start += batchSize) {
        const replies = await Promise.all(
          Array.from({ length: Math.min(batchSize, 4097 - start) }, (_, j) => {
            const ip = `2001:db8:abcd:1234::${(start + j).toString(16)}`;
            return rawTcp(
              prod.port,
              `GET /relay HTTP/1.1\r\nHost: mirrxor.com\r\nOrigin: https://mirrxor.com\r\nX-Forwarded-Proto: https\r\nFly-Client-IP: ${ip}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n`,
            );
          }),
        );
        assert.ok(replies.every((r) => r.startsWith("HTTP/1.1 400 ")));
      }
      const victim1 = await prod.open({ ...base, "fly-client-ip": "203.0.113.42" });
      victim1.close();
      await once(victim1, "close");

      // 2. Valid WS upgrades rotating across a single IPv6 /64 share ONE 30/min bucket.
      for (let i = 1; i <= 30; i++) {
        const ws = await prod.open({
          ...base,
          "fly-client-ip": `2001:db8:abcd:5678::${i.toString(16)}`,
        });
        ws.close();
        await once(ws, "close");
      }
      const blockedV6 = prod.socket({
        ...base,
        "fly-client-ip": "2001:db8:abcd:5678::ffff",
      });
      await once(blockedV6, "error");

      // 2b. IPv4-mapped IPv6 addresses collapse to the same IPv4 bucket.
      for (let i = 0; i < 15; i++) {
        const ws = await prod.open({ ...base, "fly-client-ip": "198.51.100.77" });
        ws.close();
        await once(ws, "close");
      }
      for (let i = 0; i < 15; i++) {
        const ws = await prod.open({
          ...base,
          "fly-client-ip": "::ffff:198.51.100.77",
        });
        ws.close();
        await once(ws, "close");
      }
      const blockedMapped = prod.socket({
        ...base,
        "fly-client-ip": "::ffff:c633:644d",
      });
      await once(blockedMapped, "error");

      // 3. Even 4,100 genuinely distinct IPv4 addresses (valid WS upgrades) evict via LRU
      //    instead of locking out a brand-new legitimate user IP!
      const wsKey = randomBytes(16).toString("base64");
      const fastUpgrade = (ip) =>
        new Promise((resolve, reject) => {
          const sock = net.connect(prod.port, "127.0.0.1", () => {
            sock.write(
              `GET /relay HTTP/1.1\r\nHost: mirrxor.com\r\nOrigin: https://mirrxor.com\r\nX-Forwarded-Proto: https\r\nFly-Client-IP: ${ip}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: ${wsKey}\r\n\r\n`,
            );
          });
          let head = "";
          sock.on("data", (chunk) => {
            head += chunk.toString("utf8");
            if (head.includes("\r\n\r\n")) {
              sock.destroy();
              resolve(head);
            }
          });
          sock.on("close", () => resolve(head));
          sock.on("error", (err) => {
            if (err.code === "ECONNRESET" || err.code === "EPIPE") resolve(head);
            else reject(err);
          });
        });
      const upgradeBatch = 32;
      for (let i = 0; i < 4100; i += upgradeBatch) {
        const replies = await Promise.all(
          Array.from({ length: Math.min(upgradeBatch, 4100 - i) }, (_, j) => {
            const n = i + j;
            return fastUpgrade(`198.18.${(n >> 8) & 255}.${n & 255}`);
          }),
        );
        assert.ok(replies.every((r) => r.startsWith("HTTP/1.1 101 ")));
      }
      // Wait briefly for server close handlers to release sockets before victim connects.
      await new Promise((r) => setTimeout(r, 30));
      const victim2 = await prod.open({ ...base, "fly-client-ip": "203.0.113.99" });
      sendJson(victim2, { type: "create" });
      const waiting = await readJson(victim2);
      assert.equal(waiting.type, "waiting");
      victim2.close();

      // 4. With trustFlyProxy: false, spoofed Fly-Client-IP headers are ignored completely;
      //    all upgrades charge the real socket.remoteAddress and throttle at 31.
      const noProxy = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
        trustFlyProxy: false,
      });
      for (let i = 1; i <= 30; i++) {
        const ws = await noProxy.open({
          ...base,
          "fly-client-ip": `198.51.100.${i}`,
        });
        ws.close();
        await once(ws, "close");
      }
      const spoofed31 = noProxy.socket({
        ...base,
        "fly-client-ip": "203.0.113.200",
      });
      await once(spoofed31, "error");
    },
  );

  test(
    "[FIXED D4] production HTTP emits HSTS/Permissions-Policy/COOP/X-Frame-Options, tightens HTTP timeouts, and WS pong flood triggers rate()",
    { timeout: 5000 },
    async (t) => {
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
      });
      assert.ok(prod.server.headersTimeout <= 10_000);
      assert.ok(prod.server.requestTimeout <= 15_000);
      assert.ok(prod.server.maxConnections <= 512);

      const rootRes = await rawHttp(prod.port, {
        path: "/",
        headers: { host: "mirrxor.com", "x-forwarded-proto": "https" },
      });
      assert.equal(rootRes.status, 200);
      assert.equal(rootRes.headers["strict-transport-security"], "max-age=31536000");
      assert.equal(
        rootRes.headers["permissions-policy"],
        "camera=(self), microphone=(), geolocation=()",
      );
      assert.equal(rootRes.headers["cross-origin-opener-policy"], "same-origin");
      assert.equal(rootRes.headers["x-frame-options"], "DENY");

      // /pair disables even same-origin camera permission.
      const pairRes = await rawHttp(prod.port, {
        path: "/pair",
        headers: { host: "mirrxor.com", "x-forwarded-proto": "https" },
      });
      assert.equal(pairRes.status, 200);
      assert.equal(pairRes.headers["strict-transport-security"], "max-age=31536000");
      assert.equal(
        pairRes.headers["permissions-policy"],
        "camera=(), microphone=(), geolocation=()",
      );
      assert.equal(pairRes.headers["cross-origin-opener-policy"], "same-origin");
      assert.equal(pairRes.headers["x-frame-options"], "DENY");

      // Local dev loopback omits HSTS so HTTP localhost is never pinned, while keeping COOP/XFO/PP.
      const local = await startRelay(t);
      const devRes = await rawHttp(local.port, { path: "/" });
      assert.equal(devRes.status, 200);
      assert.equal(devRes.headers["strict-transport-security"], undefined);
      assert.equal(devRes.headers["x-frame-options"], "DENY");
      assert.equal(devRes.headers["cross-origin-opener-policy"], "same-origin");

      // Unsolicited WS pong flood (>12/s) now closes socket with 4003 (and revokes paired peer).
      const { viewer, sender } = await local.pair();
      const viewerClosed = closeCode(viewer);
      const senderClosed = closeCode(sender);
      for (let i = 0; i < 20; i++) sender.pong(Buffer.from("flood"));
      assert.equal(await senderClosed, 4003);
      assert.equal(await viewerClosed, 4003);

      // Single normal pong frame stays open.
      const healthy = await local.open();
      sendJson(healthy, { type: "create" });
      await readJson(healthy);
      healthy.pong(Buffer.from("ok"));
      await new Promise((r) => setTimeout(r, 30));
      assert.equal(healthy.readyState, WebSocket.OPEN);
      healthy.close();
    },
  );

  test(
    "[FIXED D5-JS] joinManual resolves before onState('connected'), rejects non-canonical base64url, manual.js guards pair?.close(), and Swift WebRelay.swift:36 follow-up documented",
    { timeout: 5000 },
    async (t) => {
      // 1. joinManual assigns returned handle BEFORE onState("connected") fires.
      const { origin, create } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);
      const { token, expiresAt } = await create();
      const k = randomBytes(32).toString("base64url");
      let assigned = false;
      let assignedWhenConnectedFired = null;
      const connectedFired = Promise.withResolvers();
      const p = pairMod.joinManual(`#v=1&t=${token}&k=${k}&e=${expiresAt}`, (s) => {
        if (s === "connected") {
          assignedWhenConnectedFired = assigned;
          connectedFired.resolve();
        }
      });
      const manual = await p;
      assigned = true;
      await connectedFired.promise;
      assert.equal(
        assignedWhenConnectedFired,
        true,
        "onState('connected') must fire strictly after joinManual resolves and assigns `pair`",
      );
      manual.close();
      await new Promise((r) => setTimeout(r, 20));

      // 2. Non-canonical trailing base64url bits in k or t are rejected (matching WebRelay.swift:48).
      const zeroKeyCanonical = Buffer.alloc(32).toString("base64url"); // ends in 'A'
      const nonCanonicalKey = zeroKeyCanonical.slice(0, -1) + "B"; // non-zero unused 2 LSBs
      await assert.rejects(
        pairMod.joinManual(
          `#v=1&t=${token}&k=${nonCanonicalKey}&e=${expiresAt}`,
          () => {},
        ),
        /Invalid or expired code/,
      );

      // 3. manual.js guards #stop click safely before `pair` is assigned (no TypeError).
      const els = new Map();
      const makeEl = (sel) => {
        const el = {
          hidden: false,
          disabled: true,
          value: "",
          valueAsNumber: NaN,
          textContent: "",
        };
        els.set(sel, el);
        return el;
      };
      for (const sel of ["[role=status]", "form", "#join", "#bpm", "#send", "#stop"]) {
        makeEl(sel);
      }
      const prevHist = Object.getOwnPropertyDescriptor(globalThis, "history");
      const prevDoc = Object.getOwnPropertyDescriptor(globalThis, "document");
      Object.defineProperty(globalThis, "location", {
        value: { origin, hash: "" },
        configurable: true,
      });
      Object.defineProperty(globalThis, "history", {
        value: { replaceState() {} },
        configurable: true,
      });
      Object.defineProperty(globalThis, "document", {
        value: { querySelector: (sel) => els.get(sel) },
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
          Buffer.from(
            manualSource.replace("./pair.js", pairUrl) + "\n// d5-guard-check",
          ).toString("base64"),
      );
      assert.doesNotThrow(() => els.get("#stop").onclick());

      // 4. Read-only Swift client cross-check: confirm exact remaining 1-line follow-up target on qxlsz/web-watch.
      const swift = execFileSync(
        "git",
        ["show", "origin/qxlsz/web-watch:watch_reference/WebRelay.swift"],
        { cwd: webappDir, encoding: "utf8" },
      );
      assert.match(swift, /expires\.timeIntervalSince\(now\) <= 125/);
    },
  );

  test(
    "[REGRESSION] per-IP session quota is cleanly reclaimed after invite and active expiry (zero quota leak)",
    { timeout: 5000 },
    async (t) => {
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
        inviteMs: 80,
        sessionMs: 80,
        maxSessionsPerIp: 2,
      });
      const h = {
        host: "mirrxor.com",
        origin: "https://mirrxor.com",
        "x-forwarded-proto": "https",
        "fly-client-ip": "198.51.100.88",
      };
      // Fill per-IP quota (2 unclaimed invites) and let both expire with 4001.
      const a = await prod.create(h);
      const b = await prod.create(h);
      const c = await prod.open(h);
      sendJson(c, { type: "create" });
      assert.equal(await closeCode(c), 4003);
      assert.deepEqual(
        await Promise.all([closeCode(a.viewer), closeCode(b.viewer)]),
        [4001, 4001],
      );
      // After expiry, quota is reclaimed: same IP can pair 2 new active sessions and let them expire.
      const p1 = await prod.pair(h, h);
      const p2 = await prod.pair(h, h);
      assert.deepEqual(
        await Promise.all([
          closeCode(p1.viewer),
          closeCode(p1.sender),
          closeCode(p2.viewer),
          closeCode(p2.sender),
        ]),
        [4001, 4001, 4001, 4001],
      );
      const fresh = await prod.create(h);
      assert.equal(fresh.token.length, 43);
      fresh.viewer.close();
    },
  );

  test(
    "[REGRESSION] joinManual synchronous close suppresses late connected state; +65s future sample dropped without session teardown",
    { timeout: 5000 },
    async (t) => {
      const { origin, create, open } = await startRelay(t);
      installBrowserGlobals(t, origin);
      const pairMod = await loadBrowserPair(origin);

      // 1. Closing manual handle immediately after await must NOT fire "connected" after "closed".
      const { token: tok1, expiresAt: exp1 } = await create();
      const k1 = randomBytes(32).toString("base64url");
      const manualStates = [];
      const manual = await pairMod.joinManual(
        `#v=1&t=${tok1}&k=${k1}&e=${exp1}`,
        (s) => manualStates.push(s),
      );
      manual.close();
      await new Promise((r) => setTimeout(r, 30));
      assert.deepEqual(manualStates, ["closed"]);

      // 2. +65s future reading is dropped as stale without killing the session; next reading succeeds.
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

      sendJson(sender, {
        type: "reading",
        seq: 1,
        box: sealReading(rawKey, token, 1, {
          bpm: 80,
          timestampMs: Date.now() + 65_000,
          source: "watch",
        }),
      });
      sendJson(sender, {
        type: "reading",
        seq: 2,
        box: sealReading(rawKey, token, 2, {
          bpm: 71,
          timestampMs: Date.now(),
          source: "watch",
        }),
      });
      await new Promise((r) => setTimeout(r, 50));
      assert.equal(readings.length, 1);
      assert.equal(readings[0].bpm, 71);
      assert.equal(states.at(-1), "connected");
      viewer.close();
      await once(sender, "close");
    },
  );

  test(
    "[REGRESSION] HEAD requests and /pair.html preserve all production hardening headers and camera=()",
    { timeout: 5000 },
    async (t) => {
      const prod = await startRelay(t, {
        production: true,
        origin: "https://mirrxor.com",
      });
      const headers = { host: "mirrxor.com", "x-forwarded-proto": "https" };
      for (const path of ["/pair", "/pair.html", "/pair?ignored=1"]) {
        const res = await rawHttp(prod.port, { method: "HEAD", path, headers });
        assert.equal(res.status, 200, path);
        assert.equal(res.headers["strict-transport-security"], "max-age=31536000");
        assert.equal(
          res.headers["permissions-policy"],
          "camera=(), microphone=(), geolocation=()",
        );
        assert.equal(res.headers["cross-origin-opener-policy"], "same-origin");
        assert.equal(res.headers["x-frame-options"], "DENY");
        assert.equal(res.headers["cache-control"], "no-store");
      }
    },
  );
});
