import { createHash, randomBytes } from "node:crypto";
import { network, trusted } from "./relay.mjs";
import { redis } from "./store.mjs";

const digest = (value) =>
  createHash("sha256").update(value).digest("base64url");
const secret = () => randomBytes(32).toString("base64url");
const lifetime = 600000;
const maxBytes = 256 * 1024;
const maxClockSkewMs = 5000;
const minPhoneTimeMs = Date.UTC(2000, 0, 1);
const valid = (s) => /^[\w-]{43}$/.test(s);
const limits = { session: 10, push: 30, poll: 180, stop: 30 };

export function classifyClockSkew(serverNowMs, phoneNowMs) {
  if (phoneNowMs == null)
    return { clockSkewMs: null, clockSkewStatus: "unknown" };
  const clockSkewMs = Math.round(serverNowMs - phoneNowMs);
  return {
    clockSkewMs,
    clockSkewStatus:
      Math.abs(clockSkewMs) <= maxClockSkewMs ? "ok" : "warn_skew",
  };
}

// The session ID is a one-way digest of the write capability. Only the
// dashboard has the independent read capability. Never extend the deadline.
const script = `
local room,rate = KEYS[1],KEYS[2]
local op,auth,limit,ttl,count,data = unpack(ARGV)
local n = redis.call('INCR',rate)
if n == 1 then redis.call('EXPIRE',rate,60) end
if n > tonumber(limit) then return 429 end
if op == 'session' then
  redis.call('HSET',room,'auth',auth)
  redis.call('PEXPIRE',room,ttl)
  return 201
end
local reader = redis.call('HGET',room,'auth')
if not reader then return 410 end
if op == 'push' then
  if redis.call('HINCRBY',room,'requests',1) > 10 then return 429 end
  if tonumber(redis.call('HGET',room,'count') or 0)+tonumber(count)>500 then return 413 end
  redis.call('HINCRBY',room,'count',count)
  local old = redis.call('HGET',room,'data') or ''
  redis.call('HSET',room,'data',old..data)
  return 200
end
if reader ~= auth then return 403 end
if op == 'stop' then redis.call('DEL',room) return 200 end
local pending = redis.call('HGET',room,'data') or ''
redis.call('HDEL',room,'data')
return pending
`;

export function shortcutMemory(clock = Date.now) {
  const rooms = new Map(),
    rates = new Map();
  return ([, , , id, rate, op, auth, limit, ttl, count, data]) => {
    const now = clock();
    for (const map of [rooms, rates])
      for (const [key, item] of map) if (now >= item.until) map.delete(key);
    if (!rates.has(rate)) rates.set(rate, { until: now + 60000, n: 0 });
    if (++rates.get(rate).n > limit) return 429;
    if (op === "session") {
      if (rooms.size >= 128) return 429;
      setTimeout(() => rooms.delete(id), ttl).unref();
      rooms.set(id, {
        auth,
        until: now + ttl,
        requests: 0,
        count: 0,
        data: "",
      });
      return 201;
    }
    const room = rooms.get(id);
    if (!room) return 410;
    if (op === "push") {
      if (++room.requests > 10) return 429;
      if (room.count + count > 500) return 413;
      room.count += count;
      room.data += data;
      return 200;
    }
    if (room.auth !== auth) return 403;
    if (op === "stop") {
      rooms.delete(id);
      return 200;
    }
    const pending = room.data;
    room.data = "";
    return pending;
  };
}

function timestamp(value) {
  if (Number.isSafeInteger(value)) return value;
  if (
    typeof value !== "string" ||
    !/^\d{4}-\d\d-\d\dT[0-2]\d:[0-5]\d:[0-5]\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:?\d\d)$/.test(
      value,
    ) ||
    Number(value.slice(11, 13)) > 23 ||
    !Number.isFinite(Date.parse(value)) ||
    new Date(value.slice(0, 10)).toISOString().slice(0, 10) !==
      value.slice(0, 10)
  )
    throw Error();
  return Date.parse(value);
}

function normalize(rows, oxygen, now) {
  if (typeof rows === "string")
    rows = rows.trim()
      ? rows
          .trim()
          .split(/\r?\n/)
          .map((line) => line.split("|"))
      : [];
  if (!Array.isArray(rows)) rows = [rows];
  if (rows.length > 500) throw new RangeError();
  return rows.map((row) => {
    if (Array.isArray(row) && row.length !== 5 && row.length !== 4)
      throw Error();
    const [a, b, raw, unit, source] = !Array.isArray(row)
      ? [
          row.start,
          row.end,
          row.value ?? row.bpm,
          row.unit ?? (row.bpm != null ? "bpm" : ""),
          row.source,
        ]
      : row.length === 4
        ? [...row.slice(0, 3), oxygen ? "%" : "bpm", row[3]]
        : row;
    const start = timestamp(a),
      end = timestamp(b);
    if (
      !(now - 3900000 <= start && start <= end && end <= now + 60000) ||
      typeof source !== "string" ||
      !source.trim() ||
      source.length > 128 ||
      /[\x00-\x1f\x7f]/.test(source) ||
      typeof unit !== "string"
    )
      throw Error();
    let value = raw;
    if (typeof raw === "string" && /^\d{1,3}([.,]\d+)?$/.test(raw.trim()))
      value = Number(raw.trim().replace(",", "."));
    if (!Number.isFinite(value)) throw Error();
    if (oxygen) {
      if (!/^%$/.test(unit.trim()) || value <= 0 || value > 100) throw Error();
      if (value <= 1) value *= 100;
    } else if (
      !/^(bpm|(?:beats?|count|1)?\s*\/\s*min(?:ute)?|beats per minute)$/i.test(
        unit.trim(),
      ) ||
      value < 25 ||
      value > 250
    )
      throw Error();
    return [start, end, value, source.trim()];
  });
}

function parsePhoneTime(value) {
  if (typeof value === "string") return timestamp(value.trim());
  if (Number.isSafeInteger(value) && value >= minPhoneTimeMs) return value;
  throw Error();
}

function extractPhoneTimeLine(rows) {
  if (typeof rows !== "string") return { rows, phoneTime: undefined };
  const kept = [];
  let phoneTime;
  for (const line of rows.trim() ? rows.trim().split(/\r?\n/) : []) {
    if (line.startsWith("PHONE_TIME|")) {
      if (phoneTime !== undefined) throw Error();
      const value = line.slice("PHONE_TIME|".length).trim();
      if (!value || value.includes("|")) throw Error();
      phoneTime = parsePhoneTime(value);
    } else {
      kept.push(line);
    }
  }
  return { rows: kept.join("\n"), phoneTime };
}

async function payload(req, clock = Date.now) {
  const h = req.headers;
  if (Number(h["content-length"]) > maxBytes) throw new RangeError();
  const type = h["content-type"]?.split(";")[0].trim().toLowerCase();
  if (
    !["application/json", "text/plain"].includes(type) ||
    h["content-encoding"]
  )
    throw Error();
  let headerPhoneTime;
  if (h["x-mirrxor-phone-time"] !== undefined) {
    if (typeof h["x-mirrxor-phone-time"] !== "string") throw Error();
    headerPhoneTime = parsePhoneTime(h["x-mirrxor-phone-time"]);
  }
  let raw = req.body;
  if (raw === undefined) {
    const chunks = [];
    let size = 0;
    for await (const chunk of req) {
      if ((size += chunk.length) > maxBytes) throw new RangeError();
      chunks.push(chunk);
    }
    raw = Buffer.concat(chunks);
  }
  if (Buffer.isBuffer(raw))
    raw = new TextDecoder("utf-8", { fatal: true }).decode(raw);
  if (
    Buffer.byteLength(typeof raw === "string" ? raw : JSON.stringify(raw)) >
    maxBytes
  )
    throw new RangeError();
  const body =
    type === "application/json" && typeof raw === "string"
      ? JSON.parse(raw)
      : raw;
  if (body == null || (typeof body !== "string" && typeof body !== "object"))
    throw Error();
  const isObject = typeof body === "object" && !Array.isArray(body);
  const bodyPhoneTime =
    isObject && body.phoneTime !== undefined
      ? parsePhoneTime(body.phoneTime)
      : undefined;
  const rawSamples = isObject && "samples" in body ? body.samples : body;
  const { rows: sampleRows, phoneTime: linePhoneTime } =
    extractPhoneTimeLine(rawSamples);
  const phoneNowMs = headerPhoneTime ?? bodyPhoneTime ?? linePhoneTime ?? null;
  const now = clock();
  const samples = normalize(sampleRows, false, now);
  const oxygen = normalize(isObject ? (body.oxygen ?? []) : [], true, now);
  if (!samples.length) throw Error();
  if (samples.length + oxygen.length > 500) throw new RangeError();
  const { clockSkewMs, clockSkewStatus } = classifyClockSkew(now, phoneNowMs);
  return { samples, oxygen, clockSkewMs, clockSkewStatus };
}

export function shortcut(
  operation,
  { origin = process.env.PUBLIC_ORIGIN, shortcutStore, clock = Date.now } = {},
) {
  return async (req, res) => {
    function reply(
      code,
      data = {
        ok: false,
        message: "Check your readings or open a fresh code.",
      },
    ) {
      res.writeHead(code, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
      });
      res.end(JSON.stringify(data));
    }
    try {
      const h = req.headers;
      const base = origin ?? "http://" + h.host;
      if (
        !trusted(req, origin) ||
        (h.origin !== undefined && h.origin !== base) ||
        (h["sec-fetch-site"] &&
          !["same-origin", "none"].includes(h["sec-fetch-site"]))
      )
        return reply(403);
      const ip = network(
        origin === null
          ? req.socket.remoteAddress
          : (h["x-vercel-forwarded-for"] ?? h["x-forwarded-for"])
              ?.split(",")
              .at(-1)
              .trim(),
      );
      if (!ip) return reply(403);
      const op =
        operation === "poll" && req.method === "DELETE" ? "stop" : operation;
      if (req.method !== ({ poll: "GET", stop: "DELETE" }[op] ?? "POST"))
        return reply(405);
      const q = new URL(req.url, base).searchParams;
      let id,
        read = "",
        token,
        batch;
      if (op === "session") {
        if (q.size) return reply(400);
        token = secret();
        id = digest(token);
        read = secret();
      } else if (op === "push") {
        token = q.get("token");
        if (q.size !== 1 || !valid(token)) return reply(403);
        id = digest(token);
        try {
          batch = await payload(req, clock);
        } catch (error) {
          return reply(error instanceof RangeError ? 413 : 400);
        }
      } else {
        id = q.get("sessionId");
        read = q.get("readToken");
        if (q.size !== 2 || !valid(id) || !valid(read)) return reply(403);
      }
      const run = shortcutStore ?? redis(process.env);
      const count = batch ? batch.samples.length + batch.oxygen.length : 0;
      const result = await run([
        "EVAL",
        script,
        2,
        "mx:sc:" + id,
        "mx:sc:rate:" + op + ":" + digest(ip),
        op,
        digest(read),
        limits[op],
        lifetime,
        count,
        batch ? JSON.stringify(batch) + "\n" : "",
      ]);
      if (typeof result === "number" && result >= 400) return reply(result);
      if (op === "session") {
        const pushUrl = base + "/api/shortcut/push?token=" + token;
        return reply(200, {
          ok: true,
          sessionId: id,
          readToken: read,
          pushUrl,
          shortcutUrl:
            "shortcuts://run-shortcut?name=MirrXor%20Watch%20Sync&input=text&text=" +
            encodeURIComponent(pushUrl),
          expiresAt: clock() + lifetime,
        });
      }
      if (batch) {
        const accepted = batch.samples.length;
        const response = {
          ok: true,
          accepted,
          message: "Sent " + accepted + " heart rate readings to MirrXor.",
        };
        if (batch.clockSkewStatus !== "unknown") {
          response.clockSkewMs = batch.clockSkewMs;
          response.clockSkewStatus = batch.clockSkewStatus;
        }
        return reply(200, response);
      }
      if (op === "stop") return reply(200, { ok: true });
      const batches = result
        ? result
            .trimEnd()
            .split("\n")
            .map((line) => JSON.parse(line))
        : [];
      const timed = batches.findLast((b) => b.clockSkewMs != null);
      return reply(200, {
        ok: true,
        samples: batches.flatMap((b) => b.samples),
        oxygen: batches.flatMap((b) => b.oxygen),
        clockSkewMs: timed ? timed.clockSkewMs : null,
        clockSkewStatus: timed ? timed.clockSkewStatus : "unknown",
      });
    } catch {
      return reply(503);
    }
  };
}
