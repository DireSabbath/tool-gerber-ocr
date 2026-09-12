"""Excellon / IPC-NC-349 drill: holes become circular Gerber flashes.

Industrial CAM (GerView / ODB++ viewers) treat PTH/NPTH as a pad layer.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from .gerber import Aperture, Draw, Flash, GerberLayer

DRILL_EXTS = {".drl", ".xln", ".exc"}
_TOOL = re.compile(r"^T(\d+)(?:[^C\n]+)?C([0-9.]+)", re.I)
_TOOL_ONLY = re.compile(r"^T(\d+)\s*$", re.I)
_XY = re.compile(r"(?:X([+-]?\d*\.?\d+))?(?:Y([+-]?\d*\.?\d+))?", re.I)
_FMT = re.compile(r"(\d+)\.(\d+)")


def looks_like_excellon(text: str, path: str = "") -> bool:
    suf = Path(path).suffix.lower()
    if suf in DRILL_EXTS:
        return True
    head = (text or "")[:2500].upper()
    if "%FS" in head or "%ADD" in head:
        return False
    if "M48" in head and re.search(r"T\d+C[0-9.]+", head):
        return True
    if "ICA" in head or "SIEB" in head:
        return True
    if "METRIC" in head and re.search(r"T\d+C", head) and "M30" in (text or "").upper():
        return True
    return False


def _coord(raw: str | None, *, scale: float, decimals: int) -> float | None:
    if raw is None or raw == "" or raw == "+" or raw == "-":
        return None
    if "." in raw:
        return float(raw) * scale
    sign = -1.0 if raw.startswith("-") else 1.0
    digits = raw[1:] if raw[:1] in "+-" else raw
    if not digits:
        return 0.0
    return sign * int(digits) / (10 ** decimals) * scale


def parse_excellon_text(text: str, *, path: str = "memory") -> GerberLayer:
    """Parse Excellon drill into circular flashes (mm)."""
    unit = "MM"
    scale = 1.0
    decimals = 3
    tools: dict[int, float] = {}
    current = 0
    x = y = 0.0
    flashes: list[Flash] = []
    draws: list[Draw] = []
    layer_name = Path(path).stem or "drill"
    header = True
    mill = "drill"
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        up = line.upper()
        if up.startswith("M30"):
            break
        if up.startswith("M48"):
            header = True
            continue
        if line == "%":
            header = False
            continue
        if "INCH" in up and "METRIC" not in up:
            unit = "IN"
            scale = 25.4
            decimals = 4
        if "METRIC" in up or up.startswith("M71"):
            unit = "MM"
            scale = 1.0
            decimals = 3
        if up.startswith("M72"):
            unit = "IN"
            scale = 25.4
            decimals = 4
        fmt = _FMT.search(line.replace(" ", ""))
        if fmt and ("METRIC" in up or "INCH" in up or "FMAT" in up):
            decimals = int(fmt.group(2))
        m = _TOOL.match(line)
        if m:
            tools[int(m.group(1))] = float(m.group(2)) * scale
            current = int(m.group(1))
            if header:
                continue
        tonly = _TOOL_ONLY.match(line)
        if tonly:
            current = int(tonly.group(1))
            header = False
            continue
        if header and not up.startswith(("X", "Y", "G")):
            continue
        compact = line.replace(" ", "")
        gm = re.search(r"G(\d+)", up)
        if gm:
            gn = int(gm.group(1))
            if gn == 0:
                mill = "rapid"
            elif gn == 1:
                mill = "mill"
            elif gn == 2:
                mill = "arc_cw"
            elif gn == 3:
                mill = "arc_ccw"
            elif gn in {5, 81}:
                mill = "drill"
        if "G85" in up:
            gm = re.search(
                r"(?:X([+-]?\d*\.?\d+))?(?:Y([+-]?\d*\.?\d+))?G85(?:X([+-]?\d*\.?\d+))?(?:Y([+-]?\d*\.?\d+))?",
                compact,
                re.I,
            )
            if gm:
                x0 = _coord(gm.group(1), scale=scale, decimals=decimals)
                y0 = _coord(gm.group(2), scale=scale, decimals=decimals)
                x1 = _coord(gm.group(3), scale=scale, decimals=decimals)
                y1 = _coord(gm.group(4), scale=scale, decimals=decimals)
                if x0 is None:
                    x0 = x
                if y0 is None:
                    y0 = y
                if x1 is None:
                    x1 = x0
                if y1 is None:
                    y1 = y0
                x, y = x1, y1
                dia = tools.get(current, 0.3)
                dcode = current or 1
                flashes.append(Flash(layer_name, x0, y0, dia, dia, "C", dcode))
                flashes.append(Flash(layer_name, x1, y1, dia, dia, "C", dcode))
                draws.append(Draw(layer_name, x0, y0, x1, y1, dia, "D"))
            continue
        xy = _XY.match(re.sub(r"G\d+", "", compact, flags=re.I))
        if not xy or (xy.group(1) is None and xy.group(2) is None):
            continue
        nx = _coord(xy.group(1), scale=scale, decimals=decimals)
        ny = _coord(xy.group(2), scale=scale, decimals=decimals)
        px, py = x, y
        if nx is not None:
            x = nx
        if ny is not None:
            y = ny
        dia = tools.get(current, 0.3)
        if mill == "rapid":
            continue
        if mill == "mill":
            draws.append(Draw(layer_name, px, py, x, y, dia, "D"))
            continue
        if mill in {"arc_cw", "arc_ccw"}:
            im = re.search(r"I([+-]?\d*\.?\d+)", compact, re.I)
            jm = re.search(r"J([+-]?\d*\.?\d+)", compact, re.I)
            ioff = _coord(im.group(1) if im else None, scale=scale, decimals=decimals) or 0.0
            joff = _coord(jm.group(1) if jm else None, scale=scale, decimals=decimals) or 0.0
            cx, cy = px + ioff, py + joff
            a0 = math.atan2(py - cy, px - cx)
            a1 = math.atan2(y - cy, x - cx)
            cw = mill == "arc_cw"
            if cw:
                if a1 >= a0:
                    a1 -= 2 * math.pi
            else:
                if a1 <= a0:
                    a1 += 2 * math.pi
            rad = math.hypot(px - cx, py - cy) or (dia / 2.0) or 0.15
            prev = (cx + rad * math.cos(a0), cy + rad * math.sin(a0))
            for step in range(1, 17):
                t = a0 + (a1 - a0) * step / 16
                cur = (cx + rad * math.cos(t), cy + rad * math.sin(t))
                draws.append(Draw(layer_name, prev[0], prev[1], cur[0], cur[1], dia, "D"))
                prev = cur
            continue
        flashes.append(
            Flash(layer_name, x, y, dia, dia, "C", current or 1)
        )
    apertures = {
        d: Aperture(d, "C", dia, dia)
        for d, dia in tools.items()
    }
    if not apertures:
        apertures[1] = Aperture(1, "C", 0.3, 0.3)
    return GerberLayer(
        path=str(path),
        unit=unit,
        decimals=decimals,
        apertures=apertures,
        flashes=flashes,
        regions=[],
        draws=draws,
        layers=[layer_name],
        source_names=[layer_name, "drill"],
    )


def parse_excellon(path: str | Path) -> GerberLayer:
    path = Path(path)
    text = path.read_text(encoding="latin-1", errors="replace")
    return parse_excellon_text(text, path=str(path))


def write_excellon(layer, path: str | Path) -> Path:
    """IPC-NC-349 / Excellon drill from circular flashes (millimetres)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flashes = list(getattr(layer, "flashes", None) or [])
    circ = [
        f
        for f in flashes
        if str(getattr(f, "kind", "C") or "C").upper()[:1] == "C"
        or abs(float(getattr(f, "width", 0) or 0) - float(getattr(f, "height", 0) or 0)) < 1e-6
    ]
    if not circ:
        circ = flashes
    tools: dict[float, int] = {}
    order: list[float] = []
    for f in circ:
        dia = abs(float(getattr(f, "width", 0) or 0) or float(getattr(f, "height", 0) or 0) or 0.3)
        key = round(dia, 4)
        if key not in tools:
            tools[key] = len(order) + 1
            order.append(key)
    lines = ["M48", "METRIC,TZ"]
    for dia in order:
        lines.append("T{0:02d}C{1:.4f}".format(tools[dia], dia))
    lines.append("%")
    lines.append("G90")
    lines.append("G05")
    cur = None
    for f in circ:
        dia = abs(float(getattr(f, "width", 0) or 0) or float(getattr(f, "height", 0) or 0) or 0.3)
        t = tools[round(dia, 4)]
        if cur != t:
            lines.append("T{0:02d}".format(t))
            cur = t
        lines.append("X{0:.3f}Y{1:.3f}".format(float(f.x), float(f.y)))
    lines.append("M30")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
