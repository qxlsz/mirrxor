import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { readFileSync, readdirSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { relay } from "../loopback.mjs";
import { shortcutMemory } from "../lib/shortcut.mjs";

async function fixture(t) {
  let now = Date.now();
  const server = relay({ shortcutStore: shortcutMemory(() => now) });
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
  const push = (body) =>
    fetch(pushUrl, {
      method: "POST",
      headers: {
        "Content-Type":
          typeof body === "string" ? "text/plain" : "application/json",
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
