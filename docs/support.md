# Support-Chat im Editor

Kunden schreiben dir direkt im Editor. Du antwortest auf einer eigenen Seite, neben ihren Portraits.
Es gibt keinen fremden Dienst. Alle Nachrichten liegen auf dem Editor-Server.

## So sieht es der Kunde

- Unten rechts ist auf jeder Seite vom Editor der Knopf **«Hilfe»**.
- Ein Klick öffnet ein kleines Chat-Fenster. Der Kunde schreibt und sendet.
- Das Portrait, das gerade offen ist, hängt automatisch an der Nachricht.
- Deine Antwort steht im gleichen Fenster. Am Knopf steht eine rote Zahl, bis er sie gelesen hat.
- Er bekommt auch eine E-Mail mit deiner Antwort und einem Link in den Editor.
- Im Schritt «Anpassen» gibt es unter «Etwas sieht komisch aus?» den Link «Ich komme nicht weiter: uns schreiben».

## So siehst du es (Admin)

- Bei einer neuen Nachricht bekommst du eine E-Mail an `hello@lookingportrait.com` (anders: Umgebungsvariable `SUPPORT_MAIL`).
  Der Knopf in der E-Mail öffnet das Gespräch.
- Seite **Support** (`/web/support.html`, Link oben im Editor und Knopf unten rechts mit Zahl):
  - links: ein Gespräch pro Kunde, das neueste zuerst, mit Zahl der neuen Nachrichten
  - Mitte: der Chat. Enter sendet.
  - rechts: das Konto und alle Portraits vom Kunden. **«Öffnen»** zeigt ein Portrait im Editor, im Konto vom Kunden.
    Du kannst es dort ändern. Der Balken oben «Zurück zu meinen» bringt dich zurück.
- Seite «Konten»: «Nachricht schreiben» beginnt ein Gespräch mit einem Kunden.

## E-Mails

Es kommt nicht für jede Zeile eine E-Mail. Eine neue E-Mail geht raus, wenn die andere Seite inzwischen gelesen hat
oder wenn die letzte E-Mail mehr als 10 Minuten her ist. Antwortest du direkt auf die E-Mail, geht deine Antwort
an die E-Mail-Adresse vom Kunden (sie steht dann aber nicht im Chat).

## Technik

- `lookingportrait/support.py`: Gespräche in `data/.support.json`.
- `edit.py`: Adressen `/api/support…`. Kunden sehen nur ihr eigenes Gespräch.
- `web/hilfe.js`: Knopf und Chat-Fenster. `web/support.html`: deine Seite.
- Andere Sprachen: die Texte stehen in `web/i18n-en.js` und den Listen der anderen Sprachen (siehe [sprachen.md](sprachen.md)). Die Antwort-Mail kommt in der Sprache vom Konto. Die Nachrichten selbst werden nicht übersetzt.
- Grenzen: 4000 Zeichen pro Nachricht, 20 Nachrichten pro 10 Minuten pro Kunde.
- Wird ein Konto gelöscht, wird auch sein Gespräch gelöscht.
- Test: `python tools/test_support.py`
