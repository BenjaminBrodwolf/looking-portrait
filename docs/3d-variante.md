# 3D-Variante: aus einem Foto wird ein 3D-Modell

Die normale Variante rechnet viele Bilder (7 × 7) und zeigt immer das passende.
Die 3D-Variante baut **ein echtes 3D-Modell** aus dem Foto. Der Browser dreht den Kopf zur Maus.

![6 Richtungen](3d-variante/hero-6-richtungen.jpg)

## Was ist anders

| | Normal (LivePortrait) | 3D-Modell |
|---|---|---|
| Rechenzeit | ca. 10–20 Minuten (Prozessor) | ca. 10 Sekunden (Prozessor) |
| Grösse zum Laden | 1–14 MB | ca. 0,4 MB |
| Bewegung | Stufen, im Browser weich gemacht | stufenlos, jeder Winkel |
| Schärfe | KI-Bild, etwas weich | das echte Foto, immer scharf |
| Augen | drehen sich extra, Blinzeln, Lächeln | drehen mit dem Kopf mit (noch kein Blinzeln) |
| Grosse Drehung | bis ca. 25° gut | bis ca. 20° gut, danach zieht es am Rand |

## So geht es

Im Editor: Seite **3D-Modell** → «＋ Neues 3D-Modell» → Foto wählen → nach ca. 15 Sekunden ist es da.
Dann Regler einstellen, «Speichern», «ZIP» laden.

Oder im Terminal:

```bash
python generate3d.py fotos/anna.jpg          # → dist3d/anna/
```

Einbauen (zwei Zeilen):

```html
<script src="/anna/looking-portrait-3d.js" defer></script>
<looking-portrait-3d manifest="/anna/head3d.json" alt="Porträt von Anna"></looking-portrait-3d>
```

`standalone.html` im Ordner ist alles in einer Datei: doppelklicken und testen.

## Wie es funktioniert (einfach erklärt)

![Person, Hintergrund, Tiefe](3d-variante/person-hintergrund-tiefe.jpg)

1. **Gesicht finden.** MediaPipe findet 478 Punkte im Gesicht. Es weiss auch, wie tief ein Gesicht ist (Nase vorne, Wangen hinten).
2. **Person ausschneiden.** MODNet trennt die Person vom Hintergrund, auch einzelne Haare. Zwei Blicke: ein kleiner für die ganze Person, ein grosser für die feinen Haare.
3. **Tiefe messen.** Depth Anything V2 schätzt für jeden Punkt, wie weit er weg ist. Ein zweiter, naher Blick auf den Kopf gibt mehr Detail. Die Tiefe wird mit dem Gesicht von Schritt 1 geeicht, damit die Nase nicht zu lang oder zu flach wird.
4. **Hals.** Unter dem Kinn fällt die Tiefe steil ab. Beim Drehen würde das wie Gummi ziehen. Darum wird der Hals an das Kinn herangeholt. So biegt er sich weich mit.
5. **Hintergrund füllen.** Hinter der Person wird der Hintergrund aus den Farben rundum weich gefüllt. Man sieht davon nur einen schmalen Streifen, wenn der Kopf zur Seite geht.
6. **Browser.** Aus der Tiefe wird ein Netz aus Dreiecken. Das echte Foto liegt als Haut darauf. Der Kopf dreht sich um einen Punkt im Hals. Die Schultern bleiben fast stehen. Der Fotorand ist fest, dort bewegt sich nichts.

Tricks für das echte Gefühl:

- **Das Foto ist die Haut.** Keine KI malt neue Pixel. Darum kein Plastik-Look.
- **Weiche Feder.** Die Bewegung startet sanft und stoppt sanft, ohne Nachschwingen. Wenn nichts sich bewegt, rechnet der Browser nicht.
- **Licht.** Beim Drehen ändert sich das Licht auf dem Gesicht ein wenig, wie bei einem echten Kopf. Regler «Licht».
- **Weniger Bewegung gewünscht** (Einstellung im Betriebssystem): der Kopf bleibt still.

## Regler

| Regler | Attribut | Bedeutung |
|---|---|---|
| Drehung links/rechts | `yaw` | grösster Winkel in Grad (Standard 20) |
| Drehung oben/unten | `pitch` | Standard 12 |
| Tempo | `ease` | klein = ruhig (Standard 0.06) |
| Tiefe | `depth` | 1 = gemessen, 0 = flach |
| Schultern gehen mit | `parallax` | 0 = Schultern still |
| Licht | `light` | 0 = aus |
| Frei drehen | `mode="orbit"` | mit der Maus ziehen, das ganze Modell dreht sich |
| Schau zu einem Knopf | `look-at="#kaufen"` | bei Ruhe schaut der Kopf dorthin |

![Frei drehen im Editor](3d-variante/editor-frei-drehen.jpg)

## Grenzen

- Das Foto kennt nur die Vorderseite. Bei grossen Winkeln zieht es an Ohr und Rand.
- Am besten: Gesicht von vorne, Kopf nicht am Bildrand abgeschnitten.
- Bei Gruppenfotos bewegt sich nur das grösste Gesicht.

## Lizenzen

Alles gratis und für Kundenprojekte erlaubt (Apache-2.0): Depth Anything V2 **Small**, MODNet, MediaPipe, OpenCV.
Nicht tauschen gegen Depth Anything *Base/Large*, Depth Pro, RMBG oder FLAME/DECA: die sind nur für nicht-kommerzielle Nutzung.
Details: [NOTICE.md](../NOTICE.md).

## Tests

```bash
python tools/test_3d.py                                   # Editor-API (ohne KI)
python tools/fake_export3d.py --out dist-test
(cd dist-test/fake3d && python -m http.server 8000) & node tools/test_3d.js http://localhost:8000
```
