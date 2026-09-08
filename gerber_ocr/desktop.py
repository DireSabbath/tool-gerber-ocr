"""????????????? cad?bom ? Gerber ?? + ?? OCR ???"""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from pathlib import Path

import numpy as np
from PIL import Image, ImageTk

from .export import write_csv, write_pdf_map, write_xlsx
from .gerber import content_bounds, union_bounds
from .pipeline import PipelineResult, collect_gerbers, run_pipeline
from .render import mm_to_px, rasterize_layers

APP_TITLE = "cad?bom???"
PAD_COLOR = (224, 48, 96)
SILK_COLOR = (240, 240, 255)
BG = (0, 0, 0)


def _cad_image(silk, paste, dpi: int = 200) -> tuple[Image.Image, tuple, float]:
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
    rgb[p > 20] = PAD_COLOR
    rgb[s > 20] = SILK_COLOR
    rgb[(p > 20) & (s > 20)] = (180, 90, 160)
    return Image.fromarray(rgb, "RGB"), origin, ppm


class OcrCorrectionWindow:
    """???????OCR????????????????F1/F2?"""

    def __init__(self, app: "CadApp"):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("??OCR????")
        self.win.geometry("920x560")
        self.win.configure(bg="#d4d4d4")
        self.win.transient(app.root)
        self.idx = 0
        self.photo = None

        body = tk.Frame(self.win, bg="#d4d4d4")
        body.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.view = tk.Canvas(body, bg="black", width=640, height=420, highlightthickness=1)
        self.view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        right = tk.Frame(body, bg="#d4d4d4", width=220)
        right.pack(side=tk.RIGHT, fill=tk.Y)
        right.pack_propagate(False)
        tk.Label(right, text="?????", bg="#d4d4d4").pack(anchor="w")
        self.listbox = tk.Listbox(right, font=("Consolas", 11), width=18)
        self.listbox.pack(fill=tk.BOTH, expand=True)
        self.listbox.bind("<<ListboxSelect>>", self._on_select)

        bar = tk.Frame(self.win, bg="#d4d4d4")
        bar.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(bar, text="??:", bg="#d4d4d4").pack(side=tk.LEFT)
        self.var = tk.StringVar()
        self.entry = tk.Entry(bar, textvariable=self.var, width=12, font=("Consolas", 12))
        self.entry.pack(side=tk.LEFT, padx=4)
        self.entry.bind("<Return>", lambda e: self._commit())
        self.auto = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="????", variable=self.auto, bg="#d4d4d4").pack(
            side=tk.LEFT, padx=8
        )
        tk.Button(bar, text="???(F1)", command=self.prev, width=12).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="???(F2)", command=self.next, width=12).pack(side=tk.LEFT, padx=4)
        self.status = tk.Label(bar, text="", bg="#d4d4d4")
        self.status.pack(side=tk.RIGHT)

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
        self.status.config(text=f"{self.idx + 1}/{len(rows)}")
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
        self.view.create_rectangle(2, 2, 638, 418, outline="white")
        self.view.create_text(
            620,
            400,
            text=f"{int(self.app.view_zoom * 100)}:{self.idx + 1}",
            fill="white",
            anchor="se",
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
        rows[self.idx].match = "????"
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
        self.pan = [20, 70]
        self.cross = (0, 0)
        self.hl = None
        self.negative = False
        self.ocr_dlg: OcrCorrectionWindow | None = None
        self.files: list[str] = []

        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")
        self.root.minsize(960, 600)
        self.root.configure(bg="#000000")

        top = tk.Frame(self.root, bg="#2b2b2b")
        top.pack(fill=tk.X)
        self.coord_lbl = tk.Label(
            top, text="(0.00, 0.00)", fg="#f2f2f2", bg="#2b2b2b", font=("Consolas", 11)
        )
        self.coord_lbl.pack(side=tk.LEFT, padx=8)
        self.zoom_lbl = tk.Label(
            top, text="100:1", fg="#f2f2f2", bg="#2b2b2b", font=("Consolas", 11)
        )
        self.zoom_lbl.pack(side=tk.LEFT)
        self.count_lbl = tk.Label(
            top, text=" 0 ", fg="#111", bg="#e8c44a", font=("Consolas", 10), width=4
        )
        self.count_lbl.pack(side=tk.LEFT, padx=6)

        for text, cmd in (
            ("??", self._menu_file),
            ("??", lambda: self._set_polarity(False)),
            ("??", lambda: self._set_polarity(True)),
            ("??", self._menu_mode),
        ):
            tk.Button(
                top, text=text, command=cmd, relief=tk.GROOVE, padx=10, pady=1
            ).pack(side=tk.LEFT, padx=2, pady=4)

        tk.Label(top, text="???", fg="#ddd", bg="#2b2b2b").pack(side=tk.LEFT, padx=8)
        self.layer_lbl = tk.Label(top, text="(???)", fg="#9cf", bg="#2b2b2b")
        self.layer_lbl.pack(side=tk.LEFT)
        for c in ("#c04060", "#e8c44a", "#f0f0f0"):
            tk.Label(top, text="  ", bg=c, width=2).pack(side=tk.LEFT, padx=2)

        tk.Button(top, text="??", command=self.open_folder).pack(side=tk.LEFT, padx=6)
        tk.Button(top, text="???", command=self.grab_coords).pack(side=tk.LEFT)
        tk.Button(top, text="??", command=self.recognize).pack(side=tk.LEFT, padx=4)
        tk.Button(top, text="??", command=self.export_dialog).pack(side=tk.LEFT)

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
        self.root.bind("<F1>", lambda e: self.ocr_dlg.prev() if self.ocr_dlg else None)
        self.root.bind("<F2>", lambda e: self.ocr_dlg.next() if self.ocr_dlg else None)
        self.root.bind("<Control-o>", lambda e: self.open_folder())
        self.root.bind("<Control-e>", lambda e: self.export_dialog())

        self._drag = None
        self._try_autoload()

    def placements(self):
        return [] if self.result is None else self.result.placements

    def _try_autoload(self) -> None:
        for name in ("DS2L02196A", "111"):
            p = self.samples_root / name
            if p.is_dir() and collect_gerbers(p):
                self.files = collect_gerbers(p)
                self.layer_lbl.config(text=name)
                self._render_layers(do_ocr=False)
                return

    def _menu_file(self) -> None:
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="?????…", command=self.open_folder)
        menu.add_command(label="????…", command=self.open_files)
        samples = [
            p
            for p in sorted(self.samples_root.iterdir())
            if p.is_dir() and collect_gerbers(p)
        ]
        if samples:
            sm = tk.Menu(menu, tearoff=0)
            for p in samples:
                sm.add_command(label=p.name, command=lambda d=p: self._load_dir(d))
            menu.add_cascade(label="????", menu=sm)
        menu.add_separator()
        menu.add_command(label="??", command=self.root.destroy)
        menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def _menu_mode(self) -> None:
        messagebox.showinfo(APP_TITLE, "??????????????????? OCR ?????")

    def open_folder(self) -> None:
        d = filedialog.askdirectory(initialdir=str(self.samples_root))
        if d:
            self._load_dir(Path(d))

    def open_files(self) -> None:
        fs = filedialog.askopenfilenames(
            initialdir=str(self.samples_root),
            filetypes=[("Gerber", "*.GBR *.gbr *.gbx *.gto *.gtl *.gts *"), ("??", "*")],
        )
        if fs:
            self.files = list(fs)
            self.layer_lbl.config(text=Path(fs[0]).name)
            self._render_layers(do_ocr=False)

    def _load_dir(self, folder: Path) -> None:
        self.files = collect_gerbers(folder)
        if not self.files:
            messagebox.showerror(APP_TITLE, "??? Gerber ??")
            return
        self.layer_lbl.config(text=folder.name)
        self._render_layers(do_ocr=False)

    def _set_polarity(self, negative: bool) -> None:
        self.negative = negative
        if self.board_image is not None:
            self._blit()

    def grab_coords(self) -> None:
        if not self.files:
            self.open_folder()
            if not self.files:
                return
        self._render_layers(do_ocr=False)
        n = len(self.placements())
        self.count_lbl.config(text=f" {n} ")
        messagebox.showinfo(APP_TITLE, f"??? {n} ?????")

    def recognize(self) -> None:
        if not self.files:
            self.open_folder()
            if not self.files:
                return
        self.root.config(cursor="watch")
        self.root.update()
        try:
            self._render_layers(do_ocr=True)
        except Exception as exc:
            messagebox.showerror(APP_TITLE, str(exc))
            return
        finally:
            self.root.config(cursor="")
        self.count_lbl.config(text=f" {len(self.placements())} ")
        if self.ocr_dlg is None or not self.ocr_dlg.win.winfo_exists():
            self.ocr_dlg = OcrCorrectionWindow(self)
        else:
            self.ocr_dlg.reload()
        self.ocr_dlg.win.lift()

    def _render_layers(self, *, do_ocr: bool) -> None:
        self.result = run_pipeline(self.files, do_ocr=do_ocr, roi_ocr=do_ocr)
        silk, paste = self.result.silk, self.result.paste
        img, origin, ppm = _cad_image(silk, paste or self.result.pads, dpi=180)
        self.board_image, self.origin, self.ppm = img, origin, ppm
        self.view_zoom = 1.0
        self.pan = [20, 70]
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
        self._draw_cross()
        self.zoom_lbl.config(text=f"{int(self.view_zoom * 100)}:1")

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
        self._draw_cross()

    def _draw_cross(self) -> None:
        self.canvas.delete("cross")
        x, y = self.cross
        w = self.canvas.winfo_width()
        h = self.canvas.winfo_height()
        self.canvas.create_line(0, y, w, y, fill="#ffffff", tags="cross")
        self.canvas.create_line(x, 0, x, h, fill="#ffffff", tags="cross")
        if self.hl:
            hx, hy = self._mm_to_canvas(*self.hl)
            r = 10
            self.canvas.create_rectangle(
                hx - r, hy - r, hx + r, hy + r, outline="#ffe14a", width=2, tags="cross"
            )

    def highlight(self, x: float, y: float) -> None:
        self.hl = (x, y)
        cx, cy = self._mm_to_canvas(x, y)
        # ???????????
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
        # ????????
        self.pan[0] = evt.x - (evt.x - self.pan[0]) * (self.view_zoom / old)
        self.pan[1] = evt.y - (evt.y - self.pan[1]) * (self.view_zoom / old)
        self._blit()

    def refresh_status(self) -> None:
        n = len(self.placements())
        named = sum(1 for p in self.placements() if p.refdes)
        self.count_lbl.config(text=f" {named} ")
        self.root.title(f"{APP_TITLE}  ??{n} ???{named}")

    def export_dialog(self) -> None:
        if not self.placements():
            messagebox.showwarning(APP_TITLE, "?????????")
            return
        side = simpledialog.askstring("??", "?????????????!", initialvalue="T")
        if not side:
            return
        folder = filedialog.askdirectory(title="??????")
        if not folder:
            return
        stem = Path(self.files[0]).parent.name if self.files else "export"
        stem = f"{stem}_{side.strip().upper()}"
        out = Path(folder)
        write_csv(self.placements(), out / f"{stem}.csv")
        write_xlsx(self.placements(), out / f"{stem}.xlsx")
        silk = self.result.silk if self.result else []
        paste = (self.result.paste if self.result else []) or (
            self.result.pads if self.result else []
        )
        write_pdf_map(silk, paste, self.placements(), out / f"{stem}_???.pdf")
        messagebox.showinfo(APP_TITLE, f"??? CSV / Excel / ??? PDF\n{out}")

    def run(self) -> None:
        self.root.mainloop()


def launch(samples_root: str | Path = ".") -> None:
    CadApp(Path(samples_root)).run()
