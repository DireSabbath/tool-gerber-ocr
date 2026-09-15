"""Altium / YuHua ImpPro Pick&Place CSV: CAD coordinates for a Gerber job."""

from __future__ import annotations

import csv
import os
from datetime import datetime
from pathlib import Path

from .match import Placement

PP_FIELDS = ["Designator", "Center-X(mm)", "Center-Y(mm)", "Rotation", "Layer"]

_X_KEYS = ("center-x(mm)", "center-x", "mid-x(mm)", "mid-x", "x(mm)", "x")
_Y_KEYS = ("center-y(mm)", "center-y", "mid-y(mm)", "mid-y", "y(mm)", "y")
_REF_KEYS = ("designator", "refdes", "\u4f4d\u53f7", "name")
_ROT_KEYS = ("rotation", "rot", "\u65cb\u8f6c")
_LAYER_KEYS = ("layer", "side", "\u9762")


def looks_like_pick_place_name(name: str) -> bool:
    n = (name or "").lower()
    return n.endswith(".csv") and "pick" in n and "place" in n


def _add_hint(hints: list[str], raw: str) -> None:
    text = (raw or "").strip()
    if len(text) < 4:
        return
    if text not in hints:
        hints.append(text)


def _job_hints(files: list[Path], folders: list[Path]) -> list[str]:
    hints: list[str] = []
    for folder in folders:
        _add_hint(hints, folder.name)
    for path in files:
        if path.suffix.lower() == ".csv":
            continue
        _add_hint(hints, path.parent.name)
        _add_hint(hints, path.stem)
        prefix = ""
        for ch in path.stem:
            if ch.isalnum():
                prefix += ch
            else:
                break
        _add_hint(hints, prefix)
    return hints


def _name_matches_job(path: Path, hints: list[str]) -> bool:
    compact = path.name.lower().replace(" ", "").replace("_", "").replace("-", "").replace(".", "")
    for hint in hints:
        h = hint.lower().replace(" ", "").replace("_", "").replace("-", "").replace(".", "")
        if len(h) >= 4 and h in compact:
            return True
    return False


def _scan_folder(folder: Path) -> list[Path]:
    hits: list[Path] = []
    try:
        ents = os.scandir(folder)
    except OSError:
        return hits
    with ents:
        for ent in ents:
            try:
                if not ent.is_file():
                    continue
            except OSError:
                continue
            if looks_like_pick_place_name(ent.name):
                hits.append(Path(ent.path))
    return hits


def find_pick_place_csv(files: list[str] | str | Path) -> Path | None:
    """Pick Place CSV next to Gerbers, or a parent file named for this job."""
    listed: list[Path] = []
    folders: list[Path] = []
    seen: set[str] = set()

    def add_folder(folder: Path) -> None:
        key = str(folder)
        if key in seen:
            return
        seen.add(key)
        folders.append(folder)

    if isinstance(files, (str, Path)):
        path = Path(files)
        if path.is_dir():
            add_folder(path)
        else:
            listed.append(path)
            add_folder(path.parent)
    else:
        for raw in files or []:
            path = Path(raw)
            if path.suffix.lower() == ".csv" or looks_like_pick_place_name(path.name):
                listed.append(path)
            add_folder(path if path.is_dir() else path.parent)

    hints = _job_hints(listed, folders)
    same: list[Path] = []
    for path in listed:
        if looks_like_pick_place_name(path.name) and path.is_file():
            same.append(path)
    for folder in folders:
        same.extend(_scan_folder(folder))
    uniq: list[Path] = []
    seen_hit: set[str] = set()
    for path in same:
        key = str(path)
        if key in seen_hit:
            continue
        seen_hit.add(key)
        uniq.append(path)
    if uniq:
        uniq.sort(
            key=lambda p: (0 if _name_matches_job(p, hints) else 1, len(p.name), p.name.lower())
        )
        return uniq[0]

    parents: list[Path] = []
    for folder in folders:
        parent = folder.parent
        if parent != folder:
            parents.extend(_scan_folder(parent))
    matched = [p for p in parents if p.is_file() and _name_matches_job(p, hints)]
    if matched:
        matched.sort(key=lambda p: (len(p.name), p.name.lower()))
        return matched[0]
    return _bundled_pick_place(hints)


def _bundled_pick_place(hints: list[str]) -> Path | None:
    folder = Path(__file__).resolve().parent / "data"
    if not folder.is_dir():
        return None
    hits: list[Path] = []
    try:
        ents = os.scandir(folder)
    except OSError:
        return None
    with ents:
        for ent in ents:
            try:
                if not ent.is_file():
                    continue
            except OSError:
                continue
            path = Path(ent.path)
            if looks_like_pick_place_name(path.name) and _name_matches_job(path, hints):
                hits.append(path)
    if not hits:
        return None
    hits.sort(key=lambda p: (len(p.name), p.name.lower()))
    return hits[0]


def _norm_header(name: str) -> str:
    return (name or "").strip().lower().replace(" ", "")


def _col(row: dict, keys: tuple[str, ...]) -> str:
    mapped = {_norm_header(k): v for k, v in row.items() if k is not None}
    for key in keys:
        if key in mapped and str(mapped[key] or "").strip():
            return str(mapped[key]).strip()
    return ""


def _layer_letter(raw: str) -> str:
    s = (raw or "").strip().lower()
    if s.startswith("b") or "bottom" in s or s in {"d", "\u5e95", "\u53cd\u9762"}:
        return "B"
    return "T"


def _layer_name(letter: str) -> str:
    return "BottomLayer" if str(letter).upper().startswith("B") else "TopLayer"


def _float(raw: str) -> float:
    s = (raw or "").strip().replace(",", "")
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def load_pick_place_csv(path: str | Path) -> list[Placement]:
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    start = 0
    for i, line in enumerate(lines):
        head = line.split(",", 1)[0].strip().lower()
        if head in {"designator", "refdes", "\u4f4d\u53f7"}:
            start = i
            break
    else:
        return []
    reader = csv.DictReader(lines[start:])
    out: list[Placement] = []
    for row in reader:
        if not row:
            continue
        ref = _col(row, _REF_KEYS)
        if not ref or set(ref) <= {"=", "-"}:
            continue
        x = _float(_col(row, _X_KEYS))
        y = _float(_col(row, _Y_KEYS))
        rot = _float(_col(row, _ROT_KEYS))
        layer = _col(row, _LAYER_KEYS) or "TopLayer"
        letter = _layer_letter(layer)
        out.append(
            Placement(
                refdes=ref,
                x=x,
                y=y,
                rotation=rot,
                pad_count=1,
                width=0.4,
                height=0.4,
                score=1.0,
                match="P&P",
                source="cad",
                extra={"side": letter, "\u9762": letter, "layer": layer},
            )
        )
    return out


def format_pp_num(value: float) -> str:
    n = float(value)
    if abs(n - round(n)) < 1e-9:
        return str(int(round(n)))
    s = f"{n:.3f}".rstrip("0").rstrip(".")
    return s if s else "0"


def write_pick_place_csv(
    placements: list[Placement],
    path: str | Path,
    *,
    title: str = "",
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    name = title or path.name
    banner = (
        "Altium Designer Pick and Place Locations,,,,\n"
        f"{name},,,,\n"
        ",,,,\n"
        "========================================================================================================================,,,,\n"
        "File Design Information:,,,,\n"
        ",,,,\n"
        f"Date:       {now:%y-%m-%d},,,,\n"
        f"Time:       {now:%H:%M},,,,\n"
        "Revision:   0,,,,\n"
        "Variant:    No variations,,,,\n"
        "Units used: mm,,,,\n"
        ",,,,\n"
    )
    with path.open("w", encoding="utf-8", newline="") as fh:
        fh.write(banner)
        w = csv.writer(fh)
        w.writerow(PP_FIELDS)
        for p in placements:
            if not str(p.refdes or "").strip():
                continue
            extra = p.extra or {}
            layer = extra.get("layer") or _layer_name(extra.get("side") or extra.get("\u9762") or "T")
            w.writerow(
                [
                    p.refdes,
                    format_pp_num(p.x),
                    format_pp_num(p.y),
                    format_pp_num(p.rotation),
                    layer,
                ]
            )
    return path
