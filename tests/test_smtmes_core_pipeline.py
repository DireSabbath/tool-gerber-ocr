"""Core chain: import layers -> extract coords -> silk OCR -> coordinate export."""

from argparse import Namespace
from pathlib import Path

from gerber_ocr.__main__ import cmd_silk_ocr
from gerber_ocr.export import CSV_FIELDS, dump_plc, load_plc, write_xlsx
from gerber_ocr.gerber import GerberLayer
from gerber_ocr.match import Placement
from gerber_ocr.ocr import OcrHit
from gerber_ocr.pipeline import ocr_existing_placements
from gerber_ocr.winforms_preview import write_preview


GERBER = "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.5*%\nD10*\nX0Y0D03*\nX4000000Y2000000D03*\nM02*\n"


def test_preview_import_skips_clustering(tmp_path: Path) -> None:
    gbx = tmp_path / "pads.gbx"
    gbx.write_text(GERBER, encoding="ascii")
    png = tmp_path / "import.png"
    meta = write_preview(gbx, png)
    assert meta["placements"] == 0
    plc = png.with_suffix(".plc").read_text(encoding="utf-8").splitlines()
    assert plc[0].startswith("refdes")
    assert len([ln for ln in plc[1:] if ln.strip()]) == 0
    pads = png.with_suffix(".pads").read_text(encoding="utf-8").splitlines()
    assert len([ln for ln in pads[1:] if ln.strip()]) >= 2
    extracted = write_preview(gbx, tmp_path / "extract.png", extract=True)
    assert extracted["placements"] >= 1
    rows = (tmp_path / "extract.png").with_suffix(".layers").read_text(encoding="utf-8").splitlines()
    coord = rows[0].split("\t")
    assert coord[0] == "坐标层"
    assert int(coord[1]) == extracted["placements"]
    imported_rows = png.with_suffix(".layers").read_text(encoding="utf-8").splitlines()
    assert imported_rows[0].split("\t")[0] == "坐标层"
    assert imported_rows[0].split("\t")[1] == "0"


def test_silk_ocr_appends_refdes_without_moving_xy(monkeypatch) -> None:
    silk = GerberLayer("silk.gto", "mm", 4, {}, [], [], [])
    rows = [
        Placement(
            refdes="",
            x=10.0,
            y=20.0,
            rotation=90,
            pad_count=2,
            width=1.6,
            height=0.8,
            score=0.0,
            match="extract",
        ),
        Placement(
            refdes="U1",
            x=40.0,
            y=50.0,
            rotation=0,
            pad_count=8,
            width=5.0,
            height=5.0,
            score=0.9,
            match="CRB",
        ),
    ]

    def fake_silk(_layer, **_kw):
        return [
            OcrHit(
                text="R12",
                x=10.05,
                y=20.02,
                width=1.0,
                height=0.8,
                score=0.98,
                rotation=0.0,
                source="silk-ocr",
            )
        ]

    monkeypatch.setattr("gerber_ocr.pipeline.has_stroke_silk", lambda _sl: True)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_silk_layer", fake_silk)
    monkeypatch.setattr("gerber_ocr.pipeline.ocr_component_rois", lambda *_a, **_k: [])
    out, notes = ocr_existing_placements(rows, [silk])
    assert len(out) == 2
    assert out[0].x == 10.0 and out[0].y == 20.0
    assert out[0].rotation == 90
    assert out[0].refdes == "R12"
    assert out[1].refdes == "U1"
    assert out[1].match == "CRB"
    assert out[1].x == 40.0 and out[1].y == 50.0
    assert any("丝印识别" in n for n in notes)


def test_silk_ocr_cli_preserves_plc_coords(tmp_path: Path, monkeypatch) -> None:
    rows = [
        Placement(
            refdes="",
            x=3.5,
            y=4.5,
            rotation=0,
            pad_count=2,
            width=1.0,
            height=0.5,
            score=0.0,
            match="pad",
        )
    ]
    plc = tmp_path / "in.plc"
    dump_plc(rows, plc)

    def fake_ocr(placements, silk, **_kw):
        assert len(placements) == 1
        assert placements[0].x == 3.5
        updated = [
            Placement(
                refdes="C7",
                x=placements[0].x,
                y=placements[0].y,
                rotation=placements[0].rotation,
                pad_count=placements[0].pad_count,
                width=placements[0].width,
                height=placements[0].height,
                score=0.8,
                match=placements[0].match,
                ocr_text="C7",
            )
        ]
        return updated, ["丝印识别 1/1"]

    monkeypatch.setattr("gerber_ocr.pipeline.ocr_existing_placements", fake_ocr)
    dest = tmp_path / "out.plc"
    rc = cmd_silk_ocr(Namespace(plc=str(plc), out=str(dest), cache="", gerber=""))
    assert rc == 0
    got = load_plc(dest)
    assert len(got) == 1
    assert got[0].refdes == "C7"
    assert got[0].x == 3.5 and got[0].y == 4.5


def test_xlsx_has_one_coordinate_sheet(tmp_path: Path) -> None:
    from openpyxl import load_workbook

    rows = [
        Placement(
            refdes="R1",
            x=1.25,
            y=2.5,
            rotation=90,
            pad_count=2,
            width=1.6,
            height=0.8,
            score=1.0,
            match="extract",
        ),
        Placement(
            refdes="R2",
            x=3.0,
            y=2.5,
            rotation=90,
            pad_count=2,
            width=1.6,
            height=0.8,
            score=1.0,
            match="extract",
        ),
    ]
    path = tmp_path / "coords.xlsx"
    write_xlsx(rows, path, side="T")
    wb = load_workbook(path)
    assert wb.sheetnames == ["坐标"]
    place = wb["坐标"]
    assert [c.value for c in next(place.iter_rows(min_row=1, max_row=1))] == list(CSV_FIELDS)
    assert place.cell(2, 1).value == "R1"
    assert place.cell(2, 2).value == 1.25
    silk_only = tmp_path / "silk.xlsx"
    write_xlsx(
        [
            Placement(
                refdes="R9",
                x=1.0,
                y=2.0,
                rotation=0,
                pad_count=0,
                width=1.0,
                height=0.5,
                score=0.9,
                match="仅丝印",
            )
        ],
        silk_only,
    )
    silk_wb = load_workbook(silk_only)
    assert silk_wb["坐标"].cell(2, 1).value == "R9"
    assert silk_wb["坐标"].cell(2, 2).value == 1.0
    assert silk_wb["坐标"].cell(2, 5).value == "TopLayer"


def test_desktop_chain_is_import_ocr_export() -> None:
    root = Path(__file__).resolve().parents[1]
    main = (root / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    preview = (root / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    open_g = main[main.find("void OpenGerber") : main.find("void ClearBoard")]
    assert "ocr: false, after: AfterGerberImport" in open_g
    assert "extract: false" in open_g
    after = main[main.find("void AfterGerberImport") : main.find("void PresentCoordOcrStatus")]
    assert "Gv.ImportHint" in after
    assert "ShowLabels = false" in after
    assert "EnsureSilkLayerVisible" not in after
    assert "GraphicMode = _board.Parts.Count == 0" not in after
    assert "SyncGraphicLayer()" in after
    assert "GraphicMode = LayerCanGrabPads(name)" in main
    assert "void OpenOcrForm()" in main
    assert "bool StartSilkOcr" in main
    assert "void SilkOcr()" not in main
    assert "_queuedJob" not in main
    assert "silk-ocr" in (root / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    main_py = (root / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")
    assert "stage=ocr:" in main_py
    assert "on_progress=" in main_py
    assert "do_extract = bool(extract or do_ocr)" in preview
    assert not (root / "gerber_ocr" / "job_cli.py").exists()
    exp = (root / "gerber_ocr" / "export.py").read_text(encoding="utf-8")
    assert 'ws.title = "坐标"' in exp
    assert "贴片坐标" not in exp
    assert "ApplyCoordLayerVisible" in main
    assert "n_parts if is_coord" in preview
