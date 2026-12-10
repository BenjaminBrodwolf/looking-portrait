# Kundendateien im S3-Bucket (Infomaniak)

Fotos, Videos und fertige Portraits von Kunden liegen in einem S3-Bucket bei Infomaniak (Schweiz).
Die Platte vom Server bleibt klein. Der Editor arbeitet wie vorher: es ändert sich nichts an den Seiten.

## Was liegt wo

| Was | Wo |
|---|---|
| Fotos (`fotos/`), Portraits (`dist/`, `dist3d/`), Videos und Serien (`driver/`), vom Admin und von jedem Konto (`users/<id>/…`) | Bucket (und eine Kopie auf der Platte, solange sie gebraucht wird) |
| Konten, Bestellungen, Support-Chat, Einstellungen (`.accounts.json`, `.orders.json`, `.support.json` …) | nur Server |
| Rechen-Cache (`work/`) | nur Server |

Der Name im Bucket ist der Pfad unter `/data`, zum Beispiel `users/ab12…/dist/anna/anna.webp`.

## So läuft es

1. **Hochladen.** Alle 5 Minuten, und nach jeder Rechnung, kopiert der Server neue und geänderte Dateien in den Bucket.
   Beim ersten Start mit S3 lädt er alles hoch, was schon da ist. Das ist der Umzug. Du musst nichts tun.
2. **Platz frei machen.** Eine grosse Datei (ab 256 KB), die 14 Tage niemand gebraucht hat, wird auf der Platte
   durch eine kleine Notiz ersetzt. In der Notiz steht, wo die Datei im Bucket liegt. Vorher prüft der Server,
   dass die Datei wirklich im Bucket ist.
3. **Zurückholen.** Braucht jemand die Datei (Editor, Demo-Link, eingebautes Portrait, ZIP, neu rechnen), holt
   der Server sie aus dem Bucket zurück. Das dauert etwa eine Sekunde. Danach bleibt sie wieder 14 Tage da.
4. **Löschen.** Was auf dem Server gelöscht wird, wird auch im Bucket gelöscht (beim zweiten Durchgang, also
   nach etwa 10 Minuten). Der Papierkorb (30 Tage) gilt wie vorher.
5. **Umbenennen und kopieren** geht wie vorher. Der Bucket zieht beim nächsten Durchgang nach.

Sicherung: Sieht der Daten-Ordner ganz leer aus (Platte nicht da), löscht der Server nichts im Bucket.

## Einrichten

In Infomaniak: Public Cloud → Projekt `lookingportrait-files` → Object Storage → Bucket `lookingportrait-files`
(privat, ohne Versionen). Unter «Zugriffsliste» einen Zugriff anlegen: das gibt Access Key und Secret Key.

In Coolify bei der App `lookingportrait-editor` (Environment Variables):

```
S3_ENDPOINT=https://s3.gva1.infomaniak.cloud
S3_REGION=gva1
S3_BUCKET=lookingportrait-files
S3_ACCESS_KEY=…
S3_SECRET_KEY=…
```

Fehlt einer der Werte, ist S3 aus und alle Dateien bleiben auf der Platte, wie früher.

Zum Feinstellen (alle freiwillig): `S3_KEEP_DAYS` (Tage bis Platz frei wird, 14), `S3_SYNC_MIN` (Minuten zwischen
zwei Durchgängen, 5), `S3_MIN_KB` (kleinere Dateien bleiben immer auf der Platte, 256), `S3_PREFIX` (Unterordner im Bucket).

## Nachsehen

- Beim Start steht im Log `S3: ja`. Jeder Durchgang, der etwas tut, schreibt eine Zeile: `S3: 12 hochgeladen, …`.
- Als Admin: `https://editor.lookingportrait.com/api/info` zeigt unter `s3` die Zahl der Dateien, wie viele nur
  im Bucket sind, wie viel Platz frei wurde und den letzten Durchgang (mit Fehler, falls es einen gab).

## Von Hand (im Container)

```
python -m lookingportrait.storage status  --data /data
python -m lookingportrait.storage restore --data /data   # alles zurück auf die Platte (z. B. um S3 abzuschalten)
python -m lookingportrait.storage pull    --data /data   # neuer, leerer Server: alle Dateien aus dem Bucket eintragen
```

Neuer Server: `.accounts.json` und die anderen Punkt-Dateien aus `/data` kopieren, dann `pull`. Die Bilder
kommen bei Bedarf von selbst.

## Technik

`lookingportrait/storage.py`. Der Editor ruft vor dem Lesen `storage.ensure(pfad)` auf (in `edit.py`,
`export.write_pages`, `api3d.py`, `driver7x7/editor_api.py`, und vor jedem Job in `jobs.py`).
Die Notiz ist eine Datei mit `LPS3\0` am Anfang und JSON dahinter (Schlüssel, Grösse, Zeit). Sie behält die
Zeit der echten Datei. `/data/.s3-index.json` ist nur ein Zwischenspeicher; die Wahrheit sind die Dateien und Notizen.

Test: `python tools/test_storage.py` (braucht `boto3` und `moto[s3,server]`; ein nachgemachtes S3 auf dem eigenen Computer).
