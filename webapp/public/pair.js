const utf8 = new TextEncoder();
const encode = (bytes) =>
  btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");
const decode = (text) =>
  Uint8Array.from(atob(text.replaceAll("-", "+").replaceAll("_", "/")), (c) =>
    c.charCodeAt(0),
  );
const keyFor = (raw, usage) =>
  crypto.subtle.importKey("raw", raw, "AES-GCM", false, [usage]);
const parameters = (iv, token, seq) => ({
  name: "AES-GCM",
  iv,
  additionalData: utf8.encode("v1:" + token + ":" + seq),
});
const validBpm = (n) => Number.isFinite(n) && n >= 25 && n <= 250;

export async function openReading(key, token, { box, seq }) {
  const combined = decode(box);
  const data = await crypto.subtle.decrypt(
    parameters(combined.slice(0, 12), token, seq),
    key,
    combined.slice(12),
  );
  const reading = JSON.parse(
    new TextDecoder("utf-8", { fatal: true }).decode(data),
  );
  const { bpm, timestampMs, source } = reading;
  if (
    Object.keys(reading).length !== 3 ||
    !validBpm(bpm) ||
    !Number.isSafeInteger(timestampMs) ||
    !["watch", "manual"].includes(source)
  )
    throw Error("Invalid reading");
  return Math.abs(Date.now() - timestampMs) <= 60000 ? reading : null;
}

async function request(op, data, auth = {}, cursor = 0) {
  const headers = {};
  if (auth.token) {
    headers.Authorization = "Bearer " + auth.token;
    headers["X-Session-Id"] = auth.sessionId;
  }
  if (op === "poll") headers["X-Cursor"] = String(cursor);
  else headers["Content-Type"] = "application/json";
  const response = await fetch("/api/" + op, {
    method: op === "poll" ? "GET" : "POST",
    headers,
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(6000),
    keepalive: op === "stop",
    redirect: "error",
    cache: "no-store",
    credentials: "omit",
    mode: "same-origin",
  });
  if (!response.ok) throw Error("Pairing unavailable");
  if (response.status !== 204) return response.json();
}

function connection(auth, onState, receive, delay) {
  let ended = false,
    timer,
    cursor = 0;
  function close(state = "closed", alreadyStopped = false) {
    if (ended) return;
    ended = true;
    clearTimeout(timer);
    removeEventListener("pagehide", leave);
    removeEventListener("offline", leave);
    if (!alreadyStopped) request("stop", {}, auth).catch(() => {});
    onState(state);
  }
  const leave = () => close();
  async function poll() {
    try {
      const msg = await request("poll", undefined, auth, cursor);
      if (ended) return;
      if (msg.status === "stopped") return close("closed", true);
      if (msg.status === "connected") {
        receive.connected?.();
        if (ended) return;
        const arrived = performance.now();
        for (const frame of msg.frames) {
          if (
            !Number.isSafeInteger(frame.seq) ||
            frame.seq <= cursor ||
            frame.seq > msg.seq
          )
            throw Error();
          cursor = frame.seq;
          const value = await receive.open(frame);
          if (ended) return;
          if (value && msg.now - frame.at < 10000)
            receive.read({ ...value, arrived: arrived - (msg.now - frame.at) });
        }
      } else if (msg.status !== "waiting") throw Error();
      if (!ended) timer = setTimeout(poll, delay);
    } catch {
      close("error");
    }
  }
  addEventListener("pagehide", leave);
  addEventListener("offline", leave);
  timer = setTimeout(poll, delay);
  return { close, active: () => !ended };
}

export async function createPair({ onState, onReading }) {
  const { default: qrcode } = await import("./qr.mjs");
  const secret = crypto.getRandomValues(new Uint8Array(32));
  const key = await keyFor(secret, "decrypt");
  const { invite, sessionId, viewerToken, expiresAt, now } = await request(
    "session",
    {},
  );
  const deadline = performance.now() + expiresAt - now;
  const link =
    location.origin +
    "/pair#v=1&t=" +
    invite +
    "&k=" +
    encode(secret) +
    "&e=" +
    expiresAt;
  secret.fill(0);
  const qr = qrcode(0, "M");
  qr.addData(link);
  qr.make();
  let connected = false;
  const auth = { sessionId, token: viewerToken };
  const session = connection(
    auth,
    (state) => onState(!connected && state === "closed" ? "expired" : state),
    {
      open: (frame) => openReading(key, invite, frame),
      read: onReading,
      connected() {
        if (!connected) {
          connected = true;
          onState("connected");
        }
      },
    },
    1500,
  );
  onState("waiting");
  return {
    close: session.close,
    deadline,
    qrDataUrl: qr.createDataURL(7),
    async copyLink() {
      if (!session.active() || connected || performance.now() >= deadline)
        throw Error("Link unavailable");
      await navigator.clipboard.writeText(link);
    },
  };
}

export function parseInvite(fragment) {
  const match = /^#v=1&t=([\w-]{43})&k=([\w-]{43})&e=(\d{13})$/.exec(fragment);
  if (!match || match.slice(1, 3).some((s) => encode(decode(s)) !== s))
    throw Error("Invalid code");
  return match;
}

export async function joinManual(fragment, onState) {
  const [, invite, raw] = parseInvite(fragment);
  const key = await keyFor(decode(raw), "encrypt");
  const { sessionId, senderToken } = await request("join", { invite });
  const auth = { sessionId, token: senderToken };
  const session = connection(auth, onState, {}, 8000);
  let seq = 0,
    busy = false;
  return {
    close: session.close,
    async send(bpm) {
      if (!validBpm(bpm) || !session.active() || busy)
        throw Error("Invalid reading");
      busy = true;
      try {
        const iv = crypto.getRandomValues(new Uint8Array(12));
        const bytes = utf8.encode(
          JSON.stringify({ bpm, timestampMs: Date.now(), source: "manual" }),
        );
        const encrypted = await crypto.subtle.encrypt(
          parameters(iv, invite, ++seq),
          key,
          bytes,
        );
        if (!session.active()) throw Error();
        const box = btoa(
          String.fromCharCode(...iv, ...new Uint8Array(encrypted)),
        );
        await request("send", { seq, box }, auth);
        if (!session.active()) throw Error();
      } catch {
        session.close("error");
        throw Error("Disconnected");
      } finally {
        busy = false;
      }
    },
  };
}
