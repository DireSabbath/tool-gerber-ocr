import os
from pathlib import Path

import numpy as np

from gerber_ocr.pipeline import is_gerber_suffix
from gerber_ocr.view_layers import COORD_KEY, COORD_NAME, build_view_layers, compose_view

SAMPLES = Path("/workspace")
LV = SAMPLES / "111"


def _gerber_files(folder: Path) -> list[str]:
    return sorted(
        str(p) for p in folder.iterdir() if p.is_file() and is_gerber_suffix(p.suffix)
    )


def test_lv46260_lists_coord_then_each_file():
    files = sorted(str(p) for p in LV.glob("*.gbx"))
    assert len(files) == 3
    layers, origin, ppm = build_view_layers(files, dpi=80)
    assert layers[0].key == COORD_KEY
    assert layers[0].name == COORD_NAME
    assert layers[0].kind == "coord"
    assert layers[0].color == (255, 0, 0)
    names = [L.name for L in layers]
    assert names == ["坐标层", "LV46260.gko.gbx", "LV46260.gtl.gbx", "LV46260.gts.gbx"]
    assert all(L.visible for L in layers[1:])
    gts = next(L for L in layers if "gts" in L.name)
    assert gts.view_kind == "mask" and gts.visible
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
    files = _gerber_files(folder)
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


def test_compose_window_keeps_overlay_offset():
    from gerber_ocr.view_layers import ViewLayer, compose_view, compose_window, layer_vector_window

    mask = np.zeros((24, 32), dtype=bool)
    mask[10:12, 4:8] = True
    overlay = ViewLayer(
        "ov", "silk.png", "gerber", (248, 248, 255), mask=mask, offset_x=6, selectable=False
    )
    assert not layer_vector_window(overlay)
    full = np.array(compose_view([overlay]))
    assert full[10:12, 10:14].max() > 0
    assert full[10:12, 4:8].max() == 0
    src_px = (8, 8, 16, 16)
    img = compose_window([overlay], (0.0, 0.0, 8.0, 8.0), 25.4, src_px=src_px)
    arr = np.array(img)
    assert arr.shape[0] == 8 and arr.shape[1] == 8
    assert arr.max() > 0
    crop = full[8:16, 8:16]
    assert (arr.max(axis=2) > 0).sum() == (crop.max(axis=2) > 0).sum()


def test_compose_window_mixed_gerber_keeps_overlay():
    from gerber_ocr.view_layers import ViewLayer, compose_view, compose_window

    files = sorted(str(p) for p in LV.glob("*.gbx"))
    layers, origin, ppm = build_view_layers(files, dpi=80)
    gerber = next(L for L in layers if L.kind == "gerber" and L.mask is not None)
    h, w = gerber.mask.shape
    blob = np.zeros((h, w), dtype=bool)
    y0, x0 = h // 2, w // 2
    blob[y0 : y0 + 6, x0 : x0 + 6] = True
    overlay = ViewLayer(
        "ov", "ov.png", "gerber", (20, 255, 20), mask=blob, offset_x=8, selectable=False
    )
    layers.insert(1, overlay)
    full = np.array(compose_view(layers))
    ix0, iy0 = max(0, x0 - 4), max(0, y0 - 4)
    ix1, iy1 = min(w, x0 + 24), min(h, y0 + 24)
    xmin, ymin, _, _ = origin
    bounds = (
        xmin + ix0 / ppm,
        ymin + (h - 1 - iy1) / ppm,
        xmin + ix1 / ppm,
        ymin + (h - 1 - iy0) / ppm,
    )
    img = compose_window(layers, bounds, ppm * 25.4, src_px=(ix0, iy0, ix1, iy1))
    arr = np.array(img)
    crop = full[iy0:iy1, ix0:ix1]
    ov = np.array((20, 255, 20))

    def has_ov(a):
        if a.size == 0:
            return False
        return bool(np.any(np.all(np.abs(a.astype(int) - ov) < 8, axis=2)))

    assert has_ov(crop)
    assert has_ov(arr)


def test_compose_side_keeps_gbl_off_front():
    from gerber_ocr.view_layers import ViewLayer, compose_side, layer_side
    h, w = 24, 24
    front_m = np.zeros((h, w), dtype=bool)
    front_m[2:6, 2:6] = True
    back_m = np.zeros((h, w), dtype=bool)
    back_m[14:20, 14:20] = True
    outline = np.zeros((h, w), dtype=bool)
    outline[0, :] = True
    layers = [
        ViewLayer("c", "\u5750\u6807\u5c42", "coord", (1, 1, 1)),
        ViewLayer("o", "board.gko", "gerber", (80, 80, 80), mask=outline, view_kind="outline", path="board.gko"),
        ViewLayer("t", "board.gtl", "gerber", (255, 0, 0), mask=front_m, view_kind="copper", path="board.gtl"),
        ViewLayer("b", "board.gbl", "gerber", (0, 255, 0), mask=back_m, view_kind="copper", path="board.gbl"),
    ]
    assert layer_side(layers[1]) == "both"
    assert layer_side(layers[2]) == "front"
    assert layer_side(layers[3]) == "back"
    front = np.array(compose_side(layers, "front"))
    back = np.array(compose_side(layers, "back"))
    assert tuple(int(x) for x in front[3, 3]) == (255, 0, 0)
    assert tuple(int(x) for x in back[16, 16]) == (0, 255, 0)
    assert not np.array_equal(front[3, 3], (0, 255, 0))
    assert not np.array_equal(back[16, 16], (255, 0, 0))
    bot = ViewLayer("n", "bot.dxf", "gerber", (0, 0, 255), mask=back_m, path="bot.dxf")
    assert layer_side(bot) == "back"


def test_stencil_sy_is_silk_not_paste():
    from gerber_ocr.view_layers import (
        GERVIEW_COPPER,
        GERVIEW_PASTE,
        GERVIEW_SILK,
        color_for_filename,
        view_kind_for,
    )

    ds2 = SAMPLES / "DS2L02196A"
    sy = next(ds2.glob("*SY*"))
    tp = next(ds2.glob("*TP*"))
    copper = next(
        p
        for p in ds2.iterdir()
        if p.is_file() and is_gerber_suffix(p.suffix) and "SY" not in p.name and "TP" not in p.name
    )
    assert view_kind_for(str(sy)) == "silk"
    assert view_kind_for(str(tp)) == "paste"
    assert view_kind_for(str(copper)) == "copper"
    assert color_for_filename(str(sy), 0) == GERVIEW_SILK
    assert color_for_filename(str(tp), 1) == GERVIEW_PASTE
    assert color_for_filename(str(copper), 2) == GERVIEW_COPPER
    assert view_kind_for("board.gto") == "silk"
    assert view_kind_for("top.sy") == "silk"
    assert view_kind_for("board.gtp") == "paste"
    assert view_kind_for("board.gtl") == "copper"


def test_prefer_pad_layer_is_tp_not_silk_or_copper_gangwang():
    from gerber_ocr.view_layers import COORD_NAME, prefer_pad_layer_name, view_kind_for

    names = [
        COORD_NAME,
        "DS2L02196A钢网-.GBR",
        "DS2L02196A钢网-SY.GBR",
        "DS2L02196A钢网-TP.GBR",
    ]
    assert view_kind_for(names[1]) == "copper"
    assert view_kind_for(names[2]) == "silk"
    assert view_kind_for(names[3]) == "paste"
    assert prefer_pad_layer_name(names) == "DS2L02196A钢网-TP.GBR"
    assert prefer_pad_layer_name(["坐标层", "board.gto", "board.gtl"]) == "board.gtl"
    assert prefer_pad_layer_name(["silk.gto", "outline.gko"]) == ""


def test_ds2_compose_uses_gerview_palette_not_magenta():
    from gerber_ocr.view_layers import (
        GERVIEW_ALPHA,
        GERVIEW_COPPER,
        GERVIEW_PASTE,
        build_view_layers,
        compose_view,
        gerview_over_black,
    )

    files = _gerber_files(SAMPLES / "DS2L02196A")
    layers, _, _ = build_view_layers(files, dpi=60, full_masks=True)
    kinds = {L.view_kind: L.color for L in layers if L.kind == "gerber"}
    assert kinds["silk"] == GERVIEW_COPPER
    assert kinds["paste"] == GERVIEW_PASTE
    assert kinds["copper"] == GERVIEW_COPPER
    assert all(int(getattr(L, "alpha", 255)) == GERVIEW_ALPHA for L in layers if L.kind == "gerber")
    arr = np.array(compose_view(layers))
    mag = int(np.all(arr == (210, 32, 120), axis=2).sum())
    brick = gerview_over_black(GERVIEW_COPPER)
    salmon = int(np.all(arr == brick, axis=2).sum())
    purple = int(((arr[:, :, 2] > arr[:, :, 0] + 10) & (arr[:, :, 2] > 120)).sum())
    assert salmon > mag
    assert purple > 100
    assert arr.max() > 40
    assert GERVIEW_COPPER == (255, 127, 115)
    assert GERVIEW_PASTE == (193, 0, 224)
    assert brick == (177, 88, 80)
    peach = int(np.all(arr == (224, 128, 112), axis=2).sum())
    opaque = int(np.all(arr == (176, 87, 80), axis=2).sum())
    assert salmon > peach
    assert salmon > opaque


def test_gerview_raster_kwargs_draw_all_geometry():
    from gerber_ocr.view_layers import raster_kwargs_for

    for kind in ("copper", "paste", "mask", "silk", "outline", "unknown"):
        kw = raster_kwargs_for(kind)
        assert kw["draw_strokes"] is True
        assert kw["skip_large_outlines"] is False
        assert kw["max_stroke_mm"] >= 1e9


def test_ds2_window_matches_yuhua_brick_red_and_blue_purple():
    from gerber_ocr.view_layers import (
        GERVIEW_COPPER,
        GERVIEW_PASTE,
        build_view_layers,
        compose_window,
        gerview_over_black,
    )

    files = _gerber_files(SAMPLES / "DS2L02196A")
    layers, origin, _ = build_view_layers(files, dpi=80, full_masks=True)
    cx = (origin[0] + origin[2]) / 2.0
    cy = (origin[1] + origin[3]) / 2.0
    img = compose_window(
        layers,
        (cx - 20.0, cy - 24.0, cx + 20.0, cy + 24.0),
        41.85 * 25.4,
        size=(800, 1000),
    )
    arr = np.array(img)
    brick = int(np.all(arr == gerview_over_black(GERVIEW_COPPER), axis=2).sum())
    purple = int(((arr[:, :, 2] > arr[:, :, 0] + 10) & (arr[:, :, 2] > 120)).sum())
    mag = int(np.all(arr == (210, 32, 120), axis=2).sum())
    peach = int(np.all(arr == (224, 128, 112), axis=2).sum())
    assert brick > mag
    assert brick > peach
    assert purple > 1000
    assert GERVIEW_PASTE == (193, 0, 224)


def test_ds2_silk_quality_raster_is_not_capped():
    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.render import MAX_DRAW_ITEMS, rasterize_layers

    sy = next((SAMPLES / "DS2L02196A").glob("*SY*"))
    g = parse_gerber(str(sy))
    assert len(g.draws) > MAX_DRAW_ITEMS
    kw = dict(
        bounds=g.bounds,
        dpi=40,
        pad_mm=0.0,
        draw_strokes=True,
        skip_large_outlines=False,
        max_stroke_mm=1e9,
    )
    full, _, _ = rasterize_layers([g], fast=False, **kw)
    lod, _, _ = rasterize_layers([g], fast=True, **kw)
    n_full = int((np.array(full) > 20).sum())
    n_lod = int((np.array(lod) > 20).sum())
    assert n_full > n_lod


def test_layer_display_name_roles():
    from gerber_ocr.view_layers import COORD_NAME, layer_display_name

    assert layer_display_name("top.gtl", "copper") == "\u9876\u5c42\u7ebf\u8def"
    assert layer_display_name("top.gtp", "paste") == "\u9876\u5c42\u9521\u818f"
    assert layer_display_name("silk.gto", "silk") == "\u9876\u5c42\u4e1d\u5370"
    assert layer_display_name("steel.gbr", "paste") == "\u710a\u76d8"
    assert layer_display_name(COORD_NAME, kind="coord") == COORD_NAME
    assert layer_display_name("mech.gm2") == "\u673a\u68b0\u5c422"
    assert layer_display_name("holes.drl") == "\u94bb\u5b54"


def test_layer_panel_labels_match_yuhua_roles():
    from types import SimpleNamespace

    from gerber_ocr.view_layers import COORD_NAME, layer_panel_labels

    layers = [
        SimpleNamespace(name=COORD_NAME, kind="coord", view_kind="coord"),
        SimpleNamespace(name="top.gtp", kind="gerber", view_kind="paste"),
        SimpleNamespace(name="silk.gto", kind="gerber", view_kind="silk"),
        SimpleNamespace(name="top.gtl", kind="gerber", view_kind="copper"),
    ]
    assert layer_panel_labels(layers) == [
        COORD_NAME,
        "\u9876\u5c42\u9521\u818f",
        "\u9876\u5c42\u4e1d\u5370",
        "\u9876\u5c42\u7ebf\u8def",
    ]
    tied = [
        SimpleNamespace(name="a.gbr", kind="gerber", view_kind="copper"),
        SimpleNamespace(name="b.gbr", kind="gerber", view_kind="copper"),
    ]
    labs = layer_panel_labels(tied)
    assert labs[0].startswith("\u7ebf\u8def")
    assert "a.gbr" in labs[0]
    assert "b.gbr" in labs[1]


def test_ds2_gerview_geom_exports_all_native_prims():
    from gerber_ocr.view_layers import (
        GERVIEW_ALPHA,
        GERVIEW_PASTE,
        build_view_layers,
        gerview_geom_text,
    )

    files = _gerber_files(SAMPLES / "DS2L02196A")
    layers, _, _ = build_view_layers(files, dpi=40, full_masks=False)
    text = gerview_geom_text(layers)
    assert text.startswith("L\t")
    headers = [ln for ln in text.splitlines() if ln.startswith("L\t")]
    assert len(headers) == 3
    last = headers[-1].split("\t")
    assert "TP" in last[1]
    assert int(last[2]) == GERVIEW_PASTE[0]
    assert int(last[3]) == GERVIEW_PASTE[1]
    assert int(last[4]) == GERVIEW_PASTE[2]
    assert int(last[5]) == GERVIEW_ALPHA
    silk = next(L for L in layers if L.view_kind == "silk")
    paste = next(L for L in layers if L.view_kind == "paste")
    copper = next(L for L in layers if L.view_kind == "copper")
    assert silk.parsed is not None and copper.parsed is not None and paste.parsed is not None
    n_draws = sum(len(getattr(L.parsed, "draws", ()) or ()) for L in layers if L.parsed is not None)
    n_flashes = sum(len(L.parsed.flashes) for L in layers if L.parsed is not None)
    n_regions = sum(len(L.parsed.regions) for L in layers if L.parsed is not None)
    n_seg = 0
    n_fill = 0
    for ln in text.splitlines():
        if ln.startswith("S\t"):
            n_seg += int(ln.split("\t")[2]) - 1
        elif ln[:2] in ("C\t", "R\t", "P\t"):
            n_fill += 1
    assert n_seg == n_draws
    assert n_fill == n_flashes + n_regions
    assert n_draws > 20000
    assert GERVIEW_PASTE == (193, 0, 224)
    names = [h.split("\t")[1] for h in headers]
    assert any("SY" in n for n in names)
    assert any("TP" in n for n in names)
    assert names[-1].endswith("TP.GBR") or "TP" in names[-1]


def test_yuhua_current_layer_paints_on_top():
    from gerber_ocr.view_layers import (
        GERVIEW_PASTE,
        GERVIEW_SILK,
        ViewLayer,
        compose_view,
        prefer_pad_layer_name,
    )

    h, w = 20, 20
    silk_m = np.zeros((h, w), dtype=bool)
    silk_m[2:12, 2:12] = True
    paste_m = np.zeros((h, w), dtype=bool)
    paste_m[8:18, 8:18] = True
    silk = ViewLayer("s", "silk.gto", "gerber", GERVIEW_SILK, mask=silk_m, view_kind="silk", alpha=255)
    paste = ViewLayer("p", "paste.gtp", "gerber", GERVIEW_PASTE, mask=paste_m, view_kind="paste", alpha=255)
    layers = [silk, paste]
    covered = np.array(compose_view(layers, front=""))
    assert tuple(int(x) for x in covered[10, 10]) == GERVIEW_SILK
    imported = np.array(compose_view(layers, front=prefer_pad_layer_name(["silk.gto", "paste.gtp"])))
    assert prefer_pad_layer_name(["silk.gto", "paste.gtp"]) == "paste.gtp"
    assert tuple(int(x) for x in imported[10, 10]) == GERVIEW_PASTE
    silk_front = np.array(compose_view(layers, front="silk.gto"))
    assert tuple(int(x) for x in silk_front[10, 10]) == GERVIEW_SILK
    assert tuple(int(x) for x in imported[15, 15]) == GERVIEW_PASTE
    assert tuple(int(x) for x in imported[3, 3]) == GERVIEW_SILK


def test_gerview_geom_circle_flash_is_c_not_polygon():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.view_layers import GERVIEW_ALPHA, ViewLayer, gerview_geom_text

    parsed = parse_gerber_text(
        "%FSLAX25Y25*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nM02*\n",
        path="pad.gbr",
    )
    layer = ViewLayer(
        key="pad.gbr",
        name="pad.gbr",
        kind="gerber",
        color=(255, 127, 115),
        parsed=parsed,
        view_kind="copper",
        alpha=GERVIEW_ALPHA,
    )
    text = gerview_geom_text([layer])
    assert any(ln.startswith("C\t0\t") for ln in text.splitlines())
    assert not any(ln.startswith("P\t") for ln in text.splitlines())
    assert "177" in text.splitlines()[0]

