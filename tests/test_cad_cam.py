from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_ipc2581_text,
    parse_ipc2581_nets_text,
    parse_odb_components_text,
    parse_odb_job,
    parse_odb_nets_text,
)
from gerber_ocr.gerview import YAMAHA_RETRY_MODE
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex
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


IPC2581 = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <Bom>
    <BomItem refDes="R1"><Text name="VALUE">10k</Text></BomItem>
  </Bom>
  <CadData>
    <Step>
      <Component refDes="R1" packageRef="RES0603" layerRef="TOP">
        <Xform x="1.25" y="2.5" rotation="90"/>
      </Component>
      <Component refDes="C1" packageRef="CAP0402" layerRef="BOTTOM">
        <Xform x="8" y="4" rotation="0"/>
      </Component>
      <LogicalNet name="GND">
        <PinRef componentRef="R1" pin="1"/>
        <PinRef componentRef="C1" pin="2"/>
      </LogicalNet>
      <Profile>
        <Polygon>
          <PolyStep x="0" y="0"/>
          <PolyStep x="10" y="0"/>
          <PolyStep x="10" y="5"/>
          <PolyStep x="0" y="5"/>
        </Polygon>
      </Profile>
    </Step>
  </CadData>
</IPC-2581>
"""


def test_parse_ipc2581_components_and_nets():
    rows = parse_ipc2581_text(IPC2581)
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 1.25) < 1e-9
    assert abs(by["R1"].y - 2.5) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["R1"].part == "10k"
    assert by["C1"].extra.get("side") == "B"
    nets = parse_ipc2581_nets_text(IPC2581)
    assert {n["refdes"] for n in nets} == {"R1", "C1"}
    assert nets[0]["net"] == "GND"


def test_parse_odb_cmp_and_nets():
    text = (
        "CMP 0 10.0 20.0 90 N N R1 ;0603\n"
        "CMP 1 30.0 40.0 0 N N C1\n"
        "PRP Package '100n'\n"
    )
    rows = parse_odb_components_text(text)
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 10) < 1e-9
    assert by["R1"].part == "0603"
    assert by["C1"].part == "100n"
    nets = parse_odb_nets_text("$NETS\nGND\nR1-1\nC1-2\n$\n")
    assert nets[0]["net"] == "GND"
    assert nets[0]["refdes"] == "R1"
    assert nets[0]["pin"] == "1"


def test_ipc2581_and_odb_job_import(tmp_path: Path):
    xml = tmp_path / "board.xml"
    xml.write_text(IPC2581, encoding="utf-8")
    seed = dump_plc([_p("R1", 0, 0, part="old")], tmp_path / "in.plc")
    imp = run_job(
        action="ipc2581-import",
        plc=str(seed),
        input=str(xml),
        out=str(tmp_path / "ipc.plc"),
    )
    assert imp["matched"] == 1
    assert imp["added"] == 1
    assert imp["nets"] == 2
    assert abs(imp["board_w"] - 10) < 1e-6
    assert abs(imp["board_h"] - 5) < 1e-6
    rows = load_plc_ex(imp["out"])
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 1.25) < 1e-9
    assert by["R1"].part == "10k"
    assert by["R1"].extra.get("net") == "GND"
    assert by["C1"].extra.get("net") == "GND"
    assert by["R1"].extra.get("board_w") == "10.0" or float(by["R1"].extra.get("board_w") or 0) == 10.0

    job = tmp_path / "odb"
    (job / "steps" / "pcb" / "layers" / "comp_+_top").mkdir(parents=True)
    (job / "steps" / "pcb" / "layers" / "comp_+_top" / "components").write_text(
        "CMP 0 5.0 6.0 0 N N U1 ;QFN\n",
        encoding="ascii",
    )
    (job / "steps" / "pcb" / "netlist").write_text("$NETS\nVCC\nU1-8\n$\n", encoding="ascii")
    odb = run_job(
        action="odb-import",
        input=str(job),
        out=str(tmp_path / "odb.plc"),
    )
    assert odb["added"] == 1
    got = load_plc_ex(odb["out"])
    assert got[0].refdes == "U1"
    assert got[0].part == "QFN"
    assert got[0].extra.get("net") == "VCC"
    assert parse_odb_job(job / "steps" / "pcb" / "layers" / "comp_+_top" / "components")[0].refdes == "U1"


def test_kitting_list_and_yamaha_retry(tmp_path: Path):
    plc = dump_plc(
        [
            _p("R1", 1, 2, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
            _p("R2", 3, 4, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
            _p("C1", 5, 6, part="100n", mat="C0402"),
        ],
        tmp_path / "kit.plc",
    )
    kit = run_job(
        action="kitting",
        plc=str(plc),
        out=str(tmp_path / "kit.xlsx"),
        stem="P1",
        line="S1NPM",
        side="T",
    )
    from openpyxl import load_workbook

    ws = load_workbook(kit["xlsx"]).active
    headers = [ws.cell(7, i).value for i in range(1, 9)]
    assert "\u6761\u7801" in headers
    mats = [ws.cell(7 + i, 1).value for i in range(1, 4) if ws.cell(7 + i, 1).value]
    assert "R0603" in mats
    codes = [ws.cell(7 + i, 4).value for i in range(1, 4) if ws.cell(7 + i, 4).value]
    assert any(str(c).startswith("P1-") for c in codes)
    stamped = load_plc_ex(kit["plc"])
    assert all(p.extra.get("barcode") for p in stamped)

    chk = run_job(action="kitting-check", plc=str(kit["plc"]), out=str(tmp_path / "chk.plc"))
    assert chk["groups"] == 2
    assert chk["ok"] is False
    assert any(i["err"] == "feeder" for i in chk["issues"])

    yam = run_job(action="yamaha-export", plc=str(plc), out=str(tmp_path / "y.plc"), stem="job")
    yrows = load_plc_ex(yam["out"])
    assert yrows[0].extra.get("retry") == YAMAHA_RETRY_MODE
    assert yrows[0].extra.get("board_fix") == "\u5916\u5f62\u57fa\u51c6"
    assert yrows[0].extra.get("polarity") == "Left"


def test_pnp_csv_roundtrip_and_gencad(tmp_path: Path):
    from gerber_ocr.cad_cam import parse_gencad_text, parse_gencad_nets_text
    from gerber_ocr.job_ops import write_centroid_csv, write_panasonic_csv

    src = [_p("R1", 1.25, 2.5, part="10k"), _p("C1", 8, 4, part="100n", extra={"skip": "1"})]
    csvp = write_centroid_csv(src, tmp_path / "cent.csv", side="B")
    imp = run_job(action="pnp-import", input=str(csvp), out=str(tmp_path / "pnp.plc"))
    assert imp["added"] == 1 or imp["added"] == 2
    rows = {p.refdes: p for p in load_plc_ex(imp["out"])}
    assert abs(rows["R1"].x - 1.25) < 1e-9
    assert rows["R1"].extra.get("side") == "B"
    pan = write_panasonic_csv(src, tmp_path / "pana.csv", side="T")
    p2 = run_job(action="pnp-import", input=str(pan), out=str(tmp_path / "pana.plc"))
    got = {p.refdes: p for p in load_plc_ex(p2["out"])}
    assert got["C1"].extra.get("skip") == "1"

    text = (
        "$HEADER\nGENCAD 1.4\n$END\n"
        "$COMPONENTS\n"
        "R1\nPACK 0603\nPLACE 1.25 2.5\nROTATION 90\nLAYER TOP\n$\n"
        "C1 0402 8.0 4.0 0 BOTTOM\n"
        "$ENDCOMPONENTS\n"
        "$SIGNALS\nGND\nR1 1\nC1 2\n$ENDSIGNALS\n"
    )
    comps = parse_gencad_text(text)
    by = {p.refdes: p for p in comps}
    assert abs(by["R1"].x - 1.25) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["R1"].part == "0603"
    assert by["C1"].extra.get("side") == "B"
    nets = parse_gencad_nets_text(text)
    assert {n["refdes"] for n in nets} == {"R1", "C1"}
    gcd = tmp_path / "board.cad"
    gcd.write_text(text, encoding="ascii")
    gimp = run_job(action="gencad-import", input=str(gcd), out=str(tmp_path / "gcd.plc"))
    assert gimp["added"] == 2
    assert gimp["nets"] == 2


def test_idf_and_pnp_inch(tmp_path: Path):
    from gerber_ocr.cad_cam import parse_idf_text

    idf = (
        ".HEADER\nBOARD1\nMM\n2020 1 1 0 0 0\n"
        ".ELECTRICAL\n"
        'R1 RES0603 1.25 2.5 90.0 TOP PLACED\n'
        '"C1" "CAP0402" 8.0 4.0 0 BOTTOM UNPLACED\n'
        ".END_ELECTRICAL\n"
    )
    rows = {p.refdes: p for p in parse_idf_text(idf)}
    assert abs(rows["R1"].x - 1.25) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["C1"].extra.get("side") == "B"
    assert rows["C1"].extra.get("skip") == "1"
    path = tmp_path / "board.emn"
    path.write_text(idf, encoding="ascii")
    imp = run_job(action="idf-import", input=str(path), out=str(tmp_path / "idf.plc"))
    assert imp["added"] == 2

    inch = tmp_path / "inch.csv"
    inch.write_text(
        "# UNITS INCH\nRefDes,MidX,MidY,Rotation,Side,Part\nR1,0.1000,0.2000,0,T,10k\n",
        encoding="ascii",
    )
    pnp = run_job(action="pnp-import", input=str(inch), out=str(tmp_path / "inch.plc"))
    got = load_plc_ex(pnp["out"])[0]
    assert abs(got.x - 2.54) < 1e-6
    assert abs(got.y - 5.08) < 1e-6


def test_specctra_dsn_import(tmp_path: Path):
    from gerber_ocr.cad_cam import parse_specctra_text

    dsn = (
        "(pcb board\n"
        "  (resolution um 1)\n"
        "  (placement\n"
        "    (component RES0603\n"
        "      (place R1 1250 2500 front 90)\n"
        "    )\n"
        "    (component CAP0402\n"
        "      (place C1 8000 4000 0 back)\n"
        "    )\n"
        "  )\n"
        ")\n"
    )
    rows = {p.refdes: p for p in parse_specctra_text(dsn)}
    assert abs(rows["R1"].x - 1.25) < 1e-6
    assert abs(rows["R1"].y - 2.5) < 1e-6
    assert abs(rows["R1"].rotation - 90) < 1e-6
    assert rows["R1"].part == "RES0603"
    assert rows["C1"].extra.get("side") == "B"
    path = tmp_path / "board.dsn"
    path.write_text(dsn, encoding="ascii")
    imp = run_job(action="dsn-import", input=str(path), out=str(tmp_path / "dsn.plc"))
    assert imp["added"] == 2
