// Loopback-only development server. Keep OAuth offline in development.
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { readFileSync } from "node:fs";
import { trusted } from "./lib/relay.mjs";
import { memory } from "./lib/store.mjs";
import { shortcutMemory } from "./lib/shortcut.mjs";
import { dispatch } from "./lib/router.mjs";

const config = JSON.parse(
  readFileSync(new URL("vercel.json", import.meta.url)),
);
const types = {
  html: "text/html",
  js: "text/javascript",
  mjs: "text/javascript",
  css: "text/css",
  woff2: "font/woff2",
  json: "application/json",
  bin: "application/octet-stream",
  svg: "image/svg+xml",
  png: "image/png",
};
export function relay(options = {}) {
  const settings = {
    origin: null,
    store: memory(),
    shortcutStore: shortcutMemory(),
    ...options,
  };
  const server = createServer(
    { headersTimeout: 10000, requestTimeout: 15000 },
    (req, res) => {
      for (const { key, value } of config.headers[0].headers)
        res.setHeader(key, value);
      const path = req.url.split("?", 1)[0];
      if (
        path === "/healthz" ||
        path.startsWith("/api/shortcut/") ||
        /^\/api\/(session|create|join|send|stop|poll|healthz)$/.test(path)
      )
        return dispatch(req, res, { relay: settings });
      if (!trusted(req, settings.origin)) return res.writeHead(403).end();
      if (path === "/api/mac-release" || path === "/api/model-config")
        return dispatch(req, res);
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
      if (path === "/shortcuts/MirrXor-Watch-Sync.shortcut") {
        try {
          const data = readFileSync(
            new URL("./public" + path, import.meta.url),
          );
          return res
            .writeHead(
              200,
              Object.fromEntries(
                config.headers
                  .find((rule) => rule.source === path)
                  .headers.map((h) => [h.key, h.value]),
              ),
            )
            .end(data);
        } catch {
          return res.writeHead(404).end();
        }
      }
      const file =
        path === "/"
          ? "/index.html"
          : path === "/pair" || path === "/privacy"
            ? path + ".html"
            : path;
      if (
        /^\/([a-z0-9_-]+\.(html|css|m?js)|favicon\.svg|favicon-32\.png|apple-touch-icon\.png|fonts\/[a-z\d-]+\.woff2|models\/[a-z0-9_.-]+\.(json|bin))$/.test(
          file,
        )
      ) {
        try {
          const data = readFileSync(
            new URL("./public" + file, import.meta.url),
          );
          return res
            .writeHead(200, { "Content-Type": types[file.split(".").pop()] })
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
