from pathlib import Path

from gerber_ocr.cad_cam import parse_kicad_pos_text, parse_zuken_fte_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import (
    assign_nozzles,
    dump_plc,
    infer_nozzle,
    load_plc_ex,
    write_nozzle_setup,
    write_spi_csv,
)
from gerber_ocr.match import Placement
from gerber_ocr.odb import parse_odb_profile_box


def _p(name, x, y, **kw):
    pads = kw.get("pads")
    if pads is None:
        pads = [(x - 0.4, y, 0.5, 0.4), (x + 0.4, y, 0.5, 0.4)]
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        kw.get("n", len(pads)),
        kw.get("w", 1.0),
        kw.get("h", 0.5),
        1,
        "g",
        pads=pads,
        part=kw.get("part", ""),
        material=kw.get("mat", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_infer_nozzle_eia_led_ic():
    chip = _p("R1", 1, 2, part="0603", w=1.6, h=0.8)
    assert infer_nozzle(chip) == ("CN100", "TYPE-201")
    small = _p("C1", 1, 2, part="R_0402_1005Metric", w=1.0, h=0.5)
    assert infer_nozzle(small) == ("CN065", "TYPE-201")
    led = _p("LED1", 3, 3, part="2835", w=3.5, h=2.8)
    assert infer_nozzle(led)[1] == "TYPE-203"
    ic = _p("U1", 10, 20, part="QFP64", extra={"kind": "ic"})
    assert infer_nozzle(ic) == ("CN220", "TYPE-202")
    bga = _p("U2", 30, 20, part="BGA256", n=256, w=12, h=12, pads=[])
    assert infer_nozzle(bga) == ("CN220", "TYPE-204")


def test_assign_nozzles_keeps_user_value(tmp_path: Path):
    keep = _p("R2", 1, 1, part="0402", extra={"nozzle": "CN999", "nozzle_type": "TYPE-201"})
    fresh = _p("R3", 2, 1, part="0402", w=1.0, h=0.5)
    n = assign_nozzles([keep, fresh])
    assert n == 1
    assert keep.extra["nozzle"] == "CN999"
    assert fresh.extra["nozzle"] == "CN065"
    assert fresh.extra["nozzle_type"] == "TYPE-201"
    plc = dump_plc([keep, fresh], tmp_path / "n.plc")
    job = run_job(action="assign-nozzle", plc=str(plc), out=str(tmp_path / "out.plc"))
    assert job["assigned"] == 0
    xlsx = write_nozzle_setup([fresh], tmp_path / "nozzle.xlsx", machine="1-yg200", program="JOB1")
    assert xlsx.is_file()
    from openpyxl import load_workbook

    wb = load_workbook(xlsx)
    ws = wb.active
    headers = [ws.cell(7, i).value for i in range(1, 4)]
    assert headers[0] is not None
    assert headers[1] is not None


def test_spi_csv_roundtrip(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, part="0603", w=1.6, h=0.8, extra={"side": "T"})]
    path = write_spi_csv(src, tmp_path / "spi.csv")
    text = path.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#SPI"
    assert "1.2500" in text and "1.6000" in text
    job = run_job(action="spi-export", plc=str(dump_plc(src, tmp_path / "a.plc")), out=str(tmp_path / "a2.csv"))
    assert Path(job["out"]).read_text(encoding="utf-8").startswith("#SPI")


def test_odb_profile_stamps_board(tmp_path: Path):
    job = tmp_path / "odb"
    (job / "steps" / "pcb" / "layers" / "comp_+_top").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "profile").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "comp_+_top" / "components").write_text(
        "CMP 0 1.0 2.0 0 N N R1 ;0603\n", encoding="ascii"
    )
    (job / "steps" / "pcb" / "layers" / "profile" / "features").write_text(
        "UNITS=MM\n$1 r0.1\nL 0 0 80 0 1 P 0\nL 80 0 80 50 1 P 0\nL 80 50 0 50 1 P 0\nL 0 50 0 0 1 P 0\n",
        encoding="ascii",
    )
    box = parse_odb_profile_box(job)
    assert box is not None
    assert abs(box[2] - box[0] - 80) < 1e-6
    assert abs(box[3] - box[1] - 50) < 1e-6
    info = run_job(action="odb-import", input=str(job), out=str(tmp_path / "o.plc"))
    assert abs(float(info["board_w"]) - 80) < 1e-6
    assert abs(float(info["board_h"]) - 50) < 1e-6
    rows = load_plc_ex(info["out"])
    assert abs(float(rows[0].extra["board_w"]) - 80) < 1e-6
    assert abs(float(rows[0].extra["board_h"]) - 50) < 1e-6


KICAD = """### Module positions
### Unit = mm, Angle = deg.
## Ref,Val,Package,PosX,PosY,Rot,Side
\"R1\",\"10k\",\"R_0402\",10.0000,20.0000,90.0000,top
\"C1\",\"100n\",\"C_0603\",15.0000,25.0000,0.0000,bottom
"""

ZUKEN = """ .FTE
UNITS MM
R1 R0603 10.0 20.0 90 TOP
U1 QFP64 50.0 40.0 0 BOTTOM
"""


def test_kicad_pos_and_zuken_fte(tmp_path: Path):
    rows = parse_kicad_pos_text(KICAD)
    assert len(rows) == 2
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 10) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["C1"].extra["side"] == "B"
    assert by["R1"].part == "10k"
    kicad = tmp_path / "board.pos"
    kicad.write_text(KICAD, encoding="utf-8")
    imp = run_job(action="kicad-import", input=str(kicad), out=str(tmp_path / "k.plc"))
    assert imp["added"] == 2
    zuken_rows = parse_zuken_fte_text(ZUKEN)
    assert len(zuken_rows) == 2
    zb = {p.refdes: p for p in zuken_rows}
    assert abs(zb["R1"].x - 10) < 1e-9
    assert zb["R1"].extra["footprint"] == "R0603"
    assert zb["U1"].extra["side"] == "B"
    fte = tmp_path / "job.fte"
    fte.write_text(ZUKEN, encoding="utf-8")
    zimp = run_job(action="zuken-import", input=str(fte), out=str(tmp_path / "z.plc"))
    assert zimp["added"] == 2


KICAD_NET = """(export (version D)
  (net (code 1) (name GND)
    (node (ref R1) (pin 1))
    (node (ref C1) (pin 2))
  )
)
"""


def test_kicad_pos_applies_sibling_net(tmp_path: Path):
    from gerber_ocr.cad_cam import parse_kicad_nets_text

    nets = parse_kicad_nets_text(KICAD_NET)
    assert {r["refdes"] for r in nets} == {"R1", "C1"}
    assert nets[0]["net"] == "GND"
    pos = tmp_path / "board.pos"
    pos.write_text(KICAD, encoding="utf-8")
    (tmp_path / "board.net").write_text(KICAD_NET, encoding="utf-8")
    imp = run_job(action="kicad-import", input=str(pos), out=str(tmp_path / "kn.plc"))
    assert imp.get("nets") == 2
    rows = load_plc_ex(imp["out"])
    by = {p.refdes: p for p in rows}
    assert by["R1"].extra.get("net") == "GND"
    assert by["C1"].extra.get("pin") == "2"


def test_fiducial_badmark_csv(tmp_path: Path):
    from gerber_ocr.job_ops import write_badmark_csv, write_fiducial_csv

    fid = _p("FID1", 0.5, 0.5, extra={"fid": "1", "side": "T"})
    bad = _p("BAD1", 9.0, 0.5, extra={"bad": "1", "side": "B"})
    chip = _p("R1", 1, 2, part="0603")
    fp = write_fiducial_csv([fid, bad, chip], tmp_path / "f.csv")
    text = fp.read_text(encoding="utf-8")
    assert text.splitlines()[0] == "#FIDUCIAL"
    assert "FID1" in text and "BAD1" not in text
    bp = write_badmark_csv([fid, bad, chip], tmp_path / "b.csv")
    btxt = bp.read_text(encoding="utf-8")
    assert btxt.splitlines()[0] == "#BADMARK"
    assert "BAD1" in btxt
    plc = dump_plc([fid, bad], tmp_path / "m.plc")
    fe = run_job(action="fiducial-export", plc=str(plc), out=str(tmp_path / "f2.csv"))
    assert Path(fe["out"]).read_text(encoding="utf-8").startswith("#FIDUCIAL")
    be = run_job(action="badmark-export", plc=str(plc), out=str(tmp_path / "b2.csv"))
    assert "BAD1" in Path(be["out"]).read_text(encoding="utf-8")


def test_odb_tools_sizes_flashes(tmp_path: Path):
    from gerber_ocr.odb import gerber_from_odb_features, parse_odb_tools_text

    spec = parse_odb_tools_text("UNITS=MM\nNUM=1\nFINISH_SIZE=0.3\n")
    assert spec["1"][1] == 0.3
    layer = tmp_path / "drill"
    layer.mkdir()
    (layer / "tools").write_text("UNITS=MM\nNUM=1\nFINISH_SIZE=0.3\n", encoding="ascii")
    (layer / "features").write_text("UNITS=MM\nP 1.0 2.0 0 1 P 0\n", encoding="ascii")
    g = gerber_from_odb_features(layer / "features")
    assert len(g.flashes) == 1
    assert abs(g.flashes[0].width - 0.3) < 1e-9
    assert abs(g.flashes[0].height - 0.3) < 1e-9
