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


def _roundish(p: tuple[float, float, float, float]) -> bool:
    w, h = p[2], p[3]
    mx, mn = max(w, h), min(w, h)
    return mn >= 0.55 and mx <= 1.35 and mx / max(mn, 1e-6) <= 1.5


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
            x, y, w, h = pads[i]
            dx = max(x0 - x, 0.0, x - x1)
            dy = max(y0 - y, 0.0, y - y1)
            dist = math.hypot(dx, dy)
            roundish = (
                min(w, h) >= 0.62
                and max(w, h) <= 1.25
                and max(w, h) / max(min(w, h), 1e-6) <= 1.4
            )
            thresh = 0.75 if roundish else gap
            if dist > thresh:
                leftover.append(i)
            else:
                core.append(i)
        out.append(core)
    if leftover:
        sub = [pads[i] for i in leftover]
        for grp in cluster_pads(sub):
            out.append([leftover[j] for j in grp])
    return out


def _split_round_discretes(
    pads: list[tuple[float, float, float, float]],
    clusters: list[list[int]],
) -> list[list[int]]:
    """把粘成一团的 0402/0603 圆焊盘拆回 2 脚，避免 C/R 丝印贴到 14 脚残簇。"""
    out: list[list[int]] = []
    for idxs in clusters:
        if len(idxs) < 8:
            out.append(idxs)
            continue
        if any(not _roundish(pads[i]) for i in idxs):
            out.append(idxs)
            continue
        xs = [pads[i][0] for i in idxs]
        ys = [pads[i][1] for i in idxs]
        spanx = max(xs) - min(xs)
        spany = max(ys) - min(ys)
        if max(spanx, spany) >= 4.0 and min(spanx, spany) <= 1.8:
            out.append(idxs)
            continue
        # 密排圆焊盘（U2 一类模块）不要拆；0402 团更稀
        ws = [pads[i][2] for i in idxs]
        hs = [pads[i][3] for i in idxs]
        area = (max(x + w / 2 for x, w in zip(xs, ws)) - min(x - w / 2 for x, w in zip(xs, ws))) * (
            max(y + h / 2 for y, h in zip(ys, hs)) - min(y - h / 2 for y, h in zip(ys, hs))
        )
        if area / len(idxs) < 2.15:
            out.append(idxs)
            continue
        used: set[int] = set()
        order = sorted(idxs, key=lambda i: (round(pads[i][1], 3), pads[i][0]))
        for i in order:
            if i in used:
                continue
            xi, yi, _, _ = pads[i]
            best: tuple[float, int] | None = None
            for j in idxs:
                if j == i or j in used:
                    continue
                xj, yj, _, _ = pads[j]
                dist = math.hypot(xi - xj, yi - yj)
                if dist < 1.05 or dist > 2.40:
                    continue
                if min(abs(xi - xj), abs(yi - yj)) > 0.45:
                    continue
                if best is None or dist < best[0]:
                    best = (dist, j)
            if best:
                used.add(i)
                used.add(best[1])
                out.append([i, best[1]])
        for i in idxs:
            if i not in used:
                out.append([i])
    return out


def _component_from_pads(
    group: list[tuple[float, float, float, float]], source: str
) -> Component:
    cx = sum(p[0] for p in group) / len(group)
    cy = sum(p[1] for p in group) / len(group)
    x0 = min(p[0] - p[2] / 2 for p in group)
    y0 = min(p[1] - p[3] / 2 for p in group)
    x1 = max(p[0] + p[2] / 2 for p in group)
    y1 = max(p[1] + p[3] / 2 for p in group)
    return Component(
        x=round(cx, 4),
        y=round(cy, 4),
        rotation=_rotation_deg(group),
        pad_count=len(group),
        width=round(x1 - x0, 4),
        height=round(y1 - y0, 4),
        pads=group,
        source=source,
    )


def drop_nested_components(comps: list[Component]) -> list[Component]:
    """丢掉落在大 IC 包围盒内部的小簇（QFP 中心热焊盘），避免 R20S 贴到 4 脚残核。"""
    ics = [
        c
        for c in comps
        if c.pad_count >= 12 and max(c.width, c.height) >= 4.0 and getattr(c, "pads", None)
    ]
    if not ics:
        return comps
    out: list[Component] = []
    for c in comps:
        if c.pad_count >= 12 and max(c.width, c.height) >= 4.0:
            out.append(c)
            continue
        nested = False
        if c.pad_count <= 6:
            for ic in ics:
                x0, y0, x1, y1 = ic.bbox
                if (x0 + 0.25) <= c.x <= (x1 - 0.25) and (y0 + 0.25) <= c.y <= (y1 - 0.25):
                    nested = True
                    break
        if not nested:
            out.append(c)
    return out


def merge_single_pad_pairs(
    comps: list[Component], *, max_dist: float = 2.75
) -> list[Component]:
    """把钢网/TP 拆开的一对 1 脚焊盘合成 2 脚，让 C18S 贴到电容而不是测试点。"""
    singles: list[Component] = []
    rest: list[Component] = []
    for c in comps:
        if c.pad_count == 1 and c.pads and max(c.width, c.height) < 1.35:
            singles.append(c)
        else:
            rest.append(c)
    used: set[int] = set()
    order = sorted(range(len(singles)), key=lambda i: (-singles[i].y, singles[i].x))
    for i in order:
        if i in used:
            continue
        a = singles[i]
        ax, ay = a.pads[0][0], a.pads[0][1]
        best: tuple[float, int] | None = None
        for j, b in enumerate(singles):
            if j == i or j in used:
                continue
            bx, by = b.pads[0][0], b.pads[0][1]
            dist = math.hypot(ax - bx, ay - by)
            if dist < 1.15 or dist > max_dist:
                continue
            if min(abs(ax - bx), abs(ay - by)) > 0.5:
                continue
            if best is None or dist < best[0]:
                best = (dist, j)
        if best is None:
            continue
        j = best[1]
        used.add(i)
        used.add(j)
        b = singles[j]
        src = a.source if a.source == b.source else a.source
        rest.append(_component_from_pads(a.pads + b.pads, src))
    for i, c in enumerate(singles):
        if i not in used:
            rest.append(c)
    rest.sort(key=lambda c: (-c.y, c.x))
    return rest


def components_from_layers(
    layers: list[GerberLayer], source: str = "paste"
) -> list[Component]:
    pads: list[tuple[float, float, float, float]] = []
    for layer in layers:
        pads.extend(pad_features(layer))
    clusters = _split_round_discretes(
        pads, _peel_discretes_from_ics(pads, cluster_pads(pads))
    )
    comps = [_component_from_pads([pads[i] for i in idxs], source) for idxs in clusters]
    comps.sort(key=lambda c: (-c.y, c.x))
    return comps
