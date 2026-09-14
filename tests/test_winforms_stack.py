from pathlib import Path

from gerber_ocr import desktop, winforms_host, winforms_preview
from gerber_ocr.view_layers import COORD_NAME


ROOT = Path(__file__).resolve().parents[1]
CS = list((ROOT / "desktop_win").glob("*.cs"))


def _cs() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in CS)


def test_winforms_project_is_gerview_stack():
    csproj = (ROOT / "desktop_win" / "GerberOcr.Desktop.csproj").read_text(encoding="utf-8")
    assert "net472" in csproj
    assert "UseWindowsForms" in csproj
    src = _cs()
    assert "DrawMouseCross" in src
    assert "DrawGdiHair" in src
    assert "InvalidateHair" in src
    assert "_lastClient" in src
    assert "NotifyCross" in src
    assert "TickCount" in src
    assert "FillRectangle" in src
    assert "DrawReversibleFrame" not in src
    assert "DashStyle.Dash" in src
    assert "DrawMarqueeGdi" in src
    assert "HitsMarquee" in src
    assert "void CadWorld" in src
    assert "CadScale" in src
    assert "pcbImagePanel" in src
    assert "PcbImagePanel_Paint" in src
    assert "PaintBoard" in src
    assert "g.Clear(Color.Black)" in src
    assert "NearestNeighbor" in src
    assert "GraphicsUnit.Pixel" in src
    assert "BitBlt" not in src
    assert "BlitCache" not in src
    assert "EnsureView" not in src
    assert "PaintVisible" not in src
    assert "Format32bppPArgb" not in src
    assert "XorHair" not in src
    assert "PatBlt" not in src
    vis = src[src.find("void DrawBoardVis") : src.find("void OverlayAa")]
    assert "_aa != null" in vis
    assert "Scale / Math.Max(Ppm" in vis
    assert vis.find("_aa != null") < vis.find("g.DrawImage(_board")
    paint = src[src.find("void PcbImagePanel_Paint") : src.find("void DrawGdiHair")]
    assert "PaintBoard" in paint
    assert "DrawImage" in paint
    assert "NearestNeighbor" in paint
    assert "HighQualityBicubic" not in paint
    paint_into = src[src.find("void PaintBoardInto") : src.find("bool PanByScrollWindow")]
    assert "DrawPadEdgesAa" not in src
    assert "CreateOblongPath" not in src
    assert "CreatePolygonPath" not in src
    assert "SmoothingMode.HighQuality" not in src
    assert "LooksLikeEllipse" not in src
    assert "Pts.Length >= 8" not in src
    assert "0.12 * span" not in src
    assert "OverlayAa" in paint_into
    assert "SmoothingMode.None" in paint_into
    assert "g.FillEllipse" in src
    assert "IsCirclePad" not in src
    assert "bool ellipse = gp.Pts != null && gp.Pts.Length >= 8" not in src
    assert "g.Clear(Color.Black)" in paint
    assert "DrawHairOn" not in paint
    assert "DrawReversibleLine" not in paint
    assert "ControlPaint.DrawReversibleLine" not in src
    onpaint = src[src.find("void OnPaint(PaintEventArgs") : src.find("void PcbImagePanel_Paint")]
    assert "DrawGdiHair" in onpaint
    hair = src[src.find("void DrawGdiHair") : src.find("void DrawParts")]
    assert "FillRectangle" in hair
    assert "SmoothingMode.None" in hair
    assert "DrawLine" not in hair
    assert "PcbImagePanel_MouseMove" in src
    move = src[src.find("void PcbImagePanel_MouseMove") : src.find("void pcbImagePanel_MouseLeave")]
    assert "ShowCrossAt" in move
    pan_move = move[move.find("if (_panning)") : move.find("if (_marquee)")]
    assert "ViewIdle" in pan_move
    assert "Vcx" in pan_move
    assert "PaintBoard" not in pan_move
    assert "PanByScrollWindow" in pan_move
    assert "Invalidate" in pan_move
    mq = move[move.find("if (_marquee)") :]
    assert "ShowCrossAt" in mq
    assert "NotifyCross" in mq
    assert "DrawReversibleFrame" not in mq
    show = src[src.find("void ShowCrossAt") : src.find("void HideCross")]
    assert "InvalidateHair" in show
    assert "CreateGraphics" not in show
    down = src[src.find("void PcbImagePanel_MouseDown") : src.find("void PcbImagePanel_MouseUp")]
    assert down.count("Capture = true") >= 2
    sel = src[src.find("void SelectInMm") : src.find("void SelectAll")]
    assert "HitsMarquee" in sel
    assert "mm.Contains" not in sel
    assert "PresentBoardAndHair" in src
    up = src[src.find("void PcbImagePanel_MouseUp") : src.find("void PcbImagePanel_MouseMove")]
    assert "PresentBoardAndHair" in up
    hide = src[src.find("void HideCross") : src.find("void InvalidateHair")]
    assert "InvalidateHair" in hide
    assert "CreateGraphics" not in hide
    assert "GdiFlush" not in src
    assert "EraseMouseCross" not in src
    assert "PaintMouseCross" not in src
    assert "_xorVisible" not in src
    manifest = (ROOT / "desktop_win" / "app.manifest").read_text(encoding="utf-8")
    assert "dpiAware" in manifest
    assert "true/pm" not in manifest
    assert "PerMonitorV2" not in manifest
    cfg = (ROOT / "desktop_win" / "App.config").read_text(encoding="utf-8")
    assert "DpiAwareness" in cfg
    assert "System" in cfg
    assert "SetProcessDPIAware" in src
    assert "ApplicationManifest" in (ROOT / "desktop_win" / "GerberOcr.Desktop.csproj").read_text(encoding="utf-8")
    hide = src[src.find("void HideCross") : src.find("void InvalidateHair")]
    assert "InvalidateHair" in hide
    assert "CreateGraphics" not in hide
    assert "_rel.AutoSize = false" in src
    assert "_scale.AutoSize = false" in src
    assert "_meta.AutoSize = false" in src
    assert "DoubleBuffered = true" in src
    assert "OptimizedDoubleBuffer" in src
    resize = src[src.find("void PcbImagePanel_Resize") : src.find("void PcbImagePanel_Scroll")]
    assert "_lastClient" in resize
    assert "FitView" in resize
    assert "ViewIdle" in resize
    scroll = src[src.find("void PcbImagePanel_Scroll") : src.find("void pcbImagePanel_MouseEnter")]
    assert "_panning" in scroll
    assert "Invalidate()" not in scroll
    assert "Format24bppRgb" in src
    load = src[src.find("void LoadBitmap") :]
    assert "Format24bppRgb" in load
    assert "SetBoard" in load
    assert "ScrollWindowEx" not in src
    panfn = src[src.find("bool PanByScrollWindow") : src.find("void DrawGdiHair")]
    assert "SW_INVALIDATE" not in panfn
    assert "DrawImageUnscaled(_frame, sdx, sdy)" in panfn
    assert "_scratch" in panfn
    assert "ScrollWindowEx" not in src
    assert "OnMono" not in panfn
    assert "Format24bppRgb" in src[src.find("void EnsureFrame") : src.find("void PresentFrame")]
    assert "HorizontalScroll.Visible" in src
    assert "ShowScrollBar" in src
    assert "UseVisualStyleBackColor" in src
    assert "DarkToolStripRenderer" in src
    assert "OwnerDraw" in src
    assert "FlatStyle.Flat" in src
    assert "OnRenderButtonBackground" in src
    assert "ViewIdle" in src
    assert "PxPerMm" in src
    assert "px/mm" in src
    assert "SetAaTile" in src
    assert "LockBits" in src
    assert "CopyRgb24" in src
    assert "BlitRgb24" in src
    assert "UseFrameCache" in src
    assert "PaintAaFrame" in src
    assert "prefer + \".gbx\"" in src or "prefer + \".gbx\"" in src
    assert "GuessSampleGerber" in src
    assert "prefer" in src[src.find("string? GuessSampleGerber") : src.find("void GrabCoords")] or "_layerName.Text" in src[src.find("string? GuessSampleGerber") : src.find("void GrabCoords")]
    assert "抗锯齿跳过" in src
    assert "ScheduleAaTile" in src
    assert "Interval = 120" in src
    assert "Interval = 16" in src
    sched = src[src.find("void ScheduleAaTile") : src.find("void RequestAaTile")]
    assert "_aaFastTimer.Start()" not in sched
    assert "_aaTimer.Start()" in sched
    assert "--fast" in src
    assert "--gerber" in src
    assert "--cache=" in src
    assert "--origin=" in src
    assert "stage=aa-vector" in src
    assert "public string Output" in src
    assert "tile --serve" in src
    assert "AaTileIsVector" in src
    assert ".stage" in src
    assert "WaitForExit()" in src
    assert "PYTHONUNBUFFERED" in src
    assert "EnsureTileServer" in src
    start_py = src[src.find("void StartPython") : src.find("sealed class PyResult")]
    assert "if (_aaPending)" in start_py
    req = src[src.find("void RequestAaTile") : src.find("string FacePng")]
    assert "foreach (var gpath in gerbers)" in req
    assert "RunTile" in req
    assert "AaTileIsVector" in req
    assert "--fast" in req
    assert "--bounds=" in req
    assert "VisibleWorld" in req
    assert "AaCameraLive" in src
    assert "if (!fast && _board.AaCameraLive(dest))" in req
    assert "HasGerberPrims" in req
    assert "InvalidateVectorFrame" in req
    assert "LoadGerberGeom" in src
    assert "DrawGerberPrims" in src
    assert "FrameCameraLive" in src
    assert "--src=" not in req
    assert "ScaleFactorX <= 1.02f" not in req
    assert "SetAaTile(tmp, z, vcx, vcy)" in req
    assert "scaleStale" in req
    assert "public double Scale" in src
    assert "public double Vcx" in src
    assert "WorldToScreen" in src
    assert "ScreenToWorld" in src
    assert "KeepWorldUnderClient" in src
    assert "RestoreHair" not in src
    assert "_aaDest" not in src
    assert "_aaSx" not in src
    assert "0x0020" not in src
    assert "Color.Yellow" in src
    assert "if (_tileBusy)" in req
    assert "_tileBusy || _busy" not in req
    preview = Path(winforms_preview.__file__).read_text(encoding="utf-8")
    assert "write_aa_tile" in preview
    assert "_resize_aa" in preview
    assert "Resampling.BOX" in preview
    assert "LANCZOS" not in preview
    assert "compose_window" in preview
    tile_fn = preview[preview.find("def write_aa_tile") :]
    parse_fn = preview[preview.find("def _parse_job") : preview.find("def _emit_aa_stage")]
    assert "size=(dw, dh)" in tile_fn
    assert "dpi * 2" not in tile_fn
    assert "dw * 2" not in tile_fn
    assert "fast=bool(fast)" in tile_fn
    assert "_emit_aa_stage" in preview
    assert "png-fallback" in tile_fn
    assert "bounds_mm" in tile_fn
    assert "assemble_loaded_job" not in parse_fn
    assert "full_masks=False" in parse_fn
    assert "serve_aa_tiles" in preview
    assert 'with_suffix(".stage")' in preview or "with_suffix('.stage')" in preview
    assert "rounded_rectangle" in (ROOT / "gerber_ocr" / "render.py").read_text(encoding="utf-8")
    assert "write_job_cache" in preview
    assert "save_preview_outputs" in preview
    assert "gerview_geom_text" in preview
    assert '".geom"' in preview or "'.geom'" in preview
    assert "write_face_pngs" in preview
    assert "layer_vector_window" in preview
    assert "_tile_lit" in preview
    assert "oy1 - sy / ppm" in preview
    assert "ox0 + sx / ppm" in preview
    assert "im.height - 1 - iy1" not in tile_fn
    main_py = (ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "--gerber" in main_py
    assert 'action="append"' in main_py or "action='append'" in main_py
    assert "--serve" in main_py
    assert "--cache" in main_py
    assert "--fast" in main_py
    assert "--boxes" in main_py
    assert "--png" in main_py
    assert 'add_parser("export"' in main_py or "add_parser('export'" in main_py
    assert "cmd_export" in main_py
    assert "gerber_ocr tile" in src
    assert "gerber_ocr job" in src
    assert "delete-graphic" in src
    assert "RunCam" in src
    assert "side-view" in src
    assert "check-coords" in src
    assert "SplitContainer" in src
    assert "pcbImagePanelBack" in src
    assert "ArrayForm" in src
    assert "LoadFaceBitmaps" in src
    assert "PreviewSide" in src
    assert "CopyAndSetLib" in src
    assert "FeederForm" in src
    assert "LibEditForm" in src
    assert "copy-and-set" in src
    assert "lib-set" in src
    assert "set-visible" in src
    assert "PrepDwg" in src
    assert "*.dwg" in src
    assert "PaintLayerSubItem" in src
    assert "MesWipForm" in src
    assert "keepMarks" in src
    assert "_sub.LockCross = false" in src
    assert "_sub.CrossMoved" in src
    assert ".notes" in src
    assert "CenterOnMm" in src
    assert "SetArrayGhosts" in src
    assert "SetPanelGhosts" in src
    assert "PcbW" in src
    assert "DrawPcbFrame" in src
    assert "FinishProgramImport" in src
    assert "FilterCoordSide" in src
    assert "HitsGraphic" in src
    assert "GraphicLayer" in src
    assert "marquee-miss" in src
    assert "UndoDeletedPads" in src
    assert "LiveChanged" in src
    assert "InsertAtCross" in src
    assert "--lib-row" in main_py
    assert "--lib-root" in main_py
    assert "--visible" in main_py
    assert "--axis" in main_py
    assert "ZoomToMm" in src
    assert "PulseFind" in src
    assert "layer-offset" in src
    assert "rotate-align" in src
    assert "teach-check" in src
    assert 'ClickTool = "rot"' in src
    assert 'ClickTool = "map"' in src
    assert "two-point" in src
    assert "OnLayerDoubleClick" in src
    assert "OnLayerRightClick" in src
    assert "GuessArray" in src
    assert "new ArrayForm(Gv.Method1" in src
    assert "CompForm" in src
    assert "AfterLabelEdit" in src
    assert "merge-cad-bom" in src
    assert "ApplyClicked" in src
    assert "NextRefdes" in src
    assert "OpenArrayPanel" in src
    assert "--cad" in main_py
    assert "F9AlignJob" in src
    assert "ExportYamaha" in src
    assert "ImportCoordCheck" in src
    assert "f9-done:" in src
    assert "yamaha-export" in (ROOT / "gerber_ocr" / "job_cli.py").read_text(encoding="utf-8")
    assert "yamaha-export" in src
    assert "apply-lib" in src
    assert "mes-job" in src
    assert "DeleteUnderCross" in src
    assert "TileForm" in src
    assert "ApplyRow" in src
    assert "ExtractPadCenters" in src
    assert "extract-centers" in src
    assert "feeder-setup" in src
    assert "ysup-export" in src
    assert "JobDbForm" in src
    assert "extract-isolated" in src
    assert "extract-same-material" in src
    assert "extract-fiducials" in src
    assert "juki-export" in src
    assert "panasonic-export" in src
    assert "ipc356-import" in src
    assert "ImportNetlist" in src
    assert "ipc2581-import" in src
    assert "odb-import" in src
    assert "ImportIpc2581" in src
    assert "ExportKitting" in src
    assert "kitting-check" in src
    assert "pnp-import" in src
    assert "gencad-import" in src
    assert "ImportPnp" in src
    assert "ImportGencad" in src
    assert "idf-import" in src
    assert "ImportIdf" in src
    assert "SameSide" in src
    assert "dsn-import" in src
    assert "ImportDsn" in src
    assert "stock-import" in src
    assert "odb-pads" in src
    assert "ipc2581-layers" in src
    assert "ImportStock" in src
    assert "ExtractOdbPads" in src
    assert "ExportShortage" in src
    assert "ApplyIpc2581Layers" in src
    assert "pads-import" in src
    assert "gbrjob-apply" in src
    assert "ipc2581-pads" in src
    assert "mycronic-export" in src
    assert "samsung-export" in src
    assert "ImportPadsAscii" in src
    assert "ApplyGbrjob" in src
    assert "ExtractIpc2581Pads" in src
    assert "ExportMycronic" in src
    assert "ExportSamsung" in src
    assert "eagle-import" in src
    assert "orcad-import" in src
    assert "siplace-export" in src
    assert "ImportEagleMnt" in src
    assert "ImportOrcadMax" in src
    assert "ExportSiplace" in src
    assert "assembleon-export" in src
    assert "universal-export" in src
    assert "ExportAssembleon" in src
    assert "ExportUniversal" in src
    assert "mes-import" in src
    assert "ImportMesTicket" in src
    assert "cadence-import" in src
    assert "ImportCadenceReport" in src
    assert "ipc2581-panel" in src
    assert "odb-panel" in src
    assert "aoi-export" in src
    assert "ApplyIpc2581Panel" in src
    assert "ApplyOdbPanel" in src
    assert "ExportAoi" in src
    assert "assign-nozzle" in src
    assert "nozzle-setup" in src
    assert "kicad-import" in src
    assert "zuken-import" in src
    assert "spi-export" in src
    assert "ExportNozzleSetup" in src
    assert "AssignNozzles" in src
    assert "ImportKicadPos" in src
    assert "ImportZukenFte" in src
    assert "ExportSpi" in src
    assert "fiducial-export" in src
    assert "badmark-export" in src
    assert "ExportFiducials" in src
    assert "ExportBadmarksCsv" in src
    assert "skip-import" in src
    assert "assign-head" in src
    assert "ImportSkipList" in src
    assert "AssignHeads" in src
    assert "altium-import" in src
    assert "easyeda-import" in src
    assert "expedition-import" in src
    assert "proteus-import" in src
    assert "changeover" in src
    assert "assign-height" in src
    assert "assign-feeder" in src
    assert "europlacer-export" in src
    assert "ImportAltiumPnp" in src
    assert "ImportEasyeda" in src
    assert "ImportExpedition" in src
    assert "ImportProteus" in src
    assert "ExportChangeover" in src
    assert "AssignHeights" in src
    assert "AssignFeeders" in src
    assert "ExportEuroplacer" in src
    assert "diptrace-import" in src
    assert "pcad-import" in src
    assert "optimize-path" in src
    assert "ipulse-export" in src
    assert "essemtec-export" in src
    assert "neoden-export" in src
    assert "ImportDiptrace" in src
    assert "ImportPcad" in src
    assert "OptimizePath" in src
    assert "ExportIpulse" in src
    assert "ExportEssemtec" in src
    assert "ExportNeoden" in src
    assert "target-import" in src
    assert "pulsonix-import" in src
    assert "hyperlynx-import" in src
    assert "autotronik-export" in src
    assert "quad-export" in src
    assert "assign-station" in src
    assert "fiducial-origin" in src
    assert "polar-from-pads" in src
    assert "ImportTarget" in src
    assert "ImportPulsonix" in src
    assert "ImportHyperlynx" in src
    assert "ExportAutotronik" in src
    assert "ExportQuad" in src
    assert "AssignStations" in src
    assert "FiducialOrigin" in src
    assert "PolarFromPads" in src
    assert "assign-slot" in src
    assert "apply-polarity" in src
    assert "boardstation-import" in src
    assert "charmhigh-export" in src
    assert "mirae-export" in src
    assert "AssignSlots" in src
    assert "ApplyPolarity" in src
    assert "ImportBoardstation" in src
    assert "ExportCharmhigh" in src
    assert "ExportMirae" in src
    assert "lpkf-export" in src
    assert "ExportLpkf" in src
    assert "designspark-import" in src
    assert "geda-import" in src
    assert "openpnp-export" in src
    assert "ImportDesignspark" in src
    assert "ImportGeda" in src
    assert "ExportOpenpnp" in src
    assert "librepcb-import" in src
    assert "mentor-import" in src
    assert "novastar-export" in src
    assert "liteplacer-export" in src
    assert "ImportLibrepcb" in src
    assert "ImportMentorNeu" in src
    assert "ExportNovastar" in src
    assert "ExportLiteplacer" in src
    assert "idx-import" in src
    assert "manncorp-export" in src
    assert "ImportIdx" in src
    assert "ExportManncorp" in src
    assert "eton-export" in src
    assert "qihe-export" in src
    assert "ExportEton" in src
    assert "ExportQihe" in src
    assert "idf-outline" in src
    assert "aperture-list" in src
    assert "ImportIdfOutline" in src
    assert "ExportApertures" in src
    assert "easyeda-pads" in src
    assert "kicad-pads" in src
    assert "honde-export" in src
    assert "ExtractEasyedaPads" in src
    assert "ExtractKicadPads" in src
    assert "ExportHonde" in src
    assert "eagle-pads" in src
    assert "diptrace-pads" in src
    assert "tm220-export" in src
    assert "ExtractEaglePads" in src
    assert "ExtractDiptracePads" in src
    assert "ExportTm220" in src
    assert "ImportPanasonicCrb" in src
    assert "ImportYamahaYgx" in src
    assert "ImportSamsungOpt" in src
    assert "crb-import" in src
    assert "ygx-import" in src
    assert "opt-import" in src
    assert "item(file, Gv.ImportOrcad" not in src
    assert "item(job, Gv.Grab" not in src
    assert "item(job, Gv.Recognize" not in src
    assert "void SilkOcr()" in src
    assert "ocr: false, after: runPadRecog" in src
    assert "gencad-pads" in src
    assert "ExtractGencadPads" in src
    assert "pads-pads" in src
    assert "dsn-pads" in src
    assert "geda-pads" in src
    assert "ExtractPadsPads" in src
    assert "ExtractDsnPads" in src
    assert "ExtractGedaPads" in src
    assert "*.xml;*.dip" in src
    assert "*.kicad_pcb" in src
    assert "*.brd" in src
    assert "SameSlot" in src
    assert "SamePolar" in src
    assert "SelectCrossMm" in (ROOT / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
    assert "SkipSelected" in src
    assert "LayerScale" in src
    assert "_board.ProductionLine" in src
    assert "Q(_line" not in src
    assert "AllGraphicBoxes" in src
    assert "MesWipForm" in src
    assert r"\u95f4\u8dddX" in src
    assert "GraphicPads" in src
    assert "请先抓取坐标或识别" in src
    assert "--plc=" in src
    assert "--side=" in src
    assert "WritePartsPlc" in src
    assert "ExportSideForm" in src
    assert "PickExportFolder" in src
    run_export = src[src.find("void RunExport") : src.find("string ExportStem")]
    assert "gerber_ocr export" in run_export
    assert "gerber_ocr run" not in run_export
    assert "请先抓取坐标或识别" in run_export
    assert "DrawMarqueeGdi" in onpaint
    assert "PcbImagePanel_MouseWheel" in src
    assert "PcbImagePanel_Scroll" in src
    assert "Capture = true" in src[src.find("void PcbImagePanel_MouseDown") : src.find("void PcbImagePanel_MouseUp")]
    assert "Capture = false" in src[src.find("void PcbImagePanel_MouseUp") : src.find("void PcbImagePanel_MouseMove")]
    assert "ScaleFactorX" in src
    assert "AutoScroll" in src
    assert "BackgroundWorker" in src
    assert "scaleToolStripStatusLabel" in src
    assert "LayerNameToolStripStatusLabel" in src
    assert "数据准备中" in src
    assert "Gerber 位号识别" in src
    assert "相对坐标" in src
    assert "移动量" in src
    assert "进板方式" in src
    assert "cad与bom" not in src
    assert "by_QQ" not in src
    assert "tkinter" not in src.lower()
    assert "tk.Canvas" not in src
    assert "place(height" not in src
    assert "CleanPath" in src
    assert "Trim('\"')" in src or 'Trim(\'"\')' in src
    assert r"\u706f\u677f.gbx" in src
    assert "自动加载跳过" in src


def test_winforms_host_title_and_launch_hook():
    assert winforms_host.APP_TITLE == "Gerber 位号识别"
    assert winforms_host.EXE_NAME == "GerberOcr.Desktop.exe"
    host = Path(winforms_host.__file__).read_text(encoding="utf-8")
    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "cad与bom" not in host
    assert "by_QQ" not in host
    assert "launch_winforms" in desk
    assert "CadApp(" not in desk
    assert "class CadApp" not in desk
    assert "tkinter" not in desk
    assert "--root" in host
    assert "net472" in host
    assert "GerberOcr.Desktop.exe" in desk
    assert "缺少 GerberOcr.Desktop.exe" in desk
    assert "winforms_argv" in host
    assert "shutil.which" in host
    assert "mono" in host
    assert "GERBER_OCR_TK" not in host
    assert 'GERBER_OCR_WINFORMS")' not in host
    cs = "\n".join(q.read_text(encoding="utf-8") for q in (ROOT / "desktop_win").glob("*.cs"))
    assert "HomeForm" in cs
    assert "--home" in cs


def test_autoload_cleans_cmd_escaped_quote_samples_path():
    """GerberOCR.bat used --samples "%~dp0" which Windows parses as C:\\dir\"."""
    dirty = r'C:\Users\tianc\Downloads\GerberOCR-windows\GerberOCR-windows"'
    assert '"' in dirty
    cleaned = dirty.strip().strip('"')
    assert cleaned == r'C:\Users\tianc\Downloads\GerberOCR-windows\GerberOCR-windows'
    assert '"' not in cleaned
    cs = (ROOT / "desktop_win" / "Program.cs").read_text(encoding="utf-8")
    assert "static string? CleanPath" in cs
    pack = (ROOT / "pack" / "build_windows_portable.py").read_text(encoding="utf-8")
    assert '--samples \\"%~dp0.\\"' in pack or '--samples "%~dp0."' in pack
    form = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    assert "Args.CleanPath(_args.Samples)" in form
    assert "自动加载跳过" in form


def test_winforms_argv_uses_mono_off_windows(monkeypatch):
    import sys

    cmd = winforms_host.winforms_argv(ROOT)
    exe = winforms_host.find_desktop_exe()
    if exe is None:
        assert cmd is None
        return
    if sys.platform == "win32":
        assert cmd[0] == str(exe)
    else:
        assert cmd is not None
        assert "mono" in cmd[0]
        assert cmd[1] == str(exe)


def test_home_open_drawings_prefers_winforms(monkeypatch):
    src = (ROOT / "desktop_win" / "Program.cs").read_text(encoding="utf-8")
    assert "HomeForm" in src
    assert "--home" in src
    assert "MainForm" in src
    host = Path(winforms_host.__file__).read_text(encoding="utf-8")
    assert "home" in host


def test_winforms_preview_writes_bitmap(tmp_path):
    gbx = tmp_path / "mini.gbx"
    gbx.write_text(
        "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nX10000Y10000D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = winforms_preview.write_preview(gbx, png)
    assert png.is_file() and png.stat().st_size > 100
    assert png.with_suffix(".meta").is_file()
    assert png.with_suffix(".layers").is_file()
    assert png.with_suffix(".plc").is_file()
    assert meta["layer_name"] == "mini"
    assert "ppm" in meta
    names = [row["name"] for row in meta["layers"]]
    assert COORD_NAME == "坐标层"
    assert COORD_NAME in names
    layers_txt = png.with_suffix(".layers").read_text(encoding="utf-8")
    assert COORD_NAME in layers_txt
    pads_txt = png.with_suffix(".pads").read_text(encoding="utf-8")
    assert pads_txt.splitlines()[0].startswith("x\ty\tw\th\tlayer")
    assert "\tpts" in pads_txt.splitlines()[0]
    assert pads_txt.splitlines()[0].endswith("\tkind") or "\tkind" in pads_txt.splitlines()[0]
    assert "DrawPolygon" in _cs()
    assert "DrawPolarDot" in _cs()
    plc = png.with_suffix(".plc").read_text(encoding="utf-8")
    assert plc.splitlines()[0].startswith("refdes")
    assert meta["placements"] == 0
    extracted = winforms_preview.write_preview(gbx, tmp_path / "extracted.png", extract=True)
    assert extracted["placements"] >= 1


def test_winforms_aa_tile_lanczos(tmp_path):
    from PIL import Image

    src = Image.new("RGB", (64, 64), (0, 0, 0))
    src.paste((220, 80, 40), (8, 8, 24, 24))
    png = tmp_path / "src.png"
    src.save(png)
    out = tmp_path / "tile.png"
    winforms_preview.write_aa_tile(png, out, (0, 0, 64, 64), (256, 64))
    tile = Image.open(out)
    assert tile.size == (256, 64)
    pix = tile.load()
    # Coverage/bilinear of a hard edge must produce intermediate samples (not only 0/220).
    reds = {pix[x, 16][0] for x in range(tile.size[0])}
    assert min(reds) < 20
    assert max(reds) > 180
    assert any(20 < r < 180 for r in reds)


def test_aa_tile_small_circle_not_flower(tmp_path):
    import numpy as np
    from PIL import Image

    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.render import mm_to_px, rasterize_layers
    from gerber_ocr.view_layers import ViewLayer, compose_view

    g = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.5*%\nD10*\nX0Y0D03*\nM02*\n",
        path="tiny.gbx",
    )
    img, origin, ppm = rasterize_layers([g], dpi=180, pad_mm=1.0)
    mask = np.array(img) > 20
    layer = ViewLayer(
        "tiny.gbx",
        "tiny.gbx",
        "gerber",
        (210, 32, 120),
        parsed=g,
        mask=mask,
        view_kind="paste",
    )
    png = tmp_path / "board.png"
    compose_view([layer]).save(png)
    winforms_preview.write_job_cache(png.with_suffix(".job.pkl"), [layer], origin, ppm)
    px, py = mm_to_px(0.0, 0.0, origin, ppm, img.size[1])
    cx, cy = int(round(px)), int(round(py))
    rad = 6
    src = (float(cx - rad), float(cy - rad), float(rad * 2), float(rad * 2))
    dest = (200, 200)
    vector = tmp_path / "vector.png"
    lanczos = tmp_path / "lanczos.png"
    winforms_preview.write_aa_tile(png, lanczos, src, dest)
    winforms_preview.write_aa_tile(
        png,
        vector,
        src,
        dest,
        origin=origin,
        ppm=ppm,
        cache=png.with_suffix(".job.pkl"),
    )

    def edge_cv(path, thresh=80):
        tile = np.array(Image.open(path).convert("RGB"))
        m = tile[:, :, 0] > thresh
        ys, xs = np.where(m)
        cx, cy = float(xs.mean()), float(ys.mean())
        interior = (
            np.roll(m, 1, 0)
            & np.roll(m, -1, 0)
            & np.roll(m, 1, 1)
            & np.roll(m, -1, 1)
        )
        ey, ex = np.where(m & ~interior)
        r = np.hypot(ex - cx, ey - cy)
        return float(r.std() / (r.mean() + 1e-9)), int(m.sum())

    vec_cv, vec_n = edge_cv(vector)
    lz_cv, _lz_n = edge_cv(lanczos)
    assert vec_n > 400
    assert vec_cv < 0.08
    assert vec_cv < lz_cv


def test_winforms_aa_tile_vector_window(tmp_path):
    from PIL import Image

    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = winforms_preview.write_preview(gbx, png)
    assert png.with_suffix(".job.pkl").is_file()
    img = Image.open(png)
    pix = img.load()
    hits = [
        (x, y)
        for y in range(img.height)
        for x in range(img.width)
        if pix[x, y][0] > 40
    ]
    assert hits
    xs = [p[0] for p in hits]
    ys = [p[1] for p in hits]
    pad = 2
    x0 = max(0, min(xs) - pad)
    y0 = max(0, min(ys) - pad)
    x1 = min(img.width, max(xs) + pad + 1)
    y1 = min(img.height, max(ys) + pad + 1)
    src = (float(x0), float(y0), float(x1 - x0), float(y1 - y0))
    dest = (160, 160)
    lanczos = tmp_path / "lanczos.png"
    vector = tmp_path / "vector.png"
    winforms_preview.write_aa_tile(png, lanczos, src, dest)
    winforms_preview.write_aa_tile(
        png,
        vector,
        src,
        dest,
        gerber=gbx,
        origin=meta["origin"],
        ppm=meta["ppm"],
        cache=png.with_suffix(".job.pkl"),
    )
    def edge_shape(path, thresh=40):
        tile = Image.open(path)
        xs = []
        reds = set()
        for y in range(tile.size[1]):
            xhit = None
            for x in range(tile.size[0]):
                v = tile.getpixel((x, y))[0]
                reds.add(v)
                if xhit is None and v > thresh:
                    xhit = x
            if xhit is not None:
                xs.append(xhit)
        best = cur = 1
        for i in range(1, len(xs)):
            if xs[i] == xs[i - 1]:
                cur += 1
                best = max(best, cur)
            else:
                cur = 1
        return best, len(set(xs)), reds, tile

    lz_stair, lz_unique, lz_reds, _lz = edge_shape(lanczos)
    vec_stair, vec_unique, vec_reds, vec_img = edge_shape(vector)
    assert vec_img.size == dest
    # smt-mes 1:1 PIL fill is binary; roundness is screen-resolution geometry, not coverage gray.
    assert max(vec_img.getpixel((dest[0] // 2, dest[1] // 2))) > 40
    assert vec_img.getpixel((2, 2))[0] < 20
    # PNG upsample of a ~15px flash stays chunky; 1:1 vector idle redraw is round.
    assert vec_stair < lz_stair
    assert vec_unique > lz_unique
    assert vec_unique >= 40


def test_aa_tile_cache_ignores_wrong_cli_origin(tmp_path):
    """WinForms always sends --origin/--ppm. A stale default must not PNG-upsample."""
    import numpy as np
    from PIL import Image

    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = winforms_preview.write_preview(gbx, png)
    img = Image.open(png)
    pix = img.load()
    hits = [
        (x, y)
        for y in range(img.height)
        for x in range(img.width)
        if pix[x, y][0] > 40
    ]
    xs = [p[0] for p in hits]
    ys = [p[1] for p in hits]
    src = (float(min(xs)), float(min(ys)), float(max(xs) - min(xs) + 1), float(max(ys) - min(ys) + 1))
    dest = (120, 120)
    png_only = tmp_path / "png.png"
    truth = tmp_path / "truth.png"
    bad = tmp_path / "bad-origin.png"
    cs_default = tmp_path / "cs-default.png"
    assert winforms_preview.write_aa_tile(png, png_only, src, dest) == "png"
    assert (
        winforms_preview.write_aa_tile(
            png,
            truth,
            src,
            dest,
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
    assert truth.with_suffix(".stage").read_text(encoding="utf-8").strip() == "stage=aa-vector"
    bad_origin = [v + 5000.0 for v in meta["origin"]]
    assert (
        winforms_preview.write_aa_tile(
            png,
            bad,
            src,
            dest,
            gerber=gbx,
            origin=bad_origin,
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
    assert (
        winforms_preview.write_aa_tile(
            png,
            cs_default,
            src,
            dest,
            gerber=gbx,
            origin=[0.0, 0.0, 1.0, 1.0],
            ppm=7.086614173228346,
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
    a_png = np.array(Image.open(png_only).convert("RGB"), dtype=np.int16)
    a_truth = np.array(Image.open(truth).convert("RGB"), dtype=np.int16)
    a_bad = np.array(Image.open(bad).convert("RGB"), dtype=np.int16)
    a_cs = np.array(Image.open(cs_default).convert("RGB"), dtype=np.int16)
    assert float(np.abs(a_truth - a_png).mean()) > 8.0
    assert float(np.abs(a_bad - a_truth).mean()) < 1.0
    assert float(np.abs(a_cs - a_truth).mean()) < 1.0
    tile = Image.open(bad)
    assert tile.size == dest
    reds = {max(tile.getpixel((x, dest[1] // 2))) for x in range(tile.size[0])}
    assert max(reds) > 40


def test_tile_cli_accepts_negative_origin(tmp_path):
    import subprocess
    import sys

    from PIL import Image

    png = tmp_path / "s.png"
    Image.new("RGB", (16, 16), (10, 20, 30)).save(png)
    out = tmp_path / "t.png"
    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "gerber_ocr",
            "tile",
            "--image={0}".format(png),
            "-o={0}".format(out),
            "--src=0,0,16,16",
            "--size=32,32",
            "--origin=-1.5,-2,3,4",
            "--ppm=7.08",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert rc.returncode == 0, rc.stderr + rc.stdout
    assert out.is_file() and out.stat().st_size > 50
    assert "stage=aa-png-fallback" in (rc.stdout or "")
    assert (out.with_suffix(".stage")).read_text(encoding="utf-8").strip() == "stage=aa-png-fallback"


def test_tile_serve_reuses_process_and_writes_vector(tmp_path):
    import subprocess
    import sys

    from PIL import Image

    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = winforms_preview.write_preview(gbx, png)
    img = Image.open(png)
    pix = img.load()
    hits = [
        (x, y)
        for y in range(img.height)
        for x in range(img.width)
        if pix[x, y][0] > 40
    ]
    xs = [p[0] for p in hits]
    ys = [p[1] for p in hits]
    src = "{0},{1},{2},{3}".format(
        float(min(xs)), float(min(ys)), float(max(xs) - min(xs) + 1), float(max(ys) - min(ys) + 1)
    )
    out1 = tmp_path / "t1.png"
    out2 = tmp_path / "t2.png"
    cache = png.with_suffix(".job.pkl")
    origin = ",".join(str(v) for v in meta["origin"])
    proc = subprocess.Popen(
        [sys.executable, "-u", "-m", "gerber_ocr", "tile", "--serve"],
        cwd=str(ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**__import__("os").environ, "PYTHONUNBUFFERED": "1", "PYTHONPATH": str(ROOT)},
    )
    try:
        def ask(outp):
            line = (
                "--image={0} -o={1} --src={2} --size=120,120 --origin={3} --ppm={4} --cache={5}\n".format(
                    png, outp, src, origin, meta["ppm"], cache
                )
            )
            proc.stdin.write(line)
            proc.stdin.flush()
            got = proc.stdout.readline()
            return got

        first = ask(out1)
        second = ask(out2)
        proc.stdin.write("quit\n")
        proc.stdin.flush()
        proc.wait(timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert "stage=aa-vector" in first
    assert "stage=aa-vector" in second
    assert out1.is_file() and out2.is_file()
    assert out1.with_suffix(".stage").read_text(encoding="utf-8").strip() == "stage=aa-vector"
    a = Image.open(out1)
    b = Image.open(out2)
    assert a.size == (120, 120) and b.size == (120, 120)
    assert max(a.getpixel((60, 60))) > 40


def test_winforms_preview_111_and_lamp(tmp_path):
    lv = ROOT / "111"
    lamp = ROOT / "灯板.gbx"
    if not lv.is_dir():
        return
    png = tmp_path / "111.png"
    meta = winforms_preview.write_preview(lv, png)
    assert png.is_file() and png.stat().st_size > 1000
    assert meta["layer_name"] == "111"
    names = [row["name"] for row in meta["layers"]]
    assert COORD_NAME in names
    assert any("gtl" in n.lower() for n in names)
    assert meta["placements"] == 0
    png_ex = tmp_path / "111-extract.png"
    meta_ex = winforms_preview.write_preview(lv, png_ex, extract=True)
    assert meta_ex["placements"] >= 300
    plc = png_ex.with_suffix(".plc").read_text(encoding="utf-8")
    assert len(plc.splitlines()) >= 300
    if lamp.is_file():
        png2 = tmp_path / "lamp.png"
        meta2 = winforms_preview.write_preview(lamp, png2, extract=True)
        assert png2.is_file() and png2.stat().st_size > 1000
        assert meta2["placements"] >= 100


def _hits_marquee_aabb(x, y, w, h, mm_left, mm_top, mm_right, mm_bottom):
    """Mirror BoardPanel.HitsMarquee closed-interval AABB."""
    w = max(w, 0.4)
    h = max(h, 0.4)
    left = x - w * 0.5
    right = x + w * 0.5
    bottom = y - h * 0.5
    top = y + h * 0.5
    return left <= mm_right and right >= mm_left and bottom <= mm_bottom and top >= mm_top


def test_marquee_aabb_hits_body_not_just_center():
    # 2x2mm part at (10,10). Center-only Contains would miss a box that only
    # overlaps the body; closed AABB must count the shared edge at x=11.
    assert _hits_marquee_aabb(10, 10, 2, 2, 11, 9, 14, 12)
    assert not _hits_marquee_aabb(10, 10, 2, 2, 11.05, 9, 14, 12)
    # Tiny part still has 0.4mm body, so a nearby box can clip it.
    assert _hits_marquee_aabb(10, 10, 0, 0, 10.15, 9.9, 12, 11)
    assert not _hits_marquee_aabb(10, 10, 0, 0, 10.21, 9.9, 12, 11)


def _hits_graphic_center(x, y, mm_left, mm_top, mm_right, mm_bottom):
    """Mirror BoardPanel.HitsGraphic: pad center inside closed marquee."""
    return mm_left <= x <= mm_right and mm_top <= y <= mm_bottom


def test_graphic_marquee_hits_center_not_outline():
    # 2x2mm pad at (10,10). A box that only clips the right edge must miss.
    assert not _hits_graphic_center(10, 10, 11, 9, 14, 12)
    assert _hits_graphic_center(10, 10, 9.5, 9.5, 10.5, 10.5)


def test_export_cli_from_preview_plc(tmp_path):
    import json
    import subprocess
    import sys

    from gerber_ocr.export import load_plc

    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    winforms_preview.write_preview(gbx, png, extract=True)
    plc = png.with_suffix(".plc")
    assert plc.is_file()
    rows = load_plc(plc)
    assert rows
    # Edited placement must survive export (not a full pipeline re-run).
    raw = plc.read_text(encoding="utf-8")
    lines = raw.splitlines()
    cols = lines[1].split("\t")
    cols[0] = "R99"
    lines[1] = "\t".join(cols)
    plc.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "exp"
    rc = subprocess.run(
        [
            sys.executable,
            "-m",
            "gerber_ocr",
            "export",
            "--plc={0}".format(plc),
            "--out={0}".format(out),
            "--stem=pad_T",
            "--side=T",
            "--cache={0}".format(png.with_suffix(".job.pkl")),
            "--gerber={0}".format(gbx),
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert rc.returncode == 0, rc.stderr + rc.stdout
    written = json.loads(rc.stdout)
    csv_path = Path(written["csv"])
    assert csv_path.is_file()
    csv_text = csv_path.read_text(encoding="utf-8-sig")
    assert "R99" in csv_text
    assert (out / "pad_T.csv").is_file()
    assert (out / "pad_T.xlsx").is_file()
    from openpyxl import load_workbook
    from gerber_ocr.export import MES_XLSX_SHEETS

    wb = load_workbook(out / "pad_T.xlsx")
    assert tuple(wb.sheetnames[:4]) == MES_XLSX_SHEETS
    place = wb[MES_XLSX_SHEETS[0]]
    headers = [c.value for c in next(place.iter_rows(min_row=1, max_row=1))]
    assert headers[:7] == ["位号", "X坐标", "Y坐标", "旋转", "面", "元件名", "元件描述"]
    assert place.cell(2, 1).value == "R99"
    pdf = out / "pad_T_位号图.pdf"
    assert pdf.is_file() and pdf.stat().st_size > 100
    assert "pdf" in written

    out2 = tmp_path / "pdfonly"
    rc2 = subprocess.run(
        [
            sys.executable,
            "-m",
            "gerber_ocr",
            "export",
            "--plc={0}".format(plc),
            "--out={0}".format(out2),
            "--stem=pad_T",
            "--side=T",
            "--cache={0}".format(png.with_suffix(".job.pkl")),
            "--pdf-only",
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    assert rc2.returncode == 0, rc2.stderr + rc2.stdout
    assert not (out2 / "pad_T.csv").exists()
    assert (out2 / "pad_T_位号图.pdf").is_file()
