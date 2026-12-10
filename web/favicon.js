/*
 * The tab icon of the editor pages: the red face of the web site, alive.
 *   - the eyes roll slowly in a circle
 *   - while something is being made (a portrait, a video): a ring around the face shows how far it is,
 *     the eyes roll faster, and the tab title starts with the per cent
 *   - when it is done: a green tick and «✓» in the title, until the person looks at the tab
 *
 * Add to a page:  <link rel="icon" href="favicon.svg" type="image/svg+xml">  <script src="favicon.js" defer></script>
 * It listens to the window event "lp-jobs" (detail = the /api/jobs answer; sent by jobs-status.js and einfach.html).
 * Browsers that do not show a changing icon (Safari) keep favicon.svg; the title still changes.
 */
(() => {
  const S = 64, c = document.createElement("canvas");
  c.width = c.height = S;
  const g = c.getContext("2d");
  if (!g) return;
  let link = document.querySelector('link[rel~="icon"]');
  if (!link) { link = document.createElement("link"); link.rel = "icon"; document.head.append(link); }
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const RED = "#d9472b", INK = "#1b1a1f", GREEN = "#2f9e62";

  let work = null;        // { pct: 0…1, queued: bool } while something is made
  let end = null;         // "ok" | "bad" after it ended, until the person sees the tab
  let angle = 0, last = "", lastT = performance.now(), timer = 0;
  const seen = new Set();
  let title = document.title, ours = "";

  function draw() {
    g.clearRect(0, 0, S, S);
    const ring = !!work, R = ring ? 23 : 30, k = R / 30;
    if (ring) {
      g.lineWidth = 7; g.lineCap = "round";
      g.strokeStyle = "rgba(120,120,120,.35)";
      g.beginPath(); g.arc(32, 32, 28, 0, 7); g.stroke();
      g.strokeStyle = GREEN;
      const p = work.queued ? 0.08 : Math.max(0.04, work.pct), a0 = work.queued ? angle : -Math.PI / 2;
      g.beginPath(); g.arc(32, 32, 28, a0, a0 + p * 2 * Math.PI); g.stroke();
    }
    g.fillStyle = RED;
    g.beginPath(); g.arc(32, 32, R, 0, 7); g.fill();
    const ex = 9 * k, ey = 32 - 4 * k, er = 6.6 * k, pr = 3.3 * k, pd = 2.9 * k;
    for (const s of [-1, 1]) {
      g.fillStyle = "#fff";
      g.beginPath(); g.arc(32 + s * ex, ey, er, 0, 7); g.fill();
      g.fillStyle = INK;
      g.beginPath(); g.arc(32 + s * ex + Math.cos(angle) * pd, ey + Math.sin(angle) * pd, pr, 0, 7); g.fill();
    }
    g.strokeStyle = "#fff"; g.lineWidth = 3.6 * k; g.lineCap = "round";
    g.beginPath();
    if (end === "bad") g.arc(32, 32 + 19 * k, 9 * k, Math.PI * 1.2, Math.PI * 1.8);      // a sad mouth
    else g.arc(32, 32 + 3 * k, (end ? 13 : 11) * k, Math.PI * 0.22, Math.PI * 0.78);     // the smile
    g.stroke();
    if (end) {
      g.fillStyle = end === "ok" ? GREEN : INK;
      g.beginPath(); g.arc(49, 49, 14, 0, 7); g.fill();
      g.strokeStyle = "#fff"; g.lineWidth = 4.5; g.lineJoin = "round";
      g.beginPath();
      if (end === "ok") { g.moveTo(42, 49); g.lineTo(47, 54); g.lineTo(56, 43); }
      else { g.moveTo(49, 41); g.lineTo(49, 51); g.moveTo(49, 56.5); g.lineTo(49, 57); }
      g.stroke();
    }
    link.type = "image/png";
    link.href = c.toDataURL("image/png");
  }

  function setTitle() {
    if (document.title !== ours) title = document.title;   // the page changed its own title: keep that one
    const pre = work ? (work.queued ? "⏳ " : `${Math.round(work.pct * 100)} % · `) : end === "ok" ? "✓ " : end === "bad" ? "⚠ " : "";
    ours = pre + title;
    if (document.title !== ours) document.title = ours;
  }

  function tick() {
    const now = performance.now(), dt = Math.min(1500, now - lastT) / 1000;
    lastT = now;
    // one turn of the eyes: 7 s at rest, 1.6 s while working; in a hidden tab the browser only lets us draw once a second
    if (!calm.matches) angle = (angle + dt * 2 * Math.PI / (work ? 1.6 : 7)) % (2 * Math.PI);
    else angle = Math.PI * 0.2;
    const key = [Math.round(angle * 24 / (2 * Math.PI)), work ? Math.round(work.pct * 50) + (work.queued ? "q" : "") : "", end].join("|");
    if (key !== last) { last = key; draw(); }
    setTitle();
  }
  function run() {
    clearInterval(timer);
    // at rest and not seen (hidden tab): one picture a second is enough; calm motion asked for: only when something changes
    timer = setInterval(tick, calm.matches ? 1000 : document.hidden ? 1000 : work ? 90 : 140);
    tick();
  }

  addEventListener("lp-jobs", (e) => {
    const jobs = (e.detail && e.detail.jobs) || [];
    const act = jobs.filter((j) => j.state === "queued" || j.state === "running");
    for (const id of [...seen]) if (!act.some((j) => j.id === id)) {
      seen.delete(id);
      const j = jobs.find((x) => x.id === id);
      if (j && (j.state === "done" || j.state === "error") && !act.length) { end = j.state === "done" ? "ok" : "bad"; if (!document.hidden) setTimeout(() => { end = null; tick(); }, 6000); }
    }
    for (const j of act) seen.add(j.id);
    const was = !!work;
    if (act.length) {
      const j = act.find((x) => x.state === "running");
      work = j ? { pct: Math.min(1, Math.max(0, j.progress || 0)), queued: false } : { pct: 0, queued: true };
      end = null;
    } else work = null;
    if (was !== !!work) run(); else tick();
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && end) setTimeout(() => { end = null; tick(); }, 4000);   // seen: the tick goes away
    run();
  });
  calm.addEventListener?.("change", run);
  run();
})();
