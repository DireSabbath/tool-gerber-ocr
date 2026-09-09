"""OS file drop: tkdnd when present, WM_DROPFILES on Windows, Tcl <<Drop>> elsewhere."""

from __future__ import annotations

import sys
import tkinter as tk
from urllib.parse import unquote


def split_drop_data(data: str, widget=None) -> list[str]:
    raw = (data or "").strip()
    if not raw:
        return []
    parts = None
    if widget is not None:
        try:
            parts = list(widget.tk.splitlist(raw))
        except (tk.TclError, AttributeError):
            parts = None
    if parts is None:
        parts = _split_braces(raw)
    out: list[str] = []
    for item in parts:
        s = str(item).strip().strip("{}")
        if s.startswith("file://"):
            s = unquote(s[7:])
            if s.startswith("localhost/"):
                s = s[9:]
            elif len(s) >= 3 and s[0] == "/" and s[2] == ":":
                s = s[1:]
        if s:
            out.append(s)
    return out


def _split_braces(text: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text.replace("\r", "\n"):
        if ch == "{":
            if depth > 0:
                buf.append(ch)
            depth += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                piece = "".join(buf).strip()
                if piece:
                    out.append(piece)
                buf = []
            else:
                buf.append(ch)
            continue
        if ch.isspace() and depth == 0:
            piece = "".join(buf).strip()
            if piece:
                out.append(piece)
            buf = []
            continue
        buf.append(ch)
    piece = "".join(buf).strip()
    if piece:
        out.append(piece)
    return out


def bind_file_drop(widget, callback) -> bool:
    """Register file drop. callback(paths: list[str]). Returns True if a backend bound."""

    def handler(event=None):
        data = ""
        if event is not None:
            data = getattr(event, "data", None) or ""
        paths = split_drop_data(data, widget)
        if paths:
            callback(paths)
        return "break"

    widget._file_drop_handler = handler
    bound = False
    try:
        widget.tk.call("package", "require", "tkdnd")
        try:
            widget.tk.call("tkdnd::drop_target", "register", widget._w, "DND_Files")
        except tk.TclError:
            widget.tk.call("tkdnd::drop_target", "register", widget._w, "*")
        widget.bind("<<Drop>>", handler)
        bound = True
    except tk.TclError:
        widget.bind("<<Drop>>", handler)
    if sys.platform == "win32":
        if _bind_win_dropfiles(widget, callback):
            bound = True
    return bound


def _bind_win_dropfiles(widget, callback) -> bool:
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return False

    try:
        widget.update_idletasks()
        hwnd = int(widget.winfo_id())
        ctypes.windll.shell32.DragAcceptFiles(wintypes.HWND(hwnd), True)
    except Exception:
        return False

    GWL_WNDPROC = -4
    WM_DROPFILES = 0x0233
    prototype = ctypes.WINFUNCTYPE(
        ctypes.c_long, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )
    GetWindowLong = getattr(ctypes.windll.user32, "GetWindowLongPtrW", None) or ctypes.windll.user32.GetWindowLongW
    SetWindowLong = getattr(ctypes.windll.user32, "SetWindowLongPtrW", None) or ctypes.windll.user32.SetWindowLongW
    prev = GetWindowLong(hwnd, GWL_WNDPROC)

    def wndproc(h, msg, wp, lp):
        if msg == WM_DROPFILES:
            count = ctypes.windll.shell32.DragQueryFileW(wp, 0xFFFFFFFF, None, 0)
            paths = []
            buf = ctypes.create_unicode_buffer(1024)
            for i in range(count):
                ctypes.windll.shell32.DragQueryFileW(wp, i, buf, 1024)
                if buf.value:
                    paths.append(buf.value)
            ctypes.windll.shell32.DragFinish(wp)
            if paths:
                try:
                    widget.after(0, lambda p=paths: callback(p))
                except tk.TclError:
                    callback(paths)
            return 0
        return ctypes.windll.user32.CallWindowProcW(prev, h, msg, wp, lp)

    cb = prototype(wndproc)
    widget._file_drop_wndproc = cb
    SetWindowLong(hwnd, GWL_WNDPROC, cb)
    return True
