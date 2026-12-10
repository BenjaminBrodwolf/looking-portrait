/*
 * Support chat for customers: a «Hilfe» button at the bottom right of every editor page.
 * The customer writes, the portrait that is open goes with the message. The admin answers on support.html.
 * New answers show as a number on the button. Server: lookingportrait/support.py, routes /api/support in edit.py.
 * The admin gets a «Support» link with the number of unread messages instead.
 * Other code can call LPHilfe.open(). All texts are in TEXT (one block per language, picked by <html lang>).
 */
(() => {
  const TEXT = {
    de: {
      button: "Hilfe", admin: "Support", title: "Hilfe", close: "Schliessen",
      intro: "Kommst du nicht weiter? Oder sieht etwas komisch aus? Schreib uns hier. Wir antworten so schnell wie möglich.",
      introMail: "Du siehst die Antwort hier. Du bekommst auch eine E-Mail.",
      introSee: "Wir sehen uns dein Portrait an, damit wir dir helfen können. Wenn du willst, verbessern wir es für dich.",
      placeholder: "Deine Nachricht …", send: "Senden", sending: "Sendet …",
      about: (h) => `Dein Portrait «${h}» hängt automatisch dran.`, head: (h) => `Portrait: ${h}`,
      you: "Du", us: "Looking Portrait", error: "Das hat nicht geklappt. Bitte versuch es nochmals.",
      unread: (n) => (n === 1 ? "1 neue Antwort" : `${n} neue Antworten`),
      adminUnread: (n) => (n === 1 ? "1 neue Nachricht" : `${n} neue Nachrichten`),
    },
    en: {
      button: "Help", admin: "Support", title: "Help", close: "Close",
      intro: "Are you stuck? Or does something look odd? Write to us here. We answer as soon as we can.",
      introMail: "You see the answer here. You also get an email.",
      introSee: "We look at your portrait so that we can help you. If you like, we improve it for you.",
      placeholder: "Your message …", send: "Send", sending: "Sending …",
      about: (h) => `Your portrait “${h}” is attached automatically.`, head: (h) => `Portrait: ${h}`,
      you: "You", us: "Looking Portrait", error: "That did not work. Please try again.",
      unread: (n) => (n === 1 ? "1 new answer" : `${n} new answers`),
      adminUnread: (n) => (n === 1 ? "1 new message" : `${n} new messages`),
    },
  };
  const lang = (document.documentElement.lang || "de").slice(0, 2);
  const T = TEXT[lang] || TEXT.de;
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const onSupportPage = /\/support\.html$/.test(location.pathname);

  const css = document.createElement("style");
  css.textContent = `
.lph-btn{position:fixed;right:18px;bottom:18px;z-index:70;display:inline-flex;align-items:center;gap:.45rem;border:0;border-radius:999px;padding:.7rem 1.15rem;font:600 15px/1 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--accent,#5b3fd1);color:var(--accent-ink,#fff);cursor:pointer;box-shadow:0 6px 22px -6px rgba(0,0,0,.45);text-decoration:none}
.lph-btn:hover{filter:brightness(1.08)}
.lph-btn:focus-visible,.lph-panel button:focus-visible,.lph-panel textarea:focus-visible{outline:3px solid var(--ink,#1c1f1d);outline-offset:2px}
.lph-badge{min-width:1.35em;height:1.35em;border-radius:99px;background:#e5342b;color:#fff;font-size:.78rem;font-weight:700;display:inline-grid;place-items:center;padding:0 .35em}
.lph-panel{position:fixed;right:18px;bottom:18px;z-index:71;width:min(380px,calc(100vw - 24px));height:min(560px,calc(100vh - 36px));height:min(560px,calc(100dvh - 36px));display:flex;flex-direction:column;background:var(--panel,#fff);color:var(--ink,#1c1f1d);border:1px solid var(--line,#dedcd5);border-radius:16px;box-shadow:0 18px 50px -14px rgba(0,0,0,.5);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;overflow:hidden}
.lph-top{display:flex;align-items:center;gap:.5rem;padding:.7rem .9rem;border-bottom:1px solid var(--line,#dedcd5)}
.lph-top b{flex:1;font-size:1rem}
.lph-top button{border:0;background:none;color:inherit;font-size:1.4rem;line-height:1;cursor:pointer;padding:.1rem .4rem;border-radius:8px}
.lph-list{flex:1;overflow:auto;padding:.8rem .9rem;display:flex;flex-direction:column;gap:.55rem;background:var(--bg,#f3f2ee)}
.lph-intro{color:var(--muted,#646b67);font-size:.9rem;margin:0}
.lph-intro+.lph-intro{margin-top:.1rem}
.lph-msg{max-width:86%;border-radius:14px;padding:.5rem .7rem;white-space:pre-wrap;overflow-wrap:anywhere;background:var(--panel,#fff);border:1px solid var(--line,#dedcd5);align-self:flex-start}
.lph-msg.me{align-self:flex-end;background:var(--accent,#5b3fd1);color:var(--accent-ink,#fff);border-color:transparent}
.lph-msg small{display:block;font-size:.72rem;opacity:.75;margin-top:.2rem;white-space:normal}
.lph-msg .who{font-weight:650;font-size:.78rem;display:block;margin-bottom:.1rem}
.lph-form{border-top:1px solid var(--line,#dedcd5);padding:.6rem .7rem;display:grid;gap:.4rem}
.lph-form textarea{width:100%;min-height:64px;max-height:160px;resize:vertical;border:1px solid var(--line,#dedcd5);border-radius:10px;padding:.5rem .6rem;font:inherit;background:var(--bg,#f3f2ee);color:inherit}
.lph-row{display:flex;align-items:center;gap:.6rem}
.lph-row span{flex:1;font-size:.78rem;color:var(--muted,#646b67);min-width:0}
.lph-row span.err{color:#d0402b}
.lph-row button{border:0;border-radius:10px;padding:.5rem 1rem;font:inherit;font-weight:600;background:var(--accent,#5b3fd1);color:var(--accent-ink,#fff);cursor:pointer}
.lph-row button:disabled{opacity:.5;cursor:default}
.lph-hidden{display:none!important}
@media (max-width:520px){.lph-panel{right:8px;left:8px;bottom:8px;width:auto;height:min(560px,calc(100dvh - 16px))}.lph-btn{right:12px;bottom:12px}}
@media print{.lph-btn,.lph-panel{display:none}}
`;

  let data = null, open = false, timer = 0, btn, panel, list, ta, note, sendBtn, shown = "";

  // the portrait that is open on this page: #p=name (light editor), ?head=name or the select of the full editor
  function currentHead() {
    const hash = decodeURIComponent(location.hash.slice(1)).split("=");
    const fromHash = hash.length === 2 && hash[0] !== "hilfe" ? hash[1] : "";
    const sel = document.getElementById("headSel");
    const h = fromHash || (sel && !sel.classList.contains("hidden") && sel.value) || new URLSearchParams(location.search).get("head") || "";
    return /^[a-z0-9][a-z0-9_-]{0,60}$/.test(h) ? h : "";
  }

  const time = (t) => {
    const d = new Date(t * 1000), today = new Date().toDateString() === d.toDateString();
    return d.toLocaleString(lang === "en" ? "en-GB" : "de-CH", today ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  };

  function build() {
    document.head.appendChild(css);
    btn = document.createElement(data.admin ? "a" : "button");
    btn.className = "lph-btn";
    if (data.admin) btn.href = "support.html"; else { btn.type = "button"; btn.setAttribute("aria-haspopup", "dialog"); btn.onclick = () => toggle(true); }
    document.body.appendChild(btn);
    if (data.admin) return;
    panel = document.createElement("section");
    panel.className = "lph-panel lph-hidden";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", T.title);
    panel.innerHTML = `<div class="lph-top"><b>${esc(T.title)}</b><button type="button" aria-label="${esc(T.close)}" title="${esc(T.close)}">×</button></div>
      <div class="lph-list" aria-live="polite"></div>
      <form class="lph-form"><textarea maxlength="4000" placeholder="${esc(T.placeholder)}" aria-label="${esc(T.placeholder)}"></textarea>
        <div class="lph-row"><span></span><button>${esc(T.send)}</button></div></form>`;
    document.body.appendChild(panel);
    list = panel.querySelector(".lph-list"); ta = panel.querySelector("textarea"); note = panel.querySelector(".lph-row span"); sendBtn = panel.querySelector(".lph-row button");
    panel.querySelector(".lph-top button").onclick = () => toggle(false);
    panel.querySelector("form").onsubmit = (e) => { e.preventDefault(); send(); };
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
    document.addEventListener("keydown", (e) => { if (open && e.key === "Escape") toggle(false); });
    addEventListener("hashchange", drawNote);
  }

  function drawNote() {
    if (!note || note.classList.contains("err")) return;
    const h = currentHead();
    note.textContent = h ? T.about(h) : "";
  }

  function draw() {
    if (!btn) return;
    const n = data.unread || 0;
    btn.innerHTML = `<span aria-hidden="true">${data.admin ? "✉" : "💬"}</span><span>${esc(data.admin ? T.admin : T.button)}</span>${n ? `<span class="lph-badge" title="${esc((data.admin ? T.adminUnread : T.unread)(n))}">${n}</span>` : ""}`;
    btn.setAttribute("aria-label", (data.admin ? T.admin : T.button) + (n ? `, ${(data.admin ? T.adminUnread : T.unread)(n)}` : ""));
    if (data.admin) { btn.classList.toggle("lph-hidden", onSupportPage); return; }
    btn.classList.toggle("lph-hidden", open);
    if (!open) return;
    const key = JSON.stringify(data.messages.map((m) => m.id));
    if (key === shown) return;
    shown = key;
    list.innerHTML = `<p class="lph-intro">${esc(T.intro)}</p>${data.mail ? `<p class="lph-intro">${esc(T.introMail)}</p>` : ""}<p class="lph-intro">${esc(T.introSee)}</p>`
      + data.messages.map((m) => `<div class="lph-msg ${m.by === "user" ? "me" : ""}"><span class="who">${esc(m.by === "user" ? T.you : T.us)}</span>${esc(m.text)}<small>${esc(time(m.t))}${m.head ? " · " + esc(T.head(m.head)) : ""}</small></div>`).join("");
    list.scrollTop = list.scrollHeight;
  }

  async function load() {
    clearTimeout(timer);
    try {
      const r = await fetch("/api/support");
      if (!r.ok) throw 0;
      data = await r.json();
    } catch { if (!data) return; }  // not logged in, or no edit.py (folder mode): no button
    if (!btn) build();
    draw();
    if (open && data.unread) { fetch("/api/support/seen", { method: "POST", headers: { "content-type": "application/json" }, body: "{}" }).catch(() => {}); data.unread = 0; }
    timer = setTimeout(load, document.hidden ? 60000 : open ? 5000 : 30000);
  }

  function toggle(on) {
    if (!panel) return;
    open = on;
    panel.classList.toggle("lph-hidden", !on);
    shown = "";
    note.classList.remove("err");
    drawNote();
    load();
    if (on) ta.focus(); else btn.focus();
  }

  async function send() {
    const text = ta.value.trim();
    if (!text || sendBtn.disabled) return;
    sendBtn.disabled = true; sendBtn.textContent = T.sending; note.classList.remove("err");
    try {
      const r = await fetch("/api/support", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ text, head: currentHead() }) });
      if (r.status === 401) { location.href = "/login"; return; }
      if (!r.ok) throw new Error(r.status === 429 || r.status === 400 ? await r.text() : T.error);
      data = await r.json();
      ta.value = "";
      draw(); drawNote();
    } catch (e) { note.classList.add("err"); note.textContent = e.message && e.message !== "Failed to fetch" ? e.message : T.error; }
    sendBtn.disabled = false; sendBtn.textContent = T.send;
  }

  document.addEventListener("visibilitychange", () => { if (!document.hidden && data) load(); });
  window.LPHilfe = { open: () => toggle(true), refresh: load };
  load().then(() => { if (panel && new URLSearchParams(location.search).get("hilfe") === "1") toggle(true); });
})();
