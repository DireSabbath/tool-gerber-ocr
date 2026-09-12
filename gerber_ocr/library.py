"""Yamaha 风格元件库：用户数据库 / COMMON 数据库，可随存档重新链接。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_TITLE = "Gerber 位号识别"

FULL_YSUP_LIB_EDITOR = False  # 不需要完整 YSUP 元件库编辑器
FEEDER_CATALOG_TITLE = "供料器种类"
LIB_TABLE_HINT = "双击单元格可改供料器和元件类别"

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
NOZZLE_TYPES = (
    "TYPE-201",
    "TYPE-202",
    "TYPE-203",
    "TYPE-204",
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
        "nozzles": list(data.get("nozzles") or []),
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


def load_nozzle_types(root: str | Path | None = None) -> tuple[str, ...]:
    data = _read_catalog(root)
    if "nozzles" not in data:
        return tuple(NOZZLE_TYPES)
    return _clean_names(data.get("nozzles"), NOZZLE_TYPES)


def save_nozzle_types(items, root: str | Path | None = None) -> Path:
    data = _read_catalog(root)
    data["nozzles"] = list(_clean_names(items, NOZZLE_TYPES))
    if "feeders" not in data or not data["feeders"]:
        data["feeders"] = list(FEEDER_TYPES)
    if "kinds" not in data or not data["kinds"]:
        data["kinds"] = list(PART_KINDS)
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


def _which_common(which: str) -> bool:
    return str(which or "").lower().startswith("common")


def set_lib_row(
    which: str,
    row: int,
    column: str,
    value: str,
    root: str | Path | None = None,
) -> LibPart:
    """Load one library, write a YSUP table cell, persist."""
    parts = load_db(which, root, fill_defaults=_which_common(which))
    idx = int(row)
    if idx < 0 or idx >= len(parts):
        raise ValueError("lib row out of range")
    set_lib_cell(parts[idx], column, value)
    save_db(parts, which, root)
    return parts[idx]


def copy_and_set_many(
    placements,
    which: str = "user",
    root: str | Path | None = None,
    selected=None,
) -> tuple[int, Path]:
    """Copy selected (or all) board parts into the user/COMMON library."""
    n = 0
    if selected is None:
        idxs = list(range(len(placements or [])))
    else:
        idxs = [int(i) for i in selected]
    for i in idxs:
        if i < 0 or i >= len(placements):
            continue
        p = placements[i]
        extra = dict(getattr(p, "extra", None) or {})
        seed = part_from_placement(p)
        copy_and_set(
            p,
            seed,
            which,
            root,
            kind=str(extra.get("kind") or ""),
            feeder=str(extra.get("feeder") or ""),
            pads=getattr(p, "pads", None),
        )
        n += 1
    return n, db_path(which, root)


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


def apply_part(placement, part: LibPart, *, overwrite: bool = False) -> None:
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
    name = str(part.extra.get("part") or "")
    if overwrite:
        name = name or str(part.name or "")
    if name and (overwrite or not getattr(placement, "part", "")):
        placement.part = name
    pads = part.extra.get("pads")
    if pads:
        extra["pads"] = [tuple(x) for x in pads]
        placement.pads = [tuple(x) for x in pads]
        placement.pad_count = len(placement.pads)
    placement.extra = extra


def apply_lib_to_selected(
    placements,
    which: str = "user",
    root: str | Path | None = None,
    selected=None,
    row: int = 0,
    name: str = "",
) -> tuple[int, str]:
    """Stamp one COMMON/user library row onto selected board parts."""
    parts = load_db(which, root, fill_defaults=_which_common(which))
    part = None
    want = str(name or "").strip()
    if want:
        for item in parts:
            if str(item.name or "") == want:
                part = item
                break
    if part is None and parts:
        idx = int(row or 0)
        if idx < 0 or idx >= len(parts):
            raise ValueError("lib row out of range")
        part = parts[idx]
    if part is None:
        return 0, ""
    if selected is None:
        idxs = list(range(len(placements or [])))
    else:
        idxs = [int(i) for i in selected]
    n = 0
    for i in idxs:
        if i < 0 or i >= len(placements):
            continue
        apply_part(placements[i], part, overwrite=True)
        n += 1
    return n, str(part.name or "")
