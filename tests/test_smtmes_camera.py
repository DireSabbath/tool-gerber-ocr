"""Lock SMT-MES mm camera + YuHua mouse names after the draw/mouse rebuild."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from gerber_ocr.winforms_preview import write_aa_tile, write_preview

ROOT = Path(__file__).resolve().parents[1]
BOARD = (ROOT / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
MAIN = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
PREVIEW = (ROOT / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
MAIN_PY = (ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")


def _w2s(x, y, w, h, scale, vcx, vcy):
    sx = w / 2.0 + (x - vcx) * scale
    sy = h / 2.0 - (y - vcy) * scale
    return sx, sy


def _s2w(sx, sy, w, h, scale, vcx, vcy):
    x = vcx + (sx - w / 2.0) / scale
    y = vcy + (h / 2.0 - sy) / scale
    return x, y


def test_cs_camera_is_smtmes_scale_vcx_vcy():
    assert "public double Scale = 4.0;" in BOARD
    assert "public double Vcx;" in BOARD
    assert "public double Vcy;" in BOARD
    assert "PxPerMm => Scale" in BOARD
    w2s = BOARD[BOARD.find("public void WorldToScreen") : BOARD.find("public void ScreenToWorld")]
    assert "w / 2.0 + (x - Vcx) * sc" in w2s
    assert "h / 2.0 - (y - Vcy) * sc" in w2s
    s2w = BOARD[BOARD.find("public void ScreenToWorld") : BOARD.find("int ViewDx()")]
    assert "Vcx + (sx - w / 2.0) / sc" in s2w
    assert "Vcy + (h / 2.0 - sy) / sc" in s2w
    vis = BOARD[BOARD.find("public bool VisibleWorld") : BOARD.find("public bool VisibleBoard")]
    assert "ScreenToWorld(0, 0" in vis
    assert "dest = new Size(cw, ch)" in vis
    wheel = BOARD[BOARD.find("void PcbImagePanel_MouseWheel") : BOARD.find("void PcbImagePanel_Resize")]
    assert "Math.Pow(1.1" in wheel
    assert "KeepWorldUnderClient" in wheel
    assert "Math.Min(600.0, Math.Max(0.02" in wheel
    assert wheel.find("CaptureFrameCamera") < wheel.find("Scale = Math.Min")
    pan = BOARD[BOARD.find("void PcbImagePanel_MouseMove") : BOARD.find("void pcbImagePanel_MouseLeave")]
    pan_move = pan[pan.find("if (_panning)") : pan.find("if (_marquee)")]
    assert "ViewIdle" in pan_move
    assert "_panVcx - (e.X - _panMouse.X) / sc" in pan_move
    assert "_panVcy + (e.Y - _panMouse.Y) / sc" in pan_move
    assert "PanByScrollWindow" in pan_move
    assert "FrameZoomFollow" in pan_move
    assert "Invalidate" in pan_move
    assert "PaintBoard" not in pan_move
    assert "ScrollWindowEx" not in BOARD
    assert "XorHair" not in BOARD
    assert "PatBlt" not in BOARD
    assert "RestoreHair" not in BOARD
    assert "_aaDest" not in BOARD
    assert "Bitmap? _scratch" in BOARD
    show = BOARD[BOARD.find("void ShowCrossAt") : BOARD.find("void HideCross")]
    assert "InvalidateHair" in show
    assert "CreateGraphics" not in show
    onpaint = BOARD[BOARD.find("void OnPaint(PaintEventArgs") : BOARD.find("void PcbImagePanel_Paint")]
    assert "DrawMarqueeGdi" in onpaint
    assert "DrawGdiHair" in onpaint
    mq = BOARD[BOARD.find("void DrawMarqueeGdi") : BOARD.find("void SelectAtClient")]
    assert "Color.Yellow" in mq
    assert "DashStyle.Dash" in mq
    vis_png = BOARD[BOARD.find("void DrawBoardVis") : BOARD.find("void OverlayAa")]
    assert "_aa != null" in vis_png
    assert "Scale / Math.Max(Ppm" in vis_png
    overlay = BOARD[BOARD.find("void OverlayAa") : BOARD.find("void PaintAaFrame")]
    assert "DrawImageUnscaled(_aa, ax, ay)" in overlay
    assert "_aaVcx" in overlay
    req = MAIN[MAIN.find("void RequestAaTile") : MAIN.find("string FacePng")]
    assert "--bounds=" in req
    assert "VisibleWorld" in req
    assert "--src=" not in req
    assert "Math.Abs(_board.Scale - z)" in req
    assert "Math.Abs(_board.Vcx - vcx)" in req
    assert "SetAaTile(tmp, z, vcx, vcy)" in req
    assert "scaleStale" in req
    assert "panStale" in req
    assert 'add_argument("--bounds"' in MAIN_PY
    tile = PREVIEW[PREVIEW.find("def write_aa_tile") :]
    assert "bounds_mm" in tile


def test_smtmes_w2s_s2w_roundtrip_and_wheel_anchor():
    w, h, scale, vcx, vcy = 800.0, 600.0, 4.0, 12.5, -3.0
    x, y = 20.0, 8.0
    sx, sy = _w2s(x, y, w, h, scale, vcx, vcy)
    rx, ry = _s2w(sx, sy, w, h, scale, vcx, vcy)
    assert abs(rx - x) < 1e-9
    assert abs(ry - y) < 1e-9
    # Cursor at client (100, 80) stays on the same world point after 1.1× zoom.
    cx, cy = 100.0, 80.0
    wx, wy = _s2w(cx, cy, w, h, scale, vcx, vcy)
    scale2 = scale * 1.1
    vcx2 = wx - (cx - w / 2.0) / scale2
    vcy2 = wy + (cy - h / 2.0) / scale2
    wx2, wy2 = _s2w(cx, cy, w, h, scale2, vcx2, vcy2)
    assert abs(wx2 - wx) < 1e-9
    assert abs(wy2 - wy) < 1e-9
    keep = BOARD[BOARD.find("void KeepWorldUnderClient") : BOARD.find("void OnPaintBackground")]
    assert "Vcx = x - (client.X - w / 2.0) / sc" in keep
    assert "Vcy = y + (client.Y - h / 2.0) / sc" in keep


def test_bounds_mm_tile_matches_client_size(tmp_path):
    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    out = tmp_path / "tile.png"
    dest = (160, 120)
    bounds = (-4.0, -3.0, 4.0, 3.0)
    assert (
        write_aa_tile(
            png,
            out,
            (0.0, 0.0, 1.0, 1.0),
            dest,
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
            bounds_mm=bounds,
        )
        == "vector"
    )
    tile = Image.open(out)
    assert tile.size == dest
    assert np.array(tile.convert("RGB")).max() > 40
    assert (out.with_suffix(".stage")).read_text(encoding="utf-8").strip() == "stage=aa-vector"


def test_bounds_mm_zoom_is_not_png_upsample(tmp_path):
    gbx = tmp_path / "arc.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.800*%\nG75*\nD10*\n"
        "X4000000Y0D02*\nG02*\nX4000000Y0I-4000000J0D01*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    board = Image.open(png).convert("RGB")
    dest = (320, 240)
    ox0, oy0, ox1, oy1 = (float(v) for v in meta["origin"][:4])
    bounds = (ox0, oy0, ox1, oy1)
    vector = tmp_path / "tile.png"
    assert (
        write_aa_tile(
            png,
            vector,
            (0.0, 0.0, 1.0, 1.0),
            dest,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
            bounds_mm=bounds,
        )
        == "vector"
    )
    vec = np.array(Image.open(vector).convert("RGB"))
    nn = np.array(board.resize(dest, Image.Resampling.NEAREST).convert("RGB"))
    assert vec.max() > 40
    assert float(np.abs(vec.astype(np.int16) - nn.astype(np.int16)).mean()) > 4.0


def test_yuhua_pan_offset_matches_smtmes_camera():
    """Mouse dx,dy must move the last 1:1 tile by the same pixels as Vcx/Vcy."""
    scale = 4.0
    vcx, vcy = 10.0, -2.0
    sdx, sdy = 40, -25
    vcx2 = vcx - sdx / scale
    vcy2 = vcy + sdy / scale
    ax = int(round((vcx - vcx2) * scale))
    ay = int(round((vcy2 - vcy) * scale))
    assert ax == sdx
    assert ay == sdy
    off = BOARD[BOARD.find("void AaTileOffset") : BOARD.find("void PaintAaFrame")]
    assert "(_aaVcx - Vcx) * Scale" in off
    assert "(Vcy - _aaVcy) * Scale" in off
    panfn = BOARD[BOARD.find("bool PanByScrollWindow") : BOARD.find("void DrawGdiHair")]
    assert "DrawImageUnscaled(_frame, sdx, sdy)" in panfn
    assert "g.DrawImage(_board" not in panfn


def test_yuhua_pan_shifts_tile_instead_of_freezing(tmp_path):
    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.6*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    dest = (160, 120)
    bounds = (-4.0, -3.0, 4.0, 3.0)
    out = tmp_path / "tile.png"
    assert (
        write_aa_tile(
            png,
            out,
            (0.0, 0.0, 1.0, 1.0),
            dest,
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
            bounds_mm=bounds,
        )
        == "vector"
    )
    tile = np.array(Image.open(out).convert("L"))
    ys, xs = np.where(tile > 40)
    assert len(xs) > 20
    cx, cy = float(xs.mean()), float(ys.mean())
    sdx, sdy = 36, -18
    shifted = Image.new("L", dest, 0)
    shifted.paste(Image.fromarray(tile), (sdx, sdy))
    arr = np.array(shifted)
    ys2, xs2 = np.where(arr > 40)
    assert abs(float(xs2.mean()) - (cx + sdx)) < 1.5
    assert abs(float(ys2.mean()) - (cy + sdy)) < 1.5
    # Frozen last PhotoImage (the #59 pan path) keeps the centroid still.
    assert abs(float(xs.mean()) - (cx + sdx)) > 20


def test_lr45_rect_flash_uses_rotated_outline_not_aabb():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.render import rasterize_layers

    rotated = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10R,2.0X0.6*%\n%LR45.0*%\nD10*\nX0Y0D03*\nM02*\n",
        path="rot.gbx",
    )
    axis = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10R,2.0X0.6*%\nD10*\nX0Y0D03*\nM02*\n",
        path="aabb.gbx",
    )
    flash = rotated.flashes[0]
    assert flash.kind == "R"
    assert len(flash.outline) == 4
    dx = flash.outline[1][0] - flash.outline[0][0]
    dy = flash.outline[1][1] - flash.outline[0][1]
    assert abs(dx) > 0.2 and abs(dy) > 0.2
    bounds = (-1.4, -1.4, 1.4, 1.4)
    rot_img, _, _ = rasterize_layers(
        [rotated], dpi=2540, pad_mm=0.0, bounds=bounds, size=(280, 280)
    )
    aabb_img, _, _ = rasterize_layers(
        [axis], dpi=2540, pad_mm=0.0, bounds=bounds, size=(280, 280)
    )
    rot = np.array(rot_img) > 40
    aabb = np.array(aabb_img) > 40
    assert rot.any() and aabb.any()

    def lit_bbox(m):
        ys, xs = np.where(m)
        return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)

    rw, rh = lit_bbox(rot)
    aw, ah = lit_bbox(aabb)
    assert aw > ah * 2
    assert rh > ah * 1.4
    xor = np.logical_xor(rot, aabb)
    assert float(xor.sum()) / float((rot | aabb).sum()) > 0.25
    fill = (ROOT / "gerber_ocr" / "render.py").read_text(encoding="utf-8")
    body = fill[fill.find("def _fill_flash") : fill.find("def _join_draw")]
    assert body.find("len(outline) >= 3") < body.find('kind == "R"')


def test_yuhua_overlays_are_client_w2s_not_baked_into_pan_frame():
    """Processed pads/refdes must pan with Gerber: same w2s, never PNG-space bake."""
    paint_aa = BOARD[BOARD.find("void PaintAaFrame") : BOARD.find("void PaintBoardInto")]
    assert "DrawParts" not in paint_aa
    into = BOARD[BOARD.find("void PaintBoardInto") : BOARD.find("bool PanByScrollWindow")]
    assert "DrawParts" not in into
    paint = BOARD[BOARD.find("void PaintBoard(Graphics g, Rectangle clip)") : BOARD.find("void DrawOverlays")]
    assert "DrawOverlays(g)" in paint
    assert paint.rfind("PresentFrame") < paint.rfind("DrawOverlays")
    ov = BOARD[BOARD.find("void DrawOverlays") : BOARD.find("bool ShouldDrawParts")]
    assert "ResetTransform" in ov
    assert "DrawParts" in ov
    box = BOARD[BOARD.find("PointF[] WorldBoxScreen") : BOARD.find("static bool HitsGraphicPoint")]
    assert "WorldToScreen" in box
    assert "* Ppm)" not in box
    poly = BOARD[BOARD.find("PointF[] ScreenPoly") : BOARD.find("PointF[] WorldBoxScreen")]
    assert "WorldToScreen" in poly
    parts = BOARD[BOARD.find("void DrawParts") : BOARD.find("protected override void OnMouseWheel")]
    assert "SelectCrossMm * Scale" in parts
    assert "(px - Origin[0]) * Ppm" not in parts
    assert "50, 255, 0, 0" in parts
    assert parts.find("DrawPolarDot") > parts.find("if (p.Selected)")
    # Overlay at world (vcx,vcy) stays on the same pixel as the shifted tile.
    w, h, scale, vcx, vcy = 800.0, 600.0, 4.0, 12.5, -3.0
    sdx, sdy = 36, -18
    sx0, sy0 = _w2s(vcx, vcy, w, h, scale, vcx, vcy)
    vcx2 = vcx - sdx / scale
    vcy2 = vcy + sdy / scale
    sx1, sy1 = _w2s(vcx, vcy, w, h, scale, vcx2, vcy2)
    assert abs(sx1 - (sx0 + sdx)) < 1e-9
    assert abs(sy1 - (sy0 + sdy)) < 1e-9


def test_import_loads_layers_ocr_is_dialog():
    assert "class OcrForm" not in MAIN
    assert "class OcrForm" not in BOARD
    assert "void OpenOcrForm()" in MAIN
    assert "new OcrForm" in MAIN
    bar = MAIN[MAIN.find("MenuStrip BuildChrome") : MAIN.find("ContextMenuStrip BoardContext")]
    assert 'Btn("抓坐标"' not in bar
    assert 'Btn("识别",' not in bar
    assert "Gv.SilkOcr" not in bar
    assert "item(file, Gv.OcrMenu, OpenOcrForm)" in bar
    assert "bar.Items.Add(ocr)" in bar
    assert "ocr.Click" in bar
    assert 'Btn("导出"' not in bar
    assert 'Btn("打开文件"' not in bar
    assert "static ToolStripButton Btn" not in MAIN
    assert "CanOverflow = true" in bar
    assert "AutoSize = false" in bar
    assert "Height = 28" in bar
    assert "themeDrop" in bar
    assert "ForeColor = Color.White" in bar
    assert "item(job," not in MAIN
    assert "item(file, Gv.FileImport" not in MAIN
    assert "item(file, Gv.ImportGerber" not in MAIN
    assert "item(view, Gv.CrossFollow" not in MAIN
    open_g = MAIN[MAIN.find("void OpenGerber") : MAIN.find("void ClearBoard")]
    assert "ocr: false, after: AfterGerberImport" in open_g
    assert "extract: false" in open_g
    drop = MAIN[MAIN.find("void pcbImagePanel_DragDrop") : MAIN.find("OpenFileDialog ExplorerOpen")]
    assert "ocr: false, after: AfterGerberImport" in drop
    after = MAIN[MAIN.find("void AfterGerberImport") : MAIN.find("void PresentCoordOcrStatus")]
    assert "ApplyCoordLayerVisible" in after
    assert "ShowLabels = false" in after
    assert "Gv.ImportHint" in after
    assert "识别完成" not in after
    assert "GraphicMode = _board.Parts.Count == 0" not in after
    assert "SyncGraphicLayer()" in after
    assert "GraphicMode = LayerCanGrabPads(name)" in MAIN
    assert "EnsureSilkLayerVisible" not in after
    assert "void OpenOcrForm()" in MAIN
    assert "bool StartSilkOcr" in MAIN
    assert "void SilkOcr()" not in MAIN
    assert "void AfterSilkOcr()" not in MAIN
    assert "ShowCoordTab" not in MAIN
    assert "_queuedJob" not in MAIN
    assert "void DarkTab" not in MAIN
    ocr = MAIN[MAIN.find("void OpenOcrForm") : MAIN.find("bool StartSilkOcr")]
    assert "EnsureSilkLayerVisible" in ocr
    assert "new OcrForm" in ocr
    silk = MAIN[MAIN.find("bool StartSilkOcr") : MAIN.find("void PaintLayerSubItem")]
    assert "gerber_ocr silk-ocr" in silk
    assert "_board.ShowLabels = true" in silk
    ctor = MAIN[MAIN.find("StyleList(_coords)") : MAIN.find("var left")]
    assert 'Columns.Add("位号", 120)' in ctor
    assert 'Columns.Add("X(mm)"' in ctor
    assert 'Columns.Add("Y(mm)"' in ctor
    assert 'Columns.Add("旋转"' in ctor
    assert 'Columns.Add("层"' in ctor
    assert 'Columns.Add("X坐标"' not in ctor
    assert 'Columns.Add("焊盘"' not in ctor
    assert 'Columns.Add("OCR"' not in ctor
    assert 'Columns.Add("元件名"' not in ctor
    assert 'Columns.Add("元件描述"' not in ctor
    assert 'Columns.Add("元件名"' not in MAIN
    assert 'Columns.Add("元件描述"' not in MAIN
    assert "_coords.HeaderStyle = ColumnHeaderStyle.None" not in ctor
    assert "_layers.HeaderStyle = ColumnHeaderStyle.None" not in MAIN
    assert 'var left = TitledPane("图层", _layers)' in MAIN
    assert 'var right = TitledPane("坐标", _coords)' in MAIN
    assert "_shell.Panel1.Controls.Add(left)" in MAIN
    assert "_mid.Panel2.Controls.Add(right)" in MAIN
    assert "FitListColumns(_layers" in MAIN
    assert "FitListColumns(_coords" in MAIN
    assert "void LayoutSidePanels" in MAIN
    assert "void LayoutCoordSplit" not in MAIN
    assert "_coordSplit" not in MAIN
    assert "BuildToolbar" not in MAIN
    assert "MenuStrip BuildMenu" not in MAIN
    ctor_form = MAIN[MAIN.find("public MainForm") : MAIN.find("MenuStrip BuildChrome")]
    assert "Panel1MinSize =" not in ctor_form
    assert "Panel2MinSize =" not in ctor_form or "_split.Panel2MinSize" in ctor_form
    layout = MAIN[MAIN.find("void LayoutSidePanels") : MAIN.find("static bool SafeSplitterDistance")]
    assert "Panel1MinSize = 0" in layout
    assert "SafeSplitterDistance" in layout
    assert "CoordPaneMin" in layout
    assert "LayerPaneMin" in layout
    assert "wantLayer" in layout
    assert "_shell.Panel1MinSize = LayerPaneMin" in layout
    assert "_mid.Panel2MinSize = CoordPaneMin" in layout
    assert "FillLastListColumn" in layout
    assert "GrowPanesToContent" in layout
    assert "LayoutStatusBar" in layout
    assert "FitListColumns" in MAIN[MAIN.find("void LoadLayers") : MAIN.find("void SyncCoordLayerRow")]
    assert "GrowPanesToContent" in MAIN[MAIN.find("void RefreshCoordList") :]
    refdes_w = int(__import__("re").search(r'Columns\.Add\("位号", (\d+)\)', MAIN).group(1))
    assert refdes_w >= 96
    assert "_crossX" not in MAIN
    assert "ClickThroughMenuStrip" in MAIN
    assert "MainMenuStrip = toolbar" in MAIN
    chrome = (ROOT / "desktop_win" / "UiChrome.cs").read_text(encoding="utf-8")
    assert "WmMouseActivate = 0x0021" in chrome
    assert "MaActivateAndEat" in chrome
    assert "UseSystemColors = false" in chrome
    assert "e.TextColor = Color.White" in chrome
    assert "e.ToolStrip is StatusStrip" in chrome
    assert "OnRenderImageMargin" in chrome
    assert "OnRenderMenuItemBackground" in chrome
    start_py = MAIN[MAIN.find("void StartPython") : MAIN.find("sealed class PyResult")]
    assert "请稍候" in start_py
    assert "_queuedJob" not in start_py
    assert "do_extract = bool(extract or do_ocr)" in PREVIEW
    assert "on_ocr=_on_ocr" in PREVIEW
    assert 'products=("plc", "meta")' in PREVIEW
    assert "void MergeGerber" not in MAIN
    auto = MAIN[MAIN.find("void Autoload") : MAIN.find("string? GuessSampleGerber")]
    assert "ocr: false, after: AfterGerberImport" in auto
    assert "Gv.Recognizing" in MAIN
    stage = MAIN[MAIN.find("void ApplyPreviewStage") : MAIN.find("void StartPython")]
    assert 'kind == "layer"' in stage
    assert 'kind == "ocr"' in stage
    assert "ShowMarkers = false" in stage
    assert "ShowLabels = false" in stage
    assert "ApplyCoordLayerVisible" in stage
    assert "GraphicMode = !parts" not in stage
    assert "SyncGraphicLayer()" in stage
    ocr_block = stage[stage.find('kind == "ocr"') : stage.find("LoadBitmap")]
    assert "ApplyPlcLive" in ocr_block
    assert "PresentCoordOcrLive" in ocr_block
    assert "ApplySidecar" not in ocr_block
    assert "LoadBitmap" not in ocr_block
    assert "void ApplyPlcLive" in MAIN
    assert "void PatchCoordList" in MAIN
    assert "void SyncCoordList" in MAIN
    assert "InvalidateOverlay" in MAIN[MAIN.find("void ApplyPlcLive") : MAIN.find("void PatchCoordList")]
    assert "ResetCadOverlay" not in MAIN[MAIN.find("void ApplyPlcLive") : MAIN.find("void PatchCoordList")]
    sync = MAIN[MAIN.find("void SyncCoordList") : MAIN.find("void LoadGraphics")]
    assert "Items.Clear()" not in sync
    assert "BeginUpdate" not in sync
    assert "CaptureListScroll" in sync
    assert "RestoreListScroll" in sync
    assert "SetListRedraw" in sync
    refresh = MAIN[MAIN.find("void RefreshCoordList") : MAIN.find("void ScheduleAaTile")]
    assert "Items.Clear()" not in refresh
    assert "BeginUpdate" not in refresh
    chrome = (ROOT / "desktop_win" / "UiChrome.cs").read_text(encoding="utf-8")
    assert "CaptureListScroll" in chrome
    assert "RestoreListScroll" in chrome
    assert "LvmGetTopIndex" in chrome
    assert "LvmScroll" in chrome
    assert "WmSetRedraw" in chrome
    assert "keepMarks: true" in MAIN
    tog = MAIN[MAIN.find("void ToggleLayerVisible") : MAIN.find("void RunExport")]
    assert "IsCoordLayerName" in tog
    assert "ApplyCoordLayerVisible" in tog
    assert "RunCam" not in tog
    assert "ShowLabels = false" in MAIN[MAIN.find("void ApplyCoordLayerVisible") : MAIN.find("void ResetCadOverlay")]
    assert "ShowLabels = on" not in MAIN[MAIN.find("void ApplyCoordLayerVisible") : MAIN.find("void ResetCadOverlay")]
    sched = MAIN[MAIN.find("void ScheduleAaTile") : MAIN.find("void RequestAaTile")]
    assert "_aaFastTimer.Start()" not in sched
    assert "_aaTimer.Start()" in sched
    req = MAIN[MAIN.find("void RequestAaTile") : MAIN.find("string FacePng")]
    assert "if (_board.Panning)" not in req
    assert "if (!fast && _board.AaCameraLive(dest))" in req
    assert "bool AaCameraLive" in BOARD
    assert "_board.HasContent" in req
    assert "AllowPreviewPng" in req
    assert "epoch != _jobEpoch" in req
    style = MAIN[MAIN.find("static void StyleList") : MAIN.find("static Panel TitledPane")]
    assert "ColumnHeaderStyle.Nonclickable" in style
    assert "AllowColumnReorder = false" in style
    assert "ColumnHeaderStyle.None" not in style


def test_clear_board_drops_initial_preview_ghost() -> None:
    """清空图层 must unload PNG/geom/tiles so the first composite cannot come back."""
    clear = MAIN[MAIN.find("void ClearBoard()") : MAIN.find("static void StyleList")]
    assert "_jobEpoch++" in clear
    assert "_previewPng = null" in clear
    assert "_files = Array.Empty<string>()" in clear
    assert "_source = null" in clear
    assert "_board.Unload()" in clear
    assert "_sub.Unload()" in clear
    assert "_aaTimer.Stop()" in clear
    assert "Gv.LayersCleared" in clear
    assert "SetBoard(null)" not in clear
    unload = BOARD[BOARD.find("public void Unload()") : BOARD.find("public void SetBoard")]
    assert "ClearGerberGeom()" in unload
    assert "GraphicPads.Clear()" in unload
    assert "_board = null" in unload
    assert "DropAa()" in unload
    fit = BOARD[BOARD.find("public void FitView()") : BOARD.find("public PointF ClientToBoard")]
    assert "HasContent" in fit
    vis = BOARD[BOARD.find("void DrawBoardVis") : BOARD.find("void OverlayAa")]
    assert "AllowPreviewPng" in vis
    paint = BOARD[BOARD.find("void PaintBoard(Graphics g, Rectangle clip)") : BOARD.find("void DrawOverlays")]
    assert "AllowPreviewPng" in paint
    tog = MAIN[MAIN.find("void ToggleLayerVisible") : MAIN.find("void RunExport")]
    assert "AnyGerberLayerVisible" in tog
    assert "AllowPreviewPng" in tog


def test_coord_split_min_sizes_wait_until_laid_out() -> None:
    """Unparented SplitContainer is 150x100; side-pane mins must wait until laid out."""
    ctor = MAIN[MAIN.find("public MainForm") : MAIN.find("MenuStrip BuildChrome")]
    assert "_shell.Panel1MinSize" not in ctor
    assert "_mid.Panel2MinSize" not in ctor
    assert "LayoutSidePanels()" in ctor
    layout = MAIN[MAIN.find("void LayoutSidePanels") : MAIN.find("static bool SafeSplitterDistance")]
    assert "Panel1MinSize = 0" in layout
    assert "CoordPaneMin" in layout
    assert "LayerPaneMin" in layout
    assert "CanvasPaneMin" in layout
    assert "InvalidOperationException" in MAIN[MAIN.find("static bool SafeSplitterDistance") : MAIN.find("void Flash")]
    default_w = 150
    assert 280 + 280 + 160 + 6 * 2 > default_w
    prog = (ROOT / "desktop_win" / "Program.cs").read_text(encoding="utf-8")
    assert "ShowCrash" in prog
    assert "gerber-ocr-crash.log" in prog


def _affine_frame_px(px, py, w, h, fscale, fvcx, fvcy, scale, vcx, vcy):
    k = scale / fscale
    sx = k * px + w / 2.0 * (1.0 - k) + (fvcx - vcx) * scale
    sy = k * py + h / 2.0 * (1.0 - k) - (fvcy - vcy) * scale
    return sx, sy


def test_yuhua_wheel_affine_follows_last_vector_frame():
    """GerView: last 1:1 canvas DrawImage-scales around the cursor; overlay stays w2s."""
    affine = BOARD[BOARD.find("void PresentAffineFrame") : BOARD.find("void PaintBoard(Graphics g)")]
    assert "InterpolationMode.Bilinear" in affine
    assert "HighQualityBicubic" not in affine
    assert "w / 2.0 * (1.0 - k)" in affine
    assert "(_frameVcx - Vcx) * Scale" in affine
    assert "(_frameVcy - Vcy) * Scale" in affine
    paint = BOARD[BOARD.find("void PaintBoard(Graphics g, Rectangle clip)") : BOARD.find("void DrawOverlays")]
    assert "PresentAffineFrame" in paint
    assert "FrameZoomFollow" in paint
    assert paint.rfind("PresentAffineFrame") < paint.rfind("DrawOverlays")
    vis_png = BOARD[BOARD.find("void DrawBoardVis") : BOARD.find("void OverlayAa")]
    assert vis_png.find("InterpolationMode.Bilinear") < 0
    w, h, scale, vcx, vcy = 800.0, 600.0, 4.0, 12.5, -3.0
    cx, cy = 100.0, 80.0
    wx, wy = _s2w(cx, cy, w, h, scale, vcx, vcy)
    scale2 = scale * 1.1
    vcx2 = wx - (cx - w / 2.0) / scale2
    vcy2 = wy + (cy - h / 2.0) / scale2
    sx, sy = _affine_frame_px(cx, cy, w, h, scale, vcx, vcy, scale2, vcx2, vcy2)
    assert abs(sx - cx) < 1e-9
    assert abs(sy - cy) < 1e-9
    ox, oy = _w2s(wx, wy, w, h, scale2, vcx2, vcy2)
    assert abs(ox - cx) < 1e-9
    assert abs(oy - cy) < 1e-9


def test_zoom_stutter_keeps_frame_and_rebuilds_off_ui():
    """Wheel stays affine; idle GerberDraw is a worker and must not DropFrame first."""
    wheel = BOARD[BOARD.find("void PcbImagePanel_MouseWheel") : BOARD.find("void PcbImagePanel_Resize")]
    assert "HideCross" not in wheel
    assert "DropFrame" not in wheel
    assert "DropAa()" not in wheel
    assert "_viewGen++" in wheel
    assert "ViewIdle" in wheel
    rebuild = BOARD[BOARD.find("void RebuildLiveVectorFrame") : BOARD.find("void SetGerberLayerVisible")]
    assert "ThreadPool.QueueUserWorkItem" in rebuild
    assert "DropFrame()" not in rebuild
    assert "PrimHitsWorld" in BOARD
    assert "float MinX" in BOARD
    req = MAIN[MAIN.find("void RequestAaTile") : MAIN.find("string FacePng")]
    assert "RebuildLiveVectorFrame" in req
    assert "InvalidateVectorFrame" not in req
    assert "Interval = 220" in MAIN
    overlays = BOARD[BOARD.find("void DrawOverlays") : BOARD.find("bool ShouldDrawParts")]
    assert "skipPadGlow: FrameZoomFollow" in overlays
    affine = BOARD[BOARD.find("void PresentAffineFrame") : BOARD.find("void PaintBoard(Graphics g)")]
    assert "bool covers" in affine


def test_lamp_zoom_window_aabb_culls_most_polygons():
    """灯板 macros have ~60 pts; idle draw must skip off-screen AABB before MapPoints."""
    import pytest

    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.view_layers import ViewLayer, gerview_geom_text

    lamp = Path("/tmp/gerber/灯板.gbx")
    if not lamp.is_file():
        lamp = Path("/workspace/灯板.gbx")
    if not lamp.is_file():
        pytest.skip("没有 灯板.gbx")
    g = parse_gerber(lamp)
    text = gerview_geom_text(
        [ViewLayer(lamp.name, str(lamp), "gerber", (210, 32, 120), parsed=g, view_kind="pads")]
    )
    prims = []
    for line in text.splitlines():
        cols = line.split("\t")
        if not cols:
            continue
        kind = cols[0]
        if kind == "C" and len(cols) >= 5:
            x, y, rad = float(cols[2]), float(cols[3]), float(cols[4])
            prims.append((x - rad, y - rad, x + rad, y + rad, 1))
        elif kind == "P" and len(cols) >= 3:
            n = int(cols[2])
            xs = [float(cols[3 + i * 2]) for i in range(n)]
            ys = [float(cols[4 + i * 2]) for i in range(n)]
            prims.append((min(xs), min(ys), max(xs), max(ys), n))
    assert sum(n for *_, n in prims) > 80000
    bx0, by0, bx1, by1 = g.bounds
    cx, cy = (bx0 + bx1) / 2.0, (by0 + by1) / 2.0
    xmin, ymin, xmax, ymax = cx - 20.0, cy - 15.0, cx + 20.0, cy + 15.0
    hit = [p for p in prims if p[2] >= xmin and p[0] <= xmax and p[3] >= ymin and p[1] <= ymax]
    assert len(hit) < len(prims) * 0.12
    assert sum(n for *_, n in hit) < sum(n for *_, n in prims) * 0.12


def test_affine_zoom_of_vector_tile_is_not_png_upsample(tmp_path):
    """Interactive zoom must scale the last vector canvas, not nearest-neighbor the preview PNG."""
    from PIL import Image

    gbx = tmp_path / "arc.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.800*%\nG75*\nD10*\n"
        "X4000000Y0D02*\nG02*\nX4000000Y0I-4000000J0D01*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    ox0, oy0, ox1, oy1 = (float(v) for v in meta["origin"][:4])
    bounds = (ox0, oy0, ox1, oy1)
    lo = (80, 60)
    hi = (160, 120)
    vector_lo = tmp_path / "tile_lo.png"
    vector_hi = tmp_path / "tile_hi.png"
    for path, dest in ((vector_lo, lo), (vector_hi, hi)):
        assert (
            write_aa_tile(
                png,
                path,
                tuple(meta["origin"]),
                dest,
                gerber=gbx,
                origin=meta["origin"],
                ppm=meta["ppm"],
                cache=png.with_suffix(".job.pkl"),
                bounds_mm=bounds,
            )
            == "vector"
        )
    follow = Image.open(vector_lo).convert("RGB").resize(hi, Image.Resampling.BILINEAR)
    stairs = Image.open(png).convert("RGB").resize(hi, Image.Resampling.NEAREST)
    sharp = Image.open(vector_hi).convert("RGB")
    a = np.array(follow, dtype=np.int16)
    b = np.array(sharp, dtype=np.int16)
    p = np.array(stairs, dtype=np.int16)
    follow_err = float(np.mean(np.abs(a - b)))
    png_err = float(np.mean(np.abs(p - b)))
    assert follow_err < png_err
    assert png_err > 4.0

    def run_score(arr):
        m = arr.max(axis=2) > 40
        best = 0
        for y in range(0, m.shape[0], 4):
            run = 0
            for v in m[y]:
                if v:
                    run += 1
                    best = max(best, run)
                else:
                    run = 0
        return best

    assert run_score(p) > run_score(a)
