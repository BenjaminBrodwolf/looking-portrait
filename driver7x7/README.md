# 7×7 aus einem Referenzclip

Ein frontales Foto + ein kurzer Clip, in dem ein Mensch 49 Punkte anschaut
→ 49 Bilder, in denen das Porträt mit Kopf und Augen in 49 Richtungen schaut
→ eine Demo, in der das Porträt der Maus folgt.

```
input/portrait.png ─┐
                    ├─ analyse_driver.py ─ render_driver.py ─ export.py ─→ demo/assets/
input/driver.mp4 ───┘   (Clip messen,       (LivePortrait,      (49 WebP, frames.json,
                         49 Frames wählen)   Bewegung übertragen) Richtungs-Check, Übersicht)
```

Alles läuft lokal und gratis. Keine bezahlte API. ComfyUI ist **nicht** nötig (siehe unten).

## 1. Clip aufnehmen

1. `driver7x7/aufnahmehilfe.html` im Browser öffnen, «Vollbild», «Start».
2. Kamera (Handy oder Webcam) direkt über der Bildschirmmitte, auf Augenhöhe, ca. 60 cm Abstand.
3. Mit Kopf **und** Augen dem leuchtenden Punkt folgen, wie wenn man jemanden anschaut.
   Mund zu, neutral schauen, Schultern ruhig. Gleichmässiges Licht, kein Gegenlicht.
4. Video (1080p, 30 oder 60 fps) als `input/driver.mp4` speichern.

Spiegeln ist egal: Das Script misst die Blickrichtung im Video selbst.
Der Clip ist nur für die Produktion. Er wird **nicht** mit der Demo ausgeliefert
und gehört nicht ins Repo (`input/` ist in `.gitignore`).

Die Person im Clip muss nicht die Person auf dem Foto sein. Übertragen wird nur die Bewegung.

## 2. Einrichten (einmal)

Wie im Haupt-README: Python 3.10–3.12, dann

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu   # ohne NVIDIA-GPU
./setup.sh
```

## 3. Rechnen

Zuerst 9 Testposen (Mitte, Seiten, Ecken). Das dauert ca. 1–2 Minuten auf einem Prozessor:

```bash
python driver7x7/analyse_driver.py input/driver.mp4 --grid 3
python driver7x7/render_driver.py input/portrait.png --grid 3
python driver7x7/export.py work/7x7/lp_3 --grid 3 --out work/7x7/check9
```

`work/7x7/check9/contact_sheet.jpg` anschauen: grüner Rahmen = Kopf und Pupillen zeigen in die
richtige Richtung. `work/7x7/pose_map_3.png` zeigt, welche Frames aus dem Clip gewählt wurden.

Wenn alles stimmt, alle 49 (ca. 6–8 Minuten auf 4 Prozessorkernen):

```bash
python driver7x7/analyse_driver.py input/driver.mp4 --grid 7
python driver7x7/render_driver.py input/portrait.png --grid 7
python driver7x7/export.py work/7x7/lp_7 --grid 7 --out driver7x7/demo/assets
```

Dann die Demo starten, siehe `demo/README.md`.

### Wichtige Einstellungen

| Option | Script | Standard | Wofür |
|---|---|---|---|
| `--max-yaw` | render_driver.py | 18 | grösste Kopfdrehung links/rechts in Grad. Darüber quetscht LivePortrait das Gesicht. |
| `--max-pitch` | render_driver.py | 12 | grösstes Nicken hoch/runter in Grad |
| `--no-symmetric` | render_driver.py | aus | Standard: beide Seiten drehen gleich weit. Mit dieser Option bleibt der Umfang aus dem Clip. |
| `--exp-gain` | render_driver.py | 1.0 | wie stark Augen und Mimik aus dem Clip übernommen werden |
| `--max-yaw`/`--max-pitch` | analyse_driver.py | 24 / 16 | wie weit (Kopf + Augen) der Clip für den Rand ausgewertet wird |
| `--width` | export.py | 720 | Breite der WebP-Bilder |

## So funktioniert es

1. **Clip messen** (`analyse_driver.py`): MediaPipe findet in jedem Frame das Gesicht.
   Daraus misst das Script die Kopfdrehung und wo die Pupillen zwischen den Augenwinkeln sitzen.
   Beides zusammen ist die Blickrichtung. Die Mitte ist der Median (dort schaut man am meisten hin).
   Pro Rasterpunkt nimmt es den Frame mit der passendsten Richtung. Es bevorzugt Frames, die
   scharf sind, ruhig (nicht mitten in einer Bewegung), mit offenen Augen und geschlossenem Mund.
   Die 49 Frames werden um das Gesicht herum ausgeschnitten (256 × 256).
2. **Bewegung übertragen** (`render_driver.py`): LivePortrait misst in jedem gewählten Frame
   Kopfdrehung und Mimik (inkl. Augapfel). Übertragen wird nur der *Unterschied* zum neutralen
   Frame (3,3). Kopfposition und Grösse bleiben die vom Foto. So bleiben Ausschnitt und Schultern ruhig.
   Danach schiebt der Detail-Schritt des Repos die scharfen Pixel aus dem Foto mit (optischer Fluss).
   Es werden keine Bilder erfunden: jedes Bild ist das Foto, bewegt wie ein echter Frame aus dem Clip.
3. **Export** (`export.py`): gleicher Ausschnitt für alle 49 Bilder, WebP, `frames.json`,
   Richtungs-Check (`check.json`) und beschriftete Kontaktübersicht (`contact_sheet.jpg`).

`frames.json`: `x=0` links, `x=6` rechts, `y=0` oben, `y=6` unten, aus Sicht der Besucher.
Neutral ist `(3,3)`.

## Video-Modus: das Portrait spielt ein Video nach

Wie in den LivePortrait-Beispielen: ein Foto und ein Video ergeben ein Video. Das Portrait übernimmt
Kopfhaltung, Augen und Mimik aus dem Video. Im Editor: Seite «Video-Modus (Referenzvideo)».

```bash
python driver7x7/animate.py --prepare clip.mp4 --out work/v --seconds 8     # 1. Gesicht aus dem Video schneiden
python driver7x7/animate.py input/portrait.png --out work/v                 # 2. Bilder rechnen -> work/v/vframes/
ffmpeg -framerate 25 -i work/v/vframes/f_%05d.jpg -c:v libx264 -crf 18 -pix_fmt yuv420p portrait.mp4
```

- Das erste Bild des Clips ist der Startpunkt. Der Clip beginnt mit ruhigem Gesicht und Blick in die Kamera.
- `--exp-mode full` (Standard) = ganze Mimik, `eyes` = nur Augen und Lider, `none` = nur Kopfhaltung.
- `--max-yaw 22 --max-pitch 15`: weiter dreht der Kopf nie. `--smooth 1`: glättet die Bewegung über die Zeit.
- `--no-detail`: ohne den Schritt für scharfe Foto-Details, ca. 3× schneller, weicher.
- Rechenzeit auf dem Prozessor: ca. 5 Sekunden pro Bild mit Details.

## Optional: mit ComfyUI

ComfyUI ist gratis (läuft lokal), wird aber nicht gebraucht. Wer die Schritte im ComfyUI-Fenster
sehen will:

```bash
git clone https://github.com/comfyanonymous/ComfyUI ~/ComfyUI && pip install -r ~/ComfyUI/requirements.txt
git clone https://github.com/kijai/ComfyUI-LivePortraitKJ ~/ComfyUI/custom_nodes/ComfyUI-LivePortraitKJ
pip install pykalman
# Gewichte OHNE landmark.onnx holen (sonst lädt der Node sie automatisch mit):
python -c "from huggingface_hub import snapshot_download as d; d('Kijai/LivePortrait_safetensors', local_dir='$HOME/ComfyUI/models/liveportrait', allow_patterns=['appearance_feature_extractor.safetensors','motion_extractor.safetensors','spade_generator.safetensors','stitching_retargeting_module.safetensors','warping_module.safetensors'])"
python driver7x7/run_comfy.py input/portrait.png --grid 3 --comfy ~/ComfyUI
python driver7x7/export.py work/7x7/comfy_3 --grid 3 --out work/7x7/check9_comfy
```

`run_comfy.py` hängt `driver7x7/comfy_nodes` in ComfyUI ein und schickt `workflow_api.json`.
Achtung: **Nicht** die Nodes «LivePortrait Load MediaPipe Cropper» oder «Load Cropper» von
LivePortraitKJ benutzen. Beide laden `landmark.onnx` (bzw. `landmark_model.pth`, eine Kopie davon),
und dieses Modell ist nur für nichtkommerzielle Nutzung. Unser Node
«LP7x7 MediaPipe-only Cropper» macht dasselbe nur mit MediaPipe.
Der ComfyUI-Weg hat den Detail-Schritt und die Winkelgrenze nicht. Die Bilder sind darum weicher.

## Lizenzen

| Teil | Wofür | Lizenz | Weg |
|---|---|---|---|
| [LivePortrait](https://github.com/KwaiVGI/LivePortrait) Code + Gewichte (`base_models`, `retargeting_models`) | Kopf und Augen bewegen | MIT (© Kuaishou) | Standard |
| [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) (Modell `face_landmarker.task`) | Gesicht finden, Blick messen | Apache-2.0 | beide |
| PyTorch, OpenCV, NumPy, Pillow, SciPy, scikit-image | Rechnen, Bilder | BSD / Apache-2.0 / MIT-artig | beide |
| [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | Oberfläche | GPL-3.0 (nur als lokales Werkzeug genutzt, nichts davon wird ausgeliefert) | optional |
| [ComfyUI-LivePortraitKJ](https://github.com/kijai/ComfyUI-LivePortraitKJ) | LivePortrait-Nodes | MIT | optional |
| [Kijai/LivePortrait_safetensors](https://huggingface.co/Kijai/LivePortrait_safetensors) (nur die 5 Netze) | dieselben LivePortrait-Gewichte als safetensors | Umwandlung der MIT-Gewichte (Modellkarte nennt keine eigene Lizenz) | optional |

**Nie verwendet:** InsightFace / `buffalo_l`, `landmark.onnx`, `landmark_model.pth`, X-Pose, Tier-Modelle.
Alle sind nur für nichtkommerzielle Nutzung.

Dies ist keine Rechtsberatung. Vor Kundenarbeit selbst prüfen.
