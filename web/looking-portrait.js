/*!
 * <looking-portrait> — a portrait that looks at the mouse.
 * https://github.com/  (see README)  ·  MIT License
 *
 * Usage:
 *   <looking-portrait src="ben.webp" grid="7" alt="Portrait of Ben"></looking-portrait>
 *   <script src="looking-portrait.js" defer></script>
 *
 * Attributes:
 *   src     sprite sheet made by the generator (grid x grid frames)      required
 *   grid    frames per row/column                                          default 7
 *   alt     text for screen readers                                        default ""
 *   eye-y   eye level inside the element, 0 = top, 1 = bottom              default 0.42
 *   reach   how far the mouse must go for the full turn (share of screen)  default 0.45
 *   ease    follow speed, 0.02 = slow … 1 = instant                        default 0.12
 */
(() => {
  if (customElements.get("looking-portrait")) return;

  // one shared pointer for all portraits on the page
  const pointer = { x: 0, y: 0, t: -Infinity, inside: false };
  const setPointer = (e) => { pointer.x = e.clientX; pointer.y = e.clientY; pointer.t = performance.now(); pointer.inside = true; };
  addEventListener("pointermove", setPointer, { passive: true });
  addEventListener("pointerdown", setPointer, { passive: true });
  document.addEventListener("pointerleave", () => { pointer.inside = false; });

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const smooth = (v) => { v = Math.min(1, Math.max(0, (v - 0.42) / 0.16)); return v * v * (3 - 2 * v); };
  const num = (el, name, def) => { const v = parseFloat(el.getAttribute(name)); return Number.isFinite(v) ? v : def; };

  class LookingPortrait extends HTMLElement {
    static observedAttributes = ["src", "grid", "alt"];

    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        :host{display:block;position:relative;aspect-ratio:1/1;overflow:hidden;background-repeat:no-repeat}
        canvas{position:absolute;inset:0;width:100%;height:100%;display:block;opacity:0;transition:opacity .25s}
        :host([data-ready]) canvas{opacity:1}
      </style><canvas role="img"></canvas>`;
      this.canvas = root.querySelector("canvas");
      this.ctx = this.canvas.getContext("2d");
      this.off = document.createElement("canvas");
      this.octx = this.off.getContext("2d");
      this.cur = { x: 0, y: 0 };
      this.target = { x: 0, y: 0 };
      this.drawn = { x: NaN, y: NaN };
      this.visible = true;
      this.tick = this.tick.bind(this);
    }

    connectedCallback() {
      this.io = new IntersectionObserver(([e]) => { this.visible = e.isIntersecting; if (this.visible) this.start(); });
      this.io.observe(this);
      this.load();
    }

    disconnectedCallback() { this.io?.disconnect(); cancelAnimationFrame(this.raf); this.raf = 0; }

    attributeChangedCallback(name) {
      if (name === "alt") this.canvas.setAttribute("aria-label", this.getAttribute("alt") || "");
      else if (this.isConnected) this.load();
    }

    load() {
      const src = this.getAttribute("src");
      if (!src || src === this.loaded) return;
      this.loaded = src;
      this.removeAttribute("data-ready");
      const n = Math.max(2, Math.round(num(this, "grid", 7)));
      const mid = (n - 1) / 2;
      // CSS fallback: show the center frame while the sprite loads (and without JS canvas)
      this.style.backgroundImage = `url("${src}")`;
      this.style.backgroundSize = `${n * 100}% ${n * 100}%`;
      this.style.backgroundPosition = `${(mid / (n - 1)) * 100}% ${(mid / (n - 1)) * 100}%`;
      const img = new Image();
      img.decoding = "async";
      img.onload = () => {
        if (this.loaded !== src) return;
        this.img = img; this.n = n;
        this.cell = Math.floor(img.naturalWidth / n);
        this.canvas.width = this.canvas.height = this.off.width = this.off.height = this.cell;
        this.drawn.x = NaN;
        this.draw(this.cur.x, this.cur.y);
        this.setAttribute("data-ready", "");
        this.start();
      };
      img.onerror = () => console.warn("<looking-portrait> could not load", src);
      img.src = src;
    }

    start() { if (!this.raf && this.img && this.visible) this.raf = requestAnimationFrame(this.tick); }

    frame(ctx, r, c) {
      const s = this.cell;
      ctx.drawImage(this.img, c * s, r * s, s, s, 0, 0, s, s);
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

    tick(now) {
      this.raf = 0;
      if (!this.img || !this.visible) return;
      const idle = !pointer.inside || now - pointer.t > 4000;
      if (idle) { this.target.x *= 0.96; this.target.y *= 0.96; }
      else {
        const r = this.getBoundingClientRect();
        const reach = Math.max(innerWidth, innerHeight) * num(this, "reach", 0.45);
        const fx = r.left + r.width / 2, fy = r.top + r.height * num(this, "eye-y", 0.42);
        this.target.x = Math.max(-1, Math.min(1, (pointer.x - fx) / reach));
        this.target.y = Math.max(-1, Math.min(1, (pointer.y - fy) / reach));
      }
      const k = reduced.matches ? 1 : Math.min(1, Math.max(0.01, num(this, "ease", 0.12)));
      this.cur.x += (this.target.x - this.cur.x) * k;
      this.cur.y += (this.target.y - this.cur.y) * k;
      if (!(Math.abs(this.cur.x - this.drawn.x) < 5e-4 && Math.abs(this.cur.y - this.drawn.y) < 5e-4)) this.draw(this.cur.x, this.cur.y);
      this.raf = requestAnimationFrame(this.tick);
    }
  }

  customElements.define("looking-portrait", LookingPortrait);
})();
