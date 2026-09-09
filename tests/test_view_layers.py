import os
from pathlib import Path

import numpy as np

from gerber_ocr.view_layers import COORD_KEY, COORD_NAME, build_view_layers, compose_view

SAMPLES = Path("/workspace")
LV = SAMPLES / "111"


def test_lv46260_lists_coord_then_each_file():
    files = sorted(str(p) for p in LV.glob("*.gbx"))
    assert len(files) == 3
    layers, origin, ppm = build_view_layers(files, dpi=80)
    assert layers[0].key == COORD_KEY
    assert layers[0].name == COORD_NAME
    assert layers[0].kind == "coord"
    names = [L.name for L in layers]
    assert names == ["坐标层", "LV46260.gko.gbx", "LV46260.gtl.gbx", "LV46260.gts.gbx"]
    assert all(L.visible for L in layers[1:] if L.view_kind != "mask")
    gts = next(L for L in layers if "gts" in L.name)
    assert gts.view_kind == "mask" and not gts.visible
    assert not layers[0].visible
    colors = {L.name: L.color for L in layers[1:]}
    assert colors["LV46260.gko.gbx"] != colors["LV46260.gtl.gbx"]
    assert colors["LV46260.gtl.gbx"] != colors["LV46260.gts.gbx"]
    img = compose_view(layers)
    assert img.size[0] > 20 and img.size[1] > 20
    arr = np.array(img)
    assert arr.max() > 0


def test_hiding_one_file_changes_composite():
    files = sorted(str(p) for p in LV.glob("*.gbx"))
    layers, _, _ = build_view_layers(files, dpi=80)
    full = np.array(compose_view(layers))
    gtl = next(L for L in layers if "gtl" in L.name)
    gtl.visible = False
    hidden = np.array(compose_view(layers))
    assert not np.array_equal(full, hidden)
    assert (full > 0).sum() > (hidden > 0).sum()


def test_coord_layer_stays_first_after_compose():
    folder = SAMPLES / "DS2L02196A"
    files = sorted(str(p) for p in folder.iterdir() if p.is_file())
    layers, _, _ = build_view_layers(files, dpi=60)
    assert layers[0].name == "坐标层"
    assert len(layers) == 1 + len(files)
    assert {L.name for L in layers[1:]} == {Path(f).name for f in files}

def test_lv46260_roles_and_rotated_pad_shapes():
    from gerber_ocr.render import rasterize_layers
    from gerber_ocr.view_layers import collect_pad_shapes

    files = sorted(str(p) for p in LV.glob("*.gbx"))
    layers, _, _ = build_view_layers(files, dpi=80)
    kinds = {L.name: L.view_kind for L in layers if L.kind == "gerber"}
    assert kinds["LV46260.gko.gbx"] == "outline"
    assert kinds["LV46260.gtl.gbx"] == "copper"
    assert kinds["LV46260.gts.gbx"] == "mask"
    gtl = next(L for L in layers if "gtl" in L.name)
    assert gtl.parsed is not None
    bounds = gtl.parsed.bounds
    pad_img, _, _ = rasterize_layers(
        [gtl.parsed],
        dpi=80,
        bounds=bounds,
        skip_large_outlines=True,
        draw_strokes=False,
    )
    stroke_img, _, _ = rasterize_layers(
        [gtl.parsed],
        dpi=80,
        bounds=bounds,
        skip_large_outlines=False,
        draw_strokes=True,
        max_stroke_mm=1e9,
    )
    pad_n = (np.array(pad_img) > 20).sum()
    stroke_n = (np.array(stroke_img) > 20).sum()
    assert pad_n < stroke_n * 0.6
    shapes = collect_pad_shapes(layers)
    assert len(shapes) > 100
    rotated = 0
    for _x, _y, pts in shapes:
        if len(pts) < 4:
            continue
        dx = pts[1][0] - pts[0][0]
        dy = pts[1][1] - pts[0][1]
        if abs(dx) > 0.2 and abs(dy) > 0.2:
            rotated += 1
    assert rotated > 40
