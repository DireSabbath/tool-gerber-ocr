"""Lock SMT-MES mm camera + YuHua mouse names after the draw/mouse rebuild."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from gerber_ocr.winforms_preview import write_aa_tile, write_preview

ROOT = Path(__file__).resolve().parents[1]
BOARD = (ROOT / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
MAIN = (ROOT / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
PREVIEW = (ROOT / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
MAIN_PY = (ROOT / "gerber_ocr" / "__main__.py").read_text(encoding="utf-8")


def _w2s(x, y, w, h, scale, vcx, vcy):
    sx = w / 2.0 + (x - vcx) * scale
    sy = h / 2.0 - (y - vcy) * scale
    return sx, sy


def _s2w(sx, sy, w, h, scale, vcx, vcy):
    x = vcx + (sx - w / 2.0) / scale
    y = vcy + (h / 2.0 - sy) / scale
    return x, y


def test_cs_camera_is_smtmes_scale_vcx_vcy():
    assert "public double Scale = 4.0;" in BOARD
    assert "public double Vcx;" in BOARD
    assert "public double Vcy;" in BOARD
    assert "PxPerMm => Scale" in BOARD
    w2s = BOARD[BOARD.find("public void WorldToScreen") : BOARD.find("public void ScreenToWorld")]
    assert "w / 2.0 + (x - Vcx) * sc" in w2s
    assert "h / 2.0 - (y - Vcy) * sc" in w2s
    s2w = BOARD[BOARD.find("public void ScreenToWorld") : BOARD.find("int ViewDx()")]
    assert "Vcx + (sx - w / 2.0) / sc" in s2w
    assert "Vcy + (h / 2.0 - sy) / sc" in s2w
    vis = BOARD[BOARD.find("public bool VisibleWorld") : BOARD.find("public bool VisibleBoard")]
    assert "ScreenToWorld(0, 0" in vis
    assert "dest = new Size(cw, ch)" in vis
    wheel = BOARD[BOARD.find("void PcbImagePanel_MouseWheel") : BOARD.find("void PcbImagePanel_Resize")]
    assert "Math.Pow(1.1" in wheel
    assert "KeepWorldUnderClient" in wheel
    assert "Math.Min(600.0, Math.Max(0.02" in wheel
    pan = BOARD[BOARD.find("void PcbImagePanel_MouseMove") : BOARD.find("void pcbImagePanel_MouseLeave")]
    pan_move = pan[pan.find("if (_panning)") : pan.find("if (_marquee)")]
    assert "_panVcx - (e.X - _panMouse.X) / sc" in pan_move
    assert "_panVcy + (e.Y - _panMouse.Y) / sc" in pan_move
    assert "ViewIdle" in pan_move
    assert "PaintBoard" not in pan_move
    assert "PanByScrollWindow" not in pan_move
    assert "ScrollWindowEx" not in BOARD
    assert "XorHair" not in BOARD
    assert "PatBlt" not in BOARD
    assert "RestoreHair" not in BOARD
    assert "_aaDest" not in BOARD
    assert "_scratch" not in BOARD
    show = BOARD[BOARD.find("void ShowCrossAt") : BOARD.find("void HideCross")]
    assert "InvalidateHair" in show
    assert "CreateGraphics" not in show
    onpaint = BOARD[BOARD.find("void OnPaint(PaintEventArgs") : BOARD.find("void PcbImagePanel_Paint")]
    assert "DrawMarqueeGdi" in onpaint
    assert "DrawGdiHair" in onpaint
    mq = BOARD[BOARD.find("void DrawMarqueeGdi") : BOARD.find("void SelectAtClient")]
    assert "Color.Yellow" in mq
    assert "DashStyle.Dash" in mq
    vis_png = BOARD[BOARD.find("void DrawBoardVis") : BOARD.find("void OverlayAa")]
    assert "_aa != null" in vis_png
    assert "Scale / Math.Max(Ppm" in vis_png
    overlay = BOARD[BOARD.find("void OverlayAa") : BOARD.find("void PaintAaFrame")]
    assert "DrawImageUnscaled(_aa, 0, 0)" in overlay
    req = MAIN[MAIN.find("void RequestAaTile") : MAIN.find("string FacePng")]
    assert "--bounds=" in req
    assert "VisibleWorld" in req
    assert "--src=" not in req
    assert "Math.Abs(_board.Scale - z)" in req
    assert "Math.Abs(_board.Vcx - vcx)" in req
    assert 'add_argument("--bounds"' in MAIN_PY
    tile = PREVIEW[PREVIEW.find("def write_aa_tile") :]
    assert "bounds_mm" in tile


def test_smtmes_w2s_s2w_roundtrip_and_wheel_anchor():
    w, h, scale, vcx, vcy = 800.0, 600.0, 4.0, 12.5, -3.0
    x, y = 20.0, 8.0
    sx, sy = _w2s(x, y, w, h, scale, vcx, vcy)
    rx, ry = _s2w(sx, sy, w, h, scale, vcx, vcy)
    assert abs(rx - x) < 1e-9
    assert abs(ry - y) < 1e-9
    # Cursor at client (100, 80) stays on the same world point after 1.1× zoom.
    cx, cy = 100.0, 80.0
    wx, wy = _s2w(cx, cy, w, h, scale, vcx, vcy)
    scale2 = scale * 1.1
    vcx2 = wx - (cx - w / 2.0) / scale2
    vcy2 = wy + (cy - h / 2.0) / scale2
    wx2, wy2 = _s2w(cx, cy, w, h, scale2, vcx2, vcy2)
    assert abs(wx2 - wx) < 1e-9
    assert abs(wy2 - wy) < 1e-9
    keep = BOARD[BOARD.find("void KeepWorldUnderClient") : BOARD.find("void OnPaintBackground")]
    assert "Vcx = x - (client.X - w / 2.0) / sc" in keep
    assert "Vcy = y + (client.Y - h / 2.0) / sc" in keep


def test_bounds_mm_tile_matches_client_size(tmp_path):
    gbx = tmp_path / "pad.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,2.0*%\nD10*\nX0Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    out = tmp_path / "tile.png"
    dest = (160, 120)
    bounds = (-4.0, -3.0, 4.0, 3.0)
    assert (
        write_aa_tile(
            png,
            out,
            (0.0, 0.0, 1.0, 1.0),
            dest,
            gerber=gbx,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
            bounds_mm=bounds,
        )
        == "vector"
    )
    tile = Image.open(out)
    assert tile.size == dest
    assert np.array(tile.convert("RGB")).max() > 40
    assert (out.with_suffix(".stage")).read_text(encoding="utf-8").strip() == "stage=aa-vector"


def test_bounds_mm_zoom_is_not_png_upsample(tmp_path):
    gbx = tmp_path / "arc.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n%ADD10C,0.800*%\nG75*\nD10*\n"
        "X4000000Y0D02*\nG02*\nX4000000Y0I-4000000J0D01*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    board = Image.open(png).convert("RGB")
    dest = (320, 240)
    ox0, oy0, ox1, oy1 = (float(v) for v in meta["origin"][:4])
    bounds = (ox0, oy0, ox1, oy1)
    vector = tmp_path / "tile.png"
    assert (
        write_aa_tile(
            png,
            vector,
            (0.0, 0.0, 1.0, 1.0),
            dest,
            origin=meta["origin"],
            ppm=meta["ppm"],
            cache=png.with_suffix(".job.pkl"),
            bounds_mm=bounds,
        )
        == "vector"
    )
    vec = np.array(Image.open(vector).convert("RGB"))
    nn = np.array(board.resize(dest, Image.Resampling.NEAREST).convert("RGB"))
    assert vec.max() > 40
    assert float(np.abs(vec.astype(np.int16) - nn.astype(np.int16)).mean()) > 4.0
