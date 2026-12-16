# Statistik für den Admin

Seite: **`/web/stats.html`** (Link «Statistik» oben im Editor, nur für den Admin).

## Was die Seite zeigt

- **Stand jetzt:** Konten, aktive Konten, Portraits, bezahlte Portraits, Einnahmen (pro Währung: CHF, EUR, USD), GPU-Kosten (USD), wie viele Test-Konten kaufen, offene Käufe, Support.
- **Pro Tag** (7, 30, 90 Tage oder 1 Jahr): Registrierungen, Anmeldungen, aktive Konten, neue Portraits, bezahlte Portraits, Einnahmen, Aufträge, GPU-Kosten, Support-Nachrichten. Die Maus auf einem Balken zeigt die Zahlen vom Tag. «Alle Tage als Tabelle» zeigt dasselbe als Liste.
- **Webseite: Besucher** (lookingportrait.com, im gewählten Zeitraum): Besucher und Seitenaufrufe pro Tag, Besucher pro Land (China ist markiert), Sprache der Seite (`/` = Englisch, `/de/`, `/zh/` …), woher die Besucher kommen, die meistbesuchten Seiten.
- **Vom Test zum Kauf:** Registriert → Portrait erstellt → Bezahlen begonnen → Bezahlt.
- **Portraits:** jedes Portrait von Kunden mit Status. «Öffnen» zeigt es im Editor, im Konto vom Kunden.
- **Konten:** pro Konto Portraits, Käufe, Aufträge, GPU-Kosten.

## Status von einem Portrait

| Status | Bedeutung |
|---|---|
| Bezahlt | Über Payrexx gekauft (auch Varianten von einem gekauften Portrait). |
| Nicht bezahlt | Portrait von einem Test-Konto, noch nicht freigeschaltet. |
| Geschenkt | Vom Admin auf der Seite «Konten» freigeschaltet, ohne Kauf. |
| Eingeladen | Portrait von einem eingeladenen Konto. Das ist gratis. |

## Woher die Zahlen kommen

Code: `lookingportrait/stats.py`, Adresse `/api/stats?days=30` (nur Admin).

- `data/.events.jsonl` (neu): Registrierung, Anmeldung, «war heute im Editor» (eine Zeile pro Konto und Tag), Konto gelöscht.
- `data/.usage.jsonl`: Aufträge und GPU-Kosten. Neue Zeilen haben auch `page`, `head`, `state`.
- `data/.orders.json`: Käufe. `data/.accounts.json`: Konten. `data/.support.json`: Chat.
- `dist/*/manifest.json` von jedem Konto: die Portraits, die es jetzt gibt.

- `data/.visits.jsonl`: Seitenaufrufe der Webseite (siehe unten).

## Besucher der Webseite zählen

Code: `lookingportrait/visits.py`, Adresse `POST /api/visit` (ohne Login), Skript in jeder Seite der Webseite: `COUNT_JS` in `site/_build/build.py`.

So läuft es:

1. Eine Seite von lookingportrait.com geht auf. Ihr Skript meldet dem Editor-Server die Adresse der Seite und die Webseite, von der die Person kam.
2. Der Server sucht aus der IP-Adresse das Land. Die IP-Adresse speichert er nicht.
3. Der Server schreibt eine Zeile: Zeit, Land, Seite, Herkunft (nur der Name der Webseite) und eine Marke für «gleiche Person heute».

Die Marke ist ein Hash aus einem Geheimnis des Tages, der IP-Adresse und dem Namen des Browsers. Das Geheimnis (`data/.visits-salt.json`) wird jeden Tag neu gemacht, das alte ist dann weg. Darum zählt eine Person pro Tag einmal, und niemand kann aus der Marke die IP-Adresse berechnen.

- Kein Cookie und nichts im Speicher des Geräts. Kein fremder Dienst.
- Nicht gezählt: Bots (Name des Browsers, gesteuerte Browser), Meldungen von fremden Webseiten (`SITE_ORIGINS`, Standard `https://lookingportrait.com` und `www`), der Admin, wenn er im Editor angemeldet ist.
- Die Länder-Daten sind «IP to Country Lite» von [DB-IP](https://db-ip.com) (Lizenz CC BY 4.0, auch für kommerzielle Nutzung; der Name DB-IP steht dafür auf der Seite «Statistik»). Der Server holt die Datei (ca. 5 MB) einmal pro Monat nach `data/.geo/`. `GEO_DB=off` schaltet das aus, `GEO_DB_URL` setzt eine andere Adresse (`{month}` = `2026-12`). Solange die Datei fehlt, haben neue Besuche das Land «Unbekannt».
- Grenzen gegen Missbrauch: 200 Aufrufe pro Besucher und Tag, 100 000 Zeilen pro Tag.
- Das Land ist eine Schätzung. Ein VPN zeigt das Land vom VPN.
- Die Datenschutz-Seite der Webseite (Abschnitt 2, alle Sprachen) beschreibt das. Wer hier etwas ändert, passt sie an.

Wichtig:

- Anmeldungen und aktive Konten werden erst ab dem ersten Start mit dieser Version gezählt. Für die Zeit davor ist nur die letzte Anmeldung pro Konto bekannt.
- Der Admin selbst zählt nicht mit (seine GPU-Kosten stehen getrennt in der Kachel «GPU-Kosten»).
- Tage sind Tage in der Schweiz (`STATS_TZ`, Standard `Europe/Zurich`).
- Einnahmen kommen in CHF, EUR oder USD (der Kunde wählt, die Zahl ist gleich). Die Kachel zeigt eine Summe pro Währung. Nur das Diagramm «Einnahmen» zählt die Zahlen aller Währungen zusammen. GPU-Kosten sind USD. Die Seite rechnet Einnahmen und Kosten nicht zusammen.
- Die Seite liest nur kleine Dateien. Es kommt keine Datei aus dem S3-Speicher zurück.

## Test

    python tools/test_stats.py          (Server und Browser)
    python3 site/_build/build.py site /tmp/site-out && node tools/test_site_count.js /tmp/site-out     (das Skript in der Webseite)
