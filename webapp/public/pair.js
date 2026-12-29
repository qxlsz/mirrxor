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
  if (Math.abs(Date.now() - timestampMs) > 60000)
    throw Object.assign(Error("Invalid reading"), { code: "STALE_READING" });
  return reading;
}

function connect(hello, onState, receive) {
  return new Promise((resolve, reject) => {
    const url = new URL("/relay", location.origin);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(url);
    const timer = setTimeout(() => finish("error"), 10000);
    let ended = false;
    const close = () => finish("closed");
    function finish(state) {
      if (ended) return;
      ended = true;
      clearTimeout(timer);
      removeEventListener("pagehide", close);
      ws.close();
      reject(Error("Pairing unavailable"));
      onState(state);
    }
    addEventListener("pagehide", close);
    ws.onclose = ({ code }) =>
      finish(code === 4001 ? "expired" : code === 1000 ? "closed" : "error");
    ws.onerror = () => finish("error");
    ws.onopen = () => ws.send(JSON.stringify(hello));
    let queue = Promise.resolve();
    ws.onmessage = ({ data }) => {
      queue = queue
        .then(async () => {
          if (ended) return;
          const msg = JSON.parse(data);
          await receive(
            msg,
            (details) => {
              clearTimeout(timer);
              resolve({ ...details, close });
            },
            () => !ended && ws.readyState === WebSocket.OPEN,
            ws,
          );
        })
        .catch(() => finish("error"));
    };
  });
}

export async function createPair({ onState, onReading }) {
  const { default: qrcode } = await import("./qr.mjs");
  const secret = crypto.getRandomValues(new Uint8Array(32));
  const key = await keyFor(secret, "decrypt");
  let token,
    connected = false,
    seq = 0;
  return connect({ type: "create" }, onState, async (msg, ready, active) => {
    if (!token && msg.type === "waiting") {
      token = msg.token;
      const qr = qrcode(0, "M");
      const link =
        location.origin +
        "/pair#v=1&t=" +
        token +
        "&k=" +
        encode(secret) +
        "&e=" +
        msg.expiresAt;
      qr.addData(link);
      secret.fill(0);
      qr.make();
      ready({
        qrDataUrl: qr.createDataURL(7),
        expiresAt: msg.expiresAt,
        async copyLink() {
          if (!active() || connected || Date.now() >= msg.expiresAt)
            throw Error("Link unavailable");
          await navigator.clipboard.writeText(link);
        },
      });
      onState("waiting");
    } else if (token && !connected && msg.type === "connected") {
      connected = true;
      onState("connected");
    } else if (connected && msg.type === "reading" && msg.seq === ++seq) {
      let reading;
      try {
        reading = await openReading(key, token, msg);
      } catch (err) {
        if (err?.code === "STALE_READING") return;
        throw err;
      }
      if (active()) onReading(reading);
    } else throw Error("Unexpected message");
  });
}

export async function joinManual(fragment, onState) {
  const match = /^#v=1&t=([\w-]{43})&k=([\w-]{43})&e=(\d{13})$/.exec(fragment);
  if (!match || Date.now() >= Number(match[3]))
    throw Error("Invalid or expired code");
  const [, token, raw] = match;
  const keyBytes = decode(raw);
  if (
    keyBytes.length !== 32 ||
    encode(keyBytes) !== raw ||
    encode(decode(token)) !== token
  )
    throw Error("Invalid or expired code");
  const key = await keyFor(keyBytes, "encrypt");
  let seq = 0;
  let notifyConnected;
  const handle = await connect(
    { type: "join", token },
    onState,
    (msg, ready, active, ws) => {
      if (msg.type !== "connected") throw Error("Unexpected message");
      ready({
        async send(bpm) {
          if (!validBpm(bpm) || !active()) throw Error("Invalid reading");
          const iv = crypto.getRandomValues(new Uint8Array(12));
          const payload = utf8.encode(
            JSON.stringify({ bpm, timestampMs: Date.now(), source: "manual" }),
          );
          const n = ++seq;
          const encrypted = await crypto.subtle.encrypt(
            parameters(iv, token, n),
            key,
            payload,
          );
          if (!active()) throw Error("Disconnected");
          ws.send(
            JSON.stringify({
              type: "reading",
              seq: n,
              box: btoa(
                String.fromCharCode(...iv, ...new Uint8Array(encrypted)),
              ),
            }),
          );
        },
      });
      notifyConnected = () => {
        if (active()) onState("connected");
      };
    },
  );
  Promise.resolve().then(() => queueMicrotask(() => notifyConnected?.()));
  return handle;
}
