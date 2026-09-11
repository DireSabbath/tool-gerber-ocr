"""Launch the WinForms GerView-stack desktop. The Tk viewer was rewritten to WinForms."""
from __future__ import annotations

from pathlib import Path

from .match import group_key as _group_key
from .ocr import ocr_index_caption, ocr_split_char_boxes, pick_char_at

APP_TITLE = "Gerber 位号识别"
APP_TITLE_SHORT = "Gerber 位号识别"


def launch(samples_root: str | Path = ".", *, home: bool = True) -> None:
    from .winforms_host import launch_winforms

    if launch_winforms(Path(samples_root), home=home):
        return
    raise SystemExit("缺少 GerberOcr.Desktop.exe")
