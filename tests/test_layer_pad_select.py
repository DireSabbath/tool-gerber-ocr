from pathlib import Path


def test_winforms_pad_select_source() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    assert "HitsMarquee" in src
    assert "SelectInMm" in src
    assert "tkinter" not in src
