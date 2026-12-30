// Loopback-only development server. Vercel uses api/*.mjs directly.
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { readFileSync } from "node:fs";
import { endpoint, trusted } from "./lib/relay.mjs";
import { memory } from "./lib/store.mjs";
import macRelease from "./api/mac-release.mjs";

const config = JSON.parse(
  readFileSync(new URL("vercel.json", import.meta.url)),
);
const types = {
  html: "text/html",
  js: "text/javascript",
  mjs: "text/javascript",
  css: "text/css",
};
export function relay(options = {}) {
  const settings = { origin: null, store: memory(), ...options };
  const server = createServer(
    { headersTimeout: 10000, requestTimeout: 15000 },
    (req, res) => {
      for (const { key, value } of config.headers[0].headers)
        res.setHeader(key, value);
      const path = (
        config.rewrites.find((r) => r.source === req.url)?.destination ??
        req.url
      ).split("?")[0];
      if (/^\/api\/(session|join|send|stop|poll|healthz)$/.test(path))
        return endpoint(path.slice(5), settings)(req, res);
      if (!trusted(req, settings.origin)) return res.writeHead(403).end();
      if (path === "/api/mac-release") return macRelease(req, res);
      if (path === "/api/auth/google/me" && req.method === "GET")
        return res
          .writeHead(200, { "Content-Type": "application/json" })
          .end(JSON.stringify({ configured: false, signedIn: false }));
      if (path === "/api/oura/auth" && req.method === "GET")
        return res.writeHead(200, { "Content-Type": "application/json" }).end(
          JSON.stringify({
            configured: false,
            linked: false,
            releases: "https://github.com/qxlsz/mirrxor/releases/latest",
          }),
        );
      if (!["GET", "HEAD"].includes(req.method))
        return res.writeHead(405).end();
      const file = path === "/" ? "/index.html" : path;
      if (/^\/[a-z]+\.(html|css|m?js)$/.test(file)) {
        try {
          const data = readFileSync(
            new URL("./public" + file, import.meta.url),
          );
          return res
            .writeHead(200, { "Content-Type": types[file.split(".")[1]] })
            .end(data);
        } catch {}
      }
      res.writeHead(404).end();
    },
  );
  server.maxConnections = 512;
  return server;
}
if (process.argv[1] === fileURLToPath(import.meta.url))
  relay().listen(Number(process.env.PORT || 8080), "127.0.0.1");
