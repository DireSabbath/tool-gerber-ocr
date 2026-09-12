from pathlib import Path

from gerber_ocr.cad_cam import (
    parse_geda_pads_text,
    parse_pads_ascii_pads_text,
    parse_specctra_pads_text,
)
from gerber_ocr.job_cli import run_job

PADS = """!PADS-POWERPCB-V9.0-MM!
*PARTDECAL*
R0603
PAD 1 -0.85 0 0.8 0.9
PAD 2 0.85 0 0.8 0.9
*PART*
R1 R0603 10 20 90 TOP
*END*
"""

DSN = """(pcb board
  (resolution mm 1)
  (library
    (padstack smd (shape (rect 0 -0.25 -0.3 0.25 0.3)))
    (image R0402
      (pin smd 1 -0.5 0)
      (pin smd 2 0.5 0)
    )
  )
  (placement
    (component R0402
      (place R1 10 20 front 90)
    )
  )
)
"""

GEDA = """Element["" "R0603" "R1" "10k" 10 20 0 0 0 100 ""]
(
	Pad[-0.85 0 -0.85 0 0.8 0.2 0.9 "1" "1" "square"]
	Pad[0.85 0 0.85 0 0.8 0.2 0.9 "2" "2" "square"]
)
"""


def test_pads_ascii_pads_rotated(tmp_path: Path):
    g = parse_pads_ascii_pads_text(PADS, path="board.asc")
    assert len(g.flashes) == 2
    r1 = [f for f in g.flashes if abs(f.x - 10) < 1e-6]
    assert len(r1) == 2
    ys = sorted(f.y for f in r1)
    assert abs(ys[0] - 19.15) < 1e-6
    assert abs(ys[1] - 20.85) < 1e-6
    src = tmp_path / "board.asc"
    src.write_text(PADS, encoding="ascii")
    job = run_job(action="pads-pads", input=str(src), out=str(tmp_path / "p.plc"))
    assert job.get("flashes") == 2


def test_specctra_pads_rotated(tmp_path: Path):
    g = parse_specctra_pads_text(DSN, path="board.dsn")
    assert len(g.flashes) == 2
    xs = sorted(f.x for f in g.flashes)
    ys = sorted(f.y for f in g.flashes)
    assert abs(xs[0] - 10) < 1e-6
    assert abs(xs[1] - 10) < 1e-6
    assert abs(ys[0] - 19.5) < 1e-6
    assert abs(ys[1] - 20.5) < 1e-6
    src = tmp_path / "board.dsn"
    src.write_text(DSN, encoding="ascii")
    job = run_job(action="dsn-pads", input=str(src), out=str(tmp_path / "d.plc"))
    assert job.get("flashes") == 2


def test_geda_pads_and_job(tmp_path: Path):
    g = parse_geda_pads_text(GEDA, path="board.pcb")
    assert len(g.flashes) == 2
    xs = sorted(f.x for f in g.flashes)
    assert abs(xs[0] - 9.15) < 1e-6
    assert abs(xs[1] - 10.85) < 1e-6
    assert all(abs(f.y - 20) < 1e-6 for f in g.flashes)
    src = tmp_path / "board.pcb"
    src.write_text(GEDA, encoding="ascii")
    job = run_job(action="geda-pads", input=str(src), out=str(tmp_path / "g.plc"))
    assert job.get("flashes") == 2
