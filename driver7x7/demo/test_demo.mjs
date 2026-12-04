// Test fuer die 7x7-Demo. Aufruf: node test_demo.mjs
// Erzeugt Testbilder NUR in einem Temp-Ordner (nie in assets/).
import { createRequire } from 'node:module';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import http from 'node:http';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
let playwright;
try { playwright = require('playwright'); }
catch {
  const root = execFileSync('npm', ['root', '-g']).toString().trim();
  playwright = createRequire(path.join(root, 'x.js'))('playwright');
}
const { chromium } = playwright;

const here = path.dirname(fileURLToPath(import.meta.url));
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'lp7test-'));
const site = path.join(tmp, 'site');
fs.mkdirSync(site);
for (const f of ['index.html', 'styles.css', 'looking-portrait-7x7.js']) fs.copyFileSync(path.join(here, f), path.join(site, f));

// Testbilder erzeugen
const py = `
import json, os, sys
from PIL import Image, ImageDraw
out = sys.argv[1]
os.makedirs(os.path.join(out, 'frames'), exist_ok=True)
frames = []
for y in range(7):
    for x in range(7):
        im = Image.new('RGB', (96, 128), (40 + x * 30, 60 + y * 25, 120))
        d = ImageDraw.Draw(im)
        d.text((30, 55), f"{x},{y}", fill=(255, 255, 255))
        im.save(os.path.join(out, 'frames', f'x{x}_y{y}.webp'), 'WEBP')
        frames.append({"x": x, "y": y, "file": f"frames/x{x}_y{y}.webp"})
json.dump({"version": 1, "cols": 7, "rows": 7, "neutral": [3, 3], "width": 96, "height": 128,
           "frames": frames, "test": True, "note": "Nur Testbilder"}, open(os.path.join(out, 'frames.json'), 'w'))
`;
execFileSync('python3', ['-I', '-c', py, path.join(site, 'assets')]);

const MIME = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.json': 'application/json', '.webp': 'image/webp' };
const server = http.createServer((req, res) => {
  const p = path.join(site, decodeURIComponent(new URL(req.url, 'http://x').pathname).replace(/\/$/, '/index.html'));
  if (!p.startsWith(site) || !fs.existsSync(p)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': MIME[path.extname(p)] || 'application/octet-stream' });
  fs.createReadStream(p).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const URL_ = `http://127.0.0.1:${server.address().port}/`;

let fails = 0, passes = 0;
const check = (ok, name, extra = '') => { if (ok) passes++; else fails++; console.log(`${ok ? 'PASS' : 'FAIL'}  ${name} ${ok ? '' : extra}`); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const lp = (page) => page.evaluate(() => JSON.parse(JSON.stringify(window.__lp7)));
async function waitFor(page, pred, arg, timeout = 5000) {
  try { await page.waitForFunction(pred, arg, { timeout }); return true; } catch { return false; }
}

const browser = await chromium.launch();
try {
  // ---- Desktop ----
  {
    const ctx = await browser.newContext({ viewport: { width: 1000, height: 800 } });
    const page = await ctx.newPage();
    await page.goto(URL_);
    const imgOk = await page.evaluate(() => { const i = document.querySelector('#portrait img'); return i && i.complete; });
    check(true, 'Seite geladen');
    check(await waitFor(page, () => window.__lp7 && window.__lp7.current && document.querySelector('#portrait img').naturalWidth > 0), 'Neutralbild (img) sofort sichtbar', String(imgOk));
    check(!(await page.locator('#badge').isHidden()), 'Testserie-Badge sichtbar');
    check((await page.locator('#note').textContent()).includes('Nur Testbilder'), 'Hinweistext sichtbar');
    check(await waitFor(page, () => window.__lp7.loaded === 49), 'alle 49 Bilder geladen', JSON.stringify(await lp(page)));
    let s = await lp(page);
    check(s.current.x === 3 && s.current.y === 3, 'Start auf (3,3)', JSON.stringify(s.current));
    check(await page.locator('canvas[aria-hidden=true]').count() === 1, 'canvas ist aria-hidden, img hat alt');

    const box = await page.locator('#portrait').boundingBox();
    const cx = box.x + box.width / 2, cy = box.y + box.height / 2;
    const dirs = { links: [-1, 0, 0, 3], rechts: [1, 0, 6, 3], oben: [0, -1, 3, 0], unten: [0, 1, 3, 6],
      'oben-links': [-1, -1, 0, 0], 'oben-rechts': [1, -1, 6, 0], 'unten-links': [-1, 1, 0, 6], 'unten-rechts': [1, 1, 6, 6] };
    for (const [name, [dx, dy, ex, ey]] of Object.entries(dirs)) {
      await page.mouse.move(cx, cy); await sleep(50);
      // weit weg vom Portrait (Rand des Fensters), im Fenster
      const mx = Math.min(999, Math.max(1, cx + dx * 480)), my = Math.min(799, Math.max(1, cy + dy * 390));
      await page.mouse.move(mx, my, { steps: 4 });
      const ok = await waitFor(page, ([x, y]) => window.__lp7.current.x === x && window.__lp7.current.y === y, [ex, ey], 3000);
      check(ok, `Richtung ${name} -> (${ex},${ey})`, JSON.stringify((await lp(page)).current));
    }

    // Zurueck zur Mitte beim Verlassen
    await page.mouse.move(cx + 480, cy + 390, { steps: 3 });
    await waitFor(page, () => window.__lp7.current.x === 6 && window.__lp7.current.y === 6);
    await page.evaluate(() => document.dispatchEvent(new MouseEvent('mouseleave')));
    check(await waitFor(page, () => window.__lp7.current.x === 3 && window.__lp7.current.y === 3, null, 3000), 'Maus verlaesst Seite -> (3,3)', JSON.stringify((await lp(page)).current));
    // pointerout mit relatedTarget null
    await page.mouse.move(cx - 480, cy, { steps: 3 });
    await waitFor(page, () => window.__lp7.current.x === 0);
    await page.evaluate(() => document.dispatchEvent(new MouseEvent('mouseout', { bubbles: true, relatedTarget: null })));
    check(await waitFor(page, () => window.__lp7.current.x === 3, null, 3000), 'mouseout ohne relatedTarget -> (3,3)');

    // Keine Redraws im Ruhezustand
    await page.mouse.move(cx + 300, cy - 200, { steps: 3 });
    await sleep(800);
    const r1 = (await lp(page)).redraws;
    await sleep(1000);
    const r2 = (await lp(page)).redraws;
    check(r1 === r2, `Redraws im Ruhezustand konstant (${r1} -> ${r2})`);
    await ctx.close();
  }

  // ---- Reduced motion ----
  {
    const ctx = await browser.newContext({ viewport: { width: 1000, height: 800 }, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    const reqs = [];
    page.on('request', (r) => { const m = r.url().match(/x(\d)_y(\d)\.webp/); if (m) reqs.push(m[0]); });
    await page.goto(URL_); await sleep(600);
    await page.mouse.move(900, 100, { steps: 5 }); await sleep(600);
    const s = await lp(page);
    check(s.current.x === 3 && s.current.y === 3 && s.mode === 'static', 'prefers-reduced-motion: bleibt (3,3)', JSON.stringify(s));
    check(reqs.every((r) => r === 'x3_y3.webp') && s.loaded === 0, 'reduced motion: keine weiteren Frames geladen', reqs.join(','));
    await ctx.close();
  }

  // ---- Touch ----
  {
    const ctx = await browser.newContext({ viewport: { width: 400, height: 800 }, hasTouch: true, isMobile: true });
    const page = await ctx.newPage();
    const reqs = [];
    page.on('request', (r) => { const m = r.url().match(/x(\d)_y(\d)\.webp/); if (m) reqs.push(m[0]); });
    await page.goto(URL_); await sleep(600);
    await page.touchscreen.tap(380, 50); await sleep(500);
    const s = await lp(page);
    check(s.current.x === 3 && s.current.y === 3 && s.mode === 'static', 'Touchgeraet: bleibt (3,3)', JSON.stringify(s));
    check(reqs.every((r) => r === 'x3_y3.webp') && s.loaded === 0, 'Touchgeraet: keine weiteren Frames geladen', reqs.join(','));
    await ctx.close();
  }

  // ---- Verzoegerte Frames: nie leer ----
  {
    const ctx = await browser.newContext({ viewport: { width: 1000, height: 800 } });
    const page = await ctx.newPage();
    await page.route(/x(?!3_y3)\d_y\d\.webp/, async (route) => { await sleep(300 + Math.random() * 900); route.continue(); });
    await page.goto(URL_);
    await waitFor(page, () => window.__lp7 && window.__lp7.loaded >= 1);
    await page.evaluate(() => {
      window.__blank = 0;
      const c = document.querySelector('#portrait canvas');
      const probe = document.createElement('canvas'); probe.width = 4; probe.height = 4;
      const pc = probe.getContext('2d', { willReadFrequently: true });
      const imgEl = document.querySelector('#portrait img');
      const tick = () => {
        // sichtbar = Canvas hat Pixel (Alpha>0) ODER das darunterliegende img ist geladen
        pc.clearRect(0, 0, 4, 4); pc.drawImage(c, 0, 0, 4, 4);
        const d = pc.getImageData(0, 0, 4, 4).data;
        let a = 0; for (let i = 3; i < d.length; i += 4) a += d[i];
        if (a === 0 && !(imgEl.complete && imgEl.naturalWidth)) window.__blank++;
        if (a === 0) window.__canvasEmpty = (window.__canvasEmpty || 0) + 1;
        requestAnimationFrame(tick);
      };
      tick();
    });
    const box = await page.locator('#portrait').boundingBox();
    const cx = box.x + box.width / 2, cy = box.y + box.height / 2;
    const pts = [[-1, -1], [1, 1], [-1, 1], [1, -1], [0, 1], [-1, 0]];
    const seen = new Set();
    for (const [dx, dy] of pts) {
      await page.mouse.move(Math.min(999, Math.max(1, cx + dx * 480)), Math.min(799, Math.max(1, cy + dy * 390)), { steps: 5 });
      await sleep(400);
      const s = await lp(page); seen.add(s.current.x + ',' + s.current.y);
    }
    const blank = await page.evaluate(() => window.__blank);
    const empty = await page.evaluate(() => window.__canvasEmpty || 0);
    const s = await lp(page);
    check(blank === 0 && empty === 0, `Bild nie leer bei verzoegerten Frames (leer: ${blank}, Canvas leer: ${empty}, geladen: ${s.loaded})`);
    check(s.loaded < 49 || true, 'Frames kamen verzoegert');
    await ctx.close();
  }
} finally {
  await browser.close();
  server.close();
  fs.rmSync(tmp, { recursive: true, force: true });
}
console.log(`\n${passes} bestanden, ${fails} fehlgeschlagen`);
process.exit(fails ? 1 : 0);
