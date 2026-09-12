from pathlib import Path

from gerber_ocr.cad_cam import parse_idf_pads_text, parse_pcad_pads_text
from gerber_ocr.excellon import parse_excellon_text, write_excellon
from gerber_ocr.gerber import layer_from_placements, parse_gerber_text, write_rs274x
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc
from gerber_ocr.match import Placement

IDF = """.HEADER
BOARD1
MM
2020 1 1 0 0 0
.ELECTRICAL
R0603 2 0.0 SMD
-0.85 0 0 0.8 0.9 RECT
0.85 0 0 0.8 0.9 RECT
.END_ELECTRICAL
.PLACEMENT
R1 R0603 10.0 20.0 90.0 TOP
.END_PLACEMENT
"""

PCAD = """UNITS MM
*PATTERN*
R0603
PAD 1 -0.85 0 0.8 0.9
PAD 2 0.85 0 0.8 0.9
*PART*
R1
R0603
10 20 90
TOP
"""


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        kw.get("rot", 0),
        2,
        kw.get("w", 0.8),
        kw.get("h", 0.8),
        1,
        "g",
        pads=kw.get("pads") or [(x, y, 0.8, 0.8)],
        part=kw.get("part", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_idf_and_pcad_pads(tmp_path: Path):
    g = parse_idf_pads_text(IDF, path="board.emn")
    assert len(g.flashes) == 2
    r1 = [f for f in g.flashes if abs(f.x - 10) < 1e-6]
    assert len(r1) == 2
    ys = sorted(f.y for f in r1)
    assert abs(ys[0] - 19.15) < 1e-6
    assert abs(ys[1] - 20.85) < 1e-6
    src = tmp_path / "board.emn"
    src.write_text(IDF, encoding="ascii")
    job = run_job(action="idf-pads", input=str(src), out=str(tmp_path / "i.plc"))
    assert job.get("flashes") == 2

    pg = parse_pcad_pads_text(PCAD, path="board.pcb")
    assert len(pg.flashes) == 2
    ys = sorted(f.y for f in pg.flashes)
    assert abs(ys[0] - 19.15) < 1e-6
    assert abs(ys[1] - 20.85) < 1e-6
    pcb = tmp_path / "board.pcb"
    pcb.write_text(PCAD, encoding="ascii")
    job = run_job(action="pcad-pads", input=str(pcb), out=str(tmp_path / "p.plc"))
    assert job.get("flashes") == 2


def test_gerber_excellon_roundtrip(tmp_path: Path):
    parts = [_p("R1", 10, 20, pads=[(10, 20, 0.8, 0.8)])]
    g = layer_from_placements(parts, path="plc")
    gbr = write_rs274x(g, tmp_path / "pads.gbr")
    text = gbr.read_text(encoding="utf-8")
    assert "%FSLAX36Y36*%" in text
    assert "%MOMM*%" in text
    back = parse_gerber_text(text, path="pads.gbr")
    assert len(back.flashes) == 1
    assert abs(back.flashes[0].x - 10) < 1e-6
    assert abs(back.flashes[0].y - 20) < 1e-6
    plc = dump_plc(parts, tmp_path / "a.plc")
    job = run_job(action="gerber-export", plc=str(plc), out=str(tmp_path / "out.gbr"))
    assert Path(job["out"]).is_file()
    assert job.get("flashes") == 1

    drl = write_excellon(g, tmp_path / "pads.drl")
    drill = parse_excellon_text(drl.read_text(encoding="utf-8"), path="pads.drl")
    assert len(drill.flashes) == 1
    assert abs(drill.flashes[0].x - 10) < 1e-3
    job = run_job(action="excellon-export", plc=str(plc), out=str(tmp_path / "pads2.drl"))
    assert Path(job["out"]).is_file()
