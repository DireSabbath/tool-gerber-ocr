from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_diptrace_pads_text,
    parse_diptrace_pnp_text,
    parse_diptrace_xml_text,
    parse_eagle_pads_text,
)
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, write_tm220_csv
from gerber_ocr.match import Placement

EAGLE = """<?xml version="1.0"?>
<!DOCTYPE eagle SYSTEM "eagle.dtd">
<eagle version="9.6.2">
  <drawing>
    <board>
      <libraries>
        <library name="rcl">
          <packages>
            <package name="R0603">
              <smd name="1" x="-0.85" y="0" dx="0.8" dy="0.9"/>
              <smd name="2" x="0.85" y="0" dx="0.8" dy="0.9"/>
            </package>
            <package name="C0402">
              <smd name="1" x="-0.5" y="0" dx="0.6" dy="0.5"/>
              <smd name="2" x="0.5" y="0" dx="0.6" dy="0.5"/>
            </package>
          </packages>
        </library>
      </libraries>
      <elements>
        <element name="R1" library="rcl" package="R0603" value="10k" x="10" y="20" rot="R90"/>
        <element name="C1" library="rcl" package="C0402" value="100n" x="15" y="25" rot="MR0"/>
      </elements>
    </board>
  </drawing>
</eagle>
"""

DIP_XML = """<?xml version="1.0" encoding="UTF-8"?>
<DipTrace>
  <Board>
    <Units>mm</Units>
    <Components>
      <Item RefDes="R1" X="10" Y="20" Angle="90" Side="Top" Pattern="R0402" Value="10k">
        <Pads>
          <Item Name="1" X="-0.5" Y="0" Width="0.5" Height="0.6" Shape="Rectangle"/>
          <Item Name="2" X="0.5" Y="0" Width="0.5" Height="0.6" Shape="Rectangle"/>
        </Pads>
      </Item>
      <Item RefDes="C1" X="1" Y="2" Angle="0" Side="Bottom" Pattern="C0402" Value="100n"/>
    </Components>
  </Board>
</DipTrace>
"""


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        2,
        1.0,
        0.5,
        1,
        "g",
        part=kw.get("part", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_eagle_pads_rotated_and_mirrored(tmp_path: Path):
    g = parse_eagle_pads_text(EAGLE, path="board.brd")
    assert len(g.flashes) == 4
    r1 = [f for f in g.flashes if abs(f.x - 10) < 1e-6]
    assert len(r1) == 2
    ys = sorted(f.y for f in r1)
    assert abs(ys[0] - 19.15) < 1e-6
    assert abs(ys[1] - 20.85) < 1e-6
    c1 = [f for f in g.flashes if abs(f.y - 25) < 1e-6]
    assert len(c1) == 2
    xs = sorted(f.x for f in c1)
    assert abs(xs[0] - 14.5) < 1e-6
    assert abs(xs[1] - 15.5) < 1e-6
    src = tmp_path / "board.brd"
    src.write_text(EAGLE, encoding="utf-8")
    job = run_job(action="eagle-pads", input=str(src), out=str(tmp_path / "e.plc"))
    assert job.get("flashes") == 4


def test_diptrace_xml_pnp_and_pads(tmp_path: Path):
    rows = {p.refdes: p for p in parse_diptrace_xml_text(DIP_XML)}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["C1"].extra.get("side") == "B"
    via = parse_diptrace_pnp_text(DIP_XML)
    assert {p.refdes for p in via} == {"R1", "C1"}
    csv_rows = parse_diptrace_pnp_text(
        "RefDes,Name,X (mm),Y (mm),Side,Rotate,Value\nR9,RES0402,1.25,2.5,Top,90,10k\n"
    )
    assert csv_rows[0].refdes == "R9"
    g = parse_diptrace_pads_text(DIP_XML, path="board.xml")
    assert len(g.flashes) == 2
    xs = sorted(f.x for f in g.flashes)
    ys = sorted(f.y for f in g.flashes)
    assert abs(xs[0] - 10) < 1e-6
    assert abs(xs[1] - 10) < 1e-6
    assert abs(ys[0] - 19.5) < 1e-6
    assert abs(ys[1] - 20.5) < 1e-6
    src = tmp_path / "board.xml"
    src.write_text(DIP_XML, encoding="utf-8")
    imp = run_job(action="diptrace-import", input=str(src), out=str(tmp_path / "d.plc"))
    assert imp.get("added") == 2
    job = run_job(action="diptrace-pads", input=str(src), out=str(tmp_path / "p.plc"))
    assert job.get("flashes") == 2


def test_tm220_export(tmp_path: Path):
    parts = [_p("R1", 10, 20, rot=90, part="10k", extra={"side": "B"})]
    plc = tmp_path / "a.plc"
    dump_plc(parts, plc)
    text = write_tm220_csv(parts, tmp_path / "t.csv").read_text(encoding="utf-8")
    assert text.startswith("#TM220")
    assert "Bottom" in text
    job = run_job(action="tm220-export", plc=str(plc), out=str(tmp_path / "t2.csv"))
    assert Path(job["out"]).is_file()
