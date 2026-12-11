/*
 * Status of all renders, in the header of every editor page.
 * Shows a pill (what runs now, how far, the GPU) and on click a panel: every job with progress, stop, log;
 * the GPU (on / waiting for the next job / cost) and the GPU settings.
 * Pages listen to window event "lp-jobs" (detail = /api/jobs answer) and can call LPJobs.refresh() after starting a job.
 */
(() => {
  const header = document.querySelector("header");
  if (!header) return;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const mmss = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} Min.` : s >= 60 ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")} Min.` : `${Math.max(0, Math.floor(s))} s`);
  const usd = (v) => (v == null ? "" : v < 0.995 ? `${Math.max(1, Math.round(v * 100))} Rp.` : `${v.toFixed(2)} USD`);

  const css = document.createElement("style");
  css.textContent = `
.lpjobs{position:relative}
.lpjobs-pill{display:inline-flex;align-items:center;gap:.5rem;border:1px solid var(--line);background:var(--panel);color:inherit;border-radius:999px;padding:.35rem .8rem .35rem .65rem;cursor:pointer;font:inherit;font-size:.88rem;max-width:min(40vw,440px)}
.lpjobs-pill:hover{border-color:var(--muted)}
.lpjobs-pill .txt{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lpjobs-pill .dot{width:.6rem;height:.6rem;border-radius:50%;background:var(--muted);flex:none}
.lpjobs-pill.run .dot{background:var(--accent);animation:lpjpulse 1.2s ease-in-out infinite}
.lpjobs-pill.err .dot{background:#d0402b}
.lpjobs-pill.ok .dot{background:var(--ok)}
.lpjobs-pill .mini{width:54px;height:5px;border-radius:99px;background:var(--line);overflow:hidden;flex:none}
.lpjobs-pill .mini i{display:block;height:100%;background:var(--accent);transition:width .4s}
.lpjobs-pill .gpu{font-size:.75rem;font-weight:650;border-radius:99px;padding:.05rem .45rem;background:var(--accent);color:var(--accent-ink);flex:none}
.lpjobs-pill .gpu.idle{background:var(--line);color:var(--ink)}
@keyframes lpjpulse{50%{opacity:.35}}
.lpjobs-panel{position:absolute;right:0;top:calc(100% + 8px);width:min(440px,calc(100vw - 24px));max-height:calc(100vh - 90px);overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:14px;box-shadow:0 12px 40px -12px rgba(0,0,0,.35);padding:14px;z-index:50;font-size:.9rem}
.lpjobs-panel h3{font-size:.8rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:.2rem 0 .5rem}
.lpjobs-panel h3:not(:first-child){margin-top:1rem}
.lpj{border:1px solid var(--line);border-radius:10px;padding:.55rem .7rem;margin:.4rem 0}
.lpj.running{border-color:var(--accent)}
.lpj .top{display:flex;gap:.5rem;align-items:baseline}
.lpj .top b{flex:1;font-weight:650;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lpj .tag{font-size:.72rem;border:1px solid var(--line);border-radius:99px;padding:0 .45rem;color:var(--muted);white-space:nowrap}
.lpj .tag.gpu{border-color:var(--accent);color:var(--accent)}
.lpj .st{color:var(--muted);font-size:.85rem;margin-top:.15rem}
.lpj .st.err{color:#d0402b}.lpj .st.ok{color:var(--ok)}
.lpj .bar{height:5px;background:var(--line);border-radius:99px;overflow:hidden;margin-top:.4rem}
.lpj .bar i{display:block;height:100%;background:var(--accent);transition:width .4s}
.lpj .act{display:flex;gap:6px;margin-top:.4rem;flex-wrap:wrap}
.lpj .act button,.lpj .act a,.lpjobs-panel .lpbtn{font:inherit;font-size:.8rem;border:1px solid var(--line);background:var(--panel);color:inherit;border-radius:7px;padding:.15rem .5rem;cursor:pointer;text-decoration:none}
.lpj pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:.4rem;font:11px/1.35 ui-monospace,Menlo,monospace;max-height:160px;overflow:auto;white-space:pre-wrap;margin:.4rem 0 0}
.lpjobs-panel .lpj-empty{color:var(--muted);margin:.3rem 0}
.lpjobs-panel .gbox{background:var(--bg);border-radius:10px;padding:.6rem .7rem}
.lpjobs-panel .gbox p{margin:.15rem 0}
.lpjobs-panel label.set{display:flex;justify-content:space-between;align-items:center;gap:.6rem;margin:.45rem 0}
.lpjobs-panel label.set select{font:inherit;font-size:.85rem;border:1px solid var(--line);border-radius:7px;padding:.15rem .3rem;background:var(--panel);color:inherit}
.lpjobs-panel small{color:var(--muted);display:block;line-height:1.35}
.lpme{display:inline-flex;align-items:center;gap:.4rem;font-size:.85rem;color:var(--muted)}
.lpme a{color:inherit}
.lpme .who{max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.lpview{position:sticky;top:0;z-index:60;background:var(--accent);color:var(--accent-ink);text-align:center;padding:.4rem .8rem;font-size:.9rem}
.lpview button{font:inherit;font-size:.85rem;margin-left:.6rem;border:0;border-radius:7px;padding:.15rem .6rem;cursor:pointer;background:var(--accent-ink);color:var(--accent)}
@media (max-width:700px){.lpme .who{display:none}.lpjobs-pill .mini{display:none}.lpjobs-pill{max-width:60vw}}
`;
  document.head.appendChild(css);

  const box = document.createElement("div");
  box.className = "lpjobs";
  box.innerHTML = `<button class="lpjobs-pill" type="button" aria-expanded="false" aria-haspopup="true" title="Alle Aufträge">
      <span class="dot"></span><span class="txt">Aufträge …</span><span class="mini hidden"><i></i></span><span class="gpu hidden"></span></button>
    <div class="lpjobs-panel hidden" role="dialog" aria-label="Aufträge"></div>`;
  const grow = header.querySelector(".grow");
  if (grow) grow.after(box); else header.appendChild(box);
  const pill = box.querySelector(".lpjobs-pill"), panel = box.querySelector(".lpjobs-panel");

  // who is logged in: name, «Konten» for the admin, «Abmelden» (when the page has none), banner when the admin works as a friend
  const meBox = document.createElement("span");
  meBox.className = "lpme hidden";
  box.after(meBox);
  const banner = document.createElement("div");
  banner.className = "lpview hidden";
  document.body.prepend(banner);
  let meKey = "";
  function drawMe(me) {
    const key = JSON.stringify(me || null);
    if (!me || key === meKey) return;
    meKey = key;
    const hasLogout = !!document.getElementById("logoutBtn");
    const who = me.admin ? (me.email || "Admin") : (me.name || me.email);
    meBox.innerHTML = `${me.auth || me.email ? `<span class="who" title="${esc(me.email)}">${esc(who)}</span>` : ""}
      ${me.admin ? `<a href="accounts.html">Konten</a><a href="support.html">Support</a><a href="stats.html">Statistik</a>` : ""}
      ${me.auth && !hasLogout ? `<a href="/logout">Abmelden</a>` : ""}`;
    meBox.classList.toggle("hidden", !meBox.textContent.trim());
    banner.classList.toggle("hidden", !me.viewing);
    if (me.viewing) {
      banner.innerHTML = `Du arbeitest im Konto von <b>${esc(me.viewing.name || me.viewing.email)}</b>. Du siehst und änderst diese Portraits. <button type="button">Zurück zu meinen</button>`;
      banner.querySelector("button").onclick = async () => {
        await fetch("/api/view", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ id: null }) });
        location.reload();
      };
    }
  }

  let data = null, timer = 0, open = false, settings = null;
  const openLogs = new Set();
  const baseTitle = document.title;

  pill.onclick = () => { open = !open; panel.classList.toggle("hidden", !open); pill.setAttribute("aria-expanded", open); if (open) { draw(); if (data?.me?.admin !== false) loadSettings(); } };
  document.addEventListener("click", (e) => { if (open && !box.contains(e.target)) pill.click(); });
  document.addEventListener("keydown", (e) => { if (open && e.key === "Escape") pill.click(); });

  async function loadSettings() {
    try { settings = await (await fetch("/api/settings")).json(); draw(); } catch {}
  }

  const where = (j) => (j.device === "gpu" ? "GPU" : "Server");
  function stateText(j, d) {
    if (j.state === "queued") {
      const same = d.jobs.filter((x) => x.device === j.device && (x.state === "running" || x.state === "queued"));
      const n = j.ahead ?? same.indexOf(j);
      return j.device === "gpu" ? `wartet auf die GPU (${n} davor)` : `wartet (${n} davor, der Server macht eins nach dem anderen)`;
    }
    if (j.state === "running") return [j.phase && j.phase !== "rechnet" ? j.phase : "rechnet", Math.round((j.progress || 0) * 100) + " %", j.eta].filter(Boolean).join(" · ");
    const when = j.finished ? new Date(j.finished * 1000).toLocaleTimeString("de-CH", { hour: "2-digit", minute: "2-digit" }) : "";
    const took = j.started && j.finished ? " nach " + mmss(j.finished - j.started) : "";
    return { done: `fertig um ${when}${took}`, error: `Fehler (Code ${j.exit}) um ${when}`, stopped: `abgebrochen um ${when}` }[j.state] || j.state;
  }
  const openLink = (j) => (j.page === "driver" ? "driver.html" : j.head ? `editor.html?head=${encodeURIComponent(j.head)}` : "editor.html");

  function drawPill(d) {
    const act = d.jobs.filter((j) => j.state === "running" || j.state === "queued");
    const run = act.filter((j) => j.state === "running");
    const waiting = act.length - run.length;
    const last = d.jobs.find((j) => j.state !== "running" && j.state !== "queued");
    let txt, cls = "";
    if (run.length) {
      const j = run[0];
      txt = `${j.label}: ${Math.round((j.progress || 0) * 100)} %${j.eta ? " · " + j.eta : ""}` + (run.length > 1 ? ` · ${run.length} laufen` : "") + (waiting ? ` · ${waiting} warten` : "");
      cls = "run";
      pill.querySelector(".mini i").style.width = Math.round((j.progress || 0) * 100) + "%";
      document.title = `${Math.round((j.progress || 0) * 100)} % · ${baseTitle}`;
    } else {
      document.title = baseTitle;
      if (waiting) { txt = `${waiting} warten`; cls = "run"; }
      else if (last && Date.now() / 1000 - last.finished < 600) { txt = `${last.label}: ${{ done: "fertig", error: "Fehler", stopped: "abgebrochen" }[last.state]}`; cls = last.state === "done" ? "ok" : last.state === "error" ? "err" : ""; }
      else txt = "Kein Auftrag läuft";
    }
    pill.className = "lpjobs-pill " + cls;
    pill.querySelector(".txt").textContent = txt;
    pill.querySelector(".mini").classList.toggle("hidden", !run.length);
    const pods = d.gpu?.pods || [];
    const g = pill.querySelector(".gpu");
    g.classList.toggle("hidden", !pods.length);
    if (pods.length) {
      const busy = pods.some((p) => p.state === "busy");
      g.className = "gpu" + (busy ? "" : " idle");
      g.textContent = busy ? `GPU an · ${usd(pods.reduce((a, p) => a + p.cost_usd, 0))}` : `GPU wartet ${mmss(Math.max(...pods.map((p) => p.idle_left_s || 0)))}`;
      g.title = busy ? "Eine GPU bei RunPod rechnet gerade. Kosten bisher." : "Die GPU bleibt noch kurz an, damit die nächste GPU-Rechnung sofort startet. Danach wird sie gelöscht.";
    }
  }

  function draw() {
    if (!data) return;
    drawPill(data);
    if (!open) return;
    const d = data, jobs = d.jobs;
    const act = jobs.filter((j) => j.state === "running" || j.state === "queued"), ended = jobs.filter((j) => !act.includes(j));
    const item = (j) => `<div class="lpj ${j.state}" data-id="${esc(j.id)}">
        <div class="top"><b title="${esc(j.label)}">${esc(j.label)}</b>${j.owner_name ? `<span class="tag" title="Konto">${esc(j.owner_name)}</span>` : ""}<span class="tag ${j.device === "gpu" ? "gpu" : ""}">${where(j)}${j.gpu ? " · " + esc(j.gpu) : ""}</span></div>
        <div class="st ${j.state === "error" ? "err" : j.state === "done" ? "ok" : ""}">${esc(stateText(j, d))}</div>
        ${j.state === "running" ? `<div class="bar"><i style="width:${Math.round((j.progress || 0) * 100)}%"></i></div>` : ""}
        <div class="act">
          ${j.state === "running" || j.state === "queued" ? `<button data-stop="${esc(j.id)}">${j.state === "queued" ? "Aus der Warteschlange nehmen" : "Abbrechen"}</button>` : ""}
          <a href="${esc(openLink(j))}">Öffnen</a>
          <button data-log="${esc(j.id)}">${openLogs.has(j.id) ? "Protokoll zu" : "Protokoll"}</button>
        </div>
        ${openLogs.has(j.id) ? `<pre data-logbox="${esc(j.id)}">…</pre>` : ""}
      </div>`;
    const g = d.gpu || {}, pods = g.pods || [];
    const podTxt = pods.map((p) => `<p><b>${esc(p.gpu)}</b>: ${p.state === "busy" ? "rechnet" : `wartet auf die nächste Rechnung, wird in ${mmss(p.idle_left_s || 0)} gelöscht`}.
        An seit ${mmss(p.since_s)}, ${p.jobs} Rechnung${p.jobs === 1 ? "" : "en"}, bisher ca. ${usd(p.cost_usd)}${p.cost_hr ? ` (${p.cost_hr} USD/h)` : ""}</p>`).join("");
    const s = settings || { gpu_keep_min: g.keep_s / 60, gpu_max: g.max_pods };
    const me = d.me || { admin: true }, mg = me.gpu;
    const mine = mg ? `<p>Dein GPU-Verbrauch diesen Monat: <b>${usd(mg.month_usd) || "0 Rp."}</b>${mg.limit_usd ? ` von ${usd(mg.limit_usd)}` : ""}.${mg.allowed ? "" : " GPU ist für dein Konto nicht freigeschaltet."}</p>` : "";
    const opt = (vals, cur, fmt) => vals.map((v) => `<option value="${v}" ${+cur === v ? "selected" : ""}>${fmt(v)}</option>`).join("");
    panel.innerHTML = `
      <h3>Läuft und wartet</h3>
      ${act.length ? act.map(item).join("") : '<p class="lpj-empty">Kein Auftrag läuft.</p>'}
      <p class="lpj-empty" style="font-size:.82rem">Server: ein Auftrag nach dem anderen. GPU: die Aufträge teilen sich eine GPU.</p>
      ${g.available ? `<h3>GPU (RunPod)</h3>
      <div class="gbox">${pods.length ? podTxt : "<p>Keine GPU an. Kostet nichts.</p>"}${mine}
        ${g.spent_usd ? `<p><small>Seit dem letzten Server-Start zusammen: ca. ${usd(g.spent_usd)}</small></p>` : ""}
        ${me.admin ? `
        ${pods.some((p) => p.state === "idle") ? '<p><button class="lpbtn" data-gpuoff="1">GPU jetzt löschen</button></p>' : ""}
        <label class="set">GPU bleibt nach der letzten Rechnung an <select data-set="gpu_keep_min">${opt([...new Set([0, 2, 5, 10, 20, +s.gpu_keep_min])].sort((a, b) => a - b), s.gpu_keep_min, (v) => (v ? v + " Min." : "nein"))}</select></label>
        <small>Startest du in dieser Zeit noch eine GPU-Rechnung, beginnt sie sofort (kein neuer Start von ca. 1 Min.). Warten kostet ca. 1 Rappen pro Minute.</small>
        <label class="set">GPUs gleichzeitig <select data-set="gpu_max">${opt([1, 2, 3], s.gpu_max, (v) => (v === 1 ? "1 (günstig)" : v + " (schneller, teurer)"))}</select></label>
        <small>1 = alle GPU-Rechnungen nacheinander auf einer GPU. Der Start wird nur einmal bezahlt. Mehr = sie laufen nebeneinander, jede GPU kostet ihren eigenen Start.</small>` : ""}
      </div>` : ""}
      ${ended.length ? `<h3>Zuletzt</h3>${ended.map(item).join("")}` : ""}`;
    for (const id of openLogs) fillLog(id);
  }

  async function fillLog(id) {
    try {
      const j = await (await fetch(`/api/jobs/${encodeURIComponent(id)}`)).json();
      const pre = panel.querySelector(`[data-logbox="${CSS.escape(id)}"]`);
      if (pre) { pre.textContent = j.log || "(leer)"; pre.scrollTop = 1e9; }
    } catch {}
  }

  panel.addEventListener("click", async (e) => {
    e.stopPropagation();
    const t = e.target.closest("button");
    if (!t) return;
    if (t.dataset.stop) {
      const queued = data.jobs.find((j) => j.id === t.dataset.stop)?.state === "queued";
      if (!queued && !confirm("Auftrag abbrechen? Fertige Bilder bleiben. Ein neuer Start mit gleichen Werten macht dort weiter.")) return;
      await fetch(`/api/jobs/${encodeURIComponent(t.dataset.stop)}/stop`, { method: "POST" });
      refresh();
    } else if (t.dataset.log) {
      openLogs.has(t.dataset.log) ? openLogs.delete(t.dataset.log) : openLogs.add(t.dataset.log);
      draw();
    } else if (t.dataset.gpuoff) {
      await fetch("/api/gpu/off", { method: "POST" });
      refresh();
    }
  });
  panel.addEventListener("change", async (e) => {
    const k = e.target.dataset.set;
    if (!k) return;
    try { settings = await (await fetch("/api/settings", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ [k]: +e.target.value }) })).json(); } catch {}
    refresh();
  });

  async function refresh() {
    clearTimeout(timer);
    try {
      const r = await fetch("/api/jobs");
      if (r.status === 401) { location.href = "/login"; return; }
      if (!r.ok) throw 0;
      data = await r.json();
      drawMe(data.me);
      draw();
      window.dispatchEvent(new CustomEvent("lp-jobs", { detail: data }));
    } catch {
      if (!data) { box.classList.add("hidden"); return; }  // no edit.py (folder mode): no status
    }
    const active = data.jobs.some((j) => j.state === "running" || j.state === "queued") || (data.gpu?.pods || []).length;
    timer = setTimeout(refresh, document.hidden ? 15000 : active ? 2000 : 8000);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  window.LPJobs = { refresh, get data() { return data; } };
  refresh();
})();
