/* «Foto mit Kamera machen»: adds a camera button next to a photo file input.
   The photo goes into that input as if it was chosen as a file, so the page's normal upload code runs unchanged.
   Use: CameraPhoto.attach(inputElement, { name: "kamera" }) */
(() => {
  const css = `
.cp-btn{margin-top:6px;justify-self:start}
dialog.cp{border:1px solid var(--line,#ccc);border-radius:14px;background:var(--panel,#fff);color:var(--ink,#111);padding:16px;width:min(760px,calc(100vw - 24px))}
dialog.cp::backdrop{background:rgba(0,0,0,.55)}
dialog.cp h2{margin:0 0 .5rem;font-size:1.05rem}
.cp-stage{position:relative;background:#000;border-radius:10px;overflow:hidden;aspect-ratio:4/3;display:flex;align-items:center;justify-content:center}
.cp-stage video,.cp-stage img{width:100%;height:100%;object-fit:contain;display:block}
.cp-stage video{transform:scaleX(-1)}
.cp-guide{position:absolute;left:50%;top:44%;width:34%;aspect-ratio:3/4;transform:translate(-50%,-50%);border:2px dashed rgba(255,255,255,.6);border-radius:50%;pointer-events:none}
.cp-big{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:5rem;font-weight:700;color:#fff;text-shadow:0 2px 12px rgba(0,0,0,.7);pointer-events:none}
.cp-flash{position:absolute;inset:0;background:#fff;opacity:0;pointer-events:none;transition:opacity .35s}
.cp-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
.cp-row select{padding:.4rem;border:1px solid var(--line,#ccc);border-radius:8px;background:var(--bg,#fff);color:inherit;max-width:100%}
.cp-row label{display:flex;gap:6px;align-items:center;font-size:.9rem}
.cp-msg{margin:.5rem 0 0;font-size:.9rem;color:var(--muted,#666)}
.cp-msg.err{color:var(--warn-ink,#6b4b00);background:var(--warn-bg,#fff4d6);border-radius:8px;padding:.5rem .7rem}
.cp-hide{display:none!important}`;
  let dlg = null, ui = null, stream = null, target = null, opts = {}, shot = null;
  const $ = (s) => dlg.querySelector(s);
  const say = (t, err) => { ui.msg.textContent = t || ""; ui.msg.className = "cp-msg" + (err ? " err" : ""); };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));

  function build() {
    const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
    dlg = document.createElement("dialog"); dlg.className = "cp"; dlg.setAttribute("aria-label", "Foto mit Kamera machen");
    dlg.innerHTML = `<h2>Foto mit Kamera machen</h2>
      <div class="cp-stage"><video muted playsinline autoplay></video><img class="cp-hide" alt="Aufgenommenes Foto">
        <div class="cp-guide"></div><div class="cp-big cp-hide"></div><div class="cp-flash"></div></div>
      <div class="cp-row"><select aria-label="Kamera"><option value="">Standard-Kamera</option></select>
        <label><input type="checkbox" class="cp-timer" checked> 3 Sekunden warten</label></div>
      <p class="cp-msg">Gesicht in den Kreis, gerade in die Kamera schauen, gutes Licht von vorne.</p>
      <div class="cp-row">
        <button type="button" class="btn primary cp-snap">Foto machen</button>
        <button type="button" class="btn primary cp-use cp-hide">Verwenden</button>
        <button type="button" class="btn cp-again cp-hide">Nochmal</button>
        <button type="button" class="btn cp-close">Abbrechen</button></div>`;
    document.body.appendChild(dlg);
    ui = { video: $("video"), img: $("img"), guide: $(".cp-guide"), big: $(".cp-big"), flash: $(".cp-flash"), sel: $("select"),
      timer: $(".cp-timer"), msg: $(".cp-msg"), snap: $(".cp-snap"), use: $(".cp-use"), again: $(".cp-again"), close: $(".cp-close") };
    ui.close.onclick = () => dlg.close();
    dlg.addEventListener("close", stop);
    ui.sel.onchange = () => start();
    ui.snap.onclick = snap;
    ui.again.onclick = () => start();
    ui.use.onclick = use;
  }
  function stop() {
    stream?.getTracks().forEach((t) => t.stop());
    stream = null; ui.video.srcObject = null;
  }
  function live(on) {
    ui.video.classList.toggle("cp-hide", !on); ui.guide.classList.toggle("cp-hide", !on);
    ui.img.classList.toggle("cp-hide", on); ui.snap.classList.toggle("cp-hide", !on);
    ui.use.classList.toggle("cp-hide", on); ui.again.classList.toggle("cp-hide", on);
  }
  async function start() {
    stop(); live(true); ui.snap.disabled = true;
    if (!navigator.mediaDevices?.getUserMedia) return say("Dieser Browser kann die Kamera nicht öffnen. Bitte Chrome, Safari oder Firefox nehmen.", true);
    const id = ui.sel.value;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: false,
        video: { ...(id ? { deviceId: { exact: id } } : { facingMode: "user" }), width: { ideal: 3840 }, height: { ideal: 2160 } } });
    } catch (e) {
      return say(e.name === "NotAllowedError" ? "Kamera ist nicht erlaubt. Erlaube die Kamera in der Adresszeile und versuche es nochmal." : "Kamera startet nicht: " + e.message, true);
    }
    ui.video.srcObject = stream; ui.video.play().catch(() => {});
    ui.snap.disabled = false;
    say("Gesicht in den Kreis, gerade in die Kamera schauen, gutes Licht von vorne.");
    try {  // camera names are only known after the permission
      const cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === "videoinput");
      const cur = stream.getVideoTracks()[0]?.getSettings().deviceId;
      ui.sel.innerHTML = cams.map((c, i) => `<option value="${c.deviceId.replace(/"/g, "&quot;")}"></option>`).join("");
      [...ui.sel.options].forEach((o, i) => (o.textContent = cams[i].label || "Kamera " + (i + 1)));
      if (cur) ui.sel.value = cur;
    } catch {}
  }
  async function snap() {
    if (!stream) return;
    ui.snap.disabled = true;
    if (ui.timer.checked) {
      ui.big.classList.remove("cp-hide");
      for (const n of [3, 2, 1]) { ui.big.textContent = n; await wait(1000); if (!stream) return; }
      ui.big.classList.add("cp-hide");
    }
    const v = ui.video, c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight;
    if (!c.width) { ui.snap.disabled = false; return say("Die Kamera liefert noch kein Bild. Kurz warten und nochmal.", true); }
    c.getContext("2d").drawImage(v, 0, 0);  // not mirrored: the photo shows the face as others see it
    ui.flash.style.transition = "none"; ui.flash.style.opacity = 1;
    requestAnimationFrame(() => { ui.flash.style.transition = ""; ui.flash.style.opacity = 0; });
    shot = await new Promise((ok) => c.toBlob(ok, "image/jpeg", 0.95));
    stop();
    if (ui.img.src) URL.revokeObjectURL(ui.img.src);
    ui.img.src = URL.createObjectURL(shot);
    live(false); ui.snap.disabled = false;
    say(`Foto: ${c.width} × ${c.height} Pixel. Gut? Dann «Verwenden».`);
  }
  function use() {
    if (!shot || !target) return;
    const stamp = new Date().toISOString().slice(5, 16).replace(/[-T:]/g, "");
    const file = new File([shot], `${opts.name || "kamera"}-${stamp}.jpg`, { type: "image/jpeg" });
    const dt = new DataTransfer(); dt.items.add(file);
    target.files = dt.files;
    target.dispatchEvent(new Event("change", { bubbles: true }));
    dlg.close();
    opts.onUse?.(file);
  }
  function open(input, o) {
    if (!dlg) build();
    target = input; opts = o || {}; shot = null;
    dlg.showModal(); start();
  }
  window.CameraPhoto = {
    open,
    attach(input, o) {
      const b = document.createElement("button");
      b.type = "button"; b.className = "btn cp-btn" + (o?.small ? " small" : ""); b.textContent = "📷 Foto mit Kamera machen";
      b.onclick = () => open(input, o);
      (o?.after || input.closest("label") || input).insertAdjacentElement("afterend", b);
      return b;
    },
  };
})();
