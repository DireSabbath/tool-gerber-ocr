import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")


class _Evt:
    def __init__(self, x, y):
        self.x = x
        self.y = y


def test_empty_cad_does_not_parse_or_autoload():
    from gerber_ocr.desktop import CadApp

    with patch("gerber_ocr.gerber.parse_gerber") as parse:
        app = CadApp(SAMPLES, autoload=False)
        app.root.update()
        assert parse.call_count == 0
        assert app.files == []
        assert app.placements() == []
        assert app.board_image is None
        app.root.destroy()


def test_empty_crosshair_tracks_mouse_without_labels():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES, autoload=False)
    app.root.update()
    app.root.update_idletasks()
    cross = app.canvas.find_withtag("cross")
    assert len(cross) >= 3
    t0 = time.perf_counter()
    for i in range(120):
        app._on_move(_Evt(80 + i, 140 + (i % 20)))
    elapsed = time.perf_counter() - t0
    assert app.cross == (80 + 119, 140 + (119 % 20))
    assert elapsed < 0.12
    assert not app.canvas.find_withtag("labels")
    assert not app.canvas.find_withtag("boxed")
    ids = app.canvas.coords(app._id_h)
    assert abs(ids[1] - app.cross[1]) < 0.6
    app.root.destroy()


def test_import_dialog_does_not_grab_or_block_cross():
    from gerber_ocr.desktop import CadApp, ImportDialog

    app = CadApp(SAMPLES, autoload=False)
    app.root.update()
    dlg = ImportDialog(app)
    app.root.update()
    assert dlg.win.winfo_exists()
    app._on_move(_Evt(321, 260))
    assert app.cross == (321, 260)
    dlg.win.destroy()
    app.root.destroy()


def test_launch_and_home_skip_autoload():
    from gerber_ocr import desktop, home

    desk = Path(desktop.__file__).read_text(encoding="utf-8")
    i = desk.find("def launch(")
    j = desk.find("\n\n", i)
    chunk = desk[i:j] if j != -1 else desk[i : i + 400]
    assert "autoload=False" in chunk
    assert "grab_set()" not in desk[desk.find("class ImportDialog") : desk.find("class ExportDialog")]
    assert "wait_window()" not in desk[desk.find("class ImportDialog") : desk.find("class ExportDialog")]
    src = Path(home.__file__).read_text(encoding="utf-8")
    k = src.find("def _launch_cad")
    assert "autoload=False" in src[k : k + 900]


def test_home_open_drawings_is_empty_and_live():
    from gerber_ocr.home import HomeWindow

    home = HomeWindow(SAMPLES)
    home.root.update()
    home._open_drawings()
    home.root.update()
    app = home._cad_app
    assert app.files == []
    assert app.placements() == []
    app._on_move(_Evt(250, 210))
    assert app.cross == (250, 210)
    win = getattr(app, "_import_win", None)
    if win is not None:
        try:
            if win.winfo_exists():
                win.destroy()
        except Exception:
            pass
    app.root.destroy()
    home.root.destroy()


def test_default_cadapp_still_autoloads_samples():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app.files
    assert len(app.placements()) > 100
    app.root.destroy()
