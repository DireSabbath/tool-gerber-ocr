"""图纸存档：焊盘坐标、基准、拼板、图层路径与元件库。"""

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
        "extra": dict(getattr(p, "extra", None) or {}),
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
        extra=dict(d.get("extra") or {}),
    )


def layer_snapshot(layers) -> list[dict]:
    out = []
    for layer in layers or []:
        out.append(
            {
                "key": str(getattr(layer, "key", "") or ""),
                "name": str(getattr(layer, "name", "") or ""),
                "visible": bool(getattr(layer, "visible", True)),
                "selectable": bool(getattr(layer, "selectable", True)),
                "offset_x": float(getattr(layer, "offset_x", 0.0) or 0.0),
                "offset_y": float(getattr(layer, "offset_y", 0.0) or 0.0),
                "angle": float(getattr(layer, "angle", 0.0) or 0.0),
                "positive": bool(getattr(layer, "positive", True)),
                "flip_x": bool(getattr(layer, "flip_x", False)),
                "flip_y": bool(getattr(layer, "flip_y", False)),
            }
        )
    return out


def apply_layer_snapshot(layers, states) -> None:
    rows = [s for s in (states or []) if isinstance(s, dict)]
    by_key = {str(s.get("key") or ""): s for s in rows}
    by_name = {str(s.get("name") or ""): s for s in rows}
    for layer in layers or []:
        st = by_key.get(str(getattr(layer, "key", "") or "")) or by_name.get(
            str(getattr(layer, "name", "") or "")
        )
        if not st:
            continue
        if "visible" in st:
            layer.visible = bool(st.get("visible"))
        if "selectable" in st:
            layer.selectable = bool(st.get("selectable"))
        layer.offset_x = float(st.get("offset_x") or 0.0)
        layer.offset_y = float(st.get("offset_y") or 0.0)
        layer.angle = float(st.get("angle") or 0.0)
        if "positive" in st:
            layer.positive = bool(st.get("positive"))
        if "flip_x" in st:
            layer.flip_x = bool(st.get("flip_x"))
        if "flip_y" in st:
            layer.flip_y = bool(st.get("flip_y"))


def dump_archive(
    path: str | Path,
    *,
    files: list[str],
    placements: list[Placement],
    origin_mm: tuple[float, float] = (0.0, 0.0),
    marks: list[dict] | None = None,
    panel: dict | None = None,
    layer_name: str = "",
    library: dict | None = None,
    layers: list | None = None,
) -> Path:
    path = Path(path)
    payload = {
        "version": ARCHIVE_VERSION,
        "app": "Gerber 位号识别",
        "files": [str(f) for f in files],
        "layer_name": layer_name,
        "origin_mm": [float(origin_mm[0]), float(origin_mm[1])],
        "marks": marks or [],
        "panel": panel or {},
        "placements": [_place_to_dict(p) for p in placements],
        "library": library or {},
        "layers": layers or [],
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


def relink_archive_files(data: dict, search_dirs) -> list[str]:
    """档案里的 Gerber 路径失效时，按文件名在搜索目录里重新链接。"""
    dirs = [Path(d) for d in (search_dirs or []) if d]
    missing: list[str] = []
    linked: list[str] = []
    for item in data.get("files") or []:
        path = Path(item)
        if path.is_file():
            linked.append(str(path))
            continue
        found = None
        for folder in dirs:
            cand = folder / path.name
            if cand.is_file():
                found = cand
                break
            try:
                for child in folder.rglob(path.name):
                    if child.is_file():
                        found = child
                        break
            except OSError:
                found = None
            if found is not None:
                break
        if found is not None:
            linked.append(str(found))
        else:
            missing.append(path.name)
            linked.append(str(path))
    data["files"] = linked
    return missing


def job_db_path(root: str | Path | None = None) -> Path:
    if root is not None:
        path = Path(root)
        if path.suffix.lower() in {".sqlite", ".db"}:
            return path
        return path / "jobs.sqlite"
    return Path.home() / ".gerber_ocr" / "jobs.sqlite"


def _job_conn(path: str | Path):
    import sqlite3

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS jobs ("
        "id INTEGER PRIMARY KEY,"
        "name TEXT,"
        "side TEXT,"
        "machine TEXT,"
        "program TEXT,"
        "created TEXT,"
        "count INTEGER,"
        "payload TEXT)"
    )
    return conn


def save_job_db(
    path: str | Path,
    placements,
    *,
    name: str = "",
    side: str = "T",
    machine: str = "",
    program: str = "",
    files=None,
) -> dict:
    from datetime import datetime

    conn = _job_conn(path)
    payload = {
        "placements": [_place_to_dict(p) for p in placements or []],
        "files": [str(f) for f in (files or [])],
    }
    cur = conn.execute(
        "INSERT INTO jobs(name, side, machine, program, created, count, payload) VALUES (?,?,?,?,?,?,?)",
        (
            str(name or program or "job"),
            str(side or "T"),
            str(machine or ""),
            str(program or name or ""),
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            len(placements or []),
            json.dumps(payload, ensure_ascii=False),
        ),
    )
    conn.commit()
    job_id = int(cur.lastrowid or 0)
    conn.close()
    return {"id": job_id, "count": len(placements or []), "out": str(job_db_path(path))}


def list_job_db(path: str | Path) -> list[dict]:
    conn = _job_conn(path)
    rows = conn.execute(
        "SELECT id, name, side, machine, program, created, count FROM jobs ORDER BY id DESC"
    ).fetchall()
    conn.close()
    out = []
    for row in rows:
        out.append(
            {
                "id": int(row[0]),
                "name": str(row[1] or ""),
                "side": str(row[2] or ""),
                "machine": str(row[3] or ""),
                "program": str(row[4] or ""),
                "created": str(row[5] or ""),
                "count": int(row[6] or 0),
            }
        )
    return out


def load_job_db(path: str | Path, job_id: int) -> dict:
    conn = _job_conn(path)
    row = conn.execute("SELECT payload FROM jobs WHERE id=?", (int(job_id),)).fetchone()
    conn.close()
    if not row:
        return {"placements": [], "files": []}
    data = json.loads(row[0] or "{}")
    places = [_place_from_dict(d) for d in data.get("placements") or [] if isinstance(d, dict)]
    return {"placements": places, "files": list(data.get("files") or [])}

