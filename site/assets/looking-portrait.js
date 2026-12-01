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
 * Attributes:
 *   src      sprite sheet made by the generator (grid x grid frames)               required
 *   grid     frames per row/column                                                   default 7
 *   alt      text for screen readers                                                 default ""
 *   eye-x    eye position inside the element, 0 = left, 1 = right                    default 0.5
 *   eye-y    eye position inside the element, 0 = top, 1 = bottom                    default 0.42
 *   reach    how far the mouse must go for the full turn (share of the screen)      default 0.45
 *   ease     follow speed, 0.02 = slow … 1 = instant                                 default 0.12
 *   poster   full photo behind the sprite (hero mode)                                optional
 *   ratio    width/height of the element, e.g. "1920/1280"                           default 1/1
 *   patch    "x y w h" of the sprite inside the element, shares 0…1                  default "0 0 1 1"
 *   look-at  CSS selector: where to look when the mouse is idle or away              optional
 *
 * Any element with the attribute data-look-here (e.g. a button) pulls the gaze of
 * every portrait while it is hovered or focused.
 */
(() => {
  if (customElements.get("looking-portrait")) return;

  const IDLE_MS = 4000;
  const all = new Set();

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
  const num = (el, name, def) => { const v = parseFloat(el.getAttribute(name)); return Number.isFinite(v) ? v : def; };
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
  let raf = 0;
  function wake() { if (!raf) raf = requestAnimationFrame(loop); }
  function loop(now) {
    raf = 0;
    let busy = false;
    for (const p of all) busy = p.step(now) || busy;
    if (busy || (pointer.inside && now - pointer.t < IDLE_MS + 3000)) wake();
  }

  class LookingPortrait extends HTMLElement {
    static observedAttributes = ["src", "grid", "alt", "poster", "ratio", "patch"];

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        :host{display:block;position:relative;aspect-ratio:var(--lp-ratio,1/1);overflow:hidden;
              background-repeat:no-repeat;background-size:100% 100%}
        canvas{position:absolute;display:block;opacity:0;transition:opacity .25s;
               left:var(--lp-x,0%);top:var(--lp-y,0%);width:var(--lp-w,100%);height:var(--lp-h,100%)}
        :host([data-ready]) canvas{opacity:1}
      </style><canvas role="img"></canvas>`;
      this.canvas = root.querySelector("canvas");
      this.ctx = this.canvas.getContext("2d");
      this.off = document.createElement("canvas");
      this.octx = this.off.getContext("2d");
      this.cur = { x: 0, y: 0 };
      this.target = { x: 0, y: 0 };
      this.drawn = { x: NaN, y: NaN };
      this.visible = false;
      this.near = false;
      this.rect = null;
      this.rectStamp = -1;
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
      this.layout();
    }

    disconnectedCallback() { all.delete(this); this.io?.disconnect(); this.nearIo?.disconnect(); this.ro?.disconnect(); }

    attributeChangedCallback(name) {
      if (name === "alt") this.canvas.setAttribute("aria-label", this.getAttribute("alt") || "");
      else if (name === "ratio" || name === "patch" || name === "poster") this.layout();
      else if (this.isConnected) this.load();
    }

    layout() {
      const ratio = (this.getAttribute("ratio") || "").trim();
      if (ratio) this.style.setProperty("--lp-ratio", ratio.replace(":", "/"));
      const p = (this.getAttribute("patch") || "").trim().split(/[\s,]+/).map(Number);
      if (p.length === 4 && p.every(Number.isFinite)) {
        ["--lp-x", "--lp-y", "--lp-w", "--lp-h"].forEach((k, i) => this.style.setProperty(k, `${p[i] * 100}%`));
      }
      const poster = this.getAttribute("poster");
      if (poster) {
        this.style.backgroundImage = `url("${poster}")`;
        this.style.backgroundSize = "100% 100%";
        this.style.backgroundPosition = "";
      }
    }

    load() {
      const src = this.getAttribute("src");
      if (!src || src === this.loaded || !this.near) return;
      this.loaded = src;
      this.removeAttribute("data-ready");
      const n = Math.max(2, Math.round(num(this, "grid", 7)));
      if (!this.getAttribute("poster")) {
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
        this.drawn.x = NaN;
        this.draw(this.cur.x, this.cur.y);
        this.setAttribute("data-ready", "");
        wake();
      };
      img.onerror = () => console.warn("<looking-portrait> could not load", src);
      img.src = src;
    }

    frame(ctx, r, c) {
      const { cw, ch } = this;
      ctx.drawImage(this.img, c * cw, r * ch, cw, ch, 0, 0, cw, ch);
    }

    draw(gx, gy) {
      const n = this.n, max = n - 1;
      const x = (gx + 1) / 2 * max, y = (gy + 1) / 2 * max;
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
      this.drawn.x = gx; this.drawn.y = gy;
    }

    eyes() {
      if (this.rectStamp !== layoutStamp || !this.rect) { this.rect = this.getBoundingClientRect(); this.rectStamp = layoutStamp; }
      const r = this.rect;
      return { x: r.left + r.width * num(this, "eye-x", 0.5), y: r.top + r.height * num(this, "eye-y", 0.42) };
    }

    /** One animation step. Returns true while the head is still moving. */
    step(now) {
      if (!this.img || !this.visible) return false;
      const idle = !pointer.inside || now - pointer.t > IDLE_MS;
      const sel = this.getAttribute("look-at");
      const spot = lookHere || (idle && sel ? document.querySelector(sel) : null);
      const reachPx = Math.max(innerWidth, innerHeight) * num(this, "reach", 0.45);
      if (spot) {
        const e = this.eyes(), c = center(spot);
        this.target = gaze(c.x - e.x, c.y - e.y, reachPx);
      } else if (idle) {
        this.target.x *= 0.96; this.target.y *= 0.96;
      } else {
        const e = this.eyes();
        this.target = gaze(pointer.x - e.x, pointer.y - e.y, reachPx);
      }
      const k = reduced.matches ? 1 : Math.min(1, Math.max(0.01, num(this, "ease", 0.12)));
      this.cur.x += (this.target.x - this.cur.x) * k;
      this.cur.y += (this.target.y - this.cur.y) * k;
      const moved = !(Math.abs(this.cur.x - this.drawn.x) < 5e-4 && Math.abs(this.cur.y - this.drawn.y) < 5e-4);
      if (moved) this.draw(this.cur.x, this.cur.y);
      return moved || (idle && !spot && Math.hypot(this.target.x, this.target.y) > 1e-3);
    }
  }

  customElements.define("looking-portrait", LookingPortrait);
})();
