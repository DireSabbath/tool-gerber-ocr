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
    r"(?:D0?(?P<d>[123]))?"
    r"\*$"
)
ADD_RE = re.compile(
    r"%ADD(\d+)([A-Za-z]),([0-9.]+)(?:X([0-9.]+))?(?:X([0-9.]+))?\*%"
)
ADD_MACRO_RE = re.compile(
    r"%ADD(\d+)([A-Za-z][A-Za-z0-9_+]*)(?:,([^%*]+))?\*%"
)
AM_BLOCK_RE = re.compile(r"%AM([^*%]+)([^%]*)%", re.I)
G04_FILE_RE = re.compile(r'G04[^\n]*"([^"]+)"')
LAYER_EXT_RE = re.compile(
    r"(?:^|[.\s_\"/\\-])(gto|gbo|gtp|gbp|gtl|gbl|gts|gbs|gko|gm1)(?:[.\s\"_]|$)",
    re.I,
)


@dataclass(frozen=True)
class Aperture:
    dcode: int
    kind: str  # C / R / O / M / other
    width_mm: float
    height_mm: float
    outline: tuple[tuple[float, float], ...] = ()


@dataclass
class Flash:
    layer: str
    x: float
    y: float
    width: float
    height: float
    kind: str
    dcode: int
    outline: tuple[tuple[float, float], ...] = ()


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
    source_names: list[str] = field(default_factory=list)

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

    def ensure_geom_index(self, cell: float = 2.0) -> "GeomIndex":
        """Lazy ~2mm grid so viewport redraw only visits nearby flashes/draws/regions."""
        idx = getattr(self, "_geom_index", None)
        n_f = len(self.flashes)
        n_d = len(getattr(self, "draws", ()) or ())
        n_r = len(self.regions)
        if (
            isinstance(idx, GeomIndex)
            and abs(idx.cell - cell) < 1e-9
            and idx.n_flashes == n_f
            and idx.n_draws == n_d
            and idx.n_regions == n_r
        ):
            return idx
        idx = build_geom_index(self, cell)
        self._geom_index = idx
        return idx


@dataclass
class GeomIndex:
    cell: float
    flashes: dict
    draws: dict
    regions: dict
    n_flashes: int
    n_draws: int
    n_regions: int
    area: float


def _cell_span(x0: float, y0: float, x1: float, y1: float, cell: float, rad: float = 0.0):
    gx0 = int(math.floor((min(x0, x1) - rad) / cell))
    gx1 = int(math.floor((max(x0, x1) + rad) / cell))
    gy0 = int(math.floor((min(y0, y1) - rad) / cell))
    gy1 = int(math.floor((max(y0, y1) + rad) / cell))
    return gx0, gx1, gy0, gy1


def _put_cells(grid: dict, gx0: int, gx1: int, gy0: int, gy1: int, i: int) -> None:
    for gx in range(gx0, gx1 + 1):
        for gy in range(gy0, gy1 + 1):
            grid.setdefault((gx, gy), []).append(i)


def build_geom_index(layer: GerberLayer, cell: float = 2.0) -> GeomIndex:
    flashes: dict = {}
    draws: dict = {}
    regions: dict = {}
    for i, f in enumerate(layer.flashes):
        rad = max(f.width, f.height, 0.0) * 0.5
        _put_cells(flashes, *_cell_span(f.x, f.y, f.x, f.y, cell, rad), i)
    for i, d in enumerate(getattr(layer, "draws", ()) or ()):
        rad = max(d.width, 0.5) * 0.5
        _put_cells(draws, *_cell_span(d.x0, d.y0, d.x1, d.y1, cell, rad), i)
    for i, r in enumerate(layer.regions):
        if not r.points:
            continue
        x0, y0, x1, y1 = r.bbox
        _put_cells(regions, *_cell_span(x0, y0, x1, y1, cell, 0.0), i)
    bx0, by0, bx1, by1 = layer.bounds
    area = max((bx1 - bx0) * (by1 - by0), 0.0)
    return GeomIndex(
        cell=cell,
        flashes=flashes,
        draws=draws,
        regions=regions,
        n_flashes=len(layer.flashes),
        n_draws=len(getattr(layer, "draws", ()) or ()),
        n_regions=len(layer.regions),
        area=area,
    )


def query_geom_ids(grid: dict, n: int, xmin: float, ymin: float, xmax: float, ymax: float, cell: float) -> list[int]:
    if n <= 0 or not grid:
        return []
    gx0 = int(math.floor(xmin / cell))
    gx1 = int(math.floor(xmax / cell))
    gy0 = int(math.floor(ymin / cell))
    gy1 = int(math.floor(ymax / cell))
    seen = bytearray(n)
    out: list[int] = []
    for gx in range(gx0, gx1 + 1):
        row_get = grid.get
        for gy in range(gy0, gy1 + 1):
            ids = row_get((gx, gy))
            if not ids:
                continue
            for i in ids:
                if not seen[i]:
                    seen[i] = 1
                    out.append(i)
    return out


def _decode_coord(raw: str, decimals: int) -> float:
    return int(raw) / (10**decimals)


def _rotate_xy(x: float, y: float, deg: float) -> tuple[float, float]:
    if abs(deg) < 1e-9:
        return x, y
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def _bbox_of(xs: list[float], ys: list[float]) -> tuple[float, float]:
    if not xs or not ys:
        return 0.2, 0.2
    return max(xs) - min(xs), max(ys) - min(ys)


def _parse_am_primitive(
    nums: list[float], scale: float
) -> tuple[list[float], list[float], list[tuple[float, float]]]:
    """解析一个 AM 图元，返回包围盒采样点与（可选）轮廓。"""
    xs: list[float] = []
    ys: list[float] = []
    outline: list[tuple[float, float]] = []
    if not nums:
        return xs, ys, outline
    kind = int(nums[0])
    if kind == 1 and len(nums) >= 5:
        dia, cx, cy = nums[2] * scale, nums[3] * scale, nums[4] * scale
        rot = nums[5] if len(nums) > 5 else 0.0
        hx, hy = _rotate_xy(dia / 2.0, dia / 2.0, rot)
        xs.extend([cx - abs(hx), cx + abs(hx)])
        ys.extend([cy - abs(hy), cy + abs(hy)])
    elif kind == 4 and len(nums) >= 7:
        n = int(nums[2])
        pts: list[tuple[float, float]] = []
        for i in range(n):
            xi = 3 + 2 * i
            if xi + 1 >= len(nums):
                break
            pts.append((nums[xi] * scale, nums[xi + 1] * scale))
        rot = nums[3 + 2 * n] if 3 + 2 * n < len(nums) else 0.0
        for x, y in pts:
            rx, ry = _rotate_xy(x, y, rot)
            outline.append((rx, ry))
            xs.append(rx)
            ys.append(ry)
    elif kind == 5 and len(nums) >= 7:
        cx, cy = nums[3] * scale, nums[4] * scale
        dia = nums[5] * scale
        xs.extend([cx - dia / 2.0, cx + dia / 2.0])
        ys.extend([cy - dia / 2.0, cy + dia / 2.0])
    elif kind == 7 and len(nums) >= 7:
        cx, cy = nums[2] * scale, nums[3] * scale
        outer = nums[4] * scale
        xs.extend([cx - outer / 2.0, cx + outer / 2.0])
        ys.extend([cy - outer / 2.0, cy + outer / 2.0])
    elif kind == 20 and len(nums) >= 8:
        w = nums[2] * scale
        x0, y0 = nums[3] * scale, nums[4] * scale
        x1, y1 = nums[5] * scale, nums[6] * scale
        rot = nums[7]
        x0, y0 = _rotate_xy(x0, y0, rot)
        x1, y1 = _rotate_xy(x1, y1, rot)
        pad = w / 2.0
        xs.extend([x0 - pad, x0 + pad, x1 - pad, x1 + pad])
        ys.extend([y0 - pad, y0 + pad, y1 - pad, y1 + pad])
    elif kind == 21 and len(nums) >= 8:
        w, h = nums[2] * scale, nums[3] * scale
        cx, cy = nums[4] * scale, nums[5] * scale
        rot = nums[6]
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            rx, ry = _rotate_xy(dx, dy, rot)
            xs.append(cx + rx)
            ys.append(cy + ry)
            outline.append((cx + rx, cy + ry))
    return xs, ys, outline


def _parse_am_macros(text: str, scale: float) -> dict[str, Aperture]:
    """把 %AM 宏展开成包围盒（及轮廓），供自定义 %ADDnnMacro*% 使用。"""
    macros: dict[str, Aperture] = {}
    for m in AM_BLOCK_RE.finditer(text):
        name = m.group(1).strip()
        body = m.group(2)
        xs: list[float] = []
        ys: list[float] = []
        outline: list[tuple[float, float]] = []
        for raw in body.split("*"):
            chunk = raw.replace("\n", "").replace("\r", "").strip().strip(",").strip()
            if not chunk:
                continue
            try:
                nums = [float(x) for x in chunk.split(",") if x.strip() != ""]
            except ValueError:
                continue
            px, py, po = _parse_am_primitive(nums, scale)
            xs.extend(px)
            ys.extend(py)
            if po:
                outline = po
        w, h = _bbox_of(xs, ys)
        macros[name] = Aperture(
            dcode=0,
            kind="M",
            width_mm=max(w, 0.05),
            height_mm=max(h, 0.05),
            outline=tuple(outline),
        )
    return macros


def _quoted_source_names(text: str) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for m in G04_FILE_RE.finditer(text):
        name = m.group(1).strip()
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


_PARSE_CACHE: dict[tuple[str, int, int], GerberLayer] = {}


def clear_parse_cache() -> None:
    _PARSE_CACHE.clear()


def _iter_gerber_records(text: str):
    """Yield one RS-274X command per item, including X..D01* after X..D02* on the same line."""
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("%"):
            yield line
            continue
        if line.count("*") <= 1:
            yield line
            continue
        for part in line.split("*"):
            part = part.strip()
            if part:
                yield part + "*"


def parse_gerber(path: str | Path) -> GerberLayer:
    path = Path(path)
    try:
        st = path.stat()
        key = (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        key = (str(path), 0, 0)
    hit = _PARSE_CACHE.get(key)
    if hit is not None:
        return hit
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
    macros = _parse_am_macros(text, to_mm)
    apertures: dict[int, Aperture] = {}
    for m in ADD_RE.finditer(text):
        dcode = int(m.group(1))
        kind = m.group(2).upper()
        a = float(m.group(3))
        b = float(m.group(4) or m.group(3))
        apertures[dcode] = Aperture(dcode, kind, a * to_mm, b * to_mm)
    for m in ADD_MACRO_RE.finditer(text):
        dcode = int(m.group(1))
        name = m.group(2)
        if name.upper() in {"C", "R", "O", "P"}:
            continue
        macro = macros.get(name) or macros.get(name.upper()) or macros.get(name.lower())
        if macro is None:
            continue
        apertures[dcode] = Aperture(
            dcode,
            "M",
            macro.width_mm,
            macro.height_mm,
            macro.outline,
        )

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
                    ap.outline,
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

    for line in _iter_gerber_records(text):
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

    layers = layer_names or [path.stem]
    source_names = _quoted_source_names(text)
    for ln in layers:
        if ln not in source_names:
            source_names.append(ln)
    layer = GerberLayer(
        path=str(path),
        unit=unit,
        decimals=decimals,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=layers,
        source_names=source_names,
    )
    _PARSE_CACHE[key] = layer
    if len(_PARSE_CACHE) > 512:
        _PARSE_CACHE.pop(next(iter(_PARSE_CACHE)))
    return layer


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


def path_side(path: str) -> str:
    """front / back / both from filename (gtl vs gbl, 表面 vs 里面)."""
    name = Path(str(path)).name.lower()
    ext = _suffix(name)
    if ext in {"gko", "gm1"}:
        return "both"
    if ext in {"gbl", "gbo", "gbs", "gbp"}:
        return "back"
    if ext in {"gtl", "gto", "gts", "gtp"}:
        return "front"
    stem = Path(name).stem
    if any(k in name for k in ("bottom", "backside", "反面", "里面", "背面")):
        return "back"
    if stem in {"bot", "back"} or stem.endswith("-bot") or stem.endswith("_bot") or stem.endswith("-back"):
        return "back"
    if "top" in name or "正面" in name or "表面" in name:
        return "front"
    return "front"


def _embedded_exts(layer: GerberLayer) -> set[str]:
    blob = " ".join([*layer.layers, *getattr(layer, "source_names", ())])
    return {m.group(1).lower() for m in LAYER_EXT_RE.finditer(blob.replace("\\", "/"))}


def has_stroke_silk(layer: GerberLayer) -> bool:
    """是否像可读丝印（笔画字或大量小填充），而不是纯焊盘开口。"""
    n_draw = len(getattr(layer, "draws", ()) or ())
    if n_draw >= 80:
        return True
    small = 0
    for r in layer.regions:
        if 0.15 <= r.width <= 2.8 and 0.15 <= r.height <= 2.8 and len(r.points) >= 4:
            small += 1
            if small >= 40:
                return True
    return False


def guess_roles(paths: list[str]) -> dict[str, list[str]]:
    """根据文件名、层注释与内容把 Gerber 分成 silk / paste / pads。"""
    parsed = [(p, parse_gerber(p)) for p in paths]
    roles: dict[str, list[str]] = {"silk": [], "paste": [], "pads": [], "outline": []}
    remaining: list[tuple[str, GerberLayer]] = []
    by_path = {p: g for p, g in parsed}
    for p, g in parsed:
        name = Path(p).name
        low = name.lower()
        layers = " ".join(g.layers).lower()
        ext = _suffix(name)
        emb = _embedded_exts(g)
        if "solderpaste" in layers or "paste" in layers:
            roles["paste"].append(p)
            continue
        if any(k in layers for k in ("silk", "overlay", "legend")):
            roles["silk"].append(p)
            continue
        # 扩展名优先，避免 .gts 被当成锡膏、.gtl 被当成 paste
        if ext in ("gto", "gbo") or "gto" in emb or "gbo" in emb or "丝印" in name:
            roles["silk"].append(p)
            continue
        # 钢网-SY.GBR；不要把 .gts 误判成 SY
        if re.search(r"(^|[^a-z])sy([^a-z]|$)", low):
            roles["silk"].append(p)
            continue
        if ext in ("gtp", "gbp") or "gtp" in emb or "gbp" in emb:
            roles["paste"].append(p)
            continue
        if ext in ("gtl", "gbl") or "gtl" in emb or "gbl" in emb:
            roles["pads"].append(p)
            continue
        if ext in ("gts", "gbs") or "gts" in emb or "gbs" in emb or _name_score(low, MASK_HINTS):
            roles["silk"].append(p)
            continue
        if ext in ("gko", "gm1") or "gko" in emb or "gm1" in emb or _name_score(low, OUTLINE_HINTS):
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
    if not roles["pads"] and not roles["paste"]:
        # 单文件阻焊/合并导出：开口当焊盘坐标；有笔画的纯丝印仍走 pipeline 回退
        for p in list(roles["silk"]):
            g = by_path.get(p)
            if g is None:
                continue
            n_flash = len(g.flashes)
            if n_flash >= 1 and (not has_stroke_silk(g) or n_flash > len(g.draws)):
                roles["pads"].append(p)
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
