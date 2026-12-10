#!/usr/bin/env node
/*
 * Browser test for the two languages of the web site (site/_build/build.py: LANG_JS, pages under /en/).
 *   python3 site/_build/build.py site /tmp/site && (cd /tmp/site && python3 -m http.server 8012) &
 *   node tools/test_site_lang.js http://localhost:8012
 */
const { chromium } = require("playwright");
const base = (process.argv[2] || "http://localhost:8012").replace(/\/$/, "");
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
const PAGES = ["", "agb.html", "datenschutz.html", "impressum.html", "galerie/QUELLEN.html"];

const leftGerman = () => {
  const GERMAN = /[äöüÄÖÜ]|\b(der|die|das|und|nicht|ist|eine?|für|mit|oder|wird|auf|noch|keine?|zum|zur|deine?|wie|von|sich|im|bei|den|dem|Sie|Ihre?)\b/;
  const out = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let x = w.nextNode(); x; x = w.nextNode()) {
    const el = x.parentNode, s = x.nodeValue.replace(/\s+/g, " ").trim();
    if (!s || /^(SCRIPT|STYLE)$/.test(el.tagName) || el.closest('[lang="de"]')) continue;
    if (GERMAN.test(s.replace(/Velázquez|Spiegelbergstrasse|Mütze/g, ""))) out.push(s.slice(0, 120));
  }
  return out;
};

(async () => {
  const browser = await chromium.launch();
  // a real person's browser: not marked as a robot
  const person = async (locale) => {
    const ctx = await browser.newContext({ locale, userAgent: UA });
    await ctx.addInitScript(() => Object.defineProperty(Navigator.prototype, "webdriver", { get: () => false }));
    return { ctx, page: await ctx.newPage() };
  };
  const path = (page) => new URL(page.url()).pathname;

  // ---- first visit: the browser's language decides
  let { ctx, page } = await person("en-US");
  for (const p of PAGES) {
    await page.goto(`${base}/${p}`);
    await page.waitForTimeout(300);
    check(`englischer Browser: /${p} führt zu /en/${p}`, path(page) === `/en/${p}`, path(page));
    const left = await page.evaluate(leftGerman);
    check(`/en/${p}: kein deutscher Text`, left.length === 0, "\n      " + left.join("\n      "));
    const bad = await page.evaluate(async () => {
      const out = [];
      for (const a of document.querySelectorAll("a[href]")) {
        const u = new URL(a.href);
        if (u.origin !== location.origin || u.pathname === location.pathname) continue;
        const r = await fetch(u.pathname);
        if (!r.ok) out.push(u.pathname);
      }
      return out;
    });
    check(`/en/${p}: alle Links gehen`, bad.length === 0, bad.join(", "));
  }
  await page.goto(`${base}/en/`);
  check("/en/: Links auf englische AGB, Datenschutz, Impressum, Quellen", await page.evaluate(() => ["agb.html", "datenschutz.html", "impressum.html", "galerie/QUELLEN.html"].every((f) => document.querySelector(`a[href="/en/${f}"]`))));
  check("/en/: «Try it free» öffnet den Editor auf Englisch", await page.evaluate(() => [...document.querySelectorAll('a[href*="editor.lookingportrait.com"]')].every((a) => a.href.endsWith("/start?lang=en"))));

  // ---- the person chooses German: it stays, on every page
  await page.click("a.lang");
  await page.waitForURL(`${base}/`);
  check("Klick auf «DE»: deutsche Seite", path(page) === "/" && (await page.evaluate(() => document.documentElement.lang)) === "de");
  check("Wahl ist gemerkt (Cookie lp_lang=de)", (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === "de"));
  await page.goto(`${base}/agb.html`);
  await page.waitForTimeout(300);
  check("deutsch gewählt: /agb.html bleibt deutsch", path(page) === "/agb.html");
  await page.goto(`${base}/en/datenschutz.html`);
  await page.waitForTimeout(300);
  check("deutsch gewählt: /en/datenschutz.html führt zur deutschen Seite", path(page) === "/datenschutz.html", path(page));
  await page.click("a.lang");
  await page.waitForURL(`${base}/en/datenschutz.html`);
  await page.goto(`${base}/`);
  await page.waitForTimeout(300);
  check("auf der Datenschutz-Seite «English» gewählt: Startseite ist englisch", path(page) === "/en/", path(page));
  await ctx.close();

  // ---- German browser, and robots (search engines): nobody is moved
  ({ ctx, page } = await person("de-CH"));
  await page.goto(`${base}/`);
  await page.waitForTimeout(300);
  check("deutscher Browser: / bleibt deutsch", path(page) === "/");
  check("/: «Gratis testen» öffnet den Editor auf Deutsch", await page.evaluate(() => [...document.querySelectorAll('a[href*="editor.lookingportrait.com"]')].every((a) => a.href.endsWith("/start?lang=de"))));
  check("ohne Wahl kein Cookie", (await ctx.cookies()).length === 0);
  await ctx.close();
  ctx = await browser.newContext({ locale: "en-US", userAgent: "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" });
  page = await ctx.newPage();
  await page.goto(`${base}/`);
  await page.waitForTimeout(300);
  check("Suchmaschine: / bleibt / (keine Umleitung)", path(page) === "/");
  await page.goto(`${base}/en/`);
  await page.waitForTimeout(300);
  check("Suchmaschine: /en/ bleibt /en/", path(page) === "/en/");
  await browser.close();
  console.log(`\n${n - fails} von ${n} Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
