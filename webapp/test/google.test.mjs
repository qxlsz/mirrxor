import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { createServer, request } from "node:http";
import { tmpdir } from "node:os";
import { setTimeout as delay } from "node:timers/promises";
import { join } from "node:path";
import {
  mkdtempSync,
  statSync,
  readdirSync,
  readFileSync,
  rmSync,
} from "node:fs";
import { dispatch } from "../lib/router.mjs";
import { summarize } from "../public/account.mjs";
import { sign } from "../lib/signed.mjs";
import { receiver } from "../../tools/studio_ingest/server.mjs";

const origin = "https://mirrxor.com";
const env = {
  PUBLIC_ORIGIN: origin,
  GOOGLE_CLIENT_ID: "client",
  GOOGLE_CLIENT_SECRET: "private-google",
  UPSTASH_REDIS_REST_URL: "https://redis.invalid",
  UPSTASH_REDIS_REST_TOKEN: "private-redis",
  STUDIO_INGEST_URL: "https://studio.example/ingest",
  STUDIO_INGEST_SHARED_SECRET: "s".repeat(48),
};
const flags = { numericTraceOptIn: true, replayVideoOptIn: false };
const sample = {
  estimatedBpm: 72,
  wearableBpm: 75,
  source: "watch",
  note: "after walking",
  trace: { durationSec: 20, samples: 60, coverage: 0.9 },
};
const hash = (s, format = "base64url") =>
  createHash("sha256").update(s).digest(format);

test("review draft excludes prior sessions, manual references and unaligned Watch readings", () => {
  const reading = (source, time, bpm) => ({
    source,
    timestampMs: time,
    received: time,
    bpm,
  });
  const rows = [reading("webcam", 999, 80), reading("manual", 2000, 100)];
  assert.equal(summarize(rows, 1000, 6000), null);
  rows.push(reading("webcam", 2000, 72), reading("watch", 4001, 95));
  assert.equal(summarize(rows, 1000, 6000).wearableBpm, undefined);
  rows.push(reading("watch", 2000, 75));
  assert.deepEqual(summarize(rows, 1000, 6000), {
    estimatedBpm: 72,
    wearableBpm: 75,
    source: "watch",
    trace: { durationSec: 5, samples: 1, coverage: 0.2 },
  });
  assert.equal(summarize(rows, 1000, 1806000), null);
});

test("dashboard feedback aliases share authenticated consent and history", async (t) => {
  const { call, login } = await fixture(t);
  await login();
  assert.equal((await call("/api/feedback/report", sample)).status, 403);
  assert.deepEqual(
    (await call("/api/feedback/consent", flags)).data.consent,
    flags,
  );
  const { record } = (await call("/api/feedback/report", sample)).data;
  const result = await call("/api/feedback/guidance");
  assert.equal(result.status, 200);
  assert.deepEqual(result.data.records, [record]);
  assert.deepEqual(result.data, (await call("history")).data);
});
async function listen(t, server) {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  return "http://127.0.0.1:" + server.address().port;
}

// Local REST double. Mirror the two atomic Redis transactions.
function execute(db, [verb, script, count, key, arg, notes, op, value]) {
  if (verb === "SET") {
    assert.equal(key, "EX");
    assert.equal(arg, 600);
    assert.equal(notes, "NX");
    db.set(script, count);
    return "OK";
  }
  assert.equal(verb, "EVAL");
  const raw = db.get(key);
  if (count === 1) {
    if (!raw || JSON.parse(raw).binding !== arg) return 0;
    db.delete(key);
    return JSON.parse(raw).verifier;
  }
  assert.equal(count, 3);
  const consent = raw ?? JSON.stringify({ ...flags, numericTraceOptIn: false });
  if (op === "consent") {
    const f = JSON.parse(value);
    if (!f.numericTraceOptIn) {
      db.delete(arg);
      db.delete(notes);
    }
    if (f.numericTraceOptIn || f.replayVideoOptIn) db.set(key, value);
    else db.delete(key);
    return value;
  }
  if (!["history", "submit"].includes(op)) return consent;
  if (!JSON.parse(consent).numericTraceOptIn) return 0;
  if (op === "history") return [db.get(arg) || [], db.get(notes) || []];
  assert.match(script, /LTRIM',history,0,49/);
  db.set(arg, [value, ...(db.get(arg) || [])].slice(0, 50));
  return 1;
}

async function fixture(t) {
  const db = new Map();
  let challenge,
    exchanges = 0;
  const upstream = await listen(
    t,
    createServer(async (req, res) => {
      let data = "";
      for await (const chunk of req) data += chunk;
      const send = (value) => res.end(JSON.stringify(value));
      if (req.url === "/redis.invalid/") {
        assert.equal(req.headers.authorization, "Bearer private-redis");
        return send({ result: execute(db, JSON.parse(data)) });
      }
      if (req.url === "/oauth2.googleapis.com/token") {
        exchanges++;
        const p = new URLSearchParams(data);
        assert.equal(hash(p.get("code_verifier")), challenge);
        assert.equal(p.get("client_secret"), env.GOOGLE_CLIENT_SECRET);
        assert.equal(
          p.get("redirect_uri"),
          origin + "/api/auth/google/callback",
        );
        assert.equal(p.get("code"), "grant");
        return send({ access_token: "private-access", id_token: "untrusted" });
      }
      assert.equal(req.url, "/openidconnect.googleapis.com/v1/userinfo");
      assert.equal(req.headers.authorization, "Bearer private-access");
      send({
        sub: "private-id",
        email_verified: true,
        email: "tester@example.org",
        name: "Tester",
      });
    }),
  );
  const mock = (url, opts) =>
    fetch(upstream + "/" + String(url).slice(8), opts);
  let session = "";
  async function call(op, body, headers = {}, config = env) {
    let status, data;
    const out = {};
    const res = {
      setHeader(k, v) {
        out[k] = v;
      },
      writeHead(n, h) {
        status = n;
        Object.assign(out, h);
        return this;
      },
      end(s) {
        if (s) data = JSON.parse(s);
      },
    };
    const prefix = ["history", "submit"].includes(op)
      ? "/api/feedback/"
      : "/api/auth/google/";
    await dispatch(
      {
        url: op.startsWith("/") ? op : prefix + op,
        body,
        method: body === undefined ? "GET" : "POST",
        headers: {
          host: "mirrxor.com",
          "x-forwarded-proto": "https",
          cookie: session,
          origin,
          "content-type": "application/json",
          ...headers,
        },
      },
      res,
      { env: config, request: mock },
    );
    return { status, data, out };
  }
  async function login() {
    const start = await call("login");
    assert.equal(start.status, 303);
    const p = new URL(start.out.Location).searchParams;
    assert.equal(p.get("scope"), "openid email profile");
    assert.equal(p.get("code_challenge_method"), "S256");
    challenge = p.get("code_challenge");
    const cookie = start.out["Set-Cookie"].split(";")[0];
    const path = "callback?code=grant&state=" + p.get("state");
    assert.equal(
      (await call(path + "&code=duplicate", undefined, { cookie })).status,
      400,
    );
    assert.equal((await call(path, undefined, { cookie: "" })).status, 400);
    assert.equal(
      (
        await call(path, undefined, {
          cookie: "__Host-mx_flow=" + "x".repeat(43),
        })
      ).status,
      400,
    );
    assert.equal(
      (
        await call(path.replace(p.get("state"), "y".repeat(43)), undefined, {
          cookie,
        })
      ).status,
      400,
    );
    const callback = await call(path, undefined, {
      cookie,
      "sec-fetch-site": "cross-site",
    });
    assert.equal(callback.status, 303);
    assert.equal((await call(path, undefined, { cookie })).status, 400);
    assert.equal(exchanges, 1);
    const signed = callback.out["Set-Cookie"][1];
    assert.match(signed, /HttpOnly; Secure; SameSite=Lax/);
    session = signed.split(";")[0];
    const me = (await call("me")).data;
    assert.equal(me.user.id, hash("google:private-id"));
    assert.equal(me.user.email, "tester@example.org");
    assert.equal(me.ingestConfigured, true);
    assert.equal(me.consent.numericTraceOptIn, false);
    assert.equal(
      (await call("me", undefined, { cookie: session + "x" })).data.signedIn,
      false,
    );
    return me.user.id;
  }
  return { call, login, db };
}

test("Google sign-in, single-use browser-bound state, signed session and logout", async (t) => {
  const { call, login } = await fixture(t);
  for (const key of ["GOOGLE_CLIENT_SECRET", "GOOGLE_CLIENT_ID"])
    assert.equal(
      (await call("login", undefined, {}, { ...env, [key]: "" })).status,
      503,
    );
  assert.equal((await call("history")).status, 401);
  assert.equal(
    (await call("me", undefined, {}, { ...env, GOOGLE_CLIENT_ID: "" })).data
      .configured,
    false,
  );
  await login();
  assert.equal(
    (await call("consent", flags, { "x-mx-account": "different-user" })).status,
    401,
  );
  assert.equal(
    (await call("consent", flags, { origin: "https://other.invalid" })).status,
    403,
  );
  assert.match(
    (await call("logout", {})).out["Set-Cookie"],
    /mx_session=;.*Max-Age=0/,
  );
});

test("explicit consent, bounded feedback, rolling error, guidance and deletion", async (t) => {
  const { call, login, db } = await fixture(t);
  const id = await login();
  assert.equal((await call("submit", sample)).status, 403);
  assert.equal((await call("ingest-token", {})).status, 403);
  assert.equal(
    (await call("consent", { numericTraceOptIn: true })).status,
    400,
  );
  assert.deepEqual((await call("consent", flags)).data.consent, flags);
  for (const patch of [
    { video: "bytes" },
    { trace: [1] },
    { estimatedBpm: 400 },
    { note: "a".repeat(281) },
    { studioIngestId: "../" },
  ])
    assert.equal((await call("submit", { ...sample, ...patch })).status, 400);
  for (let i = 0; i < 51; i++)
    assert.equal(
      (await call("submit", { ...sample, wearableBpm: i === 50 ? null : 75 }))
        .status,
      201,
    );
  db.set("mx:guidance:" + id, ["Check lighting"]);
  const { records, summary, guidance } = (await call("history")).data;
  assert.equal(records.length, 50);
  assert.deepEqual(summary, {
    total: 50,
    paired: 49,
    coverage: 0.98,
    meanAbsoluteErrorBpm: 3,
  });
  assert.deepEqual(guidance, ["Check lighting"]);
  assert.equal(
    (await call("consent", { ...flags, numericTraceOptIn: false })).status,
    200,
  );
  assert.equal(db.size, 0);
  assert.equal((await call("history")).status, 403);
});

test("live Studio upload enforces bearer, opt-in, size, rate, private storage and quiet logs", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "mx-studio-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const url = await listen(t, receiver({ ...env, STUDIO_INGEST_DIR: dir }));
  const { call, login } = await fixture(t);
  let logs = "";
  for (const stream of [process.stdout, process.stderr])
    t.mock.method(stream, "write", (s) => {
      logs += String(s);
      return true;
    });
  const sub = await login();
  assert.deepEqual(await (await fetch(url + "/healthz")).json(), { ok: true });
  const post = (token, type = "video/mp4", body = "video") =>
    fetch(url + "/ingest", {
      method: "POST",
      headers: {
        origin,
        Authorization: "Bearer " + token,
        "Content-Type": type,
      },
      body,
    });
  await call("consent", flags);
  const numeric = (await call("ingest-token", {})).data.token;
  assert.equal((await post("")).status, 401);
  assert.equal(
    (await post(numeric.slice(0, -1) + (numeric.endsWith("A") ? "B" : "A")))
      .status,
    401,
  );
  assert.equal(
    (
      await post(
        sign(env.STUDIO_INGEST_SHARED_SECRET, "studio", { sub, ...flags }, -1),
      )
    ).status,
    401,
  );
  assert.equal((await post(numeric)).status, 403);
  assert.equal((await post(numeric, "application/json", "video")).status, 400);
  assert.equal(
    (await post(numeric, "application/json", JSON.stringify(sample))).status,
    201,
  );
  await call("consent", { ...flags, replayVideoOptIn: true });
  const token = (await call("ingest-token", {})).data.token;
  const oversized = await new Promise((resolve, reject) => {
    const req = request(
      url + "/ingest",
      {
        method: "POST",
        headers: {
          Authorization: "Bearer " + token,
          "Content-Type": "video/mp4",
          "Content-Length": 104857601,
        },
      },
      (res) => {
        res.resume();
        resolve(res.statusCode);
      },
    );
    req.on("error", reject);
    req.end();
  });
  assert.equal(oversized, 413);
  const response = await post(token);
  assert.equal(response.status, 201);
  const { ok, ingestId, sha256 } = await response.json();
  assert.ok(ok);
  assert.equal(sha256, hash("video", "hex"));
  const folder = join(dir, sub),
    file = join(folder, ingestId + ".mp4");
  assert.equal(statSync(folder).mode & 0o777, 0o700);
  assert.equal(statSync(file).mode & 0o777, 0o600);
  assert.equal(readFileSync(file, "utf8"), "video");
  assert.equal(
    (await call("submit", { ...sample, studioIngestId: ingestId })).status,
    201,
  );
  for (let i = 0; i < 2; i++)
    assert.equal((await post(token, "application/json", "bad")).status, 400);
  assert.equal((await post(token)).status, 429);
  assert.equal(readdirSync(folder).length, 2);
  t.mock.restoreAll();
  assert.equal(logs, "");
});

test("interrupted Studio requests never publish a receipt and clean up staging", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "mx-studio-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const url = await listen(t, receiver({ ...env, STUDIO_INGEST_DIR: dir }));
  const sub = hash("upload");
  const token = sign(
    env.STUDIO_INGEST_SHARED_SECRET,
    "studio",
    { sub, replayVideoOptIn: true },
    600,
  );
  const req = request(url + "/ingest", {
    method: "POST",
    headers: { Authorization: "Bearer " + token, "Content-Type": "video/mp4" },
  });
  req.on("error", () => {});
  req.write("partial");
  const files = () =>
    readdirSync(dir).length ? readdirSync(join(dir, sub)) : [];
  for (let i = 0; i < 100 && !files().length; i++) await delay(10);
  assert.match(files()[0], /\.part$/);
  req.destroy();
  for (let i = 0; i < 100 && files().length; i++) await delay(10);
  assert.deepEqual(files(), []);
});

test("feedback submit accepts up to 2048 B UTF-8 multilingual payloads while consent keeps 1024 B cap", async (t) => {
  const { call, login } = await fixture(t);
  await login();
  assert.equal((await call("consent", flags)).status, 200);
  const fullStats = {
    freshSec: 600,
    warmupSec: 20,
    withheldSec: 40,
    lostSec: 0,
    topWithholdCause: "weak signal",
    snrDb: 10.4,
    watchPairs: 120,
    maeBpm: 1.5,
    biasBpm: -0.3,
    modelName: "POS",
    fps: 29.97,
    captureMode: "raw_canvas",
    captureVerdict: "pass",
    captureWidth: 1280,
    captureHeight: 720,
    captureBppf: null,
    flickerStatus: "clear",
    flickerVetoCount: 0,
    flickerVfrDanger: false,
    flickerBgPatches: 4,
    cgPolicy: "calibrated",
    cgStatus: "ok",
    cgReason: "none",
    cgBgVisible: true,
    cgWindows: 25,
    cgFlaggedWindows: 0,
    cgGlowWindows: 0,
    trackerMode: "skin",
    trackerResets: 0,
  };
  for (const ch of ["த", "क", "好", "д", "ب"]) {
    const record = {
      ...sample,
      note: ch.repeat(180),
      studioIngestId: "a".repeat(32),
      stats: fullStats,
    };
    const bytes = Buffer.byteLength(JSON.stringify(record));
    assert.ok(bytes > 1024 && bytes <= 2048, `Expected 1024 < ${bytes} <= 2048`);
    assert.equal((await call("submit", record)).status, 201);
  }
  const oversized = { ...sample, note: "a".repeat(280), extra: "x".repeat(2000) };
  assert.equal((await call("submit", oversized)).status, 400);
  assert.equal(
    (await call("consent", { ...flags, pad: "x".repeat(1024) })).status,
    400,
  );
});
