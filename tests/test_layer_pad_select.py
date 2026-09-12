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
    assert "boxed-pads:" in main
    assert "MarqueeMissPads" in main
