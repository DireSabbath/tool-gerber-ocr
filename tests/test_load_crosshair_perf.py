"""Parse/load helpers stay available without Tk CadApp."""

from __future__ import annotations

from pathlib import Path

from gerber_ocr.gerber import parse_gerber
from gerber_ocr.winforms_preview import write_preview


def test_parse_and_preview_without_cadapp(tmp_path: Path) -> None:
    gbx = tmp_path / "one.gbx"
    gbx.write_text("%FSLAX26Y26*%D10*X0Y0D03*X1000000Y0D03*%", encoding="utf-8")
    g = parse_gerber(gbx)
    assert len(g.flashes) == 2
    out = tmp_path / "preview.png"
    write_preview([gbx], out)
    assert out.is_file()
    assert out.stat().st_size > 0
