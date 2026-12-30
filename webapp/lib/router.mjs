import { shortcut } from "./shortcut.mjs";
import { account } from "./account.mjs";
import { oura } from "./oura.mjs";
import { endpoint } from "./relay.mjs";
import macRelease from "./mac-release.mjs";
import { studioRevokeDrain } from "./studio_revoke.mjs";

// Match only the original path. Pass the request through intact, including
// duplicate OAuth parameters and the relay's strict no-query checks.
const routes = new Map([
  ["/api/shortcut/session", [shortcut, "session"]],
  ["/api/shortcut/push", [shortcut, "push"]],
  ["/api/shortcut/poll", [shortcut, "poll"]],
  ["/healthz", [endpoint, "healthz"]],
  ["/api/healthz", [endpoint, "healthz"]],
  ["/api/session", [endpoint, "session"]],
  ["/api/create", [endpoint, "session"]],
  ["/api/join", [endpoint, "join"]],
  ["/api/send", [endpoint, "send"]],
  ["/api/poll", [endpoint, "poll"]],
  ["/api/stop", [endpoint, "stop"]],
  ["/api/oura/auth", [oura, "auth"]],
  ["/api/oura/callback", [oura, "callback"]],
  ["/api/oura/disconnect", [oura, "disconnect"]],
  ["/api/oura/heartrate", [oura, "heartrate"]],
  ["/api/auth/google/login", [account, "login"]],
  ["/api/auth/google/callback", [account, "callback"]],
  ["/api/auth/google/me", [account, "me"]],
  ["/api/auth/google/logout", [account, "logout"]],
  ["/api/auth/google/consent", [account, "consent"]],
  ["/api/auth/google/ingest-token", [account, "ingest-token"]],
  ["/api/feedback/consent", [account, "consent"]],
  ["/api/feedback/report", [account, "submit"]],
  ["/api/feedback/submit", [account, "submit"]],
  ["/api/feedback/guidance", [account, "history"]],
  ["/api/feedback/history", [account, "history"]],
  ["/api/studio/revoke/drain", [studioRevokeDrain, "drain"]],
  ["/api/studio/revoke-clip", [account, "revoke-clip"]],
]);

function modelConfig(req, res, env = process.env) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.writeHead(405, { Allow: "GET" }).end();
  const raw = (env.PUBLIC_MODEL_URL || "").trim();
  let publicModelUrl = null;
  if (raw.startsWith("/models/") && !raw.includes("..") && /\.json$/.test(raw)) {
    publicModelUrl = raw;
  } else if (raw) {
    try {
      const u = new URL(raw);
      if (
        u.protocol === "https:" &&
        (u.hostname === "huggingface.co" ||
          u.hostname === "cdn-lfs.huggingface.co") &&
        /\.json$/.test(u.pathname)
      ) {
        publicModelUrl = u.href;
      }
    } catch {}
  }
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ ok: true, publicModelUrl }));
}

export function dispatch(
  req,
  res,
  {
    env,
    request,
    relay,
    revokeQueue,
    allowLoopbackHttp,
    clockSec,
    revokeOptions,
    feedbackDb,
  } = {},
) {
  const path = req.url.split("?", 1)[0];
  if (path === "/api/mac-release") return macRelease(req, res);
  if (path === "/api/model-config") return modelConfig(req, res, env);
  const route = routes.get(path);
  if (!route) return res.writeHead(404).end();
  const [factory, op] = route;
  const handler =
    factory === endpoint || factory === shortcut
      ? factory(op, relay)
      : factory === account || factory === studioRevokeDrain
        ? factory(op, env, request, {
            revokeQueue,
            allowLoopbackHttp,
            clockSec,
            revokeOptions,
            feedbackDb,
          })
        : factory(op, env, request);
  return handler(req, res);
}
