"""启动台：BOM / Yamaha 模板 / Gerber·DXF 处理 / PDF 参数。窗口标题必须是 Gerber 位号识别。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox

from .fonts import ui_font
from .yamaha import (
    backup_directory,
    bom_cad_report,
    merge_cad_bom,
    show_merge_result,
    show_export_list,
    yamaha_bom_lines,
    yamaha_cad_lines,
    parse_table,
    parse_yamaha_fdx,
    ask_cad_bom_continue,
    precheck_bom,
    simplify_bom,
    write_merged_csv,
    write_yamaha_bom,
    write_yamaha_cad,
    write_yamaha_fdx,
)

APP_TITLE = "Gerber 位号识别"
FONT = ui_font(10)


def _btn(parent, text, cmd, **kw):
    opts = dict(bg="#e8e8e8", fg="#111", relief=tk.RAISED, bd=1, font=FONT, command=cmd)
    opts.update(kw)
    return tk.Button(parent, text=text, **opts)


class HomeWindow:
    def __init__(self, samples_root: Path):
        self.samples_root = Path(samples_root)
        self.root = tk.Tk()
        self.root.title(APP_TITLE)
        self.root.geometry("640x440")
        self.root.minsize(560, 400)
        self.bom_path = tk.StringVar()
        self.save_name = tk.StringVar(value="out")
        self.sep = tk.StringVar(value=",")
        self.dash = tk.StringVar(value="-")
        self.font_size = tk.StringVar(value="16")
        self.dpi = tk.StringVar(value="600")
        self.margin = tk.StringVar(value="0.5")
        self.font_color = "#222222"
        self._cad_rows = []
        self._bom_rows = []
        self._dropped = []
        self._status = None
        self._build()

    def _build(self) -> None:
        pad = dict(padx=6, pady=3)
        row = tk.Frame(self.root)
        row.pack(fill=tk.X, **pad)
        _btn(row, "选择BOM文件", self._pick_bom).pack(side=tk.LEFT)
        tk.Entry(row, textvariable=self.bom_path, font=FONT).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=6)

        row = tk.Frame(self.root)
        row.pack(fill=tk.X, **pad)
        tk.Label(row, text="输入要保存的文件名:", font=FONT).pack(side=tk.LEFT)
        tk.Entry(row, textvariable=self.save_name, width=18, font=FONT).pack(side=tk.LEFT, padx=6)
        _btn(row, "点击处理BOM", self._process_bom).pack(side=tk.LEFT)

        drop = tk.Label(
            self.root,
            text="请把csv或Excel格式的cad或bom文件拖进来!",
            bg="#f4f4f4",
            relief=tk.SUNKEN,
            height=3,
            font=FONT,
        )
        drop.pack(fill=tk.X, padx=8, pady=6)
        drop.bind("<Button-1>", lambda e: self._pick_csv())
        self._drop = drop
        from .dnd import bind_file_drop
        bind_file_drop(drop, self._ingest_tables)
        bind_file_drop(self.root, self._ingest_tables)

        row = tk.Frame(self.root)
        row.pack(fill=tk.X, **pad)
        _btn(row, "转化yamahaCAD模板", self._yamaha_cad).pack(side=tk.LEFT, padx=2)
        _btn(row, "转化yamahaBOM模板", self._yamaha_bom).pack(side=tk.LEFT, padx=2)
        _btn(row, "处理Gerber或Dxf", self._open_drawings).pack(side=tk.LEFT, padx=2)

        grid = tk.Frame(self.root)
        grid.pack(fill=tk.X, padx=8, pady=4)
        self._labeled(grid, "位号分隔符:", self.sep, 0, 0)
        self._labeled(grid, "位号缩写符:", self.dash, 1, 0)
        self._labeled(grid, "字体大小:", self.font_size, 0, 2)
        tk.Label(grid, text="字体颜色:", font=FONT).grid(row=1, column=2, sticky="e")
        _btn(grid, "选取", self._pick_color, width=8).grid(row=1, column=3, padx=4)
        self._labeled(grid, "图片DPI:", self.dpi, 0, 4)
        self._labeled(grid, "边距PDF:", self.margin, 1, 4)

        row = tk.Frame(self.root)
        row.pack(fill=tk.X, **pad)
        _btn(row, "合并CAD与BOM", self._merge).pack(side=tk.LEFT, padx=2)
        _btn(row, "处理图纸与坐标", self._open_drawings).pack(side=tk.LEFT, padx=2)
        _btn(row, "简化BOM", self._process_bom).pack(side=tk.LEFT, padx=2)
        _btn(row, "目录备份", self._backup).pack(side=tk.LEFT, padx=2)
        _btn(row, "查看PDF与坐标", self._view_pdf).pack(side=tk.LEFT, padx=2)
        _btn(row, "导入设备库", self._import_fdx).pack(side=tk.LEFT, padx=2)

        self._status = tk.Label(
            self.root,
            text="",
            fg="#333333",
            bg="#f0f0f0",
            font=FONT,
            anchor="w",
            justify="left",
        )
        self._status.pack(fill=tk.X, padx=8, pady=(4, 6))

    def _labeled(self, grid, text, var, r, c):
        tk.Label(grid, text=text, font=FONT).grid(row=r, column=c, sticky="e")
        tk.Entry(grid, textvariable=var, width=8, font=FONT).grid(row=r, column=c + 1, padx=4)

    def _out_dir(self) -> Path:
        d = Path(self.bom_path.get()).parent if self.bom_path.get() else self.samples_root
        if not d.exists():
            d = self.samples_root
        return d

    def _stem(self) -> str:
        return self.save_name.get().strip() or "out"

    def _flash_status(self, msg: str) -> None:
        lbl = getattr(self, "_status", None)
        if lbl is None:
            return
        try:
            lbl.config(text=msg)
            self.root.update_idletasks()
        except tk.TclError:
            pass

    def _pick_bom(self) -> None:
        p = filedialog.askopenfilename(
            parent=self.root,
            title="选择BOM文件",
            filetypes=[("CSV / Excel", "*.csv *.xlsx *.xls"), ("全部", "*.*")],
        )
        if p:
            self.bom_path.set(p)
            self._bom_rows = parse_table(p)
            self._flash_status(f"已载入 {len(self._bom_rows)} 行")

    def _ingest_tables(self, paths) -> None:
        cad_n = bom_n = 0
        last_n = 0
        for raw in paths or []:
            path = Path(str(raw).strip().strip("{}"))
            if not path.is_file():
                continue
            self._dropped.append(str(path))
            rows = parse_table(path)
            last_n = len(rows)
            if any(r.x or r.y for r in rows):
                self._cad_rows = rows
                cad_n = len(rows)
            else:
                self._bom_rows = rows
                self.bom_path.set(str(path))
                bom_n = len(rows)
        if cad_n and bom_n:
            self._flash_status(f"已载入 CAD {cad_n} 行，BOM {bom_n} 行")
        elif last_n:
            self._flash_status(f"已载入 {last_n} 行")
        else:
            self._flash_status("未载入表格")

    def _pick_csv(self) -> None:
        p = filedialog.askopenfilename(
            parent=self.root,
            title="CAD 或 BOM",
            filetypes=[("CSV / Excel", "*.csv *.xlsx *.xls"), ("全部", "*.*")],
        )
        if not p:
            return
        self._ingest_tables([p])

    def _process_bom(self) -> None:
        if not self._bom_rows:
            if self.bom_path.get():
                self._bom_rows = parse_table(self.bom_path.get())
            else:
                self._pick_bom()
        if not self._bom_rows:
            return
        check = precheck_bom(self._bom_rows, sep=self.sep.get() or ",", dash=self.dash.get() or "-")
        msg = (
            f"【BOM】 {check['rows']} 行 | 展开后唯一位号 {check['unique']} 个\n"
            f"{'✓ 无重复位号' if not check['duplicates'] else '⚠ 重复位号 ' + str(len(check['duplicates']))}\n"
            f"{'✓ 数量一致' if not check['mismatch'] else '⚠ 位号/数量不一致 ' + str(len(check['mismatch'])) + ' 行'}"
        )
        if not check["ok"]:
            extra = []
            for item in check["mismatch"][:12]:
                extra.append(f"{item.get('refdes')}: qty={item.get('qty')} expanded={item.get('expanded')}")
            for name in check["duplicates"][:12]:
                extra.append(f"{name} duplicate")
            if not ask_cad_bom_continue(self.root, msg + "\n" + "\n".join(extra)):
                return
        simple = simplify_bom(self._bom_rows, sep=self.sep.get() or ",", dash=self.dash.get() or "-")
        out = write_yamaha_bom(simple, self._out_dir() / f"{self._stem()}_简化BOM.csv", sep=self.sep.get() or ",")
        self._export_win = show_export_list(
            self.root,
            msg,
            yamaha_bom_lines(simple, sep=self.sep.get() or ","),
            extra=f"已简化 BOM\n{out}",
        )

    def _yamaha_cad(self) -> None:
        rows = self._cad_rows
        if not rows:
            self._pick_csv()
            rows = self._cad_rows
        if not rows:
            return
        out = write_yamaha_cad(rows, self._out_dir() / f"{self._stem()}_yamahaCAD.csv")
        fdx = write_yamaha_fdx(rows, self._out_dir() / f"{self._stem()}_yamaha.fdx")
        self._export_win = show_export_list(
            self.root,
            "已写出 Yamaha CAD",
            yamaha_cad_lines(rows),
            extra=f"{out}\n{fdx}",
        )

    def _yamaha_bom(self) -> None:
        rows = self._bom_rows or self._cad_rows
        if not rows:
            self._pick_bom()
            rows = self._bom_rows
        if not rows:
            return
        out = write_yamaha_bom(rows, self._out_dir() / f"{self._stem()}_yamahaBOM.csv", sep=self.sep.get() or ",")
        self._export_win = show_export_list(
            self.root,
            "已写出 Yamaha BOM",
            yamaha_bom_lines(rows, sep=self.sep.get() or ","),
            extra=str(out),
        )

    def _merge(self) -> None:
        if not self._cad_rows:
            self._pick_csv()
        if not self._bom_rows:
            self._pick_bom()
        if not self._cad_rows:
            return
        sep = self.sep.get() or ","
        dash = self.dash.get() or "-"
        report = bom_cad_report(self._cad_rows, self._bom_rows, sep=sep, dash=dash)
        merged = merge_cad_bom(self._cad_rows, self._bom_rows, sep=sep, dash=dash)
        out = write_merged_csv(merged, self._out_dir() / f"{self._stem()}_合并.csv")
        extra = f"已合并 {len(merged)} 条" + "\n" + str(out)
        self._merge_win = show_merge_result(self.root, report, self._cad_rows, extra=extra)

    def _backup(self) -> None:
        d = filedialog.askdirectory(parent=self.root, title="选择要备份的目录", initialdir=str(self.samples_root))
        if not d:
            return
        dest = backup_directory(d)
        self._flash_status(f"已备份到 {dest}")

    def _pick_color(self) -> None:
        rgb, hx = colorchooser.askcolor(title="选取字体颜色", parent=self.root)
        if hx:
            self.font_color = hx

    def _launch_cad(self, *, overlay=None, open_import=False) -> None:
        from .desktop import CadApp

        if overlay is None:
            from .winforms_host import launch_winforms, winforms_argv

            if winforms_argv(self.samples_root):
                self.root.withdraw()
                try:
                    if launch_winforms(self.samples_root):
                        return
                finally:
                    try:
                        if self.root.winfo_exists():
                            self.root.deiconify()
                    except tk.TclError:
                        pass

        prev = getattr(self, "_cad_app", None)
        if prev is not None:
            try:
                if prev.root.winfo_exists():
                    prev.root.destroy()
            except tk.TclError:
                pass
        app = CadApp(self.samples_root, master=self.root)
        self._cad_app = app
        self.root.withdraw()
        try:
            app.root.deiconify()
            app.root.lift()
            app.root.focus_force()
        except tk.TclError:
            pass
        if overlay:
            path = overlay
            app.import_overlay(path)
        if open_import:
            app.open_import()

    def _open_drawings(self) -> None:
        self._launch_cad(open_import=True)

    def _show_common_db(self, parts) -> None:
        prev = getattr(self, "_lib_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except tk.TclError:
                pass
        from .library import open_feeder_catalog, pack_lib_table, save_db
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("920x420")
        tk.Label(win, text="COMMON数据库", font=FONT).pack(anchor="w", padx=8, pady=4)
        tk.Label(win, text=f"已写入 COMMON数据库 {len(parts)} 条", font=FONT).pack(anchor="w", padx=8)
        tk.Label(win, text="双击单元格可改供料器和元件类别", font=FONT).pack(anchor="w", padx=8)

        def _persist(*_a) -> None:
            save_db(list(parts), "common", getattr(self, "_lib_root", None))

        lib_root = getattr(self, "_lib_root", None)
        tree = pack_lib_table(win, parts, on_commit=_persist, lib_root=lib_root)
        win._lib_tree = tree
        bar = tk.Frame(win)
        bar.pack(pady=6)
        tk.Button(bar, text="供料器种类", font=FONT, command=lambda: open_feeder_catalog(win, lib_root)).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="关闭", font=FONT, command=win.destroy).pack(side=tk.LEFT, padx=4)
        self._lib_win = win

    def _import_fdx(self) -> None:
        p = filedialog.askopenfilename(
            parent=self.root,
            title="导入设备库",
            filetypes=[("雅马哈数据库", "*.fdx *.txt *.csv"), ("全部", "*.*")],
        )
        if not p:
            return
        from .library import part_from_fdx_row, upsert_part
        rows = parse_yamaha_fdx(p)
        parts = []
        root = getattr(self, "_lib_root", None)
        for row in rows:
            part = part_from_fdx_row(row)
            upsert_part(part, "common", root)
            parts.append(part)
        self._show_common_db(parts)

    def _view_pdf(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="查看PDF与坐标",
            filetypes=[
                ("PDF / PNG / JPG", "*.pdf *.png *.jpg *.jpeg *.bmp *.tif"),
                ("全部", "*.*"),
            ],
        )
        if not path:
            return
        self._launch_cad(overlay=path)

    def run(self) -> None:
        self.root.mainloop()


def launch_home(samples_root: str | Path = ".") -> None:
    HomeWindow(Path(samples_root)).run()
