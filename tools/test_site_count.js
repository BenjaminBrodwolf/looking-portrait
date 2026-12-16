#!/usr/bin/env node
/*
 * Test of the visit counter in the pages of the web site (COUNT_JS in site/_build/build.py).
 *   python3 site/_build/build.py site /tmp/site-out && node tools/test_site_count.js /tmp/site-out
 * The browser sees the built files as https://lookingportrait.com. The messages to the editor server are caught here.
 */
const { chromium } = require("playwright");
const fs = require("fs"), path = require("path");
const out = process.argv[2];
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".json": "application/json", ".css": "text/css", ".svg": "image/svg+xml" };

(async () => {
  // without this flag the browser says «I am a robot» (navigator.webdriver) and the page does not count
  const browser = await chromium.launch({ args: ["--disable-blink-features=AutomationControlled"] });
  const open = async (locale, robot = false) => {
    const ctx = await browser.newContext({ locale, userAgent: "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36" });
    if (robot) await ctx.addInitScript(() => Object.defineProperty(navigator, "webdriver", { get: () => true }));
    const hits = [];
    await ctx.route("**/*", (route) => {
      const req = route.request(), u = new URL(req.url());
      if (u.hostname === "editor.lookingportrait.com" && u.pathname === "/api/visit") {
        hits.push({ method: req.method(), body: JSON.parse(req.postData() || "{}"), type: req.headers()["content-type"] || "" });
        return route.fulfill({ status: 204, body: "" });
      }
      if (u.hostname !== "lookingportrait.com") return route.abort();
      let f = path.join(out, decodeURIComponent(u.pathname));
      if (f.endsWith(path.sep) || (fs.existsSync(f) && fs.statSync(f).isDirectory())) f = path.join(f, "index.html");
      if (!fs.existsSync(f)) return route.fulfill({ status: 404, body: "" });
      route.fulfill({ status: 200, body: fs.readFileSync(f), contentType: TYPES[path.extname(f)] || "application/octet-stream" });
    });
    return { page: await ctx.newPage(), hits, ctx };
  };

  const en = await open("en-US");
  await en.page.goto("https://lookingportrait.com/", { waitUntil: "domcontentloaded" });
  await en.page.waitForTimeout(500);
  check("Startseite: 1 Meldung mit der Adresse der Seite", en.hits.length === 1 && en.hits[0].method === "POST" && en.hits[0].body.p === "/" && en.hits[0].body.r === "", JSON.stringify(en.hits));
  check("Einfache Meldung (kein Vorab-Aufruf nötig)", en.hits[0].type.startsWith("text/plain"), en.hits[0].type);
  check("Kein Cookie, nichts im Speicher des Geräts", (await en.ctx.cookies()).length === 0 && (await en.page.evaluate(() => localStorage.length + sessionStorage.length)) === 0,
    JSON.stringify(await en.ctx.cookies()));
  await en.page.goto("https://lookingportrait.com/privacy.html", { waitUntil: "domcontentloaded" });
  await en.page.waitForTimeout(500);
  check("Zweite Seite: zweite Meldung, die eigene Seite ist keine Herkunft", en.hits.length === 2 && en.hits[1].body.p === "/privacy.html" && en.hits[1].body.r === "", JSON.stringify(en.hits));

  const zh = await open("zh-CN");
  await zh.page.goto("https://lookingportrait.com/", { waitUntil: "domcontentloaded" });
  await zh.page.waitForURL("https://lookingportrait.com/zh/", { waitUntil: "commit" });
  await zh.page.waitForTimeout(500);
  check("Chinesischer Browser: wird zu /zh/ geleitet und zählt nur dort, einmal", zh.hits.length === 1 && zh.hits[0].body.p === "/zh/", JSON.stringify(zh.hits));

  const bot = await open("en-US", true);
  await bot.page.goto("https://lookingportrait.com/", { waitUntil: "domcontentloaded" });
  await bot.page.waitForTimeout(500);
  check("Gesteuerter Browser (Roboter): keine Meldung", bot.hits.length === 0, JSON.stringify(bot.hits));

  await browser.close();
  console.log(`\n${n - fails} von ${n} Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})();
