from pathlib import Path


def test_winforms_viewport_drawimage() -> None:
    src = Path("desktop_win/BoardPanel.cs").read_text(encoding="utf-8")
    assert "g.DrawImage(_board, vis, srcX, srcY, srcW, srcH, GraphicsUnit.Pixel)" in src
    assert "LockBits" in src
