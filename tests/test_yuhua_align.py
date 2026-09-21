"""YuHua desktop alignment: per-layer xform, oblique extract, crop, RapidOCR, no CLI."""

from pathlib import Path

import numpy as np

from gerber_ocr.ocr import silk_preferred_angles, _prep_ocr_gray, _angle_delta
from gerber_ocr.view_layers import ViewLayer, apply_view_sidecars, intersect_crop
from tests.test_ocr_form import (
    _Pad,
    _expand_lamp_template,
    _extract_same,
    _material_id,
    _pair_axis,
    _roundish,
    _select_same,
)


ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
BOARD = (ROOT / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
CLUSTER = (ROOT / "desktop_win" / "PadCluster.cs").read_text(encoding="utf-8")
STRINGS = (ROOT / "desktop_win" / "Strings.cs").read_text(encoding="utf-8")
OCR_PY = (ROOT / "gerber_ocr" / "ocr.py").read_text(encoding="utf-8")
MAIN_PY = (ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")


def test_desktop_menus_cover_yuhua_gaps() -> None:
    for needle in (
        "选择相同焊盘",
        "圆形灯板",
        "提取斜角度相同焊盘坐标1",
        "提取斜角度相同焊盘坐标2",
        "旋转图层 90°",
        "旋转 90°",
        "相同物料应用焊盘中心坐标",
        "自动原点：选中焊盘的左下",
        "裁层",
        "拼板合成整板",
        "单层正片",
        "水平镜像",
        "微移",
    ):
        assert needle in STRINGS
        assert needle in MAIN or needle in STRINGS
    assert "Gv.SelectSamePads" in MAIN
    assert "Gv.LampBoard" in MAIN
    assert "Gv.Rot90Layer" in MAIN
    assert "Gv.ExtractOblique1" in MAIN
    assert "PadCluster.ExtractOblique" in MAIN
    assert "void ExtractLampBoard()" in MAIN
    assert "ExpandLampTemplate" in CLUSTER
    assert "ScreenPadBox" in BOARD
    assert "void CropLayers()" in MAIN
    assert "void PanelToWholeBoard()" in MAIN
    assert "void WriteViewSidecars()" in MAIN
    assert "LayerContext()" in MAIN
    assert "class NudgeForm" in MAIN
    assert "class LayerXform" in BOARD
    assert "Brushes.Red" in BOARD[BOARD.find("void DrawGdiHair") : BOARD.find("void DrawParts")]
    assert "AngleErrorDeg = 0.02" in CLUSTER
    assert "ExtractOblique" in CLUSTER
    assert "SelectSame" in CLUSTER


def test_cli_has_no_user_run_command() -> None:
    assert 'add_parser("run"' not in MAIN_PY
    assert 'add_parser("serve"' in MAIN_PY
    assert "def _host_main" in MAIN_PY
    assert "cmd_preview" in MAIN_PY
    assert "cmd_tile" in MAIN_PY


def test_extract_oblique1_allows_90deg_pair() -> None:
    pads = [
        _Pad(0.0, 0.0, 0.9, 1.3),
        _Pad(1.90, 0.0, 0.9, 1.3),
        _Pad(0.0, 10.0, 0.9, 1.3),
        _Pad(0.0, 11.90, 0.9, 1.3),
    ]
    same = _extract_same(pads, boxed=[0, 1])
    assert all(_pair_axis(pads, g) == "H" for g in same)
    used = sorted(i for g in same for i in g)
    assert used == [0, 1]
    obl = _extract_oblique(pads, boxed=[0, 1], algo=1)
    used_o = sorted(i for g in obl for i in g)
    assert used_o == [0, 1, 2, 3]


def test_extract_oblique2_follows_rotated_template() -> None:
    import math

    ang = math.radians(30.0)
    dx, dy = 1.90 * math.cos(ang), 1.90 * math.sin(ang)
    pads = [
        _Pad(0.0, 0.0, 0.8, 0.5),
        _Pad(dx, dy, 0.8, 0.5),
        _Pad(20.0, 0.0, 0.8, 0.5),
        _Pad(20.0 + dx, dy, 0.8, 0.5),
        _Pad(40.0, 1.0, 0.8, 0.5),
        _Pad(40.0 + 1.90, 1.0, 0.8, 0.5),
    ]
    groups = _extract_oblique(pads, boxed=[0, 1], algo=2)
    assert len(groups) >= 2
    used = sorted(i for g in groups for i in g)
    assert 0 in used and 1 in used and 2 in used and 3 in used


def test_polarized_led_oblique2_pairs_rotated_copies() -> None:
    """YuHua 提取斜角度2: mixed anode/cathode is one footprint at any angle.

    Default 提取选择的相同焊盘坐标 stays translation+180° so chips do not
    flip axis. Radial 灯板 copies need 斜角度2, and must not fall back to
    N=1 (a marker on every same-size pad).
    """
    import math

    pads = []
    boxed = None
    for deg in (0, 30, 45, 90, 150, 180, 270):
        rad = math.radians(deg)
        x0, y0 = 20.0 * math.cos(rad), 20.0 * math.sin(rad)
        x1 = x0 + 2.0 * math.cos(rad)
        y1 = y0 + 2.0 * math.sin(rad)
        i = len(pads)
        pads.append(_Pad(x0, y0, 1.2, 1.2))
        pads.append(_Pad(x1, y1, 0.7, 0.7))
        if deg == 0:
            boxed = [i, i + 1]
    extra = len(pads)
    pads.append(_Pad(0.0, 0.0, 1.2, 1.2))
    same = _extract_same(pads, boxed=boxed)
    assert all(len(g) == 2 for g in same)
    used_same = sorted(i for g in same for i in g)
    assert extra not in used_same
    # 0° and 180° copies only (indices 0,1 and the 180° pair).
    assert used_same == [0, 1, 10, 11]
    obl = _extract_oblique(pads, boxed=boxed, algo=2)
    assert len(obl) == 7
    assert all(len(g) == 2 for g in obl)
    used = {i for g in obl for i in g}
    assert extra not in used
    assert used == set(range(extra))
    from gerber_ocr.pad_geom import pads_obb

    cx, cy, _w, _h, _a = pads_obb(
        [(pads[i].X, pads[i].Y, pads[i].W, pads[i].H) for i in obl[0]]
    )
    d0 = min(((pads[i].X - cx) ** 2 + (pads[i].Y - cy) ** 2) ** 0.5 for i in obl[0])
    assert d0 > 0.4


def test_select_same_returns_template_pool() -> None:
    pads = [
        _Pad(0.0, 0.0, 0.5, 0.4),
        _Pad(1.2, 0.0, 0.5, 0.4),
        _Pad(20.0, 0.0, 0.5, 0.4),
        _Pad(21.2, 0.0, 0.5, 0.4),
        _Pad(40.0, 0.0, 1.2, 1.2),
    ]
    hit = _select_same(pads, boxed=[0, 1])
    assert sorted(hit) == [0, 1, 2, 3]
    assert _material_id(pads[4].W, pads[4].H) != _material_id(pads[0].W, pads[0].H)


def test_select_same_keeps_boxed_3x4_grid() -> None:
    """YuHua 选择相同焊盘 is size highlight, not ExtractSame leftover n=4/n=9."""
    pads = []
    for c in range(4):
        pads.append(_Pad(c * 1.0, 8.0, 0.8, 1.1))
    for r in range(4):
        for c in range(3):
            pads.append(_Pad(c * 1.0, r * 1.0, 0.8, 1.1))
    boxed = list(range(16))
    extract = _extract_same(pads, boxed=[0, 1, 2, 3])
    extract_hit = sorted({i for g in extract for i in g})
    assert extract_hit == [0, 1, 2, 3]
    assert len(extract_hit) < 16
    hit = _select_same(pads, boxed=boxed)
    assert sorted(hit) == list(range(16))


def test_select_same_mixed_led_keeps_both_pin_sizes() -> None:
    pads = [
        _Pad(0.0, 0.0, 1.2, 1.2),
        _Pad(2.0, 0.0, 0.7, 0.7),
        _Pad(20.0, 0.0, 1.2, 1.2),
        _Pad(22.0, 0.0, 0.7, 0.7),
        _Pad(40.0, 40.0, 1.2, 1.2),
        _Pad(0.0, 40.0, 2.0, 2.0),
    ]
    hit = _select_same(pads, boxed=[0, 1])
    assert sorted(hit) == [0, 1, 2, 3, 4]


def test_expand_lamp_template_pairs_mixed_size() -> None:
    pads = [
        _Pad(0.0, 0.0, 1.0, 1.0),
        _Pad(1.8, 0.0, 1.39, 2.56),
        _Pad(20.0, 0.0, 1.0, 1.0),
        _Pad(21.8, 0.0, 1.39, 2.56),
        _Pad(40.0, 40.0, 5.0, 5.0),
    ]
    exp = _expand_lamp_template(pads, boxed=[0])
    assert sorted(exp) == [0, 1]
    obl = _extract_oblique(pads, boxed=exp, algo=2)
    used = sorted(i for g in obl for i in g)
    assert used == [0, 1, 2, 3]


def test_expand_lamp_skips_same_shape_decoy_circle() -> None:
    """2mm round + 1mm round at 3.6mm used to win on copy-count; mate must be the rect."""
    import math

    ang = math.radians(45.0)
    dx, dy = 3.95 * math.cos(ang), 3.95 * math.sin(ang)
    pads = [
        _Pad(0.0, 0.0, 2.0, 2.0),
        _Pad(dx, dy, 1.17, 2.55),
        _Pad(3.62, 0.0, 1.0, 1.0),
        _Pad(30.0, 0.0, 2.0, 2.0),
        _Pad(30.0 + dx, dy, 1.17, 2.55),
        _Pad(33.62, 0.0, 1.0, 1.0),
    ]
    exp = _expand_lamp_template(pads, boxed=[0])
    assert sorted(exp) == [0, 1]
    many = _expand_lamp_template(pads, boxed=[0, 2, 3])
    assert sorted(many) == [0, 1]


def test_two_pin_lamp_center_and_oblique_angle() -> None:
    """Coord at pad midpoint; 45° LED must not cardinal-snap to 0."""
    import math

    from gerber_ocr.gerview import snap_angle

    dx, dy = 3.95 * math.cos(math.radians(45.0)), 3.95 * math.sin(math.radians(45.0))
    pads = [
        _Pad(0.0, 0.0, 2.0, 2.0),
        _Pad(dx, dy, 1.17, 2.55),
    ]
    mx, my = dx / 2.0, dy / 2.0
    pair = math.degrees(math.atan2(dy, dx)) % 180.0
    pkg = CLUSTER[CLUSTER.find("public static double PackageRot") :]
    assert "padCount == 2" in pkg
    assert "SnapNearCardinal" in pkg.split("return Cardinal")[0]
    snapped = snap_angle(pair)
    assert abs((snapped % 180) - 45.0) < 1.0
    assert abs(mx - 0.0) > 0.5 and abs(my - 0.0) > 0.5
    cx, cy = (pads[0].X + pads[1].X) / 2.0, (pads[0].Y + pads[1].Y) / 2.0
    assert abs(cx - mx) < 1e-9 and abs(cy - my) < 1e-9
    assert "idx.Count == 2" in CLUSTER[CLUSTER.find("void PadsObb") : CLUSTER.find("static double PadsMainAngle")]


def test_layer_rot90_transforms_pad_aabb_corners() -> None:
    assert "ScreenPadBox" in BOARD
    assert "PadLocalExtent(gp, out double a" in BOARD
    rot = MAIN[MAIN.find("void RotateSelectedLayer") : MAIN.find("void NudgeSelectedLayer")]
    assert "xf.Angle = (xf.Angle + deg)" in rot
    assert "_board.GraphicLayer" in rot
    assert "Gv.Rot90Layer" in MAIN


def test_apply_view_sidecars_and_crop(tmp_path: Path) -> None:
    mask = np.zeros((20, 20), dtype=bool)
    mask[4:8, 4:8] = True
    layer = ViewLayer("a.gtl", "a.gtl", "gerber", (255, 0, 0), mask=mask, parsed=None)
    png = tmp_path / "board.png"
    png.write_bytes(b"x")
    (tmp_path / "board.xform").write_text("a.gtl\t0\t1\t0\t0\t0\t0.5\t-0.25\n", encoding="utf-8")
    (tmp_path / "board.crop").write_text("1,2,3,4\n", encoding="utf-8")
    crop = apply_view_sidecars([layer], png, ppm=10.0)
    assert crop == (1.0, 2.0, 3.0, 4.0)
    assert layer.positive is False
    assert layer.flip_x is True
    assert abs(layer.offset_x - 5.0) < 1e-9
    assert abs(layer.offset_y - 2.5) < 1e-9
    box = intersect_crop((0.0, 0.0, 10.0, 10.0), crop)
    assert box == (1.0, 2.0, 3.0, 4.0)


def test_silk_preferred_angles_skip_15_when_cardinal() -> None:
    class _Silk:
        regions = []
        flashes = []

    angs = silk_preferred_angles(_Silk())
    assert 0.0 in angs and 90.0 in angs
    assert 15.0 not in angs
    gray = np.zeros((32, 32), np.uint8)
    gray[8:24, 8:24] = 180
    out = _prep_ocr_gray(gray)
    assert out.max() > 0
    assert _angle_delta(10, 350) < 21


def _rot(ox, oy, ca, sa):
    return ca * ox - sa * oy, sa * ox + ca * oy


def _extract_oblique(pads, boxed, algo):
    """Mirror PadCluster.ExtractOblique 1=90° turns, 2=any angle."""
    from tests.test_ocr_form import _footprint_template, _group, _group_same_size, _material_id

    foot = _footprint_template(pads, boxed)
    if foot is not None:
        template, pool = foot
        n = len(template)
        return _oblique_place(pads, pool, n, template, algo)
    freq = {}
    seed = boxed[0]
    best = -1
    best_key = None
    for i in boxed:
        key = _material_id(pads[i].W, pads[i].H)
        freq[key] = freq.get(key, 0) + 1
        if freq[key] > best:
            best = freq[key]
            seed = i
            best_key = key
    same_boxed = [i for i in boxed if _material_id(pads[i].W, pads[i].H) == best_key]
    boxed_pads = [pads[i] for i in same_boxed]
    local = _group(boxed_pads)
    if len(local) <= 1:
        n = max(1, len(same_boxed) if len(local) == 0 else len(local[0]))
    else:
        sizes = [len(g) for g in local]
        n = min(set(sizes), key=lambda k: (-sizes.count(k), k))
    pool = [i for i, p in enumerate(pads) if _material_id(p.W, p.H) == best_key]
    template = None
    for g in local:
        if len(g) == n:
            template = [boxed_pads[i] for i in g]
            break
    if template is None and len(boxed_pads) >= n:
        template = boxed_pads[:n]
    if n <= 1 or template is None or len(template) != n:
        return _group_same_size(pads, pool, n, template)
    return _oblique_place(pads, pool, n, template, algo)


def _oblique_place(pads, pool, n, template, algo):
    from tests.test_ocr_form import _material_id

    origin = template[0]
    seed_mat = _material_id(origin.W, origin.H)
    offsets = [(template[k].X - origin.X, template[k].Y - origin.Y) for k in range(1, n)]
    slot_mat = [_material_id(template[k].W, template[k].H) for k in range(1, n)]
    used = set()
    groups = []
    pair_tol = 0.10
    for seed_i in pool:
        if seed_i in used or _material_id(pads[seed_i].W, pads[seed_i].H) != seed_mat:
            continue
        matched = None
        if algo == 1:
            for ca, sa in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                g = [seed_i]
                taken = {seed_i}
                ok = True
                for k, (ox, oy) in enumerate(offsets):
                    tx = pads[seed_i].X + ca * ox - sa * oy
                    ty = pads[seed_i].Y + sa * ox + ca * oy
                    hit = None
                    best_d = pair_tol
                    want = slot_mat[k]
                    for j in pool:
                        if j in used or j in taken:
                            continue
                        if _material_id(pads[j].W, pads[j].H) != want:
                            continue
                        d = ((pads[j].X - tx) ** 2 + (pads[j].Y - ty) ** 2) ** 0.5
                        if d <= best_d:
                            best_d = d
                            hit = j
                    if hit is None:
                        ok = False
                        break
                    g.append(hit)
                    taken.add(hit)
                if ok:
                    matched = g
                    break
        else:
            if not offsets:
                matched = [seed_i]
            else:
                o0x, o0y = offsets[0]
                tmpl_len = (o0x * o0x + o0y * o0y) ** 0.5
                tmpl_ang = np.arctan2(o0y, o0x)
                want1 = slot_mat[0]
                for j in pool:
                    if j == seed_i or j in used or _material_id(pads[j].W, pads[j].H) != want1:
                        continue
                    dx = pads[j].X - pads[seed_i].X
                    dy = pads[j].Y - pads[seed_i].Y
                    length = (dx * dx + dy * dy) ** 0.5
                    if abs(length - tmpl_len) > pair_tol:
                        continue
                    ang = np.arctan2(dy, dx) - tmpl_ang
                    ca, sa = np.cos(ang), np.sin(ang)
                    g = [seed_i, j]
                    taken = {seed_i, j}
                    ok = True
                    for k in range(1, len(offsets)):
                        ox, oy = offsets[k]
                        tx = pads[seed_i].X + ca * ox - sa * oy
                        ty = pads[seed_i].Y + sa * ox + ca * oy
                        hit = None
                        best_d = pair_tol
                        want = slot_mat[k]
                        for u in pool:
                            if u in used or u in taken:
                                continue
                            if _material_id(pads[u].W, pads[u].H) != want:
                                continue
                            d = ((pads[u].X - tx) ** 2 + (pads[u].Y - ty) ** 2) ** 0.5
                            if d <= best_d:
                                best_d = d
                                hit = u
                        if hit is None:
                            ok = False
                            break
                        g.append(hit)
                        taken.add(hit)
                    if ok:
                        matched = g
                        break
        if matched is None and algo != 1:
            # C# MatchTemplateAnyAngle falls back to 0/90/180/270 turns.
            for ca, sa in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                g = [seed_i]
                taken = {seed_i}
                ok = True
                for k, (ox, oy) in enumerate(offsets):
                    tx = pads[seed_i].X + ca * ox - sa * oy
                    ty = pads[seed_i].Y + sa * ox + ca * oy
                    hit = None
                    best_d = pair_tol
                    want = slot_mat[k]
                    for j in pool:
                        if j in used or j in taken:
                            continue
                        if _material_id(pads[j].W, pads[j].H) != want:
                            continue
                        d = ((pads[j].X - tx) ** 2 + (pads[j].Y - ty) ** 2) ** 0.5
                        if d <= best_d:
                            best_d = d
                            hit = j
                    if hit is None:
                        ok = False
                        break
                    g.append(hit)
                    taken.add(hit)
                if ok:
                    matched = g
                    break
        if matched is None:
            continue
        used.update(matched)
        groups.append(matched)
    return groups


def _lamp_board_path() -> Path | None:
    for p in (ROOT / "灯板.gbx", Path("/tmp/gerber/灯板.gbx")):
        if p.is_file():
            return p
    return None


def test_lamp_board_mixed_led_extract_centers_between_pads() -> None:
    """Customer 灯板: boxing a polarized LED must not mark every 1mm pad."""
    import math

    import pytest

    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.pad_geom import pads_obb

    lamp = _lamp_board_path()
    if lamp is None:
        pytest.skip("没有 灯板.gbx")
    g = parse_gerber(lamp)
    pads = []
    for f in g.flashes:
        w, h = abs(f.width), abs(f.height)
        if max(w, h) > 8:
            continue
        pads.append(_Pad(f.x, f.y, w, h))
    boxed = None
    for i, a in enumerate(pads):
        if abs(a.W - 1.0) > 0.05 or abs(a.H - 1.0) > 0.05:
            continue
        for j, b in enumerate(pads):
            if j == i:
                continue
            d = math.hypot(a.X - b.X, a.Y - b.Y)
            if 1.6 < d < 2.4 and _material_id(a.W, a.H) != _material_id(b.W, b.H):
                boxed = [i, j]
                break
        if boxed:
            break
    assert boxed is not None
    same = _extract_same(pads, boxed=boxed)
    obl = _extract_oblique(pads, boxed=boxed, algo=2)
    assert same and all(len(g) == 2 for g in same)
    assert obl and all(len(g) == 2 for g in obl)
    assert len(obl) >= len(same)
    ones = sum(1 for p in pads if abs(p.W - 1.0) < 0.05 and abs(p.H - 1.0) < 0.05)
    assert len(same) < ones
    cx, cy, _w, _h, _a = pads_obb(
        [(pads[i].X, pads[i].Y, pads[i].W, pads[i].H) for i in obl[0]]
    )
    d0 = min(math.hypot(pads[i].X - cx, pads[i].Y - cy) for i in obl[0])
    assert d0 > 0.35


def test_lamp_board_one_pad_expands_to_all_angle_pairs() -> None:
    """圆形灯板: box one 2mm round LED pad, pair the elongated pin, keep tilt."""
    import math

    import pytest

    from gerber_ocr.gerber import parse_gerber

    lamp = _lamp_board_path()
    if lamp is None:
        pytest.skip("没有 灯板.gbx")
    g = parse_gerber(lamp)
    pads = []
    for f in g.flashes:
        w, h = abs(f.width), abs(f.height)
        if max(w, h) > 8:
            continue
        pads.append(_Pad(f.x, f.y, w, h))
    seed = next(
        i
        for i, p in enumerate(pads)
        if abs(p.W - 2.0) < 0.05 and abs(p.H - 2.0) < 0.05
    )
    exp = _expand_lamp_template(pads, boxed=[seed])
    assert len(exp) == 2
    assert seed in exp
    a, b = pads[exp[0]], pads[exp[1]]
    assert math.hypot(a.X - b.X, a.Y - b.Y) <= 5.5 + 1e-6
    assert _roundish(a) != _roundish(b)
    obl = _extract_oblique(pads, boxed=exp, algo=2)
    assert len(obl) >= 5
    assert all(len(g) == 2 for g in obl)
    rounds = sum(1 for p in pads if abs(p.W - 2.0) < 0.05 and abs(p.H - 2.0) < 0.05)
    assert len(obl) <= rounds
    angs = []
    for grp in obl:
        dx = pads[grp[1]].X - pads[grp[0]].X
        dy = pads[grp[1]].Y - pads[grp[0]].Y
        angs.append(math.degrees(math.atan2(dy, dx)) % 180.0)
    tilted = [a for a in angs if min(abs(a - 0), abs(a - 90), abs(a - 180)) > 8]
    assert tilted, angs
    mx = (a.X + b.X) / 2.0
    my = (a.Y + b.Y) / 2.0
    assert math.hypot(mx - a.X, my - a.Y) > 0.8
