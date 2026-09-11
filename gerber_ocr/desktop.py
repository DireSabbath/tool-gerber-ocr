"""独立程序窗口：Gerber 查看与丝印位号 OCR 校正。"""

from __future__ import annotations

import math
import os
import queue
import re
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

import numpy as np
from PIL import Image, ImageDraw, ImageTk

from .export import write_csv, write_pdf_map, write_xlsx
from .fonts import mono_font, ui_font
from .gerber import content_bounds
from .layer_panel import LayerPanel
from .pipeline import PipelineResult, collect_gerbers, collect_job_gerbers, list_import_entries, list_sample_jobs, run_pipeline
from .render import mm_to_px, rasterize_layers
from .dxf_io import collect_drawings
from .packages import MOVE_STEPS, rotate_item
from .panel import PanelSpec, extend_array
from .viewer_tools import ViewerToolsMixin, evt_alt, evt_ctrl, evt_shift
from .load_job import assemble_loaded_job, parse_import_path
from .view_input import apply_overlay_xy, event_canvas_xy, event_wheel_parts, wheel_zoom_factor
from .view_layers import (
    COORD_KEY,
    build_view_layers,
    collect_pad_shapes,
    compose_view,
    compose_window,
    gerber_union_mask,
    layer_vector_window,
    stub_board_image,
)
from .pad_geom import (
    collect_layer_prims,
    item_hits_marquee_mm,
    obb_corners,
    pad_poly,
    pads_obb,
    prim_hits_rect,
)

APP_TITLE = "Gerber 位号识别"
APP_TITLE_SHORT = "Gerber 位号识别"
PAD_COLOR = (210, 32, 120)
SILK_COLOR = (64, 192, 232)
BG = (0, 0, 0)
HUD_BG = "#000000"
BTN_BG = "#e8e8e8"
BTN_FG = "#111111"
YELLOW = "#f2e14a"
FONT_UI = ui_font(10)
FONT_MONO = mono_font(10)
FONT_BTN = ui_font(10)
SEL_CROSS_MM = 0.2  # GerView 选中的坐标十字架大小
COORD_MARKER_HEX = "#ff0000"
FILE_FILTER = "RS274X 或 DXF 文件"

_REF_KEY = re.compile(r"([A-Z]+)(\d+)([A-Z]*)")


def _compose_rgb(silk_mask, paste_mask, pad_color, silk_color) -> Image.Image:
    h, w = silk_mask.shape
    rgb = np.zeros((h, w, 3), dtype=np.uint8)
    rgb[paste_mask] = tuple(pad_color)
    rgb[silk_mask] = tuple(silk_color)
    mix = tuple(int((a + b) / 2) for a, b in zip(pad_color, silk_color))
    rgb[paste_mask & silk_mask] = mix
    return Image.fromarray(rgb, "RGB")


def _cad_image(
    silk,
    paste,
    dpi: int = 200,
    pad_color=PAD_COLOR,
    silk_color=SILK_COLOR,
) -> tuple[Image.Image, tuple, float, np.ndarray, np.ndarray]:
    layers = list(paste or []) + list(silk or [])
    if not layers:
        z = np.zeros((8, 8), dtype=bool)
        img = Image.new("RGB", (8, 8), BG)
        return img, (0, 0, 0, 0), dpi / 25.4, z, z
    bounds = content_bounds(layers)
    silk_img, origin, ppm = rasterize_layers(
        silk or paste,
        dpi=dpi,
        bounds=bounds,
        bg=0,
        fg=255,
        skip_large_outlines=False,
        draw_strokes=True,
        max_stroke_mm=1e9,
    )
    paste_img, _, _ = rasterize_layers(
        paste or silk,
        dpi=dpi,
        bounds=bounds,
        bg=0,
        fg=255,
        skip_large_outlines=True,
        draw_strokes=False,
    )
    s = np.array(silk_img)
    p = np.array(paste_img)
    silk_mask = s > 20
    paste_mask = p > 20
    img = _compose_rgb(silk_mask, paste_mask, pad_color, silk_color)
    return img, origin, ppm, silk_mask, paste_mask


def _pad_union_mm(item) -> tuple[float, float, float, float]:
    pads = list(getattr(item, "pads", None) or ())
    if pads:
        xs0 = [p[0] - p[2] / 2 for p in pads]
        ys0 = [p[1] - p[3] / 2 for p in pads]
        xs1 = [p[0] + p[2] / 2 for p in pads]
        ys1 = [p[1] + p[3] / 2 for p in pads]
        pad = 0.08
        return min(xs0) - pad, min(ys0) - pad, max(xs1) + pad, max(ys1) + pad
    w = max(float(getattr(item, "width", 0) or 0), 0.6)
    h = max(float(getattr(item, "height", 0) or 0), 0.4)
    x, y = float(item.x), float(item.y)
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _q(value: float, step: float) -> float:
    return round(round(float(value) / step) * step, 3)


def _group_key(item) -> tuple:
    """按焊盘数量、焊盘大小和封装外形分组（与位号无关）。"""
    pads = tuple(getattr(item, "pads", None) or ())
    w = float(getattr(item, "width", 0) or 0)
    h = float(getattr(item, "height", 0) or 0)
    n = len(pads) or int(getattr(item, "pad_count", 0) or 0)
    span = (_q(min(w, h), 1.0), _q(max(w, h), 1.0))
    if pads:
        mins = [min(float(p[2]), float(p[3])) for p in pads]
        maxs = [max(float(p[2]), float(p[3])) for p in pads]
        pad = (_q(sum(mins) / len(mins), 0.2), _q(sum(maxs) / len(maxs), 0.2))
        return ("p", n, pad, span)
    return ("s", n, span)


def _refdes_sort_key(refdes: str, idx: int):
    r = (refdes or "").upper()
    m = _REF_KEY.fullmatch(r)
    if m:
        return (0, m.group(1), int(m.group(2)), m.group(3), idx)
    return (1, r or "~", 0, "", idx)


def _btn(parent, text, cmd, **kw):
    opts = dict(
        text=text,
        command=cmd,
        relief=tk.RAISED,
        bg=BTN_BG,
        fg=BTN_FG,
        font=FONT_BTN,
        padx=8,
        pady=1,
        highlightthickness=0,
        bd=1,
    )
    opts.update(kw)
    return tk.Button(parent, **opts)


class ImportDialog:
    """文件导入：选择 RS-274X Gerber 图层。"""

    def __init__(self, app: "CadApp", title: str | None = None):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title(title or "文件导入")
        self.win.geometry("860x520")
        self.win.transient(app.root)
        self.win.grab_set()
        self.folder = Path(app.samples_root)
        self.choice: list[str] | None = None
        self._kinds: list[str] = []

        body = tk.Frame(self.win)
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        nav = tk.Frame(body, width=148, bg="#f7f7f7")
        nav.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 6))
        nav.pack_propagate(False)
        tk.Label(nav, text="快速访问", bg="#f7f7f7", font=FONT_UI, anchor="w").pack(
            fill=tk.X, padx=8, pady=(8, 2)
        )
        self.nav = tk.Listbox(nav, font=FONT_UI, exportselection=False)
        self.nav.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)
        self._nav_paths: list[Path] = []
        for label, path in self._shortcut_paths():
            self.nav.insert(tk.END, label)
            self._nav_paths.append(path)
        self.nav.bind("<<ListboxSelect>>", self._on_nav)

        left = tk.Frame(body)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        top = tk.Frame(left)
        top.pack(fill=tk.X)
        tk.Label(top, text="查找范围:", font=FONT_UI).pack(side=tk.LEFT)
        self.path_var = tk.StringVar(value=str(self.folder))
        self.path_entry = tk.Entry(top, textvariable=self.path_var, font=FONT_MONO)
        self.path_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
        self.path_entry.bind("<Return>", lambda e: self._go_typed_path())
        _btn(top, "浏览", self._browse).pack(side=tk.LEFT)

        list_fr = tk.Frame(left)
        list_fr.pack(fill=tk.BOTH, expand=True, pady=6)
        self.scroll_y = tk.Scrollbar(list_fr, orient=tk.VERTICAL)
        self.listbox = tk.Listbox(
            list_fr,
            font=FONT_MONO,
            selectmode=tk.EXTENDED,
            yscrollcommand=self.scroll_y.set,
        )
        self.scroll_y.config(command=self.listbox.yview)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        self.scroll_y.grid(row=0, column=1, sticky="ns")
        self.scroll_x = tk.Scrollbar(list_fr, orient=tk.HORIZONTAL, command=lambda *a: self.listbox.xview(*a))
        self.listbox.configure(xscrollcommand=self.scroll_x.set)
        self.scroll_x.grid(row=1, column=0, sticky="ew")
        list_fr.grid_rowconfigure(0, weight=1)
        list_fr.grid_columnconfigure(0, weight=1)
        self.listbox.bind("<Double-Button-1>", lambda e: self._ok())
        self.listbox.bind("<Return>", lambda e: self._ok())
        self.listbox.bind("<<ListboxSelect>>", self._on_pick)
        self.meta_lbl = tk.Label(left, text="RS274X 或 DXF 文件 (*.*)", font=FONT_UI, anchor="w")
        self.meta_lbl.pack(fill=tk.X)

        right = tk.Frame(body, width=210, bg="#f3f3f3")
        right.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))
        right.pack_propagate(False)
        tk.Label(right, text="处理选项", bg="#f3f3f3", font=FONT_UI).pack(anchor="w", padx=8, pady=6)
        _btn(right, "导入 Gerber", self._ok, width=16).pack(pady=4)
        tk.Label(right, text="字体大小", bg="#f3f3f3", font=FONT_UI).pack(anchor="w", padx=8, pady=(12, 0))
        tk.Entry(right, width=10).pack(anchor="w", padx=8)
        tk.Label(right, text="位号大小", bg="#f3f3f3", font=FONT_UI).pack(anchor="w", padx=8, pady=(8, 0))
        tk.Entry(right, width=10).pack(anchor="w", padx=8)
        tk.Label(right, text="预览 DPI", bg="#f3f3f3", font=FONT_UI).pack(anchor="w", padx=8, pady=(8, 0))
        tk.Entry(right, width=10).pack(anchor="w", padx=8)

        bot = tk.Frame(self.win)
        bot.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(bot, text="文件名(N):", font=FONT_UI).pack(side=tk.LEFT)
        self.name_var = tk.StringVar()
        tk.Entry(bot, textvariable=self.name_var, width=28).pack(side=tk.LEFT, padx=4)
        tk.Label(bot, text="RS274X 或 DXF 文件 (*.*)", font=FONT_UI).pack(side=tk.LEFT, padx=8)
        _btn(bot, "打开(O)", self._ok, width=10).pack(side=tk.RIGHT, padx=4)
        _btn(bot, "取消", self.win.destroy, width=8).pack(side=tk.RIGHT)

        self.win.update_idletasks()
        self._refresh()
        self.win.wait_window()

    def _shortcut_paths(self) -> list[tuple[str, Path]]:
        home = Path.home()
        seen: set[str] = set()
        out: list[tuple[str, Path]] = []
        root = Path(getattr(self.app, "samples_root", Path.cwd()))
        candidates = [
            ("工作目录", root),
            ("桌面", home / "Desktop"),
            ("桌面", home / "桌面"),
            ("下载", home / "Downloads"),
            ("下载", home / "下载"),
            ("此电脑", home),
        ]
        for label, path in candidates:
            try:
                ok = path.is_dir()
            except OSError:
                ok = False
            if not ok:
                continue
            try:
                key = str(path.resolve())
            except OSError:
                key = str(path)
            if key in seen:
                continue
            seen.add(key)
            out.append((label, path))
        return out or [("工作目录", Path.cwd())]

    def _on_nav(self, _evt=None) -> None:
        sel = self.nav.curselection()
        if not sel:
            return
        i = int(sel[0])
        if not (0 <= i < len(self._nav_paths)):
            return
        path = self._nav_paths[i]
        if path.is_dir():
            self.folder = path
            self.path_var.set(str(self.folder))
            self._refresh()

    def _on_pick(self, _evt=None) -> None:
        if getattr(self, "name_var", None) is None:
            return
        sel = list(self.listbox.curselection())
        if not sel:
            return
        name = str(self.listbox.get(sel[0]))
        meta = getattr(self, "meta_lbl", None)
        if name == ".." or name.startswith("[DIR] "):
            self.name_var.set("")
            if meta is not None:
                self.meta_lbl.config(text="文件夹")
            return
        self.name_var.set(name)
        path = Path(self.folder) / name
        try:
            st = path.stat()
            mtime = time.strftime("%Y/%m/%d %H:%M", time.localtime(st.st_mtime))
            size = int(st.st_size)
            sz = f"{size / 1024:.0f} KB" if size >= 1024 else f"{size} B"
            kind = "DXF 文件" if path.suffix.lower() in {".dxf", ".dwg"} else "Gerber 文件"
            if meta is not None:
                self.meta_lbl.config(text=f"{kind}    {mtime}    {sz}")
        except OSError:
            pass

    def _browse(self) -> None:
        d = filedialog.askdirectory(
            initialdir=str(self.folder),
            parent=self.win,
            title="查找范围",
        )
        if d:
            self.folder = Path(d)
            self.path_var.set(str(self.folder))
            self._refresh()

    def _go_typed_path(self) -> None:
        raw = (self.path_var.get() or "").strip()
        if not raw:
            return
        folder = Path(raw)
        if folder.is_file():
            folder = folder.parent
        if folder.is_dir():
            self.folder = folder
            self.path_var.set(str(folder))
            self._refresh()

    def _refresh(self) -> None:
        self.path_var.set(str(self.folder))
        self.listbox.delete(0, tk.END)
        dirs, files = list_import_entries(self.folder)
        items = [".."]
        items.extend("[DIR] " + d for d in dirs)
        items.extend(files)
        for i in range(0, len(items), 256):
            self.listbox.insert(tk.END, *items[i : i + 256])

    def _ok(self) -> None:
        sel = list(self.listbox.curselection())
        folder = Path(self.folder)
        if sel:
            name = self.listbox.get(sel[0])
            if name == "..":
                self.folder = folder.parent
                self.path_var.set(str(self.folder))
                self._refresh()
                return
            if name.startswith("[DIR] "):
                self.folder = folder / name[6:]
                self.path_var.set(str(self.folder))
                self._refresh()
                return
            files = [
                str(folder / self.listbox.get(i))
                for i in sel
                if not str(self.listbox.get(i)).startswith("[DIR]")
            ]
            if files:
                # 选中一个 Gerber 时加载同工程其它层；合并单文件只开它自己
                self.choice = collect_job_gerbers(files[0]) if len(files) == 1 else files
                self.win.destroy()
                return
        files = collect_gerbers(folder)
        if files:
            self.choice = files
            self.win.destroy()


class ExportDialog:
    """导出：选择坐标所属面别。"""

    def __init__(self, app: "CadApp"):
        self.app = app
        self.side: str | None = None
        self.win = tk.Toplevel(app.root)
        self.win.title("导出")
        self.win.geometry("360x160")
        self.win.resizable(False, False)
        self.win.transient(app.root)
        self.win.grab_set()
        tk.Label(
            self.win,
            text="请选择坐标所属面别（顶层 T / 底层 B）",
            font=ui_font(12),
            pady=16,
        ).pack()
        self.var = tk.StringVar(value="T")
        tk.OptionMenu(self.win, self.var, "T", "B").pack()
        bar = tk.Frame(self.win)
        bar.pack(pady=16)
        _btn(bar, "确定", self._ok, width=10).pack(side=tk.LEFT, padx=12)
        _btn(bar, "取消", self.win.destroy, width=10).pack(side=tk.LEFT, padx=12)
        self.win.wait_window()

    def _ok(self) -> None:
        self.side = self.var.get().strip().upper() or "T"
        self.win.destroy()


def ocr_index_caption(total: int, idx: int) -> str:
    """Video 11/21 corner index: total:current, last item is n:n."""
    n = max(0, int(total))
    if n <= 0:
        return "0:0"
    cur = max(0, min(n - 1, int(idx))) + 1
    return f"{n}:{cur}"


def ocr_split_char_boxes(x0, y0, x1, y1, text: str) -> list:
    """Split a silk label box into one rectangle per glyph for Delete."""
    t = str(text or "")
    if not t:
        return []
    n = len(t)
    fx0, fy0, fx1, fy1 = float(x0), float(y0), float(x1), float(y1)
    wide = abs(fx1 - fx0) >= abs(fy1 - fy0)
    out = []
    for i, ch in enumerate(t):
        if wide:
            a = fx0 + (fx1 - fx0) * i / n
            b = fx0 + (fx1 - fx0) * (i + 1) / n
            out.append((a, fy0, b, fy1, ch, i))
        else:
            a = fy0 + (fy1 - fy0) * i / n
            b = fy0 + (fy1 - fy0) * (i + 1) / n
            out.append((fx0, a, fx1, b, ch, i))
    return out


class OcrCorrectionWindow:
    """位号OCR实时校正\uff1a左放大、右列表、F1/F2。"""

    def __init__(self, app: "CadApp"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("位号OCR实时校正")
        self.win.geometry("920x560")
        self.win.configure(bg="#f0f0f0")
        self.win.transient(app.root)
        self.win.protocol("WM_DELETE_WINDOW", self._on_close)
        self.win.bind("<Destroy>", self._on_win_destroy, add="+")
        self.idx = 0
        self.order: list[int] = []
        self.photo = None
        self._silk_hits: list = []
        self._char_hits: list = []
        self._silk_sel = None
        self._char_sel = None
        self._silk_picked = False
        self._scale_lock = True
        self.zoom_k = max(0.4, min(6.0, float(getattr(app, "_ocr_zoom", 1.0) or 1.0)))

        body = tk.Frame(self.win, bg="#f0f0f0")
        body.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        right = tk.Frame(body, bg="#f0f0f0", width=196)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)
        self.listbox = tk.Listbox(right, font=("Consolas", 10), width=14, bg="white", highlightthickness=0)
        self.listbox.pack(fill=tk.BOTH, expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        bar = tk.Frame(right, bg="#f0f0f0")
        bar.pack(fill=tk.X, pady=(4, 0))
        tk.Label(bar, text="位号:", bg="#f0f0f0", font=FONT_UI).pack(side=tk.LEFT)
        self.var = tk.StringVar()
        self.entry = tk.Entry(bar, textvariable=self.var, width=8, font=("Consolas", 11))
        self.entry.pack(side=tk.LEFT, padx=2)
        self.entry.bind("<Return>", lambda e: self._commit())
        self.auto = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar,
            text="自动标注",
            variable=self.auto,
            bg="#f0f0f0",
            font=FONT_UI,
            command=self._on_auto,
        ).pack(side=tk.LEFT, padx=2)
        self.idx_lbl = tk.Label(right, text="0:0", bg="#f0f0f0", font=FONT_MONO)

        nav = tk.Frame(right, bg="#f0f0f0")
        nav.pack(fill=tk.X, pady=(2, 4))
        _btn(nav, "上一个（F1）", self.prev, width=10).pack(side=tk.LEFT, padx=1)
        _btn(nav, "下一个（F2）", self.next, width=10).pack(side=tk.LEFT, padx=1)

        self.size_scale = tk.Scale(
            right,
            from_=4,
            to=40,
            orient=tk.HORIZONTAL,
            length=140,
            showvalue=False,
            resolution=1,
            bg="#f0f0f0",
            highlightthickness=0,
            command=self._on_ocr_scale,
        )
        self.size_scale.set(int(round(self.zoom_k * 10)))
        self._scale_lock = False
        _tk_set = self.size_scale.set

        def _set_zoom(val, _set=_tk_set):
            _set(val)
            self._on_ocr_scale()

        self.size_scale.set = _set_zoom  # unpacked Scale.set skips command

        self.view = tk.Canvas(body, bg="black", width=640, height=420, highlightthickness=1, cursor="none")
        self.view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.win.bind("<F1>", lambda e: self.prev())
        self.win.bind("<F2>", lambda e: self.next())
        self.win.bind("<Prior>", lambda e: self.prev())
        self.win.bind("<Next>", lambda e: self.next())
        self.win.bind("<Left>", lambda e: self.prev() or "break")
        self.win.bind("<Right>", lambda e: self.next() or "break")
        self.win.bind("<Up>", lambda e: self.prev() or "break")
        self.win.bind("<Down>", lambda e: self.next() or "break")
        self.win.bind("<Delete>", self._on_ocr_delete)
        self.view.bind("<MouseWheel>", self._on_ocr_wheel)
        self.view.bind("<Button-4>", self._on_ocr_wheel)
        self.view.bind("<Button-5>", self._on_ocr_wheel)
        self.view.bind("<Button-1>", self._on_ocr_click)
        self.reload()

    def _on_close(self) -> None:
        try:
            self.win.destroy()
        except tk.TclError:
            pass

    def _on_win_destroy(self, evt) -> None:
        if getattr(evt, "widget", None) is not self.win:
            return
        try:
            if getattr(self.app, "ocr_dlg", None) is self:
                self.app.ocr_dlg = None
        except Exception:
            pass

    def index_caption(self) -> str:
        return ocr_index_caption(len(self.order), self.idx)

    def _on_ocr_scale(self, _val=None) -> None:
        if getattr(self, "_scale_lock", False):
            return
        try:
            raw = float(self.size_scale.get())
        except (tk.TclError, ValueError, AttributeError):
            return
        self.zoom_k = max(0.4, min(6.0, raw / 10.0))
        self.app._ocr_zoom = self.zoom_k
        if self.order:
            self.show(self.idx)

    def _sync_scale(self) -> None:
        self._scale_lock = True
        try:
            self.size_scale.set(int(round(max(0.4, min(6.0, float(self.zoom_k))) * 10)))
        except tk.TclError:
            pass
        finally:
            self._scale_lock = False

    def _on_ocr_wheel(self, evt) -> None:
        from .view_input import event_wheel_parts, wheel_zoom_factor

        delta, num = event_wheel_parts(evt)
        factor = wheel_zoom_factor(delta, num)
        if abs(factor - 1.0) < 1e-12:
            return "break"
        self.zoom_k = max(0.4, min(6.0, float(getattr(self, "zoom_k", 1.0) or 1.0) * factor))
        self.app._ocr_zoom = self.zoom_k
        self._sync_scale()
        self.show(self.idx)
        return "break"

    def _on_auto(self) -> None:
        self.app.auto_label = bool(self.auto.get())
        self.app._redraw_labels()
        if self.order:
            self._silk_sel = None
            self._char_sel = None
            self._silk_picked = False
            self.show(self.idx)

    def _nav_order(self) -> list[int]:
        rows = self.app.placements()
        return sorted(range(len(rows)), key=lambda i: _refdes_sort_key(rows[i].refdes, i))

    def reload(self) -> None:
        self.order = self._nav_order()
        self.listbox.delete(0, tk.END)
        rows = self.app.placements()
        for i in self.order:
            self.listbox.insert(tk.END, rows[i].refdes or "?")
        if self.order:
            self.show(min(self.idx, len(self.order) - 1))
        else:
            try:
                self.idx_lbl.config(text="0:0")
            except tk.TclError:
                pass

    def show_placement(self, pi: int) -> None:
        if not self.order:
            self.order = self._nav_order()
        try:
            self.show(self.order.index(pi))
        except ValueError:
            self.show(0)

    def show(self, i: int) -> None:
        rows = self.app.placements()
        if not rows or not self.order:
            return
        self.idx = max(0, min(i, len(self.order) - 1))
        item = rows[self.order[self.idx]]
        self.var.set(item.refdes)
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(self.idx)
        self.listbox.see(self.idx)
        self._draw_zoom(item)
        try:
            self.idx_lbl.config(text=self.index_caption())
        except tk.TclError:
            pass
        self.app.highlight(item.x, item.y, index=self.order[self.idx], pan=False)

    def _draw_zoom(self, item) -> None:
        img = self.app.board_image
        origin, ppm = self.app.origin, self.app.ppm
        self._silk_hits = []
        self._char_hits = []
        if img is None:
            return
        h = img.height
        cx, cy = mm_to_px(item.x, item.y, origin, ppm, h)
        r = max(40, int(8.0 * ppm / max(float(getattr(self, "zoom_k", 1.0) or 1.0), 0.4)))
        x0, y0 = int(cx - r), int(cy - r)
        x1, y1 = int(cx + r), int(cy + r)
        crop = img.crop((x0, y0, x1, y1)).resize((640, 420), Image.NEAREST)
        self.photo = ImageTk.PhotoImage(crop, master=self.win)
        self.view.delete("all")
        self.view.create_image(0, 0, anchor="nw", image=self.photo)
        cw, crop_h = max(x1 - x0, 1), max(y1 - y0, 1)

        def to_view(px: float, py: float) -> tuple[float, float]:
            return (px - x0) * 640.0 / cw, (py - y0) * 420.0 / crop_h

        def view_union(pitem):
            ux0, uy0, ux1, uy1 = _pad_union_mm(pitem)
            p0 = mm_to_px(ux0, uy1, origin, ppm, h)
            p1 = mm_to_px(ux1, uy0, origin, ppm, h)
            vx0, vy0 = to_view(min(p0[0], p1[0]), min(p0[1], p1[1]))
            vx1, vy1 = to_view(max(p0[0], p1[0]), max(p0[1], p1[1]))
            return vx0, vy0, vx1, vy1

        def view_poly(pts_mm):
            coords = []
            for x, y in pts_mm:
                px, py = mm_to_px(x, y, origin, ppm, h)
                coords.extend(to_view(px, py))
            return coords

        def paint_outline(pitem, color: str, width: int) -> None:
            pads = list(getattr(pitem, "pads", None) or ())
            drew = False
            lookup = getattr(self.app, "_shape_near", None)
            for px, py, w, hh in pads:
                pts = lookup(px, py, max(w, hh, 0.8) * 0.9 + 0.45) if lookup else None
                if pts and len(pts) >= 3:
                    self.view.create_polygon(
                        view_poly(pts), outline=color, fill="", width=width
                    )
                    drew = True
            if not drew:
                self.view.create_rectangle(*view_union(pitem), outline=color, width=width)

        rows = self.app.placements()
        cur_pi = self.order[self.idx] if self.order else None
        for pi, other in enumerate(rows):
            ox, oy = mm_to_px(other.x, other.y, origin, ppm, h)
            if ox < x0 - 8 or oy < y0 - 8 or ox > x1 + 8 or oy > y1 + 8:
                continue
            box = view_union(other)
            text = (other.ocr_text or other.refdes or "").strip()
            self._silk_hits.append((box[0], box[1], box[2], box[3], text, pi))
            if text:
                tid = self.view.create_text(
                    (box[0] + box[2]) / 2,
                    box[1] - 6,
                    text=text,
                    fill="#ffff66",
                    anchor="s",
                    font=FONT_MONO,
                )
                tb = self.view.bbox(tid)
                if tb:
                    for cx0, cy0, cx1, cy1, glyph, ci in ocr_split_char_boxes(
                        tb[0], tb[1], tb[2], tb[3], text
                    ):
                        self._char_hits.append((cx0, cy0, cx1, cy1, glyph, pi, ci, text))
                # 示范校正窗丝印已在光栅里，叠加文字只留给点选/删字，画完即藏。
                try:
                    self.view.itemconfig(tid, state="hidden")
                except tk.TclError:
                    pass

        # auto-label: select nearest other silk
        if bool(self.auto.get()) and self._silk_sel is None:
            others = [h for h in self._silk_hits if h[5] != cur_pi]
            if others:
                def dist(hit):
                    mx = (hit[0] + hit[2]) / 2
                    my = (hit[1] + hit[3]) / 2
                    return (mx - 320) ** 2 + (my - 210) ** 2
                best = min(others, key=dist)
                self._silk_sel = (best[4], best[5])

        char_sel = getattr(self, "_char_sel", None)
        sel = self._silk_sel
        if char_sel is not None:
            for hx0, hy0, hx1, hy1, glyph, pi, ci, _full in self._char_hits:
                if pi == char_sel[0] and ci == char_sel[1]:
                    self.view.create_rectangle(hx0, hy0, hx1, hy1, outline="#ffe14a", width=2)
        elif sel is not None and getattr(self, "_silk_picked", False):
            for hx0, hy0, hx1, hy1, text, pi in self._silk_hits:
                if (text, pi) == sel or pi == sel[1]:
                    self.view.create_rectangle(hx0, hy0, hx1, hy1, outline="#ffe14a", width=2)

        paint_outline(item, "#ff4040", 1)
        vx0, vy0, vx1, vy1 = view_union(item)
        cxv, cyv = (vx0 + vx1) / 2.0, (vy0 + vy1) / 2.0
        p0 = mm_to_px(item.x, item.y, origin, ppm, h)
        p1 = mm_to_px(item.x + SEL_CROSS_MM, item.y, origin, ppm, h)
        q0 = to_view(*p0)
        q1 = to_view(*p1)
        arm = max(10.0, abs(q1[0] - q0[0]))
        self.view.create_line(cxv - arm, cyv, cxv + arm, cyv, fill="#ffffff", width=1)
        self.view.create_line(cxv, cyv - arm, cxv, cyv + arm, fill="#ffffff", width=1)
        self.view.create_text(
            628,
            408,
            text=self.index_caption(),
            fill="white",
            anchor="se",
            font=FONT_MONO,
        )

    def _hit_at(self, x: float, y: float):
        best = None
        best_d = 1e9
        for hx0, hy0, hx1, hy1, text, pi in self._silk_hits:
            if hx0 - 8 <= x <= hx1 + 8 and hy0 - 10 <= y <= hy1 + 8:
                mx = (hx0 + hx1) / 2
                my = (hy0 + hy1) / 2
                d = (mx - x) ** 2 + (my - y) ** 2
                if d < best_d:
                    best_d = d
                    best = (hx0, hy0, hx1, hy1, text, pi)
        return best

    def pick_silk_at(self, x: float, y: float) -> bool:
        hit = self._hit_at(x, y)
        if hit is None:
            return False
        self._apply_silk_hit(hit)
        return True

    def _apply_silk_hit(self, hit) -> None:
        _x0, _y0, _x1, _y1, text, pi = hit
        self._silk_sel = (text, pi)
        self._silk_picked = True
        cur = self.order[self.idx] if self.order else None
        if pi == cur:
            self.entry.focus_set()
            try:
                self.entry.select_range(0, tk.END)
            except tk.TclError:
                pass
            self.show(self.idx)
            return
        if text:
            self.var.set(text)
            self._commit()
        self.show(self.idx)

    def _char_at(self, x: float, y: float):
        best = None
        best_a = 1e18
        xx, yy = float(x), float(y)
        for hit in self._char_hits:
            hx0, hy0, hx1, hy1 = hit[0], hit[1], hit[2], hit[3]
            if hx0 - 2 <= xx <= hx1 + 2 and hy0 - 2 <= yy <= hy1 + 2:
                area = max(1.0, (hx1 - hx0) * (hy1 - hy0))
                if area < best_a:
                    best_a = area
                    best = hit
        return best

    def pick_char_at(self, x: float, y: float) -> bool:
        hit = self._char_at(x, y)
        if hit is None:
            return False
        _x0, _y0, _x1, _y1, ch, pi, ci, full = hit
        cur = self.order[self.idx] if self.order else None
        if pi != cur:
            return False
        self._char_sel = (pi, ci, ch)
        self._silk_sel = (full, pi)
        self.show(self.idx)
        return True

    def _on_ocr_click(self, evt) -> None:
        if self.pick_char_at(float(evt.x), float(evt.y)):
            return
        self._char_sel = None
        self.pick_silk_at(float(evt.x), float(evt.y))

    def _delete_selected_char(self) -> bool:
        sel = getattr(self, "_char_sel", None)
        if not sel:
            return False
        pi, ci, ch = sel[0], sel[1], sel[2]
        cur = self.var.get()
        if 0 <= ci < len(cur) and cur[ci] == ch:
            nxt = cur[:ci] + cur[ci + 1 :]
        elif ch and ch in cur:
            nxt = cur.replace(ch, "", 1)
        else:
            return False
        self.var.set(nxt)
        self._commit()
        ns = self.var.get()
        if 0 <= ci < len(ns):
            self._char_sel = (pi, ci, ns[ci])
        else:
            self._char_sel = None
        if self.order:
            self.show(self.idx)
        return True

    def _on_ocr_delete(self, evt=None):
        try:
            focus = self.win.focus_get()
        except tk.TclError:
            focus = None
        if focus is self.entry:
            try:
                if self.entry.selection_present():
                    self.entry.delete(tk.SEL_FIRST, tk.SEL_LAST)
                    self.var.set(self.entry.get())
                    self._char_sel = None
                    self._commit()
                    return "break"
            except tk.TclError:
                pass
        if self._delete_selected_char():
            return "break"
        sel = self._silk_sel
        if sel is not None and sel[0]:
            cur = self.var.get()
            needle = sel[0]
            if needle and needle in cur:
                self.var.set(cur.replace(needle, "", 1))
            else:
                self.var.set("")
            self._silk_sel = None
            self._char_sel = None
            self._commit()
            if self.order:
                self.show(self.idx)
            return "break"
        return None

    def _on_select(self, _evt=None) -> None:
        sel = self.listbox.curselection()
        if sel:
            self._silk_sel = None
            self._char_sel = None
            self._silk_picked = False
            self.show(int(sel[0]))

    def _commit(self) -> None:
        rows = self.app.placements()
        if not rows or not self.order:
            return
        pi = self.order[self.idx]
        rows[pi].refdes = self.var.get().strip().upper()
        rows[pi].match = "手工校正"
        self.listbox.delete(self.idx)
        self.listbox.insert(self.idx, rows[pi].refdes)
        self.app.refresh_status()
        self.app._redraw_labels()

    def prev(self) -> None:
        self._commit()
        self._silk_sel = None
        self._char_sel = None
        self._silk_picked = False
        self.show(self.idx - 1)

    def next(self) -> None:
        self._commit()
        self._silk_sel = None
        self._char_sel = None
        self._silk_picked = False
        self.show(self.idx + 1)


class CadApp(ViewerToolsMixin):
    def __init__(self, samples_root: Path, master=None):
        self.samples_root = Path(samples_root)
        self._home = master
        self.result: PipelineResult | None = None
        self.board_image: Image.Image | None = None
        self.silk_mask = None
        self.paste_mask = None
        self.origin = (0.0, 0.0, 0.0, 0.0)
        self.ppm = 1.0
        self.tk_board = None
        self._photo_cache: dict = {}
        self._label_pool: list = []
        self._board_item = None
        self._frame_item = None
        self._viewport_xy = (0.0, 0.0)
        self._hires_job = None
        self._canvas_wh = (0, 0)
        self._pad_shapes: list = []
        self._pad_grid: dict = {}
        self._layer_prims: list = []
        self._gfx_sel: list[int] = []
        self._prims_layer_key = None
        self._id_h = None
        self._id_v = None
        self._id_dot = None
        self._hair_h = None
        self._hair_v = None
        self._hair_dot = None
        self._hair_placed = None
        self.view_zoom = 1.0
        self.pan = [80, 90]
        self.cross = (200, 200)
        self.hl = None
        self._sel_i = None
        self._boxed: list[int] = []
        self._marquee = None
        self._marquee_drag = False
        self._invert_photos: list = []
        self._marquee_invert_photo = None
        self._select_mm = None
        self.view_layers = []
        self._layer_sel = 0
        self.layer_panel = None
        self.negative = False
        self.show_markers = False
        self.ocr_dlg: OcrCorrectionWindow | None = None
        self.files: list[str] = []
        self._result_key: tuple[str, ...] = ()
        self.layer_name = "(未打开)"
        self.pad_rgb = PAD_COLOR
        self.silk_rgb = SILK_COLOR
        self.marker_color = COORD_MARKER_HEX
        self.auto_label = True
        self._busy = False
        self._job_id = 0
        self._jobs: queue.Queue = queue.Queue()
        self._zoom_job = None
        self._hud_move_job = None
        self._pending_hud_xy = None
        self._live_blit_ts = 0.0
        self._wheel_ts = 0.0
        self._wheel_kind = ""
        self._wheel_factor = 1.0
        self._board_neg = None
        self._drag = None
        self._init_demo_state()
        self._parsed_layers = {}
        self._dxf_parsed = {}
        self._load_hud = None
        self._load_busy = False
        self._load_gen = 0
        self._load_q: queue.Queue = queue.Queue()
        self._cross_on_top = False
        self._force_async_load = False

        self.root = tk.Toplevel(master) if master is not None else tk.Tk()
        self.root.bind("<Destroy>", self._on_root_destroy, add="+")
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")
        self.root.minsize(960, 600)
        self.root.configure(bg="#000000")

        self._toolbar_host = tk.Frame(self.root, bg="#1c1c1c")
        self._toolbar_host.pack(side=tk.TOP, fill=tk.X)
        self._status_host = tk.Frame(self.root, bg="#111111")
        self._status_host.pack(side=tk.BOTTOM, fill=tk.X)
        self._body = tk.Frame(self.root, bg="#000000")
        self._body.pack(fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(self._body, bg="#000000", highlightthickness=0, cursor="none")
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.canvas.bind("<Motion>", self._on_move)
        self.canvas.bind("<ButtonPress-1>", self._pointer_press)
        self.canvas.bind("<B1-Motion>", self._pointer_move)
        self.canvas.bind("<ButtonRelease-1>", self._pointer_release)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.configure(takefocus=1)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", self._on_wheel)
        self.canvas.bind("<Button-5>", self._on_wheel)
        self.canvas.bind("<Configure>", self._on_configure)
        self.canvas.bind("<Enter>", self._focus_canvas, add="+")
        # Windows sends MouseWheel to the focused widget, not the canvas under
        # the pointer. bind_all catches HUD / array entries and the case where
        # the canvas widget bind did not run. Widget bind returns "break" so a
        # live canvas handler still does not double with bind_all.
        self.root.bind_all("<MouseWheel>", self._on_global_wheel)
        self.root.bind_all("<Button-4>", self._on_global_wheel)
        self.root.bind_all("<Button-5>", self._on_global_wheel)
        self.root.bind("<Map>", self._focus_canvas, add="+")
        from .dnd import bind_file_drop
        bind_file_drop(self.root, self._on_os_drop)
        bind_file_drop(self.canvas, self._on_os_drop)
        self.root.bind("<F1>", lambda e: self._ocr_step(-1))
        self.root.bind("<F2>", lambda e: self._ocr_step(1))
        self.root.bind("<Control-o>", lambda e: self.open_import())
        self.root.bind("<Control-e>", lambda e: self.export_dialog())
        self.root.bind("<Left>", lambda e: self._on_arrow(40, 0, -1, 0))
        self.root.bind("<Right>", lambda e: self._on_arrow(-40, 0, 1, 0))
        self.root.bind("<Up>", lambda e: self._on_arrow(0, 40, 0, 1))
        self.root.bind("<Down>", lambda e: self._on_arrow(0, -40, 0, -1))
        self.root.bind("m", lambda e: self.cycle_move_step(e))
        self.root.bind("M", lambda e: self.cycle_move_step(e))
        self.root.bind("<plus>", lambda e: self._zoom_at_center(1.12))
        self.root.bind("<minus>", lambda e: self._zoom_at_center(1 / 1.12))
        self.root.bind("<equal>", lambda e: self._zoom_at_center(1.12))
        self.root.bind("<Escape>", lambda e: self._clear_boxed())
        self.root.bind("<bracketleft>", lambda e: self._nudge_angle(-0.5))
        self.root.bind("<bracketright>", lambda e: self._nudge_angle(0.5))

        self._build_hud()
        self._build_array_panel()
        self._build_demo_toolbar()
        self._build_move_entry_bar()
        self._bind_demo_keys()
        self.layer_panel = LayerPanel(self, parent=self._body)
        self._alive = True
        self._drain_job = self.root.after(40, self._drain)
        self._try_autoload()
        self._focus_canvas()

    def _build_hud(self) -> None:
        self.hud = tk.Frame(self.canvas, bg=HUD_BG)
        self.hud.place(x=6, y=4)

        cluster = tk.Frame(self.hud, bg=HUD_BG)
        cluster.pack(side=tk.LEFT, anchor="n")

        row0 = tk.Frame(cluster, bg=HUD_BG)
        row0.pack(anchor="w")
        self.coord_lbl = tk.Label(
            row0, text="(0.00, 0.00)", fg=YELLOW, bg=HUD_BG, font=FONT_MONO
        )
        self.coord_lbl.pack(side=tk.LEFT)
        self.zoom_lbl = tk.Label(row0, text="160:1", fg=YELLOW, bg=HUD_BG, font=FONT_MONO)
        self.zoom_lbl.pack(side=tk.LEFT, padx=8)
        self.count_lbl = tk.Label(
            row0, text=" 0 ", fg="#111", bg=YELLOW, font=FONT_MONO, width=4
        )
        self.count_lbl.pack(side=tk.LEFT, padx=4)
        self.zero_lbl = tk.Label(
            row0,
            text=" 0 ",
            fg="#eee",
            bg="#111",
            font=FONT_MONO,
            width=4,
            highlightbackground="#fff",
            highlightthickness=1,
        )
        self.zero_lbl.pack(side=tk.LEFT, padx=2)

        row1 = tk.Frame(cluster, bg=HUD_BG)
        row1.pack(anchor="w", pady=(4, 0))
        self.file_btn = _btn(row1, "文件", self._menu_file)
        self.file_btn.pack(side=tk.LEFT, padx=2)
        self.pos_btn = _btn(row1, "正片", lambda: self._set_polarity(False))
        self.pos_btn.pack(side=tk.LEFT, padx=2)
        self.neg_btn = _btn(row1, "负片", lambda: self._set_polarity(True))
        self.neg_btn.pack(side=tk.LEFT, padx=2)
        self.mode_btn = _btn(row1, "模式", self._menu_mode)
        self.mode_btn.pack(side=tk.LEFT, padx=2)
        self._sync_polarity_ui()

        row2 = tk.Frame(cluster, bg=HUD_BG)
        row2.pack(anchor="w", pady=(4, 0))
        self.layer_btn = _btn(row2, "坐标层", self._toggle_markers, bg=YELLOW, fg="#111")
        self.layer_btn.pack(side=tk.LEFT, padx=2)
        self._swatches = []
        for role, color in (
            ("pad", "#d22078"),
            ("marker", COORD_MARKER_HEX),
            ("silk", "#40c0e8"),
            ("accent", "#40c0e8"),
        ):
            sw = tk.Label(row2, text="  ", bg=color, width=2, relief=tk.RAISED, bd=1, cursor="hand2")
            sw.pack(side=tk.LEFT, padx=2)
            sw.bind("<Button-1>", lambda e, r=role: self._pick_color(r))
            self._swatches.append((role, sw))

        row3 = tk.Frame(cluster, bg=HUD_BG)
        row3.pack(anchor="w", pady=(4, 0))
        self.layer_lbl = tk.Label(
            row3, text=self.layer_name, fg="#f4f4f4", bg="#111111", font=FONT_UI, padx=6
        )
        self.layer_lbl.pack(side=tk.LEFT)

        self.side = getattr(self, "_toolbar_host", self.root)

    def _build_move_entry_bar(self) -> None:
        """GerView: 命令在顶栏，底栏只留坐标，避免叠在相对坐标上。"""
        host = getattr(self, "_toolbar_host", None) or self.root
        tools = tk.Frame(host, bg="#1c1c1c")
        tools.pack(side=tk.TOP, fill=tk.X, padx=4, pady=2)
        row4 = tk.Frame(tools, bg="#1c1c1c")
        row4.pack(side=tk.LEFT)
        tk.Label(row4, text="移动量", fg=YELLOW, bg="#1c1c1c", font=FONT_MONO).pack(side=tk.LEFT)
        for step in MOVE_STEPS:
            _btn(row4, f"{step:.3f}", lambda s=step: self.set_move_step(s), width=6).pack(
                side=tk.LEFT, padx=1
            )
        _btn(row4, "90度R", lambda: self._nudge_angle(90), width=6).pack(side=tk.LEFT, padx=2)
        self._move_lbl = tk.Label(
            row4, text="移动量 0.010 mm", fg="#7dff7d", bg="#1c1c1c", font=FONT_MONO
        )
        self._move_lbl.pack(side=tk.LEFT, padx=6)
        _btn(row4, "跟随鼠标旋转", self.toggle_follow_rotate, width=12).pack(side=tk.LEFT, padx=2)

        row5 = tk.Frame(tools, bg="#1c1c1c")
        row5.pack(side=tk.LEFT, padx=(12, 0))
        tk.Label(row5, text="进板方式", fg=YELLOW, bg="#1c1c1c", font=FONT_MONO).pack(side=tk.LEFT)
        self._board_entry_btns = {}
        for deg in (0, 90, 180, 270):
            btn = _btn(row5, f"{deg}" + chr(176), lambda d=deg: self.set_board_entry(d), width=5)
            btn.pack(side=tk.LEFT, padx=1)
            self._board_entry_btns[deg] = btn
        self._board_entry_lbl = tk.Label(
            row5, text="进板 0" + chr(176), fg="#7dff7d", bg="#1c1c1c", font=FONT_MONO
        )
        self._board_entry_lbl.pack(side=tk.LEFT, padx=6)
        self._sync_board_entry_lbl()

    def placements(self):

        return [] if self.result is None else self.result.placements

    def _layer_caption(self) -> str:
        extra = ""
        if self.result and self.result.roles.get("silk"):
            extra = "/" + Path(self.result.roles["silk"][0]).name
        busy = "  识别中" if self._busy else ""
        n = len(self.placements())
        geom = f"  几何匹配：{n}组（含样品）" if n else ""
        seed = getattr(self, "_sel_i", None)
        if seed is None:
            boxed = getattr(self, "_boxed", None) or []
            if boxed:
                seed = boxed[0]
        if n and seed is not None and 0 <= int(seed) < n:
            geom += f"[样品{int(seed)+1}图元，容差1]"
        bom = getattr(self, "_bom_report", None)
        bom_s = ""
        if bom:
            from .yamaha import merge_done_text
            done = merge_done_text(bom).split(chr(10))[-1]
            bom_s = f"  已导入BOM：{bom['bom']}行  {done}"
        return f"{self.layer_name}{extra}{busy}{geom}{bom_s}"

    def _try_autoload(self) -> None:
        for name in ("DS2L02196A", "111"):
            p = self.samples_root / name
            if p.is_dir() and collect_gerbers(p):
                self.files = collect_gerbers(p)
                self.layer_name = name
                self._render_layers(do_ocr=False)
                self._maybe_wait_load()
                return

    def _menu_file(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, font=FONT_UI)
        menu.add_command(label="文件导入", command=self.open_import)
        menu.add_command(label="打开文件", command=self.open_import)
        menu.add_command(label="打开文件夹", command=self.open_folder)
        jobs = list_sample_jobs(self.samples_root)
        if jobs:
            sm = tk.Menu(menu, tearoff=0, font=FONT_UI)
            for name, files in jobs:
                sm.add_command(label=name, command=lambda fs=files, n=name: self._load_files(fs, n))
            menu.add_cascade(label="示例工程", menu=sm)
        menu.add_command(label="存档", command=self.save_archive)
        menu.add_command(label="读档", command=self.load_archive)
        menu.add_command(label="导入坐标核对", command=self.import_coords)
        menu.add_command(label="清空图层", command=self.clear_layers)
        menu.add_command(label="导入图纸", command=self.import_overlay)
        menu.add_command(label="导入PDF", command=self.import_overlay)
        menu.add_command(label="导入BOM", command=self.import_bom)
        menu.add_separator()
        menu.add_command(label="退出", command=self.root.destroy)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _menu_mode(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, font=FONT_UI)
        menu.add_command(label="十字光标抓坐标", command=lambda: None)
        menu.add_command(label="位号OCR实时校正", command=self.recognize)
        menu.add_command(label="正反拼板", command=self.open_front_back)
        menu.add_command(label="焊盘反识别", command=self.reverse_sot)
        menu.add_command(label="随机球栅编辑", command=self.open_bga_editor)
        menu.add_command(label="导入坐标核对", command=self.import_coords)
        menu.add_command(label="自动示教检查", command=self.teach_inspect)
        menu.add_command(label="设基准", command=self._set_origin_at_cross)
        menu.add_command(label="任意角度示教", command=self.teach_any_angle)
        menu.add_command(label="跟随鼠标旋转", command=self.toggle_follow_rotate)
        menu.add_command(label="90度R", command=lambda: self._nudge_angle(90))
        menu.add_command(label="进板方式", command=self.open_board_entry)
        menu.add_command(label="编辑元件", command=self.edit_component)
        menu.add_command(label="机器控制", command=self.open_machine_control)
        menu.add_command(label="一键反选", command=self._invert_boxed)
        menu.add_command(label="同类元件", command=self._select_same_kind)
        menu.add_command(label="重复位号标注", command=self._mark_duplicate_refdes)
        menu.add_command(label="删除空位号", command=self._delete_empty_refdes)
        menu.add_separator()
        graphic = tk.Menu(menu, tearoff=0, font=FONT_UI)
        graphic.add_command(label="光绘全选中", command=self._select_all_graphics)
        graphic.add_command(label="光绘全取消", command=self._clear_graphics)
        graphic.add_command(label="一键反选光绘", command=self._invert_graphics)
        graphic.add_command(label="元件中心对齐焊盘", command=self._align_components_to_pad_obb)
        graphic.add_command(label="提取选中焊盘中心", command=self._extract_selected_pads_to_components)
        graphic.add_command(label="提取相同尺寸焊盘", command=self._extract_same_size_pads)
        graphic.add_command(label="提取孤立焊盘", command=self._extract_isolated_pads)
        graphic.add_command(label="一键提取灯板", command=self._extract_lamp_quads)
        menu.add_cascade(label="光绘动作", menu=graphic)
        comp = tk.Menu(menu, tearoff=0, font=FONT_UI)
        comp.add_command(label="同类元件", command=self._select_same_kind)
        comp.add_command(label="一键同宽高", command=self._copy_size_from_seed)
        comp.add_command(label="元件全选中", command=self._select_all_components)
        comp.add_command(label="选中同位号", command=lambda: self._select_same_field("refdes"))
        comp.add_command(label="选中同站位", command=self._select_same_station)
        comp.add_command(label="选中同编码", command=lambda: self._select_same_field("material"))
        comp.add_command(label="选中同规格", command=lambda: self._select_same_field("part"))
        comp.add_command(label="选中同部基准", command=self._select_fiducials)
        comp.add_command(label="选中同坏板标记", command=self._select_badmarks)
        comp.add_command(label="一键反选元件", command=self._invert_boxed)
        comp.add_command(label="元件全取消", command=self._clear_components)
        menu.add_cascade(label="元件动作", menu=comp)
        menu.add_command(label="光绘框选", command=lambda: setattr(self, "_sel_kind", "graphic"))
        menu.add_command(label="元件框选", command=lambda: setattr(self, "_sel_kind", "component"))
        menu.add_command(label="Ctrl框选元件", command=lambda: setattr(self, "_sel_kind", "component"))
        menu.add_command(label="Alt框选光绘", command=lambda: setattr(self, "_sel_kind", "graphic"))
        menu.add_command(label="状态栏显示绝对坐标", command=lambda: self.set_coord_mode("abs"))
        menu.add_command(label="状态栏显示相对坐标", command=lambda: self.set_coord_mode("rel"))
        menu.add_command(label="导入PDF", command=self.import_overlay)
        menu.add_command(label="查找元件", command=self.find_component)
        menu.add_command(label="跳到序号", command=self.goto_index)
        menu.add_command(label="锁定十字", command=self.toggle_cross_lock)
        menu.add_command(label="跳到中心", command=self.jump_to_center)
        menu.add_command(label="F9两点对齐", command=self._restart_overlay_align)
        menu.add_command(label="从拼块填入", command=self.fill_array_from_tiles)
        menu.add_command(label="到剪贴板", command=self.copy_coords_clip)
        menu.add_command(label="导出", command=self.export_dialog)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def open_import(self) -> None:
        dlg = ImportDialog(self)
        if dlg.choice:
            first = Path(dlg.choice[0])
            name = first.stem if len(dlg.choice) == 1 else first.parent.name
            self._load_files(dlg.choice, name)

    def open_folder(self) -> None:
        d = filedialog.askdirectory(
            initialdir=str(self.samples_root), title="文件导入", parent=self.root
        )
        if d:
            self._load_dir(Path(d))

    def _load_dir(self, folder: Path) -> None:
        self._load_files(collect_gerbers(folder) + collect_drawings(folder), folder.name)

    def _on_os_drop(self, paths) -> None:
        files: list[str] = []
        folder_name = None
        table_suf = {".csv", ".xlsx", ".xls"}
        for raw in paths or []:
            path = Path(str(raw).strip().strip("{}"))
            if path.is_dir():
                files.extend(str(p) for p in collect_gerbers(path) + collect_drawings(path))
                folder_name = path.name
                continue
            if not path.is_file():
                continue
            if path.suffix.lower() in table_suf:
                continue
            files.append(str(path))
            folder_name = path.parent.name
        self._load_files(files, folder_name)
        if files:
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("已拖入 {0} 个文件".format(len(files)))

    def _load_files(self, files, name: str | None = None) -> None:
        files = [str(f) for f in files]
        if not files:
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("未找到 Gerber 文件")
            return
        from .archive import is_archive, load_archive
        if len(files) == 1 and is_archive(files[0]):
            data = load_archive(files[0])
            gerbers = [f for f in data.get("files") or [] if Path(f).exists()]
            if gerbers:
                self.files = gerbers
                self.layer_name = data.get("layer_name") or Path(gerbers[0]).parent.name
                self._render_layers(do_ocr=False)
                self._maybe_wait_load()
            if self.result is not None:
                self.result.placements = data.get("placements") or []
            self.origin_mm = data.get("origin_mm") or (0.0, 0.0)
            if data.get("marks"):
                self._marks = data["marks"]
            self.show_markers = True
            self.refresh_status()
            self._redraw_labels()
            return
        self.files = files
        first = Path(files[0])
        self.layer_name = name or (first.parent.name if first.parent.name else first.stem)
        if len(files) == 1:
            self.layer_name = name or first.stem
        self._render_layers(do_ocr=False)
        self._maybe_wait_load()

    def _set_polarity(self, negative: bool) -> None:
        self.negative = negative
        self._board_neg = None
        self._sync_polarity_ui()
        if self.board_image is not None:
            self._blit_board(hires=self.view_zoom > 1.05)

    def _sync_polarity_ui(self) -> None:
        if not hasattr(self, "pos_btn"):
            return
        if self.negative:
            self.neg_btn.configure(bg="#aa2020", fg="#ffffff")
            self.pos_btn.configure(bg=BTN_BG, fg=BTN_FG)
        else:
            self.pos_btn.configure(bg="#aa2020", fg="#ffffff")
            self.neg_btn.configure(bg=BTN_BG, fg=BTN_FG)

    def _pick_color(self, role: str) -> None:
        rgb, hx = colorchooser.askcolor(title="选择颜色", parent=self.root)
        if not rgb:
            return
        color = tuple(int(c) for c in rgb[:3])
        hex_c = hx or "#%02x%02x%02x" % color
        if role == "pad":
            self.pad_rgb = color
        elif role == "silk":
            self.silk_rgb = color
        elif role == "marker":
            self.marker_color = hex_c
        for r, sw in getattr(self, "_swatches", []):
            if r == role:
                sw.configure(bg=hex_c)
        if role in ("pad", "silk"):
            self._recolor()
        else:
            self._redraw_labels()

    def _recolor(self) -> None:
        if self.view_layers:
            for layer in self.view_layers:
                if layer.kind != "gerber":
                    continue
                name = layer.name.lower()
                if any(k in name for k in ("gtl", "gbl", "tp", "paste", "钢网-.")):
                    layer.color = tuple(self.pad_rgb)
                elif any(k in name for k in ("gto", "gbo", "sy", "silk")):
                    layer.color = tuple(self.silk_rgb)
            self._apply_composed_board()
            if self.layer_panel is not None:
                self.layer_panel.rebuild()
            return
        if self.silk_mask is None or self.paste_mask is None:
            if self.result is None:
                return
            img, origin, ppm, sm, pm = _cad_image(
                self.result.silk,
                self.result.paste or self.result.pads,
                dpi=180,
                pad_color=self.pad_rgb,
                silk_color=self.silk_rgb,
            )
            self.board_image, self.origin, self.ppm = img, origin, ppm
            self.silk_mask, self.paste_mask = sm, pm
        else:
            self.board_image = _compose_rgb(
                self.silk_mask, self.paste_mask, self.pad_rgb, self.silk_rgb
            )
        self._photo_cache.clear()
        self._board_neg = None
        self._blit_board(hires=self.view_zoom > 1.05)

    def _toggle_markers(self) -> None:
        coord = next((L for L in self.view_layers if L.key == COORD_KEY), None)
        if coord is not None:
            coord.visible = not coord.visible
            self._layer_sel = 0
            self._on_view_layers_changed()
            if self.layer_panel is not None:
                self.layer_panel.rebuild()
            return
        self.show_markers = not self.show_markers
        self._redraw_labels()

    def grab_coords(self) -> None:
        self._extracted = None
        if not self.files:
            self.open_import()
            if not self.files:
                return
        if getattr(self, "_load_busy", False):
            self._wait_load()
        if self.result is None:
            self._render_layers(do_ocr=False)
            self._wait_load()
        self.show_markers = True
        coord = next((L for L in self.view_layers if L.key == COORD_KEY), None)
        if coord is not None:
            coord.visible = True
        n = len(self.placements())
        self.count_lbl.config(text=f" {n} ")
        self._flash_hud(f"已提取元件 {n}")
        self._redraw_labels()
        if self.layer_panel is not None:
            self.layer_panel.rebuild()
        self._sync_coord_btn()

    def recognize(self) -> None:
        if self._busy:
            return
        if not self.files:
            self.open_import()
            if not self.files:
                return
        self._busy = True
        self._job_id += 1
        jid = self._job_id
        files = list(self.files)
        existing = self.result if self._result_key == tuple(files) else None
        self._set_busy_ui(True)

        def work() -> None:
            try:
                result = run_pipeline(files, do_ocr=True, roi_ocr=True, existing=existing)
                self._jobs.put(("ok", result, jid))
            except Exception as exc:
                self._jobs.put(("err", exc, jid))

        threading.Thread(target=work, daemon=True, name="gerber-ocr").start()

    def toggle_ocr_correction(self, evt=None):
        dlg = getattr(self, "ocr_dlg", None)
        if dlg is not None:
            try:
                exists = bool(dlg.win.winfo_exists())
            except tk.TclError:
                exists = False
            if exists:
                dlg._on_close()
                return "break"
            self.ocr_dlg = None
        if not self.placements():
            self.recognize()
            return "break"
        self.ocr_dlg = OcrCorrectionWindow(self)
        try:
            self.ocr_dlg.win.lift()
            self.ocr_dlg.win.focus_force()
        except tk.TclError:
            pass
        return "break"

    def _ocr_step(self, delta: int) -> None:
        dlg = getattr(self, "ocr_dlg", None)
        if dlg is None:
            return
        try:
            if not dlg.win.winfo_exists():
                return
        except tk.TclError:
            return
        if delta < 0:
            dlg.prev()
        else:
            dlg.next()

    def _set_busy_ui(self, busy: bool) -> None:
        if hasattr(self, "btn_rec"):
            self.btn_rec.config(
                text="识别中" if busy else "识别",
                state=(tk.DISABLED if busy else tk.NORMAL),
            )
        if hasattr(self, "layer_lbl"):
            self.layer_lbl.config(text=self._layer_caption())

    def _drain(self) -> None:
        if not getattr(self, "_alive", True):
            return
        self._pump_load()
        try:
            while True:
                kind, payload, jid = self._jobs.get_nowait()
                if jid != self._job_id:
                    continue
                if kind == "ok":
                    self._on_ocr_done(payload)
                else:
                    self._busy = False
                    self._set_busy_ui(False)
                    flash = getattr(self, "_flash_hud", None)
                    if callable(flash):
                        flash(str(payload))
        except queue.Empty:
            pass
        if not getattr(self, "_alive", True):
            return
        try:
            if not getattr(self, "root", None) or not self.root.winfo_exists():
                return
            self._drain_job = self.root.after(40, self._drain)
        except tk.TclError:
            self._drain_job = None

    def _on_ocr_done(self, result: PipelineResult) -> None:
        self._busy = False
        self.result = result
        self._result_key = tuple(self.files)
        self.show_markers = True
        coord = next((L for L in self.view_layers if L.key == COORD_KEY), None)
        if coord is not None:
            coord.visible = True
        self.refresh_status()
        self._set_busy_ui(False)
        self._redraw_labels()
        if self.layer_panel is not None:
            self.layer_panel.rebuild()
        self._sync_coord_btn()
        if self.ocr_dlg is None or not self.ocr_dlg.win.winfo_exists():
            self.ocr_dlg = OcrCorrectionWindow(self)
        else:
            self.ocr_dlg.reload()
        self.ocr_dlg.win.lift()


    def _sync_coord_btn(self) -> None:
        if not hasattr(self, "layer_btn"):
            return
        coord = next((L for L in self.view_layers if L.key == COORD_KEY), None)
        on = bool(coord.visible) if coord is not None else self.show_markers
        if on:
            self.layer_btn.configure(bg=YELLOW, fg="#111")
        else:
            self.layer_btn.configure(bg=BTN_BG, fg=BTN_FG)

    def _apply_composed_board(self) -> None:
        if not self.view_layers:
            return
        has_mask = any(
            L.kind == "gerber" and L.mask is not None for L in self.view_layers
        )
        if has_mask:
            self.board_image = compose_view(self.view_layers, negative=False)
            union = gerber_union_mask(self.view_layers)
            self.silk_mask = union
            self.paste_mask = union
        else:
            self.board_image, self.ppm = stub_board_image(self.origin, self.ppm)
            self.silk_mask = None
            self.paste_mask = None
        coord = next((L for L in self.view_layers if L.key == COORD_KEY), None)
        if coord is not None:
            self.show_markers = coord.visible
        self._photo_cache.clear()
        self._board_neg = None
        if getattr(self, "canvas", None) is not None and self._board_item is not None:
            self._blit_board(hires=self.view_zoom > 1.05)
            self._redraw_labels()
        self._sync_coord_btn()

    def _on_view_layers_changed(self) -> None:
        self._index_layer_prims()
        self._apply_composed_board()

    def _ensure_load_hud(self) -> None:
        if getattr(self, "_load_hud", None) is not None:
            return
        self._load_hud = tk.Label(
            self.root,
            text="",
            fg="#ffe14a",
            bg="#000000",
            font=ui_font(11),
            padx=8,
            pady=3,
        )

    def _paint_load_hud(self, msg: str, *, touch_layer: bool = True) -> None:
        self._cancel_hud_hide()
        self._ensure_load_hud()
        self._load_hud.config(text=msg)
        host = getattr(self, "canvas", None)
        if host is not None:
            try:
                if host.winfo_exists():
                    self._load_hud.place(in_=host, relx=0.5, y=8, anchor="n")
                else:
                    host = None
            except tk.TclError:
                host = None
        if host is None:
            self._load_hud.place(relx=0.5, y=8, anchor="n")
        self._load_hud.lift()
        if touch_layer and hasattr(self, "layer_lbl") and self.layer_lbl is not None:
            self.layer_lbl.config(text=msg)
        if touch_layer:
            rel = getattr(self, "_rel_lbl", None)
            if rel is not None:
                try:
                    rel.config(text=msg)
                except tk.TclError:
                    pass
        # Do not pump Tcl here: pytest wait_load plus a worker in numpy/re can abort.
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                self.root.update_idletasks()
            except tk.TclError:
                pass

    def _set_load_progress(self, i: int, n: int, name: str) -> None:
        self._paint_load_hud(f"解析 {i}/{n}：{name}")

    def _set_load_prepare(self) -> None:
        self._paint_load_hud("数据准备中")

    def _on_root_destroy(self, evt) -> None:
        if getattr(evt, "widget", None) is not self.root:
            return
        self._alive = False
        self._load_busy = False
        self._load_gen = int(getattr(self, "_load_gen", 0) or 0) + 1
        self._cancel_hud_hide()
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                self.root.unbind_all(seq)
            except tk.TclError:
                pass
        for name in ("_zoom_job", "_hud_move_job", "_hires_job"):
            job = getattr(self, name, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, name, None)
        job = getattr(self, "_drain_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._drain_job = None
        job = getattr(self, "_follow_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._follow_job = None
        home = getattr(self, "_home", None)
        if home is not None:
            try:
                home.deiconify()
                home.lift()
            except tk.TclError:
                pass

    def _cancel_hud_hide(self) -> None:
        job = getattr(self, "_hud_hide_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._hud_hide_job = None

    def _hide_load_progress(self) -> None:
        self._hud_hide_job = None
        try:
            if not getattr(self, "root", None) or not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        hud = getattr(self, "_load_hud", None)
        if hud is not None:
            try:
                hud.place_forget()
            except tk.TclError:
                pass
        try:
            self.refresh_demo_status()
        except Exception:
            pass

    def _flash_hud(self, msg: str, ms: int = 1600) -> None:
        self._paint_load_hud(msg, touch_layer=False)
        self._cancel_hud_hide()
        try:
            self._hud_hide_job = self.root.after(ms, self._hide_load_progress)
        except tk.TclError:
            self._hud_hide_job = None

    def _rebuild_view_layers(self, *, keep_settings: bool, pick_dxf: bool = False, show_progress: bool = True) -> None:
        old = {L.key: L for L in self.view_layers} if keep_settings else {}
        parsed = dict(getattr(self, "_parsed_layers", {}) or {})
        if self.result is not None:
            for g in list(self.result.silk) + list(self.result.paste) + list(self.result.pads):
                if getattr(g, "path", None):
                    parsed[g.path] = g
        nfiles = len(self.files)
        if nfiles >= 48:
            dpi = 90
        elif nfiles >= 24:
            dpi = 120
        else:
            dpi = 180
        layers, origin, ppm = build_view_layers(
            self.files,
            dpi=dpi,
            parsed=parsed or None,
            drawings=getattr(self, "_dxf_parsed", None),
            progress=self._set_load_progress if show_progress else None,
            pick_dxf=self._ask_saved_dxf if pick_dxf else None,
        )
        self._parsed_layers = parsed
        if keep_settings:
            for layer in layers:
                prev = old.get(layer.key)
                if prev is None:
                    continue
                layer.color = prev.color
                layer.visible = prev.visible
                layer.flip_x = prev.flip_x
                layer.rot180 = prev.rot180
                layer.flip_y = getattr(prev, "flip_y", False)
                layer.selectable = bool(getattr(prev, "selectable", True))
                layer.positive = bool(getattr(prev, "positive", True))
                layer.offset_x = float(getattr(prev, "offset_x", 0.0) or 0.0)
                layer.offset_y = float(getattr(prev, "offset_y", 0.0) or 0.0)
                layer.angle = float(getattr(prev, "angle", 0.0) or 0.0)
        self.view_layers = layers
        self.origin, self.ppm = origin, ppm
        self._index_pad_shapes()
        self._apply_composed_board()

    def _add_view_files(self, paths: list[str]) -> None:
        from .view_layers import IMAGE_SUFFIXES, add_image_layer
        images = []
        gerbers = False
        for path in paths:
            if Path(path).suffix.lower() in IMAGE_SUFFIXES:
                images.append(path)
                continue
            gerbers = True
            if path not in self.files:
                self.files.append(path)
        if gerbers:
            try:
                self._rebuild_view_layers(keep_settings=True, pick_dxf=True)
            finally:
                self._hide_load_progress()
        for path in images:
            add_image_layer(self.view_layers, path)
        if images or gerbers:
            self._on_view_layers_changed()
        if self.layer_panel is not None:
            self.layer_panel.rebuild()

    def _async_load(self) -> bool:
        if getattr(self, "_force_async_load", False):
            return True
        return not os.environ.get("PYTEST_CURRENT_TEST")

    def _spawn_load(self, work, name: str) -> None:
        if self._async_load():
            threading.Thread(target=work, daemon=True, name=name).start()
            return
        work()
        self._pump_load()

    def _maybe_wait_load(self) -> None:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            self._wait_load()

    def _wait_load(self, timeout: float = 180.0) -> None:
        t0 = time.monotonic()
        while getattr(self, "_load_busy", False):
            if time.monotonic() - t0 > timeout:
                raise TimeoutError("load")
            self._pump_load()
            time.sleep(0.02)

    def _pump_load(self) -> None:
        q = getattr(self, "_load_q", None)
        if q is None:
            return
        while True:
            try:
                msg = q.get_nowait()
            except queue.Empty:
                return
            kind = msg[0]
            gen = msg[1]
            if gen != getattr(self, "_load_gen", 0):
                continue
            if kind == "progress":
                if os.environ.get("PYTEST_CURRENT_TEST"):
                    continue
                self._set_load_progress(msg[2], msg[3], msg[4])
            elif kind == "prepare":
                if os.environ.get("PYTEST_CURRENT_TEST"):
                    continue
                self._set_load_prepare()
            elif kind == "parsed":
                self._finish_loaded(msg[2], msg[3], msg[4], msg[5])
            elif kind == "done":
                self._apply_loaded(
                    msg[2], msg[3], msg[4], msg[5], msg[6], msg[7], msg[8]
                )
            elif kind == "err":
                self._load_busy = False
                self._hide_load_progress()
                flash = getattr(self, "_flash_hud", None)
                if callable(flash):
                    flash(str(msg[2]))

    def _start_assemble(self, parsed, dxf_parsed, note, do_ocr, gen: int) -> None:
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            self._set_load_prepare()

        def work() -> None:
            try:
                if gen != self._load_gen:
                    return
                result, layers, origin, ppm, assembled_note = assemble_loaded_job(
                    list(self.files), parsed, dxf_parsed, do_ocr=do_ocr
                )
                out_note = assembled_note or note
                if gen != self._load_gen:
                    return
                self._load_q.put(
                    ("done", gen, parsed, dxf_parsed, result, layers, origin, ppm, out_note)
                )
            except Exception as exc:
                if gen == self._load_gen:
                    self._load_q.put(("err", gen, exc))

        self._spawn_load(work, "gerber-assemble")

    def _finish_loaded(self, parsed, dxf_parsed, note, do_ocr) -> None:
        parsed = dict(parsed)
        dxf_parsed = dict(dxf_parsed)
        for path in list(self.files):
            suf = Path(path).suffix.lower()
            if suf not in {".dxf", ".dwg"}:
                continue
            kind, value = parse_import_path(path, pick_dxf=self._ask_saved_dxf)
            if kind == "dxf":
                drawing, dxf_note = value
                dxf_parsed[path] = drawing
                if dxf_note:
                    note = dxf_note
            elif kind == "error":
                note = str(value)
        self._start_assemble(parsed, dxf_parsed, note, do_ocr, int(self._load_gen))

    def _apply_loaded(self, parsed, dxf_parsed, result, layers, origin, ppm, note) -> None:
        if not getattr(self, "_alive", True):
            self._load_busy = False
            return
        self._parsed_layers = parsed
        self._dxf_parsed = dxf_parsed
        self.result = result
        self.view_layers = layers
        self.origin, self.ppm = origin, ppm
        self._result_key = tuple(self.files)
        self._index_pad_shapes()
        self._photo_cache.clear()
        self._board_neg = None
        self.view_zoom = 1.0
        self.pan = [90, 100]
        self._sel_i = None
        self._boxed = []
        self._pad_sel = []
        self._gfx_sel = []
        self._marquee = None
        self._marquee_drag = False
        self._invert_photos = []
        self._marquee_invert_photo = None
        self._select_mm = None
        self.hl = None
        self.canvas.delete("board")
        self.canvas.delete("frame")
        self.canvas.delete("labels")
        self._label_pool = []
        self.canvas.delete("boxed")
        self.canvas.delete("marquee")
        self.canvas.delete("hl")
        self._board_item = None
        self._frame_item = None
        self._apply_composed_board()
        self._blit_board(hires=False)
        self._draw_overlay()
        refresh = getattr(self, "layer_panel", None)
        if refresh is not None:
            refresh.rebuild()
        self.refresh_status()
        self.layer_lbl.config(text=self._layer_caption())
        self._load_busy = False
        self._hide_load_progress()
        try:
            self.root.update_idletasks()
        except tk.TclError:
            pass
        if note:
            dxf_note = note
            self._flash_hud(dxf_note)  # 已导入 DXF

    def _render_layers(self, *, do_ocr: bool) -> None:
        files = list(self.files)
        self._load_gen = int(getattr(self, "_load_gen", 0) or 0) + 1
        gen = self._load_gen
        self._load_busy = True
        self._paint_load_hud("文件加载中")

        def work() -> None:
            parsed = {}
            dxf_parsed = {}
            note = ""
            nfiles = max(len(files), 1)
            try:
                for i, path in enumerate(files, start=1):
                    if gen != self._load_gen:
                        return
                    self._load_q.put(("progress", gen, i, nfiles, Path(path).name))
                    if self._async_load():
                        time.sleep(0.002)
                    if Path(path).suffix.lower() in {".dxf", ".dwg"}:
                        continue
                    kind, value = parse_import_path(path)
                    if kind == "gerber":
                        parsed[path] = value
                    elif kind == "error":
                        note = str(value)
                if gen != self._load_gen:
                    return
                has_dxf = any(Path(p).suffix.lower() in {".dxf", ".dwg"} for p in files)
                if has_dxf:
                    self._load_q.put(("parsed", gen, parsed, dxf_parsed, note, do_ocr))
                    return
                self._load_q.put(("prepare", gen))
                if self._async_load():
                    time.sleep(0.002)
                result, layers, origin, ppm, assembled_note = assemble_loaded_job(
                    files, parsed, dxf_parsed, do_ocr=do_ocr
                )
                out_note = assembled_note or note
                if gen != self._load_gen:
                    return
                self._load_q.put(
                    ("done", gen, parsed, dxf_parsed, result, layers, origin, ppm, out_note)
                )
            except Exception as exc:
                if gen == self._load_gen:
                    self._load_q.put(("err", gen, exc))

        self._spawn_load(work, "gerber-load")

    def _index_pad_shapes(self) -> None:
        self._pad_shapes = collect_pad_shapes(self.view_layers)
        grid: dict = {}
        cell = 2.0
        for i, (x, y, _pts) in enumerate(self._pad_shapes):
            grid.setdefault((int(math.floor(x / cell)), int(math.floor(y / cell))), []).append(i)
        self._pad_grid = grid
        self._index_layer_prims()

    def _selected_view_layer(self):
        layers = getattr(self, "view_layers", []) or []
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers):
            return layers[i]
        return None

    def _index_layer_prims(self) -> None:
        layer = self._selected_view_layer()
        key = getattr(layer, "key", None) if layer is not None else None
        prev = getattr(self, "_prims_layer_key", None)
        old = list(getattr(self, "_gfx_sel", []) or [])
        prims = []
        if (
            layer is not None
            and getattr(layer, "kind", "") == "gerber"
            and bool(getattr(layer, "visible", True))
            and bool(getattr(layer, "selectable", True))
            and getattr(layer, "parsed", None) is not None
        ):
            prims = collect_layer_prims(layer.parsed)
        self._layer_prims = prims
        self._prims_layer_key = key
        if key != prev:
            self._gfx_sel = []
        else:
            self._gfx_sel = [i for i in old if 0 <= i < len(prims)]

    def _prims_in_rect_mm(self, rect_mm) -> list[int]:
        xmin, ymin, xmax, ymax = rect_mm
        return [
            i
            for i, prim in enumerate(getattr(self, "_layer_prims", []) or [])
            if prim_hits_rect(prim, xmin, ymin, xmax, ymax)
        ]

    def _nearest_layer_prim(self, x: float, y: float):
        best = None
        for i, prim in enumerate(getattr(self, "_layer_prims", []) or []):
            d = math.hypot(float(prim.x) - x, float(prim.y) - y)
            rad = max(float(prim.w), float(prim.h), 0.4) * 0.75 + 0.18
            if d <= rad and (best is None or d < best[0]):
                best = (d, i)
        return None if best is None else best[1]

    def _shape_near(self, x: float, y: float, maxd: float):
        cell = 2.0
        gx, gy = int(math.floor(x / cell)), int(math.floor(y / cell))
        span = max(1, int(math.ceil(max(maxd, 0.5) / cell)))
        best = None
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                for i in self._pad_grid.get((gx + dx, gy + dy), ()):
                    sx, sy, pts = self._pad_shapes[i]
                    dist = math.hypot(sx - x, sy - y)
                    if dist <= maxd and (best is None or dist < best[0]):
                        best = (dist, pts)
        return None if best is None else best[1]

    def _canvas_board_crop(self):
        img = self.board_image
        z = max(float(self.view_zoom), 1e-6)
        cw, ch = self._canvas_size()
        if img is None:
            return 0, 0, 0, 0, cw, ch
        x0 = (0 - self.pan[0]) / z
        y0 = (0 - self.pan[1]) / z
        x1 = (cw - self.pan[0]) / z
        y1 = (ch - self.pan[1]) / z
        ix0 = max(0, int(math.floor(x0)))
        iy0 = max(0, int(math.floor(y0)))
        ix1 = min(img.width, int(math.ceil(x1)))
        iy1 = min(img.height, int(math.ceil(y1)))
        return ix0, iy0, ix1, iy1, cw, ch

    def _raster_viewport(self, ix0: int, iy0: int, ix1: int, iy1: int, dw: int, dh: int):
        if self.board_image is None or not self.view_layers:
            return None
        if not any(
            L.kind == "gerber" and L.visible and L.parsed is not None for L in self.view_layers
        ):
            return None
        xmin, ymin, _, _ = self.origin
        h = self.board_image.height
        ppm = max(float(self.ppm), 1e-6)
        bounds = (
            xmin + ix0 / ppm,
            ymin + (h - 1 - iy1) / ppm,
            xmin + ix1 / ppm,
            ymin + (h - 1 - iy0) / ppm,
        )
        span_x = max(bounds[2] - bounds[0], 1e-9)
        dpi = max(40.0, float(dw) / span_x * 25.4)
        img = compose_window(
            self.view_layers,
            bounds,
            dpi,
            negative=False,
            src_px=(ix0, iy0, ix1, iy1),
            size=(dw, dh),
        )
        if img.size != (dw, dh):
            img = img.resize((dw, dh), Image.NEAREST)
        return img

    def _make_viewport(self, *, hires: bool = False):
        img = self.board_image
        if img is None:
            return Image.new("RGB", (8, 8), BG), 0.0, 0.0
        z = max(float(self.view_zoom), 1e-6)
        ix0, iy0, ix1, iy1, cw, ch = self._canvas_board_crop()
        if ix1 <= ix0 or iy1 <= iy0:
            empty = Image.new("RGB", (8, 8), BG)
            return empty, self.pan[0], self.pan[1]
        dw = max(1, min(cw + 16, int(round((ix1 - ix0) * z))))
        dh = max(1, min(ch + 16, int(round((iy1 - iy0) * z))))
        cx = self.pan[0] + ix0 * z
        cy = self.pan[1] + iy0 * z
        if hires and any(layer_vector_window(L) for L in self.view_layers):
            hi = self._raster_viewport(ix0, iy0, ix1, iy1, dw, dh)
            if hi is not None:
                if self.negative:
                    hi = Image.fromarray(255 - np.array(hi))
                return hi, cx, cy
        base = self._board_base()
        crop = base.crop((ix0, iy0, ix1, iy1))
        filt = Image.BILINEAR if z < 0.999 else Image.NEAREST
        return crop.resize((dw, dh), filt), cx, cy

    def _board_base(self):
        img = self.board_image
        if img is None or not self.negative:
            return img
        cached = getattr(self, "_board_neg", None)
        if cached is None:
            self._board_neg = Image.fromarray(255 - np.array(img))
            cached = self._board_neg
        return cached

    def _cancel_crisp(self) -> None:
        if self._hires_job is not None:
            try:
                self.root.after_cancel(self._hires_job)
            except tk.TclError:
                pass
            self._hires_job = None

    def _schedule_hires(self) -> None:
        self._schedule_crisp(20)

    def _schedule_crisp(self, delay: int = 20) -> None:
        self._cancel_crisp()
        if self.board_image is None:
            return
        try:
            self._hires_job = self.root.after(delay, self._apply_crisp)
        except tk.TclError:
            self._hires_job = None

    def _apply_hires(self) -> None:
        self._apply_crisp()

    def _apply_crisp(self) -> None:
        self._hires_job = None
        if self.board_image is None:
            return
        self._blit_board(hires=self.view_zoom > 1.05)
        if self._boxed or self._select_mm is not None:
            kinds = {self.canvas.type(i) for i in self.canvas.find_withtag("invert")}
            if "image" in kinds or not kinds:
                self._paint_boxed_invert()
            self.canvas.tag_raise("boxed")
            self.canvas.tag_raise("hl")
            self.canvas.tag_raise("cross")

    def _blit_board(self, *, hires: bool = False) -> None:
        self._cross_on_top = False
        if self.board_image is None:
            return
        shown, vx, vy = self._make_viewport(hires=bool(hires))
        self._viewport_xy = (vx, vy)
        prev = self.tk_board
        reused = False
        if prev is not None:
            try:
                if prev.width() == shown.size[0] and prev.height() == shown.size[1]:
                    prev.paste(shown)
                    reused = True
            except Exception:
                reused = False
        if not reused:
            self.tk_board = ImageTk.PhotoImage(shown, master=self.root)
        if self._board_item is None:
            self._board_item = self.canvas.create_image(
                vx, vy, anchor="nw", image=self.tk_board, tags="board"
            )
        else:
            self.canvas.itemconfig(self._board_item, image=self.tk_board)
            self.canvas.coords(self._board_item, vx, vy)
        self._sync_frame()
        self.canvas.tag_lower("frame")
        self.canvas.tag_lower("board")
        try:
            self.zoom_lbl.config(text=f"{int(self.view_zoom * 160)}:1")
        except tk.TclError:
            pass
        if hires:
            try:
                self.hud.lift()
            except tk.TclError:
                pass

    def _sync_frame(self) -> None:
        if self.board_image is None:
            return
        z = max(float(self.view_zoom), 1e-6)
        w = self.board_image.width * z
        h = self.board_image.height * z
        x0, y0 = self.pan[0], self.pan[1]
        if self._frame_item is None:
            self._frame_item = self.canvas.create_rectangle(
                x0, y0, x0 + w, y0 + h, outline="#ffffff", dash=(6, 4), tags="frame"
            )
        else:
            self.canvas.coords(self._frame_item, x0, y0, x0 + w, y0 + h)

    def _blit(self) -> None:
        self._blit_board(hires=self.view_zoom > 1.05)
        self._draw_overlay()

    def _canvas_to_mm(self, cx: float, cy: float) -> tuple[float, float]:
        px = (cx - self.pan[0]) / max(self.view_zoom, 1e-6)
        py = (cy - self.pan[1]) / max(self.view_zoom, 1e-6)
        xmin, ymin, _, _ = self.origin
        h = 1 if self.board_image is None else self.board_image.height
        x = xmin + px / self.ppm
        y = ymin + (h - 1 - py) / self.ppm
        return x, y

    def _mm_to_canvas(self, x: float, y: float) -> tuple[float, float]:
        h = 1 if self.board_image is None else self.board_image.height
        px, py = mm_to_px(x, y, self.origin, self.ppm, h)
        return px * self.view_zoom + self.pan[0], py * self.view_zoom + self.pan[1]

    def _canvas_size(self) -> tuple[int, int]:
        w, h = getattr(self, "_canvas_wh", (0, 0))
        if w < 4 or h < 4:
            try:
                w = max(self.canvas.winfo_width(), 2)
                h = max(self.canvas.winfo_height(), 2)
            except tk.TclError:
                w, h = 2, 2
            if w > 4 and h > 4:
                self._canvas_wh = (w, h)
        return max(w, 2), max(h, 2)

    def _bind_hair(self, w) -> None:
        w.configure(cursor="none", takefocus=0, bd=0, highlightthickness=0)
        for seq, fn in (
            ("<Motion>", self._on_move),
            ("<Enter>", self._on_move),
            ("<ButtonPress-1>", self._pointer_press),
            ("<B1-Motion>", self._pointer_move),
            ("<ButtonRelease-1>", self._pointer_release),
            ("<Double-Button-1>", self._on_double),
            ("<ButtonPress-2>", self._pan_start),
            ("<B2-Motion>", self._pan_move),
            ("<MouseWheel>", self._on_wheel),
            ("<Button-4>", self._on_wheel),
            ("<Button-5>", self._on_wheel),
            ("<ButtonPress-3>", self._right_press),
            ("<B3-Motion>", self._right_move),
            ("<ButtonRelease-3>", self._right_release),
        ):
            w.bind(seq, fn)

    def _ensure_chrome(self) -> None:
        if self._id_h is not None:
            return
        # Hidden 1px canvas items keep find_withtag("cross") and coords tests.
        # Visible hairs are 1px overlay canvases (GerView XOR width). Windows
        # Frame cannot stay 1px and becomes two thick overlapping bands.
        self._id_h = self.canvas.create_line(
            0, 0, 1, 0, fill=YELLOW, tags="cross", state="hidden"
        )
        self._id_v = self.canvas.create_line(
            0, 0, 0, 1, fill=YELLOW, tags="cross", state="hidden"
        )
        self._id_dot = self.canvas.create_oval(
            0, 0, 1, 1, fill="#ff3030", outline="", tags="cross", state="hidden"
        )
        hair_kw = dict(highlightthickness=0, bd=0, relief="flat", cursor="none", takefocus=0)
        self._hair_h = tk.Canvas(self.canvas, bg=YELLOW, width=1, height=1, **hair_kw)
        self._hair_v = tk.Canvas(self.canvas, bg=YELLOW, width=1, height=1, **hair_kw)
        self._hair_dot = tk.Canvas(self.canvas, bg="#ff3030", width=3, height=3, **hair_kw)
        for w in (self._hair_h, self._hair_v, self._hair_dot):
            self._bind_hair(w)

    def _sync_cross(self) -> None:
        self._ensure_chrome()
        x, y = self.cross
        ix, iy = int(x), int(y)
        w, h = self._canvas_size()
        want = (ix, iy, int(w), int(h))
        if getattr(self, "_hair_placed", None) != want:
            self._hair_h.configure(width=int(w), height=1, bg=YELLOW)
            self._hair_v.configure(width=1, height=int(h), bg=YELLOW)
            self._hair_dot.configure(width=3, height=3)
            self._hair_h.place(x=0, y=iy, width=int(w), height=1)
            self._hair_v.place(x=ix, y=0, width=1, height=int(h))
            self._hair_dot.place(x=ix - 1, y=iy - 1, width=3, height=3)
            self._hair_placed = want
            hud = getattr(self, "hud", None)
            if hud is not None:
                try:
                    hud.lift()
                except tk.TclError:
                    pass
        self.canvas.coords(self._id_h, ix, iy, ix + 1, iy)
        self.canvas.coords(self._id_v, ix, iy, ix, iy + 1)
        self.canvas.coords(self._id_dot, ix, iy, ix + 1, iy + 1)
        if not getattr(self, "_cross_on_top", False):
            self.canvas.tag_raise("cross")
            self._cross_on_top = True

    def _on_configure(self, _evt=None) -> None:
        if not hasattr(self, "hud"):
            return
        try:
            wh = (self.canvas.winfo_width(), self.canvas.winfo_height())
        except tk.TclError:
            return
        size_changed = wh != getattr(self, "_canvas_wh", (0, 0)) and min(wh) > 4
        if min(wh) > 4:
            self._canvas_wh = wh
        self._sync_cross()
        if not size_changed:
            return
        self._draw_compass()
        try:
            self.hud.lift()
        except tk.TclError:
            pass
        if self.board_image is not None:
            self._blit_board(hires=False)
            self._schedule_crisp(40)

    def _on_move(self, evt) -> None:
        x, y = apply_overlay_xy(self.canvas, evt)
        if not getattr(self, "_cross_frozen", False):
            self.cross = (x, y)
            self._sync_cross()
        if getattr(self, "_load_busy", False):
            return
        self._pending_hud_xy = (x, y)
        if getattr(self, "_hud_move_job", None) is None:
            try:
                self._hud_move_job = self.root.after(32, self._flush_move_hud)
            except tk.TclError:
                self._flush_move_hud()
        if getattr(self, "_follow_rotate", False):
            mx, my = self._canvas_to_mm(x, y)
            self._follow_rotate_at(mx, my)

    def _flush_move_hud(self) -> None:
        self._hud_move_job = None
        xy = getattr(self, "_pending_hud_xy", None)
        if not xy:
            return
        px, py = xy
        try:
            x, y = self._canvas_to_mm(px, py)
            self.coord_lbl.config(text=f"({x:.2f}, {y:.2f})")
            self._sync_rel_label(px, py)
        except tk.TclError:
            return

    def _nearest_index(self, x: float, y: float) -> int | None:
        rows = self.placements()
        if not rows:
            return None
        best_i, best_d = 0, 1e18
        for i, p in enumerate(rows):
            d = (p.x - x) ** 2 + (p.y - y) ** 2
            if d < best_d:
                best_i, best_d = i, d
        span = max(rows[best_i].width, rows[best_i].height, 2.4)
        if best_d > max(6.0, span * 1.6) ** 2:
            return None
        return best_i

    def _mm_rect_to_canvas(self, box: tuple[float, float, float, float]):
        x0, y0, x1, y1 = box
        c0 = self._mm_to_canvas(x0, y1)
        c1 = self._mm_to_canvas(x1, y0)
        return min(c0[0], c1[0]), min(c0[1], c1[1]), max(c0[0], c1[0]), max(c0[1], c1[1])

    def _draw_box(self, tag: str, item, outline: str, width: int) -> None:
        box = self._mm_rect_to_canvas(_pad_union_mm(item))
        self.canvas.create_rectangle(*box, outline=outline, width=width, tags=tag)

    def _pad_poly_mm(self, px: float, py: float, w: float, h: float):
        pts = self._shape_near(px, py, max(w, h, 0.8) * 0.9 + 0.45)
        if pts and len(pts) >= 3:
            return pts
        return pad_poly(px, py, w, h)

    def _paint_pad_outline(self, px: float, py: float, w: float, h: float, tag: str) -> bool:
        pts = self._pad_poly_mm(px, py, w, h)
        if not pts or len(pts) < 3:
            return False
        coords = []
        for x, y in pts:
            cx, cy = self._mm_to_canvas(x, y)
            coords.extend((cx, cy))
        self.canvas.create_polygon(
            coords, outline="#ffe14a", fill="", width=2, tags=tag
        )
        return True

    def _paint_item_boxes(self, item, tag: str = "boxed") -> None:
        pads = list(getattr(item, "pads", None) or ())
        n_poly = 0
        if pads:
            for px, y, w, h in pads:
                if self._paint_pad_outline(px, y, w, h, tag):
                    n_poly += 1
            if n_poly and len(pads) <= 4:
                return
            if len(pads) >= 2:
                cx, cy, bw, bh, ang = pads_obb(pads)
                coords = []
                for x, y in obb_corners(cx, cy, bw, bh, ang):
                    px, py = self._mm_to_canvas(x, y)
                    coords.extend((px, py))
                if len(coords) >= 6:
                    self.canvas.create_polygon(
                        coords, outline="#ffe14a", fill="", width=1, dash=(4, 2), tags=tag
                    )
                return
        self._draw_box(tag, item, "#ffe14a", 2)

    def _on_screen(self, item) -> bool:
        cx, cy = self._mm_to_canvas(item.x, item.y)
        w = max(self.canvas.winfo_width(), 2)
        h = max(self.canvas.winfo_height(), 2)
        return -80 <= cx <= w + 80 and -80 <= cy <= h + 80

    def _group_members(self, item):
        key = _group_key(item)
        return [
            p
            for p in self.placements()
            if _group_key(p) == key and self._on_screen(p)
        ]

    def _clear_boxed(self) -> None:
        self._boxed = []
        self._pad_sel = []
        self._gfx_sel = []
        self._marquee = None
        self._marquee_drag = False
        self._invert_photos = []
        self._marquee_invert_photo = None
        self._select_mm = None
        self.canvas.delete("marquee")
        self.canvas.delete("marquee_invert")
        self.canvas.delete("invert")
        self._redraw_boxes()
        self.refresh_demo_status()

    def _pointer_press(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        hit = self._compass_dir(evt.x, evt.y)
        if hit is not None:
            self._marquee = None
            self._press_mode = "compass"
            sx, sy = hit
            self._on_arrow(-40 * sx, 40 * sy, sx, sy)
            return
        self._marquee = (evt.x, evt.y)
        self._marquee_drag = False
        self._press_mode = ""
        self._begin_marquee_mods(evt)
        self._arm_long_pan()

    def _pointer_move(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        if self._press_mode == "pan":
            self._pan_move(evt)
            return
        if not self._marquee:
            return
        x0, y0 = self._marquee
        if not self._marquee_drag:
            if abs(evt.x - x0) < 6 and abs(evt.y - y0) < 6:
                return
            self._cancel_long_pan()
            self._marquee_drag = True
            if not getattr(self, "_marquee_add", False):
                kind = self._active_sel_kind()
                if kind != "graphic":
                    self._boxed = []
                if kind != "component":
                    self._pad_sel = []
                    self._gfx_sel = []
                self._invert_photos = []
                self._select_mm = None
                if kind != "graphic":
                    self.canvas.delete("boxed")
                self.canvas.delete("invert")
            self.canvas.delete("marquee")
            self.canvas.create_rectangle(
                x0, y0, evt.x, evt.y, outline="#ffffff", dash=(4, 3), width=1, tags="marquee"
            )
        self._marquee_move(evt)

    def _pointer_release(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        self._cancel_long_pan()
        if self._press_mode == "compass":
            self._press_mode = ""
            return
        if self._press_mode == "pan":
            self._press_mode = ""
            self._drag = None
            self._marquee = None
            return
        if not self._marquee:
            return
        if not self._marquee_drag:
            self._marquee = None
            self._on_click(evt)
            return
        self._marquee_end(evt)

    def _on_double(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        if getattr(self, "_skip_double", False):
            self._skip_double = False
            self._pointer_press(evt)
            return "break"
        self._cancel_long_pan()
        self.edit_component(evt)
        return "break"

    def _marquee_start(self, evt) -> None:
        self._marquee = (evt.x, evt.y)
        self._marquee_drag = True
        self._boxed = []
        self._invert_photos = []
        self._select_mm = None
        self.canvas.delete("boxed")
        self.canvas.delete("invert")
        self.canvas.delete("marquee")
        self.canvas.delete("marquee_invert")
        self.canvas.create_rectangle(
            evt.x, evt.y, evt.x, evt.y, outline="#ffffff", dash=(4, 3), width=1, tags="marquee"
        )
        self.canvas.tag_raise("marquee")
        self.canvas.tag_raise("cross")

    def _marquee_move(self, evt) -> None:
        if not self._marquee:
            return
        x0, y0 = self._marquee
        self.canvas.coords("marquee", x0, y0, evt.x, evt.y)
        self.cross = (evt.x, evt.y)
        self._sync_cross()
        now = time.perf_counter()
        if now - getattr(self, "_invert_ts", 0) >= 0.03:
            self._paint_rect_invert(x0, y0, evt.x, evt.y, tag="marquee_invert", store="_marquee_invert_photo")
            n_comp = sum(1 for p in self.placements() if self._item_in_canvas_rect(p, x0, y0, evt.x, evt.y))
            n_pad = len(self._pads_in_rect(x0, y0, evt.x, evt.y))
            n_gfx = len(self._prims_in_rect_mm(self._canvas_rect_to_mm(x0, y0, evt.x, evt.y)))
            shown = n_comp if self._active_sel_kind() != "graphic" else (n_gfx or n_pad)
            mx, my = self._canvas_to_mm(evt.x, evt.y)
            self.coord_lbl.config(
                text=f"({mx:.2f}, {my:.2f})  已选：{shown}（松开完成）"
            )
            self._invert_ts = now
        self.canvas.tag_raise("marquee")
        self.canvas.tag_raise("cross")

    def _item_in_canvas_rect(self, item, x0: float, y0: float, x1: float, y1: float) -> bool:
        rect = self._canvas_rect_to_mm(x0, y0, x1, y1)
        return item_hits_marquee_mm(item, rect, shape_at=self._shape_near)

    def _board_arr(self):
        arr = np.asarray(self.board_image)
        if self.negative:
            arr = 255 - arr
        return arr

    def _photo_from_crop(self, crop, ix0: int, iy0: int, z: float):
        dw = max(1, int(round(crop.shape[1] * z)))
        dh = max(1, int(round(crop.shape[0] * z)))
        shown = Image.fromarray(crop, "RGB")
        if shown.size != (dw, dh):
            shown = shown.resize((dw, dh), Image.NEAREST)
        photo = ImageTk.PhotoImage(shown, master=self.root)
        cx = ix0 * z + self.pan[0]
        cy = iy0 * z + self.pan[1]
        return photo, (cx, cy)

    def _invert_polygons_array(self, polys_mm):
        if self.board_image is None or not polys_mm:
            return None
        arr = self._board_arr()
        ih, iw = arr.shape[:2]
        z = max(float(self.view_zoom), 1e-6)
        h = self.board_image.height
        px_polys = []
        all_xs: list[float] = []
        all_ys: list[float] = []
        for pts_mm in polys_mm:
            if len(pts_mm) < 3:
                continue
            pts = [mm_to_px(x, y, self.origin, self.ppm, h) for x, y in pts_mm]
            px_polys.append(pts)
            all_xs.extend(p[0] for p in pts)
            all_ys.extend(p[1] for p in pts)
        if not px_polys:
            return None
        cw = max(self.canvas.winfo_width(), 2)
        ch = max(self.canvas.winfo_height(), 2)
        vis0 = max(0, int(math.floor((0 - self.pan[0]) / z)))
        vis1 = max(0, int(math.floor((0 - self.pan[1]) / z)))
        vis2 = min(iw, int(math.ceil((cw - self.pan[0]) / z)))
        vis3 = min(ih, int(math.ceil((ch - self.pan[1]) / z)))
        ix0 = max(vis0, min(iw, int(math.floor(min(all_xs)))))
        iy0 = max(vis1, min(ih, int(math.floor(min(all_ys)))))
        ix1 = min(vis2, max(0, int(math.ceil(max(all_xs)))))
        iy1 = min(vis3, max(0, int(math.ceil(max(all_ys)))))
        if ix1 - ix0 < 1 or iy1 - iy0 < 1:
            return None
        crop = np.array(arr[iy0:iy1, ix0:ix1], copy=True)
        mask = Image.new("L", (crop.shape[1], crop.shape[0]), 0)
        draw = ImageDraw.Draw(mask)
        for pts in px_polys:
            local = [(x - ix0, y - iy0) for x, y in pts]
            if len(local) >= 3:
                draw.polygon(local, fill=255)
        m = np.array(mask) > 0
        gfx = m & (crop.max(axis=2) > 18)
        if self.negative:
            gfx = m & (crop.min(axis=2) < 248)
        if not np.any(gfx):
            return None
        crop[gfx] = (255, 255, 255) if not self.negative else (0, 0, 0)
        return crop, ix0, iy0, z

    def _invert_polygon_array(self, pts_mm):
        if self.board_image is None or len(pts_mm) < 3:
            return None
        arr = self._board_arr()
        ih, iw = arr.shape[:2]
        z = max(float(self.view_zoom), 1e-6)
        h = self.board_image.height
        pts = [mm_to_px(x, y, self.origin, self.ppm, h) for x, y in pts_mm]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        ix0 = max(0, min(iw, int(np.floor(min(xs)))))
        iy0 = max(0, min(ih, int(np.floor(min(ys)))))
        ix1 = max(0, min(iw, int(np.ceil(max(xs)))))
        iy1 = max(0, min(ih, int(np.ceil(max(ys)))))
        if ix1 - ix0 < 1 or iy1 - iy0 < 1:
            return None
        crop = np.array(arr[iy0:iy1, ix0:ix1], copy=True)
        mask = Image.new("L", (crop.shape[1], crop.shape[0]), 0)
        local = [(x - ix0, y - iy0) for x, y in pts]
        ImageDraw.Draw(mask).polygon(local, fill=255)
        m = np.array(mask) > 0
        gfx = m & (crop.max(axis=2) > 18)
        if self.negative:
            gfx = m & (crop.min(axis=2) < 248)
        if not np.any(gfx):
            return None
        crop[gfx] = (255, 255, 255) if not self.negative else (0, 0, 0)
        return crop, ix0, iy0, z

    def _invert_region_array(self, x0: float, y0: float, x1: float, y1: float):
        if self.board_image is None:
            return None
        arr = self._board_arr()
        ih, iw = arr.shape[:2]
        z = max(float(self.view_zoom), 1e-6)
        px0 = (min(x0, x1) - self.pan[0]) / z
        py0 = (min(y0, y1) - self.pan[1]) / z
        px1 = (max(x0, x1) - self.pan[0]) / z
        py1 = (max(y0, y1) - self.pan[1]) / z
        ix0 = max(0, min(iw, int(np.floor(px0))))
        iy0 = max(0, min(ih, int(np.floor(py0))))
        ix1 = max(0, min(iw, int(np.ceil(px1))))
        iy1 = max(0, min(ih, int(np.ceil(py1))))
        if ix1 - ix0 < 1 or iy1 - iy0 < 1:
            return None
        crop = np.array(arr[iy0:iy1, ix0:ix1], copy=True)
        if crop.size == 0:
            return None
        gfx = crop.max(axis=2) > 18
        if self.negative:
            gfx = crop.min(axis=2) < 248
        if not np.any(gfx):
            return None
        # 反白：选中的 Gerber 图形变成白色，而不是 RGB 取反变绿。
        crop[gfx] = (255, 255, 255) if not self.negative else (0, 0, 0)
        return crop, ix0, iy0, z

    def _invert_region_photo(self, x0: float, y0: float, x1: float, y1: float):
        packed = self._invert_region_array(x0, y0, x1, y1)
        if packed is None:
            return None, None
        crop, ix0, iy0, z = packed
        return self._photo_from_crop(crop, ix0, iy0, z)

    def _paint_rect_invert(self, x0, y0, x1, y1, *, tag: str, store: str) -> None:
        self.canvas.delete(tag)
        photo, pos = self._invert_region_photo(x0, y0, x1, y1)
        setattr(self, store, photo)
        if photo is None:
            return
        self.canvas.create_image(pos[0], pos[1], anchor="nw", image=photo, tags=tag)
        self.canvas.tag_raise("boxed")
        self.canvas.tag_raise("hl")
        self.canvas.tag_raise("marquee")
        self.canvas.tag_raise("cross")

    def _canvas_rect_to_mm(self, x0: float, y0: float, x1: float, y1: float):
        pts = (
            self._canvas_to_mm(x0, y0),
            self._canvas_to_mm(x0, y1),
            self._canvas_to_mm(x1, y0),
            self._canvas_to_mm(x1, y1),
        )
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs), min(ys), max(xs), max(ys)

    def _paint_boxed_invert(self) -> None:
        self.canvas.delete("invert")
        self._invert_photos = []
        rows = self.placements()
        n_all_pads = sum(len(getattr(p, "pads", None) or ()) for p in rows)
        all_comp = bool(rows) and bool(self._boxed) and len(self._boxed) >= len(rows)
        all_pads = bool(self._pad_sel) and n_all_pads and len(self._pad_sel) >= n_all_pads
        if (all_comp or all_pads) and n_all_pads >= 40 and float(self.view_zoom) <= 1.05:
            cw = max(self.canvas.winfo_width(), 2)
            ch = max(self.canvas.winfo_height(), 2)
            packed = self._invert_region_array(0, 0, cw, ch)
            if packed is not None:
                crop, ix0, iy0, z = packed
                photo, pos = self._photo_from_crop(crop, ix0, iy0, z)
                if photo is not None:
                    self._invert_photos.append(photo)
                    self.canvas.create_image(pos[0], pos[1], anchor="nw", image=photo, tags="invert")
                    self.canvas.tag_raise("invert")
                    return
        polys = []
        pad_items: list[tuple[float, float, float, float]] = []
        if self._boxed:
            for i in self._boxed:
                if not (0 <= i < len(rows)):
                    continue
                pad_items.extend(list(getattr(rows[i], "pads", None) or ()))
        else:
            for i, j in getattr(self, "_pad_sel", []) or []:
                if not (0 <= i < len(rows)):
                    continue
                pads = list(getattr(rows[i], "pads", None) or ())
                if 0 <= j < len(pads):
                    pad_items.append(pads[j])
        gfx = list(getattr(self, "_gfx_sel", []) or [])
        prims = getattr(self, "_layer_prims", []) or []
        for i in gfx:
            if 0 <= i < len(prims) and len(prims[i].poly) >= 3:
                polys.append(prims[i].poly)
        for px, py, w, h in pad_items:
            pts = self._shape_near(px, py, max(w, h, 0.8) * 0.9 + 0.45)
            if pts and len(pts) >= 3:
                polys.append(pts)
            else:
                hw, hh = max(w, 0.15) / 2.0, max(h, 0.15) / 2.0
                polys.append(
                    (
                        (px - hw, py - hh),
                        (px + hw, py - hh),
                        (px + hw, py + hh),
                        (px - hw, py + hh),
                    )
                )
        if polys and float(self.view_zoom) > 1.05:
            for pts in polys:
                coords = []
                for x, y in pts:
                    cx, cy = self._mm_to_canvas(x, y)
                    coords.extend((cx, cy))
                if len(coords) >= 6:
                    self.canvas.create_polygon(
                        coords, fill="#ffffff", outline="", tags="invert"
                    )
            if self.canvas.find_withtag("invert"):
                self.canvas.tag_raise("invert")
                return
        packed = self._invert_polygons_array(polys) if polys else None
        if packed is not None:
            crop, ix0, iy0, z = packed
            photo, pos = self._photo_from_crop(crop, ix0, iy0, z)
            if photo is not None:
                self._invert_photos.append(photo)
                self.canvas.create_image(pos[0], pos[1], anchor="nw", image=photo, tags="invert")
        if not self.canvas.find_withtag("invert"):
            rects_mm = []
            if self._select_mm is not None:
                rects_mm.append(self._select_mm)
            else:
                for i in self._boxed:
                    if 0 <= i < len(rows):
                        rects_mm.append(_pad_union_mm(rows[i]))
            for mm in rects_mm:
                box = self._mm_rect_to_canvas(mm)
                photo, pos = self._invert_region_photo(*box)
                if photo is None:
                    continue
                self._invert_photos.append(photo)
                self.canvas.create_image(pos[0], pos[1], anchor="nw", image=photo, tags="invert")
        if self.canvas.find_withtag("invert"):
            self.canvas.tag_raise("invert")

    def _marquee_end(self, evt) -> None:
        if not self._marquee:
            return
        x0, y0 = self._marquee
        self._marquee = None
        self._marquee_drag = False
        self._marquee_invert_photo = None
        self.canvas.delete("marquee")
        self.canvas.delete("marquee_invert")
        self._skip_double = True
        if not self.selection_allowed():
            self._select_mm = None
            self._redraw_boxes()
            return
        if abs(evt.x - x0) < 6 and abs(evt.y - y0) < 6:
            kind = self._active_sel_kind()
            if kind == "graphic":
                self._pad_sel = []
                self._gfx_sel = []
            elif kind == "component":
                self._boxed = []
            else:
                self._boxed = []
                self._pad_sel = []
                self._gfx_sel = []
            self._select_mm = None
            self._drag_kind = None
            self._redraw_boxes()
            return
        rows = self.placements()
        hits = [
            i for i, p in enumerate(rows) if self._item_in_canvas_rect(p, x0, y0, evt.x, evt.y)
        ]
        pads = self._pads_in_rect(x0, y0, evt.x, evt.y)
        rect_mm = self._canvas_rect_to_mm(x0, y0, evt.x, evt.y)
        gfx = self._prims_in_rect_mm(rect_mm)
        kind = self._active_sel_kind()
        add = getattr(self, "_marquee_add", False)
        if kind != "component":
            self._pad_sel = sorted(set(self._pad_sel) | set(pads)) if add else pads
            self._gfx_sel = sorted(set(self._gfx_sel) | set(gfx)) if add else gfx
            if kind == "graphic" and not pads and not gfx and not add:
                flash = getattr(self, "_flash_hud", None)
                if callable(flash):
                    flash("框选范围内没有焊盘（需框住焊盘中心或外形）")
        if kind != "graphic":
            self._boxed = sorted(set(self._boxed) | set(hits)) if add else hits
        self._select_mm = self._canvas_rect_to_mm(x0, y0, evt.x, evt.y)
        self._drag_kind = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def _redraw_boxes(self) -> None:
        self._cross_on_top = False
        self.canvas.delete("boxed")
        self.canvas.delete("hl")
        rows = self.placements()
        self._paint_boxed_invert()
        for i in self._boxed:
            if 0 <= i < len(rows):
                self._paint_item_boxes(rows[i])
        prims = getattr(self, "_layer_prims", []) or []
        for i in getattr(self, "_gfx_sel", []) or []:
            if not (0 <= i < len(prims)):
                continue
            pts = prims[i].poly
            if len(pts) < 3:
                continue
            coords = []
            for x, y in pts:
                cx, cy = self._mm_to_canvas(x, y)
                coords.extend((cx, cy))
            if len(coords) >= 6:
                self.canvas.create_polygon(
                    coords, outline="#ffffff", fill="", width=2, tags="boxed"
                )
        sel_item = (
            rows[self._sel_i]
            if self._sel_i is not None and 0 <= self._sel_i < len(rows)
            else None
        )
        if sel_item is not None:
            pads = list(getattr(sel_item, "pads", None) or ())
            drew_hl = False
            for px, py, w, h in pads:
                pts = self._shape_near(px, py, max(w, h, 0.8) * 0.9 + 0.45)
                if not pts or len(pts) < 3:
                    continue
                coords = []
                for x, y in pts:
                    cx, cy = self._mm_to_canvas(x, y)
                    coords.extend((cx, cy))
                self.canvas.create_polygon(
                    coords, outline="#ff4040", fill="", width=1, tags="hl"
                )
                drew_hl = True
            if not drew_hl:
                box = self._mm_rect_to_canvas(_pad_union_mm(sel_item))
                self.canvas.create_rectangle(
                    box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2, outline="#ff4040", width=1, tags="hl"
                )
            hx, hy = self._mm_to_canvas(sel_item.x, sel_item.y)
            n1 = self._mm_to_canvas(sel_item.x + SEL_CROSS_MM, sel_item.y)
            arm = max(4.0, abs(n1[0] - hx))
            self.canvas.create_line(hx - arm, hy, hx + arm, hy, fill="#ffffff", tags="hl")
            self.canvas.create_line(hx, hy - arm, hx, hy + arm, fill="#ffffff", tags="hl")
        elif self.hl:
            hx, hy = self._mm_to_canvas(*self.hl)
            self.canvas.create_rectangle(
                hx - 12, hy - 12, hx + 12, hy + 12, outline="#ff4040", width=2, tags="hl"
            )
        self.canvas.tag_raise("invert")
        self.canvas.tag_raise("boxed")
        self.canvas.tag_raise("hl")
        self.canvas.tag_raise("marquee")
        self.canvas.tag_raise("cross")
        self._cross_on_top = True

    def _draw_overlay(self) -> None:
        self._sync_cross()
        self._draw_compass()
        self._redraw_labels()
        self._redraw_boxes()

    def _redraw_labels(self) -> None:
        self._cross_on_top = False
        auto = self.auto_label
        if self.ocr_dlg is not None:
            try:
                if self.ocr_dlg.win.winfo_exists():
                    auto = bool(self.ocr_dlg.auto.get())
            except tk.TclError:
                pass
        if not self.show_markers:
            self._sync_label_pool([])
            self.canvas.tag_raise("cross")
            self._cross_on_top = True
            return
        extracted = getattr(self, "_extracted", None)
        w, h = self._canvas_size()
        pad = 64
        want: list[tuple[float, float, str]] = []
        for i, p in enumerate(self.placements()):
            if extracted is not None and i not in extracted:
                continue
            mx, my = self._mm_to_canvas(p.x, p.y)
            if mx < -pad or my < -pad or mx > w + pad or my > h + pad:
                continue
            text = p.refdes if auto and p.refdes else ""
            want.append((mx, my, text))
        self._sync_label_pool(want)
        self.canvas.tag_raise("invert")
        self.canvas.tag_raise("boxed")
        self.canvas.tag_raise("hl")
        self.canvas.tag_raise("marquee")
        self.canvas.tag_raise("compass")
        self.canvas.tag_raise("cross")
        self._cross_on_top = True

    def _sync_label_pool(self, want: list) -> None:
        pool = getattr(self, "_label_pool", None)
        if pool is None:
            self._label_pool = []
            pool = self._label_pool
        if pool:
            try:
                if self.canvas.type(pool[0][0]) != "rectangle":
                    pool.clear()
            except tk.TclError:
                pool.clear()
        font = ui_font(8)
        color = self.marker_color
        while len(pool) < len(want):
            rid = self.canvas.create_rectangle(
                0, 0, 1, 1, fill=color, outline=color, width=1, stipple="gray50", tags="labels"
            )
            tid = self.canvas.create_text(
                0, 0, text="", fill="#ff6666", anchor="sw", font=font, tags="labels"
            )
            pool.append((rid, tid))
        for i, (mx, my, text) in enumerate(want):
            rid, tid = pool[i]
            self.canvas.coords(rid, mx - 3, my - 2, mx + 3, my + 2)
            self.canvas.itemconfig(
                rid, fill=color, outline=color, width=1, stipple="gray50", state="normal"
            )
            if text:
                self.canvas.coords(tid, mx + 6, my - 8)
                self.canvas.itemconfig(tid, text=text, state="normal")
            else:
                self.canvas.itemconfig(tid, state="hidden")
        for i in range(len(want), len(pool)):
            rid, tid = pool[i]
            try:
                self.canvas.itemconfig(rid, state="hidden")
                self.canvas.itemconfig(tid, state="hidden")
            except tk.TclError:
                pass

    def _draw_compass(self) -> None:
        self._cross_on_top = False
        self.canvas.delete("compass")
        w = max(self.canvas.winfo_width(), 2)
        h = max(self.canvas.winfo_height(), 2)
        cx, cy = w // 2, h - 48
        self.canvas.create_line(cx - 36, cy, cx + 36, cy, fill="#ffffff", tags="compass")
        self.canvas.create_line(cx, cy - 28, cx, cy + 28, fill="#ffffff", tags="compass")
        self.canvas.create_text(cx + 44, cy, text="x+", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx - 44, cy, text="x-", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx, cy - 36, text="y+", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx, cy + 36, text="y-", fill="#ffffff", font=FONT_MONO, tags="compass")
        self._compass_pts = (
            (cx + 44, cy, 1, 0),
            (cx - 44, cy, -1, 0),
            (cx, cy - 36, 0, 1),
            (cx, cy + 36, 0, -1),
        )
        self.canvas.tag_raise("cross")

    def _compass_dir(self, x: float, y: float):
        for px, py, sx, sy in getattr(self, "_compass_pts", ()) or ():
            if abs(x - px) <= 22 and abs(y - py) <= 16:
                return sx, sy
        return None

    def highlight(self, x: float, y: float, index: int | None = None, *, pan: bool = True) -> None:
        self.hl = (x, y)
        if index is not None:
            self._sel_i = index
            self.zero_lbl.config(text=f" {index + 1} ")
        if pan:
            cx, cy = self._mm_to_canvas(x, y)
            w, h = max(self.canvas.winfo_width(), 2), max(self.canvas.winfo_height(), 2)
            dx = w / 2 - cx
            dy = h / 2 - cy
            if abs(dx) >= 1 or abs(dy) >= 1:
                self._shift_pan(dx, dy)
        self._redraw_boxes()
        self._sync_cross()

    def _on_click(self, evt) -> None:
        if not self.selection_allowed():
            return
        x, y = self._canvas_to_mm(evt.x, evt.y)
        if self._active_sel_kind() == "graphic":
            prim = self._nearest_layer_prim(x, y)
            key = self._nearest_pad_key(x, y) if self.placements() else None
            if prim is None and key is None:
                self._pad_sel = []
                self._gfx_sel = []
                self._select_mm = None
                self._redraw_boxes()
                self.refresh_demo_status()
                return
            if prim is not None:
                if evt_shift(evt):
                    cur = set(self._gfx_sel)
                    if prim in cur:
                        cur.remove(prim)
                    else:
                        cur.add(prim)
                    self._gfx_sel = sorted(cur)
                else:
                    self._gfx_sel = [prim]
                    self._pad_sel = []
            elif key is not None:
                self._gfx_sel = []
                if evt_shift(evt):
                    cur = set(self._pad_sel)
                    if key in cur:
                        cur.remove(key)
                    else:
                        cur.add(key)
                    self._pad_sel = sorted(cur)
                else:
                    self._pad_sel = [key]
            self._redraw_boxes()
            self.refresh_demo_status()
            return
        if not self.placements():
            return
        best_i = self._nearest_index(x, y)
        if best_i is None:
            if evt_shift(evt):
                self._boxed = []
                self._pad_sel = []
            else:
                self._boxed = []
                self._pad_sel = []
                self._gfx_sel = []
            self._select_mm = None
            self._sel_i = None
            self.hl = None
            self._redraw_boxes()
            self.refresh_demo_status()
            return
        if evt_shift(evt):
            self._toggle_index(best_i)
            self._sel_i = best_i
            return
        if self.ocr_dlg is None or not self.ocr_dlg.win.winfo_exists():
            self.ocr_dlg = OcrCorrectionWindow(self)
        self.ocr_dlg.show_placement(best_i)
        if best_i not in self._boxed:
            self._boxed = [best_i]
            self._redraw_boxes()
        self.refresh_demo_status()

    def _pan_start(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        self._drag = (evt.x, evt.y)

    def _shift_pan(self, dx: float, dy: float) -> None:
        if dx == 0 and dy == 0:
            return
        self.pan[0] += dx
        self.pan[1] += dy
        far = abs(dx) > 96 or abs(dy) > 96
        self.canvas.move("labels", dx, dy)
        self.canvas.move("boxed", dx, dy)
        self.canvas.move("hl", dx, dy)
        self.canvas.move("invert", dx, dy)
        if (not far) and self._board_item is not None:
            self.canvas.move("board", dx, dy)
            vx, vy = self._viewport_xy
            self._viewport_xy = (vx + dx, vy + dy)
            self._sync_frame()
            self._schedule_crisp(20)
            return
        self._blit_board(hires=False)
        self._schedule_crisp(20)

    def _nudge(self, dx: float, dy: float) -> None:
        self._shift_pan(dx, dy)

    def _on_arrow(self, dx_px: float, dy_px: float, sx: int, sy: int) -> None:
        try:
            focus = self.root.focus_get()
            if focus is not None and focus.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry"):
                return
        except Exception:
            pass
        if getattr(self, "_overlay_layer", None) is not None and self._overlay_layer() is not None:
            step = self.move_step_mm()
            self.shift_overlay(sx * step, sy * step)
            return
        if self._selected_indices():
            self._nudge_selected(sx, sy)
            return
        if getattr(self, "ocr_dlg", None) is not None:
            self._step_component(-1 if (sx < 0 or sy > 0) else 1)
            return
        self._nudge(dx_px, dy_px)

    def _pan_move(self, evt) -> None:
        apply_overlay_xy(self.canvas, evt)
        if not self._drag:
            return
        dx = evt.x - self._drag[0]
        dy = evt.y - self._drag[1]
        self._drag = (evt.x, evt.y)
        self._shift_pan(dx, dy)
        self.cross = (evt.x, evt.y)
        self._sync_cross()
        self._pending_hud_xy = (evt.x, evt.y)
        if getattr(self, "_hud_move_job", None) is None:
            try:
                self._hud_move_job = self.root.after(32, self._flush_move_hud)
            except tk.TclError:
                self._flush_move_hud()

    def _focus_canvas(self, evt=None) -> None:
        """Prefer canvas focus so Windows WM_MOUSEWHEEL is delivered here.

        Do not yank keyboard focus out of HUD / array text fields.
        """
        try:
            focus = self.root.focus_get()
            if focus is not None and focus.winfo_class() in (
                "Entry",
                "Text",
                "Spinbox",
                "TEntry",
                "Listbox",
            ):
                return
            if self.canvas.winfo_exists():
                self.canvas.focus_set()
        except tk.TclError:
            pass

    def _pointer_on_canvas(self) -> bool:
        try:
            x = int(self.canvas.winfo_pointerx() - self.canvas.winfo_rootx())
            y = int(self.canvas.winfo_pointery() - self.canvas.winfo_rooty())
            w = max(int(self.canvas.winfo_width()), 1)
            h = max(int(self.canvas.winfo_height()), 1)
            return 0 <= x <= w and 0 <= y <= h
        except tk.TclError:
            return False

    def _on_global_wheel(self, evt):
        if not getattr(self, "_alive", False):
            return
        widget = getattr(evt, "widget", None)
        if isinstance(widget, str):
            try:
                widget = self.root.nametowidget(widget)
            except Exception:
                widget = None
        try:
            # Pointer on the board: always zoom, even if Tk tagged the event
            # with a withdrawn Home window or the canvas widget bind was
            # skipped (Windows focus routing).
            if self._pointer_on_canvas():
                return self._on_wheel(evt)
            if widget is not None:
                cls = widget.winfo_class()
                if cls in ("Listbox", "Text"):
                    return
                top = widget.winfo_toplevel()
                if str(top) != str(self.root):
                    return
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        return self._on_wheel(evt)

    def _on_wheel(self, evt) -> str:
        delta, num = event_wheel_parts(evt)
        factor = wheel_zoom_factor(delta, num)
        if abs(factor - 1.0) < 1e-12:
            return "break"
        now = time.perf_counter()
        kind = "btn" if num in (4, 5) else "wheel"
        prev_kind = getattr(self, "_wheel_kind", "")
        prev_factor = float(getattr(self, "_wheel_factor", 1.0) or 1.0)
        if now - getattr(self, "_wheel_ts", 0) < 0.01 and prev_kind and prev_kind != kind:
            same_dir = (factor > 1.0 and prev_factor > 1.0) or (factor < 1.0 and prev_factor < 1.0)
            if same_dir:
                return "break"
        self._wheel_ts = now
        self._wheel_kind = kind
        self._wheel_factor = factor
        x, y = event_canvas_xy(self.canvas, evt)
        evt.x, evt.y = x, y
        self._zoom(factor, evt)
        return "break"

    def _zoom_at_center(self, factor: float) -> None:
        class _E:
            pass

        e = _E()
        w, h = self._canvas_size()
        e.x = w // 2
        e.y = h // 2
        self._zoom(factor, e)

    def _zoom(self, factor: float, evt) -> None:
        old = float(self.view_zoom)
        new = max(0.2, min(64.0, old * float(factor)))
        if abs(new - old) < 1e-12:
            return
        x = float(getattr(evt, "x", 0) or 0)
        y = float(getattr(evt, "y", 0) or 0)
        self.view_zoom = new
        k = new / old
        self.pan[0] = x - (x - self.pan[0]) * k
        self.pan[1] = y - (y - self.pan[1]) * k
        try:
            self.zoom_lbl.config(text=f"{int(self.view_zoom * 160)}:1")
        except tk.TclError:
            pass
        now = time.perf_counter()
        if now - getattr(self, "_live_blit_ts", 0) >= 0.016:
            self._blit_board(hires=False)
            self._live_blit_ts = now
            self._sync_cross()
        if self._zoom_job is not None:
            try:
                self.root.after_cancel(self._zoom_job)
            except tk.TclError:
                pass
        try:
            self._zoom_job = self.root.after(80, self._apply_zoom)
        except tk.TclError:
            self._apply_zoom()

    def _apply_zoom(self) -> None:
        self._zoom_job = None
        self._cancel_crisp()
        self._blit_board(hires=self.view_zoom > 1.05)
        self._redraw_labels()
        self._redraw_boxes()
        self._draw_compass()
        self._sync_cross()

    def refresh_status(self) -> None:
        rows = self.placements()
        extracted = getattr(self, "_extracted", None)
        if extracted is not None:
            rows = [p for i, p in enumerate(rows) if i in extracted]
            self.count_lbl.config(text=f" {len(rows)} ")
        else:
            named = sum(1 for p in rows if p.refdes)
            self.count_lbl.config(text=f" {named} ")
        self.root.title(f"{APP_TITLE}")
        if hasattr(self, "layer_lbl"):
            self.layer_lbl.config(text=self._layer_caption())
        self.refresh_demo_status()

    def export_dialog(self) -> None:
        if not self.placements():
            self._flash_hud("请先抓取坐标或识别")
            return
        dlg = ExportDialog(self)
        if not dlg.side:
            return
        folder = filedialog.askdirectory(
            title="导出到文件夹",
            parent=self.root,
            initialdir=str(Path.cwd()),
        )
        if not folder:
            return
        stem = Path(self.files[0]).parent.name if self.files else "export"
        stem = f"{stem}_{dlg.side}"
        out = Path(folder)
        write_csv(self.placements(), out / f"{stem}.csv")
        write_xlsx(self.placements(), out / f"{stem}.xlsx")
        silk = self.result.silk if self.result else []
        paste = (self.result.paste if self.result else []) or (
            self.result.pads if self.result else []
        )
        write_pdf_map(silk, paste, self.placements(), out / f"{stem}_位号图.pdf")
        self._flash_hud("已导出 CSV / Excel / 位号图 PDF")

    def run(self) -> None:
        self.root.mainloop()


    def _build_array_panel(self) -> None:
        self._arr_ox = tk.StringVar(value="0")
        self._arr_oy = tk.StringVar(value="0")
        self._arr_r = tk.StringVar(value="0")
        self._arr_px = tk.StringVar(value="0")
        self._arr_py = tk.StringVar(value="0")
        self._arr_nx = tk.StringVar(value="1")
        self._arr_ny = tk.StringVar(value="1")
        box = tk.Frame(self.root, bg="#1a1a1a", bd=1, relief=tk.GROOVE)
        self._arr_box = box
        if not getattr(self, "_arr_hidden", True):
            box.place(relx=1.0, rely=1.0, x=-10, y=-48, anchor="se")
        tk.Label(box, text="拼板阵列", fg="#ffe14a", bg="#1a1a1a", font=FONT_UI).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=4, pady=2
        )
        rows = (
            ("偏移X", self._arr_ox),
            ("偏移Y", self._arr_oy),
            ("角度R", self._arr_r),
            ("间距X", self._arr_px),
            ("间距Y", self._arr_py),
            ("数量X", self._arr_nx),
            ("数量Y", self._arr_ny),
        )
        for i, (lab, var) in enumerate(rows, start=1):
            tk.Label(box, text=lab, fg="#ddd", bg="#1a1a1a", font=FONT_UI).grid(row=i, column=0, sticky="e")
            tk.Entry(box, textvariable=var, width=8, font=FONT_MONO).grid(row=i, column=1, padx=4, pady=1)
        tk.Button(box, text="方法1 确认扩展", font=FONT_UI, command=self._confirm_extend).grid(
            row=len(rows) + 1, column=0, pady=4
        )
        tk.Button(box, text="方法2 块复制", font=FONT_UI, command=self._confirm_block_copy).grid(
            row=len(rows) + 1, column=1, pady=4
        )
        tk.Button(box, text='隐藏阵列', font=FONT_UI, command=self.toggle_array_panel).grid(
            row=len(rows) + 2, column=0, columnspan=2, pady=2
        )
        tk.Button(box, text="从拼块填入", font=FONT_UI, command=self.fill_array_from_tiles).grid(
            row=len(rows) + 3, column=0, columnspan=2, pady=2
        )
        self._build_mark_table(box)

    def _confirm_extend(self) -> None:
        if self.result is None or not self.result.placements:
            return
        def f(var, cast=float):
            try:
                return cast(var.get())
            except (TypeError, ValueError):
                return cast(0)
        spec = PanelSpec(
            offset_x=f(self._arr_ox),
            offset_y=f(self._arr_oy),
            angle=f(self._arr_r),
            pitch_x=f(self._arr_px),
            pitch_y=f(self._arr_py),
            count_x=max(1, int(f(self._arr_nx, float) or 1)),
            count_y=max(1, int(f(self._arr_ny, float) or 1)),
        )
        before = len(self.result.placements)
        self.result.placements = extend_array(self.result.placements, spec)
        n = len(self.result.placements) - before
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"已扩展 {n}")

    def _array_spec(self):
        def f(var, cast=float):
            try:
                return cast(var.get())
            except (TypeError, ValueError):
                return cast(0)
        return PanelSpec(
            offset_x=f(self._arr_ox),
            offset_y=f(self._arr_oy),
            angle=f(self._arr_r),
            pitch_x=f(self._arr_px),
            pitch_y=f(self._arr_py),
            count_x=max(1, int(f(self._arr_nx, float) or 1)),
            count_y=max(1, int(f(self._arr_ny, float) or 1)),
        )

    def _confirm_block_copy(self) -> None:
        if self.result is None or not self._boxed:
            return
        spec = self._array_spec()
        if spec.count_x * spec.count_y <= 1:
            return
        subset = [self.result.placements[i] for i in self._boxed if 0 <= i < len(self.result.placements)]
        extra = extend_array(subset, spec)
        added = extra[len(subset):]
        self.result.placements.extend(added)
        self.refresh_status()
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"已块复制 {len(added)}")

    def _delete_boxed(self) -> None:
        if self.result is None or not self._boxed:
            return
        n = len(self._boxed)
        drop = set(self._boxed)
        self.result.placements = [
            p for i, p in enumerate(self.result.placements) if i not in drop
        ]
        self._clear_boxed()
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("删除选中元件{0}个".format(n))

    def _nudge_angle(self, delta: float) -> None:
        if self.result is None:
            return
        idxs = self._selected_indices()
        if not idxs:
            i = self._nearest_index(*self._canvas_to_mm(*getattr(self, "cross", (0, 0))))
            if i is not None:
                idxs = [i]
        if not idxs:
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("没有元件")
            return
        self._pad_undo.append(self._snapshot_placements())
        geom = abs(abs(delta) % 180 - 90) < 1e-6
        for i in idxs:
            item = self.result.placements[i]
            if geom:
                rotate_item(item, delta)
            else:
                item.rotation = (item.rotation + delta) % 360
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()


def launch(samples_root: str | Path = ".", *, home: bool = True) -> None:
    if home:
        from .home import launch_home
        launch_home(Path(samples_root))
        return
    from .winforms_host import launch_winforms
    if launch_winforms(Path(samples_root)):
        return
    import sys
    if sys.platform == "win32" and os.environ.get("GERBER_OCR_TK") != "1":
        raise SystemExit("缺少 GerberOcr.Desktop.exe")
    CadApp(Path(samples_root)).run()
