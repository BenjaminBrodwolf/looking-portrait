#!/usr/bin/env node
/*
 * Browser test of the admin's numbers page web/stats.html.
 * Started by tools/test_stats.py:   node tools/test_stats.js <base-url> <admin-cookie> [shots-dir]
 * Data at the start: 3 accounts (Marc is deleted), 6 portraits of customers, 2 payments (CHF 16).
 */
const { chromium } = require("playwright");
const [base, admin, shots] = process.argv.slice(2);
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const host = new URL(base).hostname;

(async () => {
  const browser = await chromium.launch();
  const errors = [];
  const open = async (viewport, extra = {}) => {
    const ctx = await browser.newContext({ viewport, locale: "de-CH", deviceScaleFactor: shots ? 2 : 1, ...extra });
    await ctx.addCookies([{ name: "lp_session", value: admin, domain: host, path: "/" }]);
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(String(e)));
    return page;
  };
  const shot = async (page, name, full = true) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage: full }); };

  const a = await open({ width: 1440, height: 900 });
  await a.goto(base + "/web/stats.html");
  await a.waitForSelector("#tiles .tile");
  const tiles = await a.$$eval("#tiles .tile", (t) => Object.fromEntries(t.map((x) => [x.querySelector(".k").textContent, x.querySelector(".v").textContent.trim()])));
  check("Kacheln: Konten, Portraits, Einnahmen", tiles["Konten"] === "3" && tiles["Portraits"] === "5" && tiles["Einnahmen"].replace(/\s+/g, " ") === "CHF 7.00EUR 9.00", JSON.stringify(tiles));
  check("11 Diagramme mit je 30 Tagen", (await a.$$eval("#charts .card", (c) => c.length)) === 11 && (await a.$$eval("#charts .card:nth-child(3) .col", (c) => c.length)) === 30);
  check("Registrierungen: Balken von heute hat 2 Teile (selbst, eingeladen)", (await a.$$eval("#charts .card:nth-child(3) .col:last-child b", (b) => b.length)) === 2);
  await a.hover("#charts .card:nth-child(3) .col:last-child");
  const tip = await a.textContent("#tip");
  check("Maus auf dem Balken zeigt Tag und Zahlen", tip.includes("Selbst registriert: 2") && tip.includes("Eingeladen: 1"), tip);
  // visitors of the web site: 5 today (2 from China), 6 page views
  check("Kachel «Besucher der Webseite»", tiles["Besucher der Webseite"] === "5" && (await a.textContent("#tiles")).includes("aus China: 2"), JSON.stringify(tiles));
  check("Diagramm Besucher: Balken von heute hat 2 Teile (andere Länder, China)", (await a.$$eval("#charts .card:first-child .col:last-child b", (b) => b.length)) === 2);
  await a.hover("#charts .card:first-child .col:last-child");
  const tipWeb = await a.textContent("#tip");
  check("Maus auf dem Balken: Besucher nach China und anderen Ländern", tipWeb.includes("Andere Länder: 3") && tipWeb.includes("China: 2"), tipWeb);
  const lands = await a.$$eval("#geoCountries .name", (x) => x.map((e) => e.textContent));
  check("Länder mit Namen, China zuerst und markiert", lands.join("|") === "China|Unbekannt|Schweiz|Vereinigte Staaten" && (await a.$$eval("#geoCountries b.cn", (b) => b.length)) === 1 && (await a.textContent("#cnSum")).includes("40.0 %"), lands.join("|") + " " + (await a.textContent("#cnSum")));
  const langs = await a.$$eval("#geoLangs .name", (x) => x.map((e) => e.textContent));
  const srcs = await a.$$eval("#geoSources .name", (x) => x.map((e) => e.textContent));
  check("Sprache der Seite und Herkunft", langs.join("|") === "English|中文|Deutsch" && srcs[0] === "Direkt oder unbekannt" && srcs.includes("baidu.com"), langs.join("|") + " / " + srcs.join("|"));
  check("Hinweis: ohne Cookie, Quelle der Länder-Daten", (await a.textContent("#webNote")).includes("Ohne Cookie") && !!(await a.$('a[href="https://db-ip.com"]')));
  await a.mouse.move(5, 5);
  check("Nav: Statistik ist markiert, Link in der Kopfzeile", (await a.textContent("nav.pages a[aria-current]")) === "Statistik");
  const rows = await a.$$eval("#portraits tbody tr", (r) => r.length);
  await a.click('#pFilter [data-f="paid"]');
  const paid = await a.$$eval("#portraits tbody tr", (r) => r.map((x) => x.cells[0].textContent));
  check("Portrait-Liste: Filter «Bezahlt»", rows === 5 && paid.length === 2 && paid.includes("anna-1") && paid.includes("anna-3"), `${rows} ${paid}`);
  await a.click('#pFilter [data-f=""]');
  check("Vom Test zum Kauf: 4 Stufen", (await a.$$eval("#funnel .bar", (b) => b.length)) === 4);
  check("Konten-Tabelle", (await a.$$eval("#customers tbody tr", (r) => r.length)) === 3);
  await a.click('#range [data-d="7"]');
  await a.waitForFunction(() => document.querySelectorAll("#charts .card:nth-child(3) .col").length === 7);
  check("Zeitraum 7 Tage", true);
  await a.click("#dayTable summary");
  check("Tabelle mit allen Tagen", (await a.$$eval("#days tbody tr", (r) => r.length)) === 7);
  await a.click("#dayTable summary");
  await a.click('#range [data-d="30"]');
  await a.waitForFunction(() => document.querySelectorAll("#charts .card:nth-child(3) .col").length === 30);
  await shot(a, "1-statistik");
  await a.click('#portraits [data-open="anna-1"]');
  await a.waitForURL(/editor\.html\?head=anna-1/);
  check("«Öffnen» zeigt das Portrait im Editor (im Konto der Kundin)", true);
  await a.goto(base + "/web/editor.html");
  check("Editor: Link «Statistik» für den Admin", !!(await a.waitForSelector('a[href="stats.html"]')));

  // ---- English: no German text left
  const e = await open({ width: 1440, height: 900 }, { locale: "en-GB" });
  await e.goto(base + "/web/stats.html?lang=en");
  await e.waitForSelector("#tiles .tile");
  await e.hover("#charts .card:nth-child(3) .col:last-child");
  const tipEn = await e.textContent("#tip");
  await e.mouse.move(5, 5);
  await e.click("#dayTable summary");
  await e.waitForTimeout(300);
  const missing = await e.evaluate(() => window.LookingPortraitLang.missing);
  check("Englisch: jeder Text hat eine Zeile in i18n-en.js", missing.length === 0, "\n  " + missing.join("\n  "));
  check("Englisch: Titel, Kachel, Hinweis am Balken", (await e.textContent("h1")) === "Statistics" && (await e.textContent("#tiles .tile .k")) === "Accounts" && tipEn.includes("Signed up themselves: 2"), tipEn);
  await e.click("#dayTable summary");
  await shot(e, "2-statistik-englisch");

  // ---- phone, dark
  const m = await open({ width: 390, height: 844 }, { colorScheme: "dark" });
  await m.goto(base + "/web/stats.html");
  await m.waitForSelector("#tiles .tile");
  check("Handy: Seite ist nicht breiter als der Bildschirm", await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), String(await m.evaluate(() => document.documentElement.scrollWidth)));
  await shot(m, "3-statistik-handy-dunkel");

  check("Keine Fehler in der Seite", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(`\n${n - fails} von ${n} Browser-Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})();
