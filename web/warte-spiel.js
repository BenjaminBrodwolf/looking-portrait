/*
 * A small game for the waiting time in the light editor (web/einfach.html, step 2): find the pairs.
 * 12 cards, 6 old-master portraits (public domain, the same as in the web site's gallery; pictures in web/spiel/).
 * The backs of the cards have eyes that follow the pointer.
 *
 *   LPWaitGame.mount(element)   builds the game into the element (again = a new round)
 *   LPWaitGame.active()         true while somebody is playing (a move in the last 25 s, round not finished)
 */
(() => {
  const ART = [
    ["monalisa", "Mona Lisa", "Leonardo da Vinci, um 1503"],
    ["rembrandt", "Selbstbildnis", "Rembrandt, 1660"],
    ["vangogh", "Selbstbildnis", "Vincent van Gogh, 1887"],
    ["pareja", "Juan de Pareja", "Diego Velázquez, 1650"],
    ["leblanc", "Madame Leblanc", "J. A. D. Ingres, 1823"],
    ["broglie", "Princesse de Broglie", "J. A. D. Ingres, 1853"],
    ["frau_rot", "Junge Frau in Rot", "Mumienporträt, um 100 n. Chr."],
  ];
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
@media (prefers-reduced-motion:reduce){.lpg-card{transition:none}.lpg-card.won{animation:none}}
`;
  let lastMove = 0, done = true, styled = false;

  function mount(root) {
    if (!styled) { const st = document.createElement("style"); st.textContent = CSS; document.head.append(st); styled = true; }
    const pick = ART.slice().sort(() => Math.random() - 0.5).slice(0, 6);
    const deck = [...pick, ...pick].sort(() => Math.random() - 0.5);
    let open = [], found = 0, moves = 0, lock = false;
    done = false; lastMove = 0;
    root.innerHTML = `<div class="lpg"><h2>Zeitvertreib: Finde die Paare</h2><p class="lpg-say">Jedes Gemälde hängt hier zweimal.</p>
      <div class="lpg-grid">${deck.map((a, i) => `<button type="button" class="lpg-card" data-i="${i}" aria-label="Karte ${i + 1}, verdeckt">
        <i class="lpg-back"><span class="lpg-eye"><b></b></span><span class="lpg-eye"><b></b></span></i>
        <i class="lpg-front"><img src="spiel/${a[0]}.webp" alt="" draggable="false"></i></button>`).join("")}</div>
      <div class="lpg-row"><span class="lpg-count">0 Züge</span></div></div>`;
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
          const again = document.createElement("button");
          again.type = "button"; again.textContent = "Nochmal"; again.onclick = () => mount(root);
          row.append(again);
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
    if (mount.look) removeEventListener("pointermove", mount.look);
    mount.look = look;
    addEventListener("pointermove", look, { passive: true });
  }

  window.LPWaitGame = { mount, active: () => !done && Date.now() - lastMove < 25000 };
})();
