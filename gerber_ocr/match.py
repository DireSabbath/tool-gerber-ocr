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


def match_hits_to_components(
    components: list[Component],
    hits: list[OcrHit],
    *,
    max_dist: float = 8.5,
) -> list[Placement]:
    unused = [h for h in hits if h.text and REFDES_RE.match(h.text)]
    unused.sort(key=lambda h: -h.score)
    assigned_hit: set[int] = set()
    placements: list[Placement] = []

    for comp in components:
        best_i = -1
        best_d = max_dist
        best_score = -1.0
        for i, h in enumerate(unused):
            if i in assigned_hit:
                continue
            d = math.hypot(h.x - comp.x, h.y - comp.y)
            if h.source == "roi-ocr":
                d = min(d, 0.25)
            if d > max_dist:
                continue
            sc = h.score - d * 0.03
            if d < best_d - 0.12 or (abs(d - best_d) < 0.12 and sc > best_score):
                best_i, best_d, best_score = i, d, sc
        if best_i >= 0:
            h = unused[best_i]
            assigned_hit.add(best_i)
            placements.append(
                Placement(
                    refdes=h.text,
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

    fill_unmatched(placements, components)

    used_comp = {(round(p.x, 3), round(p.y, 3)) for p in placements}
    for i, h in enumerate(unused):
        if i in assigned_hit:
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
