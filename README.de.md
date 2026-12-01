> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Gerber-Siebdruck-RefDes-OCR-Export

Eigenständiges Programmfenster (kein Browser): Nach dem Import eines RS-274X-Gerbers zuerst die Platinenlage prüfen und die Layer ankreuzen, dann gleiche Pads per Rahmenauswahl erfassen und Koordinaten extrahieren, überzählige Panels löschen und nur eines behalten, „RefDes-OCR-Live-Korrektur“ öffnen, um die Siebdruck-Referenzbezeichner zu erkennen, und zuletzt exportieren. Layerleiste links, Koordinatenleiste rechts; beide Spaltenbreiten werden beim Laden an den Inhalt angepasst, und die Vorschau-Leinwand zoomt und verschiebt wie Yuhua GerView.

1. **Datei → Datei öffnen** (RS-274X / `.gbx`, auch `to`/`ts` ohne Endung), Bestückungsseite oben/unten prüfen und die benötigten Layer ankreuzen
2. Auf dem Pad-/Stencil-Layer **gleiche Pads per Rahmenauswahl erfassen**, um Koordinaten zu extrahieren; nach der Auswahl eines Bereichs über das Kontextmenü **Nur ausgewähltes Panel behalten** die anderen Panels entfernen
3. **Datei → RefDes-OCR** öffnet „RefDes-OCR-Live-Korrektur“: **Automatische Beschriftung** ankreuzen, um den Siebdruck (C63, U11…) zu scannen und an die Bauteile zu heften; ohne Haken werden nur die Grafiken gezeigt, und nach dem Anklicken tippt man den Bezeichner ein. F1/F2 vorheriges/nächstes
4. **Datei → Exportieren** CSV, Excel, RefDes-Zeichnung als PDF

Die Beispielplatinen (`111/`, `DS2L02196A/`, `灯板.gbx`) liegen nicht im Git-Baum; siehe `business-gerber-data.zip` unter „Referenzmaterial / große Dateien“ weiter unten. Nach dem Entpacken in das Repository-Wurzelverzeichnis lädt das Fenster beim Start automatisch `DS2L02196A`.

## Umfang

Nur vier Schritte: RS-274X-Gerber importieren und Lage/Layer prüfen → Pads per Rahmenauswahl erfassen, Koordinaten extrahieren und ein einziges Panel behalten → RefDes-OCR-Live-Korrektur (automatische Beschriftung umschaltbar) → CSV / Excel / RefDes-Zeichnung als PDF exportieren.

Nicht enthalten sind SMT-Programmierung, MES, Bauteilbibliotheken, Feeder, Maschinenteaching, Yamaha-/ODB-/DXF-/Bohr-/Netzlisten-/CAM-Layer-Operationen sowie eine Weboberfläche.

## Installation

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Eigenständiges Programmfenster

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

Der Fenstertitel ist `Gerber 位号识别`: schwarze Gerber-Leinwand, magenta Pads, weißer Siebdruck, weißes Fadenkreuz über das ganze Fenster (roter Punkt am Schnittpunkt), HUD oben links (Koordinaten/Zoom/**Positiv Negativ**/**Koordinaten-Layer**). Die obere Menüleiste ist **Datei / Ansicht / Layer / Bearbeiten / RefDes-OCR**. Das Dateimenü enthält Datei öffnen / Layer leeren / RefDes-OCR / Exportieren / In die Zwischenablage. **Datei öffnen** zeigt „Dateiimport“ (RS-274X-Gerber, mehrere Layer wählbar); nach dem Import werden nur die Layer geladen, es werden keine Koordinaten extrahiert und es läuft keine OCR automatisch. Zuerst in der Ansicht oben/unten prüfen, dann links den Pad- oder Stencil-Layer ankreuzen; per Rechtsklick auf einen Layer sind **Positiv/Negativ einzelner Layer, Drehen, Spiegeln, Verschieben** möglich. Nach der Rahmenauswahl gleicher Pads per Rechtsklick **Koordinaten aus gewählten Pads extrahieren**, oder im Menü Bearbeiten **Gleiche Pads auswählen** / **Runde LED-Platine** / **Koordinaten gleicher Pads unter 45° extrahieren 1/2** / **Layer um 90° drehen** / **Pad-Mittelpunktkoordinaten auf gleiche Bauteile anwenden**. **Gleiche Pads auswählen** erweitert die Hervorhebung nach Größe (W/H) und behandelt den ganzen Rahmen nicht als ein einziges Footprint, wodurch die meisten Pads verloren gingen; **Runde LED-Platine** extrahiert wie bei Yuhua mit einem Klick die LEDs aller Winkel (Diagonalwinkel 2); Layer-Menü und Rechtsklick erlauben **Um 90° drehen**. Sobald Koordinaten vorhanden sind, erlauben Rechtsklick **Ausgewählte Bauteile löschen**, **Nur ausgewähltes Panel behalten**, **Layer beschneiden**, **Panels zu einer Platine zusammenführen**. Der Ursprung ist die linke untere Ecke der AABB der ausgewählten Pads. **Datei → RefDes-OCR** öffnet „RefDes-OCR-Live-Korrektur“: Automatische Beschriftung ist standardmäßig angehakt, RapidOCR scannt den Siebdruck und heftet ihn an die Bauteile; ohne Haken werden nur die Grafiken gezeigt, und nach dem Anklicken eines Bauteils tippt man in das Feld „RefDes“. F1/F2 wechseln zum vorherigen/nächsten. Die Ergebnisse werden in die Koordinatenleiste rechts im Fenster geschrieben (RefDes / X(mm) / Y(mm) / Drehung / Layer), die Layerleiste steht links; beide Spaltenbreiten werden beim Initialisieren aus Kopfzeile und Zellinhalten gemessen, und die linke und rechte Seitenleiste werden erweitert, bis der Text vollständig sichtbar ist (die Spalten lassen sich danach noch ziehen). Die untere Leiste verteilt relative Koordinaten / Zoom / Layername / Status nach Fensterbreite, kürzt bei Überlänge und zeigt den Volltext in einem Tooltip, sodass sie sich nie überdecken. **Layer leeren** entlädt Gerber, Koordinaten und Vorschau, und die Leinwand wird wieder leer (das importierte Grundbild bleibt nicht zurück). Zoom und Verschieben der Leinwand folgen Yuhua GerView pcbImagePanel: Das Mausrad transformiert sofort das letzte 1:1-Vektorbild, Rechtsziehen verschiebt dieses Bild, der Fadenkreuzschnittpunkt ist ein roter Punkt; Bauteilrahmen liegen immer in Weltkoordinaten darüber; das antialiasing-Vektor-Neuzeichnen erfolgt im Leerlauf. Der Export fragt zuerst die Seite ab (oben T / unten B) und schreibt CSV / Excel / RefDes-Zeichnung als PDF.

Dieses Programm hat nur das Desktop-Fenster, keinen benutzerseitigen Stapelbetrieb über die Kommandozeile. `python -m gerber_ocr` öffnet einfach das Fenster.

## Layer-Namenskonventionen

| Rolle | Erkennungsmerkmale |
|------|----------|
| Siebdruck | `SY`, `silk`, `gto`, `to`, `.gts` Lötstopplack-Striche (wenn kein Overlay vorhanden ist) |
| Stencil-Koordinaten | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Pads/Kupfer | `TP`, `.gtl` / `.gbl` |

## Tests

```bash
python -m pytest tests -q
```

Ohne heruntergeladene Business-Gerber werden die Fälle, die von `111/`, `DS2L02196A/`, `灯板.gbx` abhängen, **übersprungen** (CI wird nicht rot), und der Skip-Grund enthält den Download-Befehl. Für die vollständigen platinenbezogenen Tests lokal:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## So nimmt man eine Demo auf

1. Nach der Installation der Abhängigkeiten das Desktop-Fenster im Repository-Wurzelverzeichnis starten:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   Sind die Beispiele bereits entpackt, wird `DS2L02196A` automatisch geladen (fehlt das Verzeichnis, über „Öffnen“ ein Gerber wählen).
2. Bildschirmaufnahme starten (Windows: Win+G oder OBS; macOS: Cmd+Shift+5; Linux: OBS / `ffmpeg -f x11grab`). Es genügt, nur das Programmfenster aufzunehmen.
3. In dieser Reihenfolge vorgehen:
   - Die Maus über die schwarze Leinwand bewegen, um das Fadenkreuz über das ganze Fenster sowie die Live-Koordinaten und den Zoom oben links zu zeigen; das Mausrad vergrößert sofort das letzte Vektorbild (kein abgestuftes PNG).
   - Nach dem Gerber-Import die Platinenlage prüfen, den Pad-Layer ankreuzen, Pads per Rahmenauswahl erfassen und Koordinaten extrahieren; bei Bedarf nur das ausgewählte Panel behalten.
   - **Datei → RefDes-OCR** öffnen, automatische Beschriftung ankreuzen, und in der Koordinatenleiste rechts erscheinen Bezeichner wie C63 und U11.
   - **Datei → Exportieren** anklicken, Seite `T` wählen, bestätigen und einen leeren Ordner auswählen, um CSV / Excel / RefDes-Zeichnung als PDF zu erzeugen.
   - (Optional) **Ansicht → Negativ** / **Positiv** anklicken, um die Polarität zu wechseln, dann **Datei → Datei öffnen**, um einen anderen Beispielsatz zu laden.
4. Aufnahme stoppen. Etwa 45–90 Sekunden genügen, damit der Ablauf klar wird.

## Referenzmaterial / große Dateien

Die folgenden Inhalte wurden aus dem Git-Baum entfernt und in die private Vorabveröffentlichung [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) verschoben (**nicht** das vorhandene Tag `windows-portable` überschreiben). Das frühere `yuhua-ref` ist als `yuhua-smt-install.zip` in dieses Release eingegangen. Tests und CI **brauchen** diese Dateien nicht; ihr Fehlen ist kein Produktfehler.

| Ursprünglicher Pfad | Release-Asset | Beschreibung |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | MES-Installationspaket als Referenz (etwa 41MB exe + Deinstaller). **Nur zum Abgleich vor Ort, kein Produkt.** Gecrackte/fremde Installationspakete nicht in das portable Paket oder andere Produkt-Releases packen. |
| Früheres `yuhua-ref` | `yuhua-smt-install.zip` | Installationspaket von Yuhua SMT fast programming system / GerView (Referenz für Layout und Gerber-Pipeline). **Kein Produkt, nicht in das portable Paket packen.** Enthält SQL-Konfiguration; die ini nicht in Git committen. |
| Aus dem Installer entpackte Oberfläche | `yuhua-ui.zip` | GerView-Fenster, Lineale, Toolbar-Symbole, Farben des Koordinaten-Layers. **Kein Produkt, nicht in das portable Paket packen.** Enthält keine SQL-ini. Zum Angleichen des Stils verwenden; das ganze Paket muss dafür nicht entpackt werden. |
| `demo.mp4` | `demo.mp4` | Demoaufnahme (etwa 12.5MB) |
| `video/` (28 `.mp4`, früher Git LFS) | `video.zip` | Sammlung von Referenz-Demovideos (etwa 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Business-Gerber-Daten (ein Zip; zurück ins Repository-Wurzelverzeichnis entpacken) |

Download (erfordert Leserechte auf dieses private Repository):

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

Das Entpacken von `smt-mes.zip` ergibt `SMT生产管理系统/`; `video.zip` ergibt `video/*.mp4`; `business-gerber-data.zip` ergibt `111/`, `DS2L02196A/`, `灯板.gbx`. Diese Pfade stehen bereits in `.gitignore`; bitte nicht erneut committen. Manifest und SHA256 stehen in `MANIFEST.txt` desselben Releases.

Diesmal **wurde die Git-Historie nicht umgeschrieben**: alte Commits enthalten weiterhin LFS-Zeiger und -Objekte. Ein Klon des aktuellen `main` lädt diese Blobs nicht mehr herunter; um GitHub-LFS-Kontingent zurückzugewinnen, wäre eine separate Historiebereinigung nötig.

## Portables Windows-Paket (ohne Python-Installation)

Programm, 64-Bit-Python, OCR-Modelle und das WinForms-Zeichenfenster werden in einen Ordner gepackt, der sich nach Windows 10/11 kopieren und per Doppelklick starten lässt.

Mit einem Befehl im Repository-Wurzelverzeichnis bauen und die rollierende Vorabveröffentlichung überschreiben:

```bash
python pack/publish_rolling.py
```

**Nach jedem Merge in `main` wird neu veröffentlicht**; das läuft nur in der Cloud-Umgebung, nicht über GitHub Actions. Ein bei Cursor gehosteter Cloud Agent **führt `sessionStart` nicht aus**, daher vergleicht `.cursor/hooks.json` bei **`stop` und `afterAgentResponse`** **`origin/main`** mit dem Commit des aktuellen rollierenden Pakets; enthält main unveröffentlichte Produktänderungen, führt der Hook auf dieser Maschine selbst `python pack/publish_rolling.py --ref origin/main` aus (Zeitlimit 600 Sekunden). Feature-Branches, die nicht in main gemerged sind, werden nicht gepackt. Wurde derselbe main-Commit bereits gebaut, wird er übersprungen. Build-Logs gehen nach stderr, der Hook schreibt nur JSON nach stdout.

Ergebnis sind `dist/GerberOCR-windows/` und `dist/GerberOCR-windows.zip`, hochgeladen zu [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable), wobei das gleichnamige Zip überschrieben wird. Nur bauen, nicht veröffentlichen:

```bash
python pack/build_windows_portable.py
```

Unter Windows entpacken und `GerberOCR.bat` doppelklicken. Das Verzeichnis `runtime` nicht auseinandernehmen. Python, pip oder Tesseract müssen nicht vorinstalliert sein. Es genügt, `GerberOCR-windows.zip` von der Seite herunterzuladen. Jeder erfolgreiche Build überschreibt dieselbe Datei.
