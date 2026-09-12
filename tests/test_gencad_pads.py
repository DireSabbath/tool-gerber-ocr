from pathlib import Path

from gerber_ocr.cad_cam import parse_gencad_pads_text
from gerber_ocr.job_cli import run_job

GENCAD = """$HEADER
GENCAD 1.4
UNITS MM
$ENDHEADER
$PADSTACKS
smd
0 0 RECTANGLE 0.5 0.6
$ENDPADSTACKS
$SHAPES
R0402
PIN 1 0 -0.5 0 0 smd
PIN 2 0 0.5 0 0 smd
$ENDSHAPES
$COMPONENTS
R1
PACK R0402
PLACE 10 20
ROTATION 90
LAYER TOP
$
$ENDCOMPONENTS
"""


def test_gencad_pads_rotated(tmp_path: Path):
    g = parse_gencad_pads_text(GENCAD, path="board.cad")
    assert len(g.flashes) == 2
    xs = sorted(f.x for f in g.flashes)
    ys = sorted(f.y for f in g.flashes)
    assert abs(xs[0] - 10) < 1e-6
    assert abs(xs[1] - 10) < 1e-6
    assert abs(ys[0] - 19.5) < 1e-6
    assert abs(ys[1] - 20.5) < 1e-6
    src = tmp_path / "board.cad"
    src.write_text(GENCAD, encoding="ascii")
    job = run_job(action="gencad-pads", input=str(src), out=str(tmp_path / "g.plc"))
    assert job.get("flashes") == 2
