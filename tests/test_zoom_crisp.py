import os
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from gerber_ocr.gerber import parse_gerber, query_geom_ids
from gerber_ocr.view_input import generate_tk_button_wheel, generate_tk_mousewheel
from gerber_ocr.render import rasterize_layers
from gerber_ocr.view_layers import layer_vector_window

SAMPLES = Path("/workspace")
DS2 = SAMPLES / "DS2L02196A"


def _silk_layer():
    path = next(p for p in DS2.iterdir() if p.is_file() and "SY" in p.name.upper())
    return parse_gerber(str(path))


def _block_edge_score(arr: np.ndarray, z: int) -> float:
    g = arr.astype(np.int16).mean(axis=2) if arr.ndim == 3 else arr.astype(np.int16)
    xs = np.where(np.abs(np.diff(g, axis=1)) > 18)[1]
    if len(xs) < 30:
        return 0.0
    mods = xs % int(z)
    return float(np.mean((mods == 0) | (mods == int(z) - 1)))


def _center_on_pad(app, zoom: float) -> None:
    from gerber_ocr.render import mm_to_px

    item = next(p for p in app.placements() if getattr(p, "pads", None))
    h = app.board_image.height
    px, py = mm_to_px(item.x, item.y, app.origin, app.ppm, h)
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    app.view_zoom = float(zoom)
    app.pan = [cw / 2 - px * zoom, ch / 2 - py * zoom]


def test_geom_index_culls_silk_window():
    layer = _silk_layer()
    assert len(layer.draws) > 8000
    idx = layer.ensure_geom_index()
    bx0, by0, bx1, by1 = layer.bounds
    cx = (bx0 + bx1) / 2.0
    cy = (by0 + by1) / 2.0
    win = (cx - 10.0, cy - 8.0, cx + 10.0, cy + 8.0)
    ids = query_geom_ids(idx.draws, idx.n_draws, *win, idx.cell)
    assert len(ids) < len(layer.draws) * 0.12
    assert 40 < len(ids) < 6000


def test_indexed_window_matches_full_scan():
    layer = _silk_layer()
    bx0, by0, bx1, by1 = layer.bounds
    cx = (bx0 + bx1) / 2.0
    cy = (by0 + by1) / 2.0
    win = (cx - 6.0, cy - 5.0, cx + 6.0, cy + 5.0)
    indexed, _, _ = rasterize_layers(
        [layer], dpi=200, pad_mm=0.0, bounds=win, size=(80, 64)
    )
    with patch("gerber_ocr.render._index_window", return_value=(None, None, None)):
        full, _, _ = rasterize_layers(
            [layer], dpi=200, pad_mm=0.0, bounds=win, size=(80, 64)
        )
    a = np.array(indexed) > 20
    b = np.array(full) > 20
    union = float((a | b).sum()) or 1.0
    assert float((a & b).sum()) / union > 0.98
    assert indexed.size == (80, 64)


def test_negative_polarity_still_vectors():
    from gerber_ocr.view_layers import ViewLayer

    layer = _silk_layer()
    vl = ViewLayer(
        "sy",
        "sy.gbr",
        "gerber",
        (248, 248, 255),
        parsed=layer,
        view_kind="silk",
        positive=False,
    )
    assert layer_vector_window(vl)


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_hires_viewport_is_sharper_than_lores():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    _center_on_pad(app, 8.0)
    lo, _, _ = app._make_viewport(hires=False)
    hi, _, _ = app._make_viewport(hires=True)
    app.root.destroy()
    lo_a = np.array(lo)
    hi_a = np.array(hi)
    assert hi.size[0] <= 1280 + 24
    assert hi.size[1] <= 800 + 24
    assert _block_edge_score(lo_a, 8) > 0.85
    assert _block_edge_score(hi_a, 8) < 0.55
    assert float(np.abs(lo_a.astype(int) - hi_a.astype(int)).mean()) > 4.0


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_zoom_32_stays_canvas_sized_and_crisp():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)

    class _E:
        x = cw // 2
        y = ch // 2
        delta = 120

    _center_on_pad(app, 1.0)
    for _ in range(40):
        app._zoom(1.12, _E())
    assert app.view_zoom > 16.0
    assert app.view_zoom <= 64.0
    _center_on_pad(app, 32.0)
    app._apply_zoom()
    app.root.update()
    assert app.tk_board.width() <= cw + 24
    assert app.tk_board.height() <= ch + 24
    hi, _, _ = app._make_viewport(hires=True)
    lo, _, _ = app._make_viewport(hires=False)
    app.root.destroy()
    hi_a = np.array(hi)
    lo_a = np.array(lo)
    assert float(np.abs(lo_a.astype(int) - hi_a.astype(int)).mean()) > 4.0
    h, w = hi_a.shape[:2]
    mid_hi = hi_a[h // 2 - 80 : h // 2 + 80, w // 2 - 80 : w // 2 + 80]
    mid_lo = lo_a[h // 2 - 80 : h // 2 + 80, w // 2 - 80 : w // 2 + 80]
    assert float(np.abs(mid_lo.astype(int) - mid_hi.astype(int)).mean()) > 8.0


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_pan_does_not_rebuild_photo_until_idle():
    from gerber_ocr.desktop import CadApp

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    app = CadApp(SAMPLES)
    app.root.update()
    photo = app.tk_board
    app._pan_start(_Evt(120, 140))
    app._pan_move(_Evt(160, 170))
    assert app.tk_board is photo
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_indexed_hires_viewport_is_interactive():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    _center_on_pad(app, 8.0)
    app._make_viewport(hires=True)
    times = []
    for _ in range(8):
        t0 = time.perf_counter()
        app._make_viewport(hires=True)
        times.append(time.perf_counter() - t0)
    app.root.destroy()
    median = sorted(times)[len(times) // 2]
    assert median < 0.045, times


def test_blit_board_does_not_force_hires_from_zoom():
    from gerber_ocr import desktop

    src = Path(desktop.__file__).read_text(encoding="utf-8")
    i = src.find("def _blit_board")
    j = src.find("def _sync_frame")
    body = src[i:j]
    assert "or float(self.view_zoom)" not in body
    assert "hires=bool(hires)" in body


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_live_zoom_blit_is_lores_not_vector():
    from unittest.mock import patch

    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    _center_on_pad(app, 8.0)
    with patch.object(app, "_raster_viewport", wraps=app._raster_viewport) as raster:
        app._blit_board(hires=False)
        raster.assert_not_called()
        app._blit_board(hires=True)
        raster.assert_called()
    app.root.destroy()


class _Wheel:
    def __init__(self, x, y, delta=0, num=0, widget=None):
        self.x = x
        self.y = y
        self.delta = delta
        self.num = num
        self.widget = widget


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_wheel_zoom_in_out_and_precision_delta():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    app.view_zoom = 2.0
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=120, widget=app.canvas))
    assert abs(app.view_zoom - 2.0 * 1.12) < 1e-9
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=-120, widget=app.canvas))
    assert abs(app.view_zoom - 2.0) < 1e-6
    z = app.view_zoom
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=30, widget=app.canvas))
    assert z < app.view_zoom < z * 1.12
    app.view_zoom = 2.0
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=0, num=5, widget=app.canvas))
    assert abs(app.view_zoom - 2.0 / 1.12) < 1e-9
    app.view_zoom = 2.0
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=0, num=4, widget=app.canvas))
    assert abs(app.view_zoom - 2.0 * 1.12) < 1e-9
    z = app.view_zoom
    app._wheel_ts = time.perf_counter()
    app._wheel_kind = "btn"
    app._wheel_factor = 1.12
    app._on_wheel(_Wheel(cw // 2, ch // 2, delta=120, widget=app.canvas))
    assert abs(app.view_zoom - z) < 1e-12
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_wheel_keeps_cursor_anchor():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.view_zoom = 2.0
    app.pan = [80.0, 90.0]
    x, y = 220.0, 180.0
    app._zoom(1.12, _Wheel(x, y, delta=120, widget=app.canvas))
    k = 1.12
    assert abs(app.view_zoom - 2.0 * k) < 1e-9
    assert abs(app.pan[0] - (x - (x - 80.0) * k)) < 1e-6
    assert abs(app.pan[1] - (y - (y - 90.0) * k)) < 1e-6
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_global_wheel_from_hud_zooms_without_canvas_double():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    z = app.view_zoom
    app._on_global_wheel(_Wheel(40, 20, delta=120, widget=app.hud))
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    # bind_all must still zoom when Tk tags the canvas but the widget bind
    # did not run (Windows without canvas focus). One notch, not a no-op.
    z = app.view_zoom
    app._on_global_wheel(_Wheel(40, 20, delta=120, num="??", widget=app.canvas))
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_tk_mousewheel_event_generate_changes_zoom_and_hud():
    """Closest portable stand-in for WM_MOUSEWHEEL / SendInput.

    Tk type=38 MouseWheel with delta=±120 and num='??' — the same Event
    payload Windows builds from a system wheel. Linux CI cannot inject a
    real SendInput packet; that path is the Win32 mouse stream, not Tk.
    """
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    assert app.board_image is not None
    assert app.zoom_lbl.cget("text") == "160:1"
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    x, y = cw // 2, ch // 2
    z0 = float(app.view_zoom)

    generate_tk_mousewheel(app.canvas, delta=120, x=x, y=y)
    app.root.update()
    assert abs(app.view_zoom - z0 * 1.12) < 1e-9
    hud = app.zoom_lbl.cget("text")
    assert hud != "160:1"
    assert hud == f"{int(app.view_zoom * 160)}:1"

    generate_tk_mousewheel(app.canvas, delta=-120, x=x, y=y)
    app.root.update()
    assert abs(app.view_zoom - z0) < 1e-6
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_tk_mousewheel_without_canvas_widget_bind():
    """Windows often delivers MouseWheel only through bind_all."""
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    app.canvas.unbind("<MouseWheel>")
    z = float(app.view_zoom)
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    generate_tk_mousewheel(app.canvas, delta=120, x=cw // 2, y=ch // 2)
    app.root.update()
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_tk_mousewheel_on_root_and_button4_os_path():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    x, y = cw // 2, ch // 2
    z = float(app.view_zoom)
    generate_tk_mousewheel(app.root, delta=120, x=x, y=y)
    app.root.update()
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    z = float(app.view_zoom)
    app._wheel_ts = 0.0
    generate_tk_button_wheel(app.canvas, up=True, x=x, y=y)
    app.root.update()
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    app.root.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_tk_mousewheel_from_withdrawn_home_master():
    """Portable build starts Home then CadApp Toplevel; Home may keep focus."""
    import tkinter as tk

    from gerber_ocr.desktop import CadApp

    home = tk.Tk()
    home.title("Gerber 位号识别")
    app = CadApp(SAMPLES, master=home)
    home.withdraw()
    app.root.update()
    try:
        home.focus_force()
    except tk.TclError:
        pass
    app.root.update()
    z = float(app.view_zoom)
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    generate_tk_mousewheel(app.canvas, delta=120, x=cw // 2, y=ch // 2)
    app.root.update()
    assert abs(app.view_zoom - z * 1.12) < 1e-9
    app.root.destroy()
    home.destroy()


@pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")
def test_on_move_updates_crosshair_without_blit():
    from gerber_ocr.desktop import CadApp

    class _Evt:
        def __init__(self, x, y):
            self.x = x
            self.y = y

    app = CadApp(SAMPLES)
    app.root.update()
    photo = app.tk_board
    t0 = time.perf_counter()
    for i in range(80):
        app._on_move(_Evt(180 + i, 210))
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 40, elapsed_ms
    assert app.tk_board is photo
    assert abs(app.canvas.coords(app._id_h)[1] - 210) < 1.5
    assert app._hair_h is None
    hy = app.canvas.coords(app._id_h)
    assert hy[2] > hy[0] + 10
    app.root.destroy()

