"""把 Gerber 矢量栅格化为位图，供 OCR 与预览。"""

from __future__ import annotations

from PIL import Image, ImageDraw

from .gerber import Draw, Flash, GerberLayer, Region, union_bounds


def mm_to_px(
    x: float,
    y: float,
    origin: tuple[float, float, float, float],
    ppm: float,
    height: int,
) -> tuple[float, float]:
    xmin, ymin, _, _ = origin
    return (x - xmin) * ppm, height - 1 - (y - ymin) * ppm


def rasterize_layers(
    layers: list[GerberLayer],
    *,
    dpi: int = 400,
    pad_mm: float = 1.0,
    bg: int = 0,
    fg: int = 255,
    bounds: tuple[float, float, float, float] | None = None,
    skip_large_outlines: bool = False,
    draw_strokes: bool = True,
    max_stroke_mm: float = 22.0,
    skip_filled_regions: bool = False,
) -> tuple[Image.Image, tuple[float, float, float, float], float]:
    if not layers:
        img = Image.new("L", (8, 8), bg)
        return img, (0, 0, 0, 0), dpi / 25.4
    if bounds is None:
        bounds = union_bounds(layers)
    xmin, ymin, xmax, ymax = bounds
    xmin -= pad_mm
    ymin -= pad_mm
    xmax += pad_mm
    ymax += pad_mm
    ppm = dpi / 25.4
    w = max(8, int((xmax - xmin) * ppm) + 1)
    h = max(8, int((ymax - ymin) * ppm) + 1)
    img = Image.new("L", (w, h), bg)
    draw = ImageDraw.Draw(img)
    origin = (xmin, ymin, xmax, ymax)

    def to_px(pt: tuple[float, float]) -> tuple[float, float]:
        return mm_to_px(pt[0], pt[1], origin, ppm, h)

    def visible(x: float, y: float, rad: float = 0.0) -> bool:
        return (xmin - rad <= x <= xmax + rad) and (ymin - rad <= y <= ymax + rad)

    for layer in layers:
        if not skip_filled_regions:
            dark_regions = [r for r in layer.regions if r.polarity == "D"]
            clear_regions = [r for r in layer.regions if r.polarity == "C"]
            for r in dark_regions:
                if skip_large_outlines and _is_large_outline(r):
                    continue
                cx, cy = r.center
                if not visible(cx, cy, max(r.width, r.height)):
                    continue
                _fill_region(draw, r, to_px, fg)
            for r in clear_regions:
                cx, cy = r.center
                if not visible(cx, cy, max(r.width, r.height)):
                    continue
                _fill_region(draw, r, to_px, bg)
            for f in layer.flashes:
                if not visible(f.x, f.y, max(f.width, f.height)):
                    continue
                _fill_flash(draw, f, to_px, ppm, fg)
        if draw_strokes:
            for s in getattr(layer, "draws", ()) or ():
                if skip_large_outlines and s.length > max_stroke_mm:
                    continue
                rad = max(s.width, 0.5)
                if not (visible(s.x0, s.y0, rad) or visible(s.x1, s.y1, rad)):
                    continue
                _stroke(draw, s, to_px, ppm, fg if s.polarity != "C" else bg)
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
    cx, cy = to_px((f.x, f.y))
    rw = f.width * ppm / 2.0
    rh = f.height * ppm / 2.0
    box = [cx - rw, cy - rh, cx + rw, cy + rh]
    outline = getattr(f, "outline", ()) or ()
    if len(outline) >= 3:
        pts = [to_px((f.x + dx, f.y + dy)) for dx, dy in outline]
        draw.polygon(pts, fill=fill)
        return
    kind = f.kind.upper()
    if kind in ("R", "M"):
        draw.rectangle(box, fill=fill)
    else:
        draw.ellipse(box, fill=fill)


def _stroke(
    draw: ImageDraw.ImageDraw, s: Draw, to_px, ppm: float, fill: int
) -> None:
    p0 = to_px((s.x0, s.y0))
    p1 = to_px((s.x1, s.y1))
    width = max(1, int(round(s.width * ppm)))
    draw.line([p0, p1], fill=fill, width=width)
    if width >= 2:
        r = width / 2
        draw.ellipse([p0[0] - r, p0[1] - r, p0[0] + r, p0[1] + r], fill=fill)
        draw.ellipse([p1[0] - r, p1[1] - r, p1[0] + r, p1[1] + r], fill=fill)
