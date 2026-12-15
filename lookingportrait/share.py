"""
Public demo links: one secret link per head, so friends can see and test a portrait without a login.

  /p/<token>/                 demo page: the portrait big, in several sizes, and how to build it in
  /p/<token>/manifest.json    the export's values (without server paths)
  /p/<token>/<file>.webp      only the images the manifest names
  /p/<token>/looking-portrait.js
  /p/<token>/<name>.zip       the export as ZIP, with GUIDE.html (German: ANLEITUNG.html)
  /anleitung                  the guide (also in every ZIP)

Files under /p/ are sent with CORS, so another web page (WordPress, Squarespace …) can load the
portrait straight from here with two lines of HTML.
"""
import html
import io
import json
import re
import secrets
import threading
import time
import zipfile
from pathlib import Path

from . import i18n
from .export import write_pages

TOKEN = re.compile(r"^[A-Za-z0-9_-]{12,40}$")
PUBLIC_KEYS = ("name", "alt", "sprite", "poster", "grid", "frame_size", "eye", "ratio", "patch", "extras", "player", "body",
               "mimik", "video", "crop")
IMAGE_EXTRAS = ("blink", "smile", "flow", "smile-flow", "detail")


class Shares:
    """token -> head folder (relative to the data folder), kept in <data>/.shares.json."""

    def __init__(self, data: Path):
        self.data = data
        self.file = data / ".shares.json"
        self.lock = threading.Lock()

    def _read(self) -> dict:
        try:
            return json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, d: dict):
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self.file)

    @staticmethod
    def _rel(head_dir: Path, data: Path) -> str:
        return head_dir.resolve().relative_to(data.resolve()).as_posix()

    def token(self, head_dir: Path) -> str | None:
        rel = self._rel(head_dir, self.data)
        return next((t for t, v in self._read().items() if v.get("dir") == rel), None)

    def create(self, head_dir: Path) -> str:
        with self.lock:
            old = self.token(head_dir)
            if old:
                return old
            d = self._read()
            t = secrets.token_urlsafe(12)
            d[t] = {"dir": self._rel(head_dir, self.data), "created": int(time.time())}
            self._write(d)
            return t

    def remove(self, head_dir: Path) -> bool:
        with self.lock:
            rel = self._rel(head_dir, self.data)
            d = self._read()
            gone = [t for t, v in d.items() if v.get("dir") == rel]
            for t in gone:
                del d[t]
            self._write(d)
            return bool(gone)

    def head(self, token: str) -> Path | None:
        """The head folder of a token, or None (unknown token, or the head was deleted)."""
        if not TOKEN.match(token or ""):
            return None
        v = self._read().get(token)
        if not v:
            return None
        p = (self.data / v["dir"]).resolve()
        if self.data.resolve() not in p.parents or not (p / "manifest.json").is_file():
            return None
        return p


def public_manifest(man: dict) -> dict:
    """Only what the browser needs. No photo paths, no render settings."""
    return {k: man[k] for k in PUBLIC_KEYS if k in man}


def public_files(man: dict) -> set[str]:
    ex = man.get("extras") or {}
    files = {man.get("sprite"), man.get("poster")} | {ex.get(k) for k in IMAGE_EXTRAS}
    files |= set((man.get("body") or {}).get("files") or [])  # body mode: body.json and its pictures
    files |= {f.get(k) for f in (man.get("mimik") or {}).values() for k in ("img", "flow")}  # more faces than the smile
    files.add((man.get("video") or {}).get("file"))  # the video it plays on a trigger
    return {f for f in files if f and "/" not in f and not f.startswith(".")}


def preview_image(d: Path, man: dict) -> bytes:
    """Picture for link previews (WhatsApp, iMessage, Slack …): 1200×630 JPEG, the face looking straight. Cached."""
    from PIL import Image
    cache = d / ".preview.jpg"
    src = [d / f for f in (man.get("poster"), man.get("sprite")) if f]
    if cache.is_file() and all(cache.stat().st_mtime >= p.stat().st_mtime for p in src if p.is_file()):
        return cache.read_bytes()
    if man.get("poster") and (d / man["poster"]).is_file():
        im = Image.open(d / man["poster"]).convert("RGB")
        ex, ey = (man.get("eye") or [0.5, 0.4])[:2]
    else:
        sheet = Image.open(d / man["sprite"]).convert("RGB")
        n = int(man.get("grid") or 7)
        fw, fh = sheet.width // n, sheet.height // n
        mid = n // 2
        im = sheet.crop((mid * fw, mid * fh, (mid + 1) * fw, (mid + 1) * fh))
        ex, ey = (man.get("eye") or [0.5, 0.42])[:2]
    W, H = 1200, 630
    f = max(W / im.width, H / im.height)
    im = im.resize((max(W, round(im.width * f)), max(H, round(im.height * f))), Image.LANCZOS)
    x = min(max(0, round(ex * im.width - W / 2)), im.width - W)
    y = min(max(0, round(ey * im.height - H * 0.42)), im.height - H)
    buf = io.BytesIO()
    im.crop((x, y, x + W, y + H)).save(buf, "JPEG", quality=85, optimize=True)
    try:
        cache.write_bytes(buf.getvalue())
    except OSError:
        pass
    return buf.getvalue()


def zip_export(d: Path, name: str, hosted: str | None = None, lang: str = "en") -> bytes:
    """The export folder as ZIP, with fresh pages (newest script) and the guide inside, in the language of the person."""
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    write_pages(d, man)  # older exports get the newest looking-portrait.js
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:  # webp is packed already
        for f in sorted(d.iterdir()):
            if f.is_file() and not f.name.startswith("."):
                z.write(f, f"{name}/{f.name}")
        if lang == "de":
            z.writestr(f"{name}/ANLEITUNG.html", guide(name, man, hosted, ""))
            z.writestr(f"{name}/GERECHNET-MIT.txt", render_note(man))
        else:
            z.writestr(f"{name}/GUIDE.html", i18n.to_english(guide(name, man, hosted, "")))
            z.writestr(f"{name}/MADE-WITH.txt", render_note(man, "en"))
    return buf.getvalue()


def render_note(man: dict, lang: str = "de") -> str:
    """What the frames were made with, as plain text (also in manifest.json under "render" and "settings")."""
    r = man.get("render") or {}
    en = lang == "en"
    lines = [f"{'Head' if en else 'Kopf'}: {man.get('name')}"]
    if man.get("variant_of") and man["variant_of"] != man.get("name"):
        lines.append(f"{'Variant of' if en else 'Variante von'}: {man['variant_of']}")
    if r.get("at"):
        where = "GPU" + (f" ({r['gpu']})" if r.get("gpu") else "") if r.get("where") == "gpu" else "Server"
        lines.append(f"{'Made' if en else 'Gerechnet'}: {r['at']} (UTC), {where}, {r.get('seconds', '?')} s"
                     + ((", quick sample" if en else ", Schnelltest") if r.get("preview") else ""))
    if r.get("photo"):
        lines.append(f"{'Photo' if en else 'Foto'}: {r['photo']}")
    lines.append("")
    lines.append("Values:" if en else "Werte:")
    for k, v in (r.get("settings") or {k: v for k, v in (man.get("settings") or {}).items() if k != "photo"}).items():
        lines.append(f"  {k}: {v}")
    if man.get("player"):
        lines.append("")
        lines.append("Feel (player):" if en else "Gefühl (player):")
        for k, v in man["player"].items():
            lines.append(f"  {k}: {v}")
    return "\n".join(lines) + "\n"


def snippets(name: str, man: dict, hosted: str | None) -> dict:
    """The HTML to paste: hosted (files stay on our server) and own (files on your own web space)."""
    hero = bool(man.get("poster"))
    style = "width:100%" if hero else "width:100%;max-width:400px"
    own = (f'<looking-portrait manifest="/{name}/manifest.json" style="{style}"></looking-portrait>\n'
           f'<script src="/{name}/looking-portrait.js" defer></script>')
    out = {"own": own}
    if hosted:
        out["hosted"] = (f'<looking-portrait manifest="{hosted}manifest.json" style="{style}"></looking-portrait>\n'
                         f'<script src="{hosted}looking-portrait.js" defer></script>')
    return out


_CSS = """
:root{--bg:#f6f3ec;--ink:#1d1b26;--muted:#686473;--line:#e2ddd2;--card:#fff;--accent:#5b3fd1;--accent-ink:#fff;--gold:#c9a14a;
  --code:#1d1b26;--code-ink:#f1eefc}
@media (prefers-color-scheme:dark){:root{--bg:#15141a;--ink:#efedf5;--muted:#a19dab;--line:#2c2a34;--card:#1d1c23;--accent:#a08bff;
  --accent-ink:#17112f;--code:#0e0d12;--code-ink:#e9e5fa}}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--accent)}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header.top{display:flex;align-items:center;gap:12px;padding:18px 0}
header.top b{font-weight:750;letter-spacing:.01em}
header.top .dot{width:12px;height:12px;border-radius:50%;background:var(--accent);box-shadow:16px 0 0 var(--gold)}
header.top .grow{flex:1}
h1{font-size:clamp(1.7rem,4vw,2.6rem);line-height:1.1;margin:.2em 0 .25em;letter-spacing:-.01em}
h2{font-size:1.45rem;margin:0 0 .4em}
h3{font-size:1.05rem;margin:1.2em 0 .3em}
p{margin:.4em 0}
.muted{color:var(--muted)}
.stage{display:grid;justify-items:center;gap:14px;padding:10px 0 34px}
.stage looking-portrait{width:min(78vw,520px);border-radius:50%;box-shadow:0 30px 70px -30px rgba(0,0,0,.45);outline:6px solid var(--gold);outline-offset:6px}
.stage looking-portrait[data-hero]{width:100%;max-width:1080px;border-radius:18px;outline:none}
section{padding:34px 0;border-top:1px solid var(--line)}
.cta{display:inline-block;background:var(--accent);color:var(--accent-ink);border:0;border-radius:999px;padding:.75em 1.4em;font:inherit;font-weight:700;cursor:pointer;text-decoration:none}
.btn{display:inline-block;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:10px;padding:.5em .95em;font:inherit;font-size:.95rem;cursor:pointer;text-decoration:none}
.sizes{display:flex;flex-wrap:wrap;gap:26px;align-items:flex-end}
.sizes figure{margin:0;display:grid;gap:8px;justify-items:center;max-width:100%}
.sizes figcaption{font-size:.85rem;color:var(--muted);white-space:nowrap}
@media (max-width:520px){.site nav span{display:none}header.top .btn[href]{display:none}}
.sizes figure looking-portrait{width:100%;border-radius:50%}
.sizes looking-portrait[data-hero]{border-radius:10px}
.site{border:1px solid var(--line);border-radius:14px;overflow:hidden;background:var(--card);box-shadow:0 20px 50px -30px rgba(0,0,0,.35)}
.site .bar{display:flex;gap:6px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line);font-size:.8rem;color:var(--muted)}
.site .bar i{width:10px;height:10px;border-radius:50%;background:var(--line)}
.site .bar span{margin-left:10px;background:var(--bg);border-radius:6px;padding:2px 10px}
.site .inner{display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:center;padding:30px}
.site .inner.hero{grid-template-columns:1fr;padding:0}
.site .inner.hero .text{padding:0 30px 30px}
.site nav{display:flex;gap:18px;font-size:.9rem;color:var(--muted);padding:14px 30px}
.site nav b{color:var(--ink);margin-right:auto}
.site looking-portrait{width:100%;border-radius:22px}
@media (max-width:720px){.site .inner{grid-template-columns:1fr}}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media (max-width:820px){.cols{grid-template-columns:1fr}}
.box{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:20px}
.box .tag{display:inline-block;font-size:.75rem;font-weight:700;text-transform:uppercase;letter-spacing:.06em;color:var(--accent);margin-bottom:.3em}
pre{position:relative;background:var(--code);color:var(--code-ink);border-radius:10px;padding:14px;padding-right:86px;font:13px/1.5 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;word-break:break-all;margin:.6em 0}
pre button{position:absolute;top:8px;right:8px;border:0;border-radius:7px;padding:.3em .7em;font:600 12px system-ui;cursor:pointer;background:var(--accent);color:var(--accent-ink)}
ol{padding-left:1.3em}
li{margin:.3em 0}
pre code{background:none;border:0;padding:0;font:inherit;color:inherit}
code{font:.9em ui-monospace,Menlo,Consolas,monospace;background:var(--card);border:1px solid var(--line);border-radius:5px;padding:0 .3em}
.made{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center}
.made>a{display:inline-flex;align-items:center;gap:22px;color:var(--ink);text-decoration:none;border:1px solid var(--line);background:var(--card);border-radius:999px;padding:.45em 1em .45em .9em}
footer{padding:30px 0 50px;color:var(--muted);font-size:.9rem;border-top:1px solid var(--line)}
table{border-collapse:collapse;width:100%;font-size:.95rem}
td,th{text-align:left;padding:.5em .6em;border-bottom:1px solid var(--line);vertical-align:top}
"""

_COPY_JS = """<script>
document.addEventListener("click", async (e) => {
  const b = e.target.closest("pre button"); if (!b) return;
  const t = b.parentElement.querySelector("code").textContent;
  try { await navigator.clipboard.writeText(t); }
  catch { const r = document.createRange(); r.selectNodeContents(b.parentElement.querySelector("code")); getSelection().removeAllRanges(); getSelection().addRange(r); document.execCommand("copy"); }
  b.textContent = "Kopiert ✓"; setTimeout(() => (b.textContent = "Kopieren"), 1600);
});
</script>"""


def _pre(code: str) -> str:
    return f'<pre><code>{html.escape(code)}</code><button type="button">Kopieren</button></pre>'


_TRIAL_CSS = """
.trial{background:var(--card);border:1px dashed var(--gold);border-radius:12px;padding:.6em 1em;margin:0 0 18px;font-size:.92rem}
looking-portrait{position:relative}
looking-portrait::after{content:"Test · lookingportrait.com";position:absolute;left:50%;bottom:6%;transform:translateX(-50%);
  background:rgba(0,0,0,.55);color:#fff;font:600 clamp(8px,2.6cqw,13px)/1 system-ui,sans-serif;padding:.45em .8em;border-radius:999px;
  white-space:nowrap;pointer-events:none;z-index:5;letter-spacing:.02em}
looking-portrait{container-type:inline-size}
"""


def demo_page(man: dict, token: str, base: str, paid: bool = True, lang: str = "en") -> str:
    """The public demo page of one head. base = absolute URL of /p/<token>/ (for the copy-paste code).
    paid=False (free trial, lookingportrait/billing.py): a small watermark on every portrait, and no embed code or ZIP."""
    name = man.get("name") or "portrait"
    alt = man.get("alt") or ""
    title = alt or name
    hero = bool(man.get("poster"))
    hz = " data-hero" if hero else ""
    tag = lambda style="": (f'<looking-portrait manifest="manifest.json"{hz}'
                            + (f' style="{style}"' if style else "") + "></looking-portrait>")
    sn = snippets(name, man, base)
    if hero:
        sizes = [("Ganze Breite", "width:100%"), ("Laptop-Spalte", "width:520px;max-width:100%"),
                 ("Handy", "width:320px;max-width:100%")]
        site = (f'<div class="inner hero"><nav><b>Muster AG</b><span>Angebot</span><span>Über uns</span><span>Kontakt</span></nav>'
                f'{tag()}<div class="text"><h3>Wir schauen genau hin.</h3>'
                f'<p class="muted">So sieht das Bild als grosses Titelbild aus. Fahr mit der Maus über den Knopf: '
                f'das Gesicht schaut hin und lächelt.</p>'
                f'<a class="cta" href="#einbauen" data-look-here>Kontakt aufnehmen</a></div></div>')
    else:
        sizes = [("Gross · 360 px", "width:360px;max-width:100%"), ("Karte · 200 px", "width:200px"),
                 ("Klein · 120 px", "width:120px"), ("Mini · 64 px", "width:64px")]
        site = (f'<nav><b>Muster AG</b><span>Angebot</span><span>Über uns</span><span>Kontakt</span></nav>'
                f'<div class="inner"><div><h3>Hallo, schön bist du da.</h3>'
                f'<p class="muted">So sieht der Kopf auf einer normalen Webseite aus. Fahr mit der Maus über den Knopf: '
                f'das Gesicht schaut hin und lächelt.</p>'
                f'<p><a class="cta" href="#einbauen" data-look-here>Kontakt aufnehmen</a></p></div>{tag()}</div>')
    figs = "".join(f'<figure style="{st}">{tag()}<figcaption>{html.escape(cap)}</figcaption></figure>' for cap, st in sizes)
    hosted = sn.get("hosted", "")
    page = _demo_html(name, title, base, tag, site, figs, hosted, sn)
    if lang != "de":  # what link previews (WhatsApp, Slack …) and search show; the page itself is translated by /i18n.js
        page = page.replace("Ein Porträt, das dich anschaut. Beweg die Maus – das Gesicht folgt dir.",
                            "A portrait that looks at you. Move the mouse – the face follows you.")
        page = page.replace("Ein Porträt, das dich anschaut. Öffne den Link und beweg die Maus.",
                            "A portrait that looks at you. Open the link and move the mouse.")
    if paid:
        return page
    a, b = page.index('  <section id="einbauen">'), page.index('  <footer class="made">')
    locked = ('  <section id="einbauen">\n    <h2>Auf die eigene Webseite</h2>\n'
              '    <div class="box"><p>Das ist eine <b>Test-Fassung</b>. Das Einbauen auf der eigenen Webseite und der ZIP '
              'kommen mit dem Freischalten. Dann ist auch das kleine Schild auf dem Bild weg.</p>'
              '<p>Ist das dein Portrait? <a href="/">Im Editor freischalten</a></p></div>\n  </section>\n\n')
    page = page[:a] + locked + page[b:]
    page = page.replace("</style>", _TRIAL_CSS + "</style>", 1)
    return page.replace('  <h1>', '  <p class="trial">Test-Fassung von <a href="https://lookingportrait.com">Looking Portrait</a>. '
                                    'Noch nicht freigeschaltet.</p>\n  <h1>', 1)


def _demo_html(name, title, base, tag, site, figs, hosted, sn) -> str:
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="robots" content="noindex">
<title>{html.escape(title)} · Looking Portrait</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<script src="/i18n.js"></script>
<meta name="description" content="Ein Porträt, das dich anschaut. Beweg die Maus – das Gesicht folgt dir.">
<meta property="og:type" content="website">
<meta property="og:url" content="{html.escape(base)}">
<meta property="og:title" content="{html.escape(title)} · Looking Portrait">
<meta property="og:description" content="Ein Porträt, das dich anschaut. Öffne den Link und beweg die Maus.">
<meta property="og:image" content="{html.escape(base)}vorschau.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<style>{_CSS}</style>
</head>
<body>
<div class="wrap">
  <header class="top"><span class="dot"></span><span style="width:12px"></span><b>Looking Portrait</b><span class="grow"></span>
    <button class="btn" type="button" id="share">Teilen</button>
    <a class="btn" href="#einbauen">Einbauen</a></header>
  <h1>{html.escape(title)}</h1>
  <p class="muted">Beweg die Maus. Auf dem Handy: tipp irgendwo hin oder zieh den Finger übers Bild.</p>
  <div class="stage">{tag()}</div>

  <section>
    <h2>So wirkt es auf einer Webseite</h2>
    <div class="site"><div class="bar"><i></i><i></i><i></i><span>www.muster-ag.ch</span></div>{site}</div>
  </section>

  <section>
    <h2>In jeder Grösse</h2>
    <p class="muted">Mehrere Köpfe auf einer Seite gehen. Alle schauen zur Maus.</p>
    <div class="sizes">{figs}</div>
  </section>

  <section id="einbauen">
    <h2>Selber einbauen: 2 Zeilen HTML</h2>
    <div class="cols">
      <div class="box"><span class="tag">Am einfachsten</span>
        <h3 style="margin-top:0">Direkt von hier laden</h3>
        <p>Kopiere diese 2 Zeilen in deine Seite. Fertig. Die Bilder bleiben auf unserem Server.</p>
        {_pre(hosted)}
        <p class="muted" style="font-size:.9rem">Geht in WordPress (Block «Individuelles HTML»), Squarespace (Code-Block),
          Webflow (Embed), Jimdo, Shopify und jeder normalen HTML-Seite.</p>
      </div>
      <div class="box"><span class="tag">Alles bei dir</span>
        <h3 style="margin-top:0">ZIP auf deine Webseite</h3>
        <ol><li><a href="{html.escape(name)}.zip" download>ZIP herunterladen</a> und entpacken.</li>
          <li>Den Ordner <code>{html.escape(name)}</code> in den Hauptordner deiner Webseite hochladen (z.&nbsp;B. per FTP).</li>
          <li>Diese 2 Zeilen dort einfügen, wo der Kopf sein soll:</li></ol>
        {_pre(sn["own"])}
      </div>
    </div>
    <p>Grösse ändern: <code>max-width:400px</code> ändern. Rund machen: <code>border-radius:50%</code> dazuschreiben.
      Alles Weitere: <a href="/anleitung">ausführliche Anleitung</a> (WordPress, Wix, Squarespace, mehrere Köpfe).</p>
  </section>

  <footer class="made"><a href="https://lookingportrait.com"><span class="dot"></span>Gemacht mit <b>Looking Portrait</b></a>
    <span class="muted">Dein eigenes Gesicht, das zurückschaut? <a href="https://lookingportrait.com">lookingportrait.com</a></span></footer>
</div>
<script src="looking-portrait.js" defer></script>
{_COPY_JS}
<script>
document.getElementById("share").onclick = async (e) => {{
  const url = location.href.split("#")[0];
  if (navigator.share) {{ try {{ await navigator.share({{ title: document.title, url }}); }} catch {{}} return; }}
  try {{ await navigator.clipboard.writeText(url); e.target.textContent = "Link kopiert ✓"; }} catch {{ prompt("Link:", url); }}
  setTimeout(() => (e.target.textContent = "Teilen"), 1800);
}};
</script>
</body>
</html>
"""


def guide(name: str = "mein-kopf", man: dict | None = None, hosted: str | None = None, lang_js: str = "/i18n.js") -> str:
    """The guide for the user, in simple German. In every ZIP (with the right name) and at /anleitung."""
    man = man or {}
    sn = snippets(name, man, hosted or "https://editor.lookingportrait.com/p/DEIN-LINK/")
    n = html.escape(name)
    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Anleitung: Looking Portrait einbauen</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
{f'<script src="{html.escape(lang_js)}"></script>' if lang_js else ""}
<style>{_CSS}
.wrap{{max-width:820px}}</style>
</head>
<body>
<div class="wrap">
<header class="top"><span class="dot"></span><span style="width:12px"></span><b>Looking Portrait</b></header>
<h1>So baust du deinen Kopf ein</h1>
<p class="muted">Du brauchst nur 2 Zeilen HTML. Kein Plugin, keine Programmier-Kenntnisse.</p>

<section>
<h2>Weg A: direkt vom Demo-Link laden (am einfachsten)</h2>
<p>Auf deiner Demo-Seite steht der Code schon mit deinem Link. Er sieht so aus:</p>
{_pre(sn["hosted"])}
<p>Kopiere ihn in deine Seite, an die Stelle, wo der Kopf sein soll. Fertig.</p>
</section>

<section>
<h2>Weg B: alles auf deiner eigenen Webseite</h2>
<ol>
<li>ZIP entpacken. Du bekommst einen Ordner <code>{n}</code>.</li>
<li>Den ganzen Ordner in den Hauptordner deiner Webseite hochladen (FTP, Datei-Manager deines Hosters).</li>
<li>Diese 2 Zeilen dort einfügen, wo der Kopf sein soll:</li>
</ol>
{_pre(sn["own"])}
<p>Testen ohne Webseite: im Ordner <code>standalone.html</code> doppelklicken. Das ist alles in einer Datei.</p>
</section>

<section>
<h2>Grösse und Form</h2>
<p>Alles im <code>style="…"</code>:</p>
<table>
<tr><td><code>width:100%;max-width:400px</code></td><td>so breit wie Platz ist, aber höchstens 400 Pixel</td></tr>
<tr><td><code>width:120px</code></td><td>feste Grösse, z.&nbsp;B. für Team-Karten</td></tr>
<tr><td><code>border-radius:50%</code></td><td>rund</td></tr>
<tr><td><code>border-radius:16px</code></td><td>weiche Ecken</td></tr>
</table>
<p>Der Kopf schaut zu einem Knopf, wenn die Maus darauf ist, und lächelt: schreib <code>data-look-here</code> in den Knopf,
z.&nbsp;B. <code>&lt;a href="/kontakt" data-look-here&gt;Kontakt&lt;/a&gt;</code>.</p>
<p>Kannst du an deinem Knopf nichts ändern? Dann schreib im Editor den CSS-Selektor von deinem Knopf ins Feld «Welcher Knopf ist es auf deiner Seite?» (Schritt «Anpassen»). Das ist gespeichert und gilt von selbst. Du kannst den Selektor auch selbst in die Zeile schreiben:</p>
<p><code>&lt;looking-portrait … look-here=".kaufen-knopf"&gt;</code></p>
</section>

<section>
<h2>Mehr Mimik und Video</h2>
<p>Das geht nur, wenn dein Portrait damit erstellt ist. Im Editor: Schritt «Anpassen», «Mehr Mimik» und «Video im Portrait».</p>
<table>
<tr><td><code>data-lp-mimik="zwinkern"</code></td><td>in einem Knopf: Das Portrait zwinkert, wenn die Maus auf dem Knopf ist. Auch möglich: <code>brauen</code>, <code>skeptisch</code></td></tr>
<tr><td><code>data-lp-video</code></td><td>in einem Knopf: Ein Klick spielt das Video im Portrait einmal ab</td></tr>
</table>
<p>Beispiel: <code>&lt;button data-lp-video&gt;Sag hallo&lt;/button&gt;</code></p>
<h3>Was macht das Portrait wann?</h3>
<p>Im Editor wählst du pro Moment, was das Portrait macht. Das ist gespeichert und gilt von selbst. Du kannst es auch selbst in die Zeile schreiben:</p>
<p><code>&lt;looking-portrait … react="hover:smile tap:zwinkern idle:brauen"&gt;</code></p>
<table>
<tr><th>Moment</th><th>Wann</th></tr>
<tr><td><code>hover</code></td><td>Die Maus ist auf deinem Knopf (<code>data-look-here</code> oder dein Selektor)</td></tr>
<tr><td><code>near</code></td><td>Die Maus ist nah am Gesicht</td></tr>
<tr><td><code>click</code></td><td>Ein Klick auf deinen Knopf</td></tr>
<tr><td><code>tap</code></td><td>Ein Klick auf das Portrait</td></tr>
<tr><td><code>idle</code></td><td>Die Maus steht ein paar Sekunden still</td></tr>
<tr><td><code>leave</code></td><td>Die Maus verlässt die Seite</td></tr>
<tr><td><code>show</code></td><td>Das Portrait kommt ins Bild</td></tr>
</table>
<p>Nach dem Doppelpunkt steht, was das Portrait macht: <code>smile</code>, <code>brauen</code>, <code>zwinkern</code>, <code>skeptisch</code> oder <code>video</code>.</p>
</section>

<section>
<h2>Mehrere Köpfe auf einer Seite</h2>
<p>Einfach mehrere <code>&lt;looking-portrait …&gt;</code>-Zeilen einfügen. Die <code>&lt;script …&gt;</code>-Zeile braucht es nur einmal pro Seite.
Alle Köpfe schauen gleichzeitig zur Maus. Getestet mit 24 Köpfen auf einer Seite.</p>
<p>Tipp für viele kleine Köpfe: im Editor bei «Grösse» 240 bis 360 wählen. Dann lädt jeder Kopf schnell.</p>
</section>

<section>
<h2>Baukasten-Systeme</h2>
<table>
<tr><th>System</th><th>So geht es</th></tr>
<tr><td><b>WordPress</b><br><span class="muted">(Gutenberg)</span></td><td>Block hinzufügen → «Individuelles HTML» → Code einfügen → Aktualisieren.
  Bei Elementor: Widget «HTML». Bei Bricks: Element «Code», «Execute code» einschalten.</td></tr>
<tr><td><b>Squarespace</b></td><td>Seite bearbeiten → Block «Code» → Code einfügen. Braucht ein Abo mit Code-Blöcken (nicht im kleinsten Abo).</td></tr>
<tr><td><b>Webflow</b></td><td>Element «Code Embed» auf die Seite ziehen → Code einfügen.</td></tr>
<tr><td><b>Wix</b></td><td>Hinzufügen → «Einbetten» → «HTML einbetten» → «Code» → einfügen. <br>
  <span class="muted">Achtung: Wix zeigt den Code in einem eigenen Rahmen. Der Kopf folgt der Maus dann nur, wenn sie über dem Kopf ist.</span></td></tr>
<tr><td><b>Shopify</b></td><td>Theme anpassen → Abschnitt «Benutzerdefiniertes Liquid» → Code einfügen.</td></tr>
<tr><td><b>Jimdo</b></td><td>Element «Widget/HTML» → Code einfügen.</td></tr>
</table>
</section>

<section>
<h2>Gut zu wissen</h2>
<ul>
<li>Handy: der Kopf schaut dorthin, wo man tippt oder den Finger bewegt.</li>
<li>Der Kopf lädt erst, kurz bevor man ihn sieht. Die Seite bleibt schnell.</li>
<li>Wer im Handy «Bewegung reduzieren» eingeschaltet hat, sieht keine Animation.</li>
<li>Kopf nicht sichtbar? Prüfe, ob der Pfad im Code zum Ordner passt (Gross-/Kleinschreibung!).</li>
</ul>
</section>
<footer>Fragen? <a href="mailto:hello@lookingportrait.com">hello@lookingportrait.com</a></footer>
</div>
{_COPY_JS}
</body>
</html>
"""
