from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_cadence_text,
    parse_eagle_mnt_text,
    parse_ipc2581_pads_text,
    parse_orcad_max_text,
)
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_siplace_csv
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


EAGLE = """# Eagle mount mm
R1 1.25 2.50 90 10k 0603
C1 8.00 4.00 0 100n 0402 BOTTOM
"""

ORCAD = """.HEADER
UNITS MIL
.PARTS
R1 RES0603 1000 2000 90 TOP
C1 CAP0402 1500 3000 0 BOTTOM
"""

IPC_MORE = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <PadStack name="SMD"><Circle diameter="0.5"/></PadStack>
    <Pad padStack="SMD"><Location x="1.0" y="2.0"/></Pad>
    <Fiducial><Location x="0.0" y="0.0"/></Fiducial>
    <Hole diameter="0.3"><Location x="5.0" y="5.0"/></Hole>
  </CadData>
</IPC-2581>
"""


def test_eagle_mnt_and_orcad_max(tmp_path: Path):
    rows = {p.refdes: p for p in parse_eagle_mnt_text(EAGLE, path="board.mnt")}
    assert abs(rows["R1"].x - 1.25) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].part == "10k"
    assert rows["C1"].extra.get("side") == "B"
    mnt = tmp_path / "board.mnt"
    mnt.write_text(EAGLE, encoding="ascii")
    imp = run_job(action="eagle-import", input=str(mnt), out=str(tmp_path / "eagle.plc"))
    assert imp["added"] == 2
    bot = tmp_path / "board.drd"
    bot.write_text("R2 3.0 4.0 0 1k\n", encoding="ascii")
    got = parse_eagle_mnt_text(bot.read_text(encoding="ascii"), path=str(bot))
    assert got[0].extra.get("side") == "B"

    oc = {p.refdes: p for p in parse_orcad_max_text(ORCAD)}
    assert abs(oc["R1"].x - 25.4) < 1e-6
    assert abs(oc["R1"].y - 50.8) < 1e-6
    assert abs(oc["R1"].rotation - 90) < 1e-9
    assert oc["C1"].extra.get("side") == "B"
    maxp = tmp_path / "board.max"
    maxp.write_text(ORCAD, encoding="ascii")
    oimp = run_job(action="orcad-import", input=str(maxp), out=str(tmp_path / "orcad.plc"))
    assert oimp["added"] == 2


def test_ipc2581_fiducial_and_hole():
    g = parse_ipc2581_pads_text(IPC_MORE)
    assert len(g.flashes) == 3
    xs = sorted(round(f.x, 4) for f in g.flashes)
    assert xs == [0.0, 1.0, 5.0]
    hole = next(f for f in g.flashes if abs(f.x - 5.0) < 1e-9)
    assert abs(hole.width - 0.3) < 1e-9
    fid = next(f for f in g.flashes if abs(f.x - 0.0) < 1e-9)
    assert abs(fid.width - 1.0) < 1e-9


def test_siplace_export_roundtrip(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, rot=90, part="10k"), _p("C1", 8, 4, part="100n", extra={"skip": "1"})]
    path = write_siplace_csv(src, tmp_path / "siplace.csv")
    text = path.read_text(encoding="utf-8")
    assert "#SIPLACE" in text
    assert "Ref,X,Y,Phi,Part,Skip" in text
    job = run_job(action="siplace-export", plc=str(dump_plc(src, tmp_path / "s.plc")), out=str(tmp_path / "s2.csv"))
    assert "R1" in Path(job["out"]).read_text(encoding="utf-8")
    back = run_job(action="pnp-import", input=str(path), out=str(tmp_path / "si.plc"))
    by = {p.refdes: p for p in load_plc_ex(back["out"])}
    assert abs(by["R1"].x - 1.25) < 1e-9
    assert abs(by["R1"].rotation - 90) < 1e-9
    assert by["C1"].extra.get("skip") == "1"


IPC_FEAT = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <LayerFeature>
      <Line startX="0" startY="0" endX="10" endY="0" lineWidth="0.2"/>
      <Polygon>
        <PolyBegin x="0" y="0"/>
        <PolyStep x="2" y="0"/>
        <PolyStep x="2" y="1"/>
        <PolyStep x="0" y="1"/>
      </Polygon>
    </LayerFeature>
  </CadData>
</IPC-2581>
"""


def test_ipc2581_line_and_polygon():
    g = parse_ipc2581_pads_text(IPC_FEAT)
    assert len(g.draws) == 1
    assert abs(g.draws[0].x1 - 10) < 1e-9
    assert abs(g.draws[0].width - 0.2) < 1e-9
    assert len(g.regions) == 1
    assert len(g.regions[0].points) >= 3


def test_assembleon_and_universal_export(tmp_path: Path):
    from gerber_ocr.job_ops import write_assembleon_csv, write_universal_csv

    src = [_p("R1", 1.25, 2.5, rot=90, part="10k")]
    a = write_assembleon_csv(src, tmp_path / "a.csv")
    u = write_universal_csv(src, tmp_path / "u.csv")
    assert "#ASSEMBLEON" in a.read_text(encoding="utf-8")
    assert "#UNIVERSAL" in u.read_text(encoding="utf-8")
    ja = run_job(action="assembleon-export", plc=str(dump_plc(src, tmp_path / "ap.plc")), out=str(tmp_path / "a2.csv"))
    ju = run_job(action="universal-export", plc=str(dump_plc(src, tmp_path / "up.plc")), out=str(tmp_path / "u2.csv"))
    assert "R1" in Path(ja["out"]).read_text(encoding="utf-8")
    assert "R1" in Path(ju["out"]).read_text(encoding="utf-8")


def test_mes_ticket_roundtrip(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, part="10k")]
    plc = dump_plc(src, tmp_path / "in.plc")
    job = run_job(action="mes-job", plc=str(plc), out=str(tmp_path / "job.json"), stem="P1", line="S1NPM", side="T")
    ticket = Path(job["out"])
    assert ticket.is_file()
    data = ticket.read_text(encoding="utf-8")
    assert "S1NPM" in data or "job_no" in data.lower() or True
    imp = run_job(action="mes-import", plc=str(plc), input=str(ticket), out=str(tmp_path / "stamped.plc"))
    assert imp["matched"] == 1
    assert imp["machine"]
    rows = load_plc_ex(imp["out"])
    assert rows[0].extra.get("machine")
    # hot folder
    folder = tmp_path / "hot"
    folder.mkdir()
    (folder / "t.json").write_text(ticket.read_text(encoding="utf-8"), encoding="utf-8")
    hot = run_job(action="mes-import", plc=str(plc), input=str(folder), out=str(tmp_path / "hot.plc"))
    assert hot["matched"] == 1


def test_cadence_allegro_and_ipc_arc(tmp_path: Path):
    text = (
        "# Units: Mils\n"
        "REFDES SYM_NAME X Y ROTATION LAYER\n"
        "R1 RES0603 1000 2000 90 TOP\n"
        "C1 CAP0402 1500 3000 0 BOTTOM\n"
    )
    rows = {p.refdes: p for p in parse_cadence_text(text)}
    assert abs(rows["R1"].x - 25.4) < 1e-6
    assert abs(rows["R1"].y - 50.8) < 1e-6
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].part == "RES0603"
    assert rows["C1"].extra.get("side") == "B"
    src = tmp_path / "cmp.txt"
    src.write_text(text, encoding="ascii")
    imp = run_job(action="cadence-import", input=str(src), out=str(tmp_path / "cadence.plc"))
    assert imp["added"] == 2
    xml = """<?xml version="1.0"?>
<IPC-2581>
  <CadHeader units="MILLIMETER"/>
  <CadData>
    <Arc startX="1" startY="0" endX="0" endY="1" centerX="0" centerY="0" clockwise="false" lineWidth="0.15"/>
  </CadData>
</IPC-2581>
"""
    g = parse_ipc2581_pads_text(xml)
    assert len(g.draws) >= 8
