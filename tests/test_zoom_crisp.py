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
    assert "Scale / Math.Max(Ppm" in vis
    assert "ScaleFactorX > 1.02f" not in vis
    assert vis.find("_aa != null") < vis.find("g.DrawImage(_board")
    overlay = board[board.find("void OverlayAa") : board.find("void PaintAaFrame")]
    assert "Math.Abs(_aaSx - ScaleFactorX)" not in overlay
    assert "DrawImageUnscaled(_aa, ax, ay)" in overlay
    assert "new RectangleF" not in overlay
    assert "HighQualityBicubic" not in overlay
    assert "_aaDest" not in overlay
    assert "ViewDx()" not in overlay
    paint = board[board.find("void PaintBoardInto") : board.find("void PanByScrollWindow")]
    assert "OverlayAa" in paint
    visb = board[board.find("public bool VisibleWorld") : board.find("public void SyncScrollSize")]
    assert "ClientSize" in visb
    assert "ScreenToWorld(0, 0" in visb
    assert "dest = vis.Size" not in visb
    panfn = board[board.find("bool PanByScrollWindow") : board.find("void DrawGdiHair")]
    assert "DrawImageUnscaled(_frame, sdx, sdy)" in panfn
    assert "_scratch" in panfn
    assert "_scratchG" in panfn
    move = board[board.find("void PcbImagePanel_MouseMove") : board.find("void pcbImagePanel_MouseLeave")]
    pan_move = move[move.find("if (_panning)") : move.find("if (_marquee)")]
    assert "ViewIdle" in pan_move
    assert "PaintBoard" not in pan_move
    assert "PanByScrollWindow" in pan_move
    assert "Invalidate" in pan_move
    assert "Update()" not in pan_move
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
    assert "CaptureFrameCamera" in wheel
    assert "void PresentAffineFrame" in board
    assert "InterpolationMode.Bilinear" in board[board.find("void PresentAffineFrame") : board.find("void PaintBoard(Graphics g)")]
    mouseup = board[board.find("void PcbImagePanel_MouseUp") : board.find("void PcbImagePanel_MouseMove")]
    assert "DropAa()" not in mouseup
    zoom = board[board.find("void ZoomToMm") : board.find("void ClearArrayGhosts")]
    assert "DropAa()" not in zoom
    assert "bool ShouldDrawParts" in board
    should = board[board.find("bool ShouldDrawParts") : board.find("void DrawBoardVis")]
    assert "GraphicPads" in should
    assert "_panning" not in should
    assert "FrameZoomFollow" not in should
    drawg = board[board.find("void DrawGerberPrims") : board.find("void DrawOneGerberPrim")]
    assert "SmoothingMode.AntiAlias" in drawg
    assert "PixelOffsetMode.HighQuality" in drawg
    assert "PrimHitsWorld" in drawg
    assert "_primScratchG" in board
    assert "RebuildLiveVectorFrame" in board
    assert "ThreadPool.QueueUserWorkItem" in board
    assert "skipPadGlow" in board
    down = board[board.find("void PcbImagePanel_MouseDown") : board.find("void PcbImagePanel_MouseUp")]
    assert "bool stale" in down


def test_smtmes_zoom_redraws_primitives_not_png_stairs(tmp_path):
    """24× screenshot stairs: NN-upsampled preview PNG. smt-mes Image.new + strokes."""
    from PIL import Image

    from gerber_ocr.winforms_preview import write_aa_tile, write_preview

    gbx = tmp_path / "arc.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.800*%\nG75*\nD10*\n"
        "X4000000Y0D02*\nG02*\nX4000000Y0I-4000000J0D01*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    board = Image.open(png).convert("RGB")
    assert np.array(board).max() > 40
    src = (0.0, 0.0, float(board.width), float(board.height))
    dest = (320, 240)
    nn = board.resize(dest, Image.Resampling.NEAREST)
    vector = tmp_path / "tile.png"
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
    vec = np.array(Image.open(vector).convert("RGB"))
    nn_a = np.array(nn.convert("RGB"))
    assert vec.max() > 40
    assert float(np.abs(vec.astype(np.int16) - nn_a.astype(np.int16)).mean()) > 4.0
    # Blocky NN edges share long runs of the same x; vector strokes do not.
    def run_score(arr):
        m = arr.max(axis=2) > 40
        best = 0
        for y in range(0, m.shape[0], 4):
            row = m[y]
            run = 0
            for v in row:
                if v:
                    run += 1
                    best = max(best, run)
                else:
                    run = 0
        return best

    assert run_score(vec) < run_score(nn_a)
