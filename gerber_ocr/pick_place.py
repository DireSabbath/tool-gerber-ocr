"""Pick&Place CSV used as CAD coordinates when Gerber clustering cannot match."""

from __future__ import annotations

import csv
import os
from datetime import datetime
from pathlib import Path

from .match import Placement

PP_FIELDS = ["Designator", "Center-X(mm)", "Center-Y(mm)", "Rotation", "Layer"]
_DS2_JOB = "ds2l02196a"

_X_KEYS = ("center-x(mm)", "center-x", "mid-x(mm)", "mid-x", "x(mm)", "x")
_Y_KEYS = ("center-y(mm)", "center-y", "mid-y(mm)", "mid-y", "y(mm)", "y")
_REF_KEYS = ("designator", "refdes", "\u4f4d\u53f7", "name")
_ROT_KEYS = ("rotation", "rot", "\u65cb\u8f6c")
_LAYER_KEYS = ("layer", "side", "\u9762")


def looks_like_pick_place_name(name: str) -> bool:
    n = (name or "").lower()
    return n.endswith(".csv") and "pick" in n and "place" in n


def _is_ds2_job(files: list[str] | str | Path) -> bool:
    if isinstance(files, (str, Path)):
        paths = [Path(files)]
    else:
        paths = [Path(p) for p in files or []]
    for path in paths:
        for part in (path.name, path.stem, path.parent.name):
            n = part.lower().replace(" ", "").replace("_", "").replace("-", "").replace(".", "")
            if _DS2_JOB in n:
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


def _bundled_ds2() -> Path | None:
    path = Path(__file__).resolve().parent / "data" / "Pick.Place.for.DS2L02196A.csv"
    return path if path.is_file() else None


def find_pick_place_csv(files: list[str] | str | Path) -> Path | None:
    """Same-folder Pick Place CSV, or the bundled DS2 table for that job."""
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
        add_folder(path if path.is_dir() else path.parent)
    else:
        for raw in files or []:
            path = Path(raw)
            add_folder(path if path.is_dir() else path.parent)

    hits: list[Path] = []
    for folder in folders:
        hits.extend(_scan_folder(folder))
    if hits:
        hits.sort(key=lambda p: (len(p.name), p.name.lower()))
        return hits[0]
    if _is_ds2_job(files):
        return _bundled_ds2()
    return None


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


def placement_layer(p: Placement) -> str:
    extra = p.extra or {}
    layer = extra.get("layer")
    if layer:
        return str(layer)
    return _layer_name(extra.get("side") or extra.get("\u9762") or "T")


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
            w.writerow(
                [
                    p.refdes,
                    format_pp_num(p.x),
                    format_pp_num(p.y),
                    format_pp_num(p.rotation),
                    placement_layer(p),
                ]
            )
    return path
