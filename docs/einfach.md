# Der leichte Editor (für Kunden)

Seite: `web/einfach.html`. Der grosse Editor (`web/editor.html`) bleibt, wie er ist.

## Wer sieht was

- Admin (Passwort-Login): landet im grossen Editor. Der leichte Editor ist unter `/web/einfach.html`.
- Eingeladene Konten: landen im leichten Editor. Der grosse Editor, «Referenzvideo» und «3D-Modell» sind für sie zu.
- «Profi-Modus» pro Konto (Seite «Konten»): dann darf das Konto auch in den grossen Editor.

## Die 4 Schritte

1. **Foto**: wählen, hineinziehen oder Kamera. Der Server prüft das Foto sofort (`POST /api/photo-check`,
   `lookingportrait/photocheck.py`): kein Gesicht = Stopp. Kleines Gesicht, gedrehter Kopf, Augen zu, Mund offen = nur ein Tipp.
   Der Name kommt aus dem Dateinamen (`auto=1`: `anna`, `anna-2` …). Der Server wählt GPU oder Server selbst (`device=auto`).
2. **Warten**: Balken aus `/api/jobs`. Ist der E-Mail-Versand eingerichtet (SMTP_*), kommt die E-Mail «Dein Portrait ist fertig».
3. **Anpassen**: 3 Fragen. Jede Antwort setzt Werte in `manifest.json` → `player` und wird von selbst gespeichert.

   | Frage | Antwort | Werte |
   |---|---|---|
   | Bewegung | Ruhig | ease 0.035, smooth 0.75, range 0.6, reach 0.7, body 0.4, gaze 1.6, breathe 0 |
   | | Natürlich (Start) | ease 0.05, smooth 0.6, range 0.85, reach 0.6, body 0.8, gaze 2, breathe 0.15 |
   | | Lebhaft | ease 0.1, smooth 0.4, range 1, reach 0.45, body 1.2, gaze 2.4, breathe 0.3 |
   | Lächeln | Nie / Bei einem Knopf / Maus ist nah | smile-on never / hover / near |
   | Lächeln-Stärke | Regler Nur leicht … Stark | smile-max 0.3 … 1 |
   | Blinzeln | Nie / Selten / Normal / Oft | blink-every "0" / "6 12" / "3.5 8" / "2 4.5" |
   | «Feiner einstellen» (zugeklappt) | 5 Regler + 1 Frage | range, ease, gaze, body, breathe, look-at (`[data-look-here]` = «Zum Knopf») |

   Der Name: Feld «Wie heisst das Portrait?» in Schritt 1 (Vorschlag aus dem Dateinamen, leer bei Kamera-Fotos und Namen wie IMG_1234) und «Name ändern» in Schritt 3.
   «Bei einem Knopf»: Erklärung in 3 Sätzen unter der Frage, Beispiel-Knopf «Jetzt kaufen» im Bild, und in Schritt 4 die Karte «Dein Knopf» mit `data-look-here`.

   Die Werte stehen in `MOVE` in `web/einfach.html` (und gleich im grossen Editor). Hilfe: «Der Hintergrund wackelt mit»
   (Pinsel, dann neu erstellen), «Die Augen sehen seltsam aus» (gaze 1.4, gaze-limit 0.5), «Anderes Foto».
4. **Einbauen**: Link erstellen, Link kopieren, 2 Zeilen Code, ZIP, kurze Anleitungen.

## Extra: Video

Im Schritt 4 oben und im Schritt 3 (Karte «Video im Portrait»): «Video machen». Das Portrait spielt ein Referenzvideo nach, das Ergebnis ist eine Video-Datei zum Herunterladen.
Das Portrait kann das Video auch auf der Webseite abspielen («Im Portrait abspielen»), und es gibt mehr Mimik als das Lächeln: siehe [mimik.md](mimik.md).
Gleiche Technik wie die Seite «Referenzvideo» (`/api/driver/run`, mode `video`, ganzes Gesicht, höchstens 10 Sekunden).
Vorlagen: `driver7x7/samples/` (3 Clips von Mixkit, Quellen in `QUELLEN.md` dort). Eigene Videos gehen auch.

## Test

`python tools/test_einfach.py` (Server-Teil und Browser-Teil, mit nachgemachtem Rechnen, ohne Modelle).

## Der grosse Editor (aufgeräumt, gleiche Regler)

- Oben rechts: «Schnell einstellen» mit Ruhig / Natürlich / Lebhaft (gleiche Werte wie im leichten Editor) und «Alles zurück auf Standard».
- Drei Tabs: «Bewegung» (wirkt sofort), «Bereich» (malen), «Neu erstellen» (Werte, für die das Portrait neu erstellt wird).
- Mit Server wird jede Änderung nach kurzer Zeit von selbst gespeichert. Der Status oben zeigt «✓ Gespeichert».
- «Erstellt mit» (Protokoll), Umbenennen und Löschen sind unten in der rechten Spalte.
- Menü «Mehr»: Einfacher Editor, Labor: Referenzvideo, Labor: 3D-Modell.
- Unter jedem Regler steht ein Satz. «mehr» zeigt die ganze Erklärung.
