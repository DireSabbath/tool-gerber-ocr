"""Pad/footprint geometry: true flash outlines, OBB center, marquee hits."""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Callable, Sequence

Pad = tuple[float, float, float, float]
Poly = tuple[tuple[float, float], ...]

_SKIP_LAYER = ("cut", "outline", "profile", "board", "cutting", "gko", "border", "fiducial")

MIN_PAD_EDGE = 0.15
# Overlay AA must keep true aperture rings; 32 pts chopped thermals/macros into blobs.
PAD_OVERLAY_OUTLINE_MAX = 256
ELLIPSE_MIN_PTS = 12
ELLIPSE_RADIAL_TOL = 0.08
ELLIPSE_SPAN_FRAC = 0.75


@dataclass(frozen=True)
class LayerPrim:
    kind: str
    x: float
    y: float
    w: float
    h: float
    poly: Poly
    aper: str = ""

    @property
    def pad(self) -> Pad:
        return (self.x, self.y, self.w, self.h)


def _dedupe_ring(pts: list[tuple[float, float]]) -> Poly:
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return tuple(pts)


def ellipse_poly(cx: float, cy: float, hw: float, hh: float, n: int = 20) -> Poly:
    hw = max(hw, 0.03)
    hh = max(hh, 0.03)
    return tuple(
        (
            cx + hw * math.cos(2.0 * math.pi * i / n),
            cy + hh * math.sin(2.0 * math.pi * i / n),
        )
        for i in range(n)
    )


def polygon_poly(cx: float, cy: float, diameter: float, n: int = 6, rot_deg: float = 0.0) -> Poly:
    """Regular n-gon on the flash diameter (smt-mes / Gerber P)."""
    n = max(3, int(n))
    r = max(float(diameter), 0.05) / 2.0
    pts: list[tuple[float, float]] = []
    rad0 = math.radians(float(rot_deg) or 0.0)
    for i in range(n):
        ang = rad0 + 2.0 * math.pi * i / n
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return tuple(pts)


def obround_poly(cx: float, cy: float, w: float, h: float, n: int = 24) -> Poly:
    """Gerber O aperture: rectangle with semicircle caps (stadium), not an ellipse."""
    w, h = abs(float(w)), abs(float(h))
    if min(w, h) < 1e-9:
        return rect_poly(cx, cy, max(w, 0.05), max(h, 0.05))
    if abs(w - h) < 1e-6:
        return ellipse_poly(cx, cy, w / 2.0, h / 2.0, n=max(n, 16))
    n_cap = max(8, n // 2)
    pts: list[tuple[float, float]] = []
    if w >= h:
        r = h / 2.0
        dx = w / 2.0 - r
        for i in range(n_cap + 1):
            ang = -math.pi / 2.0 + math.pi * i / n_cap
            pts.append((cx + dx + r * math.cos(ang), cy + r * math.sin(ang)))
        for i in range(n_cap + 1):
            ang = math.pi / 2.0 + math.pi * i / n_cap
            pts.append((cx - dx + r * math.cos(ang), cy + r * math.sin(ang)))
    else:
        r = w / 2.0
        dy = h / 2.0 - r
        for i in range(n_cap + 1):
            ang = math.pi * i / n_cap
            pts.append((cx + r * math.cos(ang), cy + dy + r * math.sin(ang)))
        for i in range(n_cap + 1):
            ang = math.pi + math.pi * i / n_cap
            pts.append((cx + r * math.cos(ang), cy - dy + r * math.sin(ang)))
    return _dedupe_ring(pts)


def outline_is_ellipse(
    pts: Sequence[tuple[float, float]] | None,
    cx: float,
    cy: float,
    w: float,
    h: float,
    *,
    min_pts: int = ELLIPSE_MIN_PTS,
    tol: float = ELLIPSE_RADIAL_TOL,
    span_frac: float = ELLIPSE_SPAN_FRAC,
) -> bool:
    """True only when vertices sample the AABB ellipse (C/oval flash), not 8+ custom rings."""
    if pts is None or len(pts) < min_pts:
        return False
    hw = abs(float(w)) / 2.0
    hh = abs(float(h)) / 2.0
    if hw < 1e-9 or hh < 1e-9:
        return False
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    if (max(xs) - min(xs)) < span_frac * abs(float(w)):
        return False
    if (max(ys) - min(ys)) < span_frac * abs(float(h)):
        return False
    for x, y in zip(xs, ys):
        nx = (x - float(cx)) / hw
        ny = (y - float(cy)) / hh
        if abs(nx * nx + ny * ny - 1.0) > tol:
            return False
    return True


def overlay_draw_kind(prim) -> str:
    """Aperture class for .pads overlay: C/R/O/P/M/poly/path."""
    k = str(getattr(prim, "kind", "") or "").lower()
    if k == "path":
        return "path"
    if k == "poly":
        return "poly"
    aper = str(getattr(prim, "aper", "") or "").upper()
    if aper in ("C", "R", "O", "P", "M"):
        return aper
    return "M"


def should_aa_fill_prim(kind: str) -> bool:
    """Fill flashes; D01 strokes stay round-capped pens."""
    return str(kind or "").lower() not in ("path",)

def rect_poly(cx: float, cy: float, w: float, h: float) -> Poly:
    hw, hh = max(w, 0.05) / 2.0, max(h, 0.05) / 2.0
    return (
        (cx - hw, cy - hh),
        (cx + hw, cy - hh),
        (cx + hw, cy + hh),
        (cx - hw, cy + hh),
    )


def draw_poly(x0: float, y0: float, x1: float, y1: float, width: float) -> Poly:
    hw = max(float(width), 0.05) / 2.0
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return rect_poly(x0, y0, max(width, 0.05), max(width, 0.05))
    nx, ny = -dy / length * hw, dx / length * hw
    return (
        (x0 + nx, y0 + ny),
        (x1 + nx, y1 + ny),
        (x1 - nx, y1 - ny),
        (x0 - nx, y0 - ny),
    )


def flash_poly(flash) -> Poly:
    outline = getattr(flash, "outline", ()) or ()
    if len(outline) >= 3:
        pts = _dedupe_ring([(flash.x + dx, flash.y + dy) for dx, dy in outline])
        if len(pts) >= 3:
            return pts
    kind = str(getattr(flash, "kind", "C") or "C").upper()
    w = float(getattr(flash, "width", 0.0) or 0.0)
    h = float(getattr(flash, "height", 0.0) or w)
    if kind in ("R", "M"):
        return rect_poly(flash.x, flash.y, w, h)
    if kind == "O":
        return obround_poly(flash.x, flash.y, w, h)
    if kind == "P":
        n = 6
        hv = abs(h)
        if 3 <= hv <= 24 and abs(hv - round(hv)) < 1e-6:
            n = int(round(hv))
        return polygon_poly(flash.x, flash.y, max(abs(w), 0.05), n)
    return ellipse_poly(flash.x, flash.y, max(w, 0.05) / 2.0, max(h, 0.05) / 2.0)


def pad_poly(x: float, y: float, w: float, h: float) -> Poly:
    if min(w, h) > 1e-6 and max(w, h) / min(w, h) <= 1.25:
        return ellipse_poly(x, y, w / 2.0, h / 2.0)
    return rect_poly(x, y, w, h)


def pad_size_key(w: float, h: float, step: float = 0.05) -> tuple[float, float]:
    a, b = sorted((float(w), float(h)))
    return (round(round(a / step) * step, 3), round(round(b / step) * step, 3))


def pads_center_mean(pads: Sequence[Pad]) -> tuple[float, float] | None:
    """Centroid of pad centers (SMT-MES LED label), ignoring pad W/H."""
    n = len(pads)
    if n == 0:
        return None
    return (sum(float(p[0]) for p in pads) / n, sum(float(p[1]) for p in pads) / n)


def pads_main_angle(pads: Sequence[Pad]) -> float:
    """PCA of pad centers plus SMT-MES polarity 0/180/270 (no snap)."""
    n = len(pads)
    if n < 2:
        if n == 1:
            w, h = abs(float(pads[0][2])), abs(float(pads[0][3]))
            if abs(w - h) < 1e-6:
                return 0.0
            return 0.0 if w >= h else 90.0
        return 0.0
    cx = sum(float(p[0]) for p in pads) / n
    cy = sum(float(p[1]) for p in pads) / n
    sxx = syy = sxy = 0.0
    xmin = xmax = float(pads[0][0])
    ymin = ymax = float(pads[0][1])
    for x, y, _w, _h in pads:
        x, y = float(x), float(y)
        dx, dy = x - cx, y - cy
        sxx += dx * dx
        syy += dy * dy
        sxy += dx * dy
        xmin = min(xmin, x)
        xmax = max(xmax, x)
        ymin = min(ymin, y)
        ymax = max(ymax, y)
    denom = max(sxx, syy, 1e-12)
    if abs(sxx - syy) / denom < 0.2 and abs(sxy) < 0.2 * denom:
        ang = 0.0 if (xmax - xmin) >= (ymax - ymin) else 90.0
    else:
        ang = math.degrees(0.5 * math.atan2(2.0 * sxy, sxx - syy)) % 180.0
    obb_cx = (xmin + xmax) / 2.0
    obb_cy = (ymin + ymax) / 2.0
    a_main_pos = a_main_neg = a_perp_pos = a_perp_neg = 0.0
    a_tl_br = a_tr_bl = 0.0
    rad = math.radians(ang)
    ca, sa = math.cos(rad), math.sin(rad)
    scale = max(abs(xmax), abs(xmin), abs(ymax), abs(ymin), 1.0)
    proj_tol = scale * 1e-12
    for p in pads:
        x, y, w, h = float(p[0]), float(p[1]), float(p[2]), float(p[3])
        area = abs(w) * abs(h)
        dx, dy = x - cx, y - cy
        proj_main = dx * ca + dy * sa
        if proj_main > proj_tol:
            a_main_pos += area
        elif proj_main < -proj_tol:
            a_main_neg += area
        proj_perp = -dx * sa + dy * ca
        if proj_perp > proj_tol:
            a_perp_pos += area
        elif proj_perp < -proj_tol:
            a_perp_neg += area
        if n == 4:
            is_left = x < obb_cx
            is_top = y > obb_cy
            if (is_left and is_top) or ((not is_left) and (not is_top)):
                a_tl_br += area
            else:
                a_tr_bl += area
    offset = 0.0
    has_asymmetry = False
    if a_main_pos < a_main_neg:
        offset = 180.0
        has_asymmetry = True
    elif a_main_pos > a_main_neg:
        has_asymmetry = True
    elif a_perp_pos < a_perp_neg:
        offset = 180.0
        has_asymmetry = True
    elif a_perp_neg < a_perp_pos:
        has_asymmetry = True
    elif a_main_pos == a_main_neg and n == 4 and a_tl_br != a_tr_bl:
        offset = 180.0
        has_asymmetry = True
    if offset == 0.0 and not has_asymmetry:
        if abs(ang) > 10.0 and abs(ang - 90.0) > 10.0 and abs(ang - 180.0) > 10.0:
            offset = 180.0
    if offset:
        ang = (ang + 180.0) % 360.0
    return ang

def _extent_corners(pad: Pad, outline: Poly | None = None) -> list[tuple[float, float]]:
    if outline and len(outline) >= 3:
        return [(float(x), float(y)) for x, y in outline]
    x, y, w, h = float(pad[0]), float(pad[1]), float(pad[2]), float(pad[3])
    hw, hh = max(abs(w), 0.05) / 2.0, max(abs(h), 0.05) / 2.0
    return [
        (x - hw, y - hh),
        (x + hw, y - hh),
        (x + hw, y + hh),
        (x - hw, y + hh),
    ]


def pads_obb(
    pads: Sequence[Pad], outlines: Sequence[Poly | None] | None = None
) -> tuple[float, float, float, float, float]:
    """AABB center of pad extents; W/H = center span on PCA + 2*axial radius."""
    if not pads:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    if len(pads) == 1 and not (outlines and outlines[0] and len(outlines[0]) >= 3):
        x, y = float(pads[0][0]), float(pads[0][1])
        w, h = abs(float(pads[0][2])), abs(float(pads[0][3]))
        return x, y, max(w, 0.05), max(h, 0.05), pads_main_angle(pads)
    corners: list[tuple[float, float]] = []
    for i, pad in enumerate(pads):
        poly = None
        if outlines is not None and i < len(outlines):
            poly = outlines[i]
        corners.extend(_extent_corners(pad, poly))
    xmin = min(p[0] for p in corners)
    xmax = max(p[0] for p in corners)
    ymin = min(p[1] for p in corners)
    ymax = max(p[1] for p in corners)
    ang = pads_main_angle(pads)
    rad = math.radians(ang)
    c, s = math.cos(rad), math.sin(rad)
    ox = (xmin + xmax) / 2.0
    oy = (ymin + ymax) / 2.0
    xs = [(p[0] - ox) * c + (p[1] - oy) * s for p in corners]
    ys = [-(p[0] - ox) * s + (p[1] - oy) * c for p in corners]
    return (
        ox,
        oy,
        max(max(xs) - min(xs), 0.05),
        max(max(ys) - min(ys), 0.05),
        ang,
    )

def obb_corners(cx: float, cy: float, w: float, h: float, deg: float) -> Poly:
    hw, hh = w / 2.0, h / 2.0
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    local = ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    return tuple((cx + x * c - y * s, cy + x * s + y * c) for x, y in local)


def _pt_in_rect(x: float, y: float, xmin: float, ymin: float, xmax: float, ymax: float) -> bool:
    return xmin <= x <= xmax and ymin <= y <= ymax


def _orient(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_seg(ax: float, ay: float, bx: float, by: float, px: float, py: float) -> bool:
    return (
        min(ax, bx) - 1e-9 <= px <= max(ax, bx) + 1e-9
        and min(ay, by) - 1e-9 <= py <= max(ay, by) + 1e-9
    )


def _seg_hits(
    a: tuple[float, float],
    b: tuple[float, float],
    c: tuple[float, float],
    d: tuple[float, float],
) -> bool:
    o1 = _orient(*a, *b, *c)
    o2 = _orient(*a, *b, *d)
    o3 = _orient(*c, *d, *a)
    o4 = _orient(*c, *d, *b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True
    if abs(o1) < 1e-12 and _on_seg(*a, *b, *c):
        return True
    if abs(o2) < 1e-12 and _on_seg(*a, *b, *d):
        return True
    if abs(o3) < 1e-12 and _on_seg(*c, *d, *a):
        return True
    if abs(o4) < 1e-12 and _on_seg(*c, *d, *b):
        return True
    return False


def _pt_in_poly(x: float, y: float, pts: Sequence[tuple[float, float]]) -> bool:
    n = len(pts)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi:
            inside = not inside
        j = i
    return inside


def poly_hits_rect(
    pts: Sequence[tuple[float, float]],
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> bool:
    if not pts:
        return False
    if any(_pt_in_rect(x, y, xmin, ymin, xmax, ymax) for x, y in pts):
        return True
    if any(
        _pt_in_poly(px, py, pts)
        for px, py in (
            (xmin, ymin),
            (xmax, ymin),
            (xmax, ymax),
            (xmin, ymax),
        )
    ):
        return True
    box = (
        ((xmin, ymin), (xmax, ymin)),
        ((xmax, ymin), (xmax, ymax)),
        ((xmax, ymax), (xmin, ymax)),
        ((xmin, ymax), (xmin, ymin)),
    )
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for e0, e1 in box:
            if _seg_hits(a, b, e0, e1):
                return True
    return False


def pad_hits_rect(
    pad: Pad,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
    shape: Poly | None = None,
) -> bool:
    x, y, w, h = pad
    if _pt_in_rect(x, y, xmin, ymin, xmax, ymax):
        return True
    pts = shape if shape and len(shape) >= 3 else pad_poly(x, y, w, h)
    return poly_hits_rect(pts, xmin, ymin, xmax, ymax)


def prim_hits_rect(
    prim: LayerPrim,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> bool:
    """YuHua ObjectInSelectedRegion IsSpecialPad: BoundingBox ∩ marquee."""
    if prim.poly and len(prim.poly) >= 3:
        xs = [float(p[0]) for p in prim.poly]
        ys = [float(p[1]) for p in prim.poly]
        return min(xs) <= xmax and max(xs) >= xmin and min(ys) <= ymax and max(ys) >= ymin
    hw = abs(float(prim.w)) / 2.0
    hh = abs(float(prim.h)) / 2.0
    return (
        float(prim.x) - hw <= xmax
        and float(prim.x) + hw >= xmin
        and float(prim.y) - hh <= ymax
        and float(prim.y) + hh >= ymin
    )


def item_hits_marquee_mm(
    item,
    rect_mm: tuple[float, float, float, float],
    shape_at: Callable[[float, float, float], Poly | None] | None = None,
) -> bool:
    xmin, ymin, xmax, ymax = rect_mm
    pads = list(getattr(item, "pads", None) or ())
    if pads:
        for px, py, w, h in pads:
            shp = None
            if shape_at is not None:
                shp = shape_at(px, py, max(w, h, 0.8) * 0.9 + 0.45)
            if pad_hits_rect((px, py, w, h), xmin, ymin, xmax, ymax, shp):
                return True
        return _pt_in_rect(float(item.x), float(item.y), xmin, ymin, xmax, ymax)
    return _pt_in_rect(float(item.x), float(item.y), xmin, ymin, xmax, ymax)


def _layer_name(obj) -> str:
    return str(getattr(obj, "layer", "") or "").lower()


def _skip_layer_name(name: str) -> bool:
    low = name.lower()
    return any(k in low for k in _SKIP_LAYER)


def _large_region(width: float, height: float, npts: int) -> bool:
    if npts <= 8 and (width > 2.8 or height > 2.8):
        return True
    if width > 3.5 and height > 3.5:
        return True
    if (width > 4 and height < 0.4) or (height > 4 and width < 0.4):
        return True
    return False


def collect_layer_prims(layer, *, max_draw_mm: float = 8.0) -> list[LayerPrim]:
    """Selectable set on one Gerber layer: flash + poly + short path."""
    out: list[LayerPrim] = []
    for f in getattr(layer, "flashes", ()) or ():
        if _skip_layer_name(_layer_name(f)):
            continue
        pts = flash_poly(f)
        if len(pts) < 3:
            continue
        aper = str(getattr(f, "kind", "C") or "C").upper()
        if aper not in ("C", "R", "O", "P", "M"):
            aper = "M"
        out.append(
            LayerPrim(
                "flash",
                float(f.x),
                float(f.y),
                float(f.width),
                float(f.height),
                pts,
                aper,
            )
        )
    for r in getattr(layer, "regions", ()) or ():
        if str(getattr(r, "polarity", "D") or "D") != "D":
            continue
        if _skip_layer_name(_layer_name(r)):
            continue
        width = float(getattr(r, "width", 0.0) or 0.0)
        height = float(getattr(r, "height", 0.0) or 0.0)
        pts = _dedupe_ring(list(getattr(r, "points", ()) or ()))
        if _large_region(width, height, len(pts)):
            continue
        if width < 0.05 or height < 0.05 or len(pts) < 3:
            continue
        cx, cy = r.center
        out.append(LayerPrim("poly", float(cx), float(cy), width, height, pts))
    for d in getattr(layer, "draws", ()) or ():
        if str(getattr(d, "polarity", "D") or "D") != "D":
            continue
        length = float(getattr(d, "length", 0.0) or 0.0)
        width = float(getattr(d, "width", 0.0) or 0.0)
        if length > max_draw_mm or width < 0.05:
            continue
        if length < 0.05 and width < 0.08:
            continue
        cx, cy = d.center
        pts = draw_poly(d.x0, d.y0, d.x1, d.y1, width)
        out.append(LayerPrim("path", float(cx), float(cy), width, max(length, width), pts))
    return out


def cluster_by_eps(pads: Sequence[Pad], eps: float) -> list[list[int]]:
    n = len(pads)
    if n == 0:
        return []
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    cell = max(eps, 0.2)
    grid: dict[tuple[int, int], list[int]] = {}
    for i, (x, y, _w, _h) in enumerate(pads):
        grid.setdefault((int(math.floor(x / cell)), int(math.floor(y / cell))), []).append(i)
    span = max(1, int(math.ceil(eps / cell)))
    eps2 = eps * eps
    for i, (xi, yi, _w, _h) in enumerate(pads):
        gx, gy = int(math.floor(xi / cell)), int(math.floor(yi / cell))
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if j <= i:
                        continue
                    xj, yj, _wj, _hj = pads[j]
                    if (xi - xj) ** 2 + (yi - yj) ** 2 <= eps2:
                        union(i, j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def adaptive_eps(pads: Sequence[Pad], *, min_eps: float = 0.6, cap: float = 2.2) -> float:
    n = len(pads)
    if n < 2:
        return min_eps
    seconds: list[float] = []
    for i, (xi, yi, _w, _h) in enumerate(pads):
        best = 1e18
        second = 1e18
        for j, (xj, yj, _wj, _hj) in enumerate(pads):
            if i == j:
                continue
            d = math.hypot(xi - xj, yi - yj)
            if d < best:
                second = best
                best = d
            elif d < second:
                second = d
        if second < 1e17:
            seconds.append(second)
    if not seconds:
        return min_eps
    seconds.sort()
    med = seconds[len(seconds) // 2]
    return max(min_eps, min(cap, med * 1.3))


def _xy(pad: Pad) -> tuple[float, float]:
    return float(pad[0]), float(pad[1])


def _max_pairwise(pads: Sequence[Pad], idxs: Sequence[int]) -> float:
    md = 0.0
    pts = [_xy(pads[i]) for i in idxs]
    for a, (xa, ya) in enumerate(pts):
        for xb, yb in pts[a + 1 :]:
            d = math.hypot(xa - xb, ya - yb)
            if d > md:
                md = d
    return md


def _quad_side_spread(pads: Sequence[Pad], idxs: Sequence[int]) -> float:
    """Spread of the four shortest pairwise distances (square sides vs skinny mix)."""
    pts = [_xy(pads[i]) for i in idxs]
    ds: list[float] = []
    for a, (xa, ya) in enumerate(pts):
        for xb, yb in pts[a + 1 :]:
            ds.append(math.hypot(xa - xb, ya - yb))
    if len(ds) < 4:
        return 0.0
    ds.sort()
    return ds[3] - ds[0]


def _tightest_quad(pads: Sequence[Pad], pool: Sequence[int], threshold: float) -> list[int] | None:
    best: list[int] | None = None
    best_d: float | None = None
    best_spread: float | None = None
    for quad in itertools.combinations(pool, 4):
        md = _max_pairwise(pads, quad)
        if best_d is not None and md > best_d + 1e-9:
            continue
        spread = _quad_side_spread(pads, quad)
        if (
            best_d is None
            or md < best_d - 1e-9
            or (abs(md - best_d) <= 1e-9 and spread < (best_spread or 0.0))
        ):
            best, best_d, best_spread = list(quad), md, spread
    if best is None or best_d is None or best_d > threshold:
        return None
    return best


def _extract_quads_from(pads: Sequence[Pad], idxs: Sequence[int], threshold: float) -> list[list[int]]:
    pool = list(idxs)
    quads: list[list[int]] = []
    while len(pool) >= 4:
        hit = _tightest_quad(pads, pool, threshold)
        if hit is None:
            break
        quads.append(hit)
        rm = set(hit)
        pool = [i for i in pool if i not in rm]
    return quads


def led_dbscan(pads: Sequence[Pad]) -> tuple[float | None, list[list[int]]]:
    """Adaptive eps + DBSCAN min_samples=4 (SMT-MES _led_dbscan)."""
    n = len(pads)
    if n == 0:
        return None, []
    knn2: list[float] = []
    for i, (xi, yi, *_rest) in enumerate(pads):
        ds = []
        for j, (xj, yj, *_r2) in enumerate(pads):
            if i == j:
                continue
            ds.append(math.hypot(float(xi) - float(xj), float(yi) - float(yj)))
        ds.sort()
        if len(ds) >= 2:
            knn2.append(ds[1])
    if not knn2:
        return None, []
    knn2.sort()
    eps = max(knn2[len(knn2) // 2] * 1.3, 0.6)
    nbrs: list[set[int]] = [set() for _ in range(n)]
    for i in range(n):
        xi, yi = _xy(pads[i])
        for j in range(i + 1, n):
            xj, yj = _xy(pads[j])
            if math.hypot(xi - xj, yi - yj) <= eps:
                nbrs[i].add(j)
                nbrs[j].add(i)
    labels = [-1] * n
    clusters: list[list[int]] = []
    cid = 0
    for i in range(n):
        if labels[i] != -1:
            continue
        seeds = list(nbrs[i])
        if len(seeds) < 3:
            labels[i] = -2
            continue
        labels[i] = cid
        cluster = [i]
        queue = list(seeds)
        while queue:
            q = queue.pop()
            if labels[q] != -1 and labels[q] != -2:
                continue
            labels[q] = cid
            cluster.append(q)
            if len(nbrs[q]) >= 3:
                queue.extend(nbrs[q])
        clusters.append(cluster)
        cid += 1
    return eps, clusters


def _angular_segments(pads: Sequence[Pad], cluster: Sequence[int]) -> list[list[int]]:
    if len(cluster) < 2:
        return [list(cluster)]
    ccx = sum(float(pads[i][0]) for i in cluster) / len(cluster)
    ccy = sum(float(pads[i][1]) for i in cluster) / len(cluster)
    angs = sorted(
        ((math.degrees(math.atan2(float(pads[i][1]) - ccy, float(pads[i][0]) - ccx)) % 360.0, i) for i in cluster)
    )
    segs: list[list[int]] = []
    cur = [angs[0][1]]
    for k in range(1, len(angs)):
        gap = (angs[k][0] - angs[k - 1][0]) % 360.0
        if gap > 13.0:
            segs.append(cur)
            cur = [angs[k][1]]
        else:
            cur.append(angs[k][1])
    wrap = (angs[0][0] - angs[-1][0]) % 360.0
    if len(segs) > 0:
        if wrap > 13.0:
            segs.append(cur)
        else:
            segs[0] = cur + segs[0]
    else:
        segs = [cur]
    return segs


def led_collect_quads(
    pads: Sequence[Pad], eps: float, dbscan_clusters: Sequence[Sequence[int]]
) -> list[list[int]]:
    """Collect 4-pad lamp groups from DBSCAN clusters (SMT-MES _led_collect_quads)."""
    led_quads: list[list[int]] = []
    for cluster in dbscan_clusters:
        sz = len(cluster)
        if sz == 4:
            led_quads.append(list(cluster))
            continue
        if 5 <= sz <= 9:
            pool = list(cluster)
            while len(pool) >= 4:
                hit = _tightest_quad(pads, pool, 2.0 * eps)
                if hit is None:
                    break
                led_quads.append(hit)
                rm = set(hit)
                pool = [i for i in pool if i not in rm]
            continue
        if 10 <= sz <= 60:
            used_ring: set[int] = set()
            for seg in _angular_segments(pads, cluster):
                if len(seg) == 4:
                    led_quads.append(list(seg))
                    used_ring.update(seg)
                elif 5 <= len(seg) <= 12:
                    pool = list(seg)
                    while len(pool) >= 4:
                        hit = _tightest_quad(pads, pool, 2.0 * eps)
                        if hit is None:
                            break
                        led_quads.append(hit)
                        used_ring.update(hit)
                        rm = set(hit)
                        pool = [i for i in pool if i not in rm]
            leftover = [i for i in cluster if i not in used_ring]
            more = _extract_quads_from(pads, leftover, 0.65 * eps)
            led_quads.extend(more)
            used_ring.update(i for q in more for i in q)
            rest = [i for i in cluster if i not in used_ring]
            led_quads.extend(_extract_quads_from(pads, rest, 2.0 * eps))
    taken = {i for q in led_quads for i in q}
    n = len(pads)
    in_cluster: set[int] = set()
    noise: list[int] = []
    for c in dbscan_clusters:
        in_cluster.update(c)
        if len(c) < 4:
            noise.extend(c)
        elif len(c) >= 10:
            noise.extend(i for i in c if i not in taken)
    noise.extend(i for i in range(n) if i not in in_cluster)
    noise = [i for i in dict.fromkeys(noise) if i not in taken]
    if len(noise) >= 4:
        pairs: list[tuple[int, int, float]] = []
        for a in range(len(noise)):
            ia = noise[a]
            xa, ya = _xy(pads[ia])
            for b in range(a + 1, len(noise)):
                jb = noise[b]
                xb, yb = _xy(pads[jb])
                d = math.hypot(xa - xb, ya - yb)
                if d <= eps:
                    pairs.append((ia, jb, d))
        pairs.sort(key=lambda t: t[2])
        used: set[int] = set()
        max_inter = 2.0 * eps
        for ia, (i1, j1, _d1) in enumerate(pairs):
            if i1 in used or j1 in used:
                continue
            for i2, j2, _d2 in pairs[ia + 1 :]:
                if i2 in used or j2 in used:
                    continue
                if i2 in (i1, j1) or j2 in (i1, j1):
                    continue
                pids = [i1, j1, i2, j2]
                if _max_pairwise(pads, pids) <= max_inter:
                    led_quads.append(pids)
                    used.update(pids)
                    break
    # drop duplicate / overlapping later quads (ring greedy may re-add)
    out: list[list[int]] = []
    seen: set[int] = set()
    for q in led_quads:
        if any(i in seen for i in q):
            continue
        out.append(list(q))
        seen.update(q)
    return out


def cluster_lamp_quads(pads: Sequence[Pad]) -> list[list[int]]:
    """4-pad lamp groups: SMT-MES DBSCAN + C(m,4) / greedy / 2+2 merge."""
    if len(pads) < 4:
        return []
    eps, clusters = led_dbscan(pads)
    if eps is None:
        return []
    return led_collect_quads(pads, eps, clusters)


def isolated_pad_indices(pads: Sequence[Pad]) -> list[int]:
    """Pads not in a 4-pad lamp group and not in a dense cluster (>=10)."""
    if not pads:
        return []
    eps, clusters = led_dbscan(pads)
    if eps is None:
        return list(range(len(pads)))
    quads = led_collect_quads(pads, eps, clusters)
    taken: set[int] = set()
    for q in quads:
        taken.update(q)
    for c in clusters:
        if len(c) >= 10:
            taken.update(c)
    return [i for i in range(len(pads)) if i not in taken]


def same_pad_wh(a: Pad, b: Pad, tol: float = 0.001) -> bool:
    """Unordered W/H match (SMT-MES _same_pad_size for R/O)."""
    w1, h1 = abs(float(a[2])), abs(float(a[3]))
    w2, h2 = abs(float(b[2])), abs(float(b[3]))
    return (abs(w1 - w2) <= tol and abs(h1 - h2) <= tol) or (
        abs(w1 - h2) <= tol and abs(h1 - w2) <= tol
    )


def pad_shape_fingerprint(pads: Sequence[Pad]) -> list[tuple[float, float]]:
    """Centroid-normalized pad centers (SMT-MES _pad_shape_fingerprint)."""
    n = len(pads)
    if n == 0:
        return []
    cx = sum(float(p[0]) for p in pads) / n
    cy = sum(float(p[1]) for p in pads) / n
    return [(float(p[0]) - cx, float(p[1]) - cy) for p in pads]


def sort_pts(pts: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    return sorted(((round(float(x), 3), round(float(y), 3)) for x, y in pts))


def match_pad_rotation(
    pads1: Sequence[Pad], pads2: Sequence[Pad], *, tol: float = 0.05
) -> float | None:
    """Rotation-invariant shape match; mirror returns None (SMT-MES _match_pad_rotation)."""
    if len(pads1) != len(pads2):
        return None
    n = len(pads1)
    if n <= 1:
        return 0.0
    a = sort_pts(pad_shape_fingerprint(pads1))
    b = sort_pts(pad_shape_fingerprint(pads2))
    if all(math.hypot(a[i][0] - b[i][0], a[i][1] - b[i][1]) < tol for i in range(n)):
        return 0.0
    ax0, ay0 = a[0]
    r0 = math.hypot(ax0, ay0)
    for j in range(n):
        bx, by = b[j]
        if abs(math.hypot(bx, by) - r0) > tol:
            continue
        th = math.atan2(by, bx) - math.atan2(ay0, ax0)
        ca, sa = math.cos(th), math.sin(th)
        rb = [(p[0] * ca + p[1] * sa, -p[0] * sa + p[1] * ca) for p in b]
        rbs = sort_pts(rb)
        if all(math.hypot(a[i][0] - rbs[i][0], a[i][1] - rbs[i][1]) < tol for i in range(n)):
            return 0.0
    return None


def group_same_size(
    pads: Sequence[Pad],
    n: int,
    seed: Pad | None = None,
    *,
    tol: float = 0.001,
    template: Sequence[Pad] | None = None,
) -> list[list[int]]:
    """Same-size filter then every-N spatial groups (SMT-MES extract_same_size_pads)."""
    if n <= 0 or not pads:
        return []
    idxs = list(range(len(pads)))
    if seed is not None:
        idxs = [i for i in idxs if same_pad_wh(pads[i], seed, tol)]
    if n == 1:
        return [[i] for i in idxs]
    pool = list(idxs)
    groups: list[list[int]] = []
    while len(pool) >= n:
        seed_i = pool[0]
        rest = pool[1:]
        rest.sort(
            key=lambda j: math.hypot(
                float(pads[seed_i][0]) - float(pads[j][0]),
                float(pads[seed_i][1]) - float(pads[j][1]),
            )
        )
        take = rest[: n - 1]
        groups.append([seed_i] + take)
        used = {seed_i, *take}
        pool = [j for j in pool if j not in used]
    if template is not None and len(template) == n:
        groups = [
            g
            for g in groups
            if match_pad_rotation(template, [pads[i] for i in g], tol=max(tol, 0.05)) is not None
        ]
    return groups

def _layer_role(ly) -> str:
    vk = str(getattr(ly, "view_kind", "") or "").lower()
    k = str(getattr(ly, "kind", "") or "").lower()
    for role in ("paste", "mask", "copper", "silk", "outline", "coord"):
        if vk == role or k == role:
            return role
    return vk or k or "unknown"


def pad_overlay_prims(layer, *, skip_path: bool = False) -> list[LayerPrim]:
    """Graphic overlay pads: flash/poly, skip thin fragments (SMT-MES _led_collect_pads)."""
    out: list[LayerPrim] = []
    for prim in collect_layer_prims(layer):
        if skip_path and prim.kind == "path":
            continue
        if min(abs(float(prim.w)), abs(float(prim.h))) < MIN_PAD_EDGE:
            continue
        out.append(prim)
    return out


def pads_from_view_layers(layers, *, layer_name: str = "", skip_path: bool = False):
    """Collect flash/poly pads from preview job-cache layers (SMT-MES _layer_prims)."""
    pads: list[Pad] = []
    outlines: list[Poly] = []
    name = str(layer_name or "").strip()
    vis = [L for L in (layers or []) if getattr(L, "parsed", None) is not None]
    if name:
        vis = [L for L in vis if str(getattr(L, "name", "") or "") == name]
    else:
        vis = [L for L in vis if getattr(L, "visible", True)]
        vis = [L for L in vis if _layer_role(L) not in ("outline", "silk", "coord")]
        if any(_layer_role(L) == "paste" for L in vis):
            vis = [L for L in vis if _layer_role(L) == "paste"]
    for layer in vis:
        parsed = getattr(layer, "parsed", None)
        if parsed is None:
            continue
        for prim in collect_layer_prims(parsed):
            if skip_path and prim.kind == "path":
                continue
            if min(abs(float(prim.w)), abs(float(prim.h))) < MIN_PAD_EDGE:
                continue
            pads.append(prim.pad)
            outlines.append(prim.poly)
    return pads, outlines
