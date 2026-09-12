from pathlib import Path

from gerber_ocr.cad_cam import parse_idf_outline_text
from gerber_ocr.gerber import parse_gerber_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import write_aperture_csv

IDF = """
.HEADER
BOARD1
MM
2020 1 1 0 0 0
.BOARD_OUTLINE MM
1.6
0.0 0.0 0
100.0 0.0 0
100.0 80.0 0
0.0 80.0 0
0.0 0.0 0
.END_BOARD_OUTLINE
"""


def test_idf_outline_rectangle(tmp_path: Path):
    g = parse_idf_outline_text(IDF, path="board.emn")
    assert len(g.draws) == 4
    xs = [d.x0 for d in g.draws] + [d.x1 for d in g.draws]
    ys = [d.y0 for d in g.draws] + [d.y1 for d in g.draws]
    assert abs(min(xs)) < 1e-9
    assert abs(max(xs) - 100) < 1e-9
    assert abs(max(ys) - 80) < 1e-9
    src = tmp_path / "board.emn"
    src.write_text(IDF, encoding="ascii")
    job = run_job(action="idf-outline", input=str(src), out=str(tmp_path / "o.plc"))
    assert job.get("draws") == 4


def test_aperture_list_from_gerber(tmp_path: Path):
    g = parse_gerber_text("%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*X1000000Y0D03*%")
    src = tmp_path / "a.gbr"
    src.write_text("%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*X1000000Y0D03*%", encoding="ascii")
    text = write_aperture_csv([g], tmp_path / "a.csv").read_text(encoding="utf-8")
    assert text.startswith("#DCODE")
    assert "10,C,0.2000,0.2000,2" in text
    job = run_job(action="aperture-list", input=str(src), out=str(tmp_path / "a2.csv"))
    assert Path(job["out"]).is_file()
    assert "10,C" in Path(job["out"]).read_text(encoding="utf-8")
