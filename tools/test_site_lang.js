#!/usr/bin/env node
/*
 * Browser test for the languages of the web site (site/_build/build.py: LANG_JS, English at /, German under /de/,
 * the languages of site/_i18n/*.json under /fr/, /it/ …).
 *   python3 site/_build/build.py site /tmp/site --strict && (cd /tmp/site && python3 -m http.server 8012) &
 *   node tools/test_site_lang.js http://localhost:8012
 */
const { chromium } = require("playwright");
const base = (process.argv[2] || "http://localhost:8012").replace(/\/$/, "");
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
// English address -> German address (English is the standard and lives at the top)
const PAGES = [["/", "/de/"], ["/terms.html", "/de/agb.html"], ["/privacy.html", "/de/datenschutz.html"], ["/legal.html", "/de/impressum.html"], ["/gallery/sources.html", "/de/galerie/QUELLEN.html"],
  ["/eyes-follow-cursor.html", "/de/portraet-folgt-der-maus.html"]];

// the guide page has an address in the own language where people search in that language (site/_i18n/<code>.json "paths")
const GUIDE = { fr: "/yeux-suivent-la-souris.html", it: "/occhi-seguono-il-mouse.html", es: "/ojos-siguen-el-cursor.html", pt: "/olhos-seguem-o-mouse.html",
  zh: "/eyes-follow-cursor.html", ja: "/eyes-follow-cursor.html" };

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
  // choose a language in the menu
  const pick = async (page, lang) => { await page.click("details.langpick > summary"); await page.click(`details.langpick a[data-lang-pick="${lang}"]`); };

  // ---- first visit: the browser's language decides
  let { ctx, page } = await person("en-US");
  for (const [en, de] of PAGES) {
    await page.goto(base + en);
    await page.waitForTimeout(300);
    check(`englischer Browser: ${en} bleibt englisch`, path(page) === en && (await page.evaluate(() => document.documentElement.lang)) === "en", path(page));
    const left = await page.evaluate(leftGerman);
    check(`${en}: kein deutscher Text`, left.length === 0, "\n      " + left.join("\n      "));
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
    check(`${en}: alle Links gehen`, bad.length === 0, bad.join(", "));
    await page.goto(base + de);
    await page.waitForTimeout(300);
    check(`englischer Browser: ${de} führt zu ${en}`, path(page) === en, path(page));
  }
  await page.goto(`${base}/`);
  check("/: Links auf englische AGB, Datenschutz, Impressum, Quellen", await page.evaluate(() => ["/terms.html", "/privacy.html", "/legal.html", "/gallery/sources.html"].every((f) => document.querySelector(`a[href="${f}"]`))));
  check("/: «Try it free» öffnet den Editor auf Englisch", await page.evaluate(() => [...document.querySelectorAll('a[href*="editor.lookingportrait.com"]')].every((a) => a.href.endsWith("/start?lang=en"))));
  check("ohne Wahl kein Cookie", (await ctx.cookies()).length === 0);

  // ---- the person chooses German: it stays, on every page
  await pick(page, "de");
  await page.waitForURL(`${base}/de/`);
  check("Klick auf «DE»: deutsche Seite", path(page) === "/de/" && (await page.evaluate(() => document.documentElement.lang)) === "de");
  check("Wahl ist gemerkt (Cookie lp_lang=de)", (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === "de"));
  await page.goto(`${base}/de/agb.html`);
  await page.waitForTimeout(300);
  check("deutsch gewählt: /de/agb.html bleibt deutsch", path(page) === "/de/agb.html");
  await page.goto(`${base}/privacy.html`);
  await page.waitForTimeout(300);
  check("deutsch gewählt: /privacy.html führt zur deutschen Seite", path(page) === "/de/datenschutz.html", path(page));
  await pick(page, "en");
  await page.waitForURL(`${base}/privacy.html`);
  await page.goto(`${base}/de/`);
  await page.waitForTimeout(300);
  check("auf der Datenschutz-Seite «English» gewählt: Startseite ist englisch", path(page) === "/", path(page));
  await ctx.close();

  // ---- German browser: German pages. Robots (search engines): nobody is moved
  ({ ctx, page } = await person("de-CH"));
  for (const [en, de] of PAGES) {
    await page.goto(base + en);
    await page.waitForTimeout(300);
    check(`deutscher Browser: ${en} führt zu ${de}`, path(page) === de && (await page.evaluate(() => document.documentElement.lang)) === "de", path(page));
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
    check(`${de}: alle Links gehen`, bad.length === 0, bad.join(", "));
  }
  await page.goto(`${base}/de/`);
  check("/de/: «Gratis testen» öffnet den Editor auf Deutsch", await page.evaluate(() => [...document.querySelectorAll('a[href*="editor.lookingportrait.com"]')].every((a) => a.href.endsWith("/start?lang=de"))));
  check("/de/: Links auf deutsche AGB, Datenschutz, Impressum, Quellen", await page.evaluate(() => ["/de/agb.html", "/de/datenschutz.html", "/de/impressum.html", "/de/galerie/QUELLEN.html"].every((f) => document.querySelector(`a[href="${f}"]`))));
  await ctx.close();
  ctx = await browser.newContext({ locale: "de-CH", userAgent: "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" });
  page = await ctx.newPage();
  await page.goto(`${base}/`);
  await page.waitForTimeout(300);
  check("Suchmaschine: / bleibt / (keine Umleitung)", path(page) === "/" && (await page.evaluate(() => document.documentElement.lang)) === "en");
  await page.goto(`${base}/de/`);
  await page.waitForTimeout(300);
  check("Suchmaschine: /de/ bleibt /de/", path(page) === "/de/");
  await ctx.close();

  // ---- the other languages (made from the English pages): address /<code>/<English address>
  const MORE = [["fr", "fr-FR", "fr", /Des portraits qui vous/], ["it", "it-IT", "it", /Ritratti che/], ["es", "es-MX", "es", /Retratos que te/],
    ["pt", "pt-PT", "pt-BR", /Retratos que/], ["zh", "zh-CN", "zh-Hans", /肖像/], ["ja", "ja-JP", "ja", /ポートレート/]];
  for (const [code, locale, tag, h1] of MORE) {
    ({ ctx, page } = await person(locale));
    for (const [en] of PAGES) {
      const own = `/${code}${en === "/eyes-follow-cursor.html" ? GUIDE[code] : en}`;
      await page.goto(base + en);
      await page.waitForTimeout(300);
      check(`Browser ${locale}: ${en} führt zu ${own}`, path(page) === own && (await page.evaluate(() => document.documentElement.lang)) === tag, path(page));
      const info = await page.evaluate(async () => {
        const bad = [];
        for (const a of document.querySelectorAll("a[href]")) {
          const u = new URL(a.href);
          if (u.origin !== location.origin || u.pathname === location.pathname) continue;
          const r = await fetch(u.pathname);
          if (!r.ok) bad.push(u.pathname);
        }
        return { bad, alt: document.querySelectorAll('link[rel="alternate"][hreflang]').length, canon: (document.querySelector('link[rel="canonical"]') || {}).href || "", index: !/noindex/.test((document.querySelector('meta[name="robots"]') || {}).content || ""),
          menu: document.querySelectorAll("details.langpick a[data-lang-pick]").length, wide: document.documentElement.scrollWidth - innerWidth };
      });
      check(`${own}: alle Links gehen`, info.bad.length === 0, info.bad.join(", "));
      // pages for search engines (start page, guide) name every language; legal pages are "noindex" and name none
      check(`${own}: ${info.index ? "8 Sprachen + x-default im Kopf, eigene Adresse als canonical, " : ""}Menü mit 7 Sprachen, nichts zu breit`,
        (info.index ? info.alt === 9 && info.canon === `https://lookingportrait.com${own}` : info.alt === 0) && info.menu === 7 && info.wide <= 0, JSON.stringify(info));
    }
    await page.goto(`${base}/${code}/`);
    check(`/${code}/: Titel in dieser Sprache`, h1.test(await page.textContent("h1")), await page.textContent("h1"));
    check(`/${code}/: Editor öffnet in dieser Sprache`, await page.evaluate((c) => [...document.querySelectorAll('a[href*="editor.lookingportrait.com"]')].every((a) => a.href.endsWith("/start?lang=" + c)), code));
    check(`/${code}/: Links auf AGB, Datenschutz, Impressum, Quellen in dieser Sprache`, await page.evaluate((c) => ["/terms.html", "/privacy.html", "/legal.html", "/gallery/sources.html"].every((f) => document.querySelector(`a[href="/${c}${f}"]`)), code));
    check(`/${code}/: ohne Wahl kein Cookie`, (await ctx.cookies()).length === 0);
    await ctx.close();
  }
  ({ ctx, page } = await person("nl-NL"));
  await page.goto(`${base}/fr/`);
  await page.waitForTimeout(300);
  check("Browser in einer Sprache, die wir nicht haben: /fr/ führt zur englischen Seite", path(page) === "/", path(page));
  await pick(page, "ja");
  await page.waitForURL(`${base}/ja/`);
  check("«日本語» gewählt: Cookie lp_lang=ja", (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === "ja"));
  await page.goto(`${base}/terms.html`);
  await page.waitForTimeout(300);
  check("japanisch gewählt: /terms.html führt zu /ja/terms.html", path(page) === "/ja/terms.html", path(page));
  check("AGB in anderer Sprache: Hinweis, dass die deutsche Fassung gilt", /ドイツ語版/.test(await page.textContent("body")));
  await ctx.close();
  ctx = await browser.newContext({ locale: "de-CH", userAgent: "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)" });
  page = await ctx.newPage();
  await page.goto(`${base}/zh/`);
  await page.waitForTimeout(300);
  check("Suchmaschine: /zh/ bleibt /zh/", path(page) === "/zh/");
  const xml = await (await page.request.get(`${base}/sitemap.xml`)).text();
  check("Sitemap: Startseite und Anleitung in allen 8 Sprachen", ["", "de/", "fr/", "it/", "es/", "pt/", "zh/", "ja/"].every((l) => xml.includes(`<loc>https://lookingportrait.com/${l}</loc>`))
    && Object.entries(GUIDE).every(([l, p]) => xml.includes(`<loc>https://lookingportrait.com/${l}${p}</loc>`)) && xml.includes('hreflang="zh-Hans"') && xml.includes('hreflang="pt"') && !xml.includes('hreflang="pt-BR"'));
  check("Sitemap: / und /de/", xml.includes("<loc>https://lookingportrait.com/</loc>") && xml.includes("<loc>https://lookingportrait.com/de/</loc>") && !xml.includes("/en/"), xml.slice(0, 300));
  // ---- prices in CHF, EUR or USD: a guess from the time zone, a click changes it and is kept (cookie lp_cur)
  for (const [tz, want] of [["Europe/Zurich", "CHF"], ["Europe/Paris", "EUR"], ["America/New_York", "USD"], ["Asia/Tokyo", "USD"]]) {
    const c = await browser.newContext({ userAgent: UA, locale: "en-US", timezoneId: tz });
    const pg = await c.newPage();
    await pg.goto(base + "/");
    const amounts = () => pg.$$eval("#preise .amount", (els) => els.slice(0, 2).map((e) => e.textContent.trim()).join(" | "));
    const a = await amounts();
    check(`Währung ${tz}: ${want} 7 und ${want} 50`, a === `${want} 7 | ${want} 50`, a);
    if (tz === "Asia/Tokyo") {
      check("Ohne Wahl: kein Währungs-Cookie", !(await c.cookies()).some((k) => k.name === "lp_cur"));
      await pg.click('[data-set-cur="EUR"]');
      const b = await amounts();
      await pg.reload();
      const d = await amounts(), per = await pg.$eval("#preise .hot .per", (e) => e.innerText);
      check("Klick auf EUR: Preise in EUR, bleibt nach neu laden", b === "EUR 7 | EUR 50" && d === b && /EUR 5 per person/.test(per) && (await c.cookies()).some((k) => k.name === "lp_cur" && k.value === "EUR"), `${b} / ${d} / ${per}`);
      await pg.goto(base + "/de/");
      check("Deutsche Seite: gleiche Wahl", (await amounts()) === "EUR 7 | EUR 50");
    }
    await c.close();
  }
  await browser.close();
  console.log(`\n${n - fails} von ${n} Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
