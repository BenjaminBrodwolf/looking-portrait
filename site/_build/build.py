#!/usr/bin/env python3
"""Build the public website from site/ (run by the Dockerfile, no extra packages).

    python3 _build/build.py <site dir> <out dir>

The source index.html holds German and English side by side (<span lang="de">, <span lang="en">).
Search engines need one address per language, so this makes:
  /            German only   (index.html)
  /en/         English only  (en/index.html)
with title, description, canonical, hreflang, Open Graph and structured data for each,
plus sitemap.xml and robots.txt. All other files are copied as they are.
"""
import datetime, html, json, re, shutil, sys
from pathlib import Path

ORIGIN = "https://lookingportrait.com"
PATHS = {"de": "/", "en": "/en/"}
MAIL = "hello@lookingportrait.com"
SEO = {
    "de": {
        "title": "Looking Portrait – Porträts, die zurückschauen",
        "description": "Aus einem Foto wird ein Porträt, das Ihren Besuchern mit Kopf und Augen folgt. "
                       "Kleine Kunstwerke für Team-Seiten und Startseiten. Ab CHF 7.",
        "og_description": "Aus einem Foto wird ein Porträt, das der Maus folgt. Ab CHF 7.",
        "og_alt": "Ein Porträt im Goldrahmen, das den Besucher ansieht",
        "locale": "de_CH",
        "service": "Interaktives Porträt, das der Maus folgt",
        "offers": [("Ein Porträt", "7", "Selber machen aus einem Foto, mit Einbau-Code. Erst gratis testen."),
                   ("Die Team-Seite", "390", "Bis 10 Personen, alle Porträts im gleichen Stil, mit Einbau.")],
        "switch": ("en", "EN", "English"),
    },
    "en": {
        "title": "Looking Portrait – Portraits that look back",
        "description": "One photo becomes a portrait that follows your visitors with its head and eyes. "
                       "Tiny artworks for team pages and landing pages. From CHF 7.",
        "og_description": "One photo becomes a portrait that follows the mouse. From CHF 7.",
        "og_alt": "A portrait in a gold frame that looks at the visitor",
        "locale": "en_GB",
        "service": "Interactive portrait that follows the mouse",
        "offers": [("One portrait", "7", "Do it yourself from one photo, with embed code. Try it free first."),
                   ("The team page", "390", "Up to 10 people, all portraits in one style, setup included.")],
        "switch": ("de", "DE", "Deutsch"),
    },
}
SKIP = {"_build", "Dockerfile", "nginx.conf", "README.md"}
# pages that exist in both languages: German at /x, English at /en/x (the legal pages are written by hand in site/en/)
BOTH = ["", "agb.html", "datenschutz.html", "impressum.html", "galerie/QUELLEN.html"]
EDITOR = "https://editor.lookingportrait.com/start"

# Language choice, put into every page that exists in both languages (LANG_JS).
# A person who chose a language (button, kept in the cookie lp_lang that the editor shares, and in localStorage)
# gets that language. Without a choice, the browser's language decides: German browser = German, every other = English.
# Search engines and link previews are never moved: they must see every address as it is.
LANG_JS = """<script>
(function () {
  var here = document.documentElement.lang === "en" ? "en" : "de", want = null;
  var m = document.cookie.match(/(?:^|;\\s*)lp_lang=(de|en)/);
  if (m) want = m[1];
  try { var s = localStorage.getItem("lp-lang"); if (!want && (s === "de" || s === "en")) want = s; } catch (e) {}
  function keep(l) {
    try { localStorage.setItem("lp-lang", l); } catch (e) {}
    var c = "lp_lang=" + l + "; Path=/; Max-Age=31536000; SameSite=Lax";
    document.cookie = c;
    if (/(^|\\.)lookingportrait\\.com$/.test(location.hostname)) document.cookie = c + "; Domain=lookingportrait.com; Secure";
  }
  if (!want) {
    if (navigator.webdriver || /bot|crawl|spider|slurp|preview|lighthouse|headless|facebookexternalhit|whatsapp|telegram|slack|embedly/i.test(navigator.userAgent)) want = here;
    else want = /^de\\b/i.test(navigator.language || "de") ? "de" : "en";
  }
  if (want !== here) {
    var p = location.pathname;
    location.replace((want === "en" ? "/en" + p : p.replace(/^\\/en\\//, "/")) + location.search + location.hash);
    return;
  }
  document.addEventListener("click", function (e) {
    var a = e.target.closest ? e.target.closest("a.lang[hreflang]") : null;
    if (a) keep(a.getAttribute("hreflang"));
  });
})();
</script>"""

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


def head(lang, page):
    s, url = SEO[lang], ORIGIN + PATHS[lang]
    img = f"{ORIGIN}/assets/og-{lang}.jpg"
    other = "en" if lang == "de" else "de"
    e = lambda v: html.escape(v, quote=True)
    graph = [
        {"@type": "Organization", "@id": ORIGIN + "/#org", "name": "Looking Portrait", "url": ORIGIN + "/",
         "logo": ORIGIN + "/assets/icon-512.png", "email": MAIL},
        {"@type": "WebSite", "@id": ORIGIN + "/#site", "name": "Looking Portrait", "url": ORIGIN + "/",
         "inLanguage": ["de", "en"], "publisher": {"@id": ORIGIN + "/#org"}},
        {"@type": "WebPage", "@id": url + "#page", "url": url, "name": s["title"], "description": s["description"],
         "inLanguage": lang, "isPartOf": {"@id": ORIGIN + "/#site"}, "primaryImageOfPage": img},
        {"@type": "Service", "@id": url + "#service", "name": "Looking Portrait", "serviceType": s["service"],
         "description": s["description"], "image": img, "url": url, "provider": {"@id": ORIGIN + "/#org"},
         "areaServed": ["CH", "DE", "AT", "LI"],
         "offers": [{"@type": "Offer", "name": n, "description": d, "price": p, "priceCurrency": "CHF",
                     "url": url + "#preise", "availability": "https://schema.org/InStock"} for n, p, d in s["offers"]]},
    ]
    q = faq(page)
    if q:
        graph.append({"@type": "FAQPage", "@id": url + "#faq", "inLanguage": lang, "mainEntity": q})
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")
    return "\n".join([
        f"<title>{e(s['title'])}</title>",
        f'<meta name="description" content="{e(s["description"])}">',
        '<meta name="robots" content="index,follow,max-image-preview:large">',
        f'<link rel="canonical" href="{url}">',
        f'<link rel="alternate" hreflang="de" href="{ORIGIN}{PATHS["de"]}">',
        f'<link rel="alternate" hreflang="en" href="{ORIGIN}{PATHS["en"]}">',
        f'<link rel="alternate" hreflang="x-default" href="{ORIGIN}{PATHS["en"]}">',
        f'<meta property="og:title" content="{e(s["title"])}">',
        f'<meta property="og:description" content="{e(s["og_description"])}">',
        '<meta property="og:type" content="website">',
        '<meta property="og:site_name" content="Looking Portrait">',
        f'<meta property="og:url" content="{url}">',
        f'<meta property="og:locale" content="{s["locale"]}">',
        f'<meta property="og:locale:alternate" content="{SEO[other]["locale"]}">',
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
    other, label, name = SEO[lang]["switch"]
    p = strip_lang(src, other)
    p = p.replace('<html lang="de" data-lang="de">', f'<html lang="{lang}" data-lang="{lang}">', 1)
    p, n = re.subn(r"<!--seo-->.*?<!--/seo-->", lambda m: head(lang, p), p, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("index.html: <!--seo--> … <!--/seo--> not found")
    # the language button becomes a real link to the other language's address
    p, n = re.subn(r'<button class="lang"[^>]*>.*?</button>',
                   f'<a class="lang" id="lang" href="{PATHS[other]}" hreflang="{other}" aria-label="{name}">{label}</a>',
                   p, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("index.html: language button not found")
    p = REL.sub(lambda m: f'{m.group(1)}="/', p).replace("url(assets/", "url(/assets/")
    p = p.replace('href="/./"', 'href="/"')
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


def main(src_dir, out_dir):
    src_dir, out_dir = Path(src_dir), Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(src_dir, out_dir, ignore=lambda d, names: [n for n in names if n in SKIP or n.startswith(".")])
    src = (src_dir / "index.html").read_text(encoding="utf-8")
    for lang, path in PATHS.items():
        target = out_dir / path.strip("/") / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page(src, lang), encoding="utf-8")
    for f in BOTH:  # the language choice in every page that has both languages
        for pre in ("", "en/"):
            t = out_dir / pre / (f or "index.html")
            h = t.read_text(encoding="utf-8")
            if "</head>" not in h:
                raise SystemExit(f"{t}: no </head>")
            t.write_text(h.replace("</head>", LANG_JS + "\n</head>", 1), encoding="utf-8")
    today = datetime.date.today().isoformat()
    alts = "".join(f'    <xhtml:link rel="alternate" hreflang="{h}" href="{ORIGIN}{PATHS[l]}"/>\n'
                   for h, l in (("de", "de"), ("en", "en"), ("x-default", "en")))
    urls = "".join(f"  <url>\n    <loc>{ORIGIN}{p}</loc>\n    <lastmod>{today}</lastmod>\n{alts}  </url>\n" for p in PATHS.values())
    (out_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        f"{urls}</urlset>\n", encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}/sitemap.xml\n", encoding="utf-8")
    print(f"built {out_dir}: / (de), /en/ (en), sitemap.xml, robots.txt")


if __name__ == "__main__":
    main(*sys.argv[1:3])
