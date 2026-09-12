from pathlib import Path

from gerber_ocr.cad_cam import parse_easyeda_pads_text, parse_kicad_pads_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, write_honde_csv
from gerber_ocr.match import Placement

EASY = """{
  "unit": "mm",
  "shape": [
    "PAD~0~10~20~1.6~0.8",
    "TRACK~0.2~1~~0 0 100 0",
    "HOLE~5~5~0.8"
  ]
}
"""

KICAD = """(kicad_pcb (version 20211014)
  (footprint "R_0402" (layer "F.Cu")
    (at 10 20 90)
    (property "Reference" "R1")
    (pad "1" smd rect (at -0.5 0) (size 0.5 0.6) (layers "F.Cu" "F.Paste"))
    (pad "2" smd rect (at 0.5 0) (size 0.5 0.6) (layers "F.Cu" "F.Paste"))
  )
)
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


def test_easyeda_pads_and_tracks(tmp_path: Path):
    g = parse_easyeda_pads_text(EASY, path="board.json")
    assert len(g.flashes) >= 2
    pad = g.flashes[0]
    assert abs(pad.x - 10) < 1e-9
    assert abs(pad.y - 20) < 1e-9
    assert abs(pad.width - 1.6) < 1e-9
    assert g.draws
    assert abs(g.draws[0].x1 - 100) < 1e-9
    src = tmp_path / "board.json"
    src.write_text(EASY, encoding="utf-8")
    job = run_job(action="easyeda-pads", input=str(src), out=str(tmp_path / "e.plc"))
    assert job.get("flashes", 0) >= 2
    assert job.get("draws", 0) >= 1


def test_kicad_pads_rotated(tmp_path: Path):
    g = parse_kicad_pads_text(KICAD, path="board.kicad_pcb")
    assert len(g.flashes) == 2
    xs = sorted(f.x for f in g.flashes)
    ys = sorted(f.y for f in g.flashes)
    assert abs(xs[0] - 10) < 1e-6
    assert abs(xs[1] - 10) < 1e-6
    assert abs(ys[0] - 19.5) < 1e-6
    assert abs(ys[1] - 20.5) < 1e-6
    src = tmp_path / "board.kicad_pcb"
    src.write_text(KICAD, encoding="utf-8")
    job = run_job(action="kicad-pads", input=str(src), out=str(tmp_path / "k.plc"))
    assert job.get("flashes") == 2


def test_honde_export(tmp_path: Path):
    parts = [_p("LED1", 10, 20, part="2835", extra={"side": "T"})]
    plc = tmp_path / "a.plc"
    dump_plc(parts, plc)
    text = write_honde_csv(parts, tmp_path / "h.csv").read_text(encoding="utf-8")
    assert text.startswith("#HONDE")
    job = run_job(action="honde-export", plc=str(plc), out=str(tmp_path / "h2.csv"))
    assert Path(job["out"]).is_file()
