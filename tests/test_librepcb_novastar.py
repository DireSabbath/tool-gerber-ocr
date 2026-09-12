from pathlib import Path

from gerber_ocr.cad_cam import parse_librepcb_pnp_text, parse_mentor_neu_text
from gerber_ocr.excellon import parse_excellon_text
from gerber_ocr.gerber import parse_gerber_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, write_liteplacer_csv, write_novastar_csv
from gerber_ocr.match import Placement

LP = """# LibrePCB Pick & Place
# Unit: millimeters
Designator,Value,Package,Position X,Position Y,Rotation,Side
R1,10k,R0603,10.000,20.000,90.000,Top
C1,100n,C0402,15.000,25.000,0.000,Bottom
"""

NEU = """V 2.0
UNITS MM
$COMP
R1 R0603 10.0 20.0 90 TOP
C1 C0402 15.0 25.0 0 BOTTOM
$ENDCOMP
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


def test_librepcb_and_mentor_neu(tmp_path: Path):
    rows = {p.refdes: p for p in parse_librepcb_pnp_text(LP)}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].part == "10k"
    assert rows["C1"].extra.get("side") == "B"
    lp = tmp_path / "pnp.csv"
    lp.write_text(LP, encoding="utf-8")
    imp = run_job(action="librepcb-import", input=str(lp), out=str(tmp_path / "l.plc"))
    assert imp["added"] == 2
    neu = {p.refdes: p for p in parse_mentor_neu_text(NEU)}
    assert abs(neu["R1"].x - 10) < 1e-9
    assert abs(neu["R1"].rotation - 90) < 1e-9
    assert neu["R1"].extra.get("footprint") == "R0603"
    assert neu["C1"].extra.get("side") == "B"
    nf = tmp_path / "job.neu"
    nf.write_text(NEU, encoding="utf-8")
    nimp = run_job(action="mentor-import", input=str(nf), out=str(tmp_path / "n.plc"))
    assert nimp["added"] == 2


def test_novastar_liteplacer_g04_excellon_arc(tmp_path: Path):
    src = [_p("R1", 1.25, 2.5, rot=90, part="10k", extra={"side": "T"})]
    assert write_novastar_csv(src, tmp_path / "n.csv").read_text(encoding="utf-8").startswith("#NOVASTAR")
    assert write_liteplacer_csv(src, tmp_path / "l.csv").read_text(encoding="utf-8").startswith("#LitePlacer")
    plc = dump_plc(src, tmp_path / "p.plc")
    nv = run_job(action="novastar-export", plc=str(plc), out=str(tmp_path / "n2.csv"))
    li = run_job(action="liteplacer-export", plc=str(plc), out=str(tmp_path / "l2.csv"))
    assert "R1" in Path(nv["out"]).read_text(encoding="utf-8")
    assert "R1" in Path(li["out"]).read_text(encoding="utf-8")
    g = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10R,0.5X0.4*%"
        "D10*"
        "G04 TO.C,R12*"
        "G04 TO.N,0603*"
        "G04 TO.P,R12,1*"
        "X0Y0D03*%"
    )
    assert g.flashes[0].refdes == "R12"
    assert g.flashes[0].part == "0603"
    assert g.flashes[0].pin == "1"
    drill = parse_excellon_text(
        "M48\nMETRIC,TZ\nT01C0.800\n%\nT01\nG00X1.0Y0.0\nG02X0.0Y1.0I-1.0J0.0\nM30\n",
        path="arc.ncd",
    )
    assert len(drill.draws) >= 8
    assert abs(drill.draws[0].x0 - 1.0) < 1e-6
    assert abs(drill.draws[-1].x1) < 1e-6
    assert abs(drill.draws[-1].y1 - 1.0) < 1e-6
