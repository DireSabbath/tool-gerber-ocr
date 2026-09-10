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
    inv = list(app.canvas.find_withtag("invert"))
    assert inv, "selected pads must invert"
    poly_inv = [i for i in inv if app.canvas.type(i) == "polygon"]
    if poly_inv:
        assert app.canvas.itemcget(poly_inv[0], "fill").lower() in ("#ffffff", "white")
    else:
        assert any(app.canvas.type(i) == "image" for i in inv)
        assert app._invert_photos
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
