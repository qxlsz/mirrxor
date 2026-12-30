import { createHash, randomBytes } from "node:crypto";
import { isIP } from "node:net";
import { redis, script } from "./store.mjs";

const hash = (s) => createHash("sha256").update(s).digest("base64url");
const secret = () => randomBytes(32).toString("base64url");
const valid = (s) =>
  typeof s === "string" &&
  s.length === 43 &&
  Buffer.from(s, "base64url").toString("base64url") === s;

export function network(ip) {
  if (isIP(ip) === 4) return ip;
  if (isIP(ip) !== 6 || ip.includes("%")) return;
  const canonical = new URL("http://[" + ip + "]/").hostname.slice(1, -1);
  const [left, right = ""] = canonical.split("::");
  const words = (s) => (s ? s.split(":") : []);
  const a = words(left),
    b = words(right);
  const parts = [...a, ...Array(8 - a.length - b.length).fill("0"), ...b];
  if (parts.slice(0, 6).join(":") === "0:0:0:0:0:ffff")
    return parts
      .slice(6)
      .flatMap((x) => [parseInt(x, 16) >> 8, parseInt(x, 16) & 255])
      .join(".");
  return parts.slice(0, 4).join(":");
}

export function trusted(req, origin) {
  const h = req.headers;
  if (origin === null) return h.host === "127.0.0.1:" + req.socket.localPort;
  return (
    !!origin &&
    origin === "https://" + h.host &&
    new URL(origin).origin === origin &&
    h["x-forwarded-proto"] === "https"
  );
}

export async function body(req, maxBytes = 1024) {
  const h = req.headers;
  if (
    !/^application\/json(?:;\s*charset=utf-8)?$/i.test(h["content-type"]) ||
    h["content-encoding"]
  )
    throw Error();
  if (Number(h["content-length"]) > maxBytes) throw Error();
  if (req.body !== undefined) {
    const parsed = req.body;
    if (Buffer.byteLength(JSON.stringify(parsed)) > maxBytes) throw Error();
    return parsed;
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    if ((size += chunk.length) > maxBytes) throw Error();
    chunks.push(chunk);
  }
  return JSON.parse(
    new TextDecoder("utf8", { fatal: true }).decode(Buffer.concat(chunks)),
  );
}

export function endpoint(
  op,
  {
    origin = process.env.PUBLIC_ORIGIN,
    store,
    capacity = 128,
    inviteMs = 120000,
    sessionMs = 1800000,
  } = {},
) {
  return async (req, res) => {
    function reply(code, data) {
      res.writeHead(code, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      });
      res.end(
        code === 204
          ? undefined
          : JSON.stringify(data ?? { error: "unavailable" }),
      );
    }
    try {
      const h = req.headers,
        get = op === "poll" || op === "healthz";
      // A fresh deployment can answer a liveness probe before any setup.
      // All relay operations still require the configured origin.
      const bootstrapProbe = op === "healthz" && !origin && origin !== null;
      if (
        (!bootstrapProbe && !trusted(req, origin)) ||
        ((h.origin !== undefined || !get) &&
          h.origin !== (origin ?? "http://" + h.host)) ||
        (h["sec-fetch-site"] &&
          !["same-origin", "none"].includes(h["sec-fetch-site"]))
      )
        return reply(403);
      if (req.method !== (get ? "GET" : "POST")) return reply(405);
      if (req.url.includes("?")) return reply(400);
      if (op === "healthz") {
        // Validate configuration locally. Liveness must never query Redis.
        let configured = false;
        try {
          redis(process.env);
          configured = !bootstrapProbe;
        } catch {
          // Missing or malformed credentials leave the static dashboard usable.
        }
        return reply(200, { ok: true, relay_configured: configured });
      }
      // Only on Vercel, with edge-overwritten headers. Never trust a leftmost client-supplied hop.
      const forwarded = h["x-vercel-forwarded-for"] ?? h["x-forwarded-for"];
      const ip = network(
        origin === null
          ? req.socket.remoteAddress
          : forwarded?.split(",").at(-1).trim(),
      );
      if (!ip) return reply(403);
      let data = {};
      if (!get) {
        try {
          data = await body(req);
        } catch {
          return reply(400);
        }
        if (
          !data ||
          typeof data !== "object" ||
          Array.isArray(data) ||
          Object.keys(data).length !== ({ send: 2, join: 1 }[op] ?? 0)
        )
          return reply(400);
      }
      const p = {
        op,
        ip: hash(ip),
        capacity,
        inviteMs,
        sessionMs,
        limit: { session: 30, join: 30, send: 720, poll: 600, stop: 120 }[op],
      };
      let id = h["x-session-id"],
        token = h.authorization?.match(/^Bearer ([\w-]{43})$/)?.[1];
      const credentials = {};
      if (op === "session" || op === "join") {
        const invite = op === "session" ? secret() : data.invite;
        if (!valid(invite)) return reply(400);
        id = hash(invite);
        token = secret();
        if (op === "session")
          Object.assign(credentials, { invite, viewerToken: token });
        else credentials.senderToken = token;
        credentials.sessionId = id;
      }
      if (!valid(token) || !valid(id)) return reply(410);
      p.auth = hash(token);
      if (op === "send") {
        const { seq, box } = data;
        if (
          !Number.isSafeInteger(seq) ||
          seq < 1 ||
          typeof box !== "string" ||
          box.length < 40 ||
          box.length > 512 ||
          Buffer.from(box, "base64").toString("base64") !== box
        )
          return reply(400);
        Object.assign(p, { seq, box });
      }
      const cursor = Number(h["x-cursor"] ?? 0);
      if (!Number.isSafeInteger(cursor) || cursor < 0) return reply(400);
      const run = store ?? redis(process.env);
      const result = await run([
        "EVAL",
        script,
        3,
        "mx:room:" + id,
        "mx:rooms",
        "mx:rate:" + op + ":" + p.ip,
        JSON.stringify(p),
      ]);
      if (result === 410 && op === "poll")
        return reply(200, { status: "stopped", frames: [] });
      if ([204, 409, 410, 429].includes(result)) return reply(result);
      const { status, seq, expiresAt, now, frames } = JSON.parse(result);
      if (
        !["connected", "waiting"].includes(status) ||
        !Number.isSafeInteger(seq) ||
        !(expiresAt > now)
      )
        throw Error();
      const response = { status, seq, expiresAt, now, ...credentials };
      if (op === "poll")
        response.frames = Array.isArray(frames)
          ? frames.filter((f) => f.seq > cursor)
          : [];
      reply(200, response);
    } catch {
      reply(503);
    }
  };
}
