# Looking Portrait – 7×7 Demo

Ein Porträt, das der Maus mit dem Blick folgt. Die Demo wechselt zwischen
49 fertigen Bildern (7 Spalten × 7 Zeilen). Es gibt keine Überblendung:
Es wird immer genau ein Bild gezeigt.

## Lokal starten

```
cd driver7x7/demo && python3 -m http.server 8000
```

Dann im Browser öffnen: http://localhost:8000

## Dateien

- `index.html` – die Seite mit dem Porträt
- `styles.css` – Gestaltung (anpassbar, Seitenverhältnis kommt aus `frames.json`)
- `looking-portrait-7x7.js` – das Modul (`mount(element, optionen)`)
- `test_demo.mjs` – automatischer Test (Node und Playwright)
- `assets/` – Bilder und `frames.json` (nicht im Repo, siehe unten)

## So funktioniert die Zuordnung

- Die Maus wird relativ zur Mitte des Porträts gemessen.
- `nx = clamp(dx / R, -1, 1)`, gleich für y. `R` ist die Reichweite
  (Standard: 0.4 × die grössere Fenstermasse, so dass die äussersten Bilder schon am Fensterrand erreicht werden; Option `reach` in Pixel).
- Zielpose: `X = 3 + 3·nx`, `Y = 3 + 3·ny`. Links ist x=0, rechts x=6, oben y=0, unten y=6.
- Die Pose folgt dem Ziel weich (zeitbasiert, ca. 200 ms).
- Angezeigt wird die gerundete Pose. Das Bild wechselt erst, wenn der Wert
  mehr als 0.6 vom aktuellen Feld entfernt ist (kein Flackern an den Grenzen).
- Das Bild wird nur neu gezeichnet, wenn sich das Feld ändert. Wenn sich
  nichts bewegt, läuft keine Animation.
- Verlässt die Maus das Fenster, geht das Ziel weich zurück zur Mitte (3,3).
- Zuerst wird das neutrale Bild (3,3) gezeigt, die anderen 48 laden danach im
  Hintergrund (von der Mitte nach aussen). Fehlt ein Bild noch, bleibt das
  nächstliegende geladene Bild stehen.
- Auf Touch-Geräten und bei «weniger Bewegung» (`prefers-reduced-motion`)
  wird nur das neutrale Bild gezeigt. Die anderen Bilder werden nicht geladen.

Für Tests gibt es `window.__lp7` mit `current`, `target`, `loaded`, `redraws`.

## Bilder (assets)

Der Ordner `assets/` (`frames.json` und `frames/x{X}_y{Y}.webp`, 49 Dateien)
wird von der Pipeline erzeugt (siehe `driver7x7/README.md`) und ist nicht im
Repo. Ist `"test": true` gesetzt, zeigt die Seite «Testserie – nicht final»
und den Hinweistext aus `note`.

## Test

`node driver7x7/demo/test_demo.mjs` (braucht Playwright mit Chromium). Der Test
erzeugt eigene Testbilder in einem Temp-Ordner.
