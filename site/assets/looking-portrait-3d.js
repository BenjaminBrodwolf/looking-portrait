/*!
 * <looking-portrait-3d> – the 3D variant. One photo, made into a 3D model; the head turns to the pointer.
 *
 *   <script src="looking-portrait-3d.js" defer></script>
 *   <looking-portrait-3d manifest="hero3d/head3d.json" alt="Porträt"></looking-portrait-3d>
 *
 * The files come from `python generate3d.py foto.jpg` (lookingportrait/head3d.py).
 * No library needed (plain WebGL). The texture is the real photo, so it looks like the photo.
 *
 * Attributes (all optional, defaults come from head3d.json → "player"):
 *   yaw       biggest turn left/right in degrees                      default 20
 *   pitch     biggest turn up/down in degrees                         default 12
 *   ease      follow speed, 0.02 = slow … 1 = instant                  default 0.06
 *   depth     how deep the model is, 1 = measured, 0 = flat           default 1
 *   parallax  how much shoulders move with the head, 0 … 1            default 0.25
 *   light     light changes a little when the head turns, 0 = off     default 0.5
 *   camera    the background slides a little against the head, 0 = off default 1
 *   perspective  camera nearer: the nose grows when it turns to you    default 1.6 (1 = far away)
 *   eyes      the eyes look to the pointer first, the head follows, 0 = off  default 1
 *   mode      "follow" = head looks at the pointer (default)
 *             "orbit"  = drag to turn the whole model like an object
 *   look-at   CSS selector: with no pointer move for `idle` seconds, look at this element
 *   idle      seconds                                                  default 4
 *
 * Motion is a critically damped spring: no jumps, no overshoot. With "prefers-reduced-motion" it stays still.
 */
(() => {
  if (customElements.get("looking-portrait-3d")) return;

  const DEF = { yaw: 20, pitch: 12, ease: 0.06, depth: 1, parallax: 0.25, light: 0.5, camera: 1, perspective: 1.6, eyes: 1, idle: 4 };
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const pointer = { x: null, y: null, t: 0 };
  const all = new Set();
  const onPointer = (e) => {
    pointer.x = e.clientX; pointer.y = e.clientY; pointer.t = performance.now();
    for (const el of all) el.wake();
  };
  addEventListener("pointermove", onPointer, { passive: true });
  addEventListener("pointerdown", onPointer, { passive: true });
  addEventListener("scroll", () => { for (const el of all) el.wake(); }, { passive: true });

  const VS = `
    attribute vec2 aUV; attribute vec4 aDWN;   // depth, turn weight, normal x, normal y
    uniform vec2 uRot;      // yaw, pitch in radians
    uniform vec3 uPivot; uniform vec2 uShift; uniform float uAspect, uCam, uRange, uNose, uRigid, uLight;
    varying vec2 vUV; varying float vShade;
    vec3 turn(vec3 q, vec2 a) {
      float cp = cos(a.y), sp = sin(a.y), cy = cos(a.x), sy = sin(a.x);
      q = vec3(q.x, q.y * cp + q.z * sp, -q.y * sp + q.z * cp);
      return vec3(q.x * cy + q.z * sy, q.y, -q.x * sy + q.z * cy);
    }
    void main() {
      float z = (aDWN.x - uNose) * uRange;
      float s = (uCam - z) / uCam;                       // so the rest pose is exactly the photo
      vec3 p = vec3((aUV.x - 0.5) * s, (0.5 - aUV.y) * uAspect * s, z);
      vec2 a = uRot * mix(aDWN.y, 1.0, uRigid);
      p = uPivot + turn(p - uPivot, a);
      float k = uCam / (uCam - p.z);
      gl_Position = vec4(p.x * k * 2.0 + uShift.x * aDWN.y, p.y * k * 2.0 / uAspect + uShift.y * aDWN.y, -p.z * 0.9, 1.0);
      vUV = aUV;
      // light from the front and a bit above: only the CHANGE against the photo is added
      vec3 n = normalize(vec3(aDWN.zw, 1.0)), L = normalize(vec3(0.25, 0.45, 1.0));
      vShade = 1.0 + uLight * (dot(turn(n, a), L) - dot(n, L));
    }`;
  const FS = `
    precision mediump float;
    uniform sampler2D uTex, uEyes; varying vec2 vUV; varying float vShade;
    uniform vec4 uEyeBox;           // where the small eye picture sits in the photo: x, y, width, height (0…1)
    uniform vec2 uGaze;             // how far the iris is moved, in photo units
    uniform float uEyeOn;           // 0 = eyes as in the photo
    uniform float uShut;            // body mode: how far the raster's lids are closed, 0 … 1
    vec4 part(float i, vec2 t) { return texture2D(uEyes, vec2((i + clamp(t.x, 0.004, 0.996)) / 3.0, clamp(t.y, 0.0, 1.0))); }
    void main() {
      vec4 c = texture2D(uTex, vUV);
      if (c.a < 0.02) discard;
      vec2 t = (vUV - uEyeBox.xy) / uEyeBox.zw;
      if (uEyeOn > 0.0 && t.x > 0.0 && t.x < 1.0 && t.y > 0.0 && t.y < 1.0) {
        // Only inside the eye opening (cut along the lids, the lids never move):
        // the white of the eye without iris, and on it the round iris, moved.
        vec4 mk = part(2.0, t); float open = mk.r;
        // body mode (looking-portrait-body.js): the raster frames close the lids in the texture (upper lid down 80 %,
        // lower lid up 20 % of the opening); mk.b = how far down a pixel lies between the lids.
        // The eyeball shows only in the strip that is still open.
        if (uShut > 0.0) open *= smoothstep(0.8 * uShut - 0.04, 0.8 * uShut + 0.04, mk.b) * (1.0 - smoothstep(1.0 - 0.2 * uShut - 0.04, 1.0 - 0.2 * uShut + 0.04, mk.b));
        vec2 ts = t - uGaze / uEyeBox.zw;
        vec3 ball = mix(part(0.0, t).rgb, part(1.0, ts).rgb, part(2.0, ts).g);
        c.rgb = mix(c.rgb, ball, open * uEyeOn);
      }
      gl_FragColor = vec4(c.rgb * vShade * c.a, c.a);
    }`;
  const BVS = `attribute vec2 aUV; varying vec2 vUV; void main(){ vUV = aUV; gl_Position = vec4(aUV.x*2.0-1.0, 1.0-aUV.y*2.0, 0.999, 1.0); }`;
  const BFS = `precision mediump float; uniform sampler2D uTex; uniform float uDim, uAlpha; uniform vec2 uOff; varying vec2 vUV;
    void main(){
      vec2 uv = uAlpha < 0.0 ? vec2(vUV.x, 1.0 - vUV.y) : vUV;
      // the wall slides most in the middle and not at all at the photo border (no empty edge)
      uv -= uOff * 16.0 * uv.x * (1.0 - uv.x) * uv.y * (1.0 - uv.y);
      gl_FragColor = vec4(texture2D(uTex, uv).rgb * uDim, abs(uAlpha)); }`;

  const loadImg = (url) => new Promise((ok, no) => {
    const im = new Image(); im.crossOrigin = "anonymous"; im.decoding = "async";
    im.onload = () => ok(im); im.onerror = () => no(new Error("Bild fehlt: " + url)); im.src = url;
  });

  function program(gl, vs, fs) {
    const p = gl.createProgram();
    for (const [type, src] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
      const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    return p;
  }

  /** Mesh from the small maps image: R = depth, G = turn weight, B = coarse person mask. */
  function buildMesh(maps, meta, parallax) {
    const cv = document.createElement("canvas");
    const MAX = 250;                                    // grid cells on the long side (≤ 65k points)
    const f = Math.min(1, MAX / Math.max(maps.width, maps.height));
    const gw = Math.max(2, Math.round(maps.width * f)), gh = Math.max(2, Math.round(maps.height * f));
    cv.width = gw; cv.height = gh;
    const cx = cv.getContext("2d", { willReadFrequently: true });
    cx.drawImage(maps, 0, 0, gw, gh);
    const px = cx.getImageData(0, 0, gw, gh).data;
    const n = gw * gh, v = new Float32Array(n * 6);
    const asp = meta.height / meta.width, range = meta.depth_range;
    const D = (x, y) => px[(Math.min(gh - 1, Math.max(0, y)) * gw + Math.min(gw - 1, Math.max(0, x))) * 4] / 255;
    for (let y = 0; y < gh; y++) for (let x = 0; x < gw; x++) {
      const i = y * gw + x, o = i * 6, u = x / (gw - 1), w = y / (gh - 1);
      // pin the photo border: there the person is cut off and must not move away from the edge
      const edge = Math.min(u, 1 - u, w * 1.0, (1 - w)) / 0.07;
      const pin = Math.min(1, Math.max(0, edge)); const fade = pin * pin * (3 - 2 * pin);
      const tw = px[i * 4 + 1] / 255;
      v[o] = u; v[o + 1] = w; v[o + 2] = px[i * 4] / 255;
      v[o + 3] = (parallax + (1 - parallax) * tw) * fade;
      // surface normal from the depth slope (2 cells wide = calm)
      v[o + 4] = -(D(x + 2, y) - D(x - 2, y)) * range / (4 / (gw - 1));
      v[o + 5] = (D(x, y + 2) - D(x, y - 2)) * range / (4 * asp / (gh - 1));
    }
    const idx = [];
    const P = (x, y) => px[(y * gw + x) * 4 + 2];
    for (let y = 0; y < gh - 1; y++) for (let x = 0; x < gw - 1; x++) {
      if (!(P(x, y) || P(x + 1, y) || P(x, y + 1) || P(x + 1, y + 1))) continue;   // no person here
      const a = y * gw + x, b = a + 1, c = a + gw, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
    return { v, idx: new Uint16Array(idx) };
  }

  class LookingPortrait3D extends HTMLElement {
    static observedAttributes = ["manifest", "yaw", "pitch", "ease", "depth", "parallax", "light", "camera", "perspective", "eyes", "mode", "alt"];

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        :host{display:block;position:relative;aspect-ratio:var(--lp-ratio,3/2);overflow:hidden;
              background:center/100% 100% no-repeat;touch-action:pan-y}
        :host([mode=orbit]){cursor:grab;touch-action:none}
        :host([mode=orbit]:active){cursor:grabbing}
        canvas{position:absolute;inset:0;width:100%;height:100%;display:block;opacity:0;transition:opacity .3s}
        :host([data-ready]) canvas{opacity:1}
      </style><canvas role="img"></canvas>`;
      this.canvas = root.querySelector("canvas");
      this.rot = { x: 0, y: 0, vx: 0, vy: 0 };   // current turn, −1 … 1 of the biggest turn
      this.eye = { x: 0, y: 0, vx: 0, vy: 0 };   // where the eyes look: same scale, but much quicker than the head
      this.goal = { x: 0, y: 0 };
      this.raf = 0; this.visible = true; this.last = 0; this.dirty = true;
      this.frames = 0;
    }

    num(k) {
      const a = this.getAttribute(k);
      const v = a === null || a === "" ? NaN : parseFloat(a);
      return Number.isFinite(v) ? v : (this.meta?.player?.[k] ?? DEF[k]);
    }

    connectedCallback() {
      all.add(this);
      this.io = new IntersectionObserver(([e]) => { this.visible = e.isIntersecting; if (this.visible) this.wake(); }, { rootMargin: "100px" });
      this.io.observe(this);
      this.ro = new ResizeObserver(() => { this.dirty = true; this.wake(); });
      this.ro.observe(this);
      this.addEventListener("pointerdown", this.onDown = (e) => {
        if (this.getAttribute("mode") !== "orbit") return;
        this.drag = { x: e.clientX, y: e.clientY, gx: this.goal.x, gy: this.goal.y };
        this.setPointerCapture(e.pointerId);
      });
      this.addEventListener("pointermove", this.onMove = (e) => {
        if (!this.drag) return;
        const r = this.getBoundingClientRect();
        this.goal.x = Math.max(-1, Math.min(1, this.drag.gx + (e.clientX - this.drag.x) / (r.width * 0.35)));
        this.goal.y = Math.max(-1, Math.min(1, this.drag.gy - (e.clientY - this.drag.y) / (r.height * 0.35)));
        this.wake();
      });
      const up = () => { this.drag = null; };
      this.addEventListener("pointerup", up); this.addEventListener("pointercancel", up);
      if (this.hasAttribute("manifest") || this._data) this.load();
    }

    disconnectedCallback() {
      all.delete(this); this.io?.disconnect(); this.ro?.disconnect(); cancelAnimationFrame(this.raf); this.raf = 0;
      this.gl?.getExtension("WEBGL_lose_context")?.loseContext(); this.gl = null;
    }

    attributeChangedCallback(name, old, val) {
      if (old === val || !this.isConnected) return;
      if (name === "manifest") this.load();
      else if (name === "alt") this.canvas.setAttribute("aria-label", val || "");
      else {
        if (name === "parallax" && this.meta) this.upload();
        if (name === "mode") { this.goal.x = this.goal.y = 0; }
        this.dirty = true; this.wake();
      }
    }

    /** Without a manifest file: el.data = {…head3d.json…}, the image entries may be data: URLs (single-file page). */
    set data(meta) { this._data = meta; if (this.isConnected) this.load(); }
    get data() { return this.meta; }

    async load() {
      const url = new URL(this._data ? "" : this.getAttribute("manifest"), document.baseURI);
      const token = (this.token = {});
      try {
        const meta = this._data || await (await fetch(url)).json();
        if (token !== this.token) return;
        const at = (f) => new URL(f, url).href;
        this.style.setProperty("--lp-ratio", `${meta.width}/${meta.height}`);
        this.style.backgroundImage = `url("${at(meta.poster)}")`;
        this.canvas.setAttribute("aria-label", this.getAttribute("alt") || meta.alt || "");
        // one model, or several "key" models at known head angles (made from AI video frames)
        const metas = (meta.keys || [meta]).map((k) => ({ ...k, width: meta.width, height: meta.height }));
        const imgs = await Promise.all(metas.map((k) => Promise.all([loadImg(at(k.person)), loadImg(at(k.background)), loadImg(at(k.maps)),
          k.eye_tex ? loadImg(at(k.eye_tex.file)).catch(() => null) : null])));
        if (token !== this.token) return;
        this.meta = meta;
        this.layers = metas.map((m, i) => ({ m, img: { person: imgs[i][0], bg: imgs[i][1], maps: imgs[i][2], eyes: imgs[i][3] } }));
        this.setup();
        this.setAttribute("data-ready", "");
        this.dispatchEvent(new CustomEvent("lp3d-ready", { detail: meta }));
        this.dirty = true; this.wake();
      } catch (err) {
        console.warn("looking-portrait-3d:", err);   // the poster (plain photo) stays visible
        this.dispatchEvent(new CustomEvent("lp3d-error", { detail: String(err) }));
      }
    }

    setup() {
      const gl = (this.gl = this.gl || this.canvas.getContext("webgl", { antialias: true, alpha: false, premultipliedAlpha: true }));
      if (!gl) throw new Error("WebGL fehlt");
      this.prog = program(gl, VS, FS); this.bprog = program(gl, BVS, BFS);
      const tex = (im, alpha) => {
        const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        gl.texImage2D(gl.TEXTURE_2D, 0, alpha ? gl.RGBA : gl.RGB, alpha ? gl.RGBA : gl.RGB, gl.UNSIGNED_BYTE, im);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
        return t;
      };
      for (const L of this.layers) {
        L.tPerson = tex(L.img.person, true); L.tBg = tex(L.img.bg, false);
        L.tEyes = L.img.eyes ? tex(L.img.eyes, false) : null;
        L.vbo = gl.createBuffer(); L.ibo = gl.createBuffer();
      }
      this.quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
      this.fbo = null;
      this.upload();
    }

    upload() {
      const gl = this.gl; if (!gl) return;
      for (const L of this.layers) {
        const m = buildMesh(L.img.maps, L.m, Math.max(0, Math.min(1, this.num("parallax"))));
        gl.bindBuffer(gl.ARRAY_BUFFER, L.vbo); gl.bufferData(gl.ARRAY_BUFFER, m.v, gl.STATIC_DRAW);
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, L.ibo); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.idx, gl.STATIC_DRAW);
        L.count = m.idx.length;
      }
    }

    wake() { if (!this.raf && this.gl && this.visible) { this.last = 0; this.raf = requestAnimationFrame((t) => this.tick(t)); } }

    /** Where the head should look, −1 … 1 on both axes. */
    aim() {
      if (this.hy && this.hy.aim) return this.hy.aim;   // body mode: the raster head says where to look
      if (reduced.matches) return { x: 0, y: 0 };
      if (this.getAttribute("mode") === "orbit") return this.goal;
      const r = this.getBoundingClientRect(), m = this.layers[this.meta.rest || 0].m;
      const fx = r.left + r.width * m.face.x, fy = r.top + r.height * m.face.y;
      let px = pointer.x, py = pointer.y;
      const sel = this.getAttribute("look-at");
      if (sel && (px === null || performance.now() - pointer.t > this.num("idle") * 1000)) {
        const b = document.querySelector(sel)?.getBoundingClientRect();
        if (b) { px = b.left + b.width / 2; py = b.top + b.height / 2; }
      }
      if (px === null) return { x: 0, y: 0 };
      // far away pointer → eases off softly, never a hard stop
      const soft = (v) => v / Math.sqrt(1 + v * v) * 1.15;
      const reach = Math.max(260, Math.min(innerWidth, innerHeight) * 0.55);
      return { x: Math.max(-1, Math.min(1, soft((px - fx) / reach))), y: Math.max(-1, Math.min(1, soft((fy - py) / reach))) };
    }

    tick(now) {
      this.raf = 0;
      if (!this.gl || !this.visible) return;
      const dt = this.last ? Math.min(0.05, (now - this.last) / 1000) : 1 / 60;
      this.last = now;
      const g = this.aim(), r = this.rot;
      const ease = Math.min(1, Math.max(0.01, this.num("ease")));
      const e = this.eye;
      if (ease >= 0.99) { r.x = e.x = g.x; r.y = e.y = g.y; r.vx = r.vy = e.vx = e.vy = 0; }
      else {
        // critically damped spring, in small steps: smooth start, smooth stop, no overshoot
        const w = -Math.log(1 - Math.min(0.95, ease)) * 60;
        for (let k = 0, h = dt / 4; k < 4; k++) {
          r.vx += (w * w * (g.x - r.x) - 2 * w * r.vx) * h; r.x += r.vx * h;
          r.vy += (w * w * (g.y - r.y) - 2 * w * r.vy) * h; r.y += r.vy * h;
        }
        const we = w * 3.5;   // the eyes: same soft spring, 3.5 × quicker
        for (let k = 0, h = dt / 8; k < 8; k++) {
          e.vx += (we * we * (g.x - e.x) - 2 * we * e.vx) * h; e.x += e.vx * h;
          e.vy += (we * we * (g.y - e.y) - 2 * we * e.vy) * h; e.y += e.vy * h;
        }
      }
      const moving = Math.abs(g.x - r.x) + Math.abs(g.y - r.y) > 2e-4 || Math.abs(r.vx) + Math.abs(r.vy) > 2e-4 || Math.abs(g.x - e.x) + Math.abs(g.y - e.y) > 2e-4;
      if (moving || this.dirty) this.draw();
      this.dirty = false;
      const idleWait = this.getAttribute("look-at") && performance.now() - pointer.t < this.num("idle") * 1000 + 100;
      if (moving || idleWait) this.raf = requestAnimationFrame((t) => this.tick(t));
    }

    /** A second picture to draw into, same size as the canvas (for the soft blend between two key models). */
    target(W, H) {
      const gl = this.gl;
      if (this.fbo && this.fbo.W === W && this.fbo.H === H) return this.fbo;
      if (this.fbo) { gl.deleteFramebuffer(this.fbo.fb); gl.deleteTexture(this.fbo.tex); gl.deleteRenderbuffer(this.fbo.rb); }
      const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      const rb = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, W, H);
      const fb = gl.createFramebuffer(); gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, rb);
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      return (this.fbo = { fb, tex, rb, W, H });
    }

    /**
     * Which key models to show for the current turn, and how far each still has to turn in 3D.
     * One model: it does the whole turn. Several: the two nearest keys, each turns only the small rest.
     */
    plan() {
      const orbit = this.getAttribute("mode") === "orbit", k = orbit ? 1.6 : 1;
      const yawMax = this.num("yaw") * k, pitchMax = this.num("pitch") * k, L = this.layers;
      if (L.length < 2 || orbit) {
        const one = L[this.meta.rest || 0];
        return [{ L: one, yaw: this.rot.x * yawMax, pitch: this.rot.y * pitchMax, mix: 1 }];
      }
      const rest = L[this.meta.rest || 0].m, lo = L[0].m.yaw, hi = L[L.length - 1].m.yaw;
      const x = this.rot.x;
      const yaw = rest.yaw + (x < 0 ? x * Math.min(yawMax, rest.yaw - lo) : x * Math.min(yawMax, hi - rest.yaw));
      let i = 0;
      while (i < L.length - 2 && yaw > L[i + 1].m.yaw) i++;
      const a = L[i], b = L[i + 1];
      const t = Math.max(0, Math.min(1, (yaw - a.m.yaw) / Math.max(1e-6, b.m.yaw - a.m.yaw)));
      // blend only in the middle part of the gap: most of the time one sharp model is shown
      const z = Math.max(0, Math.min(1, (t - 0.2) / 0.6)), mix = z * z * (3 - 2 * z);
      const base = a.m.pitch + (b.m.pitch - a.m.pitch) * t + this.rot.y * pitchMax;   // the keys' own nod, plus the mouse
      const out = [{ L: a, yaw: yaw - a.m.yaw, pitch: base - a.m.pitch, mix: 1 }];
      if (mix > 0.002) out.push({ L: b, yaw: yaw - b.m.yaw, pitch: base - b.m.pitch, mix });
      if (mix > 0.998) out.shift(), (out[0].mix = 1);
      return out;
    }

    /** Camera distance in photo widths. A nearer camera gives more perspective; the rest pose stays the photo. */
    camDist(m) { return Math.max(0.6, 9 * m.face.width / Math.max(0.3, this.num("perspective"))); }

    /** Where the nose tip of a planned layer lands on the screen (clip units). Same maths as the vertex shader. */
    nosePoint(pl) {
      const m = pl.L.m, deg = Math.PI / 180, amp = Math.max(0, this.num("depth")), asp = m.height / m.width;
      const cam = this.camDist(m);
      const c = [m.pivot.x - 0.5, (0.5 - m.pivot.y) * asp, -m.pivot.back * Math.max(0.3, amp)];
      let q = [m.nose.x - 0.5 - c[0], (0.5 - m.nose.y) * asp - c[1], -c[2]];
      const cp = Math.cos(pl.pitch * deg), sp = Math.sin(pl.pitch * deg), cy = Math.cos(pl.yaw * deg), sy = Math.sin(pl.yaw * deg);
      q = [q[0], q[1] * cp + q[2] * sp, -q[1] * sp + q[2] * cp];
      q = [q[0] * cy + q[2] * sy, q[1], -q[0] * sy + q[2] * cy];
      const p = [c[0] + q[0], c[1] + q[1], c[2] + q[2]], k = cam / (cam - p[2]);
      return [p[0] * k * 2, p[1] * k * 2 / asp];
    }

    drawLayer(L, yawDeg, pitchDeg, shift) {
      const gl = this.gl, m = L.m, deg = Math.PI / 180;
      const orbit = this.getAttribute("mode") === "orbit";
      const amp = Math.max(0, this.num("depth"));
      const asp = m.height / m.width, range = m.depth_range * amp;
      const cam = this.camDist(m);

      gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
      gl.useProgram(this.bprog);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
      let a = gl.getAttribLocation(this.bprog, "aUV"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, L.tBg);
      gl.uniform1i(gl.getUniformLocation(this.bprog, "uTex"), 0);
      gl.uniform1f(gl.getUniformLocation(this.bprog, "uDim"), 1);
      gl.uniform1f(gl.getUniformLocation(this.bprog, "uAlpha"), 1);
      const cm = orbit ? 0 : 0.012 * Math.max(0, this.num("camera"));
      gl.uniform2f(gl.getUniformLocation(this.bprog, "uOff"), this.rot.x * cm, -this.rot.y * cm * 0.6);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      const p = this.prog; gl.useProgram(p);
      gl.bindBuffer(gl.ARRAY_BUFFER, L.vbo); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, L.ibo);
      a = gl.getAttribLocation(p, "aUV"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 24, 0);
      const b = gl.getAttribLocation(p, "aDWN"); gl.enableVertexAttribArray(b); gl.vertexAttribPointer(b, 4, gl.FLOAT, false, 24, 8);
      gl.bindTexture(gl.TEXTURE_2D, L.tPerson);
      const U = (n) => gl.getUniformLocation(p, n);
      gl.uniform1i(U("uTex"), 0);
      gl.uniform2f(U("uRot"), yawDeg * deg, pitchDeg * deg);
      gl.uniform2f(U("uShift"), shift ? shift[0] : 0, shift ? shift[1] : 0);
      gl.uniform3f(U("uPivot"), m.pivot.x - 0.5, (0.5 - m.pivot.y) * asp, -m.pivot.back * Math.max(0.3, amp));
      gl.uniform1f(U("uAspect"), asp); gl.uniform1f(U("uCam"), cam);
      gl.uniform1f(U("uRange"), range); gl.uniform1f(U("uNose"), m.nose_depth);
      gl.uniform1f(U("uRigid"), orbit ? 1 : 0);
      gl.uniform1f(U("uLight"), Math.max(0, this.num("light")));
      // eyes run ahead of the head, and stay a little further out when both have arrived
      const E = m.eyes, amt = orbit || !E || !L.tEyes ? 0 : Math.max(0, this.num("eyes"));
      const lim = (v) => Math.max(-1, Math.min(1, v));
      const gx = lim((this.eye.x - this.rot.x) * 1.2 + this.rot.x * 0.3), gy = lim((this.eye.y - this.rot.y) * 1.2 + this.rot.y * 0.3);
      const ir = E ? (E[0].r + E[1].r) / 2 : 0;
      const HY = this.hy;   // set by looking-portrait-body.js: iris slide, eye box shift and lids come from the raster head
      const sx = HY ? HY.gx : gx * ir * 0.5 * amt, sy = HY ? HY.gy : -gy * ir * 0.22 * amt / asp;
      gl.uniform2f(U("uGaze"), sx, sy);
      // fade the eye layer in with the first bit of movement: at rest the picture is exactly the photo
      gl.uniform1f(U("uEyeOn"), HY ? HY.on : ir > 0 ? Math.min(1, Math.hypot(sx, sy * asp) / (ir * 0.04)) : 0);
      gl.uniform1f(U("uShut"), HY ? HY.shut : 0);
      const box = m.eye_tex ? m.eye_tex.box : [0, 0, 1, 1];
      gl.uniform4f(U("uEyeBox"), box[0] + (HY ? HY.dx : 0), box[1] + (HY ? HY.dy : 0), box[2], box[3]);
      gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, L.tEyes || L.tPerson);
      gl.uniform1i(U("uEyes"), 1); gl.activeTexture(gl.TEXTURE0);
      gl.drawElements(gl.TRIANGLES, L.count, gl.UNSIGNED_SHORT, 0);
      gl.disableVertexAttribArray(b);
    }

    draw() {
      const gl = this.gl, cv = this.canvas;
      const dpr = Math.min(2, devicePixelRatio || 1);
      const W = Math.max(1, Math.round(cv.clientWidth * dpr)), H = Math.max(1, Math.round(cv.clientHeight * dpr));
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      gl.viewport(0, 0, W, H);
      const plan = (this.shown = this.plan());
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      // two key models never sit on the exact same spot: move both so their nose tips meet, then blend
      let sa = null, sb = null;
      if (plan[1] && plan[0].L.m.nose && plan[1].L.m.nose) {
        const a = this.nosePoint(plan[0]), b = this.nosePoint(plan[1]), w = plan[1].mix;
        sa = [(b[0] - a[0]) * w, (b[1] - a[1]) * w]; sb = [(a[0] - b[0]) * (1 - w), (a[1] - b[1]) * (1 - w)];
      }
      this.drawLayer(plan[0].L, plan[0].yaw, plan[0].pitch, sa);
      if (plan[1]) {
        const t = this.target(W, H);
        gl.bindFramebuffer(gl.FRAMEBUFFER, t.fb);
        this.drawLayer(plan[1].L, plan[1].yaw, plan[1].pitch, sb);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        gl.disable(gl.DEPTH_TEST); gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.useProgram(this.bprog);
        gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
        const a = gl.getAttribLocation(this.bprog, "aUV"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
        gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t.tex);
        gl.uniform1i(gl.getUniformLocation(this.bprog, "uTex"), 0);
        gl.uniform1f(gl.getUniformLocation(this.bprog, "uDim"), 1);
        gl.uniform2f(gl.getUniformLocation(this.bprog, "uOff"), 0, 0);
        gl.uniform1f(gl.getUniformLocation(this.bprog, "uAlpha"), -plan[1].mix);   // negative = picture is upside down (drawn into a target)
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
      this.frames++;
    }
  }
  customElements.define("looking-portrait-3d", LookingPortrait3D);
})();
