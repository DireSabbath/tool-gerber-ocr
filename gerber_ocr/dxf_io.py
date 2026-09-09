"""DXF 读取：把线条/圆/多段线/文字变成可栅格化的图纸，并抽出文字坐标。"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


@dataclass
class DxfEntity:
    kind: str
    pts: list[tuple[float, float]] = field(default_factory=list)
    r: float = 0.0
    text: str = ""
    rot: float = 0.0
    h: float = 1.0
    layer: str = ""


@dataclass
class DxfDrawing:
    path: str
    entities: list[DxfEntity]
    texts: list[DxfEntity]

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        xs, ys = [], []
        for e in self.entities + self.texts:
            for x, y in e.pts:
                xs.append(x)
                ys.append(y)
            if e.kind == "CIRCLE" and e.pts:
                xs += [e.pts[0][0] - e.r, e.pts[0][0] + e.r]
                ys += [e.pts[0][1] - e.r, e.pts[0][1] + e.r]
        if not xs:
            return (0.0, 0.0, 1.0, 1.0)
        pad = 1.0
        return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)


def is_dxf(path: str | Path) -> bool:
    suf = Path(path).suffix.lower()
    if suf == ".dxf":
        return True
    if suf == ".dwg":
        return True
    try:
        head = Path(path).read_bytes()[:32]
    except OSError:
        return False
    return head.startswith(b"  0") or b"SECTION" in head


def is_dwg(path: str | Path) -> bool:
    try:
        head = Path(path).read_bytes()[:6]
    except OSError:
        return False
    return head.startswith(b"AC10")


def find_dwg_sidecar(path: str | Path) -> Path | None:
    """Look next to a binary DWG for AutoCAD DXF saved beside it."""
    path = Path(path)
    names = {
        path.with_suffix(".dxf"),
        path.with_suffix(".DXF"),
        path.parent / (path.name + ".dxf"),
        path.parent / (path.stem + ".dxf"),
    }
    try:
        stem = path.stem.lower()
        name = path.name.lower()
        for child in path.parent.iterdir():
            if child.suffix.lower() != ".dxf":
                continue
            low = child.name.lower()
            if child.stem.lower() == stem or low == name + ".dxf":
                names.add(child)
    except OSError:
        pass
    for cand in names:
        try:
            if cand.is_file() and cand.stat().st_size > 32:
                return cand
        except OSError:
            continue
    return None


def convert_dwg(path: str | Path) -> Path:
    """二进制 DWG 尽量转成 DXF：同名 sidecar、系统转换器，否则保持原路径或报错。"""
    import shutil
    import subprocess
    import tempfile

    path = Path(path)
    if path.suffix.lower() != ".dwg":
        return path
    if not is_dwg(path):
        return path
    sidecar = find_dwg_sidecar(path)
    if sidecar is not None:
        return sidecar
    out_dir = Path(tempfile.mkdtemp(prefix="dwg2dxf-"))
    dest = out_dir / (path.stem + ".dxf")
    bins = []
    for name in (
        "dwg2dxf",
        "ODAFileConverter",
        "odafileconverter",
        "dwg2dxf.exe",
        "TeighaFileConverter",
        "teighafileconverter",
        "dwgread",
    ):
        found = shutil.which(name)
        if found:
            bins.append(found)
    for exe in bins:
        try:
            if "oda" in Path(exe).name.lower():
                subprocess.run(
                    [exe, str(path.parent), str(out_dir), "ACAD2018", "DXF", "0", "1", path.name],
                    check=False,
                    capture_output=True,
                    timeout=60,
                )
            else:
                subprocess.run(
                    [exe, str(path), str(dest)],
                    check=False,
                    capture_output=True,
                    timeout=60,
                )
        except (OSError, subprocess.TimeoutExpired):
            continue
        found = dest if dest.is_file() else next(out_dir.glob("*.dxf"), None)
        if found and found.is_file() and found.stat().st_size > 32:
            return found
    raise ValueError("DWG 需先另存为 DXF 再导入（可把同名 .dxf 放在旁边）")


def resolve_dwg(path: str | Path, pick_dxf=None) -> Path:
    """Binary DWG -> sidecar/converter, or a DXF the caller picked."""
    path = Path(path)
    try:
        return convert_dwg(path)
    except ValueError as exc:
        if callable(pick_dxf):
            chosen = pick_dxf(path, str(exc))
            if chosen:
                cand = Path(chosen)
                try:
                    if cand.is_file() and cand.stat().st_size > 32:
                        return cand
                except OSError:
                    pass
        raise


def _read_pairs(path: Path):
    # ASCII DXF: group code then value, one per line.
    text = path.read_text(encoding="latin-1", errors="replace")
    lines = text.splitlines()
    i = 0
    n = len(lines)
    while i + 1 < n:
        code = lines[i].strip()
        val = lines[i + 1].rstrip("\n")
        i += 2
        try:
            c = int(code)
        except ValueError:
            continue
        yield c, val.strip()


_DXF_CACHE: dict[tuple[str, int, int], DxfDrawing] = {}


def clear_dxf_cache() -> None:
    _DXF_CACHE.clear()


def parse_dxf(path: str | Path, *, pick_dxf=None) -> DxfDrawing:
    path = Path(path)
    if is_dwg(path):
        path = resolve_dwg(path, pick_dxf)
    try:
        st = path.stat()
        key = (str(path.resolve()), int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        key = (str(path), 0, 0)
    hit = _DXF_CACHE.get(key)
    if hit is not None:
        return hit

    ents: list[DxfEntity] = []
    texts: list[DxfEntity] = []
    blocks: dict[str, list[DxfEntity]] = {}
    inserts: list[dict] = []
    section = ""
    block_name = ""
    in_entities = False
    cur: dict | None = None
    kind = ""
    dest: list[DxfEntity] = ents

    def flush():
        nonlocal cur, kind, dest, block_name
        if not cur or not kind:
            cur = None
            kind = ""
            return
        layer = str(cur.get(8, ""))

        def f(code, default=0.0):
            try:
                return float(cur.get(code, default))
            except (TypeError, ValueError):
                return default

        target = dest
        if kind == "LINE":
            target.append(DxfEntity("LINE", [(f(10), f(20)), (f(11), f(21))], layer=layer))
        elif kind == "CIRCLE":
            target.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=f(40), layer=layer))
        elif kind == "POINT":
            target.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=max(f(40), 0.15), layer=layer))
        elif kind == "ARC":
            target.append(DxfEntity("ARC", [(f(10), f(20))], r=f(40), rot=f(50), h=f(51), layer=layer))
        elif kind == "ELLIPSE":
            target.append(DxfEntity("CIRCLE", [(f(10), f(20))], r=max(abs(f(11)), abs(f(21)), f(40), 0.2), layer=layer))
        elif kind in ("LWPOLYLINE", "POLYLINE"):
            pts = cur.get("_pts") or []
            if pts:
                target.append(DxfEntity("POLY", list(pts), layer=layer))
        elif kind in ("TEXT", "MTEXT", "ATTRIB"):
            raw = str(cur.get(1, "") or cur.get(3, ""))
            txt = raw.replace(r"\P", " ").split(";")[-1]
            txt = txt.strip("{}")
            if txt:
                t = DxfEntity("TEXT", [(f(10), f(20))], text=txt, rot=f(50), h=f(40, 1.0), layer=layer)
                target.append(t)
                if target is ents:
                    texts.append(t)
        elif kind == "INSERT":
            inserts.append(
                {
                    "name": str(cur.get(2, "")),
                    "x": f(10),
                    "y": f(20),
                    "rot": f(50),
                    "sx": f(41, 1.0) or 1.0,
                    "sy": f(42, 1.0) or 1.0,
                    "block": section == "BLOCKS",
                    "dest": dest,
                }
            )
        elif kind == "BLOCK":
            block_name = str(cur.get(2, "") or block_name)
        cur = None
        kind = ""

    lw_pts: list[tuple[float, float]] = []
    pending_x = None
    for code, val in _read_pairs(path):
        if code == 0:
            if cur is not None:
                if kind == "LWPOLYLINE":
                    cur["_pts"] = lw_pts
                if kind == "BLOCK":
                    block_name = str(cur.get(2, "") or block_name)
                    dest = []
                    blocks[block_name] = dest
                if kind == "ENDBLK":
                    if block_name:
                        blocks[block_name] = dest
                    dest = ents
                    block_name = ""
                flush()
            kind = val.upper()
            cur = {}
            lw_pts = []
            pending_x = None
            if kind == "SECTION":
                kind = ""
                cur = {"_sec": True}
            continue
        if cur is None:
            if code == 2 and val.upper() == "ENTITIES":
                in_entities = True
                section = "ENTITIES"
                dest = ents
            if code == 2 and val.upper() == "BLOCKS":
                section = "BLOCKS"
            if code == 2 and val.upper() == "ENDSEC":
                in_entities = False
            continue
        if cur.get("_sec"):
            if code == 2:
                section = val.upper()
                in_entities = section == "ENTITIES"
                dest = ents if in_entities else dest
            continue
        cur[code] = val
        if kind == "BLOCK" and code == 2:
            block_name = val
            dest = blocks.setdefault(block_name, [])
        if kind == "LWPOLYLINE":
            if code == 10:
                pending_x = float(val)
            elif code == 20 and pending_x is not None:
                lw_pts.append((pending_x, float(val)))
                pending_x = None
        if kind == "POLYLINE" or kind == "VERTEX":
            if code == 10:
                pending_x = float(val)
            elif code == 20 and pending_x is not None:
                lw_pts.append((pending_x, float(val)))
                pending_x = None
                if kind == "VERTEX":
                    cur.setdefault("_pts", []).append(lw_pts[-1])
    if cur is not None:
        if kind == "LWPOLYLINE":
            cur["_pts"] = lw_pts
        flush()

    def xform(x: float, y: float, ins: dict) -> tuple[float, float]:
        sx = float(ins["sx"] or 1.0)
        sy = float(ins["sy"] or 1.0)
        a = math.radians(float(ins["rot"] or 0.0))
        c, s = math.cos(a), math.sin(a)
        x, y = x * sx, y * sy
        return float(ins["x"]) + x * c - y * s, float(ins["y"]) + x * s + y * c

    for ins in inserts:
        if ins.get("block"):
            continue
        body = list(blocks.get(ins["name"]) or [])
        target = ents
        for e in body:
            pts = [xform(px, py, ins) for px, py in e.pts]
            ne = DxfEntity(
                e.kind,
                pts,
                r=e.r * abs(float(ins["sx"] or 1.0)),
                text=e.text,
                rot=(e.rot + float(ins["rot"] or 0.0)) % 360,
                h=e.h * abs(float(ins["sx"] or 1.0)),
                layer=e.layer,
            )
            target.append(ne)
            if ne.kind == "TEXT" and ne.text:
                texts.append(ne)

    drawing = DxfDrawing(str(path), ents, texts)
    _DXF_CACHE[key] = drawing
    if len(_DXF_CACHE) > 80:
        _DXF_CACHE.pop(next(iter(_DXF_CACHE)))
    return drawing


def rasterize_dxf(
    drawing: DxfDrawing,
    *,
    dpi: int = 180,
    bounds: tuple[float, float, float, float] | None = None,
    fg: tuple[int, int, int] = (80, 180, 255),
    bg: tuple[int, int, int] = (0, 0, 0),
) -> tuple[Image.Image, tuple[float, float, float, float], float]:
    b = bounds or drawing.bounds
    ppm = dpi / 25.4
    w = max(8, int(math.ceil((b[2] - b[0]) * ppm)))
    h = max(8, int(math.ceil((b[3] - b[1]) * ppm)))
    img = Image.new("RGB", (w, h), bg)
    dr = ImageDraw.Draw(img)

    def xy(x, y):
        px = (x - b[0]) * ppm
        py = (b[3] - y) * ppm
        return px, py

    color = fg
    for e in drawing.entities:
        if e.kind == "LINE" and len(e.pts) >= 2:
            dr.line([xy(*e.pts[0]), xy(*e.pts[1])], fill=color, width=1)
        elif e.kind == "POLY" and len(e.pts) >= 2:
            dr.line([xy(*p) for p in e.pts], fill=color, width=1)
        elif e.kind == "CIRCLE" and e.pts:
            cx, cy = xy(*e.pts[0])
            rr = e.r * ppm
            dr.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=color)
        elif e.kind == "ARC" and e.pts:
            cx, cy = xy(*e.pts[0])
            rr = e.r * ppm
            # PIL start/end are CCW from +x; DXF same.
            dr.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=e.rot, end=e.h or (e.rot + 90), fill=color)
        elif e.kind == "TEXT" and e.pts and e.text:
            px, py = xy(*e.pts[0])
            size = max(8, int(e.h * ppm) if e.h else 12)
            try:
                font = ImageFont.load_default()
            except Exception:
                font = None
            dr.text((px, py - size), e.text, fill=color, font=font)
    mask = np.array(img.convert("L"))
    return img, b, ppm, mask


def collect_drawings(folder: str | Path) -> list[str]:
    folder = Path(folder)
    out = []
    if folder.is_file():
        return [str(folder)] if folder.suffix.lower() in {".dxf", ".dwg"} else []
    if not folder.is_dir():
        return []
    for q in sorted(folder.iterdir()):
        if q.is_file() and q.suffix.lower() in {".dxf", ".dwg"}:
            out.append(str(q))
    return out


def placements_from_dxf(drawing: DxfDrawing):
    from .match import Placement
    rows = []
    for t in drawing.texts:
        if not t.pts:
            continue
        x, y = t.pts[0]
        rows.append(
            Placement(
                refdes=t.text,
                x=x,
                y=y,
                rotation=t.rot,
                pad_count=0,
                width=t.h or 1.0,
                height=t.h or 1.0,
                score=0.6,
                match="dxf",
                ocr_text=t.text,
                source="dxf",
            )
        )
    return rows
