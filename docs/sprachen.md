# Deutsch und Englisch

Die Webseite, beide Editoren und die E-Mails gibt es auf Deutsch und Englisch.

## Welche Sprache sieht jemand?

1. Die Sprache, die die Person gewählt hat (Knopf «DE» / «EN»). Die Wahl bleibt ein Jahr gemerkt (Cookie `lp_lang`, gilt für Webseite und Editor).
2. Ohne Wahl: die Sprache vom Browser. Deutscher Browser = Deutsch. Jeder andere = Englisch.
3. `?lang=en` oder `?lang=de` in der Adresse vom Editor setzt die Sprache auch.

Suchmaschinen werden nie umgeleitet. Sie sehen `/` auf Deutsch und `/en/` auf Englisch.

## Webseite (`site/`)

- Startseite: ein `index.html` mit beiden Sprachen (`<span lang="de">`, `<span lang="en">`). Der Build (`site/_build/build.py`) macht daraus `/` und `/en/`.
- AGB, Datenschutz, Impressum, Galerie-Quellen: die englische Seite liegt von Hand geschrieben in `site/en/`. **Wer die deutsche Seite ändert, ändert auch die englische.** Die deutsche Fassung gilt, das steht oben auf den englischen Seiten.
- Eine neue Seite in beiden Sprachen: in `BOTH` in `build.py` eintragen.
- Test: `python3 site/_build/build.py site /tmp/site`, dort `python3 -m http.server 8012`, dann `node tools/test_site_lang.js http://localhost:8012`.

## Editoren (`web/`)

- Die Seiten sind auf Deutsch geschrieben. `web/i18n.js` ersetzt bei Englisch jeden Text durch den Text aus `web/i18n-en.js`.
- `web/i18n-en.js` ist eine Liste: `"Deutscher Text": "English text",`. `{0}`, `{1}` stehen für Teile, die wechseln (Name, Zahl).
- **Neuer deutscher Text auf einer Seite? Eine Zeile in `web/i18n-en.js` dazu.** Ohne Zeile bleibt der Text deutsch.
- Ein Text mit `<b>` oder `<a>` darin sind auf der Seite mehrere Stücke. Jedes Stück braucht eine eigene Zeile.
- Texte vom Server (Fehler, Login-Seite, Demo-Seite, Anleitung) laufen gleich: sie stehen auch in `web/i18n-en.js`.
- Code-Kästen, Protokolle und Namen von Portraits werden nicht übersetzt. `data-no-i18n` an einem Element schaltet das Übersetzen dort aus.
- Test: `python tools/test_i18n.py`. Er öffnet alle Seiten auf Englisch und zeigt deutsche Reste. Mit `I18N_LIST=1` davor zeigt er jeden Text ohne englische Zeile.

## E-Mails

- Die Texte stehen in `lookingportrait/accounts.py`, je einmal deutsch und englisch.
- Anmelden und Willkommen: Sprache der Seite, auf der die Person gerade ist.
- «Dein Portrait ist fertig»: Sprache vom Konto (Feld `lang`). Das Konto merkt sich die Sprache, sobald die Person im Editor ist oder wechselt.
- Einladung: der Admin wählt die Sprache auf der Seite «Konten».
- Die Bezahl-Seite von Payrexx kommt in der Sprache der Person.

## Preise

Alle Preise sind in CHF, in beiden Sprachen.
