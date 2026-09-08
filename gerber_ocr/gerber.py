"""RS-274X Gerber 解析：焊盘闪烁、填充区域、层名与极性。"""

from __future__ import annotations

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
    layers: list[str]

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
    layer_names: list[str] = []
    current_layer = path.stem
    polarity = "D"
    current_d: int | None = None
    x = y = 0.0
    in_region = False
    region_pts: list[tuple[float, float]] = []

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
        if line in ("G01*", "G02*", "G03*", "G74*", "G75*", "M02*", "M00*"):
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
        m54 = re.match(r"(?:G54)?D(\d+)\*$", line)
        if m54:
            current_d = int(m54.group(1))
            continue

        m = COORD_RE.match(line)
        if not m:
            # Dnn* 单独选孔径
            m_donly = re.match(r"D(\d+)\*$", line)
            if m_donly:
                current_d = int(m_donly.group(1))
            continue
        if m.group("x") is not None:
            x = _decode_coord(m.group("x"), decimals) * to_mm
        if m.group("y") is not None:
            y = _decode_coord(m.group("y"), y_dec) * to_mm
        dcode = m.group("d")
        if in_region:
            region_pts.append((x, y))
            continue
        if dcode == "3":
            ap = apertures.get(current_d or -1)
            if ap is None:
                flashes.append(
                    Flash(current_layer, x, y, 0.2, 0.2, "C", current_d or 0)
                )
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

    return GerberLayer(
        path=str(path),
        unit=unit,
        decimals=decimals,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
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
PAD_HINTS = ("tp", "pad", "gtl", "gbl", "copper", "copper", "cmp")


def _name_score(name: str, hints: Iterable[str]) -> int:
    n = name.lower()
    return sum(1 for h in hints if h.lower() in n)


def guess_roles(paths: list[str]) -> dict[str, list[str]]:
    """根据文件名与内容把 Gerber 分成 silk / paste / pads。"""
    parsed = [(p, parse_gerber(p)) for p in paths]
    roles: dict[str, list[str]] = {"silk": [], "paste": [], "pads": []}
    remaining: list[tuple[str, GerberLayer]] = []
    for p, g in parsed:
        name = Path(p).name
        layers = " ".join(g.layers).lower()
        if "solderpaste" in layers or "paste" in layers:
            roles["paste"].append(p)
            continue
        if any(k in layers for k in ("silk", "overlay", "legend")):
            roles["silk"].append(p)
            continue
        silk_s = _name_score(name, SILK_HINTS)
        paste_s = _name_score(name, PASTE_HINTS)
        pad_s = _name_score(name, PAD_HINTS)
        # 「钢网-SY」优先丝印，避免被「钢网」判成钢网层
        if "sy" in name.lower() or "丝印" in name:
            roles["silk"].append(p)
            continue
        if "tp" in name.lower() and "sy" not in name.lower():
            roles["pads"].append(p)
            continue
        if silk_s > paste_s and silk_s >= pad_s:
            roles["silk"].append(p)
            continue
        if paste_s > silk_s:
            roles["paste"].append(p)
            continue
        remaining.append((p, g))

    for p, g in remaining:
        n_flash = len(g.flashes)
        n_region = len(g.regions)
        complex_n = sum(1 for r in g.regions if len(r.points) >= 10)
        if complex_n > 80 and n_region > n_flash:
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
        # 只有一层时当作丝印+坐标同源
        roles["silk"] = list(roles["paste"])
    return roles


def union_bounds(layers: list[GerberLayer]) -> tuple[float, float, float, float]:
    boxes = [g.bounds for g in layers if g.flashes or g.regions]
    if not boxes:
        return 0.0, 0.0, 0.0, 0.0
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def pad_features(layer: GerberLayer) -> list[tuple[float, float, float, float]]:
    """提取焊盘中心与尺寸 (x, y, w, h)，跳过外形切割层。"""
    out: list[tuple[float, float, float, float]] = []
    skip = ("cut", "outline", "profile", "board", "cutting")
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
