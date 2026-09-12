from pathlib import Path

from gerber_ocr.cad_cam import parse_boardstation_text, parse_ipc2581_pads_text, parse_ipc2581_text
from gerber_ocr.excellon import parse_excellon_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import (
    apply_polarity,
    assign_slots,
    dump_plc,
    load_plc_ex,
    write_charmhigh_csv,
    write_mirae_csv,
)
from gerber_ocr.match import Placement
from gerber_ocr.odb import gerber_from_odb_features_text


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


def test_assign_slots_and_polarity(tmp_path: Path):
    rows = [
        _p("R1", 1, 2, part="10k", mat="303", extra={"feeder": "8mm"}),
        _p("R2", 3, 4, part="10k", mat="303", extra={"feeder": "8mm"}),
        _p("C1", 5, 6, part="100nF", mat="401", extra={"feeder": "8mm"}),
        _p("FID1", 0, 0, extra={"fid": "1"}),
    ]
    n = assign_slots(rows)
    assert n == 3
    assert rows[0].extra["slot"] == rows[1].extra["slot"] == "1"
    assert rows[2].extra["slot"] == "2"
    assert "slot" not in (rows[3].extra or {})
    n2 = apply_polarity(rows[:1])
    assert n2 == 1
    assert rows[0].extra.get("polarity") == "Left"
    assert abs(float(rows[0].extra["polar_x"]) + 0.5) < 1e-6
    plc = dump_plc(rows, tmp_path / "in.plc")
    info = run_job(action="assign-slot", plc=str(plc), out=str(tmp_path / "s.plc"))
    assert info["assigned"] == 0
    fresh = dump_plc([_p("U1", 0, 0, w=2.0, h=1.0)], tmp_path / "u.plc")
    pol = run_job(
        action="apply-polarity",
        plc=str(fresh),
        out=str(tmp_path / "p.plc"),
        line="Right",
    )
    assert pol["assigned"] == 1
    back = load_plc_ex(tmp_path / "p.plc")
    assert abs(float(back[0].extra["polar_x"]) - 1.0) < 1e-6
    right = [_p("U2", 0, 0, w=2.0, h=1.0)]
    assert apply_polarity(right, where="Right") == 1
    assert abs(float(right[0].extra["polar_x"]) - 1.0) < 1e-6


def test_boardstation_charmhigh_mirae(tmp_path: Path):
    bs = parse_boardstation_text(".COMPONENTS\nR1 1000 2000 90 TOP 0603\n")
    assert bs[0].refdes == "R1"
    assert abs(bs[0].x - 25.4) < 1e-6
    assert abs(bs[0].rotation - 90) < 1e-9
    blk = parse_boardstation_text("COMPONENT U1\nX 10mm\nY 20mm\nROT 0\nSIDE TOP\nPACKAGE SOIC8\nEND\n")
    assert blk[0].refdes == "U1"
    assert abs(blk[0].x - 10) < 1e-6
    src = [_p("R1", 1, 2, part="0603", extra={"side": "T", "footprint": "0603"})]
    assert write_charmhigh_csv(src, tmp_path / "c.csv").read_text(encoding="utf-8").startswith("#CHARMHIGH")
    assert write_mirae_csv(src, tmp_path / "m.csv").read_text(encoding="utf-8").startswith("#MIRAE")
    bfile = tmp_path / "b.asc"
    bfile.write_text(".COMPONENTS\nC1 500 600 0 BOTTOM 0402\n", encoding="utf-8")
    info = run_job(action="boardstation-import", input=str(bfile), out=str(tmp_path / "b.plc"))
    assert info["added"] == 1
    plc = dump_plc(src, tmp_path / "e.plc")
    ch = run_job(action="charmhigh-export", plc=str(plc), out=str(tmp_path / "ch.csv"))
    mi = run_job(action="mirae-export", plc=str(plc), out=str(tmp_path / "mi.csv"))
    assert Path(ch["out"]).read_text(encoding="utf-8").startswith("#CHARMHIGH")
    assert Path(mi["out"]).read_text(encoding="utf-8").startswith("#MIRAE")


def test_odb_barcode_ipc_pin_excellon_slot():
    g = gerber_from_odb_features_text("$0 r0.4\nB 1.0 2.0 0 P\n", path="top/features")
    assert any(getattr(f, "function", "") == "Barcode" for f in g.flashes)
    xml = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <Component refDes="R1" packageRef="0603">
      <Xform x="10" y="20"/>
      <Pin number="1"><Location x="9.5" y="20"/></Pin>
    </Component>
    <Butterfly x="3" y="4" width="0.6" height="0.3"/>
  </CadData>
</IPC-2581>
"""
    rows = parse_ipc2581_text(xml)
    assert abs(float(rows[0].extra["polar_x"]) + 0.5) < 1e-6
    pads = parse_ipc2581_pads_text(xml)
    assert any(getattr(f, "function", "") == "Butterfly" for f in pads.flashes)
    drill = parse_excellon_text(
        "M48\nMETRIC,TZ\nT01C0.800\n%\nT01\nX1.0Y2.0G85X3.0Y2.0\nM30\n",
        path="slot.drl",
    )
    assert len(drill.flashes) == 2
    assert len(drill.draws) == 1
    assert abs(drill.draws[0].x1 - 3.0) < 1e-6
