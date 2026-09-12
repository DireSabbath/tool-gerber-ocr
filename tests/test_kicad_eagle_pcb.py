from pathlib import Path

from gerber_ocr.cad_cam import (
    looks_like_eagle_brd,
    looks_like_kicad_pcb,
    parse_eagle_brd_text,
    parse_kicad_pcb_text,
)
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_lpkf_csv
from gerber_ocr.match import Placement
from gerber_ocr.odb import gerber_from_odb_features_text, looks_like_odb_features

KICAD_PCB = """(kicad_pcb (version 20211014)
  (footprint "R_0402" (layer "F.Cu")
    (at 10 20 90)
    (property "Reference" "R1" (id 0) (at 0 -1 0) (layer "F.SilkS"))
    (property "Value" "10k" (id 1) (at 0 1 0) (layer "F.Fab"))
    (pad "1" smd rect (at -0.5 0) (size 0.5 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "2" smd rect (at 0.5 0) (size 0.5 0.6) (layers "F.Cu" "F.Paste" "F.Mask"))
  )
  (module C_0603 (layer B.Cu)
    (at 15 25)
    (fp_text reference C1 (at 0 -1) (layer B.SilkS))
    (fp_text value 100n (at 0 1) (layer B.Fab))
    (pad "1" smd rect (at -0.8 0) (size 0.7 0.8) (layers B.Cu))
  )
  (footprint "skip_me" (layer "F.Cu")
    (at 0 0)
    (attr smd exclude_from_pos_files)
    (property "Reference" "D99")
    (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu"))
  )
)
"""

EAGLE_BRD = """<?xml version="1.0"?>
<!DOCTYPE eagle SYSTEM "eagle.dtd">
<eagle version="9.6.2">
  <drawing>
    <board>
      <elements>
        <element name="R1" library="rcl" package="R0603" value="10k" x="10" y="20" rot="R90"/>
        <element name="C1" library="rcl" package="C0402" value="100n" x="15" y="25" rot="MR0"/>
      </elements>
    </board>
  </drawing>
</eagle>
"""

ODB_PAD = """$0 r0.5
PAD 1.0 2.0 0 P 0
BARCODE 3.0 4.0 0 P
"""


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
        extra=dict(kw.get("extra") or {}),
    )


def test_kicad_pcb_footprint_and_polar(tmp_path: Path):
    assert looks_like_kicad_pcb(KICAD_PCB)
    rows = {p.refdes: p for p in parse_kicad_pcb_text(KICAD_PCB)}
    assert set(rows) == {"R1", "C1"}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].y - 20) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].part == "10k"
    assert rows["R1"].extra.get("side") == "T"
    assert abs(float(rows["R1"].extra["polar_x"])) < 1e-6
    assert abs(float(rows["R1"].extra["polar_y"]) + 0.5) < 1e-6
    assert rows["C1"].extra.get("side") == "B"
    assert abs(float(rows["C1"].extra["polar_x"]) + 0.8) < 1e-6
    pcb = tmp_path / "board.kicad_pcb"
    pcb.write_text(KICAD_PCB, encoding="utf-8")
    imp = run_job(action="kicad-import", input=str(pcb), out=str(tmp_path / "k.plc"))
    assert imp["added"] == 2
    back = {p.refdes: p for p in load_plc_ex(imp["out"])}
    assert abs(back["R1"].rotation - 90) < 1e-9
    assert back["C1"].extra.get("side") == "B"


def test_eagle_brd_doctype_and_mirror(tmp_path: Path):
    assert looks_like_eagle_brd(EAGLE_BRD)
    rows = {p.refdes: p for p in parse_eagle_brd_text(EAGLE_BRD)}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].part == "10k"
    assert rows["R1"].extra.get("footprint") == "R0603"
    assert rows["C1"].extra.get("side") == "B"
    assert abs(rows["C1"].rotation) < 1e-9
    brd = tmp_path / "board.brd"
    brd.write_text(EAGLE_BRD, encoding="utf-8")
    imp = run_job(action="eagle-import", input=str(brd), out=str(tmp_path / "e.plc"))
    assert imp["added"] == 2
    back = {p.refdes: p for p in load_plc_ex(imp["out"])}
    assert back["C1"].extra.get("side") == "B"


def test_lpkf_export_and_odb_pad_barcode(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, rot=90, part="10k", extra={"side": "T"})]
    path = write_lpkf_csv(src, tmp_path / "lpkf.csv")
    text = path.read_text(encoding="utf-8")
    assert text.startswith("#LPKF")
    assert "R1,1.2500,2.5000,90.000,T,10k" in text
    job = run_job(action="lpkf-export", plc=str(dump_plc(src, tmp_path / "p.plc")), out=str(tmp_path / "l2.csv"))
    assert Path(job["out"]).read_text(encoding="utf-8").startswith("#LPKF")
    assert looks_like_odb_features(ODB_PAD)
    g = gerber_from_odb_features_text(ODB_PAD, path="top/features")
    assert len(g.flashes) == 2
    assert abs(g.flashes[0].x - 1.0) < 1e-9
    assert abs(g.flashes[0].width - 0.5) < 1e-9
    bar = next(f for f in g.flashes if getattr(f, "function", "") == "Barcode")
    assert abs(bar.x - 3.0) < 1e-9
    assert abs(bar.y - 4.0) < 1e-9
