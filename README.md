# looking-portrait

Ein Porträtfoto rein – ein Kopf raus, der mit Kopf und Augen der Maus folgt.
Auf dem Handy folgt er dem Finger.

```
foto.jpg  →  generate.py  →  dist/<name>/  →  auf der Webseite einbauen
```

Die KI ([LivePortrait](https://github.com/KwaiVGI/LivePortrait)) rechnet aus einem Foto ein Raster von Bildern
(Standard 7 × 7 = 49). Jedes Bild schaut in eine andere Richtung. Im Browser zeigt ein kleines Script
immer das Bild, das zur Maus schaut.

Das Gesicht findet [MediaPipe](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) (Apache-2.0),
nicht InsightFace. So ist alles auch für Kundenprojekte nutzbar. Details: [NOTICE.md](NOTICE.md).

> **Neu: 3D-Variante.** Aus einem Foto wird ein echtes 3D-Modell (kein Raster von Bildern).
> `python generate3d.py foto.jpg` → `dist3d/<name>/`. Dauert ca. 10 s auf einem normalen Prozessor.
> Im Editor: Seite «3D-Modell». Mehr dazu: [docs/3d-variante.md](docs/3d-variante.md).
>
> **Neu: Körper bewegt sich mit, Blick im Browser.** Haare, Schultern und Wand gehen mit dem Kopf mit. Die Iris gleitet im Browser, die Augen flackern nicht.
> Im Editor: Karte «Körper & Blick». Mehr dazu: [docs/koerper.md](docs/koerper.md).

---

## 1. Einrichten (einmal)

Du brauchst Python 3.10–3.12 und `git`.

```bash
python3 -m venv .venv
source .venv/bin/activate
# ohne NVIDIA-Grafikkarte: zuerst die kleine CPU-Version von PyTorch
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
./setup.sh
```

`setup.sh` lädt ca. 500 MB in den Ordner `vendor/` (LivePortrait-Code, Modell, Gesichtsmodell).

## 2. Bilder rechnen

Zuerst eine schnelle Vorschau (3 × 3 Bilder). Prüfe damit den Ausschnitt:

```bash
python generate.py fotos/anna.jpg --preview
```

Dann das volle Raster:

```bash
python generate.py fotos/anna.jpg --name anna --alt "Porträt von Anna Muster"
```

**Dauer:** pro Kopfhaltung rechnet er 3 Bilder (offen, Augen zu, Lächeln).
Auf einem Prozessor mit 4 Kernen ca. 13 s pro Haltung, also ca. 11 Minuten für 7 × 7.
Mit NVIDIA-GPU unter 1 s, auf einem Mac mit Apple-Chip wenige Sekunden (`--device mps`).
Ohne Blinzeln und Lächeln (`--no-blink --smile 0`) geht es 3× schneller.

### Schärfe

Die KI rechnet mit 512 Pixeln. Darum wird das Gesicht weich. Der Generator holt die feinen Details
(Haut, Wimpern, Strick) aus dem Foto zurück: Er misst, wohin sich jeder Punkt bewegt, und schiebt
die Details aus dem Foto mit. Wo das nicht passt (z. B. Augenlider), lässt er es weg, damit keine
doppelten Augen entstehen. Die Bewegung endet nicht hart am Rand vom KI-Bereich. Sie läuft weich nach aussen aus,
so biegen sich Haare, Hals und Kinn mit. Ausschalten mit `--no-detail`.

Für ein Hero-Bild `--size 1000` nehmen: der bewegte Bereich ist gross, mit 720 wird er weich.

**Abbruch?** Einfach den gleichen Befehl nochmal starten. Fertige Bilder bleiben in `work/<name>/`.
Ändert sich eine Einstellung, rechnet er alles neu.

### Ganzes Foto (Hero-Bild)

```bash
python generate.py fotos/hero.webp --full --name hero
```

Mit `--full` bleibt das ganze Foto erhalten. Nur der Bereich um den Kopf wird neu gerechnet.
Der Rest bleibt das Original-Foto, also ganz scharf. Das Foto darf breit sein und das Gesicht darf am Rand sein.
Der Export enthält dann zusätzlich `<name>-poster.webp` (das ganze Foto). Eine Test-Seite liegt in `demo/hero.html`.

### Gute Fotos

- Gesicht schaut gerade in die Kamera, Augen offen und gut sichtbar.
- Ruhiger, unscharfer Hintergrund. Bei starker Kopfdrehung verzieht sich der Hintergrund nahe am Kopf leicht.
- Keine Hand und keine Haare vor dem Gesicht. Brillen gehen meistens, starke Spiegelungen nicht.

### Optionen

| Option | Standard | Wirkung |
|---|---|---|
| `--name` | Dateiname | Name des Ordners und der Dateien |
| `--alt` | leer | Text für Screenreader |
| `--grid` | `7` | Bilder pro Reihe. `9` = flüssiger, dauert 1,7× länger |
| `--size` | `720` | max. Pixel pro Bild im Export (längste Seite). Es wird nie hochskaliert |
| `--full` | – | ganzes Foto behalten, nur der Kopf bewegt sich (Hero) |
| `--max-side` | `2400` | mit `--full`: Foto auf diese längste Seite verkleinern |
| `--quality` | `80` | WebP-Qualität 1–100 |
| `--yaw` | `12` | max. Kopfdrehung links/rechts in Grad |
| `--pitch` | `7` | max. Kopfneigung nach unten in Grad |
| `--pitch-up` | `6` | max. Kopfneigung nach oben in Grad. Mehr gibt oft eine doppelte Kinn-Linie |
| `--head` | `3.6` | wie viel die KI bewegt. `3.6` = ganzer Kopf mit Haaren und Mütze. `2.3` = nur das Gesicht (gibt Nähte an Kinn und Mütze) |
| `--smile` | `0.7` | Stärke vom Lächeln (für Hover). `0` = keine Lächel-Bilder |
| `--smile-open` | `0` | Wie weit die Lippen beim Lächeln aufgehen. `0` = Lippen bleiben zu. `1` = altes Lächeln (Mund offen, unscharfe Zähne) |
| `--eyes` | `browser` | Wie die Augen gemacht werden. `browser` = die KI dreht nur den Kopf, die Iris gleitet im Browser (kein Flackern, siehe [docs/koerper.md](docs/koerper.md)). Alte Arten, die KI malt den Blick in jedes Bild: `photo` = Foto-Iris, `model` = KI-Auge (weicher), `old` = ganz alt |
| `--expressions` | keine | Mehr Mimik als das Lächeln: `brauen`, `zwinkern`, `skeptisch` oder `alle` (mit Komma mehrere). Jede kostet etwa ein Drittel mehr Rechenzeit. Auslösen im Browser: `face="zwinkern"` oder `data-lp-mimik="zwinkern"` in einem Knopf. Siehe [docs/mimik.md](docs/mimik.md) |
| `--no-body` | aus | kein Körper-Modell rechnen (sonst gehen Haare, Schultern und Wand ein wenig mit; ca. 15 s und 0,5 MB mehr) |
| `--no-blink` | – | keine Bilder mit geschlossenen Augen |
| `--no-detail` | – | Details nicht aus dem Foto zurückholen (schneller, weicher) |
| `--eye-x` / `--eye-y` | `9` / `6` | nur bei den alten Arten von `--eyes`: wie weit die Augen mitgehen. Mehr = Augen rollen stark in den Ecken |
| `--zoom` | `2.6` | Ausschnitt im Verhältnis zum Gesicht. Grösser = mehr Schultern |
| `--shift-y` | `-0.12` | Ausschnitt nach oben (−) oder unten (+) schieben |
| `--device` | `auto` | `cpu`, `cuda` oder `mps` |
| `--fresh` | – | alle Bilder neu rechnen |
| `--mask` | – | Bereich, der sich bewegen darf (PNG: weiss = bewegt sich, schwarz = bleibt still). Macht der Editor |
| `--from` | – | nochmal rechnen mit den Werten (und der Maske) aus `dist/<name>/manifest.json` |

Mehr als ca. 20° Drehung sieht meistens unecht aus.

## 3. Feinschliff im Editor

```bash
python edit.py
```

Öffnet `http://localhost:8765` im Browser. Links die Live-Vorschau, rechts die Regler.

**Vorschau & Gefühl** (wirkt sofort, ohne neu rechnen)

- **Folgen:** Tempo, Dämpfung, Glätten, Max. Drehung, Reichweite, Zurück zur Mitte.
- **Blinzeln:** wie oft, wie lange, wie oft doppelt. Oder gar nicht.
- **Lächeln:** wann (Knopf unter der Maus, Maus nahe beim Gesicht, immer, nie), wie stark, wie schnell.
- **Bildwechsel:** wie lange zwei Bilder überblenden.

«Speichern» schreibt die Werte in `dist/<name>/manifest.json` und auch in `index.html`, `embed.html` und `standalone.html`.

**Bereich (was sich bewegt)** (braucht neues Rechnen)

Die KI findet den Kopf selbst. Rot zeigt, was sich beim letzten Rechnen bewegt hat.
Willst du es genau bestimmen, male eine Maske: grün = darf sich bewegen, dunkel = bleibt ganz still.
Am schnellsten: «Von bewegt sich jetzt übernehmen», dann mit «－ Still» wegnehmen, was ruhig bleiben soll.
Kante weich lassen, sonst sieht man eine Naht. Tasten: `[` `]` Pinselgrösse, `x` wechseln, `Ctrl+Z` zurück.

Die Maske gilt erst nach neuem Rechnen. Dafür gibt es im Editor zwei Knöpfe:
«Schnelltest 3×3» (ca. 3 Min. auf dem Prozessor) und «Neu rechnen» (alles). Dort stellst du auch
Kopfdrehung, Neigung, Augen und Lächel-Stärke für das nächste Rechnen ein.

**Wo rechnen? Server oder GPU**

Unter «Neu rechnen» wählst du: **Server** (gratis, langsam, eine Rechnung nach der anderen) oder
**GPU (RunPod)** (schnell, ein paar Rappen; braucht `RUNPOD_API_KEY`). Du kannst mehrere Rechnungen starten,
sie warten in einer Reihe. Der Status oben rechts zeigt alle Rechnungen auf allen Seiten: Fortschritt,
Warteschlange, Abbrechen, Protokoll, und ob eine GPU an ist und was sie bisher kostet.

So wird die GPU benutzt:

- Alle GPU-Rechnungen teilen sich **eine** GPU (Einstellung «GPUs gleichzeitig», 1–3). Der Start wird nur einmal bezahlt.
- Nach der letzten Rechnung bleibt die GPU noch ein paar Minuten an (Einstellung, Standard 5 Min.).
  Eine neue GPU-Rechnung beginnt dann sofort. Danach wird die GPU gelöscht.
- Der Start dauert ca. 1 Minute (Pakete und Modell laden laufen gleichzeitig). RunPod rechnet pro Sekunde ab,
  auch während dem Start. Eine RTX 4090 kostet ca. 0.35–0.90 USD pro Stunde.
- Auf der GPU rechnen mehrere Prozesse gleichzeitig (`generate.py --part k/N`), weil jede Pose auch viel
  Prozessor-Arbeit braucht. Die fertigen Bilder kommen zurück, der Server packt sie nur noch zusammen.
- Die Pods heissen `lp7x7-…`. Pods eines abgestürzten Servers löscht der Editor beim nächsten Start.

Von Hand geht das gleiche so:

```bash
python lookingportrait/gpu_generate.py --from dist/hero/manifest.json   # auf einer RunPod-GPU (RUNPOD_API_KEY)
python generate.py --from dist/hero/manifest.json --preview   # Schnelltest
python generate.py --from dist/hero/manifest.json             # alles
```

Ohne Python (z. B. auf einem anderen Computer): `python tools/editor_page.py dist/hero` baut eine einzige
HTML-Datei mit dem Kopf drin. Speichern lädt dort `manifest.json` und die Maske herunter.

### Konten für Freunde (Online-Editor)

- Das Passwort (`EDITOR_PASSWORD`) ist der Admin-Login. Der Admin sieht oben «Konten» (`/web/accounts.html`).
- Dort lädst du jemanden mit E-Mail ein. Du bekommst einen Link (7 Tage gültig, nur einmal). Ist E-Mail eingerichtet,
  geht er auch per Mail raus. Sonst schickst du ihn selbst, z. B. per WhatsApp.
- Später meldet sich die Person auf `/login` mit ihrer E-Mail an und bekommt jedes Mal einen neuen Link (30 Min.).
- Jedes Konto hat einen eigenen Ordner `data/users/<id>/` und sieht nur die eigenen Köpfe und Rechnungen.
- Pro Konto: GPU an/aus und eine GPU-Grenze in USD pro Monat. Der Verbrauch steht in `data/.usage.jsonl`.
- «Köpfe ansehen» lässt dich im Ordner einer Person arbeiten (violetter Balken oben, «Zurück zu meinen»).
- E-Mail-Versand: in den Umgebungsvariablen `SMTP_HOST`, `SMTP_PORT` (465 oder 587), `SMTP_USER`, `SMTP_PASSWORD`,
  optional `MAIL_FROM` und `PUBLIC_URL` (Adresse in den Links, Standard `https://editor.lookingportrait.com`).
- Test: `python tools/test_accounts.py`.
- Kundendateien im S3-Bucket (Infomaniak), damit die Server-Platte klein bleibt: siehe [docs/s3-speicher.md](docs/s3-speicher.md). Test: `python tools/test_storage.py`.
- Support-Chat: Knopf «Hilfe» im Editor, du antwortest auf `/web/support.html`. Siehe [docs/support.md](docs/support.md). Test: `python tools/test_support.py`.

## 4. Der Export

`dist/<name>/` enthält:

| Datei | Wofür |
|---|---|
| `<name>.webp` | alle Bilder in einem Bild (Sprite). Bei 7 × 7 und 720 px ca. 1 MB |
| `<name>-blink.webp` | nur die Augen, geschlossen (klein) |
| `<name>-smile.webp` | alle Bilder mit Lächeln |
| `<name>-smile-flow.webp` | Bewegung ins Lächeln (klein, ca. 0,35 MB) |
| `<name>-flow.webp` | Bewegungs-Felder (Optical Flow, klein, ca. 0,5 MB). Damit rechnet der Browser jedes Zwischenbild live |
| `looking-portrait.js` | das Script (ca. 6 KB, keine Abhängigkeiten) |
| `index.html` | Demo-Seite, nutzt die zwei Dateien daneben |
| `standalone.html` | alles in einer Datei. Zum schnellen Testen oder Verschicken |
| `embed.html` | Schnipsel für ein CMS: Script schon eingebaut, nur das Bild hochladen |
| `manifest.json` | Einstellungen vom Rechnen (`settings`), vom Editor (`player`, `next_render`) und die Maske (`mask`) |
| `<name>-mask.png` | nur mit Maske: der Bereich, der sich bewegen darf |

## 5. Auf einer Webseite einbauen

### Teilen-Link (Demo-Seite)

Im Editor auf «🔗 Teilen» klicken → «Link erstellen». Der Link zeigt eine Demo-Seite ohne Passwort:
der Kopf gross, auf einer Muster-Webseite, in mehreren Grössen, und den Code zum Einbauen.
Beim Senden (WhatsApp, iMessage …) erscheint ein Vorschaubild. «Link ausschalten» macht ihn ungültig.

Am einfachsten einbauen: die 2 Zeilen von der Demo-Seite kopieren. Die Bilder kommen dann vom Editor-Server (mit CORS):

```html
<looking-portrait manifest="https://editor.lookingportrait.com/p/<link>/manifest.json" style="width:100%;max-width:400px"></looking-portrait>
<script src="https://editor.lookingportrait.com/p/<link>/looking-portrait.js" defer></script>
```

Die Anleitung für Kunden (WordPress, Squarespace, Wix, Webflow, Shopify) liegt unter `/anleitung` und in jedem ZIP (`ANLEITUNG.html` für deutsche Browser, sonst `GUIDE.html` in der Sprache der Person, siehe [docs/sprachen.md](docs/sprachen.md)).
Test: `python tools/test_share.py` (Links) und `node tools/test_embed.js <link> 24` (fremde Webseite mit 25 Köpfen, Computer + Handy).


### Normale Webseite

```html
<looking-portrait src="/img/anna.webp" grid="7" alt="Porträt von Anna Muster"
                  style="width:100%;max-width:480px;border-radius:50%"></looking-portrait>
<script src="/js/looking-portrait.js" defer></script>
```

Oder kurz, alles aus dem Export (auch die Werte aus dem Editor):

```html
<looking-portrait manifest="/portraits/hero/manifest.json" style="width:100%"></looking-portrait>
```

Die Grösse steuerst du mit CSS. Ohne `ratio` ist das Element quadratisch.
Mehrere Porträts auf einer Seite gehen. Das Script lädt man nur einmal.

### WordPress / Bricks Builder

1. `<name>.webp` in die Mediathek hochladen. URL kopieren.
2. In Bricks ein **Code**-Element einfügen, «Execute code» einschalten.
3. Inhalt von `embed.html` hineinkopieren.
4. `SPRITE-URL/<name>.webp` durch die URL aus Schritt 1 ersetzen.

Nutzt du das Porträt auf mehreren Seiten: `looking-portrait.js` einmal global laden
(z. B. Bricks → Einstellungen → Custom Code → Body footer scripts) und im Code-Element nur das `<looking-portrait …>`-Tag lassen.

### Attribute

| Attribut | Standard | Wirkung |
|---|---|---|
| `src` | – | URL vom Sprite (Pflicht) |
| `grid` | `7` | muss zum Export passen (steht in `manifest.json`) |
| `alt` | leer | Text für Screenreader |
| `eye-x` / `eye-y` | `0.5` / `0.42` | Augenpunkt im Element (0 = links/oben, 1 = rechts/unten). Der Export setzt die echten Werte |
| `poster` | – | Hero: das ganze Foto hinter dem Kopf |
| `ratio` | `1/1` | Seitenverhältnis vom Element, z. B. `1920/1280` |
| `patch` | `0 0 1 1` | Hero: wo der Kopf-Ausschnitt liegt (x y Breite Höhe, Anteile) |
| `manifest` | – | URL von `manifest.json`. Füllt alle Attribute, die nicht gesetzt sind |
| `flow` / `flow-max` | – | Bewegungs-Felder für `morph="flow"`. Setzt der Export. Ohne WebGL fällt es auf `fade` zurück |
| `lids` | – | Augen-Umrisse jedes Bildes (40 Zahlen pro Bild). Damit schliesst das Script die echten Lider live: scharf, auch bei gedrehtem Kopf. Setzt der Export (braucht WebGL) |
| `smile-flow` / `smile-flow-max` | – | Bewegung vom normalen Bild zum Lächel-Bild. Der Mund wächst ins Lächeln, statt überblendet zu werden (kein doppelter Mund). Setzt der Export |
| `blink` / `blink-box` | – | Alter Augen-Streifen zum Blinzeln (nur ältere Exporte oder wenn kein Gesicht gefunden wird) |
| `smile` | – | Lächel-Bilder. Das Gesicht lächelt, solange ein `data-look-here`-Element (Button) unter der Maus ist. Setzt der Export |
| `look-at` | – | CSS-Selektor. Ruht die Maus, schaut das Gesicht dorthin (z. B. `.cta`) |

Diese Werte stellt der Editor ein (alle ruhig als Standard):

| Attribut | Standard | Wirkung |
|---|---|---|
| `ease` | `0.05` | Tempo: `0.02` = sehr ruhig, `0.12` = flink, `1` = sofort. Der Kopf startet und stoppt weich |
| `damping` | `1` | `1` = hält weich an, unter 1 = schwingt etwas nach, über 1 = träge |
| `smooth` | `0.6` | glättet eine zittrige Maus (`0` = aus, max. `0.95`) |
| `range` | `0.85` | Anteil der gerechneten Drehung, der genutzt wird (`0.2`–`1`) |
| `reach` | `0.6` | wie weit die Maus weg muss für die volle Drehung (Anteil vom Bildschirm) |
| `idle` | `4` | Sekunden ohne Maus, dann zurück zur Mitte (oder zu `look-at`) |
| `morph` | `flow` | Bildwechsel. `flow` = jedes Zwischenbild live gerechnet (WebGL, ganz weich, scharf, keine Stufen). Standard, wenn `flow` gesetzt ist. Ohne Flow: `fade` = kurz überblenden, `mix` = 4 Bilder mischen (doppelte Augen), `snap` = hart |
| `fade-ms` | `220` | Dauer vom Überblenden |
| `blink-every` | `3.5 8` | Sekunden zwischen zwei Blinzeln (zufällig dazwischen). `0` = nie |
| `blink-ms` | `280` | ganzes Blinzeln: zu (ca. 1/3), kurz halten, langsamer auf |
| `blink-double` | `0.1` | Anteil Doppel-Blinzeln |
| `smile-on` | `hover` | `hover` = Knopf mit `data-look-here` unter der Maus, `near` = Maus nahe beim Gesicht, `always`, `never` |
| `smile-max` | `1` | Stärke vom Lächeln (`0`–`1`) |
| `smile-in` / `smile-out` | `450` / `640` | Millisekunden bis zum vollen Lächeln / bis es weg ist |

### Verhalten

- Zeigt beim Laden sofort das mittlere Bild (per CSS), dann übernimmt der Canvas.
- Der Kopf dreht sich in die echte Richtung zur Maus, auch schräg. Je weiter weg, desto mehr Drehung, mit weichem Ende.
- Ohne Maus-Bewegung dreht der Kopf nach 4 s langsam zur Mitte zurück (oder zu `look-at`).
- Ein Element mit `data-look-here` (z. B. ein Button) zieht beim Hover oder Fokus den Blick von allen Porträts an.
- Ohne Änderung am Knopf: `look-here=".kaufen-knopf"` am Porträt (CSS-Selektor, auch in `manifest.json` unter `player`). Was dazu passt, gilt für dieses Porträt wie `data-look-here`.
  Mit Lächel-Bildern lächelt das Gesicht dabei.
- Alle 3,5 bis 8 Sekunden blinzelt das Gesicht, weich: Lider zu, kurz halten, langsamer auf (manchmal zweimal kurz hintereinander). Einstellbar mit `blink-every`.
- Weiche Bewegung ohne Stufen: das Script kennt für jedes der 49 Bilder, wohin sich jeder Punkt bewegt (Flow).
  Daraus rechnet die Grafikkarte jedes Zwischenbild live. Keine Stufen, keine doppelten Augen, kein grösserer Sprite.
- Blinzel-, Lächel- und Flow-Bilder laden erst nach dem Hauptbild.
- Bei «Bewegung reduzieren» im System: kein Blinzeln, keine Überblendung.
- Viele Porträts auf einer Seite: ein gemeinsamer Animations-Loop und EIN gemeinsamer WebGL-Kontext
  (Browser erlauben nur ca. 8–16; vorher froren ab dem 17. Kopf Köpfe ein). Bilder laden erst kurz bevor sie sichtbar werden.
  Die gleiche Datei lädt nur einmal. Kleine Köpfe rechnen nur so viele Pixel, wie man sieht.
- Bilder von einem anderen Server (CDN von Wix, Squarespace …) lädt das Script mit CORS, damit die weiche Bewegung bleibt.
  Für kleine Karten `--size 240` nehmen (ca. 170 KB pro Gesicht). Test: 36 Gesichter laufen mit 60 Bildern/s.
- Ausserhalb vom Bildschirm rechnet es nichts (spart Akku).
- Bei «Bewegung reduzieren» im Betriebssystem springt es ohne Animation.

## Aufbau

```
generate.py                 Kommandozeile
edit.py                     Editor im Browser (Regler, Maske, neu rechnen)
web/editor.html             die Editor-Seite
web/jobs-status.js          Status aller Rechnungen im Kopf jeder Editor-Seite
lookingportrait/jobs.py     Warteschlange: Server eins nach dem anderen, GPU-Rechnungen teilen sich eine GPU
lookingportrait/gpu_generate.py  generate.py mit den Bildern auf einer RunPod-GPU
driver7x7/gpu.py            RunPod: GPU mieten, warm halten, löschen
driver7x7/gpu_worker.py     läuft auf der GPU: einrichten, Aufträge rechnen
lookingportrait/face.py     Gesicht finden (MediaPipe)
lookingportrait/render.py   Kopf und Augen drehen (LivePortrait)
lookingportrait/export.py   Sprite + HTML-Dateien bauen
web/looking-portrait.js     Web Component für den Browser
setup.sh                    lädt alles nach vendor/
demo/hero.html              Test-Seite für ein Hero-Bild
tools/check_direction.py    prüft die gerechneten Bilder: schaut jedes in die richtige Richtung?
tools/fake_export.py        Test-Export ohne KI (Farbcode statt Kopf)
tools/test_web.js           Browser-Test für das Script (mit dem Test-Export)
tools/editor_page.py        Editor als eine HTML-Datei mit einem Kopf drin
tools/test_jobs.py          Test der Warteschlange (ohne KI, ohne GPU)
```

## Lizenz

MIT, siehe [LICENSE](LICENSE). Fremde Teile: [NOTICE.md](NOTICE.md).
