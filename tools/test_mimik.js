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

  // react="action:reaction …": what the portrait does for each thing the visitor does
  await page.waitForFunction(() => !document.querySelector("looking-portrait").vid, null, { timeout: 12000 });
  const react = (t) => page.evaluate((t) => { const el = document.querySelector("looking-portrait"); el.removeAttribute("video-on"); el.setAttribute("react", t); }, t);
  const sees = (face, ms = 4000) => page.waitForFunction((f) => { const el = document.querySelector("looking-portrait"); return el.face === f && el.smileA > 0.9; }, face, { timeout: ms }).then(() => true, () => false);
  const calm = () => page.waitForFunction(() => { const el = document.querySelector("looking-portrait"); return !el.gesture && !el.vid && el.smileA === 0; }, null, { timeout: 12000 }).catch(() => {});
  await away();
  await react("hover:brauen");
  await page.hover("#buy"); await page.waitForTimeout(1500);
  check("react hover:brauen: the button shows the eyebrows while the mouse is on it", is(await blue(), 50), `blue=${await blue()}`);
  await away();
  check("react hover: mouse away, the face goes", is(await blue(), 200), `blue=${await blue()}`);
  await react("tap:brauen");
  await page.hover("#buy"); await page.waitForTimeout(1200);
  check("react set: the old smile rule is off (button without a reaction shows nothing)", is(await blue(), 200), `blue=${await blue()}`);
  await page.click("looking-portrait");
  check("react tap:brauen: a click on the portrait shows the face once", await sees("brauen"));
  await calm();
  check("react tap: the face ends by itself", is(await blue(), 200), `blue=${await blue()}`);
  await react("near:smile");
  const eye = await page.evaluate(() => { const el = document.querySelector("looking-portrait"), e = el.eyes(); return [e.x, e.y]; });
  await page.mouse.move(eye[0] + 5, eye[1] + 5); await page.waitForTimeout(1500);
  check("react near:smile: the mouse near the face shows the smile", is(await blue(), 100), `blue=${await blue()}`);
  await away(); await calm();
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("idle", "0.6"));
  await react("idle:brauen");
  await page.mouse.move(720, 220);
  check("react idle:brauen: the mouse stands still, the face shows once", await sees("brauen"));
  await calm(); await page.waitForTimeout(1500);
  check("react idle: only once while the mouse stays still", is(await blue(), 200) && !(await st()).g, `blue=${await blue()}`);
  await react("leave:brauen");
  await page.mouse.move(700, 210); await page.waitForTimeout(200);
  await page.evaluate(() => document.dispatchEvent(new MouseEvent("mouseout", { relatedTarget: null })));
  check("react leave:brauen: the mouse leaves the page, the face shows", await sees("brauen"));
  await calm();
  await page.evaluate(() => document.querySelector("looking-portrait").removeAttribute("idle"));
  await react("show:brauen");
  await page.evaluate(() => { const d = document.createElement("div"); d.id = "tall"; d.style.height = "4000px"; document.body.append(d); scrollTo(0, 3500); });
  await page.waitForFunction(() => !document.querySelector("looking-portrait").visible, null, { timeout: 3000 }).catch(() => {});
  await page.evaluate(() => scrollTo(0, 0));
  check("react show:brauen: the portrait scrolls into view, the face shows", await sees("brauen"));
  await calm();
  await page.evaluate(() => document.getElementById("tall").remove());
  await react("click:video");
  await page.mouse.move(700, 200);
  await page.click("#buy");
  check("react click:video: a click on a data-look-here button plays the video", !!(await st()).vid);
  await page.waitForFunction(() => !document.querySelector("looking-portrait").vid, null, { timeout: 12000 });
  await away();
  await react("none");
  await page.hover("#buy"); await page.waitForTimeout(1200);
  const r2 = await page.evaluate(() => { const el = document.querySelector("looking-portrait"); const a = el.reactTo("tap"); el.setAttribute("react", "tap:zwinkern"); return [a, el.reactTo("tap"), el.reactTo("hover")]; });
  check("react none: nothing happens; reactTo(action) from a script", is(await blue(), 200) && r2.join() === "false,true,false", `blue=${await blue()} ${r2.join()}`);
  await calm();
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
