#!/usr/bin/env python3
"""Build the public website from site/ (run by the Dockerfile, no extra packages).

    python3 _build/build.py <site dir> <out dir>

The source index.html holds German and English side by side (<span lang="de">, <span lang="en">).
Search engines need one address per language, so this makes:
  /            English only  (index.html)      English is the main language of the site
  /de/         German only   (de/index.html)
The legal pages and the gallery sources are written by hand, German in site/, English in site/en/. They are moved
to their public addresses (MOVE): English at /terms.html …, German under /de/. Links between pages are rewritten.
nginx.conf sends the old addresses (German at /, English under /en/) to the new ones.
The guide page (portraet-folgt-der-maus.html, written by hand in both languages like the legal pages) is for people
who search for "eyes follow cursor" / «Porträt folgt der Maus». It is in the sitemap too (GUIDES).
with title, description, canonical, hreflang, Open Graph and structured data for each,
plus sitemap.xml and robots.txt. All other files are copied as they are.

More languages (French, Italian, Spanish, Chinese …) are made from the English pages: one file per language in
site/_i18n/<code>.json holds the translated texts (see translate.py). Their pages are at /<code>/…
A new language is a new file there, nothing else. A text without a translation stays English and the build lists it;
`--strict` makes that an error (tools/test_site_lang.js runs the build that way).
"""
import datetime, html, json, re, shutil, sys
from urllib.parse import urljoin, urlsplit
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import translate  # noqa: E402

ORIGIN = "https://lookingportrait.com"
MAIL = "hello@lookingportrait.com"
SEO = {
    "de": {
        "title": "Looking Portrait – Porträts, die der Maus folgen",
        "description": "Aus einem Foto wird ein Porträt, das auf Ihrer Website mit Kopf und Augen dem Mauszeiger folgt. "
                       "Für Team-Seiten und Startseiten. Gratis testen, ab 7 CHF, EUR oder USD.",
        "og_description": "Aus einem Foto wird ein Porträt, das der Maus folgt. Gratis testen, ab 7 CHF, EUR oder USD.",
        "og_alt": "Ein Porträt im Goldrahmen, das den Besucher ansieht",
        "locale": "de_CH",
        "service": "Interaktives Porträt, das der Maus folgt",
        "offers": [("Ein Porträt", "7", "Selber machen aus einem Foto, mit Einbau-Code. Erst gratis testen."),
                   ("Das Team-Paket", "50", "10 Porträts, eine Zahlung. Selber machen im Editor, ein Foto pro Person.")],
        "name": "Deutsch", "label": "DE", "tag": "de",
    },
    "en": {
        "title": "Looking Portrait – Portraits that follow your cursor",
        "description": "One photo becomes a portrait whose head and eyes follow the cursor on your website. "
                       "For team pages and landing pages. Try it free, from 7 USD, EUR or CHF.",
        "og_description": "One photo becomes a portrait that follows the mouse. Try it free, from 7 USD, EUR or CHF.",
        "og_alt": "A portrait in a gold frame that looks at the visitor",
        "locale": "en_GB",
        "service": "Interactive portrait that follows the mouse",
        "offers": [("One portrait", "7", "Do it yourself from one photo, with embed code. Try it free first."),
                   ("The team pack", "50", "10 portraits, one payment. Do it yourself in the editor, one photo per person.")],
        "name": "English", "label": "EN", "tag": "en",
    },
}
ORDER = ["fr", "it", "es", "pt", "zh", "ja"]  # the order of the other languages in the menu (after English and German); a new one goes to the end
SKIP = {"_build", "_i18n", "Dockerfile", "nginx.conf", "README.md"}
# pages that exist in both languages. In the source: German at /x, English at /en/x.
BOTH = ["", "agb.html", "datenschutz.html", "impressum.html", "galerie/QUELLEN.html", "portraet-folgt-der-maus.html"]
# source address -> public address. Keep nginx.conf in step (old addresses are redirected).
MOVE = {
    "/": "/de/", "/agb.html": "/de/agb.html", "/datenschutz.html": "/de/datenschutz.html",
    "/impressum.html": "/de/impressum.html", "/galerie/QUELLEN.html": "/de/galerie/QUELLEN.html",
    "/en/": "/", "/en/agb.html": "/terms.html", "/en/datenschutz.html": "/privacy.html",
    "/en/impressum.html": "/legal.html", "/en/galerie/QUELLEN.html": "/gallery/sources.html",
    "/portraet-folgt-der-maus.html": "/de/portraet-folgt-der-maus.html",
    "/en/portraet-folgt-der-maus.html": "/eyes-follow-cursor.html",
}
# more pages for the sitemap, as {language: public address}. Each page carries its own title, canonical and hreflang.
GUIDES = [{"en": "/eyes-follow-cursor.html", "de": "/de/portraet-folgt-der-maus.html"}]  # the other languages come by themselves
LINK = re.compile(r'\b(href|src|poster|data-portrait|manifest)="([^"]*)"')
EDITOR = "https://editor.lookingportrait.com/start"

# Language choice, put into every page that exists in several languages (LANG_JS).
# A person who chose a language (menu, kept in the cookie lp_lang that the editor shares, and in localStorage)
# gets that language. Without a choice, the browser's language decides; a language we do not have = English.
# Search engines and link previews are never moved: they must see every address as it is.
LANG_JS = """<script>
(function () {
  var alt = ALT_URLS, here = "HERE", want = null;  // this page in every language
  var m = document.cookie.match(/(?:^|;\\s*)lp_lang=([a-z]{2})/);
  if (m && alt[m[1]]) want = m[1];
  try { var s = localStorage.getItem("lp-lang"); if (!want && alt[s]) want = s; } catch (e) {}
  function keep(l) {
    try { localStorage.setItem("lp-lang", l); } catch (e) {}
    var c = "lp_lang=" + l + "; Path=/; Max-Age=31536000; SameSite=Lax";
    document.cookie = c;
    if (/(^|\\.)lookingportrait\\.com$/.test(location.hostname)) document.cookie = c + "; Domain=lookingportrait.com; Secure";
  }
  if (!want) {
    if (navigator.webdriver || /bot|crawl|spider|slurp|preview|lighthouse|headless|facebookexternalhit|whatsapp|telegram|slack|embedly/i.test(navigator.userAgent)) want = here;
    else { var b = (navigator.language || "en").slice(0, 2).toLowerCase(); want = alt[b] ? b : "en"; }
  }
  if (want !== here) {
    window.lpMoving = true;  // the visit is counted on the page the person lands on (COUNT_JS)
    location.replace(alt[want] + location.search + location.hash);  // this page in the other language
    return;
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("a[hreflang][data-lang-pick], a.lang[hreflang]") : null;
    if (a) keep(a.getAttribute("data-lang-pick") || a.getAttribute("hreflang").slice(0, 2));
    var open = document.querySelector("details.langpick[open]");
    if (open && !open.contains(e.target)) open.removeAttribute("open");
  });
})();
</script>"""
# Count the visit, without a cookie and without anything kept on the device (put into every page, COUNT_JS).
# The page tells our own editor server its address and the site the person came from. The server finds the country
# from the IP address and does not keep the address (lookingportrait/visits.py, docs/statistik.md).
# It runs after LANG_JS: a person who is moved to another language is counted there, once.
# credentials "include": the editor's login cookie goes along, so the server can leave out the logged-in admin.
COUNT_URL = "https://editor.lookingportrait.com/api/visit"
COUNT_JS = """<script>
(function () {
  if (window.lpMoving || navigator.webdriver || !/(^|\\.)lookingportrait\\.com$/.test(location.hostname)) return;
  var r = "";
  try { if (document.referrer && new URL(document.referrer).hostname !== location.hostname) r = document.referrer.split(/[?#]/)[0].slice(0, 200); } catch (e) {}
  function go() {
    try { fetch("COUNT_URL", { method: "POST", body: JSON.stringify({ p: location.pathname, r: r }), mode: "no-cors", keepalive: true, credentials: "include" }).catch(function () {}); } catch (e) {}
  }
  if (document.visibilityState === "prerender") document.addEventListener("visibilitychange", go, { once: true }); else go();
})();
</script>""".replace("COUNT_URL", COUNT_URL)
# the language menu (LANG_JS keeps the choice). The look comes from the page (class "lang" on the start page).
LANG_CSS = """<style>
.langpick{position:relative;display:inline-block;border:0!important;padding:0!important;margin:0}
.langpick>summary{list-style:none;cursor:pointer;display:inline-block;white-space:nowrap;font-family:inherit;font-size:14px;font-weight:700}
.langpick>summary::-webkit-details-marker{display:none}
.langpick>summary::after{content:none}
.langpick>div{position:absolute;left:0;top:calc(100% + 6px);z-index:60;display:grid;gap:2px;min-width:9em;padding:6px;text-align:left;
  background:var(--paper,var(--bg,#fff));color:var(--ink,#111);border:2px solid currentColor;border-radius:12px;box-shadow:3px 3px 0 currentColor}
nav:not(.legal) .langpick>div,header .langpick>div{left:auto;right:0}
details.langpick>div a[data-lang-pick]{display:block!important;padding:4px 10px;border-radius:8px;text-decoration:none!important;font-weight:600;font-size:14px;white-space:nowrap;color:inherit}
.langpick>div a:hover,.langpick>div a:focus-visible{background:rgba(128,128,128,.2)}
:lang(zh) em,:lang(zh) i,:lang(ja) em,:lang(ja) i,:lang(zh) strong,:lang(ja) strong,:lang(zh) .marquee div,:lang(ja) .marquee div{font-style:normal}
:lang(zh) h1,:lang(ja) h1{font-size:clamp(2.3rem,5.6vw,4.8rem);line-height:1.12;letter-spacing:0;word-break:keep-all;overflow-wrap:anywhere}
:lang(zh) h2,:lang(ja) h2{line-height:1.2;letter-spacing:0}
</style>"""
PICK = "<!--langpick-->"

REL = re.compile(r'\b(src|href|poster|data-portrait|manifest)="(?!#|/|https?:|mailto:|data:)')


def strip_lang(text, drop):
    """Remove every <span lang="drop">…</span>, also when it has spans inside."""
    open_re = re.compile(r'<span lang="%s"[^>]*>' % drop)
    tag_re = re.compile(r"<span\b|</span>")
    out, pos = [], 0
    while True:
        m = open_re.search(text, pos)
        if not m:
            break
        depth, i = 1, m.end()
        while depth:
            t = tag_re.search(text, i)
            if not t:
                raise SystemExit(f"span lang={drop} at {m.start()} is not closed")
            depth += 1 if t.group() == "<span" else -1
            i = t.end()
        out.append(text[pos:m.start()])
        pos = i
    return "".join(out) + text[pos:]


def plain(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s))).replace("­", "").strip()


def faq(page):
    qa = re.findall(r"<details><summary>(.*?)</summary>\s*<p>(.*?)</p></details>", page, re.S)
    return [{"@type": "Question", "name": plain(q), "acceptedAnswer": {"@type": "Answer", "text": plain(a)}} for q, a in qa]


def hreflang(lang):
    """The language code for search engines. A language file can give its own ("hreflang"), else the tag of the page."""
    return SEO[lang].get("hreflang") or SEO[lang]["tag"]


def crumbs(page, lang, alts):
    """Structured data: the path Start page > this page (for the guide pages)."""
    name = plain(re.search(r"<title>(.*?)</title>", page, re.S)[1]).split(" | ")[0]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Looking Portrait", "item": ORIGIN + alts[lang]},
        {"@type": "ListItem", "position": 2, "name": name}]}


def alternates(alts):
    """The <link rel="alternate"> lines for one page: every language, and English for all other languages."""
    return "\n".join([f'<link rel="alternate" hreflang="{hreflang(l)}" href="{ORIGIN}{u}">' for l, u in alts.items()]
                     + [f'<link rel="alternate" hreflang="x-default" href="{ORIGIN}{alts["en"]}">'])


def head(lang, page, alts):
    s, url = SEO[lang], ORIGIN + alts[lang]
    img = f"{ORIGIN}/assets/og-{lang if lang == 'de' else 'en'}.jpg"
    e = lambda v: html.escape(v, quote=True)
    graph = [
        {"@type": "Organization", "@id": ORIGIN + "/#org", "name": "Looking Portrait", "url": ORIGIN + "/",
         "logo": ORIGIN + "/assets/icon-512.png", "email": MAIL},
        {"@type": "WebSite", "@id": ORIGIN + "/#site", "name": "Looking Portrait", "url": ORIGIN + "/",
         "inLanguage": [SEO[l]["tag"] for l in alts], "publisher": {"@id": ORIGIN + "/#org"}},
        {"@type": "WebPage", "@id": url + "#page", "url": url, "name": s["title"], "description": s["description"],
         "inLanguage": s["tag"], "isPartOf": {"@id": ORIGIN + "/#site"}, "primaryImageOfPage": img},
        {"@type": "Service", "@id": url + "#service", "name": "Looking Portrait", "serviceType": s["service"],
         "description": s["description"], "image": img, "url": url, "provider": {"@id": ORIGIN + "/#org"},
         "areaServed": ["CH", "DE", "AT", "LI"] if lang in ("de", "en") else "Worldwide",
         "offers": [{"@type": "Offer", "name": n, "description": d, "price": p, "priceCurrency": c,
                     "url": url + "#preise", "availability": "https://schema.org/InStock"}
                    for n, p, d in s["offers"] for c in ("CHF", "EUR", "USD")]},
    ]
    q = faq(page)
    if q:
        graph.append({"@type": "FAQPage", "@id": url + "#faq", "inLanguage": s["tag"], "mainEntity": q})
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")
    return "\n".join([
        f"<title>{e(s['title'])}</title>",
        f'<meta name="description" content="{e(s["description"])}">',
        '<meta name="robots" content="index,follow,max-image-preview:large">',
        f'<link rel="canonical" href="{url}">',
        alternates(alts),
        f'<meta property="og:title" content="{e(s["title"])}">',
        f'<meta property="og:description" content="{e(s["og_description"])}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Looking Portrait">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:locale" content="{s["locale"]}">',
        *[f'<meta property="og:locale:alternate" content="{SEO[l]["locale"]}">' for l in alts if l != lang],
        f'<meta property="og:image" content="{img}">',
        '<meta property="og:image:width" content="1200">',
        '<meta property="og:image:height" content="630">',
        f'<meta property="og:image:alt" content="{e(s["og_alt"])}">',
        '<meta name="twitter:card" content="summary_large_image">',
        '<meta name="theme-color" content="#f5efe3">',
        '<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">',
        f'<script type="application/ld+json">{ld}</script>',
    ])


def page(src, lang):
    """The start page in German or English, still without its head (<!--seo-->) and with PICK where the language menu goes."""
    other = "en" if lang == "de" else "de"
    p = strip_lang(src, other)
    p = p.replace('<html lang="de" data-lang="de">', f'<html lang="{lang}" data-lang="{lang}">', 1)
    p, n = re.subn(r"<!--seo-->.*?<!--/seo-->", "<!--seo--><!--/seo-->", p, count=1, flags=re.S)  # filled at the end (head)
    if n != 1:
        raise SystemExit("index.html: <!--seo--> … <!--/seo--> not found")
    p, n = re.subn(r'<button class="lang"[^>]*>.*?</button>', PICK, p, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("index.html: language button not found")
    p = REL.sub(lambda m: f'{m.group(1)}="/', p).replace("url(assets/", "url(/assets/")
    p = p.replace('href="/./"', 'href="/"')
    if lang == "en":  # links inside the page stay in this language (source addresses, moved at the end)
        p = re.sub(r'href="/(#[^"]*)?"', lambda m: f'href="/en/{m.group(1) or ""}"', p)
    if lang == "en":  # picture descriptions (alt) are German in the source
        p = re.sub(r'(data-alt-en="([^"]*)"><img [^>]*?alt=")[^"]*"', lambda m: m.group(1) + m.group(2) + '"', p)
        for de, en in (("Frau mit lila Mütze", "Woman with a purple beanie"), ("Die Prinzessin spricht", "The princess speaks"),
                       ("Madame Leblanc zwinkert", "Madame Leblanc winks"), ("Mona Lisa staunt", "Mona Lisa is amazed")):
            p = p.replace(f'="{de}"', f'="{en}"')
    if lang == "en":  # the links go to the English pages; the editor opens in English
        for f in BOTH[1:]:
            p = p.replace(f'href="/{f}"', f'href="/en/{f}"')
        p = p.replace(f'href="{EDITOR}"', f'href="{EDITOR}?lang=en"')
    else:
        p = p.replace(f'href="{EDITOR}"', f'href="{EDITOR}?lang=de"')
    if f'<span lang="{other}"' in p:
        raise SystemExit(f"{lang}: text of the other language is left")
    return p


SRC = {"de": "/", "en": "/en/"}  # where the two languages are in the source (see MOVE)
SWITCH = re.compile(r'<a class="lang" hreflang="\w+" lang="\w+" href="[^"]*">[^<]*</a>')  # the link to the other language in a page written by hand
JS_TEXT = re.compile(r'(\b(?:en|den): ")([^"\\]*)(")')  # English texts inside the script of the start page


def other_language(h, lang, texts, urls, missing):
    """An English page (public addresses) in one more language: texts, links, language marks."""
    info = SEO[lang]
    h = translate.translate(h, texts, missing)

    def js(m):  # texts in scripts: the doodled team of the start page, structured data of the guide page
        if m[2] not in texts:
            missing.setdefault(m[2], "")
        return m[1] + texts.get(m[2], m[2]).replace('"', '\\"') + m[3]

    def ld(m):
        def walk(v):
            if isinstance(v, dict):
                return {k: (info["tag"] if k == "inLanguage" and x == "en" else walk(x)) for k, x in v.items()}
            if isinstance(v, list):
                return [walk(x) for x in v]
            if isinstance(v, str):
                if v.startswith(ORIGIN) and v[len(ORIGIN):] in urls:
                    return ORIGIN + urls[v[len(ORIGIN):]]
                return texts.get(v, v)
            return v
        return m[1] + json.dumps(walk(json.loads(m[2])), ensure_ascii=False).replace("</", "<\\/") + m[3]

    h = re.sub(r'(<script type="application/ld\+json">)(.*?)(</script>)', ld, h, flags=re.S)
    h = re.sub(r"<script>.*?</script>", lambda m: JS_TEXT.sub(js, m[0]), h, flags=re.S)

    def fix(m):  # links to pages that exist in this language
        v = m.group(2)
        u = urlsplit(v)
        if u.scheme or u.netloc or u.path not in urls:
            return m.group(0)
        return f'{m.group(1)}="{urls[u.path]}{"?" + u.query if u.query else ""}{"#" + u.fragment if u.fragment else ""}"'
    h = LINK.sub(fix, h)
    for en, own in urls.items():  # canonical and og:url of pages written by hand
        h = h.replace(f'<link rel="canonical" href="{ORIGIN}{en}">', f'<link rel="canonical" href="{ORIGIN}{own}">')
        h = h.replace(f'<meta property="og:url" content="{ORIGIN}{en}">', f'<meta property="og:url" content="{ORIGIN}{own}">')
    h = h.replace(f"{EDITOR}?lang=en", f"{EDITOR}?lang={lang}")
    h = re.sub(r'<html lang="en"', f'<html lang="{info["tag"]}"', h, count=1)  # data-lang stays "en": it picks the texts in the page's script
    h = h.replace('<span lang="en">', f'<span lang="{info["tag"]}">')
    h = h.replace('<meta property="og:locale" content="en_GB">', f'<meta property="og:locale" content="{info["locale"]}">')
    return h


def finish(h, lang, alts, start):
    """The last steps for every page: head of the start page, language menu, language choice, links to the other languages."""
    info = SEO[lang]
    if start:
        h = re.sub(r"<!--seo-->.*?<!--/seo-->", lambda m: head(lang, h, alts), h, count=1, flags=re.S)
    else:  # a page written by hand: its own lines for the other languages are replaced by the full list
        h, n = re.subn(r'(<link rel="alternate" hreflang="[^"]*" href="[^"]*">\s*)+', lambda m: alternates(alts) + "\n", h, count=1)
        h = re.sub(r'(<meta property="og:locale:alternate" content="[^"]*">\s*)+',
                   lambda m: "".join(f'<meta property="og:locale:alternate" content="{SEO[l]["locale"]}">\n' for l in alts if l != lang), h, count=1)
    items = "".join(f'<a href="{u}" hreflang="{SEO[l]["tag"]}" lang="{SEO[l]["tag"]}" data-lang-pick="{l}">{html.escape(SEO[l]["name"])}</a>'
                    for l, u in alts.items() if l != lang)
    label = info["label"] if start else html.escape(info["name"])
    menu = (f'<details class="langpick" id="lang"><summary class="lang" aria-label="Language: {html.escape(info["name"])}">'
            f'{label} ▾</summary><div>{items}</div></details>')
    if h.count(PICK) != 1:
        raise SystemExit(f"{alts[lang]}: the place for the language menu is missing")
    h = h.replace(PICK, menu)
    js = LANG_JS.replace("ALT_URLS", json.dumps(alts)).replace("HERE", lang)
    return h.replace("</head>", LANG_CSS + "\n" + js + "\n" + COUNT_JS + "\n</head>", 1)


def moved(html_text, at):
    """A page from the source address `at`, with every link to a moved page (and every relative link) made right."""
    def fix(m):
        v = m.group(2)
        if not v or v.startswith(("#", "mailto:", "http:", "https:", "data:", "tel:", "javascript:")):
            return m.group(0)
        u = urlsplit(urljoin("http://x" + at, v))
        rest = ("?" + u.query if u.query else "") + ("#" + u.fragment if u.fragment else "")
        return f'{m.group(1)}="{MOVE.get(u.path, u.path)}{rest}"'
    return LINK.sub(fix, html_text)


def main(src_dir, out_dir, strict=False):
    src_dir, out_dir = Path(src_dir), Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir, ignore=lambda d, names: [n for n in names if n in SKIP or n.startswith(".")])
    more = translate.load(src_dir / "_i18n")  # the languages made from the English pages
    more = dict(sorted(more.items(), key=lambda kv: (ORDER.index(kv[0]) if kv[0] in ORDER else len(ORDER), kv[0])))
    for code, d in more.items():
        SEO[code] = {**d["seo"], "name": d["name"], "label": d["label"], "tag": d["tag"], "locale": d["locale"], "hreflang": d.get("hreflang")}
    src = (src_dir / "index.html").read_text(encoding="utf-8")
    for lang, path in SRC.items():
        target = out_dir / path.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page(src, lang), encoding="utf-8")
    # every page, German and English: links fixed, moved to its public address
    pages, groups = {}, []  # public address -> (HTML, language, group); group = {language: public address} of one page
    for f in BOTH:
        group = {"en": MOVE["/en/" + f], "de": MOVE["/" + f]}
        groups.append(group)
        for lang, pre in (("en", "/en/"), ("de", "/")):
            t = out_dir / (pre + (f or "index.html")).lstrip("/")
            h = t.read_text(encoding="utf-8")
            if "</head>" not in h:
                raise SystemExit(f"{t}: no </head>")
            if f:
                h, n = SWITCH.subn(PICK, h, count=1)
                if n != 1:
                    raise SystemExit(f"{t}: no link to the other language (<a class=\"lang\" hreflang lang href>)")
            pages[group[lang]] = (moved(h, pre + f), lang, group)
            t.unlink()
    shutil.rmtree(out_dir / "en")
    # the other languages, from the English pages
    missing = {}
    for code, d in more.items():
        urls = {g["en"]: d["paths"].get(g["en"]) or f"/{code}{g['en']}" for g in groups}
        miss = missing[code] = {}
        for g in groups:
            g[code] = urls[g["en"]]
            pages[g[code]] = (other_language(pages[g["en"]][0], code, d["texts"], urls, miss), code, g)
    for url, (h, lang, group) in pages.items():
        h = finish(h, lang, group, start=group is groups[0])
        if "<!--faq-ld-->" in h:  # a page that asks for it gets its questions as structured data
            ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": faq(h)},
                            ensure_ascii=False).replace("</", "<\\/")
            bc = json.dumps(crumbs(h, lang, groups[0]), ensure_ascii=False).replace("</", "<\\/")
            h = h.replace("<!--faq-ld-->", f'<script type="application/ld+json">{ld}</script>\n<script type="application/ld+json">{bc}</script>', 1)
        t = out_dir / (url + ("index.html" if url.endswith("/") else "")).lstrip("/")
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(h, encoding="utf-8")
    today = datetime.date.today().isoformat()
    urls = ""
    guides = {g["en"] for g in GUIDES}
    for group in [groups[0]] + [g for g in groups if g["en"] in guides]:
        alts = "".join(f'    <xhtml:link rel="alternate" hreflang="{h}" href="{ORIGIN}{u}"/>\n'
                       for h, u in [(hreflang(l), u) for l, u in group.items()] + [("x-default", group["en"])])
        urls += "".join(f"  <url>\n    <loc>{ORIGIN}{p}</loc>\n    <lastmod>{today}</lastmod>\n{alts}  </url>\n" for p in group.values())
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        f"{urls}</urlset>\n", encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n", encoding="utf-8")
    print(f"built {out_dir}: {len(groups)} pages in {len(SEO)} languages ({', '.join(SEO)}), sitemap.xml, robots.txt")
    left = 0
    for code, miss in missing.items():
        left += len(miss)
        for k, why in miss.items():
            print(f"  {code}: no translation ({why or 'stays English'}): {k[:110]}")
    if left and strict:
        raise SystemExit(f"{left} texts have no translation (site/_i18n/*.json)")
    return missing


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    main(args[0], args[1], strict="--strict" in sys.argv)
