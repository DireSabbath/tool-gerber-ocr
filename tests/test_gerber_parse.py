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


def test_step_repeat_expands_flashes():
    g = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%ADD10C,0.2*%"
        "%SRX2Y2I1.0J2.0*%"
        "D10*"
        "X0Y0D03*"
        "%SRX1Y1I0J0*%"
    )
    assert len(g.flashes) == 4
    pts = {(round(f.x, 3), round(f.y, 3)) for f in g.flashes}
    assert pts == {(0.0, 0.0), (1.0, 0.0), (0.0, 2.0), (1.0, 2.0)}


def test_excellon_holes_become_flashes(tmp_path: Path):
    from gerber_ocr.excellon import parse_excellon_text
    from gerber_ocr.gerber import parse_gerber

    text = "\n".join(
        [
            "M48",
            "METRIC,TZ",
            "T01C0.800",
            "%",
            "T01",
            "X1.0Y2.0",
            "X3.0Y2.0",
            "M30",
            "",
        ]
    )
    g = parse_excellon_text(text, path="holes.drl")
    assert len(g.flashes) == 2
    assert abs(g.flashes[0].width - 0.8) < 1e-6
    drl = tmp_path / "board.drl"
    drl.write_text(text, encoding="ascii")
    parsed = parse_gerber(drl)
    assert len(parsed.flashes) == 2
    assert parsed.source_names[-1] == "drill" or "drill" in parsed.source_names


def test_load_scale_mirror_rotate_and_file_function(tmp_path: Path):
    from gerber_ocr.gerber import guess_roles, parse_gerber_text

    scaled = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10C,0.5*%"
        "%LS2.0*%"
        "D10*"
        "X1000000Y0D03*%"
    )
    assert len(scaled.flashes) == 1
    assert abs(scaled.flashes[0].x - 2.0) < 1e-6
    assert abs(scaled.flashes[0].width - 1.0) < 1e-6

    mirrored = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10C,0.2*%"
        "%LMA1B0*%"
        "D10*"
        "X1000000Y0D03*%"
    )
    assert abs(mirrored.flashes[0].x + 1.0) < 1e-6

    rotated = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10C,0.2*%"
        "%LR90.0*%"
        "D10*"
        "X1000000Y0D03*%"
    )
    assert abs(rotated.flashes[0].x) < 1e-6
    assert abs(rotated.flashes[0].y - 1.0) < 1e-6

    fid = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%TA.AperFunction,FiducialPad,Local*%"
        "%ADD10C,1.0*%"
        "D10*"
        "X0Y0D03*%"
    )
    assert "FiducialPad" in (fid.flashes[0].function or "")

    paste = tmp_path / "mystery.gbr"
    paste.write_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%TF.FileFunction,Paste,Top*%"
        "%ADD10C,0.2*%"
        "D10*"
        "X0Y0D03*%",
        encoding="ascii",
    )
    roles = guess_roles([str(paste)])
    assert str(paste) in roles["paste"]


def test_incremental_coords_accumulate():
    from gerber_ocr.gerber import parse_gerber_text

    g = parse_gerber_text(
        "%FSLIX26Y26*%"
        "%MOMM*%"
        "%ADD10C,0.2*%"
        "D10*"
        "X0Y0D03*"
        "X1000000Y0D03*"
        "X1000000Y0D03*%"
    )
    xs = sorted(round(f.x, 6) for f in g.flashes)
    assert xs == [0.0, 1.0, 2.0]


def test_x2_to_c_names_components():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.pads import components_from_layers

    g = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10R,0.5X0.4*%"
        "%TO.C,R12*%"
        "%TO.N,0603*%"
        "D10*"
        "X0Y0D03*"
        "X1000000Y0D03*"
        "%TO.C*%"
        "X5000000Y0D03*%"
    )
    assert [f.refdes for f in g.flashes] == ["R12", "R12", ""]
    assert g.flashes[0].part == "0603"
    comps = components_from_layers([g], source="pads")
    named = [c for c in comps if c.refdes == "R12"]
    assert len(named) == 1
    assert named[0].pad_count == 2
    assert named[0].part == "0603"
    rows = match_hits_to_components(comps, [])
    assert any(p.refdes == "R12" and p.match == "X2" for p in rows)
    assert any(p.refdes == "R12" and p.part == "0603" for p in rows)


def test_x2_to_p_pins_on_component():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.match import match_hits_to_components
    from gerber_ocr.pads import components_from_layers

    g = parse_gerber_text(
        "%FSLAX26Y26*%"
        "%MOMM*%"
        "%ADD10R,0.5X0.4*%"
        "D10*"
        "%TO.P,R12,1*%"
        "X0Y0D03*"
        "%TO.P,R12,2*%"
        "X1000000Y0D03*%"
    )
    assert [f.refdes for f in g.flashes] == ["R12", "R12"]
    assert [f.pin for f in g.flashes] == ["1", "2"]
    comps = components_from_layers([g], source="pads")
    named = [c for c in comps if c.refdes == "R12"]
    assert len(named) == 1
    assert named[0].pins == "1,2"
    rows = match_hits_to_components(comps, [])
    hit = next(p for p in rows if p.refdes == "R12")
    assert hit.extra.get("pins") == "1,2"
    assert hit.extra.get("pin") == "1"


def test_guess_roles_gangwang_tp_is_paste_not_copper(tmp_path: Path):
    from gerber_ocr.gerber import guess_roles

    body = "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.4*%\nD10*\nX0Y0D03*\nX1000000Y0D03*%\n"
    copper = tmp_path / "job\u94a2\u7f51-.GBR"
    sy = tmp_path / "job\u94a2\u7f51-SY.GBR"
    tp = tmp_path / "job\u94a2\u7f51-TP.GBR"
    copper.write_text(body, encoding="ascii")
    sy.write_text(body, encoding="ascii")
    tp.write_text(body, encoding="ascii")
    roles = guess_roles([str(copper), str(sy), str(tp)])
    assert roles["paste"] == [str(tp)]
    assert roles["silk"] == [str(sy)]
    assert roles["pads"] == [str(copper)]

