#!/usr/bin/env node
/*
 * Browser test for the landing page gallery (site/index.html, rooms «Alte Meister», «Die Berühmten» and «Mimik»).
 *   (cd site && python -m http.server 8011) & node tools/test_site.js http://localhost:8011/
 */
const { chromium, devices } = require("playwright");
const url = process.argv[2] || "http://localhost:8011/";
let fails = 0;
const check = (name, ok, info = "") => { console.log(`${ok ? "ok  " : "FAIL"}  ${name}  ${info}`); if (!ok) fails++; };

async function run(browser, label, ctxOpts, small, lite = small) {
  if (process.env.ONLY && process.env.ONLY !== label) return;  // ONLY="desktop 2x" node tools/test_site.js: one run only
  const ctx = await browser.newContext(ctxOpts);
  const page = await ctx.newPage();
  const errors = [], missing = [], asked = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("response", (r) => { asked.push(r.url()); if (r.status() >= 400) missing.push(`${r.status()} ${r.url()}`); });
  await page.goto(url);
  // performance: at the top of the page only the paintings near the screen are live (it was all of room 1: 0.5 GB of pictures)
  await page.waitForTimeout(800);
  const atTop = await page.evaluate(() => document.querySelectorAll(".art-pic looking-portrait").length);
  check(`${label}: few live portraits at the top of the page`, atTop <= 3, String(atTop));
  let most = 0;
  for (const R of ["#galerie", "#ruhm"]) {
    await page.evaluate((r) => { window.R = r; }, R);  // the checks below run in the page and read R there
    const want = await page.locator(`${R} .art-pic[data-portrait]`).count();
    check(`${label} ${R}: paintings on the wall`, want >= 6, String(want));
    // walk down the wall, so every painting comes near the screen once
    const tops = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic`)].map((b) => b.getBoundingClientRect().top + scrollY));
    let ready = 0, flow = 0;
    for (const top of [...new Set(tops.map((t) => Math.round(t / 200) * 200))]) {
      await page.evaluate((y) => scrollTo(0, y - innerHeight / 2), top);
      await page.waitForTimeout(400);
      most = Math.max(most, await page.evaluate(() => document.querySelectorAll(".art-pic looking-portrait").length));
    }
    await page.locator(`${R}-cta`).scrollIntoViewIfNeeded();
    await page.waitForFunction(() => { const l = [...document.querySelectorAll(`${R} .art-pic looking-portrait`)]; return l.length && l.every((p) => p.hasAttribute("data-ready") && p.view); }, null, { timeout: 60000 }).catch(() => {});
    const st = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].map((p) => ({ ready: p.hasAttribute("data-ready"), flow: !!p.view, lids: !!(p.view && p.view.hasLids), m: p.getAttribute("manifest") })));
    ready = st.filter((s) => s.ready).length; flow = st.filter((s) => s.flow && s.lids).length;
    check(`${label} ${R}: live portraits near the screen are ready`, st.length > 0 && ready === st.length, `${ready}/${st.length}`);
    check(`${label} ${R}: smooth in-between frames + live lids (WebGL)`, flow === st.length, `${flow}/${st.length}`);
    // sharp mode: the fine texture must not go soft and sharp again while the head turns (was 21 % on Van Gogh)
    if (!small) {
      const pump = await page.evaluate(async () => {
        const el = document.querySelector(`${R} .art-pic looking-portrait`), c = el.canvas, w = c.width, h = c.height, n = el.n;
        const detail = () => {
          const d = c.getContext("2d").getImageData(0, 0, w, h).data, L = new Float32Array(w * h);
          for (let i = 0; i < w * h; i++) L[i] = 0.299 * d[4 * i] + 0.587 * d[4 * i + 1] + 0.114 * d[4 * i + 2];
          let s = 0;
          for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) { const i = y * w + x; s += Math.abs(4 * L[i] - L[i - 1] - L[i + 1] - L[i - w] - L[i + w]); }
          return s / (w * h);
        };
        // one grid step to the side of the middle: on the frame, and half way to the next one
        const at = (gx) => { el.view.draw(el.ctx, gx, (n - 1) / 2, 0, 0, null); return detail(); };
        const a = at((n - 1) / 2 + 1), m = at((n - 1) / 2 + 1.5), b = at((n - 1) / 2 + 2);
        return 1 - m / ((a + b) / 2);
      });
      check(`${label} ${R}: texture stays sharp between two frames`, pump < 0.04, `${(pump * 100).toFixed(1)} % softer half way`);
    }
    // a normal screen (1x) shows the frames with no more pixels than the small files have; a sharp screen (2x) gets the big ones
    check(`${label} ${R}: ${lite ? "small" : "big"} files are used`, st.every((s) => s.m.includes("/s/") === lite), st[0] && st[0].m);
    if (!small) {
      // pointer on the button: everyone looks there and smiles
      await page.locator(`${R}-cta`).hover();
      await page.waitForTimeout(2500);
      // only portraits on the screen animate (the others sleep)
      const sm = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].filter((p) => p.visible).map((p) => p.smileA));
      check(`${label} ${R}: hover on the button -> all on screen smile`, sm.length >= 2 && sm.every((v) => v > 0.9), sm.map((v) => v.toFixed(2)).join(" "));
      const b = await page.locator(`${R}-cta`).boundingBox();
      const dir = await page.evaluate(([bx, by]) => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].filter((p) => p.visible).map((p) => { const r = p.getBoundingClientRect(); return Math.sign(bx - (r.left + r.width / 2)) * p.cur.x >= -0.05 && p.cur.y > 0; }), [b.x + b.width / 2, b.y]);
      check(`${label} ${R}: all on screen look towards the button`, dir.length >= 2 && dir.every(Boolean), dir.join(" "));
      // sharp="2" freezes the gaze (eyes come from the middle frame only): the gallery must use 1
      const sh = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].map((p) => p.getAttribute("sharp")));
      check(`${label} ${R}: eyes follow the pointer (sharp mode 1)`, sh.length > 0 && sh.every((v) => v === "1"), sh.join(" "));
      // pointer on one face: that one smiles, the others stop
      await page.mouse.move(5, 5);
      // the first painting of the room: its frame (the live portrait in it comes and goes with the distance to the screen)
      const first = page.locator(`${R} .art-pic`).first();
      await first.scrollIntoViewIfNeeded();
      // the painting may have gone live just now (paintings far from the screen are still pictures): wait for its smile files
      await page.waitForFunction(() => { const p = document.querySelector(`${R} .art-pic`).lp; return p && p.view && p.extra.smile; }, null, { timeout: 30000 }).catch(() => {});
      const fb = await first.boundingBox();
      await page.mouse.move(fb.x + fb.width / 2, fb.y + fb.height * 0.45, { steps: 8 });
      await page.waitForFunction(() => document.querySelector(`${R} .art-pic looking-portrait`).smileA > 0.9, null, { timeout: 12000 }).catch(() => {});  // slow machines need longer
      await page.waitForTimeout(600);
      const near = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].map((p) => p.smileA));
      check(`${label} ${R}: pointer on a face -> it smiles`, near[0] > 0.9, near.map((v) => v.toFixed(2)).join(" "));
      await page.locator(`${R} .switch`).click();
      check(`${label} ${R}: light switch -> torch mode`, await page.evaluate(() => document.querySelector(R).classList.contains("night")));
      // torch on a painting: it makes its own funny face (data-face) instead of the smile
      await page.mouse.move(5, 5);
      await first.scrollIntoViewIfNeeded();
      const tb = await first.boundingBox();
      await page.mouse.move(tb.x + tb.width / 2, tb.y + tb.height * 0.45, { steps: 8 });
      await page.waitForFunction(() => { const p = document.querySelector(`${R} .art-pic looking-portrait`); return p.face === p.parentNode.dataset.face && p.smileA > 0.9; }, null, { timeout: 20000 }).catch(() => {});
      const tf = await page.evaluate(() => { const ps = [...document.querySelectorAll(`${R} .art-pic looking-portrait`)]; return { want: ps[0].parentNode.dataset.face, face: ps[0].face, a: ps[0].smileA, set: ps.map((p) => p.getAttribute("face")), kinds: new Set(ps.map((p) => p.parentNode.dataset.face)).size }; });
      check(`${label} ${R}: torch on a painting -> its funny face`, !!tf.want && tf.face === tf.want && tf.a > 0.9, `${tf.face} ${tf.a.toFixed(2)}`);
      await page.waitForTimeout(6000);  // the torch rests on the painting: the face must stay (a still pointer is "idle" after 4 s by default)
      const stay = await page.evaluate(() => document.querySelector(`${R} .art-pic looking-portrait`).smileA);
      check(`${label} ${R}: the face stays while the torch rests there`, stay > 0.9, stay.toFixed(2));
      check(`${label} ${R}: every painting has another face`, tf.kinds === tf.set.length && tf.set.every(Boolean), tf.set.join(" "));
      await page.locator(`${R} .switch`).click();
      await page.waitForTimeout(1500);
      const back = await page.evaluate(() => [...document.querySelectorAll(`${R} .art-pic looking-portrait`)].map((p) => p.getAttribute("face")));
      check(`${label} ${R}: light on -> the smile is back`, back.every((v) => !v), back.join(" "));
    }
  }
  // clips
  const nv = await page.locator(".clip video").count();
  check(`${label}: mimic clips`, nv >= 2, String(nv));
  await page.locator("#clips").scrollIntoViewIfNeeded();
  await page.waitForFunction(() => [...document.querySelectorAll(".clip video")].some((v) => !v.paused && v.videoWidth > 0 && v.readyState >= 2), null, { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(1500);
  // a clip loads and plays when it is on the screen (on a phone: one at a time)
  const vs = await page.evaluate(() => [...document.querySelectorAll(".clip video")].map((v) => ({ ok: v.readyState >= 2, w: v.videoWidth, playing: !v.paused, err: !!v.error })));
  check(`${label}: clips load and play on screen`, vs.every((v) => !v.err && v.playing === (v.ok && v.w > 0)) && vs.some((v) => v.playing), JSON.stringify(vs));
  // the hero portrait still works with the new script
  await page.evaluate(() => scrollTo(0, 0));
  await page.waitForSelector("#demo looking-portrait[data-ready]", { timeout: 30000 }).catch(() => {});
  check(`${label}: hero portrait ready`, await page.evaluate(() => { const p = document.querySelector("#demo looking-portrait"); return p.hasAttribute("data-ready") && !!p.view; }));
  // the hero uses body mode: the body model sits in the portrait and is shown
  await page.waitForFunction(() => { const p = document.querySelector("#demo looking-portrait"), d = p.shadowRoot && p.shadowRoot.querySelector("looking-portrait-3d"); return d && +getComputedStyle(d).opacity > 0.9; }, null, { timeout: 30000 }).catch(() => {});
  check(`${label}: hero body mode on`, await page.evaluate(() => { const p = document.querySelector("#demo looking-portrait"), d = p.shadowRoot && p.shadowRoot.querySelector("looking-portrait-3d"); return !!d && +getComputedStyle(d).opacity > 0.9 && +p.opt("body") > 0; }));
  // the hero's files are complete, with the detail picture (the middle frame in photo size). The player uses it on a
  // desktop computer with a graphics card: the canvas is then as wide as the head part in the body model's photo.
  // The test browser has no graphics card, so the picture is switched on by hand (detail-on="always").
  const heroInfo = () => page.evaluate(async () => {
    const p = document.querySelector("#demo looking-portrait"), used = p.getAttribute("manifest"), dir = used.replace(/manifest\.json.*$/, ""), bad = [];
    const m = await (await fetch(used)).json(), x = m.extras || {};
    const files = [m.sprite, m.poster, x.flow, x.smile, x["smile-flow"], x.detail, m.video && m.video.file, ...(m.body ? m.body.files : []), ...Object.values(m.mimik || {}).flatMap((f) => [f.img, f.flow])];
    for (const f of files) if (!f || !(await fetch(dir + f, { method: "HEAD" })).ok) bad.push(dir + f);
    return { used, bad, frame: m.frame_size[0], canvas: p.canvas.width, det: !!(p.view && p.view.hasDet) };
  });
  let hero = await heroInfo();
  check(`${label}: hero files complete, with the detail picture`, hero.bad.length === 0, JSON.stringify(hero));
  check(`${label}: no graphics card -> hero stays at frame size`, !hero.det && hero.canvas <= hero.frame, JSON.stringify(hero));
  if (!small) {
  await page.evaluate(() => document.querySelector("#demo looking-portrait").setAttribute("detail-on", "always"));
  await page.waitForFunction(() => { const p = document.querySelector("#demo looking-portrait"); return p.view && p.view.hasDet && p.canvas.width > p.cw * 1.5; }, null, { timeout: 30000 }).catch(() => {});
  hero = await heroInfo();
  check(`${label}: detail picture on -> hero draws bigger than a frame`, hero.det && hero.canvas > hero.frame * 1.5, JSON.stringify(hero));
  await page.evaluate(() => document.querySelector("#demo looking-portrait").removeAttribute("detail-on"));
  }
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  check(`${label}: no sideways scrolling`, wide <= 1, `${wide}px`);
  check(`${label}: no missing files`, missing.length === 0, missing.join(", "));
  check(`${label}: never all paintings live at once`, most > 0 && most <= 11, String(most));
  // … but the files of the paintings further ahead are downloaded early (1.5 screens), so they go live at once on a slow line
  const early = asked.filter((u) => /galerie\/(v5|ruhm1)\/[^/]+\/(s\/)?[^/]+\.webp$/.test(u)).length;
  check(`${label}: painting files are downloaded`, early >= 16, String(early));
  // away and back: the paintings come back live (their pictures wait on the GPU or are unpacked in the background)
  await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(600);
  await page.locator("#galerie-cta").scrollIntoViewIfNeeded();
  const back = await page.waitForFunction(() => { const l = [...document.querySelectorAll("#galerie .art-pic looking-portrait")]; return l.length && l.every((p) => p.hasAttribute("data-ready") && p.view); }, null, { timeout: 30000 }).then(() => true, () => false);
  check(`${label}: paintings are live again after scrolling away and back`, back);
  check(`${label}: no console errors`, errors.length === 0, errors.join(" | "));
  await ctx.close();
}

(async () => {
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"] });
  await run(browser, "desktop", { viewport: { width: 1440, height: 900 } }, false, true);
  // sharp screen: the big files. No motion checks here (4x the pixels: the software GPU of a test machine is too slow for their time limits)
  await run(browser, "desktop 2x", { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 }, true, false);
  await run(browser, "phone", { ...devices["iPhone 13"] }, true);
  await browser.close();
  console.log(fails ? `\n${fails} FAILED` : "\nall ok");
  process.exit(fails ? 1 : 0);
})();
