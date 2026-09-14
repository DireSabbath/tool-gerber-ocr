from pathlib import Path


def test_winforms_layer_panel_source() -> None:
    src = Path("desktop_win/MainForm.cs").read_text(encoding="utf-8")
    assert "\u56fe\u5c42" in src or "图层" in Path("desktop_win/MainForm.cs").read_bytes().decode("utf-8")
    assert "WrapList(\"图层\"" in src or "图层" in src
