#!/usr/bin/env node
/*
 * Browser test for web/looking-portrait-3d.js with the fake 3D export (grey ball, red dot on the nose tip).
 * Checks: rest pose = the photo, the nose goes to the side of the mouse (all 4 directions), the motion is
 * smooth (no jump, no overshoot), it stops drawing when nothing moves, orbit mode, single-file page.
 *
 *   python tools/fake_export3d.py --out dist-test
 *   (cd dist-test && python -m http.server 8000) & node tools/test_3d.js http://localhost:8000/fake3d http://localhost:8000/fake3d-keys
 */
const { chromium } = require("playwright");
const base = (process.argv[2] || "http://localhost:8000").replace(/\/$/, "");
let fails = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) fails++; };

// centre of the red dot, in element pixels (reads the WebGL canvas)
const DOT = () => {
  const el = document.querySelector("looking-portrait-3d"); el.draw();
  const gl = el.gl, w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, px = new Uint8Array(w * h * 4);
  gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
  let sx = 0, sy = 0, n = 0;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = (y * w + x) * 4;
    if (px[i] > 180 && px[i + 1] < 90 && px[i + 2] < 90) { sx += x; sy += h - 1 - y; n++; }
  }
  return n ? { x: sx / n * el.clientWidth / w, y: sy / n * el.clientHeight / h, n } : null;
};

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 1000, height: 800 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  for (const file of ["index.html", "standalone.html"]) {
    await page.goto(`${base}/${file}`);
    await page.waitForSelector("looking-portrait-3d[data-ready]", { timeout: 15000 });
    const box = await page.locator("looking-portrait-3d").boundingBox();
    const m = await page.evaluate(() => document.querySelector("looking-portrait-3d").meta);
    const fx = box.x + box.width * m.face.x, fy = box.y + box.height * m.face.y;
    const settle = async (x, y) => { await page.mouse.move(x, y); await page.waitForTimeout(2500); return page.evaluate(DOT); };

    const mid = await settle(fx, fy);
    check(`${file}: Ruhe = Foto`, mid && Math.abs(mid.x - box.width * m.face.x) < 2 && Math.abs(mid.y - box.height * m.face.y) < 2, JSON.stringify(mid));
    const r = await settle(fx + 380, fy), l = await settle(fx - 380, fy), u = await settle(fx, fy - 250), d = await settle(fx, fy + 250);
    check(`${file}: Maus rechts → Nase rechts`, r.x > mid.x + 8 && Math.abs(r.y - mid.y) < 4, `dx=${(r.x - mid.x).toFixed(1)}`);
    check(`${file}: Maus links → Nase links`, l.x < mid.x - 8 && Math.abs(l.y - mid.y) < 4, `dx=${(l.x - mid.x).toFixed(1)}`);
    check(`${file}: Maus oben → Nase oben`, u.y < mid.y - 4, `dy=${(u.y - mid.y).toFixed(1)}`);
    check(`${file}: Maus unten → Nase unten`, d.y > mid.y + 4, `dy=${(d.y - mid.y).toFixed(1)}`);
    check(`${file}: links und rechts gleich weit`, Math.abs((r.x - mid.x) + (l.x - mid.x)) < 3);
  }

  // eyes: only the iris (bright green) moves; the lid line (dark green) and the white stay where they are
  {
    const EYE = ([ex, ey]) => {
      const el = document.querySelector("looking-portrait-3d"); el.setAttribute("light", 0);
      el.aim = () => ({ x: 0, y: 0 }); el.rot.x = el.rot.y = 0; el.eye.x = ex; el.eye.y = ey; el.draw();
      const gl = el.gl, w = gl.drawingBufferWidth, h = gl.drawingBufferHeight, px = new Uint8Array(w * h * 4);
      gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px);
      const sum = { iris: [0, 0, 0], lid: [0, 0, 0] };
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const i = (y * w + x) * 4, r = px[i], g = px[i + 1], b = px[i + 2];
        const k = r < 60 && b < 60 && g > 200 ? "iris" : r < 40 && b < 40 && g > 90 && g < 150 ? "lid" : null;
        if (k) { sum[k][0] += x; sum[k][1] += h - 1 - y; sum[k][2]++; }
      }
      const c = (s) => ({ x: s[0] / s[2], y: s[1] / s[2], n: s[2] });
      return { iris: c(sum.iris), lid: c(sum.lid) };
    };
    const e0 = await page.evaluate(EYE, [0, 0]), eR = await page.evaluate(EYE, [1, 0]), eL = await page.evaluate(EYE, [-1, 0]), eU = await page.evaluate(EYE, [0, 1]);
    const same = (a, b) => Math.abs(a.lid.x - b.lid.x) < 0.05 && Math.abs(a.lid.y - b.lid.y) < 0.05 && a.lid.n === b.lid.n;
    check("Augen: Pupille geht nach rechts und links", eR.iris.x > e0.iris.x + 1.5 && eL.iris.x < e0.iris.x - 1.5, `dx=${(eR.iris.x - e0.iris.x).toFixed(1)} / ${(eL.iris.x - e0.iris.x).toFixed(1)}`);
    check("Augen: Pupille geht nach oben", eU.iris.y < e0.iris.y - 0.5, `dy=${(eU.iris.y - e0.iris.y).toFixed(1)}`);
    check("Augen: Lider bleiben genau stehen", e0.lid.n > 100 && same(e0, eR) && same(e0, eL) && same(e0, eU), `Lid-Punkte ${e0.lid.n}`);
    check("Augen: Pupille bleibt ganz (wird nicht verzerrt)", Math.abs(eR.iris.n - e0.iris.n) < 0.12 * e0.iris.n, `${e0.iris.n} → ${eR.iris.n}`);
    await page.evaluate(() => { const el = document.querySelector("looking-portrait-3d"); delete el.aim; el.setAttribute("light", 0.5); });
  }

  // smooth: the mouse jumps from far left to far right; record the turn every frame
  const box = await page.locator("looking-portrait-3d").boundingBox();
  await page.mouse.move(box.x + 5, box.y + 100); await page.waitForTimeout(3000);
  await page.evaluate(() => { window.rec = []; const el = document.querySelector("looking-portrait-3d"); (function f() { window.rec.push(el.rot.x); requestAnimationFrame(f); })(); });
  await page.mouse.move(box.x + box.width - 5, box.y + 100); await page.waitForTimeout(2500);
  const rec = await page.evaluate(() => window.rec);
  const steps = rec.slice(1).map((v, i) => v - rec[i]);
  const maxStep = Math.max(...steps.map(Math.abs)), back = Math.min(...steps), end = rec[rec.length - 1], top = Math.max(...rec);
  check("weich: kein Sprung (kleine Schritte pro Bild)", maxStep < 0.25, `grösster Schritt ${maxStep.toFixed(3)} von 2.0 Weg`);
  check("weich: nie zurück, kein Überschwingen", back > -1e-3 && top <= end + 1e-3, `min Schritt ${back.toFixed(4)}`);
  check("weich: sanfter Start (erster Schritt klein)", Math.abs(steps.find((s) => Math.abs(s) > 1e-5) || 0) < 0.08);

  // idle: no drawing when nothing moves
  await page.waitForTimeout(2500);
  const f0 = await page.evaluate(() => document.querySelector("looking-portrait-3d").frames);
  await page.waitForTimeout(800);
  const f1 = await page.evaluate(() => document.querySelector("looking-portrait-3d").frames);
  check("Ruhe: zeichnet nicht weiter (spart Akku)", f1 === f0, `${f1 - f0} Bilder in 0.8 s`);

  // orbit: drag turns, the mouse alone does not
  await page.evaluate(() => document.querySelector("looking-portrait-3d").setAttribute("mode", "orbit"));
  await page.mouse.move(box.x + 300, box.y + 170); await page.waitForTimeout(3000);
  const o0 = await page.evaluate(DOT);
  await page.mouse.move(box.x + 500, box.y + 170); await page.waitForTimeout(1200);
  const o1 = await page.evaluate(DOT);
  check("Frei drehen: Maus ohne Ziehen dreht nicht", Math.abs(o1.x - o0.x) < 1.5);
  await page.mouse.move(box.x + 300, box.y + 170); await page.mouse.down(); await page.mouse.move(box.x + 420, box.y + 170, { steps: 8 }); await page.mouse.up();
  await page.waitForTimeout(2500);
  const o2 = await page.evaluate(DOT);
  check("Frei drehen: Ziehen nach rechts dreht nach rechts und bleibt", o2.x > o0.x + 8, `dx=${(o2.x - o0.x).toFixed(1)}`);

  // key models (variant A): the same ball three times, at −10°, 0°, +10°. Turning through them must be one even motion.
  if (process.argv[3]) {
    await page.goto(process.argv[3].replace(/\/$/, "") + "/index.html");
    await page.waitForSelector("looking-portrait-3d[data-ready]", { timeout: 15000 });
    const xs = [];
    for (let i = 0; i <= 24; i++) {
      xs.push(await page.evaluate((x) => { const el = document.querySelector("looking-portrait-3d"); el.setAttribute("light", 0); el.aim = () => ({ x, y: 0 }); el.rot.x = el.eye.x = x; el.rot.y = el.eye.y = 0; return [el.plan().length, 0]; }, -1 + i / 12)
        .then(async ([n]) => [n, (await page.evaluate(DOT)).x]));
    }
    const pos = xs.map((v) => v[1]), d = pos.slice(1).map((v, i) => v - pos[i]), mean = (pos[24] - pos[0]) / 24;
    check("Stütz-Modelle: an manchen Stellen werden zwei gemischt", xs.some((v) => v[0] === 2) && xs.some((v) => v[0] === 1));
    check("Stütz-Modelle: Nase wandert gleichmässig von links nach rechts", mean > 1 && Math.min(...d) > 0.3 * mean && Math.max(...d) < 2 * mean,
      `Schritt ${Math.min(...d).toFixed(1)} … ${Math.max(...d).toFixed(1)} px, Mittel ${mean.toFixed(1)}`);
    check("Stütz-Modelle: Ruhe = Foto", Math.abs(pos[12] - 500.2) < 2, `x=${pos[12].toFixed(1)}`);
  }

  check("keine Fehler in der Seite", errors.length === 0, errors.join(" | "));
  await browser.close();
  console.log(fails ? `\n${fails} FEHLER` : "\nalles ok");
  process.exit(fails ? 1 : 0);
})();
