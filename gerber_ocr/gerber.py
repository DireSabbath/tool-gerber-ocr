"""RS-274X Gerber 解析：焊盘闪烁、填充区域、层名与极性。"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


COORD_RE = re.compile(
    r"(?:G0(?P<interp>[123]))?"
    r"(?:X(?P<x>-?\d+))?"
    r"(?:Y(?P<y>-?\d+))?"
    r"(?:I(?P<i>-?\d+))?"
    r"(?:J(?P<j>-?\d+))?"
    r"(?:D0(?P<d>[123]))?"
    r"\*$"
)
ADD_RE = re.compile(
    r"%ADD(\d+)([A-Za-z]),([0-9.]+)(?:X([0-9.]+))?(?:X([0-9.]+))?\*%"
)


@dataclass(frozen=True)
class Aperture:
    dcode: int
    kind: str  # C / R / O / other
    width_mm: float
    height_mm: float


@dataclass
class Flash:
    layer: str
    x: float
    y: float
    width: float
    height: float
    kind: str
    dcode: int


@dataclass
class Draw:
    """D01 笔画（PCB 矢量字 / 走线），端点与线宽单位为 mm。"""

    layer: str
    x0: float
    y0: float
    x1: float
    y1: float
    width: float
    polarity: str = "D"

    @property
    def length(self) -> float:
        return math.hypot(self.x1 - self.x0, self.y1 - self.y0)

    @property
    def center(self) -> tuple[float, float]:
        return (self.x0 + self.x1) / 2.0, (self.y0 + self.y1) / 2.0


@dataclass
class Region:
    layer: str
    polarity: str  # D or C
    points: list[tuple[float, float]]

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return min(xs), min(ys), max(xs), max(ys)

    @property
    def width(self) -> float:
        x0, _, x1, _ = self.bbox
        return x1 - x0

    @property
    def height(self) -> float:
        _, y0, _, y1 = self.bbox
        return y1 - y0

    @property
    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.bbox
        return (x0 + x1) / 2.0, (y0 + y1) / 2.0

    @property
    def area(self) -> float:
        return self.width * self.height


@dataclass
class GerberLayer:
    path: str
    unit: str
    decimals: int
    apertures: dict[int, Aperture]
    flashes: list[Flash]
    regions: list[Region]
    draws: list[Draw] = field(default_factory=list)
    layers: list[str] = field(default_factory=list)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for f in self.flashes:
            xs.append(f.x)
            ys.append(f.y)
        for r in self.regions:
            x0, y0, x1, y1 = r.bbox
            xs.extend([x0, x1])
            ys.extend([y0, y1])
        for d in self.draws:
            xs.extend([d.x0, d.x1])
            ys.extend([d.y0, d.y1])
        if not xs:
            return 0.0, 0.0, 0.0, 0.0
        return min(xs), min(ys), max(xs), max(ys)


def _decode_coord(raw: str, decimals: int) -> float:
    return int(raw) / (10**decimals)


def parse_gerber(path: str | Path) -> GerberLayer:
    path = Path(path)
    text = path.read_text(encoding="latin-1", errors="replace")
    fs = re.search(r"%FS([LT])([AI])X(\d)(\d)Y(\d)(\d)\*%", text)
    if not fs:
        raise ValueError(f"无法解析坐标格式: {path}")
    x_dec = int(fs.group(4))
    y_dec = int(fs.group(6))
    if x_dec != y_dec:
        # 仍按 X 小数位处理，实际样本均为 X25Y25
        pass
    decimals = x_dec
    unit = "IN" if "%MOIN*%" in text else "MM"
    to_mm = 25.4 if unit == "IN" else 1.0

    apertures: dict[int, Aperture] = {}
    for m in ADD_RE.finditer(text):
        dcode = int(m.group(1))
        kind = m.group(2).upper()
        a = float(m.group(3))
        b = float(m.group(4)) if m.group(4) else a
        scale = 25.4 if unit == "IN" else 1.0
        apertures[dcode] = Aperture(dcode, kind, a * scale, b * scale)

    flashes: list[Flash] = []
    regions: list[Region] = []
    draws: list[Draw] = []
    layer_names: list[str] = []
    current_layer = path.stem
    polarity = "D"
    current_d: int | None = None
    x = y = 0.0
    in_region = False
    region_pts: list[tuple[float, float]] = []
    interp = "1"  # G01 linear
    op = "2"  # D02 move is default until D01/D03

    def aperture_width() -> float:
        ap = apertures.get(current_d or -1)
        if ap is None:
            return 0.15
        return max(ap.width_mm, ap.height_mm, 0.05)

    def emit_flash() -> None:
        ap = apertures.get(current_d or -1)
        if ap is None:
            flashes.append(Flash(current_layer, x, y, 0.2, 0.2, "C", current_d or 0))
        else:
            flashes.append(
                Flash(
                    current_layer,
                    x,
                    y,
                    ap.width_mm,
                    ap.height_mm,
                    ap.kind,
                    ap.dcode,
                )
            )

    def emit_draw(x0: float, y0: float, x1: float, y1: float) -> None:
        if abs(x1 - x0) < 1e-9 and abs(y1 - y0) < 1e-9:
            return
        draws.append(
            Draw(current_layer, x0, y0, x1, y1, aperture_width(), polarity)
        )

    def emit_arc(x0: float, y0: float, x1: float, y1: float, i: float, j: float, clockwise: bool) -> None:
        cx, cy = x0 + i, y0 + j
        r = math.hypot(x0 - cx, y0 - cy)
        if r < 1e-9:
            emit_draw(x0, y0, x1, y1)
            return
        a0 = math.atan2(y0 - cy, x0 - cx)
        a1 = math.atan2(y1 - cy, x1 - cx)
        if clockwise:
            if a1 >= a0:
                a1 -= 2 * math.pi
        else:
            if a1 <= a0:
                a1 += 2 * math.pi
        sweep = a1 - a0
        steps = max(8, min(64, int(abs(sweep) * r * 2) + 4))
        px, py = x0, y0
        for s in range(1, steps + 1):
            ang = a0 + sweep * s / steps
            nx, ny = cx + r * math.cos(ang), cy + r * math.sin(ang)
            emit_draw(px, py, nx, ny)
            px, py = nx, ny
        emit_draw(px, py, x1, y1)

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("%LN") and line.endswith("*%"):
            current_layer = line[3:-2]
            if current_layer not in layer_names:
                layer_names.append(current_layer)
            continue
        if line.startswith("%LP") and line.endswith("*%"):
            polarity = line[3]
            continue
        if line.startswith("%"):
            continue
        if line.startswith("G04"):
            continue
        if line in ("G74*", "G75*", "M02*", "M00*", "G90*", "G71*", "G70*"):
            continue
        if line in ("G01*", "G1*"):
            interp = "1"
            continue
        if line in ("G02*", "G2*"):
            interp = "2"
            continue
        if line in ("G03*", "G3*"):
            interp = "3"
            continue
        if line.startswith("G36"):
            in_region = True
            region_pts = []
            continue
        if line.startswith("G37"):
            if region_pts:
                regions.append(Region(current_layer, polarity, region_pts[:]))
            in_region = False
            region_pts = []
            continue

        # D01/D02/D03 是操作码，不是孔径
        mop = re.match(r"D0([123])\*$", line)
        if mop:
            op = mop.group(1)
            if not in_region and op == "3":
                emit_flash()
            continue

        m54 = re.match(r"(?:G54)?D(\d+)\*$", line)
        if m54:
            code = int(m54.group(1))
            if code >= 10:
                current_d = code
            elif code in (1, 2, 3):
                op = str(code)
                if not in_region and code == 3:
                    emit_flash()
            else:
                current_d = code
            continue

        m = COORD_RE.match(line)
        if not m:
            continue
        if m.group("interp"):
            interp = m.group("interp")
        ox, oy = x, y
        if m.group("x") is not None:
            x = _decode_coord(m.group("x"), decimals) * to_mm
        if m.group("y") is not None:
            y = _decode_coord(m.group("y"), y_dec) * to_mm
        i_off = (
            _decode_coord(m.group("i"), decimals) * to_mm if m.group("i") is not None else 0.0
        )
        j_off = (
            _decode_coord(m.group("j"), y_dec) * to_mm if m.group("j") is not None else 0.0
        )
        if m.group("d"):
            op = m.group("d")
        if in_region:
            region_pts.append((x, y))
            continue
        if op == "3":
            emit_flash()
        elif op == "1":
            if interp in ("2", "3") and (m.group("i") is not None or m.group("j") is not None):
                emit_arc(ox, oy, x, y, i_off, j_off, clockwise=interp == "2")
            else:
                emit_draw(ox, oy, x, y)

    return GerberLayer(
        path=str(path),
        unit=unit,
        decimals=decimals,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=layer_names or [path.stem],
    )


PASTE_HINTS = (
    "paste",
    "gtp",
    "gpb",
    "stp",
    "steel",
    "stencil",
    "钢网",
    "solderpaste",
    "cream",
)
SILK_HINTS = (
    "silk",
    "overlay",
    "gto",
    "gbo",
    "sy",
    "silkscreen",
    "ss",
    "legend",
    "丝印",
)
PAD_HINTS = ("tp", "pad", "gtl", "gbl", "copper", "cmp")
MASK_HINTS = ("gts", "gbs", "mask", "solderresist", "soldermask")
OUTLINE_HINTS = ("gko", "gm1", "gko", "outline", "profile", "border", "机械")


def _name_score(name: str, hints: Iterable[str]) -> int:
    n = name.lower()
    return sum(1 for h in hints if h.lower() in n)


def _suffix(name: str) -> str:
    n = name.lower()
    # LV46260.gtl.gbx → gtl；foo.gto → gto
    parts = Path(n).name.split(".")
    for ext in ("gto", "gbo", "gtp", "gbp", "gtl", "gbl", "gts", "gbs", "gko", "gm1", "gbr", "gbx", "ger"):
        if ext in parts:
            return ext
    return parts[-1] if parts else ""


def guess_roles(paths: list[str]) -> dict[str, list[str]]:
    """根据文件名与内容把 Gerber 分成 silk / paste / pads。"""
    parsed = [(p, parse_gerber(p)) for p in paths]
    roles: dict[str, list[str]] = {"silk": [], "paste": [], "pads": [], "outline": []}
    remaining: list[tuple[str, GerberLayer]] = []
    for p, g in parsed:
        name = Path(p).name
        low = name.lower()
        layers = " ".join(g.layers).lower()
        ext = _suffix(name)
        if "solderpaste" in layers or "paste" in layers:
            roles["paste"].append(p)
            continue
        if any(k in layers for k in ("silk", "overlay", "legend")):
            roles["silk"].append(p)
            continue
        # 扩展名优先，避免 .gts 被当成锡膏、.gtl 被当成 paste
        if ext in ("gto", "gbo") or "丝印" in name:
            roles["silk"].append(p)
            continue
        # 钢网-SY.GBR；不要把 .gts 误判成 SY
        if re.search(r"(^|[^a-z])sy([^a-z]|$)", low):
            roles["silk"].append(p)
            continue
        if ext in ("gtp", "gbp"):
            roles["paste"].append(p)
            continue
        if ext in ("gtl", "gbl"):
            roles["pads"].append(p)
            continue
        if ext in ("gts", "gbs") or _name_score(low, MASK_HINTS):
            roles["silk"].append(p)
            continue
        if ext in ("gko", "gm1") or _name_score(low, OUTLINE_HINTS):
            roles["outline"].append(p)
            continue
        silk_s = _name_score(name, SILK_HINTS)
        paste_s = _name_score(name, PASTE_HINTS)
        pad_s = _name_score(name, PAD_HINTS)
        if "tp" in low and "sy" not in low:
            roles["pads"].append(p)
            continue
        if silk_s > paste_s and silk_s >= pad_s:
            roles["silk"].append(p)
            continue
        if paste_s > silk_s and paste_s >= pad_s:
            roles["paste"].append(p)
            continue
        remaining.append((p, g))

    for p, g in remaining:
        n_flash = len(g.flashes)
        n_region = len(g.regions)
        n_draw = len(g.draws)
        complex_n = sum(1 for r in g.regions if len(r.points) >= 10)
        if n_draw > 200 and n_draw > n_region:
            roles["silk"].append(p)
        elif complex_n > 80 and n_region > n_flash:
            roles["silk"].append(p)
        elif n_flash >= 50 and n_flash > n_region:
            roles["pads"].append(p)
        elif n_region > 30:
            roles["paste"].append(p)
        elif n_flash:
            roles["pads"].append(p)
        else:
            roles["silk"].append(p)

    if not roles["silk"] and roles["paste"]:
        roles["silk"] = list(roles["paste"])
    if not roles["pads"] and not roles["paste"] and roles["silk"]:
        # 只有铜皮/阻焊时，坐标仍从 pads 角色走；pipeline 会回退
        pass
    return roles


def union_bounds(layers: list[GerberLayer]) -> tuple[float, float, float, float]:
    boxes = [
        g.bounds
        for g in layers
        if g.flashes or g.regions or getattr(g, "draws", None)
    ]
    if not boxes:
        return 0.0, 0.0, 0.0, 0.0
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def content_bounds(
    layers: list[GerberLayer], *, max_stroke_mm: float = 22.0
) -> tuple[float, float, float, float]:
    """OCR/预览用包围盒：忽略超长尺寸线和外形。"""
    xs: list[float] = []
    ys: list[float] = []
    for g in layers:
        for f in g.flashes:
            xs.append(f.x)
            ys.append(f.y)
        for r in g.regions:
            if r.width > 25 or r.height > 25:
                continue
            x0, y0, x1, y1 = r.bbox
            xs.extend([x0, x1])
            ys.extend([y0, y1])
        for d in getattr(g, "draws", ()) or ():
            if d.length > max_stroke_mm:
                continue
            xs.extend([d.x0, d.x1])
            ys.extend([d.y0, d.y1])
    if not xs:
        return union_bounds(layers)
    return min(xs), min(ys), max(xs), max(ys)


def pad_features(layer: GerberLayer) -> list[tuple[float, float, float, float]]:
    """提取焊盘中心与尺寸 (x, y, w, h)，跳过外形切割层。"""
    out: list[tuple[float, float, float, float]] = []
    skip = ("cut", "outline", "profile", "board", "cutting", "gko", "border")
    for f in layer.flashes:
        if any(k in f.layer.lower() for k in skip):
            continue
        if "fiducial" in f.layer.lower():
            continue
        out.append((f.x, f.y, f.width, f.height))
    for r in layer.regions:
        if any(k in r.layer.lower() for k in skip):
            continue
        if r.polarity != "D":
            continue
        if r.width > 20 or r.height > 20:
            continue
        if r.width < 0.05 or r.height < 0.05:
            continue
        cx, cy = r.center
        out.append((cx, cy, r.width, r.height))
    return out


def silk_draw_items(layer: GerberLayer) -> list[tuple[str, object]]:
    """丝印绘制项：('region', Region) 或 ('flash', Flash)。"""
    items: list[tuple[str, object]] = []
    for r in layer.regions:
        items.append(("region", r))
    for f in layer.flashes:
        items.append(("flash", f))
    return items
