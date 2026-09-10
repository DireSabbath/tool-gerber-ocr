"""Pointer / mouse-wheel helpers for the CAD view.

Windows Tk sends MouseWheel with +/-120 per notch (precision pads send smaller
deltas) and often with x/y that are not canvas-local. Linux uses Button-4/5.
"""

from __future__ import annotations

ZOOM_BASE = 1.12
_MAX_NOTCHES = 4.0


def wheel_notches(delta: int | float = 0, num: int = 0) -> float:
    """Positive = zoom in (scroll up / away from user)."""
    n = int(num or 0)
    if n == 4:
        return 1.0
    if n == 5:
        return -1.0
    try:
        d = int(delta or 0)
    except (TypeError, ValueError):
        return 0.0
    if d == 0:
        return 0.0
    steps = d / 120.0
    if steps > _MAX_NOTCHES:
        return _MAX_NOTCHES
    if steps < -_MAX_NOTCHES:
        return -_MAX_NOTCHES
    return steps


def wheel_zoom_factor(delta: int | float = 0, num: int = 0, *, base: float = ZOOM_BASE) -> float:
    n = wheel_notches(delta, num)
    if n == 0:
        return 1.0
    return float(base) ** n


def event_canvas_xy(canvas, evt) -> tuple[int, int]:
    """Canvas-local pointer for zoom-about-cursor.

    Button-4/5 already carry widget coords. MouseWheel on Windows often does not,
    so prefer the pointer when it lies on the canvas.
    """
    ex = int(getattr(evt, "x", 0) or 0)
    ey = int(getattr(evt, "y", 0) or 0)
    num = int(getattr(evt, "num", 0) or 0)
    if num in (4, 5):
        return ex, ey
    try:
        x = int(canvas.winfo_pointerx() - canvas.winfo_rootx())
        y = int(canvas.winfo_pointery() - canvas.winfo_rooty())
        w = max(int(canvas.winfo_width()), 1)
        h = max(int(canvas.winfo_height()), 1)
        if 0 <= x <= w and 0 <= y <= h:
            return x, y
    except Exception:
        pass
    return ex, ey
