"""从焊盘几何聚类出元件坐标与旋转角。"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from .gerber import GerberLayer, pad_features


@dataclass
class Component:
    x: float
    y: float
    rotation: float
    pad_count: int
    width: float
    height: float
    pads: list[tuple[float, float, float, float]] = field(default_factory=list)
    source: str = "paste"

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.pads]
        ys = [p[1] for p in self.pads]
        ws = [p[2] for p in self.pads]
        hs = [p[3] for p in self.pads]
        return (
            min(x - w / 2 for x, w in zip(xs, ws)),
            min(y - h / 2 for y, h in zip(ys, hs)),
            max(x + w / 2 for x, w in zip(xs, ws)),
            max(y + h / 2 for y, h in zip(ys, hs)),
        )


def _union_find(n: int):
    parent = list(range(n))
    rank = [0] * n

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if rank[ra] < rank[rb]:
            parent[ra] = rb
        elif rank[ra] > rank[rb]:
            parent[rb] = ra
        else:
            parent[rb] = ra
            rank[ra] += 1

    return find, union


def cluster_pads(
    pads: list[tuple[float, float, float, float]],
    *,
    similar_eps: float = 1.75,
    mixed_eps: float = 1.15,
) -> list[list[int]]:
    n = len(pads)
    if n == 0:
        return []
    find, union = _union_find(n)
    # 空间网格加速
    cell = 4.0
    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (x, y, _w, _h) in enumerate(pads):
        grid[(int(math.floor(x / cell)), int(math.floor(y / cell)))].append(i)
    for i, (xi, yi, wi, hi) in enumerate(pads):
        gx, gy = int(math.floor(xi / cell)), int(math.floor(yi / cell))
        ai = max(wi * hi, 1e-6)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if j <= i:
                        continue
                    xj, yj, wj, hj = pads[j]
                    dist = math.hypot(xi - xj, yi - yj)
                    if dist > 2.55:
                        continue
                    aj = max(wj * hj, 1e-6)
                    similar = (
                        min(wi, wj) / max(wi, wj) > 0.55
                        and min(hi, hj) / max(hi, hj) > 0.55
                    ) or (min(ai, aj) / max(ai, aj) > 0.45)
                    maxdim = max(wi, hi, wj, hj)
                    thresh = similar_eps
                    if similar:
                        thresh = max(similar_eps, min(2.45, maxdim * 1.12 + 0.28))
                    if dist <= (thresh if similar else mixed_eps):
                        union(i, j)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[find(i)].append(i)
    return list(groups.values())


def _rotation_deg(pads: list[tuple[float, float, float, float]]) -> float:
    if len(pads) == 1:
        w, h = pads[0][2], pads[0][3]
        return 90.0 if h > w * 1.15 else 0.0
    xs = [p[0] for p in pads]
    ys = [p[1] for p in pads]
    cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
    # 2 焊盘：连线方向
    if len(pads) == 2:
        ang = math.degrees(math.atan2(ys[1] - ys[0], xs[1] - xs[0]))
        ang = (ang + 360.0) % 180.0
        return 90.0 if 45.0 <= ang < 135.0 else 0.0
    # PCA 主轴
    varx = sum((x - cx) ** 2 for x in xs)
    vary = sum((y - cy) ** 2 for y in ys)
    cov = sum((x - cx) * (y - cy) for x, y in zip(xs, ys))
    if abs(cov) < 1e-9:
        return 90.0 if vary > varx else 0.0
    ang = 0.5 * math.degrees(math.atan2(2 * cov, varx - vary))
    ang = (ang + 360.0) % 180.0
    return 90.0 if 45.0 <= ang < 135.0 else 0.0


def _peel_discretes_from_ics(
    pads: list[tuple[float, float, float, float]],
    clusters: list[list[int]],
    *,
    gap: float = 1.7,
) -> list[list[int]]:
    """把粘进 QFP 的分立焊盘剥出来再聚类，给 C18S 一类丝印留元件。"""
    out: list[list[int]] = []
    leftover: list[int] = []
    for idxs in clusters:
        if len(idxs) < 12:
            out.append(idxs)
            continue
        thin_i = [i for i in idxs if min(pads[i][2], pads[i][3]) < 0.55]
        if len(thin_i) < 6:
            out.append(idxs)
            continue
        txs = [pads[i][0] for i in thin_i]
        tys = [pads[i][1] for i in thin_i]
        x0, x1, y0, y1 = min(txs), max(txs), min(tys), max(tys)
        core = list(thin_i)
        for i in idxs:
            if i in thin_i:
                continue
            x, y, _w, _h = pads[i]
            dx = max(x0 - x, 0.0, x - x1)
            dy = max(y0 - y, 0.0, y - y1)
            if math.hypot(dx, dy) > gap:
                leftover.append(i)
            else:
                core.append(i)
        out.append(core)
    if leftover:
        sub = [pads[i] for i in leftover]
        for grp in cluster_pads(sub):
            out.append([leftover[j] for j in grp])
    return out


def components_from_layers(
    layers: list[GerberLayer], source: str = "paste"
) -> list[Component]:
    pads: list[tuple[float, float, float, float]] = []
    for layer in layers:
        pads.extend(pad_features(layer))
    clusters = _peel_discretes_from_ics(pads, cluster_pads(pads))
    comps: list[Component] = []
    for idxs in clusters:
        group = [pads[i] for i in idxs]
        cx = sum(p[0] for p in group) / len(group)
        cy = sum(p[1] for p in group) / len(group)
        x0 = min(p[0] - p[2] / 2 for p in group)
        y0 = min(p[1] - p[3] / 2 for p in group)
        x1 = max(p[0] + p[2] / 2 for p in group)
        y1 = max(p[1] + p[3] / 2 for p in group)
        comps.append(
            Component(
                x=round(cx, 4),
                y=round(cy, 4),
                rotation=_rotation_deg(group),
                pad_count=len(group),
                width=round(x1 - x0, 4),
                height=round(y1 - y0, 4),
                pads=group,
                source=source,
            )
        )
    comps.sort(key=lambda c: (-c.y, c.x))
    return comps
