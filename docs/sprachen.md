# Sprachen

Die Webseite, beide Editoren, die E-Mails und das ZIP gibt es in 8 Sprachen:

| Code | Sprache | Webseite |
|---|---|---|
| `en` | Englisch (**Standard**) | `/` |
| `de` | Deutsch | `/de/` |
| `fr` | Französisch | `/fr/` |
| `it` | Italienisch | `/it/` |
| `es` | Spanisch | `/es/` |
| `pt` | Portugiesisch (Brasilien, `pt-BR`) | `/pt/` |
| `zh` | Chinesisch (vereinfacht, `zh-Hans`) | `/zh/` |
| `ja` | Japanisch | `/ja/` |

Deutsch und Englisch sind von Hand geschrieben. Die 6 anderen Sprachen sind Übersetzungen vom Englischen (von der KI gemacht, nicht von einem Menschen geprüft).

## Welche Sprache sieht jemand?

1. Die Sprache, die die Person gewählt hat (Menü oben auf der Webseite, Auswahl im Editor). Die Wahl bleibt ein Jahr gemerkt (Cookie `lp_lang`, gilt für Webseite und Editor).
2. Ohne Wahl: die Sprache vom Browser, wenn wir sie haben. Sonst Englisch. Ohne Angabe (zum Beispiel ein Programm) = Englisch.
3. `?lang=fr` (oder ein anderer Code) in der Adresse vom Editor setzt die Sprache auch.

Suchmaschinen werden nie umgeleitet. Sie sehen jede Adresse so, wie sie ist.

## Regel für neue Texte

- **Neuer deutscher Text im Editor? Eine Zeile in `web/i18n-en.js` dazu.** Ohne Zeile bleibt der Text deutsch.
- Die 6 anderen Sprachen brauchen auch eine Zeile (`web/i18n-fr.js`, `-it`, `-es`, `-pt`, `-zh`, `-ja`). **Ohne Zeile zeigen sie den englischen Text.** Nichts geht kaputt.
- **Neuer oder geänderter englischer Text auf der Webseite?** Der gleiche Text muss in `site/_i18n/*.json` dazu (6 Dateien). Ohne Eintrag bleibt dieses Stück englisch. Der Build zeigt, was fehlt.

## Webseite (`site/`)

- Startseite: ein `index.html` mit Deutsch und Englisch (`<span lang="de">`, `<span lang="en">`). Der Build (`site/_build/build.py`) macht daraus `/` (Englisch) und `/de/` (Deutsch).
- AGB, Datenschutz, Impressum, Galerie-Quellen, Anleitung: die englische Seite liegt von Hand geschrieben in `site/en/`. **Wer die deutsche Seite ändert, ändert auch die englische.**
- Im Repo liegen die deutschen Seiten oben in `site/` und die englischen in `site/en/`. Der Build legt sie um (Liste `MOVE` in `build.py`) und passt alle Links an:

  | Englisch | Deutsch |
  |---|---|
  | `/` | `/de/` |
  | `/terms.html` | `/de/agb.html` |
  | `/privacy.html` | `/de/datenschutz.html` |
  | `/legal.html` | `/de/impressum.html` |
  | `/gallery/sources.html` | `/de/galerie/QUELLEN.html` |
  | `/eyes-follow-cursor.html` | `/de/portraet-folgt-der-maus.html` |

- **Die anderen Sprachen** macht der Build aus den fertigen englischen Seiten (`site/_build/translate.py`). Die Texte stehen in `site/_i18n/<code>.json`. Die Adresse ist `/<code>/` plus die englische Adresse, zum Beispiel `/fr/terms.html`.
- So sieht `site/_i18n/fr.json` aus:
  - `name` (Name im Menü), `label` (kurzer Name auf dem Knopf der Startseite), `tag` (für `<html lang>` und `hreflang`), `locale` (für `og:locale`).
  - `seo`: Titel, Beschreibung und Angebote der Startseite.
  - `paths`: eigene Adresse einer Seite. Die Anleitung hat sie in fr, it, es, pt (`"/eyes-follow-cursor.html": "/fr/yeux-suivent-la-souris.html"`), mit den Wörtern, die Leute in dieser Sprache suchen. Eine Adresse später ändern: alte Adresse in `site/nginx.conf` umleiten (301) und `GUIDE` in `tools/test_site_lang.js` anpassen.
  - `hreflang` (optional): Sprachcode für Suchmaschinen, wenn er anders ist als `tag`. Portugiesisch: Seite `pt-BR`, für Google `pt` (alle Länder).
  - `seo.title` / `seo.description`: nicht wörtlich übersetzen. Sie tragen die Suchwörter der Sprache («suivent la souris», «seguono il mouse», «眼睛跟随鼠标» …).
  - `texts`: `"English text": "Text in der Sprache"`. Ein Stück Text ist ein Absatz, ein Titel, ein Knopf oder ein Bild-Text (`alt`).
  - Tags im Text (`<em>`, `<a>`, `<b>`) stehen als Nummern: `Held still for 500 years. <1>Until now.</1>`. Die Übersetzung nimmt die gleichen Nummern. Sie darf eine Nummer weglassen (ein Wortspiel, das nur auf Englisch geht), aber keine erfinden.
  - Ein Text, der gleich bleibt (ein Name, `CHF 7`), steht mit sich selbst drin.
- `python3 site/_build/build.py site /tmp/site` zeigt jeden Text ohne Übersetzung. Mit `--strict` bricht der Build dann ab (das macht der Test). Der Build für die echte Seite (Dockerfile) bricht nicht ab: ein fehlender Text bleibt englisch.
- Der Build schreibt in jede Seite das Sprach-Menü, `hreflang` für alle Sprachen (`x-default` = Englisch) und die Sitemap.
- **Recht:** Die deutsche Fassung gilt. Das steht oben auf den AGB in jeder anderen Sprache. Wer die deutsche AGB oder Datenschutz-Seite ändert, ändert auch `site/en/` und die 6 Dateien in `site/_i18n/`.
- Die alten Adressen (`/en/…`, `/agb.html`, …) leiten für immer um (301, `site/nginx.conf`).
- Eine neue Seite: deutsch in `site/`, englisch in `site/en/`, in `MOVE` und `BOTH` in `build.py` eintragen, Texte in `site/_i18n/*.json`.
- Chinesisch und Japanisch: die Schrift kommt vom Gerät. Der Build gibt diesen Seiten eigene Regeln (kein Kursiv, Titel kleiner und ohne Trennung mitten im Wort). Im Titel steht ein unsichtbares Zeichen (U+200B) dort, wo die Zeile umbrechen darf.
- Test: `python3 site/_build/build.py site /tmp/site --strict`, dort `python3 -m http.server 8012`, dann `node tools/test_site_lang.js http://localhost:8012`.

## Editoren (`web/`)

- Die Seiten sind auf Deutsch geschrieben. `web/i18n.js` ersetzt jeden Text durch den Text aus der Liste der Sprache.
- `web/i18n-en.js` ist eine Liste: `"Deutscher Text": "English text",`. `{0}`, `{1}` stehen für Teile, die wechseln (Name, Zahl).
- `web/i18n-fr.js` (und `-it`, `-es`, `-pt`, `-zh`, `-ja`) sehen gleich aus: `"Deutscher Text": "Text in der Sprache",`. Die englische Liste liegt unter jeder anderen Sprache: ein Text ohne eigene Zeile ist englisch.
- Ein Text mit `<b>` oder `<a>` darin sind auf der Seite mehrere Stücke. Jedes Stück braucht eine eigene Zeile.
- Texte vom Server (Fehler, Login-Seite, Demo-Seite, Anleitung, E-Mails) laufen gleich: sie stehen auch in den Listen.
- Das ZIP und die Vorschau für Links (WhatsApp, Slack) übersetzt der Server selbst, mit den gleichen Listen (`lookingportrait/i18n.py`). Deutsch: `ANLEITUNG.html` und `GERECHNET-MIT.txt` im ZIP. Alle anderen Sprachen: `GUIDE.html` und `MADE-WITH.txt`, in der Sprache der Person.
- Code-Kästen, Protokolle und Namen von Portraits werden nicht übersetzt. `data-no-i18n` an einem Element schaltet das Übersetzen dort aus.
- Test: `python tools/test_i18n.py`. Er öffnet alle Seiten auf Englisch und zeigt deutsche Reste. Er öffnet den leichten Editor in jeder Sprache. Mit `I18N_LIST=1` davor zeigt er jeden Text ohne englische Zeile und jeden Text, der in einer anderen Sprache englisch bleibt.

## E-Mails

- Die Texte stehen einmal auf Deutsch in `lookingportrait/accounts.py` und `support.py`. Der Server holt die Sprache aus den Listen (`i18n.t(lang, "Deutscher Text", …)`).
- Anmelden und Willkommen: Sprache der Seite, auf der die Person gerade ist.
- «Dein Portrait ist fertig»: Sprache vom Konto (Feld `lang`). Das Konto merkt sich die Sprache, sobald die Person im Editor ist oder wechselt.
- Einladung: der Admin wählt die Sprache auf der Seite «Konten». Ohne Wahl: Englisch.
- Konten von vor dem 10.12.2026 haben keine Sprache gespeichert. Sie bleiben deutsch, bis die Person wechselt.
- Die Bezahl-Seite von Payrexx kommt in der Sprache der Person, wenn Payrexx sie hat (de, en, fr, it, es, pt). Bei Chinesisch und Japanisch ist sie englisch.

## Eine neue Sprache dazu

1. `web/i18n-<code>.js` anlegen (`window.LookingPortrait<CODE> = { … };`, Code in Grossbuchstaben). Der Server kennt eine Sprache an dieser Datei.
2. Eine Zeile in `LANGS` in `web/i18n.js` (Name, Form von Datum und Zahlen, wenn nötig der Wert für `<html lang>`).
3. `site/_i18n/<code>.json` anlegen. Den Code in `ORDER` in `site/_build/build.py` eintragen (Reihenfolge im Menü).
4. Wenn `<html lang>` nicht der Code ist: `TAGS` in `lookingportrait/i18n.py`. Wenn Payrexx die Sprache hat: `PAY_LANGS` in `lookingportrait/billing.py`.
5. Tests: `python tools/test_i18n.py` und `node tools/test_site_lang.js` (dort die Sprache in `MORE` eintragen).

## Preise

Die Preise gibt es in CHF, EUR und USD (gleiche Zahl), in jeder Sprache. Die Währung hängt nicht an der Sprache: siehe `docs/konto-bezahlen.md`.
