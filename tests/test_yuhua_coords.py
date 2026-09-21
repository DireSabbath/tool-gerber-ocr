"""YuHua extract coords: flash pads only, AABB center, auto origin lower-left."""

from pathlib import Path

import pytest

from gerber_ocr.pad_geom import pads_obb
from gerber_ocr.pads import _component_from_pads

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
CLUSTER = (ROOT / "desktop_win" / "PadCluster.cs").read_text(encoding="utf-8")
PREVIEW = (ROOT / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")


class _Pad:
    def __init__(self, x, y, w, h, kind="C"):
        self.X, self.Y, self.W, self.H = x, y, w, h
        self.Kind = kind
        self.Pts = []


def _aabb_center(pads):
    """Mirror PadCluster.PadsObb XY (extent AABB, not centroid)."""
    min_x = min_y = 1e18
    max_x = max_y = -1e18
    for p in pads:
        hw = max(abs(p.W), 0.05) / 2.0
        hh = max(abs(p.H), 0.05) / 2.0
        min_x = min(min_x, p.X - hw)
        min_y = min(min_y, p.Y - hh)
        max_x = max(max_x, p.X + hw)
        max_y = max(max_y, p.Y + hh)
    return (min_x + max_x) / 2.0, (min_y + max_y) / 2.0


def _auto_origin_pads(pads):
    """YuHua 自动原点=选中焊盘 AABB 左下."""
    min_x = min(p.X - abs(p.W) / 2.0 for p in pads)
    min_y = min(p.Y - abs(p.H) / 2.0 for p in pads)
    return min_x, min_y


def test_winforms_uses_aabb_center_not_centroid() -> None:
    assert "sx / idx.Count" not in CLUSTER
    assert "(minX + maxX) / 2.0" in CLUSTER
    assert "(minY + maxY) / 2.0" in CLUSTER
    assert "void PadsObb(" in CLUSTER
    pads = [
        _Pad(0.0, 0.0, 1.0, 1.0),
        _Pad(2.0, 1.0, 1.0, 1.0),
        _Pad(2.0, -1.0, 1.0, 1.0),
    ]
    ax, ay = _aabb_center(pads)
    cx = sum(p.X for p in pads) / 3.0
    cy = sum(p.Y for p in pads) / 3.0
    assert abs(ax - 1.0) < 0.2
    assert abs(ay - 0.0) < 0.2
    assert abs(ax - cx) > 0.2 or abs(ay - cy) > 0.01
    ox, oy, _w, _h, _a = pads_obb([(p.X, p.Y, p.W, p.H) for p in pads])
    assert abs(ax - ox) < 1e-9
    assert abs(ay - oy) < 1e-9


def test_auto_origin_lower_left_of_selected() -> None:
    assert "void SetAutoOriginFromSelected()" in MAIN
    assert "_cadOx = minX" in MAIN
    assert "_cadOy = minY" in MAIN
    origin = MAIN[MAIN.find("void SetAutoOriginFromSelected") : MAIN.find("void DeleteSelParts")]
    assert "SetAutoOriginFromGraphicPads" in origin
    assert "PadWorldExtent" in origin
    pads = [_Pad(11.72, 9.93, 1.0, 1.0), _Pad(0.0, 23.07, 1.0, 1.0), _Pad(9.55, 0.0, 1.0, 1.0)]
    ox, oy = _auto_origin_pads(pads)
    assert abs(ox - (0.0 - 0.5)) < 1e-9
    assert abs(oy - (0.0 - 0.5)) < 1e-9


def test_extract_origin_uses_boxed_pads_not_all_matches() -> None:
    """YuHua 自动原点条件=选择的焊盘: boxed nets, not every later same-size hit."""
    extract = MAIN[MAIN.find("int ExtractSelectedGraphics") : MAIN.find("GraphicPad DisplayPad")]
    assert "boxedGps" in extract
    assert "SetAutoOriginFromGraphicPads(boxedGps)" in extract
    assert "SetAutoOriginFromSelected();" not in extract
    boxed = [_Pad(10.0, 10.0, 1.0, 1.0), _Pad(11.9, 10.0, 1.0, 1.0)]
    matches = boxed + [_Pad(10.0, -90.0, 1.0, 1.0), _Pad(11.9, -90.0, 1.0, 1.0)]
    ox, oy = _auto_origin_pads(boxed)
    all_ox, all_oy = _auto_origin_pads(matches)
    assert abs(ox - 9.5) < 1e-9
    assert abs(oy - 9.5) < 1e-9
    assert all_oy < oy - 50
    ax, ay = _aabb_center(boxed)
    assert abs((ax - ox) - 1.45) < 1e-9
    assert abs((ay - oy) - 0.5) < 1e-9


def test_extract_skips_trace_pads_and_sets_origin() -> None:
    extract = MAIN[MAIN.find("int ExtractSelectedGraphics") : MAIN.find("void DeleteSelParts")]
    assert "IsTracePad" in extract
    assert "skip_path=True" in PREVIEW or "skip_path=True" in PREVIEW.replace(" ", "")
    assert 'pad_overlay_prims(parsed_layer, skip_path=True)' in PREVIEW
    assert "SetAutoOriginFromGraphicPads" in extract
    pads = [_Pad(0, 0, 0.8, 0.8, "C"), _Pad(1.2, 0, 0.8, 0.8, "path"), _Pad(1.2, 0, 0.8, 0.8, "C")]
    kept = [p for p in pads if p.Kind.lower() != "path"]
    assert len(kept) == 2
    ax, ay = _aabb_center(kept)
    assert abs(ax - 0.6) < 1e-9
    assert abs(ay - 0.0) < 1e-9


def test_preview_pads_drop_draw_strokes(tmp_path: Path) -> None:
    from gerber_ocr.winforms_preview import write_preview

    gbx = tmp_path / "mix.gtp"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.800*%\n%ADD11C,0.400*%\n"
        "D10*\nX0Y0D03*\nX1500000Y0D03*\n"
        "D11*\nX0Y0D02*\nX400000Y0D01*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    write_preview(gbx, png, dpi=40)
    rows = [ln.split("\t") for ln in png.with_suffix(".pads").read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    kinds = {r[6] for r in rows if len(r) > 6}
    assert "path" not in kinds
    assert "C" in kinds
    assert len(rows) == 2


def test_layer_list_shows_yuhua_names_in_sidecar(tmp_path: Path) -> None:
    from gerber_ocr.winforms_preview import write_preview

    gtp = tmp_path / "board.gtp"
    gto = tmp_path / "board.gto"
    gtp.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.8*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    gto.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.2*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "preview.png"
    write_preview([str(gtp), str(gto)], png, dpi=40)
    rows = {}
    for raw in png.with_suffix(".layers").read_text(encoding="utf-8").splitlines():
        cols = raw.split("\t")
        rows[cols[0]] = cols
    assert rows["board.gtp"][4] == "\u9876\u5c42\u9521\u818f"
    assert rows["board.gto"][4] == "\u9876\u5c42\u4e1d\u5370"
    assert 'cols.Length > 4 && cols[4].Length > 0 ? cols[4] : key' in MAIN


def test_load_graphics_uses_bbox_tocenter() -> None:
    load = MAIN[MAIN.find("void LoadGraphics") : MAIN.find("static string GraphicPadKey")]
    assert "PadLocalCenter" in load
    assert "ToCenter" in load


def test_hud_relative_uses_cad_origin_after_extract() -> None:
    hud = MAIN[MAIN.find("void OnCross") : MAIN.find("bool IsCoordLayerName")]
    assert "_cadOx" in hud
    assert "x - ox" in hud
    assert "y - oy" in hud


def test_coord_list_is_absolute_tocenter_not_origin_relative() -> None:
    """YuHua 设置原点坐标不跟随 + GerberNetCenterCoordinates default false."""
    sync = MAIN[MAIN.find("void SyncCoordList") : MAIN.find("void LoadGraphics")]
    assert "FormatPpNum(wx - _cadOx)" not in sync
    assert "FormatPpNum(wy - _cadOy)" not in sync
    assert "X = FormatPpNum(wx)" in sync
    assert "Y = FormatPpNum(wy)" in sync
    clip = MAIN[MAIN.find("void CopyCoords") : MAIN.find("void ToggleLayerVisible")]
    assert "FormatPpNum(cx - _cadOx)" not in clip
    assert "FormatPpNum(cx)" in clip
    plc = MAIN[MAIN.find("void WritePartsPlc") : MAIN.find("static string SafePlc")]
    assert "wx.ToString" in plc
    assert "_cadOx" not in plc
    # Boxed 0.8mm pad: list must be ToCenter, not half-size relative to LL origin.
    pad = _Pad(9.030, 11.374, 0.85, 0.85)
    ox, oy = _auto_origin_pads([pad])
    assert abs((pad.X - ox) - 0.425) < 1e-9
    assert abs((pad.Y - oy) - 0.425) < 1e-9
    list_x, list_y = pad.X, pad.Y
    assert abs(list_x - 9.030) < 1e-9
    assert abs(list_y - 11.374) < 1e-9


def test_compact_footprint_uses_coordinate_range_4mm() -> None:
    cluster = CLUSTER[CLUSTER.find("static bool CompactFootprint") : CLUSTER.find("static List<GraphicPad> TemplatePads")]
    assert "CoordRangeMm" in cluster
    assert "IcSpanMm" in cluster
    assert "maxdim * 2.2" not in cluster
    assert "Math.Max(2.2" not in cluster


def test_component_from_pads_matches_aabb() -> None:
    pads = [(0.0, 0.0, 2.0, 1.0), (4.0, 0.0, 1.0, 1.0)]
    ox, oy, _w, _h, _a = pads_obb(pads)
    comp = _component_from_pads(pads, "paste")
    assert abs(comp.x - ox) < 1e-9
    assert abs(comp.y - oy) < 1e-9
    cx = (pads[0][0] + pads[1][0]) / 2.0
    assert abs(ox - cx) > 0.2


@pytest.mark.gerber_data
def test_ds2_preview_pads_are_flashes_and_layers_use_yuhua_names(tmp_path: Path) -> None:
    from gerber_ocr.pipeline import collect_job_gerbers
    from gerber_ocr.winforms_preview import write_preview

    files = collect_job_gerbers(ROOT / "DS2L02196A")
    png = tmp_path / "ds2.png"
    write_preview(files, png, dpi=24)
    kinds = {
        ln.split("\t")[6]
        for ln in png.with_suffix(".pads").read_text(encoding="utf-8").splitlines()[1:]
        if ln.strip() and len(ln.split("\t")) > 6
    }
    assert "path" not in kinds
    blob = png.with_suffix(".layers").read_text(encoding="utf-8")
    assert "\u710a\u76d8" in blob or "\u9521\u818f" in blob
    assert "\u4e1d\u5370" in blob
    assert "\u7ebf\u8def" in blob
    rows = [ln.split("\t") for ln in png.with_suffix(".pads").read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
    tp = [r for r in rows if "TP" in r[4]]
    assert tp
    assert all(len(r) < 7 or r[6] != "path" for r in tp)
    assert 300 <= len(tp) <= 400


def test_ds2_paste_085_at_221mm_extracts_two_pin() -> None:
    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.pad_geom import pad_overlay_prims, pad_size_key, pads_obb

    from tests.conftest import SKIP_GERBER
    from tests.test_ocr_form import _Pad, _extract_same

    paste = ROOT / "DS2L02196A" / "DS2L02196A钢网-TP.GBR"
    if not paste.is_file():
        pytest.skip(SKIP_GERBER)
    prims = [
        p
        for p in pad_overlay_prims(parse_gerber(paste), skip_path=True)
        if pad_size_key(p.w, p.h) == (0.85, 0.85)
    ]
    assert len(prims) == 78
    pads = [_Pad(p.x, p.y, p.w, p.h) for p in prims]
    boxed = None
    for i, a in enumerate(pads):
        for j in range(i + 1, len(pads)):
            d = ((a.X - pads[j].X) ** 2 + (a.Y - pads[j].Y) ** 2) ** 0.5
            if 2.18 < d < 2.24:
                boxed = [i, j]
                break
        if boxed:
            break
    assert boxed is not None
    groups = _extract_same(pads, boxed=boxed)
    assert groups
    assert all(len(g) == 2 for g in groups)
    g0 = next(g for g in groups if set(boxed) <= set(g))
    ox, oy, _w, _h, _a = pads_obb([(pads[i].X, pads[i].Y, pads[i].W, pads[i].H) for i in g0])
    assert abs(ox - (pads[boxed[0]].X + pads[boxed[1]].X) / 2.0) < 0.3
    assert abs(oy - (pads[boxed[0]].Y + pads[boxed[1]].Y) / 2.0) < 0.3


def test_ds2_notched_copper_extract_same_is_two_pin() -> None:
    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.pad_geom import pad_overlay_prims

    from tests.conftest import SKIP_GERBER
    from tests.test_ocr_form import _Pad, _extract_same, _pair_axis

    copper = next(
        (
            p
            for p in (ROOT / "DS2L02196A").glob("*")
            if p.is_file() and "SY" not in p.name.upper() and "TP" not in p.name.upper()
            and p.suffix.lower() in {".gbr", ".gbx", ".gtl"}
        ),
        None,
    )
    if copper is None or not copper.is_file():
        pytest.skip(SKIP_GERBER)
    all_prims = pad_overlay_prims(parse_gerber(copper), skip_path=True)
    prims = [
        p
        for p in all_prims
        if abs(p.w - 1.3) < 0.05 and abs(p.h - 0.9) < 0.05
    ]
    assert len(prims) == 84
    pads = [_Pad(p.x, p.y, p.w, p.h) for p in prims]
    boxed = [0]
    for j in range(1, len(pads)):
        dx = pads[0].X - pads[j].X
        dy = pads[0].Y - pads[j].Y
        d = (dx * dx + dy * dy) ** 0.5
        if 1.7 < d < 2.1:
            boxed = [0, j]
            break
    assert len(boxed) == 2
    groups = _extract_same(pads, boxed=boxed)
    assert groups
    assert all(len(g) == 2 for g in groups)
    assert len(groups) == 42
    dx = abs(pads[boxed[0]].X - pads[boxed[1]].X)
    dy = abs(pads[boxed[0]].Y - pads[boxed[1]].Y)
    boxed_axis = "H" if dx >= dy else "V"
    assert all(_pair_axis(pads, g) == boxed_axis for g in groups)

    portrait = [
        p
        for p in all_prims
        if abs(p.w - 0.9) < 0.05 and abs(p.h - 1.3) < 0.05
    ]
    assert len(portrait) == 60
    mixed = pads + [_Pad(p.x, p.y, p.w, p.h) for p in portrait]
    h_boxed = [len(pads)]
    a = mixed[h_boxed[0]]
    for j in range(len(pads) + 1, len(mixed)):
        hx = abs(a.X - mixed[j].X)
        hy = abs(a.Y - mixed[j].Y)
        d = (hx * hx + hy * hy) ** 0.5
        if 1.7 < d < 2.1 and hx > hy:
            h_boxed = [len(pads), j]
            break
    assert len(h_boxed) == 2
    h_groups = _extract_same(mixed, boxed=h_boxed)
    assert len(h_groups) == 30
    assert all(_pair_axis(mixed, g) == "H" for g in h_groups)
