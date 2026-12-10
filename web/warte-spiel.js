/*
 * Three small games for the waiting time in the light editor (web/einfach.html, step 2). The person picks one with the tabs.
 * All use the old-master portraits (public domain, the same as in the web site's gallery; pictures in web/spiel/).
 *   «Paare finden»       12 cards, 6 portraits. The backs of the cards have eyes that follow the pointer.
 *   «Wer guckt?»         9 paintings. One at a time gets big googly eyes for a moment: catch it. 30 seconds.
 *   «Schnurrbart kleben» a moustache flies over the painting: click to stick it under the nose. 5 paintings.
 *
 *   LPWaitGame.mount(element)   builds the game into the element (again = a new round)
 *   LPWaitGame.active()         true while somebody is playing (a move in the last 25 s, round not finished)
 */
(() => {
  const ART = [
    ["monalisa", "Mona Lisa", "Leonardo da Vinci, um 1503", [0.393, 0.452, 0.552, 0.452, 0.465, 0.614]],
    ["rembrandt", "Selbstbildnis", "Rembrandt, 1660", [0.471, 0.457, 0.61, 0.457, 0.543, 0.643]],
    ["vangogh", "Selbstbildnis", "Vincent van Gogh, 1887", [0.393, 0.46, 0.531, 0.46, 0.433, 0.667]],
    ["pareja", "Juan de Pareja", "Diego Velázquez, 1650", [0.471, 0.457, 0.624, 0.457, 0.552, 0.643]],
    ["leblanc", "Madame Leblanc", "J. A. D. Ingres, 1823", [0.41, 0.493, 0.579, 0.493, 0.488, 0.638]],
    ["broglie", "Princesse de Broglie", "J. A. D. Ingres, 1853", [0.443, 0.495, 0.571, 0.495, 0.5, 0.638]],
    ["frau_rot", "Junge Frau in Rot", "Mumienporträt, um 100 n. Chr.", [0.376, 0.47, 0.555, 0.465, 0.48, 0.638]],
  ];   // 4th entry: where the face is in the picture: left eye x y, right eye x y, mouth x y (0 … 1)
  const shuffle = (a) => a.slice().sort(() => Math.random() - 0.5);
  const CSS = `
.lpg{margin:26px auto 0;max-width:470px;text-align:center}
.lpg h2{font:700 1.05rem/1.2 Georgia,serif;margin:0 0 2px}
.lpg p{margin:0;font-size:.9rem;opacity:.75;min-height:1.4em}
.lpg-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin:12px 0 10px;perspective:900px}
.lpg-card{position:relative;aspect-ratio:1;border:0;padding:0;background:none;cursor:pointer;transform-style:preserve-3d;transition:transform .45s cubic-bezier(.3,1.4,.5,1);border-radius:10px;-webkit-tap-highlight-color:transparent}
.lpg-card:focus-visible{outline:3px solid #2f3dff;outline-offset:2px}
.lpg-card.up{transform:rotateY(180deg)}
.lpg-card.won{animation:lpg-pop .5s}
.lpg-card i{position:absolute;inset:0;border-radius:10px;backface-visibility:hidden;-webkit-backface-visibility:hidden;overflow:hidden;border:2px solid #17131c;box-sizing:border-box}
.lpg-back{background:#17131c repeating-linear-gradient(45deg,transparent 0 9px,rgba(246,213,138,.13) 9px 10px);display:flex;align-items:center;justify-content:center;gap:5%;box-shadow:inset 0 0 0 4px #b8863b}
.lpg-eye{width:26%;aspect-ratio:1;border-radius:50%;background:#fff;position:relative}
.lpg-eye b{position:absolute;left:50%;top:50%;width:46%;aspect-ratio:1;margin:-23% 0 0 -23%;border-radius:50%;background:#17131c;transition:transform .08s linear}
.lpg-front{transform:rotateY(180deg);background:#b8863b;padding:6%}
.lpg-front img{display:block;width:100%;height:100%;object-fit:cover;border-radius:4px}
.lpg-row{display:flex;gap:12px;align-items:center;justify-content:center;font-size:.9rem;min-height:2.2em}
.lpg-row button{font:inherit;font-weight:650;border:2px solid #17131c;background:#ff4f2e;color:#fff;border-radius:999px;padding:.35em 1.1em;cursor:pointer}
@keyframes lpg-pop{40%{transform:rotateY(180deg) scale(1.09)}}
.lpg-tabs{display:flex;gap:6px;justify-content:center;flex-wrap:wrap;margin:0 0 14px}
.lpg-tabs button{font:inherit;font-size:.86rem;font-weight:650;border:2px solid #17131c;background:#fff;color:#17131c;border-radius:999px;padding:.3em .9em;cursor:pointer}
.lpg-tabs button[aria-pressed=true]{background:#17131c;color:#f6d58a}
.lpg-start{font:inherit;font-weight:700;border:2px solid #17131c;background:#ff4f2e;color:#fff;border-radius:999px;padding:.5em 1.4em;cursor:pointer;margin:10px 0}
.lpg-time{height:6px;border-radius:99px;background:rgba(120,120,120,.3);overflow:hidden;margin:10px 0 0}
.lpg-time i{display:block;height:100%;width:100%;background:#ff4f2e;transform-origin:left}
.lpw-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0 10px}
.lpw-cell{position:relative;aspect-ratio:1;border:0;padding:5%;background:#b8863b;border-radius:8px;cursor:pointer;box-shadow:inset 0 0 0 2px #17131c,inset 0 0 0 5px #e3bd6c;-webkit-tap-highlight-color:transparent}
.lpw-cell:focus-visible{outline:3px solid #2f3dff;outline-offset:2px}
.lpw-cell img,.lpm-pic img{display:block;width:100%;height:100%;object-fit:cover;border-radius:3px;pointer-events:none}
.lpw-cell .lpw-face{position:absolute;inset:5%;pointer-events:none}
.lpw-goo{position:absolute;width:24%;aspect-ratio:1;margin:-12% 0 0 -12%;border-radius:50%;background:#fff;border:2px solid #17131c;box-sizing:border-box;transform:scale(0);transition:transform .16s cubic-bezier(.3,1.9,.5,1)}
.lpw-goo b{position:absolute;left:50%;top:50%;width:46%;aspect-ratio:1;margin:-23% 0 0 -23%;border-radius:50%;background:#17131c}
.lpw-cell.on .lpw-goo{transform:scale(1)}
.lpw-cell.on{animation:lpw-wig .35s ease-in-out infinite}
.lpw-cell.on .lpw-goo b{animation:lpw-roll .5s linear infinite}
.lpw-cell.hit{animation:lpw-hit .35s}
.lpw-cell.miss{animation:lpw-miss .3s}
.lpw-cell u{position:absolute;left:0;right:0;bottom:8%;text-align:center;font:700 .8rem/1 system-ui,sans-serif;color:#fff;text-decoration:none;text-shadow:0 1px 3px #000;opacity:0;pointer-events:none}
.lpw-cell.hit u{animation:lpw-up .6s}
@keyframes lpw-wig{25%{transform:rotate(-3deg)}75%{transform:rotate(3deg)}}
@keyframes lpw-roll{0%{transform:translate(22%,0)}25%{transform:translate(0,22%)}50%{transform:translate(-22%,0)}75%{transform:translate(0,-22%)}100%{transform:translate(22%,0)}}
@keyframes lpw-hit{40%{transform:scale(.9)}}
@keyframes lpw-miss{25%{transform:translateX(-4px)}75%{transform:translateX(4px)}}
@keyframes lpw-up{0%{opacity:1;transform:translateY(0)}100%{opacity:0;transform:translateY(-26px)}}
.lpm-pic{position:relative;width:min(300px,78vw);aspect-ratio:1;margin:12px auto 10px;padding:14px;background:#b8863b;border:0;border-radius:8px;box-shadow:inset 0 0 0 2px #17131c,inset 0 0 0 7px #e3bd6c,0 10px 24px -12px rgba(0,0,0,.5);cursor:crosshair;display:block;box-sizing:border-box;-webkit-tap-highlight-color:transparent;touch-action:manipulation}
.lpm-pic:focus-visible{outline:3px solid #2f3dff;outline-offset:3px}
.lpm-area{position:absolute;inset:14px;overflow:hidden;border-radius:3px}
.lpm-stache{position:absolute;left:0;top:0;width:34%;margin:-6.8% 0 0 -17%;pointer-events:none;filter:drop-shadow(0 2px 2px rgba(0,0,0,.45));will-change:transform}
.lpm-stache.stuck{transition:transform .12s cubic-bezier(.3,1.9,.5,1)}
.lpm-dots{display:flex;gap:6px;justify-content:center;margin-top:6px}
.lpm-dots i{width:9px;height:9px;border-radius:50%;background:rgba(120,120,120,.35)}
.lpm-dots i.done{background:#17131c}
@media (prefers-reduced-motion:reduce){.lpw-cell.on,.lpw-cell.on .lpw-goo b{animation:none}}
@media (prefers-reduced-motion:reduce){.lpg-card{transition:none}.lpg-card.won{animation:none}}
`;
  let lastMove = 0, done = true, styled = false, stop = null;
  const GAMES = [["paare", "Paare finden"], ["guckt", "Wer guckt?"], ["bart", "Schnurrbart kleben"]];
  const again = (row, fn) => { const b = document.createElement("button"); b.type = "button"; b.textContent = "Nochmal"; b.onclick = fn; row.append(b); };

  // the frame around every game: tabs to pick one. The choice is kept for the next visit.
  function mount(root, pick) {
    if (!styled) { const st = document.createElement("style"); st.textContent = CSS; document.head.append(st); styled = true; }
    if (stop) { stop(); stop = null; }
    let id = pick;
    try { id = id || localStorage.getItem("lp-game"); } catch (e) { /* private mode */ }
    if (!GAMES.some((g) => g[0] === id)) id = "paare";
    try { localStorage.setItem("lp-game", id); } catch (e) { /* private mode */ }
    done = true; lastMove = 0;
    root.innerHTML = `<div class="lpg"><div class="lpg-tabs" role="group" aria-label="Spiel wählen">${GAMES.map((g) => `<button type="button" data-g="${g[0]}" aria-pressed="${g[0] === id}">${g[1]}</button>`).join("")}</div><div class="lpg-body"></div></div>`;
    root.querySelector(".lpg-tabs").onclick = (e) => { const b = e.target.closest("button"); if (b && b.dataset.g !== id) mount(root, b.dataset.g); };
    const body = root.querySelector(".lpg-body");
    ({ paare, guckt, bart })[id](body);
  }

  // ---------- game 2: «Wer guckt?» ----------
  function guckt(root) {
    const cells = shuffle([...ART, ...shuffle(ART).slice(0, 2)]);
    root.innerHTML = `<h2>Wer guckt?</h2><p class="lpg-say">Ein Gemälde macht plötzlich grosse Augen. Erwisch es, bevor es wieder brav tut.</p>
      <div class="lpw-grid">${cells.map((a, i) => `<button type="button" class="lpw-cell" data-i="${i}" aria-label="${a[1]}">
        <img src="spiel/${a[0]}.webp" alt="" draggable="false"><span class="lpw-face">
        <span class="lpw-goo" style="left:${a[3][0] * 100}%;top:${a[3][1] * 100}%"><b></b></span><span class="lpw-goo" style="left:${a[3][2] * 100}%;top:${a[3][3] * 100}%"><b></b></span></span><u>Erwischt!</u></button>`).join("")}</div>
      <div class="lpg-time"><i></i></div>
      <div class="lpg-row"><span class="lpg-count">0 erwischt</span><button type="button" class="lpg-go">Los!</button></div>`;
    const say = root.querySelector(".lpg-say"), count = root.querySelector(".lpg-count"), row = root.querySelector(".lpg-row"), bar = root.querySelector(".lpg-time i");
    const els = [...root.querySelectorAll(".lpw-cell")];
    const SECONDS = 30;
    let on = -1, hits = 0, wrong = 0, t0 = 0, timer = 0, frame = 0, running = false;
    const off = () => { if (on >= 0) els[on].classList.remove("on"); on = -1; };
    const next = () => {
      off();
      if (!running) return;
      const left = 1 - (Date.now() - t0) / (SECONDS * 1000);
      let k; do { k = Math.floor(Math.random() * els.length); } while (els[k].classList.contains("hit"));
      on = k; els[k].classList.add("on");
      timer = setTimeout(() => { off(); timer = setTimeout(next, 150 + Math.random() * 350 * left); }, 620 + 520 * left);   // it gets faster
    };
    const tickBar = () => {
      if (!running) return;
      const left = Math.max(0, 1 - (Date.now() - t0) / (SECONDS * 1000));
      bar.style.transform = `scaleX(${left})`;
      if (left <= 0) return finish();
      frame = requestAnimationFrame(tickBar);
    };
    function finish() {
      running = false; done = true; clearTimeout(timer); off();
      say.textContent = `Zeit um! Du hast ${hits} erwischt.` + (hits >= 22 ? " Dir entgeht nichts!" : hits >= 14 ? " Scharfes Auge!" : hits >= 7 ? " Nicht schlecht." : " Die Gemälde lachen dich aus.");
      again(row, () => mount(root.closest(".lpg").parentNode, "guckt"));
    }
    root.querySelector(".lpg-go").onclick = (e) => {
      e.target.remove(); running = true; done = false; lastMove = Date.now(); t0 = Date.now();
      say.textContent = "Klick auf das Gemälde mit den grossen Augen!";
      timer = setTimeout(next, 500); tickBar();
    };
    root.querySelector(".lpw-grid").onclick = (e) => {
      const c = e.target.closest(".lpw-cell"); if (!c || !running) return;
      lastMove = Date.now();
      const i = +c.dataset.i;
      if (i === on) {
        hits++; count.textContent = `${hits} erwischt`;
        clearTimeout(timer); off();
        c.classList.add("hit"); setTimeout(() => c.classList.remove("hit"), 600);
        timer = setTimeout(next, 220);
      } else {
        wrong++; c.classList.remove("miss"); void c.offsetWidth; c.classList.add("miss");
        if (wrong % 3 === 0) say.textContent = `${cells[i][1]} war es nicht.`;
      }
    };
    stop = () => { running = false; clearTimeout(timer); cancelAnimationFrame(frame); };
  }

  // ---------- game 3: «Schnurrbart kleben» ----------
  const STACHE = `<svg viewBox="0 0 100 40" xmlns="http://www.w3.org/2000/svg" aria-hidden="true"><path d="M50 13c-5-9-19-11-27-4-6 6-14 8-21 2 1 15 16 23 31 17 8-3 13-8 17-14 4 6 9 11 17 14 15 6 30-2 31-17-7 6-15 4-21-2-8-7-22-5-27 4z" fill="#17131c"/></svg>`;
  function bart(root) {
    const list = shuffle(ART).slice(0, 5);
    root.innerHTML = `<h2>Schnurrbart kleben</h2><p class="lpg-say">Der Schnurrbart fliegt. Klick, wenn er unter der Nase ist.</p>
      <button type="button" class="lpm-pic" aria-label="Schnurrbart kleben"><span class="lpm-area"><img alt="" draggable="false"><span class="lpm-stache">${STACHE}</span></span></button>
      <div class="lpm-dots">${list.map(() => "<i></i>").join("")}</div>
      <div class="lpg-row"><span class="lpg-count">0 Punkte</span></div>`;
    const say = root.querySelector(".lpg-say"), count = root.querySelector(".lpg-count"), row = root.querySelector(".lpg-row");
    const pic = root.querySelector(".lpm-pic"), area = root.querySelector(".lpm-area"), img = root.querySelector("img"), st = root.querySelector(".lpm-stache"), dots = [...root.querySelectorAll(".lpm-dots i")];
    let n = 0, total = 0, x = 0.5, y = 0.5, t0 = performance.now(), frame = 0, flying = false, ph = 0, wait = 0;
    const place = (extra) => { const w = area.clientWidth; st.style.transform = `translate(${x * w}px,${y * w}px)${extra || ""}`; };
    const fly = (now) => {
      if (!flying) return;
      const t = (now - t0) / 1000, sp = 1 + n * 0.22;   // every painting a bit faster
      x = 0.5 + 0.4 * Math.sin(t * 1.9 * sp + ph); y = 0.5 + 0.36 * Math.sin(t * 1.3 * sp + ph * 2.3);
      place(` rotate(${Math.sin(t * 3) * 8}deg)`);
      frame = requestAnimationFrame(fly);
    };
    const show = () => {
      img.src = `spiel/${list[n][0]}.webp`;
      st.classList.remove("stuck"); ph = Math.random() * 6; t0 = performance.now(); flying = true;
      say.textContent = n ? `Jetzt: ${list[n][1]}.` : "Der Schnurrbart fliegt. Klick, wenn er unter der Nase ist.";
      frame = requestAnimationFrame(fly);
    };
    pic.onclick = () => {
      if (!flying) return;
      flying = false; done = false; lastMove = Date.now(); cancelAnimationFrame(frame);
      const f = list[n][3], tx = f[4], ty = f[5] - 0.035, eyeY = (f[1] + f[3]) / 2;
      const d = Math.hypot(x - tx, y - ty), pts = Math.max(0, Math.round(100 - d * 420));
      total += pts; count.textContent = `${total} Punkte`;
      st.classList.add("stuck"); place(" scale(1.12)");
      dots[n].classList.add("done");
      const who = list[n][1];
      say.textContent = `+${pts}. ` + (pts >= 90 ? "Sitzt perfekt. Marcel Duchamp wäre stolz." : pts >= 70 ? `Steht ${who} ausgezeichnet.` : y < eyeY - 0.12 ? "Das ist jetzt eine Frisur." : y < ty - 0.07 ? "Das ist eher eine Augenbraue."
        : y > ty + 0.2 ? "Als Fliege am Kragen auch hübsch." : y > ty + 0.07 ? "Ein Kinnbart. Auch eine Idee." : Math.abs(x - tx) > 0.18 ? "Das ist ein Ohrring aus Haaren." : "Knapp daneben. Kunst ist frei.");
      n++;
      wait = setTimeout(() => {
        if (n < list.length) return show();
        done = true;
        say.textContent = `Fertig: ${total} von 500 Punkten.` + (total >= 400 ? " Du bist der Barbier der alten Meister." : total >= 250 ? " Ein solider Barbier." : " Das Museum hat Fragen.");
        again(row, () => mount(root.closest(".lpg").parentNode, "bart"));
      }, 1700);
    };
    stop = () => { flying = false; cancelAnimationFrame(frame); clearTimeout(wait); };
    show();
  }

  // ---------- game 1: «Paare finden» ----------
  function paare(root) {
    const pick = ART.slice().sort(() => Math.random() - 0.5).slice(0, 6);
    const deck = [...pick, ...pick].sort(() => Math.random() - 0.5);
    let open = [], found = 0, moves = 0, lock = false;
    done = false; lastMove = 0;
    root.innerHTML = `<h2>Zeitvertreib: Finde die Paare</h2><p class="lpg-say">Jedes Gemälde hängt hier zweimal.</p>
      <div class="lpg-grid">${deck.map((a, i) => `<button type="button" class="lpg-card" data-i="${i}" aria-label="Karte ${i + 1}, verdeckt">
        <i class="lpg-back"><span class="lpg-eye"><b></b></span><span class="lpg-eye"><b></b></span></i>
        <i class="lpg-front"><img src="spiel/${a[0]}.webp" alt="" draggable="false"></i></button>`).join("")}</div>
      <div class="lpg-row"><span class="lpg-count">0 Züge</span></div>`;
    const say = root.querySelector(".lpg-say"), count = root.querySelector(".lpg-count"), row = root.querySelector(".lpg-row");
    const cards = [...root.querySelectorAll(".lpg-card")];
    const name = (i) => `${deck[i][1]} (${deck[i][2]})`;
    root.querySelector(".lpg-grid").onclick = (e) => {
      const c = e.target.closest(".lpg-card");
      if (!c || lock || c.classList.contains("up")) return;
      const i = +c.dataset.i;
      lastMove = Date.now();
      c.classList.add("up"); c.setAttribute("aria-label", name(i));
      open.push(i);
      if (open.length < 2) return;
      moves++; count.textContent = `${moves} ${moves === 1 ? "Zug" : "Züge"}`;
      const [a, b] = open; open = [];
      if (deck[a][0] === deck[b][0]) {
        found++;
        cards[a].classList.add("won"); cards[b].classList.add("won");
        say.textContent = `✓ ${name(a)}`;
        if (found === 6) {
          done = true;
          say.textContent = `Alle Paare gefunden, in ${moves} Zügen.` + (moves <= 9 ? " Stark!" : "");
          again(row, () => mount(root.closest(".lpg").parentNode, "paare"));
        }
        return;
      }
      lock = true;
      setTimeout(() => {
        for (const k of [a, b]) { cards[k].classList.remove("up"); cards[k].setAttribute("aria-label", `Karte ${k + 1}, verdeckt`); }
        lock = false;
      }, 900);
    };
    // the eyes on the backs look at the pointer
    const look = (e) => {
      if (!root.isConnected || !root.offsetParent) return;
      for (const p of root.querySelectorAll(".lpg-card:not(.up) .lpg-eye b")) {
        const r = p.parentNode.getBoundingClientRect();
        const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2);
        const d = Math.hypot(dx, dy) || 1, k = Math.min(1, d / 120) * r.width * 0.24;
        p.style.transform = `translate(${(dx / d) * k}px,${(dy / d) * k}px)`;
      }
    };
    addEventListener("pointermove", look, { passive: true });
    stop = () => removeEventListener("pointermove", look);
  }

  window.LPWaitGame = { mount, active: () => !done && Date.now() - lastMove < 25000 };
})();
