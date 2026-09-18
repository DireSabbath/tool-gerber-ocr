from types import SimpleNamespace

from gerber_ocr.gerber import Draw, Flash, GerberLayer, Region
from gerber_ocr.pad_geom import (
    collect_layer_prims,
    cluster_lamp_quads,
    flash_poly,
    group_same_size,
    isolated_pad_indices,
    match_pad_rotation,
    MIN_PAD_EDGE,
    item_hits_marquee_mm,
    pad_hits_rect,
    pad_size_key,
    pad_overlay_prims,
    pads_from_view_layers,
    pads_main_angle,
    pads_obb,
    prim_hits_rect,
)
from gerber_ocr.pads import _component_from_pads


def test_circle_flash_has_poly():
    f = Flash("s", 1.0, 2.0, 0.8, 0.8, "C", 10)
    pts = flash_poly(f)
    assert len(pts) >= 8
    xs = [p[0] for p in pts]
    assert min(xs) < 1.0 < max(xs)


def test_obround_poly_has_flat_sides_not_ellipse():
    from gerber_ocr.pad_geom import obround_poly

    pts = obround_poly(0.0, 0.0, 2.0, 0.8, n=24)
    f = Flash("s", 0.0, 0.0, 2.0, 0.8, "O", 11)
    assert flash_poly(f)[0] == pts[0]
    top = max(p[1] for p in pts)
    on_top = [p[0] for p in pts if abs(p[1] - top) < 1e-9]
    assert max(on_top) - min(on_top) > 0.9
    ellipse = Flash("s", 0.0, 0.0, 2.0, 0.8, "C", 10)
    epts = flash_poly(ellipse)
    e_top = max(p[1] for p in epts)
    e_on_top = [p[0] for p in epts if abs(p[1] - e_top) < 1e-6]
    assert max(e_on_top) - min(e_on_top) < 0.25


def test_circle_flash_raster_is_round():
    import numpy as np

    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.render import rasterize_layers

    g = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.6*%\nD10*\nX0Y0D03*\nM02*\n",
        path="round.gbx",
    )
    img, _origin, _ppm = rasterize_layers(
        [g], dpi=1000, pad_mm=0.2, bounds=(-0.5, -0.5, 0.5, 0.5)
    )
    mask = np.array(img) > 20
    ys, xs = np.where(mask)
    cx, cy = float(xs.mean()), float(ys.mean())
    interior = (
        np.roll(mask, 1, 0)
        & np.roll(mask, -1, 0)
        & np.roll(mask, 1, 1)
        & np.roll(mask, -1, 1)
    )
    edge = mask & ~interior
    ey, ex = np.where(edge)
    r = np.hypot(ex - cx, ey - cy)
    assert r.size > 20
    assert r.std() / r.mean() < 0.06


def test_obb_center_not_skewed_like_centroid():
    pads = [
        (0.0, 0.0, 1.0, 1.0),
        (2.0, 1.0, 1.0, 1.0),
        (2.0, -1.0, 1.0, 1.0),
    ]
    cx = sum(p[0] for p in pads) / 3.0
    cy = sum(p[1] for p in pads) / 3.0
    ox, oy, _w, _h, _a = pads_obb(pads)
    assert abs(ox - 1.0) < 0.2
    assert abs(oy - 0.0) < 0.2
    assert abs(ox - cx) > 0.2 or abs(oy - cy) > 0.01
    comp = _component_from_pads(pads, "paste")
    assert abs(comp.x - ox) < 1e-6
    assert abs(comp.y - oy) < 1e-6


def test_marquee_skips_union_aabb_gap():
    item = SimpleNamespace(
        x=5.0,
        y=0.0,
        pads=((0.0, 0.0, 1.0, 1.0), (10.0, 0.0, 1.0, 1.0)),
    )
    gap = (1.6, -0.4, 3.4, 0.4)
    assert not item_hits_marquee_mm(item, gap)
    over_center = (4.5, -0.4, 5.5, 0.4)
    assert item_hits_marquee_mm(item, over_center)
    over_pad = (-0.6, -0.6, 0.6, 0.6)
    assert item_hits_marquee_mm(item, over_pad)


def test_qfp_aabb_does_not_steal_neighbor():
    pads = []
    for i in range(-4, 5):
        pads.append((float(i), 4.0, 0.35, 0.9))
        pads.append((float(i), -4.0, 0.35, 0.9))
    item = SimpleNamespace(x=0.0, y=0.0, pads=tuple(pads))
    neighbor = (2.4, -0.25, 3.2, 0.25)
    assert not item_hits_marquee_mm(item, neighbor)
    body = (-0.4, -0.4, 0.4, 0.4)
    assert item_hits_marquee_mm(item, body)


def test_shape_hit_when_center_outside_rect():
    pad = (0.0, 0.0, 2.0, 0.6)
    rect = (0.4, -0.4, 1.1, 0.4)
    assert pad[0] < rect[0]
    assert pad_hits_rect(pad, *rect)


def test_pad_size_key_is_rotation_invariant():
    assert pad_size_key(0.8, 1.6) == pad_size_key(1.6, 0.8)


def test_layer_prims_include_flash_poly_and_path():
    flashes = [Flash("paste", 1.0, 1.0, 0.6, 0.6, "C", 10)]
    regions = [
        Region(
            "paste",
            "D",
            [(4.0, 1.0), (5.2, 1.0), (5.2, 1.6), (4.0, 1.6)],
        )
    ]
    draws = [Draw("paste", 8.0, 0.0, 8.4, 0.0, 0.25)]
    layer = GerberLayer(
        path="x.gtp",
        unit="mm",
        decimals=4,
        apertures={},
        flashes=flashes,
        regions=regions,
        draws=draws,
    )
    prims = collect_layer_prims(layer)
    kinds = {p.kind for p in prims}
    assert kinds == {"flash", "poly", "path"}
    path = next(p for p in prims if p.kind == "path")
    assert prim_hits_rect(path, 8.1, -0.2, 8.3, 0.2)
    assert not prim_hits_rect(path, 10.0, -0.2, 11.0, 0.2)
    flash = next(p for p in prims if p.kind == "flash")
    assert prim_hits_rect(flash, 0.9, 0.9, 1.1, 1.1)


def test_prim_marquee_uses_bbox_intersection():
    from gerber_ocr.pad_geom import LayerPrim, rect_poly

    flash = LayerPrim("flash", 0.0, 0.0, 2.0, 0.6, rect_poly(0.0, 0.0, 2.0, 0.6))
    # Right-edge clip: center is outside, BoundingBox still overlaps.
    assert prim_hits_rect(flash, 0.4, -0.4, 1.1, 0.4)
    assert prim_hits_rect(flash, -0.1, -0.1, 0.1, 0.1)
    assert not prim_hits_rect(flash, 1.01, -0.4, 1.4, 0.4)


def test_long_draw_is_not_a_pad_prim():
    draws = [Draw("copper", 0.0, 0.0, 40.0, 0.0, 0.2)]
    layer = GerberLayer("x.gtl", "mm", 4, {}, [], [], draws=draws)
    assert collect_layer_prims(layer) == []


def test_lamp_quads_and_same_size_groups():
    pads = [
        (0.0, 0.0, 0.8, 0.8),
        (1.4, 0.0, 0.8, 0.8),
        (0.0, 1.4, 0.8, 0.8),
        (1.4, 1.4, 0.8, 0.8),
        (8.0, 0.0, 0.8, 0.8),
        (9.4, 0.0, 0.8, 0.8),
        (8.0, 1.4, 0.8, 0.8),
        (9.4, 1.4, 0.8, 0.8),
    ]
    quads = cluster_lamp_quads(pads)
    assert len(quads) == 2
    groups = group_same_size(pads, 4)
    assert len(groups) == 2
    assert all(len(g) == 4 for g in groups)


def test_lamp_quad_ignores_stray_and_isolated_is_far_pad():
    pads = [
        (0.0, 0.0, 0.8, 0.8),
        (1.4, 0.0, 0.8, 0.8),
        (0.0, 1.4, 0.8, 0.8),
        (1.4, 1.4, 0.8, 0.8),
        (0.2, 0.2, 0.8, 0.8),
        (20.0, 20.0, 0.8, 0.8),
    ]
    quads = cluster_lamp_quads(pads)
    assert len(quads) == 1
    assert len(quads[0]) == 4
    iso = isolated_pad_indices(pads)
    assert 5 in iso
    assert not any(i in iso for i in quads[0])


def test_main_angle_keeps_tilt_without_snap():
    import math

    rad = math.radians(8.27)
    pads = [
        (math.cos(rad) * i, math.sin(rad) * i, 0.6, 0.4)
        for i in (0.0, 2.0, 4.0, 6.0)
    ]
    ang = pads_main_angle(pads)
    assert abs(ang - 8.27) < 0.5 or abs(ang - 188.27) < 0.5
    ox, oy, _w, _h, a = pads_obb(pads)
    assert abs(a - 8.27) < 0.5 or abs(a - 188.27) < 0.5
    assert abs(ox - sum(p[0] for p in pads) / 4) < 0.4


def test_same_size_groups_filter_seed_wh():
    pads = [
        (0.0, 0.0, 0.5, 0.4),
        (2.0, 0.0, 0.5, 0.4),
        (4.0, 0.0, 1.2, 1.2),
        (0.0, 2.0, 0.5, 0.4),
        (2.0, 2.0, 0.5, 0.4),
    ]
    groups = group_same_size(pads, 2, seed=(0.0, 0.0, 0.5, 0.4))
    assert len(groups) == 2
    assert all(len(g) == 2 for g in groups)
    assert all(pads[i][2] == 0.5 for g in groups for i in g)


def test_main_angle_polarity_uses_light_side():
    left_light = [
        (0.0, 0.0, 0.4, 0.4),
        (2.0, 0.0, 1.2, 0.6),
    ]
    right_light = [
        (0.0, 0.0, 1.2, 0.6),
        (2.0, 0.0, 0.4, 0.4),
    ]
    assert abs(pads_main_angle(left_light) % 360.0) < 1.0
    ang = pads_main_angle(right_light) % 360.0
    assert abs(ang - 180.0) < 1.0


def test_chip_component_keeps_obb_polarity():
    left_light = [
        (0.0, 0.0, 0.4, 0.4),
        (2.0, 0.0, 1.2, 0.6),
    ]
    right_light = [
        (0.0, 0.0, 1.2, 0.6),
        (2.0, 0.0, 0.4, 0.4),
    ]
    a = _component_from_pads(left_light, "paste")
    b = _component_from_pads(right_light, "paste")
    assert abs(a.rotation % 360.0) < 1.0
    assert abs((b.rotation % 360.0) - 180.0) < 1.0


def test_led_component_keeps_true_obb_angle():
    import math

    rad = math.radians(120.0)
    d = 0.9
    pads = [
        (math.cos(rad) * -d, math.sin(rad) * -d, 2.4, 2.4),
        (math.cos(rad) * d, math.sin(rad) * d, 2.4, 2.4),
    ]
    c = _component_from_pads(pads, "paste")
    rot = c.rotation % 360.0
    assert min(abs(rot - 120.0), abs(rot - 300.0)) < 8.0
    assert min(abs(rot - t) for t in (0.0, 90.0, 180.0, 270.0)) > 8.0


def test_obb_uses_poly_vertices_not_fat_box():
    pads = [(0.0, 0.0, 4.0, 4.0), (3.0, 0.0, 4.0, 4.0)]
    fat = pads_obb(pads)
    outlines = (
        ((-2.0, -0.2), (2.0, -0.2), (2.0, 0.2), (-2.0, 0.2)),
        ((1.0, -0.2), (5.0, -0.2), (5.0, 0.2), (1.0, 0.2)),
    )
    thin = pads_obb(pads, outlines=outlines)
    assert thin[3] < fat[3]
    assert abs(thin[0] - 1.5) < 0.2
    assert thin[3] < 1.0

def test_pads_from_view_layers_prefers_paste():
    flashes = [Flash("paste", 1.0, 2.0, 0.6, 0.6, "C", 10)]
    layer = GerberLayer(
        path="x.gtp",
        unit="mm",
        decimals=4,
        apertures={},
        flashes=flashes,
        regions=[],
        draws=[],
    )
    paste = SimpleNamespace(name="paste", kind="paste", visible=True, parsed=layer)
    silk = SimpleNamespace(name="silk", kind="silk", visible=True, parsed=layer)
    pads, outlines = pads_from_view_layers([silk, paste])
    assert len(pads) == 1
    assert abs(pads[0][0] - 1.0) < 1e-9
    assert outlines and len(outlines[0]) >= 3



def test_lamp_ring_quads_keep_12_on_circle():
    import math

    def led(cx, cy, pitch=1.4, s=0.8):
        h = pitch / 2.0
        return [
            (cx - h, cy - h, s, s),
            (cx + h, cy - h, s, s),
            (cx - h, cy + h, s, s),
            (cx + h, cy + h, s, s),
        ]

    pads = []
    radius = 6.0
    for i in range(12):
        ang = 2.0 * math.pi * i / 12.0
        pads.extend(led(radius * math.cos(ang), radius * math.sin(ang)))
    quads = cluster_lamp_quads(pads)
    assert len(quads) == 12
    assert all(len(q) == 4 for q in quads)

    tight = []
    radius = 5.0
    for i in range(12):
        ang = 2.0 * math.pi * i / 12.0
        tight.extend(led(radius * math.cos(ang), radius * math.sin(ang)))
    tight_quads = cluster_lamp_quads(tight)
    assert len(tight_quads) == 12
    assert all(len(q) == 4 for q in tight_quads)


def test_pads_from_view_layers_uses_view_kind():
    flashes_p = [Flash("p", 1.0, 2.0, 0.6, 0.6, "C", 10)]
    flashes_c = [Flash("c", 9.0, 9.0, 0.6, 0.6, "C", 11)]
    paste_g = GerberLayer("x.gtp", "mm", 4, {}, flashes_p, [], [])
    cop_g = GerberLayer("x.gtl", "mm", 4, {}, flashes_c, [], [])
    paste = SimpleNamespace(name="paste", kind="gerber", view_kind="paste", visible=True, parsed=paste_g)
    copper = SimpleNamespace(name="copper", kind="gerber", view_kind="copper", visible=True, parsed=cop_g)
    silk = SimpleNamespace(name="silk", kind="gerber", view_kind="silk", visible=True, parsed=paste_g)
    pads, _out = pads_from_view_layers([copper, silk, paste])
    assert len(pads) == 1
    assert abs(pads[0][0] - 1.0) < 1e-9
    named, _ = pads_from_view_layers([copper, paste], layer_name="copper")
    assert len(named) == 1
    assert abs(named[0][0] - 9.0) < 1e-9


def test_match_pad_rotation_rejects_mirror():
    a = [
        (0.0, 0.0, 0.4, 0.4),
        (2.0, 0.0, 0.4, 0.4),
        (0.0, 1.2, 0.4, 0.4),
        (2.4, 0.5, 0.4, 0.4),
    ]
    rot = [(-y + 12.0, x + 3.0, w, h) for x, y, w, h in a]
    mirror = [(-x + 20.0, y, w, h) for x, y, w, h in a]
    assert match_pad_rotation(a, a) == 0.0
    assert match_pad_rotation(a, rot) == 0.0
    assert match_pad_rotation(a, mirror) is None
    pads = a + rot + mirror
    groups = group_same_size(pads, 4, seed=a[0], template=a)
    assert len(groups) == 2
    used = {i for g in groups for i in g}
    assert used == {0, 1, 2, 3, 4, 5, 6, 7}


def test_pads_from_view_layers_drops_thin_fragments():
    flashes = [
        Flash("p", 0.0, 0.0, 0.10, 2.0, "R", 10),
        Flash("p", 3.0, 0.0, 0.60, 0.60, "C", 11),
    ]
    layer = GerberLayer("x.gtp", "mm", 4, {}, flashes, [], [])
    paste = SimpleNamespace(name="paste", kind="paste", view_kind="paste", visible=True, parsed=layer)
    pads, _out = pads_from_view_layers([paste])
    assert MIN_PAD_EDGE == 0.15
    assert len(pads) == 1
    assert abs(pads[0][0] - 3.0) < 1e-9


def test_pad_overlay_prims_has_poly():
    flashes = [Flash("paste", 1.0, 2.0, 0.8, 0.8, "C", 10)]
    layer = GerberLayer("x.gtp", "mm", 4, {}, flashes, [], [])
    prims = pad_overlay_prims(layer)
    assert len(prims) == 1
    assert len(prims[0].poly) >= 8
    thin = GerberLayer(
        "x.gtp",
        "mm",
        4,
        {},
        [Flash("p", 0.0, 0.0, 0.10, 2.0, "R", 1), Flash("p", 3.0, 0.0, 0.6, 0.6, "C", 2)],
        [],
        [],
    )
    kept = pad_overlay_prims(thin)
    assert len(kept) == 1
    assert abs(kept[0].x - 3.0) < 1e-9


def test_obb_size_is_center_span_plus_radius():
    pads = [(0.0, 0.0, 1.0, 1.0), (2.0, 0.0, 1.0, 1.0)]
    ox, oy, w, h, _a = pads_obb(pads)
    assert abs(ox - 1.0) < 1e-9
    assert abs(oy - 0.0) < 1e-9
    assert abs(w - 3.0) < 1e-6
    assert abs(h - 1.0) < 1e-6


def test_pad_overlay_includes_short_path():
    flashes = [Flash("paste", 1.0, 1.0, 0.6, 0.6, "C", 10)]
    draws = [Draw("paste", 8.0, 0.0, 8.4, 0.0, 0.25)]
    layer = GerberLayer("x.gtp", "mm", 4, {}, flashes, [], draws)
    kinds = {prim.kind for prim in pad_overlay_prims(layer)}
    assert "flash" in kinds
    assert "path" in kinds


def _plus_poly(cx, cy, arm=1.2, thick=0.3):
    a, t = arm / 2.0, thick / 2.0
    return (
        (cx - t, cy - a),
        (cx + t, cy - a),
        (cx + t, cy - t),
        (cx + a, cy - t),
        (cx + a, cy + t),
        (cx + t, cy + t),
        (cx + t, cy + a),
        (cx - t, cy + a),
        (cx - t, cy + t),
        (cx - a, cy + t),
        (cx - a, cy - t),
        (cx - t, cy - t),
    )


def test_outline_is_ellipse_accepts_circle_flash_not_square_or_thermal():
    from gerber_ocr.pad_geom import ellipse_poly, outline_is_ellipse, obround_poly, rect_poly

    circle = ellipse_poly(0.0, 0.0, 0.4, 0.4)
    assert outline_is_ellipse(circle, 0.0, 0.0, 0.8, 0.8)
    square = rect_poly(0.0, 0.0, 0.8, 0.8)
    assert not outline_is_ellipse(square, 0.0, 0.0, 0.8, 0.8)
    plus = _plus_poly(0.0, 0.0)
    assert not outline_is_ellipse(plus, 0.0, 0.0, 1.2, 1.2)
    octagon = ellipse_poly(0.0, 0.0, 0.5, 0.5, n=8)
    assert not outline_is_ellipse(octagon, 0.0, 0.0, 1.0, 1.0)
    slot = obround_poly(0.0, 0.0, 2.0, 0.6)
    assert not outline_is_ellipse(slot, 0.0, 0.0, 2.0, 0.6)
    small_circle_in_big_box = ellipse_poly(0.0, 0.0, 0.2, 0.2)
    assert not outline_is_ellipse(small_circle_in_big_box, 0.0, 0.0, 2.0, 2.0)


def test_obround_flash_is_stadium_not_ellipse():
    from gerber_ocr.pad_geom import flash_poly, outline_is_ellipse, obround_poly

    f = Flash("s", 1.0, 1.0, 2.0, 0.6, "O", 10)
    pts = flash_poly(f)
    assert len(pts) > 8
    assert not outline_is_ellipse(pts, 1.0, 1.0, 2.0, 0.6)
    stadium = obround_poly(1.0, 1.0, 2.0, 0.6)
    assert abs(min(p[0] for p in pts) - min(p[0] for p in stadium)) < 1e-6
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    assert max(xs) - min(xs) > 1.9
    assert 0.55 < max(ys) - min(ys) < 0.65


def test_should_aa_fill_skips_path_capsules():
    from gerber_ocr.pad_geom import should_aa_fill_prim

    assert should_aa_fill_prim("flash")
    assert should_aa_fill_prim("poly")
    assert not should_aa_fill_prim("path")
    assert should_aa_fill_prim("")


def test_overlay_draw_kind_follows_gerber_aperture():
    from gerber_ocr.pad_geom import LayerPrim, overlay_draw_kind, rect_poly

    box = rect_poly(0.0, 0.0, 1.0, 1.0)
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 1, 1, box, "C")) == "C"
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 1, 1, box, "R")) == "R"
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 2, 0.6, box, "O")) == "O"
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 1, 1, box, "P")) == "P"
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 1, 1, box, "M")) == "M"
    assert overlay_draw_kind(LayerPrim("poly", 0, 0, 1, 1, box)) == "poly"
    assert overlay_draw_kind(LayerPrim("path", 0, 0, 1, 0.2, box)) == "path"
    assert overlay_draw_kind(LayerPrim("flash", 0, 0, 1, 1, box)) == "M"
