#!/usr/bin/env node
/*
 * Embed test: a normal customer web page (own origin) that builds in portraits with the 2 lines
 * from a demo link (files on another server, CORS). Many portraits, several sizes, phone + touch.
 * Best with a fake export (tools/fake_export.py): it also checks the direction by color code.
 *
 *   python edit.py …  → in the editor «Teilen» → link, e.g. http://localhost:8765/p/AbC…/
 *   node tools/test_embed.js http://localhost:8765/p/AbC…/ [count=24]
 */
const { chromium, devices } = require("playwright");

const base = process.argv[2];
const count = +(process.argv[3] || 24);
if (!base) { console.log("usage: node tools/test_embed.js <demo link> [count]"); process.exit(2); }
const sizes = ["64px", "120px", "200px", "320px"];
const cards = Array.from({ length: count }, (_, i) =>
  `<div class="c"><looking-portrait manifest="${base}manifest.json" style="width:${sizes[i % 4]};border-radius:50%"></looking-portrait><p>Person ${i + 1}</p></div>`).join("\n");
const PAGE = `<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kunde</title><style>body{font-family:sans-serif;margin:0}header{padding:20px}
.team{display:flex;flex-wrap:wrap;gap:20px;padding:20px;align-items:flex-end}.c{text-align:center}
.side{display:flex;gap:20px;padding:20px}.side>div{flex:1}</style></head><body>
<header><b>Kunde AG</b> <a href="#k" data-look-here>Kontakt</a></header>
<div class="side"><div><h1>Willkommen</h1><p>Text</p></div>
<looking-portrait id="main" manifest="${base}manifest.json" style="width:100%;max-width:400px"></looking-portrait></div>
<section class="team">${cards}</section>
<script src="${base}looking-portrait.js" defer></script></body></html>`;

let fails = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) fails++; };
// fake export color code: red = row, green = column (see tools/fake_export.py)
const decode = ([r, g]) => ({ row: (r - 40) / 25, col: (g - 40) / 25 });

async function run(browser, label, opts) {
  const ctx = await browser.newContext(opts);
  const page = await ctx.newPage();
  const errors = [];
  let bytes = 0;
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (/could not|no WebGL|WebGL may not|Too many/.test(m.text())) errors.push(m.text().slice(0, 160)); });
  page.on("response", async (r) => { try { bytes += (await r.body()).length; } catch {} });
  const t0 = Date.now();
  await page.goto(site);
  await page.waitForSelector("#main[data-ready]", { timeout: 60000 });
  const first = Date.now() - t0;
  await page.waitForTimeout(1500);
  // scroll through the page: every portrait must load and get the smooth flow
  const h = await page.evaluate(() => document.body.scrollHeight);
  for (let y = 0; y < h; y += 400) { await page.evaluate((y) => scrollTo(0, y), y); await page.waitForTimeout(250); }
  await page.waitForFunction(() => [...document.querySelectorAll("looking-portrait")].every((e) => e.view), null, { timeout: 60000 }).catch(() => {});
  const st = await page.evaluate(() => [...document.querySelectorAll("looking-portrait")].map((e) => (e.view ? "F" : e.img ? "2" : "-")).join(""));
  check(`${label}: all ${count + 1} portraits loaded with smooth flow (one WebGL context)`, /^F+$/.test(st), st);
  check(`${label}: no errors`, !errors.length, errors.slice(0, 3).join(" | "));
  console.log(`      ${label}: first portrait after ${first} ms, ${(bytes / 1e6).toFixed(1)} MB loaded`);
  // direction: pointer far right of the main portrait -> it turns right
  await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(300);
  await page.evaluate(() => { for (const e of document.querySelectorAll("looking-portrait")) { e.setAttribute("ease", "1"); e.setAttribute("range", "1"); } });
  const read = (sel) => page.evaluate((sel) => {
    const c = document.querySelector(sel).shadowRoot.querySelector("canvas");
    const t = document.createElement("canvas"); t.width = c.width; t.height = c.height;
    t.getContext("2d").drawImage(c, 0, 0);
    return [...t.getContext("2d").getImageData(c.width >> 1, c.height >> 1, 1, 1).data];
  }, sel);
  const box = await page.evaluate(() => { const r = document.querySelector("#main").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, w: innerWidth, h: innerHeight }; });
  const fake = (await page.evaluate((b) => fetch(b + "manifest.json").then((r) => r.json()), base)).alt === "test";
  if (opts.hasTouch) {
    await page.touchscreen.tap(2, box.y); await page.waitForTimeout(500);
    const l = decode(await read("#main"));
    await page.touchscreen.tap(box.w - 2, box.y); await page.waitForTimeout(500);
    const r = decode(await read("#main"));
    if (fake) check(`${label}: tap left / right -> head turns left / right`, l.col < 3 && r.col > 3, JSON.stringify({ l, r }));
  } else {
    await page.mouse.move(box.w - 2, box.y, { steps: 3 }); await page.waitForTimeout(500);
    const r = decode(await read("#main"));
    await page.mouse.move(2, box.y, { steps: 3 }); await page.waitForTimeout(500);
    const l = decode(await read("#main"));
    if (fake) check(`${label}: mouse left / right -> head turns left / right`, l.col < 3 && r.col > 3, JSON.stringify({ l, r }));
    // small cards: rendered small (less GPU work), big one: full frame
    const px = await page.evaluate(() => [...document.querySelectorAll("looking-portrait")].slice(0, 3).map((e) => e.shadowRoot.querySelector("canvas").width));
    check(`${label}: small portraits render small`, px[1] < px[0], JSON.stringify(px));
  }
  // frame rate while the mouse moves (software GPU in CI: only a rough number)
  const fps = await page.evaluate(() => new Promise((res) => { let n = 0; const t0 = performance.now(); const f = () => { n++; if (performance.now() - t0 < 2000) requestAnimationFrame(f); else res(n / 2); }; requestAnimationFrame(f); }));
  console.log(`      ${label}: ${fps} frames/s while idle-animating`);
  await ctx.close();
}

// the customer page runs on its own small server (another origin than the demo link)
let site;
const http = require("http");
const server = http.createServer((q, r) => { r.writeHead(200, { "Content-Type": "text/html; charset=utf-8" }); r.end(PAGE); });

(async () => {
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  const host = new URL(base).hostname === "localhost" ? "127.0.0.1" : "localhost";
  site = `http://${host}:${server.address().port}/`;
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  await run(browser, "desktop", { viewport: { width: 1440, height: 900 } });
  await run(browser, "phone", { ...devices["iPhone 13"] });
  await browser.close();
  server.close();
  console.log(fails ? `\n${fails} check(s) failed` : "\nall checks ok");
  process.exit(fails ? 1 : 0);
})();
