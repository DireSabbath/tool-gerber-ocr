"""???? / ????????????????????"""

from __future__ import annotations

import json
from pathlib import Path

from .match import Placement


ARCHIVE_VERSION = 1
ARCHIVE_EXTS = {".kcjson", ".kc", ".json"}


def _place_to_dict(p: Placement) -> dict:
    return {
        "refdes": p.refdes,
        "x": p.x,
        "y": p.y,
        "rotation": p.rotation,
        "pad_count": p.pad_count,
        "width": p.width,
        "height": p.height,
        "score": p.score,
        "match": p.match,
        "ocr_text": getattr(p, "ocr_text", ""),
        "source": getattr(p, "source", "paste"),
        "pads": [list(t) for t in (p.pads or ())],
        "part": getattr(p, "part", ""),
        "library": getattr(p, "library", ""),
        "material": getattr(p, "material", ""),
    }


def _place_from_dict(d: dict) -> Placement:
    pads = [tuple(p) for p in d.get("pads") or ()]
    return Placement(
        refdes=str(d.get("refdes") or ""),
        x=float(d.get("x") or 0),
        y=float(d.get("y") or 0),
        rotation=float(d.get("rotation") or 0),
        pad_count=int(d.get("pad_count") or len(pads)),
        width=float(d.get("width") or 0),
        height=float(d.get("height") or 0),
        score=float(d.get("score") or 0),
        match=str(d.get("match") or "archive"),
        ocr_text=str(d.get("ocr_text") or ""),
        source=str(d.get("source") or "archive"),
        pads=pads,
        part=str(d.get("part") or ""),
        library=str(d.get("library") or ""),
        material=str(d.get("material") or ""),
    )


def dump_archive(
    path: str | Path,
    *,
    files: list[str],
    placements: list[Placement],
    origin_mm: tuple[float, float] = (0.0, 0.0),
    marks: list[dict] | None = None,
    panel: dict | None = None,
    layer_name: str = "",
) -> Path:
    path = Path(path)
    payload = {
        "version": ARCHIVE_VERSION,
        "app": "Gerber ????",
        "files": [str(f) for f in files],
        "layer_name": layer_name,
        "origin_mm": [float(origin_mm[0]), float(origin_mm[1])],
        "marks": marks or [],
        "panel": panel or {},
        "placements": [_place_to_dict(p) for p in placements],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_archive(path: str | Path) -> dict:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["placements"] = [_place_from_dict(p) for p in data.get("placements") or []]
    origin = data.get("origin_mm") or [0.0, 0.0]
    data["origin_mm"] = (float(origin[0]), float(origin[1]))
    data["files"] = [str(f) for f in data.get("files") or []]
    return data


def is_archive(path: str | Path) -> bool:
    p = Path(path)
    if p.suffix.lower() in ARCHIVE_EXTS:
        return True
    try:
        head = p.read_text(encoding="utf-8", errors="replace")[:80]
    except OSError:
        return False
    return '"app"' in head and "placements" in head
