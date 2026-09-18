from pathlib import Path


def test_winforms_pad_select_source() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    assert "HitsMarquee" in src
    assert "SelectInMm" in src
    assert "tkinter" not in src
    assert "GraphicLayer" in src
    assert "PassesGraphicLayer" in src
    assert "gp.X >= mm.Left && gp.X <= mm.Right" not in src
    assert "GraphicHitsMarquee" in src
    assert "marquee-miss" in src
    assert "pad-miss" in src
    hit = src[src.find("public static bool HitsGraphic") : src.find("static bool IsArrayCopy")]
    assert "ExtentHitsMarquee" in hit
    assert "PadLocalExtent" in hit
    assert "HitsPad" not in hit
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "void SyncGraphicLayer" in main
    assert "IsPasteGrabName" in main
    assert "token == \"tp\"" in main
    assert "vk == \"paste\"" in main
    assert "_layerViewKind" in main
    assert "boxed-pads:" in main
    assert "MarqueeMissPads" in main
    assert "pick-layer" in src
    assert 'if (string.IsNullOrEmpty(GraphicLayer)) return false;' in src
    sel = src[src.find("void SelectAtClient") : src.find("void SelectInMm")]
    assert "ShowMarkers && Parts.Count > 0 && SelectPartAt" in sel
    assert "bool HitsPartLabel" in sel
    assert "ToolFlash?.Invoke(\"picked\")" in sel
    hit_pt = src[src.find("static bool HitsGraphicPoint") : src.find("static bool HitsRotated")]
    assert "Math.Max(gp.W, 0.4)" not in hit_pt
    assert "PtInPoly" in hit_pt
    draw = src[src.find("void DrawParts") : src.find("protected override void OnMouseWheel")]
    assert "if (!PassesGraphicLayer(gp)) continue;" in draw
    prims = src[src.find("void DrawGerberPrims") : src.find("void DrawOneGerberPrim")]
    assert "PaintGerberLayers" in prims
    assert "GraphicLayer" in prims


def _hits_graphic_point(x, y, w, h, px, py) -> bool:
    """Mirror BoardPanel.HitsGraphicPoint without Pts: actual aperture, not 0.4mm."""
    hw = abs(w) / 2.0
    hh = abs(h) / 2.0
    return abs(x - px) <= hw and abs(y - py) <= hh


def test_graphic_click_empty_does_not_use_min_box() -> None:
    # 0.2x0.2mm pad at origin. A click 0.15mm away is empty copper.
    # The old 0.4mm minimum box would still count it as a hit.
    assert _hits_graphic_point(0.0, 0.0, 0.2, 0.2, 0.0, 0.0)
    assert not _hits_graphic_point(0.0, 0.0, 0.2, 0.2, 0.15, 0.0)
    assert not _hits_graphic_point(0.0, 0.0, 0.2, 0.2, 0.21, 0.0)


def test_graphic_layer_empty_is_not_all_layers() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    fn = src[src.find("public bool PassesGraphicLayer") : src.find("public static bool HitsGraphic")]
    assert "return false;" in fn
    assert "return true;" not in fn


def test_marquee_extract_keeps_graphic_mode_on_pad_layers() -> None:
    main = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    after = main[main.find("void AfterGerberImport") : main.find("void PresentCoordOcrStatus")]
    assert "GraphicMode = _board.Parts.Count == 0" not in after
    assert "SyncGraphicLayer()" in after
    stage = main[main.find("void ApplyPreviewStage") : main.find("void StartPython")]
    assert "GraphicMode = !parts" not in stage
    assert "SyncGraphicLayer()" in stage
    sync = main[main.find("void SyncGraphicLayer") : main.find("bool LayerCanGrabPads")]
    assert "GraphicMode = LayerCanGrabPads(name)" in sync
    assert "InvalidateVectorFrame" in sync
    grab = main[main.find("bool LayerCanGrabPads") : main.find("BoardPart? FindPartNear")]
    assert 'vk == "silk"' in grab
    assert "IsSilkOrOutlineGrabName" in grab
    assert 'vk == "paste"' in grab
    assert "IsPasteGrabName" in grab
    flash = main[main.find("void OnToolFlash") : main.find("void PreviewSide")]
    assert "ExtractSelectedGraphics(" not in flash
    assert "已提取 " not in flash
    assert "Gv.BoxedPads" in flash
    assert "Gv.ExtractPads" in flash
    grab_extract = main[main.find("void ExtractPadsFromSelection") : main.find("int ExtractSelectedGraphics")]
    assert "ExtractSelectedGraphics(" in grab_extract
    assert "已提取 " in grab_extract
    assert "Gv.NeedBoxPads" in grab_extract
    extract = main[main.find("int ExtractSelectedGraphics") : main.find("void DeleteSelParts")]
    assert "框选" in extract
    assert "FindPartNear" in extract
    assert "PadCluster.ExtractSame" in extract
    assert "PadCluster.Group" in extract
    assert "ShowLabels = false" in extract
    assert "GraphicMode = LayerCanGrabPads" in extract
    assert "GraphicMode = false" not in extract
    assert "MarqueeReplaceNext" not in extract
    assert "ClickTool = \"select\"" in extract
    assert "ClickTool = \"pick\"" not in extract
    assert "p.Selected = true" in extract
    assert "near.Selected = true" in extract
    assert "src[i].Selected = true" in extract
    assert "IsTracePad" in extract
    assert "SetAutoOriginFromGraphicPads" in extract
    assert "boxedGps" in extract
    assert "inBox" not in extract
    assert "Math.Hypot" not in extract
    assert "Math.Sqrt" in main[main.find("BoardPart? FindPartNear") : main.find("int ExtractSelectedGraphics")]
    move = src[src.find("void PcbImagePanel_MouseMove") : src.find("void pcbImagePanel_MouseLeave")]
    assert "_marqueeOn = Math.Abs(e.X - _marqueeA.X) > 2 || Math.Abs(e.Y - _marqueeA.Y) > 2" in move
    up = src[src.find("void PcbImagePanel_MouseUp") : src.find("void PcbImagePanel_MouseMove")]
    assert "bool dragged = dx > 3 || dy > 3" in up
    assert "dragged = _marqueeOn" not in up
    mq = src[src.find("void DrawMarqueeGdi") : src.find("void SelectAtClient")]
    assert "if (r.Width < 2 && r.Height < 2)" in mq
    show = src[src.find("void ShowCrossAt") : src.find("void HideCross")]
    assert "LockCross && _crossOn && !_marquee" in show
    sel = src[src.find("public void SelectInMm") : src.find("PointF[] ScreenPoly")]
    assert 'ToolFlash?.Invoke("marquee-miss")' in sel
    assert 'ToolFlash?.Invoke("boxed-pads:"' in sel
    assert "GraphicHitsMarquee" in sel
    hit = src[src.find("public static bool HitsGraphic") : src.find("static bool IsArrayCopy")]
    assert "ExtentHitsMarquee" in hit
    assert "PadLocalExtent" in hit
    assert "gp.Pts" in src[src.find("public static void PadLocalExtent") : src.find("public static void PadLocalCenter")]
    assert "gp.X >= mm.Left && gp.X <= mm.Right && gp.Y >= mm.Top && gp.Y <= mm.Bottom" not in hit


def _hits_graphic_bbox(x, y, w, h, left, top, right, bottom) -> bool:
    """Mirror BoardPanel.HitsGraphic: YuHua BoundingBox ∩ marquee."""
    min_x = x - abs(w) / 2.0
    max_x = x + abs(w) / 2.0
    min_y = y - abs(h) / 2.0
    max_y = y + abs(h) / 2.0
    return min_x <= right and max_x >= left and min_y <= bottom and max_y >= top


def test_graphic_marquee_hits_pad_bbox_not_center_only() -> None:
    # 2x2mm pad at (10,10). A box that only clips the right edge still counts,
    # matching YuHua Graphics.IsVisible(BoundingBox). A box that misses the body
    # does not, even if it is nearby.
    assert _hits_graphic_bbox(10.0, 10.0, 2.0, 2.0, 11.0, 9.0, 14.0, 12.0)
    assert not _hits_graphic_bbox(10.0, 10.0, 2.0, 2.0, 11.05, 9.0, 14.0, 12.0)
    assert _hits_graphic_bbox(10.0, 10.0, 2.0, 2.0, 9.5, 9.5, 10.5, 10.5)


def _extract_selected(pads, existing, max_mm=0.2):
    """Mirror ExtractSelectedGraphics: nearby parts are selected, not duplicated."""
    added = []
    selected = []
    for x, y in pads:
        best = None
        best_d = max_mm
        for px, py in list(existing) + added:
            d = ((px - x) ** 2 + (py - y) ** 2) ** 0.5
            if d <= best_d:
                best = (px, py)
                best_d = d
        if best is not None:
            selected.append(best)
        else:
            added.append((x, y))
    return added, selected


def test_extract_selected_graphics_skips_existing_within_02mm() -> None:
    added, selected = _extract_selected(
        pads=[(10.05, 10.0), (20.0, 20.0)],
        existing=[(10.0, 10.0)],
    )
    assert added == [(20.0, 20.0)]
    assert selected == [(10.0, 10.0)]


def _layer_can_grab_pads(name, view_kind="", pad_layers=()):
    """Mirror MainForm.LayerCanGrabPads name/kind gates used after OCR."""
    if not name or name in {"坐标层", "coord", "Coord"}:
        return False
    if view_kind in {"silk", "outline", "mask", "coord"}:
        return False
    low = name.lower()
    if "gto" in low or "gbo" in low or "silk" in low or name.endswith("-sy"):
        return False
    if view_kind in {"paste", "copper", "pads"}:
        return True
    if ".gtp" in low or "paste" in low or name.lower().endswith("-tp"):
        return True
    if ".gtl" in low or ".gbl" in low or "copper" in low:
        return True
    return any(name.lower() == layer.lower() for layer in pad_layers)


def test_layer_can_grab_pads_paste_after_ocr_not_silk() -> None:
    assert _layer_can_grab_pads("board.gtp", view_kind="paste")
    assert _layer_can_grab_pads("board-tp")
    assert not _layer_can_grab_pads("坐标层")
    assert not _layer_can_grab_pads("board.gto", view_kind="silk")
    assert not _layer_can_grab_pads("board.gto")
    assert _layer_can_grab_pads("odd-pads", pad_layers=["odd-pads"])
    assert not _layer_can_grab_pads("")


def _chain_box(selected, hits, *, add=False):
    """Mirror BoardPanel.SelectInMm: YuHua default replace, Ctrl 连框连选."""
    return [bool(hit or (add and sel)) for sel, hit in zip(selected, hits)]


def test_chain_boxes_yuhua_ctrl_add_default_replace() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    strings = Path("desktop_win/Strings.cs").read_text(encoding="utf-8")
    assert "Ctrl 再框可累加" in strings
    assert "可继续框选累加" not in strings
    assert "AdditiveMarquee" not in src
    assert "MarqueeReplaceNext" not in src
    sel = src[src.find("public void SelectInMm") : src.find("PointF[] ScreenPoly")]
    assert "Keys.Control" in sel
    assert "Keys.Shift" not in sel
    assert "add && gp.Selected" in sel
    pads = [False, False, False]
    pads = _chain_box(pads, [True, False, False], add=False)
    assert pads == [True, False, False]
    pads = _chain_box(pads, [False, True, False], add=False)
    assert pads == [False, True, False]
    pads = _chain_box(pads, [False, False, True], add=True)
    assert pads == [False, True, True]
    pads = _chain_box(pads, [False, False, False], add=False)
    assert pads == [False, False, False]
