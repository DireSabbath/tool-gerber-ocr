from pathlib import Path

from gerber_ocr.job_cli import run_job
from gerber_ocr.job_ops import assign_heads, dump_plc, load_plc_ex, load_skip_list
from gerber_ocr.match import Placement


def _p(name, x, y, **kw):
    return Placement(
        name,
        x,
        y,
        0,
        2,
        1.0,
        0.5,
        1,
        "g",
        pads=[(x - 0.4, y, 0.5, 0.4), (x + 0.4, y, 0.5, 0.4)],
        part=kw.get("part", ""),
        extra=dict(kw.get("extra") or {}),
    )


def test_skip_list_plain_and_flag(tmp_path: Path):
    plain = tmp_path / "skip.txt"
    plain.write_text("R1\nC1\n# comment\nU1\n", encoding="utf-8")
    assert load_skip_list(plain) == ["R1", "C1", "U1"]
    flagged = tmp_path / "skip.csv"
    flagged.write_text("RefDes,Skip\nR1,1\nC1,0\nU1,yes\n", encoding="utf-8")
    assert [x.upper() for x in load_skip_list(flagged)] == ["R1", "U1"]
    src = dump_plc([_p("R1", 1, 1), _p("C1", 2, 2), _p("U1", 3, 3)], tmp_path / "a.plc")
    info = run_job(action="skip-import", plc=str(src), input=str(plain), out=str(tmp_path / "out.plc"))
    assert info["n"] == 3
    rows = load_plc_ex(info["out"])
    assert all(p.extra.get("skip") == "1" for p in rows)


def test_assign_heads_from_work_table(tmp_path: Path):
    a = _p("R1", 1, 1, extra={"work_table": "A"})
    b = _p("C1", 2, 2, extra={"work_table": "B"})
    keep = _p("U1", 3, 3, extra={"head": "4"})
    n = assign_heads([a, b, keep])
    assert n == 2
    assert a.extra["head"] == "1"
    assert b.extra["head"] == "2"
    assert keep.extra["head"] == "4"
    plc = dump_plc(
        [_p("R1", 1, 1, extra={"work_table": "A"}), _p("C1", 2, 2, extra={"work_table": "B"})],
        tmp_path / "h.plc",
    )
    info = run_job(action="assign-head", plc=str(plc), out=str(tmp_path / "h2.plc"))
    assert info["assigned"] == 2
    rows = load_plc_ex(info["out"])
    by = {p.refdes: p for p in rows}
    assert by["R1"].extra["head"] == "1"
    assert by["C1"].extra["head"] == "2"
