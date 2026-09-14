"""SMT-MES core chain: import layers → extract coords → silk OCR → 4-sheet export."""

from pathlib import Path

from gerber_ocr.export import MES_STATION_HINT, MES_XLSX_SHEETS, write_xlsx
from gerber_ocr.gerber import GerberLayer
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex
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


def test_silk_ocr_job_preserves_plc_coords(tmp_path: Path, monkeypatch) -> None:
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
    info = run_job(action="silk-ocr", plc=str(plc), out=str(dest))
    assert info["named"] == 1
    got = load_plc_ex(dest)
    assert len(got) == 1
    assert got[0].refdes == "C7"
    assert got[0].x == 3.5 and got[0].y == 4.5


def test_mes_xlsx_has_four_sheets(tmp_path: Path) -> None:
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
            part="0603",
            material="10k",
            extra={"side": "T", "board_w": "100", "board_h": "50", "station": "1"},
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
            part="0603",
            material="10k",
            extra={"side": "T", "station": "1"},
        ),
    ]
    path = tmp_path / "mes.xlsx"
    write_xlsx(rows, path, side="T")
    wb = load_workbook(path)
    assert tuple(wb.sheetnames) == MES_XLSX_SHEETS
    place = wb["贴片坐标"]
    assert [c.value for c in next(place.iter_rows(min_row=1, max_row=1))] == [
        "位号",
        "X坐标",
        "Y坐标",
        "旋转",
        "面",
        "元件名",
        "元件描述",
    ]
    assert place.cell(2, 1).value == "R1"
    assert place.cell(2, 2).value == 1.25
    assert place.cell(2, 5).value == "T"
    board = wb["基板数据"]
    assert board.cell(2, 1).value == "100"
    assert board.cell(2, 2).value == "50"
    parts = wb["元件数据"]
    assert parts.cell(2, 1).value == "10k"
    assert parts.cell(2, 4).value == 2
    st = wb["站位数据"]
    assert st.cell(2, 1).value == "1"
    empty = tmp_path / "empty.xlsx"
    write_xlsx([], empty)
    hint = load_workbook(empty)["站位数据"]
    assert MES_STATION_HINT in str(hint.cell(2, 1).value)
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
    assert silk_wb["贴片坐标"].max_row == 1


def test_desktop_chain_matches_smtmes_steps() -> None:
    root = Path(__file__).resolve().parents[1]
    main = (root / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    preview = (root / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    job = (root / "gerber_ocr" / "job_cli.py").read_text(encoding="utf-8")
    open_g = main[main.find("void OpenGerber") : main.find("void MergeGerber")]
    assert "ocr: true, after: AfterGerberImport" in open_g
    grab = main[main.find("void GrabCoords()") : main.find("bool HasCadOverlay()")]
    assert "extract: true" in grab
    silk = main[main.find("void SilkOcr()") : main.find("void ExportAll()")]
    assert "silk-ocr" in silk
    assert "StartPreview(" in silk and "ocr: true" in silk
    assert "do_extract = bool(extract or do_ocr)" in preview
    assert 'action == "silk-ocr"' in job
    exp = (root / "gerber_ocr" / "export.py").read_text(encoding="utf-8")
    assert 'ws.title = MES_XLSX_SHEETS[0]' in exp or "贴片坐标" in exp
    reload = main[main.find("void ReloadPreviewCore") : main.find("bool IsCoordLayerName")]
    assert "keepMarks: true" in reload
    assert "n_parts if is_coord" in preview or "n_parts if is_coord" in preview
    assert "ApplyCoordLayerVisible" in main
