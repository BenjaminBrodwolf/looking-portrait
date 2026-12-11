#!/usr/bin/env node
/*
 * Browser test for the extra faces («Mimik») and the trigger video of web/looking-portrait.js. Started by tools/test_mimik.py.
 * The fake frames carry a colour code in the blue channel: 200 normal, 100 smile, 50 eyebrows (brauen), 150 wink (zwinkern).
 */
const { chromium } = require("playwright");
const base = process.argv[2];
let fails = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) fails++; };

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"] });
  const page = await browser.newPage({ viewport: { width: 1000, height: 800 } });
  const errs = [];
  page.on("pageerror", (e) => errs.push(e.message));
  await page.goto(base + "/fmimik/test.html");
  await page.waitForSelector("looking-portrait[data-ready]");
  await page.waitForFunction(() => { const el = document.querySelector("looking-portrait"); return el.view && el.extra.smile && el.faceImgs.brauen?.img && el.faceImgs.zwinkern?.img; }, null, { timeout: 20000 });
  check("faces named by buttons on the page are loaded ahead", true);
  const blue = () => page.evaluate(() => {
    const el = document.querySelector("looking-portrait"), c = el.shadowRoot.querySelector("canvas");
    const t = document.createElement("canvas"); t.width = c.width; t.height = c.height;
    t.getContext("2d").drawImage(c, 0, 0);
    return t.getContext("2d").getImageData(c.width >> 1, c.height >> 1, 1, 1).data[2];
  });
  const st = () => page.evaluate(() => { const el = document.querySelector("looking-portrait"); return { face: el.face, a: +el.smileA.toFixed(2), g: !!el.gesture, vid: el.vid && el.vid.state }; });
  const is = (v, t) => Math.abs(v - t) < 14;
  const away = async () => { await page.mouse.move(700, 200); await page.waitForTimeout(1500); };

  await away();
  check("no button: normal frame", is(await blue(), 200), `blue=${await blue()}`);
  await page.hover("#buy"); await page.waitForTimeout(1500);
  check("data-look-here button: the smile, as before", is(await blue(), 100), `blue=${await blue()}`);
  await away();
  await page.hover("#brow"); await page.waitForTimeout(1500);
  let s = await st();
  check("data-lp-mimik=brauen: that face shows while the mouse is on the button", is(await blue(), 50) && s.face === "brauen" && s.a === 1, `blue=${await blue()} ${JSON.stringify(s)}`);
  await away();
  check("mouse away: the face goes", is(await blue(), 200), `blue=${await blue()}`);
  await page.hover("#wink"); await page.waitForTimeout(420);
  const mid = await blue();
  await page.waitForTimeout(2600);
  s = await st();
  check("data-lp-mimik=zwinkern: a short wink that ends by itself (mouse still on the button)", mid < 190 && is(await blue(), 200) && !s.g, `mid=${mid} end=${await blue()}`);
  await away();
  await page.hover("#buy"); await page.waitForTimeout(1500);
  check("after other faces the button shows the smile again", is(await blue(), 100), `blue=${await blue()}`);
  await away();

  // face="…": the smile rule shows another face
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("face", "brauen"));
  await page.hover("#buy"); await page.waitForTimeout(1500);
  check("face=brauen: the button shows the eyebrows where it showed the smile", is(await blue(), 50), `blue=${await blue()}`);
  await away();
  await page.evaluate(() => document.querySelector("looking-portrait").removeAttribute("face"));

  // from a script
  const ok = await page.evaluate(() => { const el = document.querySelector("looking-portrait"); return [el.mimik("brauen", 300), el.mimik("gibt-es-nicht")]; });
  await page.waitForTimeout(700);
  const m1 = await blue();
  await page.waitForTimeout(2200);
  check("portrait.mimik(name, ms): shows it, then it goes; unknown name = false", ok[0] === true && ok[1] === false && is(m1, 50) && is(await blue(), 200), `mid=${m1} end=${await blue()}`);

  // trigger video
  const vstate = () => page.evaluate(() => { const el = document.querySelector("looking-portrait"), v = el.shadowRoot.querySelector("video"); return { vid: el.vid && el.vid.state, on: !!v && v.classList.contains("on"), t: v ? v.currentTime : -1, muted: v && v.muted, cur: Math.hypot(el.cur.x, el.cur.y) }; });
  await page.mouse.move(980, 400); await page.waitForTimeout(600);
  const events = page.evaluate(() => new Promise((res) => { const el = document.querySelector("looking-portrait"), got = []; el.addEventListener("lp-video-start", () => got.push("start")); el.addEventListener("lp-video-end", () => { got.push("end"); res(got); }); setTimeout(() => res(got), 9000); }));
  await page.click("#vid");
  await page.waitForFunction(() => document.querySelector("looking-portrait").shadowRoot.querySelector("video.on"), null, { timeout: 6000 });
  let v = await vstate();
  check("data-lp-video click: the head is at the front, then the video shows", v.vid === "play" && v.cur < 0.05 && v.muted === true, JSON.stringify(v));
  const box = await page.evaluate(() => { const el = document.querySelector("looking-portrait"), a = el.getBoundingClientRect(), b = el.shadowRoot.querySelector("video").getBoundingClientRect(); return [b.left - a.left, b.top - a.top, b.width - a.width, b.height - a.height].map(Math.abs); });
  check("whole-photo portrait: the video covers the picture exactly", box.every((x) => x < 1), box.join(" "));
  await page.hover("#brow"); await page.waitForTimeout(500);
  check("while the video plays no face shows", (await st()).a === 0);
  const ev = await events;
  v = await vstate();
  check("the video ends: the portrait is back, events start + end", ev.join() === "start,end" && v.vid === null && !v.on, ev.join() + " " + JSON.stringify(v));
  await away();
  await page.hover("#vidh");
  await page.waitForFunction(() => document.querySelector("looking-portrait").vid, null, { timeout: 3000 }).then(() => check("data-lp-video=hover: the mouse on it starts the video", true), () => check("data-lp-video=hover: the mouse on it starts the video", false));
  await page.waitForFunction(() => !document.querySelector("looking-portrait").vid, null, { timeout: 12000 });
  await away();
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("video-on", "hover"));
  await page.hover("#buy");
  await page.waitForFunction(() => document.querySelector("looking-portrait").vid, null, { timeout: 3000 }).then(() => check("video-on=hover: a data-look-here button starts the video", true), () => check("video-on=hover: a data-look-here button starts the video", false));
  await page.waitForFunction(() => !document.querySelector("looking-portrait").vid, null, { timeout: 12000 });
  await away();
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("video-on", "click"));
  await page.click("looking-portrait");
  check("video-on=click: a click on the portrait starts the video", !!(await st()).vid);
  check("no script errors", errs.length === 0, errs.join(" | "));

  // square portrait: the video shows the whole photo, laid so that the square fits
  await page.goto(base + "/fmimik-sq/test.html");
  await page.waitForSelector("looking-portrait[data-ready]");
  await page.click("#vid");
  await page.waitForFunction(() => document.querySelector("looking-portrait").shadowRoot.querySelector("video.on"), null, { timeout: 8000 });
  const fit = await page.evaluate(async () => {
    const el = document.querySelector("looking-portrait"), a = el.getBoundingClientRect(), b = el.shadowRoot.querySelector("video").getBoundingClientRect();
    const m = await (await fetch("manifest.json")).json(), [x, y, w, h] = m.crop;
    // the square [x, y, w, h] of the video must lie on the element
    return [b.left + x * b.width - a.left, b.top + y * b.height - a.top, w * b.width - a.width, h * b.height - a.height].map(Math.abs);
  });
  check("square portrait: the square of the video lies exactly on the picture", fit.every((x) => x < 1.5), fit.map((x) => x.toFixed(2)).join(" "));

  await browser.close();
  console.log(fails ? `\n${fails} check(s) failed` : "\nall checks ok");
  process.exit(fails ? 1 : 0);
})();
