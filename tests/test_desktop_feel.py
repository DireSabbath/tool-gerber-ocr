import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")


class _Evt:
    def __init__(self, x, y, delta=0):
        self.x = x
        self.y = y
        self.delta = delta


def test_mousemove_does_not_rebuild_labels():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update_idletasks()
    app.grab_coords()
    app.root.update()
    ids = tuple(app.canvas.find_withtag("labels"))
    assert len(ids) >= 50
    photo = app.tk_board
    for i in range(80):
        app._on_move(_Evt(160 + i, 220))
    assert tuple(app.canvas.find_withtag("labels")) == ids
    assert app.tk_board is photo
    cross = app.canvas.find_withtag("cross")
    assert 3 <= len(cross) <= 4
    app.root.destroy()


def test_pan_moves_canvas_without_new_photo():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    photo = app.tk_board
    app._pan_start(_Evt(100, 120))
    app._pan_move(_Evt(160, 150))
    app.root.update()
    assert app.tk_board is photo
    app.root.destroy()


def test_hover_draws_white_pad_box():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app._on_move(_Evt(int(cx), int(cy)))
    app.root.update()
    assert app.canvas.find_withtag("hover")
    app.root.destroy()


def test_hover_same_footprint_paints_sibling_boxes():
    from collections import defaultdict

    from gerber_ocr.desktop import CadApp, _group_key

    app = CadApp(SAMPLES)
    app.root.update()
    rows = [p for p in app.placements() if getattr(p, "pads", None)]
    groups = defaultdict(list)
    for p in rows:
        groups[_group_key(p)].append(p)
    same = max(groups.values(), key=len)
    assert len(same) >= 2
    a, b = same[0], same[1]
    c = next(p for p in rows if _group_key(p) != _group_key(a))
    assert _group_key(a) == _group_key(b)
    assert _group_key(a) != _group_key(c)
    a.refdes = "U8S"
    c.refdes = "U8S"
    assert _group_key(a) != _group_key(c)
    app._on_screen = lambda item: True
    members = app._group_members(a)
    assert a in members and b in members
    assert c not in members
    cx, cy = app._mm_to_canvas(a.x, a.y)
    app._on_move(_Evt(int(cx), int(cy)))
    app.root.update()
    n = len(app.canvas.find_withtag("hover"))
    one = 1 + (2 if len(a.pads) >= 2 else 0)
    assert n >= one + 1
    app._on_screen = lambda item, _a=a: item is _a
    assert app._group_members(a) == [a]
    app.root.destroy()


def test_ocr_zoom_boxes_nearby_components():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow

    app = CadApp(SAMPLES)
    app.root.update()
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    rects = [i for i in dlg.view.find_all() if dlg.view.type(i) == "rectangle"]
    assert len(rects) >= 3
    dlg.win.destroy()
    app.root.destroy()


def test_grab_coords_skips_pipeline_when_loaded():
    from gerber_ocr import desktop
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    with patch.object(desktop, "run_pipeline") as rp:
        app.grab_coords()
        rp.assert_not_called()
    assert app.show_markers
    app.root.destroy()


def test_recognize_returns_before_pipeline_finishes():
    from gerber_ocr import desktop
    from gerber_ocr.desktop import CadApp

    gate = {"go": False}

    def fake_pipeline(*_a, **k):
        deadline = time.time() + 3
        while not gate["go"] and time.time() < deadline:
            time.sleep(0.01)
        return app.result

    app = CadApp(SAMPLES)
    app.root.update()
    with patch.object(desktop, "run_pipeline", fake_pipeline):
        t0 = time.perf_counter()
        app.recognize()
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.2
        assert app._busy
        app._on_move(_Evt(200, 180))
        app.root.update()
        gate["go"] = True
        deadline = time.time() + 3
        while app._busy and time.time() < deadline:
            app.root.update()
            time.sleep(0.02)
        assert not app._busy
        assert app.ocr_dlg is not None
        assert app.ocr_dlg.win.winfo_exists()
        app.ocr_dlg.win.destroy()
    app.root.destroy()


def test_highlight_pans_without_replacing_photo():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    photo = app.tk_board
    item = app.placements()[0]
    app.highlight(item.x, item.y, index=0)
    app.root.update()
    assert app.tk_board is photo
    assert app.canvas.find_withtag("hl")
    app.root.destroy()
