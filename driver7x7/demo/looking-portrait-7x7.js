// Looking Portrait 7x7 – Demo-Modul (ES-Modul, keine Abhängigkeiten).
// Benutzung: mount(element, { framesUrl, alt, reach, tau, hysteresis, onMeta })

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

export function mount(el, options = {}) {
  const opt = Object.assign({
    framesUrl: 'assets/frames.json',
    alt: 'Porträt',
    reach: null,        // Reichweite in px; null = 0.4 * max(Fensterbreite, Fensterhöhe)
    reachFactor: 0.4,
    tau: 0.12,          // Zeitkonstante in s (ca. 350 ms bis ruhig, sanft)
    hysteresis: 0.6,
    concurrency: 6,
    onMeta: null,
  }, options);

  const debug = { current: { x: 3, y: 3 }, target: { x: 3, y: 3 }, loaded: 0, redraws: 0, mode: 'init' };
  window.__lp7 = debug;

  const mq = (q) => window.matchMedia && window.matchMedia(q).matches;
  const staticOnly = mq('(prefers-reduced-motion: reduce)') || mq('(hover: none)') || mq('(pointer: coarse)');

  let img = el.querySelector('img');
  if (!img) { img = document.createElement('img'); el.appendChild(img); }
  if (opt.alt) img.alt = opt.alt;

  let destroyed = false;
  const cleanups = [];

  const ready = (async () => {
    let meta;
    try {
      const res = await fetch(opt.framesUrl);
      meta = await res.json();
    } catch (e) {
      debug.mode = 'error';
      return null;
    }
    if (destroyed) return meta;
    const base = new URL(opt.framesUrl, document.baseURI);
    const cols = meta.cols || 7, rows = meta.rows || 7;
    const [nxc, nyc] = meta.neutral || [3, 3];
    if (meta.width && meta.height) el.style.aspectRatio = `${meta.width} / ${meta.height}`;
    if (meta.alt && !options.alt) img.alt = meta.alt;
    if (opt.onMeta) opt.onMeta(meta);

    const urls = new Map();
    for (const f of meta.frames) urls.set(f.x + ',' + f.y, new URL(f.file, base).href);

    if (staticOnly) { debug.mode = 'static'; return meta; }
    debug.mode = 'animated';

    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    canvas.width = meta.width || 768;
    canvas.height = meta.height || 1024;
    el.appendChild(canvas);
    const ctx = canvas.getContext('2d');

    const frames = new Map(); // "x,y" -> decoded Image
    let shown = null;

    function loadFrame(key) {
      return new Promise((resolve) => {
        const im = new Image();
        im.decoding = 'async';
        im.src = urls.get(key);
        const done = () => { frames.set(key, im); debug.loaded = frames.size; resolve(); };
        if (im.decode) im.decode().then(done, () => resolve()); else { im.onload = done; im.onerror = () => resolve(); }
      });
    }

    // Zelle = angezeigter Rasterpunkt (mit Hysterese), Pose = kontinuierlich
    const pose = { x: nxc, y: nyc };
    const cell = { x: nxc, y: nyc };
    const target = debug.target;
    target.x = nxc; target.y = nyc;

    function render() {
      // Frame not loaded yet: the last shown image stays (render() runs again when it arrives).
      const key = cell.x + ',' + cell.y;
      if (key === shown || !frames.has(key)) return;
      ctx.drawImage(frames.get(key), 0, 0, canvas.width, canvas.height);
      shown = key;
      const [x, y] = key.split(',').map(Number);
      debug.current.x = x; debug.current.y = y;
      debug.redraws++;
    }

    let raf = 0, last = 0;
    function step(now) {
      raf = 0;
      const dt = Math.min(0.1, Math.max(0, (now - last) / 1000));
      last = now;
      const k = 1 - Math.exp(-dt / opt.tau);
      pose.x += (target.x - pose.x) * k;
      pose.y += (target.y - pose.y) * k;
      const settled = Math.abs(target.x - pose.x) < 0.005 && Math.abs(target.y - pose.y) < 0.005;
      if (settled) { pose.x = target.x; pose.y = target.y; }
      for (const a of ['x', 'y']) {
        if (Math.abs(pose[a] - cell[a]) > opt.hysteresis) cell[a] = clamp(Math.round(pose[a]), 0, (a === 'x' ? cols : rows) - 1);
      }
      render();
      if (!settled) raf = requestAnimationFrame(step);
    }
    function kick() {
      if (!raf) { last = performance.now(); raf = requestAnimationFrame(step); }
    }

    function setTargetFromMouse(e) {
      const r = el.getBoundingClientRect();
      const R = opt.reach || opt.reachFactor * Math.max(window.innerWidth, window.innerHeight);
      const nx = clamp((e.clientX - (r.left + r.width / 2)) / R, -1, 1);
      const ny = clamp((e.clientY - (r.top + r.height / 2)) / R, -1, 1);
      target.x = nxc + (cols - 1) / 2 * nx;
      target.y = nyc + (rows - 1) / 2 * ny;
      kick();
    }
    function recenter() { target.x = nxc; target.y = nyc; kick(); }

    const on = (t, ev, fn, o) => { t.addEventListener(ev, fn, o); cleanups.push(() => t.removeEventListener(ev, fn, o)); };
    on(window, 'pointermove', (e) => { if (e.pointerType === 'mouse') setTargetFromMouse(e); }, { passive: true });
    on(document, 'mouseleave', recenter);
    on(document.documentElement, 'mouseleave', recenter);
    on(document, 'mouseout', (e) => { if (!e.relatedTarget) recenter(); });
    on(window, 'pointerout', (e) => { if (!e.relatedTarget && e.pointerType === 'mouse') recenter(); });
    on(window, 'blur', recenter);

    // Neutral zuerst, dann der Rest von der Mitte nach aussen
    await loadFrame(nxc + ',' + nyc);
    render();
    const rest = [...urls.keys()].filter((k) => k !== nxc + ',' + nyc).sort((a, b) => {
      const d = (k) => { const [x, y] = k.split(',').map(Number); return (x - nxc) ** 2 + (y - nyc) ** 2; };
      return d(a) - d(b);
    });
    let i = 0;
    const worker = async () => {
      while (i < rest.length && !destroyed) {
        await loadFrame(rest[i++]);
        render();
      }
    };
    await Promise.all(Array.from({ length: opt.concurrency }, worker));
    return meta;
  })();

  return {
    ready,
    destroy() { destroyed = true; cleanups.forEach((f) => f()); },
  };
}
