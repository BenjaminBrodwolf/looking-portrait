# Statistik für den Admin

Seite: **`/web/stats.html`** (Link «Statistik» oben im Editor, nur für den Admin).

## Was die Seite zeigt

- **Stand jetzt:** Konten, aktive Konten, Portraits, bezahlte Portraits, Einnahmen (pro Währung: CHF, EUR, USD), GPU-Kosten (USD), wie viele Test-Konten kaufen, offene Käufe, Support.
- **Pro Tag** (7, 30, 90 Tage oder 1 Jahr): Registrierungen, Anmeldungen, aktive Konten, neue Portraits, bezahlte Portraits, Einnahmen, Aufträge, GPU-Kosten, Support-Nachrichten. Die Maus auf einem Balken zeigt die Zahlen vom Tag. «Alle Tage als Tabelle» zeigt dasselbe als Liste.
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

Wichtig:

- Anmeldungen und aktive Konten werden erst ab dem ersten Start mit dieser Version gezählt. Für die Zeit davor ist nur die letzte Anmeldung pro Konto bekannt.
- Der Admin selbst zählt nicht mit (seine GPU-Kosten stehen getrennt in der Kachel «GPU-Kosten»).
- Tage sind Tage in der Schweiz (`STATS_TZ`, Standard `Europe/Zurich`).
- Einnahmen kommen in CHF, EUR oder USD (der Kunde wählt, die Zahl ist gleich). Die Kachel zeigt eine Summe pro Währung. Nur das Diagramm «Einnahmen» zählt die Zahlen aller Währungen zusammen. GPU-Kosten sind USD. Die Seite rechnet Einnahmen und Kosten nicht zusammen.
- Die Seite liest nur kleine Dateien. Es kommt keine Datei aus dem S3-Speicher zurück.

## Test

    python tools/test_stats.py          (35 Server-Prüfungen, 16 im Browser)
