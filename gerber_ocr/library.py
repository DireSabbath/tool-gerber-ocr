"""Yamaha 风格元件库：用户数据库 / COMMON 数据库，可随存档重新链接。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_TITLE = "Gerber 位号识别"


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
