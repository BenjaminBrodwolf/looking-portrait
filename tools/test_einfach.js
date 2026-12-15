#!/usr/bin/env node
/*
 * Browser test of the light editor (web/einfach.html). Started by tools/test_einfach.py, which runs the server
 * with fake renders:   node tools/test_einfach.js <base-url> <session-cookie> <admin-cookie> <photo.jpg> <photo-that-fails.jpg> [shots-dir]
 */
const { chromium } = require("playwright");
const [base, cookie, admin, photo, photoFail, shots] = process.argv.slice(2);
let fails = 0, n = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${ok ? "" : info}`); n++; if (!ok) fails++; };
const host = new URL(base).hostname;

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, acceptDownloads: true, locale: "de-CH" });  // German pages (web/i18n.js)
  await ctx.addCookies([{ name: "lp_session", value: cookie, domain: host, path: "/" }]);
  await ctx.grantPermissions(["clipboard-read", "clipboard-write"]);
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const shot = async (name, fullPage = false) => { if (shots) await page.screenshot({ path: `${shots}/${name}.png`, fullPage }); };
  const on = (v) => page.waitForSelector(`#v-${v}.on`, { timeout: 30000 });
  const man = (name) => page.evaluate(async (n) => (await fetch(`/dist/${n}/manifest.json?${Date.now()}`)).json(), name);
  const pressed = (q) => page.$eval(`#v-edit .seg[data-q="${q}"] [aria-pressed="true"]`, (b) => b.dataset.v).catch(() => "");
  const saved = () => page.waitForFunction(() => document.querySelector("#saved").textContent.includes("Gespeichert"), null, { timeout: 8000 });

  // ---- home
  await page.goto(base + "/");
  await on("home");
  check("Start: leichter Editor, Übersicht «Meine Portraits»", page.url().includes("/web/einfach.html"));
  check("Übersicht: 2 Portraits + «Neues Portrait»", (await page.$$("#tiles .tile")).length === 3, String((await page.$$("#tiles .tile")).length));
  check("kein Link «Alle Einstellungen» ohne Profi-Modus", await page.$eval("#proLink", (a) => a.classList.contains("hidden")));
  await shot("0-meine-portraits");

  // ---- step 1: photo
  await page.click("#newTile");
  await on("photo");
  check("Schritt 1 ist markiert", (await page.$eval("#steps .on", (l) => l.dataset.s)) === "1");
  check("«Portrait erstellen» ist aus, solange kein Foto da ist", await page.$eval("#go", (b) => b.disabled));
  await shot("1-foto");
  await page.setInputFiles("#file", photo);
  await page.waitForFunction(() => !document.querySelector("#go").disabled, null, { timeout: 15000 });
  check("Foto gewählt: Vorschau und Knopf an", await page.$eval("#chosen", (c) => !c.classList.contains("hidden")));
  check("Name ist aus dem Dateinamen vorgeschlagen", (await page.inputValue("#headName")) === "Mein Foto", await page.inputValue("#headName"));
  await page.click('.opt[data-full="1"]');
  await shot("1b-foto-gewaehlt");
  await page.click("#go");

  // ---- step 2: wait
  await on("wait");
  check("Schritt 2: Warten mit Balken", (await page.$eval("#steps .on", (l) => l.dataset.s)) === "2" && decodeURIComponent(page.url()).endsWith("#warten=mein-foto"), page.url());
  await page.waitForTimeout(700);
  const busy = () => page.$eval("#busy", (b) => (b.classList.contains("hidden") ? "" : b.textContent.trim() + " -> " + b.getAttribute("href")));
  check("Kopf der Seite zeigt: Portrait wird erstellt", /Portrait «mein-foto» (wird erstellt|wartet)/.test(await busy()) && (await busy()).endsWith("#warten=mein-foto"), await busy());
  check("Warten: 3 Spiele zur Wahl", (await page.$$("#waitGame .lpg-tabs button")).length === 3);
  await page.click('#waitGame [data-g="bart"]');
  check("Spiel «Verkleiden» startet", !!(await page.$("#waitGame .lpm-pic .lpm-prop svg")));
  check("«Portrait-Erstellung abbrechen» steht beim Balken, über dem Spiel", await page.evaluate(() => { const b = document.querySelector("#waitStop"), g = document.querySelector("#waitGame"); return b.textContent === "Portrait-Erstellung abbrechen" && b.getBoundingClientRect().bottom <= g.getBoundingClientRect().top; }));
  await page.click('#waitGame [data-g="guckt"]');
  check("Spiel «Wer guckt?» startet", (await page.$$("#waitGame .lpw-cell")).length === 9 && !!(await page.$("#waitGame .lpg-go")));
  check("Tab: Icon lebt und der Titel zeigt den Stand", (await page.$eval('link[rel~="icon"]', (l) => l.href.startsWith("data:image/png"))) && /^(⏳ |\d+ % · )/.test(await page.title()), await page.title());
  await shot("2-warten");
  check("Hinweis E-Mail beim Warten", (await page.textContent("#waitMail")).includes("E-Mail"));

  // ---- step 3: adjust
  await on("edit");
  await page.waitForSelector("#stage looking-portrait[data-ready]", { timeout: 20000 });
  await saved();
  check("Schritt 3 von selbst nach dem Warten", decodeURIComponent(page.url()).endsWith("#p=mein-foto"));
  const rxSet = async (a, v) => { await page.evaluate(() => { document.querySelector("#rxMore").open = true; }); await page.selectOption("#rx-" + a, v); };
  const rxNow = (a) => page.$eval("#rx-" + a, (e) => e.value);
  check("Start: Natürlich, Lächeln beim Knopf, Blinzeln ja", (await pressed("move")) === "natural" && (await rxNow("hover")) === "smile" && (await rxNow("tap")) === "none" && (await pressed("blink")) === "normal");
  check("«Was macht das Portrait wann?»: 7 Momente, jeder mit Beispiel; zur Wahl: Nichts und Lächeln", await page.$$eval("#qReact .rx", (r) => r.length === 7 && r.every((x) => x.querySelector("p").textContent.startsWith("Beispiel:"))) && (await page.$$eval("#rx-hover option", (o) => o.map((x) => x.value).join())) === "none,smile" && await page.isVisible("#rxFew"));
  check("Name steht oben, Beispiel-Knopf «Jetzt kaufen» ist im Bild", (await page.textContent("#editName")) === "mein-foto" && (await page.textContent("#cta")).includes("Jetzt kaufen") && (await page.textContent("#cta")).includes("Beispiel-Knopf"));
  check("«Dein Knopf» ist erklärt", await page.$eval("#smileHover", (e) => !e.classList.contains("hidden") && e.textContent.includes("Jetzt kaufen")));
  let m = await man("mein-foto");
  check("Startwerte sind von selbst gespeichert", m.player && m.player.ease === 0.05 && m.player.body === 0.8 && m.player.react === "hover:smile" && m.player["smile-on"] === undefined && m.player.morph === "flow", JSON.stringify(m.player));
  await page.mouse.move(300, 300); await page.waitForTimeout(1200);
  await shot("3-anpassen");
  await page.click('#v-edit .seg[data-q="move"] [data-v="calm"]');
  check("Ruhig: wirkt sofort im Bild", (await page.$eval("#stage looking-portrait", (e) => e.getAttribute("ease"))) === "0.035");
  await rxSet("hover", "none");
  await page.click('#v-edit .seg[data-q="blink"] [data-v="off"]');
  await page.waitForTimeout(700); await saved();
  m = await man("mein-foto");
  check("Ruhig, nie lächeln, nicht blinzeln: gespeichert", m.player.ease === 0.035 && m.player.range === 0.6 && m.player.react === "none" && m.player["blink-every"] === "0", JSON.stringify(m.player));
  check("Nie lächeln: keine Stärke, keine Erklärung", await page.$eval("#smileMaxRow", (e) => e.classList.contains("hidden")) && await page.$eval("#smileHover", (e) => e.classList.contains("hidden")));
  await page.click('#v-edit .seg[data-q="blink"] [data-v="often"]');
  await page.click('#v-edit .seg[data-q="move"] [data-v="lively"]');
  await page.waitForTimeout(700); await saved();
  m = await man("mein-foto");
  check("Lebhaft + oft blinzeln: gespeichert", m.player.ease === 0.1 && m.player["blink-every"] === "2 4.5", JSON.stringify(m.player));
  await page.click('#v-edit .seg[data-q="blink"] [data-v="rare"]');
  // smile strength + fine settings
  await rxSet("near", "smile");
  check("Wahl «Lächeln»: das Bild zeigt es gleich einmal", await page.$eval("#stage looking-portrait", (e) => !!e.gesture && e.gesture.key === "smile"));
  const setRange = (sel, v) => page.$eval(sel, (e, v) => { e.value = v; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true })); }, v);
  await setRange("#smileMax", 0.5);
  check("Lächeln-Stärke: Bild zeigt das Lächeln beim Einstellen", (await page.$eval("#stage looking-portrait", (e) => e.getAttribute("smile-on") + " " + e.getAttribute("smile-max"))) === "always 0.5");
  await page.waitForTimeout(1500);
  check("danach gilt wieder «Maus nah am Gesicht»", await page.$eval("#stage looking-portrait", (e) => e.getAttribute("smile-on") === null && e.getAttribute("react") === "near:smile"));
  await page.click("#fine summary");
  await setRange("#fRange", 0.5);
  check("Feiner: eigener Wert, kein Knopf bei Bewegung markiert, Hinweis da", (await pressed("move")) === "" && await page.$eval("#ownMove", (e) => !e.classList.contains("hidden")));
  await page.click('#v-edit .seg[data-q="idle"] [data-v="button"]');
  await page.waitForTimeout(700); await saved();
  m = await man("mein-foto");
  check("Stärke, Kopf-Drehung, Blick zum Knopf, selten blinzeln: gespeichert", m.player["smile-max"] === 0.5 && m.player.range === 0.5 && m.player["look-at"] === "[data-look-here]" && m.player["blink-every"] === "6 12" && m.player.react === "near:smile", JSON.stringify(m.player));
  // «Welcher Knopf ist es auf deiner Seite?»: a CSS selector, saved as player "look-here"
  const typeSel = async (t) => { await page.fill("#hereSel", t); await page.waitForTimeout(700); await saved(); return (await man("mein-foto")).player; };
  let pl = await typeSel("((kein selektor");
  check("Selektor falsch: Hinweis da, nichts gespeichert", pl["look-here"] === undefined && await page.$eval("#hereBad", (e) => !e.classList.contains("hidden")), JSON.stringify(pl));
  pl = await typeSel(".kaufen-knopf,  #kontakt");
  check("Selektor: gespeichert, im Bild gesetzt, «Zum Knopf» nimmt ihn dazu", pl["look-here"] === ".kaufen-knopf, #kontakt" && pl["look-at"] === "[data-look-here], .kaufen-knopf, #kontakt"
    && await page.$eval("#hereBad", (e) => e.classList.contains("hidden")) && (await page.$eval("#stage looking-portrait", (e) => e.getAttribute("look-here"))) === ".kaufen-knopf, #kontakt", JSON.stringify(pl));
  const idx = await page.evaluate(async () => (await fetch(`/dist/mein-foto/index.html?${Date.now()}`)).text());
  check("Selektor steht im Export (index.html)", idx.includes('look-here=".kaufen-knopf, #kontakt"'));
  pl = await typeSel("");
  check("Selektor leer: Wert ist weg, auch im Bild", pl["look-here"] === undefined && pl["look-at"] === "[data-look-here]" && await page.$eval("#stage looking-portrait", (e) => !e.hasAttribute("look-here")), JSON.stringify(pl));
  pl = await typeSel(".kaufen-knopf");
  await shot("3c-feiner", true);
  await page.click("#fineReset");
  check("Zurück auf Natürlich", (await pressed("move")) === "natural" && (await pressed("idle")) === "front");
  await rxSet("near", "none");
  await rxSet("leave", "smile");
  await page.click('#v-edit .seg[data-q="blink"] [data-v="normal"]');
  await page.click('#v-edit .seg[data-q="move"] [data-v="lively"]');
  await page.waitForTimeout(700); await saved();

  // help: eyes
  await page.click("#helpEyes");
  check("Hilfe Augen: Knopf «ruhiger» (Portrait hat den neuen Blick)", await page.$eval("#eyesNew", (e) => !e.classList.contains("hidden")));
  await page.click("#eyesCalm");
  await page.click('#eyesDlg button[value="close"]');
  await page.waitForTimeout(700); await saved();
  m = await man("mein-foto");
  check("Augen ruhiger: gespeichert, Antwort «Lebhaft» bleibt markiert", m.player["gaze-limit"] === 0.5 && m.player.gaze === 1.4 && (await pressed("move")) === "lively", JSON.stringify(m.player));

  // reload: answers come back
  await page.reload(); await on("edit");
  await page.waitForSelector("#stage looking-portrait[data-ready]");
  check("neu geladen: gleiche Antworten", (await pressed("move")) === "lively" && (await rxNow("leave")) === "smile" && (await rxNow("hover")) === "none" && await page.$eval("#rxMore", (e) => e.open) && (await pressed("blink")) === "normal");

  // ---- region
  await page.click("#helpRegion");
  await on("region");
  await page.waitForFunction(() => document.querySelector("#maskView").width > 10);
  await page.waitForTimeout(500);
  const box = await page.$eval("#maskView", (c) => { const r = c.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; });
  await page.mouse.move(box.x + box.w * 0.15, box.y + box.h * 0.3); await page.mouse.down();
  await page.mouse.move(box.x + box.w * 0.2, box.y + box.h * 0.7, { steps: 8 }); await page.mouse.up();
  await shot("3b-bereich");
  await page.click("#maskGo");
  await on("wait");
  check("Bereich gespeichert: Portrait wird neu erstellt", (await page.textContent("#waitTitle")).includes("neu erstellt"));
  await on("edit");
  m = await man("mein-foto");
  check("eigener Bereich ist im Portrait, Antworten bleiben", m.mask === "mein-foto-mask.png" && m.rerendered === 1 && m.player.ease === 0.1, JSON.stringify([m.mask, m.rerendered]));

  // ---- step 4: link + code
  await page.waitForSelector("#stage looking-portrait[data-ready]");
  await page.click("#toDone");
  await on("done");
  check("Schritt 4: zuerst «Link erstellen»", await page.$eval("#shareOff", (e) => !e.classList.contains("hidden")));
  await page.click("#shareMake");
  await page.waitForSelector("#shareOn:not(.hidden)");
  const url = await page.inputValue("#shareUrl"), code = await page.textContent("#code");
  check("Link und Code sind da", /\/p\/[\w-]+\/$/.test(url) && code.includes(url + "manifest.json") && code.includes("looking-portrait.js"), url);
  await page.click("#copyCode");
  check("Code kopieren", (await page.evaluate(() => navigator.clipboard.readText())) === code);
  const pub = await ctx.request.get(url);
  check("Link geht ohne Login auf", pub.ok() && (await (await browser.newContext()).request.get(url)).ok());
  check("Schritt 4: «Dein Knopf» zeigt den Selektor", (await page.textContent("#knopfSelCode")) === ".kaufen-knopf" && await page.$eval("#knopfSel", (e) => !e.classList.contains("hidden")) && await page.$eval("#knopfNoHtml", (e) => e.classList.contains("hidden")));
  const pubMan = await (await ctx.request.get(url + "manifest.json")).json();
  check("Selektor gilt mit dem Einbau-Code (manifest.json vom Link)", pubMan.player["look-here"] === ".kaufen-knopf", JSON.stringify(pubMan.player));
  await shot("4-einbauen");

  // ---- extra: video
  await page.click("#toVideo");
  await on("video");
  await page.waitForSelector("#clips .clip");
  check("Video: 3 Vorlagen", (await page.$$("#clips .clip")).length === 3);
  check("«Video erstellen» aus, solange keine Vorlage gewählt ist", await page.$eval("#vidGo", (b) => b.disabled));
  await page.click("#clips .clip >> nth=0");
  await shot("5-video");
  await page.click("#vidGo");
  await page.waitForSelector("#vidBusy:not(.hidden)", { timeout: 8000 });
  check("Kopf der Seite zeigt: Video wird erstellt", /Video «mein-foto» (wird erstellt|wartet)/.test(await busy()) && (await busy()).endsWith("#video=mein-foto"), await busy());
  await shot("5a-video-laeuft");
  await page.waitForSelector("#vids .vid video", { timeout: 30000 });
  check("Kopf der Seite zeigt danach: Video ist fertig", (await busy()).startsWith("✓ Video «mein-foto» ist fertig"), await busy());
  const [dl] = await Promise.all([page.waitForEvent("download"), page.click("#vids .vid a[download]")]);
  check("Video ist fertig und lässt sich herunterladen", dl.suggestedFilename() === "mein-foto-staunen-lachen.mp4", dl.suggestedFilename());
  await page.setInputFiles("#vidFile", { name: "Mein Clip.mp4", mimeType: "video/mp4", buffer: require("fs").readFileSync(require("path").join(__dirname, "..", "driver7x7", "samples", "zwinkern.mp4")) });
  await page.waitForFunction(() => document.querySelectorAll("#clips .clip").length === 4, null, { timeout: 20000 });
  check("eigenes Video hochgeladen: es ist gewählt", (await page.$eval('#clips .clip[aria-pressed="true"] span', (s) => s.textContent)) === "mein-clip");
  await shot("5b-video-fertig");

  // ---- the portrait plays this video on the web page
  await page.click("#vids [data-pin]");
  await page.waitForSelector("#vids .pinned", { timeout: 8000 });
  let mm = await man("mein-foto");
  check("«Im Portrait abspielen»: Video hängt am Portrait, Auslöser = Klick auf das Portrait", mm.video?.file === "mein-foto-video.mp4" && /(^| )tap:video( |$)/.test(mm.player.react) && mm.player["video-on"] === undefined, JSON.stringify(mm.video));
  await shot("5c-video-im-portrait");
  await page.click('#vids a[href^="#p="]');
  await on("edit");
  await page.waitForSelector("#stage looking-portrait[data-ready]");
  check("Anpassen zeigt «Video im Portrait» mit der Wahl", await page.isVisible("#vidHave") && !(await page.isVisible("#vidNone")) && (await rxNow("tap")) === "video" && (await page.$$eval("#rx-idle option", (o) => o.map((x) => x.value).join())) === "none,smile,video" && !(await page.isVisible("#vidUnused")));
  check("Portrait im Editor hat das Video", (await page.$eval("#stage looking-portrait", (e) => e.getAttribute("video") || "")).includes("mein-foto-video.mp4"));
  await rxSet("tap", "none"); await rxSet("click", "video");
  const played = await page.$eval("#stage looking-portrait", (e) => !!e.vid && e.getAttribute("react").includes("click:video"));
  await page.waitForTimeout(700); await saved();
  check("Video bei «Klick auf deinen Knopf» gespeichert, es spielt gleich einmal", /(^| )click:video( |$)/.test((await man("mein-foto")).player.react) && !/tap:/.test((await man("mein-foto")).player.react) && played, (await man("mein-foto")).player.react + " " + played);
  await page.waitForFunction(() => !document.querySelector("#stage looking-portrait").vid, null, { timeout: 15000 });
  await page.click("#vidPlay");
  check("«Jetzt abspielen» startet das Video im Bild", await page.$eval("#stage looking-portrait", (e) => !!e.vid));

  // ---- more faces than the smile
  check("«Mehr Mimik»: noch keine da, Knopf zum Erstellen", await page.isVisible("#mimikMake") && !(await page.isVisible("#mimikOn")));
  check("«Mehr Mimik» sagt klar: nur die Mimik wird erstellt, das Portrait bleibt", /nur die drei neuen Gesichter/.test(await page.textContent("#mimikOff")) && /wird nicht neu gemacht/.test(await page.textContent("#mimikOff")) && /Dauert etwa .+ Minuten\./.test(await page.textContent("#mimikTime")), await page.textContent("#mimikOff"));
  await shot("3d-mimik-und-video", true);
  await page.click("#mimikMake");
  await on("wait");
  await on("edit");
  await page.waitForSelector("#stage looking-portrait[data-ready]");
  mm = await man("mein-foto");
  check("Mimik dazu erstellt: 3 Mimiken, Einstellungen und Video sind geblieben", Object.keys(mm.mimik || {}).length === 3 && mm.player.react.includes("click:video") && !!mm.video, JSON.stringify(Object.keys(mm.mimik || {})));
  check("Mimik ansehen: 4 Knöpfe; die Wahl pro Moment hat jetzt 6 Antworten", (await page.$$('#v-edit .seg[data-q="face"] button:not(.hidden)')).length === 4 && (await page.$$eval("#rx-tap option", (o) => o.map((x) => x.value).join())) === "none,smile,brauen,zwinkern,skeptisch,video" && !(await page.isVisible("#rxFew")));
  const before = JSON.stringify((await man("mein-foto")).player);
  await page.click('#v-edit .seg[data-q="face"] [data-v="brauen"]');
  check("Klick auf «Brauen hoch» zeigt die Mimik nur an, ändert nichts", await page.$eval("#stage looking-portrait", (e) => !!e.gesture && e.gesture.key === "brauen") && JSON.stringify((await man("mein-foto")).player) === before);
  await rxSet("tap", "zwinkern"); await rxSet("idle", "skeptisch");
  await page.waitForTimeout(700); await saved();
  mm = await man("mein-foto");
  check("«Klick auf das Portrait: Zwinkern», «Maus steht still: Skeptisch»: gespeichert, das Bild zeigt es gleich", /tap:zwinkern/.test(mm.player.react) && /idle:skeptisch/.test(mm.player.react) && /click:video/.test(mm.player.react) && mm.player.face === undefined && await page.$eval("#stage looking-portrait", (e) => !!e.gesture), mm.player.react);
  await shot("3e-mimik-gewaehlt", true);
  await page.waitForFunction(() => !document.querySelector("#stage looking-portrait").gesture, null, { timeout: 9000 });
  await page.click("#stage looking-portrait");
  check("Klick auf das Bild im Editor: es zwinkert", await page.$eval("#stage looking-portrait", (e) => !!e.gesture && e.gesture.key === "zwinkern"));
  await page.click("#toDone");
  await on("done");
  check("Einbauen erklärt die Mimik pro Knopf und das Video per Klick", await page.isVisible("#knopfMimik") && await page.isVisible("#knopfVideo") && (await page.textContent("#knopfMimik")).includes("data-lp-mimik"));
  check("«Dein Portrait als Video» steht oben, vor dem Link", await page.evaluate(() => document.querySelector("#toVideo").getBoundingClientRect().top < document.querySelector("#shareOn").getBoundingClientRect().top));
  await shot("4b-einbauen-mimik-video", true);

  // ---- a photo that fails
  await page.goto(base + "/web/einfach.html#neu"); await on("photo");
  await page.setInputFiles("#file", photoFail);
  await page.waitForFunction(() => !document.querySelector("#go").disabled);
  await page.click("#go");
  await page.waitForSelector("#waitErr:not(.hidden)", { timeout: 30000 });
  check("Fehler beim Erstellen: klare Meldung und «Anderes Foto nehmen»", (await page.textContent("#waitErr")).includes("anderen Foto") && await page.isVisible("#waitRetry"));
  await page.setInputFiles("#file", { name: "text.txt", mimeType: "text/plain", buffer: Buffer.from("x") }).catch(() => {});

  // ---- home of a trial account (answer of /api/me changed for this check): unlocked and test portraits are apart
  {
    await page.goto(base + "/web/einfach.html"); await on("home");
    const all = await page.$$eval("#tiles [data-rename]", (b) => b.map((x) => x.dataset.rename));
    await page.route("**/api/me", async (r) => { const res = await r.fetch(); const j = await res.json(); j.billing = { trial: true, unpaid: [all[0]], paid: all.slice(1), price: "7", pay: true, free_heads: 1 }; await r.fulfill({ response: res, json: j }); });
    await page.reload(); await on("home"); await page.waitForSelector("#tiles .grp");
    const g = await page.$$eval("#tiles > *", (els) => els.map((e) => e.classList.contains("grp") ? "#" + e.querySelector("h2").textContent : e.dataset.paid === "true" ? "paid" : e.dataset.paid === "false" ? "test" : "new"));
    check("Test-Konto: erst «Freigeschaltet», dann «Zum Testen (gratis)», dann «Neues Portrait»", g.join() === ["#Freigeschaltet", ...all.slice(1).map(() => "paid"), "#Zum Testen (gratis)", "test"].join(), g.join());
    check("Test-Konto, Platz besetzt: keine Kachel «Neues Portrait», dafür ein Satz", !(await page.$("#newTile")) && (await page.$$eval("#tiles .grp p", (p) => p[p.length - 1].textContent)).includes("Der Platz ist besetzt"));
    check("Test-Konto: Schild «Test» und Knopf «Freischalten für CHF 7» nur beim Test-Portrait", (await page.$$("#tiles .tag.test")).length === 1 && (await page.$$("#tiles .tag.paid")).length === all.length - 1 && (await page.$$eval("#tiles [data-buy]", (b) => b.map((x) => x.textContent + "|" + x.dataset.buy)).then((x) => x.join())) === "Freischalten für CHF 7|" + all[0]);
    await shot("0b-test-konto");
    await page.unroute("**/api/me");
    await page.route("**/api/me", async (r) => { const res = await r.fetch(); const j = await res.json(); j.billing = { trial: true, unpaid: [all[0]], paid: all.slice(1), price: "7", pay: true, free_heads: 3, jobs_used: 2, jobs_limit: 6 }; await r.fulfill({ response: res, json: j }); });
    await page.reload(); await on("home"); await page.waitForSelector("#tiles .grp");
    check("Test-Konto mit 3 Gratis-Plätzen, 1 besetzt: Kachel «Neues Portrait» ist da, «Platz für 2»", !!(await page.$("#newTile")) && (await page.textContent("#tiles")).includes("Du hast noch Platz für 2."));
    check("Test-Konto: Limite steht klar oben (1 von 3 Portraits, 2 von 6 Mal erstellt)", /Gratis-Portraits: 1 von 3 belegt/.test((await page.textContent("#trialBox")).replace(/\s+/g, " ")) && /Erstellen in diesem Monat: 2 von 6 gebraucht/.test((await page.textContent("#trialBox")).replace(/\s+/g, " ")));
    await shot("0c-test-konto-3");
    await page.unroute("**/api/me");
    // team pack (10 for CHF 50): offered while unlocking; with portraits left in the pack no payment page is needed
    const meWith = (credits) => page.route("**/api/me", async (r) => { const res = await r.fetch(); const j = await res.json(); j.billing = { trial: true, unpaid: [all[0]], paid: all.slice(1), price: "7", pay: true, free_heads: 3, jobs_used: 2, jobs_limit: 6, credits, pack: { heads: 10, price: "50", each: "5" } }; await r.fulfill({ response: res, json: j }); });
    await page.route("**/api/heads/*/share", async (r) => { const res = await r.fetch(); const j = await res.json(); j.paid = false; j.code = null; await r.fulfill({ response: res, json: j }); });
    const vis = (sel) => page.$eval(sel, (e) => !e.classList.contains("hidden") && e.offsetParent !== null);
    await meWith(0);
    await page.reload(); await on("home"); await page.waitForSelector("#tiles .grp");
    check("Team-Paket: steht oben bei den Limiten", (await page.textContent("#trialBox")).includes("Team-Paket: 10 Portraits für CHF 50"));
    await page.goto(base + "/web/einfach.html#fertig=" + encodeURIComponent(all[0])); await on("done"); await page.waitForSelector("#payBox:not(.hidden)");
    check("Team-Paket: beim Freischalten gibt es den Knopf «Team-Paket für CHF 50» neben «Freischalten für CHF 7»", (await vis("#packRow")) && (await vis("#payGo")) && !(await vis("#payCredit")) && (await page.textContent("#payPack")) === "Team-Paket für CHF 50" && (await page.textContent("#packText")).includes("CHF 5 pro Portrait"));
    await shot("0d-team-paket");
    await page.unroute("**/api/me"); await meWith(9);
    await page.reload(); await on("done"); await page.waitForSelector("#payCredit:not(.hidden)");
    check("Team-Paket gekauft: «Freischalten (noch 9 im Paket)», kein Preis, kein zweites Paket", (await page.textContent("#payCredit")) === "Freischalten (noch 9 im Paket)" && !(await vis("#payGo")) && !(await vis("#packRow")));
    await shot("0e-team-paket-uebrig");
    await page.goto(base + "/web/einfach.html"); await on("home"); await page.waitForSelector("#tiles .grp");
    check("Team-Paket gekauft: Kachel und Limiten sagen, wie viele übrig sind", (await page.textContent("#tiles [data-buy]")) === "Freischalten (noch 9 im Paket)" && /Du kannst noch 9 Portraits ohne Bezahlen freischalten/.test((await page.textContent("#trialBox")).replace(/\s+/g, " ")));
    await page.unroute("**/api/me"); await page.unroute("**/api/heads/*/share");
  }

  // ---- home: rename, delete
  await page.goto(base + "/web/einfach.html"); await on("home");
  await page.click('[data-rename="mein-foto"]');
  await page.fill("#askInput", "Chef Foto");
  await page.click("#askOk");
  await page.waitForSelector('[data-rename="chef-foto"]');
  check("umbenennen in der Übersicht", true);
  check("Link bleibt nach dem Umbenennen", (await ctx.request.get(url)).ok());
  await page.click('[data-del="anna-muller-2"]');
  await page.click("#askOk");
  await page.waitForFunction(() => !document.querySelector('[data-del="anna-muller-2"]'));
  check("löschen in der Übersicht", true);

  // ---- phone
  await page.setViewportSize({ width: 390, height: 800 });
  for (const h of ["", "neu", "p=chef-foto", "fertig=chef-foto", "video=chef-foto"]) {
    await page.goto(base + "/web/einfach.html#" + h); await page.reload();
    await page.waitForSelector(".view.on"); await page.waitForTimeout(600);
    const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    check(`Handy: «${h || "Übersicht"}» passt in die Breite`, over <= 1, over + " px zu breit");
    await shot("handy-" + (h.split("=")[0] || "start"));
  }

  // ---- admin and «Profi-Modus»
  const actx = await browser.newContext({ viewport: { width: 1280, height: 800 }, locale: "de-CH" });
  await actx.addCookies([{ name: "lp_session", value: admin, domain: host, path: "/" }]);
  const ap = await actx.newPage();
  await ap.goto(base + "/web/einfach.html"); await ap.waitForSelector(".view.on");
  check("Admin im leichten Editor: Link «Alle Einstellungen»", await ap.$eval("#proLink", (a) => !a.classList.contains("hidden")));
  // ---- the full editor (admin): presets, own tab «Neu erstellen», saves by itself
  const aerr = [];
  ap.on("pageerror", (e) => aerr.push(String(e)));
  const aman = () => ap.evaluate(async () => (await fetch(`/dist/chef/manifest.json?${Date.now()}`)).json());
  const status = (t) => ap.waitForFunction((t) => document.querySelector("#status").textContent.includes(t), t, { timeout: 8000 });
  await ap.goto(base + "/");
  await ap.waitForSelector("#stage looking-portrait[data-ready]", { timeout: 20000 });
  check("grosser Editor: Admin landet dort, Portrait lädt", ap.url().includes("/web/editor.html"));
  check("grosser Editor: Tabs Bewegung, Bereich, Neu erstellen", (await ap.$$eval(".tabs [data-tab]:not(.hidden)", (b) => b.map((x) => x.textContent))).join("|") === "Bewegung|Bereich (was sich bewegt)|Neu erstellen");
  check("grosser Editor: alle Regler sind noch da", (await ap.$$("#feelPanel .row")).length >= 21 && (await ap.$$("#renderPanel .row")).length >= 7,
    (await ap.$$("#feelPanel .row")).length + " / " + (await ap.$$("#renderPanel .row")).length);
  await ap.click('#presets [data-v="calm"]');
  await status("Gespeichert");
  let am = await aman();
  check("grosser Editor: «Ruhig» setzt die Regler und speichert von selbst", am.player.ease === 0.035 && am.player.body === 0.4 && am.player.breathe === 0, JSON.stringify(am.player));
  await ap.$eval("#c-ease", (i) => { i.value = 0.2; i.dispatchEvent(new Event("input", { bubbles: true })); });
  check("grosser Editor: eigener Wert, kein Knopf mehr markiert", (await ap.$$('#presets [aria-pressed="true"]')).length === 0);
  await status("Gespeichert");
  check("grosser Editor: Regler speichert von selbst", (await aman()).player.ease === 0.2);
  await ap.click("#feelPanel .row small .more");
  check("grosser Editor: «mehr» zeigt die lange Erklärung", await ap.$eval("#feelPanel .row small span", (x) => !x.hidden));
  await ap.click('[data-tab="render"]');
  check("Tab «Neu erstellen»: Vorschau links, Werte rechts", await ap.isVisible("#stage looking-portrait") && await ap.isVisible("#renderFull") && !(await ap.isVisible("#feelPanel")));
  await ap.$eval("#c-yaw", (i) => { i.value = 18; i.dispatchEvent(new Event("input", { bubbles: true })); });
  await ap.waitForSelector("#renderDue:not(.hidden)");
  check("Tab «Neu erstellen»: Hinweis, was sich ändert", (await ap.textContent("#renderDue")).includes("Kopf drehen links/rechts"));
  await status("Gespeichert");
  check("Wert für das nächste Erstellen ist gespeichert", (await aman()).next_render.yaw === 18);
  await ap.click("#renderFull");
  await ap.waitForFunction(() => /Fertig.*neu erstellen/.test(document.querySelector("#renderState").textContent), null, { timeout: 30000 });
  am = await aman();
  check("«Neu erstellen» läuft durch, Bewegungs-Werte bleiben", am.rerendered === 1 && am.settings.yaw === 18 && am.player.ease === 0.2, JSON.stringify([am.rerendered, am.settings && am.settings.yaw]));
  await ap.click('[data-tab="region"]');
  check("Tab «Bereich»: Malen ist da, die Erstell-Werte nicht mehr", await ap.isVisible("#maskView") && await ap.isVisible("#maskGo") && !(await ap.isVisible("#renderFull")));
  await ap.click('[data-tab="feel"]');
  check("«Erstellt mit» ist unten und zugeklappt", await ap.$eval("#infoMore", (d) => !d.open) && await ap.$eval("#panel", (p) => p.lastElementChild.id === "infoCard"));
  await ap.click("#labMenu summary");
  check("Menü «Mehr»: einfacher Editor und Labor", (await ap.$$eval("#labMenu a", (a) => a.map((x) => x.getAttribute("href")))).join() === "einfach.html,driver.html,3d.html" && await ap.isVisible('#labMenu a[href="driver.html"]'));
  await ap.mouse.click(700, 500);
  check("Menü «Mehr» geht bei einem Klick daneben zu", await ap.$eval("#labMenu", (d) => !d.open));
  await ap.$eval("#headRename", (b) => b.scrollIntoView()); await ap.click("#headRename");
  await ap.fill("#askInput", "Chef Neu"); await ap.click("#askOk");
  await ap.waitForFunction(() => document.querySelector("#headSel").value === "chef-neu", null, { timeout: 8000 });
  check("Umbenennen mit eigenem Fenster, freier Name", true);
  await ap.click("#newBtn");
  check("«Neues Portrait»: 2 Karten, Technik hinter «Mehr»", (await ap.$$("#newDlg .newpick .choice")).length === 2 && !(await ap.isVisible("#newPreview")));
  await ap.keyboard.press("Escape");
  await ap.setViewportSize({ width: 390, height: 800 }); await ap.waitForTimeout(400);
  const hh = await ap.$eval("header", (h) => h.getBoundingClientRect().height);
  check("grosser Editor am Handy: Kopfzeile höchstens 170 px hoch, nichts zu breit", hh <= 170 && (await ap.evaluate(() => document.documentElement.scrollWidth - innerWidth)) <= 1, hh + " px");
  if (shots) await ap.screenshot({ path: `${shots}/editor-handy.png` });
  await ap.setViewportSize({ width: 1440, height: 900 }); await ap.waitForTimeout(400);
  if (shots) { await ap.screenshot({ path: `${shots}/editor-bewegung.png` }); await ap.click('[data-tab="render"]'); await ap.waitForTimeout(300); await ap.screenshot({ path: `${shots}/editor-neu-erstellen.png` }); }
  check("grosser Editor: keine Fehler in der Seite", aerr.length === 0, aerr.join(" | "));

  await ap.goto(base + "/web/accounts.html"); await ap.waitForSelector('[data-f="pro"]');
  await ap.check('[data-f="pro"]'); await ap.waitForTimeout(500);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(base + "/"); await page.waitForLoadState();
  check("Profi-Modus an: Freundin landet im grossen Editor", page.url().includes("/web/editor.html"), page.url());

  check("keine Fehler in der Seite", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(`\n${n - fails} von ${n} Browser-Prüfungen ok`);
  process.exit(fails ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
