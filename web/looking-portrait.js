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
 *   sharp    1 = for pictures with fine texture (paintings, knit, beards): between two frames only
 *            the middle frame is shown, moved to the pose, so the texture never goes soft.
 *            Only the eyes are mixed from the frames. Needs flow + lids and an odd grid      default 0
 *            2 = the eyes too come only from the middle frame (they turn less, but never go soft)
 *   detail   URL of the middle frame in the size of the photo. Its fine detail is added to every
 *            pose, so a big portrait is as sharp as the photo (the frames in the sprite are small).
 *            Needs flow. Not loaded on phones and without a graphics card; detail-on="always"
 *            loads it there too                                                         optional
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
 *            "near" (mouse close to the face), "both" (hover or near), "always", "never"  default hover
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
 * Body mode (new, optional; needs an export made with "Körper bewegt sich mit", and WebGL):
 *   body     hat, long hair, shoulders and wall move a little with the head, 0 … 1.5   default 0 = off
 *   gaze     the iris slides in the eye toward the pointer (exports made with
 *            "Blick im Browser"), strength 0 … 3                                      default 2
 *   gaze-limit how far the iris may slide toward the eye corner, 0.2 … 1.2             default 0.7
 *   body-src / body-patch / body-gaze  the body model (body.json), set from manifest.json
 *   The extra code (looking-portrait-body.js, looking-portrait-3d.js) loads only when body is on.
 *
 * Any element with the attribute data-look-here (e.g. a button) pulls the gaze of
 * every portrait while it is hovered or focused.
 *   look-here=".buy, #contact"      CSS selector: the elements it matches count for THIS portrait like
 *                                   data-look-here elements (gaze, hover and click reactions). For pages where
 *                                   you cannot write into the HTML of the button. Also read from manifest.json.
 *
 * More faces than the smile ("Mimik": eyebrows up, a wink, a sceptical look), if the export has them
 * (manifest.json "mimik", made with generate.py --expressions):
 *   face="zwinkern"                 attribute: this face shows whenever the smile would (smile-on)
 *   data-lp-mimik="zwinkern"        on any element of the page: this face shows while it is hovered or focused
 *   portrait.mimik("zwinkern")      from a script: show it once (second value: for how many ms)
 * The pictures of a face are loaded only when the page uses it.
 *
 * A video of the same portrait, played once inside the picture (manifest.json "video", or the attribute
 * video="…mp4"). The head first turns to the front, the video fades in, plays, and the portrait takes over again:
 *   data-lp-video                   on any element: a click plays it (data-lp-video="hover": the mouse on it)
 *   video-on="hover"                the mouse on a data-look-here element plays it. "click" = a click on the portrait
 *   video-sound="1"                 with sound when a click started it (default: silent)
 *   portrait.playVideo()            from a script. Events on the element: lp-video-start, lp-video-end
 *
 * Reactions: what the portrait does for each thing the visitor does. One attribute, pairs "action:reaction":
 *   react="hover:smile click:zwinkern idle:brauen leave:skeptisch tap:video"
 *   actions:   hover (mouse on a data-look-here element, or one that look-here matches)   near (mouse close to the face)
 *              click (a click on a data-look-here element) tap (a click on the portrait)
 *              idle (mouse still for "idle" seconds)       leave (mouse leaves the page)
 *              show (the portrait scrolls into view)
 *   reactions: smile, a face name ("mimik"), or video
 *   With react set, it alone decides: smile-on, face and video-on are not used (react="none": nothing happens).
 *   portrait.reactTo("click")       from a script: do what is set for that action
 */
(() => {
  if (customElements.get("looking-portrait")) return;
  const SCRIPT = document.currentScript && document.currentScript.src;   // body mode loads its code from the same folder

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
   * Load an image. From another server (e.g. a CDN of Wix, Squarespace, Shopify) it is asked for
   * with CORS, because WebGL may only use such images with it (else: no smooth flow, only cross-fade).
   * If that server refuses CORS, it loads the image again without.
   */
  const images = new Map();  // src -> { img, wait }: the same file is loaded and decoded once per page

  /**
   * A sprite is big (a 7×7 grid of 600 px frames = 4200 × 4200 px = 70 MB of pixels). When the page first draws
   * such an <img> or gives it to WebGL, the browser unpacks it right there, on the main thread: the page stands
   * still for 0.1 … 0.5 s per file. So every picture is unpacked in the background first (createImageBitmap of the
   * file's data, img.lpBlob; createImageBitmap of an <img> would again unpack on the main thread);
   * the ready pixels (img.lpBmp) are then used for the first drawing and the upload, and freed after the upload.
   */
  let prepLine = Promise.resolve();  // one after the other: keeps the memory peak low
  function prep(img) {
    if (!img || img.lpBmp || img.lpPrep === false || !img.lpBlob || GL.texs.has(img)) return Promise.resolve();
    if (!img.lpWait) {
      const made = prepLine.then(() => (img.lpBmp || GL.texs.has(img) ? null : createImageBitmap(img.lpBlob, { premultiplyAlpha: "none" })))
        .then((b) => { if (b) img.lpBmp = b; }, () => { img.lpPrep = false; })  // not possible here: the old, direct way is used
        .then(() => pieces(img)).catch(() => {});
      prepLine = made;
      img.lpWait = made.then(() => { img.lpWait = null; });
    }
    return img.lpWait;
  }
  /**
   * A very big picture (the 9×9 sprite of a wide hero with 1080 px frames: 9720 × 7074 px = 275 MB of pixels) stops
   * the page for 0.3 … 0.5 s when it goes to the GPU in one call. So it goes there in pieces of about 4 MB, one per
   * screen frame (about 1 s for the whole picture), and is put into the texture store ready to use.
   * Smaller pictures go the direct way (texOf), as before.
   */
  const BIG = 150e6, PIECE = 1024;
  const nextFrame = () => new Promise((ok) => (document.hidden ? setTimeout(ok, 0) : requestAnimationFrame(ok)));
  async function pieces(img) {
    const bmp = img.lpBmp;
    if (!bmp || bmp.width * bmp.height * 4 < BIG || GL.texs.has(img)) return;
    let gl;
    try { gl = sharedGL().gl; } catch (e) { return; }
    const W = bmp.width, H = bmp.height;
    if (W > GL.max || H > GL.max) return;  // too big for this GPU: texOf scales it down
    const t = gl.createTexture();
    const bind = () => { gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, t); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); };
    const alive = () => GL.gl === gl && !gl.isContextLost() && img.lpBmp === bmp && !GL.texs.has(img);
    try {
      bind();
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, W, H, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      for (let y = 0; y < H; y += PIECE) for (let x = 0; x < W; x += PIECE) {
        const part = await createImageBitmap(bmp, x, y, Math.min(PIECE, W - x), Math.min(PIECE, H - y), { premultiplyAlpha: "none" });
        await nextFrame();
        if (!alive()) { part.close(); throw new Error("stopped"); }
        bind();
        gl.texSubImage2D(gl.TEXTURE_2D, 0, x, y, gl.RGBA, gl.UNSIGNED_BYTE, part);
        part.close();
      }
    } catch (e) {  // the direct way is used when the picture is shown
      if (!gl.isContextLost()) gl.deleteTexture(t);
      return;
    }
    // The unpacked pixels stay until a portrait takes the texture (texOf) or warms it up: a portrait whose motion
    // map is not there yet draws its first picture from them.
    const e = { t, refs: 0, bytes: W * H * 4, used: ++GL.clock };
    GL.texs.set(img, e); GL.idle += e.bytes;
    trimTexs();
  }
  /** The unpacked pixels of a picture are not needed any more (it is on the GPU). */
  const drop = (img) => { if (img.lpBmp) { img.lpBmp.close(); img.lpBmp = null; } };
  /** The ready pixels of a picture if there are some, else the picture itself (for drawImage). */
  const pic = (img) => img.lpBmp || img;
  // Pictures are handed over one per screen frame: many portraits that become ready together
  // (a wall of paintings scrolls in) do not put all their uploads into the same frame.
  const handQ = [];
  let handOn = false;
  function hand() {
    const fn = handQ.shift();
    if (fn) { try { fn(); } catch (e) { console.warn("<looking-portrait>", e); } }
    if (!handQ.length) { handOn = false; return; }
    if (document.hidden) setTimeout(hand, 0); else requestAnimationFrame(hand);
  }
  const give = (ok, img) => prep(img).then(() => { handQ.push(() => ok(img)); if (!handOn) { handOn = true; hand(); } });
  function loadImage(src, low, ok, fail) {
    let e = images.get(src);
    if (e && e.img) { give(ok, e.img); return; }
    if (e) { e.wait.push([ok, fail]); return; }
    e = { img: null, wait: [[ok, fail]] };
    images.set(src, e);
    const img = new Image();
    img.decoding = "async";
    if (low && "fetchPriority" in img) img.fetchPriority = "low";
    let cors = false, web = false;
    try {
      const u = new URL(src, document.baseURI);
      web = /^https?:$/.test(u.protocol);
      cors = web && u.origin !== location.origin;
    } catch (e) { /* keep plain */ }
    img.onload = () => { e.img = img; const w = e.wait; e.wait = []; for (const [o] of w) give(o, img); };
    const plain = () => {  // the direct way: the <img> loads the file itself
      img.onerror = () => {
        if (cors) { cors = false; img.removeAttribute("crossorigin"); img.src = src; return; }
        images.delete(src);
        for (const [, f] of e.wait) f();
      };
      if (cors) img.crossOrigin = "anonymous";
      img.src = src;
    };
    // The file is fetched as data first (one download). Only data can be unpacked in the background (see prep);
    // an <img> is unpacked on the main thread. The <img> then shows the same data.
    // Not possible (page opened from disk, a server that does not allow it): the direct way.
    if (!web || !window.fetch || !window.createImageBitmap || !window.URL || !URL.createObjectURL) return plain();
    fetch(src, low ? { priority: "low" } : {}).then((r) => { if (!r.ok) throw new Error(r.status); return r.blob(); }).then((blob) => {
      img.lpBlob = blob;
      img.onerror = () => { img.lpBlob = null; plain(); };
      img.src = URL.createObjectURL(blob);
    }, plain);
  }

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
  const pointer = { x: 0, y: 0, t: -Infinity, inside: false, mouse: false };
  const setPointer = (e) => {
    pointer.x = e.clientX; pointer.y = e.clientY; pointer.t = performance.now(); pointer.inside = true; wake();
    // the first real mouse: now the faces for "mouse still" and "mouse leaves" are worth loading (a phone never needs them)
    if (!pointer.mouse && e.pointerType === "mouse") { pointer.mouse = true; for (const p of all) if (p.img) p.preload(); }
  };
  addEventListener("pointermove", setPointer, { passive: true });
  addEventListener("pointerdown", setPointer, { passive: true });
  // the mouse left the window (pointerleave on document does not fire in all browsers)
  document.addEventListener("mouseout", (e) => { if (!e.relatedTarget) { pointer.inside = false; wake(); } });
  addEventListener("blur", () => { pointer.inside = false; wake(); });

  // an element with data-look-here pulls every gaze while hovered or focused
  let lookHere = null;
  const findHere = (el) => (el && el.closest ? el.closest("[data-look-here]") : null);
  // an element with data-lp-mimik="name" shows that face while hovered or focused; data-lp-video plays the video
  let mimikHere = null, videoHere = null;
  const closest = (el, sel) => (el && el.closest ? el.closest(sel) : null);
  // look-here="selector" of a portrait: the element under the mouse / with the focus, to test against that selector
  let overEl = null, focusEl = null, hereStamp = 0;
  const closestSafe = (el, sel) => { try { return closest(el, sel); } catch { return null; } };   // a wrong selector: no match
  const playAll = (how) => { for (const p of all) p.playVideo(how); };
  document.addEventListener("pointerover", (e) => {
    lookHere = findHere(e.target); mimikHere = closest(e.target, "[data-lp-mimik]");
    overEl = e.target; focusEl = null; hereStamp++;   // like data-look-here: the mouse on another element ends the focus pull
    const v = closest(e.target, '[data-lp-video="hover"]');
    if (v && v !== videoHere) playAll("hover");
    videoHere = v; wake();
  }, { passive: true });
  document.addEventListener("focusin", (e) => {
    const h = findHere(e.target); if (h) { lookHere = h; wake(); }
    focusEl = e.target; hereStamp++; wake();
    const m = closest(e.target, "[data-lp-mimik]"); if (m) { mimikHere = m; wake(); }
  });
  document.addEventListener("focusout", (e) => {
    if (findHere(e.target) === lookHere) { lookHere = null; wake(); }
    if (focusEl) { focusEl = null; hereStamp++; wake(); }
    if (closest(e.target, "[data-lp-mimik]") === mimikHere) { mimikHere = null; wake(); }
  });
  document.addEventListener("click", (e) => {
    const v = closest(e.target, "[data-lp-video]");
    if (v && v.getAttribute("data-lp-video") !== "hover") playAll("click");
    const h = findHere(e.target);
    for (const p of all) if (h || p.ownHere(e.target)) p.reactTo("click");
  });
  const ACTIONS = ["hover", "near", "click", "tap", "idle", "leave", "show"];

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
  /**
   * ONE WebGL context for all portraits on the page. Browsers allow only about 8 (Safari) to 16
   * (Chrome) WebGL contexts per page; with more, the oldest one is lost and its portrait freezes.
   * So every portrait renders here, one after the other, and copies the result into its own 2D canvas.
   */
  const GL = { gl: null, canvas: null, prog: null, u: null, max: 0, views: new Set(), texs: new Map(), idle: 0, clock: 0 };
  /**
   * Textures that no portrait shows at the moment stay on the GPU for a while (the oldest go first when they
   * are more than this many bytes together). A face that comes back (smile -> raised brows -> smile) or a painting
   * that scrolls back in is there at once, with no new upload. Phones get a small store. A computer that says
   * it has 8 GB or more gets a big one: the 3 extra faces of a wide hero (9×9 frames) are 370 MB alone, and they must
   * still be there when the visitor comes back from the gallery (a new upload of one is a stop of about 0.1 s).
   */
  const KEEP = (navigator.deviceMemory || 8) <= 4 || matchMedia("(max-width: 760px)").matches ? 100e6 : navigator.deviceMemory >= 8 ? 900e6 : 450e6;
  function trimTexs() {
    while (GL.idle > KEEP) {
      let old = null, n = 0;
      for (const [img, e] of GL.texs) if (!e.refs) { n++; if (!old || e.used < old[1].used) old = [img, e]; }
      if (!old || n < 2) return;  // the newest one always stays: it was put there to be used next
      GL.texs.delete(old[0]); GL.idle -= old[1].bytes;
      if (GL.gl && !GL.gl.isContextLost()) GL.gl.deleteTexture(old[1].t);
    }
  }
  /** Upload a picture as a texture (too big for this GPU: scaled down first) and put it into the store. */
  function texOf(img) {
    let e = GL.texs.get(img);
    if (e) { drop(img); return e; }
    const gl = GL.gl, bmp = img.lpBmp;
    let src = bmp || img;
    if (img.naturalWidth > GL.max || img.naturalHeight > GL.max) {
      const f = GL.max / Math.max(img.naturalWidth, img.naturalHeight);
      const c = document.createElement("canvas");
      c.width = Math.floor(img.naturalWidth * f); c.height = Math.floor(img.naturalHeight * f);
      c.getContext("2d").drawImage(src, 0, 0, c.width, c.height);
      src = c;
    }
    const t = gl.createTexture();
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    try { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src); }
    catch (err) { gl.deleteTexture(t); throw err; }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    if (bmp) { bmp.close(); img.lpBmp = null; }  // the pixels are on the GPU now
    e = { t, refs: 0, bytes: (src.width || img.naturalWidth) * (src.height || img.naturalHeight) * 4, used: ++GL.clock };
    GL.texs.set(img, e); GL.idle += e.bytes;
    return e;
  }
  /** Put a picture on the GPU before it is shown, so that showing it later costs nothing. */
  function warm(img) {
    try { if (img && img.lpBmp && GL.gl && !GL.gl.isContextLost()) { if (GL.texs.has(img)) drop(img); else { texOf(img); trimTexs(); } } }
    catch (e) { /* e.g. a picture WebGL may not read: it fails again, with a message, when it is shown */ }
  }
  function sharedGL() {
    if (GL.gl && !GL.gl.isContextLost()) return GL;
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 1;
    const gl = canvas.getContext("webgl", { premultipliedAlpha: false, antialias: false, preserveDrawingBuffer: true });
    if (!gl) throw new Error("WebGL not available");
    // context lost (GPU reset, too much memory): every portrait falls back to the 2D cross-fade,
    // and comes back to the smooth flow when the browser gives the context back
    canvas.addEventListener("webglcontextlost", (e) => {
      e.preventDefault();
      if (GL.canvas !== canvas) return;
      GL.gl = null;
      for (const v of [...GL.views]) v.owner?.stopFlow();
    });
    canvas.addEventListener("webglcontextrestored", () => {
      if (GL.canvas === canvas) for (const p of all) if (p.extra.flow && !p.view) p.startFlow();
    });
    {
      const vs = `attribute vec2 a; varying vec2 p;
        void main(){ p = vec2(a.x * .5 + .5, .5 - a.y * .5); gl_Position = vec4(a, 0., 1.); }`;
      const fs = `precision highp float;
        varying vec2 p;
        uniform sampler2D uImg, uFlow, uSmile, uBlink, uSFlow, uDet;
        uniform float n, fx, fy, smileA, shut, lidShut, hasSF, sharp, hasDet, detEyes;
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
        // "sharp": how much of the 4-frame mix is used at the middle-frame point q (frame uv). 1 around the
        // eyes (the iris moves under the lids: only the frames know that), 0 elsewhere.
        float eyeMask(vec2 q){
          float ci = floor(n * n * .5), m = 0.;
          vec2 px = q / (2. * uHalf);
          for (int e = 0; e < 2; e++) {
            float b = float(e) * 20., x0 = LV(ci, b), x1 = LV(ci, b + 1.), ew = x1 - x0;
            if (ew < 1.) continue;
            float yc = .5 * (LV(ci, b + 6.) + LV(ci, b + 15.));
            float d = max(max(x0 - px.x, px.x - x1) / ew, abs(px.y - yc) / ew - .3);
            m = max(m, 1. - smoothstep(.1, .4, d));
          }
          return m;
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
          if (sharp > .5) {
            // fine texture (brush strokes, cracks, knit, beard) goes soft when 4 frames are mixed. So outside
            // the eyes show only the middle frame, moved to the pose: it stays as sharp as the photo all the way.
            vec2 q = p - m;
            col = mix(look(vec2(floor(n * .5)), q), col, sharp > 1.5 ? 0. : eyeMask(q));
          }
          if (hasDet > .5) {
            // "detail": the frames of the sprite are small (720 px). The fine detail they lost is in one big picture of the
            // middle frame. Its difference to the sprite's middle frame is moved to the pose and added: at rest the
            // result is that big picture exactly, in a turned head the frame keeps its shape and gets the fine detail.
            vec2 cell = vec2(floor(n * .5)), q = p - m;
            float keep = detEyes > .5 ? 1. : 1. - eyeMask(q);  // frames with a painted gaze: the iris moves, no detail there
            if (lidShut > 0.004) q = lid(cell, q);
            if (smileA > 0.004 && hasSF > .5) q += smileA * S(cell, q);
            vec2 in01 = step(vec2(0.), q) * step(q, vec2(1.));
            col.rgb += (texture2D(uDet, q).rgb - cr(uImg, cell, q)) * keep * in01.x * in01.y;
          }
          gl_FragColor = col;
        }`;
      const sh = (type, src) => {
        const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o);
        if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o));
        return o;
      };
      const pr = gl.createProgram();
      gl.attachShader(pr, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, fs));
      gl.linkProgram(pr);
      if (!gl.getProgramParameter(pr, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pr));
      gl.useProgram(pr);
      const buf = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buf);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
      const loc = gl.getAttribLocation(pr, "a");
      gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
      const u = {};
      for (const k of ["uImg", "uFlow", "uSmile", "uBlink", "uSFlow", "n", "fx", "fy", "smileA", "shut", "lidShut", "hasSF", "sharp", "c0", "fScale", "sScale", "uHalf", "box", "kx", "ky", "wx", "wy", "uLids", "uDet", "hasDet", "detEyes"])
        u[k] = gl.getUniformLocation(pr, k);
      ["uImg", "uFlow", "uSmile", "uBlink", "uSFlow", "uLids", "uDet"].forEach((k, i) => gl.uniform1i(u[k], i));
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      Object.assign(GL, { gl, canvas, prog: pr, u, max: gl.getParameter(gl.MAX_TEXTURE_SIZE), texs: new Map(), idle: 0 });
    }
    return GL;
  }

  const SLOTS = ["img", "flow", "smile", "blink", "smile-flow", "lids", "detail"];  // texture unit = index
  /** WebGL without a graphics card (the browser computes every pixel on the CPU): big canvases are slow there. */
  let soft = null;
  function softGL() {
    if (soft === null) {
      try {
        const gl = sharedGL().gl, x = gl.getExtension("WEBGL_debug_renderer_info");
        soft = /swiftshader|llvmpipe|software|basic render/i.test(String(x ? gl.getParameter(x.UNMASKED_RENDERER_WEBGL) : ""));
      } catch (e) { soft = true; }
    }
    return soft;
  }

  class FlowView {
    constructor(owner, img, flowImg, n, flowMax, cw, ch) {
      if (!(flowMax > 0)) throw new Error("flow-max missing");
      const s = sharedGL();
      this.owner = owner; this.gl = s.gl; this.u = s.u; this.max = s.max; this.n = n;
      this.tex = {};
      try {
        for (const k of SLOTS) this.setLayer(k, k === "img" ? img : k === "flow" ? flowImg : null);
      } catch (e) {  // e.g. an image from another server without CORS: WebGL may not read it
        this.dispose();
        throw e;
      }
      this.flowMax = flowMax; this.sfMax = 0; this.hasSF = 0;
      this.cw = cw; this.ch = ch;
      s.views.add(this);
    }

    /** Upload an image as a texture. Too big for this GPU: scaled down first. Flow is never filtered between cells. */
    /** Let go of a layer's texture. Textures of images are shared by all portraits that show the same file. */
    release(kind) {
      const t = this.tex[kind], gl = this.gl;
      if (!t) return;
      delete this.tex[kind];
      const sh = this.shared[kind];
      delete this.shared[kind];
      if (gl.isContextLost()) return;
      if (sh) {  // a picture's texture goes back to the store (see KEEP)
        const e = GL.texs.get(sh);
        if (e && e.t === t) { if (--e.refs <= 0) { e.refs = 0; e.used = ++GL.clock; GL.idle += e.bytes; trimTexs(); } return; }
      }
      gl.deleteTexture(t);
    }

    setLayer(kind, img) {
      const gl = this.gl;
      if (gl.isContextLost()) return;
      const unit = SLOTS.indexOf(kind);
      this.shared = this.shared || {};
      if (img && !img.data) {  // a picture file: one texture for all portraits that show it
        const e = texOf(img);  // taken before the old one is let go, so the store cannot throw it out in between
        if (!e.refs) GL.idle -= e.bytes;
        e.refs++; e.used = ++GL.clock;
        this.release(kind);
        this.tex[kind] = e.t; this.shared[kind] = img;
        this.flags(kind, img);
        trimTexs();
        return;
      }
      this.release(kind);
      const src = img || new ImageData(1, 1);  // nothing, or raw pixels (eye outlines)
      const t = this.tex[kind] = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
      const f = kind === "lids" ? gl.NEAREST : gl.LINEAR;
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, f);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, f);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      this.flags(kind, img);
    }

    flags(kind, img) {
      if (kind === "smile") this.hasSmile = !!img;
      if (kind === "blink") this.hasBlink = !!img;
      if (kind === "smile-flow") this.hasSF = img ? 1 : 0;
      if (kind === "detail") this.hasDet = img ? 1 : 0;
    }

    /** Smile motion strength (smile-flow-max) and eye outlines (lids: 40 numbers per frame, frame pixels). */
    setShape(smileFlowMax, lids) {
      this.sfMax = smileFlowMax;
      const cells = this.n * this.n;
      this.hasLids = !!(lids && lids.length === 40 * cells && lids.every(Number.isFinite));
      if (!this.hasLids) return;
      const px = new Uint8ClampedArray(40 * cells * 4);
      lids.forEach((v, i) => { const q = Math.max(0, Math.min(65535, Math.round(v * 16))); px[i * 4] = q >> 8; px[i * 4 + 1] = q & 255; px[i * 4 + 3] = 255; });
      this.setLayer("lids", new ImageData(px, 40, cells));
    }

    /**
     * Render one pose in the shared context and copy it into ctx (the portrait's own canvas).
     * x, y: position in the grid (0 … n-1, fractions allowed). box: blink strip [x y w h] in frame pixels.
     * The size of ctx's canvas is the output size: a small portrait is rendered small (much less GPU work).
     */
    draw(ctx, x, y, smileA, shut, box) {
      const gl = this.gl, max = this.n - 1, { cw, ch } = this;
      if (gl.isContextLost()) return;
      const cv = GL.canvas, ow = ctx.canvas.width, oh = ctx.canvas.height;
      if (cv.width < ow || cv.height < oh) { cv.width = Math.max(cv.width, ow); cv.height = Math.max(cv.height, oh); }
      gl.useProgram(GL.prog);
      gl.viewport(0, 0, ow, oh);  // bottom-left corner of the shared canvas
      SLOTS.forEach((k, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, this.tex[k]); });
      gl.uniform1f(this.u.n, this.n);
      gl.uniform2f(this.u.fScale, this.flowMax / cw, this.flowMax / ch);
      gl.uniform2f(this.u.uHalf, 0.5 / cw, 0.5 / ch);
      gl.uniform2f(this.u.sScale, this.sfMax / cw, this.sfMax / ch);
      gl.uniform1f(this.u.hasSF, this.hasSF);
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
      gl.uniform1f(this.u.sharp, this.hasLids && this.n % 2 === 1 && this.owner && num(this.owner, "sharp", 0) > 0 ? Math.min(2, Math.round(num(this.owner, "sharp", 0))) : 0);
      gl.uniform1f(this.u.shut, !this.hasLids && this.hasBlink && box && smileA < 0.01 ? shut : 0);
      gl.uniform1f(this.u.hasDet, this.hasDet && this.n % 2 === 1 ? 1 : 0);
      // frames made without a gaze (the browser slides the iris, body-gaze) take the detail in the eyes too; without
      // eye outlines the eyes cannot be left out, so the detail goes everywhere
      gl.uniform1f(this.u.detEyes, !this.hasLids || (this.owner && this.owner.opt("body-gaze") === "1") ? 1 : 0);
      if (box) gl.uniform4f(this.u.box, box[0] / this.cw, box[1] / this.ch, box[2] / this.cw, box[3] / this.ch);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      ctx.globalAlpha = 1;
      ctx.drawImage(cv, 0, cv.height - oh, ow, oh, 0, 0, ow, oh);
    }

    dispose() {
      GL.views.delete(this);
      for (const k of Object.keys(this.tex)) this.release(k);
    }
  }

  class LookingPortrait extends HTMLElement {
    static observedAttributes = ["manifest", "src", "grid", "alt", "poster", "ratio", "patch", "blink", "smile", "flow", "smile-flow", "lids", "morph", "blink-every", "breathe", "sharp", "body", "body-src", "mimik", "face", "video", "video-box", "detail", "detail-on"];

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
        video{position:absolute;z-index:3;display:block;object-fit:fill;opacity:0;transition:opacity .22s linear;pointer-events:none;
              left:var(--lpv-x,0%);top:var(--lpv-y,0%);width:var(--lpv-w,100%);height:var(--lpv-h,100%)}
        video.on{opacity:1}
      </style><canvas role="img"></canvas>`;
      this.canvas = root.querySelector("canvas");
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
      this.face = "smile";    // which face sits in the smile layer now: "smile" or a name from "mimik"
      this.faceImgs = {};     // loaded faces: name -> { img, flow } (or "loading")
      this.smileImgs = null;  // the smile's own pictures while another face uses its layer
      this.gesture = null;    // { key, until }: a face asked for by a script or a short one (wink)
      this.vid = null;        // video on a trigger: { state: "settle" | "play" | "out", t0 }
      this.showAt = 0;        // when to do the "show" reaction (the portrait came into view)
      this.addEventListener("click", () => {
        if (this.reacts()) this.reactTo("tap");
        else if (this.opt("video-on") === "click") this.playVideo("click");
      });
    }

    connectedCallback() {
      all.add(this);
      // visible: animate. near (one screen ahead): start loading the sprite.
      this.io = new IntersectionObserver((entries) => {
        const was = this.visible;
        for (const e of entries) this.visible = e.isIntersecting;
        if (this.visible && !was) this.showAt = performance.now() + 700;
        this.rectStamp = -1;
        if (this.visible) wake();
      });
      this.io.observe(this);
      this.nearIo = new IntersectionObserver(([e]) => {
        if (e.isIntersecting) { this.near = true; this.nearIo.disconnect(); this.load(); }
      }, { rootMargin: "100% 0px" });
      this.nearIo.observe(this);
      this.ro = new ResizeObserver(() => { this.rectStamp = -1; this.sized = false; this.drawn.x = NaN; wake(); });
      this.ro.observe(this);
      if (this.hasAttribute("manifest")) this.loadManifest(); else this.layout();
      if (this.img && this.extra.flow && !this.view) this.startFlow();  // moved in the page
      if (this.img) this.bodyCheck();
    }

    /** The element of this portrait's "look-here" selector that holds `el` (or null). */
    ownHere(el) {
      const sel = (this.opt("look-here") || "").trim();
      return sel ? closestSafe(el, sel) : null;
    }

    /** The element that pulls the gaze now: a hovered or focused data-look-here element, or one that "look-here" matches. */
    here() {
      if (lookHere) return lookHere;
      const sel = (this.opt("look-here") || "").trim();
      if (!sel) return null;
      if (this.hereStamp !== hereStamp || this.hereSel !== sel) {
        this.hereStamp = hereStamp; this.hereSel = sel;
        this.hereEl = closestSafe(focusEl, sel) || closestSafe(overEl, sel);
      }
      return this.hereEl && this.hereEl.isConnected ? this.hereEl : null;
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
        if (ex.detail) c.detail = file(ex.detail);
        if (m.mimik) {
          const f = {};
          for (const k in m.mimik) f[k] = { ...m.mimik[k], img: file(m.mimik[k].img), flow: file(m.mimik[k].flow) };
          c.mimik = JSON.stringify(f);
        }
        if (m.video && m.video.file) { c.video = file(m.video.file); if (m.crop && !m.poster) c["video-box"] = m.crop.join(" "); }
        if (m.body && m.body.meta) { c["body-src"] = file(m.body.meta); c["body-patch"] = (m.body.patch || [0, 0, 1, 1]).join(" "); c["body-gaze"] = m.body.gaze ? 1 : 0; }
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
      if (this.vid) { this.vid = null; const v = this.shadowRoot.querySelector("video"); if (v) { v.pause(); v.classList.remove("on"); } }
      this.stopFlow();  // frees its textures in the shared WebGL context
    }

    attributeChangedCallback(name) {
      if (name === "alt") this.canvas.setAttribute("aria-label", this.opt("alt") || "");
      else if (name === "manifest") { if (this.isConnected) this.loadManifest(); }
      else if (name === "blink-every") { if (this.extra.blink || this.view?.hasLids) this.planBlink(); }
      else if (name === "ratio" || name === "patch" || name === "poster") this.layout();
      else if (name === "blink" || name === "smile" || name === "flow" || name === "smile-flow" || name === "detail") { if (this.img) this.loadExtra(name); }
      else if (name === "detail-on") { if (this.img) this.loadExtra("detail"); }
      else if (name === "lids") { if (this.view) this.shapeView(); this.planBlink(); }
      else if (name === "breathe" || name === "face") wake();
      else if (name === "mimik") { this.faceImgs = {}; if (this.face !== "smile") this.setFace("smile", true); wake(); }
      else if (name === "video" || name === "video-box") this.videoEl(false);
      else if (name === "body" || name === "body-src") this.bodyCheck();
      else if (name === "sharp") { this.drawn.x = NaN; wake(); }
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
      loadImage(src, false, (img) => {
        if (this.loaded !== src) return;
        this.img = img; this.n = n;
        this.cw = Math.floor(img.naturalWidth / n);
        this.ch = Math.floor(img.naturalHeight / n);
        this.canvas.width = this.off.width = this.cw;
        this.canvas.height = this.off.height = this.ch;
        this.drawn.x = NaN; this.cell = null;
        this.draw(this.cur.x, this.cur.y, performance.now());
        this.setAttribute("data-ready", "");
        this.bodyCheck();
        this.loadExtra("flow"); this.loadExtra("blink"); this.loadExtra("smile"); this.loadExtra("smile-flow"); this.loadExtra("detail");
        this.preload();
        wake();
      }, () => console.warn("<looking-portrait> could not load", src));
    }

    /**
     * Body mode: when "body" is above 0 and the export has a body model, the extra code is loaded (once)
     * and takes over the picture: looking-portrait-body.js. Without it nothing here changes.
     */
    bodyCheck() {
      if (!(num(this, "body", 0) > 0) || !this.opt("body-src") || !this.img || !this.isConnected) return;
      const go = () => window.LookingPortraitBody && window.LookingPortraitBody.attach(this);
      if (window.LookingPortraitBody) return go();
      if (!SCRIPT) return;   // inline pages bring the body code along
      const url = new URL("looking-portrait-body.js?v=3", SCRIPT).href;
      let s = document.querySelector(`script[data-lp-body]`);
      if (!s) { s = document.createElement("script"); s.src = url; s.dataset.lpBody = ""; document.head.append(s); }
      s.addEventListener("load", go);
    }

    /** The faces of this export: name -> { img, flow, "flow-max", in, out, once }. */
    faces() {
      const t = this.opt("mimik") || "";
      if (t !== this.facesText) {
        this.facesText = t; this.facesObj = {};
        try { if (t) this.facesObj = JSON.parse(t) || {}; } catch (e) { console.warn("<looking-portrait> mimik is not JSON", e); }
      }
      return this.facesObj;
    }

    /** The reactions of this portrait: { action: reaction } from react="hover:smile click:zwinkern", or null. */
    reacts() {
      const t = (this.opt("react") || "").trim();
      if (t !== this.reactText) {
        this.reactText = t; this.reactObj = t ? {} : null;   // react="none": no reaction at all
        for (const pair of t.split(/[\s,;]+/)) {
          const [a, r] = pair.split(":");
          if (ACTIONS.includes(a) && r && r !== "none") this.reactObj[a] = r;
        }
      }
      return this.reactObj;
    }

    /** Do what is set for an action of the visitor ("click", "tap", "idle", …). True when something started. */
    reactTo(action) {
      const rx = this.reacts(), r = rx && rx[action];
      if (!r || !this.img || !this.visible) return false;
      const self = action === "click" || action === "tap";   // the visitor did it on purpose
      if (!self && (reduced.matches || this.vid)) return false;
      if (r === "video") return this.playVideo(self ? "click" : "hover");
      if (this.vid) return false;
      if (!self && this.gesture) return false;                // one thing at a time
      return this.mimik(r);
    }

    /** Loads what the page will use soon: the faces named by "face", "react" or data-lp-mimik elements, and the video. */
    preload() {
      const f = this.faces(), rx = this.reacts() || {}, want = new Set([this.opt("face")]);
      for (const a in rx) if (pointer.mouse || (a !== "idle" && a !== "leave")) want.add(rx[a]);
      for (const el of document.querySelectorAll("[data-lp-mimik]")) want.add(el.getAttribute("data-lp-mimik"));
      for (const k of want) if (k && f[k]) this.loadFace(k);
      const on = this.opt("video-on");
      if (this.opt("video") && (on === "hover" || on === "click" || want.has("video") || document.querySelector("[data-lp-video]"))) this.videoEl(true);
    }

    loadFace(key) {
      const f = this.faces()[key];
      if (!f || !f.img || this.faceImgs[key]) return;
      const got = { n: 0 }; this.faceImgs[key] = "loading";
      const done = (part) => (img) => {
        got[part] = img;
        if (++got.n === (f.flow ? 2 : 1) && this.faceImgs[key] === "loading") {
          this.faceImgs[key] = got;
          if (this.view) { warm(got.img); warm(got.flow); }  // on the GPU now: the change to this face will not stop the page
          wake();
        }
      };
      const fail = () => { console.warn("<looking-portrait> could not load the face", key); this.faceImgs[key] = "failed"; };  // not asked for again
      loadImage(f.img, true, done("img"), fail);
      if (f.flow) loadImage(f.flow, true, done("flow"), fail);
    }

    /** Puts a face into the smile layer (only while no face shows). False: its pictures are not there yet. */
    setFace(key, now) {
      if (key === this.face) return true;
      let imgs;
      if (key === "smile") imgs = this.smileImgs || {};
      else {
        imgs = this.faceImgs[key];
        if (!imgs || typeof imgs === "string") { this.loadFace(key); return false; }
      }
      // its pixels are not on the GPU any more and not unpacked: unpack them in the background first, then come back
      // (step() asks again on every frame). "now" = the caller cannot wait.
      if (this.view && !now) {
        let wait = false;
        for (const img of [imgs.img, imgs.flow]) if (img && img.lpBlob && !img.lpBmp && img.lpPrep !== false && !GL.texs.has(img)) { wait = true; prep(img).then(wake); }
        if (wait) return false;
      }
      if (key !== "smile" && this.face === "smile") this.smileImgs = { img: this.extra.smile, flow: this.extra["smile-flow"] };
      this.face = key;
      for (const [kind, img] of [["smile", imgs.img], ["smile-flow", imgs.flow]]) {
        if (img) this.extra[kind] = img; else delete this.extra[kind];
        if (this.view) {
          try { this.view.setLayer(kind, img || null); } catch (e) { console.warn("<looking-portrait> WebGL may not read the face", key, e); this.stopFlow(); }
        }
      }
      if (key === "smile") this.smileImgs = null;
      if (this.view) this.shapeView();
      this.drawn.x = NaN;
      return true;
    }

    /** Show a face once, now: portrait.mimik("zwinkern"). ms = how long it stays (default: its own time, or 1.5 s). */
    mimik(key, ms) {
      const f = this.faces()[key];
      if (key !== "smile" && !f) return false;
      this.loadFace(key);
      this.gesture = { key, hold: Number.isFinite(ms) ? ms : (f && f.once) || 1500, until: 0 };
      wake();
      return true;
    }

    /** The <video> for the trigger video, made when it is first needed (load = fetch it now). */
    videoEl(load) {
      const src = this.opt("video");
      let v = this.shadowRoot.querySelector("video");
      if (!src) { v?.remove(); return null; }
      if (!v) {
        if (!load) return null;
        v = document.createElement("video");
        v.muted = true; v.playsInline = true; v.preload = "auto"; v.setAttribute("aria-hidden", "true"); v.disablePictureInPicture = true;
        this.shadowRoot.append(v);
      }
      if (v.getAttribute("src") !== src) v.setAttribute("src", src);
      // a square portrait is a cut-out of the photo; the video shows the whole photo: lay it so the cut-out fits
      const b = (this.opt("video-box") || "").trim().split(/[\s,]+/).map(Number);
      const ok = b.length === 4 && b.every(Number.isFinite) && b[2] > 0 && b[3] > 0;
      const val = ok ? [-b[0] / b[2], -b[1] / b[3], 1 / b[2], 1 / b[3]] : [0, 0, 1, 1];
      ["--lpv-x", "--lpv-y", "--lpv-w", "--lpv-h"].forEach((k, i) => v.style.setProperty(k, `${val[i] * 100}%`));
      return v;
    }

    /**
     * Plays the video once inside the portrait: the head turns to the front (where the video starts), the video
     * fades in and plays, then the portrait is back. how: "click" (may have sound) or "hover".
     */
    playVideo(how) {
      if (this.vid || !this.img || !this.visible || !this.opt("video")) return false;
      if (how === "hover" && reduced.matches) return false;
      const v = this.videoEl(true);
      if (!v) return false;
      v.muted = !(how === "click" && this.opt("video-sound") === "1");
      this.vid = { state: "settle", t0: performance.now() };
      this.gesture = null;
      this.dispatchEvent(new CustomEvent("lp-video-start"));
      wake();
      return true;
    }

    videoStep(now) {
      const vid = this.vid, v = this.shadowRoot.querySelector("video");
      const end = () => {
        if (this.vid !== vid || vid.state === "out") return;
        vid.state = "out"; vid.t0 = performance.now();
        v?.classList.remove("on"); wake();
      };
      if (!v) { this.vid = null; return; }
      if (vid.state === "settle") {
        const calm = Math.hypot(this.cur.x, this.cur.y) < 0.03 && Math.hypot(this.vel.x, this.vel.y) < 0.08 && this.smileA < 0.01;
        if (!(calm && now - vid.t0 > 120) && now - vid.t0 < 2500) return;
        vid.state = "play"; vid.t0 = now;
        try { v.currentTime = 0; } catch {}
        const shown = () => { if (this.vid === vid && vid.state === "play") v.classList.add("on"); };
        v.onended = v.onerror = end;
        const p = v.play();
        if (p && p.then) p.then(shown, () => { v.muted = true; v.play().then(shown, end); });  // no sound allowed: play it silent
        else shown();
      } else if (vid.state === "play") {
        const max = (Number.isFinite(v.duration) ? v.duration : 30) * 1000 + 4000;
        if (now - vid.t0 > max) end();
      } else if (now - vid.t0 > 260) {
        v.pause(); this.vid = null;
        this.dispatchEvent(new CustomEvent("lp-video-end"));
      }
    }

    /** Extra sprites (blink strip, smile frames) load after the main sprite, with low priority. */
    loadExtra(kind) {
      let src = this.opt(kind);
      // the detail picture makes the canvas up to 4x as big: not for phones, computers with little memory and browsers
      // that draw WebGL without a graphics card (detail-on="always" switches it on there too)
      if (kind === "detail" && this.getAttribute("detail-on") !== "always" && ((navigator.deviceMemory || 8) <= 4 || matchMedia("(max-width: 760px)").matches || softGL())) src = null;
      if (kind === "detail") this.detailSrc = null;
      if (this.face !== "smile" && (kind === "smile" || kind === "smile-flow")) this.setFace("smile", true);  // the layer is the smile's again
      delete this.extra[kind];
      if (kind === "blink") clearTimeout(this.blinkTimer);
      if (kind === "flow") this.stopFlow();
      if (!src) return;
      loadImage(src, true, (img) => {
        if (this.opt(kind) !== src) return;
        if (kind === "detail") img = this.fitDetail(img);
        this.extra[kind] = img;
        if (kind === "detail") this.sized = false;
        if (kind === "flow") this.startFlow();
        else if (this.view) {
          try { this.view.setLayer(kind, img); } catch (e) { console.warn("<looking-portrait> WebGL may not read", src, e); this.stopFlow(); }
        }
        this.drawn.x = NaN; wake();
        if (kind === "blink") this.planBlink();
      }, () => console.warn("<looking-portrait> could not load", src));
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
      ctx.drawImage(pic(this.img), c * cw, r * ch, cw, ch, 0, 0, cw, ch);
    }

    /** One frame with its extras: smile laid over the face, blink strip over the eyes. */
    cellTo(ctx, [r, c], shut) {
      ctx.globalAlpha = 1;
      this.frame(ctx, r, c);
      const smile = this.extra.smile;
      if (smile && this.smileA > 0.01) {
        const { cw, ch } = this;
        ctx.globalAlpha = this.smileA;
        ctx.drawImage(pic(smile), c * cw, r * ch, cw, ch, 0, 0, cw, ch);
        ctx.globalAlpha = 1;
      }
      const blink = this.extra.blink;
      if (blink && shut > 0.01 && this.smileA < 0.01) {
        const [x, y, w, h] = (this.opt("blink-box") || "").trim().split(/[\s,]+/).map(Number);
        // the strip may be stored smaller than it is drawn
        const sw = blink.naturalWidth / this.n, sh = blink.naturalHeight / this.n;
        if ([x, y, w, h].every(Number.isFinite)) {
          ctx.globalAlpha = shut;
          ctx.drawImage(pic(blink), c * sw, r * sh, sw, sh, x, y, w, h);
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
        this.view = new FlowView(this, this.img, this.extra.flow, this.n,
                                 num(this, "flow-max", 0), this.cw, this.ch);
      } catch (e) {
        console.warn("<looking-portrait> no WebGL, using cross-fade", e);
        this.view = null;
        return;
      }
      for (const k of ["smile", "blink", "smile-flow", "detail"]) if (this.extra[k]) this.view.setLayer(k, this.extra[k]);
      this.shapeView();
      if (this.view.hasLids) this.planBlink();
      this.sized = false; this.drawn.x = NaN; wake();
      // Without a poster the sprite itself is the CSS background while it loads. Now the canvas covers it:
      // take it away, or the browser keeps a second unpacked copy of the whole sprite for it.
      const src = this.loaded;
      if (!this.opt("poster")) setTimeout(() => { if (this.view && this.loaded === src && !this.opt("poster")) this.style.backgroundImage = "none"; }, 800);
    }

    /**
     * Flow mode renders only as many pixels as the screen shows (×1.5 so it stays crisp when shrunk):
     * a 120 px card does not compute a 720 px frame. Never bigger than one frame of the sprite.
     */
    /**
     * The detail picture (attribute detail: the middle frame in the size of the photo) is made as small as the screen
     * needs it: a picture read at half its size flickers when it moves, and a small one costs less memory.
     * Never smaller than a frame, never bigger than the file.
     */
    fitDetail(img) {
      this.detailSrc = img;
      const w = this.detailPx || this.canvas.getBoundingClientRect().width * (devicePixelRatio || 1), W = img.naturalWidth, H = img.naturalHeight;
      const tw = Math.round(Math.max(this.cw, Math.min(W, w || W)));
      const c = document.createElement("canvas");
      c.width = tw; c.height = Math.round(tw * H / W);
      const x = c.getContext("2d");
      x.imageSmoothingQuality = "high";
      x.drawImage(pic(img), 0, 0, c.width, c.height);
      return c;
    }

    /**
     * The body model puts the picture of this canvas into its own photo, in a part that is `px` wide there. With a
     * detail picture the canvas gets exactly that width, so the picture goes in pixel for pixel (not scaled again).
     */
    setDetailWidth(px) {
      if (!(px > 0) || this.detailPx === px) return;
      this.detailPx = px;
      if (!this.detailSrc || !this.extra.detail || this.extra.detail.width === Math.round(Math.max(this.cw, Math.min(this.detailSrc.naturalWidth, px)))) return;
      const c = this.extra.detail = this.fitDetail(this.detailSrc);
      if (this.view) { try { this.view.setLayer("detail", c); } catch (e) { this.stopFlow(); } }
      this.sized = false; this.drawn.x = NaN; wake();
    }

    fitCanvas() {
      this.sized = true;
      const { cw, ch } = this, w = this.canvas.getBoundingClientRect().width, det = this.view && this.view.hasDet && this.extra.detail;
      // with a detail picture the canvas is as big as that picture: at rest every pixel of it is shown as it is
      const f = det ? det.width / cw : w > 0 ? Math.min(1, (w * (devicePixelRatio || 1) * 1.5) / cw) : 1;
      const ow = Math.max(1, Math.round(cw * f)), oh = Math.max(1, Math.round(ch * f));
      if (this.canvas.width !== ow || this.canvas.height !== oh) { this.canvas.width = ow; this.canvas.height = oh; }
    }

    shapeView() {
      const lids = (this.opt("lids") || "").trim().split(/[\s,]+/).map(Number);
      const f = this.face !== "smile" && this.faces()[this.face];
      this.view.setShape(f ? Number(f["flow-max"]) || 0 : num(this, "smile-flow-max", 0), lids);
    }

    stopFlow() {
      if (!this.view) return;
      this.view.dispose();
      this.view = null;
      this.canvas.width = this.cw; this.canvas.height = this.ch;
      this.drawn.x = NaN; wake();
    }

    draw(gx, gy, now) {
      const n = this.n, max = n - 1;
      const x = (gx + 1) / 2 * max, y = (gy + 1) / 2 * max;
      if (this.view) {
        this.drawn.x = gx; this.drawn.y = gy;
        if (!this.sized) this.fitCanvas();
        const box = (this.opt("blink-box") || "").trim().split(/[\s,]+/).map(Number);
        return this.view.draw(this.ctx, x, y, this.smileA, blinkAt(now - this.blinkT0, num(this, "blink-ms")),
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
      const sel = this.opt("look-at"), lookHere = this.here();   // from here on: this portrait's own "look here" element
      if (this.vid) this.videoStep(now);
      const hold = !!this.vid;  // the video starts at the photo's own pose: look straight while it runs
      let idleSpot = null;
      if (idle && sel && !lookHere) { try { idleSpot = document.querySelector(sel); } catch { /* a wrong selector: look to the front */ } }
      const spot = hold ? null : lookHere || idleSpot;
      const reachPx = Math.max(innerWidth, innerHeight) * num(this, "reach");
      const range = Math.min(1, Math.max(0.05, num(this, "range")));
      let goal = null;
      if (hold) this.target = { x: 0, y: 0 };
      else if (spot) {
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

      // before the video the head goes to the front a bit quicker than a slow setting would (never slower than 0.1)
      const ease = Math.min(1, Math.max(hold ? 0.1 : 0.01, num(this, "ease")));
      const snap = reduced.matches || ease >= 0.99;
      const t = this.target, a = this.aim, cur = this.cur, v = this.vel;
      if (snap) {
        a.x = cur.x = t.x; a.y = cur.y = t.y; v.x = v.y = 0;
      } else {
        // 1) smooth: a calm copy of the target, so a shaky hand does not shake the head
        const sm = hold ? 0 : Math.min(0.95, Math.max(0, num(this, "smooth")));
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
      const br = reduced.matches || hold ? 0 : Math.min(1, Math.max(0, num(this, "breathe")));
      let show = cur;
      if (br > 0) {
        const calm = 1 - Math.min(1, Math.hypot(v.x, v.y) / 0.6);
        this.calm = (this.calm ?? 0) + (calm - (this.calm ?? 0)) * Math.min(1, dt / 600);
        const s = now / 1000, amp = 0.05 * br * this.calm;
        show = { x: clamp(cur.x + amp * Math.sin(s * 2 * Math.PI / 6.1)),
                 y: clamp(cur.y + amp * 0.7 * Math.sin(s * 2 * Math.PI / 4.3 + 1.3)) };
      }

      // smile: on hover of a data-look-here element (default), near the face, both, always or never
      const rx = this.reacts();
      const so = this.opt("smile-on") || DEFAULTS["smile-on"];
      const on = rx && so !== "always" ? "never" : so;   // with reactions only "always" still counts (an editor shows the smile)
      let want = false;
      if (on === "always") want = true;
      else if (on === "hover") want = !!lookHere;
      else if (on === "both" && lookHere) want = true;
      else if ((on === "near" || on === "both") && pointer.inside && !idle) {
        const e = this.eyes(); want = Math.hypot(pointer.x - e.x, pointer.y - e.y) < this.rect.width * 0.25;
      }
      // which face: one asked for by a script or a button (data-lp-mimik) wins, else the smile rule shows "face"
      const faces = this.faces(), short = (k) => faces[k] && faces[k].once;
      const start = (k) => { this.gesture = { key: k, hold: faces[k].once, until: 0 }; };
      const mk = mimikHere ? mimikHere.getAttribute("data-lp-mimik") : null;
      if (mimikHere !== this.mimikEl) { this.mimikEl = mimikHere; if (short(mk)) start(mk); }
      let fk = this.opt("face"), ruleKey = fk && faces[fk] ? fk : "smile";
      if (rx) {
        // reactions: "hover" and "near" hold a face while they last (a short face or the video starts once);
        // the other actions start their reaction once, at the moment they happen
        const known = (k) => k === "smile" || k === "video" || !!faces[k];
        let nearNow = false;
        if (rx.near && pointer.inside && !idle) { const e = this.eyes(); nearNow = Math.hypot(pointer.x - e.x, pointer.y - e.y) < this.rect.width * 0.25; }
        const held = rx.hover && lookHere && known(rx.hover) ? "hover" : nearNow && known(rx.near) ? "near" : "";
        if (held !== this.heldOld) {
          this.heldOld = held;
          if (held && rx[held] === "video") this.playVideo("hover");
          else if (held && short(rx[held])) start(rx[held]);
        }
        if (held && rx[held] !== "video") { want = true; ruleKey = rx[held]; }
        if (this.showAt && now >= this.showAt) {
          // a face that is still loading (slow line): wait for it, up to 15 s, so the greeting is not lost
          // (and for the smile's own pictures: when they arrive they take their layer back, that would cut the face off)
          const k = rx.show, got = this.faceImgs[k];
          const own = ["smile", "smile-flow"].every((x) => !this.opt(x) || this.extra[x]);
          if (now - this.showAt < 15000 && ((faces[k] && typeof got !== "object" && got !== "failed") || !own)) { if (faces[k]) this.loadFace(k); }
          else { this.showAt = 0; this.reactTo("show"); }
        }
        const still = pointer.inside && idle;
        if (still !== this.stillOld) { this.stillOld = still; if (still) this.reactTo("idle"); }
        const gone = !pointer.inside && pointer.t > -Infinity;
        if (gone !== this.goneOld) { this.goneOld = gone; if (gone) this.reactTo("leave"); }
      } else {
        if (want !== this.wantOld) { this.wantOld = want; if (want && short(ruleKey)) start(ruleKey); }
        if (this.opt("video-on") === "hover" && lookHere !== this.hoverOld) { this.hoverOld = lookHere; if (lookHere) this.playVideo("hover"); }
      }
      let key = null;
      const g = this.gesture;
      if (hold) key = null;
      else if (g) key = g.key;
      else if (mk && (mk === "smile" || faces[mk]) && !short(mk)) key = mk;
      else if (want && !short(ruleKey)) key = ruleKey;
      if (key && key !== this.face && this.smileA <= 0.001) this.setFace(key);
      const shown = key && key === this.face && this.extra.smile;
      if (g) {  // a gesture holds for its time once it is fully there, then goes
        if (shown && !g.until && this.smileA >= 0.99) g.until = now + g.hold;
        if ((g.until && now >= g.until) || (!g.until && now - (g.t0 ??= now) > 6000)) { this.gesture = null; key = null; }
      }
      const fc = this.face !== "smile" ? faces[this.face] : null;
      const smileGoal = shown && key ? (fc ? 1 : Math.min(1, Math.max(0, num(this, "smile-max")))) : 0;
      const smileOld = this.smileA;
      const tIn = (fc && fc.in) || num(this, "smile-in"), tOut = (fc && fc.out) || num(this, "smile-out");
      if (reduced.matches) this.smileA = smileGoal;
      else if (smileGoal > this.smileA) this.smileA = Math.min(smileGoal, this.smileA + dt / Math.max(1, tIn));
      else this.smileA = Math.max(smileGoal, this.smileA - dt / Math.max(1, tOut));

      const blinkMs = num(this, "blink-ms");
      const blinking = now - this.blinkT0 < blinkMs + 40;
      const fading = now - this.fadeT0 < num(this, "fade-ms") + 20;
      const moved = !(Math.abs(show.x - this.drawn.x) < 5e-4 && Math.abs(show.y - this.drawn.y) < 5e-4);
      const anim = fading || blinking || this.smileA !== smileOld || this.blinkDrawn !== blinking;
      if (moved || anim) this.draw(show.x, show.y, now);
      this.blinkDrawn = now - this.blinkT0 < blinkMs;
      const settling = Math.hypot(t.x - cur.x, t.y - cur.y) > 1e-3 || Math.hypot(v.x, v.y) > 1e-3;
      const faceBusy = !!this.gesture || (rx && !!this.showAt) || (key && key !== this.face && this.faceImgs[key] !== "failed") || !!this.vid;  // waiting for a face to load or to change
      return moved || anim || settling || br > 0 || faceBusy || (idle && !spot && Math.hypot(t.x, t.y) > 1e-3);
    }
  }

  customElements.define("looking-portrait", LookingPortrait);
})();
