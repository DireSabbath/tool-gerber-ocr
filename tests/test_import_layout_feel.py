import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

GERBER_HEAD = "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,0.2*%\nD10*\nX0Y0D03*\nM02*\n"

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")


def _rects_overlap(a, b) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)


def _box(w):
    return (w.winfo_rootx(), w.winfo_rooty(), w.winfo_width(), w.winfo_height())


def test_import_dialog_has_quick_access_and_star_filter(tmp_path):
    import tkinter as tk
    from gerber_ocr.desktop import ImportDialog

    (tmp_path / "keep.gtl").write_text(GERBER_HEAD, encoding="ascii")
    tk_root = tk.Tk()
    tk_root.withdraw()

    class App:
        pass

    app = App()
    app.samples_root = tmp_path
    app.root = tk_root
    with patch.object(tk.Toplevel, "wait_window", lambda self: None):
        dlg = ImportDialog(app)
    try:
        names = list(dlg.nav.get(0, tk.END))
        assert "工作目录" in names
        listed = list(dlg.listbox.get(0, tk.END))
        assert "keep.gtl" in listed
        assert ".." in listed
        texts = []

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        for w in walk(dlg.win):
            try:
                texts.append(w.cget("text"))
            except tk.TclError:
                pass
        assert any("*.*" in t for t in texts)
        assert any("RS274X" in t for t in texts)
        dlg.listbox.selection_set(listed.index("keep.gtl"))
        dlg._on_pick()
        assert dlg.name_var.get() == "keep.gtl"
    finally:
        try:
            dlg.win.destroy()
        except tk.TclError:
            pass
        tk_root.destroy()


def test_main_chrome_matches_gerview_layout():
    from gerber_ocr.desktop import CadApp

    app = CadApp(Path("/workspace"))
    app.root.geometry("1280x800")
    app.root.update_idletasks()
    app.root.update()
    hud = app.hud
    panel = app.layer_panel.frame
    bar = app.side
    assert hud.winfo_ismapped()
    assert panel.winfo_ismapped()
    assert bar.winfo_ismapped()
    assert hud.master is app.canvas
    assert panel.winfo_width() >= 180
    assert not _rects_overlap(_box(hud), _box(panel))
    assert not _rects_overlap(_box(hud), _box(bar))
    assert app.btn_open is not None
    assert "打开文件" in app.btn_open.cget("text")
    assert app.canvas.winfo_rootx() >= panel.winfo_rootx() + panel.winfo_width() - 2
    app.root.destroy()


def test_label_redraw_reuses_canvas_items():
    from gerber_ocr.desktop import CadApp

    app = CadApp(Path("/workspace"))
    app.root.update_idletasks()
    app.show_markers = True
    app._redraw_labels()
    n0 = len(app._label_pool)
    assert n0 > 0
    ids0 = tuple(app._label_pool[0])
    t0 = time.perf_counter()
    for _ in range(15):
        app._redraw_labels()
    ms = (time.perf_counter() - t0) * 1000
    assert ms < 200, ms
    assert tuple(app._label_pool[0]) == ids0
    app.root.destroy()
