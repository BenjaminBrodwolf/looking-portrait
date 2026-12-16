# Deutsch und Englisch

Die Webseite, beide Editoren und die E-Mails gibt es auf Englisch und Deutsch. **Englisch ist der Standard.**

## Welche Sprache sieht jemand?

1. Die Sprache, die die Person gewählt hat (Knopf «DE» / «EN»). Die Wahl bleibt ein Jahr gemerkt (Cookie `lp_lang`, gilt für Webseite und Editor).
2. Ohne Wahl: die Sprache vom Browser. Deutscher Browser = Deutsch. Jeder andere = Englisch. Ohne Angabe (zum Beispiel ein Programm) = Englisch.
3. `?lang=en` oder `?lang=de` in der Adresse vom Editor setzt die Sprache auch.

Suchmaschinen werden nie umgeleitet. Sie sehen `/` auf Englisch und `/de/` auf Deutsch.

## Webseite (`site/`)

- Startseite: ein `index.html` mit beiden Sprachen (`<span lang="de">`, `<span lang="en">`). Der Build (`site/_build/build.py`) macht daraus `/` (Englisch) und `/de/` (Deutsch).
- AGB, Datenschutz, Impressum, Galerie-Quellen: die englische Seite liegt von Hand geschrieben in `site/en/`. **Wer die deutsche Seite ändert, ändert auch die englische.** Die deutsche Fassung gilt, das steht oben auf den englischen Seiten.
- Im Repo liegen die deutschen Seiten weiter oben in `site/` und die englischen in `site/en/`. Der Build legt sie um (Liste `MOVE` in `build.py`) und passt alle Links an:

  | Englisch | Deutsch |
  |---|---|
  | `/` | `/de/` |
  | `/terms.html` | `/de/agb.html` |
  | `/privacy.html` | `/de/datenschutz.html` |
  | `/legal.html` | `/de/impressum.html` |
  | `/gallery/sources.html` | `/de/galerie/QUELLEN.html` |

- Die alten Adressen (`/en/…`, `/agb.html`, …) leiten für immer um (301, `site/nginx.conf`).
- Eine neue Seite in beiden Sprachen: in `MOVE` und in `BOTH` in `build.py` eintragen.
- Test: `python3 site/_build/build.py site /tmp/site`, dort `python3 -m http.server 8012`, dann `node tools/test_site_lang.js http://localhost:8012`.

## Editoren (`web/`)

- Die Seiten sind auf Deutsch geschrieben. `web/i18n.js` ersetzt bei Englisch jeden Text durch den Text aus `web/i18n-en.js`.
- `web/i18n-en.js` ist eine Liste: `"Deutscher Text": "English text",`. `{0}`, `{1}` stehen für Teile, die wechseln (Name, Zahl).
- **Neuer deutscher Text auf einer Seite? Eine Zeile in `web/i18n-en.js` dazu.** Ohne Zeile bleibt der Text deutsch.
- Ein Text mit `<b>` oder `<a>` darin sind auf der Seite mehrere Stücke. Jedes Stück braucht eine eigene Zeile.
- Texte vom Server (Fehler, Login-Seite, Demo-Seite, Anleitung) laufen gleich: sie stehen auch in `web/i18n-en.js`.
- Das ZIP und die Vorschau für Links (WhatsApp, Slack) übersetzt der Server selbst, mit der gleichen Liste (`lookingportrait/i18n.py`). Englisch: `GUIDE.html` und `MADE-WITH.txt` im ZIP. Deutsch: `ANLEITUNG.html` und `GERECHNET-MIT.txt`.
- Code-Kästen, Protokolle und Namen von Portraits werden nicht übersetzt. `data-no-i18n` an einem Element schaltet das Übersetzen dort aus.
- Test: `python tools/test_i18n.py`. Er öffnet alle Seiten auf Englisch und zeigt deutsche Reste. Mit `I18N_LIST=1` davor zeigt er jeden Text ohne englische Zeile.

## E-Mails

- Die Texte stehen in `lookingportrait/accounts.py`, je einmal deutsch und englisch.
- Anmelden und Willkommen: Sprache der Seite, auf der die Person gerade ist.
- «Dein Portrait ist fertig»: Sprache vom Konto (Feld `lang`). Das Konto merkt sich die Sprache, sobald die Person im Editor ist oder wechselt.
- Einladung: der Admin wählt die Sprache auf der Seite «Konten». Ohne Wahl: Englisch.
- Konten von vor dem 10.12.2026 haben keine Sprache gespeichert. Sie bleiben deutsch, bis die Person wechselt.
- Die Bezahl-Seite von Payrexx kommt in der Sprache der Person.

## Preise

Die Preise gibt es in CHF, EUR und USD (gleiche Zahl), in beiden Sprachen. Die Währung hängt nicht an der Sprache: siehe `docs/konto-bezahlen.md`.
