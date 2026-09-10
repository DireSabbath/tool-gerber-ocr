"""Yamaha 风格元件库：用户数据库 / COMMON 数据库，可随存档重新链接。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_TITLE = "Gerber 位号识别"

FULL_YSUP_LIB_EDITOR = False  # 不需要完整 YSUP 元件库编辑器

FEEDER_TYPES = (
    "8mm带式",
    "12mm带式",
    "16mm带式",
    "24mm带式",
    "32mm带式",
    "自动托盘交换器",
)
PART_KINDS = (
    "标准片式元件",
    "特殊形状",
    "倒装芯片",
    "Ball元件",
    "简易BGA",
    "BGA",
    "简易倒装芯片",
    "简易倒装片",
)
LIB_TABLE_COLUMNS = ("序号", "库号码", "名称", "供料器", "元件类别", "W", "H")
LIB_TABLE_KEYS = ("seq", "library", "name", "feeder", "kind", "w", "h")


@dataclass
class LibPart:
    name: str
    kind: str = "标准片式元件"
    feeder: str = "8mm带式"
    width: float = 0.0
    height: float = 0.0
    library: str = ""
    material: str = ""
    extra: dict = field(default_factory=dict)


def db_dir(root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root)
    return Path.home() / ".gerber_ocr"


def db_path(which: str = "user", root: str | Path | None = None) -> Path:
    name = "common.json" if which in ("common", "COMMON", "COMMON数据库") else "user.json"
    return db_dir(root) / name


def load_db(which: str = "user", root: str | Path | None = None, *, fill_defaults: bool = False) -> list[LibPart]:
    path = db_path(which, root)
    if not path.is_file():
        if fill_defaults and which in ("common", "COMMON", "COMMON数据库"):
            return default_common_parts()
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = raw.get("parts") if isinstance(raw, dict) else raw
    out: list[LibPart] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        out.append(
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
    return out


def save_db(parts: list[LibPart], which: str = "user", root: str | Path | None = None) -> Path:
    path = db_path(which, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "app": APP_TITLE,
        "which": "common" if which in ("common", "COMMON", "COMMON数据库") else "user",
        "parts": [asdict(p) for p in parts],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def catalog_path(root: str | Path | None = None) -> Path:
    return db_dir(root) / "catalog.json"


def _read_catalog(root: str | Path | None = None) -> dict:
    path = catalog_path(root)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_catalog(data: dict, root: str | Path | None = None) -> Path:
    path = catalog_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "app": APP_TITLE,
        "feeders": list(data.get("feeders") or []),
        "kinds": list(data.get("kinds") or []),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _clean_names(items, defaults) -> tuple[str, ...]:
    out: list[str] = []
    for x in items or []:
        s = str(x or "").strip()
        if s and s not in out:
            out.append(s)
    return tuple(out) if out else tuple(defaults)


def load_feeder_types(root: str | Path | None = None) -> tuple[str, ...]:
    data = _read_catalog(root)
    if "feeders" not in data:
        return tuple(FEEDER_TYPES)
    return _clean_names(data.get("feeders"), FEEDER_TYPES)


def save_feeder_types(items, root: str | Path | None = None) -> Path:
    data = _read_catalog(root)
    data["feeders"] = list(_clean_names(items, FEEDER_TYPES))
    if "kinds" not in data or not data["kinds"]:
        data["kinds"] = list(PART_KINDS)
    return _write_catalog(data, root)


def load_part_kinds(root: str | Path | None = None) -> tuple[str, ...]:
    data = _read_catalog(root)
    if "kinds" not in data:
        return tuple(PART_KINDS)
    return _clean_names(data.get("kinds"), PART_KINDS)


def save_part_kinds(items, root: str | Path | None = None) -> Path:
    data = _read_catalog(root)
    data["kinds"] = list(_clean_names(items, PART_KINDS))
    if "feeders" not in data or not data["feeders"]:
        data["feeders"] = list(FEEDER_TYPES)
    return _write_catalog(data, root)


def add_feeder_type(name: str, root: str | Path | None = None) -> tuple[str, ...]:
    cur = list(load_feeder_types(root))
    s = str(name or "").strip()
    if s and s not in cur:
        cur.append(s)
        save_feeder_types(cur, root)
    return load_feeder_types(root)


def remove_feeder_type(name: str, root: str | Path | None = None) -> tuple[str, ...]:
    s = str(name or "").strip()
    cur = [x for x in load_feeder_types(root) if x != s]
    save_feeder_types(cur, root)
    return load_feeder_types(root)


def open_feeder_catalog(parent, root: str | Path | None = None, *, on_change=None):
    """Add/remove feeder names; Combobox and table editors reread the saved list."""
    import tkinter as tk

    prev = getattr(parent, "_feeder_cat_win", None)
    if prev is not None:
        try:
            if prev.winfo_exists():
                prev.lift()
                prev.focus_force()
                return prev
        except tk.TclError:
            pass
    win = tk.Toplevel(parent)
    win.title(APP_TITLE)
    win.geometry("440x380")
    lab = "\u4f9b\u6599\u5668\u79cd\u7c7b"
    tk.Label(win, text=lab, font=("TkDefaultFont", 10)).pack(anchor="w", padx=8, pady=4)
    items = list(load_feeder_types(root))
    lb = tk.Listbox(win, height=10, font=("TkFixedFont", 10))
    lb.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
    for name in items:
        lb.insert(tk.END, name)
    row = tk.Frame(win)
    row.pack(fill=tk.X, padx=8, pady=2)
    var = tk.StringVar()
    ent = tk.Entry(row, textvariable=var, font=("TkDefaultFont", 10))
    ent.pack(side=tk.LEFT, fill=tk.X, expand=True)

    def _notify() -> None:
        if callable(on_change):
            on_change(tuple(items))

    def _refresh_lb() -> None:
        lb.delete(0, tk.END)
        for name in items:
            lb.insert(tk.END, name)

    def _add(_evt=None) -> None:
        name = (var.get() or "").strip()
        if not name:
            return
        if name not in items:
            items.append(name)
            save_feeder_types(items, root)
            _refresh_lb()
            _notify()
        var.set("")

    def _delete() -> None:
        sel = lb.curselection()
        if not sel or len(items) <= 1:
            return
        items.pop(int(sel[0]))
        save_feeder_types(items, root)
        _refresh_lb()
        _notify()

    def _ok() -> None:
        save_feeder_types(items, root)
        _notify()
        win.destroy()

    tk.Button(row, text="\u6dfb\u52a0", command=_add).pack(side=tk.LEFT, padx=2)
    tk.Button(row, text="\u5220\u9664", command=_delete).pack(side=tk.LEFT, padx=2)
    bot = tk.Frame(win)
    bot.pack(pady=6)
    tk.Button(bot, text="\u786e\u5b9a", command=_ok).pack(side=tk.LEFT, padx=4)
    tk.Button(bot, text="\u5173\u95ed", command=win.destroy).pack(side=tk.LEFT, padx=4)
    ent.bind("<Return>", _add)
    win._feeder_list = lb
    win._feeder_entry = ent
    win._feeder_items = items
    parent._feeder_cat_win = win
    return win


def upsert_part(part: LibPart, which: str = "user", root: str | Path | None = None) -> list[LibPart]:
    parts = load_db(which, root)
    key = (part.name or "").upper()
    kept = [p for p in parts if (p.name or "").upper() != key]
    kept.append(part)
    save_db(kept, which, root)
    return kept


def copy_and_set(
    placement,
    seed: LibPart | None,
    which: str = "user",
    root: str | Path | None = None,
    *,
    kind: str = "",
    feeder: str = "",
    pads=None,
) -> LibPart:
    """复制当前元件到库槽位并写回元件（复制&设置）。"""
    src = seed or LibPart(
        name=getattr(placement, "part", "") or getattr(placement, "refdes", "") or "part"
    )
    extra = dict(src.extra or {})
    extra["part"] = getattr(placement, "part", "") or extra.get("part") or src.name
    balls = pads if pads is not None else getattr(placement, "pads", None)
    if balls:
        extra["pads"] = [tuple(x) for x in balls]
    part = LibPart(
        name=src.name or getattr(placement, "part", "") or getattr(placement, "refdes", "") or "part",
        kind=kind or src.kind or "标准片式元件",
        feeder=feeder or src.feeder or "8mm带式",
        width=float(getattr(placement, "width", 0) or 0) or float(src.width or 0),
        height=float(getattr(placement, "height", 0) or 0) or float(src.height or 0),
        library=str(src.library or getattr(placement, "library", "") or ""),
        material=str(src.material or getattr(placement, "material", "") or ""),
        extra=extra,
    )
    upsert_part(part, which, root)
    apply_part(placement, part)
    return part


def lib_row_text(part: LibPart) -> str:
    """COMMON/user db row: library name feeder kind W H."""
    lib = str(part.library or part.material or "0")
    name = str(part.name or "")
    feeder = str(part.feeder or "8mm带式")
    kind = str(part.kind or "标准片式元件")
    return f"{lib} {name} {feeder} {kind} {float(part.width or 0):.3f} {float(part.height or 0):.3f}"


def lib_table_values(part: LibPart, index: int = 0) -> tuple[str, ...]:
    """YSUP-style table cells: seq library name feeder kind W H."""
    return (
        str(int(index) + 1),
        str(part.library or part.material or "0"),
        str(part.name or ""),
        str(part.feeder or "8mm带式"),
        str(part.kind or "标准片式元件"),
        f"{float(part.width or 0):.3f}",
        f"{float(part.height or 0):.3f}",
    )


def selected_lib_index(tree) -> int | None:
    sel = getattr(tree, "selection", lambda: ())()
    if not sel:
        return None
    iid = str(sel[0])
    try:
        return int(iid)
    except ValueError:
        kids = list(tree.get_children())
        return kids.index(iid) if iid in kids else None


def set_lib_cell(part: LibPart, column: str, value: str) -> None:
    """Write one YSUP table cell back onto a library part."""
    raw = str(value or "").strip()
    if column == "library":
        part.library = raw
    elif column == "name":
        part.name = raw
    elif column == "feeder":
        part.feeder = raw or FEEDER_TYPES[0]
    elif column == "kind":
        part.kind = raw or PART_KINDS[0]
    elif column == "w":
        try:
            part.width = float(raw)
        except ValueError:
            pass
    elif column == "h":
        try:
            part.height = float(raw)
        except ValueError:
            pass


def _lib_editor_commit(tree) -> None:
    import tkinter as tk

    wdg = getattr(tree, "_lib_editor", None)
    if wdg is None:
        return
    iid = getattr(tree, "_lib_edit_iid", None)
    col = getattr(tree, "_lib_edit_col", None)
    try:
        val = wdg.get()
    except tk.TclError:
        val = ""
    try:
        wdg.destroy()
    except tk.TclError:
        pass
    tree._lib_editor = None
    tree._lib_edit_iid = None
    tree._lib_edit_col = None
    parts = list(getattr(tree, "_lib_parts", None) or [])
    if iid is None or col is None:
        return
    try:
        i = int(iid)
    except (TypeError, ValueError):
        return
    if not (0 <= i < len(parts)):
        return
    set_lib_cell(parts[i], col, val)
    try:
        tree.item(iid, values=lib_table_values(parts[i], i))
    except tk.TclError:
        pass
    cb = getattr(tree, "_lib_on_commit", None)
    if callable(cb):
        cb(parts[i], i, col)


def begin_lib_cell_edit(tree, iid, column: str):
    """Place an Entry or Combobox over one library-table cell."""
    import tkinter as tk
    from tkinter import ttk

    if column in ("seq",):
        return None
    if getattr(tree, "_lib_editor", None) is not None:
        _lib_editor_commit(tree)
    tree.update_idletasks()
    bbox = tree.bbox(iid, column)
    if not bbox:
        try:
            tree.see(iid)
            tree.update_idletasks()
        except tk.TclError:
            pass
        bbox = tree.bbox(iid, column)
    if not bbox:
        return None
    x, y, bw, bh = bbox
    cur = ""
    try:
        cur = str(tree.set(iid, column) or "")
    except tk.TclError:
        pass
    var = tk.StringVar(value=cur)
    root = getattr(tree, "_lib_root", None)
    combo = {"feeder": load_feeder_types(root), "kind": load_part_kinds(root)}
    if column in combo:
        wdg = ttk.Combobox(tree, textvariable=var, values=combo[column], font=("TkFixedFont", 9))
        wdg.bind("<<ComboboxSelected>>", lambda e: _lib_editor_commit(tree))
    else:
        wdg = tk.Entry(tree, textvariable=var, font=("TkFixedFont", 9))
        wdg.bind("<FocusOut>", lambda e: _lib_editor_commit(tree))
    wdg.place(x=x, y=y, width=max(int(bw), 72), height=max(int(bh), 20))
    wdg.bind("<Return>", lambda e: _lib_editor_commit(tree))
    wdg.bind("<Escape>", lambda e: (_lib_cancel(tree)))
    try:
        wdg.focus_set()
    except tk.TclError:
        pass
    tree._lib_editor = wdg
    tree._lib_edit_iid = str(iid)
    tree._lib_edit_col = column
    return wdg


def _lib_cancel(tree) -> None:
    import tkinter as tk

    wdg = getattr(tree, "_lib_editor", None)
    tree._lib_editor = None
    tree._lib_edit_iid = None
    tree._lib_edit_col = None
    if wdg is not None:
        try:
            wdg.destroy()
        except tk.TclError:
            pass


def bind_lib_table_edit(tree, parts, *, on_commit=None):
    """Double-click a cell to edit feeder/kind (Combobox) or other fields."""
    import tkinter as tk

    tree._lib_parts = parts
    tree._lib_on_commit = on_commit

    def _dbl(evt):
        region = tree.identify("region", evt.x, evt.y)
        if region != "cell":
            return
        iid = tree.identify_row(evt.y)
        col_id = tree.identify_column(evt.x)
        if not iid or not col_id:
            return
        try:
            idx = int(str(col_id).lstrip("#")) - 1
        except ValueError:
            return
        if not (0 <= idx < len(LIB_TABLE_KEYS)):
            return
        begin_lib_cell_edit(tree, iid, LIB_TABLE_KEYS[idx])

    tree.bind("<Double-1>", _dbl)
    return tree


def pack_lib_table(parent, parts, *, height: int = 14, on_commit=None, lib_root=None):
    """COMMON/user database as a column table, not a one-line Listbox."""
    import tkinter as tk
    from tkinter import ttk

    wrap = tk.Frame(parent)
    wrap.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
    cols = LIB_TABLE_KEYS
    tree = ttk.Treeview(wrap, columns=cols, show="headings", height=height)
    widths = (52, 100, 180, 120, 110, 70, 70)
    for col, head, w in zip(cols, LIB_TABLE_COLUMNS, widths):
        tree.heading(col, text=head)
        tree.column(col, width=w, anchor="w", stretch=True)
    vsb = tk.Scrollbar(wrap, orient=tk.VERTICAL, command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)
    for i, part in enumerate(parts):
        tree.insert("", "end", iid=str(i), values=lib_table_values(part, i))
    parent._lib_tree = tree
    if lib_root is None:
        lib_root = getattr(parent, "_lib_root", None)
    tree._lib_root = lib_root
    bind_lib_table_edit(tree, parts, on_commit=on_commit)
    return tree


def default_common_parts() -> list[LibPart]:
    """对照演示 COMMON 库里的片式 / 倒装默认条目。"""
    chip = "标准片式元件"
    tape = "8mm带式"
    return [
        LibPart(
            name="1nF10%_50V0603",
            kind=chip,
            feeder=tape,
            width=0.75,
            height=1.5,
            library="305000040",
            material="1nF10%_50V0603",
        ),
        LibPart(
            name="0R_0603_5%",
            kind=chip,
            feeder=tape,
            width=0.8,
            height=1.6,
            library="1002",
            material="0R_0603_5%",
        ),
        LibPart(
            name="BGA",
            kind="倒装芯片",
            feeder="自动托盘交换器",
            width=3.5,
            height=3.5,
            library="255",
            material="BGA",
        ),
        LibPart(
            name="SPECIAL",
            kind="特殊形状",
            feeder=tape,
            width=30.0,
            height=30.0,
            library="255",
            material="SPECIAL",
        ),
        LibPart(name="R0805", kind=chip, feeder=tape, width=1.25, height=2.0, library="502", material="R0805"),
        LibPart(name="R1206", kind=chip, feeder=tape, width=1.6, height=3.2, library="503", material="R1206"),
        LibPart(name="R1210", kind=chip, feeder=tape, width=2.5, height=3.2, library="504", material="R1210"),
        LibPart(name="R1806", kind=chip, feeder=tape, width=1.6, height=4.5, library="505", material="R1806"),
    ]


def part_from_fdx_row(row) -> LibPart:
    extra = dict(getattr(row, "extra", None) or {})
    name = str(
        extra.get("name")
        or getattr(row, "part", "")
        or getattr(row, "refdes", "")
        or "part"
    )
    return LibPart(
        name=name,
        kind=str(extra.get("kind") or "标准片式元件"),
        feeder=str(extra.get("feeder") or "8mm带式"),
        width=float(extra.get("width") or 0),
        height=float(extra.get("height") or 0),
        library=str(extra.get("library") or extra.get("库号") or ""),
        material=str(getattr(row, "part", "") or extra.get("material") or name),
        extra=dict(extra),
    )


def part_from_placement(p, *, kind: str = "标准片式元件") -> LibPart:
    return LibPart(
        name=getattr(p, "refdes", "") or getattr(p, "part", "") or "part",
        kind=kind,
        feeder="8mm带式",
        width=float(getattr(p, "width", 0) or 0),
        height=float(getattr(p, "height", 0) or 0),
        library=str(getattr(p, "library", "") or ""),
        material=str(getattr(p, "material", "") or ""),
        extra={"part": getattr(p, "part", "") or "", "pads": getattr(p, "pad_count", 0) or 0},
    )


def apply_part(placement, part: LibPart) -> None:
    if part.width:
        placement.width = float(part.width)
    if part.height:
        placement.height = float(part.height)
    if part.library:
        placement.library = part.library
    if part.material:
        placement.material = part.material
    extra = dict(getattr(placement, "extra", None) or {})
    if part.feeder:
        extra["feeder"] = part.feeder
    if part.kind:
        extra["kind"] = part.kind
    if part.extra.get("part") and not getattr(placement, "part", ""):
        placement.part = str(part.extra["part"])
    pads = part.extra.get("pads")
    if pads:
        extra["pads"] = [tuple(x) for x in pads]
        placement.pads = [tuple(x) for x in pads]
        placement.pad_count = len(placement.pads)
    placement.extra = extra
