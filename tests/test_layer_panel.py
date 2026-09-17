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
    assert "void ApplyListLayerVisibility" in src
    assert "ApplyListLayerVisibility();" in src[src.find("void ApplySidecar") : src.find("void LoadLayers")]
