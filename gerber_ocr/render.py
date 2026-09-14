"""把 Gerber 矢量栅格化为位图，供 OCR 与预览。"""

from __future__ import annotations

from PIL import Image, ImageDraw

from .gerber import (
    Draw,
    Flash,
    GerberLayer,
    Region,
    query_geom_ids,
    union_bounds,
)
from .pad_geom import polygon_poly


def mm_to_px(
    x: float,
    y: float,
    origin: tuple[float, float, float, float],
    ppm: float,
    height: int,
) -> tuple[float, float]:
    xmin, ymin, _, _ = origin
    return (x - xmin) * ppm, height - 1 - (y - ymin) * ppm


def _aabb_hit(x0: float, y0: float, x1: float, y1: float, rad: float,
              xmin: float, ymin: float, xmax: float, ymax: float) -> bool:
    return not (
        max(x0, x1) + rad < xmin
        or min(x0, x1) - rad > xmax
        or max(y0, y1) + rad < ymin
        or min(y0, y1) - rad > ymax
    )


def _index_window(
    layer: GerberLayer,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> tuple[list | None, list | None, list | None]:
    n_f = len(layer.flashes)
    n_d = len(getattr(layer, "draws", ()) or ())
    n_r = len(layer.regions)
    if (n_f + n_d + n_r) < 400:
        return None, None, None
    idx = layer.ensure_geom_index()
    pad = 1.25
    qx0, qy0, qx1, qy1 = xmin - pad, ymin - pad, xmax + pad, ymax + pad
    flashes = query_geom_ids(idx.flashes, n_f, qx0, qy0, qx1, qy1, idx.cell)
    draws = query_geom_ids(idx.draws, n_d, qx0, qy0, qx1, qy1, idx.cell)
    regions = query_geom_ids(idx.regions, n_r, qx0, qy0, qx1, qy1, idx.cell)
    return flashes, draws, regions


# smt-mes redraw(fast=True): skip pads with outer*scale < 2.5px, paths < 1.3px.
# Fast LOD also drops dense paths < 0.5px and caps at MAX_DRAW_ITEMS.
# GerView idle/import draws every primitive (no cap, no dense drop).
FAST_FLASH_PX = 2.5
FAST_STROKE_PX = 1.3
DENSE_STROKE_PX = 0.5
DENSE_PRIMS = 3000
MAX_DRAW_ITEMS = 20000


def rasterize_layers(
    layers: list[GerberLayer],
    *,
    dpi: float = 400,
    pad_mm: float = 1.0,
    bg: int = 0,
    fg: int = 255,
    bounds: tuple[float, float, float, float] | None = None,
    skip_large_outlines: bool = False,
    draw_strokes: bool = True,
    max_stroke_mm: float = 22.0,
    skip_filled_regions: bool = False,
    size: tuple[int, int] | None = None,
    fast: bool = False,
) -> tuple[Image.Image, tuple[float, float, float, float], float]:
    if not layers:
        img = Image.new("L", (8, 8), bg)
        return img, (0, 0, 0, 0), float(dpi) / 25.4
    if bounds is None:
        bounds = union_bounds(layers)
    xmin, ymin, xmax, ymax = bounds
    xmin -= pad_mm
    ymin -= pad_mm
    xmax += pad_mm
    ymax += pad_mm
    ppm = float(dpi) / 25.4
    if size is not None:
        w = max(1, int(size[0]))
        h = max(1, int(size[1]))
    else:
        w = max(8, int((xmax - xmin) * ppm) + 1)
        h = max(8, int((ymax - ymin) * ppm) + 1)
    img = Image.new("L", (w, h), bg)
    draw = ImageDraw.Draw(img)
    origin = (xmin, ymin, xmax, ymax)

    def to_px(pt: tuple[float, float]) -> tuple[float, float]:
        return mm_to_px(pt[0], pt[1], origin, ppm, h)

    def visible(x: float, y: float, rad: float = 0.0) -> bool:
        return (xmin - rad <= x <= xmax + rad) and (ymin - rad <= y <= ymax + rad)

    drawn = 0
    cap = MAX_DRAW_ITEMS if fast else None

    def hit_cap() -> bool:
        return cap is not None and drawn >= cap

    for layer in layers:
        if hit_cap():
            break
        flash_ids, draw_ids, region_ids = _index_window(layer, xmin, ymin, xmax, ymax)
        flashes = [layer.flashes[i] for i in flash_ids] if flash_ids is not None else list(layer.flashes)
        regions = [layer.regions[i] for i in region_ids] if region_ids is not None else list(layer.regions)
        raw_draws = getattr(layer, "draws", ()) or ()
        # Keep gerber order so consecutive D01 segments chain like smt-mes paths.
        draws = (
            [raw_draws[i] for i in sorted(draw_ids)]
            if draw_ids is not None
            else list(raw_draws)
        )
        dense = fast and (len(flashes) + len(draws) + len(regions)) > DENSE_PRIMS
        if not skip_filled_regions:
            dark_regions = []
            clear_regions = []
            for r in regions:
                if r.polarity == "D":
                    dark_regions.append(r)
                elif r.polarity == "C":
                    clear_regions.append(r)
            for r in dark_regions:
                if hit_cap():
                    break
                if skip_large_outlines and _is_large_outline(r):
                    continue
                cx, cy = r.center
                if not visible(cx, cy, max(r.width, r.height)):
                    continue
                _fill_region(draw, r, to_px, fg)
                drawn += 1
            for r in clear_regions:
                if hit_cap():
                    break
                cx, cy = r.center
                if not visible(cx, cy, max(r.width, r.height)):
                    continue
                _fill_region(draw, r, to_px, bg)
                drawn += 1
            for f in flashes:
                if hit_cap():
                    break
                outer = max(abs(f.width), abs(f.height))
                if not visible(f.x, f.y, outer):
                    continue
                if fast and outer * ppm < FAST_FLASH_PX:
                    continue
                _fill_flash(draw, f, to_px, ppm, fg)
                drawn += 1
        if draw_strokes:
            i = 0
            n = len(draws)
            while i < n:
                if hit_cap():
                    break
                s0 = draws[i]
                chain = [s0]
                j = i + 1
                while j < n and _join_draw(chain[-1], draws[j]):
                    chain.append(draws[j])
                    j += 1
                i = j
                if skip_large_outlines and any(s.length > max_stroke_mm for s in chain):
                    continue
                rad = max(s0.width, 0.5)
                if not any(
                    _aabb_hit(s.x0, s.y0, s.x1, s.y1, rad, xmin, ymin, xmax, ymax)
                    for s in chain
                ):
                    continue
                stroke_px = abs(s0.width) * ppm
                if dense and stroke_px < DENSE_STROKE_PX:
                    continue
                if fast and stroke_px < FAST_STROKE_PX:
                    continue
                _stroke_path(
                    draw, chain, to_px, ppm, fg if s0.polarity != "C" else bg
                )
                drawn += 1
    return img, origin, ppm


def _is_large_outline(r: Region) -> bool:
    if len(r.points) <= 8 and (r.width > 2.8 or r.height > 2.8):
        return True
    if r.width > 3.5 and r.height > 3.5:
        return True
    if (r.width > 4 and r.height < 0.4) or (r.height > 4 and r.width < 0.4):
        return True
    return False


def _fill_region(draw: ImageDraw.ImageDraw, r: Region, to_px, fill: int) -> None:
    if len(r.points) < 3:
        return
    pts = [to_px(p) for p in r.points]
    draw.polygon(pts, fill=fill)


def _fill_flash(
    draw: ImageDraw.ImageDraw, f: Flash, to_px, ppm: float, fill: int
) -> None:
    """smt-mes `_pil_flash`: outline polygon first, else R/O/P/C primitives."""
    outline = getattr(f, "outline", ()) or ()
    if len(outline) >= 3:
        pts = [to_px((f.x + dx, f.y + dy)) for dx, dy in outline]
        if len(pts) >= 3:
            draw.polygon(pts, fill=fill)
            return
    cx, cy = to_px((f.x, f.y))
    rw = f.width * ppm / 2.0
    rh = f.height * ppm / 2.0
    box = [cx - rw, cy - rh, cx + rw, cy + rh]
    kind = str(f.kind or "C").upper()
    if kind == "R":
        draw.rectangle(box, fill=fill)
        return
    if kind == "O":
        draw.rounded_rectangle(box, radius=min(rw, rh), fill=fill)
        return
    if kind == "P":
        dia = max(abs(f.width), abs(f.height), 0.05)
        pts = [to_px(p) for p in polygon_poly(f.x, f.y, dia, 6)]
        if len(pts) >= 3:
            draw.polygon(pts, fill=fill)
        return
    if kind == "C":
        r = max(rw, rh)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)
        return
    if kind in ("M",):
        draw.rectangle(box, fill=fill)
        return
    r = max(rw, rh)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill)


def _join_draw(a: Draw, b: Draw, eps: float = 1e-6) -> bool:
    return (
        a.polarity == b.polarity
        and abs(a.width - b.width) < 1e-9
        and abs(a.x1 - b.x0) < eps
        and abs(a.y1 - b.y0) < eps
    )


def _stroke(
    draw: ImageDraw.ImageDraw, s: Draw, to_px, ppm: float, fill: int
) -> None:
    _stroke_path(draw, [s], to_px, ppm, fill)


def _stroke_path(
    draw: ImageDraw.ImageDraw, chain: list[Draw], to_px, ppm: float, fill: int
) -> None:
    """smt-mes path: one PIL line(..., joint='curve'); 1px has joint=None."""
    if not chain:
        return
    pts = [to_px((chain[0].x0, chain[0].y0))]
    pts.extend(to_px((s.x1, s.y1)) for s in chain)
    width = max(1, int(round(abs(chain[0].width) * ppm)))
    if width <= 1:
        draw.line(pts, fill=fill, width=1, joint=None)
        return
    draw.line(pts, fill=fill, width=width, joint="curve")
    r = width / 2.0
    p0, p1 = pts[0], pts[-1]
    draw.ellipse([p0[0] - r, p0[1] - r, p0[0] + r, p0[1] + r], fill=fill)
    draw.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=fill)
