from pathlib import Path

from gerber_ocr.gerber import iter_gerber_commands, parse_gerber_text, parse_gerbers


def test_iter_commands_star_not_newline():
    cmds = list(iter_gerber_commands("%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*X100Y0D03*%"))
    assert any(c.startswith("%FS") for c in cmds)
    stars = [c for c in cmds if c.endswith("*") and not c.startswith("%")]
    assert len(stars) >= 3


def test_one_line_two_flashes():
    g = parse_gerber_text("%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*X1000000Y0D03*%")
    assert g.decimals == 6
    assert len(g.flashes) == 2


def test_parse_gerbers_two_files(tmp_path: Path):
    body = "%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*%"
    a = tmp_path / "a.gbx"
    b = tmp_path / "b.gbx"
    a.write_text(body, encoding="ascii")
    b.write_text(body, encoding="utf-8")
    parsed = parse_gerbers([str(a), str(b)])
    assert len(parsed) == 2
    assert all(v.decimals == 6 for v in parsed.values())
