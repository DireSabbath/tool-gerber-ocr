"""RS-274X Gerber 解析：焊盘闪烁、填充区域、层名与极性。"""

from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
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
ADD_MACRO_RE = re.compile(
    r"%ADD(\d+)([A-Za-z][A-Za-z0-9_+]*)(?:,([^%*]+))?\*%"
)
AM_BLOCK_RE = re.compile(r"%AM([^*%]+)([^%]*)%", re.I)
G04_FILE_RE = re.compile(r'G04[^\n]*"([^"]+)"')
SR_RE = re.compile(
    r"^SR(?:X(\d+))?(?:Y(\d+))?(?:I([+-]?\d*\.?\d+))?(?:J([+-]?\d*\.?\d+))?",
    re.I,
)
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
    function: str = ""
    refdes: str = ""
    part: str = ""
    pin: str = ""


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
    file_function: str = ""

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
        try:
            from .gerview import AM_SAMPLE_COUNT, INCLUDE_SAMPLES
            n = int(AM_SAMPLE_COUNT if INCLUDE_SAMPLES else 4)
        except Exception:
            n = 16
        n = max(4, n)
        rad = dia / 2.0
        for i in range(n):
            ang = (360.0 * i / n) + rot
            px, py = _rotate_xy(rad, 0.0, ang)
            outline.append((cx + px, cy + py))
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



def _scan_int(s: str, i: int, n: int) -> tuple[int | None, int]:
    """Parse an optional-sign integer starting at i. Returns (value, new_index)."""
    if i >= n:
        return None, i
    sign = 1
    if s[i] in "+-":
        if s[i] == "-":
            sign = -1
        i += 1
        if i >= n or not ("0" <= s[i] <= "9"):
            return None, i - 1
    j = i
    while j < n and "0" <= s[j] <= "9":
        j += 1
    if j == i:
        return None, i
    return sign * int(s[i:j]), j


_EXT_PREFIX = frozenset({
    "FS", "MO", "AD", "AM", "LP", "LR", "LS", "SR", "TF", "TA", "TO", "TD",
    "IR", "IN", "IP", "OF", "SF", "MI", "AS", "LN", "AB", "LM", "IC", "IO",
})


def iter_gerber_commands(text: str):
    """Yield RS-274X commands split on %...% and * (not newlines)."""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            i += 1
            continue
        if ch == "%":
            nxt = i + 1
            while nxt < n and text[nxt] in " \t":
                nxt += 1
            code = text[nxt : nxt + 2].upper()
            if code in _EXT_PREFIX:
                j = text.find("%", i + 1)
                if j < 0:
                    return
                yield text[i : j + 1]
                i = j + 1
                continue
        j = text.find("*", i)
        if j < 0:
            return
        yield text[i : j + 1]
        i = j + 1


_PARSE_CACHE: dict[tuple[str, int, int], GerberLayer] = {}


def clear_parse_cache() -> None:
    _PARSE_CACHE.clear()



def _cache_key(path: Path) -> tuple[str, int, int]:
    try:
        st = path.stat()
        return (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return (str(path), 0, 0)


def parse_gerber_text(text: str, *, path: str = "memory") -> GerberLayer:
    """Parse RS-274X from an already-read latin-1 string (star-terminated commands)."""
    fs = re.search(r"%FS([LT])([AI])X(\d)(\d)Y(\d)(\d)\*%", text)
    if not fs:
        raise ValueError(f"\u65e0\u6cd5\u89e3\u6790\u5750\u6807\u683c\u5f0f: {path}")
    x_dec = int(fs.group(4))
    y_dec = int(fs.group(6))
    decimals = x_dec
    incremental = fs.group(2).upper() == "I"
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
    current_layer = Path(path).stem
    polarity = "D"
    current_d: int | None = None
    x = y = 0.0
    in_region = False
    region_pts: list[tuple[float, float]] = []
    interp = "1"
    op = "2"
    x_scale = to_mm / (10 ** decimals)
    y_scale = to_mm / (10 ** y_dec)
    sr_nx, sr_ny, sr_i, sr_j = 1, 1, 0.0, 0.0
    ls_x = 1.0
    ls_y = 1.0
    lr = 0.0
    lm_a = False
    lm_b = False
    file_function = ""
    current_ta = ""
    aper_fn: dict[int, str] = {}
    current_c = ""
    current_n = ""
    current_p = ""

    def sr_xy(px: float, py: float):
        if sr_nx <= 1 and sr_ny <= 1:
            yield px, py
            return
        for iy in range(max(sr_ny, 1)):
            for ix in range(max(sr_nx, 1)):
                yield px + ix * sr_i, py + iy * sr_j

    def gfx_xy(px: float, py: float) -> tuple[float, float]:
        ax, ay = float(px), float(py)
        if lm_a:
            ax = -ax
        if lm_b:
            ay = -ay
        if lr:
            rad = math.radians(lr)
            c, s = math.cos(rad), math.sin(rad)
            ax, ay = ax * c - ay * s, ax * s + ay * c
        return ax * ls_x, ay * ls_y

    def aperture_width() -> float:
        ap = apertures.get(current_d or -1)
        if ap is None:
            return 0.15
        return max(ap.width_mm, ap.height_mm, 0.05)

    def emit_flash() -> None:
        ap = apertures.get(current_d or -1)
        w = ap.width_mm if ap is not None else 0.2
        h = ap.height_mm if ap is not None else 0.2
        kind = ap.kind if ap is not None else "C"
        dcode = ap.dcode if ap is not None else (current_d or 0)
        outline = ap.outline if ap is not None else ()
        gx, gy = gfx_xy(x, y)
        aw, ah = w * abs(ls_x), h * abs(ls_y)
        fn = aper_fn.get(dcode, "")
        out = outline
        if out and (abs(ls_x - 1.0) > 1e-12 or abs(ls_y - 1.0) > 1e-12):
            out = tuple((ox * ls_x, oy * ls_y) for ox, oy in out)
        for px, py in sr_xy(gx, gy):
            flashes.append(Flash(current_layer, px, py, aw, ah, kind, dcode, out, fn, current_c, current_n, current_p))

    def emit_draw(x0: float, y0: float, x1: float, y1: float) -> None:
        if abs(x1 - x0) < 1e-9 and abs(y1 - y0) < 1e-9:
            return
        gx0, gy0 = gfx_xy(x0, y0)
        gx1, gy1 = gfx_xy(x1, y1)
        dx, dy = gx1 - gx0, gy1 - gy0
        w = aperture_width() * max(abs(ls_x), abs(ls_y))
        for px, py in sr_xy(gx0, gy0):
            draws.append(Draw(current_layer, px, py, px + dx, py + dy, w, polarity))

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

    for raw in iter_gerber_commands(text):
        if raw.startswith("%"):
            body = raw[1:-1] if raw.endswith("%") else raw[1:]
            if body.endswith("*"):
                body = body[:-1]
            if body.startswith("LN"):
                current_layer = body[2:]
                if current_layer not in layer_names:
                    layer_names.append(current_layer)
            elif body.startswith("LP") and len(body) >= 3:
                polarity = body[2]
            elif body.startswith("SR"):
                m = SR_RE.match(body)
                if not m or body.strip().upper() in {"SR", "SRX1Y1", "SRX1Y1I0J0", "SRX1Y1I0.0J0.0"}:
                    sr_nx, sr_ny, sr_i, sr_j = 1, 1, 0.0, 0.0
                else:
                    sr_nx = max(1, int(m.group(1) or 1))
                    sr_ny = max(1, int(m.group(2) or 1))
                    sr_i = float(m.group(3) or 0) * to_mm
                    sr_j = float(m.group(4) or 0) * to_mm
                    if sr_nx == 1 and sr_ny == 1:
                        sr_i = sr_j = 0.0
            elif body.startswith("LS"):
                try:
                    ls_x = ls_y = float(body[2:] or 1) or 1.0
                except ValueError:
                    ls_x = ls_y = 1.0
            elif body.startswith("SF"):
                ma = re.search(r"A([+-]?\d*\.?\d+)", body, re.I)
                mb = re.search(r"B([+-]?\d*\.?\d+)", body, re.I)
                if ma:
                    try:
                        ls_x = float(ma.group(1) or 1) or 1.0
                    except ValueError:
                        ls_x = 1.0
                if mb:
                    try:
                        ls_y = float(mb.group(1) or 1) or 1.0
                    except ValueError:
                        ls_y = 1.0
            elif body.startswith("LR"):
                try:
                    lr = float(body[2:] or 0)
                except ValueError:
                    lr = 0.0
            elif body.startswith("LM") or body.startswith("MI"):
                ma = re.search(r"A(\d)", body, re.I)
                mb = re.search(r"B(\d)", body, re.I)
                if ma:
                    lm_a = ma.group(1) != "0"
                if mb:
                    lm_b = mb.group(1) != "0"
            elif body.startswith("TA"):
                if "AperFunction" in body:
                    current_ta = body[2:]
            elif body.startswith("TD"):
                rest = body[2:]
                if (not rest) or ("AperFunction" in rest):
                    current_ta = ""
            elif body.startswith("ADD"):
                m = re.match(r"ADD(\d+)", body)
                if m:
                    aper_fn[int(m.group(1))] = current_ta
            elif body.startswith("TF"):
                tf = body[2:]
                if "FileFunction" in tf or tf.upper().startswith(".FILEFUNCTION"):
                    file_function = tf
            elif body.startswith("TO"):
                rest = body[2:]
                if rest.startswith("."):
                    rest = rest[1:]
                key, _, val = rest.partition(",")
                k = key.strip().upper()
                v = val.split(",")[0].strip()
                if k == "C":
                    current_c = v
                elif k == "N":
                    current_n = v
                elif k == "P":
                    bits = [x.strip() for x in val.split(",")]
                    if len(bits) >= 2:
                        if bits[0]:
                            current_c = bits[0]
                        current_p = bits[1]
                    elif bits:
                        current_p = bits[0]
            continue
        cmd = raw[:-1] if raw.endswith("*") else raw
        if not cmd:
            continue
        n = len(cmd)
        i = 0
        saw_coord = False
        i_off = 0.0
        j_off = 0.0
        saw_ij = False
        ox, oy = x, y
        d_op: str | None = None
        while i < n:
            c = cmd[i]
            if c in " \t":
                i += 1
                continue
            uc = c.upper()
            if uc == "G":
                num, i = _scan_int(cmd, i + 1, n)
                if num is None:
                    i += 1
                    continue
                if num in (1, 2, 3):
                    interp = str(num)
                elif num == 36:
                    in_region = True
                    region_pts = []
                elif num == 37:
                    if region_pts:
                        gfx_pts = [gfx_xy(ax, ay) for ax, ay in region_pts]
                        for ox, oy in sr_xy(0.0, 0.0):
                            pts = [(ax + ox, ay + oy) for ax, ay in gfx_pts]
                            regions.append(Region(current_layer, polarity, pts))
                    in_region = False
                    region_pts = []
                elif num == 4:
                    up = cmd.upper()
                    if "TO.C" in up:
                        m = re.search(r"TO\.C(?:,([^,*]*))?", cmd, re.I)
                        if m:
                            current_c = (m.group(1) or "").strip()
                    if "TO.N" in up:
                        m = re.search(r"TO\.N(?:,([^,*]*))?", cmd, re.I)
                        if m:
                            current_n = (m.group(1) or "").strip()
                    if "TO.P" in up:
                        m = re.search(r"TO\.P(?:,([^*]*))?", cmd, re.I)
                        if m:
                            bits = [x.strip() for x in (m.group(1) or "").split(",")]
                            if len(bits) >= 2:
                                if bits[0]:
                                    current_c = bits[0]
                                current_p = bits[1]
                            elif bits:
                                current_p = bits[0]
                    break
                continue
            if uc == "X":
                val, i = _scan_int(cmd, i + 1, n)
                if val is not None:
                    nv = val * x_scale
                    x = x + nv if incremental else nv
                    saw_coord = True
                continue
            if uc == "Y":
                val, i = _scan_int(cmd, i + 1, n)
                if val is not None:
                    nv = val * y_scale
                    y = y + nv if incremental else nv
                    saw_coord = True
                continue
            if uc == "I":
                val, i = _scan_int(cmd, i + 1, n)
                if val is not None:
                    i_off = val * x_scale
                    saw_ij = True
                continue
            if uc == "J":
                val, i = _scan_int(cmd, i + 1, n)
                if val is not None:
                    j_off = val * y_scale
                    saw_ij = True
                continue
            if uc == "D":
                val, i = _scan_int(cmd, i + 1, n)
                if val is None:
                    i += 1
                    continue
                if val in (1, 2, 3):
                    op = str(val)
                    d_op = op
                elif val >= 10:
                    current_d = val
                else:
                    current_d = val
                continue
            i += 1
        if in_region:
            if saw_coord:
                region_pts.append((x, y))
            continue
        if op == "3" and (saw_coord or d_op == "3"):
            emit_flash()
        elif op == "1" and saw_coord:
            if interp in ("2", "3") and saw_ij:
                emit_arc(ox, oy, x, y, i_off, j_off, clockwise=interp == "2")
            else:
                emit_draw(ox, oy, x, y)

    layers = layer_names or [Path(path).stem]
    source_names = _quoted_source_names(text)
    for ln in layers:
        if ln not in source_names:
            source_names.append(ln)
    return GerberLayer(
        path=str(path),
        unit=unit,
        decimals=decimals,
        apertures=apertures,
        flashes=flashes,
        regions=regions,
        draws=draws,
        layers=layers,
        source_names=source_names,
        file_function=file_function,
    )


def parse_gerber(path: str | Path) -> GerberLayer:
    path = Path(path)
    key = _cache_key(path)
    hit = _PARSE_CACHE.get(key)
    if hit is not None:
        return hit
    text = path.read_text(encoding="latin-1", errors="replace")
    from .excellon import looks_like_excellon, parse_excellon_text

    if looks_like_excellon(text, str(path)):
        layer = parse_excellon_text(text, path=str(path))
    else:
        from .odb import gerber_from_odb_features_text, looks_like_odb_features

        name = path.name.lower()
        if looks_like_odb_features(text) or name in {"features", "features2"}:
            layer = gerber_from_odb_features_text(text, path=str(path))
        else:
            from .hpgl import looks_like_hpgl, parse_hpgl_text

            if looks_like_hpgl(text, str(path)):
                layer = parse_hpgl_text(text, path=str(path))
            else:
                from .rs274d import looks_like_rs274d, parse_rs274d_text

                if looks_like_rs274d(text, str(path)):
                    layer = parse_rs274d_text(text, path=str(path))
                else:
                    layer = parse_gerber_text(text, path=str(path))
    _PARSE_CACHE[key] = layer
    if len(_PARSE_CACHE) > 512:
        _PARSE_CACHE.pop(next(iter(_PARSE_CACHE)))
    return layer


def parse_gerbers(paths, *, workers: int | None = None) -> dict[str, GerberLayer]:
    """Parse many Gerber files (GerView-style parallel read). Cache-aware."""
    items = [str(p) for p in paths]
    if not items:
        return {}
    workers = max(1, int(workers or min(8, len(items))))
    if len(items) == 1 or workers == 1:
        return {items[0]: parse_gerber(items[0])}
    out: dict[str, GerberLayer] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(parse_gerber, p): p for p in items}
        for fut in as_completed(futs):
            p = futs[fut]
            out[p] = fut.result()
    return out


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
    for ext in ("gto", "gbo", "gtp", "gbp", "gtl", "gbl", "gts", "gbs", "gko", "gm1", "gbr", "gbx", "ger", "drl", "xln", "exc"):
        if ext in parts:
            return ext
    return parts[-1] if parts else ""


def path_side(path: str) -> str:
    """front / back / both from filename (gtl vs gbl, 表面 vs 里面)."""
    pth = Path(str(path))
    name = pth.name.lower()
    parent = pth.parent.name.lower()
    blob = name + " " + parent
    ext = _suffix(name)
    if ext in {"gko", "gm1"}:
        return "both"
    if ext in {"gbl", "gbo", "gbs", "gbp"}:
        return "back"
    if ext in {"gtl", "gto", "gts", "gtp"}:
        return "front"
    stem = Path(name).stem
    if any(k in blob for k in ("bottom", "backside", "反面", "里面", "背面")):
        return "back"
    if parent in {"bot", "back"} or parent.endswith(("-bot", "_bot", "-back", "_bottom", "-bottom")):
        return "back"
    if stem in {"bot", "back"} or stem.endswith("-bot") or stem.endswith("_bot") or stem.endswith("-back"):
        return "back"
    if parent.endswith("bot") or "_bot" in parent or "-bot" in parent:
        return "back"
    if "top" in blob or "正面" in blob or "表面" in blob:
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


def guess_roles(paths: list[str], parsed: dict | None = None) -> dict[str, list[str]]:
    """根据文件名、层注释与内容把 Gerber 分成 silk / paste / pads。"""
    parsed_map = {str(k): v for k, v in dict(parsed or {}).items()}
    missing = [p for p in paths if str(p) not in parsed_map]
    if missing:
        parsed_map.update(parse_gerbers(missing))
    parsed = [(p, parsed_map[str(p)]) for p in paths if str(p) in parsed_map]
    roles: dict[str, list[str]] = {"silk": [], "paste": [], "pads": [], "outline": []}
    remaining: list[tuple[str, GerberLayer]] = []
    by_path = {p: g for p, g in parsed}
    for p, g in parsed:
        name = Path(p).name
        low = name.lower()
        layers = " ".join(g.layers).lower()
        ext = _suffix(name)
        emb = _embedded_exts(g)
        ff = str(getattr(g, "file_function", "") or "").lower()
        if "paste" in ff:
            roles["paste"].append(p)
            continue
        if "legend" in ff or "silk" in ff:
            roles["silk"].append(p)
            continue
        if "profile" in ff or "outline" in ff:
            roles["outline"].append(p)
            continue
        if "component" in ff:
            continue
        if "copper" in ff:
            roles["pads"].append(p)
            continue
        if "mask" in ff or "resist" in ff:
            roles["silk"].append(p)
            continue
        if ext in ("drl", "xln", "exc") or "drill" in low or "excellon" in low or "npth" in low:
            roles["pads"].append(p)
            continue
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
        if "fiducial" in f.layer.lower() or "fiducial" in str(getattr(f, "function", "") or "").lower():
            continue
        rd = str(getattr(f, "refdes", "") or "").upper()
        if rd.startswith(("FID", "FM", "MARK", "MK", "BM", "BAD")):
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


def layer_from_placements(placements, *, path: str = "plc") -> GerberLayer:
    """Build millimetre flashes from placement pads (or body size)."""
    flashes: list[Flash] = []
    apertures: dict[int, Aperture] = {}
    next_d = 10
    d_of: dict[tuple, int] = {}
    layer_name = Path(path).stem or "plc"

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        kind = (kind or "C").upper()[:1] or "C"
        w = abs(float(w or 0)) or 0.3
        h = abs(float(h or 0)) or w
        if kind == "C":
            h = w
        key = (kind, round(w, 6), round(h, 6))
        if key not in d_of:
            apertures[next_d] = Aperture(next_d, kind, w, h)
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    for p in placements or []:
        pads = list(getattr(p, "pads", None) or [])
        ref = str(getattr(p, "refdes", "") or "")
        if pads:
            for pad in pads:
                if len(pad) < 2:
                    continue
                x, y = float(pad[0]), float(pad[1])
                w = abs(float(pad[2])) if len(pad) > 2 else abs(float(getattr(p, "width", 0) or 0.5))
                h = abs(float(pad[3])) if len(pad) > 3 else w
                if w <= 0:
                    w = h or 0.5
                if h <= 0:
                    h = w
                kind = "C" if abs(w - h) < 1e-6 else "R"
                d = dcode(kind, w, h)
                flashes.append(Flash(layer_name, x, y, w, h, kind, d, (), "", ref, "", ""))
            continue
        w = abs(float(getattr(p, "width", 0) or 0)) or 0.5
        h = abs(float(getattr(p, "height", 0) or 0)) or w
        kind = "C" if abs(w - h) < 1e-6 else "R"
        d = dcode(kind, w, h)
        flashes.append(
            Flash(
                layer_name,
                float(getattr(p, "x", 0) or 0),
                float(getattr(p, "y", 0) or 0),
                w,
                h,
                kind,
                d,
                (),
                "",
                ref,
                "",
                "",
            )
        )
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=6,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=[],
        layers=[layer_name],
        source_names=[layer_name, "plc"],
    )


def write_rs274x(layer, path: str | Path, *, decimals: int = 6) -> Path:
    """Ucamco RS-274X from flashes/draws (millimetres, absolute 3.6)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    decimals = max(4, int(decimals or 6))
    mul = 10 ** decimals
    flashes = list(getattr(layer, "flashes", None) or [])
    draws = list(getattr(layer, "draws", None) or [])
    d_of: dict[tuple, int] = {}
    next_d = 10

    def dcode(kind: str, w: float, h: float) -> int:
        nonlocal next_d
        kind = (kind or "C").upper()[:1] or "C"
        w = abs(float(w or 0)) or 0.1
        h = abs(float(h or 0)) or w
        if kind == "C":
            h = w
        key = (kind, round(w, 6), round(h, 6))
        if key not in d_of:
            d_of[key] = next_d
            next_d += 1
        return d_of[key]

    for f in flashes:
        dcode(getattr(f, "kind", "C"), getattr(f, "width", 0), getattr(f, "height", 0))
    for dr in draws:
        dcode("C", getattr(dr, "width", 0.1), getattr(dr, "width", 0.1))
    lines = [
        "G04 Gerber OCR*",
        "%FSLAX3{0}Y3{0}*%".format(decimals),
        "%MOMM*%",
    ]
    for (kind, w, h), d in sorted(d_of.items(), key=lambda kv: kv[1]):
        if kind == "C":
            lines.append("%ADD{0}C,{1:.6f}*%".format(d, w))
        elif kind == "O":
            lines.append("%ADD{0}O,{1:.6f}X{2:.6f}*%".format(d, w, h))
        else:
            lines.append("%ADD{0}R,{1:.6f}X{2:.6f}*%".format(d, w, h))
    lines.append("%LPD*%")
    current = None

    def xy(x, y) -> str:
        return "X{0}Y{1}".format(int(round(float(x) * mul)), int(round(float(y) * mul)))

    for f in flashes:
        d = dcode(getattr(f, "kind", "C"), getattr(f, "width", 0), getattr(f, "height", 0))
        if current != d:
            lines.append("D{0}*".format(d))
            current = d
        lines.append(xy(f.x, f.y) + "D03*")
    for dr in draws:
        d = dcode("C", getattr(dr, "width", 0.1), getattr(dr, "width", 0.1))
        if current != d:
            lines.append("D{0}*".format(d))
            current = d
        lines.append(xy(dr.x0, dr.y0) + "D02*")
        lines.append("G01*")
        lines.append(xy(dr.x1, dr.y1) + "D01*")
    lines.append("M02*")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
