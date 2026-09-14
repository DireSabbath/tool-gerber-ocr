"""Business dataset: import -> extract -> silk OCR -> MES export at industrial coverage."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest

from gerber_ocr.export import MES_XLSX_SHEETS, write_xlsx
from gerber_ocr.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parents[1]
DS2 = ROOT / "DS2L02196A"
LV = ROOT / "111"
LAMP = ROOT / "\u706f\u677f.gbx"


@pytest.mark.slow
@pytest.mark.gerber_data
def test_ds2_panel_silk_covers_connectors_and_export():
    pytest.importorskip("rapidocr_onnxruntime")
    result = run_pipeline(DS2, do_ocr=True, roi_ocr=True)
    pads = [p for p in result.placements if p.pad_count > 0]
    assert pads
    assert all(p.refdes for p in pads)
    attached = Counter(
        p.refdes
        for p in pads
        if p.match in ("silk-ocr", "roi-ocr", "panel-ocr")
    )
    for name in ("J1A", "J1B", "U8S", "Q1", "C18S"):
        assert attached[name] >= 6, (name, attached[name])
    from openpyxl import load_workbook

    path = Path("/tmp/ds2-mes-export.xlsx")
    write_xlsx(result.placements, path, side="T")
    wb = load_workbook(path)
    assert tuple(wb.sheetnames) == MES_XLSX_SHEETS
    place = wb[MES_XLSX_SHEETS[0]]
    refs = [row[0].value for row in place.iter_rows(min_row=2) if row[0].value]
    assert "J1B" in refs
    assert refs.count("J1B") >= 6
    assert len(refs) == len(pads)


@pytest.mark.slow
@pytest.mark.gerber_data
def test_lv46260_and_lamp_export_cover():
    pytest.importorskip("rapidocr_onnxruntime")
    lv = run_pipeline(LV, do_ocr=True, roi_ocr=False)
    pads = [p for p in lv.placements if p.pad_count > 0]
    assert all(p.refdes for p in pads)
    silk_r = {
        p.refdes
        for p in pads
        if p.match in ("silk-ocr", "roi-ocr", "panel-ocr") and p.refdes.startswith("R")
    }
    assert {"R1", "R2", "R3", "R4", "R5"} <= silk_r
    lamp = run_pipeline([str(LAMP)], do_ocr=False)
    leds = [p for p in lamp.placements if p.refdes.startswith("LED") and p.pad_count > 0]
    assert len(leds) >= 300
    from openpyxl import load_workbook

    path = Path("/tmp/lamp-mes-export.xlsx")
    write_xlsx(lamp.placements, path)
    place = load_workbook(path)[MES_XLSX_SHEETS[0]]
    refs = [row[0].value for row in place.iter_rows(min_row=2)]
    assert sum(1 for r in refs if str(r).startswith("LED")) >= 300
    assert all(r for r in refs)
