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
 *   mode      "follow" = head looks at the pointer (default)
 *             "orbit"  = drag to turn the whole model like an object
 *   look-at   CSS selector: with no pointer move for `idle` seconds, look at this element
 *   idle      seconds                                                  default 4
 *
 * Motion is a critically damped spring: no jumps, no overshoot. With "prefers-reduced-motion" it stays still.
 */
(() => {
  if (customElements.get("looking-portrait-3d")) return;

  const DEF = { yaw: 20, pitch: 12, ease: 0.06, depth: 1, parallax: 0.25, light: 0.5, idle: 4 };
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
    uniform vec3 uPivot; uniform float uAspect, uCam, uRange, uNose, uRigid, uLight;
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
      gl_Position = vec4(p.x * k * 2.0, p.y * k * 2.0 / uAspect, -p.z * 0.9, 1.0);
      vUV = aUV;
      // light from the front and a bit above: only the CHANGE against the photo is added
      vec3 n = normalize(vec3(aDWN.zw, 1.0)), L = normalize(vec3(0.25, 0.45, 1.0));
      vShade = 1.0 + uLight * (dot(turn(n, a), L) - dot(n, L));
    }`;
  const FS = `
    precision mediump float;
    uniform sampler2D uTex; varying vec2 vUV; varying float vShade;
    void main() {
      vec4 c = texture2D(uTex, vUV);
      if (c.a < 0.02) discard;
      gl_FragColor = vec4(c.rgb * vShade * c.a, c.a);
    }`;
  const BVS = `attribute vec2 aUV; varying vec2 vUV; void main(){ vUV = aUV; gl_Position = vec4(aUV.x*2.0-1.0, 1.0-aUV.y*2.0, 0.999, 1.0); }`;
  const BFS = `precision mediump float; uniform sampler2D uTex; uniform float uDim; varying vec2 vUV;
    void main(){ gl_FragColor = vec4(texture2D(uTex, vUV).rgb * uDim, 1.0); }`;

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
    static observedAttributes = ["manifest", "yaw", "pitch", "ease", "depth", "parallax", "light", "mode", "alt"];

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
        const [person, bg, maps] = await Promise.all([loadImg(at(meta.person)), loadImg(at(meta.background)), loadImg(at(meta.maps))]);
        if (token !== this.token) return;
        this.meta = meta; this.img = { person, bg, maps };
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
      this.tPerson = tex(this.img.person, true); this.tBg = tex(this.img.bg, false);
      this.vbo = gl.createBuffer(); this.ibo = gl.createBuffer();
      this.quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
      this.upload();
    }

    upload() {
      const gl = this.gl; if (!gl) return;
      const m = buildMesh(this.img.maps, this.meta, Math.max(0, Math.min(1, this.num("parallax"))));
      gl.bindBuffer(gl.ARRAY_BUFFER, this.vbo); gl.bufferData(gl.ARRAY_BUFFER, m.v, gl.STATIC_DRAW);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.ibo); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, m.idx, gl.STATIC_DRAW);
      this.count = m.idx.length;
    }

    wake() { if (!this.raf && this.gl && this.visible) { this.last = 0; this.raf = requestAnimationFrame((t) => this.tick(t)); } }

    /** Where the head should look, −1 … 1 on both axes. */
    aim() {
      if (reduced.matches) return { x: 0, y: 0 };
      if (this.getAttribute("mode") === "orbit") return this.goal;
      const r = this.getBoundingClientRect(), m = this.meta;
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
      if (ease >= 0.99) { r.x = g.x; r.y = g.y; r.vx = r.vy = 0; }
      else {
        // critically damped spring, in small steps: smooth start, smooth stop, no overshoot
        const w = -Math.log(1 - Math.min(0.95, ease)) * 60;
        for (let k = 0, h = dt / 4; k < 4; k++) {
          r.vx += (w * w * (g.x - r.x) - 2 * w * r.vx) * h; r.x += r.vx * h;
          r.vy += (w * w * (g.y - r.y) - 2 * w * r.vy) * h; r.y += r.vy * h;
        }
      }
      const moving = Math.abs(g.x - r.x) + Math.abs(g.y - r.y) > 2e-4 || Math.abs(r.vx) + Math.abs(r.vy) > 2e-4;
      if (moving || this.dirty) this.draw();
      this.dirty = false;
      const idleWait = this.getAttribute("look-at") && performance.now() - pointer.t < this.num("idle") * 1000 + 100;
      if (moving || idleWait) this.raf = requestAnimationFrame((t) => this.tick(t));
    }

    draw() {
      const gl = this.gl, m = this.meta, cv = this.canvas;
      const dpr = Math.min(2, devicePixelRatio || 1);
      const W = Math.max(1, Math.round(cv.clientWidth * dpr)), H = Math.max(1, Math.round(cv.clientHeight * dpr));
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      gl.viewport(0, 0, W, H);
      const orbit = this.getAttribute("mode") === "orbit";
      const deg = Math.PI / 180, amp = Math.max(0, this.num("depth"));
      const yaw = this.rot.x * this.num("yaw") * (orbit ? 1.6 : 1) * deg, pitch = this.rot.y * this.num("pitch") * (orbit ? 1.6 : 1) * deg;
      const asp = m.height / m.width, range = m.depth_range * amp;
      const cam = Math.max(1.2, 9 * m.face.width);

      gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
      gl.useProgram(this.bprog);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.quad);
      let a = gl.getAttribLocation(this.bprog, "aUV"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.tBg);
      gl.uniform1i(gl.getUniformLocation(this.bprog, "uTex"), 0);
      gl.uniform1f(gl.getUniformLocation(this.bprog, "uDim"), 1);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);

      gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.clearDepth(1); gl.clear(gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      const p = this.prog; gl.useProgram(p);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.vbo); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, this.ibo);
      a = gl.getAttribLocation(p, "aUV"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 24, 0);
      const b = gl.getAttribLocation(p, "aDWN"); gl.enableVertexAttribArray(b); gl.vertexAttribPointer(b, 4, gl.FLOAT, false, 24, 8);
      gl.bindTexture(gl.TEXTURE_2D, this.tPerson);
      const U = (n) => gl.getUniformLocation(p, n);
      gl.uniform1i(U("uTex"), 0);
      gl.uniform2f(U("uRot"), yaw, pitch);
      gl.uniform3f(U("uPivot"), m.pivot.x - 0.5, (0.5 - m.pivot.y) * asp, -m.pivot.back * Math.max(0.3, amp));
      gl.uniform1f(U("uAspect"), asp); gl.uniform1f(U("uCam"), cam);
      gl.uniform1f(U("uRange"), range); gl.uniform1f(U("uNose"), m.nose_depth);
      gl.uniform1f(U("uRigid"), orbit ? 1 : 0);
      gl.uniform1f(U("uLight"), Math.max(0, this.num("light")));
      gl.drawElements(gl.TRIANGLES, this.count, gl.UNSIGNED_SHORT, 0);
      gl.disableVertexAttribArray(b);
      this.frames++;
    }
  }
  customElements.define("looking-portrait-3d", LookingPortrait3D);
})();
