"""图纸窗口演示操作：选择/删除/存档/合并/正反拼板/BGA/SOT/快捷键。"""

from __future__ import annotations

import copy
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from PIL import Image

from .archive import dump_archive, load_archive
from .fonts import mono_font, ui_font
from .layer_ops import transform_many, xor_masks
from .match import Placement
from .packages import bga_from_pads, detect_tiles, estimate_rotation, pad_fingerprint, parse_pos_balls, similar_indices, sot23_from_pads, write_pos_balls
from .view_layers import COORD_KEY, add_image_layer
from .panel import front_back_pair, marks_from_tiles
from .view_layers import ViewLayer

SHIFT = 0x0001
CTRL = 0x0004
ALT = 0x0008
MOD1 = 0x20000
FONT_UI = ui_font(10)
FONT_MONO = mono_font(10)
APP_TITLE = "Gerber 位号识别"
F5_STEPS = (0.5, 1.0, 5.0, 15.0, 45.0, 90.0)


def evt_shift(evt) -> bool:
    return bool(getattr(evt, "state", 0) & SHIFT)


def evt_ctrl(evt) -> bool:
    return bool(getattr(evt, "state", 0) & CTRL)


def evt_alt(evt) -> bool:
    st = getattr(evt, "state", 0)
    return bool(st & ALT) or bool(st & MOD1)


class ViewerToolsMixin:
    def _init_demo_state(self) -> None:
        self.origin_mm = (0.0, 0.0)
        self._pad_sel: list[tuple[int, int]] = []
        self._pad_undo: list[list[Placement]] = []
        self._press_mode = ""
        self._long_job = None
        self._f5_i = 0
        self._teach = None
        self._marks = [
            {"name": "Mark1", "x": 0.0, "y": 0.0, "r": 0.0},
            {"name": "Mark2", "x": 0.0, "y": 0.0, "r": 0.0},
            {"name": "拼板1", "x": 0.0, "y": 0.0, "r": 0.0},
        ]
        self._dual_win = None
        self._extracted = None
        self._status_meta = None
        self._sel_pad_lbl = None
        self._sel_comp_lbl = None
        self._rel_lbl = None
        self._coord_mode = "rel"
        self._lib_root = None
        self._sel_kind = "both"

    def _bind_demo_keys(self) -> None:
        root = self.root
        root.bind("<Delete>", self._on_delete_key)
        root.bind("<Shift-Delete>", self._on_shift_delete)
        root.bind("<Alt-Delete>", self._on_alt_delete)
        root.bind("<Control-z>", self._undo_pads)
        root.bind("<Control-Z>", self._undo_pads)
        root.bind("<asterisk>", lambda e: self._select_all())
        root.bind("<KP_Multiply>", lambda e: self._select_all())
        root.bind("<Alt-F1>", lambda e: self.grab_from_selection())
        root.bind("<Shift-F9>", lambda e: self.teach_any_angle())
        root.bind("<Alt-t>", lambda e: self.teach_any_angle())
        root.bind("<Alt-T>", lambda e: self.teach_any_angle())
        root.bind("e", self._on_e_key)
        root.bind("v", self._on_v_key)
        root.bind("E", self._on_e_key)
        root.bind("V", self._on_v_key)
        root.bind("<Alt-x>", lambda e: self._mirror_layer(axis="x"))
        root.bind("<Alt-X>", lambda e: self._mirror_layer(axis="x"))
        root.bind("<Alt-y>", lambda e: self._mirror_layer(axis="y"))
        root.bind("<Alt-Y>", lambda e: self._mirror_layer(axis="y"))
        root.bind("<Alt-e>", lambda e: self._custom_rotate())
        root.bind("<Alt-E>", lambda e: self._custom_rotate())
        root.bind("<Alt-Shift-R>", lambda e: self._nudge_angle(90))
        root.bind("<Alt-u>", lambda e: self.recognize())
        root.bind("<Alt-U>", lambda e: self.recognize())
        root.bind("<F5>", lambda e: self._overlay_angle(+1))
        root.bind("<F6>", lambda e: self._overlay_angle(-1))
        root.bind("<F8>", lambda e: self._set_origin_at_cross())
        root.bind("<F7>", lambda e: self.teach_inspect())
        root.bind("<F9>", lambda e: self._teach_at_cross())
        root.bind("<F10>", lambda e: self._show_panel_info())
        self.canvas.bind("<ButtonPress-3>", self._right_press)
        self.canvas.bind("<B3-Motion>", self._right_move)
        self.canvas.bind("<ButtonRelease-3>", self._right_release)

    def _build_demo_toolbar(self) -> None:
        bar = tk.Frame(self.root, bg="#1c1c1c")
        bar.place(relx=1.0, x=-8, y=4, anchor="ne")
        items = (
            ("打开文件", self.open_import, "#3a6ea5"),
            ("清空图层", self.clear_layers, "#c46a2b"),
            ("合并", self.merge_visible_layers, "#3a8a4a"),
            ("PDF", self.export_dialog, "#8a4a8a"),
            ("存档", self.save_archive, "#2a6a9a"),
            ("读档", self.load_archive, "#2a6a6a"),
        )
        for text, cmd, bg in items:
            tk.Button(
                bar,
                text=text,
                command=cmd,
                bg=bg,
                fg="#fff",
                font=FONT_UI,
                relief=tk.RAISED,
                bd=1,
                padx=6,
                pady=1,
            ).pack(side=tk.LEFT, padx=2)
        self._sel_pad_lbl = tk.Label(bar, text="已选焊盘:0", fg="#ff9a3a", bg="#1c1c1c", font=FONT_MONO)
        self._sel_pad_lbl.pack(side=tk.LEFT, padx=8)
        self._sel_comp_lbl = tk.Label(bar, text="已选元件:0", fg="#7dff7d", bg="#1c1c1c", font=FONT_MONO)
        self._sel_comp_lbl.pack(side=tk.LEFT, padx=4)

        foot = tk.Frame(self.root, bg="#111111")
        foot.place(relx=0.0, rely=1.0, y=-22, relwidth=1.0, height=22)
        self._rel_lbl = tk.Label(
            foot,
            text="相对坐标: (0.000, 0.000) [基准 (0.000, 0.000)]",
            fg="#dddddd",
            bg="#111111",
            font=FONT_MONO,
            anchor="w",
        )
        self._rel_lbl.pack(side=tk.LEFT, padx=8)
        self._status_meta = tk.Label(
            foot,
            text="库号[] 物料编码[] 规格型号[] 角度[] 焊盘数[]",
            fg="#c8c8c8",
            bg="#111111",
            font=FONT_MONO,
            anchor="e",
        )
        self._status_meta.pack(side=tk.RIGHT, padx=8)

    def _build_mark_table(self, parent) -> None:
        box = tk.Frame(parent, bg="#1a1a1a")
        box.grid(row=20, column=0, columnspan=2, sticky="w", pady=(6, 2))
        hdr = ("信息", "坐标X", "坐标Y", "角度R")
        for c, h in enumerate(hdr):
            tk.Label(box, text=h, fg="#ffe14a", bg="#1a1a1a", font=FONT_UI).grid(row=0, column=c)
        self._mark_vars = []
        for r, mark in enumerate(self._marks, start=1):
            tk.Label(box, text=mark["name"], fg="#ddd", bg="#1a1a1a", font=FONT_UI).grid(row=r, column=0, sticky="w")
            vx = tk.StringVar(value=f"{mark['x']:.2f}")
            vy = tk.StringVar(value=f"{mark['y']:.2f}")
            vr = tk.StringVar(value=f"{mark['r']:.2f}")
            for c, var in enumerate((vx, vy, vr), start=1):
                tk.Entry(box, textvariable=var, width=7, font=FONT_MONO).grid(row=r, column=c, padx=1)
            self._mark_vars.append((vx, vy, vr))
            tk.Button(
                box,
                text="装配",
                font=FONT_UI,
                command=lambda i=r - 1: self._assemble_mark(i),
            ).grid(row=r, column=4, padx=2)
        tk.Button(box, text="正反拼板", font=FONT_UI, command=self.open_front_back).grid(
            row=4, column=0, columnspan=2, pady=4
        )
        tk.Button(box, text="焊盘反识别", font=FONT_UI, command=self.reverse_sot).grid(
            row=4, column=2, columnspan=2, pady=4
        )
        tk.Button(box, text="球栅编辑", font=FONT_UI, command=self.open_bga_editor).grid(
            row=5, column=0, columnspan=4, pady=2
        )

    def refresh_demo_status(self) -> None:
        n_comp = len(getattr(self, "_boxed", []) or [])
        n_pad = len(getattr(self, "_pad_sel", []) or [])
        if self._sel_pad_lbl is not None:
            self._sel_pad_lbl.config(text=f"已选焊盘:{n_pad}")
        if self._sel_comp_lbl is not None:
            self._sel_comp_lbl.config(text=f"已选元件:{n_comp}")
        item = None
        rows = self.placements()
        if self._sel_i is not None and 0 <= self._sel_i < len(rows):
            item = rows[self._sel_i]
        elif self._boxed and 0 <= self._boxed[0] < len(rows):
            item = rows[self._boxed[0]]
        if self._status_meta is not None:
            if item is None:
                self._status_meta.config(text="元件定位0/0: 库号[] 物料编码[] 规格型号[] 角度[] 焊盘数[]")
            else:
                loc_i = (self._sel_i if self._sel_i is not None else (self._boxed[0] if self._boxed else 0)) + 1
                self._status_meta.config(
                    text=(
                        f"元件定位{loc_i}/{len(rows)}:{item.refdes or ''} "
                        f"库号[{getattr(item, 'library', '') or ''}] "
                        f"物料编码[{getattr(item, 'material', '') or ''}] "
                        f"规格型号[{getattr(item, 'part', '') or ''}] "
                        f"角度[{item.rotation:.1f}] 焊盘数[{item.pad_count}]"
                    )
                )
        self._sync_rel_label(*getattr(self, "cross", (0, 0)))

    def _sync_rel_label(self, cx: float, cy: float) -> None:
        if self._rel_lbl is None:
            return
        try:
            x, y = self._canvas_to_mm(cx, cy)
        except Exception:
            x, y = 0.0, 0.0
        ox, oy = self.origin_mm
        if getattr(self, "_coord_mode", "rel") == "abs":
            self._rel_lbl.config(
                text=f"绝对坐标: ({x:.3f}, {y:.3f}) [基准 ({ox:.3f}, {oy:.3f})]"
            )
        else:
            self._rel_lbl.config(
                text=f"相对坐标: ({x - ox:.3f}, {y - oy:.3f}) [基准 ({ox:.3f}, {oy:.3f})]"
            )

    def _cancel_long_pan(self) -> None:
        job = getattr(self, "_long_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._long_job = None

    def _arm_long_pan(self) -> None:
        self._cancel_long_pan()
        self._long_job = self.root.after(380, self._fire_long_pan)

    def _fire_long_pan(self) -> None:
        self._long_job = None
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        if getattr(self, "_marquee_drag", False):
            return
        if not getattr(self, "_marquee", None):
            return
        self._press_mode = "pan"
        x0, y0 = self._marquee
        self._drag = (x0, y0)
        self._marquee = None
        self.canvas.delete("marquee")
        self.canvas.delete("marquee_invert")

    def _all_pad_keys(self) -> list[tuple[int, int]]:
        return [
            (i, j)
            for i, p in enumerate(self.placements())
            for j in range(len(getattr(p, "pads", None) or ()))
        ]

    def _select_all_graphics(self) -> None:
        self._sel_kind = "graphic"
        self._pad_sel = self._all_pad_keys()
        self._select_mm = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def _clear_graphics(self) -> None:
        self._pad_sel = []
        self._redraw_boxes()
        self.refresh_demo_status()

    def _invert_graphics(self) -> None:
        cur = set(self._pad_sel)
        self._pad_sel = [k for k in self._all_pad_keys() if k not in cur]
        self._redraw_boxes()
        self.refresh_demo_status()

    def _select_all_components(self) -> None:
        self._sel_kind = "component"
        rows = self.placements()
        self._boxed = list(range(len(rows)))
        self._select_mm = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def _clear_components(self) -> None:
        self._boxed = []
        self._sel_i = None
        self._select_mm = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def set_coord_mode(self, mode: str) -> None:
        self._coord_mode = "abs" if mode == "abs" else "rel"
        self.refresh_demo_status()

    def _select_all(self) -> None:
        self._select_all_components()
        self._select_all_graphics()

    def _toggle_index(self, i: int) -> None:
        if i in self._boxed:
            self._boxed = [x for x in self._boxed if x != i]
        else:
            self._boxed = list(self._boxed) + [i]
        self._redraw_boxes()
        self.refresh_demo_status()

    def _unselect_nearest(self, x: float, y: float) -> None:
        i = self._nearest_index(x, y)
        if i is None:
            return
        self._boxed = [x for x in self._boxed if x != i]
        self._pad_sel = [t for t in self._pad_sel if t[0] != i]
        if self._sel_i == i:
            self._sel_i = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def _pads_in_rect(self, x0, y0, x1, y1) -> list[tuple[int, int]]:
        left, right = (x0, x1) if x0 <= x1 else (x1, x0)
        top, bottom = (y0, y1) if y0 <= y1 else (y1, y0)
        hit = []
        for i, item in enumerate(self.placements()):
            for j, pad in enumerate(getattr(item, "pads", None) or ()):
                cx, cy = self._mm_to_canvas(pad[0], pad[1])
                if left <= cx <= right and top <= cy <= bottom:
                    hit.append((i, j))
        return hit

    def _snapshot_placements(self) -> list[Placement]:
        return [copy.deepcopy(p) for p in self.placements()]

    def _on_delete_key(self, evt=None) -> None:
        if evt is not None and evt_alt(evt):
            self._delete_selected_pads()
            return
        if evt is not None and evt_shift(evt):
            self._delete_boxed()
            return
        self._delete_under_mouse()

    def _on_shift_delete(self, _evt=None) -> None:
        self._delete_boxed()

    def _on_alt_delete(self, _evt=None) -> None:
        self._delete_selected_pads()

    def _delete_under_mouse(self) -> None:
        cx, cy = getattr(self, "cross", (0, 0))
        x, y = self._canvas_to_mm(cx, cy)
        i = self._nearest_index(x, y)
        if i is None or self.result is None:
            return
        self.result.placements = [p for n, p in enumerate(self.result.placements) if n != i]
        self._boxed = []
        self._pad_sel = []
        self._sel_i = None
        self._clear_boxed()
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()

    def _delete_selected_pads(self) -> None:
        if self.result is None:
            return
        sel = list(self._pad_sel)
        if not sel and self._boxed:
            rows = self.placements()
            for i in self._boxed:
                if 0 <= i < len(rows):
                    for j in range(len(getattr(rows[i], "pads", None) or ())):
                        sel.append((i, j))
        if not sel:
            return
        self._pad_undo.append(self._snapshot_placements())
        drop: dict[int, set[int]] = {}
        for i, j in sel:
            drop.setdefault(i, set()).add(j)
        new = []
        for i, p in enumerate(self.result.placements):
            gone = drop.get(i)
            if not gone:
                new.append(p)
                continue
            pads = [pad for j, pad in enumerate(p.pads or ()) if j not in gone]
            new.append(replace(p, pads=pads, pad_count=len(pads)))
        self.result.placements = new
        self._pad_sel = []
        self._redraw_boxes()
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()

    def _undo_pads(self, _evt=None):
        if not self._pad_undo or self.result is None:
            return "break"
        self.result.placements = self._pad_undo.pop()
        self._redraw_boxes()
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()
        return "break"

    def _context_menu(self, evt) -> None:
        menu = tk.Menu(self.root, tearoff=0, font=FONT_UI)
        menu.add_command(label="选中元件", command=lambda: self._click_select(evt, force=True))
        menu.add_command(
            label="取消元件",
            command=lambda: self._unselect_nearest(*self._canvas_to_mm(evt.x, evt.y)),
        )
        menu.add_command(label="全部选中", command=self._select_all)
        menu.add_command(label="全部取消", command=self._clear_boxed)
        menu.add_separator()
        graphic = tk.Menu(menu, tearoff=0, font=FONT_UI)
        graphic.add_command(label="光绘全选中", command=self._select_all_graphics)
        graphic.add_command(label="光绘全取消", command=self._clear_graphics)
        graphic.add_command(label="一键反选光绘", command=self._invert_graphics)
        menu.add_cascade(label="光绘动作", menu=graphic)
        comp = tk.Menu(menu, tearoff=0, font=FONT_UI)
        comp.add_command(label="元件全选中", command=self._select_all_components)
        comp.add_command(label="元件全取消", command=self._clear_components)
        comp.add_command(label="一键反选元件", command=self._invert_boxed)
        comp.add_command(label="同类元件", command=self._select_same_kind)
        comp.add_command(label="选中同规格", command=lambda: self._select_same_field("part"))
        comp.add_command(label="选中同编码", command=lambda: self._select_same_field("material"))
        comp.add_command(label="选中同位号", command=lambda: self._select_same_field("refdes"))
        comp.add_command(label="选中同站位", command=self._select_same_station)
        comp.add_command(label="选中同部基准", command=self._select_fiducials)
        comp.add_command(label="选中同坏板标记", command=self._select_badmarks)
        comp.add_command(label="一键同宽高", command=self._copy_size_from_seed)
        menu.add_cascade(label="元件动作", menu=comp)
        menu.add_command(label="拼块识别", command=self._show_panel_info)
        menu.add_command(label="复制画面", command=self.copy_view)
        menu.add_command(label="编辑元件", command=lambda: self.edit_component())
        menu.add_command(label="任意角度示教", command=self.teach_any_angle)
        menu.add_separator()
        menu.add_command(label="一键反选", command=self._invert_boxed)
        menu.add_command(label="同类元件", command=self._select_same_kind)
        menu.add_command(label="选中同规格", command=lambda: self._select_same_field("part"))
        menu.add_command(label="选中同编码", command=lambda: self._select_same_field("material"))
        menu.add_command(label="选中同位号", command=lambda: self._select_same_field("refdes"))
        menu.add_command(label="一键同宽高", command=self._copy_size_from_seed)
        menu.add_command(label="重复位号标注", command=self._mark_duplicate_refdes)
        menu.add_command(label="删除空位号", command=self._delete_empty_refdes)
        x_root = getattr(evt, "x_root", 0) or (self.root.winfo_rootx() + getattr(evt, "x", 0))
        y_root = getattr(evt, "y_root", 0) or (self.root.winfo_rooty() + getattr(evt, "y", 0))
        try:
            menu.tk_popup(int(x_root), int(y_root))
        except tk.TclError:
            pass
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass

    def _click_select(self, evt, *, force: bool = False) -> None:
        x, y = self._canvas_to_mm(evt.x, evt.y)
        i = self._nearest_index(x, y)
        if i is None:
            return
        if force or i not in self._boxed:
            if i not in self._boxed:
                self._boxed.append(i)
        self._sel_i = i
        self._redraw_boxes()
        self.refresh_demo_status()

    def _right_press(self, evt) -> None:
        self._r_origin = (evt.x, evt.y)
        self._r_drag = False
        self._marquee_add = evt_alt(evt) or evt_shift(evt)

    def _right_move(self, evt) -> None:
        if not getattr(self, "_r_origin", None):
            return
        x0, y0 = self._r_origin
        if not self._r_drag:
            if abs(evt.x - x0) < 6 and abs(evt.y - y0) < 6:
                return
            self._r_drag = True
            self._marquee = (x0, y0)
            self._marquee_drag = True
            if not getattr(self, "_marquee_add", False):
                self._boxed = []
                self._pad_sel = []
                self._invert_photos = []
                self._select_mm = None
                self.canvas.delete("boxed")
                self.canvas.delete("invert")
            self.canvas.delete("marquee")
            self.canvas.create_rectangle(
                x0, y0, evt.x, evt.y, outline="#ffffff", dash=(4, 3), width=1, tags="marquee"
            )
        self._marquee_move(evt)

    def _right_release(self, evt) -> None:
        origin = getattr(self, "_r_origin", None)
        self._r_origin = None
        if not origin:
            return
        if not getattr(self, "_r_drag", False):
            if evt_shift(evt):
                x, y = self._canvas_to_mm(evt.x, evt.y)
                self._unselect_nearest(x, y)
            else:
                self._context_menu(evt)
            return
        self._marquee_end(evt)

    def _set_origin_at_cross(self, evt=None) -> None:
        cx, cy = getattr(self, "cross", (0, 0))
        if evt is not None and hasattr(evt, "x"):
            cx, cy = evt.x, evt.y
        self.origin_mm = self._canvas_to_mm(cx, cy)
        self.refresh_demo_status()

    def _teach_at_cross(self) -> None:
        cx, cy = getattr(self, "cross", (0, 0))
        self._teach = self._canvas_to_mm(cx, cy)
        x, y = self._teach
        i = self._nearest_index(x, y)
        if i is not None and self.result is not None:
            item = self.result.placements[i]
            item.x, item.y = x, y
            self._sel_i = i
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()

    def _overlay_angle(self, sign: int) -> None:
        step = F5_STEPS[self._f5_i % len(F5_STEPS)]
        self._f5_i += 1
        self._nudge_angle(sign * step)

    def _mirror_layer(self, axis: str = "x") -> None:
        layers = getattr(self, "view_layers", [])
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers) and layers[i].kind == "gerber":
            if axis == "x":
                layers[i].flip_x = not layers[i].flip_x
            else:
                layers[i].flip_y = not getattr(layers[i], "flip_y", False)
            self._on_view_layers_changed()
        if self.result is None:
            return
        ox, oy = self.origin_mm
        if self._sel_i is not None and 0 <= self._sel_i < len(self.result.placements):
            ox = self.result.placements[self._sel_i].x
            oy = self.result.placements[self._sel_i].y
        idxs = list(self._boxed) or None
        self.result.placements = transform_many(
            self.result.placements,
            mirror_x=(axis == "x"),
            mirror_y=(axis == "y"),
            origin=(ox, oy),
            indices=idxs,
        )
        self._redraw_labels()
        self._redraw_boxes()

    def _custom_rotate(self) -> None:
        raw = simpledialog.askstring("自定义旋转", "图层旋转角度（度）:", parent=self.root)
        if not raw:
            return
        try:
            ang = float(raw)
        except ValueError:
            return
        ox, oy = self.origin_mm
        if self._sel_i is not None and self.result is not None:
            item = self.result.placements[self._sel_i]
            ox, oy = item.x, item.y
        if self.result is not None:
            idxs = list(self._boxed) or None
            self.result.placements = transform_many(
                self.result.placements, angle=ang, origin=(ox, oy), indices=idxs
            )
        layers = getattr(self, "view_layers", [])
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers) and abs(ang) >= 90:
            layers[i].rot180 = not layers[i].rot180
            self._on_view_layers_changed()
        self._redraw_labels()
        self._redraw_boxes()

    def _assemble_mark(self, i: int) -> None:
        cx, cy = getattr(self, "cross", (0, 0))
        x, y = self._canvas_to_mm(cx, cy)
        if 0 <= i < len(self._marks):
            self._marks[i]["x"] = x
            self._marks[i]["y"] = y
            if hasattr(self, "_mark_vars") and i < len(self._mark_vars):
                vx, vy, vr = self._mark_vars[i]
                vx.set(f"{x:.2f}")
                vy.set(f"{y:.2f}")

    def _read_marks(self) -> None:
        if not hasattr(self, "_mark_vars"):
            return
        for i, (vx, vy, vr) in enumerate(self._mark_vars):
            try:
                self._marks[i]["x"] = float(vx.get())
                self._marks[i]["y"] = float(vy.get())
                self._marks[i]["r"] = float(vr.get())
            except ValueError:
                pass

    def _show_panel_info(self) -> None:
        pts = [(p.x, p.y) for p in self.placements()]
        tiles = detect_tiles(pts)
        if not tiles:
            messagebox.showinfo(APP_TITLE, "未识别到拼块（需要重复间距的阵列）")
            return
        lines = [f"拼块 {t.index + 1}: 原点 ({t.x:.3f},{t.y:.3f}) 元件 {t.count}" for t in tiles]
        filled = marks_from_tiles(tiles)
        self._marks = filled
        if hasattr(self, "_mark_vars"):
            for i, mark in enumerate(filled):
                if i < len(self._mark_vars):
                    vx, vy, vr = self._mark_vars[i]
                    vx.set(f"{mark['x']:.2f}")
                    vy.set(f"{mark['y']:.2f}")
                    vr.set(f"{mark['r']:.2f}")
        messagebox.showinfo(APP_TITLE, f"共 {len(tiles)} 个拼块\n" + "\n".join(lines))
        first = tiles[0]
        self.origin_mm = (first.x, first.y)
        self.highlight(first.x, first.y, index=None)
        self.refresh_demo_status()


    def _on_e_key(self, evt=None):
        w = getattr(evt, "widget", None) if evt is not None else None
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        self._set_layer_selectable(True)

    def _on_v_key(self, evt=None):
        w = getattr(evt, "widget", None) if evt is not None else None
        if isinstance(w, (tk.Entry, tk.Text)):
            return
        self._set_layer_selectable(False)

    def _set_layer_selectable(self, on: bool) -> None:
        layers = getattr(self, "view_layers", [])
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers):
            layers[i].selectable = bool(on)
            panel = getattr(self, "layer_panel", None)
            if panel is not None:
                panel.rebuild()

    def selection_allowed(self) -> bool:
        layers = getattr(self, "view_layers", [])
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers):
            return bool(getattr(layers[i], "selectable", True))
        return True

    def labeled_rows(self):
        rows = self.placements()
        extracted = getattr(self, "_extracted", None)
        if extracted is None:
            return list(enumerate(rows))
        return [(i, p) for i, p in enumerate(rows) if i in extracted]


    def _seed_index(self) -> int | None:
        rows = self.placements()
        if getattr(self, "_sel_i", None) is not None and 0 <= self._sel_i < len(rows):
            return self._sel_i
        boxed = getattr(self, "_boxed", None) or []
        if boxed and 0 <= boxed[0] < len(rows):
            return boxed[0]
        return None

    def _apply_boxed(self, hits: list[int]) -> None:
        self._boxed = list(hits)
        if hits:
            self._sel_i = hits[0]
        self._redraw_boxes()
        self.refresh_demo_status()

    def _invert_boxed(self) -> None:
        n = len(self.placements())
        cur = set(self._boxed)
        self._apply_boxed([i for i in range(n) if i not in cur])

    def _select_same_kind(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        self._apply_boxed(similar_indices(rows, seed))

    def _select_same_station(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        lib = (getattr(rows[seed], "library", "") or "").strip().upper()
        if lib:
            self._apply_boxed(
                [i for i, p in enumerate(rows) if (getattr(p, "library", "") or "").strip().upper() == lib]
            )
            return
        w = round(rows[seed].width, 1)
        h = round(rows[seed].height, 1)
        n = rows[seed].pad_count
        self._apply_boxed(
            [
                i
                for i, p in enumerate(rows)
                if p.pad_count == n and round(p.width, 1) == w and round(p.height, 1) == h
            ]
        )

    def _select_fiducials(self) -> None:
        import re
        rows = self.placements()
        hits = [
            i
            for i, p in enumerate(rows)
            if re.match(r"^(FID|MARK|M)\d+", (p.refdes or "").upper())
            or "基准" in (getattr(p, "part", "") or "")
        ]
        if not hits:
            hits = [i for i, p in enumerate(rows) if p.pad_count == 1]
        self._apply_boxed(hits)

    def _select_badmarks(self) -> None:
        import re
        rows = self.placements()
        hits = [
            i
            for i, p in enumerate(rows)
            if re.match(r"^(BM|BAD|SKIP|NG)", (p.refdes or "").upper())
            or "坏板" in (getattr(p, "part", "") or "")
        ]
        self._apply_boxed(hits)

    def _select_same_field(self, field: str) -> None:
        import re
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        raw = (getattr(rows[seed], field, "") or "").strip().upper()
        if not raw:
            return
        if field == "refdes":
            m = re.match(r"([A-Z]+)", raw)
            pre = m.group(1) if m else raw
            hits = [i for i, p in enumerate(rows) if (p.refdes or "").upper().startswith(pre)]
        else:
            hits = [
                i
                for i, p in enumerate(rows)
                if (getattr(p, field, "") or "").strip().upper() == raw
            ]
        self._apply_boxed(hits)

    def _copy_size_from_seed(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        w, h = rows[seed].width, rows[seed].height
        targets = list(self._boxed) or [seed]
        for i in targets:
            if 0 <= i < len(rows):
                rows[i].width = w
                rows[i].height = h
        self.refresh_demo_status()

    def _mark_duplicate_refdes(self) -> None:
        from collections import Counter
        rows = self.placements()
        counts = Counter((p.refdes or "").strip().upper() for p in rows if (p.refdes or "").strip())
        dups = {k for k, n in counts.items() if n > 1}
        self._apply_boxed(
            [i for i, p in enumerate(rows) if (p.refdes or "").strip().upper() in dups]
        )

    def _delete_empty_refdes(self) -> None:
        if self.result is None:
            return
        self.result.placements = [p for p in self.result.placements if (p.refdes or "").strip()]
        self._boxed = []
        self._pad_sel = []
        self._sel_i = None
        self._redraw_boxes()
        self._redraw_labels()
        self.refresh_status()
        self.refresh_demo_status()

    def grab_from_selection(self, evt=None) -> None:
        boxed = list(getattr(self, "_boxed", []) or [])
        if boxed:
            if getattr(self, "_extracted", None) is None:
                self._extracted = set()
            self._extracted |= set(boxed)
            self.show_markers = True
            coord = next((L for L in getattr(self, "view_layers", []) if getattr(L, "key", "") == COORD_KEY), None)
            if coord is not None:
                coord.visible = True
            if hasattr(self, "count_lbl"):
                self.count_lbl.config(text=f" {len(self._extracted)} ")
            self._redraw_labels()
            self.refresh_status() if hasattr(self, "refresh_status") else None
            self.refresh_demo_status()
            panel = getattr(self, "layer_panel", None)
            if panel is not None:
                panel.rebuild()
            sync = getattr(self, "_sync_coord_btn", None)
            if callable(sync):
                sync()
            return
        self.grab_coords()

    def copy_view(self) -> None:
        import tempfile
        img = getattr(self, "board_image", None)
        if img is None:
            return
        dest = Path(tempfile.gettempdir()) / "gerber_ocr_view.png"
        img.save(dest)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(str(dest))
        except tk.TclError:
            pass
        messagebox.showinfo(APP_TITLE, "已复制画面\n" + str(dest))

    def edit_component(self, evt=None) -> None:
        rows = self.placements()
        i = getattr(self, "_sel_i", None)
        if evt is not None and hasattr(evt, "x"):
            x, y = self._canvas_to_mm(evt.x, evt.y)
            i = self._nearest_index(x, y)
        if i is None and getattr(self, "_boxed", None):
            i = self._boxed[0]
        if i is None or not (0 <= i < len(rows)):
            return
        item = rows[i]
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        fields = (
            ("位号", item.refdes or ""),
            ("X", f"{item.x:.4f}"),
            ("Y", f"{item.y:.4f}"),
            ("旋转", f"{item.rotation:.3f}"),
            ("规格型号", getattr(item, "part", "") or ""),
            ("库号", getattr(item, "library", "") or ""),
            ("物料编码", getattr(item, "material", "") or ""),
        )
        vars_ = []
        for r, (lab, val) in enumerate(fields):
            tk.Label(win, text=lab, font=FONT_UI).grid(row=r, column=0, sticky="e", padx=6, pady=2)
            var = tk.StringVar(value=val)
            tk.Entry(win, textvariable=var, width=22, font=FONT_MONO).grid(row=r, column=1, padx=6)
            vars_.append(var)

        def save() -> None:
            item.refdes = vars_[0].get().strip()
            try:
                item.x = float(vars_[1].get())
                item.y = float(vars_[2].get())
                item.rotation = float(vars_[3].get())
            except ValueError:
                pass
            item.part = vars_[4].get().strip()
            item.library = vars_[5].get().strip()
            item.material = vars_[6].get().strip()
            self._sel_i = i
            if i not in self._boxed:
                self._boxed = [i]
            self._redraw_labels()
            self._redraw_boxes()
            self.refresh_demo_status()
            win.destroy()

        tk.Button(win, text="确定", command=save, font=FONT_UI).grid(row=len(fields), column=1, pady=8)

    def teach_any_angle(self) -> None:
        rows = self.placements()
        seeds = [i for i in getattr(self, "_boxed", []) if 0 <= i < len(rows)]
        if not seeds and getattr(self, "_sel_i", None) is not None:
            seeds = [self._sel_i]
        if not seeds:
            messagebox.showinfo(APP_TITLE, "请先框选一颗示教元件")
            return
        seed = seeds[0]
        hits = similar_indices(rows, seed)
        self._boxed = hits
        src = rows[seed]
        for i in hits:
            item = rows[i]
            if not getattr(item, "part", ""):
                item.part = getattr(src, "part", "") or ""
            if not getattr(item, "library", ""):
                item.library = getattr(src, "library", "") or ""
            item.rotation = estimate_rotation(src.pads or (), item.pads or ())
        self._redraw_boxes()
        self.refresh_demo_status()
        messagebox.showinfo(APP_TITLE, f"任意角度示教命中 {len(hits)} 颗")

    def import_overlay(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="导入图纸",
            filetypes=[("PNG / JPG / PDF", "*.png *.jpg *.jpeg *.bmp *.tif *.pdf"), ("*.*", "*.*")],
        )
        if not path:
            return
        if Path(path).suffix.lower() == ".pdf":
            from .view_layers import pdf_info
            info = pdf_info(path)
            messagebox.showinfo(
                APP_TITLE,
                f"PDF {info.get('title') or Path(path).name}\n"
                f"页数 {info.get('pages')}  "
                f"尺寸 {info.get('width_pt'):.1f}x{info.get('height_pt'):.1f} pt",
            )
        try:
            add_image_layer(self.view_layers, path)
        except Exception as exc:
            messagebox.showinfo(APP_TITLE, "无法导入：" + str(exc))
            return
        changed = getattr(self, "_on_view_layers_changed", None)
        if callable(changed):
            changed()
        panel = getattr(self, "layer_panel", None)
        if panel is not None:
            panel.rebuild()

    def clear_layers(self) -> None:
        self.files = []
        self.result = None
        self.layer_name = "(未打开)"
        self.view_layers = []
        self.board_image = Image.new("RGB", (8, 8), (0, 0, 0))
        self._boxed = []
        self._pad_sel = []
        self._sel_i = None
        self._extracted = None
        self.canvas.delete("board")
        self.canvas.delete("labels")
        self.canvas.delete("boxed")
        self.canvas.delete("invert")
        self._board_item = None
        if self.layer_panel is not None:
            self.layer_panel.rebuild()
        self.refresh_status()
        self.refresh_demo_status()

    def merge_visible_layers(self) -> None:
        vis = [L for L in self.view_layers if L.kind == "gerber" and L.visible and L.mask is not None]
        if len(vis) < 2:
            messagebox.showinfo(APP_TITLE, "至少需要两层可见 Gerber 才能合并差异")
            return
        a, b = vis[0], vis[1]
        diff = xor_masks(a.display_mask(), b.display_mask())
        layer = ViewLayer(
            key=f"merge-{a.name}-{b.name}",
            name=f"合并差 {a.name}/{b.name}",
            kind="gerber",
            color=(80, 220, 90),
            visible=True,
            mask=diff,
            view_kind="unknown",
        )
        self.view_layers.append(layer)
        self._layer_sel = len(self.view_layers) - 1
        self._on_view_layers_changed()
        if self.layer_panel is not None:
            self.layer_panel.rebuild()

    def save_archive(self) -> None:
        path = filedialog.asksaveasfilename(
            parent=self.root,
            title="存档",
            defaultextension=".kcjson",
            filetypes=[("图纸存档", "*.kcjson *.kc"), ("JSON", "*.json")],
        )
        if not path:
            return
        self._read_marks()
        from .library import db_path, load_db

        lib_root = getattr(self, "_lib_root", None)
        library = {}
        try:
            library = {
                "user": [p.__dict__ for p in load_db("user", lib_root)],
                "common": [p.__dict__ for p in load_db("common", lib_root)],
            }
        except Exception:
            library = {}
        dump_archive(
            path,
            files=self.files,
            placements=self.placements(),
            origin_mm=self.origin_mm,
            marks=self._marks,
            panel={
                "offset_x": getattr(self, "_arr_ox", tk.StringVar(value="0")).get(),
                "offset_y": getattr(self, "_arr_oy", tk.StringVar(value="0")).get(),
            },
            layer_name=self.layer_name,
            library=library,
        )
        messagebox.showinfo(APP_TITLE, f"已存档\n{path}")

    def load_archive(self) -> None:
        path = filedialog.askopenfilename(
            parent=self.root,
            title="读档",
            filetypes=[("图纸存档", "*.kcjson *.kc *.json"), ("全部", "*.*")],
        )
        if not path:
            return
        data = load_archive(path)
        from .archive import relink_archive_files
        missing = relink_archive_files(data, [Path(path).parent, getattr(self, "samples_root", Path.cwd())])
        if missing:
            messagebox.showinfo(APP_TITLE, "档案文件带数据库导出需重新链接\n" + "\n".join(missing[:12]))
        lib = data.get("library") or {}
        if lib:
            from .library import LibPart, save_db
            root = getattr(self, "_lib_root", None)
            for which in ("user", "common"):
                parts = []
                for item in lib.get(which) or []:
                    if not isinstance(item, dict):
                        continue
                    parts.append(
                        LibPart(
                            name=str(item.get("name") or ""),
                            kind=str(item.get("kind") or "标准片式元件"),
                            feeder=str(item.get("feeder") or "8mm带式"),
                            width=float(item.get("width") or 0),
                            height=float(item.get("height") or 0),
                            library=str(item.get("library") or ""),
                            material=str(item.get("material") or ""),
                            extra=dict(item.get("extra") or {}),
                        )
                    )
                if parts:
                    try:
                        save_db(parts, which, root)
                    except Exception:
                        pass
        files = [f for f in data["files"] if Path(f).exists()]
        if files:
            self._load_files(files, data.get("layer_name") or Path(files[0]).parent.name)
        if self.result is not None:
            self.result.placements = data["placements"]
        self.origin_mm = data.get("origin_mm") or (0.0, 0.0)
        if data.get("marks"):
            self._marks = data["marks"]
        self.show_markers = True
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()



    def import_bom(self) -> None:
        from .yamaha import apply_bom_to_placements, parse_table
        path = filedialog.askopenfilename(
            parent=self.root,
            title="导入BOM",
            filetypes=[("CSV / Excel", "*.csv *.xlsx *.xls"), ("全部", "*.*")],
        )
        if not path:
            return
        rows = parse_table(path)
        if not rows:
            messagebox.showinfo(APP_TITLE, "BOM 表为空")
            return
        report = apply_bom_to_placements(self.placements(), rows)
        self._bom_report = report
        cad_only = set(report["cad_only"])
        if cad_only:
            self._boxed = [
                i for i, p in enumerate(self.placements())
                if (p.refdes or "").upper() in cad_only
            ]
            self._redraw_boxes()
        self._redraw_labels()
        self.refresh_status()
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("560x360")
        summary = (
            f"已导入BOM：{report['bom']}行  CAD：{report['cad']}行  "
            f"匹配{report['matched']}  BOM独有{len(report['bom_only'])}  CAD独有{len(report['cad_only'])}"
        )
        tk.Label(win, text=summary, font=FONT_UI, anchor="w", justify="left").pack(fill=tk.X, padx=8, pady=4)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        lb.insert(tk.END, "位号          结果")
        for name in report["cad_only"][:80]:
            lb.insert(tk.END, f"{name:12s}  CAD有/BOM无")
        for name in report["bom_only"][:80]:
            lb.insert(tk.END, f"{name:12s}  BOM有/CAD无")
        if not report["cad_only"] and not report["bom_only"]:
            lb.insert(tk.END, "全部匹配 OK")

    def import_coords(self) -> None:
        from .yamaha import parse_table, reconcile_placements
        path = filedialog.askopenfilename(
            parent=self.root,
            title="导入坐标核对",
            filetypes=[("CSV / Excel", "*.csv *.xlsx *.xls"), ("全部", "*.*")],
        )
        if not path:
            return
        rows = parse_table(path)
        if not rows:
            messagebox.showinfo(APP_TITLE, "坐标表为空")
            return
        report = reconcile_placements(self.placements(), rows)
        self.show_markers = True
        delta_names = {(d.get("refdes") or "").upper() for d in report["delta"]}
        if delta_names:
            self._boxed = [
                i for i, p in enumerate(self.placements())
                if (p.refdes or "").upper() in delta_names
            ]
            self._redraw_boxes()
        self._redraw_labels()
        self.refresh_status()
        msg = (
            f"已核对 {report['matched']} 条\n"
            f"缺位号 {report['missing']}\n"
            f"XY 偏差 {len(report['delta'])} 条"
        )
        if report["delta"]:
            sample = "\n".join(
                f"{d['refdes']}: dx={d['dx']:.3f} dy={d['dy']:.3f}" for d in report["delta"][:8]
            )
            msg += "\n" + sample
        messagebox.showinfo(APP_TITLE, msg)

    def teach_inspect(self) -> None:
        rows = self.placements()
        issues = []
        for i, p in enumerate(rows):
            pads = list(getattr(p, "pads", None) or ())
            if not pads:
                issues.append((p.refdes or f"#{i+1}", "XY：无焊盘"))
                continue
            areas = [max(a[2] * a[3], 1e-6) for a in pads]
            if min(areas) < 0.04:
                issues.append((p.refdes or f"#{i+1}", "XY：小于焊盘最小面积比率"))
            if len(pads) >= 4:
                fp = pad_fingerprint(pads)
                if fp is not None and fp[1]:
                    radii = sorted(fp[1], reverse=True)
                    k = min(3, len(radii) - 1)
                    if radii[0] > 0 and (radii[0] - radii[k]) / radii[0] < 0.12:
                        issues.append((p.refdes or f"#{i+1}", "角度：未找到示教角度"))
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("520x320")
        tk.Label(win, text="自动示教 检查结果", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        if not issues:
            lb.insert(tk.END, "无错误")
        else:
            lb.insert(tk.END, "种类    机器    贴装    元件          图样名          错误内容")
            for name, err in issues[:200]:
                lb.insert(tk.END, f"错误    1       贴装    {name:12s}  {name:12s}  {err}")

    def open_front_back(self) -> None:
        rows = self.placements()
        if not rows:
            messagebox.showinfo(APP_TITLE, "请先抓取坐标")
            return
        xs = [p.x for p in rows]
        pitch = max(xs) - min(xs) + 10.0
        front, back = front_back_pair(rows, pitch_x=pitch)
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("960x520")
        tk.Label(win, text="正反拼板", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        body = tk.Frame(win, bg="#000")
        body.pack(fill=tk.BOTH, expand=True)
        left_c = tk.Canvas(body, bg="#000", width=460, height=360, highlightthickness=0)
        right_c = tk.Canvas(body, bg="#000", width=460, height=360, highlightthickness=0)
        left_c.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        right_c.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        photos = []
        if self.board_image is not None:
            from PIL import Image as _Image
            from PIL import ImageTk as _ImageTk
            src = self.board_image.copy()
            src.thumbnail((450, 340))
            pf = _ImageTk.PhotoImage(src, master=win)
            pb = _ImageTk.PhotoImage(src.transpose(_Image.FLIP_LEFT_RIGHT), master=win)
            photos.extend((pf, pb))
            left_c.create_image(8, 8, anchor="nw", image=pf)
            right_c.create_image(8, 8, anchor="nw", image=pb)

        def _dots(canvas, items, *, mirror: bool) -> None:
            if not items:
                return
            xs = [p.x for p in items]
            ys = [p.y for p in items]
            minx, maxx = min(xs), max(xs)
            miny, maxy = min(ys), max(ys)
            span = max(maxx - minx, maxy - miny, 1.0)
            s = 320.0 / span
            for p in items:
                x = (maxx + minx - p.x) if mirror else p.x
                px = 24 + (x - minx) * s
                py = 320 - (p.y - miny) * s
                canvas.create_oval(px - 2, py - 2, px + 2, py + 2, fill="#ffe14a", outline="", tags="dot")

        _dots(left_c, front, mirror=False)
        _dots(right_c, back, mirror=False)
        left_c.create_text(8, 350, text=f"主视图 正面 {len(front)}", fill="#ffe14a", anchor="sw", font=FONT_MONO)
        right_c.create_text(8, 350, text=f"子视图 反面 {len(back)}", fill="#ffe14a", anchor="sw", font=FONT_MONO)
        bar = tk.Frame(win)
        bar.pack(fill=tk.X, pady=4)
        tk.Button(bar, text="应用反面镜像", font=FONT_UI, command=lambda: self._mirror_layer("x")).pack(side=tk.LEFT, padx=8)
        self._dual_photos = photos
        self._dual_win = win

    def reverse_sot(self) -> None:
        rows = self.placements()
        targets = [i for i in self._boxed if 0 <= i < len(rows)]
        if not targets and self._sel_i is not None:
            targets = [self._sel_i]
        if not targets:
            targets = [i for i, p in enumerate(rows) if len(getattr(p, "pads", None) or ()) == 3]
        n = 0
        for i in targets:
            pose = sot23_from_pads(list(rows[i].pads or ()))
            if pose is None:
                continue
            item = rows[i]
            item.x, item.y, item.rotation = pose.x, pose.y, pose.rotation
            if not getattr(item, "part", ""):
                item.part = pose.kind
            n += 1
        self._redraw_labels()
        self._redraw_boxes()
        messagebox.showinfo(APP_TITLE, f"已反识别 {n} 颗 SOT")

    def open_bga_editor(self) -> None:
        rows = self.placements()
        item = None
        if self._sel_i is not None and 0 <= self._sel_i < len(rows):
            item = rows[self._sel_i]
        elif self._boxed:
            item = rows[self._boxed[0]]
        else:
            cands = [p for p in rows if len(getattr(p, "pads", None) or ()) >= 8]
            item = max(cands, key=lambda p: p.pad_count, default=None)
        if item is None or not item.pads:
            messagebox.showinfo(APP_TITLE, "请先选中球栅元件")
            return
        grid = bga_from_pads(list(item.pads))
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("520x420")
        tk.Label(win, text="随机球栅编辑", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        info = "未能拟合网格"
        if grid:
            info = (
                f"中心 ({grid.x:.3f},{grid.y:.3f})  "
                f"{grid.rows}x{grid.cols}  间距 {grid.pitch_x:.3f}/{grid.pitch_y:.3f}  "
                f"缺球 {len(grid.missing)}"
            )
            item.x, item.y = grid.x, grid.y
            item.part = item.part or f"BGA_{grid.rows}x{grid.cols}"
        tk.Label(win, text=info, font=FONT_MONO).pack(anchor="w", padx=8)
        cv = tk.Canvas(win, bg="#111", width=480, height=320, highlightthickness=0)
        cv.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        state = {"pads": list(item.pads)}

        def _redraw_balls() -> None:
            cv.delete("ball")
            pads = state["pads"]
            if not pads:
                return
            xs = [p[0] for p in pads]
            ys = [p[1] for p in pads]
            minx, maxx = min(xs), max(xs)
            miny, maxy = min(ys), max(ys)
            span = max(maxx - minx, maxy - miny, 1.0)
            s = 280 / span
            for x, y, w, h in pads:
                px = 40 + (x - minx) * s
                py = 300 - (y - miny) * s
                r = max(2, min(w, h) * s * 0.35)
                cv.create_oval(px - r, py - r, px + r, py + r, outline="#ffe14a", fill="#444", tags="ball")

        def _click_ball(evt) -> None:
            pads = state["pads"]
            if not pads:
                return
            xs = [p[0] for p in pads]
            ys = [p[1] for p in pads]
            minx, maxx = min(xs), max(xs)
            miny, maxy = min(ys), max(ys)
            span = max(maxx - minx, maxy - miny, 1.0)
            s = 280 / span
            best, bd = None, 18.0
            for i, (x, y, w, h) in enumerate(pads):
                px = 40 + (x - minx) * s
                py = 300 - (y - miny) * s
                d = ((evt.x - px) ** 2 + (evt.y - py) ** 2) ** 0.5
                if d < bd:
                    best, bd = i, d
            if best is None:
                return
            state["pads"].pop(best)
            _redraw_balls()

        def _apply_bga() -> None:
            item.pads = list(state["pads"])
            item.pad_count = len(item.pads)
            if grid:
                item.x, item.y = grid.x, grid.y
                item.part = item.part or f"BGA_{grid.rows}x{grid.cols}"
            self._redraw_labels()
            self._redraw_boxes()
            win.destroy()

        def _import_pos() -> None:
            path = filedialog.askopenfilename(
                parent=win,
                title="导入球位",
                filetypes=[("POS / CSV", "*.pos *.csv *.txt"), ("全部", "*.*")],
            )
            if not path:
                return
            balls = parse_pos_balls(path)
            if not balls:
                messagebox.showinfo(APP_TITLE, "球位表为空")
                return
            state["pads"] = balls
            _redraw_balls()

        def _export_pos() -> None:
            path = filedialog.asksaveasfilename(
                parent=win,
                title="导出球位",
                defaultextension=".pos",
                filetypes=[("POS", "*.pos"), ("CSV", "*.csv")],
            )
            if not path:
                return
            write_pos_balls(state["pads"], path)
            messagebox.showinfo(APP_TITLE, f"已导出 {len(state['pads'])} 个球位")

        def _add_ball() -> None:
            pads = state["pads"]
            if pads:
                cx = sum(p[0] for p in pads) / len(pads)
                cy = sum(p[1] for p in pads) / len(pads)
                sz = pads[0][2]
            else:
                cx, cy, sz = 0.0, 0.0, 0.45
            state["pads"].append((cx + 0.5, cy, sz, sz))
            _redraw_balls()

        def _copy_balls() -> None:
            self._bga_clip = list(state["pads"])

        def _paste_balls() -> None:
            clip = getattr(self, "_bga_clip", None) or []
            if not clip:
                return
            state["pads"] = list(clip)
            _redraw_balls()

        cv.bind("<Button-1>", _click_ball)
        bar = tk.Frame(win)
        bar.pack(pady=4)
        for lab, cmd in (
            ("导入球位", _import_pos),
            ("导出球位", _export_pos),
            ("添加", _add_ball),
            ("复制", _copy_balls),
            ("粘贴", _paste_balls),
            ("应用缺球", _apply_bga),
        ):
            tk.Button(bar, text=lab, font=FONT_UI, command=cmd).pack(side=tk.LEFT, padx=2)

        def _save_to_db(which: str) -> None:
            from .library import LibPart, upsert_part
            part = LibPart(
                name=getattr(item, "part", "") or item.refdes or "BGA",
                kind="倒装芯片",
                feeder="自动托盘交换器",
                width=float(item.width or 0),
                height=float(item.height or 0),
                library=str(getattr(item, "library", "") or ""),
                material=str(getattr(item, "material", "") or ""),
                extra={"pads": list(state["pads"])},
            )
            upsert_part(part, which, getattr(self, "_lib_root", None))
            messagebox.showinfo(APP_TITLE, f"已写入{'COMMON数据库' if which == 'common' else '用户数据库'}")

        def _open_db(which: str) -> None:
            from .library import load_db, apply_part
            parts = load_db(which, getattr(self, "_lib_root", None))
            dlg = tk.Toplevel(win)
            dlg.title(APP_TITLE)
            tk.Label(dlg, text="COMMON数据库" if which == "common" else "用户数据库", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
            lb = tk.Listbox(dlg, font=FONT_MONO, width=48)
            lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
            for part in parts:
                lb.insert(tk.END, f"{part.name}  {part.kind}  {part.width:.3f}x{part.height:.3f}")
            def _pick() -> None:
                sel = lb.curselection()
                if not sel:
                    return
                apply_part(item, parts[sel[0]])
                extra = parts[sel[0]].extra or {}
                if extra.get("pads"):
                    state["pads"] = [tuple(x) for x in extra["pads"]]
                    _redraw_balls()
                dlg.destroy()
            row = tk.Frame(dlg)
            row.pack(pady=4)
            tk.Button(row, text="设置", font=FONT_UI, command=_pick).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="复制&设置", font=FONT_UI, command=_pick).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="关闭", font=FONT_UI, command=dlg.destroy).pack(side=tk.LEFT, padx=2)

        dbbar = tk.Frame(win)
        dbbar.pack(pady=2)
        tk.Label(win, text="简易倒装芯片 / 标准片式元件 / 特殊形状", font=FONT_UI).pack()
        for lab, cmd in (
            ("用户数据库", lambda: _open_db("user")),
            ("COMMON数据库", lambda: _open_db("common")),
            ("设置", lambda: _save_to_db("user")),
            ("复制&设置", lambda: _save_to_db("common")),
            ("关闭", win.destroy),
        ):
            tk.Button(dbbar, text=lab, font=FONT_UI, command=cmd).pack(side=tk.LEFT, padx=2)
        _redraw_balls()
        self._redraw_labels()
