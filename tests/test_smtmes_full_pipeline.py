"""Lock the SMT-MES draw/pan/zoom pipeline: whole-canvas redraw, no PNG upsample."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from gerber_ocr.gerber import Draw, parse_gerber_text
from gerber_ocr.render import _join_draw, rasterize_layers
from gerber_ocr.winforms_preview import write_aa_tile, write_preview

ROOT = Path(__file__).resolve().parents[1]


def test_cs_viewport_is_whole_canvas_not_board_intersection():
    board = (ROOT / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
    main = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    vis = board[board.find("public bool VisibleWorld") : board.find("public void SyncScrollSize")]
    assert "ScreenToWorld(0, 0" in vis
    assert "dest = new Size(cw, ch)" in vis
    assert "Rectangle.Intersect(new Rectangle(dx, dy, dw, dh), ClientRectangle)" not in vis
    overlay = board[board.find("void OverlayAa") : board.find("void PaintAaFrame")]
    assert "DrawImageUnscaled(_aa, ax, ay)" in overlay
    assert "_aaDest" not in overlay
    paint_aa = board[board.find("void PaintAaFrame") : board.find("void PaintBoardInto")]
    assert "BlitRgb24(_aa, _frame, ax, ay, clip)" in paint_aa
    panfn = board[board.find("bool PanByScrollWindow") : board.find("void DrawGdiHair")]
    assert "DrawImageUnscaled(_frame, sdx, sdy)" in panfn
    move = board[board.find("void PcbImagePanel_MouseMove") : board.find("void pcbImagePanel_MouseLeave")]
    pan_move = move[move.find("if (_panning)") : move.find("if (_marquee)")]
    assert "ViewIdle" in pan_move
    assert "PaintBoard" not in pan_move
    assert "PanByScrollWindow" in pan_move
    wheel = board[board.find("void PcbImagePanel_MouseWheel") : board.find("void PcbImagePanel_Resize")]
    assert "Math.Pow(1.1" in wheel
    assert "DropAa()" not in wheel
    assert "PxPerMm" in board
    assert "px/mm" in main
    assert "Interval = 16" in main
    assert "Interval = 33" in main
    assert "Interval = 120" in main


def test_join_draw_chains_connected_same_width():
    a = Draw("sy", 0.0, 0.0, 1.0, 0.0, 0.2)
    b = Draw("sy", 1.0, 0.0, 1.0, 1.0, 0.2)
    c = Draw("sy", 3.0, 0.0, 4.0, 0.0, 0.2)
    d = Draw("sy", 1.0, 0.0, 1.0, 1.0, 0.4)
    assert _join_draw(a, b)
    assert not _join_draw(a, c)
    assert not _join_draw(a, d)


def test_polyline_joint_fills_inner_elbow():
    """smt-mes path is one line(..., joint='curve'), not disjoint D01 stubs."""
    layer = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.000*%\nD10*\n"
        "X0Y0D02*\nX4000000Y0D01*\nX4000000Y4000000D01*\nM02*\n",
        path="elbow.gbx",
    )
    assert len(layer.draws) == 2
    img, _, ppm = rasterize_layers(
        [layer],
        dpi=254.0,
        pad_mm=0.0,
        bounds=(-1.0, -1.0, 5.0, 5.0),
        size=(60, 60),
    )
    assert abs(ppm - 10.0) < 1e-6
    arr = np.array(img) > 40
    # Corner at (4,0) mm → px (50, 59) with y-down origin ymin=-1, h=60.
    # Inner elbow of a 1mm (10px) stroke sits toward (4-0.25, 0+0.25) mm.
    cx = int(round((4.0 - (-1.0)) * ppm))
    cy = 60 - 1 - int(round((0.0 - (-1.0)) * ppm))
    inner = arr[cy - 3, cx - 3]
    assert arr.any()
    assert inner


def test_aa_tile_full_client_outside_png_still_vector(tmp_path):
    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    out = tmp_path / "client.png"
    # Client larger than the preview PNG: src may be negative / past the bitmap.
    assert (
        write_aa_tile(
            png,
            out,
            (-8.0, -8.0, 80.0, 64.0),
            (80, 64),
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
    from PIL import Image

    tile = Image.open(out)
    assert tile.size == (80, 64)
    assert np.array(tile.convert("RGB")).max() > 40


def test_parsed_gerber_never_png_fallback_on_vector_error_path(tmp_path):
    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    preview = (ROOT / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    tile = preview[preview.find("def write_aa_tile") :]
    vec = tile[tile.find("if layers and origin") : tile.find("return png_fallback")]
    assert "png_fallback()" not in vec
    assert "vector-error" in vec
    out = tmp_path / "ok.png"
    assert (
        write_aa_tile(
            png,
            out,
            (0.0, 0.0, 32.0, 32.0),
            (96, 96),
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
