import { createServer } from "node:http";
import { randomBytes } from "node:crypto";
import { isIP } from "node:net";
import { fileURLToPath } from "node:url";
import { readFileSync } from "node:fs";
import sirv from "sirv";
import { WebSocketServer, WebSocket } from "ws";

const assets = sirv(fileURLToPath(new URL("./public", import.meta.url)));
const qr = readFileSync(
  new URL("./node_modules/qrcode-generator/dist/qrcode.mjs", import.meta.url),
);
const minute = 60_000;
const exact = (msg, count) =>
  msg &&
  typeof msg === "object" &&
  !Array.isArray(msg) &&
  Object.keys(msg).length === count;

export function relay({
  origin = process.env.PUBLIC_ORIGIN,
  production = process.env.NODE_ENV === "production",
  inviteMs = 2 * minute,
  sessionMs = 30 * minute,
  capacity = 128,
} = {}) {
  if (
    (production && !origin) ||
    (origin &&
      (new URL(origin).origin !== origin || !origin.startsWith("https://")))
  )
    throw new Error("Set PUBLIC_ORIGIN to an exact HTTPS origin");
  // Only expose the production listener behind Fly TLS termination.
  function trusted(req) {
    const host = req.headers.host;
    if (origin)
      return (
        req.headers["x-forwarded-proto"] === "https" &&
        "https://" + host === origin
      );
    return (
      /^(localhost|127\.0\.0\.1)(:\d{1,5})?$/.test(host) &&
      host.split(":")[1] ===
        (req.socket.localPort === 80 ? undefined : String(req.socket.localPort))
    );
  }
  const server = createServer((req, res) => {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("Referrer-Policy", "no-referrer");
    res.setHeader("X-Content-Type-Options", "nosniff");
    if (req.method !== "GET" && req.method !== "HEAD")
      return res.writeHead(405).end();
    if (req.url === "/healthz")
      return res.writeHead(200, { "Content-Type": "text/plain" }).end("ok\n");
    if (!trusted(req)) return res.writeHead(403).end();
    const socket = (origin ? "wss://" : "ws://") + req.headers.host;
    res.setHeader(
      "Content-Security-Policy",
      `default-src 'self'; connect-src 'self' ${socket}; script-src 'self'; worker-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'`,
    );
    if (req.url === "/qr.mjs")
      return res.writeHead(200, { "Content-Type": "text/javascript" }).end(qr);
    assets(req, res);
  });
  const sockets = new WebSocketServer({
    noServer: true,
    maxPayload: 1024,
    perMessageDeflate: false,
  });
  const invites = new Map();
  const sessions = new Set();
  const attempts = new Map();
  const sweep = setInterval(() => attempts.clear(), minute).unref();
  server.on("close", () => clearInterval(sweep));
  server.on("upgrade", (req, socket, head) => {
    socket.on("error", () => socket.destroy());
    const ip = origin ? req.headers["fly-client-ip"] : socket.remoteAddress;
    if (
      !trusted(req) ||
      req.url !== "/relay" ||
      req.headers.origin !== (origin || "http://" + req.headers.host) ||
      !isIP(ip) ||
      sockets.clients.size >= capacity * 2 + 32
    )
      return socket.destroy();
    if (!attempts.has(ip) && attempts.size >= 4096) return socket.destroy();
    const count = (attempts.get(ip) || 0) + 1;
    attempts.set(ip, count);
    if (count > 30) return socket.destroy();
    sockets.handleUpgrade(req, socket, head, attach);
  });
  function revoke(session, code) {
    if (!sessions.delete(session)) return;
    invites.delete(session.token);
    clearTimeout(session.timer);
    session.viewer.close(code);
    session.sender?.close(code);
  }
  function arm(session, ttl) {
    clearTimeout(session.timer);
    session.expiresAt = Date.now() + ttl;
    session.timer = setTimeout(() => revoke(session, 4001), ttl);
    return session.expiresAt;
  }
  function attach(ws) {
    let session;
    let start = Date.now(),
      frames = 0;
    const hello = setTimeout(() => ws.close(4003), 5000);
    const heartbeat = setInterval(() => {
      if (!alive) return ws.terminate();
      alive = false;
      ws.ping();
    }, 15000);
    let alive = true;
    ws.on("pong", () => {
      alive = true;
    });
    function stop(code = 4003) {
      if (session) revoke(session, code);
      else ws.close(code);
    }
    ws.on("error", () => stop());
    ws.on("close", () => {
      clearTimeout(hello);
      clearInterval(heartbeat);
      stop(1000);
    });
    function rate() {
      if (Date.now() - start >= 1000) {
        start = Date.now();
        frames = 0;
      }
      if (++frames > 12) {
        stop();
        return false;
      }
      return true;
    }
    ws.on("ping", rate);
    ws.on("message", (data, binary) => {
      if (ws.readyState !== WebSocket.OPEN || !rate()) return;
      if (binary) return stop();
      let m;
      try {
        m = JSON.parse(data.toString());
      } catch {
        return stop();
      }
      if (!session) {
        clearTimeout(hello);
        if (exact(m, 1) && m.type === "create" && sessions.size < capacity) {
          const token = randomBytes(32).toString("base64url");
          session = { token, viewer: ws, seq: 0 };
          sessions.add(session);
          invites.set(token, session);
          ws.send(
            JSON.stringify({
              type: "waiting",
              token,
              expiresAt: arm(session, inviteMs),
            }),
          );
          return;
        }
        if (!exact(m, 2) || m.type !== "join" || typeof m.token !== "string")
          return stop();
        const invite = invites.get(m.token);
        if (!invite || invite.viewer.readyState !== WebSocket.OPEN)
          return stop();
        session = invite;
        invites.delete(m.token);
        if (Date.now() >= session.expiresAt) return stop(4001);
        session.sender = ws;
        const ack = JSON.stringify({
          type: "connected",
          expiresAt: arm(session, sessionMs),
        });
        session.viewer.send(ack);
        ws.send(ack);
        return;
      }
      if (Date.now() >= session.expiresAt) return stop(4001);
      if (
        session.sender !== ws ||
        session.viewer.readyState !== WebSocket.OPEN ||
        session.viewer.bufferedAmount > 8192 ||
        !exact(m, 3) ||
        m.type !== "reading" ||
        m.seq !== session.seq + 1 ||
        typeof m.box !== "string" ||
        m.box.length < 40 ||
        m.box.length > 512 ||
        Buffer.from(m.box, "base64").toString("base64") !== m.box
      )
        return stop();
      session.seq = m.seq;
      session.viewer.send(JSON.stringify(m));
    });
  }
  return server;
}

if (process.argv[1] === fileURLToPath(import.meta.url))
  relay().listen(
    Number(process.env.PORT || 8080),
    process.env.PUBLIC_ORIGIN ? "0.0.0.0" : "127.0.0.1",
  );
