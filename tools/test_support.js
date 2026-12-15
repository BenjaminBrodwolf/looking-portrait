#!/usr/bin/env node
/*
 * Browser test of the support chat: «Hilfe» in the light editor (web/hilfe.js) and the admin page web/support.html.
 * Started by tools/test_support.py:   node tools/test_support.js <base-url> <customer-cookie> <admin-cookie> <customer-id> [shots-dir]
 * At the start the customer (Anna, portrait «anna-kopf») has a conversation with 2 unread answers.
 */
const { chromium } = require("playwright");
const [base, cookie, admin, uid, shots] = process.argv.slice(2);
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const host = new URL(base).hostname;

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const errors = [];
  const open = async (value, viewport = { width: 1280, height: 800 }) => {
    const ctx = await browser.newContext({ viewport, locale: "de-CH", deviceScaleFactor: shots ? 2 : 1 });
    await ctx.addCookies([{ name: "lp_session", value, domain: host, path: "/" }]);
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(String(e)));
    return page;
  };
  const shot = async (page, name) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png` }); };

  // ---- customer: button with the number of new answers
  const c = await open(cookie);
  await c.goto(base + "/web/einfach.html#p=anna-kopf");
  await c.waitForSelector(".lph-btn .lph-badge");
  check("Kundin: Knopf «Hilfe» mit 2 neuen Antworten", (await c.textContent(".lph-btn")).includes("Hilfe") && (await c.textContent(".lph-badge")) === "2");
  await c.waitForSelector("#v-edit.on");
  await shot(c, "1-kundin-knopf");
  await c.click(".lph-btn");
  await c.waitForSelector(".lph-panel:not(.lph-hidden) .lph-msg");
  const before = await c.$$eval(".lph-msg", (m) => m.length);
  check("Kundin: Fenster zeigt das Gespräch", before === 7, String(before));
  check("Kundin: Hinweis, dass das Portrait dranhängt", (await c.textContent(".lph-row span")).includes("anna-kopf"));
  check("Kundin: Text sagt, dass wir das Portrait ansehen", (await c.textContent(".lph-list")).includes("Wir sehen uns dein Portrait an"));
  await c.fill(".lph-panel textarea", "Es wackelt immer noch <b>links</b>.");
  await c.keyboard.press("Enter");
  await c.waitForFunction((k) => document.querySelectorAll(".lph-msg").length === k + 1, before);
  const last = await c.$eval(".lph-msg:last-child", (m) => ({ me: m.classList.contains("me"), html: m.innerHTML, text: m.textContent }));
  check("Kundin: Nachricht gesendet, steht rechts, mit Portrait", last.me && last.text.includes("Portrait: anna-kopf"), last.text);
  check("Kundin: HTML in der Nachricht bleibt Text", last.html.includes("&lt;b&gt;links&lt;/b&gt;"));
  check("Kundin: Feld ist wieder leer", (await c.inputValue(".lph-panel textarea")) === "");
  await shot(c, "2-kundin-chat");
  await c.keyboard.press("Escape");
  await c.waitForSelector(".lph-panel.lph-hidden", { state: "attached" });
  check("Kundin: nach dem Lesen keine Zahl mehr am Knopf", !(await c.$(".lph-btn .lph-badge")));
  await c.click("#helpChat");
  check("Kundin: «Ich komme nicht weiter» öffnet den Chat", !!(await c.waitForSelector(".lph-panel:not(.lph-hidden)")));
  await c.goto(base + "/web/einfach.html?hilfe=1");
  check("Kundin: Link aus der E-Mail öffnet den Chat", !!(await c.waitForSelector(".lph-panel:not(.lph-hidden) .lph-msg")));

  await c.close();  // an open chat would read the next answer at once

  // ---- admin: support page
  const a = await open(admin, { width: 1440, height: 860 });
  await a.goto(base + "/web/editor.html");
  await a.waitForSelector("a.lph-btn .lph-badge");
  check("Admin: Knopf «Support» mit Zahl im Editor", (await a.getAttribute("a.lph-btn", "href")) === "support.html" && (await a.textContent(".lph-badge")) === "1", await a.textContent(".lph-badge"));
  check("Admin: Link «Support» im Kopf der Seite", !!(await a.waitForSelector('.lpme a[href="support.html"]')));
  await a.click("a.lph-btn");
  await a.waitForSelector("#threads .th");
  check("Admin: 2 Gespräche, das neue zuerst", (await a.$$eval("#threads .th b", (b) => b.map((x) => x.textContent))).join() === "Anna,marc@example.ch");
  check("Admin: Anna hat 1 neue Nachricht", (await a.textContent("#threads .th.new .badge")) === "1");
  await shot(a, "3-admin-liste");
  await a.click("#threads .th");
  await a.waitForSelector("#msgs .msg");
  check("Admin: Gespräch offen, Name und E-Mail oben", (await a.textContent("#whoName")) === "Anna" && (await a.textContent("#whoMail")) === "anna@example.ch");
  check("Admin: Portrait der Kundin steht daneben", (await a.textContent("#heads")).includes("anna-kopf"));
  await a.waitForFunction(() => [...document.querySelectorAll("#heads img, .about img")].every((i) => i.complete && i.naturalWidth > 0));
  check("Admin: Bilder der Portraits laden", (await a.$$("#heads img")).length === 1 && (await a.$$(".about img")).length === 2);
  await a.waitForFunction(() => !document.querySelector('#threads .th[aria-current="true"] .badge'));
  check("Admin: nach dem Öffnen ist nichts mehr neu", true);
  await a.fill("#text", "Schau jetzt nochmals. Ich habe es angepasst.");
  await a.click("#sendBtn");
  await a.waitForFunction(() => document.querySelector("#msgs .msg:last-child")?.textContent.includes("angepasst"));
  check("Admin: Antwort gesendet, steht rechts", await a.$eval("#msgs .msg:last-child", (m) => m.classList.contains("me")));
  await shot(a, "4-admin-gespraech");
  await a.click("#heads [data-open]");
  await a.waitForURL(/editor\.html\?head=anna-kopf/);
  await a.waitForSelector(".lpview:not(.hidden)");
  check("Admin: «Öffnen» zeigt das Portrait im Editor, im Konto der Kundin", (await a.textContent(".lpview")).includes("Anna"));
  await a.waitForFunction(() => document.querySelector("#headSel")?.value === "anna-kopf", null, { timeout: 15000 });
  check("Admin: der Editor hat das Portrait der Kundin geladen", true);
  await shot(a, "5-admin-im-editor");
  // «Zurück zu meinen» saves the choice and then loads the page again: wait for that, a goto in between is lost
  await Promise.all([a.waitForNavigation({ timeout: 15000 }).catch(() => {}), a.click(".lpview button")]);
  await a.goto(base + "/web/accounts.html");
  await a.waitForSelector(`.user[data-id="${uid}"] a[href="support.html?u=${uid}"]`);
  check("Admin: Seite «Konten» hat «Nachricht schreiben»", true);

  // ---- customer sees the answer; phone size
  const p = await open(cookie, { width: 390, height: 780 });
  await p.goto(base + "/web/einfach.html");
  await p.waitForSelector(".lph-btn .lph-badge");
  await p.click(".lph-btn");
  await p.waitForSelector(".lph-panel:not(.lph-hidden) .lph-msg");
  check("Handy: Antwort vom Support steht im Chat", (await p.textContent(".lph-msg:last-child")).includes("angepasst"));
  const box = await p.$eval(".lph-panel", (e) => { const r = e.getBoundingClientRect(); return [r.left, r.right, r.top, r.bottom, innerWidth, innerHeight]; });
  check("Handy: Fenster passt auf den Bildschirm", box[0] >= 0 && box[1] <= box[4] && box[2] >= 0 && box[3] <= box[5], box.join());
  await shot(p, "6-handy-chat");

  // ---- English (web/i18n.js + web/i18n-en.js): no German text is left
  const leftGerman = () => {
    const GERMAN = /[äöüÄÖÜ]|\b(der|die|das|und|nicht|ist|eine?|für|mit|oder|wird|auf|noch|keine?|zum|zur|deine?|du|wie|von|sich|im|bei|den|dem|neue|hilfe|senden)\b/i;
    const out = [];
    for (const el of document.querySelectorAll(".lph-btn, .lph-btn *, .lph-panel, .lph-panel *, body.support-page *")) {
      if (el.closest("[data-no-i18n]") || /^(SCRIPT|STYLE|TEXTAREA)$/.test(el.tagName) && !el.placeholder) continue;
      for (const x of el.childNodes) if (x.nodeType === 3 && GERMAN.test(x.nodeValue)) out.push(x.nodeValue.trim());
      for (const k of ["title", "placeholder", "aria-label"]) if (GERMAN.test(el.getAttribute(k) || "")) out.push(`[${k}] ${el.getAttribute(k)}`);
    }
    return [...new Set(out)];
  };
  const en = async (value) => {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 860 }, locale: "en-US", deviceScaleFactor: shots ? 2 : 1 });
    await ctx.addCookies([{ name: "lp_session", value, domain: host, path: "/" }]);
    const page = await ctx.newPage();
    page.on("pageerror", (e) => errors.push(String(e)));
    return page;
  };
  const ce = await en(cookie);
  await ce.goto(base + "/web/einfach.html#p=anna-kopf");
  await ce.waitForSelector(".lph-btn");
  check("Englisch: Knopf heisst «Help»", (await ce.textContent(".lph-btn")).includes("Help"), await ce.textContent(".lph-btn"));
  await ce.click(".lph-btn");
  await ce.waitForSelector(".lph-panel:not(.lph-hidden) .lph-msg");
  await ce.waitForTimeout(400);
  let left = await ce.evaluate(leftGerman);
  check("Englisch: Chat der Kundin ohne deutschen Text", left.length === 0, "\n      " + left.join("\n      "));
  check("Englisch: Hinweis zum Portrait", (await ce.textContent(".lph-row span")).includes("anna-kopf» is attached"), await ce.textContent(".lph-row span"));
  check("Englisch: die Nachrichten selbst bleiben, wie sie sind", (await ce.textContent(".lph-list")).includes("Schau jetzt nochmals."));
  await shot(ce, "7-english-chat");
  await ce.close();
  const ae = await en(admin);
  await ae.goto(base + `/web/support.html?u=${uid}`);
  await ae.waitForSelector("#msgs .msg");
  await ae.evaluate(() => document.body.classList.add("support-page"));
  await ae.waitForTimeout(400);
  left = await ae.evaluate(leftGerman);
  check("Englisch: Seite «Support» ohne deutschen Text", left.length === 0, "\n      " + left.join("\n      "));
  await shot(ae, "8-english-support");

  check("keine Fehler in den Seiten", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(`\n${n - fails} von ${n} Browser-Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
