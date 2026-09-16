from pathlib import Path
from collections import Counter

import pytest

from gerber_ocr.gerber import guess_roles, parse_gerber
from gerber_ocr.pads import components_from_layers
from gerber_ocr.pipeline import collect_gerbers, run_pipeline

SAMPLES = Path("/workspace/DS2L02196A")
SAMPLES_111 = Path("/workspace/111")


@pytest.mark.gerber_data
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


@pytest.mark.gerber_data
def test_ds2_components_cover_board():
    result = run_pipeline(SAMPLES, do_ocr=False, cad=False)
    assert result.components, "应聚类出元件"
    assert 50 < len(result.components) < 800
    assert 80 <= len(result.components) <= 360


@pytest.mark.gerber_data
def test_ds2_extract_keeps_qfp_soic_and_side():
    result = run_pipeline(SAMPLES, do_ocr=False, cad=False)
    pads = [p for p in result.placements if p.pad_count > 0]
    counts = {p.pad_count for p in pads}
    assert 24 in counts, "铜皮 QFP-24 应补进坐标"
    assert 8 in counts, "铜皮 SOIC-8 应补进坐标"
    assert 13 in counts, "铜皮 U2 模块应补进坐标"
    assert all((p.extra or {}).get("side") == "T" for p in pads)
    assert all((p.extra or {}).get("面") == "T" for p in pads)
    qfp = [p for p in pads if p.pad_count == 24]
    assert len(qfp) >= 6
    assert all(abs((p.rotation % 90) ) < 1.0 or abs((p.rotation % 90) - 90) < 1.0 for p in qfp)
    assert any(abs(p.x - 9.92) < 0.3 and abs(p.y - 4.61) < 0.3 and p.pad_count == 2 for p in pads)
    assert sum(1 for p in pads if p.pad_count == 6) >= 6
    buttons = [p for p in pads if p.pad_count == 6]
    assert all(max(p.width, p.height) >= 6.5 for p in buttons)


@pytest.mark.gerber_data
def test_lv46260_led_keeps_radial_angle():
    result = run_pipeline(SAMPLES_111, do_ocr=False, cad=False)
    twos = [p for p in result.placements if p.pad_count == 2]
    assert twos
    noncard = [
        p
        for p in twos
        if min(abs((p.rotation % 360.0) - t) for t in (0.0, 90.0, 180.0, 270.0, 360.0)) > 8.0
    ]
    assert len(noncard) >= 80, (len(noncard), len(twos), sorted({round(p.rotation) for p in twos})[:20])
    assert all((p.extra or {}).get("side") == "T" for p in result.placements if p.pad_count > 0)


@pytest.mark.gerber_data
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
    from gerber_ocr import desktop, ocr

    assert desktop.APP_TITLE == "Gerber 位号识别"
    src = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "cad与bom" not in src
    assert "by_QQ" not in src
    assert "tkinter" not in src
    ocr_src = Path(ocr.__file__).read_text(encoding="utf-8")
    assert "def ocr_index_caption" in ocr_src
    assert "def ocr_split_char_boxes" in ocr_src
    assert "def pick_char_at" in ocr_src
    root = Path(__file__).resolve().parents[1]
    cs = "\n".join(p.read_text(encoding="utf-8") for p in (root / "desktop_win").glob("*.cs"))
    assert "位号OCR实时校正" in cs
    assert "上一个(F1)" in cs
    assert "下一个(F2)" in cs
    assert "请选择坐标所属面别" in cs
    assert 'Btn("抓坐标"' not in cs
    assert "自动标注" in cs
    assert "文件导入" in cs
    assert "RS274X 或 DXF 文件" not in cs
    assert "RS-274X Gerber" in cs
    assert "识别丝印" not in cs
    assert "坐标层" in cs
    assert "正片" in cs and "负片" in cs
    assert "选择颜色" not in cs
    assert "class OcrForm" in cs
    assert "Gv.AutoMark" in cs
    assert "item(file, Gv.OcrMenu" in cs


@pytest.mark.slow
@pytest.mark.gerber_data
def test_ds2_stroke_ocr_extracts_real_refdes():
    pytest.importorskip("rapidocr_onnxruntime")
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
@pytest.mark.gerber_data
def test_ds2_ocr_names_components():
    pytest.importorskip("rapidocr_onnxruntime")
    result = run_pipeline(SAMPLES, do_ocr=True, roi_ocr=True, cad=False)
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
@pytest.mark.gerber_data
def test_lv46260_full_cover():
    pytest.importorskip("rapidocr_onnxruntime")
    result = run_pipeline(SAMPLES_111, do_ocr=True, roi_ocr=False, cad=False)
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


@pytest.mark.gerber_data
def test_pipeline_existing_skips_when_no_ocr():
    first = run_pipeline(SAMPLES, do_ocr=False, cad=False)
    assert first.components
    assert any(getattr(p, "pads", None) for p in first.placements)
    second = run_pipeline(SAMPLES, do_ocr=False, existing=first)
    assert second is first


LAMP = Path("/workspace/灯板.gbx")

_MACRO_GBR = """G04 Filename: combined.gbx *
G04 + (v) P2.1 "demo.gts" [a001] *
%FSLAX44Y44*%
%MOMM*%
%AMBlob*
4,1,5,-0.60000,-0.80000,
0.60000,-0.80000,
0.60000,0.80000,
-0.60000,0.80000,
-0.60000,-0.80000,0*
%
%ADD10C,1.00000*%
%ADD12Blob*%
%LN(01)demo.gts*%
D10*
X100000Y100000D03*
D12*
X200000Y180000D03*
M02*
"""


def test_parses_custom_am_apertures(tmp_path):
    path = tmp_path / "merged.gbx"
    path.write_text(_MACRO_GBR, encoding="ascii")
    g = parse_gerber(path)
    assert 12 in g.apertures
    ap = g.apertures[12]
    assert ap.kind == "M"
    assert 1.1 <= ap.width_mm <= 1.3
    assert 1.5 <= ap.height_mm <= 1.7
    flash12 = next(f for f in g.flashes if f.dcode == 12)
    assert flash12.width == ap.width_mm
    assert len(flash12.outline) >= 4
    roles = guess_roles([str(path)])
    assert roles["pads"] == [str(path)]
    assert roles["silk"] == [str(path)]


def test_job_collect_keeps_unrelated_single_file(tmp_path):
    from gerber_ocr.pipeline import collect_job_gerbers, job_key, list_sample_jobs

    a = tmp_path / "LV46260.gts.gbx"
    b = tmp_path / "LV46260.gtl.gbx"
    c = tmp_path / "灯板.gbx"
    for p in (a, b, c):
        p.write_text("%FSLAX25Y25*%\n%MOMM*%\nM02*\n", encoding="ascii")
    related = {Path(f).name for f in collect_job_gerbers(a)}
    assert related == {"LV46260.gts.gbx", "LV46260.gtl.gbx"}
    assert collect_job_gerbers(c) == [str(c)]
    assert job_key("DS2L02196A钢网-SY.GBR") == job_key("DS2L02196A钢网-TP.GBR")
    names = {n for n, _ in list_sample_jobs(tmp_path)}
    assert "灯板" in names


@pytest.mark.gerber_data
def test_lamp_board_adapts_without_ocr():
    if not LAMP.is_file():
        pytest.skip("没有 灯板.gbx")
    from gerber_ocr.gerber import has_stroke_silk
    from gerber_ocr.pipeline import collect_gerbers, collect_job_gerbers, list_sample_jobs

    g = parse_gerber(LAMP)
    assert len(g.apertures) > 100, len(g.apertures)
    assert any(a.kind == "M" for a in g.apertures.values())
    sizes = [max(f.width, f.height) for f in g.flashes]
    assert sum(1 for s in sizes if s >= 1.2) > 500
    assert not has_stroke_silk(g)

    roles = guess_roles([str(LAMP)])
    assert roles["pads"], roles
    result = run_pipeline([str(LAMP)], do_ocr=False, cad=False)
    two = sum(1 for c in result.components if c.pad_count == 2)
    four = sum(1 for c in result.components if c.pad_count == 4)
    assert 200 < len(result.components) < 1600, len(result.components)
    assert four >= 300, (four, two, len(result.components))
    fids = [p for p in result.placements if p.refdes.startswith("FID")]
    assert len(fids) < 20, [p.refdes for p in fids]
    leds = [p for p in result.placements if p.refdes.startswith("LED")]
    assert len(leds) >= 300, len(leds)
    assert all(p.refdes for p in result.placements)
    from gerber_ocr.pipeline import export_all
    written = export_all(result, Path("/tmp/lamp-export-quality"), stem="lamp")
    csv_text = Path(written["csv"]).read_text(encoding="utf-8")
    assert csv_text.count("LED") >= 300
    assert csv_text.count("FID") < 20
    with_ocr = run_pipeline([str(LAMP)], do_ocr=True, roi_ocr=True, cad=False)
    assert with_ocr.components
    assert with_ocr.placements
    assert any("笔画丝印" in n for n in with_ocr.notes)
    jobs = list_sample_jobs(Path("/workspace"))
    assert any(n == "灯板" for n, _ in jobs)
    assert collect_job_gerbers(LAMP) == [str(LAMP)]
    assert str(LAMP) in collect_gerbers(Path("/workspace")) or Path(collect_gerbers(LAMP)[0]).name == "灯板.gbx"


@pytest.mark.gerber_data
def test_ds2_and_111_still_separate_roles():
    ds2 = guess_roles(collect_gerbers(SAMPLES))
    assert ds2["silk"] and ds2["paste"] and ds2["pads"]
    assert any("SY" in Path(p).name for p in ds2["silk"])
    assert any("TP" in Path(p).name for p in ds2["paste"])
    assert not any("TP" in Path(p).name for p in ds2["pads"])
    assert any("钢网-" in Path(p).name and "TP" not in Path(p).name and "SY" not in Path(p).name for p in ds2["pads"])
    lv = guess_roles(collect_gerbers(SAMPLES_111))
    assert lv["silk"] and lv["pads"]
    assert Path(lv["silk"][0]).name.lower().find("gts") >= 0
    assert Path(lv["pads"][0]).name.lower().find("gtl") >= 0


def test_ocr_split_char_boxes_keeps_glyph_order():
    from gerber_ocr.ocr import ocr_split_char_boxes

    boxes = ocr_split_char_boxes(0, 0, 40, 10, "R5P6")
    assert len(boxes) == 4
    assert "".join(b[4] for b in boxes) == "R5P6"
    assert boxes[0][0] < boxes[3][0]
    assert ocr_split_char_boxes(0, 0, 8, 8, "") == []
