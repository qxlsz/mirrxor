import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import { createHash } from "node:crypto";
import {
  parseHealth,
  correlate,
  shortcut,
  maxBytes,
} from "../public/correlation.js";
import { dispatch } from "../lib/router.mjs";

const base = Date.parse("2026-01-01T00:00:00Z");
const stamp = (ms) => ({ mono: 100 + ms, wall: base + ms });
const session = {
  start: stamp(0),
  end: stamp(30000),
  windows: [
    { ...stamp(20000), bpm: 80 },
    { ...stamp(30000), bpm: 90 },
  ],
};
const sample = (offset, bpm = 75) => ({ timestampMs: base + offset, bpm });

test("delayed samples use inclusive boundaries, closest midpoint and signed differences", () => {
  const r = correlate(
    session,
    [-1, 0, 0, 16000, 30000, 30001].map((t) => sample(t)),
    "desk",
  );
  assert.deepEqual(
    r.pairs.map((p) => p.difference),
    [5, 15, 15],
  );
  assert.equal(r.count, 3);
  assert.equal(r.mean, 35 / 3);
  assert.equal(r.cadence, 15);
  assert.equal(
    correlate({ ...session, windows: [] }, [sample(0)], "desk").mean,
    null,
  );
  assert.throws(() =>
    correlate(
      { ...session, end: { wall: base + 35000, mono: 30100 } },
      [],
      "desk",
    ),
  );
});
for (const [profile, cadence, label] of [
  ["workout", 5, "5 s"],
  ["desk", 30, "30 s"],
  ["oura", 300, "5 min"],
]) {
  test(profile + " source and measured cadence", () => {
    const result = correlate(
      { ...session, end: stamp(300000) },
      [sample(0), sample(cadence * 1000)],
      profile,
    );
    assert.equal(result.cadence, cadence);
    assert.ok(result.source.includes(label));
  });
}
test("Shortcut contains only ISO boundaries and imports timestamped rows", () => {
  const u = new URL(shortcut(session));
  assert.deepEqual(
    [...u.searchParams],
    [
      ["name", "MirrXor Watch Sync"],
      ["input", "text"],
      ["text", "2026-01-01T00:00:00.000Z\n2026-01-01T00:00:30.000Z"],
    ],
  );
  assert.deepEqual(
    parseHealth("2026-01-01T00:00:00Z,75\n2026-01-01T00:00:05Z,76"),
    [sample(0), sample(5000, 76)],
  );
});
test("Health Connect nested JSON and quoted CSV preserve offsets", () => {
  assert.deepEqual(
    parseHealth(
      JSON.stringify({
        records: [
          {
            type: "HeartRateRecord",
            samples: [{ time: base, beatsPerMinute: 75 }],
          },
        ],
      }),
    ),
    [sample(0)],
  );
  assert.deepEqual(
    parseHealth('time,beatsPerMinute\n"2025-12-31T16:00:00-08:00",75'),
    [sample(0)],
  );
});
test("Apple XML excludes nonpulse records, invalid units, missing zones and oversized input", () => {
  const tag =
    '<Record type="HKQuantityTypeIdentifierHeartRate" startDate="2025-12-31 16:00:00 -0800" value="75" unit="count/min"/>';
  assert.deepEqual(
    parseHealth(
      "<HealthData>" +
        tag +
        tag.replace("HeartRate", "Steps") +
        tag.replace("count/min", "kg") +
        "</HealthData>",
    ),
    [sample(0)],
  );
  assert.throws(() => parseHealth("2025-12-31 16:00:00,75"));
  assert.throws(() => parseHealth("a".repeat(maxBytes + 1)));
});

const origin = "https://mirrxor.com";
async function fixture(t) {
  const env = {
    PUBLIC_ORIGIN: origin,
    OURA_CLIENT_ID: "client",
    OURA_CLIENT_SECRET: "private",
    UPSTASH_REDIS_REST_URL: "https://mock.test",
    UPSTASH_REDIS_REST_TOKEN: "redis-pass",
  };
  const store = new Map(),
    commands = [],
    calls = [];
  const mock = createServer(async (req, res) => {
    let raw = "";
    for await (const part of req) raw += part;
    const send = (data) => res.end(JSON.stringify(data));
    if (req.url === "/") {
      const command = JSON.parse(raw);
      commands.push(command);
      const [verb, key, value] = command;
      if (verb === "SET") {
        store.set(key, value);
        return send({ result: "OK" });
      }
      const seed = store.get(key);
      store.delete(key);
      return send({ result: seed ?? null });
    }
    calls.push({
      url: req.url,
      body: new URLSearchParams(raw),
      auth: req.headers.authorization,
    });
    if (req.url === "/oauth/token")
      return send({
        access_token: "secret-token",
        expires_in: 3600,
        refresh_token: "unused",
      });
    if (req.headers.authorization !== "Bearer secret-token") {
      res.statusCode = 401;
      return res.end();
    }
    send({
      data: [-1, 0, 30000, 30001].map((ms) => ({
        timestamp: new Date(base + ms).toISOString(),
        bpm: 75,
        extra: "unneeded",
      })),
    });
  });
  mock.listen(0, "127.0.0.1");
  await once(mock, "listening");
  t.after(() => {
    mock.close();
    mock.closeAllConnections();
  });
  const transport = (input, init) => {
    const url = new URL(input);
    if (
      !["https://mock.test", "https://api.ouraring.com"].includes(url.origin) ||
      init.redirect !== "error"
    )
      throw Error();
    return fetch(
      "http://127.0.0.1:" + mock.address().port + url.pathname + url.search,
      init,
    );
  };
  async function call(path, cookie = "", body, headers = {}) {
    const result = { headers: {} };
    const req = {
      method: body ? "POST" : "GET",
      url: "/api/oura/" + path,
      headers: {
        host: "mirrxor.com",
        origin,
        "x-forwarded-proto": "https",
        cookie,
        "content-type": "application/json",
        ...headers,
      },
      body,
    };
    const res = {
      setHeader(k, v) {
        result.headers[k] = v;
      },
      writeHead(code, h) {
        result.code = code;
        Object.assign(result.headers, h);
        return this;
      },
      end(raw) {
        if (raw) result.data = JSON.parse(raw);
      },
    };
    await dispatch(req, res, { env, request: transport });
    return result;
  }
  return { call, commands, calls, env };
}
test("unconfigured Oura remains offline and serves only public installer metadata", async (t) => {
  const { call, env, commands } = await fixture(t);
  delete env.OURA_CLIENT_ID;
  env.PUBLIC_MAC_DMG_URL = "https://example.org/mirror.dmg";
  env.PUBLIC_MAC_DMG_SHA256 = "a".repeat(64);
  const { data } = await call("auth");
  assert.deepEqual(data, {
    configured: false,
    linked: false,
    dmg: env.PUBLIC_MAC_DMG_URL,
    sha: env.PUBLIC_MAC_DMG_SHA256,
  });
  env.PUBLIC_MAC_DMG_URL = "javascript:alert(1)";
  assert.equal((await call("auth?start=1")).data.dmg, undefined);
  assert.deepEqual(commands, []);
});
test("PKCE binds state to browser, rejects replay and keeps secrets out of Redis and logs", async (t) => {
  const { call, commands, calls } = await fixture(t);
  const logs = [];
  for (const stream of [process.stdout, process.stderr])
    t.mock.method(stream, "write", (x) => {
      logs.push(String(x));
      return true;
    });
  const auth = await call("auth?start=1");
  const url = new URL(auth.headers.Location),
    params = url.searchParams;
  assert.equal(
    url.origin + url.pathname,
    "https://cloud.ouraring.com/oauth/authorize",
  );
  assert.equal(params.get("scope"), "heartrate");
  assert.equal(params.get("redirect_uri"), origin + "/api/oura/callback");
  assert.equal(params.get("code_challenge_method"), "S256");
  const flow = auth.headers["Set-Cookie"].split(";")[0];
  const path = "callback?code=one-time&state=" + params.get("state");
  assert.equal((await call(path)).code, 403);
  assert.equal(
    (await call(path.replace(params.get("state"), "a".repeat(43)), flow)).code,
    403,
  );
  assert.equal(calls.length, 0);
  const callback = await call(path, flow, undefined, {
    "sec-fetch-site": "cross-site",
  });
  assert.equal(callback.code, 303);
  assert.equal(callback.headers.Location, "/#oura");
  const token = callback.headers["Set-Cookie"][1];
  assert.match(
    token,
    /secret-token; Path=\/api\/oura; Secure; HttpOnly; SameSite=Lax; Max-Age=1800/,
  );
  assert.equal((await call(path, flow)).code, 403);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/oauth/token");
  const verifier = calls[0].body.get("code_verifier");
  assert.equal(
    createHash("sha256").update(verifier).digest("base64url"),
    params.get("code_challenge"),
  );
  assert.match(commands[0][1], /^mx:oura:/);
  assert.deepEqual(commands[0].slice(3), ["EX", 300, "NX"]);
  const status = await call("auth", token.split(";")[0]);
  assert.equal(status.data.linked, true);
  const serialized = JSON.stringify([logs, commands, status]);
  assert.doesNotMatch(serialized, /secret-token|private|one-time|unused/);
  for (const secret of [params.get("state"), flow, verifier])
    assert.ok(!serialized.includes(secret));
  assert.deepEqual(logs, []);
});
test("Oura proxy checks origin, duration, token and inclusive timestamps before returning minimal fields", async (t) => {
  const { call, calls } = await fixture(t);
  const token = "__Secure-mx-token=secret-token",
    range = { start: base, end: base + 30000 };
  assert.equal((await call("heartrate", "", range)).code, 401);
  assert.equal(
    (await call("heartrate", token, range, { origin: "https://evil.test" }))
      .code,
    403,
  );
  assert.equal(
    (await call("heartrate", token, { ...range, end: base + 1800001 })).code,
    400,
  );
  assert.equal(calls.length, 0);
  const result = await call("heartrate", token, range);
  assert.deepEqual(result.data, { samples: [sample(0), sample(30000)] });
  assert.match(calls[0].url, /^\/v2\/usercollection\/heartrate\?/);
  assert.equal(calls[0].auth, "Bearer secret-token");
  assert.doesNotMatch(calls[0].url, /secret-token/);
  const expired = await call("heartrate", "__Secure-mx-token=expired", range);
  assert.equal(expired.code, 401);
  assert.match(expired.headers["Set-Cookie"], /Max-Age=0/);
});
test("Disconnect is same-origin POST only and expires both cookies", async (t) => {
  const { call } = await fixture(t);
  assert.equal((await call("disconnect")).code, 405);
  assert.equal(
    (await call("disconnect", "", {}, { origin: "https://evil.test" })).code,
    403,
  );
  const result = await call("disconnect", "", {});
  assert.equal(result.data.linked, false);
  assert.equal(result.headers["Set-Cookie"].length, 2);
  for (const field of result.headers["Set-Cookie"])
    assert.match(
      field,
      /=; Path=\/api\/oura; Secure; HttpOnly; SameSite=Lax; Max-Age=0/,
    );
});
