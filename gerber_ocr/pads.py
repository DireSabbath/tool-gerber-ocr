"""从焊盘几何聚类出元件坐标与旋转角。"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from .gerber import GerberLayer, pad_features
from .pad_geom import cluster_lamp_quads, pads_obb
from .gerview import (
    cardinal_angle,
    looks_like_lamp_quad,
    looks_like_led_package,
    snap_angle,
)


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
    refdes: str = ""
    part: str = ""
    pins: str = ""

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


def _component_rotation(group: list[tuple[float, float, float, float]], bw: float, bh: float, ang: float) -> float:
    """LED/灯珠保留 0–360° 真角；阻容/IC 贴到最近的 0/90/180/270（含极性）。"""
    n = len(group)
    if looks_like_lamp_quad(pad_count=n, width=bw, height=bh) or looks_like_led_package(
        pad_count=n, width=bw, height=bh
    ):
        return snap_angle(ang)
    return cardinal_angle(ang)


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
    cx, cy, bw, bh, ang = pads_obb(group)
    rot = _component_rotation(group, bw, bh, ang)
    return Component(
        x=round(cx, 4),
        y=round(cy, 4),
        rotation=round(float(rot), 4),
        pad_count=len(group),
        width=round(bw, 4),
        height=round(bh, 4),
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


def _gullwing_pad(p: tuple[float, float, float, float]) -> bool:
    w, h = p[2], p[3]
    mn, mx = min(w, h), max(w, h)
    return mn <= 0.85 and mx / max(mn, 1e-6) >= 1.65


def peel_stray_from_soic_rows(comps: list[Component]) -> list[Component]:
    """把粘进 SOIC 一排的 0805 剥开，给 U5T 留下完整的 4 脚边。"""
    out: list[Component] = []
    for c in comps:
        if not c.pads or c.pad_count < 5:
            out.append(c)
            continue
        long = [p for p in c.pads if _gullwing_pad(p)]
        rest = [p for p in c.pads if p not in long]
        if 4 <= len(long) <= 8 and 1 <= len(rest) <= 2:
            row = _component_from_pads(long, c.source)
            if _is_soic_row(row):
                out.append(row)
                out.append(_component_from_pads(rest, c.source))
                continue
        out.append(c)
    out.sort(key=lambda c: (-c.y, c.x))
    return out


def _is_soic_row(comp: Component) -> bool:
    if not (4 <= comp.pad_count <= 8) or not comp.pads:
        return False
    if any(not _gullwing_pad(p) for p in comp.pads):
        return False
    xs = [p[0] for p in comp.pads]
    ys = [p[1] for p in comp.pads]
    spanx, spany = max(xs) - min(xs), max(ys) - min(ys)
    return (spanx >= 2.8 and spany <= 1.8) or (spany >= 2.8 and spanx <= 1.8)


def merge_soic_rows(comps: list[Component]) -> list[Component]:
    """把面对面的两排 gull-wing 合成 8 脚 SOIC，让 U5T 贴到对应芯片而不是连接器。"""
    rows: list[Component] = []
    rest: list[Component] = []
    for c in comps:
        if _is_soic_row(c):
            rows.append(c)
        else:
            rest.append(c)
    used: set[int] = set()
    for i, a in enumerate(rows):
        if i in used:
            continue
        axs = [p[0] for p in a.pads]
        ays = [p[1] for p in a.pads]
        a_h = max(axs) - min(axs) >= max(ays) - min(ays)
        best: tuple[float, int] | None = None
        for j, b in enumerate(rows):
            if j <= i or j in used:
                continue
            bxs = [p[0] for p in b.pads]
            bys = [p[1] for p in b.pads]
            b_h = max(bxs) - min(bxs) >= max(bys) - min(bys)
            if a_h != b_h:
                continue
            if a.pad_count != b.pad_count:
                continue
            if a_h:
                gap = abs((sum(ays) / len(ays)) - (sum(bys) / len(bys)))
                align = abs((sum(axs) / len(axs)) - (sum(bxs) / len(bxs)))
            else:
                gap = abs((sum(axs) / len(axs)) - (sum(bxs) / len(bxs)))
                align = abs((sum(ays) / len(ays)) - (sum(bys) / len(bys)))
            if gap < 4.2 or gap > 7.5 or align > 1.2:
                continue
            if best is None or gap < best[0]:
                best = (gap, j)
        if best is None:
            continue
        used.add(i)
        used.add(best[1])
        rest.append(_component_from_pads(a.pads + rows[best[1]].pads, a.source))
    for i, c in enumerate(rows):
        if i not in used:
            rest.append(c)
    rest.sort(key=lambda c: (-c.y, c.x))
    return rest


def electrolytic_bodies_from_silk(
    silk: GerberLayer, existing: list[Component]
) -> list[Component]:
    """钢网没有电解电容开窗时，用丝印圆形本体当 2 脚元件，避免 EC8C 只剩仅丝印。"""
    out: list[Component] = []
    for r in silk.regions:
        if r.polarity != "D":
            continue
        if not (4.4 <= r.width <= 8.5 and 4.4 <= r.height <= 8.5):
            continue
        if abs(r.width - r.height) > 1.5:
            continue
        if len(r.points) < 100:
            continue
        cx, cy = r.center
        occupied = False
        for c in existing:
            if math.hypot(c.x - cx, c.y - cy) < 2.2:
                occupied = True
                break
            if c.pad_count >= 8 and getattr(c, "pads", None):
                x0, y0, x1, y1 = c.bbox
                if x0 <= cx <= x1 and y0 <= cy <= y1:
                    occupied = True
                    break
        if occupied:
            continue
        hy = r.height * 0.22
        pads = [(cx, cy - hy, 1.15, 1.15), (cx, cy + hy, 1.15, 1.15)]
        body = _component_from_pads(pads, "silk-body")
        body.width = round(r.width, 4)
        body.height = round(r.height, 4)
        out.append(body)
    return out


def merge_single_pad_pairs(
    comps: list[Component], *, max_dist: float = 2.75
) -> list[Component]:
    """把钢网/TP 拆开的一对 1 脚焊盘合成 2 脚，让 C18S 贴到电容而不是测试点。"""
    singles: list[Component] = []
    rest: list[Component] = []
    for c in comps:
        if c.pad_count == 1 and c.pads and max(c.width, c.height) < 2.15:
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
        a_large = max(a.width, a.height) >= 1.35
        best: tuple[float, int] | None = None
        for j, b in enumerate(singles):
            if j == i or j in used:
                continue
            bx, by = b.pads[0][0], b.pads[0][1]
            dist = math.hypot(ax - bx, ay - by)
            b_large = max(b.width, b.height) >= 1.35
            lim = 3.75 if (a_large and b_large) else max_dist
            if dist < 1.15 or dist > lim:
                continue
            skew = min(abs(ax - bx), abs(ay - by))
            skew_lim = 1.6 if (a_large and b_large) else 0.5
            if skew > skew_lim:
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


def merge_lamp_quads(comps: list[Component]) -> list[Component]:
    """SMT-MES: join 2+2 lamp pairs into 4-pad LEDs; skip IC and 111 neighbor pairs."""
    small: list[Component] = []
    rest: list[Component] = []
    for c in comps:
        if 1 <= c.pad_count < 8 and c.pads:
            small.append(c)
        else:
            rest.append(c)
    if len(small) < 2:
        return comps
    pads: list[tuple[float, float, float, float]] = []
    owner: list[int] = []
    for i, c in enumerate(small):
        for pad in c.pads:
            pads.append(pad)
            owner.append(i)
    quads = cluster_lamp_quads(pads)
    used_pads: set[int] = set()
    used_comps: set[int] = set()
    for q in quads:
        if any(j in used_pads for j in q):
            continue
        involved = {owner[j] for j in q}
        if involved & used_comps:
            continue
        involved_idxs = [j for j, oi in enumerate(owner) if oi in involved]
        if set(involved_idxs) != set(q):
            continue
        group = [pads[j] for j in q]
        if any(max(abs(p[2]), abs(p[3])) < 1.2 for p in group):
            continue
        _cx, _cy, bw, bh, _ang = pads_obb(group)
        if not looks_like_lamp_quad(pad_count=4, width=bw, height=bh):
            continue
        src = small[next(iter(involved))].source
        rest.append(_component_from_pads(group, src))
        used_pads.update(q)
        used_comps.update(involved)
    if not used_comps:
        return comps
    for i, c in enumerate(small):
        if i not in used_comps:
            rest.append(c)
    rest.sort(key=lambda c: (-c.y, c.x))
    return rest


def _unique_axis(vals: list[float], tol: float = 0.35) -> list[float]:
    ordered = sorted(vals)
    bins: list[float] = []
    for v in ordered:
        if not bins or abs(v - bins[-1]) > tol:
            bins.append(v)
        else:
            bins[-1] = (bins[-1] + v) / 2.0
    return bins


def _four_round_pairs(
    pads: list[tuple[float, float, float, float]],
) -> list[list[tuple[float, float, float, float]]] | None:
    """4 个圆焊盘：2×2 拆成两对，L 形拆成两个 0805。"""
    if len(pads) != 4 or any(not _roundish(p) for p in pads):
        return None
    xs = [p[0] for p in pads]
    ys = [p[1] for p in pads]
    ux, uy = _unique_axis(xs), _unique_axis(ys)
    if len(ux) == 2 and len(uy) == 2:
        rows: dict[int, list] = {0: [], 1: []}
        for p in pads:
            yi = 0 if abs(p[1] - uy[0]) <= abs(p[1] - uy[1]) else 1
            rows[yi].append(p)
        if len(rows[0]) == 2 and len(rows[1]) == 2:
            return [rows[0], rows[1]]
        cols: dict[int, list] = {0: [], 1: []}
        for p in pads:
            xi = 0 if abs(p[0] - ux[0]) <= abs(p[0] - ux[1]) else 1
            cols[xi].append(p)
        if len(cols[0]) == 2 and len(cols[1]) == 2:
            return [cols[0], cols[1]]
        return None
    best_line: list[int] | None = None
    for axis in ("x", "y"):
        for i in range(4):
            for j in range(i + 1, 4):
                for k in range(j + 1, 4):
                    trip = [i, j, k]
                    vals = [pads[t][0] if axis == "x" else pads[t][1] for t in trip]
                    if max(vals) - min(vals) > 0.4:
                        continue
                    along = [pads[t][1] if axis == "x" else pads[t][0] for t in trip]
                    along.sort()
                    g1, g2 = along[1] - along[0], along[2] - along[1]
                    if 1.15 <= g1 <= 1.85 and 1.15 <= g2 <= 1.85:
                        best_line = trip
                        break
                if best_line:
                    break
            if best_line:
                break
        if best_line:
            break
    if not best_line:
        return None
    stick = next(i for i in range(4) if i not in best_line)
    corner = min(
        best_line,
        key=lambda i: math.hypot(pads[stick][0] - pads[i][0], pads[stick][1] - pads[i][1]),
    )
    rest_i = [i for i in best_line if i != corner]
    if len(rest_i) != 2:
        return None
    d_stick = math.hypot(pads[stick][0] - pads[corner][0], pads[stick][1] - pads[corner][1])
    d_rest = math.hypot(
        pads[rest_i[0]][0] - pads[rest_i[1]][0], pads[rest_i[0]][1] - pads[rest_i[1]][1]
    )
    if not (1.15 <= d_stick <= 2.05 and 1.15 <= d_rest <= 2.05):
        return None
    return [[pads[stick], pads[corner]], [pads[rest_i[0]], pads[rest_i[1]]]]


def _pad_char_size(p: tuple[float, float, float, float]) -> float:
    return math.sqrt(max(p[2] * p[3], 1e-6))


def _cluster_wh(pads: list[tuple[float, float, float, float]], idxs: list[int]) -> tuple[float, float]:
    xs = [pads[i][0] for i in idxs]
    ys = [pads[i][1] for i in idxs]
    return max(xs) - min(xs), max(ys) - min(ys)


def _is_compact_blob(pads: list[tuple[float, float, float, float]], idxs: list[int]) -> bool:
    """2×2 灯珠/阻焊开口团，不是一排连接器。"""
    if any(_gullwing_pad(pads[i]) for i in idxs):
        return False
    # 0402/0603 仍走 split_round_quads；这里只拆 1.2mm+ 的阻焊开口/灯珠
    if any(max(pads[i][2], pads[i][3]) < 1.22 for i in idxs):
        return False
    sx, sy = _cluster_wh(pads, idxs)
    mn, mx = min(sx, sy), max(sx, sy)
    if mn < 1.15 or mx > 6.8:
        return False
    if mx >= 4.0 and mn <= 1.6:
        return False
    return True


def _pair_four_indices(
    pads: list[tuple[float, float, float, float]], idxs: list[int]
) -> list[list[int]] | None:
    """把 4 个焊盘拆成两对：优先同尺寸、间距接近的配对。"""
    if len(idxs) != 4:
        return None
    partitions = (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2)))
    best: tuple[float, list[int], list[int]] | None = None
    for (a, b), (c, d) in partitions:
        ia, ib, ic, id_ = idxs[a], idxs[b], idxs[c], idxs[d]
        p1, p2, p3, p4 = pads[ia], pads[ib], pads[ic], pads[id_]
        d1 = math.hypot(p1[0] - p2[0], p1[1] - p2[1])
        d2 = math.hypot(p3[0] - p4[0], p3[1] - p4[1])
        if not (0.85 <= d1 <= 3.4 and 0.85 <= d2 <= 3.4):
            continue
        s1 = min(_pad_char_size(p1), _pad_char_size(p2)) / max(_pad_char_size(p1), _pad_char_size(p2))
        s2 = min(_pad_char_size(p3), _pad_char_size(p4)) / max(_pad_char_size(p3), _pad_char_size(p4))
        if s1 < 0.55 or s2 < 0.55:
            continue
        score = s1 + s2 - 0.05 * abs(d1 - d2)
        if best is None or score > best[0]:
            best = (score, [ia, ib], [ic, id_])
    if best is None:
        return None
    return [best[1], best[2]]


def _peel_small_outliers(
    pads: list[tuple[float, float, float, float]], idxs: list[int]
) -> tuple[list[int], list[int]]:
    """从 5/6 脚杂簇里剥掉 1mm 基准孔一类小开口。"""
    if not (5 <= len(idxs) <= 7):
        return idxs, []
    if any(_gullwing_pad(pads[i]) for i in idxs):
        return idxs, []
    dims = [max(pads[i][2], pads[i][3]) for i in idxs]
    small = [i for i, d in zip(idxs, dims) if d <= 1.15]
    large = [i for i, d in zip(idxs, dims) if d >= 1.32]
    if small and len(large) >= 2:
        core = [i for i in idxs if i not in small]
        if len(core) >= 2:
            return core, small
    return idxs, []


def _split_compact_pad_groups(
    pads: list[tuple[float, float, float, float]],
    clusters: list[list[int]],
) -> list[list[int]]:
    """近距灯珠/阻焊开口被并成 4 脚时拆回两对，不拆连接器排。"""
    out: list[list[int]] = []
    for idxs in clusters:
        core, stray = _peel_small_outliers(pads, idxs)
        for s in stray:
            out.append([s])
        if len(core) == 4 and _is_compact_blob(pads, core):
            pairs = _pair_four_indices(pads, core)
            if pairs:
                out.extend(pairs)
                continue
        out.append(core)
    return out


def split_round_quads(comps: list[Component]) -> list[Component]:
    """把粘成 4 脚的两颗 0805（田字或 L 形）拆开，让 R25S/R26S、R44T/R49T 各贴各的。"""
    out: list[Component] = []
    for c in comps:
        if c.pad_count != 4 or not c.pads:
            out.append(c)
            continue
        span = max(c.width, c.height)
        thin = min(c.width, c.height)
        if span >= 4.0 and thin <= 1.6:
            out.append(c)
            continue
        pairs = _four_round_pairs(c.pads)
        if not pairs:
            out.append(c)
            continue
        for grp in pairs:
            out.append(_component_from_pads(grp, c.source))
    out.sort(key=lambda c: (-c.y, c.x))
    return out


def _x2_named_pads(
    layers: list[GerberLayer],
) -> tuple[dict[str, list[tuple[float, float, float, float]]], dict[str, str], dict[str, list[str]]]:
    """Group D03 flashes that carry Gerber X2 %TO.C / %TO.P."""
    skip = ("cut", "outline", "profile", "board", "cutting", "gko", "border")
    named: dict[str, list[tuple[float, float, float, float]]] = {}
    parts: dict[str, str] = {}
    pins: dict[str, list[str]] = {}
    for layer in layers or []:
        for f in getattr(layer, "flashes", []) or []:
            if any(k in str(f.layer).lower() for k in skip):
                continue
            rd = str(getattr(f, "refdes", "") or "").strip()
            if not rd:
                continue
            up = rd.upper()
            if up.startswith(("FID", "FM", "MARK", "MK", "BM", "BAD")):
                continue
            named.setdefault(rd, []).append((float(f.x), float(f.y), float(f.width), float(f.height)))
            pn = str(getattr(f, "part", "") or "").strip()
            if pn and rd not in parts:
                parts[rd] = pn
            pin = str(getattr(f, "pin", "") or "").strip()
            if pin:
                pins.setdefault(rd, []).append(pin)
    return named, parts, pins


def _pad_key(pad) -> tuple:
    return (round(float(pad[0]), 4), round(float(pad[1]), 4), round(float(pad[2]), 4), round(float(pad[3]), 4))


def components_from_layers(
    layers: list[GerberLayer], source: str = "paste"
) -> list[Component]:
    named, parts, pins = _x2_named_pads(layers)
    used = set()
    comps: list[Component] = []
    for rd, group in named.items():
        c = _component_from_pads(group, source)
        c.refdes = rd
        c.part = parts.get(rd, "")
        c.pins = ",".join(pins.get(rd, []))
        comps.append(c)
        used.update(_pad_key(p) for p in group)
    pads: list[tuple[float, float, float, float]] = []
    for layer in layers:
        for pad in pad_features(layer):
            if _pad_key(pad) in used:
                continue
            pads.append(pad)
    if pads:
        clusters = _split_compact_pad_groups(
            pads,
            _split_round_discretes(pads, _peel_discretes_from_ics(pads, cluster_pads(pads))),
        )
        comps.extend(_component_from_pads([pads[i] for i in idxs], source) for idxs in clusters)
    comps.sort(key=lambda c: (-c.y, c.x))
    return comps


def peel_passive_from_ics(comps: list[Component]) -> tuple[list[Component], list[Component]]:
    """把粘进 QFP 铜皮簇的 0402/电容剥出来，给 C18S 留下 2 脚元件。"""
    cores: list[Component] = []
    peeled: list[Component] = []
    for c in comps:
        if not c.pads or c.pad_count < 16:
            cores.append(c)
            continue
        gw = [p for p in c.pads if _gullwing_pad(p)]
        rest = [p for p in c.pads if not _gullwing_pad(p)]
        if len(gw) < 12 or len(rest) < 2:
            cores.append(c)
            continue
        cores.append(_component_from_pads(gw, c.source))
        leftover = _split_compact_pad_groups(
            rest, _split_round_discretes(rest, cluster_pads(rest))
        )
        for idxs in leftover:
            peeled.append(_component_from_pads([rest[i] for i in idxs], c.source))
    cores.sort(key=lambda c: (-c.y, c.x))
    peeled.sort(key=lambda c: (-c.y, c.x))
    return cores, peeled


def _has_connector_row(comp: Component) -> bool:
    """4 只相近小焊盘排成 1.27mm 连接器，说明聚类把连接器跟旁边焊盘粘在一起了。"""
    pads = [
        p
        for p in (comp.pads or ())
        if 0.55 <= min(p[2], p[3]) <= 1.05 and max(p[2], p[3]) <= 1.15
    ]
    if len(pads) < 4:
        return False
    for p in pads:
        same_y = [q for q in pads if abs(q[1] - p[1]) <= 0.2]
        if len(same_y) >= 4:
            span = max(q[0] for q in same_y) - min(q[0] for q in same_y)
            if span >= 3.8:
                return True
        same_x = [q for q in pads if abs(q[0] - p[0]) <= 0.2]
        if len(same_x) >= 4:
            span = max(q[1] for q in same_x) - min(q[1] for q in same_x)
            if span >= 3.8:
                return True
    return False


def _is_supplement_button(comp: Component) -> bool:
    n = comp.pad_count
    span = max(comp.width, comp.height)
    thin = min(comp.width, comp.height)
    if not (5 <= n <= 7) or thin < 2.0 or span > 8.5:
        return False
    if _has_connector_row(comp):
        return False
    return True


def _is_supplement_ic(comp: Component) -> bool:
    n = comp.pad_count
    span = max(comp.width, comp.height)
    thin = min(comp.width, comp.height)
    if 8 <= n <= 24 and thin >= 2.8 and span <= 8.0:
        return True
    return _is_supplement_button(comp)


def _is_supplement_connector(comp: Component) -> bool:
    n = comp.pad_count
    span = max(comp.width, comp.height)
    thin = min(comp.width, comp.height)
    return n == 4 and span >= 4.0 and thin <= 1.6


def _drop_smaller_near_larger(comps: list[Component], dist: float = 1.15) -> list[Component]:
    """铜皮完整封装盖住钢网残缺开窗：QFP 中心热焊盘、按键缺脚。"""
    hosts = [c for c in comps if c.pad_count >= 5]
    if not hosts:
        return comps
    out: list[Component] = []
    for c in comps:
        eaten = False
        for h in hosts:
            if h.pad_count <= c.pad_count:
                continue
            if math.hypot(c.x - h.x, c.y - h.y) < dist:
                eaten = True
                break
        if not eaten:
            out.append(c)
    return out


def _near_ic_rim(comp: Component, ics: list[Component], margin: float = 2.5) -> bool:
    """贴在 IC 包围盒外沿的分立件（C18S 一类），不含盒内热焊盘。"""
    for ic in ics:
        if not ic.pads:
            continue
        x0, y0, x1, y1 = ic.bbox
        if not ((x0 - margin) <= comp.x <= (x1 + margin) and (y0 - margin) <= comp.y <= (y1 + margin)):
            continue
        if (x0 + 0.25) <= comp.x <= (x1 - 0.25) and (y0 + 0.25) <= comp.y <= (y1 - 0.25):
            continue
        return True
    return False


def supplement_ics_from_copper(
    comps: list[Component], copper_layers: list[GerberLayer]
) -> list[Component]:
    """钢网开窗没有 QFP/SOIC/部分阻容时，从铜皮层补封装。"""
    if not copper_layers:
        return comps
    extra = components_from_layers(copper_layers, source="pads")
    extra = merge_single_pad_pairs(extra)
    extra = peel_stray_from_soic_rows(extra)
    extra = merge_soic_rows(extra)
    cores, peeled = peel_passive_from_ics(extra)
    cores = drop_nested_components(cores)
    peeled = merge_single_pad_pairs(peeled)
    peeled = split_round_quads(peeled)
    out = list(comps)

    def _overlap(c: Component, thresh: float, *, min_pads: int = 0) -> bool:
        return any(
            p.pad_count >= min_pads and math.hypot(c.x - p.x, c.y - p.y) < thresh for p in out
        )

    for c in cores:
        if _is_supplement_ic(c):
            # 忽略钢网 1/2 脚热焊盘，否则 QFP-24 中心距 1.06mm 的开窗会把整颗 IC 挡掉
            if not _overlap(c, 1.6, min_pads=5):
                out.append(c)
        elif _is_supplement_connector(c):
            if not _overlap(c, 0.9):
                out.append(c)
    out = _drop_smaller_near_larger(out)
    out = drop_nested_components(out)

    ics = [c for c in out if c.pad_count >= 8 and c.pads]
    seen = {(round(c.x, 3), round(c.y, 3)) for c in out}
    for c in list(cores) + list(peeled):
        if c.pad_count not in (2, 3):
            continue
        key = (round(c.x, 3), round(c.y, 3))
        if key in seen:
            continue
        if _overlap(c, 1.6):
            continue
        if not _near_ic_rim(c, ics):
            continue
        out.append(c)
        seen.add(key)
    for c in list(cores) + list(peeled):
        if c.pad_count != 2:
            continue
        key = (round(c.x, 3), round(c.y, 3))
        if key in seen:
            continue
        span = max(c.width, c.height)
        thin = min(c.width, c.height)
        # 钢网漏掉的 NTC/中功率两脚，离已有元件较远
        if not (2.55 <= span <= 2.95 and 1.40 <= thin <= 1.65):
            continue
        if _overlap(c, 5.0):
            continue
        out.append(c)
        seen.add(key)
    for c in list(cores) + list(peeled):
        if c.pad_count != 1:
            continue
        key = (round(c.x, 3), round(c.y, 3))
        if key in seen:
            continue
        span = max(c.width, c.height)
        if not (1.15 <= span <= 1.7):
            continue
        if _overlap(c, 3.5):
            continue
        out.append(c)
        seen.add(key)
    out = drop_nested_components(out)
    out.sort(key=lambda c: (-c.y, c.x))
    return out


def apply_package_rotations(comps: list[Component], *, radial: bool = False) -> None:
    """圆形灯板：所有 2/4 脚按焊盘真角；其它板已在 _component_from_pads 处理。"""
    if not radial:
        return
    for c in comps:
        if not c.pads or c.pad_count not in (2, 4):
            continue
        _cx, _cy, bw, bh, ang = pads_obb(c.pads)
        c.rotation = round(snap_angle(ang), 4)
        c.width = round(bw, 4)
        c.height = round(bh, 4)
