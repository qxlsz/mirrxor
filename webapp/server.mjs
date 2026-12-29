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
const maxTrackedIps = 4096;
const exact = (msg, count) =>
  msg &&
  typeof msg === "object" &&
  !Array.isArray(msg) &&
  Object.keys(msg).length === count;

function rateKey(ip) {
  const family = isIP(ip);
  if (family === 4) return ip;
  if (family !== 6) return null;
  let addr = ip.toLowerCase();
  const lastColon = addr.lastIndexOf(":");
  if (addr.includes(".")) {
    const octets = addr.slice(lastColon + 1).split(".").map(Number);
    const hi = ((octets[0] << 8) | octets[1]).toString(16);
    const lo = ((octets[2] << 8) | octets[3]).toString(16);
    addr = addr.slice(0, lastColon + 1) + hi + ":" + lo;
  }
  const halves = addr.split("::");
  let groups;
  if (halves.length === 2) {
    const left = halves[0] ? halves[0].split(":") : [];
    const right = halves[1] ? halves[1].split(":") : [];
    groups = [
      ...left,
      ...Array(8 - left.length - right.length).fill("0"),
      ...right,
    ];
  } else {
    groups = addr.split(":");
  }
  const full = groups.map((g) => g.padStart(4, "0"));
  if (
    full[0] === "0000" &&
    full[1] === "0000" &&
    full[2] === "0000" &&
    full[3] === "0000" &&
    full[4] === "0000" &&
    full[5] === "ffff"
  ) {
    const hi = parseInt(full[6], 16);
    const lo = parseInt(full[7], 16);
    return `${hi >> 8}.${hi & 255}.${lo >> 8}.${lo & 255}`;
  }
  return full.slice(0, 4).join(":") + "::/64";
}

function isPrivatePeer(ip) {
  const family = isIP(ip);
  if (!family) return false;
  if (ip === "::1") return true;
  const key = rateKey(ip);
  if (!key) return false;
  if (isIP(key) === 4) {
    const [a, b] = key.split(".").map(Number);
    return (
      a === 127 ||
      a === 10 ||
      (a === 172 && b >= 16 && b <= 31) ||
      (a === 192 && b === 168) ||
      (a === 100 && b >= 64 && b <= 127)
    );
  }
  const first = parseInt(key.slice(0, 4), 16);
  return (first & 0xfe00) === 0xfc00 || (first & 0xffc0) === 0xfe80;
}

export function relay({
  origin = process.env.PUBLIC_ORIGIN,
  production = process.env.NODE_ENV === "production",
  trustFlyProxy = Boolean(origin) && process.env.TRUST_FLY_PROXY !== "0",
  inviteMs = 2 * minute,
  sessionMs = 30 * minute,
  capacity = 128,
  maxSessionsPerIp = 4,
  maxSocketsPerIp = origin ? 12 : 32,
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
        isPrivatePeer(req.socket.remoteAddress) &&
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
    const pathname = req.url.split("?")[0];
    res.setHeader(
      "Content-Security-Policy",
      `default-src 'self'; connect-src 'self' ${socket}; script-src 'self'; worker-src 'self'; img-src 'self' data: blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'`,
    );
    res.setHeader("X-Frame-Options", "DENY");
    res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
    res.setHeader(
      "Permissions-Policy",
      pathname === "/pair" || pathname === "/pair.html"
        ? "camera=(), microphone=(), geolocation=()"
        : "camera=(self), microphone=(), geolocation=()",
    );
    if (origin)
      res.setHeader("Strict-Transport-Security", "max-age=31536000");
    if (req.url === "/qr.mjs")
      return res.writeHead(200, { "Content-Type": "text/javascript" }).end(qr);
    assets(req, res);
  });
  server.headersTimeout = 10_000;
  server.requestTimeout = 15_000;
  server.keepAliveTimeout = 5_000;
  server.maxConnections = Math.max(512, capacity * 4);
  const sockets = new WebSocketServer({
    noServer: true,
    maxPayload: 1024,
    perMessageDeflate: false,
  });
  const invites = new Map();
  const sessions = new Set();
  const sessionsByIp = new Map();
  const socketsByIp = new Map();
  const attempts = new Map();
  const inc = (map, key) => map.set(key, (map.get(key) || 0) + 1);
  const dec = (map, key) => {
    const next = (map.get(key) || 0) - 1;
    if (next > 0) map.set(key, next);
    else map.delete(key);
  };
  const sweep = setInterval(() => {
    const now = Date.now();
    for (const [k, v] of attempts) {
      if (now >= v.resetAt) attempts.delete(k);
    }
  }, minute).unref();
  server.on("close", () => clearInterval(sweep));
  server.on("upgrade", (req, socket, head) => {
    socket.on("error", () => socket.destroy());
    const rawIp = trustFlyProxy
      ? isPrivatePeer(socket.remoteAddress)
        ? req.headers["fly-client-ip"]
        : undefined
      : socket.remoteAddress;
    const clientKey = rateKey(rawIp);
    if (
      !trusted(req) ||
      req.url !== "/relay" ||
      req.headers.origin !== (origin || "http://" + req.headers.host) ||
      !clientKey ||
      sockets.clients.size >= capacity * 2 + 32 ||
      (socketsByIp.get(clientKey) || 0) >= maxSocketsPerIp
    )
      return socket.destroy();
    if (
      req.method !== "GET" ||
      req.headers["sec-websocket-version"] !== "13" ||
      typeof req.headers["sec-websocket-key"] !== "string" ||
      !/^[A-Za-z0-9+/]{22}==$/.test(req.headers["sec-websocket-key"])
    ) {
      socket.end("HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n");
      return;
    }
    const now = Date.now();
    let entry = attempts.get(clientKey);
    if (entry) {
      attempts.delete(clientKey);
      if (now >= entry.resetAt) entry = null;
    }
    if (!entry) {
      if (attempts.size >= maxTrackedIps) {
        attempts.delete(attempts.keys().next().value);
      }
      entry = { count: 0, resetAt: now + minute };
    }
    entry.count += 1;
    attempts.set(clientKey, entry);
    if (entry.count > 30) return socket.destroy();
    sockets.handleUpgrade(req, socket, head, (ws) => attach(ws, clientKey));
  });
  function revoke(session, code) {
    if (!sessions.delete(session)) return;
    dec(sessionsByIp, session.ownerKey);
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
  function attach(ws, clientKey) {
    inc(socketsByIp, clientKey);
    let released = false;
    const releaseSocket = () => {
      if (released) return;
      released = true;
      dec(socketsByIp, clientKey);
    };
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
    function stop(code = 4003) {
      if (session) revoke(session, code);
      if (
        ws.readyState === WebSocket.OPEN ||
        ws.readyState === WebSocket.CONNECTING
      )
        ws.close(code);
    }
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
    ws.on("pong", () => {
      if (!rate()) return;
      alive = true;
    });
    ws.on("error", () => stop());
    ws.on("close", () => {
      clearTimeout(hello);
      clearInterval(heartbeat);
      releaseSocket();
      stop(1000);
    });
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
        if (
          exact(m, 1) &&
          m.type === "create" &&
          sessions.size < capacity &&
          (sessionsByIp.get(clientKey) || 0) < maxSessionsPerIp
        ) {
          const token = randomBytes(32).toString("base64url");
          session = { token, viewer: ws, ownerKey: clientKey, seq: 0 };
          sessions.add(session);
          inc(sessionsByIp, clientKey);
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
        session.sender = ws;
        if (Date.now() >= session.expiresAt) return stop(4001);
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
