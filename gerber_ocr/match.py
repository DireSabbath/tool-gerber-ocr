"""把 OCR 位号与焊盘簇坐标一一对应，未命中的按几何补全以覆盖全部元件。"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .gerview import (
    CHIP_KINDS,
    PACKAGE_OPTIMIZE_LED_FIRST,
    is_chip_refdes,
    looks_like_led_package,
    looks_like_lamp_quad,
    snap_angle,
)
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
    pads: list[tuple[float, float, float, float]] = field(default_factory=list)
    part: str = ""
    library: str = ""
    material: str = ""
    extra: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        return {
            "位号": self.refdes,
            "X(mm)": round(self.x, 4),
            "Y(mm)": round(self.y, 4),
            "旋转": int(round(self.rotation)),
            "焊盘数": self.pad_count,
            "宽度(mm)": round(self.width, 4),
            "高度(mm)": round(self.height, 4),
            "置信度": round(self.score, 3),
            "匹配": self.match,
            "OCR原文": self.ocr_text,
        }


def _q(value: float, step: float) -> float:
    return round(round(float(value) / step) * step, 3)


def group_key(item) -> tuple:
    """按焊盘数量、焊盘大小和封装外形分组（与位号无关）。"""
    pads = tuple(getattr(item, "pads", None) or ())
    w = float(getattr(item, "width", 0) or 0)
    h = float(getattr(item, "height", 0) or 0)
    n = len(pads) or int(getattr(item, "pad_count", 0) or 0)
    span = (_q(min(w, h), 1.0), _q(max(w, h), 1.0))
    if pads:
        mins = [min(float(p[2]), float(p[3])) for p in pads]
        maxs = [max(float(p[2]), float(p[3])) for p in pads]
        pad = (_q(sum(mins) / len(mins), 0.2), _q(sum(maxs) / len(maxs), 0.2))
        return ("p", n, pad, span)
    return ("s", n, span)


_group_key = group_key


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
            # 两只大焊盘的电解电容，R/C/L 不要抢 EC2
            if span >= 4.8 and min(comp.width, comp.height) >= 1.35:
                return 18.0
            if pref == "L" and span >= 3.4 and min(comp.width, comp.height) >= 1.35:
                return 16.0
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
        if pref == "F" and n == 2:
            led = looks_like_led_package(
                pad_count=n, width=comp.width, height=comp.height
            )
            if led or max(comp.width, comp.height) <= 2.5:
                return 0.0
        return 18.0
    if pref == "EC":
        span = max(comp.width, comp.height)
        if n == 1:
            return 40.0
        if n == 2 and span >= 3.5:
            return 0.0
        if n == 2:
            return 9.0
        if n <= 4:
            return 12.0
        return 12.0
    if pref == "NTC":
        span = max(comp.width, comp.height)
        if n <= 2 and span >= 4.0:
            return 16.0
        if n <= 2:
            return 0.0
        return 10.0
    if pref in ("B", "SW"):
        # 6 脚轻触开关，不要抢旁边的 2 脚阻容
        if n >= 5:
            return 0.0
        return 24.0
    if pref in ("S", "M", "W", "K", "X"):
        return 30.0
    if not is_chip_refdes(text) and n == 2:
        span = max(comp.width, comp.height)
        thin = min(comp.width, comp.height)
        if looks_like_led_package(pad_count=n, width=comp.width, height=comp.height):
            return 0.0 if pref == "LED" else 4.0
        if span <= 2.2 and thin <= 1.2:
            return 28.0
    if pref == "LED":
        if looks_like_led_package(pad_count=n, width=comp.width, height=comp.height):
            return 0.0
        return 10.0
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
        return 8.0
    if pref == "Q" and n == 3:
        return 10.0
    if pref in ("B", "SW") and n >= 5:
        return 8.0
    if pref in ("R", "C", "L", "RX", "CX", "RS", "RL", "EC", "NTC") and n == 2:
        return 14.0
    if pref == "NTC" and n == 1:
        return 8.0
    if pref in ("R", "C", "L", "EC") and n in (3, 4):
        return 8.0
    return base


def _cardinal_deg(rot: float) -> float:
    r = abs(float(rot)) % 180.0
    return min(r, abs(180.0 - r))


def _prefix_rank(text: str) -> int:
    pref = _hit_prefix(text)
    if PACKAGE_OPTIMIZE_LED_FIRST and pref == "LED":
        return -1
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


def _connector_is_vertical(comp) -> bool:
    if int(getattr(comp, "pad_count", 0) or 0) != 4:
        return False
    span = max(float(comp.width), float(comp.height))
    thin = min(float(comp.width), float(comp.height))
    if span < 4.5 or thin > 1.2:
        return False
    r = abs(float(comp.rotation)) % 180.0
    if 45.0 <= r < 135.0:
        return True
    return float(comp.height) > float(comp.width)


def _lock_j1_connectors(placements: list[Placement]) -> None:
    """拼板多数票不能把横排 J1B 改回 J1A：按封装朝向锁定。"""
    for p in placements:
        if p.pad_count != 4 or p.refdes not in ("J1A", "J1B"):
            continue
        span = max(p.width, p.height)
        thin = min(p.width, p.height)
        if span < 4.5 or thin > 1.2:
            continue
        want = "J1A" if _connector_is_vertical(p) else "J1B"
        if p.refdes != want:
            p.refdes = want


def _refdes_for_comp(text: str, comp: Component) -> str:
    """竖排 4 脚连接器为 J1A，横排为 J1B（OCR 常把 A/B 读反）。"""
    pref = _hit_prefix(text)
    n = comp.pad_count
    span = max(comp.width, comp.height)
    thin = min(comp.width, comp.height)
    if text in ("J1A", "J1B") and n == 4 and span >= 4.5 and thin <= 1.2:
        return "J1A" if _connector_is_vertical(comp) else "J1B"
    # RapidOCR 常把灯珠旁的 R 读成 F；2 脚 LED/小阻容上的 F 按工业习惯当 R。
    if pref == "F" and n == 2 and len(text) >= 2 and text[1:].isdigit():
        led = looks_like_led_package(
            pad_count=n, width=comp.width, height=comp.height
        )
        chip = span <= 2.5
        if led or chip:
            return "R" + text[1:]
    if pref in ("B", "SW") and n >= 5 and len(text) >= 3 and text[-1] in "CST" and text[-2].isdigit():
        # B2C：270° OCR 把旁边的 C 粘到按键位号上
        return text[:-1]
    return text


def _comp_extra(comp: Component) -> dict:
    extra: dict = {}
    pins = str(getattr(comp, "pins", "") or "").strip()
    if pins:
        extra["pins"] = pins
        extra["pin"] = pins.split(",")[0].strip()
    return extra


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
            elif PACKAGE_OPTIMIZE_LED_FIRST and pref == "LED":
                if looks_like_led_package(pad_count=n, width=comp.width, height=comp.height):
                    cost -= 2.2
                else:
                    cost += 1.5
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
            if pref in ("B", "SW"):
                if n < 5 or d > 10.0:
                    continue
                if best is None or d < best[0]:
                    best = (d, ci)
                continue
            if pref == "F" and n == 2:
                led = looks_like_led_package(
                    pad_count=n, width=comp.width, height=comp.height
                )
                chip = max(comp.width, comp.height) <= 2.5
                if (led or chip) and d <= 14.0:
                    if best is None or d < best[0]:
                        best = (d, ci)
                continue
            if pref in ("TP", "D", "F", "FID"):
                if n != 1 or d > 6.0:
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
            if pref in ("R", "C", "L") and n == 2 and span >= 4.8 and thin >= 1.35:
                continue
            if pref == "EC" and n == 1:
                continue
            if pref == "NTC" and n == 2 and span >= 4.0:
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
        x2 = str(getattr(comp, "refdes", "") or "").strip()
        extra = _comp_extra(comp)
        if ci in chosen:
            h = unused[chosen[ci]]
            placements.append(
                Placement(
                    refdes=x2 or _refdes_for_comp(h.text, comp),
                    x=comp.x,
                    y=comp.y,
                    rotation=snap_angle(comp.rotation),
                    pad_count=comp.pad_count,
                    width=comp.width,
                    height=comp.height,
                    score=h.score if not x2 else max(h.score, 0.9),
                    match="X2" if x2 else h.source,
                    ocr_text=h.text,
                    source=comp.source,
                    pads=list(comp.pads or ()),
                    part=str(getattr(comp, "part", "") or ""),
                    extra=extra,
                )
            )
        else:
            placements.append(
                Placement(
                    refdes=x2,
                    x=comp.x,
                    y=comp.y,
                    rotation=snap_angle(comp.rotation),
                    pad_count=comp.pad_count,
                    width=comp.width,
                    height=comp.height,
                    score=0.9 if x2 else 0.0,
                    match="X2" if x2 else "坐标未匹配",
                    source=comp.source,
                    pads=list(comp.pads or ()),
                    part=str(getattr(comp, "part", "") or ""),
                    extra=extra,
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
                rotation=snap_angle(h.rotation),
                pad_count=0,
                width=h.width,
                height=h.height,
                score=h.score,
                match="仅丝印",
                ocr_text=h.text,
                source="silk",
            )
        )
    reconcile_panel_refdes(placements)
    _lock_j1_connectors(placements)
    placements.sort(key=lambda p: (p.refdes == "", p.refdes, -p.y, p.x))
    return placements


def _prefix_kind(comp: Component) -> str:
    n = comp.pad_count
    span = max(comp.width, comp.height)
    if n >= 8:
        return "U"
    if 5 <= n <= 7 and min(comp.width, comp.height) >= 2.0:
        return "B"
    if n >= 4:
        if looks_like_lamp_quad(pad_count=n, width=comp.width, height=comp.height):
            return "LED"
        return "J"
    if n == 3:
        return "Q"
    if n == 2:
        if PACKAGE_OPTIMIZE_LED_FIRST and looks_like_led_package(
            pad_count=n, width=comp.width, height=comp.height
        ):
            return "LED"
        if span >= 4.5 and min(comp.width, comp.height) >= 4.0:
            return "EC"
        if span >= 3.5:
            return "L"
        return "R"
    if n == 1:
        if 4.6 <= span <= 6.5 and abs(comp.width - comp.height) < 0.6:
            return "H"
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
    # 焊盘层（钢网-TP）上 SOT/三脚件很多，也不是灯珠圆阵
    if sum(1 for c in comps if c.pad_count == 3) >= 8:
        return False
    two = sum(1 for c in comps if c.pad_count == 2)
    four_led = sum(
        1
        for c in comps
        if looks_like_lamp_quad(pad_count=c.pad_count, width=c.width, height=c.height)
    )
    if (two + four_led) < max(30, len(comps) * 0.45):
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
            span = max(p.width, p.height)
            near_round = abs(p.width - p.height) < 0.6
            if p.pad_count == 1 and 4.6 <= span <= 6.5 and near_round:
                name = _next_index(used, "H")
                p.match = "自动-孔"
            elif p.pad_count == 1:
                name = _next_index(used, "TP")
                p.match = "自动-测试点"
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


def _mod_pitch(v: float, pitch: float) -> float:
    p = float(pitch)
    if p <= 1e-6:
        return v
    r = v % p
    return r if r >= 0 else r + p


def _detect_panel_pitches(placements: list[Placement]) -> tuple[float, float] | None:
    """从重复的丝印位号估计拼板列距/行距。票数不够则不是拼板。"""
    silk = [p for p in placements if p.match in ("silk-ocr", "roi-ocr") and p.pad_count > 0]
    by: dict[str, list[Placement]] = defaultdict(list)
    for p in silk:
        by[p.refdes].append(p)
    dxs: Counter[float] = Counter()
    dys: Counter[float] = Counter()
    for group in by.values():
        if len(group) < 2:
            continue
        xs = sorted({round(p.x, 1) for p in group})
        ys = sorted({round(p.y, 1) for p in group})
        for a, b in zip(xs, xs[1:]):
            d = round(abs(b - a), 1)
            if 30.0 <= d <= 160.0:
                dxs[d] += 1
        for a, b in zip(ys, ys[1:]):
            d = round(abs(b - a), 1)
            if 20.0 <= d <= 120.0:
                dys[d] += 1
    if not dxs or not dys:
        return None
    dx, nx = dxs.most_common(1)[0]
    dy, ny = dys.most_common(1)[0]
    if nx < 4 or ny < 4:
        return None
    return dx, dy


def _qmm(v: float, step: float = 0.2) -> float:
    return round(float(v) / step) * step


_REF_FAM_RE = re.compile(r"^([A-Z]+)(\d+)([A-Z]?)$")


def _collapse_refdes_votes(votes: Counter) -> Counter:
    """R20 与 R20S 是同一拼板位号，OCR 丢掉面别后缀时合并到带后缀的那一边。"""
    fam: dict[tuple[str, str], Counter] = defaultdict(Counter)
    leftover: Counter = Counter()
    for name, n in votes.items():
        m = _REF_FAM_RE.match(name)
        if not m or m.group(1) in ("B", "SW"):
            leftover[name] += n
            continue
        fam[(m.group(1), m.group(2))][name] += n
    out: Counter = Counter()
    for sub in fam.values():
        if len(sub) == 1:
            nm, n = next(iter(sub.items()))
            out[nm] += n
            continue
        suffixed = [(nm, n) for nm, n in sub.items() if nm[-1:].isalpha()]
        if suffixed:
            suffixed.sort(key=lambda t: (-t[1], t[0]))
            winner = suffixed[0][0]
        else:
            winner = sub.most_common(1)[0][0]
        out[winner] += sum(sub.values())
    out.update(leftover)
    return out


def reconcile_panel_refdes(placements: list[Placement]) -> None:
    """同一拼板位置上，用多数丝印名覆盖漏识/误读的那几联。"""
    pitches = _detect_panel_pitches(placements)
    if not pitches:
        return
    dx, dy = pitches
    groups: dict[tuple, list[Placement]] = defaultdict(list)
    for p in placements:
        if p.pad_count <= 0:
            continue
        key = (
            p.pad_count,
            _qmm(p.width),
            _qmm(p.height),
            _qmm(_mod_pitch(p.x, dx)),
            _qmm(_mod_pitch(p.y, dy)),
        )
        groups[key].append(p)
    for members in groups.values():
        if len(members) < 2:
            continue
        votes: Counter[str] = Counter()
        sources: dict[str, Placement] = {}
        for p in members:
            if p.match not in ("silk-ocr", "roi-ocr") or not p.refdes:
                continue
            votes[p.refdes] += 1
            prev = sources.get(p.refdes)
            if prev is None or p.score > prev.score:
                sources[p.refdes] = p
        if not votes:
            parts = [p for p in members if p.pad_count >= 2 and str(p.match).startswith("自动")]
            if len(parts) == len(members) and len(parts) >= 2:
                name = sorted(p.refdes for p in parts if p.refdes)[0]
                for p in members:
                    p.refdes = name
                    if not str(p.match).startswith("panel") and p.match not in ("silk-ocr", "roi-ocr"):
                        p.match = "panel-ocr"
                    p.ocr_text = p.ocr_text or name
                    p.score = max(0.3, p.score)
            continue
        votes = _collapse_refdes_votes(votes)
        name, n_win = votes.most_common(1)[0]
        n_second = votes.most_common(2)[1][1] if len(votes) > 1 else 0
        # SMT-MES 拼板：槽位里唯一丝印名即可步进到各联。要求两次命中会把
        # 只识出 1/6 的 J1B 这类连接器整组丢掉。
        if n_win <= n_second:
            continue
        src = sources[name]
        for p in members:
            if p.refdes == name and p.match in ("silk-ocr", "roi-ocr", "panel-ocr"):
                continue
            p.refdes = name
            p.match = "panel-ocr"
            p.ocr_text = src.ocr_text or name
            p.score = max(0.4, src.score * 0.85)
