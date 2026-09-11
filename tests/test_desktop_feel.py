import os
import tkinter as tk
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
    assert app._hair_h is None
    hy = app.canvas.coords(app._id_h)
    assert abs(hy[1] - 220) < 1.5
    assert hy[2] > hy[0] + 10
    app.root.destroy()


def test_pan_keeps_viewport_photo_small():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    assert app.tk_board.width() <= cw + 24
    assert app.tk_board.height() <= ch + 24
    app._pan_start(_Evt(100, 120))
    app._pan_move(_Evt(160, 150))
    app.root.update()
    assert app.tk_board.width() <= cw + 24
    assert app.tk_board.height() <= ch + 24
    app.root.destroy()


def test_mousemove_does_not_paint_boxes():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app._on_move(_Evt(int(cx), int(cy)))
    app.root.update()
    assert not app.canvas.find_withtag("boxed")
    assert not app.canvas.find_withtag("hover")
    app.root.destroy()


def _left_drag(app, x0, y0, x1, y1):
    app.canvas.event_generate("<ButtonPress-1>", x=int(x0), y=int(y0))
    app.canvas.event_generate("<B1-Motion>", x=int(x1), y=int(y1))
    app.canvas.event_generate("<ButtonRelease-1>", x=int(x1), y=int(y1))
    app.root.update()


def test_left_drag_boxes_only_parts_in_rect():
    from gerber_ocr.desktop import CadApp, _group_key

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    two = [p for p in rows if getattr(p, "pads", None) and p.pad_count == 2]
    assert len(two) >= 2
    a = two[0]
    b = min(two[1:], key=lambda p: (p.x - a.x) ** 2 + (p.y - a.y) ** 2)
    c = next(p for p in rows if _group_key(p) != _group_key(a) and abs(p.x - a.x) + abs(p.y - a.y) > 8)
    ax, ay = app._mm_to_canvas(a.x, a.y)
    bx, by = app._mm_to_canvas(b.x, b.y)
    x0, x1 = min(ax, bx) - 12, max(ax, bx) + 12
    y0, y1 = min(ay, by) - 12, max(ay, by) + 12
    _left_drag(app, x0, y0, x1, y1)
    boxed_idx = set(app._boxed)
    assert rows.index(a) in boxed_idx
    assert boxed_idx
    assert rows.index(c) not in boxed_idx
    assert app.canvas.find_withtag("boxed")
    assert app.canvas.find_withtag("invert")
    assert app._invert_photos
    assert app._select_mm is not None
    app._on_move(_Evt(int(ax) + 80, int(ay) + 80))
    app.root.update()
    assert set(app._boxed) == boxed_idx
    assert app.canvas.find_withtag("invert")
    app.root.destroy()


def test_right_drag_boxes_parts_like_demo():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app.canvas.event_generate("<ButtonPress-3>", x=int(cx) - 40, y=int(cy) - 40)
    app.canvas.event_generate("<B3-Motion>", x=int(cx) + 40, y=int(cy) + 40)
    app.canvas.event_generate("<ButtonRelease-3>", x=int(cx) + 40, y=int(cy) + 40)
    app.root.update()
    assert app._boxed
    assert app.canvas.find_withtag("boxed") or app.canvas.find_withtag("invert")
    app.root.destroy()


def test_right_click_without_drag_does_not_box():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app.canvas.event_generate("<ButtonPress-3>", x=int(cx), y=int(cy))
    app.canvas.event_generate("<ButtonRelease-3>", x=int(cx) + 1, y=int(cy) + 1)
    app.root.update()
    assert app._boxed == []
    app.root.destroy()


def test_tiny_left_click_selects_and_empty_click_clears_boxes():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    _left_drag(app, cx - 30, cy - 30, cx + 30, cy + 30)
    assert app._boxed
    assert app.canvas.find_withtag("boxed")
    assert app.canvas.find_withtag("invert")
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx), y=int(cy))
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 1, y=int(cy) + 1)
    app.root.update()
    assert app._boxed
    assert app.ocr_dlg is not None
    assert app.ocr_dlg.win.winfo_exists()
    app.ocr_dlg.win.destroy()
    app._nearest_index = lambda *a, **k: None
    app.canvas.event_generate("<ButtonPress-1>", x=8, y=8)
    app.canvas.event_generate("<ButtonRelease-1>", x=9, y=9)
    app.root.update()
    assert app._boxed == []
    assert app._sel_i is None
    assert app._select_mm is None
    assert not app.canvas.find_withtag("boxed")
    assert not app.canvas.find_withtag("invert")
    app.root.destroy()


def test_grab_coords_then_marquee_inverts_pads():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx) - 28, y=int(cy) - 28)
    app.canvas.event_generate("<B1-Motion>", x=int(cx) + 28, y=int(cy) + 28)
    app.root.update()
    assert app.canvas.find_withtag("marquee")
    assert app.canvas.find_withtag("marquee_invert")
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 28, y=int(cy) + 28)
    app.root.update()
    assert app._boxed
    assert app.canvas.find_withtag("invert")
    fills = [
        app.canvas.itemcget(i, "fill")
        for i in app.canvas.find_withtag("invert")
        if app.canvas.type(i) == "polygon"
    ]
    assert any(f.lower() in ("#ffffff", "white") for f in fills) or app._invert_photos
    app.root.event_generate("<Escape>")
    app.root.update()
    assert app._boxed == []
    assert not app.canvas.find_withtag("invert")
    app.root.destroy()


def test_highlight_does_not_latch_white_group_boxes():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = app.placements()[0]
    app.highlight(item.x, item.y, index=0)
    app.root.update()
    assert app.canvas.find_withtag("hl")
    assert not app.canvas.find_withtag("boxed")
    app.root.destroy()


def test_ocr_zoom_boxes_nearby_components():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow

    app = CadApp(SAMPLES)
    app.root.update()
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    reds = []
    full = []
    short = []
    for i in dlg.view.find_all():
        kind = dlg.view.type(i)
        if kind in ("rectangle", "polygon"):
            try:
                if str(dlg.view.itemcget(i, "outline")).lower() in ("#ff4040", "red"):
                    reds.append(i)
            except tk.TclError:
                pass
        if kind != "line":
            continue
        coords = [float(x) for x in dlg.view.coords(i)]
        if len(coords) < 4:
            continue
        span = max(abs(coords[2] - coords[0]), abs(coords[3] - coords[1]))
        if span >= 400:
            full.append(i)
        elif span >= 6:
            short.append(i)
    assert reds, "current pad should be a red outline"
    assert not full, "demo OCR uses a small plus, not a window-filling cross"
    assert len(short) >= 2
    assert dlg.size_scale.winfo_manager() == ""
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


def test_highlight_pans_and_keeps_viewport_small():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    item = app.placements()[0]
    app.highlight(item.x, item.y, index=0)
    app.root.update()
    assert app.canvas.find_withtag("hl")
    assert app.tk_board.width() <= cw + 24
    assert app.tk_board.height() <= ch + 24
    app.root.destroy()


def test_shift_toggle_select_all_and_pad_undo(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.archive import dump_archive, load_archive

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    assert len(rows) >= 10
    i = next(n for n, p in enumerate(rows) if getattr(p, "pads", None))
    app._toggle_index(i)
    assert i in app._boxed
    app._toggle_index(i)
    assert i not in app._boxed
    app._select_all()
    assert len(app._boxed) == len(rows)
    before = len(rows[i].pads)
    app._boxed = [i]
    app._pad_sel = [(i, 0)]
    app._delete_selected_pads()
    assert len(app.placements()[i].pads) == before - 1
    app._undo_pads()
    assert len(app.placements()[i].pads) == before
    app.origin_mm = (1.5, 2.5)
    app.cross = (10, 10)
    app.refresh_demo_status()
    assert "相对坐标" in app._rel_lbl.cget("text")
    assert "基准（1.500,2.500）" in app._rel_lbl.cget("text")
    path = dump_archive(
        tmp_path / "a.kcjson",
        files=app.files,
        placements=app.placements()[:3],
        origin_mm=app.origin_mm,
        layer_name=app.layer_name,
    )
    data = load_archive(path)
    assert len(data["placements"]) == 3
    assert app.root.title() == "Gerber 位号识别"
    app.root.destroy()


def test_toolbar_and_marks_are_mapped():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app._sel_pad_lbl is not None
    assert "已选焊盘" in app._sel_pad_lbl.cget("text")
    assert "已选元件" in app._sel_comp_lbl.cget("text")
    assert any(m["name"] == "Mark1" for m in app._marks)
    assert any(m["name"] == "拼板1" for m in app._marks)
    names = [L.name for L in app.view_layers]
    assert names
    app.root.destroy()

def test_grab_from_selection_counts_boxed_only():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    assert len(rows) >= 8
    app._boxed = [0, 1, 2]
    app.grab_from_selection()
    assert app._extracted == {0, 1, 2}
    assert "3" in app.count_lbl.cget("text")
    app.grab_coords()
    assert app._extracted is None
    app.root.destroy()


def test_teach_any_angle_boxes_similar_footprints():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    two = [i for i, p in enumerate(rows) if getattr(p, "pads", None) and p.pad_count == 2]
    assert len(two) >= 3
    app._boxed = [two[0]]
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo"):
        app.teach_any_angle()
    assert two[0] in app._boxed
    assert len(app._boxed) >= 2
    seed = rows[two[0]]
    seed.extra = dict(getattr(seed, "extra", None) or {})
    seed.extra["machine"] = "1-yg200"
    seed.extra["feeder"] = "8mm"
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo"):
        app.teach_any_angle()
    hit = next(i for i in app._boxed if i != two[0])
    assert rows[hit].extra.get("machine") == "1-yg200"
    assert rows[hit].extra.get("feeder") == "8mm"
    app.root.destroy()


def test_locked_layer_skips_marquee():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None) and p.pad_count == 2)
    app.view_layers[app._layer_sel].selectable = False
    cx, cy = app._mm_to_canvas(item.x, item.y)
    _left_drag(app, cx - 20, cy - 20, cx + 20, cy + 20)
    assert app._boxed == []
    app.view_layers[app._layer_sel].selectable = True
    cx, cy = app._mm_to_canvas(item.x, item.y)
    _left_drag(app, cx - 20, cy - 20, cx + 20, cy + 20)
    assert app._boxed
    app.root.destroy()

def test_invert_same_kind_and_empty_refdes():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    n = len(rows)
    assert n >= 8
    app._boxed = [0]
    app._invert_boxed()
    assert 0 not in app._boxed
    assert len(app._boxed) == n - 1
    two = [i for i, p in enumerate(rows) if getattr(p, "pads", None) and p.pad_count == 2]
    app._sel_i = two[0]
    app._boxed = [two[0]]
    app._select_same_kind()
    assert two[0] in app._boxed
    assert len(app._boxed) >= 2
    assert "已选同类" in app._load_hud.cget("text")
    name = rows[0].refdes
    rows[1].refdes = name
    app._mark_duplicate_refdes()
    assert 0 in app._boxed and 1 in app._boxed
    assert "重复位号" in app._load_hud.cget("text")
    rows[3].refdes = ""
    before = len(app.placements())
    app._delete_empty_refdes()
    assert len(app.placements()) == before - 1
    assert "已删除空位号" in app._load_hud.cget("text")
    app._sel_i = 0
    app._boxed = [0, 1] if len(app.placements()) > 1 else [0]
    w0 = app.placements()[0].width
    app._copy_size_from_seed()
    assert "已同宽高" in app._load_hud.cget("text")
    assert app.placements()[0].width == w0
    app.root.destroy()

def test_locator_status_and_block_copy():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    app._sel_i = 0
    app.refresh_demo_status()
    assert "元件定位" in app._status_meta.cget("text")
    before = len(app.placements())
    app._boxed = [0]
    app._arr_px.set("5")
    app._arr_nx.set("2")
    app._confirm_block_copy()
    assert len(app.placements()) == before + 1
    assert "已块复制" in app._load_hud.cget("text")
    app.root.destroy()


def test_graphics_and_components_select_independently():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    assert rows
    app._clear_boxed()
    app._select_all_graphics()
    assert app._pad_sel
    assert app._boxed == []
    assert "已选焊盘" in app._sel_pad_lbl.cget("text")
    n_pad = int(app._sel_pad_lbl.cget("text").split(":")[-1])
    assert n_pad == len(app._pad_sel)
    app._invert_graphics()
    assert app._pad_sel == []
    app._select_all_components()
    assert len(app._boxed) == len(rows)
    app.set_coord_mode("abs")
    app.origin_mm = (1.0, 2.0)
    app.refresh_demo_status()
    assert "绝对坐标" in app._rel_lbl.cget("text")
    app.set_coord_mode("rel")
    app.refresh_demo_status()
    assert "相对坐标" in app._rel_lbl.cget("text")
    app._select_same_station()
    gerber = next(L for L in app.view_layers if L.kind == "gerber")
    before = bool(gerber.positive)
    app.layer_panel._toggle_positive(app.view_layers.index(gerber))
    assert gerber.positive is (not before)
    app.root.destroy()


def test_graphic_marquee_mode_leaves_components():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    app._boxed = [0]
    app._sel_kind = "graphic"
    item = next(p for p in rows if getattr(p, "pads", None) and p.pad_count == 2)
    cx, cy = app._mm_to_canvas(item.x, item.y)
    _left_drag(app, cx - 20, cy - 20, cx + 20, cy + 20)
    assert 0 in app._boxed
    assert app._pad_sel
    app.root.destroy()


def test_move_step_nudges_selected_component():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    assert app.placements()
    app._boxed = [0]
    x0 = app.placements()[0].x
    app.set_move_step(0.01)
    app._nudge_selected(1, 0)
    assert abs(app.placements()[0].x - (x0 + 0.01)) < 1e-9
    app.root.destroy()


def test_front_back_window_has_dual_views():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    assert win is not None
    canvases = []

    def walk(w):
        if w.winfo_class() == "Canvas":
            canvases.append(w)
        for c in w.winfo_children():
            walk(c)

    walk(win)
    assert len(canvases) >= 2
    blob = []
    def texts(w):
        try:
            blob.append(str(w.cget("text")))
        except tk.TclError:
            pass
        for c in w.winfo_children():
            texts(c)
    texts(win)
    joined = " ".join(blob)
    assert "主视图" in joined or "正反拼板" in joined
    win.destroy()
    app.root.destroy()


def test_boxed_pair_shows_measure():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    assert len(app.placements()) >= 2
    app._boxed = [0, 1]
    app.refresh_demo_status()
    txt = app._status_meta.cget("text")
    assert "测距" in txt or "中心" in txt
    app.root.destroy()


def test_cross_lock_and_find_component():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    rows = app.placements()
    assert rows
    app.cross = (40, 50)
    app._cross_frozen = True
    app._on_move(_Evt(200, 220))
    assert app.cross == (40, 50)
    app.toggle_cross_lock()
    assert app._cross_frozen is False
    named = next(p for p in rows if (p.refdes or "").strip())
    from unittest.mock import patch
    with patch("gerber_ocr.viewer_tools.simpledialog.askstring", return_value=named.refdes):
        app.find_component()
    assert app._sel_i is not None
    assert rows[app._sel_i].refdes == named.refdes
    app._boxed = [0, 1] if len(rows) > 1 else [0]
    app.jump_to_center()
    assert app.cross
    app.root.destroy()


def test_fill_array_from_tiles_writes_pitch():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement
    from unittest.mock import patch

    app = CadApp(SAMPLES)
    app.root.update()
    pts = []
    for i in range(2):
        for j in range(2):
            for k in range(6):
                pts.append(Placement(
                    f"R{i}{j}{k}", i * 40.0 + k * 1.0, j * 40.0 + 1.0, 0, 1, 1, 1, 1, "geom",
                    pads=[(i * 40.0 + k * 1.0, j * 40.0 + 1.0, 0.4, 0.4)],
                ))
    app.result.placements = pts
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.fill_array_from_tiles()
    info.assert_not_called()
    assert float(app._arr_px.get()) >= 30
    assert "\u5df2\u4ece\u62fc\u5757\u586b\u5165" in app._load_hud.cget("text")
    assert int(app._arr_nx.get()) >= 2
    app.root.destroy()


def test_ctrl_marquee_selects_components_only():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    item = next(p for p in rows if getattr(p, "pads", None) and p.pad_count == 2)
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app._pad_sel = [(0, 0)]
    app._boxed = []
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx) - 24, y=int(cy) - 24, state=4)
    app.canvas.event_generate("<B1-Motion>", x=int(cx) + 24, y=int(cy) + 24, state=4)
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 24, y=int(cy) + 24, state=4)
    app.root.update()
    assert app._boxed, "Ctrl+marquee should select components"
    assert (0, 0) in app._pad_sel
    app.root.destroy()


def test_f10_toggles_array_panel():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert getattr(app, "_arr_hidden", True) is True
    assert not app._arr_box.winfo_ismapped()
    app.root.event_generate("<F10>")
    app.root.update()
    assert app._arr_hidden is False
    assert app._arr_box.winfo_ismapped()
    app.root.event_generate("<F10>")
    app.root.update()
    assert app._arr_hidden is True
    assert not app._arr_box.winfo_ismapped()
    app.root.destroy()


def test_ctrl_click_does_not_steal_origin():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.origin_mm = (0.0, 0.0)
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx), y=int(cy), state=4)
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 1, y=int(cy) + 1, state=4)
    app.root.update()
    assert app.origin_mm == (0.0, 0.0)
    app.root.destroy()


def test_overlay_f9_two_point_align():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    layer.offset_x = 0.0
    layer.offset_y = 0.0
    x0 = app.placements()[0].x if app.placements() else None
    app.cross = (10, 20)

    def _mm(cx, cy):
        if (cx, cy) == (10, 20):
            return (1.0, 2.0)
        return (4.0, 6.0)

    app._canvas_to_mm = _mm
    app._teach_at_cross()
    assert app._overlay_align_src == (1.0, 2.0)
    assert "\u5bf9\u9f50\u70b91" in (app._overlay_align_msg or "")
    app.cross = (30, 40)
    app._teach_at_cross()
    assert app._overlay_align_src is None
    assert app._overlay_align_msg == "\u56fe\u7eb8\u5df2\u5bf9\u9f50"
    ppm = float(app.ppm)
    assert abs(layer.offset_x - 3.0 * ppm) < 1e-6
    assert abs(layer.offset_y + 4.0 * ppm) < 1e-6
    if x0 is not None:
        assert abs(app.placements()[0].x - x0) < 1e-9
    layer.selectable = True
    app.root.destroy()


def test_overlay_arrow_nudges_offset():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    layer.offset_x = 0.0
    layer.offset_y = 0.0
    app._boxed = []
    app._sel_i = None
    app.set_move_step(0.01)
    app._on_arrow(0, 0, 1, 0)
    assert abs(layer.offset_x - 0.01 * float(app.ppm)) < 1e-6
    app.root.destroy()


def test_dual_marquee_selects_components():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.update_idletasks()
    app.root.update()
    win = app._dual_win
    assert win is not None
    views = getattr(app, "_dual_views", None)
    assert views
    hits = app._dual_select_rect(views[0], 0, 0, 20000, 20000)
    assert len(hits) >= 2
    assert app._boxed == hits
    win.destroy()
    app.root.destroy()


def test_rebuild_keeps_overlay_offset():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    key = layer.key
    layer.offset_x = 6.0
    layer.offset_y = -4.0
    layer.angle = 12.0
    layer.selectable = False
    app._rebuild_view_layers(keep_settings=True)
    got = next(L for L in app.view_layers if L.key == key)
    assert abs(got.offset_x - 6.0) < 1e-9
    assert abs(got.offset_y + 4.0) < 1e-9
    assert abs(got.angle - 12.0) < 1e-9
    assert got.selectable is False
    app.root.destroy()


def test_overlay_f9_rotation_pair():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    layer.angle = 0.0
    app.cross = (10, 20)

    def _mm(cx, cy):
        return {
            (10, 20): (1.0, 2.0),
            (30, 40): (4.0, 6.0),
            (1, 1): (5.0, 6.0),
            (2, 2): (4.0, 7.0),
        }.get((cx, cy), (0.0, 0.0))

    app._canvas_to_mm = _mm
    app._teach_at_cross()
    app.cross = (30, 40)
    app._teach_at_cross()
    assert app._overlay_align_msg == "\u56fe\u7eb8\u5df2\u5bf9\u9f50"
    assert app._overlay_align_origin == (4.0, 6.0)
    app.cross = (1, 1)
    app._teach_at_cross()
    assert "\u65cb\u8f6c\u70b91" in (app._overlay_align_msg or "")
    app.cross = (2, 2)
    app._teach_at_cross()
    assert app._overlay_align_msg == "\u56fe\u7eb8\u5df2\u65cb\u8f6c\u5bf9\u9f50"
    assert app._overlay_align_done is True
    ang = float(layer.angle) % 360.0
    assert min(abs(ang - 90.0), abs(ang - 270.0)) < 1e-4
    app.root.destroy()


def test_copy_coords_clip_writes_tsv():
    from gerber_ocr.desktop import CadApp
    from unittest.mock import patch

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app._boxed = [0]
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.copy_coords_clip()
    info.assert_not_called()
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "已复制到剪贴板" in hud.cget("text")
    clip = app.root.clipboard_get()
    assert "X(mm)" in clip
    assert app.placements()[0].refdes in clip
    assert "1-yg200" in clip
    app.root.destroy()


def test_dual_back_view_uses_own_items():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    views = app._dual_views
    front, back = views[0]["items"], views[1]["items"]
    assert front is not back
    assert abs(float(front[0].x) - float(back[0].x)) > 1.0
    hits = app._dual_select_rect(views[1], 0, 0, 20000, 20000)
    n = len(hits)
    assert n >= 2
    assert 0 in hits
    back[0].x += 1_000_000.0
    hits2 = app._dual_select_rect(views[1], 0, 0, 20000, 20000)
    assert 0 not in hits2
    assert len(hits2) == n - 1
    win.destroy()
    app.root.destroy()


def test_hires_viewport_keeps_overlay_offset():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.view_layers import ViewLayer
    import numpy as np

    app = CadApp(SAMPLES)
    app.root.update()
    gerber = next(L for L in app.view_layers if L.kind == "gerber" and L.mask is not None)
    h, w = gerber.mask.shape
    blob = np.zeros((h, w), dtype=bool)
    blob[4:10, 4:12] = True
    overlay = ViewLayer(
        "ov", "ov.png", "gerber", (20, 255, 20), mask=blob, offset_x=16, selectable=False
    )
    app.view_layers.insert(1, overlay)
    app._apply_composed_board()
    app.view_zoom = 4.0
    app.pan = [0.0, 0.0]
    shown, _x, _y = app._make_viewport(hires=True)
    arr = np.array(shown)
    ov = np.array((20, 255, 20))
    assert bool(np.any(np.all(np.abs(arr.astype(int) - ov) < 8, axis=2)))
    app.root.destroy()


def test_compass_click_nudges_selected():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    app._draw_compass()
    rows = app.placements()
    assert rows
    i = 0
    x0 = rows[i].x
    app._boxed = [i]
    app._sel_i = i
    app.set_move_step(0.01)
    hit = app._compass_dir(*app._compass_pts[0][:2])
    assert hit == (1, 0)
    app._pointer_press(_Evt(int(app._compass_pts[0][0]), int(app._compass_pts[0][1])))
    app._pointer_release(_Evt(int(app._compass_pts[0][0]), int(app._compass_pts[0][1])))
    assert abs(rows[i].x - (x0 + 0.01)) < 1e-6
    app.root.destroy()


def test_apply_front_back_writes_both_sides():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    n = len(app.placements())
    app.open_front_back()
    app.root.update()
    views = app._dual_views
    back = views[1]["items"]
    back[0].x += 1.25
    app._boxed = [0]
    app._dual_active = views[1]
    x_before = back[0].x
    step = app.move_step_mm()
    # arrow binding is on the dual window; call the same shift the binding uses
    from gerber_ocr.packages import shift_item
    shift_item(back[0], 0 * step, 0)
    app.apply_front_back()
    rows = app.placements()
    assert len(rows) == n * 2
    assert abs(rows[n].x - x_before) < 1e-9
    lw = getattr(app, "_list_win", None)
    assert lw is not None
    lb = getattr(app, "_list_box", None)
    assert lb is not None
    assert lb.size() == n * 2
    assert "1-yg200" in lb.get(0)
    assert "A\u5de5\u4f5c\u53f0" in lb.get(0)
    assert "TYPE-201" in lb.get(0)
    assert "B\u5de5\u4f5c\u53f0" in lb.get(n)
    assert "\u8d34\u88c5\u70b9\u6570" in app._list_count_lbl.cget("text")
    lw.destroy()
    app._dual_win.destroy()
    app.root.destroy()


def test_geom_hud_shows_sample_and_select_all_pads():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app._sel_i = 1
    app.refresh_demo_status()
    cap = app.layer_lbl.cget("text")
    assert "\u51e0\u4f55\u5339\u914d" in cap
    assert "\u542b\u6837\u54c1" in cap
    assert "\u6837\u54c12\u56fe\u5143" in cap
    assert "\u5bb9\u5dee1" in cap
    app._select_all_graphics()
    txt = app._sel_pad_lbl.cget("text")
    assert "\u5df2\u9009\u710a\u76d8" in txt
    assert "\u5df2\u5168\u9009" in txt
    assert int(txt.split(":")[-1]) == len(app._pad_sel)
    app.root.destroy()


def test_teach_any_angle_opens_inspect():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    two = [i for i, p in enumerate(rows) if getattr(p, "pads", None) and p.pad_count == 2]
    app._boxed = [two[0]]
    app.teach_any_angle()
    assert "已任意角度示教" in app._load_hud.cget("text")
    win = getattr(app, "_teach_win", None)
    assert win is not None
    kids = [c for c in win.winfo_children() if c.winfo_class() == "Label"]
    assert any("\u68c0\u67e5\u7ed3\u679c" in c.cget("text") for c in kids)
    lb = next(c for c in win.winfo_children() if c.winfo_class() == "Listbox")
    lines = [lb.get(i) for i in range(lb.size())]
    assert lines
    win.destroy()
    app.root.destroy()


def test_teach_inspect_empty_pad_uses_demo_phrase():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement

    app = CadApp(SAMPLES)
    app.root.update()
    app.result.placements.append(
        Placement("QB16", 0.0, 0.0, 0, 0, 0, 0, 1, "geom", pads=(), library="153")
    )
    app.teach_inspect()
    win = app._teach_win
    lb = next(c for c in win.winfo_children() if c.winfo_class() == "Listbox")
    text = "\n".join(lb.get(i) for i in range(lb.size()))
    assert "\u56e0\u65e0\u6cd5\u7ee7\u7eed\u800c\u672a\u6267\u884c" in text
    assert "153QB16" in text
    assert "1\u9519\u8bef" in text
    assert "\u5143\u4ef6" in text
    win.destroy()
    app.root.destroy()


def test_status_meta_uses_library_no_and_pad_suffix():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    item = app.placements()[0]
    item.library = "1358"
    item.material = "302_000791"
    item.part = "SOIC8"
    item.rotation = 180
    app._sel_i = 0
    app.refresh_demo_status()
    txt = app._status_meta.cget("text")
    assert "\u5e93\u53f7\u7801[1358]" in txt
    assert "\u7269\u6599\u7f16\u7801[302_000791]" in txt
    assert "\u89c4\u683c\u578b\u53f7[SOIC8]" in txt
    assert "\u89c4\u683c\u578b\u53f7[SOIC8]\u89d2\u5ea6" in txt
    assert "\u89d2\u5ea6180\u00b0" in txt
    assert f"\u710a\u76d8{item.pad_count}" in txt
    assert "\u57fa\u51c6\u89d20" in txt
    assert "\u653e\u7f6e\u89d2180" in txt
    extra = dict(getattr(item, "extra", None) or {})
    extra["base_angle"] = 15
    extra["place_angle"] = 45
    item.extra = extra
    app.refresh_demo_status()
    txt = app._status_meta.cget("text")
    assert "\u57fa\u51c6\u89d215" in txt
    assert "\u653e\u7f6e\u89d245" in txt
    app.root.destroy()


def test_import_coords_opens_reconcile_window(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    app = CadApp(SAMPLES)
    app.root.update()
    item = next(p for p in app.placements() if p.refdes)
    csv = tmp_path / "coords.csv"
    csv.write_text(
        "\u4f4d\u53f7,X(mm),Y(mm),\u65cb\u8f6c\n{0},{1:.4f},{2:.4f},0\n".format(
            item.refdes, item.x + 1.25, item.y
        ),
        encoding="utf-8",
    )
    with patch.object(viewer_tools.filedialog, "askopenfilename", return_value=str(csv)):
        app.import_coords()
    win = getattr(app, "_coords_win", None)
    assert win is not None
    labels = [c.cget("text") for c in win.winfo_children() if c.winfo_class() == "Label"]
    assert any("\u5750\u6807\u6838\u5bf9" in t for t in labels)
    assert any("\u5df2\u6838\u5bf9" in t for t in labels)
    assert any("XY" in t and "\u504f\u5dee" in t for t in labels)
    lb = next(c for c in win.winfo_children() if c.winfo_class() == "Listbox")
    lines = [lb.get(i) for i in range(lb.size())]
    blob = "\n".join(lines)
    assert item.refdes in blob
    assert app._boxed
    win.destroy()
    app.root.destroy()


def test_import_coords_ok_when_table_matches(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    app = CadApp(SAMPLES)
    app.root.update()
    rows = [p for p in app.placements() if p.refdes][:3]
    lines = ["\u4f4d\u53f7,X(mm),Y(mm),\u65cb\u8f6c"]
    for p in rows:
        lines.append("{0},{1:.4f},{2:.4f},{3:.4f}".format(p.refdes, p.x, p.y, p.rotation))
    csv = tmp_path / "same.csv"
    csv.write_text("\n".join(lines) + "\n", encoding="utf-8")
    kept = list(app.result.placements)
    app.result.placements = list(rows)
    with patch.object(viewer_tools.filedialog, "askopenfilename", return_value=str(csv)):
        app.import_coords()
    win = app._coords_win
    lb = next(c for c in win.winfo_children() if c.winfo_class() == "Listbox")
    blob = "\n".join(lb.get(i) for i in range(lb.size()))
    assert "\u5168\u90e8\u6838\u5bf9 OK" in blob
    app.result.placements = kept
    win.destroy()
    app.root.destroy()


def test_dwg_without_sidecar_picks_dxf(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    dwg = tmp_path / "board.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    dxf = tmp_path / "saved.dxf"
    dxf.write_text(
        "0\nSECTION\n2\nENTITIES\n0\nTEXT\n8\n0\n10\n1.5\n20\n2.5\n1\nR12\n0\nENDSEC\n0\nEOF\n",
        encoding="ascii",
    )
    app = CadApp(SAMPLES)
    app.root.update()
    titles = []

    def _pick(**kw):
        titles.append(kw.get("title") or "")
        return str(dxf)

    with patch.object(viewer_tools.messagebox, "showinfo") as info, patch.object(
        viewer_tools.filedialog, "askopenfilename", side_effect=_pick
    ):
        app._load_files([str(dwg)], "board")
    info.assert_not_called()
    assert titles and "\u9009\u62e9\u5df2\u53e6\u5b58\u7684 DXF" in titles[0]
    app.root.update()
    assert any(p.refdes == "R12" for p in app.placements())
    names = [L.name for L in app.view_layers]
    assert any("saved.dxf" in n or "board.dwg" in n for n in names)
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u5bfc\u5165 DXF" in hud.cget("text")
    app.root.destroy()


def test_bga_editor_speed_presets_and_reverse_set():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.packages import BGA_KINDS

    assert "\u7b80\u6613\u5012\u88c5\u7247" in BGA_KINDS
    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_bga_editor()
    win = getattr(app, "_bga_win", None)
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() == "Button"]
    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    assert "\u9006\u8bbe\u7f6e" in texts
    assert "\u751f\u4ea7\u7ebf" in labels
    for n in ("20", "40", "60", "80"):
        assert n in texts
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "40")
    btn.invoke()
    app.root.update()
    entries = [w.get() for w in walk(win) if w.winfo_class() == "Entry"]
    assert "40" in entries
    assert any("YSUPLine3-555" in (txt or "") for txt in labels + entries)
    from gerber_ocr.packages import invert_pick_angle
    rev = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u9006\u8bbe\u7f6e")
    before = [w.get() for w in walk(win) if w.winfo_class() == "Entry"]
    rev.invoke()
    app.root.update()
    after = [w.get() for w in walk(win) if w.winfo_class() == "Entry"]
    flipped = False
    for old, new in zip(before, after):
        try:
            if old != new and abs(float(new) - invert_pick_angle(old)) < 1e-6:
                flipped = True
        except ValueError:
            pass
    assert flipped
    win.destroy()
    app.root.destroy()


def test_dual_back_src_uses_gbl_layer():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.view_layers import ViewLayer
    import numpy as np

    app = CadApp(SAMPLES)
    app.root.update()
    gerber = next(L for L in app.view_layers if L.kind == "gerber" and L.mask is not None)
    h, w = gerber.mask.shape
    blob = np.zeros((h, w), dtype=bool)
    blob[3:12, w - 14 : w - 3] = True
    gbl = ViewLayer(
        "gbl",
        "board.gbl",
        "gerber",
        (0, 255, 0),
        mask=blob,
        view_kind="copper",
        path="board.gbl",
    )
    app.view_layers.append(gbl)
    app.open_front_back()
    app.root.update()
    front = np.array(app._dual_views[0]["src"])
    back = np.array(app._dual_views[1]["src"])
    green = np.array((0, 255, 0))
    back_hit = np.any(np.all(np.abs(back.astype(int) - green) < 8, axis=2))
    front_hit = np.any(np.all(np.abs(front.astype(int) - green) < 8, axis=2))
    assert back_hit
    assert not front_hit
    app._dual_win.destroy()
    app.root.destroy()


def test_import_pdf_opens_info_window(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools
    from gerber_ocr.view_layers import ViewLayer
    import numpy as np

    pdf = tmp_path / "map.pdf"
    pdf.write_bytes(
        b"%PDF-1.1\n"
        b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
        b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 2 >>endobj\n"
        b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] >>endobj\n"
        b"trailer<< /Root 1 0 R >>\n%%EOF\n"
    )
    app = CadApp(SAMPLES)
    app.root.update()
    seen = {}

    def fake_add(layers, path, color=(248, 248, 255), page=1):
        layer = ViewLayer(
            str(path), Path(path).name, "gerber", color,
            mask=np.zeros((8, 8), dtype=bool), selectable=False, path=str(path),
        )
        layers.append(layer)
        seen["page"] = page
        return layer

    def confirm():
        win = getattr(app, "_pdf_win", None)
        assert win is not None
        labels = [c.cget("text") for c in win.winfo_children() if c.winfo_class() == "Label"]
        assert any("PDF \u4fe1\u606f" in t for t in labels)
        assert any("\u9875\u6570" in t for t in labels)
        assert any("\u56fe\u6837\u540d" in t for t in labels)
        assert any("\u9519\u8bef\u5185\u5bb9" in t for t in labels)
        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)
        btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u6253\u5f00")
        btn.invoke()

    with patch.object(viewer_tools.filedialog, "askopenfilename", return_value=str(pdf)), patch.object(
        viewer_tools, "add_image_layer", side_effect=fake_add
    ):
        app.root.after(200, confirm)
        app.import_overlay()
    assert seen.get("page") == 1
    assert any((getattr(L, "path", "") or "") == str(pdf) for L in app.view_layers)
    app.root.destroy()


def test_dual_back_independent_from_gbl():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    n_front = len(app.placements())
    app._back_placements = [
        Placement("QB1", 12.0, 8.0, 0, 3, 2, 1, 1, "geom", pads=[(12.0, 8.0, 0.5, 0.5)]),
        Placement("QB2", 16.0, 8.0, 0, 3, 2, 1, 1, "geom", pads=[(16.0, 8.0, 0.5, 0.5)]),
    ]
    app.open_front_back()
    app.root.update()
    views = app._dual_views
    assert views[1]["src_kind"] == "\u72ec\u7acb\u8bc6\u522b"
    assert len(views[0]["items"]) == n_front
    assert len(views[1]["items"]) == 2
    assert {p.refdes for p in views[1]["items"]} == {"QB1", "QB2"}
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_ds2_without_gbl_mirrors_front():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    n = len(app.placements())
    app.open_front_back()
    app.root.update()
    views = app._dual_views
    assert views[1]["src_kind"] == "\u955c\u50cf\u6b63\u9762"
    assert len(views[0]["items"]) == n
    assert len(views[1]["items"]) == n
    app._dual_win.destroy()
    app.root.destroy()


def test_goto_index_opens_ysup_list():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    rows = app.placements()
    assert rows
    rows[0].library = "155"
    rows[0].material = "311000027"
    rows[0].extra = dict(getattr(rows[0], "extra", None) or {})
    rows[0].extra["machine"] = "1-yg200"
    app._sel_i = 0
    app.goto_index()
    app.root.update()
    win = getattr(app, "_list_win", None)
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    buttons = [w.cget("text") for w in walk(win) if w.winfo_class() == "Button"]
    assert "\u8df3\u5230\u5e8f\u53f7" in labels
    assert "\u8df3\u5230\u5e8f\u53f7" in buttons
    lb = next(w for w in walk(win) if w.winfo_class() == "Listbox")
    line = lb.get(0)
    assert line.startswith("1 *1 ")
    assert "1-yg200" in line
    assert "155" in line
    assert "A\u5de5\u4f5c\u53f0" in line
    assert "TYPE-201" in line
    app._jump_to_number("2")
    app.root.update()
    assert app._sel_i == 1
    win.destroy()
    app.root.destroy()


def test_merge_opens_xor_confirm_dialog():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    n0 = len(app.view_layers)
    app.merge_visible_layers()
    app.root.update()
    win = getattr(app, "_merge_win", None)
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    buttons = [w.cget("text") for w in walk(win) if w.winfo_class() == "Button"]
    assert "\u56fe\u5c42\u5408\u5e76" in labels
    assert "XOR \u5408\u5e76\u5dee" in labels
    assert "\u786e\u5b9a" in buttons and "\u53d6\u6d88" in buttons
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        btn.invoke()
        app.root.update()
    info.assert_not_called()
    assert len(app.view_layers) == n0 + 1
    assert any("\u5408\u5e76\u5dee" in (L.name or "") for L in app.view_layers)
    xor_layer = next(L for L in app.view_layers if "\u5408\u5e76\u5dee" in (L.name or ""))
    assert xor_layer.visible
    hidden = [L for L in app.view_layers if L.kind == "gerber" and not L.visible and "\u5408\u5e76\u5dee" not in (L.name or "")]
    assert len(hidden) >= 2
    assert int(xor_layer.mask.sum()) > 0
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2 XOR \u5408\u5e76\u5dee" in hud.cget("text")
    app.root.destroy()


def test_edit_component_has_ysup_machine_fields():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app._sel_i = 0
    extra = dict(getattr(app.placements()[0], "extra", None) or {})
    extra["feeder"] = "8mm"
    extra["nozzle"] = "CN065"
    extra["line"] = "\u751f\u4ea7\u7ebf3"
    extra["machine"] = "1-yg200"
    app.placements()[0].extra = extra
    app.edit_component()
    app.root.update()
    win = getattr(app, "_edit_win", None)
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    for s in ("\u5e93\u53f7\u7801", "\u4f9b\u6599\u5668", "\u5438\u5634", "\u751f\u4ea7\u7ebf", "\u673a\u5668", "\u57fa\u51c6\u89d2", "\u653e\u7f6e\u89d2", "\u5de5\u4f5c\u53f0", "TYPE"):
        assert s in labels
    entries = [w.get() for w in walk(win) if w.winfo_class() == "Entry"]
    assert "1-yg200" in entries
    assert "CN065" in entries
    boxes = [w for w in walk(win) if w.winfo_class() == "TCombobox"]
    assert any(w.get() == "A\u5de5\u4f5c\u53f0" for w in boxes)
    type_cb = next(w for w in boxes if str(w.get()).startswith("TYPE"))
    type_cb.set("TYPE-204")
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
    btn.invoke()
    app.root.update()
    assert app.placements()[0].extra.get("machine") == "1-yg200"
    assert app.placements()[0].extra.get("nozzle_type") == "TYPE-204"
    assert app.placements()[0].extra.get("work_table") == "A\u5de5\u4f5c\u53f0"
    app.root.destroy()


def test_home_import_fdx_opens_common_list(tmp_path):
    from unittest.mock import patch
    from gerber_ocr import home
    from gerber_ocr.home import HomeWindow
    from gerber_ocr.yamaha import TableRow, write_yamaha_fdx

    path = write_yamaha_fdx(
        [
            TableRow(
                refdes="C1",
                x=1.2,
                y=3.4,
                rotation=90,
                part="1nF10%_50V0603",
                extra={
                    "library": "305000040",
                    "feeder": "8mm\u5e26\u5f0f",
                    "kind": "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6",
                    "width": 0.75,
                    "height": 1.5,
                },
            )
        ],
        tmp_path / "lib.fdx",
    )
    win = HomeWindow(tmp_path)
    win._lib_root = tmp_path
    win.root.update()
    with patch.object(home.filedialog, "askopenfilename", return_value=str(path)):
        win._import_fdx()
    win.root.update()
    dlg = getattr(win, "_lib_win", None)
    assert dlg is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    labels = [w.cget("text") for w in walk(dlg) if w.winfo_class() == "Label"]
    assert any("COMMON\u6570\u636e\u5e93" in t for t in labels)
    trees = [w for w in walk(dlg) if w.winfo_class() == "Treeview"]
    assert trees
    rows = [" ".join(str(v) for v in trees[0].item(i)["values"]) for i in trees[0].get_children()]
    assert any("305000040" in r for r in rows)
    assert any("1nF" in r and "0.750" in r and "1.500" in r for r in rows)
    win.root.destroy()


def test_dual_back_has_ysup_list():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app._back_placements = [
        Placement("QB1", 12.0, 8.0, 33.0, 3, 2, 1, 1, "geom", pads=[(12.0, 8.0, 0.5, 0.5)]),
        Placement("QB2", 16.0, 8.0, 270.0, 3, 2, 1, 1, "geom", pads=[(16.0, 8.0, 0.5, 0.5)]),
    ]
    app._back_placements[0].library = "153"
    app._back_placements[0].material = "311_000006"
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    lb = getattr(app, "_dual_list", None)
    assert lb is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    back_btn = next(
        w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "反面"
    )
    back_btn.invoke()
    app.root.update()
    line = lb.get(0)
    assert line.startswith("1 1 ")
    assert "1-yg200" in line
    assert "153" in line
    assert "311_000006" in line
    assert "B\u5de5\u4f5c\u53f0" in line
    assert "TYPE-201" in line

    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    assert any("\u5b50\u89c6\u56fe \u53cd\u9762" in t for t in labels)
    assert any("\u8df3\u5230\u5e8f\u53f7" in t for t in labels)
    assert any("\u72ec\u7acb\u8bc6\u522b" in t for t in labels)
    entries = [w for w in walk(win) if w.winfo_class() == "Entry"]
    assert entries
    entries[0].delete(0, "end")
    entries[0].insert(0, "2")
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u8df3\u5230\u5e8f\u53f7")
    btn.invoke()
    app.root.update()
    assert app._sel_i == 1
    assert app._dual_active is app._dual_views[1]
    win.destroy()
    app.root.destroy()


def test_load_hud_parse_progress_and_prepare():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    hud0 = getattr(app, "_load_hud", None)
    assert hud0 is None or not hud0.winfo_ismapped()
    app._set_load_progress(29, 60, "fff.gbx")
    app.root.update()
    hud = app._load_hud
    assert hud is not None
    assert hud.winfo_ismapped()
    assert hud.cget("text") == "\u89e3\u6790 29/60\uff1afff.gbx"
    assert "fff.gbx" in app.layer_lbl.cget("text")
    assert "\u89e3\u6790 29/60" in app.layer_lbl.cget("text")
    assert "fff.gbx" in app._rel_lbl.cget("text")
    app._set_load_prepare()
    app.root.update()
    assert hud.cget("text") == "\u6570\u636e\u51c6\u5907\u4e2d"
    app._hide_load_progress()
    app.root.update()
    assert not hud.winfo_ismapped()
    app.root.destroy()


def test_extract_and_clear_flash_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    app._boxed = [0]
    app.grab_from_selection()
    app.root.update()
    hud = app._load_hud
    assert hud is not None
    txt = hud.cget("text")
    assert "\u5df2\u63d0\u53d6\u5143\u4ef6" in txt
    assert (rows[0].refdes or "") in txt or "\u89d2\u5ea6" in txt
    app.clear_layers()
    app.root.update()
    assert hud.cget("text") == "\u5df2\u6e05\u7a7a"
    app.root.destroy()


def test_dual_view_has_move_step_and_rotate90():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.packages import rotate_item

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() in ("Button", "Label")]
    assert "\u79fb\u52a8\u91cf" in texts
    assert "90\u5ea6R" in texts
    assert any(t.startswith("0.010") for t in texts)
    views = app._dual_views
    back = views[1]["items"]
    app._boxed = [0]
    app._dual_active = views[1]
    before = float(back[0].rotation)
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "90\u5ea6R")
    btn.invoke()
    app.root.update()
    assert abs((float(back[0].rotation) - before - 90) % 360) < 1e-6
    line = app._dual_list.get(0)
    assert "1-yg200" in line
    win.destroy()
    app.root.destroy()


def test_home_merge_shows_demo_summary(tmp_path):
    from unittest.mock import patch
    from gerber_ocr import home
    from gerber_ocr.home import HomeWindow
    from gerber_ocr.yamaha import TableRow

    win = HomeWindow(tmp_path)
    win._cad_rows = [TableRow(refdes="R1", x=1, y=2, part="")]
    win._bom_rows = [TableRow(refdes="R1", part="10k"), TableRow(refdes="R2", part="1k")]
    win.bom_path.set(str(tmp_path / "x.csv"))
    shown = []
    with patch.object(home.messagebox, "showinfo", lambda *a, **k: shown.append(" ".join(str(x) for x in a))):
        win._merge()
    assert not shown
    mw = getattr(win, "_merge_win", None)
    assert mw is not None
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    labels = "\n".join(w.cget("text") for w in walk(mw) if w.winfo_class() == "Label")
    assert "BOM\u7ec4" in labels
    assert "\u5408\u5e76\u5b8c\u6210" in labels
    assert "\u5df2\u5408\u5e76" in labels
    lb = next(w for w in walk(mw) if w.winfo_class() == "Listbox")
    lines = [lb.get(i) for i in range(lb.size())]
    assert any("R1" in s and "1.00" in s and "2.00" in s and "OK" in s for s in lines)
    assert any("R2" in s and "BOM\u6709/CAD\u65e0" in s for s in lines)
    out = tmp_path / "out_\u5408\u5e76.csv"
    assert out.is_file()
    mw.destroy()
    win.root.destroy()


def test_import_bom_flashes_merge_complete(tmp_path):
    from unittest.mock import patch
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools
    from gerber_ocr import yamaha

    bom = tmp_path / "bom.csv"
    bom.write_text("\u4f4d\u53f7,\u89c4\u683c\u578b\u53f7\nR1,10k\nR999,1k\n", encoding="utf-8")
    app = CadApp(SAMPLES)
    app.root.update()
    with patch.object(viewer_tools.filedialog, "askopenfilename", return_value=str(bom)), patch.object(
        yamaha, "ask_cad_bom_continue", return_value=True
    ):
        app.import_bom()
    app.root.update()
    assert app._bom_report is not None
    cap = app.layer_lbl.cget("text")
    assert "\u5df2\u5bfc\u5165BOM" in cap
    assert "\u5408\u5e76\u5b8c\u6210" in cap
    hud = app._load_hud
    assert hud is not None
    assert "\u5408\u5e76\u5b8c\u6210" in hud.cget("text")
    app.root.destroy()


def test_file_loading_hud_string():
    from gerber_ocr.desktop import CadApp
    app = CadApp(SAMPLES)
    app.root.update()
    app._paint_load_hud("\u6587\u4ef6\u52a0\u8f7d\u4e2d")
    app.root.update()
    assert app._load_hud.cget("text") == "\u6587\u4ef6\u52a0\u8f7d\u4e2d"
    app.root.destroy()



def test_dual_left_marquee_selects_without_panning():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    win = app._dual_win
    views = app._dual_views
    st = views[0]
    cv = st["canvas"]
    cv.update_idletasks()
    app.root.update()
    pan0 = list(st["pan"])
    app._boxed = []
    dots = cv.find_withtag("dot")
    xs, ys = [], []
    for d in dots:
        c = cv.coords(d)
        if len(c) >= 4:
            xs.append((c[0] + c[2]) / 2)
            ys.append((c[1] + c[3]) / 2)
        elif len(c) >= 2:
            xs.append(c[0])
            ys.append(c[1])
    assert xs and ys
    x0, x1 = min(xs) - 12, max(xs) + 12
    y0, y1 = min(ys) - 12, max(ys) + 12
    cv.event_generate("<ButtonPress-1>", x=int(x0), y=int(y0))
    cv.event_generate("<B1-Motion>", x=int(x1), y=int(y1))
    app.root.update()
    assert list(st["pan"]) == pan0
    mq = st.get("mq")
    assert mq is not None
    cv.event_generate("<ButtonRelease-1>", x=int(x1), y=int(y1))
    app.root.update()
    assert len(app._boxed) >= 2
    assert st.get("mq") is None
    win.destroy()
    app.root.destroy()


def test_dual_middle_button_pans():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    st = app._dual_views[0]
    cv = st["canvas"]
    pan0 = list(st["pan"])
    cv.event_generate("<ButtonPress-2>", x=40, y=40)
    cv.event_generate("<B2-Motion>", x=70, y=55)
    app.root.update()
    assert abs(st["pan"][0] - pan0[0] - 30) < 1.5
    assert abs(st["pan"][1] - pan0[1] - 15) < 1.5
    cv.event_generate("<ButtonRelease-2>", x=70, y=55)
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_left_click_without_drag_selects_one():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    st = app._dual_views[0]
    cv = st["canvas"]
    ovals = [d for d in cv.find_withtag("dot") if cv.type(d) == "oval"]
    assert ovals
    c = cv.coords(ovals[0])
    cx = int((c[0] + c[2]) / 2)
    cy = int((c[1] + c[3]) / 2)
    cv.event_generate("<ButtonPress-1>", x=cx, y=cy)
    cv.event_generate("<ButtonRelease-1>", x=cx, y=cy)
    app.root.update()
    assert app._boxed == [0] or len(app._boxed) == 1
    app._dual_win.destroy()
    app.root.destroy()


def test_destroy_cancels_drain_job():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert getattr(app, "_drain_job", None) is not None
    app.root.destroy()
    assert app._alive is False
    assert app._drain_job is None



def test_dual_right_click_opens_component_menu():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    seen = []
    app._context_menu = lambda e: seen.append(getattr(e, "x", None))
    cv = app._dual_views[0]["canvas"]
    cv.event_generate("<ButtonPress-3>", x=30, y=40)
    cv.event_generate("<ButtonRelease-3>", x=31, y=41)
    app.root.update()
    assert seen
    win = app._dual_win

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() in ("Button", "Label")]
    assert "\u5143\u4ef6\u52a8\u4f5c" in texts
    win.destroy()
    app.root.destroy()


def test_dual_shift_left_marquee_adds_to_selection():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    st = app._dual_views[0]
    cv = st["canvas"]
    app._boxed = [0]
    ovals = [d for d in cv.find_withtag("dot") if cv.type(d) == "oval"]
    xs, ys = [], []
    for d in ovals[:40]:
        c = cv.coords(d)
        xs.append((c[0] + c[2]) / 2)
        ys.append((c[1] + c[3]) / 2)
    x0, x1 = min(xs) - 10, max(xs) + 10
    y0, y1 = min(ys) - 10, max(ys) + 10
    cv.event_generate("<ButtonPress-1>", x=int(x0), y=int(y0), state=1)
    cv.event_generate("<B1-Motion>", x=int(x1), y=int(y1), state=1)
    cv.event_generate("<ButtonRelease-1>", x=int(x1), y=int(y1), state=1)
    app.root.update()
    assert 0 in app._boxed
    assert len(app._boxed) >= 2
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_comp_action_select_all_boxes_front():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    app._boxed = []
    app._select_all_components()
    n = len(app.placements())
    assert len(app._boxed) == n
    assert n >= 2
    app._dual_win.destroy()
    app.root.destroy()



def test_dual_xy_buttons_and_compass_nudge():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    win = app._dual_win
    st = app._dual_views[0]
    cv = st["canvas"]
    cv.update_idletasks()
    app.root.update()

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() in ("Button", "Label")]
    assert "X+" in texts and "X-" in texts and "Y+" in texts and "Y-" in texts
    items = st["items"]
    app._boxed = [0]
    app._dual_active = st
    app.set_move_step(0.01)
    x0 = float(items[0].x)
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "X+")
    btn.invoke()
    app.root.update()
    assert abs(float(items[0].x) - (x0 + 0.01)) < 1e-6
    compass = st.get("compass")
    assert compass
    px, py, sx, sy = compass[1]
    assert (sx, sy) == (-1, 0)
    x1 = float(items[0].x)
    cv.event_generate("<ButtonPress-1>", x=int(px), y=int(py))
    cv.event_generate("<ButtonRelease-1>", x=int(px), y=int(py))
    app.root.update()
    assert abs(float(items[0].x) - (x1 - 0.01)) < 1e-6
    ids = cv.find_withtag("compass")
    assert ids
    win.destroy()
    app.root.destroy()


def test_dual_alt_marquee_selects_graphics_not_components():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    st = app._dual_views[0]
    cv = st["canvas"]
    cv.update_idletasks()
    app.root.update()
    n_pads = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    assert n_pads >= 2
    app._boxed = [0]
    st["pad_sel"] = []
    dots = [d for d in cv.find_withtag("dot") if cv.type(d) == "oval"]
    xs, ys = [], []
    for d in dots[:80]:
        c = cv.coords(d)
        xs.append((c[0] + c[2]) / 2)
        ys.append((c[1] + c[3]) / 2)
    x0, x1 = min(xs) - 16, max(xs) + 16
    y0, y1 = min(ys) - 16, max(ys) + 16
    cv.event_generate("<ButtonPress-1>", x=int(x0), y=int(y0), state=8)
    cv.event_generate("<B1-Motion>", x=int(x1), y=int(y1), state=8)
    app.root.update()
    assert st.get("mq_kind") == "graphic"
    cv.event_generate("<ButtonRelease-1>", x=int(x1), y=int(y1), state=8)
    app.root.update()
    pads = st.get("pad_sel") or []
    assert pads, "Alt drag should box-select gerber pads"
    assert 0 in app._boxed
    assert cv.find_withtag("pad")
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_graphic_mode_left_marquee_keeps_components():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    st = app._dual_views[0]
    app._boxed = [0]
    app._dual_sel_kind = "graphic"
    hits = app._dual_select_pads(st, 0, 0, 20000, 20000)
    assert hits
    assert app._boxed == [0]
    assert st["pad_sel"] == hits
    assert app._dual_pad_sel == hits
    app._dual_clear_graphics()
    assert st["pad_sel"] == []
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_gfx_action_selects_all_pads():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    win = app._dual_win

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() in ("Button", "Label")]
    assert "\u5149\u7ed8\u52a8\u4f5c" in texts
    assert "\u5143\u4ef6\u52a8\u4f5c" in texts
    st = app._dual_views[0]
    app._dual_active = st
    app._boxed = [0]
    app._dual_select_all_graphics()
    n = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    assert n >= 2
    assert len(st["pad_sel"]) == n
    assert app._boxed == [0]
    app._dual_select_all_components()
    assert len(app._boxed) == len(st["items"])
    gfx_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u5149\u7ed8\u52a8\u4f5c")
    gfx_btn.invoke()
    labels = [app._dual_gfx_menu.entrycget(i, "label") for i in range(app._dual_gfx_menu.index("end") + 1)]
    assert "\u5149\u7ed8\u5168\u9009\u4e2d" in labels
    assert "\u5149\u7ed8\u6846\u9009" in labels
    cmp_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u5143\u4ef6\u52a8\u4f5c")
    cmp_btn.invoke()
    clabels = [app._dual_comp_menu.entrycget(i, "label") for i in range(app._dual_comp_menu.index("end") + 1)]
    for s in (
        "\u540c\u7c7b\u5143\u4ef6",
        "\u4e00\u952e\u540c\u5bbd\u9ad8",
        "\u9009\u4e2d\u540c\u4f4d\u53f7",
        "\u9009\u4e2d\u540c\u7ad9\u4f4d",
        "\u9009\u4e2d\u540c\u7f16\u7801",
        "\u9009\u4e2d\u540c\u89c4\u683c",
        "\u9009\u4e2d\u540c\u90e8\u57fa\u51c6",
        "\u9009\u4e2d\u540c\u574f\u677f\u6807\u8bb0",
        "\u5143\u4ef6\u5168\u9009\u4e2d",
        "\u5143\u4ef6\u5168\u53d6\u6d88",
        "\u7f16\u8f91\u5143\u4ef6",
        "\u673a\u5668\u63a7\u5236",
    ):
        assert s in clabels, s
    win.destroy()
    app.root.destroy()


def test_dual_shift_alt_adds_pads():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    st = app._dual_views[0]
    all_pads = app._dual_select_pads(st, 0, 0, 20000, 20000)
    assert len(all_pads) >= 2
    first = [all_pads[0]]
    st["pad_sel"] = list(first)
    extra = app._dual_select_pads(st, 0, 0, 20000, 20000, add=True)
    assert extra[0] in st["pad_sel"]
    assert len(st["pad_sel"]) == len(all_pads)
    app._dual_win.destroy()
    app.root.destroy()


def test_import_overlay_with_path_skips_dialog():
    from unittest.mock import patch
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.view_layers import ViewLayer
    import numpy as np

    app = CadApp(SAMPLES)
    app.root.update()
    from pathlib import Path
    cand = Path("/tmp/overlay_stub.png")
    cand.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
        b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    seen = {}

    def fake_add(layers, path, color=(248, 248, 255), page=1):
        layer = ViewLayer(
            str(path), Path(path).name, "gerber", color,
            mask=np.zeros((8, 8), dtype=bool), selectable=False, path=str(path),
        )
        layers.append(layer)
        seen["path"] = str(path)
        return layer

    def boom(*_a, **_k):
        raise AssertionError("file dialog should not open when path is given")

    with patch("gerber_ocr.viewer_tools.filedialog.askopenfilename", boom), patch(
        "gerber_ocr.viewer_tools.add_image_layer", side_effect=fake_add
    ):
        app.import_overlay(str(cand))
    assert seen.get("path") == str(cand)
    assert "F9" in (app._overlay_align_msg or "")
    assert "\u5bf9\u9f50" in (app._overlay_align_msg or "")
    app.root.destroy()


def test_dual_move_step_shows_mm():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    app.root.after(80, lambda: None)
    app.root.update()
    win = app._dual_win

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(win) if w.winfo_class() in ("Button", "Label")]
    assert any(t.endswith(" mm") for t in texts), texts
    lbl = app._dual_step_lbl
    assert lbl.cget("text") == "0.010 mm"
    app.set_move_step(0.1)
    app.root.update()
    assert lbl.cget("text") == "0.100 mm"
    app.set_move_step(1.0)
    app.root.update()
    assert lbl.cget("text") == "1.000 mm"
    win.destroy()
    app.root.destroy()


def test_dual_delete_graphics_drops_selected_pads():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    st = app._dual_views[0]
    app._dual_active = st
    pads = app._dual_select_pads(st, 0, 0, 20000, 20000)
    assert len(pads) >= 2
    n0 = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    st["pad_sel"] = [pads[0]]
    app._dual_delete_graphics()
    n1 = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    assert n1 == n0 - 1
    assert st["pad_sel"] == []
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_keys_set_move_step_mm():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    win.focus_force()
    app.root.update()
    win.event_generate("<Key-2>")
    app.root.update()
    assert app._dual_step_lbl.cget("text") == "0.100 mm"
    win.event_generate("<Key-3>")
    app.root.update()
    assert app._dual_step_lbl.cget("text") == "1.000 mm"
    win.event_generate("<Key-1>")
    app.root.update()
    assert app._dual_step_lbl.cget("text") == "0.010 mm"
    win.destroy()
    app.root.destroy()


def test_f9_teaches_component_after_overlay_rotation_done():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    app._overlay_align_src = None
    app._overlay_align_origin = None
    app._overlay_align_done = True
    app._overlay_align_msg = "\u56fe\u7eb8\u5df2\u65cb\u8f6c\u5bf9\u9f50"
    rows = app.placements()
    assert rows
    app._boxed = [0]
    app._sel_i = 0
    x0, y0 = float(rows[0].x), float(rows[0].y)
    app.cross = (10, 20)
    app._canvas_to_mm = lambda cx, cy: (x0 + 1.5, y0 - 2.0)
    app._teach_at_cross()
    assert abs(float(rows[0].x) - (x0 + 1.5)) < 1e-6
    assert abs(float(rows[0].y) - (y0 - 2.0)) < 1e-6
    assert app._overlay_align_msg == "\u5df2\u793a\u6559\u4f4d\u7f6e"
    assert app._overlay_align_src is None
    app._canvas_to_mm = lambda cx, cy: (x0 + 3.0, y0 + 4.0)
    app._teach_at_cross()
    assert abs(float(rows[0].x) - (x0 + 3.0)) < 1e-6
    assert abs(float(rows[0].y) - (y0 + 4.0)) < 1e-6
    assert app._overlay_align_msg == "\u5df2\u793a\u6559\u4f4d\u7f6e"
    assert app._overlay_align_src is None
    app._restart_overlay_align()
    assert "\u5bf9\u9f50\u70b91" in (app._overlay_align_msg or "")
    assert app._overlay_align_src == (x0 + 3.0, y0 + 4.0)
    app.root.destroy()


def test_f9_teaches_all_boxed_by_seed_delta():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    assert len(rows) >= 2
    app._layer_sel = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    app.view_layers[app._layer_sel].selectable = True
    app._boxed = [0, 1]
    app._sel_i = 0
    x0, y0 = float(rows[0].x), float(rows[0].y)
    x1, y1 = float(rows[1].x), float(rows[1].y)
    app.cross = (3, 3)
    app._canvas_to_mm = lambda cx, cy: (x0 + 2.0, y0 + 3.0)
    app._teach_at_cross()
    assert abs(float(rows[0].x) - (x0 + 2.0)) < 1e-6
    assert abs(float(rows[1].x) - (x1 + 2.0)) < 1e-6
    assert abs(float(rows[1].y) - (y1 + 3.0)) < 1e-6
    assert app._overlay_align_msg == "\u5df2\u793a\u6559\u4f4d\u7f6e"
    app.root.destroy()


def _panel_grid_placements():
    from gerber_ocr.match import Placement
    rows = []
    for tx in (0.0, 50.0):
        for ty in (0.0, 40.0):
            for i in range(3):
                for j in range(3):
                    x, y = tx + i * 2.0, ty + j * 2.0
                    rows.append(
                        Placement(
                            refdes="R%d" % (len(rows) + 1),
                            x=x,
                            y=y,
                            rotation=0,
                            pad_count=1,
                            width=1,
                            height=1,
                            score=1,
                            match="geom",
                            pads=[(x, y, 0.5, 0.5)],
                        )
                    )
    return rows


def test_panel_info_window_jumps_tile_origin():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.result.placements = _panel_grid_placements()
    app._show_panel_info()
    app.root.update()
    win = app._tile_win
    assert win is not None
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    texts = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    assert any("\u62fc\u5757\u4fe1\u606f" in t for t in texts)
    lb = app._tile_list
    assert lb.size() == 4
    assert "\u62fc\u5757 1" in lb.get(0)
    t0 = app._tiles[0]
    assert abs(app.origin_mm[0] - t0.x) < 1e-6
    assert abs(app.origin_mm[1] - t0.y) < 1e-6
    app._jump_tile(1)
    app.root.update()
    t1 = app._tiles[1]
    assert abs(app.origin_mm[0] - t1.x) < 1e-6
    assert abs(app.origin_mm[1] - t1.y) < 1e-6
    assert "\u539f\u70b9" in (app._overlay_align_msg or "")
    hidden = app._arr_hidden
    app.toggle_array_panel()
    app.root.update()
    assert not win.winfo_viewable()
    assert app._arr_hidden is hidden
    app.toggle_array_panel()
    app.root.update()
    assert win.winfo_viewable()
    win.destroy()
    app.root.destroy()


def test_f10_hides_tile_info_then_array_panel():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app._arr_hidden is True
    app.root.event_generate("<F10>")
    app.root.update()
    assert app._arr_hidden is False
    app.root.event_generate("<F10>")
    app.root.update()
    assert app._arr_hidden is True
    app.result.placements = _panel_grid_placements()
    app._show_panel_info()
    app.root.update()
    win = app._tile_win
    assert win.winfo_viewable()
    app.root.event_generate("<F10>")
    app.root.update()
    assert not win.winfo_viewable()
    assert app._arr_hidden is True
    win.destroy()
    app.root.destroy()


def test_alt_z_sets_origin_zero_and_status():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.cross = (180, 140)
    pt = app._canvas_to_mm(180, 140)
    app._set_origin_at_cross()
    assert abs(app.origin_mm[0] - pt[0]) < 1e-9
    assert abs(app.origin_mm[1] - pt[1]) < 1e-9
    app.refresh_demo_status()
    text = app._rel_lbl.cget("text")
    assert "0.000, 0.000" in text
    assert "\u57fa\u51c6" in text
    app.root.destroy()


def test_space_toggles_cross_lock_status():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app._cross_frozen is False
    app.root.event_generate("<space>")
    app.root.update()
    assert app._cross_frozen is True
    assert "\u9501\u5b9a\u5341\u5b57" in app._status_meta.cget("text")
    app.root.event_generate("<space>")
    app.root.update()
    assert app._cross_frozen is False
    app.root.destroy()


def test_reverse_sot_updates_three_pad_pose():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement

    app = CadApp(SAMPLES)
    app.root.update()
    pads = [(0.0, 0.0, 0.8, 0.6), (1.9, 0.0, 0.8, 0.6), (0.95, 1.6, 0.8, 0.6)]
    row = Placement("Q1", 0.0, 0.0, 0, 3, 1, 1, 1, "geom", pads=pads)
    app.result.placements = [row]
    app._sel_i = 0
    app._boxed = [0]
    app.reverse_sot()
    assert abs(row.x - 0.95) < 0.05
    assert row.part.startswith("SOT")
    assert "\u5df2\u53cd\u8bc6\u522b" in app._load_hud.cget("text")
    app.root.destroy()


def test_flash_hud_keeps_relative_coord_status():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.origin_mm = (1.5, 2.5)
    app.cross = (20, 20)
    app.refresh_demo_status()
    before = app._rel_lbl.cget("text")
    assert "\u57fa\u51c6" in before
    app._flash_hud("\u5df2\u8bbe\u96f6\u70b9", ms=8000)
    app.root.update()
    assert "\u57fa\u51c6" in app._rel_lbl.cget("text")
    assert "\u76f8\u5bf9\u5750\u6807" in app._rel_lbl.cget("text")
    app._cancel_hud_hide()
    app._hide_load_progress()
    app.root.destroy()


def test_f4_pans_selection_to_canvas_center():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1000x700+40+40")
    app.root.update()
    rows = app.placements()
    assert rows
    app._sel_i = 0
    app._boxed = [0]
    app._pad_sel = []
    app.jump_to_center()
    app.root.update()
    cx, cy = app._mm_to_canvas(float(rows[0].x), float(rows[0].y))
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    assert abs(cx - cw / 2) < 12
    assert abs(cy - ch / 2) < 12
    assert abs(app.cross[0] - cx) < 1e-6
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u4e2d\u5fc3" in hud.cget("text")
    app.root.destroy()


def test_home_view_pdf_keeps_launcher():
    from gerber_ocr.home import HomeWindow
    from PIL import Image

    png = SAMPLES / ".tmp-home-overlay.png"
    Image.new("RGB", (32, 24), (240, 240, 240)).save(png)
    win = HomeWindow(SAMPLES)
    win.root.geometry("640x440+20+40")
    win.root.update()
    with patch("gerber_ocr.home.filedialog.askopenfilename", return_value=str(png)):
        win._view_pdf()
    win.root.update()
    assert win.root.winfo_exists()
    assert win.root.state() == "withdrawn"
    cad = win._cad_app
    assert cad is not None
    assert cad.root.winfo_exists()
    assert cad.root.title() == "Gerber \u4f4d\u53f7\u8bc6\u522b"
    cad.root.destroy()
    win.root.update()
    assert win.root.winfo_viewable()
    win.root.destroy()
    try:
        png.unlink()
    except OSError:
        pass


def test_copy_view_flashes_hud_not_dialog():
    from gerber_ocr.desktop import CadApp
    from unittest.mock import patch

    app = CadApp(SAMPLES)
    app.root.update()
    assert app.board_image is not None
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        with patch.object(app.board_image, "save", lambda *a, **k: None):
            app.copy_view()
    info.assert_not_called()
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "已复制画面" in hud.cget("text")
    app.root.destroy()


def test_mode_component_actions_match_video():
    from pathlib import Path
    from gerber_ocr import desktop

    src = Path(desktop.__file__).read_text(encoding="utf-8")
    i = src.find("comp = tk.Menu(menu, tearoff=0, font=FONT_UI)")
    j = src.find('menu.add_cascade(label="元件动作"', i)
    block = src[i:j]
    for s in (
        "同类元件",
        "一键同宽高",
        "元件全选中",
        "选中同位号",
        "选中同站位",
        "选中同编码",
        "选中同规格",
        "选中同部基准",
        "选中同坏板标记",
        "一键反选元件",
        "元件全取消",
    ):
        assert s in block


def test_f5_cycles_step_and_flashes_hud():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.viewer_tools import F5_STEPS

    app = CadApp(SAMPLES)
    app.root.update()
    app._sel_i = 0
    app._boxed = [0]
    app._f5_i = 0
    r0 = float(app.placements()[0].rotation)
    app._overlay_angle(+1)
    assert abs((float(app.placements()[0].rotation) - r0 - F5_STEPS[0]) % 360) < 1e-6
    hud = app._load_hud.cget("text")
    assert "F5步进" in hud
    assert "0.5" in hud
    assert "F5步进" in app._move_lbl.cget("text")
    r1 = float(app.placements()[0].rotation)
    app._overlay_angle(+1)
    assert abs((float(app.placements()[0].rotation) - r1 - F5_STEPS[1]) % 360) < 1e-6
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    layer.angle = 0.0
    app._f5_i = 2
    app._overlay_angle(+1)
    assert abs(float(layer.angle) - F5_STEPS[2]) < 1e-6
    assert "F5步进" in app._load_hud.cget("text")
    app.root.destroy()


def test_confirm_extend_flashes_count():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.result.placements = list(app.result.placements[:3])
    before = len(app.placements())
    app._arr_px.set("10")
    app._arr_nx.set("2")
    app._arr_ny.set("1")
    app._confirm_extend()
    assert len(app.placements()) == before * 2
    assert "已扩展" in app._load_hud.cget("text")
    app.root.destroy()


def test_custom_rotate_overlay_uses_layer_angle():
    from gerber_ocr.desktop import CadApp
    from unittest.mock import patch

    app = CadApp(SAMPLES)
    app.root.update()
    gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
    layer = app.view_layers[gerber_i]
    app._layer_sel = gerber_i
    layer.selectable = False
    layer.angle = 0.0
    layer.rot180 = False
    with patch("gerber_ocr.viewer_tools.simpledialog.askstring", return_value="15"):
        app._custom_rotate()
    assert abs(float(layer.angle) - 15.0) < 1e-6
    assert layer.rot180 is False
    assert "自定义旋转" in app._load_hud.cget("text")
    assert "15" in app._load_hud.cget("text")
    app.root.destroy()


def test_follow_rotate_toggle_flashes_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app._follow_rotate is False
    app.toggle_follow_rotate()
    assert app._follow_rotate is True
    assert "跟随鼠标旋转" in app._load_hud.cget("text")
    assert "跟随鼠标旋转" in app._move_lbl.cget("text")
    app.toggle_follow_rotate()
    assert app._follow_rotate is False
    assert "取消跟随旋转" in app._load_hud.cget("text")
    app.root.destroy()


def test_teach_any_angle_empty_flashes_not_dialog():
    from gerber_ocr.desktop import CadApp
    from unittest.mock import patch

    app = CadApp(SAMPLES)
    app.root.update()
    app._boxed = []
    app._sel_i = None
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.teach_any_angle()
    info.assert_not_called()
    assert "请先框选一颗示教元件" in app._load_hud.cget("text")
    app.root.destroy()

def test_merge_needs_two_layers_flashes_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    for layer in app.view_layers:
        if layer.kind == "gerber":
            layer.visible = False
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.merge_visible_layers()
        app.root.update()
    info.assert_not_called()
    assert getattr(app, "_merge_win", None) is None
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u81f3\u5c11\u9700\u8981\u4e24\u5c42\u53ef\u89c1 Gerber" in hud.cget("text")
    app.root.destroy()


def test_ask_saved_dxf_source_has_no_showinfo():
    from pathlib import Path
    from gerber_ocr import viewer_tools

    src = Path(viewer_tools.__file__).read_text(encoding="utf-8")
    i = src.find("def _ask_saved_dxf")
    j = src.find("def _ask_pdf_page", i)
    block = src[i:j]
    assert "showinfo" not in block
    assert "\u9009\u62e9\u5df2\u53e6\u5b58\u7684 DXF" in block

def test_save_and_load_archive_flash_hud(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    app = CadApp(SAMPLES)
    app.root.update()
    path = tmp_path / "job.kcjson"
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info, patch.object(
        viewer_tools.filedialog, "asksaveasfilename", return_value=str(path)
    ):
        app.save_archive()
    info.assert_not_called()
    assert path.is_file()
    assert "\u5df2\u5b58\u6863" in app._load_hud.cget("text")
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info, patch.object(
        viewer_tools.filedialog, "askopenfilename", return_value=str(path)
    ):
        app.load_archive()
    info.assert_not_called()
    assert "\u5df2\u8bfb\u6863" in app._load_hud.cget("text")
    app.root.destroy()


def test_find_missing_and_no_tiles_flash_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    with patch("gerber_ocr.viewer_tools.simpledialog.askstring", return_value="ZZZ999"), patch(
        "gerber_ocr.viewer_tools.messagebox.showinfo"
    ) as info:
        app.find_component()
    info.assert_not_called()
    assert "\u672a\u627e\u5230\u5143\u4ef6" in app._load_hud.cget("text")
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.fill_array_from_tiles()
    info.assert_not_called()
    assert "\u672a\u8bc6\u522b\u5230\u62fc\u5757" in app._load_hud.cget("text")
    saved = list(app.result.placements)
    app.result.placements = []
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.open_placement_list()
    info.assert_not_called()
    assert getattr(app, "_list_win", None) is None
    assert "\u8bf7\u5148\u6293\u53d6\u5750\u6807" in app._load_hud.cget("text")
    app.result.placements = saved
    app.root.destroy()


def test_export_dialog_flashes_hud(tmp_path):
    from gerber_ocr import desktop
    from gerber_ocr.desktop import CadApp

    class FakeExport:
        def __init__(self, app):
            self.side = "T"

    app = CadApp(SAMPLES)
    app.root.update()
    with patch.object(desktop, "ExportDialog", FakeExport), patch.object(
        desktop.filedialog, "askdirectory", return_value=str(tmp_path)
    ), patch.object(desktop.messagebox, "showinfo") as info:
        app.export_dialog()
    info.assert_not_called()
    assert "\u5df2\u5bfc\u51fa CSV" in app._load_hud.cget("text")
    app.result.placements = []
    with patch.object(desktop.messagebox, "showwarning") as warn:
        app.export_dialog()
    warn.assert_not_called()
    assert "\u8bf7\u5148\u6293\u53d6\u5750\u6807\u6216\u8bc6\u522b" in app._load_hud.cget("text")
    app.root.destroy()

def test_coord_mode_and_front_back_flash_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.set_coord_mode("abs")
    info.assert_not_called()
    assert "\u72b6\u6001\u680f\u663e\u793a\u7edd\u5bf9\u5750\u6807" in app._load_hud.cget("text")
    assert "\u7edd\u5bf9\u5750\u6807" in app._rel_lbl.cget("text")
    app.set_coord_mode("rel")
    assert "\u72b6\u6001\u680f\u663e\u793a\u76f8\u5bf9\u5750\u6807" in app._load_hud.cget("text")
    app.open_front_back()
    app.root.update()
    app.apply_front_back()
    app.root.update()
    assert "\u5df2\u5e94\u7528\u6b63\u53cd\u5750\u6807" in app._load_hud.cget("text")
    win = getattr(app, "_dual_win", None)
    if win is not None:
        win.destroy()
    app.root.destroy()


def test_bga_missing_and_export_flash_hud(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    app = CadApp(SAMPLES)
    app.root.update()
    saved = list(app.result.placements)
    app.result.placements = []
    with patch("gerber_ocr.viewer_tools.messagebox.showinfo") as info:
        app.open_bga_editor()
    info.assert_not_called()
    assert getattr(app, "_bga_win", None) is None
    assert "\u8bf7\u5148\u9009\u4e2d\u7403\u6805\u5143\u4ef6" in app._load_hud.cget("text")
    app.result.placements = saved
    idx = max(range(len(saved)), key=lambda i: len(list(getattr(saved[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_bga_editor()
    win = app._bga_win
    assert win is not None
    path = tmp_path / "BGA_88.pos"

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    with patch.object(viewer_tools.filedialog, "asksaveasfilename", return_value=str(path)), patch(
        "gerber_ocr.viewer_tools.messagebox.showinfo"
    ) as info:
        btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u5bfc\u51fa\u7403\u4f4d")
        btn.invoke()
    info.assert_not_called()
    assert path.is_file()
    assert "\u5df2\u5bfc\u51fa" in app._load_hud.cget("text")
    assert "\u7403\u4f4d" in app._load_hud.cget("text")
    win.destroy()
    app.root.destroy()


def test_dual_cursor_coord_and_pad_polygons():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    win = app._dual_win
    st = app._dual_views[0]
    cv = st["canvas"]
    cv.update()
    item = next(p for p in st["items"] if getattr(p, "pads", None))
    cx, cy = app._dual_mm_xy(st, item.x, item.y)
    mx, my = app._dual_xy_mm(st, cx, cy)
    assert abs(mx - item.x) < 0.08
    assert abs(my - item.y) < 0.08
    cv.event_generate("<Motion>", x=int(cx), y=int(cy))
    app.root.update()
    txt = app._dual_coord_lbl.cget("text")
    assert txt.startswith("x=")
    assert ":y=" in txt
    idx = next(i for i, p in enumerate(st["items"]) if getattr(p, "pads", None))
    app._boxed = [idx]
    app._dual_redraw(st)
    app.root.update()
    polys = [i for i in cv.find_withtag("dot") if cv.type(i) == "polygon"]
    assert polys
    crosses = cv.find_withtag("cross")
    assert crosses
    win.destroy()
    app.root.destroy()


def test_dual_local_zoom_fits_selection():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    front = app._dual_views[0]
    back = app._dual_views[1]
    front["canvas"].update()
    back["canvas"].update()
    z0 = float(front["zoom"])
    z1 = float(back["zoom"])
    idx = next(i for i, p in enumerate(front["items"]) if getattr(p, "pads", None))
    app._boxed = [idx]
    app._dual_active = front
    app._dual_local_zoom()
    app.root.update()
    assert float(front["zoom"]) >= z0
    assert float(back["zoom"]) >= z1
    assert "\u5c40\u90e8" in app._load_hud.cget("text")
    txt = app._dual_coord_lbl.cget("text")
    assert txt.startswith("x=")
    count = getattr(app, "_dual_count_lbl", None)
    assert count is not None
    ctxt = count.cget("text")
    assert "\u8d34\u88c5\u70b9\u6570" in ctxt
    assert "\u5408\u8ba1\u70b9\u6570" in ctxt
    assert "1-yg200" in ctxt
    app._dual_win.destroy()
    app.root.destroy()


def test_bga_set_applies_library_copy_and_set_writes_back(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.library import LibPart, load_db, upsert_part

    app = CadApp(SAMPLES)
    app.root.update()
    app._lib_root = tmp_path
    upsert_part(
        LibPart(
            name="BGA",
            kind="\u5012\u88c5\u82af\u7247",
            feeder="\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668",
            width=3.5,
            height=3.5,
            library="255",
            material="BGA",
        ),
        "common",
        tmp_path,
    )
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    item = rows[idx]
    item.width = 4.25
    item.height = 4.25
    app._sel_i = idx
    app.open_bga_editor()
    win = app._bga_win
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    common_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "COMMON\u6570\u636e\u5e93")
    common_btn.invoke()
    app.root.update()
    dlg = next(w for w in win.winfo_children() if w.winfo_class() == "Toplevel")
    tree = next(w for w in walk(dlg) if w.winfo_class() == "Treeview")
    kids = tree.get_children()
    assert len(kids) >= 1
    tree.selection_set(kids[0])
    copy_btn = next(
        w for w in walk(dlg) if w.winfo_class() == "Button" and w.cget("text") == "\u590d\u5236&\u8bbe\u7f6e"
    )
    copy_btn.invoke()
    app.root.update()
    hit = next(r for r in load_db("common", tmp_path) if r.name == "BGA")
    assert abs(hit.width - 4.25) < 1e-6
    assert "\u5df2\u590d\u5236\u5e76\u8bbe\u7f6e" in app._load_hud.cget("text")

    upsert_part(
        LibPart(
            name="CHIP",
            kind="\u6807\u51c6\u7247\u5f0f\u5143\u4ef6",
            feeder="8mm\u5e26\u5f0f",
            width=9.91,
            height=1.60,
            library="1002",
            material="CHIP",
        ),
        "common",
        tmp_path,
    )
    common_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "COMMON\u6570\u636e\u5e93")
    common_btn.invoke()
    app.root.update()
    dlg = next(w for w in win.winfo_children() if w.winfo_class() == "Toplevel")
    tree = next(w for w in walk(dlg) if w.winfo_class() == "Treeview")
    kids = tree.get_children()
    names = [" ".join(str(v) for v in tree.item(i)["values"]) for i in kids]
    chip_i = next(i for i, n in enumerate(names) if "CHIP" in n or "1002" in n)
    tree.selection_set(kids[chip_i])
    set_btn = next(w for w in walk(dlg) if w.winfo_class() == "Button" and w.cget("text") == "\u8bbe\u7f6e")
    set_btn.invoke()
    app.root.update()
    assert abs(float(item.width) - 9.91) < 1e-6
    assert item.library == "1002"
    assert "\u5df2\u8bbe\u7f6e" in app._load_hud.cget("text")
    win.destroy()
    app.root.destroy()


def test_bga_footer_set_flashes_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_bga_editor()
    win = app._bga_win

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    set_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u8bbe\u7f6e")
    set_btn.invoke()
    app.root.update()
    assert "\u5df2\u8bbe\u7f6e" in app._load_hud.cget("text")
    win.destroy()
    app.root.destroy()


def test_follow_rotate_turns_pads_with_mouse():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    idx = next(
        i
        for i, p in enumerate(rows)
        if getattr(p, "pads", None) and len(p.pads) >= 2
    )
    app._sel_i = idx
    app._boxed = [idx]
    item = rows[idx]
    pad0 = tuple(item.pads[0])
    rot0 = float(item.rotation)
    app.toggle_follow_rotate()
    app._follow_rotate_at(item.x + 10.0, item.y)
    assert tuple(item.pads[0]) == pad0
    app._follow_rotate_at(item.x, item.y + 10.0)
    app._flush_follow_rotate()
    app.root.update()
    assert abs(((float(item.rotation) - rot0 + 180.0) % 360.0) - 180.0 - 90.0) < 2.0
    assert tuple(item.pads[0]) != pad0
    app._follow_rotate = False
    app.root.destroy()


def test_teach_any_angle_rotates_similar_pads():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement
    from gerber_ocr.packages import estimate_rotation

    src_pads = [(0.0, 0.0, 0.5, 0.4), (3.0, 0.0, 0.5, 0.4), (0.0, 1.2, 0.5, 0.4), (4.5, 0.4, 0.5, 0.4)]
    cx = sum(p[0] for p in src_pads) / 4.0
    cy = sum(p[1] for p in src_pads) / 4.0
    ox, oy = 40.0, 8.0
    dst_pads = []
    for x, y, w, h in src_pads:
        dx, dy = x - cx, y - cy
        dst_pads.append((ox - dy, oy + dx, h, w))
    seed = Placement("U1", cx, cy, 33.0, 4, 4.5, 1.2, 1, "geom", pads=list(src_pads), library="153")
    other = Placement("U2", ox, oy, 0.0, 4, 4.5, 1.2, 1, "geom", pads=dst_pads)
    app = CadApp(SAMPLES)
    app.root.update()
    app.result.placements = [seed, other]
    app._boxed = [0]
    before = [tuple(p) for p in other.pads]
    app.teach_any_angle()
    assert 0 in app._boxed and 1 in app._boxed
    assert abs(float(other.rotation) - 33.0) < 1e-6
    assert [tuple(p) for p in other.pads] != before
    rel = estimate_rotation(seed.pads, other.pads)
    folded = min(rel % 360.0, 360.0 - (rel % 360.0))
    assert folded < 8.0
    seed_vec = sorted((round(p[0] - seed.x, 3), round(p[1] - seed.y, 3)) for p in seed.pads)
    other_vec = sorted((round(p[0] - other.x, 3), round(p[1] - other.y, 3)) for p in other.pads)
    assert seed_vec == other_vec
    win = getattr(app, "_teach_win", None)
    if win is not None:
        win.destroy()
    app.root.destroy()


def test_teach_pattern_name_joins_library_and_refdes():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement

    app = CadApp(SAMPLES)
    app.root.update()
    item = Placement("QB16", 1.0, 2.0, 0, 0, 0, 0, 1, "geom", pads=(), library="153")
    assert app._teach_pattern_name(item, 16) == "153QB16"
    bare = Placement("M8", 1.0, 2.0, 0, 0, 0, 0, 1, "geom", pads=())
    assert app._teach_pattern_name(bare, 7) == "M8"
    app.root.destroy()


def test_apply_back_mirror_rebuilds_back_from_front():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    n = len(app.placements())
    flip0 = [bool(getattr(L, "flip_x", False)) for L in app.view_layers]
    app.open_front_back()
    app.root.update()
    views = app._dual_views
    front = views[0]["items"]
    pitch = float(views[1]["pitch_x"])
    front[0].x += 5.0
    app.apply_back_mirror()
    app.root.update()
    back = views[1]["items"]
    assert abs(back[0].x - (-front[0].x + pitch)) < 1e-6
    assert views[1].get("src_kind") == "\u955c\u50cf\u6b63\u9762"
    assert "\u5df2\u5e94\u7528\u53cd\u9762\u955c\u50cf" in app._load_hud.cget("text")
    assert len(app.placements()) == n
    flip1 = [bool(getattr(L, "flip_x", False)) for L in app.view_layers]
    assert flip1 == flip0
    app._dual_win.destroy()
    app.root.destroy()

def test_dual_list_follows_active_side():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    app.open_front_back()
    app.root.update()
    views = app._dual_views
    front, back = views[0]["items"], views[1]["items"]
    assert abs(float(front[0].x) - float(back[0].x)) > 1.0
    lb = app._dual_list
    line = lb.get(0)
    assert abs(float(line.split()[2]) - float(front[0].x)) < 1e-3
    assert app._dual_active is views[0]
    assert "主视图 正面" in app._dual_list_lbl.cget("text")

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    texts = [w.cget("text") for w in walk(app._dual_win) if w.winfo_class() == "Button"]
    assert "正面" in texts and "反面" in texts
    btn = next(w for w in walk(app._dual_win) if w.winfo_class() == "Button" and w.cget("text") == "反面")
    btn.invoke()
    app.root.update()
    assert app._dual_active is views[1]
    line = lb.get(0)
    assert abs(float(line.split()[2]) - float(back[0].x)) < 1e-3
    assert "子视图 反面" in app._dual_list_lbl.cget("text")
    app._dual_jump_var.set("1")
    jump = next(w for w in walk(app._dual_win) if w.winfo_class() == "Button" and w.cget("text") == "跳到序号")
    jump.invoke()
    app.root.update()
    assert app._sel_i == 0
    assert app._dual_active is views[1]
    btn = next(w for w in walk(app._dual_win) if w.winfo_class() == "Button" and w.cget("text") == "正面")
    btn.invoke()
    app.root.update()
    assert app._dual_active is views[0]
    line = lb.get(0)
    assert abs(float(line.split()[2]) - float(front[0].x)) < 1e-3
    assert "主视图 正面" in app._dual_list_lbl.cget("text")
    app._dual_win.destroy()
    app.root.destroy()

def test_home_yamaha_cad_shows_export_list(tmp_path):
    from unittest.mock import patch
    from gerber_ocr import home
    from gerber_ocr.home import HomeWindow
    from gerber_ocr.yamaha import TableRow, YSFD_MAGIC

    win = HomeWindow(tmp_path)
    win._cad_rows = [TableRow(refdes="R1", x=97.75, y=125.17, rotation=180, part="10k")]
    win.save_name.set("demo")
    shown = []
    with patch.object(home.messagebox, "showinfo", lambda *a, **k: shown.append(1)):
        win._yamaha_cad()
    assert not shown
    ew = getattr(win, "_export_win", None)
    assert ew is not None
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    labels = "\n".join(w.cget("text") for w in walk(ew) if w.winfo_class() == "Label")
    assert "Yamaha CAD" in labels
    lb = next(w for w in walk(ew) if w.winfo_class() == "Listbox")
    lines = [lb.get(i) for i in range(lb.size())]
    assert any("P,R1,97.7500,125.1700,180.000,10k" in s for s in lines)
    fdx = tmp_path / "demo_yamaha.fdx"
    assert fdx.is_file()
    assert fdx.read_bytes().startswith(YSFD_MAGIC)
    ew.destroy()
    win.root.destroy()


def test_dwg_cancel_pick_flashes_hud(tmp_path):
    from gerber_ocr.desktop import CadApp
    from gerber_ocr import viewer_tools

    dwg = tmp_path / "alone.dwg"
    dwg.write_bytes(b"AC1021" + b"\x00" * 80)
    app = CadApp(SAMPLES)
    app.root.update()
    with patch.object(viewer_tools.messagebox, "showinfo") as info, patch.object(
        viewer_tools.filedialog, "askopenfilename", return_value=""
    ), patch.object(viewer_tools.messagebox, "showerror"):
        app._load_files([str(dwg)], "board")
    info.assert_not_called()
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "DXF" in hud.cget("text")
    app.root.destroy()


def test_home_load_and_backup_flash_status(tmp_path):
    from gerber_ocr import home
    from gerber_ocr.home import HomeWindow

    csv = tmp_path / "cad.csv"
    csv.write_text("\u4f4d\u53f7,X(mm),Y(mm),\u65cb\u8f6c\nR1,1,2,0\n", encoding="utf-8")
    win = HomeWindow(tmp_path)
    shown = []
    with patch.object(home.messagebox, "showinfo", lambda *a, **k: shown.append(1)), patch.object(
        home.filedialog, "askopenfilename", return_value=str(csv)
    ):
        win._pick_csv()
    assert not shown
    assert "\u5df2\u8f7d\u5165" in win._status.cget("text")
    assert "1" in win._status.cget("text")
    src = tmp_path / "keep"
    src.mkdir()
    (src / "a.txt").write_text("x", encoding="utf-8")
    with patch.object(home.messagebox, "showinfo", lambda *a, **k: shown.append(1)), patch.object(
        home.filedialog, "askdirectory", return_value=str(src)
    ):
        win._backup()
    assert not shown
    assert "\u5df2\u5907\u4efd\u5230" in win._status.cget("text")
    win.root.destroy()


def test_home_xlsx_load_flash_status(tmp_path):
    from openpyxl import Workbook
    from gerber_ocr import home
    from gerber_ocr.home import HomeWindow

    xlsx = tmp_path / "cad.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["\u4f4d\u53f7", "X(mm)", "Y(mm)", "\u65cb\u8f6c"])
    ws.append(["R1", 1.25, 2.5, 90])
    wb.save(xlsx)
    win = HomeWindow(tmp_path)
    shown = []
    with patch.object(home.messagebox, "showinfo", lambda *a, **k: shown.append(1)), patch.object(
        home.filedialog, "askopenfilename", return_value=str(xlsx)
    ):
        win._pick_csv()
    assert not shown
    assert "\u5df2\u8f7d\u5165" in win._status.cget("text")
    assert "1" in win._status.cget("text")
    assert len(win._cad_rows) == 1
    assert win._cad_rows[0].refdes == "R1"
    assert abs(win._cad_rows[0].x - 1.25) < 1e-9
    win.root.destroy()


def test_home_ingest_xlsx_and_xls_together(tmp_path):
    from openpyxl import Workbook
    from gerber_ocr.home import HomeWindow

    cad = tmp_path / "cad.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["\u4f4d\u53f7", "X(mm)", "Y(mm)"])
    ws.append(["M7", 1.0, 2.0])
    ws.append(["M8", 3.0, 4.0])
    wb.save(cad)
    bom = tmp_path / "bom.xls"
    bom.write_bytes((Path(__file__).parent / "fixtures" / "video05_bom.xls").read_bytes())
    win = HomeWindow(tmp_path)
    win._ingest_tables([str(cad), str(bom)])
    assert len(win._cad_rows) == 2
    assert len(win._bom_rows) == 2
    text = win._status.cget("text")
    assert "CAD" in text and "BOM" in text
    assert "2" in text
    win.root.destroy()


def test_load_files_empty_flashes_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app._load_files([], "empty")
    app.root.update()
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "Gerber" in hud.cget("text")
    app.root.destroy()


def test_os_drop_skips_tables_keeps_board(tmp_path):
    from gerber_ocr.desktop import CadApp

    xlsx = tmp_path / "ignore.xlsx"
    xlsx.write_bytes(b"PK\x03\x04not-a-real-xlsx")
    app = CadApp(SAMPLES)
    app.root.update()
    before = list(app.files)
    app._on_os_drop([str(xlsx)])
    assert list(app.files) == before
    app.root.destroy()


def test_os_drop_folder_loads_111_and_flashes():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app.layer_name == "DS2L02196A"
    app._on_os_drop([str(SAMPLES / "111")])
    app.root.update()
    assert app.layer_name == "111"
    assert len(app.files) == 3
    assert all(Path(f).suffix.lower() == ".gbx" for f in app.files)
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u62d6\u5165" in hud.cget("text")
    assert "3" in hud.cget("text")
    app.root.destroy()


def test_home_drop_handler_reads_event_data(tmp_path):
    from gerber_ocr.home import HomeWindow

    csv = tmp_path / "cad.csv"
    csv.write_text("\u4f4d\u53f7,X(mm),Y(mm)\nR1,1,2\n", encoding="utf-8")
    win = HomeWindow(tmp_path)
    class Evt:
        data = str(csv)
    win._drop._file_drop_handler(Evt())
    assert len(win._cad_rows) == 1
    assert win._cad_rows[0].refdes == "R1"
    assert "\u5df2\u8f7d\u5165" in win._status.cget("text")
    win.root.destroy()


def test_delete_boxed_flashes_hud_not_dialog():
    from unittest.mock import patch
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    before = len(app.placements())
    assert before >= 3
    app._boxed = [0, 1]
    with patch("gerber_ocr.desktop.messagebox.askokcancel") as ask:
        app._delete_boxed()
        ask.assert_not_called()
    assert len(app.placements()) == before - 2
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5220\u9664\u9009\u4e2d\u5143\u4ef6" in hud.cget("text")
    assert "2" in hud.cget("text")
    app.root.destroy()


def test_delete_pads_and_undo_flash_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    i = next(n for n, p in enumerate(rows) if getattr(p, "pads", None))
    before = len(rows[i].pads)
    app._boxed = [i]
    app._pad_sel = [(i, 0)]
    app._delete_selected_pads()
    assert len(app.placements()[i].pads) == before - 1
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u5220\u9664\u710a\u76d8" in hud.cget("text")
    app._undo_pads()
    assert len(app.placements()[i].pads) == before
    assert "\u64a4\u9500\u5df2\u5220\u9664\u710a\u76d8" in hud.cget("text")
    app.root.destroy()


def test_ocr_index_caption_is_total_colon_current():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow, ocr_index_caption

    assert ocr_index_caption(62, 0) == "62:1"
    assert ocr_index_caption(62, 61) == "62:62"
    assert ocr_index_caption(0, 0) == "0:0"
    app = CadApp(SAMPLES)
    app.root.update()
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    n = len(dlg.order)
    assert n >= 3
    assert dlg.index_caption() == f"{n}:1"
    assert dlg.idx_lbl.cget("text") == f"{n}:1"
    found = False
    for item in dlg.view.find_all():
        if dlg.view.type(item) == "text" and dlg.view.itemcget(item, "text") == f"{n}:1":
            found = True
            break
    assert found
    dlg.show(n - 1)
    app.root.update()
    assert dlg.index_caption() == f"{n}:{n}"
    assert dlg.idx_lbl.cget("text") == f"{n}:{n}"
    assert int(dlg.size_scale.get()) >= 4
    dlg.win.destroy()
    app.root.destroy()


def test_alt_u_toggles_ocr_correction_window():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    assert app.placements()
    assert app.ocr_dlg is None or not getattr(getattr(app.ocr_dlg, "win", None), "winfo_exists", lambda: False)()
    app.toggle_ocr_correction()
    app.root.update()
    assert app.ocr_dlg is not None
    assert app.ocr_dlg.win.winfo_exists()
    app.toggle_ocr_correction()
    app.root.update()
    assert app.ocr_dlg is None
    app.toggle_ocr_correction()
    app.root.update()
    assert app.ocr_dlg is not None
    app.ocr_dlg.win.destroy()
    app.root.update()
    assert app.ocr_dlg is None
    app.root.destroy()


def test_ocr_scale_and_click_assigns_nearby_silk():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow

    app = CadApp(SAMPLES)
    app.root.update()
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    before = float(dlg.zoom_k)
    dlg.size_scale.set(20)
    app.root.update()
    assert abs(dlg.zoom_k - 2.0) < 1e-6
    dlg.size_scale.set(10)
    app.root.update()
    assert abs(dlg.zoom_k - 1.0) < 1e-6
    cur = dlg.order[dlg.idx]
    others = [h for h in dlg._silk_hits if h[5] != cur and (h[4] or "")]
    if not others:
        dlg.show(min(5, len(dlg.order) - 1))
        app.root.update()
        cur = dlg.order[dlg.idx]
        others = [h for h in dlg._silk_hits if h[5] != cur and (h[4] or "")]
    assert others
    hit = others[0]
    mx = int((hit[0] + hit[2]) / 2)
    my = int((hit[1] + hit[3]) / 2)
    assert dlg.pick_silk_at(mx, my)
    app.root.update()
    assert dlg.var.get().strip().upper() == hit[4].strip().upper()
    assert app.placements()[cur].refdes == hit[4].strip().upper()
    dlg.win.destroy()
    app.root.destroy()


def test_machine_control_dialog_saves_extra():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.packages import MACHINE_CONTROL_FIELDS

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_machine_control()
    app.root.update()
    win = getattr(app, "_mc_win", None)
    assert win is not None

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
    for _key, lab, _choices, _default in MACHINE_CONTROL_FIELDS:
        assert lab in labels
    vars_ = win._mc_vars
    vars_["vacuum_confirm"].set("\u4e0d\u6267\u884c")
    vars_["pre_pick"].set("\u6267\u884c")
    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
    btn.invoke()
    app.root.update()
    extra = dict(getattr(app.placements()[idx], "extra", None) or {})
    assert extra["vacuum_confirm"] == "\u4e0d\u6267\u884c"
    assert extra["pre_pick"] == "\u6267\u884c"
    assert extra["run_mode"] == "\u8d34\u88c5/\u6b63\u5f0f\u70b9\u80f6"
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u673a\u5668\u63a7\u5236" in hud.cget("text")
    app.root.destroy()


def test_bga_machine_control_tab_persists():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_bga_editor()
    app.root.update()
    win = getattr(app, "_bga_win", None)
    assert win is not None
    vars_ = getattr(win, "_mc_vars", None)
    assert vars_ is not None
    vars_["conveyor_y_speed"].set("\u6807\u51c6")
    vars_["skip_retry"].set("\u4f7f\u7528")

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u8bbe\u7f6e")
    btn.invoke()
    app.root.update()
    extra = dict(getattr(app.placements()[idx], "extra", None) or {})
    assert extra["conveyor_y_speed"] == "\u6807\u51c6"
    assert extra["skip_retry"] == "\u4f7f\u7528"
    win.destroy()
    app.root.destroy()


def test_teach_inspect_columns_put_machine_under_header():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.match import Placement
    from gerber_ocr.viewer_tools import _disp_w, teach_inspect_header

    app = CadApp(SAMPLES)
    app.root.update()
    p = Placement("QB16", 0.0, 0.0, 0, 0, 0, 0, 1, "geom", pads=(), library="153")
    p.extra = {"machine": "1-yg200", "run_mode": "\u8d34\u88c5/\u6b63\u5f0f\u70b9\u80f6"}
    app.result.placements.append(p)
    app.teach_inspect()
    win = app._teach_win
    lb = next(c for c in win.winfo_children() if c.winfo_class() == "Listbox")
    header = lb.get(0)
    assert header == teach_inspect_header()
    row = next(lb.get(i) for i in range(lb.size()) if "153QB16" in lb.get(i))
    assert _disp_w(header[:header.find("\u673a\u5668")]) == _disp_w(row[:row.find("1-yg200")])
    assert "\u9519\u8bef" in row
    assert "\u8d34\u88c5" in row
    win.destroy()
    app.root.destroy()


def test_dual_delete_boxed_drops_view_items_not_main():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    st = app._dual_views[0]
    app._dual_active = st
    main_n = len(app.placements())
    n0 = len(st["items"])
    assert n0 >= 3
    app._boxed = [0, 1]
    app._dual_delete_boxed()
    assert len(st["items"]) == n0 - 2
    assert len(app.placements()) == main_n
    assert app._boxed == []
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5220\u9664\u9009\u4e2d\u5143\u4ef6" in hud.cget("text")
    assert "2" in hud.cget("text")
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_delete_under_cross_drops_nearest_item():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    st = app._dual_views[0]
    app._dual_active = st
    n0 = len(st["items"])
    assert n0 >= 2
    target = st["items"][1]
    cx, cy = app._dual_mm_xy(st, target.x, target.y)
    st["cross"] = (cx, cy)
    keep = {id(p) for i, p in enumerate(st["items"]) if i != 1}
    app._dual_delete_under_cross()
    assert len(st["items"]) == n0 - 1
    assert {id(p) for p in st["items"]} == keep
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u5220\u9664\u9f20\u6807\u4e0b\u5143\u4ef6" in hud.cget("text")
    app._dual_win.destroy()
    app.root.destroy()


def test_dual_delete_key_shift_alt_and_pad_undo():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.viewer_tools import ALT, SHIFT

    app = CadApp(SAMPLES)
    app.root.update()
    app.open_front_back()
    app.root.update()
    st = app._dual_views[0]
    app._dual_active = st
    main_n = len(app.placements())
    pads = app._dual_select_pads(st, 0, 0, 20000, 20000)
    assert len(pads) >= 2
    n0 = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    st["pad_sel"] = [pads[0]]

    class Evt:
        def __init__(self, state):
            self.state = state

    app._dual_on_delete(Evt(ALT))
    n1 = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    assert n1 == n0 - 1
    hud = getattr(app, "_load_hud", None)
    assert hud is not None
    assert "\u5df2\u5220\u9664\u710a\u76d8" in hud.cget("text")
    app._dual_undo_pads()
    n2 = sum(len(getattr(p, "pads", None) or ()) for p in st["items"])
    assert n2 == n0
    assert "\u64a4\u9500\u5df2\u5220\u9664\u710a\u76d8" in hud.cget("text")
    n_items = len(st["items"])
    app._boxed = [0]
    app._dual_on_delete(Evt(SHIFT))
    assert len(st["items"]) == n_items - 1
    assert len(app.placements()) == main_n
    app._dual_win.destroy()
    app.root.destroy()


def test_ocr_delete_drops_one_selected_glyph():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow, ocr_split_char_boxes

    boxes = ocr_split_char_boxes(0, 0, 40, 10, "R5P6")
    assert [b[4] for b in boxes] == list("R5P6")
    app = CadApp(SAMPLES)
    app.root.update()
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    pi = dlg.order[dlg.idx]
    item = app.placements()[pi]
    item.refdes = "R5P6"
    item.ocr_text = "R5P6"
    dlg.var.set("R5P6")
    dlg._char_sel = None
    dlg.show(dlg.idx)
    app.root.update()
    chars = [h for h in dlg._char_hits if h[5] == pi]
    assert len(chars) >= 4
    last = [h for h in chars if h[6] == 3]
    assert last
    h = last[0]
    assert dlg.pick_char_at((h[0] + h[2]) / 2, (h[1] + h[3]) / 2)
    assert dlg._char_sel is not None
    dlg._on_ocr_delete()
    app.root.update()
    assert app.placements()[pi].refdes == "R5P"
    assert dlg.var.get() == "R5P"
    dlg.win.destroy()
    app.root.destroy()



def test_bga_feeder_combobox_and_lib_table_columns():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.library import FEEDER_TYPES, LIB_TABLE_COLUMNS, default_common_parts, lib_table_values

    assert "8mm\u5e26\u5f0f" in FEEDER_TYPES
    assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in FEEDER_TYPES
    assert "\u5143\u4ef6\u7c7b\u522b" in LIB_TABLE_COLUMNS
    parts = default_common_parts()
    assert any(p.library == "502" and p.name == "R0805" for p in parts)
    row = lib_table_values(next(p for p in parts if p.library == "255" and p.name == "BGA"), 0)
    assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in row
    assert "\u5012\u88c5\u82af\u7247" in row
    app = CadApp(SAMPLES)
    app.root.update()
    app._lib_root = Path("/tmp/gerber-lib-table-test")
    Path("/tmp/gerber-lib-table-test").mkdir(parents=True, exist_ok=True)
    rows = app.placements()
    idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
    app._sel_i = idx
    app.open_bga_editor()
    win = app._bga_win

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    boxes = [w for w in walk(win) if w.winfo_class() == "TCombobox"]
    assert boxes
    vals = list(boxes[0].cget("values"))
    assert "8mm\u5e26\u5f0f" in vals
    assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in vals
    common_btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "COMMON\u6570\u636e\u5e93")
    common_btn.invoke()
    app.root.update()
    dlg = next(w for w in win.winfo_children() if w.winfo_class() == "Toplevel")
    tree = next(w for w in walk(dlg) if w.winfo_class() == "Treeview")
    heads = [tree.heading(c)["text"] for c in tree["columns"]]
    assert heads == list(LIB_TABLE_COLUMNS)
    texts = [" ".join(str(v) for v in tree.item(i)["values"]) for i in tree.get_children()]
    assert any("8mm\u5e26\u5f0f" in r and "\u6807\u51c6\u7247\u5f0f\u5143\u4ef6" in r for r in texts)
    win.destroy()
    app.root.destroy()


def test_rotate_board_entry_turns_gerber_layer():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    try:
        layers = [L for L in app.view_layers if L.kind == "gerber"]
        assert layers
        for layer in layers:
            layer.angle = 0.0
        item = app.placements()[0]
        rot0 = float(item.rotation)
        app.rotate_board_entry(90)
        app.root.update()
        assert all(abs((float(L.angle) % 360) - 90.0) < 1e-6 for L in layers)
        hud = app._load_hud.cget("text")
        assert "\u8fdb\u677f\u65b9\u5f0f" in hud
        assert "90" in hud
        after = app.placements()[0]
        assert abs((float(after.rotation) - rot0 - 90.0) % 360) < 1e-6
        app.result.placements = []
        app._sel_i = None
        app._boxed = []
        app._nudge_angle(90)
        app.root.update()
        assert "\u6ca1\u6709\u5143\u4ef6" in app._load_hud.cget("text")
    finally:
        app.root.destroy()


def test_dual_edit_component_keeps_main_until_apply():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    try:
        app.root.update()
        app.open_front_back()
        app.root.update()
        st = app._dual_views[0]
        app._dual_active = st
        app._sel_i = 0
        app._boxed = [0]
        main = app.placements()[0]
        view = st["items"][0]
        assert id(main) != id(view)
        main_ref = main.refdes
        main_x = float(main.x)
        app.edit_component()
        app.root.update()
        win = getattr(app, "_edit_win", None)
        assert win is not None

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        entries = [w for w in walk(win) if w.winfo_class() == "Entry"]
        assert entries
        entries[0].delete(0, "end")
        entries[0].insert(0, "DUAL1")
        entries[1].delete(0, "end")
        entries[1].insert(0, "12.3456")
        btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
        btn.invoke()
        app.root.update()
        assert st["items"][0].refdes == "DUAL1"
        assert abs(float(st["items"][0].x) - 12.3456) < 1e-6
        assert app.placements()[0].refdes == main_ref
        assert abs(float(app.placements()[0].x) - main_x) < 1e-6
        hud = getattr(app, "_load_hud", None)
        assert hud is not None
        assert "\u5df2\u7f16\u8f91\u5143\u4ef6" in hud.cget("text")
        lb = getattr(app, "_dual_list", None)
        assert lb is not None
        assert any("12.346" in lb.get(i) for i in range(lb.size()))
        app.apply_front_back()
        app.root.update()
        assert app.placements()[0].refdes == "DUAL1"
        assert abs(float(app.placements()[0].x) - 12.3456) < 1e-6
    finally:
        for name in ("_edit_win", "_dual_win"):
            win = getattr(app, name, None)
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass
        app.root.destroy()


def test_dual_machine_control_keeps_main_until_apply():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    try:
        app.root.update()
        app.open_front_back()
        app.root.update()
        st = app._dual_views[0]
        app._dual_active = st
        app._sel_i = 0
        app._boxed = [0]
        main = app.placements()[0]
        view = st["items"][0]
        main_extra = dict(getattr(main, "extra", None) or {})
        app.open_machine_control()
        app.root.update()
        win = getattr(app, "_mc_win", None)
        assert win is not None

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        vars_ = win._mc_vars
        vars_["vacuum_confirm"].set("\u4e0d\u6267\u884c")
        vars_["pre_pick"].set("\u6267\u884c")
        btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
        btn.invoke()
        app.root.update()
        view_ex = dict(getattr(st["items"][0], "extra", None) or {})
        main_ex = dict(getattr(app.placements()[0], "extra", None) or {})
        assert view_ex.get("vacuum_confirm") == "\u4e0d\u6267\u884c"
        assert view_ex.get("pre_pick") == "\u6267\u884c"
        assert main_ex.get("vacuum_confirm") != "\u4e0d\u6267\u884c"
        assert (getattr(app.placements()[0], "extra", None) or {}).get("vacuum_confirm") != "\u4e0d\u6267\u884c"
        hud = getattr(app, "_load_hud", None)
        assert hud is not None
        assert "\u673a\u5668\u63a7\u5236" in hud.cget("text")
        app.apply_front_back()
        app.root.update()
        saved = dict(getattr(app.placements()[0], "extra", None) or {})
        assert saved.get("vacuum_confirm") == "\u4e0d\u6267\u884c"
        assert saved.get("pre_pick") == "\u6267\u884c"
    finally:
        for name in ("_mc_win", "_dual_win"):
            win = getattr(app, name, None)
            if win is not None:
                try:
                    win.destroy()
                except Exception:
                    pass
        app.root.destroy()


def test_dual_same_kind_and_copy_size_flash_hud():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    try:
        app.root.update()
        app.open_front_back()
        app.root.update()
        st = app._dual_views[0]
        app._dual_active = st
        app._sel_i = 0
        app._boxed = [0]
        app._dual_select_same_kind()
        app.root.update()
        hud = getattr(app, "_load_hud", None)
        assert hud is not None
        assert "\u5df2\u9009\u540c\u7c7b" in hud.cget("text")
        assert len(app._boxed) >= 1
        app._dual_copy_size()
        app.root.update()
        assert "\u5df2\u540c\u5bbd\u9ad8" in app._load_hud.cget("text")
    finally:
        win = getattr(app, "_dual_win", None)
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        app.root.destroy()


def test_lib_table_double_click_edits_feeder_kind():
    import tkinter as tk
    from gerber_ocr.library import (
        begin_lib_cell_edit,
        default_common_parts,
        load_db,
        pack_lib_table,
        save_db,
    )

    root = tk.Tk()
    tmp = Path("/tmp/gerber-lib-cell-edit")
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        root.geometry("920x420+40+40")
        parts = default_common_parts()
        tree = pack_lib_table(root, parts, on_commit=lambda *a: save_db(parts, "common", tmp))
        root.update()
        wdg = begin_lib_cell_edit(tree, "0", "feeder")
        assert wdg is not None
        assert wdg.winfo_class() == "TCombobox"
        vals = list(wdg.cget("values"))
        assert "8mm\u5e26\u5f0f" in vals
        assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in vals
        wdg.set("\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668")
        wdg.event_generate("<<ComboboxSelected>>")
        root.update()
        assert parts[0].feeder == "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668"
        row = [str(v) for v in tree.item("0")["values"]]
        assert "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668" in row
        wdg = begin_lib_cell_edit(tree, "0", "kind")
        assert wdg is not None
        assert wdg.winfo_class() == "TCombobox"
        wdg.set("\u5012\u88c5\u82af\u7247")
        wdg.event_generate("<<ComboboxSelected>>")
        root.update()
        assert parts[0].kind == "\u5012\u88c5\u82af\u7247"
        saved = load_db("common", tmp)
        assert saved[0].feeder == "\u81ea\u52a8\u6258\u76d8\u4ea4\u6362\u5668"
        assert saved[0].kind == "\u5012\u88c5\u82af\u7247"
    finally:
        root.destroy()


def test_board_entry_dialog_sets_absolute_angle():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    try:
        app.root.update()
        layers = [L for L in app.view_layers if L.kind == "gerber"]
        assert layers
        for layer in layers:
            layer.angle = 0.0
        app.set_board_entry(90)
        app.root.update()
        assert all(abs((float(L.angle) % 360) - 90.0) < 1e-6 for L in layers)
        assert abs(float(app._board_entry) - 90.0) < 1e-6
        lbl = getattr(app, "_board_entry_lbl", None)
        assert lbl is not None
        assert "90" in lbl.cget("text")
        app.open_board_entry()
        app.root.update()
        win = getattr(app, "_board_entry_win", None)
        assert win is not None

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        labels = [w.cget("text") for w in walk(win) if w.winfo_class() == "Label"]
        assert "\u8fdb\u677f\u65b9\u5f0f" in labels
        radios = [w.cget("text") for w in walk(win) if w.winfo_class() == "Radiobutton"]
        assert any(t.startswith("0") for t in radios)
        assert any("180" in t for t in radios)
        win._entry_var.set(180)
        btn = next(w for w in walk(win) if w.winfo_class() == "Button" and w.cget("text") == "\u786e\u5b9a")
        btn.invoke()
        app.root.update()
        assert all(abs((float(L.angle) % 360) - 180.0) < 1e-6 for L in layers)
        assert abs(float(app._board_entry) - 180.0) < 1e-6
        hud = getattr(app, "_load_hud", None)
        assert hud is not None
        assert "\u8fdb\u677f\u65b9\u5f0f" in hud.cget("text")
        assert "90" in hud.cget("text") or "180" in hud.cget("text")
        texts = [w.cget("text") for w in walk(app.root) if w.winfo_class() in ("Button", "Label")]
        assert "\u8fdb\u677f\u65b9\u5f0f" in texts
        assert any(t.startswith("90") for t in texts)
    finally:
        win = getattr(app, "_board_entry_win", None)
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        app.root.destroy()


def test_feeder_catalog_updates_bga_combobox_and_table():
    import tkinter as tk
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.library import (
        begin_lib_cell_edit,
        default_common_parts,
        load_feeder_types,
        open_feeder_catalog,
        pack_lib_table,
    )

    import shutil
    tmp = Path("/tmp/gerber-feeder-cat-ui")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    extra = "44mm" + "\u5e26\u5f0f"
    tape = "8mm" + "\u5e26\u5f0f"
    app = CadApp(SAMPLES)
    try:
        app.root.update()
        app._lib_root = tmp
        rows = app.placements()
        idx = max(range(len(rows)), key=lambda i: len(list(getattr(rows[i], "pads", None) or ())))
        app._sel_i = idx
        app.open_bga_editor()
        win = app._bga_win
        assert win is not None

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        btn = next(
            w
            for w in walk(win)
            if w.winfo_class() == "Button" and w.cget("text") == "\u4f9b\u6599\u5668\u79cd\u7c7b"
        )
        btn.invoke()
        app.root.update()
        cat = getattr(win, "_feeder_cat_win", None)
        assert cat is not None
        assert cat.title() == app.root.title()
        labels = [w.cget("text") for w in walk(cat) if w.winfo_class() == "Label"]
        assert "\u4f9b\u6599\u5668\u79cd\u7c7b" in labels
        lbs = [w for w in walk(cat) if w.winfo_class() == "Listbox"]
        assert lbs
        names = list(lbs[0].get(0, "end"))
        assert tape in names
        ent = next(w for w in walk(cat) if w.winfo_class() == "Entry")
        ent.delete(0, "end")
        ent.insert(0, extra)
        add_btn = next(
            w for w in walk(cat) if w.winfo_class() == "Button" and w.cget("text") == "\u6dfb\u52a0"
        )
        add_btn.invoke()
        app.root.update()
        names = list(lbs[0].get(0, "end"))
        assert extra in names
        boxes = [w for w in walk(win) if w.winfo_class() == "TCombobox"]
        assert boxes
        assert extra in list(boxes[0].cget("values"))
        assert extra in load_feeder_types(tmp)
        for i, n in enumerate(lbs[0].get(0, "end")):
            if n == tape:
                lbs[0].selection_clear(0, "end")
                lbs[0].selection_set(i)
                lbs[0].see(i)
                break
        del_btn = next(
            w for w in walk(cat) if w.winfo_class() == "Button" and w.cget("text") == "\u5220\u9664"
        )
        del_btn.invoke()
        app.root.update()
        assert tape not in list(lbs[0].get(0, "end"))
        assert extra in list(boxes[0].cget("values"))
        assert tape not in load_feeder_types(tmp)
        dlg = tk.Toplevel(app.root)
        dlg.geometry("920x420+40+40")
        parts = default_common_parts()
        tree = pack_lib_table(dlg, parts, lib_root=tmp)
        dlg.update()
        wdg = begin_lib_cell_edit(tree, "0", "feeder")
        assert wdg is not None
        vals = list(wdg.cget("values"))
        assert extra in vals
        assert tape not in vals
        dlg.destroy()
    finally:
        for name in ("_bga_win",):
            w = getattr(app, name, None)
            if w is not None:
                try:
                    w.destroy()
                except Exception:
                    pass
        try:
            app.root.destroy()
        except Exception:
            pass


def test_open_feeder_catalog_standalone_dialog():
    import tkinter as tk
    from gerber_ocr.library import APP_TITLE, FEEDER_TYPES, load_feeder_types, open_feeder_catalog

    import shutil
    tmp = Path("/tmp/gerber-feeder-cat-standalone")
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    extra = "56mm" + "\u5e26\u5f0f"
    seen = []
    root = tk.Tk()
    try:
        root.geometry("200x80+20+20")
        cat = open_feeder_catalog(root, tmp, on_change=lambda v: seen.append(tuple(v)))
        root.update()
        assert cat.title() == APP_TITLE

        def walk(w):
            yield w
            for c in w.winfo_children():
                yield from walk(c)

        labels = [w.cget("text") for w in walk(cat) if w.winfo_class() == "Label"]
        assert "\u4f9b\u6599\u5668\u79cd\u7c7b" in labels
        ent = next(w for w in walk(cat) if w.winfo_class() == "Entry")
        ent.delete(0, "end")
        ent.insert(0, extra)
        add_btn = next(
            w for w in walk(cat) if w.winfo_class() == "Button" and w.cget("text") == "\u6dfb\u52a0"
        )
        add_btn.invoke()
        root.update()
        assert seen
        assert extra in seen[-1]
        assert extra in load_feeder_types(tmp)
        for d in FEEDER_TYPES:
            assert d in load_feeder_types(tmp)
    finally:
        try:
            root.destroy()
        except Exception:
            pass


def test_board_entry_cycles_0_90_180_270_wraps_to_0():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    try:
        app.root.update()
        layers = [L for L in app.view_layers if L.kind == "gerber"]
        assert layers
        for layer in layers:
            layer.angle = 0.0
        seen = []
        for expect in (90, 180, 270, 0):
            app.rotate_board_entry(90)
            app.root.update()
            seen.append(int(round(float(app._board_entry))) % 360)
            assert abs((float(app._board_entry) % 360.0) - float(expect)) < 1e-6
            lbl = getattr(app, "_board_entry_lbl", None)
            assert lbl is not None
            assert lbl.cget("text") == ("\u8fdb\u677f {0:g}".format(expect) + chr(176))
            hud = getattr(app, "_load_hud", None)
            assert hud is not None
            want = "\u8fdb\u677f\u65b9\u5f0f {0:g}".format(expect) + chr(176)
            assert hud.cget("text") == want
            btns = getattr(app, "_board_entry_btns", None) or {}
            assert set(btns) == {0, 90, 180, 270}
            on = btns[expect]
            assert on.cget("bg").lower() == "#f2e14a"
            for deg, btn in btns.items():
                if deg != expect:
                    assert btn.cget("bg").lower() != "#f2e14a"
        assert seen == [90, 180, 270, 0]
        assert all(abs((float(L.angle) % 360.0) - 0.0) < 1e-6 for L in layers)
    finally:
        app.root.destroy()


def test_f9_flash_keeps_align_and_rotate_phrases():
    from gerber_ocr.desktop import CadApp

    aligned = "\u56fe\u7eb8\u5df2\u5bf9\u9f50"
    rotated = "\u56fe\u7eb8\u5df2\u65cb\u8f6c\u5bf9\u9f50"
    app = CadApp(SAMPLES)
    try:
        app.root.update()
        gerber_i = next(i for i, layer in enumerate(app.view_layers) if layer.kind == "gerber")
        layer = app.view_layers[gerber_i]
        app._layer_sel = gerber_i
        layer.selectable = False
        layer.angle = 0.0
        app.cross = (10, 20)

        def _mm(cx, cy):
            return {
                (10, 20): (1.0, 2.0),
                (30, 40): (4.0, 6.0),
                (1, 1): (5.0, 6.0),
                (2, 2): (4.0, 7.0),
            }.get((cx, cy), (0.0, 0.0))

        app._canvas_to_mm = _mm
        app._teach_at_cross()
        app.cross = (30, 40)
        app._teach_at_cross()
        app.root.update()
        assert app._overlay_align_msg == aligned
        hud = getattr(app, "_load_hud", None)
        assert hud is not None
        assert hud.cget("text") == aligned
        app.cross = (1, 1)
        app._teach_at_cross()
        app.cross = (2, 2)
        app._teach_at_cross()
        app.root.update()
        assert app._overlay_align_msg == rotated
        assert hud.cget("text") == rotated
    finally:
        app.root.destroy()


def test_ocr_show_keeps_main_pan():
    from gerber_ocr.desktop import CadApp, OcrCorrectionWindow

    app = CadApp(SAMPLES)
    app.root.update()
    before = tuple(app.pan)
    dlg = OcrCorrectionWindow(app)
    app.root.update()
    dlg.show(min(8, len(dlg.order) - 1))
    app.root.update()
    assert tuple(app.pan) == before
    dlg.win.destroy()
    app.root.destroy()


def test_mouse_move_does_not_move_origin():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.origin_mm = (3.0, 4.0)
    for i in range(40):
        app._on_move(_Evt(120 + i, 180))
    assert app.origin_mm == (3.0, 4.0)
    app.root.destroy()


def test_coord_markers_use_red_stipple_outline():
    from gerber_ocr.desktop import COORD_MARKER_HEX, CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.grab_coords()
    app.root.update()
    assert app.marker_color.lower() == COORD_MARKER_HEX
    rects = [i for i in app.canvas.find_withtag("labels") if app.canvas.type(i) == "rectangle"]
    assert rects
    sample = rects[0]
    assert app.canvas.itemcget(sample, "outline").lower() == COORD_MARKER_HEX
    assert app.canvas.itemcget(sample, "stipple") == "gray50"
    app.root.destroy()



def test_move_entry_bar_is_above_status_not_overlapping():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800+20+20")
    app.root.update()
    assert app._move_lbl is not None
    assert app._rel_lbl is not None
    host = app._toolbar_host
    cur = app._move_lbl
    found = False
    for _ in range(8):
        cur = cur.nametowidget(cur.winfo_parent())
        if cur is host:
            found = True
            break
    assert found
    assert int(app._rel_lbl.winfo_rooty()) - int(app._move_lbl.winfo_rooty()) > 24
    texts = []
    foot = app._rel_lbl.nametowidget(app._rel_lbl.winfo_parent())
    for w in foot.winfo_children():
        try:
            texts.append(str(w.cget("text")))
        except tk.TclError:
            pass
    assert not any(t.startswith("0.010") or t == "90" + chr(176) for t in texts)
    meta = app._status_meta
    assert meta is not None
    rel_r = int(app._rel_lbl.winfo_rootx()) + int(app._rel_lbl.winfo_width())
    meta_l = int(meta.winfo_rootx())
    assert meta_l >= rel_r - 2, (rel_r, meta_l)
    app.root.geometry("960x600+20+20")
    app.root.update()
    rel_r = int(app._rel_lbl.winfo_rootx()) + int(app._rel_lbl.winfo_width())
    meta_l = int(meta.winfo_rootx())
    assert meta_l >= rel_r - 2, (rel_r, meta_l, app._rel_lbl.winfo_width(), meta.winfo_width())
    app.root.destroy()
