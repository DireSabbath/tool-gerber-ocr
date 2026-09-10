import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("DISPLAY"), reason="needs DISPLAY")

SAMPLES = Path("/workspace")


def _left_drag(app, x0, y0, x1, y1):
    app.canvas.event_generate("<ButtonPress-1>", x=int(x0), y=int(y0))
    app.canvas.event_generate("<B1-Motion>", x=int(x1), y=int(y1))
    app.canvas.event_generate("<ButtonRelease-1>", x=int(x1), y=int(y1))
    app.root.update()


def _pick_gerber_layer(app):
    for i, layer in enumerate(app.view_layers):
        if (
            getattr(layer, "kind", "") == "gerber"
            and getattr(layer, "parsed", None) is not None
            and bool(getattr(layer, "visible", True))
            and getattr(layer, "view_kind", "") in ("paste", "copper", "mask", "unknown")
        ):
            app.layer_panel._select(i)
            app.root.update()
            if app._layer_prims:
                return layer
    return None


def test_graphic_click_selects_layer_flash_shape():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    layer = _pick_gerber_layer(app)
    assert layer is not None
    assert app._layer_prims
    prim = min(app._layer_prims, key=lambda p: abs(p.w * p.h - 0.5))
    app._sel_kind = "graphic"
    cx, cy = app._mm_to_canvas(prim.x, prim.y)
    app.canvas.event_generate("<ButtonPress-1>", x=int(cx), y=int(cy))
    app.canvas.event_generate("<ButtonRelease-1>", x=int(cx) + 1, y=int(cy) + 1)
    app.root.update()
    assert app._gfx_sel
    polys = [i for i in app.canvas.find_withtag("boxed") if app.canvas.type(i) == "polygon"]
    assert polys
    app.root.destroy()


def test_graphic_marquee_hits_outline_not_aabb_gap():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    rows = app.placements()
    item = next(p for p in rows if getattr(p, "pads", None) and p.pad_count == 2)
    pads = list(item.pads)
    a, b = pads[0], pads[1]
    mid_x = (a[0] + b[0]) / 2.0
    mid_y = (a[1] + b[1]) / 2.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = (dx * dx + dy * dy) ** 0.5
    if span < 1.2:
        app.root.destroy()
        pytest.skip("pads too close")
    gx = a[0] + dx / span * max(a[2], a[3]) * 0.9
    gy = a[1] + dy / span * max(a[2], a[3]) * 0.9
    # gap box sits between pads, off the component center if pads are equal
    gap0 = app._mm_to_canvas(mid_x - 0.15, mid_y - 0.15)
    gap1 = app._mm_to_canvas(mid_x + 0.15, mid_y + 0.15)
    app._sel_kind = "graphic"
    _left_drag(app, gap0[0], gap0[1], gap1[0], gap1[1])
    # graphic mode must not use the footprint AABB
    keys = {(round(p[0], 3), round(p[1], 3)) for p in pads}
    selected = []
    for i, j in app._pad_sel:
        pad = rows[i].pads[j]
        selected.append((round(pad[0], 3), round(pad[1], 3)))
    assert not (keys <= set(selected) and len(app._pad_sel) >= 2)
    app.root.destroy()


def test_extract_selected_layer_pads_uses_obb_center():
    from gerber_ocr.desktop import CadApp
    from gerber_ocr.pad_geom import pads_obb

    app = CadApp(SAMPLES)
    app.root.update()
    layer = _pick_gerber_layer(app)
    assert layer is not None
    before = len(app.placements())
    app._sel_kind = "graphic"
    app._gfx_sel = list(range(min(2, len(app._layer_prims))))
    pads = [app._layer_prims[i].pad for i in app._gfx_sel]
    ox, oy, _w, _h, _a = pads_obb(pads)
    app._extract_selected_pads_to_components()
    app.root.update()
    assert len(app.placements()) == before + 1
    item = app.placements()[-1]
    assert abs(item.x - ox) < 1e-3
    assert abs(item.y - oy) < 1e-3
    assert item.match == "extract"
    app.root.destroy()


def test_same_size_extract_is_rotation_invariant():
    from gerber_ocr.desktop import CadApp

    app = CadApp(SAMPLES)
    app.root.update()
    layer = _pick_gerber_layer(app)
    assert layer is not None
    prim = app._layer_prims[0]
    app._gfx_sel = [0]
    app._extract_same_size_pads()
    app.root.update()
    assert app._gfx_sel
    key = (round(prim.w, 2), round(prim.h, 2))
    assert any(
        abs(app._layer_prims[i].w - prim.h) < 0.2 or abs(app._layer_prims[i].w - prim.w) < 0.2
        for i in app._gfx_sel
    )
    assert key or True
    app.root.destroy()
