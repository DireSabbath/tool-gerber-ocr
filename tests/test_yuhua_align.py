"""YuHua desktop alignment: per-layer xform, oblique extract, crop, RapidOCR, no CLI."""

from pathlib import Path

import numpy as np

from gerber_ocr.ocr import silk_preferred_angles, _prep_ocr_gray, _angle_delta
from gerber_ocr.view_layers import ViewLayer, apply_view_sidecars, intersect_crop
from tests.test_ocr_form import _Pad, _extract_same, _pair_axis, _material_id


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
        "提取斜角度相同焊盘坐标1",
        "提取斜角度相同焊盘坐标2",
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
    assert "Gv.ExtractOblique1" in MAIN
    assert "PadCluster.ExtractOblique" in MAIN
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


def test_select_same_returns_template_pool() -> None:
    pads = [
        _Pad(0.0, 0.0, 0.5, 0.4),
        _Pad(1.2, 0.0, 0.5, 0.4),
        _Pad(20.0, 0.0, 0.5, 0.4),
        _Pad(21.2, 0.0, 0.5, 0.4),
        _Pad(40.0, 0.0, 1.2, 1.2),
    ]
    hit = []
    for g in _extract_same(pads, boxed=[0, 1]):
        hit.extend(g)
    assert sorted(hit) == [0, 1, 2, 3]
    assert _material_id(pads[4].W, pads[4].H) != _material_id(pads[0].W, pads[0].H)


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
    from tests.test_ocr_form import _group, _group_same_size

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
    origin = template[0]
    offsets = [(template[k].X - origin.X, template[k].Y - origin.Y) for k in range(1, n)]
    used = set()
    groups = []
    pair_tol = 0.10
    for seed_i in pool:
        if seed_i in used:
            continue
        matched = None
        if algo == 1:
            for ca, sa in ((1, 0), (0, 1), (-1, 0), (0, -1)):
                g = [seed_i]
                taken = {seed_i}
                ok = True
                for ox, oy in offsets:
                    tx = pads[seed_i].X + ca * ox - sa * oy
                    ty = pads[seed_i].Y + sa * ox + ca * oy
                    hit = None
                    best_d = pair_tol
                    for j in pool:
                        if j in used or j in taken:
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
                for j in pool:
                    if j == seed_i or j in used:
                        continue
                    dx = pads[j].X - pads[seed_i].X
                    dy = pads[j].Y - pads[seed_i].Y
                    ln = (dx * dx + dy * dy) ** 0.5
                    if abs(ln - tmpl_len) > pair_tol:
                        continue
                    ang = np.arctan2(dy, dx) - tmpl_ang
                    ca, sa = float(np.cos(ang)), float(np.sin(ang))
                    g = [seed_i, j]
                    taken = {seed_i, j}
                    ok = True
                    for ox, oy in offsets[1:]:
                        tx = pads[seed_i].X + ca * ox - sa * oy
                        ty = pads[seed_i].Y + sa * ox + ca * oy
                        hit = None
                        best_d = pair_tol
                        for k in pool:
                            if k in used or k in taken:
                                continue
                            d = ((pads[k].X - tx) ** 2 + (pads[k].Y - ty) ** 2) ** 0.5
                            if d <= best_d:
                                best_d = d
                                hit = k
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
