from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_altium_pnp_text,
    parse_expedition_text,
    parse_ipc2581_stackup_text,
    parse_ipc2581_text,
    parse_odb_components_text,
    parse_odb_eda_text,
    parse_odb_job,
    parse_proteus_pnp_text,
)
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import (
    assign_feeders,
    dump_plc,
    infer_feeder,
    load_plc_ex,
    write_changeover,
    write_europlacer_csv,
)
from gerber_ocr.library import NOZZLE_TYPES, load_nozzle_types, save_nozzle_types
from gerber_ocr.match import Placement


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        2,
        kw.get("w", 1.0),
        kw.get("h", 0.5),
        1,
        "g",
        pads=[(x - 0.4, y, 0.5, 0.4), (x + 0.4, y, 0.5, 0.4)],
        part=kw.get("part", ""),
        material=kw.get("mat", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_altium_pnp_mil_and_mm():
    mil = parse_altium_pnp_text(
        "Units: mil\nDesignator,Center-X(mil),Center-Y(mil),Rotation,Layer,Footprint,Comment\n"
        "R1,100,200,90,TOP,0603,10k\n"
    )
    assert len(mil) == 1
    assert abs(mil[0].x - 2.54) < 1e-9
    assert abs(mil[0].y - 5.08) < 1e-9
    assert abs(mil[0].rotation - 90) < 1e-9
    mm = parse_altium_pnp_text(
        "Designator,Center-X(mm),Center-Y(mm),Rotation,Layer,Comment\nC1,1.25,2.5,0,Bottom,100n\n"
    )
    assert abs(mm[0].x - 1.25) < 1e-9
    assert mm[0].extra.get("side") == "B"


def test_easyeda_cell_mil_suffix(tmp_path: Path):
    src = tmp_path / "e.csv"
    src.write_text(
        "# EasyEDA Pick Place\nDesignator,Mid X,Mid Y,Layer,Rotation,Footprint\n"
        'C1,394.0mil,1181.1mil,TOP,0,C0402\n',
        encoding="utf-8",
    )
    job = run_job(action="easyeda-import", input=str(src), out=str(tmp_path / "e.plc"))
    rows = load_plc_ex(job["out"])
    assert rows[0].refdes == "C1"
    assert abs(rows[0].x - 394.0 * 0.0254) < 1e-6
    assert rows[0].extra.get("cad") == "EASYEDA"


def test_expedition_header_and_loose():
    hdr = parse_expedition_text(
        "REFDES COMP_X COMP_Y COMP_ROTATION COMP_PACKAGE PLACEMENT_LAYER\n"
        "U1 1000 2000 90 SOIC8 TOP\n"
        "R2 0 0 0 0402 UNPLACED\n"
    )
    by = {p.refdes: p for p in hdr}
    assert "U1" in by and "R2" not in by
    assert abs(by["U1"].x - 25.4) < 1e-6
    assert by["U1"].extra.get("footprint") == "SOIC8"
    loose = parse_expedition_text("R1 0402 500 400 180 BOTTOM\n")
    assert loose[0].refdes == "R1"
    assert abs(loose[0].x - 12.7) < 1e-9
    assert loose[0].extra.get("side") == "B"


def test_proteus_thou():
    rows = parse_proteus_pnp_text(
        "; Proteus\nUNITS,THOU\nR1,RES0402,1000,2000,90,TOP\n"
    )
    assert rows[0].refdes == "R1"
    assert abs(rows[0].x - 25.4) < 1e-9


def test_ipc2581_package_height_and_stackup():
    xml = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <Stackup name="s" overallThickness="1.6"/>
    <Package name="RES0603" height="0.45"/>
    <Step>
      <Component refDes="R1" packageRef="RES0603" layerRef="TOP">
        <Xform x="1" y="2" rotation="0"/>
      </Component>
    </Step>
  </CadData>
</IPC-2581>
"""
    rows = parse_ipc2581_text(xml)
    assert rows[0].extra.get("comp_height") == "0.45"
    assert parse_ipc2581_stackup_text(xml) == 1.6


def test_odb_spec_cmp_units_inch_and_eda(tmp_path: Path):
    spec = parse_odb_components_text(
        "UNITS=INCH\nCMP 0 1.0 2.0 90 N J10 2300046 ;0=1\n"
    )
    assert spec[0].refdes == "J10"
    assert spec[0].part == "2300046"
    assert abs(spec[0].x - 25.4) < 1e-9
    extra_n = parse_odb_components_text("CMP 0 10.0 20.0 90 N N R1 ;0603\n")
    assert extra_n[0].refdes == "R1"
    assert extra_n[0].part == "0603"
    eda = parse_odb_eda_text("PKG PQFP100 0.5 -1 -1 1 1\nNET GND\nNET VCC\n")
    assert eda["packages"] == ["PQFP100"]
    assert eda["nets"] == ["GND", "VCC"]
    job = tmp_path / "odb"
    (job / "steps" / "pcb" / "eda").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "comp_+_top").mkdir(parents=True)
    (job / "steps" / "pcb" / "eda" / "data").write_text(
        "PKG PQFP100 0.5 -1 -1 1 1\nNET GND\nNET VCC\n", encoding="ascii"
    )
    (job / "steps" / "pcb" / "layers" / "comp_+_top" / "components").write_text(
        "UNITS=MM\nCMP 0 5.0 6.0 0 N U1 ???\nTOP 0 5.1 6.0 0 N 0 0 1\n",
        encoding="ascii",
    )
    rows = parse_odb_job(job)
    assert rows[0].refdes == "U1"
    assert rows[0].extra.get("footprint") == "PQFP100"
    assert rows[0].extra.get("net") == "GND"


def test_changeover_assign_feeder_europlacer(tmp_path: Path):
    a = _p("R1", 1, 2, part="0603", mat="R0603")
    b = _p("C1", 3, 4, part="0402", mat="C0402")
    assert infer_feeder(a).startswith("8")
    n = assign_feeders([a, b])
    assert n == 2
    xlsx = write_changeover([a, b], tmp_path / "co.xlsx", machine="S1NPM", program="JOB1")
    assert xlsx.is_file()
    from openpyxl import load_workbook

    wb = load_workbook(xlsx)
    ws = wb.active
    assert ws.cell(8, 7).value == 1
    csvp = write_europlacer_csv([a], tmp_path / "eu.csv")
    text = csvp.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#EUROPLACER"
    plc = dump_plc([a, b], tmp_path / "in.plc")
    job = run_job(action="assign-height", plc=str(plc), out=str(tmp_path / "h.plc"))
    assert job["height"] == 2
    got = load_plc_ex(job["out"])
    assert got[0].extra.get("comp_height")
    job2 = run_job(action="europlacer-export", plc=str(plc), out=str(tmp_path / "eu2.csv"))
    assert Path(job2["out"]).read_text(encoding="utf-8").startswith("#EUROPLACER")


def test_nozzle_catalog_roundtrip(tmp_path: Path):
    assert load_nozzle_types(tmp_path) == tuple(NOZZLE_TYPES)
    save_nozzle_types(list(NOZZLE_TYPES) + ["TYPE-205"], tmp_path)
    assert "TYPE-205" in load_nozzle_types(tmp_path)
