"""把 OCR 位号与焊盘簇坐标一一对应，未命中的按几何补全以覆盖全部元件。"""

from __future__ import annotations

import math
from dataclasses import dataclass

from .ocr import OcrHit, REFDES_RE
from .pads import Component


@dataclass
class Placement:
    refdes: str
    x: float
    y: float
    rotation: float
    pad_count: int
    width: float
    height: float
    score: float
    match: str
    ocr_text: str = ""
    source: str = "paste"

    def to_row(self) -> dict:
        return {
            "位号": self.refdes,
            "X(mm)": round(self.x, 4),
            "Y(mm)": round(self.y, 4),
            "旋转": int(self.rotation),
            "焊盘数": self.pad_count,
            "宽度(mm)": round(self.width, 4),
            "高度(mm)": round(self.height, 4),
            "置信度": round(self.score, 3),
            "匹配": self.match,
            "OCR原文": self.ocr_text,
        }


def _hit_prefix(text: str) -> str:
    s = (text or "").upper()
    for p in ("NTC", "LED", "FID", "EC", "RX", "CX", "RS", "RL", "LF"):
        if s.startswith(p):
            return p
    return s[:1] if s else ""


def _compat_penalty(comp: Component, text: str) -> float:
    """位号前缀与焊盘数不符时加大代价，避免 U/J 贴到测试点。"""
    pref = _hit_prefix(text)
    n = comp.pad_count
    if pref == "U":
        if n < 5:
            return 80.0
        thin = 0
        if getattr(comp, "pads", None):
            thin = sum(1 for p in comp.pads if min(p[2], p[3]) < 0.55)
        span = max(comp.width, comp.height)
        if thin >= 6 or n >= 24:
            return 0.0
        if 10 <= n <= 16 and span <= 6.2:
            return 0.0
        if 8 <= n <= 16 and span >= 3.5:
            return 0.0
        if 5 <= n <= 7:
            return 6.0
        # 一堆 0.8mm 圆焊盘粘在一起，不是 QFP，不要抢 U
        return 18.0
    if pref == "J":
        span = max(comp.width, comp.height)
        thin = min(comp.width, comp.height)
        tall = span >= 4.0 and thin <= 1.6
        if n >= 4 and tall:
            return 0.0
        return 22.0
    if pref == "Q":
        if n == 3:
            return 0.0
        return 24.0
    if pref in ("R", "C", "L", "RX", "CX", "RS", "RL"):
        span = max(comp.width, comp.height)
        if n == 2:
            # 电解电容圆形本体接近正方形，不要让 R/C 抢走 EC8C
            if span >= 4.5 and min(comp.width, comp.height) >= 4.0:
                return 20.0
            return 0.0
        if n == 1:
            return 40.0
        if n == 3:
            return 20.0
        if n == 4:
            thin = min(comp.width, comp.height)
            if thin >= 1.4 and span <= 2.8:
                return 22.0
            if span >= 4.0 and thin <= 1.6:
                return 18.0
            return 4.0
        if n >= 5:
            return 16.0
        return 4.0
    if pref in ("F", "TP", "D", "FID"):
        if n == 1:
            return 0.0
        return 18.0
    if pref == "EC":
        span = max(comp.width, comp.height)
        if n == 2 and span >= 3.5:
            return 0.0
        if n == 2:
            return 9.0
        if n <= 4:
            return 3.0
        return 12.0
    if pref == "NTC":
        if n <= 2:
            return 0.0
        return 10.0
    if pref in ("S", "M", "W", "K", "X"):
        return 30.0
    return 0.0


def _dist_hit_comp(hit: OcrHit, comp: Component) -> float:
    """丝印到元件包围盒的距离（在盒内为 0），避免 IC 中心比邻近测试点更远。"""
    if getattr(comp, "pads", None):
        x0, y0, x1, y1 = comp.bbox
    else:
        x0 = comp.x - comp.width / 2.0
        y0 = comp.y - comp.height / 2.0
        x1 = comp.x + comp.width / 2.0
        y1 = comp.y + comp.height / 2.0
    dx = max(x0 - hit.x, 0.0, hit.x - x1)
    dy = max(y0 - hit.y, 0.0, hit.y - y1)
    return math.hypot(dx, dy)


def _pair_limit(comp: Component, text: str, base: float) -> float:
    pref = _hit_prefix(text)
    n = comp.pad_count
    if pref == "U" and n >= 13:
        return 5.5
    if pref == "U" and n >= 5:
        return 8.0
    if pref == "J" and n >= 4:
        return 5.5
    if pref == "Q" and n == 3:
        return 10.0
    if pref in ("R", "C", "L", "RX", "CX", "RS", "RL", "EC", "NTC") and n == 2:
        return 14.0
    if pref in ("R", "C", "L", "EC") and n in (3, 4):
        return 8.0
    return base


def _cardinal_deg(rot: float) -> float:
    r = abs(float(rot)) % 180.0
    return min(r, abs(180.0 - r))


def _prefix_rank(text: str) -> int:
    pref = _hit_prefix(text)
    if pref == "U":
        return 0
    if pref in ("J", "Q"):
        return 1
    if pref in ("EC", "NTC"):
        return 2
    return 4


def _dedupe_hits(hits: list[OcrHit], *, same_mm: float = 3.0, loc_mm: float = 0.55) -> list[OcrHit]:
    """同一位号近处只留最高分；同一位置互相冲突的字保留更高分。"""
    ordered = sorted(
        hits,
        key=lambda h: (_cardinal_deg(h.rotation) > 25, -h.score),
    )
    kept: list[OcrHit] = []
    for h in ordered:
        clash = False
        for i, k in enumerate(kept):
            d = math.hypot(h.x - k.x, h.y - k.y)
            if h.text == k.text and d < same_mm:
                clash = True
                break
            if h.text != k.text and d < loc_mm:
                if _prefix_rank(h.text) < _prefix_rank(k.text):
                    kept[i] = h
                clash = True
                break
            if (
                h.text != k.text
                and d < 2.2
                and _hit_prefix(h.text) in ("R", "C", "L")
                and _hit_prefix(k.text) in ("R", "C", "L")
                and _hit_prefix(h.text) != _hit_prefix(k.text)
                and _cardinal_deg(h.rotation) > 40
                and _cardinal_deg(k.rotation) <= 25
            ):
                clash = True
                break
        if not clash:
            kept.append(h)
    return kept


def _refdes_for_comp(text: str, comp: Component) -> str:
    """J1A 竖排连接器上的 A 常被识成 B；横排连接器不要改成 J1A。"""
    if (
        text == "J1B"
        and comp.pad_count == 4
        and min(comp.width, comp.height) <= 1.2
        and max(comp.width, comp.height) >= 4.5
        and comp.height > comp.width
    ):
        return "J1A"
    return text


def match_hits_to_components(
    components: list[Component],
    hits: list[OcrHit],
    *,
    max_dist: float = 7.5,
    fill: bool = True,
) -> list[Placement]:
    unused = _dedupe_hits([h for h in hits if h.text and REFDES_RE.match(h.text)])
    pairs: list[tuple[float, float, float, int, int]] = []
    for ci, comp in enumerate(components):
        for hi, h in enumerate(unused):
            d = _dist_hit_comp(h, comp)
            pen = _compat_penalty(comp, h.text)
            limit = _pair_limit(comp, h.text, max_dist)
            if d > limit:
                continue
            pref = _hit_prefix(h.text)
            n = comp.pad_count
            cost = d + pen
            if pref == "U":
                cost -= 0.07 * min(n, 36)
            elif pref == "Q" and n == 3:
                cost -= 1.5
            if cost > limit + 4.0:
                continue
            pairs.append((cost, d, -h.score, ci, hi))
    pairs.sort()
    assigned_c: set[int] = set()
    assigned_h: set[int] = set()
    chosen: dict[int, int] = {}
    for _cost, _d, _sc, ci, hi in pairs:
        if ci in assigned_c or hi in assigned_h:
            continue
        assigned_c.add(ci)
        assigned_h.add(hi)
        chosen[ci] = hi

    # 第二轮：把仍闲置的 U/J/Q/R/C 贴到尚未占用的对应焊盘（丝印常比焊盘簇远）
    for hi, h in enumerate(unused):
        if hi in assigned_h:
            continue
        pref = _hit_prefix(h.text)
        best: tuple[float, int] | None = None
        for ci, comp in enumerate(components):
            if ci in assigned_c:
                continue
            n = comp.pad_count
            d = _dist_hit_comp(h, comp)
            if pref == "U":
                if n < 5:
                    continue
                if n >= 13 and d > 5.5:
                    continue
                if n < 8 and d > 8.0:
                    continue
                if 8 <= n < 13 and d > 8.0:
                    continue
                cost = d - (0.08 * min(n, 36) if n >= 8 else 0.0)
                if best is None or cost < best[0]:
                    best = (cost, ci)
                continue
            if pref == "J":
                tall = max(comp.width, comp.height) >= 4.0 and min(comp.width, comp.height) <= 1.6
                if not (n >= 4 and tall):
                    continue
                if d > 12.0:
                    continue
                if best is None or d < best[0]:
                    best = (d, ci)
                continue
            if pref == "Q":
                if n != 3 or d > 8.0:
                    continue
                if best is None or d < best[0]:
                    best = (d, ci)
                continue
            if pref in ("R", "C", "L", "RX", "CX", "RS", "RL", "EC", "NTC") and n not in (1, 2, 4):
                continue
            if pref not in ("R", "C", "L", "RX", "CX", "RS", "RL", "EC", "NTC"):
                continue
            if pref in ("R", "C", "L") and n == 1:
                continue
            if n == 1 and d > 8.0:
                continue
            if d > 20.0:
                continue
            span = max(comp.width, comp.height)
            thin = min(comp.width, comp.height)
            if n == 4 and span >= 4.0 and thin <= 1.6:
                continue
            if pref in ("R", "C", "L") and n == 2 and span >= 4.5 and thin >= 4.0:
                continue
            cost = d + (1.0 if n == 1 else 0.0)
            if n == 4 and thin >= 1.4:
                cost += 8.0
            if pref == "EC" and n == 2 and span < 3.5:
                cost += 6.0
            if best is None or cost < best[0]:
                best = (cost, ci)
        if best is not None:
            assigned_c.add(best[1])
            assigned_h.add(hi)
            chosen[best[1]] = hi

    for ci, comp in enumerate(components):
        if ci in chosen or comp.pad_count < 20:
            continue
        best: tuple[float, int] | None = None
        for hi, h in enumerate(unused):
            if hi in assigned_h or _hit_prefix(h.text) != "U":
                continue
            d = _dist_hit_comp(h, comp)
            if d > 6.0:
                continue
            if best is None or d < best[0]:
                best = (d, hi)
        if best is not None:
            assigned_c.add(ci)
            assigned_h.add(best[1])
            chosen[ci] = best[1]

    placements: list[Placement] = []
    for ci, comp in enumerate(components):
        if ci in chosen:
            h = unused[chosen[ci]]
            placements.append(
                Placement(
                    refdes=_refdes_for_comp(h.text, comp),
                    x=comp.x,
                    y=comp.y,
                    rotation=comp.rotation,
                    pad_count=comp.pad_count,
                    width=comp.width,
                    height=comp.height,
                    score=h.score,
                    match=h.source,
                    ocr_text=h.text,
                    source=comp.source,
                )
            )
        else:
            placements.append(
                Placement(
                    refdes="",
                    x=comp.x,
                    y=comp.y,
                    rotation=comp.rotation,
                    pad_count=comp.pad_count,
                    width=comp.width,
                    height=comp.height,
                    score=0.0,
                    match="坐标未匹配",
                    source=comp.source,
                )
            )

    if fill:
        fill_unmatched(placements, components)

    used_comp = {(round(p.x, 3), round(p.y, 3)) for p in placements}
    for i, h in enumerate(unused):
        if i in assigned_h:
            continue
        key = (round(h.x, 3), round(h.y, 3))
        if key in used_comp:
            continue
        if any(math.hypot(h.x - p.x, h.y - p.y) < 1.2 for p in placements):
            continue
        placements.append(
            Placement(
                refdes=h.text,
                x=round(h.x, 4),
                y=round(h.y, 4),
                rotation=h.rotation,
                pad_count=0,
                width=h.width,
                height=h.height,
                score=h.score,
                match="仅丝印",
                ocr_text=h.text,
                source="silk",
            )
        )
    placements.sort(key=lambda p: (p.refdes == "", p.refdes, -p.y, p.x))
    return placements


def _prefix_kind(comp: Component) -> str:
    n = comp.pad_count
    span = max(comp.width, comp.height)
    if n >= 8:
        return "U"
    if n >= 4:
        return "J"
    if n == 3:
        return "Q"
    if n == 2:
        if span >= 4.5 and min(comp.width, comp.height) >= 4.0:
            return "EC"
        if span >= 3.5:
            return "L"
        return "R"
    if n == 1:
        if span >= 1.6:
            return "D"
        return "TP"
    return "P"


def _next_index(used: set[str], prefix: str) -> str:
    n = 1
    while True:
        name = f"{prefix}{n}"
        if name not in used:
            return name
        n += 1


def _is_radial_array(comps: list[Component]) -> bool:
    if len(comps) < 40:
        return False
    # 拼板+QFP 的板（DS2）两脚很多，但不是环形灯珠阵列
    if any(c.pad_count >= 10 for c in comps):
        return False
    two = sum(1 for c in comps if c.pad_count == 2)
    if two < max(30, len(comps) * 0.45):
        return False
    cx = sum(c.x for c in comps) / len(comps)
    cy = sum(c.y for c in comps) / len(comps)
    rs = [math.hypot(c.x - cx, c.y - cy) for c in comps]
    rs.sort()
    mid = rs[len(rs) // 2]
    return mid >= 15.0


def fill_unmatched(placements: list[Placement], components: list[Component]) -> None:
    """给尚未命中 OCR 的元件补唯一位号，保证导出全覆盖。"""
    used = {p.refdes for p in placements if p.refdes}
    unnamed = [p for p in placements if not p.refdes]
    if not unnamed:
        return
    comps = components or []
    radial = _is_radial_array(comps)
    if radial:
        cx = sum(c.x for c in comps) / len(comps)
        cy = sum(c.y for c in comps) / len(comps)
        unnamed.sort(key=lambda p: math.atan2(p.y - cy, p.x - cx))
        for p in unnamed:
            if p.pad_count == 1 and max(p.width, p.height) < 1.2:
                name = _next_index(used, "FID")
                p.match = "自动-基准"
            else:
                name = _next_index(used, "LED")
                p.match = "自动-阵列"
            p.refdes = name
            p.score = 0.35
            used.add(name)
        return
    for p in unnamed:
        kind = _prefix_kind(
            Component(
                x=p.x,
                y=p.y,
                rotation=p.rotation,
                pad_count=p.pad_count,
                width=p.width,
                height=p.height,
            )
        )
        name = _next_index(used, kind)
        p.refdes = name
        p.score = 0.3
        p.match = "自动-几何"
        used.add(name)
