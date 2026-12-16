"""More languages for the web site, made from the English pages (used by build.py, see docs/sprachen.md).

A language is one file: site/_i18n/<code>.json
    {"name": "Français", "label": "FR", "tag": "fr", "locale": "fr_FR",
     "seo": {...},                       the texts for the head of the start page (as SEO in build.py)
     "paths": {"/eyes-follow-cursor.html": "/fr/le-portrait-suit-la-souris.html"},   optional own addresses
     "texts": {"English text": "Texte français", ...}}

The key of a text is the English text as it is in the page, in one piece per paragraph (heading, list item, cell …).
Tags inside a piece (<a>, <b>, <em>, <br> …) are written as numbers, so a translation can move them:
    "Read the <1>terms</1> and the <2>privacy policy</2>."  ->  "Lisez les <1>conditions</1> et la <2>politique …</2>."
    <3/> is a tag without content (<br>, a picture, a code word).
Texts in attributes (alt, title, aria-label, placeholder, description in the head) are keys too, as plain text.
A text without a translation stays English; the build lists it.
"""
import html
import json
import re
from pathlib import Path

# tags that are part of a sentence. Every other tag ends a piece of text.
INLINE = {"a", "b", "strong", "em", "i", "span", "br", "small", "sup", "sub", "u", "mark", "abbr", "kbd", "wbr", "s", "q", "cite", "img"}
TOKEN = re.compile(r"(<!--.*?-->|<(script|style|pre|textarea|svg|code)\b[^>]*>.*?</\2\s*>|<[^>]+>)", re.S | re.I)
ATTR = re.compile(r'\b(alt|title|aria-label|placeholder|data-alt-en)="([^"]*)"')
META = re.compile(r'\b(?:name|property)="(?:description|og:title|og:description|og:image:alt|twitter:title|twitter:description)"')
CONTENT = re.compile(r'\bcontent="([^"]*)"')
LETTER = re.compile(r"[^\W\d_]")
MARK = re.compile(r"<(/?)(\d+)(/?)>")


def load(folder):
    """Every language file in the folder, as {code: data}, in the order of the file names."""
    out = {}
    for f in sorted(Path(folder).glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        d.setdefault("tag", f.stem)
        d.setdefault("label", f.stem.upper())
        d.setdefault("texts", {})
        d.setdefault("paths", {})
        out[f.stem] = d
    return out


def _norm(s):
    return re.sub(r"\s+", " ", s)


def _tokens(page):
    """The page as a list of (kind, text): "t" text, "o"/"c" opening/closing inline tag, "v" inline tag without content,
    "x" everything that ends a piece of text."""
    out = []
    parts = TOKEN.split(page)
    for i in range(0, len(parts), 3):
        if parts[i]:
            out.append(("t", parts[i], ""))
        if i + 1 >= len(parts):
            break
        tag, atom = parts[i + 1], (parts[i + 2] or "").lower()
        if atom in ("svg", "code"):
            out.append(("v", tag, atom))
        elif atom or tag.startswith("<!"):
            out.append(("x", tag, ""))
        else:
            m = re.match(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)", tag)
            name = m[2].lower() if m else ""
            if name not in INLINE or 'translate="no"' in tag:
                out.append(("x", tag, name))
            elif m[1]:
                out.append(("c", tag, name))
            elif name in ("br", "wbr", "img") or tag.endswith("/>"):
                out.append(("v", tag, name))
            else:
                out.append(("o", tag, name))
    return out


def _piece(run):
    """One run of text and inline tags -> (before, key, tags, after). key is None when there is nothing to translate."""
    # an element without text inside (drawn eyes, an icon) counts as one tag without content
    stack, merged = [], []
    for k, t, name in run:
        if k == "o":
            stack.append(len(merged))
        elif k == "c" and stack and merged[stack[-1]][2] == name:
            a = stack.pop()
            if not any(x[0] == "t" and x[1].strip() for x in merged[a + 1:]):
                merged[a:] = [("v", "".join(x[1] for x in merged[a:]) + t, name)]
                continue
        elif k == "c":
            stack.clear()
        merged.append((k, t, name))
    run = merged
    pair, stack = {}, []
    kinds = [k for k, _, _ in run]
    for i, (k, _, name) in enumerate(run):
        if k == "o":
            stack.append(i)
        elif k == "c":
            if stack and run[stack[-1]][2] == name:
                pair[stack.pop()] = i
            else:
                kinds[i] = "v"  # a closing tag whose start is outside this piece
    for i in stack:
        kinds[i] = "v"  # an opening tag whose end is outside this piece
    blank = lambda i: kinds[i] == "v" or (kinds[i] == "t" and not run[i][1].strip())
    lo, hi = 0, len(run) - 1
    while lo <= hi:
        if blank(lo):
            lo += 1
        elif blank(hi):
            hi -= 1
        elif kinds[lo] == "o" and pair.get(lo) == hi:
            lo, hi = lo + 1, hi - 1
        else:
            break
    raw = lambda a, b: "".join(t for _, t, _ in run[a:b])
    if lo > hi or not any(kinds[i] == "t" and LETTER.search(html.unescape(run[i][1])) for i in range(lo, hi + 1)):
        return raw(0, len(run)), None, {}, ""
    tags, num, key = {}, {}, []
    for i in range(lo, hi + 1):
        k, t = kinds[i], run[i][1]
        if k == "t":
            key.append(_norm(t))
        elif k == "o":
            n = len(set(num.values())) + 1
            num[i] = num[pair[i]] = n
            tags[f"<{n}>"] = t
            key.append(f"<{n}>")
        elif k == "c":
            n = num[i]
            tags[f"</{n}>"] = t
            key.append(f"</{n}>")
        else:
            n = num[i] = len(set(num.values())) + 1
            tags[f"<{n}/>"] = t
            key.append(f"<{n}/>")
    key = "".join(key)
    lead, trail = key[:len(key) - len(key.lstrip())], key[len(key.rstrip()):]
    return raw(0, lo) + lead, key.strip(), tags, trail + raw(hi + 1, len(run))


def _walk(page, texts, missing, found):
    out, run = [], []

    def flush():
        if run:
            emit(list(run))
            run.clear()

    def emit(part):
        # elements side by side with nothing but spaces between them (links of a menu) are one piece each
        depth, start, chunks, loose = 0, 0, [], False
        stack = []
        for i, (k, t, name) in enumerate(part):
            if k == "o":
                if not stack:
                    start = i
                stack.append(name)
            elif k == "c" and stack and stack[-1] == name:
                stack.pop()
                if not stack:
                    chunks.append((start, i + 1))
            elif not stack and ((k == "t" and t.strip()) or k == "c"):
                loose = True
        if stack or loose or len(chunks) < 2:
            return one(part)
        pos = 0
        for a, b in chunks:
            out.append("".join(t for _, t, _ in part[pos:a]))
            emit(part[a:b])
            pos = b
        out.append("".join(t for _, t, _ in part[pos:]))

    def one(part):
        before, key, tags, after = _piece(part)
        if key is None:
            out.append(before)
            return
        if found is not None and key not in found:
            found.append(key)
        tr = texts.get(key)
        # a translation may leave a tag out (a play on words that only works in English), but not use it twice or invent one
        if tr is not None and (set(MARK.findall(tr)) - set(MARK.findall(key)) or len(set(MARK.findall(tr))) != len(MARK.findall(tr))):
            missing.setdefault(key, "the tags <1> … of the translation do not fit")
            tr = None
        if tr is None:
            missing.setdefault(key, "")
            tr = key
        out.append(before + MARK.sub(lambda m: tags[m[0]], tr) + after)

    def attr(value):
        key = _norm(html.unescape(value)).strip()
        if not key or not LETTER.search(key):
            return value
        if found is not None and key not in found:
            found.append(key)
        tr = texts.get(key)
        if tr is None:
            missing.setdefault(key, "")
            return value
        return html.escape(tr, quote=True)

    for kind, text, name in _tokens(page):
        if kind != "x":
            if kind in ("o", "v") and name not in ("svg", "code"):
                text = ATTR.sub(lambda m: f'{m[1]}="{attr(m[2])}"', text)
            run.append((kind, text, name))
            continue
        flush()
        if not text.startswith("<!") and name not in ("script", "style", "pre", "textarea") and not re.match(r"<(script|style|pre|textarea)\b", text, re.I):
            text = ATTR.sub(lambda m: f'{m[1]}="{attr(m[2])}"', text)
            if name == "meta" and META.search(text):
                text = CONTENT.sub(lambda m: f'content="{attr(m[1])}"', text)
        out.append(text)
    flush()
    return "".join(out)


def translate(page, texts, missing=None):
    """The page in the other language. missing (a dict) collects every English text without a translation."""
    return _walk(page, texts, {} if missing is None else missing, None)


def keys(page):
    """Every text of the page that a language file can translate, in the order of the page."""
    found = []
    _walk(page, {}, {}, found)
    return found
