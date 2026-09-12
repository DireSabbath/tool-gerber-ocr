from pathlib import Path

from gerber_ocr.cad_cam import parse_diptrace_pnp_text, parse_pcad_ascii_text
from gerber_ocr.gerview import optimize_path, sort_for_run
from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import dump_plc, load_plc_ex, write_essemtec_csv, write_ipulse_csv, write_neoden_csv
from gerber_ocr.match import Placement
from gerber_ocr.odb import gerber_from_odb_features_text
from gerber_ocr.yamaha import ysup_placement_line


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
        extra=dict(kw.get("extra") or {}),
    )


def test_odb_arc_and_surface():
    text = (
        "$0 r0.2\n"
        "A 0 0 1 0 0.5 0 Y P 0\n"
        "S P 0\n"
        "OB 0 0\n"
        "OS 2 0\n"
        "OS 2 1\n"
        "OS 0 1\n"
        "OE\n"
        "SE\n"
    )
    g = gerber_from_odb_features_text(text, path="top/features")
    assert len(g.draws) == 16
    assert len(g.regions) == 1
    assert len(g.regions[0].points) == 4


def test_diptrace_and_pcad():
    dt = parse_diptrace_pnp_text(
        "RefDes,Name,X (mm),Y (mm),Side,Rotate,Value\nR1,RES0402,1.25,2.5,Top,90,10k\n"
    )
    assert dt[0].refdes == "R1"
    assert abs(dt[0].x - 1.25) < 1e-9
    assert abs(dt[0].rotation - 90) < 1e-9
    pc = parse_pcad_ascii_text(
        "ACCEL_ASCII \"board.PCB\"\n*PART*\nU1\nSOIC8\n1000.0 2000.0 90.0\nTOP\n"
    )
    assert pc[0].refdes == "U1"
    assert abs(pc[0].x - 25.4) < 1e-6
    assert pc[0].extra.get("footprint") == "SOIC8"


def test_optimize_path_stamps_seq():
    far = _p("R2", 10, 0, part="0603")
    near = _p("R1", 1, 0, part="0603")
    ic = _p("U1", 0.5, 0, part="QFP")
    n = optimize_path([far, near, ic])
    assert n == 3
    assert near.extra["seq"] == "1"
    assert far.extra["seq"] == "2"
    ordered = [p.refdes for p in sort_for_run([far, near, ic])]
    assert ordered[0] == "R1"
    assert ordered[-1] == "U1"


def test_machine_csv_and_ysup_head(tmp_path: Path):
    src = [_p("R1", 1, 2, part="0603", extra={"head": "2", "side": "T"})]
    assert write_ipulse_csv(src, tmp_path / "i.csv").read_text(encoding="utf-8").startswith("#IPULSE")
    assert write_essemtec_csv(src, tmp_path / "e.csv").read_text(encoding="utf-8").startswith("#ESSEMTEC")
    assert write_neoden_csv(src, tmp_path / "n.csv").read_text(encoding="utf-8").startswith("#NEODEN")
    line = ysup_placement_line(0, src[0])
    assert line.endswith(" 2") or line.split()[-1] == "2"
    plc = dump_plc(src, tmp_path / "a.plc")
    job = run_job(action="optimize-path", plc=str(plc), out=str(tmp_path / "b.plc"))
    assert job["assigned"] == 1
    got = load_plc_ex(job["out"])
    assert got[0].extra.get("seq") == "1"
