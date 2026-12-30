/**
 * Attack tests for tools/studio_ingest at c420fb3.
 * Plan: SECURITY_AUDIT_PLAN.md. Results: SECURITY_AUDIT_REPORT.md.
 *
 * Run from the repository root, one process and one thread, no packages needed:
 *
 *   UV_THREADPOOL_SIZE=1 node --single-threaded --test --test-isolation=none --test-concurrency=1 \
 *     tools/studio_ingest/test_studio_ingest_security_audit.mjs
 *
 * By default, the test of a finding passes while the defect shows up as the report describes it.
 * With STUDIO_INGEST_AUDIT_GATE=1 the same test demands the safe behaviour. An open High or Medium
 * finding then fails the run, an open Low one is only printed. That is the gate for a fix.
 *
 * STUDIO_INGEST_AUDIT_TARGET=<folder> tests another copy. It needs ../../webapp/lib beside it.
 * STUDIO_INGEST_AUDIT_IMAGES=1 adds the rows that need a real disk image (macOS, about 10 s).
 */

import assert from "node:assert/strict";
import cp from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import { request } from "node:http";
import { syncBuiltinESMExports } from "node:module";
import net from "node:net";
import { tmpdir, uptime } from "node:os";
import { dirname, join, resolve } from "node:path";
import test, { after, afterEach } from "node:test";
import { setTimeout as pause } from "node:timers/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import v8 from "node:v8";
import vm from "node:vm";
import { createDeflateRaw } from "node:zlib";

const TARGET = resolve(process.env.STUDIO_INGEST_AUDIT_TARGET || dirname(fileURLToPath(import.meta.url)));
const GATE = process.env.STUDIO_INGEST_AUDIT_GATE === "1";
const IMAGES = process.env.STUDIO_INGEST_AUDIT_IMAGES === "1" && process.platform === "darwin";
const load = (name, query = "") => import(pathToFileURL(join(TARGET, name)).href + query);

const mrxr = await load("mrxr.mjs");
const st = await load("ephemeral_store.mjs");
const srv = await load("server.mjs");
const { sign } = await load("../../webapp/lib/signed.mjs");

const MIB = 1024 * 1024;
const MIME = mrxr.MRXR_MIME;
const ORIGIN = "https://mirrxor.com";
const SECRET = "test-only-secret-".repeat(3);
const HOUR = 3600;
const DAY = 24 * HOUR;
const RECTS = [[29163, 17039, 7209, 5570], [25100, 32440, 4915, 6881], [35520, 32440, 4915, 6881], [5243, 6554, 5243, 13107]];
const real = { ...fs }; // never replaced, for the tests' own files
const SHARED_VOLUME = { allowIgnoredOwnership: true }; // test folders often sit on an external volume

// ---------------------------------------------------------------------------
// Harness
// ---------------------------------------------------------------------------

const open = [];
after(() => {
  if (open.length) console.log(`\nDefects reproduced (${open.length}):\n  ${open.sort().join("\n  ")}`);
});

/** Record a defect that is there, or, as a gate, demand that it is gone. */
function finding(t, row, severity, safe, seen) {
  if (!GATE) {
    assert.equal(safe, false, `${row} does not show up here: ${seen}`);
    open.push(`${{ High: "1 High", Medium: "2 Medium", Low: "3 Low" }[severity].padEnd(8)} ${row.padEnd(4)} ${seen}`);
  } else if (severity !== "Low") {
    assert.equal(safe, true, `${row} (${severity}) is open: ${seen}`);
  } else if (!safe) {
    t.diagnostic(`${row} (Low, does not block) is open: ${seen}`);
  }
}

function scratch(t, name) {
  const dir = real.mkdtempSync(join(process.env.TMPDIR || tmpdir(), `audit-${name}-`));
  real.chmodSync(dir, 0o700);
  t.after(() => real.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

/** Replace functions of a built-in module for the reviewed code, until undo() or the end of the test. */
function swap(t, target, changes) {
  const before = {};
  for (const [name, make] of Object.entries(changes)) {
    before[name] = target[name];
    target[name] = make(before[name]);
  }
  syncBuiltinESMExports();
  let undone = false;
  const undo = () => {
    if (undone) return;
    undone = true;
    Object.assign(target, before);
    syncBuiltinESMExports();
  };
  t.after(undo);
  return undo;
}

v8.setFlagsFromString("--expose-gc");
const gc = vm.runInNewContext("gc");
const collect = () => gc({ type: "major", execution: "sync", flavor: "last-resort" }); // no leftovers of earlier tests in a measurement

afterEach(collect);

const fault = (code) => Object.assign(new Error(`${code}: injected`), { code });
const person = (name) => crypto.createHash("sha256").update(name).digest("base64url");
const id = () => crypto.randomBytes(16).toString("hex");

/** Name of the error class or code, or "accepted". An error that is not the store's own fails the test. */
async function verdict(call) {
  try {
    await call();
    return "accepted";
  } catch (error) {
    if (error instanceof mrxr.MrxrError || error instanceof st.EphemeralStoreError) return error.code;
    throw error;
  }
}

function telemetry(frames, rects = RECTS) {
  return Array.from({ length: frames }, (_, i) => ({
    ptsUs: Math.round((i * 1e6) / 30),
    roiRectsNorm: rects,
    skinFracMilli: [950, 950, 950],
    clipFracMilli: 2,
    motionPxDeci: 3,
    aeStepFlag: 0,
    awbStepFlag: 0,
  }));
}

async function encode({ frames = 1, profile = 2, rects, noise = false } = {}) {
  const size = frames * mrxr.PROFILES[profile].bytesPerFrame;
  const pixels = noise ? crypto.randomBytes(size) : new Uint8Array(size).fill(120);
  return Buffer.from(await mrxr.encodeMrxr({ profile, telemetry: telemetry(frames, rects), pixels }));
}

const CLIP = await encode({ noise: true }); // about 5.8 KB

/** The clip with extra bytes at one place inside its first chunk, length field adjusted. */
function insert(clip, at, extra) {
  const file = Buffer.concat([clip.subarray(0, at), extra, clip.subarray(at)]);
  file.writeUInt32LE(clip.readUInt32LE(32) + extra.length, 32);
  return file;
}

let big = null;
/** The clip as an upload of almost 16 MiB, with copies of one deflate block before its content. One buffer for all tests. */
function padded(block) {
  big ??= Buffer.allocUnsafe(mrxr.MAX_MRXR_BYTES);
  const room = Math.floor((big.length - CLIP.length) / block.length) * block.length;
  CLIP.copy(big, 0, 0, 40);
  big.fill(block, 40, 40 + room);
  CLIP.copy(big, 40 + room, 40);
  big.writeUInt32LE(CLIP.length - 40 + room, 32);
  return big.subarray(0, CLIP.length + room);
}

/** A store with its puller and a clock that only the test moves. */
function rig(t, options = {}) {
  const dir = scratch(t, "store");
  const r = { dir, root: join(dir, "stage"), archive: join(dir, "archive"), now: 1_800_000_000, salt: crypto.randomBytes(32) };
  r.clips = join(r.root, "clips");
  r.puller = new st.OfflinePuller(r.archive, { clock: () => r.now, ...SHARED_VOLUME });
  r.settings = (extra) => ({
    pullerX25519Pub: r.puller.x25519Pub,
    pullerEd25519Pub: r.puller.ed25519Pub,
    auditSalt: r.salt,
    ...SHARED_VOLUME,
    clock: () => r.now,
    ...options,
    ...extra,
  });
  r.start = (extra) => {
    const store = new st.EphemeralStagingStore(r.root, r.settings(extra));
    t.after(() => store.close());
    store.recoverOnStartup(); // createMrxrStoreFromEnv does the same
    return (r.store = store);
  };
  r.restart = (extra) => {
    r.store.close();
    return r.start(extra);
  };
  r.stage = (who = "a", iat = r.now) => r.store.stageClip(Buffer.from(CLIP), { subHash: person(who), tokenIat: iat });
  r.withdraw = (who = "a", at = r.now) => r.store.revoke({ subHash: person(who), revokedAt: at });
  r.receipt = (lease, extra) => r.puller.buildSignedReceipt({ ...lease, ...extra });
  r.files = () => real.readdirSync(r.clips).sort();
  r.start();
  return r;
}

/** Both listeners on free loopback ports, with the environment an operator would set. */
async function studio(t, extraEnv = {}, options = {}) {
  const dir = scratch(t, "http");
  const root = join(dir, "in");
  real.mkdirSync(root, { mode: 0o700 });
  const puller = new st.OfflinePuller(join(dir, "archive"), { ...SHARED_VOLUME, ...(options.clock && { clock: options.clock }) });
  const env = {
    PUBLIC_ORIGIN: ORIGIN,
    STUDIO_INGEST_SHARED_SECRET: SECRET,
    STUDIO_INGEST_DIR: root,
    STUDIO_INGEST_PORT: "0",
    STUDIO_CONTROL_PORT: "0",
    STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"),
    STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
    STUDIO_MRXR_AUDIT_SALT_HEX: crypto.randomBytes(32).toString("hex"),
    STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
    ...extraEnv,
  };
  const app = srv.createStudioIngest(env, options);
  t.after(() => app.close());
  const at = await app.listen();
  const s = { app, env, dir, root, puller, store: app.store, port: at.ingestAddress.port, private: at.controlAddress?.port, at };
  s.clips = join(root, "mrxr_staging", "clips");
  s.upload = (bearer, body = CLIP, type = MIME) =>
    call(s.port, { method: "POST", path: "/ingest", body, headers: { Authorization: `Bearer ${bearer}`, "Content-Type": type } });
  s.withdraw = (who, revokedAt = Math.floor(Date.now() / 1000), more = {}) =>
    call(s.port, {
      method: "POST",
      path: "/revoke",
      body: JSON.stringify({ revokedAt, ...more }),
      headers: { Authorization: `Bearer ${token(who, "studio-revoke", 30)}`, "Content-Type": "application/json" },
    });
  s.signed = (method, path, body = "", changes = {}) =>
    call(s.private, { method, path, body, headers: { ...puller.signControlHeaders({ method, path, body }), ...changes } });
  return s;
}

const token = (who, purpose = "studio", ttl = 600, claims = { numericTraceOptIn: true, replayVideoOptIn: true }) =>
  sign(SECRET, purpose, { sub: person(who), ...claims }, ttl);

/** One request on its own connection. Status 0 means that no answer came. */
function call(port, { method = "GET", path = "/", headers = {}, body, wait = 5000, socketPath } = {}) {
  return new Promise((done) => {
    const none = (error) => done({ status: 0, headers: {}, text: error.code || error.message, json: null });
    const length = body?.length ? { "Content-Length": Buffer.byteLength(body) } : {}; // Node adds none for GET
    const req = request({ host: "127.0.0.1", port, socketPath, method, path, headers: { ...length, ...headers }, agent: false }, (res) => {
      const parts = [];
      res.on("error", none);
      res.on("data", (part) => parts.push(part));
      res.on("end", () => {
        const text = Buffer.concat(parts).toString();
        let json = null;
        try {
          json = JSON.parse(text);
        } catch {}
        done({ status: res.statusCode, headers: res.headers, text, json });
      });
    });
    req.setTimeout(wait, () => req.destroy(new Error("no answer in time")));
    req.on("error", none);
    req.end(body);
  });
}

/** Bytes on a raw connection, for requests that no HTTP client would send. Returns everything that came back. */
function raw(port, bytes, { close = false, wait = 3000 } = {}) {
  return new Promise((done) => {
    let text = "";
    const socket = net.connect(port, "127.0.0.1", () => (close ? socket.end(bytes) : socket.write(bytes)));
    const timer = setTimeout(() => socket.destroy(), wait);
    socket.on("data", (part) => (text += part.toString("latin1")));
    socket.on("error", () => {});
    socket.on("close", () => (clearTimeout(timer), done(text)));
  });
}

async function until(check, wait = 5000) {
  for (const end = performance.now() + wait; performance.now() < end; await pause(5)) {
    if (await check()) return true;
  }
  return false;
}

/** Path and content of everything below a folder. */
function snapshot(folder) {
  const rows = [];
  for (const entry of real.readdirSync(folder, { recursive: true, withFileTypes: true })) {
    const path = join(entry.parentPath, entry.name);
    rows.push(`${path} ${entry.isFile() ? crypto.createHash("sha256").update(real.readFileSync(path)).digest("hex") : "-"}`);
  }
  return rows.sort().join("\n");
}

/** Every regular file below a folder that contains one of the byte strings. */
function filesWith(folder, ...needles) {
  return real
    .readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name))
    .filter((path) => {
      const bytes = real.readFileSync(path);
      return needles.some((needle) => bytes.includes(needle));
    });
}

/** Run code in one small child process that has the store and its settings at hand. */
function child(code, input = {}, { wait = 5000 } = {}) {
  const prelude = `import fs from "node:fs"; import { syncBuiltinESMExports } from "node:module";
    const st = await import(${JSON.stringify(pathToFileURL(join(TARGET, "ephemeral_store.mjs")).href)});
    const input = JSON.parse(process.env.AUDIT_INPUT);
    const start = () => new st.EphemeralStagingStore(input.root, { pullerX25519Pub: Buffer.from(input.x, "hex"),
      pullerEd25519Pub: Buffer.from(input.ed, "hex"), auditSalt: Buffer.from(input.salt, "hex"), allowIgnoredOwnership: true, clock: () => input.now });
    `;
  return cp.spawnSync(process.execPath, ["--single-threaded", "--input-type=module", "-e", prelude + code], {
    timeout: wait,
    encoding: "utf8",
    env: { ...process.env, AUDIT_INPUT: JSON.stringify(input) },
  });
}
/** Skip the flush to the drive. For tests with many writes, where a power cut is not the subject. */
const quick = (t) => swap(t, fs, { fsyncSync: () => () => {} });

const childInput = (r) => ({
  root: r.root,
  x: r.puller.x25519Pub.toString("hex"),
  ed: r.puller.ed25519Pub.toString("hex"),
  salt: r.salt.toString("hex"),
  now: r.now,
  clip: CLIP.toString("base64"),
  person: person("a"),
});

// ---------------------------------------------------------------------------
// H: the two listeners
// ---------------------------------------------------------------------------

test("H1 only loopback and Tailscale addresses are accepted by the wrapper, for both listeners", async (t) => {
  const refused = [
    "", " ", "0", "0x0", "0.0.0.0", "00.0.0.0", "0x7f000001", "2130706433", "127.1", "0177.0.0.1", "127.0.0.1.", " 127.0.0.1", "127.0.0.1\n",
    "127.0.0.1,0.0.0.0", "::", "[::]", "[::1]", "::0", "0:0:0:0:0:0:0:0", "::0.0.0.0", "::%lo0", "::1%en0", "::ffff:0.0.0.0", "::ffff:0:0",
    "::ffff:127.0.0.1", "::ffff:7f00:1", "::ffff:100.64.0.1", "::ffff:6440:1", "fd7a:115c:a1e1::1", "fd7a:115c:a1e::1", "fe80::1%en0", "fd00::1",
    "2001:4860:4860::8888", "192.168.1.10", "10.0.0.1", "172.16.0.1", "169.254.1.1", "8.8.8.8", "100.63.255.255", "100.128.0.0", "255.255.255.255",
    "*", "localhost.", "localhost.example", "example.com", null, 0, ["127.0.0.1"], { toString: () => "127.0.0.1" },
  ];
  for (const host of refused) assert.throws(() => srv.validateBindAddress(host), st.ConfigError, `accepted ${JSON.stringify(host)}`);
  for (const host of ["127.0.0.1", "127.8.9.10", "::1", "localhost", "100.64.0.1", "100.127.255.254", "fd7a:115c:a1e0::1"]) {
    assert.equal(srv.validateBindAddress(host), host);
  }
  const s = await studio(t);
  assert.equal(s.at.ingestAddress.address, "127.0.0.1");
  assert.equal(s.at.controlAddress.address, "127.0.0.1");
  await s.app.close();
  for (const host of ["0.0.0.0", "::", "::ffff:0:0", "192.168.1.10", "0"]) {
    for (const name of ["STUDIO_INGEST_HOST", "STUDIO_CONTROL_HOST"]) {
      assert.throws(() => srv.createStudioIngest({ ...s.env, [name]: host }), st.ConfigError, `${name}=${host}`);
    }
  }
  assert.deepEqual(real.readdirSync(join(s.root, "mrxr_staging")).filter((name) => name === ".store.lock"), [], "a refused start keeps the lock");
});

test("H1b the exported servers check no address themselves", (t) => {
  const r = rig(t);
  const asked = [];
  const listen = net.Server.prototype.listen;
  net.Server.prototype.listen = function (...args) {
    asked.push(args[1]); // record only, nothing is opened
    return this;
  };
  t.after(() => (net.Server.prototype.listen = listen));
  let error = null;
  try {
    srv.controlServer(r.store).listen(0, "0.0.0.0");
  } catch (caught) {
    error = caught;
  }
  finding(t, "H1b", "Low", error !== null && asked.length === 0, 'controlServer(store).listen(0, "0.0.0.0") is not refused, only createStudioIngest() checks');
});

test("H2 no private route answers without a valid signature, and the public listener has none", async (t) => {
  const s = await studio(t);
  const { json: up } = await s.upload(token("a"));
  const lease = (await s.signed("POST", "/control/lease")).json.lease;
  const pull = `/control/pull/${up.ingestId}?leaseId=${lease.leaseId}`;
  const routes = [
    ["GET", "/control/staged"], ["POST", "/control/lease"], ["GET", pull], ["POST", "/control/ack-delete", JSON.stringify(s.puller.buildSignedReceipt(lease))],
    ["GET", "/control/revocations"], ["POST", "/control/audit/verify"],
  ];
  const stranger = new st.OfflinePuller(join(s.dir, "stranger"), SHARED_VOLUME);
  const refused = async (answer, what) => {
    const { status, text } = await answer;
    assert.ok(status === 401 || status === 403, `${what}: ${status} ${text}`);
    assert.ok(!text.includes(up.ingestId) && !text.includes("Base64"), what);
  };
  for (const [method, path, body = ""] of routes) {
    const good = s.puller.signControlHeaders({ method, path, body });
    const send = (headers, change = {}) => call(s.private, { method, path, body, headers, ...change });
    await refused(send({}), `${path} unsigned`);
    await refused(send({ Authorization: `Bearer ${token("a")}` }), `${path} with an upload token`);
    await refused(send(stranger.signControlHeaders({ method, path, body })), `${path} signed by a stranger`);
    await refused(send(good, { path: path + (path.includes("?") ? "&" : "?") + "x=1" }), `${path} with another query`);
    await refused(send(good, { body: body + " " }), `${path} with another body`);
    await refused(send(good, { method: method === "GET" ? "POST" : "GET" }), `${path} with another method`);
    for (const change of [
      { "x-mrxr-ts": String(Number(good["x-mrxr-ts"]) + 1) }, { "x-mrxr-ts": "1e10" }, { "x-mrxr-ts": "-1" }, { "x-mrxr-nonce": id() }, { "x-mrxr-nonce": "" },
      { "x-mrxr-key-id": "other" }, { "x-mrxr-sig": good["x-mrxr-sig"] + "=" }, { "x-mrxr-sig": "A".repeat(86) },
    ]) await refused(send({ ...good, ...change }), `${path} ${JSON.stringify(change)}`);
    for (const ahead of [-61, 61]) {
      const late = st.signControlRequest({ ed25519Seed: s.puller._ed25519Seed, pullerKeyId: s.puller.pullerKeyId, method, path, body, ts: Math.floor(Date.now() / 1000) + ahead });
      await refused(send(late), `${path} ${ahead} s off`);
    }
  }
  assert.equal(s.store.getClipState(up.ingestId).state, "LEASED", "a refused request changed the clip");

  // The public listener, with a perfect signature and every way to spell the path.
  for (const path of [
    "/control/staged", "//control/staged", "/%2fcontrol/staged", "/control%2fstaged", "/./control/staged", "/healthz/../control/staged", "/ingest/../control/staged",
    "/revoke/../control/staged", "/CONTROL/staged", "http://127.0.0.1/control/staged", "/control/staged?/healthz", "/healthz/control/staged", pull,
  ]) {
    const headers = s.puller.signControlHeaders({ method: "GET", path });
    assert.equal((await call(s.port, { path, headers })).status, 404, `public listener: ${path}`);
  }
  // Controls: the same requests are fine where they belong, and nothing above has used up the lease.
  for (const [method, path, body] of routes) assert.equal((await s.signed(method, path, body)).status, 200, path);
});

test("H2b a foreign Host header is answered (DNS rebinding)", async (t) => {
  const s = await studio(t);
  const host = { Host: "rebind.example:8788", Origin: "https://rebind.example" };
  assert.equal((await call(s.private, { path: "/control/staged", headers: host })).status, 401); // no data either way
  const answer = await s.signed("GET", "/control/staged", "", host);
  const health = await call(s.port, { path: "/healthz", headers: { Host: "rebind.example" } });
  finding(t, "H2b", "Low", answer.status !== 200 && health.status !== 200, `both listeners answer for Host: rebind.example (${answer.status}, ${health.status}), the signature still protects the data`);
});

test("H3 a signed control request can be used twice", async (t) => {
  const s = await studio(t);
  const headers = s.puller.signControlHeaders({ method: "GET", path: "/control/staged" });
  const again = (port) => call(port, { path: "/control/staged", headers });
  assert.equal((await again(s.private)).status, 200);
  assert.equal((await again(s.private)).json.code, "REPLAYED_CONTROL_NONCE"); // control: at once
  const second = srv.controlServer(s.store); // what a restart of the receiver leaves: the same store, no memory of nonces
  await new Promise((ready) => second.listen(0, "127.0.0.1", ready));
  t.after(() => second.close());
  const restarted = (await again(second.address().port)).status;

  // A puller clock 60 s ahead, one second at a time.
  const seen = new Map();
  const ts = 1_800_000_060;
  const late = { headers: st.signControlRequest({ ed25519Seed: s.puller._ed25519Seed, pullerKeyId: "k", method: "GET", path: "/p", ts }), method: "GET", path: "/p" };
  const at = (nowSec) => st.verifyControlRequest({ ...late, pullerEd25519Pub: s.puller.ed25519Pub, pullerKeyId: "k", nowSec, seenNonces: seen }).ok;
  assert.equal(at(ts - 60), true);
  const twice = [];
  for (let sec = ts - 60; sec <= ts + 61; sec++) if (at(sec)) twice.push(sec - ts);
  finding(t, "H3", "Low", restarted !== 200 && twice.length === 0, `replayed after a restart: ${restarted}, replayed ${twice} s after its time stamp: accepted`);
});

test("H4 broken, oversized and cancelled bodies leave nothing behind", async (t) => {
  const s = await studio(t);
  let n = 0;
  const head = (more, path = "/ingest", bearer = token(`h4-${n++}`)) =>
    `POST ${path} HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer ${bearer}\r\nContent-Type: ${path === "/ingest" ? MIME : "application/json"}\r\n${more}\r\n\r\n`;
  const status = (text) => Number(/^HTTP\/1\.1 (\d+)/.exec(text)?.[1] ?? 0);
  const before = snapshot(s.root);

  assert.equal(status(await raw(s.port, head(`Content-Length: ${16 * MIB + 1}`))), 413, "announced too large");
  assert.equal(status(await raw(s.port, head("Content-Length: 5\r\nTransfer-Encoding: chunked") + "0\r\n\r\n")), 400, "both lengths");
  assert.equal(status(await raw(s.port, head("Content-Length: 5\r\nContent-Length: 6") + "hello")), 400, "two lengths");
  assert.equal(status(await raw(s.port, head("Content-Length: -5"))), 400, "negative length");
  assert.equal(status(await raw(s.port, head("Transfer-Encoding: chunked") + "zz\r\nhello\r\n0\r\n\r\n")), 400, "bad chunk size");
  assert.equal(status(await raw(s.port, head("Transfer-Encoding: chunked") + "0\r\n\r\n")), 400, "empty");
  assert.equal(status(await raw(s.port, head(`Content-Length: ${CLIP.length}\r\nContent-Encoding: gzip`))), 415, "compressed");
  assert.equal(status(await raw(s.port, head("Content-Length: 1025", "/revoke", token("h4", "studio-revoke", 30)))), 413, "large withdrawal");
  assert.equal(status(await raw(s.private, `POST /control/lease HTTP/1.1\r\nHost: x\r\nContent-Length: ${64 * 1024 + 1}\r\n\r\n`)), 413, "large private body");
  // Shorter than announced: the client stops, the server must not keep a part.
  const short = await raw(s.port, Buffer.concat([Buffer.from(head(`Content-Length: ${CLIP.length + 10}`)), CLIP]), { close: true });
  assert.ok([0, 400].includes(status(short)), short.slice(0, 40));
  // Bytes after the announced length are a next request, as HTTP allows. It must not inherit the first one's token.
  const next = 'POST /revoke HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: 15\r\n\r\n{"revokedAt":1}';
  assert.equal(status(await raw(s.port, head("Content-Length: 5") + "hello" + next)), 415);
  // Chunked without any length, one byte too long. Nothing more is sent, so that the answer can be read.
  const endless = await new Promise((done) => {
    const req = request({ port: s.port, host: "127.0.0.1", method: "POST", path: "/ingest", agent: false, headers: { Authorization: `Bearer ${token("h4-long")}`, "Content-Type": MIME } }, (res) => (res.resume(), done(res.statusCode), req.destroy()));
    req.on("error", (error) => done(error.code));
    const part = Buffer.alloc(MIB, 7);
    for (let i = 0; i < 16; i++) req.write(part);
    req.write("7");
  });
  assert.equal(endless, 413, "chunked and too large");
  collect();
  await raw(s.port, Buffer.concat([Buffer.from(head(`Content-Length: ${CLIP.length}`)), CLIP.subarray(0, 100)]), { wait: 100 }); // cancelled
  assert.equal(snapshot(s.root), before, "a refused upload changed the folder");
  assert.equal((await s.upload(token("h4-good"))).status, 201);
});

test("H5 one account can hold every connection of the public listener", async (t) => {
  const s = await studio(t);
  const now = Date.now;
  let ahead = 0;
  Date.now = () => now() + ahead; // lets the per-minute limit pass without waiting. Connection timers do not use this clock.
  t.after(() => (Date.now = now));
  const { port } = s;
  const limit = s.app.ingestServer.maxConnections;
  assert.equal((await s.withdraw("other")).status, 200); // control: it works while the listener is free
  const held = [];
  t.after(() => held.forEach((socket) => socket.destroy()));
  const bearer = token("slow"); // one token, valid for ten minutes
  let minutes = 0;
  for (; held.length < limit && minutes < 9; minutes++) {
    for (let i = 0; i < 6 && held.length < limit; i++) {
      const socket = net.connect(port, "127.0.0.1");
      socket.on("error", () => {});
      socket.write(`POST /ingest HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer ${bearer}\r\nContent-Type: ${MIME}\r\nContent-Length: 100\r\n\r\nM`);
      held.push(socket);
      await new Promise((ready) => socket.once("connect", ready));
    }
    await pause(20);
    ahead += 61_000;
  }
  await pause(100);
  const alive = held.filter((socket) => !socket.destroyed).length;
  const [upload, withdrawal, health] = [await s.upload(token("other")), await s.withdraw("other"), await call(port, { path: "/healthz" })];
  const each = Math.round(s.app.ingestServer.requestTimeout / 60000);
  finding(
    t, "H5", "High", upload.status === 201 && withdrawal.status === 200,
    `one token held ${alive} of ${limit} connections after ${minutes} rounds of six a minute, each good for ${each} minutes. Another person's upload, withdrawal and health check then got: ${[upload, withdrawal, health].map((a) => a.status || a.text).join(", ")}`,
  );
});

test("H6 unfinished uploads wait in memory", async (t) => {
  const s = await studio(t);
  const part = Buffer.alloc(MIB, 7);
  const size = () => (collect(), process.memoryUsage().arrayBuffers);
  const before = size();
  const sockets = [];
  t.after(() => sockets.forEach((socket) => socket.destroy()));
  for (let i = 0; i < 12; i++) {
    const socket = net.connect(s.port, "127.0.0.1");
    socket.on("error", () => {});
    socket.resume();
    socket.write(`POST /ingest HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer ${token(`h6-${i}`)}\r\nContent-Type: ${MIME}\r\nContent-Length: ${mrxr.MAX_MRXR_BYTES}\r\n\r\n`);
    socket.write(part);
    sockets.push(socket);
  }
  await until(() => size() - before > 11.5 * MIB, 1500);
  const alive = sockets.filter((socket) => !socket.destroyed).length;
  const share = (size() - before) / (alive * MIB); // 1 = every byte received so far is in memory
  const worst = ((alive === 12 ? s.app.ingestServer.maxConnections : alive) * mrxr.MAX_MRXR_BYTES * Math.min(1, share)) / MIB;
  finding(t, "H6", "Medium", worst <= 64, `${alive} of 12 unfinished uploads were kept, ${Math.round(share * 100)}% of their bytes in memory. With every connection in use that is ${Math.round(worst)} MiB`);
});

test("H7 the slowest 16 MiB upload found so far", async (t) => {
  // 1.5 million empty deflate blocks, each with its own code table. The slowest unit of 814 random ones took a third longer.
  const block = Buffer.from("04c081000000000090ff6b100007020000000040feaf41001c080000000000f9bf060170200000000000e4ff1a", "hex");
  const file = padded(block);
  const start = process.cpuUsage();
  const result = await verdict(() => mrxr.validateMrxr(file));
  const { user, system } = process.cpuUsage(start);
  t.diagnostic(`${file.length} bytes, one frame: ${result} after ${((user + system) / 1e6).toFixed(2)} s of CPU time`);
  collect();
  assert.ok(user + system < 5e6); // the plan's limit of 1 s is judged in the report, since it depends on the machine
});

test("H8 error answers and output give nothing away", async (t) => {
  const s = await studio(t);
  const { json: up } = await s.upload(token("a"));
  let printed = "";
  for (const stream of [process.stdout, process.stderr]) {
    const write = stream.write;
    stream.write = (part) => ((printed += part), true);
    t.after(() => (stream.write = write));
  }
  const answers = [];
  const keep = async (answer) => answers.push(await answer);
  const broken = () => {
    throw Object.assign(new Error(`EIO: i/o error, open '${s.root}' ${person("a")}`), { code: "EIO" });
  };
  const undo = swap(t, fs, { writeSync: () => broken, openSync: () => broken });
  await keep(s.upload(token("b")));
  await keep(s.withdraw("a"));
  await keep(s.signed("POST", "/control/lease"));
  await keep(s.signed("POST", "/control/audit/verify"));
  undo();
  const bad = Buffer.from(CLIP);
  bad[bad.length - 9] ^= 1;
  await keep(s.upload(token("c"), bad));
  await keep(s.signed("GET", `/control/pull/${up.ingestId}?leaseId=${id()}`));
  await keep(s.signed("POST", "/control/ack-delete", "{"));
  await keep(call(s.port, { method: "POST", path: "/revoke", headers: { Authorization: "Bearer x.y" } }));
  const text = answers.map((a) => a.text).join("\n") + printed;
  const statuses = answers.map((a) => a.status);
  assert.ok(statuses.every((status) => status >= 200) && statuses.filter((status) => status >= 500).length >= 3, String(statuses)); // control: the faults were hit
  for (const secret of [s.dir, "bujji", person("a"), up.ingestId, s.env.STUDIO_MRXR_AUDIT_SALT_HEX, SECRET, "    at ", "Error", "EIO"]) {
    assert.ok(!text.includes(secret), `found ${secret} in ${text}`);
  }
  assert.equal(printed, "");
});

test("H9 the socket path may be an existing file, which is deleted", async (t) => {
  const dir = scratch(t, "sock");
  const root = join(dir, "in");
  real.mkdirSync(join(root, person("a")), { recursive: true, mode: 0o700 });
  const path = join(root, "x.sock");
  real.writeFileSync(path, "a video of a tester");
  const modes = [];
  swap(t, fs, { chmodSync: (chmod) => (file, mode) => (file === path && modes.push(real.statSync(file).mode & 0o777), chmod(file, mode)) });
  const puller = new st.OfflinePuller(join(dir, "archive"), SHARED_VOLUME);
  let error = null;
  let app;
  try {
    app = srv.createStudioIngest({
      PUBLIC_ORIGIN: ORIGIN, STUDIO_INGEST_SHARED_SECRET: SECRET, STUDIO_INGEST_DIR: root, STUDIO_INGEST_PORT: "0", STUDIO_CONTROL_SOCKET: path,
      STUDIO_MRXR_PULLER_X25519_PUB_HEX: puller.x25519Pub.toString("hex"), STUDIO_MRXR_PULLER_ED25519_PUB_HEX: puller.ed25519Pub.toString("hex"),
      STUDIO_MRXR_AUDIT_SALT_HEX: "ab".repeat(32), STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
    });
    t.after(() => app.close());
    await app.listen();
  } catch (caught) {
    error = caught;
  }
  const kept = real.lstatSync(path).isFile();
  if (!error) {
    assert.equal(real.lstatSync(path).mode & 0o777, 0o600);
    assert.ok(modes.every((mode) => (mode & 0o022) === 0), "another account could have connected before chmod"); // connecting needs write access
    assert.equal(real.statSync(root).mode & 0o077, 0);
  }
  finding(t, "H9", "Low", kept, "a normal file at STUDIO_CONTROL_SOCKET is deleted without a question");
});

// ---------------------------------------------------------------------------
// E: encryption, keys and receipts
// ---------------------------------------------------------------------------

const hex = (...parts) => Buffer.from(parts.join(""), "hex");
const wide = (first, rest, last) => hex(first, rest.repeat(30), last);
const sha = (bytes) => crypto.createHash("sha256").update(bytes).digest("hex");

test("E1 weak public keys are refused, in the settings and inside a key file", (t) => {
  const r = rig(t);
  const low = [
    wide("00", "00", "00"), wide("01", "00", "00"), hex("e0eb7a7c3b41b8ae1656e3faf19fc46ada098deb9c32b1fd866205165f49b800"),
    hex("5f9c95bca3508c24b1d0b1559c83ef5b04445cc4581c8e86d8224eddd09f1157"), wide("ec", "ff", "7f"), wide("ed", "ff", "7f"), wide("ee", "ff", "7f"),
  ].flatMap((key) => [key, Buffer.concat([key.subarray(0, 31), Buffer.from([key[31] | 0x80])])]); // X25519 ignores the top bit
  const small = [
    wide("01", "00", "00"), wide("01", "00", "80"), wide("ec", "ff", "7f"), wide("ec", "ff", "ff"), wide("00", "00", "00"), wide("00", "00", "80"),
    ...["26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05", "26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc85"].map((key) => hex(key)),
    ...["c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a", "c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac03fa"].map((key) => hex(key)),
    wide("ed", "ff", "7f"), wide("ed", "ff", "ff"), wide("ee", "ff", "7f"), wide("ee", "ff", "ff"), // y >= p
  ];
  const start = (change) => () => new st.EphemeralStagingStore(join(r.dir, "weak"), r.settings(change));
  for (const key of low) {
    assert.throws(start({ pullerX25519Pub: key }), st.ConfigError, key.toString("hex"));
    const file = JSON.parse(st.wrapDekX25519(Buffer.alloc(32), r.puller.x25519Pub, id()).toString());
    const forged = Buffer.from(JSON.stringify({ ...file, ephemPubHex: key.toString("hex") }));
    assert.throws(() => st.unwrapDekX25519(forged, r.puller._x25519Priv, file.ingestId), st.CryptoError, key.toString("hex"));
  }
  for (const key of small) {
    assert.throws(start({ pullerEd25519Pub: key }), st.ConfigError, key.toString("hex"));
    assert.equal(st.ed25519Verify(key, Buffer.from("x"), Buffer.alloc(64)), false);
  }
  for (const length of [0, 31, 33]) assert.throws(start({ pullerX25519Pub: Buffer.alloc(length, 9) }), st.ConfigError);
  start({})().close(); // control: the good keys are accepted
});

test("E2 no key and nonce pair is used twice, also for identical clips", async (t) => {
  quick(t);
  const pairs = new Set();
  const keys = new Map();
  let calls = 0;
  swap(t, crypto, {
    createCipheriv: (make) => (name, key, nonce, options) => {
      assert.equal(name, "aes-256-gcm");
      calls++;
      pairs.add(`${key.toString("hex")} ${nonce.toString("hex")}`);
      keys.set(key.toString("hex"), (keys.get(key.toString("hex")) || 0) + 1);
      return make(name, key, nonce, options);
    },
  });
  const r = rig(t, { maxClipsPerSub: 200 });
  for (let i = 0; i < 60; i++) await r.stage(`p${i % 7}`);
  for (let lease; (lease = r.store.leaseNext()); ) for (let i = 0; i < 2; i++) r.store.pullClip(lease.ingestId, lease.leaseId); // a repeated pull wraps again
  assert.equal(pairs.size, calls);
  // Per clip: its own key (one chunk and the end mark), a wrapping key, and one more per pull. The sealing key is shared by all.
  assert.equal(keys.size, 60 * (1 + 1 + 2) + 1);
  assert.equal(Math.max(...keys.values()), 60);
});

test("E3 parts of two clips cannot be mixed", async (t) => {
  const r = rig(t);
  const big = await encode({ frames: 24, noise: true }); // three chunks of ciphertext
  const take = async (who) => {
    const { ingestId } = await r.store.stageClip(big, { subHash: person(who), tokenIat: r.now });
    const { leaseId } = r.store.leaseNext(ingestId);
    const { keyBytes, encBytes, meta } = r.store.pullClip(ingestId, leaseId);
    const chunks = [];
    for (let at = 0; at < encBytes.length; ) {
      const next = at + 4 + 12 + encBytes.readUInt32LE(at) + 16;
      chunks.push(encBytes.subarray(at, next));
      at = next;
    }
    return { ingestId, keyBytes, encBytes, shredShareWrapped: meta.shredShareWrapped, chunks };
  };
  const [a, b] = [await take("a"), await take("b")];
  assert.equal(a.chunks.length, 4);
  const unlock = (change) => {
    const { chunks, ...part } = { ...a, ...change };
    // The hash is recomputed, so that only the cipher can notice the change.
    return verdict(() => r.puller.decryptAndVerify({ ...part, expectedCiphertextSha256: sha(part.encBytes), expectedPlaintextSha256: sha(big) }));
  };
  assert.equal(await unlock({}), "accepted");
  const [c0, c1, c2, end] = a.chunks;
  const join_ = (...parts) => ({ encBytes: Buffer.concat(parts) });
  const envelope = (change) => ({ keyBytes: Buffer.from(JSON.stringify({ ...JSON.parse(a.keyBytes.toString()), ...change })) });
  const flipped = (at) => {
    const bytes = Buffer.from(a.encBytes);
    bytes[at] ^= 1;
    return { encBytes: bytes };
  };
  const attacks = {
    "key of B": { keyBytes: b.keyBytes }, "content of B": { encBytes: b.encBytes }, "share of B": { shredShareWrapped: b.shredShareWrapped }, "no share": { shredShareWrapped: null },
    "all of B under the name of A": { ...b, ingestId: a.ingestId }, "name of B": { ingestId: b.ingestId }, "key as share": { shredShareWrapped: a.keyBytes.toString("hex") },
    "chunks swapped": join_(c1, c0, c2, end), "chunk doubled": join_(c0, c0, c1, c2, end), "chunk dropped": join_(c0, c1, end), "end dropped": join_(c0, c1, c2), "end moved": join_(c0, c1, end, c2),
    "chunk of B": join_(c0, b.chunks[1], c2, end), "end of B": join_(c0, c1, c2, b.chunks[3]), "extra byte": join_(a.encBytes, Buffer.from([0])), "empty": join_(),
    "length bit": flipped(0), "nonce bit": flipped(5), "content bit": flipped(100), "last bit": flipped(a.encBytes.length - 1),
    "version 1": envelope({ v: 1 }), "other cipher": envelope({ alg: "none" }), "name in envelope": envelope({ ingestId: b.ingestId }), "short tag": envelope({ wrappedDekHex: "00" }),
  };
  for (const [name, change] of Object.entries(attacks)) assert.notEqual(await unlock(change), "accepted", name);
});

/** Something that answers the puller like a studio and knows only its public key. */
function fakeStudio(r, shares) {
  const ingestId = id();
  const [first, second] = [crypto.randomBytes(32), crypto.randomBytes(32)];
  const encBytes = st.encryptEnvelopeChunks(shares === 1 ? first : st.deriveSplitDek(first, second, ingestId), ingestId, CLIP);
  const lease = { ingestId, leaseId: id(), ciphertextSha256: sha(encBytes), plaintextSha256: sha(CLIP), subRef: id() };
  return {
    leaseNext: () => lease,
    pullClip: () => ({
      keyBytes: st.wrapDekX25519(first, r.puller.x25519Pub, ingestId),
      encBytes,
      meta: shares === 1 ? {} : { shredShareWrapped: st.wrapDekX25519(second, r.puller.x25519Pub, `${ingestId}|shred`).toString("hex") },
    }),
    ackDelete: () => ({ ok: true, state: "NUKED" }),
  };
}

test("E4 the puller accepts a clip without the second key share", async (t) => {
  const r = rig(t);
  const result = await verdict(() => r.puller.pullAndAck(fakeStudio(r, 1)));
  finding(t, "E4", "Medium", result !== "accepted", "a clip under one share only is archived and gets a signed receipt, so the split key can be left out without anyone noticing");
});

test("E4b the puller cannot tell a fake studio from the real one (added later)", async (t) => {
  const r = rig(t);
  const result = await verdict(() => r.puller.pullAndAck(fakeStudio(r, 2)));
  const s = await studio(t);
  await s.app.close();
  const { STUDIO_CONTROL_PORT, ...env } = s.env;
  const byDefault = srv.createStudioIngest(env); // not started
  t.after(() => byDefault.store.close());
  const tcp = byDefault.controlSocket === null; // anyone on the Mac can open a free port, nobody else can use a socket in the 0700 folder
  finding(t, "E4b", "Medium", result !== "accepted" || !tcp, `a clip from someone who knows only the public key is archived as genuine. By default the private listener is a port (${byDefault.controlPort}), which another account can take while the receiver is off`);
});

test("E5 a receipt deletes only its own clip and has one spelling", async (t) => {
  const r = rig(t, { leaseTtlSec: 60 });
  const [a, b] = [await r.stage("a"), await r.stage("b")];
  const [la, lb] = [r.store.leaseNext(a.ingestId), r.store.leaseNext(b.ingestId)];
  const good = r.receipt(la);
  const refused = async (receipt, what) => {
    assert.equal(await verdict(() => r.store.ackDelete(receipt)), "INVALID_RECEIPT", what);
    assert.equal(r.store.getClipState(a.ingestId).state, "LEASED", what);
    assert.equal(r.store.getClipState(b.ingestId).state, "LEASED", what);
  };
  const bytes = Buffer.from(good.sig, "base64url");
  const order = (1n << 252n) + 27742317777372353535851937790883648493n;
  let scalar = BigInt("0x" + Buffer.from(bytes.subarray(32)).reverse().toString("hex")) + order;
  const shifted = Buffer.concat([bytes.subarray(0, 32), Buffer.from(scalar.toString(16).padStart(64, "0"), "hex").reverse()]);
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
  const last = alphabet[alphabet.indexOf(good.sig.at(-1)) | 1]; // unused bits of the last character
  for (const sig of [good.sig + "=", good.sig + "==", " " + good.sig, good.sig + "\n", bytes.toString("base64"), bytes.toString("hex"), good.sig.slice(0, -1) + last, shifted.toString("base64url"), "", good.sig.slice(1), [good.sig]]) {
    await refused({ ...good, sig }, `signature written as ${sig}`);
  }
  for (const [field, value] of Object.entries({ ingestId: b.ingestId, leaseId: lb.leaseId, ciphertextSha256: lb.ciphertextSha256, plaintextSha256: "0".repeat(64), ackedAt: good.ackedAt + 1, pullerKeyId: "other", v: 1 })) {
    await refused({ ...good, [field]: value }, `other ${field}`);
    const { [field]: gone, ...rest } = good;
    await refused(rest, `without ${field}`);
  }
  await refused({ ...good, leaseId: `${la.leaseId}|${la.ciphertextSha256}` }, "shifted fields");
  await refused({ ...good, ingestId: "__proto__" }, "prototype name");

  // A later lease of the same clip, another store with the same keys, and a restart.
  r.now += 61;
  const again = r.store.leaseNext(a.ingestId);
  r.store.leaseNext(b.ingestId);
  await refused(good, "receipt of the earlier lease");
  const other = new st.EphemeralStagingStore(join(r.dir, "other"), r.settings());
  t.after(() => other.close());
  assert.equal(await verdict(() => other.ackDelete(r.receipt(again))), "INVALID_RECEIPT");
  const final = r.receipt(again);
  assert.equal(r.store.ackDelete(final).idempotent, false);
  r.restart();
  assert.equal(r.store.ackDelete(final).idempotent, true);
  assert.equal(await verdict(() => r.store.ackDelete(r.receipt(again, { ackedAt: 5 }))), "GONE");
  assert.equal(r.store.getClipState(b.ingestId).state, "LEASED");
});

test("E5b the time in a receipt is never checked", async (t) => {
  const times = [0, -1, 4_102_444_800, Number.MAX_SAFE_INTEGER];
  const seen = [];
  for (const ackedAt of times) {
    const r = rig(t);
    await r.stage();
    seen.push(await verdict(() => r.store.ackDelete({ ...r.receipt(r.store.leaseNext(), { ackedAt }), note: "not signed" })));
  }
  finding(t, "E5b", "Low", !seen.includes("accepted"), `receipts with ackedAt ${times.join(", ")} and an unsigned extra field: ${seen.join(", ")}`);
});

test("E7 copies of the one-time private key stay in memory", async (t) => {
  const r = rig(t);
  const made = [];
  const keep = (name, bytes) => (made.push([name, bytes.subarray(bytes.length - 32)]), bytes);
  swap(t, crypto, {
    randomBytes: (make) => (size, ...rest) => (size === 32 ? keep("key share", make(size)) : make(size, ...rest)),
    hkdfSync: (make) => (...args) => {
      const key = make(...args);
      keep("derived key", Buffer.from(key)); // the same memory, not a copy
      return key;
    },
    generateKeyPairSync: (make) => (type) => {
      const pair = make(type);
      return { publicKey: pair.publicKey, privateKey: { export: (how) => keep("one-time key as exported", pair.privateKey.export(how)) } };
    },
    createPrivateKey: (make) => (input) => (keep("one-time key as imported", input.key), make(input)),
  });
  await r.stage();
  const left = made.filter(([, bytes]) => bytes.some((byte) => byte !== 0)).map(([name]) => name);
  assert.deepEqual(made.map(([name]) => name).sort(), ["derived key", "derived key", "key share", "key share", "one-time key as exported", "one-time key as imported"]);
  assert.ok(!left.includes("key share") && !left.includes("derived key"), left.join(", "));
  finding(t, "E7", "Low", left.length === 0, `not wiped after an upload: ${left.join(", ")}`);
});

// ---------------------------------------------------------------------------
// S: files and erasure
// ---------------------------------------------------------------------------

test("S1 clip and lease IDs cannot be used as paths", async (t) => {
  const s = await studio(t);
  const { json: up } = await s.upload(token("a"));
  const { leaseId } = (await s.signed("POST", "/control/lease")).json.lease;
  const before = snapshot(s.root);
  const good = up.ingestId;
  const names = [
    "../state.json", "..%2fstate.json", "%2e%2e%2fstate.json", "..%5cstate.json", "....//state.json", good.toUpperCase(), good.slice(1), good + "0", good + "%00", good + "%0a", good + "%20",
    good + ".key", good + "/", "/" + good, "%2f" + good, encodeURI("\uff10".repeat(32)), "*", "", "__proto__",
  ];
  for (const name of names) {
    const { status, text } = await s.signed("GET", `/control/pull/${name}?leaseId=${leaseId}`);
    assert.ok(status >= 400 && status < 500, `${name}: ${status}`);
    assert.ok(!text.includes("Base64"), name);
    const plain = decodeURIComponent(name) || "x";
    assert.equal((await s.signed("POST", "/control/lease", JSON.stringify({ ingestId: plain }))).status, 400, `lease ${name}`);
    assert.equal((await s.withdraw("a", 1, { ingestId: plain })).status, 400, `withdrawal ${name}`);
    assert.equal(await verdict(() => s.store.pullClip(plain, leaseId)), "LEASE_ERROR");
  }
  for (const lease of ["", leaseId + "%0a", leaseId + "%00", leaseId.toUpperCase(), "../" + leaseId, `x&leaseId=${leaseId}`]) {
    assert.ok([400, 404].includes((await s.signed("GET", `/control/pull/${good}?leaseId=${lease}`)).status), `lease ID ${lease}`);
  }
  for (const value of [null, undefined, 7, [good], { toString: () => good }, "constructor"]) {
    assert.equal(await verdict(() => s.store.pullClip(value, leaseId)), "LEASE_ERROR");
  }
  assert.equal(snapshot(s.root), before);
  assert.equal((await s.signed("GET", `/control/pull/${good}?leaseId=${leaseId}`)).status, 200); // control
});

test("S2 a symbolic link in place of a store file leads nowhere", async (t) => {
  for (const name of ["state.json", "audit.ndjson", ".store.lock", ".mrxr_store", "pending_archive_revocations.json", "enc", "key"]) {
    const r = rig(t);
    const { ingestId } = await r.stage("a");
    const victim = join(r.dir, "victim");
    real.writeFileSync(victim, "precious");
    const path = name.length === 3 ? join(r.clips, `${ingestId}.${name}`) : join(r.root, name);
    r.store.close();
    real.rmSync(path, { force: true });
    real.symlinkSync(victim, path);
    try {
      r.start();
      await r.stage("b");
      r.withdraw("a");
      r.now += 2 * DAY;
      r.store.sweepExpired();
    } catch {} // refusing to start is fine as well
    assert.equal(real.readFileSync(victim, "utf8"), "precious", name);
    assert.deepEqual(filesWith(r.root, "precious"), [], name);
  }
});

test("S2b a clips folder replaced by a link after the start is not used", async (t) => {
  const r = rig(t);
  const elsewhere = join(r.dir, "elsewhere");
  real.mkdirSync(elsewhere);
  real.renameSync(r.clips, r.clips + ".old");
  real.symlinkSync(elsewhere, r.clips);
  assert.equal(await verdict(() => r.stage()), "IO_ERROR"); // flushing the folder does not follow links
  assert.deepEqual(real.readdirSync(elsewhere), []);
});

test("S3 the startup sweep overwrites a foreign file through a hard link", (t) => {
  const r = rig(t);
  const letter = join(r.dir, "letter.txt");
  real.writeFileSync(letter, "precious");
  real.linkSync(letter, join(r.clips, `${id()}.enc`));
  r.restart();
  const kept = real.readFileSync(letter, "utf8") === "precious";
  finding(t, "S3", "Low", kept, "a file outside the store, hard-linked into clips/ under a clip's name, is filled with zeros at the next start");
});

test("S4 a named pipe in place of a store file hangs the process", (t) => {
  const r = rig(t);
  r.store.close();
  const ready = child("start().close();", childInput(r));
  assert.equal(ready.status, 0, ready.stderr); // control: the same child finishes
  const path = join(r.root, "state.json");
  real.rmSync(path, { force: true });
  assert.equal(cp.spawnSync("mkfifo", [path]).status, 0);
  const stuck = child("start().close();", childInput(r), { wait: 1500 });
  finding(t, "S4", "Low", stuck.signal === null, "the start waits for ever on a named pipe called state.json");
});

test("S5 files and folders are private from the first moment, even with umask 000", async (t) => {
  const umask = process.umask(0);
  t.after(() => process.umask(umask));
  const modes = [];
  const look = (path) => modes.push([path, real.lstatSync(path).mode & 0o777]);
  swap(t, fs, {
    openSync: (openSync) => (path, flags, mode) => {
      const created = typeof flags === "number" && flags & real.constants.O_CREAT && !real.existsSync(path);
      const fd = openSync(path, flags, mode);
      if (created) look(path);
      return fd;
    },
    mkdirSync: (mkdirSync) => (path, how) => {
      const created = !real.existsSync(path);
      const result = mkdirSync(path, how);
      if (created) look(path);
      return result;
    },
  });
  const r = rig(t);
  await r.stage("a");
  await r.puller.pullAndAck(r.store);
  await r.stage("b");
  r.withdraw("b");
  assert.ok(modes.length > 20);
  assert.deepEqual(modes.filter(([, mode]) => mode & 0o077), []);
});

test("S6a replaced versions of state.json keep the second key share of a deleted clip", async (t) => {
  const r = rig(t);
  const { ingestId } = await r.stage();
  const sealed = r.store.getClipState(ingestId).shredShareSealed;
  // An open file still shows its blocks after the store has deleted or replaced it.
  const watch = (name) => {
    const fd = real.openSync(join(r.root, name), "r");
    t.after(() => real.closeSync(fd));
    const size = real.fstatSync(fd).size;
    return () => {
      const bytes = Buffer.alloc(size);
      real.readSync(fd, bytes, 0, size, 0);
      return bytes;
    };
  };
  const [state, enc, key] = ["state.json", `clips/${ingestId}.enc`, `clips/${ingestId}.key`].map(watch);
  const backup = { keyBytes: key(), encBytes: enc() }; // for example a copy of clips/ only
  assert.equal((await r.puller.pullAndAck(r.store)).ack.state, "NUKED");
  for (const read of [enc, key]) assert.ok(read().every((byte) => byte === 0)); // control: these two were wiped
  const kept = typeof sealed === "string" && state().includes(sealed);
  let opened = false;
  if (kept) {
    const bytes = Buffer.from(sealed, "hex");
    const wrap = st.hkdfSha256(r.salt, Buffer.alloc(0), Buffer.from("mirrxor/v2/shred-share"), 32);
    const share = st.aeadOpen(wrap, bytes.subarray(0, 12), Buffer.from(`mirrxor/v2/shred|${ingestId}`), bytes.subarray(12));
    const plain = await r.puller.decryptAndVerify({
      ingestId, ...backup, expectedCiphertextSha256: sha(backup.encBytes), expectedPlaintextSha256: sha(CLIP),
      shredShareWrapped: st.wrapDekX25519(share, r.puller.x25519Pub, `${ingestId}|shred`).toString("hex"),
    });
    opened = plain.equals(CLIP);
  }
  finding(t, "S6a", "Medium", !kept, `.enc and .key are overwritten before deletion, state.json is not. The replaced version still holds the share, and with a copy of clips/, the salt and the puller's key it opens the deleted clip (${opened ? "done here" : "failed here"})`);
});

test("S6b a crash leaves a state file with key shares that no one deletes", async (t) => {
  const r = rig(t);
  r.store.close();
  const crash = child(
    `const store = start(); store.recoverOnStartup(); const rename = fs.renameSync; let n = 0;
     fs.renameSync = (from, to) => { if (to.endsWith("state.json") && ++n === 2) process.kill(process.pid, "SIGKILL"); return rename(from, to); };
     syncBuiltinESMExports(); await store.stageClip(Buffer.from(input.clip, "base64"), { subHash: input.person, tokenIat: input.now });`,
    childInput(r),
  );
  assert.equal(crash.signal, "SIGKILL", crash.stderr);
  r.start();
  const [clip] = r.store.listStaged();
  const sealed = r.store.getClipState(clip.ingestId).shredShareSealed;
  assert.equal((await r.puller.pullAndAck(r.store)).ack.state, "NUKED");
  r.now += 30 * DAY;
  r.restart();
  const left = filesWith(r.root, sealed ?? "no share in this version", person("a")).map((path) => path.slice(r.root.length + 1).replace(/[0-9a-f]{16}/, "…"));
  finding(t, "S6b", "Medium", left.length === 0, `30 days and one restart after the deletion, ${left.join(", ") || "nothing"} still holds the key share and the person's ID`);
});

const darwin = { skip: process.platform !== "darwin" && "the check is for macOS only" };

test("S7a a volume without ownership passes if the path is typed in other letter case", darwin, async (t) => {
  const r = rig(t);
  const folder = scratch(t, "volume");
  const other = folder.toUpperCase();
  if (!real.existsSync(other)) return t.skip("this volume distinguishes upper and lower case");
  if (!st.isVolumeIgnoringOwnership(folder)) {
    const lines = `/dev/disk1s1 on / (apfs, sealed, local, read-only, journaled)\n/dev/disk9s1 on ${real.realpathSync(folder)} (apfs, local, nodev, nosuid, journaled, noowners)\n`;
    swap(t, cp, { execFileSync: (run) => (file, ...rest) => (file.endsWith("mount") ? lines : run(file, ...rest)) });
  }
  const start = (root) => verdict(() => new st.EphemeralStagingStore(join(root, "stage"), r.settings({ allowIgnoredOwnership: false })).close());
  assert.equal(await start(folder), "INVALID_CONFIG"); // control: refused as documented
  const result = await start(other);
  finding(t, "S7a", "Medium", result !== "accepted", "the same folder is refused as written by macOS and accepted in capitals");
});

test("S7b the volume check passes when mount fails", darwin, async (t) => {
  const r = rig(t);
  let asked = 0;
  swap(t, cp, { execFileSync: () => () => (asked++, assert.fail("ETIMEDOUT")) });
  const result = await verdict(() => new st.EphemeralStagingStore(join(r.dir, "second"), r.settings({ allowIgnoredOwnership: false })).close());
  const depends = asked > 0;
  finding(t, "S7b", "Medium", !(depends && result === "accepted"), "if /sbin/mount fails or needs more than two seconds, the volume counts as safe");
});

test("S7c the puller writes plain clips to a volume without ownership", darwin, async (t) => {
  const folder = scratch(t, "volume");
  if (!st.isVolumeIgnoringOwnership(folder)) {
    const lines = `/dev/disk9s1 on ${real.realpathSync(folder)} (apfs, local, nodev, nosuid, journaled, noowners)\n`;
    swap(t, cp, { execFileSync: (run) => (file, ...rest) => (file.endsWith("mount") ? lines : run(file, ...rest)) });
  }
  const result = await verdict(() => new st.OfflinePuller(join(folder, "archive")));
  finding(t, "S7c", "Medium", result !== "accepted", "the store refuses such a volume for encrypted clips, the archive with the plain clips does not");
});

test("S8 plain clip bytes never reach the disk through the new route", async (t) => {
  const s = await studio(t);
  const marks = [24, 2000, CLIP.length - 40].map((at) => CLIP.subarray(at, at + 24));
  let bad = 0;
  swap(t, fs, {
    writeSync: (write) => (fd, buffer, ...rest) => {
      if (marks.some((mark) => Buffer.from(buffer).includes(mark))) bad++;
      return write(fd, buffer, ...rest);
    },
  });
  assert.equal((await s.upload(token("a"))).status, 201);
  const damaged = Buffer.from(CLIP);
  damaged[damaged.length - 5] ^= 1;
  assert.equal((await s.upload(token("a"), damaged)).status, 415);
  await raw(s.port, Buffer.concat([Buffer.from(`POST /ingest HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer ${token("a")}\r\nContent-Type: ${MIME}\r\nContent-Length: 99999\r\n\r\n`), CLIP]), { wait: 100 });
  assert.equal(bad, 0);
  assert.deepEqual(filesWith(s.root, ...marks), []);
  assert.equal((await s.upload(token("a"), CLIP, "video/mp4")).status, 201);
  assert.equal(filesWith(s.root, ...marks).length, 1); // control: the old route stores the bytes as they are, and the search finds them
});

// ---------------------------------------------------------------------------
// P: crashes, full disks, the lock, order of events and the clock
// ---------------------------------------------------------------------------

const writes = (path, flags) => typeof flags === "number" && (flags & (real.constants.O_CREAT | real.constants.O_WRONLY | real.constants.O_RDWR)) !== 0;
const live = (r) => Object.values(r.store._state.clips).filter((clip) => clip.state !== "NUKED");

/** Stop the store at the n-th change to a file. From then on no file function works, as after a kill. */
function stopAt(t, n) {
  const stop = { count: 0, hit: false };
  const guard = (changes) => (run) => (...args) => {
    if (!stop.hit && changes(...args) && ++stop.count === n) stop.hit = true;
    if (stop.hit) throw fault("STOPPED");
    return run(...args);
  };
  const names = ["writeSync", "renameSync", "unlinkSync", "linkSync", "ftruncateSync", "mkdirSync", "chmodSync"];
  stop.undo = swap(t, fs, { openSync: guard(writes), ...Object.fromEntries(names.map((name) => [name, guard(() => true)])) });
  return stop;
}

const STEPS = {
  upload: { act: (r) => r.stage("a") },
  lease: { before: ["a"], act: (r) => r.store.leaseNext() },
  "pull and receipt": { before: ["a"], act: (r) => r.puller.pullAndAck(r.store) },
  withdrawal: { before: ["a", "a", "b"], act: (r) => r.withdraw("a") },
  expiry: { before: ["a", "a"], act: (r) => ((r.now += DAY), r.store.sweepExpired()) },
};

test("P1 the store recovers from a stop at every single change to a file", async (t) => {
  quick(t);
  const points = {};
  let leftovers = 0;
  for (const [name, { before = [], act }] of Object.entries(STEPS)) {
    for (let n = 1; ; n++) {
      const r = rig(t);
      for (const who of before) await r.stage(who);
      const stop = stopAt(t, n);
      try {
        await act(r);
      } catch {}
      stop.undo();
      if (!stop.hit) {
        points[name] = n - 1;
        break;
      }
      const at = `${name}, stopped at change ${n}`;
      r.restart(); // must not throw
      assert.equal(r.store.verifyAudit().ok, true, at);
      const names = live(r).flatMap(({ ingestId }) => [`${ingestId}.enc`, `${ingestId}.key`]).sort();
      assert.deepEqual(r.files(), names, `${at}: files and list differ`);
      if (r.store._state.revokedSubAt[person("a")] !== undefined) {
        assert.ok(live(r).every((clip) => clip.subHash !== person("a")), `${at}: a saved withdrawal was not finished`);
        assert.ok(r.store.listPendingArchiveRevocations().length > 0, at);
      }
      leftovers += real.readdirSync(r.root).some((file) => file.endsWith(".part"));
      r.now += 200; // past any lease
      for (const { ingestId } of live(r)) {
        real.rmSync(join(r.archive, `${ingestId}.mrxr`), { force: true }); // see W4c
        assert.equal((await r.puller.pullAndAck(r.store, ingestId)).ack.state, "NUKED", `${at}: clip cannot be opened`);
      }
      r.store.close();
      real.rmSync(r.dir, { recursive: true });
      if (n % 10 === 0) collect();
    }
  }
  t.diagnostic(`stops per step: ${JSON.stringify(points)}, ${leftovers} of them left a temporary state file (S6b)`);
  assert.ok(Object.values(points).every((count) => count >= 3));
});

/** From the n-th write on, the disk is full. Deleting and renaming still work. */
function fullAt(t, n) {
  const disk = { count: 0, hit: false };
  const guard = (uses) => (run) => (...args) => {
    if (uses(...args) && ++disk.count >= n) {
      disk.hit = true;
      throw fault("ENOSPC");
    }
    return run(...args);
  };
  disk.undo = swap(t, fs, { openSync: guard((path, flags) => writes(path, flags) && (flags & real.constants.O_EXCL) !== 0), writeSync: guard(() => true) });
  return disk;
}

test("P2a an upload that fails on a full disk leaves nothing", async (t) => {
  quick(t);
  const results = new Set();
  for (let n = 1; ; n++) {
    const r = rig(t);
    const disk = fullAt(t, n);
    const result = await verdict(() => r.stage());
    disk.undo();
    if (!disk.hit) break;
    results.add(result);
    for (const when of ["at once", "after a restart"]) {
      assert.equal(r.files().length, result === "accepted" ? 2 : 0, `write ${n} ${when}: ${result}`);
      assert.equal(live(r).length, result === "accepted" ? 1 : 0, `write ${n} ${when}: ${result}`);
      assert.equal(r.store.verifyAudit().ok, true);
      r.restart();
    }
  }
  assert.deepEqual([...results].sort(), ["INSUFFICIENT_STORAGE", "accepted"]); // the last write only repeats what is already saved
});

/** One bad write to audit.ndjson. */
function badLogLine(t, how) {
  let log = -1;
  let done = false;
  const undo = swap(t, fs, {
    openSync: (openSync) => (path, flags, mode) => {
      const fd = openSync(path, flags, mode);
      if (String(path).endsWith("audit.ndjson") && writes(path, flags)) log = fd;
      return fd;
    },
    writeSync: (write) => (fd, buffer, offset, length) => {
      if (how !== "torn" || fd !== log) return write(fd, buffer, offset, length);
      if (offset > 0) throw ((done = true), fault("ENOSPC"));
      return write(fd, buffer, offset, length >> 1);
    },
    fsyncSync: (fsync) => (fd) => {
      if (how === "not flushed" && fd === log && !done) throw ((done = true), fault("EIO"));
      return fsync(fd);
    },
  });
  return () => (undo(), assert.ok(done));
}

for (const how of ["torn", "not flushed"]) {
  test(`${how === "torn" ? "P2b" : "P2c"} a log line that is ${how} breaks the log and the next start`, async (t) => {
    const r = rig(t);
    const undo = badLogLine(t, how);
    assert.notEqual(await verdict(() => r.stage("a")), "accepted");
    undo(); // the disk is fine again
    await r.stage("b");
    await r.stage("c");
    const log = await verdict(() => r.store.verifyAudit());
    r.store.close();
    r.now += 30 * DAY;
    const start = await verdict(() => r.start());
    finding(t, how === "torn" ? "P2b" : "P2c", "Medium", log === "accepted" && start === "accepted", `one log line was ${how}. Two uploads later the check says ${log}, the next start says ${start}, and 30 days later ${r.files().length} clip files are still there`);
  });
}

test("P2d on a full disk neither a withdrawal nor a receipt deletes the clip", async (t) => {
  const seen = [];
  for (const act of ["withdrawal", "receipt"]) {
    const r = rig(t);
    await r.stage("a");
    const lease = r.store.leaseNext();
    const disk = fullAt(t, 1);
    const result = await verdict(() => {
      try {
        return act === "receipt" ? r.store.ackDelete(r.receipt(lease)) : r.withdraw("a");
      } catch (error) {
        throw error.code === "ENOSPC" ? new st.StorageQuotaError("") : error;
      }
    });
    disk.undo();
    seen.push([act, result, r.files().length]);
  }
  finding(t, "P2d", "Medium", seen.every(([, , files]) => files === 0), seen.map(([act, result, files]) => `${act}: ${result}, ${files} clip files left`).join(". ") + ". Both save a file before they delete");
});

test("P3a after a reboot, another program with the old process number blocks the store", async (t) => {
  // Part 1: an ordinary stop leaves the lock file behind.
  const dir = scratch(t, "stop");
  const root = join(dir, "in");
  real.mkdirSync(root, { mode: 0o700 });
  const keys = new st.OfflinePuller(join(dir, "archive"), SHARED_VOLUME);
  const app = cp.spawn(process.execPath, ["--single-threaded", join(TARGET, "server.mjs")], {
    stdio: "ignore",
    env: {
      ...process.env, PUBLIC_ORIGIN: ORIGIN, STUDIO_INGEST_SHARED_SECRET: SECRET, STUDIO_INGEST_DIR: root, STUDIO_INGEST_PORT: "0", STUDIO_CONTROL_SOCKET: join(root, "s"),
      STUDIO_MRXR_PULLER_X25519_PUB_HEX: keys.x25519Pub.toString("hex"), STUDIO_MRXR_PULLER_ED25519_PUB_HEX: keys.ed25519Pub.toString("hex"),
      STUDIO_MRXR_AUDIT_SALT_HEX: "ab".repeat(32), STUDIO_MRXR_ALLOW_IGNORED_OWNERSHIP: "1",
    },
  });
  const ended = new Promise((done) => app.once("exit", done));
  assert.ok(await until(() => real.existsSync(join(root, "s"))), "the receiver did not start");
  app.kill("SIGTERM");
  await ended;
  const left = real.existsSync(join(root, "mrxr_staging", ".store.lock"));
  // Part 2: the lock is from before the last boot, and its number is in use again: by process 1, or by the new receiver itself.
  const results = [];
  let files = 0;
  for (const pid of [1, process.pid]) {
    const r = rig(t);
    await r.stage();
    r.store.close();
    const createdAt = Math.floor(Date.now() - uptime() * 1000 - HOUR * 1000);
    real.writeFileSync(join(r.root, ".store.lock"), JSON.stringify({ createdAt, nonce: id(), pid }) + "\n");
    r.now += 30 * DAY;
    results.push(await verdict(() => r.start()));
    files += r.files().length;
  }
  finding(t, "P3a", "High", results.every((result) => result === "accepted") && files === 0, `a normal stop ${left ? "leaves" : "removes"} .store.lock. If its process number belongs to another program after a reboot, the start says ${results[0]}. If the receiver gets its own old number again, as in a container, it says ${results[1]}. 30 days later ${files} clip files of two uploads are still there`);
});

test("P3b a lock file that was never filled blocks the store for good", async (t) => {
  const r = rig(t);
  await r.stage();
  r.store.close();
  const disk = fullAt(t, 2); // the empty file can still be created, its content cannot
  const first = await verdict(() => r.start());
  disk.undo();
  assert.notEqual(first, "accepted");
  r.now += 30 * DAY;
  const start = await verdict(() => r.start());
  finding(t, "P3b", "Medium", start === "accepted" && r.files().length === 0, `a start on a full disk fails and leaves an empty .store.lock. With space again, the start says ${start}, and ${r.files().length} clip files stay`);
});

test("P3c two starts at once on an old lock both win", async (t) => {
  const other = await load("ephemeral_store.mjs", "?another-process"); // own memory, like a second process
  const r = rig(t);
  r.store.close();
  const gone = cp.spawnSync(process.execPath, ["-e", ""]).pid;
  real.writeFileSync(join(r.root, ".store.lock"), JSON.stringify({ pid: gone, nonce: id(), createdAt: 1 }));
  let second = null;
  let entered = false;
  swap(t, fs, {
    renameSync: (rename) => (from, to) => {
      if (!entered && from.endsWith(".store.lock")) {
        entered = true; // the first has seen that the old process is gone, and is now overtaken by the second
        second = new other.EphemeralStagingStore(r.root, r.settings());
      }
      return rename(from, to);
    },
  });
  let first = null;
  try {
    first = new st.EphemeralStagingStore(r.root, r.settings());
  } catch {}
  t.after(() => (first?.close(), second?.close()));
  finding(t, "P3c", "Medium", !(first && second), "both stores hold the lock and write the same folder");
});

test("P3d a closed store still writes", async (t) => {
  const r = rig(t);
  const old = r.store;
  const upload = r.stage("a"); // being checked while the receiver closes
  old.close();
  const next = r.start();
  const result = await verdict(() => upload);
  const known = result === "accepted" ? Object.keys(next._state.clips).length : 0;
  finding(t, "P3d", "Low", result !== "accepted" || known === 1, `an upload that is still being checked during close() is ${result} after the lock is gone, and the next store knows ${known} of its clips while ${r.files().length} files lie in clips/`);
});

test("P4 a refused start leaves expired clips on the disk", async (t) => {
  const causes = {
    "salt changed": (r) => (r.salt = crypto.randomBytes(32)),
    "log line damaged": (r) => {
      const path = join(r.root, "audit.ndjson");
      real.writeFileSync(path, real.readFileSync(path, "utf8").replace('"seq":1,', '"seq":7,'));
    },
    "state edited": (r) => {
      const path = join(r.root, "state.json");
      real.writeFileSync(path, real.readFileSync(path, "utf8").replace('"v":2', '"v":3'));
    },
  };
  const seen = [];
  for (const [name, damage] of Object.entries(causes)) {
    const r = rig(t);
    await r.stage("a");
    await r.stage("b");
    r.store.close();
    damage(r);
    r.now += 30 * DAY;
    const result = await verdict(() => r.start());
    seen.push([name, result, r.files().length]);
  }
  finding(t, "P4", "Medium", seen.every(([, , files]) => files === 0), `30 days after the uploads: ${seen.map(([name, result, files]) => `${name}, ${result}, ${files} clip files`).join("; ")}`);
});

test("P5a one clip that cannot be deleted stops a withdrawal for all the others", async (t) => {
  const r = rig(t);
  const clips = [await r.stage("a"), await r.stage("a"), await r.stage("a")];
  const stuck = join(r.clips, `${clips[0].ingestId}.enc`);
  real.rmSync(stuck);
  real.mkdirSync(stuck); // cannot be unlinked as a file
  const result = await verdict(() => {
    try {
      return r.withdraw("a");
    } catch (error) {
      throw new st.EphemeralStoreError(500, error.code, "");
    }
  });
  const handed = r.store.leaseNext(clips[1].ingestId) ?? r.store.leaseNext(clips[2].ingestId);
  finding(t, "P5a", "Medium", handed === null, `with one undeletable clip, the withdrawal ends with ${result}, and another clip of the same person is still handed out`);
});

test("P5b a clip whose deletion failed once is never tried again", async (t) => {
  const r = rig(t);
  const { ingestId } = await r.stage("a");
  const lease = r.store.leaseNext();
  const denied = (run) => (path, ...rest) => {
    if (String(path).endsWith(`${ingestId}.enc`) && (rest.length === 0 || writes(path, rest[0]))) throw fault("EPERM");
    return run(path, ...rest);
  };
  const undo = swap(t, fs, { openSync: denied, unlinkSync: denied });
  assert.throws(() => r.store.ackDelete(r.receipt(lease)), /EPERM/);
  undo(); // from here on, deleting would work
  r.now += 30 * DAY;
  r.store.sweepExpired();
  const withdrawal = r.withdraw("a");
  const kept = r.files();
  finding(t, "P5b", "Medium", kept.length === 0, `after one failed deletion the clip is in state ${r.store.getClipState(ingestId).state}. 30 days later the sweeper has skipped it, a withdrawal deletes ${withdrawal.nukedCount} clips, and ${kept.length} file with the full ciphertext is still there`);
});

test("P5c nobody is told when a clip outlives its limit", async (t) => {
  let now = 1_800_000_000;
  const s = await studio(t, {}, { clock: () => now });
  const { ingestId } = await s.store.stageClip(CLIP, { subHash: person("a"), tokenIat: now });
  const stuck = join(s.clips, `${ingestId}.enc`);
  real.rmSync(stuck);
  real.mkdirSync(stuck);
  now += 30 * DAY;
  assert.equal(s.store.sweepExpired().deleteFailures, 1); // the return value goes to a timer that ignores it
  const [health, audit] = [await call(s.port, { path: "/healthz" }), await s.signed("POST", "/control/audit/verify")];
  assert.throws(() => s.store.verifyAudit({ now }), /AUDIT_TTL_VIOLATION/); // control: the check exists, the route does not use it
  finding(t, "P5c", "Medium", health.status !== 200 || audit.status !== 200, `a clip 29 days over its limit: /healthz says ${health.text}, the audit route says ok with ${audit.json?.audit?.openStaged} open clip`);
});

test("P6 receipt, withdrawal and expiry in every order delete once", async (t) => {
  quick(t);
  const acts = {
    receipt: (r, receipt) => r.store.ackDelete(receipt),
    withdrawal: (r) => r.withdraw("a"),
    expiry: (r) => ((r.now += 2 * DAY), r.store.sweepExpired()),
  };
  const names = Object.keys(acts);
  for (const first of names) for (const second of names) for (const third of names) {
    const r = rig(t);
    const { ingestId } = await r.stage("a");
    const receipt = r.receipt(r.store.leaseNext());
    const results = [];
    for (const name of [first, second, third]) results.push(await verdict(() => acts[name](r, receipt)));
    const order = `${first}, ${second}, ${third}: ${results}`;
    assert.ok(results.every((result) => result === "accepted" || result === "GONE"), order);
    assert.equal(results[0], "accepted", order);
    assert.deepEqual(r.files(), [], order);
    const log = real.readFileSync(join(r.root, "audit.ndjson"), "utf8").trim().split("\n").map((line) => JSON.parse(line));
    assert.deepEqual(log.map((line) => line.event), ["STAGED", "NUKED"], order);
    assert.equal(r.store.getClipState(ingestId).reason, { receipt: "PULLED_VERIFIED", withdrawal: "USER_REVOKED", expiry: "TTL_EXPIRED" }[first], order);
    assert.equal(r.store.verifyAudit().ok, true, order);
  }
});

test("P6b two receipts, a withdrawal and a pull over HTTP at the same moment", async (t) => {
  const s = await studio(t);
  await s.upload(token("a"));
  const lease = (await s.signed("POST", "/control/lease")).json.lease;
  const receipt = JSON.stringify(s.puller.buildSignedReceipt(lease));
  const send = () => s.signed("POST", "/control/ack-delete", receipt);
  const [one, two, pull] = await Promise.all([send(), send(), s.signed("GET", `/control/pull/${lease.ingestId}?leaseId=${lease.leaseId}`), s.withdraw("a")]);
  for (const { status } of [one, two, pull]) assert.ok([200, 410].includes(status), String(status));
  if (one.status === 200 && two.status === 200) assert.equal(Number(one.json.idempotent) + Number(two.json.idempotent), 1);
  assert.deepEqual(real.readdirSync(s.clips), []);
  assert.equal(s.store.verifyAudit().nukedCount, 1);
  assert.equal(s.store.verifyAudit().openStaged, 0);
});

test("P7 expiry is exact and leases do not extend the 72 hour cap", async (t) => {
  const r = rig(t, { ttlSec: 72 * HOUR, leaseTtlSec: HOUR });
  const start = r.now;
  await r.stage();
  for (r.now = start; r.now < start + 72 * HOUR; r.now += 1801) {
    r.store.leaseNext();
    assert.equal(r.files().length, 2, `gone after ${(r.now - start) / HOUR} h`);
  }
  r.now = start + 72 * HOUR - 1;
  r.store.sweepExpired();
  assert.equal(r.files().length, 2);
  r.now += 1;
  r.store.sweepExpired();
  assert.deepEqual(r.files(), []);
  // A clock that is set back while the store runs, at once and in small steps.
  for (const steps of [[-6], [-4, -4]]) {
    const q = rig(t);
    await q.stage();
    for (const step of steps) (q.now += step), q.store.sweepExpired();
    assert.deepEqual(q.files(), [], String(steps));
  }
});

test("P7c a clock set back between two runs goes unnoticed", async (t) => {
  quick(t);
  const r = rig(t);
  const start = r.now;
  await r.stage();
  for (r.now = start; r.now < start + 23 * HOUR; r.now += 60) r.store.sweepExpired(); // once a minute, as the receiver does
  r.store.close();
  r.now = start + 60; // almost a day back
  r.start();
  const kept = r.files().length;
  r.now += 23 * HOUR;
  r.store.sweepExpired();
  finding(t, "P7c", "Medium", kept === 0, `the clock went back 23 hours while the store was off. ${kept} clip files stayed, and ${r.files().length} were still there 46 hours after an upload with a limit of 24`);
});

test("P7d one short jump of the clock destroys every later upload", async (t) => {
  const r = rig(t);
  const start = r.now;
  r.now = start + 365 * DAY; // for one minute
  r.store.sweepExpired();
  r.now = start + 60;
  let lost = 0;
  for (let i = 0; i < 5; i++) {
    r.now += HOUR;
    assert.equal(await verdict(() => r.stage("a")), "accepted"); // the uploader is told that all is well
    r.now += 60;
    if (r.store.leaseNext() === null) lost++;
    r.restart();
  }
  finding(t, "P7d", "Medium", lost === 0, `after the clock was one year ahead for a minute, ${lost} of 5 later uploads were accepted and then deleted as CLOCK_ROLLBACK before the puller could get them, also after restarts`);
});

test("P8 deleted clips and withdrawals stay in state.json for ever", async (t) => {
  quick(t);
  const cost = async (r) => {
    let spent = 0;
    for (const who of ["warm-up", "one", "two"]) {
      gc();
      const start = process.cpuUsage();
      await r.stage(who);
      const { user, system } = process.cpuUsage(start);
      if (who !== "warm-up") spent += user + system;
    }
    return spent / 2000;
  };
  const r = rig(t);
  const { ingestId } = await r.stage("a");
  r.withdraw("a");
  const fresh = await cost(rig(t));
  // Shortcut: copies of the one real tombstone instead of real uploads. The report also has the figures for 10,000.
  const tombstone = r.store.getClipState(ingestId);
  for (let i = 0; i < Number(process.env.STUDIO_INGEST_AUDIT_TOMBSTONES || 1000); i++) {
    const copy = id();
    r.store._state.clips[copy] = { ...tombstone, ingestId: copy };
  }
  await r.stage("b"); // saves them
  collect();
  r.now += 365 * DAY;
  r.store.sweepExpired();
  r.restart();
  const entries = Object.keys(r.store._state.clips).length;
  const full = await cost(r);
  const size = real.statSync(join(r.root, "state.json")).size / MIB;
  const known = filesWith(r.root, person("a")).length > 0;
  finding(t, "P8a", "Low", entries < 100, `one year later all ${entries} deleted clips are still listed. state.json has ${size.toFixed(1)} MiB, and an upload costs ${full.toFixed(0)} ms of CPU time instead of ${fresh.toFixed(0)}`);
  finding(t, "P8b", "Low", !known, "one year after the withdrawal, state.json still holds the person's ID");
});

// ---------------------------------------------------------------------------
// W: withdrawal of consent, from the web app to the archived copy
// ---------------------------------------------------------------------------

test("W1a nothing in the web app can tell the studio about a withdrawal", (t) => {
  const web = join(TARGET, "../../webapp");
  const code = ["lib", "api", "public"].filter((name) => real.existsSync(join(web, name))).flatMap((name) => filesWith(join(web, name), "studio-revoke"));
  assert.ok(filesWith(join(web, "lib"), '"studio",').length > 0 || GATE, "control: the upload token is issued there");
  finding(t, "W1a", "High", code.length > 0, "no file in webapp/ issues a studio-revoke token or calls /revoke. A person who withdraws consent there keeps every staged clip until it is pulled or expires");
});

test("W1b a browser cannot call /revoke", async (t) => {
  const s = await studio(t);
  const ask = (path) => call(s.port, { method: "OPTIONS", path, headers: { Origin: ORIGIN, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type" } });
  assert.equal((await ask("/ingest")).headers["access-control-allow-origin"], ORIGIN); // control
  const answer = await ask("/revoke");
  finding(t, "W1b", "Low", answer.status === 204 && answer.headers["access-control-allow-origin"] === ORIGIN, `the browser's question before POST /revoke gets ${answer.status} and no CORS header`);
});

test("W2a a withdrawal from a slow clock leaves the old upload token valid", async (t) => {
  const s = await studio(t);
  const bearer = token("a");
  assert.equal((await s.withdraw("a", Math.floor(Date.now() / 1000) - 5)).status, 200);
  const after = await s.upload(bearer);
  const known = await s.upload(token("b"));
  assert.equal(known.status, 201); // control
  finding(t, "W2a", "Medium", after.status === 403, `the withdrawal is confirmed with 200. Its time is five seconds behind the upload token, and the next upload with that token gets ${after.status}. The signed time of the withdrawal token itself is not used`);
});

test("W2b a withdrawal time in milliseconds locks the person out for good", async (t) => {
  const s = await studio(t);
  const answer = await s.withdraw("a", Date.now());
  const now = Date.now;
  Date.now = () => now() + 365 * DAY * 1000;
  t.after(() => (Date.now = now));
  const later = await s.upload(token("a")); // consent given again, new token, one year later
  finding(t, "W2b", "Medium", answer.status === 400 || later.status === 201, `Date.now() as revokedAt gets ${answer.status}. One year later a fresh token still gets ${later.status} ${later.json?.code}`);
});

test("W3 a withdrawal during an upload wins", async (t) => {
  const s = await studio(t);
  const bearer = token("a");
  const socket = net.connect(s.port, "127.0.0.1");
  let answer = "";
  socket.on("data", (part) => (answer += part));
  socket.write(`POST /ingest HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer ${bearer}\r\nContent-Type: ${MIME}\r\nContent-Length: ${CLIP.length}\r\n\r\n`);
  socket.write(CLIP.subarray(0, 100));
  await pause(30);
  assert.equal((await s.withdraw("a")).status, 200);
  socket.write(CLIP.subarray(100));
  await new Promise((done) => socket.once("close", done));
  assert.match(answer, /^HTTP\/1\.1 403/);
  // The same while the clip is being checked, and with both times in the same second.
  const checking = s.store.stageClip(CLIP, { subHash: person("b"), tokenIat: 1000 });
  s.store.revoke({ subHash: person("b"), revokedAt: 1000 });
  assert.equal(await verdict(() => checking), "USER_REVOKED");
  assert.deepEqual(real.readdirSync(s.clips), []);
});

/** Everything the puller can do about a deletion order: its normal cycle, and applyRevocations() if a fix adds it. */
async function runPuller(puller, store) {
  await verdict(() => puller.pullAndAck(store));
  await puller.applyRevocations?.(store.listPendingArchiveRevocations());
}

test("W4a the archived copy of a withdrawn person stays", async (t) => {
  const r = rig(t);
  await r.stage("a");
  const { archivePath } = await r.puller.pullAndAck(r.store);
  r.withdraw("a");
  const orders = r.store.listPendingArchiveRevocations();
  assert.equal(orders.length, 1); // the order exists
  await runPuller(r.puller, r.store);
  const kept = real.existsSync(archivePath);
  finding(t, "W4a", "High", !kept, "the order to delete is written and offered to the puller, but no code carries it out. The plain clip stays in the archive");
});

test("W4b after a restart the puller no longer knows whose clip it is", async (t) => {
  const r = rig(t);
  await r.stage("a");
  const { archivePath, subRef } = await r.puller.pullAndAck(r.store);
  const next = new st.OfflinePuller(r.archive, { x25519Priv: r.puller._x25519Priv, ed25519Seed: r.puller._ed25519Seed, clock: () => r.now, ...SHARED_VOLUME });
  r.withdraw("a");
  await runPuller(next, r.store);
  const kept = real.existsSync(archivePath);
  const trace = filesWith(r.archive, subRef).length > 0 || real.readdirSync(r.archive).some((name) => name.includes(subRef));
  finding(t, "W4b", "High", !kept, `the link between clip and person is kept in memory only (${next.archivedSubRefs?.size ?? 0} entries after a restart, ${trace ? "a" : "no"} trace on disk), so an order can no longer be matched`);
});

test("W4c a lost connection leaves a plain copy that nobody tracks", async (t) => {
  const r = rig(t);
  const { ingestId } = await r.stage("a");
  const cut = { leaseNext: (...args) => r.store.leaseNext(...args), pullClip: (...args) => r.store.pullClip(...args), ackDelete: () => assert.fail("ECONNRESET") };
  await assert.rejects(r.puller.pullAndAck(cut), /ECONNRESET/);
  const copy = join(r.archive, `${ingestId}.mrxr`);
  const again = [];
  for (let i = 0; i < 3 && r.store.getClipState(ingestId).state !== "NUKED"; i++) {
    r.now += 130;
    again.push(await verdict(() => r.puller.pullAndAck(r.store)));
  }
  r.withdraw("a");
  await runPuller(r.puller, r.store);
  const kept = real.existsSync(copy);
  finding(t, "W4c", "High", !kept && again.at(-1) !== "INVALID_CLIP", `the clip was archived and the receipt got lost. Later pulls end with ${again.join(", ")}, because the file exists. After the withdrawal the store says ${r.store.getClipState(ingestId).reason}, and the plain copy is still in the archive`);
});

test("W4d a damaged order file counts as empty", async (t) => {
  const r = rig(t);
  const { ingestId } = await r.stage("a");
  await r.puller.pullAndAck(r.store);
  r.store.revoke({ subHash: person("a"), revokedAt: r.now, ingestId }); // delete this one clip, also from the archive
  assert.equal(r.store.listPendingArchiveRevocations().length, 1);
  real.truncateSync(join(r.root, "pending_archive_revocations.json"), 20);
  const orders = async () => {
    const result = await verdict(() => r.store.listPendingArchiveRevocations());
    return result === "accepted" ? r.store.listPendingArchiveRevocations().length : result;
  };
  const damaged = await orders();
  r.restart();
  const later = await orders();
  finding(t, "W4d", "Medium", damaged !== 0 && later !== 0, `after the file was cut off, the puller is told that there are ${damaged} orders, and after a restart ${later}. No error is raised`);
});

test("W5 a restored backup brings deleted clips and old consent back", async (t) => {
  const r = rig(t);
  const [a] = [await r.stage("a"), await r.stage("b")];
  const issued = r.now;
  const backup = join(r.dir, "backup");
  real.cpSync(join(r.root, "state.json"), join(backup, "state.json"));
  real.cpSync(r.clips, join(backup, "clips"), { recursive: true });
  r.now += 10;
  await r.puller.pullAndAck(r.store, a.ingestId); // deleted after the pull
  r.withdraw("b");
  assert.deepEqual(r.files(), []);
  r.store.close();
  real.cpSync(backup, r.root, { recursive: true });
  const start = await verdict(() => r.start());
  const back = start === "accepted" ? live(r).length : 0;
  const old = start === "accepted" ? await verdict(() => r.stage("b", issued)) : start;
  const log = start === "accepted" ? r.store.verifyAudit() : null;
  finding(t, "W5", "Medium", back === 0 && old !== "accepted", `state.json and clips/ from before the deletion are accepted. ${back} deleted clips are offered again, and an upload with the withdrawn token is ${old}. The log lists ${log?.nukedCount} deletions, which nobody compares`);
});

test("W6 a damaged state file forgets withdrawals", async (t) => {
  const r = rig(t);
  const issued = r.now;
  r.now += 5;
  r.withdraw("a");
  assert.equal(await verdict(() => r.stage("a", issued)), "USER_REVOKED"); // control
  r.store.close();
  real.truncateSync(join(r.root, "state.json"), 40);
  r.start();
  const orders = r.store.listPendingArchiveRevocations().length;
  const result = await verdict(() => r.stage("a", issued));
  finding(t, "W6", "Medium", result === "USER_REVOKED", `after state.json was cut off, the upload token from before the withdrawal is ${result}, although the order file still holds ${orders} entry for this person`);
});

// ---------------------------------------------------------------------------
// V: validator
// ---------------------------------------------------------------------------

test("V1 a bomb of 256 MiB is stopped early, on both Node paths and over HTTP", async (t) => {
  const packer = createDeflateRaw({ level: 9 });
  const zeros = Buffer.alloc(MIB);
  const parts = [];
  packer.on("data", (part) => parts.push(part));
  for (let i = 0; i < 256; i++) if (!packer.write(zeros)) await new Promise((next) => packer.once("drain", next));
  await new Promise((done) => packer.end(done));
  const payload = Buffer.concat(parts);
  const file = Buffer.concat([CLIP.subarray(0, 40), payload]);
  file.writeUInt32LE(payload.length, 32);
  assert.ok((256 * MIB) / file.length > 900);
  const s = await studio(t);
  collect();
  const peak = () => process.resourceUsage().maxRSS / 1024;
  const before = Math.max(peak(), process.memoryUsage().rss / MIB);
  assert.notEqual(await verdict(() => mrxr.validateMrxr(file)), "accepted");
  assert.equal(await verdict(() => mrxr.inflateRawBounded(payload, 5808)), "DECOMPRESSION_BOMB");
  assert.equal(await verdict(() => mrxr.inflateRawBounded(payload, 5808, null, { useWebStream: true })), "DECOMPRESSION_BOMB");
  assert.equal((await s.upload(token("a"), file)).status, 415);
  assert.ok(peak() - before < 32, `peak memory grew by ${peak() - before} MiB`);
  assert.deepEqual(real.readdirSync(s.clips), []);
});

test("V2 extreme numbers in every field are refused", async () => {
  const two = await encode({ frames: 2 });
  const header = { version: [4, 1], profile: [5, 1], flags: [6, 1], keyframeInterval: [7, 1], frameCount: [8, 4], fps: [12, 4], chunkCount: [16, 4] };
  const chunk = { index: [24, 4], frames: [28, 2], reserved: [30, 2], compressedBytes: [32, 4], checksum: [36, 4] };
  const fine = (name, value) => (name === "flags" && value % 2 === 1 && value < 16) || (name === "keyframeInterval" && value >= 2 && value <= 60) || (name === "fps" && value >= 15000 && value <= 60000);
  let tried = 0;
  for (const [name, [at, size]] of Object.entries({ ...header, ...chunk })) {
    const original = two.readUIntLE(at, size);
    for (const value of [0, 1, 2, 3, 15, 16, 59, 60, 61, 255, 1800, 1801, 14999, 15000, 60000, 60001, 65535, 2 ** 24, 2 ** 31 - 1, 2 ** 31, 2 ** 32 - 1, original + 1]) {
      if (value >= 256 ** size) continue;
      const file = Buffer.from(two);
      file.writeUIntLE(value, at, size);
      if (at < 20) file.writeUInt32LE(mrxr.crc32(file, 0, 20), 20);
      const results = [await verdict(() => mrxr.validateMrxr(file)), await verdict(() => mrxr.decodeMrxr(file))];
      const expected = value === original || fine(name, value);
      assert.equal(results[0] === "accepted", expected, `${name}=${value}: ${results[0]}`);
      assert.equal(results[1], results[0], `${name}=${value}`);
      tried++;
    }
  }
  assert.ok(tried > 150);
});

test("V3 every cut and every foreign byte is refused", async () => {
  for (let at = 0; at < CLIP.length; at++) {
    if (at % 250 === 0) gc(); // every call reserves about 350 KB
    assert.notEqual(await verdict(() => mrxr.validateMrxr(CLIP.subarray(0, at))), "accepted", `cut at ${at}`);
  }
  const extra = Buffer.from([0x5a]);
  for (let at = 0; at <= CLIP.length; at += at < 60 || at > CLIP.length - 20 ? 1 : 13) {
    if (at % 10 === 0) gc();
    assert.notEqual(await verdict(() => mrxr.validateMrxr(Buffer.concat([CLIP.subarray(0, at), extra, CLIP.subarray(at)]))), "accepted", `byte at ${at}`);
    if (at >= 40) assert.notEqual(await verdict(() => mrxr.validateMrxr(insert(CLIP, at, extra))), "accepted", `byte at ${at}, length adjusted`);
  }
});

test("V3b megabytes of foreign data fit between deflate blocks", async (t) => {
  const file = padded(Buffer.from([0xf8, 0, 0, 0xff, 0xff])); // five free bits in every empty block
  const result = await verdict(() => mrxr.validateMrxr(file));
  finding(t, "V3b", "Low", result !== "accepted", `a one-frame clip of ${(CLIP.length / 1024).toFixed(1)} KiB is accepted at ${(file.length / MIB).toFixed(1)} MiB with ${((file.length - CLIP.length) / 8 / MIB).toFixed(1)} MiB of hidden data`);
});

test("V5 the background tile may show the eyes or the mouth", async (t) => {
  const seen = [];
  for (const [name, rect] of [["eyes", [16384, 25232, 32768, 4587]], ["mouth", [19660, 45875, 26214, 6553]]]) {
    seen.push([name, await verdict(() => encode({ rects: [...RECTS.slice(0, 3), rect] }))]);
  }
  assert.equal(await verdict(() => encode({ rects: [RECTS[3], ...RECTS.slice(1)] })), "INVALID_ROI_RECTS"); // control: a forehead tile over the eyes is refused
  finding(t, "V5", "Medium", seen.every(([, result]) => result !== "accepted"), `background tile over the ${seen.map(([name, result]) => `${name}: ${result}`).join(", over the ")}. Only the other three tiles are checked against those bands`);
});

test("V6 hostile JSON bodies are refused and change nothing", async (t) => {
  const s = await studio(t);
  await s.upload(token("a"));
  const deep = (depth) => "[".repeat(depth) + "]".repeat(depth);
  const send = (body) => call(s.port, { method: "POST", path: "/revoke", body, headers: { Authorization: `Bearer ${token("a", "studio-revoke", 30)}`, "Content-Type": "application/json" } });
  const bodies = [
    '{"revokedAt":1,"revokedAt":2}', '{"revokedAt":1,"__proto__":{"polluted":1}}', '{"revokedAt":1,"constructor":{}}', '{"revokedAt":1,"revoked\\u0041t":2}', '{"revokedAt":"1"}', '{"revokedAt":null}',
    '{"revokedAt":1e999}', '{"revokedAt":NaN}', "[]", "null", "1", '""', "{}", "{", '{"revokedAt":1}x', '{"revokedAt":1,}', Buffer.from('{"revokedAt":1,"ingestId":"\xff"}', "latin1"), deep(500),
  ];
  for (const body of bodies) assert.equal((await send(body)).status, 400, String(body).slice(0, 50));
  for (const body of ['{"ingestId":1}', '{"__proto__":{"ingestId":null}}', "[]", "null", deep(30_000), '{"ingestId":null,"ingestId":null}']) {
    assert.equal((await s.signed("POST", "/control/lease", body)).status, 400, body.slice(0, 50));
  }
  for (const body of ["{", deep(30_000), "[]", "null", '{"__proto__":{"v":2}}']) {
    assert.ok([400, 403].includes((await s.signed("POST", "/control/ack-delete", body)).status), body.slice(0, 50));
  }
  assert.equal({}.polluted, undefined);
  assert.equal(s.store.listStaged().length, 1);
});

// ---------------------------------------------------------------------------
// B: the old upload routes
// ---------------------------------------------------------------------------

test("B1 old routes and tokens reach nothing of the new store", async (t) => {
  const s = await studio(t);
  const { json: up } = await s.upload(token("a"));
  const old = await s.upload(token("a"), "raw video", "video/mp4");
  assert.deepEqual([old.status, Object.keys(old.json).sort()], [201, ["ingestId", "ok", "sha256"]]);
  const numbers = JSON.stringify({ estimatedBpm: 72, source: "watch", studioIngestId: up.ingestId });
  assert.equal((await s.upload(token("a"), numbers, "application/json")).status, 201);
  const store = snapshot(join(s.root, "mrxr_staging"));
  const folder = snapshot(join(s.root, person("a")));
  for (const secret of [up.ingestId + ".enc", "wrappedDekHex", "shredShareSealed"]) assert.deepEqual(filesWith(join(s.root, person("a")), secret), []);

  // Tokens work only for their own purpose.
  const post = (path, bearer, body = '{"revokedAt":1}', type = "application/json") => call(s.port, { method: "POST", path, body, headers: { Authorization: `Bearer ${bearer}`, "Content-Type": type } });
  assert.equal((await post("/revoke", token("a"))).status, 401);
  assert.equal((await post("/ingest", token("a", "studio-revoke", 30), CLIP, MIME)).status, 401);
  for (const purpose of ["session", "state", "mrxr", "studio-pull", ""]) assert.equal((await post("/ingest", token("a", purpose), CLIP, MIME)).status, 401, purpose);
  assert.equal((await post("/ingest", token("a", "studio", 601), CLIP, MIME)).status, 401);
  assert.equal((await post("/revoke", token("a", "studio-revoke", 31))).status, 401);
  assert.equal((await post("/ingest", token("a", "studio", 600, { numericTraceOptIn: true }), CLIP, MIME)).status, 403);
  // Nothing can be read, listed or deleted through the public listener.
  for (const [method, path] of [["GET", "/ingest"], ["GET", `/ingest/${up.ingestId}`], ["GET", `/${person("a")}/${old.json.ingestId}.mp4`], ["DELETE", "/ingest"], ["PUT", "/ingest"], ["GET", "/revoke"], ["GET", "/mrxr_staging/state.json"], ["POST", "/ingest/"], ["POST", "/ingest?x"], ["TRACE", "/ingest"]]) {
    const { status, text } = await call(s.port, { method, path, headers: { Authorization: `Bearer ${token("a")}` } });
    assert.ok([400, 404, 405].includes(status), `${method} ${path}: ${status}`);
    assert.ok(!text.includes(up.ingestId));
  }
  assert.equal(snapshot(join(s.root, "mrxr_staging")), store);
  // The new store leaves the old files alone, also when it deletes.
  assert.equal((await s.withdraw("a")).json.nukedCount, 1);
  assert.equal(snapshot(join(s.root, person("a"))), folder);
});

test("B2 raw video is still accepted after a withdrawal", async (t) => {
  const s = await studio(t);
  const bearer = token("a");
  assert.equal((await s.withdraw("a", Math.floor(Date.now() / 1000) + 1)).status, 200);
  assert.equal((await s.upload(bearer)).status, 403); // control: the new format is refused
  const { status } = await s.upload(bearer, "raw video", "video/mp4");
  const kept = real.existsSync(join(s.root, person("a"))) ? real.readdirSync(join(s.root, person("a"))).length : 0;
  finding(t, "B2", "High", status === 403, `after a confirmed withdrawal the same token gets 403 for a region clip and ${status} for a raw video. ${kept} plain video is stored without a time limit`);
});

test("B3 STUDIO_MRXR_ONLY=true leaves raw video on", async (t) => {
  const only = await studio(t, { STUDIO_MRXR_ONLY: "1" });
  assert.equal((await only.upload(token("a"), "raw video", "video/mp4")).status, 415); // control
  const seen = [];
  for (const value of ["true", "yes", "on", " 1"]) {
    try {
      const s = await studio(t, { STUDIO_MRXR_ONLY: value });
      seen.push((await s.upload(token("a"), "raw video", "video/mp4")).status);
      await s.app.close();
    } catch (error) {
      if (!(error instanceof st.ConfigError)) throw error;
      seen.push("start refused");
    }
  }
  finding(t, "B3", "Medium", !seen.includes(201), `raw video with STUDIO_MRXR_ONLY set to true, yes, on and " 1": ${seen.join(", ")}`);
});

// ---------------------------------------------------------------------------
// Rows that need a real disk image. Only with STUDIO_INGEST_AUDIT_IMAGES=1 on macOS, no admin rights needed.
// ---------------------------------------------------------------------------

const images = { skip: !IMAGES && "set STUDIO_INGEST_AUDIT_IMAGES=1 on macOS" };

/** A fresh disk image of its own, mounted in the scratch folder. */
function image(t, kind, megabytes) {
  const dir = real.mkdtempSync(join(process.env.TMPDIR || tmpdir(), "audit-image-"));
  const file = join(dir, "disk.dmg");
  const mount = join(dir, "mnt");
  const run = (command, ...args) => cp.execFileSync(command, args, { encoding: "utf8", timeout: 20_000, stdio: ["ignore", "pipe", "pipe"] });
  let device = null;
  let mounted = false;
  const detach = () => {
    if (mounted) run("/sbin/umount", mount);
    mounted = false;
    if (device) run("/usr/bin/hdiutil", "detach", "-quiet", device);
    device = null;
  };
  t.after(() => (detach(), real.rmSync(dir, { recursive: true, force: true }))); // in this order
  real.mkdirSync(mount);
  run("/usr/bin/hdiutil", "create", "-quiet", "-size", `${megabytes}m`, "-fs", kind, "-volname", "audit", file);
  const disks = run("/usr/bin/hdiutil", "attach", "-nomount", file).split("\n").map((line) => line.trim().split(/\s+/)[0]).filter((name) => name?.startsWith("/dev/"));
  device = disks[0];
  run("/sbin/mount", "-t", kind === "APFS" ? "apfs" : "hfs", "-o", "nobrowse,owners", disks.at(-1), mount);
  mounted = true;
  return { file, mount, detach };
}

/** A rig whose staging folder lies on the image. */
function rigOn(t, disk) {
  const r = rig(t);
  r.store.close();
  r.root = join(disk.mount, "stage");
  r.clips = join(r.root, "clips");
  r.start();
  return r;
}

test("S6c the second key share of a deleted clip stays in the raw blocks of an APFS volume", images, async (t) => {
  const disk = image(t, "APFS", 40);
  const r = rigOn(t, disk);
  const { ingestId } = await r.stage("a");
  const sealed = r.store.getClipState(ingestId).shredShareSealed;
  const [enc, key] = ["enc", "key"].map((name) => real.readFileSync(join(r.clips, `${ingestId}.${name}`)));
  const control = { unlinked: crypto.randomBytes(enc.length), wiped: crypto.randomBytes(enc.length) };
  for (const [name, bytes] of Object.entries(control)) {
    const fd = real.openSync(join(disk.mount, name), "w");
    real.writeSync(fd, bytes);
    real.fsyncSync(fd);
    real.closeSync(fd);
  }
  assert.equal((await r.puller.pullAndAck(r.store)).ack.state, "NUKED");
  assert.deepEqual(r.files(), []);
  real.unlinkSync(join(disk.mount, "unlinked"));
  st.shredAndUnlink(join(disk.mount, "wiped"));
  r.store.close();
  disk.detach();
  // One block of each, since a file may be scattered. The image is read in windows that overlap.
  const wanted = { ciphertext: enc.subarray(0, 4096), "key file": key.subarray(0, 4096), "sealed second share": Buffer.from(sealed ?? ""), "file only unlinked": control.unlinked.subarray(0, 4096), "file overwritten first": control.wiped.subarray(0, 4096) };
  const found = Object.fromEntries(Object.keys(wanted).map((name) => [name, false]));
  const view = Buffer.alloc(MIB);
  const fd = real.openSync(disk.file, "r");
  for (let at = 0; real.readSync(fd, view, 0, MIB, at) > 0; at += MIB - 4096) {
    for (const [name, bytes] of Object.entries(wanted)) if (bytes.length && view.includes(bytes)) found[name] = true;
  }
  real.closeSync(fd);
  t.diagnostic(`found in the raw image: ${JSON.stringify(found)}`);
  finding(t, "S6c", "Medium", !found["sealed second share"], `after deletion, unmount and detach, the raw image holds: ${Object.entries(found).filter(([, yes]) => yes).map(([name]) => name).join(", ")}. It no longer holds: ${Object.entries(found).filter(([, yes]) => !yes).map(([name]) => name).join(", ")}`);
});

for (const kind of ["APFS", "HFS+"]) {
  test(`${kind === "APFS" ? "P2e" : "P2f"} a really full ${kind} volume`, images, async (t) => {
    const disk = image(t, kind, 24);
    const r = rigOn(t, disk);
    await r.stage("a");
    await r.stage("b");
    const lease = r.store.leaseNext();
    const ballast = [];
    for (const size of [MIB, 65536, 4096, 512]) {
      for (let i = 0; i < 4000; i++) {
        const path = join(disk.mount, `fill-${size}-${i}`);
        try {
          real.writeFileSync(path, Buffer.alloc(size, 1));
          ballast.push(path);
        } catch {
          real.rmSync(path, { force: true });
          break;
        }
      }
    }
    const attempt = async (act) => {
      try {
        await act();
        return "done";
      } catch (error) {
        return error.code;
      }
    };
    const rows = {};
    rows.upload = await attempt(() => r.stage("c"));
    rows.withdrawal = await attempt(() => r.withdraw(lease.ingestId === Object.keys(r.store._state.clips)[0] ? "b" : "a"));
    rows.receipt = await attempt(() => r.store.ackDelete(r.receipt(lease)));
    rows["clip files left"] = r.files().length;
    rows["log check"] = await verdict(() => r.store.verifyAudit());
    r.store.close();
    rows["start on the full disk"] = await verdict(() => r.start());
    for (const path of ballast) real.rmSync(path, { force: true });
    r.store.close();
    rows["start with space again"] = await verdict(() => r.start());
    rows["log check then"] = rows["start with space again"] === "accepted" ? await verdict(() => r.store.verifyAudit()) : "-";
    t.diagnostic(`${kind}: ${JSON.stringify(rows)}`);
    assert.notEqual(rows.upload, "done");
    r.store.close();
    const safe = rows["clip files left"] === 0 && rows["start with space again"] === "accepted" && rows["log check then"] === "accepted";
    finding(t, kind === "APFS" ? "P2e" : "P2f", "Medium", safe, `${kind}, really full: ${Object.entries(rows).map((row) => row.join(": ")).join(", ")}`);
  });
}
