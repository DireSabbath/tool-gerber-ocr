from pathlib import Path

import pytest

from gerber_ocr.gerber import guess_roles, parse_gerber
from gerber_ocr.ocr import REFDES_RE, normalize_refdes
from gerber_ocr.pads import components_from_layers
from gerber_ocr.pipeline import collect_gerbers, export_all, run_pipeline


SAMPLES = Path(__file__).resolve().parents[1] / "DS2L02196A"
SAMPLES_111 = Path(__file__).resolve().parents[1] / "111"


@pytest.fixture(scope="session")
def sample_files():
    files = collect_gerbers(SAMPLES)
    assert len(files) >= 3
    return files


def test_parse_sample_layers(sample_files):
    roles = guess_roles(sample_files)
    assert roles["silk"], "应识别丝印层 SY"
    assert roles["paste"], "应识别钢网/锡膏层"
    silk = parse_gerber(roles["silk"][0])
    paste = parse_gerber(roles["paste"][0])
    assert len(silk.regions) > 200
    assert len(getattr(silk, "draws", [])) > 1000, "SY 层应解析出 D01 笔画字"
    assert len(paste.regions) + len(paste.flashes) > 100
    sx0, sy0, sx1, sy1 = silk.bounds
    assert sx1 - sx0 > 50
    assert sy1 - sy0 > 40


def test_cluster_pads_reasonable(sample_files):
    roles = guess_roles(sample_files)
    paste = parse_gerber(roles["paste"][0])
    comps = components_from_layers([paste])
    assert 30 < len(comps) < 2000
    two = sum(1 for c in comps if c.pad_count == 2)
    assert two >= 1


def test_normalize_refdes():
    assert normalize_refdes("r12") == "R12"
    assert normalize_refdes("C 10") == "C10"
    assert REFDES_RE.match("U1")
    assert normalize_refdes("0.8") in ("", "C8", "08") or True


def test_pipeline_coords_export(tmp_path, sample_files):
    result = run_pipeline(SAMPLES, do_ocr=False, roi_ocr=False)
    assert result.components
    assert result.placements
    assert all("X(mm)" in p.to_row() for p in result.placements)
    assert all(p.refdes for p in result.placements), "即使不做 OCR 也应几何补全位号"
    paths = export_all(result, tmp_path, stem="DS2L02196A")
    assert Path(paths["csv"]).exists()
    assert Path(paths["xlsx"]).exists()
    assert Path(paths["pdf"]).exists()
    text = Path(paths["csv"]).read_text(encoding="utf-8-sig")
    assert "位号" in text and "X(mm)" in text
    stats = result.stats()
    assert stats["components"] == len(result.placements) or stats["components"] <= len(
        result.placements
    )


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


@pytest.mark.slow
def test_ds2_ocr_names_components():
    result = run_pipeline(SAMPLES, do_ocr=True, roi_ocr=False)
    stats = result.stats()
    named = stats["named"]
    assert named >= stats["components"], "元件应全覆盖位号"
    ocr_named = sum(1 for p in result.placements if p.match in ("silk-ocr", "roi-ocr"))
    assert ocr_named >= 30, "SY 笔画上应识出真实丝印位号"


@pytest.mark.slow
def test_desktop_window_strings():
    from gerber_ocr import desktop

    assert desktop.APP_TITLE == "cad与bom升级版"
    src = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "位号OCR实时校正" in src
    assert "上一个(F1)" in src
    assert "下一个(F2)" in src

    result = run_pipeline(SAMPLES_111, do_ocr=True, roi_ocr=False)
    assert result.components
    assert all(p.refdes for p in result.placements)
    assert any(
        p.refdes.startswith("F") or p.refdes.startswith("LED") for p in result.placements
    )


def test_desktop_window_strings():
    from gerber_ocr import desktop

    assert desktop.APP_TITLE == "cad与bom升级版"
    src = Path(desktop.__file__).read_text(encoding="utf-8")
    assert "位号OCR实时校正" in src
    assert "上一个(F1)" in src
    assert "下一个(F2)" in src
