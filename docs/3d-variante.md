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
| Augen | drehen sich extra, Blinzeln, Lächeln | schauen zuerst zur Maus, dann folgt der Kopf (noch kein Blinzeln) |
| Grosse Drehung | bis ca. 25° gut | bis ca. 20° gut, danach zieht es am Rand. Mit Variante A (Video) so weit wie das Video |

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
3. **Tiefe messen.** Depth Anything V2 schätzt für jeden Punkt, wie weit er weg ist. Ein zweiter, naher Blick auf den Kopf gibt mehr Detail. Die Tiefe wird mit dem Gesicht von Schritt 1 geeicht, damit die Nase nicht zu lang oder zu flach wird. (Geprüft: Modell drehen, Winkel neu messen. MediaPipe ist etwas zu flach, darum × 1.4.)
4. **Hals.** Unter dem Kinn fällt die Tiefe steil ab. Beim Drehen würde das wie Gummi ziehen. Darum wird der Hals an das Kinn herangeholt. So biegt er sich weich mit.
5. **Hintergrund füllen.** Hinter der Person wird der Hintergrund aus den Farben rundum weich gefüllt. Man sieht davon nur einen schmalen Streifen, wenn der Kopf zur Seite geht.
6. **Browser.** Aus der Tiefe wird ein Netz aus Dreiecken. Das echte Foto liegt als Haut darauf. Der Kopf dreht sich um einen Punkt im Hals. Die Schultern bleiben fast stehen. Der Fotorand ist fest, dort bewegt sich nichts.

Tricks für das echte Gefühl:

- **Das Foto ist die Haut.** Keine KI malt neue Pixel. Darum kein Plastik-Look.
- **Weiche Feder.** Die Bewegung startet sanft und stoppt sanft, ohne Nachschwingen. Wenn nichts sich bewegt, rechnet der Browser nicht.
- **Licht.** Beim Drehen ändert sich das Licht auf dem Gesicht ein wenig, wie bei einem echten Kopf. Regler «Licht».
- **Weniger Bewegung gewünscht** (Einstellung im Betriebssystem): der Kopf bleibt still.

## Variante A: Seiten aus einem KI-Video (Stütz-Modelle)

Das Foto kennt nur die Vorderseite. Ein kurzes KI-Video (z. B. Wan 2.2, Apache-2.0), in dem der Kopf dreht, kennt auch die Seiten.
Daraus werden **Stütz-Modelle**: etwa alle 4° ein Bild aus dem Video, aus jedem ein kleines 3D-Modell.
Der Browser nimmt die zwei nächsten Stützen, dreht jede nur die paar Grad bis zum Ziel und blendet sie.
So ist die Bewegung stufenlos, und die Seiten sind echt statt gezogen.

```bash
python generate3d.py rechts.mp4 --video links.mp4 --name anna-video     # jeder Clip startet in der Foto-Haltung
```

Im Editor: «＋ Neues 3D-Modell» → bei «Variante A» 1 bis 4 Videos wählen. Dauert ca. 1 Minute (Prozessor).

- Der erste Clip gibt die Ruhe-Haltung (sein erstes Bild).
- Die Winkel misst MediaPipe. `--step 4` = Abstand der Stützen, `--limit 28` = grösste Drehung.
- Grösse: ca. 150 KB pro Stütze (14 Stützen ≈ 2 MB).
- Grenze: Was das Video falsch malt (z. B. schmale Augen), ist auch im Modell.

## Regler

| Regler | Attribut | Bedeutung |
|---|---|---|
| Drehung links/rechts | `yaw` | grösster Winkel in Grad (Standard 20) |
| Drehung oben/unten | `pitch` | Standard 12 |
| Tempo | `ease` | klein = ruhig (Standard 0.06) |
| Tiefe | `depth` | 1 = gemessen, 0 = flach |
| Schultern gehen mit | `parallax` | 0 = Schultern still |
| Licht | `light` | 0 = aus |
| Augen schauen zuerst zur Maus | `eyes` | erst die Augen, dann folgt der Kopf (0 = aus) |
| Kamera wandert mit | `camera` | der Hintergrund schiebt sich leicht gegen den Kopf |
| Kamera nah | `perspective` | gross = nah: die Nase wächst beim Drehen (Standard 1.6) |
| Frei drehen | `mode="orbit"` | mit der Maus ziehen, das ganze Modell dreht sich |
| Schau zu einem Knopf | `look-at="#kaufen"` | bei Ruhe schaut der Kopf dorthin |

So gehen die Augen: `head3d.py` schneidet die Augenöffnung genau entlang der Lider aus (MediaPipe-Punkte) und speichert `<name>-eyes.png` mit drei Bildern: das Weisse ohne Iris, die ganze runde Iris, die Masken. Der Browser verschiebt nur die Iris auf dem Weissen. Lider und Wimpern bleiben stehen.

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
(cd dist-test && python -m http.server 8000) & node tools/test_3d.js http://localhost:8000/fake3d http://localhost:8000/fake3d-keys
```
