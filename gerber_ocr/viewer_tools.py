"""图纸窗口演示操作：选择/删除/存档/合并/正反拼板/BGA/SOT/快捷键。"""

from __future__ import annotations

import copy
import math
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

from PIL import Image, ImageTk

from .archive import apply_layer_snapshot, dump_archive, layer_snapshot, load_archive
from .fonts import mono_font, ui_font
from .layer_ops import transform_many, xor_masks
from .match import Placement
from .pad_geom import (
    cluster_lamp_quads,
    group_same_size,
    isolated_pad_indices,
    pad_hits_rect,
    pad_poly,
    pad_size_key,
    pads_obb,
)
from .packages import (
    BGA_KINDS,
    MOVE_STEPS,
    bga_ball_label,
    bga_from_pads,
    detect_tiles,
    estimate_rotation,
    apply_taught_angle,
    next_bga_ball,
    pad_fingerprint,
    invert_pick_angle,
    set_machine_fields,
    MACHINE_CONTROL_FIELDS,
    machine_control_values,
    apply_machine_control,
    parse_pos_balls,
    rotate_item,
    shift_item,
    similar_indices,
    sot23_from_pads,
    write_pos_balls,
)
from .render import mm_to_px
from .view_layers import COORD_KEY, add_image_layer, compose_side, layer_side
from .gerber import path_side
from .pipeline import run_pipeline
from .panel import front_back_pair, marks_from_tiles
from .yamaha import (
    NOZZLE_TYPES,
    WORK_TABLES,
    stamp_work_table,
    ysup_count_line,
    ysup_line_path,
    ysup_placement_line,
)
from .view_layers import ViewLayer

SHIFT = 0x0001
CTRL = 0x0004
ALT = 0x0008
MOD1 = 0x20000
FONT_UI = ui_font(10)
FONT_MONO = mono_font(10)
APP_TITLE = "Gerber 位号识别"
F5_STEPS = (0.5, 1.0, 5.0, 15.0, 45.0, 90.0)

TEACH_COL_SPECS = (
    ("kind", "种类", 8),
    ("machine", "机器", 12),
    ("mount", "贴装", 10),
    ("comp", "元件", 10),
    ("pattern", "图样名", 16),
    ("err", "错误内容", 0),
)


def _disp_w(s: str) -> int:
    return sum(2 if ord(ch) > 127 else 1 for ch in str(s))


def _pad_disp(s: str, width: int) -> str:
    s = str(s)
    return s + " " * max(0, width - _disp_w(s))


def teach_inspect_header() -> str:
    parts = []
    for _key, lab, width in TEACH_COL_SPECS:
        parts.append(_pad_disp(lab, width) if width else lab)
    return "".join(parts)


def teach_inspect_row(n: int, idx: int, name: str, err: str, machine: str = "", mount: str = "") -> str:
    vals = {
        "kind": f"{int(n)}错误",
        "machine": machine or "",
        "mount": mount or "",
        "comp": "元件 " + str(int(idx) + 1),
        "pattern": name or "",
        "err": err or "",
    }
    parts = []
    for key, _lab, width in TEACH_COL_SPECS:
        parts.append(_pad_disp(vals[key], width) if width else vals[key])
    return "".join(parts)


def item_base_place(item) -> tuple[str, str]:
    extra = dict(getattr(item, "extra", None) or {})

    def _num(val, fallback: str) -> str:
        if val is None or val == "":
            return fallback
        try:
            return f"{float(val):g}"
        except (TypeError, ValueError):
            return str(val)

    base = extra.get("base_angle", extra.get('基准角', 0))
    place = extra.get("place_angle", extra.get('放置角', getattr(item, "rotation", 0)))
    return _num(base, "0"), _num(place, "0")


def collect_teach_issues(rows) -> list:
    issues = []
    for i, p in enumerate(rows):
        pads = list(getattr(p, "pads", None) or ())
        extra = dict(getattr(p, "extra", None) or {})
        machine = str(extra.get("machine") or extra.get("line") or "")
        mount = str(extra.get("mount") or extra.get("run_mode") or "")
        if "/" in mount:
            mount = mount.split("/", 1)[0]
        lib = str(getattr(p, "library", "") or "").strip()
        ref = str(getattr(p, "refdes", "") or "").strip()
        part = str(getattr(p, "part", "") or "").strip()
        if lib and ref:
            name = f"{lib}{ref}"
        else:
            name = part or ref or f"#{i + 1}"
        if not pads:
            issues.append((i, name, "角度：未找到示教角度。XY：因无法继续而未执行", machine, mount))
            continue
        areas = [max(a[2] * a[3], 1e-6) for a in pads]
        if min(areas) < 0.04:
            issues.append((i, name, "XY：小于焊盘最小面积比率", machine, mount))
        if 3 <= len(pads) <= 8:
            fp = pad_fingerprint(pads)
            if fp is not None and fp[1]:
                radii = sorted(fp[1], reverse=True)
                k = min(3, len(radii) - 1)
                if radii[0] > 0 and (radii[0] - radii[k]) / radii[0] < 0.12:
                    issues.append((i, name, "角度：未找到示教角度。XY：因无法继续而未执行", machine, mount))
    return issues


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
        self._gfx_sel: list[int] = []
        self._layer_prims: list = []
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
        self._move_step_i = 0
        self._follow_rotate = False
        self._follow_job = None
        self._follow_ang = None
        self._arr_hidden = True
        self._bga_clip = []
        self._back_placements = None
        self._back_result = None
        self._move_lbl = None
        self._cross_frozen = False
        self._nav_sort = "refdes"
        self._ocr_zoom = 1.0
        self._machine_control = machine_control_values()
        self._mc_win = None
        self._drag_kind = None
        self._overlay_align_src = None
        self._overlay_align_origin = None
        self._overlay_align_msg = ""
        self._overlay_align_done = False
        self._tile_win = None
        self._tile_list = None
        self._tiles = []
        self._tile_i = 0
        self._board_entry = 0.0
        self._board_entry_lbl = None
        self._board_entry_win = None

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
        root.bind("<Alt-Shift-X>", lambda e: self._mirror_under_cursor("x"))
        root.bind("<Alt-Shift-Y>", lambda e: self._mirror_under_cursor("y"))
        root.bind("<Alt-u>", lambda e: self.toggle_ocr_correction())
        root.bind("<Alt-U>", lambda e: self.toggle_ocr_correction())
        root.bind("<F5>", lambda e: self._overlay_angle(+1))
        root.bind("<F6>", lambda e: self._overlay_angle(-1))
        root.bind("<F8>", lambda e: self._set_origin_at_cross())
        root.bind("<F7>", lambda e: self.teach_inspect())
        root.bind("<F9>", lambda e: self._teach_at_cross())
        root.bind("<F10>", lambda e: self.toggle_array_panel())
        root.bind("<Shift-F10>", lambda e: self._show_panel_info())
        root.bind("<F4>", lambda e: self.jump_to_center())
        root.bind("<F12>", lambda e: self.export_dialog())
        root.bind("<Alt-z>", lambda e: self._set_origin_at_cross())
        root.bind("<Alt-Z>", lambda e: self._set_origin_at_cross())
        root.bind("<Alt-f>", lambda e: self.find_component())
        root.bind("<Alt-F>", lambda e: self.find_component())
        root.bind("<Alt-g>", lambda e: self.goto_index())
        root.bind("<Alt-G>", lambda e: self.goto_index())
        root.bind("<Alt-q>", lambda e: self.cycle_nav_sort())
        root.bind("<Alt-Q>", lambda e: self.cycle_nav_sort())
        root.bind("<space>", self.toggle_cross_lock)
        root.bind("<Key-1>", lambda e: self.set_move_step(MOVE_STEPS[0], e))
        root.bind("<Key-2>", lambda e: self.set_move_step(MOVE_STEPS[1], e))
        root.bind("<Key-3>", lambda e: self.set_move_step(MOVE_STEPS[2], e))
        root.bind("<Alt-r>", lambda e: self.rotate_board_entry())
        root.bind("<Alt-R>", lambda e: self.rotate_board_entry())
        self.canvas.bind("<ButtonPress-3>", self._right_press)
        self.canvas.bind("<B3-Motion>", self._right_move)
        self.canvas.bind("<ButtonRelease-3>", self._right_release)

    def _build_demo_toolbar(self) -> None:
        host = getattr(self, "_toolbar_host", None) or self.root
        bar = tk.Frame(host, bg="#1c1c1c")
        if host is self.root:
            bar.place(relx=1.0, x=-8, y=4, anchor="ne")
        else:
            bar.pack(fill=tk.X)
        self.side = bar
        items = (
            ("打开文件", self.open_import, "#3a6ea5"),
            ("清空图层", self.clear_layers, "#c46a2b"),
            ("合并", self.merge_visible_layers, "#3a8a4a"),
            ("PDF", self.export_dialog, "#8a4a8a"),
            ("存档", self.save_archive, "#2a6a9a"),
            ("读档", self.load_archive, "#2a6a6a"),
            ("抓坐标", self.grab_coords, "#6a4a2a"),
            ("识别", self.recognize, "#4a6a2a"),
            ("导出", self.export_dialog, "#5a4a6a"),
        )
        self.btn_open = self.btn_grab = self.btn_rec = self.btn_exp = None
        for text, cmd, bg in items:
            btn = tk.Button(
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
            )
            btn.pack(side=tk.LEFT, padx=2)
            if text == "打开文件":
                self.btn_open = btn
            elif text == "抓坐标":
                self.btn_grab = btn
            elif text == "识别":
                self.btn_rec = btn
            elif text == "导出":
                self.btn_exp = btn
        self._sel_pad_lbl = tk.Label(bar, text="已选焊盘:0", fg="#ff9a3a", bg="#1c1c1c", font=FONT_MONO)
        self._sel_pad_lbl.pack(side=tk.LEFT, padx=8)
        self._sel_comp_lbl = tk.Label(bar, text="已选元件:0", fg="#7dff7d", bg="#1c1c1c", font=FONT_MONO)
        self._sel_comp_lbl.pack(side=tk.LEFT, padx=4)

        foot_host = getattr(self, "_status_host", None) or self.root
        foot = tk.Frame(foot_host, bg="#111111")
        if foot_host is self.root:
            foot.place(relx=0.0, rely=1.0, y=-22, relwidth=1.0, height=22)
        else:
            foot.pack(fill=tk.X)
        self._rel_lbl = tk.Label(
            foot,
            text="相对坐标: (0.000, 0.000) [基准（0.000,0.000）]",
            fg="#dddddd",
            bg="#111111",
            font=FONT_MONO,
            anchor="w",
        )
        self._status_meta = tk.Label(
            foot,
            text="库号码[] 物料编码[] 规格型号[] 角度[] [焊盘]基准角[]放置角[]",
            fg="#c8c8c8",
            bg="#111111",
            font=FONT_MONO,
            anchor="e",
        )
        # Pack RIGHT first (GerView: coords left, meta right). LEFT+RIGHT
        # packed the other way collide in the middle when the bar is tight.
        self._status_meta.pack(side=tk.RIGHT, padx=8)
        self._rel_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)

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

    def _measure_text(self) -> str:
        rows = self.placements()
        pts = []
        for i, j in getattr(self, "_pad_sel", []) or []:
            if not (0 <= i < len(rows)):
                continue
            pads = list(getattr(rows[i], "pads", None) or ())
            if 0 <= j < len(pads):
                pts.append((float(pads[j][0]), float(pads[j][1])))
        if len(pts) < 2 and getattr(self, "_boxed", None):
            for i in self._boxed:
                if 0 <= i < len(rows):
                    pts.append((float(rows[i].x), float(rows[i].y)))
        extra = ""
        if getattr(self, "_cross_frozen", False):
            extra += "  锁定十字"
        msg = getattr(self, "_overlay_align_msg", "") or ""
        if msg:
            extra += "  " + msg
        mode = getattr(self, "_nav_sort", "refdes")
        if mode and mode != "refdes":
            extra += "  " + mode
        if len(pts) == 2:
            dx = pts[1][0] - pts[0][0]
            dy = pts[1][1] - pts[0][1]
            return f"  测距 {math.hypot(dx, dy):.3f} mm" + extra
        if pts:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            return f"  中心 ({cx:.3f},{cy:.3f})" + extra
        return extra

    def refresh_demo_status(self) -> None:
        n_comp = len(getattr(self, "_boxed", []) or [])
        n_pad = len(getattr(self, "_pad_sel", []) or []) + len(getattr(self, "_gfx_sel", []) or [])
        if self._sel_pad_lbl is not None:
            pad_txt = f"已选焊盘:{n_pad}"
            if n_pad:
                all_keys = self._all_pad_keys()
                n_prims = len(getattr(self, "_layer_prims", []) or [])
                if (all_keys and len(self._pad_sel) >= len(all_keys)) or (
                    n_prims and len(getattr(self, "_gfx_sel", []) or []) >= n_prims
                ):
                    pad_txt = f"已全选 已选焊盘:{n_pad}"
            self._sel_pad_lbl.config(text=pad_txt)
        if self._sel_comp_lbl is not None:
            self._sel_comp_lbl.config(text=f"已选元件:{n_comp}")
        layer_lbl = getattr(self, "layer_lbl", None)
        if layer_lbl is not None and hasattr(self, "_layer_caption"):
            try:
                layer_lbl.config(text=self._layer_caption())
            except tk.TclError:
                pass
        item = None
        rows = self.placements()
        if self._sel_i is not None and 0 <= self._sel_i < len(rows):
            item = rows[self._sel_i]
        elif self._boxed and 0 <= self._boxed[0] < len(rows):
            item = rows[self._boxed[0]]
        if self._status_meta is not None:
            if item is None:
                self._status_meta.config(
                    text="元件定位0/0:库号码[]物料编码[]规格型号[]角度[][焊盘]基准角[]放置角[]" + self._measure_text()
                )
            else:
                loc_i = (self._sel_i if self._sel_i is not None else (self._boxed[0] if self._boxed else 0)) + 1
                self._status_meta.config(
                    text=(
                        f"元件定位{loc_i}/{len(rows)}:{item.refdes or ''}"
                        f"库号码[{getattr(item, 'library', '') or ''}]"
                        f"物料编码[{getattr(item, 'material', '') or ''}]"
                        f"规格型号[{getattr(item, 'part', '') or ''}]"
                        f"角度{item.rotation:.0f}°[焊盘{item.pad_count}]"
                        f"基准角{item_base_place(item)[0]}放置角{item_base_place(item)[1]}"
                        f"{self._measure_text()}"
                    )
                )
        self._sync_rel_label(*getattr(self, "cross", (0, 0)))
        step = MOVE_STEPS[getattr(self, "_move_step_i", 0) % len(MOVE_STEPS)]
        move_s = f"移动量 {step:.3f} mm"
        if getattr(self, "_follow_rotate", False):
            move_s += "  跟随鼠标旋转"
        step_deg = F5_STEPS[getattr(self, "_f5_i", 0) % len(F5_STEPS)]
        move_s += f"  F5步进 {step_deg:g}"
        move_s += chr(176)
        lbl = getattr(self, "_move_lbl", None)
        if lbl is not None:
            try:
                lbl.config(text=move_s)
            except tk.TclError:
                pass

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
                text=f"绝对坐标: ({x:.3f}, {y:.3f}) [基准（{ox:.3f},{oy:.3f}）]"
            )
        else:
            self._rel_lbl.config(
                text=f"相对坐标: ({x - ox:.3f}, {y - oy:.3f}) [基准（{ox:.3f},{oy:.3f}）]"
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
        prims = getattr(self, "_layer_prims", []) or []
        if prims:
            self._gfx_sel = list(range(len(prims)))
            self._pad_sel = []
        else:
            self._pad_sel = self._all_pad_keys()
            self._gfx_sel = []
        self._select_mm = None
        self._redraw_boxes()
        self.refresh_demo_status()

    def _clear_graphics(self) -> None:
        self._pad_sel = []
        self._gfx_sel = []
        self._redraw_boxes()
        self.refresh_demo_status()

    def _invert_graphics(self) -> None:
        prims = getattr(self, "_layer_prims", []) or []
        if prims:
            cur = set(self._gfx_sel)
            self._gfx_sel = [i for i in range(len(prims)) if i not in cur]
            self._pad_sel = []
        else:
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
        self._flash_sel(
            "状态栏显示绝对坐标" if self._coord_mode == "abs" else "状态栏显示相对坐标"
        )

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
        xmin, ymin, xmax, ymax = self._canvas_rect_to_mm(x0, y0, x1, y1)
        lookup = getattr(self, "_shape_near", None)
        hit = []
        for i, item in enumerate(self.placements()):
            for j, pad in enumerate(getattr(item, "pads", None) or ()):
                px, py, w, h = pad[0], pad[1], pad[2], pad[3]
                shp = None
                if callable(lookup):
                    shp = lookup(px, py, max(w, h, 0.8) * 0.9 + 0.45)
                if pad_hits_rect((px, py, w, h), xmin, ymin, xmax, ymax, shp):
                    hit.append((i, j))
        return hit

    def _nearest_pad_key(self, x: float, y: float):
        best = None
        for i, item in enumerate(self.placements()):
            for j, pad in enumerate(getattr(item, "pads", None) or ()):
                d = math.hypot(float(pad[0]) - x, float(pad[1]) - y)
                rad = max(float(pad[2]), float(pad[3]), 0.4) * 0.75 + 0.15
                if d <= rad and (best is None or d < best[0]):
                    best = (d, i, j)
        return None if best is None else (best[1], best[2])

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
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已删除鼠标下元件")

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
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已删除焊盘")

    def _undo_pads(self, _evt=None):
        if not self._pad_undo or self.result is None:
            return "break"
        self.result.placements = self._pad_undo.pop()
        self._redraw_boxes()
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("撤销已删除焊盘")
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
        graphic.add_command(label="元件中心对齐焊盘", command=self._align_components_to_pad_obb)
        graphic.add_command(label="提取选中焊盘中心", command=self._extract_selected_pads_to_components)
        graphic.add_command(label="提取相同尺寸焊盘", command=self._extract_same_size_pads)
        graphic.add_command(label="提取孤立焊盘", command=self._extract_isolated_pads)
        graphic.add_command(label="一键提取灯板", command=self._extract_lamp_quads)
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
        comp.add_command(label="元件中心对齐焊盘", command=self._align_components_to_pad_obb)
        comp.add_command(label="提取选中焊盘中心", command=self._extract_selected_pads_to_components)
        menu.add_cascade(label="元件动作", menu=comp)
        menu.add_command(label="拼块识别", command=self._show_panel_info)
        menu.add_command(label="复制画面", command=self.copy_view)
        menu.add_command(label="到剪贴板", command=self.copy_coords_clip)
        menu.add_command(label="编辑元件", command=lambda: self.edit_component())
        menu.add_command(label="机器控制", command=self.open_machine_control)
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

    def _begin_marquee_mods(self, evt) -> None:
        self._marquee_add = evt_shift(evt) or evt_alt(evt)
        if evt_ctrl(evt):
            self._drag_kind = "component"
        elif evt_alt(evt):
            self._drag_kind = "graphic"
        else:
            self._drag_kind = None

    def _active_sel_kind(self) -> str:
        return getattr(self, "_drag_kind", None) or getattr(self, "_sel_kind", "both") or "both"

    def _right_press(self, evt) -> None:
        from .view_input import apply_overlay_xy

        apply_overlay_xy(self.canvas, evt)
        self._r_origin = (evt.x, evt.y)
        self._r_drag = False
        self._begin_marquee_mods(evt)

    def _right_move(self, evt) -> None:
        from .view_input import apply_overlay_xy

        apply_overlay_xy(self.canvas, evt)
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

    def _right_release(self, evt) -> None:
        from .view_input import apply_overlay_xy

        apply_overlay_xy(self.canvas, evt)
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
        widget = getattr(evt, "widget", None) if evt is not None else None
        if widget is not None and widget is getattr(self, "canvas", None) and hasattr(evt, "x"):
            cx, cy = evt.x, evt.y
        self.origin_mm = self._canvas_to_mm(cx, cy)
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已设零点")
        lbl = getattr(self, "coord_lbl", None)
        if lbl is not None:
            ox, oy = self.origin_mm
            try:
                lbl.config(text=f"({ox:.2f}, {oy:.2f})")
            except tk.TclError:
                pass

    def _overlay_layer(self):
        layers = getattr(self, "view_layers", []) or []
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers) and not bool(getattr(layers[i], "selectable", True)):
            return layers[i]
        return None

    def _teach_at_cross(self) -> None:
        cx, cy = getattr(self, "cross", (0, 0))
        pt = self._canvas_to_mm(cx, cy)
        self._teach = pt
        layer = self._overlay_layer()
        done = bool(getattr(self, "_overlay_align_done", False))
        msg = getattr(self, "_overlay_align_msg", "") or ""
        if msg in ("图纸已旋转对齐", "已示教位置"):
            done = True
            self._overlay_align_done = True
        if layer is not None and not done:
            src = getattr(self, "_overlay_align_src", None)
            origin = getattr(self, "_overlay_align_origin", None)
            if src is None and origin is None:
                self._overlay_align_src = pt
                self._overlay_align_msg = "已记下对齐点1，再按F9记下点2"
                self.refresh_demo_status()
                return
            if src is not None and origin is None:
                self.shift_overlay(pt[0] - src[0], pt[1] - src[1])
                self._overlay_align_src = None
                self._overlay_align_origin = pt
                self._overlay_align_msg = "图纸已对齐"
                self.refresh_demo_status()
                flash = getattr(self, "_flash_hud", None)
                if callable(flash):
                    flash("图纸已对齐")
                return
            if src is None and origin is not None:
                self._overlay_align_src = pt
                self._overlay_align_msg = "已记下旋转点1，再按F9记下点2"
                self.refresh_demo_status()
                return
            import math
            ox, oy = origin
            a0 = math.atan2(src[1] - oy, src[0] - ox)
            a1 = math.atan2(pt[1] - oy, pt[0] - ox)
            delta = (math.degrees(a1 - a0) + 360.0) % 360.0
            layer.angle = (float(getattr(layer, "angle", 0.0) or 0.0) + delta) % 360.0
            self._overlay_align_src = None
            self._overlay_align_origin = None
            self._overlay_align_done = True
            self._overlay_align_msg = "图纸已旋转对齐"
            changed = getattr(self, "_on_view_layers_changed", None)
            if callable(changed):
                changed()
            self.refresh_demo_status()
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("图纸已旋转对齐")
            return
        self._overlay_align_src = None
        self._overlay_align_origin = None
        self._teach_component_at(pt)

    def _restart_overlay_align(self) -> None:
        self._overlay_align_src = None
        self._overlay_align_origin = None
        self._overlay_align_done = False
        self._overlay_align_msg = "已导入图纸，F9两点对齐"
        self._teach_at_cross()

    def _teach_component_at(self, pt) -> None:
        x, y = pt
        idxs = list(self._selected_indices()) if hasattr(self, "_selected_indices") else []
        if not idxs:
            i = self._nearest_index(x, y)
            if i is not None:
                idxs = [i]
        if idxs and self.result is not None:
            seed = idxs[0]
            item = self.result.placements[seed]
            dx, dy = x - float(item.x), y - float(item.y)
            for i in idxs:
                if 0 <= i < len(self.result.placements):
                    p = self.result.placements[i]
                    p.x = float(p.x) + dx
                    p.y = float(p.y) + dy
            self._sel_i = seed
            self._overlay_align_msg = "已示教位置"
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("已示教位置")
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()

    def _overlay_angle(self, sign: int) -> None:
        step = F5_STEPS[self._f5_i % len(F5_STEPS)]
        self._f5_i += 1
        layers = getattr(self, "view_layers", []) or []
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if 0 <= i < len(layers) and not bool(getattr(layers[i], "selectable", True)):
            layers[i].angle = (float(getattr(layers[i], "angle", 0.0) or 0.0) + sign * step) % 360
            changed = getattr(self, "_on_view_layers_changed", None)
            if callable(changed):
                changed()
        else:
            self._nudge_angle(sign * step)
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"F5步进 {step:g}")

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

    def _image_center_mm(self) -> tuple[float, float]:
        img = getattr(self, "board_image", None)
        origin = getattr(self, "origin", (0.0, 0.0, 0.0, 0.0))
        ppm = float(getattr(self, "ppm", 1.0) or 1.0)
        xmin = float(origin[0] if origin else 0.0)
        ymin = float(origin[1] if origin and len(origin) > 1 else 0.0)
        if img is None:
            return xmin, ymin
        h = max(int(img.height), 1)
        w = max(int(img.width), 1)
        cx = xmin + (w / 2.0) / max(ppm, 1e-6)
        cy = ymin + ((h - 1) - (h / 2.0)) / max(ppm, 1e-6)
        return cx, cy

    def _sync_board_entry_lbl(self) -> None:
        deg = float(getattr(self, "_board_entry", 0.0) or 0.0) % 360.0
        lbl = getattr(self, "_board_entry_lbl", None)
        if lbl is not None:
            try:
                lbl.config(text="进板 {0:g}".format(deg) + chr(176))
            except tk.TclError:
                pass
        cur = int(round(deg)) % 360
        for value, btn in (getattr(self, "_board_entry_btns", None) or {}).items():
            on = int(value) == cur
            try:
                btn.configure(bg="#f2e14a" if on else "#e8e8e8", fg="#111111")
            except tk.TclError:
                pass

    def set_board_entry(self, deg: float) -> None:
        """Switch board-entry to an absolute 0/90/180/270 orientation."""
        target = (float(deg) % 360.0 + 360.0) % 360.0
        cur = float(getattr(self, "_board_entry", 0.0) or 0.0) % 360.0
        delta = (target - cur) % 360.0
        self._board_entry = target
        if abs(delta) > 1e-9:
            layers = getattr(self, "view_layers", []) or []
            for layer in layers:
                if getattr(layer, "kind", "") == "gerber":
                    layer.angle = (float(getattr(layer, "angle", 0.0) or 0.0) + float(delta)) % 360
            changed = getattr(self, "_on_view_layers_changed", None)
            if callable(changed):
                changed()
            if self.result is not None and self.result.placements:
                ox, oy = self._image_center_mm()
                self.result.placements = transform_many(
                    self.result.placements, angle=float(delta), origin=(ox, oy)
                )
                self._redraw_labels()
                self._redraw_boxes()
        self.refresh_demo_status()
        self._sync_board_entry_lbl()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("进板方式 {0:g}".format(target) + chr(176))

    def rotate_board_entry(self, angle: float = 90.0) -> None:
        """Tutorial 11: Alt+R steps board-entry by 90 deg (0-90-180-270)."""
        cur = float(getattr(self, "_board_entry", 0.0) or 0.0)
        self.set_board_entry((cur + float(angle)) % 360.0)

    def open_board_entry(self) -> None:
        prev = getattr(self, "_board_entry_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("280x240")
        tk.Label(win, text="进板方式", font=FONT_UI).pack(anchor="w", padx=8, pady=6)
        cur = int(round(float(getattr(self, "_board_entry", 0.0) or 0.0)) % 360)
        if cur not in (0, 90, 180, 270):
            cur = 0
        var = tk.IntVar(value=cur)
        for deg in (0, 90, 180, 270):
            tk.Radiobutton(
                win, text=f"{deg}" + chr(176), variable=var, value=int(deg), font=FONT_UI
            ).pack(anchor="w", padx=16)

        def _ok() -> None:
            self.set_board_entry(float(var.get()))
            win.destroy()

        bar = tk.Frame(win)
        bar.pack(pady=8)
        tk.Button(bar, text="确定", command=_ok, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="取消", command=win.destroy, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        self._board_entry_win = win
        win._entry_var = var

    def _mirror_under_cursor(self, axis: str = "x") -> None:
        if self.result is None:
            return
        i = self._sel_i if self._sel_i is not None else None
        if i is None:
            i = self._nearest_index(*self._canvas_to_mm(*getattr(self, "cross", (0, 0))))
        flash = getattr(self, "_flash_hud", None)
        if i is None:
            if callable(flash):
                flash("没有元件")
            return
        item = self.result.placements[i]
        ox, oy = float(item.x), float(item.y)
        self.result.placements = transform_many(
            self.result.placements,
            mirror_x=(axis == "x"),
            mirror_y=(axis == "y"),
            origin=(ox, oy),
            indices=[i],
        )
        self._redraw_labels()
        self._redraw_boxes()
        if callable(flash):
            flash("镜像X" if axis == "x" else "镜像Y")

    def _custom_rotate(self) -> None:
        raw = simpledialog.askstring("自定义旋转", "图层旋转角度（度）:", parent=self.root)
        if not raw:
            return
        try:
            ang = float(raw)
        except ValueError:
            return
        layers = getattr(self, "view_layers", [])
        i = int(getattr(self, "_layer_sel", 0) or 0)
        overlay = 0 <= i < len(layers) and not bool(getattr(layers[i], "selectable", True))
        if overlay:
            layers[i].angle = (float(getattr(layers[i], "angle", 0.0) or 0.0) + ang) % 360
            changed = getattr(self, "_on_view_layers_changed", None)
            if callable(changed):
                changed()
        elif self.result is not None:
            ox, oy = self.origin_mm
            if self._sel_i is not None and 0 <= self._sel_i < len(self.result.placements):
                item = self.result.placements[self._sel_i]
                ox, oy = item.x, item.y
            idxs = list(self._boxed) or None
            self.result.placements = transform_many(
                self.result.placements, angle=ang, origin=(ox, oy), indices=idxs
            )
            self._redraw_labels()
            self._redraw_boxes()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"自定义旋转 {ang:g}")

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
            self._flash_sel("未识别到拼块（需要重复间距的阵列）")
            return
        filled = marks_from_tiles(tiles)
        self._marks = filled
        if hasattr(self, "_mark_vars"):
            for i, mark in enumerate(filled):
                if i < len(self._mark_vars):
                    vx, vy, vr = self._mark_vars[i]
                    vx.set(f"{mark['x']:.2f}")
                    vy.set(f"{mark['y']:.2f}")
                    vr.set(f"{mark['r']:.2f}")
        self._tiles = list(tiles)
        self._open_tile_win()
        self._jump_tile(0)

    def _open_tile_win(self) -> None:
        prev = getattr(self, "_tile_win", None)
        if prev is not None:
            try:
                if prev.winfo_exists():
                    self._fill_tile_list()
                    prev.deiconify()
                    prev.lift()
                    return
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("420x320")
        tk.Label(win, text="拼块信息", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        self._tile_list = lb
        self._tile_win = win

        def _on_sel(_evt=None):
            if getattr(self, "_tile_filling", False):
                return
            sel = lb.curselection()
            if sel and int(sel[0]) != int(getattr(self, "_tile_i", -1)):
                self._jump_tile(int(sel[0]))

        def _move(delta, _evt=None):
            tiles = getattr(self, "_tiles", None) or []
            if not tiles:
                return "break"
            i = int(getattr(self, "_tile_i", 0) or 0) + delta
            i = max(0, min(len(tiles) - 1, i))
            self._jump_tile(i)
            return "break"

        lb.bind("<<ListboxSelect>>", _on_sel)
        lb.bind("<Up>", lambda e: _move(-1, e))
        lb.bind("<Down>", lambda e: _move(1, e))
        win.bind("<Up>", lambda e: _move(-1, e))
        win.bind("<Down>", lambda e: _move(1, e))
        win.bind("<F10>", lambda e: self.toggle_array_panel())

        def _on_destroy(_e=None):
            if getattr(self, "_tile_win", None) is win:
                self._tile_win = None

        win.bind("<Destroy>", _on_destroy, add="+")
        self._fill_tile_list()

    def _fill_tile_list(self) -> None:
        lb = getattr(self, "_tile_list", None)
        tiles = getattr(self, "_tiles", None) or []
        if lb is None:
            return
        try:
            self._tile_filling = True
            lb.delete(0, tk.END)
            for t in tiles:
                lb.insert(
                    tk.END,
                    f"拼块 {t.index + 1}: 原点 ({t.x:.3f},{t.y:.3f}) 元件 {t.count}",
                )
            if tiles:
                lb.selection_clear(0, tk.END)
                lb.selection_set(0)
                lb.activate(0)
        except tk.TclError:
            pass
        finally:
            self._tile_filling = False

    def _jump_tile(self, i: int) -> None:
        tiles = getattr(self, "_tiles", None) or []
        if not (0 <= i < len(tiles)):
            return
        t = tiles[i]
        self._tile_i = i
        self.origin_mm = (float(t.x), float(t.y))
        self._overlay_align_msg = f"拼块 {t.index + 1} 原点"
        jump = getattr(self, "highlight", None)
        if callable(jump):
            jump(float(t.x), float(t.y), index=None)
        cx, cy = self._mm_to_canvas(float(t.x), float(t.y))
        self.cross = (cx, cy)
        sync = getattr(self, "_sync_cross", None)
        if callable(sync):
            sync()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"拼块 {t.index + 1} 原点")
        lb = getattr(self, "_tile_list", None)
        if lb is not None:
            try:
                self._tile_filling = True
                lb.selection_clear(0, tk.END)
                lb.selection_set(i)
                lb.activate(i)
                lb.see(i)
            except tk.TclError:
                pass
            finally:
                self._tile_filling = False

    def _entry_focused(self, evt=None) -> bool:
        try:
            w = getattr(evt, "widget", None) if evt is not None else None
            if w is None:
                w = self.root.focus_get()
            return w is not None and w.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry")
        except Exception:
            return False

    def toggle_cross_lock(self, evt=None):
        if self._entry_focused(evt):
            return
        self._cross_frozen = not bool(getattr(self, "_cross_frozen", False))
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("锁定十字" if self._cross_frozen else "十字跟随")
        return "break"

    def jump_to_center(self, evt=None):
        rows = self.placements()
        pts = []
        for i, j in getattr(self, "_pad_sel", []) or []:
            if not (0 <= i < len(rows)):
                continue
            pads = list(getattr(rows[i], "pads", None) or ())
            if 0 <= j < len(pads):
                pts.append((float(pads[j][0]), float(pads[j][1])))
        if len(pts) < 1:
            for i in list(getattr(self, "_boxed", []) or []) or (
                [self._sel_i] if getattr(self, "_sel_i", None) is not None else []
            ):
                if i is None or not (0 <= i < len(rows)):
                    continue
                pts.append((float(rows[i].x), float(rows[i].y)))
        if not pts:
            return
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        cx, cy = self._mm_to_canvas(mx, my)
        cw = max(self.canvas.winfo_width(), 2)
        ch = max(self.canvas.winfo_height(), 2)
        self._shift_pan(cw / 2 - cx, ch / 2 - cy)
        cx, cy = self._mm_to_canvas(mx, my)
        self.cross = (cx, cy)
        self._sync_cross()
        self.coord_lbl.config(text=f"({mx:.2f}, {my:.2f})")
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"中心 ({mx:.3f},{my:.3f})")

    def _nav_order_indices(self) -> list[int]:
        rows = self.placements()
        order = list(range(len(rows)))
        mode = getattr(self, "_nav_sort", "refdes") or "refdes"
        if mode == "x":
            order.sort(key=lambda i: (rows[i].x, rows[i].y, i))
        elif mode == "y":
            order.sort(key=lambda i: (rows[i].y, rows[i].x, i))
        else:
            from gerber_ocr.desktop import _refdes_sort_key
            order.sort(key=lambda i: _refdes_sort_key(rows[i].refdes, i))
        return order

    def _focus_index(self, i: int) -> None:
        rows = self.placements()
        if not (0 <= i < len(rows)):
            return
        self._sel_i = i
        self._boxed = [i]
        item = rows[i]
        cx, cy = self._mm_to_canvas(item.x, item.y)
        cw = max(self.canvas.winfo_width(), 2)
        ch = max(self.canvas.winfo_height(), 2)
        self._shift_pan(cw / 2 - cx, ch / 2 - cy)
        self.highlight(item.x, item.y, index=i)
        self._redraw_boxes()
        self.refresh_demo_status()
        dlg = getattr(self, "ocr_dlg", None)
        if dlg is not None:
            dlg.show_placement(i)

    def _step_component(self, delta: int) -> None:
        order = self._nav_order_indices()
        if not order:
            return
        cur = getattr(self, "_sel_i", None)
        if cur is None and getattr(self, "_boxed", None):
            cur = self._boxed[0]
        try:
            pos = order.index(cur)
        except ValueError:
            pos = 0
        self._focus_index(order[(pos + delta) % len(order)])

    def find_component(self, evt=None):
        if self._entry_focused(evt):
            return
        raw = simpledialog.askstring(APP_TITLE, "查找元件", parent=self.root)
        if not raw:
            return
        key = raw.strip().upper()
        rows = self.placements()
        hit = next((i for i, p in enumerate(rows) if (p.refdes or "").upper() == key), None)
        if hit is None:
            hit = next((i for i, p in enumerate(rows) if key in (p.refdes or "").upper()), None)
        if hit is None:
            self._flash_sel("未找到元件 " + raw)
            return
        self._focus_index(hit)

    def goto_index(self, evt=None):
        if self._entry_focused(evt):
            return
        self.open_placement_list()

    def _jump_to_number(self, raw) -> None:
        try:
            n = int(float(str(raw).strip()))
        except (TypeError, ValueError):
            return
        rows = self.placements()
        if 1 <= n <= len(rows):
            self._focus_index(n - 1)
            return
        if 0 <= n < len(rows):
            self._focus_index(n)

    def open_placement_list(self) -> None:
        rows = self.placements()
        if not rows:
            self._flash_sel("请先抓取坐标")
            return
        old = getattr(self, "_list_win", None)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.destroy()
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("980x440")
        tk.Label(win, text="跳到序号", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        bar = tk.Frame(win)
        bar.pack(fill=tk.X, padx=8)
        var = tk.StringVar()
        tk.Entry(bar, textvariable=var, width=8, font=FONT_MONO).pack(side=tk.LEFT)
        tk.Button(
            bar, text="跳到序号", font=FONT_UI, command=lambda: self._jump_to_number(var.get())
        ).pack(side=tk.LEFT, padx=6)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        cur = getattr(self, "_sel_i", None)
        for i, p in enumerate(rows):
            lb.insert(tk.END, ysup_placement_line(i, p, current=(i == cur)))
        if cur is not None and 0 <= cur < len(rows):
            lb.see(cur)
            lb.selection_set(cur)

        def _pick(_evt=None):
            sel = lb.curselection()
            if not sel:
                return
            self._focus_index(int(sel[0]))

        lb.bind("<Double-Button-1>", _pick)
        self._list_box = lb
        extracted = getattr(self, "_extracted", None)
        placed = len(rows) if extracted is None else sum(1 for i in extracted if 0 <= i < len(rows))
        self._list_count_lbl = tk.Label(win, text=ysup_count_line(rows, placed=placed), font=FONT_MONO)
        self._list_count_lbl.pack(anchor="w", padx=8, pady=4)
        self._list_win = win

    def cycle_nav_sort(self, evt=None):
        if self._entry_focused(evt):
            return
        seq = ("refdes", "x", "y")
        cur = getattr(self, "_nav_sort", "refdes")
        self._nav_sort = seq[(seq.index(cur) + 1) % len(seq)] if cur in seq else "x"
        dlg = getattr(self, "ocr_dlg", None)
        if dlg is not None:
            dlg.reload()
        self.refresh_demo_status()

    def fill_array_from_tiles(self) -> None:
        pts = [(p.x, p.y) for p in self.placements()]
        tiles = detect_tiles(pts)
        if not tiles:
            self._flash_sel("未识别到拼块（需要重复间距的阵列）")
            return
        xs = sorted({round(t.x, 3) for t in tiles})
        ys = sorted({round(t.y, 3) for t in tiles})
        pitch_x = (xs[1] - xs[0]) if len(xs) >= 2 else float(tiles[0].pitch_x or 0)
        pitch_y = (ys[1] - ys[0]) if len(ys) >= 2 else float(tiles[0].pitch_y or 0)
        if hasattr(self, "_arr_px"):
            self._arr_px.set(f"{pitch_x:.3f}")
            self._arr_py.set(f"{pitch_y:.3f}")
            self._arr_nx.set(str(max(1, len(xs))))
            self._arr_ny.set(str(max(1, len(ys))))
            self._arr_ox.set("0")
            self._arr_oy.set("0")
        filled = marks_from_tiles(tiles)
        self._marks = filled
        if hasattr(self, "_mark_vars"):
            for i, mark in enumerate(filled):
                if i < len(self._mark_vars):
                    vx, vy, vr = self._mark_vars[i]
                    vx.set(f"{mark['x']:.2f}")
                    vy.set(f"{mark['y']:.2f}")
                    vr.set(f"{mark['r']:.2f}")
        self._flash_sel(f"已从拼块填入 {len(tiles)}")

    def shift_overlay(self, dx: float, dy: float) -> None:
        layers = getattr(self, "view_layers", []) or []
        i = int(getattr(self, "_layer_sel", 0) or 0)
        if not (0 <= i < len(layers)):
            return
        layer = layers[i]
        if bool(getattr(layer, "selectable", True)):
            return
        ppm = float(getattr(self, "ppm", 0.0) or 0.0)
        if ppm <= 1e-9:
            ppm = 1.0
        layer.offset_x = float(getattr(layer, "offset_x", 0.0) or 0.0) + dx * ppm
        layer.offset_y = float(getattr(layer, "offset_y", 0.0) or 0.0) - dy * ppm
        changed = getattr(self, "_on_view_layers_changed", None)
        if callable(changed):
            changed()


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

    def _flash_sel(self, msg: str) -> None:
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(msg)

    def _apply_boxed(self, hits: list[int]) -> None:
        self._boxed = list(hits)
        if hits:
            self._sel_i = hits[0]
        self._redraw_boxes()
        self.refresh_demo_status()

    def _invert_boxed(self) -> None:
        n = len(self.placements())
        cur = set(self._boxed)
        hits = [i for i in range(n) if i not in cur]
        self._apply_boxed(hits)
        self._flash_sel(f"已反选元件 {len(hits)}")

    def _select_same_kind(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        hits = similar_indices(rows, seed)
        self._apply_boxed(hits)
        self._flash_sel(f"已选同类 {len(hits)}")

    def _select_same_station(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        lib = (getattr(rows[seed], "library", "") or "").strip().upper()
        if lib:
            hits = [
                i for i, p in enumerate(rows) if (getattr(p, "library", "") or "").strip().upper() == lib
            ]
            self._apply_boxed(hits)
            self._flash_sel(f"已选同站位 {len(hits)}")
            return
        w = round(rows[seed].width, 1)
        h = round(rows[seed].height, 1)
        n = rows[seed].pad_count
        hits = [
            i
            for i, p in enumerate(rows)
            if p.pad_count == n and round(p.width, 1) == w and round(p.height, 1) == h
        ]
        self._apply_boxed(hits)
        self._flash_sel(f"已选同站位 {len(hits)}")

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
        self._flash_sel(f"已选同部基准 {len(hits)}")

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
        self._flash_sel(f"已选同坏板标记 {len(hits)}")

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
        names = {"part": "已选同规格", "material": "已选同编码", "refdes": "已选同位号"}
        self._flash_sel(f"{names.get(field, '已选')} {len(hits)}")

    def _copy_size_from_seed(self) -> None:
        rows = self.placements()
        seed = self._seed_index()
        if seed is None:
            return
        w, h = rows[seed].width, rows[seed].height
        targets = list(self._boxed) or [seed]
        n = 0
        for i in targets:
            if 0 <= i < len(rows):
                rows[i].width = w
                rows[i].height = h
                n += 1
        self.refresh_demo_status()
        self._flash_sel(f"已同宽高 {n}")

    def _align_components_to_pad_obb(self) -> None:
        rows = self.placements()
        targets = list(self._boxed) or []
        if not targets and self._pad_sel:
            targets = sorted({i for i, _j in self._pad_sel})
        if not targets:
            seed = self._seed_index()
            if seed is not None:
                targets = [seed]
        n = 0
        for i in targets:
            if not (0 <= i < len(rows)):
                continue
            pads = list(getattr(rows[i], "pads", None) or ())
            if not pads:
                continue
            cx, cy, _w, _h, _a = pads_obb(pads)
            rows[i].x = round(cx, 4)
            rows[i].y = round(cy, 4)
            n += 1
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()
        self._flash_sel("\u5143\u4ef6\u4e2d\u5fc3\u5bf9\u9f50\u710a\u76d8 {0}".format(n))

    def _extract_layer_ready(self) -> bool:
        layer = None
        getter = getattr(self, "_selected_view_layer", None)
        if callable(getter):
            layer = getter()
        if layer is None:
            return True
        if getattr(layer, "kind", "") != "gerber":
            return True
        if not bool(getattr(layer, "visible", True)):
            self._flash_sel("\u9009\u4e2d\u56fe\u5c42\u5f53\u524d\u4e0d\u53ef\u89c1\uff0c\u8bf7\u52fe\u9009\u663e\u793a")
            return False
        return True

    def _selected_extract_pads(self):
        prims = getattr(self, "_layer_prims", []) or []
        gfx = list(getattr(self, "_gfx_sel", []) or [])
        if gfx:
            return [prims[i].pad for i in gfx if 0 <= i < len(prims)]
        rows = self.placements()
        pads = []
        if self._pad_sel:
            seen = set()
            for i, j in self._pad_sel:
                item_pads = list(getattr(rows[i], "pads", None) or ())
                if 0 <= j < len(item_pads):
                    pad = item_pads[j]
                    key = (round(pad[0], 4), round(pad[1], 4), round(pad[2], 4), round(pad[3], 4))
                    if key not in seen:
                        seen.add(key)
                        pads.append(pad)
            return pads
        if self._boxed:
            for i in self._boxed:
                if 0 <= i < len(rows):
                    pads.extend(list(getattr(rows[i], "pads", None) or ()))
        return pads

    def _ensure_result_for_extract(self):
        if self.result is not None:
            return
        from .pipeline import PipelineResult
        self.result = PipelineResult(
            roles={},
            components=[],
            placements=[],
            bounds=(0.0, 0.0, 1.0, 1.0),
            silk=[],
            paste=[],
            pads=[],
            notes=["extract"],
        )

    def _next_extract_refdes(self) -> str:
        used = set()
        for p in self.placements():
            r = (p.refdes or "").strip().upper()
            if r.startswith("P") and r[1:].isdigit():
                used.add(int(r[1:]))
        n = 1
        while n in used:
            n += 1
        return "P{0}".format(n)

    def _append_component_from_pads(self, pads) -> int:
        from .match import Placement
        from .pads import _component_from_pads
        pads = [tuple(p[:4]) for p in pads]
        if not pads:
            return -1
        self._ensure_result_for_extract()
        comp = _component_from_pads(pads, "paste")
        item = Placement(
            refdes=self._next_extract_refdes(),
            x=comp.x,
            y=comp.y,
            rotation=comp.rotation,
            pad_count=comp.pad_count,
            width=comp.width,
            height=comp.height,
            score=1.0,
            match="extract",
            pads=list(comp.pads),
            source=comp.source,
        )
        self.result.placements.append(item)
        return len(self.result.placements) - 1

    def _extract_selected_pads_to_components(self) -> None:
        if not self._extract_layer_ready():
            return
        pads = self._selected_extract_pads()
        if not pads:
            self._flash_sel("\u8bf7\u5148\u70b9\u9009\u6216\u6846\u9009\u710a\u76d8")
            return
        idx = self._append_component_from_pads(pads)
        self.show_markers = True
        self._boxed = [idx]
        self._sel_i = idx
        self._redraw_labels()
        self._redraw_boxes()
        if hasattr(self, "refresh_status"):
            self.refresh_status()
        self.refresh_demo_status()
        cx, cy, _w, _h, _a = pads_obb(pads)
        self._flash_sel("\u5df2\u63d0\u53d6\u710a\u76d8\u4e2d\u5fc3 ({0:.3f},{1:.3f})".format(cx, cy))

    def _extract_same_size_pads(self) -> None:
        if not self._extract_layer_ready():
            return
        prims = getattr(self, "_layer_prims", []) or []
        rows = self.placements()
        seed_pads = self._selected_extract_pads()
        if not seed_pads:
            self._flash_sel("\u8bf7\u5148\u70b9\u9009\u6216\u6846\u9009\u710a\u76d8")
            return
        keys = {pad_size_key(p[2], p[3]) for p in seed_pads}
        n = max(1, len(seed_pads))
        added = 0
        if prims:
            pool = [i for i, prim in enumerate(prims) if pad_size_key(prim.w, prim.h) in keys]
            self._gfx_sel = pool
            self._sel_kind = "graphic"
            same = [prims[i].pad for i in pool]
            if n >= 2:
                groups = group_same_size(same, n)
                for idxs in groups:
                    added_i = self._append_component_from_pads([same[j] for j in idxs])
                    if added_i >= 0:
                        added += 1
            else:
                added = len(pool)
        else:
            hits = []
            for i, item in enumerate(rows):
                for j, pad in enumerate(getattr(item, "pads", None) or ()):
                    if pad_size_key(pad[2], pad[3]) in keys:
                        hits.append((i, j))
            self._pad_sel = hits
            self._sel_kind = "graphic"
            added = len(hits)
        self._redraw_labels()
        self._redraw_boxes()
        if hasattr(self, "refresh_status"):
            self.refresh_status()
        self.refresh_demo_status()
        self._flash_sel("\u5df2\u63d0\u53d6\u76f8\u540c\u5c3a\u5bf8\u710a\u76d8 {0}".format(added))

    def _extract_isolated_pads(self) -> None:
        if not self._extract_layer_ready():
            return
        prims = getattr(self, "_layer_prims", []) or []
        added = 0
        if prims:
            pads = [p.pad for p in prims]
            hits = isolated_pad_indices(pads)
            self._gfx_sel = hits
            self._sel_kind = "graphic"
            for i in hits:
                idx = self._append_component_from_pads([pads[i]])
                if idx >= 0:
                    added += 1
        else:
            rows = self.placements()
            hits = []
            boxed = []
            for i, item in enumerate(rows):
                pads = list(getattr(item, "pads", None) or ())
                if len(pads) == 1:
                    boxed.append(i)
                    hits.append((i, 0))
            self._boxed = boxed
            self._pad_sel = hits
            added = len(hits)
        self._redraw_labels()
        self._redraw_boxes()
        if hasattr(self, "refresh_status"):
            self.refresh_status()
        self.refresh_demo_status()
        self._flash_sel("\u5df2\u63d0\u53d6\u5b64\u7acb\u710a\u76d8 {0}".format(added))

    def _extract_lamp_quads(self) -> None:
        if not self._extract_layer_ready():
            return
        prims = getattr(self, "_layer_prims", []) or []
        if not prims:
            self._flash_sel("\u8bf7\u5148\u70b9\u51fb\u5de6\u4fa7\u56fe\u5c42\u540d\u9009\u4e2d\u56fe\u5c42\uff0c\u518d\u9009\u62e9\u710a\u76d8")
            return
        pads = [p.pad for p in prims]
        quads = cluster_lamp_quads(pads)
        if not quads:
            self._flash_sel("\u672a\u5728\u5f53\u524d\u56fe\u5c42\u8bc6\u522b\u5230 4 \u710a\u76d8\u4e00\u7ec4\u7684\u706f\u677f")
            return
        added = []
        gfx = []
        for idxs in quads:
            idx = self._append_component_from_pads([pads[j] for j in idxs])
            if idx >= 0:
                added.append(idx)
            gfx.extend(idxs)
        self._gfx_sel = sorted(set(gfx))
        self._sel_kind = "graphic"
        self._boxed = added
        self._redraw_labels()
        self._redraw_boxes()
        if hasattr(self, "refresh_status"):
            self.refresh_status()
        self.refresh_demo_status()
        self._flash_sel("\u5df2\u81ea\u52a8\u63d0\u53d6\u706f\u677f {0}".format(len(added)))

    def _mark_duplicate_refdes(self) -> None:
        from collections import Counter
        rows = self.placements()
        counts = Counter((p.refdes or "").strip().upper() for p in rows if (p.refdes or "").strip())
        dups = {k for k, n in counts.items() if n > 1}
        hits = [i for i, p in enumerate(rows) if (p.refdes or "").strip().upper() in dups]
        self._apply_boxed(hits)
        self._flash_sel(f"重复位号 {len(hits)}")

    def _delete_empty_refdes(self) -> None:
        if self.result is None:
            return
        before = len(self.result.placements)
        self.result.placements = [p for p in self.result.placements if (p.refdes or "").strip()]
        n = before - len(self.result.placements)
        self._boxed = []
        self._pad_sel = []
        self._sel_i = None
        self._redraw_boxes()
        self._redraw_labels()
        self.refresh_status()
        self.refresh_demo_status()
        self._flash_sel(f"已删除空位号 {n}")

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
            rows = self.placements()
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                if len(boxed) == 1 and 0 <= boxed[0] < len(rows):
                    p = rows[boxed[0]]
                    flash(
                        f"已提取元件 {p.refdes or ''} 角度 {float(p.rotation):.0f}"
                    )
                else:
                    flash(f"已提取元件 {len(boxed)}")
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
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已复制画面")

    def copy_coords_clip(self) -> None:
        rows = self.placements()
        idxs = self._selected_indices()
        if not idxs:
            idxs = list(range(len(rows)))
        lines = ["位号\tX(mm)\tY(mm)\t旋转"]
        cur = getattr(self, "_sel_i", None)
        ysup = []
        for i in idxs:
            item = rows[i]
            lines.append(f"{item.refdes}\t{item.x:.4f}\t{item.y:.4f}\t{item.rotation:.3f}")
            ysup.append(ysup_placement_line(i, item, current=(i == cur)))
        text = "\n".join(lines + ([""] + ysup if ysup else []))
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError:
            return
        self._overlay_align_msg = f"已复制到剪贴板 {len(idxs)} 项"
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"已复制到剪贴板 {len(idxs)} 项")

    def _dual_alive(self) -> bool:
        win = getattr(self, "_dual_win", None)
        if win is None:
            return False
        try:
            return bool(win.winfo_exists())
        except tk.TclError:
            return False

    def _edit_rows(self):
        """Rows mutated by edit-component / machine-control dialogs."""
        if self._dual_alive():
            st = getattr(self, "_dual_active", None)
            views = getattr(self, "_dual_views", None) or []
            if st is None and views:
                st = views[0]
            if st is not None:
                return list(st.get("items") or [])
        return self.placements()

    def _after_item_edit(self) -> None:
        if self._dual_alive():
            redraw = getattr(self, "_dual_redraw", None)
            if callable(redraw):
                for st in getattr(self, "_dual_views", None) or []:
                    redraw(st)
            refresh = getattr(self, "_refresh_dual_list", None)
            if callable(refresh):
                refresh()
            return
        redraw_l = getattr(self, "_redraw_labels", None)
        if callable(redraw_l):
            redraw_l()
        redraw_b = getattr(self, "_redraw_boxes", None)
        if callable(redraw_b):
            redraw_b()
        refresh = getattr(self, "refresh_demo_status", None)
        if callable(refresh):
            refresh()

    def edit_component(self, evt=None) -> None:
        rows = self._edit_rows()
        i = getattr(self, "_sel_i", None)
        if evt is not None and hasattr(evt, "x") and not self._dual_alive():
            x, y = self._canvas_to_mm(evt.x, evt.y)
            i = self._nearest_index(x, y)
        if i is None and getattr(self, "_boxed", None):
            i = self._boxed[0]
        if i is None or not (0 <= i < len(rows)):
            return
        item = rows[i]
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        extra = dict(getattr(item, "extra", None) or {})
        fields = (
            ("位号", item.refdes or ""),
            ("X", f"{item.x:.4f}"),
            ("Y", f"{item.y:.4f}"),
            ("旋转", f"{item.rotation:.3f}"),
            ("规格型号", getattr(item, "part", "") or ""),
            ("库号码", getattr(item, "library", "") or ""),
            ("物料编码", getattr(item, "material", "") or ""),
            ("供料器", str(extra.get("feeder") or "")),
            ("吸嘴", str(extra.get("nozzle") or "")),
            ("生产线", str(extra.get("line_path") or extra.get("line") or ysup_line_path("生产线3"))),
            ("机器", str(extra.get("machine") or "1-yg200")),
            ("基准角", str(extra.get("base_angle") or extra.get("基准角") or "0")),
            ("放置角", str(extra.get("place_angle") or extra.get("放置角") or f"{item.rotation:.3f}")),
            ("工作台", str(extra.get("work_table") or extra.get("工作台") or "A工作台")),
            ("TYPE", str(extra.get("nozzle_type") or extra.get("TYPE") or "TYPE-201")),
        )
        from tkinter import ttk
        combo = {"工作台": WORK_TABLES, "TYPE": NOZZLE_TYPES}
        vars_ = []
        for r, (lab, val) in enumerate(fields):
            tk.Label(win, text=lab, font=FONT_UI).grid(row=r, column=0, sticky="e", padx=6, pady=2)
            var = tk.StringVar(value=val)
            if lab in combo:
                ttk.Combobox(win, textvariable=var, values=combo[lab], width=20, font=FONT_MONO).grid(
                    row=r, column=1, padx=6
                )
            else:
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
            extra = dict(getattr(item, "extra", None) or {})
            extra["feeder"] = vars_[7].get().strip()
            extra["nozzle"] = vars_[8].get().strip()
            extra["line"] = vars_[9].get().strip()
            extra["machine"] = vars_[10].get().strip() or "1-yg200"
            extra["base_angle"] = vars_[11].get().strip() or "0"
            extra["place_angle"] = vars_[12].get().strip() or "0"
            extra["work_table"] = vars_[13].get().strip() or "A工作台"
            extra["nozzle_type"] = vars_[14].get().strip() or "TYPE-201"
            try:
                item.rotation = float(vars_[12].get())
            except ValueError:
                pass
            item.extra = extra
            self._sel_i = i
            if i not in self._boxed:
                self._boxed = [i]
            self._after_item_edit()
            self._flash_sel("已编辑元件")
            win.destroy()

        bar = tk.Frame(win)
        bar.grid(row=len(fields), column=0, columnspan=2, pady=8)
        tk.Button(bar, text="确定", command=save, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="取消", command=win.destroy, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        self._edit_win = win

    def _teach_pattern_name(self, item, index: int = 0) -> str:
        lib = str(getattr(item, "library", "") or "").strip()
        ref = str(getattr(item, "refdes", "") or "").strip()
        part = str(getattr(item, "part", "") or "").strip()
        if lib and ref:
            return f"{lib}{ref}"
        return part or ref or f"#{index + 1}"

    def teach_any_angle(self) -> None:
        rows = self.placements()
        seeds = [i for i in getattr(self, "_boxed", []) if 0 <= i < len(rows)]
        if not seeds and getattr(self, "_sel_i", None) is not None:
            seeds = [self._sel_i]
        if not seeds:
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("请先框选一颗示教元件")
            return
        seed = seeds[0]
        hits = similar_indices(rows, seed)
        self._boxed = hits
        src = rows[seed]
        snap = getattr(self, "_snapshot_placements", None)
        if callable(snap):
            self._pad_undo.append(snap())
        for i in hits:
            item = rows[i]
            if not getattr(item, "part", ""):
                item.part = getattr(src, "part", "") or ""
            if not getattr(item, "library", ""):
                item.library = getattr(src, "library", "") or ""
            extra = dict(getattr(item, "extra", None) or {})
            src_ex = dict(getattr(src, "extra", None) or {})
            for key in ("machine", "line", "line_path", "feeder", "nozzle"):
                if src_ex.get(key) and not extra.get(key):
                    extra[key] = src_ex[key]
            item.extra = extra
            if i == seed:
                continue
            apply_taught_angle(src, item)
        redraw_l = getattr(self, "_redraw_labels", None)
        if callable(redraw_l):
            redraw_l()
        self._redraw_boxes()
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(f"已任意角度示教 {len(hits)}")
        self.teach_inspect()

    def _ask_saved_dxf(self, dwg_path, msg: str = "") -> str | None:
        flash = getattr(self, "_flash_hud", None)
        if callable(flash) and msg:
            flash(msg)
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="选择已另存的 DXF",
            initialdir=str(Path(dwg_path).parent),
            filetypes=[("DXF", "*.dxf *.DXF"), ("全部", "*.*")],
        )
        return chosen or None

    def _ask_pdf_page(self, path: str, info: dict) -> int | None:
        pages = max(1, int(info.get("pages") or 1))
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        title = str(info.get("title") or Path(path).name)
        err = str(info.get("error") or "无")
        win.geometry("460x280")
        win.transient(self.root)
        tk.Label(win, text="PDF 信息", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        tk.Label(win, text=f"图样名  {title}", font=FONT_UI, justify="left", anchor="w").pack(fill=tk.X, padx=8)
        tk.Label(
            win,
            text=f"页数 {pages}  尺寸 {float(info.get('width_pt') or 0):.1f}x{float(info.get('height_pt') or 0):.1f} pt",
            font=FONT_UI,
            justify="left",
            anchor="w",
        ).pack(fill=tk.X, padx=8)
        tk.Label(win, text=f"错误内容  {err}", font=FONT_UI, justify="left", anchor="w").pack(fill=tk.X, padx=8)
        row = tk.Frame(win)
        row.pack(fill=tk.X, padx=8, pady=8)
        tk.Label(row, text=f"PDF 页码 1-{pages}:", font=FONT_UI).pack(side=tk.LEFT)
        page_var = tk.StringVar(value="1")
        tk.Entry(row, textvariable=page_var, width=8, font=FONT_MONO).pack(side=tk.LEFT, padx=6)
        result: dict = {"page": None}

        def _ok() -> None:
            try:
                result["page"] = max(1, min(pages, int(float(page_var.get() or 1))))
            except (TypeError, ValueError):
                result["page"] = 1
            win.destroy()

        def _cancel() -> None:
            result["page"] = None
            win.destroy()

        bar = tk.Frame(win)
        bar.pack(pady=8)
        tk.Button(bar, text="打开", font=FONT_UI, command=_ok).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="取消", font=FONT_UI, command=_cancel).pack(side=tk.LEFT, padx=6)
        self._pdf_win = win
        try:
            win.grab_set()
        except tk.TclError:
            pass
        win.wait_window()
        return result["page"]

    def import_overlay(self, path: str | None = None) -> None:
        if not path:
            path = filedialog.askopenfilename(
                parent=self.root,
                title="导入图纸",
                filetypes=[("PNG / JPG / PDF", "*.png *.jpg *.jpeg *.bmp *.tif *.pdf"), ("*.*", "*.*")],
            )
        if not path:
            return
        page = 1
        if Path(path).suffix.lower() == ".pdf":
            from .view_layers import pdf_info
            info = pdf_info(path)
            picked = self._ask_pdf_page(path, info)
            if picked is None:
                return
            page = picked
        try:
            overlay = add_image_layer(self.view_layers, path, page=page)
        except Exception as exc:
            self._flash_sel("无法导入：" + str(exc))
            return
        try:
            self._layer_sel = self.view_layers.index(overlay)
        except ValueError:
            self._layer_sel = max(0, len(self.view_layers) - 1)
        self._overlay_align_src = None
        self._overlay_align_origin = None
        self._overlay_align_done = False
        self._overlay_align_msg = "已导入图纸，F9两点对齐"
        changed = getattr(self, "_on_view_layers_changed", None)
        if callable(changed):
            changed()
        panel = getattr(self, "layer_panel", None)
        if panel is not None:
            panel.rebuild()
        self.refresh_demo_status()
        self._flash_sel("已导入图纸")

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
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已清空")

    def _apply_xor_merge(self, a, b) -> None:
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
        a.visible = False
        b.visible = False
        self.view_layers.append(layer)
        self._layer_sel = len(self.view_layers) - 1
        self._on_view_layers_changed()
        if self.layer_panel is not None:
            self.layer_panel.rebuild()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("已 XOR 合并差")

    def merge_visible_layers(self) -> None:
        vis = [L for L in self.view_layers if L.kind == "gerber" and L.visible and L.mask is not None]
        if len(vis) < 2:
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("至少需要两层可见 Gerber 才能合并差异")
            return
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("460x240")
        tk.Label(win, text="图层合并", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        tk.Label(win, text="XOR 合并差", font=FONT_UI, fg="#3a8a4a").pack(anchor="w", padx=8)
        labels = [f"{i + 1} {L.name}" for i, L in enumerate(vis)]
        va = tk.StringVar(value=labels[0])
        vb = tk.StringVar(value=labels[1])
        row = tk.Frame(win)
        row.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(row, text="层A", font=FONT_UI).grid(row=0, column=0, sticky="e")
        tk.OptionMenu(row, va, *labels).grid(row=0, column=1, sticky="w", padx=6, pady=2)
        tk.Label(row, text="层B", font=FONT_UI).grid(row=1, column=0, sticky="e")
        tk.OptionMenu(row, vb, *labels).grid(row=1, column=1, sticky="w", padx=6, pady=2)

        def _ok() -> None:
            ia = labels.index(va.get()) if va.get() in labels else 0
            ib = labels.index(vb.get()) if vb.get() in labels else min(1, len(vis) - 1)
            if ia == ib:
                ib = 0 if ia else 1
            self._apply_xor_merge(vis[ia], vis[ib])
            win.destroy()

        bar = tk.Frame(win)
        bar.pack(pady=10)
        tk.Button(bar, text="确定", font=FONT_UI, command=_ok).pack(side=tk.LEFT, padx=8)
        tk.Button(bar, text="取消", font=FONT_UI, command=win.destroy).pack(side=tk.LEFT, padx=8)
        self._merge_win = win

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
            layers=layer_snapshot(self.view_layers),
        )
        self._flash_sel("已存档")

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
            self._flash_sel("档案需重新链接 " + str(len(missing)) + " 个")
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
        apply_layer_snapshot(self.view_layers, data.get("layers") or [])
        if data.get("layers"):
            changed = getattr(self, "_on_view_layers_changed", None)
            if callable(changed):
                changed()
            panel = getattr(self, "layer_panel", None)
            if panel is not None:
                panel.rebuild()
        self.show_markers = True
        self.refresh_status()
        self._redraw_labels()
        self.refresh_demo_status()
        if not missing:
            self._flash_sel("已读档")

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
            self._flash_sel("BOM 表为空")
            return
        from .yamaha import ask_cad_bom_continue, bom_cad_report, merge_done_text, merge_result_lines
        preview = bom_cad_report(self.placements(), rows)
        if preview["cad_only"] or preview["bom_only"]:
            lines = [f"{n}  CAD有/BOM无" for n in preview["cad_only"][:40]]
            lines += [f"{n}  BOM有/CAD无" for n in preview["bom_only"][:40]]
            if not ask_cad_bom_continue(self.root, "\n".join(lines)):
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
        done = merge_done_text(report)
        summary = f"已导入BOM：{report['bom']}行  CAD：{report['cad']}行" + chr(10) + done
        tk.Label(win, text=summary, font=FONT_UI, anchor="w", justify="left").pack(fill=tk.X, padx=8, pady=4)
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(done.split(chr(10))[-1])
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        rows = merge_result_lines(self.placements(), report)
        if not rows:
            lb.insert(tk.END, "全部匹配 OK")
        else:
            for line in rows:
                lb.insert(tk.END, line)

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
            self._flash_sel("坐标表为空")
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
        prev = getattr(self, "_coords_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("560x360")
        summary = (
            f"已核对 {report['matched']} 条  "
            f"缺位号 {report['missing']}  "
            f"XY 偏差 {len(report['delta'])} 条"
        )
        tk.Label(win, text="坐标核对", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        tk.Label(win, text=summary, font=FONT_UI, anchor="w").pack(fill=tk.X, padx=8)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        lb.insert(tk.END, "位号          dx(mm)    dy(mm)")
        missing_names = list(report.get("missing_names") or [])
        if not missing_names:
            missing = report.get("missing")
            if isinstance(missing, (list, tuple)):
                missing_names = list(missing)
            else:
                missing_names = []
        for d in report["delta"][:80]:
            lb.insert(tk.END, f"{d['refdes']:12s}  {d['dx']:8.3f}  {d['dy']:8.3f}")
        for name in missing_names[:40]:
            lb.insert(tk.END, f"{str(name):12s}  缺位号")
        if not report["delta"] and not missing_names:
            lb.insert(tk.END, "全部核对 OK")
        self._coords_win = win

    def teach_inspect(self) -> None:
        rows = self.placements()
        issues = collect_teach_issues(rows)
        prev = getattr(self, "_teach_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except tk.TclError:
                pass
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("980x400")
        tk.Label(win, text="自动示教 检查结果", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        lb = tk.Listbox(win, font=FONT_MONO)
        lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        if not issues:
            lb.insert(tk.END, "无错误")
        else:
            lb.insert(tk.END, teach_inspect_header())
            for n, (idx, name, err, machine, mount) in enumerate(issues[:200], start=1):
                lb.insert(tk.END, teach_inspect_row(n, idx, name, err, machine, mount))
        self._teach_win = win

        rows_map = [None] + [it[0] for it in issues[:200]]

        def _goto(_evt=None):
            sel = lb.curselection()
            if not sel:
                return
            i = rows_map[sel[0]] if sel[0] < len(rows_map) else None
            if i is None:
                return
            self._sel_i = i
            self._boxed = [i]
            jump = getattr(self, "jump_to_center", None)
            if callable(jump):
                jump()
            self._redraw_boxes()
            self.refresh_demo_status()

        lb.bind("<Double-Button-1>", _goto)
        lb.bind("<Return>", _goto)


    def _selected_indices(self) -> list[int]:
        rows = self.placements()
        idxs = [i for i in getattr(self, "_boxed", []) or [] if 0 <= i < len(rows)]
        if not idxs and getattr(self, "_sel_i", None) is not None and 0 <= self._sel_i < len(rows):
            idxs = [self._sel_i]
        return idxs

    def move_step_mm(self) -> float:
        return MOVE_STEPS[getattr(self, "_move_step_i", 0) % len(MOVE_STEPS)]

    def set_move_step(self, step: float, evt=None) -> None:
        if evt is not None:
            try:
                focus = self.root.focus_get()
                if focus is not None and focus.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry"):
                    return
            except tk.TclError:
                pass
        best, dist = 0, 1e9
        for i, val in enumerate(MOVE_STEPS):
            d = abs(val - step)
            if d < dist:
                best, dist = i, d
        self._move_step_i = best
        self._sync_dual_step_lbl()
        self.refresh_demo_status()

    def _sync_dual_step_lbl(self) -> None:
        lbl = getattr(self, "_dual_step_lbl", None)
        if lbl is None:
            return
        try:
            lbl.config(text=f"{self.move_step_mm():.3f} mm")
        except tk.TclError:
            pass

    def cycle_move_step(self, evt=None) -> None:
        if evt is not None:
            try:
                focus = self.root.focus_get()
                if focus is not None and focus.winfo_class() in ("Entry", "Text", "Spinbox", "TEntry"):
                    return
            except tk.TclError:
                pass
        self._move_step_i = (getattr(self, "_move_step_i", 0) + 1) % len(MOVE_STEPS)
        self._sync_dual_step_lbl()
        self.refresh_demo_status()

    def toggle_follow_rotate(self) -> None:
        self._follow_rotate = not getattr(self, "_follow_rotate", False)
        job = getattr(self, "_follow_job", None)
        if job is not None:
            try:
                self.root.after_cancel(job)
            except Exception:
                pass
            self._follow_job = None
        self._follow_ang = None
        self.refresh_demo_status()
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash("跟随鼠标旋转" if self._follow_rotate else "取消跟随旋转")

    def toggle_array_panel(self) -> None:
        win = getattr(self, "_tile_win", None)
        if win is not None:
            try:
                if win.winfo_exists():
                    if win.winfo_viewable():
                        win.withdraw()
                    else:
                        win.deiconify()
                        win.lift()
                    return
            except tk.TclError:
                self._tile_win = None
        box = getattr(self, "_arr_box", None)
        if box is None:
            return
        self._arr_hidden = not getattr(self, "_arr_hidden", True)
        if self._arr_hidden:
            box.place_forget()
        else:
            box.place(relx=1.0, rely=1.0, x=-10, y=-48, anchor="se")

    def _nudge_selected(self, sx: int, sy: int) -> None:
        idxs = self._selected_indices()
        if not idxs or self.result is None:
            return
        step = self.move_step_mm()
        dx, dy = sx * step, sy * step
        self._pad_undo.append(self._snapshot_placements())
        for i in idxs:
            shift_item(self.result.placements[i], dx, dy)
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()

    def _follow_rotate_at(self, x: float, y: float) -> None:
        idxs = self._selected_indices()
        if not idxs or self.result is None:
            return
        item = self.result.placements[idxs[0]]
        ang = math.degrees(math.atan2(y - item.y, x - item.x)) % 360.0
        prev = getattr(self, "_follow_ang", None)
        if prev is None:
            self._follow_ang = ang
            self._pad_undo.append(self._snapshot_placements())
            return
        delta = (ang - float(prev) + 180.0) % 360.0 - 180.0
        if abs(delta) < 0.15:
            return
        self._follow_ang = ang
        for i in idxs:
            rotate_item(self.result.placements[i], delta)
        if getattr(self, "_follow_job", None) is None:
            self._follow_job = self.root.after(40, self._flush_follow_rotate)

    def _flush_follow_rotate(self) -> None:
        self._follow_job = None
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()

    def _back_layer_files(self) -> list[str]:
        seen: list[str] = []

        def add(path) -> None:
            if not path:
                return
            s = str(path)
            if s in seen:
                return
            if path_side(s) != "back":
                return
            if Path(s).is_file():
                seen.append(s)

        result = getattr(self, "result", None)
        for item in getattr(result, "all_files", None) or []:
            add(item)
        for layer in getattr(self, "view_layers", None) or []:
            add(getattr(layer, "path", None))
        for item in getattr(self, "files", None) or []:
            add(item)
        return seen

    def _resolve_back_placements(self):
        cached = getattr(self, "_back_placements", None)
        if cached is not None:
            return list(cached)
        files = self._back_layer_files()
        if not files:
            return None
        try:
            res = run_pipeline(files, do_ocr=True, roi_ocr=False, side="back")
        except Exception:
            return None
        if not res.placements:
            return None
        self._back_placements = list(res.placements)
        self._back_result = res
        return list(self._back_placements)

    def open_front_back(self) -> None:
        rows = self.placements()
        if not rows:
            self._flash_sel("请先抓取坐标")
            return
        xs = [p.x for p in rows]
        pitch = max(xs) - min(xs) + 10.0
        front, mirrored = front_back_pair(rows, pitch_x=pitch)
        own = self._resolve_back_placements()
        if own:
            _, back = front_back_pair(own, pitch_x=pitch)
            back_kind = "独立识别"
        else:
            back = mirrored
            back_kind = "镜像正面"
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("1100x720")
        head = tk.Frame(win, bg="#111")
        head.pack(fill=tk.X)
        tk.Label(head, text="正反拼板", fg="#ffe14a", bg="#111", font=FONT_UI).pack(
            side=tk.LEFT, padx=8, pady=4
        )
        body = tk.Frame(win, bg="#000")
        body.pack(fill=tk.BOTH, expand=True)
        left_box = tk.Frame(body, bg="#000")
        right_box = tk.Frame(body, bg="#000")
        left_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        right_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        tk.Label(left_box, text="主视图 正面", fg="#ffe14a", bg="#000", font=FONT_UI).pack(anchor="w")
        tk.Label(right_box, text="子视图 反面", fg="#ffe14a", bg="#000", font=FONT_UI).pack(anchor="w")
        left_c = tk.Canvas(left_box, bg="#000", highlightthickness=0)
        right_c = tk.Canvas(right_box, bg="#000", highlightthickness=0)
        left_c.pack(fill=tk.BOTH, expand=True)
        right_c.pack(fill=tk.BOTH, expand=True)
        src = self.board_image.copy() if self.board_image is not None else Image.new("RGB", (8, 8), (0, 0, 0))
        layers = list(getattr(self, "view_layers", None) or [])
        front_img = compose_side(layers, "front")
        if front_img.size[0] <= 8:
            front_img = src
        if any(layer_side(L) == "back" for L in layers):
            back_img = compose_side(layers, "back")
            if back_img.size[0] <= 8:
                back_img = front_img
            back_img = back_img.transpose(Image.FLIP_LEFT_RIGHT)
        else:
            back_img = front_img.transpose(Image.FLIP_LEFT_RIGHT)
        origin = getattr(self, "origin", (0.0, 0.0, 0.0, 0.0))
        ppm = float(getattr(self, "ppm", 1.0) or 1.0)
        bh = src.height
        views = [
            {
                "canvas": left_c,
                "items": front,
                "mirror": False,
                "src": front_img,
                "pan": [8.0, 24.0],
                "zoom": 1.0,
                "photo": None,
                "drag": None,
                "mq": None,
                "pad_sel": [],
                "pad_undo": [],
                "pitch_x": pitch,
                "src_kind": "",
            },
            {
                "canvas": right_c,
                "items": back,
                "mirror": True,
                "src": back_img,
                "pan": [8.0, 24.0],
                "zoom": 1.0,
                "photo": None,
                "drag": None,
                "mq": None,
                "pad_sel": [],
                "pad_undo": [],
                "pitch_x": pitch,
                "src_kind": back_kind,
            },
        ]
        photos: list = []

        def _fit(st) -> None:
            cv = st["canvas"]
            cw = max(cv.winfo_width(), 80)
            ch = max(cv.winfo_height(), 80)
            iw, ih = st["src"].size
            st["zoom"] = min(cw / max(iw, 1), (ch - 8) / max(ih, 1), 8.0)
            st["pan"] = [8.0, 8.0]

        def _redraw(st) -> None:
            cv = st["canvas"]
            cv.delete("dot")
            cv.delete("pad")
            cv.delete("mq")
            cv.delete("chrome")
            cv.delete("compass")
            cv.delete("cross")
            _ensure_board(st)
            boxed = set(getattr(self, "_boxed", None) or [])
            z = max(float(st["zoom"]), 0.05)
            cvw = max(cv.winfo_width(), 40)
            cvh = max(cv.winfo_height(), 40)
            for i, p in enumerate(st["items"]):
                cx, cy = _item_xy(st, p)
                if cx < -60 or cy < -60 or cx > cvw + 60 or cy > cvh + 60:
                    continue
                selected = i in boxed
                pads = list(getattr(p, "pads", None) or ())
                if pads and (selected or z >= 0.35):
                    for pad in pads:
                        pts = _pad_poly(st, pad)
                        flat: list[float] = []
                        for x, y in pts:
                            flat.extend((x, y))
                        if selected:
                            cv.create_polygon(
                                flat, fill="#ffffff", outline="#ffe14a", width=2, tags="dot"
                            )
                        else:
                            cv.create_polygon(
                                flat, fill="", outline="#ffe14a", width=1, tags="dot"
                            )
                else:
                    fill = "#ffffff" if selected else "#ffe14a"
                    cv.create_oval(
                        cx - 3, cy - 3, cx + 3, cy + 3, fill=fill, outline="#ffe14a", tags="dot"
                    )
                if p.refdes and (selected or z >= 0.45):
                    cv.create_text(
                        cx + 4, cy - 6, text=p.refdes, fill="#7dff7d", anchor="sw", font=FONT_MONO, tags="dot"
                    )
            for i, j in st.get("pad_sel") or []:
                items = st["items"]
                if not (0 <= i < len(items)):
                    continue
                pads = list(getattr(items[i], "pads", None) or ())
                if not (0 <= j < len(pads)):
                    continue
                pts = _pad_poly(st, pads[j])
                flat = []
                for x, y in pts:
                    flat.extend((x, y))
                cv.create_polygon(
                    flat, fill="#ffffff", outline="#ffe14a", width=2, tags="pad"
                )
            mq = st.get("mq")
            if mq:
                outline = "#ffffff" if st.get("mq_kind") == "graphic" else "#ffe14a"
                cv.create_rectangle(mq[0], mq[1], mq[2], mq[3], outline=outline, tags="mq")
            title = "主视图 正面" if not st["mirror"] else "子视图 反面"
            n = len(st["items"])
            tag = st.get("src_kind") or ""
            label = f"{title} {n} {tag}".rstrip()
            cv.create_text(
                8, max(cv.winfo_height(), 40) - 8, text=label, fill="#ffe14a",
                anchor="sw", font=FONT_MONO, tags="chrome",
            )
            cvh = max(cv.winfo_height(), 40)
            cvw = max(cv.winfo_width(), 40)
            cx, cy = cvw // 2, cvh - 28
            cv.create_line(cx - 36, cy, cx + 36, cy, fill="#ffffff", tags="compass")
            cv.create_line(cx, cy - 22, cx, cy + 22, fill="#ffffff", tags="compass")
            cv.create_text(cx + 44, cy, text="x+", fill="#ffffff", font=FONT_MONO, tags="compass")
            cv.create_text(cx - 44, cy, text="x-", fill="#ffffff", font=FONT_MONO, tags="compass")
            cv.create_text(cx, cy - 30, text="y+", fill="#ffffff", font=FONT_MONO, tags="compass")
            cv.create_text(cx, cy + 30, text="y-", fill="#ffffff", font=FONT_MONO, tags="compass")
            st["compass"] = (
                (cx + 44, cy, 1, 0),
                (cx - 44, cy, -1, 0),
                (cx, cy - 30, 0, 1),
                (cx, cy + 30, 0, -1),
            )
            _draw_cross(st)

        def _press(evt, st) -> None:
            _dual_xy(evt, st)
            self._dual_active = st
            st["drag"] = (evt.x, evt.y)

        def _move(evt, st) -> None:
            _dual_xy(evt, st)
            if not st["drag"]:
                return
            dx = evt.x - st["drag"][0]
            dy = evt.y - st["drag"][1]
            st["drag"] = (evt.x, evt.y)
            st["pan"][0] += dx
            st["pan"][1] += dy
            cv = st["canvas"]
            for tag in ("board", "dot", "pad", "mq"):
                cv.move(tag, dx, dy)
            _hover(evt, st)

        def _release(_evt, st) -> None:
            st["drag"] = None

        def _wheel(evt, st) -> str:
            from gerber_ocr.view_input import event_canvas_xy, event_wheel_parts, wheel_zoom_factor

            delta, num = event_wheel_parts(evt)
            factor = wheel_zoom_factor(delta, num)
            if abs(factor - 1.0) < 1e-12:
                return "break"
            old = max(float(st["zoom"]), 1e-6)
            st["zoom"] = max(0.15, min(12.0, old * factor))
            x, y = event_canvas_xy(st["canvas"], evt)
            k = st["zoom"] / old
            st["pan"][0] = x - (x - st["pan"][0]) * k
            st["pan"][1] = y - (y - st["pan"][1]) * k
            now = time.perf_counter()
            if now - float(st.get("_live", 0) or 0) >= 0.016:
                _ensure_board(st)
                st["_live"] = now
            job = st.get("_zoom_job")
            if job is not None:
                try:
                    win.after_cancel(job)
                except tk.TclError:
                    pass

            def _idle(s=st) -> None:
                s["_zoom_job"] = None
                _redraw(s)

            try:
                st["_zoom_job"] = win.after(80, _idle)
            except tk.TclError:
                _redraw(st)
            return "break"

        def _mm_xy(st, x, y):
            z = max(float(st["zoom"]), 0.05)
            xx, yy = float(x), float(y)
            if st["mirror"]:
                xx = float(st.get("pitch_x") or 0.0) - xx
            px, py = mm_to_px(xx, yy, origin, ppm, st["src"].height or bh)
            if st["mirror"]:
                px = st["src"].width - 1 - px
            return st["pan"][0] + px * z, st["pan"][1] + py * z

        def _item_xy(st, p):
            return _mm_xy(st, p.x, p.y)

        def _pad_box(st, pad):
            cx, cy = _mm_xy(st, pad[0], pad[1])
            z = max(float(st["zoom"]), 0.05)
            rw = max(2.0, float(pad[2]) * ppm * z / 2.0)
            rh = max(2.0, float(pad[3]) * ppm * z / 2.0)
            return cx - rw, cy - rh, cx + rw, cy + rh

        def _xy_mm(st, cx, cy):
            z = max(float(st["zoom"]), 0.05)
            px = (float(cx) - st["pan"][0]) / z
            py = (float(cy) - st["pan"][1]) / z
            if st["mirror"]:
                px = st["src"].width - 1 - px
            xmin, ymin, _, _ = origin
            height = st["src"].height or bh
            xx = px / ppm + xmin
            yy = (height - 1 - py) / ppm + ymin
            if st["mirror"]:
                xx = float(st.get("pitch_x") or 0.0) - xx
            return xx, yy

        def _pad_poly(st, pad):
            pts = pad_poly(float(pad[0]), float(pad[1]), float(pad[2]), float(pad[3]))
            return [_mm_xy(st, x, y) for x, y in pts]

        def _ensure_board(st) -> None:
            cv = st["canvas"]
            z = max(float(st["zoom"]), 0.05)
            key = (id(st["src"]), round(z, 5), st["src"].size)
            if st.get("board_key") != key or st.get("photo") is None:
                im = st["src"]
                w = max(1, int(im.width * z))
                h = max(1, int(im.height * z))
                shown = im.resize((w, h), Image.NEAREST)
                photo = ImageTk.PhotoImage(shown, master=win)
                st["photo"] = photo
                st["board_key"] = key
                photos.append(photo)
            ids = cv.find_withtag("board")
            if ids:
                cv.coords(ids[0], st["pan"][0], st["pan"][1])
                cv.itemconfig(ids[0], image=st["photo"])
            else:
                cv.create_image(st["pan"][0], st["pan"][1], anchor="nw", image=st["photo"], tags="board")
            cv.tag_lower("board")

        def _dual_xy(evt, st):
            from gerber_ocr.view_input import apply_overlay_xy

            return apply_overlay_xy(st["canvas"], evt)

        def _bind_dual_hair(st) -> None:
            if st.get("hair_h") is not None:
                return
            cv = st["canvas"]
            hair_kw = dict(highlightthickness=0, bd=0, relief="flat", cursor="none", takefocus=0)
            st["hair_h"] = tk.Canvas(cv, bg="#f2e14a", width=1, height=1, **hair_kw)
            st["hair_v"] = tk.Canvas(cv, bg="#f2e14a", width=1, height=1, **hair_kw)
            st["hair_dot"] = tk.Canvas(cv, bg="#ff3030", width=3, height=3, **hair_kw)
            for w in (st["hair_h"], st["hair_v"], st["hair_dot"]):
                w.bind("<Motion>", lambda e, s=st: _hover(e, s))
                w.bind("<Enter>", lambda e, s=st: _hover(e, s))
                w.bind("<ButtonPress-1>", lambda e, s=st: _lpress(e, s))
                w.bind("<B1-Motion>", lambda e, s=st: _lmove(e, s))
                w.bind("<ButtonRelease-1>", lambda e, s=st: _lrelease(e, s))
                w.bind("<ButtonPress-2>", lambda e, s=st: _press(e, s))
                w.bind("<B2-Motion>", lambda e, s=st: _move(e, s))
                w.bind("<ButtonPress-3>", lambda e, s=st: _rpress(e, s))
                w.bind("<B3-Motion>", lambda e, s=st: _rmove(e, s))
                w.bind("<ButtonRelease-3>", lambda e, s=st: _rrelease(e, s))
                w.bind("<MouseWheel>", lambda e, s=st: _wheel(e, s))
                w.bind("<Button-4>", lambda e, s=st: _wheel(e, s))
                w.bind("<Button-5>", lambda e, s=st: _wheel(e, s))

        def _draw_cross(st) -> None:
            cv = st["canvas"]
            pos = st.get("cross")
            if not pos:
                hair = st.get("hair_h")
                if hair is not None:
                    st["hair_h"].place_forget()
                    st["hair_v"].place_forget()
                    st["hair_dot"].place_forget()
                    st["hair_placed"] = None
                cv.delete("cross")
                return
            x, y = int(pos[0]), int(pos[1])
            wh = st.get("wh") or (0, 0)
            w, h = int(wh[0]), int(wh[1])
            if w < 2 or h < 2:
                w = max(cv.winfo_width(), 2)
                h = max(cv.winfo_height(), 2)
                st["wh"] = (w, h)
            _bind_dual_hair(st)
            want = (x, y, int(w), int(h))
            if st.get("hair_placed") != want:
                st["hair_h"].configure(width=int(w), height=1, bg="#f2e14a")
                st["hair_v"].configure(width=1, height=int(h), bg="#f2e14a")
                st["hair_dot"].configure(width=3, height=3)
                st["hair_h"].place(x=0, y=y, width=int(w), height=1)
                st["hair_v"].place(x=x, y=0, width=1, height=int(h))
                st["hair_dot"].place(x=x - 1, y=y - 1, width=3, height=3)
                st["hair_placed"] = want
            ids = cv.find_withtag("cross")
            if len(ids) >= 3:
                cv.coords(ids[0], x, y, x + 1, y)
                cv.coords(ids[1], x, y, x, y + 1)
                cv.coords(ids[2], x, y, x + 1, y + 1)
                cv.itemconfig(ids[0], state="hidden")
                cv.itemconfig(ids[1], state="hidden")
                cv.itemconfig(ids[2], state="hidden")
                return
            cv.delete("cross")
            cv.create_line(x, y, x + 1, y, fill="#ffffff", tags="cross", state="hidden")
            cv.create_line(x, y, x, y + 1, fill="#ffffff", tags="cross", state="hidden")
            cv.create_oval(x, y, x + 1, y + 1, outline="#ffe14a", fill="#ffe14a", tags="cross", state="hidden")

        def _paint_mq(st) -> None:
            cv = st["canvas"]
            cv.delete("mq")
            mq = st.get("mq")
            if not mq:
                return
            outline = "#ffffff" if st.get("mq_kind") == "graphic" else "#ffe14a"
            cv.create_rectangle(mq[0], mq[1], mq[2], mq[3], outline=outline, tags="mq")

        def _hover(evt, st) -> None:
            _dual_xy(evt, st)
            if not getattr(self, "_cross_frozen", False):
                st["cross"] = (evt.x, evt.y)
            _draw_cross(st)
            lbl = getattr(self, "_dual_coord_lbl", None)
            if lbl is None:
                return
            now = time.perf_counter()
            if now - float(st.get("_hud_ts", 0) or 0) < 0.032:
                return
            st["_hud_ts"] = now
            x, y = _xy_mm(st, evt.x, evt.y)
            lbl.config(text=f"x={x:.3f}:y={y:.3f}")

        def _rect_mm(st, x0, y0, x1, y1):
            pts = (
                _xy_mm(st, x0, y0),
                _xy_mm(st, x0, y1),
                _xy_mm(st, x1, y0),
                _xy_mm(st, x1, y1),
            )
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            return min(xs), min(ys), max(xs), max(ys)

        def _hits_in_rect(st, x0, y0, x1, y1):
            xmin, ymin, xmax, ymax = _rect_mm(st, x0, y0, x1, y1)
            hits = []
            for i, p in enumerate(st["items"]):
                if xmin <= float(p.x) <= xmax and ymin <= float(p.y) <= ymax:
                    hits.append(i)
            return hits

        def _pads_in_rect(st, x0, y0, x1, y1):
            xmin, ymin, xmax, ymax = _rect_mm(st, x0, y0, x1, y1)
            hits = []
            for i, p in enumerate(st["items"]):
                for j, pad in enumerate(getattr(p, "pads", None) or ()):
                    if pad_hits_rect((pad[0], pad[1], pad[2], pad[3]), xmin, ymin, xmax, ymax):
                        hits.append((i, j))
            return hits

        def _nearest_pad(st, x, y):
            best = None
            z = max(float(st["zoom"]), 0.05)
            for i, p in enumerate(st["items"]):
                for j, pad in enumerate(getattr(p, "pads", None) or ()):
                    cx, cy = _mm_xy(st, pad[0], pad[1])
                    d = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
                    rad = max(float(pad[2]), float(pad[3]), 0.4) * ppm * z * 0.75 + 6.0
                    if d <= rad and (best is None or d < best[0]):
                        best = (d, i, j)
            return None if best is None else (best[1], best[2])

        def _dual_kind(evt, pressed=None):
            if evt_ctrl(evt):
                return "component"
            if evt_alt(evt):
                return "graphic"
            if pressed:
                return pressed
            return getattr(self, "_dual_sel_kind", None) or "component"

        def _apply_comp_hits(hits, add):
            if add:
                have = list(getattr(self, "_boxed", None) or [])
                seen = set(have)
                for i in hits:
                    if i not in seen:
                        have.append(i)
                        seen.add(i)
                self._boxed = have
            else:
                self._boxed = list(hits)
            if hits:
                self._sel_i = hits[0]

        def _apply_pad_hits(st, pads, add):
            if add:
                have = list(st.get("pad_sel") or [])
                seen = set(have)
                for key in pads:
                    if key not in seen:
                        have.append(key)
                        seen.add(key)
                st["pad_sel"] = have
            else:
                st["pad_sel"] = list(pads)
            self._dual_pad_sel = list(st.get("pad_sel") or [])

        def _finish_dual_sel():
            self._redraw_boxes()
            self._redraw_labels()
            self.refresh_demo_status()
            for v in views:
                _redraw(v)
            refresh = getattr(self, "_refresh_dual_list", None)
            if callable(refresh):
                refresh()

        def _click(evt, st) -> None:
            best, bd = None, 12.0
            for i, p in enumerate(st["items"]):
                cx, cy = _item_xy(st, p)
                d = ((evt.x - cx) ** 2 + (evt.y - cy) ** 2) ** 0.5
                if d < bd:
                    best, bd = i, d
            if best is None:
                return
            self._sel_i = best
            self._boxed = [best]
            self._redraw_boxes()
            self._redraw_labels()
            self.refresh_demo_status()
            for v in views:
                _redraw(v)
            refresh = getattr(self, "_refresh_dual_list", None)
            if callable(refresh):
                refresh()

        def _rpress(evt, st) -> None:
            _dual_xy(evt, st)
            prev = getattr(self, "_dual_active", None)
            self._dual_active = st
            if prev is not st:
                refresh = getattr(self, "_refresh_dual_list", None)
                if callable(refresh):
                    refresh()
            st["mq"] = [evt.x, evt.y, evt.x, evt.y]
            st["mq_kind"] = _dual_kind(evt)
            st["drag"] = None

        def _rmove(evt, st) -> None:
            _dual_xy(evt, st)
            _hover(evt, st)
            if not st.get("mq"):
                return
            st["mq"][2], st["mq"][3] = evt.x, evt.y
            _paint_mq(st)

        def _rrelease(evt, st) -> None:
            _dual_xy(evt, st)
            mq = st.get("mq")
            kind = _dual_kind(evt, st.get("mq_kind"))
            st["mq"] = None
            st["mq_kind"] = None
            if not mq:
                _redraw(st)
                return
            x0, y0, x1, y1 = mq
            if abs(x1 - x0) < 4 and abs(y1 - y0) < 4:
                if evt_shift(evt):
                    if kind == "graphic":
                        hit = _nearest_pad(st, evt.x, evt.y)
                        if hit is not None:
                            st["pad_sel"] = [k for k in (st.get("pad_sel") or []) if k != hit]
                            self._dual_pad_sel = list(st.get("pad_sel") or [])
                    else:
                        best, bd = None, 12.0
                        for i, p in enumerate(st["items"]):
                            cx, cy = _item_xy(st, p)
                            d = ((evt.x - cx) ** 2 + (evt.y - cy) ** 2) ** 0.5
                            if d < bd:
                                best, bd = i, d
                        if best is not None:
                            self._boxed = [x for x in (getattr(self, "_boxed", None) or []) if x != best]
                    _redraw(st)
                    return
                self._context_menu(evt)
                _redraw(st)
                return
            add = evt_shift(evt) or evt_alt(evt)
            if kind == "graphic":
                _apply_pad_hits(st, _pads_in_rect(st, x0, y0, x1, y1), add)
            else:
                _apply_comp_hits(_hits_in_rect(st, x0, y0, x1, y1), add)
            _finish_dual_sel()

        def select_rect(st, x0, y0, x1, y1):
            hits = _hits_in_rect(st, x0, y0, x1, y1)
            _apply_comp_hits(hits, False)
            _finish_dual_sel()
            return hits

        def select_pads(st, x0, y0, x1, y1, add=False):
            pads = _pads_in_rect(st, x0, y0, x1, y1)
            _apply_pad_hits(st, pads, add)
            _finish_dual_sel()
            return pads

        def _dual_list_view():
            st = getattr(self, "_dual_active", None)
            if st in views:
                return st
            return views[1]

        def _refresh_dual_counts() -> None:
            items = list(_dual_list_view()["items"])
            extracted = getattr(self, "_extracted", None)
            placed = len(items) if extracted is None else sum(1 for i in extracted if 0 <= i < len(items))
            lbl = getattr(self, "_dual_count_lbl", None)
            if lbl is not None:
                lbl.config(text=ysup_count_line(items, placed=placed))

        def _refresh_dual_list() -> None:
            box = getattr(self, "_dual_list", None)
            if box is None:
                return
            box.delete(0, tk.END)
            cur = getattr(self, "_sel_i", None)
            st = _dual_list_view()
            items = list(st["items"])
            for i, p in enumerate(items):
                extra = dict(getattr(p, "extra", None) or {})
                if not extra.get("machine"):
                    extra["machine"] = "1-yg200"
                    p.extra = extra
                box.insert(tk.END, ysup_placement_line(i, p, current=(i == cur), back=bool(st.get("mirror"))))
            if cur is not None and 0 <= cur < box.size():
                box.selection_clear(0, tk.END)
                box.selection_set(cur)
                box.see(cur)
            side_lbl = getattr(self, "_dual_list_lbl", None)
            if side_lbl is not None:
                if st.get("mirror"):
                    side = "子视图 反面"
                else:
                    side = "主视图 正面"
                kind = str(st.get("src_kind") or "").strip()
                side_lbl.config(text=f"{side} {len(items)} {kind}".strip())
            _refresh_dual_counts()

        def _dual_nudge(sx: int, sy: int):
            st = getattr(self, "_dual_active", None) or views[0]
            idxs = [i for i in (getattr(self, "_boxed", None) or []) if 0 <= i < len(st["items"])]
            if not idxs:
                return "break"
            step = self.move_step_mm()
            for i in idxs:
                shift_item(st["items"][i], sx * step, sy * step)
            for v in views:
                _redraw(v)
            _refresh_dual_list()
            return "break"

        def _dual_rotate90() -> None:
            st = getattr(self, "_dual_active", None) or views[0]
            idxs = [i for i in (getattr(self, "_boxed", None) or []) if 0 <= i < len(st["items"])]
            if not idxs:
                return
            for i in idxs:
                rotate_item(st["items"][i], 90)
            for v in views:
                _redraw(v)
            _refresh_dual_list()

        def _fit_local(st, idxs):
            rows = list(st.get("items") or [])
            use = [i for i in idxs if 0 <= i < len(rows)]
            if not use:
                use = list(range(len(rows)))
            if not use:
                return None
            xs: list[float] = []
            ys: list[float] = []
            for i in use:
                p = rows[i]
                xs.append(float(p.x))
                ys.append(float(p.y))
                for pad in getattr(p, "pads", None) or ():
                    xs.append(float(pad[0]))
                    ys.append(float(pad[1]))
            xmin, xmax = min(xs) - 1.0, max(xs) + 1.0
            ymin, ymax = min(ys) - 1.0, max(ys) + 1.0
            cv = st["canvas"]
            cw = max(cv.winfo_width(), 80)
            ch = max(cv.winfo_height(), 80)
            span_x = max((xmax - xmin) * ppm, 1.0)
            span_y = max((ymax - ymin) * ppm, 1.0)
            z = min(cw * 0.72 / span_x, ch * 0.72 / span_y, 12.0)
            st["zoom"] = max(0.15, z)
            st["board_key"] = None
            st["pan"] = [0.0, 0.0]
            cx_mm = (xmin + xmax) / 2.0
            cy_mm = (ymin + ymax) / 2.0
            sx, sy = _mm_xy(st, cx_mm, cy_mm)
            st["pan"] = [cw / 2.0 - sx, ch / 2.0 - sy]
            _redraw(st)
            return cx_mm, cy_mm

        def _local_zoom() -> None:
            boxed = list(getattr(self, "_boxed", None) or [])
            last = None
            for st in views:
                last = _fit_local(st, boxed) or last
            if last is None:
                return
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash("局部")
            lbl = getattr(self, "_dual_coord_lbl", None)
            if lbl is not None:
                lbl.config(text=f"x={last[0]:.3f}:y={last[1]:.3f}")

        def _compass_hit(st, x, y):
            for px, py, sx, sy in st.get("compass") or ():
                if abs(x - px) <= 22 and abs(y - py) <= 16:
                    return sx, sy
            return None

        def _lpress(evt, st) -> None:
            _dual_xy(evt, st)
            prev = getattr(self, "_dual_active", None)
            self._dual_active = st
            if prev is not st:
                _refresh_dual_list()
            st["drag"] = None
            hit = _compass_hit(st, evt.x, evt.y)
            if hit is not None:
                st["compass_hit"] = True
                st["mq"] = None
                st["lpress"] = None
                _dual_nudge(*hit)
                return
            st["compass_hit"] = False
            st["mq"] = [evt.x, evt.y, evt.x, evt.y]
            st["mq_kind"] = _dual_kind(evt)
            st["lpress"] = (evt.x, evt.y)

        def _lmove(evt, st) -> None:
            _dual_xy(evt, st)
            _hover(evt, st)
            if st.get("compass_hit"):
                return
            mq = st.get("mq")
            if not mq:
                return
            st["mq"][2], st["mq"][3] = evt.x, evt.y
            _paint_mq(st)

        def _lrelease(evt, st) -> None:
            _dual_xy(evt, st)
            if st.get("compass_hit"):
                st["compass_hit"] = False
                return
            origin = st.get("lpress")
            kind = _dual_kind(evt, st.get("mq_kind"))
            st["lpress"] = None
            st["mq"] = None
            st["mq_kind"] = None
            if origin is None:
                _redraw(st)
                return
            x0, y0 = origin
            x1, y1 = evt.x, evt.y
            add = evt_shift(evt) or evt_alt(evt)
            if abs(x1 - x0) < 4 and abs(y1 - y0) < 4:
                if kind == "graphic":
                    hit = _nearest_pad(st, evt.x, evt.y)
                    if hit is not None:
                        _apply_pad_hits(st, [hit], add)
                        _finish_dual_sel()
                    else:
                        _redraw(st)
                    return
                _click(evt, st)
                _redraw(st)
                return
            if kind == "graphic":
                _apply_pad_hits(st, _pads_in_rect(st, x0, y0, x1, y1), add)
            else:
                _apply_comp_hits(_hits_in_rect(st, x0, y0, x1, y1), add)
            _finish_dual_sel()

        def _bind(st) -> None:
            cv = st["canvas"]
            cv.bind("<ButtonPress-1>", lambda e, s=st: _lpress(e, s))
            cv.bind("<B1-Motion>", lambda e, s=st: _lmove(e, s))
            cv.bind("<ButtonRelease-1>", lambda e, s=st: _lrelease(e, s))
            cv.bind("<ButtonPress-2>", lambda e, s=st: _press(e, s))
            cv.bind("<B2-Motion>", lambda e, s=st: _move(e, s))
            cv.bind("<ButtonRelease-2>", lambda e, s=st: _release(e, s))
            cv.bind("<ButtonPress-3>", lambda e, s=st: _rpress(e, s))
            cv.bind("<B3-Motion>", lambda e, s=st: _rmove(e, s))
            cv.bind("<ButtonRelease-3>", lambda e, s=st: _rrelease(e, s))
            cv.bind("<MouseWheel>", lambda e, s=st: _wheel(e, s))
            cv.bind("<Button-4>", lambda e, s=st: _wheel(e, s))
            cv.bind("<Button-5>", lambda e, s=st: _wheel(e, s))
            cv.bind("<Motion>", lambda e, s=st: _hover(e, s))
            _bind_dual_hair(st)
        for st in views:
            _bind(st)

        def _first_draw(_evt=None) -> None:
            for st in views:
                cv = st["canvas"]
                try:
                    w, h = cv.winfo_width(), cv.winfo_height()
                except tk.TclError:
                    continue
                if w < 20 or h < 20:
                    continue
                key = (w, h)
                if st.get("ready") and st.get("wh") == key:
                    continue
                st["wh"] = key
                if not st.get("ready"):
                    _fit(st)
                    st["ready"] = True
                _redraw(st)

        left_c.bind("<Configure>", lambda e: _first_draw())
        right_c.bind("<Configure>", lambda e: _first_draw())
        list_fr = tk.Frame(win)
        list_fr.pack(fill=tk.X, padx=8, pady=2)
        self._dual_list_lbl = tk.Label(
            list_fr,
            text=f"子视图 反面 {len(back)} {back_kind}",
            font=FONT_UI,
        )
        self._dual_list_lbl.pack(anchor="w")
        jump = tk.Frame(list_fr)
        jump.pack(fill=tk.X)
        jvar = tk.StringVar()
        self._dual_jump_var = jvar
        tk.Label(jump, text="跳到序号", font=FONT_UI).pack(side=tk.LEFT)
        tk.Entry(jump, textvariable=jvar, width=8, font=FONT_MONO).pack(side=tk.LEFT, padx=4)

        def _jump_dual(_evt=None):
            try:
                n = int(float(str(jvar.get()).strip()))
            except (TypeError, ValueError):
                return
            st = _dual_list_view()
            items = st["items"]
            if not (1 <= n <= len(items)):
                return
            self._dual_active = st
            self._sel_i = n - 1
            self._boxed = [n - 1]
            _refresh_dual_list()
            for v in views:
                _redraw(v)

        def _show_dual_front():
            self._dual_active = views[0]
            _refresh_dual_list()

        def _show_dual_back():
            self._dual_active = views[1]
            _refresh_dual_list()

        tk.Button(jump, text="跳到序号", font=FONT_UI, command=_jump_dual).pack(side=tk.LEFT, padx=4)
        tk.Button(jump, text="正面", font=FONT_UI, command=_show_dual_front, width=4).pack(side=tk.LEFT, padx=2)
        tk.Button(jump, text="反面", font=FONT_UI, command=_show_dual_back, width=4).pack(side=tk.LEFT, padx=2)
        lb = tk.Listbox(list_fr, font=FONT_MONO, height=6)
        lb.pack(fill=tk.X, pady=4)
        for i, p in enumerate(back):
            extra = dict(getattr(p, "extra", None) or {})
            if not extra.get("machine"):
                extra["machine"] = "1-yg200"
                p.extra = extra
            lb.insert(tk.END, ysup_placement_line(i, p, current=False, back=True))
        self._dual_count_lbl = tk.Label(list_fr, text=ysup_count_line(back), font=FONT_MONO)
        self._dual_count_lbl.pack(anchor="w")

        def _pick_dual(_evt=None):
            sel = lb.curselection()
            if not sel:
                return
            i = int(sel[0])
            self._dual_active = _dual_list_view()
            self._sel_i = i
            self._boxed = [i]
            _refresh_dual_list()
            for v in views:
                _redraw(v)

        lb.bind("<Double-Button-1>", _pick_dual)
        lb.bind("<Return>", _pick_dual)
        self._dual_list = lb
        tools = tk.Frame(win, bg="#111")
        tools.pack(fill=tk.X, padx=8, pady=2)
        tk.Label(tools, text="移动量", fg="#ffe14a", bg="#111", font=FONT_MONO).pack(side=tk.LEFT)
        self._dual_step_lbl = tk.Label(
            tools,
            text=f"{self.move_step_mm():.3f} mm",
            fg="#ffe14a",
            bg="#111",
            font=FONT_MONO,
        )
        self._dual_step_lbl.pack(side=tk.LEFT, padx=4)
        for step in MOVE_STEPS:
            tk.Button(
                tools,
                text=f"{step:.3f}",
                font=FONT_UI,
                command=lambda s=step: self.set_move_step(s),
                width=6,
            ).pack(side=tk.LEFT, padx=1)
        self._dual_coord_lbl = tk.Label(
            tools,
            text="x=0.000:y=0.000",
            fg="#ffe14a",
            bg="#111",
            font=FONT_MONO,
        )
        self._dual_coord_lbl.pack(side=tk.RIGHT, padx=8)
        tk.Button(tools, text="90度R", font=FONT_UI, command=_dual_rotate90, width=6).pack(
            side=tk.LEFT, padx=6
        )
        tk.Button(tools, text="局部", font=FONT_UI, command=_local_zoom, width=6).pack(
            side=tk.LEFT, padx=6
        )
        for lab, sx, sy in (("X-", -1, 0), ("X+", 1, 0), ("Y-", 0, -1), ("Y+", 0, 1)):
            tk.Button(
                tools,
                text=lab,
                font=FONT_UI,
                command=lambda a=sx, b=sy: _dual_nudge(a, b),
                width=3,
            ).pack(side=tk.LEFT, padx=1)

        def _refresh_sel() -> None:
            for v in views:
                _redraw(v)
            _refresh_dual_list()

        def _dual_rows():
            st = getattr(self, "_dual_active", None) or views[0]
            return st, list(st.get("items") or [])

        def _dual_select_all_components():
            st, rows = _dual_rows()
            self._dual_sel_kind = "component"
            _apply_comp_hits(list(range(len(rows))), False)
            _refresh_sel()

        def _dual_clear_components():
            self._boxed = []
            self._sel_i = None
            _refresh_sel()

        def _dual_invert_components():
            st, rows = _dual_rows()
            cur = set(getattr(self, "_boxed", None) or [])
            _apply_comp_hits([i for i in range(len(rows)) if i not in cur], False)
            _refresh_sel()

        def _dual_select_same_kind():
            st, rows = _dual_rows()
            seed = self._sel_i if self._sel_i is not None and 0 <= self._sel_i < len(rows) else None
            if seed is None:
                boxed = getattr(self, "_boxed", None) or []
                if boxed and 0 <= boxed[0] < len(rows):
                    seed = boxed[0]
            if seed is None:
                return
            _apply_comp_hits(similar_indices(rows, seed), False)
            _refresh_sel()
            _dual_flash("已选同类 {0}".format(len(getattr(self, "_boxed", None) or [])))

        def _dual_select_same_field(field: str):
            import re
            st, rows = _dual_rows()
            seed = self._sel_i if self._sel_i is not None and 0 <= self._sel_i < len(rows) else None
            if seed is None:
                boxed = getattr(self, "_boxed", None) or []
                if boxed and 0 <= boxed[0] < len(rows):
                    seed = boxed[0]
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
            _apply_comp_hits(hits, False)
            _refresh_sel()

        def _dual_select_same_station():
            st, rows = _dual_rows()
            seed = self._sel_i if self._sel_i is not None and 0 <= self._sel_i < len(rows) else None
            if seed is None:
                boxed = getattr(self, "_boxed", None) or []
                if boxed and 0 <= boxed[0] < len(rows):
                    seed = boxed[0]
            if seed is None:
                return
            lib = (getattr(rows[seed], "library", "") or "").strip().upper()
            if lib:
                hits = [
                    i
                    for i, p in enumerate(rows)
                    if (getattr(p, "library", "") or "").strip().upper() == lib
                ]
            else:
                w = round(rows[seed].width, 1)
                h = round(rows[seed].height, 1)
                n = rows[seed].pad_count
                hits = [
                    i
                    for i, p in enumerate(rows)
                    if p.pad_count == n and round(p.width, 1) == w and round(p.height, 1) == h
                ]
            _apply_comp_hits(hits, False)
            _refresh_sel()

        def _dual_select_fiducials():
            import re
            st, rows = _dual_rows()
            hits = [
                i
                for i, p in enumerate(rows)
                if re.match(r"^(FID|MARK|M)\d+", (p.refdes or "").upper())
                or "基准" in (getattr(p, "part", "") or "")
            ]
            if not hits:
                hits = [i for i, p in enumerate(rows) if p.pad_count == 1]
            _apply_comp_hits(hits, False)
            _refresh_sel()

        def _dual_select_badmarks():
            import re
            st, rows = _dual_rows()
            hits = [
                i
                for i, p in enumerate(rows)
                if re.match(r"^(BM|BAD|SKIP|NG)", (p.refdes or "").upper())
                or "坏板" in (getattr(p, "part", "") or "")
            ]
            _apply_comp_hits(hits, False)
            _refresh_sel()

        def _dual_copy_size():
            st, rows = _dual_rows()
            seed = self._sel_i if self._sel_i is not None and 0 <= self._sel_i < len(rows) else None
            if seed is None:
                boxed = getattr(self, "_boxed", None) or []
                if boxed and 0 <= boxed[0] < len(rows):
                    seed = boxed[0]
            if seed is None:
                return
            w, h = rows[seed].width, rows[seed].height
            targets = list(getattr(self, "_boxed", None) or []) or [seed]
            n = 0
            for i in targets:
                if 0 <= i < len(rows):
                    rows[i].width = w
                    rows[i].height = h
                    n += 1
            _refresh_sel()
            _dual_flash("已同宽高 {0}".format(n))

        def _dual_all_pad_keys(st):
            return [
                (i, j)
                for i, p in enumerate(st["items"])
                for j in range(len(getattr(p, "pads", None) or ()))
            ]

        def _dual_select_all_graphics():
            st, _rows = _dual_rows()
            self._dual_sel_kind = "graphic"
            _apply_pad_hits(st, _dual_all_pad_keys(st), False)
            _refresh_sel()

        def _dual_clear_graphics():
            for v in views:
                v["pad_sel"] = []
            self._dual_pad_sel = []
            _refresh_sel()

        def _dual_invert_graphics():
            st, _rows = _dual_rows()
            cur = set(st.get("pad_sel") or [])
            _apply_pad_hits(st, [k for k in _dual_all_pad_keys(st) if k not in cur], False)
            _refresh_sel()

        def _dual_flash(msg):
            flash = getattr(self, "_flash_hud", None)
            if callable(flash):
                flash(msg)

        def _dual_snap_pads(st):
            stack = list(st.get("pad_undo") or [])
            stack.append([copy.deepcopy(p) for p in st.get("items") or []])
            st["pad_undo"] = stack

        def _dual_clear_sel(st):
            self._boxed = []
            self._sel_i = None
            st["pad_sel"] = []
            self._dual_pad_sel = []

        def _dual_delete_graphics(evt=None):
            st, rows = _dual_rows()
            sel = list(st.get("pad_sel") or [])
            if not sel:
                return "break"
            _dual_snap_pads(st)
            drop: dict[int, set[int]] = {}
            for i, j in sel:
                drop.setdefault(i, set()).add(j)
            items = st["items"]
            for i, gone in drop.items():
                if not (0 <= i < len(items)):
                    continue
                pads = [pad for j, pad in enumerate(getattr(items[i], "pads", None) or ()) if j not in gone]
                items[i].pads = pads
                items[i].pad_count = len(pads)
            st["pad_sel"] = []
            self._dual_pad_sel = []
            _refresh_sel()
            _dual_flash("已删除焊盘")
            return "break"

        def _dual_delete_boxed(evt=None):
            st, rows = _dual_rows()
            idxs = [i for i in (getattr(self, "_boxed", None) or []) if 0 <= i < len(rows)]
            if not idxs:
                return "break"
            n = len(idxs)
            drop = set(idxs)
            st["items"] = [p for i, p in enumerate(st["items"]) if i not in drop]
            _dual_clear_sel(st)
            _refresh_sel()
            _dual_flash("删除选中元件{0}个".format(n))
            return "break"

        def _dual_nearest_at(st, cx, cy, max_d=24.0):
            best, bd = None, float(max_d)
            for i, p in enumerate(st.get("items") or []):
                ix, iy = _item_xy(st, p)
                d = ((float(cx) - ix) ** 2 + (float(cy) - iy) ** 2) ** 0.5
                if d < bd:
                    best, bd = i, d
            return best

        def _dual_delete_under_cross(evt=None):
            st, _rows = _dual_rows()
            pos = st.get("cross")
            if not pos:
                return "break"
            i = _dual_nearest_at(st, pos[0], pos[1])
            if i is None:
                return "break"
            st["items"] = [p for n, p in enumerate(st["items"]) if n != i]
            _dual_clear_sel(st)
            _refresh_sel()
            _dual_flash("已删除鼠标下元件")
            return "break"

        def _dual_on_delete(evt=None):
            if evt is not None and evt_alt(evt):
                return _dual_delete_graphics(evt)
            if evt is not None and evt_shift(evt):
                return _dual_delete_boxed(evt)
            return _dual_delete_under_cross(evt)

        def _dual_undo_pads(evt=None):
            st, _rows = _dual_rows()
            stack = list(st.get("pad_undo") or [])
            if not stack:
                return "break"
            st["items"] = stack.pop()
            st["pad_undo"] = stack
            st["pad_sel"] = []
            self._dual_pad_sel = []
            _refresh_sel()
            _dual_flash("撤销已删除焊盘")
            return "break"

        def _popup_dual(menu, evt=None):
            try:
                if evt is not None and hasattr(evt, "x_root"):
                    menu.tk_popup(int(evt.x_root), int(evt.y_root))
                else:
                    menu.tk_popup(int(win.winfo_rootx()) + 120, int(win.winfo_rooty()) + 80)
            except tk.TclError:
                pass
            finally:
                try:
                    menu.grab_release()
                except tk.TclError:
                    pass

        def _dual_comp_menu(evt=None) -> None:
            menu = tk.Menu(win, tearoff=0, font=FONT_UI)
            menu.add_command(label="同类元件", command=_dual_select_same_kind)
            menu.add_command(label="一键同宽高", command=_dual_copy_size)
            menu.add_command(label="元件全选中", command=_dual_select_all_components)
            menu.add_command(label="选中同位号", command=lambda: _dual_select_same_field("refdes"))
            menu.add_command(label="选中同站位", command=_dual_select_same_station)
            menu.add_command(label="选中同编码", command=lambda: _dual_select_same_field("material"))
            menu.add_command(label="选中同规格", command=lambda: _dual_select_same_field("part"))
            menu.add_command(label="选中同部基准", command=_dual_select_fiducials)
            menu.add_command(label="选中同坏板标记", command=_dual_select_badmarks)
            menu.add_command(label="一键反选元件", command=_dual_invert_components)
            menu.add_command(label="元件全取消", command=_dual_clear_components)
            menu.add_command(label="光绘全取消", command=_dual_clear_graphics)
            menu.add_command(label="编辑元件", command=lambda: self.edit_component())
            menu.add_command(label="机器控制", command=self.open_machine_control)
            menu.add_command(label="删除选中元件", command=_dual_delete_boxed)
            self._dual_comp_menu = menu
            _popup_dual(menu, evt)

        def _dual_gfx_menu(evt=None) -> None:
            menu = tk.Menu(win, tearoff=0, font=FONT_UI)
            menu.add_command(label="光绘全选中", command=_dual_select_all_graphics)
            menu.add_command(label="光绘全取消", command=_dual_clear_graphics)
            menu.add_command(label="一键反选光绘", command=_dual_invert_graphics)
            menu.add_command(label="光绘框选", command=lambda: setattr(self, "_dual_sel_kind", "graphic"))
            menu.add_command(label="元件框选", command=lambda: setattr(self, "_dual_sel_kind", "component"))
            menu.add_command(label="删除选中光绘", command=_dual_delete_graphics)
            menu.add_command(label="拼块识别", command=self._show_panel_info)
            self._dual_gfx_menu = menu
            _popup_dual(menu, evt)

        tk.Button(tools, text="光绘动作", font=FONT_UI, command=_dual_gfx_menu, width=8).pack(
            side=tk.LEFT, padx=6
        )
        tk.Button(tools, text="元件动作", font=FONT_UI, command=_dual_comp_menu, width=8).pack(
            side=tk.LEFT, padx=6
        )
        bar = tk.Frame(win)
        bar.pack(fill=tk.X, pady=4)
        tk.Button(bar, text="应用反面镜像", font=FONT_UI, command=self.apply_back_mirror).pack(
            side=tk.LEFT, padx=8
        )
        tk.Button(bar, text="应用正反坐标", font=FONT_UI, command=self.apply_front_back).pack(
            side=tk.LEFT, padx=8
        )
        tk.Button(bar, text="保存（S）", font=FONT_UI, command=self.apply_front_back).pack(
            side=tk.LEFT, padx=8
        )
        tk.Button(bar, text="关闭", font=FONT_UI, command=win.destroy).pack(side=tk.LEFT, padx=8)
        win.bind("<Control-s>", lambda e: self.apply_front_back())
        win.bind("<Alt-s>", lambda e: self.apply_front_back())
        win.bind("<Alt-S>", lambda e: self.apply_front_back())
        win.bind("<Left>", lambda e: _dual_nudge(-1, 0))
        win.bind("<Right>", lambda e: _dual_nudge(1, 0))
        win.bind("<Up>", lambda e: _dual_nudge(0, 1))
        win.bind("<Down>", lambda e: _dual_nudge(0, -1))
        win.bind("<Key-1>", lambda e: self.set_move_step(MOVE_STEPS[0], e))
        win.bind("<Key-2>", lambda e: self.set_move_step(MOVE_STEPS[1], e))
        win.bind("<Key-3>", lambda e: self.set_move_step(MOVE_STEPS[2], e))
        win.bind("<Delete>", _dual_on_delete)
        win.bind("<Shift-Delete>", _dual_on_delete)
        win.bind("<Alt-Delete>", _dual_on_delete)
        win.bind("<Control-z>", _dual_undo_pads)
        win.bind("<Control-Z>", _dual_undo_pads)
        self._dual_photos = photos
        self._dual_win = win
        self._dual_views = views
        self._dual_select_rect = select_rect
        self._dual_select_pads = select_pads
        self._dual_select_all_components = _dual_select_all_components
        self._dual_select_same_kind = _dual_select_same_kind
        self._dual_copy_size = _dual_copy_size
        self._dual_select_all_graphics = _dual_select_all_graphics
        self._dual_clear_graphics = _dual_clear_graphics
        self._dual_delete_graphics = _dual_delete_graphics
        self._dual_delete_boxed = _dual_delete_boxed
        self._dual_delete_under_cross = _dual_delete_under_cross
        self._dual_on_delete = _dual_on_delete
        self._dual_undo_pads = _dual_undo_pads
        self._dual_xy_mm = _xy_mm
        self._dual_mm_xy = _mm_xy
        self._dual_local_zoom = _local_zoom
        self._dual_redraw = _redraw
        self._refresh_dual_list = _refresh_dual_list
        self._dual_pad_poly = _pad_poly
        self._dual_hover = _hover
        self._dual_sel_kind = getattr(self, "_dual_sel_kind", None) or "component"
        self._dual_pad_sel = []
        self._dual_active = views[0]
        self._refresh_dual_list = _refresh_dual_list
        _refresh_dual_list()
        win.after(40, _first_draw)

    def apply_back_mirror(self) -> None:
        views = getattr(self, "_dual_views", None) or []
        if len(views) < 2:
            return
        front = list(views[0].get("items") or [])
        if not front:
            return
        pitch = float(views[1].get("pitch_x") or 0.0)
        if pitch <= 0:
            xs = [float(p.x) for p in front]
            pitch = (max(xs) - min(xs) + 10.0) if xs else 10.0
        _front, back = front_back_pair(front, pitch_x=pitch)
        views[1]["items"] = back
        views[1]["src_kind"] = "镜像正面"
        views[1]["pitch_x"] = pitch
        redraw = getattr(self, "_dual_redraw", None)
        if callable(redraw):
            for st in views:
                redraw(st)
        refresh = getattr(self, "_refresh_dual_list", None)
        if callable(refresh):
            refresh()
        self._flash_sel("已应用反面镜像")

    def apply_front_back(self) -> None:
        views = getattr(self, "_dual_views", None) or []
        if len(views) < 2 or self.result is None:
            return
        front = list(views[0]["items"])
        back = list(views[1]["items"])
        stamp_work_table(front, "A工作台")
        stamp_work_table(back, "B工作台")
        self.result.placements = front + back
        self._boxed = []
        self._sel_i = None
        self._redraw_labels()
        self._redraw_boxes()
        self.refresh_demo_status()
        self._flash_sel("已应用正反坐标")
        self.open_placement_list()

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
        msg = f"已反识别 {n} 颗 SOT"
        flash = getattr(self, "_flash_hud", None)
        if callable(flash):
            flash(msg)
        else:
            self._flash_sel(msg)

    def _pack_machine_control(self, parent, extra=None, *, start_row: int = 0, columns: int = 1) -> dict:
        seed = {**(getattr(self, "_machine_control", None) or {}), **dict(extra or {})}
        values = machine_control_values(seed)
        vars_ = {}
        cols = max(1, int(columns))
        for i, (key, lab, choices, _default) in enumerate(MACHINE_CONTROL_FIELDS):
            var = tk.StringVar(value=values[key])
            vars_[key] = var
            r = start_row + i // cols
            c = (i % cols) * 2
            tk.Label(parent, text=lab, font=FONT_UI).grid(row=r, column=c, sticky="e", padx=6, pady=2)
            tk.OptionMenu(parent, var, *choices).grid(row=r, column=c + 1, sticky="w", padx=6, pady=2)
        return vars_

    def open_machine_control(self) -> None:
        prev = getattr(self, "_mc_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except tk.TclError:
                pass
        rows = self._edit_rows()
        idxs = [i for i in (getattr(self, "_boxed", None) or []) if 0 <= i < len(rows)]
        if not idxs:
            i = getattr(self, "_sel_i", None)
            if i is not None and 0 <= i < len(rows):
                idxs = [i]
        extra = dict(getattr(self, "_machine_control", None) or {})
        if idxs:
            extra = {**extra, **dict(getattr(rows[idxs[0]], "extra", None) or {})}
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("520x320")
        tk.Label(win, text="机器控制", font=FONT_UI).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=6)
        body = tk.Frame(win)
        body.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=8)
        vars_ = self._pack_machine_control(body, extra, start_row=0)

        def _save() -> None:
            vals = {k: v.get() for k, v in vars_.items()}
            self._machine_control = machine_control_values(vals)
            for i in idxs:
                apply_machine_control(rows[i], vals)
            self._after_item_edit()
            self._flash_sel("已设置机器控制")
            win.destroy()

        bar = tk.Frame(win)
        bar.grid(row=2, column=0, columnspan=2, pady=8)
        tk.Button(bar, text="确定", command=_save, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        tk.Button(bar, text="取消", command=win.destroy, font=FONT_UI).pack(side=tk.LEFT, padx=6)
        self._mc_win = win
        win._mc_vars = vars_

    def open_bga_editor(self) -> None:
        # 不需要完整 YSUP 元件库编辑器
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
            self._flash_sel("请先选中球栅元件")
            return
        grid = bga_from_pads(list(item.pads))
        win = tk.Toplevel(self.root)
        win.title(APP_TITLE)
        win.geometry("760x820")
        mc_vars = {}
        tk.Label(win, text="随机球栅编辑", font=FONT_UI).pack(anchor="w", padx=8, pady=4)
        kinds = tk.Frame(win)
        kinds.pack(anchor="w", padx=8)
        kind_var = tk.StringVar(value=BGA_KINDS[2])
        for name in BGA_KINDS:
            tk.Radiobutton(kinds, text=name, variable=kind_var, value=name, font=FONT_UI).pack(
                side=tk.LEFT, padx=2
            )
        info = "未能拟合网格"
        pitch_x = pitch_y = 1.0
        if grid:
            info = (
                f"中心 ({grid.x:.3f},{grid.y:.3f})  "
                f"{grid.rows}x{grid.cols}  间距 {grid.pitch_x:.3f}/{grid.pitch_y:.3f}  "
                f"缺球 {len(grid.missing)}"
            )
            item.x, item.y = grid.x, grid.y
            item.part = item.part or f"BGA_{grid.rows}x{grid.cols}"
            pitch_x = grid.pitch_x or 1.0
            pitch_y = grid.pitch_y or 0.0
        tk.Label(win, text=info, font=FONT_MONO).pack(anchor="w", padx=8)
        cv = tk.Canvas(win, bg="#111", width=680, height=240, highlightthickness=0)
        cv.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)
        state = {"pads": list(item.pads), "sel": None}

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
            for i, (x, y, w, h) in enumerate(pads):
                px = 40 + (x - minx) * s
                py = 300 - (y - miny) * s
                r = max(2, min(w, h) * s * 0.35)
                fill = "#ffe14a" if state["sel"] == i else "#444"
                cv.create_oval(px - r, py - r, px + r, py + r, outline="#ffe14a", fill=fill, tags="ball")
                name = bga_ball_label(x, y, grid, fallback=str(i + 1))
                cv.create_text(px, py - r - 8, text=name, fill="#ffe14a", font=FONT_MONO, tags="ball")

        def _hit_ball(evt):
            pads = state["pads"]
            if not pads:
                return None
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
            return best

        def _click_ball(evt) -> None:
            state["sel"] = _hit_ball(evt)
            _redraw_balls()

        def _apply_bga() -> None:
            item.pads = list(state["pads"])
            item.pad_count = len(item.pads)
            item.part = kind_var.get() or item.part
            if grid:
                item.x, item.y = grid.x, grid.y
            set_machine_fields(
                item,
                feeder=feeder_var.get(),
                nozzle=nozzle_var.get(),
                pick_angle=pick_var.get(),
                speed=speed_var.get(),
                kind=kind_var.get(),
                line=line_var.get(),
            )
            apply_machine_control(item, {k: v.get() for k, v in mc_vars.items()})
            self._machine_control = machine_control_values({**(getattr(self, "_machine_control", None) or {}), **{k: v.get() for k, v in mc_vars.items()}})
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
                self._flash_sel("球位表为空")
                return
            state["pads"] = balls
            state["sel"] = None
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
            self._flash_sel(f"已导出 {len(state['pads'])} 个球位")

        def _add_ball() -> None:
            state["pads"].append(next_bga_ball(state["pads"], pitch_x=pitch_x, pitch_y=0.0))
            state["sel"] = len(state["pads"]) - 1
            _redraw_balls()

        def _insert_ball() -> None:
            i = state["sel"]
            ball = next_bga_ball(state["pads"], pitch_x=pitch_x, pitch_y=pitch_y)
            if i is None:
                state["pads"].append(ball)
                state["sel"] = len(state["pads"]) - 1
            else:
                state["pads"].insert(i + 1, ball)
                state["sel"] = i + 1
            _redraw_balls()

        def _delete_ball() -> None:
            i = state["sel"]
            if i is None or not (0 <= i < len(state["pads"])):
                return
            state["pads"].pop(i)
            state["sel"] = None if not state["pads"] else min(i, len(state["pads"]) - 1)
            _redraw_balls()

        def _copy_balls() -> None:
            if state["sel"] is not None and 0 <= state["sel"] < len(state["pads"]):
                self._bga_clip = [state["pads"][state["sel"]]]
            else:
                self._bga_clip = list(state["pads"])

        def _paste_balls() -> None:
            clip = list(getattr(self, "_bga_clip", None) or [])
            if not clip:
                return
            for ball in clip:
                if state["pads"]:
                    state["pads"].append(next_bga_ball(state["pads"], pitch_x=pitch_x, pitch_y=0.0))
                else:
                    state["pads"].append(ball)
            state["sel"] = len(state["pads"]) - 1
            _redraw_balls()

        cv.bind("<Button-1>", _click_ball)
        bar = tk.Frame(win)
        bar.pack(pady=4)
        for lab, cmd in (
            ("导入球位", _import_pos),
            ("导出球位", _export_pos),
            ("复制", _copy_balls),
            ("粘贴", _paste_balls),
            ("插入", _insert_ball),
            ("添加", _add_ball),
            ("删除", _delete_ball),
            ("取消", win.destroy),
            ("OK", _apply_bga),
        ):
            tk.Button(bar, text=lab, font=FONT_UI, command=cmd).pack(side=tk.LEFT, padx=2)

        def _save_to_db(which: str) -> None:
            from .library import LibPart, upsert_part
            part = LibPart(
                name=getattr(item, "part", "") or item.refdes or "BGA",
                kind=kind_var.get() or "倒装芯片",
                feeder="自动托盘交换器",
                width=float(item.width or 0),
                height=float(item.height or 0),
                library=str(getattr(item, "library", "") or ""),
                material=str(getattr(item, "material", "") or ""),
                extra={"pads": list(state["pads"])},
            )
            upsert_part(part, which, getattr(self, "_lib_root", None))
            self._flash_sel(f"已写入{'COMMON数据库' if which == 'common' else '用户数据库'}")

        def _open_db(which: str) -> None:
            from .library import apply_part, default_common_parts, load_db
            parts = load_db(which, getattr(self, "_lib_root", None), fill_defaults=which == "common")
            if not parts and which == "common":
                parts = default_common_parts()
            dlg = tk.Toplevel(win)
            dlg.title(APP_TITLE)
            tk.Label(dlg, text="COMMON数据库" if which == "common" else "用户数据库", font=FONT_UI).pack(
                anchor="w", padx=8, pady=4
            )
            dlg.geometry("920x420")
            from .library import open_feeder_catalog, pack_lib_table, save_db, selected_lib_index

            def _persist(*_a) -> None:
                save_db(parts, which, getattr(self, "_lib_root", None))

            tree = pack_lib_table(dlg, parts, on_commit=_persist, lib_root=getattr(self, "_lib_root", None))
            dlg._lib_tree = tree

            def _apply_selected():
                i = selected_lib_index(tree)
                if i is None:
                    return None
                part = parts[i]
                apply_part(item, part)
                extra = part.extra or {}
                if extra.get("pads"):
                    state["pads"] = [tuple(x) for x in extra["pads"]]
                    _redraw_balls()
                if part.kind:
                    kind_var.set(part.kind)
                if part.feeder:
                    feeder_var.set(part.feeder)
                return part

            def _pick() -> None:
                if _apply_selected() is None:
                    return
                self._flash_sel("已设置")
                dlg.destroy()

            def _copy_set() -> None:
                from .library import copy_and_set
                i = selected_lib_index(tree)
                seed = parts[i] if i is not None else None
                part = copy_and_set(
                    item,
                    seed,
                    which,
                    getattr(self, "_lib_root", None),
                    kind=kind_var.get(),
                    feeder=feeder_var.get(),
                    pads=state["pads"],
                )
                extra = part.extra or {}
                if extra.get("pads"):
                    state["pads"] = [tuple(x) for x in extra["pads"]]
                    _redraw_balls()
                self._flash_sel("已复制并设置")
                dlg.destroy()

            row = tk.Frame(dlg)
            row.pack(pady=4)
            def _reverse_pick() -> None:
                pick_var.set(f"{invert_pick_angle(pick_var.get()):.3f}")
                i = selected_lib_index(tree)
                if i is not None:
                    apply_part(item, parts[i])
                dlg.destroy()

            tk.Button(row, text="逆设置", font=FONT_UI, command=_reverse_pick).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="设置", font=FONT_UI, command=_pick).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="复制&设置", font=FONT_UI, command=_copy_set).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="供料器种类", font=FONT_UI, command=lambda: open_feeder_catalog(dlg, getattr(self, "_lib_root", None), on_change=_refresh_feeders)).pack(side=tk.LEFT, padx=2)
            tk.Button(row, text="关闭", font=FONT_UI, command=dlg.destroy).pack(side=tk.LEFT, padx=2)

        def _reverse_set() -> None:
            pick_var.set(f"{invert_pick_angle(pick_var.get()):.3f}")
            extra = dict(getattr(item, "extra", None) or {})
            extra["pick_angle"] = pick_var.get()
            extra["reverse"] = "1"
            extra["line_path"] = ysup_line_path(line_var.get())
            item.extra = extra

        dbbar = tk.Frame(win)
        dbbar.pack(pady=2)
        tk.Label(win, text="简易倒装芯片 / 标准片式元件 / 特殊形状", font=FONT_UI).pack()
        from tkinter import ttk
        nb = ttk.Notebook(win)
        nb.pack(fill=tk.X, padx=8, pady=4)
        frm_mc = tk.Frame(nb)
        frm_mh = tk.Frame(nb)
        frm_ci = tk.Frame(nb)
        frm_mi = tk.Frame(nb)
        frm_ch = tk.Frame(nb)
        nb.add(frm_mc, text="机器控制")
        nb.add(frm_mh, text="标记帮助")
        nb.add(frm_ci, text="元件信息")
        nb.add(frm_mi, text="标记信息")
        nb.add(frm_ch, text="元件帮助")
        ex = dict(getattr(item, "extra", None) or {})
        feeder_var = tk.StringVar(value=str(ex.get("feeder") or "自动托盘交换器"))
        nozzle_var = tk.StringVar(value=str(ex.get("nozzle") or "CN065"))
        pick_var = tk.StringVar(value=str(ex.get("pick_angle") or "0.000"))
        speed_var = tk.StringVar(value=str(ex.get("speed") or "100"))
        line_var = tk.StringVar(
            value=str(ex.get("line_path") or ysup_line_path(ex.get("line") or "生产线3"))
        )
        from .library import FEEDER_TYPES, load_feeder_types, open_feeder_catalog
        lib_root = getattr(self, "_lib_root", None)
        tk.Label(frm_mc, text="供料器", font=FONT_UI).grid(row=0, column=0, sticky="e", padx=6, pady=2)
        feeder_cb = ttk.Combobox(
            frm_mc, textvariable=feeder_var, values=load_feeder_types(lib_root) or FEEDER_TYPES, width=20, font=FONT_MONO
        )
        feeder_cb.grid(row=0, column=1, padx=6, pady=2)
        win._feeder_cb = feeder_cb

        def _refresh_feeders(*_a) -> None:
            try:
                feeder_cb.configure(values=load_feeder_types(lib_root) or FEEDER_TYPES)
            except tk.TclError:
                pass

        def _open_feeders() -> None:
            open_feeder_catalog(win, lib_root, on_change=_refresh_feeders)
        for r, lab, var in (
            (1, "吸嘴", nozzle_var),
            (2, "拾取角度", pick_var),
            (3, "速度", speed_var),
            (4, "生产线", line_var),
        ):
            tk.Label(frm_mc, text=lab, font=FONT_UI).grid(row=r, column=0, sticky="e", padx=6, pady=2)
            tk.Entry(frm_mc, textvariable=var, width=22, font=FONT_MONO).grid(row=r, column=1, padx=6, pady=2)
        spd = tk.Frame(frm_mc)
        spd.grid(row=5, column=0, columnspan=2, pady=4)
        for n in (20, 40, 60, 80):
            tk.Button(spd, text=str(n), font=FONT_UI, width=4, command=lambda v=n: speed_var.set(str(v))).pack(
                side=tk.LEFT, padx=2
            )
        tk.Label(frm_mc, text=ysup_line_path(line_var.get()), font=FONT_MONO).grid(
            row=6, column=0, columnspan=2, sticky="w", padx=6, pady=2
        )
        mc_vars.update(self._pack_machine_control(frm_mc, ex, start_row=7, columns=2))
        win._mc_vars = mc_vars
        tk.Label(
            frm_mh,
            text="Mark1 / Mark2 用于进板对准。在主视图十字线处点装配。",
            font=FONT_UI,
            wraplength=520,
            justify="left",
        ).pack(anchor="w", padx=8, pady=8)
        tk.Label(
            frm_ci,
            text=f"{item.refdes or ''}  {getattr(item, 'part', '') or ''}  "
            f"{float(item.width or 0):.3f}x{float(item.height or 0):.3f} mm  "
            f"焊盘 {len(state['pads'])}",
            font=FONT_MONO,
            justify="left",
        ).pack(anchor="w", padx=8, pady=8)
        tk.Label(
            frm_mi,
            text="\n".join(
                f"{m.get('name')}: X={float(m.get('x') or 0):.3f} Y={float(m.get('y') or 0):.3f} R={float(m.get('r') or 0):.3f}"
                for m in (getattr(self, "_marks", None) or [])
            ) or "Mark1 / Mark2",
            font=FONT_MONO,
            justify="left",
        ).pack(anchor="w", padx=8, pady=8)
        tk.Label(
            frm_ch,
            text="复制/粘贴/插入/添加/删除 编辑球位；导入导出 .pos；OK 写回封装。",
            font=FONT_UI,
            wraplength=520,
            justify="left",
        ).pack(anchor="w", padx=8, pady=8)
        def _footer_set() -> None:
            item.pads = list(state["pads"])
            item.pad_count = len(item.pads)
            set_machine_fields(
                item,
                feeder=feeder_var.get(),
                nozzle=nozzle_var.get(),
                pick_angle=pick_var.get(),
                speed=speed_var.get(),
                kind=kind_var.get(),
                line=line_var.get(),
            )
            apply_machine_control(item, {k: v.get() for k, v in mc_vars.items()})
            self._machine_control = machine_control_values({**(getattr(self, "_machine_control", None) or {}), **{k: v.get() for k, v in mc_vars.items()}})
            self._redraw_labels()
            self._redraw_boxes()
            self._flash_sel("已设置")

        def _footer_copy_set() -> None:
            item.pads = list(state["pads"])
            item.pad_count = len(item.pads)
            set_machine_fields(
                item,
                feeder=feeder_var.get(),
                nozzle=nozzle_var.get(),
                pick_angle=pick_var.get(),
                speed=speed_var.get(),
                kind=kind_var.get(),
                line=line_var.get(),
            )
            apply_machine_control(item, {k: v.get() for k, v in mc_vars.items()})
            self._machine_control = machine_control_values({**(getattr(self, "_machine_control", None) or {}), **{k: v.get() for k, v in mc_vars.items()}})
            from .library import copy_and_set
            copy_and_set(
                item,
                None,
                "user",
                getattr(self, "_lib_root", None),
                kind=kind_var.get(),
                feeder=feeder_var.get(),
                pads=state["pads"],
            )
            self._redraw_labels()
            self._redraw_boxes()
            self._flash_sel("已复制并设置")

        for lab, cmd in (
            ("用户数据库", lambda: _open_db("user")),
            ("COMMON数据库", lambda: _open_db("common")),
            ("供料器种类", _open_feeders),
            ("逆设置", _reverse_set),
            ("设置", _footer_set),
            ("复制&设置", _footer_copy_set),
            ("关闭", win.destroy),
        ):
            tk.Button(dbbar, text=lab, font=FONT_UI, command=cmd).pack(side=tk.LEFT, padx=2)
        self._bga_win = win
        _redraw_balls()
        self._redraw_labels()
