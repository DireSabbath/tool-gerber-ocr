"""独立程序窗口：Gerber 查看与丝印位号 OCR 校正。"""

from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox
from pathlib import Path

import numpy as np
from PIL import Image, ImageTk

from .export import write_csv, write_pdf_map, write_xlsx
from .fonts import mono_font, ui_font
from .gerber import content_bounds
from .pipeline import PipelineResult, collect_gerbers, run_pipeline
from .render import mm_to_px, rasterize_layers

APP_TITLE = "Gerber 位号识别"
APP_TITLE_SHORT = "Gerber 位号识别"
PAD_COLOR = (210, 32, 120)
SILK_COLOR = (248, 248, 255)
BG = (0, 0, 0)
HUD_BG = "#000000"
BTN_BG = "#e8e8e8"
BTN_FG = "#111111"
YELLOW = "#f2e14a"
FONT_UI = ui_font(10)
FONT_MONO = mono_font(10)
FONT_BTN = ui_font(10)


def _cad_image(
    silk,
    paste,
    dpi: int = 200,
    pad_color=PAD_COLOR,
    silk_color=SILK_COLOR,
) -> tuple[Image.Image, tuple, float]:
    layers = list(paste or []) + list(silk or [])
    if not layers:
        img = Image.new("RGB", (8, 8), BG)
        return img, (0, 0, 0, 0), dpi / 25.4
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
    rgb = np.zeros((s.shape[0], s.shape[1], 3), dtype=np.uint8)
    rgb[p > 20] = tuple(pad_color)
    rgb[s > 20] = tuple(silk_color)
    mix = tuple(int((a + b) / 2) for a, b in zip(pad_color, silk_color))
    rgb[(p > 20) & (s > 20)] = mix
    return Image.fromarray(rgb, "RGB"), origin, ppm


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

    def __init__(self, app: "CadApp"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("文件导入")
        self.win.geometry("760x480")
        self.win.transient(app.root)
        self.win.grab_set()
        self.folder = Path(app.samples_root)
        self.choice: list[str] | None = None

        body = tk.Frame(self.win)
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        left = tk.Frame(body)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        top = tk.Frame(left)
        top.pack(fill=tk.X)
        tk.Label(top, text="查找范围:", font=FONT_UI).pack(side=tk.LEFT)
        self.path_var = tk.StringVar(value=str(self.folder))
        tk.Entry(top, textvariable=self.path_var, font=FONT_MONO).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=4
        )
        _btn(top, "浏览", self._browse).pack(side=tk.LEFT)

        self.listbox = tk.Listbox(left, font=FONT_MONO, selectmode=tk.EXTENDED)
        self.listbox.pack(fill=tk.BOTH, expand=True, pady=6)
        self.listbox.bind("<Double-Button-1>", lambda e: self._ok())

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

        self._refresh()
        self.win.wait_window()

    def _browse(self) -> None:
        d = filedialog.askdirectory(initialdir=str(self.folder), parent=self.win)
        if d:
            self.folder = Path(d)
            self.path_var.set(str(self.folder))
            self._refresh()

    def _refresh(self) -> None:
        self.listbox.delete(0, tk.END)
        self.listbox.insert(tk.END, "..")
        try:
            entries = sorted(self.folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except OSError:
            return
        for p in entries:
            if p.is_dir():
                self.listbox.insert(tk.END, f"[DIR] {p.name}")
            elif p.suffix.lower() in {
                ".gbr", ".gbx", ".gto", ".gtl", ".gts", ".gko", ".gtp", ".gbl", ".gbs", ".pho", ".ger",
            } or p.suffix == "":
                self.listbox.insert(tk.END, p.name)

    def _ok(self) -> None:
        sel = list(self.listbox.curselection())
        folder = Path(self.path_var.get() or self.folder)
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
            files = [str(folder / self.listbox.get(i)) for i in sel if not str(self.listbox.get(i)).startswith("[DIR]")]
            if files:
                # 选中一个 Gerber 时加载同目录全部层
                self.choice = collect_gerbers(folder) or files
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


class OcrCorrectionWindow:
    """位号OCR实时校正：左放大、右列表、F1/F2。"""

    def __init__(self, app: "CadApp"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("位号OCR实时校正")
        self.win.geometry("920x560")
        self.win.configure(bg="#f0f0f0")
        self.win.transient(app.root)
        self.idx = 0
        self.photo = None

        body = tk.Frame(self.win, bg="#f0f0f0")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.view = tk.Canvas(body, bg="black", width=640, height=420, highlightthickness=1, cursor="none")
        self.view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        right = tk.Frame(body, bg="#f0f0f0", width=220)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)
        self.listbox = tk.Listbox(right, font=("Consolas", 11), width=18, bg="white")
        self.listbox.pack(fill=tk.BOTH, expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        bar = tk.Frame(self.win, bg="#f0f0f0")
        bar.pack(fill=tk.X, padx=8, pady=4)
        tk.Label(bar, text="位号:", bg="#f0f0f0", font=FONT_UI).pack(side=tk.LEFT)
        self.var = tk.StringVar()
        self.entry = tk.Entry(bar, textvariable=self.var, width=12, font=("Consolas", 12))
        self.entry.pack(side=tk.LEFT, padx=4)
        self.entry.bind("<Return>", lambda e: self._commit())
        self.auto = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar,
            text="自动标注",
            variable=self.auto,
            bg="#f0f0f0",
            font=FONT_UI,
            command=lambda: self.app._draw_overlay(),
        ).pack(side=tk.LEFT, padx=8)

        nav = tk.Frame(self.win, bg="#f0f0f0")
        nav.pack(fill=tk.X, padx=8, pady=(0, 8))
        _btn(nav, "上一个(F1)", self.prev, width=16).pack(side=tk.LEFT, padx=4, expand=True, fill=tk.X)
        _btn(nav, "下一个(F2)", self.next, width=16).pack(side=tk.LEFT, padx=4, expand=True, fill=tk.X)

        self.win.bind("<F1>", lambda e: self.prev())
        self.win.bind("<F2>", lambda e: self.next())
        self.win.bind("<Prior>", lambda e: self.prev())
        self.win.bind("<Next>", lambda e: self.next())
        self.reload()

    def reload(self) -> None:
        self.listbox.delete(0, tk.END)
        for p in self.app.placements():
            self.listbox.insert(tk.END, p.refdes or "?")
        if self.app.placements():
            self.show(min(self.idx, len(self.app.placements()) - 1))

    def show(self, i: int) -> None:
        rows = self.app.placements()
        if not rows:
            return
        self.idx = max(0, min(i, len(rows) - 1))
        item = rows[self.idx]
        self.var.set(item.refdes)
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(self.idx)
        self.listbox.see(self.idx)
        self._draw_zoom(item)
        self.app.highlight(item.x, item.y)

    def _draw_zoom(self, item) -> None:
        img = self.app.board_image
        origin, ppm = self.app.origin, self.app.ppm
        if img is None:
            return
        h = img.height
        cx, cy = mm_to_px(item.x, item.y, origin, ppm, h)
        r = max(80, int(8.0 * ppm))
        x0, y0 = int(cx - r), int(cy - r)
        x1, y1 = int(cx + r), int(cy + r)
        crop = img.crop((x0, y0, x1, y1)).resize((640, 420), Image.NEAREST)
        self.photo = ImageTk.PhotoImage(crop)
        self.view.delete("all")
        self.view.create_image(0, 0, anchor="nw", image=self.photo)
        self.view.create_line(0, 210, 640, 210, fill="#ffffff")
        self.view.create_line(320, 0, 320, 420, fill="#ffffff")
        span = max(float(item.width or 0), float(item.height or 0), 0.8)
        scale = 640.0 / max(2 * r, 1)
        bw = max(18, min(200, span * ppm * scale * 0.55))
        bh = max(14, min(160, min(item.width, item.height) * ppm * scale * 0.55 if min(item.width, item.height) > 0 else bw * 0.6))
        if item.width >= item.height:
            rw, rh = bw, bh
        else:
            rw, rh = bh, bw
        self.view.create_rectangle(
            320 - rw, 210 - rh, 320 + rw, 210 + rh, outline="#ff4040", width=2
        )
        self.view.create_text(
            628,
            408,
            text=f"{int(self.app.view_zoom * 160)}:{self.idx + 1}",
            fill="white",
            anchor="se",
            font=FONT_MONO,
        )

    def _on_select(self, _evt=None) -> None:
        sel = self.listbox.curselection()
        if sel:
            self.show(int(sel[0]))

    def _commit(self) -> None:
        rows = self.app.placements()
        if not rows:
            return
        rows[self.idx].refdes = self.var.get().strip().upper()
        rows[self.idx].match = "手工校正"
        self.listbox.delete(self.idx)
        self.listbox.insert(self.idx, rows[self.idx].refdes)
        self.app.refresh_status()

    def prev(self) -> None:
        self._commit()
        self.show(self.idx - 1)

    def next(self) -> None:
        self._commit()
        self.show(self.idx + 1)


class CadApp:
    def __init__(self, samples_root: Path):
        self.samples_root = Path(samples_root)
        self.result: PipelineResult | None = None
        self.board_image: Image.Image | None = None
        self.origin = (0.0, 0.0, 0.0, 0.0)
        self.ppm = 1.0
        self.tk_board = None
        self.view_zoom = 1.0
        self.pan = [80, 90]
        self.cross = (200, 200)
        self.hl = None
        self.negative = False
        self.show_markers = False
        self.ocr_dlg: OcrCorrectionWindow | None = None
        self.files: list[str] = []
        self.layer_name = "(未打开)"
        self.pad_rgb = PAD_COLOR
        self.silk_rgb = SILK_COLOR
        self.marker_color = "#e8c44a"
        self.auto_label = True

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")
        self.root.minsize(960, 600)
        self.root.configure(bg="#000000")

        self.canvas = tk.Canvas(self.root, bg="#000000", highlightthickness=0, cursor="none")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Motion>", self._on_move)
        self.canvas.bind("<ButtonPress-1>", self._on_click)
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.bind("<ButtonPress-3>", self._pan_start)
        self.canvas.bind("<B3-Motion>", self._pan_move)
        self.canvas.bind("<MouseWheel>", self._on_wheel)
        self.canvas.bind("<Button-4>", lambda e: self._zoom(1.12, e))
        self.canvas.bind("<Button-5>", lambda e: self._zoom(1 / 1.12, e))
        self.canvas.bind("<Configure>", lambda e: self._draw_overlay())
        self.root.bind("<F1>", lambda e: self.ocr_dlg.prev() if self.ocr_dlg else None)
        self.root.bind("<F2>", lambda e: self.ocr_dlg.next() if self.ocr_dlg else None)
        self.root.bind("<Control-o>", lambda e: self.open_import())
        self.root.bind("<Control-e>", lambda e: self.export_dialog())

        self._build_hud()
        self._drag = None
        self._try_autoload()

    def _build_hud(self) -> None:
        self.hud = tk.Frame(self.root, bg=HUD_BG)
        self.hud.place(x=6, y=4)
        self.hud.lift()

        cluster = tk.Frame(self.hud, bg=HUD_BG)
        cluster.pack(side=tk.LEFT, anchor="n")
        actions = tk.Frame(self.hud, bg=HUD_BG)
        actions.pack(side=tk.LEFT, anchor="n", padx=(10, 0))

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
            row0, text=" 0 ", fg="#eee", bg="#111", font=FONT_MONO, width=4,
            highlightbackground="#fff", highlightthickness=1,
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
            ("marker", "#e8c44a"),
            ("silk", "#f0f0f0"),
            ("accent", "#40c0e8"),
        ):
            sw = tk.Label(row2, text="  ", bg=color, width=2, relief=tk.RAISED, bd=1, cursor="hand2")
            sw.pack(side=tk.LEFT, padx=2)
            sw.bind("<Button-1>", lambda e, r=role: self._pick_color(r))
            self._swatches.append((role, sw))

        row3 = tk.Frame(cluster, bg=HUD_BG)
        row3.pack(anchor="w", pady=(4, 0))
        self.layer_lbl = tk.Label(
            row3, text=self.layer_name, fg="#f4f4f4", bg="#111111", font=FONT_MONO, padx=6
        )
        self.layer_lbl.pack(side=tk.LEFT)

        for text, cmd in (
            ("打开", self.open_import),
            ("抓坐标", self.grab_coords),
            ("识别", self.recognize),
            ("导出", self.export_dialog),
        ):
            _btn(actions, text, cmd, width=8, pady=2).pack(pady=2, anchor="w")

    def placements(self):
        return [] if self.result is None else self.result.placements

    def _try_autoload(self) -> None:
        for name in ("DS2L02196A", "111"):
            p = self.samples_root / name
            if p.is_dir() and collect_gerbers(p):
                self.files = collect_gerbers(p)
                self.layer_name = name
                self.layer_lbl.config(text=name)
                self._render_layers(do_ocr=False)
                return

    def _menu_file(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, font=FONT_UI)
        menu.add_command(label="打开文件", command=self.open_import)
        menu.add_command(label="打开文件夹", command=self.open_folder)
        samples = [
            p
            for p in sorted(self.samples_root.iterdir())
            if p.is_dir() and collect_gerbers(p)
        ]
        if samples:
            sm = tk.Menu(menu, tearoff=0, font=FONT_UI)
            for p in samples:
                sm.add_command(label=p.name, command=lambda d=p: self._load_dir(d))
            menu.add_cascade(label="示例工程", menu=sm)
        menu.add_separator()
        menu.add_command(label="退出", command=self.root.destroy)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _menu_mode(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, font=FONT_UI)
        menu.add_command(label="十字光标抓坐标", command=lambda: None)
        menu.add_command(label="位号OCR实时校正", command=self.recognize)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def open_import(self) -> None:
        dlg = ImportDialog(self)
        if dlg.choice:
            self.files = dlg.choice
            self.layer_name = Path(self.files[0]).parent.name
            self.layer_lbl.config(text=self.layer_name)
            self._render_layers(do_ocr=False)

    def open_folder(self) -> None:
        d = filedialog.askdirectory(
            initialdir=str(self.samples_root), title="文件导入", parent=self.root
        )
        if d:
            self._load_dir(Path(d))

    def _load_dir(self, folder: Path) -> None:
        self.files = collect_gerbers(folder)
        if not self.files:
            messagebox.showerror(APP_TITLE_SHORT, "未找到 Gerber 文件")
            return
        self.layer_name = folder.name
        self.layer_lbl.config(text=folder.name)
        self._render_layers(do_ocr=False)

    def _set_polarity(self, negative: bool) -> None:
        self.negative = negative
        self._sync_polarity_ui()
        if self.board_image is not None:
            self._blit()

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
            self._draw_overlay()

    def _recolor(self) -> None:
        if self.result is None:
            return
        img, origin, ppm = _cad_image(
            self.result.silk,
            self.result.paste or self.result.pads,
            dpi=180,
            pad_color=self.pad_rgb,
            silk_color=self.silk_rgb,
        )
        self.board_image, self.origin, self.ppm = img, origin, ppm
        self._blit()

    def _toggle_markers(self) -> None:
        self.show_markers = not self.show_markers
        self._draw_overlay()

    def grab_coords(self) -> None:
        if not self.files:
            self.open_import()
            if not self.files:
                return
        self._render_layers(do_ocr=False)
        self.show_markers = True
        n = len(self.placements())
        self.count_lbl.config(text=f" {n} ")
        self._draw_overlay()

    def recognize(self) -> None:
        if not self.files:
            self.open_import()
            if not self.files:
                return
        self.root.config(cursor="watch")
        self.root.update()
        try:
            self._render_layers(do_ocr=True)
        except Exception as exc:
            messagebox.showerror(APP_TITLE_SHORT, str(exc))
            return
        finally:
            self.root.config(cursor="")
        self.show_markers = True
        self.count_lbl.config(text=f" {len(self.placements())} ")
        if self.ocr_dlg is None or not self.ocr_dlg.win.winfo_exists():
            self.ocr_dlg = OcrCorrectionWindow(self)
        else:
            self.ocr_dlg.reload()
        self.ocr_dlg.win.lift()

    def _render_layers(self, *, do_ocr: bool) -> None:
        self.result = run_pipeline(self.files, do_ocr=do_ocr, roi_ocr=do_ocr)
        silk, paste = self.result.silk, self.result.paste
        img, origin, ppm = _cad_image(
            silk,
            paste or self.result.pads,
            dpi=180,
            pad_color=self.pad_rgb,
            silk_color=self.silk_rgb,
        )
        self.board_image, self.origin, self.ppm = img, origin, ppm
        self.view_zoom = 1.0
        self.pan = [90, 100]
        self._blit()
        self.refresh_status()

    def _shown(self) -> Image.Image:
        img = self.board_image
        if img is None:
            return Image.new("RGB", (8, 8), BG)
        if self.negative:
            arr = 255 - np.array(img)
            img = Image.fromarray(arr)
        if abs(self.view_zoom - 1.0) < 0.01:
            return img
        w = max(8, int(img.width * self.view_zoom))
        h = max(8, int(img.height * self.view_zoom))
        return img.resize((w, h), Image.NEAREST)

    def _blit(self) -> None:
        if self.board_image is None:
            return
        shown = self._shown()
        self.tk_board = ImageTk.PhotoImage(shown)
        self.canvas.delete("board")
        self.canvas.create_image(
            self.pan[0], self.pan[1], anchor="nw", image=self.tk_board, tags="board"
        )
        self.canvas.tag_lower("board")
        # 板框
        w, h = shown.width, shown.height
        self.canvas.delete("frame")
        self.canvas.create_rectangle(
            self.pan[0],
            self.pan[1],
            self.pan[0] + w,
            self.pan[1] + h,
            outline="#ffffff",
            dash=(6, 4),
            tags="frame",
        )
        self.zoom_lbl.config(text=f"{int(self.view_zoom * 160)}:1")
        self._draw_overlay()
        self.hud.lift()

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

    def _on_move(self, evt) -> None:
        self.cross = (evt.x, evt.y)
        x, y = self._canvas_to_mm(evt.x, evt.y)
        self.coord_lbl.config(text=f"({x:.2f}, {y:.2f})")
        self._draw_overlay()

    def _draw_overlay(self) -> None:
        self.canvas.delete("cross")
        self.canvas.delete("markers")
        self.canvas.delete("compass")
        x, y = self.cross
        w = max(self.canvas.winfo_width(), 2)
        h = max(self.canvas.winfo_height(), 2)
        self.canvas.create_line(0, y, w, y, fill="#ffffff", tags="cross")
        self.canvas.create_line(x, 0, x, h, fill="#ffffff", tags="cross")
        self.canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill="#ff3030", outline="", tags="cross")
        if self.hl:
            hx, hy = self._mm_to_canvas(*self.hl)
            r = 12
            self.canvas.create_rectangle(
                hx - r, hy - r, hx + r, hy + r, outline="#ff4040", width=2, tags="cross"
            )
        auto = self.auto_label
        if self.ocr_dlg is not None:
            try:
                if self.ocr_dlg.win.winfo_exists():
                    auto = bool(self.ocr_dlg.auto.get())
            except tk.TclError:
                pass
        if self.show_markers:
            for p in self.placements():
                mx, my = self._mm_to_canvas(p.x, p.y)
                self.canvas.create_rectangle(
                    mx - 2, my - 2, mx + 2, my + 2, fill=self.marker_color, outline="", tags="markers"
                )
                if auto and p.refdes:
                    self.canvas.create_text(
                        mx + 6,
                        my - 8,
                        text=p.refdes,
                        fill="#ffff88",
                        anchor="sw",
                        font=ui_font(8),
                        tags="markers",
                    )
        cx, cy = w // 2, h - 48
        self.canvas.create_line(cx - 36, cy, cx + 36, cy, fill="#ffffff", tags="compass")
        self.canvas.create_line(cx, cy - 28, cx, cy + 28, fill="#ffffff", tags="compass")
        self.canvas.create_text(cx + 44, cy, text="x+", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx - 44, cy, text="x-", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx, cy - 36, text="y+", fill="#ffffff", font=FONT_MONO, tags="compass")
        self.canvas.create_text(cx, cy + 36, text="y-", fill="#ffffff", font=FONT_MONO, tags="compass")

    def highlight(self, x: float, y: float) -> None:
        self.hl = (x, y)
        cx, cy = self._mm_to_canvas(x, y)
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        self.pan[0] += w / 2 - cx
        self.pan[1] += h / 2 - cy
        self._blit()

    def _on_click(self, evt) -> None:
        if not self.placements():
            return
        x, y = self._canvas_to_mm(evt.x, evt.y)
        best_i, best_d = 0, 1e9
        for i, p in enumerate(self.placements()):
            d = (p.x - x) ** 2 + (p.y - y) ** 2
            if d < best_d:
                best_i, best_d = i, d
        if self.ocr_dlg is None or not self.ocr_dlg.win.winfo_exists():
            self.ocr_dlg = OcrCorrectionWindow(self)
        self.ocr_dlg.show(best_i)

    def _pan_start(self, evt) -> None:
        self._drag = (evt.x, evt.y, self.pan[0], self.pan[1])

    def _pan_move(self, evt) -> None:
        if not self._drag:
            return
        x0, y0, px, py = self._drag
        self.pan[0] = px + (evt.x - x0)
        self.pan[1] = py + (evt.y - y0)
        self._blit()

    def _on_wheel(self, evt) -> None:
        factor = 1.12 if evt.delta > 0 else 1 / 1.12
        self._zoom(factor, evt)

    def _zoom(self, factor: float, evt) -> None:
        old = self.view_zoom
        self.view_zoom = max(0.2, min(8.0, self.view_zoom * factor))
        self.pan[0] = evt.x - (evt.x - self.pan[0]) * (self.view_zoom / old)
        self.pan[1] = evt.y - (evt.y - self.pan[1]) * (self.view_zoom / old)
        self._blit()

    def refresh_status(self) -> None:
        n = len(self.placements())
        named = sum(1 for p in self.placements() if p.refdes)
        self.count_lbl.config(text=f" {named} ")
        self.root.title(f"{APP_TITLE}")

    def export_dialog(self) -> None:
        if not self.placements():
            messagebox.showwarning(APP_TITLE_SHORT, "请先抓取坐标或识别")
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
        messagebox.showinfo(APP_TITLE_SHORT, f"已导出 CSV / Excel / 位号图 PDF\n{out}")

    def run(self) -> None:
        self.root.mainloop()


def launch(samples_root: str | Path = ".") -> None:
    CadApp(Path(samples_root)).run()
