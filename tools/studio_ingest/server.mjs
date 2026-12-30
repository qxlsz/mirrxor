import { createServer } from "node:http";
import { createHash, randomBytes } from "node:crypto";
import { existsSync, lstatSync, realpathSync, mkdirSync } from "node:fs";
import { open, link, unlink } from "node:fs/promises";
import { dirname, join, isAbsolute } from "node:path";
import { fileURLToPath } from "node:url";
import { verify, now } from "../../webapp/lib/signed.mjs";
import { validFeedback } from "../../webapp/lib/feedback.mjs";

const maxVideo = 100 * 1024 * 1024;
const types = new Map([
  ["application/json", "json"],
  ["video/mp4", "mp4"],
  ["video/webm", "webm"],
  ["video/quicktime", "mov"],
]);

function privateDir(path) {
  const stat = lstatSync(path);
  if (
    !stat.isDirectory() ||
    stat.uid !== process.getuid() ||
    (stat.mode & 0o777) !== 0o700
  )
    throw Error("Expected an owner-only 0700 directory");
}

function storage(path) {
  if (!path || !isAbsolute(path))
    throw Error("Set an absolute STUDIO_INGEST_DIR");
  const root = realpathSync(path);
  privateDir(root);
  for (let p = root; ; p = dirname(p)) {
    if (
      existsSync(join(p, ".git")) ||
      p === fileURLToPath(new URL("../../", import.meta.url)).slice(0, -1)
    )
      throw Error("Storage must be outside Git");
    if (dirname(p) === p) break;
  }
  return root;
}

async function stage(req, dir, ext, limit, expires) {
  const ingestId = randomBytes(16).toString("hex");
  const temp = join(dir, ingestId + ".part");
  const file = await open(temp, "wx", 0o600);
  try {
    const hash = createHash("sha256");
    let size = 0,
      json = [];
    for await (const chunk of req.iterator({ destroyOnReturn: false })) {
      size += chunk.length;
      if (size > limit) return [413];
      hash.update(chunk);
      if (ext === "json") json.push(chunk);
      else await file.writeFile(chunk);
    }
    if (!size || !req.complete) return [400];
    if (ext === "json") {
      const bytes = Buffer.concat(json);
      try {
        const text = new TextDecoder("utf8", { fatal: true }).decode(bytes);
        const value = JSON.parse(text);
        // Reject duplicate keys and any bytes the schema did not inspect.
        if (
          !validFeedback(value) ||
          !Buffer.from(JSON.stringify(value)).equals(bytes)
        )
          return [400];
      } catch {
        return [400];
      }
      await file.writeFile(bytes);
    }
    if (now() >= expires) return [401];
    await file.sync();
    await file.close();
    // Publish only complete files, without replacing any existing receipt.
    await link(temp, join(dir, ingestId + "." + ext));
    return [201, { ok: true, ingestId, sha256: hash.digest("hex") }];
  } finally {
    await file.close();
    await unlink(temp);
  }
}

export function receiver(env = process.env) {
  const { STUDIO_INGEST_SHARED_SECRET: secret, PUBLIC_ORIGIN: origin } = env;
  if (
    !secret ||
    secret.length < 32 ||
    new URL(origin).protocol !== "https:" ||
    new URL(origin).origin !== origin
  )
    throw Error("Configure secret and HTTPS origin");
  const root = storage(env.STUDIO_INGEST_DIR);
  const rates = new Map();
  function allowed(sub) {
    const time = now();
    for (const [key, bucket] of rates)
      if (bucket.until <= time) rates.delete(key);
    if (!rates.has(sub)) rates.set(sub, { until: time + 60, count: 0 });
    return ++rates.get(sub).count <= 6;
  }
  const server = createServer(
    { requestTimeout: 600000, headersTimeout: 10000 },
    async (req, res) => {
      const reply = (status, value = { ok: false }) => {
        res.writeHead(status, {
          "Content-Type": "application/json",
          "Cache-Control": "no-store",
          Connection: "close",
        });
        res.end(JSON.stringify(value));
      };
      try {
        if (req.method === "GET" && req.url === "/healthz")
          return reply(200, { ok: true });
        if (req.url !== "/ingest") return reply(404);
        const h = req.headers;
        if (h.origin && h.origin !== origin) return reply(403);
        if (h.origin === origin) {
          res.setHeader("Access-Control-Allow-Origin", origin);
          res.setHeader("Vary", "Origin");
          if (req.method === "OPTIONS") {
            res.setHeader("Access-Control-Allow-Methods", "POST");
            res.setHeader(
              "Access-Control-Allow-Headers",
              "Authorization, Content-Type",
            );
            return reply(204);
          }
        }
        if (req.method !== "POST") return reply(405);
        const claims = verify(
          secret,
          "studio",
          /^Bearer (\S+)$/i.exec(h.authorization)?.[1],
          600,
        );
        if (!claims) return reply(401);
        const ext = types.get(
          h["content-type"]?.split(";")[0].trim().toLowerCase(),
        );
        if (!ext || h["content-encoding"]) return reply(415);
        if (
          (ext === "json"
            ? claims.numericTraceOptIn
            : claims.replayVideoOptIn) !== true
        )
          return reply(403);
        if (!allowed(claims.sub)) return reply(429);
        const limit = ext === "json" ? 1024 : maxVideo;
        if (Number(h["content-length"]) > limit) return reply(413);
        const dir = join(root, claims.sub);
        mkdirSync(dir, { recursive: true, mode: 0o700 });
        privateDir(dir);
        // Finish staging cleanup before acknowledging success or rejection.
        return reply(...(await stage(req, dir, ext, limit, claims.exp)));
      } catch {
        if (!res.headersSent) reply(500);
      }
    },
  );
  server.maxConnections = 32;
  server.setTimeout(30000, (socket) => socket.destroy());
  return server;
}

if (process.argv[1] === fileURLToPath(import.meta.url))
  receiver().listen(8787, "127.0.0.1");
