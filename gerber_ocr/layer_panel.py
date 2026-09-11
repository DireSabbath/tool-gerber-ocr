"""客户图那种图层列表：坐标层置顶，每个 Gerber 一行，勾选/色块/工具条。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import colorchooser

from .fonts import ui_font
from .view_layers import ViewLayer, color_for_filename

PANEL_BG = "#2c2c2c"
ROW_BG = "#2c2c2c"
ROW_SEL = "#6ea8d4"
TEXT_FG = "#f0f0f0"
ICON_FG = "#e09020"
ICON_BG = "#3a3a3a"
FONT = ui_font(9)


class LayerPanel:
    def __init__(self, app: object, parent=None) -> None:
        self.app = app
        host = parent if parent is not None else app.root
        self.frame = tk.Frame(host, bg=PANEL_BG, bd=0, highlightthickness=0, width=248)
        if parent is not None:
            canvas = getattr(app, "canvas", None)
            if canvas is not None:
                self.frame.pack(side=tk.LEFT, fill=tk.Y, before=canvas)
            else:
                self.frame.pack(side=tk.LEFT, fill=tk.Y)
            self.frame.pack_propagate(False)
        else:
            self.frame.place(x=6, y=156)
        bar = tk.Frame(self.frame, bg=PANEL_BG)
        bar.pack(fill=tk.X, padx=4, pady=3)
        tools = (
            ("H", "全部隐藏", self._hide_all),
            ("S", "全部显示", self._show_all),
            ("+", "添加层", self._add),
            ("-", "移除层", self._remove),
            ("R", "刷新", self._refresh),
            ("M", "镜像", self._mirror),
            ("^", "上移", lambda: self._move(-1)),
            ("v", "下移", lambda: self._move(1)),
            ("D", "复制", self._duplicate),
            ("X", "删除", self._remove),
        )
        for text, tip, cmd in tools:
            b = tk.Button(
                bar,
                text=text,
                command=cmd,
                bg=ICON_BG,
                fg=ICON_FG,
                font=FONT,
                relief=tk.FLAT,
                padx=4,
                pady=1,
                bd=0,
                highlightthickness=0,
                cursor="hand2",
            )
            b.pack(side=tk.LEFT, padx=1)
            b.bind("<Enter>", lambda e, t=tip: self._hint(t))
        self.hint = tk.Label(self.frame, text="", bg=PANEL_BG, fg="#aaaaaa", font=FONT, anchor="w")
        self.hint.pack(fill=tk.X, padx=6)
        head = tk.Frame(self.frame, bg=PANEL_BG)
        head.pack(fill=tk.X, padx=6)
        tk.Label(head, text="图层", bg=PANEL_BG, fg=TEXT_FG, font=FONT).pack(side=tk.LEFT)
        tk.Label(head, text="数量", bg=PANEL_BG, fg=TEXT_FG, font=FONT).pack(side=tk.RIGHT)
        self.rows_host = tk.Frame(self.frame, bg=PANEL_BG)
        self.rows_host.pack(fill=tk.BOTH, expand=True, padx=2, pady=(0, 4))
        self._row_widgets: list[tk.Frame] = []
        self.rebuild()

    def _hint(self, text: str) -> None:
        self.hint.config(text=text)

    def lift(self) -> None:
        self.frame.lift()

    def rebuild(self) -> None:
        for w in self.rows_host.winfo_children():
            w.destroy()
        self._row_widgets = []
        layers: list[ViewLayer] = getattr(self.app, "view_layers", [])
        sel = int(getattr(self.app, "_layer_sel", 0) or 0)
        if layers:
            sel = max(0, min(sel, len(layers) - 1))
            self.app._layer_sel = sel
        for i, layer in enumerate(layers):
            bg = ROW_SEL if i == sel else ROW_BG
            row = tk.Frame(self.rows_host, bg=bg)
            row.pack(fill=tk.X, pady=1)
            vis = tk.BooleanVar(value=bool(layer.visible))
            chk = tk.Checkbutton(
                row,
                variable=vis,
                command=lambda idx=i, var=vis: self._toggle(idx, var),
                bg=bg,
                activebackground=bg,
                selectcolor="#ffffff",
                fg=TEXT_FG,
                highlightthickness=0,
                bd=0,
            )
            chk.pack(side=tk.LEFT, padx=(4, 2))
            sw = tk.Label(row, text="  ", bg=layer.hex_color, width=2, relief=tk.FLAT, cursor="hand2")
            sw.pack(side=tk.LEFT, padx=2, pady=3)
            sw.bind("<Button-1>", lambda e, idx=i: self._pick(idx))
            fg = "#111111" if i == sel else TEXT_FG
            lab = tk.Label(row, text=layer.name, bg=bg, fg=fg, font=FONT, anchor="w")
            lab.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=4)
            if not bool(getattr(layer, "selectable", True)):
                tk.Label(row, text="锁", bg=bg, fg="#ff9a3a", font=FONT).pack(side=tk.RIGHT, padx=2)
            n = int(getattr(layer, "count", 0) or 0)
            cnt = tk.Label(
                row,
                text=(f"{n}[e]" if n else ""),
                bg=bg,
                fg=fg,
                font=FONT,
                width=8,
                anchor="e",
            )
            cnt.pack(side=tk.RIGHT, padx=2)
            if layer.kind == "gerber":
                pos = bool(getattr(layer, "positive", True))
                pol = tk.Label(
                    row,
                    text="正片（暗层）" if pos else "负片",
                    bg=bg,
                    fg="#9ad0ff" if pos else "#ffb070",
                    font=FONT,
                    cursor="hand2",
                )
                pol.pack(side=tk.RIGHT, padx=2)
                pol.bind("<Button-1>", lambda e, idx=i: self._toggle_positive(idx))
            for w in (row, sw, lab, cnt):
                w.bind("<Button-1>", lambda e, idx=i: self._select(idx))
            self._row_widgets.append(row)

    def _select(self, idx: int) -> None:
        self.app._layer_sel = idx
        index = getattr(self.app, "_index_layer_prims", None)
        if callable(index):
            index()
        self.rebuild()

    def _toggle(self, idx: int, var: tk.BooleanVar) -> None:
        layers = self.app.view_layers
        if not (0 <= idx < len(layers)):
            return
        layers[idx].visible = bool(var.get())
        self.app._on_view_layers_changed()
        self.rebuild()

    def _pick(self, idx: int) -> None:
        self._select(idx)
        layers = self.app.view_layers
        if not (0 <= idx < len(layers)):
            return
        rgb, hx = colorchooser.askcolor(
            color=layers[idx].hex_color, title="选择颜色", parent=self.app.root
        )
        if not rgb:
            return
        layers[idx].color = tuple(int(c) for c in rgb[:3])
        if layers[idx].kind == "coord":
            self.app.marker_color = hx or layers[idx].hex_color
        self.app._on_view_layers_changed()
        self.rebuild()

    def _selected(self) -> ViewLayer | None:
        layers = self.app.view_layers
        i = int(getattr(self.app, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers):
            return layers[i]
        return None

    def _toggle_positive(self, idx: int) -> None:
        layers = self.app.view_layers
        if not (0 <= idx < len(layers)):
            return
        layer = layers[idx]
        layer.positive = not bool(getattr(layer, "positive", True))
        self.app._on_view_layers_changed()
        self.rebuild()

    def _hide_all(self) -> None:
        for layer in self.app.view_layers:
            if layer.kind == "gerber":
                layer.visible = False
        self.app._on_view_layers_changed()
        self.rebuild()

    def _show_all(self) -> None:
        for layer in self.app.view_layers:
            layer.visible = True
        self.app._on_view_layers_changed()
        self.rebuild()

    def _refresh(self) -> None:
        self.app._rebuild_view_layers(keep_settings=True)
        self.rebuild()

    def _mirror(self) -> None:
        layer = self._selected()
        if layer is None or layer.kind != "gerber":
            return
        layer.flip_x = not layer.flip_x
        self.app._on_view_layers_changed()

    def _move(self, delta: int) -> None:
        layers = self.app.view_layers
        i = int(getattr(self.app, "_layer_sel", 0) or 0)
        if not layers or layers[i].kind == "coord":
            return
        j = i + delta
        if j <= 0 or j >= len(layers):
            return
        if layers[j].kind == "coord":
            return
        layers[i], layers[j] = layers[j], layers[i]
        self.app._layer_sel = j
        self.app._on_view_layers_changed()
        self.rebuild()

    def _duplicate(self) -> None:
        layer = self._selected()
        if layer is None or layer.kind != "gerber" or layer.mask is None:
            return
        copy = ViewLayer(
            key=f"{layer.key}#copy",
            name=layer.name + " copy",
            kind="gerber",
            color=color_for_filename(layer.name, len(self.app.view_layers)),
            visible=True,
            path=layer.path,
            mask=layer.mask.copy(),
            flip_x=layer.flip_x,
            rot180=layer.rot180,
            flip_y=getattr(layer, "flip_y", False),
            count=getattr(layer, "count", 0),
            parsed=layer.parsed,
            view_kind=getattr(layer, "view_kind", "unknown"),
            selectable=bool(getattr(layer, "selectable", True)),
            positive=bool(getattr(layer, "positive", True)),
        )
        self.app.view_layers.append(copy)
        self.app._layer_sel = len(self.app.view_layers) - 1
        self.app._on_view_layers_changed()
        self.rebuild()

    def _add(self) -> None:
        from .desktop import ImportDialog

        dlg = ImportDialog(self.app, title="添加层")
        if not dlg.choice:
            return
        self.app._add_view_files([str(p) for p in dlg.choice])
        self.rebuild()

    def _remove(self) -> None:
        layers = self.app.view_layers
        i = int(getattr(self.app, "_layer_sel", 0) or 0)
        if not (0 <= i < len(layers)) or layers[i].kind == "coord":
            return
        removed = layers.pop(i)
        if removed.path:
            self.app.files = [f for f in self.app.files if f != removed.path]
        self.app._layer_sel = min(i, len(layers) - 1)
        self.app._on_view_layers_changed()
        self.rebuild()
