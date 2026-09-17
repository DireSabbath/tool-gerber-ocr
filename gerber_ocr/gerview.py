"""Gerber 焊盘聚类与位号几何启发式（对照羽华 GerView 的封装规则）。"""

from __future__ import annotations

PACKAGE_OPTIMIZE_LED_FIRST = True
CHIP_PREFIX = "LCR"
ANGLE_ERROR_DEG = 0.02
ARRAY_ANGLE_ERROR_DEG = 0.002
CHIP_KINDS = frozenset({"R", "C", "L", "RX", "CX", "RS", "RL"})
LED_PREFIX = "LED"
PRIM_TOL_MM = 0.02
INCLUDE_SAMPLES = True
AM_SAMPLE_COUNT = 16
SAME_MATERIAL_PAD_ALGO = 3
# YHBomCad.ini CoordinateRange: max mm to treat two same-size pads as one part.
COORDINATE_RANGE_MM = 4.0


def is_chip_refdes(text: str) -> bool:
    """True when the designator is Chip (L/C/R prefixes), not LED/IC."""
    s = (text or "").upper()
    if not s:
        return False
    if s.startswith(LED_PREFIX):
        return False
    return s[:1] in CHIP_PREFIX or s.startswith(("RX", "CX", "RS", "RL"))


def looks_like_led_package(*, pad_count: int, width: float, height: float) -> bool:
    """LED-first package heuristic (2835/5050 radial), not 0402 chip or electrolytic can."""
    if pad_count != 2:
        return False
    span = max(abs(width), abs(height))
    thin = min(abs(width), abs(height))
    if thin < 1.15 or span > 6.5:
        return False
    ratio = thin / max(span, 1e-9)
    # 111 径向灯珠约 0.57–0.68；电解电容圆罐 ~0.95，不能当 LED。
    if ratio < 0.55 or ratio > 0.88:
        return False
    return 2.4 <= span <= 5.8


def looks_like_lamp_quad(*, pad_count: int, width: float, height: float) -> bool:
    """4-pad lamp LED body (compact square), not two neighboring 111 pairs."""
    if pad_count != 4:
        return False
    span = max(abs(width), abs(height))
    thin = min(abs(width), abs(height))
    if thin < 2.2 or span < 3.8 or span > 5.8:
        return False
    if thin / max(span, 1e-9) < 0.45:
        return False
    return True


def snap_angle(deg: float, err: float = ANGLE_ERROR_DEG) -> float:
    r = float(deg) % 360.0
    if r < 0:
        r += 360.0
    for target in (0.0, 90.0, 180.0, 270.0, 360.0):
        if min(abs(r - target), abs(r - target + 360.0), abs(r - target - 360.0)) <= err:
            return 0.0 if target == 360.0 else target
    return r


def cardinal_angle(deg: float) -> float:
    """Nearest SMT cardinal 0/90/180/270, keeping 0 vs 180 pin-1 polarity."""
    r = float(deg) % 360.0
    if r < 0:
        r += 360.0
    best = 0.0
    best_d = 400.0
    for target in (0.0, 90.0, 180.0, 270.0):
        d = min(abs(r - target), 360.0 - abs(r - target))
        if d < best_d:
            best_d = d
            best = target
    return best


def array_angle_ok(delta_deg: float, err: float = ARRAY_ANGLE_ERROR_DEG) -> bool:
    return abs(float(delta_deg)) <= err or abs(abs(float(delta_deg)) - 90.0) <= err


def same_material_pad_key(w: float, h: float, algo: int = SAME_MATERIAL_PAD_ALGO) -> tuple:
    step = 0.05 if algo >= 3 else 0.1
    a, b = sorted((abs(float(w)), abs(float(h))))
    return (round(a / step) * step, round(b / step) * step)
