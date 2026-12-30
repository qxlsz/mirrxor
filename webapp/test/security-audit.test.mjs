import test from "node:test";
import assert from "node:assert/strict";
import { createServer, request } from "node:http";
import { once } from "node:events";
import { randomBytes } from "node:crypto";
import { readFileSync, readdirSync } from "node:fs";
import { relay } from "../loopback.mjs";
import { memory, redis } from "../lib/store.mjs";
import handler from "../api/router.mjs";
import { shortcutMemory } from "../lib/shortcut.mjs";

const origin = "https://mirrxor.com";
const h = {
  host: "mirrxor.com",
  origin,
  "x-forwarded-proto": "https",
  "x-forwarded-for": "192.0.2.1",
  "content-type": "application/json",
};
const box = randomBytes(90).toString("base64");
const auth = (r) => ({
  "x-session-id": r.sessionId,
  authorization: "Bearer " + (r.viewerToken ?? r.senderToken),
});
async function listen(t, server) {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => {
    server.close();
    server.closeAllConnections();
  });
  return "http://127.0.0.1:" + server.address().port;
}
async function fixture(t, options = {}) {
  let time = 1700000000000;
  const db = memory(() => time);
  const commands = [];
  const mock = await listen(
    t,
    createServer(async (req, res) => {
      assert.equal(req.url, "/");
      assert.equal(req.method, "POST");
      assert.equal(req.headers.authorization, "Bearer database-secret");
      let raw = "";
      for await (const c of req) raw += c;
      commands.push(raw);
      const result = db(JSON.parse(raw));
      res.end(JSON.stringify({ result }));
    }),
  );
  const store = redis(
    {
      UPSTASH_REDIS_REST_URL: "https://mock.invalid",
      UPSTASH_REDIS_REST_TOKEN: "database-secret",
    },
    (url, init) => {
      assert.equal(url.origin, "https://mock.invalid");
      assert.equal(init.redirect, "error");
      return fetch(mock, init);
    },
  );
  const base = await listen(t, relay({ origin, store, ...options }));
  async function call(
    path,
    data = {},
    headers = {},
    method = ["poll", "healthz"].includes(path) ? "GET" : "POST",
  ) {
    const url = path.startsWith("/") ? path : "/api/" + path;
    const fields = { ...h, ...headers };
    for (const key in fields) if (fields[key] === undefined) delete fields[key];
    const req = request(base + url, { method, headers: fields });
    req.end(
      method === "GET"
        ? undefined
        : typeof data === "string"
          ? data
          : JSON.stringify(data),
    );
    const [res] = await once(req, "response");
    let raw = "";
    for await (const c of res) raw += c;
    return {
      code: res.statusCode,
      headers: res.headers,
      raw,
      data: raw.startsWith("{") ? JSON.parse(raw) : null,
    };
  }
  async function create(headers) {
    const r = await call("session", {}, headers);
    assert.equal(r.code, 200);
    return r.data;
  }
  async function join({ invite }) {
    const r = await call("join", { invite });
    assert.equal(r.code, 200);
    return r.data;
  }
  return { call, db, commands, advance: (ms) => (time += ms), create, join };
}

test("D1 exact invitation deadline rejects join even without timer delivery", async (t) => {
  const { create, call, advance, db } = await fixture(t);
  const { invite } = await create();
  advance(120000);
  assert.equal((await call("join", { invite })).code, 410);
  assert.equal(db.rooms.size, 0);
});
test("D1 sender absolute expiry cannot be extended by activity", async (t) => {
  const { create, call, join, advance } = await fixture(t, {
    sessionMs: 10000,
  });
  const viewer = await create();
  const sender = await join(viewer);
  advance(9999);
  assert.equal((await call("send", { seq: 1, box }, auth(sender))).code, 200);
  advance(1);
  assert.equal((await call("send", { seq: 2, box }, auth(sender))).code, 410);
  assert.equal((await call("poll", {}, auth(viewer))).data.status, "stopped");
});
for (const role of ["viewer", "sender"]) {
  test(
    role + " stop deletes all session state and prevents resurrection",
    async (t) => {
      const { create, call, join, db } = await fixture(t);
      const v = await create(),
        s = await join(v);
      assert.equal((await call("send", { seq: 1, box }, auth(s))).code, 200);
      assert.equal(
        (await call("stop", {}, auth(role === "viewer" ? v : s))).code,
        204,
      );
      assert.equal(db.rooms.size, 0);
      assert.deepEqual((await call("poll", {}, auth(v))).data, {
        status: "stopped",
        frames: [],
      });
      assert.equal((await call("join", { invite: v.invite })).code, 410);
      assert.equal((await call("send", { seq: 2, box }, auth(s))).code, 410);
    },
  );
  test(
    role + " silent disconnect expires even while peer keeps polling",
    async (t) => {
      const { create, call, join, advance } = await fixture(t);
      const v = await create(),
        s = await join(v);
      const peer = auth(role === "viewer" ? s : v);
      advance(20000);
      assert.equal((await call("poll", {}, peer)).data.status, "connected");
      advance(5000);
      assert.equal((await call("poll", {}, peer)).data.status, "stopped");
    },
  );
}
test("20 simultaneous claims yield one sender", async (t) => {
  const { create, call } = await fixture(t);
  const { invite } = await create();
  const results = await Promise.all(
    Array.from({ length: 20 }, () => call("join", { invite })),
  );
  assert.deepEqual(results.map((r) => r.code).sort(), [
    200,
    ...Array(19).fill(410),
  ]);
});
test("concurrent replay, gap, role and cross-room authorization", async (t) => {
  const { create, call, join } = await fixture(t);
  const v = await create(),
    s = await join(v),
    other = await join(await create());
  for (const headers of [
    auth(v),
    { ...auth(s), "x-session-id": other.sessionId },
    {},
  ])
    assert.equal((await call("send", { seq: 1, box }, headers)).code, 410);
  const send = (seq) => call("send", { seq, box }, auth(s));
  const results = await Promise.all([send(1), send(1)]);
  assert.deepEqual(results.map((r) => r.code).sort(), [200, 409]);
  assert.equal((await send(3)).code, 409);
  assert.equal(
    (await call("stop", {}, { ...auth(s), "x-session-id": other.sessionId }))
      .code,
    410,
  );
});
test("bounded ring, cursor and sender heartbeat isolation", async (t) => {
  const { create, call, join } = await fixture(t);
  const v = await create(),
    s = await join(v);
  for (let seq = 1; seq <= 19; seq++)
    assert.equal((await call("send", { seq, box }, auth(s))).code, 200);
  const poll = async (headers) =>
    (await call("poll", {}, headers)).data.frames.map((f) => f.seq);
  assert.deepEqual(
    await poll(auth(v)),
    Array.from({ length: 16 }, (_, i) => i + 4),
  );
  assert.deepEqual(await poll({ ...auth(v), "x-cursor": "17" }), [18, 19]);
  assert.deepEqual(await poll(auth(s)), []);
});
test("strict JSON, envelope shape, canonical base64 and size caps", async (t) => {
  const { create, call, join } = await fixture(t);
  const s = await join(await create());
  for (const data of [
    "{",
    " ".repeat(1024) + "{}",
    null,
    [],
    { box, seq: 1, bpm: 82 },
    ...["1", 0, -1, 1.2, 1e20].map((seq) => ({ seq, box })),
    ...[
      "a".repeat(36),
      "b".repeat(516),
      box + " ",
      '{"bpm":86}',
      box.slice(0, -1) + "_",
      42,
    ].map((box) => ({ seq: 1, box })),
  ])
    assert.equal((await call("send", data, auth(s))).code, 400);
  assert.equal(
    (
      await call(
        "send",
        { seq: 1, box },
        { ...auth(s), "content-type": "text/plain" },
      )
    ).code,
    400,
  );
});
test("D3 /64 network quota, mapped IPv4, untrusted hops and independent clients", async (t) => {
  const { create, call } = await fixture(t);
  for (let i = 1; i <= 4; i++)
    await create({
      "x-vercel-forwarded-for": "2001:db8::" + i,
      "x-forwarded-for": "192.0.2." + i,
    });
  assert.equal(
    (await call("session", {}, { "x-forwarded-for": "2001:0db8:0:0:ffff::1" }))
      .code,
    429,
  );
  for (let i = 1; i <= 4; i++)
    await create({ "x-forwarded-for": "198.51.100." + i + ", 192.0.2.1" });
  assert.equal(
    (await call("session", {}, { "x-forwarded-for": "::ffff:192.0.2.1" })).code,
    429,
  );
  await create({ "x-forwarded-for": "192.0.2.2" });
});
test("D3 rate window survives stop, expires, and does not lock out another address", async (t) => {
  const { create, call, advance } = await fixture(t);
  for (let i = 0; i < 30; i++) await call("stop", {}, auth(await create()));
  assert.equal((await call("session")).code, 429);
  await create({ "x-forwarded-for": "192.0.2.88" });
  advance(60000);
  await create();
});
test("global capacity recovered on expiry", async (t) => {
  const { create, call, advance } = await fixture(t, { capacity: 1 });
  await create();
  assert.equal((await call("session")).code, 429);
  advance(120000);
  await create();
});
test("D4 strict host, origin, TLS, methods, query and private files", async (t) => {
  const { call } = await fixture(t);
  for (const fields of [
    { host: "example.org" },
    { origin: undefined },
    { origin: "null" },
    { origin: origin + ".evil" },
    { "x-forwarded-proto": "http" },
    { "x-forwarded-for": "invalid" },
    { "sec-fetch-site": "cross-site" },
  ])
    assert.equal((await call("session", {}, fields)).code, 403);
  assert.equal((await call("session?test")).code, 400);
  for (const method of ["OPTIONS", "GET", "DELETE"])
    assert.equal((await call("session", {}, {}, method)).code, 405);
  for (const path of [
    "/loopback.mjs",
    "/lib/store.mjs",
    "/package.json",
    "/.env",
  ])
    assert.equal((await call(path, {}, {}, "GET")).code, 404);
});
test("D4 config structure, static and API headers, health and production dependencies", async (t) => {
  const { call } = await fixture(t);
  const config = JSON.parse(readFileSync("vercel.json"));
  assert.deepEqual(Object.keys(config).sort(), [
    "$schema",
    "buildCommand",
    "framework",
    "headers",
    "outputDirectory",
    "rewrites",
  ]);
  assert.equal(config.outputDirectory, "public");
  assert.equal(config.headers[0].source, "/(.*)");
  assert.deepEqual(
    Object.entries(JSON.parse(readFileSync("package-lock.json")).packages)
      .filter(([k, v]) => k && !v.dev)
      .map(([k]) => k),
    ["node_modules/qrcode-generator"],
  );
  for (const path of [
    "/",
    "/pair",
    "/qr.mjs",
    "/healthz",
    "healthz",
    "/dashboard.js",
  ]) {
    const { code, headers: h, data } = await call(path, {}, {}, "GET");
    assert.equal(code, 200);
    if (path.endsWith("healthz")) {
      assert.equal(data.ok, true);
      assert.equal(typeof data.relay_configured, "boolean");
    }
    assert.match(
      h["content-security-policy"],
      /connect-src 'self'; script-src 'self';.*frame-ancestors 'none'/,
    );
    assert.equal(h["strict-transport-security"], "max-age=31536000");
    assert.match(h["permissions-policy"], /camera=\(self\)/);
    for (const [key, value] of Object.entries({
      "cross-origin-opener-policy": "same-origin",
      "x-frame-options": "DENY",
      "x-content-type-options": "nosniff",
      "referrer-policy": "no-referrer",
      "cache-control": "no-store",
    }))
      assert.equal(h[key], value);
    assert.equal(h["access-control-allow-origin"], undefined);
  }
});
test("KV alias and no credential forwarding to insecure URLs", async () => {
  const env = {
    KV_REST_API_URL: "https://mock.invalid",
    KV_REST_API_TOKEN: "secret",
  };
  const run = redis(env, async (url, init) => {
    assert.equal(init.headers.Authorization, "Bearer secret");
    return Response.json({ result: 204 });
  });
  assert.equal(await run([]), 204);
  for (const url of [
    "http://example.org",
    "https://example.org/path",
    "https://example.org/?secret",
  ])
    assert.throws(() => redis({ ...env, KV_REST_API_URL: url }));
});
test("no token, key, plaintext or stack leaks to errors, Redis or health", async (t) => {
  const { call, create, join, commands } = await fixture(t);
  const failed = await fixture(t, {
    store: () => {
      throw Error("database-secret");
    },
  });
  const v = await create(),
    s = await join(v);
  await call("send", { seq: 1, box }, auth(s));
  const key = randomBytes(32).toString("base64url");
  const secrets = [
    key,
    v.invite,
    v.viewerToken,
    s.senderToken,
    "database-secret",
    '"bpm"',
    "timestampMs",
    "Error:",
  ];
  const bad = await call(
    "send",
    { bpm: 87, timestampMs: 1, key, ...v },
    auth(s),
  );
  const error = await failed.call("session");
  const health = await call("healthz");
  assert.equal(error.code, 503);
  assert.equal(bad.code, 400);
  for (const secret of secrets)
    assert.ok(!JSON.stringify([bad, error, health, commands]).includes(secret));
});
test("isolated server process emits zero stdout and stderr during sharing and invalid requests", async (t) => {
  let origin,
    finish,
    output = "";
  if (process.execArgv.includes("--single-threaded")) {
    origin = await listen(t, relay());
    for (const stream of [process.stdout, process.stderr])
      t.mock.method(stream, "write", (chunk) => {
        output += chunk;
        return true;
      });
    finish = () => t.mock.restoreAll();
  } else {
    const { spawn } = await import("node:child_process");
    const child = spawn(
      process.execPath,
      [
        "--input-type=module",
        "-e",
        `
    import {relay} from './loopback.mjs';
    const app=relay().listen(0,'127.0.0.1',()=>process.send(app.address().port));
    process.on('message',()=>{app.close();app.closeAllConnections();process.disconnect()});
  `,
      ],
      { stdio: ["ignore", "pipe", "pipe", "ipc"] },
    );
    t.after(() => {
      if (child.exitCode === null) child.kill();
    });
    for (const stream of [child.stdout, child.stderr])
      stream.on("data", (chunk) => (output += chunk));
    const [port] = await once(child, "message");
    origin = "http://127.0.0.1:" + port;
    finish = async () => {
      child.send("end");
      assert.deepEqual(await once(child, "close"), [0, null]);
    };
  }
  const post = async (path, data, headers = {}) =>
    fetch(origin + "/api/" + path, {
      method: "POST",
      headers: { origin, "content-type": "application/json", ...headers },
      body: JSON.stringify(data),
    });
  const v = await (await post("session", {})).json();
  const s = await (await post("join", { invite: v.invite })).json();
  assert.equal((await post("send", { seq: 1, box }, auth(s))).status, 200);
  assert.equal((await post("send", { bpm: 77, ...v }, auth(s))).status, 400);
  assert.equal((await post("stop", {}, auth(v))).status, 204);
  await finish();
  assert.equal(output, "");
});

test("the single Vercel function handles platform-parsed relay requests using shared REST state", async (t) => {
  const db = memory();
  const env = {
    PUBLIC_ORIGIN: origin,
    UPSTASH_REDIS_REST_URL: "https://mock.invalid",
    UPSTASH_REDIS_REST_TOKEN: "database-secret",
  };
  for (const [name, value] of Object.entries(env)) {
    const previous = process.env[name];
    process.env[name] = value;
    t.after(() => {
      if (previous === undefined) delete process.env[name];
      else process.env[name] = previous;
    });
  }
  const transfers = shortcutMemory();
  const commands = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url.origin, env.UPSTASH_REDIS_REST_URL);
    const command = JSON.parse(init.body);
    if (command[3].startsWith("mx:sc:")) {
      commands.push(init.body);
      return Response.json({ result: transfers(command) });
    }
    return Response.json({ result: db(command) });
  });
  async function invoke(op, body, role, expected = 200) {
    const req = {
      method: body === undefined ? "GET" : "POST",
      headers: { ...h, ...(role ? auth(role) : {}) },
      url: op.startsWith("/") ? op : "/api/" + op,
      body,
    };
    let status, response;
    await handler(req, {
      setHeader() {},
      writeHead(code) {
        status = code;
      },
      end(data) {
        response = data && JSON.parse(data);
      },
    });
    assert.equal(status, expected);
    return response;
  }
  assert.deepEqual(await invoke("healthz"), {
    ok: true,
    relay_configured: true,
  });
  assert.deepEqual(await invoke("/healthz"), {
    ok: true,
    relay_configured: true,
  });
  await invoke("healthz?unexpected=1", undefined, undefined, 400);
  assert.equal((await invoke("mac-release")).app, "MirrXor");
  const { pushUrl, sessionId, readToken } = await invoke("shortcut/session", {});
  const push = new URL(pushUrl);
  assert.equal(push.origin, origin);
  const now = Date.now();
  const sample = [now, now, 77, "Apple Watch"];
  assert.equal((await invoke(push.pathname + push.search, [sample])).accepted, 1);
  const query = new URLSearchParams({ sessionId, readToken });
  assert.deepEqual((await invoke("shortcut/poll?" + query)).samples, [sample]);
  assert.equal(commands.length, 3);
  for (const command of commands) {
    assert.ok(!command.includes(readToken));
    assert.ok(!command.includes(push.searchParams.get("token")));
  }
  const alias = await invoke("create", {});
  await invoke("stop", {}, alias, 204);
  const v = await invoke("session", {});
  const s = await invoke("join", { invite: v.invite });
  await invoke("send", { seq: 1, box }, s);
  assert.equal((await invoke("poll", undefined, v)).frames[0].box, box);
  await invoke("stop", {}, s, 204);
  assert.equal(db.rooms.size, 0);
});

test("Mac release manifest is public, uncached and preserves the exact installer digest", async (t) => {
  const { call } = await fixture(t);
  const release = {
    version: "0.4.2",
    url: "https://example.test/MirrXor-arm64.dmg",
    sha256: "A1be".repeat(16),
    notes: "MirrXor for Mac",
  };
  for (const field of Object.keys(release)) {
    const key = "PUBLIC_MAC_DMG_" + field.toUpperCase();
    const original = process.env[key];
    t.after(() => {
      if (original === undefined) delete process.env[key];
      else process.env[key] = original;
    });
    delete process.env[key];
  }
  const get = () => call("/api/mac-release", {}, {}, "GET");
  const response = await get();
  assert.equal(response.code, 200);
  assert.equal(response.headers["cache-control"], "no-store");
  assert.equal(response.headers["content-type"], "application/json");
  assert.deepEqual(response.data, {
    ok: true,
    app: "MirrXor",
    version: "0.4.1",
    url: null,
    sha256: null,
    notes: "MirrXor for Apple Silicon (experimental local POS)",
  });
  for (const [field, value] of Object.entries(release))
    process.env["PUBLIC_MAC_DMG_" + field.toUpperCase()] = value;
  assert.deepEqual((await get()).data, {
    ok: true,
    app: "MirrXor",
    ...release,
  });
  assert.equal((await call("/api/mac-release")).code, 405);
});

test("one Vercel entrypoint dispatches every public route and rejects unknown paths", async (t) => {
  const config = JSON.parse(readFileSync("vercel.json"));
  assert.equal(config.framework, null);
  assert.deepEqual(readdirSync("api", { recursive: true }), ["router.mjs"]);
  assert.deepEqual(config.rewrites, [
    { source: "/pair", destination: "/pair.html" },
    { source: "/privacy", destination: "/privacy.html" },
    { source: "/healthz", destination: "/api/router" },
    { source: "/api/(.*)", destination: "/api/router" },
  ]);
  const previous = process.env.PUBLIC_ORIGIN;
  process.env.PUBLIC_ORIGIN = origin;
  t.after(() => {
    if (previous === undefined) delete process.env.PUBLIC_ORIGIN;
    else process.env.PUBLIC_ORIGIN = previous;
  });
  const get = [
    "/healthz",
    "/api/healthz",
    "/api/poll",
    "/api/mac-release",
    "/api/oura/auth",
    "/api/oura/callback",
    "/api/auth/google/login",
    "/api/auth/google/callback",
    "/api/auth/google/me",
    "/api/feedback/history",
    "/api/feedback/guidance",
  ];
  const post = [
    "/api/session",
    "/api/create",
    "/api/join",
    "/api/send",
    "/api/stop",
    "/api/oura/disconnect",
    "/api/oura/heartrate",
    "/api/auth/google/logout",
    "/api/auth/google/consent",
    "/api/auth/google/ingest-token",
    "/api/feedback/consent",
    "/api/feedback/report",
    "/api/feedback/submit",
  ];
  async function status(url, method) {
    let code;
    await handler(
      { url, method, headers: h },
      {
        setHeader() {},
        writeHead(value) {
          code = value;
          return this;
        },
        end() {},
      },
    );
    return code;
  }
  for (const path of get) assert.equal(await status(path, "POST"), 405, path);
  for (const path of post) assert.equal(await status(path, "GET"), 405, path);
  for (const path of [
    "/api/router",
    "/api/unknown",
    "/api/../lib/store.mjs",
    "/api/feedback/report/extra",
  ])
    assert.equal(await status(path, "GET"), 404, path);
});

test("Vercel static root and browser module stay separate from API code", async (t) => {
  assert.ok(!readdirSync("public").includes("app.js"));
  const { call } = await fixture(t);
  const root = await call("/", {}, {}, "GET");
  assert.match(root.headers["content-type"], /^text\/html/);
  assert.match(root.raw, /type="module" src="dashboard.js"/);
  const script = await call("/dashboard.js", {}, {}, "GET");
  assert.match(script.headers["content-type"], /javascript/);
  assert.equal(script.raw, readFileSync("public/dashboard.js", "utf8"));
});

test("health routes stay live with absent, incomplete or malformed Redis configuration", async (t) => {
  const vars = [
    "UPSTASH_REDIS_REST_URL",
    "UPSTASH_REDIS_REST_TOKEN",
    "KV_REST_API_URL",
    "KV_REST_API_TOKEN",
  ];
  for (const name of vars) {
    const saved = process.env[name];
    delete process.env[name];
    t.after(() => {
      if (saved === undefined) delete process.env[name];
      else process.env[name] = saved;
    });
  }
  const { call, commands } = await fixture(t);
  const check = async (configured) => {
    for (const path of ["/healthz", "/api/healthz"]) {
      const result = await call(path, {}, {}, "GET");
      assert.equal(result.code, 200);
      assert.deepEqual(result.data, { ok: true, relay_configured: configured });
    }
  };
  await check(false);
  process.env.KV_REST_API_TOKEN = "secret";
  await check(false);
  process.env.KV_REST_API_URL = "bad URL";
  await check(false);
  process.env.KV_REST_API_URL = "https://mock.invalid";
  await check(true);
  assert.equal(commands.length, 0);
});

test("a fresh deployment exposes only liveness before PUBLIC_ORIGIN is set", async (t) => {
  const { call } = await fixture(t, { origin: "" });
  const probe = await call("healthz", {}, { origin: undefined });
  assert.equal(probe.code, 200);
  assert.deepEqual(probe.data, { ok: true, relay_configured: false });
  assert.equal((await call("session")).code, 403);
});
