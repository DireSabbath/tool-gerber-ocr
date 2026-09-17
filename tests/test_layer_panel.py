from pathlib import Path


def test_winforms_layer_panel_source() -> None:
    src = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "图层" in src
    assert 'TitledPane("图层"' in src
    assert 'var left = TitledPane("图层", _layers)' in src
    assert 'var right = TitledPane("坐标", _coords)' in src
    assert "FitListColumns" in src
    assert "ColumnHeaderStyle.Nonclickable" in src
    assert "_layers.HeaderStyle = ColumnHeaderStyle.None" not in src
    assert "AllowColumnReorder = false" in src
    load = src[src.find("void LoadLayers") : src.find("void ApplyListLayerVisibility")]
    assert 'cols.Length > 4 && cols[4].Length > 0 ? cols[4] : key' in load
    assert "string shown = key;" not in load
    assert 'label + "  " + key' not in load
    assert "!IsCoordLayerName(key)" in load
    assert "TryParseHtmlColor(cols[6]" in load
    assert "_layerColor[key]" in load
    assert "void ApplyListLayerVisibility" in src
    assert "ApplyListLayerVisibility();" in src[src.find("void ApplySidecar") : src.find("void LoadLayers")]
    paint = src[src.find("void PaintLayerSubItem") : src.find("Color LayerSwatchColor")]
    assert "e.Bounds.X + 18" in paint
    assert "e.Bounds.X + 34" in paint
    assert "LayerSwatchColor" in paint
    assert "LayerVisHit" in src
    click = src[src.find("void OnLayerMouseClick") : src.find("void ToggleCoordLayer")]
    assert "LayerVisHit" in click
    assert "Bounds.Left + 18" not in click
    sync = src[src.find("void SyncGraphicLayer") : src.find("bool LayerCanGrabPads")]
    assert "InvalidateVectorFrame" in sync


def test_layers_sidecar_writes_gerview_color() -> None:
    from gerber_ocr.view_layers import GERVIEW_PASTE, GERVIEW_SILK, _hex

    preview = Path("gerber_ocr/winforms_preview.py").read_text(encoding="utf-8")
    assert 'row.get("color")' in preview
    assert "compose_view(layers, front=front)" in preview
    assert "prefer_pad_layer_name" in preview
    assert _hex(GERVIEW_PASTE) == "#c100e0"
    assert _hex(GERVIEW_SILK) == "#ff7f73"
