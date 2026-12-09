#!/usr/bin/env node
/*
 * Browser test for body mode (web/looking-portrait-body.js): the raster head as a living texture on the relief.
 * Needs a fake export with a fake body model. Every raster frame has a color code (red = row, green = column),
 * the test reads it back from the RELIEF's canvas: so it knows the relief shows the raster's picture of now.
 *
 *   python tools/fake_export.py photo.jpg --full --name fakebody --body --out dist-test
 *   (cd dist-test/fakebody && python -m http.server 8000) &
 *   node tools/test_body.js http://localhost:8000/        # index.html (files) and standalone.html (one file)
 */
const { chromium } = require("playwright");

const base = process.argv[2];
if (!base) { console.error("usage: node tools/test_body.js http://localhost:8000/"); process.exit(2); }
let bad = 0;
const check = (ok, name, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) bad++; };

(async () => {
  const browser = await chromium.launch();
  for (const file of ["index.html", "standalone.html"]) {
    console.log(`\n== ${file}`);
    const page = await browser.newPage({ viewport: { width: 1300, height: 900 } });
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    await page.goto(new URL(file, base).href);
    const state = () => page.evaluate(() => {
      const r = document.querySelector("looking-portrait"), d = r.shadowRoot.querySelector("looking-portrait-3d");
      return { relief: !!d, shown: d ? d.style.opacity : null, yaw: d ? +d.getAttribute("yaw") : null, pitch: d ? +d.getAttribute("pitch") : null,
               aim: d && d.hy ? d.hy.aim : null, drawn: { x: r.drawn.x, y: r.drawn.y }, gazeOn: d && d.hy ? d.hy.on : null };
    });
    /** color in the middle of the raster picture: from the raster's own canvas, and from the relief's canvas */
    const colors = () => page.evaluate(() => {
      const r = document.querySelector("looking-portrait"), d = r.shadowRoot.querySelector("looking-portrait-3d");
      const c = r.canvas, a = c.getContext("2d").getImageData(c.width >> 1, c.height >> 1, 1, 1).data;
      const p = r.opt("body-patch").split(" ").map(Number), gl = d.gl;
      d.dirty = true; d.draw();
      const px = new Uint8Array(4);
      gl.readPixels(Math.round((p[0] + p[2] / 2) * gl.drawingBufferWidth), Math.round((1 - (p[1] + p[3] / 2)) * gl.drawingBufferHeight), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
      return { raster: [a[0], a[1], a[2]], relief: [px[0], px[1], px[2]] };
    });
    const cell = (rgb) => ({ row: (rgb[0] - 40) / 25, col: (rgb[1] - 40) / 25 });
    const near = (a, b, tol) => a.every((v, i) => Math.abs(v - b[i]) <= tol);

    await page.waitForFunction(() => { const d = document.querySelector("looking-portrait")?.shadowRoot.querySelector("looking-portrait-3d"); return d && d.style.opacity === "1"; }, null, { timeout: 20000 })
      .catch(() => {});
    let s = await state();
    check(s.relief && s.shown === "1", "body 1 -> the relief lies over the raster and is shown", JSON.stringify({ relief: s.relief, shown: s.shown }));
    check(s.yaw === 10 && s.pitch === 6, "body 1 -> relief turns 10° / 6° at most", `${s.yaw} / ${s.pitch}`);
    check(s.gazeOn === 0, "export without browser gaze -> no eye layer");

    // far right: the raster shows a right column, and the relief shows the same frame
    await page.mouse.move(1290, 300);
    await page.waitForTimeout(3500);
    s = await state();
    let c = await colors();
    check(cell(c.raster).col > 4.5, "pointer right -> raster shows a right frame", JSON.stringify(cell(c.raster)));
    check(near(c.raster, c.relief, 28), "the relief shows the raster's picture of now", JSON.stringify(c));
    check(Math.abs(s.aim.x - s.drawn.x) < 0.02 && Math.abs(s.aim.y + s.drawn.y) < 0.02 && s.aim.x > 0.3, "the relief turns with the raster head", JSON.stringify(s.aim));
    await page.mouse.move(10, 300);
    await page.waitForTimeout(3500);
    c = await colors();
    check(cell(c.raster).col < 1.5 && near(c.raster, c.relief, 28), "pointer left -> both show a left frame", JSON.stringify(c));

    // live strength
    await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("body", "0.5"));
    await page.waitForTimeout(400);
    s = await state();
    check(s.yaw === 5 && s.shown === "1", "body 0.5 -> half the turn", String(s.yaw));
    await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("body", "0"));
    await page.waitForTimeout(600);
    s = await state();
    check(s.shown === "0", "body 0 -> relief hidden, the plain raster head shows");
    await page.evaluate(() => document.querySelector("looking-portrait").setAttribute("body", "1"));
    await page.mouse.move(600, 300);
    await page.waitForTimeout(1500);
    s = await state();
    check(s.shown === "1", "body 1 again -> relief back");
    check(errors.length === 0, "no errors in the page", errors.slice(0, 3).join(" | "));
    await page.close();
  }

  // a head without body model: nothing is loaded, nothing changes
  console.log("\n== body attribute on an export without a body model");
  const page = await browser.newPage();
  const asked = [];
  page.on("request", (r) => asked.push(r.url()));
  await page.goto(new URL("index.html", base).href);
  await page.evaluate(() => { const r = document.querySelector("looking-portrait"); r.removeAttribute("body-src"); r._body && r._body.destroy(); });
  await page.setContent(`<looking-portrait src="${new URL("fakebody.webp", base).href}" grid="7" body="1"></looking-portrait><script src="${new URL("looking-portrait.js", base).href}"></script>`);
  await page.waitForFunction(() => document.querySelector("looking-portrait")?.hasAttribute("data-ready"), null, { timeout: 20000 });
  const before = asked.length;
  await page.waitForTimeout(800);
  check(!asked.slice(before).some((u) => /body|3d/.test(u)) && !(await page.evaluate(() => !!window.LookingPortraitBody)), "no body code is loaded");
  await browser.close();
  console.log(bad ? `\n${bad} check(s) FAILED` : "\nall checks ok");
  process.exit(bad ? 1 : 0);
})();
