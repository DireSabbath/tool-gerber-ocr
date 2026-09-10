"""Portable font lookup for Tk UI and Pillow OCR/export."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_BUNDLE = Path(__file__).resolve().parent / "fonts"

_LINUX_TTF = (
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
)


def bundled_ttf() -> Path | None:
    p = _BUNDLE / "DejaVuSans-Bold.ttf"
    return p if p.is_file() else None


def truetype_candidates() -> list[str]:
    out: list[str] = []
    bundled = bundled_ttf()
    if sys.platform == "win32":
        if bundled is not None:
            out.append(str(bundled))
        windir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        out.extend(
            str(windir / name)
            for name in (
                "arialbd.ttf",
                "arial.ttf",
                "consolab.ttf",
                "consola.ttf",
                "msyhbd.ttc",
                "msyh.ttc",
            )
        )
        out.extend(_LINUX_TTF)
    else:
        out.extend(_LINUX_TTF)
        if bundled is not None:
            out.append(str(bundled))
    seen: set[str] = set()
    uniq: list[str] = []
    for p in out:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return uniq


def ui_font(size: int = 10) -> tuple[str, int]:
    if sys.platform == "win32":
        return ("Microsoft YaHei UI", size)
    return ("WenQuanYi Micro Hei", size)


def mono_font(size: int = 10) -> tuple[str, int]:
    if sys.platform == "win32":
        return ("Consolas", size)
    return ("DejaVu Sans Mono", size)
