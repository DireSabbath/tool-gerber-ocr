import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from gerber_ocr.view_layers import build_view_layers, stub_board_image

GERBER_HEAD = "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,0.2*%\nD10*\nX0Y0D03*\nM02*\n"


def test_import_browse_uses_folder_dialog_not_native_filter():
    from gerber_ocr import desktop

    src = Path(desktop.__file__).read_text(encoding="utf-8")
    i = src.find("def _browse")
    j = src.find("def _go_typed_path")
    body = src[i:j]
    assert "askopenfilenames" not in body
    assert "askdirectory" in body
    assert "*.*" not in body


def test_build_view_layers_without_full_masks_is_fast(tmp_path):
    files = []
    for i in range(40):
        path = tmp_path / ("L%02d.gbr" % i)
        path.write_text(GERBER_HEAD, encoding="ascii")
        files.append(str(path))
    t0 = time.perf_counter()
    layers, origin, ppm = build_view_layers(files, dpi=180, full_masks=False)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.8, elapsed
    gerbers = [L for L in layers if L.kind == "gerber"]
    assert len(gerbers) == 40
    assert all(L.parsed is not None for L in gerbers)
    assert all(L.mask is None for L in gerbers)
    img, ppm2 = stub_board_image(origin, ppm, max_edge=256)
    assert img.size[0] <= 256 and img.size[1] <= 256
    assert ppm2 > 0


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_load_keeps_crosshair_moving(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.load_job import parse_import_path as real_parse

    gbr = tmp_path / "slow.gbr"
    gbr.write_text(GERBER_HEAD, encoding="ascii")

    def slow_parse(path, *, pick_dxf=None):
        time.sleep(0.25)
        return real_parse(path, pick_dxf=pick_dxf)

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    with patch("gerber_ocr.desktop.parse_import_path", slow_parse):
        app = CadApp(tmp_path)
        app.root.update_idletasks()
        app.files = [str(gbr)]
        app.layer_name = "slow"
        app._render_layers(do_ocr=False)
        assert app._load_busy
        hud = app._load_hud
        assert hud is not None
        assert hud.cget("text") == "\u6587\u4ef6\u52a0\u8f7d\u4e2d" or "\u89e3\u6790" in hud.cget("text")
        app._on_move(_Evt(320, 210))
        assert app.cross == (320, 210)
        hy = app.canvas.coords(app._id_h)[1]
        assert abs(hy - 210) < 1.5
        t0 = time.perf_counter()
        for i in range(12):
            app._on_move(_Evt(320 + i, 210))
        move_ms = (time.perf_counter() - t0) * 1000
        assert move_ms < 80, move_ms
        app._wait_load()
        assert app.board_image is not None
        assert app._load_busy is False
        app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_paint_load_hud_does_not_call_root_update(tmp_path):
    from gerber_ocr.desktop import CadApp

    app = CadApp(tmp_path)
    app.root.update_idletasks()
    calls = {"n": 0}
    real = app.root.update

    def wrapped(*a, **k):
        calls["n"] += 1
        return real(*a, **k)

    app.root.update = wrapped
    app._paint_load_hud("\u6587\u4ef6\u52a0\u8f7d\u4e2d")
    assert calls["n"] == 0
    assert app._load_hud.cget("text") == "\u6587\u4ef6\u52a0\u8f7d\u4e2d"
    app.root.destroy()
