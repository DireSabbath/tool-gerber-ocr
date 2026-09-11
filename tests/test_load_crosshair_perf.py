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
        app._force_async_load = True
        app._render_layers(do_ocr=False)
        assert app._load_busy
        hud = app._load_hud
        assert hud is not None
        assert hud.cget("text") == "\u6587\u4ef6\u52a0\u8f7d\u4e2d" or "\u89e3\u6790" in hud.cget("text")
        app._on_move(_Evt(320, 210))
        assert app.cross == (320, 210)
        hy = app.canvas.coords(app._id_h)[1]
        assert abs(hy - 210) < 1.5
        assert app._hair_h is None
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

def test_finish_loaded_does_not_assemble_on_ui_thread():
    from gerber_ocr import desktop

    src = Path(desktop.__file__).read_text(encoding="utf-8")
    i = src.find("def _finish_loaded")
    j = src.find("def _apply_loaded")
    body = src[i:j]
    assert "assemble_loaded_job" not in body
    assert "_start_assemble" in body
    k = src.find("def _wait_load")
    m = src.find("def _pump_load")
    wait = src[k:m]
    assert "update(" not in wait
    assert "update_idletasks" not in wait
    n = src.find("def _render_layers")
    o = src.find("def _index_pad_shapes")
    render = src[n:o]
    assert "gerber-load" in render
    assert "assemble_loaded_job" in render


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_assemble_keeps_crosshair_moving(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.load_job import assemble_loaded_job as real_assemble

    gbr = tmp_path / "board.gbr"
    gbr.write_text(GERBER_HEAD, encoding="ascii")

    def slow_assemble(*a, **k):
        time.sleep(0.35)
        return real_assemble(*a, **k)

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    with patch("gerber_ocr.desktop.assemble_loaded_job", slow_assemble):
        app = CadApp(tmp_path)
        app.root.update_idletasks()
        app.files = [str(gbr)]
        app.layer_name = "slow"
        app._force_async_load = True
        app._render_layers(do_ocr=False)
        assert app._load_busy
        t0 = time.monotonic()
        moved = 0
        while app._load_busy and time.monotonic() - t0 < 4.0:
            app._pump_load()
            app._on_move(_Evt(300 + moved, 180 + (moved % 5)))
            assert app.cross[0] == 300 + moved
            hy = app.canvas.coords(app._id_h)[1]
            assert abs(hy - (180 + (moved % 5))) < 1.5
            moved += 1
            if moved >= 8:
                break
            time.sleep(0.02)
        assert moved >= 8, moved
        hud_txt = str(app._load_hud.cget("text"))
        assert hud_txt == "\u6587\u4ef6\u52a0\u8f7d\u4e2d" or "\u89e3\u6790" in hud_txt or "\u51c6\u5907" in hud_txt
        app._wait_load()
        assert app.board_image is not None
        t1 = time.perf_counter()
        for i in range(40):
            app._on_move(_Evt(240 + i, 190))
        move_ms = (time.perf_counter() - t1) * 1000
        assert move_ms < 80, move_ms
        assert abs(app.canvas.coords(app._id_h)[1] - 190) < 1.5
        app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_import_dialog_refresh_large_dir_is_fast(tmp_path):
    import tkinter as tk
    from gerber_ocr.desktop import ImportDialog

    for i in range(600):
        (tmp_path / ("L%03d.gbr" % i)).write_text(GERBER_HEAD, encoding="ascii")
    (tmp_path / "sub").mkdir()
    tk_root = tk.Tk()
    tk_root.withdraw()

    class App:
        pass

    app = App()
    app.samples_root = tmp_path
    app.root = tk_root
    dlg = ImportDialog.__new__(ImportDialog)
    dlg.app = app
    dlg.folder = tmp_path
    dlg.win = tk.Toplevel(tk_root)
    dlg.listbox = tk.Listbox(dlg.win)
    dlg.listbox.pack()
    dlg.path_var = tk.StringVar(value=str(tmp_path))
    t0 = time.perf_counter()
    dlg._refresh()
    elapsed = time.perf_counter() - t0
    names = list(dlg.listbox.get(0, tk.END))
    assert elapsed < 0.35, elapsed
    assert ".." in names
    assert "[DIR] sub" in names
    assert sum(1 for n in names if n.endswith(".gbr")) == 600
    tk_root.destroy()

@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
@pytest.mark.gerber_data
def test_crosshair_after_ds2_load_is_cheap():
    from gerber_ocr.desktop import CadApp

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    app = CadApp(Path("/workspace"))
    app.root.update_idletasks()
    assert app._load_busy is False
    assert len(app.placements()) >= 400
    t0 = time.perf_counter()
    for i in range(50):
        app._on_move(_Evt(220 + i, 200))
    move_ms = (time.perf_counter() - t0) * 1000
    assert move_ms < 40, move_ms
    assert abs(app.canvas.coords(app._id_h)[1] - 200) < 1.5
    assert app._hair_h is None
    app.root.destroy()


def test_sync_cross_uses_full_canvas_line_not_overlay_frames():
    from gerber_ocr import desktop, viewer_tools

    src = Path(desktop.__file__).read_text(encoding="utf-8")
    body = src[src.find("def _sync_cross") : src.find("def _on_configure")]
    assert "_hair_h.place" not in body
    assert "0, iy, w, iy" in body
    assert "ix, 0, ix, h" in body
    chrome = src[src.find("def _ensure_chrome") : src.find("def _sync_cross")]
    assert "tk.Canvas(self.canvas" not in chrome
    assert "tk.Frame" not in chrome
    assert "create_line" in chrome
    assert 'state="hidden"' not in chrome
    tools = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    i = tools.find("def _draw_cross")
    j = tools.find("def _paint_mq")
    dual = tools[i:j]
    assert "hair_h" not in dual
    assert "place(" not in dual
    assert "0, y, w, y" in dual
    assert "x, 0, x, h" in dual
    assert "_bind_dual_hair" not in tools


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_canvas_motion_follow_with_labels_is_cheap():
    from gerber_ocr.desktop import CadApp

    app = CadApp(Path("/workspace"))
    app.root.update_idletasks()
    app.grab_coords()
    app.root.update()
    assert len(app.canvas.find_withtag("labels")) >= 50
    app.root.deiconify()
    app.root.update()
    times = []
    for i in range(40):
        t0 = time.perf_counter()
        app.canvas.event_generate("<Motion>", x=220 + i, y=200)
        app.root.update()
        times.append((time.perf_counter() - t0) * 1000)
    per = sum(times) / len(times)
    assert per < 12.0, per
    assert max(times) < 40.0, max(times)
    assert abs(app.cross[1] - 200) < 1.5
    hy = app.canvas.coords(app._id_h)
    vx = app.canvas.coords(app._id_v)
    assert abs(hy[1] - 200) < 1.5
    assert abs(vx[0] - 259) < 1.5
    assert hy[2] > hy[0] + 10
    assert app._hair_h is None
    app.root.destroy()


def test_layer_panel_add_uses_import_dialog_not_native_filter():
    from gerber_ocr import layer_panel

    src = Path(layer_panel.__file__).read_text(encoding="utf-8")
    assert "askopenfilenames" not in src
    assert "ImportDialog" in src
    assert "添加层" in src


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_hair_is_full_span_canvas_line_not_overlay():
    from gerber_ocr.desktop import CadApp

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    app = CadApp(Path("/workspace"))
    app.root.update()
    app._on_move(_Evt(240, 180))
    app.root.update()
    assert app._hair_h is None
    hy = app.canvas.coords(app._id_h)
    vx = app.canvas.coords(app._id_v)
    assert abs(hy[1] - 180) < 1.5
    assert abs(hy[0]) < 1.5
    assert hy[2] > hy[0] + 10
    assert abs(vx[0] - 240) < 1.5
    assert vx[3] > vx[1] + 10
    assert str(app.canvas.itemcget(app._id_h, "fill")).lower() == "#f2e14a"
    assert str(app.canvas.itemcget(app._id_h, "width")) in ("1", "1.0")
    kids = [w for w in app.canvas.winfo_children() if str(w.cget("bg")).lower() == "#f2e14a"]
    assert kids == []
    app.root.destroy()
