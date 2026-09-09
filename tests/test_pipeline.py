from pathlib import Path
from collections import Counter

import pytest

from gerber_ocr.gerber import guess_roles, parse_gerber
from gerber_ocr.pads import components_from_layers
from gerber_ocr.pipeline import collect_gerbers, run_pipeline

SAMPLES = Path("/workspace/DS2L02196A")
SAMPLES_111 = Path("/workspace/111")


def test_collects_and_parses_ds2_and_111():
    files = collect_gerbers(SAMPLES)
    roles = guess_roles(files)
    assert roles["silk"], "应识别丝印层"
    assert roles["pads"] or roles["paste"], "应识别焊盘或锡膏层"
    silk = parse_gerber(roles["silk"][0])
    assert silk.draws, "钢网-SY 位号是笔画字，必须解析 D01"
    assert len(silk.draws) > 1000

    files111 = collect_gerbers(SAMPLES_111)
    roles111 = guess_roles(files111)
    assert roles111["pads"], "111 GTL 铜皮应作为焊盘"
    assert roles111["silk"], "111 GTS 阻焊笔画应作为识别层"
    gko = parse_gerber(roles111["outline"][0]) if roles111["outline"] else None
    if gko:
        assert gko.draws, "GKO 外形是笔画"


def test_ds2_components_cover_board():
    result = run_pipeline(SAMPLES, do_ocr=False)
    assert result.components, "应聚类出元件"
    assert 50 < len(result.components) < 800


def test_lv46260_roles_and_pairs():
    files = collect_gerbers(SAMPLES_111)
    assert files, "应收集到 111/*.gbx"
    roles = guess_roles(files)
    assert roles["pads"], "GTL 铜皮应作为焊盘层"
    assert roles["silk"], "GTS 阻焊笔画应作为识别层"
    pads = parse_gerber(roles["pads"][0])
    comps = components_from_layers([pads])
    two = sum(1 for c in comps if c.pad_count == 2)
    assert two >= 50, "圆形阵列应为成对焊盘"
    assert 40 < len(comps) < 800


def test_group_key_is_footprint_not_refdes():
    from gerber_ocr.desktop import _group_key
    from gerber_ocr.match import Placement

    def place(name, n, w, h, pads):
        return Placement(
            refdes=name,
            x=0,
            y=0,
            rotation=0,
            pad_count=n,
            width=w,
            height=h,
            score=1,
            match="geom",
            pads=pads,
        )

    r = place("R12", 2, 1.0, 2.3, [(0, 0, 0.8, 0.8), (2.0, 0, 0.8, 0.8)])
    c = place("C4", 2, 2.3, 1.0, [(0, 0, 0.8, 0.8), (0, 2.0, 0.8, 0.8)])
    u = place(
        "R12",
        8,
        5.0,
        5.0,
        [(i * 0.5, 0, 0.4, 1.0) for i in range(8)],
    )
    assert _group_key(r) == _group_key(c)
    assert _group_key(r) != _group_key(u)


def test_desktop_window_strings():
    from gerber_ocr import desktop

    assert desktop.APP_TITLE == "Gerber 位号识别"
    src = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "cad与bom" not in src
    assert "by_QQ" not in src
    assert "位号OCR实时校正" in src
    assert "上一个(F1)" in src
    assert "下一个(F2)" in src
    assert "请选择坐标所属面别" in src
    assert "抓坐标" in src
    assert "自动标注" in src
    assert "文件导入" in src
    assert "RS274X 或 DXF 文件" in src
    assert "导入 Gerber" in src
    assert "坐标层" in src
    assert "正片" in src and "负片" in src
    assert "选择颜色" in src


@pytest.mark.slow
def test_ds2_stroke_ocr_extracts_real_refdes():
    from gerber_ocr.ocr import ocr_silk_layer

    files = collect_gerbers(SAMPLES)
    silk = parse_gerber(guess_roles(files)["silk"][0])
    hits = ocr_silk_layer(silk)
    names = {h.text for h in hits}
    assert any(n.startswith("R") and n.endswith("S") for n in names), names
    assert any(n.startswith("C") for n in names)
    assert "NTC1" in names or any(n.startswith("NTC") for n in names)
    assert "EC8C" in names or any(n.startswith("EC") for n in names)


@pytest.mark.slow
def test_ds2_ocr_names_components():
    result = run_pipeline(SAMPLES, do_ocr=True, roi_ocr=True)
    stats = result.stats()
    named = stats["named"]
    assert named >= stats["components"], "元件应全覆盖位号"
    ocr_named = sum(1 for p in result.placements if p.match in ("silk-ocr", "roi-ocr", "panel-ocr"))
    assert ocr_named >= 30, "SY 笔画上应识出真实丝印位号"
    ics = [p for p in result.placements if p.pad_count >= 13]
    assert ics, "应聚类出多脚 IC"
    silk_ics = [p for p in ics if p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.refdes.startswith("U")]
    assert len(silk_ics) >= 6, f"多脚 IC 应贴到丝印 U* 而不是几何补号: {[(p.refdes, p.match, p.pad_count) for p in ics[:12]]}"
    u8 = [p for p in result.placements if p.pad_count == 24]
    assert u8 and all(p.refdes.startswith("U8") and p.match in ("silk-ocr", "roi-ocr", "panel-ocr") for p in u8), u8
    c18 = [p for p in result.placements if p.refdes == "C18S" and p.pad_count > 0]
    assert len(c18) >= 6, "C18S 应识出并贴到元件，不能只当几何补号"
    q3 = [p for p in result.placements if p.pad_count == 3]
    assert q3 and all(p.refdes.startswith("Q") and p.match in ("silk-ocr", "roi-ocr", "panel-ocr") for p in q3), q3
    attached = Counter(
        p.refdes
        for p in result.placements
        if p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.pad_count > 0
    )
    for name in ("U8S", "U7C", "U6S", "U2", "Q1", "J1A", "R20S", "C18S", "NTC1", "EC8C", "U5T"):
        assert attached[name] >= 6, (name, attached[name], attached.most_common(20))
    r20 = [
        p
        for p in result.placements
        if p.refdes == "R20S" and p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.pad_count > 0
    ]
    assert all(p.pad_count == 2 for p in r20), r20
    b2 = [
        p
        for p in result.placements
        if p.refdes == "B2" and p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.pad_count >= 5
    ]
    assert len(b2) >= 6, ("B2", attached["B2"], [(p.pad_count, p.match) for p in result.placements if p.refdes == "B2"])
    j1b = [
        p
        for p in result.placements
        if p.refdes == "J1B" and p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.pad_count == 4
    ]
    assert len(j1b) >= 6, ("J1B", attached["J1B"])


@pytest.mark.slow
def test_lv46260_full_cover():
    result = run_pipeline(SAMPLES_111, do_ocr=True, roi_ocr=False)
    assert result.components
    assert all(p.refdes for p in result.placements if p.pad_count > 0)
    silk_r = {
        p.refdes
        for p in result.placements
        if p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.refdes.startswith("R")
    }
    assert {"R1", "R2", "R3", "R4", "R5"} <= silk_r, silk_r
    attached = {
        p.refdes
        for p in result.placements
        if p.pad_count == 2 and p.match in ("silk-ocr", "roi-ocr", "panel-ocr")
    }
    assert {"R1", "R2", "R3", "R4", "R5"} <= attached, attached
    assert not any(
        p.refdes.startswith("F") and p.match in ("silk-ocr", "roi-ocr", "panel-ocr")
        for p in result.placements
    ), "阻焊上目视是 R 不是 F"


def test_pipeline_existing_skips_when_no_ocr():
    first = run_pipeline(SAMPLES, do_ocr=False)
    assert first.components
    assert any(getattr(p, "pads", None) for p in first.placements)
    second = run_pipeline(SAMPLES, do_ocr=False, existing=first)
    assert second is first
