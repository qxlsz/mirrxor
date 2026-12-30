import { createHash, randomBytes } from "node:crypto";
import { body, trusted } from "./relay.mjs";
import { redis } from "./store.mjs";
import { feedback } from "./feedback.mjs";
import { sign, verify, now } from "./signed.mjs";
import {
  enqueueOrDeliverStudioRevocation,
  createRedisRevokeQueueStore,
  isRedisEnvConfigured,
} from "./studio_revoke.mjs";

const random = () => randomBytes(32).toString("base64url");
const hash = (s) => createHash("sha256").update(s).digest("base64url");
const cookie = (name, value, seconds) =>
  name +
  "=" +
  value +
  "; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=" +
  seconds;
const read = (req, name) =>
  (req.headers.cookie || "")
    .split(/;\s*/)
    .find((c) => c.startsWith(name + "="))
    ?.slice(name.length + 1);
const sessionTTL = 86400;

function studioURL(env, { allowLoopbackHttp = false } = {}) {
  try {
    const url = new URL(env.STUDIO_INGEST_URL);
    const schemeOk =
      url.protocol === "https:" ||
      (allowLoopbackHttp &&
        url.protocol === "http:" &&
        (url.hostname === "127.0.0.1" ||
          url.hostname === "::1" ||
          url.hostname === "[::1]"));
    if (
      schemeOk &&
      url.href === url.origin + "/ingest" &&
      env.STUDIO_INGEST_SHARED_SECRET?.length >= 32
    )
      return url.href;
  } catch {}
  return null;
}

async function googleProfile(request, fields) {
  const options = { redirect: "error", signal: AbortSignal.timeout(8000) };
  const exchange = await request("https://oauth2.googleapis.com/token", {
    ...options,
    method: "POST",
    body: new URLSearchParams({ ...fields, grant_type: "authorization_code" }),
  });
  if (!exchange.ok) return null;
  const { access_token } = await exchange.json();
  if (typeof access_token !== "string" || !access_token) return null;
  // Trust only the authenticated Google UserInfo response. Never decode an unverified ID token.
  const info = await request(
    "https://openidconnect.googleapis.com/v1/userinfo",
    {
      ...options,
      headers: { Authorization: "Bearer " + access_token },
    },
  );
  if (!info.ok) return null;
  const { sub, name, email, email_verified } = await info.json();
  if (
    typeof sub !== "string" ||
    !sub ||
    email_verified !== true ||
    typeof email !== "string" ||
    !email ||
    email.length > 254
  )
    return null;
  return {
    sub: hash("google:" + sub),
    name: typeof name === "string" ? name.slice(0, 100) : "",
    email,
  };
}

export function account(op, env = process.env, request = fetch, options = {}) {
  return async (req, res) => {
    res.setHeader("Cache-Control", "private, no-store");
    res.setHeader("Referrer-Policy", "no-referrer");
    const reply = (status, data = { error: "Request rejected" }) =>
      res
        .writeHead(status, { "Content-Type": "application/json" })
        .end(JSON.stringify(data));
    const redirect = (url) =>
      res.writeHead(303, { Location: String(url) }).end();
    try {
      const {
        PUBLIC_ORIGIN: origin,
        GOOGLE_CLIENT_ID: client_id,
        GOOGLE_CLIENT_SECRET: client_secret,
      } = env;
      const secret = env.SESSION_SECRET || client_secret;
      const post = [
        "consent",
        "logout",
        "ingest-token",
        "submit",
        "revoke-clip",
      ].includes(op);
      if (req.method !== (post ? "POST" : "GET")) return reply(405);
      if (op === "login" && (!client_id || !client_secret || !origin))
        return reply(503, { error: "Google sign-in unavailable" });
      if (
        !trusted(req, origin) ||
        (post && req.headers.origin !== origin) ||
        (op !== "callback" &&
          req.headers["sec-fetch-site"] &&
          req.headers["sec-fetch-site"] !== "same-origin")
      )
        return reply(403);
      const query = new URL(req.url, origin).searchParams;
      if (op !== "callback" && query.size) return reply(400);
      if (op === "logout") {
        res.setHeader("Set-Cookie", cookie("mx_session", "", 0));
        return reply(200, { signedIn: false });
      }
      if (op === "login" || op === "callback") {
        if (!client_id || !client_secret) return reply(503);
        const db = redis(env, request);
        const redirect_uri = origin + "/api/auth/google/callback";
        if (op === "login") {
          const state = random(),
            flow = random(),
            verifier = random();
          await db([
            "SET",
            "mx:gauth:" + state,
            JSON.stringify({ binding: hash(flow), verifier }),
            "EX",
            600,
            "NX",
          ]);
          res.setHeader("Set-Cookie", cookie("__Host-mx_flow", flow, 600));
          const url = new URL("https://accounts.google.com/o/oauth2/v2/auth");
          url.search = new URLSearchParams({
            client_id,
            redirect_uri,
            state,
            scope: "openid email profile",
            response_type: "code",
            code_challenge: hash(verifier),
            code_challenge_method: "S256",
          });
          return redirect(url);
        }
        const state = query.get("state"),
          code = query.get("code"),
          flow = read(req, "__Host-mx_flow");
        if (
          !code ||
          query.getAll("code").length !== 1 ||
          query.getAll("state").length !== 1 ||
          ![state, flow].every((s) => /^[\w-]{43}$/.test(s))
        )
          return reply(400);
        const code_verifier = await db([
          "EVAL",
          `
          local raw=redis.call('GET',KEYS[1])
          if not raw then return 0 end
          local flow=cjson.decode(raw)
          if flow.binding~=ARGV[1] then return 0 end
          redis.call('DEL',KEYS[1])
          return flow.verifier`,
          1,
          "mx:gauth:" + state,
          hash(flow),
        ]);
        if (!code_verifier) return reply(400);
        const profile = await googleProfile(request, {
          client_id,
          client_secret,
          code,
          code_verifier,
          redirect_uri,
        });
        if (!profile) return reply(401);
        res.setHeader("Set-Cookie", [
          cookie("__Host-mx_flow", "", 0),
          cookie(
            "mx_session",
            sign(secret, "session", profile, sessionTTL),
            sessionTTL,
          ),
        ]);
        return redirect("/");
      }
      const user = verify(
        secret,
        "session",
        read(req, "mx_session"),
        sessionTTL,
      );
      const url = studioURL(env, {
        allowLoopbackHttp: Boolean(options.allowLoopbackHttp),
      });
      const configured = !!(client_id && client_secret);
      if (
        req.headers["x-mx-account"] &&
        req.headers["x-mx-account"] !== user?.sub
      )
        return reply(401);
      if (!user)
        return op === "me"
          ? reply(200, {
              configured,
              signedIn: false,
              user: null,
              consent: { numericTraceOptIn: false, replayVideoOptIn: false },
              ingestConfigured: !!url,
            })
          : reply(401);
      let input;
      if (op === "submit" || op === "consent" || op === "revoke-clip") {
        try {
          input = await body(req);
        } catch {
          return reply(400);
        }
      }
      if (op === "revoke-clip") {
        if (
          !input ||
          typeof input !== "object" ||
          Array.isArray(input) ||
          !Object.keys(input).every((k) => k === "ingestId") ||
          typeof input.ingestId !== "string" ||
          !/^[0-9a-f]{32}$/.test(input.ingestId)
        ) {
          return reply(400);
        }
        const db = options.feedbackDb ?? redis(env, request);
        const queueStore =
          options.revokeQueue ??
          (isRedisEnvConfigured(env) ? createRedisRevokeQueueStore(db) : null);
        const propagation = await enqueueOrDeliverStudioRevocation(env, {
          sub: user.sub,
          ingestId: input.ingestId,
          request,
          store: queueStore,
          clockSec: options.clockSec ?? now,
          allowLoopbackHttp: Boolean(options.allowLoopbackHttp),
          deadLetterOn4xx: false,
          ...(options.revokeOptions || {}),
        });
        if (propagation.status === "unconfigured") {
          return reply(503, { error: "Studio revocation unconfigured" });
        }
        if (!propagation.ok) {
          return reply(propagation.httpStatus, {
            error:
              propagation.status === "rejected"
                ? "Clip revocation rejected"
                : "Service unavailable",
            studioRevocation: {
              status: propagation.status,
              ...(propagation.idempotencyKey
                ? { idempotencyKey: propagation.idempotencyKey }
                : {}),
            },
          });
        }
        const studioRevocation = {
          status: propagation.status,
          ...(propagation.idempotencyKey
            ? { idempotencyKey: propagation.idempotencyKey }
            : {}),
          ...(propagation.nextAttemptAt !== undefined
            ? { nextAttemptAt: propagation.nextAttemptAt }
            : {}),
        };
        if (propagation.status === "confirmed") {
          const studioResult = propagation.result || {};
          return reply(200, {
            ok: true,
            ingestId: input.ingestId,
            revokedAt: propagation.revokedAt,
            nukedCount: Number.isInteger(studioResult.nukedCount)
              ? studioResult.nukedCount
              : 0,
            nukedIngestIds: Array.isArray(studioResult.nukedIngestIds)
              ? studioResult.nukedIngestIds
              : [],
            studioRevocation,
          });
        }
        return reply(202, {
          ok: true,
          ingestId: input.ingestId,
          revokedAt: propagation.revokedAt,
          studioRevocation,
        });
      }
      const db = options.feedbackDb ?? redis(env, request);
      const outcome = await feedback(db, user.sub, op, input, reply);
      if (op === "consent") {
        if (!outcome) return;
        const { consent, replayWithdrawn } = outcome;
        if (!replayWithdrawn) {
          return reply(200, { consent });
        }
        const queueStore =
          options.revokeQueue ??
          (isRedisEnvConfigured(env) ? createRedisRevokeQueueStore(db) : null);
        const propagation = await enqueueOrDeliverStudioRevocation(env, {
          sub: user.sub,
          request,
          store: queueStore,
          clockSec: options.clockSec ?? now,
          allowLoopbackHttp: Boolean(options.allowLoopbackHttp),
          ...(options.revokeOptions || {}),
        });
        if (!propagation.ok) {
          return reply(propagation.httpStatus, {
            error:
              propagation.status === "dead_lettered"
                ? "Studio revocation rejected"
                : "Service unavailable",
            consent,
            studioRevocation: {
              status: propagation.status,
              ...(propagation.idempotencyKey
                ? { idempotencyKey: propagation.idempotencyKey }
                : {}),
            },
          });
        }
        const studioRevocation = { status: propagation.status };
        if (propagation.idempotencyKey) {
          studioRevocation.idempotencyKey = propagation.idempotencyKey;
        }
        if (propagation.nextAttemptAt !== undefined) {
          studioRevocation.nextAttemptAt = propagation.nextAttemptAt;
        }
        return reply(propagation.httpStatus, { consent, studioRevocation });
      }
      const consent = outcome;
      if (op === "me")
        return reply(200, {
          configured,
          signedIn: true,
          user: { id: user.sub, name: user.name, email: user.email },
          consent,
          ingestConfigured: !!url,
        });
      if (op === "ingest-token") {
        if (!url) return reply(503);
        if (!consent.numericTraceOptIn && !consent.replayVideoOptIn)
          return reply(403);
        const token = sign(
          env.STUDIO_INGEST_SHARED_SECRET,
          "studio",
          { sub: user.sub, ...consent },
          600,
        );
        return reply(200, { url, token, expiresIn: 600 });
      }
    } catch {
      return reply(503, { error: "Service unavailable" });
    }
  };
}
