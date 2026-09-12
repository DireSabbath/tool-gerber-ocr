from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_easyeda,
    parse_easyeda_json_text,
    parse_idx_text,
)
from gerber_ocr.gerber import parse_gerber
from gerber_ocr.hpgl import looks_like_hpgl, parse_hpgl_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, write_manncorp_csv
from gerber_ocr.match import Placement

LIB = """{
  "head": {"docType": "3"},
  "shape": [
    "LIB~1000~2000~90~#880000`PACKAGE~R0603~R1~0~0~0.254",
    "LIB~1500~2500~0~#880000`package`C1`C0402"
  ]
}
"""

IDX = """<?xml version="1.0"?>
<IDX>
  <Component name="R1" package="R0603">
    <Location x="10" y="20" rotation="90" side="TOP"/>
  </Component>
  <Component name="C1" package="C0402">
    <Location x="15" y="25" rotation="0" side="BOTTOM"/>
  </Component>
</IDX>
"""

HPGL = "IN;SP1;PU0,0;PD400,0;PD400,400;PU;\n"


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


def test_easyeda_json_lib_and_job(tmp_path: Path):
    rows = {p.refdes: p for p in parse_easyeda_json_text(LIB)}
    assert abs(rows["R1"].x - 254.0) < 1e-9
    assert abs(rows["R1"].y - 508.0) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["R1"].extra.get("footprint") == "R0603"
    assert abs(rows["C1"].x - 381.0) < 1e-9
    src = tmp_path / "board.json"
    src.write_text(LIB, encoding="utf-8")
    job = run_job(action="easyeda-import", input=str(src), out=str(tmp_path / "e.plc"))
    assert job.get("added") == 2
    mm = '{"unit":"mm","shape":["LIB~10~20~0~#000`PACKAGE~R0603~R2"]}'
    mm_rows = parse_easyeda_json_text(mm)
    assert abs(mm_rows[0].x - 10) < 1e-9
    walk = parse_easyeda_json_text('{"parts":[{"refdes":"U1","x":5,"y":6,"rotation":45}]}')
    assert walk[0].refdes == "U1"
    assert abs(walk[0].x - 5 * 0.254) < 1e-9
    csv = tmp_path / "pnp.csv"
    csv.write_text(
        "Designator,Mid X,Mid Y,Rotation,Layer,Footprint\nR9,1.0,2.0,0,Top,R0603\n",
        encoding="utf-8",
    )
    pnp = {p.refdes: p for p in parse_easyeda(csv)}
    assert abs(pnp["R9"].x - 1.0) < 1e-9


def test_idx_component_location_and_job(tmp_path: Path):
    rows = {p.refdes: p for p in parse_idx_text(IDX)}
    assert abs(rows["R1"].x - 10) < 1e-9
    assert abs(rows["R1"].rotation - 90) < 1e-9
    assert rows["C1"].extra.get("side") == "B"
    src = tmp_path / "board.idx"
    src.write_text(IDX, encoding="utf-8")
    job = run_job(action="idx-import", input=str(src), out=str(tmp_path / "i.plc"))
    assert job.get("added") == 2


def test_hpgl_pen_draws(tmp_path: Path):
    assert looks_like_hpgl(HPGL, "board.plt")
    g = parse_hpgl_text(HPGL, path="board.plt")
    assert len(g.draws) >= 2
    assert abs(g.draws[0].x0) < 1e-9
    assert abs(g.draws[0].x1 - 10.0) < 1e-9
    plt = tmp_path / "edge.plt"
    plt.write_text(HPGL, encoding="ascii")
    g2 = parse_gerber(plt)
    assert len(g2.draws) >= 2
    assert abs(g2.draws[0].y1) < 1e-9


def test_manncorp_export(tmp_path: Path):
    parts = [_p("R1", 1, 2, rot=90, part="10k", extra={"side": "T"})]
    plc = tmp_path / "a.plc"
    dump_plc(parts, plc)
    text = write_manncorp_csv(parts, tmp_path / "m.csv").read_text(encoding="utf-8")
    assert text.startswith("#MANNCORP")
    job = run_job(action="manncorp-export", plc=str(plc), out=str(tmp_path / "m2.csv"))
    assert Path(job["out"]).is_file()
