# Körper bewegt sich mit, Blick im Browser

Normal bewegt sich nur ein Kasten um den Kopf. Lange Haare, Mütze, Schultern und Wand stehen still.
Mit dem **Körper-Modell** bewegt sich das ganze Bild ein wenig mit. Mit dem **Blick im Browser** flackern die Augen nicht mehr.

Beides ist neu und zum Ausprobieren. Ohne die neuen Schalter bleibt alles wie bisher.

## So geht es im Editor

1. Karte «Neu rechnen»: Schalter **«Körper bewegt sich mit (neu): Körper-Modell rechnen»** an.
2. Für ruhige Augen: bei **«Augen»** den Punkt **«Blick im Browser (neu)»** wählen. (Der Schalter von Punkt 1 geht dann von selbst an.)
3. «Neu rechnen» oder «Als Variante rechnen». Das Körper-Modell braucht ca. 15 Sekunden mehr.
4. Oben in der Karte **«Körper & Blick»** einstellen, alles wirkt sofort:

| Regler | Was er macht | Start |
|---|---|---|
| Körper bewegt sich mit | Wie stark Haare, Schultern und Wand mitgehen. 0 = aus. | 100 % |
| Blick der Augen | Wie stark die Augen der Maus folgen. 0 = aus. | 2.0 |
| Grenze für die Iris | Wie weit die Iris zur Seite darf. Sie stoppt weich vor dem Augenwinkel. | 70 % |

5. «Speichern». Die Werte stehen dann auch im Export und im Teilen-Link.

Auf der Kommandozeile:

```bash
python generate.py foto.jpg --body                 # Körper-Modell, Blick wie bisher von der KI
python generate.py foto.jpg --eyes browser         # Körper-Modell + Blick im Browser
```

## Wie es geht

- **Körper:** Aus dem gleichen Bild wird ein weiches 3D-Relief gerechnet (wie bei der [3D-Variante](3d-variante.md)).
  Der Browser legt den Raster-Kopf als lebendes Bild auf dieses Relief. Das Relief dreht sich genau mit dem Kopf mit,
  aber nur wenig (höchstens 10° bei 100 %). Der Kopf selbst kommt weiter aus den gerechneten Bildern: Gesicht, Blinzeln und Lächeln bleiben gleich.
- **Blick im Browser:** Malt die KI den Blick, ist jedes Bild ein wenig anders. Die Augen flackern dann, und ganz links und rechts wird die Iris gross und verschmiert.
  Darum rechnet die KI hier nur den Kopf, ohne Blick. Der Browser schiebt die Iris im Auge: immer das gleiche scharfe Stück vom Foto.
  Hinter der Iris liegt das echte Augenweiss vom Foto.

## Dateien im Export

`manifest.json` hat einen Eintrag `body`. Dazu kommen (zusammen ca. 0,2–0,5 MB):

- `body.json`, `body-person.webp`, `body-bg.webp`, `body-maps.png`, `body-eyes.png`
- `looking-portrait-body.js`, `looking-portrait-3d.js`: `looking-portrait.js` lädt sie von selbst, aber nur wenn `body` an ist.

Auf der Webseite bleibt es bei den 2 Zeilen. Alle Dateien müssen im gleichen Ordner liegen:

```html
<looking-portrait manifest="/anna/manifest.json"></looking-portrait>
<script src="/anna/looking-portrait.js" defer></script>
```

Attribute (stehen nach dem Speichern in `manifest.json`): `body` (0 … 1.5), `gaze` (0 … 3), `gaze-limit` (0.2 … 1.2).

## Grenzen

- Braucht WebGL. Ohne WebGL zeigt die Seite den normalen Raster-Kopf.
- Köpfe von früher haben kein Körper-Modell: einmal neu rechnen.
- «Ordner öffnen» im Editor (ohne Server) zeigt den Körper nicht. `index.html` und `standalone.html` im Export zeigen ihn.
- Auf dem Handy kostet es mehr Rechenzeit (ein Bild pro Bewegung geht zur Grafikkarte). Noch nicht gemessen.

## Werkzeuge und Lizenzen

Wie die 3D-Variante, alles Apache-2.0: Depth Anything V2 **Small**, MODNet, MediaPipe, OpenCV. Kein neues Werkzeug.

## Tests

```bash
python tools/fake_export.py foto.jpg --full --name fakebody --body --out dist-test
python tools/fake_export.py foto.jpg --full --out dist-test
python tools/test_body.py
(cd dist-test/fakebody && python -m http.server 8000) & node tools/test_body.js http://localhost:8000/
```
