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


def load_db(which: str = "user", root: str | Path | None = None) -> list[LibPart]:
    path = db_path(which, root)
    if not path.is_file():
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


def lib_row_text(part: LibPart) -> str:
    """COMMON/user db row: library name feeder kind W H."""
    lib = str(part.library or part.material or "0")
    name = str(part.name or "")
    feeder = str(part.feeder or "8mm带式")
    kind = str(part.kind or "标准片式元件")
    return f"{lib} {name} {feeder} {kind} {float(part.width or 0):.3f} {float(part.height or 0):.3f}"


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
    if part.extra.get("part") and not getattr(placement, "part", ""):
        placement.part = str(part.extra["part"])
