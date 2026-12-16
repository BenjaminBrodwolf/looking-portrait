# Mehr Mimik und Video im Portrait

Zwei Extras. Beide starten wie das Lächeln: durch einen Knopf auf der Webseite oder durch die Maus.

## 1. Mehr Mimik

Das Portrait kann mehr als lächeln:

| Name | Was es macht |
|---|---|
| `brauen` | Augenbrauen hoch |
| `zwinkern` | Zwinkert einmal kurz (endet von selbst) |
| `skeptisch` | Schaut skeptisch |

Die Qualität ist wie beim Lächeln. Das Portrait schaut dabei weiter der Maus nach.

### Erstellen

- Neue Portraits aus dem Editor haben alle drei von Anfang an (seit 2026-12-15). Der Editor hängt beim ersten Erstellen `--expressions alle` an (`edit.py`, `new_head`). Ohne: `expressions=none` in der Adresse von `POST /api/heads`.
- Ältere Portraits im einfachen Editor: Schritt «Anpassen», Karte «Mehr Mimik», Knopf «Mimik dazu erstellen».
- Grosser Editor: Tab «Neu erstellen», «Mehr Mimik: alle drei».
- Befehl: `python generate.py foto.jpg --full --expressions alle` (oder `--expressions brauen,zwinkern`). Der Befehl allein macht keine Mimik.
- Eine schnelle Probe (`--preview`) macht keine Mimik. Sie merkt sich aber den Wunsch: Das ganze Erstellen danach macht sie.

Kosten: Jede Mimik braucht pro Kopfhaltung einen Durchlauf der KI mehr. Ohne Mimik sind es 3 Durchläufe (offen, Blinzeln, Lächeln), mit allen drei sind es 6. Das erste Erstellen dauert also etwa doppelt so lange. Dazu kommen etwa 1,4 MB Daten pro Mimik.
Der Browser lädt eine Mimik nur, wenn die Seite sie braucht. Ohne Auslöser kostet sie beim Laden nichts.

Mimik später dazu: Es wird nur die Mimik erstellt. Das Portrait selbst wird nicht neu gemacht.
- Die fertigen Bilder bleiben im Cache (`work/<name>/`). Auf dem Server rechnet `generate.py` nur die Bilder, die fehlen.
- Auf der GPU ist es gleich: `lookingportrait/gpu_generate.py` fragt zuerst `generate.py --plan`, was fehlt. Fehlt nur Mimik, bekommt die GPU `--only-expressions`. Sie macht dann nur die Bilder `x-<mimik>_i_j.png`. Der Server legt sie zu den anderen und packt alles neu.
- Ausnahme: Der Cache ist weg, oder andere Werte sind auch geändert (zum Beispiel die Drehung oder der Bereich). Dann wird alles neu erstellt.
- Test mit dem echten KI-Modell, ohne gemietete GPU: `python tools/test_gpu_mimik.py` (etwa 10 Minuten).

### Auslösen

| Wie | Beispiel |
|---|---|
| Statt dem Lächeln (Regel `smile-on`) | `<looking-portrait … face="zwinkern">` |
| Eigene Mimik für einen Knopf | `<a href="/kontakt" data-look-here data-lp-mimik="zwinkern">Schreib mir</a>` |
| Aus einem Script | `document.querySelector("looking-portrait").mimik("brauen", 1500)` |

`data-lp-mimik` wirkt, solange die Maus auf dem Element ist (oder es den Fokus hat).
`data-look-here` ist dafür nicht nötig. Mit beiden schaut das Portrait auch zum Knopf.

### Technik

- `lookingportrait/render.py`: `Renderer._express` verschiebt Ausdrucks-Punkte von LivePortrait, wie `_smile`.
- `lookingportrait/export.py`: `EXPRESSIONS` (Namen und Zeiten). Pro Mimik zwei Dateien: `<name>-x-<mimik>.webp` (Bilder) und `<name>-x-<mimik>-flow.webp` (Bewegung). In `manifest.json` unter `"mimik"`.
- `web/looking-portrait.js`: Eine Mimik benutzt die Ebene vom Lächeln. Der Wechsel passiert nur, wenn gerade keine Mimik zu sehen ist.
- Neue Mimik dazu: Eintrag in `EXPRESSIONS`, Zweig in `Renderer._express`, Knopf in `web/einfach.html` und `web/editor.html`, Zeile in `web/i18n-en.js` (und in den Listen der anderen Sprachen, siehe [sprachen.md](sprachen.md)).
- Ein offener Mund (Staunen) geht so nicht gut: Die KI malt Zähne unscharf. Dafür ist das Video da.

## 2. Video im Portrait

Das Portrait spielt auf der Webseite ein kurzes Video ab. Danach schaut es wieder der Maus nach.

Ablauf im Browser: Der Kopf dreht nach vorne (dort beginnt das Video). Das Video blendet ein und läuft einmal. Dann blendet es aus.
Während dem Video folgt das Portrait der Maus nicht.

### Erstellen

1. Einfacher Editor: Seite «Video» (Knopf «Video machen»). Vorlage wählen, «Video erstellen».
2. Beim fertigen Video: «Im Portrait abspielen».
3. Schritt «Anpassen», Karte «Video im Portrait»: wählen, wann es spielt.

Neue Videos aus dem einfachen Editor enden so, wie sie beginnen (`--back 0.6`: die letzten 0,6 Sekunden gehen zurück zum Foto).
So gibt es am Ende keinen Sprung. Ältere Videos haben das nicht.

### Auslösen

| Wie | Beispiel |
|---|---|
| Klick auf einen Knopf | `<button data-lp-video>Sag hallo</button>` |
| Maus auf einem Element | `<div data-lp-video="hover">…</div>` |
| Maus auf einem `data-look-here`-Knopf | `<looking-portrait … video-on="hover">` |
| Klick auf das Portrait | `<looking-portrait … video-on="click">` |
| Aus einem Script | `portrait.playVideo()` |

Das Video läuft ohne Ton. Mit Ton, wenn ein Klick es startet: `video-sound="1"`.
Ereignisse am Element: `lp-video-start`, `lp-video-end`.

### Technik

- `POST /api/heads/<name>/video` mit `{"series": "<serie>"}` kopiert das Video zum Export (`<name>-video.mp4`) und trägt es in `manifest.json` unter `"video"` ein. `{"series": ""}` nimmt es weg.
- Der Link (`/p/<token>/`) und der ZIP liefern die Datei mit. Der Link liefert das Video in Teilen (Range), das braucht Safari.
- Runde Portraits («Nur der Kopf») sind ein Ausschnitt vom Foto. Das Video zeigt das ganze Foto. `manifest.json` hat darum `"crop"` (Lage vom Ausschnitt), der Browser legt das Video passend darunter (`video-box`). Portraits von früher haben kein `"crop"`: einmal neu erstellen.
- Test-Konto: Das Video hat das kleine Schild. Nach dem Freischalten bekommt auch die Kopie beim Portrait die Fassung ohne Schild (`billing.clean_videos`).

## 3. Reaktionen: Was macht das Portrait wann?

Der Besucher macht etwas, das Portrait antwortet mit einer Mimik oder mit dem Video.
Ein Wert im Player, `react`, mit Paaren `aktion:reaktion`:

    <looking-portrait … react="hover:smile tap:zwinkern idle:brauen leave:skeptisch">

| Aktion | Wann | Art |
|---|---|---|
| `hover` | Maus auf einem `data-look-here`-Element (oder einem Element vom Selektor `look-here`) | Mimik bleibt, solange die Maus dort ist |
| `near` | Maus nah am Gesicht (ein Viertel der Bildbreite) | Mimik bleibt, solange die Maus dort ist |
| `click` | Klick auf ein `data-look-here`-Element (oder ein Element vom Selektor `look-here`) | einmal |
| `tap` | Klick auf das Portrait | einmal |
| `idle` | Maus steht so lange still wie `idle` (Sekunden) | einmal pro Stillstand |
| `leave` | Maus verlässt das Fenster | einmal |
| `show` | Portrait kommt ins Bild (0,7 s danach) | einmal pro Mal |

Reaktion: `smile`, ein Name aus `mimik` (`brauen`, `zwinkern`, `skeptisch`) oder `video`.

- Ist `react` gesetzt, entscheidet es allein. `smile-on`, `face` und `video-on` gelten dann nicht (nur `smile-on="always"` zeigt das Lächeln weiter). `react="none"` = nichts passiert.
- Eine kurze Mimik (Zwinkern) und das Video starten bei `hover` und `near` einmal, wenn die Maus ankommt.
- Alles läuft über die gleichen weichen Übergänge wie das Lächeln. Es läuft immer nur eine Sache: Während einem Video oder einer Mimik startet `idle`, `leave` und `show` nichts.
- Besucher mit «weniger Bewegung» im System: `idle`, `leave`, `show` und Videos ohne Klick starten nicht.
- Aus einem Script: `portrait.reactTo("tap")`.
- Laden: Die Bilder für `idle` und `leave` lädt der Browser erst, wenn sich eine echte Maus bewegt (ein Handy braucht sie nie). `show` wartet bis zu 15 s, bis seine Mimik geladen ist.
- Beispiel live: der Kopf oben auf lookingportrait.com (`site/demo/v6/manifest.json`): `near:smile show:zwinkern tap:video idle:brauen leave:skeptisch`.
- Einfacher Editor: Schritt «Anpassen», Karte «Was macht das Portrait wann?» (4 Momente, 3 weitere unter «Mehr Momente»). Er speichert nur noch `react` und nimmt `smile-on`, `face`, `video-on` weg. Portraits von früher liest er um (smile-on hover → `hover:…`, video-on click → `tap:video`).
- Grosser Editor: Karte «Reaktionen». Nichts gewählt = `react` wird nicht geschrieben, die Regeln vom Lächeln gelten.
- Das erste Video, das am Portrait hängt, bekommt `tap:video` (Klick auf das Portrait).

## Test

    python tools/test_mimik.py          # Export, Server, Link, ZIP und der Browser
    python tools/test_einfach.py        # der einfache Editor mit beiden Extras und der Karte «Was macht das Portrait wann?»

## More funny faces (web site gallery)

`generate.py --expressions` also knows `augenauf`, `schreck`, `schielen`, `kuss`, `schmollen`, `traurig`, `boese`, `grinsen`
(`export.MORE_EXPRESSIONS`, moves in `Renderer._MORE_FACES`). They are stronger than the three faces above and are made
only when named: `alle` and the editors do not include them. Not every face works on every picture (see `site/galerie/README.md`).
On lookingportrait.com each painting shows one of them while the torch shines on it (`data-face` in `site/index.html`).

### Video: Zwinkern und ruhiges Bild (2026-12-12)

Zwei Fehler im Video-Rendern (`driver7x7/animate.py`) sind behoben:

- Beim Zwinkern blieb die Pupille sichtbar. Der Renderer hat die scharfe Iris vom Foto in das Auge gesetzt, auch wenn das Lid zu war. Jetzt gilt im Video: Schliesst ein Auge, kommt das Lid von der KI (`Renderer.lid_motion`, `_closing_eyes`). Die Augen im Video kommen neu ganz von der KI (`--eyes model`, ruhiger; `--eyes photo` ist der alte Weg).
- Das Gesicht hat leicht geflackert. Die KI liest Kopf und Mimik aus jedem Videobild einzeln, das zittert ein wenig. Kopf und Lippen werden jetzt stärker über die Zeit geglättet, die Lider nur wenig (sie sind schnell). Auch die Bewegung für die scharfen Foto-Details wird über die Zeit geglättet (`--flow-smooth`).

Alte Videos haben die Fehler noch. Ein Video neu erstellen behebt sie.

### Zwinkern als Mimik: Auge ganz zu (2026-12-14)

Die Mimik «zwinkern» hatte zwei Fehler, beide zeigten eine Pupille auf dem geschlossenen Lid:

- In den Bildern: Der Renderer hat die Iris vom Foto in das Auge gesetzt. Jetzt gilt für alle Mimik-Bilder wie im Video: Schliesst ein Auge, kommt das Lid von der KI (`Renderer.render` schaltet `lid_motion` ein).
- Im Browser bei «Blick im Browser» (Körper-Modus): `looking-portrait-body.js` schiebt die Iris im Auge. Das lag über dem Lid. Jetzt blendet die Iris mit dem Zwinkern aus.

Portraits mit alten Zwinker-Bildern: «Mimik dazu erstellen» neu laufen lassen. Der Browser-Teil wirkt sofort.

## Teil 4: Der Knopf ohne Änderung am HTML (Selektor `look-here`)

Bis jetzt musste der Kunde `data-look-here` in seinen Knopf schreiben. Bei vielen Baukästen (Shopify, Wix, Squarespace) geht das nicht.
Darum gibt es den Wert `look-here`. Das ist ein CSS-Selektor. Jedes Element, das dazu passt, gilt für dieses Portrait wie ein Element mit `data-look-here`:

- Der Kopf schaut hin, wenn die Maus darauf ist (oder der Fokus).
- Die Reaktionen `hover` und `click` gelten dafür (und die alten Werte `smile-on="hover"` und `video-on="hover"`).

| Wo | Wie |
|---|---|
| Einfacher Editor | Karte «Was macht das Portrait wann?», Feld «Welcher Knopf ist es auf deiner Seite?» |
| Grosser Editor | Karte «Reaktionen», Feld «Knopf auf der Webseite (CSS-Selektor)» |
| Von Hand | `<looking-portrait … look-here=".kaufen-knopf, #kontakt">` |

So ist es gebaut:

- Der Wert liegt in `manifest.json` unter `player` (`"look-here": ".kaufen-knopf"`). Der Einbau-Code liest `manifest.json`. Darum gilt der Selektor von selbst: mit den 2 Zeilen, im ZIP und auf der Teilen-Seite. `index.html` im Export hat ihn als Attribut.
- `edit.py` (`clean_player`): nur Text, höchstens 200 Zeichen. Leer = der Wert ist weg.
- `web/looking-portrait.js`: `here()` und `ownHere()`. Ein falscher Selektor macht keinen Fehler, er passt nur auf nichts.
- Der Selektor gilt pro Portrait. `data-look-here` gilt weiter für alle Portraits der Seite.
- Die Editoren speichern einen falschen (halb getippten) Selektor nicht.
- «Zum Knopf» (Blick ohne Maus, `look-at`) im einfachen Editor nimmt den Selektor dazu.
- `look-at` ist etwas anderes: Dorthin schaut der Kopf, wenn die Maus still ist. Darum ist `look-here` ein eigener Wert.
- Tests: `tools/test_web.js` (Blick, Lächeln, Klick, falscher Selektor), `tools/test_einfach.js` (Feld, Speichern, Schritt «Einbauen»).
