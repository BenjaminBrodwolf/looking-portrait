"""The languages on the server, with the same lists as the pages use (web/i18n-<code>.js, see web/i18n.js and docs/sprachen.md).

German is the language the texts are written in. Every other language has a list "German text": "its text".
A language is there as soon as its list is (web/i18n-fr.js = French). A text without a line in the list of a language
is taken from the English list, and without a line there it stays German.

The pages are translated in the browser. This is for texts that leave the server: mails (t), the guide inside the ZIP
(translate), the text for the payment page.
"""
import html as _html
import json
import re
from functools import lru_cache
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
LINE = re.compile(r'^\s*("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")\s*,?\s*$')
SKIP = {"script", "style", "pre", "code", "textarea"}
ATTR = re.compile(r'\b(title|placeholder|aria-label|alt)="([^"]*)"')
TAGS = {"zh": "zh-Hans", "pt": "pt-BR"}  # what goes into <html lang="…"> when it is not the code itself


@lru_cache(maxsize=1)
def langs() -> tuple:
    """Every language we have: English first (the standard), German, then the others by their code."""
    more = sorted(f.stem[5:] for f in WEB.glob("i18n-??.js") if f.stem[5:] != "en")
    return ("en", "de", *more)


def known(lang, default: str = "en") -> str:
    """lang when we have it, else the default."""
    return lang if lang in langs() else default


def from_browser(accept: str) -> str:
    """The language for an Accept-Language header: its first language when we have it, else English."""
    return known((accept or "").strip().lower()[:2])


def html_lang(lang: str) -> str:
    return TAGS.get(lang, lang)


def read(lang: str) -> dict:
    """The list of one language as it is in its file: {German text: text}."""
    out = {}
    f = WEB / f"i18n-{lang}.js"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            m = LINE.match(line)
            if m:
                out[json.loads(m[1])] = json.loads(m[2])
    return out


@lru_cache(maxsize=None)
def _lists(lang: str = "en"):
    src = read("en")
    if lang != "en":
        src.update(read(lang))
    exact, patterns = {}, []
    for de, en in src.items():
        if re.search(r"\{\d\}", de):
            order = [int(x) for x in re.findall(r"\{(\d)\}", de)]
            rx = "".join("(.*?)" if re.fullmatch(r"\{\d\}", p) else re.escape(p) for p in re.split(r"(\{\d\})", de))
            patterns.append((len(re.sub(r"\{\d\}", "", de)), re.compile("^" + rx + "$", re.S), order, en))
        else:
            exact[de] = en
    patterns.sort(key=lambda p: -p[0])
    return exact, patterns, src


def t(lang: str, german: str, *parts) -> str:
    """A German text with {0}, {1} … in the language, with the parts put in. For mails and other texts made on the server."""
    s = german if lang == "de" else _lists(known(lang))[2].get(german, german)
    return re.sub(r"\{(\d)\}", lambda m: str(parts[int(m[1])]) if int(m[1]) < len(parts) else m[0], s)


def text(s: str, lang: str = "en", deep: int = 0) -> str:
    """One text in the language. Without a line in the list it comes back as it is. Spaces around it stay."""
    n = re.sub(r"\s+", " ", s).strip()
    if not n or lang == "de":
        return s
    exact, patterns, _ = _lists(known(lang))
    out = exact.get(n)
    if out is None and deep < 3 and re.search(r"[A-Za-zÀ-ÿ]{2}", n):
        for _, rx, order, en in patterns:
            m = rx.match(n)
            if m:
                out = re.sub(r"\{(\d)\}", lambda d: text(m[order.index(int(d[1])) + 1] or "", lang, deep + 1), en)
                break
    if out is None:
        return s
    return s[:len(s) - len(s.lstrip())] + out + s[len(s.rstrip()):]


def translate(page: str, lang: str = "en") -> str:
    """An HTML page in the language: texts between the tags and the attributes people see or hear. Code boxes stay."""
    if lang == "de":
        return page
    out, skip = [], []
    for part in re.split(r"(<[^>]+>)", page):
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9-]+)", part)
            tag = m[2].lower() if m else ""
            if m and m[1]:
                if skip and skip[-1] == tag:
                    skip.pop()
            elif tag in SKIP or (tag == "button" and skip):
                if not part.endswith("/>"):
                    skip.append(tag)
            if not skip or skip[-1] == "button":
                part = ATTR.sub(lambda a: f'{a[1]}="{_html.escape(text(_html.unescape(a[2]), lang), quote=True)}"', part)
            if tag == "html":
                part = part.replace('lang="de"', f'lang="{html_lang(lang)}"')
            out.append(part)
        elif skip and skip[-1] != "button":
            out.append(part)
        else:
            t = text(_html.unescape(part), lang)
            out.append(part if t == _html.unescape(part) else _html.escape(t, quote=False))
    return "".join(out)


def to_english(page: str) -> str:
    return translate(page, "en")
