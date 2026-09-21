"""Anti-alias overlay must paint true Gerber outlines, not AABB ellipses / Lanczos ghosts."""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from gerber_ocr.pad_geom import (
    ellipse_poly,
    flash_poly,
    obround_poly,
    overlay_draw_kind,
    polygon_poly,
    rect_poly,
    should_aa_fill_prim,
)
from gerber_ocr.gerber import Flash


def _legacy_is_ellipse(pts, w, h) -> bool:
    if pts is not None and len(pts) >= 8:
        return True
    span = max(abs(w), abs(h))
    return span > 1e-6 and abs(w - h) <= 0.12 * span


def _plus_poly(cx=0.0, cy=0.0, arm=1.2, thick=0.3):
    a, t = arm / 2.0, thick / 2.0
    return (
        (cx - t, cy - a),
        (cx + t, cy - a),
        (cx + t, cy - t),
        (cx + a, cy - t),
        (cx + a, cy + t),
        (cx + t, cy + t),
        (cx + t, cy + a),
        (cx - t, cy + a),
        (cx - t, cy + t),
        (cx - a, cy + t),
        (cx - a, cy - t),
        (cx - t, cy - t),
    )


def _qfp_poly():
    """Rotated QFP-like body with pin nubs — 8+ verts, not an ellipse."""
    body = 1.6
    pin = 0.35
    t = 0.18
    h = body / 2.0
    pts = []
    # walk around: south pins, east, north, west
    xs = (-0.6, -0.2, 0.2, 0.6)
    pts.append((-h, -h))
    for x in xs:
        pts.extend(((x - t, -h), (x - t, -h - pin), (x + t, -h - pin), (x + t, -h)))
    pts.append((h, -h))
    for y in xs:
        pts.extend(((h, y - t), (h + pin, y - t), (h + pin, y + t), (h, y + t)))
    pts.append((h, h))
    for x in xs[::-1]:
        pts.extend(((x + t, h), (x + t, h + pin), (x - t, h + pin), (x - t, h)))
    pts.append((-h, h))
    for y in xs[::-1]:
        pts.extend(((-h, y + t), (-h - pin, y + t), (-h - pin, y - t), (-h, y - t)))
    return tuple(pts)


def _raster_poly(pts, size=220, scale=70.0, cx=0.0, cy=0.0):
    im = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(im)
    ox = oy = size / 2.0
    screen = [
        (ox + (x - cx) * scale, oy - (y - cy) * scale)
        for x, y in pts
    ]
    draw.polygon(screen, fill=255)
    return np.array(im) > 40


def _raster_ellipse(cx, cy, w, h, size=220, scale=70.0):
    im = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(im)
    ox = oy = size / 2.0
    gx = ox + (cx - w / 2.0) * scale
    gy = oy - (cy + h / 2.0) * scale
    draw.ellipse([gx, gy, gx + w * scale, gy + h * scale], fill=255)
    return np.array(im) > 40


def _iou(a, b) -> float:
    union = float((a | b).sum()) or 1.0
    return float((a & b).sum()) / union


def _gerbervs_mask(kind, pts, cx, cy, w, h):
    """Mirror GerberVS Flash: C ellipse, R rect, O stadium, else FillPath polygon."""
    k = str(kind or "").upper()
    if k == "C":
        d = max(abs(w), abs(h))
        return _raster_ellipse(cx, cy, d, d)
    if k == "R":
        return _raster_poly(rect_poly(cx, cy, w, h), cx=cx, cy=cy)
    if k == "O":
        return _raster_poly(obround_poly(cx, cy, w, h), cx=cx, cy=cy)
    if k == "P":
        return _raster_poly(polygon_poly(cx, cy, max(abs(w), abs(h)), 6), cx=cx, cy=cy)
    return _raster_poly(pts, cx=cx, cy=cy)


def _old_mask(pts, cx, cy, w, h):
    if _legacy_is_ellipse(pts, w, h):
        return _raster_ellipse(cx, cy, w, h)
    return _raster_poly(pts, cx=cx, cy=cy)


def test_legacy_aa_turns_square_and_thermal_into_ellipses():
    square = rect_poly(0.0, 0.0, 0.8, 0.8)
    plus = _plus_poly()
    qfp = _qfp_poly()
    circle = ellipse_poly(0.0, 0.0, 0.4, 0.4)
    assert _legacy_is_ellipse(square, 0.8, 0.8)
    assert _legacy_is_ellipse(plus, 1.2, 1.2)
    assert _legacy_is_ellipse(qfp, 2.3, 2.3)
    assert _iou(_gerbervs_mask("R", square, 0.0, 0.0, 0.8, 0.8), _raster_poly(square)) > 0.97
    assert _iou(_gerbervs_mask("M", plus, 0.0, 0.0, 1.2, 1.2), _raster_poly(plus)) > 0.97
    assert _iou(_gerbervs_mask("C", circle, 0.0, 0.0, 0.8, 0.8), _raster_ellipse(0.0, 0.0, 0.8, 0.8)) > 0.97


def test_true_outline_aa_matches_geometry_not_aabb_ellipse():
    cases = [
        ("square", "R", rect_poly(0.0, 0.0, 0.8, 0.8), 0.0, 0.0, 0.8, 0.8),
        ("thermal", "M", _plus_poly(), 0.0, 0.0, 1.2, 1.2),
        ("qfp", "M", _qfp_poly(), 0.0, 0.0, None, None),
        ("circle", "C", ellipse_poly(0.0, 0.0, 0.4, 0.4), 0.0, 0.0, 0.8, 0.8),
        ("obround", "O", obround_poly(0.0, 0.0, 2.0, 0.6), 0.0, 0.0, 2.0, 0.6),
    ]
    for name, kind, pts, cx, cy, w, h in cases:
        if w is None:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            w, h = max(xs) - min(xs), max(ys) - min(ys)
        truth = _raster_ellipse(cx, cy, w, h) if kind == "C" else _raster_poly(pts, cx=cx, cy=cy)
        neu = _gerbervs_mask(kind, pts, cx, cy, w, h)
        old = _old_mask(pts, cx, cy, w, h)
        assert _iou(neu, truth) > 0.97, name
        if kind != "C":
            assert _iou(old, truth) < 0.92, name
            assert _iou(neu, truth) > _iou(old, truth) + 0.05, name


def test_obround_flash_poly_differs_from_ellipse():
    f = Flash("s", 0.0, 0.0, 2.0, 0.6, "O", 11)
    stadium = flash_poly(f)
    oval = ellipse_poly(0.0, 0.0, 1.0, 0.3)
    st = _raster_poly(stadium, scale=80.0)
    el = _raster_poly(oval, scale=80.0)
    assert _iou(st, el) < 0.95
    assert st.sum() > el.sum()
    vs = _gerbervs_mask("O", stadium, 0.0, 0.0, 2.0, 0.6)
    truth = _raster_poly(obround_poly(0.0, 0.0, 2.0, 0.6))
    assert _iou(vs, truth) > 0.97


def test_polygon_flash_is_ngon_not_ellipse():
    f = Flash("s", 0.0, 0.0, 1.2, 1.2, "P", 12)
    hexagon = flash_poly(f)
    assert len(hexagon) == 6
    circle = ellipse_poly(0.0, 0.0, 0.6, 0.6)
    assert _iou(_raster_poly(hexagon), _raster_poly(circle)) < 0.97


def test_aa_path_prims_are_not_filled():
    assert not should_aa_fill_prim("path")
    assert should_aa_fill_prim("flash")


def test_aa_tile_downsample_has_no_far_ghosts(tmp_path):
    from gerber_ocr.winforms_preview import write_aa_tile

    src = Image.new("RGB", (256, 256), (0, 0, 0))
    src.paste((220, 32, 120), (96, 96, 160, 160))
    png = tmp_path / "src.png"
    src.save(png)
    out = tmp_path / "tile.png"
    write_aa_tile(png, out, (0, 0, 256, 256), (64, 64))
    tile = Image.open(out)
    assert tile.getpixel((0, 0))[0] < 8
    assert tile.getpixel((8, 8))[0] < 8
    # dest square is 24..40; sample two pixels outside. BOX support is 4 src px = 1 dest px.
    assert tile.getpixel((22, 32))[0] < 20
    lz = src.resize((64, 64), Image.Resampling.LANCZOS)
    # Lanczos may ring; coverage BOX must not be brighter far from the edge than inside-black.
    assert tile.getpixel((16, 16))[0] <= lz.getpixel((16, 16))[0]


def test_preview_pads_keep_kind_and_long_outline(tmp_path):
    from gerber_ocr.gerber import parse_gerber
    from gerber_ocr.pad_geom import PAD_OVERLAY_OUTLINE_MAX, pad_overlay_prims

    n = 40
    gbx = tmp_path / "macro.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\nG36*\n"
        + "".join(
            "X{0}Y{1}D{2}*\n".format(
                int(round((0.8 * np.cos(2 * np.pi * i / n)) * 1e6)),
                int(round((0.8 * np.sin(2 * np.pi * i / n)) * 1e6)),
                2 if i == 0 else 1,
            )
            for i in range(n)
        )
        + "G37*\nM02*\n",
        encoding="ascii",
    )
    layer = parse_gerber(str(gbx))
    prims = pad_overlay_prims(layer)
    assert prims
    ring = prims[0].poly[:PAD_OVERLAY_OUTLINE_MAX]
    assert len(ring) >= 32
    assert overlay_draw_kind(prims[0]) == "poly"
    line = "{0:.4f}\t{1:.4f}\t{2:.4f}\t{3:.4f}\t{4}\t{5}\t{6}".format(
        prims[0].x,
        prims[0].y,
        prims[0].w,
        prims[0].h,
        "macro.gbx",
        ";".join("{0:.4f},{1:.4f}".format(x, y) for x, y in ring),
        overlay_draw_kind(prims[0]),
    )
    cols = line.split("\t")
    assert len(cols) >= 7
    assert cols[6] == "poly"
    assert len(cols[5].split(";")) >= 32


def test_preview_pads_write_aperture_kinds(tmp_path):
    from gerber_ocr.winforms_preview import write_preview

    gbx = tmp_path / "apers.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\n"
        "%ADD10C,1.0*%\n%ADD11R,1.2X0.6*%\n%ADD12O,2.0X0.6*%\n%ADD13P,1.0X6*%\n"
        "D10*\nX0Y0D03*\nD11*\nX3000000Y0D03*\nD12*\nX6000000Y0D03*\n"
        "D13*\nX9000000Y0D03*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    write_preview(gbx, png)
    kinds = [
        ln.split("\t")[6]
        for ln in png.with_suffix(".pads").read_text(encoding="utf-8").splitlines()[1:]
        if ln.strip()
    ]
    assert set(kinds) >= {"C", "R", "O", "P"}
    assert "flash" not in kinds


def test_cs_paint_has_no_pad_aa_overlay():
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    board = (root / "desktop_win" / "BoardPanel.cs").read_text(encoding="utf-8")
    main = (root / "desktop_win" / "MainForm.cs").read_text(encoding="utf-8")
    paint = board[board.find("void PaintBoardInto") : board.find("void PanByScrollWindow")]
    assert "DrawPadEdgesAa" not in board
    assert "void DrawOnePadFill" not in board
    assert "CreateOblongPath" not in board
    assert "CreatePolygonPath" not in board
    assert "LooksLikeEllipse" not in board
    assert "DrawGerberPrims" in board
    assert "HasGerberPrims" in board
    assert "LoadGerberGeom" in board
    assert "LineCap.Round" in board
    assert "CompositingMode.SourceCopy" in board
    assert "CompositingMode.SourceOver" in board
    req = main[main.find("void RequestAaTile") : main.find("string FacePng")]
    assert "HasGerberPrims" in req
    assert "RebuildLiveVectorFrame" in req
    assert "if (_board.Panning)" not in req
    assert "OverlayAa" in paint
    assert "DrawImageUnscaled(_aa" in board
    assert "Interval = 220" in main
    assert "Interval = 16" in main
    sched = main[main.find("void ScheduleAaTile") : main.find("void RequestAaTile")]
    assert "_aaFastTimer.Start()" not in sched
    assert "_aaTimer.Start()" in sched
    assert "--fast" in main
    req = main[main.find("void RequestAaTile") : main.find("string FacePng")]
    assert "ScaleFactorX <= 1.02f" not in req
    assert "if (_tileBusy)" in req
    assert "_tileBusy || _busy" not in req
    assert "AaCameraLive" in board
    assert "if (!fast && _board.AaCameraLive(dest))" in req
    wheel = board[board.find("void PcbImagePanel_MouseWheel") : board.find("void PcbImagePanel_Resize")]
    assert "Math.Pow(1.1" in wheel
    assert "600.0" in wheel
    assert "1.25f" not in wheel
    vis = board[board.find("void DrawBoardVis") : board.find("void OverlayAa")]
    assert "_aa != null" in vis
    assert "Scale / Math.Max(Ppm" in vis
    assert "ScaleFactorX > 1.02f" not in vis
    assert vis.find("_aa != null") < vis.find("g.DrawImage(_board")
    overlay = board[board.find("void OverlayAa") : board.find("void PaintAaFrame")]
    assert "_aaDest" not in overlay
    assert "DrawImageUnscaled(_aa, ax, ay)" in overlay
    assert "Math.Abs(_aaSx - ScaleFactorX)" not in overlay
    assert "ViewDx()" not in overlay
    panfn = board[board.find("bool PanByScrollWindow") : board.find("void DrawGdiHair")]
    assert "DrawImageUnscaled(_frame, sdx, sdy)" in panfn
    assert "_scratch" in panfn
    visb = board[board.find("public bool VisibleWorld") : board.find("public void SyncScrollSize")]
    assert "ScreenToWorld(0, 0" in visb
    assert "dest = new Size(cw, ch)" in visb
    assert "px/mm" in main
    fill = (root / "gerber_ocr" / "render.py").read_text(encoding="utf-8")
    assert 'joint="curve"' in fill or "joint='curve'" in fill
    assert "def _stroke_path" in fill
    assert "def _join_draw" in fill


def test_smtmes_aa_tile_is_client_1to1():
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    preview = (root / "gerber_ocr" / "winforms_preview.py").read_text(encoding="utf-8")
    tile = preview[preview.find("def write_aa_tile") :]
    parse = preview[preview.find("def _parse_job") : preview.find("def _emit_aa_stage")]
    assert "size=(dw, dh)" in tile
    assert "oy1 - sy / ppm" in tile
    assert "ox0 + sx / ppm" in tile
    assert "bounds_mm" in tile
    assert "dpi * 2" not in tile
    assert "dw * 2" not in tile
    assert "stage=aa-" in tile or "_emit_aa_stage" in tile
    assert "png-fallback" in tile
    assert "load_job_cache(cache)" in tile or "_load_job_cache_mem" in tile
    assert "if origin is None" not in tile
    assert "assemble_loaded_job" not in parse
    assert "run_pipeline" not in parse
    assert "full_masks=False" in parse
    assert "with_suffix(\".stage\")" in preview or 'with_suffix(".stage")' in preview
    fill = (root / "gerber_ocr" / "render.py").read_text(encoding="utf-8")
    body = fill[fill.find("def _fill_flash") : fill.find("def _stroke")]
    assert "rounded_rectangle" in body
    assert "polygon_poly" in body
    assert "max(rw, rh)" in body
    assert body.find("len(outline) >= 3") < body.find('kind == "R"')
    idx = fill[fill.find("def _index_window") : fill.find("def rasterize_layers")]
    assert "0.40" not in idx
    assert "qarea" not in idx
    layers = (root / "gerber_ocr" / "view_layers.py").read_text(encoding="utf-8")
    win = layers[layers.find("def compose_window") :]
    assert 'kw["skip_large_outlines"] = False' in win
    assert 'kw["draw_strokes"] = True' in win
    assert 'kw["fast"]' in win
    vec_start = win.find("if layer_vector_window")
    vec = win[vec_start : win.find("else:", vec_start)]
    assert "Image.NEAREST" not in vec
    assert "canvas.paste" in vec
    assert "fast=bool(fast)" in tile or "fast=bool(fast)" in preview
    assert '"--fast"' in preview or "'--fast'" in preview
    assert "FAST_FLASH_PX" in fill
    assert "FAST_STROKE_PX" in fill
    assert "MAX_DRAW_ITEMS" in fill
    rast = fill[fill.find("def rasterize_layers") : fill.find("def _is_large_outline")]
    assert "cap = MAX_DRAW_ITEMS if fast else None" in rast
    assert "dense = fast and" in rast


def test_smtmes_raster_apertures_match_pil_flash():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.render import rasterize_layers

    layer = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n"
        "%ADD10C,1.0*%\n%ADD11R,1.2X0.6*%\n%ADD12O,2.0X0.6*%\n%ADD13P,1.0X6*%\n"
        "D10*\nX0Y0D03*\nD11*\nX3000000Y0D03*\nD12*\nX7000000Y0D03*\n"
        "D13*\nX11000000Y0D03*\nM02*\n",
        path="apers.gbx",
    )
    img, _, _ = rasterize_layers(
        [layer], dpi=2540, pad_mm=0.0, bounds=(-0.7, -0.5, 12.0, 0.5), size=(1270, 100)
    )
    arr = np.array(img) > 40
    assert arr.any()

    def crop_mm(xmin, xmax):
        x0 = int(round((xmin + 0.7) * 100))
        x1 = int(round((xmax + 0.7) * 100))
        return arr[:, max(0, x0) : max(x0 + 1, x1)]

    circle = crop_mm(-0.55, 0.55)
    rect = crop_mm(2.35, 3.65)
    stadium = crop_mm(5.95, 8.05)
    hexagon = crop_mm(10.45, 11.55)
    assert circle.any() and rect.any() and stadium.any() and hexagon.any()

    def lit_bbox(m):
        ys, xs = np.where(m)
        return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)

    cw, ch = lit_bbox(circle)
    assert abs(cw - ch) <= 3
    sw, sh = lit_bbox(stadium)
    assert sw > sh * 2
    mid = stadium.shape[0] // 2
    # Parallel sides of a stadium stay wide; an AABB ellipse would already neck in.
    y = mid - 12
    stadium_w = int(stadium[y].sum()) if 0 <= y < stadium.shape[0] else 0
    ellipse_w = int(round(200.0 * np.sqrt(max(0.0, 1.0 - (12.0 / 30.0) ** 2))))
    assert stadium_w > ellipse_w + 8
    rw, rh = lit_bbox(rect)
    assert rw > rh
    hw, hh = lit_bbox(hexagon)
    assert hw > 70 and hh > 70
    # Hexagon is not a filled circle: columns away from center are shorter than the mid row.
    hx = hexagon.shape[1] // 2
    hy = hexagon.shape[0] // 2
    mid_h = int(hexagon[:, hx].sum()) if hexagon[:, hx].any() else 0
    edge_h = int(hexagon[:, max(0, hx - 28)].sum())
    assert mid_h > edge_h + 4


def test_notched_pour_zoom_is_vector_not_png_upsample(tmp_path):
    """User screenshot: magenta G36 pour NN-zoomed into giant stairs. Idle tile must redraw."""
    from gerber_ocr.winforms_preview import write_aa_tile, write_preview

    gbx = tmp_path / "notch.gbx"
    gbx.write_text(
        "%FSLAX26Y26*%\n%MOMM*%\nG36*\n"
        "X0Y0D02*\nX12000000Y0D01*\nX12000000Y8000000D01*\n"
        "X9000000Y8000000D01*\nX9000000Y5500000D01*\n"
        "X3000000Y5500000D01*\nX3000000Y8000000D01*\n"
        "X0Y8000000D01*\nX0Y0D01*\nG37*\nM02*\n",
        encoding="ascii",
    )
    png = tmp_path / "board.png"
    meta = write_preview(gbx, png)
    img = Image.open(png)
    pix = img.load()
    hits = [
        (x, y)
        for y in range(img.height)
        for x in range(img.width)
        if pix[x, y][0] > 40
    ]
    assert hits
    xs = [p[0] for p in hits]
    ys = [p[1] for p in hits]
    src = (
        float(min(xs)),
        float(min(ys)),
        float(max(xs) - min(xs) + 1),
        float(max(ys) - min(ys) + 1),
    )
    dest = (360, 240)
    vector = tmp_path / "vec.png"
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
    crop = img.crop(
        (
            int(src[0]),
            int(src[1]),
            int(src[0] + src[2]),
            int(src[1] + src[3]),
        )
    )
    nn = crop.resize(dest, Image.Resampling.NEAREST)
    vec_im = Image.open(vector).convert("RGB")
    nn_a = np.array(nn.convert("RGB"))
    vec_a = np.array(vec_im)
    assert vec_a.shape == nn_a.shape
    assert float(np.abs(vec_a.astype(np.int16) - nn_a.astype(np.int16)).mean()) > 2.5


def test_compose_window_keeps_large_copper_pour():
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.view_layers import ViewLayer, compose_window, layer_vector_window

    g = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\nG36*\n"
        "X0Y0D02*\nX12000000Y0D01*\nX12000000Y8000000D01*\n"
        "X0Y8000000D01*\nX0Y0D01*\nG37*\nM02*\n",
        path="pour.gtl",
    )
    vl = ViewLayer(
        "pour.gtl",
        "pour.gtl",
        "gerber",
        (210, 32, 120),
        parsed=g,
        view_kind="copper",
    )
    assert layer_vector_window(vl)
    img = compose_window([vl], (-0.5, -0.5, 12.5, 8.5), 254.0, size=(200, 120))
    arr = np.array(img)
    assert arr.max() > 80
    assert (arr[:, :, 0] > 80).sum() > 8000


def test_smtmes_fast_redraw_skips_subpixel_flashes():
    """smt-mes redraw(fast=True): skip pads with outer*scale < 2.5px."""
    from gerber_ocr.gerber import parse_gerber_text
    from gerber_ocr.render import FAST_FLASH_PX, rasterize_layers

    layer = parse_gerber_text(
        "%FSLAX26Y26*%\n%MOMM*%\n"
        "%ADD10C,1.0*%\n%ADD11C,0.05*%\n"
        "D10*\nX0Y0D03*\nD11*\nX3000000Y0D03*\nM02*\n",
        path="fast.gbx",
    )
    # 254 dpi → 10 px/mm. 1.0mm pad = 10px (kept), 0.05mm pad = 0.5px (skipped).
    full, _, ppm = rasterize_layers(
        [layer], dpi=254.0, pad_mm=0.0, bounds=(-1.0, -1.0, 4.0, 1.0), size=(50, 20), fast=False
    )
    fast, _, _ = rasterize_layers(
        [layer], dpi=254.0, pad_mm=0.0, bounds=(-1.0, -1.0, 4.0, 1.0), size=(50, 20), fast=True
    )
    assert abs(ppm - 10.0) < 1e-6
    assert FAST_FLASH_PX == 2.5
    full_a = np.array(full) > 20
    fast_a = np.array(fast) > 20
    assert full_a.any() and fast_a.any()
    assert int(full_a.sum()) > int(fast_a.sum())
    # Tiny pad around x=3mm should vanish in fast, remain in full.
    tiny_x = int(round((3.0 - (-1.0)) * ppm))
    assert full_a[:, max(0, tiny_x - 2) : tiny_x + 3].any()
    assert not fast_a[:, max(0, tiny_x - 2) : tiny_x + 3].any()

