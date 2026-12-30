import { createHmac, timingSafeEqual } from "node:crypto";

export const now = () => Math.floor(Date.now() / 1000);

function mac(secret, purpose, data) {
  const key = createHmac("sha256", secret)
    .update("mirrxor/v1/" + purpose)
    .digest();
  return createHmac("sha256", key).update(data).digest("base64url");
}

export function sign(secret, purpose, claims, ttl) {
  const iat = now();
  const data = Buffer.from(
    JSON.stringify({ ...claims, iat, exp: iat + ttl }),
  ).toString("base64url");
  return data + "." + mac(secret, purpose, data);
}

export function verify(secret, purpose, token, ttl) {
  if (!secret || !/^[\w-]{1,3800}\.[\w-]{43}$/.test(token)) return null;
  const [data, sig] = token.split(".");
  if (
    !timingSafeEqual(Buffer.from(mac(secret, purpose, data)), Buffer.from(sig))
  )
    return null;
  try {
    const claims = JSON.parse(Buffer.from(data, "base64url"));
    const { iat, exp, sub } = claims;
    if (
      Number.isSafeInteger(iat) &&
      Number.isSafeInteger(exp) &&
      iat <= now() &&
      exp > now() &&
      exp - iat <= ttl &&
      /^[\w-]{43}$/.test(sub)
    )
      return claims;
  } catch {}
  return null;
}
