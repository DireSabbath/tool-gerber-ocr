from pathlib import Path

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


def test_desktop_window_strings():
    from gerber_ocr import desktop

    assert desktop.APP_TITLE.startswith("cad与bom升级版")
    assert "by_QQ:791492921" in desktop.APP_TITLE
    src = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "位号OCR实时校正" in src
    assert "上一个(F1)" in src
    assert "下一个(F2)" in src
    assert "请选择你采集坐标所属的面别" in src
    assert "抓坐标" in src
    assert "自动标注" in src
    assert "文件导入" in src
    assert "RS274X 或 DXF 文件" in src
    assert "处理Gerber或DXF" in src
    assert "坐标层" in src
    assert "正片" in src and "负片" in src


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
    result = run_pipeline(SAMPLES, do_ocr=True, roi_ocr=False)
    stats = result.stats()
    named = stats["named"]
    assert named >= stats["components"], "元件应全覆盖位号"
    ocr_named = sum(1 for p in result.placements if p.match in ("silk-ocr", "roi-ocr"))
    assert ocr_named >= 30, "SY 笔画上应识出真实丝印位号"


@pytest.mark.slow
def test_lv46260_full_cover():
    result = run_pipeline(SAMPLES_111, do_ocr=True, roi_ocr=False)
    assert result.components
    assert all(p.refdes for p in result.placements)
    assert any(
        p.refdes.startswith("F") or p.refdes.startswith("LED")
        for p in result.placements
    )
