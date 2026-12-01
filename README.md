> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Gerber Silkscreen RefDes OCR Export

Standalone application window (not a browser): import an RS-274X Gerber, first verify the board orientation and tick the layers, then box-select identical pads to extract coordinates, drop the extra panels and keep only one, open "RefDes OCR live correction" to recognize the silkscreen reference designators, and finally export. Layer bar on the left, coordinate bar on the right; both column widths stretch to fit their content while loading, and the preview canvas zooms/pans like Yuhua GerView.

1. **File → Open File** (RS-274X / `.gbx`, including extension-less `to`/`ts`), confirm top/bottom side and tick the layers you need
2. On the pad/solder-paste layer, **box-select identical pads** to extract coordinates; after boxing a region, use the right-click menu **Keep only selected panel** to remove the other panels
3. **File → RefDes OCR** opens "RefDes OCR live correction": tick **Auto label** to scan the silkscreen (C63, U11…) and attach it to the parts; when unticked only the graphics are shown, and you type the designator after clicking. F1/F2 previous/next
4. **File → Export** CSV, Excel, RefDes drawing PDF

Sample boards (`111/`, `DS2L02196A/`, `灯板.gbx`) are not in the Git tree; see `business-gerber-data.zip` under "Reference assets / large files" below. After extracting it into the repo root, the window loads `DS2L02196A` automatically on start.

## Scope

Only four steps: import an RS-274X Gerber and confirm orientation/layers → box-select pads, extract coordinates and keep a single panel → RefDes OCR live correction (auto labeling can be toggled) → export CSV / Excel / RefDes drawing PDF.

Does not include SMT programming, MES, component libraries, feeders, machine teaching, Yamaha/ODB/DXF/drill/netlist/CAM layer operations, or a web front end.

## Install

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## Standalone application window

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

The window title is `Gerber 位号识别`: black Gerber canvas, magenta pads, white silkscreen, full-window white crosshair (red dot at the intersection), top-left HUD (coordinates/zoom/**positive negative**/**coordinate layer**). The top menu bar is **File / View / Layer / Edit / RefDes OCR**. The File menu holds Open File / Clear Layers / RefDes OCR / Export / To Clipboard. **Open File** opens "File import" (RS-274X Gerber, several layers can be selected); after import only the layers are loaded — coordinates are not extracted and OCR does not run automatically. Use the view first to confirm top/bottom, then tick the pad or solder-paste layer on the left; right-clicking a layer allows **single-layer positive/negative, rotate, mirror, nudge**. After box-selecting identical pads, right-click **Extract coordinates from selected pads**, or use the Edit menu **Select identical pads** / **Round LED board** / **Extract 45° identical pad coordinates 1/2** / **Rotate layer 90°** / **Apply pad-center coordinates to identical parts**. **Select identical pads** expands the highlight by size (W/H) and does not treat the whole box as one footprint, which would throw away most pads; **Round LED board** extracts all-angle LEDs in one click as Yuhua does (diagonal angle 2); the Layer menu and right-click allow **Rotate 90°**. Once coordinates exist you can right-click **Delete selected parts**, **Keep only selected panel**, **Trim layers**, **Merge panels into one board**. The origin is the bottom-left corner of the selected pads' AABB. **File → RefDes OCR** opens "RefDes OCR live correction": auto labeling is ticked by default, RapidOCR scans the silkscreen and attaches it to the parts; when unticked only the graphics are shown, and after clicking a part you type into the "RefDes" box. F1/F2 switch to the previous/next. Results are written to the coordinate bar on the right of the window (RefDes / X(mm) / Y(mm) / Rotation / Layer), with the layer bar on the left; both column widths are measured from the headers and cell contents at initialization and the left and right side bars expand until the text is fully visible (the columns can still be dragged afterwards). The bottom bar's relative coordinates / zoom / layer name / status are distributed by window width, shortened when too long with a tooltip showing the full text, so they never overlap. **Clear layers** unloads the Gerber, the coordinates and the preview, and the canvas goes blank (the imported base image is not left behind). Canvas zoom/pan follows Yuhua GerView pcbImagePanel: the wheel immediately transforms the last 1:1 vector frame, right-drag pans that frame, the crosshair intersection is a red dot; part boxes are always overlaid in world coordinates; the antialiased vector redraw happens when idle. Export first asks for the side (top T / bottom B) and writes CSV / Excel / RefDes drawing PDF.

This program has only the desktop window, with no user-facing command-line batch mode. `python -m gerber_ocr` simply opens the window.

## Layer name conventions

| Role | Recognition cues |
|------|----------|
| Silkscreen | `SY`, `silk`, `gto`, `to`, `.gts` solder-mask strokes (when there is no overlay) |
| Solder-paste coordinates | `SolderPaste`, `钢网`, `paste`, `gtp` |
| Pad/copper | `TP`, `.gtl` / `.gbl` |

## Tests

```bash
python -m pytest tests -q
```

Without the business Gerber data downloaded, the cases that depend on `111/`, `DS2L02196A/`, `灯板.gbx` are **skipped** (CI does not turn red), and the skip reason contains the download command. To run the full board-level tests locally:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## How to record a demo

1. After installing the dependencies, start the desktop window in the repo root:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   If the samples are already extracted, `DS2L02196A` loads automatically (when that directory is missing, click "Open" and pick a Gerber).
2. Start screen recording (Windows: Win+G or OBS; macOS: Cmd+Shift+5; Linux: OBS / `ffmpeg -f x11grab`). Recording only the program window is enough.
3. Operate in this order:
   - Move the mouse over the black canvas to show the full-window crosshair and the live coordinates and zoom at the top left; the wheel immediately zooms the last vector frame (not a stepped PNG).
   - After importing the Gerber, confirm the board orientation, tick the pad layer, box-select pads to extract coordinates; keep only the selected panel if needed.
   - Open **File → RefDes OCR**, tick auto labeling, and designators such as C63 and U11 appear in the coordinate bar on the right.
   - Click **File → Export**, choose side `T`, confirm and pick an empty folder to generate CSV / Excel / RefDes drawing PDF.
   - (Optional) Click **View → Negative** / **Positive** to switch polarity, then **File → Open File** to load another sample set.
4. Stop recording. About 45–90 seconds is enough to make the flow clear.

## Reference assets / large files

The following items have been removed from the Git tree and moved to the private pre-release [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media) (**do not** overwrite the existing `windows-portable` tag). The former `yuhua-ref` has been merged into that release as `yuhua-smt-install.zip`. Tests and CI **do not need** these files; their absence is not a product failure.

| Original path | Release asset | Description |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | Reference MES installer (about a 41MB exe + uninstaller). **For on-site comparison only, not a product.** Do not pack cracked/third-party installers into the portable build or any other product release. |
| Former `yuhua-ref` | `yuhua-smt-install.zip` | Yuhua SMT fast programming system / GerView installer (layout and Gerber pipeline reference). **Not a product, do not pack it into the portable build.** Contains SQL configuration; do not commit the ini to Git. |
| UI extracted from the installer | `yuhua-ui.zip` | GerView window, rulers, toolbar icons, coordinate layer colors. **Not a product, do not pack it into the portable build.** Contains no SQL ini. Use this to match the style; there is no need to unpack the whole installer. |
| `demo.mp4` | `demo.mp4` | Demo recording (about 12.5MB) |
| `video/` (28 `.mp4`, formerly Git LFS) | `video.zip` | Reference demo video collection (about 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | Business Gerber data (one zip; extract it back into the repo root) |

Download (requires read access to this private repo):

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

Extracting `smt-mes.zip` yields `SMT生产管理系统/`; extracting `video.zip` yields `video/*.mp4`; extracting `business-gerber-data.zip` yields `111/`, `DS2L02196A/`, `灯板.gbx`. These paths are already in `.gitignore`, so do not commit them again. The manifest and SHA256 are in `MANIFEST.txt` of the same release.

This time **Git history was not rewritten**: old commits still contain LFS pointers and objects. Cloning the current `main` no longer downloads these blobs; reclaiming GitHub LFS quota would require a separate history cleanup.

## Windows portable build (no Python install needed)

The program, 64-bit Python, the OCR models and the WinForms drawing window are packed into one folder that can be copied to Windows 10/11 and started by double-clicking.

Build and overwrite the rolling pre-release with one command from the repo root:

```bash
python pack/publish_rolling.py
```

**Every merge into `main` publishes a new build**; it runs only in the cloud environment, not through GitHub Actions. A Cursor-hosted Cloud Agent **does not run `sessionStart`**, so `.cursor/hooks.json` compares **`origin/main`** with the current rolling build commit on **`stop` and `afterAgentResponse`**; when main contains unpublished product changes, the hook runs `python pack/publish_rolling.py --ref origin/main` on this machine itself (600-second timeout). Feature branches not merged into main are not published. If the same main commit has already been built, it is skipped. Build logs go to stderr; the hook writes only JSON to stdout.

This produces `dist/GerberOCR-windows/` and `dist/GerberOCR-windows.zip`, and uploads it to [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable), overwriting the zip of the same name. Build only, without publishing:

```bash
python pack/build_windows_portable.py
```

On Windows, extract and double-click `GerberOCR.bat`. Do not split up the `runtime` directory. No preinstalled Python, pip or Tesseract is needed. Just download `GerberOCR-windows.zip` from the page. Each successful build overwrites the same file.
