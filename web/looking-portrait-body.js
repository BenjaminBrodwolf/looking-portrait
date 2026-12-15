/*!
 * looking-portrait-body.js: "body mode" for <looking-portrait>.
 *
 * The raster head (pre-rendered frames: face, lids, smile) becomes a living texture on a soft 3D relief of
 * the whole photo (<looking-portrait-3d>). So hat, long hair, shoulders and wall move a little with the head.
 * For exports made with "Blick im Browser" the frames have no gaze of their own: here only the iris slides
 * inside the eye opening, always the same piece of the photo, so the eyes never flicker or change size.
 *
 * <looking-portrait> loads this file by itself when its attribute body is above 0 and the export has a
 * body model (manifest.json "body"). Needs looking-portrait-3d.js in the same folder (loaded from here) and WebGL.
 * Without WebGL, or if a file is missing, the plain raster head stays: nothing breaks.
 *
 * Attributes on <looking-portrait>, read live:
 *   body        strength of the body motion, 0 = off, 1 = clear, up to 1.5
 *   gaze        how strongly the iris follows the pointer, 0 … 3 (default 2)
 *   gaze-limit  how far the iris may slide toward the eye corner, 0.2 … 1.2 (default 0.7): it stops softly before
 */
(() => {
  if (window.LookingPortraitBody) return;
  const HERE = document.currentScript && document.currentScript.src;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  let need = null;
  const need3d = () => need || (need = customElements.get("looking-portrait-3d") ? Promise.resolve() : new Promise((ok, no) => {
    if (!HERE) return no(new Error("looking-portrait-3d.js is missing"));
    const s = document.createElement("script"); s.src = new URL("looking-portrait-3d.js", HERE).href;
    s.onload = () => ok(); s.onerror = () => no(new Error("could not load looking-portrait-3d.js")); document.head.append(s);
  }));
  const BLANK = "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==";
  // body = 1: head turn of the relief in degrees and how much the background slides. Small on purpose: the
  // raster head does the real turn, the relief only carries the rest of the picture along.
  const YAW = 10, PITCH = 6, PARALLAX = 0.5, DEPTH = 0.35;

  function attach(r) {
    const src = r.opt("body-src");
    if (r._body) {
      if (r._body.src === src && !r._body.dead) { r._body.start(); return r._body; }
      r._body.destroy();
    }
    const B = (r._body = { src, dead: false, start() {}, destroy() { this.dead = true; this.el && this.el.remove(); } });
    run(r, B).catch((err) => { console.warn("<looking-portrait> body mode is off:", err); B.destroy(); });
    return B;
  }

  async function run(r, B) {
    await need3d();
    const base = new URL(B.src, document.baseURI);
    const meta = await (await fetch(base)).json();
    if (B.dead) return;
    // files sit next to body.json; a version mark on its address (?v=…) goes along, so a new render is never mixed with old pictures
    const at = (f) => { const u = new URL(f, base); if (u.protocol !== "data:" && !u.search && base.search) u.search = base.search; return u.href; };
    for (const k of ["person", "background", "maps"]) meta[k] = at(meta[k]);
    if (meta.eye_tex) meta.eye_tex = { ...meta.eye_tex, file: at(meta.eye_tex.file) };
    meta.poster = BLANK;
    const num = (k, def) => { const v = parseFloat(r.opt(k)); return Number.isFinite(v) ? v : def; };
    const d = (B.el = document.createElement("looking-portrait-3d"));
    d.setAttribute("eyes", "0"); d.setAttribute("ease", "1"); d.setAttribute("depth", DEPTH); d.setAttribute("aria-hidden", "true");
    d.style.cssText = "position:absolute;inset:0;width:100%;height:100%;aspect-ratio:auto;pointer-events:none;background:none;opacity:0;transition:opacity .25s";
    const hy = (d.hy = { aim: { x: 0, y: 0 }, gx: 0, gy: 0, on: 0, dx: 0, dy: 0, shut: 0 });
    let strength = -1;
    const setStrength = () => {
      const s = Math.max(0, Math.min(1.5, num("body", 0)));
      if (s === strength) return s;
      strength = s;
      d.setAttribute("yaw", YAW * s); d.setAttribute("pitch", PITCH * s); d.setAttribute("parallax", Math.min(1, PARALLAX * s));
      return s;
    };
    setStrength();
    d.data = meta;
    r.shadowRoot.append(d);
    await new Promise((ok, no) => { d.addEventListener("lp3d-ready", ok, { once: true }); d.addEventListener("lp3d-error", (e) => no(new Error(e.detail)), { once: true }); });
    if (B.dead) return;
    const L = d.layers[d.meta.rest || 0], gl = d.gl, W = L.img.person.naturalWidth, H = L.img.person.naturalHeight;
    // where the raster picture sits in the photo (shares 0 … 1): x y w h. It can reach past the photo: use the part inside.
    const p = (r.opt("body-patch") || "0 0 1 1").trim().split(/[\s,]+/).map(Number);
    const FX = p[0] * W, FY = p[1] * H, FW = p[2] * W, FH = p[3] * H;
    const X = Math.max(0, Math.round(FX)), Y = Math.max(0, Math.round(FY));
    const pw = Math.min(W, Math.round(FX + FW)) - X, ph = Math.min(H, Math.round(FY + FH)) - Y;
    const from = () => { const cw = r.canvas.width, ch = r.canvas.height; return [(X - FX) / FW * cw, (Y - FY) / FH * ch, pw / FW * cw, ph / FH * ch]; };
    if (r.setDetailWidth) r.setDetailWidth(Math.round(FW));  // a detail picture: the raster draws in the size it has in this photo
    const mk = () => { const c = document.createElement("canvas"); c.width = pw; c.height = ph; return c; };
    // the person picture of that area: its colour shows in the soft border, its alpha says who is "person"
    // (the generator made that alpha wide enough for every head position)
    const person = mk(); person.getContext("2d").drawImage(L.img.person, X, Y, pw, ph, 0, 0, pw, ph);
    // soft border of the raster picture, so no edge shows where it ends
    const feather = mk(), fc = feather.getContext("2d"), e = Math.max(2, Math.round(0.03 * pw));
    fc.fillStyle = "#000"; fc.fillRect(0, 0, pw, ph); fc.globalCompositeOperation = "destination-in";
    for (const [x0, y0, x1, y1] of [[0, 0, e, 0], [pw, 0, pw - e, 0], [0, 0, 0, e], [0, ph, 0, ph - e]]) {
      const g = fc.createLinearGradient(x0, y0, x1, y1); g.addColorStop(0, "transparent"); g.addColorStop(1, "#000"); fc.fillStyle = g; fc.fillRect(0, 0, pw, ph);
    }
    const tmp = mk(), tc = tmp.getContext("2d"), out = mk(), oc = out.getContext("2d");
    /** The raster's picture of now, cut to the person and faded into the photo at its border -> person texture of the relief. */
    const paint = () => {
      tc.globalCompositeOperation = "copy"; tc.drawImage(r.canvas, ...from(), 0, 0, pw, ph);
      tc.globalCompositeOperation = "destination-in"; tc.drawImage(feather, 0, 0); tc.drawImage(person, 0, 0);
      oc.globalCompositeOperation = "copy"; oc.drawImage(person, 0, 0);
      oc.globalCompositeOperation = "destination-out"; oc.drawImage(feather, 0, 0);
      oc.globalCompositeOperation = "lighter"; oc.drawImage(tmp, 0, 0);
      gl.bindTexture(gl.TEXTURE_2D, L.tPerson); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texSubImage2D(gl.TEXTURE_2D, 0, X, Y, gl.RGBA, gl.UNSIGNED_BYTE, out);
    };

    // ---- eyes in the browser: the raster frames are made WITHOUT gaze (clean photo eyes); only the iris slides here ----
    let eyeStep = null;
    if (r.opt("body-gaze") === "1" && L.img.eyes && L.m.eyes && L.m.eye_tex) {
      const asp = L.m.height / L.m.width, ir = (L.m.eyes[0].r + L.m.eyes[1].r) / 2;
      // 1. mask picture: blue = how far down a pixel lies between the lids (0 top … 1 bottom), for the blink
      { const im = L.img.eyes, c = document.createElement("canvas"); c.width = im.naturalWidth; c.height = im.naturalHeight;
        const cx = c.getContext("2d", { willReadFrequently: true }); cx.drawImage(im, 0, 0); const id = cx.getImageData(0, 0, c.width, c.height), px = id.data, w3 = Math.round(c.width / 3);
        const runs = []; let run = null;
        for (let x = 2 * w3; x < c.width; x++) {
          let top = -1, bot = -1;
          for (let y = 0; y < c.height; y++) if (px[(y * c.width + x) * 4] > 100) { if (top < 0) top = y; bot = y; }
          if (top >= 0) { if (!run) runs.push(run = { x0: x, x1: x, gs: 0, gn: 0 }); run.x1 = x; for (let y = 0; y < c.height; y++) { const g = px[(y * c.width + x) * 4 + 1]; if (g > 128) { run.gs += x; run.gn++; } } } else run = null;
          for (let y = 0; y < c.height; y++) px[(y * c.width + x) * 4 + 2] = top < 0 ? 0 : Math.max(0, Math.min(255, Math.round(255 * (y - top + 0.5) / (bot - top + 1))));
        }
        cx.putImageData(id, 0, 0); gl.bindTexture(gl.TEXTURE_2D, L.tEyes); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, c);
        // how far the iris may slide before it goes under the eye corner (photo widths), the tighter eye counts
        const u = L.m.eye_tex.box[2] / w3; let fn = 1, fp = 1;
        for (const q of runs) if (q.gn && q.x1 - q.x0 > 4) { const gc = q.gs / q.gn; fn = Math.min(fn, (gc - q.x0) * u - ir); fp = Math.min(fp, (q.x1 - gc) * u - ir); }
        B.free = [Math.max(0, fn === 1 ? ir : fn), Math.max(0, fp === 1 ? ir : fp)]; }
      const e0 = L.m.eyes[0], e1 = L.m.eyes[1], tilt = Math.atan2((e1.y - e0.y) * L.m.height, (e1.x - e0.x) * L.m.width), ct = Math.cos(tilt), st = Math.sin(tilt);
      // 2. where the eyes are in every raster frame (the generator's lid outlines): the eye box follows the head
      const n = r.n, lids = (r.opt("lids") || "").trim().split(/[\s,]+/).map(Number), fw = r.img.naturalWidth / n, fh = r.img.naturalHeight / n;
      let shift = () => [0, 0];
      if (lids.length === 40 * n * n) {
        const C = [];
        for (let f = 0; f < n * n; f++) { let sx = 0, sy = 0; for (let e = 0; e < 2; e++) { const b = f * 40 + e * 20; sx += (lids[b] + lids[b + 1]) / 2; let y = 0; for (let k = 0; k < 9; k++) y += (lids[b + 2 + k] + lids[b + 11 + k]) / 2; sy += y / 9; } C.push([sx / 2, sy / 2]); }
        const mid = C[(n * n - 1) / 2], h = (n - 1) / 2;
        // smooth surface over the grid (least squares, 1 c r c² cr r²): no jitter from the face finder
        const B = (c, rr) => [1, c, rr, c * c, c * rr, rr * rr], fit = (k) => {
          const A = Array.from({ length: 6 }, () => new Float64Array(7));
          for (let f = 0; f < n * n; f++) { const b = B((f % n - h) / h, (Math.floor(f / n) - h) / h), v = C[f][k] - mid[k]; for (let i = 0; i < 6; i++) { for (let j = 0; j < 6; j++) A[i][j] += b[i] * b[j]; A[i][6] += b[i] * v; } }
          for (let i = 0; i < 6; i++) { let m = i; for (let q = i + 1; q < 6; q++) if (Math.abs(A[q][i]) > Math.abs(A[m][i])) m = q; [A[i], A[m]] = [A[m], A[i]];
            for (let q = 0; q < 6; q++) if (q !== i) { const t = A[q][i] / A[i][i]; for (let j = i; j < 7; j++) A[q][j] -= t * A[i][j]; } }
          const co = A.map((row, i) => row[6] / row[i]); return (c, rr) => { const b = B(c, rr); let v = 0; for (let i = 0; i < 6; i++) v += co[i] * b[i]; return v - co[0]; };
        };
        const fx = fit(0), fy = fit(1);
        shift = (gx, gy) => [fx(gx, gy) / fw * p[2], fy(gx, gy) / fh * p[3]];
      }
      // 3. gaze: a quick soft spring to where the pointer is; the head (raster) follows slower, so the eyes lead
      const E = { x: 0, y: 0, vx: 0, vy: 0 }; let last = 0, old = "";
      const eased = (t) => t * t * (3 - 2 * t), blinkAt = (t, ms) => { const c = ms * 0.32, hh = ms * 0.18, o = ms - c - hh; return t < 0 || t >= ms ? 0 : t < c ? eased(t / c) : t < c + hh ? 1 : 1 - eased((t - c - hh) / o); };
      eyeStep = (now) => {
        const dt = last ? Math.min(0.05, (now - last) / 1000) : 1 / 60; last = now;
        const T = r.target, w = 11;   // 11: quick, but no darting (16 made the eyes jump on fast pointer moves)
        for (let k = 0, hstep = dt / 4; k < 4; k++) { E.vx += (w * w * (T.x - E.x) - 2 * w * E.vx) * hstep; E.x += E.vx * hstep; E.vy += (w * w * (T.y - E.y) - 2 * w * E.vy) * hstep; E.y += E.vy * hstep; }
        const lim = (v) => Math.max(-1, Math.min(1, v)), cur = r.cur;
        const gx = lim((E.x - cur.x) * 1.0 + cur.x * 0.55), gy = lim((E.y - cur.y) * 1.0 + cur.y * 0.55);
        // strength (eyes) and limit (eye-limit, 0 … 1): the iris never slides away under the eye corner, it stops softly
        const amt = reduced.matches ? 0 : Math.max(0, num("gaze", 2)), kl = Math.max(0, Math.min(1.5, num("gaze-limit", 0.7)));
        const soft = (v, m) => m > 1e-6 ? m * Math.tanh(v / m) : 0;
        const ax = gx * ir * 0.85 * amt, ay = gy * ir * 0.35 * amt;
        const lx = ax < 0 ? -soft(-ax, kl * (B.free[0] + 0.3 * ir)) : soft(ax, kl * (B.free[1] + 0.3 * ir)), ly = Math.sign(ay) * soft(Math.abs(ay), kl * 0.3 * ir);
        const sx = lx * ct - ly * st, sy = (lx * st + ly * ct) / asp;   // slide along the line of the two eyes (tilted heads)
        const d0 = Number.isFinite(r.drawn.x) ? shift(r.drawn.x, r.drawn.y) : [0, 0];
        const ms = parseFloat(r.opt("blink-ms")) || 280;
        const shut = blinkAt(now - r.blinkT0, ms), lidsLive = !!(r.view && r.view.hasLids);
        // old exports blink with an eye strip, not with live lids: there the photo eye shows while the lids are shut
        // a wink closes one eye in the raster frames: the sliding iris would lie on that lid, so it fades out with the wink
        const wink = r.face === "zwinkern" ? Math.max(0, Math.min(1, r.smileA || 0)) : 0;
        const on = Math.min(1, Math.hypot(sx, sy * asp) / (ir * 0.04)) * (lidsLive ? 1 : 1 - shut) * (1 - eased(Math.min(1, wink * 2.5)));
        Object.assign(hy, { gx: sx, gy: sy, on, dx: d0[0], dy: d0[1], shut: lidsLive ? shut : 0 });
        const sg = [sx.toFixed(6), sy.toFixed(6), d0[0].toFixed(6), d0[1].toFixed(6), shut.toFixed(3), wink.toFixed(3)].join();
        if (sg !== old) { old = sg; return true; }
        return false;
      };
      }

    // The raster says when it has drawn a new picture (head moved, blink, smile): then the relief gets it at once,
    // in the same frame. Between its pictures only the eyes may move here (they run ahead of the head).
    let seq = 0, done = -1, raf = 0, shown = false, last = -1;
    const proto = Object.getPrototypeOf(r);
    r.draw = function (...a) { const v = proto.draw.apply(this, a); seq++; if (!B.dead) frame(a[2]); return v; };
    const frame = (now) => {
      const s = setStrength();
      if (s <= 0 || gl.isContextLost()) { if (shown) { shown = false; d.style.opacity = 0; done = -1; } return; }
      if (!Number.isFinite(r.drawn.x)) return;
      now = now || performance.now();
      let change = eyeStep ? eyeStep(now) : false;
      if (seq !== done || s !== last) {
        done = seq; last = s; change = true; paint();
        hy.aim.x = r.drawn.x; hy.aim.y = -r.drawn.y;   // the relief turns exactly with the raster head
      }
      if (change) {
        if (d.raf) { cancelAnimationFrame(d.raf); d.raf = 0; }
        d.dirty = true; d.tick(now);
        if (!shown) { shown = true; d.style.opacity = 1; }
      }
    };
    const step = (now) => {
      raf = 0;
      if (B.dead || !r.isConnected) return;   // start() runs it again when the portrait is back in the page
      raf = requestAnimationFrame(step);
      if (r.visible) frame(now);
    };
    B.start = () => { if (!raf && !B.dead) raf = requestAnimationFrame(step); };
    B.destroy = () => { B.dead = true; cancelAnimationFrame(raf); delete r.draw; d.remove(); };
    B.start();
  }

  window.LookingPortraitBody = { attach };
  // portraits that were ready before this file arrived
  for (const r of document.querySelectorAll("looking-portrait")) if (r.bodyCheck) r.bodyCheck();
})();
