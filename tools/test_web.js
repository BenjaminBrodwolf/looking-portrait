#!/usr/bin/env node
/*
 * Browser test for web/looking-portrait.js, with a fake export (tools/fake_export.py).
 * Each frame has a color code: red = row, green = column, blue = kind (200 open, 0 blink, 100 smile). The test moves the mouse and
 * reads the color back, so it knows which frame is shown.
 *
 *   python tools/fake_export.py photo.jpg --full
 *   node tools/test_web.js dist-test/fake/standalone.html
 *   (cd dist-test/fake && python -m http.server 8000) & node tools/test_web.js http://localhost:8000/index.html   # + manifest test
 */
const { chromium } = require("playwright");
const path = require("path");

const page_ = process.argv[2] || "dist-test/fake/standalone.html";
const decode = ([r, g]) => ({ row: (r - 40) / 25, col: (g - 40) / 25 });
let fails = 0;
const check = (name, ok, info) => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) fails++; };

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.goto(/^https?:/.test(page_) ? page_ : "file://" + path.resolve(page_));
  await page.waitForSelector("looking-portrait[data-ready]");
  // instant follow and a short fade, so the test can read clean frames
  await page.evaluate(() => { const el = document.querySelector("looking-portrait"); el.setAttribute("ease", "1"); el.setAttribute("fade-ms", "40"); el.setAttribute("range", "1"); });
  await page.waitForTimeout(800); // flow sprite loads after the main sprite
  const mode = await page.evaluate(() => (document.querySelector("looking-portrait").view ? "flow" : "2d"));
  check("flow sprite -> live in-between frames (WebGL)", mode === "flow", mode);

  const eye = await page.evaluate(() => {
    const el = document.querySelector("looking-portrait"), r = el.getBoundingClientRect();
    return { x: r.left + r.width * +el.getAttribute("eye-x"), y: r.top + r.height * +el.getAttribute("eye-y") };
  });
  // the visible canvas: the 2D one, or the WebGL one (smooth in-between frames); read via a 2D copy
  const read = (before) => page.evaluate((before) => {
    if (before) new Function(before)();
    const cs = [...document.querySelector("looking-portrait").shadowRoot.querySelectorAll("canvas")];
    const c = cs.find((x) => x.style.display !== "none");
    const t = document.createElement("canvas"); t.width = c.width; t.height = c.height;
    t.getContext("2d").drawImage(c, 0, 0);
    const d = t.getContext("2d").getImageData(c.width >> 1, c.height >> 1, 1, 1).data;
    return [d[0], d[1], d[2]];
  }, before);
  const clampX = (v) => Math.max(1, Math.min(1439, v)), clampY = (v) => Math.max(1, Math.min(899, v));
  const at = async (dx, dy) => { await page.mouse.move(clampX(eye.x + dx), clampY(eye.y + dy), { steps: 2 }); await page.waitForTimeout(400); return decode(await read()); };
  const near = (v, t) => Math.abs(v - t) < 0.6;

  let f = await at(0, 0);
  check("mouse on the eyes -> center frame", near(f.row, 3) && near(f.col, 3), JSON.stringify(f));
  f = await at(2000, 0);
  check("right screen edge -> strong turn right, middle row", f.col > 4.4 && near(f.row, 3), JSON.stringify(f));
  f = await at(-2000, 0);
  check("left screen edge -> first column", f.col < 0.6 && near(f.row, 3), JSON.stringify(f));
  f = await at(0, 2000);
  check("bottom screen edge -> lower rows", f.row > 4 && near(f.col, 3), JSON.stringify(f));
  f = await at(0, -2000);
  check("top screen edge -> upper rows", f.row < 2.5 && near(f.col, 3), JSON.stringify(f));
  f = await at(150, 150);
  check("diagonal down-right -> same turn on both axes", f.row > 3 && f.col > 3 && Math.abs((f.row - 3) - (f.col - 3)) < 0.6, JSON.stringify(f));
  const a = await at(120, 0), b = await at(500, 0);
  check("further away -> more turn", b.col > a.col && a.col > 3, `${a.col} < ${b.col}`);

  // data-look-here: hovering a button pulls the gaze to it
  await page.evaluate(() => {
    const b = document.createElement("button");
    b.textContent = "Jetzt kaufen"; b.setAttribute("data-look-here", "");
    b.style.cssText = "position:fixed;left:20px;bottom:20px;padding:12px";
    document.body.append(b);
  });
  await page.hover("button");
  await page.waitForTimeout(400);
  f = decode(await read());
  check("hover on data-look-here button (bottom left) -> looks down-left", f.col < 3 && f.row > 3, JSON.stringify(f));
  await page.waitForTimeout(400);
  let px = await read();
  check("hover on the button -> smile frame", Math.abs(px[2] - 100) < 12, `blue=${px[2]}`);
  await page.mouse.move(eye.x + 1, eye.y + 1);
  await page.waitForTimeout(2500);
  px = await read();
  check("mouse away from the button -> smile goes away", Math.abs(px[2] - 200) < 12, `blue=${px[2]}`);

  // blink: start one now and read during it
  await page.mouse.move(eye.x, eye.y);
  await page.waitForTimeout(400);
  // draw one frame in the middle of a blink (lids fully shut) and read it right away
  px = await read(`const el = document.querySelector("looking-portrait");
    el.blinkT0 = performance.now(); el.draw(el.cur.x, el.cur.y, el.blinkT0 + 110);`);
  check("blink -> eye strip shown", px[2] < 30, `blue=${px[2]}`);
  await page.waitForTimeout(300);
  px = await read();
  check("after the blink -> eyes open again", Math.abs(px[2] - 200) < 12, `blue=${px[2]}`);

  // fade mode: half way between two frames there is no blend once the fade is over
  const half = await page.evaluate(() => {
    const el = document.querySelector("looking-portrait");
    el.setAttribute("morph", "fade"); el.stopFlow();
    el.cell = [3, 3]; el.prevCell = null;
    el.draw(1 / 6, 0, performance.now() - 1000); // x = 1/6 is column 3.5, between two frames
    const c = el.shadowRoot.querySelector("canvas");
    const d = [...c.getContext("2d").getImageData(c.width >> 1, c.height >> 1, 1, 1).data];
    el.removeAttribute("morph"); el.startFlow();
    return d;
  });
  check("between two frames -> one clean frame (no ghost)", Math.abs(decode(half).col - Math.round(decode(half).col)) < 0.1, JSON.stringify(decode(half)));

  // look-at: idle mouse -> looks at the selector target
  await page.mouse.move(eye.x, eye.y);
  await page.evaluate(() => {
    const el = document.querySelector("looking-portrait");
    el.setAttribute("look-at", "button");
    document.querySelector("button").removeAttribute("data-look-here");
  });
  await page.waitForTimeout(4600);
  f = decode(await read());
  check("idle mouse + look-at -> looks at the button", f.col < 3 && f.row > 3, JSON.stringify(f));

  // mouse leaves the window -> head goes back to the middle (without look-at)
  await page.evaluate(() => document.querySelector("looking-portrait").removeAttribute("look-at"));
  await page.mouse.move(eye.x + 300, eye.y);
  await page.waitForTimeout(150);
  await page.mouse.move(-50, eye.y);
  await page.dispatchEvent("html", "mouseout", { relatedTarget: null });
  await page.waitForTimeout(2500);
  f = decode(await read());
  check("mouse leaves the window -> back to the middle", near(f.row, 3) && near(f.col, 3), JSON.stringify(f));

  // look-here: a CSS selector on the portrait; what it matches counts like a data-look-here element (the button has no mark now)
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  // no blinking in this part: a blink at the moment of a read gives blue = 0 … 200, and the check fails by chance
  const blinkWas = await page.evaluate(() => { const el = document.querySelector("looking-portrait"), was = el.getAttribute("blink-every"); el.setAttribute("blink-every", "0"); return was; });
  await page.waitForTimeout(500);   // a blink that runs now ends
  const blueOn = async () => { await page.mouse.move(eye.x, eye.y); await page.hover("button"); await page.waitForTimeout(900); return (await read())[2]; };
  let blue = await blueOn();
  check("plain button, no look-here -> no smile", Math.abs(blue - 200) < 12, `blue=${blue}`);
  await page.evaluate(() => { document.querySelector("button").className = "buy"; document.querySelector("looking-portrait").setAttribute("look-here", "#nothing, .buy"); });
  blue = await blueOn();
  check("look-here=\".buy\" + hover on the button -> smile, like data-look-here", Math.abs(blue - 100) < 12, `blue=${blue}`);
  let here = await page.evaluate(() => { const el = document.querySelector("looking-portrait"); return [el.here() === document.querySelector("button"), el.ownHere(document.body)]; });
  check("look-here: the button pulls the gaze, the page body does not", here[0] === true && here[1] === null, JSON.stringify(here));
  const clicks = await page.evaluate(() => {
    const el = document.querySelector("looking-portrait"); let n = 0; const old = el.reactTo; el.reactTo = (a) => { if (a === "click") n++; };
    document.querySelector("button").click(); document.body.click(); el.reactTo = old; return n;
  });
  check("look-here: a click on the button is the action \"click\" (a click beside it is not)", clicks === 1, `clicks=${clicks}`);
  await page.mouse.move(eye.x + 1, eye.y + 1);
  await page.waitForTimeout(2500);
  blue = (await read())[2];
  check("look-here: mouse away from the button -> smile goes away", Math.abs(blue - 200) < 12, `blue=${blue}`);
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("look-here", "((no selector"));
  blue = await blueOn();
  check("look-here with a wrong selector -> no error, no smile", Math.abs(blue - 200) < 12 && !errors.length, `blue=${blue} ${errors.join(" | ")}`);
  await page.evaluate((was) => { const el = document.querySelector("looking-portrait"); el.removeAttribute("look-here"); if (was === null) el.removeAttribute("blink-every"); else el.setAttribute("blink-every", was); }, blinkWas);
  await page.mouse.move(eye.x, eye.y);

  // range: only part of the rendered turn is used
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("range", "0.5"));
  f = await at(2000, 0);
  check("range 0.5 + far right -> only half the turn", f.col > 3.5 && f.col < 5.4, JSON.stringify(f));
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("range", "1"));

  // calm spring (default ease): the head does not jump to the target at once
  await page.mouse.move(eye.x, eye.y); await page.waitForTimeout(300);
  await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("ease", "0.06"));
  await page.mouse.move(clampX(eye.x + 2000), eye.y);
  await page.waitForTimeout(80);
  const early = decode(await read());
  await page.waitForTimeout(3500); // software WebGL in tests can run at low frame rates
  const late = decode(await read());
  check("default ease -> starts slowly, arrives later", early.col < 4.5 && late.col > 5, `${early.col} -> ${late.col}`);

  // manifest="…": a second portrait reads everything from manifest.json
  const ok = await page.evaluate(async () => {
    if (location.protocol === "file:") return "skip";
    const el = document.createElement("looking-portrait");
    el.setAttribute("manifest", "manifest.json"); el.style.width = "300px";
    document.body.append(el);
    for (let i = 0; i < 50 && !el.hasAttribute("data-ready"); i++) await new Promise((r) => setTimeout(r, 100));
    return el.hasAttribute("data-ready") && el.opt("grid") && el.opt("src").endsWith(".webp") ? "ok" : "no";
  });
  if (ok !== "skip") check("manifest attribute -> loads sprite and settings", ok === "ok", ok);

  await browser.close();
  console.log(fails ? `\n${fails} check(s) failed` : "\nall checks ok");
  process.exit(fails ? 1 : 0);
})();
