"""把 OCR 位号与焊盘簇坐标一一对应。"""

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
    max_dist: float = 5.5,
) -> list[Placement]:
    unused = [h for h in hits if h.text]
    # 优先标准位号
    unused.sort(key=lambda h: (0 if REFDES_RE.match(h.text) else 1, -h.score))
    assigned_hit: set[int] = set()
    placements: list[Placement] = []

    for comp in components:
        best_i = -1
        best_d = max_dist
        best_score = -1.0
        for i, h in enumerate(unused):
            if i in assigned_hit:
                continue
            if not REFDES_RE.match(h.text):
                continue
            d = math.hypot(h.x - comp.x, h.y - comp.y)
            # ROI 命中已经在元件中心
            if h.source == "roi-ocr":
                d = min(d, 0.2)
            if d > max_dist:
                continue
            sc = h.score - d * 0.04
            if REFDES_RE.match(h.text):
                sc += 0.2
            if d < best_d - 0.15 or (abs(d - best_d) < 0.15 and sc > best_score):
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

    # 未匹配到焊盘的 OCR 位号也保留（纯丝印文字）
    for i, h in enumerate(unused):
        if i in assigned_hit:
            continue
        if not REFDES_RE.match(h.text):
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
