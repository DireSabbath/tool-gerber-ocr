from pathlib import Path


def test_winforms_pad_select_source() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    assert "HitsMarquee" in src
    assert "SelectInMm" in src
    assert "tkinter" not in src
    assert "GraphicLayer" in src
    assert "PassesGraphicLayer" in src
    assert "gp.X >= mm.Left && gp.X <= mm.Right" in src
    assert "marquee-miss" in src
    assert "pad-miss" in src
    hit = src[src.find("public static bool HitsGraphic") : src.find("static bool IsArrayCopy")]
    assert "gp.Pts" not in hit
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
