import numpy as np
from pathlib import Path

from gerber_ocr.gerber import parse_gerber
from gerber_ocr.render import rasterize_layers
from gerber_ocr.view_layers import build_view_layers, raster_kwargs_for

LV = Path("/workspace/111")


def test_copper_paste_mask_draw_strokes():
    for kind in ("copper", "paste", "mask", "silk", "outline"):
        kw = raster_kwargs_for(kind)
        assert kw["draw_strokes"] is True
        assert kw.get("max_stroke_mm", 0) >= 1e6


def test_gtl_view_mask_includes_d01_paths():
    files = sorted(str(p) for p in LV.glob("*.gbx"))
    layers, _, _ = build_view_layers(files, dpi=80)
    gtl = next(L for L in layers if "gtl" in L.name)
    g = gtl.parsed
    assert g is not None
    assert len(g.draws) > 1000
    pad_only, _, _ = rasterize_layers(
        [g], dpi=80, skip_large_outlines=True, draw_strokes=False
    )
    pad_n = int((np.array(pad_only) > 20).sum())
    view_n = int(gtl.mask.sum())
    assert view_n > pad_n * 1.8


def test_parse_d1_and_two_commands_on_one_line(tmp_path):
    path = tmp_path / "tracks.gtl"
    path.write_text(
        "\n".join(
            [
                "%FSLAX24Y24*%",
                "%MOMM*%",
                "%ADD10C,0.2000*%",
                "D10*",
                "X0Y0D02*",
                "X10000Y0D01*",
                "X20000Y0D1*",
                "X0Y10000D02*X20000Y10000D01*",
                "M02*",
            ]
        )
        + "\n",
        encoding="ascii",
    )
    g = parse_gerber(path)
    assert len(g.draws) >= 3
    lengths = sorted(d.length for d in g.draws)
    assert lengths[-1] >= 1.9
