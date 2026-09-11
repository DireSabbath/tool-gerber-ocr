"""Pointer / mouse-wheel helpers for the CAD view.

Windows Tk translates WM_MOUSEWHEEL (including SendInput) into a MouseWheel
event with delta +/-120 per notch (precision pads send smaller deltas). Tk
fills inapplicable Event fields with the string '??' — notably event.num —
so callers must not pass that to int() unguarded. Linux uses Button-4/5.
"""

from __future__ import annotations

ZOOM_BASE = 1.12
_MAX_NOTCHES = 4.0


def field_int(value, default: int = 0) -> int:
    """Tk Event ints; '??' / None / '' become *default* (Tk 8.4.2+)."""
    if value is None or value == "" or value == "??":
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def signed16(value) -> int:
    n = field_int(value, 0) & 0xFFFF
    return n - 0x10000 if n >= 0x8000 else n


def decode_wm_mousewheel_wparam(wparam: int) -> int:
    """GET_WHEEL_DELTA_WPARAM: signed 16-bit hiword of WM_MOUSEWHEEL wParam."""
    return signed16(int(wparam) >> 16)


def event_wheel_parts(evt) -> tuple[int, int]:
    """(delta, num) from a Tk event or a fake with the same attributes."""
    delta = field_int(getattr(evt, "delta", 0), 0)
    num = field_int(getattr(evt, "num", 0), 0)
    if delta > 32767:
        delta -= 65536
    elif delta < -32768:
        delta += 65536
    return delta, num


def wheel_notches(delta: int | float = 0, num: int | str = 0) -> float:
    """Positive = zoom in (scroll up / away from user)."""
    n = field_int(num, 0)
    if n == 4:
        return 1.0
    if n == 5:
        return -1.0
    d = field_int(delta, 0)
    if d == 0:
        return 0.0
    if d > 32767:
        d -= 65536
    elif d < -32768:
        d += 65536
    if d == 0:
        return 0.0
    steps = d / 120.0
    if steps > _MAX_NOTCHES:
        return _MAX_NOTCHES
    if steps < -_MAX_NOTCHES:
        return -_MAX_NOTCHES
    return steps


def wheel_zoom_factor(delta: int | float = 0, num: int | str = 0, *, base: float = ZOOM_BASE) -> float:
    n = wheel_notches(delta, num)
    if n == 0:
        return 1.0
    return float(base) ** n


def generate_tk_mousewheel(widget, delta: int = 120, x: int = 0, y: int = 0) -> None:
    """Same Tk MouseWheel payload Windows builds from WM_MOUSEWHEEL / SendInput.

    type=38, event.delta=±120 (or the given delta), event.num='??'.
    Does not inject a Win32 mouse packet; Linux CI cannot SendInput.
    """
    widget.event_generate("<MouseWheel>", delta=int(delta), x=int(x), y=int(y), when="now")


def generate_tk_button_wheel(widget, *, up: bool, x: int = 0, y: int = 0) -> None:
    """X11 wheel: Button-4 = up / zoom in, Button-5 = down / zoom out.

    Linux also synthesizes MouseWheel; CadApp drops same-direction Button-4/5
    within 10ms of a MouseWheel, so tests must not fire both back-to-back.
    """
    seq = "<Button-4>" if up else "<Button-5>"
    widget.event_generate(seq, x=int(x), y=int(y), when="now")


def _root_xy(evt) -> tuple[int, int] | None:
    """Tk 8.4.2+ fills unused Event fields with '??' (same as event.num)."""
    xr = getattr(evt, "x_root", None)
    yr = getattr(evt, "y_root", None)
    if xr in (None, "", "??") or yr in (None, "", "??"):
        return None
    try:
        return int(float(xr)), int(float(yr))
    except (TypeError, ValueError):
        return None


def event_overlay_xy(canvas, evt) -> tuple[int, int]:
    """Canvas-local xy for overlay hairs (GerView XOR cross).

    Overlay widgets sit on the pointer, so evt.x/y are hair-local.
    Real Tk events carry x_root/y_root; Windows may send '??' instead.
    Test stubs without x_root keep evt.x/y. Do not use winfo_pointer* for
    those stubs — only when the event widget is the overlay hair itself.
    """
    root = _root_xy(evt)
    if root is not None:
        try:
            return root[0] - int(canvas.winfo_rootx()), root[1] - int(canvas.winfo_rooty())
        except Exception:
            pass
    widget = getattr(evt, "widget", None)
    if widget is not None and widget is not canvas:
        try:
            return (
                int(canvas.winfo_pointerx() - canvas.winfo_rootx()),
                int(canvas.winfo_pointery() - canvas.winfo_rooty()),
            )
        except Exception:
            pass
    return field_int(getattr(evt, "x", 0), 0), field_int(getattr(evt, "y", 0), 0)


def apply_overlay_xy(canvas, evt) -> tuple[int, int]:
    x, y = event_overlay_xy(canvas, evt)
    try:
        evt.x = x
        evt.y = y
    except Exception:
        pass
    return x, y


def event_canvas_xy(canvas, evt) -> tuple[int, int]:
    """Canvas-local pointer for zoom-about-cursor.

    Button-4/5 already carry widget coords. MouseWheel on Windows often does not,
    so prefer the pointer when it lies on the canvas.
    """
    ex = field_int(getattr(evt, "x", 0), 0)
    ey = field_int(getattr(evt, "y", 0), 0)
    num = field_int(getattr(evt, "num", 0), 0)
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
