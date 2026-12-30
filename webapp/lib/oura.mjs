import { createHash, createHmac, randomBytes } from "node:crypto";
import { trusted, body } from "./relay.mjs";
import { redis } from "./store.mjs";

const random = () => randomBytes(32).toString("base64url");
const hash = (x) => createHash("sha256").update(x).digest("base64url");
const cookie = (name, value, ttl) =>
  "__Secure-mx-" +
  name +
  "=" +
  encodeURIComponent(value) +
  "; Path=/api/oura; Secure; HttpOnly; SameSite=Lax; Max-Age=" +
  ttl;
const read = (req, name) =>
  decodeURIComponent(
    (req.headers.cookie || "")
      .split(/;\s*/)
      .find((c) => c.startsWith("__Secure-mx-" + name + "="))
      ?.split("=")[1] || "",
  );
const valid = (s) => /^[\w-]{43}$/.test(s || "");

function installer(env) {
  try {
    const url = new URL(env.PUBLIC_MAC_DMG_URL);
    if (url.protocol === "https:" && !url.username && !url.password)
      return {
        dmg: url.href,
        sha: /^[a-f\d]{64}$/i.test(env.PUBLIC_MAC_DMG_SHA256 || "")
          ? env.PUBLIC_MAC_DMG_SHA256
          : null,
      };
  } catch {}
  return { releases: "https://github.com/qxlsz/mirrxor/releases/latest" };
}

export function oura(op, env = process.env, request = fetch) {
  return async (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("Referrer-Policy", "no-referrer");
    const reply = (status, data = { error: "Unavailable" }) =>
      res
        .writeHead(status, { "Content-Type": "application/json" })
        .end(JSON.stringify(data));
    const redirect = (url) =>
      res.writeHead(303, { Location: String(url) }).end();
    try {
      const origin = env.PUBLIC_ORIGIN;
      const post = op === "disconnect" || op === "heartrate";
      if (req.method !== (post ? "POST" : "GET")) return reply(405);
      if (
        !trusted(req, origin) ||
        (op !== "callback" &&
          ((post && req.headers.origin !== origin) ||
            (req.headers["sec-fetch-site"] &&
              req.headers["sec-fetch-site"] !== "same-origin")))
      )
        return reply(403);
      const query = new URL(req.url, origin).searchParams;
      if (post && query.size) return reply(400);
      if (op === "disconnect") {
        res.setHeader("Set-Cookie", [
          cookie("token", "", 0),
          cookie("flow", "", 0),
        ]);
        return reply(200, { linked: false });
      }
      const client_id = env.OURA_CLIENT_ID,
        client_secret = env.OURA_CLIENT_SECRET;
      const configured = !!(client_id && client_secret);
      const token = read(req, "token");
      if (!configured || (op === "auth" && !query.size))
        return reply(200, {
          configured,
          linked: configured && !!token,
          ...installer(env),
        });
      const redirect_uri = origin + "/api/oura/callback";
      const key = (state, flow) => "mx:oura:" + hash(state + "." + flow);
      // Redis holds only a one-time seed. Reconstruct the verifier with the server secret.
      const verifier = (seed) =>
        createHmac("sha256", client_secret).update(seed).digest("base64url");
      const signal = AbortSignal.timeout(8000);
      const headers = { "User-Agent": "MirrXor/1.0 (" + origin + ")" };
      if (op === "auth") {
        if (query.get("start") !== "1") return reply(400);
        const state = random(),
          flow = random(),
          seed = random();
        await redis(
          env,
          request,
        )(["SET", key(state, flow), seed, "EX", 300, "NX"]);
        res.setHeader("Set-Cookie", cookie("flow", flow, 300));
        const url = new URL("https://cloud.ouraring.com/oauth/authorize");
        url.search = new URLSearchParams({
          client_id,
          redirect_uri,
          response_type: "code",
          scope: "heartrate",
          state,
          code_challenge: hash(verifier(seed)),
          code_challenge_method: "S256",
        });
        return redirect(url);
      }
      if (op === "callback") {
        const state = query.get("state"),
          flow = read(req, "flow"),
          code = query.get("code");
        if (
          !valid(state) ||
          !valid(flow) ||
          !code ||
          code.length > 2048 ||
          query.getAll("state").length !== 1 ||
          query.getAll("code").length !== 1
        )
          return reply(403);
        let seed;
        try {
          seed = await redis(env, request)(["GETDEL", key(state, flow)]);
        } catch {
          return reply(403);
        }
        if (!valid(seed)) return reply(403);
        const response = await request("https://api.ouraring.com/oauth/token", {
          method: "POST",
          signal,
          redirect: "error",
          headers,
          body: new URLSearchParams({
            client_id,
            client_secret,
            code,
            redirect_uri,
            grant_type: "authorization_code",
            code_verifier: verifier(seed),
          }),
        });
        if (!response.ok) return reply(502);
        const { access_token, expires_in } = await response.json();
        const ttl = Math.min(1800, Math.floor(expires_in ?? 1800));
        if (
          typeof access_token !== "string" ||
          !access_token ||
          encodeURIComponent(access_token).length > 3800 ||
          !(ttl > 0)
        )
          return reply(502);
        res.setHeader("Set-Cookie", [
          cookie("flow", "", 0),
          cookie("token", access_token, ttl),
        ]);
        return redirect("/#oura");
      }
      if (!token) return reply(401);
      let range;
      try {
        range = await body(req);
      } catch {
        return reply(400);
      }
      const { start, end } = range || {};
      if (
        !Number.isSafeInteger(start) ||
        !Number.isSafeInteger(end) ||
        start < 0 ||
        end < start ||
        end - start > 1800000 ||
        end > Date.now() + 60000
      )
        return reply(400);
      const url = new URL(
        "https://api.ouraring.com/v2/usercollection/heartrate",
      );
      url.search = new URLSearchParams({
        start_datetime: new Date(start).toISOString(),
        end_datetime: new Date(end + 1).toISOString(),
      });
      const samples = [];
      for (let i = 0; i < 5; i++) {
        const response = await request(url, {
          signal,
          redirect: "error",
          headers: { ...headers, Authorization: "Bearer " + token },
        });
        if (response.status === 401) {
          res.setHeader("Set-Cookie", cookie("token", "", 0));
          return reply(401);
        }
        if (!response.ok) return reply(502);
        const { data, next_token } = await response.json();
        for (const { timestamp, bpm } of data) {
          const timestampMs = Date.parse(timestamp);
          if (
            timestampMs >= start &&
            timestampMs <= end &&
            Number.isFinite(bpm) &&
            bpm > 0 &&
            bpm <= 300
          )
            samples.push({ timestampMs, bpm });
        }
        if (!next_token) return reply(200, { samples });
        url.searchParams.set("next_token", next_token);
      }
      return reply(502);
    } catch {
      return reply(503);
    }
  };
}
