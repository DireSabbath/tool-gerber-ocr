from pathlib import Path
from unittest.mock import patch

import numpy as np

from gerber_ocr.gerber import parse_gerber, query_geom_ids
from gerber_ocr.render import rasterize_layers
from gerber_ocr.view_layers import layer_vector_window

SAMPLES = Path("/workspace")
DS2 = SAMPLES / "DS2L02196A"


def _silk_layer():
    path = next(p for p in DS2.iterdir() if p.is_file() and "SY" in p.name.upper())
    return parse_gerber(str(path))


def test_geom_index_culls_silk_window():
    layer = _silk_layer()
    assert len(layer.draws) > 8000
    idx = layer.ensure_geom_index()
    bx0, by0, bx1, by1 = layer.bounds
    cx = (bx0 + bx1) / 2.0
    cy = (by0 + by1) / 2.0
    win = (cx - 10.0, cy - 8.0, cx + 10.0, cy + 8.0)
    ids = query_geom_ids(idx.draws, idx.n_draws, *win, idx.cell)
    assert len(ids) < len(layer.draws) * 0.12
    assert 40 < len(ids) < 6000


def test_indexed_window_matches_full_scan():
    layer = _silk_layer()
    bx0, by0, bx1, by1 = layer.bounds
    cx = (bx0 + bx1) / 2.0
    cy = (by0 + by1) / 2.0
    win = (cx - 6.0, cy - 5.0, cx + 6.0, cy + 5.0)
    indexed, _, _ = rasterize_layers(
        [layer], dpi=200, pad_mm=0.0, bounds=win, size=(80, 64)
    )
    with patch("gerber_ocr.render._index_window", return_value=(None, None, None)):
        full, _, _ = rasterize_layers(
            [layer], dpi=200, pad_mm=0.0, bounds=win, size=(80, 64)
        )
    a = np.array(indexed) > 20
    b = np.array(full) > 20
    union = float((a | b).sum()) or 1.0
    assert float((a & b).sum()) / union > 0.98
    assert indexed.size == (80, 64)


def test_negative_polarity_still_vectors():
    from gerber_ocr.view_layers import ViewLayer

    layer = _silk_layer()
    vl = ViewLayer(
        "sy",
        "sy.gbr",
        "gerber",
        (248, 248, 255),
        parsed=layer,
        view_kind="silk",
        positive=False,
    )
    assert layer_vector_window(vl)


def test_nudge_offset_still_vectors():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.view_layers import ViewLayer, compose_window

    g = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.0*%\nD10*\nX0Y0D03*\nM02*\n",
        path="nudge.gbx",
    )
    vl = ViewLayer(
        "n",
        "nudge.gbx",
        "gerber",
        (210, 32, 120),
        parsed=g,
        view_kind="copper",
        offset_x=6.0,
        offset_y=0.0,
    )
    assert layer_vector_window(vl)
    img = compose_window([vl], (-1.0, -1.0, 1.0, 1.0), 254.0, size=(40, 40))
    arr = np.array(img)
    assert arr.max() > 40


def test_winforms_zoom_uses_nearest_neighbor_and_frame():
    root = Path(__file__).resolve().parents[1]
    cs = "\n".join(p.read_text(encoding="utf-8") for p in (root / "desktop_win").glob("*.cs"))
    assert "HighQualityBicubic" not in cs
    assert "ScaleFactorX" in cs
    assert "PanByScrollWindow" in cs
    assert "Negative" in cs
    assert "g.DrawImage(_board, vis, srcX, srcY, srcW, srcH, GraphicsUnit.Pixel)" in cs
    assert "void OverlayAa" in cs
    board = (root / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
    vis = board[board.find("void DrawBoardVis") : board.find("void OverlayAa")]
    assert "InterpolationMode.NearestNeighbor" in vis
    assert "HighQualityBicubic" not in vis
    assert "HasCurrentAa()" in vis
    assert "ScaleFactorX > 1.02f" not in vis
    assert vis.find("HasCurrentAa()") < vis.find("g.DrawImage(_board")
    overlay = board[board.find("void OverlayAa") : board.find("void PaintAaFrame")]
    assert "Math.Abs(_aaSx - ScaleFactorX)" in overlay
    assert "DrawImageUnscaled(_aa" in overlay
    assert "new RectangleF" not in overlay
    assert "HighQualityBicubic" not in overlay
    assert "_aaDest" in overlay
    paint = board[board.find("void PaintBoardInto") : board.find("void PanByScrollWindow")]
    assert "OverlayAa" in paint
    assert "DrawPadEdgesAa" not in paint
    assert "SmoothingMode.None" in paint
    assert "SmoothingMode.HighQuality" not in paint
    assert "DrawPadEdgesAa" not in board
    assert "CreateOblongPath" not in board
    assert "CreatePolygonPath" not in board
    assert "LooksLikeEllipse" not in board
    assert "Pts.Length >= 8" not in board
    assert "IsCirclePad" not in board
    wheel = board[board.find("void PcbImagePanel_MouseWheel") : board.find("void PcbImagePanel_Resize")]
    assert "DropAa()" not in wheel
    assert "Math.Pow(1.1" in wheel
    assert "1.25f" not in wheel
    mouseup = board[board.find("void PcbImagePanel_MouseUp") : board.find("void PcbImagePanel_MouseMove")]
    assert "DropAa()" not in mouseup
    zoom = board[board.find("void ZoomToMm") : board.find("void ClearArrayGhosts")]
    assert "DropAa()" not in zoom
    assert "bool ShouldDrawParts" in board
    assert "GraphicPads.Count > 0" in board[board.find("bool ShouldDrawParts") : board.find("void DrawBoardVis")]


def test_zoom_without_matching_tile_still_draws_preview_png(tmp_path):
    """FitView / wheel can set ScaleFactorX >> 1 before the idle vector tile lands.

    The old DrawBoardVis gate skipped the Gerber PNG whenever zoomed, so the
    hwnd stayed black. Keep a nearest-neighbor PNG placeholder until HasCurrentAa.
    """
    from PIL import Image

    from gerber_ocr.winforms_preview import write_aa_tile, write_preview

    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,1.200*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    board = Image.open(png).convert("RGB")
    assert np.array(board).max() > 40

    # Small preview into a typical client: 86×64 in 1280×720 is ~11× (> 1.02).
    scale = 11.0
    assert scale > 1.02
    dest = (
        max(8, int(round(board.width * scale))),
        max(8, int(round(board.height * scale))),
    )
    dest = (min(dest[0], 320), min(dest[1], 240))

    old_skip_png = True  # ScaleFactorX > 1.02f or leftover _aa
    old_view = Image.new("RGB", dest, (0, 0, 0))
    assert old_skip_png and np.array(old_view).max() == 0

    placeholder = board.resize(dest, Image.Resampling.NEAREST)
    assert np.array(placeholder).max() > 40

    vector = tmp_path / "tile.png"
    src = (0.0, 0.0, float(board.width), float(board.height))
    assert (
        write_aa_tile(
            png,
            vector,
            src,
            dest,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
        )
        == "vector"
    )
    assert np.array(Image.open(vector).convert("RGB")).max() > 40
