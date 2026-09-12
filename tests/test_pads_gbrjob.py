from pathlib import Path

from gerber_ocr.cad_cam import (
    apply_gbrjob_file_functions,
    files_from_gbrjob,
    parse_gbrjob_text,
    parse_ipc2581_pads_text,
    parse_pads_ascii_nets_text,
    parse_pads_ascii_text,
)
from gerber_ocr.cam_ops import apply_layer_roles
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_mycronic_csv, write_samsung_csv
from gerber_ocr.match import Placement
from gerber_ocr.pipeline import collect_job_gerbers
from gerber_ocr.view_layers import ViewLayer, view_kind_from_function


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


PADS = """!PADS-POWERPCB-V9.0-MILS!
*PART*
R1 RES0603 1000 2000 90 TOP
C1
1500 3000 0 BOTTOM
*SIGNAL* GND
R1.1 C1.2
*END*
"""

GBRJOB = """{
  "FilesAttributes": [
    {".FileFunction": ["Copper", "L1", "Top"], "Path": "board.gtl"},
    {".FileFunction": ["SolderPaste", "Top"], "Path": "board.gtp"},
    {".FileFunction": ["Legend", "Top"], "Path": "board.gto"},
    {".FileFunction": ["Soldermask", "Top"], "Path": "board.gts"}
  ]
}
"""

IPC_PADS = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <PadStack name="SMD0603">
      <Circle diameter="0.8"/>
    </PadStack>
    <Pad padStack="SMD0603">
      <Location x="1.25" y="2.5"/>
    </Pad>
    <Pad padStack="SMD0603">
      <Location x="8.0" y="4.0"/>
    </Pad>
  </CadData>
</IPC-2581>
"""


def test_pads_ascii_parts_and_nets():
    rows = parse_pads_ascii_text(PADS)
    by = {p.refdes: p for p in rows}
    assert abs(by["R1"].x - 25.4) < 1e-6
    assert abs(by["R1"].y - 50.8) < 1e-6
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["R1"].part == "RES0603"
    assert by["C1"].extra.get("side") == "B"
    assert abs(by["C1"].x - 38.1) < 1e-6
    nets = parse_pads_ascii_nets_text(PADS)
    assert {n["refdes"] for n in nets} == {"R1", "C1"}
    assert nets[0]["net"] == "GND"


def test_pads_import_job(tmp_path: Path):
    src = tmp_path / "board.asc"
    src.write_text(PADS, encoding="ascii")
    seed = dump_plc([_p("R1", 0, 0, part="old")], tmp_path / "in.plc")
    imp = run_job(
        action="pads-import",
        plc=str(seed),
        input=str(src),
        out=str(tmp_path / "pads.plc"),
    )
    assert imp["matched"] == 1
    assert imp["added"] == 1
    assert imp["nets"] == 2
    rows = {p.refdes: p for p in load_plc_ex(imp["out"])}
    assert abs(rows["R1"].x - 25.4) < 1e-6
    assert rows["R1"].part == "RES0603"
    assert rows["R1"].extra.get("net") == "GND"
    assert rows["C1"].extra.get("side") == "B"


def test_gbrjob_roles_and_collect(tmp_path: Path):
    specs = parse_gbrjob_text(GBRJOB)
    by = {r["name"]: r for r in specs}
    assert by["board.gtl"]["role"] == "copper"
    assert by["board.gtp"]["role"] == "paste"
    assert by["board.gto"]["role"] == "silk"
    assert by["board.gts"]["role"] == "mask"
    assert by["board.gtl"]["side"] == "T"
    gtl = tmp_path / "board.gtl"
    gtp = tmp_path / "board.gtp"
    gto = tmp_path / "board.gto"
    extra = tmp_path / "other.gbl"
    ger = "%FSLAX24Y24*%\n%ADD10C,0.2*%\nX0Y0D03*\nM02*\n"
    for p in (gtl, gtp, gto, extra):
        p.write_text(ger.replace("\\n", "\n"), encoding="ascii")
    job = tmp_path / "board.gbrjob"
    job.write_text(GBRJOB, encoding="ascii")
    found = files_from_gbrjob(job)
    names = {Path(f).name for f in found}
    assert names == {"board.gtl", "board.gtp", "board.gto"}
    collected = {Path(f).name for f in collect_job_gerbers(job)}
    assert "board.gtl" in collected
    assert "other.gbl" not in collected
    gobj = type("G", (), {"file_function": ""})()
    n = apply_gbrjob_file_functions({"board.gtl": gobj}, specs)
    assert n == 1
    assert "Copper" in gobj.file_function
    layers = [
        ViewLayer("t", "board.gtl", "gerber", (255, 0, 0), path="board.gtl", view_kind="unknown"),
        ViewLayer("p", "board.gtp", "gerber", (0, 255, 0), path="board.gtp", view_kind="unknown"),
    ]
    assert apply_layer_roles(layers, specs) == 2
    assert layers[0].view_kind == "copper"
    assert layers[1].view_kind == "paste"
    assert view_kind_from_function("FileFunction,SolderPaste,Top", "unknown") == "paste"
    info = run_job(action="gbrjob-apply", input=str(job), out=str(tmp_path / "roles.json"))
    assert info["layers"] == 4


def test_ipc2581_pads_job(tmp_path: Path):
    g = parse_ipc2581_pads_text(IPC_PADS)
    assert len(g.flashes) == 2
    assert abs(g.flashes[0].x - 1.25) < 1e-9
    assert abs(g.flashes[0].y - 2.5) < 1e-9
    assert abs(g.flashes[0].width - 0.8) < 1e-9
    xml = tmp_path / "pads.xml"
    xml.write_text(IPC_PADS, encoding="utf-8")
    info = run_job(action="ipc2581-pads", input=str(xml), out=str(tmp_path / "ipc.plc"))
    assert info["count"] >= 1
    rows = load_plc_ex(info["out"])
    assert len(rows) >= 1


def test_inventory_avl_and_machine_csv(tmp_path: Path):
    plc = dump_plc(
        [
            _p("R1", 1.25, 2.5, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
            _p("R2", 3, 4, part="10k", mat="R0603", extra={"feeder": "8mm-1"}),
        ],
        tmp_path / "kit.plc",
    )
    inv = tmp_path / "stock.csv"
    inv.write_text(
        "\u7269\u6599\u7f16\u7801,\u6570\u91cf,\u6761\u7801,\u4ed3\u5e93,\u4f9b\u6599\u5668,\u66ff\u4ee3\n"
        "RES-ALT,10,BC-R,WH1,8mm-1,R0603\n",
        encoding="utf-8-sig",
    )
    stamped = run_job(
        action="stock-import",
        plc=str(plc),
        input=str(inv),
        out=str(tmp_path / "stamped.plc"),
    )
    assert stamped["matched"] == 2
    rows = {p.refdes: p for p in load_plc_ex(stamped["out"])}
    assert rows["R1"].extra.get("barcode") == "BC-R"
    assert rows["R1"].extra.get("subst") == "R0603"
    chk = run_job(
        action="kitting-check",
        plc=str(stamped["out"]),
        input=str(inv),
        out=str(tmp_path / "chk.plc"),
    )
    assert chk["ok"] is True
    shorts = [s for s in chk["shortages"] if s["material"] == "R0603"]
    assert not shorts

    src = [_p("R1", 1.25, 2.5, rot=90, part="10k", extra={"skip": "1"}), _p("C1", 8, 4, part="100n")]
    myc = write_mycronic_csv(src, tmp_path / "myc.csv")
    text = myc.read_text(encoding="utf-8")
    assert "#MYCRONIC" in text
    assert "Ref,X,Y,A,Pnr,Skip" in text
    myc_job = run_job(action="mycronic-export", plc=str(dump_plc(src, tmp_path / "m.plc")), out=str(tmp_path / "m2.csv"))
    got = Path(myc_job["out"]).read_text(encoding="utf-8")
    assert "R1" in got and "C1" in got
    back = run_job(action="pnp-import", input=str(myc), out=str(tmp_path / "myc.plc"))
    by = {p.refdes: p for p in load_plc_ex(back["out"])}
    assert abs(by["R1"].x - 1.25) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["R1"].part == "10k"
    assert by["R1"].extra.get("skip") == "1"
    sam = write_samsung_csv(src, tmp_path / "sam.csv")
    assert "#SAMSUNG-SM" in sam.read_text(encoding="utf-8")
    sam_job = run_job(action="samsung-export", plc=str(dump_plc(src, tmp_path / "s.plc")), out=str(tmp_path / "s2.csv"))
    assert "C1" in Path(sam_job["out"]).read_text(encoding="utf-8")
