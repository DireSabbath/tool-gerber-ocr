"""Pad/footprint geometry: true flash outlines, OBB center, marquee hits."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

Pad = tuple[float, float, float, float]
Poly = tuple[tuple[float, float], ...]

_SKIP_LAYER = ("cut", "outline", "profile", "board", "cutting", "gko", "border", "fiducial")


@dataclass(frozen=True)
class LayerPrim:
    kind: str
    x: float
    y: float
    w: float
    h: float
    poly: Poly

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
    return ellipse_poly(flash.x, flash.y, max(w, 0.05) / 2.0, max(h, 0.05) / 2.0)


def pad_poly(x: float, y: float, w: float, h: float) -> Poly:
    if min(w, h) > 1e-6 and max(w, h) / min(w, h) <= 1.25:
        return ellipse_poly(x, y, w / 2.0, h / 2.0)
    return rect_poly(x, y, w, h)


def pad_size_key(w: float, h: float, step: float = 0.05) -> tuple[float, float]:
    a, b = sorted((float(w), float(h)))
    return (round(round(a / step) * step, 3), round(round(b / step) * step, 3))


def pads_obb(pads: Sequence[Pad]) -> tuple[float, float, float, float, float]:
    """Center/size/angle of the pad-inclusive oriented box (not centroid)."""
    corners: list[tuple[float, float]] = []
    for x, y, w, h in pads:
        hw, hh = max(float(w), 0.05) / 2.0, max(float(h), 0.05) / 2.0
        corners.extend(
            (
                (x - hw, y - hh),
                (x + hw, y - hh),
                (x + hw, y + hh),
                (x - hw, y + hh),
            )
        )
    if not corners:
        return 0.0, 0.0, 0.0, 0.0, 0.0
    cx = sum(p[0] for p in corners) / len(corners)
    cy = sum(p[1] for p in corners) / len(corners)
    varx = sum((p[0] - cx) ** 2 for p in corners)
    vary = sum((p[1] - cy) ** 2 for p in corners)
    cov = sum((p[0] - cx) * (p[1] - cy) for p in corners)
    ang = 0.5 * math.atan2(2.0 * cov, varx - vary) if abs(varx - vary) + abs(cov) > 1e-12 else 0.0
    c, s = math.cos(ang), math.sin(ang)
    xs = [(p[0] - cx) * c + (p[1] - cy) * s for p in corners]
    ys = [-(p[0] - cx) * s + (p[1] - cy) * c for p in corners]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    ox = (minx + maxx) / 2.0
    oy = (miny + maxy) / 2.0
    wx = cx + ox * c - oy * s
    wy = cy + ox * s + oy * c
    return wx, wy, max(maxx - minx, 0.05), max(maxy - miny, 0.05), math.degrees(ang)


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
    if prim.kind == "path":
        return _pt_in_rect(prim.x, prim.y, xmin, ymin, xmax, ymax)
    return pad_hits_rect(prim.pad, xmin, ymin, xmax, ymax, prim.poly)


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
        out.append(
            LayerPrim("flash", float(f.x), float(f.y), float(f.width), float(f.height), pts)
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


def cluster_lamp_quads(pads: Sequence[Pad]) -> list[list[int]]:
    """4-pad lamp groups: adaptive eps, keep clusters of exactly 4, skip dense blobs."""
    if len(pads) < 4:
        return []
    eps = adaptive_eps(pads)
    groups = cluster_by_eps(pads, eps)
    quads: list[list[int]] = []
    for idxs in groups:
        if len(idxs) != 4:
            continue
        xs = [pads[i][0] for i in idxs]
        ys = [pads[i][1] for i in idxs]
        if max(xs) - min(xs) > 4.5 or max(ys) - min(ys) > 4.5:
            continue
        quads.append(idxs)
    return quads


def isolated_pad_indices(pads: Sequence[Pad]) -> list[int]:
    if not pads:
        return []
    eps = max(adaptive_eps(pads, min_eps=0.8, cap=3.0), 0.8)
    groups = cluster_by_eps(pads, eps)
    hits: list[int] = []
    for idxs in groups:
        if len(idxs) == 1:
            hits.append(idxs[0])
        elif len(idxs) >= 10:
            continue
    return hits


def group_same_size(pads: Sequence[Pad], n: int) -> list[list[int]]:
    if n <= 0 or not pads:
        return []
    if n == 1:
        return [[i] for i in range(len(pads))]
    remaining = set(range(len(pads)))
    groups: list[list[int]] = []
    while len(remaining) >= n:
        i = min(remaining, key=lambda k: (pads[k][1], pads[k][0]))
        remaining.remove(i)
        others = sorted(
            remaining,
            key=lambda j: math.hypot(pads[i][0] - pads[j][0], pads[i][1] - pads[j][1]),
        )
        pick = others[: n - 1]
        for j in pick:
            remaining.remove(j)
        groups.append([i] + pick)
    return groups
