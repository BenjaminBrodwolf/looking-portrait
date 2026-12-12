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
| GPU pro Monat | 0.50 USD (`TRIAL_GPU_USD`), danach rechnet der Server | +1 USD pro freigeschaltetes Portrait |

Der grosse Editor, das 7×7-Raster aus einem Video und das 3D-Modell gehören nicht zum Test.

## Bezahlen (Payrexx)

Preis: `PRICE_HEAD_CHF` (Standard 7), einmal pro Portrait. Ablauf:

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
