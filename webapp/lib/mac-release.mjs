export default function macRelease(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.writeHead(405, { Allow: "GET" }).end();
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(
    JSON.stringify({
      ok: true,
      app: "MirrXor",
      version: process.env.PUBLIC_MAC_DMG_VERSION || "0.4.1",
      url: process.env.PUBLIC_MAC_DMG_URL || null,
      sha256: process.env.PUBLIC_MAC_DMG_SHA256 || null,
      notes:
        process.env.PUBLIC_MAC_DMG_NOTES ||
        "MirrXor for Apple Silicon (experimental local POS)",
    }),
  );
}
