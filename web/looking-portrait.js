/*!
 * <looking-portrait> — a portrait that looks at the mouse.
 * https://github.com/BenjaminBrodwolf/looking-portrait  ·  MIT License
 *
 * Square portrait (head only):
 *   <looking-portrait src="ben.webp" grid="7" eye-x="0.5" eye-y="0.42" alt="Portrait of Ben"></looking-portrait>
 *
 * Full photo (hero): the photo stays sharp, only the head area is animated.
 *   <looking-portrait poster="hero.webp" src="hero-head.webp" grid="7" ratio="1920/1280"
 *                     patch="0.47 0.05 0.41 0.62" eye-x="0.67" eye-y="0.31"></looking-portrait>
 *
 *   <script src="looking-portrait.js" defer></script>
 *
 * Or let it read everything from the export's manifest.json (attributes still win):
 *   <looking-portrait manifest="/portraits/hero/manifest.json"></looking-portrait>
 *
 * Attributes (picture):
 *   manifest  manifest.json of an export: fills all attributes below that are not set  optional
 *   src      sprite sheet made by the generator (grid x grid frames)               required
 *   grid     frames per row/column                                                   default 7
 *   alt      text for screen readers                                                 default ""
 *   eye-x    eye position inside the element, 0 = left, 1 = right                    default 0.5
 *   eye-y    eye position inside the element, 0 = top, 1 = bottom                    default 0.42
 *   poster   full photo behind the sprite (hero mode)                                optional
 *   ratio    width/height of the element, e.g. "1920/1280"                           default 1/1
 *   patch    "x y w h" of the sprite inside the element, shares 0…1                  default "0 0 1 1"
 *   blink    eye-strip sprite for blinking, transparent outside the eyes            optional
 *   blink-box "x y w h" where the eye strip goes inside one frame, in frame pixels   with blink
 *   smile    smile sprite                                                            optional
 *
 * Attributes (feel; the editor in web/editor.html sets these live):
 *   ease     follow speed, 0.02 = slow … 1 = instant                                 default 0.05
 *   damping  1 = stops softly, < 1 = swings a little past, > 1 = sluggish             default 1
 *   smooth   calms a shaky mouse before the head follows, 0 = off … 0.95             default 0.6
 *   reach    how far the mouse must go for the full turn (share of the screen)      default 0.6
 *   range    share of the rendered turn that is used, 0.2 … 1                        default 0.85
 *   idle     seconds without mouse movement, then back to the middle (or look-at)    default 4
 *   breathe  a very small, slow movement of the head while nothing else happens,       default 0
 *            so the face does not freeze: 0 = off … 1 = clear
 *   look-at  CSS selector: where to look when the mouse is idle or away              optional
 *   flow     motion sprite (made by the generator): with it, every in-between pose  optional
 *            is computed live in WebGL by moving the 4 nearest frames along their
 *            optical flow, so the head turns smoothly with no steps and no ghosts
 *   flow-max largest motion stored in the flow sprite, in frame pixels             with flow
 *   morph    how frames change: "flow" (default when a flow sprite is set),
 *            "fade" = short cross-fade when the frame changes (default without flow)
 *            (no double eyes), "mix" = always blend 4 frames (smoother, but ghost
 *            eyes between frames), "snap" = hard switch
 *   fade-ms  length of the cross-fade                                                default 220
 *   blink-every "min max" seconds between blinks, "0" = no blinking                  default "3.5 8"
 *   blink-ms whole blink: close, hold, open (soft)                                   default 280
 *   blink-double share of blinks that come twice, 0 … 1                              default 0.1
 *   smile-on when to smile: "hover" (a data-look-here element is hovered or focused),
 *            "near" (mouse close to the face), "always", "never"                     default hover
 *   smile-max how strong the smile is shown, 0 … 1                                   default 1
 *   smile-in / smile-out  milliseconds to start / stop smiling                       default 450 / 640
 *   lids     eye outlines of the middle frame (made by the generator): the lids close live,
 *            sharp, by moving the real lid skin down. Needs WebGL ("flow")             optional
 *   smile-flow / smile-flow-max  motion from each frame to its smile frame: the smile grows
 *            smoothly instead of fading in (no double mouth)                          optional
 *   blink    eye-strip sprite for blinking, transparent outside the eyes (old exports) optional
 *   blink-box "x y w h" where the eye strip goes inside one frame, in frame pixels   with blink
 *   smile    smile sprite (when it shows: smile-on)                                   optional
 *
 * Any element with the attribute data-look-here (e.g. a button) pulls the gaze of
 * every portrait while it is hovered or focused.
 */
(() => {
  if (customElements.get("looking-portrait")) return;

  // calm defaults; every value can be changed per portrait with an attribute or in manifest.json ("player")
  const DEFAULTS = {
    ease: 0.05, damping: 1, smooth: 0.6, reach: 0.6, range: 0.85, idle: 4, breathe: 0, morph: "fade", "fade-ms": 220,
    "blink-every": "3.5 8", "blink-ms": 280, "blink-double": 0.1,
    "smile-on": "hover", "smile-max": 1, "smile-in": 450, "smile-out": 640,
  };
  const eased = (t) => t * t * (3 - 2 * t);
  /** How shut the eyes are, 0…1, at time t after the blink started. A blink of `ms` total:
   *  lids close in 32 %, stay shut 18 %, open in 50 % (opening is slower, like real eyes). */
  const blinkAt = (t, ms) => {
    const c = ms * 0.32, h = ms * 0.18, o = ms - c - h;
    return t < 0 || t >= ms ? 0 : t < c ? eased(t / c) : t < c + h ? 1 : 1 - eased((t - c - h) / o);
  };
  const all = new Set();

  /**
   * Catmull-Rom taps along one grid axis for the position c + f (0 <= f <= 1): 4 frame indices and
   * their weights. Past the grid ends the curve goes on straight (f(-1) = 2 f(0) - f(1)).
   * Exact at grid points, and the speed is continuous across grid lines (no velocity kinks).
   */
  function splineTaps(c, f, n) {
    const f2 = f * f, f3 = f2 * f;
    const w = [(-f3 + 2 * f2 - f) / 2, (3 * f3 - 5 * f2 + 2) / 2, (-3 * f3 + 4 * f2 + f) / 2, (f3 - f2) / 2];
    const s = Math.max(0, Math.min(n - 4, c - 1)), k = [s, s + 1, s + 2, s + 3], kw = [0, 0, 0, 0];
    const add = (i, v) => { kw[Math.min(3, Math.max(0, i - s))] += v; };
    for (let t = 0; t < 4; t++) {
      const i = c - 1 + t;
      if (i < 0) { add(0, 2 * w[t]); add(1, -w[t]); }
      else if (i > n - 1) { add(n - 1, 2 * w[t]); add(n - 2, -w[t]); }
      else add(i, w[t]);
    }
    return [k, kw];
  }

  // one shared pointer for all portraits on the page
  const pointer = { x: 0, y: 0, t: -Infinity, inside: false };
  const setPointer = (e) => { pointer.x = e.clientX; pointer.y = e.clientY; pointer.t = performance.now(); pointer.inside = true; wake(); };
  addEventListener("pointermove", setPointer, { passive: true });
  addEventListener("pointerdown", setPointer, { passive: true });
  // the mouse left the window (pointerleave on document does not fire in all browsers)
  document.addEventListener("mouseout", (e) => { if (!e.relatedTarget) { pointer.inside = false; wake(); } });
  addEventListener("blur", () => { pointer.inside = false; wake(); });

  // an element with data-look-here pulls every gaze while hovered or focused
  let lookHere = null;
  const findHere = (el) => (el && el.closest ? el.closest("[data-look-here]") : null);
  document.addEventListener("pointerover", (e) => { lookHere = findHere(e.target); wake(); }, { passive: true });
  document.addEventListener("focusin", (e) => { const h = findHere(e.target); if (h) { lookHere = h; wake(); } });
  document.addEventListener("focusout", (e) => { if (findHere(e.target) === lookHere) { lookHere = null; wake(); } });

  // element rects are cached; scrolling or resizing marks them stale
  let layoutStamp = 0;
  const stale = () => { layoutStamp++; wake(); };
  addEventListener("scroll", stale, { passive: true, capture: true });
  addEventListener("resize", stale, { passive: true });

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const smooth = (v) => { v = Math.min(1, Math.max(0, (v - 0.42) / 0.16)); return v * v * (3 - 2 * v); };
  const clamp = (v) => Math.max(-1, Math.min(1, v));
  const num = (el, name, def) => { const v = parseFloat(el.opt(name)); return Number.isFinite(v) ? v : (def ?? DEFAULTS[name]); };
  const center = (el) => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; };

  /**
   * Where the head should point, from the eyes to a point on the screen.
   * The head is treated as if it sits a little behind the screen, so the turn follows
   * the real direction to the pointer: diagonal moves stay diagonal, far moves ease off
   * instead of hitting a hard stop on one axis.
   * Returns x, y in -1…1 (grid space: +x = viewer's right, +y = down).
   */
  function gaze(dx, dy, reachPx) {
    const depth = reachPx * 0.75;
    const full = reachPx / Math.hypot(reachPx, depth); // value at the full turn
    const len = Math.hypot(dx, dy, depth);
    return { x: clamp(dx / len / full), y: clamp(dy / len / full) };
  }

  // one animation loop for all portraits
  let raf = 0, idleMs = DEFAULTS.idle * 1000;
  function wake() { if (!raf) raf = requestAnimationFrame(loop); }
  function loop(now) {
    raf = 0;
    let busy = false;
    for (const p of all) busy = p.step(now) || busy;
    if (busy || (pointer.inside && now - pointer.t < idleMs + 3000)) wake();
  }

  /**
   * Live in-between frames. Each frame k has a flow field G_k: the point r of the middle
   * frame is found at r + G_k(r) in frame k. For a pose between 4 frames (weights w_k), a
   * screen point p belongs to the middle-frame point r with p = r + sum(w_k G_k(r)) (solved
   * by a few fixed-point steps), and frame k is read at p + G_k(r) - sum(w_j G_j(r)).
   * At a grid point this is exactly that frame; in between, the frames are moved onto each
   * other before they are mixed, so there are no double eyes and no jumps.
   */
  class FlowView {
    constructor(canvas, img, flowImg, n, flowMax, cw, ch) {
      const gl = canvas.getContext("webgl", { premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
      if (!gl) throw new Error("WebGL not available");
      if (!(flowMax > 0)) throw new Error("flow-max missing");
      this.gl = gl; this.n = n;
      canvas.width = cw; canvas.height = ch;
      gl.viewport(0, 0, cw, ch);
      const vs = `attribute vec2 a; varying vec2 p;
        void main(){ p = vec2(a.x * .5 + .5, .5 - a.y * .5); gl_Position = vec4(a, 0., 1.); }`;
      const fs = `precision highp float;
        varying vec2 p;
        uniform sampler2D uImg, uFlow, uSmile, uBlink, uSFlow;
        uniform float n, fx, fy, smileA, shut, lidShut, hasSF;
        uniform vec2 c0, fScale, uHalf, sScale;
        uniform sampler2D uLids;
        uniform vec4 box, kx, ky, wx, wy;
        vec2 cellUV(vec2 cell, vec2 q){ return (cell + clamp(q, uHalf, 1. - uHalf)) / n; }
        vec2 G(vec2 cell, vec2 r){ return (texture2D(uFlow, cellUV(cell, r)).xy * 255. - 128.) / 127. * fScale; }
        // smile frame of a cell at x = its normal frame at x + S(x)
        vec2 S(vec2 cell, vec2 q){ return (texture2D(uSFlow, cellUV(cell, q)).xy * 255. - 128.) / 127. * sScale; }
        // Eye outlines of every frame (texture: 40 values per frame, 16-bit, frame pixels × 16).
        float LV(float ci, float j){ vec4 t = texture2D(uLids, vec2((j + .5) / 40., (ci + .5) / (n * n))); return (t.r * 65280. + t.g * 255.) / 16.; }
        // Blink: the upper lid skin is stretched down over the eye (and the lower lid comes up a little).
        // Each frame closes its own lids, with real photo pixels, so they stay as sharp as the frame.
        vec2 lid(vec2 cell, vec2 q){
          float ci = cell.y * n + cell.x;
          vec2 px = q / (2. * uHalf);
          for (int e = 0; e < 2; e++) {
            float b = float(e) * 20., x0 = LV(ci, b), x1 = LV(ci, b + 1.), ew = x1 - x0, ext = .25 * ew;
            if (ew < 1. || px.x < x0 - ext || px.x > x1 + ext) continue;
            float u = clamp((px.x - x0) / ew, 0., 1.) * 8., k = min(floor(u), 7.), f = u - k;
            float yu = mix(LV(ci, b + 2. + k), LV(ci, b + 3. + k), f);
            float yl = mix(LV(ci, b + 11. + k), LV(ci, b + 12. + k), f) + .03 * ew;  // just below the lower lid line
            float w = clamp(1. - max(x0 - px.x, px.x - x1) / ext, 0., 1.);
            float t = lidShut * w * w * (3. - 2. * w);
            float yc = yu + t * .8 * (yl - yu), yd = yl - t * .2 * (yl - yu), yt = yu - .45 * ew, yb = yl + .2 * ew;
            if (px.y >= yt && px.y <= yc) px.y = yt + (px.y - yt) * (yu - yt) / max(yc - yt, 1e-3);
            else if (px.y >= yd && px.y <= yb) px.y = yb - (yb - px.y) * (yb - yl) / max(yb - yd, 1e-3);
            return px * 2. * uHalf;
          }
          return q;
        }
        // Motion of the pose: Catmull-Rom over the 4x4 nearest frames, so the speed does not jump at grid lines.
        vec2 M(vec2 r){
          vec2 m = vec2(0.);
          for (int j = 0; j < 4; j++) for (int i = 0; i < 4; i++) {
            float w = wx[i] * wy[j];
            if (w != 0.) m += w * G(vec2(kx[i], ky[j]), r);
          }
          return m;
        }
        // Catmull-Rom (bicubic) read in 9 bilinear taps: frames stay as sharp between grid points as on them.
        vec3 cr(sampler2D t, vec2 cell, vec2 q){
          vec2 s = 1. / (2. * uHalf), x = q * s, t1 = floor(x - .5) + .5, f = x - t1;
          vec2 w0 = f * (-.5 + f * (1. - .5 * f)), w1 = 1. + f * f * (-2.5 + 1.5 * f);
          vec2 w2 = f * (.5 + f * (2. - 1.5 * f)), w3 = f * f * (-.5 + .5 * f);
          vec2 w12 = w1 + w2, t0 = (t1 - 1.) / s, t3 = (t1 + 2.) / s, t12 = (t1 + w2 / w12) / s;
          vec3 c = vec3(0.);
          c += (texture2D(t, cellUV(cell, vec2(t0.x, t0.y))).rgb * w0.x + texture2D(t, cellUV(cell, vec2(t12.x, t0.y))).rgb * w12.x + texture2D(t, cellUV(cell, vec2(t3.x, t0.y))).rgb * w3.x) * w0.y;
          c += (texture2D(t, cellUV(cell, vec2(t0.x, t12.y))).rgb * w0.x + texture2D(t, cellUV(cell, vec2(t12.x, t12.y))).rgb * w12.x + texture2D(t, cellUV(cell, vec2(t3.x, t12.y))).rgb * w3.x) * w12.y;
          c += (texture2D(t, cellUV(cell, vec2(t0.x, t3.y))).rgb * w0.x + texture2D(t, cellUV(cell, vec2(t12.x, t3.y))).rgb * w12.x + texture2D(t, cellUV(cell, vec2(t3.x, t3.y))).rgb * w3.x) * w3.y;
          return c;
        }
        vec4 look(vec2 cell, vec2 q){
          if (lidShut > 0.004) q = lid(cell, q);
          vec2 uv = cellUV(cell, q);
          vec3 c;
          if (smileA > 0.004 && hasSF > .5) {
            // the mouth moves into the smile: both frames are bent to the same in-between shape first
            vec2 b = S(cell, q);
            c = mix(cr(uImg, cell, q + smileA * b), cr(uSmile, cell, q - (1. - smileA) * b), smileA);
          } else {
            c = cr(uImg, cell, q);
            if (smileA > 0.004) c = mix(c, cr(uSmile, cell, q), smileA);
          }
          if (shut > 0.004) {
            vec2 b = (q - box.xy) / box.zw;
            if (b.x > 0. && b.y > 0. && b.x < 1. && b.y < 1.) {
              vec4 e = texture2D(uBlink, (cell + b) / n);
              c = mix(c, e.rgb, e.a * shut);
            }
          }
          return vec4(c, 1.);
        }
        void main(){
          vec2 A = c0, B = c0 + vec2(1., 0.), C = c0 + vec2(0., 1.), D = c0 + vec2(1., 1.);
          float wa = (1. - fx) * (1. - fy), wb = fx * (1. - fy), wc = (1. - fx) * fy, wd = fx * fy;
          // find the middle-frame point r shown at p (4 frames are enough for this), then place it
          // with the smooth 4x4 motion; the small difference is a sub-pixel shift, so 16 taps run once
          vec2 r = p, ga, gb, gc, gd;
          for (int i = 0; i < 5; i++) {
            ga = G(A, r); gb = G(B, r); gc = G(C, r); gd = G(D, r);
            r = p - (wa * ga + wb * gb + wc * gc + wd * gd);
          }
          ga = G(A, r); gb = G(B, r); gc = G(C, r); gd = G(D, r);
          vec2 m = M(r);
          vec4 col = vec4(0.);
          if (wa > 0.) col += wa * look(A, p + ga - m);
          if (wb > 0.) col += wb * look(B, p + gb - m);
          if (wc > 0.) col += wc * look(C, p + gc - m);
          if (wd > 0.) col += wd * look(D, p + gd - m);
          gl_FragColor = col;
        }`;
      const sh = (type, src) => {
        const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o);
        if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o));
        return o;
      };
      const pr = this.prog = gl.createProgram();
      gl.attachShader(pr, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(pr);
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pr));
      gl.useProgram(pr);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(pr, "a");
      gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      this.u = {};
      for (const k of ["uImg", "uFlow", "uSmile", "uBlink", "uSFlow", "n", "fx", "fy", "smileA", "shut", "lidShut", "hasSF", "c0", "fScale", "sScale", "uHalf", "box", "kx", "ky", "wx", "wy", "uLids"])
        this.u[k] = gl.getUniformLocation(pr, k);
      this.max = gl.getParameter(gl.MAX_TEXTURE_SIZE);
      this.tex = {};
      this.setLayer("img", img, 0, "uImg");
      this.setLayer("flow", flowImg, 1, "uFlow", true);
      this.setLayer("smile", null, 2, "uSmile");
      this.setLayer("blink", null, 3, "uBlink");
      this.setLayer("smile-flow", null, 4, "uSFlow");
      this.setLayer("lids", null, 5, "uLids");
      gl.uniform1f(this.u.n, n);
      gl.uniform2f(this.u.fScale, flowMax / cw, flowMax / ch);
      gl.uniform2f(this.u.uHalf, 0.5 / cw, 0.5 / ch);
      this.cw = cw; this.ch = ch;
    }

    /** Upload an image as a texture. Too big for this GPU: scaled down first. Flow is never filtered between cells. */
    setLayer(kind, img, unit, uname, nearest) {
      const gl = this.gl;
      const slots = { img: [0, "uImg"], flow: [1, "uFlow"], smile: [2, "uSmile"], blink: [3, "uBlink"], "smile-flow": [4, "uSFlow"], lids: [5, "uLids"] };
      [unit, uname] = slots[kind];
      let src = img || new ImageData(1, 1);
      if (img && img.data) src = img;  // raw pixels (eye outlines)
      else if (img && (img.naturalWidth > this.max || img.naturalHeight > this.max)) {
        const f = this.max / Math.max(img.naturalWidth, img.naturalHeight);
        const c = document.createElement("canvas");
        c.width = Math.floor(img.naturalWidth * f); c.height = Math.floor(img.naturalHeight * f);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        src = c;
      }
      const t = this.tex[kind] || (this.tex[kind] = gl.createTexture());
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
      const f = kind === "lids" ? gl.NEAREST : gl.LINEAR;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, f);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, f);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.uniform1i(this.u[uname], unit);
      if (kind === "smile") this.hasSmile = !!img;
      if (kind === "blink") this.hasBlink = !!img;
      if (kind === "smile-flow") gl.uniform1f(this.u.hasSF, img ? 1 : 0);
    }

    /** Smile motion strength (smile-flow-max) and eye outlines (lids: 40 numbers per frame, frame pixels). */
    setShape(smileFlowMax, lids) {
      this.gl.uniform2f(this.u.sScale, smileFlowMax / this.cw, smileFlowMax / this.ch);
      const cells = this.n * this.n;
      this.hasLids = !!(lids && lids.length === 40 * cells && lids.every(Number.isFinite));
      if (!this.hasLids) return;
      const px = new Uint8ClampedArray(40 * cells * 4);
      lids.forEach((v, i) => { const q = Math.max(0, Math.min(65535, Math.round(v * 16))); px[i * 4] = q >> 8; px[i * 4 + 1] = q & 255; px[i * 4 + 3] = 255; });
      this.setLayer("lids", new ImageData(px, 40, cells));
    }

    /** x, y: position in the grid (0 … n-1, fractions allowed). box: blink strip [x y w h] in frame pixels. */
    draw(x, y, smileA, shut, box) {
      const gl = this.gl, max = this.n - 1;
      const c = Math.max(0, Math.min(max - 1, Math.floor(x))), r = Math.max(0, Math.min(max - 1, Math.floor(y)));
      gl.uniform2f(this.u.c0, c, r);
      const fx = Math.max(0, Math.min(1, x - c)), fy = Math.max(0, Math.min(1, y - r));
      gl.uniform1f(this.u.fx, fx);
      gl.uniform1f(this.u.fy, fy);
      const [kx, wx] = splineTaps(c, fx, this.n), [ky, wy] = splineTaps(r, fy, this.n);
      gl.uniform4fv(this.u.kx, kx); gl.uniform4fv(this.u.wx, wx);
      gl.uniform4fv(this.u.ky, ky); gl.uniform4fv(this.u.wy, wy);
      gl.uniform1f(this.u.smileA, this.hasSmile ? smileA : 0);
      gl.uniform1f(this.u.lidShut, this.hasLids ? shut : 0);
      gl.uniform1f(this.u.shut, !this.hasLids && this.hasBlink && box && smileA < 0.01 ? shut : 0);
      if (box) gl.uniform4f(this.u.box, box[0] / this.cw, box[1] / this.ch, box[2] / this.cw, box[3] / this.ch);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    }

    dispose() {
      const gl = this.gl;
      for (const t of Object.values(this.tex)) gl.deleteTexture(t);
      gl.deleteProgram(this.prog);
    }
  }

  class LookingPortrait extends HTMLElement {
    static observedAttributes = ["manifest", "src", "grid", "alt", "poster", "ratio", "patch", "blink", "smile", "flow", "smile-flow", "lids", "morph", "blink-every", "breathe"];

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        :host{display:block;position:relative;aspect-ratio:var(--lp-ratio,1/1);overflow:hidden;
              background-repeat:no-repeat;background-size:100% 100%}
        canvas{position:absolute;display:block;opacity:0;transition:opacity .25s;
               left:var(--lp-x,0%);top:var(--lp-y,0%);width:var(--lp-w,100%);height:var(--lp-h,100%);
               -webkit-mask-image:var(--lp-mask,none);mask-image:var(--lp-mask,none);
               -webkit-mask-composite:source-in;mask-composite:intersect}
        :host([data-ready]) canvas{opacity:1}
      </style><canvas role="img"></canvas><canvas aria-hidden="true" style="display:none"></canvas>`;
      [this.canvas, this.glCanvas] = root.querySelectorAll("canvas");
      this.ctx = this.canvas.getContext("2d");
      this.off = document.createElement("canvas");
      this.octx = this.off.getContext("2d");
      this.conf = {};         // values from manifest.json (attributes win)
      this.cur = { x: 0, y: 0 };
      this.vel = { x: 0, y: 0 };
      this.aim = { x: 0, y: 0 };    // calmed target (smooth)
      this.target = { x: 0, y: 0 };
      this.drawn = { x: NaN, y: NaN };
      this.visible = false;
      this.near = false;
      this.rect = null;
      this.rectStamp = -1;
      this.cell = null;       // frame shown now [row, col]
      this.prevCell = null;   // frame we fade from
      this.fadeT0 = -Infinity;
      this.smileA = 0;        // 0 = neutral … 1 = full smile
      this.blinkT0 = -Infinity;
      this.lastT = 0;
      this.extra = {};        // loaded extra sprites: blink, smile
    }

    connectedCallback() {
      all.add(this);
      // visible: animate. near (one screen ahead): start loading the sprite.
      this.io = new IntersectionObserver((entries) => {
        for (const e of entries) this.visible = e.isIntersecting;
        this.rectStamp = -1;
        if (this.visible) wake();
      });
      this.io.observe(this);
      this.nearIo = new IntersectionObserver(([e]) => {
        if (e.isIntersecting) { this.near = true; this.nearIo.disconnect(); this.load(); }
      }, { rootMargin: "100% 0px" });
      this.nearIo.observe(this);
      this.ro = new ResizeObserver(() => { this.rectStamp = -1; wake(); });
      this.ro.observe(this);
      if (this.hasAttribute("manifest")) this.loadManifest(); else this.layout();
    }

    /** An attribute, or else the value from manifest.json, or else null. */
    opt(name) {
      const v = this.getAttribute(name);
      return v !== null ? v : (this.conf[name] ?? null);
    }

    /** Reads manifest.json of an export and uses its values for every attribute that is not set. */
    async loadManifest() {
      const url = this.getAttribute("manifest");
      this.conf = {};
      if (!url) return;
      try {
        const base = new URL(url, document.baseURI);
        const m = await (await fetch(base)).json();
        if (this.getAttribute("manifest") !== url) return;
        const file = (f) => (f ? new URL(f, base).href : null);
        const c = { src: file(m.sprite), grid: m.grid, poster: file(m.poster), alt: m.alt };
        if (m.ratio) c.ratio = m.ratio.join("/");
        if (m.patch && m.poster) c.patch = m.patch.join(" ");
        if (m.eye) { c["eye-x"] = m.eye[0]; c["eye-y"] = m.eye[1]; }
        const ex = m.extras || {};
        if (ex.blink) { c.blink = file(ex.blink); c["blink-box"] = ex["blink-box"]; }
        if (ex.smile) c.smile = file(ex.smile);
        if (ex.flow) { c.flow = file(ex.flow); c["flow-max"] = ex["flow-max"]; }
        if (ex["smile-flow"]) { c["smile-flow"] = file(ex["smile-flow"]); c["smile-flow-max"] = ex["smile-flow-max"]; }
        if (ex.lids) c.lids = ex.lids;
        Object.assign(c, m.player || {});
        for (const k in c) if (c[k] === null || c[k] === undefined) delete c[k]; else c[k] = String(c[k]);
        this.conf = c;
        if (!this.hasAttribute("alt") && c.alt) this.canvas.setAttribute("aria-label", c.alt);
        this.layout(); this.loaded = null; this.load();
      } catch (err) { console.warn("<looking-portrait> could not read", url, err); }
    }

    disconnectedCallback() {
      all.delete(this); this.io?.disconnect(); this.nearIo?.disconnect(); this.ro?.disconnect();
      clearTimeout(this.blinkTimer);
    }

    attributeChangedCallback(name) {
      if (name === "alt") this.canvas.setAttribute("aria-label", this.opt("alt") || "");
      else if (name === "manifest") { if (this.isConnected) this.loadManifest(); }
      else if (name === "blink-every") { if (this.extra.blink || this.view?.hasLids) this.planBlink(); }
      else if (name === "ratio" || name === "patch" || name === "poster") this.layout();
      else if (name === "blink" || name === "smile" || name === "flow" || name === "smile-flow") { if (this.img) this.loadExtra(name); }
      else if (name === "lids") { if (this.view) this.shapeView(); this.planBlink(); }
      else if (name === "breathe") wake();
      else if (name === "morph") { if (this.extra.flow) this.startFlow(); this.drawn.x = NaN; wake(); }
      else if (this.isConnected) this.load();
    }

    layout() {
      const ratio = (this.opt("ratio") || "").trim();
      if (ratio) this.style.setProperty("--lp-ratio", ratio.replace(":", "/"));
      const p = (this.opt("patch") || "").trim().split(/[\s,]+/).map(Number);
      if (p.length === 4 && p.every(Number.isFinite)) {
        ["--lp-x", "--lp-y", "--lp-w", "--lp-h"].forEach((k, i) => this.style.setProperty(k, `${p[i] * 100}%`));
      }
      const poster = this.opt("poster");
      // Hero: the patch edges inside the photo fade softly into the poster. A hard edge
      // shows as a thin line (image compression and filtering mix in the next frame there).
      if (poster && p.length === 4 && p.every(Number.isFinite)) {
        const f = (inside) => (inside ? "transparent 0,#000 1.5%" : "#000 0"), g = (inside) => (inside ? "#000 98.5%,transparent 100%" : "#000 100%");
        const [x, y, w, h] = p, e = 0.002;
        this.style.setProperty("--lp-mask", `linear-gradient(to right,${f(x > e)},${g(x + w < 1 - e)}),` +
          `linear-gradient(to bottom,${f(y > e)},${g(y + h < 1 - e)})`);
      } else this.style.removeProperty("--lp-mask");
      if (poster) {
        this.style.backgroundImage = `url("${poster}")`;
        this.style.backgroundSize = "100% 100%";
        this.style.backgroundPosition = "";
      }
    }

    load() {
      const src = this.opt("src");
      if (!src || src === this.loaded || !this.near) return;
      this.loaded = src;
      this.removeAttribute("data-ready");
      const n = Math.max(2, Math.round(num(this, "grid", 7)));
      if (!this.opt("poster")) {
        // CSS fallback: show the center frame while the sprite loads
        const mid = (n - 1) / 2;
        this.style.backgroundImage = `url("${src}")`;
        this.style.backgroundSize = `${n * 100}% ${n * 100}%`;
        this.style.backgroundPosition = `${(mid / (n - 1)) * 100}% ${(mid / (n - 1)) * 100}%`;
      }
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        if (this.loaded !== src) return;
        this.img = img; this.n = n;
        this.cw = Math.floor(img.naturalWidth / n);
        this.ch = Math.floor(img.naturalHeight / n);
        this.canvas.width = this.off.width = this.cw;
        this.canvas.height = this.off.height = this.ch;
        this.drawn.x = NaN; this.cell = null;
        this.draw(this.cur.x, this.cur.y, performance.now());
        this.setAttribute("data-ready", "");
        this.loadExtra("flow"); this.loadExtra("blink"); this.loadExtra("smile"); this.loadExtra("smile-flow");
        wake();
      };
      img.onerror = () => console.warn("<looking-portrait> could not load", src);
      img.src = src;
    }

    /** Extra sprites (blink strip, smile frames) load after the main sprite, with low priority. */
    loadExtra(kind) {
      const src = this.opt(kind);
      delete this.extra[kind];
      if (kind === "blink") clearTimeout(this.blinkTimer);
      if (kind === "flow") this.stopFlow();
      if (!src) return;
      const img = new Image();
      img.decoding = "async";
      if ("fetchPriority" in img) img.fetchPriority = "low";
      img.onload = () => {
        if (this.opt(kind) !== src) return;
        this.extra[kind] = img;
        if (kind === "flow") this.startFlow();
        else if (this.view) this.view.setLayer(kind, img);
        this.drawn.x = NaN; wake();
        if (kind === "blink") this.planBlink();
      };
      img.onerror = () => console.warn("<looking-portrait> could not load", src);
      img.src = src;
    }

    /** Next blink after a random wait (blink-every "min max" seconds); sometimes two close together, like people do. */
    planBlink(soon) {
      clearTimeout(this.blinkTimer);
      if (reduced.matches) return;
      let [lo, hi] = String(this.opt("blink-every") ?? DEFAULTS["blink-every"]).trim().split(/[\s,]+/).map(Number);
      if (!Number.isFinite(lo) || lo <= 0) return; // "0" = no blinking
      if (!Number.isFinite(hi) || hi < lo) hi = lo;
      const wait = soon ? 180 + num(this, "blink-ms") : (lo + Math.random() * (hi - lo)) * 1000;
      this.blinkTimer = setTimeout(() => {
        if (this.visible && !document.hidden) this.blinkNow();
        this.planBlink(!soon && Math.random() < num(this, "blink-double"));
      }, wait);
    }

    /** Blink once, now. */
    blinkNow() { this.blinkT0 = performance.now(); wake(); }

    frame(ctx, r, c) {
      const { cw, ch } = this;
      ctx.drawImage(this.img, c * cw, r * ch, cw, ch, 0, 0, cw, ch);
    }

    /** One frame with its extras: smile laid over the face, blink strip over the eyes. */
    cellTo(ctx, [r, c], shut) {
      ctx.globalAlpha = 1;
      this.frame(ctx, r, c);
      const smile = this.extra.smile;
      if (smile && this.smileA > 0.01) {
        const { cw, ch } = this;
        ctx.globalAlpha = this.smileA;
        ctx.drawImage(smile, c * cw, r * ch, cw, ch, 0, 0, cw, ch);
        ctx.globalAlpha = 1;
      }
      const blink = this.extra.blink;
      if (blink && shut > 0.01 && this.smileA < 0.01) {
        const [x, y, w, h] = (this.opt("blink-box") || "").trim().split(/[\s,]+/).map(Number);
        // the strip may be stored smaller than it is drawn
        const sw = blink.naturalWidth / this.n, sh = blink.naturalHeight / this.n;
        if ([x, y, w, h].every(Number.isFinite)) {
          ctx.globalAlpha = shut;
          ctx.drawImage(blink, c * sw, r * sh, sw, sh, x, y, w, h);
          ctx.globalAlpha = 1;
        }
      }
    }

    /** The way frames change: "flow" if a flow sprite is there, else "fade" (or the morph attribute). */
    mode() { return this.opt("morph") || (this.extra.flow ? "flow" : DEFAULTS.morph); }

    /** Switch to live in-between frames (WebGL). Falls back to the 2D canvas if WebGL is missing. */
    startFlow() {
      this.stopFlow();
      if (this.mode() !== "flow" || !this.extra.flow || !this.img) return;
      try {
        this.view = new FlowView(this.glCanvas, this.img, this.extra.flow, this.n,
                                 num(this, "flow-max", 0), this.cw, this.ch);
      } catch (e) {
        console.warn("<looking-portrait> no WebGL, using cross-fade", e);
        this.view = null;
        return;
      }
      for (const k of ["smile", "blink", "smile-flow"]) if (this.extra[k]) this.view.setLayer(k, this.extra[k]);
      this.shapeView();
      if (this.view.hasLids) this.planBlink();
      this.glCanvas.style.display = "";
      this.canvas.style.display = "none";
      this.glCanvas.setAttribute("role", "img");
      this.glCanvas.setAttribute("aria-label", this.opt("alt") || "");
      this.canvas.removeAttribute("role");
    }

    shapeView() {
      const lids = (this.opt("lids") || "").trim().split(/[\s,]+/).map(Number);
      this.view.setShape(num(this, "smile-flow-max", 0), lids);
    }

    stopFlow() {
      if (!this.view) return;
      this.view.dispose();
      this.view = null;
      this.glCanvas.style.display = "none";
      this.canvas.style.display = "";
      this.canvas.setAttribute("role", "img");
    }

    draw(gx, gy, now) {
      const n = this.n, max = n - 1;
      const x = (gx + 1) / 2 * max, y = (gy + 1) / 2 * max;
      if (this.view) {
        this.drawn.x = gx; this.drawn.y = gy;
        const box = (this.opt("blink-box") || "").trim().split(/[\s,]+/).map(Number);
        return this.view.draw(x, y, this.smileA, blinkAt(now - this.blinkT0, num(this, "blink-ms")),
                              box.length === 4 && box.every(Number.isFinite) ? box : null);
      }
      let mode = this.mode();
      if (mode === "flow") mode = "fade"; // no WebGL or flow sprite not loaded yet
      const { ctx, octx } = this;
      this.drawn.x = gx; this.drawn.y = gy;
      if (mode === "mix") return this.mix(x, y);
      // show the nearest frame; when it changes, fade over from the last one (short, so no double eyes stay)
      // A frame changes only when the head is clearly past the middle between two frames,
      // so a head that rests near the middle does not flip back and forth.
      if (!this.cell) this.cell = [Math.round(y), Math.round(x)];
      const keep = (v, c) => (Math.abs(v - c) < 0.62 ? c : Math.round(v));
      const cell = [keep(y, this.cell[0]), keep(x, this.cell[1])];
      if (cell[0] !== this.cell[0] || cell[1] !== this.cell[1]) {
        this.prevCell = this.cell; this.cell = cell;
        this.fadeT0 = mode === "snap" || reduced.matches ? -Infinity : now;
      }
      const shut = blinkAt(now - this.blinkT0, num(this, "blink-ms"));
      const t = (now - this.fadeT0) / Math.max(1, num(this, "fade-ms"));
      if (t >= 1 || !this.prevCell) return this.cellTo(ctx, this.cell, shut);
      this.cellTo(ctx, this.prevCell, false);
      this.cellTo(octx, this.cell, false);
      ctx.globalAlpha = t * t * (3 - 2 * t);
      ctx.drawImage(this.off, 0, 0);
      ctx.globalAlpha = 1;
    }

    /** The old way: blend the 4 nearest frames. Smooth, but shows double eyes between frames. */
    mix(x, y) {
      const max = this.n - 1;
      const c0 = Math.min(max - 1, Math.floor(x)), r0 = Math.min(max - 1, Math.floor(y));
      const fx = smooth(x - c0), fy = smooth(y - r0);
      const { ctx, octx } = this;
      ctx.globalAlpha = 1; this.frame(ctx, r0, c0);
      if (fx > 0) { ctx.globalAlpha = fx; this.frame(ctx, r0, c0 + 1); }
      if (fy > 0) {
        octx.globalAlpha = 1; this.frame(octx, r0 + 1, c0);
        if (fx > 0) { octx.globalAlpha = fx; this.frame(octx, r0 + 1, c0 + 1); }
        ctx.globalAlpha = fy; ctx.drawImage(this.off, 0, 0);
      }
      ctx.globalAlpha = 1;
    }

    eyes() {
      if (this.rectStamp !== layoutStamp || !this.rect) { this.rect = this.getBoundingClientRect(); this.rectStamp = layoutStamp; }
      const r = this.rect;
      return { x: r.left + r.width * num(this, "eye-x", 0.5), y: r.top + r.height * num(this, "eye-y", 0.42) };
    }

    /** One animation step. Returns true while the head is still moving. */
    step(now) {
      if (!this.img || !this.visible) return false;
      const dt = Math.min(100, now - (this.lastT || now)); this.lastT = now;
      const f = dt / (1000 / 60); // frames at 60 fps, so the feel is the same on 120 Hz screens
      idleMs = Math.max(idleMs, num(this, "idle") * 1000);
      const idle = !pointer.inside || now - pointer.t > num(this, "idle") * 1000;
      const sel = this.opt("look-at");
      const spot = lookHere || (idle && sel ? document.querySelector(sel) : null);
      const reachPx = Math.max(innerWidth, innerHeight) * num(this, "reach");
      const range = Math.min(1, Math.max(0.05, num(this, "range")));
      let goal = null;
      if (spot) {
        const e = this.eyes(), c = center(spot);
        goal = gaze(c.x - e.x, c.y - e.y, reachPx);
      } else if (idle) {
        const k = Math.pow(0.96, f);
        this.target.x *= k; this.target.y *= k;
      } else {
        const e = this.eyes();
        goal = gaze(pointer.x - e.x, pointer.y - e.y, reachPx);
      }
      if (goal) this.target = { x: goal.x * range, y: goal.y * range };

      const ease = Math.min(1, Math.max(0.01, num(this, "ease")));
      const snap = reduced.matches || ease >= 0.99;
      const t = this.target, a = this.aim, cur = this.cur, v = this.vel;
      if (snap) {
        a.x = cur.x = t.x; a.y = cur.y = t.y; v.x = v.y = 0;
      } else {
        // 1) smooth: a calm copy of the target, so a shaky hand does not shake the head
        const sm = Math.min(0.95, Math.max(0, num(this, "smooth")));
        const ka = 1 - Math.pow(sm * 0.9, f);
        a.x += (t.x - a.x) * ka; a.y += (t.y - a.y) * ka;
        // 2) a soft spring pulls the head to it: ease = stiffness, damping = how much it swings
        const w = -Math.log(1 - Math.min(0.95, ease)) * 60, z = Math.max(0.2, num(this, "damping"));
        const steps = Math.max(1, Math.ceil(dt / 8)), h = dt / 1000 / steps;
        for (let i = 0; i < steps; i++) {
          v.x += (w * w * (a.x - cur.x) - 2 * z * w * v.x) * h; cur.x += v.x * h;
          v.y += (w * w * (a.y - cur.y) - 2 * z * w * v.y) * h; cur.y += v.y * h;
        }
        cur.x = clamp(cur.x); cur.y = clamp(cur.y);
      }

      // breathe: two slow waves with different lengths, so the path never looks like a loop.
      // It is added to the shown pose only, and fades out while the head is turning.
      const br = reduced.matches ? 0 : Math.min(1, Math.max(0, num(this, "breathe")));
      let show = cur;
      if (br > 0) {
        const calm = 1 - Math.min(1, Math.hypot(v.x, v.y) / 0.6);
        this.calm = (this.calm ?? 0) + (calm - (this.calm ?? 0)) * Math.min(1, dt / 600);
        const s = now / 1000, amp = 0.05 * br * this.calm;
        show = { x: clamp(cur.x + amp * Math.sin(s * 2 * Math.PI / 6.1)),
                 y: clamp(cur.y + amp * 0.7 * Math.sin(s * 2 * Math.PI / 4.3 + 1.3)) };
      }

      // smile: on hover of a data-look-here element (default), near the face, always or never
      const on = this.opt("smile-on") || DEFAULTS["smile-on"];
      let want = false;
      if (on === "always") want = true;
      else if (on === "hover") want = !!lookHere;
      else if (on === "near" && pointer.inside && !idle) {
        const e = this.eyes(); want = Math.hypot(pointer.x - e.x, pointer.y - e.y) < this.rect.width * 0.25;
      }
      const smileGoal = this.extra.smile && want ? Math.min(1, Math.max(0, num(this, "smile-max"))) : 0;
      const smileOld = this.smileA;
      if (reduced.matches) this.smileA = smileGoal;
      else if (smileGoal > this.smileA) this.smileA = Math.min(smileGoal, this.smileA + dt / Math.max(1, num(this, "smile-in")));
      else this.smileA = Math.max(smileGoal, this.smileA - dt / Math.max(1, num(this, "smile-out")));

      const blinkMs = num(this, "blink-ms");
      const blinking = now - this.blinkT0 < blinkMs + 40;
      const fading = now - this.fadeT0 < num(this, "fade-ms") + 20;
      const moved = !(Math.abs(show.x - this.drawn.x) < 5e-4 && Math.abs(show.y - this.drawn.y) < 5e-4);
      const anim = fading || blinking || this.smileA !== smileOld || this.blinkDrawn !== blinking;
      if (moved || anim) this.draw(show.x, show.y, now);
      this.blinkDrawn = now - this.blinkT0 < blinkMs;
      const settling = Math.hypot(t.x - cur.x, t.y - cur.y) > 1e-3 || Math.hypot(v.x, v.y) > 1e-3;
      return moved || anim || settling || br > 0 || (idle && !spot && Math.hypot(t.x, t.y) > 1e-3);
    }
  }

  customElements.define("looking-portrait", LookingPortrait);
})();
