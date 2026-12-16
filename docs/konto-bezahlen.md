# Selbst anmelden, gratis testen, bezahlen

Code: `lookingportrait/billing.py`, `lookingportrait/accounts.py`, Routen in `edit.py`. Test: `python tools/test_billing.py`.

## Anmelden

- Seite `/start` im Editor (https://editor.lookingportrait.com/start): E-Mail eingeben, Link kommt per E-Mail, Klick = drin.
  Kein Passwort. Das Konto entsteht erst beim Klick auf den Link (so ist die E-Mail-Adresse geprüft).
- Wer schon ein Konto hat, bekommt auf dem gleichen Weg einen Login-Link.
- Solche Konten haben die Art `trial` («Test-Konto»). Eingeladene Konten (`friend`) und der Admin bleiben wie bisher: alles frei.
- Schutz: höchstens 10 Versuche pro IP und 3 pro Adresse in 10 Minuten, höchstens `SIGNUP_MAX_DAY` neue Anmelde-Mails pro Tag (Standard 200),
  ein verstecktes Feld gegen Roboter. `SIGNUP=0` schaltet das Selbst-Anmelden aus.

## Gratis-Test

| | Test (nicht freigeschaltet) | Freigeschaltet |
|---|---|---|
| Portraits | 3 gleichzeitig (`FREE_HEADS`) | zählt nicht mehr, ein neues Gratis-Portrait geht |
| Link zum Zeigen | ja, mit Schild «Test · lookingportrait.com» | ohne Schild |
| Code für die Webseite, ZIP | nein (fremde Seiten können die Dateien nicht laden) | ja |
| Video | mit kleinem Wasserzeichen | ohne (sofort, ohne neu zu rechnen) |
| Rechnungen pro Monat | 6 (`TRIAL_RENDERS`) | +10 pro freigeschaltetes Portrait |
| GPU pro Monat | 1 USD (`TRIAL_GPU_USD`; bis 2026-12-15: 0.50), danach rechnet der Server | +1 USD pro freigeschaltetes Portrait |

Der grosse Editor, das 7×7-Raster aus einem Video und das 3D-Modell gehören nicht zum Test.

## Bezahlen (Payrexx)

Preis: `PRICE_HEAD_CHF` (Standard 7), einmal pro Portrait.

Währung: Der Kunde wählt CHF, EUR oder USD. Die Zahl ist immer gleich (7 CHF = 7 EUR = 7 USD, Team-Paket 50).
- Liste: `CURRENCIES` (Standard `CHF,EUR,USD`; die erste ist der Ersatz). `CURRENCIES=CHF` = nur Franken.
- Vorschlag ohne Wahl: Zeitzone des Geräts (Schweiz = CHF, übriges Europa = EUR, sonst USD). Code: `web/i18n.js` (`LookingPortraitCurrency`), auf der Webseite in `site/index.html`.
- Die Wahl steht im Cookie `lp_cur` (Webseite und Editor teilen es) und nach dem ersten Kauf im Konto (Feld `currency`).
- Bestellung: Feld `currency`; `chf` ist der Betrag in dieser Währung (alter Feldname). Ohne `currency` = CHF.
- Beim Prüfen muss die Währung von Payrexx zur Bestellung passen.
- In Payrexx müssen EUR und USD eingeschaltet sein, sonst lehnt Payrexx die Bezahl-Seite ab (der Kunde sieht «Bezahl-Seite nicht erreichbar»).

Ablauf:

Team-Paket: `PACK_HEADS` Portraits (Standard 10) für `PRICE_PACK_CHF` (Standard 50), eine Zahlung. Knopf «Team-Paket» im Schritt 4
(`POST /api/heads/<name>/buy` mit `{"pack": true}`). Das Portrait, bei dem man ist, wird gleich frei. Die anderen 9 liegen auf dem Konto
(Feld `credits`). Solange welche da sind, schaltet «Freischalten» ohne Bezahl-Seite frei. `PACK_HEADS=0` schaltet das Paket aus.
Seite «Konten»: Feld «Team-Paket übrig» (ändern = schenken).

1. Knopf «Freischalten» im Schritt 4 → `POST /api/heads/<name>/buy` → wir legen bei Payrexx eine Bezahl-Seite an (Gateway) und leiten dorthin.
2. Payrexx schickt die Person zurück auf `/pay/back?o=<Bestellung>` und ruft `POST /pay/hook` auf (Webhook).
3. In beiden Fällen fragen wir bei Payrexx nach, ob wirklich bezahlt ist. Erst dann wird freigeschaltet. Bestellungen: `data/.orders.json`.

Einrichten (Coolify, App lookingportrait-editor, danach neu starten):

- `PAYREXX_INSTANCE`: der Name vor `.payrexx.com`.
- `PAYREXX_API_KEY`: Payrexx → Integrationen → API & Plugins → API-Schlüssel hinzufügen.
- Webhook in Payrexx (Integrationen → Webhooks): URL `https://editor.lookingportrait.com/pay/hook`, Typ JSON, Ereignis «Transaktion».
  Wenn Payrexx einen Signatur-Schlüssel zeigt: als `PAYREXX_WEBHOOK_KEY` setzen (freiwillig).

Ohne diese Werte läuft alles ausser dem Bezahlen: der Knopf ist weg, die Seite sagt «kommt in ein paar Tagen».

Von Hand freischalten oder ein Konto auf «Eingeladen» stellen: Seite «Konten».

## Wo wird gerechnet: GPU zuerst (seit 2026-12-15)

Alles wird auf der gemieteten GPU erstellt (RunPod): neue Portraits, Mimik, Videos, 7×7. Das gilt für beide Editoren.

- Der Server wählt selbst: GPU, wenn sie eingerichtet ist (`RUNPOD_API_KEY`) und das Konto noch GPU-Guthaben hat. Sonst der Server (gratis, langsam). Ein Auftrag ohne `device` oder mit `device: "auto"` geht so. `device: "cpu"` erzwingt den Server.
- Grosser Editor und Seite «Referenzvideo»: «GPU» ist vorgewählt. «Server» kann man weiter wählen. Der grosse Editor merkt sich die Wahl im Browser (`lp-where`).
- Ersatz: Geht ein GPU-Auftrag nicht (keine GPU zu mieten, die GPU bricht ab), stellt die Warteschlange ihn von selbst nochmals an, auf dem Server (`Jobs.on_server` in `lookingportrait/jobs.py`). Die Person sieht nur, dass es länger dauert. Der kaputte GPU-Auftrag zählt nicht als Auftrag im Gratis-Test (`"retry"` in `.usage.jsonl`). Ein gestoppter Auftrag wird nicht wiederholt.
- Kosten: Ein GPU-Auftrag kostet etwa 0.02 bis 0.10 USD (gemessen im Dezember 2026: 4 Aufträge, 0.27 USD). Ein Test-Konto hat höchstens 6 Aufträge pro Monat, das sind höchstens etwa 0.60 USD. Darum ist die GPU-Grenze für neue Test-Konten 1 USD: Die 6 Aufträge haben immer Platz.
- Beobachten: Seite «Statistik», Kachel «GPU-Kosten» (total, dieser Monat, pro Tag) und bei «Aufträge»: Aufträge auf der GPU, auf dem Server, «GPU ging nicht, Server hat es gemacht», GPU-Kosten pro Auftrag.
