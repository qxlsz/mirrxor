import test from "node:test";
import assert from "node:assert/strict";
import { once } from "node:events";
import { readFileSync } from "node:fs";
import { relay } from "../loopback.mjs";

const read = (name) =>
  readFileSync(new URL("../public/" + name, import.meta.url), "utf8");
const pages = ["index.html", "pair.html", "privacy.html"];

test("every page carries the MX emblem, the shared icons and no old twin-arc mark", () => {
  const mark = /<svg class="mark" viewBox="0 0 512 512" aria-hidden="true">\s*<path\s+d="([^"]+)"\s*\/>\s*<path class="gem" d="([^"]+)" \/>/g;
  const seen = new Set();
  for (const name of pages) {
    const html = read(name);
    const marks = [...html.matchAll(mark)];
    assert.equal(marks.length, name === "index.html" ? 2 : 1, name);
    for (const [, body, gem] of marks) seen.add(body + "|" + gem);
    assert.ok(!html.includes("a12.1 12.1"), name);
    assert.ok(!html.includes("data:image/svg+xml"), name);
    for (const href of ["/favicon-32.png", "/favicon.svg", "/apple-touch-icon.png"])
      assert.ok(html.includes(`href="${href}"`), name + " " + href);
  }
  assert.equal(seen.size, 1);
  for (const sheet of ["styles.css", "pair.css", "privacy.css"]) {
    const css = read(sheet);
    assert.match(css, /--crimson: #e53945;/);
    assert.match(css, /--crimson: #d92d20;/);
    assert.match(css, /\.mark \.gem \{\s*fill: var\(--crimson\);/);
  }
});

test("favicon artwork is mirror-symmetric and centred on its dark tile", () => {
  const svg = read("favicon.svg");
  assert.match(svg, /<rect width="512" height="512" rx="112" fill="#08080a"\/>/);
  const [, dx, dy, zoom] = /translate\(([\d.]+) ([\d.]+)\) scale\(([\d.]+)\)/.exec(svg);
  assert.equal(+dx + 256 * zoom, 256);
  assert.equal(+dy + 256 * zoom, 256);
  const points = [...svg.matchAll(/points="([^"]+)"/g)].flatMap((m) => m[1].split(" "));
  assert.equal(points.length, 32);
  const set = new Set(points);
  for (const point of points) {
    const [x, y] = point.split(",").map(Number);
    assert.ok(set.has(512 - x + "," + y), point);
  }
  assert.equal(svg.match(/fill="#e53945"/g).length, 1);
});

test("the privacy page is static, self-contained and served at /privacy", async (t) => {
  const html = read("privacy.html");
  assert.ok(!/<script(?![^>]*src="\/theme\.js")/.test(html));
  assert.ok(!/<style|style=|\son[a-z]+=/.test(html));
  assert.match(html, /<h1>MirrXor Privacy Policy<\/h1>/);
  assert.match(html, /<strong>Effective date:<\/strong> December 29, 2026/);
  assert.match(html, /<footer>Built by Blood<\/footer>/);
  for (const [, href] of html.matchAll(/<a [^>]*href="([^"]+)"/g))
    assert.ok(href === "/" || href.startsWith("https://"), href);
  for (const name of ["index.html", "pair.html"])
    assert.ok(read(name).includes('<a href="/privacy">Privacy</a>'), name);
  const config = JSON.parse(
    readFileSync(new URL("../vercel.json", import.meta.url)),
  );
  assert.ok(
    config.rewrites.some(
      (rule) => rule.source === "/privacy" && rule.destination === "/privacy.html",
    ),
  );
  const server = relay().listen(0, "127.0.0.1");
  t.after(() => server.close());
  await once(server, "listening");
  const origin = "http://127.0.0.1:" + server.address().port;
  for (const [path, type, magic] of [
    ["/privacy", "text/html", "<!doctype html>"],
    ["/privacy.css", "text/css", "/* MirrXor privacy"],
    ["/favicon.svg", "image/svg+xml", "<svg"],
    ["/favicon-32.png", "image/png", "\x89PNG"],
    ["/apple-touch-icon.png", "image/png", "\x89PNG"],
  ]) {
    const response = await fetch(origin + path);
    assert.equal(response.status, 200, path);
    assert.equal(response.headers.get("content-type"), type);
    assert.match(response.headers.get("content-security-policy"), /default-src 'self'/);
    const bytes = Buffer.from(await response.arrayBuffer());
    assert.equal(bytes.subarray(0, magic.length).toString("latin1"), magic, path);
  }
  const png = readFileSync(new URL("../public/apple-touch-icon.png", import.meta.url));
  assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [180, 180]);
});
