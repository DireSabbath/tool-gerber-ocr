"""GerView / YuHua SMT matching rules (from GerViewConfig_Config.xml).

Reference-only constants. Do not copy SQL/MES secrets from the install zip.
"""

from __future__ import annotations

import math

# GerViewConfig_Config.xml
SELECT_CROSS_MM = 0.2
SAME_MATERIAL_PAD_ALGO = 3
PACKAGE_OPTIMIZE_LED_FIRST = True
RECOGNIZE_NON_CHIP = True
CHIP_PREFIX = "LCR"
ANGLE_ERROR_DEG = 0.02
ARRAY_ANGLE_ERROR_DEG = 0.002
ORIGIN_AUTO = "selected-pad"
ORIGIN_CORNER = "bottom-left"
COORD_LAYER_COLOR = 0xFFFF0000
COORD_LAYER_ALPHA = 50
CHIP_KINDS = frozenset({"R", "C", "L", "RX", "CX", "RS", "RL"})
LED_PREFIX = "LED"


def is_chip_refdes(text: str) -> bool:
    """True when the designator is Chip (L/C/R prefixes), not LED/IC."""
    s = (text or "").upper()
    if not s:
        return False
    if s.startswith(LED_PREFIX):
        return False
    return s[:1] in CHIP_PREFIX or s.startswith(("RX", "CX", "RS", "RL"))


def looks_like_led_package(*, pad_count: int, width: float, height: float) -> bool:
    """LED-first package heuristic (2835/5050 radial), not 0402 chip."""
    if pad_count != 2:
        return False
    span = max(width, height)
    thin = min(width, height)
    if thin < 1.15 or span > 6.5:
        return False
    if thin / max(span, 1e-9) < 0.70:
        return False
    return 2.4 <= span <= 5.8


def snap_angle(deg: float, err: float = ANGLE_ERROR_DEG) -> float:
    r = float(deg) % 360.0
    if r < 0:
        r += 360.0
    for target in (0.0, 90.0, 180.0, 270.0, 360.0):
        if min(abs(r - target), abs(r - target + 360.0), abs(r - target - 360.0)) <= err:
            return 0.0 if target == 360.0 else target
    return r


def array_angle_ok(delta_deg: float, err: float = ARRAY_ANGLE_ERROR_DEG) -> bool:
    return abs(float(delta_deg)) <= err or abs(abs(float(delta_deg)) - 90.0) <= err


def same_material_pad_key(w: float, h: float, algo: int = SAME_MATERIAL_PAD_ALGO) -> tuple:
    """Algo 3: quantize pad size so same-material pads share a coordinate bucket."""
    step = 0.05 if algo >= 3 else 0.1
    a, b = sorted((abs(float(w)), abs(float(h))))
    return (round(a / step) * step, round(b / step) * step)
