"""HPGL / HPGL2 plot: pen strokes become Gerber draws.

GerView has no HPGL pipeline in the install zip. This follows HP plotter
units (0.025 mm) and PU/PD/PA/PR used by CAM photoplot and stencil shops.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

from .gerber import Draw, GerberLayer

HPGL_EXTS = {".plt", ".hpgl", ".hpg"}
_CMD = re.compile(r"([A-Za-z]{1,3})([^;A-Za-z]*)")
_NUM = re.compile(r"[+-]?\d*\.?\d+")

# HPGL plotter unit: 0.025 mm (40 units per millimetre).
HPGL_MM = 0.025


def looks_like_hpgl(text: str, path: str = "") -> bool:
    suf = Path(path).suffix.lower()
    head = (text or "")[:2500]
    if "%FS" in head or "%ADD" in head:
        return False
    if suf in HPGL_EXTS:
        return True
    up = head.upper()
    if "M48" in up and re.search(r"T\d+C", up):
        return False
    if "IN;" in up and ("PU" in up or "PD" in up):
        return True
    cmds = up.count("PU") + up.count("PD")
    return cmds >= 3 and ";" in head


def _nums(blob: str) -> list[float]:
    out: list[float] = []
    for tok in _NUM.findall(blob or ""):
        try:
            out.append(float(tok))
        except ValueError:
            continue
    return out


def _pairs(vals: list[float]) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for i in range(0, len(vals) - 1, 2):
        pts.append((vals[i], vals[i + 1]))
    return pts


def parse_hpgl_text(text: str, *, path: str = "memory") -> GerberLayer:
    """Parse HPGL pen moves into millimetre draws."""
    x = y = 0.0
    pen_down = False
    absolute = True
    width = 0.15
    draws: list[Draw] = []
    layer_name = Path(path).stem or "hpgl"
    body = (text or "").replace("\n", ";").replace("\r", ";")
    for m in _CMD.finditer(body):
        op = m.group(1).upper()
        vals = _nums(m.group(2) or "")
        if op == "IN":
            x = y = 0.0
            pen_down = False
            absolute = True
            continue
        if op == "PW" and vals:
            # HPGL/2 pen width is millimetres.
            width = max(0.01, vals[0])
            continue
        if op == "CI" and vals:
            r = abs(vals[0]) * HPGL_MM
            if r > 1e-9:
                steps = 16
                for i in range(steps):
                    a0 = 2 * math.pi * i / steps
                    a1 = 2 * math.pi * (i + 1) / steps
                    draws.append(
                        Draw(
                            layer_name,
                            x + r * math.cos(a0),
                            y + r * math.sin(a0),
                            x + r * math.cos(a1),
                            y + r * math.sin(a1),
                            width,
                            "D",
                        )
                    )
            continue
        if op == "AA" and len(vals) >= 3:
            if absolute:
                cx, cy = vals[0] * HPGL_MM, vals[1] * HPGL_MM
            else:
                cx, cy = x + vals[0] * HPGL_MM, y + vals[1] * HPGL_MM
            sweep = math.radians(vals[2])
            r = math.hypot(x - cx, y - cy)
            if r > 1e-9 and abs(sweep) > 1e-12:
                a0 = math.atan2(y - cy, x - cx)
                steps = max(8, min(64, int(abs(vals[2]) / 8) + 8))
                px, py = x, y
                for i in range(1, steps + 1):
                    ang = a0 + sweep * i / steps
                    nx, ny = cx + r * math.cos(ang), cy + r * math.sin(ang)
                    draws.append(Draw(layer_name, px, py, nx, ny, width, "D"))
                    px, py = nx, ny
                x, y = px, py
            continue
        if op == "PA":
            absolute = True
            if not vals:
                continue
        elif op == "PR":
            absolute = False
            if not vals:
                continue
        elif op == "PU":
            pen_down = False
        elif op == "PD":
            pen_down = True
        else:
            continue
        pts = _pairs(vals)
        if op in {"PU", "PD"} and not pts:
            continue
        for nx, ny in pts:
            if absolute:
                tx, ty = nx * HPGL_MM, ny * HPGL_MM
            else:
                tx, ty = x + nx * HPGL_MM, y + ny * HPGL_MM
            if pen_down and (abs(tx - x) > 1e-12 or abs(ty - y) > 1e-12):
                draws.append(
                    Draw(layer_name, x, y, tx, ty, width, "D")
                )
            x, y = tx, ty
    return GerberLayer(
        path=str(path),
        unit="MM",
        decimals=3,
        apertures={},
        flashes=[],
        regions=[],
        draws=draws,
        layers=[layer_name],
        source_names=[layer_name, "hpgl"],
    )


def parse_hpgl(path: str | Path) -> GerberLayer:
    path = Path(path)
    text = path.read_text(encoding="latin-1", errors="replace")
    return parse_hpgl_text(text, path=str(path))
