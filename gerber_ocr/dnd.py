"""OS file drop: tkdnd, Windows WM_DROPFILES, and X11 XDND on Linux."""

from __future__ import annotations

import sys
import time
import tkinter as tk
from urllib.parse import quote, unquote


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
        out.extend(uris_to_paths(s) or ([s] if s else []))
    return out


def uris_to_paths(text: str) -> list[str]:
    out: list[str] = []
    for line in (text or "").replace("\0", "\n").splitlines():
        s = line.strip().strip("{}")
        if not s or s.startswith("#"):
            continue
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
    if not bound and sys.platform.startswith("linux"):
        if _bind_x11_xdnd(widget, callback):
            bound = True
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


# --- X11 XDND (Linux, no tkdnd) ------------------------------------------------
# GenericHandler only copies the XEvent. Replies use a second Display so Tk's
# Xlib lock is never re-entered from the C callback.

_ClientMessage = 33
_SelectionNotify = 31
_SelectionRequest = 30
_XA_ATOM = 4
_XEVENT_SIZE = 192
_OFF_DISPLAY = 24
_OFF_WINDOW = 32
_OFF_MSG = 40
_OFF_FORMAT = 48
_OFF_DATA0 = 56
_OFF_SEL_REQUESTOR = 32
_OFF_SEL_SELECTION = 40
_OFF_SEL_TARGET = 48
_OFF_SEL_PROPERTY = 56
_OFF_SEL_TIME = 64
_OFF_REQ_OWNER = 32
_OFF_REQ_REQUESTOR = 40
_OFF_REQ_SELECTION = 48
_OFF_REQ_TARGET = 56
_OFF_REQ_PROPERTY = 64
_OFF_REQ_TIME = 72

_xdnd_targets: dict[int, tuple[object, object]] = {}
_xdnd_pending: dict[str, object] = {}
_xdnd_queue: list[bytes] = []
_xdnd_generic_cb = None
_xdnd_poll_widget = None
_xdnd_poll_job = None
_x11_lib = None
_tk_lib = None
_helper_dpy = None
_A: dict[str, int] = {}
_XDND_CLIENT = frozenset()
_XDND_SEL = 0


def _load_x11():
    global _x11_lib
    if _x11_lib is not None:
        return _x11_lib
    import ctypes
    import ctypes.util

    name = ctypes.util.find_library("X11")
    if not name:
        raise OSError("libX11 not found")
    lib = ctypes.CDLL(name)
    lib.XOpenDisplay.restype = ctypes.c_void_p
    lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
    lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
    lib.XInternAtom.restype = ctypes.c_ulong
    lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
    lib.XChangeProperty.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
        ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
    ]
    lib.XGetWindowProperty.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_long, ctypes.c_long,
        ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p,
    ]
    lib.XConvertSelection.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
    ]
    lib.XSendEvent.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_long, ctypes.c_void_p]
    lib.XFlush.argtypes = [ctypes.c_void_p]
    lib.XFree.argtypes = [ctypes.c_void_p]
    lib.XDefaultRootWindow.restype = ctypes.c_ulong
    lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
    lib.XCreateSimpleWindow.restype = ctypes.c_ulong
    lib.XCreateSimpleWindow.argtypes = [
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_ulong, ctypes.c_ulong,
    ]
    lib.XDestroyWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    lib.XSetSelectionOwner.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]
    lib.XCheckTypedEvent.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    lib.XCheckTypedEvent.restype = ctypes.c_int
    _x11_lib = lib
    return lib


def _load_tk():
    global _tk_lib
    if _tk_lib is not None:
        return _tk_lib
    import ctypes
    import ctypes.util

    name = ctypes.util.find_library("tk8.6") or ctypes.util.find_library("tk8.7") or ctypes.util.find_library("tk")
    if not name:
        raise OSError("libtk not found")
    lib = ctypes.CDLL(name)
    lib.Tk_CreateGenericHandler.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.Tk_DeleteGenericHandler.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _tk_lib = lib
    return lib


def _helper() -> int:
    global _helper_dpy, _A, _XDND_CLIENT, _XDND_SEL
    if _helper_dpy:
        return _helper_dpy
    x11 = _load_x11()
    dpy = x11.XOpenDisplay(None)
    if not dpy:
        raise OSError("XOpenDisplay failed")
    names = (
        "XdndAware", "XdndEnter", "XdndPosition", "XdndStatus", "XdndLeave",
        "XdndDrop", "XdndFinished", "XdndSelection", "XdndActionCopy",
        "text/uri-list", "text/plain", "UTF8_STRING", "TARGETS", "STRING",
    )
    _A = {n: int(x11.XInternAtom(dpy, n.encode("ascii"), 0)) for n in names}
    _XDND_CLIENT = frozenset((_A["XdndEnter"], _A["XdndPosition"], _A["XdndLeave"], _A["XdndDrop"]))
    _XDND_SEL = _A["XdndSelection"]
    _helper_dpy = dpy
    return dpy


def _u(evp: int, off: int) -> int:
    import ctypes
    return int(ctypes.c_ulong.from_address(evp + off).value)


def _i(evp: int, off: int) -> int:
    import ctypes
    return int(ctypes.c_int.from_address(evp + off).value)


def _fill_client(buf, *, dpy, window, message, data):
    import ctypes
    ctypes.memset(ctypes.addressof(buf), 0, _XEVENT_SIZE)
    ctypes.c_int.from_buffer(buf, 0).value = _ClientMessage
    ctypes.c_int.from_buffer(buf, 16).value = 1
    ctypes.c_void_p.from_buffer(buf, _OFF_DISPLAY).value = dpy
    ctypes.c_ulong.from_buffer(buf, _OFF_WINDOW).value = window
    ctypes.c_ulong.from_buffer(buf, _OFF_MSG).value = message
    ctypes.c_int.from_buffer(buf, _OFF_FORMAT).value = 32
    for i, val in enumerate(data[:5]):
        ctypes.c_long.from_buffer(buf, _OFF_DATA0 + i * 8).value = int(val or 0)


def _set_xdnd_aware(xid: int) -> None:
    import ctypes
    dpy = _helper()
    x11 = _load_x11()
    ver = ctypes.c_ulong(5)
    x11.XChangeProperty(dpy, xid, _A["XdndAware"], _XA_ATOM, 32, 0, ctypes.byref(ver), 1)
    x11.XFlush(dpy)


def _bind_x11_xdnd(widget, callback) -> bool:
    import ctypes

    try:
        tk_lib = _load_tk()
        _helper()
        widget.update_idletasks()
        xid = int(widget.winfo_id())
        top = int(widget.winfo_toplevel().winfo_id())
        _set_xdnd_aware(xid)
        if top != xid:
            _set_xdnd_aware(top)
    except Exception:
        return False

    _xdnd_targets[xid] = (widget, callback)
    _xdnd_targets[top] = (widget, callback)

    def _forget(_evt=None, ids=(xid, top), host=widget):
        for wid in ids:
            _xdnd_targets.pop(wid, None)
        _stop_poller(host)

    try:
        widget.bind("<Destroy>", _forget, add="+")
    except tk.TclError:
        pass

    _install_generic_handler()
    _ensure_poller(widget)
    widget._xdnd_bound = True
    return True


def _poller_dead() -> bool:
    live = _xdnd_poll_widget
    if live is None:
        return True
    try:
        return not bool(live.winfo_exists())
    except tk.TclError:
        return True


def _install_generic_handler() -> None:
    import ctypes

    global _xdnd_generic_cb
    tk_lib = _load_tk()
    if _xdnd_generic_cb is None:
        Generic = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

        def _generic(_cd, evp):
            try:
                evp = int(evp)
                typ = ctypes.c_int.from_address(evp).value
                if typ == _ClientMessage:
                    msg = ctypes.c_ulong.from_address(evp + _OFF_MSG).value
                    if msg in _XDND_CLIENT:
                        _xdnd_queue.append(ctypes.string_at(evp, _XEVENT_SIZE))
                        return 1
                elif typ == _SelectionNotify:
                    sel = ctypes.c_ulong.from_address(evp + _OFF_SEL_SELECTION).value
                    if sel == _XDND_SEL:
                        _xdnd_queue.append(ctypes.string_at(evp, _XEVENT_SIZE))
                        return 1
            except Exception:
                return 0
            return 0

        _xdnd_generic_cb = Generic(_generic)
        tk_lib.Tk_CreateGenericHandler(_xdnd_generic_cb, None)
        return
    if _poller_dead():
        tk_lib.Tk_DeleteGenericHandler(_xdnd_generic_cb, None)
        tk_lib.Tk_CreateGenericHandler(_xdnd_generic_cb, None)


def _stop_poller(host) -> None:
    global _xdnd_poll_widget, _xdnd_poll_job
    if _xdnd_poll_widget is not host:
        return
    job = _xdnd_poll_job
    _xdnd_poll_job = None
    _xdnd_poll_widget = None
    if job is not None:
        try:
            host.after_cancel(job)
        except tk.TclError:
            pass


def _ensure_poller(widget) -> None:
    global _xdnd_poll_widget, _xdnd_poll_job
    if not _poller_dead():
        return
    _xdnd_poll_widget = widget

    def tick(host=widget):
        global _xdnd_poll_widget, _xdnd_poll_job
        drain_xdnd_queue()
        try:
            if host.winfo_exists():
                _xdnd_poll_job = host.after(20, tick)
                return
        except tk.TclError:
            pass
        if _xdnd_poll_widget is host:
            _xdnd_poll_widget = None
            _xdnd_poll_job = None

    try:
        _xdnd_poll_job = widget.after(20, tick)
    except tk.TclError:
        if _xdnd_poll_widget is widget:
            _xdnd_poll_widget = None
            _xdnd_poll_job = None


def _lookup_target(xid: int):
    hit = _xdnd_targets.get(xid)
    if hit is not None:
        return hit
    if _xdnd_targets:
        return next(iter(_xdnd_targets.values()))
    return None


def drain_xdnd_queue() -> None:
    import ctypes

    if not _xdnd_queue:
        return
    dpy = _helper()
    x11 = _load_x11()
    while _xdnd_queue:
        blob = _xdnd_queue.pop(0)
        buf = ctypes.create_string_buffer(blob, _XEVENT_SIZE)
        evp = ctypes.addressof(buf)
        typ = _i(evp, 0)
        if typ == _ClientMessage:
            _handle_client(dpy, x11, evp)
        elif typ == _SelectionNotify:
            _handle_sel_notify(dpy, x11, evp)


def _handle_client(dpy, x11, evp: int) -> None:
    import ctypes

    window = _u(evp, _OFF_WINDOW)
    msg = _u(evp, _OFF_MSG)
    data0 = ctypes.c_long.from_address(evp + _OFF_DATA0).value & 0xFFFFFFFF
    data2 = ctypes.c_long.from_address(evp + _OFF_DATA0 + 16).value & 0xFFFFFFFF
    if msg == _A["XdndEnter"]:
        _xdnd_pending["source"] = data0
        _xdnd_pending["window"] = window
        return
    if msg == _A["XdndPosition"]:
        src = data0 or int(_xdnd_pending.get("source") or 0)
        _xdnd_pending["source"] = src
        _xdnd_pending["window"] = window
        if src:
            buf = ctypes.create_string_buffer(_XEVENT_SIZE)
            _fill_client(
                buf, dpy=dpy, window=src, message=_A["XdndStatus"],
                data=(window, 1, 0, 0, _A["XdndActionCopy"]),
            )
            x11.XSendEvent(dpy, src, 0, 0, buf)
            x11.XFlush(dpy)
        return
    if msg == _A["XdndLeave"]:
        _xdnd_pending.clear()
        return
    if msg == _A["XdndDrop"]:
        src = data0 or int(_xdnd_pending.get("source") or 0)
        stamp = data2
        _xdnd_pending["source"] = src
        _xdnd_pending["window"] = window
        _xdnd_pending["time"] = stamp
        prop = _A["text/uri-list"]
        x11.XConvertSelection(dpy, _A["XdndSelection"], _A["text/uri-list"], prop, window, stamp or 0)
        x11.XFlush(dpy)


def _handle_sel_notify(dpy, x11, evp: int) -> None:
    import ctypes

    requestor = _u(evp, _OFF_SEL_REQUESTOR)
    selection = _u(evp, _OFF_SEL_SELECTION)
    prop = _u(evp, _OFF_SEL_PROPERTY)
    if selection != _A["XdndSelection"]:
        return
    paths: list[str] = []
    if prop:
        paths = _read_uri_prop(dpy, requestor, prop)
    src = int(_xdnd_pending.get("source") or 0)
    window = int(_xdnd_pending.get("window") or requestor)
    if src:
        buf = ctypes.create_string_buffer(_XEVENT_SIZE)
        _fill_client(
            buf, dpy=dpy, window=src, message=_A["XdndFinished"],
            data=(window, 1 if paths else 0, _A["XdndActionCopy"], 0, 0),
        )
        x11.XSendEvent(dpy, src, 0, 0, buf)
        x11.XFlush(dpy)
    _xdnd_pending.clear()
    hit = _lookup_target(requestor) or _lookup_target(window)
    if paths and hit is not None:
        widget, callback = hit
        try:
            widget.after(0, lambda p=list(paths), cb=callback: cb(p))
        except Exception:
            callback(paths)


def _read_uri_prop(dpy: int, window: int, prop: int) -> list[str]:
    import ctypes

    x11 = _load_x11()
    actual_type = ctypes.c_ulong()
    actual_fmt = ctypes.c_int()
    nitems = ctypes.c_ulong()
    bytes_after = ctypes.c_ulong()
    raw = ctypes.c_void_p()
    status = x11.XGetWindowProperty(
        dpy, window, prop, 0, 65536, 1, 0,
        ctypes.byref(actual_type), ctypes.byref(actual_fmt),
        ctypes.byref(nitems), ctypes.byref(bytes_after), ctypes.byref(raw),
    )
    if status != 0 or not raw.value:
        return []
    try:
        n = int(nitems.value)
        buf = ctypes.string_at(raw.value, n)
        text = buf.decode("utf-8", errors="replace")
    finally:
        x11.XFree(raw.value)
    return uris_to_paths(text)


def send_xdnd_drop(target_xid: int, paths: list[str], pump=None, timeout: float = 3.0) -> bool:
    """Act as an XDND source and drop *paths* onto *target_xid*. Used by tests/walkthrough."""
    import ctypes

    if not paths:
        return False
    x11 = _load_x11()
    dpy = x11.XOpenDisplay(None)
    if not dpy:
        return False
    fulfilled = False
    try:
        atoms = {n: int(x11.XInternAtom(dpy, n.encode("ascii"), 0)) for n in (
            "XdndEnter", "XdndPosition", "XdndDrop", "XdndSelection", "XdndActionCopy",
            "text/uri-list", "text/plain", "UTF8_STRING", "TARGETS", "STRING",
        )}
        root = x11.XDefaultRootWindow(dpy)
        src = x11.XCreateSimpleWindow(dpy, root, 0, 0, 1, 1, 0, 0, 0)
        x11.XSetSelectionOwner(dpy, atoms["XdndSelection"], src, 0)
        payload = ("\r\n".join("file://" + quote(p, safe="/") for p in paths) + "\r\n").encode("utf-8")
        buf = ctypes.create_string_buffer(_XEVENT_SIZE)
        _fill_client(
            buf, dpy=dpy, window=target_xid, message=atoms["XdndEnter"],
            data=(src, 5 << 24, atoms["text/uri-list"], atoms["UTF8_STRING"], atoms["text/plain"]),
        )
        x11.XSendEvent(dpy, target_xid, 0, 0, buf)
        _fill_client(
            buf, dpy=dpy, window=target_xid, message=atoms["XdndPosition"],
            data=(src, 0, (200 << 16) | 200, 0, atoms["XdndActionCopy"]),
        )
        x11.XSendEvent(dpy, target_xid, 0, 0, buf)
        x11.XFlush(dpy)
        if pump:
            pump()
        drain_xdnd_queue()
        _fill_client(
            buf, dpy=dpy, window=target_xid, message=atoms["XdndDrop"],
            data=(src, 0, 0, 0, 0),
        )
        x11.XSendEvent(dpy, target_xid, 0, 0, buf)
        x11.XFlush(dpy)
        deadline = time.time() + timeout
        ev = ctypes.create_string_buffer(_XEVENT_SIZE)
        while time.time() < deadline:
            if pump:
                pump()
            drain_xdnd_queue()
            while x11.XCheckTypedEvent(dpy, _SelectionRequest, ev):
                owner = _u(int(ctypes.addressof(ev)), _OFF_REQ_OWNER)
                if owner != src:
                    continue
                requestor = _u(int(ctypes.addressof(ev)), _OFF_REQ_REQUESTOR)
                target = _u(int(ctypes.addressof(ev)), _OFF_REQ_TARGET)
                prop = _u(int(ctypes.addressof(ev)), _OFF_REQ_PROPERTY) or target
                stamp = _u(int(ctypes.addressof(ev)), _OFF_REQ_TIME)
                if target in (atoms["text/uri-list"], atoms["text/plain"], atoms["UTF8_STRING"], atoms["STRING"]):
                    x11.XChangeProperty(dpy, requestor, prop, target, 8, 0, payload, len(payload))
                    fulfilled = True
                elif target == atoms["TARGETS"]:
                    arr = (ctypes.c_ulong * 3)(atoms["text/uri-list"], atoms["UTF8_STRING"], atoms["text/plain"])
                    x11.XChangeProperty(dpy, requestor, prop, _XA_ATOM, 32, 0, arr, 3)
                note = ctypes.create_string_buffer(_XEVENT_SIZE)
                ctypes.c_int.from_buffer(note, 0).value = _SelectionNotify
                ctypes.c_int.from_buffer(note, 16).value = 1
                ctypes.c_void_p.from_buffer(note, _OFF_DISPLAY).value = dpy
                ctypes.c_ulong.from_buffer(note, _OFF_SEL_REQUESTOR).value = requestor
                ctypes.c_ulong.from_buffer(note, _OFF_SEL_SELECTION).value = atoms["XdndSelection"]
                ctypes.c_ulong.from_buffer(note, _OFF_SEL_TARGET).value = target
                ctypes.c_ulong.from_buffer(note, _OFF_SEL_PROPERTY).value = prop
                ctypes.c_ulong.from_buffer(note, _OFF_SEL_TIME).value = stamp
                x11.XSendEvent(dpy, requestor, 0, 0, note)
                x11.XFlush(dpy)
            if fulfilled:
                if pump:
                    pump()
                drain_xdnd_queue()
                if pump:
                    pump()
                break
            time.sleep(0.02)
        x11.XDestroyWindow(dpy, src)
        x11.XFlush(dpy)
    finally:
        x11.XCloseDisplay(dpy)
    return fulfilled
