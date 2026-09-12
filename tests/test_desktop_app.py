"""Desktop launch is WinForms-only."""

from __future__ import annotations

from pathlib import Path

import pytest

from gerber_ocr.desktop import launch


def test_launch_requires_winforms_exe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gerber_ocr.winforms_host.launch_winforms", lambda *a, **k: False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit, match="GerberOcr.Desktop.exe"):
        launch()


def test_no_tk_in_desktop_module() -> None:
    text = Path("gerber_ocr/desktop.py").read_text(encoding="utf-8")
    assert "tkinter" not in text
    assert "class CadApp" not in text
