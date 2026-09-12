"""GerView / YuHua SMT matching rules (from GerViewConfig_Config.xml).

Reference-only constants and helpers. Do not copy SQL/MES secrets from the install zip.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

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
YAMAHA_RETRY_MODE = "\u7ec4"
YAMAHA_BOARD_FIX = "\u5916\u5f62\u57fa\u51c6"
F4_ADD_REFDES_AUTO = True
_REF_PREFIX = re.compile(r"^([A-Za-z]+)")
KEEP_SIZE_ON_BOM_REMATCH = True
ORIGIN_STAYS = True
AUTO_BOARD_SIZE_AFTER_ORIGIN = True
PRINT_MAP_AUTO_CENTER = True
AUTO_CONVERT_UNITS = True
PACKAGE_NAME_TO_MATERIAL = True
POLARITY_DEFAULT = "Left"
SIEMENS_GROUP = "YH_System"
OUTPUT_PANEL_COUNT = True
PRIM_TOL_MM = 0.02
INCLUDE_SAMPLES = True
AM_SAMPLE_COUNT = 16

# BomArrangeConfig_Config.xml
BOM_ARRANGE_SEP = "-"
BOM_ARRANGE_ORDER = ("package", "param", "tol", "volt", "material")
BOM_ARRANGE_MARK = True
BOM_ARRANGE_MARK_AFTER = False

# MaterialListConfig_Config.xml (SMT \u751f\u4ea7\u7ba1\u7406\u7cfb\u7edf \u7ad9\u4f4d\u8868)
MES_MACHINES = ("S1NPM", "S2NPM")
MES_SIDES = ("T", "B", "TB")
MES_JOB_STATUSES = ("\u5f85\u751f\u4ea7", "\u751f\u4ea7\u4e2d", "\u5b8c\u6210")
MES_JOB_STATUS = MES_JOB_STATUSES[0]
STATION_COMPANY = "\u6df1\u5733\u5e02\u7fbd\u534e\u6570\u5b57\u79d1\u6280\u6709\u9650\u516c\u53f8"
STATION_HEADER = {
    "company_cell": "A1",
    "program_cell": "C3",
    "list_no_cell": "E3",
    "area_cell": "C5",
    "customer_cell": "C4",
    "date_cell": "F4",
    "count_cell": "F5",
    "start_row": 7,
}
STATION_COLUMNS = {
    "station": 1,
    "feeder": 2,
    "material": 3,
    "desc": 4,
    "refdes": 5,
    "qty": 6,
    "note": 7,
}
BOARD_ENTRY_DEGS = (0.0, 90.0, 180.0, 270.0)
PRODUCTION_LINES = ("\u751f\u4ea7\u7ebf3", "1-yg200", "YSUPLine3-555")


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


def looks_like_lamp_quad(*, pad_count: int, width: float, height: float) -> bool:
    """SMT-MES 4-pad lamp LED body (compact square), not two neighboring 111 pairs."""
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


def array_angle_ok(delta_deg: float, err: float = ARRAY_ANGLE_ERROR_DEG) -> bool:
    return abs(float(delta_deg)) <= err or abs(abs(float(delta_deg)) - 90.0) <= err


def same_material_pad_key(w: float, h: float, algo: int = SAME_MATERIAL_PAD_ALGO) -> tuple:
    """Algo 3: quantize pad size so same-material pads share a coordinate bucket."""
    step = 0.05 if algo >= 3 else 0.1
    a, b = sorted((abs(float(w)), abs(float(h))))
    return (round(a / step) * step, round(b / step) * step)


def convert_units(value: float, src: str = "mm", dst: str = "mm") -> float:
    """GerView \u662f\u5426\u81ea\u52a8\u8f6c\u6362\u5750\u6807\u5355\u4f4d: mm / inch / mil."""
    if not AUTO_CONVERT_UNITS:
        return float(value)
    table = {"mm": 1.0, "inch": 25.4, "in": 25.4, "mil": 0.0254}
    a = table.get((src or "mm").lower(), 1.0)
    b = table.get((dst or "mm").lower(), 1.0)
    return float(value) * a / b


def polarity_offset(width: float, height: float, where: str = POLARITY_DEFAULT) -> tuple[float, float]:
    """IPC-style polarity mark at Left/Right/Top/Bottom of the body."""
    w, h = abs(float(width)), abs(float(height))
    loc = (where or "Left").title()
    if loc == "Right":
        return (w / 2.0, 0.0)
    if loc == "Top":
        return (0.0, h / 2.0)
    if loc == "Bottom":
        return (0.0, -h / 2.0)
    return (-w / 2.0, 0.0)


def arrange_bom_name(
    *,
    package: str = "",
    param: str = "",
    tol: str = "",
    volt: str = "",
    material: str = "",
    mark: str = "",
    sep: str = BOM_ARRANGE_SEP,
) -> str:
    """BOM \u6574\u7406: \u5c01\u88c5-\u53c2\u6570-\u8bef\u5dee-\u4f0f\u6570-\u6750\u8d28."""
    fields = {
        "package": str(package or "").strip(),
        "param": str(param or "").strip(),
        "param_tol": str(tol or "").strip(),
        "tol": str(tol or "").strip(),
        "volt": str(volt or "").strip(),
        "material": str(material or "").strip(),
    }
    parts = [fields[k] for k in BOM_ARRANGE_ORDER if fields.get(k)]
    if BOM_ARRANGE_MARK and mark:
        if BOM_ARRANGE_MARK_AFTER:
            parts.append(str(mark).strip())
        else:
            parts.insert(0, str(mark).strip())
    return sep.join(p for p in parts if p)


def parse_bom_fields(text: str, sep: str = BOM_ARRANGE_SEP) -> dict[str, str]:
    """Split a GerView-arranged part name back into fields (best-effort)."""
    bits = [b.strip() for b in str(text or "").split(sep) if b.strip()]
    keys = list(BOM_ARRANGE_ORDER)
    out = {k: "" for k in keys}
    for i, key in enumerate(keys):
        if i < len(bits):
            out[key] = bits[i] if i < len(keys) - 1 else sep.join(bits[i:])
    return out


def material_from_package(package: str, current: str = "") -> str:
    """\u9009\u62e9\u5c01\u88c5\u540d\u79f0\u81ea\u52a8\u4fee\u6539\u6599\u53f7\u4e3a\u5c01\u88c5\u540d."""
    if not PACKAGE_NAME_TO_MATERIAL:
        return current
    pkg = str(package or "").strip()
    return pkg or current


def board_entry_deg(raw) -> float:
    try:
        deg = float(str(raw).replace("\u00b0", "").strip() or 0)
    except (TypeError, ValueError):
        deg = 0.0
    r = deg % 360.0
    if r < 0:
        r += 360.0
    for t in BOARD_ENTRY_DEGS:
        if abs(r - t) <= 0.5 or abs(r - t - 360) <= 0.5:
            return t
    return snap_angle(r, 1.0)


def next_refdes(placements, seed: str = "") -> str:
    """F4 insert: next designator from the seed prefix (GerView F4_ADD_REFDES_AUTO)."""
    text = str(seed or "").strip()
    if not text:
        for p in reversed(list(placements or [])):
            name = str(getattr(p, "refdes", "") or "")
            if name:
                text = name
                break
    if not F4_ADD_REFDES_AUTO:
        return text or "P1"
    m = _REF_PREFIX.match(text or "P")
    prefix = m.group(1) if m else "P"
    nmax = 0
    pref_u = prefix.upper()
    plen = len(prefix)
    for p in placements or []:
        name = str(getattr(p, "refdes", "") or "")
        if name.upper().startswith(pref_u):
            tail = name[plen:]
            if tail.isdigit():
                nmax = max(nmax, int(tail))
    return "{0}{1}".format(prefix, nmax + 1)


def extra_get(item, *keys: str, default: str = "") -> str:
    extra = dict(getattr(item, "extra", None) or {})
    for key in keys:
        val = extra.get(key)
        if val not in (None, ""):
            return str(val)
        if hasattr(item, key):
            hit = getattr(item, key)
            if hit not in (None, ""):
                return str(hit)
    return default


@dataclass
class OriginSpec:
    x: float = 0.0
    y: float = 0.0
    condition: str = ORIGIN_AUTO
    corner: str = ORIGIN_CORNER


def auto_origin(placements, *, selected=None, pads=None, bounds=None) -> OriginSpec:
    """\u81ea\u52a8\u539f\u70b9\u6761\u4ef6=\u9009\u62e9\u7684\u710a\u76d8, \u4f4d\u7f6e=\u5de6\u4e0b."""
    seed = None
    if selected:
        first = selected[0]
        if isinstance(first, int):
            if 0 <= first < len(placements or []):
                seed = placements[first]
        else:
            seed = first
    if seed is not None:
        return OriginSpec(float(seed.x), float(seed.y), ORIGIN_AUTO, ORIGIN_CORNER)
    pts: list[tuple[float, float]] = []
    for p in placements or []:
        pts.append((float(p.x), float(p.y)))
        for pad in getattr(p, "pads", None) or ():
            pts.append((float(pad[0]), float(pad[1])))
    for pad in pads or []:
        pts.append((float(pad[0]), float(pad[1])))
    if bounds:
        xmin, ymin, xmax, ymax = (float(v) for v in bounds)
        pts.append((xmin, ymin))
        pts.append((xmax, ymax))
    if not pts:
        return OriginSpec()
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    if ORIGIN_CORNER == "bottom-left":
        return OriginSpec(min(xs), min(ys), ORIGIN_AUTO, ORIGIN_CORNER)
    if ORIGIN_CORNER == "bottom-right":
        return OriginSpec(max(xs), min(ys), ORIGIN_AUTO, ORIGIN_CORNER)
    if ORIGIN_CORNER == "top-left":
        return OriginSpec(min(xs), max(ys), ORIGIN_AUTO, ORIGIN_CORNER)
    return OriginSpec(max(xs), max(ys), ORIGIN_AUTO, ORIGIN_CORNER)


def is_skipped(p) -> bool:
    v = str(extra_get(p, "skip", "\u8df3\u8fc7") or "").strip().lower()
    return v in {"1", "true", "yes", "y", "skip", "\u8df3\u8fc7"}


def placement_run_key(p) -> tuple:
    """SMT run order: chips (R/C/L) first, then LED, then ICs; skipped last."""
    skip = 1 if is_skipped(p) else 0
    ref = str(getattr(p, "refdes", "") or "").upper()
    w = float(getattr(p, "width", 0) or 0)
    h = float(getattr(p, "height", 0) or 0)
    n = int(getattr(p, "pad_count", 0) or len(getattr(p, "pads", ()) or ()) or 0)
    try:
        seq = int(str(extra_get(p, "seq") or "").strip())
    except ValueError:
        seq = 10**9
    if is_chip_refdes(ref):
        return (skip, 0, seq, max(w, h), ref)
    if ref.startswith(LED_PREFIX) or looks_like_led_package(pad_count=max(n, 2), width=w, height=h):
        return (skip, 1, seq, max(w, h), ref)
    return (skip, 2, seq, -n, ref)


def optimize_path(placements, *, start=None) -> int:
    """Nearest-neighbor pickup order within GerView chip/LED/IC groups."""
    groups: dict[tuple, list] = {}
    for p in placements or []:
        if is_skipped(p):
            continue
        key = placement_run_key(p)[:2]
        groups.setdefault(key, []).append(p)
    if start is None:
        cx = cy = 0.0
    else:
        cx, cy = float(start[0]), float(start[1])
    seq = 1
    n = 0
    for key in sorted(groups):
        left = list(groups[key])
        while left:
            j = min(
                range(len(left)),
                key=lambda i: (float(left[i].x) - cx) ** 2 + (float(left[i].y) - cy) ** 2,
            )
            p = left.pop(j)
            extra = dict(getattr(p, "extra", None) or {})
            extra["seq"] = str(seq)
            p.extra = extra
            cx, cy = float(p.x), float(p.y)
            seq += 1
            n += 1
    return n


def sort_for_run(placements):
    return sorted(list(placements or []), key=placement_run_key)


def for_run(placements):
    """Placements that still mount (skip flag off)."""
    return [p for p in sort_for_run(placements) if not is_skipped(p)]


def panel_count(placements) -> int:
    tiles = {extra_get(p, "tile", "tile_i", "\u62fc\u5757") for p in placements or []}
    tiles.discard("")
    return max(len(tiles), 1)


@dataclass
class GerViewState:
    """Runtime GerView job flags shared by CLI and WinForms."""

    side: str = "T"
    board_entry: float = 0.0
    line: str = ""
    lock_cross: bool = False
    abs_status: bool = False
    hide_array: bool = False
    graphic_mode: bool = False
    follow_rot: bool = False
    measure_a: tuple[float, float] | None = None
    align_a: tuple[float, float] | None = None
    origin: OriginSpec = field(default_factory=OriginSpec)
