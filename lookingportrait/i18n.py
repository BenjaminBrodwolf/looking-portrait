"""English on the server, with the same list as the pages use (web/i18n-en.js, see web/i18n.js and docs/sprachen.md).

The pages are translated in the browser. This is for HTML that leaves the server as a file and must be English
without a script: the guide inside the ZIP. to_english(html) replaces every German text that has a line in the list.
"""
import html as _html
import json
import re
from functools import lru_cache
from pathlib import Path

LIST = Path(__file__).resolve().parent.parent / "web" / "i18n-en.js"
LINE = re.compile(r'^\s*("(?:[^"\\]|\\.)*")\s*:\s*("(?:[^"\\]|\\.)*")\s*,?\s*$')
SKIP = {"script", "style", "pre", "code", "textarea"}
ATTR = re.compile(r'\b(title|placeholder|aria-label|alt)="([^"]*)"')


@lru_cache(maxsize=1)
def _lists():
    exact, patterns = {}, []
    for line in LIST.read_text(encoding="utf-8").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        de, en = json.loads(m[1]), json.loads(m[2])
        if re.search(r"\{\d\}", de):
            order = [int(x) for x in re.findall(r"\{(\d)\}", de)]
            rx = "".join("(.*?)" if re.fullmatch(r"\{\d\}", p) else re.escape(p) for p in re.split(r"(\{\d\})", de))
            patterns.append((len(re.sub(r"\{\d\}", "", de)), re.compile("^" + rx + "$", re.S), order, en))
        else:
            exact[de] = en
    patterns.sort(key=lambda p: -p[0])
    return exact, patterns


def text(s: str, deep: int = 0) -> str:
    """One text in English. Without a line in the list it comes back as it is. Spaces around it stay."""
    n = re.sub(r"\s+", " ", s).strip()
    if not n:
        return s
    exact, patterns = _lists()
    out = exact.get(n)
    if out is None and deep < 3 and re.search(r"[A-Za-zÀ-ÿ]{2}", n):
        for _, rx, order, en in patterns:
            m = rx.match(n)
            if m:
                out = re.sub(r"\{(\d)\}", lambda d: text(m[order.index(int(d[1])) + 1] or "", deep + 1), en)
                break
    if out is None:
        return s
    return s[:len(s) - len(s.lstrip())] + out + s[len(s.rstrip()):]


def to_english(page: str) -> str:
    """An HTML page in English: texts between the tags and the attributes people see or hear. Code boxes stay."""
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
                part = ATTR.sub(lambda a: f'{a[1]}="{_html.escape(text(_html.unescape(a[2])), quote=True)}"', part)
            if tag == "html":
                part = part.replace('lang="de"', 'lang="en"')
            out.append(part)
        elif skip and skip[-1] != "button":
            out.append(part)
        else:
            t = text(_html.unescape(part))
            out.append(part if t == _html.unescape(part) else _html.escape(t, quote=False))
    return "".join(out)
