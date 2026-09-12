"""GerView-aligned Gerber/match feel without Tk CadApp."""
from __future__ import annotations

from pathlib import Path

from gerber_ocr.board_ops import invert_selected, select_same_kind
from gerber_ocr.gerber import parse_gerber, parse_gerber_text, parse_gerbers
from gerber_ocr.gerview import (
    is_chip_refdes,
    looks_like_led_package,
    same_material_pad_key,
    snap_angle,
)
from gerber_ocr.match import Placement, group_key, _compat_penalty, _prefix_kind
from gerber_ocr.pads import Component
from gerber_ocr.yamaha import CAD_BOM_CONTINUE, CAD_BOM_TITLE, CAD_BOM_WARN


def test_gerview_chip_and_led() -> None:
    assert is_chip_refdes("C12")
    assert is_chip_refdes("R1")
    assert is_chip_refdes("L4")
    assert not is_chip_refdes("U3")
    assert not is_chip_refdes("D1")
    assert not is_chip_refdes("LED1")
    assert looks_like_led_package(pad_count=2, width=2.8, height=3.5)
    assert not looks_like_led_package(pad_count=2, width=1.0, height=0.5)


def test_gerview_snap_angle() -> None:
    assert snap_angle(0.01) == 0.0
    assert snap_angle(89.99) == 90.0
    assert snap_angle(45.0) == 45.0


def test_star_delimited_commands() -> None:
    text = "%FSLAX26Y26*%G04 hello*%ADD10C,0.2*%D10*X0Y0D02*X100Y0D01*%"
    g = parse_gerber_text(text)
    assert g.decimals == 6
    assert len(g.flashes) >= 1 or len(g.draws) >= 1


def test_parse_gerbers_parallel(tmp_path: Path) -> None:
    a = tmp_path / "a.gbr"
    b = tmp_path / "b.gbr"
    body = "%FSLAX26Y26*%%ADD10C,0.2*%D10*X0Y0D03*%"
    a.write_text(body, encoding="utf-8")
    b.write_text(body, encoding="utf-8")
    parsed = parse_gerbers([a, b])
    assert set(Path(k).name for k in parsed) == {"a.gbr", "b.gbr"}
    first = next(iter(parsed.values()))
    assert first.decimals == 6


def test_led_first_not_0402() -> None:
    led = Component(0, 0, 0, 2, 2.8, 3.5, pads=[(0, 0, 0.8, 0.8), (2.0, 0, 0.8, 0.8)])
    chip = Component(0, 0, 0, 2, 1.0, 0.5, pads=[(0, 0, 0.5, 0.4), (1.0, 0, 0.5, 0.4)])
    assert _prefix_kind(led) == "LED"
    assert _prefix_kind(chip) != "LED"
    assert _compat_penalty(chip, "U1") > _compat_penalty(chip, "R1")


def test_same_material_ops() -> None:
    parts = [
        Placement("R1", 0, 0, 0, 2, 1.0, 0.5, 1, "g", pads=[(0, 0, 0.5, 0.4), (1, 0, 0.5, 0.4)]),
        Placement("R2", 2, 0, 0, 2, 1.0, 0.5, 1, "g", pads=[(0, 0, 0.5, 0.4), (1, 0, 0.5, 0.4)]),
        Placement("U1", 4, 0, 0, 8, 5.0, 5.0, 1, "g", pads=[(i * 0.5, 0, 0.4, 1.0) for i in range(8)]),
    ]
    same = select_same_kind(parts, 0)
    assert same == {0, 1}
    inv = invert_selected(parts, {0, 1})
    assert inv == {2}
    assert group_key(parts[0]) == group_key(parts[1])
    assert same_material_pad_key(0.8, 0.8) == same_material_pad_key(0.82, 0.79)


def test_cad_bom_strings_without_tk() -> None:
    assert CAD_BOM_TITLE
    assert CAD_BOM_WARN
    assert CAD_BOM_CONTINUE


def test_desktop_source_has_no_cadapp() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "gerber_ocr" / "desktop.py").read_text(encoding="utf-8")
    assert "class CadApp" not in text
    assert "tkinter" not in text
