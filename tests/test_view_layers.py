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
    assert all(L.visible for L in layers[1:])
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
