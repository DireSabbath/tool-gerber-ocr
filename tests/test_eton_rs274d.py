from pathlib import Path

from gerber_ocr.gerber import parse_gerber
from gerber_ocr.hpgl import parse_hpgl_text
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, write_eton_csv, write_qihe_csv
from gerber_ocr.match import Placement
from gerber_ocr.rs274d import looks_like_rs274d, parse_rs274d_text

D274 = """G90*
G71*
D10*
X1000Y0D03*
X2000Y0D03*
M02*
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


def test_hpgl_circle_and_arc():
    g = parse_hpgl_text("IN;PU400,0;CI200;AA0,0,90;", path="pad.plt")
    assert len(g.draws) >= 16
    xs = [d.x0 for d in g.draws] + [d.x1 for d in g.draws]
    ys = [d.y0 for d in g.draws] + [d.y1 for d in g.draws]
    assert max(xs) - min(xs) > 5
    assert max(ys) - min(ys) > 5


def test_rs274d_metric_flashes(tmp_path: Path):
    assert looks_like_rs274d(D274, "old.gbr")
    g = parse_rs274d_text(D274, path="old.gbr")
    assert len(g.flashes) == 2
    assert abs(g.flashes[0].x - 1.0) < 1e-9
    assert abs(g.flashes[1].x - 2.0) < 1e-9
    src = tmp_path / "old.gbr"
    src.write_text(D274, encoding="ascii")
    g2 = parse_gerber(src)
    assert len(g2.flashes) == 2


def test_eton_and_qihe_export(tmp_path: Path):
    parts = [_p("LED1", 10, 20, rot=0, part="2835", extra={"side": "T"})]
    plc = tmp_path / "a.plc"
    dump_plc(parts, plc)
    et = write_eton_csv(parts, tmp_path / "e.csv").read_text(encoding="utf-8")
    assert text_ok(et, "#ETON")
    qh = write_qihe_csv(parts, tmp_path / "q.csv").read_text(encoding="utf-8")
    assert text_ok(qh, "#QIHE")
    assert "Top" in qh
    ej = run_job(action="eton-export", plc=str(plc), out=str(tmp_path / "e2.csv"))
    qj = run_job(action="qihe-export", plc=str(plc), out=str(tmp_path / "q2.csv"))
    assert Path(ej["out"]).is_file()
    assert Path(qj["out"]).is_file()


def text_ok(blob: str, head: str) -> bool:
    return blob.startswith(head)
