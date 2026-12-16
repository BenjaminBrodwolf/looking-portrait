#!/usr/bin/env node
/*
 * Browser test of the editor pages in English and in the other languages (web/i18n.js, web/i18n-en.js, i18n-fr.js …).
 * Started by tools/test_i18n.py:
 *   node tools/test_i18n.js <base-url> <session-cookie> <admin-cookie> <share-token> [shots-dir]
 * It opens every page in an English browser and lists German text that is left.
 */
const { chromium } = require("playwright");
const [base, cookie, admin, token, shots] = process.argv.slice(2);
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const host = new URL(base).hostname;

// German text that is still on the page (texts and the attributes people see or hear)
const leftGerman = () => {
  const GERMAN = /[äöüÄÖÜ]|\b(der|die|das|und|nicht|ist|eine?|für|mit|oder|wird|auf|noch|keine?|zum|zur|deine?|du|wie|von|sich|im|bei|den|dem)\b/;
  const skip = (el) => {
    for (; el && el.nodeType === 1; el = el.parentNode) {
      if (el.hasAttribute("data-no-i18n")) return true;
      if (el.tagName === "BUTTON") return false;
      if (/^(SCRIPT|STYLE|PRE|CODE|TEXTAREA|NOSCRIPT)$/.test(el.tagName)) return true;
    }
    return false;
  };
  const out = new Set();
  const w = document.createTreeWalker(document.documentElement, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  for (let x = w.nextNode(); x; x = w.nextNode()) {
    if (x.nodeType === 3) {
      const s = x.nodeValue.replace(/\s+/g, " ").trim();
      if (s && !skip(x.parentNode) && GERMAN.test(s)) out.add(s);
    } else if (!skip(x)) {
      for (const a of ["title", "placeholder", "aria-label", "alt"]) {
        const v = x.getAttribute(a);
        if (v && GERMAN.test(v)) out.add(`[${a}] ${v}`);
      }
    }
  }
  if (GERMAN.test(document.title)) out.add("[title of the page] " + document.title);
  return [...out];
};

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const errors = [], notListed = new Map();
  const open = async (locale, session) => {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale, timezoneId: "Europe/Berlin" });  // Europe outside Switzerland: prices in EUR
    if (session) await ctx.addCookies([{ name: "lp_session", value: session, domain: host, path: "/" }]);
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(String(e)));
    return { ctx, page };
  };
  const english = async (page, name) => {
    await page.waitForTimeout(500);
    const left = await page.evaluate(leftGerman);
    check(`${name}: kein deutscher Text mehr`, left.length === 0, "\n      " + left.join("\n      "));
    for (const m of await page.evaluate(() => window.LookingPortraitLang.missing)) if (!notListed.has(m)) notListed.set(m, name);
    if (shots) await page.screenshot({ path: `${shots}/${name.replace(/[^a-z0-9]+/gi, "-")}.png`, fullPage: true });
  };
  const txt = (page, q) => page.$eval(q, (e) => e.textContent.replace(/\s+/g, " ").trim());
  const openAll = (page) => page.$$eval("details", (l) => l.forEach((d) => { if (!d.closest("header")) d.open = true; }));

  // ---- pages without login, English browser
  let { ctx, page } = await open("en-US");
  await page.goto(base + "/start");
  check("/start: Titel auf Englisch", (await txt(page, "h1")) === "Try Looking Portrait", await txt(page, "h1"));
  check("/start: Knopf auf Englisch", (await txt(page, "form button")) === "Try it free");
  check("/start: AGB-Link geht auf die englische Seite", (await page.$eval('a[href*="terms"]', (a) => a.href).catch(() => "")) === "https://lookingportrait.com/terms.html"
    && (await page.$eval('a[href*="privacy"]', (a) => a.href).catch(() => "")) === "https://lookingportrait.com/privacy.html");
  check("/start: Sprachwahl mit 8 Sprachen, «English» gewählt", (await page.$eval("#lpLang", (e) => e.tagName + e.value + e.options.length)) === "SELECTen8");
  check("Cookie lp_lang=en ist gesetzt", (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === "en"));
  await english(page, "start");
  await page.goto(base + "/login");
  await english(page, "login");
  await page.fill("input[type=email]", "nobody@example.com");
  await page.click('form[action="/login/email"] button');
  await page.waitForSelector(".ok");
  await english(page, "login-sent");
  await page.goto(base + "/login/link?t=nope");
  await english(page, "login-link-old");
  await page.goto(`${base}/p/${token}/`);
  await page.waitForSelector("looking-portrait[data-ready]", { timeout: 20000 });
  check("Demo-Seite: Titel auf Englisch", (await txt(page, "section h2")) === "How it looks on a website", await txt(page, "section h2"));
  check("Demo-Seite: «Copy» im Code-Kasten, Code bleibt", (await txt(page, "pre button")) === "Copy" && (await txt(page, "pre code")).includes("<looking-portrait"));
  await english(page, "demo");
  await page.goto(base + "/anleitung");
  check("Anleitung auf Englisch", (await txt(page, "h1")) === "How to embed your head", await txt(page, "h1"));
  await english(page, "guide");

  // ---- switch to German and back: the choice stays
  await page.goto(base + "/start");
  await page.selectOption("#lpLang", "de");
  await page.waitForFunction(() => document.querySelector("h1").textContent === "Looking Portrait testen");
  check("«Deutsch» gewählt: Seite ist deutsch", (await page.$eval("#lpLang", (e) => e.value)) === "de" && (await txt(page, "form button")) === "Gratis testen");
  await page.goto(base + "/login");
  check("Wahl bleibt auf der nächsten Seite", (await txt(page, "form button")) === "Link senden" && (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === "de"));
  await page.goto(base + "/start?lang=en");
  check("?lang=en in der Adresse: Englisch", (await txt(page, "h1")) === "Try Looking Portrait");
  await ctx.close();

  // ---- German browser: everything as before
  ({ ctx, page } = await open("de-CH"));
  await page.goto(base + "/start");
  check("Deutscher Browser: deutsch, ohne englische Texte zu laden", (await txt(page, "h1")) === "Looking Portrait testen" && !(await page.evaluate(() => "LookingPortraitEN" in window)));
  await ctx.close();

  // ---- light editor in English (trial account)
  ({ ctx, page } = await open("en-GB", cookie));
  const on = (v) => page.waitForSelector(`#v-${v}.on`, { timeout: 30000 });
  await page.goto(base + "/");
  await on("home");
  check("Leichter Editor: «My portraits»", (await txt(page, "#v-home h1")) === "My portraits", await txt(page, "#v-home h1"));
  check("Leichter Editor: Sprachwahl in der Kopfzeile", (await page.$("body > header select#lpLang")) !== null);
  await english(page, "light-home");
  await page.click("#newTile");
  await on("photo");
  check("Schritte auf Englisch", (await txt(page, "#steps")).replace(/\d/g, "").replace(/\s+/g, " ").trim() === "Photo Wait Adjust Embed", await txt(page, "#steps"));
  await english(page, "light-photo");
  await page.goto(base + "/web/einfach.html#p=emma");
  await on("edit");
  await page.waitForSelector("#stage looking-portrait[data-ready]", { timeout: 20000 });
  await openAll(page);
  await english(page, "light-adjust");
  await page.goto(base + "/web/einfach.html#bereich=emma");
  await page.waitForTimeout(1500);
  await english(page, "light-area");
  await page.goto(base + "/web/einfach.html#fertig=emma");
  await page.waitForTimeout(1500);
  const done = await txt(page, "main");
  check("Test-Konto: «Unlock for EUR 7» (Zeitzone Berlin)", /Unlock for EUR\s*7/.test(done) && /costs EUR 7 per portrait/.test(done), done.slice(0, 300));
  // the person chooses another currency: the texts change, the choice is kept (cookie lp_cur)
  const cur = await page.evaluate(async () => {
    const sel = document.querySelector("#payCur"), list = [...sel.options].map((o) => o.value), before = sel.value;
    sel.value = "USD"; sel.dispatchEvent(new Event("change"));
    await new Promise((r) => setTimeout(r, 1200));
    return { list, before, go: document.querySelector("#payGo").textContent, pack: document.querySelector("#payPack").textContent, cookie: document.cookie };
  });
  check("Währung wählen: CHF, EUR, USD; Wahl USD ändert die Texte und bleibt",
    cur.list.join() === "CHF,EUR,USD" && cur.before === "EUR" && /^Unlock for USD\s*7$/.test(cur.go) && /^Team pack for USD\s*50$/.test(cur.pack) && /lp_cur=USD/.test(cur.cookie), JSON.stringify(cur));
  await openAll(page);
  await english(page, "light-done");
  await page.goto(base + "/web/einfach.html#video=emma");
  await page.waitForTimeout(1500);
  await english(page, "light-video");
  await ctx.close();

  // ---- full editor and the lab pages in English (admin)
  ({ ctx, page } = await open("en-US", admin));
  await page.goto(base + "/web/editor.html?head=chef");
  await page.waitForSelector("looking-portrait[data-ready]", { timeout: 20000 });
  await page.waitForTimeout(800);
  check("Grosser Editor: Titel der Seite", (await page.title()).startsWith("Portrait editor"), await page.title());
  await openAll(page);
  await english(page, "full-move");
  for (const t of await page.$$('[role="tab"]')) {
    if (!(await t.isVisible())) continue;
    await t.click();
    await page.waitForTimeout(300);
    await openAll(page);
    await english(page, "full-tab-" + (await t.textContent()).trim());
  }
  const pill = await page.$(".lpjobs-pill");
  if (pill) { await pill.click(); await page.waitForTimeout(400); await english(page, "full-jobs"); }
  for (const p of ["driver.html", "3d.html", "accounts.html"]) {
    await page.goto(`${base}/web/${p}`);
    await page.waitForTimeout(1200);
    await openAll(page);
    await english(page, p);
  }
  await ctx.close();

  // ---- the other languages: the browser's language decides; the pages are in that language
  const MORE = [["fr", "fr-FR", "fr", "Essayer Looking Portrait", "Mes portraits", "Photo Attendre Ajuster Intégrer"],
    ["it", "it-IT", "it", "Prova Looking Portrait", "I miei ritratti", "Foto Attendi Regola Incorpora"],
    ["es", "es-AR", "es", "Probar Looking Portrait", "Mis retratos", "Foto Esperar Ajustar Insertar"],
    ["pt", "pt-BR", "pt-BR", "Testar o Looking Portrait", "Meus retratos", "Foto Aguardar Ajustar Incorporar"],
    ["zh", "zh-CN", "zh-Hans", "试用 Looking Portrait", "我的肖像", "照片 等待 调整 嵌入"],
    ["ja", "ja-JP", "ja", "Looking Portrait を試す", "マイポートレート", "写真 待つ 調整 埋め込み"]];
  // text that is still English: letters a–z in a text of a Chinese or Japanese page (names of products and code stay)
  const leftLatin = () => {
    const KEEP = /Looking Portrait|WordPress|Squarespace|Webflow|Wix|Shopify|Jimdo|Elementor|Bricks|WhatsApp|Instagram|HTML|ZIP|GPU|CHF|USD|JPG|PNG|WebP|MP4|MOV|WebM|FTP|Enter|Shift|Ctrl|Test|Code|Embed|Custom Liquid|Execute code|Widget|px|MB|KB|emma|[.#][\w-]+|[\w.-]+@[\w.-]+|https?:\S+|data-[\w-]+|\b[a-z]{1,3}\b/g;
    const out = new Set();
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let x = w.nextNode(); x; x = w.nextNode()) {
      const el = x.parentNode;
      if (el.closest("script,style,pre,code,textarea,noscript,[data-no-i18n],select") || !el.getClientRects().length) continue;
      const s = x.nodeValue.replace(/\s+/g, " ").trim();
      if (/[A-Za-z]{4,}/.test(s.replace(KEEP, ""))) out.add(s.slice(0, 100));
    }
    return [...out];
  };
  for (const [code, locale, tag, start, home, steps] of MORE) {
    ({ ctx, page } = await open(locale, cookie));
    await page.goto(base + "/start");
    check(`${code}: /start in dieser Sprache`, (await txt(page, "h1")) === start && (await page.evaluate(() => document.documentElement.lang)) === tag
      && (await page.$eval("#lpLang", (e) => e.value)) === code, await txt(page, "h1"));
    check(`${code}: AGB-Link geht auf die Seite in dieser Sprache`, (await page.$eval('a[href*="terms"]', (a) => a.href).catch(() => "")) === `https://lookingportrait.com/${code}/terms.html`);
    check(`${code}: Cookie lp_lang=${code}`, (await ctx.cookies()).some((c) => c.name === "lp_lang" && c.value === code));
    await page.goto(base + "/");
    await page.waitForSelector("#v-home.on", { timeout: 30000 });
    check(`${code}: leichter Editor, Titel`, (await txt(page, "#v-home h1")) === home, await txt(page, "#v-home h1"));
    await page.click("#newTile");
    await page.waitForSelector("#v-photo.on", { timeout: 30000 });
    check(`${code}: Schritte`, (await txt(page, "#steps")).replace(/\d/g, "").replace(/\s+/g, " ").trim() === steps, await txt(page, "#steps"));
    await page.goto(base + "/web/einfach.html#p=emma");
    await page.waitForSelector("#v-edit.on", { timeout: 30000 });
    await page.waitForSelector("#stage looking-portrait[data-ready]", { timeout: 20000 });
    await openAll(page);
    await page.waitForTimeout(500);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(`${code}: «Anpassen» ist nicht zu breit`, wide <= 0, String(wide));
    if (code === "zh" || code === "ja") {
      const left = await page.evaluate(leftLatin);
      check(`${code}: «Anpassen» ohne englischen Text`, left.length === 0, "\n      " + left.join("\n      "));
    }
    if (shots) await page.screenshot({ path: `${shots}/${code}-light-adjust.png`, fullPage: true });
    await page.goto(base + "/web/einfach.html#fertig=emma");
    await page.waitForTimeout(1500);
    if (shots) await page.screenshot({ path: `${shots}/${code}-light-done.png`, fullPage: true });
    await ctx.close();
  }

  if (process.env.I18N_LIST) for (const [m, where] of notListed) console.log(`      ohne englische Zeile (${where}): ${m}`);
  check("keine Fehler in den Seiten", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(`\n${n - fails} von ${n} Browser-Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
