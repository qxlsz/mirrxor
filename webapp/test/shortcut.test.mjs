import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { readFileSync, readdirSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { relay } from "../loopback.mjs";
import { classifyClockSkew, shortcutMemory } from "../lib/shortcut.mjs";

async function fixture(t, initialNow = Date.now()) {
  let now = initialNow;
  const clock = () => now;
  const server = relay({ shortcutStore: shortcutMemory(clock), clock });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const base = "http://127.0.0.1:" + server.address().port;
  const response = await fetch(base + "/api/shortcut/session", {
    method: "POST",
  });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  const session = await response.json();
  const { pushUrl, readToken, sessionId } = session;
  const poll =
    base +
    "/api/shortcut/poll?" +
    new URLSearchParams({ sessionId, readToken });
  const push = (body, headers = {}) =>
    fetch(pushUrl, {
      method: "POST",
      headers: {
        "Content-Type":
          typeof body === "string" ? "text/plain" : "application/json",
        ...headers,
      },
      body: typeof body === "string" ? body : JSON.stringify(body),
    });
  return { base, session, poll, push, expire: () => (now += 600001) };
}
const row = () => ({
  start: new Date(Date.now() - 1000).toISOString(),
  end: new Date().toISOString(),
  value: 72,
  unit: "count/min",
  source: "Apple Watch",
});

test("Shortcut capabilities separate reads and writes and atomically drain pending samples", async (t) => {
  const { session, poll, push } = await fixture(t);
  const { shortcutUrl, pushUrl, readToken, expiresAt } = session;
  assert.equal(
    shortcutUrl,
    "shortcuts://run-shortcut?name=MirrXor%20Watch%20Sync&input=text&text=" +
      encodeURIComponent(pushUrl),
  );
  assert.ok(!shortcutUrl.includes(readToken));
  assert.ok(Math.abs(expiresAt - Date.now() - 600000) < 5000);
  const token = new URL(pushUrl).searchParams.get("token");
  assert.equal(Buffer.from(token, "base64url").length, 32);
  const r = row();
  const line = Object.values(r).join("|");
  assert.equal(
    (
      await fetch(pushUrl.replace(token, readToken), {
        method: "POST",
        body: line,
      })
    ).status,
    410,
  );
  assert.deepEqual(await (await push([r])).json(), {
    ok: true,
    accepted: 1,
    message: "Sent 1 heart rate readings to MirrXor.",
  });
  assert.equal((await push(line + "\n" + line + "\n")).status, 200);
  assert.equal(
    (
      await push({
        samples: line,
        oxygen: line.replace("72|count/min", "98|%"),
      })
    ).status,
    200,
  );
  assert.equal((await fetch(poll.replace(readToken, token))).status, 403);
  const results = await Promise.all(
    [0, 1].map(async () => (await fetch(poll)).json()),
  );
  const expected = [Date.parse(r.start), Date.parse(r.end), 72, r.source];
  assert.deepEqual(
    results.flatMap((x) => x.samples),
    Array(4).fill(expected),
  );
  assert.deepEqual(
    results.flatMap((x) => x.oxygen),
    [[expected[0], expected[1], 98, r.source]],
  );
  assert.equal((await fetch(poll, { method: "DELETE" })).status, 200);
  assert.equal((await push(r)).status, 410);
});

test("Shortcut expiry is fixed and malformed, stale and oversized samples are rejected", async (t) => {
  const { poll, push, expire } = await fixture(t);
  const r = row();
  for (const patch of [
    { start: 0 },
    { end: Date.now() + 100000 },
    { value: 24 },
    { value: 251 },
    { value: true },
    { start: r.end, end: r.start },
    { unit: "kg" },
    { source: "" },
    { start: "2026-02-31T01:00:00Z" },
  ])
    assert.equal((await push({ ...r, ...patch })).status, 400);
  assert.equal((await push("x".repeat(262145))).status, 413);
  assert.equal((await push(Array(501).fill(r))).status, 413);
  assert.equal((await push(r)).status, 200);
  expire();
  assert.equal((await fetch(poll)).status, 410);
  assert.equal((await push(r)).status, 410);
});

test("Shortcut push limit per token and IP", async (t) => {
  const { base, push } = await fixture(t);
  for (let i = 0; i < 10; i++) assert.equal((await push(row())).status, 200);
  assert.equal((await push(row())).status, 429);
  for (let i = 0; i < 20; i++) {
    const url = base + "/api/shortcut/push?token=" + "a".repeat(43);
    const r = await fetch(url, {
      method: "POST",
      body: Object.values(row()).join("|"),
    });
    assert.equal(r.status, i === 19 ? 429 : 410);
  }
});

test("One API function and an Apple-signed installable workflow", async (t) => {
  assert.deepEqual(readdirSync("api", { recursive: true }), ["router.mjs"]);
  const { base } = await fixture(t);
  const path = "/shortcuts/MirrXor-Watch-Sync.shortcut";
  const file = await fetch(base + path);
  assert.match(
    file.headers.get("content-disposition"),
    /MirrXor Watch Sync\.shortcut/,
  );
  const bytes = Buffer.from(await file.arrayBuffer());
  assert.deepEqual(bytes, readFileSync("public" + path));
  assert.equal(bytes.toString("ascii", 0, 4), "AEA1");
  assert.ok(bytes.length > bytes.readUInt32LE(8) + 12);
  execFileSync("python3", ["scripts/verify-shortcut.py"]);
});

test("Shortcut clock-skew boundaries: <=5000 ms ok, >5000 ms warn_skew, omitted unknown", async (t) => {
  const serverNow = Date.UTC(2026, 11, 29, 17, 30, 0);
  assert.deepEqual(classifyClockSkew(serverNow, null), {
    clockSkewMs: null,
    clockSkewStatus: "unknown",
  });
  assert.deepEqual(classifyClockSkew(serverNow, serverNow - 5000), {
    clockSkewMs: 5000,
    clockSkewStatus: "ok",
  });
  assert.deepEqual(classifyClockSkew(serverNow, serverNow + 5000), {
    clockSkewMs: -5000,
    clockSkewStatus: "ok",
  });
  assert.deepEqual(classifyClockSkew(serverNow, serverNow - 5001), {
    clockSkewMs: 5001,
    clockSkewStatus: "warn_skew",
  });
  assert.deepEqual(classifyClockSkew(serverNow, serverNow + 5001), {
    clockSkewMs: -5001,
    clockSkewStatus: "warn_skew",
  });

  const { poll, push } = await fixture(t, serverNow);
  const sampleAt = () => ({
    start: new Date(serverNow - 1000).toISOString(),
    end: new Date(serverNow).toISOString(),
    value: 74,
    unit: "count/min",
    source: "Apple Watch",
  });
  const line = Object.values(sampleAt()).join("|");

  // Empty poll before any push reports unknown.
  const empty = await (await fetch(poll)).json();
  assert.equal(empty.clockSkewMs, null);
  assert.equal(empty.clockSkewStatus, "unknown");

  // Legacy push without phoneTime stays backward-compatible and reports unknown on poll.
  const legacyPush = await (await push([sampleAt()])).json();
  assert.deepEqual(legacyPush, {
    ok: true,
    accepted: 1,
    message: "Sent 1 heart rate readings to MirrXor.",
  });
  const legacyPoll = await (await fetch(poll)).json();
  assert.equal(legacyPoll.clockSkewMs, null);
  assert.equal(legacyPoll.clockSkewStatus, "unknown");

  // Exact +5000 ms (phone 5 s behind) via X-MirrXor-Phone-Time header + JSON phoneTime -> ok.
  const okIso = new Date(serverNow - 5000).toISOString();
  const okPush = await (
    await push(
      { samples: line, oxygen: "", phoneTime: okIso },
      { "X-MirrXor-Phone-Time": okIso },
    )
  ).json();
  assert.equal(okPush.clockSkewMs, 5000);
  assert.equal(okPush.clockSkewStatus, "ok");
  const okPoll = await (await fetch(poll)).json();
  assert.equal(okPoll.clockSkewMs, 5000);
  assert.equal(okPoll.clockSkewStatus, "ok");

  // Exact -5000 ms (phone 5 s ahead) with non-UTC offset via header -> ok.
  const aheadOkIso = "2026-12-29T09:30:05.000-08:00";
  const aheadOkPush = await (
    await push(line, { "X-MirrXor-Phone-Time": aheadOkIso })
  ).json();
  assert.equal(aheadOkPush.clockSkewMs, -5000);
  assert.equal(aheadOkPush.clockSkewStatus, "ok");
  assert.equal((await (await fetch(poll)).json()).clockSkewStatus, "ok");

  // Exact +5001 ms (phone >5 s behind) via PHONE_TIME|<iso> line -> warn_skew.
  const behindWarnIso = new Date(serverNow - 5001).toISOString();
  const behindWarnPush = await (
    await push("PHONE_TIME|" + behindWarnIso + "\n" + line)
  ).json();
  assert.equal(behindWarnPush.clockSkewMs, 5001);
  assert.equal(behindWarnPush.clockSkewStatus, "warn_skew");
  const behindWarnPoll = await (await fetch(poll)).json();
  assert.equal(behindWarnPoll.clockSkewMs, 5001);
  assert.equal(behindWarnPoll.clockSkewStatus, "warn_skew");
  assert.equal(behindWarnPoll.samples.length, 1);

  // Large -25000 ms (phone 25 s ahead) via JSON phoneTime -> warn_skew.
  const aheadWarnIso = new Date(serverNow + 25000).toISOString();
  const aheadWarnPush = await (
    await push({ samples: line, phoneTime: aheadWarnIso })
  ).json();
  assert.equal(aheadWarnPush.clockSkewMs, -25000);
  assert.equal(aheadWarnPush.clockSkewStatus, "warn_skew");
  const aheadWarnPoll = await (await fetch(poll)).json();
  assert.equal(aheadWarnPoll.clockSkewMs, -25000);
  assert.equal(aheadWarnPoll.clockSkewStatus, "warn_skew");
});

test("Shortcut rejects malformed phoneTime headers, JSON fields and PHONE_TIME lines", async (t) => {
  const serverNow = Date.UTC(2026, 11, 29, 17, 30, 0);
  const { push } = await fixture(t, serverNow);
  const sample = {
    start: new Date(serverNow - 1000).toISOString(),
    end: new Date(serverNow).toISOString(),
    value: 74,
    unit: "count/min",
    source: "Apple Watch",
  };
  const line = Object.values(sample).join("|");
  for (const badHeader of [
    "",
    "not-a-date",
    "2026-12-29T17:30:00",
    "2026-02-31T01:00:00Z",
  ])
    assert.equal(
      (await push(line, { "X-MirrXor-Phone-Time": badHeader })).status,
      400,
    );
  for (const badField of ["", null, 0, 12345, true, "bad"])
    assert.equal(
      (await push({ samples: [sample], phoneTime: badField })).status,
      400,
    );
  for (const badBody of [
    "PHONE_TIME|not-a-date\n" + line,
    "PHONE_TIME|\n" + line,
    "PHONE_TIME|" + new Date(serverNow).toISOString() + "|extra\n" + line,
    "PHONE_TIME|" +
      new Date(serverNow).toISOString() +
      "\nPHONE_TIME|" +
      new Date(serverNow).toISOString() +
      "\n" +
      line,
    "PHONE_TIME|" + new Date(serverNow).toISOString(),
  ])
    assert.equal((await push(badBody)).status, 400);
});
