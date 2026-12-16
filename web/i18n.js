/* Language of the editor pages: German (the pages as written), English, and every language in LANGS.

   The pages are written in German. For another language, this script replaces the texts on the page with the
   ones from i18n-<code>.js (a list "German text": "text in that language"). It also watches the page, so texts
   that scripts add later are replaced too. A text that is not in the list of the language is taken from the
   English list (i18n-en.js). A text that is not there either stays German.

   Which language: ?lang=fr in the address, else what the person chose before (menu, kept in localStorage and
   in the cookie lp_lang, which the server reads for the emails), else the browser's language (a language we
   do not have = English).

   Add it as the FIRST script of a page:  <script src="i18n.js"></script>
   New German text on a page? Add a line to i18n-en.js (and to the other lists, else that text is English there).
   `python tools/test_i18n.py` lists what is missing.
   A new language: a list i18n-<code>.js (window.LookingPortrait<CODE> = {…}) and a line in LANGS here. See docs/sprachen.md. */
(function () {
  "use strict";
  var me = document.currentScript, base = me ? me.src.replace(/[^/]*$/, "") : "";
  var KEY = "lp-lang";
  // code: [name in the menu, form of dates and numbers, <html lang>]. The server knows a language by its list file.
  var LANGS = {
    en: ["English", "en-GB"], de: ["Deutsch", "de-CH"], fr: ["Français", "fr-FR"], it: ["Italiano", "it-IT"], es: ["Español", "es-ES"],
    pt: ["Português", "pt-BR", "pt-BR"], zh: ["中文", "zh-CN", "zh-Hans"], ja: ["日本語", "ja-JP"]
  };
  function stored() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function cookie() { var m = document.cookie.match(/(?:^|;\s*)lp_lang=([a-z]{2})/); return m && m[1]; }
  function remember(l) {
    try { localStorage.setItem(KEY, l); } catch (e) { /* private mode */ }
    var c = "lp_lang=" + l + "; Path=/; Max-Age=31536000; SameSite=Lax";
    document.cookie = c;
    // the web site and the editor share the choice
    if (/(^|\.)lookingportrait\.com$/.test(location.hostname)) document.cookie = c + "; Domain=lookingportrait.com; Secure";
  }
  var ok = function (l) { return l && LANGS.hasOwnProperty(l) ? l : null; };
  var fromUrl = null;
  try { fromUrl = ok(new URLSearchParams(location.search).get("lang")); } catch (e) { /* old browser */ }
  var chosen = fromUrl || ok(cookie()) || ok(stored());  // the cookie first: the web site and the editor share it
  var lang = chosen || ok((navigator.language || "en").slice(0, 2).toLowerCase()) || "en";
  if (fromUrl || cookie() !== lang) remember(lang);  // the server reads the cookie (emails in this language)
  var dry = stored() === "collect";  // test mode: German stays, texts without an English line are listed
  if (dry) lang = "de";
  var missing = [];

  var api = window.LookingPortraitLang = {
    lang: lang,
    locale: LANGS[lang][1],  // for dates and numbers: date.toLocaleString(LookingPortraitLang.locale)
    langs: LANGS,
    set: function (l) {
      if (!ok(l)) return;
      remember(l);
      if (/[?&]lang=/.test(location.search)) { var u = new URL(location.href); u.searchParams.delete("lang"); location.replace(u.href); } else location.reload();
    },
    t: function (s) { return s; },
    missing: missing,  // texts on this page that have no English line (also names and numbers)
  };
  document.documentElement.lang = LANGS[lang][2] || lang;

  // ---- the currency for prices: CHF, EUR or USD (the number is the same in each)
  // A choice is kept in the cookie lp_cur (the web site and the editor share it; the server reads it).
  // No choice yet: a guess from the time zone of the device (Switzerland = CHF, rest of Europe = EUR, else USD).
  var CUR = ["CHF", "EUR", "USD"];
  function curGuess() {
    var tz = "";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) { /* old browser */ }
    if (/^Europe\/(Zurich|Vaduz|Busingen)$/.test(tz)) return "CHF";
    if (/^(Europe\/|Atlantic\/(Canary|Madeira|Azores|Faroe)|Arctic\/)/.test(tz)) return "EUR";
    if (tz) return "USD";
    return /-(ch|li)\b/i.test(navigator.language || "") ? "CHF" : "USD";
  }
  window.LookingPortraitCurrency = {
    all: CUR,
    // list = what the server offers; first = what the account used before
    get: function (list, first) {
      list = list && list.length ? list : CUR;
      var m = document.cookie.match(/(?:^|;\s*)lp_cur=(CHF|EUR|USD)/), want = [m && m[1], first, curGuess()];
      for (var i = 0; i < want.length; i++) if (want[i] && list.indexOf(want[i]) >= 0) return want[i];
      return list[0];
    },
    set: function (c) {
      if (CUR.indexOf(c) < 0) return;
      var s = "lp_cur=" + c + "; Path=/; Max-Age=31536000; SameSite=Lax";
      document.cookie = s;
      if (/(^|\.)lookingportrait\.com$/.test(location.hostname)) document.cookie = s + "; Domain=lookingportrait.com; Secure";
    },
  };

  // ---- the language menu
  function button() {
    if (document.getElementById("lpLang") || window.top !== window) return;
    var b = document.createElement("select");
    b.id = "lpLang"; b.setAttribute("data-no-i18n", "");
    b.title = "Language"; b.setAttribute("aria-label", "Language");
    Object.keys(LANGS).forEach(function (l) {
      var o = document.createElement("option");
      o.value = l; o.textContent = LANGS[l][0]; o.lang = LANGS[l][2] || l; o.selected = l === lang;
      b.appendChild(o);
    });
    b.onchange = function () { api.set(b.value); };
    var head = document.querySelector("body > header nav.links");  // light editor: beside «Abmelden»; else a corner of the page
    var css = "font:inherit;font-size:.8rem;font-weight:650;border:1px solid currentColor;border-radius:999px;" +
      "background:none;color:inherit;opacity:.7;padding:.2rem .45rem;cursor:pointer;flex:none;max-width:8.5rem;";
    if (head) head.appendChild(b);
    else { css += "position:fixed;bottom:10px;left:12px;z-index:99;background:var(--panel,var(--bg,#fff));opacity:.9;"; document.body.appendChild(b); }
    b.style.cssText = css;
  }
  if (document.body) button(); else document.addEventListener("DOMContentLoaded", button);

  if (lang === "de" && !dry) return;

  // ---- not German: load the lists now (before the page is drawn), then translate. English is under every other language
  document.write('<script src="' + base + 'i18n-en.js"><\/script>');
  if (lang !== "en" && !dry) document.write('<script src="' + base + "i18n-" + lang + '.js"><\/script>');
  var exact = null, patterns = null, english = Object.create(null);
  // The page is read while the lists load. Nothing is translated before the list of the language is there
  // (else a text would become English and stay English).
  var LIST = "LookingPortrait" + lang.toUpperCase();
  function ready() { return lang === "en" || dry || !!window[LIST] || document.readyState !== "loading"; }
  function prepare() {
    var src = window.LookingPortraitEN || {}, own = lang === "en" || dry ? null : window[LIST];
    if (own) { var all = {}, k; for (k in src) all[k] = src[k]; for (k in own) all[k] = own[k]; src = all; }
    exact = Object.create(null); patterns = [];
    Object.keys(src).forEach(function (k) {
      if (/\{\d\}/.test(k)) {
        var n = [];
        var re = k.split(/(\{\d\})/).map(function (p) {
          var m = p.match(/^\{(\d)\}$/);
          if (m) { n.push(+m[1]); return "([\\s\\S]*?)"; }
          return p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        }).join("");
        patterns.push({ re: new RegExp("^" + re + "$"), n: n, en: src[k], lit: k.replace(/\{\d\}/g, "").length });
      } else { exact[k] = src[k]; english[src[k]] = 1; }
    });
    patterns.sort(function (a, b) { return b.lit - a.lit; });  // the most specific first
  }
  var norm = function (s) { return s.replace(/\s+/g, " ").trim(); };
  var LETTER = /[A-Za-zÀ-ÿ]{2}/;
  function one(s, deep) {  // s is normalized; returns the English text or null
    if (!exact) prepare();
    if (s in exact) return exact[s];
    if (!LETTER.test(s)) return null;
    for (var i = 0; i < patterns.length; i++) {
      var p = patterns[i], m = p.re.exec(s);
      if (!m) continue;
      return p.en.replace(/\{(\d)\}/g, function (_, d) {
        var v = m[p.n.indexOf(+d) + 1] || "";
        if (deep > 2 || !v) return v;
        var lead = v.match(/^\s*/)[0], tail = v.match(/\s*$/)[0], t = one(norm(v), (deep || 0) + 1);
        if (t == null && v.indexOf(", ") > 0) return v.split(", ").map(function (x) { var e = one(norm(x), 3); return e == null ? x : e; }).join(", ");
        return t == null ? v : lead + t + tail;
      });
    }
    return null;
  }
  var done = new WeakMap();
  function text(s, where) {  // keeps the spaces around the text
    var n = norm(s);
    if (!n || !ready()) return null;
    var t = one(n, 0);
    if (t == null) {
      if (LETTER.test(n) && !english[n] && missing.indexOf(n) < 0 && missing.length < 2000) { missing.push(n); if (window.__lpMiss) window.__lpMiss(n); }
      return null;
    }
    if (dry) return null;
    return s.match(/^\s*/)[0] + t + s.match(/\s*$/)[0];
  }
  api.t = function (s) { var t = text(String(s)); return t == null ? s : t; };

  var ATTRS = ["title", "placeholder", "aria-label", "alt", "label"];
  var SKIP = { SCRIPT: 1, STYLE: 1, PRE: 1, CODE: 1, TEXTAREA: 1, NOSCRIPT: 1 };
  function skipped(el) {
    for (; el && el.nodeType === 1; el = el.parentNode) {
      if (el.hasAttribute("data-no-i18n") || el.isContentEditable) return true;
      if (el.tagName === "BUTTON") return false;  // «Kopieren» sits inside the code box
      if (SKIP[el.tagName]) return true;
    }
    return false;
  }
  function node(n) {
    if (!ready()) return;  // comes again at DOMContentLoaded
    if (n.nodeType === 3) {
      var v = n.nodeValue;
      if (done.get(n) === v || !n.parentNode || skipped(n.parentNode)) return;
      var t = text(v);
      if (t != null && t !== v) { n.nodeValue = t; v = t; }
      done.set(n, v);
      return;
    }
    if (n.nodeType !== 1 || skipped(n)) return;
    attrs(n);
    for (var c = n.firstChild; c; c = c.nextSibling) node(c);
  }
  function attrs(el) {
    for (var i = 0; i < ATTRS.length; i++) {
      var a = ATTRS[i], v = el.getAttribute(a);
      if (v) { var t = text(v); if (t != null && t !== v) el.setAttribute(a, t); }
    }
    if (el.tagName === "INPUT" && /^(button|submit)$/.test(el.type) && el.value) {
      var b = text(el.value); if (b != null) el.value = b;
    }
    if (el.tagName === "A") link(el);
  }
  // links to the web site: the pages of the language (German under /de/, English at the top, the others under /<code>/
  // with the English file names: site/_build/build.py)
  var SITE = { "": "", "agb.html": "terms.html", "datenschutz.html": "privacy.html", "impressum.html": "legal.html" };
  function link(a) {
    var h = a.getAttribute("href") || "";
    var m = h.match(/^https:\/\/lookingportrait\.com\/de\/((?:agb|datenschutz|impressum)\.html)?(#.*)?$/);
    if (m && !dry) a.setAttribute("href", "https://lookingportrait.com/" + (lang === "en" ? "" : lang + "/") + SITE[m[1] || ""] + (m[2] || ""));
  }
  function title() { var t = text(document.title); if (t != null && t !== document.title) document.title = t; }

  new MutationObserver(function (list) {
    for (var i = 0; i < list.length; i++) {
      var m = list[i];
      if (m.type === "characterData") node(m.target);
      else if (m.type === "attributes") { if (!skipped(m.target)) attrs(m.target); }
      else for (var j = 0; j < m.addedNodes.length; j++) node(m.addedNodes[j]);
    }
    title();
  }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS.concat(["value", "href"]) });
  document.addEventListener("DOMContentLoaded", function () { node(document.documentElement); title(); });

  // dates and times: the form of the language
  if (!dry) ["toLocaleString", "toLocaleDateString", "toLocaleTimeString"].forEach(function (f) {
    var orig = Date.prototype[f];
    Date.prototype[f] = function (loc, opt) { return orig.call(this, typeof loc === "string" && /^de/.test(loc) ? LANGS[lang][1] : loc, opt); };
  });

  // the browser's own little windows
  ["alert", "confirm", "prompt"].forEach(function (f) {
    var orig = window[f];
    window[f] = function (msg) {
      var a = Array.prototype.slice.call(arguments);
      if (typeof msg === "string") a[0] = msg.split("\n").map(api.t).join("\n");
      return orig.apply(window, a);
    };
  });
})();
