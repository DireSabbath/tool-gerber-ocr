import os
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")
LV = SAMPLES / "111"


def _load_111():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.geometry("1280x800")
    app.root.update()
    app._load_dir(LV)
    app.root.update()
    return app


def test_zoom_photo_stays_within_canvas():
    app = _load_111()
    cw = max(app.canvas.winfo_width(), 2)
    ch = max(app.canvas.winfo_height(), 2)
    app.view_zoom = 8.0
    app.pan = [40.0, 40.0]
    app._apply_zoom()
    app.root.update()
    assert app.tk_board.width() <= cw + 24
    assert app.tk_board.height() <= ch + 24
    shown, _x, _y = app._make_viewport(hires=False)
    assert shown.width <= cw + 24
    assert shown.height <= ch + 24
    app.root.destroy()


def test_marquee_invert_is_white_not_green():
    app = _load_111()
    app.grab_coords()
    app.root.update()
    item = next(p for p in app.placements() if getattr(p, "pads", None))
    box = app._mm_rect_to_canvas(
        (
            item.x - 1.2,
            item.y - 1.2,
            item.x + 1.2,
            item.y + 1.2,
        )
    )
    packed = app._invert_region_array(*box)
    assert packed is not None
    crop, _ix, _iy, _z = packed
    gfx = crop.max(axis=2) >= 250
    assert np.any(gfx), "selected gerber pixels should become white"
    white = crop[gfx]
    assert white[:, 0].min() >= 250
    assert white[:, 1].min() >= 250
    assert white[:, 2].min() >= 250
    # 旧实现 255-紫 ≈ 绿：G 明显高于 R/B。白色则三通道接近。
    assert abs(int(white[:, 1].mean()) - int(white[:, 0].mean())) < 8
    app.root.destroy()


def test_boxed_pads_use_rotated_polygons_on_111():
    app = _load_111()
    app.grab_coords()
    app.root.update()
    assert app._pad_shapes
    rotated = 0
    for _x, _y, pts in app._pad_shapes:
        if len(pts) < 4:
            continue
        dx = pts[1][0] - pts[0][0]
        dy = pts[1][1] - pts[0][1]
        if abs(dx) > 0.2 and abs(dy) > 0.2:
            rotated += 1
    assert rotated > 40
    item = next(
        p for p in app.placements() if getattr(p, "pads", None) and p.pad_count == 2
    )
    cx, cy = app._mm_to_canvas(item.x, item.y)
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx) - 30, y=int(cy) - 30)
    app.canvas.event_generate("<B1-Motion>", x=int(cx) + 30, y=int(cy) + 30)
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 30, y=int(cy) + 30)
    app.root.update()
    polys = [i for i in app.canvas.find_withtag("boxed") if app.canvas.type(i) == "polygon"]
    assert polys, "rotated pads must be outlined as polygons, not axis-aligned boxes"
    coords = app.canvas.coords(polys[0])
    xs = coords[0::2]
    ys = coords[1::2]
    assert len(set(round(x, 1) for x in xs)) >= 3 or len(set(round(y, 1) for y in ys)) >= 3
    assert not [
        i for i in app.canvas.find_withtag("invert") if app.canvas.type(i) == "polygon"
    ], "invert must clip to the marquee, not fill the whole pad"
    inv = [i for i in app.canvas.find_withtag("invert") if app.canvas.type(i) == "image"]
    assert inv
    marquee = app.canvas.find_withtag("marquee")
    assert marquee
    ib = app.canvas.bbox(inv[0])
    mb = app.canvas.bbox(marquee[0])
    assert ib[0] >= mb[0] - 4
    assert ib[1] >= mb[1] - 4
    assert ib[2] <= mb[2] + 4
    assert ib[3] <= mb[3] + 4
    app.root.destroy()


def test_small_marquee_does_not_whiten_whole_pad():
    app = _load_111()
    app.grab_coords()
    app.root.update()
    item = next(
        p for p in app.placements() if getattr(p, "pads", None) and p.pad_count == 2
    )
    app.highlight(item.x, item.y)
    app.root.update()
    for _ in range(8):
        app._zoom_at_center(1.25)
        app.root.update()
    px, py, w, h = item.pads[0]
    pts = app._shape_near(px, py, max(w, h, 0.8) * 0.9 + 0.45)
    assert pts and len(pts) >= 3
    canvas_pts = [app._mm_to_canvas(x, y) for x, y in pts]
    xs = [c[0] for c in canvas_pts]
    ys = [c[1] for c in canvas_pts]
    pad_w = max(xs) - min(xs)
    pad_h = max(ys) - min(ys)
    assert pad_w > 36 and pad_h > 36
    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    half = max(8, min(12, int(min(pad_w, pad_h) * 0.18)))
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx) - half, y=int(cy) - half)
    app.canvas.event_generate("<B1-Motion>", x=int(cx) + half, y=int(cy) + half)
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + half, y=int(cy) + half)
    app.root.update()
    inv = [i for i in app.canvas.find_withtag("invert") if app.canvas.type(i) == "image"]
    assert inv, "marquee interior should invert as a clipped image"
    assert not [
        i for i in app.canvas.find_withtag("invert") if app.canvas.type(i) == "polygon"
    ]
    ib = app.canvas.bbox(inv[0])
    iw, ih = ib[2] - ib[0], ib[3] - ib[1]
    assert iw < pad_w * 0.75, (iw, pad_w)
    assert ih < pad_h * 0.75, (ih, pad_h)
    mb = app.canvas.bbox(app.canvas.find_withtag("marquee")[0])
    mw, mh = mb[2] - mb[0], mb[3] - mb[1]
    assert abs(iw - mw) <= 8
    assert abs(ih - mh) <= 8
    app.root.destroy()


def test_polygon_invert_is_white():
    app = _load_111()
    app.grab_coords()
    app.root.update()
    pts = next(p for _x, _y, p in app._pad_shapes if len(p) >= 4)
    packed = app._invert_polygon_array(pts)
    assert packed is not None
    crop, _ix, _iy, _z = packed
    white = crop.max(axis=2) >= 250
    assert np.any(white)
    pix = crop[white]
    assert pix[:, 0].min() >= 250
    assert abs(int(pix[:, 1].mean()) - int(pix[:, 0].mean())) < 8
    # 不是绿：G 不应明显高于 R
    assert int(pix[:, 1].mean()) - int(pix[:, 0].mean()) < 12
    app.root.destroy()
