"""RS-274D photoplot (no %FS): industrial CAM still ships G70/G71 + D03 files.

GerView's RS-274X parser requires a format statement. This prefixes a
Ucamco-style FS/MO plus a default D10 so the same flash/draw path can run.
"""

from __future__ import annotations

import re
from pathlib import Path

from .gerber import GerberLayer, parse_gerber_text


def looks_like_rs274d(text: str, path: str = "") -> bool:
    head = (text or "")[:4000]
    if "%FS" in head or "%ADD" in head:
        return False
    up = head.upper()
    if "IN;" in up and ("PU" in up or "PD" in up):
        return False
    if "M48" in up and re.search(r"T\d+C", up):
        return False
    if up.count("*") < 3:
        return False
    if not re.search(r"D0?3\*", up):
        return False
    return "G90" in up or "G70" in up or "G71" in up or "M02" in up


def parse_rs274d_text(text: str, *, path: str = "memory") -> GerberLayer:
    """Parse RS-274D by injecting FS/MO (G70=inch 2.4, else mm 3.3)."""
    up = (text or "").upper()
    if "G70" in up and "G71" not in up:
        prefix = "%FSLAX24Y24*%\n%MOIN*%\n"
    else:
        prefix = "%FSLAX33Y33*%\n%MOMM*%\n"
    if "%ADD" not in up:
        prefix += "%ADD10C,0.2*%\n"
    return parse_gerber_text(prefix + (text or ""), path=path)


def parse_rs274d(path: str | Path) -> GerberLayer:
    path = Path(path)
    text = path.read_text(encoding="latin-1", errors="replace")
    return parse_rs274d_text(text, path=str(path))
